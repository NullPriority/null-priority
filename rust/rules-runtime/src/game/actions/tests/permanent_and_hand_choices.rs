#[allow(unused_imports)] use crate::game::ext_prelude::*;
use crate::game::combat::declaration_slot_id;
use super::{
    A, AbilityKind, Action, Arc, B, BOLT, CardType, ChoiceValue, CostSpec, ELVES, FOREST,
    FixtureCard, Game, ISAMARU, MOUNTAIN, ManaColor, ObjectCost, ObjectPredicate, Operation,
    PLAINS, SelectedCost, Target, TargetRequirement, Zone, card, choice, command, decision,
    fixed_cost, fixture_card, pass, snapshot, stable_object, target, v6_game,
};
use super::activated_effects::activation_regression_fixture;

#[test]
fn paid_x_and_fixed_discard_restore_the_exact_random_discard_or_artifact_sweep() {
    use crate::game::artifacts::{ActivationAccess, fixture_catalog_v6};
    use crate::game::artifacts::instruction::SweepManaValue;
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
    use crate::game::artifacts::selected_cost::SourceRelation;

    const SOURCE: &str = "7df9880c-b173-4dfa-9616-120f747fff03";
    const SMALL: &str = "58747fbc-b78d-4c19-9dfb-8ae343d2d608";
    const LARGE: &str = "2283d572-dffb-48ff-8a53-f05aa09c2a04";
    for random in [false, true] {
        let (color, land, land_name, count) = if random {
            (ManaColor::Black,"9021b95e-e0a1-40a9-9366-c6132708e66c","Swamp",2)
        } else {
            (ManaColor::Red,MOUNTAIN,"Mountain",1)
        };
        let mut source = activation_regression_fixture(
            SOURCE, CardType::Creature, ActivationAccess::BattlefieldController,
            true, 0, if random { vec![TargetRequirement::Player] } else { vec![] },
            if random { Operation::DiscardRandomAmount { amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX) } }
            else { Operation::DestroyByManaValue {
                predicate:ObjectPredicate { zones:vec![Zone::Battlefield], types_all:vec![CardType::Artifact],
                    ..Default::default() },
                bound:SweepManaValue::AtMostPaidX,
            }},
        );
        let activated = source.abilities.last_mut().unwrap();
        let id = activated.id.clone();
        let AbilityKind::Activated { activation } = &mut activated.kind else { unreachable!() };
        activation.cost.mana.colored[color.index()] = 1;
        activated.costs = Some(CostSpec {
            x_units:1, objects:vec![ObjectCost::Selected {
                term:SelectedCost::discard_multiple(count, SourceRelation::Eligible, None)
            }],
            ..Default::default()
        });
        let mut incorrect = source.clone();
        incorrect.abilities.last_mut().unwrap().costs.as_mut().unwrap().x_units = 2;
        assert!(fixture_catalog_v6(vec![incorrect]).is_err());
        let mut small = card(SMALL,"Small artifact",CardType::Artifact,ManaColor::Colorless);
        small.mana_cost = Some(fixed_cost(2));
        let mut large = card(LARGE,"Large artifact",CardType::Artifact,ManaColor::Colorless);
        large.mana_cost = Some(fixed_cost(3));
        let mut fixtures = vec![fixture_card(SOURCE,A,Zone::Battlefield),
            fixture_card(SMALL,B,Zone::Battlefield), fixture_card(LARGE,B,Zone::Battlefield)];
        fixtures.extend((0..3).map(|_|fixture_card(land,A,Zone::Battlefield)));
        fixtures.extend((0..3).map(|_|fixture_card(land,B,Zone::Hand)));
        fixtures.extend((0..count).map(|_|fixture_card(land,A,Zone::Hand)));
        let mut game = v6_game(vec![source,small,large,card(land,land_name,CardType::Land,color)],fixtures);
        let source = stable_object(&game,SOURCE);
        let choose = |action:&Action| matches!(action,Action::Activate { source: actual, ability }
            if *actual == source && ability == &id);
        let own: Vec<_> = game.state.objects_in(A,Zone::Hand).iter().map(|object|
            ChoiceValue::CostObject {object:game.state.card(*object).unwrap().reference()}).collect();
        let enemy = ChoiceValue::CostObject {object:game.state.card(game.state.objects_in(B,Zone::Hand)[0]).unwrap().reference()};
        let inputs = |costs:Vec<ChoiceValue>| {
            let mut selections = vec![choice("x",vec![ChoiceValue::Number {value:2}]),choice("cost_0",costs)];
            if random { selections.push(target(Target::Player {seat:B})); }
            selections
        };
        let mut wrong = own.clone();
        wrong[0] = enemy;
        let before = snapshot(&game);
        let denied = command(&game,A,choose,inputs(wrong));
        assert!(game.submit(&denied).is_err());
        assert_eq!(snapshot(&game),before);
        let accepted = command(&game,A,choose,inputs(own));
        game.submit(&accepted).unwrap();
        let receipt = crate::game::scheduler::stack(&game.state)[0].paid_cost.as_ref().unwrap();
        assert_eq!(receipt.declaration.announced_x,Some(2));
        assert_eq!(game.state.objects_in(A,Zone::Hand).len(),0);
        assert!(game.state.object(source).unwrap().tapped);
        let mut restored = Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
        for actor in [A,B] {
            assert_eq!(pass(&mut game,actor).events,pass(&mut restored,actor).events);
        }
        if random {
            assert_eq!(restored.state.objects_in(B,Zone::Hand).len(),1);
        } else {
            assert_eq!(restored.state.objects_in(B,Zone::Graveyard).len(),1);
            assert!(restored.state.battlefield().any(|card| card.definition == LARGE));
            assert!(!restored.state.battlefield().any(|card| card.definition == SMALL));
        }
    }
}

