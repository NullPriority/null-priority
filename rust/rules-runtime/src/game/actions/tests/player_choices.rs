#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;

#[test]
fn selected_opponent_wheel_draws_fixed_seven_even_when_no_card_was_discarded() {
    use crate::game::artifacts::RecipientRef;
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    const SPELL: &str = "46000000-0000-4000-8000-000000000111";
    for has_hand in [false, true] {
        let mut spell = card(
            SPELL,
            "Selected opponent wheel",
            CardType::Instant,
            ManaColor::Blue,
        );
        spell.mana_cost = Some(ManaCost {
            generic: 0,
            colored: [0; 6],
        });
        spell.abilities[0].target_groups = vec![TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::OpponentPlayer,
            TargetCount::AnyNumber { minimum: 0 },
        )];
        let set = RecipientRef::AnnouncedPlayerSet { group: 0 };
        spell.abilities[0].instructions = vec![
            Operation::DiscardHands {
                players: set.clone(),
                random_count: None,
            },
            Operation::DrawFor {
                amount: 7,
                recipient: set,
            },
            Operation::Draw { amount: 1 },
        ];
        let mut origins = vec![
            fixture_card(SPELL, A, Zone::Hand),
            fixture_card(ELVES, A, Zone::Library),
        ];
        origins.extend((0..7).map(|_| fixture_card(ELVES, B, Zone::Library)));
        if has_hand {
            origins.push(fixture_card(ISAMARU, B, Zone::Hand));
        }
        let mut game = v6_game(
            vec![
                spell,
                card(ELVES, "Library card", CardType::Creature, ManaColor::Green),
                card(
                    ISAMARU,
                    "Discarded card",
                    CardType::Creature,
                    ManaColor::White,
                ),
            ],
            origins,
        );
        let source = stable_object(&game, SPELL);
        let cast = |game: &Game, seat| {
            command(
                game,
                A,
                |action| matches!(action, Action::Cast { source: actual, .. } if *actual == source),
                vec![choice(
                    &super::super::grouped_targets::target_slot(TargetGroupId(0)),
                    vec![ChoiceValue::Target {
                        target: Target::Player { seat },
                    }],
                )],
            )
        };
        let before = snapshot(&game);
        assert!(game.submit(&cast(&game, A)).is_err());
        assert_eq!(snapshot(&game), before);
        game.submit(&cast(&game, B)).unwrap();
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        for seat in [A, B] {
            assert_eq!(
                pass(&mut game, seat).events,
                pass(&mut restored, seat).events
            );
        }
        assert_eq!(snapshot(&game), snapshot(&restored));
        assert_eq!(game.state.objects_in(B, Zone::Hand).len(), 7);
        assert_eq!(
            game.state.objects_in(B, Zone::Graveyard).len(),
            usize::from(has_hand)
        );
        assert_eq!(game.state.objects_in(A, Zone::Hand).len(), 1);
    }
}

