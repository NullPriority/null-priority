#[allow(unused_imports)] use crate::game::ext_prelude::*;
use crate::game::scheduler::Step;
use super::*;
use crate::game::artifacts::cost::{GiftCostSpec, GiftKind};
use crate::game::artifacts::{
    TokenDefinition, TriggerEvent, fixture_ability, fixture_catalog_v6_with_tokens,
};
use crate::game::events::{
    Cardinality, InterveningCondition, SourceRoster, SubjectRelation, Subscription, Timing,
    ZoneTiming,
};

#[test]
fn distributed_sacrifice_mana_tokens_offer_two_colors_and_gain_life_after_restore() {
    use crate::game::artifacts::activation::ActivationAccess;
    use crate::game::artifacts::activation_requirements::{ActivationRequirements, ManaLifeGain};
    use crate::game::artifacts::instruction::RecipientRef;
    use crate::game::wire::ChoiceValue;

    let mut creator = v6_card(CLAW, "Token distributor", CardType::Artifact, ManaColor::Green,
        Some(fixed_cost(0)));
    let id = format!("{CLAW}:ability:ab1");
    let token = format!("token:{id}:0");
    let mana_id = format!("{token}:mana:0");
    let mut activation = ActivationSpec {
        access: ActivationAccess::BattlefieldController,
        timing: ActivationTiming::Priority,
        cost: ActivationCost {
            mana: fixed_cost(0),
            tap_source: true, sacrifice_source: false, untap_source: false,
            exile_source: false, discard_source: false, life_payment: 0, energy_payment: 0,
            loyalty_delta: None, crew_power: None, selected_cost: None, station: None,
        },
        result: ActivationResult::Stack,
        spend_restriction: None,
        requirements: ActivationRequirements::default(),
    };
    creator.abilities.push(fixture_ability(id.clone(),
        AbilityKind::Activated { activation: activation.clone() }, vec![],
        vec![Operation::CreateToken {
            token: token.clone(), count: 1, recipient: Some(RecipientRef::AllPlayers),
            tapped: false, attacking: false, cleanup: None,
        }],
    ));
    activation.cost.sacrifice_source = true;
    activation.result = ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(
        vec![ManaColor::Red, ManaColor::Green],
    )));
    activation.requirements.mana_life_gain = Some(ManaLifeGain::TwoAfterSourceSacrifice);
    let definition = TokenDefinition {
        id: token.clone(), parent_card: CLAW.into(), parent_ability: id.clone(),
        instruction_path: None, definition_sha256: String::new(), name: "Banana".into(),
        card_types: vec![CardType::Artifact], subtypes: Vec::new(), colors: Vec::new(),
        power: None, toughness: None, keywords: Vec::new(), legendary: false,
        abilities: vec![fixture_ability(mana_id.clone(), AbilityKind::Activated { activation },
            vec![], vec![])],
    };
    let mut invalid = definition.clone();
    let AbilityKind::Activated { activation } = &mut invalid.abilities[0].kind
    else { panic!("token mana source should be an activation") };
    activation.requirements.mana_life_gain = None;
    assert!(fixture_catalog_v6_with_tokens(vec![creator.clone()], vec![invalid]).is_err());
    let catalog = Arc::new(fixture_catalog_v6_with_tokens(vec![creator], vec![definition]).unwrap());
    let mut game = Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
        game_id: "distributed-tap-sacrifice-mana-life".into(), seed: 23, first_player: A,
        config: GameConfig::default(),
        players: [A, B].into_iter().map(|seat| FixturePlayer {
            label: format!("Player {}", seat.0), life: 40,
        }).collect(),
        cards: vec![fixture_card(CLAW, A, Zone::Battlefield)],
    }).unwrap();
    let create = command(&game, A, |action| matches!(action,
        Action::Activate { ability, .. } if ability == &id), vec![]);
    game.submit(&create).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);

    let controlled = |game: &Game, seat| {
        game.state.battlefield().filter(|card| card.definition == token && card.controller == seat)
            .map(|card| card.reference()).collect::<Vec<_>>()
    };
    let ours = controlled(&game, A);
    assert_eq!(ours.len(), 1);
    assert_eq!(controlled(&game, B).len(), 1);
    let source = ours[0];
    let action = |action: &Action| matches!(action,
        Action::Activate { source: actual, ability } if *actual == source && ability == &mana_id);
    let mut game = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
    let choice = |color| ChoiceInput {
        slot: "mana_output".into(),
        values: vec![ChoiceValue::ManaOutput { mode: ManaModeId::Color(color) }],
    };
    let offered = command(&game, A, action, vec![choice(ManaColor::Blue)]);
    let before = snapshot(&game);
    assert!(game.submit(&offered).is_err());
    assert_eq!(snapshot(&game), before);

    for color in [ManaColor::Red, ManaColor::Green] {
        let mut branch = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
        let produce = command(&branch, A, action, vec![choice(color)]);
        branch.submit(&produce).unwrap();
        assert_eq!(branch.state.player(A).unwrap().life, 42);
        assert_eq!(branch.state.player(B).unwrap().life, 40);
        assert_eq!(branch.state.player(A).unwrap().mana.iter().sum::<u32>(), 1);
        assert_eq!(branch.state.player(A).unwrap().mana[color.index()], 1);
        assert!(controlled(&branch, A).is_empty());
        assert_eq!(controlled(&branch, B).len(), 1);
        assert!(branch.state.mana_source_lots(A).unwrap().iter().all(|lot| lot.reversible.is_none()));
        assert!(crate::game::scheduler::stack(&branch.state).is_empty());
        Game::restore(Arc::clone(&catalog), branch.snapshot()).unwrap();
    }
}

