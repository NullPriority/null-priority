#![cfg(feature = "native-game")]
#![recursion_limit = "256"]

mod common;

use std::{collections::BTreeMap, fs, io, path::Path, sync::Arc};

use _np_rules_native::game::{
    Catalog, Game, Transition, Viewer,
    combat::{declaration_slot_id, public_damage_step},
    events::EventKind,
    scheduler::{Step, turn},
    state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, Snapshot, Zone,
    },
    wire::{Action, ChoiceInput, ChoiceValue, Command, Selection, Target},
};
use common::sha256;
use null_priority_game_api::{
    GameEvent, GameRecordDirectory, JournalUpdate, NativePriorityGame, NativePriorityRules,
    PreparedPriorityPass, PriorityControl, PriorityDecisions, PriorityIssue, PriorityReadCursor,
    PriorityWindowRead, RecordUpdate, ResidentBrowserView, StepManaBoundary, TraceLevel,
    TurnAdvanceState, VerifiedCheckpoint, native_record::admit_verified_full_record,
    prepare_combat_end, prepare_step_mana,
};
use serde_json::{Value, json};

const A: SeatId = SeatId(0);
const B: SeatId = SeatId(1);
const C: SeatId = SeatId(2);
const D: SeatId = SeatId(3);

const CMD_A_UUID: &str = "10000000-0000-4000-8000-000000000001";
const CMD_B_UUID: &str = "10000000-0000-4000-8000-000000000002";
const CMD_C_UUID: &str = "10000000-0000-4000-8000-000000000003";
const CMD_D_UUID: &str = "10000000-0000-4000-8000-000000000004";
const ATK_B_UUID: &str = "10000000-0000-4000-8000-000000000005";
const ATK_C_UUID: &str = "10000000-0000-4000-8000-000000000006";
const BLK_B_UUID: &str = "10000000-0000-4000-8000-000000000007";
const AURA_UUID: &str = "10000000-0000-4000-8000-000000000008";

const BODY: &str = "40000000-0000-0000-0000-000000000001";
const REACH: &str = "40000000-0000-0000-0000-000000000002";
const COMMANDER: &str = "40000000-0000-0000-0000-000000000004";
const HEAVY: &str = "40000000-0000-0000-0000-000000000005";
const KNIGHT: &str = "40000000-0000-0000-0000-000000000006";
const DOUBLE: &str = "40000000-0000-0000-0000-000000000007";
const LIGHT_COMMANDER: &str = "40000000-0000-0000-0000-000000000008";
const TOUGH: &str = "40000000-0000-0000-0000-000000000009";

fn canonical_state_hash(state: &Value) -> String {
    let mut normalized = state.clone();
    let map = normalized.as_object_mut().expect("state must be an object");
    map.insert("events".into(), json!([]));
    map.insert("capabilities".into(), json!({}));
    if map.get("monarch").is_some_and(Value::is_null) {
        map.remove("monarch");
    }
    sha256(&serde_json::to_vec(&normalized).unwrap())
}

fn base_manifest_format() -> Value {
    json!({
        "name": "commander",
        "review_profile": "commander_review",
        "profile": "commander_multiplayer",
        "priority_concession_stabilization_version": 1,
        "post_resolution_priority_version": 1,
    })
}

fn commander_card(
    object_id: &str,
    public_ref: &str,
    seat: &str,
    oracle_id: &str,
    printed_name: &str,
    color: &str,
) -> Value {
    json!({
        "object_id": object_id,
        "ref": public_ref,
        "zone": "command",
        "zone_change_counter": 0,
        "owner": seat,
        "controller": seat,
        "oracle_id": oracle_id,
        "printed_name": printed_name,
        "is_commander": true,
        "commander_designation_id": format!("commander:{seat}:1"),
        "initial_identity": {
            "oracle_id": oracle_id,
            "printed": [color],
        },
    })
}

