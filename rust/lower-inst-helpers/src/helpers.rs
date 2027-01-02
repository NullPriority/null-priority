//! Shared validation, target/group, amount, and source-context helpers for instruction lowering.

use serde_json::{Map, Value};
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::cost::CostSpec;
use np_card_program::artifacts::instruction::RecipientRef;
use np_card_program::artifacts::object_predicate::ControllerRelation;
use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};
use np_card_program::artifacts::{AbilityKind, ManaCost};
use np_game_types::object::Zone;
use np_lower_costs::costs::MULTIKICKER_COST_HANDLER;
use np_lower_queries::predicates::lower_object_predicate_ext;
use np_lower_queries::quantities::{
    amount_binding_id, lower_amount_with_bindings, lower_largest_creature_type_group_amount,
    require_source_entry_x,
};
use np_lower_queries::quantities::paid_object_activation::{
    contains_paid_object_binding, lower_verified_paid_object_amount,
    validate_activation_paid_object_amount,
};
use np_lower_targets::targets::is_permanent_target_list;
use np_lowering_input::context::{
    LoweringContext, LoweringResult, as_u16, err, exact_keys, is_spell_source, req_field,
    str_field,
};
use np_lowering_input::input::AbilityIR;
pub use np_lowering_input::context::require_exact_instruction_fields as require_exact_keys;
pub use np_lowering_input::context::is_event_zone;

pub const COLOR_KEYS: [&str; 6] = ["W", "U", "B", "R", "G", "C"];