#[test]
fn promised_octopus_reaches_only_the_chosen_opponent_after_restore() {
    let mut creature = v6_card(
        CLAW,
        "Gift creature",
        CardType::Creature,
        ManaColor::Blue,
        Some(fixed_cost(0)),
    );
    let trigger = format!("{CLAW}:trigger:front:n1");
    let token = format!("token:{CLAW}:trigger:front:n1:0");
    creature.abilities[0].costs = Some(CostSpec {
        gift: Some(GiftCostSpec {
            kind: GiftKind::Octopus,
        }),
        ..Default::default()
    });
    creature.abilities.push(fixture_ability(
        trigger.clone(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Source,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..Default::default()
                    },
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: Some(InterveningCondition::SourceGiftPromised),
            }),
        },
        vec![],
        vec![Operation::CreatePromisedToken {
            token: token.clone(),
        }],
    ));
    let definition = TokenDefinition {
        id: token.clone(),
        parent_card: CLAW.into(),
        parent_ability: trigger,
        instruction_path: None,
        definition_sha256: String::new(),
        name: "Octopus".into(),
        card_types: vec![CardType::Creature],
        subtypes: vec!["octopus".into()],
        colors: vec![ManaColor::Blue],
        power: Some(8),
        toughness: Some(8),
        keywords: vec![],
        abilities: vec![],
        legendary: false,
    };
    let catalog =
        Arc::new(fixture_catalog_v6_with_tokens(vec![creature], vec![definition]).unwrap());
    for promised in [false, true] {
        let mut game = Game::from_checked_fixture(
            Arc::clone(&catalog),
            Fixture {
                game_id: "ordinary-permanent-token-gift".into(),
                seed: 51,
                first_player: A,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "Caster".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "Recipient".into(),
                        life: 40,
                    },
                ],
                cards: vec![fixture_card(CLAW, A, Zone::Hand)],
            },
        )
        .unwrap();
        let source = stable_object(&game, CLAW);
        let cast = |action: &Action| matches!(action, Action::Cast { source: actual, .. } if *actual == source);
        let promise = |id: &str| ChoiceInput {
            slot: "gift_recipient".into(),
            values: vec![crate::game::wire::ChoiceValue::Option { id: id.into() }],
        };
        let invalid = command(&game, A, cast, vec![promise("opponent_0")]);
        let before = snapshot(&game);
        assert!(game.submit(&invalid).is_err());
        assert_eq!(snapshot(&game), before);
        let cast = command(
            &game,
            A,
            cast,
            if promised {
                vec![promise("opponent_1")]
            } else {
                vec![]
            },
        );
        game.submit(&cast).unwrap();
        let mut restored = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
        pass(&mut restored, A);
        pass(&mut restored, B);
        assert!(
            restored
                .state
                .battlefield()
                .all(|card| card.definition != token)
        );
        if promised {
            pass(&mut restored, A);
            pass(&mut restored, B);
        }
        let owners: Vec<_> = restored
            .state
            .battlefield()
            .filter(|card| card.definition == token)
            .map(|card| (card.owner, card.controller))
            .collect();
        let expected = if promised { vec![(B, B)] } else { vec![] };
        assert_eq!(owners, expected);
    }
}

