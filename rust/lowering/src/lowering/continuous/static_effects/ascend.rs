//! Static ascend lowering (`ability.static.ascend.v1`, CR 702.131a), shared
//! Wave 8H static-shell helpers, and Wave 8H static handler dispatch.
//!
//! Partitioned verbatim from `w8_static_ascend_init.rs`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringContext, LoweringError, LoweringResult, exact_str, has_exact_keys, require_version_one,
};
use crate::lowering::continuous::attachment::activation::{
    AttachedActivationRuleSpec, HANDLER_ATTACHED_ACTIVATION_RULE_V1,
    lower_attached_activation_rule_v1,
};
use crate::lowering::continuous::static_effects::combat_assignment::{
    HANDLER_TOUGHNESS_ASSIGNMENT_V1, ToughnessAssignmentSpec, lower_toughness_assignment_v1,
};
use crate::lowering::continuous::static_effects::prohibitions_static_ascend_init::{
    ControllerPlayerTargetProtectionSpec, HANDLER_CONTROLLER_PLAYER_TARGET_PROTECTION_V1,
    HANDLER_TARGET_PROHIBITION_V1, TargetProhibitionSpec,
    lower_controller_player_target_protection_v1, lower_target_prohibition_v1,
};
use crate::lowering::input::AbilityIR;

pub(crate) const EVENT_EVALUATE: &str = "characteristics.evaluate";

pub(crate) const HANDLER_ASCEND_V1: &str = "ability.static.ascend.v1";

pub(crate) const CAP_CITYS_BLESSING: &str = "player.designation.citys_blessing";

const HANDLER_NO_PAYLOAD_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
pub(crate) const HANDLER_FRAGMENT_KEYS: &[&str] =
    &["event", "fragment", "handler_id", "schema_version"];
const FRAGMENT_KEYS: &[&str] = &["kind", "value"];

/// Discriminated union of all Wave 8H static specs lowered by this module.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", content = "spec", rename_all = "snake_case")]
pub(crate) enum W8hStaticSpec {
    Ascend(AscendStaticSpec),
    AttachedActivationRule(AttachedActivationRuleSpec),
    ControllerPlayerTargetProtection(ControllerPlayerTargetProtectionSpec),
    TargetProhibition(TargetProhibitionSpec),
    ToughnessAssignment(ToughnessAssignmentSpec),
}

impl W8hStaticSpec {
    pub(crate) const fn requires_v6(&self) -> bool {
        true
    }
}

/// Typed spec for `ability.static.ascend.v1` (CR 702.131a).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct AscendStaticSpec {
    pub(crate) schema_version: u8,
}

impl AscendStaticSpec {
    pub(crate) const fn requires_v6(&self) -> bool {
        true
    }

    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if self.schema_version != 1 {
            return Err(LoweringError::native(format!(
                "ascend.v1 requires schema_version == 1, got {}",
                self.schema_version
            )));
        }
        Ok(())
    }
}

pub(crate) fn require_v6(ctx: &LoweringContext<'_>, label: &str) -> LoweringResult<()> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= 6 (got {})",
            ctx.schema_version
        )));
    }
    Ok(())
}

pub(crate) fn require_static_shell(ability: &AbilityIR, label: &str) -> LoweringResult<()> {
    if ability.active_zone != "battlefield" {
        return Err(LoweringError::native(format!(
            "{label} requires active_zone == \"battlefield\", got {:?}",
            ability.active_zone
        )));
    }
    if !ability.effects.is_empty() {
        return Err(LoweringError::native(format!(
            "{label} forbids effect nodes"
        )));
    }
    if ability.destination.is_some()
        || ability.event_condition.is_some()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some()
    {
        return Err(LoweringError::native(format!(
            "{label} forbids destination/event_condition/target_schema/cost_schema/trigger_limit"
        )));
    }
    Ok(())
}

pub(crate) fn require_capability(
    ability: &AbilityIR,
    cap: &str,
    label: &str,
) -> LoweringResult<()> {
    if !ability.capability_dependencies.iter().any(|c| c == cap) {
        return Err(LoweringError::native(format!(
            "{label} requires capability {cap:?}"
        )));
    }
    Ok(())
}

pub(crate) fn require_handler_envelope<'a>(
    handler: &'a Value,
    expected_keys: &[&str],
    expected_id: &str,
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let map = has_exact_keys(handler, expected_keys, label)?;
    let hid = exact_str(&map["handler_id"], &format!("{label}.handler_id"))?;
    if hid != expected_id {
        return Err(LoweringError::native(format!(
            "{label} expected handler_id {expected_id:?}, got {hid:?}"
        )));
    }
    let event = exact_str(&map["event"], &format!("{label}.event"))?;
    if event != EVENT_EVALUATE {
        return Err(LoweringError::native(format!(
            "{label} requires handler event {EVENT_EVALUATE:?}, got {event:?}"
        )));
    }
    require_version_one(&map["schema_version"], &format!("{label}.schema_version"))?;
    Ok(map)
}

