//! Wave 9 closed lowering helpers for remaining damage, modifier, stat, and scoped-effect opcodes.
//!
//! Covers every shape representable on existing `Operation::*` variants and fails closed with exact
//! gap messages for shapes requiring new runtime/artifact primitives:
//!
//! - `modify_stats` / `modify_stats_until_end_of_turn` / `modify_source` /
//!   `apply_source_characteristics_until_end_of_turn`
//!   -> [`Operation::ModifySource`] / [`Operation::ModifyTarget`]
//!   (fails closed on dynamic `power`/`toughness` on `ModifySource`/`ModifyTarget`, P/T switch,
//!    stat multiplier, `$event.permanent_object`, `source_attachment`, `base_power`/`base_toughness`,
//!    `set_card_types`/`set_subtypes`, `set_colors`, `remove_keywords`, `permission`, `ability_fragments`).
//! - `modify_selection` / `modify_all_matching_permanents_until_end_of_turn`
//!   -> [`Operation::ModifySelection`] / [`Operation::ModifySelectionDynamic`]
//!   (fails closed on non-empty target slots, asymmetric dynamic P/T, and unsupported amounts).
//! - `grant_keyword` / `grant_keyword_until_end_of_turn`
//!   -> [`Operation::ModifyTarget`] / [`Operation::ModifySource`]
//!   (supports optional closed `target_condition` with `has_any_counter: false` and one query).
//! - `damage`
//!   -> [`Operation::Damage`] / [`Operation::DamageAmount`] / [`Operation::DamageTo`]
//!   (fails closed on `death_exile_scope`, `$context.player`, `$target.current_controller.0`, and
//!    unadmitted source frames).
//! - `damage_each_opponent` / `damage_each_creature` / `damage_batch` / `damage_fixed_set`
//!   -> [`Operation::DamageBatch`]
//!   (fails closed on `fixed_target_controller_damage`, `fixed_target_role_damage`, and allocated
//!    damage riders).
//! - `grant_ability` / `grant_ability_fragment` / `change_type` / `set_color` / `set_base_pt` /
//!   `scoped_effect`: closed fail-closed diagnostics identifying the exact missing primitive.
//!
//! All handlers match the `instructions.rs::Handler` signature:
//! `fn(&LoweringContext<'_>, &Map<String, Value>, &[TargetRequirement], &mut Vec<TokenDefinition>) -> LoweringResult<Operation>`.

use serde_json::{Map, Value};
use std::collections::BTreeSet;

use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::instruction::Operation;
use crate::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use crate::game::artifacts::recipient::{DamageBatch, RecipientRef};
use crate::game::artifacts::{CardType, Keyword, TokenDefinition};
use crate::game::layers::Modifier;
use crate::game::state::Zone;

use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_i32, keyword_from_name,
};
use super::input::AbilityIR;
use super::predicates::lower_object_predicate_ext;
use super::quantities::{
    lower_amount_with_bindings, lower_modifier_keywords, lower_paired_stat_aggregate,
};

fn err(msg: impl Into<String>) -> LoweringError {
    LoweringError::native(msg)
}

fn require_ability<'a>(ctx: &LoweringContext<'a>) -> LoweringResult<&'a AbilityIR> {
    ctx.current_ability
        .ok_or_else(|| err("effect lowering requires an active ability context"))
}

fn require_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> LoweringResult<()> {
    if map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k)) {
        Ok(())
    } else {
        Err(err(format!(
            "unexpected instruction fields: got {:?}, expected {:?}",
            map.keys().collect::<BTreeSet<_>>(),
            expected
        )))
    }
}

fn str_field<'a>(map: &'a Map<String, Value>, key: &str) -> Option<&'a str> {
    map.get(key).and_then(Value::as_str)
}

fn req_str<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a str> {
    str_field(map, key).ok_or_else(|| err(format!("field `{key}` must be a string")))
}

fn req_field<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| err(format!("missing required field `{key}`")))
}

fn req_array<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a [Value]> {
    req_field(map, key)?
        .as_array()
        .map(Vec::as_slice)
        .ok_or_else(|| err(format!("field `{key}` must be an array")))
}

fn as_i32(value: &Value) -> Option<i32> {
    value
        .as_i64()
        .and_then(|v| i32::try_from(v).ok())
}

fn as_positive_u32(value: &Value) -> Option<u32> {
    value
        .as_i64()
        .filter(|&v| v > 0)
        .and_then(|v| u32::try_from(v).ok())
}

fn has_all_caps(ctx: &LoweringContext<'_>, caps: &[&str]) -> bool {
    caps.iter().all(|cap| ctx.has_capability(cap))
}

fn is_spell_source(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability
        .is_some_and(|ab| ab.event == "resolve" && ab.active_zone == "stack")
}

fn is_event_zone(ctx: &LoweringContext<'_>, event: &str, zone: &str) -> bool {
    ctx.current_ability
        .is_some_and(|ab| ab.event == event && ab.active_zone == zone)
}

fn require_announced_x(ctx: &LoweringContext<'_>) -> LoweringResult<()> {
    let ab = require_ability(ctx)?;
    if ab.has_coverage("announced_x")
        || ctx.has_capability("quantity_expression.declared_effect_amount")
    {
        Ok(())
    } else {
        Err(err("announced X operand lacks declared effect amount capability"))
    }
}

fn build_modifier(power: i32, toughness: i32, keywords: Vec<Keyword>) -> LoweringResult<Modifier> {
    let modifier = Modifier {
        power,
        toughness,
        keywords,
    };
    if !modifier.is_valid() {
        return Err(err("modifier must change stats or grant unique keywords"));
    }
    Ok(modifier)
}

fn parse_single_keyword(name: &str, schema_version: u16) -> LoweringResult<Keyword> {
    let kw = keyword_from_name(name)
        .ok_or_else(|| err(format!("unsupported modifier keyword `{name}`")))?;
    if schema_version < 6 && kw.requires_v6() {
        return Err(err(format!("keyword `{name}` requires schema version 6+")));
    }
    if schema_version < 4 && kw == Keyword::Shroud {
        return Err(err("keyword `Shroud` requires schema version 4+"));
    }
    Ok(kw)
}

