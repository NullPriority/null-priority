use super::*;

fn tap_counter_test_price(generic: u16) -> ActivationCost {
    ActivationCost {
        mana: fixed_cost(generic),
        tap_source: true,
        untap_source: false,
        sacrifice_source: false,
        exile_source: false,
        discard_source: false,
        life_payment: 0,
        energy_payment: 0,
        loyalty_delta: None,
        crew_power: None,
        selected_cost: None,
        station: None,
    }
}

#[test]
fn grouped_own_counter_after_opposing_graveyard_return_resolves_in_order() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::object_predicate::SeatRelation;
    let mut source = card(
        ELVES,
        "Counter and return fixture",
        CardType::Creature,
        ManaColor::Green,
    );
    let groups = vec![
        TargetGroup {
            same_owner: true,
            ..TargetGroup::new(
                TargetGroupId(0),
                TargetRequirement::AnyGraveyard {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        owner: Some(SeatRelation::Opponent),
                        ..Default::default()
                    },
                    maximum_mana_value: None,
                },
                TargetCount::Fixed(1),
            )
        },
        TargetGroup::new(
            TargetGroupId(1),
            TargetRequirement::Creature,
            TargetCount::Fixed(1),
        ),
    ];
    let mut ability = activated(
        ELVES,
        "counter-return",
        tap_counter_test_price(0),
        ActivationResult::Stack,
        TargetGroup::opposing_return_body(&groups).unwrap().to_vec(),
    );
    ability.target_groups = groups;
    source.abilities.push(ability);
    let mut graveyard_card = card(BOLT, "Graveyard card", CardType::Instant, ManaColor::Red);
    graveyard_card.abilities[0].instructions = vec![Operation::Draw { amount: 1 }];
    let mut game = v6_game(
        vec![
            source,
            card(
                ISAMARU,
                "Counter recipient",
                CardType::Creature,
                ManaColor::White,
            ),
            graveyard_card,
        ],
        vec![
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(ISAMARU, B, Zone::Battlefield),
            fixture_card(BOLT, B, Zone::Graveyard),
            fixture_card(BOLT, A, Zone::Graveyard),
        ],
    );
    let actor = stable_object(&game, ELVES);
    let receiver = stable_object(&game, ISAMARU);
    let gy = |seat| {
        game.state
            .cards()
            .find(|card| card.definition == BOLT && card.owner == seat)
            .unwrap()
            .reference()
    };
    let (opposing, own) = (gy(B), gy(A));
    let activate =
        |action: &Action| matches!(action, Action::Activate { source, .. } if *source == actor);
    let binding = |id, object| {
        choice(
            &grouped_targets::target_slot(TargetGroupId(id)),
            vec![ChoiceValue::Target {
                target: Target::Object { object },
            }],
        )
    };
    let bad = command(
        &game,
        A,
        activate,
        vec![binding(0, own), binding(1, receiver)],
    );
    let before = snapshot(&game);
    assert!(game.submit(&bad).is_err());
    assert_eq!(snapshot(&game), before);
    let order = command(
        &game,
        A,
        activate,
        vec![binding(0, opposing), binding(1, receiver)],
    );
    game.submit(&order).unwrap();
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut game, A);
    let events = pass(&mut game, B).events;
    pass(&mut restored, A);
    pass(&mut restored, B);
    assert_eq!(snapshot(&game), snapshot(&restored));
    let returned = events
        .iter()
        .position(|row| {
            matches!(row.kind, EventKind::ZoneChanged {
        from: Some(object), destination: Zone::Hand, .. } if object == opposing)
        })
        .unwrap();
    let counter = events
        .iter()
        .position(|row| {
            matches!(row.kind, EventKind::CounterPlaced {
        subject, amount: 1, .. } if subject == receiver)
        })
        .unwrap();
    assert!(returned < counter);
    assert_eq!(game.state.object(own).unwrap().zone, Zone::Graveyard);
}

