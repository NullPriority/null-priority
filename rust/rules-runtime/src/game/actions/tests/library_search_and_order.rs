#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::{
    A, AbilityKind, Action, ActivationCost, ActivationResult, ActivationSpec, ActivationTiming,
    Arc, B, BOLT, CardType, ChoiceValue, ELVES, EventKind, FOREST, Fixture, FixturePlayer, Game,
    GameConfig, ISAMARU, ManaColor, ObjectPredicate, Operation, PLAINS, Target, TargetRequirement,
    Viewer, Zone, card, choice, command, decision, fixed_cost, fixture_card, pass, snapshot,
    stable_object, v6_card, v6_game,
};
use super::activated_effects::activation_regression_fixture;

#[test]
fn printed_paid_lookup_restores_its_private_low_mana_value_choices() {
    use crate::game::artifacts::{ActivationAccess, LibraryInstruction, LibraryRestDestination, LibrarySelection};
    use crate::game::artifacts::object_predicate::ManaValueFilter;
    use crate::game::scheduler::replies::SELECTION_CARDS;
    const LARGE: &str = "40000000-0000-4000-8000-000000000228";
    for choose_creature in [false, true] {
        let body = Operation::Library { instruction: LibraryInstruction::Selection {
            selection: LibrarySelection::TopFilteredToHandAndRest {
                look_count: 4, minimum: 0, maximum: 1,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Library], types_all: vec![CardType::Creature],
                    mana_value: Some(ManaValueFilter::AtMost(3)), ..ObjectPredicate::default()
                },
                rest: LibraryRestDestination::Bottom, random_remainder: true,
                selected_reveal: true, public_reveal: false,
            },
        }};
        let mut source = activation_regression_fixture(
            ISAMARU, CardType::Creature, ActivationAccess::BattlefieldController, false, 3, vec![], body,
        );
        let AbilityKind::Activated { activation } = &mut source.abilities[1].kind else { unreachable!() };
        activation.cost.mana.colored[ManaColor::White.index()] = 1;
        let mut large = card(LARGE, "Above the threshold", CardType::Creature, ManaColor::Green);
        large.mana_cost.as_mut().unwrap().generic = 3;
        let mut cards = vec![fixture_card(ISAMARU, A, Zone::Battlefield),
            fixture_card(ELVES, A, Zone::Library), fixture_card(LARGE, A, Zone::Library),
            fixture_card(FOREST, A, Zone::Library)];
        cards.extend((0..4).map(|_| fixture_card(PLAINS, A, Zone::Battlefield)));
        let mut game = v6_game(vec![source, large, card(ELVES, "Eligible creature", CardType::Creature, ManaColor::Green),
            card(PLAINS, "Plains", CardType::Land, ManaColor::White),
            card(FOREST, "Forest", CardType::Land, ManaColor::Green)], cards);
        let source = stable_object(&game, ISAMARU);
        let high = stable_object(&game, LARGE);
        let low = stable_object(&game, ELVES);
        let activate = command(&game, A, |action| matches!(action,
            Action::Activate { source: actual, .. } if *actual == source), vec![]);
        game.submit(&activate).unwrap();
        let paid = crate::game::scheduler::stack(&game.state).last().unwrap().paid_cost.as_ref().unwrap();
        assert_eq!(paid.mana_spent[ManaColor::White.index()], 4);
        pass(&mut game, A);
        pass(&mut game, B);
        let choose = |action: &Action| *action == Action::Choose;
        let issued = decision(&game, A).offers.into_iter().find(|offer| choose(&offer.action)).unwrap();
        assert_eq!(issued.choices[0].id, SELECTION_CARDS);
        let target = |object| ChoiceValue::Target { target: Target::Object { object } };
        assert_eq!(issued.choices[0].options, vec![target(low)]);
        assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
        let forged = command(&game, A, choose, vec![choice(SELECTION_CARDS, vec![target(high)])]);
        let before = game.snapshot();
        assert!(game.submit(&forged).is_err());
        assert_eq!(game.snapshot(), before);
        let mut restored = Game::restore(Arc::clone(&game.catalog), before).unwrap();
        let selection = choose_creature.then_some(choice(SELECTION_CARDS, vec![target(low)]));
        let reply = command(&game, A, choose, selection.into_iter().collect());
        assert_eq!(game.submit(&reply).unwrap().events, restored.submit(&reply).unwrap().events);
        assert_eq!(game.state.card(high.id).unwrap().zone, Zone::Library);
        assert_eq!(game.state.card(low.id).unwrap().zone, if choose_creature { Zone::Hand } else { Zone::Library });
        assert_eq!(game.snapshot(), restored.snapshot());
    }
}