fn optional_modifier_keywords(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<Vec<Keyword>> {
    match map.get("keywords") {
        Some(Value::Null) if schema_version >= 6 => Ok(Vec::new()),
        Some(value) => lower_modifier_keywords(value, schema_version),
        None if schema_version >= 6 => Ok(Vec::new()),
        None => Err(err("modifier requires `keywords` field prior to schema version 6")),
    }
}

fn require_resolving_source_w9(
    ctx: &LoweringContext<'_>,
    allow_self_entry: bool,
    allow_activated: bool,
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
        "creature.attacks",
        "step.begin",
        "card.drawn",
        "card.second_draw",
        "damage.dealt",
        "damage.dealt.self",
        "damage.received",
        "card.leave_graveyard",
        "card.discarded",
        "permanent.sacrificed",
        "permanent.tap",
        "permanent.turned_face_up",
    ];
    let ab = require_ability(ctx)?;
    if ab.event == "resolve" && ab.active_zone == "stack" {
        return Ok(());
    }
    if ab.active_zone == "battlefield"
        && ab.has_coverage("current_ability_fragment_required")
        && (ENTRY_OR_CAST.contains(&ab.event.as_str())
            || (ctx.schema_version >= 6 && V6_OCCURRENCE_EVENTS.contains(&ab.event.as_str())))
    {
        return Ok(());
    }
    if allow_self_entry
        && ctx.schema_version >= 4
        && ab.event == "permanent.enter.self"
        && ab.active_zone == "battlefield"
        && (ctx.has_capability("trigger.event.normalized_zone_change")
            || (ctx.schema_version >= 6
                && ab.has_coverage("current_ability_fragment_required")))
    {
        return Ok(());
    }
    if allow_activated
        && ctx.schema_version >= 6
        && ab.event == "activate"
        && ab.active_zone == "battlefield"
    {
        return Ok(());
    }
    Err(err(format!(
        "scoped effect requires a resolving spell or admitted occurrence source frame (event={:?}, active_zone={:?})",
        ab.event, ab.active_zone
    )))
}

