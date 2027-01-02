use super::*;

#[test]
fn parses_ordinary_and_complex_mana_costs_losslessly() {
    let (mana, complex) =
        parse_printed_mana_cost(Some("{2}{W}{U}{X}{G/W}{U/P}{S}{2/R}")).unwrap();
    assert_eq!(
        mana,
        ManaCost {
            generic: 2,
            colored: [1, 1, 0, 0, 0, 0],
        }
    );
    assert_eq!(complex, vec!["X", "G/W", "U/P", "S", "2/R"]);
    assert!(parse_printed_mana_cost(Some("{01}")).is_err());
    assert!(parse_printed_mana_cost(Some("{Z}")).is_err());
}

#[test]
fn checked_mana_vector_enforces_zero_and_keys() {
    assert!(checked_mana_vector(&mana_json(0, 0, 0, 0, 0, 0, 0), false, "t").is_err());
    assert_eq!(
        checked_mana_vector(&mana_json(0, 0, 0, 0, 0, 0, 0), true, "t").unwrap(),
        ManaCost {
            generic: 0,
            colored: [0; 6]
        }
    );
    assert!(checked_mana_vector(&json!({"GENERIC": 1}), true, "t").is_err());
}

#[test]
fn per_target_mana_lowers_only_one_same_face_any_number_carrier() {
    let carrier = AbilityIR {
        ability_id: "static:front:n1".into(), face_id: Some("front".into()),
        event: "cast.cost".into(), active_zone: "all".into(), trust_level: "trusted".into(),
        capability_dependencies: vec!["casting.additional_cost.per_target_fixed_mana".into()],
        handlers: vec![json!({
            "event":"cast.cost", "handler_id":"casting.additional.per-target-mana.v1",
            "requires_complete_card_program":true, "schema_version":1,
            "target_cost":{"free_targets":1, "schema_version":1,
                "cost":{"instance_id":"front:target-count-cost", "schema_version":1,
                    "requirements":{"W":0,"U":0,"B":0,"R":0,"G":1,"C":0,"GENERIC":2}}}
        })],
        ..Default::default()
    };
    let spell = AbilityIR {
        ability_id:"spell:front".into(), face_id:Some("front".into()),
        event:"resolve".into(), active_zone:"stack".into(), trust_level:"trusted".into(),
        capability_dependencies:vec!["target.cardinality.any_number".into(),
            "target.revalidate_resolution".into()],
        target_schema:Some(json!({
            "categories":["permanent"],"types_any":["artifact","enchantment"],"zones":["battlefield"],
            "count_parameter":{"parameter":"any_number","selection":"up_to","schema_version":2}
        })),
        ..Default::default()
    };
    let record = base_record("costed", "Costed destruction.", Some("{G}"));
    let program = base_program("costed", "Costed destruction.", Some("{G}"), vec![carrier.clone(), spell.clone()]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let price = per_target_mana_cost(&ctx, &carrier).unwrap().unwrap();
    assert_eq!(price.mana.generic, 2);
    assert_eq!(price.mana.colored[ManaColor::Green.index()], 1);
    assert_eq!(lower_spell_cost(&ctx, &spell).unwrap().unwrap().per_target_mana, Some(price));
    let mut malformed = carrier.clone();
    malformed.handlers[0]["target_cost"]["free_targets"] = json!(2);
    assert!(per_target_mana_cost(&ctx, &malformed).is_err());
    malformed = carrier.clone();
    malformed.handlers[0]["target_cost"]["cost"]["instance_id"] = json!("other:target-count-cost");
    assert!(per_target_mana_cost(&ctx, &malformed).is_err());
    let duplicate = base_program("costed", "Costed destruction.", Some("{G}"),
        vec![carrier.clone(), carrier, spell.clone()]);
    assert!(lower_spell_cost(&LoweringContext::new(&record, &duplicate, 6), &spell).is_err());
}

#[test]
fn lowers_kicker_and_multikicker() {
    let kicker_ab = AbilityIR {
        key: "oid:static:front:n1".to_string(),
        ability_id: "static:front:n1".to_string(),
        face_id: Some("front".to_string()),
        event: "cast.cost".to_string(),
        active_zone: "all".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![KICKER_CAPABILITY_ID.to_string()],
        handlers: vec![json!({
            "handler_id": KICKER_COST_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "kicker": {
                "schema_version": 1,
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": "Kicker {1}{R}",
                "cost_text": "{1}{R}",
                "mana_cost": mana_json(1, 0, 0, 0, 1, 0, 0)
            }
        })],
        ..AbilityIR::default()
    };
    let rec = base_record("oid", "Kicker {1}{R}", Some("{1}{R}"));
    let prog = base_program(
        "oid",
        "Kicker {1}{R}",
        Some("{1}{R}"),
        vec![kicker_ab.clone()],
    );
    let ctx = LoweringContext::new(&rec, &prog, 6);
    assert_eq!(
        ordinary_kicker(&ctx, &kicker_ab).unwrap(),
        Some(ManaCost {
            generic: 1,
            colored: [0, 0, 0, 1, 0, 0]
        })
    );

    let mk_ab = AbilityIR {
        key: "oid:static:front:n1".to_string(),
        ability_id: "static:front:n1".to_string(),
        face_id: Some("front".to_string()),
        event: "cast.cost".to_string(),
        active_zone: "all".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![MULTIKICKER_CAPABILITY.to_string()],
        handlers: vec![json!({
            "handler_id": MULTIKICKER_COST_HANDLER,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "multikicker": {
                "schema_version": 1,
                "instance_id": "mk:1",
                "requirements": mana_json(2, 0, 0, 0, 0, 0, 0)
            }
        })],
        ..AbilityIR::default()
    };
    let mk_prog = base_program("oid", "Multikicker {2}", Some("{G}"), vec![mk_ab.clone()]);
    let mk_ctx = LoweringContext::new(&rec, &mk_prog, 6);
    assert_eq!(
        repeatable_addon(&mk_ctx, &mk_ab).unwrap(),
        Some(RepeatableAddon {
            slot: CostSlotId(0),
            mana: ManaCost {
                generic: 2,
                colored: [0; 6]
            }
        })
    );
}

#[test]
fn lowers_replicate_fixed_mana_and_rejects_invalid_shapes() {
    let make_rep = |mana: Value, aura: Option<bool>| AbilityIR {
        key: "oid:static:front:n1".to_string(),
        ability_id: "static:front:n1".to_string(),
        face_id: Some("front".to_string()),
        event: "cast.cost".to_string(),
        active_zone: "all".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![REPLICATE_CAPABILITY.to_string()],
        handlers: vec![if let Some(a) = aura {
            json!({
                "handler_id": additional::REPLICATE_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "replicate": {
                    "schema_version": 1,
                    "instance_id": "front:replicate:line:1",
                    "requirements": mana,
                    "aura_spell": a
                }
            })
        } else {
            json!({
                "handler_id": additional::REPLICATE_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "replicate": {
                    "schema_version": 1,
                    "instance_id": "front:replicate:line:1",
                    "requirements": mana
                }
            })
        }],
        ..AbilityIR::default()
    };
    let resolve_ab = AbilityIR {
        key: "oid:spell:front".to_string(),
        ability_id: "spell:front".to_string(),
        face_id: Some("front".to_string()),
        event: "resolve".to_string(),
        active_zone: "stack".to_string(),
        trust_level: "trusted".to_string(),
        ..AbilityIR::default()
    };
    let rep_ab = make_rep(mana_json(0, 0, 1, 0, 0, 0, 0), None);
    let rec = base_record("oid", "Replicate {U}", Some("{1}{U}"));
    let prog = base_program(
        "oid",
        "Replicate {U}",
        Some("{1}{U}"),
        vec![resolve_ab.clone(), rep_ab.clone()],
    );

    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    assert_eq!(
        replicate_addon(&ctx_v6, &rep_ab).unwrap(),
        Some(RepeatableAddon {
            slot: CostSlotId(0),
            mana: ManaCost {
                generic: 0,
                colored: [0, 1, 0, 0, 0, 0],
            },
        })
    );
    let cost = lower_spell_cost(&ctx_v6, &resolve_ab)
        .unwrap()
        .expect("replicate should produce a CostSpec");
    assert_eq!(
        cost.addons,
        vec![RepeatableAddon {
            slot: CostSlotId(0),
            mana: ManaCost {
                generic: 0,
                colored: [0, 1, 0, 0, 0, 0],
            },
        }]
    );
    assert_eq!(
        cost.replicate,
        Some(ReplicateCostSpec {
            instance_id: "front:replicate:line:1".to_string(),
            slot: CostSlotId(0),
        })
    );

    // Schema v5 ignores/does not admit replicate.
    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
    assert_eq!(replicate_addon(&ctx_v5, &rep_ab).unwrap(), None);

    // aura_spell=true fails closed for now.
    let aura_ab = make_rep(mana_json(2, 0, 0, 0, 0, 0, 0), Some(true));
    assert!(replicate_addon(&ctx_v6, &aura_ab).is_err());

    // Zero mana cost fails closed.
    let zero_ab = make_rep(mana_json(0, 0, 0, 0, 0, 0, 0), None);
    assert!(replicate_addon(&ctx_v6, &zero_ab).is_err());

    // Duplicate replicate handlers fail closed.
    let dup_prog = base_program(
        "oid",
        "Replicate {U}",
        Some("{1}{U}"),
        vec![resolve_ab.clone(), rep_ab.clone(), rep_ab],
    );
    let dup_ctx = LoweringContext::new(&rec, &dup_prog, 6);
    assert!(lower_spell_cost(&dup_ctx, &resolve_ab).is_err());
}

#[test]
fn lowers_paid_entry_copy_offspring_and_squad_and_rejects_invalid() {
    let make_pc = |keyword: &str, mana: Value, exile_gy: Option<u16>| {
        let paid_copy = if let Some(count) = exile_gy {
            json!({
                "schema_version": 2,
                "instance_id": "front:n1",
                "keyword": keyword,
                "requirements": mana,
                "exile_graveyard_per_payment": count
            })
        } else {
            json!({
                "schema_version": 1,
                "instance_id": "front:n1",
                "keyword": keyword,
                "requirements": mana
            })
        };
        AbilityIR {
            key: "oid:static:front:n1".to_string(),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "cast.cost".to_string(),
            active_zone: "all".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![PAID_ENTRY_COPY_CAPABILITY.to_string()],
            handlers: vec![json!({
                "handler_id": crate::entry::paid_copy::PAID_ENTRY_COPY_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "paid_copy": paid_copy
            })],
            ..AbilityIR::default()
        }
    };
    let off_ab = make_pc("offspring", mana_json(1, 0, 0, 0, 1, 0, 0), None);
    let sqd_ab = make_pc("squad", mana_json(2, 0, 0, 0, 0, 0, 0), None);
    let rec = base_record("oid", "Offspring {1}{R}", Some("{1}{R}"));
    let prog = base_program("oid", "Offspring {1}{R}", Some("{1}{R}"), vec![off_ab.clone()]);
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let parsed_off = paid_entry_copy_binding(&ctx_v6, &off_ab)
        .unwrap()
        .expect("valid offspring");
    assert_eq!(parsed_off.spec.keyword, PaidEntryCopyKeyword::Offspring);
    assert_eq!(parsed_off.spec.instance_id, "front:n1");
    assert_eq!(parsed_off.spec.slot, CostSlotId(0));
    assert_eq!(
        parsed_off.addon,
        RepeatableAddon {
            slot: CostSlotId(0),
            mana: ManaCost {
                generic: 1,
                colored: [0, 0, 0, 1, 0, 0],
            },
        }
    );

    let parsed_sqd = paid_entry_copy_binding(&ctx_v6, &sqd_ab)
        .unwrap()
        .expect("valid squad");
    assert_eq!(parsed_sqd.spec.keyword, PaidEntryCopyKeyword::Squad);
    assert_eq!(parsed_sqd.addon.mana.generic, 2);

    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
    assert!(paid_entry_copy_binding(&ctx_v5, &off_ab).unwrap().is_none());

    let v2_ab = make_pc("squad", mana_json(0, 0, 0, 0, 0, 0, 0), Some(4));
    assert!(paid_entry_copy_binding(&ctx_v6, &v2_ab).is_err());

    let zero_ab = make_pc("offspring", mana_json(0, 0, 0, 0, 0, 0, 0), None);
    assert!(paid_entry_copy_binding(&ctx_v6, &zero_ab).is_err());
}

#[test]
fn damage_sacrifice_preserves_qualifier_and_rejects_multiple_cards() {
    let mut descriptor = json!({
        "schema_version":9, "count":1, "kind":"zone_change",
        "operation":"sacrifice_one", "choice_field":"sacrifice_cards",
        "predicate":{
            "zones":["battlefield"], "controller":"$actor", "owner":null,
            "known_to_actor":true, "token":null, "types_all":["creature"], "types_any":[],
            "colors_all":[], "colors_any":[], "excluded_types":[], "exclude_ref":null,
            "tapped":null, "subtypes_all":[], "supertypes_all":[], "keywords_all":[],
            "include_phased_out":false
        }
    });
    let read = |v: &Value| lower_sacrifice_cost(v.as_object().unwrap(), 6, true);
    let ObjectCost::Selected { term } = read(&descriptor).unwrap() else { panic!() };
    assert_eq!(term.predicate.unwrap().damage_history, Some(DamageHistoryFilter::DealtDamage));
    descriptor["count"] = json!(2);
    assert!(read(&descriptor).is_err());
}

#[test]
fn lowers_escape_and_object_additional_costs() {
    let line = "Escape—{2}{B}, Exile three other cards from your graveyard.";
    let escape_ab = AbilityIR {
        key: "oid:static:front:n1".to_string(),
        ability_id: "static:front:n1".to_string(),
        face_id: Some("front".to_string()),
        event: "cast.cost".to_string(),
        active_zone: "all".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![
            FIXED_CAST_LIFECYCLE_CAPABILITY_ID.to_string(),
            FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID.to_string(),
            EXILE_CAPABILITY.to_string(),
        ],
        handlers: vec![json!({
            "handler_id": FIXED_CAST_LIFECYCLE_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "lifecycle": {
                "schema_version": 3,
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": line,
                "kind": "escape",
                "cost_text": "{2}{B}",
                "mana_cost": mana_json(2, 0, 0, 1, 0, 0, 0),
                "counter_count": null,
                "exile_count": 3
            }
        })],
        provenance: json!({ "source_span": { "start": 0, "end": line.chars().count(), "line": 1 } }),
        ..AbilityIR::default()
    };
    let rec = base_record("oid", line, Some("{1}{B}"));
    let prog = base_program("oid", line, Some("{1}{B}"), vec![escape_ab.clone()]);
    let ctx = LoweringContext::new(&rec, &prog, 6);
    assert_eq!(
        lower_escape_lifecycle(&ctx, &escape_ab).unwrap(),
        Some((
            ManaCost {
                generic: 2,
                colored: [0, 0, 1, 0, 0, 0]
            },
            3
        ))
    );

    let exile_spell = AbilityIR {
        key: "oid:spell:front".to_string(),
        ability_id: "spell:front".to_string(),
        face_id: Some("front".to_string()),
        event: "resolve".to_string(),
        active_zone: "stack".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![EXILE_CAPABILITY.to_string()],
        cost_schema: Some(json!({
            "additional_costs": [{
                "schema_version": 1,
                "kind": "zone_change",
                "operation": "exile_one_from_graveyard",
                "count": 2,
                "choice_field": "exile_cards",
                "predicate": {
                    "zones": ["graveyard"],
                    "owner": "$actor",
                    "known_to_actor": true
                }
            }]
        })),
        ..AbilityIR::default()
    };
    let exile_prog = base_program("oid", "Exile", Some("{1}{B}"), vec![exile_spell.clone()]);
    let exile_ctx = LoweringContext::new(&rec, &exile_prog, 6);
    let spec = lower_spell_cost(&exile_ctx, &exile_spell).unwrap().unwrap();
    assert_eq!(
        spec.objects,
        vec![ObjectCost::Selected {
            term: SelectedCost {
                operation: SelectedOperation::Exile,
                access: PayerAccess::OwnGraveyard,
                source_relation: SourceRelation::Another,
                count: 2,
                predicate: None,
            }
        }]
    );

    let life_spell = AbilityIR {
        capability_dependencies: vec![LIFE_PAYMENT_CAPABILITY.to_string()],
        cost_schema: Some(json!({
            "additional_costs": [{
                "schema_version": 1,
                "kind": "fixed_life_payment",
                "amount": 2
            }]
        })),
        ..exile_spell.clone()
    };
    let life_spec = lower_spell_cost(&exile_ctx, &life_spell).unwrap().unwrap();
    assert_eq!(
        life_spec.objects,
        vec![ObjectCost::LifePayment { amount: 2 }]
    );

    let zero_life_spell = AbilityIR {
        cost_schema: Some(json!({
            "additional_costs": [{
                "schema_version": 1,
                "kind": "fixed_life_payment",
                "amount": 0
            }]
        })),
        ..life_spell.clone()
    };
    assert!(lower_spell_cost(&exile_ctx, &zero_life_spell).is_err());

    let fixed_tap_spell = AbilityIR {
        capability_dependencies: vec![
            TAP_CAPABILITY.to_string(),
            COLOR_TAP_CAPABILITY.to_string(),
        ],
        cost_schema: Some(json!({
            "additional_costs": [{
                "schema_version": 5,
                "kind": "fixed_tap",
                "count": 2,
                "permanent_types": ["creature"],
                "colors_all": ["W"]
            }]
        })),
        ..exile_spell.clone()
    };
    let tap_spec = lower_spell_cost(&exile_ctx, &fixed_tap_spell)
        .unwrap()
        .unwrap();
    assert_eq!(tap_spec.objects.len(), 1);
    assert!(matches!(
        &tap_spec.objects[0],
        ObjectCost::Selected { term }
            if term.operation == SelectedOperation::Tap
                && term.count == 2
                && term.predicate.as_ref().is_some_and(|p| p.colors_all == [ManaColor::White])
    ));

    let combo_spell = AbilityIR {
        capability_dependencies: vec![
            EXILE_CAPABILITY.to_string(),
            LIFE_PAYMENT_CAPABILITY.to_string(),
        ],
        cost_schema: Some(json!({
            "additional_costs": [
                {
                    "schema_version": 1,
                    "kind": "zone_change",
                    "operation": "exile_one_from_graveyard",
                    "count": 2,
                    "choice_field": "exile_cards",
                    "predicate": {
                        "zones": ["graveyard"],
                        "owner": "$actor",
                        "known_to_actor": true
                    }
                },
                {
                    "schema_version": 1,
                    "kind": "fixed_life_payment",
                    "amount": 3
                }
            ]
        })),
        ..exile_spell.clone()
    };
    let combo_spec = lower_spell_cost(&exile_ctx, &combo_spell).unwrap().unwrap();
    assert_eq!(combo_spec.objects.len(), 2);
    assert_eq!(combo_spec.objects[1], ObjectCost::LifePayment { amount: 3 });

    let counter_spell = AbilityIR {
        cost_schema: Some(json!({
            "additional_costs": [{ "schema_version": 1, "kind": "counter_placement" }]
        })),
        ..exile_spell
    };
    assert!(
        lower_spell_cost(&exile_ctx, &counter_spell)
            .unwrap_err()
            .message
            .contains("CounterPlacement")
    );
}

#[test]
fn announced_x_life_lowers_on_v6_and_rejects_v5_and_bad_parameter() {
    let line = "As an additional cost to cast this spell, pay X life.";
    let spell = AbilityIR {
        key: "toxic:spell:front".to_string(),
        ability_id: "spell:front".to_string(),
        face_id: Some("front".to_string()),
        event: "resolve".to_string(),
        active_zone: "stack".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![ANNOUNCED_X_LIFE_CAPABILITY.to_string()],
        cost_schema: Some(json!({
            "additional_costs": [{
                "kind": "announced_x_life",
                "parameter": "x",
                "schema_version": 1
            }]
        })),
        ..AbilityIR::default()
    };
    let rec = base_record("toxic", line, Some("{2}{B}"));
    let prog = base_program("toxic", line, Some("{2}{B}"), vec![spell.clone()]);

    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let spec = lower_spell_cost(&ctx_v6, &spell).unwrap().unwrap();
    assert_eq!(spec.objects, vec![ObjectCost::AnnouncedXLife]);
    assert_eq!(spec.x_units, 0);
    assert!(spec.has_announced_x_life());

    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
    assert!(lower_spell_cost(&ctx_v5, &spell).is_err());

    let bad_param_spell = AbilityIR {
        cost_schema: Some(json!({
            "additional_costs": [{
                "kind": "announced_x_life",
                "parameter": "y",
                "schema_version": 1
            }]
        })),
        ..spell
    };
    assert!(lower_spell_cost(&ctx_v6, &bad_param_spell).is_err());
}

#[test]
fn lowers_zone_change_sacrifice_one_v1_and_rejects_adjacent_versions() {
    let rec = base_record(
        "oid",
        "Sacrifice two creatures. Draw three cards.",
        Some("{1}{B}"),
    );
    let sac_spell = AbilityIR {
        key: "oid:spell:front".to_string(),
        ability_id: "spell:front".to_string(),
        face_id: Some("front".to_string()),
        event: "resolve".to_string(),
        active_zone: "stack".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![SACRIFICE_CAPABILITY.to_string()],
        cost_schema: Some(json!({
            "additional_costs": [{
                "schema_version": 1,
                "kind": "zone_change",
                "operation": "sacrifice_one",
                "count": 2,
                "choice_field": "sacrifice_cards",
                "predicate": {
                    "zones": ["battlefield"],
                    "controller": "$actor",
                    "known_to_actor": true,
                    "types_all": ["creature"]
                }
            }]
        })),
        ..AbilityIR::default()
    };
    let prog = base_program(
        "oid",
        "Sacrifice two creatures. Draw three cards.",
        Some("{1}{B}"),
        vec![sac_spell.clone()],
    );
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let spec = lower_spell_cost(&ctx, &sac_spell).unwrap().unwrap();
    assert_eq!(spec.objects.len(), 1);
    assert!(matches!(
        &spec.objects[0],
        ObjectCost::Selected { term }
            if term.operation == SelectedOperation::Sacrifice
                && term.access == PayerAccess::ControlledBattlefield
                && term.source_relation == SourceRelation::Eligible
                && term.count == 2
                && term.predicate.as_ref().is_some_and(|p| p.types_all == [CardType::Creature])
    ));

    // Reject dynamic X sacrifice (v3 with count_parameter)
    let dynamic_x_sac = AbilityIR {
        cost_schema: Some(json!({
            "additional_costs": [{
                "schema_version": 3,
                "kind": "zone_change",
                "operation": "sacrifice_one",
                "count_parameter": "x",
                "choice_field": "sacrifice_cards",
                "predicate": {
                    "zones": ["battlefield"],
                    "controller": "$actor",
                    "known_to_actor": true,
                    "types_all": ["creature"]
                }
            }]
        })),
        ..sac_spell.clone()
    };
    assert!(lower_spell_cost(&ctx, &dynamic_x_sac).is_err());

    // Reject damage-dealt-this-turn sacrifice (v9)
    let damage_dealt_sac = AbilityIR {
        cost_schema: Some(json!({
            "additional_costs": [{
                "schema_version": 9,
                "kind": "zone_change",
                "operation": "sacrifice_one",
                "count": 1,
                "choice_field": "sacrifice_cards",
                "predicate": {
                    "zones": ["battlefield"],
                    "controller": "$actor",
                    "known_to_actor": true,
                    "types_all": ["creature"]
                }
            }]
        })),
        ..sac_spell
    };
    assert!(lower_spell_cost(&ctx, &damage_dealt_sac).is_err());
}

#[test]
fn lowers_extended_mana_costs_and_requires_a_closed_mixed_x_amount() {
    let hybrid_spell = AbilityIR {
        key: "oid:spell:front".to_string(),
        ability_id: "spell:front".to_string(),
        face_id: Some("front".to_string()),
        event: "resolve".to_string(),
        active_zone: "stack".to_string(),
        trust_level: "trusted".to_string(),
        ..AbilityIR::default()
    };
    let rec = base_record("oid", "Hybrid test", Some("{1}{G/W}{U/P}{S}"));
    let prog = base_program(
        "oid",
        "Hybrid test",
        Some("{1}{G/W}{U/P}{S}"),
        vec![hybrid_spell.clone()],
    );
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let spec = lower_spell_cost(&ctx, &hybrid_spell).unwrap().unwrap();
    let ext = spec.extended_mana.expect("expected extended_mana");
    assert_eq!(ext.symbols.len(), 3);
    assert!(ext.has_hybrid());
    assert!(ext.has_phyrexian());
    assert!(ext.has_snow());

    let mixed_rec = base_record("oid", "Mixed X", Some("{X}{G/W}"));
    let mixed_prog = base_program(
        "oid",
        "Mixed X",
        Some("{X}{G/W}"),
        vec![hybrid_spell.clone()],
    );
    let mixed_ctx = LoweringContext::new(&mixed_rec, &mixed_prog, 6);
    assert!(
        lower_spell_cost(&mixed_ctx, &hybrid_spell)
            .unwrap_err()
            .message
            .contains("closed native amount")
    );
    let mut priced = hybrid_spell;
    priced.destination = Some("graveyard".into());
    priced.capability_dependencies.push(DECLARED_AMOUNT_CAPABILITY.into());
    priced.effects = vec![json!({"op":"damage_fixed_set","source":"$source",
        "amount":{"kind":"cast_x_effect_amount","coefficient":1,"schema_version":1},
        "groups":[{"kind":"players","relation":"opponents"}]
    })];
    let cost = lower_spell_cost(&mixed_ctx, &priced).unwrap().unwrap();
    assert_eq!(cost.x_units, 1);
    assert!(matches!(cost.extended_mana, Some(ExtendedManaCost { x_count: 0, symbols })
        if symbols.len() == 1));
}

#[test]
fn lowers_fixed_query_modifiers_and_rejects_unrepresented_floors_and_colors() {
    let rec = base_record("oid", "Spells cost {1} less.", Some("{2}"));
    let prog = base_program("oid", "Spells cost {1} less.", Some("{2}"), vec![]);
    let ctx = LoweringContext::new(&rec, &prog, 6);

    let v3_ab = AbilityIR {
        key: "oid:static:front:n1".to_string(),
        ability_id: "static:front:n1".to_string(),
        face_id: Some("front".to_string()),
        event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
        active_zone: "battlefield".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string()],
        handlers: vec![json!({
            "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": 3,
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "modifier": {
                "schema_version": 2,
                "affected_controller": "source_controller",
                "ordinal": "any",
                "turn_relation": "any",
                "cast_origin_zones": [],
                "excluded_cast_origin_zones": [],
                "minimum_mana_value": 4,
                "predicates_any": [{ "types_all": ["creature"] }],
                "mana_adjustment": [["GENERIC", -2]]
            }
        })],
        ..AbilityIR::default()
    };
    let Some(AbilityKind::CastCost { modifier }) = lower_cost_modifier(&ctx, &v3_ab).unwrap()
    else {
        panic!("expected CastCost modifier");
    };
    assert_eq!(modifier.generic_reduction, 2);
    assert_eq!(
        modifier.predicate.mana_value,
        Some(ManaValueFilter::AtLeast(4))
    );

    let colored_ab = AbilityIR {
        handlers: vec![json!({
            "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": 3,
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "modifier": {
                "schema_version": 2,
                "affected_controller": "source_controller",
                "ordinal": "any",
                "turn_relation": "any",
                "cast_origin_zones": [],
                "excluded_cast_origin_zones": [],
                "predicates_any": [{ "types_all": ["creature"] }],
                "mana_adjustment": [["G", -1]]
            }
        })],
        ..v3_ab.clone()
    };
    assert!(
        lower_cost_modifier(&ctx, &colored_ab)
            .unwrap_err()
            .message
            .contains("color-specific")
    );

    let floor_ab = AbilityIR {
        capability_dependencies: vec![SPELL_MANA_FLOOR_CAPABILITY.to_string()],
        handlers: vec![json!({
            "handler_id": SPELL_MANA_FLOOR_HANDLER_ID,
            "schema_version": 1,
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "requires_complete_card_program": true,
            "floor": { "schema_version": 1, "minimum_mana": 3 }
        })],
        ..v3_ab.clone()
    };
    assert!(
        lower_cost_modifier(&ctx, &floor_ab)
            .unwrap_err()
            .message
            .contains("floor")
    );

    let cond_ab = AbilityIR {
        capability_dependencies: vec![
            FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string(),
            FIXED_PUBLIC_STATE_CAPABILITY.to_string(),
        ],
        handlers: vec![json!({
            "handler_id": CONDITIONAL_SPELL_COST_HANDLER_ID,
            "schema_version": 4,
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "modifier": {},
            "source_condition": {}
        })],
        ..v3_ab.clone()
    };
    assert!(lower_cost_modifier(&ctx, &cond_ab).is_err());

    let chosen_ab = AbilityIR {
        capability_dependencies: vec!["casting.cost.modifier.chosen_creature_type".into()],
        handlers: vec![json!({
            "handler_id": CHOSEN_TYPE_CAST_COST_HANDLER_ID,
            "schema_version": 1,
            "event": FIXED_SPELL_COST_REDUCTION_EVENT
        })],
        ..v3_ab
    };
    assert!(
        lower_cost_modifier(&ctx, &chosen_ab)
            .unwrap_err()
            .message
            .contains("invalid chosen creature-type cost carrier")
    );
}