fn base_four_player_record_state(game_id: &str) -> Value {
    json!({
        "game_id": game_id,
        "state_version": 3,
        "revision": 12,
        "event_sequence": 50,
        "turn_sequence": 3,
        "active_player": "A",
        "phase": "combat",
        "step": "combat_damage",
        "phase_index": 7,
        "turn_order": ["A", "B", "C", "D"],
        "deck_names": {
            "A": "Deck A",
            "B": "Deck B",
            "C": "Deck C",
            "D": "Deck D",
        },
        "commander_oracle_ids": {
            "A": [CMD_A_UUID],
            "B": [CMD_B_UUID],
            "C": [CMD_C_UUID],
            "D": [CMD_D_UUID],
        },
        "priority_epoch": 1,
        "priority_player": "A",
        "priority_passes": [],
        "priority_concession_stabilization_version": 1,
        "priority_concession_resume_from": "D",
        "post_resolution_priority_version": 1,
        "post_resolution_priority_seat": "A",
        "eliminated_players": ["D"],
        "departed_life": { "D": 0 },
        "config": {
            "format_name": "commander",
            "review_profile": "commander_review",
            "profile": "commander_multiplayer",
            "max_players": 4,
            "strict_mana": true,
            "priority_optimization": "conservative",
            "auto_resolve_registered_semantics": false,
            "semantic_policy": "strict",
            "auto_pass_empty_priority": false,
            "manual_active_main_phase": true,
            "trace_level": "standard",
        },
        "players": {
            "A": {
                "in_game": true,
                "life": 40,
                "mana_pool": { "W": 0, "U": 0, "B": 0, "R": 2, "G": 0, "C": 0 },
                "yield_policy": { "mode": "none" },
                "stats": {
                    "mana_provenance_v1": [
                        {
                            "bundle": { "R": 2 },
                            "snow": true,
                            "restriction": null,
                            "retention": "end_of_combat",
                        }
                    ]
                },
            },
            "B": {
                "in_game": true,
                "life": 38,
                "mana_pool": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 },
                "yield_policy": { "mode": "none" },
            },
            "C": {
                "in_game": true,
                "life": 35,
                "mana_pool": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 },
                "yield_policy": { "mode": "none" },
            },
            "D": {
                "in_game": false,
                "life": 0,
                "mana_pool": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 },
                "yield_policy": { "mode": "none" },
            },
        },
        "cards": {
            "cmd_a": commander_card("cmd_a", "r1", "A", CMD_A_UUID, "Commander A", "R"),
            "cmd_b": commander_card("cmd_b", "r2", "B", CMD_B_UUID, "Commander B", "G"),
            "cmd_c": commander_card("cmd_c", "r3", "C", CMD_C_UUID, "Commander C", "U"),
            "cmd_d": commander_card("cmd_d", "r4", "D", CMD_D_UUID, "Commander D", "W"),
            "atk_b": {
                "object_id": "atk_b",
                "ref": "r5",
                "zone": "battlefield",
                "zone_change_counter": 1,
                "owner": "A",
                "controller": "A",
                "oracle_id": ATK_B_UUID,
                "printed_name": "Striker",
                "is_commander": false,
                "attacking": "B",
                "blocking": null,
                "attachments": ["aura_1"],
                "acquired_control_turn_count": 1,
            },
            "atk_c": {
                "object_id": "atk_c",
                "ref": "r6",
                "zone": "battlefield",
                "zone_change_counter": 1,
                "owner": "A",
                "controller": "A",
                "oracle_id": ATK_C_UUID,
                "printed_name": "Raider",
                "is_commander": false,
                "attacking": "C",
                "blocking": null,
                "acquired_control_turn_count": 1,
            },
            "blk_b": {
                "object_id": "blk_b",
                "ref": "r7",
                "zone": "battlefield",
                "zone_change_counter": 1,
                "owner": "B",
                "controller": "B",
                "oracle_id": BLK_B_UUID,
                "printed_name": "Guard",
                "is_commander": false,
                "attacking": null,
                "blocking": "atk_b",
                "acquired_control_turn_count": 1,
            },
            "aura_1": {
                "object_id": "aura_1",
                "ref": "r8",
                "zone": "battlefield",
                "zone_change_counter": 1,
                "owner": "A",
                "controller": "A",
                "oracle_id": AURA_UUID,
                "printed_name": "Aegis",
                "is_commander": false,
                "attached_to": "atk_b",
                "acquired_control_turn_count": 1,
            },
        },
        "stack": [],
        "combat": {
            "attack_target_context": {
                "atk_b": { "target": "B", "kind": "player", "defending_player": "B" },
                "atk_c": { "target": "C", "kind": "player", "defending_player": "C" },
            },
            "attackers": { "atk_b": "B", "atk_c": "C" },
            "attackers_declared": true,
            "blocker_cursor": 3,
            "blockers": { "atk_b": ["blk_b"] },
            "blockers_declared": true,
            "damage_assignments": [
                { "source": "atk_b", "target": "blk_b", "amount": 2, "target_kind": "creature" }
            ],
            "damage_sequence_id": "CD1",
            "damage_step_index": 0,
            "damage_step_initialized": true,
            "defending_players": ["B", "C", "D"],
            "detached_blocker_ids": ["blk_old"],
            "first_strike_step": true,
            "had_attacking_creature": true,
            "ordinary_second_damage_combatants": ["atk_c"],
        },
        "events": [],
        "capabilities": {},
        "pending_decision": null,
        "ref_counters": { "decision": 0, "CD": 1 },
        "opportunity_sequence": 0,
        "action_opportunities": [],
        "delayed_triggers": [],
        "continuous_effects": [],
    })
}

fn write_record(
    root: &Path,
    game_id: &str,
    state: &Value,
    manifest_format: &Value,
) -> (GameRecordDirectory, String) {
    let dir = root.join(game_id);
    fs::create_dir_all(&dir).unwrap();
    let hash = canonical_state_hash(state);
    fs::write(
        dir.join("manifest.json"),
        serde_json::to_vec(&json!({
            "schema_version": 3,
            "game_id": game_id,
            "final_state_hash": hash,
            "format": manifest_format,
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
            "state": state,
        }))
        .unwrap(),
    )
    .unwrap();
    (GameRecordDirectory::open(root, game_id).unwrap(), hash)
}

fn write_case_and_admit(
    state: &Value,
    manifest_format: &Value,
) -> (io::Result<null_priority_game_api::native_record::FullRecordAdmissionSummary>, Vec<u8>) {
    let root = tempfile::tempdir().unwrap();
    let game_id = state["game_id"].as_str().unwrap();
    let (dir, _) = write_record(root.path(), game_id, state, manifest_format);
    let checkpoint_path = root.path().join(game_id).join("checkpoint.json");
    let before_bytes = fs::read(&checkpoint_path).unwrap();
    let result = admit_verified_full_record(&dir, state["revision"].as_u64().unwrap());
    let after_bytes = fs::read(&checkpoint_path).unwrap();
    assert_eq!(after_bytes, before_bytes, "admission must never mutate checkpoint bytes");
    (result, after_bytes)
}

