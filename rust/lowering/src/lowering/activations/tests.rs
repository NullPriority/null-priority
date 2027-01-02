use super::*;
use serde_json::{Map, Value, json};
use crate::lowering::targets::lower_targets;
use crate::lowering::context::LoweringContext;
use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
use np_card_program::artifacts::activation_requirements::{ActivationPriceOption, PriceOptionId, SourceCounterCost};
use np_card_program::artifacts::cost::ObjectCost;
use np_card_program::artifacts::quantity::{ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction, TurnMetric, ZoneScope};
use np_card_program::artifacts::selected_cost::{PayerAccess, SelectedCost, SelectedOperation, SourceRelation};
use np_card_program::artifacts::{CardType, CounterKind, ManaColor, ManaCost, ObjectPredicate};
use np_card_program::artifacts::activation::{ActivationAccess, ActivationResult, ActivationTiming, ManaColorDomain, ManaOutput, ManaSpendRestriction};
use np_card_program::artifacts::activation_requirements::{ActivationRequirements, ActivationUseLimit, AttachmentActivation};
use super::catalog::{CATALOG, CREW, FIXED_COUNTER_KEYWORD, FIXED_RESULT, PUBLIC_QUANTITY, SELF_ZONE_MOVE, catalog_envelope, describe_unported_catalog_field, expected_cost_schema, mana_cost_to_json, zero_mana};
use super::equipment::{equip_planeswalker_target_schema, equip_target_schema, reconfigure_unattach_condition, verified_restricted_equip_target_schema};
use super::mana::{STORAGE_SPLIT, lower_mana_result, parse_mana_spend_restriction};
use super::pricing::compact_cost_schema_matches;
use super::requirements::{activation_limit_value, lower_activation_conditions, push_activation_limit};
use super::zone_returns::{parse_pending_announced_x_activation_cost, parse_pending_energy_activation_cost};
use super::catalog::{ActivationFlags, COUNTER_KEYWORD_CAPABILITY, CREW_CAPABILITY, ENCORE, ENCORE_CAPABILITY, EQUIP_CAPABILITY, EXHAUST_ONCE_CAPABILITY, FIXED, FIXED_MANA_OUTPUT_CAPABILITY, FIXED_MANA_RESULT_CAPABILITY, GRANTED_EQUIP_CAPABILITIES, GRAVEYARD_COPY, GRAVEYARD_COPY_CAPABILITY, MANA_COST_OPTIONS_CAPABILITY, ONCE_PER_OBJECT_CAPABILITY, ONCE_PER_TURN_CAPABILITY, PLANESWALKER_EQUIP_CAPABILITY, PUBLIC_QUANTITY_MANA_CAPABILITY, RECONFIGURE_CAPABILITY, RESTRICTED_EQUIP_CAPABILITY, RESTRICTED_MANA_CAPABILITY, SELECTED_TAP_CAPABILITY, SELECTED_ZONE_CHANGE_CAPABILITY, SOURCE_COUNTER_CAPABILITY, SourceMeta, TWICE_PER_TURN_CAPABILITY, TYPECYCLING, TYPECYCLING_CAPABILITY, UNEARTH, UNEARTH_CAPABILITY, expected_catalog_map, extract_metadata};
use super::equipment::{attach_source_effect, restricted_equip_requirement, restricted_equip_target_schema, unattach_source_effect};
use super::keywords::crew_effect;
use super::mana::lower_fixed_modes;
use super::pricing::{derive_fixed_alternative_price_options, expand_complex_price_options};
use super::selected_costs::expected_compact_choice;
use super::zone_returns::{command_owner_battlefield_return_carrier, own_graveyard_hand_return_carrier};

fn base_ctx(type_line: &str, abilities: Vec<AbilityIR>) -> (CardRecord, CardProgram) {
    let face = FaceIR {
        face_id: "front".to_string(),
        name: "Test Card".to_string(),
        type_line: type_line.to_string(),
        ..FaceIR::default()
    };
    let record = CardRecord {
        oracle_id: "00000000-0000-0000-0000-000000000001".to_string(),
        name: "Test Card".to_string(),
        layout: "normal".to_string(),
        type_line: type_line.to_string(),
        ..CardRecord::default()
    };
    let program = CardProgram {
        oracle_id: record.oracle_id.clone(),
        trust_level: "trusted".to_string(),
        abilities,
        faces: vec![face],
        ..CardProgram::default()
    };
    (record, program)
}

fn catalog_ability(
    mana: ManaCost,
    cost_text: &str,
    flags: ActivationFlags,
    raw_overrides: &[(&str, Value)],
    cost_overrides: &[(&str, Value)],
    extra_handlers: Vec<Value>,
    capabilities: &[&str],
    effects: Vec<Value>,
    active_zone: &str,
) -> AbilityIR {
    let key = "00000000-0000-0000-0000-000000000001:ability:ab1".to_string();
    let meta = SourceMeta {
        ability_id: "ab1".to_string(),
        line_index: 0,
        oracle_line: format!("{cost_text}: Effect."),
        cost_text: cost_text.to_string(),
        effect_text: "Effect.".to_string(),
    };
    let mana_json = mana_cost_to_json(mana);
    let mut seed = Map::new();
    seed.insert("builtin_semantic_key".into(), json!(&key));
    seed.insert("fixed_mana_outputs".into(), json!([]));
    seed.insert("color_set_mana_output".into(), Value::Null);
    seed.insert("mana_spend_restriction".into(), Value::Null);
    seed.insert("target_schema".into(), Value::Null);
    for (k, v) in raw_overrides {
        seed.insert((*k).to_string(), v.clone());
    }
    let mut payload = expected_catalog_map(&meta, &mana_json, flags, &seed);
    for (k, v) in raw_overrides {
        payload.insert((*k).to_string(), v.clone());
    }

    let mut cost_schema = expected_cost_schema(
        &mana_json,
        cost_text,
        flags.tap_source,
        flags.sacrifice_source,
        payload.get("discard_source") == Some(&json!(true)),
        payload.get("exile_source") == Some(&json!(true)),
        payload
            .get("life_payment")
            .and_then(Value::as_u64)
            .unwrap_or(0) as u32,
        payload
            .get("loyalty_delta")
            .and_then(Value::as_i64)
            .map(|v| v as i32),
        payload.get("source_counter_removal_cost"),
        None,
        None,
        None,
        None,
    );
    if let Some(obj) = cost_schema.as_object_mut() {
        for (k, v) in cost_overrides {
            obj.insert((*k).to_string(), v.clone());
        }
    }

    let mut handlers = vec![catalog_envelope(Value::Object(payload))];
    handlers.extend(extra_handlers);

    AbilityIR {
        key,
        ability_id: "ability:ab1".to_string(),
        face_id: Some("front".to_string()),
        event: "activate".to_string(),
        active_zone: active_zone.to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: capabilities.iter().map(|s| (*s).to_string()).collect(),
        effects,
        handlers,
        cost_schema: Some(cost_schema),
        ..AbilityIR::default()
    }
}

#[test]
fn lowers_compact_selected_time_counter_and_artifact_return_prices() {
    let time_kind = "remove_one_time_counter_from_controlled_permanent_or_owned_suspended_card";
    for (kind, card_type, text, mana, tap, capability) in [
        (time_kind, "permanent",
            "{1}{R}, Remove a time counter from a permanent you control or suspended card you own",
            ManaCost { generic: 1, colored: [0, 0, 0, 1, 0, 0] }, false,
            "activation.selected_counter_removal.fixed"),
        ("return", "artifact", "{U}, {T}, Return an artifact you control to its owner's hand",
            ManaCost { generic: 0, colored: [0, 1, 0, 0, 0, 0] }, true,
            "zone.change.destination_replacement"),
    ] {
        let choice = json!({
            "another":false,"card_type":card_type,"count":1,"kind":kind,"zone":"battlefield",
        });
        let mut ability = catalog_ability(
            mana, text, ActivationFlags { tap_source: tap, sacrifice_source: false, mana_ability: false, sorcery_speed: false },
            &[("choices", json!([choice.clone()]))],
            &[("choices", json!([expected_compact_choice(choice.as_object().unwrap())]))],
            vec![], &[capability],
            vec![json!({"op":"life","player":"$controller","delta":1})], "battlefield",
        );
        let (mut record, mut program) = base_ctx("Artifact Creature", vec![ability.clone()]);
        let printed = format!("{text}: Effect.");
        record.oracle_text = printed.clone();
        program.faces[0].oracle_text = printed;
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.face = program.faces.first();
        let Some(AbilityKind::Activated { activation }) = lower_activation(&ctx, &ability).unwrap()
        else { panic!("expected selected stack activation") };
        assert_eq!(activation.cost.tap_source, tap);
        let price = lower_object_costs(&ctx, &ability).unwrap().unwrap();
        if kind == time_kind {
            assert!(matches!(price.objects.as_slice(), [ObjectCost::RemoveCounter {
                counter: Some(CounterKind::Time), amount: 1, include_suspended_exile: true, ..
            }]));
        } else {
            assert!(matches!(price.objects.as_slice(), [ObjectCost::Selected { term }]
                if term.operation == SelectedOperation::ReturnToOwnerHand
                    && term.access == PayerAccess::ControlledBattlefield
                    && term.source_relation == SourceRelation::Eligible
                    && term.count == 1
                    && term.predicate.as_ref().unwrap().types_any == [CardType::Artifact]));
        }

        let mut mismatched = ability.clone();
        mismatched.handlers[0]["ability"]["oracle_line"] = json!("{1}: Effect.");
        assert!(lower_activation(&ctx, &mismatched).is_err());
        let mut mismatched = ability.clone();
        mismatched.cost_schema.as_mut().unwrap()["mana"]["GENERIC"] = json!(2);
        mismatched.handlers[0]["ability"]["mana"]["GENERIC"] = json!(2);
        assert!(lower_activation(&ctx, &mismatched).is_err());
        ability.cost_schema.as_mut().unwrap()["choices"][0]["n"] = json!(2);
        assert!(lower_activation(&ctx, &ability).is_err());
    }
}

#[test]
fn fixed_mana_authority_preserves_hybrid_filter_price_and_bundle_choice() {
    let cost_text = "{R/G}, {T}";
    let effect_text = "Add {R}{R}, {R}{G}, or {G}{G}.";
    let oracle_line = format!("{cost_text}: {effect_text}");
    let price = |id, red, green| json!({
        "id":id, "schema_version":1, "life_payment":0, "snow_payment":0,
        "requirements":{"W":0,"U":0,"B":0,"R":red,"G":green,"C":0,"GENERIC":0}
    });
    let options = json!([price("complex-1", 0, 1), price("complex-2", 1, 0)]);
    let bundle = |red, green| json!({"bundle":{"W":0,"U":0,"B":0,"R":red,"G":green,"C":0}});
    let modes = json!([bundle(2,0), bundle(1,1), bundle(0,2)]);
    let fixed = json!({
        "handler_id":FIXED, "event":"activate","schema_version":1,
        "ability":{
            "ability_id":"ab1","line_index":0,"oracle_line":oracle_line,
            "cost_text":cost_text,"effect_text":effect_text,"mana_cost":mana_cost_to_json(zero_mana()),
            "tap_source":true,"sacrifice_source":false,"life_payment":0,
            "mana_cost_options":options,"modes":modes,
        }
    });
    let ability = catalog_ability(
        zero_mana(), cost_text,
        ActivationFlags { tap_source:true, sacrifice_source:false, mana_ability:true, sorcery_speed:false },
        &[("mana_cost_options",options.clone()),("fixed_mana_outputs",modes),
          ("oracle_line",json!(oracle_line)),("effect_text",json!(effect_text))],
        &[("mana_cost_options", options)], vec![fixed],
        &[FIXED_MANA_OUTPUT_CAPABILITY,MANA_COST_OPTIONS_CAPABILITY], vec![], "battlefield",
    );
    let (record, program) = base_ctx("Land", vec![ability.clone()]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let Some(AbilityKind::Activated { activation }) = lower_activation(&ctx,&ability).unwrap() else {
        panic!("expected a hybrid-paid mana activation");
    };
    assert!(activation.cost.tap_source);
    assert_eq!(activation.cost.mana, zero_mana());
    assert_eq!(activation.timing, ActivationTiming::Priority);
    assert_eq!(activation.requirements.price_options.iter().map(|option| option.mana.colored)
        .collect::<Vec<_>>(), [[0,0,0,0,1,0],[0,0,0,1,0,0]]);
    assert_eq!(activation.result, ActivationResult::Mana(ManaOutput::Combination {
        amount:2, domain:ManaColorDomain::FixedColors(vec![ManaColor::Red, ManaColor::Green]),
        distinct_colors:false,
    }));

    let mut changed_authority = ability.clone();
    changed_authority.handlers[1]["ability"]["mana_cost_options"][0]["requirements"]["G"] = json!(2);
    assert!(lower_activation(&ctx, &changed_authority).is_err());
    let mut absent_authority = ability.clone();
    absent_authority.handlers[1]["ability"].as_object_mut().unwrap().remove("mana_cost_options");
    assert!(lower_activation(&ctx, &absent_authority).is_err());
    let mut changed_outputs = ability.clone();
    changed_outputs.handlers[1]["ability"]["modes"][0]["bundle"]["R"] = json!(1);
    assert!(lower_activation(&ctx, &changed_outputs).is_err());
    let mut forged_prices = ability;
    for handler in &mut forged_prices.handlers {
        handler["ability"]["mana_cost_options"][0]["requirements"]["G"] = json!(2);
    }
    forged_prices.cost_schema.as_mut().unwrap()["mana_cost_options"][0]["requirements"]["G"] = json!(2);
    assert!(lower_activation(&ctx, &forged_prices).is_err());
}

#[test]
fn storage_pair_routes_past_generic_tap_free_mana() {
    for pair in ["GW", "UB", "WU", "BR", "RG"] {
        let raw = [
            ("dynamic_mana_output", json!(format!("storage_split:{pair}"))),
            ("source_counter_removal_cost", json!({"amount":0,"counter_name":"storage","schema_version":3})),
        ];
        let mut ab = catalog_ability(
            ManaCost { generic: 1, colored: [0; 6] }, "{1}, Remove X storage counters from this land",
            ActivationFlags { tap_source:false, sacrifice_source:false, mana_ability:true, sorcery_speed:false },
            &raw, &[], vec![], &["mana.activated.storage_split", "activation.source_counter_removal.announced_named"],
            vec![], "battlefield",
        );
        let mut descriptor = ab.handlers[0].clone();
        descriptor["handler_id"] = json!(STORAGE_SPLIT);
        ab.handlers.insert(0, descriptor);
        let (rec, prog) = base_ctx("Land", vec![ab.clone()]);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &ab).unwrap().unwrap() else { unreachable!() };
        assert!(matches!(activation.result, ActivationResult::Mana(ref out) if out.storage_pair().is_some()));
        assert!(!activation.cost.tap_source);
        ab.handlers[0]["ability"]["source_counter_removal_cost"]["amount"] = json!(1);
        assert!(lower_activation(&ctx, &ab).is_err());
    }
}

#[test]
fn lowers_fixed_mana_and_tap_sacrifice_five_color_mana() {
    let flags = ActivationFlags {
        tap_source: true,
        sacrifice_source: true,
        mana_ability: true,
        sorcery_speed: false,
    };
    let modes = json!([
        { "bundle": { "W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0 } },
    ]);
    let handler = json!({
        "handler_id": FIXED,
        "schema_version": 1,
        "event": "activate",
        "ability": {
            "ability_id": "ab1",
            "line_index": 0,
            "oracle_line": "{T}, Sacrifice: Effect.",
            "cost_text": "{T}, Sacrifice",
            "effect_text": "Effect.",
            "mana_cost": mana_cost_to_json(zero_mana()),
            "tap_source": true,
            "sacrifice_source": true,
            "life_payment": 0,
            "modes": modes,
        }
    });
    let ability = catalog_ability(
        zero_mana(),
        "{T}, Sacrifice",
        flags,
        &[("fixed_mana_outputs", modes)],
        &[],
        vec![handler],
        &[FIXED_MANA_OUTPUT_CAPABILITY],
        vec![],
        "battlefield",
    );
    let (record, program) = base_ctx("Artifact", vec![ability]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let kind = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap();
    match kind {
        AbilityKind::Activated { activation } => {
            assert!(activation.is_tap_sacrifice_mana());
            assert_eq!(
                activation.result,
                ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(
                    ManaColor::ALL[..5].to_vec()
                )))
            );
        }
        other => panic!("expected Activated, got {other:?}"),
    }
}

#[test]
fn lowers_selected_object_costs_including_tap_other_and_tap_multiple() {
    for (kind, count, another, zone, cap, expected_op, expected_rel) in [
        (
            "sacrifice_one",
            1u16,
            false,
            "battlefield",
            SELECTED_ZONE_CHANGE_CAPABILITY,
            SelectedOperation::Sacrifice,
            SourceRelation::Eligible,
        ),
        (
            "discard_one",
            1u16,
            false,
            "hand",
            SELECTED_ZONE_CHANGE_CAPABILITY,
            SelectedOperation::Discard,
            SourceRelation::Eligible,
        ),
        (
            "exile_one_from_graveyard",
            1u16,
            true,
            "graveyard",
            SELECTED_ZONE_CHANGE_CAPABILITY,
            SelectedOperation::Exile,
            SourceRelation::Another,
        ),
        (
            "tap_other",
            1u16,
            true,
            "battlefield",
            SELECTED_TAP_CAPABILITY,
            SelectedOperation::Tap,
            SourceRelation::Another,
        ),
        (
            "tap_multiple",
            2u16,
            false,
            "battlefield",
            SELECTED_TAP_CAPABILITY,
            SelectedOperation::Tap,
            SourceRelation::Eligible,
        ),
    ] {
        let choice = json!([{
            "kind": kind,
            "count": count,
            "zone": zone,
            "card_type": null,
            "another": another,
        }]);
        let compact = expected_compact_choice(choice[0].as_object().unwrap());
        let ability = catalog_ability(
            zero_mana(),
            "Cost",
            ActivationFlags {
                tap_source: false,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: false,
            },
            &[("choices", choice)],
            &[("choices", json!([compact]))],
            vec![],
            &[cap],
            vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})],
            "battlefield",
        );
        let (record, program) = base_ctx("Artifact", vec![ability]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let cost = lower_object_costs(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap();
        assert_eq!(
            cost.objects,
            vec![ObjectCost::Selected {
                term: SelectedCost {
                    operation: expected_op,
                    access: match zone {
                        "battlefield" => PayerAccess::ControlledBattlefield,
                        "hand" => PayerAccess::OwnHand,
                        "graveyard" => PayerAccess::OwnGraveyard,
                        _ => unreachable!(),
                    },
                    source_relation: expected_rel,
                    count,
                    predicate: None,
                }
            }]
        );
    }

    // tap_multiple requires count >= 2
    let bad_tap = json!([{
        "kind": "tap_multiple",
        "count": 1,
        "zone": "battlefield",
        "card_type": null,
        "another": false,
    }]);
    let bad_compact = expected_compact_choice(bad_tap[0].as_object().unwrap());
    let bad_ability = catalog_ability(
        zero_mana(),
        "Cost",
        ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        },
        &[("choices", bad_tap)],
        &[("choices", json!([bad_compact]))],
        vec![],
        &[SELECTED_TAP_CAPABILITY],
        vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})],
        "battlefield",
    );
    let (record, program) = base_ctx("Artifact", vec![bad_ability]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(lower_object_costs(&ctx, &program.abilities[0]).is_err());
}

