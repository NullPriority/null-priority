use crate::game::Game;
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationCost, ActivationResult, ActivationSpec,
    ActivationTiming, CardDefinition, CardProvenance, CardType, Catalog, CounterKind, Keyword,
    ManaColor, ManaCost, ManaOutput, ObjectPredicate, Operation, TargetRequirement,
    TokenDefinition, fixture_catalog_with_tokens,
};
use crate::game::effects::{self, EffectProgress, InstructionOutcome};
use crate::game::events::{
    self, DamageModifierEffect, DamageScope, DamageTarget, EventKind, NewDamageModifier,
    PreventionAmount,
};
use crate::game::layers::{self, Modifier};
use crate::game::scheduler::{
    self, ProgramRef, SchedulerEvent, StackEntry, StackKind, StackObject,
};
use crate::game::state::{
    Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, StackId, State, Zone,
};
use crate::game::wire::{
    Action, ChoiceInput, ChoiceValue, Command, ErrorCode, Selection, Target, Transition, Viewer,
};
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
        layout: Default::default(),
        secondary_face: None,
        snow: false,
        world: false,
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
        colors: vec![ManaColor::Red],
        color_identity: vec![ManaColor::Red],
        mana_cost: Some(ManaCost {
            generic: 0,
            colored: [0, 0, 0, 1, 0, 0],
        }),
        aura_enchant: None,
        abilities: vec![AbilityDefinition {
            id: format!("{id}{ABILITY_SUFFIX}"),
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
        source: CardProvenance {
            oracle_source_hash: pin.clone(),
            rulings_source_hash: pin.clone(),
            card_program_fingerprint: pin,
            commander_legal: true,
        },
            saga_final_chapter: None,
    }
}

fn load_catalog(spell: CardDefinition, creature: CardDefinition) -> Result<Catalog, String> {
    fixture_catalog_with_tokens(vec![spell, creature], vec![]).map_err(|error| error.to_string())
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
        note: None,
        public_announcement: None,
        paid_cost: None,
        previous_effect_result: None,
        action_announcement: None,
        counter_target_snapshot: None,
        is_copy: false,
        ward_payment: None,
        trigger_context: Default::default(),
        trigger_source_damage: None,
        triggered_modes: Vec::new(),
        triggered_target_groups: Vec::new(),
        triggered_damage_shares: Vec::new(),
        trigger_declaration: None,
        trigger_occurrence: None,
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
        reflexive_body: Vec::new(),
        reflexive_paid_x: None,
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
fn targeted_x_draw_uses_the_paid_declaration_and_only_the_announced_player() {
    use crate::game::artifacts::cost::{CostDeclaration, CostSpec, PaidCostReceipt};
    use crate::game::artifacts::fixture_catalog_v6;
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};

    let mut spell = fixture_definition(
        SPELL,
        CardType::Sorcery,
        vec![TargetRequirement::Player],
        vec![Operation::DrawForAmount {
            amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            target: 0,
        }],
    );
    assert!(fixture_catalog_v6(vec![spell.clone()]).is_err());
    spell.abilities[0].costs = Some(CostSpec { x_units: 1, ..Default::default() });
    let mut invalid = spell.clone();
    invalid.abilities[0].targets[0] = TargetRequirement::Creature;
    assert!(fixture_catalog_v6(vec![invalid]).is_err());
    let creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
    for x in [0, 2] {
        let mut state = fixture_state(&catalog, vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Library),
            fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Library),
        ]);
        let announced_source = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let mut entry = begin_fixture_resolution(&mut state, vec![Target::Player { seat: OPPONENT }]);
        assert!(effects::resolve_next_instruction(&mut state, &catalog, &entry).is_err());
        assert!(state.objects_in(OPPONENT, Zone::Hand).is_empty());
        entry.paid_cost = Some(PaidCostReceipt {
            payer: CASTER,
            announced_source,
            ability: format!("{SPELL}{ABILITY_SUFFIX}"),
            declaration: CostDeclaration { announced_x: Some(x), ..Default::default() },
            mana_spent: [0, 0, 0, 1, 0, x],
            spent_sources: vec![],
            default_destination: None,
            intrinsic_counter_prohibition: false,
            objects: vec![],
            source_damage: None,
            source_payment: None,
            counter: None,
            activation_price: None,
            granted_play: None,
        });
        assert!(matches!(
            effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(_)
        ));
        assert_eq!(state.objects_in(OPPONENT, Zone::Hand).len(), x as usize);
        assert!(state.objects_in(CASTER, Zone::Hand).is_empty());
        assert_eq!(events::journal(&state).iter().filter(|event|
            matches!(event.kind, EventKind::CardDrawn { seat: OPPONENT, .. })).count(), x as usize);
    }
}

