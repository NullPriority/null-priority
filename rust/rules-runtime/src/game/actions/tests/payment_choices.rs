#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;

#[test]
fn exhaust_waterbend_uses_exact_taps_and_schedules_one_turn_through_restore() {
    use crate::game::artifacts::activation_requirements::ActivationUseLimit;
    use crate::game::artifacts::{RecipientRef, fixture_catalog_v6};
    use crate::game::scheduler::SchedulerEvent;

    let mut permanent = card(ISAMARU, "Waterbend Source", CardType::Creature, ManaColor::White);
    let mut ability = mana_activation(ISAMARU, ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]));
    let AbilityKind::Activated { activation } = &mut ability.kind else { unreachable!() };
    activation.result = ActivationResult::Stack;
    activation.cost.tap_source = false;
    activation.cost.mana = fixed_cost(20);
    activation.requirements.waterbend = Some(20);
    activation.requirements.limit = Some(ActivationUseLimit::ExhaustOnce);
    ability.instructions = vec![Operation::ExtraTurn { recipient: RecipientRef::Controller }];
    let key = ability.id.clone();
    permanent.abilities.push(ability);
    let mut wrong = permanent.clone();
    let AbilityKind::Activated { activation } = &mut wrong.abilities.last_mut().unwrap().kind else {
        unreachable!();
    };
    activation.requirements.limit = None;
    assert!(fixture_catalog_v6(vec![wrong]).is_err());

    let mut cards = vec![
        fixture_card(ISAMARU, A, Zone::Battlefield),
        fixture_card(ELVES, B, Zone::Battlefield),
    ];
    cards.extend((0..19).map(|_| fixture_card(PLAINS, A, Zone::Battlefield)));
    let mut game = v6_game(vec![
        permanent,
        card(ELVES, "Opponent Creature", CardType::Creature, ManaColor::Green),
        card(PLAINS, "Plains", CardType::Land, ManaColor::White),
    ], cards);
    let source = stable_object(&game, ISAMARU);
    let enemy = stable_object(&game, ELVES);
    let activation = |action: &Action| matches!(action, Action::Activate { source: object, ability }
        if *object == source && *ability == key);
    let select = |game: &Game, object| command(game, A, activation,
        vec![choice("waterbend", vec![ChoiceValue::CostObject { object }])]);
    let before = game.snapshot();
    assert!(game.submit(&select(&game, enemy)).is_err());
    assert_eq!(game.snapshot(), before);
    let result = game.submit(&select(&game, source)).unwrap();
    assert!(result.events.iter().any(|event| matches!(&event.kind,
        EventKind::AbilityActivated { waterbend: Some(receipt), .. }
            if receipt.adjusted_generic == 20 && receipt.taps.len() == 1 && receipt.taps[0].0 == source)));
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut game, A);
    pass(&mut replay, A);
    let pass_command = command(&game, B, |action| *action == Action::Pass, vec![]);
    let result = game.submit(&pass_command).unwrap();
    assert_eq!(result.events, replay.submit(&pass_command).unwrap().events);
    assert!(result.events.iter().any(|event| matches!(&event.kind,
        EventKind::Scheduler(SchedulerEvent::ExtraTurnScheduled { .. }))));
    assert_eq!(game.snapshot(), replay.snapshot());
}

#[test]
fn selected_artifact_return_can_tap_and_return_the_source_to_its_owner() {
    use crate::game::artifacts::cost::{CostSpec, ObjectCost};
    use crate::game::artifacts::selected_cost::{
        PayerAccess, SelectedCost, SelectedOperation, SourceRelation,
    };

    let mut artifact = card(BOLT, "Return price", CardType::Artifact, ManaColor::Blue);
    let mut ability = mana_activation(BOLT, ManaOutput::FixedBundle([0, 1, 0, 0, 0, 0]));
    if let AbilityKind::Activated { activation } = &mut ability.kind {
        activation.result = ActivationResult::Stack;
    }
    ability.instructions = vec![Operation::GainLife { amount: 1 }];
    ability.costs = Some(CostSpec {
        objects: vec![ObjectCost::Selected {
            term: SelectedCost {
                operation: SelectedOperation::ReturnToOwnerHand,
                access: PayerAccess::ControlledBattlefield,
                source_relation: SourceRelation::Eligible,
                count: 1,
                predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_any: vec![CardType::Artifact],
                    ..Default::default()
                }),
            },
        }],
        ..Default::default()
    });
    artifact.abilities.push(ability);
    let mut controlled = fixture_card(BOLT, B, Zone::Battlefield);
    controlled.controller = A;
    let opponent = fixture_card(BOLT, B, Zone::Battlefield);
    let mut game = v6_game(
        vec![
            artifact,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        ],
        vec![
            controlled,
            opponent,
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
        ],
    );
    let pick = |seat| {
        game.state
            .cards()
            .find(|card| card.definition == BOLT && card.controller == seat)
            .unwrap()
            .reference()
    };
    let (source, opponent) = (pick(A), pick(B));
    let land = stable_object(&game, MOUNTAIN);
    let submit = |game: &Game, object| {
        command(
            game,
            A,
            |action| matches!(action, Action::Activate { source: exact, .. } if *exact == source),
            vec![choice("cost_0", vec![ChoiceValue::CostObject { object }])],
        )
    };
    let before = snapshot(&game);
    for invalid in [opponent, land] {
        let command = submit(&game, invalid);
        assert!(game.submit(&command).is_err());
        assert_eq!(snapshot(&game), before);
    }

    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let command = submit(&game, source);
    assert_eq!(
        game.submit(&command).unwrap().events,
        restored.submit(&command).unwrap().events
    );
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert!(game.state.object(source).is_err());
    assert!(game.state.objects_in(B, Zone::Hand).contains(&source.id));
    assert_eq!(game.state.object(opponent).unwrap().zone, Zone::Battlefield);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut game, A);
    pass(&mut restored, A);
    assert_eq!(pass(&mut game, B).events, pass(&mut restored, B).events);
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(game.state.player(A).unwrap().life, 41);
}

