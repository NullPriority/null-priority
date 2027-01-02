#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::{
    A, AbilityKind, Action, Arc, B, BOLT, CardType, ChoiceValue, ELVES, FOREST, Fixture,
    FixturePlayer, Game, GameConfig, ISAMARU, MOUNTAIN, ManaColor, ObjectPredicate, Operation,
    PLAINS, SeatId, Target, TargetRequirement, Zone, card, choice, command, decision, fixed_cost,
    fixture_card, pass, snapshot, stable_object, v6_game,
};

fn advance_to_controller_upkeep(game: &mut Game, targets_pending: bool) {
    use crate::game::scheduler::{self, Step};
    for _ in 0..100 {
        let actor = game.decision_owner().expect("the next upkeep must remain reachable");
        let turn = scheduler::turn(&game.state);
        if actor == A && turn.active == A && turn.step == Step::Upkeep
            && if targets_pending {
                decision(game, A).offers.iter().any(|offer| matches!(offer.action, Action::ChooseTriggerTargets { .. }))
            } else {
                !scheduler::stack(&game.state).is_empty()
            }
        {
            return;
        }
        let action = command(game, actor, |action| matches!(
            action, Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers
        ), vec![]);
        game.submit(&action).unwrap();
    }
    panic!("controller upkeep did not open");
}

#[test]
fn hybrid_upkeep_pays_each_age_in_either_color_and_restores_the_hold() {
    use crate::game::artifacts::{CounterKind, TriggerEvent, fixture_ability, trigger::PlayerRelation};
    use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
    use crate::game::scheduler::Step;

    let mut source = card(ELVES, "Alternative upkeep", CardType::Creature, ManaColor::Green);
    source.abilities.push(fixture_ability(format!("{ELVES}:upkeep"),
        AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
            timing: Timing::Step { step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Controller),
                only_first_postcombat_main: false },
            limit: None, intervening: None,
        }) }, vec![], vec![Operation::CumulativeUpkeepHybrid { colors: [ManaColor::White, ManaColor::Blue] }]));
    let mut fixtures = vec![
        fixture_card(ELVES, A, Zone::Battlefield),
        fixture_card(PLAINS, A, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Battlefield),
        fixture_card(FOREST, A, Zone::Battlefield),
    ];
    for seat in [A, B] {
        fixtures.extend((0..4).map(|_| fixture_card(FOREST, seat, Zone::Library)));
    }
    let mut game = v6_game(vec![
        source, card(PLAINS, "Plains", CardType::Land, ManaColor::White),
        card(MOUNTAIN, "Island", CardType::Land, ManaColor::Blue),
        card(FOREST, "Forest", CardType::Land, ManaColor::Green),
    ], fixtures);
    let source = stable_object(&game, ELVES);
    let advance = |game: &mut Game| {
        for _ in 0..80 {
            let seat = game.decision_owner().unwrap();
            if decision(game, seat).offers.iter().any(|offer|
                offer.action == Action::Choose
                    && offer.choices.iter().any(|slot| slot.id == "resolution_payment"))
            {
                assert_eq!(seat, A);
                return;
            }
            let step = command(game, seat, |action| matches!(action,
                Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers), vec![]);
            game.submit(&step).unwrap();
        }
        panic!("game did not reach the cumulative upkeep payment");
    };
    let answer = |game: &Game, yes, split| {
        let mut choices = vec![choice("resolution_payment", vec![ChoiceValue::Option {
            id: if yes { "pay" } else { "decline" }.into(),
        }])];
        if let Some(value) = split {
            choices.push(choice("hybrid_white_amount", vec![ChoiceValue::Number { value }]));
        }
        command(game, A, |action| *action == Action::Choose, choices)
    };
    advance(&mut game);
    assert_eq!(game.state.counter_kind_count(source, CounterKind::Age).unwrap(), 1);
    let first = answer(&game, true, Some(1));
    game.submit(&first).unwrap();
    advance(&mut game);
    assert_eq!(game.state.counter_kind_count(source, CounterKind::Age).unwrap(), 2);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let wrong = answer(&restored, true, Some(2));
    let before = snapshot(&restored);
    assert!(restored.submit(&wrong).is_err());
    assert_eq!(snapshot(&restored), before);
    let mixed = answer(&restored, true, Some(1));
    let result = restored.submit(&mixed).unwrap();
    assert!(result.events.iter().any(|row| matches!(&row.kind,
        crate::game::events::EventKind::ResolutionManaPaid { payer: A, spent, .. }
            if *spent == [1, 1, 0, 0, 0, 0])));
    let decline = answer(&game, false, None);
    game.submit(&decline).unwrap();
    assert!(game.state.objects_in(A, Zone::Graveyard).contains(&source.id));
}