#[test]
fn printed_artifact_pair_selects_control_or_tap_and_replays_exact_target() {
    use crate::game::artifacts::{ActivationAccess, ControllerRelation};
    use crate::game::artifacts::instruction_path::EffectCondition;
    use crate::game::artifacts::quantity::{PublicCondition, QueryDomain, QueryQuantity, QueryReduction};
    use crate::game::layers::Duration;
    const FIRST: &str = "40000000-0000-4000-8000-000000000244";
    const SECOND: &str = "40000000-0000-4000-8000-000000000245";
    let exists = |name: &str| PublicCondition::QuantityAtLeast { subject: crate::game::artifacts::quantity::ConditionSubject::Source, quantity: QueryQuantity {
        domain: QueryDomain::Battlefield, reduction: QueryReduction::Count,
        predicate: ObjectPredicate { zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Artifact], controller: ControllerRelation::ContextController,
            literal_name: Some(name.into()), ..ObjectPredicate::default() }
    }, minimum: 1 };
    for has_pair in [false, true] {
        let operation = Operation::Conditional { condition: EffectCondition::PublicCondition(PublicCondition::All {
            conditions: vec![exists("First artifact"), exists("Second artifact")],
        }), then_body: vec![Operation::GainControl { target: 0, duration: Duration::ZoneObject, source_bound: false }],
        else_body: vec![Operation::TapTarget { target: 0 }] };
        let source = activation_regression_fixture(ISAMARU, CardType::Artifact,
            ActivationAccess::BattlefieldController, true, 3, vec![TargetRequirement::Creature], operation);
        let mut cards = vec![fixture_card(ISAMARU, A, Zone::Battlefield),
            fixture_card(ELVES, B, Zone::Battlefield), fixture_card(FIRST, A, Zone::Battlefield),
            fixture_card(SECOND, if has_pair { A } else { B }, Zone::Battlefield)];
        cards.extend((0..3).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
        let mut game = v6_game(vec![source, card(ELVES, "Creature target", CardType::Creature, ManaColor::Green),
            card(FIRST, "First artifact", CardType::Artifact, ManaColor::Green),
            card(SECOND, "Second artifact", CardType::Artifact, ManaColor::Green),
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)], cards);
        let source = stable_object(&game, ISAMARU);
        let subject = stable_object(&game, ELVES);
        let activate = |action: &Action| matches!(action, Action::Activate { source: actual, .. } if *actual == source);
        let bad = command(&game, A, activate, vec![target(Target::Object { object: source })]);
        let before = game.snapshot();
        assert!(game.submit(&bad).is_err());
        assert_eq!(game.snapshot(), before);
        let correct = command(&game, A, activate, vec![target(Target::Object { object: subject })]);
        game.submit(&correct).unwrap();
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        for seat in [A, B] {
            assert_eq!(pass(&mut game, seat).events, pass(&mut restored, seat).events);
        }
        let arrived = game.state.object(subject).unwrap();
        assert_eq!((arrived.controller, arrived.tapped), if has_pair {(A, false)} else {(B, true)});
        assert_eq!(game.snapshot(), restored.snapshot());
    }
}