#[test]
fn lowers_object_mana_adjustment_with_minimum_spell_power_and_rejects_adjacent() {
    let rec = base_record(
        "oid",
        "Creature spells you cast with power 4 or greater cost {2} less to cast.",
        Some("{3}{G}"),
    );
    let prog = base_program(
        "oid",
        "Creature spells you cast with power 4 or greater cost {2} less to cast.",
        Some("{3}{G}"),
        vec![],
    );
    let ctx = LoweringContext::new(&rec, &prog, 6);

    let base_ab = AbilityIR {
        key: "oid:static:front:n1".to_string(),
        ability_id: "static:front:n1".to_string(),
        face_id: Some("front".to_string()),
        event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
        active_zone: "battlefield".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![
            FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string(),
            MINIMUM_SPELL_POWER_CAPABILITY.to_string(),
        ],
        handlers: vec![json!({
            "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": 3,
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "modifier": {
                "schema_version": 4,
                "affected_controller": "source_controller",
                "ordinal": "any",
                "turn_relation": "any",
                "cast_origin_zones": [],
                "excluded_cast_origin_zones": [],
                "minimum_mana_value": null,
                "maximum_mana_value": null,
                "minimum_spell_power": 4,
                "multiplier": null,
                "predicates_any": [{
                    "colors_all": [],
                    "colors_any": [],
                    "controller": null,
                    "exclude_ref": null,
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "known_to_actor": null,
                    "owner": null,
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": ["creature"],
                    "types_any": [],
                    "zones": []
                }],
                "mana_adjustment": { "GENERIC": -2 }
            }
        })],
        ..AbilityIR::default()
    };

    let Some(AbilityKind::CastCost { modifier }) = lower_cost_modifier(&ctx, &base_ab).unwrap()
    else {
        panic!("expected CastCost modifier");
    };
    assert_eq!(modifier.generic_reduction, 2);
    assert_eq!(modifier.predicate.power, Some(PowerBound::AtLeast(4)));
    assert_eq!(modifier.predicate.types_all, vec![CardType::Creature]);

    let multi_ab = AbilityIR {
        handlers: vec![json!({
            "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": 3,
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "modifier": {
                "schema_version": 4,
                "affected_controller": "source_controller",
                "ordinal": "any",
                "turn_relation": "any",
                "cast_origin_zones": [],
                "excluded_cast_origin_zones": [],
                "minimum_spell_power": 4,
                "predicates_any": [{ "types_all": ["creature"] }],
                "mana_adjustment": { "GENERIC": -2, "G": -1 }
            }
        })],
        ..base_ab.clone()
    };
    assert!(lower_cost_modifier(&ctx, &multi_ab).is_err());

    let colored_obj_ab = AbilityIR {
        handlers: vec![json!({
            "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": 3,
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "modifier": {
                "schema_version": 4,
                "affected_controller": "source_controller",
                "ordinal": "any",
                "turn_relation": "any",
                "cast_origin_zones": [],
                "excluded_cast_origin_zones": [],
                "minimum_spell_power": 4,
                "predicates_any": [{ "types_all": ["creature"] }],
                "mana_adjustment": { "G": -1 }
            }
        })],
        ..base_ab.clone()
    };
    assert!(
        lower_cost_modifier(&ctx, &colored_obj_ab)
            .unwrap_err()
            .message
            .contains("color-specific")
    );

    let zero_obj_ab = AbilityIR {
        handlers: vec![json!({
            "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": 3,
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "modifier": {
                "schema_version": 4,
                "affected_controller": "source_controller",
                "ordinal": "any",
                "turn_relation": "any",
                "cast_origin_zones": [],
                "excluded_cast_origin_zones": [],
                "minimum_spell_power": 4,
                "predicates_any": [{ "types_all": ["creature"] }],
                "mana_adjustment": { "GENERIC": 0 }
            }
        })],
        ..base_ab
    };
    assert!(lower_cost_modifier(&ctx, &zero_obj_ab).is_err());
}

