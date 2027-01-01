#![cfg(feature = "native-game")]

//! End-to-end `create/import -> legal action -> save -> cold reopen -> continue`
//! integration tests exercising `null-priority-game-api` and
//! `_np_rules_native::game::Game` across the continuation admission cohorts:
//! `conditions`, `decisions`, `history`, `opening`, `players`, `priority`,
//! `stack`, `triggers`, `turns`, and `yield_policy`.

mod common;

use std::{fs, io, sync::Arc};

use _np_rules_native::{
    game::{
        Catalog, Game, Viewer,
        artifacts::{
            AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost,
            ActivationRequirements, ActivationResult, ActivationSpec, ActivationTiming,
            CardDefinition, CardProvenance, CardType, ManaColor, ManaCost, ManaOutput, Operation,
            TargetRequirement,
        },
        rules_profile::{ConfigMarker, StateMarker, StockCodecOutcome},
        scheduler::{PriorityEdit, PriorityHoldView},
        state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, Snapshot, Zone},
        wire::{Action, ChoiceInput, ChoiceValue, Command, Decision, Selection, Target},
    },
    priority::{
        window::HoldStop,
        yield_policy::Step as YieldStep,
    },
};
use common::sha256;
use null_priority_game_api::{
    GameRecordDirectory, JournalUpdate, NativePriorityGame, NativePriorityRules,
    PreparedPriorityPass, PriorityControl, PriorityDecisions, PriorityIssue, PriorityReadCursor,
    PriorityWindowRead, RecordUpdate, ResidentBrowserView, VerifiedCheckpoint,
    native_record::admit_verified_full_record,
};
use serde_json::{Value, json};
use tempfile::TempDir;

const GAME_ID: &str = "live-cont-001";
const FINGERPRINT: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const ACTION_SIG: &str = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
const STACK_SIG: &str = "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc";
const MOUNTAIN_ID: &str = "70000000-0000-4000-8000-000000000001";
const BOLT_ID: &str = "70000000-0000-4000-8000-000000000002";
const BEAR_ID: &str = "70000000-0000-4000-8000-000000000003";
const CMD_A_UUID: &str = "10000000-0000-4000-8000-000000000001";
const CMD_B_UUID: &str = "10000000-0000-4000-8000-000000000002";

fn pin64() -> String {
    "b".repeat(64)
}

fn write_canonical(value: &Value, out: &mut Vec<u8>) {
    match value {
        Value::Object(map) => {
            out.push(b'{');
            let mut fields: Vec<_> = map.iter().collect();
            fields.sort_unstable_by(|(l, _), (r, _)| l.cmp(r));
            for (i, (k, v)) in fields.into_iter().enumerate() {
                if i != 0 {
                    out.push(b',');
                }
                serde_json::to_writer(&mut *out, k).unwrap();
                out.push(b':');
                write_canonical(v, out);
            }
            out.push(b'}');
        }
        Value::Array(items) => {
            out.push(b'[');
            for (i, v) in items.iter().enumerate() {
                if i != 0 {
                    out.push(b',');
                }
                write_canonical(v, out);
            }
            out.push(b']');
        }
        _ => serde_json::to_writer(out, value).unwrap(),
    }
}

fn sha256_canonical(value: &Value) -> String {
    let mut bytes = Vec::new();
    write_canonical(value, &mut bytes);
    sha256(&bytes)
}

fn canonical_state_hash(state: &Value) -> String {
    let mut normalized = state.clone();
    let map = normalized.as_object_mut().unwrap();
    map.insert("events".into(), json!([]));
    map.insert("capabilities".into(), json!({}));
    if map.get("monarch").is_some_and(Value::is_null) {
        map.remove("monarch");
    }
    sha256_canonical(&normalized)
}

fn zero_mana() -> ManaCost {
    ManaCost {
        generic: 0,
        colored: [0; 6],
    }
}

fn source_pin() -> CardProvenance {
    let p = pin64();
    CardProvenance {
        oracle_source_hash: p.clone(),
        rulings_source_hash: p.clone(),
        card_program_fingerprint: p,
        commander_legal: true,
    }
}

fn base_card(id: &str, name: &str, card_types: Vec<CardType>) -> CardDefinition {
    CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: id.into(),
        name: name.into(),
        card_types,
        legendary: false,
        basic: false,
        snow: false,
        world: false,
        token: false,
        subtypes: Vec::new(),
        power: None,
        toughness: None,
        keywords: Vec::new(),
        colors: Vec::new(),
        color_identity: Vec::new(),
        mana_cost: Some(zero_mana()),
        aura_enchant: None,
        abilities: Vec::new(),
        source: source_pin(),
        saga_final_chapter: None,
    }
}

fn mountain_def() -> CardDefinition {
    let mut c = base_card(MOUNTAIN_ID, "Mountain", vec![CardType::Land]);
    c.basic = true;
    c.mana_cost = None;
    c.subtypes = vec!["mountain".into()];
    c.color_identity = vec![ManaColor::Red];
    c.abilities.push(AbilityDefinition {
        id: format!("{MOUNTAIN_ID}:mana:0"),
        kind: AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: zero_mana(),
                    tap_source: true,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 1, 0, 0])),
                spend_restriction: None,
                requirements: ActivationRequirements::default(),
            },
        },
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    });
    c
}

fn bolt_def() -> CardDefinition {
    let mut c = base_card(BOLT_ID, "Lightning Bolt", vec![CardType::Instant]);
    c.colors = vec![ManaColor::Red];
    c.color_identity = vec![ManaColor::Red];
    c.mana_cost = Some(ManaCost {
        generic: 0,
        colored: [0, 0, 0, 1, 0, 0],
    });
    c.abilities.push(AbilityDefinition {
        id: format!("{BOLT_ID}:spell:front"),
        kind: AbilityKind::Spell,
        targets: vec![TargetRequirement::AnyTarget],
        instructions: vec![Operation::Damage {
            amount: 3,
            target: 0,
        }],
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    });
    c
}

