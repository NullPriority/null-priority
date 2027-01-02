#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;

#[test]
fn announced_x_apnap_spell_completes_each_round_in_order_through_restore() {
    use crate::game::artifacts::{ApnapAction, ApnapSelection, ApnapZone, RecipientRef};
    use crate::game::artifacts::recipient::{CompanionGain, LifeBatch};
    let x=AmountExpr::Captured(BoundAmountRef::AnnouncedX);
    let round=|zone:ApnapZone,action:ApnapAction,hidden:bool,types_all:Vec<CardType>|Operation::ChooseCardsApnap {selection:ApnapSelection {
        players:RecipientRef::AllPlayers,zone,predicate:ObjectPredicate {zones:vec![zone.as_zone()],types_all,..Default::default()},
        action,hidden,count:1,count_expr:Some(x.clone()),minimum:None,alternative_discard:None,
    }};
    let mut spell=card(BOLT,"Paid X rounds",CardType::Sorcery,ManaColor::Black);
    spell.mana_cost=Some(fixed_cost(0));
    spell.abilities[0].costs=Some(CostSpec {x_units:1,..Default::default()});
    spell.abilities[0].instructions=vec![
        Operation::LifeBatch {batch:LifeBatch {amount:x.clone(),losers:RecipientRef::AllPlayers,gain:CompanionGain::None}},
        round(ApnapZone::Hand,ApnapAction::Discard,true,vec![]),
        round(ApnapZone::Battlefield,ApnapAction::Sacrifice,false,vec![CardType::Creature]),
        round(ApnapZone::Battlefield,ApnapAction::Sacrifice,false,vec![CardType::Land]),
    ];
    let mut game=v6_game(vec![
        spell,card(ELVES,"Creature",CardType::Creature,ManaColor::Green),
        card(PLAINS,"Land",CardType::Land,ManaColor::White),
        card(ISAMARU,"Hand card",CardType::Creature,ManaColor::White),
    ],[A,B].into_iter().flat_map(|seat|[
        fixture_card(ELVES,seat,Zone::Battlefield),fixture_card(PLAINS,seat,Zone::Battlefield),
        fixture_card(ISAMARU,seat,Zone::Hand),
    ]).chain([fixture_card(BOLT,A,Zone::Hand)]).collect());
    let object=|game:&Game,actor,id|game.state.cards().find(|card|card.owner==actor&&card.definition==id).unwrap().reference();
    let spell = object(&game, A, BOLT);
    let cast = command(
        &game, A,
        |action| matches!(action, Action::Cast { source, .. } if *source == spell),
        vec![choice("x", vec![ChoiceValue::Number { value: 1 }])],
    );
    game.submit(&cast).unwrap();
    let paid = crate::game::scheduler::stack(&game.state)[0].paid_cost.as_ref().unwrap();
    assert_eq!(paid.declaration.announced_x, Some(1));
    assert_eq!(paid.mana_spent[ManaColor::White.index()], 1);
    pass(&mut game,A);
    pass(&mut game,B);
    assert_eq!(game.state.player(A).unwrap().life,39);
    assert_eq!(game.state.player(B).unwrap().life,39);
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
    let mut restored=Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    for id in [ISAMARU,ELVES,PLAINS] {
        for actor in [A,B] {
            let decision = decision(&game, actor);
            let slot = &decision.offers.iter().find(|offer| offer.action == Action::Choose)
                .unwrap().choices.iter().find(|slot| slot.id == crate::game::scheduler::replies::SELECTION_CARDS).unwrap().id;
            let choose=|subject|command(&game,actor,|action|*action==Action::Choose,vec![
                choice(slot,vec![ChoiceValue::Target {target:Target::Object {object:subject}}])
            ]);
            let foreign=object(&game,if actor==A {B}else{A},id);
            let selected=object(&game,actor,id);
            let reply=choose(selected);
            let wrong=choose(foreign);
            reject_unchanged(&mut game,&wrong,ErrorCode::InvalidSelection);
            assert_eq!(game.submit(&reply).unwrap().events,restored.submit(&reply).unwrap().events);
            assert_eq!(snapshot(&game),snapshot(&restored));
        }
        assert!([A,B].into_iter().all(|actor|game.state.card(object(&game,actor,id).id).unwrap().zone==Zone::Graveyard));
    }
}
use crate::game::artifacts::{
    Keyword, TriggerEvent,
    continuous::{ContinuousModifier, RecipientBinding},
    fixture_ability,
    instruction_path::EffectCondition,
    quantity::{
        AmountArithmetic, AmountExpr, BoundAmountRef, EffectiveStat, NumericComparison,
        PublicCondition,
    },
};
use crate::game::layers::Modifier;
use crate::game::state::{AttachmentTarget, FaceDownForm};