#[test]
fn returned_creature_controller_draw_is_not_redirected_to_its_owner() {
    use crate::game::artifacts::{RecipientRef, fixture_catalog_v6};
    let mut spell = fixture_definition(SPELL, CardType::Instant, vec![TargetRequirement::Creature],
        vec![Operation::ReturnToHand { target: 0 },
             Operation::DrawFor { amount: 1, recipient: RecipientRef::TargetController { slot: 0 } }]);
    let creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    let catalog = fixture_catalog_v6(vec![spell.clone(), creature]).unwrap();
    spell.abilities[0].instructions.swap(0, 1);
    assert!(fixture_catalog_v6(vec![spell]).is_err());
    let mut state = fixture_state(&catalog, vec![
        fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
        fixture_card(CREATURE, CASTER, OPPONENT, Zone::Battlefield),
        fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Library),
    ]);
    let object = state.battlefield().next().unwrap().reference();
    let mut entry = begin_fixture_resolution(&mut state, vec![Target::Object { object }]);
    effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
    assert!(state.object(object).is_err());
    entry.instruction += 1;
    effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
    assert_eq!(state.objects_in(CASTER, Zone::Hand).len(), 1);
    assert_eq!(state.objects_in(OPPONENT, Zone::Hand).len(), 1);
    assert!(!state.player(CASTER).unwrap().attempted_empty_draw);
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
    assert!(matches!(
        draw.kind,
        EventKind::CardDrawn { seat: CASTER, .. }
    ));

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
fn resolved_counter_placement_discovers_one_trigger_for_the_placing_controller() {
    use crate::game::artifacts::{TriggerEvent, fixture_ability, fixture_catalog_v6};
    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing};

    let spell = fixture_definition(
        SPELL,
        CardType::Sorcery,
        vec![TargetRequirement::Creature],
        vec![Operation::AddCounters { target: 0, kind: CounterKind::PlusOnePlusOne, count: 2 }],
    );
    let mut host = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    host.abilities.push(fixture_ability(
        format!("{CREATURE}:trigger"),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::CounterPlaced {
                    subject: SubjectRelation::Source,
                    predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                    counter: Some("+1/+1".into()),
                    per_counter: false,
                    threshold: None,
                    actor_controller: true,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        },
        vec![],
        vec![Operation::Draw { amount: 1 }],
    ));
    let catalog = fixture_catalog_v6(vec![spell, host]).unwrap();
    for owner in [CASTER, OPPONENT] {
        let mut state = fixture_state(&catalog, vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(CREATURE, owner, owner, Zone::Battlefield),
        ]);
        let object = state.battlefield().next().unwrap().reference();
        let entry = begin_fixture_resolution(&mut state, vec![Target::Object { object }]);
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
        let waiting = events::waiting_triggers_for_source(&state, object);
        assert_eq!(waiting.len(), usize::from(owner == CASTER));
        assert!(events::journal(&state).iter().any(|row| matches!(
            row.kind,
            EventKind::CounterPlaced { subject, actor: Some(CASTER), amount: 2, .. }
                if subject == object
        )));
    }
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
        vec![Operation::ModifyTarget {
            target: 0,
            modifier: Modifier {
                granted_abilities: Vec::new(),
                power: 0,
                toughness: 0,
                keywords: vec![],
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
            condition: None,
        }],
    );
    let non_token_definition = fixture_definition(
        SPELL,
        CardType::Instant,
        vec![],
        vec![Operation::CreateToken {
            token: CREATURE.into(),
            count: 1,
            recipient: None,
            tapped: false,
            attacking: false,
            cleanup: None,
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
            .contains("invalid temporary target modifier")
    );
    assert!(
        load_catalog(non_token_definition, creature)
            .unwrap_err()
            .contains("exact derivative closure missing")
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
    mountain.colors.clear();
    mountain.subtypes = vec!["mountain".into()];
    mountain.abilities[0].kind = AbilityKind::Activated {
        activation: ActivationSpec {
            access: Default::default(),
            spend_restriction: None,
            requirements: Default::default(),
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
            result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 1, 0, 0])),
        },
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
                scope_filter: None,
                effect,
                label: label.into(),
                expires_after_turn: None,
                combat: None,
                application_group: None,
                source: None,
                aftermath_token: None,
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
                    ..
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

#[test]
fn one_resolution_keeps_its_target_after_granting_opposing_hexproof() {
    let battlefield = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        ..ObjectPredicate::default()
    };
    let qualifying = ObjectPredicate {
        types_all: vec![CardType::Creature, CardType::Artifact],
        ..battlefield.clone()
    };
    let keyword = |keyword| Operation::ModifyTarget {
        target: 0,
        modifier: Modifier {
            granted_abilities: Vec::new(),
            power: 0,
            toughness: 0,
            keywords: vec![keyword],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        },
        condition: None,
    };
    let spell = fixture_definition(
        SPELL,
        CardType::Instant,
        vec![TargetRequirement::Object {
            predicate: battlefield,
        }],
        vec![
            keyword(Keyword::Hexproof),
            keyword(Keyword::Indestructible),
            Operation::ModifyTarget {
                target: 0,
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power: 2,
                    toughness: 2,
                    keywords: vec![],
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
                condition: Some(qualifying),
            },
        ],
    );
    for artifact in [false, true] {
        let mut creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
        if artifact {
            creature.card_types.push(CardType::Artifact);
        }
        let catalog = load_catalog(spell.clone(), creature).unwrap();
        let mut state = fixture_state(
            &catalog,
            vec![
                fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
                fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Battlefield),
            ],
        );
        let receiver = state
            .card(state.objects_in(OPPONENT, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        state.add_counters(receiver, "+1/+1", 1).unwrap();
        let mut entry =
            begin_fixture_resolution(&mut state, vec![Target::Object { object: receiver }]);
        assert!(effects::validate_resolution_targets(&state, &catalog, &entry).unwrap());

        assert!(matches!(
            effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        // A new resolution preflight would refuse this target, but the current
        // instruction sequence already checked legality at its start.
        assert!(!effects::validate_resolution_targets(&state, &catalog, &entry).unwrap());
        entry.instruction += 1;
        assert!(matches!(
            effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        entry.instruction += 1;
        let expected = if artifact {
            InstructionOutcome::Applied
        } else {
            InstructionOutcome::Skipped
        };
        assert!(
            matches!(effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(outcome) if outcome == expected)
        );
        let facts = layers::current_characteristics(&state, &catalog, receiver)
            .unwrap()
            .unwrap();
        assert!(facts.has_keyword(Keyword::Hexproof));
        assert!(facts.has_keyword(Keyword::Indestructible));
        let expected_power = if artifact { 5 } else { 3 };
        assert_eq!(
            (facts.power, facts.toughness),
            (Some(expected_power), Some(expected_power))
        );
    }
}

#[test]
fn loaded_derived_tokens_create_distinct_nonphysical_objects() {
    let parent_ability = format!("{SPELL}{ABILITY_SUFFIX}");
    let token_id = format!("token:{parent_ability}:0");
    let spell = fixture_definition(
        SPELL,
        CardType::Sorcery,
        vec![],
        vec![Operation::CreateToken {
            token: token_id.clone(),
            count: 2,
            recipient: None,
            tapped: false,
            attacking: false,
            cleanup: None,
        }],
    );
    let token = TokenDefinition {
        instruction_path: None,
        id: token_id.clone(),
        parent_card: SPELL.into(),
        parent_ability,
        definition_sha256: String::new(),
        name: "Drake Token".into(),
        card_types: vec![CardType::Creature],
        subtypes: vec!["drake".into()],
        colors: vec![ManaColor::Blue],
        power: Some(2),
        toughness: Some(2),
        keywords: vec![Keyword::Flying],
        abilities: vec![],
        legendary: false,
    };
    let catalog = fixture_catalog_with_tokens(vec![spell], vec![token]).unwrap();
    let physical = fixture(vec![fixture_card(&token_id, CASTER, CASTER, Zone::Hand)]);
    assert!(State::from_fixture(&catalog, physical).is_err());
    let mut state = fixture_state(
        &catalog,
        vec![fixture_card(SPELL, CASTER, CASTER, Zone::Hand)],
    );
    let entry = begin_fixture_resolution(&mut state, vec![]);
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    let [left, right] = state.objects_in(CASTER, Zone::Battlefield) else {
        panic!("one creation must add two actual battlefield objects");
    };
    assert_ne!(left, right);
    for &id in [left, right] {
        let token = state.card(id).unwrap();
        assert_eq!(token.definition, token_id);
        assert!(token.physical.is_none());
        let stats = layers::current_characteristics(&state, &catalog, token.reference())
            .unwrap()
            .unwrap();
        assert_eq!((stats.power, stats.toughness), (Some(2), Some(2)));
        assert_eq!(stats.colors, [ManaColor::Blue]);
        assert!(stats.has_keyword(Keyword::Flying));
    }
    assert_eq!(
        events::journal(&state)
            .iter()
            .filter(|event| matches!(
                event.kind,
                EventKind::ZoneChanged {
                    origin: Zone::Outside,
                    destination: Zone::Battlefield,
                    ..
                }
            ))
            .count(),
        2
    );
}

#[test]
#[ignore = "requires the compiled M2 mechanics pack in NP_NATIVE_GAME_PACK_V2"]
fn real_expedite_draws_once_only_if_its_required_target_is_legal() {
    const EXPEDITE: &str = "3501a839-eef5-44e4-8637-b5754780454e";
    const BEARS: &str = "14c8f55d-d177-4c25-a931-ebeb9e6062a0";
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V2").expect("set NP_NATIVE_GAME_PACK_V2");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());

    fn target_choice(object: ObjectRef) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object },
                }],
            }],
        }
    }

    fn pass(game: &mut Game, seat: SeatId) -> Transition {
        let command = issue_command(
            game,
            seat,
            |action| *action == Action::Pass,
            Selection::default(),
        );
        game.submit(&command).unwrap()
    }

    for counter_target in [false, true] {
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            fixture(vec![
                fixture_card(EXPEDITE, CASTER, CASTER, Zone::Hand),
                fixture_card(REAL_MOUNTAIN, CASTER, CASTER, Zone::Battlefield),
                fixture_card(BEARS, CASTER, CASTER, Zone::Library),
                fixture_card(BEARS, OPPONENT, OPPONENT, Zone::Battlefield),
                fixture_card(REAL_BOLT, OPPONENT, OPPONENT, Zone::Hand),
                fixture_card(REAL_MOUNTAIN, OPPONENT, OPPONENT, Zone::Battlefield),
            ]),
        )
        .unwrap();
        let receiver = game
            .state
            .objects_in(OPPONENT, Zone::Battlefield)
            .iter()
            .filter_map(|id| game.state.card(*id))
            .find(|card| card.definition == BEARS)
            .unwrap()
            .reference();
        let pay = issue_command(
            &game,
            CASTER,
            |action| matches!(action, Action::Activate { .. }),
            Selection::default(),
        );
        game.submit(&pay).unwrap();
        let cast = issue_command(
            &game,
            CASTER,
            |action| matches!(action, Action::Cast { .. }),
            target_choice(receiver),
        );
        game.submit(&cast).unwrap();
        let expedite = scheduler::stack(&game.state)[0].id;
        pass(&mut game, CASTER);

        if counter_target {
            let pay = issue_command(
                &game,
                OPPONENT,
                |action| matches!(action, Action::Activate { .. }),
                Selection::default(),
            );
            game.submit(&pay).unwrap();
            let answer = issue_command(
                &game,
                OPPONENT,
                |action| matches!(action, Action::Cast { .. }),
                target_choice(receiver),
            );
            game.submit(&answer).unwrap();
            pass(&mut game, OPPONENT);
            let bolt = pass(&mut game, CASTER);
            assert!(bolt.events.iter().any(|event| matches!(event.kind, EventKind::Damage { target: DamageTarget::Object(target), dealt: 3, .. } if target == receiver)));
            assert_eq!(game.state.card(receiver.id).unwrap().zone, Zone::Graveyard);
            pass(&mut game, CASTER);
        }
        let resolution = pass(&mut game, OPPONENT);
        let draws = resolution
            .events
            .iter()
            .filter(|event| matches!(event.kind, EventKind::CardDrawn { seat: CASTER, .. }))
            .count();
        let fizzle = resolution.events.iter().any(|event| matches!(event.kind, EventKind::Scheduler(SchedulerEvent::StackFizzled{stack}) if stack == expedite));
        assert_eq!(draws, usize::from(!counter_target));
        assert_eq!(fizzle, counter_target);
        assert_eq!(
            game.state.objects_in(CASTER, Zone::Library).len(),
            usize::from(counter_target)
        );
        if !counter_target {
            let facts = layers::current_characteristics(&game.state, &catalog, receiver)
                .unwrap()
                .unwrap();
            assert!(facts.has_keyword(Keyword::Haste));
        }
        assert!(scheduler::stack(&game.state).is_empty());
    }
}

