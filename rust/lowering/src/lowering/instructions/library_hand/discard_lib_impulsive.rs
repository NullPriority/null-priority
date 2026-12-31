//! Split verbatim from `w8_lib_impulsive.rs`: `discard_hands_then_draw` specs, validator, and tests.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringError, LoweringResult, exact_i32, exact_nonempty_str, exact_str, exact_str_list,
};
use crate::lowering::instructions::library_hand::selection_lib_impulsive::{
    DynamicAmountSpec, match_key_set, parse_dynamic_amount, require_exact_op,
    require_one_of, require_positive_u16, require_program_schema_v6, required_field,
};

pub(crate) const OP_DISCARD_HANDS_THEN_DRAW: &str = "discard_hands_then_draw";

// ---------------------------------------------------------------------------
// 2. discard_hands_then_draw (20 wave7 cards; 22 corpus nodes / 2 keysets)
// ---------------------------------------------------------------------------

const WHEEL_KEYS_STANDARD: &[&str] = &[
    "actor",
    "offset",
    "op",
    "players",
    "reduction",
    "schema_version",
];
const WHEEL_KEYS_PROMPT: &[&str] = &[
    "actor",
    "count",
    "op",
    "players",
    "prompt",
    "schema_version",
];

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) enum WheelPlayers {
    All,
    Opponents,
    Explicit(Vec<String>),
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) enum WheelReduction {
    Own,
    Greatest,
    None,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) enum DiscardHandsThenDrawSpec {
    Standard {
        schema_version: u16,
        actor: String,
        players: WheelPlayers,
        reduction: WheelReduction,
        offset: i32,
    },
    PromptedCount {
        schema_version: u16,
        actor: String,
        players: WheelPlayers,
        count: DynamicAmountSpec,
        prompt: String,
    },
}

fn parse_wheel_players(value: &Value, label: &str) -> LoweringResult<WheelPlayers> {
    match value {
        Value::String(s) if s == "all" => Ok(WheelPlayers::All),
        Value::String(s) if s == "opponents" => Ok(WheelPlayers::Opponents),
        Value::Array(_) => {
            let list = exact_str_list(value, label)?;
            if list.is_empty() {
                return Err(LoweringError::native(format!(
                    "{label} array must be non-empty"
                )));
            }
            for entry in &list {
                if !matches!(
                    *entry,
                    "$controller"
                        | "$target.0"
                        | "$context.player"
                        | "$context.target"
                        | "$context.defending_player"
                ) {
                    return Err(LoweringError::native(format!(
                        "{label} contains unsupported player ref `{entry}`"
                    )));
                }
            }
            Ok(WheelPlayers::Explicit(
                list.into_iter().map(ToOwned::to_owned).collect(),
            ))
        }
        _ => Err(LoweringError::native(format!(
            "{label} must be `all`, `opponents`, or non-empty player-ref array"
        ))),
    }
}

