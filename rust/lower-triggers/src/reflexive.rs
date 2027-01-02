//! Strict parser for v4 `reflexive_program` payloads (CR 603.12)
//! targeting `Operation::ReflexiveTrigger`.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;

use serde_json::{Map, Value};

use np_card_program::artifacts::TokenDefinition;
use np_card_program::artifacts::action_targets::{TargetGroup, TargetRequirement};
use np_card_program::artifacts::instruction::{Operation, RecipientRef};
use np_card_program::artifacts::instruction_path::InstructionBranch;

use np_lowering_input::context::{LoweringContext, LoweringResult, err};
use np_lower_targets::targets::lower_target_groups;

const REFLEXIVE_PROGRAM_V4_ALLOWED_KEYS: &[&str] = &[
    "kind",
    "schema_version",
    "controller",
    "effects",
    "body",
    "target_schema",
    "targets",
    "target_schema_present",
    "paid_x_binding",
    "mechanic_ids",
    "payment_kind",
];

const REFLEXIVE_PAYMENT_KINDS: &[&str] = &[
    "mana",
    "sacrifice",
    "sacrifice_source",
    "source_sacrifice",
    "discard",
    "pay_life",
    "life",
    "energy",
    "pay_energy",
    "tap",
    "exile",
    "exile_from_graveyard",
    "blight",
    "remove_source_counter",
    "return_to_owner_hand",
    "return_owner_hand",
];

fn value_references_context_binding(value: &Value) -> bool {
    match value {
        Value::String(s) => s.starts_with("$context."),
        Value::Array(items) => items.iter().any(value_references_context_binding),
        Value::Object(map) => map.values().any(value_references_context_binding),
        _ => false,
    }
}

fn is_ranged_or_grouped_target_schema(map: &Map<String, Value>) -> bool {
    if map.contains_key("groups") || map.contains_key("min") || map.contains_key("max") {
        return true;
    }
    if map.contains_key("count_parameter") {
        return true;
    }
    map.get("up_to")
        .and_then(Value::as_u64)
        .is_some_and(|n| n > 1)
}

