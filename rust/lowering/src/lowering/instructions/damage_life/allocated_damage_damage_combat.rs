//! Allocated (divided) damage lowering and fixed-set gap diagnostics.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetGroupId;
use _np_rules_native::game::artifacts::allocated_damage::AllocatedDamage;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};

use crate::lowering::context::{
    LoweringContext, LoweringResult, as_u16, err, is_spell_source, req_field,
    require_exact_instruction_fields as require_exact_keys, str_field,
};
use crate::lowering::input::AbilityIR;

fn require_ability<'a>(ctx: &LoweringContext<'a>) -> LoweringResult<&'a AbilityIR> {
    ctx.current_ability
        .ok_or_else(|| err("instruction lacks its checked source ability"))
}

fn req_str<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a str> {
    str_field(map, key).ok_or_else(|| err(format!("field `{key}` must be a string")))
}

fn req_array<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a [Value]> {
    req_field(map, key)?
        .as_array()
        .map(Vec::as_slice)
        .ok_or_else(|| err(format!("field `{key}` must be an array")))
}


fn as_positive_u32(value: &Value) -> Option<u32> {
    value
        .as_i64()
        .filter(|&v| v > 0)
        .and_then(|v| u32::try_from(v).ok())
}

fn has_declared_x(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> bool {
    ctx.record
        .mana_cost
        .as_deref()
        .is_some_and(|cost| cost.contains("{X}"))
        || ability.has_coverage("announced_x")
}

fn is_single_str_array(val: &Value, expected: &str) -> bool {
    val.as_array()
        .is_some_and(|a| a.len() == 1 && a[0].as_str() == Some(expected))
}

fn is_damageable_or_creature_group_w7(group: &Map<String, Value>) -> bool {
    let cats = group.get("categories").and_then(Value::as_array);
    let zones = group.get("zones").and_then(Value::as_array);
    let any_target = str_field(group, "predicate") == Some("damageable")
        && cats.is_some_and(|a| {
            a.len() == 2 && a[0].as_str() == Some("player") && a[1].as_str() == Some("permanent")
        })
        && zones.is_some_and(|a| {
            a.len() == 2 && a[0].as_str() == Some("player") && a[1].as_str() == Some("battlefield")
        });
    let creature_only = cats.is_some_and(|a| a.len() == 1 && a[0].as_str() == Some("permanent"))
        && zones.is_some_and(|a| a.len() == 1 && a[0].as_str() == Some("battlefield"))
        && (group
            .get("types_any")
            .is_some_and(|v| is_single_str_array(v, "creature"))
            || group
                .get("types_all")
                .is_some_and(|v| is_single_str_array(v, "creature")))
        && !group.contains_key("combat_state");
    any_target || creature_only
}


fn is_plain_announced_x_obj(val: &Value) -> bool {
    let Some(obj) = val.as_object() else {
        return false;
    };
    obj.len() == 3
        && str_field(obj, "kind") == Some("x")
        && obj.get("increment").and_then(Value::as_i64) == Some(0)
        && obj.get("double_from").is_some_and(Value::is_null)
}


/// Lowers `damage_fixed_set` with `announced_allocation: true` directly into:
/// - `AllocatedDamage::Split { group: TargetGroupId(0), total }` for any positive fixed `total`
///   with `min: 1` and `1 <= max <= total` on a damageable or creature group (`Flameshot`,
///   dist=5 solo=5 — removes the obsolete `total == 2 || total == 3` cap to match
///   `effects/admission.rs:1244-1260`).
/// - `AllocatedDamage::SplitAmount { group: TargetGroupId(0), total: AnnouncedX }` for V2 X-damage
///   allocated spells (`Rock Slide`, dist=4 solo=4 — matches `effects/admission.rs:1262-1280`).
///
/// Fails closed on non-spell sources (`Arc Mage`, dist=12), `min == 0` / `combat_state`
/// (`Arrow Volley Trap`, dist=9), non-zero `increment`, non-null `double_from`, or missing `{X}`.
pub(crate) fn lower_allocated_damage_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("allocated damage requires schema version 6+"));
    }
    let ability = require_ability(ctx)?;
    if !is_spell_source(ctx) || ability.effects.len() != 1 {
        return Err(err(
            "allocated damage needs its exact single resolving spell body",
        ));
    }
    require_exact_keys(map, &["op", "source", "amount", "announced_allocation"])?;
    if req_str(map, "op")? != "damage_fixed_set"
        || map.get("announced_allocation").and_then(Value::as_bool) != Some(true)
        || str_field(map, "source") != Some("$source")
    {
        return Err(err("divided damage lacks its source or capability"));
    }
    let schema = ability
        .target_schema
        .as_ref()
        .and_then(Value::as_object)
        .ok_or_else(|| err("divided damage requires a target schema object"))?;
    require_exact_keys(schema, &["damage_allocation", "groups"])?;
    let alloc = schema["damage_allocation"]
        .as_object()
        .ok_or_else(|| err("damage_allocation must be an object"))?;
    let groups = req_array(schema, "groups")?;
    if groups.len() != 1 {
        return Err(err("divided damage requires exactly one damageable group"));
    }
    let group = groups[0]
        .as_object()
        .ok_or_else(|| err("divided damage group must be an object"))?;
    if !is_damageable_or_creature_group_w7(group) {
        return Err(err(
            "divided damage group is outside admitted damageable/creature TargetRequirement domain",
        ));
    }

    match as_u16(&alloc["schema_version"]) {
        Some(1) => {
            if !ctx.has_capability("damage.batch.announced_allocation") {
                return Err(err("divided damage lacks its source or capability"));
            }
            let total = as_positive_u32(req_field(map, "amount")?)
                .ok_or_else(|| err("divided damage fixed total must be positive"))?;
            if as_positive_u32(&alloc["total"]) != Some(total) {
                return Err(err("damage_allocation does not match declared fixed total"));
            }
            let min = as_u16(&group["min"]);
            let max = as_positive_u32(&group["max"]);
            if min != Some(1) || max.is_none_or(|m| m == 0 || m > total) {
                return Err(err("divided damage group bounds do not match fixed total"));
            }
            Ok(Operation::AllocatedDamage {
                allocation: AllocatedDamage::Split {
                    group: TargetGroupId(0),
                    total,
                },
            })
        }
        Some(2) => {
            if !ctx.has_capability("damage.batch.announced_variable_allocation")
                && !ctx.has_capability("damage.batch.announced_allocation")
            {
                return Err(err("divided damage lacks its source or capability"));
            }
            if !has_declared_x(ctx, ability) {
                return Err(err("variable divided X damage lacks declared `{X}` cost"));
            }
            let eff_amount = req_field(map, "amount")?
                .as_object()
                .ok_or_else(|| err("variable divided damage `amount` must be an object"))?;
            if as_u16(&eff_amount["schema_version"]) != Some(2)
                || !is_plain_announced_x_obj(req_field(eff_amount, "amount")?)
                || !is_plain_announced_x_obj(req_field(alloc, "amount")?)
            {
                return Err(err(
                    "variable divided damage requires plain AnnouncedX (increment=0, double_from=null)",
                ));
            }
            Ok(Operation::AllocatedDamage {
                allocation: AllocatedDamage::SplitAmount {
                    group: TargetGroupId(0),
                    total: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                },
            })
        }
        _ => Err(err("unsupported damage_allocation schema_version")),
    }
}

