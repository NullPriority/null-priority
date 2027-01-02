use super::*;
use crate::costs::modifiers::lower_typed_fixed_modifier;
use crate::costs::spell_cost::has_bound_announced_x_prevention_shield;

#[test]
fn random_discard_spell_requires_one_exact_trusted_payment() {
    let rec = base_record("random", "Discard a card at random.", Some("{1}{R}"));
    let ability = AbilityIR {
        face_id: Some("front".into()),
        event: "resolve".into(),
        active_zone: "stack".into(),
        destination: Some("graveyard".into()),
        trust_level: "trusted".into(),
        capability_dependencies: vec![
            "casting.additional_cost.fixed_random_discard".into(),
            DISCARD_CAPABILITY.into(),
            "zone.discard.fixed_random".into(),
        ],
        cost_schema: Some(json!({"additional_costs":[
            {"kind":"random_discard","count":1,"schema_version":1}
        ]})),
        ..AbilityIR::default()
    };
    let prog = base_program("random", "Discard a card at random.", Some("{1}{R}"), vec![ability.clone()]);
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let spec = lower_spell_cost(&ctx, &ability).unwrap().unwrap();
    assert_eq!(spec.random_discard, 1);
    assert!(spec.objects.is_empty());
    assert!(lower_spell_cost(&LoweringContext::new(&rec, &prog, 5), &ability).is_err());
    for field in ["count", "schema_version", "extra"] {
        let mut changed = ability.clone();
        changed.cost_schema.as_mut().unwrap()["additional_costs"][0][field] = json!(2);
        assert!(lower_spell_cost(&ctx, &changed).is_err());
    }
    let mut missing = ability.clone();
    missing.capability_dependencies.pop();
    assert!(lower_spell_cost(&ctx, &missing).is_err());
    let mut mixed = ability;
    mixed.cost_schema.as_mut().unwrap()["additional_costs"].as_array_mut().unwrap()
        .push(json!({"kind":"random_discard","count":1,"schema_version":1}));
    assert!(lower_spell_cost(&ctx, &mixed).is_err());
}

#[test]
fn announced_object_price_preserves_printed_mana_and_exact_zone() {
    for (mana, sacrifice, x_units) in [("{1}{R}", false, 0), ("{X}{B}", false, 1), ("{4}{B}", true, 0)] {
        let mut ab = AbilityIR {
            face_id: Some("front".into()), event: "resolve".into(), active_zone: "stack".into(),
            destination: Some("graveyard".into()), trust_level: "trusted".into(),
            capability_dependencies: if sacrifice {
                vec![SACRIFICE_CAPABILITY.into(), "casting.additional_cost.announced_creature_sacrifice".into(),
                     "target.cardinality.mana_announced_x".into()]
            } else {
                vec![EXILE_CAPABILITY.into(), "casting.additional_cost.announced_x_graveyard_exile".into(),
                     DECLARED_AMOUNT_CAPABILITY.into()]
            },
            cost_schema: Some(json!({"additional_costs":[{
                "kind":"zone_change", "schema_version":3, "count_parameter":"x",
                "operation": if sacrifice { "sacrifice_one" } else { "exile_one_from_graveyard" },
                "choice_field": if sacrifice { "sacrifice_cards" } else { "exile_cards" },
                "predicate": {
                    "zones":[if sacrifice { "battlefield" } else { "graveyard" }],
                    "owner":(!sacrifice).then_some("$actor"), "controller":sacrifice.then_some("$actor"),
                    "types_all":["creature"], "types_any":[], "known_to_actor":true,
                    "exclude_ref":null, "include_phased_out":false, "tapped":null,
                    "colors_all":[], "colors_any":[], "excluded_types":[], "keywords_all":[],
                    "subtypes_all":[], "supertypes_all":[], "token":null
                }
            }]})),
            ..AbilityIR::default()
        };
        let rec = base_record("counted", "Counted payment.", Some(mana));
        let prog = base_program("counted", "Counted payment.", Some(mana), vec![ab.clone()]);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let spec = lower_spell_cost(&ctx, &ab).unwrap().unwrap();
        assert!(spec.announced_x_objects);
        assert_eq!(spec.x_units, x_units);
        let mut missing = ab.clone();
        missing.capability_dependencies.remove(1);
        assert!(lower_spell_cost(&ctx, &missing).is_err());
        ab.cost_schema.as_mut().unwrap()["additional_costs"][0]["predicate"]["zones"] = json!(["hand"]);
        assert!(lower_spell_cost(&ctx, &ab).is_err());
    }
}

#[test]
fn announced_discard_requires_exact_hand_access_and_dedicated_capability() {
    let mut ab = AbilityIR {
        face_id: Some("front".into()), event: "resolve".into(), active_zone: "stack".into(),
        destination: Some("graveyard".into()), trust_level: "trusted".into(),
        capability_dependencies: vec![
            DISCARD_CAPABILITY.into(), "casting.additional_cost.announced_x_hand_discard".into(),
            DECLARED_AMOUNT_CAPABILITY.into(),
        ],
        cost_schema: Some(json!({"additional_costs":[{
            "kind":"zone_change", "schema_version":3, "count_parameter":"x",
            "operation":"discard_one", "choice_field":"discard_cards",
            "predicate": {"zones":["hand"], "owner":"$actor", "known_to_actor":true}
        }]})),
        ..AbilityIR::default()
    };
    let rec = base_record("counted", "Counted discard.", Some("{1}{B}"));
    let prog = base_program("counted", "Counted discard.", Some("{1}{B}"), vec![ab.clone()]);
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let spec = lower_spell_cost(&ctx, &ab).unwrap().unwrap();
    assert!(spec.announced_x_objects);
    assert_eq!(spec.x_units, 0);
    assert!(matches!(spec.objects.as_slice(), [ObjectCost::Selected { term }]
        if term.operation == SelectedOperation::Discard && term.access == PayerAccess::OwnHand
            && term.source_relation == SourceRelation::Another && term.count == 1));
    let mut missing = ab.clone();
    missing.capability_dependencies.remove(1);
    assert!(lower_spell_cost(&ctx, &missing).is_err());
    ab.cost_schema.as_mut().unwrap()["additional_costs"][0]["predicate"]["owner"] = json!("$opponent");
    assert!(lower_spell_cost(&ctx, &ab).is_err());
}

#[test]
fn lowers_fixed_discard_sacrifice_v6_and_rejects_whole_board_or_malformed() {
    let discard_row = json!({
        "schema_version": 1,
        "kind": "zone_change",
        "operation": "discard_one",
        "count": 1,
        "choice_field": "discard_cards",
        "predicate": {
            "zones": ["hand"],
            "owner": "$actor",
            "known_to_actor": true
        }
    });
    let sacrifice_row_all = json!({
        "schema_version": 1,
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
    });
    let sacrifice_row_any = json!({
        "schema_version": 1,
        "kind": "zone_change",
        "operation": "sacrifice_one",
        "count": 1,
        "choice_field": "sacrifice_cards",
        "predicate": {
            "zones": ["battlefield"],
            "controller": "$actor",
            "known_to_actor": true,
            "types_any": ["creature"]
        }
    });
    let oracle = "As an additional cost to cast this spell, discard a card and sacrifice a creature.\nTwo target creatures each get -13/-13 until end of turn.";
    let rec = base_record("oid", oracle, Some("{4}{B}"));
    let spell = AbilityIR {
        key: "oid:spell:front".to_string(),
        ability_id: "spell:front".to_string(),
        face_id: Some("front".to_string()),
        event: "resolve".to_string(),
        active_zone: "stack".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![
            FIXED_DISCARD_SACRIFICE_CAPABILITY.to_string(),
            DISCARD_CAPABILITY.to_string(),
            SACRIFICE_CAPABILITY.to_string(),
        ],
        cost_schema: Some(json!({
            "additional_costs": [discard_row.clone(), sacrifice_row_all],
            "fixed_discard_sacrifice": 1
        })),
        ..AbilityIR::default()
    };
    let prog = base_program("oid", oracle, Some("{4}{B}"), vec![spell.clone()]);
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);

    let spec = lower_spell_cost(&ctx_v6, &spell).unwrap().unwrap();
    assert_eq!(spec.objects.len(), 2);
    assert!(matches!(
        &spec.objects[0],
        ObjectCost::Selected { term }
            if term.operation == SelectedOperation::Discard
                && term.access == PayerAccess::OwnHand
                && term.source_relation == SourceRelation::Another
                && term.count == 1
                && term.predicate.is_none()
    ));
    assert!(matches!(
        &spec.objects[1],
        ObjectCost::Selected { term }
            if term.operation == SelectedOperation::Sacrifice
                && term.access == PayerAccess::ControlledBattlefield
                && term.source_relation == SourceRelation::Eligible
                && term.count == 1
                && term.predicate.as_ref().is_some_and(|p| {
                    p.zones == [Zone::Battlefield]
                        && p.controller == ControllerRelation::Any
                        && p.types_all == [CardType::Creature]
                })
    ));
    assert!(spec.validate().is_ok());

    // Legacy types_any sacrifice row also normalizes cleanly to ObjectCost::Selected.
    let spell_any = AbilityIR {
        cost_schema: Some(json!({
            "additional_costs": [discard_row.clone(), sacrifice_row_any.clone()],
            "fixed_discard_sacrifice": 1
        })),
        ..spell.clone()
    };
    let spec_any = lower_spell_cost(&ctx_v6, &spell_any).unwrap().unwrap();
    assert_eq!(spec_any.objects.len(), 2);
    assert!(matches!(
        &spec_any.objects[1],
        ObjectCost::Selected { term }
            if term.operation == SelectedOperation::Sacrifice
                && term.access == PayerAccess::ControlledBattlefield
                && term.source_relation == SourceRelation::Eligible
                && term.count == 1
                && term.predicate.as_ref().is_some_and(|p| {
                    p.zones == [Zone::Battlefield]
                        && p.controller == ControllerRelation::Any
                        && p.types_any == [CardType::Creature]
                })
    ));
    assert!(spec_any.validate().is_ok());

    // Reject: schema_version < 6.
    assert!(lower_spell_cost(&ctx_v5, &spell).is_err());

    // Reject: automatic_whole_discard_sacrifice (e.g. Kaervek's Spite).
    let mut whole_caps = spell.capability_dependencies.clone();
    whole_caps.push(AUTO_WHOLE_DISCARD_SACRIFICE_CAPABILITY.to_string());
    let whole_spell = AbilityIR {
        capability_dependencies: whole_caps,
        ..spell.clone()
    };
    assert!(lower_spell_cost(&ctx_v6, &whole_spell).is_err());

    // Reject: missing fixed_discard_sacrifice capability.
    let no_cap_spell = AbilityIR {
        capability_dependencies: vec![
            DISCARD_CAPABILITY.to_string(),
            SACRIFICE_CAPABILITY.to_string(),
        ],
        ..spell.clone()
    };
    assert!(lower_spell_cost(&ctx_v6, &no_cap_spell).is_err());

    // Reject: marker != 1 or non-integer.
    let bad_marker = AbilityIR {
        cost_schema: Some(json!({
            "additional_costs": [discard_row.clone(), sacrifice_row_any.clone()],
            "fixed_discard_sacrifice": 2
        })),
        ..spell.clone()
    };
    assert!(lower_spell_cost(&ctx_v6, &bad_marker).is_err());
    let bool_marker = AbilityIR {
        cost_schema: Some(json!({
            "additional_costs": [discard_row.clone(), sacrifice_row_any.clone()],
            "fixed_discard_sacrifice": true
        })),
        ..spell.clone()
    };
    assert!(lower_spell_cost(&ctx_v6, &bool_marker).is_err());

    // Reject: duplicate discard, wrong count, or extra row.
    let dup_discard = AbilityIR {
        cost_schema: Some(json!({
            "additional_costs": [discard_row.clone(), discard_row.clone()],
            "fixed_discard_sacrifice": 1
        })),
        ..spell.clone()
    };
    assert!(lower_spell_cost(&ctx_v6, &dup_discard).is_err());
    let mut sac_two = sacrifice_row_any.clone();
    sac_two["count"] = json!(2);
    let bad_count = AbilityIR {
        cost_schema: Some(json!({
            "additional_costs": [discard_row.clone(), sac_two],
            "fixed_discard_sacrifice": 1
        })),
        ..spell.clone()
    };
    assert!(lower_spell_cost(&ctx_v6, &bad_count).is_err());
    let extra_row = AbilityIR {
        cost_schema: Some(json!({
            "additional_costs": [discard_row.clone(), sacrifice_row_any.clone(), discard_row],
            "fixed_discard_sacrifice": 1
        })),
        ..spell
    };
    assert!(lower_spell_cost(&ctx_v6, &extra_row).is_err());
}