fn bear_def() -> CardDefinition {
    let mut c = base_card(BEAR_ID, "Grizzly Bears", vec![CardType::Creature]);
    c.power = Some(2);
    c.toughness = Some(2);
    c.colors = vec![ManaColor::Green];
    c.color_identity = vec![ManaColor::Green];
    c.mana_cost = Some(ManaCost {
        generic: 1,
        colored: [0, 0, 0, 0, 1, 0],
    });
    c.abilities.push(AbilityDefinition {
        id: format!("{BEAR_ID}:spell:front"),
        kind: AbilityKind::Spell,
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    });
    c
}

fn build_v6_catalog() -> Arc<Catalog> {
    let cards = vec![mountain_def(), bolt_def(), bear_def()];
    let raw_cards: Vec<Value> = cards
        .iter()
        .map(|card| serde_json::to_value(card).unwrap())
        .collect();
    let profile = "commander_review";
    let programs: Vec<(&str, &str)> = cards
        .iter()
        .map(|c| (c.id.as_str(), c.source.card_program_fingerprint.as_str()))
        .collect();
    let card_programs_sha256 =
        sha256_canonical(&json!({ "profile": profile, "programs": programs }));
    let p = pin64();
    let mut pack = json!({
        "schema_version": 6,
        "provenance": {
            "source_revision": "0".repeat(40),
            "compiler_version": "oracle-ir-v6-test",
            "card_program_schema_version": 2,
            "profile": profile,
            "rules_source_sha256": p,
            "oracle_source_sha256": p,
            "rulings_source_sha256": p,
            "capability_registry_fingerprint": p,
            "capability_evidence_fingerprint": p,
            "authoring_inputs_sha256": p,
            "producer_extension_sha256": p,
            "profile_receipt": {
                "profile": profile,
                "card_programs_sha256": card_programs_sha256,
            },
        },
        "cards": raw_cards,
        "decks": [],
        "token_definitions": [],
    });
    let mut card_slots = Vec::with_capacity(cards.len());
    for (card, raw_card) in cards.iter().zip(pack["cards"].as_array().unwrap()) {
        let mut slots = Vec::new();
        for (ability, raw_ability) in card
            .abilities
            .iter()
            .zip(raw_card["abilities"].as_array().unwrap())
        {
            slots.push(json!({
                "key": ability.id,
                "face_id": "front",
                "source_line": 1,
                "representation": {
                    "kind": "ability",
                    "keywords": [],
                    "equip": false,
                    "scry": false,
                    "cycling": false,
                    "wire_sha256": sha256_canonical(raw_ability),
                },
            }));
        }
        card_slots.push(json!({
            "oracle_id": card.id,
            "card_program_fingerprint": card.source.card_program_fingerprint,
            "stock_preflight_program_fingerprint": p,
            "implicit_permanent_spell": false,
            "slots": slots,
        }));
    }
    let mut receipt = json!({
        "schema_version": 1,
        "stock_preflight_schema_version": 3,
        "profile": profile,
        "cards": card_slots,
    });
    receipt["receipt_sha256"] = sha256_canonical(&receipt).into();
    pack["source_slots"] = receipt;
    pack["fingerprint"] = sha256_canonical(&pack).into();
    Arc::new(Catalog::from_json(&serde_json::to_vec(&pack).unwrap()).unwrap())
}

fn fixture_card(definition: &str, seat: SeatId, zone: Zone) -> FixtureCard {
    FixtureCard {
        definition: definition.into(),
        owner: seat,
        controller: seat,
        zone,
        tapped: false,
        commander: false,
    }
}

fn live_game(catalog: Arc<Catalog>, seat_count: usize, priority_controls: bool) -> Game {
    let labels = ["A", "B", "C", "D"];
    let mut cards = vec![
        fixture_card(MOUNTAIN_ID, SeatId(0), Zone::Battlefield),
        fixture_card(BOLT_ID, SeatId(0), Zone::Hand),
        fixture_card(BEAR_ID, SeatId(1), Zone::Battlefield),
        fixture_card(BEAR_ID, SeatId(1), Zone::Hand),
    ];
    if seat_count >= 3 {
        cards.push(fixture_card(BEAR_ID, SeatId(2), Zone::Hand));
    }
    Game::from_checked_fixture(
        catalog,
        Fixture {
            game_id: GAME_ID.into(),
            seed: 2026,
            first_player: SeatId(0),
            config: GameConfig {
                priority_controls,
                auto_pass_empty_priority: Some(false),
                ..GameConfig::default()
            },
            players: (0..seat_count)
                .map(|idx| FixturePlayer {
                    label: labels[idx].into(),
                    life: 40,
                })
                .collect(),
            cards,
        },
    )
    .unwrap()
}

fn owner_decision(game: &Game) -> (SeatId, Decision) {
    let seat = game.decision_owner().expect("live decision owner");
    let decision = game
        .observe(Viewer::Seat(seat))
        .unwrap()
        .decision
        .expect("live decision for owner");
    (seat, decision)
}

fn submit_pass(game: &mut Game) {
    let (seat, decision) = owner_decision(game);
    let pass = decision
        .offers
        .iter()
        .find(|offer| offer.action == Action::Pass)
        .expect("pass offer");
    game.submit(&Command {
        pilot: seat,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: pass.id,
        selection: Selection::default(),
    })
    .unwrap();
}

fn cold_reopen_game(catalog: Arc<Catalog>, saved: &[u8]) -> Game {
    let snapshot: Snapshot = serde_json::from_slice(saved).unwrap();
    Game::restore(catalog, snapshot).unwrap()
}