#[test]
fn announced_loyalty_binds_damage_filter_and_target_count() {
    use np_card_program::artifacts::{LibraryInstruction, LibrarySelection, Operation};
    use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};
    for (effect, schema, capabilities) in [
        (json!({"amount":{"coefficient":1,"kind":"cast_x_effect_amount","schema_version":1},"groups":[{"controller_relation":"any","kind":"permanents","query":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":["creature"],"types_any":[],"zones":["battlefield"]},"target_controller":null}],"op":"damage_fixed_set","source":"$source"}), json!(null), vec!["activation.loyalty.announced_x", "damage.amount.positive", "damage.batch.fixed_set", "damage.result.multitype_permanent", "damage.source.stack_current_or_lki", "quantity_expression.declared_effect_amount"]),
        (json!({"count":{"maximum":1,"minimum":1},"destination":"battlefield","op":"search","reveal":false,"schema_version":2,"selector":{"mana_value":{"maximum":{"coefficient":1,"kind":"cast_x_effect_amount","schema_version":1}},"types":["artifact"]},"shuffle_after":true,"shuffle_before_placement":false,"zone":"library"}), json!(null), vec!["activation.loyalty.announced_x", "library.search.fixed_counted", "quantity_expression.declared_effect_amount"]),
        (json!({"announced_target_count":true,"cards":"$targets","maximum_targets":{"coefficient":1,"kind":"cast_x_effect_amount","schema_version":1},"op":"untap_targets"}), json!({"categories":["permanent"],"count_parameter":{"parameter":"x","schema_version":1,"selection":"exact"},"types_any":["artifact"],"zones":["battlefield"]}), vec!["activation.loyalty.announced_x", "permanent.untap.effect", "quantity_expression.declared_effect_amount", "resolution.effect.fixed_homogeneous_target_set", "target.cardinality.mana_announced_x", "target.revalidate_resolution"]),
    ] {
        let mut ability = catalog_ability(
            zero_mana(), "−X",
            ActivationFlags { tap_source:false,sacrifice_source:false,mana_ability:false,sorcery_speed:false },
            &[("loyalty_delta",json!(0)),("loyalty_x",json!(true)),("target_schema",schema.clone())],
            &[("loyalty_x",json!(true))], vec![], &capabilities, vec![effect.clone()], "battlefield",
        );
        ability.target_schema = (!schema.is_null()).then_some(schema.clone());
        let (record,program)=base_ctx("Legendary Planeswalker — Test",vec![ability.clone()]);
        let ctx=LoweringContext::new(&record,&program,6).for_ability(&ability).unwrap().for_instruction(0);
        let AbilityKind::Activated { activation } =
            lower_activation(&ctx, &ability).unwrap().unwrap()
        else {
            panic!("expected announced loyalty activation");
        };
        assert_eq!(activation.timing, ActivationTiming::Sorcery);
        assert_eq!(activation.cost.loyalty_delta, Some(0));
        assert!(lower_object_costs(&ctx, &ability).unwrap().unwrap().loyalty_x);
        let mut wrong_sign = ability.clone();
        wrong_sign.cost_schema.as_mut().unwrap()["text"] = json!("+X");
        wrong_sign.handlers[0]["ability"]["cost_text"] = json!("+X");
        wrong_sign.handlers[0]["ability"]["oracle_line"] = json!("+X: Effect.");
        assert!(lower_activation(&ctx, &wrong_sign).is_err());

        let groups = if schema.is_null() { vec![] } else {
            crate::lowering::targets::lower_target_groups(&ctx, &schema).unwrap()
        };
        let op = crate::lowering::instructions::lower_instruction_with_groups(
            &ctx, &effect, &[], &groups, &mut Vec::new(),
        ).unwrap();
        match op {
            Operation::DamageBatch { batch } => {
                assert_eq!(batch.amount, AmountExpr::Captured(BoundAmountRef::AnnouncedX));
                assert!(groups.is_empty());
            }
            Operation::Library { instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::SearchLibrary { filter, .. },
            }} => assert!(filter.mana_value_at_most_announced_x),
            Operation::SetAnnouncedTargetsTapped { tapped: false } => {
                assert_eq!(groups.len(), 1);
                let mut wrong_groups = groups.clone();
                wrong_groups[0].requirement =
                    np_card_program::artifacts::TargetRequirement::Creature;
                assert!(crate::lowering::instructions::lower_instruction_with_groups(
                    &ctx, &effect, &[], &wrong_groups, &mut Vec::new(),
                ).is_err());
            }
            _ => panic!("wrong announced loyalty result"),
        }
    }
}

#[test]
fn announced_loyalty_requires_a_matching_negative_x_price() {
    let mut ability = catalog_ability(
        zero_mana(), "âˆ’X",
        ActivationFlags { tap_source:false,sacrifice_source:false,mana_ability:false,sorcery_speed:false },
        &[("loyalty_delta",json!(0)),("loyalty_x",json!(true))],
        &[("loyalty_x",json!(true))], vec![],
        &["activation.loyalty.announced_x","quantity_expression.declared_effect_amount"],
        vec![json!({"op":"untap_targets","cards":"$targets","announced_target_count":true,
            "maximum_targets":{"schema_version":1,"kind":"cast_x_effect_amount","coefficient":1}})],
        "battlefield",
    );
    let (record,program)=base_ctx("Legendary Planeswalker â€” Test",vec![ability.clone()]);
    let ctx=LoweringContext::new(&record,&program,6);
    let AbilityKind::Activated {activation}=lower_activation(&ctx,&ability).unwrap().unwrap() else {unreachable!()};
    assert_eq!(activation.timing,ActivationTiming::Sorcery);
    let cost=lower_object_costs(&ctx,&ability).unwrap().unwrap();
    assert!(cost.loyalty_x);
    assert_eq!(cost.x_units,0);
    let mut bad=ability.clone();
    bad.capability_dependencies.clear();
    assert!(lower_activation(&ctx,&bad).is_err());
    ability.cost_schema.as_mut().unwrap()["loyalty_x"]=json!(false);
    assert!(lower_activation(&ctx,&ability).is_err());
}

#[test]
fn lowers_life_payment_loyalty_sorcery_timing_and_crew() {
    let draw_effect =
        vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})];
    let life_ability = catalog_ability(
        zero_mana(),
        "Pay 2 life",
        ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: true,
        },
        &[("life_payment", json!(2))],
        &[],
        vec![],
        &[],
        draw_effect.clone(),
        "battlefield",
    );
    let (record, program) = base_ctx("Artifact", vec![life_ability]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert_eq!(activation.cost.life_payment, 2);
    assert_eq!(activation.timing, ActivationTiming::Sorcery);

    let loyalty_ability = catalog_ability(
        zero_mana(),
        "-2",
        ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: true,
        },
        &[("loyalty_delta", json!(-2))],
        &[],
        vec![],
        &[],
        draw_effect,
        "battlefield",
    );
    let (record, program) = base_ctx("Planeswalker", vec![loyalty_ability]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert_eq!(activation.cost.loyalty_delta, Some(-2));
    assert_eq!(activation.timing, ActivationTiming::Sorcery);

    let crew_ability = AbilityIR {
        key: "oracle:crew".to_string(),
        ability_id: "ability:ab1".to_string(),
        face_id: Some("front".to_string()),
        event: "activate".to_string(),
        active_zone: "battlefield".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![
            CREW_CAPABILITY.to_string(),
            ONCE_PER_TURN_CAPABILITY.to_string(),
        ],
        effects: vec![crew_effect()],
        handlers: vec![json!({
            "handler_id": CREW,
            "schema_version": 1,
            "event": "activate",
            "ability": {
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": "Crew 3",
                "threshold": 3,
                "once_each_turn": true,
            }
        })],
        ..AbilityIR::default()
    };
    let (record, program) = base_ctx("Artifact — Vehicle", vec![crew_ability]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert_eq!(activation.cost.crew_power, Some(3));
    assert_eq!(
        activation.requirements.limit,
        Some(ActivationUseLimit::OncePerTurn)
    );
}

#[test]
fn validates_activation_limit_price_options_and_fail_closed_cases() {
    let ability = AbilityIR {
        capability_dependencies: vec![
            ONCE_PER_TURN_CAPABILITY.to_string(),
            TWICE_PER_TURN_CAPABILITY.to_string(),
        ],
        ..AbilityIR::default()
    };
    let (record, program) = base_ctx("Artifact", vec![ability]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert_eq!(
        activation_limit_value(&ctx, &program.abilities[0], &json!("once_per_turn")).unwrap(),
        Some(ActivationUseLimit::OncePerTurn)
    );
    assert_eq!(
        activation_limit_value(&ctx, &program.abilities[0], &json!("twice_per_turn")).unwrap(),
        Some(ActivationUseLimit::TwicePerTurn)
    );
    assert_eq!(
        activation_limit_value(&ctx, &program.abilities[0], &json!("your_turn_only")).unwrap(),
        Some(ActivationUseLimit::YourTurnOnly)
    );
    assert_eq!(
        activation_limit_value(&ctx, &program.abilities[0], &json!("combat_only")).unwrap(),
        Some(ActivationUseLimit::CombatOnly)
    );
    assert_eq!(
        activation_limit_value(&ctx, &program.abilities[0], &json!("sorcery_timing")).unwrap(),
        Some(ActivationUseLimit::SorceryTiming)
    );
    assert!(
        activation_limit_value(&ctx, &program.abilities[0], &json!("once_per_object"))
            .unwrap_err()
            .message
            .contains("once_per_object")
    );
    assert_eq!(
        activation_limit_value(&ctx, &program.abilities[0], &json!("power_up_once")).unwrap(),
        Some(ActivationUseLimit::PowerUpOnce)
    );
    let once_obj_ability = AbilityIR {
        capability_dependencies: vec![ONCE_PER_OBJECT_CAPABILITY.to_string()],
        ..AbilityIR::default()
    };
    let (once_obj_record, once_obj_program) = base_ctx("Artifact", vec![once_obj_ability]);
    let once_obj_v5 = LoweringContext::new(&once_obj_record, &once_obj_program, 5);
    assert!(
        activation_limit_value(
            &once_obj_v5,
            &once_obj_program.abilities[0],
            &json!("once_per_object"),
        )
        .is_err()
    );
    let once_obj_v6 = LoweringContext::new(&once_obj_record, &once_obj_program, 6);
    assert_eq!(
        activation_limit_value(
            &once_obj_v6,
            &once_obj_program.abilities[0],
            &json!("once_per_object"),
        )
        .unwrap(),
        Some(ActivationUseLimit::OncePerObject)
    );
    let mut once_obj_reqs = ActivationRequirements::default();
    push_activation_limit(&mut once_obj_reqs, ActivationUseLimit::OncePerObject).unwrap();
    push_activation_limit(&mut once_obj_reqs, ActivationUseLimit::YourTurnOnly).unwrap();
    assert_eq!(once_obj_reqs.limit, Some(ActivationUseLimit::OncePerObject));
    assert_eq!(
        once_obj_reqs.extra_limits,
        vec![ActivationUseLimit::YourTurnOnly]
    );
    // Re-pushing the same limit is idempotent and does not duplicate it.
    push_activation_limit(&mut once_obj_reqs, ActivationUseLimit::OncePerObject).unwrap();
    assert_eq!(once_obj_reqs.limit, Some(ActivationUseLimit::OncePerObject));
    assert_eq!(
        once_obj_reqs.extra_limits,
        vec![ActivationUseLimit::YourTurnOnly]
    );

    let mut reqs = ActivationRequirements::default();
    push_activation_limit(&mut reqs, ActivationUseLimit::OncePerTurn).unwrap();
    push_activation_limit(&mut reqs, ActivationUseLimit::YourTurnOnly).unwrap();
    push_activation_limit(&mut reqs, ActivationUseLimit::CombatOnly).unwrap();
    assert_eq!(reqs.limit, Some(ActivationUseLimit::OncePerTurn));
    assert_eq!(
        reqs.extra_limits,
        vec![
            ActivationUseLimit::YourTurnOnly,
            ActivationUseLimit::CombatOnly,
        ]
    );
    assert!(push_activation_limit(&mut reqs, ActivationUseLimit::TwicePerTurn).is_err());

    let mut cond_reqs = ActivationRequirements::default();
    lower_activation_conditions(
        &ctx,
        &[
            json!({"kind": "controllers_turn", "minimum": null, "card_type": null}),
            json!({
                "schema_version": 2,
                "kind": "fixed_public_state",
                "condition": {
                    "schema_version": 4,
                    "kind": "public_fact_at_least",
                    "fact": "current_combat",
                    "fact_parameter": null,
                    "amount": 1,
                    "counter_name": null,
                    "predicate": null,
                    "quantity": null
                }
            }),
            json!({"kind": "token_created_this_turn", "minimum": null, "card_type": null}),
        ],
        &mut cond_reqs,
    )
    .unwrap();
    assert_eq!(cond_reqs.limit, Some(ActivationUseLimit::YourTurnOnly));
    assert_eq!(cond_reqs.extra_limits, vec![ActivationUseLimit::CombatOnly]);
    assert_eq!(
        cond_reqs.condition,
        Some(PublicCondition::ControllerCreatedTokenThisTurn)
    );

    let hybrid = expand_complex_price_options(zero_mana(), &["W/U".to_string()]).unwrap();
    assert_eq!(
        hybrid,
        vec![
            ActivationPriceOption {
                id: PriceOptionId(0),
                mana: ManaCost {
                    generic: 0,
                    colored: [0, 1, 0, 0, 0, 0],
                },
                life: 0,
                snow: 0,
            },
            ActivationPriceOption {
                id: PriceOptionId(1),
                mana: ManaCost {
                    generic: 0,
                    colored: [1, 0, 0, 0, 0, 0],
                },
                life: 0,
                snow: 0,
            },
        ]
    );
    let phyrexian = expand_complex_price_options(zero_mana(), &["W/U/P".to_string()]).unwrap();
    assert_eq!(phyrexian.len(), 3);
    assert_eq!(phyrexian[2].life, 2);
    assert!(expand_complex_price_options(zero_mana(), &["W/W".to_string()]).is_err());
    assert!(expand_complex_price_options(zero_mana(), &["2/2".to_string()]).is_err());
    let snow = expand_complex_price_options(zero_mana(), &["S".to_string()]).unwrap();
    assert_eq!(
        snow,
        vec![ActivationPriceOption {
            id: PriceOptionId(0),
            mana: zero_mana(),
            life: 0,
            snow: 1,
        }]
    );

    // Fixed-alternative mana options (e.g. Skeleton Shard `{3}, {T} or {B}, {T}`).
    let generic_three = ManaCost {
        generic: 3,
        colored: [0; 6],
    };
    let black_one = ManaCost {
        generic: 0,
        colored: [0, 0, 1, 0, 0, 0],
    };
    let shard_opts = vec![
        json!({
            "id": "fixed-alternative:1",
            "life_payment": 0,
            "requirements": mana_cost_to_json(generic_three),
            "schema_version": 1,
            "snow_payment": 0,
        }),
        json!({
            "id": "fixed-alternative:2",
            "life_payment": 0,
            "requirements": mana_cost_to_json(black_one),
            "schema_version": 1,
            "snow_payment": 0,
        }),
    ];
    let parsed_shard = derive_fixed_alternative_price_options(
        "{3}, {T} or {B}, {T}",
        generic_three,
        true,
        &shard_opts,
    )
    .unwrap();
    assert_eq!(parsed_shard.len(), 2);
    assert_eq!(parsed_shard[0].id, PriceOptionId(0));
    assert_eq!(parsed_shard[0].mana, generic_three);
    assert_eq!(parsed_shard[1].id, PriceOptionId(1));
    assert_eq!(parsed_shard[1].mana, black_one);
    // Mismatched tap tail, wrong base mana, and untap `{Q}` fail closed.
    assert!(
        derive_fixed_alternative_price_options(
            "{3}, {T} or {B}",
            generic_three,
            true,
            &shard_opts,
        )
        .is_err()
    );
    assert!(
        derive_fixed_alternative_price_options(
            "{3}, {T} or {B}, {T}",
            black_one,
            true,
            &shard_opts,
        )
        .is_err()
    );
    assert!(
        derive_fixed_alternative_price_options(
            "{3}, {Q} or {B}, {Q}",
            generic_three,
            false,
            &shard_opts,
        )
        .is_err()
    );

    // Exile-zone activations fail closed.
    let exile_ability = AbilityIR {
        event: "activate".to_string(),
        active_zone: "exile".to_string(),
        ..AbilityIR::default()
    };
    let (record, program) = base_ctx("Artifact", vec![exile_ability]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(lower_activation(&ctx, &program.abilities[0]).is_err());

    // Mismatched restricted Equip (e.g. Blackblade Reforged ab2) stays upstream-blocked.
    let mut raw_map = Map::new();
    raw_map.insert("builtin_semantic_key".into(), json!("builtin:equip"));
    raw_map.insert("target_schema".into(), restricted_equip_target_schema());
    raw_map.insert(
        "mana".into(),
        mana_cost_to_json(ManaCost {
            generic: 3,
            colored: [0; 6],
        }),
    );
    let equip_ability = AbilityIR {
        ability_id: "ability:ab2".to_string(),
        face_id: Some("front".to_string()),
        event: "activate".to_string(),
        active_zone: "battlefield".to_string(),
        trust_level: "trusted".to_string(),
        ..AbilityIR::default()
    };
    let (record, program) = base_ctx("Artifact — Equipment", vec![equip_ability]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let err = restricted_equip_requirement(
        &ctx,
        &program.abilities[0],
        &raw_map,
        1,
        ManaCost {
            generic: 3,
            colored: [0; 6],
        },
    )
    .unwrap_err();
    assert!(err.upstream, "expected upstream error, got: {err}");
}

#[test]
fn lowers_fixed_mana_result_self_damage_and_rejects_mismatch() {
    let flags = ActivationFlags {
        tap_source: true,
        sacrifice_source: false,
        mana_ability: true,
        sorcery_speed: false,
    };
    let modes = json!([
        { "bundle": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0 } },
    ]);
    let result = json!({
        "schema_version": 1,
        "kind": "damage_controller",
        "amount": 1,
    });
    let handler = json!({
        "handler_id": FIXED_RESULT,
        "schema_version": 2,
        "event": "activate",
        "ability": {
            "ability_id": "ab1",
            "line_index": 0,
            "oracle_line": "{T}: Effect.",
            "cost_text": "{T}",
            "effect_text": "Effect.",
            "mana_cost": mana_cost_to_json(zero_mana()),
            "tap_source": true,
            "sacrifice_source": false,
            "life_payment": 0,
            "modes": modes,
            "result": result,
        }
    });
    let ability = catalog_ability(
        zero_mana(),
        "{T}",
        flags,
        &[
            ("fixed_mana_outputs", modes.clone()),
            ("fixed_mana_result", result.clone()),
        ],
        &[],
        vec![handler],
        &[FIXED_MANA_OUTPUT_CAPABILITY, FIXED_MANA_RESULT_CAPABILITY],
        vec![],
        "battlefield",
    );
    let (record, program) = base_ctx("Land", vec![ability]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert_eq!(activation.requirements.mana_self_damage, Some(1));
    assert_eq!(
        activation.result,
        ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(vec![
            ManaColor::Red,
            ManaColor::Green,
        ])))
    );

    // Adjacent rejection: mismatched fixed_mana_result amount.
    let bad_result = json!({
        "schema_version": 1,
        "kind": "damage_controller",
        "amount": 2,
    });
    let bad_handler = json!({
        "handler_id": FIXED_RESULT,
        "schema_version": 2,
        "event": "activate",
        "ability": {
            "ability_id": "ab1",
            "line_index": 0,
            "oracle_line": "{T}: Effect.",
            "cost_text": "{T}",
            "effect_text": "Effect.",
            "mana_cost": mana_cost_to_json(zero_mana()),
            "tap_source": true,
            "sacrifice_source": false,
            "life_payment": 0,
            "modes": modes,
            "result": result,
        }
    });
    let bad_ability = catalog_ability(
        zero_mana(),
        "{T}",
        flags,
        &[
            ("fixed_mana_outputs", modes),
            ("fixed_mana_result", bad_result),
        ],
        &[],
        vec![bad_handler],
        &[FIXED_MANA_OUTPUT_CAPABILITY, FIXED_MANA_RESULT_CAPABILITY],
        vec![],
        "battlefield",
    );
    let (record, program) = base_ctx("Land", vec![bad_ability]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
}

#[test]
fn hybrid_untap_requires_exact_tail_and_ordered_options() {
    let make = |text: &str, untap: bool, reverse: bool| {
        let mut options = json!([
            {"id": "complex-1", "schema_version": 1, "life_payment": 0, "snow_payment": 0,
             "requirements": mana_cost_to_json(ManaCost { generic: 1, colored: [0, 0, 0, 1, 0, 0] })},
            {"id": "complex-2", "schema_version": 1, "life_payment": 0, "snow_payment": 0,
             "requirements": mana_cost_to_json(ManaCost { generic: 1, colored: [1, 0, 0, 0, 0, 0] })},
        ]);
        if reverse {
            options.as_array_mut().unwrap().reverse();
        }
        let overrides = [("mana_cost_options", options), ("untap_source", json!(untap))];
        catalog_ability(
            ManaCost { generic: 1, colored: [0; 6] }, text,
            ActivationFlags { tap_source: false, sacrifice_source: false, mana_ability: false, sorcery_speed: false },
            &overrides, &overrides, vec![], &[MANA_COST_OPTIONS_CAPABILITY],
            vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})],
            "battlefield",
        )
    };
    let (record, program) = base_ctx("Creature", vec![make("{1}{R/W}, {Q}", true, false)]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let Some(AbilityKind::Activated { activation }) = lower_activation(&ctx, &program.abilities[0]).unwrap()
    else { panic!("expected a hybrid activation"); };
    assert!(activation.cost.untap_source);
    assert!(!activation.cost.tap_source);
    assert_eq!(activation.requirements.price_options.len(), 2);
    let legacy = LoweringContext::new(&record, &program, 5);
    assert!(lower_activation(&legacy, &program.abilities[0]).is_err());
    for ab in [
        make("{1}{R/W}, {Q}", false, false),
        make("{1}{R/W}, {Q}", true, true),
        make("{1}{R/W}", true, false),
        make("{1}{R/W}, {Q}, {Q}", true, false),
        make("{1}{R/W}, {Q}, Sacrifice this creature", true, false),
        make("{1}{U/B}, {Q}", true, false),
    ] {
        let (record, program) = base_ctx("Creature", vec![ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
    }
}

#[test]
fn lowers_complex_price_options_with_empty_symbols_from_cost_text() {
    let flags = ActivationFlags {
        tap_source: false,
        sacrifice_source: false,
        mana_ability: false,
        sorcery_speed: false,
    };
    let options = json!([
        {
            "id": "complex-1",
            "life_payment": 0,
            "requirements": mana_cost_to_json(ManaCost { generic: 0, colored: [0, 0, 0, 1, 0, 0] }),
            "schema_version": 1,
            "snow_payment": 0,
        },
        {
            "id": "complex-2",
            "life_payment": 0,
            "requirements": mana_cost_to_json(ManaCost { generic: 0, colored: [0, 1, 0, 0, 0, 0] }),
            "schema_version": 1,
            "snow_payment": 0,
        },
    ]);
    let draw =
        vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})];
    let ability = catalog_ability(
        zero_mana(),
        "{U/R}",
        flags,
        &[("mana_cost_options", options.clone())],
        &[("mana_cost_options", options.clone())],
        vec![],
        &[MANA_COST_OPTIONS_CAPABILITY],
        draw.clone(),
        "battlefield",
    );
    let (record, program) = base_ctx("Creature", vec![ability]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert_eq!(activation.requirements.price_options.len(), 2);

    // Adjacent rejection: `or` alternative cost and snow symbol stay rejected.
    let or_ability = catalog_ability(
        zero_mana(),
        "{3}, {T} or {B}, {T}",
        flags,
        &[("mana_cost_options", options.clone())],
        &[("mana_cost_options", options)],
        vec![],
        &[MANA_COST_OPTIONS_CAPABILITY],
        draw.clone(),
        "battlefield",
    );
    let (record, program) = base_ctx("Artifact", vec![or_ability]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(lower_activation(&ctx, &program.abilities[0]).is_err());

    // Snow payment option lowers on v6+ and fails closed on v5.
    let snow_options = json!([{
        "id": "complex",
        "life_payment": 0,
        "requirements": mana_cost_to_json(ManaCost { generic: 1, colored: [0; 6] }),
        "schema_version": 1,
        "snow_payment": 1,
    }]);
    let snow_ability = catalog_ability(
        ManaCost {
            generic: 1,
            colored: [0; 6],
        },
        "{1}{S}",
        flags,
        &[("mana_cost_options", snow_options.clone())],
        &[("mana_cost_options", snow_options)],
        vec![],
        &[MANA_COST_OPTIONS_CAPABILITY],
        draw,
        "battlefield",
    );
    let (record, program) = base_ctx("Creature", vec![snow_ability]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated {
        activation: snow_act,
    } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert_eq!(snow_act.requirements.price_options.len(), 1);
    assert_eq!(snow_act.requirements.price_options[0].snow, 1);
    let ctx_v5 = LoweringContext::new(&record, &program, 5);
    assert!(lower_activation(&ctx_v5, &program.abilities[0]).is_err());
}

#[test]
fn lowers_verified_gain_life_builtin_key_and_planeswalker_loyalty_sorcery_false() {
    let life_eff = vec![json!({"op": "life", "player": "$controller", "delta": 2})];
    let mut gain_life = catalog_ability(
        ManaCost {
            generic: 1,
            colored: [0; 6],
        },
        "{1}, {T}",
        ActivationFlags {
            tap_source: true,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        },
        &[("builtin_semantic_key", json!("builtin:gain-life:2"))],
        &[],
        vec![],
        &["life.change.effect"],
        life_eff,
        "battlefield",
    );
    gain_life.provenance = json!({"template_id": "gain-life-controller-v1"});
    let (record, program) = base_ctx("Artifact", vec![gain_life]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(
        lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .is_some()
    );

    // Adjacent rejection: mismatched builtin:gain-life delta.
    let mut bad_gain_life = catalog_ability(
        ManaCost {
            generic: 1,
            colored: [0; 6],
        },
        "{1}, {T}",
        ActivationFlags {
            tap_source: true,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        },
        &[("builtin_semantic_key", json!("builtin:gain-life:3"))],
        &[],
        vec![],
        &["life.change.effect"],
        vec![json!({"op": "life", "player": "$controller", "delta": 2})],
        "battlefield",
    );
    bad_gain_life.provenance = json!({"template_id": "gain-life-controller-v1"});
    let (record, program) = base_ctx("Artifact", vec![bad_gain_life]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(lower_activation(&ctx, &program.abilities[0]).is_err());

    // Planeswalker loyalty with `sorcery_speed: false` still lowers to ActivationTiming::Sorcery.
    let draw =
        vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})];
    let pw_loyalty = catalog_ability(
        zero_mana(),
        "+1",
        ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        },
        &[("loyalty_delta", json!(1))],
        &[],
        vec![],
        &[],
        draw.clone(),
        "battlefield",
    );
    let (record, program) = base_ctx("Legendary Planeswalker — Test", vec![pw_loyalty]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert_eq!(activation.timing, ActivationTiming::Sorcery);
    assert_eq!(activation.cost.loyalty_delta, Some(1));

    // Adjacent rejection: non-planeswalker face with `sorcery_speed: false` loyalty stays rejected.
    let non_pw = catalog_ability(
        zero_mana(),
        "+1",
        ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        },
        &[("loyalty_delta", json!(1))],
        &[],
        vec![],
        &[],
        draw,
        "battlefield",
    );
    let (record, program) = base_ctx("Artifact", vec![non_pw]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
}

#[test]
fn lowers_exile_source_and_rejects_invalid_combinations() {
    let draw =
        vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})];
    let exile_only = catalog_ability(
        zero_mana(),
        "Exile this artifact",
        ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        },
        &[("exile_source", json!(true))],
        &[],
        vec![],
        &[],
        draw.clone(),
        "battlefield",
    );
    let (record, program) = base_ctx("Artifact Creature", vec![exile_only]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert!(activation.cost.exile_source);
    assert!(!activation.cost.sacrifice_source);
    assert_eq!(activation.timing, ActivationTiming::Priority);

    // Schema-v5 rejects exile_source.
    let ctx_v5 = LoweringContext::new(&record, &program, 5);
    assert!(lower_activation(&ctx_v5, &program.abilities[0]).is_err());

    // Mutually exclusive with sacrifice_source.
    let both = catalog_ability(
        ManaCost {
            generic: 2,
            colored: [0; 6],
        },
        "{2}, {T}, Sacrifice, Exile",
        ActivationFlags {
            tap_source: true,
            sacrifice_source: true,
            mana_ability: false,
            sorcery_speed: false,
        },
        &[("exile_source", json!(true))],
        &[],
        vec![],
        &[],
        draw.clone(),
        "battlefield",
    );
    let (record, program) = base_ctx("Artifact", vec![both]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(lower_activation(&ctx, &program.abilities[0]).is_err());

    // Rejected on mana abilities.
    let mana_exile = catalog_ability(
        zero_mana(),
        "{T}, Exile",
        ActivationFlags {
            tap_source: true,
            sacrifice_source: false,
            mana_ability: true,
            sorcery_speed: false,
        },
        &[("exile_source", json!(true))],
        &[],
        vec![],
        &[],
        vec![],
        "battlefield",
    );
    let (record, program) = base_ctx("Land", vec![mana_exile]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
}

#[test]
fn admits_priced_and_bundle_tap_sacrifice_mana_results() {
    let make_meta = |cost_text: &str| SourceMeta {
        ability_id: "ab1".to_string(),
        line_index: 0,
        oracle_line: format!("{cost_text}: Effect."),
        cost_text: cost_text.to_string(),
        effect_text: "Effect.".to_string(),
    };
    let flags = ActivationFlags {
        tap_source: true,
        sacrifice_source: true,
        mana_ability: true,
        sorcery_speed: false,
    };
    let make_fixed = |mana: ManaCost, meta: &SourceMeta, modes: Value| {
        let handler = json!({
            "handler_id": FIXED,
            "schema_version": 1,
            "event": "activate",
            "ability": {
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": meta.oracle_line,
                "cost_text": meta.cost_text,
                "effect_text": meta.effect_text,
                "mana_cost": mana_cost_to_json(mana),
                "tap_source": true,
                "sacrifice_source": true,
                "life_payment": 0,
                "modes": modes,
            }
        });
        catalog_ability(
            mana,
            &meta.cost_text,
            flags,
            &[("fixed_mana_outputs", modes)],
            &[],
            vec![handler],
            &[FIXED_MANA_OUTPUT_CAPABILITY],
            vec![],
            "battlefield",
        )
    };
    let five_modes = json!([
        { "bundle": { "W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0 } },
    ]);
    let one_generic = ManaCost {
        generic: 1,
        colored: [0; 6],
    };
    let five_generic = ManaCost {
        generic: 5,
        colored: [0; 6],
    };
    let wubrg_bundle = json!([
        { "bundle": { "W": 1, "U": 1, "B": 1, "R": 1, "G": 1, "C": 0 } },
    ]);
    let bb_bundle = json!([
        { "bundle": { "W": 0, "U": 0, "B": 2, "R": 0, "G": 0, "C": 0 } },
    ]);

    // Chromatic Star / Golden Egg shape ({1}, {T}, Sac: any color).
    let star_meta = make_meta("{1}, {T}, Sacrifice");
    let star = make_fixed(one_generic, &star_meta, five_modes.clone());
    let (record, program) = base_ctx("Artifact", vec![star]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let raw = program.abilities[0].handlers[0]
        .get("ability")
        .unwrap()
        .as_object()
        .unwrap();
    let (out, dmg) = lower_mana_result(
        &ctx,
        &program.abilities[0],
        &program.abilities[0].handlers[1],
        raw,
        &star_meta,
        one_generic,
        true,
        true,
        0,
    )
    .unwrap();
    assert_eq!(dmg, None);
    assert_eq!(
        out,
        ManaOutput::OneFrom(ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()))
    );

    // Kaleidostone shape ({5}, {T}, Sac: WUBRG).
    let kaleido_meta = make_meta("{5}, {T}, Sacrifice");
    let kaleido = make_fixed(five_generic, &kaleido_meta, wubrg_bundle);
    let (record, program) = base_ctx("Artifact", vec![kaleido]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let raw = program.abilities[0].handlers[0]
        .get("ability")
        .unwrap()
        .as_object()
        .unwrap();
    let (out, _) = lower_mana_result(
        &ctx,
        &program.abilities[0],
        &program.abilities[0].handlers[1],
        raw,
        &kaleido_meta,
        five_generic,
        true,
        true,
        0,
    )
    .unwrap();
    assert_eq!(out, ManaOutput::FixedBundle([1, 1, 1, 1, 1, 0]));

    // Ebon Stronghold shape ({T}, Sac: BB).
    let ebon_meta = make_meta("{T}, Sacrifice");
    let ebon = make_fixed(zero_mana(), &ebon_meta, bb_bundle);
    let (record, program) = base_ctx("Land", vec![ebon]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let raw = program.abilities[0].handlers[0]
        .get("ability")
        .unwrap()
        .as_object()
        .unwrap();
    let (out, _) = lower_mana_result(
        &ctx,
        &program.abilities[0],
        &program.abilities[0].handlers[1],
        raw,
        &ebon_meta,
        zero_mana(),
        true,
        true,
        0,
    )
    .unwrap();
    assert_eq!(out, ManaOutput::FixedBundle([0, 0, 2, 0, 0, 0]));

    // Adjacent rejection: non-tap sacrifice stays rejected.
    let bad = make_fixed(one_generic, &star_meta, five_modes);
    let (record, program) = base_ctx("Artifact", vec![bad]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let raw = program.abilities[0].handlers[0]
        .get("ability")
        .unwrap()
        .as_object()
        .unwrap();
    assert!(
        lower_mana_result(
            &ctx,
            &program.abilities[0],
            &program.abilities[0].handlers[1],
            raw,
            &star_meta,
            one_generic,
            false,
            true,
            0
        )
        .is_err()
    );
}

#[test]
fn corroborates_fetchlands_prismatic_vista_and_frontier_guide() {
    let search_untapped = |selector: Value| {
        vec![json!({
            "op": "search",
            "zone": "library",
            "destination": "battlefield",
            "count": { "minimum": 1, "maximum": 1 },
            "shuffle_after": true,
            "selector": selector,
        })]
    };
    let search_tapped = |selector: Value| {
        vec![json!({
            "op": "search",
            "zone": "library",
            "destination": "battlefield",
            "count": { "minimum": 1, "maximum": 1 },
            "shuffle_after": true,
            "enters_tapped_override": true,
            "selector": selector,
        })]
    };
    let sac_flags = ActivationFlags {
        tap_source: true,
        sacrifice_source: true,
        mana_ability: false,
        sorcery_speed: false,
    };
    // Classic fetchland (Arid Mesa: life 1, reversed order vs selector).
    let arid = catalog_ability(
        zero_mana(),
        "{T}, Pay 1 life, Sacrifice",
        sac_flags,
        &[
            ("library_search_types", json!(["plains", "mountain"])),
            ("life_payment", json!(1)),
        ],
        &[],
        vec![],
        &[],
        search_untapped(json!({"types": ["land"], "subtypes_any": ["mountain", "plains"]})),
        "battlefield",
    );
    let (record, program) = base_ctx("Land", vec![arid]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(
        lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .is_some()
    );

    // Mirage slow fetch (Bad River: life 0, untapped).
    let bad_river = catalog_ability(
        zero_mana(),
        "{T}, Sacrifice",
        sac_flags,
        &[("library_search_types", json!(["island", "swamp"]))],
        &[],
        vec![],
        &[],
        search_untapped(json!({"types": ["land"], "subtypes_any": ["island", "swamp"]})),
        "battlefield",
    );
    let (record, program) = base_ctx("Land", vec![bad_river]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(
        lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .is_some()
    );

    // Prismatic Vista (basic land, untapped, life 1).
    let vista = catalog_ability(
        zero_mana(),
        "{T}, Pay 1 life, Sacrifice",
        sac_flags,
        &[
            ("library_search_types", json!(["basic land"])),
            ("life_payment", json!(1)),
        ],
        &[],
        vec![],
        &[],
        search_untapped(json!({"supertypes": ["basic"], "types": ["land"]})),
        "battlefield",
    );
    let (record, program) = base_ctx("Land", vec![vista]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(
        lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .is_some()
    );

    // Frontier Guide (mana-paid, tap, non-sac, basic land, tapped).
    let fg_mana = ManaCost {
        generic: 3,
        colored: [0, 0, 0, 0, 1, 0],
    };
    let frontier = catalog_ability(
        fg_mana,
        "{3}{G}, {T}",
        ActivationFlags {
            tap_source: true,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        },
        &[("library_search_types", json!(["basic land"]))],
        &[],
        vec![],
        &[],
        search_tapped(json!({"supertypes": ["basic"], "types": ["land"]})),
        "battlefield",
    );
    let (record, program) = base_ctx("Creature — Elf Scout", vec![frontier]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(
        lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .is_some()
    );

    // Adjacent rejections: non-basic subtype pair and mismatched search list.
    let bad_subtype = catalog_ability(
        zero_mana(),
        "{T}, Sacrifice",
        sac_flags,
        &[("library_search_types", json!(["gate", "desert"]))],
        &[],
        vec![],
        &[],
        search_untapped(json!({"types": ["land"], "subtypes_any": ["gate", "desert"]})),
        "battlefield",
    );
    let (record, program) = base_ctx("Land", vec![bad_subtype]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(lower_activation(&ctx, &program.abilities[0]).is_err());

    let mismatch = catalog_ability(
        zero_mana(),
        "{T}, Sacrifice",
        sac_flags,
        &[("library_search_types", json!(["island", "mountain"]))],
        &[],
        vec![],
        &[],
        search_untapped(json!({"types": ["land"], "subtypes_any": ["island", "swamp"]})),
        "battlefield",
    );
    let (record, program) = base_ctx("Land", vec![mismatch]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(lower_activation(&ctx, &program.abilities[0]).is_err());

    // Unpriced non-sac fetch stays rejected.
    let free_non_sac = catalog_ability(
        zero_mana(),
        "{T}",
        ActivationFlags {
            tap_source: true,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        },
        &[("library_search_types", json!(["basic land"]))],
        &[],
        vec![],
        &[],
        search_tapped(json!({"supertypes": ["basic"], "types": ["land"]})),
        "battlefield",
    );
    let (record, program) = base_ctx("Creature", vec![free_non_sac]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
}

#[test]
fn lowers_level_up_fixed_counter_keyword_and_rejects_mismatch() {
    let mana = ManaCost {
        generic: 4,
        colored: [0; 6],
    };
    let handler = json!({
        "handler_id": FIXED_COUNTER_KEYWORD,
        "schema_version": 1,
        "event": "activate",
        "ability": {
            "ability_id": "ab1",
            "amount": 1,
            "cost_text": "{4}",
            "line_index": 0,
            "mana_cost": mana_cost_to_json(mana),
            "mechanic": "level up",
            "oracle_line": "{4}: Effect.",
        }
    });
    let level_eff = vec![json!({
        "op": "place_counters",
        "counter": "level",
        "amount": 1,
        "card": "$source.zone_object",
        "source": "$source",
    })];
    let ab = catalog_ability(
        mana,
        "{4}",
        ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: true,
        },
        &[],
        &[],
        vec![handler],
        &[COUNTER_KEYWORD_CAPABILITY, "counter.producer.fixed_effect"],
        level_eff.clone(),
        "battlefield",
    );
    let (record, program) = base_ctx("Creature — Human Rogue", vec![ab]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert_eq!(activation.timing, ActivationTiming::Sorcery);
    assert_eq!(activation.cost.mana, mana);

    // Adjacent rejection: non-level-up mechanic or instant speed stays rejected.
    let bad_handler = json!({
        "handler_id": FIXED_COUNTER_KEYWORD,
        "schema_version": 1,
        "event": "activate",
        "ability": {
            "ability_id": "ab1",
            "amount": 1,
            "cost_text": "{4}",
            "line_index": 0,
            "mana_cost": mana_cost_to_json(mana),
            "mechanic": "outlast",
            "oracle_line": "{4}: Effect.",
        }
    });
    let bad_ab = catalog_ability(
        mana,
        "{4}",
        ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: true,
        },
        &[],
        &[],
        vec![bad_handler],
        &[COUNTER_KEYWORD_CAPABILITY, "counter.producer.fixed_effect"],
        level_eff,
        "battlefield",
    );
    let (record, program) = base_ctx("Creature", vec![bad_ab]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
}

#[test]
fn graveyard_return_requires_its_exact_ordered_controller_followup() {
    let mana = ManaCost { generic:1, colored:[1,0,0,0,0,0] };
    let first = json!({
        "op":"self_zone_move","origin":"graveyard","destination":"battlefield",
        "source_form":"card","tapped":true,"self_entry_followup":{"kind":"skip_next_turn","version":1}
    });
    let follow = json!({"op":"schedule_turn_skip","player":"$controller",
        "spec":{"boundary":"turn","count":1,"scope":"next"}});
    let mut ability = catalog_ability(mana, "{1}{W}",
        ActivationFlags { tap_source:false, sacrifice_source:false, mana_ability:false, sorcery_speed:false },
        &[("zones",json!(["graveyard"]))], &[], vec![],
        &["zone.self_move.activated","zone.self_move.fixed_player_followup","turn.boundary.scheduled_skip"],
        vec![first, follow], "graveyard");
    ability.provenance["template_id"] = json!("activated-self-zone-move-v1");
    let mut stock = ability.handlers[0]["ability"].clone();
    stock["builtin_semantic_key"] = Value::Null;
    ability.handlers.push(json!({
        "handler_id":SELF_ZONE_MOVE,"event":"activate","schema_version":1,
        "requires_complete_card_program":true,"move":{
            "ability":stock,"origin":"graveyard","destination":"battlefield",
            "requires_complete_card_program":true,"schema_version":2,"source_form":"card",
            "tapped":true,"followup":"skip_next_turn"
        }
    }));
    let (record, mut program) = base_ctx("Creature", vec![ability]);
    let lower = |program: &CardProgram| {
        let ctx = LoweringContext::new(&record, program, 6);
        lower_activation(&ctx, &program.abilities[0])
    };
    assert!(matches!(lower(&program).unwrap(), Some(AbilityKind::Activated { activation })
        if activation.access == ActivationAccess::OwnGraveyard));
    program.abilities[0].effects[1]["player"] = json!("$target.0");
    assert!(lower(&program).is_err());
}

#[test]
fn energy_unearth_reconciles_printed_price_and_the_owner_catalog() {
    let cost_text = "Pay eight {E}";
    let oracle_line = "Unearth—Pay eight {E}.";
    let descriptor = json!({
        "handler_id":"ability.activated.unearth.v2","schema_version":2,
        "event":"activate","requires_complete_card_program":true,
        "ability":{"ability_id":"ab1","cost_text":cost_text,"energy_payment":8,
            "line_index":0,"oracle_line":oracle_line,"schema_version":2}
    });
    let zero = ManaCost { generic:0, colored:[0;6] };
    let effect = json!({"op":"unearth","action":"return"});
    let ability = catalog_ability(zero, cost_text,
        ActivationFlags { tap_source:false, sacrifice_source:false, mana_ability:false, sorcery_speed:true },
        &[("zones",json!(["graveyard"])),("energy_payment",json!(8)),("oracle_line",json!(oracle_line))],
        &[("energy_payment",json!(8))], vec![descriptor],
        &[UNEARTH_CAPABILITY, "activation.energy.fixed_payment", "activation.unearth.energy_payment"],
        vec![effect], "graveyard");
    let (record, mut program) = base_ctx("Artifact Creature — Construct", vec![ability]);
    program.faces[0].oracle_text = oracle_line.into();
    let lower = |program: &CardProgram| {
        let ctx = LoweringContext::new(&record, program, 6);
        lower_activation(&ctx, &program.abilities[0])
    };
    assert!(matches!(lower(&program).unwrap(), Some(AbilityKind::Activated { activation })
        if activation.access == ActivationAccess::GraveyardOwner
            && activation.timing == ActivationTiming::Sorcery && activation.cost.energy_payment == 8));
    program.abilities[0].handlers[1]["ability"]["energy_payment"] = json!(7);
    assert!(lower(&program).is_err());
}

#[test]
fn lowers_catalog_wrapped_unearth_and_rejects_unported_catalog() {
    let mana = ManaCost {
        generic: 3,
        colored: [0, 0, 1, 0, 0, 0],
    };
    let handler = json!({
        "handler_id": UNEARTH,
        "schema_version": 1,
        "event": "activate",
        "requires_complete_card_program": true,
        "ability": {
            "ability_id": "ab1",
            "cost_text": "{3}{B}",
            "line_index": 0,
            "mana_cost": mana_cost_to_json(mana),
            "oracle_line": "Unearth {3}{B}",
            "schema_version": 1,
        }
    });
    let sorcery_flags = ActivationFlags {
        tap_source: false,
        sacrifice_source: false,
        mana_ability: false,
        sorcery_speed: true,
    };
    let ab = catalog_ability(
        mana,
        "{3}{B}",
        sorcery_flags,
        &[("zones", json!(["graveyard"]))],
        &[],
        vec![handler.clone()],
        &[UNEARTH_CAPABILITY],
        vec![json!({"op": "unearth", "action": "return"})],
        "graveyard",
    );
    let (record, program) = base_ctx("Artifact Creature — Necron", vec![ab]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert_eq!(activation.access, ActivationAccess::GraveyardOwner);
    assert_eq!(activation.timing, ActivationTiming::Sorcery);
    assert_eq!(activation.cost.mana, mana);

    // Adjacent rejection: catalog carries an unported life_payment.
    let bad_ab = catalog_ability(
        mana,
        "{3}{B}",
        sorcery_flags,
        &[("zones", json!(["graveyard"])), ("life_payment", json!(2))],
        &[],
        vec![handler],
        &[UNEARTH_CAPABILITY],
        vec![json!({"op": "unearth", "action": "return"})],
        "graveyard",
    );
    let (record, program) = base_ctx("Artifact Creature — Necron", vec![bad_ab]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
}

#[test]
fn lowers_catalog_wrapped_encore_and_rejects_mismatch() {
    let mana = ManaCost {
        generic: 7,
        colored: [0, 0, 0, 2, 0, 0],
    };
    let handler = json!({
        "handler_id": ENCORE,
        "schema_version": 1,
        "event": "activate",
        "requires_complete_card_program": true,
        "ability": {
            "ability_id": "ab1",
            "cost_text": "{7}{R}{R}",
            "line_index": 0,
            "mana_cost": mana_cost_to_json(mana),
            "oracle_line": "Encore {7}{R}{R}",
            "schema_version": 1,
        }
    });
    let sorcery_flags = ActivationFlags {
        tap_source: false,
        sacrifice_source: false,
        mana_ability: false,
        sorcery_speed: true,
    };
    let effects = vec![json!({
        "op": "encore_tokens",
        "copy_snapshot": "$context.encore_copy_snapshot",
        "copy_source_logical_object_id": "$context.encore_copy_source_logical_object_id",
        "source_zone": "$context.encore_source_zone",
    })];
    let ab = catalog_ability(
        mana,
        "{7}{R}{R}, exile this card from your graveyard",
        sorcery_flags,
        &[
            ("zones", json!(["graveyard"])),
            ("exile_source", json!(true)),
        ],
        &[],
        vec![handler.clone()],
        &[ENCORE_CAPABILITY],
        effects.clone(),
        "graveyard",
    );
    let (record, program) = base_ctx("Creature — Incarnation", vec![ab]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert_eq!(activation.access, ActivationAccess::GraveyardOwner);
    assert_eq!(activation.timing, ActivationTiming::Sorcery);
    assert_eq!(activation.cost.mana, mana);
    assert!(activation.cost.exile_source);
    assert!(!activation.cost.sacrifice_source);
    assert!(!activation.cost.tap_source);

    // Adjacent rejection: catalog omits exile_source.
    let bad_ab = catalog_ability(
        mana,
        "{7}{R}{R}, exile this card from your graveyard",
        sorcery_flags,
        &[("zones", json!(["graveyard"]))],
        &[],
        vec![handler.clone()],
        &[ENCORE_CAPABILITY],
        effects.clone(),
        "graveyard",
    );
    let (record, program) = base_ctx("Creature — Incarnation", vec![bad_ab]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(lower_activation(&ctx, &program.abilities[0]).is_err());

    // Adjacent rejection: mismatched catalog cost_text.
    let bad_text = catalog_ability(
        mana,
        "{7}{R}{R}",
        sorcery_flags,
        &[
            ("zones", json!(["graveyard"])),
            ("exile_source", json!(true)),
        ],
        &[],
        vec![handler],
        &[ENCORE_CAPABILITY],
        effects,
        "graveyard",
    );
    let (record, program) = base_ctx("Creature — Incarnation", vec![bad_text]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
}

#[test]
fn graveyard_copy_activation_preserves_exile_source() {
    let mana = ManaCost {
        generic: 2,
        colored: [2, 0, 0, 0, 0, 0],
    };
    let handler = json!({
        "handler_id": GRAVEYARD_COPY,
        "schema_version": 1,
        "event": "activate",
        "requires_complete_card_program": true,
        "keyword": "embalm",
    });
    let sorcery_flags = ActivationFlags {
        tap_source: false,
        sacrifice_source: false,
        mana_ability: false,
        sorcery_speed: true,
    };
    let effects = vec![json!({"op": "create_token_copy"})];
    let ab = catalog_ability(
        mana,
        "{2}{W}{W}",
        sorcery_flags,
        &[
            ("zones", json!(["graveyard"])),
            ("exile_source", json!(true)),
        ],
        &[],
        vec![handler.clone()],
        &[GRAVEYARD_COPY_CAPABILITY],
        effects.clone(),
        "graveyard",
    );
    let (record, program) = base_ctx("Creature — Cat", vec![ab]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert_eq!(activation.access, ActivationAccess::GraveyardOwner);
    assert_eq!(activation.timing, ActivationTiming::Sorcery);
    assert_eq!(activation.cost.mana, mana);
    assert!(activation.cost.exile_source);
    assert!(!activation.cost.sacrifice_source);
    assert!(!activation.cost.tap_source);

    // Pre-v6 gate: schema-v5 rejects graveyard copy activation.
    let ctx_v5 = LoweringContext::new(&record, &program, 5);
    assert!(lower_activation(&ctx_v5, &program.abilities[0]).is_err());

    // Adjacent rejections: omitted or false exile_source.
    for raw_overrides in [
        vec![("zones", json!(["graveyard"]))],
        vec![
            ("zones", json!(["graveyard"])),
            ("exile_source", json!(false)),
        ],
    ] {
        let bad = catalog_ability(
            mana,
            "{2}{W}{W}",
            sorcery_flags,
            &raw_overrides,
            &[],
            vec![handler.clone()],
            &[GRAVEYARD_COPY_CAPABILITY],
            effects.clone(),
            "graveyard",
        );
        let (record, program) = base_ctx("Creature — Cat", vec![bad]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
    }
}

#[test]
fn lowers_graveyard_exile_source_and_preserves_gates() {
    let mana_4g = ManaCost {
        generic: 4,
        colored: [0, 0, 0, 0, 1, 0],
    };
    let mana_3rr = ManaCost {
        generic: 3,
        colored: [0, 0, 0, 2, 0, 0],
    };
    let draw =
        vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})];
    let sorcery_flags = ActivationFlags {
        tap_source: false,
        sacrifice_source: false,
        mana_ability: false,
        sorcery_speed: true,
    };
    let priority_flags = ActivationFlags {
        sorcery_speed: false,
        ..sorcery_flags
    };

    // Positive: sorcery-speed graveyard mana + exile_source (e.g. Sagu Pummeler / Rot-Curse Rakshasa shape).
    let gy_sorcery = catalog_ability(
        mana_4g,
        "{4}{G}, Exile this card from your graveyard",
        sorcery_flags,
        &[
            ("zones", json!(["graveyard"])),
            ("exile_source", json!(true)),
        ],
        &[],
        vec![],
        &[],
        draw.clone(),
        "graveyard",
    );
    let (record, program) = base_ctx("Creature — Beast", vec![gy_sorcery]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert_eq!(activation.access, ActivationAccess::GraveyardOwner);
    assert_eq!(activation.timing, ActivationTiming::Sorcery);
    assert_eq!(activation.cost.mana, mana_4g);
    assert!(activation.cost.exile_source);
    assert!(!activation.cost.sacrifice_source);
    assert!(!activation.cost.tap_source);

    // Pre-v6 gate: schema-v5 rejects graveyard exile_source.
    let ctx_v5 = LoweringContext::new(&record, &program, 5);
    assert!(lower_activation(&ctx_v5, &program.abilities[0]).is_err());

    // Positive: priority-speed graveyard mana + exile_source (e.g. Seasoned Pyromancer shape).
    let gy_priority = catalog_ability(
        mana_3rr,
        "{3}{R}{R}, Exile this card from your graveyard",
        priority_flags,
        &[
            ("zones", json!(["graveyard"])),
            ("exile_source", json!(true)),
        ],
        &[],
        vec![],
        &[],
        draw.clone(),
        "graveyard",
    );
    let (record, program) = base_ctx("Creature — Human Shaman", vec![gy_priority]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert_eq!(activation.access, ActivationAccess::GraveyardOwner);
    assert_eq!(activation.timing, ActivationTiming::Priority);
    assert_eq!(activation.cost.mana, mana_3rr);
    assert!(activation.cost.exile_source);

    // Positive: zero-mana exile-only graveyard activation on schema-v6.
    let gy_exile_only = catalog_ability(
        zero_mana(),
        "Exile this card from your graveyard",
        priority_flags,
        &[
            ("zones", json!(["graveyard"])),
            ("exile_source", json!(true)),
        ],
        &[],
        vec![],
        &[],
        draw.clone(),
        "graveyard",
    );
    let (record, program) = base_ctx("Creature — Spirit", vec![gy_exile_only]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert_eq!(activation.access, ActivationAccess::GraveyardOwner);
    assert_eq!(activation.cost.mana, zero_mana());
    assert!(activation.cost.exile_source);

    // Positive: graveyard exile_source + life_payment on schema-v6.
    let gy_life = catalog_ability(
        zero_mana(),
        "Pay 2 life, Exile this card from your graveyard",
        priority_flags,
        &[
            ("zones", json!(["graveyard"])),
            ("exile_source", json!(true)),
            ("life_payment", json!(2)),
        ],
        &[],
        vec![],
        &[],
        draw.clone(),
        "graveyard",
    );
    let (record, program) = base_ctx("Creature — Demon", vec![gy_life]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert_eq!(activation.access, ActivationAccess::GraveyardOwner);
    assert_eq!(activation.cost.life_payment, 2);
    assert!(activation.cost.exile_source);

    // Adjacent rejections on schema-v6.
    let extra_authority = json!({
        "handler_id": "ability.activated.unknown.v1",
        "schema_version": 1,
        "event": "activate",
    });
    let rejects = vec![
        (
            "Creature",
            catalog_ability(
                mana_4g,
                "{4}{G}, {T}, Exile this card from your graveyard",
                ActivationFlags {
                    tap_source: true,
                    ..priority_flags
                },
                &[
                    ("zones", json!(["graveyard"])),
                    ("exile_source", json!(true)),
                ],
                &[],
                vec![],
                &[],
                draw.clone(),
                "graveyard",
            ),
        ),
        (
            "Creature",
            catalog_ability(
                mana_4g,
                "{4}{G}, Sacrifice, Exile this card from your graveyard",
                ActivationFlags {
                    sacrifice_source: true,
                    ..priority_flags
                },
                &[
                    ("zones", json!(["graveyard"])),
                    ("exile_source", json!(true)),
                ],
                &[],
                vec![],
                &[],
                draw.clone(),
                "graveyard",
            ),
        ),
        (
            "Creature",
            catalog_ability(
                zero_mana(),
                "Exile this card from your graveyard",
                ActivationFlags {
                    mana_ability: true,
                    ..priority_flags
                },
                &[
                    ("zones", json!(["graveyard"])),
                    ("exile_source", json!(true)),
                ],
                &[],
                vec![],
                &[],
                vec![],
                "graveyard",
            ),
        ),
        (
            "Creature",
            catalog_ability(
                mana_4g,
                "{4}{G}, Discard, Exile this card from your graveyard",
                priority_flags,
                &[
                    ("zones", json!(["graveyard"])),
                    ("exile_source", json!(true)),
                    ("discard_source", json!(true)),
                ],
                &[],
                vec![],
                &[],
                draw.clone(),
                "graveyard",
            ),
        ),
        (
            "Creature",
            catalog_ability(
                mana_4g,
                "{4}{G}, {Q}, Exile this card from your graveyard",
                priority_flags,
                &[
                    ("zones", json!(["graveyard"])),
                    ("exile_source", json!(true)),
                    ("untap_source", json!(true)),
                ],
                &[],
                vec![],
                &[],
                draw.clone(),
                "graveyard",
            ),
        ),
        (
            "Creature",
            catalog_ability(
                mana_4g,
                "{4}{G}, Exile this card from your graveyard",
                priority_flags,
                &[
                    ("zones", json!(["graveyard"])),
                    ("exile_source", json!(true)),
                ],
                &[],
                vec![],
                &[],
                vec![],
                "graveyard",
            ),
        ),
        (
            "Creature",
            catalog_ability(
                mana_4g,
                "{4}{G}, Exile this card from your graveyard",
                priority_flags,
                &[
                    ("zones", json!(["battlefield"])),
                    ("exile_source", json!(true)),
                ],
                &[],
                vec![],
                &[],
                draw.clone(),
                "graveyard",
            ),
        ),
        (
            "Creature",
            catalog_ability(
                mana_4g,
                "{4}{G}, Exile this card from your graveyard",
                priority_flags,
                &[
                    ("zones", json!(["graveyard"])),
                    ("exile_source", json!(true)),
                ],
                &[],
                vec![extra_authority],
                &[],
                draw.clone(),
                "graveyard",
            ),
        ),
        (
            "Legendary Planeswalker — Test",
            catalog_ability(
                zero_mana(),
                "+1, Exile this card from your graveyard",
                sorcery_flags,
                &[
                    ("zones", json!(["graveyard"])),
                    ("exile_source", json!(true)),
                    ("loyalty_delta", json!(1)),
                ],
                &[],
                vec![],
                &[],
                draw.clone(),
                "graveyard",
            ),
        ),
        (
            "Creature",
            catalog_ability(
                mana_4g,
                "{4}{G}, Exile this card from your graveyard",
                priority_flags,
                &[
                    ("zones", json!(["graveyard"])),
                    ("exile_source", json!(true)),
                    ("fixed_mana_outputs", json!([{"G": 1}])),
                ],
                &[],
                vec![],
                &[],
                draw.clone(),
                "graveyard",
            ),
        ),
        (
            "Creature",
            catalog_ability(
                mana_4g,
                "{4}{G}, Exile this card from your graveyard",
                priority_flags,
                &[
                    ("zones", json!(["graveyard"])),
                    ("exile_source", json!(true)),
                    ("mana_spend_restriction", json!("creature_spell_only")),
                ],
                &[],
                vec![],
                &[RESTRICTED_MANA_CAPABILITY],
                draw,
                "graveyard",
            ),
        ),
    ];

    for (idx, (type_line, bad)) in rejects.into_iter().enumerate() {
        let (bad_rec, bad_prog) = base_ctx(type_line, vec![bad]);
        let bad_ctx = LoweringContext::new(&bad_rec, &bad_prog, 6);
        assert!(
            lower_activation(&bad_ctx, &bad_prog.abilities[0]).is_err(),
            "graveyard exile_source reject case {idx} should fail closed"
        );
    }
}

#[test]
fn parses_v4_and_v6_mana_spend_restrictions_and_fails_closed() {
    // V4 keeps creature_spell_only and rejects V6-only restrictions.
    assert_eq!(
        parse_mana_spend_restriction(4, &json!("creature_spell_only"), true, true).unwrap(),
        ManaSpendRestriction::CreatureSpellOnly
    );
    assert!(
        parse_mana_spend_restriction(
            5,
            &json!("mana-restriction-v1|spell.types_any=instant,sorcery"),
            true,
            true
        )
        .is_err()
    );
    assert!(
        parse_mana_spend_restriction(5, &json!("nonartifact_spell_prohibited"), true, true)
            .is_err()
    );
    // Missing capability or non-mana ability still fails closed.
    assert!(
        parse_mana_spend_restriction(6, &json!("nonartifact_spell_prohibited"), false, true)
            .is_err()
    );
    assert!(
        parse_mana_spend_restriction(6, &json!("nonartifact_spell_prohibited"), true, false)
            .is_err()
    );

    // Powerstone-style restriction (`nonartifact_spell_prohibited`).
    assert_eq!(
        parse_mana_spend_restriction(6, &json!("nonartifact_spell_prohibited"), true, true)
            .unwrap(),
        ManaSpendRestriction::NonartifactSpellProhibited
    );
    // Legacy artifact_spell_only alias.
    assert_eq!(
        parse_mana_spend_restriction(6, &json!("artifact_spell_only"), true, true).unwrap(),
        ManaSpendRestriction::SpellTypesAny(vec![CardType::Artifact])
    );
    // Tablet of Discovery (`mana-restriction-v1|spell.types_any=instant,sorcery`).
    assert_eq!(
        parse_mana_spend_restriction(
            6,
            &json!("mana-restriction-v1|spell.types_any=instant,sorcery"),
            true,
            true
        )
        .unwrap(),
        ManaSpendRestriction::SpellTypesAny(vec![CardType::Instant, CardType::Sorcery])
    );
    // Interplanar Beacon (`mana-restriction-v1|spell.types_any=planeswalker`).
    assert_eq!(
        parse_mana_spend_restriction(
            6,
            &json!("mana-restriction-v1|spell.types_any=planeswalker"),
            true,
            true
        )
        .unwrap(),
        ManaSpendRestriction::SpellTypesAny(vec![CardType::Planeswalker])
    );

    // Kicked-only mana (`kicked_spell_only`).
    assert_eq!(
        parse_mana_spend_restriction(6, &json!("kicked_spell_only"), true, true).unwrap(),
        ManaSpendRestriction::KickedSpellOnly
    );
    // Ability-only mana (`mana-restriction-v1|ability.any=*`).
    assert_eq!(
        parse_mana_spend_restriction(6, &json!("mana-restriction-v1|ability.any=*"), true, true)
            .unwrap(),
        ManaSpendRestriction::AbilityAny
    );
    // Guidelight Optimizer (`mana-restriction-v1|ability.any=*|spell.types_any=artifact`).
    assert_eq!(
        parse_mana_spend_restriction(
            6,
            &json!("mana-restriction-v1|ability.any=*|spell.types_any=artifact"),
            true,
            true
        )
        .unwrap(),
        ManaSpendRestriction::AnyOf(vec![
            ManaSpendRestriction::AbilityAny,
            ManaSpendRestriction::SpellTypesAny(vec![CardType::Artifact]),
        ])
    );
    assert_eq!(
        parse_mana_spend_restriction(
            6,
            &json!("mana-restriction-v1|ability.any=*|spell.types_any=instant,sorcery"),
            true,
            true
        )
        .unwrap(),
        ManaSpendRestriction::AnyOf(vec![
            ManaSpendRestriction::AbilityAny,
            ManaSpendRestriction::SpellTypesAny(vec![CardType::Instant, CardType::Sorcery]),
        ])
    );
    // Subtype-restricted mana (`mana-restriction-v1|spell.subtypes_any=...`).
    assert_eq!(
        parse_mana_spend_restriction(
            6,
            &json!("mana-restriction-v1|spell.subtypes_any=dragon"),
            true,
            true
        )
        .unwrap(),
        ManaSpendRestriction::SpellSubtypesAny(vec!["dragon".to_string()])
    );
    assert_eq!(
        parse_mana_spend_restriction(
            6,
            &json!("mana-restriction-v1|spell.subtypes_any=Cleric,Demon,Vampire,dragon,Dragon"),
            true,
            true
        )
        .unwrap(),
        ManaSpendRestriction::SpellSubtypesAny(vec![
            "cleric".to_string(),
            "demon".to_string(),
            "vampire".to_string(),
            "dragon".to_string(),
        ])
    );
    // Ability-type and union spend restrictions (e.g. Cargo Ship / Oaken Siren).
    assert_eq!(
        parse_mana_spend_restriction(
            6,
            &json!("mana-restriction-v1|ability.types_any=artifact"),
            true,
            true
        )
        .unwrap(),
        ManaSpendRestriction::AbilityTypesAny(vec![CardType::Artifact])
    );
    assert_eq!(
        parse_mana_spend_restriction(
            6,
            &json!("mana-restriction-v1|ability.types_any=Artifact,creature,Creature"),
            true,
            true
        )
        .unwrap(),
        ManaSpendRestriction::AbilityTypesAny(vec![CardType::Artifact, CardType::Creature])
    );
    assert_eq!(
        parse_mana_spend_restriction(
            6,
            &json!("mana-restriction-v1|ability.types_any=artifact|spell.types_any=artifact"),
            true,
            true
        )
        .unwrap(),
        ManaSpendRestriction::AnyOf(vec![
            ManaSpendRestriction::AbilityTypesAny(vec![CardType::Artifact]),
            ManaSpendRestriction::SpellTypesAny(vec![CardType::Artifact]),
        ])
    );
    assert_eq!(
        parse_mana_spend_restriction(
            6,
            &json!("mana-restriction-v1|spell.types_any=artifact|ability.any=*"),
            true,
            true
        )
        .unwrap(),
        ManaSpendRestriction::AnyOf(vec![
            ManaSpendRestriction::SpellTypesAny(vec![CardType::Artifact]),
            ManaSpendRestriction::AbilityAny,
        ])
    );
    assert_eq!(
        parse_mana_spend_restriction(
            6,
            &json!("mana-restriction-v1|spell.subtypes_any=dragon|ability.any=*"),
            true,
            true
        )
        .unwrap(),
        ManaSpendRestriction::AnyOf(vec![
            ManaSpendRestriction::SpellSubtypesAny(vec!["dragon".to_string()]),
            ManaSpendRestriction::AbilityAny,
        ])
    );
    // The two admitted special clauses preserve their exact spell spend roles.
    for (raw, expected) in [
        ("mana-restriction-v1|spell.types_none=creature",
            ManaSpendRestriction::SpellTypesNone(vec![CardType::Creature])),
        ("commander_spell_only", ManaSpendRestriction::OwnCommanderSpell),
    ] {
        let raw = json!(raw);
        assert_eq!(parse_mana_spend_restriction(6, &raw, true, true).unwrap(), expected);
        assert!(parse_mana_spend_restriction(5, &raw, true, true).is_err());
        assert!(parse_mana_spend_restriction(6, &raw, true, false).is_err());
    }

    // Neighboring negated types and unsupported composite clauses still fail closed.
    for bad in [
        "mana-restriction-v1|ability.any=*|spell.types_any=artifact|extra=1",
        "mana-restriction-v1|ability.any=*|spell.types_any=",
        "mana-restriction-v1|ability.any=*|spell.types_any=bogus",
        "mana-restriction-v1|ability.types_any=",
        "mana-restriction-v1|ability.types_any=bogus",
        "mana-restriction-v1|ability.types_any=artifact|",
        "mana-restriction-v1|ability.any=*|ability.any=*",
        "mana-restriction-v1|spell.types_none=artifact",
        "mana-restriction-v1|spell.types_none=creature|ability.any=*",
        "mana-restriction-v1|spell.subtypes_any=",
        "mana-restriction-v1|spell.subtypes_any= ,",
        "mana-restriction-v1|spell.subtypes_any=café",
        "mana-restriction-v1|spell.types_any=",
        "mana-restriction-v1|spell.types_any=bogus",
        "opponent_commander_spell_only",
    ] {
        assert!(
            parse_mana_spend_restriction(6, &json!(bad), true, true).is_err(),
            "expected `{bad}` to fail closed"
        );
    }
}

#[test]
fn lowers_exhaust_once_before_attackers_and_upkeep_limits() {
    let mana = ManaCost {
        generic: 2,
        colored: [0; 6],
    };
    let flags = ActivationFlags {
        tap_source: false,
        sacrifice_source: false,
        mana_ability: false,
        sorcery_speed: false,
    };
    let draw_eff =
        vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})];

    // exhaust_once requires schema-v6 + EXHAUST_ONCE_CAPABILITY.
    let exhaust_ab = catalog_ability(
        mana,
        "{2}",
        flags,
        &[("activation_limit", json!("exhaust_once"))],
        &[("activation_limit", json!("exhaust_once"))],
        vec![],
        &[EXHAUST_ONCE_CAPABILITY],
        draw_eff.clone(),
        "battlefield",
    );
    let (record, program) = base_ctx("Creature", vec![exhaust_ab]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert_eq!(
        activation.requirements.limit,
        Some(ActivationUseLimit::ExhaustOnce)
    );

    // Reject exhaust_once without capability proof.
    let bad_exhaust = catalog_ability(
        mana,
        "{2}",
        flags,
        &[("activation_limit", json!("exhaust_once"))],
        &[("activation_limit", json!("exhaust_once"))],
        vec![],
        &[],
        draw_eff.clone(),
        "battlefield",
    );
    let (record, program) = base_ctx("Creature", vec![bad_exhaust]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(lower_activation(&ctx, &program.abilities[0]).is_err());

    // controllers_turn_before_attackers -> YourTurnBeforeAttackers.
    let before_ab = catalog_ability(
        mana,
        "{2}",
        flags,
        &[(
            "activation_conditions",
            json!([{"card_type": null, "kind": "controllers_turn_before_attackers", "minimum": null}]),
        )],
        &[],
        vec![],
        &[],
        draw_eff.clone(),
        "battlefield",
    );
    let (record, program) = base_ctx("Creature", vec![before_ab]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert_eq!(
        activation.requirements.limit,
        Some(ActivationUseLimit::YourTurnBeforeAttackers)
    );

    // controllers_upkeep -> YourUpkeepOnly (combinable with once_per_turn).
    let upkeep_ab = catalog_ability(
        mana,
        "{2}",
        flags,
        &[
            (
                "activation_conditions",
                json!([{"card_type": null, "kind": "controllers_upkeep", "minimum": null}]),
            ),
            ("activation_limit", json!("once_per_turn")),
        ],
        &[("activation_limit", json!("once_per_turn"))],
        vec![],
        &[ONCE_PER_TURN_CAPABILITY],
        draw_eff,
        "battlefield",
    );
    let (record, program) = base_ctx("Artifact", vec![upkeep_ab]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert_eq!(
        activation.requirements.limit,
        Some(ActivationUseLimit::YourUpkeepOnly)
    );
    assert_eq!(
        activation.requirements.extra_limits,
        vec![ActivationUseLimit::OncePerTurn]
    );
}

#[test]
fn lowers_return_exile_bf_discard_versioned_and_multi_choice_selected_costs() {
    let bf_land_pred = json!({
        "colors_all": [],
        "colors_any": [],
        "controller": "$actor",
        "exclude_ref": null,
        "excluded_types": [],
        "include_phased_out": false,
        "keywords_all": [],
        "known_to_actor": true,
        "owner": null,
        "subtypes_all": [],
        "supertypes_all": [],
        "tapped": null,
        "token": null,
        "types_all": ["land"],
        "types_any": [],
        "zones": ["battlefield"],
    });
    let ret_choice = json!({
        "another": false,
        "card_type": null,
        "count": 2,
        "kind": "return_one_to_owner_hand",
        "predicate": bf_land_pred,
        "return_schema_version": 7,
        "zone": "battlefield",
    });
    let ret_compact = json!({
        "k": "return_one_to_owner_hand",
        "n": 2,
        "q": bf_land_pred,
        "return_schema_version": 7,
        "z": "battlefield",
    });
    let ab = catalog_ability(
        zero_mana(),
        "Return two lands you control",
        ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        },
        &[("choices", json!([ret_choice]))],
        &[("choices", json!([ret_compact]))],
        vec![],
        &[SELECTED_ZONE_CHANGE_CAPABILITY],
        vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})],
        "battlefield",
    );
    let (record, program) = base_ctx("Creature", vec![ab]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let cost = lower_object_costs(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap();
    let ObjectCost::Selected { term } = &cost.objects[0] else {
        panic!("expected Selected");
    };
    assert_eq!(term.operation, SelectedOperation::ReturnToOwnerHand);
    assert_eq!(term.access, PayerAccess::ControlledBattlefield);
    assert_eq!(term.count, 2);

    // exile_one_from_battlefield on ControlledBattlefield.
    let exile_pred = json!({
        "colors_all": [],
        "colors_any": [],
        "controller": "$actor",
        "exclude_ref": null,
        "excluded_types": [],
        "include_phased_out": false,
        "keywords_all": [],
        "known_to_actor": true,
        "owner": null,
        "subtypes_all": [],
        "supertypes_all": [],
        "tapped": null,
        "token": null,
        "types_all": ["creature"],
        "types_any": [],
        "zones": ["battlefield"],
    });
    let exile_choice = json!({
        "another": false,
        "card_type": null,
        "count": 1,
        "kind": "exile_one_from_battlefield",
        "predicate": exile_pred,
        "zone": "battlefield",
    });
    let exile_compact = json!({
        "k": "exile_one_from_battlefield",
        "n": 1,
        "q": exile_pred,
        "z": "battlefield",
    });
    let exile_ab = catalog_ability(
        zero_mana(),
        "Exile a creature you control",
        ActivationFlags {
            tap_source: true,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        },
        &[("choices", json!([exile_choice]))],
        &[("choices", json!([exile_compact]))],
        vec![],
        &[SELECTED_ZONE_CHANGE_CAPABILITY],
        vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})],
        "battlefield",
    );
    let (record, program) = base_ctx("Land", vec![exile_ab]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let cost = lower_object_costs(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap();
    let ObjectCost::Selected { term } = &cost.objects[0] else {
        panic!("expected Selected");
    };
    assert_eq!(term.operation, SelectedOperation::Exile);
    assert_eq!(term.access, PayerAccess::ControlledBattlefield);

    // Multi-choice: discard + sacrifice (Bloodsoaked Altar shape).
    let multi_choices = json!([
        {"another": false, "card_type": null, "count": 1, "kind": "discard", "zone": "hand"},
        {"another": false, "card_type": "creature", "count": 1, "kind": "sacrifice", "zone": "battlefield"},
    ]);
    let multi_compacts = json!([
        {"k": "discard", "n": 1, "z": "hand"},
        {"k": "sacrifice", "n": 1, "t": "creature", "z": "battlefield"},
    ]);
    let multi_ab = catalog_ability(
        zero_mana(),
        "{T}, Pay 2 life, Discard a card, Sacrifice a creature",
        ActivationFlags {
            tap_source: true,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        },
        &[("choices", multi_choices), ("life_payment", json!(2))],
        &[("choices", multi_compacts), ("life_payment", json!(2))],
        vec![],
        &[],
        vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})],
        "battlefield",
    );
    let (record, program) = base_ctx("Artifact", vec![multi_ab]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let cost = lower_object_costs(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap();
    assert_eq!(cost.objects.len(), 2);

    // Negative: sacrifice_name / sacrifice_schema_version 79 must stay rejected.
    let named_choice = json!({
        "another": false,
        "card_type": null,
        "count": 1,
        "kind": "sacrifice_one",
        "predicate": exile_pred,
        "sacrifice_name": "Festering Newt",
        "sacrifice_schema_version": 79,
        "zone": "battlefield",
    });
    let named_compact = json!({
        "k": "sacrifice_one",
        "n": 1,
        "q": exile_pred,
        "sacrifice_name": "Festering Newt",
        "sacrifice_schema_version": 79,
        "z": "battlefield",
    });
    let bad_ab = catalog_ability(
        zero_mana(),
        "Sacrifice a creature named Festering Newt",
        ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        },
        &[("choices", json!([named_choice]))],
        &[("choices", json!([named_compact]))],
        vec![],
        &[SELECTED_ZONE_CHANGE_CAPABILITY],
        vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})],
        "battlefield",
    );
    let (record, program) = base_ctx("Artifact", vec![bad_ab]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(lower_object_costs(&ctx, &program.abilities[0]).is_err());

    // Positive: sacrifice_schema_version 8 with keywords_all: ["defender"] (Flamewright shape).
    let defender_pred = json!({
        "colors_all": [],
        "colors_any": [],
        "controller": "$actor",
        "exclude_ref": null,
        "excluded_types": [],
        "include_phased_out": false,
        "keywords_all": ["defender"],
        "known_to_actor": true,
        "owner": null,
        "subtypes_all": [],
        "supertypes_all": [],
        "tapped": null,
        "token": null,
        "types_all": ["creature"],
        "types_any": [],
        "zones": ["battlefield"],
    });
    let def_choice = json!({
        "another": false,
        "card_type": null,
        "count": 1,
        "kind": "sacrifice_one",
        "predicate": defender_pred,
        "sacrifice_schema_version": 8,
        "zone": "battlefield",
    });
    let def_compact = json!({
        "k": "sacrifice_one",
        "n": 1,
        "q": defender_pred,
        "sacrifice_schema_version": 8,
        "z": "battlefield",
    });
    let def_ab = catalog_ability(
        zero_mana(),
        "Sacrifice a creature with defender",
        ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        },
        &[("choices", json!([def_choice]))],
        &[("choices", json!([def_compact]))],
        vec![],
        &[SELECTED_ZONE_CHANGE_CAPABILITY],
        vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})],
        "battlefield",
    );
    let (record, program) = base_ctx("Creature", vec![def_ab]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(lower_object_costs(&ctx, &program.abilities[0]).is_ok());
}

#[test]
fn lowers_outlast_and_public_activation_marker_and_rejects_mismatch() {
    let mana = ManaCost {
        generic: 0,
        colored: [1, 0, 0, 0, 0, 0],
    };
    let outlast_handler = json!({
        "handler_id": FIXED_COUNTER_KEYWORD,
        "schema_version": 1,
        "event": "activate",
        "ability": {
            "ability_id": "ab1",
            "amount": 1,
            "cost_text": "{W}",
            "line_index": 0,
            "mana_cost": mana_cost_to_json(mana),
            "mechanic": "outlast",
            "oracle_line": "{W}: Effect.",
        }
    });
    let outlast_eff = vec![json!({
        "op": "place_counters",
        "counter": "+1/+1",
        "amount": 1,
        "card": "$source.zone_object",
        "source": "$source",
    })];
    let outlast_ab = catalog_ability(
        mana,
        "{W}",
        ActivationFlags {
            tap_source: true,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: true,
        },
        &[],
        &[],
        vec![outlast_handler],
        &[COUNTER_KEYWORD_CAPABILITY, "counter.producer.fixed_effect"],
        outlast_eff,
        "battlefield",
    );
    let (record, program) = base_ctx("Creature — Human Cleric", vec![outlast_ab]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert!(activation.cost.tap_source);
    assert_eq!(activation.timing, ActivationTiming::Sorcery);

    // Matching public_activation marker succeeds; mismatched timing fails closed.
    let eff = vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})];
    let ok_pa = catalog_ability(
        ManaCost {
            generic: 1,
            colored: [0; 6],
        },
        "{1}",
        ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        },
        &[],
        &[(
            "public_activation",
            json!({"schema_version": 1, "timing": "priority"}),
        )],
        vec![],
        &[],
        eff.clone(),
        "battlefield",
    );
    let (record, program) = base_ctx("Creature", vec![ok_pa]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(lower_activation(&ctx, &program.abilities[0]).is_ok());

    let bad_pa = catalog_ability(
        ManaCost {
            generic: 1,
            colored: [0; 6],
        },
        "{1}",
        ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        },
        &[],
        &[(
            "public_activation",
            json!({"schema_version": 3, "timing": "opponents_sorcery"}),
        )],
        vec![],
        &[],
        eff,
        "battlefield",
    );
    let (record, program) = base_ctx("Creature", vec![bad_pa]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
}

#[test]
fn lowers_reconfigure_unattach_with_rccp_and_channel_gain_life_builtin() {
    let mana = ManaCost {
        generic: 5,
        colored: [0; 6],
    };
    let mut unattach_ab = catalog_ability(
        mana,
        "{5}",
        ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: true,
        },
        &[
            ("reconfigure", json!(true)),
            ("activation_conditions", reconfigure_unattach_condition()),
        ],
        &[],
        vec![],
        &[RECONFIGURE_CAPABILITY],
        vec![unattach_source_effect()],
        "battlefield",
    );
    if let Some(obj) = unattach_ab.handlers[0].as_object_mut() {
        obj.insert("requires_complete_card_program".into(), json!(true));
        if let Some(body) = obj.get_mut("ability").and_then(Value::as_object_mut) {
            body.remove("source_counter_removal_cost");
        }
    }
    let (record, program) = base_ctx("Artifact Creature — Equipment Boar", vec![unattach_ab]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert_eq!(
        activation.requirements.attachment,
        Some(AttachmentActivation::ReconfigureUnattach)
    );

    // Channel with verified builtin:gain-life:4 key (Ghost-Lit Redeemer shape).
    let ch_mana = ManaCost {
        generic: 1,
        colored: [1, 0, 0, 0, 0, 0],
    };
    let mut ch_ab = catalog_ability(
        ch_mana,
        "{1}{W}",
        ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        },
        &[
            ("zones", json!(["hand"])),
            ("discard_source", json!(true)),
            ("builtin_semantic_key", json!("builtin:gain-life:4")),
        ],
        &[],
        vec![],
        &["life.change.effect"],
        vec![json!({"op": "life", "player": "$controller", "delta": 4})],
        "hand",
    );
    ch_ab.provenance = json!({ "template_id": "gain-life-controller-v1" });
    let (record, program) = base_ctx("Creature — Spirit", vec![ch_ab]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert_eq!(activation.access, ActivationAccess::HandOwner);
    assert!(activation.cost.discard_source);
    assert_eq!(activation.cost.mana, ch_mana);
}

#[test]
fn extract_metadata_accepts_granted_ab_with_matching_key() {
    let mut ab = catalog_ability(
        zero_mana(),
        "{T}",
        ActivationFlags {
            tap_source: true,
            sacrifice_source: false,
            mana_ability: true,
            sorcery_speed: false,
        },
        &[],
        &[],
        vec![],
        &[FIXED_MANA_OUTPUT_CAPABILITY],
        vec![],
        "battlefield",
    );
    ab.ability_id = "ability:granted:front:n1".to_string();
    ab.key = "00000000-0000-0000-0000-000000000001:ability:granted:front:n1".to_string();
    if let Some(body) = ab.handlers[0]
        .get_mut("ability")
        .and_then(Value::as_object_mut)
    {
        body.insert("builtin_semantic_key".into(), json!(ab.key));
    }
    let (record, program) = base_ctx("Enchantment", vec![ab]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let raw = program.abilities[0].handlers[0]
        .get("ability")
        .and_then(Value::as_object)
        .unwrap();
    let meta = extract_metadata(&ctx, &program.abilities[0], raw).unwrap();
    assert_eq!(meta.ability_id, "ab1");
}

#[test]
fn extract_metadata_accepts_transform_face_qualified_ab_and_fails_closed() {
    let mut ab = catalog_ability(
        zero_mana(),
        "{T}",
        ActivationFlags {
            tap_source: true,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        },
        &[],
        &[],
        vec![],
        &[],
        vec![],
        "battlefield",
    );
    ab.ability_id = "ability:ab1:face:front".to_string();
    ab.key = "00000000-0000-0000-0000-000000000001:ability:ab1:face:front".to_string();
    if let Some(body) = ab.handlers[0]
        .get_mut("ability")
        .and_then(Value::as_object_mut)
    {
        body.insert("builtin_semantic_key".into(), json!(ab.key));
    }
    let (mut record, program) = base_ctx("Creature", vec![ab]);
    record.layout = "transform".to_string();
    let ctx = LoweringContext::new(&record, &program, 6);
    let raw = program.abilities[0].handlers[0]
        .get("ability")
        .and_then(Value::as_object)
        .unwrap();
    let meta = extract_metadata(&ctx, &program.abilities[0], raw).unwrap();
    assert_eq!(meta.ability_id, "ab1");

    let mut normal_record = record.clone();
    normal_record.layout = "normal".to_string();
    let normal_ctx = LoweringContext::new(&normal_record, &program, 6);
    assert!(extract_metadata(&normal_ctx, &program.abilities[0], raw).is_err());

    let mut bad_raw = raw.clone();
    bad_raw.insert(
        "builtin_semantic_key".into(),
        json!("00000000-0000-0000-0000-000000000001:ability:ab9:face:front"),
    );
    assert!(extract_metadata(&ctx, &program.abilities[0], &bad_raw).is_err());
}

#[test]
fn lowers_typecycling_and_rejects_mismatched_selector() {
    let mana = ManaCost {
        generic: 2,
        colored: [0; 6],
    };
    let selector = json!({
        "subtypes_any": ["plains"],
        "types": ["land"],
    });
    let key = "00000000-0000-0000-0000-000000000001:ability:ab1".to_string();
    let meta = SourceMeta {
        ability_id: "ab1".to_string(),
        line_index: 0,
        oracle_line: "Plainscycling {2}".to_string(),
        cost_text: "{2}".to_string(),
        effect_text: "Search your library for a Plains card, reveal it, put it into your hand, then shuffle.".to_string(),
    };
    let mana_json = mana_cost_to_json(mana);
    let flags = ActivationFlags {
        tap_source: false,
        sacrifice_source: false,
        mana_ability: false,
        sorcery_speed: false,
    };
    let mut seed = Map::new();
    seed.insert("builtin_semantic_key".into(), json!(&key));
    seed.insert("fixed_mana_outputs".into(), json!([]));
    seed.insert("color_set_mana_output".into(), Value::Null);
    seed.insert("mana_spend_restriction".into(), Value::Null);
    seed.insert("target_schema".into(), Value::Null);
    let mut cat_payload = expected_catalog_map(&meta, &mana_json, flags, &seed);
    cat_payload.insert("zones".into(), json!(["hand"]));
    cat_payload.insert("discard_source".into(), json!(true));
    let cost_schema = expected_cost_schema(
        &mana_json, "{2}", false, false, true, false, 0, None, None, None, None, None, None,
    );
    let tc_handler = json!({
        "handler_id": TYPECYCLING,
        "schema_version": 1,
        "event": "activate",
        "ability": {
            "ability_id": "ab1",
            "line_index": 0,
            "oracle_line": "Plainscycling {2}",
            "cost_text": "{2}",
            "mana_cost": mana_json,
            "label": "Plains",
            "search_selector": selector.clone(),
        }
    });
    let search_effect = json!({
        "op": "search",
        "zone": "library",
        "count": { "minimum": 1, "maximum": 1 },
        "selector": selector,
        "destination": "hand",
        "reveal": true,
        "shuffle_after": true,
    });
    let ab = AbilityIR {
        key,
        ability_id: "ability:ab1".to_string(),
        face_id: Some("front".to_string()),
        event: "activate".to_string(),
        active_zone: "hand".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![TYPECYCLING_CAPABILITY.to_string()],
        effects: vec![search_effect],
        handlers: vec![tc_handler, catalog_envelope(Value::Object(cat_payload))],
        cost_schema: Some(cost_schema),
        ..AbilityIR::default()
    };
    let (record, program) = base_ctx("Creature — Dragon Spirit", vec![ab.clone()]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert_eq!(activation.access, ActivationAccess::CyclingHand);
    assert_eq!(activation.timing, ActivationTiming::Priority);
    assert_eq!(activation.cost.mana, mana);

    let mut bad = ab;
    bad.effects[0]["selector"] = json!({"subtypes_any": ["island"], "types": ["land"]});
    let (record, program) = base_ctx("Creature — Dragon Spirit", vec![bad]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
}

#[test]
fn lowers_catalogless_granted_activation_with_and_without_choices() {
    let granted_id = "ability:granted:front:n1".to_string();
    let key = format!("00000000-0000-0000-0000-000000000001:{granted_id}");
    let mut cost = expected_cost_schema(
        &mana_cost_to_json(zero_mana()),
        "{T}",
        true,
        false,
        false,
        false,
        0,
        None,
        None,
        None,
        None,
        None,
        None,
    );
    if let Some(obj) = cost.as_object_mut() {
        obj.insert("choices".into(), json!([]));
    }
    let ab = AbilityIR {
        key: key.clone(),
        ability_id: granted_id.clone(),
        face_id: Some("front".to_string()),
        event: "activate".to_string(),
        active_zone: "battlefield".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![],
        effects: vec![
            json!({"op": "draw", "count": 1, "player": "$controller", "private": true}),
        ],
        handlers: vec![],
        cost_schema: Some(cost),
        ..AbilityIR::default()
    };
    let (record, program) = base_ctx("Creature — Sliver", vec![ab]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert!(activation.cost.tap_source);
    assert!(
        lower_object_costs(&ctx, &program.abilities[0])
            .unwrap()
            .is_none()
    );

    let discard_choice = json!({
        "k": "discard_one",
        "n": 1,
        "z": "hand",
        "q": {
            "colors_all": [],
            "colors_any": [],
            "controller": null,
            "exclude_ref": null,
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": true,
            "owner": "$actor",
            "subtypes_all": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": [],
            "types_any": [],
            "zones": ["hand"],
        },
    });
    let mut choice_cost = expected_cost_schema(
        &mana_cost_to_json(zero_mana()),
        "Discard a card",
        false,
        false,
        false,
        false,
        0,
        None,
        None,
        None,
        None,
        None,
        None,
    );
    if let Some(obj) = choice_cost.as_object_mut() {
        obj.insert("choices".into(), json!([discard_choice]));
    }
    let ab_ch = AbilityIR {
        key,
        ability_id: granted_id,
        face_id: Some("front".to_string()),
        event: "activate".to_string(),
        active_zone: "battlefield".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![SELECTED_ZONE_CHANGE_CAPABILITY.to_string()],
        effects: vec![
            json!({"op": "draw", "count": 1, "player": "$controller", "private": true}),
        ],
        handlers: vec![],
        cost_schema: Some(choice_cost),
        ..AbilityIR::default()
    };
    let (record, program) = base_ctx("Enchantment — Aura", vec![ab_ch]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert!(!activation.cost.tap_source);
    let spec = lower_object_costs(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap();
    assert_eq!(spec.objects.len(), 1);
}

#[test]
fn lowers_priced_dynamic_mana_lands_and_rejects_sacrifice_or_untapped() {
    let mana = ManaCost {
        generic: 3,
        colored: [0; 6],
    };
    let dynamic_output = json!({
        "amount": {
            "counter_name": null,
            "exclude_attached_object": false,
            "exclude_source": false,
            "query": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": ["swamp"],
                "supertypes_all": ["basic"],
                "tapped": null,
                "token": null,
                "types_all": ["land"],
                "types_any": [],
                "zones": ["battlefield"],
            },
            "schema_version": 1,
            "scope": "controller_zone",
        },
        "colors": ["B"],
        "kind": "public_quantity_mana",
        "restriction": null,
        "schema_version": 1,
        "selection": "fixed",
    });
    let handler = json!({
        "handler_id": PUBLIC_QUANTITY,
        "schema_version": 1,
        "event": "activate",
        "ability": {
            "costs": {
                "ability_id": "ab1",
                "cost_text": "{3}, {T}",
                "effect_text": "Effect.",
                "life_payment": 0,
                "line_index": 0,
                "mana_cost": mana_cost_to_json(mana),
                "modes": [{ "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0 } }],
                "oracle_line": "{3}, {T}: Effect.",
                "sacrifice_source": false,
                "tap_source": true,
            },
            "output": dynamic_output,
        },
    });
    let ab = catalog_ability(
        mana,
        "{3}, {T}",
        ActivationFlags {
            tap_source: true,
            sacrifice_source: false,
            mana_ability: true,
            sorcery_speed: false,
        },
        &[("dynamic_mana_output", dynamic_output.clone())],
        &[],
        vec![handler],
        &[PUBLIC_QUANTITY_MANA_CAPABILITY],
        vec![],
        "battlefield",
    );
    let (record, program) = base_ctx("Land", vec![ab]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated dynamic mana");
    };
    assert_eq!(activation.cost.mana, mana);
    assert!(matches!(
        activation.result,
        ActivationResult::Mana(ManaOutput::Quantity { .. })
    ));

    // Sacrifice-source priced dynamic mana must still fail closed.
    let bad_handler = json!({
        "handler_id": PUBLIC_QUANTITY,
        "schema_version": 1,
        "event": "activate",
        "ability": {
            "costs": {
                "ability_id": "ab1",
                "cost_text": "{3}, {T}",
                "effect_text": "Effect.",
                "life_payment": 0,
                "line_index": 0,
                "mana_cost": mana_cost_to_json(mana),
                "modes": [{ "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0 } }],
                "oracle_line": "{3}, {T}: Effect.",
                "sacrifice_source": true,
                "tap_source": true,
            },
            "output": dynamic_output,
        },
    });
    let bad_ab = catalog_ability(
        mana,
        "{3}, {T}",
        ActivationFlags {
            tap_source: true,
            sacrifice_source: true,
            mana_ability: true,
            sorcery_speed: false,
        },
        &[("dynamic_mana_output", dynamic_output)],
        &[],
        vec![bad_handler],
        &[PUBLIC_QUANTITY_MANA_CAPABILITY],
        vec![],
        "battlefield",
    );
    let (record, program) = base_ctx("Land", vec![bad_ab]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
}

#[test]
fn lowers_outlast_with_keyword_cost_text_and_rejects_mismatch() {
    let mana = ManaCost {
        generic: 1,
        colored: [0, 0, 1, 0, 0, 0],
    };
    let outlast_handler = json!({
        "handler_id": FIXED_COUNTER_KEYWORD,
        "schema_version": 1,
        "event": "activate",
        "ability": {
            "ability_id": "ab1",
            "amount": 1,
            "cost_text": "{1}{B}",
            "line_index": 0,
            "mana_cost": mana_cost_to_json(mana),
            "mechanic": "outlast",
            "oracle_line": "{1}{B}, {T}: Effect.",
        },
    });
    let outlast_eff = vec![json!({
        "op": "place_counters",
        "counter": "+1/+1",
        "amount": 1,
        "card": "$source.zone_object",
        "source": "$source",
    })];
    let ok_ab = catalog_ability(
        mana,
        "{1}{B}, {T}",
        ActivationFlags {
            tap_source: true,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: true,
        },
        &[],
        &[],
        vec![outlast_handler],
        &[COUNTER_KEYWORD_CAPABILITY, "counter.producer.fixed_effect"],
        outlast_eff.clone(),
        "battlefield",
    );
    let (record, program) = base_ctx("Creature — Human Warrior", vec![ok_ab]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated outlast");
    };
    assert!(activation.cost.tap_source);
    assert_eq!(activation.cost.mana, mana);
    assert_eq!(activation.timing, ActivationTiming::Sorcery);

    let bad_handler = json!({
        "handler_id": FIXED_COUNTER_KEYWORD,
        "schema_version": 1,
        "event": "activate",
        "ability": {
            "ability_id": "ab1",
            "amount": 1,
            "cost_text": "{2}{B}",
            "line_index": 0,
            "mana_cost": mana_cost_to_json(mana),
            "mechanic": "outlast",
            "oracle_line": "{1}{B}, {T}: Effect.",
        },
    });
    let bad_ab = catalog_ability(
        mana,
        "{1}{B}, {T}",
        ActivationFlags {
            tap_source: true,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: true,
        },
        &[],
        &[],
        vec![bad_handler],
        &[COUNTER_KEYWORD_CAPABILITY, "counter.producer.fixed_effect"],
        outlast_eff,
        "battlefield",
    );
    let (record, program) = base_ctx("Creature — Human Warrior", vec![bad_ab]);
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
}

#[test]
fn lowers_nonmana_builtin_equip_and_compact_cost_schema_and_rejects_mismatch() {
    let equip_target = equip_target_schema();
    let equip_eff = vec![json!({
        "op": "attach",
        "equipment": "$source.zone_object",
        "creature": "$target.0",
        "reason": "Equip",
    })];
    let mut equip_ab = catalog_ability(
        zero_mana(),
        "Pay 3 life",
        ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: true,
        },
        &[
            ("builtin_semantic_key", json!("builtin:equip")),
            ("life_payment", json!(3)),
            ("target_schema", equip_target.clone()),
        ],
        &[],
        vec![],
        &[
            "attachment.action.fixed_source",
            "attachment.equip.fixed_nonmana",
        ],
        equip_eff,
        "battlefield",
    );
    equip_ab.target_schema = Some(equip_target);
    let (record, program) = base_ctx("Artifact — Equipment", vec![equip_ab.clone()]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated non-mana Equip");
    };
    assert_eq!(activation.cost.life_payment, 3);
    assert_eq!(activation.timing, ActivationTiming::Sorcery);
    assert_eq!(
        activation.requirements.attachment,
        Some(AttachmentActivation::Equip)
    );

    // Non-equipment face must fail closed.
    let (bad_rec, bad_prog) = base_ctx("Artifact", vec![equip_ab]);
    let bad_ctx = LoweringContext::new(&bad_rec, &bad_prog, 6);
    assert!(lower_activation(&bad_ctx, &bad_prog.abilities[0]).is_err());

    // Compact cost_schema matches exact mana + tap / tap_source flags.
    let flags_tap = ActivationFlags {
        tap_source: true,
        sacrifice_source: false,
        mana_ability: false,
        sorcery_speed: false,
    };
    let mana_1g = ManaCost {
        generic: 1,
        colored: [0, 0, 0, 0, 1, 0],
    };
    assert!(compact_cost_schema_matches(
        Some(&json!({"mana": "{1}{G}", "tap": true})),
        mana_1g,
        flags_tap,
        false,
        0,
        None,
        false,
        false,
        false,
        false,
    ));
    assert!(compact_cost_schema_matches(
        Some(&json!({"mana": "{1}{G}", "tap_source": true})),
        mana_1g,
        flags_tap,
        false,
        0,
        None,
        false,
        false,
        false,
        false,
    ));
    assert!(!compact_cost_schema_matches(
        Some(&json!({"mana": "{1}{G}", "tap": true, "tap_source": true})),
        mana_1g,
        flags_tap,
        false,
        0,
        None,
        false,
        false,
        false,
        false,
    ));
    assert!(!compact_cost_schema_matches(
        Some(&json!({"mana": "{2}{G}", "tap": true})),
        mana_1g,
        flags_tap,
        false,
        0,
        None,
        false,
        false,
        false,
        false,
    ));
    assert!(!compact_cost_schema_matches(
        Some(&json!({"mana": "{1}{G}", "tap": false})),
        mana_1g,
        flags_tap,
        false,
        0,
        None,
        false,
        false,
        false,
        false,
    ));
}

#[test]
fn lowers_channel_basic_land_search_and_names_local_mana_reduction() {
    let mana = ManaCost {
        generic: 2,
        colored: [0, 0, 0, 0, 1, 0],
    };
    let search_eff = vec![json!({
        "op": "search",
        "zone": "library",
        "destination": "battlefield",
        "enters_tapped_override": true,
        "shuffle_after": true,
        "count": {"minimum": 1, "maximum": 1},
        "selector": {"supertypes": ["basic"], "types": ["land"]},
    })];
    let tanuki = catalog_ability(
        mana,
        "{2}{G}, Discard this card",
        ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        },
        &[
            ("zones", json!(["hand"])),
            ("discard_source", json!(true)),
            ("library_search_types", json!(["basic land"])),
        ],
        &[],
        vec![],
        &[
            "activation.source_zone_change.fixed",
            "library.search.fixed_to_battlefield",
        ],
        search_eff,
        "hand",
    );
    let (record, program) = base_ctx("Enchantment Creature — Dog", vec![tanuki]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated Channel basic-land search");
    };
    assert_eq!(activation.access, ActivationAccess::HandOwner);
    assert!(activation.cost.discard_source);
    assert_eq!(activation.cost.mana, mana);

    let mut reduction_raw = Map::new();
    reduction_raw.insert(
        "ability_local_mana_reduction".into(),
        json!({"scope": "controller_zone"}),
    );
    assert_eq!(
        describe_unported_catalog_field(&reduction_raw),
        Some("ability_local_mana_reduction (missing from ActivationRequirements)")
    );
}

#[test]
fn lowers_snow_payment_options_and_rejects_mismatch_or_pre_v6() {
    let mana = ManaCost {
        generic: 1,
        colored: [0; 6],
    };
    let options = json!([{
        "id": "complex",
        "life_payment": 0,
        "requirements": {
            "B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0
        },
        "schema_version": 1,
        "snow_payment": 1
    }]);
    let yeti = catalog_ability(
        mana,
        "{1}{S}",
        ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        },
        &[
            ("complex_symbols", json!([])),
            ("mana_cost_options", options.clone()),
        ],
        &[
            ("complex_symbols", json!([])),
            ("mana_cost_options", options.clone()),
        ],
        vec![],
        &[MANA_COST_OPTIONS_CAPABILITY],
        vec![json!({"op": "noop"})],
        "battlefield",
    );
    let (record, program) = base_ctx("Creature — Yeti", vec![yeti]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated snow option");
    };
    assert_eq!(
        activation.requirements.price_options,
        vec![ActivationPriceOption {
            id: PriceOptionId(0),
            mana,
            life: 0,
            snow: 1,
        }]
    );

    // Pre-v6 must still reject snow price options.
    let v5_ctx = LoweringContext::new(&record, &program, 5);
    assert!(lower_activation(&v5_ctx, &program.abilities[0]).is_err());

    // Mismatched snow_payment (2 vs printed {S}) must fail closed.
    let bad_options = json!([{
        "id": "complex",
        "life_payment": 0,
        "requirements": {
            "B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0
        },
        "schema_version": 1,
        "snow_payment": 2
    }]);
    let bad = catalog_ability(
        mana,
        "{1}{S}",
        ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        },
        &[
            ("complex_symbols", json!([])),
            ("mana_cost_options", bad_options.clone()),
        ],
        &[
            ("complex_symbols", json!([])),
            ("mana_cost_options", bad_options),
        ],
        vec![],
        &[MANA_COST_OPTIONS_CAPABILITY],
        vec![json!({"op": "noop"})],
        "battlefield",
    );
    let (bad_rec, bad_prog) = base_ctx("Creature — Yeti", vec![bad]);
    let bad_ctx = LoweringContext::new(&bad_rec, &bad_prog, 6);
    assert!(lower_activation(&bad_ctx, &bad_prog.abilities[0]).is_err());

    // Pure {S} with zero ordinary mana must also validate.
    let pure_snow_opts = json!([{
        "id": "complex",
        "life_payment": 0,
        "requirements": {
            "B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0
        },
        "schema_version": 1,
        "snow_payment": 1
    }]);
    let pure_snow = catalog_ability(
        zero_mana(),
        "{S}",
        ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        },
        &[
            ("complex_symbols", json!([])),
            ("mana_cost_options", pure_snow_opts.clone()),
        ],
        &[
            ("complex_symbols", json!([])),
            ("mana_cost_options", pure_snow_opts),
        ],
        vec![],
        &[MANA_COST_OPTIONS_CAPABILITY],
        vec![json!({"op": "noop"})],
        "battlefield",
    );
    let (shade_rec, shade_prog) = base_ctx("Creature — Shade", vec![pure_snow]);
    let shade_ctx = LoweringContext::new(&shade_rec, &shade_prog, 6);
    let AbilityKind::Activated { activation } =
        lower_activation(&shade_ctx, &shade_prog.abilities[0])
            .unwrap()
            .unwrap()
    else {
        panic!("expected Activated pure snow option");
    };
    assert_eq!(activation.requirements.price_options[0].snow, 1);

    // Pure {S}{S}{S} own-graveyard return with zero ordinary mana must also lower.
    let gy_snow_opts = json!([{
        "id": "complex",
        "life_payment": 0,
        "requirements": {
            "B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0
        },
        "schema_version": 1,
        "snow_payment": 3
    }]);
    let return_text = "Return this card from your graveyard to the battlefield tapped.";
    let mut gy_snow = catalog_ability(
        zero_mana(),
        "{S}{S}{S}",
        ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        },
        &[
            ("complex_symbols", json!([])),
            ("zones", json!(["graveyard"])),
            ("effect_text", json!(return_text)),
            ("oracle_line", json!(format!("{{S}}{{S}}{{S}}: {return_text}"))),
            ("mana_cost_options", gy_snow_opts.clone()),
        ],
        &[
            ("complex_symbols", json!([])),
            ("mana_cost_options", gy_snow_opts),
        ],
        vec![],
        &[MANA_COST_OPTIONS_CAPABILITY, "zone.self_move.activated"],
        vec![json!({
            "op": "self_zone_move",
            "origin": "graveyard",
            "destination": "battlefield",
            "source_form": "card",
            "tapped": true,
        })],
        "graveyard",
    );
    gy_snow.provenance = json!({"template_id": "activated-self-zone-move-v1"});
    let mut gy_shadow = gy_snow.handlers[0]["ability"]
        .as_object()
        .expect("catalog payload")
        .clone();
    gy_shadow.insert("builtin_semantic_key".into(), Value::Null);
    gy_snow.handlers.push(json!({
        "event": "activate",
        "handler_id": SELF_ZONE_MOVE,
        "requires_complete_card_program": true,
        "schema_version": 1,
        "move": {
            "ability": gy_shadow,
            "origin": "graveyard",
            "destination": "battlefield",
            "requires_complete_card_program": true,
            "schema_version": 1,
            "source_form": "card",
            "tapped": true,
        },
    }));
    let (gy_rec, gy_prog) = base_ctx("Legendary Snow Creature — Zombie Wizard", vec![gy_snow]);
    let gy_ctx = LoweringContext::new(&gy_rec, &gy_prog, 6);
    let AbilityKind::Activated { activation: gy_activation } =
        lower_activation(&gy_ctx, &gy_prog.abilities[0])
            .unwrap()
            .unwrap()
    else {
        panic!("expected Activated pure snow graveyard return");
    };
    assert_eq!(gy_activation.access, ActivationAccess::OwnGraveyard);
    assert_eq!(gy_activation.requirements.price_options[0].snow, 3);

    let mut wrong_template = gy_prog.abilities[0].clone();
    wrong_template.provenance = json!({});
    assert!(lower_activation(&gy_ctx, &wrong_template).is_err());
    let mut wrong_zone = gy_prog.abilities[0].clone();
    wrong_zone.handlers[0]["ability"]["zones"] = json!(["battlefield"]);
    wrong_zone.handlers[1]["move"]["ability"]["zones"] = json!(["battlefield"]);
    assert!(lower_activation(&gy_ctx, &wrong_zone).is_err());
    let mut wrong_snow = gy_prog.abilities[0].clone();
    wrong_snow.handlers[1]["move"]["ability"]["mana_cost_options"][0]["snow_payment"] = json!(2);
    assert!(lower_activation(&gy_ctx, &wrong_snow).is_err());
}

#[test]
fn lowers_extended_public_conditions_and_rejects_invalid_bounds() {
    let (record, program) = base_ctx("Creature — Lizard", vec![]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let v5_ctx = LoweringContext::new(&record, &program, 5);

    let check = |cond: Value| -> LoweringResult<Option<PublicCondition>> {
        let mut reqs = ActivationRequirements::default();
        lower_activation_conditions(&ctx, &[cond], &mut reqs)?;
        Ok(reqs.condition)
    };

    assert_eq!(
        check(json!({"kind": "not_controllers_turn", "minimum": null, "card_type": null}))
            .unwrap(),
        Some(PublicCondition::OtherTurn)
    );
    assert_eq!(
        check(json!({"not_your_turn": true})).unwrap(),
        Some(PublicCondition::OtherTurn)
    );
    assert_eq!(
        check(
            json!({"kind": "controller_has_citys_blessing", "minimum": null, "card_type": null})
        )
        .unwrap(),
        Some(PublicCondition::ControllerHasCitysBlessing)
    );
    assert_eq!(
        check(
            json!({"kind": "opponent_lost_life_this_turn", "minimum": null, "card_type": null})
        )
        .unwrap(),
        Some(PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::LifeLost {
                    scope: ZoneScope::Opponent,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            minimum: 1,
        })
    );
    assert_eq!(
        check(json!({"kind": "controller_cast_instant_sorcery_this_turn", "minimum": null, "card_type": null}))
            .unwrap(),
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
    assert_eq!(
        check(json!({"kind": "source_no_charge_counters", "minimum": null, "card_type": null}))
            .unwrap(),
        Some(PublicCondition::QuantityAtMost {
            quantity: QueryQuantity {
                domain: QueryDomain::SourceCounter {
                    counter: CounterKind::Charge,
                },
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            maximum: 0,
        })
    );

    let hand_query = json!({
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
        "types_all": [],
        "types_any": [],
        "zones": ["hand"]
    });
    assert!(matches!(
        check(json!({
            "kind": "public_query_count",
            "minimum": 0,
            "maximum": 0,
            "card_type": null,
            "query": hand_query,
        }))
        .unwrap(),
        Some(PublicCondition::QuantityAtMost { maximum: 0, .. })
    ));
    assert!(matches!(
        check(json!({
            "kind": "public_query_count",
            "minimum": 7,
            "maximum": 7,
            "card_type": null,
            "query": hand_query,
        }))
        .unwrap(),
        Some(PublicCondition::All { ref conditions }) if conditions.len() == 2
    ));

    // Adjacent rejects: inverted bounds, negative min, pre-v6, and false shorthand.
    assert!(
        check(json!({
            "kind": "public_query_count",
            "minimum": 5,
            "maximum": 3,
            "card_type": null,
            "query": hand_query,
        }))
        .is_err()
    );
    assert!(
        check(json!({
            "kind": "public_query_count",
            "minimum": -1,
            "maximum": 0,
            "card_type": null,
            "query": hand_query,
        }))
        .is_err()
    );
    assert!(check(json!({"not_your_turn": false})).is_err());
    let mut v5_reqs = ActivationRequirements::default();
    assert!(
        lower_activation_conditions(
            &v5_ctx,
            &[json!({"kind": "not_controllers_turn", "minimum": null, "card_type": null})],
            &mut v5_reqs
        )
        .is_err()
    );
}

#[test]
fn granted_equip_requires_conditional_fixed_public_state_grant_and_rejects_unconditional_query_grant()
 {
    let mana = ManaCost {
        generic: 0,
        colored: [0; 6],
    };
    let mut granted = catalog_ability(
        mana,
        "{0}",
        ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: true,
        },
        &[("target_schema", equip_target_schema())],
        &[],
        vec![],
        GRANTED_EQUIP_CAPABILITIES,
        vec![attach_source_effect()],
        "battlefield",
    );
    granted.ability_id = "ability:granted:front:n2".into();
    if let Some(body) = granted.handlers[0]
        .get_mut("ability")
        .and_then(Value::as_object_mut)
    {
        body.insert("builtin_semantic_key".into(), json!("builtin:equip"));
    }
    granted.target_schema = Some(equip_target_schema());
    let conditional_static = AbilityIR {
        ability_id: "static:front:n2".into(),
        key: "k:static".into(),
        face_id: Some("front".into()),
        event: "characteristics.evaluate".into(),
        active_zone: "battlefield".into(),
        trust_level: "trusted".into(),
        capability_dependencies: vec!["continuous.ability.fixed_public_state_grant".into()],
        handlers: vec![json!({
            "handler_id": "continuous.characteristics.fixed-public-state.v2",
            "schema_version": 2,
            "event": "characteristics.evaluate",
            "source_condition": {
                "kind": "query_count_at_least",
                "amount": 3,
            },
        })],
        ..AbilityIR::default()
    };
    let (record, program) = base_ctx(
        "Creature — Human Knight",
        vec![granted.clone(), conditional_static.clone()],
    );
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::GrantedEquip { activation } =
        lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
    else {
        panic!("expected GrantedEquip granted equip");
    };
    assert_eq!(
        activation.requirements.attachment,
        Some(AttachmentActivation::Equip)
    );

    // Unconditional fixed-query-grant.v1 sibling without source_condition must fail closed.
    let mut unconditional_static = conditional_static.clone();
    unconditional_static.capability_dependencies = vec![
        "continuous.ability.fixed_query_grant".into(),
        EQUIP_CAPABILITY.into(),
    ];
    unconditional_static.handlers = vec![json!({
        "handler_id": "continuous.ability.fixed-query-grant.v1",
        "schema_version": 1,
        "event": "characteristics.evaluate",
    })];
    let (uncond_rec, uncond_prog) = base_ctx(
        "Legendary Creature — Human Warrior",
        vec![granted.clone(), unconditional_static],
    );
    let uncond_ctx = LoweringContext::new(&uncond_rec, &uncond_prog, 6);
    assert!(lower_activation(&uncond_ctx, &uncond_prog.abilities[0]).is_err());

    // fixed_public_state_grant sibling lacking a non-null source_condition must fail closed.
    let mut no_cond_static = conditional_static;
    no_cond_static.handlers = vec![json!({
        "handler_id": "continuous.characteristics.fixed-public-state.v2",
        "schema_version": 2,
        "event": "characteristics.evaluate",
        "source_condition": Value::Null,
    })];
    let (bad_rec, bad_prog) =
        base_ctx("Creature — Human Knight", vec![granted, no_cond_static]);
    let bad_ctx = LoweringContext::new(&bad_rec, &bad_prog, 6);
    assert!(lower_activation(&bad_ctx, &bad_prog.abilities[0]).is_err());
}

#[test]
fn lowers_aura_self_bounce_and_rejects_mismatched_carriers() {
    let make_aura_bounce = |mana: ManaCost,
                            cost_text: &str,
                            flags: ActivationFlags,
                            destination: &str,
                            source_form: &str,
                            tapped: bool,
                            handler_rccp: bool,
                            move_rccp: bool,
                            null_shadow_key: bool,
                            caps: &[&str],
                            target: Option<Value>| {
        let effect = json!({
            "op": "self_zone_move",
            "origin": "battlefield",
            "destination": destination,
            "source_form": source_form,
            "tapped": tapped,
        });
        let mut ab = catalog_ability(
            mana,
            cost_text,
            flags,
            &[],
            &[],
            vec![],
            caps,
            vec![effect],
            "battlefield",
        );
        let mut shadow = ab.handlers[0]["ability"]
            .as_object()
            .expect("catalog payload")
            .clone();
        if null_shadow_key {
            shadow.insert("builtin_semantic_key".into(), Value::Null);
        }
        if let Some(ref tgt) = target {
            if let Some(cat_obj) = ab.handlers[0]["ability"].as_object_mut() {
                cat_obj.insert("target_schema".into(), tgt.clone());
            }
            shadow.insert("target_schema".into(), tgt.clone());
            ab.target_schema = Some(tgt.clone());
        }
        ab.handlers.push(json!({
            "event": "activate",
            "handler_id": SELF_ZONE_MOVE,
            "requires_complete_card_program": handler_rccp,
            "schema_version": 1,
            "move": {
                "ability": shadow,
                "origin": "battlefield",
                "destination": destination,
                "requires_complete_card_program": move_rccp,
                "schema_version": 1,
                "source_form": source_form,
                "tapped": tapped,
            },
        }));
        ab
    };

    let white = ManaCost {
        generic: 0,
        colored: [1, 0, 0, 0, 0, 0],
    };
    let priority_flags = ActivationFlags {
        tap_source: false,
        sacrifice_source: false,
        mana_ability: false,
        sorcery_speed: false,
    };
    let valid_ab = make_aura_bounce(
        white,
        "{W}",
        priority_flags,
        "hand",
        "aura",
        false,
        false,
        false,
        true,
        &["zone.self_move.activated"],
        None,
    );

    let (rec, prog) = base_ctx("Enchantment — Aura", vec![valid_ab.clone()]);
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let AbilityKind::Activated { activation } =
        lower_activation(&ctx, &prog.abilities[0]).unwrap().unwrap()
    else {
        panic!("expected Activated aura self-bounce");
    };
    assert_eq!(activation.access, ActivationAccess::BattlefieldController);
    assert_eq!(activation.timing, ActivationTiming::Priority);
    assert_eq!(activation.cost.mana, white);
    assert!(!activation.cost.tap_source);
    assert!(!activation.cost.sacrifice_source);
    assert!(!activation.cost.exile_source);
    assert_eq!(activation.cost.life_payment, 0);
    assert_eq!(activation.cost.loyalty_delta, None);
    assert_eq!(activation.result, ActivationResult::Stack);
    assert!(activation.requirements.is_empty());
    assert!(activation.validate(None).is_ok());

    // Pre-v6 must fail closed.
    let v5_ctx = LoweringContext::new(&rec, &prog, 5);
    assert!(lower_activation(&v5_ctx, &prog.abilities[0]).is_err());

    // Non-Aura face must fail closed.
    let (non_aura_rec, non_aura_prog) = base_ctx("Enchantment", vec![valid_ab]);
    let non_aura_ctx = LoweringContext::new(&non_aura_rec, &non_aura_prog, 6);
    assert!(lower_activation(&non_aura_ctx, &non_aura_prog.abilities[0]).is_err());

    let rejects = [
        // Wrong destination
        make_aura_bounce(
            white,
            "{W}",
            priority_flags,
            "graveyard",
            "aura",
            false,
            false,
            false,
            true,
            &["zone.self_move.activated"],
            None,
        ),
        // Wrong source form
        make_aura_bounce(
            white,
            "{W}",
            priority_flags,
            "hand",
            "card",
            false,
            false,
            false,
            true,
            &["zone.self_move.activated"],
            None,
        ),
        // Tapped flag true
        make_aura_bounce(
            white,
            "{W}",
            priority_flags,
            "hand",
            "aura",
            true,
            false,
            false,
            true,
            &["zone.self_move.activated"],
            None,
        ),
        // requires_complete_card_program true on handler or move
        make_aura_bounce(
            white,
            "{W}",
            priority_flags,
            "hand",
            "aura",
            false,
            true,
            false,
            true,
            &["zone.self_move.activated"],
            None,
        ),
        make_aura_bounce(
            white,
            "{W}",
            priority_flags,
            "hand",
            "aura",
            false,
            false,
            true,
            true,
            &["zone.self_move.activated"],
            None,
        ),
        // Non-null builtin_semantic_key in shadow
        make_aura_bounce(
            white,
            "{W}",
            priority_flags,
            "hand",
            "aura",
            false,
            false,
            false,
            false,
            &["zone.self_move.activated"],
            None,
        ),
        // Zero mana cost
        make_aura_bounce(
            zero_mana(),
            "{0}",
            priority_flags,
            "hand",
            "aura",
            false,
            false,
            false,
            true,
            &["zone.self_move.activated"],
            None,
        ),
        // Missing capability
        make_aura_bounce(
            white,
            "{W}",
            priority_flags,
            "hand",
            "aura",
            false,
            false,
            false,
            true,
            &[],
            None,
        ),
        // Sorcery speed or tap_source
        make_aura_bounce(
            white,
            "{W}",
            ActivationFlags {
                sorcery_speed: true,
                ..priority_flags
            },
            "hand",
            "aura",
            false,
            false,
            false,
            true,
            &["zone.self_move.activated"],
            None,
        ),
        make_aura_bounce(
            white,
            "{W}",
            ActivationFlags {
                tap_source: true,
                ..priority_flags
            },
            "hand",
            "aura",
            false,
            false,
            false,
            true,
            &["zone.self_move.activated"],
            None,
        ),
        // Extra target_schema
        make_aura_bounce(
            white,
            "{W}",
            priority_flags,
            "hand",
            "aura",
            false,
            false,
            false,
            true,
            &["zone.self_move.activated"],
            Some(equip_target_schema()),
        ),
    ];

    for (idx, bad) in rejects.into_iter().enumerate() {
        let (bad_rec, bad_prog) = base_ctx("Enchantment — Aura", vec![bad]);
        let bad_ctx = LoweringContext::new(&bad_rec, &bad_prog, 6);
        assert!(
            lower_activation(&bad_ctx, &bad_prog.abilities[0]).is_err(),
            "reject case {idx} should fail closed"
        );
    }
}

#[test]
fn lowers_v6_tap_free_sacrifice_source_mana_and_preserves_cost() {
    let flags = ActivationFlags {
        tap_source: false,
        sacrifice_source: true,
        mana_ability: true,
        sorcery_speed: false,
    };
    let make_sac_mana = |mana: ManaCost, cost_text: &str, modes: Value| {
        let handler = json!({
            "handler_id": FIXED,
            "schema_version": 1,
            "event": "activate",
            "ability": {
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": format!("{cost_text}: Effect."),
                "cost_text": cost_text,
                "effect_text": "Effect.",
                "mana_cost": mana_cost_to_json(mana),
                "tap_source": false,
                "sacrifice_source": true,
                "life_payment": 0,
                "modes": modes,
            }
        });
        catalog_ability(
            mana,
            cost_text,
            flags,
            &[("fixed_mana_outputs", modes)],
            &[],
            vec![handler],
            &[FIXED_MANA_OUTPUT_CAPABILITY],
            vec![],
            "battlefield",
        )
    };
    let five_modes = json!([
        { "bundle": { "W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0 } },
    ]);
    let one_generic = ManaCost {
        generic: 1,
        colored: [0; 6],
    };
    let ubr_bundle = json!([
        { "bundle": { "W": 0, "U": 1, "B": 1, "R": 1, "G": 0, "C": 0 } },
    ]);
    let c_bundle = json!([
        { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 1 } },
    ]);

    // Wild Cantor shape ({0}, Sacrifice: any color).
    let cantor = make_sac_mana(zero_mana(), "Sacrifice", five_modes.clone());
    let (rec, prog) = base_ctx("Creature — Human Druid", vec![cantor]);
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let AbilityKind::Activated { activation } =
        lower_activation(&ctx, &prog.abilities[0]).unwrap().unwrap()
    else {
        panic!("expected Activated tap-free sacrifice mana");
    };
    assert!(!activation.cost.tap_source);
    assert!(activation.cost.sacrifice_source);
    assert_eq!(
        activation.result,
        ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(
            ManaColor::ALL[..5].to_vec()
        )))
    );

    // Crosis's Attendant shape ({1}, Sacrifice: {U}{B}{R}).
    let attendant = make_sac_mana(one_generic, "{1}, Sacrifice", ubr_bundle);
    let (rec, prog) = base_ctx("Artifact Creature — Golem", vec![attendant]);
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let AbilityKind::Activated { activation } =
        lower_activation(&ctx, &prog.abilities[0]).unwrap().unwrap()
    else {
        panic!("expected Activated priced tap-free sacrifice mana");
    };
    assert!(!activation.cost.tap_source);
    assert!(activation.cost.sacrifice_source);
    assert_eq!(activation.cost.mana, one_generic);
    assert_eq!(
        activation.result,
        ActivationResult::Mana(ManaOutput::FixedBundle([0, 1, 1, 1, 0, 0]))
    );

    // Incubator Drone / Scion shape ({0}, Sacrifice: {C}).
    let drone_sac = make_sac_mana(zero_mana(), "Sacrifice", c_bundle.clone());
    let (rec, prog) = base_ctx("Creature — Eldrazi Scion", vec![drone_sac]);
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let AbilityKind::Activated { activation } =
        lower_activation(&ctx, &prog.abilities[0]).unwrap().unwrap()
    else {
        panic!("expected Activated colorless tap-free sacrifice mana");
    };
    assert!(!activation.cost.tap_source);
    assert!(activation.cost.sacrifice_source);
    assert_eq!(
        activation.result,
        ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]))
    );

    // Pre-v6 must still reject tap-free sacrifice mana.
    let v5_ctx = LoweringContext::new(&rec, &prog, 5);
    assert!(lower_activation(&v5_ctx, &prog.abilities[0]).is_err());

    // Tap-free non-sacrifice mana must still fail closed on v6.
    let no_cost_flags = ActivationFlags {
        tap_source: false,
        sacrifice_source: false,
        mana_ability: true,
        sorcery_speed: false,
    };
    let no_cost_handler = json!({
        "handler_id": FIXED,
        "schema_version": 1,
        "event": "activate",
        "ability": {
            "ability_id": "ab1",
            "line_index": 0,
            "oracle_line": "{0}: Effect.",
            "cost_text": "{0}",
            "effect_text": "Effect.",
            "mana_cost": mana_cost_to_json(zero_mana()),
            "tap_source": false,
            "sacrifice_source": false,
            "life_payment": 0,
            "modes": c_bundle.clone(),
        }
    });
    let no_cost = catalog_ability(
        zero_mana(),
        "{0}",
        no_cost_flags,
        &[("fixed_mana_outputs", c_bundle)],
        &[],
        vec![no_cost_handler],
        &[FIXED_MANA_OUTPUT_CAPABILITY],
        vec![],
        "battlefield",
    );
    let (bad_rec, bad_prog) = base_ctx("Artifact", vec![no_cost]);
    let bad_ctx = LoweringContext::new(&bad_rec, &bad_prog, 6);
    assert!(lower_activation(&bad_ctx, &bad_prog.abilities[0]).is_err());
}

#[test]
fn surfaces_w8_mana_diagnostics_for_blocked_tap_free_and_conditional_mana() {
    let make_fixed_handler =
        |mana: ManaCost, cost_text: &str, tap: bool, sac: bool, modes: Value| {
            json!({
                "handler_id": FIXED,
                "schema_version": 1,
                "event": "activate",
                "ability": {
                    "ability_id": "ab1",
                    "line_index": 0,
                    "oracle_line": format!("{cost_text}: Effect."),
                    "cost_text": cost_text,
                    "effect_text": "Effect.",
                    "mana_cost": mana_cost_to_json(mana),
                    "tap_source": tap,
                    "sacrifice_source": sac,
                    "life_payment": 0,
                    "modes": modes,
                }
            })
        };
    let five_modes = json!([
        { "bundle": { "W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0 } },
    ]);
    let triple_five_modes = json!([
        { "bundle": { "W": 3, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 3, "B": 0, "R": 0, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": 3, "R": 0, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": 0, "R": 3, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 3, "C": 0 } },
    ]);
    let c_bundle = json!([
        { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 1 } },
    ]);

    // 1. Tap-free filter mana ({1}{G}: any color) lowers losslessly on v6
    //    (admitted by validate_priced_mana_input and lower_mana_result).
    let filter_mana = ManaCost {
        generic: 1,
        colored: [0, 0, 0, 0, 1, 0],
    };
    let filter_ab = catalog_ability(
        filter_mana,
        "{1}{G}",
        ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: true,
            sorcery_speed: false,
        },
        &[("fixed_mana_outputs", five_modes.clone())],
        &[],
        vec![make_fixed_handler(
            filter_mana,
            "{1}{G}",
            false,
            false,
            five_modes,
        )],
        &[FIXED_MANA_OUTPUT_CAPABILITY],
        vec![],
        "battlefield",
    );
    let (rec, prog) = base_ctx("Creature — Elf", vec![filter_ab]);
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let AbilityKind::Activated {
        activation: filter_act,
    } = lower_activation(&ctx_v6, &prog.abilities[0])
        .expect("tap-free filter mana should lower on v6")
        .expect("expected Activated filter mana ability")
    else {
        panic!("expected Activated filter mana ability");
    };
    assert!(!filter_act.cost.tap_source);
    assert!(!filter_act.cost.sacrifice_source);
    assert_eq!(filter_act.cost.mana, filter_mana);
    assert_eq!(
        filter_act.result,
        ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(
            ManaColor::ALL[..5].to_vec()
        )))
    );
    assert!(filter_act.validate(None).is_ok());

    // Pre-v6 must skip the W8 hook and keep the baseline error message.
    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
    let err_v5 = lower_activation(&ctx_v5, &prog.abilities[0]).expect_err("v5 must reject");
    assert_eq!(
        err_v5.message,
        "the admitted mana source requires a closed tap price and no result rider"
    );

    // 2. Tap-free triple-color sacrifice mana (Verdant Eidolon) lowers
    //    losslessly via ManaOutput::MultipleOfOneColor on schema-v6.
    let g_mana = ManaCost {
        generic: 0,
        colored: [0, 0, 0, 0, 1, 0],
    };
    let verdant_ab = catalog_ability(
        g_mana,
        "{G}, Sacrifice",
        ActivationFlags {
            tap_source: false,
            sacrifice_source: true,
            mana_ability: true,
            sorcery_speed: false,
        },
        &[("fixed_mana_outputs", triple_five_modes.clone())],
        &[],
        vec![make_fixed_handler(
            g_mana,
            "{G}, Sacrifice",
            false,
            true,
            triple_five_modes,
        )],
        &[FIXED_MANA_OUTPUT_CAPABILITY],
        vec![],
        "battlefield",
    );
    let (rec, prog) = base_ctx("Creature — Spirit", vec![verdant_ab]);
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let AbilityKind::Activated {
        activation: verdant_act,
    } = lower_activation(&ctx_v6, &prog.abilities[0])
        .expect("triple-color sacrifice mana should lower on v6")
        .expect("expected Activated sacrifice mana ability")
    else {
        panic!("expected Activated sacrifice mana ability");
    };
    assert!(!verdant_act.cost.tap_source);
    assert!(verdant_act.cost.sacrifice_source);
    assert_eq!(verdant_act.cost.mana, g_mana);
    assert_eq!(
        verdant_act.result,
        ActivationResult::Mana(ManaOutput::MultipleOfOneColor {
            amount: 3,
            domain: ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()),
        })
    );
    assert!(verdant_act.validate(None).is_ok());

    // 3. Battlefield mana with source_counter_removal_cost lowers via the
    //    corroborated W8 mana-condition path on schema-v6.
    let counter_cost = json!({
        "amount": 1,
        "counter_name": "charge",
        "schema_version": 1
    });
    let mut cond_handler = make_fixed_handler(
        zero_mana(),
        "{T}, Remove a charge counter",
        true,
        false,
        c_bundle.clone(),
    );
    cond_handler["ability"]
        .as_object_mut()
        .unwrap()
        .insert("source_counter_removal_cost".into(), counter_cost.clone());
    let cond_ab = catalog_ability(
        zero_mana(),
        "{T}, Remove a charge counter",
        ActivationFlags {
            tap_source: true,
            sacrifice_source: false,
            mana_ability: true,
            sorcery_speed: false,
        },
        &[
            ("fixed_mana_outputs", c_bundle.clone()),
            ("source_counter_removal_cost", counter_cost),
        ],
        &[],
        vec![cond_handler],
        &[FIXED_MANA_OUTPUT_CAPABILITY, SOURCE_COUNTER_CAPABILITY],
        vec![],
        "battlefield",
    );
    let (rec, prog) = base_ctx("Artifact", vec![cond_ab]);
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx_v6, &prog.abilities[0])
        .expect("source_counter_removal_cost mana should lower on v6")
        .expect("expected Activated mana ability")
    else {
        panic!("expected Activated mana ability");
    };
    assert_eq!(
        activation.result,
        ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]))
    );
    assert_eq!(
        activation.requirements.source_counter,
        Some(SourceCounterCost {
            counter: CounterKind::Charge,
            amount: 1,
            any_kind: false,
        })
    );
}

#[test]
fn lowers_v6_tap_free_source_counter_removal_fixed_mana_activations() {
    let make_counter_mana = |type_line: &str,
                             cost_text: &str,
                             effect_text: &str,
                             counter_name: &str,
                             amount: u32,
                             modes: Value,
                             activation_limit: Option<&str>,
                             spend_restriction: Option<&str>,
                             caps: &[&str]| {
        let counter_cost = json!({
            "amount": amount,
            "counter_name": counter_name,
            "schema_version": 1
        });
        let mut handler_body = json!({
            "ability_id": "ab1",
            "line_index": 0,
            "oracle_line": format!("{cost_text}: {effect_text}"),
            "cost_text": cost_text,
            "effect_text": effect_text,
            "mana_cost": mana_cost_to_json(zero_mana()),
            "tap_source": false,
            "sacrifice_source": false,
            "life_payment": 0,
            "modes": modes.clone(),
            "source_counter_removal_cost": counter_cost.clone(),
        });
        let mut raw_overrides = vec![
            ("oracle_line", json!(format!("{cost_text}: {effect_text}"))),
            ("effect_text", json!(effect_text)),
            ("fixed_mana_outputs", modes),
            ("source_counter_removal_cost", counter_cost),
        ];
        let mut cost_overrides = Vec::new();
        if let Some(limit) = activation_limit {
            handler_body
                .as_object_mut()
                .unwrap()
                .insert("activation_limit".into(), json!(limit));
            raw_overrides.push(("activation_limit", json!(limit)));
            cost_overrides.push(("activation_limit", json!(limit)));
        }
        if let Some(restriction) = spend_restriction {
            handler_body
                .as_object_mut()
                .unwrap()
                .insert("spend_restriction".into(), json!(restriction));
            raw_overrides.push(("mana_spend_restriction", json!(restriction)));
        }
        let handler = json!({
            "handler_id": FIXED,
            "schema_version": 1,
            "event": "activate",
            "ability": handler_body,
        });
        let ab = catalog_ability(
            zero_mana(),
            cost_text,
            ActivationFlags {
                tap_source: false,
                sacrifice_source: false,
                mana_ability: true,
                sorcery_speed: false,
            },
            &raw_overrides,
            &cost_overrides,
            vec![handler],
            caps,
            vec![],
            "battlefield",
        );
        base_ctx(type_line, vec![ab])
    };

    // 1. Cryptic Trilobite shape: remove +1/+1, add {C}{C}, ability-only spend restriction.
    let cc_modes = json!([{ "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 2 } }]);
    let (rec, prog) = make_counter_mana(
        "Creature — Trilobite",
        "Remove a +1/+1 counter from this creature",
        "Add {C}{C}. Spend this mana only to activate abilities.",
        "+1/+1",
        1,
        cc_modes,
        None,
        Some("mana-restriction-v1|ability.any=*"),
        &[
            FIXED_MANA_OUTPUT_CAPABILITY,
            RESTRICTED_MANA_CAPABILITY,
            SOURCE_COUNTER_CAPABILITY,
        ],
    );
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx_v6, &prog.abilities[0])
        .expect("tap-free +1/+1 counter removal mana with ability-only restriction should lower")
        .expect("expected Activated mana ability")
    else {
        panic!("expected Activated mana ability");
    };
    assert!(!activation.cost.tap_source);
    assert!(!activation.cost.sacrifice_source);
    assert_eq!(
        activation.result,
        ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 2]))
    );
    assert_eq!(
        activation.spend_restriction,
        Some(ManaSpendRestriction::AbilityAny)
    );
    assert_eq!(
        activation.requirements.source_counter,
        Some(SourceCounterCost {
            counter: CounterKind::PlusOnePlusOne,
            amount: 1,
            any_kind: false,
        })
    );
    assert!(activation.validate(None).is_ok());

    // The fixed-output authority and the catalog must agree on both text and payment.
    let mut wrong_text = prog.abilities[0].clone();
    wrong_text.handlers[1]["ability"]["effect_text"] = json!("Add {C}.");
    assert!(lower_activation(&ctx_v6, &wrong_text).is_err());
    let mut wrong_amount = prog.abilities[0].clone();
    wrong_amount.handlers[1]["ability"]["source_counter_removal_cost"]["amount"] = json!(2);
    assert!(lower_activation(&ctx_v6, &wrong_amount).is_err());

    // Pre-v6 schema must fail closed.
    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
    assert!(lower_activation(&ctx_v5, &prog.abilities[0]).is_err());

    // 2. Ramos, Dragon Engine shape: remove 5 +1/+1, add WWUUBBRRGG, once_per_turn.
    let w2u2b2r2g2 =
        json!([{ "bundle": { "W": 2, "U": 2, "B": 2, "R": 2, "G": 2, "C": 0 } }]);
    let (rec, prog) = make_counter_mana(
        "Legendary Artifact Creature — Dragon",
        "Remove five +1/+1 counters from Ramos",
        "Add {W}{W}{U}{U}{B}{B}{R}{R}{G}{G}. Activate only once each turn.",
        "+1/+1",
        5,
        w2u2b2r2g2,
        Some("once_per_turn"),
        None,
        &[
            FIXED_MANA_OUTPUT_CAPABILITY,
            ONCE_PER_TURN_CAPABILITY,
            SOURCE_COUNTER_CAPABILITY,
        ],
    );
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx_v6, &prog.abilities[0])
        .expect("tap-free 5-counter once-per-turn mana should lower")
        .expect("expected Activated mana ability")
    else {
        panic!("expected Activated mana ability");
    };
    assert_eq!(
        activation.result,
        ActivationResult::Mana(ManaOutput::FixedBundle([2, 2, 2, 2, 2, 0]))
    );
    assert_eq!(
        activation.requirements.limit,
        Some(ActivationUseLimit::OncePerTurn)
    );
    assert_eq!(
        activation.requirements.source_counter,
        Some(SourceCounterCost {
            counter: CounterKind::PlusOnePlusOne,
            amount: 5,
            any_kind: false,
        })
    );
    assert!(activation.validate(None).is_ok());

    // 3. Pentad Prism / Crystalline Crawler shape: remove charge counter, any color.
    let five_modes = json!([
        { "bundle": { "W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0 } },
    ]);
    let (rec, prog) = make_counter_mana(
        "Artifact",
        "Remove a charge counter from this artifact",
        "Add one mana of any color.",
        "charge",
        1,
        five_modes.clone(),
        None,
        None,
        &[FIXED_MANA_OUTPUT_CAPABILITY, SOURCE_COUNTER_CAPABILITY],
    );
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx_v6, &prog.abilities[0])
        .expect("tap-free charge-counter any-color mana should lower")
        .expect("expected Activated mana ability")
    else {
        panic!("expected Activated mana ability");
    };
    assert_eq!(
        activation.result,
        ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(
            ManaColor::ALL[..5].to_vec()
        )))
    );
    assert_eq!(
        activation.requirements.source_counter,
        Some(SourceCounterCost {
            counter: CounterKind::Charge,
            amount: 1,
            any_kind: false,
        })
    );

    // 4. Negative: missing SOURCE_COUNTER_CAPABILITY fails closed.
    let (rec, prog) = make_counter_mana(
        "Artifact",
        "Remove a charge counter from this artifact",
        "Add one mana of any color.",
        "charge",
        1,
        five_modes.clone(),
        None,
        None,
        &[FIXED_MANA_OUTPUT_CAPABILITY],
    );
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    assert!(lower_activation(&ctx_v6, &prog.abilities[0]).is_err());

    // 5. Negative: zero counter removal amount fails closed.
    let (rec, prog) = make_counter_mana(
        "Artifact",
        "Remove a charge counter from this artifact",
        "Add one mana of any color.",
        "charge",
        0,
        five_modes,
        None,
        None,
        &[FIXED_MANA_OUTPUT_CAPABILITY, SOURCE_COUNTER_CAPABILITY],
    );
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    assert!(lower_activation(&ctx_v6, &prog.abilities[0]).is_err());

    // 6. Morselhoarder shape (-1/-1 counter) and Iceberg shape (ice counter).
    let c_mode = json!([{ "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 1 } }]);
    for (type_line, counter_name, expected_kind) in [
        ("Creature — Elemental", "-1/-1", CounterKind::MinusOneMinusOne),
        ("Enchantment", "ice", CounterKind::Ice),
    ] {
        let (rec, prog) = make_counter_mana(
            type_line,
            "Remove a counter",
            "Add {C}.",
            counter_name,
            1,
            c_mode.clone(),
            None,
            None,
            &[FIXED_MANA_OUTPUT_CAPABILITY, SOURCE_COUNTER_CAPABILITY],
        );
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx_v6, &prog.abilities[0])
            .expect("tap-free -1/-1 and ice counter mana should lower")
            .expect("expected Activated mana ability")
        else {
            panic!("expected Activated mana ability");
        };
        assert_eq!(
            activation.requirements.source_counter,
            Some(SourceCounterCost {
                counter: expected_kind,
                amount: 1,
                any_kind: false,
            })
        );
    }
}

#[test]
fn exhaust_waterbend_requires_the_typed_limit_and_large_price() {
    let generic = 20;
    let price = json!({"schema_version":1,"kind":"waterbend","generic":generic});
    let limit = json!("exhaust_once");
    let mut ability = catalog_ability(
        ManaCost { generic, colored: [0;6] }, "Waterbend {20}",
        ActivationFlags { tap_source:false, sacrifice_source:false, mana_ability:false, sorcery_speed:false },
        &[("waterbend", price.clone()), ("activation_limit", limit.clone())],
        &[("waterbend", price), ("activation_limit", limit)], vec![],
        &["cost.waterbend.fixed", "activation.exhaust.once_per_object", "turn.extra.fixed_after_current"],
        vec![json!({"op":"extra_turn","source":"$source","player":"$controller"})],
        "battlefield",
    );
    let (record, program) = base_ctx("Creature", vec![ability.clone()]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &ability).unwrap().unwrap() else {
        unreachable!();
    };
    assert_eq!(activation.requirements.waterbend, Some(20));
    assert_eq!(activation.requirements.limit,
        Some(np_card_program::artifacts::activation_requirements::ActivationUseLimit::ExhaustOnce));
    ability.cost_schema.as_mut().unwrap()["waterbend"]["generic"] = json!(19);
    assert!(lower_activation(&ctx, &ability).is_err());
}

#[test]
fn waterbend_requires_exact_fixed_price_and_capability() {
    for generic in 2..=6 {
        let price = json!({"schema_version":1,"kind":"waterbend","generic":generic});
        let mut ab = catalog_ability(
            ManaCost { generic, colored: [0;6] }, &format!("Waterbend {{{generic}}}"),
            ActivationFlags { tap_source:false, sacrifice_source:false, mana_ability:false, sorcery_speed:false },
            &[("waterbend", price.clone())], &[("waterbend", price)], vec![], &["cost.waterbend.fixed"],
            vec![json!({"op":"draw","count":1})], "battlefield",
        );
        let (rec, prog) = base_ctx("Creature", vec![ab.clone()]);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &ab).unwrap().unwrap() else { unreachable!() };
        assert_eq!(activation.requirements.waterbend, Some(generic));
        assert!(lower_activation(&LoweringContext::new(&rec, &prog, 5), &ab).is_err());
        let mut no_cap = ab.clone();
        no_cap.capability_dependencies.clear();
        assert!(lower_activation(&ctx, &no_cap).is_err());
        ab.cost_schema.as_mut().unwrap()["waterbend"]["generic"] = json!(generic + 1);
        assert!(lower_activation(&ctx, &ab).is_err());
    }
}

#[test]
fn source_counter_placement_cost_requires_exact_activation_and_matching_descriptors() {
    use np_card_program::artifacts::activation_requirements::ActivationSourcePayment;
    let field = "source_counter_placement_cost";
    let placement = json!({"schema_version":1,"recipient_scope":"source","counter_name":"-1/-1"});
    let raw = [(field, placement)];
    let ab = catalog_ability(
        zero_mana(), "Put a -1/-1 counter on this creature",
        ActivationFlags { tap_source:false, sacrifice_source:false, mana_ability:false, sorcery_speed:false },
        &raw, &raw, vec![],
        &["activation.source_counter_placement.fixed", "permanent.untap.effect"],
        vec![json!({"op":"untap","card":"$source.zone_object"})], "battlefield",
    );
    let (record, program) = base_ctx("Creature", vec![ab.clone()]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &ab).unwrap().unwrap()
        else { panic!("expected stack activation") };
    assert_eq!(activation.requirements.source_payment, Some(ActivationSourcePayment::PlaceMinusOneMinusOne));
    assert!(!activation.cost.tap_source && !activation.cost.untap_source);
    assert!(lower_activation(&LoweringContext::new(&record, &program, 5), &ab).is_err());
    for (key, value) in [
        ("counter_name", json!("-0/-1")), ("recipient_scope", json!("target")),
        ("schema_version", json!(2)), ("amount", json!(2)),
    ] {
        let mut bad = ab.clone();
        bad.handlers[0]["ability"][field][key] = value.clone();
        assert!(lower_activation(&ctx, &bad).is_err());
        bad.cost_schema.as_mut().unwrap()[field][key] = value;
        assert!(lower_activation(&ctx, &bad).is_err());
    }
    let mut bad = ab.clone();
    bad.cost_schema.as_mut().unwrap().as_object_mut().unwrap().remove(field);
    assert!(lower_activation(&ctx, &bad).is_err());
    let mut bad = ab.clone();
    bad.effects[0]["card"] = json!("$target.0");
    assert!(lower_activation(&ctx, &bad).is_err());
    let mut bad = ab.clone();
    bad.capability_dependencies.remove(0);
    assert!(lower_activation(&ctx, &bad).is_err());
    let mut bad = ab.clone();
    bad.effects.push(json!({"op":"draw","count":1}));
    assert!(lower_activation(&ctx, &bad).is_err());
}

#[test]
fn lowers_verified_source_payment_and_rejects_catalog_drift() {
    use np_card_program::artifacts::activation_requirements::ActivationSourcePayment;
    for (field, capability, tap, kind) in [
        ("source_hand_return", "activation.source_zone_change.owner_hand", false, ActivationSourcePayment::ReturnToOwnerHand),
        ("source_hand_return", "activation.source_zone_change.owner_hand", true, ActivationSourcePayment::ReturnToOwnerHand),
        ("exert_source", "untap.step.exert_player", true, ActivationSourcePayment::Exert),
    ] {
        let flags = ActivationFlags { tap_source: tap, sacrifice_source: false, mana_ability: false, sorcery_speed: false };
        let cost_text = match (kind, tap) {
            (ActivationSourcePayment::Exert, _) => "{T}, Exert this creature",
            (_, true) => "{T}, Return this creature to its owner's hand",
            (_, false) => "Return this creature to its owner's hand",
        };
        let mut ab = catalog_ability(
            zero_mana(), cost_text, flags, &[(field, json!(true))], &[(field, json!(true))],
            vec![], &[capability], vec![json!({"op":"draw","count":1})], "battlefield",
        );
        let (rec, prog) = base_ctx("Creature", vec![ab.clone()]);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &ab).unwrap().unwrap()
        else { panic!("expected stack activation") };
        assert_eq!(activation.requirements.source_payment, Some(kind));
        assert!(lower_activation(&LoweringContext::new(&rec, &prog, 5), &ab).is_err());
        ab.cost_schema.as_mut().unwrap()[field] = json!(false);
        assert!(lower_activation(&ctx, &ab).is_err());
    }
}

#[test]
fn payer_cost_catalog_matches_price_and_rejects_siblings() {
    use np_card_program::artifacts::activation_requirements::ActivationSourcePayment as Price;
    for (field, descriptor, expected, caps) in [
        ("discard_hand",json!(true),Price::DiscardHand,vec!["zone.discard.whole_hand","zone.change.destination_replacement"]),
        ("mill_library_cost",json!(1),Price::MillOne,vec!["activation.library_mill.fixed_cost","mana.production.fixed_resolution"]),
        ("fractional_life_payment",json!({"kind":"half_current_payer_life","schema_version":1,
            "quantity":{"kind":"half_quantity","rounding":"up","divisor":2,"schema_version":1}}),
            Price::HalfLifeUp,vec!["cost.life.half_current_resolution"]),
    ] {
        let flags=ActivationFlags {tap_source:expected!=Price::HalfLifeUp,sacrifice_source:false,
            mana_ability:false,sorcery_speed:false};
        let effect=if expected==Price::MillOne {
            json!({"op":"mana","amount":1,"color":"C","player":"$controller","source":"$source"})
        } else { json!({"op":"draw","count":1,"player":"$controller","private":true}) };
        let mut ab=catalog_ability(zero_mana(),"price",flags,&[(field,descriptor.clone())],
            &[(field,descriptor)],vec![],&caps,vec![effect],"battlefield");
        let (record,program)=base_ctx("Artifact",vec![ab.clone()]);
        let ctx=LoweringContext::new(&record,&program,6);
        let AbilityKind::Activated { activation }=lower_activation(&ctx,&ab).unwrap().unwrap() else { unreachable!() };
        assert_eq!(activation.requirements.source_payment,Some(expected));
        assert_eq!(activation.result,ActivationResult::Stack);
        assert!(lower_activation(&LoweringContext::new(&record,&program,5),&ab).is_err());
        ab.cost_schema.as_mut().unwrap()[field]=Value::Null;
        assert!(lower_activation(&ctx,&ab).is_err());
    }
}

#[test]
fn lowers_v6_modal_stack_activation_with_empty_effects() {
    let mana = ManaCost {
        generic: 2,
        colored: [0; 6],
    };
    let flags = ActivationFlags {
        tap_source: false,
        sacrifice_source: true,
        mana_ability: false,
        sorcery_speed: false,
    };
    let mut ab = catalog_ability(
        mana,
        "{2}, Sacrifice",
        flags,
        &[],
        &[],
        vec![],
        &[],
        vec![],
        "battlefield",
    );
    // Insidious Fungus shape: modes populated while ability.effects is empty.
    ab.modes = vec![
        json!({ "effects": [{ "op": "destroy_target" }] }),
        json!({ "effects": [{ "op": "draw_cards", "count": 1 }] }),
    ];

    let (rec, prog) = base_ctx("Creature — Fungus", vec![ab.clone()]);
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx_v6, &prog.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated modal stack ability");
    };
    assert_eq!(activation.result, ActivationResult::Stack);
    assert_eq!(activation.cost.mana, mana);
    assert!(activation.cost.sacrifice_source);

    // Pre-v6 must still reject empty effects even when modes is non-empty.
    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
    assert!(lower_activation(&ctx_v5, &prog.abilities[0]).is_err());

    // Empty effects with empty modes must still fail closed on v6.
    let mut empty_ab = ab;
    empty_ab.modes = vec![];
    let (empty_rec, empty_prog) = base_ctx("Creature — Fungus", vec![empty_ab]);
    let empty_ctx = LoweringContext::new(&empty_rec, &empty_prog, 6);
    assert!(lower_activation(&empty_ctx, &empty_prog.abilities[0]).is_err());
}

#[test]
fn uncompiled_variable_object_prices_never_become_tap_or_mana_only() {
    let flags = ActivationFlags {
        tap_source: true, sacrifice_source: false, mana_ability: false, sorcery_speed: false,
    };
    // Even an otherwise representable instruction must not swallow an opaque price.
    for price in [
        "Sacrifice X Clues",
        "Sacrifice an artifact with mana value X",
        "Sacrifice this creature and any number of other non-Eldrazi creatures",
        "Exile one or more creature cards from your graveyard",
    ] {
        let mut flags = flags;
        flags.tap_source = !price.starts_with("Exile");
        let mut mana = ManaCost { generic: 0, colored: [0; 6] };
        if !flags.tap_source {
            mana.generic = 1;
            mana.colored[2] = 1;
        }
        let text = if flags.tap_source {
            format!("{{T}}, {price}")
        } else {
            format!("{{1}}{{B}}, {price}")
        };
        let mut ability = catalog_ability(
            mana, &text, flags,
            &[("uncompiled_costs", json!([price]))],
            &[("uncompiled_costs", json!([price]))], vec![], &["zone.draw.library_to_hand"],
            vec![json!({"op":"draw","player":"$controller","count":1,"private":true})],
            "battlefield",
        );
        for missing_schema in [false, true] {
            if missing_schema {
                ability.cost_schema = None;
            }
            let (record, program) = base_ctx("Creature", vec![ability.clone()]);
            let ctx = LoweringContext::new(&record, &program, 6);
            assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
            let raw = program.abilities[0].handlers[0]["ability"].as_object().unwrap();
            assert_eq!(
                describe_unported_catalog_field(raw),
                Some("uncompiled_costs (non-empty uncompiled cost tokens)"),
            );
        }
    }
}

#[test]
fn describes_cluster4_unported_catalog_fields_precisely() {
    for (key, value, expected) in [
        (
            "fixed_mana_result",
            json!({ "kind": "gain_controller_life", "schema_version": 3, "amount": 1 }),
            "fixed_mana_result.gain_controller_life (missing from ActivationResult)",
        ),
        (
            "fixed_mana_result",
            json!({ "kind": "place_mana_charge_counter", "schema_version": 12, "amount": 1 }),
            "fixed_mana_result (missing from ActivationResult)",
        ),
        (
            "source_hand_return",
            json!(true),
            "source_hand_return (missing from ActivationCost)",
        ),
        (
            "variable_colored_reveal_price",
            json!({ "color": "U", "generic_mana": 2, "schema_version": 1 }),
            "variable_colored_reveal_price (missing from ActivationCost)",
        ),
        (
            "linked_exile_mana_value",
            json!(true),
            "linked_exile_mana_value (missing from ActivationCost)",
        ),
        (
            "announced_energy_reanimation",
            json!(true),
            "announced_energy_reanimation (missing from ActivationCost)",
        ),
        (
            "source_library_bottom",
            json!(true),
            "source_library_bottom (missing from ActivationCost)",
        ),
        (
            "granting_attachment_payment",
            json!({ "kind": "unattach_source" }),
            "granting_attachment_payment (missing from ActivationCost)",
        ),
        (
            "complex_symbols",
            json!(["X"]),
            "complex_symbols (missing from ActivationCost)",
        ),
    ] {
        let mut raw = Map::new();
        raw.insert(key.into(), value);
        assert_eq!(describe_unported_catalog_field(&raw), Some(expected));
    }

    // Admitted `damage_controller`, false bools, null values, and optioned complex symbols stay None.
    let mut ok_raw = Map::new();
    ok_raw.insert(
        "fixed_mana_result".into(),
        json!({ "kind": "damage_controller", "schema_version": 1, "amount": 1 }),
    );
    ok_raw.insert("source_hand_return".into(), json!(false));
    ok_raw.insert("variable_colored_reveal_price".into(), Value::Null);
    ok_raw.insert("complex_symbols".into(), json!(["W/U"]));
    ok_raw.insert("mana_cost_options".into(), json!([{}]));
    assert_eq!(describe_unported_catalog_field(&ok_raw), None);
}

#[test]
fn conditional_mana_preserves_condition_and_rejects_self_damage_combo() {
    let flags = ActivationFlags {
        tap_source: true,
        sacrifice_source: false,
        mana_ability: true,
        sorcery_speed: false,
    };
    let modes = json!([
        { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 1 } },
    ]);
    let fixed_handler = json!({
        "handler_id": FIXED,
        "schema_version": 1,
        "event": "activate",
        "ability": {
            "ability_id": "ab1",
            "line_index": 0,
            "oracle_line": "{T}: Effect.",
            "cost_text": "{T}",
            "effect_text": "Effect.",
            "mana_cost": mana_cost_to_json(zero_mana()),
            "tap_source": true,
            "sacrifice_source": false,
            "life_payment": 0,
            "modes": modes,
            "activation_conditions": [{ "not_your_turn": true }],
        }
    });
    let conds = json!([{ "not_your_turn": true }]);
    let ability = catalog_ability(
        zero_mana(),
        "{T}",
        flags,
        &[
            ("fixed_mana_outputs", modes.clone()),
            ("activation_conditions", conds.clone()),
        ],
        &[],
        vec![fixed_handler],
        &[FIXED_MANA_OUTPUT_CAPABILITY],
        vec![],
        "battlefield",
    );
    let (record, program) = base_ctx("Artifact", vec![ability]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated conditional mana");
    };
    assert_eq!(
        activation.requirements.condition,
        Some(PublicCondition::OtherTurn)
    );
    assert!(activation.is_conditional_mana());
    assert!(activation.validate(None).is_ok());

    // Combining a condition with mana_self_damage must fail closed rather than drop either.
    let result = json!({
        "schema_version": 1,
        "kind": "damage_controller",
        "amount": 1,
    });
    let damage_handler = json!({
        "handler_id": FIXED_RESULT,
        "schema_version": 2,
        "event": "activate",
        "ability": {
            "ability_id": "ab1",
            "line_index": 0,
            "oracle_line": "{T}: Effect.",
            "cost_text": "{T}",
            "effect_text": "Effect.",
            "mana_cost": mana_cost_to_json(zero_mana()),
            "tap_source": true,
            "sacrifice_source": false,
            "life_payment": 0,
            "modes": modes,
            "result": result,
        }
    });
    let combo = catalog_ability(
        zero_mana(),
        "{T}",
        flags,
        &[
            ("fixed_mana_outputs", modes),
            ("fixed_mana_result", result),
            ("activation_conditions", conds),
        ],
        &[],
        vec![damage_handler],
        &[FIXED_MANA_OUTPUT_CAPABILITY, FIXED_MANA_RESULT_CAPABILITY],
        vec![],
        "battlefield",
    );
    let (combo_rec, combo_prog) = base_ctx("Land", vec![combo]);
    let combo_ctx = LoweringContext::new(&combo_rec, &combo_prog, 6);
    let err = lower_activation(&combo_ctx, &combo_prog.abilities[0]).unwrap_err();
    assert!(err.message.contains("cannot also deal mana self-damage"));
}

#[test]
fn exile_source_does_not_mask_energy_or_x_diagnostic() {
    let mut raw = Map::new();
    raw.insert("exile_source".into(), json!(true));
    raw.insert("energy_payment".into(), json!(8));
    assert_eq!(
        describe_unported_catalog_field(&raw),
        Some("energy_payment (missing from ActivationCost)")
    );

    let mut x_raw = Map::new();
    x_raw.insert("exile_source".into(), json!(true));
    x_raw.insert("announced_x_symbols".into(), json!(1));
    assert_eq!(describe_unported_catalog_field(&x_raw), None);

    let mut only_exile = Map::new();
    only_exile.insert("exile_source".into(), json!(true));
    assert_eq!(describe_unported_catalog_field(&only_exile), None);
}

#[test]
fn pending_graveyard_hand_and_command_owner_carriers_validate() {
    let flags = ActivationFlags {
        tap_source: false,
        sacrifice_source: false,
        mana_ability: false,
        sorcery_speed: false,
    };
    let mana = ManaCost {
        generic: 3,
        colored: [2, 0, 0, 0, 0, 0],
    };
    let mut raw = Map::new();
    raw.insert("zones".into(), json!(["graveyard"]));
    raw.insert("mana_ability".into(), json!(false));
    raw.insert("sorcery_speed".into(), json!(false));
    raw.insert("tap_source".into(), json!(false));
    raw.insert("sacrifice_source".into(), json!(false));
    raw.insert("discard_source".into(), json!(false));
    raw.insert("target_schema".into(), Value::Null);
    raw.insert("builtin_semantic_key".into(), Value::Null);
    let gy_effect = json!({
        "op": "self_zone_move",
        "origin": "graveyard",
        "destination": "hand",
        "source_form": "card",
        "tapped": false,
    });
    let gy_handler = json!({
        "event": "activate",
        "handler_id": SELF_ZONE_MOVE,
        "schema_version": 1,
        "move": {
            "ability": raw.clone(),
            "origin": "graveyard",
            "destination": "hand",
            "schema_version": 1,
            "source_form": "card",
            "tapped": false,
        },
    });
    let mut gy_ab = catalog_ability(
        mana,
        "{3}{W}{W}",
        flags,
        &[],
        &[],
        vec![gy_handler.clone()],
        &[],
        vec![gy_effect],
        "graveyard",
    );
    gy_ab.provenance = json!({ "template_id": "activated-self-zone-move-v1" });
    assert_eq!(
        own_graveyard_hand_return_carrier(&gy_ab, &gy_handler, &raw, mana, 6, false, false, 0)
            .unwrap(),
        ActivationAccess::OwnGraveyard
    );
    // Zero mana without supplemental/exile/life must fail closed.
    assert!(
        own_graveyard_hand_return_carrier(
            &gy_ab,
            &gy_handler,
            &raw,
            zero_mana(),
            6,
            false,
            false,
            0
        )
        .is_err()
    );
    // Pre-v6 must fail closed because ReturnSourceToHand admission requires v6+.
    assert!(
        own_graveyard_hand_return_carrier(&gy_ab, &gy_handler, &raw, mana, 5, false, false, 0)
            .is_err()
    );
    // oracle-ir-v1301 `requires_complete_card_program: false` envelope matches cleanly.
    let gy_handler_rccp = json!({
        "event": "activate",
        "handler_id": SELF_ZONE_MOVE,
        "requires_complete_card_program": false,
        "schema_version": 1,
        "move": {
            "ability": raw.clone(),
            "origin": "graveyard",
            "destination": "hand",
            "requires_complete_card_program": false,
            "schema_version": 1,
            "source_form": "card",
            "tapped": false,
        },
    });
    assert_eq!(
        own_graveyard_hand_return_carrier(
            &gy_ab,
            &gy_handler_rccp,
            &raw,
            mana,
            6,
            false,
            false,
            0
        )
        .unwrap(),
        ActivationAccess::OwnGraveyard
    );
    // Life-payment-only graveyard->hand promotes to GraveyardOwner; supplemental keeps OwnGraveyard.
    assert_eq!(
        own_graveyard_hand_return_carrier(
            &gy_ab,
            &gy_handler_rccp,
            &raw,
            zero_mana(),
            6,
            false,
            false,
            3
        )
        .unwrap(),
        ActivationAccess::GraveyardOwner
    );
    assert_eq!(
        own_graveyard_hand_return_carrier(
            &gy_ab,
            &gy_handler_rccp,
            &raw,
            zero_mana(),
            6,
            true,
            false,
            0
        )
        .unwrap(),
        ActivationAccess::OwnGraveyard
    );
    // Mismatched requires_complete_card_program fails closed.
    let mut bad_rccp = gy_handler_rccp.clone();
    bad_rccp["requires_complete_card_program"] = json!(true);
    assert!(
        own_graveyard_hand_return_carrier(&gy_ab, &bad_rccp, &raw, mana, 6, false, false, 0)
            .is_err()
    );
    // Sorcery-speed graveyard->hand is admitted on schema-v6.
    let mut sorc_raw = raw.clone();
    sorc_raw.insert("sorcery_speed".into(), json!(true));
    let sorc_handler = json!({
        "event": "activate",
        "handler_id": SELF_ZONE_MOVE,
        "requires_complete_card_program": false,
        "schema_version": 1,
        "move": {
            "ability": sorc_raw.clone(),
            "origin": "graveyard",
            "destination": "hand",
            "requires_complete_card_program": false,
            "schema_version": 1,
            "source_form": "card",
            "tapped": false,
        },
    });
    assert_eq!(
        own_graveyard_hand_return_carrier(
            &gy_ab,
            &sorc_handler,
            &sorc_raw,
            mana,
            6,
            false,
            false,
            0
        )
        .unwrap(),
        ActivationAccess::OwnGraveyard
    );

    let cmd_mana = ManaCost {
        generic: 1,
        colored: [1, 1, 0, 0, 1, 0],
    };
    let mut cmd_raw = raw.clone();
    cmd_raw.insert("zones".into(), json!(["command"]));
    let cmd_effect = json!({
        "op": "self_zone_move",
        "origin": "command",
        "destination": "battlefield",
        "source_form": "card",
        "tapped": false,
    });
    let cmd_handler = json!({
        "event": "activate",
        "handler_id": SELF_ZONE_MOVE,
        "schema_version": 1,
        "move": {
            "ability": cmd_raw.clone(),
            "origin": "command",
            "destination": "battlefield",
            "schema_version": 1,
            "source_form": "card",
            "tapped": false,
        },
    });
    let mut cmd_ab = catalog_ability(
        cmd_mana,
        "{1}{G}{W}{U}",
        flags,
        &[],
        &[],
        vec![cmd_handler.clone()],
        &[],
        vec![cmd_effect],
        "command",
    );
    cmd_ab.provenance = json!({ "template_id": "activated-self-zone-move-v1" });
    assert!(
        command_owner_battlefield_return_carrier(&cmd_ab, &cmd_handler, &cmd_raw, cmd_mana)
            .is_ok()
    );
    assert!(
        command_owner_battlefield_return_carrier(&cmd_ab, &cmd_handler, &cmd_raw, zero_mana())
            .is_err()
    );
}

#[test]
fn announced_x_payment_preserves_minimum_and_selected_cost() {
    let choice = json!([{
        "kind": "return_one_to_owner_hand", "count": 2, "zone": "battlefield",
        "card_type": null, "another": false, "return_schema_version": 7,
        "predicate": {
            "colors_all": [], "colors_any": [], "controller": "$actor",
            "exclude_ref": null, "excluded_types": [], "include_phased_out": false,
            "keywords_all": [], "known_to_actor": true, "owner": null,
            "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null,
            "types_all": ["land"], "types_any": [], "zones": ["battlefield"],
        },
    }]);
    let compact = expected_compact_choice(choice[0].as_object().unwrap());
    let ability = catalog_ability(
        zero_mana(),
        "{X}, Return two lands you control to their owner's hand",
        ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        },
        &[
            ("choices", choice),
            ("announced_x_symbols", json!(1)),
            ("announced_x_minimum", json!(1)),
        ],
        &[
            ("choices", json!([compact])),
            ("announced_x_symbols", json!(1)),
            ("announced_x_minimum", json!(1)),
        ],
        vec![],
        &[SELECTED_ZONE_CHANGE_CAPABILITY],
        vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})],
        "battlefield",
    );
    let (record, program) = base_ctx("Artifact", vec![ability]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let ability = &program.abilities[0];
    assert!(lower_activation(&ctx, ability).unwrap().is_some());
    let cost = lower_object_costs(&ctx, ability).unwrap().unwrap();
    assert_eq!((cost.x_units, cost.x_min, cost.objects.len()), (1, 1, 1));

    let mut mismatch = ability.clone();
    mismatch.handlers[0]["ability"]["announced_x_minimum"] = json!(2);
    assert!(lower_activation(&ctx, &mismatch).is_err());
    assert!(lower_object_costs(&ctx, &mismatch).is_err());
    let v5 = LoweringContext::new(&record, &program, 5);
    assert!(lower_object_costs(&v5, ability).is_err());
}