#[test]
fn targeted_manifest_dread_preserves_opponent_choice_and_private_domain_after_restore() {
    use crate::game::artifacts::instruction::RecipientRef;
    use crate::game::artifacts::recipient::{DestructionBatch, RegenerationPolicy};

    let mut removal = card(
        BOLT,
        "Bound opponent manifest",
        CardType::Sorcery,
        ManaColor::Red,
    );
    removal.abilities[0].targets = vec![TargetRequirement::Creature];
    removal.abilities[0].instructions = vec![
        Operation::DestructionBatch {
            batch: DestructionBatch {
                recipients: RecipientRef::AnnouncedTarget { slot: 0 },
                regeneration: RegenerationPolicy::Allowed,
            },
        },
        Operation::ManifestForTargetController { dread: true },
    ];
    let mut malformed = removal.clone();
    malformed.abilities[0].instructions.remove(0);
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![malformed]).is_err());
    let mut game = v6_game(
        vec![
            removal,
            card(ELVES, "Defender", CardType::Creature, ManaColor::Green),
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        ],
        vec![
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(ELVES, B, Zone::Battlefield),
            fixture_card(FOREST, B, Zone::Library),
            fixture_card(MOUNTAIN, B, Zone::Library),
        ],
    );
    let creature = stable_object(&game, ELVES);
    let cast = command(
        &game,
        A,
        |a| matches!(a, Action::Cast { .. }),
        vec![target(Target::Object { object: creature })],
    );
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    assert_eq!(game.decision_owner(), Some(B));
    assert!(game.state.object(creature).is_err());
    assert!(game.observe(Viewer::Seat(A)).unwrap().decision.is_none());
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert!(restored.observe(Viewer::Seat(A)).unwrap().decision.is_none());
    let reply = decision(&restored, B);
    let offer = reply
        .offers
        .iter()
        .find(|offer| matches!(offer.action, Action::Choose))
        .unwrap();
    let slot = offer.choices.first().unwrap();
    assert_eq!((slot.min, slot.max, slot.options.len()), (1, 1, 2));
    let command = Command {
        pilot: B,
        expected_revision: reply.revision,
        decision_id: reply.id,
        offer_id: offer.id,
        selection: Selection {
            choices: vec![choice(&slot.id, vec![slot.options[0].clone()])],
        },
    };
    let mut foreign = command.clone();
    foreign.pilot = A;
    reject_unchanged(&mut restored, &foreign, ErrorCode::ForeignPilot);
    restored.submit(&command).unwrap();
    let arrivals: Vec<_> = restored
        .state
        .battlefield()
        .filter(|candidate| {
            candidate.controller == B
                && restored.state.face_down_form(candidate.reference())
                    == Some(FaceDownForm::Manifest)
        })
        .collect();
    assert_eq!(arrivals.len(), 1);
    assert_eq!(restored.state.objects_in(B, Zone::Graveyard).len(), 2);
    Game::restore(Arc::clone(&restored.catalog), restored.snapshot()).unwrap();
}

#[test]
fn manifest_aura_cast_attaches_and_grants_keyword_to_face_down_entrant() {
    let mut aura = card(
        BOLT,
        "Manifest Aura witness",
        CardType::Enchantment,
        ManaColor::Red,
    );
    aura.abilities.push(fixture_ability(
        format!("{BOLT}:entry"),
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        vec![],
        vec![Operation::ManifestTopAttachSourceAsAura],
    ));
    aura.abilities.push(fixture_ability(
        format!("{BOLT}:attached"),
        AbilityKind::Continuous {
            modifier: ContinuousModifier {
                recipients: RecipientBinding::AttachedObject {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        ..Default::default()
                    },
                },
                modifier: Modifier {
                    granted_abilities: vec![],
                    power: 0,
                    toughness: 0,
                    keywords: vec![Keyword::Flying],
                    remove_keywords: vec![],
                    protection: vec![],
                },
            },
        },
        vec![],
        vec![],
    ));
    let mut unbound = aura.clone();
    unbound.abilities.remove(1);
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![unbound]).is_err());
    let mut game = v6_game(
        vec![
            aura,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        ],
        vec![
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Library),
        ],
    );
    let cast = command(&game, A, |a| matches!(a, Action::Cast { .. }), vec![]);
    game.submit(&cast).unwrap();
    for _ in 0..2 {
        pass(&mut game, A);
        pass(&mut game, B);
    }
    let form = stable_object(&game, BOLT);
    let Some(AttachmentTarget::Object(recipient)) = game.state.object(form).unwrap().attached_to
    else {
        panic!("printed entry must attach to its manifested permanent");
    };
    assert_eq!(
        game.state.face_down_form(recipient),
        Some(FaceDownForm::Manifest)
    );
    assert!(
        current_characteristics(&game.state, &game.catalog, recipient)
            .unwrap()
            .unwrap()
            .has_keyword(Keyword::Flying)
    );
    let restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(
        restored.state.object(form).unwrap().attached_to,
        Some(AttachmentTarget::Object(recipient))
    );
    assert!(
        current_characteristics(&restored.state, &restored.catalog, recipient)
            .unwrap()
            .unwrap()
            .has_keyword(Keyword::Flying)
    );
    game.state.continuous_effects.clear();
    assert!(Game::restore(Arc::clone(&game.catalog), game.snapshot()).is_err());
}

