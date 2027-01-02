#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;
use crate::game::artifacts::{Keyword, fixture_ability, quantity::PublicCondition};
use crate::game::combat::declaration_slot_id;

#[test]
fn self_attack_counters_use_current_power_after_base_setting_and_replay() {
    use crate::game::artifacts::{TriggerEvent, fixture_catalog_v6};
    use crate::game::layers::Modifier;

    let mut attacker = card(ELVES, "Self-attack counter source", CardType::Creature, ManaColor::Green);
    attacker.keywords = vec![Keyword::Haste];
    attacker.abilities.push(fixture_ability(format!("{ELVES}:power-counters"),
        AbilityKind::Triggered { event: TriggerEvent::SelfAttacked }, vec![],
        vec![Operation::CounterControlledCreaturesByPowerAboveBase]));
    let mut wrong_event = attacker.clone();
    wrong_event.abilities[1].kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
    assert!(fixture_catalog_v6(vec![wrong_event]).is_err());

    let mut set_base = card(COUNTERSPELL, "Set creature power", CardType::Instant, ManaColor::Blue);
    set_base.abilities[0].targets = vec![TargetRequirement::Creature];
    set_base.abilities[0].instructions = vec![Operation::ModifyTargetCharacteristics {
        target: 0, until_controller_next_turn: false, derived_base: None, persistent: false,
        base_power: Some(8), base_toughness: Some(8), card_types: None, colors: None, subtypes: None,
        keywords: vec![], retain_types: false, retain_creature_subtypes: false, remove_all_abilities: false,
    }];
    let mut pump = card(BOLT, "Raise creature power", CardType::Instant, ManaColor::Red);
    pump.abilities[0].targets = vec![TargetRequirement::Creature];
    pump.abilities[0].instructions = vec![Operation::ModifyTarget {
        target: 0, condition: None, modifier: Modifier { power: 3, ..Default::default() },
    }];
    let ally_id = "0958f927-ba75-4117-9c54-af425897cc67";
    let ally = card(ally_id, "Other creature", CardType::Creature, ManaColor::Green);
    let mut game = v6_game(vec![attacker, ally, set_base, pump,
        card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        card(PLAINS, "Island", CardType::Land, ManaColor::Blue)],
        vec![fixture_card(ELVES, A, Zone::Battlefield), fixture_card(ally_id, A, Zone::Battlefield),
             fixture_card(BOLT, A, Zone::Hand), fixture_card(COUNTERSPELL, A, Zone::Hand),
             fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(PLAINS, A, Zone::Battlefield)]);
    let attacking = stable_object(&game, ELVES);
    let other = stable_object(&game, ally_id);
    for (spell, subject) in [(COUNTERSPELL, attacking), (BOLT, other)] {
        let source = stable_object(&game, spell);
        let cast = command(&game, A,
            |action| matches!(action, Action::Cast { source: actual, .. } if *actual == source),
            vec![target(Target::Object { object: subject })]);
        game.submit(&cast).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
    }
    for _ in 0..36 {
        let actor = game.decision_owner().unwrap();
        if decision(&game, actor).offers.iter().any(|offer| offer.action == Action::DeclareAttackers) {
            break;
        }
        pass(&mut game, actor);
    }
    let attack = command(&game, A, |action| *action == Action::DeclareAttackers,
        vec![choice(&declaration_slot_id(attacking),
            vec![ChoiceValue::Target { target: Target::Player { seat: B } }])]);
    game.submit(&attack).unwrap();
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for seat in [A, B] {
        assert_eq!(pass(&mut game, seat).events, pass(&mut restored, seat).events);
    }
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert!(!game.state.object(attacking).unwrap().counters.contains_key("+1/+1"));
    assert_eq!(game.state.object(other).unwrap().counters.get("+1/+1"), Some(&3));
}

