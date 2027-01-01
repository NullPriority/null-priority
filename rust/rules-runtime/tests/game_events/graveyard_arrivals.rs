    #[test]
    fn graveyard_copy_modes_use_the_actual_exile_arrivals_after_restore() {
        use _np_rules_native::game::artifacts::cost::CostSpec;
        use _np_rules_native::game::artifacts::instruction::GraveyardExileCopies;
        use _np_rules_native::game::layers::current_characteristics;

        for (copies, size, subtype) in [
            (GraveyardExileCopies::OneZombie, 4, "zombie"),
            (GraveyardExileCopies::OptionalDemon, 5, "demon"),
            (GraveyardExileCopies::AnnouncedZombies, 4, "zombie"),
        ] {
            let mut source = creature_def(WATCHER, "Public exile copy", &[], 2, 3,
                ManaColor::Red, vec![], vec![]);
            let mut body = spell_ability(WATCHER, vec![], vec![Operation::ExileGraveyardGroupForCopies { copies }]);
            body.target_groups = vec![copies.target_group()];
            match copies {
                GraveyardExileCopies::OneZombie => {
                    body.id = format!("{WATCHER}:activate:front:n1");
                    body.kind = equipment_def(EQUIPMENT, "Activation template").abilities.pop().unwrap().kind;
                    let AbilityKind::Activated { activation } = &mut body.kind else {
                        unreachable!("fixture activation template");
                    };
                    activation.timing = ActivationTiming::Priority;
                    activation.cost.mana.generic = 0;
                    activation.cost.mana.colored[ManaColor::Red.index()] = 1;
                    source.abilities.push(body);
                }
                GraveyardExileCopies::OptionalDemon => {
                    body.id = format!("{WATCHER}:trigger:front:n1");
                    body.kind = AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Step {
                            step: Step::BeginningCombat,
                            player: StepPlayer::Controller(PlayerRelation::Controller),
                            only_first_postcombat_main: false,
                        },
                        cardinality: Cardinality::EachMember,
                        limit: None, intervening: None,
                    }) };
                    source.abilities.push(body);
                }
                GraveyardExileCopies::AnnouncedZombies => {
                    source.card_types = vec![CardType::Sorcery];
                    source.power = None;
                    source.toughness = None;
                    body.costs = Some(CostSpec { x_units: 2, ..Default::default() });
                    source.abilities = vec![body];
                }
            }
            let catalog = fixture_catalog_v6(vec![
                source,
                creature_def(CREATURE_A, "Elf witness", &["elf"], 2, 3, ManaColor::Green,
                    vec![Keyword::Trample], vec![]),
                creature_def(CREATURE_B, "Scout witness", &["scout"], 1, 1, ManaColor::Red,
                    vec![], vec![]),
                basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            ]);
            let is_spell = copies == GraveyardExileCopies::AnnouncedZombies;
            let source_zone = if is_spell { Zone::Hand } else { Zone::Battlefield };
            let second_owner = if is_spell { A } else { B };
            let mut cards = vec![
                fixture_card(WATCHER, A, source_zone),
                fixture_card(CREATURE_A, A, Zone::Graveyard),
                fixture_card(CREATURE_B, second_owner, Zone::Graveyard),
                fixture_card(MOUNTAIN, A, Zone::Graveyard),
                fixture_card(MOUNTAIN, A, Zone::Library),
            ];
            cards.extend((0..if is_spell { 5 } else { 1 })
                .map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
            let mut game = game_with(catalog.clone(), cards);
            let source = find_ref(&game, A, source_zone, WATCHER);
            let elf = find_ref(&game, A, Zone::Graveyard, CREATURE_A);
            let scout = find_ref(&game, second_owner, Zone::Graveyard, CREATURE_B);
            let noncreature = find_ref(&game, A, Zone::Graveyard, MOUNTAIN);
            if copies == GraveyardExileCopies::OptionalDemon {
                for _ in 0..12 {
                    if scheduler::turn(game.trusted_state()).step == Step::BeginningCombat { break }
                    pass_round(&mut game, [A, B]);
                }
            } else {
                fund_red_casts(&mut game, if is_spell { 5 } else { 1 });
            }
            let pick = |action: &Action| match action {
                Action::Cast { source: actual, .. } => is_spell && *actual == source,
                Action::Activate { source: actual, .. } =>
                    copies == GraveyardExileCopies::OneZombie && *actual == source,
                Action::ChooseTriggerTargets { .. } => copies == GraveyardExileCopies::OptionalDemon,
                _ => false,
            };
            let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            let offer = decision.offers.iter().find(|offer| pick(&offer.action)).unwrap();
            let choices = |first| {
                let mut choices = Vec::new();
                let mut targets = vec![ChoiceValue::Target { target: Target::Object { object: first } }];
                if is_spell {
                    choices.push(ChoiceInput { slot: "x".into(), values: vec![ChoiceValue::Number { value: 2 }] });
                    targets.push(ChoiceValue::Target { target: Target::Object { object: scout } });
                }
                choices.push(ChoiceInput { slot: "target_group_0".into(), values: targets });
                choices
            };
            let before = game.snapshot();
            let forged = Command { pilot: A, expected_revision: decision.revision,
                decision_id: decision.id, offer_id: offer.id,
                selection: Selection { choices: choices(noncreature) } };
            assert!(game.submit(&forged).is_err());
            assert_eq!(game.snapshot(), before);
            submit_matching(&mut game, pick, choices(elf));
            let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            resolve_stack(&mut game);
            resolve_stack(&mut restored);
            assert_eq!(game.snapshot(), restored.snapshot());
            let state = game.trusted_state();
            let expected = if is_spell { 2 } else { 1 };
            let tokens = state.battlefield().filter(|card| card.kind.is_token()).collect::<Vec<_>>();
            assert_eq!(tokens.len(), expected);
            for token in tokens {
                let facts = current_characteristics(state, &catalog, token.reference()).unwrap().unwrap();
                assert_eq!((facts.power, facts.toughness), (Some(size), Some(size)));
                assert_eq!(facts.subtypes, [subtype]);
                assert_eq!(facts.colors, [ManaColor::Black]);
                if token.definition == CREATURE_A {
                    assert!(facts.keywords.contains(&Keyword::Trample));
                }
            }
            find_ref(&game, A, Zone::Exile, CREATURE_A);
            if is_spell {
                find_ref(&game, A, Zone::Exile, CREATURE_B);
            } else {
                assert_eq!(state.object(scout).unwrap().zone, Zone::Graveyard);
            }
        }
    }

    #[test]
    fn optional_graveyard_exile_applies_only_the_committed_creature_or_noncreature_result() {
        use _np_rules_native::game::artifacts::instruction::GraveyardExileLife;
        use _np_rules_native::game::artifacts::recipient::{OptionalControlled, RecipientRef};
        use _np_rules_native::game::events::AttackSubject;
        use _np_rules_native::game::layers::current_characteristics;

        let requirement = TargetRequirement::AnyGraveyard {
            predicate: ObjectPredicate { zones: vec![Zone::Graveyard], ..Default::default() },
            maximum_mana_value: None,
        };
        let mut trigger = spell_ability(WATCHER, vec![requirement], vec![Operation::OptionalControlled {
            optional: OptionalControlled { actor: RecipientRef::Controller, body: vec![
                Operation::ExileGraveyardGroupWithLife {
                    outcome: GraveyardExileLife::GainTwoIfCreatureOtherwiseBoostSource,
                },
            ] },
        }]);
        trigger.id = format!("{WATCHER}:trigger:front:n1");
        let subscription = |timing| Subscription {
            source: SourceRoster::Battlefield, timing,
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        };
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::Subscriptions(vec![
            subscription(Timing::Zone {
                transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                token: None, mana_value_at_most: None, equipped: None,
            }),
            subscription(Timing::Attack { subject: AttackSubject::Source }),
        ]) };
        let mut source = creature_def(WATCHER, "Optional exile witness", &[], 3, 2, ManaColor::Red,
            vec![], vec![trigger]);
        source.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        let catalog = fixture_catalog_v6(vec![
            source,
            creature_def(CREATURE_A, "Creature card", &[], 1, 2, ManaColor::Green, vec![], vec![]),
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ]);
        for (target, answer, life, power) in [
            (CREATURE_A, "apply", 42, 3),
            (MOUNTAIN, "apply", 40, 4),
            (MOUNTAIN, "decline", 40, 3),
        ] {
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(WATCHER, A, Zone::Hand),
                fixture_card(CREATURE_A, B, Zone::Graveyard),
                fixture_card(MOUNTAIN, B, Zone::Graveyard),
            ]);
            let spell = find_ref(&game, A, Zone::Hand, WATCHER);
            submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == spell), vec![]);
            pass_round(&mut game, [A, B]);
            let chosen = find_ref(&game, B, Zone::Graveyard, target);
            submit_matching(&mut game, |action| matches!(action, Action::ChooseTriggerTargets { .. }), vec![
                ChoiceInput { slot: "target_0".into(), values: vec![ChoiceValue::Target { target: Target::Object { object: chosen } }] },
            ]);
            pass_round(&mut game, [A, B]);
            let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            let reply = || vec![ChoiceInput { slot: "optional_effect".into(), values: vec![ChoiceValue::Option { id: answer.into() }] }];
            let live = submit_matching(&mut game, |action| *action == Action::Choose, reply());
            let replay = submit_matching(&mut restored, |action| *action == Action::Choose, reply());
            assert_eq!(live.events, replay.events);
            assert_eq!(game.snapshot(), restored.snapshot());
            let source = find_ref(&game, A, Zone::Battlefield, WATCHER);
            let state = game.trusted_state();
            assert_eq!(state.player(A).unwrap().life, life);
            assert_eq!(current_characteristics(state, &catalog, source).unwrap().unwrap().power, Some(power));
            let zone = if answer == "apply" { Zone::Exile } else { Zone::Graveyard };
            assert_eq!(find_ref(&game, B, zone, target).id, chosen.id);
        }
    }

    #[test]
    fn self_entry_graveyard_target_uses_actual_paid_mana_and_restores_the_offer() {
        let mut source = creature_def(WATCHER, "Paid reclaimer", &[], 2, 3, ManaColor::Red, vec![], vec![]);
        source.mana_cost.as_mut().unwrap().generic = 1;
        let mut trigger = spell_ability(WATCHER, vec![TargetRequirement::self_entry_spent_graveyard_card()],
            vec![Operation::Reanimate { target: 0, entry_counter: None }]);
        trigger.id = format!("{WATCHER}:trigger:front:n1");
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        source.abilities.push(trigger);
        let mut artifact = equipment_def(EQUIPMENT, "Permitted artifact");
        artifact.mana_cost = Some(ManaCost { generic: 2, colored: [0; 6] });
        let mut expensive = artifact.clone();
        expensive.id = CREATURE_A.into();
        expensive.name = "Over-budget artifact".into();
        expensive.abilities = vec![spell_ability(CREATURE_A, vec![], vec![])];
        expensive.mana_cost = Some(ManaCost { generic: 3, colored: [0; 6] });
        expensive.subtypes.clear();
        artifact.subtypes.clear();
        artifact.abilities = vec![spell_ability(EQUIPMENT, vec![], vec![])];
        let catalog = fixture_catalog_v6(vec![
            source, artifact, expensive, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(WATCHER, A, Zone::Hand),
            fixture_card(EQUIPMENT, A, Zone::Graveyard),
            fixture_card(EQUIPMENT, B, Zone::Graveyard),
            fixture_card(CREATURE_A, A, Zone::Graveyard),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
        ]);
        fund_red_casts(&mut game, 2);
        let spell = find_ref(&game, A, Zone::Hand, WATCHER);
        submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == spell), vec![]);
        pass_round(&mut game, [A, B]);
        let intended = find_ref(&game, A, Zone::Graveyard, EQUIPMENT);
        let other_owner = find_ref(&game, B, Zone::Graveyard, EQUIPMENT);
        let too_expensive = find_ref(&game, A, Zone::Graveyard, CREATURE_A);
        let saved = game.snapshot();
        let mut restored = Game::restore(catalog.clone(), saved.clone()).unwrap();
        let decision = restored.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let offer = decision.offers.iter().find(|offer|
            matches!(offer.action, Action::ChooseTriggerTargets { .. })).unwrap();
        let choice_value = |object| ChoiceValue::Target { target: Target::Object { object } };
        assert_eq!(offer.choices[0].options, [choice_value(intended)]);
        for wrong in [other_owner, too_expensive] {
            let forged = Command {
                pilot: A, expected_revision: decision.revision, decision_id: decision.id, offer_id: offer.id,
                selection: Selection { choices: vec![ChoiceInput {
                    slot: offer.choices[0].id.clone(), values: vec![choice_value(wrong)],
                }] },
            };
            assert!(restored.submit(&forged).is_err());
            assert_eq!(restored.snapshot(), saved);
        }
        let resolve = |game: &mut Game| {
            let selected = submit_matching(game, |action| matches!(action, Action::ChooseTriggerTargets { .. }),
                vec![ChoiceInput { slot: offer.choices[0].id.clone(), values: vec![choice_value(intended)] }]);
            resolve_stack(game);
            selected.events
        };
        assert_eq!(resolve(&mut game), resolve(&mut restored));
        assert_eq!(restored.snapshot(), game.snapshot());
        assert_eq!(find_ref(&game, A, Zone::Battlefield, EQUIPMENT).id, intended.id);
    }

    #[test]
    fn graveyard_clue_sacrifice_observer_checks_the_sacrificer_and_replays_the_return() {
        let mut observer = creature_def(WATCHER, "Graveyard observer", &[], 2, 2, ManaColor::Red, vec![], vec![]);
        observer.abilities.push(triggered_ability(WATCHER, "graveyard_sacrifice", Subscription {
            source: SourceRoster::Graveyard,
            timing: Timing::Sacrificed {
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield],
                    subtypes_any: vec!["clue".into()], ..Default::default() },
                previous_controller: PlayerRelation::Controller,
                token: None, during_own_turn: false,
            },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }, vec![Operation::ReturnSourceToHand]));
        for (actor, subtype, returns) in [(A, "clue", true), (B, "clue", false), (A, "food", false)] {
            let mut sacrifice = equipment_def(EQUIPMENT, "Sacrifice witness");
            sacrifice.subtypes = vec![subtype.into()];
            let ability = sacrifice.abilities.last_mut().unwrap();
            ability.id = format!("{EQUIPMENT}:activate:front:n1");
            let AbilityKind::Activated { activation } = &mut ability.kind else { unreachable!() };
            activation.timing = ActivationTiming::Priority;
            activation.cost.mana.generic = 0;
            activation.cost.sacrifice_source = true;
            ability.targets.clear();
            ability.instructions = vec![Operation::GainLife { amount: 1 }];
            let catalog = fixture_catalog_v6(vec![observer.clone(), sacrifice]);
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(WATCHER, A, Zone::Graveyard),
                fixture_card(EQUIPMENT, actor, Zone::Battlefield),
            ]);
            if actor == B {
                pass(&mut game);
            }
            let object = find_ref(&game, actor, Zone::Battlefield, EQUIPMENT);
            let change = submit_matching(&mut game, |action| matches!(action, Action::Activate {source, ..}
                if *source == object), vec![]);
            let discoveries = change.events.iter().filter_map(|row| match &row.kind {
                EventKind::TriggerDiscovered { occurrence } => Some(occurrence),
                _ => None,
            }).collect::<Vec<_>>();
            assert_eq!(discoveries.len(), usize::from(returns));
            for occurrence in discoveries {
                events::validate_trigger_receipt(game.trusted_state(), &catalog, occurrence).unwrap();
                let mut wrong = occurrence.clone();
                wrong.controller = B;
                assert!(events::validate_trigger_receipt(game.trusted_state(), &catalog, &wrong).is_err());
            }
            let mut restored = Game::restore(catalog, game.snapshot()).unwrap();
            resolve_stack(&mut game);
            resolve_stack(&mut restored);
            assert_eq!(game.snapshot(), restored.snapshot());
            find_ref(&restored, A, if returns { Zone::Hand } else { Zone::Graveyard }, WATCHER);
        }
    }

    #[test]
    fn paid_graveyard_exile_counts_only_creature_arrivals_after_restore() {
        use _np_rules_native::game::artifacts::instruction::GraveyardExileLife;

        let outcome = GraveyardExileLife::GainOnePerCreature;
        let mut source = equipment_def(EQUIPMENT, "Graveyard exiler");
        let mut ability = source.abilities.pop().unwrap();
        ability.id = format!("{EQUIPMENT}:activate:front:n1");
        let AbilityKind::Activated { activation } = &mut ability.kind else { unreachable!() };
        activation.timing = ActivationTiming::Priority;
        activation.cost.mana.generic = 0;
        activation.cost.mana.colored[ManaColor::Red.index()] = 1;
        ability.targets.clear();
        ability.target_groups = vec![outcome.target_group()];
        ability.instructions = vec![Operation::ExileGraveyardGroupWithLife { outcome }];
        source.subtypes.clear();
        source.abilities.push(ability);
        let catalog = fixture_catalog_v6(vec![
            source, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            creature_def(CREATURE_A, "Own creature card", &[], 2, 2, ManaColor::Red, vec![], vec![]),
            creature_def(CREATURE_B, "Opposing creature card", &[], 2, 2, ManaColor::Red, vec![], vec![]),
        ]);
        for (second, expected) in [(MOUNTAIN, 1), (CREATURE_B, 2)] {
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(EQUIPMENT, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(CREATURE_A, A, Zone::Graveyard),
                fixture_card(second, B, Zone::Graveyard),
            ]);
            let source = find_ref(&game, A, Zone::Battlefield, EQUIPMENT);
            let first = find_ref(&game, A, Zone::Graveyard, CREATURE_A);
            let second_card = find_ref(&game, B, Zone::Graveyard, second);
            let is_activation = |action: &Action| matches!(action,
                Action::Activate { source: candidate, .. } if *candidate == source);
            let observe = |game: &Game| game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            assert_eq!(game.trusted_state().player(A).unwrap().mana[ManaColor::Red.index()], 0);
            fund_red_casts(&mut game, 1);
            let decision = observe(&game);
            let offer = decision.offers.iter().find(|offer| is_activation(&offer.action)).unwrap();
            let choices = |second| vec![ChoiceInput {
                slot: "target_group_0".into(),
                values: [first, second].map(|object| ChoiceValue::Target {
                    target: Target::Object { object },
                }).to_vec(),
            }];
            let invalid = Command {
                pilot: A, expected_revision: decision.revision, decision_id: decision.id, offer_id: offer.id,
                selection: Selection { choices: choices(first) },
            };
            assert!(game.submit(&invalid).is_err());
            assert_eq!(observe(&game).revision, decision.revision);
            assert_eq!(game.trusted_state().player(A).unwrap().mana[ManaColor::Red.index()], 1);
            submit_matching(&mut game, is_activation, choices(second_card));
            assert_eq!(game.trusted_state().player(A).unwrap().mana[ManaColor::Red.index()], 0);
            let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            resolve_stack(&mut game);
            find_ref(&game, A, Zone::Exile, CREATURE_A);
            find_ref(&game, B, Zone::Exile, second);
            assert_eq!(game.trusted_state().player(A).unwrap().life, 40 + expected);
            assert_eq!(game.trusted_state().player(B).unwrap().life, 40);
        }
    }

    #[test]
    fn entry_graveyard_drain_filters_noncreatures_and_unselected_cards() {
        use _np_rules_native::game::artifacts::instruction::GraveyardExileLife;

        let outcome = GraveyardExileLife::DrainTwoIfCreature;
        let mut source = creature_def(WATCHER, "Graveyard watcher", &[], 2, 2, ManaColor::Red,
            vec![], vec![]);
        let mut trigger = spell_ability(WATCHER, vec![], vec![Operation::ExileGraveyardGroupWithLife { outcome }]);
        trigger.id = format!("{WATCHER}:trigger:front:n1");
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        trigger.target_groups = vec![outcome.target_group()];
        source.abilities.push(trigger);
        let catalog = fixture_catalog_v6(vec![
            source, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            creature_def(CREATURE_A, "Creature card", &[], 2, 2, ManaColor::Red, vec![], vec![]),
        ]);
        for (selection, shift) in [(Some(CREATURE_A), 2), (Some(MOUNTAIN), 0), (None, 0)] {
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(WATCHER, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, B, Zone::Graveyard),
                fixture_card(CREATURE_A, B, Zone::Graveyard),
            ]);
            fund_red_casts(&mut game, 1);
            let source = find_ref(&game, A, Zone::Hand, WATCHER);
            submit_matching(&mut game, |action| matches!(action,
                Action::Cast { source: candidate, .. } if *candidate == source), vec![]);
            pass_round(&mut game, [A, B]);
            let picks = selection.into_iter().map(|definition| ChoiceValue::Target {
                target: Target::Object { object: find_ref(&game, B, Zone::Graveyard, definition) },
            }).collect();
            submit_matching(&mut game, |action| matches!(action, Action::ChooseTriggerTargets { .. }),
                vec![ChoiceInput { slot: "target_group_0".into(), values: picks }]);
            let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            resolve_stack(&mut game);
            assert_eq!(game.trusted_state().player(A).unwrap().life, 40 + shift);
            assert_eq!(game.trusted_state().player(B).unwrap().life, 40 - shift);
            for definition in [CREATURE_A, MOUNTAIN] {
                find_ref(&game, B, if selection == Some(definition) { Zone::Exile } else { Zone::Graveyard },
                    definition);
            }
        }
    }

    #[test]
    fn entry_graveyard_exile_creates_an_owned_clue_only_for_a_creature_card() {
        use _np_rules_native::game::artifacts::{TargetGroup, TokenDefinition};
        use _np_rules_native::game::events::AttackSubject;

        let parent = format!("{WATCHER}:entry_or_attack");
        let token_id = format!("token:{parent}:0");
        let mut sacrifice = equipment_def(EQUIPMENT, "Activation template").abilities.pop().unwrap();
        sacrifice.id = format!("{token_id}:activated:0");
        let AbilityKind::Activated { activation } = &mut sacrifice.kind else { unreachable!() };
        activation.timing = ActivationTiming::Priority;
        activation.cost.sacrifice_source = true;
        activation.cost.mana.generic = 2;
        sacrifice.targets.clear();
        sacrifice.instructions = vec![Operation::Draw { amount: 1 }];
        let mut token = TokenDefinition {
            id: token_id.clone(), parent_card: WATCHER.into(), parent_ability: parent.clone(),
            instruction_path: None, definition_sha256: String::new(),
            name: "Clue Token".into(), card_types: vec![CardType::Artifact],
            subtypes: vec!["clue".into()], colors: vec![], power: None, toughness: None,
            keywords: vec![], abilities: vec![sacrifice], legendary: false,
        };
        token.definition_sha256 = canonical_sha256(&serde_json::to_value(&token).unwrap(), "definition_sha256");
        let subscribe = |timing| Subscription {
            source: SourceRoster::Battlefield, timing, cardinality: Cardinality::EachMember,
            limit: None, intervening: None,
        };
        let mut trigger = spell_ability(WATCHER, vec![],
            vec![Operation::ExileGraveyardGroupForClue { token: token_id.clone() }]);
        trigger.id = parent;
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::Subscriptions(vec![
            subscribe(Timing::Zone {
                transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                token: None, mana_value_at_most: None, equipped: None,
            }),
            subscribe(Timing::Attack { subject: AttackSubject::Source }),
        ]) };
        trigger.target_groups = vec![TargetGroup::graveyard_cards_up_to(1)];
        let catalog = fixture_catalog_v6_with_tokens(vec![
            creature_def(WATCHER, "Graveyard investigator", &[], 2, 2, ManaColor::Red,
                vec![], vec![trigger]),
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            creature_def(CREATURE_A, "Creature card", &[], 2, 2, ManaColor::Red, vec![], vec![]),
        ], vec![token]);
        for (selected, creates) in [(CREATURE_A, true), (MOUNTAIN, false)] {
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(WATCHER, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(CREATURE_A, B, Zone::Graveyard),
                fixture_card(MOUNTAIN, B, Zone::Graveyard),
            ]);
            fund_red_casts(&mut game, 1);
            let source = find_ref(&game, A, Zone::Hand, WATCHER);
            let object = find_ref(&game, B, Zone::Graveyard, selected);
            submit_matching(&mut game, |action| matches!(action,
                Action::Cast { source: candidate, .. } if *candidate == source), vec![]);
            pass_round(&mut game, [A, B]);
            submit_matching(&mut game, |action| matches!(action, Action::ChooseTriggerTargets { .. }),
                vec![ChoiceInput { slot: "target_group_0".into(), values: vec![
                    ChoiceValue::Target { target: Target::Object { object } },
                ] }]);
            let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            resolve_stack(&mut game);
            find_ref(&game, B, Zone::Exile, selected);
            assert_eq!(game.trusted_state().cards().filter(|card|
                card.definition == token_id && card.zone == Zone::Battlefield
                    && card.owner == A && card.controller == A).count(), if creates { 1 } else { 0 });
        }
    }

    #[test]
    fn chosen_type_graveyard_target_rechecks_the_departed_chooser_and_keeps_finality() {
        use _np_rules_native::game::artifacts::instruction::ReanimateCreatureRider;
        use _np_rules_native::game::artifacts::EntryRule;
        let mut chooser = creature_def(WATCHER, "Choose a creature type", &[], 1, 2, ManaColor::Red,
            vec![], vec![]);
        chooser.card_types = vec![CardType::Enchantment];
        chooser.power = None;
        chooser.toughness = None;
        chooser.mana_cost = Some(ManaCost {generic:0,colored:[0;6]});
        let mut designation = spell_ability(WATCHER,vec![],vec![]);
        designation.id = format!("{WATCHER}:entry:front:n1");
        let choose_type = |options| EntryRule::ChooseCreatureType {
            options, counter_per_controlled: None,
        };
        assert!(choose_type(vec!["Elf".into(), "wizard".into()]).validate().is_err());
        designation.kind = AbilityKind::Entry {
            rule: choose_type(vec!["elf".into(), "wizard".into()]),
        };
        let mut trigger = spell_ability(WATCHER,vec![TargetRequirement::source_chosen_type_graveyard_creature()],
            vec![Operation::ReanimateOwnCreatureWithRider {rider:ReanimateCreatureRider::ChosenCreatureTypeFinality}]);
        trigger.id = format!("{WATCHER}:trigger:front:n2");
        trigger.kind = AbilityKind::Triggered {event:TriggerEvent::Subscription(Subscription {
            source:SourceRoster::Battlefield,
            timing:Timing::Step {step:Step::End,player:StepPlayer::Controller(PlayerRelation::Controller),
                only_first_postcombat_main:false},
            cardinality:Cardinality::EachMember,limit:None,intervening:None,
        })};
        chooser.abilities.extend([designation,trigger]);
        let mut destroy = red_untargeted_instant(0);
        let destroy_id=destroy.id.clone();
        destroy.mana_cost=Some(ManaCost {generic:0,colored:[0;6]});
        destroy.abilities=vec![spell_ability(&destroy_id,vec![TargetRequirement::Object {
            predicate:ObjectPredicate {zones:vec![Zone::Battlefield],types_any:vec![CardType::Enchantment],
                ..Default::default()},
        }],vec![Operation::Destroy {target:0}])];
        let catalog=fixture_catalog_v6(vec![chooser,destroy,
            creature_def(CREATURE_A,"Elf witness",&["elf"],2,2,ManaColor::Green,vec![],vec![]),
            creature_def(CREATURE_B,"Wizard witness",&["wizard"],2,2,ManaColor::Blue,vec![],vec![]),
        ]);
        let mut game=game_with(catalog.clone(),vec![
            fixture_card(WATCHER,A,Zone::Hand),fixture_card(&destroy_id,A,Zone::Hand),
            fixture_card(CREATURE_A,A,Zone::Graveyard),fixture_card(CREATURE_B,A,Zone::Graveyard),
        ]);
        let card=find_ref(&game,A,Zone::Hand,WATCHER);
        submit_matching(&mut game,|action| matches!(action,Action::Cast {source,..} if *source==card),vec![]);
        pass_round(&mut game,[A,B]);
        let select = |slot: &str, value| ChoiceInput {slot:slot.into(),values:vec![value]};
        let object_value = |object| ChoiceValue::Target {target:Target::Object {object}};
        submit_matching(&mut game,|action| matches!(action,Action::Choose),
            vec![select("entry_creature_type",ChoiceValue::Option {id:"elf".into()})]);
        let source=find_ref(&game,A,Zone::Battlefield,WATCHER);
        let elf=find_ref(&game,A,Zone::Graveyard,CREATURE_A);
        let wizard=find_ref(&game,A,Zone::Graveyard,CREATURE_B);
        for _ in 0..32 {
            let actor=game.decision_owner().unwrap();
            let decision=game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
            if decision.offers.iter().any(|offer| matches!(offer.action,Action::ChooseTriggerTargets {..})) {
                break;
            }
            submit_matching(&mut game, |action| matches!(action,
                Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers),vec![]);
        }
        let decision=game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let offer=decision.offers.iter().find(|offer| matches!(offer.action,Action::ChooseTriggerTargets {..})).unwrap();
        assert_eq!(offer.choices[0].options,[object_value(elf)]);
        let wrong=Command {pilot:A,expected_revision:decision.revision,decision_id:decision.id,
            offer_id:offer.id,selection:Selection {choices:vec![select(&offer.choices[0].id,object_value(wizard))]}};
        let saved=game.snapshot();
        assert!(game.submit(&wrong).is_err());
        assert_eq!(game.snapshot(),saved);
        submit_matching(&mut game,|action| matches!(action,Action::ChooseTriggerTargets {..}),
            vec![select(&offer.choices[0].id,object_value(elf))]);
        let destroy=find_ref(&game,A,Zone::Hand,&destroy_id);
        submit_matching(&mut game,|action| matches!(action,Action::Cast {source,..} if *source==destroy),
            vec![select("target_0",object_value(source))]);
        pass_round(&mut game,[A,B]);
        assert_eq!(find_ref(&game,A,Zone::Graveyard,WATCHER).id,source.id);
        let mut restored=Game::restore(catalog,game.snapshot()).unwrap();
        resolve_stack(&mut game);
        resolve_stack(&mut restored);
        assert_eq!(game.snapshot(),restored.snapshot());
        let returned=find_ref(&game,A,Zone::Battlefield,CREATURE_A);
        assert_eq!(returned.id,elf.id);
        assert_eq!(game.trusted_state().counter_count(returned,"finality").unwrap(),1);
    }

    #[test]
    fn death_graveyard_target_uses_exact_departed_mana_value_and_excludes_that_card() {
        let mut watcher = creature_def(WATCHER, "Flying death watcher", &[], 2, 2, ManaColor::Red,
            vec![Keyword::Flying], vec![]);
        watcher.mana_cost.as_mut().unwrap().generic = 2;
        let mut trigger = spell_ability(WATCHER, vec![TargetRequirement::below_death_mana_graveyard_creature()],
            vec![Operation::Reanimate {target: 0, entry_counter: None}]);
        trigger.id = format!("{WATCHER}:trigger:front:n1");
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::DiesObserverFiltered {
            source: SourceRoster::Battlefield,
            filter: events::death_observers::self_or_controlled_flying(),
            intervening: None,
        } };
        watcher.abilities.push(trigger);
        let mut flyer = creature_def(CREATURE_A, "Other flying creature", &[], 2, 2, ManaColor::Red,
            vec![Keyword::Flying], vec![]);
        flyer.mana_cost.as_mut().unwrap().generic = 2;
        let creature = creature_def(CREATURE_B, "Cheap creature", &[], 2, 2, ManaColor::Red, vec![], vec![]);
        let mut destroy = red_untargeted_instant(0);
        destroy.mana_cost = Some(ManaCost {generic: 0,colored:[0;6]});
        let destroy_id = destroy.id.clone();
        destroy.abilities = vec![spell_ability(&destroy_id, vec![TargetRequirement::Creature],
            vec![Operation::Destroy {target:0}])];
        let catalog = fixture_catalog_v6(vec![watcher, flyer, creature, destroy]);
        let object_value = |object| ChoiceValue::Target { target: Target::Object { object } };
        for dying_def in [WATCHER, CREATURE_A] {
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(WATCHER,A,Zone::Battlefield),
                fixture_card(CREATURE_A,A,Zone::Battlefield),
                fixture_card(CREATURE_B,A,Zone::Graveyard),
                fixture_card(CREATURE_B,B,Zone::Graveyard),
                fixture_card(&destroy_id,A,Zone::Hand),
            ]);
            let dying = find_ref(&game,A,Zone::Battlefield,dying_def);
            let destroy = find_ref(&game,A,Zone::Hand,&destroy_id);
            submit_matching(&mut game, |action| matches!(action,Action::Cast {source,..} if *source==destroy),
                vec![ChoiceInput {slot:"target_0".into(), values:vec![object_value(dying)]}]);
            pass_round(&mut game,[A,B]);
            let allowed = find_ref(&game,A,Zone::Graveyard,CREATURE_B);
            let same_card = find_ref(&game,A,Zone::Graveyard,dying_def);
            let foreign = find_ref(&game,B,Zone::Graveyard,CREATURE_B);
            let saved = game.snapshot();
            let mut replay = Game::restore(catalog.clone(),saved.clone()).unwrap();
            let decision = replay.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            let offer = decision.offers.iter().find(|offer| matches!(offer.action,Action::ChooseTriggerTargets {..})).unwrap();
            assert_eq!(offer.choices[0].options,[object_value(allowed)]);
            for rejected in [same_card,foreign] {
                let command = Command {pilot:A,expected_revision:decision.revision,decision_id:decision.id,
                    offer_id:offer.id,selection:Selection {choices:vec![ChoiceInput {
                        slot:offer.choices[0].id.clone(),values:vec![object_value(rejected)],
                    }]}};
                assert!(replay.submit(&command).is_err());
                assert_eq!(replay.snapshot(),saved);
            }
            let finish = |game: &mut Game| {
                submit_matching(game, |action| matches!(action,Action::ChooseTriggerTargets {..}),
                    vec![ChoiceInput {slot:offer.choices[0].id.clone(),values:vec![object_value(allowed)]}]);
                resolve_stack(game);
            };
            finish(&mut game);
            finish(&mut replay);
            assert_eq!(game.snapshot(),replay.snapshot());
            assert_eq!(find_ref(&game,A,Zone::Battlefield,CREATURE_B).id,allowed.id);
        }
    }

    #[test]
    fn saga_keyword_counter_choice_survives_restore_after_the_creature_arrives() {
        use _np_rules_native::game::artifacts::entry::IntrinsicCounterType;
        use _np_rules_native::game::artifacts::instruction::ReanimateCreatureRider;
        use _np_rules_native::game::artifacts::{CounterKind, EntryRule};
        let mut saga = creature_def(WATCHER,"Keyword return saga",&["saga"],1,1,ManaColor::Red,
            vec![],vec![]);
        saga.card_types = vec![CardType::Enchantment];
        saga.power = None;
        saga.toughness = None;
        saga.saga_final_chapter = Some(2);
        let mut lore = spell_ability(WATCHER,vec![],vec![]);
        lore.id = format!("{WATCHER}:static:front:n1");
        lore.kind = AbilityKind::Entry {rule:EntryRule::IntrinsicCounter {
            counter:CounterKind::Lore,amount:1,required_type:Some(IntrinsicCounterType::Saga),
        }};
        let chapter = |ordinal,targets,body| {
            let mut ability = spell_ability(WATCHER,targets,body);
            ability.id = format!("{WATCHER}:trigger:front:n{}", ordinal + 1);
            ability.kind = AbilityKind::Triggered {event:TriggerEvent::SagaChapter {chapter:ordinal}};
            ability
        };
        saga.abilities.extend([lore,
            chapter(1,vec![],vec![Operation::Draw {amount:1}]),
            chapter(2,vec![TargetRequirement::OwnGraveyard {
                predicate:ObjectPredicate {zones:vec![Zone::Graveyard],types_any:vec![CardType::Creature],
                    legendary:Some(true), ..Default::default()},
                maximum_mana_value:None,
            }],vec![Operation::ReanimateOwnCreatureWithRider {rider:ReanimateCreatureRider::LegendaryKeywordChoice}]),
        ]);
        let mut hero = creature_def(CREATURE_A,"Legendary creature",&[],3,3,ManaColor::Red,vec![],vec![]);
        hero.legendary = true;
        let other = creature_def(CREATURE_B,"Nonlegendary creature",&[],2,3,ManaColor::Red,vec![],vec![]);
        let catalog = fixture_catalog_v6(vec![saga,hero,other,basic_land_def(MOUNTAIN,"Mountain",ManaColor::Red)]);
        let mut game = game_with(catalog.clone(),vec![
            fixture_card(WATCHER,A,Zone::Hand),fixture_card(MOUNTAIN,A,Zone::Battlefield),
            fixture_card(MOUNTAIN,A,Zone::Library),fixture_card(MOUNTAIN,A,Zone::Library),
            fixture_card(MOUNTAIN,B,Zone::Library),fixture_card(CREATURE_A,A,Zone::Graveyard),
            fixture_card(CREATURE_B,A,Zone::Graveyard),
        ]);
        let spell = find_ref(&game,A,Zone::Hand,WATCHER);
        fund_red_casts(&mut game,1);
        submit_matching(&mut game, |action| matches!(action,Action::Cast {source,..} if *source==spell),vec![]);
        resolve_stack(&mut game);
        for _ in 0..64 {
            let actor = game.decision_owner().unwrap();
            let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
            if decision.offers.iter().any(|offer| matches!(offer.action,Action::ChooseTriggerTargets {..})) {
                break;
            }
            submit_matching(&mut game, |action| matches!(action,
                Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers),vec![]);
        }
        let hero = find_ref(&game,A,Zone::Graveyard,CREATURE_A);
        let other = find_ref(&game,A,Zone::Graveyard,CREATURE_B);
        let target_value = |object| ChoiceValue::Target {target:Target::Object {object}};
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let targets = decision.offers.iter().find(|offer| matches!(offer.action,Action::ChooseTriggerTargets {..})).unwrap();
        assert!(!targets.choices[0].options.contains(&target_value(other)));
        submit_matching(&mut game, |action| matches!(action,Action::ChooseTriggerTargets {..}),
            vec![ChoiceInput {slot:targets.choices[0].id.clone(),values:vec![target_value(hero)]}]);
        pass_round(&mut game,[A,B]);
        let returned = find_ref(&game,A,Zone::Battlefield,CREATURE_A);
        assert_eq!(returned.id,hero.id);
        assert_eq!(game.trusted_state().counter_count(returned,"lifelink").unwrap(),0);
        let saved = game.snapshot();
        let mut replay = Game::restore(catalog,saved.clone()).unwrap();
        let decision = replay.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let offer = decision.offers.iter().find(|offer| offer.action==Action::Choose).unwrap();
        let choice = |id: &str| Command {pilot:A,expected_revision:decision.revision,decision_id:decision.id,
            offer_id:offer.id,selection:Selection {choices:vec![ChoiceInput {slot:offer.choices[0].id.clone(),
                values:vec![ChoiceValue::Option {id:id.into()}]}]}};
        assert!(replay.submit(&choice("flying")).is_err());
        assert_eq!(replay.snapshot(),saved);
        assert_eq!(game.submit(&choice("lifelink")).unwrap().events,
            replay.submit(&choice("lifelink")).unwrap().events);
        assert_eq!(game.snapshot(),replay.snapshot());
        assert_eq!(game.trusted_state().counter_count(returned,"lifelink").unwrap(),1);
    }