fn creature(
    id: &str,
    name: &str,
    power: i32,
    toughness: i32,
    legendary: bool,
    keywords: &[&str],
) -> Value {
    let pin = "1".repeat(64);
    json!({
        "id": id,
        "name": name,
        "card_types": ["creature"],
        "legendary": legendary,
        "basic": false,
        "token": false,
        "subtypes": [],
        "power": power,
        "toughness": toughness,
        "keywords": keywords,
        "color_identity": [],
        "mana_cost": { "generic": 1, "colored": [0, 0, 0, 0, 0, 0] },
        "abilities": [{
            "id": format!("{id}:spell"),
            "kind": { "kind": "spell" },
            "targets": [],
            "instructions": [],
        }],
        "static_modifiers": [],
        "source": {
            "oracle_source_hash": pin,
            "rulings_source_hash": pin,
            "card_program_fingerprint": pin,
            "commander_legal": true,
        },
    })
}

fn native_catalog() -> Arc<Catalog> {
    let pin = "1".repeat(64);
    let mut pack = json!({
        "schema_version": 1,
        "provenance": {
            "source_revision": "0".repeat(40),
            "compiler_version": "oracle-ir-v54",
            "card_program_schema_version": 2,
            "profile": "commander_review",
            "rules_source_sha256": pin,
            "oracle_source_sha256": pin,
            "rulings_source_sha256": pin,
            "capability_registry_fingerprint": pin,
            "capability_evidence_fingerprint": pin,
        },
        "cards": [
            creature(BODY, "Ordinary body", 2, 2, false, &[]),
            creature(REACH, "Reach body", 1, 1, false, &["reach"]),
            creature(COMMANDER, "Large commander", 21, 2, true, &[]),
            creature(HEAVY, "Large ordinary creature", 21, 2, false, &[]),
            creature(KNIGHT, "First striker", 2, 1, false, &["first_strike"]),
            creature(DOUBLE, "Double striker", 1, 1, false, &["double_strike"]),
            creature(LIGHT_COMMANDER, "Ordinary commander", 2, 2, true, &[]),
            creature(TOUGH, "Indestructible blocker", 1, 4, false, &["indestructible"]),
        ],
        "decks": [],
    });
    let payload = serde_json::to_vec(&pack).unwrap();
    pack["fingerprint"] = sha256(&payload).into();
    Arc::new(Catalog::from_json(&serde_json::to_vec(&pack).unwrap()).unwrap())
}

fn battlefield_card(
    definition: &str,
    owner: SeatId,
    controller: SeatId,
    commander: bool,
) -> FixtureCard {
    FixtureCard {
        definition: definition.into(),
        owner,
        controller,
        zone: Zone::Battlefield,
        tapped: false,
        commander,
    }
}

fn native_fixture(catalog: Arc<Catalog>, life: &[i32], cards: Vec<FixtureCard>) -> Game {
    Game::from_checked_fixture(
        catalog,
        Fixture {
            game_id: "live-fields-combat-events".into(),
            seed: 417,
            first_player: A,
            config: GameConfig::default(),
            players: life
                .iter()
                .enumerate()
                .map(|(index, life)| FixturePlayer {
                    label: format!("Seat {index}"),
                    life: *life,
                })
                .collect(),
            cards,
        },
    )
    .unwrap()
}

fn find_object(game: &Game, controller: SeatId, definition: &str) -> ObjectRef {
    game.snapshot()
        .state()
        .cards()
        .find(|card| card.definition == definition && card.controller == controller)
        .unwrap()
        .reference()
}

fn cold_reopen_game(catalog: &Arc<Catalog>, game: &Game) -> (Game, Vec<u8>) {
    let saved = serde_json::to_vec(&game.snapshot()).unwrap();
    let decoded: Snapshot = serde_json::from_slice(&saved).unwrap();
    let reopened = Game::restore(Arc::clone(catalog), decoded).unwrap();
    assert_eq!(serde_json::to_vec(&reopened.snapshot()).unwrap(), saved);
    (reopened, saved)
}

fn offer_command(game: &Game, action: &Action) -> Command {
    let actor = game.decision_owner().expect("a live decision");
    let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
    let offer = decision
        .offers
        .iter()
        .find(|offer| &offer.action == action)
        .unwrap_or_else(|| panic!("{action:?} missing from {:?}", decision.offers));
    Command {
        pilot: actor,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: offer.id,
        selection: Selection::default(),
    }
}

fn advance_to_offer(game: &mut Game, action: &Action) {
    for _ in 0..32 {
        let actor = game.decision_owner().expect("an actor during combat");
        let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
        if decision.offers.iter().any(|offer| &offer.action == action) {
            return;
        }
        let pass = offer_command(game, &Action::Pass);
        game.submit(&pass).unwrap();
    }
    panic!("combat offer {action:?} did not arrive");
}

fn advance_to_damage(game: &mut Game) -> Transition {
    for _ in 0..16 {
        let pass = offer_command(game, &Action::Pass);
        let transition = game.submit(&pass).unwrap();
        if turn(game.snapshot().state()).step == Step::CombatDamage
            || game.decision_owner().is_none()
        {
            return transition;
        }
    }
    panic!("combat damage step did not open");
}

