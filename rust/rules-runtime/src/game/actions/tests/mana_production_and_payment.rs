#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::{
    A, AbilityKind, Action, ActivationCost, ActivationSpec, ActivationTiming, Arc, B, BOLT,
    CardType, ChoiceInput, ChoiceValue, ELVES, EventKind, FOREST, Game, ISAMARU, MOUNTAIN,
    ManaColor, ManaColorDomain, ManaCost, ManaOutput, Operation, PLAINS, Zone, card, choice,
    command, decision, events, fixed_cost, fixture_card, pass, snapshot, stable_object, v6_card,
    v6_game,
};
use super::activated_effects::activation_regression_fixture;

#[test]
fn defender_mana_uses_exact_numeric_allocation_and_preserves_its_receipt() {
    use crate::game::artifacts::{
        ActivationCost, ActivationResult, ActivationSpec, ActivationTiming, ManaOutput,
        activation::{ActivationAccess, ManaColorDomain, ScalarManaAmount},
        fixture_ability, Keyword,
    };
    let mut producer = v6_card(BOLT, "Defender mana", CardType::Creature, ManaColor::Green, Some(fixed_cost(1)));
    producer.keywords = vec![Keyword::Defender];
    let spec = ActivationSpec {
        access: ActivationAccess::BattlefieldController,
        timing: ActivationTiming::Priority,
        cost: ActivationCost {
            mana: fixed_cost(0), tap_source: true, untap_source: false, sacrifice_source: false,
            exile_source: false, discard_source: false, life_payment: 0, energy_payment: 0,
            loyalty_delta: None, crew_power: None, selected_cost: None, station: None,
        },
        result: ActivationResult::Mana(ManaOutput::Scalar {
            amount: ScalarManaAmount::ControlledDefenderCombination,
            domain: ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()),
            per_unit: 1,
        }),
        spend_restriction: None,
        requirements: Default::default(),
    };
    let mut invalid = spec.clone();
    invalid.cost.tap_source = false;
    assert!(invalid.validate_for_version(None, 6).is_err());
    assert!(spec.validate_for_version(None, 5).is_err());
    let id = format!("{BOLT}:mana:front:0");
    producer.abilities.push(fixture_ability(id.clone(), AbilityKind::Activated { activation: spec }, vec![], vec![]));
    let mut defender = v6_card(ISAMARU, "Defender", CardType::Creature, ManaColor::Green, Some(fixed_cost(1)));
    defender.keywords = vec![Keyword::Defender];
    let mut cards = vec![fixture_card(BOLT, A, Zone::Battlefield), fixture_card(ISAMARU, B, Zone::Battlefield)];
    cards.extend((0..12).map(|_| fixture_card(ISAMARU, A, Zone::Battlefield)));
    let mut game = v6_game(vec![producer, defender], cards);
    let source = stable_object(&game, BOLT);
    let activates = |action: &Action| matches!(action, Action::Activate { source: object, ability }
        if *object == source && ability == &id);
    let select = |values: [u32; 5]| {
        ["storage_white", "storage_blue", "storage_black", "storage_red", "storage_green"]
            .into_iter().zip(values)
            .map(|(slot, value)| choice(slot, vec![ChoiceValue::Number { value }]))
            .collect::<Vec<_>>()
    };
    let saved = game.snapshot();
    for invalid in [[4, 3, 2, 2, 1], [4, 3, 2, 2, 3]] {
        let request = command(&game, A, activates, select(invalid));
        assert!(game.submit(&request).is_err());
        assert_eq!(game.snapshot(), saved);
    }
    let mut replay = Game::restore(Arc::clone(&game.catalog), saved).unwrap();
    let payment = command(&game, A, activates, select([4, 3, 2, 2, 2]));
    assert_eq!(game.submit(&payment).unwrap().events, replay.submit(&payment).unwrap().events);
    assert_eq!(game.snapshot(), replay.snapshot());
    assert_eq!(game.state.player(A).unwrap().mana, [4, 3, 2, 2, 2, 0]);
    assert!(game.state.object(source).unwrap().tapped);
    Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
}

