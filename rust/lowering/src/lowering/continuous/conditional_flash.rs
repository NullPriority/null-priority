//! Exact companion descriptors for spells whose own public condition grants Flash.

use _np_rules_native::game::artifacts::AbilityKind;
use _np_rules_native::game::artifacts::cast_permissions::conditional_flash_keyword_supported;
use _np_rules_native::game::artifacts::quantity::{PublicCondition, QueryDomain, TurnMetric};
use _np_rules_native::game::state::Zone;
use serde_json::Value;

use super::common::{require_handler, require_static_shell_in};
use crate::lowering::cast_permissions::{
    char_slice, source_span, verify_front_source_line, without_parenthetical_reminder,
};
use crate::lowering::context::{LoweringContext, LoweringError, LoweringResult};
use crate::lowering::input::AbilityIR;
use crate::lowering::quantities::lower_public_condition;

const KEYWORD: &str = "continuous.ability.conditional-flash.v1";
const TIMING: &str = "ability.static.conditional-flash.v1";
const TEMPLATE: &str = "conditional-self-flash-v1";
const EVALUATE: &str = "characteristics.evaluate";
const CAST_PERMISSION: &str = "cast.permission";
const CAPABILITIES: &[&str] = &[
    "continuous.characteristics.fixed_public_state",
    "timing.cast.conditional_self_flash",
    "timing.cast.printed_flash",
];

fn invalid() -> LoweringError {
    LoweringError::native(
        "conditional Flash differs from its exact printed clause or source scopes",
    )
}

pub(in crate::lowering) fn lower_timing(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<PublicCondition>> {
    if ctx.schema_version < 6 || ability.template_id() != Some(TEMPLATE) {
        return Ok(None);
    }
    let Some(face) = ctx.face else {
        return Ok(None);
    };
    let Some((start, end, _)) = source_span(ability) else {
        return Ok(None);
    };
    let Some(line) = char_slice(&face.oracle_text, start, end) else {
        return Ok(None);
    };
    if clause(line, &face.name).is_none() {
        return Ok(None);
    }
    lower_family(ctx, ability).map(Some)
}

pub(super) fn lower_keyword(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if !ability.handler_ids().iter().any(|id| id == KEYWORD) {
        return Ok(None);
    }
    let (scope, suffix) = match ability.active_zone.as_str() {
        "battlefield" => (Zone::Battlefield, ":flash-keyword"),
        "stack" => (Zone::Stack, ":flash-stack"),
        _ => return Err(invalid()),
    };
    let parent_id = ability
        .ability_id
        .strip_suffix(suffix)
        .ok_or_else(invalid)?;
    if unique_ability(ctx, &ability.ability_id)? != ability {
        return Err(invalid());
    }
    let parent = unique_ability(ctx, parent_id)?;
    let condition = lower_family(ctx, parent)?;
    Ok(Some(AbilityKind::ConditionalFlashKeyword {
        scope,
        condition: Box::new(condition),
    }))
}

fn unique_ability<'a>(ctx: &LoweringContext<'a>, id: &str) -> LoweringResult<&'a AbilityIR> {
    let mut abilities = ctx
        .program
        .abilities
        .iter()
        .filter(|candidate| candidate.ability_id == id && ctx.is_current_face(candidate));
    let first = abilities.next().ok_or_else(invalid)?;
    if abilities.next().is_some() {
        return Err(invalid());
    }
    Ok(first)
}

fn clause(line: &str, name: &str) -> Option<String> {
    let text = without_parenthetical_reminder(line).to_lowercase();
    let named = format!("{} has flash as long as ", name.to_lowercase());
    text.strip_prefix("this spell has flash as long as ")
        .or_else(|| text.strip_prefix(&named))
        .map(str::to_owned)
}

fn handler_condition<'a>(
    ability: &'a AbilityIR,
    handler: &str,
    event: &str,
    zone: &str,
) -> LoweringResult<&'a Value> {
    require_static_shell_in(ability, event, zone)?;
    if ability.template_id() != Some(TEMPLATE)
        || !ability.modes.is_empty()
        || ability.trust_level != "trusted"
        || ability.requires_arbiter
        || !CAPABILITIES.iter().all(|cap| ability.has_capability(cap))
    {
        return Err(invalid());
    }
    let [raw] = ability.handlers.as_slice() else {
        return Err(invalid());
    };
    let envelope = require_handler(
        raw,
        handler,
        1,
        event,
        &["event", "handler_id", "schema_version", "source_condition"],
    )?;
    Ok(&envelope["source_condition"])
}

fn lower_family(ctx: &LoweringContext<'_>, timing: &AbilityIR) -> LoweringResult<PublicCondition> {
    if ctx.schema_version < 6 {
        return Err(invalid());
    }
    let face = ctx.face.ok_or_else(invalid)?;
    let (start, end, line) = source_span(timing).ok_or_else(invalid)?;
    let text = char_slice(&face.oracle_text, start, end).ok_or_else(invalid)?;
    verify_front_source_line(ctx, timing, line, text, "conditional Flash")?;
    let text = clause(text, &face.name).ok_or_else(invalid)?;
    let raw = handler_condition(timing, TIMING, CAST_PERMISSION, "playable")?;
    for (zone, suffix) in [("battlefield", ":flash-keyword"), ("stack", ":flash-stack")] {
        let sibling = unique_ability(ctx, &format!("{}{suffix}", timing.ability_id))?;
        if source_span(sibling) != Some((start, end, line))
            || !sibling.has_coverage("current_ability_fragment_required")
            || handler_condition(sibling, KEYWORD, EVALUATE, zone)? != raw
        {
            return Err(invalid());
        }
    }
    let condition = lower_public_condition(raw, ctx.schema_version)?;
    if !conditional_flash_keyword_supported(&condition) {
        return Err(invalid());
    }
    let PublicCondition::QuantityAtLeast { quantity, .. } = &condition else {
        return Err(invalid());
    };
    let agrees = match &quantity.domain {
        QueryDomain::Battlefield => {
            text == format!("you control a {}.", quantity.predicate.subtypes_all[0])
        }
        QueryDomain::TurnHistory(TurnMetric::CommittedCrime { .. }) => {
            timing.has_capability("player.action.crime")
                && text == "you've committed a crime this turn."
        }
        QueryDomain::Graveyard { .. } => {
            text == "there are five or more mana values among cards in your graveyard."
        }
        _ => false,
    };
    agrees.then_some(condition).ok_or_else(invalid)
}