#[test]
fn target_hand_surplus_draws_only_the_positive_difference_at_resolution() {
    for (opponent_hand, expected) in [(3, 2), (1, 0), (0, 0)] {
        let mut spell = card(BOLT, "Bound surplus", CardType::Sorcery, ManaColor::Red);
        spell.abilities[0].targets = vec![TargetRequirement::OpponentPlayer];
        spell.abilities[0].instructions = vec![Operation::DrawTargetOpponentHandSurplus];
        let mut malformed = spell.clone();
        malformed.abilities[0].targets = vec![TargetRequirement::Player];
        assert!(crate::game::artifacts::fixture_catalog_v6(vec![malformed]).is_err());
        let mut rows = vec![
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Hand),
        ];
        rows.extend((0..3).map(|_| fixture_card(MOUNTAIN, A, Zone::Library)));
        rows.extend((0..opponent_hand).map(|_| fixture_card(MOUNTAIN, B, Zone::Hand)));
        let mut game = v6_game(
            vec![
                spell,
                card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            ],
            rows,
        );
        let wrong = command(
            &game,
            A,
            |a| matches!(a, Action::Cast { .. }),
            vec![target(Target::Player { seat: A })],
        );
        assert!(game.submit(&wrong).is_err());
        let right = command(
            &game,
            A,
            |a| matches!(a, Action::Cast { .. }),
            vec![target(Target::Player { seat: B })],
        );
        game.submit(&right).unwrap();
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut restored, A);
        pass(&mut restored, B);
        assert_eq!(restored.state.objects_in(A, Zone::Hand).len(), 1 + expected);
    }
}

#[test]
fn ferocious_x_damage_reads_declared_amount_and_live_power_once() {
    for (power, life) in [(3, 39), (4, 37)] {
        let mut spell = card(
            BOLT,
            "Ferocious damage witness",
            CardType::Sorcery,
            ManaColor::Red,
        );
        spell.abilities[0].targets = vec![TargetRequirement::AnyTarget];
        spell.abilities[0].costs = Some(CostSpec {
            x_units: 1,
            ..Default::default()
        });
        let x = AmountExpr::Captured(BoundAmountRef::AnnouncedX);
        spell.abilities[0].instructions = vec![Operation::Conditional {
            condition: EffectCondition::PublicCondition(
                PublicCondition::ControllerCreatureNumericExists {
                    characteristic: EffectiveStat::Power,
                    comparison: NumericComparison::AtLeast,
                    value: 4,
                    exclude_source: false,
                },
            ),
            then_body: vec![Operation::DamageAmount {
                target: 0,
                amount: AmountExpr::Adjusted {
                    expr: Box::new(x.clone()),
                    arithmetic: AmountArithmetic {
                        offset: 2,
                        ..Default::default()
                    },
                },
            }],
            else_body: vec![Operation::DamageAmount {
                target: 0,
                amount: x,
            }],
        }];
        let mut creature = card(
            ELVES,
            "Ferocious test creature",
            CardType::Creature,
            ManaColor::Green,
        );
        creature.power = Some(power);
        let mut game = v6_game(
            vec![
                spell,
                creature,
                card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            ],
            vec![
                fixture_card(BOLT, A, Zone::Hand),
                fixture_card(ELVES, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
            ],
        );
        let cast = command(
            &game,
            A,
            |a| matches!(a, Action::Cast { .. }),
            vec![
                choice("x", vec![ChoiceValue::Number { value: 1 }]),
                target(Target::Player { seat: B }),
            ],
        );
        game.submit(&cast).unwrap();
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut restored, A);
        pass(&mut restored, B);
        assert_eq!(restored.state.player(B).unwrap().life, life);
    }
}