#[test]
fn source_power_distribution_is_tap_free_and_zero_still_consumes_its_use() {
    use crate::game::artifacts::{
        ActivationResult,
        activation::{ActivationAccess, ScalarManaAmount},
        activation_requirements::{ActivationRequirements, ActivationUseLimit},
        fixture_ability,
    };
    for (power, proposed, expected) in [(-2, [0, 0], [0; 6]), (5, [2, 3], [0, 2, 0, 3, 0, 0])] {
        let mut producer = v6_card(BOLT, "Power mana", CardType::Creature, ManaColor::Blue, Some(fixed_cost(1)));
        producer.power = Some(power);
        let spec = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                mana: fixed_cost(0), tap_source: false, untap_source: false, sacrifice_source: false,
                exile_source: false, discard_source: false, life_payment: 0, energy_payment: 0,
                loyalty_delta: None, crew_power: None, selected_cost: None, station: None,
            },
            result: ActivationResult::Mana(ManaOutput::Scalar {
                amount: ScalarManaAmount::SourcePowerCombination,
                domain: ManaColorDomain::FixedColors(vec![ManaColor::Blue, ManaColor::Red]),
                per_unit: 1,
            }),
            spend_restriction: None,
            requirements: ActivationRequirements {
                limit: Some(ActivationUseLimit::YourTurnOnly),
                extra_limits: vec![ActivationUseLimit::OncePerTurn],
                ..Default::default()
            },
        };
        assert!(spec.validate_for_version(None, 6).is_ok());
        assert!(spec.validate_for_version(None, 5).is_err());
        let mut invalid = spec.clone();
        invalid.requirements.extra_limits.clear();
        assert!(invalid.validate_for_version(None, 6).is_err());
        let mut priced = spec.clone();
        priced.cost.mana.generic = 1;
        assert!(priced.validate_for_version(None, 6).is_err());
        let id = format!("{BOLT}:mana:front:0");
        producer.abilities.push(fixture_ability(id.clone(), AbilityKind::Activated { activation: spec }, vec![], vec![]));
        let mut game = v6_game(vec![producer], vec![fixture_card(BOLT, A, Zone::Battlefield)]);
        let source = stable_object(&game, BOLT);
        let activate = |action: &Action| matches!(action, Action::Activate { source: target, ability }
            if *target == source && ability == &id);
        let actions = decision(&game, A).offers;
        let offer = actions.iter().find(|offer| activate(&offer.action)).unwrap();
        assert_eq!(offer.choices.iter().map(|slot| slot.id.as_str()).collect::<Vec<_>>(),
            ["storage_blue", "storage_red"]);
        let choices = ["storage_blue", "storage_red"].into_iter().zip(proposed)
            .map(|(slot, value)| choice(slot, vec![ChoiceValue::Number { value }])).collect();
        let action = command(&game, A, activate, choices);
        game.submit(&action).unwrap();
        assert_eq!(game.state.player(A).unwrap().mana, expected);
        assert!(!game.state.object(source).unwrap().tapped);
        let restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        assert_eq!(game.snapshot(), restored.snapshot());
        assert!(!decision(&restored, A).offers.iter().any(|offer| activate(&offer.action)));
    }
}

#[test]
fn mana_boundary_choice_preserves_paid_source_and_replays_the_restricted_cast() {
    use crate::game::artifacts::{ManaSpendRestriction, fixture_ability};
    use crate::game::scheduler::SchedulerEvent;
    for (symbol, chosen) in [("red", ManaColor::Red), ("colorless", ManaColor::Colorless)] {
        let mut green = card(FOREST, "Restricted producer", CardType::Land, ManaColor::Green);
        green.basic = false;
        green.subtypes.clear();
        let AbilityKind::Activated { activation } = &mut green.abilities[0].kind else { unreachable!() };
        let restriction = ManaSpendRestriction::SpellTypesAny(vec![CardType::Instant]);
        activation.spend_restriction = Some(restriction.clone());
        let mut red = v6_card(ELVES, "Red keeper", CardType::Artifact, ManaColor::Colorless, Some(fixed_cost(0)));
        red.abilities.push(fixture_ability(format!("{ELVES}:retention"),
            AbilityKind::ConvertControllerManaLoss { color: ManaColor::Red }, vec![], vec![]));
        let mut clear = v6_card(ISAMARU, "Colorless keeper", CardType::Artifact, ManaColor::Colorless, Some(fixed_cost(0)));
        clear.abilities.push(fixture_ability(format!("{ISAMARU}:retention"),
            AbilityKind::ConvertControllerManaLoss { color: ManaColor::Colorless }, vec![], vec![]));
        let mut instant = v6_card(BOLT, "Eligible instant", CardType::Instant, ManaColor::Colorless, Some(fixed_cost(1)));
        instant.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
        let mut game = v6_game(vec![green, red, clear, instant], vec![
            fixture_card(FOREST, A, Zone::Battlefield), fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(ISAMARU, A, Zone::Battlefield), fixture_card(BOLT, A, Zone::Hand),
        ]);
        let source = stable_object(&game, FOREST);
        let mana = command(&game, A, |action| matches!(action, Action::Activate { source: found, .. } if *found == source), vec![]);
        game.submit(&mana).unwrap();
        let original = game.state.mana_source_lots(A).unwrap()[0].production_event.unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        let pending = game.snapshot();
        let mut restored = Game::restore(Arc::clone(&game.catalog), pending.clone()).unwrap();
        let invalid = command(&game, A, |action| *action == Action::Choose,
            vec![choice("mana_retention_color", vec![ChoiceValue::Option { id: "blue".into() }])]);
        assert!(game.submit(&invalid).is_err());
        assert_eq!(game.snapshot(), pending);
        let conversion = command(&game, A, |action| *action == Action::Choose,
            vec![choice("mana_retention_color", vec![ChoiceValue::Option { id: symbol.into() }])]);
        assert_eq!(game.submit(&conversion).unwrap().events, restored.submit(&conversion).unwrap().events);
        assert_eq!(game.snapshot(), restored.snapshot());
        let [lot] = game.state.mana_source_lots(A).unwrap() else { panic!("one preserved lot"); };
        let mut bundle = [0; 6];
        bundle[chosen.index()] = 1;
        assert_eq!(lot.bundle, bundle);
        assert_eq!(lot.restriction, Some(restriction));
        assert_eq!(lot.production_event, Some(original));
        assert_eq!(lot.source, source);
        assert!(events::journal(&game.state).iter().any(|row| matches!(&row.kind,
            EventKind::Scheduler(SchedulerEvent::ManaRecolored { seat, color, .. })
            if *seat == A && *color == chosen)));
        let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
        assert_eq!(game.submit(&cast).unwrap().events, restored.submit(&cast).unwrap().events);
        assert_eq!(game.snapshot(), restored.snapshot());
        let cast = events::journal(&game.state).iter().rev().find(|event|
            matches!(event.kind, EventKind::SpellCast { .. })).unwrap();
        assert_eq!(events::final_mana_sources(&game.state, cast.id).unwrap()[0].production_event, Some(original));
        Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    }
}

