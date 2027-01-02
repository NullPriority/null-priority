#[allow(unused_imports)] use crate::game::ext_prelude::*;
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

    use crate::game::scheduler::{SchedulerEvent, placement::historical_spell_targets_match};
    let rows = events::journal(&restored.state);
    let placed = rows.iter().find(|event| matches!(event.kind,
        EventKind::Scheduler(SchedulerEvent::StackAdded { stack: id, .. }) if id == stack
    )).unwrap();
    let changed = rows.iter().find(|event| matches!(event.kind,
        EventKind::Scheduler(SchedulerEvent::StackTargetsChanged { stack: id, .. }) if id == stack
    )).unwrap();
    let resolved = rows.iter().find(|event| matches!(event.kind,
        EventKind::Scheduler(SchedulerEvent::StackResolved { stack: id }) if id == stack
    )).unwrap();
    let initial = [Target::Player { seat: B }];
    let final_targets = [Target::Player { seat: A }];
    let at = |receipt, expected: &[Target]| historical_spell_targets_match(
        &restored.catalog, &restored.state, placed, receipt, &initial, expected,
    );
    assert!(at(changed.id, &initial));
    assert!(!at(changed.id, &final_targets));
    assert!(at(resolved.id, &final_targets));
    assert!(!at(resolved.id, &initial));
}

#[test]
fn source_directed_stack_redirect_preserves_the_original_payer_and_restores() {
    use crate::game::artifacts::{ActivationAccess, ActivationResult, ActivationSpec};

    const OTHER: &str = "974868c9-8b39-41da-8862-054014357a5a";
    let mut spell = card(BOLT, "Original targeted spell", CardType::Instant, ManaColor::Red);
    spell.abilities[0].targets = vec![TargetRequirement::Creature];
    spell.abilities[0].instructions = vec![Operation::Damage { target: 0, amount: 1 }];
    let mut source = card(ISAMARU, "Redirecting permanent", CardType::Creature, ManaColor::Blue);
    let mut activation = ActivationSpec::from_v1(ManaColor::Blue);
    activation.access = ActivationAccess::BattlefieldController;
    activation.result = ActivationResult::Stack;
    activation.cost.tap_source = false;
    activation.cost.life_payment = 1;
    let activated = format!("{ISAMARU}:ab1");
    source.abilities.push(crate::game::artifacts::fixture_ability(
        activated.clone(), AbilityKind::Activated { activation },
        vec![TargetRequirement::StackSpellOrAbility { exclude_self: true, predicate: None }],
        vec![Operation::RedirectStackTargetToSource { optional: false }],
    ));
    let mut victim = card(OTHER, "First target", CardType::Creature, ManaColor::Red);
    victim.toughness = Some(3);
    let mut game = v6_game(
        vec![spell, source, victim, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)],
        vec![fixture_card(BOLT, A, Zone::Hand), fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(OTHER, A, Zone::Battlefield), fixture_card(ISAMARU, B, Zone::Battlefield)],
    );
    let find = |game: &Game, definition: &str| game.state.battlefield()
        .find(|card| card.definition == definition).unwrap().reference();
    let original_target = find(&game, OTHER);
    let redirected = find(&game, ISAMARU);
    let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }),
        vec![target(Target::Object { object: original_target })]);
    game.submit(&cast).unwrap();
    let item = &crate::game::scheduler::stack(&game.state)[0];
    let stack = item.id;
    let paid = item.paid_cost.clone();
    pass(&mut game, A);
    let respond = command(&game, B, |action| matches!(action, Action::Activate { ability, .. } if *ability == activated),
        vec![target(Target::Stack { stack })]);
    game.submit(&respond).unwrap();
    pass(&mut game, B);
    pass(&mut game, A);
    let select = |game: &Game, ordinal| command(game, B, |action| *action == Action::Choose,
        vec![choice("source_redirect_occurrence", vec![ChoiceValue::Option { id: format!("occurrence_{ordinal}") }])]);
    let before = snapshot(&game);
    assert!(game.submit(&select(&game, 1)).is_err());
    assert_eq!(snapshot(&game), before);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let change = select(&restored, 0);
    restored.submit(&change).unwrap();
    let item = &crate::game::scheduler::stack(&restored.state)[0];
    assert_eq!(item.paid_cost, paid);
    assert_eq!(item.object.targets, [Target::Object { object: redirected }]);
    let mut restored = Game::restore(Arc::clone(&restored.catalog), restored.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    assert_eq!(restored.state.object(original_target).unwrap().marked_damage, 0);
    assert_eq!(restored.state.object(redirected).unwrap().marked_damage, 1);
}

