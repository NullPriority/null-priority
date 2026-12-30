use crate::game::Game;
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, Catalog, CounterKind,
    Keyword, ManaColor, ManaCost, Operation, PackProvenance, TargetRequirement,
};
use crate::game::effects::{self, EffectProgress, InstructionOutcome};
use crate::game::events::{
    self, DamageModifierEffect, DamageScope, DamageTarget, EventKind, NewDamageModifier,
    PreventionAmount,
};
use crate::game::scheduler::{
    self, ProgramRef, SchedulerEvent, StackEntry, StackKind, StackObject,
};
use crate::game::state::{
    Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, StackId, State, Zone,
};
use crate::game::wire::{
    Action, ChoiceInput, ChoiceValue, Command, ErrorCode, Selection, Target, Transition, Viewer,
};
use ring::digest::{SHA256, digest};
use serde_json::json;
use std::sync::Arc;

const CASTER: SeatId = SeatId(0);
const OPPONENT: SeatId = SeatId(1);
const SPELL: &str = "10000000-0000-0000-0000-000000000001";
const CREATURE: &str = "10000000-0000-0000-0000-000000000002";
const MOUNTAIN: &str = "10000000-0000-0000-0000-000000000003";
const ABILITY_SUFFIX: &str = ":spell";
const REAL_UNSUMMON: &str = "837182db-1bf3-4a2c-bd01-1af9d9873561";
const REAL_ISLAND: &str = "b2c6aa39-2d2a-459c-a555-fb48ba993373";
const REAL_ISAMARU: &str = "cfb756dd-6fe1-430a-8f04-8b10cac62a86";
const REAL_BOLT: &str = "4457ed35-7c10-48c8-9776-456485fdf070";
const REAL_MOUNTAIN: &str = "a3fb7228-e76b-4e96-a40e-20b5fed75685";

fn fixture_definition(
    id: &str,
    card_type: CardType,
    targets: Vec<TargetRequirement>,
    instructions: Vec<Operation>,
) -> CardDefinition {
    let is_creature = card_type == CardType::Creature;
    let pin = "1".repeat(64);
    CardDefinition {
        id: id.into(),
        name: if is_creature {
            "Fixture creature"
        } else {
            "Fixture spell"
        }
        .into(),
        card_types: vec![card_type],
        legendary: false,
        basic: false,
        token: false,
        subtypes: vec![],
        power: is_creature.then_some(2),
        toughness: is_creature.then_some(2),
        keywords: vec![],
        color_identity: vec![ManaColor::Red],
        mana_cost: Some(ManaCost {
            generic: 0,
            colored: [0, 0, 0, 1, 0, 0],
        }),
        abilities: vec![AbilityDefinition {
            id: format!("{id}{ABILITY_SUFFIX}"),
            kind: AbilityKind::Spell,
            targets,
            instructions,
        }],
        static_modifiers: vec![],
        source: CardProvenance {
            oracle_source_hash: pin.clone(),
            rulings_source_hash: pin.clone(),
            card_program_fingerprint: pin,
            commander_legal: true,
        },
    }
}

fn load_catalog(spell: CardDefinition, creature: CardDefinition) -> Result<Catalog, String> {
    let pin = "2".repeat(64);
    let provenance = PackProvenance {
        source_revision: "3".repeat(40),
        compiler_version: "oracle-ir-v54".into(),
        card_program_schema_version: 2,
        profile: "commander_review".into(),
        rules_source_sha256: pin.clone(),
        oracle_source_sha256: pin.clone(),
        rulings_source_sha256: pin.clone(),
        capability_registry_fingerprint: pin.clone(),
        capability_evidence_fingerprint: pin,
    };
    let mut bundle = json!({
        "schema_version": 1,
        "provenance": provenance,
        "cards": [spell, creature],
        "decks": [],
    });
    let payload = serde_json::to_vec(&bundle).unwrap();
    let fingerprint: String = digest(&SHA256, &payload)
        .as_ref()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect();
    bundle["fingerprint"] = fingerprint.into();
    Catalog::from_json(&serde_json::to_vec(&bundle).unwrap()).map_err(|error| error.to_string())
}

