#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;
use crate::game::artifacts::instruction::TokenCopyBatchSubjects;
use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use crate::game::state::ObjectKind;

const LEGION: &str = "690bd111-5b32-4156-b650-9afad3d6ef3d";
const HATE: &str = "2db23ceb-448b-45d6-a931-d72e8ccdb541";
const FINALE: &str = "68273453-1059-4eab-8c27-5d96f998f3b1";

fn batch_spell(id: &str, name: &str, subjects: TokenCopyBatchSubjects) -> CardDefinition {
    let mut printed = card(id, name, CardType::Sorcery, ManaColor::Red);
    printed.abilities[0].instructions = vec![Operation::CreateTokenCopyBatch { subjects }];
    if let Some(group) = subjects.announced_group() {
        printed.abilities[0].target_groups.push(group);
    } else {
        printed.abilities[0].targets = vec![TargetRequirement::Player];
    }
    printed
}

#[test]
fn paid_x_control_and_copy_share_one_announced_creature_through_restore() {
    use crate::game::artifacts::fixture_catalog_v6;
    use crate::game::artifacts::instruction_path::EffectCondition;
    const SPELL: &str = "48000000-0000-4000-8000-000000000001";
    let (requirement, operation) = Operation::announced_x_creature_control_copy();
    let mut spell = card(SPELL, "Control and Copy", CardType::Sorcery, ManaColor::Blue);
    spell.mana_cost = Some(fixed_cost(0));
    spell.abilities[0].targets = vec![requirement];
    spell.abilities[0].instructions = vec![operation];
    spell.abilities[0].costs = Some(CostSpec { x_units: 1, ..Default::default() });

    let mut wrong_threshold = spell.clone();
    let Operation::Sequence { body } = &mut wrong_threshold.abilities[0].instructions[0] else {
        unreachable!();
    };
    let Operation::Conditional { condition, .. } = &mut body[1] else { unreachable!(); };
    *condition = EffectCondition::AnnouncedXAtLeast { minimum: 4 };
    assert!(fixture_catalog_v6(vec![wrong_threshold]).is_err());

    let mut regular = card(ISAMARU, "Eligible Creature", CardType::Creature, ManaColor::White);
    regular.mana_cost = Some(fixed_cost(1));
    regular.legendary = false;
    let mut expensive = card(ELVES, "Expensive Creature", CardType::Creature, ManaColor::Green);
    expensive.mana_cost = Some(fixed_cost(6));
    for (x, token_count) in [(4, 0), (5, 1)] {
        let mut cards = vec![
            fixture_card(SPELL, A, Zone::Hand),
            fixture_card(ISAMARU, B, Zone::Battlefield),
            fixture_card(ELVES, B, Zone::Battlefield),
        ];
        cards.extend((0..6).map(|_| fixture_card(PLAINS, A, Zone::Battlefield)));
        let mut game = v6_game(vec![
            spell.clone(), regular.clone(), expensive.clone(),
            card(PLAINS, "Plains", CardType::Land, ManaColor::White),
        ], cards);
        let bearer = stable_object(&game, ISAMARU);
        let costly = stable_object(&game, ELVES);
        let cast = |game: &Game, object| command(game, A, |action| matches!(action, Action::Cast { .. }), vec![
            choice("x", vec![ChoiceValue::Number { value: x }]),
            target(Target::Object { object }),
        ]);
        let before = game.snapshot();
        assert!(game.submit(&cast(&game, costly)).is_err());
        assert_eq!(game.snapshot(), before);
        game.submit(&cast(&game, bearer)).unwrap();
        let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        for seat in [A, B] {
            let pass = command(&game, seat, |action| *action == Action::Pass, vec![]);
            assert_eq!(game.submit(&pass).unwrap().events, replay.submit(&pass).unwrap().events);
        }
        assert_eq!(game.snapshot(), replay.snapshot());
        assert_eq!(game.state.object(bearer).unwrap().controller, A);
        assert_eq!(game.state.object(costly).unwrap().controller, B);
        assert_eq!(game.state.battlefield().filter(|card| card.kind == ObjectKind::Token && card.controller == A).count(), token_count);
    }
}

#[test]
fn paid_x_damage_cohorts_keep_controller_color_and_life_results_through_restore() {
    use crate::game::artifacts::{fixture_catalog_v6, instruction::CreatureDamageCohort};
    const OWN: &str = "7b000000-0000-4000-8000-000000000002";
    let creature = |id, name, color| {
        let mut definition = card(id, name, CardType::Creature, color);
        definition.power = Some(2);
        definition.toughness = Some(6);
        definition.legendary = false;
        definition
    };
    for (cohort, marks, life) in [
        (CreatureDamageCohort::SameControllerForOne, [2, 1, 0], 40),
        (CreatureDamageCohort::SharesColorWithLifeGain, [2, 0, 2], 44),
    ] {
        let mut spell = card(BOLT, "Cohort Damage", CardType::Sorcery, ManaColor::Red);
        spell.mana_cost = Some(fixed_cost(0));
        spell.abilities[0].targets = vec![TargetRequirement::Creature];
        spell.abilities[0].costs = Some(CostSpec { x_units: 1, ..Default::default() });
        let damage = Operation::AnnouncedXCreatureCohortDamage { cohort };
        let mut wrong = spell.clone();
        wrong.abilities[0].targets = vec![TargetRequirement::AnyTarget];
        wrong.abilities[0].instructions = vec![damage.clone()];
        assert!(fixture_catalog_v6(vec![wrong]).is_err());
        spell.abilities[0].instructions = if cohort == CreatureDamageCohort::SameControllerForOne {
            vec![Operation::ProhibitPreventionUntilEndOfTurn, damage]
        } else {
            vec![damage]
        };
        let mut game = v6_game(vec![
            spell, creature(ELVES, "Red Target", ManaColor::Red), creature(ISAMARU, "Green Ally", ManaColor::Green),
            creature(OWN, "Red Other", ManaColor::Red), card(PLAINS, "Plains", CardType::Land, ManaColor::White),
        ], vec![
            fixture_card(BOLT, A, Zone::Hand), fixture_card(ELVES, B, Zone::Battlefield),
            fixture_card(ISAMARU, B, Zone::Battlefield), fixture_card(OWN, A, Zone::Battlefield),
            fixture_card(PLAINS, A, Zone::Battlefield), fixture_card(PLAINS, A, Zone::Battlefield),
        ]);
        let [chosen, ally, other] = [ELVES, ISAMARU, OWN].map(|id| stable_object(&game, id));
        let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![
            choice("x", vec![ChoiceValue::Number { value: 2 }]),
            target(Target::Object { object: chosen }),
        ]);
        game.submit(&cast).unwrap();
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        for seat in [A, B] {
            let reply = command(&game, seat, |action| *action == Action::Pass, vec![]);
            assert_eq!(game.submit(&reply).unwrap().events, restored.submit(&reply).unwrap().events);
        }
        assert_eq!(game.snapshot(), restored.snapshot());
        assert_eq!([chosen, ally, other].map(|object| game.state.object(object).unwrap().marked_damage), marks);
        assert_eq!(game.state.player(A).unwrap().life, life);
    }
}

