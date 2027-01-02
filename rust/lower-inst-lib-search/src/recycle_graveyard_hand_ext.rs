//! Graveyard-to-library recycle strict specs and validators.
//!
//! Extracted verbatim from `w8_graveyard_hand_ext.rs`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use np_lowering_input::context::{LoweringError, LoweringResult, exact_str, exact_u16};
fn require_exact_map_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    let exact = map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key));
    if !exact {
        let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
        got.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label} has unexpected keys: got {got:?}, expected {expected:?}"
        )));
    }
    Ok(())
}

fn require_exact_op(map: &Map<String, Value>, expected_op: &str) -> LoweringResult<()> {
    let raw = map
        .get("op")
        .ok_or_else(|| LoweringError::native(format!("`{expected_op}` missing field `op`")))?;
    let op = exact_str(raw, &format!("`{expected_op}`.op"))?;
    if op != expected_op {
        return Err(LoweringError::native(format!(
            "expected op `{expected_op}`, got `{op}`"
        )));
    }
    Ok(())
}

fn require_true(value: &Value, label: &str) -> LoweringResult<()> {
    if !np_lowering_input::context::exact_bool(value, label)? {
        return Err(LoweringError::native(format!("{label} must be `true`")));
    }
    Ok(())
}

fn require_object<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))
}

// ---------------------------------------------------------------------------
// Opcode constants
// ---------------------------------------------------------------------------

pub const OP_RECYCLE_GY_TO_LIB: &str = "recycle_graveyards_into_libraries";

// ===========================================================================
// 2. recycle_graveyards_into_libraries
// ===========================================================================