fn neutral_yield_json() -> Value {
    json!({
        "mode": "none",
        "created_revision": 0,
        "created_event_sequence": 0,
        "created_stack_change_epoch": 0,
        "created_public_change_epoch": 0,
        "created_draw_epoch": 0,
        "created_action_change_epoch": 0,
        "created_turn_sequence": 0,
        "created_priority_epoch": 0,
        "created_active_player": null,
        "created_phase": null,
        "created_step": null,
        "created_land_plays_remaining": null,
        "action_signature": null,
        "stack_signature": null,
        "expires_turn_sequence": null,
        "expires_on_stack_change": true,
        "expires_on_hand_change": true,
        "expires_on_battlefield_change": true,
        "stop_phase": null,
        "stop_step": null,
        "note": ""
    })
}

fn active_yield_json() -> Value {
    json!({
        "mode": "until_public_change",
        "created_revision": 4,
        "created_event_sequence": 1,
        "created_stack_change_epoch": 0,
        "created_public_change_epoch": 1,
        "created_draw_epoch": 0,
        "created_action_change_epoch": 2,
        "created_turn_sequence": 1,
        "created_priority_epoch": 1,
        "created_active_player": "A",
        "created_phase": "precombat_main",
        "created_step": "main",
        "created_land_plays_remaining": 1,
        "action_signature": ACTION_SIG,
        "stack_signature": STACK_SIG,
        "expires_turn_sequence": 4,
        "expires_on_stack_change": false,
        "expires_on_hand_change": false,
        "expires_on_battlefield_change": false,
        "stop_phase": "combat",
        "stop_step": "combat_damage",
        "note": "yield through combat setup"
    })
}

fn baseline_full_record_state() -> Value {
    json!({
        "game_id": GAME_ID,
        "revision": 4,
        "event_sequence": 0,
        "state_version": 3,
        "turn_sequence": 1,
        "timestamp_sequence": 0,
        "mulligan_round": 1,
        "active_player": "A",
        "phase": "precombat_main",
        "step": "main",
        "phase_index": 3,
        "priority_epoch": 1,
        "priority_player": "A",
        "priority_passes": [],
        "game_over": false,
        "turn_order": ["A", "B"],
        "eliminated_players": [],
        "departed_life": {},
        "deck_names": { "A": "Deck A", "B": "Deck B" },
        "commander_oracle_ids": { "A": [CMD_A_UUID], "B": [CMD_B_UUID] },
        "config": {
            "format_name": "commander",
            "review_profile": "commander_review",
            "profile": "commander_duel",
            "max_players": 6,
            "strict_mana": true,
            "strict_timing": true,
            "hidden_information_mode": "seat-projected",
            "trace_level": "standard",
            "priority_optimization": "conservative-yield",
            "auto_resolve_registered_semantics": true,
            "semantic_policy": "trusted_only",
            "auto_pass_empty_priority": true,
            "manual_active_main_phase": true,
            "opening_hand_size": 7,
            "mulligan_bottom_on_keep_version": 1
        },
        "players": {
            "A": {
                "seat": "A",
                "in_game": true,
                "life": 40,
                "mulligans_taken": 0,
                "mulligan_penalty": 0,
                "mulligan_status": "kept",
                "kept_hand": true,
                "yield_policy": neutral_yield_json()
            },
            "B": {
                "seat": "B",
                "in_game": true,
                "life": 40,
                "mulligans_taken": 0,
                "mulligan_penalty": 0,
                "mulligan_status": "kept",
                "kept_hand": true,
                "yield_policy": active_yield_json()
            }
        },
        "cards": {
            "cmd_a": {
                "object_id": "cmd_a",
                "ref": "r1",
                "zone": "command",
                "zone_change_counter": 0,
                "owner": "A",
                "controller": "A",
                "oracle_id": CMD_A_UUID,
                "printed_name": "Commander A",
                "is_commander": true,
                "commander_designation_id": "commander:A:1",
                "initial_identity": {
                    "oracle_id": CMD_A_UUID,
                    "printed": ["R"]
                }
            },
            "cmd_b": {
                "object_id": "cmd_b",
                "ref": "r2",
                "zone": "command",
                "zone_change_counter": 0,
                "owner": "B",
                "controller": "B",
                "oracle_id": CMD_B_UUID,
                "printed_name": "Commander B",
                "is_commander": true,
                "commander_designation_id": "commander:B:1",
                "initial_identity": {
                    "oracle_id": CMD_B_UUID,
                    "printed": ["G"]
                }
            }
        },
        "stack": [],
        "combat": {},
        "events": [],
        "capabilities": {},
        "pending_decision": null,
        "ref_counters": { "decision": 0 },
        "opportunity_sequence": 0,
        "action_opportunities": [],
        "delayed_triggers": [],
        "pending_trigger_batches": [],
        "damage_prevention_shields": []
    })
}

fn write_record_files(
    root: &std::path::Path,
    game_id: &str,
    state: &Value,
    manifest_format: Option<Value>,
) -> (GameRecordDirectory, String, Vec<u8>, Vec<u8>) {
    let dir = root.join(game_id);
    fs::create_dir_all(&dir).unwrap();
    let hash = canonical_state_hash(state);
    let mut manifest = json!({
        "schema_version": 3,
        "game_id": game_id,
        "final_state_hash": hash,
    });
    if let Some(format) = manifest_format {
        manifest["format"] = format;
    }
    let manifest_bytes = serde_json::to_vec(&manifest).unwrap();
    let checkpoint_bytes = serde_json::to_vec(&json!({
        "schema_version": 3,
        "kind": "authoritative-checkpoint",
        "state_hash": hash,
        "state": state,
    }))
    .unwrap();
    fs::write(dir.join("manifest.json"), &manifest_bytes).unwrap();
    fs::write(dir.join("checkpoint.json"), &checkpoint_bytes).unwrap();
    let directory = GameRecordDirectory::open(root, game_id).unwrap();
    (directory, hash, manifest_bytes, checkpoint_bytes)
}

