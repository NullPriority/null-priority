//! Lower source-bound combat declaration restrictions and temporary blocker
//! predicates into `crate::game::combat::{restrictions, declaration_rules}`.

use std::collections::BTreeSet;

use serde_json::Value;

use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_i32, exact_str, exact_u64,
    is_version_one, mana_color_from_symbol, require_keys,
};
use super::input::AbilityIR;
use super::predicates::{lower_object_predicate, lower_object_predicate_ext};
use crate::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate, PowerBound};
use crate::game::artifacts::{AbilityKind, CardType, Keyword, ManaColor};
use crate::game::combat::declaration_rules::DeclarationRestriction;
use crate::game::combat::restrictions::BlockerRestriction;
use crate::game::state::Zone;

const HANDLER: &str = "ability.static.declaration-restriction.v1";
const CAPABILITY: &str = "combat.declaration.typed_components";
const TEMPLATE: &str = "intrinsic-blocker-stat-evasion-v1";
const EVENT: &str = "combat.declaration";
const COVERAGE: &[&str] = &[
    "generated_oracle_ir",
    "runtime_static_handler",
    "cr-509-declare-blockers-step",
];

fn is_valid_static_suffix(number: &str) -> bool {
    !number.is_empty()
        && number.len() <= 10
        && number.bytes().all(|b| b.is_ascii_digit())
        && !number.starts_with('0')
        && number.parse::<u32>().is_ok()
}

fn is_default_declaration_predicate(pred: &serde_json::Map<String, Value>, allow_stat: bool) -> bool {
    let seq_fields = [
        "types_any",
        "types_none",
        "supertypes_any",
        "supertypes_none",
        "subtypes_any",
        "subtypes_none",
        "colors_any",
        "colors_none",
        "keywords_any",
        "keywords_none",
        "additional_stats",
    ];
    for key in seq_fields {
        if !pred
            .get(key)
            .and_then(Value::as_array)
            .is_some_and(Vec::is_empty)
        {
            return false;
        }
    }
    for key in ["token", "goaded", "tapped", "enchanted"] {
        if !pred.get(key).is_some_and(Value::is_null) {
            return false;
        }
    }
    if let Some(has_counter) = pred.get("has_any_counter") {
        if !has_counter.is_null() {
            return false;
        }
    }
    if let Some(mv_even) = pred.get("mana_value_even") {
        if mv_even.as_bool() != Some(false) {
            return false;
        }
    }
    if !allow_stat && !pred.get("stat").is_some_and(Value::is_null) {
        return false;
    }
    let allowed_extra = pred.contains_key("has_any_counter") as usize
        + pred.contains_key("mana_value_even") as usize;
    pred.len() == 16 + allowed_extra
}

fn extract_fixed_power_ceiling(fragment: &Value) -> LoweringResult<i32> {
    let frag = require_keys(fragment, &["kind", "value"], "blocker restriction fragment")?;
    if frag.len() != 2 || exact_str(&frag["kind"], "fragment.kind")? != "declaration_restriction" {
        return Err(LoweringError::native("invalid blocker restriction fragment"));
    }
    let val = frag["value"]
        .as_object()
        .ok_or_else(|| LoweringError::native("invalid blocker restriction fragment"))?;

    if val.get("template_id").and_then(Value::as_str) != Some(TEMPLATE)
        || val.get("scope").and_then(Value::as_str) != Some("source_option")
        || val.get("mode").and_then(Value::as_str) != Some("prohibit")
        || val.get("count").and_then(Value::as_u64) != Some(0)
        || !val
            .get("declarations")
            .and_then(Value::as_array)
            .is_some_and(|d| d.len() == 1 && d[0].as_str() == Some("block"))
        || !val.get("condition").is_some_and(Value::is_null)
        || val.get("applies_when_condition").and_then(Value::as_bool) != Some(true)
        || !val.get("option_relation").is_some_and(Value::is_null)
        || val.get("includes_planeswalkers").and_then(Value::as_bool) != Some(false)
        || val
            .get("cant_transform")
            .is_some_and(|v| v.as_bool() != Some(false))
    {
        return Err(LoweringError::native(
            "only a source-bound blocker power ceiling is supported",
        ));
    }

    let opposing = val
        .get("opposing")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("invalid blocker restriction fragment"))?;
    let matching = val
        .get("matching")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("invalid blocker restriction fragment"))?;
    if !is_default_declaration_predicate(opposing, false)
        || !is_default_declaration_predicate(matching, false)
    {
        return Err(LoweringError::native(
            "only a source-bound blocker power ceiling is supported",
        ));
    }

    let subject = val
        .get("subject")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("invalid blocker restriction fragment"))?;
    if !is_default_declaration_predicate(subject, true) {
        return Err(LoweringError::native(
            "only a source-bound blocker power ceiling is supported",
        ));
    }
    let stat = subject
        .get("stat")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("blocker restriction lacks a fixed power ceiling"))?;
    if stat.len() != 4
        || stat.get("stat").and_then(Value::as_str) != Some("power")
        || stat.get("operator").and_then(Value::as_str) != Some("le")
        || stat.get("operand").and_then(Value::as_str) != Some("fixed")
    {
        return Err(LoweringError::native(
            "only a source-bound blocker power ceiling is supported",
        ));
    }
    exact_i32(&stat["value"], "blocker restriction power ceiling")
}

