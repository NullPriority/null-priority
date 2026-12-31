//! Targeted and context draw lowering split verbatim from
//! `w8_inst_mill_draw_life.rs`.
//!
//! Covers:
//! - `draw requires \`$controller\` and bounded target scope` (22 cards)
//!
//! Strictness guarantees:
//! - Strict `#[serde(deny_unknown_fields)]` on every typed spec.
//! - Explicit `schema_version >= 6` gating on every `pub(crate)` parser/lowering entrypoint.
//! - Zero `todo!`/`unimplemented!`, zero card-name dispatch.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringResult, err, exact_bool, require_exact_keys_in_label as require_exact_keys,
};
use crate::lowering::instructions::library_hand::mill_mill_draw_life::{
    DynamicAmountSpec, MillDrawLifeOutcome, is_single_player_target, parse_dynamic_amount_spec,
    req_positive_u32_field, req_str_field, require_w8_schema_version,
};
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::recipient::RecipientRef;

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub(crate) const OP_DRAW: &str = "draw";

// ---------------------------------------------------------------------------
// 4. Draw Specs
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum DrawRecipientSpec {
    Controller,
    Target0,
    TargetCurrentController0,
    TargetGroupClause0,
    ContextPlayer,
    ContextController,
    ContextPreviousController,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum DrawCountSpec {
    Fixed(u32),
    Dynamic(DynamicAmountSpec),
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub(crate) struct DrawSpec {
    pub(crate) recipient: DrawRecipientSpec,
    pub(crate) count: DrawCountSpec,
    pub(crate) private: bool,
}

pub(crate) fn parse_draw_spec(schema_version: u16, map: &Map<String, Value>) -> LoweringResult<DrawSpec> {
    require_w8_schema_version(schema_version, "draw")?;
    require_exact_keys(map, &["op", "player", "count", "private"], "draw")?;
    if req_str_field(map, "op", "draw")? != OP_DRAW {
        return Err(err("draw.op must be `draw`"));
    }
    let private_val = map
        .get("private")
        .ok_or_else(|| err("missing required key `private` in draw"))?;
    let private = exact_bool(private_val, "draw.private")?;
    if !private {
        return Err(err("draw requires `private: true`"));
    }

    let recipient = match req_str_field(map, "player", "draw")? {
        "$controller" => DrawRecipientSpec::Controller,
        "$target.0" => DrawRecipientSpec::Target0,
        "$target.current_controller.0" => DrawRecipientSpec::TargetCurrentController0,
        "$target_group.clause_0.0" => DrawRecipientSpec::TargetGroupClause0,
        "$context.player" => DrawRecipientSpec::ContextPlayer,
        "$context.controller" => DrawRecipientSpec::ContextController,
        "$context.previous_controller" => DrawRecipientSpec::ContextPreviousController,
        other => return Err(err(format!("unsupported draw.player `{other}`"))),
    };

    let count_val = map
        .get("count")
        .ok_or_else(|| err("missing required key `count` in draw"))?;
    let count = if count_val.is_object() {
        DrawCountSpec::Dynamic(parse_dynamic_amount_spec(count_val, "draw.count")?)
    } else {
        DrawCountSpec::Fixed(req_positive_u32_field(map, "count", "draw")?)
    };

    Ok(DrawSpec {
        recipient,
        count,
        private,
    })
}

pub(crate) fn lower_draw_w8(
    schema_version: u16,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<MillDrawLifeOutcome> {
    let spec = parse_draw_spec(schema_version, map)?;
    if let DrawCountSpec::Fixed(amount) = spec.count {
        match spec.recipient {
            DrawRecipientSpec::Controller if targets.len() <= 1 => {
                return Ok(MillDrawLifeOutcome::Lowered(Operation::Draw { amount }));
            }
            DrawRecipientSpec::Target0 if is_single_player_target(targets) => {
                return Ok(MillDrawLifeOutcome::Lowered(Operation::DrawFor {
                    amount,
                    recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                }));
            }
            _ => {}
        }
    }
    Ok(MillDrawLifeOutcome::NeedsRuntimeVariant(format!(
        "draw variant ({:?}) requires DrawFor/DrawAmount recipient admission",
        spec.recipient
    )))
}

// ---------------------------------------------------------------------------
// Focused Unit Tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(v: Value) -> Map<String, Value> {
        v.as_object().expect("json object").clone()
    }

    #[test]
    fn parses_targeted_context_and_dynamic_draw_specs_and_requires_private() {
        let ctx_draw = as_map(json!({
            "op": "draw",
            "player": "$context.player",
            "count": 1,
            "private": true
        }));
        let spec = parse_draw_spec(6, &ctx_draw).expect("valid context draw");
        assert_eq!(spec.recipient, DrawRecipientSpec::ContextPlayer);
        assert_eq!(spec.count, DrawCountSpec::Fixed(1));
        assert!(spec.private);

        let non_private = as_map(json!({
            "op": "draw",
            "player": "$context.player",
            "count": 1,
            "private": false
        }));
        assert!(parse_draw_spec(6, &non_private).is_err());

        let dyn_target = as_map(json!({
            "op": "draw",
            "player": "$target.0",
            "count": { "kind": "half_quantity", "divisor": 2, "rounding": "up", "schema_version": 1 },
            "private": true
        }));
        let spec2 = parse_draw_spec(6, &dyn_target).expect("valid dynamic target draw");
        assert_eq!(spec2.recipient, DrawRecipientSpec::Target0);
    }
}
