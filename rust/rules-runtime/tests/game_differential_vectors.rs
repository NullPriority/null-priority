#![cfg(feature = "native-game")]

//! Integration test harness for `_np_rules_native::game::diff_runner`.
//!
//! 1. Runs built-in deterministic synthetic E2E scenario vectors in parallel,
//!    verifying all five differential invariants:
//!    - legal delta (state hash and revision advance on accepted commands)
//!    - rejected/stale unchanged hash (invalid/foreign/stale commands leave hash unchanged)
//!    - privacy sentinels (no private hand/library leaks to other seats or spectators)
//!    - cold save/reopen hash (snapshot JSON round-trip + `Game::restore` matches hash)
//!    - deterministic replay (replaying accepted commands reproduces hash and events)
//! 2. Loads real exported JSONL vectors from `NP_DIFF_VECTORS_PATH`
//!    (produced by `export_test_vectors.py`) via an `#[ignore]` entrypoint.

use std::collections::BTreeMap;
use std::fmt::Write as _;
use std::path::Path;
use std::sync::Arc;

use _np_rules_native::game::Catalog;
use _np_rules_native::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationRequirements,
    ActivationResult, ActivationSpec, ActivationTiming, CapabilityProfile, CardDefinition,
    CardProvenance, CardType, ManaColor, ManaCost, ManaOutput, TargetRequirement,
    instruction::Operation,
};
use _np_rules_native::game::diff_runner::{
    CommandAttempt, CommandMutation, CommandSpec, CommandStep, PrivacySentinel, RejectedAttempt,
    ScenarioReport, ScenarioSetup, ScenarioVector, StepExpectation, run_jsonl_path, run_scenario,
    run_scenarios_parallel,
};
use _np_rules_native::game::rules_profile::RulesEdition;
use _np_rules_native::game::scheduler::Step;
use _np_rules_native::game::state::{
    Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectId, ObjectRef, SeatId, Zone,
};
use _np_rules_native::game::wire::{
    Action, ChoiceInput, ChoiceValue, DecisionKind, ErrorCode, OfferId, Selection, Target, Viewer,
};
use ring::digest::{SHA256, digest};
use serde_json::{Value, json};

const DIFF_VECTORS_ENV: &str = "NP_DIFF_VECTORS_PATH";
const DIFF_PACK_ENV: &str = "NP_DIFF_PACK_PATH";
const DIFF_PROFILE_ENV: &str = "NP_DIFF_PROFILE";

const MOUNTAIN_ID: &str = "a3fb7228-e76b-4e96-a40e-20b5fed75685";
const FOREST_ID: &str = "11111111-2222-3333-4444-555555555501";
const ISLAND_ID: &str = "11111111-2222-3333-4444-555555555502";
const BOLT_ID: &str = "4457ed35-7c10-48c8-9776-456485fdf070";
const GRIZZLY_BEARS_ID: &str = "14c8f55d-d177-4c25-a931-ebeb9e6062a0";
const OPT_DRAW_ID: &str = "11111111-2222-3333-4444-555555555503";
const HEALING_PULSE_ID: &str = "11111111-2222-3333-4444-555555555504";

const SEAT_A: SeatId = SeatId(0);
const SEAT_B: SeatId = SeatId(1);
const SEAT_C: SeatId = SeatId(2);
const SEAT_D: SeatId = SeatId(3);

fn write_canonical_json(value: &Value, bytes: &mut Vec<u8>) {
    match value {
        Value::Object(map) => {
            bytes.push(b'{');
            let mut fields: Vec<_> = map.iter().collect();
            fields.sort_unstable_by(|(left, _), (right, _)| left.cmp(right));
            for (index, (key, val)) in fields.into_iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                serde_json::to_writer(&mut *bytes, key).expect("encode json key");
                bytes.push(b':');
                write_canonical_json(val, bytes);
            }
            bytes.push(b'}');
        }
        Value::Array(values) => {
            bytes.push(b'[');
            for (index, val) in values.iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                write_canonical_json(val, bytes);
            }
            bytes.push(b']');
        }
        _ => serde_json::to_writer(bytes, value).expect("encode json scalar"),
    }
}

fn canonical_sha256_hex(value: &Value) -> String {
    let mut bytes = Vec::new();
    write_canonical_json(value, &mut bytes);
    let mut hex = String::with_capacity(64);
    for byte in digest(&SHA256, &bytes).as_ref() {
        write!(hex, "{byte:02x}").expect("format sha256 hex");
    }
    hex
}

fn synthetic_provenance() -> CardProvenance {
    CardProvenance {
        oracle_source_hash: "a".repeat(64),
        rulings_source_hash: "b".repeat(64),
        card_program_fingerprint: "c".repeat(64),
        commander_legal: true,
    }
}