/// Lower source-bound `ability.static.declaration-restriction.v1` abilities (e.g.
/// `Questing Beast` intrinsic blocker power ceiling) into `AbilityKind::BlockerRestriction`.
pub fn lower_combat_restriction(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let has_handler = ability
        .handlers
        .iter()
        .any(|h| h.get("handler_id").and_then(Value::as_str) == Some(HANDLER));
    if !has_handler {
        return Ok(None);
    }

    let prefix = format!("{}:static:front:n", ctx.record.oracle_id);
    let valid_key = ability
        .key
        .strip_prefix(&prefix)
        .is_some_and(is_valid_static_suffix);
    let coverage: BTreeSet<&str> = ability.coverage.iter().map(String::as_str).collect();
    let expected_coverage: BTreeSet<&str> = COVERAGE.iter().copied().collect();
    let valid_caps = ability.capability_dependencies.len() == 1
        && ability.capability_dependencies[0] == CAPABILITY;

    if !matches!(ctx.schema_version, 4..=6)
        || !valid_key
        || ability.resolved_face_id() != Some("front")
        || ability.template_id() != Some(TEMPLATE)
        || ability.event != EVENT
        || ability.active_zone != "battlefield"
        || ability.requires_arbiter
        || ability.trust_level != "trusted"
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.destination.is_some()
        || !ability.effects.is_empty()
        || ability.handlers.len() != 1
        || coverage != expected_coverage
        || !valid_caps
    {
        return Err(LoweringError::native(
            "unsupported source-bound blocker restriction",
        ));
    }

    let handler = require_keys(
        &ability.handlers[0],
        &["handler_id", "schema_version", "event", "fragment"],
        "blocker restriction handler",
    )?;
    if handler.len() != 4
        || exact_str(&handler["handler_id"], "handler_id")? != HANDLER
        || !is_version_one(&handler["schema_version"])
        || exact_str(&handler["event"], "event")? != EVENT
    {
        return Err(LoweringError::native(
            "only a source-bound blocker power ceiling is supported",
        ));
    }

    let ceiling = extract_fixed_power_ceiling(&handler["fragment"])?;
    let restriction = BlockerRestriction {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            power: Some(PowerBound::AtMost(ceiling)),
            ..ObjectPredicate::default()
        },
    };
    restriction
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(AbilityKind::BlockerRestriction { restriction }))
}

fn lower_fixed_blocker_spec(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<DeclarationRestriction> {
    let spec = require_keys(
        raw,
        &["schema_version", "kind", "quality", "except_matching"],
        "fixed blocker restriction",
    )?;
    if spec.len() != 4 {
        return Err(LoweringError::native(
            "fixed blocker restriction fields are closed",
        ));
    }
    let version = exact_u64(&spec["schema_version"], "restriction.schema_version")?;
    let kind = exact_str(&spec["kind"], "restriction.kind")?;
    let except_matching = exact_bool(&spec["except_matching"], "restriction.except_matching")?;

    let restriction = match (version, kind, except_matching) {
        (2, "keyword", true) => {
            let quality = exact_str(&spec["quality"], "restriction.quality")?;
            let keyword = match quality {
                "haste" => Keyword::Haste,
                "defender" => Keyword::Defender,
                _ => {
                    return Err(LoweringError::native(
                        "unsupported fixed blocker keyword quality",
                    ));
                }
            };
            let allow = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                keywords_all: vec![keyword],
                ..ObjectPredicate::default()
            };
            DeclarationRestriction::CantBeBlockedExcept { allow }
        }
        (1, "subtype", true) => {
            let raw_subtype = exact_str(&spec["quality"], "restriction.quality")?;
            let subtype = raw_subtype.trim().to_lowercase();
            if subtype.is_empty() || subtype != raw_subtype {
                return Err(LoweringError::native(
                    "fixed blocker subtype must be canonical lowercase",
                ));
            }
            let allow = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                subtypes_any: vec![subtype],
                ..ObjectPredicate::default()
            };
            DeclarationRestriction::CantBeBlockedExcept { allow }
        }
        (1, "power_at_most", false) => {
            let maximum = exact_i32(&spec["quality"], "restriction.quality")?;
            if maximum < 0 {
                return Err(LoweringError::native(
                    "fixed blocker power ceiling must be non-negative",
                ));
            }
            DeclarationRestriction::CantBeBlockedByPowerAtMost { maximum }
        }
        (3, "color", false) => {
            let sym = exact_str(&spec["quality"], "restriction.quality")?;
            let color = mana_color_from_symbol(sym).ok_or_else(|| {
                LoweringError::native("fixed blocker color quality is unsupported")
            })?;
            if color == ManaColor::Colorless {
                return Err(LoweringError::native(
                    "fixed blocker color quality cannot be colorless",
                ));
            }
            return Err(LoweringError::native(format!(
                "color blocker exclusion ({color:?}) is outside the closed native DeclarationRestriction domain"
            )));
        }
        (1, "artifact_or_color", true) => {
            return Err(LoweringError::native(
                "artifact_or_color blocker exception is outside the closed native DeclarationRestriction domain",
            ));
        }
        _ => {
            return Err(LoweringError::native(
                "unsupported fixed temporary blocker restriction kind",
            ));
        }
    };

    restriction
        .validate(schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(restriction)
}