#[test]
fn hybrid_mana_and_counter_placement_form_one_cast_payment() {
    use crate::game::artifacts::{
        CounterKind,
        cost::{ExtendedManaCost, SpecialManaSymbol},
    };
    let mut spell = card(BOLT, "Counter price", CardType::Sorcery, ManaColor::Blue);
    spell.colors = vec![ManaColor::Blue, ManaColor::Black];
    spell.color_identity = spell.colors.clone();
    spell.mana_cost = Some(ManaCost {
        generic: 1,
        colored: [0; 6],
    });
    spell.abilities[0].instructions = vec![Operation::Draw { amount: 2 }];
    spell.abilities[0].costs = Some(CostSpec {
        extended_mana: Some(ExtendedManaCost {
            symbols: vec![SpecialManaSymbol::Hybrid {
                left: ManaColor::Blue,
                right: ManaColor::Black,
            }],
            x_count: 0,
        }),
        objects: vec![ObjectCost::CounterPlacement {
            amount: 1,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Creature],
                ..Default::default()
            },
        }],
        ..Default::default()
    });
    let mut game = v6_game(
        vec![
            spell,
            card(MOUNTAIN, "Island", CardType::Land, ManaColor::Blue),
            card(FOREST, "Forest", CardType::Land, ManaColor::Green),
            card(
                ELVES,
                "Price creature",
                CardType::Creature,
                ManaColor::Green,
            ),
        ],
        vec![
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(FOREST, A, Zone::Battlefield),
            fixture_card(ELVES, A, Zone::Battlefield),
        ],
    );
    let source = stable_object(&game, BOLT);
    let creature = stable_object(&game, ELVES);
    let action =
        |action: &Action| matches!(action, Action::Cast { source: found, .. } if *found == source);
    let missing = command(&game, A, action, vec![]);
    let before = snapshot(&game);
    assert!(game.submit(&missing).is_err());
    assert_eq!(snapshot(&game), before);
    let request = command(
        &game,
        A,
        action,
        vec![choice(
            "cost_0",
            vec![ChoiceValue::CostObject { object: creature }],
        )],
    );
    game.submit(&request).unwrap();
    assert_eq!(
        game.state
            .counter_count(creature, CounterKind::MinusOneMinusOne.name())
            .unwrap(),
        1
    );
    let entry = &crate::game::scheduler::stack(&game.state)[0];
    assert_eq!(
        entry
            .paid_cost
            .as_ref()
            .unwrap()
            .mana_spent
            .iter()
            .copied()
            .sum::<u32>(),
        2
    );
    assert!(Game::restore(Arc::clone(&game.catalog), game.snapshot()).is_ok());
}