#[test]
fn paid_loyalty_choice_replays_two_mana_restricted_to_dragon_spells() {
    use crate::game::artifacts::entry::IntrinsicCounterType;
    use crate::game::artifacts::{CounterKind, EntryRule, ManaSpendRestriction, fixture_ability};
    use crate::game::artifacts::quantity::AmountExpr;

    const WALKER: &str = "83c495e4-b9e4-47fc-9202-87ba6bd15e0a";
    const DRAGON: &str = "83c495e4-b9e4-47fc-9202-87ba6bd15e0b";
    const OTHER: &str = "83c495e4-b9e4-47fc-9202-87ba6bd15e0c";
    let restriction = ManaSpendRestriction::SpellSubtypesAny(vec!["dragon".into()]);
    let mut walker = activation_regression_fixture(
        WALKER,
        CardType::Planeswalker,
        crate::game::artifacts::ActivationAccess::BattlefieldController,
        false,
        0,
        vec![],
        Operation::ChooseManaAmount {
            amount: AmountExpr::Fixed(2),
            combination: true,
            colors: [true; 5],
            restriction: Some(restriction.clone()),
        },
    );
    walker.legendary = true;
    walker.mana_cost = Some(fixed_cost(0));
    let AbilityKind::Activated { activation } = &mut walker.abilities[1].kind else {
        panic!("expected the loyalty activation");
    };
    activation.timing = ActivationTiming::Sorcery;
    activation.cost.loyalty_delta = Some(1);
    walker.abilities.push(fixture_ability(
        format!("{WALKER}:entry:loyalty"),
        AbilityKind::Entry {
            rule: EntryRule::IntrinsicCounter {
                counter: CounterKind::Loyalty,
                amount: 3,
                required_type: Some(IntrinsicCounterType::Planeswalker),
            },
        },
        vec![],
        vec![],
    ));
    let mut invalid = walker.clone();
    let AbilityKind::Activated { activation } = &mut invalid.abilities[1].kind else {
        panic!("expected the loyalty activation");
    };
    activation.cost.loyalty_delta = Some(2);
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![invalid]).is_err());

    let mut dragon = card(DRAGON, "Dragon spell", CardType::Creature, ManaColor::Red);
    dragon.subtypes = vec!["dragon".into()];
    dragon.mana_cost = Some(fixed_cost(2));
    let mut other = card(OTHER, "Other spell", CardType::Creature, ManaColor::Red);
    other.mana_cost = Some(fixed_cost(2));
    let mut game = v6_game(
        vec![walker, dragon, other],
        vec![
            fixture_card(WALKER, A, Zone::Hand),
            fixture_card(DRAGON, A, Zone::Hand),
            fixture_card(OTHER, A, Zone::Hand),
        ],
    );
    for _ in 0..8 {
        if crate::game::scheduler::turn(game.trusted_state()).step
            == crate::game::scheduler::Step::PrecombatMain
        {
            break;
        }
        let actor = game.decision_owner().unwrap();
        pass(&mut game, actor);
    }
    let cast_command = |game: &Game, source| {
        command(game, A, |action| matches!(action, Action::Cast { source: actual, .. } if *actual == source), vec![])
    };
    let walker = stable_object(&game, WALKER);
    game.submit(&cast_command(&game, walker)).unwrap();
    for seat in [A, B] {
        pass(&mut game, seat);
    }
    let walker = stable_object(&game, WALKER);
    let activate = command(
        &game, A,
        |action| matches!(action, Action::Activate { source, .. } if *source == walker),
        vec![],
    );
    game.submit(&activate).unwrap();
    assert_eq!(game.state.counter_count(walker, "loyalty").unwrap(), 4);
    for seat in [A, B] {
        pass(&mut game, seat);
    }

    let choose = |game: &Game, id: &str| {
        command(game, A, |action| *action == Action::Choose, vec![ChoiceInput {
            slot: "choose_mana_color".into(),
            values: vec![ChoiceValue::Option { id: id.into() }],
        }])
    };
    let pending = game.snapshot();
    assert!(game.submit(&choose(&game, "3R")).is_err());
    assert_eq!(game.snapshot(), pending);
    let mut restored = Game::restore(Arc::clone(&game.catalog), pending).unwrap();
    let choice = choose(&game, "1U1R");
    assert_eq!(game.submit(&choice).unwrap().events, restored.submit(&choice).unwrap().events);
    assert_eq!(game.snapshot(), restored.snapshot());
    let lots = game.state.mana_source_lots(A).unwrap();
    assert_eq!(lots.len(), 1);
    assert_eq!(lots[0].restriction.as_ref(), Some(&restriction));
    let other = stable_object(&game, OTHER);
    assert!(!decision(&game, A).offers.iter().any(|offer| {
        matches!(offer.action, Action::Cast { source, .. } if source == other)
    }));
    let dragon = stable_object(&game, DRAGON);
    let cast = cast_command(&game, dragon);
    game.submit(&cast).unwrap();
    let top = crate::game::scheduler::stack(&game.state).last().unwrap();
    assert_eq!(top.paid_cost.as_ref().unwrap().mana_spent, [0, 1, 0, 1, 0, 0]);
    assert!(game.state.mana_source_lots(A).unwrap().is_empty());
    Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
}

