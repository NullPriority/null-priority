//! Graveyard-to-library recycle and land-prefix mill lowering handlers.
//!
//! Extracted verbatim from `w7_inst_graveyard_mill.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{LoweringContext, LoweringResult, err};
use crate::lowering::instructions::zone_moves::graveyard_return::{
    require_exact_keys, require_positive_u32, require_str,
};
// [refactor] split from w8_graveyard_hand_ext

pub(crate) fn lower_recycle_graveyards_into_libraries(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if !targets.is_empty() {
        return Err(err(
            "`recycle_graveyards_into_libraries` does not accept target requirements",
        ));
    }
    let spec = crate::lowering::instructions::library_hand::recycle_graveyard_hand_ext::parse_recycle_graveyards_into_libraries(map)?;
    Err(err(format!(
        "`recycle_graveyards_into_libraries` (v={}, player={:?}, scope={:?}, mode={:?}) requires missing native artifact variant `Operation::RecycleGraveyardsIntoLibraries` (`PublicZoneSelection::Filtered` only allows destinations Hand/Exile/Command, not `Zone::Library`, and cannot return owned commanders)",
        spec.schema_version, spec.player, spec.scope, spec.mode
    )))
}

// ---------------------------------------------------------------------------
// 4. choose_own_graveyard_return (dist=17, solo=12, ex: Incarnation Technique)
// ---------------------------------------------------------------------------


pub(crate) fn lower_opponent_land_prefix_to_graveyard(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let sv = map
        .get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| {
            err("`opponent_land_prefix_to_graveyard` requires integer `schema_version`")
        })?;
    match sv {
        1 => {
            require_exact_keys(
                map,
                &["controller", "op", "schema_version"],
                "opponent_land_prefix_to_graveyard",
            )?;
        }
        2 => {
            require_exact_keys(
                map,
                &[
                    "controller",
                    "land_count",
                    "op",
                    "schema_version",
                    "target_player",
                ],
                "opponent_land_prefix_to_graveyard",
            )?;
            let _n = require_positive_u32(map, "land_count", "opponent_land_prefix_to_graveyard")?;
            let _tp = require_str(map, "target_player", "opponent_land_prefix_to_graveyard")?;
        }
        _ => {
            return Err(err(format!(
                "`opponent_land_prefix_to_graveyard` has unsupported `schema_version`: {sv}"
            )));
        }
    }
    if require_str(map, "controller", "opponent_land_prefix_to_graveyard")? != "$controller" {
        return Err(err(
            "`opponent_land_prefix_to_graveyard` requires `controller: \"$controller\"`",
        ));
    }
    Err(err(
        "`opponent_land_prefix_to_graveyard` requires missing `LibraryInstruction` variant for reveal-until-N-lands-then-graveyard",
    ))
}