fn basic_land_def(id: &str, name: &str, subtype: &str, color: ManaColor) -> CardDefinition {
    let mut bundle = [0u32; 6];
    bundle[color.index()] = 1;
    CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: id.into(),
        name: name.into(),
        card_types: vec![CardType::Land],
        legendary: false,
        basic: true,
        snow: false,
        world: false,
        token: false,
        subtypes: vec![subtype.into()],
        power: None,
        toughness: None,
        keywords: Vec::new(),
        colors: Vec::new(),
        color_identity: vec![color],
        mana_cost: None,
        aura_enchant: None,
        abilities: vec![AbilityDefinition {
            id: format!("{id}:mana"),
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
        }],
        source: synthetic_provenance(),
        saga_final_chapter: None,
    }
}

fn spell_def(
    id: &str,
    name: &str,
    card_type: CardType,
    color: ManaColor,
    generic: u16,
    colored_amount: u16,
    targets: Vec<TargetRequirement>,
    instructions: Vec<Operation>,
) -> CardDefinition {
    let mut colored = [0u16; 6];
    colored[color.index()] = colored_amount;
    CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: id.into(),
        name: name.into(),
        card_types: vec![card_type],
        legendary: false,
        basic: false,
        snow: false,
        world: false,
        token: false,
        subtypes: Vec::new(),
        power: None,
        toughness: None,
        keywords: Vec::new(),
        colors: vec![color],
        color_identity: vec![color],
        mana_cost: Some(ManaCost { generic, colored }),
        aura_enchant: None,
        abilities: vec![AbilityDefinition {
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
            target_groups: Vec::new(),
        }],
        source: synthetic_provenance(),
        saga_final_chapter: None,
    }
}

fn build_synthetic_catalog() -> Arc<Catalog> {
    let mut green_one = [0u16; 6];
    green_one[ManaColor::Green.index()] = 1;
    let bears = CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: GRIZZLY_BEARS_ID.into(),
        name: "Grizzly Bears".into(),
        card_types: vec![CardType::Creature],
        legendary: false,
        basic: false,
        snow: false,
        world: false,
        token: false,
        subtypes: vec!["bear".into()],
        power: Some(2),
        toughness: Some(2),
        keywords: Vec::new(),
        colors: vec![ManaColor::Green],
        color_identity: vec![ManaColor::Green],
        mana_cost: Some(ManaCost {
            generic: 1,
            colored: green_one,
        }),
        aura_enchant: None,
        abilities: vec![AbilityDefinition {
            id: format!("{GRIZZLY_BEARS_ID}:spell"),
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
        }],
        source: synthetic_provenance(),
        saga_final_chapter: None,
    };

    let cards = vec![
        basic_land_def(MOUNTAIN_ID, "Mountain", "mountain", ManaColor::Red),
        basic_land_def(FOREST_ID, "Forest", "forest", ManaColor::Green),
        basic_land_def(ISLAND_ID, "Island", "island", ManaColor::Blue),
        bears,
        spell_def(
            BOLT_ID,
            "Synthetic Bolt",
            CardType::Instant,
            ManaColor::Red,
            0,
            1,
            vec![TargetRequirement::AnyTarget],
            vec![Operation::Damage {
                amount: 3,
                target: 0,
            }],
        ),
        spell_def(
            OPT_DRAW_ID,
            "Synthetic Study",
            CardType::Instant,
            ManaColor::Blue,
            0,
            1,
            Vec::new(),
            vec![Operation::Draw { amount: 1 }],
        ),
        spell_def(
            HEALING_PULSE_ID,
            "Synthetic Pulse",
            CardType::Instant,
            ManaColor::Green,
            0,
            1,
            Vec::new(),
            vec![Operation::GainLife { amount: 3 }],
        ),
    ];

    let programs: Vec<(&str, &str)> = cards
        .iter()
        .map(|card| {
            (
                card.id.as_str(),
                card.source.card_program_fingerprint.as_str(),
            )
        })
        .collect();
    let profile_sha = canonical_sha256_hex(&json!({
        "profile": CapabilityProfile::CommanderReview,
        "programs": programs,
    }));
    let mut pack = json!({
        "schema_version": 3,
        "provenance": {
            "source_revision": "0".repeat(40),
            "compiler_version": "oracle-ir-v0-diff-vectors",
            "card_program_schema_version": 2,
            "profile": "commander_review",
            "rules_source_sha256": "0".repeat(64),
            "oracle_source_sha256": "0".repeat(64),
            "rulings_source_sha256": "0".repeat(64),
            "capability_registry_fingerprint": "0".repeat(64),
            "capability_evidence_fingerprint": "0".repeat(64),
            "authoring_inputs_sha256": "0".repeat(64),
            "producer_extension_sha256": "0".repeat(64),
            "profile_receipt": {
                "profile": "commander_review",
                "card_programs_sha256": profile_sha,
            },
        },
        "cards": cards,
        "decks": [],
        "token_definitions": [],
    });
    let fingerprint = canonical_sha256_hex(&pack);
    pack["fingerprint"] = json!(fingerprint);

    Arc::new(
        Catalog::from_json(&serde_json::to_vec(&pack).expect("encode synthetic catalog"))
            .expect("validate synthetic catalog"),
    )
}