#[test]
fn lowers_public_count_reduction_with_token_qualifier_on_v6_and_rejects_v5() {
    let rec = base_record(
        "oid",
        "This spell costs {1} less to cast for each token you control.",
        Some("{4}{G}"),
    );
    let prog = base_program(
        "oid",
        "This spell costs {1} less to cast for each token you control.",
        Some("{4}{G}"),
        vec![],
    );
    let ab = AbilityIR {
        key: "oid:static:front:n1".to_string(),
        ability_id: "static:front:n1".to_string(),
        face_id: Some("front".to_string()),
        event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
        active_zone: "all".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string()],
        handlers: vec![json!({
            "handler_id": SELF_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": 1,
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "reduction": {
                "schema_version": 1,
                "terms": [{
                    "schema_version": 1,
                    "reduction": { "GENERIC": 1 },
                    "metric": {
                        "color": null,
                        "kind": "object_count",
                        "maximum": null,
                        "minimum": null,
                        "queries": [{
                            "query": {
                                "token": true,
                                "types_all": ["creature"]
                            },
                            "schema_version": 1,
                            "scope": "controller_zone"
                        }],
                        "require_all": false,
                        "schema_version": 1,
                        "turn_fact": null
                    }
                }]
            }
        })],
        ..AbilityIR::default()
    };

    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let Some(AbilityKind::CastCost { modifier }) = lower_cost_modifier(&ctx_v6, &ab).unwrap()
    else {
        panic!("expected CastCost modifier");
    };
    let qty = modifier.quantity.expect("expected count quantity");
    assert_eq!(qty.predicate.token, Some(true));
    assert_eq!(qty.predicate.types_all, vec![CardType::Creature]);

    // `token` predicate qualifier is admitted on v5+ and rejected on v4.
    let ctx_v4 = LoweringContext::new(&rec, &prog, 4);
    assert!(lower_cost_modifier(&ctx_v4, &ab).is_err());
}