fn fixture_card(definition: &str, owner: SeatId, controller: SeatId, zone: Zone) -> FixtureCard {
    FixtureCard {
        definition: definition.into(),
        owner,
        controller,
        zone,
        tapped: false,
        commander: false,
    }
}

fn fixture(cards: Vec<FixtureCard>) -> Fixture {
    Fixture {
        game_id: "fixture-effect-execution".into(),
        seed: 7,
        first_player: CASTER,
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
    }
}

fn fixture_state(catalog: &Catalog, cards: Vec<FixtureCard>) -> State {
    State::from_fixture(catalog, fixture(cards)).unwrap()
}

fn begin_fixture_resolution(state: &mut State, targets: Vec<Target>) -> StackEntry {
    let id = state.objects_in(CASTER, Zone::Hand)[0];
    let source = state.card(id).unwrap().reference();
    let stack_source = state
        .move_object(source, Zone::Stack, Some(CASTER))
        .unwrap();
    StackEntry {
        id: StackId(1),
        object: StackObject {
            controller: CASTER,
            kind: StackKind::Spell,
            source: Some(stack_source),
            program: ProgramRef {
                card: SPELL.into(),
                ability: Some(format!("{SPELL}{ABILITY_SUFFIX}")),
            },
            targets,
        },
        instruction: 0,
        targets_checked: true,
    }
}

#[test]
fn effect_moves_a_controlled_creature_to_its_owners_hand_and_invalidates_the_old_target() {
    let spell = fixture_definition(
        SPELL,
        CardType::Instant,
        vec![TargetRequirement::Creature],
        vec![Operation::ReturnToHand { target: 0 }],
    );
    let creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    let catalog = load_catalog(spell, creature).unwrap();
    let mut state = fixture_state(
        &catalog,
        vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(CREATURE, OPPONENT, CASTER, Zone::Battlefield),
        ],
    );
    let id = state.objects_in(CASTER, Zone::Battlefield)[0];
    let target = state.card(id).unwrap().reference();
    let entry = begin_fixture_resolution(&mut state, vec![Target::Object { object: target }]);

    assert!(effects::validate_resolution_targets(&state, &catalog, &entry).unwrap());
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    let returned = state.card(id).unwrap();
    assert_eq!(returned.zone, Zone::Hand);
    assert_eq!(returned.owner, OPPONENT);
    assert_eq!(returned.controller, OPPONENT);
    assert_ne!(returned.reference(), target);
    assert!(state.objects_in(OPPONENT, Zone::Hand).contains(&id));
    assert!(matches!(
        events::journal(&state).last().map(|event| &event.kind),
        Some(EventKind::ZoneChanged { .. })
    ));

    state
        .move_object(returned.reference(), Zone::Battlefield, Some(CASTER))
        .unwrap();
    let before = serde_json::to_value(state.snapshot(catalog.fingerprint())).unwrap();
    assert!(!effects::validate_resolution_targets(&state, &catalog, &entry).unwrap());
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Skipped)
    ));
    assert_eq!(
        serde_json::to_value(state.snapshot(catalog.fingerprint())).unwrap(),
        before
    );
}

#[test]
fn ordered_fixed_draw_and_gain_life_commit_only_the_selected_instruction() {
    let spell = fixture_definition(
        SPELL,
        CardType::Sorcery,
        vec![],
        vec![
            Operation::Draw { amount: 2 },
            Operation::GainLife { amount: 3 },
        ],
    );
    let creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    let catalog = load_catalog(spell, creature).unwrap();
    let mut state = fixture_state(
        &catalog,
        vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(CREATURE, CASTER, CASTER, Zone::Library),
        ],
    );
    let mut entry = begin_fixture_resolution(&mut state, vec![]);

    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    assert_eq!(state.player(CASTER).unwrap().life, 40);
    assert!(state.player(CASTER).unwrap().attempted_empty_draw);
    assert_eq!(state.objects_in(CASTER, Zone::Hand).len(), 1);
    let draw = events::journal(&state).last().unwrap();
    assert!(matches!(draw.kind, EventKind::CardDrawn { seat: CASTER }));

    entry.instruction += 1;
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    assert_eq!(state.player(CASTER).unwrap().life, 43);
    assert_eq!(state.player(OPPONENT).unwrap().life, 40);

    entry.instruction += 1;
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Exhausted)
    ));
}