fn card(definition: &str, owner: SeatId, zone: Zone) -> FixtureCard {
    FixtureCard {
        definition: definition.into(),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    }
}

fn players(seats: u16) -> Vec<FixturePlayer> {
    (0..seats)
        .map(|idx| FixturePlayer {
            label: ((b'A' + idx as u8) as char).to_string(),
            life: 40,
        })
        .collect()
}

fn obj(id: u64, incarnation: u32) -> ObjectRef {
    ObjectRef {
        id: ObjectId(id),
        incarnation,
    }
}

fn target_player_selection(seat: SeatId) -> Selection {
    Selection {
        choices: vec![ChoiceInput {
            slot: "target_0".into(),
            values: vec![ChoiceValue::Target {
                target: Target::Player { seat },
            }],
        }],
    }
}

fn select_step(
    label: &str,
    pilot: SeatId,
    action: Action,
    selection: Selection,
    expect: StepExpectation,
    rejected_after: Vec<RejectedAttempt>,
    check_roundtrip: bool,
) -> CommandStep {
    CommandStep {
        label: Some(label.into()),
        command: CommandSpec::SelectOffer {
            pilot,
            action,
            selection,
        },
        expect,
        rejected_after,
        check_roundtrip,
    }
}

fn pass_step(label: &str, pilot: SeatId, expect: StepExpectation) -> CommandStep {
    select_step(
        label,
        pilot,
        Action::Pass,
        Selection::default(),
        expect,
        Vec::new(),
        false,
    )
}

fn rejected_attempt(
    label: &str,
    command: CommandAttempt,
    expected_code: ErrorCode,
) -> RejectedAttempt {
    RejectedAttempt {
        label: Some(label.into()),
        command,
        expected_code: Some(expected_code),
        expected_codes: Vec::new(),
    }
}

fn default_end_rejections() -> Vec<RejectedAttempt> {
    vec![
        rejected_attempt(
            "stale-decision",
            CommandAttempt::MutateCurrent {
                mutation: CommandMutation::StaleDecision { delta: 99 },
            },
            ErrorCode::StaleDecision,
        ),
        rejected_attempt(
            "unknown-offer",
            CommandAttempt::MutateCurrent {
                mutation: CommandMutation::UnknownOffer {
                    offer_id: OfferId(9999),
                },
            },
            ErrorCode::UnknownOffer,
        ),
    ]
}

