#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::{
    A, AbilityKind, Action, Arc, B, BOLT, CardType, ChoiceValue, ELVES, EventKind, Game, ISAMARU,
    MOUNTAIN, ManaColor, ObjectPredicate, Operation, SIGNET, STONE, Target, TargetRequirement,
    Zone, card, choice, command, current_characteristics, decision, fixed_cost, fixture_card, pass,
    ErrorCode, reject_unchanged, snapshot, stable_object, target, v6_card, v6_game,
};
use super::activated_effects::activation_regression_fixture;

#[test]
fn chosen_type_entry_uses_the_committed_designation_after_source_leaves() {
    use crate::game::artifacts::{EntryRule, TriggerEvent, fixture_ability};
    use crate::game::events::{
        Cardinality, ChosenTypeEntryRecipient, SourceRoster, Subscription, Timing,
    };
    let observer_id = "40000000-0000-0000-0000-000000000167";
    let mut observer = card(observer_id, "Entry Witness Fixture", CardType::Creature, ManaColor::Green);
    observer.mana_cost = Some(fixed_cost(0));
    observer.subtypes = vec!["elf".into()];
    observer.abilities.push(fixture_ability(
        format!("{observer_id}:choose"), AbilityKind::Entry {
            rule: EntryRule::ChooseCreatureType { options: vec![], counter_per_controlled: None },
        }, vec![], vec![],
    ));
    observer.abilities.push(fixture_ability(
        format!("{observer_id}:observe"), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::ChosenTypeEntry { recipient: ChosenTypeEntryRecipient::AnotherCreature },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }),
        }, vec![], vec![Operation::GainLife { amount: 1 }],
    ));
    let mut elf = card(ELVES, "Matching Fixture", CardType::Creature, ManaColor::Green);
    elf.mana_cost = Some(fixed_cost(0));
    elf.subtypes = vec!["elf".into()];
    let mut goblin = card(ISAMARU, "Nonmatching Fixture", CardType::Creature, ManaColor::Red);
    goblin.mana_cost = Some(fixed_cost(0));
    goblin.subtypes = vec!["goblin".into()];
    let mut bounce = card(BOLT, "Response Fixture", CardType::Instant, ManaColor::Blue);
    bounce.mana_cost = Some(fixed_cost(0));
    bounce.abilities[0].targets = vec![TargetRequirement::Creature];
    bounce.abilities[0].instructions = vec![Operation::ReturnToHand { target: 0 }];
    let mut game = v6_game(vec![observer, elf, goblin, bounce],
        [observer_id, ELVES, ISAMARU, BOLT].into_iter()
            .map(|id| fixture_card(id, A, Zone::Hand)).collect());

    let cast_free = |game: &mut Game, id: &str| {
        let source = stable_object(game, id);
        let order = command(game, A, |action| matches!(action,
            Action::Cast { source: selected, .. } if *selected == source), vec![]);
        game.submit(&order).unwrap();
        pass(game, A);
        pass(game, B);
    };
    cast_free(&mut game, observer_id);
    let current = decision(&game, A);
    let offer = current.offers.iter().find(|offer|
        offer.choices.iter().any(|slot| slot.id == "entry_creature_type")).unwrap();
    let select = |action: &Action| *action == offer.action;
    let before = snapshot(&game);
    let invalid = command(&game, A, select, vec![choice("entry_creature_type",
        vec![ChoiceValue::Option { id: "not-a-creature-type".into() }])]);
    assert!(game.submit(&invalid).is_err());
    assert_eq!(snapshot(&game), before);
    let chosen = command(&game, A, select, vec![choice("entry_creature_type",
        vec![ChoiceValue::Option { id: "elf".into() }])]);
    game.submit(&chosen).unwrap();
    assert!(crate::game::scheduler::stack(&game.state).is_empty());
    let source = stable_object(&game, observer_id);
    assert_eq!(game.state.chosen_creature_type(source), Some("elf"));
    cast_free(&mut game, ISAMARU);
    assert!(crate::game::scheduler::stack(&game.state).is_empty());
    cast_free(&mut game, ELVES);
    assert_eq!(crate::game::scheduler::stack(&game.state).len(), 1);

    let response = stable_object(&game, BOLT);
    let leave = command(&game, A, |action| matches!(action,
        Action::Cast { source, .. } if *source == response),
        vec![target(Target::Object { object: source })]);
    game.submit(&leave).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    assert!(game.state.object(source).is_err());
    game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    assert_eq!(game.state.player(A).unwrap().life, 41);
}