/// Caller-supplied hooks for the few upward checks in `np-lower-inst-helpers`
/// that depend on whole-spell cost compilation or trigger lowering in `np-lowering`.
#[derive(Clone, Copy)]
pub struct InstHelperHooks {
    pub spell_creature_stat:
        fn(&LoweringContext<'_>, &Value, i32) -> LoweringResult<Option<AmountExpr>>,
    pub paid_sacrifice_mana_value:
        fn(&LoweringContext<'_>, &Value) -> LoweringResult<Option<AmountExpr>>,
    pub lower_spell_cost:
        fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<Option<CostSpec>>,
    pub lower_trigger:
        fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<Option<AbilityKind>>,
    pub lower_day_night_toggle:
        fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<()>,
}

pub fn req_str<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a str> {
    req_field(map, key)?
        .as_str()
        .ok_or_else(|| err(format!("field `{key}` must be a string")))
}

pub fn req_bool(map: &Map<String, Value>, key: &str) -> LoweringResult<bool> {
    req_field(map, key)?
        .as_bool()
        .ok_or_else(|| err(format!("field `{key}` must be a boolean")))
}

pub fn req_array<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a Vec<Value>> {
    req_field(map, key)?
        .as_array()
        .ok_or_else(|| err(format!("field `{key}` must be an array")))
}

pub fn req_i32(map: &Map<String, Value>, key: &str) -> LoweringResult<i32> {
    as_i32(req_field(map, key)?).ok_or_else(|| err(format!("field `{key}` must be an i32 integer")))
}

pub fn req_positive_u32(map: &Map<String, Value>, key: &str) -> LoweringResult<u32> {
    as_positive_i32_as_u32(req_field(map, key)?)
        .ok_or_else(|| err(format!("field `{key}` must be a positive i32 integer")))
}

pub fn as_i32(val: &Value) -> Option<i32> {
    val.as_i64().and_then(|n| i32::try_from(n).ok())
}

pub fn as_positive_i32_as_u32(val: &Value) -> Option<u32> {
    let n = val.as_i64()?;
    if n > 0 && n <= i64::from(i32::MAX) {
        Some(n as u32)
    } else {
        None
    }
}

pub fn as_positive_u16(val: &Value) -> Option<u16> {
    let n = as_u16(val)?;
    (n > 0).then_some(n)
}

pub fn parse_mana_cost_map(map: &Map<String, Value>) -> LoweringResult<ManaCost> {
    if map.len() != 7 || !map.contains_key("GENERIC") {
        return Err(err(
            "mana cost requires exact keys W, U, B, R, G, C, GENERIC",
        ));
    }
    let generic = as_u16(&map["GENERIC"]).ok_or_else(|| err("mana cost GENERIC must be a u16"))?;
    let mut colored = [0u16; 6];
    for (idx, key) in COLOR_KEYS.iter().enumerate() {
        colored[idx] = map
            .get(*key)
            .and_then(as_u16)
            .ok_or_else(|| err(format!("mana cost `{key}` must be a u16")))?;
    }
    Ok(ManaCost { generic, colored })
}

pub fn parse_controller_relation(raw: &str) -> LoweringResult<ControllerRelation> {
    match raw {
        "any" => Ok(ControllerRelation::Any),
        "you" => Ok(ControllerRelation::ContextController),
        "opponents" => Ok(ControllerRelation::Opponent),
        other => Err(err(format!("unsupported controller relation `{other}`"))),
    }
}

pub fn resolve_addon_slot(ability: &AbilityIR, instance_id: &str) -> LoweringResult<u16> {
    let mut slot: u16 = 0;
    for handler in &ability.handlers {
        let Some(obj) = handler.as_object() else {
            continue;
        };
        if str_field(obj, "handler_id") == Some(MULTIKICKER_COST_HANDLER) {
            let matches = obj
                .get("multikicker")
                .or_else(|| obj.get("cost"))
                .or_else(|| obj.get("addon"))
                .and_then(Value::as_object)
                .and_then(|c| str_field(c, "instance_id"))
                == Some(instance_id);
            if matches {
                return Ok(slot);
            }
            slot = slot
                .checked_add(1)
                .ok_or_else(|| err("repeatable addon slot overflow"))?;
        }
    }
    Err(err(format!(
        "multikicker damage lacks its authenticated add-on slot for `{instance_id}`"
    )))
}

pub fn parse_target_slot_ref(raw: &str) -> Option<u8> {
    let rest = raw.strip_prefix("$target.")?;
    if rest.is_empty() || !rest.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    if rest.len() > 1 && rest.starts_with('0') {
        return None;
    }
    rest.parse::<u8>().ok()
}

pub fn is_target_info_ref(map: &Map<String, Value>, kind: &str) -> bool {
    exact_keys(map, &["index", "kind", "schema_version"])
        && as_u16(&map["index"]) == Some(0)
        && str_field(map, "kind") == Some(kind)
        && as_u16(&map["schema_version"]) == Some(1)
}

pub fn is_exile_permanent_target0(val: &Value) -> bool {
    val.as_object().is_some_and(|m| {
        exact_keys(m, &["op", "card"])
            && str_field(m, "op") == Some("exile_permanent")
            && str_field(m, "card") == Some("$target.0")
    })
}

pub fn is_opponents_player_group(val: &Value) -> bool {
    val.as_object().is_some_and(|m| {
        exact_keys(m, &["kind", "relation"])
            && str_field(m, "kind") == Some("players")
            && str_field(m, "relation") == Some("opponents")
    })
}

pub fn is_all_players_group(val: &Value) -> bool {
    val.as_object().is_some_and(|m| {
        exact_keys(m, &["kind", "relation"])
            && str_field(m, "kind") == Some("players")
            && str_field(m, "relation") == Some("all")
    })
}

pub fn is_player_target_list(targets: &[TargetRequirement]) -> bool {
    matches!(
        targets,
        [TargetRequirement::Player] | [TargetRequirement::OpponentPlayer]
    )
}

pub fn is_graveyard_target_list(targets: &[TargetRequirement]) -> bool {
    matches!(
        targets,
        [TargetRequirement::OwnGraveyard { .. }] | [TargetRequirement::AnyGraveyard { .. }]
    ) || is_graveyard_object_target(targets)
}

pub fn json_mentions_target(map: &Map<String, Value>) -> bool {
    fn value_mentions(val: &Value) -> bool {
        match val {
            Value::String(s) => s.starts_with("$target"),
            Value::Array(items) => items.iter().any(value_mentions),
            Value::Object(obj) => obj.values().any(value_mentions),
            _ => false,
        }
    }
    map.values().any(value_mentions)
}

pub fn is_damageable_group(group: &Map<String, Value>) -> bool {
    str_field(group, "predicate") == Some("damageable")
        && group
            .get("categories")
            .and_then(Value::as_array)
            .is_some_and(|a| {
                a.len() == 2
                    && a[0].as_str() == Some("player")
                    && a[1].as_str() == Some("permanent")
            })
        && group
            .get("zones")
            .and_then(Value::as_array)
            .is_some_and(|a| {
                a.len() == 2
                    && a[0].as_str() == Some("player")
                    && a[1].as_str() == Some("battlefield")
            })
}

pub fn is_basic_land_selector(selector: &Map<String, Value>) -> bool {
    exact_keys(selector, &["supertypes", "types"])
        && is_single_str_array(&selector["supertypes"], "basic")
        && is_single_str_array(&selector["types"], "land")
}

pub fn single_str_array(val: &Value) -> Option<&str> {
    let arr = val.as_array()?;
    (arr.len() == 1).then(|| arr[0].as_str()).flatten()
}

pub fn is_single_str_array(val: &Value, expected: &str) -> bool {
    single_str_array(val) == Some(expected)
}

pub fn is_permanent_or_alternatives_target_list(
    targets: &[TargetRequirement],
    schema_version: u16,
) -> bool {
    is_permanent_target_list(targets)
        || (schema_version >= 6
            && matches!(
                targets,
                [TargetRequirement::ObjectAlternatives { predicates }]
                    if !predicates.is_empty()
                        && predicates.iter().all(|p| p.zones == [Zone::Battlefield])
            ))
}

pub fn is_battlefield_object_target(targets: &[TargetRequirement]) -> bool {
    matches!(
        targets,
        [TargetRequirement::Object { predicate }] if predicate.zones == [Zone::Battlefield]
    )
}

pub fn is_graveyard_object_target(targets: &[TargetRequirement]) -> bool {
    matches!(
        targets,
        [TargetRequirement::Object { predicate }] if predicate.zones == [Zone::Graveyard]
    )
}

pub fn lower_battlefield_group(
    raw: &Value,
    destruction: bool,
    schema_version: u16,
) -> LoweringResult<RecipientRef> {
    let group = raw
        .as_object()
        .ok_or_else(|| err("scoped permanent set must be an object"))?;
    let has_v6_exclude_source =
        !destruction && schema_version >= 6 && group.contains_key("exclude_source");
    let expected = if destruction {
        &[
            "controller_relation",
            "target_controller",
            "query",
            "exclude_source",
        ][..]
    } else if has_v6_exclude_source {
        &[
            "controller_relation",
            "target_controller",
            "query",
            "kind",
            "exclude_source",
        ][..]
    } else {
        &["controller_relation", "target_controller", "query", "kind"][..]
    };
    require_exact_keys(group, expected)?;
    if !group["target_controller"].is_null() {
        return Err(err("scoped permanent set requires null target_controller"));
    }
    let raw_relation = req_str(group, "controller_relation")?;
    let relation = if !destruction && schema_version >= 6 && raw_relation == "actor" {
        ControllerRelation::ContextController
    } else {
        parse_controller_relation(raw_relation)?
    };
    let exclude_source = if destruction {
        req_bool(group, "exclude_source")?
    } else {
        if str_field(group, "kind") != Some("permanents") {
            return Err(err("scoped permanent set requires `kind: \"permanents\"`"));
        }
        if has_v6_exclude_source {
            req_bool(group, "exclude_source")?
        } else {
            false
        }
    };
    let allow_v6 = !destruction && schema_version >= 6;
    let predicate = lower_object_predicate_ext(
        &group["query"],
        Some(&[Zone::Battlefield]),
        Some(relation),
        Some(exclude_source),
        schema_version,
        allow_v6,
        allow_v6,
        allow_v6,
    )?;
    Ok(RecipientRef::Battlefield { predicate })
}

/// Match a single verified add-on carrier on the resolving face. The
/// permanent trigger consumes the linked cast, not a fresh payment.
fn multikicker_amount(ctx: &LoweringContext<'_>, raw: &Value, role: &str) -> LoweringResult<Option<AmountExpr>> {
    if raw.get("origin").and_then(Value::as_str) != Some("multikicker_count") {
        return Ok(None);
    }
    let ability = require_ability(ctx)?;
    let etb = ability.event == "permanent.enter.self" && ability.active_zone == "battlefield";
    if ctx.schema_version < 6 || !(is_spell_source(ctx) || etb)
        || !ctx.has_capability("quantity_expression.multikicker_count")
        || !ctx.has_capability("quantity_expression.declared_effect_amount")
        || !ctx.has_capability("quantity_expression.scalar_effect_amount")
        || !ctx.has_capability("casting.multikicker.fixed_mana")
        || raw.get("kind").and_then(Value::as_str) != Some("scalar_effect_amount")
    {
        return Err(err("unverified repeatable payment authority"));
    }
    let mut bound = None;
    for carrier in ctx.program.abilities.iter().filter(|a| ctx.is_current_face(a)) {
        if let Some(addon) = np_lower_cost_rules::costs::repeatable_addon(ctx, carrier)? {
            let [handler] = carrier.handlers.as_slice() else { return Err(err("ambiguous add-on carrier")); };
            let declared = handler.get("multikicker").ok_or_else(|| err("missing add-on term"))?;
            if bound.replace((addon.slot, declared)).is_some() {
                return Err(err("ambiguous repeated add-on"));
            }
        }
    }
    let doubled = raw.get("coefficient").and_then(Value::as_i64) == Some(2);
    if !matches!((etb, role, doubled),
        (false, "draw", false) | (true, "quantity", false) | (true, "life gain", true))
    {
        return Err(err("multikicker amount differs from its bound result"));
    }
    let mut checked = raw.clone();
    if doubled && etb { checked["coefficient"] = Value::from(1); }
    let amount = lower_amount_with_bindings(&checked, None, bound, ctx.schema_version)?;
    if doubled {
        Ok(Some(AmountExpr::Adjusted {
            expr: Box::new(amount),
            arithmetic: np_card_program::artifacts::quantity::AmountArithmetic {
                multiplier: 2, ..Default::default()
            },
        }))
    } else {
        Ok(Some(amount))
    }
}

pub fn lower_batch_amount(
    ctx: &LoweringContext<'_>,
    val: &Value,
    field: &str,
    hooks: &InstHelperHooks,
) -> LoweringResult<AmountExpr> {
    if !val.is_object() {
        let fixed = as_positive_i32_as_u32(val)
            .ok_or_else(|| err("scoped effect requires a positive fixed amount"))?;
        return Ok(AmountExpr::Fixed(fixed as i32));
    }
    if field == "quantity" && let Some(amount) = multikicker_amount(ctx, val, field)? {
        return Ok(amount);
    }
    if field == "quantity"
        && let Some(stat) = (hooks.spell_creature_stat)(ctx, val, 1)?
    {
        return Ok(stat);
    }
    if let Some(amount) = lower_largest_creature_type_group_amount(ctx, val)? {
        return Ok(amount);
    }
    let amount = lower_verified_paid_object_amount(ctx, val)?;
    match &amount {
        AmountExpr::Captured(BoundAmountRef::AnnouncedX) => require_announced_x(ctx, hooks)?,
        AmountExpr::Captured(BoundAmountRef::SourceEntryX) if field == "quantity" => {
            require_source_entry_x(ctx)?;
        }
        AmountExpr::Adjusted { expr, .. }
            if field == "quantity" && matches!(expr.as_ref(), AmountExpr::Captured(BoundAmountRef::SourceEntryX)) =>
        {
            require_source_entry_x(ctx)?;
        }
        AmountExpr::Captured(BoundAmountRef::CastManaColorCount) => {
            if ctx.schema_version < 6 || !is_spell_source(ctx) {
                return Err(err(
                    "batch cast_mana_color_count requires a schema-v6 resolving spell",
                ));
            }
        }
        AmountExpr::Captured(BoundAmountRef::CommittedEventAmount) => {
            let is_v6_counter_put = ctx.schema_version >= 6
                && is_event_zone(ctx, "counter.put", "battlefield");
            if !is_v6_damage_trigger(ctx) && !is_v6_counter_put {
                return Err(err(
                    "batch committed_event_amount requires a V6+ battlefield damage or counter.put trigger",
                ));
            }
        }
        AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic { .. }) => {
            if !is_v6_event_object_trigger(ctx) {
                return Err(err(
                    "batch event_object_characteristic requires a V6+ battlefield event-object trigger",
                ));
            }
        }
        AmountExpr::Adjusted { expr, arithmetic }
            if ctx.schema_version >= 6
                && field == "quantity"
                && val.get("kind").and_then(Value::as_str) == Some("cast_x_effect_amount")
                && val.get("schema_version").and_then(Value::as_u64) == Some(2)
                && matches!(expr.as_ref(), AmountExpr::Captured(BoundAmountRef::AnnouncedX))
                && arithmetic.multiplier == 2
                && arithmetic.offset == 0
                && arithmetic.divisor.is_none()
                && arithmetic.rounding.is_none() => require_announced_x(ctx, hooks)?,
        // The quantity decoder checks the descriptor version, exact keys, and +1.
        // Keep this adjustment local to the cast-history copy batch.
        AmountExpr::Adjusted { expr, .. }
            if ctx.schema_version >= 6
                && field == "quantity"
                && is_event_zone(ctx, "step.begin", "battlefield")
                && ctx.has_capability("token.creation.cast_history.copy_batch")
                && val.get("kind").and_then(Value::as_str)
                    == Some("controller_instant_sorcery_cast_count_plus_one")
                && matches!(expr.as_ref(), AmountExpr::PublicQuery { .. })
                && ctx.current_ability.is_some_and(|ability| {
                    matches!(ability.effects.as_slice(), [node]
                        if node.get("op").and_then(Value::as_str) == Some("create_token")
                            && node.get("quantity") == Some(val)
                            && node.pointer("/copy_spec/origin").and_then(Value::as_str)
                                == Some("target"))
                }) => {}
        AmountExpr::Adjusted { .. } if contains_event_object_binding(&amount) => {
            if !is_v6_event_object_trigger(ctx) {
                return Err(err(
                    "batch event_object_characteristic requires a V6+ battlefield event-object trigger",
                ));
            }
        }
        AmountExpr::Captured(BoundAmountRef::PaidObject { .. }) => {
            validate_activation_paid_object_amount(ctx, &amount, field)?;
        }
        AmountExpr::Captured(BoundAmountRef::PaidRevealedCreature { .. })
            if is_spell_source(ctx) && has_all_caps(ctx, &["casting.additional_cost.fixed_reveal",
                "quantity_expression.paid_revealed_creature"]) => {}
        AmountExpr::Adjusted { .. } if contains_paid_object_binding(&amount) => {
            validate_activation_paid_object_amount(ctx, &amount, field)?;
        }
        AmountExpr::Adjusted { .. }
            if field == "quantity"
                && ctx.schema_version >= 6
                && is_spell_source(ctx)
                && np_lower_queries::quantities::is_named_graveyard_batch(&amount) => {}
        AmountExpr::SourceStat { .. } | AmountExpr::PublicQuery { .. } => {}
        _ => {
            return Err(err(
                "batch requires a source stat, public query, cast mana color count, committed event amount, event object characteristic, paid activation stat, or announced X",
            ));
        }
    }
    if let Some(binding) = amount_binding_id(val)? {
        let ability = require_ability(ctx)?;
        let count_same = ability
            .effects
            .iter()
            .filter_map(|e| e.as_object()?.get(field))
            .filter(|a| amount_binding_id(a).ok().flatten() == Some(binding))
            .count();
        if count_same != 1 {
            return Err(err("batch amount does not have one closed binding"));
        }
    }
    Ok(amount)
}

pub fn lower_life_amount(
    ctx: &LoweringContext<'_>,
    val: &Value,
    hooks: &InstHelperHooks,
) -> LoweringResult<AmountExpr> {
    if !val.is_object() {
        let fixed = as_positive_i32_as_u32(val)
            .ok_or_else(|| err("lose_life requires a positive fixed amount"))?;
        return Ok(AmountExpr::Fixed(fixed as i32));
    }
    let amount = lower_amount_with_bindings(val, None, None, ctx.schema_version)?;
    match &amount {
        AmountExpr::Captured(BoundAmountRef::AnnouncedX) => require_announced_x(ctx, hooks)?,
        AmountExpr::Captured(BoundAmountRef::CastManaColorCount)
            if ctx.schema_version >= 6 && is_spell_source(ctx)
                && ctx.has_capability("quantity_expression.spent_mana_color_count") => {}
        AmountExpr::SourceStat { .. }
        | AmountExpr::PublicQuery { .. }
        | AmountExpr::FractionOfSubject { .. } => {}
        _ => {
            return Err(err(
                "lose_life requires a fixed, source stat, public query, or fraction-of-subject amount",
            ));
        }
    }
    Ok(amount)
}

pub fn lower_unbound_positive_amount(
    ctx: &LoweringContext<'_>,
    val: &Value,
    label: &str,
    hooks: &InstHelperHooks,
) -> LoweringResult<AmountExpr> {
    if matches!(label, "draw" | "life gain") && is_spell_source(ctx)
        && let Some(value) = (hooks.paid_sacrifice_mana_value)(ctx, val)?
    {
        return Ok(value);
    }
    if matches!(label, "draw" | "life gain") {
        if let Some(amount) = multikicker_amount(ctx, val, label)? {
            return Ok(amount);
        }
        if ctx.schema_version >= 6 && val.get("coefficient").and_then(Value::as_i64) == Some(1) {
            let bound = match val.get("origin").and_then(Value::as_str) {
                Some("target_player_hand_count") if ctx.has_capability("target.revalidate_resolution")
                    && ctx.has_capability("quantity_expression.target_player_hand_count") => true,
                Some("cast_mana_color_count") if is_spell_source(ctx)
                    && ctx.has_capability("quantity_expression.spent_mana_color_count") => true,
                _ => false,
            };
            if bound {
                let amount = lower_amount_with_bindings(val, None, None, ctx.schema_version)?;
                if matches!(amount, AmountExpr::Captured(
                    BoundAmountRef::TargetPlayerHandCount { slot: 0 } | BoundAmountRef::CastManaColorCount))
                {
                    return Ok(amount);
                }
                return Err(err("unexpected dynamic hand or mana amount"));
            }
        }
    }
    if matches!(label, "draw" | "life gain")
        && let Some(stat) = (hooks.spell_creature_stat)(ctx, val, 1)?
    {
        return Ok(stat);
    }
    let amount = lower_amount_with_bindings(val, None, None, ctx.schema_version)?;
    validate_unbound_amount(ctx, &amount, label, hooks)?;
    if matches!(amount, AmountExpr::Fixed(v) if v <= 0) {
        return Err(err(format!("{label} amount must be positive")));
    }
    Ok(amount)
}

fn validate_unbound_amount(
    ctx: &LoweringContext<'_>,
    amount: &AmountExpr,
    label: &str,
    hooks: &InstHelperHooks,
) -> LoweringResult<()> {
    match amount {
        AmountExpr::Fixed(_) | AmountExpr::SourceStat { .. } | AmountExpr::PublicQuery { .. } => {
            Ok(())
        }
        AmountExpr::Captured(BoundAmountRef::AnnouncedX) => require_announced_x(ctx, hooks),
        AmountExpr::Captured(BoundAmountRef::PaidRevealedCreature { .. })
            if is_spell_source(ctx) && has_all_caps(ctx, &["casting.additional_cost.fixed_reveal",
                "quantity_expression.paid_revealed_creature"]) => Ok(()),
        AmountExpr::Adjusted { expr, .. } => validate_unbound_amount(ctx, expr, label, hooks),
        _ => Err(err(format!(
            "{label} requires a fixed, source stat, public query, or announced X amount"
        ))),
    }
}

pub fn require_announced_x(
    ctx: &LoweringContext<'_>,
    hooks: &InstHelperHooks,
) -> LoweringResult<()> {
    if !is_spell_source(ctx) {
        return Err(err("announced X amount requires a resolving spell"));
    }
    if ctx.schema_version >= 6
        && let Some(ability) = ctx.current_ability
        && (ability.has_capability("casting.additional_cost.announced_x_graveyard_exile")
            || ability.has_capability("casting.additional_cost.announced_x_hand_discard"))
        && (hooks.lower_spell_cost)(ctx, ability)?
            .is_some_and(|cost| cost.has_announced_x_discard()
                || (ability.has_capability("casting.additional_cost.announced_x_graveyard_exile")
                    && cost.announced_x_objects))
    {
        return Ok(());
    }
    if !ctx.active_printed_mana_cost().is_some_and(|cost| cost.contains("{X}")) {
        return Err(err("announced X amount requires an {X} printed mana cost"));
    }
    Ok(())
}

pub fn require_single_sacrifice_cost(ctx: &LoweringContext<'_>) -> LoweringResult<()> {
    let ability = require_ability(ctx)?;
    let has_sac = ability
        .cost_schema
        .as_ref()
        .and_then(Value::as_object)
        .and_then(|c| c.get("objects"))
        .and_then(Value::as_array)
        .is_some_and(|objs| {
            objs.len() == 1
                && objs[0].as_object().and_then(|o| str_field(o, "kind")) == Some("sacrifice")
        });
    if !has_sac {
        return Err(err(
            "paid damage requires its one declared creature sacrifice cost",
        ));
    }
    Ok(())
}

pub fn require_ability<'a>(ctx: &'a LoweringContext<'_>) -> LoweringResult<&'a AbilityIR> {
    ctx.current_ability
        .ok_or_else(|| err("instruction lacks its checked source ability"))
}

const V6_DAMAGE_TRIGGER_EVENTS: &[(&str, &str)] = &[
    ("damage.dealt.self", "battlefield"),
    ("damage.dealt", "battlefield"),
    ("damage.received", "battlefield"),
    ("combat.damage.received", "battlefield"),
];

fn contains_event_object_binding(amount: &AmountExpr) -> bool {
    match amount {
        AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic { .. }) => true,
        AmountExpr::Adjusted { expr, .. } => contains_event_object_binding(expr),
        _ => false,
    }
}