#[test]
fn w8_ext_x_costs_and_cost_addons_wire_lossless_and_fail_closed() {
    // Lossless v6 plain variable damage_allocation (increment=0, double_from=None)
    let dmg_x = AbilityIR {
        key: "oid:spell:front".to_string(),
        ability_id: "spell:front".to_string(),
        face_id: Some("front".to_string()),
        event: "resolve".to_string(),
        active_zone: "stack".to_string(),
        destination: Some("graveyard".to_string()),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec!["damage.batch.announced_variable_allocation".to_string()],
        target_schema: Some(json!({
            "damage_allocation": {
                "amount": {
                    "double_from": null,
                    "increment": 0,
                    "kind": "x"
                },
                "schema_version": 2
            },
            "groups": []
        })),
        ..AbilityIR::default()
    };
    let dmg_rec = base_record("oid", "X damage divided.", Some("{X}{R}"));
    let dmg_prog = base_program(
        "oid",
        "X damage divided.",
        Some("{X}{R}"),
        vec![dmg_x.clone()],
    );
    let dmg_spec = lower_spell_cost(&LoweringContext::new(&dmg_rec, &dmg_prog, 6), &dmg_x)
        .expect("plain variable damage_allocation should lower losslessly")
        .expect("expected CostSpec");
    assert_eq!(dmg_spec.x_units, 1);

    // A scaled allocation needs its real effect and target group.
    let inc_x = AbilityIR {
        target_schema: Some(json!({
            "damage_allocation": {
                "amount": {
                    "double_from": null,
                    "increment": 1,
                    "kind": "x"
                },
                "schema_version": 2
            },
            "groups": []
        })),
        ..dmg_x.clone()
    };
    let inc_err = lower_spell_cost(&LoweringContext::new(&dmg_rec, &dmg_prog, 6), &inc_x)
        .expect_err("an unbound scaled allocation must fail closed")
        .to_string();
    assert!(inc_err.contains("matching effect"));

    // Announced count_parameter lowers X units when capability-backed, and fails closed without capability.
    let cp_x = AbilityIR {
        capability_dependencies: vec!["target.cardinality.mana_announced_x".to_string()],
        target_schema: Some(json!({
            "count_parameter": {
                "parameter": "x",
                "schema_version": 1,
                "selection": "exact"
            }
        })),
        ..dmg_x.clone()
    };
    let cp_spec = lower_spell_cost(&LoweringContext::new(&dmg_rec, &dmg_prog, 6), &cp_x)
        .expect("capability-backed count_parameter should lower x_units")
        .expect("some cost");
    assert_eq!(cp_spec.x_units, 1);

    let cp_x_no_cap = AbilityIR {
        capability_dependencies: Vec::new(),
        ..cp_x.clone()
    };
    let cp_err = lower_spell_cost(&LoweringContext::new(&dmg_rec, &dmg_prog, 6), &cp_x_no_cap)
        .expect_err("count_parameter without capability must fail closed")
        .to_string();
    assert!(cp_err.contains("target.cardinality.mana_announced_x"));

    let xx_rec = base_record("oid", "Tap X.", Some("{X}{X}{R}"));
    let xx_prog = base_program("oid", "Tap X.", Some("{X}{X}{R}"), vec![cp_x.clone()]);
    let xx_spec = lower_spell_cost(&LoweringContext::new(&xx_rec, &xx_prog, 6), &cp_x)
        .expect("XX count_parameter should preserve x_units=2")
        .expect("some cost");
    assert_eq!(xx_spec.x_units, 2);

    let amvl_x = AbilityIR {
        capability_dependencies: vec!["target.mana_value.announced_cast_x_equal".to_string()],
        target_schema: Some(json!({
            "announced_mana_value_limit": {
                "comparison": "equal",
                "parameter": "x",
                "schema_version": 8,
                "scope": "stack_spell"
            }
        })),
        ..dmg_x.clone()
    };
    let amvl_err = lower_spell_cost(&LoweringContext::new(&dmg_rec, &dmg_prog, 6), &amvl_x)
        .expect_err("announced_mana_value_limit must fail closed")
        .to_string();
    assert!(amvl_err.contains("announced_mana_value_limit"));

    // The version-8 limit represents an exact stack spell target only with
    // its complete counter frame and an independently revalidated target.
    let mut exact_stack_x = amvl_x;
    let schema = exact_stack_x.target_schema.as_mut().unwrap();
    schema["categories"] = json!(["spell"]);
    schema["count"] = json!(1);
    schema["zones"] = json!(["stack"]);
    schema["source_exclusion"] = json!(true);
    exact_stack_x.effects = vec![json!({"op":"counter_stack_target", "stack":"$target.0"})];
    exact_stack_x.capability_dependencies.extend([
        "stack.counter.effect".to_owned(), "target.revalidate_resolution".to_owned(),
    ]);
    let stack_record = base_record("oid", "Counter target spell with mana value X.", Some("{X}{U}"));
    let stack_program = base_program("oid", "Counter target spell with mana value X.",
        Some("{X}{U}"), vec![exact_stack_x.clone()]);
    let stack_ctx = LoweringContext::new(&stack_record, &stack_program, 6);
    assert_eq!(lower_spell_cost(&stack_ctx, &exact_stack_x).unwrap().unwrap().x_units, 1);
    let mut missing_revalidation = exact_stack_x;
    missing_revalidation.capability_dependencies.pop();
    assert!(lower_spell_cost(&stack_ctx, &missing_revalidation)
        .expect_err("stack X without target revalidation must fail closed")
        .to_string().contains("stack X requires a closed counter"));

    // Lower entwine (CR 702.42a) and fail closed on targeted-fixed
    let plain_rec = base_record("oid", "Plain.", Some("{1}{U}"));
    let entwine_ab = AbilityIR {
        key: "oid:spell:front".to_string(),
        ability_id: "spell:front".to_string(),
        face_id: Some("front".to_string()),
        event: "resolve".to_string(),
        active_zone: "stack".to_string(),
        destination: Some("graveyard".to_string()),
        trust_level: "trusted".to_string(),
        modes: vec![
            json!({"mode_id": "mode_1"}),
            json!({"mode_id": "mode_2"}),
        ],
        cost_schema: Some(json!({
            "entwine": {
                "mana": {"GENERIC": 2, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
                "mode_ids": ["mode_1", "mode_2"],
                "schema_version": 1
            }
        })),
        ..AbilityIR::default()
    };
    let entwine_prog = base_program("oid", "Plain.", Some("{1}{U}"), vec![entwine_ab.clone()]);
    let entwine_spec = lower_spell_cost(
        &LoweringContext::new(&plain_rec, &entwine_prog, 6),
        &entwine_ab,
    )
    .expect("entwine v6 must lower")
    .expect("expected CostSpec");
    assert_eq!(
        entwine_spec.entwine,
        Some(EntwineCostSpec {
            mode_ids: vec![ModeId(0), ModeId(1)],
            mana: ManaCost {
                generic: 2,
                colored: [0; 6],
            },
        })
    );
    let encoded_entwine =
        serde_json::to_string(&entwine_spec).expect("serialize lowered entwine CostSpec");
    let decoded_entwine: CostSpec =
        serde_json::from_str(&encoded_entwine).expect("deserialize lowered entwine CostSpec");
    assert_eq!(decoded_entwine, entwine_spec);

    // Fail closed on v5, zero mana, mismatched mode count, mismatched mode_id, non-contiguous mode_ids, extra keys, and untrusted ability.
    assert!(
        lower_spell_cost(
            &LoweringContext::new(&plain_rec, &entwine_prog, 5),
            &entwine_ab,
        )
        .is_err()
    );
    let mut zero_entwine = entwine_ab.clone();
    zero_entwine.cost_schema = Some(json!({
        "entwine": {
            "mana": {"GENERIC": 0, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
            "mode_ids": ["mode_1", "mode_2"],
            "schema_version": 1
        }
    }));
    assert!(
        lower_spell_cost(
            &LoweringContext::new(&plain_rec, &entwine_prog, 6),
            &zero_entwine,
        )
        .is_err()
    );
    let mut bad_modes_entwine = entwine_ab.clone();
    bad_modes_entwine.modes.push(json!({"mode_id": "mode_3"}));
    assert!(
        lower_spell_cost(
            &LoweringContext::new(&plain_rec, &entwine_prog, 6),
            &bad_modes_entwine,
        )
        .is_err()
    );
    let mut bad_mode_id_entwine = entwine_ab.clone();
    bad_mode_id_entwine.modes = vec![
        json!({"mode_id": "mode_2"}),
        json!({"mode_id": "mode_1"}),
    ];
    assert!(
        lower_spell_cost(
            &LoweringContext::new(&plain_rec, &entwine_prog, 6),
            &bad_mode_id_entwine,
        )
        .is_err()
    );
    let mut non_contig_entwine = entwine_ab.clone();
    non_contig_entwine.cost_schema = Some(json!({
        "entwine": {
            "mana": {"GENERIC": 2, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
            "mode_ids": ["mode_1", "mode_3"],
            "schema_version": 1
        }
    }));
    assert!(
        lower_spell_cost(
            &LoweringContext::new(&plain_rec, &entwine_prog, 6),
            &non_contig_entwine,
        )
        .is_err()
    );
    let mut extra_key_entwine = entwine_ab.clone();
    extra_key_entwine.cost_schema = Some(json!({
        "entwine": {
            "mana": {"GENERIC": 2, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
            "mode_ids": ["mode_1", "mode_2"],
            "schema_version": 1
        },
        "extra": {}
    }));
    assert!(
        lower_spell_cost(
            &LoweringContext::new(&plain_rec, &entwine_prog, 6),
            &extra_key_entwine,
        )
        .is_err()
    );
    let mut untrusted_entwine = entwine_ab.clone();
    untrusted_entwine.trust_level = "arbiter".to_string();
    assert!(
        lower_spell_cost(
            &LoweringContext::new(&plain_rec, &entwine_prog, 6),
            &untrusted_entwine,
        )
        .is_err()
    );

    let targeted_ab = AbilityIR {
        event: "cast.cost.modify".to_string(),
        active_zone: "battlefield".to_string(),
        handlers: vec![json!({
            "event": "cast.cost.modify",
            "handler_id": "modification.cast-cost.targeted-fixed.v1",
            "modifier": {"generic": 2, "schema_version": 1, "subject": "source"},
            "schema_version": 1
        })],
        ..AbilityIR::default()
    };
    let targeted_prog =
        base_program("oid", "Plain.", Some("{1}{U}"), vec![targeted_ab.clone()]);
    let targeted_err = lower_cost_modifier(
        &LoweringContext::new(&plain_rec, &targeted_prog, 6),
        &targeted_ab,
    )
    .expect_err("targeted-fixed must fail closed")
    .to_string();
    assert!(targeted_err.contains("carrier") || targeted_err.contains("capabilities"));
}

#[test]
fn lowers_printed_x_prevention_shield_and_rejects_adjacent() {
    let rec = base_record(
        "f8d1fbec-6ec1-47fa-ba02-fcee906db0d7",
        "Prevent the next X damage that would be dealt to you this turn. Draw a card.",
        Some("{X}{W}"),
    );
    let shield_ab = AbilityIR {
        key: "f8d1fbec-6ec1-47fa-ba02-fcee906db0d7:spell:front".to_string(),
        ability_id: "spell:front".to_string(),
        face_id: Some("front".to_string()),
        event: "resolve".to_string(),
        active_zone: "stack".to_string(),
        destination: Some("graveyard".to_string()),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![
            "damage.prevention.persistent_amount".to_string(),
            "zone.draw.library_to_hand".to_string(),
        ],
        effects: vec![
            json!({
                "amount": "$x",
                "duration": "until_end_of_turn",
                "mode": "amount",
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$controller"
            }),
            json!({
                "count": 1,
                "op": "draw",
                "player": "$controller",
                "private": true
            }),
        ],
        ..AbilityIR::default()
    };
    let prog = base_program(
        "f8d1fbec-6ec1-47fa-ba02-fcee906db0d7",
        "Prevent the next X damage that would be dealt to you this turn. Draw a card.",
        Some("{X}{W}"),
        vec![shield_ab.clone()],
    );
    let spec = lower_spell_cost(&LoweringContext::new(&rec, &prog, 6), &shield_ab)
        .expect("valid $x prevention shield")
        .expect("expected CostSpec");
    assert_eq!(spec.x_units, 1);
    assert!(spec.objects.is_empty());
    assert!(spec.extended_mana.is_none());

    // Pre-v6 must remain rejected.
    assert!(lower_spell_cost(&LoweringContext::new(&rec, &prog, 5), &shield_ab).is_err());

    // Counter aftermath variant bound to $x (Temper shape) is now accepted.
    let aftermath_ab = AbilityIR {
        provenance: json!({"template_id": "damage-prevention-counter-aftermath-v1"}),
        effects: vec![json!({
            "aftermath": [{
                "counter_name": "+1/+1",
                "fixed_amount": 0,
                "kind": "place_counters",
                "per_prevented": 1,
                "placing_player": "$controller",
                "subject": "$target.0"
            }],
            "amount": "$x",
            "duration": "until_end_of_turn",
            "mode": "amount",
            "op": "create_damage_prevention_shield",
            "source": "$source",
            "subject": "$target.0"
        })],
        ..shield_ab.clone()
    };
    let aftermath_prog = base_program(
        "9cefff18-96b1-4090-93cc-1ca981a58fbd",
        "Prevent the next X damage.",
        Some("{X}{1}{W}"),
        vec![aftermath_ab.clone()],
    );
    let aftermath_spec = lower_spell_cost(
        &LoweringContext::new(&rec, &aftermath_prog, 6),
        &aftermath_ab,
    )
    .expect("valid $x counter aftermath prevention shield")
    .expect("expected CostSpec");
    assert_eq!(aftermath_spec.x_units, 1);

    // Malformed aftermath (non-counter kind) must remain rejected.
    let bad_aftermath_ab = AbilityIR {
        effects: vec![json!({
            "aftermath": [{
                "fixed_amount": 0,
                "kind": "gain_life",
                "per_prevented": 1,
                "player": "$controller"
            }],
            "amount": "$x",
            "duration": "until_end_of_turn",
            "mode": "amount",
            "op": "create_damage_prevention_shield",
            "source": "$source",
            "subject": "$target.0"
        })],
        ..aftermath_ab
    };
    let bad_aftermath_prog = base_program(
        "9cefff18-96b1-4090-93cc-1ca981a58fbd",
        "Prevent the next X damage.",
        Some("{X}{1}{W}"),
        vec![bad_aftermath_ab.clone()],
    );
    assert!(
        lower_spell_cost(
            &LoweringContext::new(&rec, &bad_aftermath_prog, 6),
            &bad_aftermath_ab
        )
        .is_err()
    );

    // Wildcard finite shield must remain rejected.
    let wildcard_ab = AbilityIR {
        effects: vec![json!({
            "amount": "$x",
            "duration": "until_end_of_turn",
            "mode": "amount",
            "op": "create_damage_prevention_shield",
            "source": "$source",
            "subject": "*"
        })],
        ..shield_ab.clone()
    };
    let wildcard_prog = base_program(
        "f8d1fbec-6ec1-47fa-ba02-fcee906db0d7",
        "Prevent the next X damage.",
        Some("{X}{W}"),
        vec![wildcard_ab.clone()],
    );
    assert!(
        lower_spell_cost(
            &LoweringContext::new(&rec, &wildcard_prog, 6),
            &wildcard_ab
        )
        .is_err()
    );

    // Missing capability must remain rejected.
    let no_cap_ab = AbilityIR {
        capability_dependencies: vec!["zone.draw.library_to_hand".to_string()],
        ..shield_ab.clone()
    };
    let no_cap_prog = base_program(
        "f8d1fbec-6ec1-47fa-ba02-fcee906db0d7",
        "Prevent the next X damage.",
        Some("{X}{W}"),
        vec![no_cap_ab.clone()],
    );
    assert!(
        lower_spell_cost(&LoweringContext::new(&rec, &no_cap_prog, 6), &no_cap_ab).is_err()
    );

    // Non-$x amount without declared_effect_amount must remain rejected.
    let fixed_amt_ab = AbilityIR {
        effects: vec![json!({
            "amount": 3,
            "duration": "until_end_of_turn",
            "mode": "amount",
            "op": "create_damage_prevention_shield",
            "source": "$source",
            "subject": "$controller"
        })],
        ..shield_ab
    };
    let fixed_amt_prog = base_program(
        "f8d1fbec-6ec1-47fa-ba02-fcee906db0d7",
        "Prevent the next 3 damage.",
        Some("{X}{W}"),
        vec![fixed_amt_ab.clone()],
    );
    assert!(
        lower_spell_cost(
            &LoweringContext::new(&rec, &fixed_amt_prog, 6),
            &fixed_amt_ab
        )
        .is_err()
    );
}

#[test]
#[ignore = "requires np-lowering::lowering::targets::lower_targets hook; keep in np-lowering"]
fn printed_x_cost_and_mana_value_target_share_the_exact_comparison() {
    for (limit, capability) in [
        (json!({"schema_version":1,"comparison":"at_most","parameter":"x"}),
            "target.mana_value.announced_cast_x"),
        (json!({"schema_version":7,"comparison":"equal","parameter":"x","scope":"battlefield_creature"}),
            "target.mana_value.announced_cast_x_equal"),
    ] {
        let mut ability = AbilityIR {
            face_id: Some("front".into()), event: "resolve".into(), active_zone: "stack".into(),
            destination: Some("graveyard".into()), trust_level: "trusted".into(),
            capability_dependencies: vec![capability.into(), "target.revalidate_resolution".into()],
            target_schema: Some(json!({
                "categories":["permanent"], "zones":["battlefield"], "count":1,
                "types_any":["creature"], "announced_mana_value_limit":limit,
            })),
            ..AbilityIR::default()
        };
        let rec = base_record("bounded", "A bounded target.", Some("{X}{U}{U}"));
        let prog = base_program("bounded", "A bounded target.", Some("{X}{U}{U}"), vec![ability.clone()]);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        assert_eq!(lower_spell_cost(&ctx, &ability).unwrap().unwrap().x_units, 1);
        let mut missing = ability.clone();
        missing.capability_dependencies.remove(0);
        assert!(lower_spell_cost(&ctx, &missing).is_err());
        ability.target_schema.as_mut().unwrap()["types_any"] = json!(["land"]);
        assert!(lower_spell_cost(&ctx, &ability).is_err());
    }
}

#[test]
#[ignore = "requires np-lowering::lowering::targets::lower_targets hook; keep in np-lowering"]
fn printed_x_binds_exact_nonland_and_bounded_own_graveyard_moves() {
    for (schema, effects, caps) in [
        (json!({
            "categories":["permanent"],"zones":["battlefield"],"types_none":["land"],"count":1,
            "announced_mana_value_limit":{"schema_version":5,"comparison":"equal","parameter":"x","scope":"nonland_permanent"}
        }), vec![json!({"op":"bounce","card":"$target.0"}),
                  json!({"op":"draw","player":"$controller","count":1,"private":true})],
            vec!["target.mana_value.announced_cast_x_equal", "target.revalidate_resolution"]),
        (json!({
            "categories":["card"],"zones":["graveyard"],"types_any":["creature"],"owner_relation":"you","count":1,
            "announced_mana_value_limit":{"schema_version":2,"comparison":"at_most","parameter":"x","scope":"own_graveyard_creature"}
        }), vec![json!({"op":"reanimate","card":"$target.0","controller":"$controller","tapped":false})],
            vec!["target.mana_value.announced_own_graveyard_x", "zone.reanimate.fixed_target"]),
    ] {
        let mut ability = AbilityIR {
            face_id: Some("front".into()), event: "resolve".into(), active_zone: "stack".into(),
            destination: Some("graveyard".into()), trust_level: "trusted".into(),
            capability_dependencies: caps.into_iter().map(str::to_owned).collect(),
            target_schema: Some(schema), effects, ..AbilityIR::default()
        };
        let record = base_record("bounded", "A paid-X movement.", Some("{X}{U}"));
        let program = base_program("bounded", "A paid-X movement.", Some("{X}{U}"), vec![ability.clone()]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert_eq!(lower_spell_cost(&ctx, &ability).unwrap().unwrap().x_units, 1);
        ability.effects[0]["card"] = json!("$source");
        assert!(lower_spell_cost(&ctx, &ability).is_err());
    }
}

#[test]
fn announced_tap_target_count_is_independent_of_printed_x_units() {
    let mut ability = AbilityIR {
        event: "resolve".into(),
        active_zone: "stack".into(),
        destination: Some("graveyard".into()),
        trust_level: "trusted".into(),
        capability_dependencies: vec![
            "target.cardinality.mana_announced_x".into(),
            DECLARED_AMOUNT_CAPABILITY.into(),
            "permanent.tap.effect".into(),
            "resolution.effect.fixed_homogeneous_target_set".into(),
            "target.revalidate_resolution".into(),
        ],
        target_schema: Some(json!({
            "categories": ["permanent"], "zones": ["battlefield"], "types_any": ["creature"],
            "count_parameter": {"parameter": "x", "schema_version": 1, "selection": "exact"}
        })),
        effects: vec![json!({
            "op": "tap_targets", "announced_target_count": true, "cards": "$targets",
            "maximum_targets": {"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": 1}
        })],
        ..AbilityIR::default()
    };
    for (mana, units) in [("{X}{U}", 1), ("{X}{B}{B}", 1), ("{X}{X}{U}", 2)] {
        let rec = base_record("tap", "Tap X target creatures.", Some(mana));
        let prog = base_program("tap", "Tap X target creatures.", Some(mana), vec![ability.clone()]);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let cost = lower_spell_cost(&ctx, &ability).unwrap().unwrap();
        assert_eq!(cost.x_units, units);
    }
    ability.target_schema.as_mut().unwrap()["count_parameter"]["selection"] = json!("at_least");
    let rec = base_record("tap", "Tap X target creatures.", Some("{X}{U}"));
    let prog = base_program("tap", "Tap X target creatures.", Some("{X}{U}"), vec![ability.clone()]);
    assert!(lower_spell_cost(&LoweringContext::new(&rec, &prog, 6), &ability).is_err());
}

#[test]
fn lowers_closed_printed_x_templates_and_rejects_unknown() {
    let base_spell = |template_id: &str, caps: Vec<&str>, effects: Vec<Value>| AbilityIR {
        key: "x-oid:spell:front".to_string(),
        ability_id: "spell:front".to_string(),
        face_id: Some("front".to_string()),
        event: "resolve".to_string(),
        active_zone: "stack".to_string(),
        destination: Some("graveyard".to_string()),
        trust_level: "trusted".to_string(),
        capability_dependencies: caps.into_iter().map(str::to_string).collect(),
        effects,
        provenance: json!({"template_id": template_id}),
        ..AbilityIR::default()
    };

    let cases = vec![
        (
            "{X}{R}",
            base_spell(
                "temporary-target-interaction-v1",
                vec![],
                vec![json!({
                    "op": "modify_stats_until_end_of_turn",
                    "card": "$target.0",
                    "power": "$X",
                    "toughness": 0
                })],
            ),
        ),
        (
            "{X}{R}",
            base_spell(
                "composed-spell-effect-sequence-v1",
                vec![],
                vec![
                    json!({
                        "op": "modify_stats_until_end_of_turn",
                        "card": "$target.0",
                        "power": "$x",
                        "toughness": 0
                    }),
                    json!({"op": "draw", "player": "$controller", "count": 1}),
                ],
            ),
        ),
        (
            "{X}{R}",
            base_spell(
                "red-suns-zenith-damage-exile-shuffle-v1",
                vec!["spell.x_damage_any_target_die_exile_shuffle_self"],
                vec![json!({
                    "op": "red_suns_zenith_damage_exile_shuffle",
                    "version": 1,
                    "player": "$controller"
                })],
            ),
        ),
        (
            "{X}{W}",
            base_spell(
                "divine-deflection-prevent-and-deal-v1",
                vec!["spell.prevent_next_x_damage_deal_prevented_to_any_target"],
                vec![json!({
                    "op": "divine_deflection_prevent_and_deal",
                    "version": 1,
                    "player": "$controller"
                })],
            ),
        ),
        (
            "{X}{B}",
            base_spell(
                "mill-drain-lilianas-indignation-v1",
                vec!["spell.mill_x.target_player_loses_2_per_creature"],
                vec![json!({
                    "op": "mill_x_target_player_loses_2_per_creature",
                    "player": "$controller"
                })],
            ),
        ),
        (
            "{X}{R}{R}",
            base_spell(
                "legendary-sorcery-announced-x-each-target-v1",
                vec!["damage.batch.announced_x_each_target"],
                vec![json!({
                    "op": "damage_fixed_set",
                    "source": "$source",
                    "spell_x_each_target_version": 1
                })],
            ),
        ),
        (
            "{X}{U}{U}",
            base_spell(
                "spent-mana-color-count-result-v1",
                vec!["quantity_expression.spent_mana_color_count"],
                vec![json!({
                    "op": "create_token",
                    "controller": "$controller",
                    "name": "Thopter Token",
                    "quantity": {
                        "kind": "scalar_effect_amount",
                        "origin": "cast_mana_color_count",
                        "coefficient": 1,
                        "schema_version": 6
                    }
                })],
            ),
        ),
        (
            "{X}{G}{G}",
            base_spell(
                "player-capped-reveal-until-lands-v3",
                vec!["library.select.player_capped_announced_land_reveal"],
                vec![json!({
                    "op": "reveal_until_library_selection",
                    "schema_version": 3,
                    "player": "$controller",
                    "stop_count": "$x"
                })],
            ),
        ),
    ];

    for (mana_cost, ab) in cases {
        let rec = base_record("x-oid", "Printed X test spell.", Some(mana_cost));
        let prog = base_program(
            "x-oid",
            "Printed X test spell.",
            Some(mana_cost),
            vec![ab.clone()],
        );
        let spec = lower_spell_cost(&LoweringContext::new(&rec, &prog, 6), &ab)
            .unwrap_or_else(|e| panic!("expected {:?} to lower: {e}", ab.template_id()))
            .expect("expected CostSpec");
        assert_eq!(spec.x_units, 1);
        if ab.template_id() == Some("player-capped-reveal-until-lands-v3") {
            assert_eq!(
                spec.x_limit,
                Some(np_card_program::artifacts::cost::AnnouncedXLimit::PlayersInGame)
            );
        } else {
            assert_eq!(spec.x_limit, None);
        }
    }

    // Unknown template with modify_stats_until_end_of_turn binding $X must fail closed.
    let unknown_ab = base_spell(
        "unknown-x-template-v1",
        vec![],
        vec![json!({
            "op": "modify_stats_until_end_of_turn",
            "card": "$target.0",
            "power": "$X",
            "toughness": 0
        })],
    );
    let rec = base_record("x-oid", "Unknown X spell.", Some("{X}{R}"));
    let prog = base_program(
        "x-oid",
        "Unknown X spell.",
        Some("{X}{R}"),
        vec![unknown_ab.clone()],
    );
    assert!(lower_spell_cost(&LoweringContext::new(&rec, &prog, 6), &unknown_ab).is_err());

    // Known template without $X binding must fail closed.
    let unbound_ab = base_spell(
        "temporary-target-interaction-v1",
        vec![],
        vec![json!({
            "op": "modify_stats_until_end_of_turn",
            "card": "$target.0",
            "power": 3,
            "toughness": 0
        })],
    );
    let unbound_prog = base_program(
        "x-oid",
        "Fixed pump spell.",
        Some("{X}{R}"),
        vec![unbound_ab.clone()],
    );
    assert!(lower_spell_cost(&LoweringContext::new(&rec, &unbound_prog, 6), &unbound_ab).is_err());
}

#[test]
fn death_wind_and_slice_from_the_shadows_lower_printed_x_units() {
    let spell = |template_id: &str, effects: Vec<Value>| AbilityIR {
        key: "x-oid:spell:front".to_string(),
        ability_id: "spell:front".to_string(),
        face_id: Some("front".to_string()),
        event: "resolve".to_string(),
        active_zone: "stack".to_string(),
        destination: Some("graveyard".to_string()),
        trust_level: "trusted".to_string(),
        effects,
        provenance: json!({"template_id": template_id}),
        ..AbilityIR::default()
    };

    let positive_cases = vec![
        ("{X}{B}", json!("$neg_x"), json!("$neg_x")),
        (
            "{X}{B}",
            json!({"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": -1}),
            json!({"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": -1}),
        ),
        (
            "{X}{B}{B}",
            json!({"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": -1}),
            json!({"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": -1}),
        ),
        (
            "{X}{R}",
            json!({"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": 1}),
            json!(0),
        ),
        (
            "{X}{B}",
            json!({"kind": "cast_x_effect_amount", "schema_version": 2, "coefficient": -2}),
            json!({"kind": "cast_x_effect_amount", "schema_version": 2, "coefficient": -2}),
        ),
    ];

    for (mana_cost, power, toughness) in positive_cases {
        let ab = spell(
            "temporary-target-interaction-v1",
            vec![json!({
                "op": "modify_stats_until_end_of_turn",
                "card": "$target.0",
                "power": power,
                "toughness": toughness
            })],
        );
        let rec = base_record("x-oid", "Target creature gets -X/-X until end of turn.", Some(mana_cost));
        let prog = base_program(
            "x-oid",
            "Target creature gets -X/-X until end of turn.",
            Some(mana_cost),
            vec![ab.clone()],
        );
        let spec = lower_spell_cost(&LoweringContext::new(&rec, &prog, 6), &ab)
            .unwrap_or_else(|e| panic!("expected cast_x_effect_amount {mana_cost} to lower: {e}"))
            .expect("expected CostSpec");
        assert_eq!(spec.x_units, 1);
    }

    // Negative cases: malformed/unsupported cast_x_effect_amount shapes and unverified templates fail closed.
    let negative_amounts = vec![
        json!({"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": 0}),
        json!({"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": 2}),
        json!({"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": 1.0}),
        json!({"kind": "cast_x_effect_amount", "schema_version": 5, "coefficient": 1}),
        json!({"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": -1, "extra": true}),
        json!({"kind": "other_amount", "schema_version": 1, "coefficient": -1}),
        json!({"kind": "cast_x_effect_amount", "schema_version": 2, "coefficient": 1}),
    ];
    let rec = base_record("x-oid", "Target creature gets -X/-X until end of turn.", Some("{X}{B}"));
    for bad in negative_amounts {
        let ab = spell(
            "temporary-target-interaction-v1",
            vec![json!({
                "op": "modify_stats_until_end_of_turn",
                "card": "$target.0",
                "power": bad.clone(),
                "toughness": bad
            })],
        );
        let prog = base_program(
            "x-oid",
            "Target creature gets -X/-X until end of turn.",
            Some("{X}{B}"),
            vec![ab.clone()],
        );
        assert!(
            lower_spell_cost(&LoweringContext::new(&rec, &prog, 6), &ab).is_err(),
            "malformed cast_x_effect_amount must fail closed"
        );
    }

    // Unverified modal template (e.g. Timecrafting) remains fail-closed without adjust_time_counters.
    let modal_ab = spell(
        "fixed-choose-one-modal-a6fa77fde70b6044-v1",
        vec![json!({
            "op": "adjust_time_counters",
            "card": "$target.0",
            "direction": "remove",
            "amount": {"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": 1}
        })],
    );
    let modal_rec = base_record("x-oid", "Choose one.", Some("{X}{R}"));
    let modal_prog = base_program("x-oid", "Choose one.", Some("{X}{R}"), vec![modal_ab.clone()]);
    assert!(lower_spell_cost(&LoweringContext::new(&modal_rec, &modal_prog, 6), &modal_ab).is_err());

    // Prevention shields stay strictly on $x/$X and must not accept negative cast_x_effect_amount.
    let shield_ab = AbilityIR {
        key: "x-oid:spell:front".to_string(),
        ability_id: "spell:front".to_string(),
        face_id: Some("front".to_string()),
        event: "resolve".to_string(),
        active_zone: "stack".to_string(),
        destination: Some("graveyard".to_string()),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec!["damage.prevention.persistent_amount".to_string()],
        effects: vec![json!({
            "op": "create_damage_prevention_shield",
            "source": "$source",
            "duration": "until_end_of_turn",
            "mode": "amount",
            "subject": "$controller",
            "amount": {"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": -1}
        })],
        ..AbilityIR::default()
    };
    assert!(!has_bound_announced_x_prevention_shield(&shield_ab));

    // Prevention shields stay strictly on $x/$X and must not accept "$neg_x".
    let mut neg_x_shield = shield_ab;
    neg_x_shield.effects[0]["amount"] = json!("$neg_x");
    assert!(!has_bound_announced_x_prevention_shield(&neg_x_shield));
}

#[test]
fn multikicker_distinct_targets_lower_printed_x_units() {
    let mk_handler = json!({
        "event": "cast.cost",
        "handler_id": MULTIKICKER_COST_HANDLER,
        "multikicker": {
            "instance_id": "front:multikicker:line:1",
            "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0},
            "schema_version": 1
        },
        "requires_complete_card_program": true,
        "schema_version": 1
    });
    let mk_static = AbilityIR {
        key: "mk-oid:static:front:n1".to_string(),
        ability_id: "static:front:n1".to_string(),
        face_id: Some("front".to_string()),
        event: "cast.cost".to_string(),
        active_zone: "all".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec!["casting.multikicker.fixed_mana".to_string()],
        handlers: vec![mk_handler],
        ..AbilityIR::default()
    };
    let comet_ab = AbilityIR {
        key: "mk-oid:spell:front".to_string(),
        ability_id: "spell:front".to_string(),
        face_id: Some("front".to_string()),
        event: "resolve".to_string(),
        active_zone: "stack".to_string(),
        destination: Some("graveyard".to_string()),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![
            "casting.multikicker.fixed_mana".to_string(),
            "damage.batch.fixed_set".to_string(),
            "target.cardinality.multikicker_distinct".to_string(),
        ],
        target_schema: Some(json!({
            "categories": ["player", "permanent"],
            "multikicker_target_cost": {
                "instance_id": "front:multikicker:line:1",
                "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0},
                "schema_version": 1
            },
            "predicate": "damageable",
            "zones": ["player", "battlefield"]
        })),
        effects: vec![json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "multikicker_target_spell_version": 1
        })],
        provenance: json!({"template_id": "multikicker-distinct-targets-v1"}),
        ..AbilityIR::default()
    };
    let rec = base_record("mk-oid", "Comet Storm text.", Some("{X}{R}{R}"));
    let prog = base_program(
        "mk-oid",
        "Comet Storm text.",
        Some("{X}{R}{R}"),
        vec![comet_ab.clone(), mk_static.clone()],
    );
    let spec = lower_spell_cost(&LoweringContext::new(&rec, &prog, 6), &comet_ab)
        .expect("Comet Storm should lower CostSpec")
        .expect("expected CostSpec");
    assert_eq!(spec.x_units, 1);
    assert_eq!(spec.addons.len(), 1);

    let tajuru_ab = AbilityIR {
        capability_dependencies: vec![
            "casting.multikicker.fixed_mana".to_string(),
            "counter.producer.fixed_permanent_target_set_effect".to_string(),
            "target.cardinality.multikicker_distinct".to_string(),
        ],
        target_schema: Some(json!({
            "categories": ["permanent"],
            "multikicker_target_cost": {
                "instance_id": "front:multikicker:line:1",
                "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0},
                "schema_version": 1
            },
            "types_any": ["creature"],
            "zones": ["battlefield"]
        })),
        effects: vec![json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "multikicker_target_spell_version": 1
        })],
        ..comet_ab.clone()
    };
    let t_rec = base_record("mk-oid", "Strength of the Tajuru text.", Some("{X}{G}{G}"));
    let t_prog = base_program(
        "mk-oid",
        "Strength of the Tajuru text.",
        Some("{X}{G}{G}"),
        vec![tajuru_ab.clone(), mk_static],
    );
    let t_spec = lower_spell_cost(&LoweringContext::new(&t_rec, &t_prog, 6), &tajuru_ab)
        .expect("Strength of the Tajuru should lower CostSpec")
        .expect("expected CostSpec");
    assert_eq!(t_spec.x_units, 1);
    assert_eq!(t_spec.addons.len(), 1);

    // Missing multikicker_target_cost fails closed.
    let mut bad_ab = comet_ab;
    bad_ab.target_schema = Some(json!({
        "categories": ["player", "permanent"],
        "predicate": "damageable",
        "zones": ["player", "battlefield"]
    }));
    let bad_prog = base_program("mk-oid", "Bad.", Some("{X}{R}{R}"), vec![bad_ab.clone()]);
    assert!(lower_spell_cost(&LoweringContext::new(&rec, &bad_prog, 6), &bad_ab).is_err());
}

#[test]
fn lowers_batch7_repeatable_mode_spree_tiered_escalate_and_gift_costs() {
    let plain_rec = base_record("b7-oid", "Batch 7 spell.", Some("{1}{U}"));
    let spell_with_cost = |cost_schema: Value| AbilityIR {
        key: "b7-oid:spell:front".to_string(),
        ability_id: "spell:front".to_string(),
        face_id: Some("front".to_string()),
        event: "resolve".to_string(),
        active_zone: "stack".to_string(),
        destination: Some("graveyard".to_string()),
        trust_level: "trusted".to_string(),
        cost_schema: Some(cost_schema),
        ..AbilityIR::default()
    };

    // repeatable_mode_choices (v1 confluence, v2 4-mode, v3 5-mode)
    let rep_ab = spell_with_cost(json!({
        "repeatable_mode_choices": {
            "count": 3,
            "mode_ids": ["mode_1", "mode_2", "mode_3", "mode_4"],
            "schema_version": 2
        }
    }));
    let rep_prog = base_program(
        "b7-oid",
        "Batch 7 spell.",
        Some("{1}{U}"),
        vec![rep_ab.clone()],
    );
    let rep_spec = lower_spell_cost(&LoweringContext::new(&plain_rec, &rep_prog, 6), &rep_ab)
        .expect("repeatable_mode_choices should lower")
        .expect("expected CostSpec");
    assert_eq!(
        rep_spec.repeatable_modes,
        Some(RepeatableModeSpec {
            count: 3,
            mode_ids: vec![ModeId(0), ModeId(1), ModeId(2), ModeId(3)],
        })
    );
    // Reject unknown field / bad schema_version
    let bad_rep_ab = spell_with_cost(json!({
        "repeatable_mode_choices": {
            "count": 3,
            "mode_ids": ["mode_1", "mode_2"],
            "schema_version": 99
        }
    }));
    let bad_rep_prog = base_program(
        "b7-oid",
        "Batch 7 spell.",
        Some("{1}{U}"),
        vec![bad_rep_ab.clone()],
    );
    assert!(
        lower_spell_cost(
            &LoweringContext::new(&plain_rec, &bad_rep_prog, 6),
            &bad_rep_ab
        )
        .is_err()
    );

    // spree -> ModeManaPriceSpec with max_modes = len
    let spree_ab = spell_with_cost(json!({
        "spree": {
            "mode_costs": {
                "mode_1": {"GENERIC": 2, "W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0},
                "mode_2": {"GENERIC": 1, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0}
            },
            "schema_version": 1
        }
    }));
    let spree_prog = base_program(
        "b7-oid",
        "Batch 7 spell.",
        Some("{1}{U}"),
        vec![spree_ab.clone()],
    );
    let spree_spec =
        lower_spell_cost(&LoweringContext::new(&plain_rec, &spree_prog, 6), &spree_ab)
            .expect("spree should lower")
            .expect("expected CostSpec");
    assert_eq!(
        spree_spec.mode_mana_prices,
        Some(ModeManaPriceSpec {
            mode_costs: vec![
                ManaCost {
                    generic: 2,
                    colored: [0, 0, 1, 0, 0, 0],
                },
                ManaCost {
                    generic: 1,
                    colored: [0, 0, 0, 0, 0, 0],
                },
            ],
            max_modes: 2,
        })
    );

    // tiered -> ModeManaPriceSpec with max_modes = 1
    let tiered_ab = spell_with_cost(json!({
        "tiered": {
            "mode_costs": {
                "mode_1": {"GENERIC": 0, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
                "mode_2": {"GENERIC": 3, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
                "mode_3": {"GENERIC": 5, "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0}
            },
            "mode_labels": {
                "mode_1": "Thunder",
                "mode_2": "Thundara",
                "mode_3": "Thundaga"
            },
            "schema_version": 2
        }
    }));
    let tiered_prog = base_program(
        "b7-oid",
        "Batch 7 spell.",
        Some("{1}{U}"),
        vec![tiered_ab.clone()],
    );
    let tiered_spec =
        lower_spell_cost(&LoweringContext::new(&plain_rec, &tiered_prog, 6), &tiered_ab)
            .expect("tiered should lower")
            .expect("expected CostSpec");
    assert_eq!(
        tiered_spec
            .mode_mana_prices
            .as_ref()
            .map(|p| (p.mode_costs.len(), p.max_modes)),
        Some((3, 1))
    );

    // escalate_mana / escalate_tap / escalate_discard
    let esc_mana_ab = spell_with_cost(json!({
        "escalate_mana": {
            "mana": {"GENERIC": 1, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
            "mode_ids": ["mode_1", "mode_2", "mode_3"],
            "schema_version": 1
        }
    }));
    let esc_mana_prog = base_program(
        "b7-oid",
        "Batch 7 spell.",
        Some("{1}{U}"),
        vec![esc_mana_ab.clone()],
    );
    let esc_mana_spec =
        lower_spell_cost(&LoweringContext::new(&plain_rec, &esc_mana_prog, 6), &esc_mana_ab)
            .expect("escalate_mana should lower")
            .expect("expected CostSpec");
    assert_eq!(
        esc_mana_spec.escalate,
        Some(EscalateCostSpec {
            kind: EscalateKind::Mana(ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            mode_count: 3,
        })
    );

    let esc_tap_ab = spell_with_cost(json!({
        "escalate_tap": {
            "mode_ids": ["mode_1", "mode_2", "mode_3"],
            "schema_version": 1
        }
    }));
    let esc_tap_prog = base_program(
        "b7-oid",
        "Batch 7 spell.",
        Some("{1}{U}"),
        vec![esc_tap_ab.clone()],
    );
    let esc_tap_spec =
        lower_spell_cost(&LoweringContext::new(&plain_rec, &esc_tap_prog, 6), &esc_tap_ab)
            .expect("escalate_tap should lower")
            .expect("expected CostSpec");
    assert_eq!(
        esc_tap_spec.escalate,
        Some(EscalateCostSpec {
            kind: EscalateKind::TapCreature,
            mode_count: 3,
        })
    );

    let esc_disc_ab = spell_with_cost(json!({
        "escalate_discard": {
            "mode_ids": ["mode_1", "mode_2", "mode_3"],
            "schema_version": 1
        }
    }));
    let esc_disc_prog = base_program(
        "b7-oid",
        "Batch 7 spell.",
        Some("{1}{U}"),
        vec![esc_disc_ab.clone()],
    );
    let esc_disc_spec =
        lower_spell_cost(&LoweringContext::new(&plain_rec, &esc_disc_prog, 6), &esc_disc_ab)
            .expect("escalate_discard should lower")
            .expect("expected CostSpec");
    assert_eq!(
        esc_disc_spec.escalate,
        Some(EscalateCostSpec {
            kind: EscalateKind::Discard,
            mode_count: 3,
        })
    );

    // Gift lossless carriers
    let gift_card_ab = spell_with_cost(json!({"gift_a_card": {"schema_version": 1}}));
    let gift_card_prog = base_program(
        "b7-oid",
        "Batch 7 spell.",
        Some("{1}{U}"),
        vec![gift_card_ab.clone()],
    );
    assert_eq!(
        lower_spell_cost(
            &LoweringContext::new(&plain_rec, &gift_card_prog, 6),
            &gift_card_ab
        )
        .expect("gift_a_card should lower")
        .expect("expected CostSpec")
        .gift,
        Some(GiftCostSpec {
            kind: GiftKind::Card,
        })
    );

    let gift_turn_ab = spell_with_cost(json!({"gift_an_extra_turn": {"schema_version": 1}}));
    let gift_turn_prog = base_program(
        "b7-oid",
        "Batch 7 spell.",
        Some("{1}{U}"),
        vec![gift_turn_ab.clone()],
    );
    assert_eq!(
        lower_spell_cost(
            &LoweringContext::new(&plain_rec, &gift_turn_prog, 6),
            &gift_turn_ab
        )
        .expect("gift_an_extra_turn should lower")
        .expect("expected CostSpec")
        .gift,
        Some(GiftCostSpec {
            kind: GiftKind::ExtraTurn,
        })
    );

    // Gift target-identical v2 (Parting Gust) lowers cleanly
    let same_target = json!({
        "categories": ["permanent"],
        "count": 1,
        "token": false,
        "types_any": ["creature"],
        "zones": ["battlefield"]
    });
    let mut gift_fish_v2_ab = spell_with_cost(json!({
        "gift_a_tapped_fish": {
            "promised": same_target,
            "schema_version": 2,
            "unpromised": same_target
        }
    }));
    gift_fish_v2_ab.target_schema = Some(same_target.clone());
    let gift_fish_v2_prog = base_program(
        "b7-oid",
        "Batch 7 spell.",
        Some("{1}{U}"),
        vec![gift_fish_v2_ab.clone()],
    );
    assert_eq!(
        lower_spell_cost(
            &LoweringContext::new(&plain_rec, &gift_fish_v2_prog, 6),
            &gift_fish_v2_ab
        )
        .expect("gift_a_tapped_fish v2 with identical targets should lower")
        .expect("expected CostSpec")
        .gift,
        Some(GiftCostSpec {
            kind: GiftKind::Fish,
        })
    );

    // Gift target-divergent v1 fails closed
    let gift_div_ab = spell_with_cost(json!({
        "gift_a_tapped_fish": {
            "promised": {"categories": ["permanent"], "count": 1, "types_none": ["land"], "zones": ["battlefield"]},
            "schema_version": 1,
            "unpromised": {"categories": ["permanent"], "count": 1, "types_any": ["creature"], "zones": ["battlefield"]}
        }
    }));
    let gift_div_prog = base_program(
        "b7-oid",
        "Batch 7 spell.",
        Some("{1}{U}"),
        vec![gift_div_ab.clone()],
    );
    assert!(
        lower_spell_cost(
            &LoweringContext::new(&plain_rec, &gift_div_prog, 6),
            &gift_div_ab
        )
        .is_err()
    );
}

#[test]
fn two_zone_counts_and_independent_thresholds_preserve_distinct_units() {
    let rec = base_record("source", "Price.", Some("{5}"));
    let prog = base_program("source", "Price.", Some("{5}"), vec![]);
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let ab = AbilityIR {
        event: "cast.cost.modify".into(), active_zone: "all".into(), trust_level: "trusted".into(),
        capability_dependencies: vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID.into()],
        ..Default::default()
    };
    let query = |zone:&str, kind:&str| json!({
        "scope":"controller_zone","schema_version":1,"query":{
            "zones":[zone],"types_all":[kind],"types_any":[],"subtypes_all":[],
            "colors_any":[],"colors_all":[],"controller":null,"owner":null,"tapped":null,
            "token":if zone == "graveyard" {json!(false)} else {Value::Null},
            "known_to_actor":null,"exclude_ref":null,"excluded_types":[],"keywords_all":[],
            "supertypes_all":[],"include_phased_out":false
        }
    });
    let term = |queries:Vec<Value>, threshold:bool| json!({
        "reduction":{"GENERIC":1},"schema_version":1,"metric":{
            "kind":if threshold {"fixed_public_threshold"} else {"object_count"},
            "color":null,"minimum":threshold.then_some(1),"maximum":null,"require_all":false,
            "turn_fact":null,"schema_version":1,"queries":queries
        }
    });
    let read = |terms:Vec<Value>| {
        let handler = json!({"schema_version":1,"event":"cast.cost.modify",
            "handler_id":"modification.cast-cost.self-public.v1","reduction":{"schema_version":1,"terms":terms}});
        lower_self_public_reduction(&ctx, &ab, handler.as_object().unwrap())
    };
    let exile = query("exile", "creature");
    let grave = query("graveyard", "creature");
    assert!(matches!(read(vec![term(vec![exile, grave.clone()],false)]).unwrap(),
        AbilityKind::CastCost { modifier: CastCostModifier { quantity:Some(QueryQuantity {
            domain:QueryDomain::Sum { .. }, .. }), .. } }));
    assert!(read(vec![term(vec![grave.clone(),grave],false)]).is_err());
    let first = term(vec![query("battlefield","artifact")],true);
    let second = term(vec![query("battlefield","enchantment")],true);
    assert!(matches!(read(vec![first.clone(),second]).unwrap(),
        AbilityKind::CastCost { modifier: CastCostModifier {
            rule:Some(CastPriceRule::IndependentThresholds { .. }), .. } }));
    assert!(read(vec![first.clone(), first]).is_err());
}

#[test]
fn optional_life_color_lowering_binds_printed_face_and_exact_carrier() {
    let text = optional_life_color::printed_clause(ManaColor::Green).unwrap();
    let record = base_record("source", &text, Some("{G}"));
    let program = base_program("source", &text, Some("{G}"), vec![]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let ability = AbilityIR {
        event: FIXED_SPELL_COST_REDUCTION_EVENT.into(),
        active_zone: "battlefield".into(),
        trust_level: "trusted".into(),
        face_id: Some("front".into()),
        provenance: json!({"source_span":{"line":1}}),
        capability_dependencies: vec![
            "casting.additional_cost.fixed_life_payment".into(),
            "casting.cost.optional_life_colored_reduction".into(),
        ],
        handlers: vec![json!({
            "handler_id": optional_life_color::HANDLER,
            "schema_version": 1, "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "requires_complete_card_program": true,
            "cost":{"schema_version":1,"color":"G","life":2,"reduction":1}
        })],
        ..Default::default()
    };
    let check = |ability| lower_cost_modifier(&ctx.for_ability(ability).unwrap(), ability);
    assert!(matches!(check(&ability).unwrap(), Some(AbilityKind::CastCost { modifier })
        if modifier == CastCostModifier::optional_life_colored_reduction(ManaColor::Green)));
    for (field, value) in [("color", json!("R")), ("life", json!(1)), ("reduction", json!(2))] {
        let mut wrong = ability.clone();
        wrong.handlers[0]["cost"][field] = value;
        assert!(lower_cost_modifier(&ctx.for_ability(&wrong).unwrap(), &wrong).is_err());
    }
}

#[test]
fn cast_price_origin_ordinal_and_colored_roles_are_closed() {
    let rec = base_record("source", "Price.", Some("{3}"));
    let prog = base_program("source", "Price.", Some("{3}"), vec![]);
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let ab = AbilityIR {
        event: "cast.cost.modify".into(), active_zone: "battlefield".into(),
        trust_level: "trusted".into(),
        capability_dependencies: vec![FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID.into()],
        ..Default::default()
    };
    let mut raw = json!({
        "schema_version":2, "turn_relation":"any", "ordinal":"second",
        "affected_controller":"source_controller", "predicates_any":[{"types_all":["creature"]}],
        "cast_origin_zones":[], "excluded_cast_origin_zones":[], "mana_adjustment":{"GENERIC":-1},
        "minimum_mana_value":null, "maximum_mana_value":null, "multiplier":null
    });
    let read = |v:&Value| lower_typed_fixed_modifier(&ctx, &ab, v, 3, None);
    assert!(matches!(read(&raw).unwrap(), AbilityKind::CastCost { modifier: CastCostModifier {
        rule: Some(CastPriceRule::SecondSpell), .. } }));
    raw["cast_origin_zones"] = json!(["graveyard"]);
    assert!(read(&raw).is_err());
    raw["ordinal"] = json!("any");
    assert!(matches!(read(&raw).unwrap(), AbilityKind::CastCost { modifier: CastCostModifier {
        rule: Some(CastPriceRule::FromGraveyard), .. } }));
    raw["cast_origin_zones"] = json!(["library"]);
    assert!(read(&raw).is_err());
    raw["cast_origin_zones"] = json!([]);
    raw["mana_adjustment"] = json!({"B":-1,"R":-1});
    assert!(matches!(read(&raw).unwrap(), AbilityKind::CastCost { modifier: CastCostModifier {
        rule: Some(CastPriceRule::Colored { adjustment: [0,0,-1,-1,0] }), .. } }));
    raw["mana_adjustment"]["G"] = json!(-1);
    assert!(read(&raw).is_err());
}

#[test]
fn targeted_tax_requires_closed_opponent_source_or_commander_scope() {
    let rec = base_record("tax", "Targeted tax.", Some("{3}{U}"));
    let make = |subject: &str, generic: i32| AbilityIR {
        event: "cast.cost.modify".into(),
        active_zone: "battlefield".into(),
        trust_level: "trusted".into(),
        capability_dependencies: vec![TARGETED_FIXED_GENERIC_CAPABILITY.into()],
        handlers: vec![json!({
            "event": "cast.cost.modify",
            "handler_id": additional::TARGETED_FIXED_COST_HANDLER_ID,
            "modifier": {"schema_version": 1, "subject": subject, "generic": generic},
            "schema_version": 1,
        })],
        ..AbilityIR::default()
    };
    let lower = |ab: &AbilityIR| {
        let prog = base_program("tax", "Targeted tax.", Some("{3}{U}"), vec![ab.clone()]);
        lower_cost_modifier(&LoweringContext::new(&rec, &prog, 6), ab)
    };
    for (subject, increase) in [("source", 2), ("controlled_commander", 3)] {
        let Some(AbilityKind::CastCost { modifier }) = lower(&make(subject, increase)).unwrap()
        else {
            panic!("expected targeted tax");
        };
        assert!(modifier.requires_v6());
        assert!(!modifier.applies_to_self);
        assert_eq!(modifier.affected_controller, AffectedSpellController::Opponents);
        assert_eq!(modifier.generic_increase, increase as u16);
        let target = modifier.target_condition.unwrap();
        assert_eq!(target.zones, vec![Zone::Battlefield]);
        assert_eq!(target.is_source, subject == "source");
        if subject == "controlled_commander" {
            assert_eq!(target.commander, Some(true));
            assert_eq!(target.controller, ControllerRelation::ContextController);
        }
    }
    for bad in [make("spell_target", 2), make("source", -1), make("source", 65536)] {
        assert!(lower(&bad).is_err());
    }
    let mut missing = make("source", 2);
    missing.capability_dependencies.clear();
    assert!(lower(&missing).is_err());
    let mut duplicate = make("source", 2);
    duplicate.handlers.push(duplicate.handlers[0].clone());
    assert!(lower(&duplicate).is_err());
    let mut wrong_zone = make("source", 2);
    wrong_zone.active_zone = "all".into();
    assert!(lower(&wrong_zone).is_err());
}

#[test]
fn lowers_targeted_fixed_v2_and_rejects_unrepresented() {
    let rec = base_record("tf2-oid", "Targeted reduction spell.", Some("{3}{U}"));
    let mk_ab = |generic: i32, subject: &str, target_schema: Value| AbilityIR {
        event: "cast.cost.modify".to_string(),
        active_zone: "all".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![
            TARGETED_SELF_REDUCTION_CAPABILITY.to_string(),
            TARGETED_FIXED_GENERIC_CAPABILITY.to_string(),
        ],
        handlers: vec![json!({
            "event": "cast.cost.modify",
            "handler_id": "modification.cast-cost.targeted-fixed.v1",
            "modifier": {
                "generic": generic,
                "schema_version": 2,
                "subject": subject,
                "target_schema": target_schema,
            },
            "schema_version": 1,
        })],
        ..AbilityIR::default()
    };
    let lower_one = |ab: &AbilityIR| {
        let prog = base_program("tf2-oid", "Targeted reduction spell.", Some("{3}{U}"), vec![ab.clone()]);
        lower_cost_modifier(&LoweringContext::new(&rec, &prog, 6), ab)
    };

    // Battlefield tapped creature
    let tapped = mk_ab(
        -2,
        "spell_target",
        json!({
            "categories": ["permanent"],
            "count": 1,
            "state_predicate": {
                "counter_name": null,
                "entered_this_turn": false,
                "minimum_counter_count": null,
                "tapped": true,
            },
            "types_any": ["creature"],
            "zones": ["battlefield"],
        }),
    );
    let Some(AbilityKind::CastCost { modifier }) = lower_one(&tapped).expect("tapped v2") else {
        panic!("expected CastCost");
    };
    assert!(modifier.applies_to_self);
    assert_eq!(modifier.generic_reduction, 2);
    let tc = modifier.target_condition.expect("target_condition");
    assert_eq!(tc.zones, vec![Zone::Battlefield]);
    assert_eq!(tc.tapped, Some(true));
    assert_eq!(tc.types_any, vec![CardType::Creature]);

    let mut stack_discount = json!({
        "zones": ["stack"], "categories": ["spell", "ability"], "count": 1,
        "predicate": "stack_targets_controlled_power_seven_creature_v1", "source_exclusion": true,
    });
    assert!(lower_one(&mk_ab(-7, "spell_target", stack_discount.clone())).is_err());
    stack_discount["source_exclusion"] = json!(false);
    assert!(lower_one(&mk_ab(-7, "spell_target", stack_discount)).is_err());

    // Combat state: attacking_or_tapped
    let combat = mk_ab(
        -1,
        "spell_target",
        json!({
            "categories": ["permanent"],
            "combat_state": "attacking_or_tapped",
            "count": 1,
            "types_any": ["creature"],
            "zones": ["battlefield"],
        }),
    );
    let Some(AbilityKind::CastCost { modifier }) = lower_one(&combat).expect("combat v2") else {
        panic!("expected CastCost");
    };
    assert_eq!(
        modifier.target_condition.unwrap().combat_state,
        Some(CombatStateFilter::AttackingOrTapped)
    );

    // Damage history: was_dealt_damage
    let dmg = mk_ab(
        -3,
        "spell_target",
        json!({
            "categories": ["permanent"],
            "count": 1,
            "damage_history": {"kind": "was_dealt_damage"},
            "types_any": ["creature"],
            "zones": ["battlefield"],
        }),
    );
    let Some(AbilityKind::CastCost { modifier }) = lower_one(&dmg).expect("damage_history v2") else {
        panic!("expected CastCost");
    };
    assert_eq!(
        modifier.target_condition.unwrap().damage_history,
        Some(DamageHistoryFilter::WasDealtDamage)
    );

    // Exact mana value
    let mv = mk_ab(
        -2,
        "spell_target",
        json!({
            "categories": ["permanent"],
            "count": 1,
            "mana_value": 1,
            "zones": ["battlefield"],
        }),
    );
    let Some(AbilityKind::CastCost { modifier }) = lower_one(&mv).expect("mana_value v2") else {
        panic!("expected CastCost");
    };
    assert_eq!(
        modifier.target_condition.unwrap().mana_value,
        Some(ManaValueFilter::Equal(1))
    );

    // Controller relation + +1/+1 counter minimum
    let counter = mk_ab(
        -1,
        "spell_target",
        json!({
            "categories": ["permanent"],
            "controller_relation": "you",
            "count": 1,
            "state_predicate": {
                "counter_name": "+1/+1",
                "entered_this_turn": false,
                "minimum_counter_count": 1,
                "tapped": null,
            },
            "types_any": ["creature"],
            "zones": ["battlefield"],
        }),
    );
    let Some(AbilityKind::CastCost { modifier }) = lower_one(&counter).expect("counter v2") else {
        panic!("expected CastCost");
    };
    let tc = modifier.target_condition.unwrap();
    assert_eq!(tc.controller, ControllerRelation::ContextController);
    assert!(tc.state_predicate.is_some());

    // Stack + source_exclusion + colors_any
    let stack = mk_ab(
        -2,
        "spell_target",
        json!({
            "categories": ["spell"],
            "colors_any": ["U"],
            "count": 1,
            "source_exclusion": true,
            "zones": ["stack"],
        }),
    );
    let Some(AbilityKind::CastCost { modifier }) = lower_one(&stack).expect("stack v2") else {
        panic!("expected CastCost");
    };
    let tc = modifier.target_condition.unwrap();
    assert_eq!(tc.zones, vec![Zone::Stack]);
    assert!(tc.exclude_source);
    assert_eq!(tc.colors_any, vec![ManaColor::Blue]);

    // Graveyard + mana_value_max
    let gy = mk_ab(
        -3,
        "spell_target",
        json!({
            "categories": ["card"],
            "count": 1,
            "mana_value_max": 3,
            "types_any": ["creature"],
            "zones": ["graveyard"],
        }),
    );
    let Some(AbilityKind::CastCost { modifier }) = lower_one(&gy).expect("graveyard v2") else {
        panic!("expected CastCost");
    };
    let tc = modifier.target_condition.unwrap();
    assert_eq!(tc.zones, vec![Zone::Graveyard]);
    assert_eq!(tc.mana_value, Some(ManaValueFilter::AtMost(3)));

    // Token + keywords_all + supertypes_any
    let kw = mk_ab(
        -1,
        "spell_target",
        json!({
            "categories": ["permanent"],
            "count": 1,
            "keywords_all": ["flying"],
            "supertypes_any": ["legendary"],
            "token": true,
            "types_all": ["creature"],
            "zones": ["battlefield"],
        }),
    );
    let Some(AbilityKind::CastCost { modifier }) = lower_one(&kw).expect("kw v2") else {
        panic!("expected CastCost");
    };
    let tc = modifier.target_condition.unwrap();
    assert_eq!(tc.token, Some(true));
    assert_eq!(tc.keywords_all, vec![Keyword::Flying]);
    assert_eq!(tc.legendary, Some(true));
    assert!(tc.supertypes_all.is_empty());

    // Fail-closed: Not of This World named predicate + spell/ability categories
    let notw = mk_ab(
        -7,
        "spell_target",
        json!({
            "categories": ["spell", "ability"],
            "count": 1,
            "predicate": "stack_targets_controlled_power_seven_creature_v1",
            "source_exclusion": true,
            "zones": ["stack"],
        }),
    );
    assert!(lower_one(&notw).is_err());

    // Fail-closed: positive generic increase
    let inc = mk_ab(
        2,
        "spell_target",
        json!({"categories": ["permanent"], "count": 1, "zones": ["battlefield"]}),
    );
    assert!(lower_one(&inc).is_err());

    // Fail-closed: wrong subject
    let bad_subj = mk_ab(
        -2,
        "source",
        json!({"categories": ["permanent"], "count": 1, "zones": ["battlefield"]}),
    );
    assert!(lower_one(&bad_subj).is_err());

    // Fail-closed: multi-entry supertypes_any
    let multi_sup = mk_ab(
        -2,
        "spell_target",
        json!({
            "categories": ["permanent"],
            "count": 1,
            "supertypes_any": ["legendary", "snow"],
            "zones": ["battlefield"],
        }),
    );
    assert!(lower_one(&multi_sup).is_err());

    // Fail-closed: contradictory mana_value and mana_value_max
    let both_mv = mk_ab(
        -2,
        "spell_target",
        json!({
            "categories": ["permanent"],
            "count": 1,
            "mana_value": 1,
            "mana_value_max": 3,
            "zones": ["battlefield"],
        }),
    );
    assert!(lower_one(&both_mv).is_err());
}

#[test]
fn lowers_wave4f_party_opponent_sum_mv_and_turn_facts_on_v6() {
    let rec = base_record("oid", "This spell costs less to cast.", Some("{6}{B}"));
    let prog = base_program(
        "oid",
        "This spell costs less to cast.",
        Some("{6}{B}"),
        Vec::new(),
    );
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);

    let mk_self_metric_ab = |metric: Value| AbilityIR {
        key: "oid:static:front:wave4f".to_string(),
        ability_id: "static:front:wave4f".to_string(),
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

    // 1. party_size (schema_version 2 counter envelope)
    let party_ab = mk_self_metric_ab(json!({
        "color": null,
        "counter_name": null,
        "kind": "party_size",
        "maximum": null,
        "minimum": null,
        "queries": [],
        "require_all": false,
        "schema_version": 2,
        "turn_fact": null
    }));
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &party_ab).expect("party_size v6")
    else {
        panic!("expected CastCost modifier");
    };
    let qty = modifier.quantity.expect("party_size quantity");
    assert_eq!(qty.domain, QueryDomain::PartySize);
    assert_eq!(qty.predicate, ObjectPredicate::default());
    assert_eq!(qty.reduction, QueryReduction::Count);
    assert!(lower_cost_modifier(&ctx_v5, &party_ab).is_err());

    // 2. opponent_count (schema_version 1 envelope)
    let opp_ab = mk_self_metric_ab(json!({
        "color": null,
        "kind": "opponent_count",
        "maximum": null,
        "minimum": null,
        "queries": [],
        "require_all": false,
        "schema_version": 1,
        "turn_fact": null
    }));
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &opp_ab).expect("opponent_count v6")
    else {
        panic!("expected CastCost modifier");
    };
    let qty = modifier.quantity.expect("opponent_count quantity");
    assert_eq!(qty.domain, QueryDomain::OpponentCount);
    assert_eq!(qty.predicate, ObjectPredicate::default());
    assert_eq!(qty.reduction, QueryReduction::Count);
    assert!(lower_cost_modifier(&ctx_v5, &opp_ab).is_err());

    // 3. total_mana_value (QueryReduction::SumManaValue)
    let tmv_ab = mk_self_metric_ab(json!({
        "color": null,
        "kind": "total_mana_value",
        "maximum": null,
        "minimum": null,
        "queries": [{
            "query": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": ["creature"],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": ["artifact"],
                "types_any": [],
                "zones": ["battlefield"]
            },
            "schema_version": 1,
            "scope": "controller_zone"
        }],
        "require_all": false,
        "schema_version": 1,
        "turn_fact": null
    }));
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &tmv_ab).expect("total_mana_value v6")
    else {
        panic!("expected CastCost modifier");
    };
    let qty = modifier.quantity.expect("total_mana_value quantity");
    assert_eq!(qty.domain, QueryDomain::Battlefield);
    assert_eq!(qty.reduction, QueryReduction::SumManaValue);
    assert_eq!(qty.predicate.types_all, vec![CardType::Artifact]);
    assert_eq!(qty.predicate.types_none, vec![CardType::Creature]);
    assert!(lower_cost_modifier(&ctx_v5, &tmv_ab).is_err());

    // 4. Newly wired turn_fact conditions
    let cast_is_ab = mk_self_metric_ab(json!({
        "color": null,
        "kind": "turn_fact",
        "maximum": null,
        "minimum": null,
        "queries": [],
        "require_all": false,
        "schema_version": 1,
        "turn_fact": "controller_cast_instant_or_sorcery"
    }));
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &cast_is_ab).expect("controller_cast_instant_or_sorcery")
    else {
        panic!("expected CastCost modifier");
    };
    assert_eq!(
        modifier.condition,
        Some(PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::InstantOrSorcerySpellsCast {
                    scope: ZoneScope::Controller,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            minimum: 1,
        })
    );

    let opp_two_ab = mk_self_metric_ab(json!({
        "color": null,
        "kind": "turn_fact",
        "maximum": null,
        "minimum": null,
        "queries": [],
        "require_all": false,
        "schema_version": 1,
        "turn_fact": "opponent_cast_two_spells"
    }));
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &opp_two_ab).expect("opponent_cast_two_spells")
    else {
        panic!("expected CastCost modifier");
    };
    assert_eq!(
        modifier.condition,
        Some(PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                    scope: ZoneScope::Opponent,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            minimum: 2,
        })
    );

    // 5. Newly wired turn_value metrics
    for (fact, expected_metric) in [
        (
            "controller_attacked_creature_count",
            TurnMetric::CreaturesAttacked {
                scope: ZoneScope::Controller,
            },
        ),
        (
            "controller_discarded_count",
            TurnMetric::CardsDiscarded {
                scope: ZoneScope::Controller,
            },
        ),
        (
            "controller_sacrificed_permanent_count",
            TurnMetric::PermanentsSacrificed {
                scope: ZoneScope::Controller,
                card_type: None,
            },
        ),
        (
            "creature_death_count",
            TurnMetric::CreaturesDied {
                scope: ZoneScope::AllPlayers,
            },
        ),
    ] {
        let tv_ab = mk_self_metric_ab(json!({
            "color": null,
            "counter_name": null,
            "kind": "turn_value",
            "maximum": null,
            "minimum": null,
            "queries": [],
            "require_all": false,
            "schema_version": 2,
            "turn_fact": fact
        }));
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &tv_ab).expect(fact)
        else {
            panic!("expected CastCost modifier for {fact}");
        };
        let qty = modifier.quantity.expect("turn_value quantity");
        assert_eq!(qty.domain, QueryDomain::TurnHistory(expected_metric));
        assert_eq!(qty.reduction, QueryReduction::Count);
    }
}

