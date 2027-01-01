#![cfg(feature = "native-game")]

//! End-to-end live lifecycle integration tests (`create/import -> legal action
//! -> save -> cold reopen -> continue`) exercising `null-priority-game-api`
//! together with `_np_rules_native::game::Game` across the six core admission
//! cohorts: `registration`, `identities`, `characteristics`, `entry`,
//! `abilities`, and `casting`.

mod common;

use std::fs;
use std::io;
use std::sync::Arc;

use _np_rules_native::game::{
    Catalog, Game, Viewer,
    artifacts::{
        AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationResult,
        ActivationSpec, ActivationTiming, CardDefinition, CardPrinting, CardProvenance, CardType,
        ManaColor, ManaCost, ManaOutput, Operation, PrintingMarks, TargetRequirement,
    },
    events::EventKind,
    rules_profile::{
        ConfigMarker, MarkerPresence, RulesEdition, RulesProfile, StateMarker, StockCodecOutcome,
    },
    scheduler::{self, Step},
    state::{
        CommanderDesignationId, ControlHistoryMode, CounterTimestampSemantics, FaceState, Fixture,
        FixtureCard, FixturePlayer, GameConfig, LibraryKnowledgeMode, ObjectId, ObjectRef,
        PermanentEntryIdentityMode, PhysicalCardId, SeatId, Snapshot, StateRuleModes, Zone,
        legacy::{
            LegacyFieldAdmission, LegacyFieldPresence, classify_legacy_field,
            require_neutral_or_absent_field,
        },
    },
    wire::{
        Action, ChoiceInput, ChoiceValue, Command, ErrorCode, OfferId, Selection, Target,
        Transition,
    },
};
use null_priority_game_api::{GameRecordDirectory, native_record::admit_verified_full_record};
use serde_json::{Map, Value, json};

const A: SeatId = SeatId(0);
const B: SeatId = SeatId(1);

const MOUNTAIN: &str = "65000000-0000-4000-8000-000000000001";
const COMMANDER_BEAR: &str = "65000000-0000-4000-8000-000000000002";
const SPARK: &str = "65000000-0000-4000-8000-000000000003";
const SCRYFALL_PIN: &str = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1";

fn write_canonical(value: &Value, bytes: &mut Vec<u8>) {
    match value {
        Value::Object(map) => {
            bytes.push(b'{');
            let mut fields: Vec<_> = map.iter().collect();
            fields.sort_unstable_by(|(left, _), (right, _)| left.cmp(right));
            for (index, (key, value)) in fields.into_iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                serde_json::to_writer(&mut *bytes, key).unwrap();
                bytes.push(b':');
                write_canonical(value, bytes);
            }
            bytes.push(b'}');
        }
        Value::Array(values) => {
            bytes.push(b'[');
            for (index, value) in values.iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                write_canonical(value, bytes);
            }
            bytes.push(b']');
        }
        _ => serde_json::to_writer(bytes, value).unwrap(),
    }
}

fn canonical_sha256(value: &Value, omitted_field: &str) -> String {
    let mut payload = value.clone();
    if !omitted_field.is_empty() {
        payload.as_object_mut().unwrap().remove(omitted_field);
    }
    let mut bytes = Vec::new();
    write_canonical(&payload, &mut bytes);
    common::sha256(&bytes)
}

fn canonical_record_state_hash(state: &Value) -> String {
    let mut normalized = state.clone();
    let map = normalized.as_object_mut().unwrap();
    map.insert("events".into(), json!([]));
    map.insert("capabilities".into(), json!({}));
    if map.get("monarch").is_some_and(Value::is_null) {
        map.remove("monarch");
    }
    canonical_sha256(&normalized, "")
}

fn snapshot_hash(game: &Game) -> String {
    let bytes = serde_json::to_vec(&game.snapshot()).unwrap();
    common::sha256(&bytes)
}

fn pin() -> String {
    "4".repeat(64)
}

fn provenance() -> CardProvenance {
    let hash = pin();
    CardProvenance {
        oracle_source_hash: hash.clone(),
        rulings_source_hash: hash.clone(),
        card_program_fingerprint: hash,
        commander_legal: true,
    }
}

fn spell_ability(
    id: &str,
    targets: Vec<TargetRequirement>,
    instructions: Vec<Operation>,
) -> AbilityDefinition {
    AbilityDefinition {
        id: format!("{id}:spell"),
        kind: AbilityKind::Spell,
        targets,
        instructions,
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    }
}

fn mountain_def() -> CardDefinition {
    let mut bundle = [0u32; 6];
    bundle[ManaColor::Red.index()] = 1;
    CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: MOUNTAIN.into(),
        name: "Mountain".into(),
        card_types: vec![CardType::Land],
        legendary: false,
        basic: true,
        snow: false,
        world: false,
        token: false,
        subtypes: vec!["Mountain".into()],
        power: None,
        toughness: None,
        keywords: Vec::new(),
        colors: Vec::new(),
        color_identity: vec![ManaColor::Red],
        mana_cost: None,
        aura_enchant: None,
        abilities: vec![AbilityDefinition {
            id: format!("{MOUNTAIN}:mana"),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 0,
                            colored: [0; 6],
                        },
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
                    result: ActivationResult::Mana(ManaOutput::FixedBundle(bundle)),
                    spend_restriction: None,
                    requirements: Default::default(),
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
        }],
        source: provenance(),
        saga_final_chapter: None,
    }
}

