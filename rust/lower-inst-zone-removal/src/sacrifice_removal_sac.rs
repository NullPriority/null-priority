//! Wave 7M closed lowering handlers and fail-closed gap guards for optional source
//! sacrifice, kicked conditional branches, and sacrifice/APNAP gap guards.
//!
//! Zero `todo!`, zero `unimplemented!`, zero silent no-ops, zero card-name dispatch.

use serde_json::{Map, Value};

use np_card_program::artifacts::TokenDefinition;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{
    Operation, OptionalPaymentCost, RecipientRef,
};
use np_card_program::artifacts::instruction_path::{EffectCondition, InstructionBranch};

use np_lowering_input::context::{
    LoweringContext, LoweringResult, as_u16, err, is_spell_source,
    require_allowed_keys_in_op as require_allowed_keys,
    require_exact_keys_for_op as require_exact_keys, str_field,
};

use crate::destruction_removal_sac::{
    is_source_binding, req_str,
};

/// Closed lowerer for optional source-sacrifice payments into
/// `Operation::OfferOptionalPayment { cost: OptionalPaymentCost::SacrificeSource, .. }`.
///
/// Accepts `op` values `"offer_optional_payment"` and `"offer_optional_mana_payment"`
/// when `payment.kind` is `"source_sacrifice"` or `"sacrifice_source"`.
pub fn lower_offer_optional_source_sacrifice<Alt, Src>(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    lower_instruction_with_derivatives: crate::LowerInstructionWithDerivativesFn<'_>,
    sacrifice_opt_hooks: &crate::sacrifice_sacrifice_opt::SacrificeOptHooks<'_, Alt, Src>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "offer_optional_payment source_sacrifice requires schema_version >= 6",
        ));
    }
    if str_field(map, "op") == Some("offer_optional_mana_payment") && map.contains_key("source") {
        return match crate::sacrifice_sacrifice_opt::lower_source_sacrifice_optional_payment(
            ctx.schema_version,
            map,
            targets,
            sacrifice_opt_hooks,
        )? {
            crate::sacrifice_sacrifice_opt::SourceSacrificeOutcome::Lowered(op) => Ok(op),
            crate::sacrifice_sacrifice_opt::SourceSacrificeOutcome::NeedsRuntimeVariant(spec) => {
                Err(err(spec.missing_variant_diagnostic()))
            }
        };
    }
    require_allowed_keys(
        map,
        &[
            "op",
            "player",
            "payment",
            "effects",
            "then_body",
            "else_body",
            "declined_effects",
            "schema_version",
        ],
        "offer_optional_payment",
    )?;
    if let Some(op) = str_field(map, "op") {
        if !matches!(op, "offer_optional_payment" | "offer_optional_mana_payment") {
            return Err(err(format!(
                "offer_optional_source_sacrifice received unexpected op `{op}`"
            )));
        }
    }
    if let Some(ver) = map.get("schema_version") {
        if as_u16(ver).is_none() {
            return Err(err("offer_optional_payment has invalid schema_version"));
        }
    }

    let payer = match req_str(map, "player", "offer_optional_payment")? {
        "$controller" => RecipientRef::Controller,
        "$target.0" => {
            if !matches!(
                targets.first(),
                Some(TargetRequirement::Player | TargetRequirement::OpponentPlayer)
            ) {
                return Err(err(
                    "offer_optional_payment `$target.0` payer requires a declared player target",
                ));
            }
            RecipientRef::AnnouncedTarget { slot: 0 }
        }
        other => {
            return Err(err(format!(
                "offer_optional_payment source_sacrifice has unsupported payer `{other}`"
            )));
        }
    };

    let payment = map
        .get("payment")
        .and_then(Value::as_object)
        .ok_or_else(|| err("offer_optional_payment requires object field `payment`"))?;
    require_allowed_keys(
        payment,
        &[
            "kind",
            "amount",
            "predicate",
            "requirements",
            "schema_version",
            "source_ref",
        ],
        "offer_optional_payment.payment",
    )?;
    let kind = req_str(payment, "kind", "offer_optional_payment.payment")?;
    if !matches!(kind, "source_sacrifice" | "sacrifice_source") {
        return Err(err(format!(
            "offer_optional_payment has unsupported payment kind `{kind}` for source sacrifice lowerer"
        )));
    }
    if let Some(amt) = payment.get("amount") {
        if as_u16(amt) != Some(1) {
            return Err(err(
                "offer_optional_payment source_sacrifice `amount` must be 1",
            ));
        }
    }
    if let Some(pred) = payment.get("predicate") {
        if !pred.is_null() {
            return Err(err(
                "offer_optional_payment source_sacrifice `predicate` must be null",
            ));
        }
    }
    if let Some(reqs) = payment.get("requirements") {
        if !reqs.is_null() {
            return Err(err(
                "offer_optional_payment source_sacrifice `requirements` must be null",
            ));
        }
    }
    if let Some(src) = payment.get("source_ref") {
        let raw = src.as_str().ok_or_else(|| {
            err("offer_optional_payment source_sacrifice `source_ref` must be a string")
        })?;
        if !is_source_binding(raw) {
            return Err(err(
                "offer_optional_payment source_sacrifice `source_ref` must be `$source` or `$source.zone_object`",
            ));
        }
    }

    let then_items = match (map.get("effects"), map.get("then_body")) {
        (Some(v), None) | (None, Some(v)) => v
            .as_array()
            .ok_or_else(|| err("offer_optional_payment `effects` must be an array"))?,
        _ => {
            return Err(err(
                "offer_optional_payment requires exactly one of `effects` or `then_body`",
            ));
        }
    };
    if then_items.is_empty() {
        return Err(err(
            "offer_optional_payment requires a non-empty `effects` body",
        ));
    }

    let mut then_body = Vec::with_capacity(then_items.len());
    for (idx, child) in then_items.iter().enumerate() {
        let child_ctx = ctx.with_instruction_child(InstructionBranch::Then, idx);
        then_body.push(lower_instruction_with_derivatives(
            &child_ctx,
            child,
            targets,
            derivatives,
        )?);
    }

    let else_items = match (map.get("else_body"), map.get("declined_effects")) {
        (Some(v), None) | (None, Some(v)) => Some(
            v.as_array()
                .ok_or_else(|| err("offer_optional_payment `else_body` must be an array"))?,
        ),
        (None, None) => None,
        (Some(_), Some(_)) => {
            return Err(err(
                "offer_optional_payment accepts at most one of `else_body` or `declined_effects`",
            ));
        }
    };
    let mut else_body = Vec::new();
    if let Some(items) = else_items {
        else_body.reserve(items.len());
        for (idx, child) in items.iter().enumerate() {
            let child_ctx = ctx.with_instruction_child(InstructionBranch::Else, idx);
            else_body.push(lower_instruction_with_derivatives(
                &child_ctx,
                child,
                targets,
                derivatives,
            )?);
        }
    }

    Ok(Operation::OfferOptionalPayment {
        payer,
        cost: OptionalPaymentCost::SacrificeSource,
        mandatory: false,
        then_body,
        else_body,
    })
}