fn lower_reflexive_target_schema(
    ctx: &LoweringContext<'_>,
    ts: &Value,
    lower_targets_fn: impl Fn(&LoweringContext<'_>, &Value) -> LoweringResult<Vec<TargetRequirement>>,
) -> LoweringResult<(Vec<TargetRequirement>, Vec<TargetGroup>)> {
    let ts_map = ts.as_object().ok_or_else(|| {
        err("reflexive_program `target_schema` must be a JSON object or null")
    })?;
    if ts_map.contains_key("modes") {
        return Err(err(
            "reflexive_program modal `target_schema` is not yet representable on Operation::ReflexiveTrigger",
        ));
    }
    if value_references_context_binding(ts) {
        return Err(err(
            "reflexive_program `target_schema` referencing `$context.*` requires runtime context propagation",
        ));
    }
    if is_ranged_or_grouped_target_schema(ts_map) {
        let groups = lower_target_groups(ctx, ts).map_err(|e| {
            err(format!(
                "reflexive_program invalid grouped/ranged `target_schema`: {}",
                e.message
            ))
        })?;
        if groups.is_empty() {
            return Err(err(
                "reflexive_program `target_schema` produced no target groups",
            ));
        }
        Ok((Vec::new(), groups))
    } else {
        let reqs = lower_targets_fn(ctx, ts).map_err(|e| {
            err(format!(
                "reflexive_program invalid `target_schema`: {}",
                e.message
            ))
        })?;
        if reqs.is_empty() {
            return Err(err(
                "reflexive_program `target_schema` produced no target requirements",
            ));
        }
        Ok((reqs, Vec::new()))
    }
}

/// Strict parser for v4 `reflexive_program` payloads (CR 603.12)
/// targeting `Operation::ReflexiveTrigger`.
pub fn parse_reflexive_program_v4(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    lower_targets_fn: impl Fn(&LoweringContext<'_>, &Value) -> LoweringResult<Vec<TargetRequirement>>,
    is_paired_source_departure_return: impl Fn(&Value, &Value) -> bool,
    lower_instruction_with_groups: impl Fn(
        &LoweringContext<'_>,
        &Value,
        &[TargetRequirement],
        &[TargetGroup],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("reflexive_program requires schema version 6+"));
    }
    for key in map.keys() {
        if !REFLEXIVE_PROGRAM_V4_ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "reflexive_program has unsupported field `{key}`"
            )));
        }
    }
    if let Some(kind_val) = map.get("kind") {
        if kind_val.as_str() != Some("reflexive_trigger_program") {
            return Err(err(
                "reflexive_program `kind` must be `\"reflexive_trigger_program\"`",
            ));
        }
    }
    if let Some(ver_val) = map.get("schema_version") {
        let Some(ver) = ver_val.as_u64() else {
            return Err(err(
                "reflexive_program `schema_version` must be a positive integer",
            ));
        };
        if !(1..=4).contains(&ver) {
            return Err(err(format!(
                "reflexive_program `schema_version` {ver} is unsupported (expected 1..=4)"
            )));
        }
    }
    if let Some(pk_val) = map.get("payment_kind") {
        let Some(pk) = pk_val.as_str() else {
            return Err(err("reflexive_program `payment_kind` must be a string"));
        };
        if !REFLEXIVE_PAYMENT_KINDS.contains(&pk) {
            return Err(err(format!(
                "reflexive_program has unsupported `payment_kind` `{pk}`"
            )));
        }
    }

    let controller = match map.get("controller") {
        None => RecipientRef::Controller,
        Some(v) => match v.as_str() {
            Some("$controller") => RecipientRef::Controller,
            Some("$target.current_controller.0") if targets.len() == 1 => {
                RecipientRef::TargetController { slot: 0 }
            }
            Some("$target.0") if targets.len() == 1 => RecipientRef::AnnouncedTarget { slot: 0 },
            other => {
                return Err(err(format!(
                    "reflexive_program has unsupported `controller` {other:?}"
                )));
            }
        },
    };

    let mut target_schema_present = match map.get("target_schema_present") {
        None => false,
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("reflexive_program `target_schema_present` must be a boolean"))?,
    };
    let (reflexive_targets, reflexive_target_groups, reflexive_target_schema) =
        match map.get("target_schema") {
            Some(ts) if !ts.is_null() => {
                let (reqs, groups) = lower_reflexive_target_schema(ctx, ts, lower_targets_fn)?;
                target_schema_present = true;
                (reqs, groups, Some(ts.clone()))
            }
            _ => (Vec::new(), Vec::new(), None),
        };
    if let Some(t) = map.get("targets") {
        if !t.is_null() && !t.as_array().is_some_and(Vec::is_empty) {
            return Err(err(
                "reflexive_program non-empty `targets` is not yet representable on Operation::ReflexiveTrigger",
            ));
        }
    }

    let paid_x_binding = match map.get("paid_x_binding") {
        None => false,
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("reflexive_program `paid_x_binding` must be a boolean"))?,
    };

    let mechanic_ids = match map.get("mechanic_ids") {
        None => Vec::new(),
        Some(v) => {
            let items = v
                .as_array()
                .ok_or_else(|| err("reflexive_program `mechanic_ids` must be an array"))?;
            let mut ids = Vec::with_capacity(items.len());
            for item in items {
                let Some(s) = item.as_str() else {
                    return Err(err(
                        "reflexive_program `mechanic_ids` entries must be strings",
                    ));
                };
                if s.is_empty() || s.trim() != s {
                    return Err(err(
                        "reflexive_program `mechanic_ids` entries must be non-empty and trimmed",
                    ));
                }
                if ids.iter().any(|existing: &String| existing == s) {
                    return Err(err(format!(
                        "reflexive_program `mechanic_ids` contains duplicate `{s}`"
                    )));
                }
                ids.push(s.to_string());
            }
            ids
        }
    };

    let body_items = match (map.get("effects"), map.get("body")) {
        (Some(a), None) | (None, Some(a)) => a
            .as_array()
            .ok_or_else(|| err("reflexive_program body must be an array"))?,
        _ => {
            return Err(err(
                "reflexive_program requires exactly one of `effects` or `body`",
            ));
        }
    };
    if body_items.is_empty() {
        return Err(err("reflexive_program requires a non-empty `effects`/`body`"));
    }

    // Scope `current_ability.target_schema` to the reflexive trigger's own target
    // schema so child lowerers that inspect `ab.target_schema` (such as
    // `place_counters_on_targets`) observe the reflexive target contract rather
    // than the outer ability's empty schema.
    let scoped_ability = reflexive_target_schema
        .as_ref()
        .and_then(|ts| {
            ctx.current_ability.map(|ab| {
                let mut cloned = ab.clone();
                cloned.target_schema = Some(ts.clone());
                cloned
            })
        });
    let body_ctx = if let Some(ab) = scoped_ability.as_ref() {
        LoweringContext {
            current_ability: Some(ab),
            ..*ctx
        }
    } else {
        *ctx
    };

    let mut body = Vec::with_capacity(body_items.len());
    let paid_creature_power = body_items.iter().any(|node|
        node.pointer("/amount/origin").and_then(Value::as_str) == Some("reflexive_paid_creature_stat"));
    if paid_creature_power {
        body.push(lower_reflexive_sacrifice_damage(ctx, map, body_items, &reflexive_targets, &reflexive_target_groups)?);
    }
    let whole_subtype_batch = ctx.current_ability.is_some_and(|ab|
        !paid_creature_power && ab.has_capability("trigger.reflexive.energy_attacking_angel_result"));
    if whole_subtype_batch {
        body.push(lower_energy_attacking_subtype(ctx, map, &reflexive_targets, &reflexive_target_groups)?);
    }
    for (idx, item) in body_items.iter().enumerate().skip(if whole_subtype_batch || paid_creature_power { body_items.len() } else { 0 }) {
        if idx > 0 && is_paired_source_departure_return(&body_items[idx - 1], item) {
            continue;
        }
        let child_ctx = body_ctx.with_instruction_child(InstructionBranch::Then, idx);
        body.push(lower_instruction_with_groups(
            &child_ctx,
            item,
            &reflexive_targets,
            &reflexive_target_groups,
            derivatives,
        )?);
    }
    if body.is_empty() {
        return Err(err(
            "reflexive_program produced an empty executable body",
        ));
    }

    let op = Operation::ReflexiveTrigger {
        controller,
        target_schema_present,
        targets: reflexive_targets,
        target_groups: reflexive_target_groups,
        body,
        paid_x_binding,
        mechanic_ids,
    };
    op.validate()
        .map_err(|_| err("reflexive_program failed Operation::validate"))?;
    Ok(op)
}