fn is_admitted_targeted_damage_source_w9(ctx: &LoweringContext<'_>) -> bool {
    if ctx.schema_version == 1 {
        return true;
    }
    let Some(ab) = ctx.current_ability else {
        return false;
    };
    if is_spell_source(ctx) {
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
        && ab.active_zone == "battlefield"
        && ab.has_coverage("current_ability_fragment_required")
        && matches!(
            ab.event.as_str(),
            "permanent.enter.self"
                | "creature.attacks"
                | "spell.cast"
                | "step.begin"
                | "creature.dies"
                | "creature.dies.self"
                | "permanent.enter"
                | "creature.enter"
                | "land.enter"
                | "artifact.enter"
                | "damage.received"
                | "combat.damage.received"
                | "damage.dealt"
                | "permanent.sacrificed"
                | "permanent.turned_face_up"
                | "permanent.leave.self"
                | "permanent.graveyard.self"
                | "card.drawn"
                | "card.second_draw"
                | "life.gained"
                | "permanent.tap"
        )
        && ctx.has_capability("damage.source.stack_current_or_lki")
    {
        return true;
    }
    false
}

/// Inspect a `characteristics` override payload and extract keywords only when no
/// layer 4/5/6-removal/7b override is set; otherwise fail closed with the exact gap field.
fn extract_characteristics_keywords_only(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<Vec<Keyword>> {
    let obj = raw
        .as_object()
        .ok_or_else(|| err("source modifier `characteristics` must be an object"))?;
    for override_field in [
        "base_power",
        "base_toughness",
        "card_types",
        "colors",
        "creature_subtypes",
    ] {
        if obj.get(override_field).is_some_and(|v| !v.is_null()) {
            return Err(err(format!(
                "source modifier characteristics field `{override_field}` requires an extended Modifier override primitive"
            )));
        }
    }
    if obj.get("remove_all_abilities").and_then(Value::as_bool) == Some(true) {
        return Err(err(
            "source modifier characteristics field `remove_all_abilities` requires an extended Modifier override primitive",
        ));
    }
    match obj.get("keywords") {
        Some(v) if !v.is_null() => lower_modifier_keywords(v, schema_version),
        _ => Ok(Vec::new()),
    }
}

/// Reject dynamic `power`/`toughness` operands on `Operation::ModifySource` / `Operation::ModifyTarget`
/// with a precise gap message naming the operand `kind`/`origin`.
fn require_fixed_stat_or_gap(map: &Map<String, Value>, field: &str, op_label: &str) -> LoweringResult<i32> {
    let value = req_field(map, field)?;
    if let Some(n) = as_i32(value) {
        return Ok(n);
    }
    if let Some(obj) = value.as_object() {
        let kind = str_field(obj, "kind").unwrap_or("unknown");
        let origin = str_field(obj, "origin").unwrap_or("none");
        return Err(err(format!(
            "{op_label} dynamic `{field}` operand (kind={kind}, origin={origin}) requires AmountExpr on Operation::ModifySource/ModifyTarget"
        )));
    }
    exact_i32(value, field)
}

/// Check override fields that `Modifier` cannot represent (Layers 4/5/6-removal/7b/permissions).
fn reject_modifier_override_fields(map: &Map<String, Value>) -> LoweringResult<()> {
    for override_field in [
        "base_power",
        "base_toughness",
        "set_card_types",
        "set_subtypes",
        "set_colors",
    ] {
        if map.get(override_field).is_some_and(|v| !v.is_null()) {
            return Err(err(format!(
                "source modifier field `{override_field}` requires an extended Modifier override primitive"
            )));
        }
    }
    for unsupported in ["permission", "remove_keywords"] {
        if map.contains_key(unsupported) {
            return Err(err(format!(
                "source modifier field `{unsupported}` requires an extended Modifier override primitive"
            )));
        }
    }
    if let Some(frags) = map.get("ability_fragments") {
        let is_empty = frags.as_array().is_some_and(Vec::is_empty);
        if !is_empty {
            return Err(err(
                "source modifier field `ability_fragments` requires an extended Modifier override primitive",
            ));
        }
    }
    for unsupported in ["color_mode", "colors", "subtype_set_result"] {
        if map.get(unsupported).is_some_and(|v| !v.is_null()) {
            return Err(err(format!(
                "source modifier field `{unsupported}` requires an extended Modifier override primitive"
            )));
        }
    }
    if map.contains_key("factor") || map.contains_key("stat") {
        return Err(err(
            "stat-multiplier modifier (`factor`/`stat`) requires a multiplier primitive on Modifier",
        ));
    }
    if map.contains_key("schema_version")
        && map.get("power").is_none()
        && map.get("toughness").is_none()
        && map.get("characteristics").is_none()
        && map.get("keywords").is_none()
        && map.get("ability_fragments").is_none()
    {
        return Err(err(
            "power/toughness switch modifier requires a dedicated P/T switch primitive",
        ));
    }
    Ok(())
}

// ============================================================================
// Public Wave-9 handlers (matching `instructions.rs::Handler`)
// ============================================================================

/// Lower `modify_stats` / `modify_stats_until_end_of_turn` / `modify_source` /
/// `apply_source_characteristics_until_end_of_turn` into [`Operation::ModifySource`] or
/// [`Operation::ModifyTarget`], failing closed on dynamic stats or Layer 4/5/6/7b overrides.
pub(super) fn lower_source_or_target_stats_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        return Err(err("modifier instruction requires schema version 3+"));
    }
    let ab = require_ability(ctx)?;
    let op = req_str(map, "op")?;
    // Single-target `cards: "$targets"` with `maximum_targets: 1` (exact count: 1 only; fail closed on `up_to`).
    if !map.contains_key("card") && str_field(map, "cards") == Some("$targets") {
        reject_modifier_override_fields(map)?;
        if map.get("while_source_remains_tapped").and_then(Value::as_bool) == Some(true) {
            return Err(err(
                "modifier with `while_source_remains_tapped` requires a tapped-source duration primitive on Operation::ModifyTarget",
            ));
        }
        if map.get("until_controller_next_turn").and_then(Value::as_bool) == Some(true) {
            return Err(err(
                "modifier with `until_controller_next_turn` requires a non-EOT duration primitive on Operation::ModifyTarget",
            ));
        }
        if map.contains_key("announced_target_count") {
            return Err(err(
                "modifier with `announced_target_count` requires multi-target modifier support on Operation::ModifyTarget",
            ));
        }
        if ctx.schema_version >= 6 {
            if let Some(dur) = map.get("duration") {
                if !matches!(dur.as_str(), Some("end_of_turn" | "until_end_of_turn")) {
                    return Err(err(
                        "modifier `duration` must be `end_of_turn` or `until_end_of_turn`",
                    ));
                }
            }
        }
        let max_targets = map.get("maximum_targets").and_then(as_i32);
        if max_targets != Some(1) {
            return Err(err(format!(
                "multi-target `cards: \"$targets\"` modifier (maximum_targets={max_targets:?}) requires multi-target support on Operation::ModifyTarget"
            )));
        }
        if targets.len() != 1 {
            return Err(err(
                "single-target `cards: \"$targets\"` modifier requires exactly one target slot",
            ));
        }
        if let Some(ts) = ab.target_schema.as_ref().and_then(Value::as_object) {
            for opt_field in ["up_to", "count_parameter", "support_source_context"] {
                if ts.contains_key(opt_field) {
                    return Err(err(format!(
                        "single-target `cards: \"$targets\"` modifier with `{opt_field}` cannot fake optional targeting as mandatory on Operation::ModifyTarget"
                    )));
                }
            }
        }
        let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
        let allow_omitted_stats = ctx.schema_version >= 6 && !keywords.is_empty();
        let power = match map.get("power") {
            None | Some(Value::Null) if allow_omitted_stats => 0,
            Some(_) => require_fixed_stat_or_gap(map, "power", op)?,
            None => return Err(err("missing required field `power`")),
        };
        let toughness = match map.get("toughness") {
            None | Some(Value::Null) if allow_omitted_stats => 0,
            Some(_) => require_fixed_stat_or_gap(map, "toughness", op)?,
            None => return Err(err("missing required field `toughness`")),
        };
        return Ok(Operation::ModifyTarget {
            target: 0,
            modifier: build_modifier(power, toughness, keywords)?,
            condition: None,
        });
    }

    let card_val = req_field(map, "card")?;
    let Some(card) = card_val.as_str() else {
        if let Some(obj) = card_val.as_object() {
            let kind = str_field(obj, "kind").unwrap_or("unknown");
            return Err(err(format!(
                "modifier `card` selector object (kind={kind}) is not representable on Operation::ModifySource/ModifyTarget"
            )));
        }
        return Err(err("modifier field `card` must be a string"));
    };

    reject_modifier_override_fields(map)?;

    if card == "$event.permanent_object" {
        return Err(err(
            "modifier targeting `$event.permanent_object` requires an event-object binding on Operation",
        ));
    }

    if ctx.schema_version >= 6 {
        if let Some(dur) = map.get("duration") {
            if !matches!(dur.as_str(), Some("end_of_turn" | "until_end_of_turn")) {
                return Err(err(
                    "modifier `duration` must be `end_of_turn` or `until_end_of_turn`",
                ));
            }
        }
    }

    // Handle `characteristics` wrapper when it only grants keywords (no layer 4/5/7b overrides).
    if let Some(char_val) = map.get("characteristics") {
        let keywords = extract_characteristics_keywords_only(char_val, ctx.schema_version)?;
        let modifier = build_modifier(0, 0, keywords)?;
        if card == "$target.0" {
            if targets.len() != 1 {
                return Err(err("target modifier requires `$target.0` and one target slot"));
            }
            return Ok(Operation::ModifyTarget {
                target: 0,
                modifier,
                condition: None,
            });
        }
        if matches!(card, "$source.zone_object" | "$source") {
            if !targets.is_empty() {
                return Err(err("source modifier cannot carry unsupported targets"));
            }
            let source_zone_ok = ab.active_zone == "battlefield"
                || (ctx.schema_version >= 6 && ab.event == "activate");
            if !source_zone_ok || ab.event == "resolve" {
                return Err(err(
                    "source characteristics modifier requires a battlefield non-resolve ability or V6 activation",
                ));
            }
            return Ok(Operation::ModifySource { modifier });
        }
        return Err(err(format!(
            "unsupported modifier `card` binding `{card}`"
        )));
    }

    // Source-bound modifier (`$source.zone_object` or V6 `$source`).
    if card == "$source.zone_object"
        || (op == "modify_source" && card == "$source")
        || (ctx.schema_version >= 6 && card == "$source")
    {
        let source_zone_ok = ab.active_zone == "battlefield"
            || (ctx.schema_version >= 6 && ab.event == "activate");
        if !source_zone_ok || ab.event == "resolve" {
            return Err(err(
                "source characteristics modifier requires a battlefield non-resolve ability or V6 activation",
            ));
        }
        if !targets.is_empty() {
            return Err(err("source modifier cannot carry unsupported targets"));
        }
        let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
        let allow_omitted_stats = ctx.schema_version >= 6 && !keywords.is_empty();
        let power = match map.get("power") {
            None | Some(Value::Null) if allow_omitted_stats => 0,
            Some(_) => require_fixed_stat_or_gap(map, "power", op)?,
            None => return Err(err("missing required field `power`")),
        };
        let toughness = match map.get("toughness") {
            None | Some(Value::Null) if allow_omitted_stats => 0,
            Some(_) => require_fixed_stat_or_gap(map, "toughness", op)?,
            None => return Err(err("missing required field `toughness`")),
        };
        return Ok(Operation::ModifySource {
            modifier: build_modifier(power, toughness, keywords)?,
        });
    }

    // Target-bound modifier (`$target.0`). May be followed by operations using other target slots
    // (e.g., two-target pump-then-fight spells where `target: 0` is modified before `$target.1`).
    if card != "$target.0" || targets.is_empty() {
        return Err(err(
            "target modifier requires `$target.0` and at least one target slot",
        ));
    }
    if map.get("exclude_source").and_then(Value::as_bool) == Some(true) {
        return Err(err(
            "target modifier with `exclude_source: true` requires source-exclusion semantics preserved on target_schema",
        ));
    }
    if map.get("printed_only").and_then(Value::as_bool) == Some(true) {
        return Err(err(
            "target modifier with `printed_only: true` requires a printed-only modifier flag on Modifier",
        ));
    }
    let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
    let allow_omitted_stats = ctx.schema_version >= 6 && !keywords.is_empty();
    let power = match map.get("power") {
        None | Some(Value::Null) if allow_omitted_stats => 0,
        Some(_) => require_fixed_stat_or_gap(map, "power", op)?,
        None => return Err(err("missing required field `power`")),
    };
    let toughness = match map.get("toughness") {
        None | Some(Value::Null) if allow_omitted_stats => 0,
        Some(_) => require_fixed_stat_or_gap(map, "toughness", op)?,
        None => return Err(err("missing required field `toughness`")),
    };
    let modifier = build_modifier(power, toughness, keywords)?;

    if !map.contains_key("target_condition") {
        return Ok(Operation::ModifyTarget {
            target: 0,
            modifier,
            condition: None,
        });
    }
    let predicate = lower_target_condition(ctx, req_field(map, "target_condition")?)?;
    Ok(Operation::ModifyTarget {
        target: 0,
        modifier,
        condition: Some(predicate),
    })
}