fn write_mutated_record(state: &Value, manifest_format: Option<Value>) -> (TempDir, GameRecordDirectory, Vec<u8>, Vec<u8>) {
    let temp = tempfile::tempdir().unwrap();
    let (directory, _, manifest_bytes, checkpoint_bytes) =
        write_record_files(temp.path(), GAME_ID, state, manifest_format);
    (temp, directory, manifest_bytes, checkpoint_bytes)
}

fn assert_record_unchanged(
    root: &std::path::Path,
    manifest_bytes: &[u8],
    checkpoint_bytes: &[u8],
) {
    let dir = root.join(GAME_ID);
    assert_eq!(fs::read(dir.join("manifest.json")).unwrap(), manifest_bytes);
    assert_eq!(
        fs::read(dir.join("checkpoint.json")).unwrap(),
        checkpoint_bytes
    );
}

struct NoAdvanceRules;

impl NativePriorityRules for NoAdvanceRules {
    fn semantics_fingerprint(&self) -> &str {
        FINGERPRINT
    }

    fn read_window(
        &mut self,
        _checkpoint: &VerifiedCheckpoint,
        _submitted: &PreparedPriorityPass,
        _cursor: PriorityReadCursor<'_>,
    ) -> io::Result<PriorityWindowRead> {
        Err(io::Error::new(
            io::ErrorKind::Unsupported,
            "unexpected handoff in spectator downgrade test",
        ))
    }
}

#[test]
fn live_create_cast_save_cold_reopen_and_continue_resolves_stack() {
    let catalog = build_v6_catalog();
    let mut game = live_game(Arc::clone(&catalog), 3, true);

    // Activate Mountain mana, then cast Lightning Bolt targeting Seat 1.
    let (seat, decision) = owner_decision(&game);
    assert_eq!(seat, SeatId(0));
    let mana_offer = decision
        .offers
        .iter()
        .find(|offer| matches!(offer.action, Action::Activate { .. }))
        .expect("mountain mana activation");
    game.submit(&Command {
        pilot: seat,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: mana_offer.id,
        selection: Selection::default(),
    })
    .unwrap();

    let (seat, decision) = owner_decision(&game);
    assert_eq!(seat, SeatId(0));
    let cast_offer = decision
        .offers
        .iter()
        .find(|offer| matches!(offer.action, Action::Cast { .. }))
        .expect("bolt cast offer");
    let target_slot = cast_offer
        .choices
        .iter()
        .find(|slot| slot.id == "target_0")
        .expect("bolt target slot");
    let target_b = ChoiceValue::Target {
        target: Target::Player { seat: SeatId(1) },
    };
    assert!(target_slot.accepts(&target_b));
    game.submit(&Command {
        pilot: seat,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: cast_offer.id,
        selection: Selection {
            choices: vec![ChoiceInput {
                slot: target_slot.id.clone(),
                values: vec![target_b],
            }],
        },
    })
    .unwrap();

    // Non-empty stack & private hand isolation before save.
    let view_spec = game.observe(Viewer::Spectator).unwrap();
    assert_eq!(view_spec.stack.len(), 1);
    assert!(view_spec.decision.is_none());
    for player in &view_spec.players {
        assert!(player.hand.is_empty());
    }
    let view_b = game.observe(Viewer::Seat(SeatId(1))).unwrap();
    assert!(view_b.players[0].hand.is_empty());
    assert_eq!(view_b.players[1].hand.len(), 1);

    // Save to disk -> cold reopen -> verify exact byte-for-byte snapshot parity.
    let temp = tempfile::tempdir().unwrap();
    let save_path = temp.path().join("snapshot.json");
    let saved = serde_json::to_vec(&game.snapshot()).unwrap();
    fs::write(&save_path, &saved).unwrap();
    drop(game);

    let disk_bytes = fs::read(&save_path).unwrap();
    let mut reopened = cold_reopen_game(Arc::clone(&catalog), &disk_bytes);
    assert_eq!(serde_json::to_vec(&reopened.snapshot()).unwrap(), saved);
    assert_eq!(reopened.observe(Viewer::Spectator).unwrap().stack.len(), 1);

    // Continue with three consecutive passes so Lightning Bolt resolves onto Seat 1.
    for _ in 0..3 {
        submit_pass(&mut reopened);
    }
    assert!(reopened.observe(Viewer::Spectator).unwrap().stack.is_empty());
    assert_eq!(reopened.trusted_state().player(SeatId(1)).unwrap().life, 37);

    // Save again and cold reopen after resolution.
    let post_saved = serde_json::to_vec(&reopened.snapshot()).unwrap();
    let reopened_after = cold_reopen_game(catalog, &post_saved);
    assert_eq!(
        serde_json::to_vec(&reopened_after.snapshot()).unwrap(),
        post_saved
    );
    assert_eq!(
        reopened_after.trusted_state().player(SeatId(1)).unwrap().life,
        37
    );
}