pub(crate) fn parse_discard_hands_then_draw(
    map: &Map<String, Value>,
    program_schema_version: u16,
) -> LoweringResult<DiscardHandsThenDrawSpec> {
    require_program_schema_v6(program_schema_version, OP_DISCARD_HANDS_THEN_DRAW)?;
    require_exact_op(map, OP_DISCARD_HANDS_THEN_DRAW)?;
    let variant = match_key_set(
        map,
        &[WHEEL_KEYS_STANDARD, WHEEL_KEYS_PROMPT],
        OP_DISCARD_HANDS_THEN_DRAW,
    )?;
    let schema_version = require_positive_u16(
        required_field(map, "schema_version", OP_DISCARD_HANDS_THEN_DRAW)?,
        "discard_hands_then_draw.schema_version",
    )?;
    let actor = require_one_of(
        required_field(map, "actor", OP_DISCARD_HANDS_THEN_DRAW)?,
        &["$controller"],
        "discard_hands_then_draw.actor",
    )?
    .to_owned();
    let players = parse_wheel_players(
        required_field(map, "players", OP_DISCARD_HANDS_THEN_DRAW)?,
        "discard_hands_then_draw.players",
    )?;

    if variant == 0 {
        let reduction = match exact_str(
            required_field(map, "reduction", OP_DISCARD_HANDS_THEN_DRAW)?,
            "discard_hands_then_draw.reduction",
        )? {
            "own" => WheelReduction::Own,
            "greatest" => WheelReduction::Greatest,
            "none" => WheelReduction::None,
            other => {
                return Err(LoweringError::native(format!(
                    "discard_hands_then_draw.reduction has unsupported value `{other}`"
                )));
            }
        };
        let offset = exact_i32(
            required_field(map, "offset", OP_DISCARD_HANDS_THEN_DRAW)?,
            "discard_hands_then_draw.offset",
        )?;
        Ok(DiscardHandsThenDrawSpec::Standard {
            schema_version,
            actor,
            players,
            reduction,
            offset,
        })
    } else {
        let count = parse_dynamic_amount(
            required_field(map, "count", OP_DISCARD_HANDS_THEN_DRAW)?,
            "discard_hands_then_draw.count",
        )?;
        let prompt = exact_nonempty_str(
            required_field(map, "prompt", OP_DISCARD_HANDS_THEN_DRAW)?,
            "discard_hands_then_draw.prompt",
        )?
        .to_owned();
        Ok(DiscardHandsThenDrawSpec::PromptedCount {
            schema_version,
            actor,
            players,
            count,
            prompt,
        })
    }
}


#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    #[test]
    fn discard_hands_then_draw_validates_standard_and_prompt_shapes() {
        let std_node = json!({
            "op": "discard_hands_then_draw",
            "schema_version": 1,
            "actor": "$controller",
            "players": "all",
            "reduction": "greatest",
            "offset": 0
        });
        let spec = parse_discard_hands_then_draw(std_node.as_object().unwrap(), 6).unwrap();
        assert!(matches!(spec, DiscardHandsThenDrawSpec::Standard { .. }));

        let prompt_node = json!({
            "op": "discard_hands_then_draw",
            "schema_version": 2,
            "actor": "$controller",
            "players": ["$controller"],
            "count": {
                "kind": "cast_x_effect_amount",
                "coefficient": 1,
                "schema_version": 1
            },
            "prompt": "Choose cards to discard."
        });
        let spec = parse_discard_hands_then_draw(prompt_node.as_object().unwrap(), 6).unwrap();
        assert!(matches!(
            spec,
            DiscardHandsThenDrawSpec::PromptedCount { .. }
        ));
    }

    #[test]
    fn discard_hands_then_draw_accepts_defending_player_and_context_target() {
        let robber_fly = json!({
            "op": "discard_hands_then_draw",
            "schema_version": 3,
            "actor": "$controller",
            "players": ["$context.defending_player"],
            "reduction": "own",
            "offset": 0
        });
        let spec = parse_discard_hands_then_draw(robber_fly.as_object().unwrap(), 6).unwrap();
        assert!(matches!(
            spec,
            DiscardHandsThenDrawSpec::Standard {
                players: WheelPlayers::Explicit(ref refs),
                reduction: WheelReduction::Own,
                offset: 0,
                ..
            } if refs == &["$context.defending_player"]
        ));

        let shocker = json!({
            "op": "discard_hands_then_draw",
            "schema_version": 3,
            "actor": "$controller",
            "players": ["$context.target"],
            "reduction": "own",
            "offset": 0
        });
        let spec = parse_discard_hands_then_draw(shocker.as_object().unwrap(), 6).unwrap();
        assert!(matches!(
            spec,
            DiscardHandsThenDrawSpec::Standard {
                players: WheelPlayers::Explicit(ref refs),
                ..
            } if refs == &["$context.target"]
        ));
    }
}