#[test]
fn exact_two_attackers_open_the_paid_draw_after_committed_combat() {
    const SOURCE: &str = "0958f927-ba75-4117-9c54-af425897cc66";
    let mut source = card(SOURCE, "Attack history land", CardType::Land, ManaColor::White);
    source.basic = false;
    source.legendary = true;
    source.subtypes.clear();
    let mut activation = ActivationSpec::from_v1(ManaColor::White);
    activation.result = ActivationResult::Stack;
    activation.timing = ActivationTiming::Priority;
    activation.cost.mana.generic = 1;
    activation.cost.mana.colored[ManaColor::White.index()] = 1;
    activation.requirements.condition = Some(PublicCondition::ControllerAttackedWithTwoDistinctCreatures);
    let draw = format!("{SOURCE}:draw");
    source.abilities.push(fixture_ability(draw.clone(), AbilityKind::Activated { activation },
        vec![], vec![Operation::Draw { amount: 1 }]));
    let mut creature = card(ELVES, "Hasty attacker", CardType::Creature, ManaColor::Green);
    creature.keywords = vec![Keyword::Haste];

    for count in [1, 2] {
        let mut fixtures = vec![fixture_card(SOURCE, A, Zone::Battlefield),
            fixture_card(PLAINS, A, Zone::Battlefield), fixture_card(PLAINS, A, Zone::Battlefield),
            fixture_card(PLAINS, A, Zone::Library)];
        fixtures.extend((0..count).map(|_| fixture_card(ELVES, A, Zone::Battlefield)));
        let mut game = v6_game(vec![source.clone(), creature.clone(),
            card(PLAINS, "Plains", CardType::Land, ManaColor::White)], fixtures);
        let draw_offer = |action: &Action| matches!(action, Action::Activate { ability, .. } if ability == &draw);
        assert!(!decision(&game, A).offers.iter().any(|offer| draw_offer(&offer.action)));
        for _ in 0..36 {
            let actor = game.decision_owner().unwrap();
            if decision(&game, actor).offers.iter().any(|offer| offer.action == Action::DeclareAttackers) {
                break;
            }
            pass(&mut game, actor);
        }
        let attackers = game.state.battlefield().filter(|permanent| permanent.definition == ELVES)
            .map(|permanent| choice(&declaration_slot_id(permanent.reference()),
                vec![ChoiceValue::Target { target: Target::Player { seat: B } }]))
            .collect();
        let attack = command(&game, A, |action| *action == Action::DeclareAttackers, attackers);
        game.submit(&attack).unwrap();

        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let offered = decision(&restored,A).offers.iter().any(|offer| draw_offer(&offer.action));
        assert_eq!(offered, count == 2);
        if offered {
            let prior_hand = restored.state.objects_in(A, Zone::Hand).len();
            let payment = command(&restored, A, draw_offer, vec![]);
            restored.submit(&payment).unwrap();
            let land = stable_object(&restored, SOURCE);
            assert!(restored.state.object(land).unwrap().tapped);
            let paid = crate::game::scheduler::stack(&restored.state).last().unwrap().paid_cost.as_ref().unwrap();
            assert_eq!(paid.mana_spent.iter().sum::<u32>(), 2);
            pass(&mut restored, A);
            pass(&mut restored, B);
            assert_eq!(restored.state.objects_in(A, Zone::Hand).len(), prior_hand + 1);
        }
    }
}

#[test]
fn self_attack_reads_both_axes_of_other_controlled_creatures_after_restore() {
    use crate::game::artifacts::{ControllerRelation, TriggerEvent, fixture_catalog_v6};
    use crate::game::artifacts::quantity::{AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction};
    use crate::game::events::{AttackSubject, BlockSubject, Cardinality, SourceRoster, Subscription, Timing};

    let query = QueryQuantity {
        domain: QueryDomain::Battlefield, reduction: QueryReduction::MaximumPowerOrToughness,
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature], exclude_source: true, ..Default::default()
        },
    };
    let build_source = |query| {
        let mut source = card(ELVES, "Attack and block source", CardType::Creature, ManaColor::Green);
        source.keywords = vec![Keyword::Haste];
        source.power = Some(12);
        let amount = AmountExpr::PublicQuery { quantity: query, read: ObjectRead::Current };
        let sub = |timing| Subscription { source: SourceRoster::Battlefield,
            cardinality: Cardinality::EachMember, intervening: None, limit: None, timing };
        source.abilities.push(fixture_ability(format!("{ELVES}:attack"),
            AbilityKind::Triggered { event: TriggerEvent::Subscriptions(vec![
                sub(Timing::Attack { subject: AttackSubject::Source }),
                sub(Timing::Block { subject: BlockSubject::Source }),
            ]) }, vec![],
            vec![Operation::ModifySourceDynamic { power: amount.clone(), toughness: amount, keywords: vec![] }]));
        source
    };
    let mut invalid = query.clone();
    invalid.predicate.exclude_source = false;
    assert!(fixture_catalog_v6(vec![build_source(invalid)]).is_err());

    let mut tall = card(ISAMARU, "Tough allied creature", CardType::Creature, ManaColor::White);
    tall.power = Some(1);
    tall.toughness = Some(5);
    let mut foe = card(BOLT, "Stronger opposing creature", CardType::Creature, ManaColor::Red);
    foe.power = Some(10);
    foe.toughness = Some(10);
    for with_ally in [true, false] {
        let mut cards = vec![fixture_card(ELVES, A, Zone::Battlefield), fixture_card(BOLT, B, Zone::Battlefield)];
        if with_ally {
            cards.push(fixture_card(ISAMARU, A, Zone::Battlefield));
        }
        let mut game = v6_game(vec![build_source(query.clone()), tall.clone(), foe.clone()], cards);
        let source = stable_object(&game, ELVES);
        for _ in 0..36 {
            let actor = game.decision_owner().unwrap();
            if decision(&game, actor).offers.iter().any(|offer| offer.action == Action::DeclareAttackers) {
                break;
            }
            pass(&mut game, actor);
        }
        let attack = command(&game, A, |action| *action == Action::DeclareAttackers,
            vec![choice(&declaration_slot_id(source), vec![ChoiceValue::Target { target: Target::Player { seat: B } }])]);
        game.submit(&attack).unwrap();
        assert_eq!(crate::game::scheduler::stack(&game.state).len(), 1);
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut game, A);
        pass(&mut restored, A);
        assert_eq!(pass(&mut game, B).events, pass(&mut restored, B).events);
        let facts = current_characteristics(&restored.state, &restored.catalog, source).unwrap().unwrap();
        let delta = if with_ally { 5 } else { 0 };
        assert_eq!((facts.power, facts.toughness), (Some(12 + delta), Some(2 + delta)));
    }
}