fn advance_next_damage(game: &mut Game) -> Transition {
    for _ in 0..12 {
        let pass = offer_command(game, &Action::Pass);
        let transition = game.submit(&pass).unwrap();
        if transition
            .events
            .iter()
            .any(|event| matches!(event.kind, EventKind::Damage { combat: true, .. }))
        {
            return transition;
        }
    }
    panic!("second combat damage step did not deal damage");
}

fn select_target(command: &mut Command, source: ObjectRef, target: Target) {
    command.selection.choices.push(ChoiceInput {
        slot: declaration_slot_id(source),
        values: vec![ChoiceValue::Target { target }],
    });
}

fn attack_command(game: &mut Game, assignments: &[(ObjectRef, SeatId)]) -> Command {
    advance_to_offer(game, &Action::DeclareAttackers);
    let mut command = offer_command(game, &Action::DeclareAttackers);
    for &(source, seat) in assignments {
        select_target(&mut command, source, Target::Player { seat });
    }
    command
}

fn block_players(game: &mut Game, assignments: &[(ObjectRef, ObjectRef)]) {
    advance_to_offer(game, &Action::DeclareBlockers);
    let mut command = offer_command(game, &Action::DeclareBlockers);
    for &(source, object) in assignments {
        select_target(&mut command, source, Target::Object { object });
    }
    game.submit(&command).unwrap();
}

#[test]
fn full_record_admission_accepts_populated_four_player_combat_mana_events_schedule_and_battlefield()
{
    let root = tempfile::tempdir().unwrap();
    let game_id = "live-full-admit-001";
    let state = base_four_player_record_state(game_id);
    let format = base_manifest_format();
    let (dir, hash) = write_record(root.path(), game_id, &state, &format);

    let summary = admit_verified_full_record(&dir, 12).unwrap();
    assert_eq!(summary.revision, 12);
    assert_eq!(summary.state_hash, hash);
    assert_eq!(summary.turn_order, vec!["A", "B", "C", "D"]);
    assert_eq!(summary.player_count, 4);
    assert_eq!(summary.attachment_link_count, 1);
    assert_eq!(summary.active_continuous_effect_count, 0);
    assert_eq!(summary.yield_policy_count, 4);

    // Cold reopen from disk preserves the verified state hash and full admission.
    drop(dir);
    let reopened = GameRecordDirectory::open(root.path(), game_id).unwrap();
    let reopened_summary = admit_verified_full_record(&reopened, 12).unwrap();
    assert_eq!(reopened_summary, summary);
}