#[test]
#[ignore = "requires the unchanged real development roster in NP_NATIVE_DEVELOPMENT_PACK_V2"]
fn real_self_entry_damage_uses_live_or_departure_source_and_never_damages_a_stale_target() {
    const KAVU: &str = "b215196a-3716-451f-bdbd-d16c05ace5b4";
    const ARCHER: &str = "3792763c-7aa0-4055-b8a1-3257e0443ef1";
    const BEARS: &str = "14c8f55d-d177-4c25-a931-ebeb9e6062a0";
    const HEROISM: &str = "a167d593-cded-43e1-b9bb-2287dbd0cbec";
    const MURDER: &str = "938b4e2c-88d9-4637-bc00-e228920c9a78";
    const PLAINS: &str = "bc71ebf6-2056-41f7-be35-b2e5c34afa99";
    const SWAMP: &str = "56719f6a-1a6c-4c0a-8d21-18f7d7350b68";

    fn card_ref(game: &Game, seat: SeatId, zone: Zone, definition: &str) -> ObjectRef {
        game.state
            .objects_in(seat, zone)
            .iter()
            .filter_map(|id| game.state.card(*id))
            .find(|card| card.definition == definition)
            .unwrap()
            .reference()
    }

    fn choose_target(target: Target) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target { target }],
            }],
        }
    }

    fn tap_lands(game: &mut Game, seat: SeatId, count: usize) {
        let lands: Vec<_> = game
            .state
            .objects_in(seat, Zone::Battlefield)
            .iter()
            .filter_map(|id| game.state.card(*id))
            .filter(|card| {
                !card.tapped && [REAL_MOUNTAIN, PLAINS, SWAMP].contains(&card.definition.as_str())
            })
            .map(|card| card.reference())
            .take(count)
            .collect();
        assert_eq!(lands.len(), count);
        for land in lands {
            let command = issue_command(
                game,
                seat,
                |action| matches!(action, Action::Activate { source, .. } if source == &land),
                Selection::default(),
            );
            game.submit(&command).unwrap();
        }
    }

    fn cast(game: &mut Game, seat: SeatId, definition: &str, target: Option<Target>) {
        let casting = card_ref(game, seat, Zone::Hand, definition);
        let command = issue_command(
            game,
            seat,
            |action| matches!(action, Action::Cast { source, .. } if source == &casting),
            target.map_or_else(Selection::default, choose_target),
        );
        game.submit(&command).unwrap();
    }

    fn pass(game: &mut Game, seat: SeatId) -> Transition {
        let command = issue_command(
            game,
            seat,
            |action| *action == Action::Pass,
            Selection::default(),
        );
        game.submit(&command).unwrap()
    }

    fn pass_round(game: &mut Game, first: SeatId) -> Transition {
        pass(game, first);
        pass(game, if first == CASTER { OPPONENT } else { CASTER })
    }

    #[derive(Clone, Copy, PartialEq)]
    enum Scenario {
        Live,
        Departed,
        StaleTarget,
        Archer,
    }

    let pack = std::env::var_os("NP_NATIVE_DEVELOPMENT_PACK_V2")
        .expect("set NP_NATIVE_DEVELOPMENT_PACK_V2");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(pack).unwrap()).unwrap());
    assert_eq!(catalog.decks().len(), 8);
    assert_eq!(catalog.cards().filter(|card| !card.token).count(), 259);
    for case in [
        Scenario::Live,
        Scenario::Departed,
        Scenario::StaleTarget,
        Scenario::Archer,
    ] {
        let (definition, amount, mana) = if case == Scenario::Archer {
            (ARCHER, 1, SWAMP)
        } else {
            (KAVU, 4, REAL_MOUNTAIN)
        };
        let mut cards = vec![
            fixture_card(definition, CASTER, CASTER, Zone::Hand),
            fixture_card(BEARS, OPPONENT, OPPONENT, Zone::Battlefield),
            fixture_card(REAL_MOUNTAIN, OPPONENT, OPPONENT, Zone::Battlefield),
        ];
        cards.extend(
            [mana, REAL_MOUNTAIN, REAL_MOUNTAIN, REAL_MOUNTAIN]
                .map(|land| fixture_card(land, CASTER, CASTER, Zone::Battlefield)),
        );
        if case == Scenario::Departed {
            cards.extend([
                fixture_card(HEROISM, CASTER, CASTER, Zone::Hand),
                fixture_card(PLAINS, CASTER, CASTER, Zone::Battlefield),
                fixture_card(REAL_MOUNTAIN, CASTER, CASTER, Zone::Battlefield),
                fixture_card(MURDER, OPPONENT, OPPONENT, Zone::Hand),
                fixture_card(SWAMP, OPPONENT, OPPONENT, Zone::Battlefield),
                fixture_card(SWAMP, OPPONENT, OPPONENT, Zone::Battlefield),
            ]);
        }
        if case == Scenario::StaleTarget {
            cards.push(fixture_card(REAL_BOLT, OPPONENT, OPPONENT, Zone::Hand));
        }
        let mut game = Game::from_checked_fixture(catalog.clone(), fixture(cards)).unwrap();
        let bears = card_ref(&game, OPPONENT, Zone::Battlefield, BEARS);
        tap_lands(&mut game, CASTER, 4);
        cast(&mut game, CASTER, definition, None);
        let arrival = pass_round(&mut game, CASTER);
        let source = card_ref(&game, CASTER, Zone::Battlefield, definition);
        let discovered = arrival
            .events
            .iter()
            .find(|event| {
                matches!(&event.kind, EventKind::TriggerDiscovered { occurrence }
                if occurrence.source == Some(source) && occurrence.card == definition)
            })
            .unwrap();
        assert!(arrival.events.iter().any(|event| Some(event.id) == discovered.cause
            && matches!(event.kind, EventKind::ZoneChanged { to: Some(entered), destination: Zone::Battlefield, .. } if entered == source)));
        assert!(
            !arrival
                .events
                .iter()
                .any(|event| matches!(event.kind, EventKind::Damage { .. }))
        );

        let decision = |action: &Action| matches!(action, Action::ChooseTriggerTargets { .. });
        let player = Target::Player { seat: OPPONENT };
        if case != Scenario::Archer {
            let bad = issue_command(&game, CASTER, decision, choose_target(player));
            let before = serde_json::to_vec(&game.snapshot()).unwrap();
            assert_eq!(
                game.submit(&bad).unwrap_err().code,
                ErrorCode::InvalidSelection
            );
            assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), before);
        }
        let (selected, recipient) = if case == Scenario::Archer {
            (player, DamageTarget::Player(OPPONENT))
        } else {
            (
                Target::Object { object: bears },
                DamageTarget::Object(bears),
            )
        };
        let confirm = issue_command(&game, CASTER, decision, choose_target(selected));
        game.submit(&confirm).unwrap();
        let stack_id = scheduler::stack(&game.state)[0].id;
        if case == Scenario::Departed {
            tap_lands(&mut game, CASTER, 2);
            cast(
                &mut game,
                CASTER,
                HEROISM,
                Some(Target::Object { object: source }),
            );
            pass_round(&mut game, CASTER);
            assert!(
                layers::current_characteristics(&game.state, &catalog, source)
                    .unwrap()
                    .unwrap()
                    .has_keyword(Keyword::Lifelink)
            );
            pass(&mut game, CASTER);
            tap_lands(&mut game, OPPONENT, 3);
            cast(
                &mut game,
                OPPONENT,
                MURDER,
                Some(Target::Object { object: source }),
            );
            pass_round(&mut game, OPPONENT);
            assert_eq!(game.state.card(source.id).unwrap().zone, Zone::Graveyard);
            let saved = serde_json::to_vec(&game.snapshot()).unwrap();
            game = Game::restore(catalog.clone(), serde_json::from_slice(&saved).unwrap()).unwrap();
            assert!(game.state.object(source).is_err());
        } else if case == Scenario::StaleTarget {
            pass(&mut game, CASTER);
            tap_lands(&mut game, OPPONENT, 1);
            cast(
                &mut game,
                OPPONENT,
                REAL_BOLT,
                Some(Target::Object { object: bears }),
            );
            pass_round(&mut game, OPPONENT);
            assert!(game.state.object(bears).is_err());
        }

        let resolution = pass_round(&mut game, CASTER);
        if case == Scenario::StaleTarget {
            assert!(resolution.events.iter().any(|event|
                matches!(event.kind, EventKind::Scheduler(SchedulerEvent::StackFizzled { stack }) if stack == stack_id)));
            assert!(
                !resolution
                    .events
                    .iter()
                    .any(|event| matches!(event.kind, EventKind::Damage { .. }))
            );
            continue;
        }
        let mut issued = resolution
            .events
            .iter()
            .filter_map(|event| match event.kind {
                EventKind::Damage {
                    source,
                    target,
                    dealt,
                    combat: false,
                    ..
                } if target == recipient => Some((event, source, dealt)),
                _ => None,
            });
        let (damage, facts, dealt) = issued.next().expect("one actual damage result");
        assert!(issued.next().is_none());
        assert_eq!(damage.cause, Some(discovered.id));
        assert_eq!(dealt, amount);
        assert_eq!(facts.object, Some(source));
        assert_eq!(facts.controller, CASTER);
        assert_eq!(
            facts.colors,
            events::SourceColors::from_colors(&[if case == Scenario::Archer {
                ManaColor::Black
            } else {
                ManaColor::Red
            }])
        );
        assert_eq!(facts.keywords.lifelink, case == Scenario::Departed);
        assert_eq!(
            game.state.player(CASTER).unwrap().life,
            if case == Scenario::Departed { 44 } else { 40 }
        );
        assert_eq!(
            game.state.player(OPPONENT).unwrap().life,
            if case == Scenario::Archer { 39 } else { 40 }
        );
    }
}