/// Lower `modify_selection` / `modify_all_matching_permanents_until_end_of_turn` into
/// [`Operation::ModifySelection`] or [`Operation::ModifySelectionDynamic`].
pub(super) fn lower_selection_modifier_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if !targets.is_empty() {
        return Err(err(
            "selection modifier with targets requires target-bound predicate support on Operation::ModifySelection",
        ));
    }
    let has_keywords = map.contains_key("keywords");
    if has_keywords || ctx.schema_version < 6 {
        require_exact_keys(map, &["op", "predicate", "power", "toughness", "keywords"])?;
    } else {
        require_exact_keys(map, &["op", "predicate", "power", "toughness"])?;
    }

    let allow_v6_pred = ctx.schema_version >= 6;
    if map["power"].is_object() || map["toughness"].is_object() {
        let dynamic_source_ok = is_spell_source(ctx)
            || is_event_zone(ctx, "permanent.enter.self", "battlefield")
            || is_event_zone(ctx, "permanent.enter", "battlefield")
            || is_event_zone(ctx, "creature.attacks", "battlefield")
            || is_event_zone(ctx, "activate", "battlefield")
            || is_event_zone(ctx, "spell.cast", "battlefield")
            || is_event_zone(ctx, "step.begin", "battlefield");
        if ctx.schema_version < 6 || !dynamic_source_ok {
            return Err(err(
                "dynamic selection modifier requires a V6 resolving spell or admitted battlefield ability",
            ));
        }
        let amount = if map["power"]
            .as_object()
            .and_then(|o| str_field(o, "origin"))
            == Some("public_characteristic_aggregate")
        {
            if !has_all_caps(
                ctx,
                &[
                    "continuous.resolution.fixed_characteristics_until_end_of_turn",
                    "quantity_expression.public_characteristic_aggregate",
                    "quantity_expression.scalar_effect_amount",
                ],
            ) {
                return Err(err("dynamic selection modifier lacks aggregate capabilities"));
            }
            lower_paired_stat_aggregate(&map["power"], &map["toughness"], ctx.schema_version)?
        } else if map["power"] == map["toughness"] {
            if !ctx.has_capability("continuous.resolution.fixed_characteristics_until_end_of_turn") {
                return Err(err("dynamic selection modifier lacks continuous capability"));
            }
            let lowered = lower_amount_with_bindings(&map["power"], None, None, ctx.schema_version)?;
            match &lowered {
                AmountExpr::Captured(BoundAmountRef::AnnouncedX) => require_announced_x(ctx)?,
                AmountExpr::SourceStat { .. } | AmountExpr::PublicQuery { .. } => {}
                _ => {
                    return Err(err(
                        "dynamic selection modifier requires aggregate, public query, source stat, or announced X",
                    ));
                }
            }
            lowered
        } else {
            return Err(err(
                "asymmetric dynamic selection modifier requires separate power/toughness AmountExpr on Operation::ModifySelectionDynamic",
            ));
        };
        let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
        let predicate = lower_object_predicate_ext(
            &map["predicate"],
            Some(&[Zone::Battlefield]),
            None,
            None,
            ctx.schema_version,
            allow_v6_pred,
            allow_v6_pred,
            allow_v6_pred,
        )?;
        return Ok(Operation::ModifySelectionDynamic {
            predicate,
            amount,
            keywords,
        });
    }

    let power = exact_i32(req_field(map, "power")?, "power")?;
    let toughness = exact_i32(req_field(map, "toughness")?, "toughness")?;
    let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
    let predicate = lower_object_predicate_ext(
        &map["predicate"],
        None,
        None,
        None,
        ctx.schema_version,
        allow_v6_pred,
        allow_v6_pred,
        allow_v6_pred,
    )?;
    Ok(Operation::ModifySelection {
        predicate,
        modifier: build_modifier(power, toughness, keywords)?,
    })
}

/// Lower `grant_keyword` / `grant_keyword_until_end_of_turn` (with optional closed
/// `target_condition`) into [`Operation::ModifyTarget`] or [`Operation::ModifySource`].
pub(super) fn lower_grant_keyword_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let card = req_str(map, "card")?;
    let kw_name = req_str(map, "keyword")?;
    let kw = parse_single_keyword(kw_name, ctx.schema_version)?;
    let modifier = build_modifier(0, 0, vec![kw])?;

    if ctx.schema_version >= 6
        && matches!(card, "$source.zone_object" | "$source")
        && targets.is_empty()
    {
        require_exact_keys(map, &["op", "card", "keyword"])?;
        let ab = require_ability(ctx)?;
        if ab.active_zone != "battlefield" || ab.event == "resolve" {
            return Err(err(
                "source keyword grant requires a battlefield non-resolve ability",
            ));
        }
        return Ok(Operation::ModifySource { modifier });
    }

    if card != "$target.0" || targets.len() != 1 {
        return Err(err("grant_keyword requires `$target.0` and one target slot"));
    }
    if !map.contains_key("target_condition") {
        require_exact_keys(map, &["op", "card", "keyword"])?;
        return Ok(Operation::ModifyTarget {
            target: 0,
            modifier,
            condition: None,
        });
    }
    require_exact_keys(map, &["op", "card", "keyword", "target_condition"])?;
    let predicate = lower_target_condition(ctx, req_field(map, "target_condition")?)?;
    Ok(Operation::ModifyTarget {
        target: 0,
        modifier,
        condition: Some(predicate),
    })
}