#[test]
fn counters_destroy_and_exile_use_distinct_rules_on_the_same_target() {
    let spell = fixture_definition(
        SPELL,
        CardType::Instant,
        vec![TargetRequirement::Creature],
        vec![
            Operation::AddCounters {
                target: 0,
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            },
            Operation::Destroy { target: 0 },
            Operation::Exile { target: 0 },
        ],
    );
    let mut creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    creature.keywords.push(Keyword::Indestructible);
    creature.legendary = true;
    let catalog = load_catalog(spell, creature).unwrap();
    let mut commander = fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Battlefield);
    commander.commander = true;
    let mut state = fixture_state(
        &catalog,
        vec![fixture_card(SPELL, CASTER, CASTER, Zone::Hand), commander],
    );
    let id = state.objects_in(OPPONENT, Zone::Battlefield)[0];
    let target = state.card(id).unwrap().reference();
    let mut entry = begin_fixture_resolution(&mut state, vec![Target::Object { object: target }]);

    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    assert_eq!(
        state.object(target).unwrap().counters.get("+1/+1"),
        Some(&1)
    );
    assert!(
        matches!(events::journal(&state).last().unwrap().kind, EventKind::CounterPlaced { subject, amount: 1, .. } if subject == target)
    );

    entry.instruction += 1;
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Skipped)
    ));
    assert_eq!(state.object(target).unwrap().zone, Zone::Battlefield);

    entry.instruction += 1;
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    let exiled = state.card(id).unwrap();
    assert_eq!(exiled.zone, Zone::Exile);
    assert!(exiled.commander_zone_pending);
    assert!(exiled.counters.is_empty());
    assert_ne!(exiled.reference(), target);
}

#[test]
fn malformed_effect_operands_fail_catalog_admission() {
    let bad_target = fixture_definition(
        SPELL,
        CardType::Instant,
        vec![TargetRequirement::Creature],
        vec![Operation::AddCounters {
            target: 1,
            kind: CounterKind::PlusOnePlusOne,
            count: 1,
        }],
    );
    let oversized = fixture_definition(
        SPELL,
        CardType::Instant,
        vec![],
        vec![Operation::GainLife { amount: u32::MAX }],
    );
    let empty_modifier = fixture_definition(
        SPELL,
        CardType::Instant,
        vec![TargetRequirement::Creature],
        vec![Operation::TargetedTemporaryModifier {
            target: 0,
            power: 0,
            toughness: 0,
            keywords: vec![],
        }],
    );
    let non_token_definition = fixture_definition(
        SPELL,
        CardType::Instant,
        vec![],
        vec![Operation::CreateToken {
            token: CREATURE.into(),
            count: 1,
        }],
    );
    let mut creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    creature.keywords.push(Keyword::Indestructible);
    assert!(
        load_catalog(bad_target, creature.clone())
            .unwrap_err()
            .contains("missing target slot")
    );
    assert!(
        load_catalog(oversized, creature.clone())
            .unwrap_err()
            .contains("signed life range")
    );
    assert!(
        load_catalog(empty_modifier, creature.clone())
            .unwrap_err()
            .contains("invalid temporary modifier")
    );
    assert!(
        load_catalog(non_token_definition, creature)
            .unwrap_err()
            .contains("has no token definition")
    );
}

fn choose_replacement(id: &str) -> Selection {
    Selection {
        choices: vec![ChoiceInput {
            slot: "replacement".into(),
            values: vec![ChoiceValue::Option { id: id.into() }],
        }],
    }
}

fn issue_command(
    game: &Game,
    pilot: SeatId,
    matches_action: impl Fn(&Action) -> bool,
    selection: Selection,
) -> Command {
    let decision = game.observe(Viewer::Seat(pilot)).unwrap().decision.unwrap();
    let offer = decision
        .offers
        .iter()
        .find(|offer| matches_action(&offer.action))
        .unwrap();
    Command {
        pilot,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: offer.id,
        selection,
    }
}

