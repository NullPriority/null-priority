//! Existing lowering contract witnesses within the library unit-test target.

    use super::*;

    #[test]
    fn enchanted_fight_keyword_evidence_requires_an_executable_fight_operation() {
        let mut ability = AbilityDefinition {
            id: "aura:fight".into(),
            kind: AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
            targets: vec![], target_groups: vec![], instructions: vec![],
            costs: None, modes: vec![], mode_count: None, min_modes: None,
            max_modes: None, allow_repeat_modes: false,
        };
        for target in [None, Some(0)] {
            ability.instructions = vec![Operation::FightWithEnchantedCreature { target }];
            assert!(collect_lowered_keyword_evidence(std::slice::from_ref(&ability), &[]).unwrap().has_fight);
        }
        ability.instructions = vec![Operation::Damage { target: 0, amount: 2 }];
        assert!(!collect_lowered_keyword_evidence(&[ability], &[]).unwrap().has_fight);
    }
    use serde_json::json;

    const ORACLE_ID: &str = "00000000-0000-0000-0000-000000000001";

    #[test]
    fn explore_observer_requires_controller_and_exact_occurrence() {
        let mut ability = AbilityIR {
            event: "creature.explores".into(),
            active_zone: "battlefield".into(),
            capability_dependencies: ["trigger.event.creature_explores", "trigger.event.normalized_public_action",
                "trigger.placement.apnap", "counter.producer.fixed_event_trigger"]
                .into_iter().map(str::to_owned).collect(),
            coverage: vec!["current_ability_fragment_required".into(),
                "trigger-event-normalized-public-action".into()],
            event_condition: Some(json!({"field":"controller","op":"eq","value":"$source.controller"})),
            effects: vec![json!({"op":"place_counters","card":"$source.zone_object",
                "source":"$source","counter":"+1/+1","amount":1})],
            ..Default::default()
        };
        assert!(lower_library_action_trigger(6, &ability).is_ok());
        assert!(lower_library_action_trigger(5, &ability).is_err());
        ability.event_condition.as_mut().unwrap()["result"] = json!("land_revealed");
        assert!(lower_library_action_trigger(6, &ability).is_err());
        ability.event_condition = Some(json!({"field":"player","op":"eq","value":"$source.controller"}));
        assert!(lower_library_action_trigger(6, &ability).is_err());
    }

    #[test]
    fn opponent_top_reveal_uses_its_exact_cast_timing_in_ability_lowering() {
        use _np_rules_native::game::events::Timing;
        let record = base_record("Top reveal fixture", "Enchantment", Some("{4}{G}{G}"));
        let mut program = base_program();
        program.faces[0].type_line = record.type_line.clone();
        let mut ability = AbilityIR {
            key: format!("{ORACLE_ID}:trigger:front:n1"),
            ability_id: "trigger:front:n1".into(),
            face_id: Some("front".into()),
            event: "spell.cast".into(),
            active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            effects: vec![json!({"op":"reveal_controller_library_top_for_placement","schema_version":1,
                "player":"$controller","required_type":"creature","entry_optional":false,"fallback":"optional_bottom"})],
            event_condition: Some(json!({"field":"controller","op":"ne","value":"$source.controller"})),
            capability_dependencies: ["effect.choice.optional_fixed", "library.select.battlefield_controller",
                "library.select.fixed_controller", "trigger.effect.fixed_event",
                "trigger.event.normalized_spell_cast", "trigger.placement.apnap"]
                .into_iter().map(str::to_owned).collect(),
            coverage: vec!["current_ability_fragment_required".into(), "trigger-event-normalized-spell-cast".into(),
                "fixed-typed-event-effect-trigger".into()],
            ..Default::default()
        };
        let ctx = LoweringContext::new(&record, &program, 6);
        let header = validate_header(&record, &program, 6).unwrap();
        let lower = |ability: &AbilityIR| lower_single_ability(
            &ctx, ability, &header, &mut None, &mut None, &mut vec![],
        );
        let lowered = lower(&ability).unwrap().ability.unwrap();
        let AbilityKind::Triggered { event } = lowered.kind else { panic!("missing opponent trigger"); };
        assert_eq!(event.subscriptions()[0].timing, Timing::opponent_casts_a_spell());
        assert!(matches!(lowered.instructions.as_slice(), [Operation::Library {
            instruction: LibraryInstruction::RevealCreatureOtherwiseMayBottom,
        }]));
        ability.event_condition.as_mut().unwrap()["op"] = json!("eq");
        assert!(lower(&ability).is_err());
    }

    #[test]
    fn library_action_trigger_requires_exact_controller_and_pair() {
        use _np_rules_native::game::events::{LibraryTiming, Timing};

        let controller = json!({"field":"player","op":"eq","value":"$source.controller"});
        let mut ability = AbilityIR {
            event: "player.scried".into(),
            active_zone: "battlefield".into(),
            effects: vec![json!({"op":"bounce","card":"$source"})],
            coverage: vec!["current_ability_fragment_required".into(),
                "trigger-event-normalized-public-action".into()],
            event_condition: Some(controller.clone()),
            ..Default::default()
        };
        let check = |ability: &AbilityIR, expected| {
            let AbilityKind::Triggered { event } = lower_library_action_trigger(6, ability).unwrap()
            else { panic!("library action must be triggered") };
            assert!(event.is_closed());
            assert!(matches!(event.subscriptions()[0].timing,
                Timing::Library { action, .. } if action == expected));
        };
        check(&ability, LibraryTiming::ScryPlayer);
        ability.trigger_limit = Some(json!({"kind":"once_per_turn","schema_version":1}));
        assert!(lower_library_action_trigger(6, &ability).is_err());
        ability.capability_dependencies.push("trigger.usage.once_per_turn".into());
        let AbilityKind::Triggered { event } = lower_library_action_trigger(6, &ability).unwrap()
        else { panic!("expected scry subscription") };
        assert_eq!(
            event.subscriptions()[0].limit,
            Some(_np_rules_native::game::events::UsageLimit::OncePerTurnLiveIncarnation)
        );
        ability.trigger_limit.as_mut().unwrap()["schema_version"] = json!(2);
        assert!(lower_library_action_trigger(6, &ability).is_err());
        ability.trigger_limit = None;
        assert!(lower_library_action_trigger(5, &ability).is_err());
        ability.event = "player.surveilled".into();
        check(&ability, LibraryTiming::SurveilPlayer);
        ability.active_zone = "graveyard".into();
        assert!(lower_library_action_trigger(6, &ability).is_err());
        ability.active_zone = "battlefield".into();
        ability.event = "player.scried".into();
        ability.coverage.push("fixed_multi_event_subscription".into());
        assert!(lower_library_action_trigger(6, &ability).is_err());
        ability.event_condition = Some(json!({"event_subscriptions":[
            {"event":"player.scried","condition":controller},
            {"event":"player.surveilled","condition":controller}
        ]}));
        check(&ability, LibraryTiming::ScryOrSurveilPlayer);
        ability.coverage.pop();
        assert!(lower_library_action_trigger(6, &ability).is_err());
        ability.capability_dependencies.push("trigger.subscription.fixed_multi_event".into());
        check(&ability, LibraryTiming::ScryOrSurveilPlayer);
        ability.event_condition.as_mut().unwrap()["event_subscriptions"][1]["condition"]["op"] = json!("ne");
        assert!(lower_library_action_trigger(6, &ability).is_err());
    }

    #[test]
    fn graveyard_surveil_subscription_requires_the_original_owners_action() {
        use _np_rules_native::game::events::{LibraryTiming, SourceRoster, Timing};
        let mut ability = AbilityIR {
            event: "player.surveilled".into(),
            active_zone: "graveyard".into(),
            effects: vec![json!({"op":"offer_optional_mana_payment"})],
            coverage: vec!["trigger-event-normalized-public-action".into()],
            capability_dependencies: [
                "trigger.event.normalized_public_action", "trigger.effect.fixed_event",
                "trigger.placement.apnap",
            ].into_iter().map(String::from).collect(),
            event_condition: Some(json!({"field":"player","op":"eq","value":"$source.owner"})),
            ..Default::default()
        };
        let AbilityKind::Triggered { event } = lower_library_action_trigger(6, &ability).unwrap()
        else { panic!("expected graveyard surveil subscription") };
        assert!(event.is_closed());
        assert_eq!(event.subscriptions()[0].source, SourceRoster::Graveyard);
        assert!(matches!(event.subscriptions()[0].timing, Timing::Library {
            action: LibraryTiming::SurveilPlayer, ..
        }));
        ability.event_condition.as_mut().unwrap()["value"] = json!("$source.controller");
        assert!(lower_library_action_trigger(6, &ability).is_err());
    }

    #[test]
    fn opponent_own_library_search_requires_divergent_player_and_exact_search_roles() {
        use _np_rules_native::game::artifacts::trigger::PlayerRelation;
        use _np_rules_native::game::events::{LibraryTiming, Timing};

        let mut ability = AbilityIR {
            event: "library.searched".into(),
            active_zone: "battlefield".into(),
            effects: vec![json!({"op":"life","delta":1,"player":"$controller"})],
            coverage: vec!["current_ability_fragment_required".into(),
                "trigger-event-normalized-public-action".into()],
            capability_dependencies: [
                "trigger.event.opponent_own_library_search",
                "trigger.event.normalized_public_action",
                "trigger.placement.apnap",
            ].into_iter().map(String::from).collect(),
            event_condition: Some(json!({"field":"player","op":"ne","value":"$source.controller"})),
            ..Default::default()
        };
        let AbilityKind::Triggered { event } = lower_library_action_trigger(6, &ability).unwrap()
        else { panic!("expected search result subscription") };
        assert!(event.is_closed());
        assert!(matches!(event.subscriptions()[0].timing, Timing::Library {
            action: LibraryTiming::OwnLibrarySearcher, player: PlayerRelation::Opponent,
        }));
        ability.event_condition.as_mut().unwrap()["op"] = json!("eq");
        assert!(lower_library_action_trigger(6, &ability).is_err());
        ability.event_condition.as_mut().unwrap()["op"] = json!("ne");
        ability.capability_dependencies.remove(0);
        assert!(lower_library_action_trigger(6, &ability).is_err());
    }

    #[test]
    fn upkeep_components_preserve_timing_and_reject_sibling_fields() {
        let record = base_record("Upkeep", "Enchantment", Some("{2}{W}"));
        let mut program = base_program();
        program.faces[0].type_line = record.type_line.clone();
        let rows: Vec<AbilityIR> = serde_json::from_str(r#"[
  {
    "event": "upkeep_start",
    "active_zone": "battlefield",
    "ability_id": "trigger:front:n1",
    "coverage": [
      "generated_oracle_ir",
      "triggered_ability",
      "current_ability_fragment_required",
      "upkeep-trigger",
      "intervening-if",
      "life-loss-last-turn",
      "create-token",
      "summoning-sickness",
      "cr-111-1",
      "cr-111-2",
      "cr-119-3",
      "cr-120-3",
      "cr-302-6",
      "cr-503-1",
      "cr-603-2",
      "cr-603-4"
    ],
    "capability_dependencies": [
      "trigger.upkeep.if_lost_life_last_turn_soldier_token"
    ],
    "effects": [
      {
        "op": "first_response_upkeep_life_lost_token",
        "player": "$controller",
        "version": 1
      }
    ]
  },
  {
    "event": "upkeep_start",
    "active_zone": "battlefield",
    "ability_id": "trigger:front:n1",
    "coverage": [
      "generated_oracle_ir",
      "triggered_ability",
      "current_ability_fragment_required",
      "upkeep-trigger",
      "discard",
      "simultaneous-choice",
      "shared-card-type",
      "life-loss",
      "cr-101-4-apnap",
      "cr-603-2-triggered-abilities",
      "cr-701-8-discard"
    ],
    "capability_dependencies": [
      "trigger.upkeep.each_player_discards_shared_type_life_loss"
    ],
    "effects": [
      {
        "op": "creeping_dread_upkeep_discard_match_life_loss",
        "player": "$controller",
        "version": 1
      }
    ]
  },
  {
    "event": "upkeep_start",
    "active_zone": "battlefield",
    "ability_id": "trigger:front:n1",
    "coverage": [
      "generated_oracle_ir",
      "triggered_ability",
      "current_ability_fragment_required",
      "upkeep-trigger",
      "look-top-library",
      "private-hidden-info",
      "optional-put-land-battlefield",
      "not-a-land-play",
      "cr-305-1-land-play",
      "cr-401-1-library",
      "cr-503-1-upkeep",
      "cr-603-2-triggered-ability",
      "cr-603-3-stack-trigger"
    ],
    "capability_dependencies": [
      "trigger.upkeep_look_top_may_put_land_onto_battlefield"
    ],
    "effects": [
      {
        "op": "into_the_wilds_upkeep_top_land",
        "player": "$controller",
        "version": 1
      }
    ]
  },
  {
    "event": "upkeep_start",
    "active_zone": "battlefield",
    "ability_id": "trigger:front:n1",
    "coverage": [
      "generated_oracle_ir",
      "triggered_ability",
      "current_ability_fragment_required",
      "upkeep-trigger",
      "life-loss",
      "opponent-life-threshold",
      "resolution-time-check",
      "cr-119-3",
      "cr-503-1",
      "cr-603-2",
      "cr-608-2h"
    ],
    "capability_dependencies": [
      "trigger.upkeep.lose_life_unless_opponent_ten_or_less"
    ],
    "effects": [
      {
        "op": "vampire_lacerator_upkeep_life_loss",
        "player": "$controller",
        "version": 1
      }
    ]
  }
]"#).unwrap();
        for (index, mut ability) in rows.into_iter().enumerate() {
            ability.key = format!("{ORACLE_ID}:trigger:front:n1");
            let lower = |ab: &AbilityIR, version| {
                let ctx = LoweringContext::new(&record, &program, version).for_ability(ab).unwrap();
                lower_fixed_upkeep(&ctx, ab, &mut Vec::new())
            };
            let definition = lower(&ability, 6).unwrap();
            assert!(matches!(definition.kind, AbilityKind::Triggered {
                event: TriggerEvent::Subscription(ref sub)
            } if sub.intervening.is_some() == (index == 0)));
            assert!(lower(&ability, 5).is_err());
            ability.effects[0]["extra"] = json!(true);
            assert!(lower(&ability, 6).is_err());
            ability.effects[0].as_object_mut().unwrap().remove("extra");
            ability.capability_dependencies.clear();
            assert!(lower(&ability, 6).is_err());
        }
    }

    #[test]
    fn mana_loss_conversion_requires_the_captured_printed_color_and_scope() {
        use _np_rules_native::game::artifacts::ManaColor;
        let cases = [
            (r##"Omnath, Locus of the Void"##, r##"Omnath gets +1/+1 for each unspent mana you have.
If you would lose unspent mana, that mana becomes colorless instead.
Landfall — Whenever a land you control enters, add {C}{C}."##,
                "5f91d99d4892a427b59b22e78aa0aa08dd313da6faf871da620562c911e0a0ac", (50, 118, 2), "colorless", ManaColor::Colorless),
            (r##"Ozai, the Phoenix King"##, r##"Trample, firebending 4, haste
If you would lose unspent mana, that mana becomes red instead.
Ozai has flying and indestructible as long as you have six or more unspent mana."##,
                "670f027886cfbb0fd2ee9181411ccdabcff1f5f22ce6b1bbe2be3bfd817fec1d", (30, 92, 2), "red", ManaColor::Red),
            (r##"Horizon Stone"##, r##"If you would lose unspent mana, that mana becomes colorless instead."##,
                "f2177dbbd79a5a34ebc93f9c23d1496aad8058710354bb2b7cd48a12e4edf98b", (0, 68, 1), "colorless", ManaColor::Colorless),
            (r##"Kruphix, God of Horizons"##, r##"Indestructible
As long as your devotion to green and blue is less than seven, Kruphix isn't a creature.
You have no maximum hand size.
If you would lose unspent mana, that mana becomes colorless instead."##,
                "5ff630c618b6c36316ac5c2dc45e9afe734d46bcdd790fc038f235d9d95996f9", (135, 203, 4), "colorless", ManaColor::Colorless),
        ];
        for (name, text, pin, (start, end, line), word, color) in cases {
            let record = CardRecord { oracle_id: "retention".into(), name: name.into(),
                layout: "normal".into(), oracle_text: text.into(), ..Default::default() };
            let mut program = CardProgram {
                oracle_id: record.oracle_id.clone(),
                oracle_source_hash: pin.into(),
                faces: vec![crate::lowering::input::FaceIR {
                    face_id: "front".into(), oracle_text_hash: Some(pin.into()), ..Default::default()
                }],
                abilities: vec![AbilityIR {
                    ability_id: format!("static:front:n{line}"), face_id: Some("front".into()),
                    event: "mana.step.retention".into(), active_zone: "battlefield".into(),
                    trust_level: "trusted".into(),
                    provenance: serde_json::json!({"source_span":{"start":start,"end":end,"line":line}}),
                    coverage: vec!["current_ability_fragment_required".into(), "runtime_static_handler".into()],
                    capability_dependencies: vec!["mana.pool.static_color_retention".into()],
                    handlers: vec![serde_json::json!({
                        "event":"mana.step.retention", "handler_id":"rule.mana.step-color-retention.v1",
                        "schema_version":1, "mode":format!("controller_replaces_loss_with_{word}"),
                    })], ..Default::default()
                }], ..Default::default()
            };
            let check = |program: &CardProgram| {
                let ability = &program.abilities[0];
                lower_mana_conversion(&LoweringContext::new(&record, program, 6).for_ability(ability).unwrap(), ability)
            };
            assert_eq!(check(&program).unwrap(), Some(AbilityKind::ConvertControllerManaLoss { color }));
            program.abilities[0].handlers[0]["scope"] = serde_json::json!("all_players");
            assert!(check(&program).is_err());
        }
    }

    #[test]
    fn mana_retention_rejects_conversion_mixed_modes_and_extra_effects() {
        let mut ability = AbilityIR {
            event: "mana.step.retention".into(),
            active_zone: "battlefield".into(),
            handlers: vec![json!({
                "event":"mana.step.retention", "handler_id":"rule.mana.step-color-retention.v1",
                "schema_version":1, "color":"R"
            })],
            coverage: vec!["current_ability_fragment_required".into(),"runtime_static_handler".into()],
            ..Default::default()
        };
        assert!(matches!(lower_mana_step_retention(6, &ability),
            Ok(AbilityKind::RetainControllerMana { color: _np_rules_native::game::artifacts::ManaColor::Red })));
        assert!(lower_mana_step_retention(5, &ability).is_err());
        ability.handlers[0]["mode"] = json!("all_players_keep_mana");
        assert!(lower_mana_step_retention(6, &ability).is_err());
        ability.handlers[0].as_object_mut().unwrap().remove("color");
        assert!(matches!(lower_mana_step_retention(6, &ability), Ok(AbilityKind::RetainAllPlayersMana)));
        ability.effects.push(json!({"op":"draw"}));
        assert!(lower_mana_step_retention(6, &ability).is_err());
        ability.effects.clear();
        ability.handlers[0]["mode"] = json!("controller_replaces_loss_with_colorless");
        assert!(lower_mana_step_retention(6, &ability).is_err());
    }

    fn hash_64(ch: char) -> String {
        std::iter::repeat_n(ch, 64).collect()
    }

    pub(super) fn base_record(name: &str, type_line: &str, mana_cost: Option<&str>) -> CardRecord {
        CardRecord {
            oracle_id: ORACLE_ID.to_string(),
            name: name.to_string(),
            layout: "normal".to_string(),
            type_line: type_line.to_string(),
            mana_cost: mana_cost.map(str::to_string),
            colors: vec![],
            color_identity: vec![],
            keywords: vec![],
            power: None,
            toughness: None,
            loyalty: None,
            defense: None,
            commander_legal: true,
            faces: vec![],
            oracle_text: String::new(),
            ..CardRecord::default()
        }
    }

    pub(super) fn base_program() -> CardProgram {
        CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            compiler_version: "oracle-ir-v2".to_string(),
            trust_level: "trusted".to_string(),
            requires_arbiter: false,
            abilities: vec![],
            residuals: vec![],
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                name: "Test".to_string(),
                type_line: "Artifact".to_string(),
                ..FaceIR::default()
            }],
            oracle_source_hash: hash_64('a'),
            rulings_source_hash: hash_64('b'),
            fingerprint: hash_64('c'),
        }
    }


    #[test]
    fn paired_toughness_assignment_preserves_modifier_and_rejects_wrong_scope() {
        {
            let record = base_record("Assignment", "Enchantment - Aura", Some("{2}{W}"));
            let mut program = base_program();
            program.faces[0].type_line = record.type_line.clone();
            let ctx = LoweringContext::new(&record, &program, 6);
            let mut ability: AbilityIR = serde_json::from_str(r#"
                {"event":"characteristics.evaluate","active_zone":"battlefield","coverage":["generated_oracle_ir","runtime_static_handler",
                "fixed_static_declaration_grant"],"capability_dependencies":["combat.damage.assignment.toughness","continuous.attached.fixed_characteristics"],
                "handlers":[{"condition":{"relation":"source_attached_object","types_all":["creature"]},"event":"characteristics.evaluate",
                "handler_id":"continuous.attached.fixed-characteristics.v1","modifier":{"add_abilities":[],"add_ability_fragments":
                [],"add_rules_text":[],"base_power":null,"base_toughness":null,"color_operations":[],"power":0,"quantity":
                null,"quantity_power":0,"quantity_toughness":0,"remove_abilities":[],"remove_all_abilities":false,"toughness":
                2,"type_operations":[]},"schema_version":1},{"event":"characteristics.evaluate","fragment":{"kind":"toughness_assignment_rule",
                "value":{"during_controller_turn":false,"predicate":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":
                null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,
                "subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":["creature"],"types_any":[],
                "zones":["battlefield"]},"schema_version":1,"scope":"attached","toughness_greater_than_power":false}},"handler_id":
                "ability.static.toughness-assignment.v1","schema_version":1}]}
                "#).unwrap();
            let (primary, secondary) = lower_toughness_pair(&ctx, &ability).unwrap().unwrap();
            assert!(matches!(primary, AbilityKind::Continuous { .. } | AbilityKind::QualifiedContinuous { .. }));
            assert!(matches!(secondary, AbilityKind::ToughnessAssignment { .. }));
            assert!(lower_toughness_pair(&LoweringContext::new(&record, &program, 5), &ability).is_err());
            ability.handlers[1]["fragment"]["value"]["scope"] = json!("all");
            assert!(lower_toughness_pair(&ctx, &ability).is_err());
            ability.handlers[1]["fragment"]["value"]["scope"] = json!("attached");
            ability.modes.push(json!({}));
            assert!(lower_toughness_pair(&ctx, &ability).is_err());
        }
        {
            let record = base_record("Assignment", "Creature", Some("{2}{W}"));
            let mut program = base_program();
            program.faces[0].type_line = record.type_line.clone();
            let ctx = LoweringContext::new(&record, &program, 6);
            let mut ability: AbilityIR = serde_json::from_str(r#"
                {"event":"characteristics.evaluate","active_zone":"battlefield","coverage":["generated_oracle_ir","runtime_static_handler",
                "fixed_static_declaration_grant"],"capability_dependencies":["combat.attack.defender_permission","combat.damage.assignment.toughness",
                "continuous.ability.fixed_query_grant"],"handlers":[{"condition":{"exclude_source":false,"predicate":{"colors_all":
                [],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":
                ["defender"],"known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":
                null,"types_all":["creature"],"types_any":[],"zones":["battlefield"]},"target_controller":"source_controller"},
                "event":"characteristics.evaluate","handler_id":"continuous.ability.fixed-query-grant.v1","modifier":{"add_abilities":
                [],"add_ability_fragments":[{"kind":"defender_attack_permission","value":{"schema_version":1}}]},"schema_version":
                1},{"event":"characteristics.evaluate","fragment":{"kind":"toughness_assignment_rule","value":{"during_controller_turn":
                false,"predicate":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":
                [],"include_phased_out":false,"keywords_all":["defender"],"known_to_actor":null,"owner":null,"subtypes_all":
                [],"supertypes_all":[],"tapped":null,"token":null,"types_all":["creature"],"types_any":[],"zones":["battlefield"]},
                "schema_version":1,"scope":"controller","toughness_greater_than_power":false}},"handler_id":"ability.static.toughness-assignment.v1",
                "schema_version":1}]}
                "#).unwrap();
            let (primary, secondary) = lower_toughness_pair(&ctx, &ability).unwrap().unwrap();
            assert!(matches!(primary, AbilityKind::Continuous { .. } | AbilityKind::QualifiedContinuous { .. }));
            assert!(matches!(secondary, AbilityKind::ToughnessAssignment { .. }));
            assert!(lower_toughness_pair(&LoweringContext::new(&record, &program, 5), &ability).is_err());
            ability.handlers[1]["fragment"]["value"]["scope"] = json!("all");
            assert!(lower_toughness_pair(&ctx, &ability).is_err());
            ability.handlers[1]["fragment"]["value"]["scope"] = json!("controller");
            ability.modes.push(json!({}));
            assert!(lower_toughness_pair(&ctx, &ability).is_err());
        }
    }

    #[test]
    fn header_supports_compound_lands_and_v6_complex_mana_costs() {
        let artifact_land = base_record("Seat", "Artifact Land", None);
        let program = base_program();
        assert_eq!(
            lower_card_record(&artifact_land, &program, 5).status,
            CardStatus::BlockedNative
        );
        let lowered = lower_card_record(&artifact_land, &program, 6);
        assert_eq!(lowered.status, CardStatus::Lowered);
        let card = lowered.card.unwrap();
        assert_eq!(card.card_types, vec![CardType::Land, CardType::Artifact]);
        assert!(card.mana_cost.is_none());

        let ench_land = base_record("Urza's Saga Test", "Enchantment Land", None);
        let lowered_ench = lower_card_record(&ench_land, &program, 6);
        assert_eq!(lowered_ench.status, CardStatus::Lowered);
        assert_eq!(
            lowered_ench.card.unwrap().card_types,
            vec![CardType::Land, CardType::Enchantment]
        );

        let mut hybrid = base_record(
            "Hybrid Creature",
            "Creature — Human",
            Some("{1}{W/U}{2/R}{G/P}{S}"),
        );
        hybrid.power = Some("2".to_string());
        hybrid.toughness = Some("2".to_string());
        hybrid.colors = vec![
            "W".to_string(),
            "U".to_string(),
            "R".to_string(),
            "G".to_string(),
        ];
        hybrid.color_identity = hybrid.colors.clone();
        assert_eq!(
            lower_card_record(&hybrid, &program, 5).status,
            CardStatus::BlockedNative
        );
        assert_eq!(
            lower_card_record(&hybrid, &program, 6).status,
            CardStatus::Lowered
        );

        let bad_mana = base_record("Bad Mana", "Artifact", Some("{2}{Z}"));
        assert_eq!(
            lower_card_record(&bad_mana, &program, 6).status,
            CardStatus::BlockedNative
        );
    }

    #[test]
    fn header_supports_kindred_and_rejects_unsupported_combinations() {
        let program = base_program();
        let kindred = base_record("Tribal Artifact", "Kindred Artifact", Some("{2}"));
        assert_eq!(
            lower_card_record(&kindred, &program, 5).status,
            CardStatus::BlockedNative
        );
        let proj = lower_card_record(&kindred, &program, 6);
        assert_eq!(proj.status, CardStatus::Lowered);
        let kindred_types = proj.card.unwrap().card_types;
        assert_eq!(kindred_types.len(), 2);
        assert!(kindred_types.contains(&CardType::Artifact));
        assert!(kindred_types.contains(&CardType::Kindred));

        let kindred_instant =
            base_record("Tribal Instant", "Kindred Instant — Goblin", Some("{R}"));
        assert_eq!(
            lower_card_record(&kindred_instant, &program, 5).status,
            CardStatus::BlockedNative
        );
        let proj_spell = lower_card_record(&kindred_instant, &program, 6);
        assert_eq!(proj_spell.status, CardStatus::BlockedNative);
        assert!(proj_spell.card_issue.unwrap().contains("casting program"));

        let kindred_only = base_record("Bare Kindred", "Kindred", Some("{1}"));
        assert_eq!(
            lower_card_record(&kindred_only, &program, 6).status,
            CardStatus::BlockedNative
        );

        let snow_instant = base_record("Snow Bolt", "Snow Instant", Some("{R}"));
        assert!(validate_header(&snow_instant, &program, 6).is_ok());
        assert!(validate_header(&snow_instant, &program, 5).is_ok());
        assert!(validate_header(&snow_instant, &program, 4).is_err());

        let world_ench = base_record("Concordant", "World Enchantment", Some("{G}"));
        assert_eq!(
            lower_card_record(&world_ench, &program, 6).status,
            CardStatus::Lowered
        );
        assert_eq!(
            lower_card_record(&world_ench, &program, 5).status,
            CardStatus::BlockedNative
        );
    }

    #[test]
    fn upstream_and_residuals_fail_closed() {
        let mut record = base_record("Vanilla", "Creature — Bear", Some("{1}{G}"));
        record.power = Some("2".to_string());
        record.toughness = Some("2".to_string());
        record.colors = vec!["G".to_string()];
        record.color_identity = vec!["G".to_string()];

        let mut with_residual = base_program();
        with_residual.residuals.push(json!({"kind": "uncompiled"}));
        let proj = lower_card_record(&record, &with_residual, 6);
        assert_eq!(proj.status, CardStatus::BlockedUpstream);
        assert!(proj.card.is_none());
        assert!(proj.card_issue.unwrap().contains("residual"));

        let mut untrusted = base_program();
        untrusted.trust_level = "review".to_string();
        assert_eq!(
            lower_card_record(&record, &untrusted, 6).status,
            CardStatus::BlockedUpstream
        );

        let mut arbiter = base_program();
        arbiter.requires_arbiter = true;
        assert_eq!(
            lower_card_record(&record, &arbiter, 6).status,
            CardStatus::BlockedUpstream
        );
    }

    #[test]
    fn multi_face_header_scopes_primary_and_fails_closed_on_secondary() {
        let front = FaceIR {
            face_id: "front".to_string(),
            name: "Day Bear".to_string(),
            type_line: "Creature — Bear".to_string(),
            mana_cost: Some("{1}{G}".to_string()),
            power: Some("2".to_string()),
            toughness: Some("2".to_string()),
            ..FaceIR::default()
        };
        let back_clean = FaceIR {
            face_id: "back".to_string(),
            name: "Night Bear".to_string(),
            type_line: "Creature — Bear".to_string(),
            ..FaceIR::default()
        };
        let mut record = base_record(
            "Day Bear // Night Bear",
            "Creature — Bear // Creature — Bear",
            Some("{1}{G}"),
        );
        record.layout = "transform".to_string();
        record.colors = vec!["G".to_string()];
        record.color_identity = vec!["G".to_string()];
        record.faces = vec![front.clone(), back_clean.clone()];

        let mut program = base_program();
        program.faces = vec![front.clone(), back_clean.clone()];
        let ok = lower_card_record(&record, &program, 6);
        assert_eq!(ok.status, CardStatus::Lowered);

        // Missing printed faces metadata fails closed.
        let mut missing_record_faces = record.clone();
        missing_record_faces.faces.clear();
        assert_eq!(
            lower_card_record(&missing_record_faces, &program, 6).status,
            CardStatus::BlockedNative
        );

        // Secondary face carrying oracle text fails closed.
        let mut back_with_text = back_clean.clone();
        back_with_text.oracle_text = "Flying".to_string();
        let mut record_text = record.clone();
        record_text.faces = vec![front.clone(), back_with_text.clone()];
        let mut prog_text = program.clone();
        prog_text.faces = vec![front.clone(), back_with_text];
        let blocked_text = lower_card_record(&record_text, &prog_text, 6);
        assert_eq!(blocked_text.status, CardStatus::BlockedNative);
        assert!(blocked_text.card_issue.unwrap().contains("secondary face"));

        // Secondary face carrying an untrusted/empty ability fails closed.
        let mut prog_ability = program.clone();
        prog_ability.abilities.push(AbilityIR {
            key: format!("{ORACLE_ID}:static:back:n1"),
            ability_id: "static:back:n1".to_string(),
            face_id: Some("back".to_string()),
            event: "continuous".to_string(),
            active_zone: "battlefield".to_string(),
            ..AbilityIR::default()
        });
        let blocked_ab = lower_card_record(&record, &prog_ability, 6);
        assert_eq!(blocked_ab.status, CardStatus::BlockedUpstream);
        assert!(blocked_ab.card.is_none());
        assert!(
            !blocked_ab
                .card_issue
                .unwrap()
                .contains("lacks a verified primary face")
        );
    }

    #[test]
    fn recover_keyword_closes_for_captured_grim_harvest_only_with_its_exact_trigger() {
        let mut record = base_record("Grim Harvest", "Instant", Some("{1}{B}"));
        record.oracle_id = "231ca538-b277-4c12-979f-57640a0e87f0".into();
        record.colors = vec!["B".into()];
        record.color_identity = vec!["B".into()];
        record.keywords = vec!["Recover".into()];
        record.oracle_text = "Return target creature card from your graveyard to your hand.\nRecover {2}{B} (When a creature is put into your graveyard from the battlefield, you may pay {2}{B}. If you do, return this card from your graveyard to your hand. Otherwise, exile this card.)".into();
        let mut program = base_program();
        program.oracle_id = record.oracle_id.clone();
        program.faces[0].name = record.name.clone();
        program.faces[0].type_line = record.type_line.clone();
        // Material descriptor fields from the captured Grim Harvest CardProgram.
        program.abilities = serde_json::from_str(r#"
        [
          {
            "ability_id": "spell:front",
            "face_id": "front",
            "key": "231ca538-b277-4c12-979f-57640a0e87f0:spell:front",
            "active_zone": "stack",
            "event": "resolve",
            "destination": "graveyard",
            "event_condition": null,
            "capability_dependencies": ["card.return.own_graveyard_to_owner_hand", "target.revalidate_resolution"],
            "coverage": ["generated_oracle_ir", "spell_resolution", "return-to-owner-hand", "cr-115-targets"],
            "effects": [
              {
                "card": "$target.0",
                "op": "return_graveyard_card_to_owner_hand"
              }
            ],
            "target_schema": {
              "categories": ["card"],
              "count": 1,
              "owner_relation": "you",
              "types_any": ["creature"],
              "zones": ["graveyard"]
            },
            "provenance": {
              "source_span": {
                "end": 61,
                "line": 1,
                "start": 0
              },
              "template_id": "return-target-creature-card-from-own-graveyard-v1",
              "face_id": "front"
            }
          },
          {
            "ability_id": "trigger:front:n2",
            "face_id": "front",
            "key": "231ca538-b277-4c12-979f-57640a0e87f0:trigger:front:n2",
            "active_zone": "graveyard",
            "event": "creature.dies",
            "destination": null,
            "event_condition": {
              "field": "owner",
              "op": "eq",
              "value": "$source.owner"
            },
            "capability_dependencies": ["effect.choice.optional_fixed_mana_payment", "keyword.recover.fixed_mana", "trigger.event.normalized_zone_change", "zone.change.destination_replacement", "zone.move.recover_source"],
            "coverage": ["generated_oracle_ir", "triggered_ability", "current_ability_fragment_required", "recover-fixed-mana", "trigger-event-normalized-zone-change", "cr-603-handling-triggered-abilities"],
            "effects": [
              {
                "cost": {
                  "B": 1,
                  "C": 0,
                  "G": 0,
                  "GENERIC": 2,
                  "R": 0,
                  "U": 0,
                  "W": 0
                },
                "op": "offer_optional_mana_payment",
                "player": "$controller",
                "recover": {
                  "kind": "recover_fixed_mana",
                  "payment": {
                    "amount": 1,
                    "kind": "mana",
                    "predicate": null,
                    "requirements": {
                      "B": 1,
                      "C": 0,
                      "G": 0,
                      "GENERIC": 2,
                      "R": 0,
                      "U": 0,
                      "W": 0
                    },
                    "schema_version": 2
                  },
                  "schema_version": 1
                },
                "schema_version": 12
              }
            ],
            "target_schema": null,
            "provenance": {
              "source_span": {
                "end": 253,
                "line": 2,
                "start": 62
              },
              "template_id": "recover-fixed-mana-v1",
              "face_id": "front"
            }
          }
        ]
        "#).unwrap();

        let projection = lower_card_record(&record, &program, 6);
        let card = projection.card.expect(
            &format!("{:?} {:?}", projection.card_issue, projection.findings),
        );
        let recover = card.abilities.iter().find(|ability| ability.is_recover_trigger()).unwrap();
        assert!(matches!(
            recover.instructions.as_slice(),
            [Operation::OfferOptionalManaPayment {
                price: ManaCost { generic: 2, colored: [0, 0, 1, 0, 0, 0] },
                ..
            }]
        ));

        let mut wrong_owner = program.clone();
        wrong_owner.abilities[1].event_condition.as_mut().unwrap()["value"] =
            json!("$source.controller");
        assert!(lower_card_record(&record, &wrong_owner, 6).card.is_none());

        let mut wrong_price = record.clone();
        wrong_price.oracle_text = wrong_price.oracle_text.replace("Recover {2}{B}", "Recover {1}{B}");
        assert!(lower_card_record(&wrong_price, &program, 6).card.is_none());

        program.abilities.pop();
        let missing = lower_card_record(&record, &program, 6);
        assert!(missing.card_issue.unwrap().contains("keyword closure"));
    }

    #[test]
    fn qualified_landwalk_headings_supply_the_exact_missing_keyword_only() {
        let headings = "Flying\nSnow forestwalk (This creature can't be blocked as long as defending player controls a snow Forest.)\nSnow swampwalk\nSnow landwalk";
        assert_eq!(printed_qualified_landwalks(headings).collect::<Vec<_>>(),
            ["snow forestwalk", "snow swampwalk", "snow landwalk"]);
        assert!(printed_qualified_landwalks("Whenever you attack, target creature gains snow forestwalk.\nForests you control have snow landwalk.\nForestwalk").next().is_none());
    }

    #[test]
    fn keyword_closure_matching_fails_closed_on_mismatch() {
        let mut record = base_record("Bear", "Creature — Bear", Some("{1}{G}"));
        record.power = Some("2".to_string());
        record.toughness = Some("2".to_string());
        record.keywords = vec!["Flying".to_string()];
        let program = base_program();
        let proj = lower_card_record(&record, &program, 6);
        assert_eq!(proj.status, CardStatus::BlockedNative);
        assert!(proj.card_issue.unwrap().contains("keyword closure"));
    }

    #[test]
    fn multi_face_transform_face_name_ids_scope_primary_and_reject_mismatches() {
        let front = FaceIR {
            face_id: "Day Bear".to_string(),
            name: "Day Bear".to_string(),
            type_line: "Creature — Bear".to_string(),
            mana_cost: Some("{1}{G}".to_string()),
            power: Some("2".to_string()),
            toughness: Some("2".to_string()),
            ..FaceIR::default()
        };
        let back_clean = FaceIR {
            face_id: "Night Bear".to_string(),
            name: "Night Bear".to_string(),
            type_line: "Creature — Bear".to_string(),
            ..FaceIR::default()
        };
        let mut record = base_record(
            "Day Bear // Night Bear",
            "Creature — Bear // Creature — Bear",
            Some("{1}{G}"),
        );
        record.layout = "transform".to_string();
        record.colors = vec!["G".to_string()];
        record.color_identity = vec!["G".to_string()];
        record.faces = vec![front.clone(), back_clean.clone()];

        // program.faces order is reversed (like Ulvenwald Captive // Ulvenwald Abomination).
        let mut program = base_program();
        program.faces = vec![back_clean.clone(), front.clone()];
        let ok = lower_card_record(&record, &program, 6);
        assert_eq!(ok.status, CardStatus::Lowered);
        let card = ok.card.expect("lowered transform card");
        assert_eq!(card.layout, CardLayout::Transform);
        assert!(
            card.spell_ability()
                .unwrap()
                .id
                .ends_with(":spell:Day Bear")
        );
        let secondary = card.secondary_face.as_ref().expect("secondary_face");
        assert_eq!(secondary.face_id, "Night Bear");
        assert_eq!(secondary.name, "Night Bear");
        assert!(secondary.abilities.is_empty());

        // Reordered record.faces whose first name disagrees with record.name fails closed.
        let mut swapped_record = record.clone();
        swapped_record.faces = vec![back_clean.clone(), front.clone()];
        let blocked_swap = lower_card_record(&swapped_record, &program, 6);
        assert_eq!(blocked_swap.status, CardStatus::BlockedNative);
        assert!(
            blocked_swap
                .card_issue
                .unwrap()
                .contains("disagrees with record name front")
        );

        // Untrusted/empty secondary-face ability still fails closed honestly without dropping it.
        let mut prog_sec_ab = program.clone();
        prog_sec_ab.abilities.push(AbilityIR {
            key: format!("{ORACLE_ID}:static:Night Bear:n1"),
            ability_id: "static:Night Bear:n1".to_string(),
            face_id: Some("Night Bear".to_string()),
            event: "continuous".to_string(),
            active_zone: "battlefield".to_string(),
            ..AbilityIR::default()
        });
        let blocked_sec = lower_card_record(&record, &prog_sec_ab, 6);
        assert_eq!(blocked_sec.status, CardStatus::BlockedUpstream);
        assert!(blocked_sec.card.is_none());
        let sec_issue = blocked_sec.card_issue.unwrap();
        assert!(!sec_issue.contains("lacks a verified primary face"));

        // Trusted secondary-face keyword ability lowers into secondary_face.keywords.
        let mut record_with_kw = record.clone();
        record_with_kw.keywords = vec!["Flying".to_string()];
        let mut prog_sec_kw = program.clone();
        prog_sec_kw.abilities.push(AbilityIR {
            key: format!("{ORACLE_ID}:static:Night Bear:n1"),
            ability_id: "static:Night Bear:n1".to_string(),
            face_id: Some("Night Bear".to_string()),
            event: "continuous".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            coverage: vec!["generated_oracle_ir".to_string(), "flying".to_string()],
            capability_dependencies: vec!["keyword.flying".to_string()],
            provenance: serde_json::json!({ "template_id": "printed-keyword-list-v1" }),
            ..AbilityIR::default()
        });
        let ok_sec = lower_card_record(&record_with_kw, &prog_sec_kw, 6);
        assert_eq!(ok_sec.status, CardStatus::Lowered);
        let ok_sec_card = ok_sec.card.expect("lowered transform card with secondary ability");
        assert!(ok_sec_card.keywords.is_empty());
        let ok_sec_face = ok_sec_card.secondary_face.as_ref().expect("secondary_face");
        assert_eq!(ok_sec_face.keywords, vec![Keyword::Flying]);

        // Split layout with a non-spell secondary face lacking mana cost fails closed via validate_split_faces.
        let mut split_record = record.clone();
        split_record.layout = "split".to_string();
        let blocked_split = lower_card_record(&split_record, &program, 6);
        assert_eq!(blocked_split.status, CardStatus::BlockedNative);
        assert!(
            blocked_split
                .card_issue
                .unwrap()
                .contains("non-empty mana cost")
        );
    }

    #[test]
    fn game_setup_lowers_commander_pairing_and_eligibility_strictly() {
        let mut record = base_record(
            "Halsin Test",
            "Legendary Creature — Elf Druid",
            Some("{3}{G}"),
        );
        record.power = Some("2".to_string());
        record.toughness = Some("2".to_string());
        record.colors = vec!["G".to_string()];
        record.color_identity = vec!["G".to_string()];
        record.keywords = vec!["Choose a background".to_string()];

        let bg_ability = AbilityIR {
            key: format!("{ORACLE_ID}:static:front:n2"),
            ability_id: "static:front:n2".to_string(),
            face_id: Some("front".to_string()),
            event: "game.setup".to_string(),
            active_zone: "all".to_string(),
            coverage: vec![
                "generated_oracle_ir".to_string(),
                "activated_ability".to_string(),
                "commander_pairing_eligibility".to_string(),
                "choose a background".to_string(),
            ],
            capability_dependencies: vec!["format.commander.pairing.choose_background".to_string()],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "commander-pairing-eligibility-v1"
            }),
            ..AbilityIR::default()
        };
        let mut program = base_program();
        program.abilities = vec![bg_ability.clone()];

        // Requires schema-v6.
        assert_eq!(
            lower_card_record(&record, &program, 5).status,
            CardStatus::BlockedNative
        );

        let proj = lower_card_record(&record, &program, 6);
        assert_eq!(proj.status, CardStatus::Lowered);
        let card = proj.card.unwrap();
        assert!(card.abilities.iter().any(|ab| {
            matches!(
                &ab.kind,
                AbilityKind::CommanderPermission {
                    permission: CommanderPermission::Pairing {
                        pairing: CommanderPairingKind::ChooseABackground,
                        partner_name: None,
                    }
                }
            )
        }));

        // Non-legendary fails closed.
        let mut non_leg = record.clone();
        non_leg.type_line = "Creature — Elf Druid".to_string();
        assert_eq!(
            lower_card_record(&non_leg, &program, 6).status,
            CardStatus::BlockedNative
        );

        // Wrong active zone or unexpected effects fail closed.
        let mut bad_zone_prog = program.clone();
        bad_zone_prog.abilities[0].active_zone = "battlefield".to_string();
        assert_eq!(
            lower_card_record(&record, &bad_zone_prog, 6).status,
            CardStatus::BlockedNative
        );

        // Unexpected handler on non-partner-with fails closed.
        let mut bad_handler_prog = program.clone();
        bad_handler_prog.abilities[0]
            .handlers
            .push(json!({"handler_id": "extra"}));
        assert_eq!(
            lower_card_record(&record, &bad_handler_prog, 6).status,
            CardStatus::BlockedNative
        );

        // Unknown template fails closed.
        let mut unknown_tpl_prog = program.clone();
        unknown_tpl_prog.abilities[0].provenance = json!({
            "face_id": "front",
            "template_id": "unknown-setup-v1"
        });
        assert_eq!(
            lower_card_record(&record, &unknown_tpl_prog, 6).status,
            CardStatus::BlockedNative
        );

        // Partner with valid closed handler lowers; bool schema_version and self-name fail closed.
        let mut pw_record = record.clone();
        pw_record.keywords = vec!["Partner with".to_string()];
        let pw_ability = AbilityIR {
            key: format!("{ORACLE_ID}:static:front:n1:pairing"),
            ability_id: "static:front:n1:pairing".to_string(),
            face_id: Some("front".to_string()),
            event: "game.setup".to_string(),
            active_zone: "all".to_string(),
            coverage: vec![
                "commander_pairing_eligibility".to_string(),
                "partner with".to_string(),
            ],
            capability_dependencies: vec!["format.commander.pairing.partner_with".to_string()],
            handlers: vec![json!({
                "handler_id": "ability.static.partner-with.v1",
                "schema_version": 1,
                "event": "game.setup",
                "fragment": {
                    "kind": "partner_with",
                    "value": {
                        "partner_name": "Krav, the Unredeemed",
                        "schema_version": 1
                    }
                }
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "commander-pairing-eligibility-v1"
            }),
            ..AbilityIR::default()
        };
        let mut pw_prog = base_program();
        pw_prog.abilities = vec![pw_ability];
        let pw_ok = lower_card_record(&pw_record, &pw_prog, 6);
        assert_eq!(pw_ok.status, CardStatus::Lowered);
        assert!(pw_ok.card.unwrap().abilities.iter().any(|ab| {
            matches!(
                &ab.kind,
                AbilityKind::CommanderPermission {
                    permission: CommanderPermission::Pairing {
                        pairing: CommanderPairingKind::PartnerWith,
                        partner_name: Some(name),
                    }
                } if name == "Krav, the Unredeemed"
            )
        }));

        let mut pw_bool_ver = pw_prog.clone();
        pw_bool_ver.abilities[0].handlers[0]["fragment"]["value"]["schema_version"] = json!(true);
        assert_eq!(
            lower_card_record(&pw_record, &pw_bool_ver, 6).status,
            CardStatus::BlockedNative
        );

        let mut pw_self = pw_prog.clone();
        pw_self.abilities[0].handlers[0]["fragment"]["value"]["partner_name"] =
            json!("Halsin Test");
        assert_eq!(
            lower_card_record(&pw_record, &pw_self, 6).status,
            CardStatus::BlockedNative
        );

        // printed-commander-eligibility-v1 lowers to MayBeCommander.
        let mut pw_elig_record = base_record(
            "Nahiri Test",
            "Legendary Planeswalker — Nahiri",
            Some("{3}{W}{W}"),
        );
        pw_elig_record.loyalty = Some("5".to_string());
        pw_elig_record.colors = vec!["W".to_string()];
        pw_elig_record.color_identity = vec!["W".to_string()];
        let mut elig_prog = base_program();
        elig_prog.abilities = vec![AbilityIR {
            key: format!("{ORACLE_ID}:static:front:n3"),
            ability_id: "static:front:n3".to_string(),
            face_id: Some("front".to_string()),
            event: "game.setup".to_string(),
            active_zone: "all".to_string(),
            coverage: vec!["printed_commander_eligibility".to_string()],
            capability_dependencies: vec!["format.commander.printed_eligibility".to_string()],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "printed-commander-eligibility-v1"
            }),
            ..AbilityIR::default()
        }];
        let elig_ok = lower_card_record(&pw_elig_record, &elig_prog, 6);
        assert_eq!(elig_ok.status, CardStatus::Lowered);
        assert!(elig_ok.card.unwrap().abilities.iter().any(|ab| {
            matches!(
                &ab.kind,
                AbilityKind::CommanderPermission {
                    permission: CommanderPermission::MayBeCommander
                }
            )
        }));
    }

    #[test]
    fn scry_keyword_closure_matches_only_when_scry_instruction_is_lowered() {
        let mut record = base_record("Opt", "Instant", Some("{U}"));
        record.colors = vec!["U".to_string()];
        record.color_identity = vec!["U".to_string()];
        record.keywords = vec!["Scry".to_string()];

        let opt_ability = AbilityIR {
            key: format!("{ORACLE_ID}:spell:front"),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            coverage: vec![
                "generated_oracle_ir".to_string(),
                "spell_resolution".to_string(),
                "scry".to_string(),
                "cr-121-drawing-a-card".to_string(),
            ],
            capability_dependencies: vec![
                "library.scry.fixed_controller".to_string(),
                "zone.draw.library_to_hand".to_string(),
            ],
            effects: vec![
                json!({"op": "scry", "player": "$controller", "count": 1}),
                json!({"op": "draw", "player": "$controller", "count": 1, "private": true}),
            ],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "composed-spell-effect-sequence-v1"
            }),
            ..AbilityIR::default()
        };
        let mut program = base_program();
        program.abilities = vec![opt_ability];

        let ok = lower_card_record(&record, &program, 6);
        assert_eq!(ok.status, CardStatus::Lowered);
        let card = ok.card.unwrap();
        assert!(card.keywords.is_empty());
        assert!(card.spell_ability().unwrap().instructions.iter().any(|op| {
            matches!(
                op,
                Operation::Library {
                    instruction: LibraryInstruction::Scry { count: 1 }
                }
            )
        }));

        // Card claiming "Scry" without any lowered Scry instruction fails closed.
        let mut no_scry_prog = program.clone();
        no_scry_prog.abilities[0].effects =
            vec![json!({"op": "draw", "player": "$controller", "count": 1, "private": true})];
        let blocked = lower_card_record(&record, &no_scry_prog, 6);
        assert_eq!(blocked.status, CardStatus::BlockedNative);
        assert!(blocked.card_issue.unwrap().contains("keyword closure"));

        // Card omitting "Scry" from printed keywords still lowers when Scry op is present.
        let mut no_kw_record = record.clone();
        no_kw_record.keywords.clear();
        assert_eq!(
            lower_card_record(&no_kw_record, &program, 6).status,
            CardStatus::Lowered
        );
    }

    #[test]
    fn landwalk_umbrella_reconciles_only_with_compiled_basic_landwalk() {
        let mut record = base_record("Shade Test", "Creature — Shade", Some("{3}{B}"));
        record.power = Some("1".to_string());
        record.toughness = Some("1".to_string());
        record.colors = vec!["B".to_string()];
        record.color_identity = vec!["B".to_string()];
        record.keywords = vec!["Landwalk".to_string(), "Swampwalk".to_string()];

        let mut program = base_program();
        program.abilities = vec![AbilityIR {
            key: format!("{ORACLE_ID}:static:front:kw"),
            ability_id: "static:front:kw".to_string(),
            face_id: Some("front".to_string()),
            event: "continuous".to_string(),
            active_zone: "battlefield".to_string(),
            coverage: vec!["generated_oracle_ir".to_string(), "swampwalk".to_string()],
            capability_dependencies: vec!["combat.evasion.landwalk".to_string()],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "printed-keyword-list-v1"
            }),
            ..AbilityIR::default()
        }];

        let ok = lower_card_record(&record, &program, 6);
        assert_eq!(ok.status, CardStatus::Lowered);
        assert_eq!(ok.card.unwrap().keywords, vec![Keyword::Swampwalk]);

        let mut qualified = program.clone();
        let mut header = record.clone();
        header.keywords = vec!["Landwalk".into(), "Legendary landwalk".into()];
        qualified.abilities[0].coverage[1] = "legendary landwalk".into();
        assert!(lower_printed_keywords(&qualified.abilities[0], true, true).is_err());
        qualified.abilities[0].capability_dependencies = vec!["combat.block.landwalk.qualified_type".into()];
        assert_eq!(lower_card_record(&header, &qualified, 6).card.unwrap().keywords, vec![Keyword::LegendaryLandwalk]);
        assert!(lower_printed_keywords(&qualified.abilities[0], true, false).is_err());

        for (label, keyword) in [
            ("Nonbasic landwalk", Keyword::NonbasicLandwalk),
            ("Snow landwalk", Keyword::SnowLandwalk),
            ("Snow forestwalk", Keyword::SnowForestwalk),
            ("Snow swampwalk", Keyword::SnowSwampwalk),
            ("Desertwalk", Keyword::Desertwalk),
        ] {
            header.keywords = vec!["Landwalk".into(), label.into()];
            qualified.abilities[0].coverage[1] = label.to_ascii_lowercase();
            let output = lower_card_record(&header, &qualified, 6);
            assert_eq!(output.card.unwrap().keywords, vec![keyword]);
            let mut no_cap = qualified.clone();
            no_cap.abilities[0].capability_dependencies.clear();
            assert!(lower_printed_keywords(&no_cap.abilities[0], true, true).is_err());
            assert!(lower_printed_keywords(&qualified.abilities[0], true, false).is_err());
        }

        // Bare "Landwalk" without a compiled basic landwalk fails closed.
        let mut bare = record.clone();
        bare.keywords = vec!["Landwalk".to_string()];
        let bare_prog = base_program();
        assert_eq!(
            lower_card_record(&bare, &bare_prog, 6).status,
            CardStatus::BlockedNative
        );

        // `#390`: compiled basic landwalk in `actual_keywords` reconciles the Scryfall umbrella tag "landwalk".
        let header = validate_header(&record, &bare_prog, 6).unwrap();
        let qualified_only = BTreeSet::from(["swampwalk".to_string()]);
        assert!(
            finalize_card_definition(
                &record,
                &bare_prog,
                &header,
                6,
                vec![],
                vec![],
                BTreeSet::new(),
                qualified_only,
                None,
                None,
                &[],
            )
            .is_ok()
        );

        // Real unimplemented keywords still fail closed in keyword closure.
        for kw in ["Protection", "Regenerate", "Changeling", "Echo", "Overload", "Cleave"] {
            let mut blocked_rec = record.clone();
            blocked_rec.keywords = vec![kw.to_string()];
            assert_eq!(
                lower_card_record(&blocked_rec, &bare_prog, 6).status,
                CardStatus::BlockedNative,
                "{kw} must remain blocked"
            );
        }
    }

    #[test]
    fn noncreature_v6_keyword_parity_allows_devoid_and_rejects_vehicle_combat_keywords() {
        let mut devoid = base_record("Reality Hemorrhage Test", "Instant", Some("{1}{R}"));
        devoid.colors = vec!["R".to_string()];
        devoid.color_identity = vec!["R".to_string()];
        devoid.keywords = vec!["Devoid".to_string()];

        let mut devoid_prog = base_program();
        devoid_prog.abilities = vec![
            AbilityIR {
                key: format!("{ORACLE_ID}:static:front:devoid"),
                ability_id: "static:front:devoid".to_string(),
                face_id: Some("front".to_string()),
                event: "continuous".to_string(),
                active_zone: "all".to_string(),
                coverage: vec!["generated_oracle_ir".to_string(), "devoid".to_string()],
                capability_dependencies: vec!["characteristics.color.devoid".to_string()],
                trust_level: "trusted".to_string(),
                provenance: json!({
                    "face_id": "front",
                    "template_id": "devoid-colorless-characteristic-definition-v1"
                }),
                ..AbilityIR::default()
            },
            AbilityIR {
                key: format!("{ORACLE_ID}:spell:front"),
                ability_id: "spell:front".to_string(),
                face_id: Some("front".to_string()),
                event: "resolve".to_string(),
                active_zone: "stack".to_string(),
                destination: Some("graveyard".to_string()),
                coverage: vec![
                    "generated_oracle_ir".to_string(),
                    "spell_resolution".to_string(),
                ],
                capability_dependencies: vec!["zone.draw.library_to_hand".to_string()],
                effects: vec![
                    json!({"op": "draw", "player": "$controller", "count": 1, "private": true}),
                ],
                trust_level: "trusted".to_string(),
                provenance: json!({
                    "face_id": "front",
                    "template_id": "draw-controller-v1"
                }),
                ..AbilityIR::default()
            },
        ];

        assert_eq!(
            lower_card_record(&devoid, &devoid_prog, 6).status,
            CardStatus::Lowered
        );
        assert_eq!(
            lower_card_record(&devoid, &devoid_prog, 5).status,
            CardStatus::BlockedNative
        );

        // CR 301.7b / CR 702.80a: v6 allows Vehicle combat keywords and Wither on spells,
        // while rejecting them on v5 or on unrelated noncreatures.
        let vehicle = base_record("Copter Test", "Artifact — Vehicle", Some("{2}"));
        let vehicle_prog = base_program();
        let header = validate_header(&vehicle, &vehicle_prog, 6).unwrap();
        let mut vehicle_flying = vehicle.clone();
        vehicle_flying.keywords = vec!["Flying".to_string()];
        assert!(
            finalize_card_definition(
                &vehicle_flying,
                &vehicle_prog,
                &header,
                6,
                vec![],
                vec![Keyword::Flying],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        assert!(
            finalize_card_definition(
                &vehicle_flying,
                &vehicle_prog,
                &header,
                5,
                vec![],
                vec![Keyword::Flying],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );
        let mut plain_art = base_record("Plain Artifact", "Artifact", Some("{2}"));
        plain_art.keywords = vec!["Flying".to_string()];
        let plain_header = validate_header(&plain_art, &vehicle_prog, 6).unwrap();
        assert!(
            finalize_card_definition(
                &plain_art,
                &vehicle_prog,
                &plain_header,
                6,
                vec![],
                vec![Keyword::Flying],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );
        let mut puncture = base_record("Puncture Blast Test", "Instant", Some("{2}{R}"));
        puncture.colors = vec!["R".to_string()];
        puncture.color_identity = vec!["R".to_string()];
        puncture.keywords = vec!["Wither".to_string()];
        let puncture_header = validate_header(&puncture, &vehicle_prog, 6).unwrap();
        let puncture_spell = make_ability(
            format!("{ORACLE_ID}:spell:front"),
            AbilityKind::Spell,
            vec![],
            vec![],
            None,
            vec![],
            None,
        );
        assert!(
            finalize_card_definition(
                &puncture,
                &vehicle_prog,
                &puncture_header,
                6,
                vec![puncture_spell],
                vec![Keyword::Wither],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        let mut art_wither = base_record("Wither Artifact", "Artifact", Some("{2}"));
        art_wither.keywords = vec!["Wither".to_string()];
        let art_wither_header = validate_header(&art_wither, &vehicle_prog, 6).unwrap();
        assert!(
            finalize_card_definition(
                &art_wither,
                &vehicle_prog,
                &art_wither_header,
                6,
                vec![],
                vec![Keyword::Wither],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );

        // Vehicles may carry printed P/T under v6 (CR 301.7b), rejected under v5.
        // Non-Vehicle noncreatures with printed P/T remain blocked under v6.
        let mut vehicle_pt = vehicle.clone();
        vehicle_pt.power = Some("3".to_string());
        vehicle_pt.toughness = Some("3".to_string());
        let pt_header = validate_header(&vehicle_pt, &vehicle_prog, 6).unwrap();
        let lowered_vehicle = finalize_card_definition(
            &vehicle_pt,
            &vehicle_prog,
            &pt_header,
            6,
            vec![],
            vec![],
            BTreeSet::new(),
            BTreeSet::new(),
            None,
            None,
            &[],
        )
        .expect("v6 Vehicle accepts printed P/T");
        assert_eq!(lowered_vehicle.power, Some(3));
        assert_eq!(lowered_vehicle.toughness, Some(3));
        assert!(
            finalize_card_definition(
                &vehicle_pt,
                &vehicle_prog,
                &pt_header,
                5,
                vec![],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );
        let mut plain_artifact_pt = base_record("Nonvehicle Artifact", "Artifact", Some("{2}"));
        plain_artifact_pt.power = Some("3".to_string());
        plain_artifact_pt.toughness = Some("3".to_string());
        let plain_pt_header = validate_header(&plain_artifact_pt, &vehicle_prog, 6).unwrap();
        assert!(
            finalize_card_definition(
                &plain_artifact_pt,
                &vehicle_prog,
                &plain_pt_header,
                6,
                vec![],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );
    }

    #[test]
    fn keyword_actions_and_ability_words_require_exact_evidence() {
        let mut record = base_record("Action Test", "Instant", Some("{U}"));
        record.colors = vec!["U".to_string()];
        record.color_identity = vec!["U".to_string()];
        record.keywords = vec!["Surveil".to_string()];
        let program = base_program();
        let header = validate_header(&record, &program, 6).unwrap();

        let make_spell = |instructions: Vec<Operation>| {
            make_ability(
                format!("{ORACLE_ID}:spell:front"),
                AbilityKind::Spell,
                vec![],
                instructions,
                None,
                vec![],
                None,
            )
        };

        // Surveil matches only with a lowered Surveil instruction.
        assert!(
            finalize_card_definition(
                &record,
                &program,
                &header,
                6,
                vec![make_spell(vec![Operation::Library {
                    instruction: LibraryInstruction::Surveil { count: 1 },
                }])],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        assert!(
            finalize_card_definition(
                &record,
                &program,
                &header,
                6,
                vec![make_spell(vec![Operation::Draw { amount: 1 }])],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );

        // Treasure matches only when a Treasure token derivative is actually created.
        let mut treasure_rec = record.clone();
        treasure_rec.keywords = vec!["Treasure".to_string()];
        let treasure_tok = TokenDefinition {
            id: "tok:treasure:0".to_string(),
            parent_card: ORACLE_ID.to_string(),
            parent_ability: format!("{ORACLE_ID}:spell:front"),
            instruction_path: None,
            definition_sha256: hash_64('d'),
            name: "Treasure".to_string(),
            card_types: vec![CardType::Artifact],
            subtypes: vec!["treasure".to_string()],
            colors: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            abilities: vec![],
            legendary: false,
        };
        let create_treasure = make_spell(vec![Operation::CreateToken {
            token: treasure_tok.id.clone(),
            count: 1,
            recipient: None,
            tapped: false,
            attacking: false,
            cleanup: None,
        }]);
        assert!(
            finalize_card_definition(
                &treasure_rec,
                &program,
                &header,
                6,
                vec![create_treasure.clone()],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                std::slice::from_ref(&treasure_tok),
            )
            .is_ok()
        );
        // Cross-check: a Treasure derivative does NOT satisfy Food.
        let mut food_rec = record.clone();
        food_rec.keywords = vec!["Food".to_string()];
        assert!(
            finalize_card_definition(
                &food_rec,
                &program,
                &header,
                6,
                vec![create_treasure],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[treasure_tok],
            )
            .is_err()
        );

        // Fight matches CreatureDamageMode::Fight, not OneSided.
        let mut fight_rec = record.clone();
        fight_rec.keywords = vec!["Fight".to_string()];
        let fight_op = Operation::CreaturePowerDamage {
            source: 0,
            recipient: 1,
            mode: _np_rules_native::game::combat::creature_damage::CreatureDamageMode::Fight,
        };
        let bite_op = Operation::CreaturePowerDamage {
            source: 0,
            recipient: 1,
            mode: _np_rules_native::game::combat::creature_damage::CreatureDamageMode::OneSided,
        };
        assert!(
            finalize_card_definition(
                &fight_rec,
                &program,
                &header,
                6,
                vec![make_spell(vec![fight_op])],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        assert!(
            finalize_card_definition(
                &fight_rec,
                &program,
                &header,
                6,
                vec![make_spell(vec![bite_op])],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );

        // CR 207.2c ability words require both the line label and a lowered non-spell ability.
        let mut landfall_rec =
            base_record("Hellhound Test", "Creature — Elemental Dog", Some("{R}"));
        landfall_rec.power = Some("0".to_string());
        landfall_rec.toughness = Some("1".to_string());
        landfall_rec.colors = vec!["R".to_string()];
        landfall_rec.color_identity = vec!["R".to_string()];
        landfall_rec.keywords = vec!["Landfall".to_string()];
        landfall_rec.oracle_text =
            "Landfall \u{2014} Whenever a land you control enters, you gain 1 life.".to_string();
        let landfall_header = validate_header(&landfall_rec, &program, 6).unwrap();
        let triggered = make_ability(
            format!("{ORACLE_ID}:trig:1"),
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![],
            vec![Operation::GainLife { amount: 1 }],
            None,
            vec![],
            None,
        );
        assert!(
            finalize_card_definition(
                &landfall_rec,
                &program,
                &landfall_header,
                6,
                vec![triggered.clone()],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        // Without a non-spell ability, fails closed.
        assert!(
            finalize_card_definition(
                &landfall_rec,
                &program,
                &landfall_header,
                6,
                vec![],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );
        // Without the line label, fails closed.
        let mut no_label = landfall_rec.clone();
        no_label.oracle_text = "Whenever a land you control enters, you gain 1 life.".to_string();
        assert!(
            finalize_card_definition(
                &no_label,
                &program,
                &landfall_header,
                6,
                vec![triggered.clone()],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );

        // Numeric ability word prefix ("Descend 4 — ...") and word-boundary rejection.
        let mut descend_rec = landfall_rec.clone();
        descend_rec.keywords = vec!["Descend".to_string()];
        descend_rec.oracle_text =
            "Descend 4 \u{2014} Whenever a land you control enters, you gain 1 life.".to_string();
        assert!(
            finalize_card_definition(
                &descend_rec,
                &program,
                &landfall_header,
                6,
                vec![triggered.clone()],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        let mut bad_boundary = landfall_rec.clone();
        bad_boundary.keywords = vec!["Threshold".to_string()];
        bad_boundary.oracle_text = "Thresholds \u{2014} Something else.".to_string();
        assert!(!oracle_has_ability_word_label(&bad_boundary, "threshold"));

        // Prefix-split tokens ("jump" / "seek") require their full companion tag.
        let mut jump_only = record.clone();
        jump_only.keywords = vec!["Jump".to_string()];
        assert!(
            finalize_card_definition(
                &jump_only,
                &program,
                &header,
                6,
                vec![make_spell(vec![Operation::Draw { amount: 1 }])],
                vec![],
                BTreeSet::new(),
                BTreeSet::from(["jump-start".to_string()]),
                None,
                None,
                &[],
            )
            .is_err()
        );
        let mut jump_both = record.clone();
        jump_both.keywords = vec!["Jump".to_string(), "Jump-start".to_string()];
        assert!(
            finalize_card_definition(
                &jump_both,
                &program,
                &header,
                6,
                vec![make_spell(vec![Operation::Draw { amount: 1 }])],
                vec![],
                BTreeSet::new(),
                BTreeSet::from(["jump-start".to_string()]),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        let mut seek_only = landfall_rec.clone();
        seek_only.keywords = vec!["Seek".to_string()];
        seek_only.oracle_text = "Seek out \u{2014} You gain 1 life.".to_string();
        assert!(
            finalize_card_definition(
                &seek_only,
                &program,
                &landfall_header,
                6,
                vec![triggered.clone()],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );
        let mut seek_both = seek_only.clone();
        seek_both.keywords = vec!["Seek".to_string(), "Seek out".to_string()];
        assert!(
            finalize_card_definition(
                &seek_both,
                &program,
                &landfall_header,
                6,
                vec![triggered],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
    }

    #[test]
    fn changeling_echo_overload_and_regenerate_close_via_qualified_tags_and_ops() {
        // Changeling CDA closes on both creature and noncreature Kindred under v6.
        let mut changeling_creature = base_record(
            "Automaton Test",
            "Artifact Creature — Construct",
            Some("{1}"),
        );
        changeling_creature.power = Some("1".to_string());
        changeling_creature.toughness = Some("1".to_string());
        changeling_creature.keywords = vec!["Changeling".to_string()];
        let mut changeling_prog = base_program();
        changeling_prog.abilities = vec![AbilityIR {
            key: format!("{ORACLE_ID}:static:front:changeling"),
            ability_id: "static:front:changeling".to_string(),
            face_id: Some("front".to_string()),
            event: "continuous".to_string(),
            active_zone: "all".to_string(),
            capability_dependencies: vec!["continuous.characteristics.changeling".to_string()],
            handlers: vec![json!({
                "handler_id": "ability.static.all-creature-types-characteristic-definition.v1",
                "schema_version": 1,
                "event": "continuous",
                "fragment": {
                    "kind": "all_creature_types_characteristic_definition",
                    "value": { "schema_version": 1 }
                }
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "changeling-all-creature-types-characteristic-definition-v1"
            }),
            ..AbilityIR::default()
        }];
        let ok_ch = lower_card_record(&changeling_creature, &changeling_prog, 6);
        assert_eq!(ok_ch.status, CardStatus::Lowered);
        assert!(ok_ch.card.unwrap().keywords.is_empty());

        let mut changeling_kindred = base_record("Firdoch Test", "Kindred Artifact", Some("{2}"));
        changeling_kindred.keywords = vec!["Changeling".to_string()];
        assert_eq!(
            lower_card_record(&changeling_kindred, &changeling_prog, 6).status,
            CardStatus::Lowered
        );
        assert_eq!(
            lower_card_record(&changeling_kindred, &changeling_prog, 5).status,
            CardStatus::BlockedNative
        );

        // Echo / Overload tags emit only when their lowered AbilityDefinition exists.
        let echo_def = make_ability(
            format!("{ORACLE_ID}:trig:echo"),
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![],
            vec![Operation::Echo {
                price: ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
            }],
            None,
            vec![],
            None,
        );
        let mut echo_kw = Vec::new();
        let mut echo_tags = Vec::new();
        record_ability_closure_tags(&echo_def, &mut echo_kw, &mut echo_tags);
        assert_eq!(echo_tags, vec!["echo".to_string()]);
        assert!(echo_kw.is_empty());

        let overload_def = make_ability(
            format!("{ORACLE_ID}:spell:front:overload"),
            AbilityKind::OverloadedSpell {
                mana: ManaCost {
                    generic: 2,
                    colored: [0; 6],
                },
            },
            vec![],
            vec![Operation::Draw { amount: 1 }],
            None,
            vec![],
            None,
        );
        let mut ov_kw = Vec::new();
        let mut ov_tags = Vec::new();
        record_ability_closure_tags(&overload_def, &mut ov_kw, &mut ov_tags);
        assert_eq!(ov_tags, vec!["overload".to_string()]);
        assert!(ov_kw.is_empty());

        let cleave_def = make_ability(
            format!("{ORACLE_ID}:spell:front:cleave"),
            AbilityKind::CleavedSpell {
                mana: ManaCost {
                    generic: 3,
                    colored: [0; 6],
                },
            },
            vec![],
            vec![Operation::Draw { amount: 1 }],
            None,
            vec![],
            None,
        );
        let mut cl_kw = Vec::new();
        let mut cl_tags = Vec::new();
        record_ability_closure_tags(&cleave_def, &mut cl_kw, &mut cl_tags);
        assert_eq!(cl_tags, vec!["cleave".to_string()]);
        assert!(cl_kw.is_empty());

        // Regenerate keyword action closes on noncreature Land/Artifact without Keyword::Regenerate.
        let mut hollow = base_record("Yavimaya Hollow Test", "Legendary Land", None);
        hollow.keywords = vec!["Regenerate".to_string()];
        let hollow_header = validate_header(&hollow, &base_program(), 6).unwrap();
        let regen_ab = make_ability(
            format!("{ORACLE_ID}:ab:regen"),
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![],
            vec![Operation::RegenerateSource],
            None,
            vec![],
            None,
        );
        let hollow_ok = finalize_card_definition(
            &hollow,
            &base_program(),
            &hollow_header,
            6,
            vec![regen_ab],
            vec![],
            BTreeSet::new(),
            BTreeSet::new(),
            None,
            None,
            &[],
        )
        .expect("RegenerateSource closes Regenerate on noncreature land");
        assert!(hollow_ok.keywords.is_empty());
        assert!(
            finalize_card_definition(
                &hollow,
                &base_program(),
                &hollow_header,
                6,
                vec![],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );
    }

    #[test]
    fn spacecraft_card_header_requires_its_exact_station_threshold() {
        let mut record = base_record("Survey Craft", "Artifact — Spacecraft", Some("{2}"));
        record.power = Some("3".into());
        record.toughness = Some("2".into());
        let program = base_program();
        let header = validate_header(&record, &program, 6).unwrap();
        let ability = AbilityIR {
            key: format!("{ORACLE_ID}:static:station"),
            ability_id: "static:front:station".into(),
            event: "characteristics.evaluate".into(),
            active_zone: "battlefield".into(),
            handlers: vec![serde_json::json!({
                "event":"characteristics.evaluate","schema_version":1,
                "handler_id":"continuous.characteristics.station-symbols.v1",
                "symbols":[{"minimum":7,"power":3,"toughness":2,"keywords":[],"semantic_keys":[]}]
            })],
            ..AbilityIR::default()
        };
        let ctx = LoweringContext::new(&record, &program, 6);
        let kind = continuous::lower_continuous(&ctx, &ability).unwrap().unwrap();
        let carrier = make_ability(ability.key, kind, vec![], vec![], None, vec![], None);
        let finalize = |header, version, abilities| finalize_card_definition(
            &record, &program, header, version, abilities, vec![], BTreeSet::new(),
            BTreeSet::new(), None, None, &[],
        );
        let def = finalize(&header, 6, vec![carrier.clone()]).unwrap();
        assert_eq!((def.power, def.toughness), (Some(3), Some(2)));
        assert!(!def.card_types.contains(&CardType::Creature));
        assert!(finalize(&header, 5, vec![carrier.clone()]).is_err());
        assert!(finalize(&header, 6, vec![]).is_err());
        let mut mismatched = validate_header(&record, &program, 6).unwrap();
        mismatched.power = Some("4".into());
        assert!(finalize(&mismatched, 6, vec![carrier]).is_err());
    }

    #[test]
    fn stack_cascade_preserves_multiplicity_and_split_second_storm_gate_v6() {
        let make_stack_kw = |id: &str, tpl: &str, handler_id: &str, kind: &str| AbilityIR {
            key: format!("{ORACLE_ID}:{id}"),
            ability_id: id.to_string(),
            face_id: Some("front".to_string()),
            event: "spell.cast".to_string(),
            active_zone: "stack".to_string(),
            handlers: vec![json!({
                "event": "spell.cast",
                "handler_id": handler_id,
                "schema_version": 1,
                "fragment": {
                    "kind": "spell_cast_keyword_trigger",
                    "value": { "amount": 1, "kind": kind, "schema_version": 1 }
                }
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": tpl
            }),
            ..AbilityIR::default()
        };

        // Apex Devastator shape: 4x Cascade preserves all 4 instances in card.keywords.
        let mut apex = base_record("Apex Test", "Creature — Chimera Hydra", Some("{8}{G}{G}"));
        apex.power = Some("10".to_string());
        apex.toughness = Some("10".to_string());
        apex.colors = vec!["G".to_string()];
        apex.color_identity = vec!["G".to_string()];
        apex.keywords = vec!["Cascade".to_string()];
        let mut apex_prog = base_program();
        apex_prog.abilities = (0..4)
            .map(|i| {
                make_stack_kw(
                    &format!("trig:cascade:{i}"),
                    "cascade-stack-cast-trigger-v1",
                    "ability.trigger.cascade.v1",
                    "cascade",
                )
            })
            .collect();
        let apex_ok = lower_card_record(&apex, &apex_prog, 6);
        assert_eq!(apex_ok.status, CardStatus::Lowered);
        assert_eq!(
            apex_ok
                .card
                .unwrap()
                .keywords
                .iter()
                .filter(|k| **k == Keyword::Cascade)
                .count(),
            4
        );
        assert_eq!(
            lower_card_record(&apex, &apex_prog, 5).status,
            CardStatus::BlockedNative
        );

        // Storm on a Sorcery lowers on v6 and rejects on v5.
        let mut storm_rec = base_record("Grapeshot Test", "Sorcery", Some("{1}{R}"));
        storm_rec.colors = vec!["R".to_string()];
        storm_rec.color_identity = vec!["R".to_string()];
        storm_rec.keywords = vec!["Storm".to_string()];
        let mut storm_prog = base_program();
        storm_prog.abilities = vec![
            make_stack_kw(
                "trig:storm:0",
                "storm-stack-cast-trigger-v1",
                "ability.trigger.storm.v1",
                "storm",
            ),
            AbilityIR {
                key: format!("{ORACLE_ID}:spell:front"),
                ability_id: "spell:front".to_string(),
                face_id: Some("front".to_string()),
                event: "resolve".to_string(),
                active_zone: "stack".to_string(),
                destination: Some("graveyard".to_string()),
                effects: vec![
                    json!({"op": "draw", "player": "$controller", "count": 1, "private": true}),
                ],
                trust_level: "trusted".to_string(),
                provenance: json!({
                    "face_id": "front",
                    "template_id": "draw-controller-v1"
                }),
                ..AbilityIR::default()
            },
        ];
        assert_eq!(
            lower_card_record(&storm_rec, &storm_prog, 6).status,
            CardStatus::Lowered
        );
        assert_eq!(
            lower_card_record(&storm_rec, &storm_prog, 5).status,
            CardStatus::BlockedNative
        );

        // Split second static rule on an Instant lowers on v6; rejects unknown handler or v5.
        let mut ss_rec = base_record("Krosan Grip Test", "Instant", Some("{2}{G}"));
        ss_rec.colors = vec!["G".to_string()];
        ss_rec.color_identity = vec!["G".to_string()];
        ss_rec.keywords = vec!["Split second".to_string()];
        let mut ss_prog = base_program();
        ss_prog.abilities = vec![
            AbilityIR {
                key: format!("{ORACLE_ID}:static:ss"),
                ability_id: "static:ss".to_string(),
                face_id: Some("front".to_string()),
                event: "cast.static.rule".to_string(),
                active_zone: "stack".to_string(),
                handlers: vec![json!({
                    "event": "cast.static.rule",
                    "handler_id": "rule.stack.split-second.v1",
                    "schema_version": 1
                })],
                trust_level: "trusted".to_string(),
                provenance: json!({
                    "face_id": "front",
                    "template_id": "split-second-stack-static-v1"
                }),
                ..AbilityIR::default()
            },
            storm_prog.abilities[1].clone(),
        ];
        assert_eq!(
            lower_card_record(&ss_rec, &ss_prog, 6).status,
            CardStatus::Lowered
        );
        assert_eq!(
            lower_card_record(&ss_rec, &ss_prog, 5).status,
            CardStatus::BlockedNative
        );
        let mut bad_ss = ss_prog.clone();
        bad_ss.abilities[0].handlers[0]["handler_id"] =
            json!("rule.stack.controller-spell-split-second.v1");
        assert_eq!(
            lower_card_record(&ss_rec, &bad_ss, 6).status,
            CardStatus::BlockedNative
        );

        // Prowess trigger emits Keyword::Prowess while preserving trigger multiplicity.
        let prowess_def = make_ability(
            format!("{ORACLE_ID}:trig:prowess"),
            AbilityKind::Triggered {
                event: TriggerEvent::Prowess,
            },
            vec![],
            vec![],
            None,
            vec![],
            None,
        );
        let mut p_kw = Vec::new();
        let mut p_tags = Vec::new();
        record_ability_closure_tags(&prowess_def, &mut p_kw, &mut p_tags);
        assert_eq!(p_kw, vec![Keyword::Prowess]);
    }

    #[test]
    fn parse_star_offset_and_layouts_dryad_arbor_leveler_meld() {
        assert_eq!(parse_star_offset("*"), Some(0));
        assert_eq!(parse_star_offset("1+*"), Some(1));
        assert_eq!(parse_star_offset("*+2"), Some(2));
        assert_eq!(parse_star_offset("+1+*"), None);
        assert_eq!(parse_star_offset("-1+*"), None);
        assert_eq!(parse_star_offset("2"), None);

        let stat_offset_1 = make_ability(
            format!("{ORACLE_ID}:stat:t"),
            AbilityKind::StatDefinition {
                definition: _np_rules_native::game::artifacts::DefinedStat {
                    characteristic: _np_rules_native::game::artifacts::EffectiveStat::Toughness,
                    quantity: _np_rules_native::game::artifacts::QueryQuantity {
                        domain:
                            _np_rules_native::game::artifacts::quantity::QueryDomain::Battlefield,
                        predicate: _np_rules_native::game::artifacts::ObjectPredicate::default(),
                        reduction:
                            _np_rules_native::game::artifacts::quantity::QueryReduction::Count,
                    },
                    offset: 1,
                },
            },
            vec![],
            vec![],
            None,
            vec![],
            None,
        );
        assert_eq!(
            parse_stat(
                Some("1+*"),
                "toughness",
                std::slice::from_ref(&stat_offset_1)
            )
            .unwrap(),
            None
        );
        assert!(
            parse_stat(
                Some("*+2"),
                "toughness",
                std::slice::from_ref(&stat_offset_1)
            )
            .is_err()
        );
        assert!(parse_stat(Some("*"), "toughness", &[stat_offset_1]).is_err());

        // Dryad Arbor ([Land, Creature]) lowers under v6, rejected under v5.
        let mut dryad = base_record("Dryad Arbor", "Land Creature — Forest Dryad", None);
        dryad.power = Some("1".to_string());
        dryad.toughness = Some("1".to_string());
        dryad.colors = vec!["G".to_string()];
        dryad.color_identity = vec!["G".to_string()];
        let prog = base_program();
        assert_eq!(
            lower_card_record(&dryad, &prog, 6).status,
            CardStatus::Lowered
        );
        assert_eq!(
            lower_card_record(&dryad, &prog, 5).status,
            CardStatus::BlockedNative
        );

        // Leveler single-face header lowers under v6, rejected under v5.
        let mut leveler = base_record("Leveler Test", "Creature — Human", Some("{W}"));
        leveler.layout = "leveler".to_string();
        leveler.power = Some("1".to_string());
        leveler.toughness = Some("1".to_string());
        assert_eq!(
            lower_card_record(&leveler, &prog, 6).status,
            CardStatus::Lowered
        );
        assert_eq!(
            lower_card_record(&leveler, &prog, 5).status,
            CardStatus::BlockedNative
        );

        // Meld is single-face: land half lowers, uncastable empty-cost result face explicitly rejected.
        let mut meld_land = base_record("Hanweir Battlements Test", "Land", None);
        meld_land.layout = "meld".to_string();
        assert_eq!(
            lower_card_record(&meld_land, &prog, 6).status,
            CardStatus::Lowered
        );

        let mut meld_result = base_record(
            "Hanweir, the Writhing Township",
            "Legendary Creature — Eldrazi Ooze",
            None,
        );
        meld_result.layout = "meld".to_string();
        meld_result.power = Some("7".to_string());
        meld_result.toughness = Some("4".to_string());
        let blocked_result = lower_card_record(&meld_result, &prog, 6);
        assert_eq!(blocked_result.status, CardStatus::BlockedNative);
        assert!(
            blocked_result
                .card_issue
                .unwrap()
                .contains("meld result definition requires derivative catalog admission")
        );
    }

    #[test]
    fn residual_precedes_catalog_admission_and_structural_catalog_stays_closed() {
        let mut card = base_record("Catalog Test", "Artifact", Some("{2}"));
        let catalog_ab = AbilityIR {
            key: format!("{ORACLE_ID}:ability:catalog:front:ab1"),
            ability_id: "ability:catalog:front:ab1".to_string(),
            face_id: Some("front".to_string()),
            event: "activate".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "provisional".to_string(),
            requires_arbiter: false,
            handlers: vec![json!({
                "handler_id": "activation.catalog.pinned.v1",
                "ability": {
                    "ability_id": "ab1",
                    "builtin_semantic_key": null,
                    "cost_text": "{2}",
                    "oracle_line": "{2}: Do something uncompiled."
                }
            })],
            ..AbilityIR::default()
        };
        assert!(is_structural_activated_ability_catalog_program(&catalog_ab));

        // Residual-bearing card reports residual count instead of catalog trust failure.
        let mut with_res = base_program();
        with_res.abilities = vec![catalog_ab.clone()];
        with_res.residuals =
            vec![json!({"reason": "activated effect has no exact generic template"})];
        let blocked_res = lower_card_record(&card, &with_res, 6);
        assert_eq!(blocked_res.status, CardStatus::BlockedUpstream);
        assert!(
            blocked_res
                .card_issue
                .unwrap()
                .contains("uncompiled upstream residual")
        );

        // Without residuals, an uncompiled non-Equip/non-Cycling catalog carrier still fails closed.
        let mut no_res = base_program();
        no_res.abilities = vec![catalog_ab];
        let blocked_uncomp = lower_card_record(&card, &no_res, 6);
        assert_eq!(blocked_uncomp.status, CardStatus::BlockedUpstream);
        assert!(
            blocked_uncomp
                .card_issue
                .unwrap()
                .contains("structural activation catalog carrier has no compiled effect_nodes")
        );

        // Printed X count must match exact x_units (e.g. `{X}{X}` requires 2, not 1).
        card = base_record("Empty the Pits Test", "Instant", Some("{X}{X}{B}{B}{B}{B}"));
        card.colors = vec!["B".to_string()];
        card.color_identity = vec!["B".to_string()];
        let xx_prog = base_program();
        let xx_header = validate_header(&card, &xx_prog, 6).unwrap();
        let spell_with_x = |x_units: u16| {
            make_ability(
                format!("{ORACLE_ID}:spell:front"),
                AbilityKind::Spell,
                vec![],
                vec![Operation::Draw { amount: 1 }],
                Some(CostSpec {
                    objects: vec![],
                    x_units,
                    kicker: None,
                    addons: vec![],
                    payment_modifiers: vec![],
                    extended_mana: None,
                    ..Default::default()
                }),
                vec![],
                None,
            )
        };
        assert!(
            finalize_card_definition(
                &card,
                &xx_prog,
                &xx_header,
                6,
                vec![spell_with_x(2)],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        assert!(
            finalize_card_definition(
                &card,
                &xx_prog,
                &xx_header,
                6,
                vec![spell_with_x(1)],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );
    }

    #[test]
    fn heal_channel_double_surge_and_nonlegendary_partner_with_reconcile_strictly() {
        let prog = base_program();

        // Heal reconciles only alongside compiled Regenerate.
        let mut heal_regen = base_record("Drudge Test", "Creature — Skeleton", Some("{1}{B}"));
        heal_regen.power = Some("1".to_string());
        heal_regen.toughness = Some("1".to_string());
        heal_regen.colors = vec!["B".to_string()];
        heal_regen.color_identity = vec!["B".to_string()];
        heal_regen.keywords = vec!["Heal".to_string(), "Regenerate".to_string()];
        let hr_header = validate_header(&heal_regen, &prog, 6).unwrap();
        let regen_ab = make_ability(
            format!("{ORACLE_ID}:ab:regen"),
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![],
            vec![Operation::RegenerateSource],
            None,
            vec![],
            None,
        );
        assert!(
            finalize_card_definition(
                &heal_regen,
                &prog,
                &hr_header,
                6,
                vec![regen_ab.clone()],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        let mut heal_only = heal_regen.clone();
        heal_only.keywords = vec!["Heal".to_string()];
        assert!(
            finalize_card_definition(
                &heal_only,
                &prog,
                &hr_header,
                6,
                vec![regen_ab],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );
        assert!(
            finalize_card_definition(
                &heal_regen,
                &prog,
                &hr_header,
                6,
                vec![],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );

        // Channel matches HandOwner activation only, never CyclingHand.
        let mut channel_rec = heal_regen.clone();
        channel_rec.keywords = vec!["Channel".to_string()];
        let make_access_ab = |access: ActivationAccess| {
            make_ability(
                format!("{ORACLE_ID}:ab:chan"),
                AbilityKind::Activated {
                    activation: _np_rules_native::game::artifacts::activation::ActivationSpec {
                        access,
                        timing: _np_rules_native::game::artifacts::activation::ActivationTiming::Priority,
                        cost: _np_rules_native::game::artifacts::activation::ActivationCost {
                            mana: ManaCost {
                                generic: 1,
                                colored: [0; 6],
                            },
                            tap_source: false,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: _np_rules_native::game::artifacts::activation::ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: _np_rules_native::game::artifacts::ActivationRequirements::default(),
                    },
                },
                vec![],
                vec![Operation::Draw { amount: 1 }],
                None,
                vec![],
                None,
            )
        };
        assert!(
            finalize_card_definition(
                &channel_rec,
                &prog,
                &hr_header,
                6,
                vec![make_access_ab(ActivationAccess::HandOwner)],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        assert!(
            finalize_card_definition(
                &channel_rec,
                &prog,
                &hr_header,
                6,
                vec![make_access_ab(ActivationAccess::CyclingHand)],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );

        // Double matches DamageRule::Multiply { factor: 2 }, never factor: 3.
        let mut double_rec = base_record("Furnace Test", "Enchantment", Some("{1}{R}{R}{R}"));
        double_rec.colors = vec!["R".to_string()];
        double_rec.color_identity = vec!["R".to_string()];
        double_rec.keywords = vec!["Double".to_string()];
        let dbl_header = validate_header(&double_rec, &prog, 6).unwrap();
        let make_mult = |factor: u32| {
            make_ability(
                format!("{ORACLE_ID}:static:mult"),
                AbilityKind::DamageRule {
                    rule: _np_rules_native::game::artifacts::DamageRule::Multiply {
                        factor,
                        source: _np_rules_native::game::artifacts::ObjectPredicate::default(),
                        recipient:
                            _np_rules_native::game::artifacts::damage_rules::DamageRecipientPredicate::Any,
                        combat: None,
                    },
                },
                vec![],
                vec![],
                None,
                vec![],
                None,
            )
        };
        assert!(
            finalize_card_definition(
                &double_rec,
                &prog,
                &dbl_header,
                6,
                vec![make_mult(2)],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        assert!(
            finalize_card_definition(
                &double_rec,
                &prog,
                &dbl_header,
                6,
                vec![make_mult(3)],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );

        // Surge maps only ControllerCastAnotherSpell on AlternativeFixedMana.
        let make_alt = |condition| CastPermission::AlternativeFixedMana {
            mana: ManaCost {
                generic: 1,
                colored: [0; 6],
            },
            condition,
        };
        assert_eq!(
            cast_permission_keyword(&make_alt(
                _np_rules_native::game::artifacts::cast_permissions::AlternativeCastCondition::ControllerCastAnotherSpell
            )),
            Some("surge")
        );
        assert_eq!(
            cast_permission_keyword(&make_alt(
                _np_rules_native::game::artifacts::cast_permissions::AlternativeCastCondition::Always
            )),
            None
        );

        // Battlebond non-legendary Partner with lowers on v6; non-legendary Choose a background stays blocked.
        let mut bb = base_record(
            "Lore Weaver Test",
            "Creature — Human Wizard",
            Some("{3}{U}"),
        );
        bb.power = Some("2".to_string());
        bb.toughness = Some("2".to_string());
        bb.colors = vec!["U".to_string()];
        bb.color_identity = vec!["U".to_string()];
        bb.keywords = vec!["Partner with".to_string()];
        let mut bb_prog = base_program();
        bb_prog.abilities = vec![AbilityIR {
            key: format!("{ORACLE_ID}:static:front:n1:pairing"),
            ability_id: "static:front:n1:pairing".to_string(),
            face_id: Some("front".to_string()),
            event: "game.setup".to_string(),
            active_zone: "all".to_string(),
            coverage: vec![
                "commander_pairing_eligibility".to_string(),
                "partner with".to_string(),
            ],
            capability_dependencies: vec!["format.commander.pairing.partner_with".to_string()],
            handlers: vec![json!({
                "handler_id": "ability.static.partner-with.v1",
                "schema_version": 1,
                "event": "game.setup",
                "fragment": {
                    "kind": "partner_with",
                    "value": {
                        "partner_name": "Ley Weaver",
                        "schema_version": 1
                    }
                }
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "commander-pairing-eligibility-v1"
            }),
            ..AbilityIR::default()
        }];
        assert_eq!(
            lower_card_record(&bb, &bb_prog, 6).status,
            CardStatus::Lowered
        );
    }

    #[test]
    fn stack_counter_and_price_follow_distinct_pinned_targets() {
        use _np_rules_native::game::artifacts::object_predicate::{StackItemFilter, TargetPredicateFilter};
        let mut record = base_record("Not of This World", "Kindred Instant — Eldrazi", Some("{7}"));
        record.oracle_text = concat!(
            "Counter target spell or ability that targets a permanent you control.\n",
            "This spell costs {7} less to cast if it targets a spell or ability that targets a creature you control with power 7 or greater."
        ).into();
        let mut program = base_program();
        program.faces[0].type_line = record.type_line.clone();
        program.faces[0].mana_cost = record.mana_cost.clone();
        program.faces[0].oracle_text = record.oracle_text.clone();

        let stack_target = |predicate| json!({
            "categories": ["spell", "ability"], "count": 1, "predicate": predicate,
            "source_exclusion": true, "zones": ["stack"],
        });
        let spell = AbilityIR {
            key: format!("{ORACLE_ID}:spell:front"),
            ability_id: "spell:front".into(),
            face_id: Some("front".into()), event: "resolve".into(), active_zone: "stack".into(),
            destination: Some("graveyard".into()), trust_level: "trusted".into(),
            capability_dependencies: vec!["stack.counter.effect".into(), "target.revalidate_resolution".into()],
            target_schema: Some(stack_target("stack_targets_controlled_permanent_v1")),
            effects: vec![json!({"op": "counter_stack_target", "stack": "$target.0"})],
            ..AbilityIR::default()
        };
        let price = AbilityIR {
            key: format!("{ORACLE_ID}:static:front:n2"),
            ability_id: "static:front:n2".into(), face_id: Some("front".into()),
            event: "cast.cost.modify".into(), active_zone: "all".into(), trust_level: "trusted".into(),
            capability_dependencies: vec![
                "casting.cost.self_target_generic_reduction".into(),
                "casting.cost.targeted_fixed_generic".into(),
            ],
            handlers: vec![json!({
                "event": "cast.cost.modify", "handler_id": "modification.cast-cost.targeted-fixed.v1",
                "modifier": {
                    "generic": -7, "schema_version": 2, "subject": "spell_target",
                    "target_schema": stack_target("stack_targets_controlled_power_seven_creature_v1"),
                },
                "schema_version": 1,
            })],
            ..AbilityIR::default()
        };
        program.abilities = vec![spell, price];
        let projection = lower_card_record(&record, &program, 6);
        assert_eq!(projection.status, CardStatus::Lowered, "{:?}", projection.card_issue);
        let card = projection.card.unwrap();
        let spell = card.spell_ability().unwrap();
        assert!(matches!(spell.targets.as_slice(),
            [TargetRequirement::StackSpellOrAbility { exclude_self: true, predicate: Some(p) }]
                if p.target_predicate == Some(TargetPredicateFilter::StackItem(StackItemFilter::TargetsControlledPermanent))));
        assert!(matches!(spell.instructions.as_slice(), [Operation::CounterStackTarget { target: 0, .. }]));
        let modifier = card.cast_cost_modifiers().next().unwrap();
        assert_eq!(modifier.generic_reduction, 7);
        assert_eq!(modifier.target_condition.as_ref().unwrap().target_predicate,
            Some(TargetPredicateFilter::StackItem(StackItemFilter::TargetsControlledCreatureWithPowerAtLeast(7))));

        program.abilities[1].handlers[0]["modifier"]["generic"] = json!(-6);
        assert_ne!(lower_card_record(&record, &program, 6).status, CardStatus::Lowered);
        program.abilities[1].handlers[0]["modifier"]["generic"] = json!(-7);
        program.abilities[0].effects[0]["stack"] = json!("$target.1");
        assert_ne!(lower_card_record(&record, &program, 6).status, CardStatus::Lowered);
    }

    #[test]
    fn bargain_cost_attaches_to_spell_cost_spec_and_rejects_duplicates() {
        let mut rec = base_record("Bargain Test Spell", "Instant", Some("{1}{B}"));
        rec.colors = vec!["B".to_string()];
        rec.color_identity = vec!["B".to_string()];
        rec.keywords = vec!["Bargain".to_string()];
        rec.oracle_text = "Bargain\nDraw a card.".to_string();
        let mut prog = base_program();
        prog.faces = vec![FaceIR {
            face_id: "front".to_string(),
            name: "Bargain Test Spell".to_string(),
            type_line: "Instant".to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            oracle_text: rec.oracle_text.clone(),
            ..FaceIR::default()
        }];
        let bargain_ability = AbilityIR {
            key: format!("{ORACLE_ID}:static:front:n1"),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "cast.cost".to_string(),
            active_zone: "all".to_string(),
            coverage: vec!["generated_oracle_ir".to_string(), "runtime_static_handler".to_string()],
            capability_dependencies: vec!["casting.additional_cost.bargain".to_string()],
            handlers: vec![json!({
                "handler_id": "casting.bargain.optional-sacrifice.v1",
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "bargain": {
                    "instance_id": "front:bargain:1",
                    "schema_version": 1
                }
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "printed-bargain-declaration-v1"
            }),
            ..AbilityIR::default()
        };
        let draw_spell = AbilityIR {
            key: format!("{ORACLE_ID}:spell:front"),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            effects: vec![json!({
                "op": "draw",
                "count": 1,
                "player": "$controller",
                "private": true
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({"face_id": "front"}),
            ..AbilityIR::default()
        };
        prog.abilities = vec![draw_spell, bargain_ability.clone()];
        let lowered = lower_card_record(&rec, &prog, 6);
        assert_eq!(lowered.status, CardStatus::Lowered, "{:?}", lowered.card_issue);
        let card = lowered.card.unwrap();
        let spell_cost = card
            .spell_ability()
            .and_then(|sp| sp.costs.as_ref())
            .expect("spell costs");
        assert_eq!(
            spell_cost.bargain,
            Some(BargainCostSpec {
                instance_id: "front:bargain:1".into(),
                generic_reduction: 0,
            })
        );

        // Duplicate Bargain declaration on the same face fails closed.
        let mut dup_prog = prog.clone();
        let mut second = bargain_ability.clone();
        second.key = format!("{ORACLE_ID}:static:front:n2");
        second.ability_id = "static:front:n2".to_string();
        dup_prog.abilities.push(second);
        assert_eq!(
            lower_card_record(&rec, &dup_prog, 6).status,
            CardStatus::BlockedNative
        );

        // Stonesplitter Bolt shape: attaching bargain preserves existing x_units = 1.
        let mut x_abilities = vec![make_ability(
            format!("{ORACLE_ID}:spell:front"),
            AbilityKind::Spell,
            vec![],
            vec![],
            Some(CostSpec {
                x_units: 1,
                ..CostSpec::default()
            }),
            vec![],
            None,
        )];
        attach_bargain_costs(
            &mut x_abilities,
            vec![BargainCostSpec {
                instance_id: "front:bargain:1".into(),
                generic_reduction: 0,
            }],
            "",
        )
        .expect("bargain attaches alongside x_units=1");
        let x_cost = x_abilities[0].costs.as_ref().unwrap();
        assert_eq!(x_cost.x_units, 1);
        assert_eq!(
            x_cost.bargain,
            Some(BargainCostSpec {
                instance_id: "front:bargain:1".into(),
                generic_reduction: 0,
            })
        );
        assert!(
            attach_bargain_costs(
                &mut x_abilities,
                vec![BargainCostSpec {
                    instance_id: "front:bargain:2".into(),
                    generic_reduction: 0,
                }],
                "",
            )
            .is_err()
        );

        // Synthesized permanent spell binds BargainCostSpec.
        let mut creature = base_record("Bargain Creature", "Creature — Ouphe", Some("{1}{G}"));
        creature.power = Some("2".to_string());
        creature.toughness = Some("2".to_string());
        creature.colors = vec!["G".to_string()];
        creature.color_identity = vec!["G".to_string()];
        creature.keywords = vec!["Bargain".to_string()];
        creature.oracle_text = "Bargain".to_string();
        let mut creature_prog = base_program();
        creature_prog.faces = vec![FaceIR {
            face_id: "front".to_string(),
            name: "Bargain Creature".to_string(),
            type_line: "Creature — Ouphe".to_string(),
            mana_cost: Some("{1}{G}".to_string()),
            oracle_text: creature.oracle_text.clone(),
            ..FaceIR::default()
        }];
        creature_prog.abilities = vec![bargain_ability];
        let lowered_creature = lower_card_record(&creature, &creature_prog, 6);
        assert_eq!(
            lowered_creature.status,
            CardStatus::Lowered,
            "{:?}",
            lowered_creature.card_issue
        );
        assert_eq!(
            lowered_creature
                .card
                .unwrap()
                .spell_ability()
                .and_then(|sp| sp.costs.as_ref())
                .and_then(|c| c.bargain.as_ref())
                .map(|b| b.instance_id.as_str()),
            Some("front:bargain:1")
        );
    }

    #[test]
    fn casualty_cost_attaches_to_spell_cost_spec_and_rejects_duplicates() {
        let mut rec = base_record("Casualty Test Spell", "Sorcery", Some("{1}{B}"));
        rec.colors = vec!["B".to_string()];
        rec.color_identity = vec!["B".to_string()];
        rec.keywords = vec!["Casualty".to_string()];
        rec.oracle_text = "Casualty 3\nDraw a card.".to_string();
        let mut prog = base_program();
        prog.faces = vec![FaceIR {
            face_id: "front".to_string(),
            name: "Casualty Test Spell".to_string(),
            type_line: "Sorcery".to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            oracle_text: rec.oracle_text.clone(),
            ..FaceIR::default()
        }];
        let cas_ability = AbilityIR {
            key: format!("{ORACLE_ID}:static:front:n1"),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "cast.cost".to_string(),
            active_zone: "all".to_string(),
            coverage: vec!["generated_oracle_ir".to_string(), "runtime_static_handler".to_string()],
            capability_dependencies: vec!["casting.additional_cost.casualty_fixed".to_string()],
            handlers: vec![json!({
                "handler_id": "casting.casualty.fixed-sacrifice.v1",
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "casualty": {
                    "instance_id": "front:casualty:line:1",
                    "minimum_power": 3,
                    "schema_version": 1
                }
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "ordinary-fixed-casualty-v1"
            }),
            ..AbilityIR::default()
        };
        let draw_spell = AbilityIR {
            key: format!("{ORACLE_ID}:spell:front"),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            effects: vec![json!({
                "op": "draw",
                "count": 1,
                "player": "$controller",
                "private": true
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({"face_id": "front"}),
            ..AbilityIR::default()
        };
        prog.abilities = vec![draw_spell, cas_ability.clone()];
        let lowered = lower_card_record(&rec, &prog, 6);
        assert_eq!(lowered.status, CardStatus::Lowered, "{:?}", lowered.card_issue);
        let card = lowered.card.unwrap();
        let spell_cost = card
            .spell_ability()
            .and_then(|sp| sp.costs.as_ref())
            .expect("spell costs");
        assert_eq!(
            spell_cost.casualty,
            vec![CasualtyCostSpec {
                instance_id: "front:casualty:line:1".into(),
                minimum_power: 3,
            }]
        );

        let mut dup_prog = prog.clone();
        let mut second = cas_ability;
        second.key = format!("{ORACLE_ID}:static:front:n2");
        second.ability_id = "static:front:n2".to_string();
        dup_prog.abilities.push(second);
        assert_eq!(
            lower_card_record(&rec, &dup_prog, 6).status,
            CardStatus::BlockedNative
        );

        // Cut of the Profits shape: attaching casualty preserves existing x_units = 1.
        let mut x_abilities = vec![make_ability(
            format!("{ORACLE_ID}:spell:front"),
            AbilityKind::Spell,
            vec![],
            vec![],
            Some(CostSpec {
                x_units: 1,
                ..CostSpec::default()
            }),
            vec![],
            None,
        )];
        attach_casualty_costs(
            &mut x_abilities,
            vec![CasualtyCostSpec {
                instance_id: "front:casualty:line:1".into(),
                minimum_power: 3,
            }],
            "",
        )
        .expect("casualty attaches alongside x_units=1");
        let x_cost = x_abilities[0].costs.as_ref().unwrap();
        assert_eq!(x_cost.x_units, 1);
        assert_eq!(x_cost.casualty.len(), 1);
    }

    #[test]
    fn permanent_kicker_binds_implicit_spell_cost_and_for_mirrodin_job_select_triple_flashback_partner()
     {
        let prog = base_program();

        // 1. Kavu Primarch shape: permanent with `cast.cost` ordinary kicker and no `resolve`
        //    ability binds kicker onto the synthesized `AbilityKind::Spell` CostSpec.
        let mut kavu = base_record("Kavu Primarch Test", "Creature — Kavu", Some("{3}{G}"));
        kavu.power = Some("3".to_string());
        kavu.toughness = Some("3".to_string());
        kavu.colors = vec!["G".to_string()];
        kavu.color_identity = vec!["G".to_string()];
        kavu.keywords = vec!["Kicker".to_string()];
        kavu.oracle_text = "Kicker {4}".to_string();
        let mut kavu_prog = base_program();
        kavu_prog.faces = vec![FaceIR {
            face_id: "front".to_string(),
            name: "Kavu Primarch Test".to_string(),
            type_line: "Creature — Kavu".to_string(),
            mana_cost: Some("{3}{G}".to_string()),
            oracle_text: "Kicker {4}".to_string(),
            ..FaceIR::default()
        }];
        kavu_prog.abilities = vec![AbilityIR {
            key: format!("{ORACLE_ID}:static:front:n1"),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "cast.cost".to_string(),
            active_zone: "all".to_string(),
            coverage: vec!["kicker".to_string()],
            capability_dependencies: vec!["casting.kicker.fixed_mana".to_string()],
            handlers: vec![json!({
                "handler_id": "casting.kicker.fixed-mana.v1",
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "kicker": {
                    "schema_version": 1,
                    "ability_id": "ab1",
                    "line_index": 0,
                    "oracle_line": "Kicker {4}",
                    "cost_text": "{4}",
                    "mana_cost": {
                        "GENERIC": 4,
                        "W": 0,
                        "U": 0,
                        "B": 0,
                        "R": 0,
                        "G": 0,
                        "C": 0
                    }
                }
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "single-fixed-mana-kicker-v1"
            }),
            ..AbilityIR::default()
        }];
        let kavu_ok = lower_card_record(&kavu, &kavu_prog, 6);
        assert_eq!(
            kavu_ok.status,
            CardStatus::Lowered,
            "{:?}",
            kavu_ok.card_issue
        );
        let kavu_card = kavu_ok.card.unwrap();
        assert_eq!(
            kavu_card
                .spell_ability()
                .and_then(|sp| sp.costs.as_ref())
                .and_then(|c| c.kicker),
            Some(ManaCost {
                generic: 4,
                colored: [0; 6],
            })
        );

        // Two fixed kickers on one permanent fail closed.
        let mut two_kicker_prog = kavu_prog.clone();
        let mut second = kavu_prog.abilities[0].clone();
        second.key = format!("{ORACLE_ID}:static:front:n2");
        second.ability_id = "static:front:n2".to_string();
        two_kicker_prog.abilities.push(second);
        assert_eq!(
            lower_card_record(&kavu, &two_kicker_prog, 6).status,
            CardStatus::BlockedNative
        );

        // 2. For Mirrodin! and Job Select emit their exact pseudo-keywords on self-entry
        //    CreateTokenThenAttachSource triggers and fail closed without that op.
        for (cap, cov) in [
            ("trigger.keyword.living_weapon", "living weapon"),
            ("trigger.keyword.for_mirrodin", "for mirrodin!"),
            ("trigger.keyword.job_select", "job select"),
        ] {
            let ab = AbilityIR {
                key: format!("{ORACLE_ID}:trigger:front:n1"),
                ability_id: "trigger:front:n1".to_string(),
                face_id: Some("front".to_string()),
                event: "permanent.enter.self".to_string(),
                active_zone: "battlefield".to_string(),
                coverage: vec![cov.to_string()],
                capability_dependencies: vec![cap.to_string()],
                trust_level: "trusted".to_string(),
                ..AbilityIR::default()
            };
            let mut tags = Vec::new();
            record_equip_token_trigger_keywords(
                &ab,
                &TriggerEvent::SelfEnteredBattlefield,
                &[],
                None,
                &[Operation::CreateTokenThenAttachSource {
                    token: "token:x:0".to_string(),
                }],
                &mut tags,
            )
            .unwrap();
            assert_eq!(tags, vec![cov.to_string()]);
            assert!(
                record_equip_token_trigger_keywords(
                    &ab,
                    &TriggerEvent::SelfEnteredBattlefield,
                    &[],
                    None,
                    &[Operation::Draw { amount: 1 }],
                    &mut Vec::new(),
                )
                .is_err()
            );
        }

        // 3. Triple reconciles only DamageRule::Multiply { factor: 3 }, never factor: 2.
        let mut triple_rec = base_record(
            "Fiery Emancipation Test",
            "Enchantment",
            Some("{3}{R}{R}{R}"),
        );
        triple_rec.colors = vec!["R".to_string()];
        triple_rec.color_identity = vec!["R".to_string()];
        triple_rec.keywords = vec!["Triple".to_string()];
        let trp_header = validate_header(&triple_rec, &prog, 6).unwrap();
        let make_mult = |factor: u32| {
            make_ability(
                format!("{ORACLE_ID}:static:mult"),
                AbilityKind::DamageRule {
                    rule: _np_rules_native::game::artifacts::DamageRule::Multiply {
                        factor,
                        source: _np_rules_native::game::artifacts::ObjectPredicate::default(),
                        recipient:
                            _np_rules_native::game::artifacts::damage_rules::DamageRecipientPredicate::Any,
                        combat: None,
                    },
                },
                vec![],
                vec![],
                None,
                vec![],
                None,
            )
        };
        assert!(
            finalize_card_definition(
                &triple_rec,
                &prog,
                &trp_header,
                6,
                vec![make_mult(3)],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        assert!(
            finalize_card_definition(
                &triple_rec,
                &prog,
                &trp_header,
                6,
                vec![make_mult(2)],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );

        // 4. Object-cost flashback handlers emit "flashback"; unrelated handlers stay None.
        let alt_perm = CastPermission::AlternateCostWithObjectCost {
            mana: ManaCost {
                generic: 0,
                colored: [0; 6],
            },
            object_cost: _np_rules_native::game::artifacts::selected_cost::SelectedCost {
                operation: _np_rules_native::game::artifacts::selected_cost::SelectedOperation::Sacrifice,
                access: _np_rules_native::game::artifacts::selected_cost::PayerAccess::ControlledBattlefield,
                source_relation:
                    _np_rules_native::game::artifacts::selected_cost::SourceRelation::Eligible,
                count: 3,
                predicate: None,
            },
            condition: _np_rules_native::game::artifacts::cast_permissions::AlternativeCastCondition::Always,
        };
        for handler_id in [
            "casting.flashback.fixed-creature-sacrifice.v1",
            "casting.flashback.fixed-tap-creatures.v1",
        ] {
            let ab = AbilityIR {
                handlers: vec![json!({ "handler_id": handler_id })],
                ..AbilityIR::default()
            };
            assert_eq!(
                cast_permission_keyword_for_ability(&ab, &alt_perm),
                Some("flashback")
            );
        }
        let other_alt = AbilityIR {
            handlers: vec![json!({ "handler_id": "casting.alternative.other.v1" })],
            ..AbilityIR::default()
        };
        assert_eq!(
            cast_permission_keyword_for_ability(&other_alt, &alt_perm),
            None
        );

        // 5. Tagged partner variants reconcile Scryfall's umbrella "partner" tag while
        //    preserving the exact CommanderPairingKind on the ability definition.
        let mut tagged_rec = base_record(
            "Leonardo Test",
            "Legendary Creature — Mutant Ninja Turtle",
            Some("{W}{U}"),
        );
        tagged_rec.power = Some("2".to_string());
        tagged_rec.toughness = Some("2".to_string());
        tagged_rec.colors = vec!["W".to_string(), "U".to_string()];
        tagged_rec.color_identity = vec!["W".to_string(), "U".to_string()];
        tagged_rec.keywords = vec!["Partner".to_string()];
        let tagged_header = validate_header(&tagged_rec, &prog, 6).unwrap();
        let cs_ab = make_ability(
            format!("{ORACLE_ID}:static:front:pairing"),
            AbilityKind::CommanderPermission {
                permission: CommanderPermission::Pairing {
                    pairing: CommanderPairingKind::CharacterSelect,
                    partner_name: None,
                },
            },
            vec![],
            vec![],
            None,
            vec![],
            None,
        );
        assert!(
            finalize_card_definition(
                &tagged_rec,
                &prog,
                &tagged_header,
                6,
                vec![cs_ab],
                vec![],
                BTreeSet::from(["partner—character select".to_string()]),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        assert!(
            finalize_card_definition(
                &tagged_rec,
                &prog,
                &tagged_header,
                6,
                vec![],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );
    }

    #[test]
    fn uniform_x_damage_keeps_cardinality_and_does_not_split_the_total() {
        use _np_rules_native::game::artifacts::allocated_damage::AllocatedDamage;
        let rec = base_record("Damage", "Sorcery", Some("{X}{X}{X}{R}{R}"));
        let prog = base_program();
        let mut ab = AbilityIR {
            event: "resolve".into(), active_zone: "stack".into(), destination: Some("graveyard".into()),
            target_schema: Some(json!({"categories":["player","permanent"],"zones":["player","battlefield"],
                "predicate":"damageable","count_parameter":{"schema_version":1,"parameter":"x","selection":"up_to"}})),
            capability_dependencies: ["target.cardinality.mana_announced_x", "target.revalidate_resolution",
                "damage.batch.fixed_set", "damage.source.stack_current_or_lki",
                "damage.batch.scaled_announced_x_each_target", "quantity_expression.declared_effect_amount"]
                .into_iter().map(String::from).collect(),
            ..Default::default()
        };
        let node = json!({"op":"damage_fixed_set","source":"$source","scaled_announced_target_damage_version":1,
            "amount":{"kind":"cast_x_effect_amount","schema_version":4,"coefficient":5}});
        ab.effects = vec![node.clone()];
        let read = |ab:&AbilityIR, node:&Value| {
            let ctx = LoweringContext::new(&rec,&prog,6).for_ability(ab).unwrap().for_instruction(0);
            let groups = targets::lower_target_groups(&ctx, ab.target_schema.as_ref().unwrap()).unwrap();
            instructions::lower_instruction_with_groups(&ctx,node,&[],&groups,&mut vec![])
        };
        assert!(matches!(read(&ab,&node).unwrap(),
            Operation::AllocatedDamage { allocation: AllocatedDamage::EachTarget { .. } }));
        ab.target_schema.as_mut().unwrap()["count_parameter"]["selection"] = json!("exact");
        assert!(read(&ab,&node).is_err());
        let fixed = json!({"op":"damage_fixed_set","source":"$source",
            "scaled_announced_target_damage_version":2,"amount":4});
        assert!(matches!(read(&ab,&fixed).unwrap(),
            Operation::AllocatedDamage { allocation: AllocatedDamage::EachTarget { .. } }));
    }

    #[test]
    fn untap_and_modify_preserves_its_authored_target_minimum() {
        use _np_rules_native::game::artifacts::action_targets::TargetCount;
        let effects = [
            json!({"op":"untap_targets","cards":"$targets","maximum_targets":2}),
            json!({"op":"apply_source_characteristics_until_end_of_turn","cards":"$targets",
                "keywords":[],"maximum_targets":2,"power":2,"toughness":2,"schema_version":6}),
        ];
        let record = base_record("Test source", "Instant", Some("{1}{W}"));
        let program = base_program();
        let ctx = LoweringContext::new(&record, &program, 6);
        for (schema, minimum) in [
            (json!({"categories":["permanent"],"types_any":["creature"],"up_to":2,"zones":["battlefield"]}), 0),
            (json!({"categories":["permanent"],"types_any":["creature"],"min":1,"max":2,"zones":["battlefield"]}), 1),
        ] {
            assert!(should_lower_target_groups_for_ability(true, &AbilityKind::Spell, &schema, &effects));
            let groups = targets::lower_target_groups(&ctx, &schema).unwrap();
            assert!(matches!(groups.as_slice(), [group] if group.count ==
                (TargetCount::Range { minimum, maximum: 2 })));
        }
        let wrong = json!({"categories":["permanent"],"types_any":["artifact"],"min":1,"max":2,"zones":["battlefield"]});
        assert!(!untap_and_modify_target_schema(&wrong));
    }

    #[test]
    fn selected_player_life_spell_routes_its_complete_any_number_group() {
        use _np_rules_native::game::artifacts::action_targets::TargetCount;
        let schema = json!({
            "categories":["player"], "count_parameter":{
                "parameter":"any_number","schema_version":2,"selection":"up_to"
            },
            "player_relation":"any","zones":["player"]
        });
        let effects = [json!({"op":"life","players":"$targets","delta":6})];
        assert!(should_lower_target_groups_for_ability(true, &AbilityKind::Spell, &schema, &effects));
        let record = base_record("Fixture", "Sorcery", Some("{3}{G}"));
        let program = base_program();
        let ctx = LoweringContext::new(&record, &program, 6);
        let groups = targets::lower_target_groups(&ctx, &schema).unwrap();
        assert!(matches!(groups.as_slice(), [group]
            if group.requirement == TargetRequirement::Player
                && group.count == (TargetCount::AnyNumber { minimum: 0 })));
        let mut wrong = schema;
        wrong["player_relation"] = json!("opponent");
        assert!(!should_lower_target_groups_for_ability(true, &AbilityKind::Spell, &wrong, &effects));
    }

    #[test]
    fn x_destruction_with_token_result_keeps_up_to_x_group() {
        use _np_rules_native::game::artifacts::action_targets::TargetCount;
        let schema = json!({
            "categories": ["permanent"],
            "count_parameter": { "parameter": "x", "schema_version": 1, "selection": "up_to" },
            "types_any": ["artifact", "enchantment"],
            "zones": ["battlefield"],
        });
        let mut effects = [
            json!({
                "op": "destroy_targets",
                "cards": "$targets",
                "announced_target_count": true,
                "maximum_targets": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 },
            }),
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": { "kind": "cast_x_effect_amount", "coefficient": 2, "schema_version": 2 },
            }),
        ];
        assert!(should_lower_target_groups_for_ability(true, &AbilityKind::Spell, &schema, &effects));
        assert!(!should_lower_target_groups_for_ability(false, &AbilityKind::Spell, &schema, &effects));
        let record = base_record("Test source", "Sorcery", Some("{X}{X}{G}"));
        let program = base_program();
        let ctx = LoweringContext::new(&record, &program, 6);
        let groups = targets::lower_target_groups(&ctx, &schema).unwrap();
        assert!(matches!(groups.as_slice(), [group]
            if group.count == (TargetCount::AnnouncedX { minimum: 0, coefficient: 1, up_to: true })));
        effects[1]["quantity"]["coefficient"] = json!(3);
        assert!(!announced_destruction_with_token_result(&schema, &effects));
        effects[1]["quantity"]["coefficient"] = json!(2);
        effects[1]["controller"] = json!("$target.0");
        assert!(!announced_destruction_with_token_result(&schema, &effects));
    }

    #[test]
    fn exact_x_destroy_uses_one_group_and_never_flattens_the_count() {
        use _np_rules_native::game::artifacts::action_targets::TargetCount;
        let record = base_record("Test source", "Creature", Some("{1}{R}"));
        let program = base_program();
        let ability = AbilityIR::default();
        let ctx = LoweringContext::new(&record, &program, 6).for_ability(&ability).unwrap();
        let cost = CostSpec { x_units: 2, ..Default::default() };
        let mut schema = json!({
            "categories":["permanent"],"types_any":["land"],"zones":["battlefield"],
            "count_parameter":{"schema_version":1,"selection":"exact","parameter":"x"}
        });
        let mut effects = [json!({
            "op":"destroy_targets","cards":"$targets","announced_target_count":true,
            "maximum_targets":{"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1}
        })];
        assert!(exact_x_destruction_clause(&schema, &effects));
        let mut pair = vec![effects[0].clone(), json!({
            "op":"draw", "count":effects[0]["maximum_targets"], "player":"$controller"
        })];
        assert!(exact_x_destruction_clause(&schema, &pair));
        pair[1]["count"]["coefficient"] = json!(2);
        assert!(!exact_x_destruction_clause(&schema, &pair));
        let groups = exact_x_destroy_groups(&ctx, &schema, &effects, Some(&cost)).unwrap();
        assert_eq!(groups.len(), 1);
        assert_eq!(groups[0].count, TargetCount::AnnouncedX {
            minimum: 0, coefficient: 1, up_to: false,
        });
        assert!(matches!(&groups[0].requirement, TargetRequirement::Object { predicate }
            if predicate.types_any == [CardType::Land]));
        assert!(exact_x_destroy_groups(&ctx, &schema, &effects, None).is_err());
        use _np_rules_native::game::artifacts::cost::ObjectCost;
        use _np_rules_native::game::artifacts::selected_cost::{SelectedCost, SourceRelation};
        use _np_rules_native::game::artifacts::{CardType, ObjectPredicate};
        use _np_rules_native::game::state::Zone;
        let mut counted = CostSpec { announced_x_objects: true, ..Default::default() };
        assert!(exact_x_destroy_groups(&ctx, &schema, &effects, Some(&counted)).is_err());
        counted.objects.push(ObjectCost::Selected {
            term: SelectedCost::sacrifice(1, SourceRelation::Eligible, Some(ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            })),
        });
        let older = LoweringContext::new(&record, &program, 5).for_ability(&ability).unwrap();
        assert!(exact_x_destroy_groups(&older, &schema, &effects, Some(&counted)).is_err());
        let counted_schema = json!({
            "categories":["permanent"], "types_any":["creature"], "zones":["battlefield"],
            "count_parameter":{"schema_version":1,"selection":"exact","parameter":"x"}
        });
        let paid_groups = exact_x_destroy_groups(&ctx, &counted_schema, &effects, Some(&counted)).unwrap();
        assert_eq!(paid_groups[0].count, groups[0].count);
        effects[0]["maximum_targets"]["coefficient"] = json!(2);
        assert!(exact_x_destroy_groups(&ctx, &schema, &effects, Some(&cost)).is_err());
        effects[0]["maximum_targets"]["coefficient"] = json!(1);
        schema["count_parameter"]["selection"] = json!("up_to");
        assert!(exact_x_destroy_groups(&ctx, &schema, &effects, Some(&cost)).is_err());
    }

    #[test]
    fn distinct_controllers_routes_through_target_groups_on_v6_only() {
        let grasp_of_fate = json!({
            "categories": ["permanent"],
            "controller_relation": "opponent",
            "count_parameter": {
                "parameter": "any_number",
                "schema_version": 2,
                "selection": "up_to"
            },
            "distinct_controllers": true,
            "retain_controller": true,
            "types_none": ["land"],
            "zones": ["battlefield"]
        });
        let run_away_together = json!({
            "categories": ["permanent"],
            "count": 2,
            "distinct_controllers": true,
            "types_any": ["creature"],
            "zones": ["battlefield"]
        });
        let grouped_distinct = json!({
            "groups": [run_away_together.clone()]
        });

        let spell = AbilityKind::Spell;
        let triggered = AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        };
        let stack_activated = AbilityKind::Activated {
            activation: _np_rules_native::game::artifacts::activation::ActivationSpec {
                access: _np_rules_native::game::artifacts::activation::ActivationAccess::BattlefieldController,
                timing: _np_rules_native::game::artifacts::activation::ActivationTiming::Priority,
                cost: _np_rules_native::game::artifacts::activation::ActivationCost {
                    mana: ManaCost {
                        generic: 1,
                        colored: [0; 6],
                    },
                    tap_source: false,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                result: _np_rules_native::game::artifacts::activation::ActivationResult::Stack,
                spend_restriction: None,
                requirements: _np_rules_native::game::artifacts::ActivationRequirements::default(),
            },
        };
        let non_resolving = AbilityKind::UnlimitedHandSize;

        for schema in [&grasp_of_fate, &run_away_together, &grouped_distinct] {
            assert!(should_lower_target_groups(true, &spell, schema));
            assert!(should_lower_target_groups(true, &triggered, schema));
            assert!(should_lower_target_groups(true, &stack_activated, schema));
            assert!(!should_lower_target_groups(true, &non_resolving, schema));
            assert!(!should_lower_target_groups(false, &spell, schema));
            assert!(!should_lower_target_groups(false, &triggered, schema));
        }

        let dummy_card = base_record("Run Away Together", "Instant", Some("{1}{U}"));
        let dummy_prog = base_program();
        let dummy_ability = AbilityIR::default();
        let v6_ctx = LoweringContext::new(&dummy_card, &dummy_prog, 6)
            .for_ability(&dummy_ability)
            .expect("v6 ability context");
        let groups = targets::lower_target_groups(&v6_ctx, &run_away_together)
            .expect("v6 distinct_controllers lowers via target_groups");
        assert_eq!(groups.len(), 1);
        assert!(groups[0].distinct_controllers);

        let v5_ctx = LoweringContext::new(&dummy_card, &dummy_prog, 5)
            .for_ability(&dummy_ability)
            .expect("v5 ability context");
        assert!(
            targets::lower_targets(&v5_ctx, &run_away_together).is_err(),
            "v5 must stay strict for distinct_controllers"
        );
        assert!(
            targets::lower_target_groups(&v5_ctx, &run_away_together).is_err(),
            "v5 lower_target_groups must reject distinct_controllers"
        );

        let up_to_two = json!({
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "types_any": ["creature"],
            "up_to": 2
        });
        let up_to_one = json!({
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "types_any": ["creature"],
            "up_to": 1
        });
        let min_max_range = json!({
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "types_any": ["creature"],
            "min": 1,
            "max": 3
        });
        let any_number_zero = json!({
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "types_any": ["creature"],
            "min": 0,
            "max": 0
        });
        let allocated = json!({
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "types_any": ["creature"],
            "up_to": 3,
            "target_counter_allocation": { "schema_version": 1, "total": 3 }
        });
        let bounce_fx = vec![json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 2
        })];
        let modify_fx = vec![json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "cards": "$targets",
            "maximum_targets": 3,
            "power": 1,
            "toughness": 1,
            "keywords": [],
            "schema_version": 6
        })];
        let counter_fx = vec![json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "cards": "$targets",
            "counter": "+1/+1",
            "amount": 1,
            "maximum_targets": 3
        })];
        let unrelated_fx = vec![json!({
            "op": "destroy_permanent",
            "card": "$target.0"
        })];
        let card_target_fx = vec![json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$target.0",
            "power": 1,
            "toughness": 1,
            "keywords": [],
            "schema_version": 6
        })];

        assert!(should_lower_target_groups_for_ability(
            true,
            &spell,
            &up_to_two,
            &bounce_fx
        ));
        assert!(should_lower_target_groups_for_ability(
            true,
            &triggered,
            &min_max_range,
            &modify_fx
        ));
        assert!(should_lower_target_groups_for_ability(
            true,
            &stack_activated,
            &min_max_range,
            &counter_fx
        ));
        assert!(!should_lower_target_groups_for_ability(
            true,
            &spell,
            &up_to_one,
            &counter_fx
        ));
        let single_modify_fx = vec![json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "cards": "$targets",
            "maximum_targets": 1,
            "power": -1,
            "toughness": -1,
            "keywords": [],
            "schema_version": 6
        })];
        assert!(should_lower_target_groups_for_ability(
            true,
            &triggered,
            &up_to_one,
            &single_modify_fx
        ));
        assert!(should_lower_target_groups_for_ability(
            true,
            &stack_activated,
            &up_to_one,
            &vec![
                json!({
                    "op": "place_counters_on_targets",
                    "source": "$source",
                    "cards": "$targets",
                    "counter": "+1/+1",
                    "amount": 1,
                    "maximum_targets": 1,
                    "schema_version": 2
                }),
                json!({
                    "op": "apply_source_characteristics_until_end_of_turn",
                    "cards": "$targets",
                    "maximum_targets": 1,
                    "power": 0,
                    "toughness": 0,
                    "keywords": ["First Strike"],
                    "schema_version": 6
                })
            ]
        ));
        assert!(should_lower_target_groups_for_ability(
            true,
            &spell,
            &up_to_one,
            &vec![
                single_modify_fx[0].clone(),
                json!({ "op": "amass", "subtype": "Zombie", "amount": 2 })
            ]
        ));
        assert!(!should_lower_target_groups_for_ability(
            false,
            &triggered,
            &up_to_one,
            &single_modify_fx
        ));
        assert!(!should_lower_target_groups_for_ability(
            true,
            &spell,
            &any_number_zero,
            &counter_fx
        ));
        assert!(!should_lower_target_groups_for_ability(
            true,
            &spell,
            &allocated,
            &counter_fx
        ));
        assert!(!should_lower_target_groups_for_ability(
            true,
            &spell,
            &up_to_two,
            &unrelated_fx
        ));
        assert!(!should_lower_target_groups_for_ability(
            true,
            &spell,
            &up_to_two,
            &card_target_fx
        ));
        assert!(!should_lower_target_groups_for_ability(
            false,
            &spell,
            &up_to_two,
            &bounce_fx
        ));
        assert!(!should_lower_target_groups_for_ability(
            true,
            &non_resolving,
            &up_to_two,
            &bounce_fx
        ));

        // Wave 4B Group A + Wave 5A: safe non-target follow-ups
        // (life, draw, search_named_library_or_graveyard, scry, tempt_with_the_ring, create_token).
        let counters_up_to_two = vec![json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "cards": "$targets",
            "counter": "+1/+1",
            "amount": 1,
            "maximum_targets": 2
        })];
        for followup in [
            json!({ "op": "life", "delta": 2, "player": "$controller" }),
            json!({ "op": "draw", "count": 1, "player": "$controller", "private": true }),
            json!({
                "op": "search_named_library_or_graveyard",
                "player": "$controller",
                "search": { "name": "Basri, Devoted Paladin", "optional": true, "schema_version": 1 }
            }),
            json!({ "op": "scry", "count": 1, "player": "$controller" }),
            json!({ "op": "tempt_with_the_ring", "player": "$controller" }),
            json!({ "op": "create_token", "controller": "$controller", "name": "Food Token", "quantity": 1 }),
        ] {
            let mut mixed = counters_up_to_two.clone();
            mixed.push(followup);
            assert!(should_lower_target_groups_for_ability(
                true,
                &spell,
                &up_to_two,
                &mixed
            ));
        }

        // Baral's Expertise `choose_objects` (bounded_hand_cast) remains excluded.
        let mut choose_mixed = counters_up_to_two.clone();
        choose_mixed.push(json!({ "op": "choose_objects", "player": "$controller" }));
        assert!(!should_lower_target_groups_for_ability(
            true,
            &spell,
            &up_to_two,
            &choose_mixed
        ));

        // Court of Garenbrig's conditional followup remains excluded (SplitTwo unsupported at runtime).
        let mut cond_mixed = counters_up_to_two.clone();
        cond_mixed.push(json!({ "op": "apply_if_public_condition", "player": "$controller" }));
        assert!(!should_lower_target_groups_for_ability(
            true,
            &triggered,
            &up_to_two,
            &cond_mixed
        ));

        // Follow-up referencing `$target` fails closed.
        let mut target_ref_mixed = counters_up_to_two;
        target_ref_mixed.push(json!({ "op": "life", "delta": 2, "player": "$target.0" }));
        assert!(!should_lower_target_groups_for_ability(
            true,
            &spell,
            &up_to_two,
            &target_ref_mixed
        ));
    }

    #[test]
    fn lowers_vivid_marsh_stacked_self_tapped_counter_entry_v2() {
        use _np_rules_native::game::artifacts::entry::EntryRule;
        use _np_rules_native::game::artifacts::instruction::CounterKind;

        let card = base_record("Vivid Marsh", "Land", None);
        let program = base_program();
        let header = validate_header(&card, &program, 6).expect("parse header");
        let base_ctx = LoweringContext::new(&card, &program, 6);
        let ability = AbilityIR {
            key: "a1".into(),
            ability_id: "a1".into(),
            event: "zone.change".into(),
            active_zone: "all".into(),
            trust_level: "trusted".into(),
            coverage: vec!["current_ability_fragment_required".into()],
            handlers: vec![json!({
                "handler_id": "replacement.zone.self-tapped-counter-entry.v2",
                "schema_version": 2,
                "event": "zone.change",
                "rule_id": "614.1c",
                "counter_name": "charge",
                "amount": 2,
                "optional": false
            })],
            ..AbilityIR::default()
        };
        let mut aura_enchant = None;
        let mut implicit_spell_cost = None;
        let mut derivatives = Vec::new();
        let outcome = lower_single_ability(
            &base_ctx,
            &ability,
            &header,
            &mut aura_enchant,
            &mut implicit_spell_cost,
            &mut derivatives,
        )
        .expect("vivid marsh lowers cleanly");
        assert!(outcome.ability.is_none());
        assert_eq!(outcome.extra_abilities.len(), 2);
        assert_eq!(outcome.extra_abilities[0].id, "a1:tapped");
        assert_eq!(outcome.extra_abilities[1].id, "a1:counters");
        assert_eq!(
            outcome.extra_abilities[0].kind,
            AbilityKind::Entry {
                rule: EntryRule::Tapped,
            }
        );
        assert_eq!(
            outcome.extra_abilities[1].kind,
            AbilityKind::Entry {
                rule: EntryRule::Counters {
                    counter: CounterKind::Charge,
                    amount: 2,
                },
            }
        );
        assert_ne!(
            EntryRule::Tapped.stacking_axis(),
            EntryRule::Counters {
                counter: CounterKind::Charge,
                amount: 2,
            }
            .stacking_axis()
        );
    }

    #[test]
    fn scheduled_keyword_evidence_requires_the_typed_mill_or_blight_operation() {
        use _np_rules_native::game::artifacts::{ApnapSelection, CounterKind};
        use _np_rules_native::game::artifacts::ApnapAction;
        let ability = |instructions| make_ability(
            "test:scheduled-keyword".into(), AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            }, vec![], instructions, None, vec![], None,
        );
        let exact = ability(vec![
            Operation::Library { instruction: LibraryInstruction::MillEnchantedPlayerByTurnGraveyardArrivals },
            Operation::ChooseCardsApnap { selection: ApnapSelection::controller_blight_one() },
        ]);
        let evidence = collect_lowered_keyword_evidence(&[exact], &[]).unwrap();
        assert!(evidence.has_mill && evidence.has_blight);
        let mut different = ApnapSelection::controller_blight_one();
        different.action = ApnapAction::PlaceCounters { kind: CounterKind::PlusOnePlusOne, amount: 1 };
        let evidence = collect_lowered_keyword_evidence(
            &[ability(vec![Operation::ChooseCardsApnap { selection: different }])], &[],
        ).unwrap();
        assert!(!evidence.has_mill && !evidence.has_blight);
    }

    #[test]
    fn hand_size_adjustment_guard_and_w7m_keyword_closures() {
        use _np_rules_native::game::artifacts::entry::EntryRule;
        use _np_rules_native::game::artifacts::instruction::{CounterKind, OptionalPaymentCost};
        use _np_rules_native::game::artifacts::instruction_path::EffectCondition;
        use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
        use _np_rules_native::game::artifacts::quantity::{AmountExpr, PublicCondition};
        use _np_rules_native::game::artifacts::{HandSizeScope, ManaRetention, RecipientRef};
        use _np_rules_native::game::events::{
            Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming,
        };

        // 1. HandSizeAdjustment is treated as a static descriptor in mod.rs.
        assert!(is_static_descriptor_kind(
            &AbilityKind::HandSizeAdjustment {
                delta: 2,
                player_scope: HandSizeScope::Controller,
            }
        ));
        assert!(is_static_descriptor_kind(&AbilityKind::UnlimitedHandSize));
        assert!(!is_static_descriptor_kind(&AbilityKind::Spell));

        // 2. Entry-rule keyword closures (bloodthirst, sunburst, riot) fail closed without evidence.
        let prog = base_program();
        for (kw, entry_rule) in [
            ("Bloodthirst", EntryRule::Bloodthirst { amount: 2 }),
            (
                "Sunburst",
                EntryRule::Sunburst {
                    counter: CounterKind::PlusOnePlusOne,
                },
            ),
            ("Riot", EntryRule::Riot { amount: 1 }),
        ] {
            let mut rec = base_record("Keyword Test", "Artifact Creature — Construct", Some("{2}"));
            rec.power = Some("2".to_string());
            rec.toughness = Some("2".to_string());
            rec.keywords = vec![kw.to_string()];
            let header = validate_header(&rec, &prog, 6).unwrap();
            let ab = make_ability(
                format!("{ORACLE_ID}:entry:{kw}"),
                AbilityKind::Entry { rule: entry_rule },
                vec![],
                vec![],
                None,
                vec![],
                None,
            );
            assert!(
                finalize_card_definition(
                    &rec,
                    &prog,
                    &header,
                    6,
                    vec![ab],
                    vec![],
                    BTreeSet::new(),
                    BTreeSet::new(),
                    None,
                    None,
                    &[],
                )
                .is_ok(),
                "{kw} should reconcile from EntryRule"
            );
            assert!(
                finalize_card_definition(
                    &rec,
                    &prog,
                    &header,
                    6,
                    vec![],
                    vec![],
                    BTreeSet::new(),
                    BTreeSet::new(),
                    None,
                    None,
                    &[],
                )
                .is_err(),
                "{kw} must fail closed without EntryRule"
            );
        }

        // 3. Instruction-evidence closures (cumulative upkeep, blight, adapt, firebending, level up).
        let cu_op = Operation::CumulativeUpkeep {
            cost_per_counter: ManaCost {
                generic: 1,
                colored: [0; 6],
            },
        };
        let blight_op = Operation::OfferOptionalPayment {
            payer: RecipientRef::Controller,
            cost: OptionalPaymentCost::Blight {
                predicate: ObjectPredicate::default(),
                amount: 1,
            },
            mandatory: false,
            then_body: vec![Operation::Draw { amount: 1 }],
            else_body: vec![],
        };
        let adapt_op = Operation::Conditional {
            condition: EffectCondition::PublicCondition(PublicCondition::SourceCounterAtLeast {
                counter: CounterKind::PlusOnePlusOne,
                minimum: 1,
            }),
            then_body: vec![],
            else_body: vec![Operation::AddSourceCounters {
                kind: CounterKind::PlusOnePlusOne,
                count: 2,
            }],
        };
        let firebending_op = Operation::AddMana {
            color: ManaColor::Red,
            amount: AmountExpr::Fixed(1),
            retain_until: ManaRetention::EndOfCombat,
            spend_restriction: None,
            recipient: None,
        };
        let level_up_op = Operation::AddSourceCounters {
            kind: CounterKind::Level,
            count: 1,
        };
        let triggered_attack = AbilityKind::Triggered {
            event: TriggerEvent::SelfAttacked,
        };
        let activated = AbilityKind::Activated {
            activation: _np_rules_native::game::artifacts::activation::ActivationSpec {
                access: _np_rules_native::game::artifacts::activation::ActivationAccess::BattlefieldController,
                timing: _np_rules_native::game::artifacts::activation::ActivationTiming::Sorcery,
                cost: _np_rules_native::game::artifacts::activation::ActivationCost {
                    mana: ManaCost {
                        generic: 2,
                        colored: [0; 6],
                    },
                    tap_source: false,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                result: _np_rules_native::game::artifacts::activation::ActivationResult::Stack,
                spend_restriction: None,
                requirements: _np_rules_native::game::artifacts::ActivationRequirements::default(),
            },
        };
        for (kw, kind, op) in [
            ("Cumulative upkeep", triggered_attack.clone(), cu_op),
            ("Blight", triggered_attack.clone(), blight_op),
            ("Adapt", activated.clone(), adapt_op),
            ("Firebending", triggered_attack.clone(), firebending_op),
            ("Level up", activated, level_up_op),
        ] {
            let mut rec = base_record("Op Kw Test", "Creature — Human", Some("{R}"));
            rec.power = Some("2".to_string());
            rec.toughness = Some("2".to_string());
            rec.colors = vec!["R".to_string()];
            rec.color_identity = vec!["R".to_string()];
            rec.keywords = vec![kw.to_string()];
            let header = validate_header(&rec, &prog, 6).unwrap();
            let ab = make_ability(
                format!("{ORACLE_ID}:op:{kw}"),
                kind,
                vec![],
                vec![op],
                None,
                vec![],
                None,
            );
            assert!(
                finalize_card_definition(
                    &rec,
                    &prog,
                    &header,
                    6,
                    vec![ab],
                    vec![],
                    BTreeSet::new(),
                    BTreeSet::new(),
                    None,
                    None,
                    &[],
                )
                .is_ok(),
                "{kw} should reconcile from matching lowered op"
            );
            assert!(
                finalize_card_definition(
                    &rec,
                    &prog,
                    &header,
                    6,
                    vec![],
                    vec![],
                    BTreeSet::new(),
                    BTreeSet::new(),
                    None,
                    None,
                    &[],
                )
                .is_err(),
                "{kw} must fail closed without evidence"
            );
        }

        // 4. Spell-form CR 207.2c ability words reconcile when the Spell lowered,
        //    but still reject empty abilities and missing dash labels.
        let mut sm_rec = base_record("Spell Mastery Test", "Instant", Some("{U}"));
        sm_rec.colors = vec!["U".to_string()];
        sm_rec.color_identity = vec!["U".to_string()];
        sm_rec.keywords = vec!["Spell mastery".to_string()];
        sm_rec.oracle_text =
            "Spell mastery \u{2014} If there are two or more instant and sorcery cards in your graveyard, draw a card."
                .to_string();
        let sm_header = validate_header(&sm_rec, &prog, 6).unwrap();
        let sm_spell = make_ability(
            format!("{ORACLE_ID}:spell:1"),
            AbilityKind::Spell,
            vec![],
            vec![Operation::Draw { amount: 1 }],
            None,
            vec![],
            None,
        );
        assert!(
            finalize_card_definition(
                &sm_rec,
                &prog,
                &sm_header,
                6,
                vec![sm_spell],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        assert!(
            finalize_card_definition(
                &sm_rec,
                &prog,
                &sm_header,
                6,
                vec![],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );

        // 5. Self-death trigger keyword recording (afterlife + soulshift).
        let self_gy = TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::PutIntoGraveyard,
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate::default(),
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::OneOrMore,
            limit: None,
            intervening: None,
        });
        let afterlife_ir = AbilityIR {
            capability_dependencies: vec!["trigger.keyword.afterlife.fixed".to_string()],
            ..AbilityIR::default()
        };
        let mut pseudo = Vec::new();
        record_self_death_trigger_keywords(
            &afterlife_ir,
            &self_gy,
            &[Operation::Draw { amount: 1 }],
            &mut pseudo,
        );
        assert!(
            pseudo.is_empty(),
            "afterlife requires a token-creation operation"
        );
        let soulshift_ir = AbilityIR {
            capability_dependencies: vec!["trigger.keyword.soulshift.fixed".to_string()],
            ..AbilityIR::default()
        };
        record_self_death_trigger_keywords(
            &soulshift_ir,
            &self_gy,
            &[Operation::Draw { amount: 1 }],
            &mut pseudo,
        );
        assert_eq!(pseudo, vec!["soulshift".to_string()]);
        let mut attack_pseudo = Vec::new();
        record_self_death_trigger_keywords(
            &soulshift_ir,
            &TriggerEvent::SelfAttacked,
            &[Operation::Draw { amount: 1 }],
            &mut attack_pseudo,
        );
        assert!(attack_pseudo.is_empty());
    }

    #[test]
    fn reconcile_persist_undying_keywords_closure_and_fail_closed() {
        use _np_rules_native::game::artifacts::instruction::CounterKind;
        use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
        use _np_rules_native::game::events::{
            Cardinality, InterveningCondition, SourceRoster, SubjectRelation, Subscription, Timing,
            ZoneTiming,
        };

        let prog = base_program();

        for (printed_kw, counter_str, entry_counter, wrong_counter) in [
            (
                "Persist",
                "-1/-1",
                CounterKind::MinusOneMinusOne,
                CounterKind::PlusOnePlusOne,
            ),
            (
                "Undying",
                "+1/+1",
                CounterKind::PlusOnePlusOne,
                CounterKind::MinusOneMinusOne,
            ),
        ] {
            let mut rec = base_record(
                &format!("{printed_kw} Test"),
                "Creature \u{2014} Spirit",
                Some("{1}{G}"),
            );
            rec.colors = vec!["G".to_string()];
            rec.color_identity = vec!["G".to_string()];
            rec.keywords = vec![printed_kw.to_string()];
            rec.power = Some("2".to_string());
            rec.toughness = Some("2".to_string());
            let header = validate_header(&rec, &prog, 6).expect("valid creature header");

            let trigger_event = |counter: &str| AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::PutIntoGraveyard,
                        subject: SubjectRelation::Source,
                        predicate: ObjectPredicate::default(),
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::SourceCounterAbsent {
                        counter: counter.to_string(),
                    }),
                }),
            };

            let valid_ab = make_ability(
                format!("{ORACLE_ID}:trig:1"),
                trigger_event(counter_str),
                vec![],
                vec![Operation::DeathReturnWithCounter { entry_counter }],
                None,
                vec![],
                None,
            );
            assert!(
                finalize_card_definition(
                    &rec,
                    &prog,
                    &header,
                    6,
                    vec![valid_ab],
                    vec![],
                    BTreeSet::new(),
                    BTreeSet::new(),
                    None,
                    None,
                    &[],
                )
                .is_ok(),
                "{printed_kw} should reconcile with matching DeathReturnWithCounter trigger"
            );

            // Fail closed when the trigger ability is absent.
            assert!(
                finalize_card_definition(
                    &rec,
                    &prog,
                    &header,
                    6,
                    vec![],
                    vec![],
                    BTreeSet::new(),
                    BTreeSet::new(),
                    None,
                    None,
                    &[],
                )
                .is_err(),
                "{printed_kw} must fail closed when DeathReturnWithCounter trigger is absent"
            );

            // Fail closed when DeathReturnWithCounter instruction is absent.
            let missing_op_ab = make_ability(
                format!("{ORACLE_ID}:trig:1"),
                trigger_event(counter_str),
                vec![],
                vec![Operation::Draw { amount: 1 }],
                None,
                vec![],
                None,
            );
            assert!(
                finalize_card_definition(
                    &rec,
                    &prog,
                    &header,
                    6,
                    vec![missing_op_ab],
                    vec![],
                    BTreeSet::new(),
                    BTreeSet::new(),
                    None,
                    None,
                    &[],
                )
                .is_err(),
                "{printed_kw} must fail closed without Operation::DeathReturnWithCounter"
            );

            // Fail closed when the entry counter does not match the printed keyword.
            let wrong_counter_ab = make_ability(
                format!("{ORACLE_ID}:trig:1"),
                trigger_event(counter_str),
                vec![],
                vec![Operation::DeathReturnWithCounter {
                    entry_counter: wrong_counter,
                }],
                None,
                vec![],
                None,
            );
            assert!(
                finalize_card_definition(
                    &rec,
                    &prog,
                    &header,
                    6,
                    vec![wrong_counter_ab],
                    vec![],
                    BTreeSet::new(),
                    BTreeSet::new(),
                    None,
                    None,
                    &[],
                )
                .is_err(),
                "{printed_kw} must fail closed when DeathReturnWithCounter counter mismatches"
            );
        }
    }

    #[test]
    fn modal_activated_stack_lowers_on_v6_and_rejects_v5() {
        use _np_rules_native::game::artifacts::activation::{
            ActivationAccess, ActivationCost, ActivationResult, ActivationSpec, ActivationTiming,
            ManaOutput,
        };

        let make_activation = |result: ActivationResult| AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: ManaCost {
                        generic: 1,
                        colored: [0; 6],
                    },
                    tap_source: false,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                result,
                spend_restriction: None,
                requirements: _np_rules_native::game::artifacts::ActivationRequirements::default(),
            },
        };

        let modal_schema = json!({
            "mode_count": 1,
            "modes": {
                "mode_1": {
                    "effects": [{
                        "op": "draw",
                        "player": "$controller",
                        "count": 1,
                        "private": true
                    }],
                    "mechanics": ["cr-121-drawing"]
                },
                "mode_2": {
                    "effects": [{
                        "op": "draw",
                        "player": "$controller",
                        "count": 2,
                        "private": true
                    }],
                    "mechanics": ["cr-121-drawing"]
                }
            }
        });
        let non_modal_schema = json!({
            "zones": ["player"],
            "categories": ["player"],
            "count": 1
        });
        let modal_opt = Some(modal_schema.clone());
        let non_modal_opt = Some(non_modal_schema);

        let stack_activated = make_activation(ActivationResult::Stack);
        let mana_activated = make_activation(ActivationResult::Mana(ManaOutput::ChosenColor));
        let triggered = AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        };
        let non_resolving = AbilityKind::UnlimitedHandSize;

        // Gate: v6 admits empty-modes Triggered and Activated(Stack) only.
        assert!(should_lower_ability_modes(
            true,
            true,
            &stack_activated,
            &modal_opt
        ));
        assert!(should_lower_ability_modes(
            true, true, &triggered, &modal_opt
        ));
        assert!(!should_lower_ability_modes(
            true,
            false,
            &stack_activated,
            &modal_opt
        ));
        assert!(!should_lower_ability_modes(
            true,
            true,
            &stack_activated,
            &non_modal_opt
        ));
        assert!(!should_lower_ability_modes(
            true,
            true,
            &mana_activated,
            &modal_opt
        ));
        assert!(!should_lower_ability_modes(
            true,
            true,
            &non_resolving,
            &modal_opt
        ));
        assert!(!should_lower_ability_modes(
            false,
            true,
            &stack_activated,
            &modal_opt
        ));
        assert!(!should_lower_ability_modes(
            false, true, &triggered, &modal_opt
        ));

        // Branch exclusivity: top-level effects stay rejected; object costs allowed on activated only.
        assert!(validate_modal_ability_branch_exclusivity(false, true, false).is_ok());
        assert!(validate_modal_ability_branch_exclusivity(false, true, true).is_ok());
        assert!(validate_modal_ability_branch_exclusivity(false, false, false).is_err());
        assert!(validate_modal_ability_branch_exclusivity(true, true, false).is_ok());
        assert!(validate_modal_ability_branch_exclusivity(true, true, true).is_err());
        assert!(validate_modal_ability_branch_exclusivity(true, false, false).is_err());

        // V6 lowers modal branches cleanly; mode instructions/targets stay strict.
        let card = base_record("Insidious Fungus", "Creature — Fungus", Some("{G}"));
        let program = base_program();
        let ability = AbilityIR::default();
        let v6_ctx = LoweringContext::new(&card, &program, 6)
            .for_ability(&ability)
            .expect("v6 ability context");
        let mut derivatives = Vec::new();
        let mut extra_abilities = Vec::new();
        let lowered = lower_modes(
            &v6_ctx,
            &modal_schema,
            true,
            &mut derivatives,
            &mut extra_abilities,
        )
        .expect("v6 modal activated stack branches should lower");
        let modes = lowered.modes;
        assert_eq!(lowered.mode_count, None);
        assert_eq!(lowered.min_modes, None);
        assert_eq!(lowered.max_modes, None);
        assert!(!lowered.allow_repeat_modes);
        assert_eq!(modes.len(), 2);
        assert_eq!(modes[0].id, ModeId(0));
        assert_eq!(modes[0].instructions, vec![Operation::Draw { amount: 1 }]);
        assert_eq!(modes[1].id, ModeId(1));
        assert_eq!(modes[1].instructions, vec![Operation::Draw { amount: 2 }]);
        assert!(modes[0].targets.is_empty());
        assert!(modes[1].targets.is_empty());

        let mut bad_branch_schema = modal_schema.clone();
        bad_branch_schema["modes"]["mode_2"]["effects"] = json!([]);
        assert!(
            lower_modes(
                &v6_ctx,
                &bad_branch_schema,
                true,
                &mut derivatives,
                &mut extra_abilities,
            )
            .is_err(),
            "empty mode branch effects must fail closed"
        );

        let mut bad_instruction_schema = modal_schema.clone();
        bad_instruction_schema["modes"]["mode_1"]["effects"][0]["private"] = json!(false);
        assert!(
            lower_modes(
                &v6_ctx,
                &bad_instruction_schema,
                true,
                &mut derivatives,
                &mut extra_abilities,
            )
            .is_err(),
            "invalid mode branch instruction must fail closed"
        );

        let mut bad_target_schema = modal_schema.clone();
        bad_target_schema["modes"]["mode_1"]["extra_bad_target_key"] = json!(true);
        assert!(
            lower_modes(
                &v6_ctx,
                &bad_target_schema,
                true,
                &mut derivatives,
                &mut extra_abilities,
            )
            .is_err(),
            "invalid mode branch target schema must fail closed"
        );

        // V5 stays strict: gate rejects and fallback target lowering rejects the modal schema.
        let v5_ctx = LoweringContext::new(&card, &program, 5)
            .for_ability(&ability)
            .expect("v5 ability context");
        assert!(
            targets::lower_targets(&v5_ctx, &modal_schema).is_err(),
            "v5 fallback lower_targets must reject modal schema"
        );

        // Variable bounds (Black Market Connections 1..=3, Flash Thompson 1..=2)
        // omit exact mode_count so mode_body never sees a conflicting range.
        let mode_branch = json!({
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
            "mechanics": ["cr-121-drawing-a-card"]
        });
        let bmc_schema = json!({
            "mode_count": 1,
            "min_modes": 1,
            "max_modes": 3,
            "modes": {
                "mode_1": mode_branch,
                "mode_2": mode_branch,
                "mode_3": mode_branch
            }
        });
        let bmc = lower_modes(&v6_ctx, &bmc_schema, true, &mut derivatives, &mut extra_abilities)
            .expect("bmc variable modal bounds lower");
        assert_eq!(bmc.mode_count, None);
        assert_eq!(bmc.min_modes, Some(1));
        assert_eq!(bmc.max_modes, Some(3));
        assert!(!bmc.allow_repeat_modes);

        let flash_schema = json!({
            "mode_count": 1,
            "min_modes": 1,
            "max_modes": 2,
            "modes": {
                "mode_1": mode_branch,
                "mode_2": mode_branch
            }
        });
        let flash =
            lower_modes(&v6_ctx, &flash_schema, true, &mut derivatives, &mut extra_abilities)
                .expect("flash variable modal bounds lower");
        assert_eq!(flash.mode_count, None);
        assert_eq!(flash.min_modes, Some(1));
        assert_eq!(flash.max_modes, Some(2));
        assert!(!flash.allow_repeat_modes);

        // Exact mode_count > 1 and repeatable modes preserve exact compatibility.
        let exact_schema = json!({
            "mode_count": 2,
            "modes": {
                "mode_1": mode_branch,
                "mode_2": mode_branch,
                "mode_3": mode_branch
            }
        });
        let exact =
            lower_modes(&v6_ctx, &exact_schema, true, &mut derivatives, &mut extra_abilities)
                .expect("exact multi-mode lowers");
        assert_eq!(exact.mode_count, Some(2));
        assert_eq!(exact.min_modes, None);
        assert_eq!(exact.max_modes, None);
        assert!(!exact.allow_repeat_modes);

        let repeat_schema = json!({
            "mode_count": 3,
            "min_modes": 1,
            "max_modes": 3,
            "allow_repeat_modes": true,
            "modes": {
                "mode_1": mode_branch,
                "mode_2": mode_branch
            }
        });
        let repeat =
            lower_modes(&v6_ctx, &repeat_schema, true, &mut derivatives, &mut extra_abilities)
                .expect("repeatable variable modes lower");
        assert_eq!(repeat.mode_count, None);
        assert_eq!(repeat.min_modes, Some(1));
        assert_eq!(repeat.max_modes, Some(3));
        assert!(repeat.allow_repeat_modes);

        // Conditional cast_mode_limit threads cleanly through lower_modes.
        let commander_schema = json!({
            "mode_count": 1,
            "min_modes": 1,
            "max_modes": 2,
            "cast_mode_limit": {"condition": "controls_commander", "schema_version": 1},
            "modes": {
                "mode_1": mode_branch,
                "mode_2": mode_branch
            }
        });
        let commander =
            lower_modes(&v6_ctx, &commander_schema, true, &mut derivatives, &mut extra_abilities)
                .expect("cast_mode_limit controls_commander lowers");
        assert_eq!(commander.mode_count, None);
        assert_eq!(commander.min_modes, Some(1));
        assert_eq!(commander.max_modes, Some(2));
        assert!(!commander.allow_repeat_modes);
        assert_eq!(
            commander.cast_mode_limit,
            Some(_np_rules_native::game::artifacts::cost::CastModeLimitSpec {
                condition:
                    _np_rules_native::game::artifacts::cost::CastModeLimitCondition::ControlsCommander,
            })
        );
    }

    #[test]
    fn reconcile_power_up_learn_vanishing_double_locked_and_adversarial() {
        use _np_rules_native::game::artifacts::activation_requirements::{
            ActivationRequirements, ActivationUseLimit,
        };
        use _np_rules_native::game::artifacts::entry::EntryRule;
        use _np_rules_native::game::artifacts::instruction::{CounterKind, OptionalPaymentCost};
        use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
        use _np_rules_native::game::artifacts::recipient::RecipientRef;
        use _np_rules_native::game::artifacts::trigger::{PlayerRelation, TriggerEvent};
        use _np_rules_native::game::artifacts::{
            ActivationCost, ActivationResult, ActivationSpec, ActivationTiming, ManaCost,
        };
        use _np_rules_native::game::events::{
            Cardinality, InterveningCondition, SourceRoster, StepPlayer, SubjectRelation,
            Subscription, Timing,
        };
        use _np_rules_native::game::scheduler::Step;

        // --- Power-up positive & negative (missing PowerUpOnce / pre-v6) ---
        let power_up_ab = AbilityDefinition {
            id: "ab1".into(),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 0,
                            colored: [0; 6],
                        },
                        tap_source: false,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        energy_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        selected_cost: None,
                        station: None,
                    },
                    requirements: ActivationRequirements {
                        limit: Some(ActivationUseLimit::PowerUpOnce),
                        ..ActivationRequirements::default()
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                },
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let mut expected = BTreeSet::from(["power-up".to_string()]);
        let mut actual = BTreeSet::new();
        reconcile_power_up_learn_vanishing_keywords(
            6,
            &expected,
            &[],
            &[power_up_ab.clone()],
            &[],
            &mut actual,
        );
        assert!(actual.contains("power-up"));

        actual.clear();
        reconcile_power_up_learn_vanishing_keywords(
            5,
            &expected,
            &[],
            &[power_up_ab],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("power-up"), "power-up requires schema v6+");

        // --- Learn positive & non-Learn rummage negative (Keldon Raider collision) ---
        let learn_op = Operation::OfferOptionalPayment {
            payer: RecipientRef::Controller,
            cost: OptionalPaymentCost::Discard {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Hand],
                    ..ObjectPredicate::default()
                },
                amount: 1,
            },
            then_body: vec![Operation::Draw { amount: 1 }],
            else_body: Vec::new(),
            mandatory: false,
        };
        let learn_ab = AbilityDefinition {
            id: "spell:front".into(),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: vec![learn_op],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let learn_ir = AbilityIR {
            ability_id: "spell:front".into(),
            effects: vec![json!({
                "op": "offer_optional_mana_payment",
                "action": "learn",
                "player": "$controller",
                "rules_scope": "commander",
                "schema_version": 5
            })],
            ..AbilityIR::default()
        };
        let rummage_ir = AbilityIR {
            ability_id: "spell:front".into(),
            effects: vec![json!({
                "op": "offer_optional_mana_payment",
                "payment": { "kind": "discard", "amount": 1 },
                "effects": [{ "op": "draw", "count": 1 }]
            })],
            ..AbilityIR::default()
        };
        expected = BTreeSet::from(["learn".to_string()]);
        actual.clear();
        reconcile_power_up_learn_vanishing_keywords(
            6,
            &expected,
            &[learn_ir],
            &[learn_ab.clone()],
            &[],
            &mut actual,
        );
        assert!(actual.contains("learn"));

        actual.clear();
        reconcile_power_up_learn_vanishing_keywords(
            6,
            &expected,
            &[rummage_ir],
            &[learn_ab],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("learn"), "non-Learn rummage must not reconcile learn");

        // --- Vanishing 3-leg positive & 2-of-3 / split-face negative ---
        let v_entry = AbilityDefinition {
            id: "static:front:n1".into(),
            kind: AbilityKind::Entry {
                rule: EntryRule::Counters {
                    counter: CounterKind::Time,
                    amount: 3,
                },
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let v_upkeep = AbilityDefinition {
            id: "trigger:front:n1".into(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Step {
                        step: Step::Upkeep,
                        player: StepPlayer::Controller(PlayerRelation::Controller),
                        only_first_postcombat_main: false,
                    },
                    cardinality: Cardinality::OneOrMore,
                    limit: None,
                    intervening: Some(InterveningCondition::SourceCounterAtLeast {
                        counter: "time".to_string(),
                        minimum: 1,
                    }),
                }),
            },
            targets: Vec::new(),
            instructions: vec![Operation::RemoveCounters {
                target: None,
                kind: CounterKind::Time,
                count: 1,
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let v_sac = AbilityDefinition {
            id: "trigger:front:n1:last-time-counter".into(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::CounterRemoved {
                        subject: SubjectRelation::Source,
                        predicate: ObjectPredicate::default(),
                        counter: Some("time".to_string()),
                        last_only: true,
                        exile_source: false,
                        owner_only: false,
                    },
                    cardinality: Cardinality::OneOrMore,
                    limit: None,
                    intervening: None,
                }),
            },
            targets: Vec::new(),
            instructions: vec![Operation::SacrificeSource],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        expected = BTreeSet::from(["vanishing".to_string()]);
        actual.clear();
        reconcile_power_up_learn_vanishing_keywords(
            6,
            &expected,
            &[],
            &[v_entry.clone(), v_upkeep.clone(), v_sac.clone()],
            &[],
            &mut actual,
        );
        assert!(actual.contains("vanishing"));

        actual.clear();
        reconcile_power_up_learn_vanishing_keywords(
            6,
            &expected,
            &[],
            &[v_upkeep.clone(), v_sac.clone()],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("vanishing"), "2-of-3 legs (Flesh Duplicate) must not match");

        actual.clear();
        reconcile_power_up_learn_vanishing_keywords(
            6,
            &expected,
            &[],
            &[v_entry, v_upkeep],
            &[v_sac],
            &mut actual,
        );
        assert!(!actual.contains("vanishing"), "legs split across faces must not match");
    }

    #[test]
    fn printed_heading_bindings_table_invariants() {
        let mut pairs = BTreeSet::new();
        let mut oracle_ids = BTreeSet::new();
        for binding in PRINTED_HEADING_BINDINGS {
            assert!(binding.line >= 1, "line must be 1-based for {}", binding.host_key);
            assert!(
                binding.host_key.starts_with(&format!("{}:", binding.oracle_id)),
                "host_key {} must be scoped to oracle_id {}",
                binding.host_key,
                binding.oracle_id
            );
            assert!(
                binding.label.is_ascii() && binding.label == binding.label.to_ascii_lowercase(),
                "label {:?} must be lowercase ASCII",
                binding.label
            );
            assert!(
                pairs.insert((binding.host_key, binding.label)),
                "duplicate (host_key, label): {:?}",
                (binding.host_key, binding.label)
            );
            oracle_ids.insert(binding.oracle_id);
        }
        assert_eq!(PRINTED_HEADING_BINDINGS.len(), 114);
        assert_eq!(pairs.len(), 114);
        assert_eq!(oracle_ids.len(), 104);
    }

    #[test]
    fn reconcile_printed_heading_keywords_positive_and_fail_closed() {
        use _np_rules_native::game::artifacts::action_targets::{
            AffectedSpellController, CastCostModifier,
        };
        use _np_rules_native::game::artifacts::activation::{
            ActivationCost, ActivationResult, ActivationSpec, ActivationTiming,
        };
        use _np_rules_native::game::artifacts::activation_requirements::ActivationRequirements;
        use _np_rules_native::game::artifacts::continuous::{
            ContinuousModifier, QualifiedContinuousModifier, RecipientBinding,
        };
        use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
        use _np_rules_native::game::layers::Modifier;

        let make_src = |key: &str, ability_id: &str, face_id: Option<&str>, line: u32, template_id: &str| {
            AbilityIR {
                key: key.to_string(),
                ability_id: ability_id.to_string(),
                face_id: face_id.map(str::to_string),
                provenance: json!({
                    "template_id": template_id,
                    "source_span": { "line": line }
                }),
                ..AbilityIR::default()
            }
        };
        let make_program = |abilities: Vec<AbilityIR>| {
            let mut program = base_program();
            program.faces = vec![FaceIR {
                face_id: "front".to_string(),
                ..FaceIR::default()
            }];
            program.abilities = abilities;
            program
        };
        let make_card = |oracle_id: &str, oracle_text: &str| {
            let mut card = base_record("Test Card", "Creature — Test", Some("{1}"));
            card.oracle_id = oracle_id.to_string();
            card.oracle_text = oracle_text.to_string();
            card
        };
        let make_def = |id: &str, kind: AbilityKind, instructions: Vec<Operation>| AbilityDefinition {
            id: id.into(),
            kind,
            targets: Vec::new(),
            instructions,
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let activated_kind = || AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: ManaCost {
                        generic: 0,
                        colored: [0; 6],
                    },
                    tap_source: false,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    energy_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    selected_cost: None,
                    station: None,
                },
                requirements: ActivationRequirements::default(),
                result: ActivationResult::Stack,
                spend_restriction: None,
            },
        };
        let qualified_kind = || AbilityKind::QualifiedContinuous {
            modifier: QualifiedContinuousModifier {
                base: ContinuousModifier {
                    recipients: RecipientBinding::Battlefield {
                        predicate: ObjectPredicate::default(),
                    },
                    modifier: Modifier {
                        granted_abilities: Vec::new(),
                        power: 0,
                        toughness: 0,
                        keywords: Vec::new(),
                        remove_keywords: Vec::new(),
                        protection: Vec::new(),
                    },
                },
                condition: None,
                quantity: None,
                exclude_recipient_from_quantity: false,
                recipient_quantity: None,
                protection: Vec::new(),
                declaration_rules: Vec::new(),
                form: None,
                form_changes: Vec::new(),
                hexproof_from: Vec::new(),
                hexproof_from_qualities: Vec::new(),
                granted_abilities: Vec::new(),
                all_creature_types: false,
                leveler_bands: None,
                station_symbols: None,
                control_change: None,
            },
        };
        let cast_cost_kind = || AbilityKind::CastCost {
            modifier: CastCostModifier {
                rule: None,
                predicate: ObjectPredicate::default(),
                generic_reduction: 1,
                generic_increase: 0,
                affected_controller: AffectedSpellController::SourceController,
                quantity: None,
                applies_to_self: false,
                condition: None,
                target_condition: None,
            },
        };

        // 1. Trigger positive + negative witnesses (Jumbo Cactuar & Screamer-Killer).
        let jumbo_oid = "e0bdfbb4-3060-4492-bd9b-0c47e719400a";
        let jumbo_key = "e0bdfbb4-3060-4492-bd9b-0c47e719400a:trigger:front:n1";
        let jumbo_text = "10,000 Needles — Whenever this creature attacks, it gets +9999/+0 until end of turn.";
        let jumbo_card = make_card(jumbo_oid, jumbo_text);
        let jumbo_src = make_src(jumbo_key, "trigger:front:n1", Some("front"), 1, "fixed-typed-effect-source-attacks-trigger-v1");
        let jumbo_def = make_def(jumbo_key, AbilityKind::Triggered { event: TriggerEvent::SelfAttacked }, Vec::new());
        let jumbo_expected = BTreeSet::from(["10,000 needles".to_string()]);
        let mut actual = BTreeSet::new();
        reconcile_printed_heading_keywords(
            &jumbo_card,
            &make_program(vec![jumbo_src.clone()]),
            "front",
            &jumbo_expected,
            &[jumbo_def.clone()],
            &[],
            &mut actual,
        );
        assert!(actual.contains("10,000 needles"));

        // Bare ability_id (wrong src.key) must fail closed.
        actual.clear();
        let bare_src = make_src("trigger:front:n1", "trigger:front:n1", Some("front"), 1, "fixed-typed-effect-source-attacks-trigger-v1");
        let bare_def = make_def("trigger:front:n1", AbilityKind::Triggered { event: TriggerEvent::SelfAttacked }, Vec::new());
        reconcile_printed_heading_keywords(
            &jumbo_card,
            &make_program(vec![bare_src]),
            "front",
            &jumbo_expected,
            &[bare_def],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("10,000 needles"));

        // Missing lowered host ability must fail closed.
        actual.clear();
        reconcile_printed_heading_keywords(
            &jumbo_card,
            &make_program(vec![jumbo_src.clone()]),
            "front",
            &jumbo_expected,
            &[],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("10,000 needles"));

        // Wrong source line, wrong face, wrong kind, and duplicate src.key must fail closed.
        actual.clear();
        let wrong_line = make_src(jumbo_key, "trigger:front:n1", Some("front"), 2, "fixed-typed-effect-source-attacks-trigger-v1");
        reconcile_printed_heading_keywords(
            &jumbo_card,
            &make_program(vec![wrong_line]),
            "front",
            &jumbo_expected,
            &[jumbo_def.clone()],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("10,000 needles"));

        actual.clear();
        let wrong_face = make_src(jumbo_key, "trigger:front:n1", Some("back"), 1, "fixed-typed-effect-source-attacks-trigger-v1");
        reconcile_printed_heading_keywords(
            &jumbo_card,
            &make_program(vec![wrong_face]),
            "front",
            &jumbo_expected,
            &[jumbo_def.clone()],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("10,000 needles"));

        actual.clear();
        let wrong_kind_def = make_def(jumbo_key, activated_kind(), Vec::new());
        reconcile_printed_heading_keywords(
            &jumbo_card,
            &make_program(vec![jumbo_src.clone()]),
            "front",
            &jumbo_expected,
            &[wrong_kind_def],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("10,000 needles"));

        actual.clear();
        reconcile_printed_heading_keywords(
            &jumbo_card,
            &make_program(vec![jumbo_src.clone(), jumbo_src.clone()]),
            "front",
            &jumbo_expected,
            &[jumbo_def],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("10,000 needles"));

        // Delimiter & body strictness (internal hyphen MUST pass; ASCII dash/en-dash/empty MUST fail).
        assert!(printed_heading_line_matches("Bio-Plasmic Scream — Whenever you cast a spell.", 1, "bio-plasmic scream", false));
        assert!(!printed_heading_line_matches("10,000 Needles - Whenever this creature attacks.", 1, "10,000 needles", false));
        assert!(!printed_heading_line_matches("10,000 Needles \u{2013} Whenever this creature attacks.", 1, "10,000 needles", false));
        assert!(!printed_heading_line_matches("10,000 Needles—Whenever this creature attacks.", 1, "10,000 needles", false));
        assert!(!printed_heading_line_matches("10,000 Needles —   ", 1, "10,000 needles", false));
        assert!(!printed_heading_line_matches("\"10,000 Needles — Whenever this creature attacks.\"", 1, "10,000 needles", false));

        // 2. Static positive + sibling trap (Vexilus Praetor).
        let vex_oid = "e3a65df1-ba3a-4635-a321-8cab9a1f0740";
        let vex_key = "e3a65df1-ba3a-4635-a321-8cab9a1f0740:static:front:n3";
        let vex_card = make_card(vex_oid, "Flash\nVigilance\nAegis of the Emperor — Commanders you control have protection from everything.");
        let vex_src = make_src(vex_key, "static:front:n3", Some("front"), 3, "continuous-fixed-query-keyword-grant-v2");
        let vex_def = make_def(vex_key, qualified_kind(), Vec::new());
        let vex_expected = BTreeSet::from(["aegis of the emperor".to_string()]);
        actual.clear();
        reconcile_printed_heading_keywords(
            &vex_card,
            &make_program(vec![vex_src.clone()]),
            "front",
            &vex_expected,
            &[vex_def],
            &[],
            &mut actual,
        );
        assert!(actual.contains("aegis of the emperor"));

        actual.clear();
        let sib_def = make_def("e3a65df1-ba3a-4635-a321-8cab9a1f0740:static:front:n2", qualified_kind(), Vec::new());
        reconcile_printed_heading_keywords(
            &vex_card,
            &make_program(vec![vex_src]),
            "front",
            &vex_expected,
            &[sib_def],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("aegis of the emperor"));

        // 3. Equip flavor-word positive + missing sibling / missing equip / bad body negatives (Dragoon's Lance).
        let drag_oid = "a66c35fc-d5db-4cfd-9b85-d70b001d83d3";
        let drag_host = "a66c35fc-d5db-4cfd-9b85-d70b001d83d3:static:front:n4";
        let drag_cat = "a66c35fc-d5db-4cfd-9b85-d70b001d83d3:catalog:front:ability:ab4";
        let drag_card = make_card(drag_oid, "Job select\nEquipped gets +2/+0\nDuring your turn\nGae Bolg — Equip {4}");
        let drag_src = make_src(drag_host, "static:front:n4", Some("front"), 4, "printed-keyword-list-v1");
        let drag_cat_src = make_src(drag_cat, "catalog:front:ability:ab4", Some("front"), 0, "activated-ability-catalog-v1");
        let drag_cat_def = make_def(drag_cat, activated_kind(), vec![Operation::AttachSource { target: 0 }]);
        let drag_expected = BTreeSet::from(["gae bolg".to_string(), "equip".to_string()]);
        actual = BTreeSet::from(["equip".to_string()]);
        reconcile_printed_heading_keywords(
            &drag_card,
            &make_program(vec![drag_src.clone(), drag_cat_src.clone()]),
            "front",
            &drag_expected,
            &[drag_cat_def.clone()],
            &[],
            &mut actual,
        );
        assert!(actual.contains("gae bolg"));

        // Missing sibling catalog activation fails closed.
        actual = BTreeSet::from(["equip".to_string()]);
        reconcile_printed_heading_keywords(
            &drag_card,
            &make_program(vec![drag_src.clone()]),
            "front",
            &drag_expected,
            &[],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("gae bolg"));

        // Missing AttachSource op fails closed.
        actual = BTreeSet::from(["equip".to_string()]);
        let drag_bad_cat = make_def(drag_cat, activated_kind(), Vec::new());
        reconcile_printed_heading_keywords(
            &drag_card,
            &make_program(vec![drag_src.clone(), drag_cat_src.clone()]),
            "front",
            &drag_expected,
            &[drag_bad_cat],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("gae bolg"));

        // Missing compiled "equip" pseudo-keyword fails closed.
        actual.clear();
        reconcile_printed_heading_keywords(
            &drag_card,
            &make_program(vec![drag_src, drag_cat_src]),
            "front",
            &drag_expected,
            &[drag_cat_def],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("gae bolg"));
        assert!(!printed_heading_line_matches("Gae Bolg — Draw a card.", 1, "gae bolg", true));

        // 4. Activation positive (Chronomancer + internal-hyphen Flatman) + negative.
        let chron_oid = "9833e3bd-6e7f-41b7-bf7e-ffb74ff17844";
        let chron_key = "9833e3bd-6e7f-41b7-bf7e-ffb74ff17844:ability:ab2";
        let chron_card = make_card(chron_oid, "Flying\nAtomic Transmutation — {1}, {T}, Sacrifice another artifact: Draw a card.");
        let chron_src = make_src(chron_key, "ability:ab2", Some("front"), 2, "draw-controller-v1");
        let chron_def = make_def(chron_key, activated_kind(), Vec::new());
        let chron_expected = BTreeSet::from(["atomic transmutation".to_string()]);
        actual.clear();
        reconcile_printed_heading_keywords(
            &chron_card,
            &make_program(vec![chron_src.clone()]),
            "front",
            &chron_expected,
            &[chron_def],
            &[],
            &mut actual,
        );
        assert!(actual.contains("atomic transmutation"));

        actual.clear();
        reconcile_printed_heading_keywords(
            &chron_card,
            &make_program(vec![chron_src]),
            "front",
            &chron_expected,
            &[],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("atomic transmutation"));

        let flat_oid = "3a7e3423-4df3-4e10-9861-ac2f403bc49d";
        let flat_key = "3a7e3423-4df3-4e10-9861-ac2f403bc49d:ability:ab1";
        let flat_card = make_card(flat_oid, "Origami-Fu — {2}{G}: Switch base power and toughness.");
        let flat_src = make_src(flat_key, "ability:ab1", Some("front"), 1, "fixed-power-toughness-switch-v1");
        let flat_def = make_def(flat_key, activated_kind(), Vec::new());
        actual.clear();
        reconcile_printed_heading_keywords(
            &flat_card,
            &make_program(vec![flat_src]),
            "front",
            &BTreeSet::from(["origami-fu".to_string()]),
            &[flat_def],
            &[],
            &mut actual,
        );
        assert!(actual.contains("origami-fu"));

        // 5. Compound positive & partial-deletion negative (Magnus the Red).
        let mag_oid = "86c9b01e-18a2-4616-8e04-5343f97d2efe";
        let mag_n2 = "86c9b01e-18a2-4616-8e04-5343f97d2efe:static:front:n2";
        let mag_n3 = "86c9b01e-18a2-4616-8e04-5343f97d2efe:trigger:front:n3";
        let mag_card = make_card(
            mag_oid,
            "Flying\nUnearthly Power — Instant and sorcery spells you cast cost {1} less.\nBlade of Magnus — Whenever Magnus deals combat damage to a player, create a token.",
        );
        let mag_s2 = make_src(mag_n2, "static:front:n2", Some("front"), 2, "public-fixed-spell-cost-modifier-v1");
        let mag_s3 = make_src(mag_n3, "trigger:front:n3", Some("front"), 3, "fixed-typed-effect-source-combat-damage-player-trigger-v1");
        let mag_d2 = make_def(mag_n2, cast_cost_kind(), Vec::new());
        let mag_d3 = make_def(mag_n3, AbilityKind::Triggered { event: TriggerEvent::SelfAttacked }, Vec::new());
        let mag_expected = BTreeSet::from(["unearthly power".to_string(), "blade of magnus".to_string()]);
        actual.clear();
        reconcile_printed_heading_keywords(
            &mag_card,
            &make_program(vec![mag_s2.clone(), mag_s3.clone()]),
            "front",
            &mag_expected,
            &[mag_d2, mag_d3.clone()],
            &[],
            &mut actual,
        );
        assert!(actual.contains("unearthly power") && actual.contains("blade of magnus"));

        // Deleting static:front:n2 leaves only blade of magnus.
        actual.clear();
        reconcile_printed_heading_keywords(
            &mag_card,
            &make_program(vec![mag_s2, mag_s3]),
            "front",
            &mag_expected,
            &[mag_d3],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("unearthly power") && actual.contains("blade of magnus"));

        // 6. Compound dual-host positive & negatives (Toxicrene).
        let tox_oid = "fbfe98f0-110b-4d4b-9240-2767b08acf68";
        let tox_outer = "fbfe98f0-110b-4d4b-9240-2767b08acf68:static:front:n2";
        let tox_inner = "fbfe98f0-110b-4d4b-9240-2767b08acf68:ability:granted:front:n2:quote:1";
        let tox_card = make_card(
            tox_oid,
            "Deathtouch, reach\nHypertoxic Miasma — All lands have \"{T}: Add one mana of any color\" and lose all other abilities.",
        );
        let tox_s_outer = make_src(tox_outer, "static:front:n2", Some("front"), 2, "continuous-composite-typed-grant-v1");
        let tox_s_inner = make_src(tox_inner, "ability:granted:front:n2:quote:1", Some("front"), 2, "activated-mana-fixed-output-v1");
        let tox_d_outer = make_def(tox_outer, qualified_kind(), Vec::new());
        let tox_d_inner = make_def(tox_inner, activated_kind(), Vec::new());
        let tox_expected = BTreeSet::from(["hypertoxic miasma".to_string()]);
        actual.clear();
        reconcile_printed_heading_keywords(
            &tox_card,
            &make_program(vec![tox_s_outer.clone(), tox_s_inner.clone()]),
            "front",
            &tox_expected,
            &[tox_d_outer.clone(), tox_d_inner.clone()],
            &[],
            &mut actual,
        );
        assert!(actual.contains("hypertoxic miasma"));

        // Quoted companion alone must fail closed.
        actual.clear();
        reconcile_printed_heading_keywords(
            &tox_card,
            &make_program(vec![tox_s_outer.clone(), tox_s_inner.clone()]),
            "front",
            &tox_expected,
            &[tox_d_inner],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("hypertoxic miasma"));

        // Outer static alone without companion must fail closed.
        actual.clear();
        reconcile_printed_heading_keywords(
            &tox_card,
            &make_program(vec![tox_s_outer, tox_s_inner]),
            "front",
            &tox_expected,
            &[tox_d_outer],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("hypertoxic miasma"));
    }

    #[test]
    fn reconcile_reinforce_and_provoke_double_locked_and_adversarial() {
        use _np_rules_native::game::artifacts::activation::{
            ActivationCost, ActivationResult, ActivationSpec, ActivationTiming,
        };
        use _np_rules_native::game::artifacts::activation_requirements::ActivationRequirements;
        use _np_rules_native::game::artifacts::instruction::CounterKind;
        use _np_rules_native::game::artifacts::recipient::{OptionalControlled, RecipientRef};

        let make_card = |oracle_id: &str| {
            let mut card = base_record("Test Card", "Creature — Test", Some("{1}"));
            card.oracle_id = oracle_id.to_string();
            card
        };
        let make_program = |oracle_id: &str, abilities: Vec<AbilityIR>| {
            let mut program = base_program();
            program.oracle_id = oracle_id.to_string();
            program.faces = vec![FaceIR {
                face_id: "front".to_string(),
                ..FaceIR::default()
            }];
            program.abilities = abilities;
            program
        };
        let make_def =
            |id: &str, kind: AbilityKind, targets: Vec<TargetRequirement>, instructions: Vec<Operation>| {
                AbilityDefinition {
                    id: id.into(),
                    kind,
                    targets,
                    instructions,
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                }
            };

        // --- Provoke ---
        let p_oid = "48c1c84c-f690-42ce-9c5a-dd09b1e4197c";
        let p_key = format!("{p_oid}:trigger:front:n1");
        let p_card = make_card(p_oid);
        let p_src = AbilityIR {
            key: p_key.clone(),
            ability_id: "trigger:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "creature.attacks".to_string(),
            active_zone: "battlefield".to_string(),
            capability_dependencies: vec![
                "trigger.keyword.provoke.fixed".to_string(),
                "combat.block.requirement_this_combat".to_string(),
                "permanent.untap.effect".to_string(),
                "effect.choice.optional_fixed".to_string(),
            ],
            effects: vec![json!({
                "op": "offer_optional_effect",
                "player": "$controller",
                "effects": [{
                    "op": "require_blocking_this_combat",
                    "attacker": "$source.zone_object",
                    "blocker": "$target.0",
                    "untap_blocker": true,
                }]
            })],
            ..AbilityIR::default()
        };
        let p_host = make_def(
            &p_key,
            AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
            },
            vec![TargetRequirement::Creature],
            vec![Operation::OptionalControlled {
                optional: OptionalControlled {
                    actor: RecipientRef::Controller,
                    body: vec![Operation::RequireBlockingThisCombat {
                        blocker: 0,
                        untap_blocker: true,
                    }],
                },
            }],
        );
        let p_expected = BTreeSet::from(["provoke".to_string()]);
        let mut actual = BTreeSet::new();
        reconcile_reinforce_and_provoke_keywords(
            &p_card,
            &make_program(p_oid, vec![p_src.clone()]),
            "front",
            &p_expected,
            &[p_host.clone()],
            &[],
            &mut actual,
        );
        assert!(actual.contains("provoke"));

        // Plain untap trigger (no RequireBlockingThisCombat) fails closed.
        let mut p_untap_only = p_host.clone();
        p_untap_only.instructions = vec![Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::Controller,
                body: vec![Operation::UntapTarget { target: 0 }],
            },
        }];
        actual.clear();
        reconcile_reinforce_and_provoke_keywords(
            &p_card,
            &make_program(p_oid, vec![p_src.clone()]),
            "front",
            &p_expected,
            &[p_untap_only],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("provoke"));

        // untap_blocker: false and non-optional RequireBlockingThisCombat fail closed.
        let mut p_no_untap = p_host.clone();
        p_no_untap.instructions = vec![Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::Controller,
                body: vec![Operation::RequireBlockingThisCombat {
                    blocker: 0,
                    untap_blocker: false,
                }],
            },
        }];
        let mut p_mandatory = p_host.clone();
        p_mandatory.instructions = vec![Operation::RequireBlockingThisCombat {
            blocker: 0,
            untap_blocker: true,
        }];
        for bad_host in [p_no_untap, p_mandatory] {
            actual.clear();
            reconcile_reinforce_and_provoke_keywords(
                &p_card,
                &make_program(p_oid, vec![p_src.clone()]),
                "front",
                &p_expected,
                &[bad_host],
                &[],
                &mut actual,
            );
            assert!(!actual.contains("provoke"));
        }

        // Duplicate src.key, wrong src.key, and wrong face fail closed.
        let mut p_bad_key = p_src.clone();
        p_bad_key.key = format!("{p_oid}:other:front:n1");
        actual.clear();
        reconcile_reinforce_and_provoke_keywords(
            &p_card,
            &make_program(p_oid, vec![p_src.clone(), p_src.clone()]),
            "front",
            &p_expected,
            &[p_host.clone()],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("provoke"));
        actual.clear();
        reconcile_reinforce_and_provoke_keywords(
            &p_card,
            &make_program(p_oid, vec![p_bad_key]),
            "front",
            &p_expected,
            &[p_host.clone()],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("provoke"));
        actual.clear();
        reconcile_reinforce_and_provoke_keywords(
            &p_card,
            &make_program(p_oid, vec![p_src]),
            "front",
            &p_expected,
            &[],
            &[p_host],
            &mut actual,
        );
        assert!(!actual.contains("provoke"));

        // --- Reinforce ---
        let r_oid = "04120095-74a5-4284-bfba-aeb0b509dc84";
        let r_key = format!("{r_oid}:ability:ab2");
        let r_card = make_card(r_oid);
        let r_src = AbilityIR {
            key: r_key.clone(),
            ability_id: "ability:ab2".to_string(),
            face_id: Some("front".to_string()),
            event: "activate".to_string(),
            active_zone: "hand".to_string(),
            capability_dependencies: vec!["activation.counter_keyword.fixed".to_string()],
            cost_schema: Some(json!({ "discard_source": true })),
            handlers: vec![json!({
                "handler_id": "ability.activated.fixed-counter-keyword.v1",
                "schema_version": 1,
                "event": "activate",
                "ability": {
                    "mechanic": "reinforce",
                    "amount": 2,
                }
            })],
            effects: vec![json!({
                "op": "place_counters",
                "counter": "+1/+1",
                "amount": 2,
                "card": "$target.0",
                "source": "$source",
            })],
            ..AbilityIR::default()
        };
        let r_kind = |access: ActivationAccess, discard_source: bool| AbilityKind::Activated {
            activation: ActivationSpec {
                access,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: ManaCost {
                        generic: 1,
                        colored: [0; 6],
                    },
                    tap_source: false,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source,
                    life_payment: 0,
                    energy_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    selected_cost: None,
                    station: None,
                },
                requirements: ActivationRequirements::default(),
                result: ActivationResult::Stack,
                spend_restriction: None,
            },
        };
        let r_host = make_def(
            &r_key,
            r_kind(ActivationAccess::HandOwner, true),
            vec![TargetRequirement::Creature],
            vec![Operation::AddCounters {
                target: 0,
                kind: CounterKind::PlusOnePlusOne,
                count: 2,
            }],
        );
        let r_expected = BTreeSet::from(["reinforce".to_string()]);
        actual.clear();
        reconcile_reinforce_and_provoke_keywords(
            &r_card,
            &make_program(r_oid, vec![r_src.clone()]),
            "front",
            &r_expected,
            &[r_host.clone()],
            &[],
            &mut actual,
        );
        assert!(actual.contains("reinforce"));

        // Missing discard_source or CyclingHand access fails closed.
        let r_no_discard = make_def(
            &r_key,
            r_kind(ActivationAccess::HandOwner, false),
            vec![TargetRequirement::Creature],
            r_host.instructions.clone(),
        );
        let r_cycling = make_def(
            &r_key,
            r_kind(ActivationAccess::CyclingHand, true),
            vec![TargetRequirement::Creature],
            r_host.instructions.clone(),
        );
        let r_wrong_count = make_def(
            &r_key,
            r_kind(ActivationAccess::HandOwner, true),
            vec![TargetRequirement::Creature],
            vec![Operation::AddCounters {
                target: 0,
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            }],
        );
        for bad_host in [r_no_discard, r_cycling, r_wrong_count] {
            actual.clear();
            reconcile_reinforce_and_provoke_keywords(
                &r_card,
                &make_program(r_oid, vec![r_src.clone()]),
                "front",
                &r_expected,
                &[bad_host],
                &[],
                &mut actual,
            );
            assert!(!actual.contains("reinforce"));
        }

        // Source cost_schema discard_source: false, duplicate src.key, wrong face fail closed.
        let mut r_src_no_discard = r_src.clone();
        r_src_no_discard.cost_schema = Some(json!({ "discard_source": false }));
        actual.clear();
        reconcile_reinforce_and_provoke_keywords(
            &r_card,
            &make_program(r_oid, vec![r_src_no_discard]),
            "front",
            &r_expected,
            &[r_host.clone()],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("reinforce"));
        actual.clear();
        reconcile_reinforce_and_provoke_keywords(
            &r_card,
            &make_program(r_oid, vec![r_src.clone(), r_src.clone()]),
            "front",
            &r_expected,
            &[r_host.clone()],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("reinforce"));
        actual.clear();
        reconcile_reinforce_and_provoke_keywords(
            &r_card,
            &make_program(r_oid, vec![r_src]),
            "front",
            &r_expected,
            &[],
            &[r_host],
            &mut actual,
        );
        assert!(!actual.contains("reinforce"));
    }

    #[test]
    fn modal_heading_bindings_match_audited_counts() {
        assert_eq!(MODAL_HEADING_BINDINGS.len(), 17);
        let mut oracle_ids = BTreeSet::new();
        let mut host_keys = BTreeSet::new();
        let mut labels = BTreeSet::new();
        let mut spell_count = 0usize;
        let mut trigger_count = 0usize;
        let mut total_bullets = 0usize;
        let mut bound_labels = 0usize;
        for binding in MODAL_HEADING_BINDINGS {
            assert!(oracle_ids.insert(binding.oracle_id));
            assert!(host_keys.insert(binding.host_key));
            assert!(binding.host_key.starts_with(&format!("{}:", binding.oracle_id)));
            assert_eq!(binding.face, "front");
            assert!(binding.header_line >= 1);
            assert!(binding.min_modes >= 1 && binding.min_modes <= binding.max_modes);
            assert!(!binding.allow_repeat_modes);
            match binding.host_kind {
                ModalHostKind::Spell => spell_count += 1,
                ModalHostKind::Triggered => trigger_count += 1,
            }
            for (idx, bullet) in binding.bullets.iter().enumerate() {
                total_bullets += 1;
                assert_eq!(bullet.ordinal, (idx as u16) + 1);
                assert_eq!(bullet.line, binding.header_line + (idx as u32) + 1);
                if bullet.bind_keyword {
                    bound_labels += 1;
                    assert!(labels.insert(bullet.label));
                }
            }
        }
        assert_eq!(spell_count, 13);
        assert_eq!(trigger_count, 4);
        assert_eq!(total_bullets, 38);
        assert_eq!(bound_labels, 37);
        // T'Pring, Never Parted remains held out; excluded packets stay out.
        for excluded in [
            "29775eb6-f658-4839-a434-2fa063069f1c", // T'Pring, Never Parted
            "ddbe0d17-5cac-417c-afc0-e4aebae83205", // Restoration Magic (tiered)
            "c87db803-3490-41bc-af7a-78f99bcd77c8", // Fire Magic (tiered)
            "623c1873-cd83-4a5f-b391-fd0d2bb89061", // Thunder Magic (tiered)
            "867b3923-692c-4444-a071-518a290e43d8", // Typhoid Mary, Fractured (random)
            "06f11ff8-cc99-411d-b00b-464ba4b7b87d", // Summon: Magus Sisters (random)
            "c7bdbf7a-8054-4e91-bb32-84f47e98553c", // Kimoyo Beads (no-mode)
        ] {
            assert!(!oracle_ids.contains(excluded));
        }
    }

    #[test]
    fn reconcile_modal_heading_keywords_positive_and_fail_closed() {
        let make_card = |oracle_id: &str, oracle_text: &str| {
            let mut card = base_record("Modal Test", "Sorcery", Some("{1}"));
            card.oracle_id = oracle_id.to_string();
            card.oracle_text = oracle_text.to_string();
            card
        };
        let make_program = |oracle_id: &str, abilities: Vec<AbilityIR>| {
            let mut program = base_program();
            program.oracle_id = oracle_id.to_string();
            program.faces = vec![FaceIR {
                face_id: "front".to_string(),
                ..FaceIR::default()
            }];
            program.abilities = abilities;
            program
        };
        let make_mode_schema = |count: usize, min_modes: Option<u16>, max_modes: Option<u16>, allow_repeat: Option<bool>| {
            let mut modes = serde_json::Map::new();
            for ord in 1..=count {
                modes.insert(
                    format!("mode_{ord}"),
                    json!({ "effects": [{ "op": "life", "delta": 1 }], "mechanics": ["cr-119-life"] }),
                );
            }
            let mut schema = serde_json::Map::new();
            schema.insert("mode_count".to_string(), json!(1));
            if let Some(min) = min_modes {
                schema.insert("min_modes".to_string(), json!(min));
            }
            if let Some(max) = max_modes {
                schema.insert("max_modes".to_string(), json!(max));
            }
            if let Some(rep) = allow_repeat {
                schema.insert("allow_repeat_modes".to_string(), json!(rep));
            }
            schema.insert("modes".to_string(), Value::Object(modes));
            Value::Object(schema)
        };
        let make_src = |oracle_id: &str, ability_id: &str, face_id: &str, line: u32, schema: Value| {
            AbilityIR {
                key: format!("{oracle_id}:{ability_id}"),
                ability_id: ability_id.to_string(),
                face_id: Some(face_id.to_string()),
                target_schema: Some(schema),
                provenance: json!({ "source_span": { "line": line } }),
                ..AbilityIR::default()
            }
        };
        let make_modes = |count: usize| -> Vec<ModeDefinition> {
            (0..count)
                .map(|i| ModeDefinition {
                    id: ModeId(i as u16),
                    targets: Vec::new(),
                    instructions: vec![Operation::SacrificeSource],
                    target_groups: Vec::new(),
                    distinct_this_turn: false,
                })
                .collect()
        };
        let make_host = |id: &str,
                         kind: AbilityKind,
                         modes: Vec<ModeDefinition>,
                         min_modes: Option<u16>,
                         max_modes: Option<u16>,
                         allow_repeat_modes: bool| AbilityDefinition {
            id: id.to_string(),
            kind,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes,
            mode_count: None,
            min_modes,
            max_modes,
            allow_repeat_modes,
            target_groups: Vec::new(),
        };
        let expected_set = |tags: &[&str]| -> BTreeSet<String> {
            tags.iter().map(|s| (*s).to_string()).collect()
        };

        // 1. Battle Menu (4 modes, printed order != sorted keyword order).
        let bm_oid = "8af57b80-bbc6-47ce-83f6-34ae8e2f5bd5";
        let bm_key = "8af57b80-bbc6-47ce-83f6-34ae8e2f5bd5:spell:front";
        let bm_text = "Choose one \u{2014}\n\u{2022} Attack \u{2014} Create a Knight.\n\u{2022} Ability \u{2014} Target creature gets +0/+4.\n\u{2022} Magic \u{2014} Destroy target creature with power 4 or greater.\n\u{2022} Item \u{2014} You gain 4 life.";
        let bm_card = make_card(bm_oid, bm_text);
        let bm_expected = expected_set(&["ability", "attack", "item", "magic"]);
        let bm_src = make_src(bm_oid, "spell:front", "front", 1, make_mode_schema(4, Some(1), Some(1), None));
        let bm_host = make_host(bm_key, AbilityKind::Spell, make_modes(4), None, None, false);

        let mut actual = BTreeSet::new();
        reconcile_modal_heading_keywords(
            &bm_card,
            &make_program(bm_oid, vec![bm_src.clone()]),
            "front",
            &bm_expected,
            &[bm_host.clone()],
            &[],
            &mut actual,
        );
        assert_eq!(actual, bm_expected);

        // Missing mode on lowered host fails closed.
        actual.clear();
        let bm_missing_mode = make_host(bm_key, AbilityKind::Spell, make_modes(3), None, None, false);
        reconcile_modal_heading_keywords(
            &bm_card,
            &make_program(bm_oid, vec![bm_src.clone()]),
            "front",
            &bm_expected,
            &[bm_missing_mode],
            &[],
            &mut actual,
        );
        assert!(actual.is_empty());

        // Missing mode_4 in source target_schema fails closed.
        actual.clear();
        let bm_src_3 = make_src(bm_oid, "spell:front", "front", 1, make_mode_schema(3, Some(1), Some(1), None));
        reconcile_modal_heading_keywords(
            &bm_card,
            &make_program(bm_oid, vec![bm_src_3]),
            "front",
            &bm_expected,
            &[bm_host.clone()],
            &[],
            &mut actual,
        );
        assert!(actual.is_empty());

        // Empty instructions in one lowered mode fails closed.
        actual.clear();
        let mut bm_empty_instr_modes = make_modes(4);
        bm_empty_instr_modes[2].instructions.clear();
        let bm_empty_instr_host = make_host(bm_key, AbilityKind::Spell, bm_empty_instr_modes, None, None, false);
        reconcile_modal_heading_keywords(
            &bm_card,
            &make_program(bm_oid, vec![bm_src.clone()]),
            "front",
            &bm_expected,
            &[bm_empty_instr_host],
            &[],
            &mut actual,
        );
        assert!(actual.is_empty());

        // Swapped ModeId order fails closed.
        actual.clear();
        let mut bm_swapped_ids = make_modes(4);
        bm_swapped_ids[1].id = ModeId(2);
        bm_swapped_ids[2].id = ModeId(1);
        let bm_swapped_host = make_host(bm_key, AbilityKind::Spell, bm_swapped_ids, None, None, false);
        reconcile_modal_heading_keywords(
            &bm_card,
            &make_program(bm_oid, vec![bm_src.clone()]),
            "front",
            &bm_expected,
            &[bm_swapped_host],
            &[],
            &mut actual,
        );
        assert!(actual.is_empty());

        // Wrong src.key (bare ability_id, mismatched ability_id, duplicate src.key) fails closed.
        let mut bm_bare_src = bm_src.clone();
        bm_bare_src.key = "spell:front".to_string();
        let mut bm_mismatched_ab_id = bm_src.clone();
        bm_mismatched_ab_id.ability_id = "spell:other".to_string();
        for bad_abs in [
            vec![bm_bare_src],
            vec![bm_mismatched_ab_id],
            vec![bm_src.clone(), bm_src.clone()],
        ] {
            actual.clear();
            reconcile_modal_heading_keywords(
                &bm_card,
                &make_program(bm_oid, bad_abs),
                "front",
                &bm_expected,
                &[bm_host.clone()],
                &[],
                &mut actual,
            );
            assert!(actual.is_empty());
        }

        // Wrong face and wrong line fail closed.
        let bm_wrong_face_src = make_src(bm_oid, "spell:front", "back", 1, make_mode_schema(4, Some(1), Some(1), None));
        let bm_wrong_line_src = make_src(bm_oid, "spell:front", "front", 2, make_mode_schema(4, Some(1), Some(1), None));
        for (src, pri, sec) in [
            (bm_wrong_face_src, vec![bm_host.clone()], vec![]),
            (bm_src.clone(), vec![], vec![bm_host.clone()]),
            (bm_wrong_line_src, vec![bm_host.clone()], vec![]),
        ] {
            actual.clear();
            reconcile_modal_heading_keywords(
                &bm_card,
                &make_program(bm_oid, vec![src]),
                "front",
                &bm_expected,
                &pri,
                &sec,
                &mut actual,
            );
            assert!(actual.is_empty());
        }

        // Sorted bullet order or trailing extra bullet line fails closed.
        let bm_sorted_text = "Choose one \u{2014}\n\u{2022} Ability \u{2014} A.\n\u{2022} Attack \u{2014} B.\n\u{2022} Item \u{2014} C.\n\u{2022} Magic \u{2014} D.";
        let bm_extra_bullet = format!("{bm_text}\n\u{2022} Extra \u{2014} E.");
        for bad_text in [bm_sorted_text, bm_extra_bullet.as_str()] {
            actual.clear();
            reconcile_modal_heading_keywords(
                &make_card(bm_oid, bad_text),
                &make_program(bm_oid, vec![bm_src.clone()]),
                "front",
                &bm_expected,
                &[bm_host.clone()],
                &[],
                &mut actual,
            );
            assert!(actual.is_empty());
        }

        // 2. Secret Identity (2 printed bullets / 2 modes, binds only bullet 1 "conceal").
        let si_oid = "e6637f9f-8293-43a5-a134-93799a016ecb";
        let si_key = "e6637f9f-8293-43a5-a134-93799a016ecb:spell:front";
        let si_text = "Choose one \u{2014}\n\u{2022} Conceal \u{2014} Citizen 1/1 hexproof.\n\u{2022} Reveal \u{2014} Hero 3/4 flying vigilance.";
        let si_card = make_card(si_oid, si_text);
        let si_expected = expected_set(&["conceal"]);
        let si_src = make_src(si_oid, "spell:front", "front", 1, make_mode_schema(2, None, None, None));
        let si_host = make_host(si_key, AbilityKind::Spell, make_modes(2), None, None, false);

        actual.clear();
        reconcile_modal_heading_keywords(
            &si_card,
            &make_program(si_oid, vec![si_src.clone()]),
            "front",
            &si_expected,
            &[si_host.clone()],
            &[],
            &mut actual,
        );
        assert_eq!(actual, si_expected);
        assert!(!actual.contains("reveal"));

        // Dropping parity-only bullet 2 fails closed.
        actual.clear();
        reconcile_modal_heading_keywords(
            &make_card(si_oid, "Choose one \u{2014}\n\u{2022} Conceal \u{2014} Citizen 1/1 hexproof."),
            &make_program(si_oid, vec![si_src]),
            "front",
            &si_expected,
            &[si_host],
            &[],
            &mut actual,
        );
        assert!(actual.is_empty());

        // 3. Black Market Connections (triggered, variable min=1 max=3, preserves "treasure").
        let bmc_oid = "d2664f28-49e1-46f8-a863-b217e961a57c";
        let bmc_key = "d2664f28-49e1-46f8-a863-b217e961a57c:trigger:front:n1";
        let bmc_text = "At the beginning of your first main phase, choose one or more \u{2014}\n\u{2022} Sell Contraband \u{2014} Create a Treasure token.\n\u{2022} Buy Information \u{2014} Draw a card.\n\u{2022} Hire a Mercenary \u{2014} Create a Shapeshifter token.";
        let bmc_card = make_card(bmc_oid, bmc_text);
        let bmc_expected = expected_set(&["buy information", "hire a mercenary", "sell contraband", "treasure"]);
        let bmc_src = make_src(bmc_oid, "trigger:front:n1", "front", 1, make_mode_schema(3, Some(1), Some(3), None));
        let bmc_kind = || AbilityKind::Triggered {
            event: TriggerEvent::SelfAttacked,
        };
        let bmc_host = make_host(bmc_key, bmc_kind(), make_modes(3), Some(1), Some(3), false);

        actual = expected_set(&["treasure"]);
        reconcile_modal_heading_keywords(
            &bmc_card,
            &make_program(bmc_oid, vec![bmc_src.clone()]),
            "front",
            &bmc_expected,
            &[bmc_host.clone()],
            &[],
            &mut actual,
        );
        assert_eq!(actual, bmc_expected);

        // Wrong variable bounds or repeat flag fail closed.
        for bad_host in [
            make_host(bmc_key, bmc_kind(), make_modes(3), Some(1), Some(2), false),
            make_host(bmc_key, bmc_kind(), make_modes(3), None, None, false),
            make_host(bmc_key, bmc_kind(), make_modes(3), Some(1), Some(3), true),
        ] {
            actual = expected_set(&["treasure"]);
            reconcile_modal_heading_keywords(
                &bmc_card,
                &make_program(bmc_oid, vec![bmc_src.clone()]),
                "front",
                &bmc_expected,
                &[bad_host],
                &[],
                &mut actual,
            );
            assert_eq!(actual, expected_set(&["treasure"]));
        }

        // Source missing min_modes/max_modes fails closed for variable modal host.
        let bmc_src_no_bounds = make_src(bmc_oid, "trigger:front:n1", "front", 1, make_mode_schema(3, None, None, None));
        actual = expected_set(&["treasure"]);
        reconcile_modal_heading_keywords(
            &bmc_card,
            &make_program(bmc_oid, vec![bmc_src_no_bounds]),
            "front",
            &bmc_expected,
            &[bmc_host],
            &[],
            &mut actual,
        );
        assert_eq!(actual, expected_set(&["treasure"]));

        // 4. Flash Thompson, Spider-Fan (header line 2, min=1 max=2, preserves "flash").
        let ft_oid = "f536a518-160e-4267-89da-3d34accc6d2c";
        let ft_key = "f536a518-160e-4267-89da-3d34accc6d2c:trigger:front:n2";
        let ft_text = "Flash\nWhen Flash Thompson enters, choose one or both \u{2014}\n\u{2022} Heckle \u{2014} Tap target creature.\n\u{2022} Hero Worship \u{2014} Untap target creature.";
        let ft_card = make_card(ft_oid, ft_text);
        let ft_expected = expected_set(&["flash", "heckle", "hero worship"]);
        let ft_src = make_src(ft_oid, "trigger:front:n2", "front", 2, make_mode_schema(2, Some(1), Some(2), None));
        let ft_host = make_host(ft_key, bmc_kind(), make_modes(2), Some(1), Some(2), false);

        actual = expected_set(&["flash"]);
        reconcile_modal_heading_keywords(
            &ft_card,
            &make_program(ft_oid, vec![ft_src]),
            "front",
            &ft_expected,
            &[ft_host.clone()],
            &[],
            &mut actual,
        );
        assert_eq!(actual, ft_expected);

        let ft_wrong_line = make_src(ft_oid, "trigger:front:n2", "front", 1, make_mode_schema(2, Some(1), Some(2), None));
        actual = expected_set(&["flash"]);
        reconcile_modal_heading_keywords(
            &ft_card,
            &make_program(ft_oid, vec![ft_wrong_line]),
            "front",
            &ft_expected,
            &[ft_host],
            &[],
            &mut actual,
        );
        assert_eq!(actual, expected_set(&["flash"]));
    }

    #[test]
    fn reconcile_wave4b_keywords_and_evoke_hand_exile_strict() {
        use _np_rules_native::game::artifacts::cast_permissions::CastPermission;
        use _np_rules_native::game::artifacts::cost::{
            AlternativeCostOption, GiftCostSpec, GiftKind, ObjectCost,
        };
        use _np_rules_native::game::artifacts::entry::{DrawReplacementRule, EntryRule};
        use _np_rules_native::game::artifacts::instruction::{
            ChosenCreatureTypeResult, CounterKind, CreatureTypeChoiceEffect, ReanimateFollowup,
            SourceAttachmentRelation,
        };
        use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
        use _np_rules_native::game::artifacts::quantity::{
            EffectiveStat, PowerAggregateReduction, PublicCondition, QueryDomain, QueryQuantity,
        };
        use _np_rules_native::game::artifacts::action_targets::{
            AffectedSpellController, CastCostModifier,
        };
        use _np_rules_native::game::events::{
            Cardinality, InterveningCondition, SourceRoster, SubjectRelation, Subscription, Timing,
            ZoneTiming,
        };
        use crate::lowering::input::FaceIR;

        // 1. CastPermission::EvokeHandExile reports "evoke".
        assert_eq!(
            cast_permission_keyword(&CastPermission::EvokeHandExile {
                mana: ManaCost {
                    generic: 0,
                    colored: [0; 6],
                },
                exile_hand_color: ManaColor::Black,
            }),
            Some("evoke")
        );

        // 2. Evidence closures: RegenerateSourceAttachment, ReanimateWithFollowup scry, ControlledCreatureTreasure.
        let make_ab = |id: &str, kind: AbilityKind, instructions: Vec<Operation>, costs: Option<CostSpec>| {
            AbilityDefinition {
                id: id.to_string(),
                kind,
                targets: Vec::new(),
                instructions,
                costs,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }
        };
        let regen_ev = collect_lowered_keyword_evidence(
            &[make_ab(
                "a",
                AbilityKind::Spell,
                vec![Operation::RegenerateSourceAttachment {
                    relation: SourceAttachmentRelation::EnchantedObject,
                }],
                None,
            )],
            &[],
        )
        .unwrap();
        assert!(regen_ev.has_regenerate);

        let scry_ev = collect_lowered_keyword_evidence(
            &[make_ab(
                "s",
                AbilityKind::Spell,
                vec![Operation::ReanimateWithFollowup {
                    target: 0,
                    tapped: false,
                    entry_counter: None,
                    followup: Box::new(ReanimateFollowup {
                        indestructible_own_turn_scry: true,
                        ..ReanimateFollowup::default()
                    }),
                }],
                None,
            )],
            &[],
        )
        .unwrap();
        assert!(scry_ev.has_scry);

        let additional = collect_lowered_keyword_evidence(
            &[make_ab("typed_keyword_sources", AbilityKind::Spell, vec![
                Operation::Library { instruction: LibraryInstruction::ExploreEntrant },
                Operation::Library { instruction: LibraryInstruction::Parley {
                    reward: _np_rules_native::game::artifacts::ParleyReward::NonlandSourceCounters,
                }},
            ], None)],
            &[],
        ).unwrap();
        assert!(additional.has_explore && additional.has_parley);
        assert!(!regen_ev.has_explore && !regen_ev.has_parley);

        let treasure_ev = collect_lowered_keyword_evidence(
            &[make_ab(
                "t",
                AbilityKind::Spell,
                vec![Operation::ChooseCreatureType {
                    excluded: None,
                    effect: CreatureTypeChoiceEffect::Result {
                        kind: ChosenCreatureTypeResult::ControlledCreatureTreasure,
                        target_player: None,
                    },
                }],
                None,
            )],
            &[],
        )
        .unwrap();
        assert!(treasure_ev.created_token_subtypes.contains("treasure"));

        // 3. Printed heading StatDefinition `:power` suffix (Kraven, Proud Predator).
        let kraven_oid = "12b8b4bf-ba85-419c-8005-1ec34b2b1deb";
        let kraven_key = "12b8b4bf-ba85-419c-8005-1ec34b2b1deb:static:front:n2";
        let mut kraven_rec = base_record("Kraven, Proud Predator", "Legendary Creature", Some("{3}{G}"));
        kraven_rec.oracle_id = kraven_oid.to_string();
        kraven_rec.oracle_text =
            "Vigilance\nTop of the Food Chain \u{2014} Kraven's power is equal to the greatest mana value among permanents you control."
                .to_string();
        let kraven_src = AbilityIR {
            key: kraven_key.to_string(),
            ability_id: "static:front:n2".to_string(),
            event: "continuous".to_string(),
            active_zone: "all".to_string(),
            trust_level: "trusted".to_string(),
            provenance: json!({ "face_id": "front", "source_span": { "line": 2, "start": 10, "end": 114 } }),
            face_id: Some("front".to_string()),
            ..AbilityIR::default()
        };
        let mut kraven_prog = base_program();
        kraven_prog.oracle_id = kraven_oid.to_string();
        kraven_prog.abilities = vec![kraven_src];
        let kraven_host = make_ab(
            &format!("{kraven_key}:power"),
            AbilityKind::StatDefinition {
                definition: _np_rules_native::game::artifacts::DefinedStat {
                    characteristic: EffectiveStat::Power,
                    quantity: QueryQuantity {
                        domain: QueryDomain::Battlefield,
                        predicate: ObjectPredicate::default(),
                        reduction: _np_rules_native::game::artifacts::quantity::QueryReduction::Count,
                    },
                    offset: 0,
                },
            },
            vec![],
            None,
        );
        let mut kraven_actual: BTreeSet<String> = ["vigilance".to_string()].into_iter().collect();
        let kraven_expected: BTreeSet<String> =
            ["top of the food chain".to_string(), "vigilance".to_string()]
                .into_iter()
                .collect();
        reconcile_printed_heading_keywords(
            &kraven_rec,
            &kraven_prog,
            "front",
            &kraven_expected,
            &[kraven_host],
            &[],
            &mut kraven_actual,
        );
        assert!(kraven_actual.contains("top of the food chain"));

        // 4. Wave 4B double-locked reconciler: positive + fail-closed checks.
        let mk_src = |oid: &str, aid: &str, face: &str, line: u32, event: &str, tmpl: &str, caps: &[&str], effects: Vec<Value>| {
            AbilityIR {
                key: format!("{oid}:{aid}"),
                ability_id: aid.to_string(),
                event: event.to_string(),
                active_zone: "battlefield".to_string(),
                trust_level: "trusted".to_string(),
                effects,
                capability_dependencies: caps.iter().map(|s| (*s).to_string()).collect(),
                provenance: json!({
                    "face_id": face,
                    "template_id": tmpl,
                    "source_span": { "line": line, "start": 0, "end": 10 }
                }),
                face_id: Some(face.to_string()),
                ..AbilityIR::default()
            }
        };
        let mk_rec = |oid: &str, text: &str| {
            let mut r = base_record("Test", "Creature", Some("{1}"));
            r.oracle_id = oid.to_string();
            r.oracle_text = text.to_string();
            r
        };
        let mk_prog = |oid: &str, faces: Vec<&str>, abilities: Vec<AbilityIR>| {
            let mut p = base_program();
            p.oracle_id = oid.to_string();
            p.faces = faces
                .into_iter()
                .map(|fid| FaceIR {
                    face_id: fid.to_string(),
                    name: fid.to_string(),
                    type_line: "Creature".to_string(),
                    ..FaceIR::default()
                })
                .collect();
            p.abilities = abilities;
            p
        };
        let set = |items: &[&str]| -> BTreeSet<String> {
            items.iter().map(|s| (*s).to_string()).collect()
        };

        // Dredge + mill (corpus event is `"draw"`, NOT `"zone.change"`).
        let d_src = mk_src(
            ORACLE_ID,
            "static:front:n2",
            "front",
            2,
            "draw",
            "dredge-keyword-replacement-v1",
            &["zone.draw.library_to_hand"],
            vec![],
        );
        let d_host = make_ab(
            &format!("{ORACLE_ID}:static:front:n2"),
            AbilityKind::Entry {
                rule: EntryRule::DrawReplacement {
                    rule: DrawReplacementRule::Dredge { mill_count: 3 },
                },
            },
            vec![],
            None,
        );
        let mut act = BTreeSet::new();
        reconcile_wave4b_keywords(
            &mk_rec(ORACLE_ID, "Test"),
            &mk_prog(ORACLE_ID, vec!["front"], vec![d_src.clone()]),
            "front",
            &set(&["dredge", "mill"]),
            &[d_host.clone()],
            &[],
            &mut act,
        );
        assert_eq!(act, set(&["dredge", "mill"]));

        // Dredge fails closed on wrong event `"zone.change"`.
        let wrong_ev_src = mk_src(
            ORACLE_ID,
            "static:front:n2",
            "front",
            2,
            "zone.change",
            "dredge-keyword-replacement-v1",
            &["zone.draw.library_to_hand"],
            vec![],
        );
        let mut act_wrong_ev = BTreeSet::new();
        reconcile_wave4b_keywords(
            &mk_rec(ORACLE_ID, "Test"),
            &mk_prog(ORACLE_ID, vec!["front"], vec![wrong_ev_src]),
            "front",
            &set(&["dredge", "mill"]),
            &[d_host],
            &[],
            &mut act_wrong_ev,
        );
        assert!(act_wrong_ev.is_empty());

        // Dredge fails closed on MultiplyDraws
        let bad_d_host = make_ab(
            &format!("{ORACLE_ID}:static:front:n2"),
            AbilityKind::Entry {
                rule: EntryRule::DrawReplacement {
                    rule: DrawReplacementRule::MultiplyDraws {
                        factor: 2,
                        after_first_in_own_draw_step: false,
                    },
                },
            },
            vec![],
            None,
        );
        let mut act_bad = BTreeSet::new();
        reconcile_wave4b_keywords(
            &mk_rec(ORACLE_ID, "Test"),
            &mk_prog(ORACLE_ID, vec!["front"], vec![d_src]),
            "front",
            &set(&["dredge", "mill"]),
            &[bad_d_host],
            &[],
            &mut act_bad,
        );
        assert!(act_bad.is_empty());

        // Undaunted
        let u_src = mk_src(
            ORACLE_ID,
            "static:front:n1",
            "front",
            1,
            "continuous",
            "self-spell-cost-public-reduction-v1:undaunted",
            &["casting.cost.undaunted", "casting.cost.self_public_reduction"],
            vec![],
        );
        let opp_qty = QueryQuantity {
            domain: QueryDomain::OpponentCount,
            predicate: ObjectPredicate::default(),
            reduction: _np_rules_native::game::artifacts::quantity::QueryReduction::Count,
        };
        let u_host = make_ab(
            &format!("{ORACLE_ID}:static:front:n1"),
            AbilityKind::CastCost {
                modifier: CastCostModifier {
                    rule: None,
                    predicate: ObjectPredicate::default(),
                    generic_reduction: 1,
                    generic_increase: 0,
                    affected_controller: AffectedSpellController::SourceController,
                    quantity: Some(opp_qty),
                    applies_to_self: true,
                    condition: None,
                    target_condition: None,
                },
            },
            vec![],
            None,
        );
        let mut act_u = BTreeSet::new();
        reconcile_wave4b_keywords(
            &mk_rec(ORACLE_ID, "Undaunted"),
            &mk_prog(ORACLE_ID, vec!["front"], vec![u_src]),
            "front",
            &set(&["undaunted"]),
            &[u_host],
            &[],
            &mut act_u,
        );
        assert_eq!(act_u, set(&["undaunted"]));

        // Gift + Behold + Blight (alternative cost)
        let g_src = mk_src(
            ORACLE_ID,
            "spell:front",
            "front",
            1,
            "resolve",
            "gift-card-committed-return-copy-v1",
            &[
                "casting.additional_cost.gift_card_spell",
                "casting.additional_cost.fixed_behold",
                "casting.additional_cost.fixed_blight",
            ],
            vec![],
        );
        let g_host = make_ab(
            &format!("{ORACLE_ID}:spell:front"),
            AbilityKind::Spell,
            vec![],
            Some(CostSpec {
                gift: Some(GiftCostSpec {
                    kind: GiftKind::Card,
                }),
                objects: vec![
                    ObjectCost::Alternative {
                        options: Box::new([
                            AlternativeCostOption::Behold {
                                subtype: "dragon".to_string(),
                            },
                            AlternativeCostOption::Mana(ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            }),
                        ]),
                    },
                    ObjectCost::Alternative {
                        options: Box::new([
                            AlternativeCostOption::CounterPlacement {
                                amount: 1,
                                counter: CounterKind::MinusOneMinusOne,
                                predicate: ObjectPredicate::default(),
                            },
                            AlternativeCostOption::Mana(ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            }),
                        ]),
                    },
                ],
                ..CostSpec::default()
            }),
        );
        let mut act_g = BTreeSet::new();
        reconcile_wave4b_keywords(
            &mk_rec(ORACLE_ID, "Test"),
            &mk_prog(ORACLE_ID, vec!["front"], vec![g_src]),
            "front",
            &set(&["gift", "behold", "blight"]),
            &[g_host],
            &[],
            &mut act_g,
        );
        assert_eq!(act_g, set(&["gift", "behold", "blight"]));

        // Formidable + composite Landfall
        let f_src = mk_src(
            ORACLE_ID,
            "trigger:front:n1",
            "front",
            1,
            "combat.begin",
            "fixed-typed-effect-step-trigger-v1",
            &[
                "condition.characteristics.public_power_aggregate",
                "quantity_expression.public_characteristic_aggregate",
            ],
            vec![],
        );
        let f_host = make_ab(
            &format!("{ORACLE_ID}:trigger:front:n1"),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate::default(),
                        token: None,
                        equipped: None,
                        mana_value_at_most: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::Public {
                        condition: PublicCondition::PublicPowerAggregateAtLeast {
                            characteristic: EffectiveStat::Power,
                            reduction: PowerAggregateReduction::Sum,
                            minimum: 8,
                        },
                    }),
                }),
            },
            vec![],
            None,
        );
        let mut act_f = BTreeSet::new();
        reconcile_wave4b_keywords(
            &mk_rec(ORACLE_ID, "Formidable \u{2014} At the beginning of combat, do stuff."),
            &mk_prog(ORACLE_ID, vec!["front"], vec![f_src]),
            "front",
            &set(&["formidable"]),
            &[f_host],
            &[],
            &mut act_f,
        );
        assert_eq!(act_f, set(&["formidable"]));

        let lf_src = mk_src(
            ORACLE_ID,
            "trigger:Kazandu Mammoth:n1",
            "Kazandu Mammoth",
            1,
            "land.enter",
            "fixed-typed-effect-controlled-land-entry-trigger-v1",
            &[],
            vec![],
        );
        let lf_host = make_ab(
            &format!("{ORACLE_ID}:trigger:Kazandu Mammoth:n1"),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            types_all: vec![CardType::Land],
                            ..ObjectPredicate::default()
                        },
                        token: None,
                        equipped: None,
                        mana_value_at_most: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            },
            vec![],
            None,
        );
        let mut act_lf = BTreeSet::new();
        reconcile_wave4b_keywords(
            &mk_rec(
                ORACLE_ID,
                "Kazandu Mammoth: Landfall \u{2014} Whenever a land you control enters, +2/+2.\n//\nKazandu Valley: Tap.",
            ),
            &mk_prog(
                ORACLE_ID,
                vec!["Kazandu Mammoth", "Kazandu Valley"],
                vec![lf_src],
            ),
            "Kazandu Mammoth",
            &set(&["landfall"]),
            &[lf_host],
            &[],
            &mut act_lf,
        );
        assert_eq!(act_lf, set(&["landfall"]));
    }

    #[test]
    fn reconcile_wave5a_keywords_positive_and_fail_closed() {
        use _np_rules_native::game::artifacts::cost::{
            CostSpec, EntwineCostSpec, EscalateCostSpec, EscalateKind, ModeManaPriceSpec,
        };
        use _np_rules_native::game::artifacts::entry::EntryRule;
        use _np_rules_native::game::artifacts::quantity::AmountExpr;
        use _np_rules_native::game::artifacts::{
            LibraryCardFilter, LibrarySearchDestination, LibrarySelection,
        };

        let set = |items: &[&str]| -> BTreeSet<String> {
            items.iter().map(|s| (*s).to_string()).collect()
        };
        let make_ab = |id: &str,
                       kind: AbilityKind,
                       instructions: Vec<Operation>,
                       costs: Option<CostSpec>,
                       modes: Vec<ModeDefinition>| AbilityDefinition {
            id: id.to_string(),
            kind,
            targets: Vec::new(),
            instructions,
            costs,
            modes,
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let mk_modes = |n: usize| -> Vec<ModeDefinition> {
            (0..n)
                .map(|i| ModeDefinition {
                    id: ModeId(i as u16),
                    targets: Vec::new(),
                    instructions: vec![Operation::SacrificeSource],
                    target_groups: Vec::new(),
                    distinct_this_turn: false,
                })
                .collect()
        };
        let mk_rec = |text: &str| {
            let mut r = base_record("Test", "Creature", Some("{1}"));
            r.oracle_text = text.to_string();
            r
        };
        let mk_prog = |faces: Vec<&str>, abilities: Vec<AbilityIR>| {
            let mut p = base_program();
            p.faces = faces
                .into_iter()
                .map(|fid| FaceIR {
                    face_id: fid.to_string(),
                    name: fid.to_string(),
                    type_line: "Creature".to_string(),
                    ..FaceIR::default()
                })
                .collect();
            p.abilities = abilities;
            p
        };

        // Prepared positive + fail-closed (missing handler).
        let prep_src = AbilityIR {
            key: format!("{ORACLE_ID}:static:front:n1"),
            ability_id: "static:front:n1".to_string(),
            event: "zone.change".to_string(),
            active_zone: "all".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec!["card.preparation.fixed_entry_spell".to_string()],
            handlers: vec![json!({ "handler_id": "replacement.zone.prepared-entry.v1" })],
            provenance: json!({
                "face_id": "front",
                "template_id": "preparation-enters-prepared-v1",
                "source_span": { "line": 1 }
            }),
            face_id: Some("front".to_string()),
            ..AbilityIR::default()
        };
        let prep_host = make_ab(
            &prep_src.key,
            AbilityKind::Entry {
                rule: EntryRule::EntersPrepared,
            },
            vec![],
            None,
            vec![],
        );
        let mut act = BTreeSet::new();
        reconcile_wave5a_keywords(
            &mk_rec("This creature enters prepared."),
            &mk_prog(vec!["front"], vec![prep_src.clone()]),
            "front",
            &set(&["prepared"]),
            &[prep_host.clone()],
            &[],
            &[],
            &mut act,
        );
        assert_eq!(act, set(&["prepared"]));
        let mut prep_no_handler = prep_src;
        prep_no_handler.handlers.clear();
        let mut act_bad = BTreeSet::new();
        reconcile_wave5a_keywords(
            &mk_rec("This creature enters prepared."),
            &mk_prog(vec!["front"], vec![prep_no_handler]),
            "front",
            &set(&["prepared"]),
            &[prep_host],
            &[],
            &[],
            &mut act_bad,
        );
        assert!(act_bad.is_empty());

        // Daybound / Nightbound / Transform positive across distinct faces.
        let day_src = AbilityIR {
            key: format!("{ORACLE_ID}:static:day:n1"),
            ability_id: "static:day:n1".to_string(),
            event: "continuous".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec!["card_form.day_night".to_string()],
            provenance: json!({ "face_id": "day", "template_id": "daybound-static-v1" }),
            face_id: Some("day".to_string()),
            ..AbilityIR::default()
        };
        let night_src = AbilityIR {
            key: format!("{ORACLE_ID}:static:night:n1"),
            ability_id: "static:night:n1".to_string(),
            event: "continuous".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec!["card_form.day_night".to_string()],
            provenance: json!({ "face_id": "night", "template_id": "nightbound-static-v1" }),
            face_id: Some("night".to_string()),
            ..AbilityIR::default()
        };
        let day_host = make_ab(&day_src.key, AbilityKind::Daybound, vec![], None, vec![]);
        let night_host = make_ab(&night_src.key, AbilityKind::Nightbound, vec![], None, vec![]);
        let mut act_dn = BTreeSet::new();
        reconcile_wave5a_keywords(
            &mk_rec("Daybound\n//\nNightbound"),
            &mk_prog(vec!["day", "night"], vec![day_src, night_src]),
            "day",
            &set(&["daybound", "nightbound", "transform"]),
            &[day_host],
            &[night_host],
            &[],
            &mut act_dn,
        );
        assert_eq!(act_dn, set(&["daybound", "nightbound", "transform"]));

        // Incubate + Transform positive.
        let inc_src = AbilityIR {
            key: format!("{ORACLE_ID}:spell:front"),
            ability_id: "spell:front".to_string(),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![
                "token.creation.incubate".to_string(),
                "permanent.transform.face_change".to_string(),
            ],
            effects: vec![json!({ "op": "incubate", "amount": 2 })],
            provenance: json!({ "face_id": "front", "template_id": "incubate-v1" }),
            face_id: Some("front".to_string()),
            ..AbilityIR::default()
        };
        let inc_host = make_ab(
            &inc_src.key,
            AbilityKind::Spell,
            vec![Operation::Incubate {
                amount: AmountExpr::Fixed(2),
                repetitions: 1,
            }],
            None,
            vec![],
        );
        let mut act_inc = BTreeSet::new();
        reconcile_wave5a_keywords(
            &mk_rec("Incubate 2."),
            &mk_prog(vec!["front"], vec![inc_src]),
            "front",
            &set(&["incubate", "transform"]),
            &[inc_host],
            &[],
            &[],
            &mut act_inc,
        );
        assert_eq!(act_inc, set(&["incubate", "transform"]));

        // Spree + Tiered + Escalate positive.
        let zero_mana = ManaCost {
            generic: 0,
            colored: [0; 6],
        };
        let tiered_src = AbilityIR {
            key: format!("{ORACLE_ID}:spell:front"),
            ability_id: "spell:front".to_string(),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![
                "casting.additional_cost.tiered_fixed_modes".to_string(),
                "choice.modal.fixed_nonrepeating".to_string(),
            ],
            cost_schema: Some(json!({
                "tiered": {
                    "mode_labels": { "mode_1": "Fire", "mode_2": "Fira" }
                }
            })),
            provenance: json!({ "face_id": "front", "source_span": { "line": 1 } }),
            face_id: Some("front".to_string()),
            ..AbilityIR::default()
        };
        let tiered_host = make_ab(
            &tiered_src.key,
            AbilityKind::Spell,
            vec![],
            Some(CostSpec {
                mode_mana_prices: Some(ModeManaPriceSpec {
                    mode_costs: vec![zero_mana, zero_mana],
                    max_modes: 1,
                }),
                ..CostSpec::default()
            }),
            mk_modes(2),
        );
        let mut act_tiered = BTreeSet::new();
        reconcile_wave5a_keywords(
            &mk_rec("Tiered\n\u{2022} Fire \u{2014} {0} \u{2014} Deal 1.\n\u{2022} Fira \u{2014} {2} \u{2014} Deal 2."),
            &mk_prog(vec!["front"], vec![tiered_src]),
            "front",
            &set(&["tiered", "fire", "fira"]),
            &[tiered_host],
            &[],
            &[],
            &mut act_tiered,
        );
        assert_eq!(act_tiered, set(&["tiered", "fire", "fira"]));

        let esc_src = AbilityIR {
            key: format!("{ORACLE_ID}:spell:front"),
            ability_id: "spell:front".to_string(),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![
                "casting.escalate.fixed_mana".to_string(),
                "choice.modal.fixed_nonrepeating".to_string(),
            ],
            cost_schema: Some(json!({ "escalate_mana": { "mode_ids": ["mode_1", "mode_2"] } })),
            provenance: json!({ "face_id": "front" }),
            face_id: Some("front".to_string()),
            ..AbilityIR::default()
        };
        let esc_host = make_ab(
            &esc_src.key,
            AbilityKind::Spell,
            vec![],
            Some(CostSpec {
                escalate: Some(EscalateCostSpec {
                    kind: EscalateKind::Mana(ManaCost {
                        generic: 1,
                        colored: [0; 6],
                    }),
                    mode_count: 2,
                }),
                ..CostSpec::default()
            }),
            mk_modes(2),
        );
        let mut act_esc = BTreeSet::new();
        reconcile_wave5a_keywords(
            &mk_rec("Escalate {1}"),
            &mk_prog(vec!["front"], vec![esc_src]),
            "front",
            &set(&["escalate"]),
            &[esc_host],
            &[],
            &[],
            &mut act_esc,
        );
        assert_eq!(act_esc, set(&["escalate"]));

        // Entwine positive + fail-closed when missing CostSpec::entwine.
        let entwine_src = AbilityIR {
            key: format!("{ORACLE_ID}:spell:front"),
            ability_id: "spell:front".to_string(),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![
                "casting.additional_cost.entwine_fixed_modes".to_string(),
                "choice.modal.fixed_nonrepeating".to_string(),
            ],
            cost_schema: Some(json!({ "entwine": { "mode_ids": ["mode_1", "mode_2"] } })),
            provenance: json!({ "face_id": "front" }),
            face_id: Some("front".to_string()),
            ..AbilityIR::default()
        };
        let entwine_host = make_ab(
            &entwine_src.key,
            AbilityKind::Spell,
            vec![],
            Some(CostSpec {
                entwine: Some(EntwineCostSpec {
                    mode_ids: vec![
                        _np_rules_native::game::artifacts::cost::ModeId(0),
                        _np_rules_native::game::artifacts::cost::ModeId(1),
                    ],
                    mana: ManaCost {
                        generic: 2,
                        colored: [0; 6],
                    },
                }),
                ..CostSpec::default()
            }),
            mk_modes(2),
        );
        let mut act_entwine = BTreeSet::new();
        reconcile_wave5a_keywords(
            &mk_rec("Entwine {2}"),
            &mk_prog(vec!["front"], vec![entwine_src.clone()]),
            "front",
            &set(&["entwine"]),
            &[entwine_host],
            &[],
            &[],
            &mut act_entwine,
        );
        assert_eq!(act_entwine, set(&["entwine"]));
        let mut act_entwine_missing = BTreeSet::new();
        let entwine_host_no_cost =
            make_ab(&entwine_src.key, AbilityKind::Spell, vec![], None, mk_modes(2));
        reconcile_wave5a_keywords(
            &mk_rec("Entwine {2}"),
            &mk_prog(vec!["front"], vec![entwine_src]),
            "front",
            &set(&["entwine"]),
            &[entwine_host_no_cost],
            &[],
            &[],
            &mut act_entwine_missing,
        );
        assert!(act_entwine_missing.is_empty());

        // Search filter (hexproof / reach) positive + fail-closed when missing keyword.
        let search_src = AbilityIR {
            key: format!("{ORACLE_ID}:trigger:front:n1"),
            ability_id: "trigger:front:n1".to_string(),
            event: "permanent.enter.self".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![
                "library.search.creature_keyword_top".to_string(),
                "library.search.qualified_card".to_string(),
            ],
            provenance: json!({ "face_id": "front" }),
            face_id: Some("front".to_string()),
            ..AbilityIR::default()
        };
        let search_host = make_ab(
            &search_src.key,
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            keywords_any: vec!["hexproof".to_string()],
                            ..LibraryCardFilter::default()
                        },
                        max_count: 1,
                        destination: LibrarySearchDestination::LibraryTop,
                        reveal: true,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    },
                },
            }],
            None,
            vec![],
        );
        let mut act_sf = BTreeSet::new();
        reconcile_wave5a_keywords(
            &mk_rec("Search for hexproof or reach."),
            &mk_prog(vec!["front"], vec![search_src]),
            "front",
            &set(&["hexproof", "reach"]),
            &[search_host],
            &[],
            &[],
            &mut act_sf,
        );
        assert_eq!(act_sf, set(&["hexproof"]));
    }

    #[test]
    fn attached_stats_and_spell_prohibition_are_both_preserved() {
        use _np_rules_native::game::artifacts::target_prohibition::{
            TargetProhibitionAffected, TargetProhibitionSourceKind,
        };

        let record = base_record("Spectral Shield", "Enchantment - Aura", Some("{1}{W}{U}"));
        let mut program = base_program();
        program.faces[0].name = record.name.clone();
        program.faces[0].type_line = record.type_line.clone();
        let mut ability = AbilityIR {
            event: "characteristics.evaluate".into(),
            active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            key: format!("{ORACLE_ID}:static:front:n2"),
            ability_id: "static:front:n2".into(),
            face_id: Some("front".into()),
            coverage: ["generated_oracle_ir", "runtime_static_handler", "current_ability_fragment_required"]
                .map(str::to_owned).to_vec(),
            capability_dependencies: [
                "continuous.attached.fixed_characteristics", "target.prohibition.fixed_source_quality",
            ].map(str::to_owned).to_vec(),
            handlers: vec![
                json!({
                    "condition": {"relation": "source_attached_object", "types_all": ["creature"]},
                    "event": "characteristics.evaluate",
                    "handler_id": "continuous.attached.fixed-characteristics.v1",
                    "modifier": {
                        "add_abilities": [], "add_ability_fragments": [], "add_rules_text": [],
                        "base_power": null, "base_toughness": null, "color_operations": [],
                        "power": 0, "quantity": null, "quantity_power": 0,
                        "quantity_toughness": 0, "remove_abilities": [], "remove_all_abilities": false,
                        "toughness": 2, "type_operations": [],
                    },
                    "schema_version": 1,
                }),
                json!({
                    "event": "characteristics.evaluate",
                    "handler_id": "ability.static.target-prohibition.v1",
                    "restrictions": [{
                        "affected": "attached_creature", "controller_relation": "any",
                        "kinds": ["spell"], "colors_any": [], "colors_none": [],
                        "schema_version": 1, "subtypes_all": [], "types_all": [],
                    }],
                    "schema_version": 1,
                }),
            ],
            ..AbilityIR::default()
        };
        let ctx = LoweringContext::new(&record, &program, 6);
        let header = validate_header(&record, &program, 6).unwrap();
        let lower = |ability: &AbilityIR| lower_single_ability(
            &ctx, ability, &header, &mut None, &mut None, &mut vec![],
        );
        let pair = lower(&ability).unwrap();
        let modifier = match pair.ability.unwrap().kind {
            AbilityKind::Continuous { modifier } => modifier,
            AbilityKind::QualifiedContinuous { modifier } => modifier.base,
            kind => panic!("expected the attached stat modifier, got {kind:?}"),
        };
        assert_eq!(modifier.modifier.power, 0);
        assert_eq!(modifier.modifier.toughness, 2);
        assert!(matches!(pair.extra_abilities.as_slice(), [ability]
            if matches!(&ability.kind, AbilityKind::TargetProhibition { rule }
                if matches!(rule.restrictions.as_slice(), [restriction]
                    if restriction.affected == TargetProhibitionAffected::AttachedCreature
                        && restriction.kinds == [TargetProhibitionSourceKind::Spell]))));
        ability.handlers[1]["restrictions"][0]["kinds"] = json!(["ability"]);
        assert!(lower(&ability).is_err());
    }

    #[test]
    fn attached_activation_rule_two_handler_declaration_restriction_lowers() {
        use _np_rules_native::game::artifacts::AttachedActivationScope;

        for (name, scope_str, expected_scope) in [
            ("Lawmage's Binding", "all", AttachedActivationScope::All),
            ("Faith's Fetters", "nonmana", AttachedActivationScope::Nonmana),
        ] {
            let mut card = base_record(name, "Enchantment — Aura", Some("{1}{W}{U}"));
            card.oracle_text =
                "Enchant creature\nEnchanted creature can't attack or block, and its activated abilities can't be activated."
                    .to_string();
            let mut program = base_program();
            program.faces[0].name = card.name.clone();
            program.faces[0].type_line = card.type_line.clone();
            let header = validate_header(&card, &program, 6).expect("parse header");
            let base_ctx = LoweringContext::new(&card, &program, 6);
            let ability = AbilityIR {
                key: format!("{ORACLE_ID}:static:front:n2"),
                ability_id: "static:front:n3".to_string(),
                event: "characteristics.evaluate".to_string(),
                active_zone: "battlefield".to_string(),
                trust_level: "trusted".to_string(),
                capability_dependencies: vec![
                    "activation.restriction.attached_static_rule".to_string(),
                    "combat.declaration.typed_components".to_string(),
                ],
                handlers: vec![
                    json!({
                        "event": "characteristics.evaluate",
                        "fragment": {
                            "kind": "declaration_restriction",
                            "value": {
                                "applies_when_condition": true,
                                "condition": null,
                                "count": 0,
                                "declarations": ["attack", "block"],
                                "includes_planeswalkers": false,
                                "matching": {
                                    "additional_stats": [],
                                    "colors_any": [],
                                    "colors_none": [],
                                    "enchanted": null,
                                    "goaded": null,
                                    "has_any_counter": null,
                                    "keywords_any": [],
                                    "keywords_none": [],
                                    "stat": null,
                                    "subtypes_any": [],
                                    "subtypes_none": [],
                                    "supertypes_any": [],
                                    "supertypes_none": [],
                                    "tapped": null,
                                    "token": null,
                                    "types_any": [],
                                    "types_none": []
                                },
                                "mode": "prohibit",
                                "opposing": {
                                    "additional_stats": [],
                                    "colors_any": [],
                                    "colors_none": [],
                                    "enchanted": null,
                                    "goaded": null,
                                    "has_any_counter": null,
                                    "keywords_any": [],
                                    "keywords_none": [],
                                    "stat": null,
                                    "subtypes_any": [],
                                    "subtypes_none": [],
                                    "supertypes_any": [],
                                    "supertypes_none": [],
                                    "tapped": null,
                                    "token": null,
                                    "types_any": [],
                                    "types_none": []
                                },
                                "option_relation": null,
                                "scope": "attached",
                                "subject": {
                                    "additional_stats": [],
                                    "colors_any": [],
                                    "colors_none": [],
                                    "enchanted": null,
                                    "goaded": null,
                                    "has_any_counter": null,
                                    "keywords_any": [],
                                    "keywords_none": [],
                                    "stat": null,
                                    "subtypes_any": [],
                                    "subtypes_none": [],
                                    "supertypes_any": [],
                                    "supertypes_none": [],
                                    "tapped": null,
                                    "token": null,
                                    "types_any": [],
                                    "types_none": []
                                },
                                "template_id": "attached-attack-block-prohibition-v1"
                            }
                        },
                        "handler_id": "ability.static.declaration-restriction-component.v1",
                        "schema_version": 1
                    }),
                    json!({
                        "event": "characteristics.evaluate",
                        "fragment": {
                            "kind": "activation_prohibition",
                            "value": {
                                "relation": "attached",
                                "schema_version": 2,
                                "scope": scope_str
                            }
                        },
                        "handler_id": "ability.static.attached-activation-rule.v1",
                        "schema_version": 1
                    }),
                ],
                ..AbilityIR::default()
            };
            let mut aura_enchant = None;
            let mut implicit_spell_cost = None;
            let mut derivatives = Vec::new();
            let outcome = lower_single_ability(
                &base_ctx,
                &ability,
                &header,
                &mut aura_enchant,
                &mut implicit_spell_cost,
                &mut derivatives,
            )
            .expect("two-handler declaration restriction + attached activation rule lowers");
            assert!(matches!(
                outcome.ability.as_ref().map(|a| &a.kind),
                Some(AbilityKind::QualifiedContinuous { .. })
            ));
            assert_eq!(outcome.extra_abilities.len(), 1);
            assert_eq!(
                outcome.extra_abilities[0].id,
                format!("{}:attached-activation-rule", ability.key)
            );
            assert_eq!(
                outcome.extra_abilities[0].kind,
                AbilityKind::AttachedActivationRule {
                    scope: expected_scope,
                }
            );
        }
    }

    #[test]
    fn attached_activation_rule_two_handler_vipers_kiss_lowers() {
        use _np_rules_native::game::artifacts::AttachedActivationScope;

        let mut card = base_record("Viper's Kiss", "Enchantment — Aura", Some("{B}"));
        card.oracle_text =
            "Enchant creature\nEnchanted creature gets -1/-1, and its activated abilities can't be activated."
                .to_string();
        let mut program = base_program();
        program.faces[0].name = card.name.clone();
        program.faces[0].type_line = card.type_line.clone();
        let header = validate_header(&card, &program, 6).expect("parse header");
        let base_ctx = LoweringContext::new(&card, &program, 6);
        let ability = AbilityIR {
            key: format!("{ORACLE_ID}:static:front:n2"),
            ability_id: "static:front:n2".to_string(),
            event: "characteristics.evaluate".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![
                "activation.restriction.attached_static_rule".to_string(),
                "continuous.attached.fixed_characteristics".to_string(),
            ],
            handlers: vec![
                json!({
                    "condition": {
                        "relation": "source_attached_object",
                        "types_all": ["creature"]
                    },
                    "event": "characteristics.evaluate",
                    "handler_id": "continuous.attached.fixed-characteristics.v1",
                    "modifier": {
                        "add_abilities": [],
                        "add_ability_fragments": [],
                        "add_rules_text": [],
                        "base_power": null,
                        "base_toughness": null,
                        "color_operations": [],
                        "power": -1,
                        "quantity": null,
                        "quantity_power": 0,
                        "quantity_toughness": 0,
                        "remove_abilities": [],
                        "remove_all_abilities": false,
                        "toughness": -1,
                        "type_operations": []
                    },
                    "schema_version": 1
                }),
                json!({
                    "event": "characteristics.evaluate",
                    "fragment": {
                        "kind": "activation_prohibition",
                        "value": {
                            "relation": "attached",
                            "schema_version": 2,
                            "scope": "all"
                        }
                    },
                    "handler_id": "ability.static.attached-activation-rule.v1",
                    "schema_version": 1
                }),
            ],
            ..AbilityIR::default()
        };
        let mut aura_enchant = None;
        let mut implicit_spell_cost = None;
        let mut derivatives = Vec::new();
        let outcome = lower_single_ability(
            &base_ctx,
            &ability,
            &header,
            &mut aura_enchant,
            &mut implicit_spell_cost,
            &mut derivatives,
        )
        .expect("viper's kiss lowers cleanly");
        assert!(outcome.ability.is_some());
        assert_eq!(outcome.extra_abilities.len(), 1);
        assert_eq!(
            outcome.extra_abilities[0].kind,
            AbilityKind::AttachedActivationRule {
                scope: AttachedActivationScope::All,
            }
        );
    }

    #[test]
    fn attached_activation_rule_two_handler_invalid_shape_fails_closed() {
        let card = base_record("Bad Binding", "Enchantment — Aura", Some("{1}{W}"));
        let program = base_program();
        let header = validate_header(&card, &program, 6).expect("parse header");
        let base_ctx = LoweringContext::new(&card, &program, 6);

        let fixed_h0 = json!({
            "condition": {
                "relation": "source_attached_object",
                "types_all": ["creature"]
            },
            "event": "characteristics.evaluate",
            "handler_id": "continuous.attached.fixed-characteristics.v1",
            "modifier": {
                "add_abilities": [],
                "add_ability_fragments": [],
                "add_rules_text": [],
                "base_power": null,
                "base_toughness": null,
                "color_operations": [],
                "power": -1,
                "quantity": null,
                "quantity_power": 0,
                "quantity_toughness": 0,
                "remove_abilities": [],
                "remove_all_abilities": false,
                "toughness": -1,
                "type_operations": []
            },
            "schema_version": 1
        });

        let cases = [
            (
                vec!["continuous.attached.fixed_characteristics"],
                json!({
                    "event": "characteristics.evaluate",
                    "fragment": {
                        "kind": "activation_prohibition",
                        "value": { "relation": "attached", "schema_version": 2, "scope": "all" }
                    },
                    "handler_id": "ability.static.attached-activation-rule.v1",
                    "schema_version": 1
                }),
            ),
            (
                vec![
                    "activation.restriction.attached_static_rule",
                    "continuous.attached.fixed_characteristics",
                ],
                json!({
                    "event": "characteristics.evaluate",
                    "fragment": {
                        "kind": "activation_prohibition",
                        "value": { "relation": "attached", "schema_version": 1, "scope": "all" }
                    },
                    "handler_id": "ability.static.attached-activation-rule.v1",
                    "schema_version": 1
                }),
            ),
            (
                vec![
                    "activation.restriction.attached_static_rule",
                    "continuous.attached.fixed_characteristics",
                ],
                json!({
                    "event": "characteristics.evaluate",
                    "fragment": {
                        "kind": "activation_prohibition",
                        "value": { "relation": "self", "schema_version": 2, "scope": "all" }
                    },
                    "handler_id": "ability.static.attached-activation-rule.v1",
                    "schema_version": 1
                }),
            ),
        ];

        for (caps, bad_h1) in cases {
            let ability = AbilityIR {
                key: format!("{ORACLE_ID}:static:front:bad"),
                ability_id: "static:front:bad".to_string(),
                event: "characteristics.evaluate".to_string(),
                active_zone: "battlefield".to_string(),
                trust_level: "trusted".to_string(),
                capability_dependencies: caps.into_iter().map(str::to_string).collect(),
                handlers: vec![fixed_h0.clone(), bad_h1],
                ..AbilityIR::default()
            };
            let mut aura_enchant = None;
            let mut implicit_spell_cost = None;
            let mut derivatives = Vec::new();
            assert!(
                lower_single_ability(
                    &base_ctx,
                    &ability,
                    &header,
                    &mut aura_enchant,
                    &mut implicit_spell_cost,
                    &mut derivatives,
                )
                .is_err()
            );
        }
    }

    #[test]
    fn conspire_routes_to_spell_cost_spec_reconciles_keyword_and_fails_closed() {
        let mut record = base_record("Conspire Draw Test", "Sorcery", Some("{2}{U}"));
        record.colors = vec!["U".to_string()];
        record.color_identity = vec!["U".to_string()];
        record.keywords = vec!["Conspire".to_string()];
        record.oracle_text = "Conspire\nDraw a card.".to_string();

        let resolve_ab = AbilityIR {
            key: format!("{ORACLE_ID}:spell:front"),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            coverage: vec![
                "generated_oracle_ir".to_string(),
                "spell_resolution".to_string(),
                "cr-121-drawing-a-card".to_string(),
            ],
            capability_dependencies: vec!["zone.draw.library_to_hand".to_string()],
            effects: vec![
                json!({"op": "draw", "player": "$controller", "count": 1, "private": true}),
            ],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "composed-spell-effect-sequence-v1"
            }),
            ..AbilityIR::default()
        };
        let conspire_ab = AbilityIR {
            key: format!("{ORACLE_ID}:static:front:n2"),
            ability_id: "static:front:n2".to_string(),
            face_id: Some("front".to_string()),
            event: "cast.cost".to_string(),
            active_zone: "all".to_string(),
            coverage: vec!["conspire".to_string()],
            capability_dependencies: vec!["casting.additional_cost.conspire_fixed_tap".to_string()],
            handlers: vec![json!({
                "handler_id": "casting.conspire.fixed-tap.v1",
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "conspire": {
                    "instance_id": "front:conspire:line:2",
                    "schema_version": 1
                }
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({ "face_id": "front" }),
            ..AbilityIR::default()
        };

        let mut program = base_program();
        program.faces = vec![FaceIR {
            face_id: "front".to_string(),
            name: "Conspire Draw Test".to_string(),
            type_line: "Sorcery".to_string(),
            mana_cost: Some("{2}{U}".to_string()),
            oracle_text: "Conspire\nDraw a card.".to_string(),
            ..FaceIR::default()
        }];
        program.abilities = vec![resolve_ab.clone(), conspire_ab.clone()];

        // Positive: schema v6 lowers CostSpec::conspire and reconciles the Conspire keyword.
        let lowered = lower_card_record(&record, &program, 6);
        assert_eq!(lowered.status, CardStatus::Lowered, "{:?}", lowered.card_issue);
        let card = lowered.card.unwrap();
        let conspire = card
            .spell_ability()
            .and_then(|ab| ab.costs.as_ref())
            .map(|c| c.conspire.as_slice())
            .unwrap_or(&[]);
        assert_eq!(
            conspire,
            &[ConspireCostSpec {
                instance_id: "front:conspire:line:2".to_string(),
            }]
        );

        // Negative 1: schema v5 rejects Conspire.
        assert_eq!(
            lower_card_record(&record, &program, 5).status,
            CardStatus::BlockedNative
        );

        // Negative 2: duplicate Conspire instance_id fails closed.
        let mut dup_prog = program.clone();
        let mut dup_ab = conspire_ab.clone();
        dup_ab.key = format!("{ORACLE_ID}:static:front:n3");
        dup_ab.ability_id = "static:front:n3".to_string();
        dup_prog.abilities.push(dup_ab);
        assert_eq!(
            lower_card_record(&record, &dup_prog, 6).status,
            CardStatus::BlockedNative
        );

        // Negative 3: missing capability dependency fails keyword reconciliation closed.
        let mut no_cap_prog = program.clone();
        no_cap_prog.abilities[1].capability_dependencies.clear();
        assert_eq!(
            lower_card_record(&record, &no_cap_prog, 6).status,
            CardStatus::BlockedNative
        );

        // Negative 4: extra handler on the same cast.cost ability cannot be dropped.
        let mut extra_handler_prog = program.clone();
        extra_handler_prog.abilities[1]
            .handlers
            .push(json!({ "handler_id": "unknown.extra.v1" }));
        assert_eq!(
            lower_card_record(&record, &extra_handler_prog, 6).status,
            CardStatus::BlockedNative
        );
    }

    #[test]
    fn resolving_spell_embeds_granted_trigger_body_and_fails_closed_when_missing() {
        let mut record = base_record("Demonic Gifts Fixture", "Instant", Some("{1}{B}"));
        record.colors = vec!["B".to_string()];
        record.color_identity = vec!["B".to_string()];
        record.oracle_text = "Until end of turn, target creature gets +2/+0 and gains \"When this creature dies, return it to the battlefield under its owner's control.\"".to_string();

        let spell_ab = AbilityIR {
            key: format!("{ORACLE_ID}:spell:front"),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            coverage: vec![
                "generated_oracle_ir".to_string(),
                "spell_resolution".to_string(),
                "current_ability_fragment_required".to_string(),
                "temporary-quoted-ability-grant".to_string(),
                "cr-611-continuous-effects".to_string(),
                "cr-115-targets".to_string(),
            ],
            capability_dependencies: vec![
                "continuous.ability.temporary_quoted_grant".to_string(),
                "target.revalidate_resolution".to_string(),
            ],
            target_schema: Some(json!({
                "categories": ["permanent"],
                "count": 1,
                "types_any": ["creature"],
                "zones": ["battlefield"]
            })),
            effects: vec![json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$target.0",
                "power": 2,
                "toughness": 0,
                "schema_version": 9,
                "ability_fragments": [{
                    "kind": "granted_triggered",
                    "value": {
                        "ability_id": "trigger:front:n1:granted",
                        "event": "creature.dies.self",
                        "label": "When this creature dies, return it to the battlefield under its owner's control.",
                        "schema_version": 1,
                        "semantic_key": format!("{ORACLE_ID}:trigger:front:n1:granted")
                    }
                }]
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "temporary-quoted-ability-eot-v1"
            }),
            ..AbilityIR::default()
        };
        let granted_ab = AbilityIR {
            key: format!("{ORACLE_ID}:trigger:front:n1:granted"),
            ability_id: "trigger:front:n1:granted".to_string(),
            face_id: Some("front".to_string()),
            event: "creature.dies.self".to_string(),
            active_zone: "battlefield".to_string(),
            coverage: vec![
                "generated_oracle_ir".to_string(),
                "granted_triggered_ability".to_string(),
                "cr-603-handling-triggered-abilities".to_string(),
                "fixed-typed-event-effect-trigger".to_string(),
                "trigger-event-normalized-zone-change".to_string(),
                "fixed-event-battlefield-return".to_string(),
            ],
            capability_dependencies: vec![
                "trigger.effect.fixed_event".to_string(),
                "trigger.event.normalized_zone_change".to_string(),
                "trigger.placement.apnap".to_string(),
                "zone.change.destination_replacement".to_string(),
                "zone.return.fixed_event_battlefield".to_string(),
            ],
            effects: vec![json!({
                "op": "reanimate",
                "card": "$context.card",
                "controller": "$context.owner",
                "entry_counter": null,
                "expected_zone_change_counter": "$context.card_zone_change_counter",
                "schema_version": 2,
                "source": "$stack",
                "tapped": false
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "fixed-typed-effect-source-death-return-v1"
            }),
            ..AbilityIR::default()
        };

        let mut program = base_program();
        program.faces = vec![FaceIR {
            face_id: "front".to_string(),
            name: "Demonic Gifts Fixture".to_string(),
            type_line: "Instant".to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            oracle_text: record.oracle_text.clone(),
            ..FaceIR::default()
        }];
        program.abilities = vec![spell_ab.clone(), granted_ab];

        let lowered = lower_card_record(&record, &program, 6);
        assert_eq!(lowered.status, CardStatus::Lowered, "{:?}", lowered.card_issue);
        let card = lowered.card.unwrap();
        assert!(
            card.abilities
                .iter()
                .all(|ab| !matches!(ab.kind, AbilityKind::Triggered { .. })),
            "instant must not emit top-level AbilityKind::Triggered"
        );
        let spell = card.spell_ability().expect("spell ability present");
        match &spell.instructions[0] {
            Operation::ModifyTarget { modifier, .. } => {
                assert_eq!(modifier.power, 2);
                assert_eq!(modifier.toughness, 0);
                match &modifier.granted_abilities[0] {
                    GrantedAbility::Triggered {
                        ability_id, body, ..
                    } => {
                        assert_eq!(ability_id, "trigger:front:n1:granted");
                        let embedded = body.as_deref().expect("embedded trigger body");
                        assert_eq!(embedded.id, "trigger:front:n1:granted");
                        assert!(matches!(embedded.kind, AbilityKind::Triggered { .. }));
                    }
                    other => panic!("expected GrantedAbility::Triggered, got {other:?}"),
                }
            }
            other => panic!("expected Operation::ModifyTarget, got {other:?}"),
        }

        // Negative: missing companion trigger body fails closed.
        let mut missing = program.clone();
        missing.abilities = vec![spell_ab];
        assert_eq!(
            lower_card_record(&record, &missing, 6).status,
            CardStatus::BlockedNative
        );
    }

    #[test]
    fn decayed_static_handler_lowers_to_keyword_and_gates_v6() {
        let mut record = base_record("Decayed Fixture", "Creature — Zombie", Some("{B}"));
        record.power = Some("2".to_string());
        record.toughness = Some("2".to_string());
        record.colors = vec!["B".to_string()];
        record.color_identity = vec!["B".to_string()];
        record.keywords = vec!["Decayed".to_string()];
        record.oracle_text = "Decayed".to_string();

        let mut program = base_program();
        program.faces[0].name = record.name.clone();
        program.faces[0].type_line = record.type_line.clone();
        program.faces[0].mana_cost = record.mana_cost.clone();
        program.faces[0].oracle_text = record.oracle_text.clone();
        program.abilities = vec![AbilityIR {
            key: format!("{}:static:front:n1", record.oracle_id),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "continuous".to_string(),
            active_zone: "battlefield".to_string(),
            coverage: vec![
                "generated_oracle_ir".to_string(),
                "runtime_static_handler".to_string(),
                "decayed".to_string(),
            ],
            capability_dependencies: vec!["combat.trigger.decayed".to_string()],
            handlers: vec![json!({
                "event": "continuous",
                "fragment": {
                    "kind": "combat_keyword_trigger",
                    "value": { "amount": 1, "kind": "decayed", "schema_version": 1 }
                },
                "handler_id": "ability.trigger.decayed.v1",
                "schema_version": 1
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "printed-keyword-list-v1"
            }),
            ..AbilityIR::default()
        }];

        let ok = lower_card_record(&record, &program, 6);
        assert_eq!(ok.status, CardStatus::Lowered);
        assert_eq!(ok.card.unwrap().keywords, vec![Keyword::Decayed]);

        // Schema v5 rejects the v6 decayed static handler.
        assert_eq!(
            lower_card_record(&record, &program, 5).status,
            CardStatus::BlockedNative
        );

        // Extra non-decayed coverage tag fails closed.
        let mut bad_cov = program.clone();
        bad_cov.abilities[0].coverage.push("flying".to_string());

        assert_eq!(
            lower_card_record(&record, &bad_cov, 6).status,
            CardStatus::BlockedNative
        );

        program.abilities[0].modes.push(json!({"effects": []}));
        assert_eq!(
            lower_card_record(&record, &program, 6).status,
            CardStatus::BlockedNative
        );
    }

    #[test]
    fn leveler_scoped_printed_keywords_lower_via_bands_and_fail_closed() {
        let mut record = base_record("Leveler Fixture", "Creature — Human Soldier", Some("{W}"));
        record.layout = "leveler".to_string();
        record.power = Some("1".to_string());
        record.toughness = Some("1".to_string());
        let oid = record.oracle_id.clone();
        let bands_ab = AbilityIR {
            key: format!("{oid}:static:front:n2"),
            ability_id: "static:front:n2".to_string(),
            face_id: Some("front".to_string()),
            event: "characteristics.evaluate".to_string(),
            active_zone: "battlefield".to_string(),
            coverage: vec![
                "generated_oracle_ir".to_string(),
                "runtime_static_handler".to_string(),
                "cr-711-leveler-cards".to_string(),
            ],
            capability_dependencies: vec!["continuous.characteristics.leveler_bands".to_string()],
            handlers: vec![json!({
                "handler_id": "continuous.characteristics.leveler-bands.v1",
                "schema_version": 1,
                "event": "characteristics.evaluate",
                "bands": [
                    {
                        "minimum_level": 2,
                        "maximum_level": 6,
                        "power": 3,
                        "toughness": 3,
                        "keywords": ["First strike"],
                        "semantic_keys": [format!("{oid}:static:front:n4")]
                    },
                    {
                        "minimum_level": 7,
                        "maximum_level": null,
                        "power": 4,
                        "toughness": 4,
                        "keywords": ["Double strike"],
                        "semantic_keys": [format!("{oid}:static:front:n7")]
                    }
                ]
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "leveler-bands-v1"
            }),
            ..AbilityIR::default()
        };
        let kw_child = |ab_id: &str, kw: &str| AbilityIR {
            key: format!("{oid}:{ab_id}"),
            ability_id: ab_id.to_string(),
            face_id: Some("front".to_string()),
            event: "continuous".to_string(),
            active_zone: "battlefield".to_string(),
            coverage: vec![
                "generated_oracle_ir".to_string(),
                "activated_ability".to_string(),
                "current_ability_fragment_required".to_string(),
                kw.to_string(),
                "cr-711-leveler-cards".to_string(),
            ],
            capability_dependencies: vec![
                "combat.damage.participation.strike_steps".to_string(),
                "continuous.characteristics.leveler_bands".to_string(),
            ],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "printed-keyword-list-v1"
            }),
            ..AbilityIR::default()
        };
        let mut program = base_program();
        program.faces = vec![FaceIR {
            face_id: "front".to_string(),
            name: record.name.clone(),
            type_line: record.type_line.clone(),
            mana_cost: record.mana_cost.clone(),
            oracle_text: record.oracle_text.clone(),
            ..FaceIR::default()
        }];
        program.abilities = vec![
            bands_ab.clone(),
            kw_child("static:front:n4", "first strike"),
            kw_child("static:front:n7", "double strike"),
        ];

        let lowered = lower_card_record(&record, &program, 6);
        assert_eq!(lowered.status, CardStatus::Lowered, "{:?}", lowered.card_issue);
        let card = lowered.card.unwrap();
        assert!(
            card.keywords.is_empty(),
            "level-gated keywords must not be printed unconditionally: {:?}",
            card.keywords
        );
        let bands = card
            .abilities
            .iter()
            .find_map(|ab| match &ab.kind {
                AbilityKind::QualifiedContinuous { modifier } => modifier.leveler_bands.as_ref(),
                _ => None,
            })
            .expect("leveler_bands preserved");
        assert_eq!(bands.bands[0].keywords, vec![Keyword::FirstStrike]);
        assert_eq!(bands.bands[1].keywords, vec![Keyword::DoubleStrike]);

        let mut printed = record.clone();
        printed.oracle_text = "Level up {W}\nLEVEL 2-6\n3/3\nFirst strike\nLEVEL 7+\n4/4\nDouble strike".into();
        printed.keywords = vec!["First strike".into(), "Double strike".into()];
        let mut scoped = program.clone();
        for (ability, line) in scoped.abilities.iter_mut().zip([2, 4, 7]) {
            ability.provenance["source_span"] = json!({"line":line});
        }
        let projection = lower_card_record(&printed, &scoped, 6);
        assert_eq!(projection.status, CardStatus::Lowered, "{:?}", projection.card_issue);
        assert!(projection.card.unwrap().keywords.is_empty());

        let mut wrong_band = printed.clone();
        wrong_band.oracle_text = wrong_band.oracle_text.replace("LEVEL 7+", "LEVEL 8+");
        assert!(lower_card_record(&wrong_band, &scoped, 6).card.is_none());
        let mut wrong_source = scoped.clone();
        wrong_source.abilities[1].provenance["source_span"] = json!({"line":7});
        assert!(lower_card_record(&printed, &wrong_source, 6).card.is_none());

        // Negative: mismatched keyword fails closed.
        let mut mismatched = program.clone();
        mismatched.abilities[1] = kw_child("static:front:n4", "lifelink");
        assert_eq!(
            lower_card_record(&record, &mismatched, 6).status,
            CardStatus::BlockedNative
        );

        // Negative: unowned semantic_key fails closed.
        let mut unowned = program.clone();
        unowned.abilities[1] = kw_child("static:front:n99", "first strike");
        assert_eq!(
            lower_card_record(&record, &unowned, 6).status,
            CardStatus::BlockedNative
        );

        // Negative: v5 rejects leveler-scoped keywords.
        assert_eq!(
            lower_card_record(&record, &program, 5).status,
            CardStatus::BlockedNative
        );
    }

    #[test]
    fn paid_public_power_double_lowers_the_pinned_single_result() {
        use _np_rules_native::game::artifacts::{
            ActivationTiming, instruction::{MultipliedStat, MultiplyStatsTarget},
        };
        let mut record = base_record("Lookout, Street Fighter", "Legendary Creature — Human", Some("{3}"));
        record.power = Some("2".into());
        record.toughness = Some("2".into());
        record.oracle_text = "{4}: Double Lookout's power until end of turn. Any player may activate this ability.".into();
        let mut program = base_program();
        program.faces[0].name = record.name.clone();
        program.faces[0].type_line = record.type_line.clone();
        program.faces[0].mana_cost = record.mana_cost.clone();
        program.faces[0].power = record.power.clone();
        program.faces[0].toughness = record.toughness.clone();
        program.faces[0].oracle_text = record.oracle_text.clone();
        let key = format!("{ORACLE_ID}:ability:ab1");
        program.abilities.push(AbilityIR {
            key: key.clone(), ability_id: "ability:ab1".into(), face_id: Some("front".into()),
            event: "activate".into(), active_zone: "battlefield".into(), trust_level: "trusted".into(),
            capability_dependencies: ["activation.permission.public_battlefield",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "continuous.resolution.fixed_stat_multiplier"].map(str::to_owned).to_vec(),
            coverage: ["generated_oracle_ir", "activated_ability", "cr-611-continuous-effects",
                "fixed-resolution-stat-multiplier"].map(str::to_owned).to_vec(),
            provenance: json!({"template_id":"fixed-resolution-stat-multiplier-v1","source_span":{"line":1}}),
            cost_schema: Some(json!({
                "choices": [],
                "complex_symbols": [],
                "discard_source": false,
                "energy_payment": 0,
                "exile_source": false,
                "life_payment": 0,
                "loyalty_delta": null,
                "mana": {
                    "B": 0,
                    "C": 0,
                    "G": 0,
                    "GENERIC": 4,
                    "R": 0,
                    "U": 0,
                    "W": 0
                },
                "public_activation": {
                    "schema_version": 1,
                    "timing": "priority"
                },
                "sacrifice_source": false,
                "source_counter_removal_cost": null,
                "tap_source": false,
                "text": "{4}",
                "uncompiled_costs": [],
                "untap_source": false
            })),
            handlers: vec![json!({
                "ability": {
                    "ability_id": "ab1",
                    "activation_conditions": [],
                    "activation_limit": null,
                    "builtin_semantic_key": key,
                    "choices": [],
                    "color_set_mana_output": null,
                    "complex_symbols": [],
                    "cost_text": "{4}",
                    "crew_threshold": null,
                    "discard_source": false,
                    "dynamic_mana_output": null,
                    "effect_text": "Double Lookout's power until end of turn.",
                    "energy_payment": 0,
                    "exile_source": false,
                    "fixed_mana_outputs": [],
                    "generic_reduction_per_legendary_creature": 0,
                    "library_search_types": [],
                    "life_payment": 0,
                    "line_index": 0,
                    "loyalty_delta": null,
                    "mana": {
                        "B": 0,
                        "C": 0,
                        "G": 0,
                        "GENERIC": 4,
                        "R": 0,
                        "U": 0,
                        "W": 0
                    },
                    "mana_ability": false,
                    "mana_spend_restriction": null,
                    "oracle_line": "{4}: Double Lookout's power until end of turn.",
                    "sacrifice_source": false,
                    "schema_version": 1,
                    "sorcery_speed": false,
                    "tap_source": false,
                    "target_schema": null,
                    "uncompiled_costs": [],
                    "untap_source": false,
                    "zones": [
                        "battlefield"
                    ]
                },
                "event": "activate",
                "handler_id": "activation.catalog.pinned.v1",
                "schema_version": 1
            })],
            effects: vec![json!({
                "card": "$source.zone_object",
                "factor": 2,
                "op": "apply_source_characteristics_until_end_of_turn",
                "schema_version": 19,
                "stat": "power"
            })],
            ..AbilityIR::default()
        });
        let lowered = lower_card_record(&record, &program, 6);
        assert_eq!(lowered.status, CardStatus::Lowered, "{:?}", lowered.card_issue);
        let card = lowered.card.unwrap();
        let activation = card.abilities.iter().find(|entry| matches!(entry.kind, AbilityKind::Activated { .. })).unwrap();
        assert!(matches!(&activation.kind, AbilityKind::Activated { activation }
            if activation.timing == ActivationTiming::Priority
                && activation.access == ActivationAccess::BattlefieldAnyPlayer
                && activation.cost.mana.generic == 4 && activation.cost.mana.colored == [0; 6]));
        assert!(activation.targets.is_empty());
        assert_eq!(activation.instructions, [Operation::MultiplyStats {
            target: MultiplyStatsTarget::Source, stat: MultipliedStat::Power, factor: 2, keywords: vec![],
        }]);

        let mut wrong = program.clone();
        wrong.abilities[0].effects[0]["stat"] = json!("toughness");
        assert_eq!(lower_card_record(&record, &wrong, 6).status, CardStatus::BlockedNative);
        let mut wrong = program.clone();
        wrong.abilities[0].cost_schema.as_mut().unwrap()["mana"]["GENERIC"] = json!(3);
        assert_eq!(lower_card_record(&record, &wrong, 6).status, CardStatus::BlockedNative);
    }

    #[test]
    fn ordered_zone_returns_retain_declared_battlefield_and_graveyard_roles() {
        let mut record = base_record("Ordered Return Fixture", "Sorcery", Some("{1}"));
        record.oracle_text = "Return target permanent to its owner's hand. Return target permanent card from your graveyard to your hand.".into();
        let mut program = base_program();
        program.faces[0].type_line = record.type_line.clone();
        program.faces[0].mana_cost = record.mana_cost.clone();
        program.faces[0].oracle_text = record.oracle_text.clone();
        program.abilities.push(AbilityIR {
            key: format!("{ORACLE_ID}:spell:front"),
            ability_id: "spell:front".into(),
            face_id: Some("front".into()),
            event: "resolve".into(),
            active_zone: "stack".into(),
            destination: Some("graveyard".into()),
            trust_level: "trusted".into(),
            provenance: json!({"source_span":{"line":1}}),
            capability_dependencies: vec![
                "permanent.return.owner_hand".into(), "target.revalidate_resolution".into(),
                "card.return.own_graveyard_to_owner_hand".into(),
            ],
            target_schema: Some(json!({"groups":[
                {"categories":["permanent"],"id":"clause_0","min":1,"max":1,"zones":["battlefield"]},
                {"categories":["card"],"id":"clause_1","min":1,"max":1,"owner_relation":"you",
                 "types_any":["artifact","battle","creature","enchantment","land","planeswalker"],"zones":["graveyard"]},
            ]})),
            effects: vec![
                json!({"op":"bounce","card":"$target_group.clause_0.0"}),
                json!({"op":"return_graveyard_card_to_owner_hand","card":"$target_group.clause_1.0"}),
            ],
            ..AbilityIR::default()
        });

        let result = lower_card_record(&record, &program, 6);
        assert_eq!(result.status, CardStatus::Lowered, "{:?}", result.card_issue);
        let spell = &result.card.unwrap().abilities[0];
        assert!(spell.targets.is_empty());
        assert_eq!(spell.target_groups.len(), 2);
        assert_eq!(spell.instructions, [
            Operation::ReturnToHand { target: 0 }, Operation::ReturnToHand { target: 1 },
        ]);

        let mut wrong = program.clone();
        wrong.abilities[0].target_schema.as_mut().unwrap()["groups"][1]["owner_relation"] = json!("any");
        assert_eq!(lower_card_record(&record, &wrong, 6).status, CardStatus::BlockedNative);
        let mut wrong_type = program.clone();
        wrong_type.abilities[0].target_schema.as_mut().unwrap()["groups"][1]["types_any"][1] = json!("sorcery");
        assert_eq!(lower_card_record(&record, &wrong_type, 6).status, CardStatus::BlockedNative);
        let mut wrong = program;
        wrong.abilities[0].effects[1]["card"] = json!("$target_group.clause_0.0");
        assert_eq!(lower_card_record(&record, &wrong, 6).status, CardStatus::BlockedNative);
    }

    #[test]
    fn reanimation_target_routing_retains_optional_trigger_roles() {
        use instructions::zone_moves::uses_graveyard_reanimation_target_group;
        let exact = [
            ("damage.dealt", "zone.reanimate.fixed_target", json!({
                "categories":["card"], "mana_value_max":3, "min":0, "max":1,
                "owner_relation":"any", "types_any":["artifact","battle","creature","enchantment","planeswalker"],
                "types_none":["land"], "zones":["graveyard"],
            }), json!({
                "op":"reanimate","card":"$target.0","controller":"$target.owner.0","tapped":false,
            })),
            ("step.begin", "zone.reanimate.returned_creature_counters", json!({"up_to":2}), json!({
                "op":"reanimate_targets","cards":"$targets","maximum_targets":2,
                "battlefield_controller":"actor","battlefield_tapped":false,"schema_version":3,
            })),
        ];
        for (event, capability, schema, effect) in exact {
            let mut source = AbilityIR {
                event: event.into(), active_zone: "battlefield".into(),
                effects: vec![effect.clone()], capability_dependencies: vec![capability.into()],
                ..AbilityIR::default()
            };
            assert!(uses_graveyard_reanimation_target_group(&schema, &source));
            if event == "damage.dealt" {
                let record = CardRecord::default();
                let program = CardProgram::default();
                let ctx = LoweringContext::new(&record, &program, 6);
                let groups = targets::lower_target_groups(&ctx, &schema).unwrap();
                assert!(matches!(groups.as_slice(), [group] if group.is_optional_nonland_graveyard_permanent()));
                let mut wrong = schema.clone();
                wrong["types_none"] = json!([]);
                let groups = targets::lower_target_groups(&ctx, &wrong).unwrap();
                assert!(matches!(groups.as_slice(), [group] if !group.is_optional_nonland_graveyard_permanent()));
            }
            assert!(!uses_graveyard_reanimation_target_group(&json!({"min":1,"max":1}), &source));
            source.effects.push(effect);
            assert!(!uses_graveyard_reanimation_target_group(&schema, &source));
        }
    }

    #[test]
    fn spell_granted_activation_requires_an_executable_recipient_action() {
        use super::activations::temporary_mana::tests::temporary_land_mana_cases;

        for (input, expected) in temporary_land_mana_cases() {
            let lowered = lower_card_record(&input.record, &input.program, 6);
            assert_eq!(lowered.status, CardStatus::Lowered, "{:?}", lowered.card_issue);
            let card = lowered.card.unwrap();
            assert_eq!(card.abilities.as_slice().len(), 1);
            assert_eq!(card.abilities[0].instructions, [Operation::GrantTemporaryLandMana {
                grant: expected,
            }]);
        }

        // The following quote has the printed grant's scope, but its sibling
        // lacks the executable payment and production descriptors.
        let mut record = base_record("Temporary Mana Grant Fixture", "Instant", Some("{G}"));
        record.oracle_text =
            "Until end of turn, lands you control gain \"{T}: Add one mana of any color.\""
                .to_string();

        let spell_ab = AbilityIR {
            key: format!("{ORACLE_ID}:spell:front"),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            capability_dependencies: vec![
                "continuous.ability.temporary_quoted_grant".to_string(),
                "mana.activated.fixed_output".to_string(),
                "mana.activated.restricted_fixed_output".to_string(),
            ],
            effects: vec![json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "schema_version": 8,
                "predicate": {
                    "zones": ["battlefield"],
                    "controller": "$controller",
                    "types_all": ["land"],
                    "types_any": [],
                    "excluded_types": [],
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "colors_all": [],
                    "colors_any": [],
                    "keywords_all": [],
                    "exclude_ref": null,
                    "include_phased_out": false,
                    "known_to_actor": null,
                    "owner": null,
                    "tapped": null,
                    "token": null
                },
                "ability_fragments": [{
                    "kind": "granted_activated",
                    "value": {
                        "ability_id": "ability:granted:front:n1",
                        "cost_text": "{T}",
                        "effect_text": "Add one mana of any color.",
                        "fixed_mana_outputs": [{"W": 1}, {"U": 1}, {"B": 1}, {"R": 1}, {"G": 1}],
                        "mana": {},
                        "mana_ability": true,
                        "schema_version": 1,
                        "semantic_key": format!("{ORACLE_ID}:ability:granted:front:n1"),
                        "sorcery_speed": false,
                        "tap_source": true
                    }
                }]
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "temporary-quoted-ability-eot-v1",
                "source_span": {"line": 1}
            }),
            ..AbilityIR::default()
        };
        let granted_ab = AbilityIR {
            key: format!("{ORACLE_ID}:ability:granted:front:n1"),
            ability_id: "ability:granted:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "activate".to_string(),
            active_zone: "battlefield".to_string(),
            capability_dependencies: vec![
                "mana.activated.fixed_output".to_string(),
                "mana.activated.restricted_fixed_output".to_string(),
            ],
            coverage: vec!["granted_activated_mana_ability".into()],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "granted_only": true,
                "template_id": "activated-mana-fixed-output-v1",
                "source_span": {"line": 1}
            }),
            ..AbilityIR::default()
        };

        let mut program = base_program();
        program.faces = vec![FaceIR {
            face_id: "front".to_string(),
            name: "Temporary Mana Grant Fixture".to_string(),
            type_line: "Instant".to_string(),
            mana_cost: Some("{G}".to_string()),
            oracle_text: record.oracle_text.clone(),
            ..FaceIR::default()
        }];
        program.abilities = vec![granted_ab.clone(), spell_ab.clone()];

        let lowered = lower_card_record(&record, &program, 6);
        assert_eq!(lowered.status, CardStatus::BlockedNative);
        assert!(lowered.card.is_none());
        assert_eq!(
            lowered.card_issue.as_deref(),
            Some("temporary land mana lacks its exact mana activation"),
        );

        // A sacrifice variant cannot inherit the tap variant's printed grant.
        let mut sacrifice = program.clone();
        let value = &mut sacrifice.abilities[1].effects[0]["ability_fragments"][0]["value"];
        value["schema_version"] = json!(2);
        value["tap_source"] = json!(false);
        value["sacrifice_source"] = json!(true);
        value["cost_text"] = json!("Sacrifice this land");
        value["effect_text"] = json!("Add {B}.");
        value["fixed_mana_outputs"] = json!([{"B": 1}]);
        let result = lower_card_record(&record, &sacrifice, 6);
        assert_eq!(result.status, CardStatus::BlockedNative);
        assert!(result.card.is_none());
        assert_eq!(
            result.card_issue.as_deref(),
            Some("temporary land mana is not its exact printed spell grant"),
        );

        // Negative: without granted_only = true, spell-side activated ability fails closed.
        let mut not_granted_only = granted_ab.clone();
        not_granted_only.provenance = json!({
            "face_id": "front",
            "template_id": "activated-mana-fixed-output-v1"
        });
        let mut bad_program = program.clone();
        bad_program.abilities = vec![not_granted_only, spell_ab.clone()];
        assert_eq!(
            lower_card_record(&record, &bad_program, 6).status,
            CardStatus::BlockedNative
        );

        // Negative: unreferenced companion ability_id fails closed.
        let mut unreferenced = granted_ab;
        unreferenced.ability_id = "ability:granted:front:n99".to_string();
        unreferenced.key = format!("{ORACLE_ID}:ability:granted:front:n99");
        let mut bad_ref_program = program;
        bad_ref_program.abilities = vec![unreferenced, spell_ab];
        assert_eq!(
            lower_card_record(&record, &bad_ref_program, 6).status,
            CardStatus::BlockedNative
        );
    }

    #[test]
    fn resolving_spell_library_destination_maps_shuffle_and_bottom_and_fails_closed() {
        let mut record = base_record("Terminal Library Spell Fixture", "Instant", Some("{1}{U}"));
        record.colors = vec!["U".to_string()];
        record.color_identity = vec!["U".to_string()];
        record.oracle_text = "Target player draws 1 card.".to_string();

        let make_program = |coverage: Vec<&str>, capabilities: Vec<&str>| {
            let spell_ab = AbilityIR {
                key: format!("{ORACLE_ID}:spell:front"),
                ability_id: "spell:front".to_string(),
                face_id: Some("front".to_string()),
                event: "resolve".to_string(),
                active_zone: "stack".to_string(),
                destination: Some("library".to_string()),
                coverage: coverage.into_iter().map(str::to_string).collect(),
                capability_dependencies: capabilities.into_iter().map(str::to_string).collect(),
                target_schema: Some(json!({
                    "categories": ["player"],
                    "count": 1,
                    "player_relation": "any",
                    "zones": ["player"]
                })),
                effects: vec![json!({
                    "op": "draw",
                    "player": "$target.0",
                    "count": 1,
                    "private": true
                })],
                trust_level: "trusted".to_string(),
                provenance: json!({
                    "face_id": "front",
                    "template_id": "terminal-spell-self-shuffle-v1+draw-target-player-v1"
                }),
                ..AbilityIR::default()
            };
            let mut program = base_program();
            program.faces = vec![FaceIR {
                face_id: "front".to_string(),
                name: "Terminal Library Spell Fixture".to_string(),
                type_line: "Instant".to_string(),
                mana_cost: Some("{1}{U}".to_string()),
                oracle_text: record.oracle_text.clone(),
                ..FaceIR::default()
            }];
            program.abilities = vec![spell_ab];
            program
        };

        // Positive: shuffle into owner's library
        let shuffle_prog = make_program(
            vec!["generated_oracle_ir", "spell-resolution-self-shuffle"],
            vec!["zone.shuffle.resolving_spell"],
        );
        let shuffle_res = lower_card_record(&record, &shuffle_prog, 6);
        assert_eq!(shuffle_res.status, CardStatus::Lowered, "{:?}", shuffle_res.card_issue);
        let shuffle_spell = shuffle_res.card.unwrap().spell_ability().expect("spell ability").clone();
        assert_eq!(
            shuffle_spell.instructions.last(),
            Some(&Operation::MoveSourceToOwnerZone {
                destination: Zone::Library,
                position: Some(LibraryPosition::Shuffle),
            })
        );

        // Positive: bottom of owner's library
        let bottom_prog = make_program(
            vec!["generated_oracle_ir", "spell-resolution-self-bottom"],
            vec!["zone.library_bottom.resolving_spell"],
        );
        let bottom_res = lower_card_record(&record, &bottom_prog, 6);
        assert_eq!(bottom_res.status, CardStatus::Lowered, "{:?}", bottom_res.card_issue);
        let bottom_spell = bottom_res.card.unwrap().spell_ability().expect("spell ability").clone();
        assert_eq!(
            bottom_spell.instructions.last(),
            Some(&Operation::MoveSourceToOwnerZone {
                destination: Zone::Library,
                position: Some(LibraryPosition::Bottom),
            })
        );

        // Negative: schema_version < 6 fails closed
        let v5_res = lower_card_record(&record, &shuffle_prog, 5);
        assert_eq!(v5_res.status, CardStatus::BlockedNative);

        // Negative: missing coverage tag fails closed
        let missing_cov = make_program(
            vec!["generated_oracle_ir"],
            vec!["zone.shuffle.resolving_spell"],
        );
        assert_eq!(lower_card_record(&record, &missing_cov, 6).status, CardStatus::BlockedNative);

        // Negative: missing capability tag fails closed
        let missing_cap = make_program(
            vec!["generated_oracle_ir", "spell-resolution-self-shuffle"],
            vec![],
        );
        assert_eq!(lower_card_record(&record, &missing_cap, 6).status, CardStatus::BlockedNative);

        // Negative: mixed shuffle/bottom tags fail closed
        let mixed = make_program(
            vec!["generated_oracle_ir", "spell-resolution-self-shuffle"],
            vec!["zone.library_bottom.resolving_spell"],
        );
        assert_eq!(lower_card_record(&record, &mixed, 6).status, CardStatus::BlockedNative);

        // Negative: both shuffle and bottom tags fail closed
        let both = make_program(
            vec![
                "generated_oracle_ir",
                "spell-resolution-self-shuffle",
                "spell-resolution-self-bottom",
            ],
            vec![
                "zone.shuffle.resolving_spell",
                "zone.library_bottom.resolving_spell",
            ],
        );
        assert_eq!(lower_card_record(&record, &both, 6).status, CardStatus::BlockedNative);
    }
