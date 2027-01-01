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
    assert!(crate::game::effects::admission::admit_ability_body(&catalog, &mismatched, None).is_err());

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