#[test]
fn repeated_upkeep_authenticates_one_recipient_per_age_and_decline_after_restore() {
    use crate::game::artifacts::{CounterKind, TriggerEvent, fixture_ability, trigger::PlayerRelation};
    use crate::game::artifacts::instruction::UpkeepUnitCost;
    use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
    use crate::game::scheduler::Step;
    const C: SeatId = SeatId(2);

    for cost in [UpkeepUnitCost::PlaceMinusCounterOnSource,
                 UpkeepUnitCost::PlacePlusCounterOnOpposingCreature,
                 UpkeepUnitCost::OpponentGainsLife] {
        let mut source = card(ELVES, "Repeated upkeep", CardType::Creature, ManaColor::Green);
        source.power = Some(6);
        source.toughness = Some(6);
        source.abilities.push(fixture_ability(format!("{ELVES}:upkeep"),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                timing: Timing::Step { step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Controller),
                    only_first_postcombat_main: false },
                limit: None, intervening: None,
            }) }, vec![], vec![Operation::CumulativeUpkeepUnits { cost }]));
        let mut cards = vec![fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(ISAMARU, B, Zone::Battlefield), fixture_card(ISAMARU, C, Zone::Battlefield)];
        for seat in [A, B, C] {
            cards.extend((0..4).map(|_| fixture_card(FOREST, seat, Zone::Library)));
        }
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            source, card(ISAMARU, "Opposing creature", CardType::Creature, ManaColor::White),
            card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        ]).unwrap();
        let mut game = Game::from_checked_fixture(Arc::new(catalog), Fixture {
            game_id: "repeated-public-upkeep".into(), seed: 315, first_player: A, config: GameConfig::default(),
            players: [A, B, C].into_iter().map(|seat| FixturePlayer {
                label: format!("Seat {}", seat.0), life: 40,
            }).collect(), cards,
        }).unwrap();
        let source = stable_object(&game, ELVES);
        let recipient = |game: &Game, seat| {
            let object = game.state.battlefield().find(|card| card.controller == seat).unwrap().reference();
            if cost == UpkeepUnitCost::OpponentGainsLife {
                ChoiceValue::Target { target: Target::Player { seat } }
            } else { ChoiceValue::CostObject { object } }
        };
        let choose = |game: &Game, answer, extra: Vec<ChoiceValue>| {
            let mut choices = vec![choice("upkeep_payment", vec![ChoiceValue::Option { id: String::from(answer) }])];
            choices.extend(extra.into_iter().enumerate().map(|(i,value)| choice(&format!("upkeep_unit_{i}"), vec![value])));
            command(game, A, |action| *action == Action::Choose, choices)
        };
        let advance = |game: &mut Game| {
            for _ in 0..120 {
                let seat = game.decision_owner().unwrap();
                if decision(game, seat).offers.iter().any(|offer| offer.choices.iter().any(|slot| slot.id == "upkeep_payment")) {
                    assert_eq!(seat, A);
                    return;
                }
                let order = command(game, seat, |action| matches!(action,
                    Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers), vec![]);
                game.submit(&order).unwrap();
            }
            panic!("game did not reach the upkeep payment");
        };
        advance(&mut game);
        let firsthand = if cost == UpkeepUnitCost::PlaceMinusCounterOnSource { vec![] }
            else { vec![recipient(&game, B)] };
        let first = choose(&game, "pay", firsthand);
        game.submit(&first).unwrap();
        advance(&mut game);
        let mut paid = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let invalid = choose(&paid, "pay", vec![recipient(&paid, A)]);
        let before = snapshot(&paid);
        assert!(paid.submit(&invalid).is_err());
        assert_eq!(snapshot(&paid), before);
        let units = if cost == UpkeepUnitCost::PlaceMinusCounterOnSource { vec![] }
            else { vec![recipient(&paid, B),recipient(&paid, C)] };
        let pay = choose(&paid, "pay", units);
        paid.submit(&pay).unwrap();
        match cost {
            UpkeepUnitCost::PlaceMinusCounterOnSource =>
                assert_eq!(paid.state.counter_kind_count(source, CounterKind::MinusOneMinusOne).unwrap(), 3),
            UpkeepUnitCost::PlacePlusCounterOnOpposingCreature => {
                for (seat, count) in [(B, 2), (C, 1)] {
                    let ChoiceValue::CostObject { object } = recipient(&paid, seat) else { panic!() };
                    assert_eq!(paid.state.counter_kind_count(object, CounterKind::PlusOnePlusOne).unwrap(), count);
                }
            }
            UpkeepUnitCost::OpponentGainsLife => {
                assert_eq!(paid.state.player(B).unwrap().life, 42);
                assert_eq!(paid.state.player(C).unwrap().life, 41);
            }
        }
        let no = choose(&game, "decline", vec![]);
        game.submit(&no).unwrap();
        assert!(game.state.objects_in(A, Zone::Graveyard).contains(&source.id));
    }
}