#[test]
fn selected_player_discard_uses_caster_permanent_mana_value_and_private_replay() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::quantity::{
        AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
    };
    use crate::game::artifacts::{
        ApnapAction, ApnapSelection, ApnapZone, ControllerRelation, RecipientRef,
    };
    const SPELL: &str = "46000000-0000-4000-8000-000000000112";
    let mut spell = card(
        SPELL,
        "Selected player discard",
        CardType::Sorcery,
        ManaColor::Black,
    );
    spell.mana_cost = Some(ManaCost {
        generic: 0,
        colored: [0; 6],
    });
    spell.abilities[0].target_groups = vec![TargetGroup::new(
        TargetGroupId(0),
        TargetRequirement::Player,
        TargetCount::AnyNumber { minimum: 0 },
    )];
    spell.abilities[0].instructions = vec![Operation::ChooseCardsApnap {
        selection: ApnapSelection {
            players: RecipientRef::AnnouncedPlayerSet { group: 0 },
            zone: ApnapZone::Hand,
            count: 1,
            minimum: None,
            alternative_discard: None,
            predicate: ObjectPredicate {
                zones: vec![Zone::Hand],
                ..Default::default()
            },
            hidden: true,
            action: ApnapAction::Discard,
            count_expr: Some(AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    reduction: QueryReduction::MaximumManaValue,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        ..Default::default()
                    },
                },
                read: ObjectRead::Current,
            }),
        },
    }];
    let mut creature = card(
        ELVES,
        "Three mana permanent",
        CardType::Creature,
        ManaColor::Green,
    );
    creature.mana_cost.as_mut().unwrap().generic = 2;
    let mut origins = vec![
        fixture_card(SPELL, A, Zone::Hand),
        fixture_card(ELVES, A, Zone::Battlefield),
        fixture_card(ISAMARU, A, Zone::Hand),
    ];
    origins.extend((0..4).map(|_| fixture_card(ISAMARU, B, Zone::Hand)));
    let mut game = v6_game(
        vec![
            spell,
            creature,
            card(ISAMARU, "Hand card", CardType::Creature, ManaColor::White),
        ],
        origins,
    );
    let cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![choice(
            &super::super::grouped_targets::target_slot(TargetGroupId(0)),
            vec![ChoiceValue::Target {
                target: Target::Player { seat: B },
            }],
        )],
    );
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let hand = game.state.hand_objects(B).unwrap();
    let submit = |game: &Game, count| {
        command(
            game,
            B,
            |action| matches!(action, Action::Choose),
            vec![choice(
                crate::game::scheduler::replies::SELECTION_CARDS,
                hand.iter()
                    .take(count)
                    .map(|&object| ChoiceValue::Target {
                        target: Target::Object { object },
                    })
                    .collect(),
            )],
        )
    };
    let before = snapshot(&game);
    assert!(game.submit(&submit(&game, 2)).is_err());
    assert_eq!(snapshot(&game), before);
    let reply = submit(&game, 3);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(
        game.submit(&reply).unwrap().events,
        restored.submit(&reply).unwrap().events
    );
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(game.state.objects_in(B, Zone::Graveyard).len(), 3);
    assert_eq!(game.state.objects_in(A, Zone::Hand).len(), 1);
}

#[test]
fn any_number_player_gain_binds_distinct_declared_players_through_restore() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::quantity::AmountExpr;
    use crate::game::artifacts::recipient::RecipientRef;
    const SPELL: &str = "46000000-0000-4000-8000-000000000079";
    let mut spell = card(
        SPELL,
        "Selected player gain",
        CardType::Sorcery,
        ManaColor::Green,
    );
    spell.mana_cost = Some(ManaCost {
        generic: 0,
        colored: [0; 6],
    });
    spell.abilities[0].target_groups = vec![TargetGroup::new(
        TargetGroupId(0),
        TargetRequirement::Player,
        TargetCount::AnyNumber { minimum: 0 },
    )];
    spell.abilities[0].instructions = vec![Operation::GainLifeAmount {
        amount: AmountExpr::Fixed(6),
        recipient: RecipientRef::AnnouncedPlayerSet { group: 0 },
    }];
    let mut game = v6_game(vec![spell], vec![fixture_card(SPELL, A, Zone::Hand)]);
    let source = stable_object(&game, SPELL);
    let cast = |game: &Game, seats: [SeatId; 2]| {
        command(
            game,
            A,
            |action| matches!(action, Action::Cast { source: actual, .. } if *actual == source),
            vec![choice(
                &super::super::grouped_targets::target_slot(TargetGroupId(0)),
                seats
                    .into_iter()
                    .map(|seat| ChoiceValue::Target {
                        target: Target::Player { seat },
                    })
                    .collect(),
            )],
        )
    };
    let before = snapshot(&game);
    assert!(game.submit(&cast(&game, [A, A])).is_err());
    assert_eq!(snapshot(&game), before);
    let reply = cast(&game, [A, B]);
    game.submit(&reply).unwrap();
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for pilot in [A, B] {
        assert_eq!(
            pass(&mut game, pilot).events,
            pass(&mut restored, pilot).events
        );
    }
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(game.state.player(A).unwrap().life, 46);
    assert_eq!(game.state.player(B).unwrap().life, 46);
}

