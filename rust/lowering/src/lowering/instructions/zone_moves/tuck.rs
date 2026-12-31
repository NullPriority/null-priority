//! Closed lowering helpers for `tuck` (split from `w9_bounce_exile_destroy.rs`).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::state::LibraryPosition;

use crate::lowering::context::{
    LoweringContext, LoweringResult, err,
    require_exact_keys_for_op as require_exact_keys,
};

use super::destruction::{
    is_battlefield_object_target, is_graveyard_target, req_str, require_target_slot,
};

fn parse_tuck_position(value: &Value, op: &str) -> LoweringResult<TuckDestination> {
    match value {
        Value::String(s) if s == "top" => Ok(TuckDestination::Library(LibraryPosition::Top)),
        Value::String(s) if s == "bottom" => Ok(TuckDestination::Library(LibraryPosition::Bottom)),
        Value::String(s) if s == "shuffle" => Ok(TuckDestination::Shuffle),
        Value::String(s) if s == "owner_choice" => Err(err(format!(
            "`{op}` position `owner_choice` has no native Operation variant (gap: choice.target_owner.library_position)"
        ))),
        Value::Number(n) => {
            let ordinal = n
                .as_u64()
                .ok_or_else(|| err(format!("`{op}` library position must be an integer")))?;
            if (2..=4).contains(&ordinal) {
                Ok(TuckDestination::Library(LibraryPosition::FromTop(
                    ordinal as usize,
                )))
            } else {
                Err(err(format!(
                    "`{op}` library ordinal position `{ordinal}` is outside supported range 2..=4"
                )))
            }
        }
        _ => Err(err(format!(
            "`{op}` requires `position` to be `top`, `bottom`, `shuffle`, or integer 2..=4"
        ))),
    }
}

enum TuckDestination {
    Library(LibraryPosition),
    Shuffle,
}

/// Closed lowerer for `"tuck"`.
///
/// - `card == "$target.<slot>"` with `position: "top" | "bottom" | 2..=4` ->
///   `Operation::MoveToOwnerLibrary { target: slot, position }`.
/// - `card == "$target.<slot>"` with `position: "shuffle"` ->
///   `Operation::ShuffleTargetIntoOwnerLibrary { target: slot }`.
/// - Fails closed on `owner_choice`, out-of-bounds slots, and non-battlefield/graveyard targets.
pub(crate) fn lower_tuck(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card", "position"], "tuck")?;
    let card = req_str(map, "card", "tuck")?;
    let (slot, target) = require_target_slot(card, targets, "tuck")?;
    if !is_battlefield_object_target(target) && !is_graveyard_target(target) {
        return Err(err(
            "`tuck` requires a battlefield permanent or graveyard target slot",
        ));
    }
    match parse_tuck_position(&map["position"], "tuck")? {
        TuckDestination::Library(position) => Ok(Operation::MoveToOwnerLibrary {
            target: slot,
            position,
        }),
        TuckDestination::Shuffle => Ok(Operation::ShuffleTargetIntoOwnerLibrary { target: slot }),
    }
}