/// Closed lowerer for `kicked_cast` v1 conditional branches on resolving spells
/// with a declared kicker cost at `schema_version >= 6`.
///
/// Unlike legacy V4/V5 lowering, `effects/admission.rs` admits any non-empty
/// `then_body` on `EffectCondition::PaidKicker` at `schema_version >= 6` without
/// requiring a preceding `bounce` on `$target.0`.
pub fn lower_kicked_branch_general(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    lower_spell_cost: crate::LowerSpellCostFn<'_>,
    lower_instruction_with_derivatives: crate::LowerInstructionWithDerivativesFn<'_>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "general kicked branch without preceding bounce requires schema_version >= 6",
        ));
    }
    require_exact_keys(map, &["op", "condition", "effects"], "conditional_branch")?;
    let cond = map["condition"]
        .as_object()
        .ok_or_else(|| err("conditional_branch `condition` must be an object"))?;
    if str_field(cond, "kind") != Some("kicked_cast") || as_u16(&cond["schema_version"]) != Some(1)
    {
        return Err(err("only kicked_cast condition v1 is supported"));
    }
    let ability = ctx
        .current_ability
        .ok_or_else(|| err("kicked branch requires an active ability context"))?;
    if !is_spell_source(ctx) {
        return Err(err("kicked branch requires a resolving spell"));
    }
    let has_kicker =
        lower_spell_cost(ctx, ability)?.is_some_and(|cost| cost.kicker.is_some());
    if !has_kicker {
        return Err(err("kicked branch references an undeclared kicker payment"));
    }
    let children = map["effects"]
        .as_array()
        .ok_or_else(|| err("kicked branch `effects` must be an array"))?;
    if children.is_empty() {
        return Err(err("kicked branch requires at least one child instruction"));
    }

    let mut then_body = Vec::with_capacity(children.len());
    for (idx, child) in children.iter().enumerate() {
        let child_ctx = ctx.with_instruction_child(InstructionBranch::Then, idx);
        then_body.push(lower_instruction_with_derivatives(
            &child_ctx,
            child,
            targets,
            derivatives,
        )?);
    }

    Ok(Operation::Conditional {
        condition: EffectCondition::PaidKicker,
        then_body,
        else_body: Vec::new(),
    })
}