fn is_v6_event_object_trigger(ctx: &LoweringContext<'_>) -> bool {
    ctx.schema_version >= 6
        && ctx.current_ability.is_some_and(|ab| {
            ab.active_zone == "battlefield"
                && matches!(
                    ab.event.as_str(),
                    "creature.dies"
                        | "creature.enter"
                        | "permanent.enter"
                        | "permanent.leaves"
                        | "creature.leaves"
                        | "creature.attacks"
                        | "permanent.taps"
                        | "spell.cast"
                )
        })
}

pub fn is_v6_damage_trigger(ctx: &LoweringContext<'_>) -> bool {
    ctx.schema_version >= 6
        && ctx.current_ability.is_some_and(|ab| {
            V6_DAMAGE_TRIGGER_EVENTS.contains(&(ab.event.as_str(), ab.active_zone.as_str()))
        })
}

fn require_event_zone_in(
    ctx: &LoweringContext<'_>,
    allowed: &[(&str, &str)],
) -> LoweringResult<()> {
    let ab = require_ability(ctx)?;
    if allowed.contains(&(ab.event.as_str(), ab.active_zone.as_str())) {
        Ok(())
    } else {
        Err(err(format!(
            "instruction event/zone ({}, {}) is not admitted",
            ab.event, ab.active_zone
        )))
    }
}