#[test]
fn admission_marker_matrix_covers_absence_null_historical_current_and_rejection() {
    let base = base_four_player_record_state("live-marker-matrix-001");
    let base_fmt = base_manifest_format();

    // State markers: (key, accept_null, manifest_checked, manifest_missing_maps_to, valid_versions, rejected_version, rejected_kind)
    let state_cases: &[(&str, bool, bool, Option<u64>, &[u64], u64)] = &[
        ("spell_mana_counts_version", true, false, None, &[1], 2),
        ("mana_origin_version", false, true, None, &[1], 2),
        ("mana_auto_payment_preference_version", false, true, None, &[1, 2, 3], 4),
        ("printed_mana_cost_version", false, true, None, &[1, 2, 3, 4], 5),
        ("mana_undo_version", true, false, None, &[2], 1),
        ("mana_undo_version", true, false, None, &[2], 3),
        ("qualified_attack_facts_version", true, false, None, &[1, 2, 3], 4),
        ("commander_damage_identity_version", true, true, Some(1), &[2], 1),
        ("unblocked_attacker_event_version", true, true, Some(0), &[1, 2], 3),
        ("ability_source_information_version", true, false, None, &[1, 2, 3, 4], 5),
        ("permanent_event_state_version", true, true, Some(0), &[1, 2], 3),
        ("unearth_leave_replacement_version", true, true, None, &[1], 2),
        ("departed_turn_boundary_version", true, true, None, &[1], 2),
    ];

    for &(key, accept_null, manifest_checked, missing_maps_to, valid_versions, rejected_version) in
        state_cases
    {
        // Absence.
        let mut absent_state = base.clone();
        absent_state.as_object_mut().unwrap().remove(key);
        let mut absent_fmt = base_fmt.clone();
        absent_fmt.as_object_mut().unwrap().remove(key);
        assert!(
            write_case_and_admit(&absent_state, &absent_fmt).0.is_ok(),
            "{key} absent must be accepted"
        );

        // Explicit null on state.
        let mut null_state = absent_state.clone();
        null_state[key] = Value::Null;
        let (null_res, _) = write_case_and_admit(&null_state, &absent_fmt);
        if accept_null {
            assert!(null_res.is_ok(), "{key} state null must be accepted");
        } else {
            assert_eq!(
                null_res.unwrap_err().kind(),
                io::ErrorKind::InvalidData,
                "{key} state null must be rejected as malformed"
            );
        }

        // Valid historical and current versions with manifest parity.
        for &version in valid_versions {
            let mut v_state = base.clone();
            v_state[key] = json!(version);
            let mut v_fmt = base_fmt.clone();
            if manifest_checked {
                v_fmt[key] = json!(version);
            }
            assert!(
                write_case_and_admit(&v_state, &v_fmt).0.is_ok(),
                "{key}={version} must be accepted"
            );
        }

        // Unsupported version (including `1` for `mana_undo_version` and `commander_damage_identity_version`).
        let mut bad_state = base.clone();
        bad_state[key] = json!(rejected_version);
        let mut bad_fmt = base_fmt.clone();
        if manifest_checked {
            bad_fmt[key] = json!(rejected_version);
        }
        assert_eq!(
            write_case_and_admit(&bad_state, &bad_fmt).0.unwrap_err().kind(),
            io::ErrorKind::Unsupported,
            "{key}={rejected_version} must be rejected as unsupported"
        );

        // Manifest parity mismatch when checked.
        if manifest_checked && missing_maps_to.is_some() {
            let mut mismatch_fmt = base_fmt.clone();
            mismatch_fmt[key] = json!(valid_versions[0]);
            assert_eq!(
                write_case_and_admit(&absent_state, &mismatch_fmt)
                    .0
                    .unwrap_err()
                    .kind(),
                io::ErrorKind::InvalidData,
                "{key} manifest mismatch must fail closed"
            );
        }
    }

    // Explicit `null` in `manifest.format` is accepted only for `unearth_leave_replacement_version`
    // and rejected for `departed_turn_boundary_version` and `commander_damage_identity_version`.
    let mut unearth_null_fmt = base_fmt.clone();
    unearth_null_fmt["unearth_leave_replacement_version"] = Value::Null;
    assert!(write_case_and_admit(&base, &unearth_null_fmt).0.is_ok());
    for key in ["departed_turn_boundary_version", "commander_damage_identity_version"] {
        let mut bad_null_fmt = base_fmt.clone();
        bad_null_fmt[key] = Value::Null;
        assert_eq!(
            write_case_and_admit(&base, &bad_null_fmt).0.unwrap_err().kind(),
            io::ErrorKind::InvalidData,
            "manifest.format.{key}: null must fail closed"
        );
    }

    // Companion-gated schedule marker: absent OK without companion, explicit null rejected.
    let mut no_concession = base.clone();
    let obj = no_concession.as_object_mut().unwrap();
    obj.remove("priority_concession_stabilization_version");
    obj.remove("priority_concession_resume_from");
    let mut no_concession_fmt = base_fmt.clone();
    no_concession_fmt
        .as_object_mut()
        .unwrap()
        .remove("priority_concession_stabilization_version");
    assert!(write_case_and_admit(&no_concession, &no_concession_fmt).0.is_ok());
    let mut null_concession = no_concession.clone();
    null_concession["priority_concession_stabilization_version"] = Value::Null;
    assert_eq!(
        write_case_and_admit(&null_concession, &no_concession_fmt)
            .0
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );

    // Config markers: absent OK, explicit null malformed, 1 OK, 2 unsupported.
    for key in ["mulligan_bottom_on_keep_version", "token_attack_history_version"] {
        let mut null_cfg = base.clone();
        null_cfg["config"][key] = Value::Null;
        assert_eq!(
            write_case_and_admit(&null_cfg, &base_fmt).0.unwrap_err().kind(),
            io::ErrorKind::InvalidData,
            "config.{key}: null must fail closed"
        );

        let mut v1_cfg = base.clone();
        v1_cfg["config"][key] = json!(1);
        assert!(
            write_case_and_admit(&v1_cfg, &base_fmt).0.is_ok(),
            "config.{key}=1 must be accepted"
        );

        let mut v2_cfg = base.clone();
        v2_cfg["config"][key] = json!(2);
        assert_eq!(
            write_case_and_admit(&v2_cfg, &base_fmt).0.unwrap_err().kind(),
            io::ErrorKind::Unsupported,
            "config.{key}=2 must be rejected as unsupported"
        );
    }
}