#[test]
fn entered_creature_counters_unlock_draw_only_after_actual_paid_activation() {
    use crate::game::artifacts::instruction::CounterSetFollowup;
    for count in [1, 2] {
        let mut advisor = card(
            ELVES,
            "Entered creature counter fixture",
            CardType::Creature,
            ManaColor::Green,
        );
        advisor.abilities.push(activated(
            ELVES,
            "entered",
            tap_counter_test_price(1),
            ActivationResult::Stack,
            vec![Operation::PlaceCountersThenFollowup {
                followup: CounterSetFollowup::EnteredCreaturesDrawAtTwo,
            }],
        ));
        let mut creature = card(ISAMARU, "Newcomer", CardType::Creature, ManaColor::White);
        creature.mana_cost = Some(fixed_cost(0));
        let mut fixtures = vec![
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(PLAINS, A, Zone::Battlefield),
            fixture_card(PLAINS, A, Zone::Library),
        ];
        fixtures.extend((0..count).map(|_| fixture_card(ISAMARU, A, Zone::Hand)));
        let mut game = v6_game(
            vec![
                advisor,
                creature,
                card(PLAINS, "Plains", CardType::Land, ManaColor::White),
            ],
            fixtures,
        );
        let source = stable_object(&game, ELVES);
        for _ in 0..count {
            let cast = command(
                &game,
                A,
                |action| matches!(action, Action::Cast { .. }),
                vec![],
            );
            game.submit(&cast).unwrap();
            pass(&mut game, A);
            pass(&mut game, B);
        }
        let use_ability = command(
            &game,
            A,
            |action| matches!(action,Action::Activate { source: object, .. } if *object == source),
            vec![],
        );
        game.submit(&use_ability).unwrap();
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        pass(&mut restored, A);
        pass(&mut restored, B);
        assert_eq!(snapshot(&game), snapshot(&restored));
        assert_eq!(
            game.state.objects_in(A, Zone::Hand).len(),
            usize::from(count == 2)
        );
        assert_eq!(game.state.counter_count(source, "+1/+1").unwrap(), 0);
        assert!(
            game.state
                .cards()
                .filter(|card| card.definition == ISAMARU)
                .all(|card| game.state.counter_count(card.reference(), "+1/+1").unwrap() == 1)
        );
    }
}

#[test]
fn zero_loyalty_flying_uses_the_counter_cohort_and_activating_controllers_turn() {
    use crate::game::artifacts::{Keyword, instruction::CounterSetFollowup};
    let mut enchantment = card(
        BOLT,
        "Captured flying fixture",
        CardType::Planeswalker,
        ManaColor::White,
    );
    let mut price = tap_counter_test_price(0);
    price.tap_source = false;
    price.loyalty_delta = Some(0);
    let mut ability = activated(
        BOLT,
        "wing",
        price,
        ActivationResult::Stack,
        vec![Operation::PlaceCountersThenFollowup {
            followup: CounterSetFollowup::FlyingUntilNextTurn,
        }],
    );
    let AbilityKind::Activated { activation } = &mut ability.kind else {
        unreachable!()
    };
    activation.timing = ActivationTiming::Sorcery;
    enchantment.abilities.push(ability);
    let catalog = Arc::new(
        crate::game::artifacts::fixture_catalog_v6(vec![
            enchantment,
            card(
                ISAMARU,
                "Cohort member",
                CardType::Creature,
                ManaColor::White,
            ),
            card(
                ELVES,
                "Opponent creature",
                CardType::Creature,
                ManaColor::Green,
            ),
            card(PLAINS, "Plains", CardType::Land, ManaColor::White),
        ])
        .unwrap(),
    );
    let mut state = State::from_fixture(
        &catalog,
        Fixture {
            game_id: "flying-cohort".into(),
            seed: 950,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .to_vec(),
            cards: vec![
                fixture_card(BOLT, A, Zone::Battlefield),
                fixture_card(ISAMARU, A, Zone::Battlefield),
                fixture_card(ELVES, B, Zone::Battlefield),
                fixture_card(PLAINS, A, Zone::Library),
                fixture_card(PLAINS, B, Zone::Library),
            ],
        },
    )
    .unwrap();
    let source = state
        .cards()
        .find(|card| card.definition == BOLT)
        .unwrap()
        .reference();
    state.add_counters(source, "loyalty", 4).unwrap();
    let mut game =
        Game::initialize(catalog, state, crate::game::scheduler::initialize_fixture).unwrap();
    let member = stable_object(&game, ISAMARU);
    let opponent = stable_object(&game, ELVES);
    let activation_command = command(
        &game,
        A,
        |action| matches!(action,Action::Activate { source: object, .. } if *object == source),
        vec![],
    );
    game.submit(&activation_command).unwrap();
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    pass(&mut restored, A);
    pass(&mut restored, B);
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(game.state.counter_count(member, "+1/+1").unwrap(), 1);
    assert_eq!(game.state.counter_count(opponent, "+1/+1").unwrap(), 0);
    assert!(
        current_characteristics(&game.state, &game.catalog, member)
            .unwrap()
            .unwrap()
            .has_keyword(Keyword::Flying)
    );
    assert!(
        !current_characteristics(&game.state, &game.catalog, opponent)
            .unwrap()
            .unwrap()
            .has_keyword(Keyword::Flying)
    );
    let starting_turns = game.state.player(A).unwrap().turns_begun;
    let mut witnessed_opponent_turn = false;
    for _ in 0..64 {
        if game.state.player(A).unwrap().turns_begun > starting_turns {
            break;
        }
        if game.state.active_player() == B {
            witnessed_opponent_turn = true;
            assert!(
                current_characteristics(&game.state, &game.catalog, member)
                    .unwrap()
                    .unwrap()
                    .has_keyword(Keyword::Flying)
            );
        }
        let actor = game.decision_owner().unwrap();
        let next = command(
            &game,
            actor,
            |action| matches!(action, Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers),
            vec![],
        );
        game.submit(&next).unwrap();
    }
    assert!(witnessed_opponent_turn && game.state.player(A).unwrap().turns_begun > starting_turns);
    assert!(
        !current_characteristics(&game.state, &game.catalog, member)
            .unwrap()
            .unwrap()
            .has_keyword(Keyword::Flying)
    );
}