#[test]
fn live_active_yield_lifetime_persists_across_save_reopen_and_timeline_fork() {
    let catalog = build_v6_catalog();
    let mut game = live_game(Arc::clone(&catalog), 2, true);

    let initial_status = game.priority_status(Viewer::Seat(SeatId(1))).unwrap();
    assert!(initial_status.enabled);
    assert_eq!(initial_status.policy_revision, 0);

    let edit = PriorityEdit {
        expected_policy_revision: 0,
        request_id: "0123456789abcdef0123456789abcdef".into(),
        holds: PriorityHoldView {
            preserve_empty: false,
            steps: vec![HoldStop::Step(YieldStep::End)],
            seat_steps: Vec::new(),
            resume_turn_after: Some(1),
            concede_on_return: false,
        },
    };
    let receipt = game.edit_priority(Viewer::Seat(SeatId(1)), &edit).unwrap();
    assert_eq!(receipt.policy_revision, 1);
    assert_eq!(
        receipt.request_id.as_deref(),
        Some("0123456789abcdef0123456789abcdef")
    );

    // Spectator cannot read or edit priority controls.
    assert!(game.priority_status(Viewer::Spectator).is_err());
    assert!(game.edit_priority(Viewer::Spectator, &edit).is_err());

    // Save -> cold reopen -> verify active yield settings persist.
    let saved = serde_json::to_vec(&game.snapshot()).unwrap();
    let mut reopened = cold_reopen_game(Arc::clone(&catalog), &saved);
    let reopened_status = reopened.priority_status(Viewer::Seat(SeatId(1))).unwrap();
    assert_eq!(reopened_status.policy_revision, 1);
    assert_eq!(reopened_status.holds, receipt.holds);

    // Replaying identical request_id is idempotent; stale revision fails closed.
    let replay = reopened
        .edit_priority(Viewer::Seat(SeatId(1)), &edit)
        .unwrap();
    assert_eq!(replay.policy_revision, 1);
    let stale = PriorityEdit {
        expected_policy_revision: 0,
        request_id: "fedcba9876543210fedcba9876543210".into(),
        holds: edit.holds.clone(),
    };
    assert!(reopened.edit_priority(Viewer::Seat(SeatId(1)), &stale).is_err());

    // Continue with live pass and fork timeline without altering revision.
    submit_pass(&mut reopened);
    let revision_before_fork = reopened.trusted_state().revision();
    reopened.fork_timeline(2).unwrap();
    assert_eq!(reopened.trusted_state().revision(), revision_before_fork);
    let forked_status = reopened.priority_status(Viewer::Seat(SeatId(1))).unwrap();
    assert!(forked_status.policy_revision >= 1);

    let after_fork = serde_json::to_vec(&reopened.snapshot()).unwrap();
    let reopened_after_fork = cold_reopen_game(catalog, &after_fork);
    assert_eq!(
        serde_json::to_vec(&reopened_after_fork.snapshot()).unwrap(),
        after_fork
    );
}

#[test]
fn live_eliminated_seat_downgrades_to_spectator_across_game_and_browser_view() {
    let catalog = build_v6_catalog();
    let mut game = live_game(Arc::clone(&catalog), 3, true);

    // Seat 0 concedes in a 3-player match, remaining alive seats continue.
    let (seat, decision) = owner_decision(&game);
    assert_eq!(seat, SeatId(0));
    let concede = decision
        .offers
        .iter()
        .find(|offer| offer.action == Action::Concede)
        .expect("concede offer");
    let slot = concede
        .choices
        .iter()
        .find(|slot| slot.id == "concede")
        .expect("concede confirmation slot");
    game.submit(&Command {
        pilot: seat,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: concede.id,
        selection: Selection {
            choices: vec![ChoiceInput {
                slot: slot.id.clone(),
                values: vec![ChoiceValue::Option {
                    id: "confirm".into(),
                }],
            }],
        },
    })
    .unwrap();

    assert!(!game.trusted_state().player(SeatId(0)).unwrap().in_game);
    assert!(!game.is_over());

    let elim_view = game.observe(Viewer::Seat(SeatId(0))).unwrap();
    assert!(elim_view.decision.is_none());
    for player in &elim_view.players {
        assert!(player.hand.is_empty());
    }

    // Save -> cold reopen -> eliminated seat remains spectator-downgraded.
    let saved = serde_json::to_vec(&game.snapshot()).unwrap();
    let mut reopened = cold_reopen_game(catalog, &saved);
    assert!(!reopened.trusted_state().player(SeatId(0)).unwrap().in_game);
    assert!(reopened.observe(Viewer::Seat(SeatId(0))).unwrap().decision.is_none());
    let next_owner = reopened.decision_owner().expect("remaining live seat");
    assert_ne!(next_owner, SeatId(0));
    submit_pass(&mut reopened);

    // Verify ResidentBrowserView + NativePriorityGame also downgrade eliminated seat D.
    let temp = tempfile::tempdir().unwrap();
    let dir = temp.path().join(GAME_ID);
    fs::create_dir(&dir).unwrap();
    let mut decisions = PriorityDecisions::new(0);
    decisions
        .issue(PriorityIssue {
            actor: "A",
            revision: 0,
            allowed_actions: vec!["pass".into()],
            payload: serde_json::value::to_raw_value(&json!({
                "stack": [],
                "legal": {"actions": [{"id": "pass", "action": "pass"}]},
                "yield_modes": ["none"]
            }))
            .unwrap(),
            control: PriorityControl {
                actor_in_game: true,
                controller: None,
            },
        })
        .unwrap();
    let state = json!({
        "game_id": GAME_ID,
        "revision": 0,
        "event_sequence": 0,
        "turn_sequence": 1,
        "active_player": "A",
        "phase": "precombat_main",
        "step": "main",
        "phase_index": 3,
        "priority_epoch": 1,
        "priority_player": "A",
        "priority_passes": [],
        "turn_order": ["A", "B", "C", "D"],
        "players": {
            "A": {"in_game": true},
            "B": {"in_game": true},
            "C": {"in_game": true},
            "D": {"in_game": false}
        },
        "cards": {},
        "stack": [],
        "combat": {},
        "events": [],
        "capabilities": {},
        "pending_decision": decisions.pending(),
        "ref_counters": {"decision": decisions.counter()},
        "opportunity_sequence": 0,
        "action_opportunities": [],
    });
    let hash = canonical_state_hash(&state);
    fs::write(
        dir.join("manifest.json"),
        serde_json::to_vec(&json!({
            "schema_version": 3,
            "game_id": GAME_ID,
            "final_state_hash": hash,
            "status": "created",
            "semantics_fingerprint": FINGERPRINT
        }))
        .unwrap(),
    )
    .unwrap();
    fs::write(
        dir.join("checkpoint.json"),
        serde_json::to_vec(&json!({
            "schema_version": 3,
            "kind": "authoritative-checkpoint",
            "state_hash": hash,
            "state": state
        }))
        .unwrap(),
    )
    .unwrap();

    let browser_game = NativePriorityGame::open(temp.path(), GAME_ID, NoAdvanceRules).unwrap();
    assert!(browser_game.priority_grant("pilot:A").is_some());
    assert!(browser_game.priority_grant("pilot:D").is_none());
    assert!(browser_game.priority_grant("spectator").is_none());

    let mut view = ResidentBrowserView::default();
    let view_d = view.observe(&browser_game, Some("D"), "seat-d", true).unwrap();
    assert_eq!(view_d["packet"]["decision"], Value::Null);
    for seat_key in ["A", "B", "C", "D"] {
        assert!(view_d["packet"]["state"]["players"][seat_key].get("hand").is_none());
    }
    let view_spec = view.observe(&browser_game, None, "spectator", true).unwrap();
    assert_eq!(view_spec["packet"]["principal"], "spectator");
    assert_eq!(view_spec["packet"]["decision"], Value::Null);
}

