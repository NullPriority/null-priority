    #[test]
    fn private_battlefield_window_commits_chosen_bottom_order_after_restore() {
        use _np_rules_native::game::artifacts::{
            LibraryInstruction, LibraryRestDestination, LibrarySelectionMax, RemainderOrder,
            VariableSelectedDestination, VariableSelectionPolicy,
        };
        use _np_rules_native::game::artifacts::object_predicate::ManaValueFilter;
        use _np_rules_native::game::artifacts::quantity::AmountExpr;
        let mut spell = red_untargeted_instant(0);
        spell.abilities[0].instructions = vec![Operation::Library {
            instruction: LibraryInstruction::VariableSelection {
                look_count: AmountExpr::Fixed(6), minimum: 0, maximum: LibrarySelectionMax::Fixed(2),
                predicate_groups: vec![vec![ObjectPredicate {
                    zones: vec![Zone::Library], types_any: vec![CardType::Creature],
                    mana_value: Some(ManaValueFilter::AtMost(3)), ..Default::default()
                }]],
                selection_policy: VariableSelectionPolicy::UpToMatching,
                selected_destination: VariableSelectedDestination::Battlefield,
                entry_tapped: false, public_reveal: false, selected_reveal: false,
                remainder_destination: LibraryRestDestination::Bottom,
                remainder_order: RemainderOrder::ControllerChosen,
            },
        }];
        let cheap = creature_def(CREATURE_A, "Eligible creature", &[], 2, 2, ManaColor::Red, vec![], vec![]);
        let mut large = creature_def(WATCHER, "Over-limit creature", &[], 5, 5, ManaColor::Red, vec![], vec![]);
        large.mana_cost.as_mut().unwrap().generic = 3;
        let catalog = fixture_catalog_v6(vec![spell, cheap, large, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        for has_match in [true, false] {
            let mut cards = vec![
                fixture_card(INSTANT_SPELL, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(WATCHER, A, Zone::Library),
                fixture_card(MOUNTAIN, A, Zone::Library),
            ];
            if has_match {
                cards.push(fixture_card(CREATURE_A, A, Zone::Library));
            }
            let mut game = game_with(catalog.clone(), cards);
            let big = find_ref(&game, A, Zone::Library, WATCHER);
            let land = find_ref(&game, A, Zone::Library, MOUNTAIN);
            let selected = has_match.then(|| find_ref(&game, A, Zone::Library, CREATURE_A));
            fund_red_casts(&mut game, 1);
            cast_red_instant(&mut game);
            pass_round(&mut game, [A, B]);
            assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
            let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            let offer = decision.offers.iter().find(|offer| offer.action == Action::Choose).unwrap();
            let value = |object| ChoiceValue::Target { target: Target::Object { object } };
            let chosen: Vec<_> = selected.into_iter().map(value).collect();
            let cards = offer.choices.iter().find(|slot| slot.id == "selection_cards").unwrap();
            assert_eq!(cards.options, chosen);
            let order = offer.choices.iter().find(|slot| slot.id == "library_bottom_order").unwrap();
            let reply = |bottom: Vec<_>| Command {
                pilot: A, decision_id: decision.id, expected_revision: decision.revision, offer_id: offer.id,
                selection: Selection { choices: vec![
                    ChoiceInput { slot: order.id.clone(), values: bottom },
                    ChoiceInput { slot: cards.id.clone(), values: chosen.clone() },
                ] },
            };
            let library_before = game.trusted_state().objects_in(A, Zone::Library).to_vec();
            assert!(game.submit(&reply(vec![value(land), value(land)])).is_err());
            assert_eq!(game.trusted_state().objects_in(A, Zone::Library), library_before);
            game.submit(&reply(vec![value(land), value(big)])).unwrap();
            assert_eq!(game.trusted_state().objects_in(A, Zone::Library), [land.id, big.id]);
            if let Some(selected) = selected {
                assert_eq!(find_ref(&game, A, Zone::Battlefield, CREATURE_A).id, selected.id);
            }
            Game::restore(catalog.clone(), game.snapshot()).unwrap();
        }
    }

    #[test]
    fn creature_library_window_checks_controllers_land_count_and_reveals_selection() {
        use _np_rules_native::game::artifacts::{
            LibraryInstruction, LibraryRestDestination, LibrarySelectionMax, RemainderOrder,
            VariableSelectedDestination, VariableSelectionPolicy,
        };
        use _np_rules_native::game::artifacts::quantity::AmountExpr;
        let mut device = equipment_def(EQUIPMENT, "Library window activation");
        let activation = device.abilities.last_mut().unwrap();
        let AbilityKind::Activated { activation: spec } = &mut activation.kind else { unreachable!() };
        spec.cost.tap_source = true;
        activation.targets.clear();
        activation.instructions = vec![Operation::Library {
            instruction: LibraryInstruction::VariableSelection {
                look_count: AmountExpr::Fixed(6), minimum: 0, maximum: LibrarySelectionMax::Fixed(1),
                predicate_groups: vec![vec![ObjectPredicate {
                    zones: vec![Zone::Library], types_any: vec![CardType::Creature], ..Default::default()
                }]],
                selection_policy: VariableSelectionPolicy::UpToMatchingControlledLands,
                selected_destination: VariableSelectedDestination::Battlefield,
                entry_tapped: false, public_reveal: false, selected_reveal: true,
                remainder_destination: LibraryRestDestination::Bottom, remainder_order: RemainderOrder::Random,
            },
        }];
        device.subtypes.clear();
        let small = creature_def(CREATURE_A, "At the bound", &[], 1, 1, ManaColor::Red, vec![], vec![]);
        let mut large = creature_def(WATCHER, "Above the bound", &[], 2, 2, ManaColor::Red, vec![], vec![]);
        large.mana_cost.as_mut().unwrap().generic = 1;
        let catalog = fixture_catalog_v6(vec![device, small, large, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(EQUIPMENT, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, B, Zone::Battlefield),
            fixture_card(CREATURE_A, A, Zone::Library),
            fixture_card(WATCHER, A, Zone::Library),
        ]);
        let device = find_ref(&game, A, Zone::Battlefield, EQUIPMENT);
        let cheap = find_ref(&game, A, Zone::Library, CREATURE_A);
        let expensive = find_ref(&game, A, Zone::Library, WATCHER);
        fund_red_casts(&mut game, 1);
        submit_matching(&mut game, |action| matches!(action, Action::Activate { source, .. } if *source == device), vec![]);
        assert!(game.trusted_state().object(device).unwrap().tapped);
        pass_round(&mut game, [A, B]);
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let offer = decision.offers.iter().find(|offer| offer.action == Action::Choose).unwrap();
        let value = |object| ChoiceValue::Target { target: Target::Object { object } };
        assert_eq!(offer.choices[0].options, [value(cheap)]);
        let choose = |object| Command {
            pilot: A, expected_revision: decision.revision, decision_id: decision.id, offer_id: offer.id,
            selection: Selection { choices: vec![
                ChoiceInput { slot: "selection_cards".into(), values: vec![value(object)] },
            ] },
        };
        assert!(game.submit(&choose(expensive)).is_err());
        let applied = game.submit(&choose(cheap)).unwrap();
        assert!(applied.events.iter().any(|event| matches!(&event.kind,
            EventKind::SelectedLibraryRevealed { owner, contents }
                if *owner == A && contents.len() == 1 && contents[0].object == cheap)));
        assert_eq!(find_ref(&game, A, Zone::Battlefield, CREATURE_A).id, cheap.id);
        assert_eq!(find_ref(&game, A, Zone::Library, WATCHER), expensive);
    }

    #[test]
    fn fixed_library_entry_counters_use_selected_prior_mana_value_after_restore() {
        use _np_rules_native::game::artifacts::{
            LibraryInstruction, LibraryRestDestination, LibrarySelectionMax, RemainderOrder,
            VariableSelectedDestination, VariableSelectionPolicy,
        };
        use _np_rules_native::game::artifacts::quantity::AmountExpr;
        let mut spell = red_untargeted_instant(0);
        spell.abilities[0].instructions = vec![Operation::Library {
            instruction: LibraryInstruction::VariableSelection {
                look_count: AmountExpr::Fixed(7), minimum: 0, maximum: LibrarySelectionMax::Fixed(1),
                predicate_groups: vec![vec![ObjectPredicate {
                    zones: vec![Zone::Library], types_any: vec![CardType::Creature], ..Default::default()
                }]],
                selection_policy: VariableSelectionPolicy::UpToMatchingWithEntryCounters {
                    mana_value_max: 3, count: 3,
                },
                selected_destination: VariableSelectedDestination::Battlefield,
                entry_tapped: false, public_reveal: false, selected_reveal: false,
                remainder_destination: LibraryRestDestination::Bottom, remainder_order: RemainderOrder::Random,
            },
        }];
        let mut cheap = creature_def(CREATURE_A, "At the threshold", &[], 2, 2, ManaColor::Green, vec![], vec![]);
        cheap.mana_cost.as_mut().unwrap().generic = 2;
        let mut large = creature_def(CREATURE_B, "Above the threshold", &[], 3, 3, ManaColor::Green, vec![], vec![]);
        large.mana_cost.as_mut().unwrap().generic = 3;
        let catalog = fixture_catalog_v6(vec![spell, cheap, large, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        for (definition, counters) in [(CREATURE_A, 3), (CREATURE_B, 0)] {
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(INSTANT_SPELL, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Library),
                fixture_card(CREATURE_A, A, Zone::Library),
                fixture_card(CREATURE_B, A, Zone::Library),
            ]);
            let selected = find_ref(&game, A, Zone::Library, definition);
            let land = find_ref(&game, A, Zone::Library, MOUNTAIN);
            fund_red_casts(&mut game, 1);
            cast_red_instant(&mut game);
            pass_round(&mut game, [A, B]);
            let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            let offer = decision.offers.iter().find(|offer| offer.action == Action::Choose).unwrap();
            let select = |object| Command {
                pilot: A, expected_revision: decision.revision, decision_id: decision.id, offer_id: offer.id,
                selection: Selection { choices: vec![
                    ChoiceInput { slot: "selection_cards".into(), values: vec![
                        ChoiceValue::Target { target: Target::Object { object } },
                    ] },
                ] },
            };
            assert!(game.submit(&select(land)).is_err());
            game.submit(&select(selected)).unwrap();
            let arrived = find_ref(&game, A, Zone::Battlefield, definition);
            assert_eq!(arrived.id, selected.id);
            assert_eq!(game.trusted_state().counter_count(arrived, "+1/+1").unwrap(), counters);
            Game::restore(catalog.clone(), game.snapshot()).unwrap();
        }
    }

    #[test]
    fn private_land_or_both_faces_window_excludes_single_faced_nonlands() {
        use _np_rules_native::game::artifacts::{
            CardFaceDefinition, CardLayout, LibraryInstruction, LibraryRestDestination,
            LibrarySelectionMax, RemainderOrder, VariableSelectedDestination, VariableSelectionPolicy,
        };
        use _np_rules_native::game::artifacts::quantity::AmountExpr;
        let mut trigger = spell_ability(WATCHER, vec![], vec![Operation::Library {
            instruction: LibraryInstruction::VariableSelection {
                look_count: AmountExpr::Fixed(5), minimum: 0, maximum: LibrarySelectionMax::Fixed(1),
                predicate_groups: vec![vec![ObjectPredicate {
                    zones: vec![Zone::Library], types_any: vec![CardType::Land], ..Default::default()
                }]],
                selection_policy: VariableSelectionPolicy::UpToMatchingOrDoubleFaced,
                selected_destination: VariableSelectedDestination::Hand,
                entry_tapped: false, public_reveal: false, selected_reveal: true,
                remainder_destination: LibraryRestDestination::Bottom, remainder_order: RemainderOrder::Random,
            },
        }]);
        trigger.id = format!("{WATCHER}:entry");
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        let source = creature_def(WATCHER, "Window entrant", &[], 1, 1, ManaColor::Red, vec![], vec![trigger]);
        let mut dual = creature_def(CREATURE_A, "Modal front", &[], 2, 2, ManaColor::Red, vec![], vec![]);
        let mut back_spell = spell_ability(CREATURE_A, vec![], vec![]);
        back_spell.id = format!("{CREATURE_A}:spell:back");
        dual.layout = CardLayout::ModalDfc;
        dual.secondary_face = Some(CardFaceDefinition {
            face_id: "back".into(), name: "Modal back".into(), card_types: vec![CardType::Creature],
            legendary: false, basic: false, snow: false, world: false, subtypes: vec![],
            power: Some(2), toughness: Some(2), loyalty: None, defense: None, keywords: vec![],
            colors: vec![ManaColor::Red], mana_cost: dual.mana_cost, aura_enchant: None,
            saga_final_chapter: None, abilities: vec![back_spell],
        });
        let single = creature_def(CREATURE_B, "Single-faced creature", &[], 1, 1, ManaColor::Red, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![source, dual, single, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(WATCHER, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Library),
            fixture_card(CREATURE_A, A, Zone::Library),
            fixture_card(CREATURE_B, A, Zone::Library),
        ]);
        let source = find_ref(&game, A, Zone::Hand, WATCHER);
        let dual = find_ref(&game, A, Zone::Library, CREATURE_A);
        let single = find_ref(&game, A, Zone::Library, CREATURE_B);
        let land = find_ref(&game, A, Zone::Library, MOUNTAIN);
        fund_red_casts(&mut game, 1);
        submit_matching(&mut game, |action| matches!(action, Action::Cast { source: selected, .. } if *selected == source), vec![]);
        pass_round(&mut game, [A, B]);
        pass_round(&mut game, [A, B]);
        assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let offer = decision.offers.iter().find(|offer| offer.action == Action::Choose).unwrap();
        let value = |object| ChoiceValue::Target { target: Target::Object { object } };
        assert!(offer.choices[0].options.contains(&value(dual)));
        assert!(offer.choices[0].options.contains(&value(land)));
        assert!(!offer.choices[0].options.contains(&value(single)));
        let rejected = Command {
            pilot:A,expected_revision:decision.revision,decision_id:decision.id,offer_id:offer.id,
            selection:Selection {choices:vec![ChoiceInput {slot:"selection_cards".into(),values:vec![value(single)]}]},
        };
        let before=game.snapshot();
        assert_eq!(game.submit(&rejected).unwrap_err().code,_np_rules_native::game::wire::ErrorCode::InvalidSelection);
        assert_eq!(game.snapshot(),before);
        let result = submit_matching(&mut game, |action| *action == Action::Choose, vec![
            ChoiceInput { slot: "selection_cards".into(), values: vec![value(dual)] },
        ]);
        assert!(result.events.iter().any(|event| matches!(&event.kind,
            EventKind::SelectedLibraryRevealed { owner, contents }
                if *owner == A && contents.len() == 1 && contents[0].object == dual)));
        assert_eq!(find_ref(&game, A, Zone::Hand, CREATURE_A).id, dual.id);
    }

    #[test]
    fn graveyard_library_search_copies_only_its_committed_model_after_restore() {
        use _np_rules_native::game::artifacts::{LibraryInstruction, LibrarySearchRule};
        let mut device = equipment_def(EQUIPMENT, "Search copy source");
        let ability = device.abilities.last_mut().unwrap();
        ability.id = format!("{EQUIPMENT}:activated:search-copy");
        let AbilityKind::Activated { activation } = &mut ability.kind else { unreachable!() };
        activation.timing = ActivationTiming::Priority;
        ability.targets.clear();
        ability.instructions = vec![Operation::Library { instruction: LibraryInstruction::Selection {
            selection: LibrarySearchRule::PermanentSubtypeToGraveyardThenSourceCopies { subtype: "dragon".into() }
                .selection(),
        }}];
        device.subtypes.clear();
        let mut dragon = creature_def(CREATURE_A, "Search model", &["dragon"], 5, 4, ManaColor::Red, vec![], vec![]);
        dragon.keywords.push(Keyword::Flying);
        let other = creature_def(CREATURE_B, "Nonmatching creature", &[], 1, 1, ManaColor::Red, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![device, dragon, other, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(EQUIPMENT, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(CREATURE_A, A, Zone::Library),
            fixture_card(CREATURE_B, A, Zone::Library),
        ]);
        let source = find_ref(&game, A, Zone::Battlefield, EQUIPMENT);
        let model = find_ref(&game, A, Zone::Library, CREATURE_A);
        let other = find_ref(&game, A, Zone::Library, CREATURE_B);
        fund_red_casts(&mut game, 1);
        submit_matching(&mut game, |action| matches!(action, Action::Activate { source: selected, .. }
            if *selected == source), vec![]);
        pass_round(&mut game, [A, B]);
        let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let offer = decision.offers.iter().find(|offer| offer.action == Action::Choose).unwrap();
        let select = |object| Command {
            pilot: A, expected_revision: decision.revision, decision_id: decision.id, offer_id: offer.id,
            selection: Selection { choices: vec![ChoiceInput { slot: "selection_cards".into(),
                values: vec![ChoiceValue::Target { target: Target::Object { object } }] }] },
        };
        let before = game.snapshot();
        assert!(game.submit(&select(other)).is_err());
        assert_eq!(game.snapshot(), before);
        game.submit(&select(model)).unwrap();
        assert_eq!(find_ref(&game, A, Zone::Graveyard, CREATURE_A).id, model.id);
        let game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        let copied = _np_rules_native::game::layers::current_characteristics(game.trusted_state(), &catalog, source)
            .unwrap().unwrap();
        assert_eq!((copied.name.as_str(), copied.power, copied.toughness), ("Search model", Some(5), Some(4)));
        assert!(copied.keywords.contains(&Keyword::Flying));
    }

    #[test]
    fn opponent_cast_top_reveal_requires_creature_entry_and_keeps_or_bottoms_noncreature() {
        use _np_rules_native::game::artifacts::LibraryInstruction;
        let mut trigger = spell_ability(WATCHER, vec![], vec![Operation::Library {
            instruction: LibraryInstruction::RevealCreatureOtherwiseMayBottom,
        }]);
        trigger.id = format!("{WATCHER}:cast-reveal");
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield, timing: Timing::opponent_casts_a_spell(),
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }) };
        let watcher = creature_def(WATCHER, "Opponent cast observer", &[], 1, 1, ManaColor::Green, vec![], vec![trigger]);
        let creature = creature_def(CREATURE_A, "Revealed creature", &[], 2, 2, ManaColor::Red, vec![], vec![]);
        let mut instant = red_untargeted_instant(0);
        instant.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
        let catalog = fixture_catalog_v6(vec![watcher, creature, instant, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        for row in [None, Some(false), Some(true)] {
            let top_definition = if row.is_none() { CREATURE_A } else { MOUNTAIN };
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(WATCHER, A, Zone::Battlefield), fixture_card(INSTANT_SPELL, B, Zone::Hand),
                fixture_card(INSTANT_SPELL, A, Zone::Hand), fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, B, Zone::Battlefield), fixture_card(INSTANT_SPELL, A, Zone::Library),
                fixture_card(top_definition, A, Zone::Library),
            ]);
            // Use the actual top for the expected branch. Reorder only through game rules.
            let top = game.trusted_state().top_of_library(A).unwrap();
            assert_eq!(game.trusted_state().object(top).unwrap().definition, top_definition);
            fund_red_casts(&mut game, 1);
            cast_red_instant(&mut game);
            let own_cast = pass_round(&mut game, [A, B]);
            assert!(scheduler::stack(game.trusted_state()).is_empty());
            assert!(!own_cast.events.iter().any(|event|
                matches!(event.kind, EventKind::LibraryTopRevealed { .. })));

            pass(&mut game);
            let land = find_ref(&game, B, Zone::Battlefield, MOUNTAIN);
            submit_matching(&mut game, |action| matches!(action, Action::Activate { source, .. } if *source == land), vec![]);
            submit_matching(&mut game, |action| matches!(action, Action::Cast { .. }), vec![]);
            pass(&mut game);
            let reveal = pass(&mut game);
            assert!(reveal.events.iter().any(|event| matches!(event.kind, EventKind::LibraryTopRevealed {
                owner: A, object, ..
            } if object == top)));
            let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            if let Some(bottom) = row {
                let mut choices = vec![ChoiceInput {
                    slot: if bottom { "scry_bottom".into() } else { "scry_top".into() },
                    values: vec![ChoiceValue::Target { target: Target::Object { object: top } }],
                }];
                let transition = submit_matching(&mut game, |action| *action == Action::Choose, std::mem::take(&mut choices));
                assert!(!transition.events.iter().any(|event|
                    matches!(event.kind, EventKind::LibraryAction { .. })));
                assert_eq!(game.trusted_state().top_of_library(A) == Some(top), !bottom);
                let retained = game.trusted_state().card(top.id).unwrap();
                assert_eq!(retained.zone, Zone::Library);
                if bottom {
                    assert_eq!(game.trusted_state().objects_in(A, Zone::Library).first(), Some(&top.id));
                    assert!(game.trusted_state().object(top).is_err());
                } else {
                    assert_eq!(retained.reference(), top);
                }
            } else {
                assert_eq!(find_ref(&game, A, Zone::Battlefield, CREATURE_A).id, top.id);
            }
        }
    }

    #[test]
    fn private_creature_window_reuses_the_sources_committed_entry_type_after_restore() {
        use _np_rules_native::game::artifacts::{
            EntryRule, LibraryInstruction, LibraryRestDestination, LibrarySelectionMax, RemainderOrder,
            VariableSelectedDestination, VariableSelectionPolicy,
        };
        use _np_rules_native::game::artifacts::quantity::AmountExpr;
        let mut device = equipment_def(EQUIPMENT, "Designation window");
        device.subtypes.clear();
        let mut designation = spell_ability(EQUIPMENT, vec![], vec![]);
        designation.id = format!("{EQUIPMENT}:entry-type");
        designation.kind = AbilityKind::Entry { rule: EntryRule::ChooseCreatureType {
            options: vec!["elf".into(), "goblin".into()], counter_per_controlled: None,
        }};
        let activation = device.abilities.last_mut().unwrap();
        activation.id = format!("{EQUIPMENT}:chosen-window");
        activation.targets.clear();
        activation.instructions = vec![Operation::Library { instruction: LibraryInstruction::VariableSelection {
            look_count: AmountExpr::Fixed(3), minimum: 0, maximum: LibrarySelectionMax::Fixed(1),
            predicate_groups: vec![vec![ObjectPredicate {
                zones: vec![Zone::Library], types_all: vec![CardType::Creature], ..Default::default()
            }]],
            selection_policy: VariableSelectionPolicy::UpToSourceChosenCreatureType { keep_remainder_top: false },
            selected_destination: VariableSelectedDestination::Hand, entry_tapped: false,
            public_reveal: false, selected_reveal: true, remainder_destination: LibraryRestDestination::Bottom,
            remainder_order: RemainderOrder::Random,
        }}];
        device.abilities.push(designation);
        let elf = creature_def(CREATURE_A, "Elf candidate", &["elf"], 2, 2, ManaColor::Green, vec![], vec![]);
        let goblin = creature_def(CREATURE_B, "Goblin candidate", &["goblin"], 2, 2, ManaColor::Red, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![device, elf, goblin, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(EQUIPMENT, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(CREATURE_A, A, Zone::Library), fixture_card(CREATURE_B, A, Zone::Library),
        ]);
        fund_red_casts(&mut game, 2);
        submit_matching(&mut game, |action| matches!(action, Action::Cast { .. }), vec![]);
        pass_round(&mut game, [A, B]);
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let designation = decision.offers.iter().flat_map(|offer| &offer.choices)
            .find(|slot| slot.id == "entry_creature_type").unwrap();
        let elf = designation.options.iter().find(|option|
            matches!(option, ChoiceValue::Option { id } if id.eq_ignore_ascii_case("elf"))).unwrap().clone();
        submit_matching(&mut game, |action| *action == Action::Choose, vec![
            ChoiceInput { slot: designation.id.clone(), values: vec![elf] },
        ]);
        let device = find_ref(&game, A, Zone::Battlefield, EQUIPMENT);
        assert!(game.trusted_state().chosen_creature_type(device).is_some_and(|chosen| chosen.eq_ignore_ascii_case("elf")));
        submit_matching(&mut game, |action| matches!(action, Action::Activate { source, .. } if *source == device), vec![]);
        pass_round(&mut game, [A, B]);
        assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        let elf = find_ref(&game, A, Zone::Library, CREATURE_A);
        let goblin = find_ref(&game, A, Zone::Library, CREATURE_B);
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let slot = decision.offers.iter().flat_map(|offer| &offer.choices)
            .find(|slot| slot.id == "selection_cards").unwrap();
        let value = |object| ChoiceValue::Target { target: Target::Object { object } };
        assert_eq!(slot.options, [value(elf)]);
        submit_matching(&mut game, |action| *action == Action::Choose, vec![
            ChoiceInput { slot: slot.id.clone(), values: vec![value(elf)] },
        ]);
        assert_eq!(find_ref(&game, A, Zone::Hand, CREATURE_A).id, elf.id);
        assert_eq!(find_ref(&game, A, Zone::Library, CREATURE_B), goblin);
    }

    #[test]
    fn public_random_creature_window_uses_the_same_eligible_draw_after_restore() {
        use _np_rules_native::game::artifacts::{
            LibraryInstruction, LibraryRestDestination, LibrarySelectionMax, RemainderOrder,
            VariableSelectedDestination, VariableSelectionPolicy,
        };
        use _np_rules_native::game::artifacts::quantity::AmountExpr;
        let mut device = equipment_def(EQUIPMENT, "Random creature window");
        let mut trigger = spell_ability(EQUIPMENT, vec![], vec![
            Operation::Library { instruction: LibraryInstruction::VariableSelection {
                look_count: AmountExpr::Fixed(13), minimum: 1, maximum: LibrarySelectionMax::Fixed(1),
                predicate_groups: vec![vec![ObjectPredicate {
                    zones: vec![Zone::Library], types_any: vec![CardType::Creature], ..Default::default()
                }]],
                selection_policy: VariableSelectionPolicy::RandomMatching,
                selected_destination: VariableSelectedDestination::Battlefield,
                entry_tapped: false, public_reveal: true, selected_reveal: false,
                remainder_destination: LibraryRestDestination::Bottom, remainder_order: RemainderOrder::Random,
            }},
        ]);
        trigger.id = format!("{EQUIPMENT}:graveyard-window");
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone { transition: ZoneTiming::PutIntoGraveyard, subject: SubjectRelation::Source,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                token: None, mana_value_at_most: None, equipped: None },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }) };
        device.abilities.push(trigger);
        let mut destruction = red_untargeted_instant(0);
        destruction.abilities[0].targets = vec![TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Artifact], ..Default::default()
        }}];
        destruction.abilities[0].instructions = vec![Operation::Destroy { target: 0 }];
        let one = creature_def(CREATURE_A, "One eligible creature", &[], 2, 2, ManaColor::Red, vec![], vec![]);
        let two = creature_def(CREATURE_B, "Another eligible creature", &[], 2, 2, ManaColor::Red, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![device, destruction, one, two, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        for has_matches in [false, true] {
            let mut setup = vec![
                fixture_card(EQUIPMENT, A, Zone::Battlefield),
                fixture_card(INSTANT_SPELL, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Library),
            ];
            if has_matches {
                setup.extend([fixture_card(CREATURE_A, A, Zone::Library), fixture_card(CREATURE_B, A, Zone::Library)]);
            }
            let mut game = game_with(catalog.clone(), setup);
            let device = find_ref(&game, A, Zone::Battlefield, EQUIPMENT);
            let land = find_ref(&game, A, Zone::Library, MOUNTAIN);
            fund_red_casts(&mut game, 1);
            submit_matching(&mut game, |action| matches!(action, Action::Cast { .. }), vec![
                ChoiceInput { slot: "target_0".into(), values: vec![
                    ChoiceValue::Target { target: Target::Object { object: device } },
                ] },
            ]);
            pass_round(&mut game, [A, B]);
            let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            let result = pass_round(&mut game, [A, B]);
            let replay = pass_round(&mut restored, [A, B]);
            assert_eq!(result.events, replay.events);
            assert_eq!(game.snapshot(), restored.snapshot());
            assert!(scheduler::stack(game.trusted_state()).is_empty());
            assert_eq!(game.trusted_state().object(land).unwrap().zone, Zone::Library);
            assert_eq!(game.trusted_state().battlefield().filter(|card| {
                card.definition == CREATURE_A || card.definition == CREATURE_B
            }).count(), usize::from(has_matches));
        }
    }

    #[test]
    fn revealed_loyalty_window_rewards_only_committed_graveyard_remainder_after_restore() {
        use _np_rules_native::game::artifacts::{
            CounterKind, EntryRule, LibraryInstruction, ManaColorDomain, ManaOutput, TokenDefinition,
        };
        use _np_rules_native::game::artifacts::entry::IntrinsicCounterType;
        let mut walker = equipment_def(EQUIPMENT, "Loyalty window fixture");
        walker.card_types = vec![CardType::Planeswalker];
        walker.subtypes.clear();
        let parent = format!("{EQUIPMENT}:loyalty-window");
        let treasure_id = format!("token:{parent}:0");
        let activation = walker.abilities.last_mut().unwrap();
        activation.id = parent.clone();
        activation.targets.clear();
        let AbilityKind::Activated { activation: spec } = &mut activation.kind else { unreachable!() };
        spec.cost.mana.generic = 0;
        spec.cost.loyalty_delta = Some(-3);
        activation.instructions = vec![Operation::Library {
            instruction: LibraryInstruction::RevealedLegendaryWindowWithGraveyardTreasure {
                look_count: 4, treasure_token: treasure_id.clone(),
            },
        }];
        let mut loyalty = spell_ability(EQUIPMENT, vec![], vec![]);
        loyalty.id = format!("{EQUIPMENT}:loyalty-entry");
        loyalty.kind = AbilityKind::Entry { rule: EntryRule::IntrinsicCounter {
            counter: CounterKind::Loyalty, amount: 5, required_type: Some(IntrinsicCounterType::Planeswalker),
        }};
        walker.abilities.push(loyalty);
        let mut treasure_mana = equipment_def(EQUIPMENT, "Treasure template").abilities.pop().unwrap();
        treasure_mana.id = format!("{treasure_id}:mana:0");
        treasure_mana.targets.clear();
        treasure_mana.instructions.clear();
        let AbilityKind::Activated { activation: spec } = &mut treasure_mana.kind else { unreachable!() };
        spec.timing = ActivationTiming::Priority;
        spec.cost.mana.generic = 0;
        spec.cost.tap_source = true;
        spec.cost.sacrifice_source = true;
        spec.result = ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(vec![
            ManaColor::White, ManaColor::Blue, ManaColor::Black, ManaColor::Red, ManaColor::Green,
        ])));
        let mut token = TokenDefinition {
            id: treasure_id.clone(), parent_card: EQUIPMENT.into(), parent_ability: parent,
            instruction_path: None, definition_sha256: String::new(), name: "Treasure Token".into(),
            card_types: vec![CardType::Artifact], subtypes: vec!["treasure".into()],
            colors: vec![], power: None, toughness: None, keywords: vec![],
            abilities: vec![treasure_mana], legendary: false,
        };
        token.definition_sha256 = canonical_sha256(&serde_json::to_value(&token).unwrap(), "definition_sha256");
        let mut legend = creature_def(CREATURE_A, "Legend candidate", &[], 2, 2, ManaColor::Red, vec![], vec![]);
        legend.legendary = true;
        let ordinary = creature_def(CREATURE_B, "Remainder candidate", &[], 2, 2, ManaColor::Green, vec![], vec![]);
        let catalog = fixture_catalog_v6_with_tokens(vec![walker, legend, ordinary,
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)], vec![token]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(EQUIPMENT, A, Zone::Hand), fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(CREATURE_A, A, Zone::Library), fixture_card(CREATURE_B, A, Zone::Library),
            fixture_card(MOUNTAIN, A, Zone::Library),
        ]);
        fund_red_casts(&mut game, 1);
        submit_matching(&mut game, |action| matches!(action, Action::Cast { .. }), vec![]);
        resolve_stack(&mut game);
        let source = find_ref(&game, A, Zone::Battlefield, EQUIPMENT);
        let kept = find_ref(&game, A, Zone::Library, CREATURE_A);
        let discarded = find_ref(&game, A, Zone::Library, CREATURE_B);
        let land = find_ref(&game, A, Zone::Library, MOUNTAIN);
        submit_matching(&mut game, |action| matches!(action, Action::Activate { source: current, .. }
            if *current == source), vec![]);
        assert_eq!(game.trusted_state().counter_count(source, "loyalty").unwrap(), 2);
        pass_round(&mut game, [A, B]);
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        let value = |object| ChoiceValue::Target { target: Target::Object { object } };
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let offer = decision.offers.iter().find(|offer| offer.action == Action::Choose).unwrap();
        let reply = |choices| Command { pilot: A, expected_revision: decision.revision,
            decision_id: decision.id, offer_id: offer.id, selection: Selection { choices } };
        let hand = ChoiceInput { slot: "selection_cards".into(), values: vec![value(kept)] };
        let order = |first, second| ChoiceInput { slot: "library_graveyard_order".into(),
            values: vec![value(first), value(second)] };
        assert!(game.submit(&reply(vec![hand.clone(), order(kept, land)])).is_err());
        game.submit(&reply(vec![hand, order(land, discarded)])).unwrap();
        assert_eq!(find_ref(&game, A, Zone::Hand, CREATURE_A).id, kept.id);
        assert_eq!(game.trusted_state().objects_in(A, Zone::Graveyard), [land.id, discarded.id]);
        assert_eq!(game.trusted_state().battlefield().filter(|card| card.definition == treasure_id).count(), 2);
    }

    #[test]
    fn saddled_reveal_redirects_life_loss_only_after_paid_saddle_and_restore() {
        use _np_rules_native::game::artifacts::{ActivationRequirements, LibraryInstruction};
        use _np_rules_native::game::artifacts::RevealedTopLife;
        let mut saddle = spell_ability(WATCHER, vec![], vec![Operation::BecomeSaddled]);
        saddle.id = format!("{WATCHER}:saddle");
        saddle.kind = AbilityKind::Activated { activation: ActivationSpec {
            access: ActivationAccess::BattlefieldController, timing: ActivationTiming::Sorcery,
            cost: ActivationCost {
                mana: ManaCost { generic: 0, colored: [0; 6] },
                tap_source: false, untap_source: false, sacrifice_source: false,
                exile_source: false, discard_source: false, life_payment: 0, loyalty_delta: None,
                energy_payment: 0, crew_power: None, selected_cost: None, station: None,
            },
            result: ActivationResult::Stack, spend_restriction: None,
            requirements: ActivationRequirements { saddle_threshold: Some(3), ..Default::default() },
        }};
        let mut reveal = spell_ability(WATCHER, vec![], vec![Operation::Library {
            instruction: LibraryInstruction::RevealTopToHandLife {
                result: RevealedTopLife::SaddledOpponentsOtherwiseControllerLoses,
            },
        }]);
        reveal.id = format!("{WATCHER}:attack");
        reveal.kind = AbilityKind::Triggered { event: TriggerEvent::SelfAttacked };
        let mount = creature_def(WATCHER, "Saddle life fixture", &["mount"], 2, 2, ManaColor::Black,
            vec![], vec![saddle, reveal]);
        let helper = creature_def(CREATURE_A, "Saddle helper", &[], 3, 3, ManaColor::White, vec![], vec![]);
        let top = creature_def(CREATURE_B, "Library creature", &[], 1, 1, ManaColor::Red, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![mount, helper, top]);
        for paid in [false, true] {
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(WATCHER, A, Zone::Battlefield), fixture_card(CREATURE_A, A, Zone::Battlefield),
                fixture_card(CREATURE_B, A, Zone::Library),
            ]);
            let mount = find_ref(&game, A, Zone::Battlefield, WATCHER);
            let helper = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
            let top = find_ref(&game, A, Zone::Library, CREATURE_B);
            if paid {
                submit_matching(&mut game, |action| matches!(action, Action::Activate { source, .. } if *source == mount), vec![
                    ChoiceInput { slot: "saddle_tap".into(), values: vec![ChoiceValue::CostObject { object: helper }] },
                ]);
                resolve_stack(&mut game);
                assert!(game.trusted_state().object(helper).unwrap().tapped);
            }
            assert_eq!(game.trusted_state().is_saddled(mount), paid);
            for _ in 0..12 {
                if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break; }
                pass_round(&mut game, [A, B]);
            }
            submit_matching(&mut game, |action| *action == Action::DeclareAttackers, vec![
                ChoiceInput { slot: declaration_slot_id(mount), values: vec![
                    ChoiceValue::Target { target: Target::Player { seat: B } },
                ] },
            ]);
            let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            resolve_stack(&mut game);
            assert_eq!(find_ref(&game, A, Zone::Hand, CREATURE_B).id, top.id);
            assert_eq!(game.trusted_state().player(A).unwrap().life, if paid { 40 } else { 39 });
            assert_eq!(game.trusted_state().player(B).unwrap().life, if paid { 39 } else { 40 });
        }
    }