/// Lower a `DeclarationRestriction` from either:
/// - a plain string (`"cant_block"`, `"unblockable"`),
/// - a Python `FixedBlockerRestrictionSpec` dict (`schema_version`, `kind`, `quality`, `except_matching`)
///   — including `Gingerbrute` haste (`CantBeBlockedExcept { allow }`) and `Questing Beast`
///   (`CantBeBlockedByPowerAtMost { maximum }`), OR
/// - a native tagged `DeclarationRestriction` JSON object.
pub fn lower_declaration_restriction(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<DeclarationRestriction> {
    if let Some(tag) = raw.as_str() {
        let restriction = match tag {
            "cant_block" => DeclarationRestriction::CantBlock,
            "unblockable" | "cant_be_blocked" => DeclarationRestriction::CantBeBlocked,
            "cant_attack" => DeclarationRestriction::CantAttack,
            _ => {
                return Err(LoweringError::native(format!(
                    "unsupported declaration restriction string {tag:?}"
                )));
            }
        };
        restriction
            .validate(schema_version)
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(restriction);
    }

    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("declaration restriction must be a string or object"))?;

    if map.contains_key("except_matching") {
        return lower_fixed_blocker_spec(raw, schema_version);
    }

    let kind = exact_str(
        map.get("kind").unwrap_or(&Value::Null),
        "declaration restriction kind",
    )?;
    if kind == "cant_be_blocked_except" {
        if map.contains_key("any_of") {
            return Err(LoweringError::native(
                "cant_be_blocked_except with any_of is outside the closed native DeclarationRestriction domain",
            ));
        }
        let allow_val = map.get("allow").ok_or_else(|| {
            LoweringError::native("cant_be_blocked_except requires an `allow` predicate")
        })?;
        let is_native_pred = allow_val.get("zones").is_some()
            && allow_val
                .get("controller")
                .and_then(Value::as_str)
                .is_some_and(|c| matches!(c, "any" | "context_controller" | "opponent"));
        let allow = if is_native_pred {
            serde_json::from_value::<ObjectPredicate>(allow_val.clone()).map_err(|err| {
                LoweringError::native(format!("invalid `allow` predicate: {err}"))
            })?
        } else {
            lower_object_predicate_ext(
                allow_val,
                Some(&[Zone::Battlefield]),
                Some(ControllerRelation::Any),
                Some(false),
                schema_version,
                false,
                true,
                false,
            )?
        };
        let restriction = DeclarationRestriction::CantBeBlockedExcept { allow };
        restriction
            .validate(schema_version)
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(restriction);
    }

    if kind == "cant_be_blocked_by" {
        let pred_val = map.get("predicate").ok_or_else(|| {
            LoweringError::native("cant_be_blocked_by requires a `predicate`")
        })?;
        let predicate = lower_object_predicate(
            pred_val,
            &[Zone::Battlefield],
            ControllerRelation::Any,
            false,
            schema_version,
            false,
            false,
        )?;
        if let Some(PowerBound::AtMost(maximum)) = predicate.power {
            let expected = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                power: Some(PowerBound::AtMost(maximum)),
                ..ObjectPredicate::default()
            };
            if predicate == expected {
                let restriction = DeclarationRestriction::CantBeBlockedByPowerAtMost { maximum };
                restriction
                    .validate(schema_version)
                    .map_err(|err| LoweringError::native(err.to_string()))?;
                return Ok(restriction);
            }
        }
        return Err(LoweringError::native(
            "cant_be_blocked_by predicate is outside the closed native DeclarationRestriction domain",
        ));
    }

    let restriction: DeclarationRestriction = serde_json::from_value(raw.clone())
        .map_err(|err| LoweringError::native(format!("invalid declaration restriction: {err}")))?;
    restriction
        .validate(schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(restriction)
}