#[test]
fn life_paid_cycling_commits_the_life_and_discard_before_the_draw() {
    use crate::game::artifacts::{ActivationAccess, ActivationResult, fixture_ability};
    let mut cycling = card(ELVES, "Life cycler", CardType::Creature, ManaColor::Black);
    let ability_id = format!("{ELVES}:cycling");
    cycling.abilities.push(fixture_ability(
        ability_id.clone(),
        AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::CyclingHand,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: fixed_cost(0),
                    life_payment: 2,
                    tap_source: false,
                    sacrifice_source: false,
                    untap_source: false,
                    exile_source: false,
                    discard_source: false,
                    energy_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: Default::default(),
            },
        },
        vec![],
        vec![Operation::Draw { amount: 1 }],
    ));
    let mut game = v6_game(
        vec![
            cycling,
            card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        ],
        vec![
            fixture_card(ELVES, A, Zone::Hand),
            fixture_card(FOREST, A, Zone::Library),
        ],
    );
    let source = stable_object(&game, ELVES);
    let matches_cycle = |action: &Action| {
        matches!(action, Action::Activate { source: found, ability, .. }
        if *found == source && ability == &ability_id)
    };
    let starting_life = game.state.player(A).unwrap().life;
    let rejected = command(&game, A, matches_cycle, vec![]);
    game.state.player_mut(A).unwrap().life = 1;
    let before = snapshot(&game);
    assert!(game.submit(&rejected).is_err());
    assert_eq!(snapshot(&game), before);
    game.state.player_mut(A).unwrap().life = starting_life;
    let request = command(&game, A, matches_cycle, vec![]);
    let outcome = game.submit(&request).unwrap();
    assert_eq!(game.state.player(A).unwrap().life, starting_life - 2);
    assert_eq!(game.state.objects_in(A, Zone::Graveyard).len(), 1);
    assert!(outcome.events.iter().any(|event| matches!(&event.kind, events::EventKind::Cycled { source: object, .. } if *object == source)));
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    assert_eq!(restored.state.objects_in(A, Zone::Hand).len(), 1);
}

#[test]
fn commander_history_discounts_only_the_casting_players_instant_or_sorcery() {
    use crate::game::artifacts::{
        action_targets::{AffectedSpellController, CastPriceRule},
        fixture_ability,
    };
    let mut provider = card(
        ELVES,
        "Generic reduction",
        CardType::Creature,
        ManaColor::Blue,
    );
    provider.abilities.push(fixture_ability(
        format!("{ELVES}:discount"),
        AbilityKind::CastCost {
            modifier: CastCostModifier {
                rule: Some(CastPriceRule::ControllerCommanderCasts),
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    types_any: vec![CardType::Instant, CardType::Sorcery],
                    ..Default::default()
                },
                generic_reduction: 1,
                generic_increase: 0,
                affected_controller: AffectedSpellController::SourceController,
                quantity: None,
                applies_to_self: false,
                condition: None,
                target_condition: None,
            },
        },
        vec![],
        vec![],
    ));
    let mut spell = card(
        BOLT,
        "History-priced spell",
        CardType::Instant,
        ManaColor::Red,
    );
    spell.mana_cost.as_mut().unwrap().generic = 3;
    spell.abilities[0].instructions = vec![Operation::Draw { amount: 1 }];
    let mut own_command = fixture_card(ISAMARU, A, Zone::Command);
    own_command.commander = true;
    let mut other_command = fixture_card(ISAMARU, B, Zone::Command);
    other_command.commander = true;
    let mut commander = card(ISAMARU, "Commander", CardType::Creature, ManaColor::White);
    commander.legendary = true;
    let mut game = v6_game(
        vec![
            provider,
            spell,
            commander,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        ],
        vec![
            own_command,
            other_command,
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
        ],
    );
    let designation = |game: &Game, seat| {
        let id = game.state.objects_in(seat, Zone::Command)[0];
        game.state.card(id).unwrap().commander.unwrap()
    };
    let opponent = designation(&game, B);
    let own = designation(&game, A);
    game.state.record_commander_cast(B, opponent).unwrap();
    game.state.record_commander_cast(B, opponent).unwrap();
    let source = stable_object(&game, BOLT);
    let cast =
        |action: &Action| matches!(action, Action::Cast { source: card, .. } if *card == source);
    assert!(
        !decision(&game, A)
            .offers
            .iter()
            .any(|offer| cast(&offer.action))
    );
    game.state.record_commander_cast(A, own).unwrap();
    game.state.record_commander_cast(A, own).unwrap();
    let order = command(&game, A, cast, vec![]);
    game.submit(&order).unwrap();
    let paid = crate::game::scheduler::stack(&game.state)[0]
        .paid_cost
        .as_ref()
        .unwrap();
    assert_eq!(paid.mana_spent.iter().sum::<u32>(), 2);
}