#[test]
fn competing_damage_replacements_resume_twice_and_only_commit_the_completed_proposal() {
    let mut bolt = fixture_definition(
        SPELL,
        CardType::Instant,
        vec![TargetRequirement::AnyTarget],
        vec![Operation::Damage {
            amount: 3,
            target: 0,
        }],
    );
    bolt.name = "Lightning Bolt".into();
    let mut mountain = fixture_definition(MOUNTAIN, CardType::Land, vec![], vec![]);
    mountain.name = "Mountain".into();
    mountain.basic = true;
    mountain.subtypes = vec!["Mountain".into()];
    mountain.mana_cost = None;
    mountain.abilities[0].kind = AbilityKind::Mana {
        output: ManaColor::Red,
    };

    let catalog = Arc::new(load_catalog(bolt, mountain).unwrap());
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        fixture(vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(MOUNTAIN, CASTER, CASTER, Zone::Battlefield),
        ]),
    )
    .unwrap();
    let modifiers = [
        ("Double", DamageModifierEffect::Multiply { factor: 2 }),
        (
            "Prevent one",
            DamageModifierEffect::Prevent {
                amount: PreventionAmount::Shield { remaining: 1 },
                aftermath: None,
            },
        ),
        ("Triple", DamageModifierEffect::Multiply { factor: 3 }),
    ];
    for (label, effect) in modifiers {
        events::register_damage_modifier(
            &mut game.state,
            NewDamageModifier {
                scope: DamageScope::Target(DamageTarget::Player(OPPONENT)),
                effect,
                label: label.into(),
                expires_after_turn: None,
            },
        )
        .unwrap();
    }

    let mana = issue_command(
        &game,
        CASTER,
        |action| matches!(action, Action::Activate { .. }),
        Selection::default(),
    );
    game.submit(&mana).unwrap();
    let target = ChoiceValue::Target {
        target: Target::Player { seat: OPPONENT },
    };
    let cast = issue_command(
        &game,
        CASTER,
        |action| matches!(action, Action::Cast { .. }),
        Selection {
            choices: vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![target],
            }],
        },
    );
    game.submit(&cast).unwrap();
    for pilot in [CASTER, OPPONENT] {
        let pass = issue_command(
            &game,
            pilot,
            |action| *action == Action::Pass,
            Selection::default(),
        );
        game.submit(&pass).unwrap();
    }

    let first = game
        .observe(Viewer::Seat(OPPONENT))
        .unwrap()
        .decision
        .unwrap();
    assert_eq!(first.offers[0].choices[0].options.len(), 3);
    assert_eq!(game.state.player(OPPONENT).unwrap().life, 40);
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    let checkpoint = serde_json::from_slice(&before).unwrap();
    let mut game = Game::restore(catalog.clone(), checkpoint).unwrap();
    assert_eq!(
        game.observe(Viewer::Seat(OPPONENT))
            .unwrap()
            .decision
            .unwrap(),
        first
    );

    let rejected = issue_command(
        &game,
        OPPONENT,
        |action| *action == Action::Choose,
        choose_replacement("replacement:99"),
    );
    assert_eq!(
        game.submit(&rejected).unwrap_err().code,
        ErrorCode::InvalidSelection
    );
    assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), before);

    let double = issue_command(
        &game,
        OPPONENT,
        |action| *action == Action::Choose,
        choose_replacement("replacement:0"),
    );
    game.submit(&double).unwrap();
    let second = game
        .observe(Viewer::Seat(OPPONENT))
        .unwrap()
        .decision
        .unwrap();
    assert_ne!(first.id, second.id);
    assert_eq!(second.offers[0].choices[0].options.len(), 2);
    assert_eq!(game.state.player(OPPONENT).unwrap().life, 40);

    let shield = issue_command(
        &game,
        OPPONENT,
        |action| *action == Action::Choose,
        choose_replacement("replacement:0"),
    );
    let accepted = game.submit(&shield).unwrap();
    assert_eq!(game.state.player(OPPONENT).unwrap().life, 25);
    let damage_seen = accepted.events.iter().filter(|event| {
        matches!(
            event.kind,
            EventKind::Damage {
                target: DamageTarget::Player(OPPONENT),
                attempted: 3,
                dealt: 15,
                ..
            }
        )
    });
    assert_eq!(damage_seen.count(), 1);
    assert!(crate::game::scheduler::stack(&game.state).is_empty());
    assert_eq!(game.state.objects_in(CASTER, Zone::Graveyard).len(), 1);

    let after = serde_json::to_vec(&game.snapshot()).unwrap();
    assert_eq!(
        game.submit(&shield).unwrap_err().code,
        ErrorCode::StaleRevision
    );
    assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), after);
}

