//! Unearth and graveyard self-battlefield admission lowering handlers.
//!
//! Extracted verbatim from `w7_inst_graveyard_mill.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{LoweringContext, LoweringResult, err};
use crate::lowering::instructions::zone_moves::graveyard_return::{
    require_exact_keys, require_str,
};

pub(crate) fn lower_unearth(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["action", "op"], "unearth")?;
    if require_str(map, "action", "unearth")? != "return" {
        return Err(err("`unearth` requires `action: \"return\"`"));
    }
    if ctx.schema_version < 6 {
        return Err(err("`unearth` requires schema version 6+"));
    }
    let ab = ctx
        .current_ability
        .ok_or_else(|| err("`unearth` requires an active ability context"))?;
    if ab.event != "activate" || ab.active_zone != "graveyard" || !targets.is_empty() {
        return Err(err(
            "`unearth` requires an untargeted activated ability in the graveyard",
        ));
    }
    Ok(Operation::UnearthSource)
}

// ---------------------------------------------------------------------------
// 2. reanimate (dist=18, solo=7, ex: Demonic Gifts)
// ---------------------------------------------------------------------------


pub(crate) fn is_graveyard_self_battlefield_admitted(ctx: &LoweringContext<'_>) -> bool {
    ctx.schema_version >= 6
        && ctx.current_ability.is_some_and(|ab| {
            ab.event == "permanent.graveyard.self" && ab.active_zone == "battlefield"
        })
}

// ---------------------------------------------------------------------------
// 11. Source-granted Escape (dist=2, solo=0, ex: Underworld Breach)
// ---------------------------------------------------------------------------