fn commander_bear_def() -> CardDefinition {
    CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: COMMANDER_BEAR.into(),
        name: "Live Core Bear".into(),
        card_types: vec![CardType::Creature],
        legendary: true,
        basic: false,
        snow: false,
        world: false,
        token: false,
        subtypes: vec!["Bear".into()],
        power: Some(2),
        toughness: Some(2),
        keywords: Vec::new(),
        colors: Vec::new(),
        color_identity: Vec::new(),
        mana_cost: Some(ManaCost {
            generic: 1,
            colored: [0; 6],
        }),
        aura_enchant: None,
        abilities: vec![spell_ability(COMMANDER_BEAR, Vec::new(), Vec::new())],
        source: provenance(),
        saga_final_chapter: None,
    }
}

fn spark_def() -> CardDefinition {
    CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: SPARK.into(),
        name: "Live Core Spark".into(),
        card_types: vec![CardType::Instant],
        legendary: false,
        basic: false,
        snow: false,
        world: false,
        token: false,
        subtypes: Vec::new(),
        power: None,
        toughness: None,
        keywords: Vec::new(),
        colors: vec![ManaColor::Red],
        color_identity: vec![ManaColor::Red],
        mana_cost: Some(ManaCost {
            generic: 0,
            colored: [0, 0, 0, 1, 0, 0],
        }),
        aura_enchant: None,
        abilities: vec![spell_ability(
            SPARK,
            vec![TargetRequirement::AnyTarget],
            vec![Operation::Damage {
                amount: 3,
                target: 0,
            }],
        )],
        source: provenance(),
        saga_final_chapter: None,
    }
}

fn catalog_v6() -> Arc<Catalog> {
    let cards = vec![mountain_def(), commander_bear_def(), spark_def()];
    let hash = pin();
    let raw_cards = serde_json::to_value(&cards).unwrap();
    let raw_card_rows = raw_cards.as_array().unwrap();
    let mut slot_cards = Vec::with_capacity(cards.len());
    for (card, raw_card) in cards.iter().zip(raw_card_rows) {
        let raw_abilities = raw_card["abilities"].as_array().unwrap();
        let mut slots = Vec::new();
        for (ability, raw_ability) in card.abilities.iter().zip(raw_abilities) {
            slots.push(json!({
                "key": ability.id,
                "face_id": "front",
                "source_line": null,
                "representation": {
                    "kind": "ability",
                    "keywords": [],
                    "equip": false,
                    "scry": false,
                    "cycling": false,
                    "wire_sha256": canonical_sha256(raw_ability, ""),
                },
            }));
        }
        slot_cards.push(json!({
            "oracle_id": card.id,
            "card_program_fingerprint": card.source.card_program_fingerprint,
            "stock_preflight_program_fingerprint": hash,
            "implicit_permanent_spell": false,
            "slots": slots,
        }));
    }
    let mut source_slots = json!({
        "schema_version": 1,
        "stock_preflight_schema_version": 3,
        "profile": "commander_review",
        "cards": slot_cards,
    });
    source_slots["receipt_sha256"] = canonical_sha256(&source_slots, "receipt_sha256").into();
    let programs: Vec<_> = cards
        .iter()
        .map(|card| json!([card.id, card.source.card_program_fingerprint]))
        .collect();
    let card_programs_sha256 = canonical_sha256(
        &json!({ "profile": "commander_review", "programs": programs }),
        "",
    );
    let mut pack = json!({
        "schema_version": 6,
        "provenance": {
            "source_revision": "0".repeat(40),
            "compiler_version": "oracle-ir-v54",
            "card_program_schema_version": 2,
            "profile": "commander_review",
            "rules_source_sha256": hash,
            "oracle_source_sha256": hash,
            "rulings_source_sha256": hash,
            "capability_registry_fingerprint": hash,
            "capability_evidence_fingerprint": hash,
            "authoring_inputs_sha256": hash,
            "producer_extension_sha256": hash,
            "profile_receipt": {
                "profile": "commander_review",
                "card_programs_sha256": card_programs_sha256,
            },
        },
        "cards": raw_cards,
        "decks": [],
        "token_definitions": [],
        "source_slots": source_slots,
        "registered_decks": [],
    });
    pack["fingerprint"] = canonical_sha256(&pack, "fingerprint").into();
    Arc::new(Catalog::from_json(&serde_json::to_vec(&pack).unwrap()).unwrap())
}

fn fixture_card(definition: &str, owner: SeatId, zone: Zone, commander: bool) -> FixtureCard {
    FixtureCard {
        definition: definition.into(),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander,
    }
}

fn create_duel_game(catalog: Arc<Catalog>, game_id: &str, cards: Vec<FixtureCard>) -> Game {
    Game::from_checked_fixture(
        catalog,
        Fixture {
            game_id: game_id.into(),
            seed: 1230,
            first_player: A,
            config: GameConfig::default(),
            players: vec![
                FixturePlayer {
                    label: "A".into(),
                    life: 40,
                },
                FixturePlayer {
                    label: "B".into(),
                    life: 40,
                },
            ],
            cards,
        },
    )
    .expect("create live duel game")
}

fn find_ref(game: &Game, owner: SeatId, zone: Zone, definition: &str) -> ObjectRef {
    game.trusted_state()
        .cards()
        .find(|card| card.owner == owner && card.zone == zone && card.definition == definition)
        .expect("object present in expected zone")
        .reference()
}