fn synthetic_vectors() -> Vec<ScenarioVector> {
    let mountain_mana = format!("{MOUNTAIN_ID}:mana");
    let forest_mana = format!("{FOREST_ID}:mana");
    let island_mana = format!("{ISLAND_ID}:mana");
    let bolt_spell = format!("{BOLT_ID}:spell");
    let bears_spell = format!("{GRIZZLY_BEARS_ID}:spell");
    let opt_draw_spell = format!("{OPT_DRAW_ID}:spell");
    let pulse_spell = format!("{HEALING_PULSE_ID}:spell");

    let duel_land_mana = ScenarioVector {
        id: "duel_land_mana_and_pass_round".into(),
        description: Some("2-player land play, mana activation, and pass to combat".into()),
        schema_version: Some(3),
        rules_edition: Some(RulesEdition::Established),
        setup: ScenarioSetup::Fixture(Fixture {
            game_id: "vec-duel-land-mana".into(),
            seed: 1001,
            first_player: SEAT_A,
            config: GameConfig::default(),
            players: players(2),
            cards: vec![
                card(MOUNTAIN_ID, SEAT_A, Zone::Hand),
                card(GRIZZLY_BEARS_ID, SEAT_B, Zone::Hand),
                card(OPT_DRAW_ID, SEAT_B, Zone::Library),
            ],
        }),
        commands: vec![
            select_step(
                "a-play-mountain",
                SEAT_A,
                Action::PlayLand { source: obj(1, 0) },
                Selection::default(),
                StepExpectation {
                    revision_delta: Some(1),
                    min_events: Some(1),
                    hand_count: BTreeMap::from([(0, 0), (1, 1)]),
                    battlefield_count: BTreeMap::from([(0, 1), (1, 0)]),
                    library_count: BTreeMap::from([(1, 1)]),
                    next_decision_owner: Some(SEAT_A),
                    next_decision_kind: Some(DecisionKind::Priority),
                    expect_no_result: true,
                    ..StepExpectation::default()
                },
                vec![
                    rejected_attempt(
                        "stale-revision",
                        CommandAttempt::MutateLast {
                            mutation: CommandMutation::StaleRevision { delta: 1 },
                        },
                        ErrorCode::StaleDecision,
                    ),
                    rejected_attempt(
                        "foreign-pilot",
                        CommandAttempt::MutateCurrent {
                            mutation: CommandMutation::ForeignPilot { pilot: SEAT_B },
                        },
                        ErrorCode::ForeignPilot,
                    ),
                ],
                true,
            ),
            select_step(
                "a-tap-mountain",
                SEAT_A,
                Action::Activate {
                    source: obj(1, 1),
                    ability: mountain_mana.clone(),
                },
                Selection::default(),
                StepExpectation {
                    revision_delta: Some(1),
                    min_events: Some(1),
                    next_decision_owner: Some(SEAT_A),
                    next_decision_kind: Some(DecisionKind::Priority),
                    ..StepExpectation::default()
                },
                vec![rejected_attempt(
                    "stale-mana-revision",
                    CommandAttempt::MutateLast {
                        mutation: CommandMutation::StaleRevision { delta: 1 },
                    },
                    ErrorCode::StaleDecision,
                )],
                true,
            ),
            pass_step(
                "a-pass-main",
                SEAT_A,
                StepExpectation {
                    revision_delta: Some(1),
                    next_decision_owner: Some(SEAT_B),
                    next_decision_kind: Some(DecisionKind::Priority),
                    ..StepExpectation::default()
                },
            ),
            pass_step(
                "b-pass-main",
                SEAT_B,
                StepExpectation {
                    revision_delta: Some(1),
                    step: Some(Step::BeginningCombat),
                    next_decision_owner: Some(SEAT_A),
                    next_decision_kind: Some(DecisionKind::Priority),
                    expect_no_result: true,
                    ..StepExpectation::default()
                },
            ),
        ],
        rejected_attempts: default_end_rejections(),
        privacy_sentinels: vec![
            PrivacySentinel {
                label: Some("bob-hand".into()),
                owner: Some(SEAT_B),
                card_definition: Some(GRIZZLY_BEARS_ID.into()),
                secret_token: Some("Grizzly Bears".into()),
                forbidden_viewers: Vec::new(),
                require_hidden_in_observation: true,
            },
            PrivacySentinel {
                label: Some("bob-library".into()),
                owner: None,
                card_definition: Some(OPT_DRAW_ID.into()),
                secret_token: Some("Synthetic Study".into()),
                forbidden_viewers: Vec::new(),
                require_hidden_in_observation: true,
            },
        ],
        verify_privacy: true,
        verify_roundtrip: true,
        verify_replay: true,
        expected_final_hash: None,
        expected_events_hash: None,
        expected_result: None,
        expect_non_terminal: true,
    };

    let pod_bolt_stack = ScenarioVector {
        id: "pod_4p_bolt_stack_exchange".into(),
        description: Some("4-player Bolt stack exchange and LIFO resolution".into()),
        schema_version: Some(3),
        rules_edition: Some(RulesEdition::Established),
        setup: ScenarioSetup::Fixture(Fixture {
            game_id: "vec-pod-bolt-stack".into(),
            seed: 2002,
            first_player: SEAT_A,
            config: GameConfig::default(),
            players: players(4),
            cards: vec![
                card(MOUNTAIN_ID, SEAT_A, Zone::Hand),
                card(BOLT_ID, SEAT_A, Zone::Hand),
                card(MOUNTAIN_ID, SEAT_B, Zone::Battlefield),
                card(BOLT_ID, SEAT_B, Zone::Hand),
                card(GRIZZLY_BEARS_ID, SEAT_B, Zone::Hand),
                card(GRIZZLY_BEARS_ID, SEAT_C, Zone::Hand),
                card(GRIZZLY_BEARS_ID, SEAT_D, Zone::Hand),
            ],
        }),
        commands: vec![
            select_step(
                "a-play-mountain",
                SEAT_A,
                Action::PlayLand { source: obj(1, 0) },
                Selection::default(),
                StepExpectation {
                    revision_delta: Some(1),
                    battlefield_count: BTreeMap::from([(0, 1), (1, 1)]),
                    next_decision_owner: Some(SEAT_A),
                    next_decision_kind: Some(DecisionKind::Priority),
                    ..StepExpectation::default()
                },
                Vec::new(),
                false,
            ),
            select_step(
                "a-tap-mountain",
                SEAT_A,
                Action::Activate {
                    source: obj(1, 1),
                    ability: mountain_mana.clone(),
                },
                Selection::default(),
                StepExpectation {
                    revision_delta: Some(1),
                    min_events: Some(1),
                    next_decision_owner: Some(SEAT_A),
                    next_decision_kind: Some(DecisionKind::Priority),
                    ..StepExpectation::default()
                },
                Vec::new(),
                false,
            ),
            select_step(
                "a-cast-bolt-b",
                SEAT_A,
                Action::Cast {
                    source: obj(2, 0),
                    ability: bolt_spell.clone(),
                },
                target_player_selection(SEAT_B),
                StepExpectation {
                    revision_delta: Some(1),
                    min_events: Some(1),
                    next_decision_owner: Some(SEAT_A),
                    next_decision_kind: Some(DecisionKind::Priority),
                    ..StepExpectation::default()
                },
                vec![
                    rejected_attempt(
                        "stale-cast-revision",
                        CommandAttempt::MutateLast {
                            mutation: CommandMutation::StaleRevision { delta: 1 },
                        },
                        ErrorCode::StaleDecision,
                    ),
                    rejected_attempt(
                        "foreign-pilot-after-cast",
                        CommandAttempt::MutateCurrent {
                            mutation: CommandMutation::ForeignPilot { pilot: SEAT_B },
                        },
                        ErrorCode::ForeignPilot,
                    ),
                ],
                true,
            ),
            pass_step(
                "a-pass-bolt-1",
                SEAT_A,
                StepExpectation {
                    revision_delta: Some(1),
                    next_decision_owner: Some(SEAT_B),
                    ..StepExpectation::default()
                },
            ),
            select_step(
                "b-tap-mountain",
                SEAT_B,
                Action::Activate {
                    source: obj(3, 0),
                    ability: mountain_mana,
                },
                Selection::default(),
                StepExpectation {
                    revision_delta: Some(1),
                    min_events: Some(1),
                    next_decision_owner: Some(SEAT_B),
                    ..StepExpectation::default()
                },
                Vec::new(),
                false,
            ),
            select_step(
                "b-cast-bolt-a",
                SEAT_B,
                Action::Cast {
                    source: obj(4, 0),
                    ability: bolt_spell,
                },
                target_player_selection(SEAT_A),
                StepExpectation {
                    revision_delta: Some(1),
                    min_events: Some(1),
                    next_decision_owner: Some(SEAT_B),
                    ..StepExpectation::default()
                },
                Vec::new(),
                true,
            ),
            // Resolve top Bolt (B -> A), then bottom Bolt (A -> B).
            pass_step("b-pass-top", SEAT_B, StepExpectation::default()),
            pass_step("c-pass-top", SEAT_C, StepExpectation::default()),
            pass_step("d-pass-top", SEAT_D, StepExpectation::default()),
            pass_step(
                "a-pass-top-resolve",
                SEAT_A,
                StepExpectation {
                    life: BTreeMap::from([(0, 37), (1, 40), (2, 40), (3, 40)]),
                    graveyard_count: BTreeMap::from([(1, 1)]),
                    next_decision_owner: Some(SEAT_A),
                    ..StepExpectation::default()
                },
            ),
            pass_step("a-pass-bottom", SEAT_A, StepExpectation::default()),
            pass_step("b-pass-bottom", SEAT_B, StepExpectation::default()),
            pass_step("c-pass-bottom", SEAT_C, StepExpectation::default()),
            pass_step(
                "d-pass-bottom-resolve",
                SEAT_D,
                StepExpectation {
                    life: BTreeMap::from([(0, 37), (1, 37), (2, 40), (3, 40)]),
                    graveyard_count: BTreeMap::from([(0, 1), (1, 1)]),
                    next_decision_owner: Some(SEAT_A),
                    expect_no_result: true,
                    ..StepExpectation::default()
                },
            ),
        ],
        rejected_attempts: default_end_rejections(),
        privacy_sentinels: vec![PrivacySentinel {
            label: Some("bears-hidden-from-a-and-spectator".into()),
            owner: None,
            card_definition: Some(GRIZZLY_BEARS_ID.into()),
            secret_token: Some("Grizzly Bears".into()),
            forbidden_viewers: vec![Viewer::Spectator, Viewer::Seat(SEAT_A)],
            require_hidden_in_observation: true,
        }],
        verify_privacy: true,
        verify_roundtrip: true,
        verify_replay: true,
        expected_final_hash: None,
        expected_events_hash: None,
        expected_result: None,
        expect_non_terminal: true,
    };

    let duel_draw_privacy = ScenarioVector {
        id: "duel_draw_and_life_gain_privacy".into(),
        description: Some("2-player draw and life gain verifying hidden-info privacy".into()),
        schema_version: Some(3),
        rules_edition: Some(RulesEdition::Established),
        setup: ScenarioSetup::Fixture(Fixture {
            game_id: "vec-duel-draw-privacy".into(),
            seed: 3003,
            first_player: SEAT_A,
            config: GameConfig::default(),
            players: players(2),
            cards: vec![
                card(ISLAND_ID, SEAT_A, Zone::Battlefield),
                card(OPT_DRAW_ID, SEAT_A, Zone::Hand),
                card(GRIZZLY_BEARS_ID, SEAT_A, Zone::Library),
                card(FOREST_ID, SEAT_B, Zone::Battlefield),
                card(HEALING_PULSE_ID, SEAT_B, Zone::Hand),
                card(GRIZZLY_BEARS_ID, SEAT_B, Zone::Library),
            ],
        }),
        commands: vec![
            select_step(
                "a-tap-island",
                SEAT_A,
                Action::Activate {
                    source: obj(1, 0),
                    ability: island_mana,
                },
                Selection::default(),
                StepExpectation {
                    revision_delta: Some(1),
                    min_events: Some(1),
                    next_decision_owner: Some(SEAT_A),
                    ..StepExpectation::default()
                },
                Vec::new(),
                false,
            ),
            select_step(
                "a-cast-study",
                SEAT_A,
                Action::Cast {
                    source: obj(2, 0),
                    ability: opt_draw_spell,
                },
                Selection::default(),
                StepExpectation {
                    revision_delta: Some(1),
                    min_events: Some(1),
                    next_decision_owner: Some(SEAT_A),
                    ..StepExpectation::default()
                },
                vec![rejected_attempt(
                    "foreign-pilot-after-study",
                    CommandAttempt::MutateCurrent {
                        mutation: CommandMutation::ForeignPilot { pilot: SEAT_B },
                    },
                    ErrorCode::ForeignPilot,
                )],
                false,
            ),
            pass_step("a-pass-study", SEAT_A, StepExpectation::default()),
            pass_step(
                "b-pass-study-resolve",
                SEAT_B,
                StepExpectation {
                    hand_count: BTreeMap::from([(0, 1), (1, 1)]),
                    library_count: BTreeMap::from([(0, 0), (1, 1)]),
                    graveyard_count: BTreeMap::from([(0, 1)]),
                    next_decision_owner: Some(SEAT_A),
                    ..StepExpectation::default()
                },
            ),
            pass_step(
                "a-pass-to-b",
                SEAT_A,
                StepExpectation {
                    next_decision_owner: Some(SEAT_B),
                    ..StepExpectation::default()
                },
            ),
            select_step(
                "b-tap-forest",
                SEAT_B,
                Action::Activate {
                    source: obj(4, 0),
                    ability: forest_mana.clone(),
                },
                Selection::default(),
                StepExpectation {
                    revision_delta: Some(1),
                    min_events: Some(1),
                    next_decision_owner: Some(SEAT_B),
                    ..StepExpectation::default()
                },
                Vec::new(),
                false,
            ),
            select_step(
                "b-cast-pulse",
                SEAT_B,
                Action::Cast {
                    source: obj(5, 0),
                    ability: pulse_spell,
                },
                Selection::default(),
                StepExpectation {
                    revision_delta: Some(1),
                    min_events: Some(1),
                    next_decision_owner: Some(SEAT_B),
                    ..StepExpectation::default()
                },
                Vec::new(),
                true,
            ),
            pass_step("b-pass-pulse", SEAT_B, StepExpectation::default()),
            pass_step(
                "a-pass-pulse-resolve",
                SEAT_A,
                StepExpectation {
                    life: BTreeMap::from([(0, 40), (1, 43)]),
                    graveyard_count: BTreeMap::from([(0, 1), (1, 1)]),
                    next_decision_owner: Some(SEAT_A),
                    expect_no_result: true,
                    ..StepExpectation::default()
                },
            ),
        ],
        rejected_attempts: default_end_rejections(),
        privacy_sentinels: vec![PrivacySentinel {
            label: Some("alice-drawn-bear".into()),
            owner: Some(SEAT_A),
            card_definition: Some(GRIZZLY_BEARS_ID.into()),
            secret_token: Some("Grizzly Bears".into()),
            forbidden_viewers: Vec::new(),
            require_hidden_in_observation: true,
        }],
        verify_privacy: true,
        verify_roundtrip: true,
        verify_replay: true,
        expected_final_hash: None,
        expected_events_hash: None,
        expected_result: None,
        expect_non_terminal: true,
    };

    let pod_creature_step = ScenarioVector {
        id: "pod_4p_creature_cast_and_combat_step".into(),
        description: Some("4-player creature cast and advance to BeginningCombat".into()),
        schema_version: Some(3),
        rules_edition: Some(RulesEdition::Established),
        setup: ScenarioSetup::Fixture(Fixture {
            game_id: "vec-pod-creature-step".into(),
            seed: 4004,
            first_player: SEAT_A,
            config: GameConfig::default(),
            players: players(4),
            cards: vec![
                card(FOREST_ID, SEAT_A, Zone::Hand),
                card(FOREST_ID, SEAT_A, Zone::Battlefield),
                card(GRIZZLY_BEARS_ID, SEAT_A, Zone::Hand),
                card(GRIZZLY_BEARS_ID, SEAT_B, Zone::Hand),
                card(GRIZZLY_BEARS_ID, SEAT_C, Zone::Hand),
                card(GRIZZLY_BEARS_ID, SEAT_D, Zone::Hand),
            ],
        }),
        commands: vec![
            select_step(
                "a-play-forest",
                SEAT_A,
                Action::PlayLand { source: obj(1, 0) },
                Selection::default(),
                StepExpectation {
                    revision_delta: Some(1),
                    hand_count: BTreeMap::from([(0, 1)]),
                    battlefield_count: BTreeMap::from([(0, 2)]),
                    next_decision_owner: Some(SEAT_A),
                    ..StepExpectation::default()
                },
                Vec::new(),
                false,
            ),
            select_step(
                "a-tap-forest-played",
                SEAT_A,
                Action::Activate {
                    source: obj(1, 1),
                    ability: forest_mana.clone(),
                },
                Selection::default(),
                StepExpectation {
                    revision_delta: Some(1),
                    min_events: Some(1),
                    next_decision_owner: Some(SEAT_A),
                    ..StepExpectation::default()
                },
                Vec::new(),
                false,
            ),
            select_step(
                "a-tap-forest-start",
                SEAT_A,
                Action::Activate {
                    source: obj(2, 0),
                    ability: forest_mana,
                },
                Selection::default(),
                StepExpectation {
                    revision_delta: Some(1),
                    min_events: Some(1),
                    next_decision_owner: Some(SEAT_A),
                    ..StepExpectation::default()
                },
                Vec::new(),
                false,
            ),
            select_step(
                "a-cast-bears",
                SEAT_A,
                Action::Cast {
                    source: obj(3, 0),
                    ability: bears_spell,
                },
                Selection::default(),
                StepExpectation {
                    revision_delta: Some(1),
                    min_events: Some(1),
                    hand_count: BTreeMap::from([(0, 0)]),
                    next_decision_owner: Some(SEAT_A),
                    ..StepExpectation::default()
                },
                vec![rejected_attempt(
                    "foreign-pilot-after-bears",
                    CommandAttempt::MutateCurrent {
                        mutation: CommandMutation::ForeignPilot { pilot: SEAT_C },
                    },
                    ErrorCode::ForeignPilot,
                )],
                true,
            ),
            pass_step("a-pass-bears", SEAT_A, StepExpectation::default()),
            pass_step("b-pass-bears", SEAT_B, StepExpectation::default()),
            pass_step("c-pass-bears", SEAT_C, StepExpectation::default()),
            pass_step(
                "d-pass-bears-resolve",
                SEAT_D,
                StepExpectation {
                    battlefield_count: BTreeMap::from([(0, 3)]),
                    next_decision_owner: Some(SEAT_A),
                    ..StepExpectation::default()
                },
            ),
            // Advance precombat main -> beginning of combat.
            pass_step("a-pass-combat", SEAT_A, StepExpectation::default()),
            pass_step("b-pass-combat", SEAT_B, StepExpectation::default()),
            pass_step("c-pass-combat", SEAT_C, StepExpectation::default()),
            pass_step(
                "d-pass-combat",
                SEAT_D,
                StepExpectation {
                    step: Some(Step::BeginningCombat),
                    next_decision_owner: Some(SEAT_A),
                    expect_no_result: true,
                    ..StepExpectation::default()
                },
            ),
        ],
        rejected_attempts: default_end_rejections(),
        privacy_sentinels: Vec::new(),
        verify_privacy: true,
        verify_roundtrip: true,
        verify_replay: true,
        expected_final_hash: None,
        expected_events_hash: None,
        expected_result: None,
        expect_non_terminal: true,
    };

    vec![
        duel_land_mana,
        pod_bolt_stack,
        duel_draw_privacy,
        pod_creature_step,
    ]
}

