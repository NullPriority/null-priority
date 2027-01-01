use super::*;

#[test]
fn regeneration_cohort_locks_only_controlled_creature_incarnations_and_restores() {
    let mut spell = card(
        BOLT,
        "Regenerate your creatures",
        CardType::Instant,
        ManaColor::Green,
    );
    spell.mana_cost = Some(fixed_cost(0));
    spell.abilities[0].instructions = vec![Operation::RegenerateControlledCreatures];
    let mut game = v6_game(
        vec![
            spell,
            card(ELVES, "Creature", CardType::Creature, ManaColor::Green),
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        ],
        vec![
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(ELVES, B, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
        ],
    );
    let roster = game
        .state
        .objects_in(A, Zone::Battlefield)
        .iter()
        .filter_map(|id| {
            game.state
                .card(*id)
                .filter(|card| card.definition == ELVES)
                .map(|card| card.reference())
        })
        .collect::<std::collections::BTreeSet<_>>();
    let cmd = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![],
    );
    game.submit(&cmd).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let grants = crate::game::events::journal(&game.state)
        .iter()
        .filter_map(|event| match &event.kind {
            EventKind::RegenerationSourceShieldCreated {
                subject,
                creator: A,
                controlled_creature: Some(facts),
                ..
            } if facts.reference == *subject => Some(*subject),
            _ => None,
        })
        .collect::<std::collections::BTreeSet<_>>();
    assert_eq!(grants, roster);
    assert_eq!(grants.len(), 2);
    assert!(Game::restore(Arc::clone(&game.catalog), game.snapshot()).is_ok());
}

#[test]
fn stat_shrink_exiles_only_the_live_resolving_target() {
    use crate::game::artifacts::instruction::CreatureModifierPlan;
    use crate::game::events::EventKind;
    const SHRINK: &str = "dd510ab3-2250-4f53-8731-130605381b67";
    let mut spell = card(
        SHRINK,
        "Shrink and exile fixture",
        CardType::Instant,
        ManaColor::Black,
    );
    spell.mana_cost = Some(fixed_cost(0));
    spell.abilities[0].targets = vec![TargetRequirement::Creature];
    spell.abilities[0].instructions = vec![Operation::ApplyCreatureModifierPlan {
        plan: CreatureModifierPlan::ShrinkAndExileOnDeath { amount: 5 },
    }];
    let creature = card(
        ELVES,
        "Creature fixture",
        CardType::Creature,
        ManaColor::Green,
    );
    let mut game = v6_game(
        vec![spell, creature],
        vec![
            fixture_card(SHRINK, A, Zone::Hand),
            fixture_card(ELVES, B, Zone::Battlefield),
            fixture_card(ELVES, B, Zone::Battlefield),
        ],
    );
    let [doomed, other]: [_; 2] = game
        .state
        .battlefield()
        .filter(|card| card.definition == ELVES)
        .map(|card| card.reference())
        .collect::<Vec<_>>()
        .try_into()
        .expect("fixture contains both elves");
    let declare = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![target(Target::Object { object: doomed })],
    );
    game.submit(&declare).unwrap();
    pass(&mut game, A);
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let settled = pass(&mut game, B);
    assert_eq!(pass(&mut replay, B).events, settled.events);
    assert_eq!(snapshot(&game), snapshot(&replay));
    assert!(
        settled
            .events
            .iter()
            .any(|row| matches!(row.kind, EventKind::ZoneChanged {
        from: Some(from), origin: Zone::Battlefield, destination: Zone::Exile, ..
    } if from == doomed))
    );
    assert!(game.state.object(other).is_ok());
    assert!(game.state.objects_in(B, Zone::Graveyard).is_empty());
}