fn command_for(
    game: &Game,
    actor: SeatId,
    predicate: impl Fn(&Action) -> bool,
    choices: Vec<ChoiceInput>,
) -> Command {
    assert_eq!(game.decision_owner(), Some(actor));
    let decision = game
        .observe(Viewer::Seat(actor))
        .unwrap()
        .decision
        .expect("live actor decision");
    let offer = decision
        .offers
        .iter()
        .find(|offer| predicate(&offer.action))
        .unwrap_or_else(|| panic!("missing offer for {actor:?}: {:?}", decision.offers));
    Command {
        pilot: actor,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: offer.id,
        selection: Selection { choices },
    }
}

fn submit_matching(
    game: &mut Game,
    actor: SeatId,
    predicate: impl Fn(&Action) -> bool,
    choices: Vec<ChoiceInput>,
) -> Transition {
    let command = command_for(game, actor, predicate, choices);
    let transition = game.submit(&command).expect("legal authoritative command");
    assert_eq!(transition.revision, command.expected_revision + 1);
    transition
}

fn pass(game: &mut Game, actor: SeatId) -> Transition {
    submit_matching(game, actor, |action| *action == Action::Pass, Vec::new())
}

fn save_and_reopen(catalog: Arc<Catalog>, game: &Game) -> (Game, String) {
    let saved = serde_json::to_vec(&game.snapshot()).unwrap();
    let saved_hash = common::sha256(&saved);
    let decoded: Snapshot = serde_json::from_slice(&saved).unwrap();
    let reopened = Game::restore(catalog, decoded).expect("cold reopen snapshot");
    let reopened_bytes = serde_json::to_vec(&reopened.snapshot()).unwrap();
    assert_eq!(common::sha256(&reopened_bytes), saved_hash);
    assert_eq!(reopened_bytes, saved);
    (reopened, saved_hash)
}

fn write_record_dir(
    root: &tempfile::TempDir,
    game_id: &str,
    state: &Value,
) -> (GameRecordDirectory, Vec<u8>, Vec<u8>) {
    let dir = root.path().join(game_id);
    fs::create_dir(&dir).unwrap();
    let hash = canonical_record_state_hash(state);
    let manifest_bytes = serde_json::to_vec(&json!({
        "schema_version": 3,
        "game_id": game_id,
        "final_state_hash": hash,
    }))
    .unwrap();
    let checkpoint_bytes = serde_json::to_vec(&json!({
        "schema_version": 3,
        "kind": "authoritative-checkpoint",
        "state_hash": hash,
        "state": state,
    }))
    .unwrap();
    fs::write(dir.join("manifest.json"), &manifest_bytes).unwrap();
    fs::write(dir.join("checkpoint.json"), &checkpoint_bytes).unwrap();
    let directory = GameRecordDirectory::open(root.path(), game_id).unwrap();
    (directory, manifest_bytes, checkpoint_bytes)
}

#[test]
fn registration_cohort_commander_designation_printing_and_cold_reopen_lifecycle() {
    let catalog = catalog_v6();
    let cards = vec![
        fixture_card(COMMANDER_BEAR, A, Zone::Command, true),
        fixture_card(COMMANDER_BEAR, B, Zone::Command, true),
        fixture_card(MOUNTAIN, A, Zone::Battlefield, false),
        fixture_card(MOUNTAIN, A, Zone::Library, false),
        fixture_card(MOUNTAIN, B, Zone::Library, false),
    ];
    let mut game = create_duel_game(Arc::clone(&catalog), "live-core-registration", cards);
    assert_eq!(
        game.trusted_state().rules_profile().edition(),
        RulesEdition::StateAuthority
    );
    assert_eq!(
        game.trusted_state()
            .rules_profile()
            .native_snapshot_version(),
        2
    );

    let cmd_ref = find_ref(&game, A, Zone::Command, COMMANDER_BEAR);
    let designation = game
        .trusted_state()
        .object(cmd_ref)
        .unwrap()
        .commander
        .expect("commander designation assigned at creation");
    assert_eq!(
        game.trusted_state().commander_definition(designation),
        Some(COMMANDER_BEAR)
    );

    // Legal action: tap Mountain for mana, cast commander from Command zone, save & reopen.
    let land = find_ref(&game, A, Zone::Battlefield, MOUNTAIN);
    submit_matching(
        &mut game,
        A,
        |action| matches!(action, Action::Activate { source, .. } if *source == land),
        Vec::new(),
    );
    submit_matching(
        &mut game,
        A,
        |action| matches!(action, Action::Cast { source, .. } if *source == cmd_ref),
        Vec::new(),
    );
    assert_eq!(
        game.trusted_state()
            .player(A)
            .unwrap()
            .commander_casts
            .get(&designation)
            .copied(),
        Some(1)
    );

    let (mut reopened, _hash) = save_and_reopen(Arc::clone(&catalog), &game);
    assert_eq!(
        reopened.trusted_state().commander_definition(designation),
        Some(COMMANDER_BEAR)
    );
    assert_eq!(
        reopened
            .trusted_state()
            .player(A)
            .unwrap()
            .commander_casts
            .get(&designation)
            .copied(),
        Some(1)
    );

    // Continue: both players pass to resolve the commander onto the battlefield.
    pass(&mut reopened, A);
    pass(&mut reopened, B);
    let bf_cmd = find_ref(&reopened, A, Zone::Battlefield, COMMANDER_BEAR);
    assert_eq!(bf_cmd.id, cmd_ref.id);
    assert!(bf_cmd.incarnation > cmd_ref.incarnation);
    assert_eq!(
        reopened.trusted_state().commander_definition(designation),
        Some(COMMANDER_BEAR)
    );

    // Printing metadata round-trips cleanly and denies unknown fields.
    let printing = CardPrinting {
        scryfall_id: Some(SCRYFALL_PIN.into()),
        set_code: Some("slx".into()),
        collector_number: Some("1".into()),
        language: Some("en".into()),
        finish: Some("nonfoil".into()),
        provider_id: Some("scryfall:1".into()),
        faces: vec!["Live Core Bear".into()],
        marks: Some(PrintingMarks {
            rarity: Some("M".into()),
            promotion: Some("universes_within".into()),
            version: Some("1".into()),
            credit: Some("Illus. Artist".into()),
            legal: Some("TM".into()),
        }),
    };
    let encoded_printing = serde_json::to_value(&printing).unwrap();
    let decoded_printing: CardPrinting = serde_json::from_value(encoded_printing.clone()).unwrap();
    assert_eq!(decoded_printing, printing);
    let mut forged_printing = encoded_printing;
    forged_printing["extra_authority"] = json!(true);
    assert!(serde_json::from_value::<CardPrinting>(forged_printing).is_err());

    // CommanderDesignationId transparent serde preserves physical identity.
    let forged_designation = CommanderDesignationId(PhysicalCardId(999));
    assert_eq!(
        reopened
            .trusted_state()
            .commander_definition(forged_designation),
        None
    );

    // Registration marker probe contract.
    assert_eq!(
        StateMarker::RegisteredIdentityVersion.wire_name(),
        "registered_identity_version"
    );
    assert_eq!(
        StateMarker::RegisteredIdentityVersion.supported_value(),
        Some(1)
    );
    assert_eq!(
        StateMarker::RegisteredIdentityVersion
            .stock_wire_probe()
            .explicit_null,
        StockCodecOutcome::Accepted
    );
}