#[test]
fn chosen_subtype_entry_counters_follow_each_arrival_and_restored_source() {
    use crate::game::artifacts::{EntryRule, fixture_ability};
    use crate::game::artifacts::entry::ExternalEntryCounterAmount;
    let source = "40000000-0000-0000-0000-000000000193";
    let mut designator = card(source, "Type chooser", CardType::Creature, ManaColor::Green);
    designator.mana_cost = Some(fixed_cost(0));
    designator.abilities.extend([
        fixture_ability(format!("{source}:choose"), AbilityKind::Entry {
            rule: EntryRule::ChooseCreatureType { options: vec![], counter_per_controlled: None },
        }, vec![], vec![]),
        fixture_ability(format!("{source}:type"), AbilityKind::AddChosenCreatureTypeToSource, vec![], vec![]),
        fixture_ability(format!("{source}:counter"), AbilityKind::Entry {
            rule: EntryRule::ExternalEntryCounters {
                amount_source: ExternalEntryCounterAmount::SourceChosenCreatureType,
                required_subtype: None, excluded_subtype: None, add_mutant: false, nontoken_only: false,
            },
        }, vec![], vec![]),
    ]);
    let mut elf = card(ELVES, "Elf witness", CardType::Creature, ManaColor::Green);
    elf.mana_cost = Some(fixed_cost(0));
    elf.subtypes = vec!["elf".into()];
    let mut goblin = card(ISAMARU, "Goblin witness", CardType::Creature, ManaColor::Red);
    goblin.mana_cost = Some(fixed_cost(0));
    goblin.subtypes = vec!["goblin".into()];
    let mut game = v6_game(
        vec![designator, elf, goblin],
        vec![fixture_card(source, A, Zone::Hand), fixture_card(ELVES, A, Zone::Hand),
             fixture_card(ISAMARU, A, Zone::Hand)],
    );
    let cast = |game: &mut Game, id| {
        let object = stable_object(game, id);
        let play = command(game, A, |action| matches!(action,
            Action::Cast { source, .. } if *source == object), vec![]);
        game.submit(&play).unwrap();
        pass(game, A);
        pass(game, B);
    };
    cast(&mut game, source);
    let select = |action: &Action| *action == Action::Choose;
    let invalid = command(&game, A, select, vec![choice("entry_creature_type",
        vec![ChoiceValue::Text { text: "elf".into() }])]);
    reject_unchanged(&mut game, &invalid, ErrorCode::InvalidSelection);
    let chosen = command(&game, A, select, vec![choice("entry_creature_type",
        vec![ChoiceValue::Option { id: "elf".into() }])]);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(game.submit(&chosen).unwrap().events, restored.submit(&chosen).unwrap().events);
    assert_eq!(snapshot(&game), snapshot(&restored));
    let original = stable_object(&game, source);
    assert!(crate::game::events::journal(&game.state).iter().any(|event| matches!(
        &event.kind, crate::game::events::EventKind::ZoneChanged {
            to: Some(object), details: Some(details), ..
        } if *object == original && details.chosen_entry_type.as_deref() == Some("elf")
    )));
    for instance in [&mut game, &mut restored] {
        cast(instance, ISAMARU);
        cast(instance, ELVES);
        let amount = |id| instance.state.object(stable_object(instance, id)).unwrap()
            .counters.get("+1/+1").copied().unwrap_or(0);
        assert_eq!((amount(source), amount(ISAMARU), amount(ELVES)), (0, 0, 1));
    }
    assert_eq!(snapshot(&game), snapshot(&restored));
}

