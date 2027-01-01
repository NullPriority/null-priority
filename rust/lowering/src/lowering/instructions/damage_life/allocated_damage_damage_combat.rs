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


fn is_any_number_group(group: &Map<String, Value>) -> bool {
    let has_min = group.contains_key("min");
    let has_max = group.contains_key("max");
    let has_param = group.contains_key("count_parameter");
    if group.contains_key("count") || group.contains_key("up_to") {
        return false;
    }
    if has_min && has_max && !has_param {
        return group.get("min").and_then(as_u16) == Some(0)
            && group.get("max").and_then(as_u16) == Some(0);
    }
    if !has_min && !has_max && has_param {
        let Some(param) = group.get("count_parameter").and_then(Value::as_object) else {
            return false;
        };
        if str_field(param, "parameter") != Some("any_number") {
            return false;
        }
        return matches!(
            (
                param.get("schema_version").and_then(as_u16),
                str_field(param, "selection"),
            ),
            (Some(2), Some("up_to")) | (Some(3), Some("one_or_more"))
        );
    }
    false
}

fn is_valid_split_group_bounds(group: &Map<String, Value>, total: u32) -> bool {
    if is_any_number_group(group) {
        return true;
    }
    if let Some(count) = group.get("count").and_then(as_positive_u32) {
        return !group.contains_key("min")
            && !group.contains_key("max")
            && !group.contains_key("up_to")
            && !group.contains_key("count_parameter")
            && count <= total;
    }
    let min = group.get("min").and_then(as_u16);
    let max = group.get("max").and_then(as_positive_u32);
    !group.contains_key("count")
        && !group.contains_key("up_to")
        && !group.contains_key("count_parameter")
        && min == Some(1)
        && max.is_some_and(|m| m > 0 && m <= total)
}

fn value_mentions_target_slot_or_allocation(val: &Value) -> bool {
    match val {
        Value::String(s) => s.starts_with("$target.") || s.starts_with("$target_group."),
        Value::Array(items) => items.iter().any(value_mentions_target_slot_or_allocation),
        Value::Object(map) => {
            map.contains_key("announced_allocation")
                || map.contains_key("multikicker_target_spell_version")
                || map.values().any(value_mentions_target_slot_or_allocation)
        }
        _ => false,
    }
}

fn has_single_allocated_damage_owner(ability: &AbilityIR, current: &Map<String, Value>) -> bool {
    let mut matched_current = 0usize;
    for effect in &ability.effects {
        let Some(obj) = effect.as_object() else {
            return false;
        };
        if obj == current {
            matched_current += 1;
            continue;
        }
        if value_mentions_target_slot_or_allocation(effect) {
            return false;
        }
    }
    matched_current == 1
}