#[test]
fn opponent_lands_count_colorless_potential_even_while_tapped() {
    use crate::game::artifacts::activation::LandManaPotentialScope;
    use crate::game::artifacts::{
        action_targets::{AffectedSpellController, CastPriceRule},
        fixture_ability,
    };
    let mut spell = card(
        ISAMARU,
        "Land-sensitive price",
        CardType::Creature,
        ManaColor::Red,
    );
    spell.mana_cost.as_mut().unwrap().generic = 4;
    spell.abilities.push(fixture_ability(
        format!("{ISAMARU}:discount"),
        AbilityKind::CastCost {
            modifier: CastCostModifier {
                rule: Some(CastPriceRule::OpponentColorlessLandCount),
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    ..Default::default()
                },
                generic_reduction: 1,
                generic_increase: 0,
                affected_controller: AffectedSpellController::SourceController,
                quantity: None,
                applies_to_self: true,
                condition: None,
                target_condition: None,
            },
        },
        vec![],
        vec![],
    ));
    let mut colorless = card(
        FOREST,
        "Colorless land",
        CardType::Land,
        ManaColor::Colorless,
    );
    colorless.subtypes.clear();
    let mut mirror = card(PLAINS, "Potential land", CardType::Land, ManaColor::White);
    mirror.basic = false;
    mirror.subtypes.clear();
    let AbilityKind::Activated { activation } = &mut mirror.abilities[0].kind else {
        panic!("expected land ability")
    };
    activation.result = crate::game::artifacts::ActivationResult::Mana(ManaOutput::LandPotential {
        scope: LandManaPotentialScope::ControlledTypes,
    });
    let mut tapped = fixture_card(FOREST, B, Zone::Battlefield);
    tapped.tapped = true;
    let mut cards = vec![
        fixture_card(ISAMARU, A, Zone::Hand),
        tapped,
        fixture_card(PLAINS, B, Zone::Battlefield),
        fixture_card(MOUNTAIN, B, Zone::Battlefield),
    ];
    cards.extend((0..3).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
    let mut game = v6_game(
        vec![
            spell,
            colorless,
            mirror,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        ],
        cards,
    );
    assert_eq!(
        events::opponent_colorless_land_count(&game.state, &game.catalog, A).unwrap(),
        2
    );
    assert_eq!(
        events::opponent_colorless_land_count(&game.state, &game.catalog, B).unwrap(),
        0
    );
    let source = stable_object(&game, ISAMARU);
    let cast =
        |action: &Action| matches!(action, Action::Cast { source: card, .. } if *card == source);
    let order = command(&game, A, cast, vec![]);
    game.submit(&order).unwrap();
    let paid = crate::game::scheduler::stack(&game.state)[0]
        .paid_cost
        .as_ref()
        .unwrap();
    assert_eq!(paid.mana_spent.iter().sum::<u32>(), 3);
}

#[test]
fn hybrid_or_phyrexian_symbols_share_one_announced_x_and_restore_the_paid_amount() {
    use crate::game::artifacts::cost::{ExtendedManaCost, PrintedSymbolPayment, SpecialManaSymbol};
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
    for symbol in [
        SpecialManaSymbol::Hybrid {
            left: ManaColor::Blue,
            right: ManaColor::Red,
        },
        SpecialManaSymbol::Phyrexian {
            color: ManaColor::Green,
            life_cost: 2,
        },
    ] {
        let mut spell = card(BOLT, "Mixed mana price", CardType::Instant, ManaColor::Red);
        spell.colors = match symbol {
            SpecialManaSymbol::Hybrid { left, right } => vec![left, right],
            SpecialManaSymbol::Phyrexian { color, .. } => vec![color],
            _ => unreachable!(),
        };
        spell.color_identity = spell.colors.clone();
        spell.mana_cost = Some(ManaCost {
            generic: 0,
            colored: [0; 6],
        });
        spell.abilities[0].costs = Some(CostSpec {
            x_units: 1,
            extended_mana: Some(ExtendedManaCost {
                symbols: vec![symbol],
                x_count: 0,
            }),
            ..Default::default()
        });
        spell.abilities[0].targets = vec![TargetRequirement::AnyTarget];
        spell.abilities[0].instructions = vec![Operation::DamageAmount {
            amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            target: 0,
        }];
        let life_paid = symbol.phyrexian_life_cost().unwrap_or(0);
        let sources = if life_paid == 0 { 3 } else { 2 };
        let mut cards = vec![fixture_card(BOLT, A, Zone::Hand)];
        cards.extend((0..sources).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
        let mut game = v6_game(
            vec![
                spell,
                card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            ],
            cards,
        );
        let source = stable_object(&game, BOLT);
        let cast = |action: &Action| matches!(action, Action::Cast { source: card, .. } if *card == source);
        let order = command(
            &game,
            A,
            cast,
            vec![
                target(Target::Player { seat: B }),
                choice("x", vec![ChoiceValue::Number { value: 2 }]),
            ],
        );
        let mut wrong_symbol = order.clone();
        wrong_symbol.selection.choices.push(choice("printed_mana_symbol", vec![
            ChoiceValue::Number { value: ManaColor::Black.index() as u32 },
        ]));
        let before_symbol = snapshot(&game);
        assert!(game.submit(&wrong_symbol).is_err());
        assert_eq!(snapshot(&game), before_symbol);

        let mut over = order.clone();
        over.selection
            .choices
            .iter_mut()
            .find(|row| row.slot == "x")
            .unwrap()
            .values = vec![ChoiceValue::Number { value: 3 }];
        let before = snapshot(&game);
        assert!(game.submit(&over).is_err());
        assert_eq!(snapshot(&game), before);
        let before_life = game.state.player(A).unwrap().life;
        game.submit(&order).unwrap();
        assert_eq!(
            game.state.player(A).unwrap().life,
            before_life - life_paid as i32
        );
        let paid = crate::game::scheduler::stack(&game.state)[0]
            .paid_cost
            .as_ref()
            .unwrap();
        assert_eq!(paid.declaration.announced_x, Some(2));
        assert_eq!(paid.declaration.printed_symbol, Some(if life_paid == 0 {
            PrintedSymbolPayment::Mana { color: ManaColor::Red }
        } else {
            PrintedSymbolPayment::Life
        }));
        assert_eq!(paid.mana_spent.iter().sum::<u32>(), sources);
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut restored, A);
        pass(&mut restored, B);
        assert_eq!(restored.state.player(B).unwrap().life, 38);
    }
}