#[test]
fn pending_energy_and_announced_x_helpers_delegate_to_w8_parsers() {
    let flags = ActivationFlags {
        tap_source: false,
        sacrifice_source: false,
        mana_ability: false,
        sorcery_speed: false,
    };
    let mut energy_ab = catalog_ability(
        zero_mana(),
        "Pay {E}{E}",
        flags,
        &[],
        &[],
        vec![],
        &[],
        vec![],
        "battlefield",
    );
    let mut energy_cost = expected_cost_schema(
        &mana_cost_to_json(zero_mana()),
        "Pay {E}{E}",
        false,
        false,
        false,
        false,
        0,
        None,
        None,
        None,
        None,
        None,
        None,
    );
    energy_cost
        .as_object_mut()
        .unwrap()
        .insert("energy_payment".into(), json!(2));
    energy_ab.cost_schema = Some(energy_cost);
    let (e_rec, e_prog) = base_ctx("Enchantment", vec![energy_ab]);
    let e_ctx = LoweringContext::new(&e_rec, &e_prog, 6);
    let spec = parse_pending_energy_activation_cost(&e_ctx, &e_prog.abilities[0]).unwrap();
    assert_eq!(spec.energy_payment, 2);

    let x_mana = ManaCost {
        generic: 0,
        colored: [0, 0, 0, 1, 0, 0],
    };
    let mut x_ab = catalog_ability(
        x_mana,
        "{X}{R}",
        flags,
        &[],
        &[],
        vec![],
        &[],
        vec![],
        "battlefield",
    );
    let mut x_cost = expected_cost_schema(
        &mana_cost_to_json(x_mana),
        "{X}{R}",
        false,
        false,
        false,
        false,
        0,
        None,
        None,
        None,
        None,
        None,
        None,
    );
    x_cost
        .as_object_mut()
        .unwrap()
        .insert("announced_x_symbols".into(), json!(1));
    x_ab.cost_schema = Some(x_cost);
    let (x_rec, x_prog) = base_ctx("Creature", vec![x_ab]);
    let x_ctx = LoweringContext::new(&x_rec, &x_prog, 6);
    let x_spec =
        parse_pending_announced_x_activation_cost(&x_ctx, &x_prog.abilities[0]).unwrap();
    assert_eq!(x_spec.announced_x_symbols, 1);
}

