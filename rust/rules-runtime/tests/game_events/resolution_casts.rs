    #[test]
    fn shared_name_reveal_casts_two_children_before_the_parent_closes() {
        use _np_rules_native::game::artifacts::instruction::TopLibraryCast;

        let mut source = red_untargeted_instant(0);
        source.name = "Library-match spell".into();
        source.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
        let mut observer = spell_ability(INSTANT_SPELL, vec![], vec![
            Operation::CastFromTopLibrary { plan: TopLibraryCast::RevealFourSharedName },
        ]);
        observer.kind = AbilityKind::Triggered { event: TriggerEvent::SelfSpellCast };
        observer.id = format!("{INSTANT_SPELL}:shared-name");
        source.abilities.push(observer);
        let catalog = fixture_catalog_v6(vec![
            source, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            creature_def(CREATURE_A, "Unrelated", &[], 2, 2, ManaColor::Red, vec![], vec![]),
        ]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(INSTANT_SPELL, A, Zone::Hand),
            fixture_card(CREATURE_A, A, Zone::Library),
            fixture_card(INSTANT_SPELL, A, Zone::Library),
            fixture_card(MOUNTAIN, A, Zone::Library),
            fixture_card(INSTANT_SPELL, A, Zone::Library),
        ]);
        fund_red_casts(&mut game, 1);
        cast_red_instant(&mut game);
        assert_eq!(scheduler::stack(game.trusted_state()).len(), 2);
        pass_round(&mut game, [A, B]);
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let reveal = decision.offers.iter().find(|offer| offer.choices.iter()
            .any(|slot| slot.id == "top_library_reveal")).unwrap();
        game.submit(&Command { pilot: A, expected_revision: decision.revision, decision_id: decision.id,
            offer_id: reveal.id, selection: Selection { choices: vec![ChoiceInput {
                slot: "top_library_reveal".into(),
                values: vec![ChoiceValue::Option { id: "reveal".into() }],
            }] },
        }).unwrap();
        let cast = |game: &Game| {
            let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            assert!(decision.offers.iter().filter_map(|offer| match offer.action {
                Action::Cast { source, .. } => Some(source), _ => None,
            }).all(|source| game.trusted_state().object(source).unwrap().definition == INSTANT_SPELL));
            decision.offers.into_iter().filter_map(|offer| match offer.action {
                Action::Cast { source, .. } => Some(source), _ => None,
            }).collect::<Vec<_>>()
        };
        let choices = cast(&game);
        assert_eq!(choices.len(), 2);
        let top = game.trusted_state().top_of_library(A).unwrap();
        assert!(choices.contains(&top));
        let below = choices.into_iter().find(|source| *source != top).unwrap();
        submit_matching(&mut game, |action| matches!(action,
            Action::Cast { source, .. } if *source == below), vec![]);
        let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        assert_eq!(cast(&game), vec![top]);
        submit_matching(&mut game, |action| matches!(action,
            Action::Cast { source, .. } if *source == top), vec![]);

        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let close = decision.offers.iter().find(|offer| offer.action == Action::Choose).unwrap();
        let bottom = close.choices.iter().find(|slot| slot.id == "top_library_bottom").unwrap();
        assert_eq!(bottom.options.len(), 2);
        let reply = |values| Command { pilot: A, expected_revision: decision.revision,
            decision_id: decision.id, offer_id: close.id, selection: Selection { choices: vec![ChoiceInput {
                slot: bottom.id.clone(), values,
            }] } };
        assert!(game.submit(&reply(vec![bottom.options[0].clone(), bottom.options[0].clone()])).is_err());
        game.submit(&reply(bottom.options.iter().rev().cloned().collect())).unwrap();
        let game = Game::restore(catalog, game.snapshot()).unwrap();
        let casts = events::journal(game.trusted_state()).iter().filter(|event| matches!(&event.kind,
            EventKind::SpellCast { origin: Zone::Library, ability, spent, .. }
                if ability.starts_with(INSTANT_SPELL) && *spent == [0; 6])).count();
        assert_eq!(casts, 2);
    }

    #[test]
    fn copied_ripple_reads_its_own_library_after_the_original_spell_leaves_stack() {
        use _np_rules_native::game::artifacts::action_targets::StackAbilityKind;
        use _np_rules_native::game::artifacts::instruction::{
            CounterTargetDestination, StackCopySource, StackCopyTargetMode, TopLibraryCast,
        };

        const COPY: &str = "61000000-0000-0000-0000-000000000091";
        const COUNTER: &str = "61000000-0000-0000-0000-000000000092";
        let mut ripple = red_untargeted_instant(0);
        ripple.name = "Ripple cast fixture".into();
        ripple.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
        let mut trigger = spell_ability(INSTANT_SPELL, vec![],
            vec![Operation::CastFromTopLibrary { plan: TopLibraryCast::RevealFourSharedName }]);
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::SelfSpellCast };
        trigger.id = format!("{INSTANT_SPELL}:trigger:front:n1");
        ripple.abilities.push(trigger);
        let free_instant = |id: &str, targets, instructions| {
            let mut card = red_untargeted_instant(0);
            card.id = id.into();
            card.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
            card.abilities = vec![spell_ability(id, targets, instructions)];
            card
        };
        let copier = free_instant(COPY, vec![TargetRequirement::StackAbility {
            kind: StackAbilityKind::Triggered, source_predicate: None,
        }], vec![Operation::CopyStackItem {
            source: StackCopySource::Target { slot: 0 }, target_mode: StackCopyTargetMode::RetainTargetsOnly,
        }]);
        let counter = free_instant(COUNTER, vec![TargetRequirement::StackSpell {
            exclude_self: true, predicate: None,
        }], vec![Operation::CounterStackTarget {
            target: 0, destination: CounterTargetDestination::Graveyard,
        }]);
        let catalog = fixture_catalog_v6(vec![
            ripple, copier, counter, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(INSTANT_SPELL, A, Zone::Hand),
            fixture_card(INSTANT_SPELL, A, Zone::Library),
            fixture_card(INSTANT_SPELL, B, Zone::Library),
            fixture_card(MOUNTAIN, B, Zone::Library),
            fixture_card(COPY, B, Zone::Hand),
            fixture_card(COUNTER, B, Zone::Hand),
        ]);
        let original_top = find_ref(&game, A, Zone::Library, INSTANT_SPELL);
        let copied_top = find_ref(&game, B, Zone::Library, INSTANT_SPELL);
        fund_red_casts(&mut game, 1);
        cast_red_instant(&mut game);
        let [spell, trigger] = scheduler::stack(game.trusted_state()) else {
            panic!("expected original spell and its Ripple trigger");
        };
        let original = spell.id;
        let original_trigger = trigger.id;
        let cast_response = |game: &mut Game, definition: &str, stack| {
            if game.decision_owner() == Some(A) { pass(game); }
            let reply = find_ref(game, B, Zone::Hand, definition);
            submit_matching(game, |action| matches!(action, Action::Cast { source, .. } if *source == reply),
                vec![ChoiceInput { slot: "target_0".into(), values: vec![
                    ChoiceValue::Target { target: Target::Stack { stack } },
                ] }]);
            pass_round(game, [B, A]);
        };
        cast_response(&mut game, COUNTER, original);
        find_ref(&game, A, Zone::Graveyard, INSTANT_SPELL);
        cast_response(&mut game, COPY, original_trigger);
        let [first, copied] = scheduler::stack(game.trusted_state()) else {
            panic!("expected original Ripple and its copy");
        };
        assert_eq!(first.id, original_trigger);
        assert_eq!(copied.object.controller, B);
        assert!(copied.public_announcement.is_some());
        let saved = serde_json::to_value(game.snapshot()).unwrap();
        assert_eq!(saved["state"]["scheduler"]["stack"][1]["is_copy"], true);
        let copied_id = copied.id;
        let snapshot = game.snapshot();
        let mut forged = serde_json::to_value(&snapshot).unwrap();
        let copy_proof = forged["state"]["events"]["journal"].as_array_mut().unwrap().iter_mut()
            .find(|row| row["kind"]["data"]["kind"] == "trigger_copy_declared").unwrap();
        copy_proof["kind"]["data"]["original"] = json!(original.0);
        assert!(Game::restore(catalog.clone(), serde_json::from_value(forged).unwrap()).is_err());

        let mut game = Game::restore(catalog.clone(), snapshot).unwrap();
        pass_round(&mut game, [A, B]);
        assert_eq!(game.decision_owner(), Some(B));
        let decision = game.observe(Viewer::Seat(B)).unwrap().decision.unwrap();
        let reveal = decision.offers.iter().find(|offer| offer.choices.iter()
            .any(|slot| slot.id == "top_library_reveal")).unwrap();
        game.submit(&Command { pilot: B, expected_revision: decision.revision, decision_id: decision.id,
            offer_id: reveal.id, selection: Selection { choices: vec![ChoiceInput {
                slot: "top_library_reveal".into(), values: vec![ChoiceValue::Option { id: "reveal".into() }],
            }] },
        }).unwrap();
        let choices = game.observe(Viewer::Seat(B)).unwrap().decision.unwrap().offers;
        let offered = choices.iter().filter_map(|offer| match offer.action {
            Action::Cast { source, .. } => Some(source), _ => None,
        }).collect::<Vec<_>>();
        assert_eq!(offered, [copied_top]);
        assert_eq!(find_ref(&game, A, Zone::Library, INSTANT_SPELL), original_top);
        submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == copied_top), vec![]);
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        assert!(scheduler::stack(game.trusted_state()).iter().any(|entry|
            entry.object.controller == B && entry.paid_cost.as_ref().is_some_and(|paid|
                paid.declaration.resolution_parent == Some(copied_id) && paid.mana_spent == [0; 6])));
        for _ in 0..12 {
            if game.trusted_state().player(B).unwrap().life == 41 { break; }
            let actor = game.decision_owner().unwrap();
            let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
            if actor == B && decision.offers.iter().any(|offer|
                offer.choices.iter().any(|slot| slot.id == "top_library_reveal"))
            {
                submit_matching(&mut game, |action| *action == Action::Choose, vec![]);
            } else {
                pass(&mut game);
            }
        }
        assert_eq!(game.trusted_state().player(B).unwrap().life, 41);
        assert_eq!(find_ref(&game, A, Zone::Library, INSTANT_SPELL), original_top);
    }

    #[test]
    fn energy_paid_top_library_cast_keeps_unselected_identities_private() {
        use _np_rules_native::game::artifacts::{RecipientRef, instruction::TopLibraryCast};
        use _np_rules_native::game::state::PlayerCounterName;

        let mut producer = red_untargeted_instant(0);
        producer.abilities[0].instructions = vec![Operation::PlacePlayerCounters {
            recipient: RecipientRef::Controller, counter: PlayerCounterName::energy(), amount: 6,
        }];
        let mut device = equipment_def(EQUIPMENT, "Private library look");
        let mut activated = device.abilities.pop().unwrap();
        activated.id = format!("{EQUIPMENT}:energy-window");
        let AbilityKind::Activated { activation } = &mut activated.kind else { unreachable!() };
        activation.timing = ActivationTiming::Priority;
        activation.cost.mana.generic = 0;
        activation.cost.tap_source = true;
        activation.cost.energy_payment = 6;
        activated.targets.clear();
        activated.instructions = vec![Operation::CastFromTopLibrary { plan: TopLibraryCast::LookSixAfterEnergy }];
        device.subtypes.clear();
        device.abilities.push(activated);
        let catalog = fixture_catalog_v6(vec![
            producer, device, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            creature_def(CREATURE_A, "Uncast private identity", &[], 2, 2, ManaColor::Red, vec![], vec![]),
            creature_def(CREATURE_B, "Selected creature", &[], 2, 2, ManaColor::Red, vec![], vec![]),
        ]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(INSTANT_SPELL, A, Zone::Hand),
            fixture_card(EQUIPMENT, A, Zone::Battlefield),
            fixture_card(CREATURE_A, A, Zone::Library),
            fixture_card(CREATURE_B, A, Zone::Library),
        ]);
        let device = find_ref(&game, A, Zone::Battlefield, EQUIPMENT);
        let activates = |action: &Action| matches!(action, Action::Activate { source, .. } if *source == device);
        assert!(!game.observe(Viewer::Seat(A)).unwrap().decision.unwrap().offers.iter().any(|offer| activates(&offer.action)));
        fund_red_casts(&mut game, 1);
        cast_red_instant(&mut game);
        resolve_stack(&mut game);
        submit_matching(&mut game, activates, vec![]);
        pass_round(&mut game, [A, B]);
        let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        let target = find_ref(&game, A, Zone::Library, CREATURE_B);
        let remainder = find_ref(&game, A, Zone::Library, CREATURE_A);
        let controller = game.observe(Viewer::Seat(A)).unwrap();
        assert!(controller.visible_card(remainder).is_some());
        assert!(controller.visible_card(target).is_some());
        for viewer in [Viewer::Spectator, Viewer::Seat(B)] {
            let hidden = game.observe(viewer).unwrap();
            assert!(hidden.visible_card(remainder).is_none());
            assert!(hidden.visible_card(target).is_none());
            assert!(hidden.decision.is_none());
        }
        submit_matching(&mut game, |action| matches!(action,
            Action::Cast { source, .. } if *source == target), vec![]);
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        resolve_stack(&mut game);
        find_ref(&game, A, Zone::Battlefield, CREATURE_B);
        find_ref(&game, A, Zone::Library, CREATURE_A);
        assert!(game.observe(Viewer::Spectator).unwrap().visible_card(remainder).is_none());
    }

    #[test]
    fn hand_cast_mana_value_bounds_the_revealed_spell_and_allows_only_one_child() {
        use _np_rules_native::game::artifacts::instruction::TopLibraryCast;

        let mut device = equipment_def(EQUIPMENT, "Hand cast witness");
        device.abilities.truncate(1);
        device.subtypes.clear();
        device.abilities.push(triggered_ability(EQUIPMENT, "observe-hand-cast",
            TopLibraryCast::hand_cast_subscription(),
            vec![Operation::CastFromTopLibrary { plan: TopLibraryCast::RevealAtHandCastManaValue }]));
        let mut parent = red_untargeted_instant(1);
        parent.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
        let cheap = creature_def(CREATURE_A, "Eligible card", &[], 2, 2, ManaColor::Red, vec![], vec![]);
        let mut expensive = creature_def(CREATURE_B, "Expensive card", &[], 2, 2, ManaColor::Red, vec![], vec![]);
        expensive.mana_cost.as_mut().unwrap().generic = 3;
        let catalog = fixture_catalog_v6(vec![
            device, parent, cheap, expensive, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(EQUIPMENT, A, Zone::Battlefield),
            fixture_card(INSTANT_SPELL, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(CREATURE_A, A, Zone::Library),
            fixture_card(CREATURE_B, A, Zone::Library),
        ]);
        fund_red_casts(&mut game, 2);
        cast_red_instant(&mut game);
        pass_round(&mut game, [A, B]);
        let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        let cheap = find_ref(&game, A, Zone::Library, CREATURE_A);
        let expensive = find_ref(&game, A, Zone::Library, CREATURE_B);
        // The eligible card is below the expensive top card. The exact
        // revealed prefix, rather than ordinary top-only timing, grants it.
        assert_eq!(game.trusted_state().top_of_library(A), Some(expensive));
        let choices = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap().offers;
        assert!(choices.iter().any(|offer| matches!(offer.action, Action::Cast { source, .. } if source == cheap)));
        assert!(!choices.iter().any(|offer| matches!(offer.action, Action::Cast { source, .. } if source == expensive)));
        submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == cheap), vec![]);
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        resolve_stack(&mut game);
        find_ref(&game, A, Zone::Battlefield, CREATURE_A);
        find_ref(&game, A, Zone::Library, CREATURE_B);
        assert_eq!(events::journal(game.trusted_state()).iter().filter(|event|
            matches!(&event.kind, EventKind::SelectedLibraryRevealed { owner, contents }
                if *owner == A && contents.len() == 2)).count(), 1);
        assert_eq!(events::journal(game.trusted_state()).iter().filter(|event|
            matches!(&event.kind, EventKind::SpellCast { seat, origin: Zone::Library, spent, .. }
                if *seat == A && *spent == [0; 6])).count(), 1);
    }

    #[test]
    fn each_library_first_nonland_cast_uses_only_its_committed_exile_cohort() {
        use _np_rules_native::game::artifacts::instruction::TopLibraryCast;

        let mut watcher = creature_def(WATCHER, "Each library watcher", &[], 2, 2, ManaColor::Red, vec![], vec![]);
        let mut trigger = spell_ability(WATCHER, vec![],
            vec![Operation::CastFromTopLibrary { plan: TopLibraryCast::ExileEachUntilNonland }]);
        trigger.id = format!("{WATCHER}:each-library");
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        watcher.abilities.push(trigger);
        let catalog = fixture_catalog_v6(vec![
            watcher, equipment_def(EQUIPMENT, "Unrelated exile"),
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            creature_def(CREATURE_A, "Own hit", &[], 2, 2, ManaColor::Red, vec![], vec![]),
            creature_def(CREATURE_B, "Foreign hit", &[], 2, 2, ManaColor::Red, vec![], vec![]),
        ]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(WATCHER, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(EQUIPMENT, B, Zone::Exile),
            fixture_card(CREATURE_A, A, Zone::Library),
            fixture_card(MOUNTAIN, A, Zone::Library),
            fixture_card(CREATURE_B, B, Zone::Library),
            fixture_card(MOUNTAIN, B, Zone::Library),
        ]);
        let spell = find_ref(&game, A, Zone::Hand, WATCHER);
        fund_red_casts(&mut game, 1);
        submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == spell), vec![]);
        pass_round(&mut game, [A, B]);
        pass_round(&mut game, [A, B]);
        let foreign = find_ref(&game, B, Zone::Exile, CREATURE_B);
        let own = find_ref(&game, A, Zone::Exile, CREATURE_A);
        let offers = |game: &Game| game.observe(Viewer::Seat(A)).unwrap().decision.unwrap().offers
            .into_iter().filter_map(|offer| match offer.action {
                Action::Cast { source, .. } => Some(source),
                _ => None,
            }).collect::<std::collections::BTreeSet<_>>();
        assert_eq!(offers(&game), [foreign, own].into_iter().collect());
        submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == foreign), vec![]);
        let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        assert_eq!(offers(&game), [own].into_iter().collect());
        submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == own), vec![]);
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        resolve_stack(&mut game);
        let foreign = find_ref(&game, B, Zone::Battlefield, CREATURE_B);
        assert_eq!(game.trusted_state().object(foreign).unwrap().controller, A);
        find_ref(&game, A, Zone::Battlefield, CREATURE_A);
        find_ref(&game, B, Zone::Exile, EQUIPMENT);
        find_ref(&game, A, Zone::Exile, MOUNTAIN);
        find_ref(&game, B, Zone::Exile, MOUNTAIN);
        assert_eq!(events::journal(game.trusted_state()).iter().filter(|event| matches!(&event.kind,
            EventKind::SpellCast { seat, origin: Zone::Exile, spent, .. } if *seat == A && *spent == [0; 6])).count(), 2);
    }

    #[test]
    fn opposing_ballot_excludes_the_chosen_card_from_library_exile_casts() {
        use _np_rules_native::game::artifacts::instruction::TopLibraryCast;
        let mut watcher = equipment_def(EQUIPMENT, "Opposing choice witness");
        watcher.abilities.truncate(1);
        watcher.subtypes.clear();
        watcher.abilities.push(triggered_ability(EQUIPMENT, "opposing-election",
            TopLibraryCast::upkeep_election_subscription(),
            vec![Operation::CastFromTopLibrary { plan: TopLibraryCast::ExileEachUntilNonlandWithElection }]));
        let catalog = fixture_catalog_v6(vec![
            watcher, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            creature_def(CREATURE_A, "Chosen for exclusion", &[], 2, 2, ManaColor::Red, vec![], vec![]),
            creature_def(CREATURE_B, "Other choice", &[], 2, 2, ManaColor::Red, vec![], vec![]),
        ]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(EQUIPMENT, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Library),
            fixture_card(CREATURE_A, A, Zone::Library),
            fixture_card(MOUNTAIN, A, Zone::Library),
            fixture_card(MOUNTAIN, B, Zone::Library),
            fixture_card(CREATURE_B, B, Zone::Library),
            fixture_card(MOUNTAIN, B, Zone::Library),
        ]);
        for _ in 0..96 {
            let actor = game.decision_owner().unwrap();
            let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
            if decision.offers.iter().any(|offer| offer.choices.iter()
                .any(|slot| slot.id == "top_library_excluded_card"))
            {
                break;
            }
            if decision.offers.iter().any(|offer| offer.action == Action::Pass) {
                pass(&mut game);
            } else {
                submit_matching(&mut game, |action| matches!(action,
                    Action::DeclareAttackers | Action::DeclareBlockers), vec![]);
            }
        }
        let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        assert_eq!(game.decision_owner(), Some(B));
        let decision = game.observe(Viewer::Seat(B)).unwrap().decision.unwrap();
        let ballot = decision.offers.iter().find(|offer| offer.choices.iter()
            .any(|slot| slot.id == "top_library_excluded_card")).unwrap();
        let excluded = find_ref(&game, A, Zone::Exile, CREATURE_A);
        let other = find_ref(&game, B, Zone::Exile, CREATURE_B);
        let reply = Command { pilot: B, expected_revision: decision.revision, decision_id: decision.id,
            offer_id: ballot.id, selection: Selection { choices: vec![ChoiceInput {
                slot: "top_library_excluded_card".into(), values: vec![
                    ChoiceValue::Target { target: Target::Object { object: excluded } },
                ],
            }] }};
        let mut wrong_actor = reply.clone();
        wrong_actor.pilot = A;
        assert!(game.submit(&wrong_actor).is_err());
        game.submit(&reply).unwrap();
        assert_eq!(game.decision_owner(), Some(A));
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        assert!(!decision.offers.iter().any(|offer|
            matches!(offer.action, Action::Cast { source, .. } if source == excluded)));
        submit_matching(&mut game, |action| matches!(action,
            Action::Cast { source, .. } if *source == other), vec![]);
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        resolve_stack(&mut game);
        find_ref(&game, A, Zone::Exile, CREATURE_A);
        let arrived = find_ref(&game, B, Zone::Battlefield, CREATURE_B);
        assert_eq!(game.trusted_state().object(arrived).unwrap().controller, A);
    }

    #[test]
    fn second_cast_scan_leaves_declined_nonland_and_earlier_land_exiled() {
        use _np_rules_native::game::artifacts::instruction::TopLibraryCast;

        let mut watcher = equipment_def(EQUIPMENT, "Second cast watcher");
        watcher.abilities.truncate(1);
        watcher.subtypes.clear();
        let mut trigger = spell_ability(EQUIPMENT, vec![],
            vec![Operation::CastFromTopLibrary { plan: TopLibraryCast::ExileOwnUntilNonland }]);
        trigger.id = format!("{EQUIPMENT}:second-cast");
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::SpellCastObserved {
            caster: PlayerRelation::Controller, targets_source: false, spell_number: Some(2),
            spell_number_min: None, off_turn: false, caster_not_active_player: false,
            caster_is_active_player: false, own_turn: false,
        }};
        watcher.abilities.push(trigger);
        let mut instant = red_untargeted_instant(0);
        instant.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
        let catalog = fixture_catalog_v6(vec![
            watcher, instant, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            creature_def(CREATURE_A, "First nonland", &[], 2, 2, ManaColor::Red, vec![], vec![]),
            creature_def(CREATURE_B, "Below the scan", &[], 2, 2, ManaColor::Red, vec![], vec![]),
        ]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(EQUIPMENT, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(INSTANT_SPELL, A, Zone::Hand),
            fixture_card(INSTANT_SPELL, A, Zone::Hand),
            fixture_card(CREATURE_B, A, Zone::Library),
            fixture_card(CREATURE_A, A, Zone::Library),
            fixture_card(MOUNTAIN, A, Zone::Library),
        ]);
        fund_red_casts(&mut game, 2);
        cast_red_instant(&mut game);
        assert_eq!(scheduler::stack(game.trusted_state()).len(), 1);
        resolve_stack(&mut game);
        cast_red_instant(&mut game);
        pass_round(&mut game, [A, B]);
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        let hit = find_ref(&game, A, Zone::Exile, CREATURE_A);
        assert!(game.observe(Viewer::Seat(A)).unwrap().decision.unwrap().offers.iter().any(|offer|
            matches!(offer.action, Action::Cast { source, .. } if source == hit)));
        submit_matching(&mut game, |action| *action == Action::Choose, vec![]);
        resolve_stack(&mut game);
        find_ref(&game, A, Zone::Exile, CREATURE_A);
        find_ref(&game, A, Zone::Exile, MOUNTAIN);
        find_ref(&game, A, Zone::Library, CREATURE_B);
    }