fn lower_reflexive_sacrifice_damage(
    ctx: &LoweringContext<'_>, program: &Map<String, Value>, body: &[Value],
    targets: &[TargetRequirement], groups: &[TargetGroup],
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};
    use serde_json::json;
    let invalid = || err("paid creature damage requires its exact attack, sacrifice and reflexive target");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    let [damage] = body else { return Err(invalid()) };
    let doubled = match damage.pointer("/amount/double_for_subtype") {
        Some(Value::Null) => None,
        Some(value) if value.as_str() == Some("giant") => Some(np_card_program::artifacts::quantity::SacrificePowerSubtype::Giant),
        _ => return Err(invalid()),
    };
    let condition = json!({"field":"card","op":"eq","value":"$source.ref"});
    let (condition, target) = if doubled.is_some() {
        (condition, json!({"categories":["player","permanent"],"count":1,"predicate":"damageable",
            "zones":["player","battlefield"]}))
    } else {
        (json!({"all":[condition,{"field":"declared_attacker_total_power","op":"gte","value":6}]}),
            json!({"categories":["permanent"],"count":1,"types_any":["creature"],"zones":["battlefield"]}))
    };
    let expected = json!({"kind":"reflexive_trigger_program","schema_version":3,
        "mechanic_ids":["cr-120-damage","cr-115-targets","scalar-effect-amount"], "target_schema":target,
        "effects":[{"op":"damage","source":"$source","target":"$target.0",
            "amount":{"binding_id":null,"characteristic":"power","coefficient":1,"double_for_subtype":doubled,
                "history_fact":null,"kind":"scalar_effect_amount","origin":"reflexive_paid_creature_stat","schema_version":11}}]
    });
    if ability.event != "creature.attacks" || ability.active_zone != "battlefield"
        || ability.event_condition.as_ref() != Some(&condition) || !groups.is_empty() || targets.len()!=1
        || expected.as_object() != Some(program)
        || !["trigger.reflexive.selected_sacrifice","trigger.reflexive.fixed_action_result",
            "cost.sacrifice.another_fixed_resolution","damage.source.stack_current_or_lki"]
            .iter().all(|cap| ability.has_capability(cap))
        || !matches!(ability.effects.as_slice(), [payment] if payment["reflexive_program"] == expected
            && payment["op"] == "offer_optional_mana_payment" && payment["payment"]["kind"] == "sacrifice")
    {
        return Err(invalid());
    }
    Ok(Operation::DamageAmount { target:0,
        amount: AmountExpr::Captured(BoundAmountRef::ReflexiveSacrificedCreaturePower { double_for_subtype:doubled }),
    })
}