#[test]
fn optional_retarget_rebinds_a_same_owner_group_without_replacing_paid_cost() {
    use crate::game::artifacts::{ActivationAccess, ActivationResult, ActivationSpec, TargetGroup};
    let mut remover = card(ISAMARU, "Grouped activation", CardType::Creature, ManaColor::Blue);
    let mut activation = ActivationSpec::from_v1(ManaColor::Blue);
    activation.result = ActivationResult::Stack;
    activation.access = ActivationAccess::BattlefieldController;
    activation.cost.tap_source = false;
    activation.cost.life_payment = 1;
    let ability = format!("{ISAMARU}:ab1");
    let mut program = crate::game::artifacts::fixture_ability(
        ability.clone(), AbilityKind::Activated { activation }, vec![],
        vec![Operation::ExileTargets { targets: vec![0, 1] }],
    );
    program.target_groups = vec![TargetGroup::same_owner_graveyard_cards(2)];
    remover.abilities.push(program);
    let mut redirect = card(COUNTERSPELL, "Stack redirect", CardType::Instant, ManaColor::Blue);
    redirect.abilities[0].targets = vec![TargetRequirement::StackSpellOrAbility {
        exclude_self: true, predicate: None,
    }];
    redirect.abilities[0].instructions = vec![Operation::ChooseNewStackTargets];
    let mut game = v6_game(
        vec![remover, redirect, card(PLAINS, "Island", CardType::Land, ManaColor::Blue)],
        vec![fixture_card(ISAMARU, A, Zone::Battlefield),
            fixture_card(PLAINS, A, Zone::Graveyard), fixture_card(PLAINS, A, Zone::Graveyard),
            fixture_card(PLAINS, B, Zone::Graveyard), fixture_card(PLAINS, B, Zone::Graveyard),
            fixture_card(COUNTERSPELL, B, Zone::Hand), fixture_card(PLAINS, B, Zone::Battlefield)],
    );
    let targets = |game: &Game, seat| game.state.objects_in(seat, Zone::Graveyard).iter()
        .map(|&id| Target::Object { object: game.state.card(id).unwrap().reference() }).collect::<Vec<_>>();
    let own = targets(&game, A);
    let theirs = targets(&game, B);
    let selection = choice("target_group_0", own.iter().copied().map(|target| ChoiceValue::Target { target }).collect());
    let activate = command(&game, A, |action| matches!(action, Action::Activate { ability: actual, .. } if actual == &ability),
        vec![selection]);
    game.submit(&activate).unwrap();
    let original = &crate::game::scheduler::stack(&game.state)[0];
    let stack = original.id;
    let paid = original.paid_cost.clone();
    pass(&mut game, A);
    let cast = command(&game, B, |action| matches!(action, Action::Cast { .. }), vec![target(Target::Stack { stack })]);
    game.submit(&cast).unwrap();
    pass(&mut game, B);
    pass(&mut game, A);
    let retarget = |game: &Game, all: bool| {
        let mut choices = vec![choice("new_target_0", vec![ChoiceValue::Target { target: theirs[0] }])];
        if all { choices.push(choice("new_target_1", vec![ChoiceValue::Target { target: theirs[1] }])); }
        command(game, B, |action| *action == Action::Choose, choices)
    };
    let before = snapshot(&game);
    assert!(game.submit(&retarget(&game, false)).is_err());
    assert_eq!(snapshot(&game), before);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let reply = retarget(&restored, true);
    restored.submit(&reply).unwrap();
    let live = &crate::game::scheduler::stack(&restored.state)[0];
    assert_eq!(live.paid_cost, paid);
    assert_eq!(live.object.targets, theirs);
    let mut forged = serde_json::to_value(restored.snapshot()).unwrap();
    let change = forged["state"]["events"]["journal"].as_array_mut().unwrap().iter_mut()
        .find(|row| row["kind"]["data"]["kind"] == "stack_targets_changed").unwrap();
    change["kind"]["data"].as_object_mut().unwrap().remove("rebound_groups");
    assert!(Game::restore(Arc::clone(&restored.catalog), serde_json::from_value(forged).unwrap()).is_err());
    let mut restored = Game::restore(Arc::clone(&restored.catalog), restored.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    assert_eq!(restored.state.objects_in(B, Zone::Exile).len(), 2);
    assert_eq!(restored.state.objects_in(A, Zone::Graveyard).len(), 2);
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

#[test]
fn virtuous_role_entry_targets_and_scales_after_restore() {
    use crate::game::artifacts::continuous::QualifiedContinuousModifier;
    use crate::game::artifacts::{
        ControllerRelation, ObjectPredicate, TokenDefinition, TriggerEvent, fixture_ability,
        fixture_catalog_v6_with_tokens,
    };
    use crate::game::events::{
        AttackSubject, Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming,
    };

    let mut creator = card(ELVES, "Role creator", CardType::Creature, ManaColor::White);
    let ability = format!("{ELVES}:trigger:front:n1");
    let token = format!("token:{ability}:0");
    let scope = |timing| Subscription {
        source: SourceRoster::Battlefield,
        timing,
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: None,
    };
    creator.abilities.push(fixture_ability(
        ability.clone(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscriptions(vec![
                scope(Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Source,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..Default::default()
                    },
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                }),
                scope(Timing::Attack {
                    subject: AttackSubject::Source,
                }),
            ]),
        },
        vec![TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                exclude_source: true,
                types_any: vec![CardType::Creature],
                ..Default::default()
            },
        }],
        vec![Operation::CreateAttachedRoleToken {
            token: token.clone(),
            target: 0,
        }],
    ));
    let roles = |power_per: i32| {
        let mut quantity = crate::game::artifacts::virtuous_role_quantity();
        quantity.power_per = power_per;
        let modifier: QualifiedContinuousModifier = serde_json::from_value(serde_json::json!({
            "base": {
                "recipients": {"kind": "attached_object", "predicate":
                    crate::game::artifacts::attachment::creature_predicate(ControllerRelation::Any, false)},
                "modifier": {"power":0,"toughness":0}
            },
            "quantity": quantity
        })).unwrap();
        TokenDefinition {
            id: token.clone(),
            parent_card: ELVES.into(),
            parent_ability: ability.clone(),
            definition_sha256: String::new(),
            instruction_path: None,
            name: "Virtuous".into(),
            card_types: vec![CardType::Enchantment],
            legendary: false,
            subtypes: vec!["aura".into(), "role".into()],
            colors: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            abilities: vec![fixture_ability(
                format!("{token}:role:modifier"),
                AbilityKind::QualifiedContinuous { modifier },
                vec![],
                vec![],
            )],
        }
    };
    let cards = vec![
        creator,
        card(ISAMARU, "Host", CardType::Creature, ManaColor::White),
        card(
            BOLT,
            "Existing enchantment",
            CardType::Enchantment,
            ManaColor::White,
        ),
        card(PLAINS, "Plains", CardType::Land, ManaColor::White),
    ];
    assert!(fixture_catalog_v6_with_tokens(cards.clone(), vec![roles(2)]).is_err());
    let catalog = Arc::new(fixture_catalog_v6_with_tokens(cards, vec![roles(1)]).unwrap());
    let mut game = Game::from_checked_fixture(
        catalog,
        Fixture {
            game_id: "virtuous-role".into(),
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
                fixture_card(ELVES, A, Zone::Hand),
                fixture_card(ISAMARU, A, Zone::Battlefield),
                fixture_card(BOLT, A, Zone::Battlefield),
                fixture_card(BOLT, B, Zone::Battlefield),
                fixture_card(PLAINS, A, Zone::Battlefield),
            ],
        },
    )
    .unwrap();

    let cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![],
    );
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let host = stable_object(&game, ISAMARU);
    let creator = stable_object(&game, ELVES);
    let pick = |action: &Action| matches!(action, Action::ChooseTriggerTargets { .. });
    let bad = command(
        &game,
        A,
        pick,
        vec![target(Target::Object { object: creator })],
    );
    reject_unchanged(&mut game, &bad, ErrorCode::InvalidSelection);
    let good = command(
        &game,
        A,
        pick,
        vec![target(Target::Object { object: host })],
    );
    game.submit(&good).unwrap();
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for seat in [A, B] {
        assert_eq!(pass(&mut game, seat).events, pass(&mut replay, seat).events);
    }
    let facts = current_characteristics(&replay.state, &replay.catalog, host)
        .unwrap()
        .unwrap();
    assert_eq!((facts.power, facts.toughness), (Some(4), Some(4)));
    assert_eq!(replay.state.object(host).unwrap().attachments.len(), 1);
    Game::restore(Arc::clone(&replay.catalog), replay.snapshot()).unwrap();
}