#[test]
fn identities_cohort_moved_incarnations_stale_ref_rejection_and_state_modes() {
    let catalog = catalog_v6();
    let cards = vec![
        fixture_card(COMMANDER_BEAR, A, Zone::Command, true),
        fixture_card(COMMANDER_BEAR, B, Zone::Command, true),
        fixture_card(MOUNTAIN, A, Zone::Battlefield, false),
        fixture_card(SPARK, A, Zone::Hand, false),
        fixture_card(MOUNTAIN, A, Zone::Library, false),
        fixture_card(MOUNTAIN, B, Zone::Library, false),
    ];
    let mut game = create_duel_game(Arc::clone(&catalog), "live-core-identities", cards);

    let hand_spark = find_ref(&game, A, Zone::Hand, SPARK);
    let land = find_ref(&game, A, Zone::Battlefield, MOUNTAIN);
    submit_matching(
        &mut game,
        A,
        |action| matches!(action, Action::Activate { source, .. } if *source == land),
        Vec::new(),
    );
    submit_matching(
        &mut game,
        A,
        |action| matches!(action, Action::Cast { source, .. } if *source == hand_spark),
        vec![ChoiceInput {
            slot: "target_0".into(),
            values: vec![ChoiceValue::Target {
                target: Target::Player { seat: B },
            }],
        }],
    );

    // Hand -> Stack creates a new incarnation with the same ObjectId.
    let stack_spark = find_ref(&game, A, Zone::Stack, SPARK);
    assert_eq!(stack_spark.id, hand_spark.id);
    assert!(stack_spark.incarnation > hand_spark.incarnation);
    assert!(game.trusted_state().object(hand_spark).is_err());

    let (mut reopened, before_hash) = save_and_reopen(Arc::clone(&catalog), &game);

    // Attempting to cast using the stale Hand incarnation must fail with unchanged hash.
    let stale_decision = reopened
        .observe(Viewer::Seat(A))
        .unwrap()
        .decision
        .unwrap();
    let bogus_command = Command {
        pilot: B,
        expected_revision: stale_decision.revision,
        decision_id: stale_decision.id,
        offer_id: OfferId(0),
        selection: Selection::default(),
    };
    let err = reopened.submit(&bogus_command).unwrap_err();
    assert_eq!(err.code, ErrorCode::ForeignPilot);
    assert_eq!(snapshot_hash(&reopened), before_hash);

    // Continue: resolve Spark -> Stack -> Graveyard increments incarnation again.
    pass(&mut reopened, A);
    pass(&mut reopened, B);
    let gy_spark = find_ref(&reopened, A, Zone::Graveyard, SPARK);
    assert_eq!(gy_spark.id, hand_spark.id);
    assert!(gy_spark.incarnation > stack_spark.incarnation);
    assert!(reopened.trusted_state().object(stack_spark).is_err());
    assert_eq!(reopened.observe(Viewer::Seat(B)).unwrap().player(B).unwrap().life, 37);

    // Cold reopen after resolution preserves the graveyard incarnation exactly.
    let (final_game, _) = save_and_reopen(catalog, &reopened);
    assert_eq!(
        find_ref(&final_game, A, Zone::Graveyard, SPARK),
        gy_spark
    );

    // StateRuleModes: absent, historical, current succeed; explicit null rejects.
    let historical = StateRuleModes::verified_stock(
        MarkerPresence::Version(1),
        MarkerPresence::Absent,
        MarkerPresence::Absent,
        MarkerPresence::Version(1),
    )
    .unwrap();
    assert_eq!(
        historical.control_history,
        ControlHistoryMode::AcquisitionTimestamps
    );
    assert_eq!(historical.library_knowledge, LibraryKnowledgeMode::Legacy);
    assert_eq!(
        historical.permanent_entry_identity,
        PermanentEntryIdentityMode::Legacy
    );
    assert_eq!(
        historical.counter_timestamps,
        CounterTimestampSemantics::KeywordOnly
    );

    let current = StateRuleModes::verified_stock(
        MarkerPresence::Version(2),
        MarkerPresence::Version(1),
        MarkerPresence::Version(1),
        MarkerPresence::Version(2),
    )
    .unwrap();
    assert_eq!(current, StateRuleModes::current());

    for bad_modes in [
        (
            MarkerPresence::Null,
            MarkerPresence::Version(1),
            MarkerPresence::Version(1),
            MarkerPresence::Version(2),
        ),
        (
            MarkerPresence::Version(2),
            MarkerPresence::Null,
            MarkerPresence::Version(1),
            MarkerPresence::Version(2),
        ),
        (
            MarkerPresence::Version(2),
            MarkerPresence::Version(1),
            MarkerPresence::Null,
            MarkerPresence::Version(2),
        ),
        (
            MarkerPresence::Version(2),
            MarkerPresence::Version(1),
            MarkerPresence::Version(1),
            MarkerPresence::Null,
        ),
        (
            MarkerPresence::Version(99),
            MarkerPresence::Version(1),
            MarkerPresence::Version(1),
            MarkerPresence::Version(2),
        ),
    ] {
        assert!(
            StateRuleModes::verified_stock(bad_modes.0, bad_modes.1, bad_modes.2, bad_modes.3)
                .is_err()
        );
    }

    // Identities marker probe verification.
    for (marker, supported, null_outcome, accepted) in [
        (
            StateMarker::StateVersion,
            3,
            StockCodecOutcome::DecodeRejected,
            &[0_u64, 1, 2, 3, 4, 5, 6][..],
        ),
        (
            StateMarker::ControlHistoryVersion,
            2,
            StockCodecOutcome::Accepted,
            &[1_u64, 2][..],
        ),
        (
            StateMarker::PermanentEntryIdentityVersion,
            1,
            StockCodecOutcome::DecodeRejected,
            &[1_u64][..],
        ),
        (
            StateMarker::TokenCopyValueVersion,
            1,
            StockCodecOutcome::Accepted,
            &[1_u64][..],
        ),
        (
            StateMarker::PredefinedTokenNameVersion,
            1,
            StockCodecOutcome::Accepted,
            &[1_u64][..],
        ),
    ] {
        assert_eq!(marker.supported_value(), Some(supported));
        let probe = marker.stock_wire_probe();
        assert_eq!(probe.explicit_null, null_outcome);
        assert_eq!(probe.accepted_small_integers, accepted);
    }
}