#[test]
fn scaled_damage_division_locks_increment_and_threshold_through_restore() {
    use crate::game::artifacts::action_targets::{
        TargetCount, TargetDivision, TargetDivisionKind, TargetDivisionTotal, TargetGroup,
        TargetGroupId,
    };
    use crate::game::artifacts::allocated_damage::AllocatedDamage;
    for (x, increment, double_from, expected) in
        [(0, 1, None, 1), (1, 1, None, 2), (5, 0, Some(6), 5), (6, 0, Some(6), 12)]
    {
        let mut spell = card(BOLT, "Scaled allocation", CardType::Instant, ManaColor::Red);
        let total = TargetDivisionTotal::AnnouncedX {
            increment,
            double_from,
        };
        let doubled = double_from.is_some();
        let (requirement, count) = if doubled {
            (
                TargetRequirement::CreatureOrPlaneswalker,
                TargetCount::up_to(2),
            )
        } else {
            (
                TargetRequirement::AnyTarget,
                TargetCount::AnyNumber { minimum: 0 },
            )
        };
        let mut group = TargetGroup::new(TargetGroupId(0), requirement, count);
        group.division_spec = Some(TargetDivision {
            kind: TargetDivisionKind::Damage,
            total: total.clone(),
            min_per_target: 1,
        });
        spell.abilities[0].targets.clear();
        let x_units: u16 = if doubled { 1 } else { 2 };
        spell.abilities[0].target_groups = vec![group];
        spell.abilities[0].costs = Some(CostSpec {
            x_units,
            ..Default::default()
        });
        spell.abilities[0].instructions = vec![Operation::AllocatedDamage {
            allocation: AllocatedDamage::SplitByAnnouncedX {
                group: TargetGroupId(0),
                total,
            },
        }];
        let mut subject = card(
            ELVES,
            "Division target",
            CardType::Creature,
            ManaColor::Green,
        );
        subject.toughness = Some(16);
        let mut cards = vec![
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(ELVES, B, Zone::Battlefield),
        ];
        let mana = u32::from(x_units) * x + 1;
        cards.extend((0..mana).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
        let mut game = v6_game(
            vec![
                spell,
                subject,
                card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            ],
            cards,
        );
        let source = stable_object(&game, BOLT);
        let subject = stable_object(&game, ELVES);
        let recipient = if doubled {
            Target::Object { object: subject }
        } else {
            Target::Player { seat: B }
        };
        let cast = |action: &Action| matches!(action, Action::Cast { source: card, .. } if *card == source);
        let make = |share| {
            command(
                &game,
                A,
                cast,
                vec![
                    choice("x", vec![ChoiceValue::Number { value: x }]),
                    choice(
                        "target_group_0",
                        vec![ChoiceValue::Target { target: recipient }],
                    ),
                    choice("share_0_0", vec![ChoiceValue::Number { value: share }]),
                ],
            )
        };
        let invalid = make(expected - 1);
        let valid = make(expected);
        let before = snapshot(&game);
        if increment == 1 {
            let no_targets = command(&game, A, cast, vec![
                choice("x", vec![ChoiceValue::Number { value: 0 }]),
            ]);
            assert!(game.submit(&no_targets).is_err());
            assert_eq!(snapshot(&game), before);
        }
        assert!(game.submit(&invalid).is_err());
        assert_eq!(snapshot(&game), before);
        game.submit(&valid).unwrap();
        let paid = crate::game::scheduler::stack(&game.state)[0]
            .paid_cost
            .as_ref()
            .unwrap();
        assert_eq!(paid.mana_spent.iter().sum::<u32>(), mana);
        assert_eq!(paid.declaration.announced_x, Some(x));
        assert_eq!(paid.declaration.damage_shares.len(), 1);
        assert_eq!(paid.declaration.damage_shares[0].amount, expected);
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut restored, A);
        pass(&mut restored, B);
        if doubled {
            assert_eq!(
                restored.state.object(subject).unwrap().marked_damage,
                expected
            );
        } else {
            assert_eq!(restored.state.player(B).unwrap().life, 40 - expected as i32);
        }
    }
}

