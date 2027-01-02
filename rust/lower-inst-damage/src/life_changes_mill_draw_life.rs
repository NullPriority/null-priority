//! Targeted and context life gain lowering split verbatim from
//! `w8_inst_mill_draw_life.rs`.
//!
//! Covers:
//! - `life gain requires \`$controller\` and bounded target scope` (27 cards)
//!
//! Strictness guarantees:
//! - Strict `#[serde(deny_unknown_fields)]` on every typed spec.
//! - Explicit `schema_version >= 6` gating on every `pub` parser/lowering entrypoint.
//! - Zero `todo!`/`unimplemented!`, zero card-name dispatch.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::recipient::RecipientRef;
use np_lowering_input::context::{
    LoweringResult, err, require_exact_keys_in_label as require_exact_keys,
};

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub const OP_LIFE: &str = "life";

fn require_w8_schema_version(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < 6 {
        return Err(err(format!("{label} requires schema version 6+")));
    }
    Ok(())
}

fn req_str_field<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a str> {
    map.get(key)
        .ok_or_else(|| err(format!("missing required key `{key}` in {label}")))?
        .as_str()
        .ok_or_else(|| err(format!("field `{label}.{key}` must be a string")))
}

fn req_positive_u32_field(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u32> {
    let val = map
        .get(key)
        .ok_or_else(|| err(format!("missing required key `{key}` in {label}")))?;
    let n = val
        .as_u64()
        .ok_or_else(|| err(format!("field `{label}.{key}` must be a positive integer")))?;
    if n == 0 || n > u64::from(u32::MAX) {
        return Err(err(format!("field `{label}.{key}` must be a positive u32")));
    }
    Ok(n as u32)
}

fn is_single_player_target(targets: &[TargetRequirement]) -> bool {
    matches!(
        targets,
        [TargetRequirement::Player
            | TargetRequirement::OpponentPlayer
            | TargetRequirement::TargetController]
    )
}

// ---------------------------------------------------------------------------
// 3. Life Gain Specs
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum LifeRecipientSpec {
    Controller,
    Target0,
    TargetGroupClause0,
    ContextPlayer,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum LifeDeltaSpec<D = Value> {
    Fixed(u32),
    Dynamic(D),
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub struct LifeGainSpec<D = Value> {
    pub recipient: LifeRecipientSpec,
    pub delta: LifeDeltaSpec<D>,
}

/// Outcome returned by `lower_life_gain_w8`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum LifeGainW8Outcome {
    Lowered(Operation),
    NeedsRuntimeVariant(String),
}

pub fn parse_life_gain_spec<D>(
    schema_version: u16,
    map: &Map<String, Value>,
    parse_dynamic_amount_spec: impl Fn(&Value, &str) -> LoweringResult<D>,
) -> LoweringResult<LifeGainSpec<D>> {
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

pub fn lower_life_gain_w8<D>(
    schema_version: u16,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    parse_dynamic_amount_spec: impl Fn(&Value, &str) -> LoweringResult<D>,
) -> LoweringResult<LifeGainW8Outcome> {
    let spec = parse_life_gain_spec(schema_version, map, parse_dynamic_amount_spec)?;
    if let (LifeRecipientSpec::Controller, LifeDeltaSpec::Fixed(amount)) =
        (&spec.recipient, &spec.delta)
    {
        if i32::try_from(*amount).is_ok() {
            return Ok(LifeGainW8Outcome::Lowered(Operation::GainLife {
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
    Ok(LifeGainW8Outcome::NeedsRuntimeVariant(format!(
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

    fn parse_dynamic_stub(v: &Value, _label: &str) -> LoweringResult<Value> {
        Ok(v.clone())
    }

    #[test]
    fn parses_targeted_and_context_life_gain_specs() {
        let targeted = as_map(json!({
            "op": "life",
            "player": "$target.0",
            "delta": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 }
        }));
        let spec = parse_life_gain_spec(6, &targeted, parse_dynamic_stub)
            .expect("valid targeted X life");
        assert_eq!(spec.recipient, LifeRecipientSpec::Target0);
        assert!(matches!(
            spec.delta,
            LifeDeltaSpec::Dynamic(ref v)
                if v["kind"] == "cast_x_effect_amount" && v["coefficient"] == 1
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
        let spec2 = parse_life_gain_spec(6, &upkeep_hand, parse_dynamic_stub)
            .expect("valid hand diff life");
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
            parse_dynamic_stub,
        )
        .expect("controller life gain lowers with 2 targets");
        assert_eq!(
            lowered,
            LifeGainW8Outcome::Lowered(Operation::GainLife { amount: 3 })
        );
    }
}