#[test]
fn lowers_multi_x_and_permanent_spell_x_on_v6_and_rejects_adjacent() {
    // Multi-X spell (e.g. Empty the Pits: {X}{X}{B}{B}{B}{B})
    let multi_x_spell = AbilityIR {
        key: "oid:spell:front".to_string(),
        ability_id: "spell:front".to_string(),
        face_id: Some("front".to_string()),
        event: "resolve".to_string(),
        active_zone: "stack".to_string(),
        destination: Some("graveyard".to_string()),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![DECLARED_AMOUNT_CAPABILITY.to_string()],
        ..AbilityIR::default()
    };
    let multi_rec = base_record("oid", "Create X 2/2 tokens.", Some("{X}{X}{B}{B}{B}{B}"));
    let multi_prog = base_program(
        "oid",
        "Create X 2/2 tokens.",
        Some("{X}{X}{B}{B}{B}{B}"),
        vec![multi_x_spell.clone()],
    );
    let spec = lower_spell_cost(
        &LoweringContext::new(&multi_rec, &multi_prog, 6),
        &multi_x_spell,
    )
    .unwrap()
    .expect("expected CostSpec");
    assert_eq!(spec.x_units, 2);
    assert!(spec.extended_mana.is_none());

    // Reject multi-X on schema v5
    assert!(
        lower_spell_cost(
            &LoweringContext::new(&multi_rec, &multi_prog, 5),
            &multi_x_spell
        )
        .is_err()
    );

    // Permanent spell X cost binding without declared_effect_amount (e.g. Ivy Elemental)
    let perm_x_spell = AbilityIR {
        key: "oid:spell:front".to_string(),
        ability_id: "spell:front".to_string(),
        face_id: Some("front".to_string()),
        event: "resolve".to_string(),
        active_zone: "stack".to_string(),
        destination: Some("battlefield".to_string()),
        trust_level: "trusted".to_string(),
        ..AbilityIR::default()
    };
    let perm_rec = base_record("oid", "Enters with X +1/+1 counters.", Some("{X}{G}"));
    let perm_prog = base_program(
        "oid",
        "Enters with X +1/+1 counters.",
        Some("{X}{G}"),
        vec![perm_x_spell.clone()],
    );
    let perm_spec = lower_spell_cost(
        &LoweringContext::new(&perm_rec, &perm_prog, 6),
        &perm_x_spell,
    )
    .unwrap()
    .expect("expected CostSpec");
    assert_eq!(perm_spec.x_units, 1);

    // Reject permanent X without declared_effect_amount on schema v5
    assert!(
        lower_spell_cost(
            &LoweringContext::new(&perm_rec, &perm_prog, 5),
            &perm_x_spell
        )
        .is_err()
    );

    // Reject instant/sorcery X without declared_effect_amount even on schema v6
    let non_perm_no_cap = AbilityIR {
        destination: Some("graveyard".to_string()),
        ..perm_x_spell
    };
    let non_perm_rec = base_record("oid", "Draw X cards.", Some("{X}{U}"));
    let non_perm_prog = base_program(
        "oid",
        "Draw X cards.",
        Some("{X}{U}"),
        vec![non_perm_no_cap.clone()],
    );
    assert!(
        lower_spell_cost(
            &LoweringContext::new(&non_perm_rec, &non_perm_prog, 6),
            &non_perm_no_cap,
        )
        .is_err()
    );
}