#[test]
fn target_preparation_pays_tap_and_mana_for_a_legal_creature_and_restores() {
    use crate::game::artifacts::{CardFaceDefinition, CardLayout};

    let mut source = card(STONE, "Preparation land", CardType::Land, ManaColor::Colorless);
    source.basic = false;
    source.subtypes.clear();
    let ability_id = format!("{STONE}:prepare");
    let mut activation = ActivationSpec::from_v1(ManaColor::Colorless);
    activation.cost.mana = fixed_cost(3);
    activation.result = ActivationResult::Stack;
    source.abilities.push(fixture_ability(
        ability_id.clone(), AbilityKind::Activated { activation },
        vec![TargetRequirement::Creature], vec![Operation::PrepareTarget { target: 0 }],
    ));
    let mut prepared = v6_card(
        CLAW, "Preparation carrier", CardType::Creature, ManaColor::Black, Some(fixed_cost(0)),
    );
    prepared.layout = CardLayout::Prepare;
    let inset_id = format!("{CLAW}:spell:Inset");
    prepared.secondary_face = Some(CardFaceDefinition {
        face_id: "Inset".into(), name: "Inset".into(), card_types: vec![CardType::Instant],
        legendary: false, basic: false, snow: false, world: false, subtypes: vec![],
        power: None, toughness: None, loyalty: None, defense: None, keywords: vec![],
        colors: vec![ManaColor::Black], mana_cost: Some(fixed_cost(0)), aura_enchant: None,
        saga_final_chapter: None,
        abilities: vec![fixture_ability(inset_id.clone(), AbilityKind::Spell, vec![],
            vec![Operation::GainLife { amount: 1 }])],
    });
    let mut game = v6_game(
        vec![source, prepared, card(ELVES, "Ordinary creature", CardType::Creature, ManaColor::Green),
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)],
        vec![fixture_card(STONE, A, Zone::Battlefield), fixture_card(CLAW, A, Zone::Battlefield),
            fixture_card(ELVES, B, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Battlefield)],
    );
    let source = stable_object(&game, STONE);
    let carrier = stable_object(&game, CLAW);
    let ordinary = stable_object(&game, ELVES);
    let pick = |action: &Action| matches!(action, Action::Activate { ability, .. } if *ability == ability_id);
    let make = |object| command(&game, A, pick, vec![target(Target::Object { object })]);
    let wrong = make(source);
    assert!(game.submit(&wrong).is_err());
    assert!(!game.state.object(source).unwrap().tapped);

    let make = |object| command(&game, A, pick, vec![target(Target::Object { object })]);
    let no_op = make(ordinary);
    let exact = make(carrier);
    let mut other = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    other.submit(&no_op).unwrap();
    pass(&mut other, A);
    pass(&mut other, B);
    assert!(other.state.object(source).unwrap().tapped);
    assert!(!other.state.object(ordinary).unwrap().is_prepared());

    game.submit(&exact).unwrap();
    assert!(game.state.object(source).unwrap().tapped);
    let entry = &crate::game::scheduler::stack(&game.state)[0];
    assert_eq!(entry.paid_cost.as_ref().unwrap().mana_spent.iter().sum::<u32>(), 3);
    assert!(!game.state.object(carrier).unwrap().is_prepared());
    pass(&mut game, A);
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(pass(&mut game, B).events, pass(&mut replay, B).events);
    assert_eq!(snapshot(&game), snapshot(&replay));
    assert!(game.state.object(carrier).unwrap().is_prepared());
    let cast = command(&game, A, |action| matches!(action, Action::Cast { ability, .. } if *ability == inset_id), vec![]);
    game.submit(&cast).unwrap();
    assert!(!game.state.object(carrier).unwrap().is_prepared());
    pass(&mut game, A);
    pass(&mut game, B);
    assert_eq!(game.state.player(A).unwrap().life, 41);
}