#[test]
fn counted_monstrosity_reads_live_creature_counters_and_designates_at_zero() {
    use crate::game::artifacts::CounterKind;
    for amount in [0, 2] {
        let mut source = card(
            ELVES,
            "Counted monstrosity fixture",
            CardType::Creature,
            ManaColor::Green,
        );
        let mut price = tap_counter_test_price(3);
        price.tap_source = false;
        price.mana.colored[ManaColor::Green.index()] = 2;
        source.abilities.push(activated(
            ELVES,
            "grow",
            price,
            ActivationResult::Stack,
            vec![Operation::MonstrosityFromControlledCreatureCounters],
        ));
        let mut fixtures = vec![
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(ISAMARU, A, Zone::Battlefield),
            fixture_card(BOLT, B, Zone::Battlefield),
        ];
        fixtures.extend((0..10).map(|_| fixture_card(FOREST, A, Zone::Battlefield)));
        let mut game = v6_game(
            vec![
                source,
                card(
                    ISAMARU,
                    "Controlled creature",
                    CardType::Creature,
                    ManaColor::White,
                ),
                card(
                    BOLT,
                    "Uncontrolled creature",
                    CardType::Creature,
                    ManaColor::Red,
                ),
                card(FOREST, "Forest", CardType::Land, ManaColor::Green),
            ],
            fixtures,
        );
        let controlled = stable_object(&game, ISAMARU);
        let opponent = stable_object(&game, BOLT);
        for (object, count) in [(controlled, amount), (opponent, 3)] {
            if count == 0 {
                continue;
            }
            let prepared = events::prepare_resolved_counters_with_actor(
                &game.state,
                vec![events::ResolvedCounterLeg {
                    object,
                    counter: CounterKind::Charge,
                    direction: events::CounterDirection::Place,
                    amount: count,
                    cause: None,
                }],
                Some(A),
            )
            .unwrap();
            events::commit_counters_with_catalog(&mut game.state, &game.catalog, prepared).unwrap();
        }
        let source = stable_object(&game, ELVES);
        let use_ability = command(
            &game,
            A,
            |a| matches!(a,Action::Activate { source: object, .. } if *object == source),
            vec![],
        );
        game.submit(&use_ability).unwrap();
        let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        pass(&mut replay, A);
        pass(&mut replay, B);
        assert_eq!(snapshot(&game), snapshot(&replay));
        assert!(game.state.is_monstrous(source));
        assert_eq!(
            game.state
                .counter_kind_count(source, CounterKind::PlusOnePlusOne)
                .unwrap(),
            amount
        );
        let again = command(
            &game,
            A,
            |a| matches!(a,Action::Activate { source: object, .. } if *object == source),
            vec![],
        );
        game.submit(&again).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        assert_eq!(
            game.state
                .counter_kind_count(source, CounterKind::PlusOnePlusOne)
                .unwrap(),
            amount
        );
    }
}
