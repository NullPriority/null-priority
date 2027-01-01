use super::*;

#[test]
fn keep_by_type_reuses_multitype_permanent_and_restores_ordered_public_choices() {
    use crate::game::artifacts::private_selection::KeepPermanentTypes;
    use crate::game::artifacts::{ApnapAction, ApnapSelection, ApnapZone, RecipientRef};
    let mut spell = card(BOLT, "Keep by roles", CardType::Sorcery, ManaColor::Red);
    spell.abilities[0].instructions = vec![Operation::ChooseCardsApnap {
        selection: ApnapSelection {
            players: RecipientRef::AllPlayers,
            zone: ApnapZone::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            },
            count: 1,
            count_expr: None,
            minimum: None,
            alternative_discard: None,
            hidden: false,
            action: ApnapAction::KeepByType {
                mode: KeepPermanentTypes::ArtifactCreatureEnchantmentLand,
                chooser: crate::game::artifacts::private_selection::KeepChoiceActor::AffectedPlayer,
            },
        },
    }];
    let mut both = card(
        ELVES,
        "Artifact creature",
        CardType::Creature,
        ManaColor::Green,
    );
    both.card_types.insert(0, CardType::Artifact);
    let mut game = v6_game(
        vec![
            spell,
            both,
            card(
                ISAMARU,
                "Other creature",
                CardType::Creature,
                ManaColor::White,
            ),
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        ],
        vec![
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(ISAMARU, A, Zone::Battlefield),
            fixture_card(ELVES, B, Zone::Battlefield),
        ],
    );
    let legal = |game: &Game, seat, definition| {
        game.state
            .cards()
            .find(|card| card.controller == seat && card.definition == definition)
            .unwrap()
            .reference()
    };
    let target = |slot, object| {
        choice(
            slot,
            vec![ChoiceValue::Target {
                target: Target::Object { object },
            }],
        )
    };
    let kept = legal(&game, A, ELVES);
    let sacrificed = stable_object(&game, ISAMARU);
    let land = stable_object(&game, MOUNTAIN);
    let cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![],
    );
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let bad = command(
        &game,
        A,
        |action| matches!(action, Action::Choose),
        vec![
            target("keep_artifact", sacrificed),
            target("keep_creature", kept),
            target("keep_land", land),
        ],
    );
    let before = snapshot(&game);
    assert!(game.submit(&bad).is_err());
    assert_eq!(snapshot(&game), before);
    let choose_a = command(
        &game,
        A,
        |action| matches!(action, Action::Choose),
        vec![
            target("keep_artifact", kept),
            target("keep_creature", kept),
            target("keep_land", land),
        ],
    );
    let events = game.submit(&choose_a).unwrap().events;
    assert_eq!(
        events
            .iter()
            .filter(|event| matches!(event.kind, EventKind::PermanentKeptByType { .. }))
            .count(),
        3
    );
    assert!(game.state.objects_in(A, Zone::Graveyard).is_empty());
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let opponent = legal(&game, B, ELVES);
    let choose_b = command(
        &game,
        B,
        |action| matches!(action, Action::Choose),
        vec![
            target("keep_artifact", opponent),
            target("keep_creature", opponent),
        ],
    );
    assert_eq!(
        game.submit(&choose_b).unwrap().events,
        restored.submit(&choose_b).unwrap().events
    );
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(
        game.state.card(sacrificed.id).unwrap().zone,
        Zone::Graveyard
    );
    assert_eq!(game.state.object(kept).unwrap().zone, Zone::Battlefield);
    assert_eq!(game.state.object(land).unwrap().zone, Zone::Battlefield);
}