/// Lowers `damage_fixed_set` with `announced_allocation: true` directly into:
/// - `AllocatedDamage::Split { group: TargetGroupId(0), total }` for any positive fixed `total`
///   with `min: 1` and `1 <= max <= total`, `count: 1..=total`, or `AnyNumber` (bounded by
///   `total / min_per_target` at runtime in `grouped_targets.rs`) on a damageable or creature
///   group (`Flameshot`, `Boulderfall`, `Pyrotechnics`, `Inferno Titan`, etc.) from a resolving
///   spell, V6 battlefield activated ability, or V6 triggered ability (persisted on
///   `StackEntry.triggered_damage_shares`), including multi-effect bodies where no other effect
///   claims target slots or allocations.
/// - `AllocatedDamage::SplitAmount { group: TargetGroupId(0), total: AnnouncedX }` for V2 X-damage
///   allocated spells (`Rock Slide`, dist=4 solo=4 — matches `effects/admission/result_operands.rs`).
///
/// Fails closed on triggered variable (`schema_version: 2` / `AnnouncedX`) allocations,
/// `min == 0` with `max > 0` / `combat_state` (`Arrow Volley Trap`, dist=9), `max > total`,
/// multi-effect bodies that reference target slots or duplicate allocations, non-zero `increment`,
/// non-null `double_from`, or missing `{X}`.
pub(crate) fn lower_allocated_damage_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("allocated damage requires schema version 6+"));
    }
    let ability = require_ability(ctx)?;
    let is_spell = is_spell_source(ctx);
    let is_activated = ability.event == "activate"
        && ability.active_zone == "battlefield"
        && ctx.has_capability("damage.source.stack_current_or_lki");
    let is_triggered =
        !matches!(ability.event.as_str(), "" | "resolve" | "activate" | "static" | "replacement");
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
    let combat_x = is_spell && ctx.has_capability("state_query.permanent.public_state_predicate")
        && ctx.has_capability("damage.batch.announced_variable_allocation")
        && alloc.get("schema_version").and_then(as_u16) == Some(2)
        && map.get("amount") == schema.get("damage_allocation")
        && alloc.len() == 2
        && (groups[0] == serde_json::json!({
            "categories":["permanent"],"combat_state":"attacking","min":0,"max":0,
            "types_any":["creature"],"zones":["battlefield"]
        }) || groups[0] == serde_json::json!({
            "categories":["permanent"],"combat_state":"attacking_or_blocking",
            "keywords_none":["flying"],"min":0,"max":0,
            "types_all":["creature"],"zones":["battlefield"]
        }));
    let bounded_doubled_x = is_spell && ctx.has_capability("damage.batch.announced_variable_allocation")
        && alloc.get("schema_version").and_then(as_u16) == Some(2)
        && alloc.get("amount").is_some_and(|amount| amount.get("double_from").is_some_and(|from| !from.is_null()))
        && groups[0] == serde_json::json!({
            "categories":["permanent"], "zones":["battlefield"],
            "types_any":["creature","planeswalker"], "min":0, "max":2
        });
    if !combat_x && !bounded_doubled_x && !is_damageable_or_creature_group_w7(group) {
        return Err(err(
            "divided damage group is outside admitted damageable/creature TargetRequirement domain",
        ));
    }

    match alloc.get("schema_version").and_then(as_u16) {
        Some(1) => {
            if !is_spell && !is_activated && !is_triggered {
                return Err(err(
                    "allocated damage requires a resolving spell, V6 battlefield activated ability, or V6 triggered ability",
                ));
            }
            if !has_single_allocated_damage_owner(ability, map) {
                return Err(err(
                    "allocated damage multi-effect body cannot share target slots or duplicate allocations",
                ));
            }
            if !ctx.has_capability("damage.batch.announced_allocation") {
                return Err(err("divided damage lacks its source or capability"));
            }
            let total = as_positive_u32(req_field(map, "amount")?)
                .ok_or_else(|| err("divided damage fixed total must be positive"))?;
            if alloc.get("total").and_then(as_positive_u32) != Some(total) {
                return Err(err("damage_allocation does not match declared fixed total"));
            }
            if !is_valid_split_group_bounds(group, total) {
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
            if !is_spell || ability.effects.len() != 1 {
                return Err(err(if is_triggered {
                    "variable allocated damage requires a resolving spell body"
                } else {
                    "variable allocated damage needs its exact single resolving spell body"
                }));
            }
            if !ctx.has_capability("damage.batch.announced_variable_allocation")
                && !ctx.has_capability("damage.batch.announced_allocation")
            {
                return Err(err("divided damage lacks its source or capability"));
            }
            let life_x = ability.has_capability("casting.additional_cost.announced_x_life")
                && ability.has_capability("casting.additional_cost.fixed_life_payment")
                && ability.has_capability("damage.batch.announced_variable_allocation")
                && ability.cost_schema.as_ref() == Some(&serde_json::json!({
                    "additional_costs":[{"kind":"announced_x_life","parameter":"x","schema_version":1}]
                }))
                && groups[0] == serde_json::json!({
                    "categories":["permanent"],"min":0,"max":0,"types_any":["creature"],"zones":["battlefield"]
                })
                && map.get("amount") == schema.get("damage_allocation");
            if !has_declared_x(ctx, ability) && !life_x {
                return Err(err("variable divided X damage lacks declared `{X}` cost"));
            }
            let effect_amount = req_field(map, "amount")?;
            if effect_amount != &schema["damage_allocation"] {
                return Err(err("variable divided damage must match the authored target division"));
            }
            let spec = super::allocated_damage::parse_damage_allocation_spec(ctx.schema_version, effect_amount)?;
            let total = spec.to_target_division_total()?;
            if !matches!(total, _np_rules_native::game::artifacts::action_targets::TargetDivisionTotal::AnnouncedX {
                increment: 0, double_from: None,
            }) {
                if life_x || !ctx.has_capability("damage.batch.announced_variable_allocation") {
                    return Err(err("scaled damage allocation requires its printed X cast price"));
                }
                return Ok(Operation::AllocatedDamage {
                    allocation: AllocatedDamage::SplitByAnnouncedX { group: TargetGroupId(0), total },
                });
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

        // Adjacent reject: effect and target group disagree about the increment.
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
    fn scaled_division_preserves_the_authored_pool_and_damageable_domain() {
        use _np_rules_native::game::artifacts::action_targets::TargetDivisionTotal;
        let (record, program) = base_record("Scaled allocation", Some("{X}{R}"));
        for (group, increment, double_from) in [
            (json!({"categories":["player","permanent"],"zones":["player","battlefield"],
                "predicate":"damageable","min":0,"max":0}), 1, None),
            (json!({"categories":["permanent"],"zones":["battlefield"],
                "types_any":["creature","planeswalker"],"min":0,"max":2}), 0, Some(6)),
        ] {
            let amount = json!({"schema_version":2,"amount":{"kind":"x","increment":increment,
                "double_from":double_from}});
            let effect = json!({"op":"damage_fixed_set","source":"$source","announced_allocation":true,
                "amount":amount});
            let mut ability = AbilityIR {
                event: "resolve".into(), active_zone: "stack".into(), effects: vec![effect.clone()],
                capability_dependencies: vec!["damage.batch.announced_variable_allocation".into(),
                    "damage.source.stack_current_or_lki".into()],
                target_schema: Some(json!({"damage_allocation":amount,"groups":[group]})),
                ..Default::default()
            };
            let lower = |ability: &AbilityIR| lower_allocated_damage_w7(
                &make_ctx(&record,&program,ability,6), effect.as_object().unwrap());
            assert_eq!(lower(&ability).unwrap(), Operation::AllocatedDamage {
                allocation: AllocatedDamage::SplitByAnnouncedX {
                    group: TargetGroupId(0),
                    total: TargetDivisionTotal::AnnouncedX { increment, double_from },
                },
            });
            ability.target_schema.as_mut().unwrap()["damage_allocation"]["amount"]["increment"] = json!(2);
            assert!(lower(&ability).is_err());
        }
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

    #[test]
    fn allocated_damage_supports_max_lt_total_any_number_activated_and_safe_multi_effect() {
        let (record, program) = base_record("Boulderfall", Some("{6}{R}{R}"));
        let eff = json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 5,
            "announced_allocation": true
        });
        let split_expected = Operation::AllocatedDamage {
            allocation: AllocatedDamage::Split {
                group: TargetGroupId(0),
                total: 5,
            },
        };

        // 1. Range 1..=max where max < total (2 < 5).
        let range_lt = AbilityIR {
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            capability_dependencies: caps(&["damage.batch.announced_allocation"]),
            effects: vec![eff.clone()],
            target_schema: Some(json!({
                "damage_allocation": { "schema_version": 1, "total": 5 },
                "groups": [{
                    "predicate": "damageable",
                    "categories": ["player", "permanent"],
                    "zones": ["player", "battlefield"],
                    "min": 1,
                    "max": 2
                }]
            })),
            ..AbilityIR::default()
        };
        assert_eq!(
            lower_allocated_damage_w7(&make_ctx(&record, &program, &range_lt, 6), eff.as_object().unwrap())
                .unwrap(),
            split_expected
        );

        // 2. AnyNumber forms: min=0/max=0, count_parameter v2 (up_to), v3 (one_or_more).
        for group_bounds in [
            json!({
                "predicate": "damageable",
                "categories": ["player", "permanent"],
                "zones": ["player", "battlefield"],
                "min": 0,
                "max": 0
            }),
            json!({
                "predicate": "damageable",
                "categories": ["player", "permanent"],
                "zones": ["player", "battlefield"],
                "count_parameter": { "schema_version": 2, "parameter": "any_number", "selection": "up_to" }
            }),
            json!({
                "predicate": "damageable",
                "categories": ["player", "permanent"],
                "zones": ["player", "battlefield"],
                "count_parameter": { "schema_version": 3, "parameter": "any_number", "selection": "one_or_more" }
            }),
        ] {
            let ab = AbilityIR {
                target_schema: Some(json!({
                    "damage_allocation": { "schema_version": 1, "total": 5 },
                    "groups": [group_bounds]
                })),
                ..range_lt.clone()
            };
            assert_eq!(
                lower_allocated_damage_w7(&make_ctx(&record, &program, &ab, 6), eff.as_object().unwrap())
                    .unwrap(),
                split_expected
            );
        }

        // 3. V6 battlefield activated ability admitted (paid_cost + damage_shares sealed).
        let (act_rec, act_prog) = base_record("Arc Mage", Some("{2}{R}"));
        let act_ab = AbilityIR {
            event: "activate".to_string(),
            active_zone: "battlefield".to_string(),
            capability_dependencies: caps(&[
                "damage.batch.announced_allocation",
                "damage.source.stack_current_or_lki",
            ]),
            ..range_lt.clone()
        };
        assert_eq!(
            lower_allocated_damage_w7(
                &make_ctx(&act_rec, &act_prog, &act_ab, 6),
                eff.as_object().unwrap()
            )
            .unwrap(),
            split_expected
        );

        // 4. V6 triggered fixed-total ability admitted (persisted on StackEntry.triggered_damage_shares).
        let trig_ab = AbilityIR {
            event: "creature.attacks".to_string(),
            active_zone: "battlefield".to_string(),
            ..range_lt.clone()
        };
        assert_eq!(
            lower_allocated_damage_w7(
                &make_ctx(&record, &program, &trig_ab, 6),
                eff.as_object().unwrap()
            )
            .unwrap(),
            split_expected
        );
        // Triggered variable X allocation still fails closed.
        let (trig_x_rec, trig_x_prog) = base_record("Trigger X", Some("{X}{R}"));
        let eff_x = json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": { "schema_version": 2, "amount": { "kind": "x", "increment": 0, "double_from": null } },
            "announced_allocation": true
        });
        let trig_x_ab = AbilityIR {
            event: "creature.attacks".to_string(),
            active_zone: "battlefield".to_string(),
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
        assert!(
            lower_allocated_damage_w7(
                &make_ctx(&trig_x_rec, &trig_x_prog, &trig_x_ab, 6),
                eff_x.as_object().unwrap()
            )
            .is_err()
        );

        // 5. Safe multi-effect body admitted; target-sharing and duplicate allocation rejected.
        let safe_multi = AbilityIR {
            effects: vec![eff.clone(), json!({ "op": "draw", "amount": 1 })],
            ..range_lt.clone()
        };
        assert_eq!(
            lower_allocated_damage_w7(
                &make_ctx(&record, &program, &safe_multi, 6),
                eff.as_object().unwrap()
            )
            .unwrap(),
            split_expected
        );
        let unsafe_target_multi = AbilityIR {
            effects: vec![eff.clone(), json!({ "op": "destroy", "target": "$target.0" })],
            ..range_lt.clone()
        };
        assert!(
            lower_allocated_damage_w7(
                &make_ctx(&record, &program, &unsafe_target_multi, 6),
                eff.as_object().unwrap()
            )
            .is_err()
        );
        let dup_alloc = AbilityIR {
            effects: vec![eff.clone(), eff.clone()],
            ..range_lt.clone()
        };
        assert!(
            lower_allocated_damage_w7(
                &make_ctx(&record, &program, &dup_alloc, 6),
                eff.as_object().unwrap()
            )
            .is_err()
        );

        // 6. max > total rejected.
        let over_max = AbilityIR {
            target_schema: Some(json!({
                "damage_allocation": { "schema_version": 1, "total": 5 },
                "groups": [{
                    "predicate": "damageable",
                    "categories": ["player", "permanent"],
                    "zones": ["player", "battlefield"],
                    "min": 1,
                    "max": 6
                }]
            })),
            ..range_lt
        };
        assert!(
            lower_allocated_damage_w7(
                &make_ctx(&record, &program, &over_max, 6),
                eff.as_object().unwrap()
            )
            .is_err()
        );
    }

}
