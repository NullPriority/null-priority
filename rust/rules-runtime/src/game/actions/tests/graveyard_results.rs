use super::*;

#[test]
fn manifest_dread_equipment_retains_attachment_through_the_paid_face_up_action() {
    use crate::game::artifacts::{TriggerEvent, fixture_ability};
    use crate::game::state::AttachmentTarget;
    let mut equipment = v6_card(
        STONE,
        "Manifest equipment fixture",
        CardType::Artifact,
        ManaColor::Colorless,
        Some(fixed_cost(0)),
    );
    equipment.subtypes.push("Equipment".into());
    equipment.abilities.push(fixture_ability(
        format!("{STONE}:trigger:front:n1"),
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        vec![],
        vec![Operation::ManifestDreadAttachSource],
    ));
    let mut game = v6_game(
        vec![
            equipment,
            card(
                TURN_TEST_CARD,
                "Paid face-up target",
                CardType::Creature,
                ManaColor::Red,
            ),
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        ],
        vec![
            fixture_card(STONE, A, Zone::Hand),
            fixture_card(TURN_TEST_CARD, A, Zone::Library),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
        ],
    );
    let cast = command(&game, A, |a| matches!(a, Action::Cast { .. }), vec![]);
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    pass(&mut game, A);
    pass(&mut game, B);
    let source = stable_object(&game, STONE);
    let target = stable_object(&game, TURN_TEST_CARD);
    assert!(game.state.object(target).unwrap().face_down);
    assert_eq!(
        game.state.object(source).unwrap().attached_to,
        Some(AttachmentTarget::Object(target))
    );
    let turn = command(&game, A, turn_witness_action, vec![]);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(
        restored.submit(&turn).unwrap().events,
        game.submit(&turn).unwrap().events
    );
    assert_eq!(snapshot(&restored), snapshot(&game));
    assert!(!game.state.object(target).unwrap().face_down);
    assert_eq!(
        game.state.object(source).unwrap().attached_to,
        Some(AttachmentTarget::Object(target))
    );
}

#[test]
fn granted_flashback_targets_or_snapshots_exact_objects_and_pays_then_exiles() {
    use crate::game::artifacts::instruction::CastPermissionGrant;
    const GRANT: &str = "b2d54e4a-14ca-47da-a339-a5cf6b424d7d";
    const LATE: &str = "b2d54e4a-14ca-47da-a339-a5cf6b424d7e";
    for targeted in [true, false] {
        let mut grant = card(
            GRANT,
            "Graveyard permission",
            CardType::Sorcery,
            ManaColor::Red,
        );
        grant.mana_cost = Some(ManaCost {
            generic: 0,
            colored: [0; 6],
        });
        if targeted {
            grant.abilities[0].targets = vec![TargetRequirement::OwnGraveyard {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_any: vec![CardType::Instant, CardType::Sorcery],
                    ..Default::default()
                },
                maximum_mana_value: None,
            }];
        }
        grant.abilities[0].instructions = vec![Operation::GrantCastPermission {
            grant: CastPermissionGrant::GrantOwnGraveyardFlashback {
                target: targeted.then_some(0),
            },
        }];
        let mut spell = card(
            BOLT,
            "Spell from the graveyard",
            CardType::Sorcery,
            ManaColor::Red,
        );
        spell.abilities[0].targets.clear();
        spell.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
        let mut late = card(
            LATE,
            "Later graveyard spell",
            CardType::Sorcery,
            ManaColor::Red,
        );
        late.abilities[0].targets.clear();
        late.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
        let mut game = v6_game(
            vec![
                grant,
                spell,
                late,
                card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            ],
            vec![
                fixture_card(GRANT, A, Zone::Hand),
                fixture_card(BOLT, A, Zone::Graveyard),
                fixture_card(LATE, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
            ],
        );
        let subject = stable_object(&game, BOLT);
        let grant_ref = stable_object(&game, GRANT);
        let for_subject = |action: &Action| matches!(action, Action::Cast { source, .. } if source.id == subject.id);
        assert!(
            !decision(&game, A)
                .offers
                .iter()
                .any(|offer| for_subject(&offer.action))
        );
        let select = if targeted {
            vec![choice(
                "target_0",
                vec![ChoiceValue::Target {
                    target: Target::Object { object: subject },
                }],
            )]
        } else {
            vec![]
        };
        let grant_cast = command(
            &game,
            A,
            |action| matches!(action, Action::Cast { source, .. } if *source == grant_ref),
            select,
        );
        game.submit(&grant_cast).unwrap();
        pass(&mut game, A);
        let result = pass(&mut game, B);
        assert!(result.events.iter().any(
            |row| matches!(&row.kind, EventKind::GraveyardFlashbackGranted {
            actor: A, cards, ..
        } if cards == &[subject])
        ));
        let late_ref = stable_object(&game, LATE);
        let movement =
            ZoneProposal::for_object(&game.state, late_ref, Zone::Graveyard, None).unwrap();
        move_zone(&mut game.state, &game.catalog, movement).unwrap();
        let offers = decision(&game, A).offers;
        assert!(offers.iter().all(|offer| !matches!(&offer.action,
            Action::Cast { source, .. } if source.id == late_ref.id)));
        assert!(offers.iter().any(|offer| for_subject(&offer.action)
            && offered_cast_route(offer) == Some(OfferedCastRoute::GrantedFlashback)));

        let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let cast = command(&game, A, for_subject, vec![]);
        assert_eq!(
            game.submit(&cast).unwrap().events,
            replay.submit(&cast).unwrap().events
        );
        let stack = crate::game::scheduler::stack(&game.state);
        assert_eq!(
            stack[0].paid_cost.as_ref().unwrap().declaration.cast_method,
            CastMethod::GrantedFlashback
        );
        assert_eq!(
            stack[0].paid_cost.as_ref().unwrap().mana_spent,
            [0, 0, 0, 1, 0, 0]
        );
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut restored, A);
        pass(&mut restored, B);
        assert_eq!(restored.state.card(subject.id).unwrap().zone, Zone::Exile);
        assert_eq!(restored.state.player(A).unwrap().life, 41);
    }
}