/// Returns an explicit fail-closed diagnostic for `damage_fixed_set` shapes not yet
/// representable on `DamageBatch::has_closed_groups()`.
pub(crate) fn check_damage_fixed_set_gap_w7(map: &Map<String, Value>) -> LoweringResult<()> {
    if map.contains_key("fixed_target_controller_damage") {
        return Err(err(
            "damage_fixed_set `fixed_target_controller_damage` requires DamageBatch::has_closed_groups() support for [AnnouncedTarget, Controller]",
        ));
    }
    if let Some(groups) = map.get("groups").and_then(Value::as_array) {
        if groups.len() == 2
            && groups
                .iter()
                .all(|g| g.as_object().and_then(|o| str_field(o, "kind")) == Some("permanents"))
        {
            return Err(err(
                "damage_fixed_set with two permanent groups requires DamageBatch::has_closed_groups() support for [Permanents, Permanents]",
            ));
        }
    }
    Ok(())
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

    fn caps(values: &[&str]) -> Vec<String> {
        values.iter().map(|s| (*s).to_string()).collect()
    }


    #[test]
    fn allocated_damage_accepts_flameshot_and_rock_slide_and_rejects_adjacent() {
        // Flameshot: fixed Split total=3, min=1, max=3, creatures.
        let (record, program) = base_record("Flameshot", Some("{3}{R}"));
        let eff = json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 3,
            "announced_allocation": true
        });
        let ab = AbilityIR {
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            capability_dependencies: caps(&["damage.batch.announced_allocation"]),
            effects: vec![eff.clone()],
            target_schema: Some(json!({
                "damage_allocation": { "schema_version": 1, "total": 3 },
                "groups": [{
                    "categories": ["permanent"],
                    "zones": ["battlefield"],
                    "types_any": ["creature"],
                    "min": 1,
                    "max": 3
                }]
            })),
            ..AbilityIR::default()
        };
        let ctx = make_ctx(&record, &program, &ab, 6);
        assert_eq!(
            lower_allocated_damage_w7(&ctx, eff.as_object().unwrap()).unwrap(),
            Operation::AllocatedDamage {
                allocation: AllocatedDamage::Split {
                    group: TargetGroupId(0),
                    total: 3,
                }
            }
        );

        // Adjacent reject: Arrow Volley Trap min=0 & combat_state.
        let min_zero_ab = AbilityIR {
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            effects: vec![eff.clone()],
            target_schema: Some(json!({
                "damage_allocation": { "schema_version": 1, "total": 3 },
                "groups": [{
                    "categories": ["permanent"],
                    "zones": ["battlefield"],
                    "types_any": ["creature"],
                    "combat_state": "attacking",
                    "min": 0,
                    "max": 3
                }]
            })),
            ..AbilityIR::default()
        };
        assert!(
            lower_allocated_damage_w7(
                &make_ctx(&record, &program, &min_zero_ab, 6),
                eff.as_object().unwrap()
            )
            .is_err()
        );

        // Rock Slide: variable SplitAmount(AnnouncedX).
        let (rx, px) = base_record("Rock Slide", Some("{X}{R}"));
        let eff_x = json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": { "schema_version": 2, "amount": { "kind": "x", "increment": 0, "double_from": null } },
            "announced_allocation": true
        });
        let ab_x = AbilityIR {
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            capability_dependencies: caps(&["damage.batch.announced_variable_allocation"]),
            effects: vec![eff_x.clone()],
            target_schema: Some(json!({
                "damage_allocation": {
                    "schema_version": 2,
                    "amount": { "kind": "x", "increment": 0, "double_from": null }
                },
                "groups": [{
                    "categories": ["permanent"],
                    "zones": ["battlefield"],
                    "types_all": ["creature"],
                    "min": 1,
                    "max": 0
                }]
            })),
            ..AbilityIR::default()
        };
        assert_eq!(
            lower_allocated_damage_w7(&make_ctx(&rx, &px, &ab_x, 6), eff_x.as_object().unwrap())
                .unwrap(),
            Operation::AllocatedDamage {
                allocation: AllocatedDamage::SplitAmount {
                    group: TargetGroupId(0),
                    total: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                }
            }
        );

        // Adjacent reject: non-zero increment on X.
        let eff_bad_x = json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": { "schema_version": 2, "amount": { "kind": "x", "increment": 1, "double_from": null } },
            "announced_allocation": true
        });
        assert!(
            lower_allocated_damage_w7(
                &make_ctx(&rx, &px, &ab_x, 6),
                eff_bad_x.as_object().unwrap()
            )
            .is_err()
        );

        // Adjacent reject: missing {X} mana cost.
        let (rx_no_x, px_no_x) = base_record("Rock Slide", Some("{2}{R}"));
        assert!(
            lower_allocated_damage_w7(
                &make_ctx(&rx_no_x, &px_no_x, &ab_x, 6),
                eff_x.as_object().unwrap()
            )
            .is_err()
        );
    }

    #[test]
    fn damage_fixed_set_gap_diagnostics_are_explicit() {
        let granger = json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 2,
            "fixed_target_controller_damage": { "controller_amount": 1, "target_amount": 1, "schema_version": 1 }
        });
        assert!(
            check_damage_fixed_set_gap_w7(granger.as_object().unwrap())
                .unwrap_err()
                .message
                .contains("fixed_target_controller_damage")
        );

        let sweep = json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 2,
            "groups": [{ "kind": "permanents" }, { "kind": "permanents" }]
        });
        assert!(
            check_damage_fixed_set_gap_w7(sweep.as_object().unwrap())
                .unwrap_err()
                .message
                .contains("two permanent groups")
        );
    }

}