#[test]
fn admission_rejects_malformed_cross_field_attack_damage_battlefield_events_and_schedule() {
    let base = base_four_player_record_state("live-malformed-001");
    let fmt = base_manifest_format();

    let invalid_cases: Vec<(&str, io::ErrorKind, Box<dyn Fn(&mut Value)>)> = vec![
        (
            "attack mirror mismatch",
            io::ErrorKind::InvalidData,
            Box::new(|s| {
                s["cards"]["atk_b"]["attacking"] = json!("C");
            }),
        ),
        (
            "detached_blocker_ids explicit null",
            io::ErrorKind::InvalidData,
            Box::new(|s| {
                s["combat"]["detached_blocker_ids"] = Value::Null;
            }),
        ),
        (
            "detached_blocker_ids unsorted",
            io::ErrorKind::InvalidData,
            Box::new(|s| {
                s["combat"]["detached_blocker_ids"] = json!(["z", "a"]);
            }),
        ),
        (
            "uninitialized damage step with nonzero index",
            io::ErrorKind::InvalidData,
            Box::new(|s| {
                s["combat"]["damage_step_initialized"] = json!(false);
                s["combat"]["damage_step_index"] = json!(1);
            }),
        ),
        (
            "uninitialized damage step with assignments",
            io::ErrorKind::InvalidData,
            Box::new(|s| {
                s["combat"]["damage_step_initialized"] = json!(false);
                s["combat"]["first_strike_step"] = json!(false);
                s["combat"]["ordinary_second_damage_combatants"] = json!([]);
            }),
        ),
        (
            "ordinary-only damage step with second-step combatants",
            io::ErrorKind::InvalidData,
            Box::new(|s| {
                s["combat"]["first_strike_step"] = json!(false);
            }),
        ),
        (
            "broken reciprocal battlefield attachment",
            io::ErrorKind::InvalidData,
            Box::new(|s| {
                s["cards"]["atk_b"]["attachments"] = json!([]);
            }),
        ),
        (
            "acquired_control_turn_count exceeds turn_sequence",
            io::ErrorKind::InvalidData,
            Box::new(|s| {
                s["cards"]["atk_b"]["acquired_control_turn_count"] = json!(99);
            }),
        ),
        (
            "active continuous_effects entry unsupported",
            io::ErrorKind::Unsupported,
            Box::new(|s| {
                s["continuous_effects"] = json!([{ "id": "ce1" }]);
            }),
        ),
        (
            "unearthed outside battlefield",
            io::ErrorKind::InvalidData,
            Box::new(|s| {
                s["cards"]["cmd_a"]["unearthed"] = json!(true);
            }),
        ),
        (
            "negative shield counter",
            io::ErrorKind::InvalidData,
            Box::new(|s| {
                s["cards"]["atk_b"]["counters"] = json!({ "shield": -1 });
            }),
        ),
        (
            "concession resume pointing to live seat",
            io::ErrorKind::InvalidData,
            Box::new(|s| {
                s["priority_concession_resume_from"] = json!("A");
            }),
        ),
        (
            "eliminated_players mismatch",
            io::ErrorKind::InvalidData,
            Box::new(|s| {
                s["eliminated_players"] = json!([]);
            }),
        ),
        (
            "departed_life mismatch",
            io::ErrorKind::InvalidData,
            Box::new(|s| {
                s["departed_life"] = json!({ "D": 12 });
            }),
        ),
        (
            "strict_mana false unsupported",
            io::ErrorKind::Unsupported,
            Box::new(|s| {
                s["config"]["strict_mana"] = json!(false);
            }),
        ),
        (
            "mana_provenance_v1 unknown key malformed",
            io::ErrorKind::InvalidData,
            Box::new(|s| {
                s["players"]["A"]["stats"]["mana_provenance_v1"][0]["unexpected"] = json!(true);
            }),
        ),
    ];

    for (label, expected_kind, mutate) in invalid_cases {
        let mut altered = base.clone();
        mutate(&mut altered);
        let err = write_case_and_admit(&altered, &fmt)
            .0
            .unwrap_err();
        assert_eq!(err.kind(), expected_kind, "{label}: {err}");
    }
}

#[test]
fn live_native_game_combat_save_cold_reopen_and_continue_with_first_strike_and_double_strike() {
    let catalog = native_catalog();
    let mut game = native_fixture(
        Arc::clone(&catalog),
        &[40, 40],
        vec![
            battlefield_card(KNIGHT, A, A, false),
            battlefield_card(DOUBLE, A, A, false),
            battlefield_card(BODY, B, B, false),
        ],
    );
    let first = find_object(&game, A, KNIGHT);
    let double = find_object(&game, A, DOUBLE);
    let blocker = find_object(&game, B, BODY);

    // Declare attackers with foreign-pilot and stale-revision rejection checks.
    let attack = attack_command(&mut game, &[(first, B), (double, B)]);
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    assert!(game.observe(Viewer::Spectator).unwrap().decision.is_none());
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
    let mut foreign = attack.clone();
    foreign.pilot = B;
    assert!(game.submit(&foreign).is_err());
    let mut stale = attack.clone();
    stale.expected_revision += 1;
    assert!(game.submit(&stale).is_err());
    assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), before);

    game.submit(&attack).unwrap();

    // Save -> cold reopen -> declare blockers.
    let (mut game, _) = cold_reopen_game(&catalog, &game);
    block_players(&mut game, &[(blocker, first)]);

    // Save -> cold reopen -> first-strike combat damage step.
    let (mut game, _) = cold_reopen_game(&catalog, &game);
    let first_damage = advance_to_damage(&mut game);
    assert!(first_damage
        .events
        .iter()
        .any(|event| matches!(event.kind, EventKind::Damage { combat: true, .. })));
    assert_eq!(public_damage_step(game.snapshot().state()), (1, true));
    assert_eq!(game.snapshot().state().player(B).unwrap().life, 39);
    assert_eq!(
        game.snapshot().state().card(blocker.id).unwrap().zone,
        Zone::Graveyard
    );
    assert_eq!(
        game.snapshot().state().object(first).unwrap().marked_damage,
        0
    );

    // Save -> cold reopen -> ordinary second combat damage step -> continue.
    let (mut game, _) = cold_reopen_game(&catalog, &game);
    let second_damage = advance_next_damage(&mut game);
    assert!(second_damage
        .events
        .iter()
        .any(|event| matches!(event.kind, EventKind::Damage { combat: true, .. })));
    assert_eq!(public_damage_step(game.snapshot().state()), (2, false));
    assert_eq!(game.snapshot().state().player(B).unwrap().life, 38);
    assert_eq!(
        game.snapshot().state().object(first).unwrap().zone,
        Zone::Battlefield
    );

    let (game, _) = cold_reopen_game(&catalog, &game);
    assert!(game.decision_owner().is_some());
}