#[test]
fn case_attack_threshold_uses_the_committed_declaration_and_replays() {
    use crate::game::artifacts::{TriggerEvent, fixture_ability, trigger::PlayerRelation};
    use crate::game::events::{
        Cardinality, CaseSolveCondition, InterveningCondition, SourceRoster, StepPlayer,
        Subscription, Timing,
    };
    use crate::game::scheduler::{Step, turn};

    for attacking in [2, 3] {
        let mut case = card(BOLT, "Attack threshold Case", CardType::Enchantment, ManaColor::Red);
        case.subtypes = vec!["case".into()];
        case.abilities.push(fixture_ability(
            format!("{BOLT}:solve"),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                timing: Timing::Step {
                    step: Step::End, player: StepPlayer::Controller(PlayerRelation::Controller),
                    only_first_postcombat_main: false,
                },
                source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                limit: None, intervening: Some(InterveningCondition::ToSolveCase {
                    condition: CaseSolveCondition::DistinctCreaturesAttacked { minimum: 3 },
                }),
            }) },
            vec![], vec![Operation::SolveCase],
        ));
        let mut game = v6_game(
            vec![case, card(ELVES, "Attacker", CardType::Creature, ManaColor::Green)],
            std::iter::once(fixture_card(BOLT, A, Zone::Battlefield))
                .chain((0..3).map(|_| fixture_card(ELVES, A, Zone::Battlefield))).collect(),
        );
        for _ in 0..32 {
            let actor = game.decision_owner().unwrap();
            if decision(&game, actor).offers.iter().any(|offer| offer.action == Action::DeclareAttackers) {
                break;
            }
            pass(&mut game, actor);
        }
        let attacks = game.state.battlefield().filter(|card| card.definition == ELVES).take(attacking)
            .map(|card| choice(&declaration_slot_id(card.reference()),
                vec![ChoiceValue::Target { target: Target::Player { seat: B } }]))
            .collect();
        let declaration = command(&game, A, |action| *action == Action::DeclareAttackers, attacks);
        game.submit(&declaration).unwrap();
        let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let source = stable_object(&game, BOLT);
        for current in [&mut game, &mut replay] {
            for _ in 0..32 {
                if turn(&current.state).step == Step::End { break; }
                let actor = current.decision_owner().unwrap();
                let next = command(current, actor, |action| matches!(action,
                    Action::Pass | Action::DeclareBlockers), vec![]);
                current.submit(&next).unwrap();
            }
            assert_eq!(turn(&current.state).step, Step::End);
            let waiting = crate::game::scheduler::stack(&current.state);
            assert_eq!(waiting.len(), usize::from(attacking == 3));
            if attacking == 3 {
                pass(current, A);
                pass(current, B);
            }
            assert_eq!(current.state.object(source).unwrap().permanent_statuses().case_solved, attacking == 3);
        }
        assert_eq!(game.snapshot(), replay.snapshot());
    }
}