#[test]
fn land_destruction_checks_current_nonbasic_even_when_the_land_survives() {
    use crate::game::artifacts::{ActivationAccess, Keyword, RecipientRef};
    use crate::game::artifacts::instruction_path::EffectCondition;
    use crate::game::artifacts::quantity::PublicCondition;
    use crate::game::artifacts::recipient::{DestructionBatch, RegenerationPolicy};
    const SWAMP: &str = "40000000-0000-4000-8000-000000000248";
    for (basic, survives) in [(true, false), (false, false), (false, true)] {
        let predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Land], ..ObjectPredicate::default()
        };
        let destroy = Operation::DestructionBatch { batch: DestructionBatch {
            recipients: RecipientRef::AnnouncedTarget { slot: 0 }, regeneration: RegenerationPolicy::Allowed,
        }};
        let operation = Operation::Conditional { condition: EffectCondition::PublicCondition(PublicCondition::TargetMatches {
            slot: 0, predicate: ObjectPredicate { supertypes_none: vec!["basic".into()], ..predicate.clone() },
        }), then_body: vec![destroy.clone(), Operation::UntapSource], else_body: vec![destroy] };
        let mut source = activation_regression_fixture(ISAMARU, CardType::Creature,
            ActivationAccess::BattlefieldController, true, 0, vec![TargetRequirement::Object { predicate }], operation);
        let AbilityKind::Activated { activation } = &mut source.abilities[1].kind else { unreachable!() };
        activation.cost.mana.colored[ManaColor::Black.index()] = 3;
        let mut land = card(FOREST, "Forest", CardType::Land, ManaColor::Green);
        land.basic = basic;
        if survives { land.keywords.push(Keyword::Indestructible); }
        let mut cards = vec![fixture_card(ISAMARU, A, Zone::Battlefield), fixture_card(FOREST, B, Zone::Battlefield)];
        cards.extend((0..3).map(|_| fixture_card(SWAMP, A, Zone::Battlefield)));
        let mut game = v6_game(vec![source, land, card(SWAMP, "Swamp", CardType::Land, ManaColor::Black)], cards);
        let source = stable_object(&game, ISAMARU);
        let land = stable_object(&game, FOREST);
        let activate = |action: &Action| matches!(action, Action::Activate { source: actual, .. } if *actual == source);
        let before = game.snapshot();
        let wrong = command(&game, A, activate, vec![target(Target::Object { object: source })]);
        assert!(game.submit(&wrong).is_err());
        assert_eq!(game.snapshot(), before);
        let paid = command(&game, A, activate, vec![target(Target::Object { object: land })]);
        game.submit(&paid).unwrap();
        assert!(game.state.object(source).unwrap().tapped);
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        for seat in [A, B] {
            assert_eq!(pass(&mut game, seat).events, pass(&mut restored, seat).events);
        }
        assert_eq!(game.state.object(source).unwrap().tapped, basic);
        assert_eq!(game.state.card(land.id).unwrap().zone, if survives {Zone::Battlefield} else {Zone::Graveyard});
        assert_eq!(game.snapshot(), restored.snapshot());
    }
}