#[test]
fn shared_entry_return_offers_another_controlled_permanent_with_matching_type() {
    use crate::game::artifacts::{
        ApnapAction, ApnapSelection, ApnapZone, ControllerRelation, RecipientRef, TriggerEvent,
        fixture_ability,
    };
    use crate::game::events::{
        Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming,
    };
    const WATCHER: &str = "8b4b1f66-1ec1-4aa2-b4de-5e5f11e8c7a6";
    let mut watcher = card(
        WATCHER,
        "Shared entry return",
        CardType::Artifact,
        ManaColor::Colorless,
    );
    watcher.abilities.push(fixture_ability(
        format!("{WATCHER}:return"),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_none: vec![CardType::Artifact],
                        ..Default::default()
                    },
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                intervening: None,
                limit: None,
            }),
        },
        vec![],
        vec![Operation::ChooseCardsApnap {
            selection: ApnapSelection {
                players: RecipientRef::Controller,
                zone: ApnapZone::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    ..Default::default()
                },
                count: 1,
                count_expr: None,
                minimum: Some(0),
                alternative_discard: None,
                hidden: false,
                action: ApnapAction::ReturnSharedEntryType,
            },
        }],
    ));
    let mut game = v6_game(
        vec![
            watcher,
            card(FOREST, "Forest", CardType::Land, ManaColor::Green),
            card(ELVES, "Entrant", CardType::Creature, ManaColor::Green),
            card(
                ISAMARU,
                "Matching permanent",
                CardType::Creature,
                ManaColor::White,
            ),
        ],
        vec![
            fixture_card(WATCHER, A, Zone::Battlefield),
            fixture_card(FOREST, A, Zone::Battlefield),
            fixture_card(ELVES, A, Zone::Hand),
            fixture_card(ISAMARU, A, Zone::Battlefield),
            fixture_card(ISAMARU, B, Zone::Battlefield),
        ],
    );
    let own = game
        .state
        .cards()
        .find(|c| c.controller == A && c.definition == ISAMARU)
        .unwrap()
        .reference();
    let cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![],
    );
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    pass(&mut game, A);
    pass(&mut game, B);
    let granted = |game: &Game, object| {
        command(
            game,
            A,
            |action| matches!(action, Action::Choose),
            vec![choice(
                crate::game::scheduler::replies::SELECTION_CARDS,
                vec![ChoiceValue::Target {
                    target: Target::Object { object },
                }],
            )],
        )
    };
    let entrant = stable_object(&game, ELVES);
    let invalid = granted(&game, entrant);
    let before = snapshot(&game);
    assert!(game.submit(&invalid).is_err());
    assert_eq!(snapshot(&game), before);
    let choose = granted(&game, own);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(
        game.submit(&choose).unwrap().events,
        restored.submit(&choose).unwrap().events
    );
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(game.state.card(own.id).unwrap().zone, Zone::Hand);
    assert_eq!(game.state.object(entrant).unwrap().zone, Zone::Battlefield);
}

#[test]
fn keep_by_type_chooser_uses_committed_black_and_red_payment() {
    use crate::game::artifacts::private_selection::{KeepChoiceActor, KeepPermanentTypes};
    use crate::game::artifacts::{ApnapAction, ApnapSelection, ApnapZone, RecipientRef};
    const SWAMP: &str = "5676079f-6009-4e77-8e31-4d3d2f6a5b70";
    for both in [false, true] {
        let mut spell = card(BOLT, "Paid color keep", CardType::Sorcery, ManaColor::Black);
        // Keep the same printed price and vary which color pays the generic pip.
        spell.mana_cost.as_mut().unwrap().generic = 1;
        let generic_land = if both {
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)
        } else {
            card(PLAINS, "Plains", CardType::Land, ManaColor::White)
        };
        let generic_land_fixture = fixture_card(&generic_land.id, A, Zone::Battlefield);
        spell.abilities[0].instructions = vec![Operation::ChooseCardsApnap {
            selection: ApnapSelection {
                players: RecipientRef::AllPlayers,
                zone: ApnapZone::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..Default::default()
                },
                count: 1,
                count_expr: None,
                minimum: None,
                alternative_discard: None,
                hidden: false,
                action: ApnapAction::KeepByType {
                    mode: KeepPermanentTypes::FourNonlandTypes,
                    chooser: KeepChoiceActor::ControllerIfBlackAndRedSpent,
                },
            },
        }];
        let mut game = v6_game(
            vec![
                spell,
                card(SWAMP, "Swamp", CardType::Land, ManaColor::Black),
                generic_land,
                card(ELVES, "Held creature", CardType::Creature, ManaColor::Green),
            ],
            vec![
                fixture_card(BOLT, A, Zone::Hand),
                fixture_card(SWAMP, A, Zone::Battlefield),
                generic_land_fixture,
                fixture_card(ELVES, B, Zone::Battlefield),
            ],
        );
        let cast = command(
            &game,
            A,
            |action| matches!(action, Action::Cast { .. }),
            vec![],
        );
        game.submit(&cast).unwrap();
        let paid = crate::game::scheduler::stack(&game.state)
            .last()
            .unwrap()
            .paid_cost
            .as_ref()
            .unwrap();
        assert_eq!(paid.mana_spent[ManaColor::Black.index()], 1);
        assert_eq!(paid.mana_spent[ManaColor::Red.index()], u32::from(both));
        assert_eq!(paid.mana_spent[ManaColor::White.index()], u32::from(!both));
        let mut game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        let seat = if both { A } else { B };
        let creature = stable_object(&game, ELVES);
        let choose = command(
            &game,
            seat,
            |action| matches!(action, Action::Choose),
            vec![choice(
                "keep_creature",
                vec![ChoiceValue::Target {
                    target: Target::Object { object: creature },
                }],
            )],
        );
        let events = game.submit(&choose).unwrap().events;
        assert!(events.iter().any(
            |event| matches!(event.kind, EventKind::PermanentKeptByType {
            seat: B, chooser, permanent, ..
        } if chooser == seat && permanent == creature)
        ));
        assert_eq!(game.state.object(creature).unwrap().zone, Zone::Battlefield);
    }
}
