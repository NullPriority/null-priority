use super::*;

#[test]
fn counter_followup_gives_the_countered_spells_controller_a_restorable_draw_choice() {
    use crate::game::artifacts::instruction::CounterTargetDestination;
    use crate::game::artifacts::recipient::{OptionalControlled, RecipientRef};

    let mut original = card(BOLT, "Target spell", CardType::Instant, ManaColor::Red);
    original.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    let mut counter = card(
        COUNTERSPELL,
        "Counter with controller's choice",
        CardType::Instant,
        ManaColor::Blue,
    );
    counter.abilities[0].targets = vec![TargetRequirement::StackSpell {
        exclude_self: true,
        predicate: None,
    }];
    let controller = RecipientRef::TargetController { slot: 0 };
    counter.abilities[0].instructions = vec![Operation::CounterStackFollowup {
        target: 0,
        destination: CounterTargetDestination::Graveyard,
        guard: None,
        follow_if_uncounterable: true,
        body: vec![Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: controller.clone(),
                body: vec![Operation::DrawFor {
                    amount: 1,
                    recipient: controller,
                }],
            },
        }],
    }];
    let mut game = v6_game(
        vec![
            original,
            counter,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            card(PLAINS, "Island", CardType::Land, ManaColor::Blue),
            card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        ],
        vec![
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(COUNTERSPELL, B, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(PLAINS, B, Zone::Battlefield),
            fixture_card(FOREST, A, Zone::Library),
        ],
    );
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    let first = command(&game, A, cast, vec![]);
    game.submit(&first).unwrap();
    pass(&mut game, A);
    let targeted = crate::game::scheduler::stack(&game.state)[0].id;
    let reply = command(
        &game,
        B,
        cast,
        vec![target(Target::Stack { stack: targeted })],
    );
    game.submit(&reply).unwrap();
    pass(&mut game, B);
    pass(&mut game, A);
    assert_eq!(game.state.objects_in(A, Zone::Graveyard).len(), 1);
    assert_eq!(game.state.objects_in(A, Zone::Hand).len(), 0);
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
    let choice = command(
        &game,
        A,
        |action| *action == Action::Choose,
        vec![choice(
            "optional_effect",
            vec![ChoiceValue::Option { id: "apply".into() }],
        )],
    );
    let wrong = Command {
        pilot: B,
        ..choice.clone()
    };
    reject_unchanged(&mut game, &wrong, ErrorCode::ForeignPilot);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let mut declined = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let mut decline = choice.clone();
    decline.selection.choices[0].values = vec![ChoiceValue::Option { id: "decline".into() }];
    declined.submit(&decline).unwrap();
    assert_eq!(declined.state.objects_in(A, Zone::Graveyard).len(), 1);
    assert_eq!(declined.state.objects_in(A, Zone::Hand).len(), 0);
    assert_eq!(
        game.submit(&choice).unwrap().events,
        restored.submit(&choice).unwrap().events
    );
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(game.state.objects_in(A, Zone::Hand).len(), 1);
    assert_eq!(game.state.objects_in(B, Zone::Hand).len(), 0);
}