const RECYCLE_OUTER_KEYS: &[&str] = &["op", "player", "recycling"];
const RECYCLE_PLAIN_KEYS: &[&str] = &["schema_version", "scope"];
const RECYCLE_INCLUDE_HAND_KEYS: &[&str] = &["include_hand", "schema_version", "scope"];
const RECYCLE_INCLUDE_SOURCE_KEYS: &[&str] = &["include_source", "schema_version", "scope"];
const RECYCLE_RANDOM_BOTTOM_KEYS: &[&str] = &["random_bottom", "schema_version", "scope"];
const RECYCLE_NONLAND_LIFE_KEYS: &[&str] = &["nonland_and_gain_life", "schema_version", "scope"];
const RECYCLE_COMMANDERS_KEYS: &[&str] = &["return_owned_commanders", "schema_version", "scope"];

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub enum RecyclePlayerRef {
    Controller,
    Target0,
    All,
    ContextOwner,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub enum RecycleScope {
    Controller,
    TargetPlayer,
    AllPlayers,
    ArrivalOwner,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub enum RecycleMode {
    Plain,
    IncludeHand,
    IncludeSource,
    RandomBottom,
    ArrivalOwner,
    NonlandAndGainLife,
    ReturnOwnedCommanders,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub struct RecycleGraveyardsSpec {
    pub player: RecyclePlayerRef,
    pub scope: RecycleScope,
    pub schema_version: u16,
    pub mode: RecycleMode,
}

fn parse_recycle_player(raw: &str) -> LoweringResult<RecyclePlayerRef> {
    match raw {
        "$controller" => Ok(RecyclePlayerRef::Controller),
        "$target.0" => Ok(RecyclePlayerRef::Target0),
        "all" => Ok(RecyclePlayerRef::All),
        "$context.owner" => Ok(RecyclePlayerRef::ContextOwner),
        other => Err(LoweringError::native(format!(
            "`{OP_RECYCLE_GY_TO_LIB}` has unsupported player {other:?}"
        ))),
    }
}

fn parse_recycle_scope(raw: &str) -> LoweringResult<RecycleScope> {
    match raw {
        "controller" => Ok(RecycleScope::Controller),
        "target_player" => Ok(RecycleScope::TargetPlayer),
        "all_players" => Ok(RecycleScope::AllPlayers),
        "arrival_owner" => Ok(RecycleScope::ArrivalOwner),
        other => Err(LoweringError::native(format!(
            "`{OP_RECYCLE_GY_TO_LIB}` has unsupported scope {other:?}"
        ))),
    }
}

pub fn parse_recycle_graveyards_into_libraries(
    map: &Map<String, Value>,
) -> LoweringResult<RecycleGraveyardsSpec> {
    require_exact_op(map, OP_RECYCLE_GY_TO_LIB)?;
    require_exact_map_keys(map, RECYCLE_OUTER_KEYS, OP_RECYCLE_GY_TO_LIB)?;

    let player = parse_recycle_player(exact_str(
        &map["player"],
        "`recycle_graveyards_into_libraries`.player",
    )?)?;
    let rec_label = "`recycle_graveyards_into_libraries`.recycling";
    let rec = require_object(&map["recycling"], rec_label)?;
    let sv = exact_u16(
        rec.get("schema_version")
            .ok_or_else(|| LoweringError::native(format!("{rec_label} missing schema_version")))?,
        &format!("{rec_label}.schema_version"),
    )?;
    let scope = parse_recycle_scope(exact_str(
        rec.get("scope")
            .ok_or_else(|| LoweringError::native(format!("{rec_label} missing scope")))?,
        &format!("{rec_label}.scope"),
    )?)?;

    let mode = match sv {
        1 => {
            require_exact_map_keys(rec, RECYCLE_PLAIN_KEYS, rec_label)?;
            let ok = matches!(
                (player, scope),
                (RecyclePlayerRef::Controller, RecycleScope::Controller)
                    | (RecyclePlayerRef::Target0, RecycleScope::TargetPlayer)
                    | (RecyclePlayerRef::All, RecycleScope::AllPlayers)
            );
            if !ok {
                return Err(LoweringError::native(format!(
                    "`{OP_RECYCLE_GY_TO_LIB}` v1 player/scope mismatch: {player:?}/{scope:?}"
                )));
            }
            RecycleMode::Plain
        }
        2 => {
            require_exact_map_keys(rec, RECYCLE_INCLUDE_HAND_KEYS, rec_label)?;
            require_true(&rec["include_hand"], &format!("{rec_label}.include_hand"))?;
            let ok = matches!(
                (player, scope),
                (RecyclePlayerRef::Controller, RecycleScope::Controller)
                    | (RecyclePlayerRef::All, RecycleScope::AllPlayers)
            );
            if !ok {
                return Err(LoweringError::native(format!(
                    "`{OP_RECYCLE_GY_TO_LIB}` v2 include_hand player/scope mismatch: {player:?}/{scope:?}"
                )));
            }
            RecycleMode::IncludeHand
        }
        3 => {
            require_exact_map_keys(rec, RECYCLE_INCLUDE_SOURCE_KEYS, rec_label)?;
            require_true(
                &rec["include_source"],
                &format!("{rec_label}.include_source"),
            )?;
            if (player, scope) != (RecyclePlayerRef::Controller, RecycleScope::Controller) {
                return Err(LoweringError::native(format!(
                    "`{OP_RECYCLE_GY_TO_LIB}` v3 include_source requires controller/controller"
                )));
            }
            RecycleMode::IncludeSource
        }
        4 => {
            require_exact_map_keys(rec, RECYCLE_RANDOM_BOTTOM_KEYS, rec_label)?;
            require_true(&rec["random_bottom"], &format!("{rec_label}.random_bottom"))?;
            if (player, scope) != (RecyclePlayerRef::Target0, RecycleScope::TargetPlayer) {
                return Err(LoweringError::native(format!(
                    "`{OP_RECYCLE_GY_TO_LIB}` v4 random_bottom requires $target.0/target_player"
                )));
            }
            RecycleMode::RandomBottom
        }
        5 => {
            require_exact_map_keys(rec, RECYCLE_PLAIN_KEYS, rec_label)?;
            if (player, scope) != (RecyclePlayerRef::ContextOwner, RecycleScope::ArrivalOwner) {
                return Err(LoweringError::native(format!(
                    "`{OP_RECYCLE_GY_TO_LIB}` v5 requires $context.owner/arrival_owner"
                )));
            }
            RecycleMode::ArrivalOwner
        }
        6 => {
            require_exact_map_keys(rec, RECYCLE_NONLAND_LIFE_KEYS, rec_label)?;
            require_true(
                &rec["nonland_and_gain_life"],
                &format!("{rec_label}.nonland_and_gain_life"),
            )?;
            if (player, scope) != (RecyclePlayerRef::Controller, RecycleScope::Controller) {
                return Err(LoweringError::native(format!(
                    "`{OP_RECYCLE_GY_TO_LIB}` v6 nonland_and_gain_life requires controller/controller"
                )));
            }
            RecycleMode::NonlandAndGainLife
        }
        7 => {
            require_exact_map_keys(rec, RECYCLE_COMMANDERS_KEYS, rec_label)?;
            require_true(
                &rec["return_owned_commanders"],
                &format!("{rec_label}.return_owned_commanders"),
            )?;
            if (player, scope) != (RecyclePlayerRef::Controller, RecycleScope::Controller) {
                return Err(LoweringError::native(format!(
                    "`{OP_RECYCLE_GY_TO_LIB}` v7 return_owned_commanders requires controller/controller"
                )));
            }
            RecycleMode::ReturnOwnedCommanders
        }
        other => {
            return Err(LoweringError::native(format!(
                "`{OP_RECYCLE_GY_TO_LIB}` has unsupported recycling.schema_version={other}"
            )));
        }
    };

    Ok(RecycleGraveyardsSpec {
        player,
        scope,
        schema_version: sv,
        mode,
    })
}


// ===========================================================================
// Focused unit tests
// ===========================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(value: &Value) -> &Map<String, Value> {
        value.as_object().expect("test JSON must be an object")
    }

    #[test]
    fn recycle_graveyards_validates_all_versions_and_rejects_mismatches() {
        let campfire = json!({
            "op": "recycle_graveyards_into_libraries",
            "player": "$controller",
            "recycling": {"return_owned_commanders": true, "schema_version": 7, "scope": "controller"}
        });
        assert_eq!(
            parse_recycle_graveyards_into_libraries(as_map(&campfire)).unwrap(),
            RecycleGraveyardsSpec {
                player: RecyclePlayerRef::Controller,
                scope: RecycleScope::Controller,
                schema_version: 7,
                mode: RecycleMode::ReturnOwnedCommanders,
            }
        );

        let endurance = json!({
            "op": "recycle_graveyards_into_libraries",
            "player": "$target.0",
            "recycling": {"random_bottom": true, "schema_version": 4, "scope": "target_player"}
        });
        assert_eq!(
            parse_recycle_graveyards_into_libraries(as_map(&endurance))
                .unwrap()
                .mode,
            RecycleMode::RandomBottom
        );

        let bad_scope = json!({
            "op": "recycle_graveyards_into_libraries",
            "player": "$controller",
            "recycling": {"random_bottom": true, "schema_version": 4, "scope": "target_player"}
        });
        assert!(parse_recycle_graveyards_into_libraries(as_map(&bad_scope)).is_err());
    }
}