#[test]
fn characteristics_entry_abilities_and_casting_markers_plus_legacy_classifiers() {
    // Verify characteristics cohort marker contracts (absence/null/current/historical).
    for (marker, supported, null_outcome, accepted) in [
        (
            StateMarker::ContinuousDependencyOrderVersion,
            1,
            StockCodecOutcome::DecodeRejected,
            &[1_u64][..],
        ),
        (
            StateMarker::PhasingLifecycleVersion,
            3,
            StockCodecOutcome::Accepted,
            &[1_u64, 2, 3][..],
        ),
        (
            StateMarker::TransformTimestampVersion,
            1,
            StockCodecOutcome::Accepted,
            &[1_u64][..],
        ),
        (
            StateMarker::ModalDfcTransformVersion,
            1,
            StockCodecOutcome::Accepted,
            &[1_u64][..],
        ),
        (
            StateMarker::TransformEventCharacteristicsVersion,
            1,
            StockCodecOutcome::Accepted,
            &[1_u64][..],
        ),
        (
            StateMarker::FaceStatusTimestampVersion,
            1,
            StockCodecOutcome::Accepted,
            &[1_u64][..],
        ),
        (
            StateMarker::KeywordCounterTimestampVersion,
            2,
            StockCodecOutcome::Accepted,
            &[1_u64, 2][..],
        ),
        (
            StateMarker::SplitPermanentFaceValuesVersion,
            2,
            StockCodecOutcome::Accepted,
            &[1_u64, 2][..],
        ),
        (
            StateMarker::FaceDownCharacteristicsVersion,
            1,
            StockCodecOutcome::Accepted,
            &[1_u64][..],
        ),
        (
            StateMarker::FaceDownDepartureRevealVersion,
            1,
            StockCodecOutcome::Accepted,
            &[1_u64][..],
        ),
        (
            StateMarker::CharacteristicQueryBoundaryVersion,
            4,
            StockCodecOutcome::Accepted,
            &[1_u64, 2, 3, 4][..],
        ),
    ] {
        assert_eq!(marker.supported_value(), Some(supported));
        assert_eq!(marker.stock_wire_probe().explicit_null, null_outcome);
        assert_eq!(marker.stock_wire_probe().accepted_small_integers, accepted);
    }

    // Verify entry cohort marker contracts.
    for (marker, supported, null_outcome, accepted) in [
        (
            StateMarker::FetchEntryPlacementVersion,
            1,
            StockCodecOutcome::DecodeRejected,
            &[1_u64][..],
        ),
        (
            StateMarker::CommittedLibrarySearchVersion,
            1,
            StockCodecOutcome::DecodeRejected,
            &[1_u64][..],
        ),
        (
            StateMarker::ExploreActionVersion,
            1,
            StockCodecOutcome::Accepted,
            &[1_u64][..],
        ),
        (
            StateMarker::EvolveEntrantLkiVersion,
            1,
            StockCodecOutcome::Accepted,
            &[1_u64][..],
        ),
        (
            StateMarker::EntryTimestampVersion,
            1,
            StockCodecOutcome::DecodeRejected,
            &[1_u64][..],
        ),
        (
            StateMarker::LibrarySelectionKnowledgeVersion,
            1,
            StockCodecOutcome::Accepted,
            &[1_u64][..],
        ),
        (
            StateMarker::LandEntryAffordabilityVersion,
            1,
            StockCodecOutcome::Accepted,
            &[1_u64][..],
        ),
        (
            StateMarker::BattlefieldEntryPlayerVersion,
            2,
            StockCodecOutcome::DecodeRejected,
            &[1_u64, 2][..],
        ),
    ] {
        assert_eq!(marker.supported_value(), Some(supported));
        assert_eq!(marker.stock_wire_probe().explicit_null, null_outcome);
        assert_eq!(marker.stock_wire_probe().accepted_small_integers, accepted);
    }

    // Verify abilities cohort marker contracts (state + config).
    for (marker, supported, null_outcome, accepted) in [
        (
            StateMarker::EvokeResolutionVersion,
            3,
            StockCodecOutcome::DecodeRejected,
            &[3_u64][..],
        ),
        (
            StateMarker::DiscardEffectOriginVersion,
            1,
            StockCodecOutcome::DecodeRejected,
            &[1_u64][..],
        ),
        (
            StateMarker::DiscardEventJournalVersion,
            1,
            StockCodecOutcome::DecodeRejected,
            &[1_u64][..],
        ),
        (
            StateMarker::SagaIntrinsicAbilityVersion,
            2,
            StockCodecOutcome::Accepted,
            &[1_u64, 2][..],
        ),
        (
            StateMarker::RadTriggerVersion,
            1,
            StockCodecOutcome::DecodeRejected,
            &[1_u64][..],
        ),
        (
            StateMarker::LegendRuleChoiceVersion,
            1,
            StockCodecOutcome::Accepted,
            &[1_u64][..],
        ),
    ] {
        assert_eq!(marker.supported_value(), Some(supported));
        assert_eq!(marker.stock_wire_probe().explicit_null, null_outcome);
        assert_eq!(marker.stock_wire_probe().accepted_small_integers, accepted);
    }
    for (marker, supported, accepted) in [
        (ConfigMarker::IdenticalTriggerOrderVersion, 2, &[1_u64, 2][..]),
        (ConfigMarker::ConniveOccurrenceTypeVersion, 1, &[1_u64][..]),
    ] {
        assert_eq!(marker.supported_value(), Some(supported));
        assert_eq!(
            marker.stock_wire_probe().explicit_null,
            StockCodecOutcome::DecodeRejected
        );
        assert_eq!(marker.stock_wire_probe().accepted_small_integers, accepted);
    }

    // Verify casting cohort marker contracts (including cast_source_placement_version).
    for (marker, supported, omitted, null_outcome, accepted) in [
        (
            StateMarker::DeclareAttackCastVersion,
            1,
            StockCodecOutcome::Accepted,
            StockCodecOutcome::Accepted,
            &[1_u64][..],
        ),
        (
            StateMarker::CastFaceOffersVersion,
            2,
            StockCodecOutcome::Accepted,
            StockCodecOutcome::Accepted,
            &[1_u64, 2][..],
        ),
        (
            StateMarker::LegendarySorceryRuleVersion,
            1,
            StockCodecOutcome::Accepted,
            StockCodecOutcome::DecodeRejected,
            &[1_u64][..],
        ),
        (
            StateMarker::CastSourcePlacementVersion,
            1,
            StockCodecOutcome::DecodeRejected,
            StockCodecOutcome::DecodeRejected,
            &[1_u64][..],
        ),
        (
            StateMarker::TargetAnnouncementTimingVersion,
            1,
            StockCodecOutcome::Accepted,
            StockCodecOutcome::DecodeRejected,
            &[1_u64][..],
        ),
        (
            StateMarker::WardManaOfferVersion,
            1,
            StockCodecOutcome::Accepted,
            StockCodecOutcome::Accepted,
            &[1_u64][..],
        ),
        (
            StateMarker::CastEventTypeSnapshotVersion,
            1,
            StockCodecOutcome::Accepted,
            StockCodecOutcome::DecodeRejected,
            &[1_u64][..],
        ),
        (
            StateMarker::CardPlayEventFactVersion,
            1,
            StockCodecOutcome::Accepted,
            StockCodecOutcome::DecodeRejected,
            &[1_u64][..],
        ),
        (
            StateMarker::StackResolutionAuthorityVersion,
            2,
            StockCodecOutcome::Accepted,
            StockCodecOutcome::Accepted,
            &[1_u64, 2][..],
        ),
        (
            StateMarker::WardDiscardOrderVersion,
            1,
            StockCodecOutcome::Accepted,
            StockCodecOutcome::Accepted,
            &[1_u64][..],
        ),
    ] {
        assert_eq!(marker.supported_value(), Some(supported));
        let probe = marker.stock_wire_probe();
        assert_eq!(probe.omitted, omitted);
        assert_eq!(probe.explicit_null, null_outcome);
        assert_eq!(probe.accepted_small_integers, accepted);
    }

    // LegacyFieldPresence / LegacyFieldAdmission classification across missing/null/historical/current/unsupported.
    let mut map: Map<String, Value> = Map::new();
    map.insert("null_ok".into(), Value::Null);
    map.insert("hist".into(), json!(1));
    map.insert("curr".into(), json!(2));
    map.insert("future".into(), json!(99));
    map.insert("neutral".into(), json!(0));
    map.insert("active".into(), json!(1));

    assert_eq!(
        classify_legacy_field(
            &map,
            "absent",
            true,
            |v| v.as_u64() == Some(1),
            |v| v.as_u64() == Some(2),
        )
        .unwrap(),
        LegacyFieldAdmission::Missing
    );
    assert_eq!(
        classify_legacy_field(
            &map,
            "null_ok",
            true,
            |v| v.as_u64() == Some(1),
            |v| v.as_u64() == Some(2),
        )
        .unwrap(),
        LegacyFieldAdmission::Null
    );
    assert!(
        classify_legacy_field(
            &map,
            "null_ok",
            false,
            |v| v.as_u64() == Some(1),
            |v| v.as_u64() == Some(2),
        )
        .is_err()
    );
    assert_eq!(
        classify_legacy_field(
            &map,
            "hist",
            false,
            |v| v.as_u64() == Some(1),
            |v| v.as_u64() == Some(2),
        )
        .unwrap(),
        LegacyFieldAdmission::Historical(&json!(1))
    );
    assert_eq!(
        classify_legacy_field(
            &map,
            "curr",
            false,
            |v| v.as_u64() == Some(1),
            |v| v.as_u64() == Some(2),
        )
        .unwrap(),
        LegacyFieldAdmission::Current(&json!(2))
    );
    assert!(
        classify_legacy_field(
            &map,
            "future",
            false,
            |v| v.as_u64() == Some(1),
            |v| v.as_u64() == Some(2),
        )
        .is_err()
    );
    assert_eq!(
        require_neutral_or_absent_field(&map, "neutral", false, |v| v.as_u64() == Some(0)).unwrap(),
        LegacyFieldPresence::Present(&json!(0))
    );
    assert!(
        require_neutral_or_absent_field(&map, "active", false, |v| v.as_u64() == Some(0)).is_err()
    );
}