#[test]
fn splice_cast_cost_lowers_to_ability_kind_splice_and_rejects_mixed_handlers() {
    use np_card_program::artifacts::cost::SpliceQuality;

    let rec = base_record("oid-splice", "Add {R}{R}{R}. Splice onto Arcane {1}{R}.", Some("{1}{R}"));
    let prog = base_program("oid-splice", "Add {R}{R}{R}. Splice onto Arcane {1}{R}.", Some("{1}{R}"), vec![]);
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let handler = json!({
        "event": "cast.cost",
        "handler_id": splice::SPLICE_HANDLER_ID,
        "requires_complete_card_program": true,
        "schema_version": 1,
        "splice": {
            "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 1, "U": 0, "W": 0},
            "quality": "arcane",
            "schema_version": 1,
            "zone_change": null
        }
    });
    let ability = AbilityIR {
        key: "oid-splice:static:front:n2".to_string(),
        ability_id: "static:front:n2".to_string(),
        face_id: Some("front".to_string()),
        event: "cast.cost".to_string(),
        active_zone: "hand".to_string(),
        trust_level: "trusted".to_string(),
        handlers: vec![handler.clone()],
        ..AbilityIR::default()
    };
    let lowered = lower_cost_modifier(&ctx_v6, &ability)
        .expect("splice lowers cleanly")
        .expect("produces AbilityKind::Splice");
    match lowered {
        AbilityKind::Splice { spec } => {
            assert_eq!(spec.quality, SpliceQuality::Arcane);
            let mana = spec.mana.expect("mana splice cost");
            assert_eq!(mana.generic, 1);
            assert_eq!(mana.colored[3], 1);
        }
        other => panic!("expected AbilityKind::Splice, got {other:?}"),
    }

    let mixed = AbilityIR {
        handlers: vec![
            handler,
            json!({ "handler_id": "casting.cost.unexpected.v1" }),
        ],
        ..ability
    };
    assert!(lower_cost_modifier(&ctx_v6, &mixed).is_err());
}