#[test]
fn reanimated_creature_seals_its_graveyard_mana_value_for_the_entry_trigger() {
    use crate::game::artifacts::instruction::RecipientRef;

    let mut source = card(
        BOLT,
        "Reanimation witness",
        CardType::Creature,
        ManaColor::Red,
    );
    source.abilities.push(fixture_ability(
        format!("{BOLT}:entry"),
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        vec![TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_all: vec![CardType::Creature],
                ..Default::default()
            },
            maximum_mana_value: None,
        }],
        vec![
            Operation::ReanimateTargets {
                targets: vec![0],
                tapped: false,
                entry_counter: None,
            },
            Operation::GainLifeAmount {
                amount: AmountExpr::Captured(BoundAmountRef::GraveyardTargetManaValue),
                recipient: RecipientRef::Controller,
            },
        ],
    ));
    let mut orphan = source.clone();
    orphan.abilities[1].instructions.remove(0);
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![orphan]).is_err());
    let mut returned = card(
        ELVES,
        "Returned creature",
        CardType::Creature,
        ManaColor::Green,
    );
    returned.mana_cost = Some(fixed_cost(5));
    let mut game = v6_game(
        vec![
            source,
            returned,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        ],
        vec![
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(ELVES, A, Zone::Graveyard),
            fixture_card(ELVES, B, Zone::Graveyard),
        ],
    );
    let own = game
        .state
        .card(game.state.objects_in(A, Zone::Graveyard)[0])
        .unwrap()
        .reference();
    let foreign = game
        .state
        .card(game.state.objects_in(B, Zone::Graveyard)[0])
        .unwrap()
        .reference();
    let cast = command(&game, A, |a| matches!(a, Action::Cast { .. }), vec![]);
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let with_target = |object| {
        command(
            &game,
            A,
            |a| matches!(a, Action::ChooseTriggerTargets { .. }),
            vec![target(Target::Object { object })],
        )
    };
    let incorrect = with_target(foreign);
    let correct = with_target(own);
    assert!(game.submit(&incorrect).is_err());
    game.submit(&correct).unwrap();
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    assert_eq!(restored.state.player(A).unwrap().life, 45);
    assert!(restored.state.battlefield().any(|card| card.id == own.id));
    assert!(restored.state.object(foreign).is_ok());
}

#[test]
fn attachment_quantities_count_only_the_live_matching_attachment_kind() {
    use crate::game::artifacts::{
        ControllerRelation,
        attachment::{AuraEnchant, creature_predicate},
    };
    use serde_json::json;

    const TOOL: &str = "46000000-0000-0000-0000-000000000096";
    const AURA: &str = "46000000-0000-0000-0000-000000000097";
    let creature = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    };
    for (kind, base, after) in [
        ("attached_auras", 3, 2),
        ("attached_equipment", 3, 3),
        ("attached_auras_and_equipment", 4, 3),
    ] {
        let mut equipment = card(
            TOOL,
            "Quantity Equipment",
            CardType::Artifact,
            ManaColor::Colorless,
        );
        equipment.subtypes = vec!["equipment".into()];
        let mut activation = ActivationSpec::from_v1(ManaColor::Colorless);
        activation.result = ActivationResult::Stack;
        activation.timing = ActivationTiming::Sorcery;
        activation.cost.tap_source = false;
        activation.cost.mana = fixed_cost(1);
        equipment.abilities.push(fixture_ability(
            format!("{TOOL}:equip"),
            AbilityKind::Activated { activation },
            vec![TargetRequirement::Object {
                predicate: ObjectPredicate {
                    controller: ControllerRelation::ContextController,
                    ..creature.clone()
                },
            }],
            vec![Operation::AttachSource { target: 0 }],
        ));
        let modifier = serde_json::from_value(json!({
            "base":{"recipients":{"kind":"attached_object","predicate":creature},
                "modifier":{"power":0,"toughness":0}},
            "recipient_quantity":{"kind":{"kind":kind},"power_per":1,"toughness_per":1}
        }))
        .unwrap();
        equipment.abilities.push(fixture_ability(
            format!("{TOOL}:quantity"),
            AbilityKind::QualifiedContinuous { modifier },
            vec![],
            vec![],
        ));
        let mut aura = card(
            AURA,
            "Quantity Aura",
            CardType::Enchantment,
            ManaColor::Green,
        );
        aura.subtypes = vec!["aura".into()];
        let enchant = AuraEnchant {
            ability: format!("{AURA}:static:front:n1"),
            predicate: Some(creature_predicate(ControllerRelation::Any, true)),
            player: None,
        };
        aura.abilities[0].targets = vec![enchant.target_requirement()];
        aura.aura_enchant = Some(enchant);
        let mut game = v6_game(
            vec![
                equipment,
                aura,
                card(ELVES, "Host", CardType::Creature, ManaColor::Green),
                card(FOREST, "Forest", CardType::Land, ManaColor::Green),
            ],
            vec![
                fixture_card(TOOL, A, Zone::Battlefield),
                fixture_card(AURA, A, Zone::Hand),
                fixture_card(ELVES, A, Zone::Battlefield),
                fixture_card(FOREST, A, Zone::Battlefield),
                fixture_card(FOREST, A, Zone::Battlefield),
            ],
        );
        let tool = stable_object(&game, TOOL);
        let host = stable_object(&game, ELVES);
        let equip = command(
            &game,
            A,
            |action| matches!(action, Action::Activate { source, .. } if *source == tool),
            vec![target(Target::Object { object: host })],
        );
        game.submit(&equip).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);

        let cast = command(
            &game,
            A,
            |action| matches!(action, Action::Cast { .. }),
            vec![target(Target::Object { object: host })],
        );
        game.submit(&cast).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        let aura = stable_object(&game, AURA);
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let power = |game: &Game| {
            current_characteristics(&game.state, &game.catalog, host)
                .unwrap()
                .unwrap()
                .power
        };
        assert_eq!(power(&restored), Some(base));
        restored.state.detach(aura).unwrap();
        assert_eq!(power(&restored), Some(after));
    }
}

