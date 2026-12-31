//! Targeted and context life gain lowering split verbatim from
//! `w8_inst_mill_draw_life.rs`.
//!
//! Covers:
//! - `life gain requires \`$controller\` and bounded target scope` (27 cards)
//!
//! Strictness guarantees:
//! - Strict `#[serde(deny_unknown_fields)]` on every typed spec.
//! - Explicit `schema_version >= 6` gating on every `pub(crate)` parser/lowering entrypoint.
//! - Zero `todo!`/`unimplemented!`, zero card-name dispatch.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringResult, err, require_exact_keys_in_label as require_exact_keys,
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

pub(crate) const OP_LIFE: &str = "life";

// ---------------------------------------------------------------------------
// 3. Life Gain Specs
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum LifeRecipientSpec {
    Controller,
    Target0,
    TargetGroupClause0,
    ContextPlayer,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum LifeDeltaSpec {
    Fixed(u32),
    Dynamic(DynamicAmountSpec),
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub(crate) struct LifeGainSpec {
    pub(crate) recipient: LifeRecipientSpec,
    pub(crate) delta: LifeDeltaSpec,
}

pub(crate) fn parse_life_gain_spec(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<LifeGainSpec> {
    require_w8_schema_version(schema_version, "life")?;
    require_exact_keys(map, &["op", "player", "delta"], "life")?;
    if req_str_field(map, "op", "life")? != OP_LIFE {
        return Err(err("life.op must be `life`"));
    }

    let recipient = match req_str_field(map, "player", "life")? {
        "$controller" => LifeRecipientSpec::Controller,
        "$target.0" => LifeRecipientSpec::Target0,
        "$target_group.clause_0.0" => LifeRecipientSpec::TargetGroupClause0,
        "$context.player" => LifeRecipientSpec::ContextPlayer,
        other => return Err(err(format!("unsupported life.player `{other}`"))),
    };

    let delta_val = map
        .get("delta")
        .ok_or_else(|| err("missing required key `delta` in life"))?;
    let delta = if delta_val.is_object() {
        LifeDeltaSpec::Dynamic(parse_dynamic_amount_spec(delta_val, "life.delta")?)
    } else {
        LifeDeltaSpec::Fixed(req_positive_u32_field(map, "delta", "life")?)
    };

    Ok(LifeGainSpec { recipient, delta })
}

pub(crate) fn lower_life_gain_w8(
    schema_version: u16,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<MillDrawLifeOutcome> {
    let spec = parse_life_gain_spec(schema_version, map)?;
    if let (LifeRecipientSpec::Controller, LifeDeltaSpec::Fixed(amount)) =
        (&spec.recipient, &spec.delta)
    {
        if i32::try_from(*amount).is_ok() {
            return Ok(MillDrawLifeOutcome::Lowered(Operation::GainLife {
                amount: *amount,
            }));
        }
    }
    let _recipient_hint = match spec.recipient {
        LifeRecipientSpec::Controller => Some(RecipientRef::Controller),
        LifeRecipientSpec::Target0 if is_single_player_target(targets) => {
            Some(RecipientRef::AnnouncedTarget { slot: 0 })
        }
        LifeRecipientSpec::ContextPlayer => Some(RecipientRef::ContextPlayer),
        _ => None,
    };
    Ok(MillDrawLifeOutcome::NeedsRuntimeVariant(format!(
        "life gain variant ({:?}) requires GainLifeAmount recipient/amount admission",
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
    fn parses_targeted_and_context_life_gain_specs() {
        let targeted = as_map(json!({
            "op": "life",
            "player": "$target.0",
            "delta": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 }
        }));
        let spec = parse_life_gain_spec(6, &targeted).expect("valid targeted X life");
        assert_eq!(spec.recipient, LifeRecipientSpec::Target0);
        assert!(matches!(
            spec.delta,
            LifeDeltaSpec::Dynamic(DynamicAmountSpec::CastXEffectAmount { coefficient: 1, .. })
        ));

        let upkeep_hand = as_map(json!({
            "op": "life",
            "player": "$context.player",
            "delta": {
                "kind": "scalar_effect_amount",
                "binding_id": null,
                "characteristic": null,
                "coefficient": 1,
                "hand_difference": {
                    "constant": 4,
                    "direction": "hand_minus_constant",
                    "schema_version": 1
                },
                "history_fact": null,
                "origin": "upkeep_paper_hand_excess",
                "schema_version": 1
            }
        }));
        let spec2 = parse_life_gain_spec(6, &upkeep_hand).expect("valid hand diff life");
        assert_eq!(spec2.recipient, LifeRecipientSpec::ContextPlayer);

        let multi_target_ctrl = as_map(json!({
            "op": "life",
            "player": "$controller",
            "delta": 3
        }));
        let lowered = lower_life_gain_w8(
            6,
            &multi_target_ctrl,
            &[TargetRequirement::Creature, TargetRequirement::Creature],
        )
        .expect("controller life gain lowers with 2 targets");
        assert_eq!(
            lowered,
            MillDrawLifeOutcome::Lowered(Operation::GainLife { amount: 3 })
        );
    }

}