#[test]
fn flying_spider_modifier_reads_the_live_creature_subtype() {
    use crate::game::artifacts::{Keyword, instruction::CreatureModifierPlan};
    const FLY: &str = "4993851c-be10-4468-bb07-ebdcf3870355";
    for (subtype, life) in [("Spider", 42), ("Insect", 40)] {
        let mut spell = card(FLY, "Flying fixture", CardType::Instant, ManaColor::White);
        spell.mana_cost = Some(fixed_cost(0));
        spell.abilities[0].targets = vec![TargetRequirement::Creature];
        spell.abilities[0].instructions = vec![Operation::ApplyCreatureModifierPlan {
            plan: CreatureModifierPlan::FlyingAndSpiderLife,
        }];
        let mut creature = card(
            ELVES,
            "Creature recipient",
            CardType::Creature,
            ManaColor::Green,
        );
        creature.subtypes = vec![subtype.into()];
        let mut game = v6_game(
            vec![spell, creature],
            vec![
                fixture_card(FLY, A, Zone::Hand),
                fixture_card(ELVES, B, Zone::Battlefield),
            ],
        );
        let recipient = stable_object(&game, ELVES);
        let cast = command(
            &game,
            A,
            |action| matches!(action, Action::Cast { .. }),
            vec![target(Target::Object { object: recipient })],
        );
        game.submit(&cast).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        let facts =
            crate::game::layers::current_characteristics(&game.state, &game.catalog, recipient)
                .unwrap()
                .unwrap();
        assert_eq!((facts.power, facts.toughness), (Some(4), Some(4)));
        assert!(facts.has_keyword(Keyword::Flying));
        assert_eq!(game.state.player(A).unwrap().life, life);
    }
}

#[test]
fn all_subtypes_base_four_and_flying_preserve_separate_layers() {
    use crate::game::artifacts::{Keyword, instruction::CreatureModifierPlan};
    const SPELL: &str = "7eaec8cc-4631-484d-a218-3989acc148ea";
    let mut spell = card(
        SPELL,
        "Base characteristic fixture",
        CardType::Instant,
        ManaColor::Blue,
    );
    spell.mana_cost = Some(fixed_cost(0));
    spell.abilities[0].targets = vec![TargetRequirement::Creature];
    spell.abilities[0].instructions = vec![Operation::ApplyCreatureModifierPlan {
        plan: CreatureModifierPlan::FlyingAndAllSubtypesBaseFour,
    }];
    let mut game = v6_game(
        vec![
            spell,
            card(ELVES, "Layer target", CardType::Creature, ManaColor::Green),
        ],
        vec![
            fixture_card(SPELL, A, Zone::Hand),
            fixture_card(ELVES, B, Zone::Battlefield),
        ],
    );
    let target_ref = stable_object(&game, ELVES);
    crate::game::layers::add_until_end_of_turn(
        &mut game.state,
        &game.catalog,
        target_ref,
        crate::game::layers::Modifier {
            power: 1,
            ..Default::default()
        },
    )
    .unwrap();
    let cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![target(Target::Object { object: target_ref })],
    );
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let facts =
        crate::game::layers::current_characteristics(&game.state, &game.catalog, target_ref)
            .unwrap()
            .unwrap();
    assert_eq!((facts.power, facts.toughness), (Some(5), Some(4)));
    assert!(facts.all_creature_types && facts.has_keyword(Keyword::Flying));
    let restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(snapshot(&restored), snapshot(&game));
}