#[test]
fn fixed_draw_sequences_keep_legal_clauses_after_a_response_and_restore() {
    use crate::game::artifacts::fixture_catalog_v6;
    use crate::game::events::EventKind;
    use crate::game::artifacts::recipient::{DestructionBatch, RecipientRef, RegenerationPolicy};
    use crate::game::scheduler::SchedulerEvent;

    let permanent = TargetRequirement::Object { predicate: ObjectPredicate {
        zones: vec![Zone::Battlefield], ..Default::default()
    }};
    let converge = AmountExpr::Captured(BoundAmountRef::CastManaColorCount);
    for destruction in [false, true] {
        let mut spell = card(BOLT, "Ordered draw", CardType::Instant, ManaColor::Red);
        spell.abilities[0].targets = if destruction {
            vec![permanent.clone(), TargetRequirement::Player]
        } else {
            vec![TargetRequirement::Player, TargetRequirement::AnyTarget]
        };
        spell.abilities[0].instructions = if destruction {
            vec![
                Operation::DestructionBatch { batch: DestructionBatch {
                    recipients: RecipientRef::AnnouncedTarget { slot: 0 },
                    regeneration: RegenerationPolicy::Allowed,
                }},
                Operation::DrawFor { amount: 4, recipient: RecipientRef::AnnouncedTarget { slot: 1 }},
                Operation::ExtraTurn { recipient: RecipientRef::Controller },
                Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None },
            ]
        } else {
            vec![
                Operation::DrawForAmount { target: 0, amount: converge.clone() },
                Operation::DamageAmount { target: 1, amount: converge.clone() },
                Operation::GainLifeAmount { recipient: RecipientRef::Controller, amount: converge.clone() },
            ]
        };
        let mut wrong = spell.clone();
        wrong.abilities[0].targets.reverse();
        assert!(fixture_catalog_v6(vec![wrong]).is_err());

        for protect_creature in [false, true] {
            let mut answer = card(COUNTERSPELL, "Protection response", CardType::Instant, ManaColor::Blue);
            answer.mana_cost = Some(fixed_cost(0));
            if protect_creature {
                answer.abilities[0].targets = vec![TargetRequirement::Creature];
                answer.abilities[0].instructions = vec![Operation::ModifyTarget {
                    target: 0, condition: None, modifier: Modifier {
                        keywords: vec![Keyword::Hexproof], ..Default::default()
                    },
                }];
            } else {
                answer.abilities[0].instructions = vec![Operation::ControllerHexproofUntilEndOfTurn];
            }
            let mut rows = vec![
                fixture_card(BOLT, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(COUNTERSPELL, B, Zone::Hand),
                fixture_card(ELVES, B, Zone::Battlefield),
            ];
            rows.extend((0..4).map(|_| fixture_card(MOUNTAIN, B, Zone::Library)));
            let mut game = v6_game(vec![spell.clone(), answer,
                card(ELVES, "Creature", CardType::Creature, ManaColor::Green),
                card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            ], rows);
            let creature = stable_object(&game, ELVES);
            let source = stable_object(&game, BOLT);
            let object = Target::Object { object: creature };
            let player = Target::Player { seat: B };
            let roles = if destruction { [object, player] } else { [player, object] };
            let inputs = roles.into_iter().enumerate().map(|(slot, target)| {
                choice(&format!("target_{slot}"), vec![ChoiceValue::Target { target }])
            }).collect();
            let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), inputs);
            game.submit(&cast).unwrap();
            pass(&mut game, A);
            let response = command(&game, B, |action| matches!(action, Action::Cast { .. }),
                if protect_creature { vec![target(object)] } else { vec![] });
            game.submit(&response).unwrap();
            pass(&mut game, B);
            pass(&mut game, A);
            let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
            pass(&mut restored, A);
            let resolved = pass(&mut restored, B);
            let draws = if protect_creature { if destruction { 4 } else { 1 } } else { 0 };
            assert_eq!(restored.state.objects_in(B, Zone::Hand).len(), draws);
            if destruction {
                assert_eq!(restored.state.card(creature.id).unwrap().zone,
                    if protect_creature { Zone::Battlefield } else { Zone::Graveyard });
                assert_eq!(restored.state.card(source.id).unwrap().zone, Zone::Exile);
                assert!(resolved.events.iter().any(|event|
                    matches!(event.kind, EventKind::Scheduler(SchedulerEvent::ExtraTurnScheduled { .. }))));
            } else {
                assert_eq!(restored.state.player(A).unwrap().life, 41);
                assert!(restored.state.object(creature).is_ok());
                assert_eq!(resolved.events.iter().any(|event| matches!(event.kind,
                    EventKind::Damage { target: crate::game::events::DamageTarget::Object(object), dealt: 1, .. }
                        if object == creature)), !protect_creature);
            }
        }
    }
}