#[test]
fn upkeep_player_group_mill_observes_monarch_status_and_replays() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::instruction_path::EffectCondition;
    use crate::game::artifacts::quantity::PublicCondition;
    use crate::game::artifacts::trigger::PlayerRelation;
    use crate::game::artifacts::{LibraryInstruction, MillPlayer, TriggerEvent, fixture_ability, fixture_catalog_v6};
    use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
    use crate::game::scheduler::Step;

    let mut source = card(ELVES, "Upkeep cohort mill", CardType::Enchantment, ManaColor::Blue);
    let mill = |count| Operation::Library {
        instruction: LibraryInstruction::Mill { count, player: MillPlayer::TargetGroup { group: 0 } },
    };
    let mut triggered = fixture_ability(format!("{ELVES}:upkeep"), AbilityKind::Triggered {
        event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Step { step: Step::Upkeep,
                player: StepPlayer::Controller(PlayerRelation::Controller), only_first_postcombat_main: false },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }),
    }, vec![], vec![Operation::Conditional {
        condition: EffectCondition::PublicCondition(PublicCondition::ControllerIsMonarch),
        then_body: vec![mill(10)], else_body: vec![mill(2)],
    }]);
    triggered.target_groups = vec![TargetGroup::new(
        TargetGroupId(0), TargetRequirement::Player, TargetCount::AnyNumber { minimum: 0 },
    )];
    source.mana_cost = Some(fixed_cost(0));
    source.abilities.push(triggered);
    source.abilities.push(fixture_ability(format!("{ELVES}:entry"), AbilityKind::Triggered {
        event: TriggerEvent::SelfEnteredBattlefield,
    }, vec![], vec![Operation::AcquireMonarch {
        recipient: crate::game::artifacts::RecipientRef::Controller,
    }]));
    let mut wrong_targets = source.clone();
    wrong_targets.abilities[1].target_groups[0].requirement = TargetRequirement::OpponentPlayer;
    assert!(fixture_catalog_v6(vec![wrong_targets]).is_err());

    let mut protection = card(BOLT, "Player protection", CardType::Instant, ManaColor::White);
    protection.mana_cost = Some(fixed_cost(0));
    protection.abilities[0].instructions = vec![Operation::ControllerHexproofUntilEndOfTurn];
    for (acquire_crown, protect_target) in [(false, false), (true, false), (false, true)] {
        let initial_zone = if acquire_crown { Zone::Hand } else { Zone::Battlefield };
        let mut fixtures = vec![fixture_card(ELVES, A, initial_zone),
            fixture_card(PLAINS, A, Zone::Battlefield), fixture_card(PLAINS, B, Zone::Battlefield)];
        if protect_target {
            fixtures.push(fixture_card(BOLT, B, Zone::Hand));
        }
        fixtures.extend((0..14).map(|_| fixture_card(PLAINS, B, Zone::Library)));
        fixtures.extend((0..3).map(|_| fixture_card(PLAINS, A, Zone::Library)));
        let mut game = v6_game(vec![source.clone(), protection.clone(),
            card(PLAINS, "Island", CardType::Land, ManaColor::Blue)], fixtures);
        if acquire_crown {
            let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
            game.submit(&cast).unwrap();
            for _ in 0..2 {
                pass(&mut game, A);
                pass(&mut game, B);
            }
        }
        advance_to_controller_upkeep(&mut game, true);
        assert_eq!(game.state.monarch(), acquire_crown.then_some(A));
        let player = |seat| ChoiceValue::Target { target: Target::Player { seat } };
        let chosen = if protect_target { vec![player(B), player(A)] } else { vec![player(B)] };
        let choose = command(&game, A, |action| matches!(action, Action::ChooseTriggerTargets { .. }),
            vec![choice("target_group_0", chosen)]);
        game.submit(&choose).unwrap();
        if protect_target {
            pass(&mut game, A);
            let shield = command(&game, B, |action| matches!(action, Action::Cast { .. }), vec![]);
            game.submit(&shield).unwrap();
            pass(&mut game, B);
            pass(&mut game, A);
        }
        let mut restored = Game::restore(game.catalog.clone(), game.snapshot()).unwrap();
        for seat in [A, B] {
            assert_eq!(pass(&mut game, seat).events, pass(&mut restored, seat).events);
        }
        assert_eq!(snapshot(&game), snapshot(&restored));
        if protect_target {
            let opponent_graveyard = game.state.objects_in(B, Zone::Graveyard);
            let [shield] = opponent_graveyard else { panic!("only the protection spell should be there"); };
            assert_eq!(game.state.card(*shield).unwrap().definition, BOLT);
            let controller_graveyard = game.state.objects_in(A, Zone::Graveyard);
            assert_eq!(controller_graveyard.len(), 2);
            assert!(controller_graveyard.iter().all(|&object|
                game.state.card(object).is_some_and(|card| card.definition == PLAINS)));
        } else {
            assert_eq!(game.state.objects_in(B, Zone::Graveyard).len(), if acquire_crown { 10 } else { 2 });
            assert!(game.state.objects_in(A, Zone::Graveyard).is_empty());
        }
    }
}