#[test]
fn artifact_scaled_private_window_commits_ordered_remainder_after_restore() {
    use crate::game::artifacts::{ActivationAccess, ControllerRelation, LibraryInstruction, LibraryRestDestination};
    use crate::game::artifacts::library::{LibrarySelectionMax, RemainderOrder,
        VariableSelectedDestination, VariableSelectionPolicy};
    use crate::game::artifacts::quantity::{AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction};
    use np_rules_scheduler_core::scheduler::replies::{LIBRARY_BOTTOM_ORDER, SELECTION_CARDS};
    const ISLAND: &str = "40000000-0000-4000-8000-000000000246";
    const DRIVER: &str = "40000000-0000-4000-8000-000000000247";
    let operation = Operation::Library { instruction: LibraryInstruction::VariableSelection {
        look_count: AmountExpr::PublicQuery { read: ObjectRead::Current, quantity: QueryQuantity {
            domain: QueryDomain::Battlefield, reduction: QueryReduction::MaximumManaValue,
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield], types_all: vec![CardType::Artifact],
                controller: ControllerRelation::ContextController, ..ObjectPredicate::default() }
        }},
        minimum: 0, maximum: LibrarySelectionMax::Fixed(1),
        predicate_groups: vec![vec![ObjectPredicate { zones: vec![Zone::Library],
            types_all: vec![CardType::Artifact], ..ObjectPredicate::default() }]],
        selection_policy: VariableSelectionPolicy::UpToMatching,
        selected_destination: VariableSelectedDestination::Battlefield,
        entry_tapped: false, public_reveal: false, selected_reveal: false,
        remainder_destination: LibraryRestDestination::Bottom, remainder_order: RemainderOrder::ControllerChosen,
    }};
    let mut source = activation_regression_fixture(ISAMARU, CardType::Creature,
        ActivationAccess::BattlefieldController, true, 3, vec![], operation.clone());
    let AbilityKind::Activated { activation } = &mut source.abilities[1].kind else { unreachable!() };
    activation.cost.mana.colored[ManaColor::Blue.index()] = 1;
    let mut without_tap = source.clone();
    let AbilityKind::Activated { activation } = &mut without_tap.abilities[1].kind else { unreachable!() };
    activation.cost.tap_source = false;
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![without_tap]).is_err());
    let mut fixed_window = source.clone();
    let Operation::Library { instruction: LibraryInstruction::VariableSelection { look_count, .. } } =
        &mut fixed_window.abilities[1].instructions[0] else { unreachable!() };
    *look_count = AmountExpr::Fixed(3);
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![fixed_window]).is_err());

    let mut driver = card(DRIVER, "Look-window artifact", CardType::Artifact, ManaColor::Green);
    driver.mana_cost.as_mut().unwrap().generic = 2;
    let mut cards = vec![fixture_card(ISAMARU, A, Zone::Battlefield), fixture_card(DRIVER, A, Zone::Battlefield),
        fixture_card(ELVES, A, Zone::Library), fixture_card(BOLT, A, Zone::Library),
        fixture_card(FOREST, A, Zone::Library)];
    cards.extend((0..4).map(|_| fixture_card(ISLAND, A, Zone::Battlefield)));
    let mut game = v6_game(vec![source, driver, card(ELVES, "Unselected creature", CardType::Creature, ManaColor::Green),
        card(BOLT, "Selected artifact", CardType::Artifact, ManaColor::Green),
        card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        card(ISLAND, "Island", CardType::Land, ManaColor::Blue)], cards);
    let source = stable_object(&game, ISAMARU);
    let wanted = stable_object(&game, BOLT);
    let creature = stable_object(&game, ELVES);
    let land = stable_object(&game, FOREST);
    let order = command(&game, A, |action| matches!(action, Action::Activate { source: actual, .. } if *actual == source), vec![]);
    game.submit(&order).unwrap();
    assert!(game.state.object(source).unwrap().tapped);
    let paid = crate::game::scheduler::stack(&game.state)[0].paid_cost.as_ref().unwrap();
    assert_eq!(paid.mana_spent[ManaColor::Blue.index()], 4);
    for seat in [A, B] { pass(&mut game, seat); }
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
    let choose = |action: &Action| *action == Action::Choose;
    let pick = |object| ChoiceValue::Target { target: Target::Object { object } };
    let wrong = command(&game, A, choose, vec![choice(SELECTION_CARDS, vec![pick(creature)]),
        choice(LIBRARY_BOTTOM_ORDER, vec![pick(land), pick(wanted)])]);
    let before = game.snapshot();
    assert!(game.submit(&wrong).is_err());
    assert_eq!(game.snapshot(), before);
    let mut restored = Game::restore(Arc::clone(&game.catalog), before).unwrap();
    let correct = command(&game, A, choose, vec![choice(SELECTION_CARDS, vec![pick(wanted)]),
        choice(LIBRARY_BOTTOM_ORDER, vec![pick(land), pick(creature)])]);
    assert_eq!(game.submit(&correct).unwrap().events, restored.submit(&correct).unwrap().events);
    assert_eq!(game.state.card(wanted.id).unwrap().zone, Zone::Battlefield);
    assert_eq!(game.state.card(land.id).unwrap().zone, Zone::Library);
    assert_eq!(game.state.card(creature.id).unwrap().zone, Zone::Library);
    assert_eq!(game.snapshot(), restored.snapshot());
}