fn lower_energy_attacking_subtype(
    ctx: &LoweringContext<'_>, program: &Map<String, Value>,
    targets: &[TargetRequirement], groups: &[TargetGroup],
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::instruction::{CounterKind, CounterKeyword};
    use serde_json::json;

    let ability = ctx.current_ability.ok_or_else(|| err("missing attack energy source"))?;
    let expected = json!({
        "kind":"reflexive_trigger_program", "schema_version":2,
        "mechanic_ids":["cr-122-counters","cr-115-targets","flying","cr-611-continuous-effects"],
        "target_schema":{"categories":["permanent"],"combat_state":"attacking","count":1,
            "types_any":["creature"],"zones":["battlefield"]},
        "effects":[
            {"card":"$target.0","op":"place_counter_batch","placements":[
                {"amount":2,"counter":"+1/+1"},{"amount":1,"counter":"flying"}],"source":"$source"},
            {"card":"$target.0","op":"add_subtype","schema_version":3,"subtype":"angel"}
        ],
    });
    if !groups.is_empty() || targets.len() != 1 || expected.as_object() != Some(program)
        || ability.event != "creature.attacks" || ability.active_zone != "battlefield"
        || ability.event_condition != Some(json!({"field":"controller","op":"eq","value":"$source.controller"}))
        || !["trigger.reflexive.fixed_action_result","counter.producer.fixed_multikind_effect",
            "counter.characteristic.keyword","continuous.resolution.locked_creature_subtype_addition",
            "cost.energy.fixed_resolution_payment"].iter().all(|cap| ability.has_capability(cap))
        || !matches!(ability.effects.as_slice(), [payment] if payment == &json!({
            "op":"offer_optional_mana_payment","player":"$controller","schema_version":4,
            "payment":{"amount":3,"kind":"energy","predicate":null,"requirements":null,"schema_version":2},
            "reflexive_program":expected,
        }))
    {
        return Err(err("energy subtype result requires its exact attack trigger, price and target"));
    }
    Ok(Operation::AddCountersAndCreatureSubtype {
        target: 0, subtype: "angel".into(),
        placements: [(CounterKind::PlusOnePlusOne, 2), (CounterKind::Keyword(CounterKeyword::Flying), 1)],
    })
}


// Full reflexive + instruction/target tests (`parses_reflexive_program_v4_corpus_shapes_and_fails_closed`
// and `lowers_targeted_reflexive_program_v4_shapes`) stay in `np-lowering` because they invoke
// `instructions::lower_instruction_with_groups` and `targets::lower_targets`.
