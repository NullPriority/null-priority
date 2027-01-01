    #[test]
    fn copied_x_spell_restores_and_resolves_without_a_second_payment() {
        use _np_rules_native::game::artifacts::instruction::{StackCopySource, StackCopyTargetMode};
        use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};

        const COPY: &str = "3e97a71c-3430-4d39-bb2b-1762e86a938b";
        let mut x_spell = red_untargeted_instant(0);
        x_spell.abilities[0] = spell_ability(INSTANT_SPELL, vec![TargetRequirement::Player],
            vec![Operation::DamageAmount { target: 0, amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX) }]);
        x_spell.abilities[0].costs = Some(_np_rules_native::game::artifacts::CostSpec {
            x_units: 1, ..Default::default()
        });
        let mut copier = red_untargeted_instant(0);
        copier.id = COPY.into();
        copier.abilities[0] = spell_ability(COPY, vec![TargetRequirement::StackSpell { exclude_self: true,
                predicate: Some(ObjectPredicate { zones: vec![Zone::Stack],
                    types_any: vec![CardType::Instant, CardType::Sorcery], ..Default::default() }) }],
            vec![Operation::CopyStackItem { source: StackCopySource::Target { slot: 0 },
                target_mode: StackCopyTargetMode::Retarget },
                Operation::ReturnSpellToHand { or_creature: false }]);
        let catalog = fixture_catalog_v6(vec![x_spell, copier, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        let mut cards = vec![fixture_card(INSTANT_SPELL, A, Zone::Hand), fixture_card(COPY, A, Zone::Hand)];
        cards.extend((0..4).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
        let mut game = game_with(catalog.clone(), cards);
        fund_red_casts(&mut game, 4);
        let source = find_ref(&game, A, Zone::Hand, INSTANT_SPELL);
        submit_matching(&mut game, |action| matches!(action, Action::Cast { source: selected, .. } if *selected == source),
            vec![ChoiceInput { slot: "x".into(), values: vec![ChoiceValue::Number { value: 2 }] },
                ChoiceInput { slot: "target_0".into(), values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }] }]);
        let original = scheduler::stack(game.trusted_state()).last().unwrap().id;
        let source = find_ref(&game, A, Zone::Hand, COPY);
        if game.decision_owner() == Some(B) { pass(&mut game); }
        submit_matching(&mut game, |action| matches!(action, Action::Cast { source: actual, .. } if *actual == source),
            vec![ChoiceInput { slot: "target_0".into(), values: vec![ChoiceValue::Target { target: Target::Stack { stack: original } }] }]);
        for _ in 0..6 {
            let decision = game.observe(Viewer::Seat(game.decision_owner().unwrap())).unwrap().decision.unwrap();
            if decision.offers.iter().any(|offer| offer.choices.iter().any(|slot| slot.id == "copy_target_0")) {
                break;
            }
            pass(&mut game);
        }
        let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        let paid = &scheduler::stack(game.trusted_state())[0];
        assert_eq!(paid.paid_cost.as_ref().unwrap().declaration.announced_x, Some(2));
        let original_source = paid.object.source.unwrap();
        submit_matching(&mut game, |action| *action == Action::Choose, vec![]);
        let [copy] = scheduler::stack(game.trusted_state()) else { panic!("the original should already be returned") };
        let object = game.trusted_state().object(copy.object.source.unwrap()).unwrap();
        assert_eq!(object.kind, _np_rules_native::game::state::ObjectKind::Copy);
        assert!(copy.paid_cost.is_none() && copy.action_announcement.is_none());
        assert_eq!(game.trusted_state().card(original_source.id).unwrap().zone, Zone::Hand);
        let snapshot = game.snapshot();
        let mut forged = serde_json::to_value(&snapshot).unwrap();
        let rows = forged["state"]["events"]["journal"].as_array_mut().unwrap();
        let proof = rows.iter_mut().find(|row| row["kind"]["data"]["kind"] == "copied_spell_choices")
            .expect("committed copy choices");
        proof["kind"]["data"]["declaration"]["announced_x"] = json!(3);
        assert!(Game::restore(catalog.clone(), serde_json::from_value(forged).unwrap()).is_err());
        let mut restored = Game::restore(catalog, snapshot).unwrap();
        resolve_stack(&mut restored);
        assert_eq!(restored.trusted_state().player(B).unwrap().life, 38);
    }

    #[test]
    fn stack_exile_distinguishes_paid_spell_targets_from_the_untargeted_sweep() {
        use _np_rules_native::game::artifacts::{CastPermission, TargetGroup};

        const ANSWER: &str = "23fa2650-fbd8-4dc8-8aa1-d49fb202fc4d";
        for sweep in [false, true] {
            let mut original = red_untargeted_instant(0);
            let mut permission = spell_ability(INSTANT_SPELL, vec![], vec![]);
            permission.id = format!("{INSTANT_SPELL}:uncounterable");
            permission.kind = AbilityKind::CastPermission { permission: CastPermission::CannotBeCountered };
            original.abilities.push(permission);
            let mut answer = red_untargeted_instant(0);
            answer.id = ANSWER.into();
            answer.abilities[0] = spell_ability(ANSWER, vec![], vec![if sweep {
                Operation::ExileOtherSpellsThenCounterAbilities
            } else {
                Operation::ExileAnnouncedSpells
            }]);
            if !sweep {
                answer.abilities[0].target_groups = vec![TargetGroup::any_number_of_other_spells()];
            }
            let mut reactor = creature_def(CREATURE_A, "Stack witness", &[], 2, 2, ManaColor::Red, vec![], vec![]);
            let land = basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red);
            let mut ability = land.abilities[0].clone();
            ability.id = format!("{CREATURE_A}:stack");
            let AbilityKind::Activated { activation } = &mut ability.kind else { panic!("fixture mana activation") };
            activation.result = ActivationResult::Stack;
            activation.cost.tap_source = false;
            activation.cost.life_payment = 1;
            ability.instructions = vec![Operation::GainLife { amount: 3 }];
            reactor.abilities.push(ability);
            let catalog = fixture_catalog_v6(vec![original, answer, reactor, land]);
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(INSTANT_SPELL, A, Zone::Hand),
                fixture_card(INSTANT_SPELL, A, Zone::Hand),
                fixture_card(ANSWER, A, Zone::Hand),
                fixture_card(CREATURE_A, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
            ]);
            fund_red_casts(&mut game, 3);
            let ordinary = find_ref(&game, A, Zone::Hand, INSTANT_SPELL);
            let respond = find_ref(&game, A, Zone::Hand, ANSWER);
            let actor_source = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
            submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == ordinary), vec![]);
            let spell_id = scheduler::stack(game.trusted_state()).last().unwrap().id;
            if game.decision_owner() == Some(B) { pass(&mut game); }
            let second = find_ref(&game, A, Zone::Hand, INSTANT_SPELL);
            submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == second), vec![]);
            let second_id = scheduler::stack(game.trusted_state()).last().unwrap().id;
            if game.decision_owner() == Some(B) { pass(&mut game); }
            submit_matching(&mut game, |action| matches!(action, Action::Activate { source, .. } if *source == actor_source), vec![]);
            let ability_id = scheduler::stack(game.trusted_state()).last().unwrap().id;
            if game.decision_owner() == Some(B) { pass(&mut game); }

            let choices = if sweep { vec![] } else {
                let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
                let offer = decision.offers.iter().find(|offer|
                    matches!(offer.action, Action::Cast { source, .. } if source == respond)).unwrap();
                let group = offer.choices.iter().find(|slot| slot.id == "target_group_0").unwrap();
                let choice = |stack| ChoiceValue::Target { target: Target::Stack { stack } };
                assert!(group.options.contains(&choice(spell_id)));
                assert!(group.options.contains(&choice(second_id)));
                assert!(!group.options.contains(&choice(ability_id)));
                let forged = Command {
                    pilot: A, expected_revision: decision.revision, decision_id: decision.id, offer_id: offer.id,
                    selection: Selection { choices: vec![ChoiceInput {
                        slot: group.id.clone(), values: vec![choice(ability_id)],
                    }] },
                };
                assert!(game.submit(&forged).is_err());
                vec![ChoiceInput { slot: group.id.clone(), values: vec![choice(spell_id), choice(second_id)] }]
            };
            submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == respond), choices);
            let mut game = Game::restore(catalog, game.snapshot()).unwrap();
            resolve_stack(&mut game);
            let state = game.trusted_state();
            assert_eq!(state.card(ordinary.id).unwrap().zone, Zone::Exile);
            assert_eq!(state.card(second.id).unwrap().zone, Zone::Exile);
            assert_eq!(state.player(A).unwrap().life, if sweep { 39 } else { 42 });
            assert!(events::journal(state).iter().any(|row| matches!(row.kind,
                EventKind::Scheduler(SchedulerEvent::StackRemovedByEffect { stack, .. }) if stack == spell_id)));
            assert_eq!(events::journal(state).iter().any(|row| matches!(row.kind,
                EventKind::Scheduler(SchedulerEvent::StackCountered { stack, .. }) if stack == ability_id)), sweep);
        }
    }
