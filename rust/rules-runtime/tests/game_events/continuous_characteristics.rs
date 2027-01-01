    #[test]
    fn self_creature_and_aura_bonus_recounts_after_an_ordinary_aura_cast() {
        use _np_rules_native::game::artifacts::attachment::{AuraEnchant, enchant_predicate};
        use _np_rules_native::game::artifacts::continuous::{ContinuousModifier, QualifiedContinuousModifier, RecipientBinding};
        use _np_rules_native::game::artifacts::quantity::{QuantityModifier, QueryDomain, QueryQuantity, QueryReduction};
        use _np_rules_native::game::layers::{Modifier, current_characteristics};
        let bare_creature = ObjectPredicate { zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature], ..Default::default() };
        let make_count = |card_type, aura| QualifiedContinuousModifier {
            base: ContinuousModifier { recipients: RecipientBinding::SourceObject { predicate: bare_creature.clone() },
                modifier: Modifier::default() },
            quantity: Some(QuantityModifier { quantity: QueryQuantity {
                domain: QueryDomain::Battlefield, reduction: QueryReduction::Count,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController, types_all: vec![card_type],
                    subtypes_all: if aura { vec!["aura".into()] } else { vec![] }, ..Default::default() },
            }, power_per: 1, toughness_per: 1 }),
            condition: None, exclude_recipient_from_quantity: false, recipient_quantity: None,
            protection: vec![], declaration_rules: vec![], form: None, form_changes: vec![], hexproof_from: vec![],
            hexproof_from_qualities: vec![], granted_abilities: vec![], all_creature_types: false,
            leveler_bands: None, station_symbols: None, control_change: None,
        };
        let mut source = creature_def(WATCHER, "Counting enchantment creature", &[], 2, 2, ManaColor::Green, vec![], vec![]);
        source.card_types.insert(0, CardType::Enchantment);
        let mut modifier = spell_ability(WATCHER, vec![], vec![]);
        modifier.id = format!("{WATCHER}:static:counts");
        modifier.kind = AbilityKind::QualifiedContinuousGroup { modifiers: vec![
            make_count(CardType::Creature, false), make_count(CardType::Enchantment, true),
        ] };
        source.abilities.push(modifier);
        let enchant = AuraEnchant { ability: format!("{OBJECT_AURA}:static:front:n1"),
            predicate: Some(enchant_predicate(CardType::Creature, ControllerRelation::Any, true)), player: None };
        let mut aura = creature_def(OBJECT_AURA, "Independent Aura", &["aura"], 1, 1, ManaColor::Red, vec![], vec![]);
        aura.card_types = vec![CardType::Enchantment];
        aura.power = None;
        aura.toughness = None;
        aura.abilities[0].targets = vec![enchant.target_requirement()];
        aura.aura_enchant = Some(enchant);
        let other = creature_def(CREATURE_A, "Other creature", &[], 1, 1, ManaColor::Green, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![source, aura, other, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        let mut game = game_with(catalog.clone(), vec![fixture_card(WATCHER, A, Zone::Battlefield),
            fixture_card(CREATURE_A, A, Zone::Battlefield), fixture_card(CREATURE_A, B, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(OBJECT_AURA, A, Zone::Hand)]);
        let source = find_ref(&game, A, Zone::Battlefield, WATCHER);
        let aura = find_ref(&game, A, Zone::Hand, OBJECT_AURA);
        let other = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
        let stats = |game: &Game, object| {
            let facts = current_characteristics(game.trusted_state(), &catalog, object).unwrap().unwrap();
            (facts.power, facts.toughness)
        };
        assert_eq!(stats(&game, source), (Some(4), Some(4)));
        fund_red_casts(&mut game, 1);
        submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == aura),
            vec![ChoiceInput { slot: "target_0".into(), values: vec![ChoiceValue::Target {
                target: Target::Object { object: other },
            }] }]);
        let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        resolve_stack(&mut restored);
        assert_eq!(stats(&restored, source), (Some(5), Some(5)));
        assert_eq!(stats(&restored, other), (Some(1), Some(1)));
    }

    #[test]
    fn combat_keyword_cohorts_share_only_eligible_live_abilities_after_restore() {
        use _np_rules_native::game::artifacts::continuous::{
            ContinuousModifier, HexproofQuality, QualifiedContinuousModifier, RecipientBinding,
        };
        use _np_rules_native::game::artifacts::instruction::CombatKeywordSuite;
        use _np_rules_native::game::artifacts::protection::ProtectionQuality;
        use _np_rules_native::game::events::StepPlayer;
        use _np_rules_native::game::layers::{Modifier, current_characteristics};
        for suite in [CombatKeywordSuite::BeginningCombat, CombatKeywordSuite::Upkeep] {
            let watcher = creature_def(WATCHER, "Keyword observer", &[], 3, 3, ManaColor::White, vec![],
                vec![triggered_ability(WATCHER, "share-keywords", Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Step { step: suite.step(), player: StepPlayer::Controller(PlayerRelation::Any),
                        only_first_postcombat_main: false },
                    cardinality: Cardinality::EachMember, limit: None, intervening: None,
                }, vec![Operation::ShareCombatKeywords { suite }])]);
            let base = ContinuousModifier {
                recipients: RecipientBinding::SourceObject {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
                    },
                },
                modifier: Modifier::default(),
            };
            let blue = HexproofQuality::Color { color: ManaColor::Blue };
            let modifier: QualifiedContinuousModifier = serde_json::from_value(json!({
                "base": base, "protection":[ProtectionQuality::Color(ManaColor::Red)],
                "hexproof_from_qualities":[blue],
            })).unwrap();
            let mut donor_abilities = spell_ability(CREATURE_A, vec![], vec![]);
            donor_abilities.id = format!("{CREATURE_A}:static:front:n1");
            donor_abilities.kind = AbilityKind::QualifiedContinuous { modifier };
            let donor = creature_def(CREATURE_A, "Keyword donor", &[], 2, 2, ManaColor::Green,
                vec![Keyword::Flying, Keyword::Haste, Keyword::Forestwalk, Keyword::Defender],
                vec![donor_abilities]);
            let catalog = fixture_catalog_v6(vec![
                watcher, donor, creature_def(CREATURE_B, "Neighbor", &[], 2, 2, ManaColor::White,
                    vec![Keyword::FirstStrike], vec![]),
                basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            ]);
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(WATCHER, A, Zone::Battlefield), fixture_card(CREATURE_A, A, Zone::Battlefield),
                fixture_card(CREATURE_B, B, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Library),
                fixture_card(MOUNTAIN, B, Zone::Library),
            ]);
            for _ in 0..60 {
                if !scheduler::stack(game.trusted_state()).is_empty() { break; }
                submit_matching(&mut game,
                    |action| matches!(action, Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers),
                    vec![]);
            }
            assert_eq!(scheduler::turn(game.trusted_state()).step, suite.step());
            let observer = find_ref(&game, A, Zone::Battlefield, WATCHER);
            let neighbor = find_ref(&game, B, Zone::Battlefield, CREATURE_B);
            let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            resolve_stack(&mut game);
            resolve_stack(&mut restored);
            assert_eq!(game.snapshot(), restored.snapshot());
            let state = restored.trusted_state();
            let facts = current_characteristics(state, &catalog, observer).unwrap().unwrap();
            let upkeep = suite == CombatKeywordSuite::Upkeep;
            assert!(facts.has_keyword(Keyword::Flying));
            assert_eq!(facts.has_keyword(Keyword::Haste), !upkeep);
            assert_eq!(facts.has_keyword(Keyword::Forestwalk), upkeep);
            assert!(!facts.has_keyword(Keyword::FirstStrike) && !facts.has_keyword(Keyword::Defender));
            assert_eq!(facts.protection, if upkeep { vec![ProtectionQuality::Color(ManaColor::Red)] } else { vec![] });
            assert_eq!(facts.hexproof_from_qualities, if upkeep { vec![] } else { vec![blue] });
            assert!(!facts.has_keyword(Keyword::Hexproof));
            assert!(!current_characteristics(state, &catalog, neighbor).unwrap().unwrap().has_keyword(Keyword::Flying));
        }
    }