#[test]
fn paid_twice_x_doubling_resolves_each_signed_power_change_and_restores() {
    use crate::game::artifacts::fixture_catalog_v6;
    for (power, expected) in [(2, 8), (-2, -8), (0, 0)] {
        let mut spell = card(BOLT, "Repeated Power Doubling", CardType::Sorcery, ManaColor::Green);
        spell.mana_cost = Some(fixed_cost(0));
        spell.abilities[0].targets = vec![TargetRequirement::Creature];
        spell.abilities[0].costs = Some(CostSpec { x_units: 2, ..Default::default() });
        spell.abilities[0].instructions = vec![Operation::DoubleTargetPowerAnnouncedX];
        let mut wrong = spell.clone();
        wrong.abilities[0].costs.as_mut().unwrap().x_units = 1;
        assert!(fixture_catalog_v6(vec![wrong]).is_err());
        let mut body = card(ELVES, "Creature with signed power", CardType::Creature, ManaColor::Green);
        body.power = Some(power);
        body.toughness = Some(4);
        let mut cards = vec![fixture_card(BOLT, A, Zone::Hand), fixture_card(ELVES, B, Zone::Battlefield)];
        cards.extend((0..4).map(|_| fixture_card(PLAINS, A, Zone::Battlefield)));
        let mut game = v6_game(vec![spell, body, card(PLAINS, "Plains", CardType::Land, ManaColor::White)], cards);
        let recipient = stable_object(&game, ELVES);
        let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![
            choice("x", vec![ChoiceValue::Number { value: 2 }]), target(Target::Object { object: recipient }),
        ]);
        game.submit(&cast).unwrap();
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        for seat in [A, B] {
            let reply = command(&game, seat, |action| *action == Action::Pass, vec![]);
            assert_eq!(game.submit(&reply).unwrap().events, restored.submit(&reply).unwrap().events);
        }
        assert_eq!(game.snapshot(), restored.snapshot());
        assert_eq!(current_characteristics(&game.state, &game.catalog, recipient).unwrap().unwrap().power, Some(expected));
    }
}

#[test]
fn paid_x_color_choice_restores_exact_colors_and_damages_both_controllers_creatures() {
    let mut spell = card(BOLT, "Chosen Color Sweep", CardType::Sorcery, ManaColor::Red);
    spell.mana_cost = Some(fixed_cost(0));
    spell.abilities[0].costs = Some(CostSpec { x_units: 1, ..Default::default() });
    spell.abilities[0].instructions = vec![Operation::announced_x_color_damage_choice()];
    let creature = |id, name, color| {
        let mut definition = card(id, name, CardType::Creature, color);
        definition.toughness = Some(5);
        definition.legendary = false;
        definition
    };
    const OTHER: &str = "7b000000-0000-4000-8000-000000000003";
    let mut game = v6_game(vec![
        spell, creature(ELVES, "Red One", ManaColor::Red), creature(ISAMARU, "Red Two", ManaColor::Red),
        creature(OTHER, "Blue Creature", ManaColor::Blue), card(PLAINS, "Plains", CardType::Land, ManaColor::White),
    ], vec![
        fixture_card(BOLT, A, Zone::Hand), fixture_card(ELVES, A, Zone::Battlefield),
        fixture_card(ISAMARU, B, Zone::Battlefield), fixture_card(OTHER, B, Zone::Battlefield),
        fixture_card(PLAINS, A, Zone::Battlefield), fixture_card(PLAINS, A, Zone::Battlefield),
    ]);
    let refs = [ELVES, ISAMARU, OTHER].map(|id| stable_object(&game, id));
    let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![
        choice("x", vec![ChoiceValue::Number { value: 2 }]),
    ]);
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let selected = |id: &str| command(&game, A, |action| *action == Action::Choose, vec![
        choice("choose_option", vec![ChoiceValue::Option { id: id.into() }]),
    ]);
    let before = game.snapshot();
    let bad = selected("3");
    let answer = selected("R");
    assert!(game.submit(&bad).is_err());
    assert_eq!(game.snapshot(), before);
    let mut restored = Game::restore(Arc::clone(&game.catalog), before).unwrap();
    assert_eq!(game.submit(&answer).unwrap().events, restored.submit(&answer).unwrap().events);
    assert_eq!(game.snapshot(), restored.snapshot());
    assert_eq!(refs.map(|object| game.state.object(object).unwrap().marked_damage), [2, 2, 0]);
}