#[test]
fn unadmitted_activation_timing_stays_outside_damage_admission() {
    let mut creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    creature.abilities.push(AbilityDefinition {
        id: format!("{CREATURE}:ability:damage"),
        kind: AbilityKind::Activated {
            activation: ActivationSpec {
                access: Default::default(),
                spend_restriction: None,
                requirements: Default::default(),
                timing: ActivationTiming::Sorcery,
                cost: ActivationCost {
                    mana: ManaCost {
                        generic: 0,
                        colored: [0; 6],
                    },
                    tap_source: false,
                    untap_source: false,
                    sacrifice_source: true,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Stack,
            },
        },
        targets: vec![TargetRequirement::AnyTarget],
        instructions: vec![Operation::Damage {
            amount: 1,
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
    let error = fixture_catalog_with_tokens(vec![creature], vec![])
        .unwrap_err()
        .to_string();
    assert!(error.contains("damage.nonspell_source"), "{error}");
    assert!(error.contains("sealed self-entry trigger"), "{error}");
}

#[test]
fn registered_delays_anchor_firings_and_preserve_their_exact_waiting_incarnation() {
    use crate::game::artifacts::TriggerEvent;
    use crate::game::events::{DelayClock, DelayRepetition, DelayedRegistration, TriggerSpec};
    use crate::game::scheduler::Step;

    let mut card = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    let ability = format!("{CREATURE}:trigger");
    card.abilities.push(AbilityDefinition {
        id: ability.clone(),
        kind: AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        targets: vec![],
        instructions: vec![Operation::Draw { amount: 1 }],
        costs: None,
        modes: vec![],
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: vec![],
    });
    let catalog = crate::game::artifacts::fixture_catalog_v6(vec![card]).unwrap();
    let mut state = fixture_state(
        &catalog,
        vec![
            fixture_card(CREATURE, CASTER, CASTER, Zone::Battlefield),
            fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Battlefield),
        ],
    );
    let source = state.card(state.objects_in(CASTER, Zone::Battlefield)[0]).unwrap().reference();
    let referred = state.card(state.objects_in(OPPONENT, Zone::Battlefield)[0]).unwrap().reference();
    events::enable_event_time(&mut state).unwrap();
    state.scheduler.turn.number = 1;
    state.scheduler.turn.step = Step::Opening;
    state.scheduler.step_occurrence = 0;
    events::emit(
        &mut state,
        EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::TurnBegan {
            active: CASTER,
            number: 1,
        }),
    )
    .unwrap();
    state.scheduler.turn.step = Step::PrecombatMain;
    state.scheduler.step_occurrence = 1;
    let created = events::publish_step(&mut state, &catalog, 1, CASTER, Step::PrecombatMain).unwrap();
    let spec = TriggerSpec {
        source: Some(source),
        controller: CASTER,
        card: CREATURE.into(),
        ability,
    };
    let clock = DelayClock::EndStep { turn: 1 };
    let repeated = events::schedule_registered_trigger(
        &mut state,
        &catalog,
        clock,
        spec.clone(),
        created,
        DelayedRegistration {
            repetition: DelayRepetition::EachBoundary,
            expires_turn: Some(2),
            referred: vec![referred],
        },
    ).unwrap();
    let one_shot = events::schedule_registered_trigger(
        &mut state,
        &catalog,
        clock,
        spec.clone(),
        created,
        DelayedRegistration {
            repetition: DelayRepetition::Once,
            expires_turn: Some(2),
            referred: vec![referred],
        },
    ).unwrap();
    let waiting = serde_json::to_vec(&state).unwrap();
    assert!(events::schedule_registered_trigger(
        &mut state,
        &catalog,
        clock,
        spec,
        created,
        DelayedRegistration {
            repetition: DelayRepetition::Once,
            expires_turn: Some(2),
            referred: vec![referred, referred],
        },
    ).is_err());
    assert_eq!(serde_json::to_vec(&state).unwrap(), waiting);
    events::advance_delays(&mut state, clock).unwrap();
    assert_eq!(serde_json::to_vec(&state).unwrap(), waiting);
    let mut state: State = serde_json::from_slice(&waiting).unwrap();
    state.events.validate().unwrap();
    state.events.validate_catalog(&catalog).unwrap();

    let advance = |state: &mut State, number, step| {
        if state.scheduler.turn.number != number {
            state.scheduler.turn.number = number;
            events::emit(
                state,
                EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::TurnBegan {
                    active: CASTER,
                    number,
                }),
            )
            .unwrap();
        }
        state.scheduler.turn.step = step;
        state.scheduler.step_occurrence += 1;
        events::publish_step(state, &catalog, number, CASTER, step).unwrap()
    };
    let first_end = advance(&mut state, 1, Step::End);
    let departure = events::ZoneProposal::for_object(&state, referred, Zone::Graveyard, None).unwrap();
    let graveyard = events::move_zone(&mut state, &catalog, departure).unwrap();
    assert_ne!(referred, graveyard.object);
    assert!(state.object(referred).is_err());
    let second_end = advance(&mut state, 2, Step::End);
    advance(&mut state, 2, Step::Cleanup);
    advance(&mut state, 3, Step::End);
    let fires: Vec<_> = events::journal(&state)
        .iter()
        .filter_map(|event| match &event.kind {
            EventKind::DelayedTriggerFired { trigger, boundary, referred: saved, .. } => {
                assert_eq!(event.cause, Some(created));
                assert_eq!(saved, &[referred]);
                Some((*trigger, *boundary))
            }
            _ => None,
        })
        .collect();
    assert_eq!(fires, [(repeated, Some(first_end)), (one_shot, Some(first_end)), (repeated, Some(second_end))]);
    state.events.validate().unwrap();
    state.events.validate_catalog(&catalog).unwrap();
    events::validate_turn_occurrences(&state).unwrap();
    assert_eq!(serde_json::from_slice::<State>(&serde_json::to_vec(&state).unwrap()).unwrap(), state);
}

fn begin_triggered_resolution(
    state: &State,
    source: ObjectRef,
    card: &str,
    ability: &str,
    targets: Vec<Target>,
) -> StackEntry {
    StackEntry {
        id: StackId(1),
        note: None,
        public_announcement: None,
        paid_cost: None,
        previous_effect_result: None,
        action_announcement: None,
        counter_target_snapshot: None,
        is_copy: false,
        ward_payment: None,
        trigger_context: Default::default(),
        trigger_source_damage: None,
        triggered_modes: Vec::new(),
        triggered_target_groups: Vec::new(),
        triggered_damage_shares: Vec::new(),
        trigger_declaration: None,
        trigger_occurrence: None,
        object: StackObject {
            controller: state.object(source).map_or(CASTER, |card| card.controller),
            kind: StackKind::TriggeredAbility,
            source: Some(source),
            program: ProgramRef {
                card: card.into(),
                ability: Some(ability.into()),
            },
            targets,
        },
        instruction: 0,
        targets_checked: true,
        reflexive_body: Vec::new(),
        reflexive_paid_x: None,
    }
}

#[test]
fn predefined_tokens_cover_treasure_gold_food_clue_map_blood_junk_and_powerstone() {
    use crate::game::artifacts::library::LibraryInstruction;
    use crate::game::artifacts::token::{
        PREDEFINED_TOKENS, PredefinedTokenKind, predefined_token_by_profile,
    };
    use crate::game::artifacts::{
        ActivationAccess, ControllerRelation, ManaColorDomain, fixture_catalog_v6_with_tokens,
    };

    let parent_ability = format!("{SPELL}{ABILITY_SUFFIX}");
    let any_color = || {
        ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(vec![
            ManaColor::White,
            ManaColor::Blue,
            ManaColor::Black,
            ManaColor::Red,
            ManaColor::Green,
        ])))
    };
    let build_token = |index: usize,
                       profile: &str,
                       name: &str,
                       targets: Vec<TargetRequirement>,
                       instructions: Vec<Operation>,
                       result: ActivationResult| {
        let spec = predefined_token_by_profile(profile).unwrap();
        let token_id = format!("token:{parent_ability}:{index}");
        TokenDefinition {
            instruction_path: None,
            id: token_id.clone(),
            parent_card: SPELL.into(),
            parent_ability: parent_ability.clone(),
            definition_sha256: String::new(),
            name: name.into(),
            card_types: spec.card_types.to_vec(),
            subtypes: vec![spec.subtype.into()],
            colors: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            abilities: vec![AbilityDefinition {
                id: format!("{token_id}:{}", spec.ability_suffix),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: spec.timing,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: spec.generic,
                                colored: [0; 6],
                            },
                            tap_source: spec.tap_source,
                            untap_source: false,
                            sacrifice_source: true,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result,
                        spend_restriction: None,
                        requirements: Default::default(),
                    },
                },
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
                legendary: false,
        }
    };

    // Admitted predefined token profiles validate for v5+ and reject v4.
    let treasure = build_token(
        0,
        "tap_sac_any_color_mana_v1",
        "Treasure",
        Vec::new(),
        Vec::new(),
        any_color(),
    );
    let gold = build_token(
        3,
        "sac_any_color_mana_v1",
        "Gold",
        Vec::new(),
        Vec::new(),
        any_color(),
    );
    let food = build_token(
        1,
        "two_tap_sac_gain_three_life_v1",
        "Food",
        Vec::new(),
        vec![Operation::GainLife { amount: 3 }],
        ActivationResult::Stack,
    );
    let clue = build_token(
        2,
        "two_sac_draw_card_v1",
        "Clue",
        Vec::new(),
        vec![Operation::Draw { amount: 1 }],
        ActivationResult::Stack,
    );
    let map = build_token(
        4,
        "one_tap_sac_explore_controlled_creature_v1",
        "Map",
        vec![TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_any: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
        }],
        vec![Operation::Library {
            instruction: LibraryInstruction::Explore { target: Some(0) },
        }],
        ActivationResult::Stack,
    );

    for token in [&treasure, &gold, &food, &clue, &map] {
        assert!(!token.validate_for_pack(4), "{} must fail v4", token.name);
        assert!(token.validate_for_pack(5), "{} must pass v5", token.name);
        assert!(token.validate_for_pack(6), "{} must pass v6", token.name);
        let mut wrong_type = token.clone();
        wrong_type.card_types = vec![CardType::Enchantment];
        assert!(!wrong_type.validate_for_pack(6));
    }

    // Blood and Junk are now real v6 StackAbility predefined tokens; Banana and Lotus stay Blocked.
    for profile in [
        "one_tap_sac_discard_draw_card_v1",
        "tap_sac_exile_top_play_this_turn_v1",
    ] {
        let spec = predefined_token_by_profile(profile).unwrap();
        assert_eq!(spec.min_version, 6);
        assert!(matches!(spec.kind, PredefinedTokenKind::StackAbility));
    }
    for profile in [
        "tap_sac_red_or_green_gain_two_life_v1",
        "tap_sac_three_of_one_color_v1",
    ] {
        let spec = predefined_token_by_profile(profile).unwrap();
        assert_eq!(spec.min_version, 6);
        assert!(matches!(spec.kind, PredefinedTokenKind::Blocked { reason } if !reason.is_empty()));
    }
    assert!(PREDEFINED_TOKENS.len() >= 8);

    // Materialize Treasure, Food, and Clue in a v6 catalog and resolve CreateToken.
    let spell = fixture_definition(
        SPELL,
        CardType::Sorcery,
        Vec::new(),
        vec![
            Operation::CreateToken {
                token: treasure.id.clone(),
                count: 1,
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
            },
            Operation::CreateToken {
                token: food.id.clone(),
                count: 1,
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
            },
            Operation::CreateToken {
                token: clue.id.clone(),
                count: 1,
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
            },
        ],
    );
    let catalog = fixture_catalog_v6_with_tokens(vec![spell], vec![treasure, food, clue]).unwrap();
    let mut state = fixture_state(
        &catalog,
        vec![fixture_card(SPELL, CASTER, CASTER, Zone::Hand)],
    );
    let mut entry = begin_fixture_resolution(&mut state, Vec::new());
    for step in 0..3 {
        entry.instruction = step;
        assert!(matches!(
            effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
    }
    let created: Vec<&str> = state
        .objects_in(CASTER, Zone::Battlefield)
        .iter()
        .map(|&id| {
            catalog
                .card(&state.card(id).unwrap().definition)
                .unwrap()
                .subtypes[0]
                .as_str()
        })
        .collect();
    assert_eq!(created, vec!["treasure", "food", "clue"]);
}

#[test]
fn allocated_damage_split_and_multikicker_doses_validate_strictly() {
    use crate::game::artifacts::action_targets::{
        DamageShare, DeclaredTargetGroup, TargetCount, TargetGroup, TargetGroupId,
    };
    use crate::game::artifacts::allocated_damage::AllocatedDamage;
    use crate::game::artifacts::cost::{CostDeclaration, CostSlotId, DeclaredAddon};
    use crate::game::artifacts::fixture_catalog_v6;
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};

    let group_id = TargetGroupId(0);
    let split = AllocatedDamage::Split {
        group: group_id,
        total: 3,
    };
    let declaration = CostDeclaration {
        target_groups: vec![DeclaredTargetGroup {
            group: group_id,
            count: 2,
            controllers: Vec::new(),
        }],
        damage_shares: vec![
            DamageShare {
                group: group_id,
                occurrence: 0,
                amount: 2,
            },
            DamageShare {
                group: group_id,
                occurrence: 1,
                amount: 1,
            },
        ],
        ..CostDeclaration::default()
    };
    assert_eq!(split.doses(&declaration, 2, |_| Ok(0)).unwrap(), vec![2, 1]);
    assert!(split.doses(&declaration, 1, |_| Ok(0)).is_err());

    let kicker = AllocatedDamage::MultiKickerEach {
        group: group_id,
        kicker_slot: CostSlotId(0),
        amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
    };
    let kicker_decl = CostDeclaration {
        target_groups: vec![DeclaredTargetGroup {
            group: group_id,
            count: 3,
            controllers: Vec::new(),
        }],
        addons: vec![DeclaredAddon {
            slot: CostSlotId(0),
            repetitions: 2,
        }],
        ..CostDeclaration::default()
    };
    assert_eq!(
        kicker.doses(&kicker_decl, 3, |_| Ok(4)).unwrap(),
        vec![4, 4, 4]
    );
    let bad_shares = CostDeclaration {
        damage_shares: vec![DamageShare {
            group: group_id,
            occurrence: 0,
            amount: 4,
        }],
        ..kicker_decl
    };
    assert!(kicker.doses(&bad_shares, 3, |_| Ok(4)).is_err());

    // Admission accepts a properly shaped v6 split allocated-damage spell.
    let mut spell = fixture_definition(
        SPELL,
        CardType::Instant,
        Vec::new(),
        vec![Operation::AllocatedDamage { allocation: split }],
    );
    spell.abilities[0].target_groups = vec![TargetGroup {
        division: Some(3),
        ..TargetGroup::new(
            group_id,
            TargetRequirement::AnyTarget,
            TargetCount::Range {
                minimum: 1,
                maximum: 3,
            },
        )
    }];
    assert!(fixture_catalog_v6(vec![spell]).is_ok());
}