#[test]
fn lowers_exile_from_hand_and_exile_from_battlefield() {
    let rec = base_record("oid", "Exile a card from your hand.", Some("{1}{U}"));
    let exile_hand_spell = AbilityIR {
        key: "oid:spell:front".to_string(),
        ability_id: "spell:front".to_string(),
        face_id: Some("front".to_string()),
        event: "resolve".to_string(),
        active_zone: "stack".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![EXILE_CAPABILITY.to_string()],
        cost_schema: Some(json!({
            "additional_costs": [{
                "schema_version": 1,
                "kind": "zone_change",
                "operation": "exile_one_from_hand",
                "count": 1,
                "choice_field": "exile_cards",
                "predicate": {
                    "zones": ["hand"],
                    "owner": "$actor",
                    "known_to_actor": true
                }
            }]
        })),
        ..AbilityIR::default()
    };
    let prog = base_program(
        "oid",
        "Exile a card from your hand.",
        Some("{1}{U}"),
        vec![exile_hand_spell.clone()],
    );
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let spec = lower_spell_cost(&ctx, &exile_hand_spell)
        .unwrap()
        .expect("expected CostSpec");
    assert_eq!(
        spec.objects,
        vec![ObjectCost::Selected {
            term: SelectedCost {
                operation: SelectedOperation::Exile,
                access: PayerAccess::OwnHand,
                source_relation: SourceRelation::Another,
                count: 1,
                predicate: None,
            }
        }]
    );

    let exile_bf_spell = AbilityIR {
        cost_schema: Some(json!({
            "additional_costs": [{
                "schema_version": 1,
                "kind": "zone_change",
                "operation": "exile_one_from_battlefield",
                "count": 1,
                "choice_field": "exile_cards",
                "predicate": {
                    "zones": ["battlefield"],
                    "controller": "$actor",
                    "known_to_actor": true,
                    "types_all": ["creature"]
                }
            }]
        })),
        ..exile_hand_spell.clone()
    };
    let bf_spec = lower_spell_cost(&ctx, &exile_bf_spell)
        .unwrap()
        .expect("expected CostSpec");
    assert_eq!(bf_spec.objects.len(), 1);
    assert!(matches!(
        &bf_spec.objects[0],
        ObjectCost::Selected { term }
            if term.operation == SelectedOperation::Exile
                && term.access == PayerAccess::ControlledBattlefield
                && term.source_relation == SourceRelation::Eligible
                && term.count == 1
                && term.predicate.as_ref().is_some_and(|p| p.types_all == [CardType::Creature])
    ));

    // Reject exile from battlefield without controller: "$actor" or on schema v5
    let bad_exile_bf = AbilityIR {
        cost_schema: Some(json!({
            "additional_costs": [{
                "schema_version": 1,
                "kind": "zone_change",
                "operation": "exile_one_from_battlefield",
                "count": 1,
                "choice_field": "exile_cards",
                "predicate": {
                    "zones": ["battlefield"],
                    "owner": "$actor",
                    "known_to_actor": true
                }
            }]
        })),
        ..exile_hand_spell
    };
    assert!(lower_spell_cost(&ctx, &bad_exile_bf).is_err());
    assert!(lower_spell_cost(&LoweringContext::new(&rec, &prog, 5), &exile_bf_spell).is_err());
}