#[test]
fn tapped_source_locks_the_exact_artifact_cohort_through_the_next_untap() {
    use crate::game::artifacts::{ActivationAccess, fixture_catalog_v6};
    const OTHER: &str = "40000000-0000-4000-8000-000000000311";
    const TAPPER: &str = "40000000-0000-4000-8000-000000000312";
    let source = activation_regression_fixture(ISAMARU, CardType::Artifact,
        ActivationAccess::BattlefieldController, true, 2, vec![],
        Operation::TapSelectionWhileSourceRemainsTapped { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Artifact], exclude_source: true,
            ..ObjectPredicate::default()
        }});
    let mut underpriced = source.clone();
    let AbilityKind::Activated { activation } = &mut underpriced.abilities[1].kind else { unreachable!() };
    activation.cost.mana.generic = 1;
    assert!(fixture_catalog_v6(vec![underpriced]).is_err());
    let mut tapper = card(TAPPER, "Retap source fixture", CardType::Instant, ManaColor::Colorless);
    tapper.mana_cost = Some(fixed_cost(0));
    tapper.abilities[0].targets = vec![TargetRequirement::Object { predicate: ObjectPredicate {
        zones: vec![Zone::Battlefield], types_any: vec![CardType::Artifact], ..ObjectPredicate::default()
    }}];
    tapper.abilities[0].instructions = vec![Operation::TapTarget { target: 0 }];

    let mut game = v6_game(vec![source, tapper, card(BOLT, "Tapped artifact", CardType::Artifact, ManaColor::Red),
        card(OTHER, "Untapped artifact", CardType::Artifact, ManaColor::Red),
        card(ELVES, "Nonartifact creature", CardType::Creature, ManaColor::Green),
        card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)],
        vec![fixture_card(ISAMARU, A, Zone::Battlefield),
            FixtureCard { tapped: true, ..fixture_card(BOLT, B, Zone::Battlefield) },
            fixture_card(OTHER, B, Zone::Battlefield),
            fixture_card(TAPPER, B, Zone::Hand),
            FixtureCard { tapped: true, ..fixture_card(ELVES, B, Zone::Battlefield) },
            fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Library), fixture_card(MOUNTAIN, A, Zone::Library),
            fixture_card(MOUNTAIN, B, Zone::Library), fixture_card(MOUNTAIN, B, Zone::Library)]);
    let source = stable_object(&game, ISAMARU);
    let artifacts = [stable_object(&game, BOLT), stable_object(&game, OTHER)];
    let creature = stable_object(&game, ELVES);
    let activate = |action: &Action| matches!(action, Action::Activate { source: actual, .. } if *actual == source);
    let wrong = command(&game, A, activate, vec![target(Target::Object { object: creature })]);
    let before = game.snapshot();
    assert!(game.submit(&wrong).is_err());
    assert_eq!(game.snapshot(), before);
    let legal = command(&game, A, activate, vec![]);
    game.submit(&legal).unwrap();
    let paid = crate::game::scheduler::stack(&game.state)[0].paid_cost.as_ref().unwrap();
    assert_eq!(paid.mana_spent[ManaColor::Red.index()], 2);
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for seat in [A, B] {
        assert_eq!(pass(&mut game, seat).events, pass(&mut replay, seat).events);
    }
    for artifact in artifacts {
        assert!(game.state.object(artifact).unwrap().tapped);
    }
    let advance = |game: &mut Game, replay: &mut Game, turn| {
        for _ in 0..72 {
            if game.state.turn_sequence() == turn { break; }
            let actor = game.decision_owner().unwrap();
            let step = command(game, actor, |action| matches!(action,
                Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers), vec![]);
            assert_eq!(game.submit(&step).unwrap().events, replay.submit(&step).unwrap().events);
        }
        assert_eq!(game.state.turn_sequence(), turn);
    };
    // Restore with the applied lock still present, then verify it survives
    // the opponent's first untap and expires when the source later untaps.
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let first_opponent_turn = game.state.turn_sequence() + 1;
    advance(&mut game, &mut replay, first_opponent_turn);
    assert_eq!(game.state.active_player(), B);
    assert!(game.state.object(source).unwrap().tapped);
    for artifact in artifacts {
        assert!(game.state.object(artifact).unwrap().tapped);
    }
    assert!(!game.state.object(creature).unwrap().tapped);
    advance(&mut game, &mut replay, first_opponent_turn + 1);
    assert!(!game.state.object(source).unwrap().tapped);
    assert_eq!(pass(&mut game, A).events, pass(&mut replay, A).events);
    let retap = command(&game, B, |action| matches!(action, Action::Cast { .. }),
        vec![target(Target::Object { object: source })]);
    assert_eq!(game.submit(&retap).unwrap().events, replay.submit(&retap).unwrap().events);
    for seat in [B, A] {
        assert_eq!(pass(&mut game, seat).events, pass(&mut replay, seat).events);
    }
    // A new tap must not revive the old lock after the source untapped.
    assert!(game.state.object(source).unwrap().tapped);
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    advance(&mut game, &mut replay, first_opponent_turn + 2);
    assert_eq!(game.state.active_player(), B);
    assert!(game.state.object(source).unwrap().tapped);
    for artifact in artifacts {
        assert!(!game.state.object(artifact).unwrap().tapped);
    }
    assert_eq!(game.snapshot(), replay.snapshot());
}