pub fn lower_apnap_any_number_sacrifice_guard(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("any_number_sacrifice_result") {
        return Err(err(
            "choose_cards_apnap `any_number_sacrifice_result` is unsupported: ApnapSelection lacks committed-sacrifice count binding and followup",
        ));
    }
    Err(err(
        "lower_apnap_any_number_sacrifice_guard called without `any_number_sacrifice_result`",
    ))
}

pub fn lower_apnap_greatest_power_sacrifice_guard(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("greatest_power_sacrifice") {
        return Err(err(
            "choose_cards_apnap `greatest_power_sacrifice` is unsupported: ApnapSelection lacks greatest-power / greatest-mana-value sacrifice policy",
        ));
    }
    Err(err(
        "lower_apnap_greatest_power_sacrifice_guard called without `greatest_power_sacrifice`",
    ))
}

pub fn lower_ward_v3_sacrifice_scope_guard(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "unsupported ward v3 sacrifice scope: static ward cost is outside effect Operation lowering",
    ))
}

pub fn lower_apnap_target_sacrifice_toughness_life_guard(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("target_sacrifice_toughness_life") {
        return Err(err(
            "choose_cards_apnap `target_sacrifice_toughness_life` is unsupported: ApnapSelection lacks sacrifice-toughness life-gain followup",
        ));
    }
    Err(err(
        "lower_apnap_target_sacrifice_toughness_life_guard called without `target_sacrifice_toughness_life`",
    ))
}

pub fn lower_etb_opponent_sacrifice_unless_pay_guard(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "unsupported effect instruction opcode `etb_opponent_sacrifice_unless_pay`: no native Opponents sacrifice-unless-pay Operation",
    ))
}

pub fn lower_zone_change_sacrifice_price_guard(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "Native zone-change sacrifice price requires a closed v1 descriptor (cost schema gap, not effect Operation)",
    ))
}