#[test]
fn modal_hand_size_exile_uses_strict_power_comparison_at_resolution() {
    use crate::game::artifacts::ModeDefinition;
    use crate::game::artifacts::instruction::PublicZoneSelection;
    const SPELL: &str = "46000000-0000-4000-8000-000000000114";
    const SMALL: &str = "46000000-0000-4000-8000-000000000115";
    let mut spell = card(
        SPELL,
        "Hand-size exile",
        CardType::Sorcery,
        ManaColor::Black,
    );
    spell.mana_cost = Some(ManaCost {
        generic: 0,
        colored: [0; 6],
    });
    spell.abilities[0].mode_count = Some(1);
    spell.abilities[0].modes = [true, false]
        .into_iter()
        .enumerate()
        .map(|(index, greater)| ModeDefinition {
            id: crate::game::artifacts::ModeId(index as u16),
            targets: vec![],
            target_groups: vec![],
            distinct_this_turn: false,
            instructions: vec![Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::BattlefieldCreaturePowerAgainstHandSize { greater },
            }],
        })
        .collect();
    let mut equal = card(
        ISAMARU,
        "Equal creature",
        CardType::Creature,
        ManaColor::White,
    );
    equal.power = Some(1);
    let mut small = card(
        SMALL,
        "Smaller creature",
        CardType::Creature,
        ManaColor::Green,
    );
    small.power = Some(0);
    for greater in [true, false] {
        let mut game = v6_game(
            vec![
                spell.clone(),
                equal.clone(),
                small.clone(),
                card(
                    ELVES,
                    "Greater creature",
                    CardType::Creature,
                    ManaColor::Green,
                ),
            ],
            vec![
                fixture_card(SPELL, A, Zone::Hand),
                fixture_card(ELVES, A, Zone::Hand),
                fixture_card(ISAMARU, A, Zone::Battlefield),
                fixture_card(ELVES, B, Zone::Battlefield),
                fixture_card(SMALL, B, Zone::Battlefield),
            ],
        );
        let top = game
            .state
            .cards()
            .find(|c| c.definition == ELVES && c.zone == Zone::Battlefield)
            .unwrap()
            .reference();
        let bottom = stable_object(&game, SMALL);
        let selected = if greater { "mode_0" } else { "mode_1" };
        let cast = command(
            &game,
            A,
            |action| matches!(action, Action::Cast { .. }),
            vec![choice(
                "mode",
                vec![ChoiceValue::Option {
                    id: selected.into(),
                }],
            )],
        );
        game.submit(&cast).unwrap();
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        for seat in [A, B] {
            assert_eq!(
                pass(&mut game, seat).events,
                pass(&mut restored, seat).events
            );
        }
        assert_eq!(snapshot(&game), snapshot(&restored));
        assert_eq!(
            game.state.card(top.id).unwrap().zone,
            if greater {
                Zone::Exile
            } else {
                Zone::Battlefield
            }
        );
        assert_eq!(
            game.state.card(bottom.id).unwrap().zone,
            if greater {
                Zone::Battlefield
            } else {
                Zone::Exile
            }
        );
        assert_eq!(
            game.state
                .object(stable_object(&game, ISAMARU))
                .unwrap()
                .zone,
            Zone::Battlefield
        );
    }
}