#[test]
fn paid_choose_one_graveyard_exile_rechecks_the_original_twice_x_group() {
    use crate::game::actions::QuotedSlotDomain;
    use crate::game::artifacts::{fixture_catalog_v6, ModeDefinition, action_targets::{TargetCount, TargetGroup, TargetGroupId}};
    use crate::game::artifacts::cost::ModeId;
    use crate::game::artifacts::instruction::AnnouncedTargetMove;
    use crate::game::artifacts::recipient::RecipientRef;

    let graveyard = ObjectPredicate { zones: vec![Zone::Graveyard], ..Default::default() };
    let x = AmountExpr::Captured(BoundAmountRef::AnnouncedX);
    let negative = AmountExpr::Adjusted { expr: Box::new(x.clone()),
        arithmetic: AmountArithmetic { multiplier: -1, ..Default::default() } };
    let mut spell = card(BOLT, "Choose-one graveyard exile", CardType::Instant, ManaColor::Red);
    spell.abilities[0].costs = Some(CostSpec { x_units: 1, ..Default::default() });
    spell.abilities[0].modes = vec![
        ModeDefinition {
            id: ModeId(0), targets: vec![TargetRequirement::Creature], target_groups: vec![],
            instructions: vec![Operation::ModifyTargetDynamic {
                target: 0, power: negative.clone(), toughness: negative,
                keywords: vec![], up_to: None, condition: None,
            }, Operation::GainLifeAmount { amount: x, recipient: RecipientRef::Controller }],
            distinct_this_turn: false,
        },
        ModeDefinition {
            id: ModeId(1), targets: vec![],
            target_groups: vec![TargetGroup::new(TargetGroupId(0),
                TargetRequirement::AnyGraveyard { predicate: graveyard.clone(), maximum_mana_value: None },
                TargetCount::AnnouncedX { minimum: 0, coefficient: 2, up_to: true })],
            instructions: vec![Operation::MoveAnnouncedTargets { movement: AnnouncedTargetMove::GraveyardToExile }],
            distinct_this_turn: false,
        },
    ];
    let mut wrong = spell.clone();
    wrong.abilities[0].modes[1].target_groups[0].count =
        TargetCount::AnnouncedX { minimum: 0, coefficient: 1, up_to: true };
    assert!(fixture_catalog_v6(vec![wrong]).is_err());

    let mut recover = card(COUNTERSPELL, "Recover in response", CardType::Instant, ManaColor::Blue);
    recover.mana_cost = Some(fixed_cost(0));
    recover.abilities[0].targets = vec![TargetRequirement::OwnGraveyard {
        predicate: graveyard, maximum_mana_value: None,
    }];
    recover.abilities[0].instructions = vec![Operation::ReturnToHand { target: 0 }];
    let mut game = v6_game(vec![spell, recover,
        card(ELVES, "First target", CardType::Creature, ManaColor::Green),
        card(ISAMARU, "Second target", CardType::Creature, ManaColor::White),
        card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
    ], vec![
        fixture_card(BOLT, A, Zone::Hand),
        fixture_card(MOUNTAIN, A, Zone::Battlefield),
        fixture_card(MOUNTAIN, A, Zone::Battlefield),
        fixture_card(MOUNTAIN, A, Zone::Graveyard),
        fixture_card(ELVES, A, Zone::Graveyard),
        fixture_card(ISAMARU, B, Zone::Graveyard),
        fixture_card(COUNTERSPELL, B, Zone::Hand),
    ]);
    let first = stable_object(&game, ELVES);
    let second = stable_object(&game, ISAMARU);
    let extra = game.state.cards().find(|card| card.definition == MOUNTAIN && card.zone == Zone::Graveyard)
        .unwrap().reference();
    let slot_id = "mode_1_target_group_0";
    let value = |object| ChoiceValue::Target { target: Target::Object { object } };
    let is_cast = |action: &Action| matches!(action, Action::Cast { .. });
    let offer = decision(&game, A).offers.into_iter().find(|offer| is_cast(&offer.action))
        .expect("choose-one spell has a legal twice-X graveyard mode");
    let slot = offer.choices.iter().find(|slot| slot.id == slot_id).unwrap();
    assert_eq!((slot.min, slot.max, slot.options.len()), (0, 3, 3));
    for object in [first, second, extra] {
        assert!(slot.options.contains(&value(object)));
    }

    let prefix = |x| vec![
        choice("mode", vec![ChoiceValue::Option { id: "mode_1".into() }]),
        choice("x", vec![ChoiceValue::Number { value: x }]),
    ];
    for (x, maximum) in [(0, 0), (1, 2)] {
        let quote = current_quote(&game, A, &offer, prefix(x)).unwrap();
        assert!(quote.updates.iter().any(|update| update.slot == slot_id
            && matches!(&update.domain, QuotedSlotDomain::Constrained { min: 0, max, .. }
                if *max == maximum)));
    }
    let select = |objects: &[ObjectRef]| {
        let mut choices = prefix(1);
        choices.push(choice(slot_id, objects.iter().copied().map(value).collect()));
        choices
    };
    let too_many = select(&[first, second, extra]);
    assert_eq!(current_quote(&game, A, &offer, too_many.clone()).unwrap_err().code,
        ErrorCode::InvalidSelection);
    let refused = command(&game, A, is_cast, too_many);
    reject_unchanged(&mut game, &refused, ErrorCode::InvalidSelection);
    let cast = command(&game, A, is_cast, select(&[first, second]));
    game.submit(&cast).unwrap();
    let [entry] = crate::game::scheduler::stack(&game.state)
    else { panic!("paid exile spell should be on the stack"); };
    let declaration = &entry.paid_cost.as_ref().unwrap().declaration;
    assert_eq!(declaration.announced_x, Some(1));
    assert_eq!(declaration.mode, Some(ModeId(1)));
    assert_eq!(declaration.target_groups[0].count, 2);
    pass(&mut game, A);
    let reply = command(&game, B, |action| matches!(action, Action::Cast { .. }),
        vec![target(Target::Object { object: second })]);
    game.submit(&reply).unwrap();
    pass(&mut game, B);
    pass(&mut game, A);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    assert_eq!(restored.state.card(first.id).unwrap().zone, Zone::Exile);
    assert_eq!(restored.state.card(second.id).unwrap().zone, Zone::Hand);
    assert_eq!(restored.state.card(extra.id).unwrap().zone, Zone::Graveyard);
}