#[test]
fn optional_mana_payment_anchors_and_maps_answers_cleanly() {
    use super::optional::{
        OptionalAnswer, answer_from_mana, prepare_optional_mana, validate_optional_mana,
    };
    use crate::game::actions::ResolutionPaymentAnswer;

    let price = ManaCost {
        generic: 2,
        colored: [0; 6],
    };
    let other_price = ManaCost {
        generic: 3,
        colored: [0; 6],
    };
    let mut entry = StackEntry {
        id: StackId(7),
        note: None,
        public_announcement: None,
        paid_cost: None,
        previous_effect_result: None,
        action_announcement: None,
        counter_target_snapshot: None,
        is_copy: false,
        ward_payment: None,
        trigger_context: Default::default(),
        trigger_source_damage: None,
        triggered_modes: Vec::new(),
        triggered_target_groups: Vec::new(),
        triggered_damage_shares: Vec::new(),
        trigger_declaration: None,
        trigger_occurrence: None,
        object: StackObject {
            controller: CASTER,
            kind: StackKind::Spell,
            source: None,
            program: ProgramRef {
                card: SPELL.into(),
                ability: Some(format!("{SPELL}{ABILITY_SUFFIX}")),
            },
            targets: Vec::new(),
        },
        instruction: 0,
        targets_checked: true,
        reflexive_body: Vec::new(),
        reflexive_paid_x: None,
    };
    let target_spell = Some(StackId(5));
    let request = prepare_optional_mana(&entry, OPPONENT, &price, target_spell).unwrap();
    validate_optional_mana(&entry, &request, OPPONENT, &price, target_spell, "mismatch").unwrap();
    assert!(
        validate_optional_mana(&entry, &request, CASTER, &price, target_spell, "payer").is_err()
    );
    assert!(
        validate_optional_mana(
            &entry,
            &request,
            OPPONENT,
            &other_price,
            target_spell,
            "price",
        )
        .is_err()
    );
    assert!(validate_optional_mana(&entry, &request, OPPONENT, &price, None, "target").is_err());
    assert!(prepare_optional_mana(&entry, OPPONENT, &price, Some(entry.id)).is_err());

    entry.targets_checked = false;
    assert!(prepare_optional_mana(&entry, OPPONENT, &price, target_spell).is_err());

    assert_eq!(
        answer_from_mana(&ResolutionPaymentAnswer::Paid([0; 6])),
        OptionalAnswer::Apply
    );
    assert_eq!(
        answer_from_mana(&ResolutionPaymentAnswer::Declined),
        OptionalAnswer::Decline
    );
}