fn lower_target_condition(
    ctx: &LoweringContext<'_>,
    raw: &Value,
) -> LoweringResult<ObjectPredicate> {
    let cond = raw
        .as_object()
        .ok_or_else(|| err("target_condition must be an object"))?;
    require_exact_keys(cond, &["has_any_counter", "queries_any"])?;
    if cond["has_any_counter"].as_bool() != Some(false) {
        return Err(err("target_condition requires `has_any_counter: false`"));
    }
    let queries = req_array(cond, "queries_any")?;
    if queries.len() != 1 {
        return Err(err("target_condition requires exactly one query"));
    }
    lower_object_predicate_ext(
        &queries[0],
        None,
        None,
        None,
        ctx.schema_version,
        ctx.schema_version >= 6,
        ctx.schema_version >= 6,
        ctx.schema_version >= 6,
    )
}

/// Lower `damage` into [`Operation::Damage`], [`Operation::DamageAmount`], or [`Operation::DamageTo`],
/// failing closed on `death_exile_scope`, `$context.player`, `$target.current_controller.0`, and
/// unadmitted source frames.
pub(super) fn lower_damage_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("death_exile_scope") {
        let scope = str_field(map, "death_exile_scope").unwrap_or("unknown");
        return Err(err(format!(
            "damage with `death_exile_scope` (`{scope}`) requires a death-exile rider on Operation::Damage"
        )));
    }
    require_exact_keys(map, &["op", "source", "target", "amount"])?;
    if req_str(map, "source")? != "$source" {
        return Err(err("damage requires `source: \"$source\"`"));
    }
    let target_ref = req_str(map, "target")?;
    let amount_val = req_field(map, "amount")?;

    if target_ref == "$controller" {
        if !targets.is_empty() {
            return Err(err("controller damage cannot carry targets"));
        }
        let ability = require_ability(ctx)?;
        if ability.event != "permanent.tap"
            || ability.target_schema.is_some()
            || !has_all_caps(
                ctx,
                &[
                    "damage.amount.positive",
                    "damage.result.player_life",
                    "damage.source.stack_current_or_lki",
                ],
            )
        {
            return Err(err("controller damage needs the exact committed self-tap subscription"));
        }
        let amount = as_positive_u32(amount_val)
            .ok_or_else(|| err("controller damage amount must be a positive integer"))?;
        return Ok(Operation::DamageTo {
            amount,
            recipient: RecipientRef::Controller,
        });
    }

    if target_ref == "$context.player" {
        return Err(err(
            "damage targeting `$context.player` requires an occurrence-player RecipientRef on Operation::DamageTo",
        ));
    }
    if target_ref == "$context.previous_controller" {
        return Err(err(
            "damage targeting `$context.previous_controller` requires a previous-controller RecipientRef on Operation::DamageTo",
        ));
    }
    if target_ref == "$context.defending_player" {
        return Err(err(
            "damage targeting `$context.defending_player` requires `declared_attacker_recipient_damage` / RecipientRef::DeclaredAttack",
        ));
    }
    if target_ref.starts_with("$target_group.") {
        return Err(err(format!(
            "damage targeting `{target_ref}` requires target-group slot resolution on Operation::Damage"
        )));
    }
    if target_ref == "$target.current_controller.0" {
        return Err(err(
            "damage targeting `$target.current_controller.0` requires RecipientRef::TargetController admission in effects/admission.rs and effect_operands.rs",
        ));
    }

    if target_ref != "$target.0" || targets.len() != 1 {
        return Err(err("targeted damage requires `$target.0` and one target slot"));
    }
    if !is_admitted_targeted_damage_source_w9(ctx) {
        return Err(err("targeted damage requires a spell or admitted source ability"));
    }
    if let Some(amount) = as_positive_u32(amount_val) {
        return Ok(Operation::Damage { amount, target: 0 });
    }
    if ctx.schema_version >= 6 && amount_val.is_object() {
        let amount = lower_amount_with_bindings(amount_val, None, None, ctx.schema_version)?;
        match &amount {
            AmountExpr::Captured(BoundAmountRef::AnnouncedX) => {
                if !is_spell_source(ctx) {
                    return Err(err("announced X targeted damage requires a resolving spell"));
                }
                require_announced_x(ctx)?;
            }
            AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue) => {
                return Err(err(
                    "targeted damage does not admit committed cast mana value operand",
                ));
            }
            AmountExpr::Fixed(v) if *v <= 0 => {
                return Err(err("targeted damage amount must be positive"));
            }
            _ => {}
        }
        return Ok(Operation::DamageAmount { amount, target: 0 });
    }
    Err(err("targeted damage has an unsupported amount operand"))
}

/// Lower `damage_each_opponent`, `damage_each_creature`, `damage_batch`, and plain `damage_fixed_set`
/// into [`Operation::DamageBatch`], failing closed on split-role/controller damage riders.
pub(super) fn lower_damage_batch_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        return Err(err("scoped damage batch requires schema version 3+"));
    }
    if map.contains_key("fixed_target_controller_damage") {
        return Err(err(
            "damage_fixed_set with `fixed_target_controller_damage` requires split target+controller amounts on Operation::DamageBatch",
        ));
    }
    if map.contains_key("fixed_target_role_damage") {
        return Err(err(
            "damage_fixed_set with `fixed_target_role_damage` requires role-indexed multi-target amounts on Operation::AllocatedDamage",
        ));
    }
    if map.contains_key("announced_allocation") || map.contains_key("multikicker_target_spell_version") {
        return Err(err(
            "allocated damage riders must be dispatched through `instructions::lower_allocated_damage`",
        ));
    }

    let v6 = ctx.schema_version >= 6;
    require_resolving_source_w9(ctx, v6, v6)?;
    if !targets.is_empty()
        || str_field(map, "source") != Some("$source")
        || !ctx.has_capability("damage.source.stack_current_or_lki")
    {
        return Err(err("scoped damage lacks its checked source or has extra targets"));
    }

    let op = req_str(map, "op")?;
    let recipients = match op {
        "damage_each_opponent" => {
            require_exact_keys(map, &["op", "source", "amount"])?;
            vec![RecipientRef::Opponents]
        }
        "damage_each_creature" => {
            let predicate = if map.contains_key("predicate") {
                require_exact_keys(map, &["op", "source", "amount", "predicate"])?;
                lower_object_predicate_ext(
                    req_field(map, "predicate")?,
                    Some(&[Zone::Battlefield]),
                    None,
                    None,
                    ctx.schema_version,
                    v6,
                    v6,
                    v6,
                )?
            } else {
                require_exact_keys(map, &["op", "source", "amount"])?;
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::Any,
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                }
            };
            vec![RecipientRef::Battlefield { predicate }]
        }
        "damage_batch" | "damage_fixed_set" => {
            require_exact_keys(map, &["op", "source", "amount", "groups"])?;
            let groups = req_array(map, "groups")?;
            if groups.is_empty() || groups.len() > 2 {
                return Err(err(
                    "damage_batch requires one battlefield group or opponents/all players plus one battlefield group",
                ));
            }
            let mut out = Vec::with_capacity(groups.len());
            for g in groups {
                let obj = g
                    .as_object()
                    .ok_or_else(|| err("damage_batch group must be an object"))?;
                match str_field(obj, "kind") {
                    Some("opponents") => out.push(RecipientRef::Opponents),
                    Some("all_players") if v6 => out.push(RecipientRef::AllPlayers),
                    Some("battlefield") | None => {
                        let pred_val = obj.get("predicate").unwrap_or(g);
                        let predicate = lower_object_predicate_ext(
                            pred_val,
                            Some(&[Zone::Battlefield]),
                            None,
                            None,
                            ctx.schema_version,
                            v6,
                            v6,
                            v6,
                        )?;
                        out.push(RecipientRef::Battlefield { predicate });
                    }
                    Some(other) => {
                        return Err(err(format!("unsupported damage_batch group kind `{other}`")));
                    }
                }
            }
            out
        }
        other => return Err(err(format!("unexpected damage batch opcode `{other}`"))),
    };

    let amount_val = req_field(map, "amount")?;
    let amount = if let Some(n) = as_positive_u32(amount_val) {
        AmountExpr::Fixed(n as i32)
    } else if v6 && amount_val.is_object() {
        lower_amount_with_bindings(amount_val, None, None, ctx.schema_version)?
    } else {
        return Err(err("damage batch amount must be a positive integer or V6 amount expression"));
    };

    let batch = DamageBatch { amount, recipients };
    if !batch.has_closed_groups() {
        return Err(err(
            "damage_batch group ordering/combination is not closed on DamageBatch::has_closed_groups",
        ));
    }
    Ok(Operation::DamageBatch { batch })
}