#[test]
fn room_unlock_reducer_changes_offer_quote_and_commit_at_the_same_price() {
    use crate::game::artifacts::{
        ActivationAbilityScope, ActivationCostModifier, ActivationSubjectRelation, ObjectPredicate,
        fixture_ability,
    };
    use crate::game::state::RoomDoor;
    let provider_id = "46000000-0000-4000-8000-000000000105";
    for (provider_owner, can_unlock) in [(A, true), (B, false)] {
        let mut room = room_witness();
        room.secondary_face
            .as_mut()
            .unwrap()
            .mana_cost
            .as_mut()
            .unwrap()
            .generic = 1;
        let id = room.id.clone();
        let mut provider = card(
            provider_id,
            "Room discount",
            CardType::Creature,
            ManaColor::White,
        );
        provider.power = Some(2);
        provider.toughness = Some(2);
        provider.abilities.push(fixture_ability(
            format!("{provider_id}:unlock-discount"),
            AbilityKind::ActivationCost {
                modifier: ActivationCostModifier {
                    ability_scope: ActivationAbilityScope::RoomUnlock,
                    affected_controller: AffectedSpellController::SourceController,
                    subject_relation: ActivationSubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..Default::default()
                    },
                    generic_reduction: 1,
                    generic_increase: 0,
                    minimum_mana: 0,
                    source_is_provider: false,
                    target_condition: None,
                    scale_by_source_power: false,
                    scale_by_controlled_count: None,
                },
            },
            vec![],
            vec![],
        ));
        let mut game = v6_game(
            vec![
                room,
                provider,
                card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
                card(FOREST, "Forest", CardType::Land, ManaColor::Green),
            ],
            vec![
                fixture_card(&id, A, Zone::Hand),
                fixture_card(provider_id, provider_owner, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(FOREST, A, Zone::Battlefield),
            ],
        );
        let spell = format!("{id}:spell:West Door");
        let cast = command(
            &game,
            A,
            |action| matches!(action,Action::Cast {ability,..} if *ability == spell),
            vec![],
        );
        game.submit(&cast).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        pass(&mut game, A);
        pass(&mut game, B);
        let source = game
            .state
            .battlefield()
            .find(|card| card.definition == id)
            .unwrap()
            .reference();
        let matches = |action: &Action| matches!(action,Action::UnlockRoom {source:subject,door:RoomDoor::Right } if *subject == source);
        let offered = decision(&game, A)
            .offers
            .into_iter()
            .find(|offer| matches(&offer.action));
        assert_eq!(offered.is_some(), can_unlock);
        if let Some(offer) = offered {
            assert!(current_quote(&game, A, &offer, vec![]).unwrap().can_finish);
            let unlock = command(&game, A, matches, vec![]);
            let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
            let outcome = game.submit(&unlock).unwrap();
            assert_eq!(outcome.events, restored.submit(&unlock).unwrap().events);
            assert!(outcome.events.iter().any(|event|matches!(event.kind,
                EventKind::RoomUnlocked {permanent,door:RoomDoor::Right,..} if permanent == source)));
        }
    }
}

#[test]
fn bargain_reduction_quotes_and_commits_only_with_the_selected_legal_sacrifice() {
    use crate::game::artifacts::cost::BargainCostSpec;

    let mut spell = card(BOLT, "Declared sacrifice reduction", CardType::Sorcery, ManaColor::Green);
    let mut mana = fixed_cost(2);
    mana.colored[ManaColor::Green.index()] = 1;
    spell.mana_cost = Some(mana);
    spell.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    spell.abilities[0].costs = Some(CostSpec {
        bargain: Some(BargainCostSpec { instance_id: "front:bargain:1".into(), generic_reduction: 2 }),
        ..Default::default()
    });
    let mut game = v6_game(vec![
        spell, card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        card(ISAMARU, "Sacrifice candidate", CardType::Artifact, ManaColor::Colorless),
    ], vec![
        fixture_card(BOLT, A, Zone::Hand), fixture_card(FOREST, A, Zone::Battlefield),
        fixture_card(ISAMARU, A, Zone::Battlefield), fixture_card(ISAMARU, B, Zone::Battlefield),
    ]);
    let own = game.state.battlefield().find(|card| card.definition == ISAMARU && card.controller == A).unwrap().reference();
    let other = game.state.battlefield().find(|card| card.definition == ISAMARU && card.controller == B).unwrap().reference();
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    let view = decision(&game, A);
    let offer = view.offers.iter().find(|offer| cast(&offer.action)).unwrap();
    let slot = offer.choices.iter().find(|choice| choice.id == "bargain").unwrap();
    assert_eq!(slot.options, [ChoiceValue::CostObject { object: own }]);
    let pick = |object| vec![choice("bargain", vec![ChoiceValue::CostObject { object }])];
    let quote = |prefix: Vec<ChoiceInput>| game.quote_payment(Viewer::Seat(A), &PaymentQuoteRequest {
        expected_revision: view.revision, decision_id: view.id, offer_id: offer.id,
        prefix: Selection { choices: prefix },
    });
    let before_cost = quote(vec![]).unwrap();
    assert!(!before_cost.can_finish && before_cost.next.iter().any(|slot| slot.id == "bargain"));
    assert!(quote(pick(other)).is_err());
    assert_eq!(quote(pick(own)).unwrap().price.unwrap().generic, 0);
    let declined = command(&game, A, cast, vec![]);
    let foreign = command(&game, A, cast, pick(other));
    let selected = command(&game, A, cast, pick(own));
    let before = snapshot(&game);
    assert!(game.submit(&declined).is_err());
    assert!(game.submit(&foreign).is_err());
    assert_eq!(snapshot(&game), before);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(game.submit(&selected).unwrap().events, restored.submit(&selected).unwrap().events);
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(game.state.card(own.id).unwrap().zone, Zone::Graveyard);
    assert_eq!(game.state.card(other.id).unwrap().zone, Zone::Battlefield);
    assert_eq!(crate::game::scheduler::stack(&game.state)[0].paid_cost.as_ref().unwrap().mana_spent,
        [0, 0, 0, 0, 1, 0]);
    Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
}