#[test]
fn paid_x_damage_precedes_private_discard_and_restore_retains_the_target_seat() {
    use crate::game::artifacts::ApnapSelection;
    let mut spell = card(BOLT, "Damage and Discard", CardType::Sorcery, ManaColor::Red);
    spell.mana_cost = Some(fixed_cost(0));
    spell.abilities[0].targets = vec![TargetRequirement::OpponentPlayerOrPlaneswalker];
    spell.abilities[0].costs = Some(CostSpec { x_units: 1, ..Default::default() });
    spell.abilities[0].instructions = vec![
        Operation::DamageAmount { target: 0, amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX) },
        Operation::ChooseCardsApnap { selection: ApnapSelection::announced_x_damage_target_discard() },
    ];
    let mut game = v6_game(vec![
        spell, card(ELVES, "Hand One", CardType::Creature, ManaColor::Green),
        card(ISAMARU, "Hand Two", CardType::Creature, ManaColor::White),
        card(PLAINS, "Plains", CardType::Land, ManaColor::White),
    ], vec![
        fixture_card(BOLT, A, Zone::Hand), fixture_card(ELVES, B, Zone::Hand), fixture_card(ISAMARU, B, Zone::Hand),
        fixture_card(PLAINS, A, Zone::Battlefield), fixture_card(PLAINS, A, Zone::Battlefield),
    ]);
    let spell = stable_object(&game, BOLT);
    let cast = command(&game, A,
        |action| matches!(action, Action::Cast { source, .. } if *source == spell),
        vec![choice("x", vec![ChoiceValue::Number { value: 2 }]), target(Target::Player { seat: B })],
    );
    game.submit(&cast).unwrap();
    let entry = &crate::game::scheduler::stack(&game.state)[0];
    let receipt = entry.paid_cost.as_ref().unwrap();
    assert_eq!(entry.object.targets, [Target::Player { seat: B }]);
    assert_eq!(receipt.declaration.announced_x, Some(2));
    assert_eq!(receipt.mana_spent[ManaColor::White.index()], 2);
    pass(&mut game, A);
    pass(&mut game, B);
    assert_eq!(game.state.player(B).unwrap().life, 38);
    assert_eq!(game.decision_owner(), Some(B));
    assert!(game.observe(Viewer::Seat(A)).unwrap().decision.is_none());
    let decision = game.observe(Viewer::Seat(B)).unwrap().decision.unwrap();
    let offer = decision.offers.iter().find(|offer| offer.action == Action::Choose).unwrap();
    let slot = &offer.choices[0];
    assert_eq!((slot.min, slot.max, slot.options.len()), (2, 2, 2));
    let select = |values| command(&game, B, |action| *action == Action::Choose,
        vec![choice(&slot.id, values)]);
    let bad = select(vec![slot.options[0].clone()]);
    let good = select(slot.options.clone());
    let before = game.snapshot();
    assert!(game.submit(&bad).is_err());
    assert_eq!(game.snapshot(), before);
    let mut restored = Game::restore(Arc::clone(&game.catalog), before).unwrap();
    assert_eq!(game.submit(&good).unwrap().events, restored.submit(&good).unwrap().events);
    assert_eq!(game.snapshot(), restored.snapshot());
    assert!(game.state.objects_in(B, Zone::Hand).is_empty());
    assert_eq!(game.state.objects_in(B, Zone::Graveyard).len(), 2);
}