/// Fail-closed lowering stub for `grant_ability` / `grant_ability_fragment`.
pub(super) fn lower_grant_ability_w9(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = str_field(map, "op").unwrap_or("grant_ability");
    let frag_kind = map
        .get("ability_fragments")
        .and_then(Value::as_array)
        .and_then(|arr| arr.first())
        .and_then(Value::as_object)
        .and_then(|obj| str_field(obj, "kind"))
        .unwrap_or("unknown");
    Err(err(format!(
        "opcode `{op}` (fragment kind `{frag_kind}`) requires a runtime ability-grant primitive not yet representable on Operation"
    )))
}

/// Fail-closed lowering stub for `change_type` (Layer 4 type/subtype override).
pub(super) fn lower_change_type_w9(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = str_field(map, "op").unwrap_or("change_type");
    Err(err(format!(
        "opcode `{op}` (Layer 4 type/subtype override) requires an extended Modifier override primitive"
    )))
}

/// Fail-closed lowering stub for `set_color` / `set_colors` (Layer 5 color override).
pub(super) fn lower_set_color_w9(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = str_field(map, "op").unwrap_or("set_color");
    Err(err(format!(
        "opcode `{op}` (Layer 5 color override) requires an extended Modifier override primitive"
    )))
}

/// Fail-closed lowering stub for `set_base_pt` (Layer 7b base P/T override).
pub(super) fn lower_set_base_pt_w9(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = str_field(map, "op").unwrap_or("set_base_pt");
    Err(err(format!(
        "opcode `{op}` (Layer 7b base power/toughness override) requires an extended Modifier override primitive"
    )))
}