pub fn lower_upkeep_destroy_least_power_self_sac_guard(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use serde_json::json;
    use np_card_program::artifacts::instruction::PublicObjectChoice;
    let node = json!({"op":"upkeep_destroy_least_power_self_sac","upkeep_destroy_least_power_self_sac_version":1,
        "upkeep_destroy_least_power_self_sac":{"controller":"$controller","regeneration_prohibited":true,
            "tie_breaker":"controller_choice","untargeted":true}});
    if ctx.schema_version != 6 || !targets.is_empty() || ctx.has_instruction_children()
        || ctx.current_mode.is_some() || ctx.current_instruction_index != Some(0)
        || node.as_object() != Some(map)
        || !ctx.current_ability.is_some_and(|ability|
            ability.event == "step.begin" && ability.active_zone == "battlefield"
                && ability.target_schema.is_none() && ability.effects.as_slice() == std::slice::from_ref(&node)
                && ability.event_condition.as_ref() == Some(&json!({"all":[
                    {"field":"step","op":"eq","value":"upkeep"},
                    {"field":"player","op":"eq","value":"$source.controller"}
                ]})))
        || !["permanent.destroy.effect","permanent.destroy.fixed_set",
            "permanent.destroy.regeneration_prohibition","trigger.effect.fixed_event",
            "trigger.placement.apnap","zone.change.destination_replacement"]
            .into_iter().all(|cap| ctx.has_capability(cap))
    {
        return Err(err("least-power destruction requires the exact untargeted controller upkeep"));
    }
    Ok(Operation::ChoosePublicObject { choice: PublicObjectChoice::LeastPowerDestroy })
}

pub fn lower_apnap_keep_three_then_sacrifice_guard(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("keep_three_then_sacrifice") {
        return Err(err(
            "choose_cards_apnap `keep_three_then_sacrifice` is unsupported: ApnapSelection lacks keep-three-then-sacrifice mode",
        ));
    }
    Err(err(
        "lower_apnap_keep_three_then_sacrifice_guard called without `keep_three_then_sacrifice`",
    ))
}