#[test]
fn full_record_baseline_admits_all_cohorts_and_roundtrips_cold_reopen() {
    let temp = tempfile::tempdir().unwrap();
    let state = baseline_full_record_state();
    let (mut directory, hash4, _, _) = write_record_files(temp.path(), GAME_ID, &state, None);

    let summary = admit_verified_full_record(&directory, 4).unwrap();
    assert_eq!(summary.revision, 4);
    assert_eq!(summary.state_hash, hash4);
    assert_eq!(summary.turn_order, vec!["A", "B"]);
    assert_eq!(summary.player_count, 2);
    assert_eq!(summary.yield_policy_count, 2);

    // Advance revision, append an opportunity row, commit, drop, cold reopen, re-admit.
    let verified = directory.read_verified_checkpoint().unwrap();
    let mut draft = verified.draft();
    draft.set("revision", &5_u64).unwrap();
    draft.set("opportunity_sequence", &1_u64).unwrap();
    let opp = json!({"decision": "d5", "seat": "A"});
    draft.append_opportunity(&opp).unwrap();
    let encoded = draft.encode().unwrap();
    let next_manifest = serde_json::to_vec(&json!({
        "schema_version": 3,
        "game_id": GAME_ID,
        "final_state_hash": encoded.state_hash,
    }))
    .unwrap();
    directory
        .commit(RecordUpdate {
            previous_state_hash: verified.state_hash(),
            manifest: &next_manifest,
            checkpoint: &encoded.bytes,
            journals: std::array::from_fn(|_| JournalUpdate::Unchanged),
        })
        .unwrap();
    drop(directory);

    let reopened = GameRecordDirectory::open(temp.path(), GAME_ID).unwrap();
    let reopened_summary = admit_verified_full_record(&reopened, 5).unwrap();
    assert_eq!(reopened_summary.revision, 5);
    assert_eq!(reopened_summary.state_hash, encoded.state_hash);
    assert_eq!(reopened_summary.yield_policy_count, 2);
}