#[test]
fn targeted_counter_removal_preserves_other_objects_and_counter_types() {
    for named in [true, false] {
        let spell = fixture_definition(
            SPELL, CardType::Sorcery, vec![TargetRequirement::Creature],
            vec![Operation::RemoveAllTargetCounters {
                target: 0,
                counter: named.then_some(CounterKind::MinusOneMinusOne),
            }],
        );
        let creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![spell, creature]).unwrap();
        let mut state = fixture_state(&catalog, vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(CREATURE, CASTER, CASTER, Zone::Battlefield),
            fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Battlefield),
        ]);
        let chosen = state.card(state.objects_in(CASTER, Zone::Battlefield)[0]).unwrap().reference();
        let other = state.card(state.objects_in(OPPONENT, Zone::Battlefield)[0]).unwrap().reference();
        state.add_counters(chosen, "-1/-1", 1).unwrap();
        state.add_counters(chosen, "fate", 2).unwrap();
        state.add_counters(other, "-1/-1", 1).unwrap();
        let entry = begin_fixture_resolution(&mut state, vec![Target::Object { object: chosen }]);
        assert!(matches!(effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)));
        assert_eq!(state.counter_count(chosen, "-1/-1").unwrap(), 0);
        assert_eq!(state.counter_count(chosen, "fate").unwrap(), if named { 2 } else { 0 });
        assert_eq!(state.counter_count(other, "-1/-1").unwrap(), 1);
    }
}