#[test]
fn chosen_type_attack_counts_only_matching_declared_attackers() {
    use crate::game::artifacts::{EntryRule, TriggerEvent, fixture_ability};
    use crate::game::combat::declaration_slot_id;
    use crate::game::events::{
        AttackSubject, Cardinality, ChosenTypeEntryRecipient, SourceRoster, Subscription, Timing,
    };
    let observer_id = "40000000-0000-0000-0000-000000000169";
    let mut observer = card(observer_id, "Attack Witness Fixture", CardType::Enchantment, ManaColor::Green);
    observer.mana_cost = Some(fixed_cost(0));
    observer.abilities.push(fixture_ability(
        format!("{observer_id}:choose"), AbilityKind::Entry {
            rule: EntryRule::ChooseCreatureType { options: vec![], counter_per_controlled: None },
        }, vec![], vec![],
    ));
    let subscribe = |timing| Subscription {
        source: SourceRoster::Battlefield, timing, cardinality: Cardinality::EachMember,
        limit: None, intervening: None,
    };
    observer.abilities.push(fixture_ability(
        format!("{observer_id}:observe"), AbilityKind::Triggered {
            event: TriggerEvent::Subscriptions(vec![
                subscribe(Timing::ChosenTypeEntry { recipient: ChosenTypeEntryRecipient::Creature }),
                subscribe(Timing::Attack { subject: AttackSubject::ControlledChosenType }),
            ]),
        }, vec![], vec![Operation::GainLife { amount: 1 }],
    ));
    let mut elf = card(ELVES, "Matching Fixture", CardType::Creature, ManaColor::Green);
    elf.subtypes = vec!["elf".into()];
    let mut goblin = card(ISAMARU, "Nonmatching Fixture", CardType::Creature, ManaColor::Red);
    goblin.subtypes = vec!["goblin".into()];
    let mut game = v6_game(vec![observer, elf, goblin], vec![
        fixture_card(observer_id, A, Zone::Hand),
        fixture_card(ELVES, A, Zone::Battlefield), fixture_card(ISAMARU, A, Zone::Battlefield),
    ]);
    let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let offer = decision(&game, A).offers.into_iter().find(|offer|
        offer.choices.iter().any(|slot| slot.id == "entry_creature_type")).unwrap();
    let chosen = command(&game, A, |action| *action == offer.action, vec![
        choice("entry_creature_type", vec![ChoiceValue::Option { id: "elf".into() }]),
    ]);
    game.submit(&chosen).unwrap();
    for _ in 0..24 {
        let actor = game.decision_owner().unwrap();
        if decision(&game, actor).offers.iter().any(|offer| offer.action == Action::DeclareAttackers) {
            break;
        }
        pass(&mut game, actor);
    }
    let attackers = [ELVES, ISAMARU].into_iter().map(|id| {
        choice(&declaration_slot_id(stable_object(&game, id)),
            vec![ChoiceValue::Target { target: Target::Player { seat: B } }])
    }).collect();
    let order = command(&game, A, |action| *action == Action::DeclareAttackers, attackers);
    game.submit(&order).unwrap();
    assert_eq!(crate::game::scheduler::stack(&game.state).len(), 1);
    game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    assert_eq!(game.state.player(A).unwrap().life, 41);
}