#[test]
fn secondary_split_spell_surveils_privately_then_returns_current_own_graveyard_creature() {
    use crate::game::artifacts::instruction::{
        ChooseGraveyardReturnSpec, GraveyardReturnActor, GraveyardReturnDestination,
    };
    use crate::game::artifacts::library::LibraryInstruction;
    use crate::game::artifacts::{CardFaceDefinition, CardLayout};

    let mut split = v6_card(
        BOLT,
        "First // Second",
        CardType::Sorcery,
        ManaColor::Red,
        Some(fixed_cost(0)),
    );
    split.layout = CardLayout::Split;
    split.color_identity.push(ManaColor::Blue);
    split.abilities[0].id = format!("{BOLT}:spell:First");
    split.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    let mut second = split.abilities[0].clone();
    second.id = format!("{BOLT}:spell:Second");
    second.instructions = vec![
        Operation::Library {
            instruction: LibraryInstruction::Surveil { count: 3 },
        },
        Operation::ChooseGraveyardCardToZone {
            spec: Box::new(ChooseGraveyardReturnSpec {
                actor: GraveyardReturnActor::Controller,
                destination: GraveyardReturnDestination::Battlefield,
                types_any: vec![CardType::Creature],
                types_all: vec![],
                alternate_subtype: None,
                excluded_creature_subtype: None,
                mana_value_max: None,
                total_mana_value_max: None,
                max_count: Some(1),
                tapped: false,
                optional: false,
                greatest_power_only: false,
                different_names: false,
                draw_if_none_returned: false,
            }),
        },
    ];
    let second_id = second.id.clone();
    split.secondary_face = Some(CardFaceDefinition {
        face_id: "Second".into(),
        name: "Second".into(),
        card_types: vec![CardType::Sorcery],
        legendary: false,
        basic: false,
        snow: false,
        world: false,
        subtypes: vec![],
        power: None,
        toughness: None,
        loyalty: None,
        defense: None,
        keywords: vec![],
        colors: vec![ManaColor::Blue],
        mana_cost: Some(fixed_cost(0)),
        aura_enchant: None,
        saga_final_chapter: None,
        abilities: vec![second],
    });
    let mut game = v6_game(
        vec![
            split,
            card(ELVES, "Own creature", CardType::Creature, ManaColor::Green),
            card(
                ISAMARU,
                "Opponent creature",
                CardType::Creature,
                ManaColor::White,
            ),
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        ],
        vec![
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(ELVES, A, Zone::Library),
            fixture_card(ISAMARU, B, Zone::Graveyard),
            fixture_card(MOUNTAIN, A, Zone::Graveyard),
        ],
    );
    let own = stable_object(&game, ELVES);
    let foreign = stable_object(&game, ISAMARU);
    let cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { ability, .. } if *ability == second_id),
        vec![],
    );
    game.submit(&cast).unwrap();
    assert_eq!(
        game.state
            .object(stable_object(&game, BOLT))
            .unwrap()
            .face_state(),
        crate::game::state::FaceState::Back
    );
    pass(&mut game, A);
    pass(&mut game, B);

    let value = |object| ChoiceValue::Target {
        target: Target::Object { object },
    };
    let pending = decision(&game, A);
    let [offer] = pending.offers.as_slice() else {
        panic!("one surveil action")
    };
    let [top, graveyard] = offer.choices.as_slice() else {
        panic!("surveil partition")
    };
    assert_eq!(top.options, vec![value(own)]);
    assert_eq!(graveyard.options, vec![value(own)]);
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
    assert!(game.observe(Viewer::Spectator).unwrap().decision.is_none());
    let turn_down = command(
        &game,
        A,
        |action| *action == Action::Choose,
        vec![
            choice(&top.id, vec![]),
            choice(&graveyard.id, vec![value(own)]),
        ],
    );
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(
        restored.submit(&turn_down).unwrap().events,
        game.submit(&turn_down).unwrap().events
    );
    assert_eq!(snapshot(&restored), snapshot(&game));

    let arrived = stable_object(&game, ELVES);
    assert_ne!(arrived, own);
    assert_eq!(game.state.object(arrived).unwrap().zone, Zone::Graveyard);
    let pending = decision(&game, A);
    let [offer] = pending.offers.as_slice() else {
        panic!("one graveyard return action")
    };
    let [slot] = offer.choices.as_slice() else {
        panic!("one graveyard return slot")
    };
    assert_eq!((slot.min, slot.max), (1, 1));
    assert_eq!(slot.options, vec![value(arrived)]);
    let recover = command(
        &game,
        A,
        |action| *action == Action::Choose,
        vec![choice(&slot.id, vec![value(arrived)])],
    );
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(
        restored.submit(&recover).unwrap().events,
        game.submit(&recover).unwrap().events
    );
    assert_eq!(snapshot(&restored), snapshot(&game));
    let creature = game.state.card(own.id).unwrap();
    assert_ne!(creature.reference(), arrived);
    assert_eq!(
        (creature.zone, creature.controller, creature.tapped),
        (Zone::Battlefield, A, false)
    );
    assert_eq!(game.state.object(foreign).unwrap().zone, Zone::Graveyard);
    assert_eq!(
        game.state.card(stable_object(&game, BOLT).id).unwrap().zone,
        Zone::Graveyard
    );
}