pub fn require_event_zone_or_v6_damage(
    ctx: &LoweringContext<'_>,
    allowed: &[(&str, &str)],
) -> LoweringResult<()> {
    if is_v6_damage_trigger(ctx) {
        return Ok(());
    }
    require_event_zone_in(ctx, allowed)
}

/// Require the ordinary Expend subscription before enabling its qualified leaves.
pub fn is_single_expend_source(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    hooks: &InstHelperHooks,
) -> LoweringResult<bool> {
    use np_card_program::artifacts::TriggerEvent;
    use np_card_program::event_spec::Timing;
    let Some(ability) = ctx.current_ability else { return Ok(false); };
    if ability.event != "spell.mana_paid" || !targets.is_empty() || ability.target_schema.is_some()
        || ability.effects.len() != 1 || ability.effects[0].as_object() != Some(map)
        || ctx.has_instruction_children()
    {
        return Ok(false);
    }
    Ok(matches!((hooks.lower_trigger)(ctx, ability)?,
        Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) })
            if matches!(sub.timing, Timing::Expend { .. })))
}

pub fn require_resolving_source(
    ctx: &LoweringContext<'_>,
    allow_self_entry: bool,
    allow_activated: bool,
    hooks: &InstHelperHooks,
) -> LoweringResult<()> {
    const ENTRY_OR_CAST: &[&str] = &[
        "spell.cast",
        "creature.enter",
        "creature.dies",
        "creature.dies.self",
        "land.enter",
    ];
    const V6_OCCURRENCE_EVENTS: &[&str] = &[
        "permanent.enter",
        "artifact.enter",
        "permanent.leave",
        "permanent.leave.self",
        "permanent.graveyard",
        "permanent.graveyard.self",
        "permanent.sacrificed",
        "permanent.sacrificed.self",
        "permanent.tap",
        "permanent.tapped_for_mana",
        "permanent.turned_face_up",
        "creature.attacks",
        "creature.blocks",
        "creature.becomes_blocked",
        "creature.becomes_blocked_by",
        "damage.dealt",
        "damage.dealt.self",
        "damage.received",
        "combat.damage.received",
        "counter.put",
        "step.begin",
        "card.drawn",
        "card.second_draw",
        "card.discarded.batch",
        "card.discarded",
        "card.leave_graveyard",
        "card.enter_graveyard",
        "land.played",
        "creature.exploits.self",
        "object.became_target",
        "life.gained",
    ];
    let ab = require_ability(ctx)?;
    if ab.event == "resolve" && ab.active_zone == "stack"
        || np_lower_layouts::layouts_extra::has_checked_room_unlock(ctx)
    {
        return Ok(());
    }
    if ab.event == "game.day_night.changed" {
        return (hooks.lower_day_night_toggle)(ctx, ab);
    }
    let has_occurrence_coverage = ab.has_coverage("current_ability_fragment_required")
        || (ctx.schema_version >= 6 && ab.has_coverage("granted_triggered_ability"));
    if ab.active_zone == "battlefield"
        && has_occurrence_coverage
        && (ENTRY_OR_CAST.contains(&ab.event.as_str())
            || (ctx.schema_version >= 6
                && (V6_OCCURRENCE_EVENTS.contains(&ab.event.as_str())
                    || ab.event.starts_with("saga.chapter."))))
    {
        return Ok(());
    }
    if allow_self_entry
        && ctx.schema_version >= 4
        && ab.event == "permanent.enter.self"
        && ab.active_zone == "battlefield"
        && (ctx.has_capability("trigger.event.normalized_zone_change")
            || (ctx.schema_version >= 6 && ab.has_coverage("current_ability_fragment_required")))
    {
        return Ok(());
    }
    if allow_self_entry
        && ctx.schema_version >= 6
        && matches!(ab.event.as_str(), "spell.cast.self" | "spell.cast")
        && ab.active_zone == "stack"
        && (ab.has_coverage("trigger-event-normalized-spell-cast")
            || ab.has_coverage("current_ability_fragment_required"))
    {
        return Ok(());
    }
    if allow_activated
        && ctx.schema_version >= 6
        && ab.event == "activate"
        && (ab.active_zone == "battlefield"
            || (ab.active_zone == "hand"
                && ab.cost_schema
                    .as_ref()
                    .and_then(|c| c.get("discard_source"))
                    .and_then(Value::as_bool)
                    == Some(true)))
    {
        return Ok(());
    }
    if ctx.schema_version >= 6 && ab.event == "card.cycled.self" && ab.active_zone == "hand" {
        return Ok(());
    }
    Err(err(
        "scoped effect requires a resolving spell or admitted occurrence source frame",
    ))
}