#[test]
fn remove_all_counters_untap_source_and_self_declaration_restriction_execute_in_v6() {
    use crate::game::artifacts::{TriggerEvent, fixture_catalog_v6};
    use crate::game::combat::declaration_rules::DeclarationRestriction;

    let battlefield_creature = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    };
    let spell = fixture_definition(
        SPELL,
        CardType::Sorcery,
        Vec::new(),
        vec![
            Operation::RemoveAllCounters {
                predicate: battlefield_creature.clone(),
                counter: Some(CounterKind::Fate),
            },
            Operation::RemoveAllCounters {
                predicate: battlefield_creature,
                counter: None,
            },
        ],
    );
    let mut creature = fixture_definition(CREATURE, CardType::Creature, Vec::new(), Vec::new());
    let untap_ability = format!("{CREATURE}:untap");
    let restrict_ability = format!("{CREATURE}:restrict");
    creature.abilities.extend([
        AbilityDefinition {
            id: untap_ability.clone(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            targets: Vec::new(),
            instructions: vec![Operation::UntapSource],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        },
        AbilityDefinition {
            id: restrict_ability.clone(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            targets: Vec::new(),
            instructions: vec![Operation::GrantSelfDeclarationRestriction {
                restriction: DeclarationRestriction::CantBeBlocked,
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        },
    ]);
    let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
    let mut state = fixture_state(
        &catalog,
        vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(CREATURE, CASTER, CASTER, Zone::Battlefield),
        ],
    );
    let target = state
        .card(state.objects_in(CASTER, Zone::Battlefield)[0])
        .unwrap()
        .reference();
    state.add_counters(target, "fate", 2).unwrap();
    state.add_counters(target, "+1/+1", 3).unwrap();

    let mut spell_entry = begin_fixture_resolution(&mut state, Vec::new());
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &spell_entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    assert_eq!(state.counter_count(target, "fate").unwrap(), 0);
    assert_eq!(state.counter_count(target, "+1/+1").unwrap(), 3);

    spell_entry.instruction += 1;
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &spell_entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    assert!(state.object(target).unwrap().counters.is_empty());

    // UntapSource untaps tapped source and skips when already untapped.
    state.set_tapped(target, true).unwrap();
    let untap_entry = begin_triggered_resolution(&state, target, CREATURE, &untap_ability, vec![]);
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &untap_entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    assert!(!state.object(target).unwrap().tapped);
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &untap_entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Skipped)
    ));

    // GrantSelfDeclarationRestriction applies CantBeBlocked until end of turn.
    let restrict_entry =
        begin_triggered_resolution(&state, target, CREATURE, &restrict_ability, vec![]);
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &restrict_entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    let facts = layers::current_characteristics(&state, &catalog, target)
        .unwrap()
        .unwrap();
    assert!(
        facts
            .declaration_rules
            .contains(&DeclarationRestriction::CantBeBlocked)
    );
}

#[test]
fn explore_on_empty_library_places_plus_one_counter_without_prompting() {
    use crate::game::artifacts::{TriggerEvent, fixture_catalog_v6};

    let mut creature = fixture_definition(CREATURE, CardType::Creature, Vec::new(), Vec::new());
    let explore_ability = format!("{CREATURE}:explore");
    creature.abilities.push(AbilityDefinition {
        id: explore_ability.clone(),
        kind: AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        targets: Vec::new(),
        instructions: vec![Operation::Explore],
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    });
    let catalog = fixture_catalog_v6(vec![creature]).unwrap();
    let mut state = fixture_state(
        &catalog,
        vec![fixture_card(CREATURE, CASTER, CASTER, Zone::Battlefield)],
    );
    assert!(state.objects_in(CASTER, Zone::Library).is_empty());
    let source = state
        .card(state.objects_in(CASTER, Zone::Battlefield)[0])
        .unwrap()
        .reference();
    let entry = begin_triggered_resolution(&state, source, CREATURE, &explore_ability, Vec::new());
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    assert_eq!(state.counter_count(source, "+1/+1").unwrap(), 1);
    assert_eq!(events::journal(&state).iter().filter(|event| matches!(
        event.kind,
        events::EventKind::LibraryAction {
            actor: CASTER, owner: CASTER,
            action: events::LibraryActionKind::Explore {
                subject, creature: true, departed: false,
                revealed_land: false, graveyard: false, counter_placed: true,
            }
        } if subject == source
    )).count(), 1);
}

#[test]
fn discard_actor_tracks_hand_to_graveyard_and_rejects_other_zone_moves() {
    let spell = fixture_definition(
        SPELL,
        CardType::Instant,
        Vec::new(),
        vec![Operation::GainLife { amount: 1 }],
    );
    let creature = fixture_definition(CREATURE, CardType::Creature, Vec::new(), Vec::new());
    let catalog = load_catalog(spell, creature).unwrap();
    let state = fixture_state(
        &catalog,
        vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(CREATURE, CASTER, CASTER, Zone::Battlefield),
        ],
    );
    let in_hand = state
        .card(state.objects_in(CASTER, Zone::Hand)[0])
        .unwrap()
        .reference();
    let on_board = state
        .card(state.objects_in(CASTER, Zone::Battlefield)[0])
        .unwrap()
        .reference();

    let plain = events::ZoneProposal::for_object(&state, in_hand, Zone::Graveyard, None).unwrap();
    assert_eq!(plain.discard_actor, None);
    assert!(!plain.is_opponent_discard());
    assert!(serde_json::to_value(plain).unwrap().get("discard_actor").is_none());

    let forced = plain.with_discard_actor(OPPONENT).unwrap();
    assert_eq!(forced.discard_actor, Some(OPPONENT));
    assert!(forced.is_opponent_discard());
    let round: events::ZoneProposal =
        serde_json::from_value(serde_json::to_value(forced).unwrap()).unwrap();
    assert_eq!(round, forced);

    let self_discard = plain.with_discard_actor(CASTER).unwrap();
    assert!(!self_discard.is_opponent_discard());

    let wrong_dest = events::ZoneProposal::for_object(&state, in_hand, Zone::Exile, None).unwrap();
    assert!(wrong_dest.with_discard_actor(OPPONENT).is_err());
    let wrong_origin =
        events::ZoneProposal::for_object(&state, on_board, Zone::Graveyard, None).unwrap();
    assert!(wrong_origin.with_discard_actor(OPPONENT).is_err());
}

#[test]
fn investigate_sequential_creates_clues_and_publishes_distinct_events() {
    use crate::game::artifacts::instruction::InvestigateCount;
    use crate::game::artifacts::quantity::AmountExpr;
    use crate::game::artifacts::token::predefined_token_by_profile;
    use crate::game::artifacts::{ActivationAccess, fixture_catalog_v6_with_tokens};
    use crate::game::events::EventKind;

    let parent_ability = format!("{SPELL}{ABILITY_SUFFIX}");
    let spec = predefined_token_by_profile("two_sac_draw_card_v1").expect("clue spec");
    let make_clue = |index: usize| {
        let token_id = format!("token:{parent_ability}:{index}");
        TokenDefinition {
            instruction_path: None,
            id: token_id.clone(),
            parent_card: SPELL.into(),
            parent_ability: parent_ability.clone(),
            definition_sha256: String::new(),
            name: "Clue".into(),
            card_types: spec.card_types.to_vec(),
            subtypes: vec![spec.subtype.into()],
            colors: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            abilities: vec![AbilityDefinition {
                id: format!("{token_id}:{}", spec.ability_suffix),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: spec.timing,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: spec.generic,
                                colored: [0; 6],
                            },
                            tap_source: spec.tap_source,
                            untap_source: false,
                            sacrifice_source: true,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: Default::default(),
                    },
                },
                targets: Vec::new(),
                instructions: vec![Operation::Draw { amount: 1 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            legendary: false,
        }
    };
    let clue_0 = make_clue(0);
    let clue_1 = make_clue(1);
    let spell = fixture_definition(
        SPELL,
        CardType::Sorcery,
        Vec::new(),
        vec![
            Operation::InvestigateSequential {
                clue_token: clue_0.id.clone(),
                count: InvestigateCount::Amount {
                    expr: AmountExpr::Fixed(3),
                },
            },
            Operation::InvestigateSequential {
                clue_token: clue_1.id.clone(),
                count: InvestigateCount::OpponentsWithLargerHands,
            },
        ],
    );
    let catalog = fixture_catalog_v6_with_tokens(vec![spell], vec![clue_0, clue_1]).unwrap();
    let mut state = fixture_state(
        &catalog,
        vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(SPELL, OPPONENT, OPPONENT, Zone::Hand),
            fixture_card(SPELL, OPPONENT, OPPONENT, Zone::Hand),
        ],
    );
    let mut entry = begin_fixture_resolution(&mut state, Vec::new());

    // Fixed count = 3: 3 Clue tokens and 3 distinct TokensCreated events.
    entry.instruction = 0;
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    assert_eq!(state.objects_in(CASTER, Zone::Battlefield).len(), 3);
    let created_events: Vec<_> = events::journal(&state)
        .iter()
        .filter(|ev| matches!(ev.kind, EventKind::TokensCreated { .. }))
        .collect();
    assert_eq!(created_events.len(), 3);
    for ev in &created_events {
        match &ev.kind {
            EventKind::TokensCreated { objects, .. } => assert_eq!(objects.len(), 1),
            _ => unreachable!(),
        }
    }

    // OpponentsWithLargerHands: OPPONENT has 2 cards in hand, CASTER has 0 -> 1 more Clue & event.
    entry.instruction = 1;
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    assert_eq!(state.objects_in(CASTER, Zone::Battlefield).len(), 4);
    let created_events_after = events::journal(&state)
        .iter()
        .filter(|ev| matches!(ev.kind, EventKind::TokensCreated { .. }))
        .count();
    assert_eq!(created_events_after, 4);
}