#[test]
fn lowers_non_creature_restricted_fixed_bundle_and_priced_tap_mana() {
    let make_restricted_tap = |mana: ManaCost,
                               cost_text: &str,
                               modes: Value,
                               restriction: &str| {
        let flags = ActivationFlags {
            tap_source: true,
            sacrifice_source: false,
            mana_ability: true,
            sorcery_speed: false,
        };
        let handler = json!({
            "handler_id": FIXED,
            "schema_version": 1,
            "event": "activate",
            "ability": {
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": format!("{cost_text}: Effect."),
                "cost_text": cost_text,
                "effect_text": "Effect.",
                "mana_cost": mana_cost_to_json(mana),
                "tap_source": true,
                "sacrifice_source": false,
                "life_payment": 0,
                "modes": modes.clone(),
                "spend_restriction": restriction,
            }
        });
        catalog_ability(
            mana,
            cost_text,
            flags,
            &[
                ("fixed_mana_outputs", modes),
                ("mana_spend_restriction", json!(restriction)),
            ],
            &[],
            vec![handler],
            &[FIXED_MANA_OUTPUT_CAPABILITY, RESTRICTED_MANA_CAPABILITY],
            vec![],
            "battlefield",
        )
    };

    // Mishra's Workshop shape: {T}: Add {C}{C}{C} restricted to artifact spells.
    let ccc_modes = json!([
        { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 3 } },
    ]);
    let workshop = make_restricted_tap(
        zero_mana(),
        "{T}",
        ccc_modes.clone(),
        "mana-restriction-v1|spell.types_any=artifact",
    );
    let (ws_rec, ws_prog) = base_ctx("Land", vec![workshop]);
    let ws_ctx = LoweringContext::new(&ws_rec, &ws_prog, 6);
    let AbilityKind::Activated { activation } =
        lower_activation(&ws_ctx, &ws_prog.abilities[0])
            .unwrap()
            .unwrap()
    else {
        panic!("expected Activated restricted fixed-bundle mana");
    };
    assert_eq!(
        activation.result,
        ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 3]))
    );
    assert_eq!(
        activation.spend_restriction,
        Some(ManaSpendRestriction::SpellTypesAny(vec![
            CardType::Artifact
        ]))
    );

    // Mightstone and Weakstone shape: {T}: Add {C}{C} with nonartifact_spell_prohibited.
    let cc_modes = json!([
        { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 2 } },
    ]);
    let mightstone = make_restricted_tap(
        zero_mana(),
        "{T}",
        cc_modes,
        "nonartifact_spell_prohibited",
    );
    let (ms_rec, ms_prog) = base_ctx("Legendary Artifact — Powerstone", vec![mightstone]);
    let ms_ctx = LoweringContext::new(&ms_rec, &ms_prog, 6);
    let AbilityKind::Activated { activation } =
        lower_activation(&ms_ctx, &ms_prog.abilities[0])
            .unwrap()
            .unwrap()
    else {
        panic!("expected Activated powerstone-restricted fixed-bundle mana");
    };
    assert_eq!(
        activation.result,
        ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 2]))
    );
    assert_eq!(
        activation.spend_restriction,
        Some(ManaSpendRestriction::NonartifactSpellProhibited)
    );

    // Cormela shape: {1}, {T}: Add {U}{B}{R} restricted to instant/sorcery spells.
    let one_generic = ManaCost {
        generic: 1,
        colored: [0; 6],
    };
    let ubr_modes = json!([
        { "bundle": { "W": 0, "U": 1, "B": 1, "R": 1, "G": 0, "C": 0 } },
    ]);
    let cormela = make_restricted_tap(
        one_generic,
        "{1}, {T}",
        ubr_modes,
        "mana-restriction-v1|spell.types_any=instant,sorcery",
    );
    let (cm_rec, cm_prog) = base_ctx("Legendary Creature — Vampire Wizard", vec![cormela]);
    let cm_ctx = LoweringContext::new(&cm_rec, &cm_prog, 6);
    let AbilityKind::Activated { activation } =
        lower_activation(&cm_ctx, &cm_prog.abilities[0])
            .unwrap()
            .unwrap()
    else {
        panic!("expected Activated priced restricted tap mana");
    };
    assert_eq!(activation.cost.mana, one_generic);
    assert_eq!(
        activation.result,
        ActivationResult::Mana(ManaOutput::FixedBundle([0, 1, 1, 1, 0, 0]))
    );
    assert_eq!(
        activation.spend_restriction,
        Some(ManaSpendRestriction::SpellTypesAny(vec![
            CardType::Instant,
            CardType::Sorcery
        ]))
    );

    // On schema-v6, CreatureSpellOnly relaxes to any valid ManaOutput (matching artifacts/activation.rs).
    let v6_creature_only =
        make_restricted_tap(zero_mana(), "{T}", ccc_modes.clone(), "creature_spell_only");
    let (bc_rec, bc_prog) = base_ctx("Land", vec![v6_creature_only]);
    let bc_ctx_v6 = LoweringContext::new(&bc_rec, &bc_prog, 6);
    let AbilityKind::Activated { activation } =
        lower_activation(&bc_ctx_v6, &bc_prog.abilities[0])
            .unwrap()
            .unwrap()
    else {
        panic!("expected Activated v6 creature_spell_only fixed-bundle mana");
    };
    assert_eq!(
        activation.result,
        ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 3]))
    );
    assert_eq!(
        activation.spend_restriction,
        Some(ManaSpendRestriction::CreatureSpellOnly)
    );
    // Pre-v6 CreatureSpellOnly MUST keep its five-color unpriced tap guard intact.
    let bc_ctx_v5 = LoweringContext::new(&bc_rec, &bc_prog, 5);
    let err = lower_activation(&bc_ctx_v5, &bc_prog.abilities[0])
        .expect_err("pre-v6 creature_spell_only on fixed bundle must fail closed");
    assert!(
        err.message
            .contains("restricted tap requires a wholly fixed five-color output domain")
    );
}