#[test]
fn lowers_return_one_to_owner_hand_and_rejects_invalid() {
    let rec = base_record(
        "oid",
        "As an additional cost to cast this spell, return a land you control to its owner's hand.",
        Some("{U}{U}"),
    );
    let bounce_spell = AbilityIR {
        key: "oid:spell:front".to_string(),
        ability_id: "spell:front".to_string(),
        face_id: Some("front".to_string()),
        event: "resolve".to_string(),
        active_zone: "stack".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![RETURN_TO_OWNER_HAND_CAPABILITY.to_string()],
        cost_schema: Some(json!({
            "additional_costs": [{
                "schema_version": 1,
                "kind": "zone_change",
                "operation": "return_one_to_owner_hand",
                "count": 1,
                "choice_field": "return_cards",
                "predicate": {
                    "zones": ["battlefield"],
                    "controller": "$actor",
                    "known_to_actor": true,
                    "types_all": ["land"]
                }
            }]
        })),
        ..AbilityIR::default()
    };
    let prog = base_program(
        "oid",
        &rec.oracle_text,
        Some("{U}{U}"),
        vec![bounce_spell.clone()],
    );
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let spec = lower_spell_cost(&ctx, &bounce_spell)
        .unwrap()
        .expect("expected CostSpec");
    assert_eq!(spec.objects.len(), 1);
    assert!(matches!(
        &spec.objects[0],
        ObjectCost::Selected { term }
            if term.operation == SelectedOperation::ReturnToOwnerHand
                && term.access == PayerAccess::ControlledBattlefield
                && term.source_relation == SourceRelation::Eligible
                && term.count == 1
                && term.predicate.as_ref().is_some_and(|p| p.types_all == [CardType::Land])
    ));

    let no_cap = AbilityIR {
        capability_dependencies: Vec::new(),
        ..bounce_spell.clone()
    };
    assert!(lower_spell_cost(&ctx, &no_cap).is_err());
    assert!(lower_spell_cost(&LoweringContext::new(&rec, &prog, 5), &bounce_spell).is_err());

    let wrong_choice = AbilityIR {
        cost_schema: Some(json!({
            "additional_costs": [{
                "schema_version": 1,
                "kind": "zone_change",
                "operation": "return_one_to_owner_hand",
                "count": 1,
                "choice_field": "exile_cards",
                "predicate": {
                    "zones": ["battlefield"],
                    "controller": "$actor",
                    "known_to_actor": true
                }
            }]
        })),
        ..bounce_spell
    };
    assert!(lower_spell_cost(&ctx, &wrong_choice).is_err());
}