#[test]
fn suspected_reanimation_marks_only_the_committed_battlefield_incarnation() {
    use crate::game::artifacts::instruction::ReanimateCreatureRider;
    let mut spell = v6_card(
        BOLT,
        "Suspected return",
        CardType::Instant,
        ManaColor::Red,
        Some(fixed_cost(0)),
    );
    spell.abilities[0].targets = vec![TargetRequirement::OwnGraveyard {
        predicate: ObjectPredicate {
            zones: vec![Zone::Graveyard],
            types_any: vec![CardType::Creature],
            ..Default::default()
        },
        maximum_mana_value: None,
    }];
    spell.abilities[0].instructions = vec![Operation::ReanimateOwnCreatureWithRider {
        rider: ReanimateCreatureRider::Suspect,
    }];
    let mut game = v6_game(
        vec![
            spell,
            card(ELVES, "Own creature", CardType::Creature, ManaColor::Green),
            card(
                ISAMARU,
                "Opponent creature",
                CardType::Creature,
                ManaColor::White,
            ),
        ],
        vec![
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(ELVES, A, Zone::Graveyard),
            fixture_card(ISAMARU, B, Zone::Graveyard),
        ],
    );
    let own = stable_object(&game, ELVES);
    let foreign = stable_object(&game, ISAMARU);
    let cast = |object| {
        command(
            &game,
            A,
            |action| matches!(action, Action::Cast { .. }),
            vec![target(Target::Object { object })],
        )
    };
    let wrong_owner = cast(foreign);
    let right_owner = cast(own);
    assert!(game.submit(&wrong_owner).is_err());
    assert!(!game.state.object(own).unwrap().is_suspected());
    game.submit(&right_owner).unwrap();
    pass(&mut game, A);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(pass(&mut game, B).events, pass(&mut restored, B).events);
    assert_eq!(snapshot(&game), snapshot(&restored));
    let creature = game.state.card(own.id).unwrap();
    assert_ne!(creature.reference(), own);
    assert_eq!(creature.zone, Zone::Battlefield);
    assert!(creature.is_suspected());
    assert!(!game.state.object(foreign).unwrap().is_suspected());
}