#[test]
fn granted_upkeep_exiles_top_for_play_and_adds_mana_value_to_recipient_power() {
    use crate::game::artifacts::continuous::{ContinuousModifier, GrantedAbility, RecipientBinding};
    use crate::game::artifacts::object_predicate::SeatRelation;
    use crate::game::artifacts::trigger::PlayerRelation;
    use crate::game::artifacts::{LibraryInstruction, TriggerEvent, fixture_ability, fixture_catalog_v6};
    use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
    use crate::game::layers::{Modifier, current_characteristics};
    use crate::game::scheduler::Step;

    let grant_id = "6c8865e1-3bde-4645-b434-e80faf346612";
    let mut grant = card(grant_id, "Controller upkeep impulse grant", CardType::Enchantment, ManaColor::Red);
    let triggered_id = "trigger:front:n1:granted";
    let triggered = fixture_ability(triggered_id, AbilityKind::Triggered {
        event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Step { step: Step::Upkeep,
                player: StepPlayer::Controller(PlayerRelation::Controller), only_first_postcombat_main: false },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }),
    }, vec![], vec![Operation::Library { instruction: LibraryInstruction::ExileTopGrantPlayAndModifySourcePower }]);
    let mut wrong = triggered.clone();
    wrong.kind = AbilityKind::Spell;
    let mut wrong_spell = grant.clone();
    wrong_spell.abilities[0].instructions = wrong.instructions;
    assert!(fixture_catalog_v6(vec![wrong_spell]).is_err());
    grant.abilities.push(fixture_ability(format!("{grant_id}:query"), AbilityKind::Continuous {
        modifier: ContinuousModifier {
            recipients: RecipientBinding::Battlefield { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                owner: Some(SeatRelation::SourceOwner), commander: Some(true), ..Default::default()
            }},
            modifier: Modifier { granted_abilities: vec![GrantedAbility::Triggered {
                ability_id: triggered_id.into(), event: "step.begin".into(),
                label: "Controller upkeep impulse and power".into(), body: Some(Box::new(triggered)),
            }], ..Default::default() },
        },
    }, vec![], vec![]));
    let mut commander = card(ELVES, "Granted trigger recipient", CardType::Creature, ManaColor::Green);
    commander.legendary = true;
    let mut commander_fixture = fixture_card(ELVES, A, Zone::Battlefield);
    commander_fixture.commander = true;
    let mut top = card(BOLT, "Four mana impulse spell", CardType::Instant, ManaColor::Red);
    top.mana_cost.as_mut().unwrap().generic = 3;
    top.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    let mut fixtures = vec![fixture_card(grant_id, A, Zone::Battlefield), commander_fixture,
        fixture_card(BOLT, A, Zone::Library), fixture_card(BOLT, A, Zone::Library), fixture_card(PLAINS, B, Zone::Battlefield)];
    fixtures.extend((0..4).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
    fixtures.extend((0..2).map(|_| fixture_card(PLAINS, B, Zone::Library)));
    let mut game = v6_game(vec![grant, commander, top,
        card(PLAINS, "Island", CardType::Land, ManaColor::Blue),
        card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)], fixtures);
    advance_to_controller_upkeep(&mut game, false);
    let mut restored = Game::restore(game.catalog.clone(), game.snapshot()).unwrap();
    for seat in [A, B] {
        assert_eq!(pass(&mut game, seat).events, pass(&mut restored, seat).events);
    }
    assert_eq!(snapshot(&game), snapshot(&restored));
    let subject = stable_object(&game, ELVES);
    assert_eq!(current_characteristics(&game.state, &game.catalog, subject).unwrap().unwrap().power, Some(6));
    let exiled = game.state.card(game.state.objects_in(A, Zone::Exile)[0]).unwrap().reference();
    assert_eq!(game.state.object(exiled).unwrap().definition, BOLT);
    assert_eq!(game.state.object(exiled).unwrap().zone, Zone::Exile);
    for _ in 0..4 {
        let tap = command(&game, A, |action| matches!(action, Action::Activate { source, .. }
            if game.state.object(*source).is_ok_and(|card| card.definition == MOUNTAIN)), vec![]);
        assert_eq!(game.submit(&tap).unwrap().events, restored.submit(&tap).unwrap().events);
    }
    let cast_exiled = |action: &Action| matches!(action, Action::Cast { source, .. } if *source == exiled);
    assert!(decision(&game, A).offers.iter().any(|offer| cast_exiled(&offer.action)));
    let cast = command(&game, A, cast_exiled, vec![]);
    assert_eq!(game.submit(&cast).unwrap().events, restored.submit(&cast).unwrap().events);
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(crate::game::scheduler::stack(&game.state).last().unwrap()
        .paid_cost.as_ref().unwrap().mana_spent, [0, 0, 0, 4, 0, 0]);
}