#[test]
fn announced_x_damage_discards_the_target_planeswalkers_controllers_cards() {
    use crate::game::artifacts::{ApnapSelection, CounterKind, EntryRule, fixture_ability, fixture_catalog_v6};
    use crate::game::artifacts::entry::IntrinsicCounterType;

    const WALKER: &str = "46000000-0000-4000-8000-000000000811";
    let mut walker = card(WALKER, "Damage target", CardType::Planeswalker, ManaColor::Red);
    walker.mana_cost = Some(fixed_cost(0));
    walker.abilities.push(fixture_ability(
        format!("{WALKER}:entry"),
        AbilityKind::Entry { rule: EntryRule::IntrinsicCounter {
            counter: CounterKind::Loyalty, amount: 1, required_type: Some(IntrinsicCounterType::Planeswalker),
        }},
        vec![], vec![],
    ));

    let mut spell = card(BOLT, "Paid damage and discard", CardType::Sorcery, ManaColor::Red);
    spell.mana_cost = Some(fixed_cost(0));
    spell.abilities[0].targets = vec![TargetRequirement::OpponentPlayerOrPlaneswalker];
    spell.abilities[0].costs = Some(CostSpec { x_units: 1, ..Default::default() });
    spell.abilities[0].instructions = vec![
        Operation::DamageAmount { target: 0, amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX) },
        Operation::ChooseCardsApnap { selection: ApnapSelection::announced_x_damage_target_discard() },
    ];
    let mut wrong_order = spell.clone();
    wrong_order.abilities[0].instructions.swap(0, 1);
    assert!(fixture_catalog_v6(vec![wrong_order]).is_err());
    let mut wrong_target = spell.clone();
    wrong_target.abilities[0].targets = vec![TargetRequirement::PlayerOrPlaneswalker];
    assert!(fixture_catalog_v6(vec![wrong_target]).is_err());
    let mut wrong_damage = spell.clone();
    wrong_damage.abilities[0].instructions[0] = Operation::DamageAmount {
        target: 0, amount: AmountExpr::Fixed(1),
    };
    assert!(fixture_catalog_v6(vec![wrong_damage]).is_err());
    let mut wrong_recipient = spell.clone();
    let Operation::ChooseCardsApnap { selection } = &mut wrong_recipient.abilities[0].instructions[1]
    else { unreachable!() };
    selection.players = crate::game::artifacts::RecipientRef::AllPlayers;
    assert!(fixture_catalog_v6(vec![wrong_recipient]).is_err());

    let mut bounce = card(ISAMARU, "Planeswalker response", CardType::Instant, ManaColor::Blue);
    bounce.mana_cost = Some(fixed_cost(0));
    bounce.abilities[0].targets = vec![TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Planeswalker],
            ..Default::default()
        },
    }];
    bounce.abilities[0].instructions = vec![Operation::ReturnToHand { target: 0 }];
    let mut game = v6_game(vec![
        spell, walker, bounce, card(ELVES, "Hand One", CardType::Creature, ManaColor::Green),
        card(PLAINS, "Plains", CardType::Land, ManaColor::White),
    ], vec![
        fixture_card(BOLT, A, Zone::Hand), fixture_card(WALKER, A, Zone::Hand),
        fixture_card(ELVES, A, Zone::Hand), fixture_card(ISAMARU, B, Zone::Hand),
        fixture_card(PLAINS, A, Zone::Battlefield),
    ]);
    let hand_walker = stable_object(&game, WALKER);
    let cast = command(&game, A, |action| matches!(action, Action::Cast { source, .. } if *source == hand_walker), vec![]);
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let battlefield_walker = stable_object(&game, WALKER);
    assert_eq!(game.state.counter_count(battlefield_walker, "loyalty").unwrap(), 1);

    let spell = stable_object(&game, BOLT);
    let selects_spell = |action: &Action| matches!(action, Action::Cast { source, .. } if *source == spell);
    let offered = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let offer = offered.offers.iter().find(|offer| selects_spell(&offer.action)).unwrap();
    let walker_target = Target::Object { object: battlefield_walker };
    let selected_walker = ChoiceValue::Target { target: walker_target };
    let self_player = Target::Player { seat: A };
    let slot = offer.choices.iter().find(|slot| slot.options.contains(&selected_walker)).unwrap();
    assert!(!slot.options.contains(&ChoiceValue::Target { target: self_player }));
    let cast = |target_value| command(&game, A, selects_spell, vec![
        choice("x", vec![ChoiceValue::Number { value: 1 }]), target(target_value),
    ]);
    let invalid = cast(self_player);
    let valid = cast(walker_target);
    let before = game.snapshot();
    assert!(game.submit(&invalid).is_err());
    assert_eq!(game.snapshot(), before);
    game.submit(&valid).unwrap();

    let mut invalidated = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let original = crate::game::scheduler::stack(&invalidated.state)[0].id;
    pass(&mut invalidated, A);
    let response = stable_object(&invalidated, ISAMARU);
    let move_target = command(&invalidated, B,
        |action| matches!(action, Action::Cast { source, .. } if *source == response),
        vec![target(walker_target)],
    );
    invalidated.submit(&move_target).unwrap();
    pass(&mut invalidated, B);
    pass(&mut invalidated, A);
    assert!(invalidated.state.object(battlefield_walker).is_err());
    pass(&mut invalidated, A);
    let failed = pass(&mut invalidated, B);
    assert!(failed.events.iter().any(|event| matches!(event.kind,
        crate::game::events::EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::StackFizzled { stack })
            if stack == original)));
    assert_eq!(invalidated.state.objects_in(A, Zone::Hand).len(), 2);
    assert!(invalidated.state.objects_in(A, Zone::Graveyard).iter().all(|id|
        invalidated.state.card(*id).unwrap().definition != ELVES));

    pass(&mut game, A);
    pass(&mut game, B);
    assert_eq!(game.decision_owner(), Some(A));
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
    let offered = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let slot = &offered.offers.iter().find(|offer| offer.action == Action::Choose).unwrap().choices[0];
    assert_eq!(slot.options.len(), 1);
    let accept = command(&game, A, |action| *action == Action::Choose, vec![choice(&slot.id, slot.options.clone())]);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(game.submit(&accept).unwrap().events, restored.submit(&accept).unwrap().events);
    assert_eq!(game.snapshot(), restored.snapshot());
    assert!(game.state.objects_in(A, Zone::Hand).is_empty());
    assert_eq!(game.state.objects_in(B, Zone::Hand).len(), 1);
    assert!(game.state.cards().any(|object| object.definition == WALKER && object.zone == Zone::Graveyard));
}

#[test]
fn target_player_copy_batch_selects_only_that_players_current_creatures() {
    let mut legion = batch_spell(
        LEGION,
        "Clone Legion",
        TokenCopyBatchSubjects::TargetPlayerCreatures,
    );
    const BLUE_LAND: &str = "46000000-0000-0000-0000-0000000f2164";
    legion.mana_cost = Some(ManaCost {
        generic: 7,
        colored: [0, 2, 0, 0, 0, 0],
    });
    legion.colors = vec![ManaColor::Blue];
    legion.color_identity = legion.colors.clone();
    let mut game = v6_game(
        vec![
            legion.clone(),
            card(BLUE_LAND, "Island", CardType::Land, ManaColor::Blue),
            card(ELVES, "Creature", CardType::Creature, ManaColor::Green),
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        ],
        vec![
            fixture_card(LEGION, A, Zone::Hand),
            fixture_card(BLUE_LAND, A, Zone::Battlefield),
            fixture_card(BLUE_LAND, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(ELVES, B, Zone::Battlefield),
            fixture_card(ELVES, B, Zone::Battlefield),
            fixture_card(MOUNTAIN, B, Zone::Battlefield),
        ],
    );
    let mut invalid = legion;
    invalid.abilities[0].targets[0] = TargetRequirement::Creature;
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![invalid]).is_err());
    let cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![target(Target::Player { seat: B })],
    );
    game.submit(&cast).unwrap();
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for seat in [A, B] {
        let reply = command(&game, seat, |action| *action == Action::Pass, vec![]);
        assert_eq!(
            game.submit(&reply).unwrap().events,
            restored.submit(&reply).unwrap().events
        );
    }
    assert_eq!(snapshot(&game), snapshot(&restored));
    let tokens: Vec<_> = game
        .state
        .battlefield()
        .filter(|card| card.kind == ObjectKind::Token)
        .collect();
    assert_eq!(tokens.len(), 2);
    assert!(
        tokens
            .iter()
            .all(|token| token.controller == A && token.definition == ELVES)
    );
}