#[test]
fn lowers_self_public_opponents_scope_power_filter_and_v2_state_predicates() {
    let rec = base_record("oid", "Self reduction test", Some("{6}{G}"));
    let prog = base_program("oid", "Self reduction test", Some("{6}{G}"), vec![]);
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);

    let make_ab = |metric: Value| AbilityIR {
        key: "oid:static:front:n1".to_string(),
        ability_id: "static:front:n1".to_string(),
        face_id: Some("front".to_string()),
        event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
        active_zone: "all".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string()],
        handlers: vec![json!({
            "handler_id": SELF_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": 1,
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "reduction": {
                "schema_version": 1,
                "terms": [{
                    "schema_version": 1,
                    "reduction": { "GENERIC": 1 },
                    "metric": metric
                }]
            }
        })],
        ..AbilityIR::default()
    };

    // Primeval Protector: opponents_combined scope
    let opp_ab = make_ab(json!({
        "color": null,
        "kind": "object_count",
        "maximum": null,
        "minimum": null,
        "queries": [{
            "query": { "types_all": ["creature"], "zones": ["battlefield"] },
            "schema_version": 1,
            "scope": "opponents_combined"
        }],
        "require_all": false,
        "schema_version": 1,
        "turn_fact": null
    }));
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &opp_ab).unwrap()
    else {
        panic!("expected CastCost modifier");
    };
    assert_eq!(
        modifier.quantity.unwrap().predicate.controller,
        ControllerRelation::Opponent
    );
    assert!(lower_cost_modifier(&ctx_v5, &opp_ab).is_err());

    // Spectral Denial: numeric_characteristic power >= 4
    let power_ab = make_ab(json!({
        "color": null,
        "kind": "object_count",
        "maximum": null,
        "minimum": null,
        "queries": [{
            "query": {
                "types_all": ["creature"],
                "zones": ["battlefield"],
                "numeric_characteristic": {
                    "characteristic": "power",
                    "comparison": "at_least",
                    "value": 4
                }
            },
            "schema_version": 1,
            "scope": "controller_zone"
        }],
        "require_all": false,
        "schema_version": 1,
        "turn_fact": null
    }));
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &power_ab).unwrap()
    else {
        panic!("expected CastCost modifier");
    };
    assert_eq!(
        modifier.quantity.unwrap().predicate.power,
        Some(PowerBound::AtLeast(4))
    );
    assert!(lower_cost_modifier(&ctx_v5, &power_ab).is_err());

    // Hamza: schema_version 2 object_count with +1/+1 counter state_predicate
    let counter_ab = make_ab(json!({
        "color": null,
        "counter_name": null,
        "kind": "object_count",
        "maximum": null,
        "minimum": null,
        "queries": [{
            "query": {
                "types_all": ["creature"],
                "zones": ["battlefield"],
                "state_predicate": {
                    "counter_name": "+1/+1",
                    "entered_this_turn": false,
                    "minimum_counter_count": 1,
                    "tapped": null
                }
            },
            "schema_version": 1,
            "scope": "controller_zone"
        }],
        "require_all": false,
        "schema_version": 2,
        "turn_fact": null
    }));
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &counter_ab).unwrap()
    else {
        panic!("expected CastCost modifier");
    };
    assert!(
        modifier
            .quantity
            .unwrap()
            .predicate
            .state_predicate
            .and_then(|s| s.counter_minimum)
            .is_some_and(|c| c.counter_name == "+1/+1" && c.minimum == 1)
    );
    assert!(lower_cost_modifier(&ctx_v5, &counter_ab).is_err());

    // Embercleave: schema_version 2 object_count with attacking: true
    let attacking_ab = make_ab(json!({
        "color": null,
        "counter_name": null,
        "kind": "object_count",
        "maximum": null,
        "minimum": null,
        "queries": [{
            "query": {
                "types_all": ["creature"],
                "zones": ["battlefield"],
                "state_predicate": {
                    "attacking": true,
                    "blocking": null,
                    "modified": null,
                    "monstrous": null
                }
            },
            "schema_version": 1,
            "scope": "controller_zone"
        }],
        "require_all": false,
        "schema_version": 2,
        "turn_fact": null
    }));
    assert!(
        lower_cost_modifier(&ctx_v6, &attacking_ab)
            .unwrap()
            .is_some()
    );

    // Walking Skyscraper: modified: true is now supported in predicates.rs
    let modified_ab = make_ab(json!({
        "color": null,
        "counter_name": null,
        "kind": "object_count",
        "maximum": null,
        "minimum": null,
        "queries": [{
            "query": {
                "types_all": ["creature"],
                "zones": ["battlefield"],
                "state_predicate": { "modified": true }
            },
            "schema_version": 1,
            "scope": "controller_zone"
        }],
        "require_all": false,
        "schema_version": 2,
        "turn_fact": null
    }));
    let Some(AbilityKind::CastCost { modifier: modified_mod }) =
        lower_cost_modifier(&ctx_v6, &modified_ab).unwrap()
    else {
        panic!("expected CastCost modifier for modified: true");
    };
    assert_eq!(
        modified_mod
            .quantity
            .and_then(|q| q.predicate.state_predicate)
            .and_then(|sp| sp.modified),
        Some(true)
    );
}