#[test]
fn live_native_game_four_player_commander_elimination_save_reopen_and_continue() {
    let catalog = native_catalog();
    let mut game = native_fixture(
        Arc::clone(&catalog),
        &[40, 40, 40, 10],
        vec![
            battlefield_card(COMMANDER, A, A, true),
            battlefield_card(HEAVY, A, A, false),
            battlefield_card(BODY, A, A, false),
            battlefield_card(LIGHT_COMMANDER, D, D, true),
            battlefield_card(REACH, B, C, false),
            battlefield_card(TOUGH, A, B, false),
        ],
    );
    let commander = find_object(&game, A, COMMANDER);
    let ordinary = find_object(&game, A, HEAVY);
    let body = find_object(&game, A, BODY);
    let borrowed = find_object(&game, C, REACH);
    let returned = find_object(&game, B, TOUGH);
    let physical = game
        .snapshot()
        .state()
        .object(commander)
        .unwrap()
        .commander
        .unwrap();

    let attack = attack_command(&mut game, &[(commander, B), (ordinary, C), (body, D)]);
    game.submit(&attack).unwrap();

    // Save -> cold reopen before blocker declarations, then persist mid-round.
    let (mut game, _) = cold_reopen_game(&catalog, &game);
    advance_to_offer(&mut game, &Action::DeclareBlockers);
    assert_eq!(game.decision_owner(), Some(B));
    block_players(&mut game, &[]);

    let (mut game, _) = cold_reopen_game(&catalog, &game);
    for expected_actor in [C, D] {
        advance_to_offer(&mut game, &Action::DeclareBlockers);
        assert_eq!(game.decision_owner(), Some(expected_actor));
        block_players(&mut game, &[]);
    }

    advance_to_damage(&mut game);
    let (mut game, _) = cold_reopen_game(&catalog, &game);
    let snapshot = game.snapshot();
    let state = snapshot.state();
    assert_eq!(state.player(B).unwrap().life, 19);
    assert_eq!(
        state.player(B).unwrap().commander_damage.get(&physical),
        Some(&21)
    );
    assert!(!state.player(B).unwrap().in_game);
    assert_eq!(state.player(C).unwrap().life, 19);
    assert!(state.player(C).unwrap().commander_damage.is_empty());
    assert_eq!(state.player(D).unwrap().life, 8);
    assert!(state.player(D).unwrap().commander_damage.is_empty());
    assert_eq!(state.card(borrowed.id).unwrap().zone, Zone::Outside);
    assert_eq!(state.card(returned.id).unwrap().controller, A);
    assert!(state.result().is_none());
    assert_eq!(game.decision_owner(), Some(A));

    // Continue with a legal pass after cold reopen.
    let pass = offer_command(&game, &Action::Pass);
    let next = game.submit(&pass).unwrap();
    assert_eq!(next.revision, pass.expected_revision + 1);
}

#[test]
fn live_mana_combat_end_and_schedule_cold_reopen_continuation() {
    let root = tempfile::tempdir().unwrap();
    let game_id = "live-end-combat-001";
    let mut state = base_four_player_record_state(game_id);
    state["step"] = json!("end_combat");
    state["phase_index"] = json!(8);
    state["combat"]["damage_step_initialized"] = json!(false);
    state["combat"]["damage_step_index"] = json!(0);
    state["combat"]["first_strike_step"] = json!(false);
    state["combat"]["ordinary_second_damage_combatants"] = json!([]);
    state["combat"]["damage_assignments"] = json!([]);
    let format = base_manifest_format();

    let (mut owner, before_hash) = write_record(root.path(), game_id, &state, &format);
    assert!(admit_verified_full_record(&owner, 12).is_ok());

    let before = owner.read_verified_checkpoint().unwrap();
    assert_eq!(before.state_hash(), before_hash);

    let boundary = StepManaBoundary {
        phase: "combat".into(),
        step: "end_combat".into(),
        turn_sequence: 3,
        revision: 12,
        event_sequence: 50,
        active_player: Some("A".into()),
        turn_order: vec!["A".into(), "B".into(), "C".into(), "D".into()],
        reason: "combat_end".into(),
    };
    let mana_players = vec![
        ("A".to_owned(), state["players"]["A"].clone()),
        ("B".to_owned(), state["players"]["B"].clone()),
        ("C".to_owned(), state["players"]["C"].clone()),
        ("D".to_owned(), state["players"]["D"].clone()),
    ];
    let mana_change = prepare_step_mana(&boundary, &mana_players, &BTreeMap::new()).unwrap();
    assert_eq!(mana_change.players[0].1["mana_pool"]["R"], 0);
    assert!(
        mana_change.players[0].1["stats"]
            .get("mana_provenance_v1")
            .is_none()
    );
    let combat_end =
        prepare_combat_end(&before, &boundary, mana_change.event_sequence, None).unwrap();
    assert_eq!(
        combat_end.event.details["defending_players"],
        json!(["B", "C", "D"])
    );

    let mut draft = before.draft();
    let mut staged_players = state["players"].clone();
    for (seat, updated) in &mana_change.players {
        staged_players[seat] = updated.clone();
    }
    draft.set("players", &staged_players).unwrap();
    combat_end.apply(&before, &mut draft).unwrap();
    let encoded = draft.encode().unwrap();
    let manifest_bytes = serde_json::to_vec(&json!({
        "schema_version": 3,
        "game_id": game_id,
        "final_state_hash": encoded.state_hash,
        "format": format,
    }))
    .unwrap();
    owner
        .commit(RecordUpdate {
            previous_state_hash: before.state_hash(),
            manifest: &manifest_bytes,
            checkpoint: &encoded.bytes,
            journals: std::array::from_fn(|_| JournalUpdate::Unchanged),
        })
        .unwrap();

    // Cold reopen and re-run full admission over the post-combat checkpoint.
    drop(owner);
    let reopened = GameRecordDirectory::open(root.path(), game_id).unwrap();
    let summary = admit_verified_full_record(&reopened, 12).unwrap();
    assert_eq!(summary.state_hash, encoded.state_hash);
    assert_eq!(summary.attachment_link_count, 1);

    // Extra combat schedules beginning_combat before postcombat_main.
    let sched_state: TurnAdvanceState = serde_json::from_value(json!({
        "phase": "combat",
        "step": "end_combat",
        "phase_index": 8,
        "turn_sequence": 3,
        "extra_combat_phases": 1,
    }))
    .unwrap();
    let plan = serde_json::to_value(sched_state.advance().unwrap()).unwrap();
    assert_eq!(plan["finish_combat"], true);
    assert_eq!(plan["entry"]["step"], "beginning_combat");
    let next_sched: TurnAdvanceState = serde_json::from_value(plan["schedule"].clone()).unwrap();
    let post = serde_json::to_value(next_sched.advance().unwrap()).unwrap();
    assert_eq!(post["entry"]["phase"], "postcombat_main");
    assert_eq!(post["entry"]["step"], "main");
}