#[test]
fn bounded_opposing_copy_batch_rejects_friendly_targets_and_grants_separate_haste() {
    let mut castable = batch_spell(
        HATE,
        "Hate Mirage",
        TokenCopyBatchSubjects::BoundedOpposingTemporaryCopies,
    );
    castable.mana_cost = Some(ManaCost {
        generic: 3,
        colored: [0, 0, 0, 1, 0, 0],
    });
    let mut game = v6_game(
        vec![
            castable,
            card(ELVES, "Friendly", CardType::Creature, ManaColor::Green),
            card(BOLT, "Opposing", CardType::Creature, ManaColor::Green),
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        ],
        vec![
            fixture_card(HATE, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(BOLT, B, Zone::Battlefield),
        ],
    );
    let friendly = stable_object(&game, ELVES);
    let opposing = stable_object(&game, BOLT);
    let pending = decision(&game, A);
    let offer = pending
        .offers
        .iter()
        .find(|offer| matches!(offer.action, Action::Cast { .. }))
        .unwrap();
    let slot = offer
        .choices
        .iter()
        .find(|slot| {
            slot.options.iter().any(|option| {
                *option
                    == (ChoiceValue::Target {
                        target: Target::Object { object: opposing },
                    })
            })
        })
        .unwrap();
    let pick = |chosen| Command {
        pilot: A,
        expected_revision: pending.revision,
        decision_id: pending.id,
        offer_id: offer.id,
        selection: Selection {
            choices: vec![choice(
                &slot.id,
                vec![ChoiceValue::Target {
                    target: Target::Object { object: chosen },
                }],
            )],
        },
    };
    reject_unchanged(&mut game, &pick(friendly), ErrorCode::InvalidSelection);
    game.submit(&pick(opposing)).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let copy = game
        .state
        .battlefield()
        .find(|card| card.kind == ObjectKind::Token)
        .unwrap()
        .reference();
    assert!(
        crate::game::layers::current_characteristics(&game.state, &game.catalog, copy)
            .unwrap()
            .unwrap()
            .has_keyword(crate::game::artifacts::Keyword::Haste)
    );
    assert!(
        !crate::game::layers::copy_values_from_object(&game.state, &game.catalog, copy)
            .unwrap()
            .unwrap()
            .keywords
            .unwrap_or_default()
            .contains(&crate::game::artifacts::Keyword::Haste)
    );
    Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
}

#[test]
fn announced_x_token_threshold_creates_one_or_two_cohorts_from_the_paid_price() {
    use crate::game::artifacts::instruction_path::{InstructionBranch, InstructionPath};
    use crate::game::artifacts::{
        Keyword, TokenDefinition, derivative_id, fixture_catalog_v6_with_tokens,
    };
    let mut printed = card(
        FINALE,
        "Finale of Glory",
        CardType::Sorcery,
        ManaColor::White,
    );
    printed.mana_cost = Some(ManaCost {
        generic: 0,
        colored: [2, 0, 0, 0, 0, 0],
    });
    printed.abilities[0].costs = Some(CostSpec {
        x_units: 1,
        ..Default::default()
    });
    let parent_ability = printed.abilities[0].id.clone();
    let mut definitions = Vec::new();
    let mut body = Vec::new();
    for (index, (name, power, keywords)) in [
        ("Soldier", 2, vec![Keyword::Vigilance]),
        ("Angel", 4, vec![Keyword::Flying, Keyword::Vigilance]),
    ]
    .into_iter()
    .enumerate()
    {
        let path = InstructionPath::flat(0)
            .unwrap()
            .child(InstructionBranch::Sequence, index)
            .unwrap();
        let id = derivative_id(&parent_ability, &path).unwrap();
        definitions.push(TokenDefinition {
            id: id.clone(),
            parent_card: FINALE.into(),
            parent_ability: parent_ability.clone(),
            instruction_path: Some(path),
            definition_sha256: String::new(),
            name: name.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            subtypes: vec![name.to_ascii_lowercase()],
            colors: vec![ManaColor::White],
            power: Some(power),
            toughness: Some(power),
            keywords,
            abilities: vec![],
        });
        body.push(Operation::CreateTokenAmount {
            token: id,
            amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            recipient: None,
            tapped: false,
            attacking: false,
            cleanup: None,
        });
    }
    printed.abilities[0].instructions =
        vec![Operation::AnnouncedXTokenThreshold { minimum: 10, body }];
    let lands = card(PLAINS, "Plains", CardType::Land, ManaColor::White);
    let catalog =
        Arc::new(fixture_catalog_v6_with_tokens(vec![printed, lands], definitions).unwrap());
    for x in [9, 10] {
        let mut cards = vec![fixture_card(FINALE, A, Zone::Hand)];
        cards.extend((0..12).map(|_| fixture_card(PLAINS, A, Zone::Battlefield)));
        let mut game = Game::from_checked_fixture(
            Arc::clone(&catalog),
            Fixture {
                game_id: "token-threshold".into(),
                seed: 131,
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
        .unwrap();
        let cast = command(
            &game,
            A,
            |action| matches!(action, Action::Cast { .. }),
            vec![choice("x", vec![ChoiceValue::Number { value: x }])],
        );
        game.submit(&cast).unwrap();
        let mut saved = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
        for seat in [A, B] {
            let reply = command(&game, seat, |action| *action == Action::Pass, vec![]);
            assert_eq!(
                game.submit(&reply).unwrap().events,
                saved.submit(&reply).unwrap().events
            );
        }
        let names: Vec<_> = game
            .state
            .battlefield()
            .filter(|card| card.kind == ObjectKind::Token)
            .map(|card| catalog.token(&card.definition).unwrap().name.as_str())
            .collect();
        assert_eq!(
            names.iter().filter(|name| **name == "Soldier").count(),
            x as usize
        );
        assert_eq!(
            names.iter().filter(|name| **name == "Angel").count(),
            if x == 10 { 10 } else { 0 }
        );
    }
}

#[test]
fn declared_copy_batches_keep_strive_payment_distinct_from_paid_x_multiplicity() {
    use crate::game::artifacts::Keyword;
    use crate::game::artifacts::cost::PerTargetManaCost;
    const TWIN: &str = "83cf1169-5853-4332-b897-7b17d72d76ab";
    const DOPPEL: &str = "d04c6375-25dd-4882-b8b3-a3b0d3081f32";
    const ISLAND: &str = "46000000-0000-0000-0000-0000000f2161";
    for (id, name, term, expected_copies) in [
        (
            TWIN,
            "Twinflame",
            TokenCopyBatchSubjects::AnnouncedControlledHastyCopies,
            2,
        ),
        (
            DOPPEL,
            "Doppelgang",
            TokenCopyBatchSubjects::AnnouncedPermanentMulticopies,
            4,
        ),
    ] {
        let mut spell = batch_spell(id, name, term);
        if id == TWIN {
            spell.mana_cost = Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 1, 0, 0],
            });
            spell.abilities[0].costs = Some(CostSpec {
                per_target_mana: Some(PerTargetManaCost {
                    mana: ManaCost {
                        generic: 2,
                        colored: [0, 0, 0, 1, 0, 0],
                    },
                }),
                ..Default::default()
            });
        } else {
            spell.colors = vec![ManaColor::Blue, ManaColor::Green];
            spell.color_identity = spell.colors.clone();
            spell.mana_cost = Some(ManaCost {
                generic: 0,
                colored: [0, 1, 0, 0, 1, 0],
            });
            spell.abilities[0].costs = Some(CostSpec {
                x_units: 3,
                ..Default::default()
            });
        }
        let mut cards = vec![
            fixture_card(id, A, Zone::Hand),
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(BOLT, A, Zone::Battlefield),
        ];
        cards.extend((0..6).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
        cards.push(fixture_card(ISLAND, A, Zone::Battlefield));
        cards.push(fixture_card(FOREST, A, Zone::Battlefield));
        let mut game = v6_game(
            vec![
                spell,
                card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
                card(ISLAND, "Island", CardType::Land, ManaColor::Blue),
                card(FOREST, "Forest", CardType::Land, ManaColor::Green),
                card(BOLT, "Creature one", CardType::Creature, ManaColor::Green),
                card(ELVES, "Creature two", CardType::Creature, ManaColor::Green),
            ],
            cards,
        );
        let one = stable_object(&game, ELVES);
        let two = stable_object(&game, BOLT);
        let pending = decision(&game, A);
        let offer = pending
            .offers
            .iter()
            .find(|offer| matches!(offer.action, Action::Cast { .. }))
            .unwrap();
        let slot = offer
            .choices
            .iter()
            .find(|slot| {
                slot.options.contains(&ChoiceValue::Target {
                    target: Target::Object { object: one },
                })
            })
            .unwrap();
        let mut inputs = vec![choice(
            &slot.id,
            vec![
                ChoiceValue::Target {
                    target: Target::Object { object: one },
                },
                ChoiceValue::Target {
                    target: Target::Object { object: two },
                },
            ],
        )];
        if id == DOPPEL {
            inputs.push(choice("x", vec![ChoiceValue::Number { value: 2 }]));
        }
        let cast = Command {
            pilot: A,
            expected_revision: pending.revision,
            decision_id: pending.id,
            offer_id: offer.id,
            selection: Selection { choices: inputs },
        };
        game.submit(&cast).unwrap();
        let paid = crate::game::scheduler::stack(&game.state)
            .last()
            .unwrap()
            .paid_cost
            .as_ref()
            .unwrap();
        assert_eq!(
            paid.mana_spent.iter().sum::<u32>(),
            if id == TWIN { 5 } else { 8 }
        );
        pass(&mut game, A);
        pass(&mut game, B);
        let copies: Vec<_> = game
            .state
            .battlefield()
            .filter(|card| card.kind == ObjectKind::Token)
            .collect();
        assert_eq!(copies.len(), expected_copies);
        for copy in copies {
            let copiable = crate::game::layers::copy_values_from_object(
                &game.state,
                &game.catalog,
                copy.reference(),
            )
            .unwrap()
            .unwrap();
            assert_eq!(
                copiable
                    .keywords
                    .unwrap_or_default()
                    .contains(&Keyword::Haste),
                id == TWIN
            );
        }
        Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    }
}

#[test]
fn qualified_controllers_create_once_before_the_shared_destruction() {
    use crate::game::artifacts::instruction::{CopySpecOrigin, TokenKeywordDuration};
    use crate::game::artifacts::instruction_path::InstructionPath;
    use crate::game::artifacts::object_predicate::ControllerRelation;
    use crate::game::artifacts::quantity::{ObjectRead, QueryDomain, QueryQuantity, QueryReduction};
    use crate::game::artifacts::Keyword;
    use crate::game::artifacts::recipient::{DestructionBatch, RegenerationPolicy};
    use crate::game::artifacts::{
        RecipientRef, TokenDefinition, derivative_id, fixture_catalog_v6_with_tokens,
    };
    const COMMON: &str = "de6e4aa2-23f1-46e5-a061-05522944e0c6";
    const FADE: &str = "533767ca-7208-4c88-b160-375479b68285";
    const ARTIFACT: &str = "46000000-0000-0000-0000-0000000f2162";
    const ENCHANTMENT: &str = "46000000-0000-0000-0000-0000000f2163";
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_any: vec![CardType::Artifact, CardType::Enchantment],
        ..Default::default()
    };
    let mut fade = card(
        FADE,
        "Fade from History",
        CardType::Sorcery,
        ManaColor::Green,
    );
    fade.mana_cost = Some(ManaCost {
        generic: 2,
        colored: [0, 0, 0, 0, 2, 0],
    });
    let path = InstructionPath::flat(0).unwrap();
    let ability = &mut fade.abilities[0];
    let token = derivative_id(&ability.id, &path).unwrap();
    let definition = TokenDefinition {
        id: token.clone(),
        parent_card: FADE.into(),
        parent_ability: ability.id.clone(),
        instruction_path: None,
        definition_sha256: String::new(),
        name: "Bear".into(),
        card_types: vec![CardType::Creature],
        legendary: false,
        subtypes: vec!["bear".into()],
        colors: vec![ManaColor::Green],
        power: Some(2),
        toughness: Some(2),
        keywords: vec![],
        abilities: vec![],
    };
    ability.instructions = vec![
        Operation::CreateToken {
            token,
            count: 1,
            recipient: Some(RecipientRef::BattlefieldControllers {
                predicate: predicate.clone(),
            }),
            tapped: false,
            attacking: false,
            cleanup: None,
        },
        Operation::DestructionBatch {
            batch: DestructionBatch {
                recipients: RecipientRef::Battlefield { predicate },
                regeneration: RegenerationPolicy::Allowed,
            },
        },
    ];
    let mut common = card(COMMON, "For the Common Good", CardType::Sorcery, ManaColor::Green);
    let own_token = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        token: Some(true),
        controller: ControllerRelation::ContextController,
        ..Default::default()
    };
    common.abilities[0].costs = Some(CostSpec { x_units: 2, ..Default::default() });
    common.abilities[0].targets = vec![TargetRequirement::Object { predicate: own_token.clone() }];
    common.abilities[0].instructions = vec![
        Operation::CreateTokenCopy {
            target: 0,
            amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            recipient: None,
            tapped: false,
            attacking: false,
            cleanup: None,
            origin: CopySpecOrigin::Target,
            copy_exception: None,
            temporary_keywords: vec![],
            keyword_duration: Some(TokenKeywordDuration::ZoneObject),
        },
        Operation::ModifySelectionThroughNextTurn {
            predicate: own_token.clone(),
            modifier: crate::game::layers::Modifier {
                keywords: vec![Keyword::Indestructible],
                ..Default::default()
            },
        },
        Operation::GainLifeAmount {
            recipient: RecipientRef::Controller,
            amount: AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate: own_token,
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            },
        },
    ];
    let catalog = Arc::new(
        fixture_catalog_v6_with_tokens(
            vec![
                fade,
                common,
                card(FOREST, "Forest", CardType::Land, ManaColor::Green),
                card(ARTIFACT, "Artifact", CardType::Artifact, ManaColor::Green),
                card(
                    ENCHANTMENT,
                    "Enchantment",
                    CardType::Enchantment,
                    ManaColor::Green,
                ),
            ],
            vec![definition],
        )
        .unwrap(),
    );
    let mut mismatched = catalog.card(FADE).unwrap().abilities[0].clone();
    let Operation::DestructionBatch { batch } = &mut mismatched.instructions[1] else {
        unreachable!()
    };
    let RecipientRef::Battlefield { predicate } = &mut batch.recipients else {
        unreachable!()
    };
    predicate.types_any.pop();
    assert!(np_rules_effects_core::admission::admit_ability_body(&catalog, &mismatched, None).is_err());

    let mut game = Game::from_checked_fixture(
        Arc::clone(&catalog),
        Fixture {
            game_id: "qualified-token-creation".into(),
            seed: 129,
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
            cards: vec![
                fixture_card(FADE, A, Zone::Hand),
                fixture_card(COMMON, A, Zone::Hand),
                fixture_card(FOREST, A, Zone::Battlefield),
                fixture_card(FOREST, A, Zone::Battlefield),
                fixture_card(FOREST, A, Zone::Battlefield),
                fixture_card(FOREST, A, Zone::Battlefield),
                fixture_card(FOREST, A, Zone::Battlefield),
                fixture_card(FOREST, A, Zone::Battlefield),
                fixture_card(FOREST, A, Zone::Battlefield),
                fixture_card(FOREST, A, Zone::Battlefield),
                fixture_card(FOREST, A, Zone::Battlefield),
                fixture_card(ARTIFACT, A, Zone::Battlefield),
                fixture_card(ARTIFACT, B, Zone::Battlefield),
                fixture_card(ENCHANTMENT, B, Zone::Battlefield),
            ],
        },
    )
    .unwrap();
    let fade = game.state.cards().find(|card| card.definition == FADE).unwrap().reference();
    let cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { source, .. } if *source == fade),
        vec![],
    );
    game.submit(&cast).unwrap();
    let mut saved = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
    for actor in [A, B] {
        let pass = command(&game, actor, |action| *action == Action::Pass, vec![]);
        assert_eq!(
            game.submit(&pass).unwrap().events,
            saved.submit(&pass).unwrap().events
        );
    }
    let bears: Vec<_> = game
        .state
        .battlefield()
        .filter(|card| card.kind == ObjectKind::Token)
        .collect();
    assert_eq!(bears.iter().filter(|bear| bear.controller == A).count(), 1);
    assert_eq!(bears.iter().filter(|bear| bear.controller == B).count(), 1);
    assert!(
        game.state
            .battlefield()
            .all(|card| card.definition != ARTIFACT && card.definition != ENCHANTMENT)
    );

    let owned = bears.iter().find(|bear| bear.controller == A).unwrap().reference();
    let opponent = bears.iter().find(|bear| bear.controller == B).unwrap().reference();
    assert_copy_protect_and_count_tokens(game, catalog, owned, opponent);
}