#[test]
fn destroy_then_draw_excludes_only_the_announced_creature_incarnation() {
    use crate::game::artifacts::instruction::DrawResultSource;
    use crate::game::artifacts::recipient::{DestructionBatch, RecipientRef, RegenerationPolicy};
    let make_destroy = |id, name| {
        let mut spell = card(id, name, CardType::Instant, ManaColor::Red);
        spell.abilities[0].targets = vec![TargetRequirement::Creature];
        spell.abilities[0].instructions = vec![
            Operation::DestructionBatch { batch: DestructionBatch {
                recipients: RecipientRef::AnnouncedTarget { slot:0 },
                regeneration: RegenerationPolicy::Allowed,
            }},
        ];
        spell
    };
    let mut followup = make_destroy(BOLT,"Destruction with a death draw");
    followup.abilities[0].instructions.push(Operation::DrawFromResult {
        result: DrawResultSource::OtherCreatureDiedThisTurn,
    });
    for another in [false,true] {
        let mut rows = vec![
            fixture_card(BOLT,A,Zone::Hand), fixture_card(MOUNTAIN,A,Zone::Battlefield),
            fixture_card(MOUNTAIN,A,Zone::Library), fixture_card(ELVES,B,Zone::Battlefield),
        ];
        if another {
            rows.extend([
                fixture_card(COUNTERSPELL,A,Zone::Hand), fixture_card(MOUNTAIN,A,Zone::Battlefield),
                fixture_card(ISAMARU,B,Zone::Battlefield),
            ]);
        }
        let mut game = v6_game(vec![followup.clone(),make_destroy(COUNTERSPELL,"Earlier destruction"),
            card(MOUNTAIN,"Mountain",CardType::Land,ManaColor::Red),
            card(ELVES,"Final target",CardType::Creature,ManaColor::Green),
            card(ISAMARU,"Other target",CardType::Creature,ManaColor::White),
        ],rows);
        let cast = |game: &Game, spell, object| command(game,A,
            |action| matches!(action,Action::Cast {source,..} if *source==spell),
            vec![target(Target::Object {object})]);
        if another {
            let earlier = cast(&game,stable_object(&game,COUNTERSPELL),stable_object(&game,ISAMARU));
            game.submit(&earlier).unwrap();
            pass(&mut game,A);
            pass(&mut game,B);
        }
        let spell = stable_object(&game,BOLT);
        let object = stable_object(&game,ELVES);
        let wrong = command(&game,A,|action|matches!(action,Action::Cast {source,..} if *source==spell),
            vec![target(Target::Player {seat:B})]);
        reject_unchanged(&mut game,&wrong,ErrorCode::InvalidSelection);
        let exact = cast(&game,spell,object);
        game.submit(&exact).unwrap();
        let mut replay = Game::restore(game.catalog.clone(),game.snapshot()).unwrap();
        for seat in [A,B] {
            assert_eq!(pass(&mut game,seat).events,pass(&mut replay,seat).events);
        }
        assert_eq!(snapshot(&game),snapshot(&replay));
        assert_eq!(replay.state.objects_in(A,Zone::Hand).len(),usize::from(another));
    }
}

