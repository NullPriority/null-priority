    #[test]
    fn extra_blocker_shrink_uses_actual_assignments_after_restore() {
        use _np_rules_native::game::events::BlockSubject;
        let mut attacker = creature_def(CREATURE_A,"Blocked source",&[],5,5,ManaColor::Green,vec![],vec![]);
        attacker.abilities.push(triggered_ability(CREATURE_A,"becomes-blocked",Subscription {
            source:SourceRoster::Battlefield,
            timing:Timing::Block {subject:BlockSubject::SourceBecomesBlocked},
            cardinality:Cardinality::EachMember,limit:None,intervening:None,
        },vec![Operation::ModifySourcePerExtraBlocker {amount:0,shrink:Some([-2,-1])}]));
        let blocker = creature_def(BLOCKER,"Blocker",&[],1,5,ManaColor::White,vec![],vec![]);
        let catalog = fixture_catalog_v6(vec![attacker,blocker]);
        for count in [1,2] {
            let mut game = game_with(catalog.clone(),vec![
                fixture_card(CREATURE_A,A,Zone::Battlefield),
                fixture_card(BLOCKER,B,Zone::Battlefield),fixture_card(BLOCKER,B,Zone::Battlefield),
            ]);
            let attacker = find_ref(&game,A,Zone::Battlefield,CREATURE_A);
            let blockers: Vec<_> = game.trusted_state().battlefield()
                .filter(|card|card.controller == B).map(|card|card.reference()).collect();
            for _ in 0..10 {
                if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break; }
                pass_round(&mut game,[A,B]);
            }
            submit_matching(&mut game,|action|*action==Action::DeclareAttackers,vec![ChoiceInput {
                slot:declaration_slot_id(attacker),values:vec![ChoiceValue::Target {target:Target::Player {seat:B}}],
            }]);
            pass_round(&mut game,[A,B]);
            let choices = blockers.into_iter().take(count).map(|blocker|ChoiceInput {
                slot:declaration_slot_id(blocker),values:vec![ChoiceValue::Target {target:Target::Object {object:attacker}}],
            }).collect();
            submit_matching(&mut game,|action|*action==Action::DeclareBlockers,choices);
            assert_eq!(scheduler::stack(game.trusted_state()).len(),1);
            let mut replay = Game::restore(catalog.clone(),game.snapshot()).unwrap();
            resolve_stack(&mut replay);
            let facts = _np_rules_native::game::layers::current_characteristics(
                replay.trusted_state(),&catalog,attacker,
            ).unwrap().unwrap();
            assert_eq!((facts.power,facts.toughness), if count==1 {(Some(5),Some(5))} else {(Some(3),Some(4))});
        }
    }

    #[test]
    fn self_attack_counter_counts_newly_modified_other_creature_after_restore() {
        use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectStatePredicate};
        use _np_rules_native::game::artifacts::quantity::{AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction};
        use _np_rules_native::game::artifacts::recipient::{DamageBatch, RecipientRef};
        use _np_rules_native::game::artifacts::{CounterKind, ObjectPredicate};
        use _np_rules_native::game::events::AttackSubject;

        let c = SeatId(2);
        let own_creature = ObjectPredicate {
            zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
            types_any: vec![CardType::Creature], ..Default::default()
        };
        let catalog = fixture_catalog_v6(vec![
            creature_def(WATCHER, "Counter attacker", &[], 3, 3, ManaColor::Red, vec![Keyword::Haste],
                vec![triggered_ability(WATCHER, "attack-counters", Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack { subject: AttackSubject::Source },
                    cardinality: Cardinality::EachMember, limit: None, intervening: None,
                }, vec![Operation::AddCounters { target: 0, kind: CounterKind::PlusOnePlusOne, count: 1 },
                    Operation::DamageBatch { batch: DamageBatch {
                        amount: AmountExpr::PublicQuery {
                            read: ObjectRead::Current,
                            quantity: QueryQuantity {
                                domain: QueryDomain::Battlefield,
                                reduction: QueryReduction::Count,
                                predicate: ObjectPredicate {
                                    types_all: vec![CardType::Creature], types_any: vec![],
                                    state_predicate: Some(ObjectStatePredicate { modified: Some(true), ..Default::default() }),
                                    exclude_source: true, ..own_creature.clone()
                                },
                            },
                        },
                        recipients: vec![RecipientRef::Opponents],
                    } },
                ])]),
            creature_def(CREATURE_A, "Scout", &[], 2, 2, ManaColor::Green, vec![], vec![]),
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ].into_iter().map(|mut card| {
            if card.id == WATCHER {
                card.abilities[1].targets = vec![TargetRequirement::Object { predicate: own_creature.clone() }];
            }
            card
        }).collect());
        for target_source in [false, true] {
            let mut game = Game::from_checked_fixture(catalog.clone(), Fixture {
                game_id: "attack-counter-modified-creatures".into(), seed: 104, first_player: A,
                config: GameConfig::default(),
                players: ["A", "B", "C"].into_iter().map(|label| FixturePlayer {
                    label: label.into(), life: 40,
                }).collect(),
                cards: vec![
                    fixture_card(WATCHER, A, Zone::Battlefield),
                    fixture_card(CREATURE_A, A, Zone::Battlefield),
                    fixture_card(CREATURE_A, B, Zone::Battlefield),
                    fixture_card(MOUNTAIN, A, Zone::Library),
                ],
            }).unwrap();
            for _ in 0..30 {
                if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break; }
                pass(&mut game);
            }
            let source = find_ref(&game, A, Zone::Battlefield, WATCHER);
            let own = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
            let opponent = find_ref(&game, B, Zone::Battlefield, CREATURE_A);
            submit_matching(&mut game, |action| *action == Action::DeclareAttackers,
                vec![ChoiceInput { slot: declaration_slot_id(source),
                    values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }],
                }],
            );
            let choice = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            let slot = choice.offers.iter().find(|offer| matches!(offer.action, Action::ChooseTriggerTargets { .. }))
                .and_then(|offer| offer.choices.iter().find(|slot| slot.id == "target_0"))
                .expect("counter target offer");
            let target_value = |object| ChoiceValue::Target { target: Target::Object { object } };
            assert!(!slot.options.contains(&target_value(opponent)));
            let target = if target_source { source } else { own };
            submit_matching(&mut game, |action| matches!(action, Action::ChooseTriggerTargets { .. }),
                vec![ChoiceInput { slot: "target_0".into(), values: vec![target_value(target)] }],
            );
            let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            resolve_stack(&mut game);
            resolve_stack(&mut restored);
            assert_eq!(game.snapshot(), restored.snapshot());
            let state = restored.trusted_state();
            assert_eq!(state.counter_count(target, "+1/+1").unwrap(), 1);
            assert_eq!(state.player(A).unwrap().life, 40);
            let life = if target_source { 40 } else { 39 };
            assert_eq!(state.player(B).unwrap().life, life);
            assert_eq!(state.player(c).unwrap().life, life);
        }
    }

    #[test]
    fn attached_player_attack_rewards_and_loot_use_original_attacker_after_restore() {
        use _np_rules_native::game::artifacts::attachment::{AuraEnchant, PlayerEnchant};
        use _np_rules_native::game::artifacts::RecipientRef;
        use _np_rules_native::game::events::{
            AttackSubject, PlayerAttackedAttacker, PlayerAttackedDefender,
        };

        let c = SeatId(2);
        for (untap, own_attack, loot) in [
            (false, false, false), (false, true, false), (true, false, false), (true, true, false),
            (false, false, true), (false, true, true),
        ] {
            let enchant = AuraEnchant {
                ability: format!("{PLAYER_AURA}:static:front:n1"),
                predicate: None,
                player: Some(PlayerEnchant::Any),
            };
            let effects = if loot {
                use _np_rules_native::game::artifacts::instruction::OptionalPaymentCost;
                vec![Operation::OfferOptionalPayment {
                    payer: RecipientRef::AttackingPlayer,
                    cost: OptionalPaymentCost::Discard {
                        predicate: ObjectPredicate { zones: vec![Zone::Hand],
                            known_to_actor: Some(true), ..Default::default() },
                        amount: 1,
                    },
                    mandatory: false,
                    then_body: vec![Operation::DrawFor { amount: 1, recipient: RecipientRef::AttackingPlayer }],
                    else_body: vec![],
                }]
            } else if untap {
                Operation::attached_player_attack_untap_body().to_vec()
            } else {
                vec![Operation::Draw { amount: 1 },
                    Operation::DrawFor { amount: 1, recipient: RecipientRef::ContextPlayer }]
            };
            let aura = CardDefinition {
                layout: Default::default(), secondary_face: None, id: PLAYER_AURA.into(),
                name: "Player Aura".into(), card_types: vec![CardType::Enchantment],
                legendary: false, basic: false, snow: false, world: false, token: false,
                subtypes: vec!["aura".into()], power: None, toughness: None, keywords: vec![],
                colors: vec![], color_identity: vec![],
                mana_cost: Some(ManaCost { generic: if untap { 2 } else { 1 }, colored: [0; 6] }),
                abilities: vec![
                    spell_ability(PLAYER_AURA, vec![enchant.target_requirement()], vec![]),
                    triggered_ability(PLAYER_AURA, "attack-reward", Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Attack { subject: AttackSubject::PlayerAttacked {
                            attacker: PlayerAttackedAttacker::Any,
                            defender: PlayerAttackedDefender::AttachedPlayer,
                            min_attackers: 1, per_player: true,
                        }},
                        cardinality: Cardinality::EachMember, limit: None, intervening: None,
                    }, effects),
                ],
                aura_enchant: Some(enchant), source: card_provenance(), saga_final_chapter: None,
            };
            let scout = creature_def(CREATURE_A, "Scout", &[], 2, 2, ManaColor::White, vec![], vec![]);
            let mut definitions = vec![aura, scout, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)];
            if untap {
                let mut nonland = basic_land_def(EQUIPMENT, "Nonland mana source", ManaColor::Red);
                nonland.card_types = vec![CardType::Artifact];
                nonland.basic = false;
                nonland.subtypes.clear();
                nonland.mana_cost = Some(ManaCost { generic: 1, colored: [0; 6] });
                nonland.abilities.insert(0, spell_ability(EQUIPMENT, vec![], vec![]));
                definitions.push(nonland);
            }
            let catalog = fixture_catalog_v6(definitions);
            let attacking_seat = if own_attack { A } else { B };
            let unrelated_defender = if own_attack { B } else { A };
            let mut cards = vec![
                fixture_card(PLAYER_AURA, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
            ];
            cards.extend((0..3).map(|_| fixture_card(CREATURE_A, attacking_seat, Zone::Battlefield)));
            if untap {
                cards.push(fixture_card(EQUIPMENT, A, Zone::Battlefield));
                cards.push(FixtureCard { tapped: true, ..fixture_card(EQUIPMENT, c, Zone::Battlefield) });
            }
            if loot {
                cards.push(fixture_card(MOUNTAIN, attacking_seat, Zone::Hand));
            }
            cards.extend([A, B, c].into_iter().flat_map(|seat|
                (0..3).map(move |_| fixture_card(MOUNTAIN, seat, Zone::Library))));
            let mut game = Game::from_checked_fixture(catalog.clone(), Fixture {
                game_id: "player-aura-attack-rewards".into(), seed: 103, first_player: A,
                config: GameConfig::default(),
                players: ["A", "B", "C"].into_iter().map(|label| FixturePlayer {
                    label: label.into(), life: 40,
                }).collect(),
                cards,
            }).unwrap();

            for _ in 0..20 {
                if scheduler::turn(game.trusted_state()).step == Step::PrecombatMain { break; }
                pass(&mut game);
            }
            assert_eq!(scheduler::turn(game.trusted_state()).step, Step::PrecombatMain);
            if untap {
                for definition in [EQUIPMENT, MOUNTAIN] {
                    let source = find_ref(&game, A, Zone::Battlefield, definition);
                    submit_matching(&mut game,
                        |action| matches!(action, Action::Activate { source: announced, .. } if *announced == source),
                        vec![],
                    );
                }
            }
            let source = find_ref(&game, A, Zone::Hand, PLAYER_AURA);
            submit_matching(&mut game,
                |action| matches!(action, Action::Cast { source: announced, .. } if *announced == source),
                vec![ChoiceInput { slot: "target_0".into(), values: vec![
                    ChoiceValue::Target { target: Target::Player { seat: c } },
                ] }],
            );
            resolve_stack(&mut game);
            for _ in 0..75 {
                let state = game.trusted_state();
                let step = scheduler::turn(state).step;
                if step == Step::DeclareAttackers && state.active_player() == attacking_seat {
                    break;
                }
                let pilot = game.decision_owner().unwrap();
                let decision = game.observe(Viewer::Seat(pilot)).unwrap().decision.unwrap();
                if decision.offers.iter().any(|offer| offer.action == Action::DeclareAttackers) {
                    submit_matching(&mut game, |action| *action == Action::DeclareAttackers, vec![]);
                } else {
                    pass(&mut game);
                }
            }
            assert_eq!(game.trusted_state().active_player(), attacking_seat);
            assert_eq!(scheduler::turn(game.trusted_state()).step, Step::DeclareAttackers);
            let mut attackers = game.trusted_state().battlefield()
                .filter(|card| card.definition == CREATURE_A).map(|card| card.reference())
                .collect::<Vec<_>>();
            attackers.sort_unstable();
            let declared = submit_matching(&mut game, |action| *action == Action::DeclareAttackers,
                attackers.iter().zip([c, c, unrelated_defender]).map(|(&object, seat)| ChoiceInput {
                    slot: declaration_slot_id(object),
                    values: vec![ChoiceValue::Target { target: Target::Player { seat } }],
                }).collect());
            let receipts = declared.events.iter().filter_map(|event| match &event.kind {
                EventKind::TriggerDiscovered { occurrence } => Some(occurrence),
                _ => None,
            }).collect::<Vec<_>>();
            let [receipt] = receipts.as_slice() else { panic!("one receipt per attacked enchanted seat") };
            let mut forged = (**receipt).clone();
            let TriggerContext::Attack { recipient, .. } = &mut forged.context else {
                panic!("expected a direct declaration receipt")
            };
            *recipient = _np_rules_native::game::combat::AttackRecipient::Player(unrelated_defender);
            assert!(events::validate_trigger_receipt(game.trusted_state(), &catalog, &forged).is_err());

            let hands = |game: &Game| [A, B, c].map(|seat| game.trusted_state().cards()
                .filter(|card| card.owner == seat && card.zone == Zone::Hand).count());
            let prior_hands = hands(&game);
            let untap_cohorts = if untap {
                let objects = [find_ref(&game, A, Zone::Battlefield, EQUIPMENT),
                    find_ref(&game, c, Zone::Battlefield, EQUIPMENT),
                    find_ref(&game, A, Zone::Battlefield, MOUNTAIN)];
                assert!(objects.iter().all(|&object| game.trusted_state().object(object).unwrap().tapped));
                Some(objects)
            } else {
                None
            };
            let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            if loot {
                for replay in [&mut game, &mut restored] {
                    for _ in 0..3 {
                        let pilot = replay.decision_owner().unwrap();
                        let decision = replay.observe(Viewer::Seat(pilot)).unwrap().decision.unwrap();
                        if decision.offers.iter().any(|offer| offer.action == Action::Choose) { break; }
                        pass(replay);
                    }
                    assert_eq!(replay.decision_owner(), Some(attacking_seat));
                    assert!(replay.observe(Viewer::Seat(c)).unwrap().decision.is_none());
                    let discard = find_ref(replay, attacking_seat, Zone::Hand, MOUNTAIN);
                    let mut declined = Game::restore(catalog.clone(), replay.snapshot()).unwrap();
                    let library_count = declined.trusted_state().cards().filter(|card|
                        card.owner == attacking_seat && card.zone == Zone::Library).count();
                    submit_matching(&mut declined, |action| *action == Action::Choose, vec![
                        ChoiceInput { slot: "optional_payment".into(),
                            values: vec![ChoiceValue::Option { id: "decline".into() }] },
                    ]);
                    assert_eq!(find_ref(&declined, attacking_seat, Zone::Hand, MOUNTAIN), discard);
                    assert_eq!(declined.trusted_state().cards().filter(|card|
                        card.owner == attacking_seat && card.zone == Zone::Library).count(), library_count);
                    let decision = replay.observe(Viewer::Seat(attacking_seat)).unwrap().decision.unwrap();
                    let offer = decision.offers.iter().find(|offer| offer.action == Action::Choose).unwrap();
                    let input = |value| {
                        let slot = offer.choices.iter().find(|slot| slot.options.contains(&value)).unwrap();
                        ChoiceInput { slot: slot.id.clone(), values: vec![value] }
                    };
                    submit_matching(replay, |action| *action == Action::Choose, vec![
                        input(ChoiceValue::Option { id: "pay".into() }),
                        input(ChoiceValue::CostObject { object: discard }),
                    ]);
                    assert_eq!(find_ref(replay, attacking_seat, Zone::Graveyard, MOUNTAIN).id, discard.id);
                }
            } else {
                resolve_stack(&mut game);
                resolve_stack(&mut restored);
            }
            assert_eq!(game.snapshot(), restored.snapshot());
            let expected = if untap || loot { [0, 0, 0] } else { [1, if own_attack { 0 } else { 1 }, 0] };
            assert_eq!(hands(&restored), std::array::from_fn(|index| prior_hands[index] + expected[index]));
            for object in attackers {
                assert_eq!(restored.trusted_state().object(object).unwrap().tapped, !untap);
            }
            if let Some([controller_nonland, other_nonland, land]) = untap_cohorts {
                let state = restored.trusted_state();
                assert!(!state.object(controller_nonland).unwrap().tapped);
                assert!(state.object(other_nonland).unwrap().tapped);
                assert!(state.object(land).unwrap().tapped);
            }
        }
    }

    #[test]
    fn dynamic_bushido_resolves_against_current_combat_and_survives_restore() {
        use _np_rules_native::game::artifacts::object_predicate::CombatStateFilter;
        use _np_rules_native::game::artifacts::quantity::{AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction};
        use _np_rules_native::game::events::BlockSubject;
        let amount = AmountExpr::PublicQuery { quantity: QueryQuantity {
            domain: QueryDomain::Battlefield, reduction: QueryReduction::Count,
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                combat_state: Some(CombatStateFilter::Attacking), ..Default::default() },
        }, read: ObjectRead::Current };
        let defender = creature_def(BLOCKER, "Count bushido", &[], 2, 5, ManaColor::White, vec![],
            vec![triggered_ability(BLOCKER, "count-bushido", Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Block { subject: BlockSubject::SourceBlocksOrBecomesBlocked },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }, vec![Operation::ModifySourceDynamic { power: amount.clone(), toughness: amount, keywords: vec![] }])]);
        let attacker = creature_def(CREATURE_A, "Attacker", &[], 2, 5, ManaColor::Red,
            vec![Keyword::Haste], vec![]);
        let bystander = creature_def(CREATURE_B, "Bystander", &[], 1, 1, ManaColor::Green, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![defender, attacker, bystander,
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        let mut game = game_with(catalog.clone(), vec![fixture_card(BLOCKER, B, Zone::Battlefield),
            fixture_card(CREATURE_A, A, Zone::Battlefield), fixture_card(CREATURE_A, A, Zone::Battlefield),
            fixture_card(CREATURE_B, A, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Library)]);
        let blocker = find_ref(&game, B, Zone::Battlefield, BLOCKER);
        let attackers: Vec<_> = game.trusted_state().battlefield().filter(|object| object.definition == CREATURE_A)
            .map(|object| object.reference()).collect();
        for _ in 0..10 {
            if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break; }
            pass_round(&mut game, [A, B]);
        }
        submit_matching(&mut game, |action| *action == Action::DeclareAttackers, attackers.iter()
            .map(|attacker| ChoiceInput { slot: declaration_slot_id(*attacker), values: vec![
                ChoiceValue::Target { target: Target::Player { seat: B } }] }).collect());
        pass_round(&mut game, [A, B]);
        submit_matching(&mut game, |action| *action == Action::DeclareBlockers, vec![ChoiceInput {
            slot: declaration_slot_id(blocker), values: vec![ChoiceValue::Target {
                target: Target::Object { object: attackers[0] },
            }],
        }]);
        let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        resolve_stack(&mut game);
        let facts = _np_rules_native::game::layers::current_characteristics(game.trusted_state(), &catalog, blocker)
            .unwrap().unwrap();
        assert_eq!((facts.power, facts.toughness), (Some(4), Some(7)));
    }

    #[test]
    fn source_combat_return_goes_to_owner_only_if_the_same_attacker_survives() {
        use _np_rules_native::game::artifacts::{DamageDealtFilter, DamageSourceRelation};
        for (blocker_power, expected_zone) in [(1, Zone::Hand), (4, Zone::Graveyard)] {
            let mut attacker = creature_def(CREATURE_A, "Returning attacker", &[], 2, 3, ManaColor::Blue,
                vec![Keyword::Haste], vec![]);
            let mut triggered = spell_ability(CREATURE_A, vec![], vec![Operation::ReturnSourceToHand]);
            triggered.id = format!("{CREATURE_A}:combat-return");
            triggered.kind = AbilityKind::Triggered { event: TriggerEvent::DamageDealtFiltered {
                filter: DamageDealtFilter { source_relation: DamageSourceRelation::Source, combat_only: Some(true),
                    ..DamageDealtFilter::default() }, batch: true, limit: None, intervening: None,
            }};
            attacker.abilities.push(triggered);
            let blocker = creature_def(BLOCKER, "Blocker", &[], blocker_power, 8, ManaColor::White, vec![], vec![]);
            let catalog = fixture_catalog_v6(vec![attacker, blocker, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
            let mut borrowed = fixture_card(CREATURE_A, B, Zone::Battlefield);
            borrowed.controller = A;
            let mut game = game_with(catalog.clone(), vec![borrowed, fixture_card(BLOCKER, B, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Library)]);
            let attacker = find_ref(&game, B, Zone::Battlefield, CREATURE_A);
            let blocker = find_ref(&game, B, Zone::Battlefield, BLOCKER);
            for _ in 0..10 {
                if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break; }
                pass_round(&mut game, [A, B]);
            }
            submit_matching(&mut game, |action| *action == Action::DeclareAttackers, vec![ChoiceInput {
                slot: declaration_slot_id(attacker), values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }],
            }]);
            pass_round(&mut game, [A, B]);
            submit_matching(&mut game, |action| *action == Action::DeclareBlockers, vec![ChoiceInput {
                slot: declaration_slot_id(blocker), values: vec![ChoiceValue::Target { target: Target::Object { object: attacker } }],
            }]);
            for _ in 0..8 {
                if !scheduler::stack(game.trusted_state()).is_empty() { break; }
                pass(&mut game);
            }
            assert_eq!(scheduler::stack(game.trusted_state()).len(), 1);
            let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            resolve_stack(&mut restored);
            let returned = restored.trusted_state().cards().find(|object| object.definition == CREATURE_A).unwrap();
            assert_eq!((returned.owner, returned.zone), (B, expected_zone));
        }
    }

    #[test]
    fn source_attack_offers_private_free_instant_and_decline_after_restore() {
        use _np_rules_native::game::artifacts::instruction::{BoundedHandCastLimit, BoundedHandCastOrigin};
        use _np_rules_native::game::events::AttackSubject;
        let trigger = triggered_ability(WATCHER, "source-attack-cast", Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack { subject: AttackSubject::Source },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }, vec![Operation::BoundedHandCast {
            origin: BoundedHandCastOrigin::ControllerHand,
            limit: BoundedHandCastLimit::None,
            types_any: vec![CardType::Instant, CardType::Sorcery],
            exclude_land: true, or_put_land_onto_battlefield: false,
        }]);
        let watcher = creature_def(WATCHER, "Attacking caster", &[], 3, 3, ManaColor::Blue, vec![], vec![trigger]);
        let mut spell = red_untargeted_instant(6);
        spell.abilities[0].instructions = vec![Operation::Draw { amount: 1 }];
        let catalog = fixture_catalog_v6(vec![
            watcher, spell, creature_def(CREATURE_A, "Scout", &[], 2, 2, ManaColor::Green, vec![], vec![]),
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ]);
        for decline in [false, true] {
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(WATCHER, A, Zone::Battlefield),
                fixture_card(INSTANT_SPELL, A, Zone::Hand), fixture_card(CREATURE_A, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Library), fixture_card(MOUNTAIN, A, Zone::Library),
            ]);
            let actor = find_ref(&game, A, Zone::Battlefield, WATCHER);
            let spell = find_ref(&game, A, Zone::Hand, INSTANT_SPELL);
            let denied = find_ref(&game, A, Zone::Hand, CREATURE_A);
            for _ in 0..12 {
                if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break; }
                pass_round(&mut game, [A, B]);
            }
            submit_matching(&mut game, |action| *action == Action::DeclareAttackers,
                vec![ChoiceInput { slot: declaration_slot_id(actor),
                    values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }],
                }]);
            pass_round(&mut game, [A, B]);
            assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
            let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            for game in [&mut game, &mut restored] {
                let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
                assert!(decision.offers.iter().any(|offer| matches!(offer.action, Action::Cast { source, .. } if source == spell)));
                assert!(!decision.offers.iter().any(|offer| matches!(offer.action, Action::Cast { source, .. } if source == denied)));
                if decline {
                    submit_matching(game, |action| *action == Action::Choose, vec![ChoiceInput {
                        slot: "bounded_hand_cast".into(), values: vec![ChoiceValue::Option { id: "decline".into() }],
                    }]);
                } else {
                    submit_matching(game, |action| matches!(action, Action::Cast { source, .. } if *source == spell), vec![]);
                    resolve_stack(game);
                }
                assert!(game.trusted_state().cards().any(|card| card.definition == INSTANT_SPELL
                    && card.zone == if decline { Zone::Hand } else { Zone::Graveyard }));
            }
            assert_eq!(game.snapshot(), restored.snapshot());
        }
    }

    #[test]
    fn enchanted_attack_modifies_other_creatures_attacking_opponents_after_restore() {
        use _np_rules_native::game::artifacts::attachment::AuraEnchant;
        use _np_rules_native::game::events::AttackSubject;
        use _np_rules_native::game::layers::{Modifier, current_characteristics};
        let c = SeatId(2);
        let enchant = AuraEnchant {
            ability: format!("{PLAYER_AURA}:static:front:n1"),
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                exclude_source: true, ..Default::default()
            }),
            player: None,
        };
        let mut aura = creature_def(PLAYER_AURA, "Attack Aura", &["aura"], 1, 1,
            ManaColor::White, vec![], vec![]);
        aura.card_types = vec![CardType::Enchantment];
        aura.power = None;
        aura.toughness = None;
        aura.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        aura.abilities = vec![
            spell_ability(PLAYER_AURA, vec![enchant.target_requirement()], vec![]),
            triggered_ability(PLAYER_AURA, "enchanted-attacker", Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack { subject: AttackSubject::SealedAttachedCreature },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }, vec![Operation::ModifyOtherCreaturesAttackingOpponents {
                modifier: Modifier { power: 1, toughness: 1, ..Default::default() },
            }]),
        ];
        aura.aura_enchant = Some(enchant);
        let catalog = fixture_catalog_v6(vec![
            aura, creature_def(CREATURE_A, "Scout", &[], 2, 2, ManaColor::Green, vec![], vec![]),
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ]);
        let mut cards = vec![fixture_card(PLAYER_AURA, A, Zone::Hand)];
        cards.extend((0..3).map(|_| fixture_card(CREATURE_A, B, Zone::Battlefield)));
        cards.extend([A, B, c].into_iter().map(|seat| fixture_card(MOUNTAIN, seat, Zone::Library)));
        let mut game = Game::from_checked_fixture(catalog.clone(), Fixture {
            game_id: "enchanted-attack-modifier".into(), seed: 105, first_player: A, config: GameConfig::default(),
            players: ["A","B","C"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards,
        }).unwrap();
        for _ in 0..20 {
            if scheduler::turn(game.trusted_state()).step == Step::PrecombatMain { break; }
            pass(&mut game);
        }
        let mut attackers = game.trusted_state().battlefield().filter(|card| card.controller == B)
            .map(|card| card.reference()).collect::<Vec<_>>();
        attackers.sort_unstable();
        let [enchanted, other, attacking_aura_controller] = attackers.as_slice() else { unreachable!() };
        let source = find_ref(&game, A, Zone::Hand, PLAYER_AURA);
        submit_matching(&mut game, |action| matches!(action, Action::Cast { source: announced, .. } if *announced == source),
            vec![ChoiceInput { slot: "target_0".into(),
                values: vec![ChoiceValue::Target { target: Target::Object { object: *enchanted } }],
            }]);
        resolve_stack(&mut game);
        for _ in 0..75 {
            if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers
                && game.trusted_state().active_player() == B
            {
                break;
            }
            submit_matching(&mut game,
                |action| matches!(action, Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers), vec![]);
        }
        assert_eq!(game.trusted_state().active_player(), B);
        let declared = submit_matching(&mut game, |action| *action == Action::DeclareAttackers,
            attackers.iter().zip([c,c,A]).map(|(&object, seat)| ChoiceInput {
                slot: declaration_slot_id(object),
                values: vec![ChoiceValue::Target { target: Target::Player { seat } }],
            }).collect());
        let receipt = declared.events.iter().find_map(|row| match &row.kind {
            EventKind::TriggerDiscovered { occurrence } => Some(occurrence), _ => None,
        }).unwrap();
        events::validate_trigger_receipt(game.trusted_state(), &catalog, receipt).unwrap();
        let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        resolve_stack(&mut game);
        resolve_stack(&mut restored);
        assert_eq!(game.snapshot(), restored.snapshot());
        for (creature, expected) in [(enchanted, 2), (other, 3), (attacking_aura_controller, 2)] {
            let facts = current_characteristics(restored.trusted_state(), &catalog, *creature).unwrap().unwrap();
            assert_eq!((facts.power, facts.toughness), (Some(expected), Some(expected)));
        }
    }

    #[test]
    fn modified_attack_untaps_only_modified_creatures_and_schedules_once_after_restore() {
        use _np_rules_native::game::artifacts::instruction::{
            CounterKind, ExtraCombatPhaseMode, ExtraCombatPlan, ExtraCombatRider, ExtraCombatUntapScope,
        };
        use _np_rules_native::game::events::{AttackSubject, UsageLimit};

        let trigger = triggered_ability(WATCHER, "modified-attack-combat", Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack { subject: AttackSubject::QualifiedBatch {
                predicate: ExtraCombatPlan::modified_attack_predicate(), controller_only: true,
            }},
            cardinality: Cardinality::OneOrMore,
            limit: Some(UsageLimit::OncePerTurnLiveIncarnation), intervening: None,
        }, vec![Operation::ScheduleExtraCombat { plan: ExtraCombatPlan {
            untap: ExtraCombatUntapScope::ControlledModifiedCreatures,
            phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent, rider: ExtraCombatRider::None,
        }}]);
        let watcher = creature_def(WATCHER, "Combat watcher", &[], 2, 2, ManaColor::Red, vec![], vec![trigger]);
        let mut counter_spell = red_untargeted_instant(0);
        counter_spell.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        counter_spell.abilities = vec![spell_ability(INSTANT_SPELL, vec![TargetRequirement::Creature],
            vec![Operation::AddCounters { target: 0, kind: CounterKind::PlusOnePlusOne, count: 1 }])];
        let catalog = fixture_catalog_v6(vec![
            watcher, creature_def(CREATURE_A, "Scout", &[], 2, 2, ManaColor::Green, vec![], vec![]),
            counter_spell, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(WATCHER, A, Zone::Battlefield), fixture_card(CREATURE_A, A, Zone::Battlefield),
            fixture_card(INSTANT_SPELL, A, Zone::Hand), fixture_card(MOUNTAIN, A, Zone::Library),
        ]);
        let modified = find_ref(&game, A, Zone::Battlefield, WATCHER);
        let unmodified = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
        let spell = find_ref(&game, A, Zone::Hand, INSTANT_SPELL);
        let target_input = ChoiceInput { slot: "target_0".into(),
            values: vec![ChoiceValue::Target { target: Target::Object { object: modified } }],
        };
        submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == spell),
            vec![target_input]);
        resolve_stack(&mut game);
        for _ in 0..12 {
            if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break; }
            pass_round(&mut game, [A, B]);
        }
        let defend = |object| ChoiceInput { slot: declaration_slot_id(object),
            values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }],
        };
        let declared = submit_matching(&mut game, |action| *action == Action::DeclareAttackers,
            vec![defend(modified), defend(unmodified)]);
        assert_eq!(declared.events.iter().filter(|row| matches!(row.kind, EventKind::TriggerDiscovered { .. })).count(), 1);
        let mut restored = Game::restore(catalog, game.snapshot()).unwrap();
        resolve_stack(&mut game);
        resolve_stack(&mut restored);
        assert_eq!(game.snapshot(), restored.snapshot());
        assert!(!restored.trusted_state().object(modified).unwrap().tapped);
        assert!(restored.trusted_state().object(unmodified).unwrap().tapped);

        let turn = scheduler::turn(restored.trusted_state()).number;
        for _ in 0..24 {
            let actor = restored.decision_owner().unwrap();
            let decision = restored.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
            if decision.offers.iter().any(|offer| offer.action == Action::DeclareAttackers) {
                break;
            }
            submit_matching(&mut restored,
                |action| matches!(action, Action::Pass | Action::DeclareBlockers), vec![]);
        }
        assert_eq!(scheduler::turn(restored.trusted_state()).step, Step::DeclareAttackers);
        assert_eq!(scheduler::turn(restored.trusted_state()).number, turn);
        let next = submit_matching(&mut restored, |action| *action == Action::DeclareAttackers,
            vec![defend(modified)]);
        assert!(!next.events.iter().any(|row| matches!(row.kind, EventKind::TriggerDiscovered { .. })));
        assert!(restored.trusted_state().object(modified).unwrap().tapped);
    }

    #[test]
    fn attack_block_and_spell_target_deal_source_power_after_restore() {
        assert_attack_or_spell_target_receipts(true);
    }

    fn assert_attack_or_spell_target_receipts(power_damage: bool) {
        use _np_rules_native::game::artifacts::quantity::{AmountExpr, EffectiveStat, ObjectRead};
        use _np_rules_native::game::artifacts::recipient::{DamageBatch, RecipientRef};
        use _np_rules_native::game::events::{AttackSubject, BecameTargetSubject, BlockSubject, StackKindFilter};

        let subscription = |timing| Subscription {
            source: SourceRoster::Battlefield, timing, cardinality: Cardinality::EachMember,
            limit: None, intervening: None,
        };
        let attack = subscription(Timing::Attack { subject: AttackSubject::Source });
        let targeted = subscription(Timing::BecameTarget {
            subject: BecameTargetSubject::Source, stack_controller: PlayerRelation::Any,
            stack_kinds: vec![StackKindFilter::Spell, StackKindFilter::SpellCopy],
            first_time_each_turn: false,
        });
        let effect = if power_damage {
            Operation::DamageBatch { batch: DamageBatch {
                amount: AmountExpr::SourceStat { characteristic: EffectiveStat::Power, read: ObjectRead::CurrentOrDeparture },
                recipients: vec![RecipientRef::Opponents],
            }}
        } else {
            Operation::Draw { amount: 1 }
        };
        let mut trigger = triggered_ability(WATCHER, "attack_or_spell_target", attack.clone(), vec![effect]);
        let mut subscriptions = vec![attack];
        if power_damage {
            subscriptions.push(subscription(Timing::Block { subject: BlockSubject::Source }));
        }
        subscriptions.push(targeted);
        trigger.kind = AbilityKind::Triggered {
            event: TriggerEvent::Subscriptions(subscriptions),
        };
        let watcher = creature_def(WATCHER, "Attack or Target Observer", &[], 3, 4,
            ManaColor::Red, vec![Keyword::Haste], vec![trigger]);
        let mut instant = creature_def(INSTANT_SPELL, "Target Spell", &[], 1, 1,
            ManaColor::Red, Vec::new(), Vec::new());
        instant.card_types = vec![CardType::Instant];
        instant.power = None;
        instant.toughness = None;
        instant.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        instant.abilities = vec![spell_ability(INSTANT_SPELL, vec![TargetRequirement::AnyTarget],
            vec![Operation::Damage { target: 0, amount: 1 }])];
        let catalog = fixture_catalog_v6(vec![
            watcher, instant, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            creature_def(CREATURE_A, "Scout", &[], 2, 2, ManaColor::Green, vec![], vec![]),
        ]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(WATCHER, A, Zone::Battlefield),
            fixture_card(INSTANT_SPELL, A, Zone::Hand), fixture_card(INSTANT_SPELL, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Library), fixture_card(MOUNTAIN, A, Zone::Library),
        ]);
        let watcher = find_ref(&game, A, Zone::Battlefield, WATCHER);
        for _ in 0..10 {
            if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break }
            pass_round(&mut game, [A, B]);
        }
        let attack = submit_matching(&mut game, |action| *action == Action::DeclareAttackers, vec![ChoiceInput {
            slot: declaration_slot_id(watcher),
            values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }],
        }]);
        let attack_receipt = attack.events.iter().find_map(|row| match &row.kind {
            EventKind::TriggerDiscovered { occurrence } => Some(occurrence), _ => None,
        }).unwrap();
        assert!(matches!(attack_receipt.context, TriggerContext::Attack { .. }));
        events::validate_trigger_receipt(game.trusted_state(), &catalog, attack_receipt).unwrap();
        let instant = find_ref(&game, A, Zone::Hand, INSTANT_SPELL);
        let cast = submit_matching(&mut game,
            |action| matches!(action, Action::Cast { source, .. } if *source == instant),
            vec![ChoiceInput { slot: "target_0".into(),
                values: vec![ChoiceValue::Target { target: Target::Object { object: watcher } }] }]);
        let target_receipt = cast.events.iter().find_map(|row| match &row.kind {
            EventKind::TriggerDiscovered { occurrence } => Some(occurrence), _ => None,
        }).unwrap();
        assert_eq!(target_receipt.source, Some(watcher));
        assert_ne!(target_receipt.cause, attack_receipt.cause);
        events::validate_trigger_receipt(game.trusted_state(), &catalog, target_receipt).unwrap();
        let mut substituted = target_receipt.clone();
        substituted.cause = attack_receipt.cause;
        assert!(events::validate_trigger_receipt(game.trusted_state(), &catalog, &substituted).is_err());
        let before = game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand_count;
        let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        resolve_stack(&mut game);
        if power_damage {
            assert_eq!(game.trusted_state().player(B).unwrap().life, 34);
        } else {
            assert_eq!(game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand_count, before + 2);
        }

        let instant = find_ref(&game, A, Zone::Hand, INSTANT_SPELL);
        let other_target = submit_matching(&mut game,
            |action| matches!(action, Action::Cast { source, .. } if *source == instant),
            vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }],
            }]);
        assert!(other_target.events.iter().all(|row| !matches!(&row.kind,
            EventKind::TriggerDiscovered { occurrence } if occurrence.source == Some(watcher))));

        if power_damage {
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(CREATURE_A, A, Zone::Battlefield),
                fixture_card(WATCHER, B, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Library),
            ]);
            let attacker = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
            let blocker = find_ref(&game, B, Zone::Battlefield, WATCHER);
            for _ in 0..12 {
                if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break; }
                pass_round(&mut game, [A, B]);
            }
            submit_matching(&mut game, |action| *action == Action::DeclareAttackers, vec![ChoiceInput {
                slot: declaration_slot_id(attacker),
                values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }],
            }]);
            pass_round(&mut game, [A, B]);
            let blocked = submit_matching(&mut game, |action| *action == Action::DeclareBlockers, vec![ChoiceInput {
                slot: declaration_slot_id(blocker),
                values: vec![ChoiceValue::Target { target: Target::Object { object: attacker } }],
            }]);
            let receipt = blocked.events.iter().find_map(|row| match &row.kind {
                EventKind::TriggerDiscovered { occurrence } => Some(occurrence), _ => None,
            }).unwrap();
            assert!(matches!(receipt.context, TriggerContext::BlockPair { .. }));
            events::validate_trigger_receipt(game.trusted_state(), &catalog, receipt).unwrap();
            let mut restored = Game::restore(catalog, game.snapshot()).unwrap();
            resolve_stack(&mut game);
            resolve_stack(&mut restored);
            assert_eq!(game.snapshot(), restored.snapshot());
            assert_eq!(restored.trusted_state().player(A).unwrap().life, 37);
        }
    }

    #[test]
    fn energy_reflexive_counters_and_subtype_choose_attacker_after_restore() {
        use _np_rules_native::game::artifacts::instruction::{CounterKind, CounterKeyword, OptionalPaymentCost};
        use _np_rules_native::game::artifacts::{CombatStateFilter, RecipientRef};
        use _np_rules_native::game::events::AttackSubject;
        use _np_rules_native::game::state::PlayerCounterName;
        let trigger = triggered_ability(WATCHER, "energy-attack-subtype", Subscription {
            source: SourceRoster::Battlefield, timing: Timing::Attack { subject: AttackSubject::Controlled },
            cardinality: Cardinality::OneOrMore, limit: None, intervening: None,
        }, vec![Operation::OfferOptionalPayment {
            payer: RecipientRef::Controller, cost: OptionalPaymentCost::PayEnergy { amount: 3 }, mandatory: false,
            then_body: vec![Operation::ReflexiveTrigger {
                controller: RecipientRef::Controller, target_schema_present: true,
                targets: vec![TargetRequirement::Object { predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
                    combat_state: Some(CombatStateFilter::Attacking), ..Default::default()
                }}], target_groups: vec![], paid_x_binding: false, mechanic_ids: vec![],
                body: vec![Operation::AddCountersAndCreatureSubtype { target:0, subtype:"angel".into(),
                    placements: [(CounterKind::PlusOnePlusOne,2),(CounterKind::Keyword(CounterKeyword::Flying),1)],
                }],
            }], else_body: vec![],
        }]);
        let mut producer = red_untargeted_instant(0);
        producer.mana_cost = Some(ManaCost { generic:0, colored:[0;6] });
        producer.abilities[0].instructions = vec![Operation::PlacePlayerCounters {
            recipient: RecipientRef::Controller, counter: PlayerCounterName::energy(), amount: 3,
        }];
        let catalog = fixture_catalog_v6(vec![producer,
            creature_def(WATCHER, "Energy watcher", &[], 1, 2, ManaColor::White, vec![], vec![trigger]),
            creature_def(CREATURE_A, "Scout", &["scout"], 2, 2, ManaColor::Green, vec![], vec![]),
        ]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(WATCHER, A, Zone::Battlefield), fixture_card(CREATURE_A, A, Zone::Battlefield),
            fixture_card(INSTANT_SPELL, A, Zone::Hand),
        ]);
        let source = find_ref(&game, A, Zone::Hand, INSTANT_SPELL);
        let attacker = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
        let idle = find_ref(&game, A, Zone::Battlefield, WATCHER);
        submit_matching(&mut game, |action| matches!(action, Action::Cast { source: actual, .. } if *actual == source), vec![]);
        resolve_stack(&mut game);
        for _ in 0..10 {
            if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break }
            pass_round(&mut game, [A,B]);
        }
        submit_matching(&mut game, |action| *action == Action::DeclareAttackers,
            vec![ChoiceInput { slot: declaration_slot_id(attacker), values: vec![
                ChoiceValue::Target { target: Target::Player { seat: B } },
            ] }]);
        pass_round(&mut game, [A,B]);
        let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        for branch in [&mut game, &mut restored] {
            submit_matching(branch, |action| *action == Action::Choose, vec![ChoiceInput {
                slot:"optional_payment".into(), values:vec![ChoiceValue::Option { id:"pay".into() }],
            }]);
            let decision = branch.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            let slot = decision.offers.iter().find(|offer| matches!(offer.action, Action::ChooseTriggerTargets { .. }))
                .and_then(|offer| offer.choices.iter().find(|slot| slot.id == "target_0")).unwrap();
            let target = |object| ChoiceValue::Target { target: Target::Object { object } };
            assert!(!slot.options.contains(&target(idle)));
            submit_matching(branch, |action| matches!(action, Action::ChooseTriggerTargets { .. }),
                vec![ChoiceInput { slot:"target_0".into(),values:vec![target(attacker)] }]);
            resolve_stack(branch);
        }
        assert_eq!(game.snapshot(), restored.snapshot());
        let state = restored.trusted_state();
        assert_eq!(state.player_energy(A).unwrap(), 0);
        assert_eq!(state.counter_count(attacker, "+1/+1").unwrap(), 2);
        let facts = _np_rules_native::game::layers::current_characteristics(state, &catalog, attacker).unwrap().unwrap();
        assert!(facts.has_keyword(Keyword::Flying));
        assert_eq!(facts.subtypes, ["scout", "angel"]);
    }

    #[test]
    fn equipped_attacker_deals_its_power_after_restore() {
        use _np_rules_native::game::events::AttackSubject;
        let mut equipment = equipment_def(EQUIPMENT, "Attack damage Equipment");
        equipment.abilities.push(triggered_ability(EQUIPMENT, "attached-attack-damage", Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack { subject: AttackSubject::SealedAttachedCreature },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }, vec![Operation::EquippedAttackerDealsPowerToAttackedPlayerOrPlaneswalker]));
        let catalog = fixture_catalog_v6(vec![
            equipment, creature_def(CREATURE_A, "Bearer", &[], 4, 4, ManaColor::Green, vec![], vec![]),
            creature_def(CREATURE_B, "Unattached", &[], 7, 7, ManaColor::Green, vec![], vec![]),
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(EQUIPMENT, A, Zone::Battlefield), fixture_card(CREATURE_A, A, Zone::Battlefield),
            fixture_card(CREATURE_B, A, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Battlefield),
        ]);
        let equipment = find_ref(&game, A, Zone::Battlefield, EQUIPMENT);
        let bearer = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
        let unattached = find_ref(&game, A, Zone::Battlefield, CREATURE_B);
        fund_red_casts(&mut game, 1);
        submit_matching(&mut game, |action| matches!(action, Action::Activate { source, .. } if *source == equipment),
            vec![ChoiceInput { slot: "target_0".into(), values: vec![
                ChoiceValue::Target { target: Target::Object { object: bearer } },
            ] }]);
        resolve_stack(&mut game);
        for _ in 0..10 {
            if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break }
            pass_round(&mut game, [A,B]);
        }
        let declared = submit_matching(&mut game, |action| *action == Action::DeclareAttackers,
            [bearer, unattached].into_iter().map(|object| ChoiceInput { slot: declaration_slot_id(object),
                values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }] }).collect());
        assert_eq!(declared.events.iter().filter(|row| matches!(row.kind, EventKind::TriggerDiscovered { .. })).count(), 1);
        let mut restored = Game::restore(catalog, game.snapshot()).unwrap();
        resolve_stack(&mut game);
        resolve_stack(&mut restored);
        assert_eq!(game.snapshot(), restored.snapshot());
        assert_eq!(restored.trusted_state().player(B).unwrap().life, 36);
    }

    #[test]
    fn first_attack_at_tied_most_life_rechecks_before_scheduling_combat() {
        use _np_rules_native::game::artifacts::instruction::{ExtraCombatPhaseMode, ExtraCombatPlan, ExtraCombatRider, ExtraCombatUntapScope};
        use _np_rules_native::game::events::AttackSubject;
        let attacker = creature_def(WATCHER, "First attack observer", &[], 3, 3, ManaColor::Red, vec![],
            vec![triggered_ability(WATCHER, "first-highest-life-attack", Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack { subject: AttackSubject::SourceFirstAttackAtMostLife },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }, vec![Operation::ScheduleExtraCombat { plan: ExtraCombatPlan {
                untap: ExtraCombatUntapScope::AttackingCreaturesAfterFirstMostLifeAttack,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent, rider: ExtraCombatRider::None,
            }}])]);
        let mut gain = red_untargeted_instant(0);
        gain.mana_cost = Some(ManaCost { generic:0, colored:[0;6] });
        gain.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
        let catalog = fixture_catalog_v6(vec![attacker, gain, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        for changed in [false, true] {
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(WATCHER, A, Zone::Battlefield), fixture_card(INSTANT_SPELL, A, Zone::Hand),
            ]);
            let attacker = find_ref(&game, A, Zone::Battlefield, WATCHER);
            let spell = find_ref(&game, A, Zone::Hand, INSTANT_SPELL);
            for _ in 0..10 {
                if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break }
                pass_round(&mut game, [A,B]);
            }
            submit_matching(&mut game, |action| *action == Action::DeclareAttackers,
                vec![ChoiceInput { slot: declaration_slot_id(attacker), values: vec![
                    ChoiceValue::Target { target: Target::Player { seat: B } },
                ] }]);
            if changed {
                submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == spell), vec![]);
                pass_round(&mut game, [A,B]);
                assert_eq!(game.trusted_state().player(A).unwrap().life, 41);
            }
            let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            resolve_stack(&mut game);
            resolve_stack(&mut restored);
            assert_eq!(game.snapshot(), restored.snapshot());
            assert_eq!(restored.trusted_state().object(attacker).unwrap().tapped, changed);
            assert_eq!(events::journal(restored.trusted_state()).iter().filter(|row|
                matches!(row.kind, EventKind::Scheduler(scheduler::SchedulerEvent::ExtraCombatScheduled { .. }))).count(),
                if changed { 0 } else { 1 });
        }
    }

    #[test]
    fn food_entry_upgrades_same_attacker_cohort_after_restore() {
        use _np_rules_native::game::events::AttackSubject;
        use _np_rules_native::game::layers::{Modifier, current_characteristics};
        let mut watcher = creature_def(WATCHER, "Attack cohort observer", &[], 2, 2, ManaColor::Red, vec![],
            vec![triggered_ability(WATCHER, "food-attack-cohort", Subscription {
                source: SourceRoster::Battlefield, timing: Timing::Attack { subject: AttackSubject::Source },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }, vec![Operation::ModifyAttackersWithArtifactEntryBonus { subtype: "food".into(),
                base: Modifier { power:1,toughness:1,..Default::default() },
                bonus: Modifier { power:2,toughness:2,..Default::default() },
            }])]);
        watcher.abilities[1].kind = AbilityKind::Triggered { event: TriggerEvent::SelfAttacked };
        let mut food = equipment_def(EQUIPMENT, "Food permanent");
        food.subtypes = vec!["food".into()];
        food.abilities.truncate(1);
        food.mana_cost = Some(ManaCost { generic:0,colored:[0;6] });
        let catalog = fixture_catalog_v6(vec![
            watcher, food, creature_def(CREATURE_A, "Scout", &[], 2, 2, ManaColor::Green, vec![], vec![]),
        ]);
        for entered in [false, true] {
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(WATCHER, A, Zone::Battlefield), fixture_card(CREATURE_A, A, Zone::Battlefield),
                fixture_card(EQUIPMENT, A, if entered { Zone::Hand } else { Zone::Battlefield }),
            ]);
            if entered {
                let source = find_ref(&game, A, Zone::Hand, EQUIPMENT);
                submit_matching(&mut game, |action| matches!(action, Action::Cast { source: actual, .. } if *actual == source), vec![]);
                resolve_stack(&mut game);
            }
            let attacker = find_ref(&game, A, Zone::Battlefield, WATCHER);
            let idle = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
            for _ in 0..10 {
                if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break }
                pass_round(&mut game, [A,B]);
            }
            submit_matching(&mut game, |action| *action == Action::DeclareAttackers,
                vec![ChoiceInput { slot: declaration_slot_id(attacker), values: vec![
                    ChoiceValue::Target { target: Target::Player { seat: B } },
                ] }]);
            let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            resolve_stack(&mut game);
            resolve_stack(&mut restored);
            assert_eq!(game.snapshot(), restored.snapshot());
            let state = restored.trusted_state();
            assert_eq!(state.object(attacker).unwrap().tapped, !entered);
            assert_eq!(current_characteristics(state, &catalog, attacker).unwrap().unwrap().power,
                Some(if entered { 5 } else { 3 }));
            assert_eq!(current_characteristics(state, &catalog, idle).unwrap().unwrap().power, Some(2));
        }
    }