#[test]
fn upkeep_reveals_each_top_then_loses_their_mana_value_and_moves_to_hand() {
    use crate::game::artifacts::trigger::PlayerRelation;
    use crate::game::artifacts::{LibraryInstruction, TriggerEvent, fixture_ability, fixture_catalog_v6};
    use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
    use crate::game::scheduler::Step;

    let mut source = card(ELVES, "Upkeep cohort reveal", CardType::Creature, ManaColor::Blue);
    source.abilities.push(fixture_ability(format!("{ELVES}:upkeep"), AbilityKind::Triggered {
        event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Step { step: Step::Upkeep,
                player: StepPlayer::Controller(PlayerRelation::Controller), only_first_postcombat_main: false },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }),
    }, vec![], vec![Operation::Library { instruction: LibraryInstruction::EachPlayerRevealTopLoseManaValueToHand }]));
    let mut wrong_timing = source.clone();
    let AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) } = &mut wrong_timing.abilities[1].kind
        else { unreachable!() };
    sub.timing = Timing::Step { step: Step::End, player: StepPlayer::Controller(PlayerRelation::Controller),
        only_first_postcombat_main: false };
    assert!(fixture_catalog_v6(vec![wrong_timing]).is_err());

    let mut revealed = card(BOLT, "Four mana card", CardType::Instant, ManaColor::Red);
    revealed.mana_cost.as_mut().unwrap().generic = 3;
    revealed.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    let mut game = v6_game(vec![source, revealed, card(PLAINS, "Island", CardType::Land, ManaColor::Blue)],
        vec![fixture_card(ELVES, A, Zone::Battlefield), fixture_card(BOLT, A, Zone::Library),
             fixture_card(PLAINS, A, Zone::Battlefield), fixture_card(PLAINS, B, Zone::Battlefield),
             fixture_card(PLAINS, B, Zone::Library), fixture_card(PLAINS, B, Zone::Library)]);
    advance_to_controller_upkeep(&mut game, false);
    let before = [A, B].map(|seat| game.state.objects_in(seat, Zone::Hand).len());
    let mut restored = Game::restore(game.catalog.clone(), game.snapshot()).unwrap();
    for seat in [A, B] {
        let result = pass(&mut game, seat);
        assert_eq!(result.events, pass(&mut restored, seat).events);
        if seat == B {
            let reveals: Vec<_> = result.events.iter().filter_map(|event| match event.kind {
                crate::game::events::EventKind::LibraryTopRevealed { owner, .. } => Some(owner),
                _ => None,
            }).collect();
            assert_eq!(reveals, [A, B]);
        }
    }
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(game.state.player(A).unwrap().life, 36);
    assert_eq!(game.state.player(B).unwrap().life, 40);
    for (seat, prior) in [A, B].into_iter().zip(before) {
        assert!(game.state.objects_in(seat, Zone::Library).is_empty());
        assert_eq!(game.state.objects_in(seat, Zone::Hand).len(), prior + 1);
    }
}