#[test]
fn destroy_nonbasic_controller_damage_uses_exact_land_facts_after_restore() {
    use crate::game::artifacts::recipient::{DestructionBatch, RecipientRef, RegenerationPolicy};
    let mut spell = card(BOLT,"Non-Swamp destruction",CardType::Sorcery,ManaColor::Red);
    spell.abilities[0].targets = vec![TargetRequirement::Object { predicate: ObjectPredicate {
        zones:vec![Zone::Battlefield],types_any:vec![CardType::Land],subtypes_none:vec!["swamp".into()],
        ..Default::default()
    }}];
    spell.abilities[0].instructions = vec![
        Operation::DestructionBatch { batch:DestructionBatch {
            recipients:RecipientRef::AnnouncedTarget {slot:0},regeneration:RegenerationPolicy::Allowed,
        }},
        Operation::DamageNonbasicDestroyTargetController {amount:2},
    ];
    for basic in [false,true] {
        let mut land = card(FOREST,"Forest",CardType::Land,ManaColor::Green);
        land.basic = basic;
        let mut game = v6_game(vec![spell.clone(),land,card(MOUNTAIN,"Mountain",CardType::Land,ManaColor::Red)],
            vec![fixture_card(BOLT,A,Zone::Hand),fixture_card(MOUNTAIN,A,Zone::Battlefield),
                fixture_card(FOREST,B,Zone::Battlefield)]);
        let object = stable_object(&game,FOREST);
        let choose = |target_value| command(&game,A,|action|matches!(action,Action::Cast {..}),vec![target(target_value)]);
        let wrong = choose(Target::Player {seat:B});
        let exact = choose(Target::Object {object});
        reject_unchanged(&mut game,&wrong,ErrorCode::InvalidSelection);
        game.submit(&exact).unwrap();
        let mut replay = Game::restore(game.catalog.clone(),game.snapshot()).unwrap();
        for seat in [A,B] {
            assert_eq!(pass(&mut game,seat).events,pass(&mut replay,seat).events);
        }
        assert_eq!(snapshot(&game),snapshot(&replay));
        assert_eq!(replay.state.card(object.id).unwrap().zone,Zone::Graveyard);
        assert_eq!(replay.state.player(B).unwrap().life,if basic {40} else {38});
    }
}