#[test]
fn flexible_optional_mana_payments_lock_colors_and_life_across_restore() {
    use crate::game::artifacts::{TriggerEvent, fixture_ability};
    use crate::game::artifacts::instruction::FlexibleManaPrice;
    for (cost, paid_life, split) in [
        (FlexibleManaPrice::Hybrid { colors: [ManaColor::Blue, ManaColor::Black], count: 1 }, 0, Some(1)),
        (FlexibleManaPrice::Hybrid { colors: [ManaColor::Blue, ManaColor::Black], count: 2 }, 0, Some(1)),
        (FlexibleManaPrice::ManaAndLife { mana: ManaCost { generic: 1, colored: [0; 6] }, life: 1 }, 1, None),
    ] {
        let mut source = card(ELVES, "Optional price source", CardType::Creature, ManaColor::Green);
        source.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        source.abilities.push(fixture_ability(format!("{ELVES}:arrival"),
            AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield }, vec![],
            vec![Operation::OfferFlexibleManaPayment { cost, then_body: vec![Operation::Draw { amount: 1 }] }]));
        let mut game = v6_game(vec![source,
            card(MOUNTAIN, "Island", CardType::Land, ManaColor::Blue),
            card(PLAINS, "Swamp", CardType::Land, ManaColor::Black),
            card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        ], vec![
            fixture_card(ELVES, A, Zone::Hand), fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(PLAINS, A, Zone::Battlefield), fixture_card(FOREST, A, Zone::Library),
        ]);
        let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
        game.submit(&cast).unwrap();
        for _ in 0..2 {
            pass(&mut game, A);
            pass(&mut game, B);
        }
        let reply = |game: &Game, answer, split| {
            let mut choices = vec![choice("resolution_payment", vec![ChoiceValue::Option { id: String::from(answer) }])];
            if let Some(value) = split {
                choices.push(choice("hybrid_blue_amount", vec![ChoiceValue::Number { value }]));
            }
            command(game, A, |action| *action == Action::Choose, choices)
        };
        let mut paid = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let forbidden = reply(&paid, "pay", Some(3));
        let before = snapshot(&paid);
        assert!(paid.submit(&forbidden).is_err());
        assert_eq!(snapshot(&paid), before);
        let yes = reply(&paid, "pay", split);
        paid.submit(&yes).unwrap();
        assert_eq!(paid.state.objects_in(A, Zone::Hand).len(), 1);
        assert_eq!(paid.state.player(A).unwrap().life, 40 - paid_life);
        let no = reply(&game, "decline", None);
        game.submit(&no).unwrap();
        assert_eq!(game.state.objects_in(A, Zone::Hand).len(), 0);
        assert_eq!(game.state.player(A).unwrap().life, 40);
    }
}
