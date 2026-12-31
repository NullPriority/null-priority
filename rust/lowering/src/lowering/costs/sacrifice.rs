//! Paid-sacrifice creature damage lowering and cost validation helpers.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::cost::CostSlotId;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{
    LoweringContext, LoweringResult, err, is_spell_source, req_field,
    require_exact_instruction_fields as require_exact_keys, str_field,
};
use crate::lowering::input::AbilityIR;
use crate::lowering::quantities::lower_amount_with_bindings;

fn require_ability<'a>(ctx: &LoweringContext<'a>) -> LoweringResult<&'a AbilityIR> {
    ctx.current_ability
        .ok_or_else(|| err("instruction lacks its checked source ability"))
}

fn req_str<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a str> {
    str_field(map, key).ok_or_else(|| err(format!("field `{key}` must be a string")))
}


fn as_positive_u32(value: &Value) -> Option<u32> {
    value
        .as_i64()
        .filter(|&v| v > 0)
        .and_then(|v| u32::try_from(v).ok())
}


fn is_single_str_array(val: &Value, expected: &str) -> bool {
    val.as_array()
        .is_some_and(|a| a.len() == 1 && a[0].as_str() == Some(expected))
}


/// Validates that the resolving spell declares exactly one battlefield creature sacrifice cost,
/// accepting either `cost_schema.objects` (legacy shape) or `cost_schema.additional_costs`
/// (`Fling` shape, dist=4 solo=4).
pub(crate) fn require_single_creature_sacrifice_cost_w7(
    ctx: &LoweringContext<'_>,
) -> LoweringResult<()> {
    let ability = require_ability(ctx)?;
    let Some(costs) = ability.cost_schema.as_ref().and_then(Value::as_object) else {
        return Err(err(
            "paid damage requires its one declared creature sacrifice cost",
        ));
    };
    if let Some(objs) = costs.get("objects").and_then(Value::as_array) {
        if objs.len() == 1
            && objs[0].as_object().and_then(|o| str_field(o, "kind")) == Some("sacrifice")
        {
            return Ok(());
        }
    }
    if let Some(add_costs) = costs.get("additional_costs").and_then(Value::as_array) {
        if add_costs.len() == 1 {
            if let Some(entry) = add_costs[0].as_object() {
                let kind_ok = str_field(entry, "kind") == Some("sacrifice");
                let count_ok = as_positive_u32(&entry["count"]) == Some(1);
                let pred = entry.get("predicate").and_then(Value::as_object);
                let pred_ok = pred.is_some_and(|p| {
                    let zone_ok = p
                        .get("zones")
                        .is_some_and(|z| is_single_str_array(z, "battlefield"));
                    let creature_ok = p
                        .get("types_any")
                        .is_some_and(|t| is_single_str_array(t, "creature"))
                        || p.get("types_all")
                            .is_some_and(|t| is_single_str_array(t, "creature"));
                    zone_ok && creature_ok
                });
                if kind_ok && count_ok && pred_ok {
                    return Ok(());
                }
            }
        }
    }
    Err(err(
        "paid damage requires its one declared creature sacrifice cost",
    ))
}

/// Lowers `op: "damage"` with `amount.origin: "paid_sacrifice_creature_stat"` into
/// [`Operation::DamageAmount`] binding `CostSlotId(0)` (`Fling`, dist=4 solo=4).
pub(crate) fn lower_paid_damage_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 || !is_spell_source(ctx) {
        return Err(err("paid sacrifice damage requires a V3+ resolving spell"));
    }
    require_exact_keys(map, &["op", "source", "target", "amount"])?;
    if req_str(map, "op")? != "damage" || req_str(map, "source")? != "$source" {
        return Err(err(
            "paid damage requires `op: damage` and `source: $source`",
        ));
    }
    if req_str(map, "target")? != "$target.0" || targets.len() != 1 {
        return Err(err(
            "targeted damage requires `$target.0` and one target slot",
        ));
    }
    let amount_val = req_field(map, "amount")?;
    if amount_val.as_object().and_then(|o| str_field(o, "origin"))
        != Some("paid_sacrifice_creature_stat")
    {
        return Err(err(
            "paid damage requires `amount.origin == paid_sacrifice_creature_stat`",
        ));
    }
    require_single_creature_sacrifice_cost_w7(ctx)?;
    let amount =
        lower_amount_with_bindings(amount_val, Some(CostSlotId(0)), None, ctx.schema_version)?;
    Ok(Operation::DamageAmount { amount, target: 0 })
}


#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;

    fn make_ctx<'a>(
        record: &'a CardRecord,
        program: &'a CardProgram,
        ability: &'a AbilityIR,
        schema_version: u16,
    ) -> LoweringContext<'a> {
        let mut ctx = LoweringContext::new(record, program, schema_version);
        ctx.current_ability = Some(ability);
        ctx
    }

    fn base_record(name: &str, mana_cost: Option<&str>) -> (CardRecord, CardProgram) {
        let record = CardRecord {
            name: name.to_string(),
            mana_cost: mana_cost.map(str::to_string),
            ..CardRecord::default()
        };
        let program = CardProgram::default();
        (record, program)
    }



    #[test]
    fn paid_damage_accepts_fling_additional_costs_and_rejects_bad_costs() {
        let (record, program) = base_record("Fling", Some("{1}{R}"));
        let ab = AbilityIR {
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            cost_schema: Some(json!({
                "additional_costs": [{
                    "choice_field": "sacrifice_cards",
                    "count": 1,
                    "kind": "sacrifice",
                    "predicate": {
                        "zones": ["battlefield"],
                        "types_any": ["creature"]
                    }
                }]
            })),
            ..AbilityIR::default()
        };
        let ctx = make_ctx(&record, &program, &ab, 6);
        assert!(require_single_creature_sacrifice_cost_w7(&ctx).is_ok());

        // Adjacent reject: non-creature sacrifice.
        let bad_ab = AbilityIR {
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            cost_schema: Some(json!({
                "additional_costs": [{
                    "count": 1,
                    "kind": "sacrifice",
                    "predicate": {
                        "zones": ["battlefield"],
                        "types_any": ["artifact"]
                    }
                }]
            })),
            ..AbilityIR::default()
        };
        assert!(
            require_single_creature_sacrifice_cost_w7(&make_ctx(&record, &program, &bad_ab, 6))
                .is_err()
        );

        // Adjacent reject: count == 2.
        let bad_count = AbilityIR {
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            cost_schema: Some(json!({
                "additional_costs": [{
                    "count": 2,
                    "kind": "sacrifice",
                    "predicate": {
                        "zones": ["battlefield"],
                        "types_any": ["creature"]
                    }
                }]
            })),
            ..AbilityIR::default()
        };
        assert!(
            require_single_creature_sacrifice_cost_w7(&make_ctx(&record, &program, &bad_count, 6))
                .is_err()
        );
    }

}