/// Fail-closed lowering gate for `scoped_effect` frames.
pub(super) fn lower_scoped_effect_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let v6 = ctx.schema_version >= 6;
    require_resolving_source_w9(ctx, v6, v6)?;
    let op = str_field(map, "op").unwrap_or("scoped_effect");
    Err(err(format!(
        "opcode `{op}` has an admitted source frame but requires an inner Operation payload"
    )))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn ability_with(event: &str, zone: &str, caps: &[&str], coverage: &[&str]) -> AbilityIR {
        let mut ab = AbilityIR {
            event: event.into(),
            active_zone: zone.into(),
            capability_dependencies: caps.iter().map(|s| (*s).to_owned()).collect(),
            ..AbilityIR::default()
        };
        if !coverage.is_empty() {
            ab.coverage = coverage.iter().map(|s| (*s).to_owned()).collect();
        }
        ab
    }

    fn run(
        schema_version: u16,
        ab: &AbilityIR,
        value: Value,
        targets: &[TargetRequirement],
        handler: fn(
            &LoweringContext<'_>,
            &Map<String, Value>,
            &[TargetRequirement],
            &mut Vec<TokenDefinition>,
        ) -> LoweringResult<Operation>,
    ) -> LoweringResult<Operation> {
        let record = CardRecord {
            oracle_id: "oracle-w9".into(),
            ..CardRecord::default()
        };
        let program = CardProgram {
            faces: vec![FaceIR {
                face_id: "front".into(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        };
        let base_ctx = LoweringContext::new(&record, &program, schema_version);
        let ctx = base_ctx.for_ability(ab)?;
        let map = value.as_object().expect("effect must be an object");
        let mut derivatives = Vec::new();
        handler(&ctx, map, targets, &mut derivatives)
    }

    #[test]
    fn lowers_fixed_source_and_target_stats() {
        let ab_act = ability_with("activate", "battlefield", &[], &[]);
        let op = run(
            6,
            &ab_act,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$source.zone_object",
                "power": 2,
                "toughness": 1,
                "keywords": ["Trample"],
                "duration": "until_end_of_turn"
            }),
            &[],
            lower_source_or_target_stats_w9,
        )
        .expect("fixed source modifier should lower");
        match op {
            Operation::ModifySource { modifier } => {
                assert_eq!(modifier.power, 2);
                assert_eq!(modifier.toughness, 1);
                assert_eq!(modifier.keywords, vec![Keyword::Trample]);
            }
            other => panic!("unexpected op: {other:?}"),
        }

        let ab_spell = ability_with("resolve", "stack", &[], &[]);
        let op = run(
            6,
            &ab_spell,
            json!({
                "op": "modify_stats_until_end_of_turn",
                "card": "$target.0",
                "power": 3,
                "toughness": 3
            }),
            &[TargetRequirement::Creature],
            lower_source_or_target_stats_w9,
        )
        .expect("fixed target modifier should lower");
        match op {
            Operation::ModifyTarget {
                target: 0,
                modifier,
                condition: None,
            } => {
                assert_eq!(modifier.power, 3);
                assert_eq!(modifier.toughness, 3);
            }
            other => panic!("unexpected op: {other:?}"),
        }
    }

    #[test]
    fn rejects_dynamic_power_and_override_fields_on_source_or_target_modifier() {
        let ab_act = ability_with("activate", "battlefield", &[], &[]);
        let dyn_err = run(
            6,
            &ab_act,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$source.zone_object",
                "power": {"kind": "scalar_effect_amount", "origin": "source_characteristic", "characteristic": "power"},
                "toughness": {"kind": "scalar_effect_amount", "origin": "source_characteristic", "characteristic": "power"},
                "keywords": []
            }),
            &[],
            lower_source_or_target_stats_w9,
        )
        .expect_err("dynamic source modifier must fail closed");
        assert!(dyn_err.message.contains("AmountExpr"));

        let base_pt_err = run(
            6,
            &ab_act,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$source.zone_object",
                "characteristics": {"base_power": 5, "base_toughness": 3, "keywords": ["Trample"]}
            }),
            &[],
            lower_source_or_target_stats_w9,
        )
        .expect_err("base_power override must fail closed");
        assert!(base_pt_err.message.contains("base_power"));

        let perm_err = run(
            6,
            &ab_act,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$source.zone_object",
                "power": 0,
                "toughness": 0,
                "permission": "can_attack_with_defender"
            }),
            &[],
            lower_source_or_target_stats_w9,
        )
        .expect_err("permission field must fail closed");
        assert!(perm_err.message.contains("permission"));
    }

    #[test]
    fn lowers_damage_each_creature_and_rejects_death_exile_scope() {
        let ab_spell = ability_with(
            "resolve",
            "stack",
            &["damage.source.stack_current_or_lki"],
            &[],
        );
        let op = run(
            6,
            &ab_spell,
            json!({
                "op": "damage_each_creature",
                "source": "$source",
                "amount": 2
            }),
            &[],
            lower_damage_batch_w9,
        )
        .expect("damage_each_creature should lower");
        match op {
            Operation::DamageBatch { batch } => {
                assert_eq!(batch.amount, AmountExpr::Fixed(2));
                assert!(batch.has_closed_groups());
            }
            other => panic!("unexpected op: {other:?}"),
        }

        let exile_err = run(
            6,
            &ab_spell,
            json!({
                "op": "damage",
                "source": "$source",
                "target": "$target.0",
                "amount": 3,
                "death_exile_scope": "dealt_creature_incarnations"
            }),
            &[TargetRequirement::Creature],
            lower_damage_w9,
        )
        .expect_err("death_exile_scope must fail closed");
        assert!(exile_err.message.contains("death_exile_scope"));
    }

    #[test]
    fn lowers_conditional_keyword_grant_and_rejects_layer_override_opcodes() {
        let ab_spell = ability_with("resolve", "stack", &[], &[]);
        let op = run(
            6,
            &ab_spell,
            json!({
                "op": "grant_keyword_until_end_of_turn",
                "card": "$target.0",
                "keyword": "Haste",
                "target_condition": {
                    "has_any_counter": false,
                    "queries_any": [{"zones": ["battlefield"], "types_all": ["creature"]}]
                }
            }),
            &[TargetRequirement::Creature],
            lower_grant_keyword_w9,
        )
        .expect("conditional keyword grant should lower");
        match op {
            Operation::ModifyTarget {
                target: 0,
                modifier,
                condition: Some(_),
            } => {
                assert_eq!(modifier.keywords, vec![Keyword::Haste]);
            }
            other => panic!("unexpected op: {other:?}"),
        }

        assert!(run(6, &ab_spell, json!({"op": "grant_ability_fragment", "ability_fragments": [{"kind": "granted_activated"}]}), &[], lower_grant_ability_w9).is_err());
        assert!(run(6, &ab_spell, json!({"op": "change_type"}), &[], lower_change_type_w9).is_err());
        assert!(run(6, &ab_spell, json!({"op": "set_color"}), &[], lower_set_color_w9).is_err());
        assert!(run(6, &ab_spell, json!({"op": "set_base_pt"}), &[], lower_set_base_pt_w9).is_err());
    }

    #[test]
    fn lowers_exact_single_target_cards_targets_and_rejects_up_to_or_riders() {
        let mut ab_exact = ability_with("activate", "battlefield", &[], &[]);
        ab_exact.target_schema = Some(json!({
            "categories": ["permanent"],
            "count": 1,
            "types_any": ["creature"],
            "zones": ["battlefield"]
        }));
        let op = run(
            6,
            &ab_exact,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "cards": "$targets",
                "maximum_targets": 1,
                "power": 3,
                "toughness": 3,
                "keywords": ["Trample"],
                "schema_version": 6
            }),
            &[TargetRequirement::Creature],
            lower_source_or_target_stats_w9,
        )
        .expect("exact count=1 cards=$targets should lower");
        match op {
            Operation::ModifyTarget {
                target: 0,
                modifier,
                condition: None,
            } => {
                assert_eq!(modifier.power, 3);
                assert_eq!(modifier.toughness, 3);
                assert_eq!(modifier.keywords, vec![Keyword::Trample]);
            }
            other => panic!("unexpected op: {other:?}"),
        }

        let mut ab_up_to = ability_with("activate", "battlefield", &[], &[]);
        ab_up_to.target_schema = Some(json!({
            "categories": ["permanent"],
            "up_to": 1,
            "types_any": ["creature"],
            "zones": ["battlefield"]
        }));
        let up_to_err = run(
            6,
            &ab_up_to,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "cards": "$targets",
                "maximum_targets": 1,
                "power": 3,
                "toughness": 3,
                "keywords": ["Trample"],
                "schema_version": 6
            }),
            &[TargetRequirement::Creature],
            lower_source_or_target_stats_w9,
        )
        .expect_err("up_to: 1 must fail closed");
        assert!(up_to_err.message.contains("up_to"));

        let next_turn_err = run(
            6,
            &ab_exact,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "cards": "$targets",
                "maximum_targets": 1,
                "power": -3,
                "toughness": 0,
                "keywords": [],
                "schema_version": 6,
                "until_controller_next_turn": true
            }),
            &[TargetRequirement::Creature],
            lower_source_or_target_stats_w9,
        )
        .expect_err("until_controller_next_turn must fail closed");
        assert!(next_turn_err.message.contains("until_controller_next_turn"));

        let tapped_err = run(
            6,
            &ab_exact,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "cards": "$targets",
                "maximum_targets": 1,
                "power": 2,
                "toughness": 2,
                "keywords": ["Fear"],
                "schema_version": 6,
                "while_source_remains_tapped": true
            }),
            &[TargetRequirement::Creature],
            lower_source_or_target_stats_w9,
        )
        .expect_err("while_source_remains_tapped must fail closed");
        assert!(tapped_err.message.contains("while_source_remains_tapped"));
    }

    #[test]
    fn lowers_empty_ability_fragments_target_keyword_and_rejects_printed_only() {
        let ab_act = ability_with("activate", "battlefield", &[], &[]);
        let op = run(
            6,
            &ab_act,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$target.0",
                "keywords": ["Lifelink"],
                "ability_fragments": [],
                "exclude_source": false,
                "printed_only": false,
                "schema_version": 7
            }),
            &[TargetRequirement::Creature],
            lower_source_or_target_stats_w9,
        )
        .expect("empty ability_fragments target keyword grant should lower");
        match op {
            Operation::ModifyTarget {
                target: 0,
                modifier,
                condition: None,
            } => {
                assert_eq!(modifier.power, 0);
                assert_eq!(modifier.toughness, 0);
                assert_eq!(modifier.keywords, vec![Keyword::Lifelink]);
            }
            other => panic!("unexpected op: {other:?}"),
        }

        let printed_err = run(
            6,
            &ab_act,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$target.0",
                "keywords": ["Hexproof"],
                "ability_fragments": [],
                "exclude_source": false,
                "printed_only": true,
                "schema_version": 7
            }),
            &[TargetRequirement::Creature],
            lower_source_or_target_stats_w9,
        )
        .expect_err("printed_only: true must fail closed");
        assert!(printed_err.message.contains("printed_only"));

        let excl_err = run(
            6,
            &ab_act,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$target.0",
                "keywords": ["Hexproof"],
                "ability_fragments": [],
                "exclude_source": true,
                "printed_only": false,
                "schema_version": 7
            }),
            &[TargetRequirement::Creature],
            lower_source_or_target_stats_w9,
        )
        .expect_err("exclude_source: true must fail closed");
        assert!(excl_err.message.contains("exclude_source"));
    }

    #[test]
    fn rejects_unadmitted_damage_recipient_refs_with_exact_gaps() {
        let ab_trig = ability_with(
            "creature.dies",
            "battlefield",
            &["damage.source.stack_current_or_lki"],
            &[],
        );
        let prev_err = run(
            6,
            &ab_trig,
            json!({
                "op": "damage",
                "source": "$source",
                "target": "$context.previous_controller",
                "amount": 1
            }),
            &[],
            lower_damage_w9,
        )
        .expect_err("previous_controller must fail closed");
        assert!(prev_err.message.contains("previous_controller"));

        let ab_spell = ability_with(
            "resolve",
            "stack",
            &["damage.source.stack_current_or_lki"],
            &[],
        );
        let grp_err = run(
            6,
            &ab_spell,
            json!({
                "op": "damage",
                "source": "$source",
                "target": "$target_group.clause_0.0",
                "amount": 4
            }),
            &[TargetRequirement::Creature],
            lower_damage_w9,
        )
        .expect_err("target_group must fail closed");
        assert!(grp_err.message.contains("target_group"));
    }

    #[test]
    fn lowers_multi_target_slot_zero_modifier_and_rejects_empty_or_non_zero_slot() {
        let ab_spell = ability_with("resolve", "stack", &[], &[]);
        let op = run(
            6,
            &ab_spell,
            json!({
                "op": "modify_stats_until_end_of_turn",
                "card": "$target.0",
                "power": 2,
                "toughness": 2
            }),
            &[TargetRequirement::Creature, TargetRequirement::Creature],
            lower_source_or_target_stats_w9,
        )
        .expect("two-target spell modifying $target.0 should lower");
        match op {
            Operation::ModifyTarget {
                target: 0,
                modifier,
                condition: None,
            } => {
                assert_eq!(modifier.power, 2);
                assert_eq!(modifier.toughness, 2);
            }
            other => panic!("unexpected op: {other:?}"),
        }

        // Adjacent rejects: no target slots, or non-$target.0 binding.
        let empty_err = run(
            6,
            &ab_spell,
            json!({
                "op": "modify_stats_until_end_of_turn",
                "card": "$target.0",
                "power": 2,
                "toughness": 2
            }),
            &[],
            lower_source_or_target_stats_w9,
        )
        .expect_err("empty targets must fail closed");
        assert!(empty_err.message.contains("$target.0"));

        let slot1_err = run(
            6,
            &ab_spell,
            json!({
                "op": "modify_stats_until_end_of_turn",
                "card": "$target.1",
                "power": 2,
                "toughness": 2
            }),
            &[TargetRequirement::Creature, TargetRequirement::Creature],
            lower_source_or_target_stats_w9,
        )
        .expect_err("$target.1 must fail closed");
        assert!(slot1_err.message.contains("$target.0"));
    }

    #[test]
    fn admits_v6_battlefield_damage_events_and_rejects_missing_cap_or_unadmitted_event() {
        let ab_dmg_rx = ability_with(
            "damage.received",
            "battlefield",
            &["damage.source.stack_current_or_lki"],
            &["current_ability_fragment_required"],
        );
        let op = run(
            6,
            &ab_dmg_rx,
            json!({
                "op": "damage",
                "source": "$source",
                "target": "$target.0",
                "amount": 5
            }),
            &[TargetRequirement::Creature],
            lower_damage_w9,
        )
        .expect("V6 damage.received trigger should admit targeted damage");
        match op {
            Operation::Damage { amount: 5, target: 0 } => {}
            other => panic!("unexpected op: {other:?}"),
        }

        // Adjacent reject: missing damage.source.stack_current_or_lki capability.
        let ab_no_cap = ability_with(
            "damage.received",
            "battlefield",
            &[],
            &["current_ability_fragment_required"],
        );
        let err_no_cap = run(
            6,
            &ab_no_cap,
            json!({
                "op": "damage",
                "source": "$source",
                "target": "$target.0",
                "amount": 5
            }),
            &[TargetRequirement::Creature],
            lower_damage_w9,
        )
        .expect_err("missing capability must fail closed");
        assert!(err_no_cap.message.contains("admitted source ability"));

        // Adjacent reject: schema version < 6.
        let err_v5 = run(
            5,
            &ab_dmg_rx,
            json!({
                "op": "damage",
                "source": "$source",
                "target": "$target.0",
                "amount": 5
            }),
            &[TargetRequirement::Creature],
            lower_damage_w9,
        )
        .expect_err("V5 damage.received must fail closed");
        assert!(err_v5.message.contains("admitted source ability"));
    }

    #[test]
    fn admits_v6_damage_batch_occurrence_events_and_rejects_without_coverage() {
        let ab_leave_gy = ability_with(
            "card.leave_graveyard",
            "battlefield",
            &["damage.source.stack_current_or_lki"],
            &["current_ability_fragment_required"],
        );
        let op = run(
            6,
            &ab_leave_gy,
            json!({
                "op": "damage_each_opponent",
                "source": "$source",
                "amount": 1
            }),
            &[],
            lower_damage_batch_w9,
        )
        .expect("V6 card.leave_graveyard trigger should admit damage_each_opponent");
        match op {
            Operation::DamageBatch { batch } => {
                assert_eq!(batch.amount, AmountExpr::Fixed(1));
                assert_eq!(batch.recipients, vec![RecipientRef::Opponents]);
            }
            other => panic!("unexpected op: {other:?}"),
        }

        // Adjacent reject: missing current_ability_fragment_required coverage.
        let ab_no_cov = ability_with(
            "card.leave_graveyard",
            "battlefield",
            &["damage.source.stack_current_or_lki"],
            &[],
        );
        let err_no_cov = run(
            6,
            &ab_no_cov,
            json!({
                "op": "damage_each_opponent",
                "source": "$source",
                "amount": 1
            }),
            &[],
            lower_damage_batch_w9,
        )
        .expect_err("missing coverage must fail closed");
        assert!(err_no_cov.message.contains("source frame"));
    }
}