#[test]
fn combat_damage_activation_locks_paid_source_in_its_actors_untap_after_restore() {
    use crate::game::artifacts::{ActivationAccess, CombatStateFilter};
    let mut source = activation_regression_fixture(ISAMARU, CardType::Creature,
        ActivationAccess::BattlefieldController, true, 2, vec![TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            combat_state: Some(CombatStateFilter::AttackingOrBlocking), ..ObjectPredicate::default()
        }}], Operation::Sequence { body: vec![Operation::Damage { target: 0, amount: 3 },
            Operation::ProhibitSourceUntapDuringActorsNextUntap] });
    let AbilityKind::Activated { activation } = &mut source.abilities[1].kind else { unreachable!() };
    activation.cost.mana.colored[ManaColor::White.index()] = 1;
    let mut candidate = card(ELVES, "Combat damage target", CardType::Creature, ManaColor::Green);
    candidate.toughness = Some(5);
    let mut cards = vec![fixture_card(ISAMARU, A, Zone::Battlefield), fixture_card(ELVES, A, Zone::Battlefield)];
    cards.extend((0..3).map(|_| fixture_card(PLAINS, A, Zone::Battlefield)));
    let mut game = v6_game(vec![source, candidate, card(PLAINS, "Plains", CardType::Land, ManaColor::White)], cards);
    let source = stable_object(&game, ISAMARU);
    let attacker = stable_object(&game, ELVES);
    let activate = |action: &Action| matches!(action, Action::Activate { source: actual, .. } if *actual == source);
    assert!(!decision(&game, A).offers.iter().any(|offer| activate(&offer.action)));
    for _ in 0..24 {
        let actor = game.decision_owner().unwrap();
        if decision(&game, actor).offers.iter().any(|offer| offer.action == Action::DeclareAttackers) {
            break;
        }
        pass(&mut game, actor);
    }
    let attack = command(&game, A, |action| *action == Action::DeclareAttackers,
        vec![choice(&declaration_slot_id(attacker), vec![ChoiceValue::Target { target: Target::Player { seat: B } }])]);
    game.submit(&attack).unwrap();
    let before = game.snapshot();
    let invalid = command(&game, A, activate, vec![target(Target::Object { object: source })]);
    assert!(game.submit(&invalid).is_err());
    assert_eq!(game.snapshot(), before);
    let order = command(&game, A, activate, vec![target(Target::Object { object: attacker })]);
    game.submit(&order).unwrap();
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for seat in [A, B] {
        assert_eq!(pass(&mut game, seat).events, pass(&mut replay, seat).events);
    }
    assert_eq!(game.state.object(attacker).unwrap().marked_damage, 3);
    assert_eq!(game.state.object(source).unwrap().skip_untap_for.iter().copied().collect::<Vec<_>>(), vec![A]);
    assert_eq!(game.snapshot(), replay.snapshot());
}