fn assert_copy_protect_and_count_tokens(
    mut game: Game,
    catalog: Arc<crate::game::artifacts::Catalog>,
    owned: ObjectRef,
    opponent: ObjectRef,
) {
    use crate::game::artifacts::Keyword;

    let target = ChoiceValue::Target { target: Target::Object { object: owned } };
    let denied = ChoiceValue::Target { target: Target::Object { object: opponent } };
    let pending = decision(&game, A);
    let (offer, slot) = pending.offers.iter().find_map(|offer| {
        matches!(offer.action, Action::Cast { .. }).then(|| {
            offer.choices.iter().find(|slot| slot.options.contains(&target)).map(|slot| (offer, slot))
        }).flatten()
    }).expect("copy spell with an owned token target");
    assert!(!slot.options.contains(&denied));
    let cast = Command {
        pilot: A,
        expected_revision: pending.revision,
        decision_id: pending.id,
        offer_id: offer.id,
        selection: Selection { choices: vec![
            choice(&slot.id, vec![target]),
            choice("x", vec![ChoiceValue::Number { value: 2 }]),
        ] },
    };
    game.submit(&cast).unwrap();
    let paid = crate::game::scheduler::stack(&game.state)
        .last().unwrap().paid_cost.as_ref().unwrap();
    assert_eq!(paid.mana_spent.iter().sum::<u32>(), 5);
    let mut restored = Game::restore(catalog, game.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);

    let mut count = 0;
    for token in restored.state.battlefield().filter(|card| card.kind == ObjectKind::Token) {
        let effective = current_characteristics(&restored.state, &restored.catalog, token.reference())
            .unwrap().unwrap();
        assert_eq!(effective.has_keyword(Keyword::Indestructible), token.controller == A);
        if token.controller == A {
            count += 1;
        }
    }
    assert_eq!(count, 3);
    assert_eq!(restored.state.player(A).unwrap().life, 43);
    assert_eq!(restored.state.player(B).unwrap().life, 40);
}

