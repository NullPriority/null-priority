    #[test]
    fn shared_color_shields_are_independent_after_activation_and_restore() {
        use _np_rules_native::game::artifacts::instruction::{DamagePreventionKind, DamagePreventionMode, DamagePreventionSubject};
        use _np_rules_native::game::artifacts::quantity::AmountExpr;
        let mut watcher = creature_def(WATCHER, "Radiance observer", &[], 1, 4, ManaColor::Blue, vec![Keyword::Haste], vec![]);
        let mut activation = equipment_def(EQUIPMENT, "Activation template").abilities.remove(1);
        activation.id = format!("{WATCHER}:radiance");
        let AbilityKind::Activated { activation: spec } = &mut activation.kind else { panic!("expected printed activation"); };
        spec.timing = ActivationTiming::Priority;
        spec.cost.tap_source = true;
        spec.cost.mana = ManaCost { generic: 0, colored: [0; 6] };
        activation.targets = vec![TargetRequirement::Creature];
        activation.instructions = vec![Operation::CreateDamagePreventionShield {
            subject: DamagePreventionSubject::TargetAndCreaturesSharingColor { slot: 0 },
            mode: DamagePreventionMode::Amount { amount: AmountExpr::Fixed(1) },
            damage_kind: DamagePreventionKind::Any, application_group: None, scope: None, aftermath: None,
        }];
        watcher.abilities.push(activation);
        let first = creature_def(CREATURE_A, "Red anchor", &[], 1, 4, ManaColor::Red, vec![], vec![]);
        let second = creature_def(CREATURE_B, "Red peer", &[], 1, 4, ManaColor::Red, vec![], vec![]);
        let mut strike = red_untargeted_instant(0);
        strike.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        strike.abilities[0].targets = vec![TargetRequirement::Creature];
        strike.abilities[0].instructions = vec![Operation::Damage { target: 0, amount: 2 }];
        let catalog = fixture_catalog_v6(vec![watcher, first, second, strike,
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        let mut game = game_with(catalog.clone(), vec![fixture_card(WATCHER, A, Zone::Battlefield),
            fixture_card(CREATURE_A, A, Zone::Battlefield), fixture_card(CREATURE_B, B, Zone::Battlefield),
            fixture_card(INSTANT_SPELL, A, Zone::Hand), fixture_card(INSTANT_SPELL, A, Zone::Hand),
            fixture_card(INSTANT_SPELL, A, Zone::Hand)]);
        let watcher = find_ref(&game, A, Zone::Battlefield, WATCHER);
        let first = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
        let second = find_ref(&game, B, Zone::Battlefield, CREATURE_B);
        let select = |object| vec![ChoiceInput { slot: "target_0".into(), values: vec![
            ChoiceValue::Target { target: Target::Object { object } }] }];
        submit_matching(&mut game, |action| matches!(action, Action::Activate { source, .. } if *source == watcher), select(first));
        let mut restored = Game::restore(catalog, game.snapshot()).unwrap();
        resolve_stack(&mut restored);
        for (object, expected) in [(first, 1), (second, 1), (watcher, 2)] {
            let source = find_ref(&restored, A, Zone::Hand, INSTANT_SPELL);
            submit_matching(&mut restored, |action| matches!(action, Action::Cast { source: actual, .. } if *actual == source), select(object));
            resolve_stack(&mut restored);
            assert_eq!(restored.trusted_state().object(object).unwrap().marked_damage, expected);
        }
    }

    #[test]
    fn equipped_tap_damage_uses_the_original_wearer_after_restore() {
        use _np_rules_native::game::events::TapManaScope;
        let mut equipment = equipment_def(EQUIPMENT, "Tap damage equipment");
        equipment.abilities.push(triggered_ability(EQUIPMENT, "tap-damage", Subscription {
            source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
            limit: None, intervening: None,
            timing: Timing::Tap { subject: SubjectRelation::Any, becomes_tapped: true,
                mana_scope: TapManaScope::AnyTap, predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                    is_source_attached_object: Some(true), ..Default::default()
                }},
        }, vec![Operation::TappedCreatureDamageEachOpponent { amount: 1 }]));
        let attacker = |id, name| creature_def(id, name, &[], 2, 3, ManaColor::Red, vec![Keyword::Haste], vec![]);
        let catalog = fixture_catalog_v6(vec![equipment, attacker(CREATURE_A, "Wearer"),
            attacker(CREATURE_B, "Bystander"), basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        let mut game = game_with(catalog.clone(), vec![fixture_card(EQUIPMENT, A, Zone::Battlefield),
            fixture_card(CREATURE_A, A, Zone::Battlefield), fixture_card(CREATURE_B, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield)]);
        let equipment = find_ref(&game, A, Zone::Battlefield, EQUIPMENT);
        let wearer = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
        let bystander = find_ref(&game, A, Zone::Battlefield, CREATURE_B);
        fund_red_casts(&mut game, 1);
        submit_matching(&mut game, |action| matches!(action, Action::Activate { source, .. } if *source == equipment),
            vec![ChoiceInput { slot: "target_0".into(), values: vec![ChoiceValue::Target {
                target: Target::Object { object: wearer },
            }] }]);
        resolve_stack(&mut game);
        for _ in 0..8 {
            if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break; }
            pass_round(&mut game, [A, B]);
        }
        let checkpoint = game.snapshot();
        for attacker in [bystander, wearer] {
            let mut game = Game::restore(catalog.clone(), checkpoint.clone()).unwrap();
            submit_matching(&mut game, |action| *action == Action::DeclareAttackers,
                vec![ChoiceInput { slot: declaration_slot_id(attacker), values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: B },
                }] }]);
            assert_eq!(scheduler::stack(game.trusted_state()).len(), usize::from(attacker == wearer));
            if attacker == wearer {
                let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
                resolve_stack(&mut restored);
                let dealt: Vec<_> = events::journal(restored.trusted_state()).iter().filter_map(|row| {
                    if let EventKind::Damage { source, target: DamageTarget::Player(B), dealt, combat: false, .. }
                        = &row.kind { Some((source.object, *dealt)) } else { None }
                }).collect();
                assert_eq!(dealt, [(Some(wearer), 1)]);
            }
        }
    }

    #[test]
    fn attached_combat_repeat_retains_its_dealer_and_excludes_the_hit_player_after_restore() {
        use _np_rules_native::game::artifacts::DamageDealtFilter;
        use _np_rules_native::game::artifacts::attachment::{AuraEnchant, enchant_predicate};
        let enchant = AuraEnchant { ability: format!("{OBJECT_AURA}:static:front:n1"),
            predicate: Some(enchant_predicate(CardType::Creature, ControllerRelation::Any, true)), player: None };
        let mut aura = creature_def(OBJECT_AURA, "Combat mirror", &["aura"], 1, 1,
            ManaColor::Red, vec![], vec![]);
        aura.card_types = vec![CardType::Enchantment];
        aura.power = None;
        aura.toughness = None;
        aura.abilities[0].targets = vec![enchant.target_requirement()];
        aura.aura_enchant = Some(enchant);
        let mut trigger = spell_ability(OBJECT_AURA, vec![], vec![Operation::RepeatCombatDamageToOtherOpponents]);
        trigger.id = format!("{OBJECT_AURA}:combat-mirror");
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::DamageDealtFiltered {
            filter: DamageDealtFilter::attached_creature_hits_opponent(), batch: false, limit: None, intervening: None,
        } };
        aura.abilities.push(trigger);
        let creature = creature_def(CREATURE_A, "Enchanted attacker", &[], 2, 2,
            ManaColor::Red, vec![Keyword::Haste], vec![]);
        let catalog = fixture_catalog_v6(vec![aura, creature, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        let third = SeatId(2);
        let mut game = Game::from_checked_fixture(catalog.clone(), Fixture {
            game_id: "attached-hit-mirror".into(), seed: 102, first_player: A, config: GameConfig::default(),
            players: ["A", "B", "C"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: vec![fixture_card(OBJECT_AURA, A, Zone::Hand), fixture_card(CREATURE_A, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Battlefield)],
        }).unwrap();
        let aura = find_ref(&game, A, Zone::Hand, OBJECT_AURA);
        let attacker = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
        fund_red_casts(&mut game, 1);
        submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == aura),
            vec![ChoiceInput { slot: "target_0".into(), values: vec![ChoiceValue::Target {
                target: Target::Object { object: attacker },
            }] }]);
        resolve_stack(&mut game);
        for _ in 0..16 {
            if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break; }
            pass(&mut game);
        }
        submit_matching(&mut game, |action| *action == Action::DeclareAttackers,
            vec![ChoiceInput { slot: declaration_slot_id(attacker), values: vec![ChoiceValue::Target {
                target: Target::Player { seat: B },
            }] }]);
        for _ in 0..16 {
            if !scheduler::stack(game.trusted_state()).is_empty() { break; }
            submit_matching(&mut game, |action| matches!(action, Action::Pass | Action::DeclareBlockers), vec![]);
        }
        assert_eq!(scheduler::stack(game.trusted_state()).len(), 1);
        let mut restored = Game::restore(catalog, game.snapshot()).unwrap();
        resolve_stack(&mut restored);
        let damage: Vec<_> = events::journal(restored.trusted_state()).iter().filter_map(|row| {
            if let EventKind::Damage { source, target: DamageTarget::Player(seat), dealt, combat, .. } = &row.kind {
                Some((source.object, *seat, *dealt, *combat))
            } else { None }
        }).collect();
        assert_eq!(damage, [(Some(attacker), B, 2, true), (Some(attacker), third, 2, false)]);
    }

    #[test]
    fn excess_damage_gives_the_live_controlled_cohort_trample_even_at_zero_excess() {
        for (toughness, bonus) in [(3, 2), (8, 0)] {
            let mut spell = red_untargeted_instant(0);
            spell.mana_cost = Some(ManaCost { generic: 0, colored: [0;6] });
            spell.abilities[0].targets = vec![TargetRequirement::Creature];
            spell.abilities[0].instructions = vec![Operation::TargetedDamageWithExcessPowerAndTrample { amount: 5, target: 0 }];
            let make = |id, name, toughness| creature_def(id, name, &[], 2, toughness, ManaColor::Red, vec![], vec![]);
            let catalog = fixture_catalog_v6(vec![spell, make(WATCHER, "Friendly", 3), make(CREATURE_A, "Target", toughness),
                make(CREATURE_B, "Foreign", 3), basic_land_def(MOUNTAIN,"Mountain",ManaColor::Red)]);
            let mut game = game_with(catalog.clone(), vec![fixture_card(WATCHER,A,Zone::Battlefield),
                fixture_card(CREATURE_A,B,Zone::Battlefield), fixture_card(CREATURE_B,B,Zone::Battlefield),
                fixture_card(INSTANT_SPELL,A,Zone::Hand)]);
            let source = find_ref(&game,A,Zone::Hand,INSTANT_SPELL);
            let target = find_ref(&game,B,Zone::Battlefield,CREATURE_A);
            let own = find_ref(&game,A,Zone::Battlefield,WATCHER);
            let foreign = find_ref(&game,B,Zone::Battlefield,CREATURE_B);
            submit_matching(&mut game, |action| matches!(action, Action::Cast {source:actual,..} if *actual==source),
                vec![ChoiceInput { slot: "target_0".into(), values: vec![ChoiceValue::Target {
                    target: Target::Object { object: target },
                }] }]);
            let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            resolve_stack(&mut restored);
            let read = |object| _np_rules_native::game::layers::current_characteristics(restored.trusted_state(), &catalog, object)
                .unwrap().unwrap();
            assert_eq!(read(own).power, Some(2+bonus));
            assert!(read(own).has_keyword(Keyword::Trample));
            assert_eq!(read(foreign).power, Some(2));
            assert!(!read(foreign).has_keyword(Keyword::Trample));
        }
    }

    #[test]
    fn self_entry_multikicker_damage_replays_two_paid_addons_and_zero() {
        use _np_rules_native::game::artifacts::{CostSpec, cost::{CostSlotId, RepeatableAddon}, quantity::{AmountArithmetic, AmountExpr, BoundAmountRef}};
        for repetitions in [0,2] {
            let mut source = creature_def(WATCHER, "Multikicker entrant", &[], 2, 2, ManaColor::Red, vec![], vec![]);
            source.mana_cost = Some(ManaCost { generic: 0, colored: [0;6] });
            let slot = CostSlotId(0);
            let mut price = [0;6]; price[ManaColor::Red.index()] = 1;
            source.abilities[0].costs = Some(CostSpec { addons: vec![RepeatableAddon {
                slot, mana: ManaCost { generic: 0, colored: price },
            }], ..Default::default() });
            let mut entry = spell_ability(WATCHER, vec![TargetRequirement::PlayerOrPlaneswalker],
                vec![Operation::DamageAmount { target: 0, amount: AmountExpr::Adjusted {
                    expr: Box::new(AmountExpr::Captured(BoundAmountRef::PaidAddonCount { slot })),
                    arithmetic: AmountArithmetic { multiplier: 2, ..Default::default() },
                } }]);
            entry.id = format!("{WATCHER}:entry-damage");
            entry.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
            source.abilities.push(entry);
            let catalog = fixture_catalog_v6(vec![source, basic_land_def(MOUNTAIN,"Mountain",ManaColor::Red)]);
            let mut game = game_with(catalog.clone(), vec![fixture_card(WATCHER,A,Zone::Hand),
                fixture_card(MOUNTAIN,A,Zone::Battlefield),fixture_card(MOUNTAIN,A,Zone::Battlefield)]);
            let original_life = game.trusted_state().player(B).unwrap().life;
            if repetitions > 0 { fund_red_casts(&mut game, 2); }
            let source = find_ref(&game,A,Zone::Hand,WATCHER);
            submit_matching(&mut game, |action| matches!(action, Action::Cast {source:actual,..} if *actual==source),
                vec![ChoiceInput { slot: "addon_0".into(), values: vec![ChoiceValue::Number { value: repetitions }] }]);
            pass_round(&mut game, [A,B]);
            submit_matching(&mut game, |action| matches!(action, Action::ChooseTriggerTargets { .. }),
                vec![ChoiceInput { slot: "target_0".into(), values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }] }]);
            let mut restored = Game::restore(catalog, game.snapshot()).unwrap();
            resolve_stack(&mut restored);
            assert_eq!(restored.trusted_state().player(B).unwrap().life, original_life - 2*repetitions as i32);
        }
    }

    #[test]
    fn tapped_half_life_damage_snapshots_each_player_before_any_damage() {
        let mut source = creature_def(WATCHER, "Half life", &[], 2, 2, ManaColor::Red,
            vec![Keyword::Haste], vec![]);
        let mut ability = equipment_def(EQUIPMENT, "Fixture activation").abilities.remove(1);
        ability.id = format!("{WATCHER}:half-life");
        let AbilityKind::Activated { activation } = &mut ability.kind else { panic!("expected tap activation"); };
        activation.cost.tap_source = true;
        activation.cost.mana = ManaCost { generic: 0, colored: [0; 6] };
        activation.timing = ActivationTiming::Priority;
        ability.targets.clear();
        ability.instructions = vec![Operation::DamageEachPlayerHalfLife];
        source.abilities.push(ability);
        let catalog = fixture_catalog_v6(vec![source, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        let third = SeatId(2);
        let mut game = Game::from_checked_fixture(catalog.clone(), Fixture {
            game_id: "half-life-simultaneous".into(), seed: 83, config: GameConfig::default(), first_player: A,
            players: [("A",5), ("B",9), ("C",1)].map(|(label,life)| FixturePlayer {label:label.into(),life}).to_vec(),
            cards: vec![fixture_card(WATCHER, A, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Library)],
        }).unwrap();
        let source = find_ref(&game, A, Zone::Battlefield, WATCHER);
        submit_matching(&mut game, |action| matches!(action, Action::Activate { source: actual, .. } if *actual == source), vec![]);
        let mut restored = Game::restore(catalog, game.snapshot()).unwrap();
        resolve_stack(&mut restored);
        for (seat, expected) in [(A,3),(B,5),(third,1)] {
            assert_eq!(restored.trusted_state().player(seat).unwrap().life, expected);
        }
        assert!(restored.trusted_state().object(source).unwrap().tapped);
    }