#[test]
fn private_redaction_for_observer_browser_view_and_event_trace_levels() {
    const GAME: &str = "live-privacy-001";
    const FINGERPRINT: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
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
                "unexpected handoff in privacy test",
            ))
        }
    }

    let temp = tempfile::tempdir().unwrap();
    let dir = temp.path().join(GAME);
    fs::create_dir(&dir).unwrap();
    let mut decisions = PriorityDecisions::new(0);
    decisions
        .issue(PriorityIssue {
            actor: "A",
            revision: 0,
            allowed_actions: vec!["pass".into()],
            payload: serde_json::value::to_raw_value(&json!({
                "stack": [],
                "legal": { "actions": [{ "id": "pass", "action": "pass" }] },
                "yield_modes": ["none"],
            }))
            .unwrap(),
            control: PriorityControl {
                actor_in_game: true,
                controller: None,
            },
        })
        .unwrap();
    let state = json!({
        "game_id": GAME,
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
            "A": { "in_game": true },
            "B": { "in_game": true },
            "C": { "in_game": true },
            "D": { "in_game": false },
        },
        "cards": {},
        "stack": [],
        "combat": {},
        "events": [],
        "capabilities": {},
        "pending_decision": decisions.pending(),
        "ref_counters": { "decision": decisions.counter() },
        "opportunity_sequence": 0,
        "action_opportunities": [],
    });
    let hash = sha256(&serde_json::to_vec(&state).unwrap());
    fs::write(
        dir.join("manifest.json"),
        serde_json::to_vec(&json!({
            "schema_version": 3,
            "game_id": GAME,
            "final_state_hash": hash,
            "status": "created",
            "semantics_fingerprint": FINGERPRINT,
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
            "state": state,
        }))
        .unwrap(),
    )
    .unwrap();

    let game = NativePriorityGame::open(temp.path(), GAME, NoAdvanceRules).unwrap();
    assert!(game.priority_grant("pilot:A").is_some());
    for principal in ["pilot:B", "pilot:C", "pilot:D", "spectator"] {
        assert!(game.priority_grant(principal).is_none());
    }

    let mut view = ResidentBrowserView::default();
    let view_a = view.observe(&game, Some("A"), "seat-a", true).unwrap();
    assert!(view_a["packet"]["state"]["players"]["A"].get("hand").is_some());
    for other in ["B", "C", "D"] {
        assert!(view_a["packet"]["state"]["players"][other].get("hand").is_none());
    }
    assert_eq!(view_a["packet"]["decision"]["actor"], "A");

    let view_b = view.observe(&game, Some("B"), "seat-b", true).unwrap();
    assert!(view_b["packet"]["state"]["players"]["B"].get("hand").is_some());
    for other in ["A", "C", "D"] {
        assert!(view_b["packet"]["state"]["players"][other].get("hand").is_none());
    }
    assert_eq!(view_b["packet"]["decision"], Value::Null);

    let view_spec = view.observe(&game, None, "spectator", true).unwrap();
    assert_eq!(view_spec["packet"]["decision"], Value::Null);
    for seat in ["A", "B", "C", "D"] {
        assert!(view_spec["packet"]["state"]["players"][seat].get("hand").is_none());
    }

    // Event trace redaction preserves visibility and omits summary at Standard/Minimal with details.
    let mut details = serde_json::Map::new();
    details.insert("amount".into(), json!(3));
    let event = GameEvent {
        id: 77,
        revision: 12,
        turn: 3,
        active_player: Some("A".into()),
        phase: "combat".into(),
        step: "combat_damage".into(),
        actor: Some("A".into()),
        code: "combat.damage".into(),
        details,
        visibility: vec!["A".into(), "B".into(), "C".into(), "D".into()],
        importance: 2,
        changed_objects: vec!["atk_b".into()],
        changed_players: vec!["B".into()],
        summary: "Private summary redacted outside debug".into(),
    };
    assert!(event.trace_row(TraceLevel::Debug).unwrap().get("summary").is_some());
    for level in [TraceLevel::Standard, TraceLevel::Minimal] {
        let row = event.trace_row(level).unwrap();
        assert!(row.get("summary").is_none());
        assert_eq!(row["visibility"], json!(["A", "B", "C", "D"]));
        assert_eq!(row["details"]["amount"], 3);
    }
}