fn cast_on_a_controlled_commander(
    catalog: Arc<Catalog>,
    spell: &str,
    mana_source: &str,
) -> (Game, ObjectRef, Transition) {
    let mut commander = fixture_card(REAL_ISAMARU, OPPONENT, CASTER, Zone::Battlefield);
    commander.commander = true;
    let mut game = Game::from_checked_fixture(
        catalog,
        fixture(vec![
            fixture_card(spell, CASTER, CASTER, Zone::Hand),
            fixture_card(mana_source, CASTER, CASTER, Zone::Battlefield),
            commander,
        ]),
    )
    .unwrap();
    let object = game
        .state
        .objects_in(CASTER, Zone::Battlefield)
        .iter()
        .filter_map(|id| game.state.card(*id))
        .find(|card| card.commander.is_some())
        .unwrap()
        .reference();
    let mana = issue_command(
        &game,
        CASTER,
        |action| matches!(action, Action::Activate { .. }),
        Selection::default(),
    );
    game.submit(&mana).unwrap();
    let cast = issue_command(
        &game,
        CASTER,
        |action| matches!(action, Action::Cast { .. }),
        Selection {
            choices: vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object },
                }],
            }],
        },
    );
    game.submit(&cast).unwrap();
    let pass = issue_command(
        &game,
        CASTER,
        |action| *action == Action::Pass,
        Selection::default(),
    );
    game.submit(&pass).unwrap();
    let pass = issue_command(
        &game,
        OPPONENT,
        |action| *action == Action::Pass,
        Selection::default(),
    );
    let resolution = game.submit(&pass).unwrap();
    (game, object, resolution)
}