#[test]
fn self_reduction_counts_distinct_graveyard_instant_sorcery_mana_values() {
    let rec = base_record("distinct", "Reduction.", Some("{8}{U}{R}"));
    let prog = base_program("distinct", "Reduction.", Some("{8}{U}{R}"), vec![]);
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ability = AbilityIR {
        event: "cast.cost.modify".into(),
        active_zone: "all".into(),
        trust_level: "trusted".into(),
        capability_dependencies: vec![
            "casting.cost.self_public_reduction".into(),
            PUBLIC_AGGREGATE_CAPABILITY.into(),
            "quantity_expression.distinct_public_characteristic_count".into(),
        ],
        handlers: vec![json!({
            "event": "cast.cost.modify",
            "handler_id": "modification.cast-cost.self-public.v1",
            "schema_version": 1,
            "reduction": {"schema_version": 1, "terms": [{
                "schema_version": 1, "reduction": {"GENERIC": 2},
                "metric": {
                    "schema_version": 3, "kind": "public_characteristic_aggregate",
                    "queries": [], "require_all": false, "turn_fact": null,
                    "minimum": null, "maximum": null, "counter_name": null, "color": null,
                    "aggregate": {
                        "schema_version": 2, "controller_relation": "source_controller",
                        "characteristic": "mana_value", "reduction": "distinct_count",
                        "query": {
                            "colors_all": [], "colors_any": [], "controller": null,
                            "exclude_ref": null, "excluded_types": [], "include_phased_out": false,
                            "keywords_all": [], "known_to_actor": null, "owner": null,
                            "subtypes_all": [], "supertypes_all": [], "tapped": null,
                            "token": false, "types_all": [], "types_any": ["instant", "sorcery"],
                            "zones": ["graveyard"]
                        }
                    }
                }
            }]}
        })],
        ..AbilityIR::default()
    };
    let Some(AbilityKind::CastCost { modifier }) = lower_cost_modifier(&ctx, &ability).unwrap()
    else {
        panic!("expected self reduction");
    };
    assert_eq!(modifier.generic_reduction, 2);
    let quantity = modifier.quantity.unwrap();
    assert_eq!(quantity.domain, QueryDomain::Graveyard { scope: ZoneScope::Controller });
    assert_eq!(quantity.reduction, QueryReduction::DistinctManaValues);
    assert!(lower_cost_modifier(&LoweringContext::new(&rec, &prog, 5), &ability).is_err());
    let mut missing = ability.clone();
    missing.capability_dependencies.pop();
    assert!(lower_cost_modifier(&ctx, &missing).is_err());
    ability.handlers[0]["reduction"]["terms"][0]["metric"]["aggregate"]["query"]["zones"] =
        json!(["hand"]);
    assert!(lower_cost_modifier(&ctx, &ability).is_err());
}