fn make_equip_pair(
    ability_suffix: &str,
    builtin_key: &str,
    capability: &str,
    target_schema: Value,
    mana_generic: u16,
    activation_limit: Option<&str>,
    extra_ability_caps: &[&str],
) -> (CardRecord, CardProgram) {
    let mana = ManaCost {
        generic: mana_generic,
        colored: [0; 6],
    };
    let mana_json = mana_cost_to_json(mana);
    let mut raw = Map::new();
    raw.insert("ability_id".into(), json!(ability_suffix));
    raw.insert("line_index".into(), json!(1));
    raw.insert("oracle_line".into(), json!("Equip"));
    raw.insert("cost_text".into(), json!(format!("{{{mana_generic}}}")));
    raw.insert("effect_text".into(), json!("Attach to target permanent."));
    raw.insert("builtin_semantic_key".into(), json!(builtin_key));
    raw.insert("zones".into(), json!(["battlefield"]));
    raw.insert("sorcery_speed".into(), json!(true));
    raw.insert("tap_source".into(), json!(false));
    raw.insert("sacrifice_source".into(), json!(false));
    raw.insert("mana_ability".into(), json!(false));
    raw.insert("discard_source".into(), json!(false));
    raw.insert("exile_source".into(), json!(false));
    raw.insert("untap_source".into(), json!(false));
    raw.insert("life_payment".into(), json!(0));
    raw.insert("energy_payment".into(), json!(0));
    raw.insert("loyalty_delta".into(), Value::Null);
    raw.insert("choices".into(), json!([]));
    raw.insert("uncompiled_costs".into(), json!([]));
    raw.insert("complex_symbols".into(), json!([]));
    raw.insert("generic_reduction_per_legendary_creature".into(), json!(0));
    raw.insert("schema_version".into(), json!(1));
    raw.insert("source_counter_removal_cost".into(), Value::Null);
    raw.insert(
        "activation_limit".into(),
        activation_limit.map_or(Value::Null, |s| json!(s)),
    );
    raw.insert("crew_threshold".into(), Value::Null);
    raw.insert("library_search_types".into(), json!([]));
    raw.insert("fixed_mana_outputs".into(), json!([]));
    raw.insert("color_set_mana_output".into(), Value::Null);
    raw.insert("dynamic_mana_output".into(), Value::Null);
    raw.insert("mana_spend_restriction".into(), Value::Null);
    raw.insert("activation_conditions".into(), json!([]));
    raw.insert("mana".into(), mana_json);
    raw.insert("target_schema".into(), target_schema);

    let handler = json!({
        "handler_id": CATALOG,
        "schema_version": 1,
        "event": "activate",
        "ability": Value::Object(raw),
    });
    let equip_ability = AbilityIR {
        ability_id: format!("ability:catalog:front:{ability_suffix}"),
        face_id: Some("front".to_string()),
        event: "activate".to_string(),
        active_zone: "battlefield".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: extra_ability_caps.iter().map(|s| (*s).to_string()).collect(),
        handlers: vec![handler],
        ..AbilityIR::default()
    };
    let auth_ability = AbilityIR {
        ability_id: "ability:kw1".to_string(),
        face_id: Some("front".to_string()),
        event: "activate".to_string(),
        active_zone: "battlefield".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![capability.to_string()],
        coverage: vec![
            "generated_oracle_ir".to_string(),
            "activated_ability".to_string(),
            "equip".to_string(),
        ],
        provenance: json!({
            "source_span": { "line": 2 },
            "template_id": "printed-keyword-list-v1",
        }),
        ..AbilityIR::default()
    };
    base_ctx("Artifact — Equipment", vec![equip_ability, auth_ability])
}