#[test]
fn lowers_fixed_query_predicates_any_union_on_v6_and_rejects_v5() {
    let rec = base_record(
        "oid",
        "Historic spells you cast cost {1} less.",
        Some("{4}"),
    );
    let prog = base_program("oid", &rec.oracle_text, Some("{4}"), vec![]);
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);

    let union_ab = AbilityIR {
        key: "oid:static:front:n1".to_string(),
        ability_id: "static:front:n1".to_string(),
        face_id: Some("front".to_string()),
        event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
        active_zone: "battlefield".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string()],
        handlers: vec![json!({
            "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": 3,
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "modifier": {
                "schema_version": 2,
                "affected_controller": "source_controller",
                "ordinal": "any",
                "turn_relation": "any",
                "cast_origin_zones": [],
                "excluded_cast_origin_zones": [],
                "predicates_any": [
                    { "types_all": ["artifact"], "zones": [] },
                    { "supertypes_all": ["legendary"], "zones": [] },
                    { "subtypes_all": ["saga"], "zones": [] }
                ],
                "mana_adjustment": { "GENERIC": -1 }
            }
        })],
        ..AbilityIR::default()
    };
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &union_ab).unwrap()
    else {
        panic!("expected CastCost modifier");
    };
    assert_eq!(modifier.generic_reduction, 1);
    assert_eq!(modifier.predicate.zones, vec![Zone::Stack]);
    assert_eq!(modifier.predicate.any_of.len(), 3);
    assert_eq!(
        modifier.predicate.any_of[0].types_all,
        vec![CardType::Artifact]
    );
    assert_eq!(modifier.predicate.any_of[1].legendary, Some(true));
    assert_eq!(modifier.predicate.any_of[2].subtypes_all, vec!["saga"]);

    assert!(lower_cost_modifier(&ctx_v5, &union_ab).is_err());

    // Reject > MAX_ANY_OF_BRANCHES
    let too_many: Vec<Value> = (0..=MAX_ANY_OF_BRANCHES)
        .map(|_| json!({ "types_all": ["artifact"], "zones": [] }))
        .collect();
    let over_ab = AbilityIR {
        handlers: vec![json!({
            "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": 3,
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "modifier": {
                "schema_version": 2,
                "affected_controller": "source_controller",
                "ordinal": "any",
                "turn_relation": "any",
                "cast_origin_zones": [],
                "excluded_cast_origin_zones": [],
                "predicates_any": too_many,
                "mana_adjustment": { "GENERIC": -1 }
            }
        })],
        ..union_ab
    };
    assert!(lower_cost_modifier(&ctx_v6, &over_ab).is_err());
}

#[test]
fn lowers_tax_and_symmetrical_cast_cost_modifiers() {
    let rec = base_record("oid", "Spells cost {1} more to cast.", Some("{2}"));
    let prog = base_program("oid", "Spells cost {1} more to cast.", Some("{2}"), vec![]);
    let ctx = LoweringContext::new(&rec, &prog, 6);

    let base_ab = AbilityIR {
        key: "oid:static:front:n1".to_string(),
        ability_id: "static:front:n1".to_string(),
        face_id: Some("front".to_string()),
        event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
        active_zone: "battlefield".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string()],
        handlers: vec![json!({
            "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": 3,
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "modifier": {
                "schema_version": 2,
                "affected_controller": "all_players",
                "ordinal": "any",
                "turn_relation": "any",
                "cast_origin_zones": [],
                "excluded_cast_origin_zones": [],
                "predicates_any": [{ "types_all": [] }],
                "mana_adjustment": { "GENERIC": 1 }
            }
        })],
        ..AbilityIR::default()
    };
    let Some(AbilityKind::CastCost { modifier }) = lower_cost_modifier(&ctx, &base_ab).unwrap()
    else {
        panic!("expected CastCost modifier");
    };
    assert_eq!(
        modifier.affected_controller,
        AffectedSpellController::AllPlayers
    );
    assert_eq!(modifier.generic_increase, 1);
    assert_eq!(modifier.generic_reduction, 0);

    let opp_ab = AbilityIR {
        handlers: vec![json!({
            "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": 3,
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "modifier": {
                "schema_version": 2,
                "affected_controller": "source_opponents",
                "ordinal": "any",
                "turn_relation": "any",
                "cast_origin_zones": [],
                "excluded_cast_origin_zones": [],
                "predicates_any": [{ "types_all": [] }],
                "mana_adjustment": { "GENERIC": 2 }
            }
        })],
        ..base_ab.clone()
    };
    let Some(AbilityKind::CastCost { modifier }) = lower_cost_modifier(&ctx, &opp_ab).unwrap()
    else {
        panic!("expected CastCost modifier");
    };
    assert_eq!(
        modifier.affected_controller,
        AffectedSpellController::Opponents
    );
    assert_eq!(modifier.generic_increase, 2);
    assert_eq!(modifier.generic_reduction, 0);

    let sym_discount_ab = AbilityIR {
        handlers: vec![json!({
            "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": 3,
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "modifier": {
                "schema_version": 2,
                "affected_controller": "all_players",
                "ordinal": "any",
                "turn_relation": "any",
                "cast_origin_zones": [],
                "excluded_cast_origin_zones": [],
                "predicates_any": [{ "types_any": ["instant", "sorcery"] }],
                "mana_adjustment": { "GENERIC": -2 }
            }
        })],
        ..base_ab.clone()
    };
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx, &sym_discount_ab).unwrap()
    else {
        panic!("expected CastCost modifier");
    };
    assert_eq!(
        modifier.affected_controller,
        AffectedSpellController::AllPlayers
    );
    assert_eq!(modifier.generic_reduction, 2);
    assert_eq!(modifier.generic_increase, 0);

    let unknown_ctrl_ab = AbilityIR {
        handlers: vec![json!({
            "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": 3,
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "modifier": {
                "schema_version": 2,
                "affected_controller": "target_player",
                "ordinal": "any",
                "turn_relation": "any",
                "cast_origin_zones": [],
                "excluded_cast_origin_zones": [],
                "predicates_any": [{ "types_all": [] }],
                "mana_adjustment": { "GENERIC": 1 }
            }
        })],
        ..base_ab.clone()
    };
    assert!(lower_cost_modifier(&ctx, &unknown_ctrl_ab).is_err());

    let zero_ab = AbilityIR {
        handlers: vec![json!({
            "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": 3,
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "modifier": {
                "schema_version": 2,
                "affected_controller": "all_players",
                "ordinal": "any",
                "turn_relation": "any",
                "cast_origin_zones": [],
                "excluded_cast_origin_zones": [],
                "predicates_any": [{ "types_all": [] }],
                "mana_adjustment": { "GENERIC": 0 }
            }
        })],
        ..base_ab
    };
    assert!(lower_cost_modifier(&ctx, &zero_ab).is_err());
}

#[test]
fn permanent_printed_x_units_handles_v6_and_rejects_mixed_symbols() {
    let single_x = vec!["X".to_string()];
    let double_x = vec!["X".to_string(), "X".to_string()];
    let hybrid = vec!["W/U".to_string()];
    let mixed = vec!["X".to_string(), "G/P".to_string()];

    assert_eq!(permanent_printed_x_units(6, &single_x).unwrap(), 1);
    assert_eq!(permanent_printed_x_units(6, &double_x).unwrap(), 2);
    assert_eq!(permanent_printed_x_units(6, &[]).unwrap(), 0);
    assert_eq!(permanent_printed_x_units(6, &hybrid).unwrap(), 0);
    assert_eq!(permanent_printed_x_units(5, &single_x).unwrap(), 0);
    assert!(permanent_printed_x_units(6, &mixed).is_err());
}