#[test]
fn owned_subtype_death_reads_the_departing_attacker_after_restore() {
    use crate::game::artifacts::{TriggerEvent, fixture_ability};
    use crate::game::combat::declaration_slot_id;
    use crate::game::events::{Cardinality, SourceRoster, Subscription, Timing};
    let observer_id = "40000000-0000-0000-0000-000000000168";
    for (attacks, subtype, triggers) in [
        (true, "elf", true), (false, "elf", false), (true, "goblin", false),
    ] {
        let mut observer = card(observer_id, "Death Witness Fixture", CardType::Creature, ManaColor::Green);
        observer.abilities.push(fixture_ability(
            format!("{observer_id}:observe"), AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::OwnedAttackingSubtypeDeath { subtypes: vec!["elf".into(), "kithkin".into()] },
                    cardinality: Cardinality::EachMember, limit: None, intervening: None,
                }),
            }, vec![], vec![Operation::GainLife { amount: 1 }],
        ));
        let mut creature = card(ELVES, "Departing Fixture", CardType::Creature, ManaColor::Green);
        creature.subtypes = vec![subtype.into()];
        let mut destroy = card(BOLT, "Removal Fixture", CardType::Instant, ManaColor::Black);
        destroy.mana_cost = Some(fixed_cost(0));
        destroy.abilities[0].targets = vec![TargetRequirement::Creature];
        destroy.abilities[0].instructions = vec![Operation::Destroy { target: 0 }];
        let mut game = v6_game(vec![observer, creature, destroy], vec![
            fixture_card(observer_id, A, Zone::Battlefield), fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(BOLT, A, Zone::Hand),
        ]);
        let subject = stable_object(&game, ELVES);
        if attacks {
            for _ in 0..24 {
                let actor = game.decision_owner().unwrap();
                if decision(&game, actor).offers.iter()
                    .any(|offer| offer.action == Action::DeclareAttackers)
                {
                    break;
                }
                pass(&mut game, actor);
            }
            let declaration = command(&game, A, |action| *action == Action::DeclareAttackers,
                vec![choice(&declaration_slot_id(subject),
                    vec![ChoiceValue::Target { target: Target::Player { seat: B } }])]);
            game.submit(&declaration).unwrap();
        }
        let removal = command(&game, A, |action| matches!(action, Action::Cast { .. }),
            vec![target(Target::Object { object: subject })]);
        game.submit(&removal).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        assert_eq!(crate::game::scheduler::stack(&game.state).len(), usize::from(triggers));
        game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        if triggers {
            pass(&mut game, A);
            pass(&mut game, B);
            assert_eq!(game.state.player(A).unwrap().life, 41);
        } else {
            assert_eq!(game.state.player(A).unwrap().life, 40);
        }
    }
}

#[test]
fn transforming_subtype_spell_uses_the_active_face_and_replays_the_cohort() {
    use crate::game::artifacts::{
        CardFaceDefinition, CardLayout, DamagePreventionScope,
        instruction::{DamagePreventionKind, DamagePreventionMode, DamagePreventionSubject},
    };
    use crate::game::state::FaceState;

    let double_faced = |id, subtype: &str| {
        let mut card = v6_card(id, "Front // Back", CardType::Creature, ManaColor::Green,
            Some(fixed_cost(0)));
        card.subtypes = vec![subtype.into()];
        card.layout = CardLayout::Transform;
        card.secondary_face = Some(CardFaceDefinition {
            face_id: "Back".into(), name: "Back".into(), card_types: vec![CardType::Creature],
            legendary: false, basic: false, snow: false, world: false, subtypes: vec!["Wolf".into()],
            power: Some(3), toughness: Some(3), loyalty: None, defense: None,
            keywords: vec![], colors: vec![ManaColor::Green], mana_cost: None,
            aura_enchant: None, saga_final_chapter: None, abilities: vec![],
        });
        card
    };
    let mut plain = v6_card(ELVES, "Single-face Human", CardType::Creature, ManaColor::Green,
        Some(fixed_cost(0)));
    plain.subtypes = vec!["Human".into()];
    let mut spell = v6_card(BOLT, "Subtype transform spell", CardType::Instant, ManaColor::Green,
        Some(fixed_cost(0)));
    spell.abilities[0].instructions = vec![
        Operation::TransformSubtypeSet { subtype: "human".into() },
        Operation::CreateDamagePreventionShield {
            subject: DamagePreventionSubject::Any, mode: DamagePreventionMode::All,
            damage_kind: DamagePreventionKind::Combat, application_group: None,
            scope: Some(DamagePreventionScope {
                source_characteristics_all: vec!["creature".into()],
                source_characteristics_none: vec!["werewolf".into(), "wolf".into()],
                ..Default::default()
            }),
            aftermath: None,
        },
    ];
    assert!(Operation::TransformSubtypeSet { subtype: "wolf".into() }.validate().is_err());
    let mut game = v6_game(
        vec![spell, plain, double_faced(STONE, "Human"), double_faced(SIGNET, "Human"),
            double_faced(ISAMARU, "Dog")],
        vec![fixture_card(BOLT, A, Zone::Hand), fixture_card(BOLT, A, Zone::Hand),
            fixture_card(STONE, A, Zone::Battlefield), fixture_card(SIGNET, B, Zone::Battlefield),
            fixture_card(ISAMARU, B, Zone::Battlefield), fixture_card(ELVES, B, Zone::Battlefield)],
    );
    let humans = [stable_object(&game, STONE), stable_object(&game, SIGNET)];
    let unchanged = [stable_object(&game, ISAMARU), stable_object(&game, ELVES)];
    for expected in [2, 0] {
        let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
        game.submit(&cast).unwrap();
        pass(&mut game, A);
        let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let resolved = pass(&mut game, B);
        assert_eq!(resolved.events, pass(&mut replay, B).events);
        assert_eq!(snapshot(&game), snapshot(&replay));
        assert_eq!(resolved.events.iter()
            .filter(|row| matches!(row.kind, EventKind::PermanentTransformed { .. })).count(), expected);
        assert!(humans.iter().all(|&object| game.state.object(object).unwrap().face_state() == FaceState::Back));
        assert!(unchanged.iter().all(|&object| game.state.object(object).unwrap().face_state() == FaceState::Front));
    }
}

