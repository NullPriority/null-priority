    #[test]
    fn explore_observers_split_land_nonland_and_empty_library_across_restore() {
        use _np_rules_native::game::artifacts::{CounterKind, HandSelection};
        use _np_rules_native::game::events::LibraryTiming;
        let watcher_trigger = |id, action, operation| AbilityDefinition {
            id,
            kind: AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Library { action, player: PlayerRelation::Controller },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }) },
            ..spell_ability(WATCHER, vec![], vec![operation])
        };
        let watcher = creature_def(WATCHER, "Explore observer", &[], 1, 1, ManaColor::Red, vec![], vec![
            watcher_trigger(format!("{WATCHER}:entry-land"),
                LibraryTiming::ExploringCreatureControllerLand,
                Operation::SelectFromHand { instruction: HandSelection::PutLandTapped }),
            watcher_trigger(format!("{WATCHER}:entry-nonland"),
                LibraryTiming::ExploringCreatureControllerNonland,
                Operation::AddSourceCounters { kind: CounterKind::PlusOnePlusOne, count: 1 }),
        ]);
        let mut explore = spell_ability(CREATURE_A, vec![], vec![Operation::Explore]);
        explore.id = format!("{CREATURE_A}:entry");
        explore.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        let explorer = creature_def(CREATURE_A, "Explorer", &[], 1, 1, ManaColor::Red, vec![], vec![explore]);
        let filler = creature_def(CREATURE_B, "Nonland top", &[], 1, 1, ManaColor::Red, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![watcher, explorer, filler, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        for top in [Some(MOUNTAIN), Some(CREATURE_B), None] {
            let mut setup = vec![
                fixture_card(WATCHER, A, Zone::Battlefield), fixture_card(CREATURE_A, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Hand),
            ];
            if let Some(top) = top { setup.push(fixture_card(top, A, Zone::Library)); }
            let mut game = game_with(catalog.clone(), setup);
            let watcher = find_ref(&game, A, Zone::Battlefield, WATCHER);
            let explorer = find_ref(&game, A, Zone::Hand, CREATURE_A);
            let land = find_ref(&game, A, Zone::Hand, MOUNTAIN);
            fund_red_casts(&mut game, 1);
            submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == explorer), vec![]);
            pass_round(&mut game, [A, B]);
            pass_round(&mut game, [A, B]);
            let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            if top == Some(CREATURE_B) {
                let nonland = find_ref(&game, A, Zone::Library, CREATURE_B);
                submit_matching(&mut game, |action| *action == Action::Choose, vec![
                    ChoiceInput { slot: "explore_top".into(), values: vec![
                        ChoiceValue::Target { target: Target::Object { object: nonland } },
                    ] },
                ]);
                resolve_stack(&mut game);
            } else if top == Some(MOUNTAIN) {
                pass_round(&mut game, [A, B]);
                submit_matching(&mut game, |action| *action == Action::Choose, vec![
                    ChoiceInput { slot: "selection_cards".into(), values: vec![
                        ChoiceValue::Target { target: Target::Object { object: land } },
                    ] },
                ]);
                let entered = game.trusted_state().card(land.id).unwrap();
                assert_eq!(entered.zone, Zone::Battlefield);
                assert!(entered.tapped);
            } else {
                assert!(scheduler::stack(game.trusted_state()).is_empty());
            }
            assert_eq!(game.trusted_state().counter_count(watcher, "+1/+1").unwrap(),
                u32::from(top == Some(CREATURE_B)));
            let explorer = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
            assert_eq!(game.trusted_state().counter_count(explorer, "+1/+1").unwrap(),
                u32::from(top != Some(MOUNTAIN)));
        }
    }

    fn investigation_clue(card: &str, parent: &str, id: &str) -> _np_rules_native::game::artifacts::TokenDefinition {
        use _np_rules_native::game::artifacts::TokenDefinition;
        let mut sacrifice = equipment_def(EQUIPMENT, "Activation template").abilities.pop().unwrap();
        sacrifice.id = format!("{id}:activated:0");
        let AbilityKind::Activated { activation } = &mut sacrifice.kind else { unreachable!() };
        activation.timing = ActivationTiming::Priority;
        activation.cost.sacrifice_source = true;
        activation.cost.mana.generic = 2;
        sacrifice.targets.clear();
        sacrifice.instructions = vec![Operation::Draw { amount: 1 }];
        let mut token = TokenDefinition {
            id: id.into(), parent_card: card.into(), parent_ability: parent.into(), instruction_path: None,
            definition_sha256: String::new(), name: "Clue Token".into(), card_types: vec![CardType::Artifact],
            subtypes: vec!["clue".into()], colors: vec![], power: None, toughness: None,
            keywords: vec![], abilities: vec![sacrifice], legendary: false,
        };
        token.definition_sha256 = canonical_sha256(&serde_json::to_value(&token).unwrap(), "definition_sha256");
        token
    }

    #[test]
    fn first_investigation_uses_keyword_actions_and_does_not_recurse_after_restore() {
        use _np_rules_native::game::artifacts::instruction::InvestigateCount;
        use _np_rules_native::game::artifacts::quantity::AmountExpr;
        let parent = format!("{WATCHER}:investigate");
        let watcher_token = format!("token:{parent}:0");
        let mut spell = red_untargeted_instant(0);
        let spell_id = spell.abilities[0].id.clone();
        let spell_token = format!("token:{spell_id}:0");
        let investigate = |id: &str, count| Operation::InvestigateSequential {
            clue_token: id.into(), count: InvestigateCount::Amount { expr: AmountExpr::Fixed(count) },
        };
        let mut trigger = spell_ability(WATCHER, vec![], vec![investigate(&watcher_token, 1)]);
        trigger.id = parent.clone();
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield, timing: Timing::FirstInvestigation,
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }) };
        spell.abilities[0].instructions = vec![investigate(&spell_token, 2)];
        let catalog = fixture_catalog_v6_with_tokens(vec![
            creature_def(WATCHER, "Investigation watcher", &[], 1, 1, ManaColor::Red, vec![], vec![trigger]),
            spell, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ], vec![investigation_clue(WATCHER, &parent, &watcher_token), investigation_clue(INSTANT_SPELL, &spell_id, &spell_token)]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(WATCHER, A, Zone::Battlefield), fixture_card(WATCHER, B, Zone::Battlefield),
            fixture_card(INSTANT_SPELL, A, Zone::Hand), fixture_card(MOUNTAIN, A, Zone::Battlefield),
        ]);
        fund_red_casts(&mut game, 1);
        cast_red_instant(&mut game);
        let first = pass_round(&mut game, [A, B]);
        assert_eq!(first.events.iter().filter(|event| matches!(event.kind,
            EventKind::Investigated { seat: A })).count(), 2);
        assert_eq!(scheduler::stack(game.trusted_state()).len(), 1);
        let investigations: Vec<_> = first.events.iter().filter_map(|event| {
            matches!(event.kind, EventKind::Investigated { seat: A }).then_some(event.id)
        }).collect();
        let mut forged = serde_json::to_value(game.snapshot()).unwrap();
        let receipt = &mut forged["state"]["scheduler"]["stack"][0]["trigger_occurrence"]["cause"];
        assert_eq!(*receipt, serde_json::json!(investigations[0]));
        *receipt = serde_json::json!(investigations[1]);
        let forged = serde_json::from_value(forged).unwrap();
        assert!(Game::restore(catalog.clone(), forged).is_err());
        let mut restored = Game::restore(catalog, game.snapshot()).unwrap();
        resolve_stack(&mut restored);
        assert_eq!(restored.trusted_state().battlefield().filter(|card|
            card.controller == A && card.definition == spell_token).count(), 2);
        assert_eq!(restored.trusted_state().battlefield().filter(|card|
            card.controller == A && card.definition == watcher_token).count(), 1);
        assert!(!restored.trusted_state().battlefield().any(|card|
            card.controller == B && card.definition == watcher_token));
    }

    #[test]
    fn combat_investigation_finishes_each_clue_before_clearing_goad() {
        use _np_rules_native::game::artifacts::instruction::InvestigateCount;
        let parent = format!("{WATCHER}:combat-investigation");
        let token = format!("token:{parent}:0");
        let mut watcher = spell_ability(WATCHER, vec![], vec![Operation::InvestigateSequential {
            clue_token: token.clone(), count: InvestigateCount::GoadedCreaturesThenClear,
        }]);
        watcher.id = parent.clone();
        watcher.kind = AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Step { step: Step::BeginningCombat,
                player: StepPlayer::Controller(PlayerRelation::Controller),
                only_first_postcombat_main: false },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }) };
        let mut goad = red_untargeted_instant(0);
        goad.abilities[0].targets = vec![TargetRequirement::Creature];
        goad.abilities[0].instructions = vec![Operation::Goad { target: 0, rest_of_game: false }];
        let catalog = fixture_catalog_v6_with_tokens(vec![
            creature_def(WATCHER, "Combat investigator", &[], 1, 1, ManaColor::Red, vec![], vec![watcher]),
            creature_def(CREATURE_A, "Goaded fixture", &[], 2, 2, ManaColor::Red, vec![], vec![]),
            goad, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ], vec![investigation_clue(WATCHER, &parent, &token)]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(WATCHER, A, Zone::Battlefield),
            fixture_card(CREATURE_A, A, Zone::Battlefield), fixture_card(CREATURE_A, B, Zone::Battlefield),
            fixture_card(INSTANT_SPELL, A, Zone::Hand), fixture_card(INSTANT_SPELL, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Battlefield),
        ]);
        let own = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
        let other = find_ref(&game, B, Zone::Battlefield, CREATURE_A);
        fund_red_casts(&mut game, 2);
        for object in [own, other] {
            submit_matching(&mut game, |action| matches!(action, Action::Cast { .. }), vec![
                ChoiceInput { slot: "target_0".into(), values: vec![
                    ChoiceValue::Target { target: Target::Object { object } },
                ] },
            ]);
            resolve_stack(&mut game);
        }
        assert!(game.trusted_state().is_goaded(own) && game.trusted_state().is_goaded(other));
        pass_round(&mut game, [A, B]);
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        let transition = pass_round(&mut game, [A, B]);
        let investigate = transition.events.iter().position(|row|
            matches!(row.kind, EventKind::Investigated { seat: A })).unwrap();
        let clear = transition.events.iter().position(|row|
            matches!(row.kind, EventKind::GoadDesignationCleared { permanent } if permanent == own)).unwrap();
        assert!(investigate < clear);
        assert!(!game.trusted_state().is_goaded(own));
        assert!(game.trusted_state().is_goaded(other));
        assert_eq!(game.trusted_state().battlefield().filter(|card| card.definition == token).count(), 1);
    }

    #[test]
    fn committed_life_gain_payment_uses_original_amount_after_restore() {
        use _np_rules_native::game::artifacts::instruction::OptionalPaymentCost;
        use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
        use _np_rules_native::game::artifacts::trigger::{LifeDirection, PlayerRelation};
        use _np_rules_native::game::artifacts::RecipientRef;

        let watcher = creature_def(WATCHER, "Life receipt observer", &[], 2, 2, ManaColor::Black,
            vec![], vec![triggered_ability(WATCHER, "life-gain-payment", Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Life { recipient: PlayerRelation::Controller, direction: LifeDirection::Gain },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }, vec![Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller, cost: OptionalPaymentCost::PayLifeFromGain, mandatory: false,
                then_body: vec![Operation::DrawAmount {
                    amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
                }],
                else_body: vec![],
            }])]);
        let mut gain = red_untargeted_instant(0);
        gain.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        let gain_id = gain.id.clone();
        gain.abilities = vec![spell_ability(&gain_id, vec![], vec![Operation::GainLife { amount: 2 }])];
        let catalog = fixture_catalog_v6(vec![watcher, gain, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(WATCHER, A, Zone::Battlefield), fixture_card(&gain_id, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Library), fixture_card(MOUNTAIN, A, Zone::Library),
            fixture_card(MOUNTAIN, A, Zone::Library),
        ]);
        let spell = find_ref(&game, A, Zone::Hand, &gain_id);
        submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == spell),
            vec![]);
        pass_round(&mut game, [A, B]);
        pass_round(&mut game, [A, B]);
        let snapshot = game.snapshot();
        let hand_before = game.trusted_state().objects_in(A, Zone::Hand).len();
        let life_before = game.trusted_state().player(A).unwrap().life;
        for pay in [false, true] {
            let mut replay = Game::restore(catalog.clone(), snapshot.clone()).unwrap();
            assert_eq!(replay.decision_owner(), Some(A));
            assert!(replay.observe(Viewer::Seat(B)).unwrap().decision.is_none());
            let decision = replay.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            let offer = decision.offers.iter().find(|offer| offer.action == Action::Choose).unwrap();
            let answer = ChoiceValue::Option { id: if pay { "pay".into() } else { "decline".into() } };
            let slot = offer.choices.iter().find(|slot| slot.options.contains(&answer)).unwrap();
            submit_matching(&mut replay, |action| *action == Action::Choose, vec![
                ChoiceInput { slot: slot.id.clone(), values: vec![answer] }
            ]);
            assert_eq!(replay.trusted_state().player(A).unwrap().life, life_before - if pay { 2 } else { 0 });
            assert_eq!(replay.trusted_state().objects_in(A, Zone::Hand).len(), hand_before + if pay { 2 } else { 0 });
        }
    }

    #[test]
    fn reflexive_paid_creature_power_uses_sacrifice_facts_after_restore() {
        use _np_rules_native::game::artifacts::instruction::OptionalPaymentCost;
        use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
        use _np_rules_native::game::artifacts::{ControllerRelation, RecipientRef};
        use _np_rules_native::game::events::AttackSubject;
        for (giant, shorthand) in [(false, false), (true, false), (true, true)] {
            let mut watcher = creature_def(WATCHER, "Sacrifice attack source", &[], 6, 6, ManaColor::Red, vec![],
                vec![triggered_ability(WATCHER, "sacrifice-attacker-power", Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack { subject: if giant { AttackSubject::Source }
                        else { AttackSubject::SourceWithMinTotalPower { minimum:6 } } },
                    cardinality: Cardinality::EachMember, limit: None, intervening: None,
                }, vec![Operation::OfferOptionalPayment {
                    payer: RecipientRef::Controller, mandatory: false, else_body: vec![],
                    cost: OptionalPaymentCost::Sacrifice { amount: 1, predicate: ObjectPredicate {
                        zones:vec![Zone::Battlefield], types_any:vec![CardType::Creature],
                        controller:ControllerRelation::ContextController, exclude_source:true, known_to_actor:Some(true),
                        ..Default::default()
                    }},
                    then_body: vec![Operation::ReflexiveTrigger { controller:RecipientRef::Controller,
                        target_schema_present:true, paid_x_binding:false, target_groups:vec![], mechanic_ids:vec![],
                        targets:vec![if giant { TargetRequirement::AnyTarget } else { TargetRequirement::Creature }],
                        body:vec![Operation::DamageAmount { target:0,
                            amount:AmountExpr::Captured(BoundAmountRef::ReflexiveSacrificedCreaturePower {
                                double_for_subtype:giant.then_some(_np_rules_native::game::artifacts::quantity::SacrificePowerSubtype::Giant),
                            }),
                        }],
                    }],
                }])]);
            if shorthand {
                watcher.abilities[1].kind = AbilityKind::Triggered { event: TriggerEvent::SelfAttacked };
            }
            let catalog = fixture_catalog_v6(vec![watcher,
                creature_def(CREATURE_A, "Donor", if giant { &["giant"] } else { &["scout"] }, 3, 3,
                    ManaColor::Green, vec![], vec![]),
                creature_def(CREATURE_B, "Recipient", &[], 2, 8, ManaColor::Green, vec![], vec![]),
            ]);
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(WATCHER,A,Zone::Battlefield), fixture_card(CREATURE_A,A,Zone::Battlefield),
                fixture_card(CREATURE_B,B,Zone::Battlefield),
            ]);
            let source = find_ref(&game,A,Zone::Battlefield,WATCHER);
            let donor = find_ref(&game,A,Zone::Battlefield,CREATURE_A);
            let target = find_ref(&game,B,Zone::Battlefield,CREATURE_B);
            for _ in 0..10 {
                if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break }
                pass_round(&mut game,[A,B]);
            }
            submit_matching(&mut game, |action| *action == Action::DeclareAttackers, vec![
                ChoiceInput { slot: declaration_slot_id(source), values: vec![
                    ChoiceValue::Target { target: Target::Player { seat:B } },
                ] },
            ]);
            pass_round(&mut game,[A,B]);
            let choice = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            let cost = choice.offers.iter().flat_map(|offer| &offer.choices)
                .find(|slot| slot.id == "optional_payment_objects").unwrap();
            assert!(!cost.options.contains(&ChoiceValue::CostObject { object:source }));
            submit_matching(&mut game, |action| *action == Action::Choose, vec![
                ChoiceInput { slot:"optional_payment".into(),values:vec![ChoiceValue::Option { id:"pay".into() }] },
                ChoiceInput { slot:"optional_payment_objects".into(),values:vec![ChoiceValue::CostObject { object:donor }] },
            ]);
            let mut restored = Game::restore(catalog, game.snapshot()).unwrap();
            for branch in [&mut game,&mut restored] {
                submit_matching(branch, |action| matches!(action, Action::ChooseTriggerTargets { .. }), vec![
                    ChoiceInput { slot:"target_0".into(), values:vec![ChoiceValue::Target {
                        target:Target::Object { object:target },
                    }] },
                ]);
                resolve_stack(branch);
            }
            assert_eq!(restored.snapshot(),game.snapshot());
            assert_eq!(restored.trusted_state().object(target).unwrap().marked_damage, if giant { 6 } else { 3 });
        }
    }