pub fn lower_optional_payment_affected_sacrifice_alt_guard(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("affected_player_sacrifice_alternative") {
        return Err(err(
            "offer_optional_payment `affected_player_sacrifice_alternative` is unsupported: OfferOptionalPayment::validate() requires non-empty then_body",
        ));
    }
    Err(err(
        "lower_optional_payment_affected_sacrifice_alt_guard called without `affected_player_sacrifice_alternative`",
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    fn test_sac_opt_hooks() -> crate::sacrifice_sacrifice_opt::SacrificeOptHooks<'static, Value, Value> {
        crate::sacrifice_sacrifice_opt::SacrificeOptHooks {
            expect_exact_keys: &|m, exp, lbl| {
                if m.len() != exp.len() || !exp.iter().all(|k| m.contains_key(*k)) {
                    return Err(err(format!("{lbl} requires exact keys {exp:?}, got {:?}", m.keys().collect::<Vec<_>>())));
                }
                Ok(())
            },
            expect_obj: &|v, lbl| v.as_object().ok_or_else(|| err(format!("{lbl} must be a JSON object"))),
            require_controller_and_source: &|p, s, lbl| {
                if p != "$controller" { return Err(err(format!("{lbl} requires player `$controller`, got `{p}`"))); }
                if s != "$source.zone_object" { return Err(err(format!("{lbl} requires source `$source.zone_object`, got `{s}`"))); }
                Ok(())
            },
            validate_predicate_envelope: &|_, _| Ok(()),
            parse_alternative_mana_price: &|_, m| Ok(Value::Object(m.clone())),
            parse_source_attachment_optional_mana: &|_, m| Ok(Value::Object(m.clone())),
            parse_mana_unless_sacrifice_source: &|_, m| {
                let reqs = m["payment"]["requirements"].as_object().ok_or_else(|| err("missing requirements"))?;
                let generic = reqs["GENERIC"].as_u64().unwrap() as u16;
                let mut colored = [0u16; 6];
                for (i, k) in np_lower_inst_helpers::COLOR_KEYS.iter().enumerate() {
                    colored[i] = reqs[*k].as_u64().unwrap() as u16;
                }
                Ok(Operation::OfferOptionalManaPayment {
                    payer: np_card_program::artifacts::instruction::RecipientRef::Controller,
                    price: np_card_program::artifacts::ManaCost { generic, colored },
                    then_body: Vec::new(),
                    else_body: vec![Operation::SacrificeSource],
                })
            },
        }
    }
    fn lower_offer_optional_source_sacrifice(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        super::lower_offer_optional_source_sacrifice(
            ctx, map, targets, derivatives,
            &|_, eff, _, _| {
                if eff.get("op").and_then(Value::as_str) == Some("draw") {
                    Ok(Operation::Draw { amount: 1 })
                } else {
                    Err(err("unsupported child op in unit test"))
                }
            },
            &test_sac_opt_hooks(),
        )
    }
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx_data(
        event: &str,
        zone: &str,
        caps: Vec<&str>,
        cost_schema: Option<Value>,
        effects: Vec<Value>,
    ) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-1:{event}:front:n1"),
            ability_id: format!("card-1:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            cost_schema,
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Sorcery"
            } else {
                "Creature"
            }
            .to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-1".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("test JSON must be an object")
    }

    #[test]
    fn offer_optional_source_sacrifice_accepts_and_rejects_bad_amount() {
        let (rec, prog) =
            make_ctx_data("combat_damage.player", "battlefield", vec![], None, vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut deriv = Vec::new();

        let good = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 2,
            "payment": {
                "kind": "source_sacrifice",
                "amount": 1,
                "predicate": null,
                "requirements": null,
                "schema_version": 7,
                "source_ref": "$source.zone_object"
            },
            "effects": [{"op": "draw", "player": "$controller", "count": 1, "private": true}]
        });
        let op =
            lower_offer_optional_source_sacrifice(&ctx, as_map(&good), &[], &mut deriv).unwrap();
        assert!(matches!(
            op,
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::SacrificeSource,
                ..
            }
        ));

        // Adjacent reject: amount != 1
        let bad_amt = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "payment": {"kind": "source_sacrifice", "amount": 2, "source_ref": "$source.zone_object"},
            "effects": [{"op": "draw", "player": "$controller", "count": 1, "private": true}]
        });
        assert!(
            lower_offer_optional_source_sacrifice(&ctx, as_map(&bad_amt), &[], &mut deriv).is_err()
        );
    }

    #[test]
    fn kicked_branch_general_rejects_without_declared_kicker() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], None, vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut deriv = Vec::new();

        let branch = json!({
            "op": "conditional_branch",
            "condition": {"kind": "kicked_cast", "schema_version": 1},
            "effects": [{"op": "draw", "player": "$controller", "count": 1, "private": true}]
        });
        assert!(
            lower_kicked_branch_general(
                &ctx,
                as_map(&branch),
                &[],
                &mut deriv,
                &|_, _| Ok(None),
                &|_, _, _, _| Err(err("lower_instruction_with_derivatives hook omitted in unit test")),
            )
            .is_err()
        );
    }

    #[test]
    fn offer_optional_mana_payment_with_source_delegates_to_w8_sacrifice_opt() {
        let (rec, prog) = make_ctx_data("upkeep", "battlefield", vec![], None, vec![]);
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut deriv = Vec::new();

        // Standard 5-key mana-payment-unless-sacrifice-source (55 corpus nodes)
        let phantasmal = json!({
            "op": "offer_optional_mana_payment",
            "payment": {
                "amount": 1,
                "kind": "mana",
                "predicate": null,
                "requirements": { "B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 1, "W": 0 },
                "schema_version": 2
            },
            "player": "$controller",
            "schema_version": 3,
            "source": "$source.zone_object"
        });
        let op =
            lower_offer_optional_source_sacrifice(&ctx_v6, as_map(&phantasmal), &[], &mut deriv)
                .unwrap();
        assert_eq!(
            op,
            Operation::OfferOptionalManaPayment {
                payer: RecipientRef::Controller,
                price: np_card_program::artifacts::ManaCost {
                    generic: 0,
                    colored: [0, 1, 0, 0, 0, 0],
                },
                then_body: Vec::new(),
                else_body: vec![Operation::SacrificeSource],
            }
        );

        // Schema-v6 gate
        assert!(
            lower_offer_optional_source_sacrifice(&ctx_v5, as_map(&phantasmal), &[], &mut deriv)
                .is_err()
        );

        // Energy upkeep variant now delegates to W8 and lowers losslessly to PayEnergy
        let energy = json!({
            "energy_cost": 1,
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 63,
            "source": "$source.zone_object"
        });
        let energy_op =
            lower_offer_optional_source_sacrifice(&ctx_v6, as_map(&energy), &[], &mut deriv)
                .unwrap();
        assert_eq!(
            energy_op,
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::PayEnergy { amount: 1 },
                then_body: Vec::new(),
                else_body: vec![Operation::SacrificeSource],
                mandatory: false,
            }
        );
    }

}