#[test]
#[ignore = "requires the real compiled artifact specified by NP_NATIVE_CERT_PACK"]
fn real_unsummon_commander_replacement_round_trips_both_destinations() {
    let path = std::env::var_os("NP_NATIVE_CERT_PACK").expect("set NP_NATIVE_CERT_PACK");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let (mut paused, target, first_pass) =
        cast_on_a_controlled_commander(catalog.clone(), REAL_UNSUMMON, REAL_ISLAND);
    let old = paused.state.object(target).unwrap();
    assert_eq!(old.zone, Zone::Battlefield);
    assert_eq!(old.owner, OPPONENT);
    assert_eq!(old.controller, CASTER);
    let designation = old.commander.unwrap();
    let [entry] = scheduler::stack(&paused.state) else {
        panic!("Unsummon must still be resolving");
    };
    let stack_id = entry.id;
    assert!(entry.targets_checked);
    assert_eq!(entry.instruction, 0);
    assert!(!first_pass.events.iter().any(|event| {
        matches!(event.kind, EventKind::ZoneChanged { from: Some(from), .. } if from == target)
            || matches!(event.kind, EventKind::Scheduler(SchedulerEvent::StackResolved { stack }) if stack == stack_id)
    }));

    assert_eq!(paused.decision_owner(), Some(OPPONENT));
    for viewer in [Viewer::Seat(CASTER), Viewer::Spectator] {
        assert!(paused.observe(viewer).unwrap().decision.is_none());
    }
    let decision = paused
        .observe(Viewer::Seat(OPPONENT))
        .unwrap()
        .decision
        .unwrap();
    assert_eq!(decision.offers.len(), 1);
    let offer = &decision.offers[0];
    assert_eq!(offer.action, Action::Choose);
    assert_eq!(offer.choices.len(), 1);
    let slot = &offer.choices[0];
    assert_eq!(slot.id, "replacement");
    assert_eq!(
        slot.options,
        [
            ChoiceValue::Option {
                id: "normal".into()
            },
            ChoiceValue::Option {
                id: "command".into()
            },
        ]
    );

    let checkpoint = serde_json::to_vec(&paused.snapshot()).unwrap();
    let mut foreign = issue_command(
        &paused,
        OPPONENT,
        |action| *action == Action::Choose,
        choose_replacement("command"),
    );
    foreign.pilot = CASTER;
    assert_eq!(
        paused.submit(&foreign).unwrap_err().code,
        ErrorCode::ForeignPilot
    );
    let malformed = issue_command(
        &paused,
        OPPONENT,
        |action| *action == Action::Choose,
        choose_replacement("remain"),
    );
    assert_eq!(
        paused.submit(&malformed).unwrap_err().code,
        ErrorCode::InvalidSelection
    );
    assert_eq!(serde_json::to_vec(&paused.snapshot()).unwrap(), checkpoint);

    for (choice, destination) in [("normal", Zone::Hand), ("command", Zone::Command)] {
        let mut restored = Game::restore(
            catalog.clone(),
            serde_json::from_slice(&checkpoint).unwrap(),
        )
        .unwrap();
        assert_eq!(
            restored
                .observe(Viewer::Seat(OPPONENT))
                .unwrap()
                .decision
                .unwrap(),
            decision
        );
        let reply = issue_command(
            &restored,
            OPPONENT,
            |action| *action == Action::Choose,
            choose_replacement(choice),
        );
        let result = restored.submit(&reply).unwrap();
        let moved = restored.state.card(target.id).unwrap();
        assert_eq!(moved.zone, destination);
        assert_eq!(moved.controller, OPPONENT);
        assert_eq!(moved.commander, Some(designation));
        assert!(!moved.commander_zone_pending);
        assert_eq!(moved.incarnation, target.incarnation + 1);
        assert!(
            restored
                .state
                .objects_in(OPPONENT, destination)
                .contains(&target.id)
        );
        assert!(scheduler::stack(&restored.state).is_empty());

        let expected_to = (destination == Zone::Command).then_some(moved.reference());
        let moves: Vec<_> = result
            .events
            .iter()
            .enumerate()
            .filter_map(|(index, event)| match event.kind {
                EventKind::ZoneChanged {
                    from: Some(from),
                    origin,
                    to,
                    destination: actual,
                } if from == target => Some((index, origin, to, actual)),
                _ => None,
            })
            .collect();
        assert_eq!(moves.len(), 1);
        assert_eq!(
            (moves[0].1, moves[0].2, moves[0].3),
            (Zone::Battlefield, expected_to, destination)
        );
        let resolutions: Vec<_> = result.events.iter().enumerate().filter_map(|(index, event)| {
            matches!(event.kind, EventKind::Scheduler(SchedulerEvent::StackResolved { stack }) if stack == stack_id).then_some(index)
        }).collect();
        assert_eq!(resolutions.len(), 1);
        assert!(moves[0].0 < resolutions[0]);
        assert_eq!(
            restored
                .state
                .objects_in(CASTER, Zone::Graveyard)
                .iter()
                .filter(|id| restored
                    .state
                    .card(**id)
                    .is_some_and(|card| card.definition == REAL_UNSUMMON))
                .count(),
            1
        );
        let after = serde_json::to_vec(&restored.snapshot()).unwrap();
        assert_eq!(
            restored.submit(&reply).unwrap_err().code,
            ErrorCode::StaleRevision
        );
        assert_eq!(serde_json::to_vec(&restored.snapshot()).unwrap(), after);
    }

    let (mut killed, target, resolution) =
        cast_on_a_controlled_commander(catalog, REAL_BOLT, REAL_MOUNTAIN);
    let in_graveyard = killed.state.card(target.id).unwrap();
    assert_eq!(in_graveyard.zone, Zone::Graveyard);
    assert!(in_graveyard.commander_zone_pending);
    assert!(resolution.events.iter().any(|event| {
        matches!(event.kind, EventKind::ZoneChanged { from: Some(from), origin: Zone::Battlefield, destination: Zone::Graveyard, .. } if from == target)
    }));
    let remain = issue_command(
        &killed,
        OPPONENT,
        |action| matches!(action, Action::CommanderZone { .. }),
        Selection {
            choices: vec![ChoiceInput {
                slot: "commander_zone".into(),
                values: vec![ChoiceValue::Option {
                    id: "remain".into(),
                }],
            }],
        },
    );
    killed.submit(&remain).unwrap();
    let retained = killed.state.card(target.id).unwrap();
    assert_eq!(retained.zone, Zone::Graveyard);
    assert!(!retained.commander_zone_pending);
}