#[test]
fn countered_protection_is_frozen_before_proliferate() {
    use crate::game::artifacts::{CounterKind, Keyword};
    use crate::game::events::{self, CounterDirection, ResolvedCounterLeg};
    const PROTECT: &str = "bbbe3d31-8f30-42a1-817e-95c29bf3eca0";
    let mut spell = card(
        PROTECT,
        "Countered protection fixture",
        CardType::Instant,
        ManaColor::Green,
    );
    spell.mana_cost = Some(fixed_cost(0));
    spell.abilities[0].instructions = vec![
        Operation::ProtectCounteredPermanents,
        Operation::Proliferate,
    ];
    let artifact = card(
        STONE,
        "Countered permanent fixture",
        CardType::Artifact,
        ManaColor::Colorless,
    );
    let unmarked = card(
        ELVES,
        "Unmarked fixture",
        CardType::Creature,
        ManaColor::Green,
    );
    let mut game = v6_game(
        vec![spell, artifact, unmarked],
        vec![
            fixture_card(PROTECT, A, Zone::Hand),
            fixture_card(STONE, A, Zone::Battlefield),
            fixture_card(STONE, B, Zone::Battlefield),
            fixture_card(ELVES, A, Zone::Battlefield),
        ],
    );
    let marked: Vec<_> = game
        .state
        .battlefield()
        .filter(|card| card.definition == STONE)
        .map(|card| (card.controller, card.reference()))
        .collect();
    let own = marked.iter().find(|(seat, _)| *seat == A).unwrap().1;
    let foe = marked.iter().find(|(seat, _)| *seat == B).unwrap().1;
    let unmarked = stable_object(&game, ELVES);
    let before = events::prepare_resolved_counters(
        &game.state,
        [own, foe]
            .into_iter()
            .map(|object| ResolvedCounterLeg {
                object,
                counter: CounterKind::Charge,
                direction: CounterDirection::Place,
                amount: 1,
                cause: None,
            })
            .collect(),
    )
    .unwrap();
    events::commit_counters_with_catalog(&mut game.state, &game.catalog, before).unwrap();
    let cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![],
    );
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let select = command(
        &game,
        A,
        |action| *action == Action::Choose,
        vec![choice(
            "proliferate_subjects",
            vec![ChoiceValue::Target {
                target: Target::Object { object: foe },
            }],
        )],
    );
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    game.submit(&select).unwrap();
    replay.submit(&select).unwrap();
    assert_eq!(snapshot(&replay), snapshot(&game));
    assert_eq!(
        game.state.object(foe).unwrap().counters.get("charge"),
        Some(&2)
    );
    for (object, applies) in [(own, true), (foe, false), (unmarked, false)] {
        let facts =
            crate::game::layers::current_characteristics(&game.state, &game.catalog, object)
                .unwrap()
                .unwrap();
        assert_eq!(facts.has_keyword(Keyword::Hexproof), applies);
        assert_eq!(facts.has_keyword(Keyword::Indestructible), applies);
    }
}

#[test]
fn temporary_tap_bounce_requires_grant_and_resolves_after_source_leaves() {
    use crate::game::artifacts::temporary_activation;
    let mut grant = card(
        BOLT,
        "Temporary Bounce Fixture",
        CardType::Instant,
        ManaColor::Blue,
    );
    grant.mana_cost = Some(fixed_cost(0));
    let key = format!("{BOLT}:ability:granted:front:n1");
    grant.abilities[0].id = format!("{BOLT}:spell:front");
    grant.abilities[0].targets = vec![TargetRequirement::Creature];
    grant.abilities[0].instructions = vec![Operation::GrantTemporaryBounceActivation {
        ability: Box::new(temporary_activation::bounce(key.clone())),
    }];
    let response_id = "40000000-0000-0000-0000-000000000031";
    let mut response = card(
        response_id,
        "Response Fixture",
        CardType::Instant,
        ManaColor::Blue,
    );
    response.mana_cost = Some(fixed_cost(0));
    response.abilities[0].targets = vec![TargetRequirement::Creature];
    response.abilities[0].instructions = vec![Operation::ReturnToHand { target: 0 }];
    let mut game = v6_game(
        vec![
            grant,
            response,
            card(
                ISAMARU,
                "Bearer Fixture",
                CardType::Creature,
                ManaColor::White,
            ),
            card(
                ELVES,
                "Target Fixture",
                CardType::Creature,
                ManaColor::Green,
            ),
            card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        ],
        vec![
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(response_id, A, Zone::Hand),
            fixture_card(ISAMARU, A, Zone::Battlefield),
            fixture_card(ELVES, B, Zone::Battlefield),
            fixture_card(FOREST, B, Zone::Battlefield),
        ],
    );
    let source = stable_object(&game, ISAMARU);
    let recipient = stable_object(&game, ELVES);
    let land = stable_object(&game, FOREST);
    let granting_card = stable_object(&game, BOLT);
    let activate = |action: &Action| {
        matches!(action,
        Action::Activate { source: selected, ability } if *selected == source && *ability == key)
    };
    assert!(
        !decision(&game, A)
            .offers
            .iter()
            .any(|offer| activate(&offer.action))
    );

    let cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { source, .. } if *source == granting_card),
        vec![target(Target::Object { object: source })],
    );
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();

    let before = snapshot(&game);
    let bad = command(
        &game,
        A,
        activate,
        vec![target(Target::Object { object: land })],
    );
    assert!(game.submit(&bad).is_err());
    assert_eq!(snapshot(&game), before);
    let paid = command(
        &game,
        A,
        activate,
        vec![target(Target::Object { object: recipient })],
    );
    let transition = game.submit(&paid).unwrap();
    assert!(game.state.object(source).unwrap().tapped);
    assert!(transition.events.iter().any(|row| matches!(&row.kind,
        EventKind::TapChanged { payment: Some(tap), .. } if tap.ability == key && tap.payer == A)));

    let response = stable_object(&game, response_id);
    let bounce_source = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { source, .. } if *source == response),
        vec![target(Target::Object { object: source })],
    );
    game.submit(&bounce_source).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    assert!(game.state.object(source).is_err());

    let mut malformed = serde_json::to_value(game.snapshot()).unwrap();
    malformed["state"]["scheduler"]["stack"][0]["action_announcement"] = serde_json::Value::Null;
    assert!(
        Game::restore(
            Arc::clone(&game.catalog),
            serde_json::from_value(malformed).unwrap()
        )
        .is_err()
    );
    game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    assert!(game.state.object(recipient).is_err());
    assert!(
        game.state
            .cards()
            .any(|card| card.id == recipient.id && card.zone == Zone::Hand && card.owner == B)
    );
    assert!(game.state.object(land).is_ok());
}