#[test]
fn marker_absence_null_current_historical_and_malformed_rejection() {
    // Verify StateMarker/ConfigMarker contracts directly.
    assert_eq!(
        ConfigMarker::MulliganBottomOnKeepVersion.supported_value(),
        Some(1)
    );
    assert_eq!(
        ConfigMarker::MulliganBottomOnKeepVersion
            .stock_wire_probe()
            .explicit_null,
        StockCodecOutcome::DecodeRejected
    );
    assert!(StateMarker::includes("control_history_version"));
    assert!(StateMarker::includes("commander_damage_identity_version"));
    assert!(StateMarker::includes("registered_identity_version"));
    assert!(!StateMarker::includes("unknown_future_marker_version"));

    // Config marker: absent accepted, current (1) accepted, null rejected, historical/future rejected.
    let mut absent_cfg = baseline_full_record_state();
    absent_cfg["config"]
        .as_object_mut()
        .unwrap()
        .remove("mulligan_bottom_on_keep_version");
    let (_t, dir, _, _) = write_mutated_record(&absent_cfg, None);
    assert!(admit_verified_full_record(&dir, 4).is_ok());

    for bad_cfg_marker in [json!(null), json!(0), json!(2), json!("1"), json!(true), json!(1.0)] {
        let mut s = baseline_full_record_state();
        s["config"]["mulligan_bottom_on_keep_version"] = bad_cfg_marker;
        let (t, dir, m_bytes, c_bytes) = write_mutated_record(&s, None);
        assert!(admit_verified_full_record(&dir, 4).is_err());
        assert_record_unchanged(t.path(), &m_bytes, &c_bytes);
    }

    // State markers: absence/null/current/historical accepted per each MarkerSpec;
    // manifest parity mismatch and malformed encodings rejected fail-closed.
    for (marker, current_val, historical_val, accepts_null) in [
        ("control_history_version", 2_u64, Some(1_u64), true),
        ("library_selection_knowledge_version", 1_u64, None, true),
        ("permanent_entry_identity_version", 1_u64, None, false),
        ("keyword_counter_timestamp_version", 2_u64, Some(1_u64), true),
        ("registered_identity_version", 1_u64, None, true),
        ("commander_damage_identity_version", 2_u64, None, true),
    ] {
        let mut null_state = baseline_full_record_state();
        null_state[marker] = Value::Null;
        let (_t, dir, _, _) = write_mutated_record(&null_state, None);
        if accepts_null {
            assert!(admit_verified_full_record(&dir, 4).is_ok(), "{marker}: null");
        } else {
            assert_eq!(
                admit_verified_full_record(&dir, 4).err().unwrap().kind(),
                io::ErrorKind::InvalidData,
                "{marker}: explicit null must be rejected"
            );
        }

        // Historical supported integer accepted when defined.
        if let Some(hist) = historical_val {
            let mut hist_state = baseline_full_record_state();
            hist_state[marker] = json!(hist);
            let (_t, dir, _, _) = write_mutated_record(&hist_state, Some(json!({ marker: hist })));
            assert!(
                admit_verified_full_record(&dir, 4).is_ok(),
                "{marker}: historical {hist}"
            );
        }

        // Current version with matching manifest.format accepted.
        let mut cur_state = baseline_full_record_state();
        cur_state[marker] = json!(current_val);
        let fmt = json!({ marker: current_val });
        let (_t, dir, _, _) = write_mutated_record(&cur_state, Some(fmt));
        assert!(
            admit_verified_full_record(&dir, 4).is_ok(),
            "{marker}: current"
        );

        // Manifest parity mismatch (state present, manifest omitted) or unsupported version rejected.
        let mismatch_fmt = json!({ marker: 0 });
        let (_t, dir, _, _) = write_mutated_record(&cur_state, Some(mismatch_fmt));
        assert!(
            admit_verified_full_record(&dir, 4).is_err(),
            "{marker}: manifest mismatch"
        );

        // Malformed marker values rejected without mutating files.
        for bad in [json!("1"), json!(true), json!(1.5), json!(-1), json!(99)] {
            let mut bad_state = baseline_full_record_state();
            bad_state[marker] = bad;
            let (t, dir, m_bytes, c_bytes) = write_mutated_record(&bad_state, None);
            assert!(
                admit_verified_full_record(&dir, 4).is_err(),
                "{marker}: malformed"
            );
            assert_record_unchanged(t.path(), &m_bytes, &c_bytes);
        }
    }

    // Unknown *_version marker names are absent from both dialect registries.
    assert!(!StateMarker::includes("future_cohort_version"));
    assert!(!ConfigMarker::includes("future_cohort_version"));
}

#[test]
fn conditions_triggers_sidecars_and_stack_validation() {
    // Valid stock damage_prevention_shield admitted.
    let mut valid_shield = baseline_full_record_state();
    valid_shield["damage_prevention_shields"] = json!([{
        "shield_id": "shield-1",
        "source_id": "source",
        "controller": "A",
        "subject": {
            "ref": "A",
            "kind": "player",
            "controller": "A",
            "object_id": null,
            "logical_object_id": null,
            "owner": null
        },
        "mode": "amount",
        "remaining": 2,
        "duration": "until_end_of_turn",
        "created_turn_sequence": 1,
        "chosen_source": null,
        "label": ""
    }]);
    let (_t, dir, _, _) = write_mutated_record(&valid_shield, None);
    assert!(admit_verified_full_record(&dir, 4).is_ok());

    // Malformed shields rejected: legacy subject.id, zero remaining, string scope, object scope.
    for bad_shield in [
        json!({
            "shield_id": "s1", "source_id": "src", "controller": "A",
            "subject": {"kind": "player", "id": "A"},
            "mode": "amount", "remaining": 2, "duration": "until_end_of_turn"
        }),
        json!({
            "shield_id": "s1", "source_id": "src", "controller": "A",
            "subject": {"ref": "A", "kind": "player", "controller": "A", "object_id": null, "logical_object_id": null, "owner": null},
            "mode": "amount", "remaining": 0, "duration": "until_end_of_turn"
        }),
        json!({
            "shield_id": "s1", "source_id": "src", "controller": "A",
            "subject": {"ref": "A", "kind": "player", "controller": "A", "object_id": null, "logical_object_id": null, "owner": null},
            "mode": "all", "duration": "until_end_of_turn", "scope": "target"
        }),
        json!({
            "shield_id": "s1", "source_id": "src", "controller": "A",
            "subject": {"ref": "A", "kind": "player", "controller": "A", "object_id": null, "logical_object_id": null, "owner": null},
            "mode": "all", "duration": "until_end_of_turn",
            "scope": {"source_controller_relation": "opponent"}
        }),
    ] {
        let mut s = baseline_full_record_state();
        s["damage_prevention_shields"] = json!([bad_shield]);
        let (_t, dir, _, _) = write_mutated_record(&s, None);
        assert!(admit_verified_full_record(&dir, 4).is_err());
    }

    // Trigger sidecars: malformed delayed_triggers and pending_trigger_batches rejected.
    let mut bad_delay = baseline_full_record_state();
    bad_delay["delayed_triggers"] = json!([{"trigger_id": "dt-1", "unknown_sidecar": true}]);
    let (_t, dir, _, _) = write_mutated_record(&bad_delay, None);
    assert!(admit_verified_full_record(&dir, 4).is_err());

    let mut bad_batch_ver = baseline_full_record_state();
    bad_batch_ver["pending_trigger_batches"] = json!([{
        "batch_id": "b1",
        "ref": "batch:1",
        "apnap_order": ["A", "B"],
        "groups": [],
        "turn_sequence": 1,
        "priority_epoch": 1,
        "placement_started": false,
        "schema_version": 99
    }]);
    let (_t, dir, _, _) = write_mutated_record(&bad_batch_ver, None);
    assert_eq!(
        admit_verified_full_record(&dir, 4).err().unwrap().kind(),
        io::ErrorKind::Unsupported
    );

    let mut bad_batch_sidecar = baseline_full_record_state();
    bad_batch_sidecar["pending_trigger_batches"] = json!([{
        "batch_id": "b1",
        "ref": "batch:1",
        "apnap_order": ["A", "B"],
        "groups": [{
            "controller": "A",
            "second_pass": false,
            "items": [{
                "stack_id": "st1",
                "ref": "st:1",
                "kind": "triggered_ability",
                "controller": "A",
                "label": "trigger",
                "context": {"unexpected": 1}
            }]
        }],
        "turn_sequence": 1,
        "priority_epoch": 1,
        "placement_started": false,
        "schema_version": 99
    }]);
    let (_t, dir, _, _) = write_mutated_record(&bad_batch_sidecar, None);
    assert!(admit_verified_full_record(&dir, 4).is_err());

    // Stack: null stack, duplicate stack_id, and GENERIC in mana_spent_counts rejected.
    let mut null_stack = baseline_full_record_state();
    null_stack["stack"] = Value::Null;
    let (_t, dir, _, _) = write_mutated_record(&null_stack, None);
    assert_eq!(
        admit_verified_full_record(&dir, 4).err().unwrap().kind(),
        io::ErrorKind::InvalidData
    );

    let mut dup_stack = baseline_full_record_state();
    dup_stack["stack"] = json!([
        {"stack_id": "s1", "ref": "r1"},
        {"stack_id": "s1", "ref": "r2"}
    ]);
    let (_t, dir, _, _) = write_mutated_record(&dup_stack, None);
    assert_eq!(
        admit_verified_full_record(&dir, 4).err().unwrap().kind(),
        io::ErrorKind::InvalidData
    );
}

