    fn advance_to_next_upkeep_trigger(game: &mut Game, active: SeatId) {
        let initial = scheduler::turn(game.trusted_state());
        assert_eq!(initial.step, Step::PrecombatMain);
        assert_ne!(initial.active, active);
        for _ in 0..32 {
            let turn = scheduler::turn(game.trusted_state());
            if turn.step == Step::Upkeep && turn.active == active {
                assert_eq!(turn.number, 2);
                assert_eq!(scheduler::stack(game.trusted_state()).len(), 1);
                return;
            }
            submit_matching(game, |action| matches!(
                action, Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers
            ), vec![]);
        }
        panic!("next upkeep did not reach its scheduled trigger");
    }

    #[test]
    fn upkeep_sacrifice_reads_committed_toughness_after_choice_restore() {
        use _np_rules_native::game::artifacts::{ApnapAction, ApnapSelection, ApnapZone, RecipientRef};
        use _np_rules_native::game::artifacts::trigger::PlayerRelation;
        use _np_rules_native::game::events::StepPlayer;

        let watcher = creature_def(WATCHER, "Maintenance source", &[], 1, 1, ManaColor::Black, vec![],
            vec![triggered_ability(WATCHER, "upkeep_sacrifice", Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step { step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Controller),
                    only_first_postcombat_main: false },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }, vec![Operation::ChooseCardsApnap { selection: ApnapSelection {
                players: RecipientRef::Controller, zone: ApnapZone::Battlefield,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature], ..Default::default() },
                count: 1, count_expr: None, minimum: None, alternative_discard: None, hidden: false,
                action: ApnapAction::SacrificeForLife { target_gains: false, opponent_only: false },
            }}])]);
        let victim = creature_def(CREATURE_A, "Tough creature", &[], 2, 5, ManaColor::White, vec![], vec![]);
        let opposing = creature_def(CREATURE_B, "Opposing creature", &[], 4, 7, ManaColor::Red, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![watcher, victim, opposing,
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        let mut game = Game::from_checked_fixture(catalog.clone(), Fixture {
            game_id: "upkeep-sacrifice-committed-toughness".into(), seed: 125, first_player: B,
            config: GameConfig::default(), players: ["A", "B"].into_iter()
                .map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: vec![fixture_card(WATCHER, A, Zone::Battlefield),
                fixture_card(CREATURE_A, A, Zone::Battlefield), fixture_card(CREATURE_B, B, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Library)],
        }).unwrap();
        let source = find_ref(&game, A, Zone::Battlefield, WATCHER);
        let chosen = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
        let other = find_ref(&game, B, Zone::Battlefield, CREATURE_B);
        advance_to_next_upkeep_trigger(&mut game, A);
        pass_round(&mut game, [A, B]);
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        assert_eq!(game.decision_owner(), Some(A));
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let offer = decision.offers.iter().find(|offer| offer.action == Action::Choose).unwrap();
        let object = |object| ChoiceValue::Target { target: Target::Object { object } };
        let slot = offer.choices.iter().find(|slot| slot.options.contains(&object(chosen))).unwrap();
        assert!(slot.options.contains(&object(source)));
        assert!(!slot.options.contains(&object(other)));
        let receipt = submit_matching(&mut game, |action| *action == Action::Choose,
            vec![ChoiceInput { slot: slot.id.clone(), values: vec![object(chosen)] }]);
        assert!(receipt.events.iter().any(|event| matches!(&event.kind,
            EventKind::ZoneChanged { from: Some(object), details: Some(details), .. }
                if *object == chosen && details.sacrificed)));
        assert_eq!(game.trusted_state().player(A).unwrap().life, 45);
        assert_eq!(find_ref(&game, A, Zone::Graveyard, CREATURE_A).id, chosen.id);
        assert_eq!(game.trusted_state().object(other).unwrap().zone, Zone::Battlefield);
    }

    #[test]
    fn scheduled_upkeep_offer_charges_only_the_active_player_or_returns_their_permanent() {
        use _np_rules_native::game::artifacts::{ApnapAction, ApnapSelection, ApnapZone, RecipientRef};
        use _np_rules_native::game::artifacts::instruction::OptionalPaymentCost;
        use _np_rules_native::game::artifacts::trigger::PlayerRelation;
        use _np_rules_native::game::events::StepPlayer;

        let watcher = creature_def(WATCHER, "Maintenance observer", &[], 1, 1, ManaColor::Black, vec![],
            vec![triggered_ability(WATCHER, "upkeep_offer", Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step { step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Any),
                    only_first_postcombat_main: false },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }, vec![Operation::OfferOptionalPayment {
                payer: RecipientRef::ContextPlayer, cost: OptionalPaymentCost::PayLife { amount: 2 },
                mandatory: false, then_body: vec![], else_body: vec![Operation::ChooseCardsApnap {
                    selection: ApnapSelection {
                        players: RecipientRef::ContextPlayer, zone: ApnapZone::Battlefield,
                        predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                        count: 1, count_expr: None, minimum: None, alternative_discard: None, hidden: false,
                        action: ApnapAction::ReturnToHand,
                    },
                }],
            }])]);
        let catalog = fixture_catalog_v6(vec![watcher, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        let mut game = Game::from_checked_fixture(catalog.clone(), Fixture {
            game_id: "scheduled-upkeep-life-return".into(), seed: 126, first_player: A,
            config: GameConfig::default(), players: ["A", "B"].into_iter()
                .map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: vec![fixture_card(WATCHER, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, B, Zone::Battlefield), fixture_card(MOUNTAIN, B, Zone::Library)],
        }).unwrap();
        advance_to_next_upkeep_trigger(&mut game, B);
        pass_round(&mut game, [B, A]);
        let snapshot = game.snapshot();
        assert_eq!(game.decision_owner(), Some(B));
        let decision = game.observe(Viewer::Seat(B)).unwrap().decision.unwrap();
        let offer = decision.offers.iter().find(|offer| offer.action == Action::Choose).unwrap();
        let answer = offer.choices.iter().find(|slot|
            slot.options.contains(&ChoiceValue::Option { id: "pay".into() })).unwrap().id.clone();
        for pay in [true, false] {
            let mut replay = Game::restore(catalog.clone(), snapshot.clone()).unwrap();
            submit_matching(&mut replay, |action| *action == Action::Choose, vec![ChoiceInput {
                slot: answer.clone(), values: vec![ChoiceValue::Option { id: if pay { "pay".into() } else { "decline".into() } }],
            }]);
            assert_eq!(replay.trusted_state().player(A).unwrap().life, 40);
            assert_eq!(replay.trusted_state().player(B).unwrap().life, if pay { 38 } else { 40 });
            let watcher = find_ref(&replay, A, Zone::Battlefield, WATCHER);
            let land = find_ref(&replay, B, Zone::Battlefield, MOUNTAIN);
            if !pay {
                let decision = replay.observe(Viewer::Seat(B)).unwrap().decision.unwrap();
                let offer = decision.offers.iter().find(|offer| offer.action == Action::Choose).unwrap();
                let object = |object| ChoiceValue::Target { target: Target::Object { object } };
                let slot = offer.choices.iter().find(|slot| slot.options.contains(&object(land))).unwrap();
                assert!(!slot.options.contains(&object(watcher)));
                submit_matching(&mut replay, |action| *action == Action::Choose,
                    vec![ChoiceInput { slot: slot.id.clone(), values: vec![object(land)] }]);
                assert_eq!(find_ref(&replay, B, Zone::Hand, MOUNTAIN).id, land.id);
            }
        }
    }

    #[test]
    fn tied_land_leaders_choose_in_apnap_before_either_sacrifice() {
        use _np_rules_native::game::artifacts::{ApnapAction, ApnapSelection, ApnapZone, RecipientRef};
        use _np_rules_native::game::combat::declaration_slot_id;
        use _np_rules_native::game::events::AttackSubject;

        let source = creature_def(WATCHER, "Land leader observer", &[], 1, 1, ManaColor::Red,
            vec![Keyword::Haste], vec![triggered_ability(WATCHER, "attack_land_leaders", Subscription {
                source: SourceRoster::Battlefield, timing: Timing::Attack { subject: AttackSubject::Source },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }, vec![Operation::ChooseCardsApnap { selection: ApnapSelection {
                players: RecipientRef::AllPlayers, zone: ApnapZone::Battlefield,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield], types_all: vec![CardType::Land],
                    ..Default::default() },
                count: 2, count_expr: None, minimum: None, alternative_discard: None, hidden: false,
                action: ApnapAction::SacrificeLandLeaders,
            }}])]);
        let catalog = fixture_catalog_v6(vec![source, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        let mut game = Game::from_checked_fixture(catalog.clone(), Fixture {
            game_id: "tied-land-leaders-apnap".into(), seed: 127, first_player: A,
            config: GameConfig::default(), players: ["A", "B"].into_iter()
                .map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: vec![fixture_card(WATCHER, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, B, Zone::Battlefield), fixture_card(MOUNTAIN, B, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Library)],
        }).unwrap();
        let attacker = find_ref(&game, A, Zone::Battlefield, WATCHER);
        for _ in 0..10 {
            if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break }
            pass_round(&mut game, [A, B]);
        }
        submit_matching(&mut game, |action| *action == Action::DeclareAttackers, vec![ChoiceInput {
            slot: declaration_slot_id(attacker),
            values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }],
        }]);
        pass_round(&mut game, [A, B]);
        for seat in [A, B] {
            game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            assert_eq!(game.decision_owner(), Some(seat));
            assert_eq!(game.trusted_state().objects_in(A, Zone::Battlefield).len(), 3);
            assert_eq!(game.trusted_state().objects_in(B, Zone::Battlefield).len(), 2);
            let chosen: Vec<_> = game.trusted_state().cards()
                .filter(|card| card.controller == seat && card.zone == Zone::Battlefield && card.definition == MOUNTAIN)
                .map(|card| ChoiceValue::Target { target: Target::Object { object: card.reference() } })
                .collect();
            let decision = game.observe(Viewer::Seat(seat)).unwrap().decision.unwrap();
            let offer = decision.offers.iter().find(|offer| offer.action == Action::Choose).unwrap();
            let slot = offer.choices.iter().find(|slot| slot.options == chosen
                || (slot.options.len() == chosen.len() && chosen.iter().all(|value| slot.options.contains(value)))).unwrap();
            submit_matching(&mut game, |action| *action == Action::Choose,
                vec![ChoiceInput { slot: slot.id.clone(), values: chosen }]);
        }
        assert_eq!(game.trusted_state().objects_in(A, Zone::Graveyard).len(), 2);
        assert_eq!(game.trusted_state().objects_in(B, Zone::Graveyard).len(), 2);
    }

    #[test]
    fn end_step_keep_choice_sacrifices_only_the_affected_players_complement() {
        use _np_rules_native::game::artifacts::{ApnapAction, ApnapSelection, ApnapZone, RecipientRef};
        use _np_rules_native::game::artifacts::trigger::PlayerRelation;
        use _np_rules_native::game::events::StepPlayer;

        let source = creature_def(WATCHER, "Opponent end observer", &[], 1, 1, ManaColor::Black, vec![],
            vec![triggered_ability(WATCHER, "end_keep", Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step { step: Step::End, player: StepPlayer::Controller(PlayerRelation::Opponent),
                    only_first_postcombat_main: false },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }, vec![Operation::ChooseCardsApnap { selection: ApnapSelection {
                players: RecipientRef::ContextPlayer, zone: ApnapZone::Battlefield,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                    ..Default::default() },
                count: 2, count_expr: None, minimum: Some(0), alternative_discard: None, hidden: false,
                action: ApnapAction::KeepUpToThenSacrifice,
            }}])]);
        let victim = creature_def(CREATURE_A, "Candidate to keep", &[], 2, 2, ManaColor::White, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![source, victim, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        let mut game = Game::from_checked_fixture(catalog.clone(), Fixture {
            game_id: "opponent-end-keep".into(), seed: 128, first_player: B,
            config: GameConfig::default(), players: ["A", "B"].into_iter()
                .map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: vec![fixture_card(WATCHER, A, Zone::Battlefield),
                fixture_card(CREATURE_A, B, Zone::Battlefield), fixture_card(CREATURE_A, B, Zone::Battlefield),
                fixture_card(MOUNTAIN, B, Zone::Battlefield), fixture_card(MOUNTAIN, B, Zone::Library)],
        }).unwrap();
        for _ in 0..24 {
            let actor = game.decision_owner().unwrap();
            let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
            if decision.offers.iter().any(|offer| offer.action == Action::Choose) { break; }
            submit_matching(&mut game, |action| matches!(action,
                Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers), vec![]);
        }
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        assert_eq!(game.decision_owner(), Some(B));
        let kept = find_ref(&game, B, Zone::Battlefield, CREATURE_A);
        let land = find_ref(&game, B, Zone::Battlefield, MOUNTAIN);
        let watcher = find_ref(&game, A, Zone::Battlefield, WATCHER);
        let decision = game.observe(Viewer::Seat(B)).unwrap().decision.unwrap();
        let offer = decision.offers.iter().find(|offer| offer.action == Action::Choose).unwrap();
        let object = |object| ChoiceValue::Target { target: Target::Object { object } };
        let slot = offer.choices.iter().find(|slot| slot.options.contains(&object(kept))).unwrap();
        assert_eq!(slot.min, 0);
        assert!(!slot.options.contains(&object(land)));
        assert!(!slot.options.contains(&object(watcher)));
        submit_matching(&mut game, |action| *action == Action::Choose,
            vec![ChoiceInput { slot: slot.id.clone(), values: vec![object(kept)] }]);
        assert!(game.trusted_state().object(kept).is_ok());
        assert_eq!(game.trusted_state().objects_in(B, Zone::Graveyard).len(), 1);
        assert_eq!(game.trusted_state().object(land).unwrap().zone, Zone::Battlefield);
    }

    #[test]
    fn source_counter_sacrifice_reads_visible_counters_on_opponents_upkeep() {
        use _np_rules_native::game::artifacts::{ApnapAction, ApnapSelection, ApnapZone, RecipientRef};
        use _np_rules_native::game::artifacts::instruction::CounterKind;
        use _np_rules_native::game::artifacts::trigger::PlayerRelation;
        use _np_rules_native::game::events::StepPlayer;

        let mut source = creature_def(WATCHER, "Counter maintenance", &[], 1, 1, ManaColor::Black, vec![], vec![
            triggered_ability(WATCHER, "setup_counter", Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone { transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
                    predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                    token: None, mana_value_at_most: None, equipped: None },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }, vec![Operation::AddSourceCounters { kind: CounterKind::Soot, count: 1 }]),
            triggered_ability(WATCHER, "counter_sacrifice", Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step { step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Any),
                    only_first_postcombat_main: false },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }, vec![Operation::ChooseCardsApnap { selection: ApnapSelection {
                players: RecipientRef::ContextPlayer, zone: ApnapZone::Battlefield,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                count: 1, count_expr: Some(ApnapSelection::soot_counter_quantity()), minimum: None,
                alternative_discard: None, hidden: false, action: ApnapAction::SacrificeForSourceCounters,
            }}]),
        ]);
        source.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        let catalog = fixture_catalog_v6(vec![source, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        let mut game = Game::from_checked_fixture(catalog.clone(), Fixture {
            game_id: "counter-sacrifice-opponent-upkeep".into(), seed: 129, first_player: A,
            config: GameConfig::default(), players: ["A", "B"].into_iter()
                .map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: vec![fixture_card(WATCHER, A, Zone::Hand), fixture_card(MOUNTAIN, A, Zone::Library),
                fixture_card(MOUNTAIN, B, Zone::Battlefield), fixture_card(MOUNTAIN, B, Zone::Library)],
        }).unwrap();
        for _ in 0..10 {
            if scheduler::turn(game.trusted_state()).step == Step::PrecombatMain { break }
            pass_round(&mut game, [A, B]);
        }
        let cast = find_ref(&game, A, Zone::Hand, WATCHER);
        submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == cast),
            vec![]);
        resolve_stack(&mut game);
        for _ in 0..28 {
            let actor = game.decision_owner().unwrap();
            let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
            if decision.offers.iter().any(|offer| offer.action == Action::Choose) { break; }
            submit_matching(&mut game, |action| matches!(action,
                Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers), vec![]);
        }
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        assert_eq!(game.decision_owner(), Some(B));
        let land = find_ref(&game, B, Zone::Battlefield, MOUNTAIN);
        let watcher = find_ref(&game, A, Zone::Battlefield, WATCHER);
        let decision = game.observe(Viewer::Seat(B)).unwrap().decision.unwrap();
        let offer = decision.offers.iter().find(|offer| offer.action == Action::Choose).unwrap();
        let object = |object| ChoiceValue::Target { target: Target::Object { object } };
        let slot = offer.choices.iter().find(|slot| slot.options.contains(&object(land))).unwrap();
        assert_eq!(slot.min, 1);
        assert_eq!(slot.max, 1);
        assert!(!slot.options.contains(&object(watcher)));
        submit_matching(&mut game, |action| *action == Action::Choose,
            vec![ChoiceInput { slot: slot.id.clone(), values: vec![object(land)] }]);
        assert_eq!(find_ref(&game, B, Zone::Graveyard, MOUNTAIN).id, land.id);
    }

    #[test]
    fn deferred_loss_fires_only_at_the_granted_extra_turn_after_restore() {
        use _np_rules_native::game::artifacts::RecipientRef;
        let mut doomed = red_untargeted_instant(0);
        doomed.abilities[0].id = format!("{INSTANT_SPELL}:spell:front");
        let companion = format!("{INSTANT_SPELL}:spell:front:delayed:0");
        doomed.abilities[0].instructions = vec![Operation::ExtraTurnWithEndStepLoss {ability_id:companion.clone()}];
        let mut loss = spell_ability(INSTANT_SPELL,vec![],vec![Operation::LoseControllerAtGrantedEndStep]);
        loss.id = companion;
        loss.kind = AbilityKind::Triggered {event:TriggerEvent::DelayedBoundary};
        doomed.abilities.push(loss);
        let mut intervening = red_untargeted_instant(0);
        intervening.id = WATCHER.into();
        intervening.abilities[0].id = format!("{WATCHER}:spell");
        intervening.abilities[0].instructions = vec![Operation::ExtraTurn {recipient:RecipientRef::Controller}];
        let catalog = fixture_catalog_v6(vec![doomed, intervening, basic_land_def(MOUNTAIN,"Mountain",ManaColor::Red)]);
        let mut rows = vec![fixture_card(INSTANT_SPELL,A,Zone::Hand),fixture_card(WATCHER,A,Zone::Hand)];
        rows.extend((0..2).map(|_|fixture_card(MOUNTAIN,A,Zone::Battlefield)));
        rows.extend((0..5).map(|_|fixture_card(MOUNTAIN,A,Zone::Library)));
        let mut game = game_with(catalog.clone(), rows);
        fund_red_casts(&mut game,2);
        for id in [INSTANT_SPELL,WATCHER] {
            let spell = find_ref(&game,A,Zone::Hand,id);
            submit_matching(&mut game,|action|matches!(action,Action::Cast {source,..} if *source==spell),vec![]);
            resolve_stack(&mut game);
        }
        let initial: Vec<_> = scheduler::extra_turns(game.trusted_state()).map(|entry|entry.id).collect();
        assert_eq!(initial.len(),2);
        let mut replay = Game::restore(catalog.clone(),game.snapshot()).unwrap();
        let mut intervening_end = false;
        for _ in 0..100 {
            let state = replay.trusted_state();
            let turn = scheduler::turn(state);
            if turn.step == Step::End && turn.number == 2 {
                assert_eq!(scheduler::current_turn_entry(state).unwrap().id,initial[0]);
                assert!(scheduler::stack(state).is_empty());
                intervening_end = true;
            }
            if turn.step == Step::End && turn.number == 3 {
                assert_eq!(scheduler::current_turn_entry(state).unwrap().id,initial[1]);
                assert_eq!(scheduler::stack(state).len(),1);
                assert!(state.player(A).unwrap().in_game);
                break;
            }
            let pilot = replay.decision_owner().unwrap();
            let decision = replay.observe(Viewer::Seat(pilot)).unwrap().decision.unwrap();
            if decision.offers.iter().any(|offer| offer.action == Action::Pass) {
                pass(&mut replay);
            } else {
                submit_matching(&mut replay,|action|matches!(action,Action::DeclareAttackers|Action::DeclareBlockers),vec![]);
            }
        }
        assert!(intervening_end);
        assert_eq!(scheduler::turn(replay.trusted_state()).number,3);
        let held = replay.snapshot();
        let mut malformed = serde_json::to_value(&held).unwrap();
        assert!(malformed["state"]["scheduler"]["stack"][0].as_object_mut()
            .unwrap().remove("trigger_context").is_some());
        assert!(Game::restore(catalog.clone(), serde_json::from_value(malformed).unwrap()).is_err());
        replay = Game::restore(catalog, held).unwrap();
        resolve_stack(&mut replay);
        assert!(!replay.trusted_state().player(A).unwrap().in_game);
    }