#[test]
fn parity_exile_offers_named_choices_and_counts_zero_as_even() {
    use crate::game::artifacts::RecipientRef;
    use crate::game::artifacts::instruction::{
        PublicZoneRelationAxis, PublicZoneSeatScope, PublicZoneSelection,
    };
    use crate::game::artifacts::object_predicate::ManaValueFilter;
    const SPELL: &str = "46000000-0000-4000-8000-000000000113";
    let mut spell = card(SPELL, "Parity exile", CardType::Sorcery, ManaColor::Black);
    spell.mana_cost = Some(ManaCost {
        generic: 0,
        colored: [0; 6],
    });
    spell.abilities[0].instructions = vec![Operation::ChooseOption {
        player: RecipientRef::Controller,
        target: None,
        options: [ManaValueFilter::Odd, ManaValueFilter::Even]
            .into_iter()
            .map(|filter| {
                vec![Operation::MovePublicZoneSet {
                    selection: PublicZoneSelection::Filtered {
                        origin: Zone::Battlefield,
                        destination: Zone::Exile,
                        axis: PublicZoneRelationAxis::Controller,
                        scope: PublicZoneSeatScope::Any,
                        exclude_source: false,
                        battlefield_controller: None,
                        battlefield_tapped: false,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            mana_value: Some(filter),
                            ..Default::default()
                        },
                    },
                }]
            })
            .collect(),
    }];
    let mut zero = card(
        ELVES,
        "Zero mana creature",
        CardType::Creature,
        ManaColor::Green,
    );
    zero.mana_cost = Some(ManaCost {
        generic: 0,
        colored: [0; 6],
    });
    let mut game = v6_game(
        vec![
            spell,
            zero,
            card(
                ISAMARU,
                "One mana creature",
                CardType::Creature,
                ManaColor::White,
            ),
        ],
        vec![
            fixture_card(SPELL, A, Zone::Hand),
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(ISAMARU, B, Zone::Battlefield),
        ],
    );
    let choose = |game: &Game, id: &str| {
        command(
            game,
            A,
            |action| matches!(action, Action::Choose),
            vec![choice(
                "choose_option",
                vec![ChoiceValue::Option { id: id.into() }],
            )],
        )
    };
    let cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![],
    );
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let before = snapshot(&game);
    assert!(game.submit(&choose(&game, "0")).is_err());
    assert_eq!(snapshot(&game), before);
    let selected = choose(&game, "even");
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(
        game.submit(&selected).unwrap().events,
        restored.submit(&selected).unwrap().events
    );
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(
        game.state.object(stable_object(&game, ELVES)).unwrap().zone,
        Zone::Exile
    );
    assert_eq!(
        game.state
            .object(stable_object(&game, ISAMARU))
            .unwrap()
            .zone,
        Zone::Battlefield
    );
}

#[test]
fn revealed_search_binds_the_chosen_hand_or_graveyard_placement() {
    use crate::game::artifacts::{LibraryInstruction, LibrarySearchRule};
    const SEARCH: &str = "46000000-0000-4000-8000-000000000078";
    let mut spell = card(
        SEARCH,
        "Revealed search",
        CardType::Sorcery,
        ManaColor::Black,
    );
    spell.mana_cost = Some(ManaCost {
        generic: 0,
        colored: [0; 6],
    });
    spell.abilities[0].instructions = vec![Operation::Library {
        instruction: LibraryInstruction::Selection {
            selection: LibrarySearchRule::RevealedCreatureToHandOrGraveyard.selection(),
        },
    }];
    let mut game = v6_game(
        vec![
            spell,
            card(ELVES, "Creature", CardType::Creature, ManaColor::Green),
        ],
        vec![
            fixture_card(SEARCH, A, Zone::Hand),
            fixture_card(ELVES, A, Zone::Library),
        ],
    );
    let source = stable_object(&game, SEARCH);
    let chosen = stable_object(&game, ELVES);
    let cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { source: actual, .. } if *actual == source),
        vec![],
    );
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let answer = |game: &Game, place: &str| {
        command(
            game,
            A,
            |action| *action == Action::Choose,
            vec![
                choice(
                    "selection_cards",
                    vec![ChoiceValue::Target {
                        target: Target::Object { object: chosen },
                    }],
                ),
                choice(
                    "library_search_destination",
                    vec![ChoiceValue::Option { id: place.into() }],
                ),
            ],
        )
    };
    let before = snapshot(&game);
    let bad = answer(&game, "battlefield");
    assert!(game.submit(&bad).is_err());
    assert_eq!(snapshot(&game), before);

    for (place, zone) in [("hand", Zone::Hand), ("graveyard", Zone::Graveyard)] {
        let mut original = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let reply = answer(&original, place);
        assert_eq!(
            original.submit(&reply).unwrap().events,
            restored.submit(&reply).unwrap().events
        );
        assert_eq!(snapshot(&original), snapshot(&restored));
        assert_eq!(original.state.card(chosen.id).unwrap().zone, zone);
        assert!(original.state.object(chosen).is_err());
    }
}