#[test]
fn optional_stack_retarget_replays_the_changed_occurrence_without_new_payment() {
    let mut spell = card(
        BOLT,
        "Original targeted spell",
        CardType::Instant,
        ManaColor::Red,
    );
    spell.abilities[0].targets = vec![TargetRequirement::Player];
    spell.abilities[0].instructions = vec![Operation::Damage {
        target: 0,
        amount: 1,
    }];
    let mut redirect = card(
        COUNTERSPELL,
        "Optional target change",
        CardType::Instant,
        ManaColor::Blue,
    );
    redirect.abilities[0].targets = vec![TargetRequirement::StackSpell {
        exclude_self: true,
        predicate: None,
    }];
    redirect.abilities[0].instructions = vec![Operation::ChooseNewStackTargets];
    let mut game = v6_game(
        vec![
            spell,
            redirect,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            card(PLAINS, "Island", CardType::Land, ManaColor::Blue),
        ],
        vec![
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(COUNTERSPELL, B, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(PLAINS, B, Zone::Battlefield),
        ],
    );
    let casts = |action: &Action| matches!(action, Action::Cast { .. });
    let first = command(&game, A, casts, vec![target(Target::Player { seat: B })]);
    game.submit(&first).unwrap();
    let original = &crate::game::scheduler::stack(&game.state)[0];
    let stack = original.id;
    let paid = original.paid_cost.clone();
    pass(&mut game, A);
    let second = command(&game, B, casts, vec![target(Target::Stack { stack })]);
    game.submit(&second).unwrap();
    pass(&mut game, B);
    pass(&mut game, A);
    let reply = |game: &Game, slot, choice_target| {
        command(
            game,
            B,
            |action| *action == Action::Choose,
            vec![choice(
                slot,
                vec![ChoiceValue::Target {
                    target: choice_target,
                }],
            )],
        )
    };
    let invalid = reply(&game, "new_target_0", Target::Player { seat: B });
    let before = snapshot(&game);
    assert!(game.submit(&invalid).is_err());
    assert_eq!(snapshot(&game), before);
    let mut reopened = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let valid = reply(&game, "new_target_0", Target::Player { seat: A });
    assert_eq!(
        game.submit(&valid).unwrap().events,
        reopened.submit(&valid).unwrap().events
    );
    let live = &crate::game::scheduler::stack(&game.state)[0];
    assert_eq!(live.id, stack);
    assert_eq!(live.object.targets, [Target::Player { seat: A }]);
    assert_eq!(live.paid_cost, paid);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    assert_eq!(restored.state.player(A).unwrap().life, 39);
    assert_eq!(restored.state.player(B).unwrap().life, 40);
}

#[test]
fn creature_addendum_reads_the_actual_main_phase_cast_receipt() {
    use crate::game::artifacts::Keyword;
    use crate::game::artifacts::instruction::CreatureCohortModifierPlan;
    let mut spell = card(BOLT, "Combat addendum", CardType::Instant, ManaColor::Green);
    spell.abilities[0].instructions = vec![Operation::ApplyCreatureCohortModifierPlan {
        plan: CreatureCohortModifierPlan::IndestructibleWithMainPhaseGrowth,
    }];
    let mut game = v6_game(
        vec![
            spell,
            card(FOREST, "Forest", CardType::Land, ManaColor::Green),
            card(ISAMARU, "Creature", CardType::Creature, ManaColor::White),
        ],
        vec![
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(FOREST, A, Zone::Battlefield),
            fixture_card(ISAMARU, A, Zone::Battlefield),
            fixture_card(ISAMARU, B, Zone::Battlefield),
        ],
    );
    let cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![],
    );
    game.submit(&cast).unwrap();
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    for creature in restored
        .state
        .battlefield()
        .filter(|object| object.definition == ISAMARU)
    {
        let mine = creature.controller == A;
        let facts = crate::game::layers::current_characteristics(
            &restored.state,
            &restored.catalog,
            creature.reference(),
        )
        .unwrap()
        .unwrap();
        assert_eq!(creature.counters.get("+1/+1"), mine.then_some(&1));
        assert_eq!(facts.has_keyword(Keyword::Indestructible), mine);
        assert_eq!(facts.has_keyword(Keyword::Vigilance), mine);
    }
}

#[test]
fn creature_destruction_preserves_omitted_optional_graveyard_role_through_resolution() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    let mut spell = card(
        BOLT,
        "Ordered creature destruction",
        CardType::Instant,
        ManaColor::Green,
    );
    let first = TargetGroup::new(
        TargetGroupId(0),
        TargetRequirement::Creature,
        TargetCount::Fixed(1),
    );
    let second = TargetGroup::new(
        TargetGroupId(1),
        TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_any: vec![CardType::Creature],
                ..Default::default()
            },
            maximum_mana_value: None,
        },
        TargetCount::up_to(1),
    );
    spell.abilities[0].target_groups = vec![first, second];
    spell.abilities[0].instructions = vec![
        Operation::Destroy { target: 0 },
        Operation::ReturnToHand { target: 1 },
    ];
    let mut game = v6_game(
        vec![
            spell,
            card(FOREST, "Forest", CardType::Land, ManaColor::Green),
            card(ISAMARU, "Creature", CardType::Creature, ManaColor::Green),
        ],
        vec![
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(FOREST, A, Zone::Battlefield),
            fixture_card(ISAMARU, A, Zone::Graveyard),
            fixture_card(ISAMARU, B, Zone::Battlefield),
        ],
    );
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    let offer = decision(&game, A)
        .offers
        .into_iter()
        .find(|offer| cast(&offer.action))
        .unwrap();
    let first = offer
        .choices
        .iter()
        .find(|slot| slot.id == "target_group_0")
        .unwrap();
    let second = offer
        .choices
        .iter()
        .find(|slot| slot.id == "target_group_1")
        .unwrap();
    assert_eq!((first.min, first.max), (1, 1));
    assert_eq!((second.min, second.max), (0, 1));
    let order = command(
        &game,
        A,
        cast,
        vec![choice("target_group_0", first.options.clone())],
    );
    game.submit(&order).unwrap();
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    assert_eq!(restored.state.objects_in(B, Zone::Graveyard).len(), 1);
    assert_eq!(
        restored
            .state
            .objects_in(A, Zone::Graveyard)
            .iter()
            .filter(|id| restored
                .state
                .card(**id)
                .is_some_and(|card| card.definition == ISAMARU))
            .count(),
        1
    );
}