#[test]
fn static_convoke_offers_colored_only_cast_and_binds_tap_receipt_through_restore() {
    use crate::game::artifacts::fixture_ability;
    use crate::game::artifacts::static_payment::StaticCastPaymentGrant;

    let mut source = card(ISAMARU, "Artifact cast grant", CardType::Creature, ManaColor::Blue);
    source.abilities.push(fixture_ability(format!("{ISAMARU}:convoke"),
        AbilityKind::StaticCastPaymentGrant { grant: StaticCastPaymentGrant::ConvokeArtifact },
        vec![], vec![]));
    let mut spell = card(BOLT, "Convoke artifact spell", CardType::Artifact, ManaColor::Green);
    spell.mana_cost = Some(ManaCost { generic: 0, colored: [0, 0, 0, 0, 1, 0] });
    let mut decoy = card(ELVES, "Nonartifact spell", CardType::Creature, ManaColor::Green);
    decoy.mana_cost = spell.mana_cost;
    let contributor = "64000000-0000-0000-0000-000000000099";
    let helper = card(contributor, "Green convoker", CardType::Creature, ManaColor::Green);
    let mut game = v6_game(vec![source, spell, helper, decoy],
        vec![fixture_card(ISAMARU,A,Zone::Battlefield), fixture_card(contributor,A,Zone::Battlefield),
            fixture_card(BOLT,A,Zone::Hand), fixture_card(ELVES,A,Zone::Hand)]);
    let contributor = stable_object(&game, contributor);
    let artifact = stable_object(&game, BOLT);
    let decoy = stable_object(&game, ELVES);
    let cast_artifact = |action: &Action| matches!(action,Action::Cast { source, .. } if *source == artifact);
    let ready = decision(&game,A);
    assert!(ready.offers.iter().all(|offer|
        !matches!(offer.action, Action::Cast { source, .. } if source == decoy)));
    let offer = ready.offers.iter().find(|offer| cast_artifact(&offer.action)).unwrap();
    let slot = offer.choices.iter().find(|slot| slot.id == "convoke_tap").unwrap();
    let green = crate::game::actions::convoke::colored_choice(contributor, ManaColor::Green);
    let red = crate::game::actions::convoke::colored_choice(contributor, ManaColor::Red);
    assert!(slot.options.contains(&green));
    assert!(!slot.options.contains(&red));
    let quote = |choices| game.quote_payment(Viewer::Seat(A), &PaymentQuoteRequest {
        expected_revision: ready.revision, decision_id: ready.id, offer_id: offer.id,
        prefix: Selection { choices },
    });
    let unpaid = quote(vec![]).unwrap();
    assert!(!unpaid.can_finish && unpaid.next.iter().any(|slot| slot.id == "convoke_tap"));
    assert!(quote(vec![choice("convoke_tap", vec![green.clone()])]).unwrap().can_finish);
    let reject_color = command(&game,A,cast_artifact,vec![choice("convoke_tap",vec![red])]);
    let reject_twice = command(&game,A,cast_artifact,vec![choice("convoke_tap",vec![
        green.clone(), ChoiceValue::CostObject { object: contributor },
    ])]);
    let selected = command(&game,A,cast_artifact,vec![choice("convoke_tap",vec![green])]);
    let before = snapshot(&game);
    assert!(game.submit(&reject_color).is_err());
    assert!(game.submit(&reject_twice).is_err());
    assert_eq!(snapshot(&game), before);
    let mut restore = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(game.submit(&selected).unwrap().events, restore.submit(&selected).unwrap().events);
    assert!(game.state.object(contributor).unwrap().tapped);
    assert_eq!(game.state.player(A).unwrap().mana, [0; 6]);
    let after = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(snapshot(&game), snapshot(&after));
}