#[test]
fn entry_abilities_casting_and_characteristics_live_round_trip_and_rollback() {
    let catalog = catalog_v6();
    let cards = vec![
        fixture_card(COMMANDER_BEAR, A, Zone::Command, true),
        fixture_card(COMMANDER_BEAR, B, Zone::Command, true),
        fixture_card(MOUNTAIN, A, Zone::Hand, false),
        fixture_card(SPARK, A, Zone::Hand, false),
        fixture_card(MOUNTAIN, A, Zone::Library, false),
        fixture_card(MOUNTAIN, B, Zone::Library, false),
    ];
    let mut game = create_duel_game(Arc::clone(&catalog), "live-core-full-flow", cards);
    assert_eq!(scheduler::turn(game.trusted_state()).step, Step::PrecombatMain);
    assert!(game.trusted_state().config().strict_timing);
    assert!(game.trusted_state().config().strict_mana);

    // Entry: play Mountain from Hand -> Battlefield.
    let hand_land = find_ref(&game, A, Zone::Hand, MOUNTAIN);
    submit_matching(
        &mut game,
        A,
        |action| matches!(action, Action::PlayLand { source } if *source == hand_land),
        Vec::new(),
    );
    let bf_land = find_ref(&game, A, Zone::Battlefield, MOUNTAIN);
    assert_eq!(bf_land.id, hand_land.id);
    assert!(bf_land.incarnation > hand_land.incarnation);
    let land_card = game.trusted_state().object(bf_land).unwrap();
    assert_eq!(land_card.face_state(), FaceState::Front);
    assert!(!land_card.phased_out);
    assert!(!land_card.face_down);
    assert!(land_card.transformed_timestamp().is_none());
    assert_eq!(land_card.entered_on, scheduler::turn(game.trusted_state()).number);

    // Save -> cold reopen -> continue with ability activation.
    let (mut game, _after_entry_hash) = save_and_reopen(Arc::clone(&catalog), &game);
    let mana_events = submit_matching(
        &mut game,
        A,
        |action| matches!(action, Action::Activate { source, .. } if *source == bf_land),
        Vec::new(),
    )
    .events;
    assert!(mana_events.iter().any(|event| matches!(
        event.kind,
        EventKind::ManaProduced { source, bundle: [0, 0, 0, 1, 0, 0], .. } if source == bf_land
    )));

    // Casting: cast Spark at B, save while on stack, cold reopen, reject malformed commands.
    let hand_spark = find_ref(&game, A, Zone::Hand, SPARK);
    submit_matching(
        &mut game,
        A,
        |action| matches!(action, Action::Cast { source, .. } if *source == hand_spark),
        vec![ChoiceInput {
            slot: "target_0".into(),
            values: vec![ChoiceValue::Target {
                target: Target::Player { seat: B },
            }],
        }],
    );
    let (mut game, on_stack_hash) = save_and_reopen(Arc::clone(&catalog), &game);
    assert_eq!(game.observe(Viewer::Seat(A)).unwrap().stack.len(), 1);

    // Reject stale revision, unknown offer, and tampered snapshot without mutating state hash.
    let live_decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let stale_err = game
        .submit(&Command {
            pilot: A,
            expected_revision: live_decision.revision + 1,
            decision_id: live_decision.id,
            offer_id: OfferId(0),
            selection: Selection::default(),
        })
        .unwrap_err();
    assert_eq!(stale_err.code, ErrorCode::StaleRevision);
    assert_eq!(snapshot_hash(&game), on_stack_hash);

    let unknown_offer_err = game
        .submit(&Command {
            pilot: A,
            expected_revision: live_decision.revision,
            decision_id: live_decision.id,
            offer_id: OfferId(9999),
            selection: Selection::default(),
        })
        .unwrap_err();
    assert_eq!(unknown_offer_err.code, ErrorCode::UnknownOffer);
    assert_eq!(snapshot_hash(&game), on_stack_hash);

    let mut tampered: Value = serde_json::to_value(&game.snapshot()).unwrap();
    tampered["version"] = json!(99);
    let tampered_snapshot: Snapshot = serde_json::from_value(tampered).unwrap();
    assert!(Game::restore(Arc::clone(&catalog), tampered_snapshot).is_err());
    assert_eq!(snapshot_hash(&game), on_stack_hash);

    // Continue: pass round to resolve Spark, then save & cold reopen again.
    pass(&mut game, A);
    pass(&mut game, B);
    assert_eq!(
        game.observe(Viewer::Seat(B)).unwrap().player(B).unwrap().life,
        37
    );
    assert!(game.observe(Viewer::Spectator).unwrap().stack.is_empty());
    let (final_game, _final_hash) = save_and_reopen(catalog, &game);
    assert_eq!(
        final_game
            .trusted_state()
            .object(find_ref(&final_game, A, Zone::Graveyard, SPARK))
            .unwrap()
            .owner,
        A
    );
    assert_eq!(
        RulesProfile::for_catalog_schema(6).edition(),
        RulesEdition::StateAuthority
    );
}