fn assert_all_five_invariants(report: &ScenarioReport) {
    assert!(
        report.ok,
        "[{}] diff_runner failures: {:?}",
        report.id, report.failures
    );
    assert!(
        report.commands_total > 0 && report.commands_accepted == report.commands_total,
        "[{}] invariant failed: commands ({}/{})",
        report.id,
        report.commands_accepted,
        report.commands_total
    );
    assert!(
        report.rejected_checked > 0,
        "[{}] invariant failed: rejected_attempts (checked {})",
        report.id,
        report.rejected_checked
    );
    assert!(
        report.privacy_checks > 0,
        "[{}] invariant failed: verify_privacy (checks {})",
        report.id,
        report.privacy_checks
    );
    assert!(
        report.roundtrip_checks > 0,
        "[{}] invariant failed: verify_roundtrip (checks {})",
        report.id,
        report.roundtrip_checks
    );
    assert!(
        report.replay_verified,
        "[{}] invariant failed: verify_replay",
        report.id
    );
}

#[test]
fn synthetic_e2e_differential_vectors_single_smoke() {
    let catalog = build_synthetic_catalog();
    let vector = synthetic_vectors()
        .into_iter()
        .next()
        .expect("at least one built-in synthetic vector");
    let report = run_scenario(&catalog, &vector);
    assert_all_five_invariants(&report);
}