#[test]
fn fifth_draw_hand_modifier_applies_once_to_source_and_own_drakes() {
    use crate::game::artifacts::quantity::{
        AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
    };
    use crate::game::artifacts::{ControllerRelation, trigger::PlayerRelation};
    use crate::game::artifacts::{TriggerEvent, fixture_ability};
    use crate::game::events::{Cardinality, SourceRoster, Subscription, Timing};
    const DRAW: &str = "46000000-0000-4000-8000-0000000000a6";
    const SOURCE: &str = "46000000-0000-4000-8000-0000000000a7";
    const DRAKE: &str = "46000000-0000-4000-8000-0000000000a8";
    let mut draw = card(DRAW, "Draw five", CardType::Sorcery, ManaColor::Blue);
    draw.mana_cost = Some(ManaCost {
        generic: 0,
        colored: [0; 6],
    });
    draw.abilities[0].instructions = vec![Operation::Draw { amount: 5 }];
    let mut source = card(
        SOURCE,
        "Drake observer",
        CardType::Creature,
        ManaColor::Blue,
    );
    source.subtypes = vec!["drake".into()];
    source.abilities.push(fixture_ability(
        format!("{SOURCE}:trigger:draw"),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Draw {
                    player: PlayerRelation::Controller,
                    ordinal: Some(5),
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        },
        vec![],
        vec![Operation::ModifySelectionDynamic {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                any_of: vec![
                    ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        is_source: true,
                        ..Default::default()
                    },
                    ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        subtypes_all: vec!["drake".into()],
                        exclude_source: true,
                        ..Default::default()
                    },
                ],
                ..Default::default()
            },
            amount: AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::ControllerHandCount,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Hand],
                        ..Default::default()
                    },
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            },
            keywords: Vec::new(),
        }],
    ));
    let mut drake = card(DRAKE, "Another Drake", CardType::Creature, ManaColor::Blue);
    drake.subtypes = vec!["drake".into()];
    let mut cards = vec![
        fixture_card(DRAW, A, Zone::Hand),
        fixture_card(SOURCE, A, Zone::Battlefield),
        fixture_card(DRAKE, A, Zone::Battlefield),
        fixture_card(DRAKE, B, Zone::Battlefield),
    ];
    cards.extend((0..5).map(|_| fixture_card(PLAINS, A, Zone::Library)));
    let mut game = v6_game(
        vec![
            draw,
            source,
            drake,
            card(PLAINS, "Plains", CardType::Land, ManaColor::White),
        ],
        cards,
    );
    let draw = stable_object(&game, DRAW);
    let cast = command(
        &game,
        A,
        |action| matches!(action,Action::Cast{source,..}if *source==draw),
        vec![],
    );
    game.submit(&cast).unwrap();
    for _ in 0..4 {
        let actor = game.decision_owner().unwrap();
        pass(&mut game, actor);
    }
    assert_eq!(game.state.objects_in(A, Zone::Hand).len(), 5);
    for card in game.state.battlefield() {
        let facts = crate::game::layers::current_characteristics(
            &game.state,
            &game.catalog,
            card.reference(),
        )
        .unwrap()
        .unwrap();
        assert_eq!(facts.power, Some(if card.controller == A { 7 } else { 2 }));
        assert_eq!(facts.toughness, facts.power);
    }
    Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
}