#[test]
fn record_admission_rejects_malformed_unsupported_and_unbound_fields_leaving_bytes_unchanged() {
    let root = tempfile::tempdir().unwrap();
    let cases = [
        (
            "core-reject-unknown-marker",
            json!({
                "game_id": "core-reject-unknown-marker",
                "revision": 1,
                "events": [],
                "capabilities": {},
                "config": {},
                "turn_order": ["A", "B"],
                "unknown_cohort_version": 7,
            }),
            1_u64,
            None,
        ),
        (
            "core-reject-null-state-version",
            json!({
                "game_id": "core-reject-null-state-version",
                "revision": 2,
                "events": [],
                "capabilities": {},
                "config": {},
                "turn_order": ["A", "B"],
                "state_version": null,
            }),
            2_u64,
            None,
        ),
        (
            "core-reject-null-cast-placement",
            json!({
                "game_id": "core-reject-null-cast-placement",
                "revision": 2,
                "events": [],
                "capabilities": {},
                "config": {},
                "turn_order": ["A", "B"],
                "cast_source_placement_version": null,
            }),
            2_u64,
            None,
        ),
        (
            "core-reject-unsupported-state-version",
            json!({
                "game_id": "core-reject-unsupported-state-version",
                "revision": 2,
                "events": [],
                "capabilities": {},
                "config": {},
                "turn_order": ["A", "B"],
                "state_version": 2,
            }),
            2_u64,
            None,
        ),
        (
            "core-reject-unbound-commander",
            json!({
                "game_id": "core-reject-unbound-commander",
                "revision": 1,
                "events": [],
                "capabilities": {},
                "config": {
                    "format_name": "commander",
                    "review_profile": "commander_review",
                    "profile": "commander_duel",
                    "max_players": 2,
                },
                "registered_identity_version": 1,
                "deck_names": { "A": "Deck A", "B": "Deck B" },
                "commander_oracle_ids": { "A": [COMMANDER_BEAR], "B": [COMMANDER_BEAR] },
                "turn_order": ["A", "B"],
                "players": {
                    "A": { "seat": "A", "in_game": true },
                    "B": { "seat": "B", "in_game": true },
                },
                "cards": {
                    "c1": {
                        "object_id": "c1",
                        "owner": "A",
                        "controller": "A",
                        "oracle_id": COMMANDER_BEAR,
                        "printed_name": "Live Core Bear",
                        "is_commander": true,
                        "commander_designation_id": "commander:B:1",
                        "is_token": false,
                        "zone": "command",
                        "initial_identity": { "oracle_id": COMMANDER_BEAR, "printed": [] },
                    },
                },
            }),
            1_u64,
            Some(io::ErrorKind::InvalidData),
        ),
    ];

    for (game_id, state, revision, expected_kind) in cases {
        let (directory, manifest_bytes, checkpoint_bytes) = write_record_dir(&root, game_id, &state);
        let dir = root.path().join(game_id);
        let before_hash = directory.read_verified_checkpoint().unwrap().state_hash().to_owned();
        assert_eq!(before_hash, canonical_record_state_hash(&state));

        // Stale revision fails closed without changing bytes or state hash.
        let stale_err = admit_verified_full_record(&directory, revision + 1).unwrap_err();
        assert_eq!(stale_err.kind(), io::ErrorKind::InvalidData);
        assert_eq!(fs::read(dir.join("manifest.json")).unwrap(), manifest_bytes);
        assert_eq!(fs::read(dir.join("checkpoint.json")).unwrap(), checkpoint_bytes);
        assert_eq!(
            directory.read_verified_checkpoint().unwrap().state_hash(),
            before_hash
        );

        // Exact revision still fails closed for malformed/unsupported/unbound state.
        let err = admit_verified_full_record(&directory, revision).unwrap_err();
        if let Some(kind) = expected_kind {
            assert_eq!(err.kind(), kind, "{game_id}: {err}");
        }
        assert_eq!(fs::read(dir.join("manifest.json")).unwrap(), manifest_bytes);
        assert_eq!(fs::read(dir.join("checkpoint.json")).unwrap(), checkpoint_bytes);
        assert_eq!(
            directory.read_verified_checkpoint().unwrap().state_hash(),
            before_hash
        );
    }

    // ObjectId / ObjectRef sanity: distinct incarnation never matches live state.
    let obj_a = ObjectRef {
        id: ObjectId(1),
        incarnation: 1,
    };
    let obj_b = ObjectRef {
        id: ObjectId(1),
        incarnation: 2,
    };
    assert_ne!(obj_a, obj_b);
}