#[cfg(test)]
mod search_continuations {
    use super::*;
    use crate::game::artifacts::fixture_catalog_v6;
    use crate::game::artifacts::library::LibraryInstruction;
    use crate::game::artifacts::private_selection::{
        LibraryCardFilter, LibrarySearchDestination, LibrarySelection,
    };
    use crate::game::artifacts::quantity::AmountExpr;
    use crate::game::effects::stateful_tests::{cast, command, pass_round, rejected};

    fn pending(search: LibrarySelection, owner: SeatId, count: usize) -> (Arc<Catalog>, Game) {
        let target = (owner != CASTER).then_some(Target::Player { seat: owner });
        let mut tutor = fixture_definition(
            SPELL, CardType::Instant, target.map(|_| TargetRequirement::Player).into_iter().collect(),
            vec![Operation::Library { instruction: LibraryInstruction::Selection { selection: search } }],
        );
        tutor.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        let creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
        let catalog = Arc::new(fixture_catalog_v6(vec![tutor, creature]).unwrap());
        let mut cards = vec![fixture_card(SPELL, CASTER, CASTER, Zone::Hand)];
        cards.extend((0..count).map(|_| fixture_card(CREATURE, owner, owner, Zone::Library)));
        let mut game = Game::from_checked_fixture(catalog.clone(), fixture(cards)).unwrap();
        let source = game.state.card(game.state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        cast(&mut game, CASTER, source, target);
        pass_round(&mut game);
        assert_eq!(game.decision_owner(), Some(owner));
        let other = if owner == CASTER { OPPONENT } else { CASTER };
        assert!(game.observe(Viewer::Seat(other)).unwrap().decision.is_none());
        (catalog, game)
    }

    fn choose(game: &Game, actor: SeatId, cards: &[ObjectRef]) -> Command {
        command(game, actor, |action| *action == Action::Choose, Selection {
            choices: vec![ChoiceInput {
                slot: "selection_cards".into(),
                values: cards.iter().map(|&object| ChoiceValue::Target {
                    target: Target::Object { object },
                }).collect(),
            }],
        })
    }

    fn filter() -> LibraryCardFilter {
        LibraryCardFilter { types_all: vec![CardType::Creature], ..Default::default() }
    }

    #[test]
    fn ordered_search_restores_shuffles_once_and_hides_submitted_order() {
        for n in [0, 1, 3] {
            let (catalog, game) = pending(LibrarySelection::SearchLibrary {
                filter: filter(), max_count: u16::MAX, max_count_expr: None,
                destination: LibrarySearchDestination::LibraryTop,
                reveal: true, ordered: true, exile_free_cast_this_turn: false,
            }, CASTER, n);
            let mut order = game.state.library_objects(CASTER).unwrap();
            order.sort_unstable();
            order.truncate(2);
            let public = order.clone();
            order.reverse();
            let answer = choose(&game, CASTER, &order);
            let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            restored.submit(&answer).unwrap();
            let after = Game::restore(catalog.clone(), restored.snapshot()).unwrap();
            assert_eq!(after.state.scry_candidates(CASTER, order.len()).unwrap(), order);
            assert!(order.iter().all(|&card| after.state.library_known_to(CASTER, card)
                && !after.state.library_known_to(OPPONENT, card)));
            let mut reveals = vec![];
            let mut shuffles = 0;
            for event in events::events_after(&after.state, events::EventId(0)) {
                match &event.kind {
                    EventKind::SelectedLibraryRevealed { owner, contents } if *owner == CASTER => {
                        assert_eq!(shuffles, 0);
                        reveals.extend(contents.iter().map(|face| face.object));
                    }
                    EventKind::LibraryShuffled { owner } if *owner == CASTER => shuffles += 1,
                    _ => {}
                }
            }
            assert_eq!(reveals, public);
            assert_eq!(shuffles, 1);
        }
    }

    #[test]
    fn dynamic_search_restore_rejects_modified_bound_and_excess_choice() {
        let (catalog, mut game) = pending(LibrarySelection::SearchLibrary {
            filter: filter(), max_count: u16::MAX, max_count_expr: Some(AmountExpr::Fixed(1)),
            destination: LibrarySearchDestination::Hand,
            reveal: true, ordered: false, exile_free_cast_this_turn: false,
        }, CASTER, 2);
        let cards = game.state.library_objects(CASTER).unwrap();
        let too_many = choose(&game, CASTER, &cards);
        assert_eq!(rejected(&mut game, &too_many).code, ErrorCode::InvalidSelection);
        let held = game.snapshot();
        let mut restored = Game::restore(catalog.clone(), held.clone()).unwrap();
        let answer = choose(&restored, CASTER, &cards[..1]);
        restored.submit(&answer).unwrap();
        assert_eq!(restored.state.objects_in(CASTER, Zone::Hand).len(), 1);
        let raw = serde_json::to_string(&held).unwrap();
        let changed = raw.replace(r#""resolved_max_count":1"#, r#""resolved_max_count":2"#);
        assert_ne!(raw, changed);
        assert!(Game::restore(catalog, serde_json::from_str(&changed).unwrap()).is_err());
    }

    #[test]
    fn targeted_search_restores_the_target_as_chooser_and_entry_controller() {
        for select in [false, true] {
            let (catalog, game) = pending(LibrarySelection::SearchTargetedLibrary {
                filter: filter(), min_count: 0, max_count: 1,
                destination: LibrarySearchDestination::BattlefieldTapped,
                reveal: false, library_player_slot: Some(0), name_target_slot: None,
                actor_is_library_player: true,
            }, OPPONENT, 1);
            let cards = game.state.library_objects(OPPONENT).unwrap();
            let answer = choose(&game, OPPONENT, if select { &cards } else { &[] });
            let mut restored = Game::restore(catalog, game.snapshot()).unwrap();
            restored.submit(&answer).unwrap();
            let card = restored.state.card(cards[0].id).unwrap();
            if select {
                assert_eq!(card.zone, Zone::Battlefield);
                assert!(card.tapped);
                assert_eq!(card.controller, OPPONENT);
            } else {
                assert_eq!(card.zone, Zone::Library);
            }
            let shuffled: Vec<_> = events::events_after(&restored.state, events::EventId(0))
                .iter().filter_map(|event| match &event.kind {
                    EventKind::LibraryShuffled { owner } => Some(*owner),
                    _ => None,
                }).collect();
            assert_eq!(shuffled, [OPPONENT]);
        }
    }
}