#[test]
fn nontoken_artifact_entry_uses_the_post_placement_or_departure_counter_total() {
    use crate::game::artifacts::{ControllerRelation, CounterKind, TokenDefinition, TriggerEvent,
        derivative_id, fixture_ability, fixture_catalog_v6_with_tokens};
    use crate::game::artifacts::instruction_path::InstructionPath;
    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};

    const SOURCE: &str = "a2b21893-090d-4a49-b4c0-dc29d2de9308";
    const ARRIVAL: &str = "a2b21893-090d-4a49-b4c0-dc29d2de9309";
    let ability_id = format!("{SOURCE}:trigger:artifact");
    let path = InstructionPath::flat(1).unwrap();
    let token_id = derivative_id(&ability_id, &path).unwrap();
    let token = TokenDefinition {
        id: token_id.clone(), parent_card: SOURCE.into(), parent_ability: ability_id.clone(),
        instruction_path: None, definition_sha256: String::new(), name: "Artifact Scout".into(),
        card_types: vec![CardType::Artifact, CardType::Creature], legendary: false,
        subtypes: vec!["scout".into()], colors: Vec::new(), power: Some(1), toughness: Some(1),
        keywords: Vec::new(), abilities: Vec::new(),
    };
    let mut source = card(SOURCE, "Counter threshold", CardType::Enchantment, ManaColor::Blue);
    source.abilities.push(fixture_ability(ability_id, AbilityKind::Triggered {
        event: TriggerEvent::Subscription(Subscription { source: SourceRoster::Battlefield,
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
            timing: Timing::Zone { transition: ZoneTiming::Enter, subject: SubjectRelation::Any,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController, types_all: vec![CardType::Artifact],
                    ..Default::default() }, token: Some(false), mana_value_at_most: None, equipped: None,
            },
        }),
    }, vec![], vec![Operation::AddSourceCounters { kind: CounterKind::Quest, count: 1 },
        Operation::CreateTokenBySourceCounterThreshold { token: token_id, counter: CounterKind::Quest, minimum: 6 }]));
    let mut wrong = source.clone();
    wrong.abilities[1].instructions[0] = Operation::AddSourceCounters { kind: CounterKind::Quest, count: 2 };
    assert!(fixture_catalog_v6_with_tokens(vec![wrong], vec![token.clone()]).is_err());
    let mut invalid_address = token.clone();
    invalid_address.instruction_path = Some(path);
    assert!(fixture_catalog_v6_with_tokens(vec![source.clone()], vec![invalid_address]).is_err());
    let mut arrival = card(ARRIVAL, "Incoming artifact", CardType::Artifact, ManaColor::Colorless);
    arrival.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
    let mut removal = card(BOLT, "Response removal", CardType::Instant, ManaColor::Blue);
    removal.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
    removal.abilities[0].targets = vec![TargetRequirement::Object { predicate: ObjectPredicate {
        zones: vec![Zone::Battlefield], types_all: vec![CardType::Enchantment], ..Default::default()
    }}];
    removal.abilities[0].instructions = vec![Operation::Destroy { target: 0 }];
    let catalog = Arc::new(fixture_catalog_v6_with_tokens(vec![source, arrival, removal], vec![token]).unwrap());
    let mut cards = vec![fixture_card(SOURCE, A, Zone::Battlefield), fixture_card(BOLT, A, Zone::Hand)];
    cards.extend((0..7).map(|_| fixture_card(ARRIVAL, A, Zone::Hand)));
    let mut game = Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
        game_id: "artifact-counter-threshold".into(), seed: 83, config: GameConfig::default(), first_player: A,
        players: [A, B].map(|seat| FixturePlayer { label: format!("Seat {}", seat.0), life: 40 }).to_vec(), cards,
    }).unwrap();
    let source = stable_object(&game, SOURCE);
    for ordinal in 1..=7 {
        let item = game.state.objects_in(A, Zone::Hand).iter()
            .filter_map(|&id| game.state.card(id)).find(|card| card.definition == ARRIVAL).unwrap().reference();
        let cast = command(&game, A, |action| matches!(action, Action::Cast { source, .. } if *source == item), vec![]);
        game.submit(&cast).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        assert_eq!(crate::game::scheduler::stack(&game.state).len(), 1);
        if ordinal == 7 {
            let removal = stable_object(&game, BOLT);
            let cast = command(&game, A, |action| matches!(action, Action::Cast { source, .. } if *source == removal),
                vec![choice("target_0", vec![ChoiceValue::Target { target: Target::Object { object: source } }])]);
            game.submit(&cast).unwrap();
            pass(&mut game, A);
            pass(&mut game, B);
            assert!(game.state.object(source).is_err());
        }
        pass(&mut game, A);
        let mut replay = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
        let result = pass(&mut game, B);
        assert_eq!(result.events, pass(&mut replay, B).events);
        let count = result.events.iter().find_map(|row| match &row.kind {
            events::EventKind::TokensCreated { creator: A, objects, .. } => Some(objects.len()),
            _ => None,
        });
        assert_eq!(count, Some(if ordinal >= 6 { 2 } else { 1 }));
        assert!(crate::game::scheduler::stack(&game.state).is_empty());
    }
}