#[test]
fn face_local_equip_checks_catalog_identity_printed_price_and_authority() {
    let (mut record, mut program) = make_equip_pair(
        "ab2", "builtin:equip", EQUIP_CAPABILITY, equip_target_schema(), 1, None, &[],
    );
    let front = LoweringContext::new(&record, &program, 6);
    assert!(equip_payload(&front, &program.abilities[0]).unwrap().is_some());

    let equipment_face = "Named Equipment";
    let reverse_face = "Named Adventure";
    record.layout = "adventure".into();
    program.faces[0].face_id = equipment_face.into();
    program.faces[0].name = equipment_face.into();
    program.faces.push(FaceIR {
        face_id: reverse_face.into(), name: reverse_face.into(), type_line: "Instant — Adventure".into(),
        ..FaceIR::default()
    });
    record.faces = program.faces.clone();
    record.faces[0].oracle_text = "Equipped creature gets +1/+0.\nEquip {1}{R}".into();
    let catalog = &mut program.abilities[0];
    catalog.ability_id = format!("ability:catalog:{equipment_face}:ab2");
    catalog.key = format!("{}:catalog:{equipment_face}:ability:ab2", record.oracle_id);
    catalog.face_id = Some(equipment_face.into());
    catalog.provenance["face_id"] = json!(equipment_face);
    let price = ManaCost { generic: 1, colored: [0, 0, 0, 1, 0, 0] };
    let raw = &mut catalog.handlers[0]["ability"];
    raw["oracle_line"] = json!("Equip {1}{R}");
    raw["effect_text"] = json!("Attach this Equipment to target creature you control. Activate only as a sorcery.");
    raw["cost_text"] = json!("{1}{R}");
    raw["mana"] = mana_cost_to_json(price);
    program.abilities[1].face_id = Some(equipment_face.into());
    program.abilities[1].event = "continuous".into();
    let ability = &program.abilities[0];
    let ctx = LoweringContext::new(&record, &program, 6).for_ability(ability).unwrap();
    let Some(AbilityKind::Activated { activation }) = lower_activation(&ctx, ability).unwrap() else {
        panic!("expected a named-face Equip activation");
    };
    assert_eq!(activation.timing, ActivationTiming::Sorcery);
    assert_eq!(activation.cost.mana, price);
    let (targets, operations) = equip_payload(&ctx, ability).unwrap().unwrap();
    assert_eq!(targets, lower_targets(&ctx, &equip_target_schema()).unwrap());
    assert_eq!(operations, [Operation::AttachSource { target: 0 }]);

    let (mut reminder_record, mut reminder_program) = (record.clone(), program.clone());
    let reminder = "Equip {1}{R} ({1}{R}: Attach to target creature you control. Equip only as a sorcery.)";
    reminder_record.faces[0].oracle_text = format!("Equipped creature gets +1/+0.\n{reminder}");
    reminder_program.abilities[0].handlers[0]["ability"]["oracle_line"] = json!(reminder);
    let entry = &reminder_program.abilities[0];
    let reminder_ctx = LoweringContext::new(&reminder_record, &reminder_program, 6)
        .for_ability(entry).unwrap();
    assert_eq!(equip_payload(&reminder_ctx, entry).unwrap(), Some((targets, operations)));
    reminder_record.faces[0].oracle_text = reminder_record.faces[0].oracle_text
        .replace("Equip only as a sorcery.", "Equip only during combat.");
    let changed_ctx = LoweringContext::new(&reminder_record, &reminder_program, 6)
        .for_ability(entry).unwrap();
    assert!(equip_payload(&changed_ctx, entry).is_err());

    for mismatch in ["catalog key", "front alias", "line ordinal", "mana vector", "printed price",
        "printed face", "duplicate printed face", "effect recipient", "provenance face", "sibling face", "sibling trust", "schema version"]
    {
        let (mut record, mut program) = (record.clone(), program.clone());
        let mut version = 6;
        match mismatch {
            "catalog key" => program.abilities[0].key = format!("{}:catalog:{reverse_face}:ability:ab2", record.oracle_id),
            "front alias" => program.abilities[0].ability_id = "ability:catalog:front:ab2".into(),
            "line ordinal" => program.abilities[0].handlers[0]["ability"]["line_index"] = json!(0),
            "mana vector" => program.abilities[0].handlers[0]["ability"]["mana"]["R"] = json!(0),
            "printed price" => record.faces[0].oracle_text = "Equipped creature gets +1/+0.\nEquip {2}".into(),
            "printed face" => record.faces[0].face_id = "Unrelated Face".into(),
            "duplicate printed face" => record.faces.push(record.faces[0].clone()),
            "effect recipient" => program.abilities[0].handlers[0]["ability"]["effect_text"] = json!("Attach this Equipment to target creature an opponent controls."),
            "provenance face" => program.abilities[0].provenance["face_id"] = json!(reverse_face),
            "sibling face" => program.abilities[1].face_id = Some(reverse_face.into()),
            "sibling trust" => program.abilities[1].trust_level = "provisional".into(),
            "schema version" => version = 5,
            _ => unreachable!(),
        }
        let ability = &program.abilities[0];
        let ctx = LoweringContext::new(&record, &program, version).for_ability(ability).unwrap();
        assert!(equip_payload(&ctx, ability).is_err(), "accepted mismatched {mismatch}");
    }
}