pub(crate) fn require_fragment_value<'a>(
    fragment: &'a Value,
    expected_kind: &str,
    label: &str,
) -> LoweringResult<&'a Value> {
    let frag = has_exact_keys(fragment, FRAGMENT_KEYS, &format!("{label}.fragment"))?;
    let kind = exact_str(&frag["kind"], &format!("{label}.fragment.kind"))?;
    if kind != expected_kind {
        return Err(LoweringError::native(format!(
            "{label} requires fragment kind {expected_kind:?}, got {kind:?}"
        )));
    }
    Ok(&frag["value"])
}

/// Dispatches any single-handler Wave 8H static ability.
pub(crate) fn try_lower_w8h_static_ability(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<W8hStaticSpec>> {
    if ability.handlers.len() != 1 {
        return Ok(None);
    }
    try_lower_w8h_handler(ctx, ability, &ability.handlers[0])
}

/// Dispatches a single Wave 8H handler within a single- or multi-handler static ability.
pub(crate) fn try_lower_w8h_handler(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<Option<W8hStaticSpec>> {
    let Some(handler_id) = handler.get("handler_id").and_then(Value::as_str) else {
        return Ok(None);
    };
    match handler_id {
        HANDLER_ASCEND_V1 => {
            lower_ascend_v1(ctx, ability, handler).map(|spec| Some(W8hStaticSpec::Ascend(spec)))
        }
        HANDLER_ATTACHED_ACTIVATION_RULE_V1 => {
            lower_attached_activation_rule_v1(ctx, ability, handler)
                .map(|spec| Some(W8hStaticSpec::AttachedActivationRule(spec)))
        }
        HANDLER_CONTROLLER_PLAYER_TARGET_PROTECTION_V1 => {
            lower_controller_player_target_protection_v1(ctx, ability, handler)
                .map(|spec| Some(W8hStaticSpec::ControllerPlayerTargetProtection(spec)))
        }
        HANDLER_TARGET_PROHIBITION_V1 => lower_target_prohibition_v1(ctx, ability, handler)
            .map(|spec| Some(W8hStaticSpec::TargetProhibition(spec))),
        HANDLER_TOUGHNESS_ASSIGNMENT_V1 => lower_toughness_assignment_v1(ctx, ability, handler)
            .map(|spec| Some(W8hStaticSpec::ToughnessAssignment(spec))),
        _ => Ok(None),
    }
}

/// Lowers `ability.static.ascend.v1`.
pub(crate) fn lower_ascend_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AscendStaticSpec> {
    require_v6(ctx, HANDLER_ASCEND_V1)?;
    require_static_shell(ability, HANDLER_ASCEND_V1)?;
    require_capability(ability, CAP_CITYS_BLESSING, HANDLER_ASCEND_V1)?;
    let _map = require_handler_envelope(
        handler,
        HANDLER_NO_PAYLOAD_KEYS,
        HANDLER_ASCEND_V1,
        HANDLER_ASCEND_V1,
    )?;
    let spec = AscendStaticSpec { schema_version: 1 };
    spec.validate()?;
    Ok(spec)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn sample_program() -> CardProgram {
        CardProgram {
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        }
    }

    fn make_ability(capabilities: &[&str], handler: Value) -> AbilityIR {
        AbilityIR {
            event: EVENT_EVALUATE.to_string(),
            active_zone: "battlefield".to_string(),
            capability_dependencies: capabilities.iter().map(|s| (*s).to_string()).collect(),
            handlers: vec![handler],
            ..AbilityIR::default()
        }
    }

    #[test]
    fn ascend_v1_lowers_and_gates_v6() {
        let record = CardRecord::default();
        let program = sample_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let handler = json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_ASCEND_V1,
            "schema_version": 1
        });
        let ab = make_ability(&[CAP_CITYS_BLESSING], handler.clone());
        let spec = try_lower_w8h_static_ability(&ctx_v6, &ab)
            .expect("ascend lowers")
            .expect("matched");
        assert_eq!(
            spec,
            W8hStaticSpec::Ascend(AscendStaticSpec { schema_version: 1 })
        );
        assert!(try_lower_w8h_static_ability(&ctx_v5, &ab).is_err());

        let missing_cap = make_ability(&[], handler);
        assert!(lower_ascend_v1(&ctx_v6, &missing_cap, &missing_cap.handlers[0]).is_err());

        let extra_key = json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_ASCEND_V1,
            "schema_version": 1,
            "extra": true
        });
        let ab_extra = make_ability(&[CAP_CITYS_BLESSING], extra_key);
        assert!(lower_ascend_v1(&ctx_v6, &ab_extra, &ab_extra.handlers[0]).is_err());
    }
}