#[test]
fn legendary_permanent_search_holds_the_exclusive_power_ceiling_across_restore() {
    use crate::game::artifacts::{
        ActivationAccess, LibraryInstruction, LibrarySearchRule, fixture_ability, fixture_catalog_v6,
    };

    const SOURCE: &str = "46000000-0000-4000-8000-0000000005d3";
    const BELOW: &str = "46000000-0000-4000-8000-0000000005d4";
    const EQUAL: &str = "46000000-0000-4000-8000-0000000005d5";
    const REMOVAL: &str = "46000000-0000-4000-8000-0000000005d6";
    let mut source = card(SOURCE, "Legendary search source", CardType::Creature, ManaColor::Green);
    source.power = Some(3);
    source.legendary = true;
    let ability = format!("{SOURCE}:ability:ab1");
    source.abilities.push(fixture_ability(ability.clone(), AbilityKind::Activated {
        activation: ActivationSpec {
            access: ActivationAccess::BattlefieldController, timing: ActivationTiming::Priority,
            cost: ActivationCost {
                mana: fixed_cost(1), tap_source: false, sacrifice_source: false, untap_source: false,
                exile_source: false, discard_source: false, life_payment: 0, energy_payment: 0,
                loyalty_delta: None, crew_power: None, selected_cost: None, station: None,
            },
            result: ActivationResult::Stack, spend_restriction: None, requirements: Default::default(),
        },
    }, vec![], vec![Operation::Library { instruction: LibraryInstruction::Selection {
        selection: LibrarySearchRule::LegendaryPermanentBelowSourcePower.selection(),
    }}]));
    let mut below = v6_card(BELOW, "Below bound", CardType::Creature, ManaColor::Green, Some(fixed_cost(2)));
    below.legendary = true;
    let mut equal = v6_card(EQUAL, "Equal to bound", CardType::Creature, ManaColor::Green, Some(fixed_cost(3)));
    equal.legendary = true;
    let mut removal = v6_card(REMOVAL, "Remove source", CardType::Instant, ManaColor::Black, Some(fixed_cost(0)));
    removal.abilities[0].targets = vec![TargetRequirement::Creature];
    removal.abilities[0].instructions = vec![Operation::Destroy { target: 0 }];
    let catalog = Arc::new(fixture_catalog_v6(vec![
        source, below, equal, removal,
        card(ELVES, "Nonlegendary creature", CardType::Creature, ManaColor::Green),
        card(FOREST, "Forest", CardType::Land, ManaColor::Green),
    ]).unwrap());
    let mut game = Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
        game_id: "legendary-permanent-source-power-search".into(), seed: 29, first_player: A,
        config: GameConfig::default(),
        players: [A, B].into_iter().map(|seat| FixturePlayer {
            label: format!("Seat {}", seat.0), life: 40,
        }).collect(),
        cards: vec![
            fixture_card(SOURCE, A, Zone::Battlefield), fixture_card(FOREST, A, Zone::Battlefield),
            fixture_card(BELOW, A, Zone::Library), fixture_card(EQUAL, A, Zone::Library),
            fixture_card(ELVES, A, Zone::Library), fixture_card(REMOVAL, B, Zone::Hand),
        ],
    }).unwrap();
    let forest = stable_object(&game, FOREST);
    let fund = command(&game, A, |action| matches!(action, Action::Activate { source, .. }
        if *source == forest), vec![]);
    game.submit(&fund).unwrap();
    let activate = command(&game, A, |action| matches!(action, Action::Activate { ability: id, .. }
        if id == &ability), vec![]);
    game.submit(&activate).unwrap();
    assert_eq!(game.state.player(A).unwrap().mana, [0; 6]);
    pass(&mut game, A);
    let source = stable_object(&game, SOURCE);
    let target = |object| ChoiceValue::Target { target: Target::Object { object } };
    let cast = command(&game, B, |action| matches!(action, Action::Cast { .. }),
        vec![choice("target_0", vec![target(source)])]);
    game.submit(&cast).unwrap();
    pass(&mut game, B);
    pass(&mut game, A);
    assert_eq!(game.state.card(source.id).unwrap().zone, Zone::Graveyard);
    let mut game = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let offer = |action: &Action| *action == Action::Choose;
    let found = stable_object(&game, BELOW);
    let slot = decision(&game, A).offers.into_iter().find(|candidate| offer(&candidate.action))
        .unwrap().choices.remove(0);
    assert_eq!((slot.min, slot.max), (0, 1));
    assert_eq!(slot.options, [target(found)]);
    let mut restored = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
    for invalid in [EQUAL, ELVES] {
        let reject = command(&restored, A, offer, vec![choice(&slot.id, vec![target(stable_object(&restored, invalid))])]);
        assert!(restored.submit(&reject).is_err());
        assert_eq!(snapshot(&restored), snapshot(&game));
    }
    let choose = command(&restored, A, offer, vec![choice(&slot.id, vec![target(found)])]);
    let resolved = restored.submit(&choose).unwrap();
    let card = restored.state.card(found.id).unwrap();
    assert_eq!(card.zone, Zone::Battlefield);
    assert!(!card.tapped);
    assert!(resolved.events.iter().any(|row| matches!(row.kind, EventKind::LibraryAction {
        actor: A, owner: A, action: crate::game::events::LibraryActionKind::Search {
            searched: true, moved: 1, shuffled: true,
        },
    })));
}