#[test]
fn role_control_spell_keeps_the_optional_host_independent_after_restore() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::continuous::{ContinuousModifier, RecipientBinding};
    use crate::game::artifacts::quantity::AmountExpr;
    use crate::game::artifacts::recipient::{CompanionGain, LifeBatch, RecipientRef};
    use crate::game::artifacts::{
        ControllerRelation, ObjectPredicate, TokenDefinition, TriggerEvent, fixture_ability,
        fixture_catalog_v6_with_tokens,
    };
    use crate::game::events::{
        Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming,
    };
    use crate::game::layers::Modifier;

    let mut creator = card(BOLT, "Control and Role", CardType::Sorcery, ManaColor::Red);
    let ability = creator.abilities[0].id.clone();
    let token = format!("token:{ability}:1");
    let group = |i, count| TargetGroup::new(TargetGroupId(i), TargetRequirement::Creature, count);
    creator.abilities[0].target_groups = vec![
        group(0, TargetCount::Fixed(1)),
        group(1, TargetCount::up_to(1)),
    ];
    creator.abilities[0].instructions = vec![
        Operation::GainControlAnnouncedCreatures,
        Operation::CreateAttachedRoleToken {
            token: token.clone(),
            target: 1,
        },
    ];
    let modifier = AbilityKind::Continuous {
        modifier: ContinuousModifier {
            recipients: RecipientBinding::AttachedObject {
                predicate: crate::game::artifacts::attachment::creature_predicate(
                    ControllerRelation::Any,
                    false,
                ),
            },
            modifier: Modifier {
                power: 1,
                toughness: 1,
                ..Default::default()
            },
        },
    };
    let token = TokenDefinition {
        id: token.clone(),
        parent_card: BOLT.into(),
        parent_ability: ability,
        definition_sha256: String::new(),
        instruction_path: None,
        name: "Wicked".into(),
        card_types: vec![CardType::Enchantment],
        legendary: false,
        subtypes: vec!["aura".into(), "role".into()],
        colors: vec![],
        power: None,
        toughness: None,
        keywords: vec![],
        abilities: vec![
            fixture_ability(format!("{token}:role:modifier"), modifier, vec![], vec![]),
            fixture_ability(
                format!("{token}:role:departure"),
                AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        cardinality: Cardinality::EachMember,
                        timing: Timing::Zone {
                            transition: ZoneTiming::PutIntoGraveyard,
                            subject: SubjectRelation::Source,
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                ..Default::default()
                            },
                            token: None,
                            mana_value_at_most: None,
                            equipped: None,
                        },
                        limit: None,
                        intervening: None,
                    }),
                },
                vec![],
                vec![Operation::LifeBatch {
                    batch: LifeBatch {
                        amount: AmountExpr::Fixed(1),
                        losers: RecipientRef::Opponents,
                        gain: CompanionGain::None,
                    },
                }],
            ),
        ],
    };
    let mut wrong = creator.clone();
    wrong.abilities[0].target_groups[1].requirement = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_any: vec![CardType::Land],
            ..Default::default()
        },
    };
    assert!(fixture_catalog_v6_with_tokens(vec![wrong], vec![token.clone()]).is_err());
    let mut removal = card(COUNTERSPELL, "Removal", CardType::Instant, ManaColor::Red);
    removal.abilities[0].targets = vec![TargetRequirement::Creature];
    removal.abilities[0].instructions = vec![Operation::Destroy { target: 0 }];
    let catalog = Arc::new(
        fixture_catalog_v6_with_tokens(
            vec![
                creator,
                removal,
                card(
                    ELVES,
                    "Control target",
                    CardType::Creature,
                    ManaColor::Green,
                ),
                card(ISAMARU, "Role host", CardType::Creature, ManaColor::White),
                card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            ],
            vec![token],
        )
        .unwrap(),
    );

    for respond in [false, true] {
        let mut game = Game::from_checked_fixture(
            Arc::clone(&catalog),
            Fixture {
                game_id: "independent-role-control".into(),
                seed: 981,
                first_player: A,
                config: GameConfig::default(),
                players: [A, B]
                    .map(|seat| FixturePlayer {
                        label: format!("Pilot {}", seat.0),
                        life: 40,
                    })
                    .to_vec(),
                cards: vec![
                    fixture_card(BOLT, A, Zone::Hand),
                    fixture_card(COUNTERSPELL, B, Zone::Hand),
                    fixture_card(ELVES, B, Zone::Battlefield),
                    fixture_card(ISAMARU, B, Zone::Battlefield),
                    fixture_card(MOUNTAIN, A, Zone::Battlefield),
                    fixture_card(MOUNTAIN, B, Zone::Battlefield),
                ],
            },
        )
        .unwrap();
        let control = stable_object(&game, ELVES);
        let host = stable_object(&game, ISAMARU);
        let select = |group, object| {
            choice(
                group,
                vec![ChoiceValue::Target {
                    target: Target::Object { object },
                }],
            )
        };
        let cast = command(
            &game,
            A,
            |action| matches!(action, Action::Cast { .. }),
            vec![
                select("target_group_0", control),
                select("target_group_1", host),
            ],
        );
        game.submit(&cast).unwrap();
        if respond {
            pass(&mut game, A);
            let answer = command(
                &game,
                B,
                |action| matches!(action, Action::Cast { .. }),
                vec![target(Target::Object { object: control })],
            );
            game.submit(&answer).unwrap();
            pass(&mut game, B);
            pass(&mut game, A);
            assert!(game.state.object(control).is_err());
        }
        let mut replay = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
        for seat in [A, B] {
            assert_eq!(pass(&mut game, seat).events, pass(&mut replay, seat).events);
        }
        if !respond {
            assert_eq!(replay.state.object(control).unwrap().controller, A);
            let current = current_characteristics(&replay.state, &replay.catalog, control)
                .unwrap()
                .unwrap();
            assert!(current.has_keyword(crate::game::artifacts::Keyword::Haste));
        }
        assert_eq!(replay.state.object(host).unwrap().controller, B);
        assert_eq!(replay.state.object(host).unwrap().attachments.len(), 1);
        Game::restore(Arc::clone(&catalog), replay.snapshot()).unwrap();
    }
}