#[test]
fn compound_printed_symbols_set_the_total_before_reductions_and_restore_one_exact_life_debit() {
    use crate::game::artifacts::{
        CastCostModifier, fixture_ability,
        action_targets::AffectedSpellController,
        cost::{ExtendedManaCost, PrintedSymbolPayment, SpecialManaSymbol},
    };
    let mut spell = card(BOLT, "Compound price fixture", CardType::Sorcery, ManaColor::Red);
    spell.colors = vec![ManaColor::Blue, ManaColor::Black, ManaColor::Red, ManaColor::Green];
    spell.color_identity = spell.colors.clone();
    spell.mana_cost = Some(ManaCost { generic: 1, colored: [0; 6] });
    spell.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    spell.abilities[0].costs = Some(CostSpec {
        extended_mana: Some(ExtendedManaCost {
            symbols: vec![
                SpecialManaSymbol::Twobrid { generic: 2, color: ManaColor::Red },
                SpecialManaSymbol::Hybrid { left: ManaColor::Blue, right: ManaColor::Black },
                SpecialManaSymbol::Phyrexian { color: ManaColor::Blue, life_cost: 2 },
                SpecialManaSymbol::Phyrexian { color: ManaColor::Green, life_cost: 2 },
            ],
            x_count: 0,
        }),
        ..Default::default()
    });
    let mut reducer = card(ISAMARU, "Price fixture", CardType::Artifact, ManaColor::Blue);
    reducer.abilities.push(fixture_ability(format!("{ISAMARU}:reduction"),
        AbilityKind::CastCost {
            modifier: CastCostModifier {
                rule: None,
                predicate: ObjectPredicate { zones: vec![Zone::Stack], ..Default::default() },
                generic_reduction: 2, generic_increase: 0,
                affected_controller: AffectedSpellController::SourceController,
                quantity: None, condition: None, applies_to_self: false, target_condition: None,
            },
        }, vec![], vec![]));
    let mut game = v6_game(vec![
        spell, reducer, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        card(PLAINS, "Island", CardType::Land, ManaColor::Blue),
    ], vec![
        fixture_card(BOLT, A, Zone::Hand), fixture_card(ISAMARU, A, Zone::Battlefield),
        fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(PLAINS, A, Zone::Battlefield),
    ]);
    let price = ChoiceValue::Option { id: "aggregate:2:0,1,0,0,0,0:0:4".into() };
    let issued = decision(&game, A).offers.into_iter()
        .find(|offer| matches!(offer.action, Action::Cast { .. }) && offer.choices.iter()
            .any(|slot| slot.id == "printed_mana_symbol" && slot.options == [price.clone()]))
        .unwrap();
    let quoted = current_quote(&game, A, &issued, vec![]).unwrap().price.unwrap();
    assert_eq!(quoted.generic, 1);
    assert_eq!(quoted.colored, [0, 1, 0, 0, 0, 0]);

    let mut order = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
    order.offer_id = issued.id;
    order.selection.choices.push(choice("printed_mana_symbol", vec![ChoiceValue::Option {
        id: "aggregate:2:0,1,0,0,0,0:0:2".into(),
    }]));
    let before = snapshot(&game);
    assert!(game.submit(&order).is_err());
    assert_eq!(snapshot(&game), before);
    order.selection.choices[0].values = vec![price];
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let eventful = game.submit(&order).unwrap();
    assert_eq!(eventful.events, restored.submit(&order).unwrap().events);
    assert_eq!(snapshot(&game), snapshot(&restored));

    let expected = PrintedSymbolPayment::Aggregate {
        generic: 2, colored: [0, 1, 0, 0, 0, 0], snow: 0, life: 4,
    };
    let witness = eventful.events.iter().find(|row| matches!(row.kind,
        events::EventKind::PrintedManaSymbolPaid { payment, .. } if payment == expected)).unwrap();
    let debits = eventful.events.iter().filter(|row| row.cause == Some(witness.id) && matches!(row.kind,
        events::EventKind::LifeChanged { seat: A, delta: -4 })).count();
    assert_eq!(debits, 1);
    assert_eq!(game.state.player(A).unwrap().life, 36);
    let paid = crate::game::scheduler::stack(&game.state)[0].paid_cost.as_ref().unwrap();
    assert_eq!(paid.declaration.printed_symbol, Some(expected));
    assert_eq!(paid.mana_spent, [0, 1, 0, 1, 0, 0]);
    let mut forged = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    forged.state.scheduler.stack.last_mut().unwrap().paid_cost.as_mut().unwrap()
        .declaration.printed_symbol = Some(PrintedSymbolPayment::Aggregate {
            generic: 2, colored: [0, 1, 0, 0, 0, 0], snow: 0, life: 2,
        });
    assert!(Game::restore(Arc::clone(&game.catalog), forged.snapshot()).is_err());
    let mut after = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut after, A);
    pass(&mut after, B);
    assert_eq!(after.state.player(A).unwrap().life, 37);
}