#[test]
fn self_public_reduction_lowers_distinct_name_count_and_attacking_controller() {
    let rec = base_record("oid-w9d-b085", "This spell costs {X} less to cast.", Some("{5}{G}"));
    let prog = base_program("oid-w9d-b085", "This spell costs {X} less to cast.", Some("{5}{G}"), vec![]);
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);

    let distinct_handler = json!({
        "event": "cast.cost.modify",
        "handler_id": "modification.cast-cost.self-public.v1",
        "reduction": {
            "schema_version": 1,
            "terms": [{
                "metric": {
                    "color": null,
                    "counter_name": null,
                    "kind": "distinct_name_count",
                    "maximum": null,
                    "minimum": null,
                    "queries": [{
                        "query": {
                            "colors_all": [], "colors_any": [], "controller": null,
                            "exclude_ref": null, "excluded_types": [], "include_phased_out": false,
                            "keywords_all": [], "known_to_actor": null, "owner": null,
                            "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null,
                            "types_all": ["land"], "types_any": [], "zones": ["battlefield"]
                        },
                        "schema_version": 1,
                        "scope": "controller_zone"
                    }],
                    "require_all": false,
                    "schema_version": 2,
                    "turn_fact": null
                },
                "reduction": {"GENERIC": 1},
                "schema_version": 1
            }]
        },
        "schema_version": 1
    });
    let distinct_ability = AbilityIR {
        key: "oid-w9d-b085:static:front:n1".to_string(),
        ability_id: "static:front:n1".to_string(),
        face_id: Some("front".to_string()),
        event: "cast.cost.modify".to_string(),
        active_zone: "all".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec!["casting.cost.self_public_reduction".to_string()],
        handlers: vec![distinct_handler],
        ..AbilityIR::default()
    };
    let distinct_lowered = lower_cost_modifier(&ctx_v6, &distinct_ability)
        .expect("distinct_name_count lowers cleanly")
        .expect("produces CastCost");
    match distinct_lowered {
        AbilityKind::CastCost { modifier } => {
            assert!(modifier.applies_to_self);
            assert_eq!(modifier.generic_reduction, 1);
            let qty = modifier.quantity.expect("distinct_name_count quantity");
            assert_eq!(qty.domain, QueryDomain::Battlefield);
            assert_eq!(qty.reduction, QueryReduction::DistinctPublicNames);
            assert_eq!(qty.predicate.types_all, vec![CardType::Land]);
            assert_eq!(qty.predicate.controller, ControllerRelation::ContextController);
        }
        other => panic!("expected CastCost, got {other:?}"),
    }

    let attack_handler = json!({
        "event": "cast.cost.modify",
        "handler_id": "modification.cast-cost.self-public.v1",
        "reduction": {
            "schema_version": 1,
            "terms": [{
                "metric": {
                    "color": null,
                    "counter_name": null,
                    "kind": "creature_attacking_controller",
                    "maximum": null,
                    "minimum": null,
                    "queries": [],
                    "require_all": false,
                    "schema_version": 4,
                    "turn_fact": null
                },
                "reduction": {"GENERIC": 2},
                "schema_version": 1
            }]
        },
        "schema_version": 1
    });
    let attack_ability = AbilityIR {
        key: "oid-w9d-b085:static:front:n2".to_string(),
        ability_id: "static:front:n2".to_string(),
        face_id: Some("front".to_string()),
        event: "cast.cost.modify".to_string(),
        active_zone: "all".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![
            "casting.cost.self_attacking_controller".to_string(),
            "casting.cost.self_public_reduction".to_string(),
        ],
        handlers: vec![attack_handler],
        ..AbilityIR::default()
    };
    let attack_lowered = lower_cost_modifier(&ctx_v6, &attack_ability)
        .expect("creature_attacking_controller lowers cleanly")
        .expect("produces CastCost");
    match attack_lowered {
        AbilityKind::CastCost { modifier } => {
            assert!(modifier.applies_to_self);
            assert_eq!(modifier.generic_reduction, 2);
            assert!(modifier.quantity.is_none());
            let cond = modifier.condition.expect("attacking controller condition");
            match cond {
                PublicCondition::QuantityAtLeast { quantity, minimum, .. } => {
                    assert_eq!(minimum, 1);
                    assert_eq!(quantity.domain, QueryDomain::Battlefield);
                    assert_eq!(quantity.reduction, QueryReduction::Count);
                    assert_eq!(quantity.predicate.types_all, vec![CardType::Creature]);
                    assert_eq!(quantity.predicate.combat_state, Some(CombatStateFilter::AttackingActor));
                }
                other => panic!("expected QuantityAtLeast, got {other:?}"),
            }
        }
        other => panic!("expected CastCost, got {other:?}"),
    }

    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
    assert!(lower_cost_modifier(&ctx_v5, &distinct_ability).is_err());
    assert!(lower_cost_modifier(&ctx_v5, &attack_ability).is_err());
}
