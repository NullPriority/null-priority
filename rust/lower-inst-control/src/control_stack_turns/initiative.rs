//! Initiative instruction lowering (`take_initiative` marker inside `choose_option`, CR 725).
//!
//! Partitioned verbatim from `w8_static_ascend_init.rs`.

#![allow(dead_code)]

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, exact_str, has_exact_keys, require_version_one,
};
use np_lower_continuous_effects::static_effects::ascend::{require_capability, require_v6};

pub(crate) const CAP_TAKE_INITIATIVE: &str = "variant.initiative.take";

const TAKE_INITIATIVE_INST_KEYS: &[&str] = &["op", "player", "take_initiative"];
const TAKE_INITIATIVE_PAYLOAD_KEYS: &[&str] = &["schema_version"];

/// Typed instruction spec for the `take_initiative` `choose_option` marker (CR 725).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TakeInitiativeSpec {
    pub(crate) schema_version: u8,
}

impl TakeInitiativeSpec {
    pub(crate) const fn requires_v6(&self) -> bool {
        true
    }

    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if self.schema_version != 1 {
            return Err(LoweringError::native(format!(
                "take_initiative requires schema_version == 1, got {}",
                self.schema_version
            )));
        }
        Ok(())
    }
}

/// Lowers the `take_initiative` marker shape inside a `choose_option` instruction:
/// `{"op": "choose_option", "player": "$controller", "take_initiative": {"schema_version": 1}}`.
pub fn lower_take_initiative_instruction(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<TakeInitiativeSpec> {
    require_v6(ctx, "take_initiative")?;
    if let Some(ability) = ctx.current_ability {
        require_capability(ability, CAP_TAKE_INITIATIVE, "take_initiative")?;
    }
    for key in map.keys() {
        if !TAKE_INITIATIVE_INST_KEYS.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "take_initiative instruction has unsupported field `{key}`"
            )));
        }
    }
    for key in TAKE_INITIATIVE_INST_KEYS {
        if !map.contains_key(*key) {
            return Err(LoweringError::native(format!(
                "take_initiative instruction missing required field `{key}`"
            )));
        }
    }
    let op = exact_str(&map["op"], "take_initiative.op")?;
    if op != "choose_option" {
        return Err(LoweringError::native(format!(
            "take_initiative requires op == \"choose_option\", got {op:?}"
        )));
    }
    let player = exact_str(&map["player"], "take_initiative.player")?;
    if player != "$controller" {
        return Err(LoweringError::native(format!(
            "take_initiative requires player == \"$controller\", got {player:?}"
        )));
    }
    let payload = has_exact_keys(
        &map["take_initiative"],
        TAKE_INITIATIVE_PAYLOAD_KEYS,
        "take_initiative.payload",
    )?;
    require_version_one(&payload["schema_version"], "take_initiative.schema_version")?;
    let spec = TakeInitiativeSpec { schema_version: 1 };
    spec.validate()?;
    Ok(spec)
}