/// Affected player makes one optional sacrifice offer; decline resolves the authored fallback.
pub fn lower_affected_sacrifice_alternative(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use serde_json::json;
    use np_card_program::artifacts::{CardType, ObjectPredicate, RecipientRef};
    use np_card_program::artifacts::instruction::OptionalPaymentCost;
    use np_game_types::object::Zone;
    let rejected = || err("scheduled sacrifice alternative needs its exact payer, branch, and price");
    let ability = ctx.current_ability.ok_or_else(rejected)?;
    let upkeep = serde_json::json!({"all":[
        {"field":"step","op":"eq","value":"upkeep"},
        {"field":"player","op":"ne","value":"$source.controller"}
    ]});
    let end = serde_json::json!({"all":[
        {"field":"player","op":"eq","value":"$source.controller"},
        {"field":"step","op":"eq","value":"end_step"}
    ]});
    let (version, price_version, payer, payer_ref, token, types, excluded, wire_fallback, fallback) =
        if targets.is_empty() && ability.event_condition.as_ref() == Some(&upkeep) {
            (1, 2, "$context.player", RecipientRef::ContextPlayer, None,
                vec![CardType::Creature], vec![],
                json!({"amount":2,"op":"damage","source":"$source","target":"$context.player"}),
                Operation::DamageTo { amount:2, recipient:RecipientRef::ContextPlayer })
        } else if targets == [TargetRequirement::OpponentPlayer] && ability.event_condition.as_ref() == Some(&end) {
            (2, 12, "$target.0", RecipientRef::AnnouncedTarget { slot:0 }, Some(false),
                vec![], vec![CardType::Land],
                json!({"count":2,"op":"draw","player":"$controller","private":true}),
                Operation::Draw { amount:2 })
        } else {
            return Err(rejected());
        };
    let expected = json!({"op":"offer_optional_mana_payment","player":payer,"schema_version":2,
        "affected_player_sacrifice_alternative":version,"effects":[],"declined_effects":[wire_fallback],
        "payment":{"amount":version,"kind":"sacrifice","requirements":null,"schema_version":price_version,
            "predicate":{"colors_all":[],"colors_any":[],"controller":payer,"exclude_ref":null,
                "excluded_types":if version == 1 { vec![] } else { vec!["land"] },
                "include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,
                "subtypes_all":[],"supertypes_all":[],"tapped":null,"token":token,
                "types_all":if version == 1 { vec!["creature"] } else { vec![] },
                "types_any":[],"zones":["battlefield"]}}});
    if ctx.schema_version != 6 || ability.event != "step.begin" || ability.active_zone != "battlefield"
        || ctx.current_instruction_index != Some(0) || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || expected.as_object() != Some(map) || ability.effects.as_slice() != std::slice::from_ref(&expected)
        || !["choice.affected_player.fixed_sacrifice","effect.choice.affected_player_sacrifice_alternative",
            "effect.choice.optional_fixed_mana_payment","trigger.effect.fixed_event","trigger.placement.apnap",
            "zone.change.destination_replacement"].into_iter().all(|cap| ctx.has_capability(cap))
    {
        return Err(rejected());
    }
    Ok(Operation::OfferOptionalPayment {
        payer:payer_ref, cost:OptionalPaymentCost::Sacrifice { amount:version,
            predicate:ObjectPredicate { zones:vec![Zone::Battlefield], types_all:types,
                types_none:excluded, token, ..Default::default() },
        },
        mandatory:false, then_body:vec![], else_body:vec![fallback],
    })
}