#[test]
fn entry_token_changes_the_prepare_condition_before_the_inset_is_offered() {
    use crate::game::artifacts::instruction_path::EffectCondition;
    use crate::game::artifacts::quantity::{OpponentGreaterMetric, PublicCondition};
    use crate::game::artifacts::{CardFaceDefinition, CardLayout, RecipientRef};

    let mut creature = v6_card(
        CLAW,
        "Conditional preparation",
        CardType::Creature,
        ManaColor::Black,
        Some(fixed_cost(0)),
    );
    creature.layout = CardLayout::Prepare;
    let inset_id = format!("{CLAW}:spell:Inset");
    creature.secondary_face = Some(CardFaceDefinition {
        face_id: "Inset".into(),
        name: "Inset".into(),
        card_types: vec![CardType::Instant],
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
        colors: vec![ManaColor::Black],
        mana_cost: Some(fixed_cost(0)),
        aura_enchant: None,
        saga_final_chapter: None,
        abilities: vec![fixture_ability(
            inset_id.clone(),
            AbilityKind::Spell,
            vec![],
            vec![Operation::GainLife { amount: 1 }],
        )],
    });
    let ability_id = format!("{CLAW}:trigger:front:n1");
    let token_id = format!("token:{CLAW}:trigger:front:n1:0");
    creature.abilities.push(fixture_ability(
        ability_id.clone(),
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        vec![TargetRequirement::Player],
        vec![
            Operation::CreateToken {
                token: token_id.clone(),
                count: 1,
                recipient: Some(RecipientRef::AnnouncedTarget { slot: 0 }),
                tapped: false,
                attacking: false,
                cleanup: None,
            },
            Operation::Conditional {
                condition: EffectCondition::PublicCondition(
                    PublicCondition::OpponentHasGreaterMetric {
                        metric: OpponentGreaterMetric::CreatureCount,
                    },
                ),
                then_body: vec![Operation::PrepareSource],
                else_body: vec![],
            },
        ],
    ));
    let token = TokenDefinition {
        id: token_id.clone(),
        parent_card: CLAW.into(),
        parent_ability: ability_id,
        instruction_path: None,
        definition_sha256: String::new(),
        name: "Inkling".into(),
        card_types: vec![CardType::Creature],
        subtypes: vec!["inkling".into()],
        colors: vec![ManaColor::White, ManaColor::Black],
        power: Some(1),
        toughness: Some(1),
        keywords: vec![crate::game::artifacts::Keyword::Flying],
        abilities: vec![],
        legendary: false,
    };
    let catalog = Arc::new(
        fixture_catalog_v6_with_tokens(
            vec![
                creature,
                card(
                    ELVES,
                    "Other creature",
                    CardType::Creature,
                    ManaColor::Green,
                ),
            ],
            vec![token],
        )
        .unwrap(),
    );
    for recipient in [A, B] {
        let mut game = Game::from_checked_fixture(
            Arc::clone(&catalog),
            Fixture {
                game_id: "conditional-preparation-entry".into(),
                seed: 51,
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
                    fixture_card(CLAW, A, Zone::Hand),
                    fixture_card(ELVES, B, Zone::Battlefield),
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
        let choice = command(
            &game,
            A,
            |action| matches!(action, Action::ChooseTriggerTargets { .. }),
            vec![target(Target::Player { seat: recipient })],
        );
        game.submit(&choice).unwrap();
        let entry_source = stable_object(&game, CLAW);
        assert!(!game.state.object(entry_source).unwrap().is_prepared());
        pass(&mut game, A);
        let mut replay = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
        assert_eq!(pass(&mut game, B).events, pass(&mut replay, B).events);
        assert_eq!(snapshot(&game), snapshot(&replay));
        let prepared = recipient == B;
        let source = stable_object(&game, CLAW);
        assert_eq!(game.state.object(source).unwrap().is_prepared(), prepared);
        assert!(
            game.state
                .battlefield()
                .any(|card| card.definition == token_id && card.controller == recipient)
        );
        let restored = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
        let offer = decision(&restored, A).offers.into_iter().any(
            |offer| matches!(offer.action, Action::Cast { ability, .. } if ability == inset_id),
        );
        assert_eq!(offer, prepared);
    }
}

#[test]
fn fish_gift_replays_the_tapped_token_and_suppresses_only_the_promised_return() {
    use crate::game::artifacts::instruction::{LinkedBlinkSubject, LinkedExileSubject};
    use crate::game::state::ExileLinkLifetime;
    let mut spell = v6_card(CLAW, "Fish Gift fixture", CardType::Instant, ManaColor::White, Some(fixed_cost(0)));
    let host = spell.abilities[0].id.clone();
    let child = format!("{host}:delayed:1");
    let token = format!("token:{host}:0");
    let selection = LinkedBlinkSubject::AnnouncedNontokenCreature;
    spell.abilities[0].targets = vec![TargetRequirement::Object { predicate: ObjectPredicate {
        zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature], token: Some(false),
        ..Default::default()
    } }];
    spell.abilities[0].costs = Some(CostSpec {
        gift: Some(GiftCostSpec { kind: GiftKind::Fish }), ..Default::default()
    });
    spell.abilities[0].instructions = vec![
        Operation::CreatePromisedToken { token: token.clone() },
        Operation::LinkedExileSetup {
            lifetime: ExileLinkLifetime::LinkedSourceEffect, subject: LinkedExileSubject::DelayedBlinkSet { selection },
        },
        Operation::ScheduleDelayedTrigger { timing: selection.timing(), ability_id: child.clone(), bind_source: true, object_binding: None },
    ];
    spell.abilities.push(fixture_ability(child, AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary },
        vec![], vec![Operation::ReturnDelayedLinkedCohort { arrival: selection.arrival() }]));
    let fish = TokenDefinition {
        id: token.clone(), parent_card: CLAW.into(), parent_ability: host, instruction_path: None,
        definition_sha256: String::new(), name: "Fish".into(), card_types: vec![CardType::Creature],
        subtypes: vec!["fish".into()], colors: vec![ManaColor::Blue], power: Some(1), toughness: Some(1),
        keywords: vec![], abilities: vec![], legendary: false,
    };
    let creature = card(ELVES, "Exile fixture", CardType::Creature, ManaColor::Green);
    let catalog = Arc::new(fixture_catalog_v6_with_tokens(vec![spell, creature], vec![fish]).unwrap());
    for promise in [false, true] {
        let mut game = Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
            game_id: format!("fish-gift-{promise}"), seed: 9, first_player: A, config: GameConfig::default(),
            players: [A, B].into_iter().map(|seat| FixturePlayer { label: format!("Seat {}", seat.0), life: 40 }).collect(),
            cards: vec![fixture_card(CLAW, A, Zone::Hand), fixture_card(ELVES, B, Zone::Battlefield)],
        }).unwrap();
        let subject = stable_object(&game, ELVES);
        let cast = |game: &Game, recipient| {
            let mut choices = vec![target(Target::Object { object: subject })];
            if let Some(seat) = recipient {
                choices.push(choice("gift_recipient", vec![ChoiceValue::Option { id: format!("opponent_{}", seat) }]));
            }
            command(game, A, |action| matches!(action, Action::Cast { .. }), choices)
        };
        let before = game.snapshot();
        assert!(game.submit(&cast(&game, Some(0))).is_err());
        assert_eq!(game.snapshot(), before);
        let command = cast(&game, promise.then_some(1));
        game.submit(&command).unwrap();
        let mut restored = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
        assert_eq!(pass(&mut game, A).events, pass(&mut restored, A).events);
        let result = pass(&mut game, B);
        assert_eq!(result.events, pass(&mut restored, B).events);
        let exile = result.events.iter().position(|row| matches!(row.kind, EventKind::ZoneChanged {
            from: Some(prior), destination: Zone::Exile, ..
        } if prior == subject)).unwrap();
        let creation = result.events.iter().position(|row| matches!(row.kind, EventKind::TokensCreated { creator: B, .. }));
        assert_eq!(creation.is_some(), promise);
        if let Some(index) = creation { assert!(index < exile); }
        assert_eq!(game.state.battlefield().filter(|card| card.definition == token && card.controller == B && card.tapped).count(),
            usize::from(promise));
        for _ in 0..40 {
            if crate::game::scheduler::turn(&game.state).step == Step::End { break; }
            let actor = game.decision_owner().unwrap();
            let next = super::command(&game, actor, |action| matches!(action,
                Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers), vec![]);
            assert_eq!(game.submit(&next).unwrap().events, restored.submit(&next).unwrap().events);
        }
        assert_eq!(crate::game::scheduler::turn(&game.state).step, Step::End);
        assert_eq!(crate::game::scheduler::stack(&game.state).len(), usize::from(!promise));
        if !promise {
            for seat in [A, B] {
                assert_eq!(pass(&mut game, seat).events, pass(&mut restored, seat).events);
            }
        }
        let result = game.state.card(subject.id).unwrap();
        assert_eq!(result.zone, if promise { Zone::Exile } else { Zone::Battlefield });
        assert_eq!(result.counters.get("+1/+1").copied().unwrap_or(0), u32::from(!promise));
        assert_eq!(snapshot(&game), snapshot(&restored));
    }
}