#[test]
fn b5b3_restricted_equip_and_equip_planeswalker_shapes() {
    // A1: subtypes_any (non-empty unique normalized strings)
    let subtypes_schema = json!({
        "categories": ["permanent"],
        "controller": "you",
        "count": 1,
        "creature": true,
        "subtypes_any": ["human", "soldier"],
        "zones": ["battlefield"],
    });
    let (rec, prog) = make_equip_pair(
        "ab1",
        "builtin:equip",
        RESTRICTED_EQUIP_CAPABILITY,
        subtypes_schema.clone(),
        2,
        None,
        &[],
    );
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let (targets, ops) = equip_payload(&ctx, &prog.abilities[0])
        .expect("A1 subtypes_any equip should lower")
        .expect("expected Some payload");
    assert_eq!(targets.len(), 1);
    assert_eq!(ops, vec![Operation::AttachSource { target: 0 }]);

    // A2: commander: true
    let commander_schema = json!({
        "categories": ["permanent"],
        "commander": true,
        "controller": "you",
        "count": 1,
        "creature": true,
        "zones": ["battlefield"],
    });
    let (rec, prog) = make_equip_pair(
        "ab2",
        "builtin:equip",
        RESTRICTED_EQUIP_CAPABILITY,
        commander_schema,
        1,
        None,
        &[],
    );
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let (targets, ops) = equip_payload(&ctx, &prog.abilities[0])
        .expect("A2 commander equip should lower")
        .expect("expected Some payload");
    assert_eq!(targets.len(), 1);
    assert_eq!(ops, vec![Operation::AttachSource { target: 0 }]);

    // A3: token: true
    let token_schema = json!({
        "categories": ["permanent"],
        "controller": "you",
        "count": 1,
        "creature": true,
        "token": true,
        "zones": ["battlefield"],
    });
    let (rec, prog) = make_equip_pair(
        "ab3",
        "builtin:equip",
        RESTRICTED_EQUIP_CAPABILITY,
        token_schema.clone(),
        1,
        None,
        &[],
    );
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let (targets, ops) = equip_payload(&ctx, &prog.abilities[0])
        .expect("A3 token equip should lower")
        .expect("expected Some payload");
    assert_eq!(targets.len(), 1);
    assert_eq!(ops, vec![Operation::AttachSource { target: 0 }]);

    // A4: once_per_turn preserved on restricted Equip (Leather Armor)
    let (rec, prog) = make_equip_pair(
        "ab4",
        "builtin:equip",
        RESTRICTED_EQUIP_CAPABILITY,
        token_schema.clone(),
        0,
        Some("once_per_turn"),
        &[ONCE_PER_TURN_CAPABILITY],
    );
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let Some(AbilityKind::Activated { activation }) =
        lower_activation(&ctx, &prog.abilities[0]).expect("A4 once_per_turn should lower")
    else {
        panic!("expected Activated spec");
    };
    assert_eq!(
        activation.requirements.limit,
        Some(ActivationUseLimit::OncePerTurn)
    );
    assert!(equip_payload(&ctx, &prog.abilities[0]).unwrap().is_some());

    // A4 negative: twice_per_turn rejected on restricted Equip
    let (rec, prog) = make_equip_pair(
        "ab5",
        "builtin:equip",
        RESTRICTED_EQUIP_CAPABILITY,
        token_schema,
        0,
        Some("twice_per_turn"),
        &[TWICE_PER_TURN_CAPABILITY],
    );
    let ctx = LoweringContext::new(&rec, &prog, 6);
    assert!(lower_activation(&ctx, &prog.abilities[0]).is_err());

    // A7: Luxior, Giada's Gift (builtin:equip-planeswalker)
    let (rec, prog) = make_equip_pair(
        "ab6",
        "builtin:equip-planeswalker",
        PLANESWALKER_EQUIP_CAPABILITY,
        equip_planeswalker_target_schema(),
        3,
        None,
        &[],
    );
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let (targets, ops) = equip_payload(&ctx, &prog.abilities[0])
        .expect("A7 equip-planeswalker should lower")
        .expect("expected Some payload");
    assert_eq!(targets.len(), 1);
    assert_eq!(ops, vec![Operation::AttachSource { target: 0 }]);

    // Reject unknown target schema keys and invalid subtypes_any forms
    let mut unknown_key = Map::new();
    unknown_key.insert(
        "target_schema".into(),
        json!({
            "categories": ["permanent"],
            "controller": "you",
            "count": 1,
            "creature": true,
            "commander": true,
            "extra_unknown": true,
            "zones": ["battlefield"],
        }),
    );
    assert!(verified_restricted_equip_target_schema(&unknown_key).is_none());

    let mut dup_subtypes = Map::new();
    dup_subtypes.insert(
        "target_schema".into(),
        json!({
            "categories": ["permanent"],
            "controller": "you",
            "count": 1,
            "creature": true,
            "subtypes_any": ["human", "human"],
            "zones": ["battlefield"],
        }),
    );
    assert!(verified_restricted_equip_target_schema(&dup_subtypes).is_none());

    let mut empty_subtypes = Map::new();
    empty_subtypes.insert(
        "target_schema".into(),
        json!({
            "categories": ["permanent"],
            "controller": "you",
            "count": 1,
            "creature": true,
            "subtypes_any": [],
            "zones": ["battlefield"],
        }),
    );
    assert!(verified_restricted_equip_target_schema(&empty_subtypes).is_none());

    let mut upper_subtypes = Map::new();
    upper_subtypes.insert(
        "target_schema".into(),
        json!({
            "categories": ["permanent"],
            "controller": "you",
            "count": 1,
            "creature": true,
            "subtypes_any": ["Human"],
            "zones": ["battlefield"],
        }),
    );
    assert!(verified_restricted_equip_target_schema(&upper_subtypes).is_none());
}

