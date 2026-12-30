//! Lower static damage addition and damage-prevention prohibition rules into
//! `crate::game::artifacts::damage_rules::*`.

use serde_json::Value;

use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_i32, exact_str, is_version_one,
    require_keys,
};
use super::input::AbilityIR;
use crate::game::artifacts::damage_rules::{
    DamageRecipientPredicate, DamageRule, PreventionProhibition,
};
use crate::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use crate::game::artifacts::{AbilityKind, CardType, ManaColor};
use crate::game::state::Zone;

const EVENT_DAMAGE: &str = "damage";
const EVENT_PERMISSION: &str = "damage.permission";
const HANDLER_ADDITION: &str = "replacement.damage.quantity.v2";
const HANDLER_PROHIBITION: &str = "damage.prevention.prohibition.v1";
const CAP_PROHIBITION: &str = "damage.prevention.prohibition.static";
const COVERAGE_CURRENT_FRAGMENT: &str = "current_ability_fragment_required";

fn has_static_battlefield_shell(ability: &AbilityIR, expected_event: &str) -> bool {
    ability.event == expected_event
        && ability.active_zone == "battlefield"
        && ability.event_condition.is_none()
        && ability.cost_schema.is_none()
        && ability.target_schema.is_none()
        && ability.trigger_limit.is_none()
        && ability.destination.is_none()
        && ability.effects.is_empty()
        && ability.handlers.len() == 1
        && ability.has_coverage(COVERAGE_CURRENT_FRAGMENT)
}

fn is_empty_array(value: Option<&Value>) -> bool {
    value.and_then(Value::as_array).is_some_and(Vec::is_empty)
}

fn lower_add_amount(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    if !has_static_battlefield_shell(ability, EVENT_DAMAGE) {
        return Ok(None);
    }
    let handler = &ability.handlers[0];
    let Some(map) = handler.as_object() else {
        return Ok(None);
    };
    if map.len() != 5
        || map.get("handler_id").and_then(Value::as_str) != Some(HANDLER_ADDITION)
        || map.get("event").and_then(Value::as_str) != Some(EVENT_DAMAGE)
        || map.get("schema_version").and_then(Value::as_u64) != Some(2)
    {
        return Ok(None);
    }

    let Some(condition) = map.get("condition").and_then(Value::as_object) else {
        return Ok(None);
    };
    if condition.len() != 9
        || !condition.get("combat").is_some_and(Value::is_null)
        || condition.get("exclude_source_ref").and_then(Value::as_bool) != Some(false)
        || condition
            .get("source_controller_relation")
            .and_then(Value::as_str)
            != Some("source_controller")
        || condition
            .get("target_controller_relation")
            .and_then(Value::as_str)
            != Some("opponent")
        || !is_empty_array(condition.get("source_types_all"))
        || !is_empty_array(condition.get("source_types_any"))
        || !is_empty_array(condition.get("target_kinds"))
        || !is_empty_array(condition.get("target_types_all"))
    {
        return Ok(None);
    }

    let Some(colors) = condition.get("source_colors_all").and_then(Value::as_array) else {
        return Ok(None);
    };
    if colors.len() != 1 {
        return Ok(None);
    }
    let Some(color_sym) = colors[0].as_str() else {
        return Ok(None);
    };
    let color = match color_sym {
        "W" => ManaColor::White,
        "U" => ManaColor::Blue,
        "B" => ManaColor::Black,
        "R" => ManaColor::Red,
        "G" => ManaColor::Green,
        _ => return Ok(None),
    };

    let Some(modification) = map.get("modification").and_then(Value::as_object) else {
        return Ok(None);
    };
    if modification.len() != 2 || modification.get("multiplier").and_then(Value::as_i64) != Some(1)
    {
        return Ok(None);
    }
    let Some(amount_val) = modification.get("additional") else {
        return Ok(None);
    };
    let Ok(amount_i32) = exact_i32(amount_val, "damage addition amount") else {
        return Ok(None);
    };
    if amount_i32 <= 0 {
        return Ok(None);
    }
    let amount = amount_i32 as u32;

    let rule = DamageRule::AddAmount {
        source: ObjectPredicate {
            controller: ControllerRelation::ContextController,
            colors_all: vec![color],
            ..ObjectPredicate::default()
        },
        recipient: DamageRecipientPredicate::OpponentOrOpponentPermanent,
        amount,
    };
    if rule.closed_addition() != Some((color, amount)) {
        return Err(LoweringError::native(
            "damage addition rule is outside the closed native source predicate",
        ));
    }
    Ok(Some(AbilityKind::DamageRule { rule }))
}

fn lower_prevention_prohibition(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 4 {
        return Ok(None);
    }
    let has_handler = ability
        .handlers
        .iter()
        .any(|h| h.get("handler_id").and_then(Value::as_str) == Some(HANDLER_PROHIBITION));
    if !has_handler {
        return Ok(None);
    }
    if !has_static_battlefield_shell(ability, EVENT_PERMISSION) {
        return Err(LoweringError::native(
            "damage prevention prohibition lacks its exact static battlefield envelope",
        ));
    }
    let handler = require_keys(
        &ability.handlers[0],
        &["handler_id", "schema_version", "event", "rule"],
        "damage prevention prohibition handler",
    )?;
    if handler.len() != 4
        || exact_str(&handler["handler_id"], "handler_id")? != HANDLER_PROHIBITION
        || exact_str(&handler["event"], "event")? != EVENT_PERMISSION
        || !is_version_one(&handler["schema_version"])
    {
        return Err(LoweringError::native(
            "damage prevention prohibition rejected: malformed descriptor",
        ));
    }
    let spec = require_keys(
        &handler["rule"],
        &["schema_version", "scope"],
        "damage prevention prohibition rule",
    )?;
    if spec.len() != 2 || !is_version_one(&spec["schema_version"]) {
        return Err(LoweringError::native(
            "damage prevention prohibition rejected: malformed static rule",
        ));
    }
    let scope = exact_str(&spec["scope"], "rule.scope")?;
    if !ability.has_capability(CAP_PROHIBITION) {
        return Err(LoweringError::native(
            "damage prevention prohibition lacks its required closed capabilities",
        ));
    }
    if scope != "controller_creatures_combat" {
        return Err(LoweringError::native(format!(
            "damage prevention prohibition scope {scope:?} is outside the closed native PreventionProhibition domain"
        )));
    }
    let prohibition = PreventionProhibition {
        source: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        },
        combat_only: true,
    };
    if !prohibition.is_valid() {
        return Err(LoweringError::native(
            "damage prevention prohibition failed closed predicate validation",
        ));
    }
    Ok(Some(AbilityKind::DamageRule {
        rule: DamageRule::ProhibitPrevention(prohibition),
    }))
}

/// Lower `damage` (`AddAmount`) and `damage.permission` (`ProhibitPrevention`, e.g.
/// `Questing Beast static:n3`) abilities into `AbilityKind::DamageRule`.
pub fn lower_damage_rule(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event == EVENT_DAMAGE {
        return lower_add_amount(ability);
    }
    if ability.event == EVENT_PERMISSION {
        return lower_prevention_prohibition(ctx, ability);
    }
    Ok(None)
}