pub fn is_admitted_targeted_damage_source(ctx: &LoweringContext<'_>) -> bool {
    if ctx.schema_version == 1 {
        return true;
    }
    let Some(ab) = ctx.current_ability else {
        return false;
    };
    if is_spell_source(ctx)
        || (ctx.has_capability("damage.source.stack_current_or_lki")
            && np_lower_layouts::layouts_extra::has_checked_room_unlock(ctx))
    {
        return true;
    }
    if ctx.schema_version >= 6
        && ab.event == "activate"
        && ab.active_zone == "battlefield"
        && ctx.has_capability("damage.source.stack_current_or_lki")
    {
        return true;
    }
    if ctx.schema_version >= 3 && ab.event == "activate" && ab.active_zone == "battlefield" {
        if let Some(costs) = ab.cost_schema.as_ref().and_then(Value::as_object) {
            if ctx.schema_version >= 5
                && ctx.has_capability("activation.selected_zone_change.fixed")
                && costs
                    .get("choices")
                    .and_then(Value::as_array)
                    .is_some_and(|c| c.len() == 1)
            {
                return true;
            }
            let mana_zero = costs
                .get("mana")
                .and_then(Value::as_object)
                .is_some_and(|m| m.values().all(|v| v.as_u64() == Some(0)));
            let tap_or_sac = costs.get("tap_source").and_then(Value::as_bool) == Some(true)
                || costs.get("sacrifice_source").and_then(Value::as_bool) == Some(true);
            return mana_zero && tap_or_sac;
        }
        return false;
    }
    if ctx.schema_version >= 6
        && ab.event == "card.discarded.opponent_effect.self"
        && ab.active_zone == "public_discard_destination"
        && ab.has_capability("trigger.source.opponent_effect_discard")
        && ab.has_capability("zone.discard.typed_cause")
        && ab.has_capability("damage.source.stack_current_or_lki")
    {
        return true;
    }
    if ctx.schema_version >= 5
        && ab.event == "creature.dies.self"
        && ab.active_zone == "battlefield"
        && ctx.has_capability("damage.source.stack_current_or_lki")
    {
        return true;
    }
    ab.event == "permanent.enter.self"
        && ab.active_zone == "battlefield"
        && ab.event_condition.is_none()
        && ab.has_coverage("current_ability_fragment_required")
}