#[test]
fn decisions_history_opening_players_turns_priority_and_yield_reject_malformed_state() {
    let cases: Vec<(&str, Box<dyn FnOnce(&mut Value)>)> = vec![
        (
            "decisions: non-empty capabilities",
            Box::new(|s| {
                s["capabilities"] = json!({"legacy": {"id": "cap-1"}});
            }),
        ),
        (
            "decisions: bad hidden_information_mode",
            Box::new(|s| {
                s["config"]["hidden_information_mode"] = json!("omniscient");
            }),
        ),
        (
            "history: null trace_level",
            Box::new(|s| {
                s["config"]["trace_level"] = Value::Null;
            }),
        ),
        (
            "history: event_sequence behind last event",
            Box::new(|s| {
                s["events"] = json!([{"id": 5, "code": "turn.started", "visibility": ["A", "B"]}]);
                s["event_sequence"] = json!(2);
            }),
        ),
        (
            "opening: opening_hand_size >= 100",
            Box::new(|s| {
                s["config"]["opening_hand_size"] = json!(100);
            }),
        ),
        (
            "opening: null mulligan_round",
            Box::new(|s| {
                s["mulligan_round"] = Value::Null;
            }),
        ),
        (
            "opening: kept_hand disagrees with mulligan_status",
            Box::new(|s| {
                s["players"]["A"]["mulligan_status"] = json!("pending");
                s["players"]["A"]["kept_hand"] = json!(true);
            }),
        ),
        (
            "players: in_game true with eliminated true",
            Box::new(|s| {
                s["players"]["A"]["eliminated"] = json!(true);
            }),
        ),
        (
            "players: eliminated_players mismatch",
            Box::new(|s| {
                s["eliminated_players"] = json!(["B"]);
            }),
        ),
        (
            "players: departed_life names live seat",
            Box::new(|s| {
                s["departed_life"] = json!({"A": 0});
            }),
        ),
        (
            "priority: missing priority_optimization",
            Box::new(|s| {
                s["config"]
                    .as_object_mut()
                    .unwrap()
                    .remove("priority_optimization");
            }),
        ),
        (
            "priority: invalid mandatory_linked_loop schema_version",
            Box::new(|s| {
                s["mandatory_linked_loop"] = json!({
                    "schema_version": 99,
                    "anchor": 1,
                    "cursor": 1,
                    "stride": 1,
                    "distance": 1
                });
            }),
        ),
        (
            "turns: active_player outside turn_order",
            Box::new(|s| {
                s["active_player"] = json!("Z");
            }),
        ),
        (
            "turns: zero extra_combat_phases",
            Box::new(|s| {
                s["extra_combat_phases"] = json!(0);
            }),
        ),
        (
            "turns: invalid phase/step pairing",
            Box::new(|s| {
                s["phase"] = json!("ending");
                s["step"] = json!("untap");
            }),
        ),
        (
            "yield_policy: invalid mode",
            Box::new(|s| {
                s["players"]["B"]["yield_policy"]["mode"] = json!("forever");
            }),
        ),
        (
            "yield_policy: malformed action_signature",
            Box::new(|s| {
                s["players"]["B"]["yield_policy"]["action_signature"] = json!("not-hex");
            }),
        ),
        (
            "yield_policy: unknown mode",
            Box::new(|s| {
                s["players"]["B"]["yield_policy"]["mode"] = json!("bogus_mode");
            }),
        ),
    ];

    for (label, mutate) in cases {
        let mut s = baseline_full_record_state();
        mutate(&mut s);
        let (t, dir, m_bytes, c_bytes) = write_mutated_record(&s, None);
        assert!(
            admit_verified_full_record(&dir, 4).is_err(),
            "expected rejection for case: {label}"
        );
        assert_record_unchanged(t.path(), &m_bytes, &c_bytes);
    }
}