#[test]
fn loyalty_land_destruction_targets_a_player_and_resolves_after_restore() {
    use crate::game::artifacts::recipient::{DestructionBatch, RecipientRef, RegenerationPolicy};
    use crate::game::artifacts::{ActivationAccess, fixture_ability, fixture_catalog_v6};

    let id = "40000000-0000-0000-0000-000000000094";
    let mut walker = v6_card(
        id,
        "Land Destruction Fixture",
        CardType::Planeswalker,
        ManaColor::Blue,
        Some(fixed_cost(3)),
    );
    let mut ability = fixture_ability(
        format!("{id}:land-destruction"),
        AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Sorcery,
                cost: ActivationCost {
                    mana: fixed_cost(0),
                    tap_source: false,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    energy_payment: 0,
                    loyalty_delta: Some(-2),
                    crew_power: None,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: Default::default(),
            },
        },
        vec![TargetRequirement::Player],
        vec![Operation::DestructionBatch {
            batch: DestructionBatch {
                recipients: RecipientRef::BattlefieldControlledByTarget {
                    slot: 0,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Land],
                        ..Default::default()
                    },
                },
                regeneration: RegenerationPolicy::Allowed,
            },
        }],
    );
    let mut invalid = walker.clone();
    ability.targets = vec![TargetRequirement::Creature];
    invalid.abilities.push(ability.clone());
    assert!(fixture_catalog_v6(vec![invalid]).is_err());
    ability.targets = vec![TargetRequirement::Player];
    walker.abilities.push(ability);

    let forest = card(FOREST, "Forest", CardType::Land, ManaColor::Green);
    let creature = card(
        ISAMARU,
        "Creature Fixture",
        CardType::Creature,
        ManaColor::White,
    );
    let catalog = Arc::new(fixture_catalog_v6(vec![walker, forest, creature]).unwrap());
    let mut stolen = fixture_card(FOREST, A, Zone::Battlefield);
    stolen.controller = B;
    let mut state = State::from_fixture(
        &catalog,
        Fixture {
            game_id: "loyalty-land-destruction".into(),
            seed: 950,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Player {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: vec![
                fixture_card(id, A, Zone::Battlefield),
                stolen,
                fixture_card(FOREST, A, Zone::Battlefield),
                fixture_card(FOREST, B, Zone::Battlefield),
                fixture_card(ISAMARU, B, Zone::Battlefield),
            ],
        },
    )
    .unwrap();
    let source = state
        .cards()
        .find(|card| card.definition == id)
        .unwrap()
        .reference();
    state.add_counters(source, "loyalty", 3).unwrap();
    let mut game =
        Game::initialize(catalog, state, crate::game::scheduler::initialize_fixture).unwrap();
    let chosen_lands: Vec<_> = game
        .state
        .battlefield()
        .filter(|card| card.definition == FOREST && card.controller == B)
        .map(|card| card.reference())
        .collect();
    assert_eq!(chosen_lands.len(), 2);

    let activate = |action: &Action| {
        matches!(action, Action::Activate {
        source: object, ability,
    } if *object == source && ability.ends_with(":land-destruction"))
    };
    let before = snapshot(&game);
    let invalid = command(
        &game,
        A,
        activate,
        vec![target(Target::Object {
            object: chosen_lands[0],
        })],
    );
    assert!(game.submit(&invalid).is_err());
    assert_eq!(snapshot(&game), before);

    let order = command(&game, A, activate, vec![target(Target::Player { seat: B })]);
    game.submit(&order).unwrap();
    assert_eq!(game.state.counter_count(source, "loyalty").unwrap(), 1);
    let mut forged = serde_json::to_value(game.snapshot()).unwrap();
    forged["state"]["scheduler"]["stack"][0]["paid_cost"]["counter"]["amount"] =
        serde_json::json!(1);
    assert!(
        Game::restore(
            Arc::clone(&game.catalog),
            serde_json::from_value(forged).unwrap(),
        )
        .is_err()
    );
    let mut game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut game, A);
    let result = pass(&mut game, B);
    for land in chosen_lands {
        assert!(
            result
                .events
                .iter()
                .any(|event| matches!(event.kind, EventKind::ZoneChanged {
            from: Some(object), destination: Zone::Graveyard, ..
        } if object == land))
        );
    }
    assert_eq!(
        game.state
            .battlefield()
            .filter(|card| card.definition == FOREST)
            .count(),
        1
    );
    assert!(
        game.state
            .battlefield()
            .any(|card| card.definition == ISAMARU)
    );
}