#[test]
fn fixed_named_cohort_pump_keeps_live_name_and_controller_scope_after_restore() {
    use crate::game::artifacts::{ActivationAccess, ControllerRelation};
    use crate::game::layers::Modifier;
    let mut source = activation_regression_fixture(ISAMARU, CardType::Creature,
        ActivationAccess::BattlefieldController, false, 1, vec![],
        Operation::ModifySelection { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature], literal_name: Some("Cohort fixture".into()),
            ..ObjectPredicate::default()
        }, modifier: Modifier { power: 1, ..Modifier::default() } });
    source.name = "Cohort fixture".into();
    let AbilityKind::Activated { activation } = &mut source.abilities[1].kind else { unreachable!() };
    activation.cost.mana.colored[ManaColor::Red.index()] = 1;
    let mut game = v6_game(vec![source,
        card(ELVES, "Cohort fixture", CardType::Creature, ManaColor::Green),
        card(BOLT, "Other creature", CardType::Creature, ManaColor::Red),
        card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)],
        vec![fixture_card(ISAMARU, A, Zone::Battlefield),
            fixture_card(ELVES, B, Zone::Battlefield), fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(BOLT, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Battlefield)]);
    let source = stable_object(&game, ISAMARU);
    let activate = |action: &Action| matches!(action, Action::Activate { source: actual, .. } if *actual == source);
    let wrong = command(&game, A, activate, vec![target(Target::Player { seat: B })]);
    let before = game.snapshot();
    assert!(game.submit(&wrong).is_err());
    assert_eq!(game.snapshot(), before);
    let paid = command(&game, A, activate, vec![]);
    game.submit(&paid).unwrap();
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for seat in [A, B] {
        assert_eq!(pass(&mut game, seat).events, pass(&mut restored, seat).events);
    }
    for card in game.state.battlefield().filter(|card| card.definition != MOUNTAIN) {
        let facts = current_characteristics(&game.state, &game.catalog, card.reference()).unwrap().unwrap();
        let expected = if card.controller == A && card.definition != BOLT { 3 } else { 2 };
        assert_eq!((facts.power, facts.toughness), (Some(expected), Some(2)));
    }
    assert_eq!(game.snapshot(), restored.snapshot());
}