pub fn has_all_caps(ctx: &LoweringContext<'_>, caps: &[&str]) -> bool {
    caps.iter().all(|cap| ctx.has_capability(cap))
}

#[cfg(test)]
mod copy_batch_tests {
    use super::*;
    use np_lowering_input::input::{CardProgram, CardRecord};
    use serde_json::json;

    const TEST_HOOKS: InstHelperHooks = InstHelperHooks {
        spell_creature_stat: |_, _, _| Ok(None),
        paid_sacrifice_mana_value: |_, _| Ok(None),
        lower_spell_cost: |_, _| Ok(None),
        lower_trigger: |_, _| Ok(None),
        lower_day_night_toggle: |_, _| Err(err("unused day_night_toggle hook")),
    };

    #[test]
    fn cast_history_adjustment_requires_target_copy_batch() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let qty = json!({"kind":"controller_instant_sorcery_cast_count_plus_one","schema_version":1});
        let mut ability = AbilityIR {
            event: "step.begin".into(),
            active_zone: "battlefield".into(),
            capability_dependencies: vec!["token.creation.cast_history.copy_batch".into()],
            effects: vec![json!({"op":"create_token","quantity":qty,"copy_spec":{"origin":"target"}})],
            ..AbilityIR::default()
        };
        let lower = |ab: &AbilityIR, version, field: &str| {
            let mut ctx = LoweringContext::new(&record, &program, version);
            ctx.current_ability = Some(ab);
            lower_batch_amount(&ctx, &ab.effects[0]["quantity"], field, &TEST_HOOKS)
        };
        assert!(matches!(lower(&ability, 6, "quantity"), Ok(AmountExpr::Adjusted { .. })));
        assert!(lower(&ability, 5, "quantity").is_err());
        assert!(lower(&ability, 6, "amount").is_err());
        ability.effects[0]["copy_spec"]["origin"] = json!("source");
        assert!(lower(&ability, 6, "quantity").is_err());
        ability.effects[0]["copy_spec"]["origin"] = json!("target");
        ability.effects[0]["quantity"]["extra"] = json!(true);
        assert!(lower(&ability, 6, "quantity").is_err());
        ability.effects[0]["quantity"] = qty;
        ability.capability_dependencies.clear();
        assert!(lower(&ability, 6, "quantity").is_err());
    }
}