#[test]
fn opponent_upkeep_dungeon_untap_requires_one_controlled_creature_and_replays() {
    use crate::game::artifacts::{TriggerEvent, fixture_ability, trigger::PlayerRelation};
    use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
    use crate::game::scheduler::Step;

    let source = |relation| {
        let mut source = card(ISAMARU, "Dungeon untap fixture", CardType::Creature, ManaColor::White);
        source.abilities.push(fixture_ability(
            format!("{ISAMARU}:upkeep"),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step {
                    step: Step::Upkeep, player: StepPlayer::Controller(relation),
                    only_first_postcombat_main: false,
                },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }) },
            vec![], vec![Operation::UntapControlledCreaturesAfterDungeon],
        ));
        source
    };
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![source(PlayerRelation::Controller)]).is_err());
    let mut sleeper = fixture_card(ELVES, A, Zone::Battlefield);
    sleeper.tapped = true;
    let mut land = fixture_card(FOREST, A, Zone::Battlefield);
    land.tapped = true;
    let mut opponent = fixture_card(BOLT, B, Zone::Battlefield);
    opponent.tapped = true;
    let mut game = v6_game(
        vec![source(PlayerRelation::Opponent), card(ELVES, "Own creature", CardType::Creature, ManaColor::Green),
            card(BOLT, "Other creature", CardType::Creature, ManaColor::Red),
            card(FOREST, "Forest", CardType::Land, ManaColor::Green)],
        vec![fixture_card(ISAMARU, A, Zone::Battlefield), sleeper, land, opponent,
            fixture_card(FOREST, B, Zone::Library)],
    );
    let choose = "dungeon_creature_untap";
    for _ in 0..50 {
        let actor = game.decision_owner().unwrap();
        if decision(&game, actor).offers.iter().any(|offer| offer.choices.iter().any(|slot| slot.id == choose)) {
            break;
        }
        let next = command(&game, actor, |action| matches!(action,
            Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers), vec![]);
        game.submit(&next).unwrap();
    }
    assert_eq!(crate::game::scheduler::turn(&game.state).step, Step::Upkeep);
    assert_eq!(game.decision_owner(), Some(A));
    let creature = stable_object(&game, ELVES);
    let foe = stable_object(&game, BOLT);
    let own_land = game.state.battlefield().find(|card| card.definition == FOREST).unwrap().reference();
    let reply = |game: &Game, object| command(game, A, |action| *action == Action::Choose,
        vec![choice(choose, vec![ChoiceValue::Target { target: Target::Object { object } }])]);
    let save = game.snapshot();
    for wrong in [foe, own_land] {
        let bad = reply(&game, wrong);
        assert!(game.submit(&bad).is_err());
        assert_eq!(game.snapshot(), save);
    }
    let mut restored = Game::restore(Arc::clone(&game.catalog), save).unwrap();
    let accepted = reply(&game, creature);
    assert_eq!(game.submit(&accepted).unwrap().events, restored.submit(&accepted).unwrap().events);
    assert_eq!(game.snapshot(), restored.snapshot());
    assert!(!game.state.object(creature).unwrap().tapped);
    assert!(game.state.object(own_land).unwrap().tapped);
    Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
}