#[test]
fn lower_fixed_modes_supports_uniform_multiple_of_one_color_and_rejects_mixed_amounts() {
    let lotus_modes = json!([
        { "bundle": { "W": 3, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 3, "B": 0, "R": 0, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": 3, "R": 0, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": 0, "R": 3, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 3, "C": 0 } },
    ]);
    let output = lower_fixed_modes(&lotus_modes).expect("5x3 single-color modes should lower");
    assert_eq!(
        output,
        ManaOutput::MultipleOfOneColor {
            amount: 3,
            domain: ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()),
        }
    );

    let mixed_modes = json!([
        { "bundle": { "W": 2, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 3, "B": 0, "R": 0, "G": 0, "C": 0 } },
    ]);
    assert!(lower_fixed_modes(&mixed_modes).is_err());
}

#[test]
fn lower_fixed_modes_supports_complete_combinations_and_rejects_incomplete_sets() {
    use np_card_program::artifacts::mana_combination::expand_combination_bundles;

    let modes_json = |bundles: &[[u32; 6]]| -> Value {
        Value::Array(
            bundles
                .iter()
                .map(|b| {
                    json!({
                        "bundle": {
                            "W": b[0], "U": b[1], "B": b[2], "R": b[3], "G": b[4], "C": b[5]
                        }
                    })
                })
                .collect(),
        )
    };

    let five = ManaColor::ALL[..5].to_vec();
    let cases = vec![
        (2, five.clone(), true),
        (2, five.clone(), false),
        (
            2,
            vec![ManaColor::Blue, ManaColor::Black, ManaColor::Red],
            false,
        ),
        (3, vec![ManaColor::Red, ManaColor::Green], false),
        (3, five.clone(), false),
        (4, five.clone(), false),
        (5, five.clone(), false),
    ];

    for (amount, colors, distinct_colors) in cases {
        let bundles = expand_combination_bundles(amount, &colors, distinct_colors)
            .expect("combination should expand");
        let output =
            lower_fixed_modes(&modes_json(&bundles)).expect("complete combination should lower");
        assert_eq!(
            output,
            ManaOutput::Combination {
                amount,
                domain: ManaColorDomain::FixedColors(colors),
                distinct_colors,
            }
        );
    }

    let mut incomplete = expand_combination_bundles(2, &five, true).expect("pairs");
    incomplete.pop();
    assert!(lower_fixed_modes(&modes_json(&incomplete)).is_err());
}

#[test]
fn lowers_fixed_mana_result_skip_actor_untap_and_rejects_mismatch() {
    let flags = ActivationFlags {
        tap_source: true,
        sacrifice_source: false,
        mana_ability: true,
        sorcery_speed: false,
    };
    let modes = json!([
        { "bundle": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0 } },
    ]);
    let result = json!({
        "schema_version": 1,
        "kind": "skip_actor_untap",
        "amount": 0,
    });
    let handler = json!({
        "handler_id": FIXED_RESULT,
        "schema_version": 2,
        "event": "activate",
        "ability": {
            "ability_id": "ab1",
            "line_index": 0,
            "oracle_line": "{T}: Effect.",
            "cost_text": "{T}",
            "effect_text": "Effect.",
            "mana_cost": mana_cost_to_json(zero_mana()),
            "tap_source": true,
            "sacrifice_source": false,
            "life_payment": 0,
            "modes": modes,
            "result": result,
        }
    });
    let ability = catalog_ability(
        zero_mana(),
        "{T}",
        flags,
        &[
            ("fixed_mana_outputs", modes.clone()),
            ("fixed_mana_result", result.clone()),
        ],
        &[],
        vec![handler],
        &[FIXED_MANA_OUTPUT_CAPABILITY, FIXED_MANA_RESULT_CAPABILITY, "untap.step.exert_player"],
        vec![],
        "battlefield",
    );
    let (record, program) = base_ctx("Land", vec![ability]);
    let ctx_v6 = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx_v6, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert!(activation.requirements.skip_actor_untap);
    assert_eq!(activation.requirements.mana_self_damage, None);
    assert_eq!(
        activation.result,
        ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(vec![
            ManaColor::Red,
            ManaColor::Green,
        ])))
    );

    // Schema v5 must reject skip_actor_untap.
    let ctx_v5 = LoweringContext::new(&record, &program, 5);
    assert!(lower_activation(&ctx_v5, &program.abilities[0]).is_err());

    let mut missing_proof = program.abilities[0].clone();
    missing_proof.capability_dependencies.retain(|cap| cap != "untap.step.exert_player");
    let mut extra_cost = program.abilities[0].clone();
    extra_cost.handlers[1]["ability"]["energy_payment"] = json!(1);
    let mut unbound = program.abilities[0].clone();
    unbound.handlers[0]["ability"].as_object_mut().unwrap().remove("fixed_mana_result");
    let mut extra_result = program.abilities[0].clone();
    extra_result.handlers[0]["ability"]["fixed_mana_result"]["unexpected"] = json!(true);
    extra_result.handlers[1]["ability"]["result"]["unexpected"] = json!(true);
    for bad in [missing_proof, extra_cost, unbound, extra_result] {
        let (record, program) = base_ctx("Land", vec![bad]);
        let context = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&context, &program.abilities[0]).is_err());
    }

    // Non-zero amount fails closed.
    let bad_result = json!({
        "schema_version": 1,
        "kind": "skip_actor_untap",
        "amount": 1,
    });
    let bad_handler = json!({
        "handler_id": FIXED_RESULT,
        "schema_version": 2,
        "event": "activate",
        "ability": {
            "ability_id": "ab1",
            "line_index": 0,
            "oracle_line": "{T}: Effect.",
            "cost_text": "{T}",
            "effect_text": "Effect.",
            "mana_cost": mana_cost_to_json(zero_mana()),
            "tap_source": true,
            "sacrifice_source": false,
            "life_payment": 0,
            "modes": modes,
            "result": bad_result,
        }
    });
    let bad_ability = catalog_ability(
        zero_mana(),
        "{T}",
        flags,
        &[
            ("fixed_mana_outputs", modes),
            ("fixed_mana_result", bad_result),
        ],
        &[],
        vec![bad_handler],
        &[FIXED_MANA_OUTPUT_CAPABILITY, FIXED_MANA_RESULT_CAPABILITY, "untap.step.exert_player"],
        vec![],
        "battlefield",
    );
    let (bad_record, bad_program) = base_ctx("Land", vec![bad_ability]);
    let bad_ctx = LoweringContext::new(&bad_record, &bad_program, 6);
    assert!(lower_activation(&bad_ctx, &bad_program.abilities[0]).is_err());
}

#[test]
fn lowers_saddle_catalog_activation_and_fails_closed() {
    let flags = ActivationFlags {
        tap_source: false,
        sacrifice_source: false,
        mana_ability: false,
        sorcery_speed: true,
    };
    let saddle_ability = catalog_ability(
        zero_mana(),
        "Saddle 3",
        flags,
        &[
            ("builtin_semantic_key", Value::Null),
            ("oracle_line", json!("Saddle 3")),
            (
                "effect_text",
                json!("This permanent becomes saddled until end of turn."),
            ),
            ("saddle_threshold", json!(3)),
        ],
        &[],
        vec![],
        &[super::catalog::SADDLE_CAPABILITY],
        vec![super::selected_costs::saddle::saddle_effect()],
        "battlefield",
    );
    let (record, program) = base_ctx("Creature — Horse Mount", vec![saddle_ability]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
        .unwrap()
        .unwrap()
    else {
        panic!("expected Activated");
    };
    assert_eq!(activation.timing, ActivationTiming::Sorcery);
    assert_eq!(activation.requirements.saddle_threshold, Some(3));
    assert_eq!(activation.result, ActivationResult::Stack);

    // Non-Mount creature is also admissible per CR 702.171a.
    let (non_mount_rec, non_mount_prog) =
        base_ctx("Legendary Creature — Angel Dragon", program.abilities.clone());
    let non_mount_ctx = LoweringContext::new(&non_mount_rec, &non_mount_prog, 6);
    assert!(lower_activation(&non_mount_ctx, &non_mount_prog.abilities[0]).is_ok());

    // Schema v5 fails closed.
    let ctx_v5 = LoweringContext::new(&record, &program, 5);
    assert!(lower_activation(&ctx_v5, &program.abilities[0]).is_err());

    // Wrong effect fails closed.
    let mut bad_effect = program.abilities[0].clone();
    bad_effect.effects = vec![crew_effect()];
    let (bad_rec, bad_prog) = base_ctx("Creature — Horse Mount", vec![bad_effect]);
    let bad_ctx = LoweringContext::new(&bad_rec, &bad_prog, 6);
    assert!(lower_activation(&bad_ctx, &bad_prog.abilities[0]).is_err());
}

#[test]
fn lowers_station_activation_and_fails_closed_on_bad_shapes() {
    let station_choice = json!({
        "another": true,
        "card_type": "creature",
        "count": 1,
        "kind": "station",
        "zone": "battlefield",
    });
    let station_compact = json!({
        "k": "station",
        "n": 1,
        "other": 1,
        "t": "creature",
        "z": "battlefield",
    });
    let station_handler = json!({
        "handler_id": crate::lowering::battles_vehicles::STATION_HANDLER_ID,
        "schema_version": 1,
        "event": "activate",
        "ability": {
            "ability_id": "ab1",
            "line_index": 0,
            "oracle_line": "Tap another untapped creature you control: Effect.",
        },
    });
    let station_effect = json!({
        "op": "station",
        "amount": "$station.power",
        "card": "$source.zone_object",
        "source": "$source",
    });
    let sorcery_flags = ActivationFlags {
        tap_source: false,
        sacrifice_source: false,
        mana_ability: false,
        sorcery_speed: true,
    };
    let ab = catalog_ability(
        zero_mana(),
        "Tap another untapped creature you control",
        sorcery_flags,
        &[("choices", json!([station_choice]))],
        &[("choices", json!([station_compact]))],
        vec![station_handler],
        &[crate::lowering::battles_vehicles::STATION_CAPABILITY],
        vec![station_effect.clone()],
        "battlefield",
    );
    let (record, program) = base_ctx("Artifact — Spacecraft", vec![ab]);
    let ctx_v6 = LoweringContext::new(&record, &program, 6);
    let lowered = lower_activation(&ctx_v6, &program.abilities[0])
        .expect("station activation lowers on v6")
        .expect("Some(Activated)");
    let AbilityKind::Activated { activation } = lowered else {
        panic!("expected Activated");
    };
    assert_eq!(activation.timing, ActivationTiming::Sorcery);
    assert_eq!(activation.access, ActivationAccess::BattlefieldController);
    let cost = lower_object_costs(&ctx_v6, &program.abilities[0])
        .expect("station cost lowers")
        .expect("Some(CostSpec)");
    let ObjectCost::Selected { term } = &cost.objects[0] else {
        panic!("expected ObjectCost::Selected");
    };
    assert_eq!(term.operation, SelectedOperation::Tap);
    assert_eq!(term.access, PayerAccess::ControlledBattlefield);
    assert_eq!(term.source_relation, SourceRelation::Another);
    assert_eq!(term.count, 1);

    let op = crate::lowering::instructions::lower_instruction(&ctx_v6, &station_effect, &[])
        .expect("station op lowers on v6");
    assert_eq!(op, Operation::Station);

    // Schema v5 rejects station activation and station op.
    let ctx_v5 = LoweringContext::new(&record, &program, 5);
    assert!(lower_activation(&ctx_v5, &program.abilities[0]).is_err());
    assert!(crate::lowering::instructions::lower_instruction(&ctx_v5, &station_effect, &[]).is_err());

    // Non-sorcery station fails closed.
    let instant_flags = ActivationFlags {
        sorcery_speed: false,
        ..sorcery_flags
    };
    let instant_ab = catalog_ability(
        zero_mana(),
        "Tap another untapped creature you control",
        instant_flags,
        &[("choices", json!([json!({
            "another": true,
            "card_type": "creature",
            "count": 1,
            "kind": "station",
            "zone": "battlefield",
        })]))],
        &[("choices", json!([json!({
            "k": "station",
            "n": 1,
            "other": 1,
            "t": "creature",
            "z": "battlefield",
        })]))],
        vec![json!({
            "handler_id": crate::lowering::battles_vehicles::STATION_HANDLER_ID,
            "schema_version": 1,
            "event": "activate",
            "ability": {
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": "Tap another untapped creature you control: Effect.",
            },
        })],
        &[crate::lowering::battles_vehicles::STATION_CAPABILITY],
        vec![station_effect.clone()],
        "battlefield",
    );
    let (bad_rec, bad_prog) = base_ctx("Artifact — Spacecraft", vec![instant_ab]);
    let bad_ctx = LoweringContext::new(&bad_rec, &bad_prog, 6);
    assert!(lower_activation(&bad_ctx, &bad_prog.abilities[0]).is_err());

    // another=false fails closed.
    let self_ab = catalog_ability(
        zero_mana(),
        "Tap another untapped creature you control",
        sorcery_flags,
        &[("choices", json!([json!({
            "another": false,
            "card_type": "creature",
            "count": 1,
            "kind": "station",
            "zone": "battlefield",
        })]))],
        &[("choices", json!([json!({
            "k": "station",
            "n": 1,
            "t": "creature",
            "z": "battlefield",
        })]))],
        vec![json!({
            "handler_id": crate::lowering::battles_vehicles::STATION_HANDLER_ID,
            "schema_version": 1,
            "event": "activate",
            "ability": {
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": "Tap another untapped creature you control: Effect.",
            },
        })],
        &[crate::lowering::battles_vehicles::STATION_CAPABILITY],
        vec![station_effect],
        "battlefield",
    );
    let (self_rec, self_prog) = base_ctx("Artifact — Spacecraft", vec![self_ab]);
    let self_ctx = LoweringContext::new(&self_rec, &self_prog, 6);
    assert!(lower_activation(&self_ctx, &self_prog.abilities[0]).is_err());
}

#[test]
fn lowers_v6_combination_mana_shapes_and_rejects_pre_v6() {
    use np_card_program::artifacts::mana_combination::expand_combination_bundles;

    let modes_for = |amount: u32, colors: &[ManaColor], distinct_colors: bool| -> Value {
        let bundles = expand_combination_bundles(amount, colors, distinct_colors)
            .expect("combination bundles should expand");
        Value::Array(
            bundles
                .into_iter()
                .map(|b| {
                    json!({
                        "bundle": {
                            "W": b[0], "U": b[1], "B": b[2], "R": b[3], "G": b[4], "C": b[5]
                        }
                    })
                })
                .collect(),
        )
    };
    let five = ManaColor::ALL[..5].to_vec();
    let tap_flags = ActivationFlags {
        tap_source: true,
        sacrifice_source: false,
        mana_ability: true,
        sorcery_speed: false,
    };
    let sac_flags = ActivationFlags {
        tap_source: true,
        sacrifice_source: true,
        mana_ability: true,
        sorcery_speed: false,
    };

    // 1. Interplanar Beacon: priced tap, distinct 2-of-5 colors, planeswalker restriction.
    let beacon_mana = ManaCost {
        generic: 1,
        colored: [0; 6],
    };
    let beacon_modes = modes_for(2, &five, true);
    let beacon_restr = "mana-restriction-v1|spell.types_any=planeswalker";
    let beacon_handler = json!({
        "handler_id": FIXED,
        "schema_version": 1,
        "event": "activate",
        "ability": {
            "ability_id": "ab1",
            "line_index": 0,
            "oracle_line": "{1}, {T}: Effect.",
            "cost_text": "{1}, {T}",
            "effect_text": "Effect.",
            "mana_cost": mana_cost_to_json(beacon_mana),
            "tap_source": true,
            "sacrifice_source": false,
            "life_payment": 0,
            "modes": beacon_modes,
            "spend_restriction": beacon_restr,
        }
    });
    let beacon_ab = catalog_ability(
        beacon_mana,
        "{1}, {T}",
        tap_flags,
        &[
            ("fixed_mana_outputs", beacon_modes),
            ("mana_spend_restriction", json!(beacon_restr)),
        ],
        &[],
        vec![beacon_handler],
        &[FIXED_MANA_OUTPUT_CAPABILITY, RESTRICTED_MANA_CAPABILITY],
        vec![],
        "battlefield",
    );
    let (beacon_rec, beacon_prog) = base_ctx("Land", vec![beacon_ab]);
    let beacon_v6 = LoweringContext::new(&beacon_rec, &beacon_prog, 6);
    let AbilityKind::Activated { activation: beacon } =
        lower_activation(&beacon_v6, &beacon_prog.abilities[0])
            .unwrap()
            .unwrap()
    else {
        panic!("expected Activated for Interplanar Beacon");
    };
    assert_eq!(beacon.cost.mana.generic, 1);
    assert_eq!(
        beacon.result,
        ActivationResult::Mana(ManaOutput::Combination {
            amount: 2,
            domain: ManaColorDomain::FixedColors(five.clone()),
            distinct_colors: true,
        })
    );
    assert_eq!(
        beacon.spend_restriction,
        Some(ManaSpendRestriction::SpellTypesAny(vec![
            CardType::Planeswalker
        ]))
    );
    let beacon_v5 = LoweringContext::new(&beacon_rec, &beacon_prog, 5);
    assert!(lower_activation(&beacon_v5, &beacon_prog.abilities[0]).is_err());

    // 2. Terrarion / Guild Globe: priced tap + sacrifice_source, 2-of-5 (repeat and distinct).
    for (distinct_colors, name) in [(false, "Terrarion"), (true, "Guild Globe")] {
        let sac_mana = ManaCost {
            generic: 2,
            colored: [0; 6],
        };
        let sac_modes = modes_for(2, &five, distinct_colors);
        let sac_handler = json!({
            "handler_id": FIXED,
            "schema_version": 1,
            "event": "activate",
            "ability": {
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": "{2}, {T}, Sacrifice this artifact: Effect.",
                "cost_text": "{2}, {T}, Sacrifice this artifact",
                "effect_text": "Effect.",
                "mana_cost": mana_cost_to_json(sac_mana),
                "tap_source": true,
                "sacrifice_source": true,
                "life_payment": 0,
                "modes": sac_modes,
            }
        });
        let sac_ab = catalog_ability(
            sac_mana,
            "{2}, {T}, Sacrifice this artifact",
            sac_flags,
            &[("fixed_mana_outputs", sac_modes)],
            &[],
            vec![sac_handler],
            &[FIXED_MANA_OUTPUT_CAPABILITY],
            vec![],
            "battlefield",
        );
        let (rec, prog) = base_ctx("Artifact", vec![sac_ab]);
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let AbilityKind::Activated { activation } =
            lower_activation(&ctx_v6, &prog.abilities[0])
                .unwrap()
                .unwrap()
        else {
            panic!("expected Activated for {name}");
        };
        assert!(activation.is_tap_sacrifice_mana());
        assert_eq!(
            activation.result,
            ActivationResult::Mana(ManaOutput::Combination {
                amount: 2,
                domain: ManaColorDomain::FixedColors(five.clone()),
                distinct_colors,
            })
        );
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        assert!(lower_activation(&ctx_v5, &prog.abilities[0]).is_err());
    }

    // 3. Conversion Apparatus: tap + pay {E}{E}{E}, 3-of-5 combination.
    let conv_modes = modes_for(3, &five, false);
    let conv_handler = json!({
        "handler_id": FIXED,
        "schema_version": 1,
        "event": "activate",
        "ability": {
            "ability_id": "ab1",
            "line_index": 0,
            "oracle_line": "{T}, Pay {E}{E}{E}: Effect.",
            "cost_text": "{T}, Pay {E}{E}{E}",
            "effect_text": "Effect.",
            "mana_cost": mana_cost_to_json(zero_mana()),
            "tap_source": true,
            "sacrifice_source": false,
            "life_payment": 0,
            "energy_payment": 3,
            "modes": conv_modes,
        }
    });
    let conv_ab = catalog_ability(
        zero_mana(),
        "{T}, Pay {E}{E}{E}",
        tap_flags,
        &[
            ("fixed_mana_outputs", conv_modes),
            ("energy_payment", json!(3)),
        ],
        &[("energy_payment", json!(3))],
        vec![conv_handler],
        &[
            FIXED_MANA_OUTPUT_CAPABILITY,
            "activation.energy.fixed_payment",
        ],
        vec![],
        "battlefield",
    );
    let (conv_rec, conv_prog) = base_ctx("Artifact", vec![conv_ab]);
    let conv_v6 = LoweringContext::new(&conv_rec, &conv_prog, 6);
    let AbilityKind::Activated { activation: conv } =
        lower_activation(&conv_v6, &conv_prog.abilities[0])
            .unwrap()
            .unwrap()
    else {
        panic!("expected Activated for Conversion Apparatus");
    };
    assert_eq!(conv.cost.energy_payment, 3);
    assert_eq!(
        conv.result,
        ActivationResult::Mana(ManaOutput::Combination {
            amount: 3,
            domain: ManaColorDomain::FixedColors(five.clone()),
            distinct_colors: false,
        })
    );
    let conv_v5 = LoweringContext::new(&conv_rec, &conv_prog, 5);
    assert!(lower_activation(&conv_v5, &conv_prog.abilities[0]).is_err());

    // 4. Goblin Clearcutter / Orcish Lumberjack: selected-cost sacrifice Forest, 3-of-{R,G}.
    let rg = vec![ManaColor::Red, ManaColor::Green];
    let forest_choice = json!({
        "another": false,
        "card_type": null,
        "count": 1,
        "kind": "sacrifice_one",
        "predicate": {
            "colors_all": [],
            "colors_any": [],
            "controller": "$actor",
            "exclude_ref": null,
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": true,
            "owner": null,
            "subtypes_all": ["forest"],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": [],
            "types_any": [],
            "zones": ["battlefield"],
        },
        "zone": "battlefield",
    });
    let compact_forest = expected_compact_choice(forest_choice.as_object().unwrap());
    let rg_modes = modes_for(3, &rg, false);
    let rg_handler = json!({
        "handler_id": super::mana::SELECTED_COST_V3,
        "schema_version": 3,
        "event": "activate",
        "ability": {
            "ability_id": "ab1",
            "line_index": 0,
            "oracle_line": "{T}, Sacrifice a Forest: Effect.",
            "cost_text": "{T}, Sacrifice a Forest",
            "effect_text": "Effect.",
            "mana_cost": mana_cost_to_json(zero_mana()),
            "tap_source": true,
            "sacrifice_source": false,
            "life_payment": 0,
            "choices": [forest_choice],
            "modes": rg_modes,
        }
    });
    let rg_ab = catalog_ability(
        zero_mana(),
        "{T}, Sacrifice a Forest",
        tap_flags,
        &[
            ("fixed_mana_outputs", rg_modes),
            ("choices", json!([forest_choice])),
        ],
        &[("choices", json!([compact_forest]))],
        vec![rg_handler],
        &[
            FIXED_MANA_OUTPUT_CAPABILITY,
            SELECTED_ZONE_CHANGE_CAPABILITY,
        ],
        vec![],
        "battlefield",
    );
    let (rg_rec, rg_prog) = base_ctx("Creature", vec![rg_ab]);
    let rg_v6 = LoweringContext::new(&rg_rec, &rg_prog, 6);
    let AbilityKind::Activated { activation: rg_act } =
        lower_activation(&rg_v6, &rg_prog.abilities[0])
            .unwrap()
            .unwrap()
    else {
        panic!("expected Activated for Goblin Clearcutter");
    };
    assert_eq!(
        rg_act.result,
        ActivationResult::Mana(ManaOutput::Combination {
            amount: 3,
            domain: ManaColorDomain::FixedColors(rg),
            distinct_colors: false,
        })
    );
    let rg_v5 = LoweringContext::new(&rg_rec, &rg_prog, 5);
    assert!(lower_activation(&rg_v5, &rg_prog.abilities[0]).is_err());

    // 5. Relic of Sauron: tap-only 2-of-{U,B,R} combination.
    let ubr = vec![ManaColor::Blue, ManaColor::Black, ManaColor::Red];
    let ubr_modes = modes_for(2, &ubr, false);
    let ubr_handler = json!({
        "handler_id": FIXED,
        "schema_version": 1,
        "event": "activate",
        "ability": {
            "ability_id": "ab1",
            "line_index": 0,
            "oracle_line": "{T}: Effect.",
            "cost_text": "{T}",
            "effect_text": "Effect.",
            "mana_cost": mana_cost_to_json(zero_mana()),
            "tap_source": true,
            "sacrifice_source": false,
            "life_payment": 0,
            "modes": ubr_modes,
        }
    });
    let ubr_ab = catalog_ability(
        zero_mana(),
        "{T}",
        tap_flags,
        &[("fixed_mana_outputs", ubr_modes)],
        &[],
        vec![ubr_handler],
        &[FIXED_MANA_OUTPUT_CAPABILITY],
        vec![],
        "battlefield",
    );
    let (ubr_rec, ubr_prog) = base_ctx("Artifact", vec![ubr_ab]);
    let ubr_v6 = LoweringContext::new(&ubr_rec, &ubr_prog, 6);
    let AbilityKind::Activated { activation: ubr_act } =
        lower_activation(&ubr_v6, &ubr_prog.abilities[0])
            .unwrap()
            .unwrap()
    else {
        panic!("expected Activated for Relic of Sauron");
    };
    assert_eq!(
        ubr_act.result,
        ActivationResult::Mana(ManaOutput::Combination {
            amount: 2,
            domain: ManaColorDomain::FixedColors(ubr),
            distinct_colors: false,
        })
    );
    let ubr_v5 = LoweringContext::new(&ubr_rec, &ubr_prog, 5);
    assert!(lower_activation(&ubr_v5, &ubr_prog.abilities[0]).is_err());

    // 6. Flamebraider / Smokebraider: tap-only 2-of-5 with elemental spell/ability restriction.
    let elem_modes = modes_for(2, &five, false);
    let elem_restr = "mana-restriction-v1|ability.subtypes_any=elemental|spell.subtypes_any=elemental";
    let elem_handler = json!({
        "handler_id": FIXED,
        "schema_version": 1,
        "event": "activate",
        "ability": {
            "ability_id": "ab1",
            "line_index": 0,
            "oracle_line": "{T}: Effect.",
            "cost_text": "{T}",
            "effect_text": "Effect.",
            "mana_cost": mana_cost_to_json(zero_mana()),
            "tap_source": true,
            "sacrifice_source": false,
            "life_payment": 0,
            "modes": elem_modes,
            "spend_restriction": elem_restr,
        }
    });
    let elem_ab = catalog_ability(
        zero_mana(),
        "{T}",
        tap_flags,
        &[
            ("fixed_mana_outputs", elem_modes),
            ("mana_spend_restriction", json!(elem_restr)),
        ],
        &[],
        vec![elem_handler],
        &[FIXED_MANA_OUTPUT_CAPABILITY, RESTRICTED_MANA_CAPABILITY],
        vec![],
        "battlefield",
    );
    let (elem_rec, elem_prog) = base_ctx("Creature", vec![elem_ab]);
    let elem_v6 = LoweringContext::new(&elem_rec, &elem_prog, 6);
    let AbilityKind::Activated { activation: elem_act } =
        lower_activation(&elem_v6, &elem_prog.abilities[0])
            .unwrap()
            .unwrap()
    else {
        panic!("expected Activated for Flamebraider");
    };
    assert_eq!(
        elem_act.spend_restriction,
        Some(ManaSpendRestriction::AnyOf(vec![
            ManaSpendRestriction::AbilitySubtypesAny(vec!["elemental".to_string()]),
            ManaSpendRestriction::SpellSubtypesAny(vec!["elemental".to_string()]),
        ]))
    );
    let elem_v5 = LoweringContext::new(&elem_rec, &elem_prog, 5);
    assert!(lower_activation(&elem_v5, &elem_prog.abilities[0]).is_err());
}