#[test]
fn synthetic_e2e_differential_vectors_parallel_all_five_invariants() {
    let catalog = build_synthetic_catalog();
    let vectors = synthetic_vectors();
    let expected_count = vectors.len();
    let suite = run_scenarios_parallel(&catalog, &vectors, None);
    assert!(
        suite.ok,
        "parallel suite failed ({}/{}): {:?}",
        suite.passed, suite.total, suite.scenarios
    );
    assert_eq!(
        suite.total, expected_count,
        "runner must emit one report per input vector"
    );
    assert_eq!(suite.passed, expected_count);
    for report in &suite.scenarios {
        assert_all_five_invariants(report);
    }
}

#[test]
#[ignore = "requires NP_DIFF_VECTORS_PATH"]
fn external_jsonl_differential_vectors_from_env() {
    let path_os = std::env::var_os(DIFF_VECTORS_ENV).unwrap_or_else(|| {
        panic!("set {DIFF_VECTORS_ENV} to a JSONL file from export_test_vectors.py")
    });
    let path = Path::new(&path_os);
    assert!(
        path.is_file(),
        "{DIFF_VECTORS_ENV} does not point to a readable file: {}",
        path.display()
    );
    let profile = match std::env::var(DIFF_PROFILE_ENV) {
        Ok(raw) => {
            let trimmed = raw.trim();
            CapabilityProfile::from_name(trimmed).unwrap_or_else(|err| {
                panic!("invalid {DIFF_PROFILE_ENV} value: {trimmed:?}: {err}")
            })
        }
        Err(std::env::VarError::NotPresent) => CapabilityProfile::CommanderReview,
        Err(err) => panic!("failed to read {DIFF_PROFILE_ENV}: {err}"),
    };
    let catalog = match std::env::var_os(DIFF_PACK_ENV) {
        Some(pack_os) => {
            let pack_path = Path::new(&pack_os);
            assert!(
                pack_path.is_file(),
                "{DIFF_PACK_ENV} does not point to a readable file: {}",
                pack_path.display()
            );
            let bytes = std::fs::read(pack_path).unwrap_or_else(|err| {
                panic!(
                    "failed to read {DIFF_PACK_ENV} {}: {err}",
                    pack_path.display()
                )
            });
            let loaded = Catalog::from_json_for(&bytes, profile).unwrap_or_else(|err| {
                panic!(
                    "failed to decode pack {} for profile {}: {err}",
                    pack_path.display(),
                    profile.name()
                )
            });
            assert_eq!(
                loaded.fingerprint().len(),
                64,
                "loaded pack {} must have a 64-hex fingerprint",
                pack_path.display()
            );
            Arc::new(loaded)
        }
        None => build_synthetic_catalog(),
    };
    let suite = run_jsonl_path(&catalog, path, None).unwrap_or_else(|err| {
        panic!(
            "failed to execute differential vectors from {}: {err}",
            path.display()
        )
    });
    assert!(
        suite.total > 0,
        "vector file {} contained zero test vectors",
        path.display()
    );
    assert!(
        suite.ok,
        "JSONL suite failed ({}/{}): {:?}",
        suite.passed, suite.total, suite.scenarios
    );
    for report in &suite.scenarios {
        assert_all_five_invariants(report);
    }
}
