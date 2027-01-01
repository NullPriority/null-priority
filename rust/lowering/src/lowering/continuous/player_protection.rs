//! Exact player protection from sources controlled by other players.

use serde_json::json;
use _np_rules_native::game::artifacts::{AbilityKind, PlayerTargetProtection};

use crate::lowering::context::{LoweringContext, LoweringResult, err};
use crate::lowering::input::AbilityIR;
use super::common::require_static_shell;

pub(super) fn lower(ctx: &LoweringContext<'_>, source: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    const HANDLER: &str = "ability.static.controller-opponent-protection.v1";
    if !source.handlers.iter().any(|handler| handler["handler_id"] == HANDLER) { return Ok(None); }
    if ctx.schema_version != 6 || source.template_id() != Some("controller-protection-from-opponent-players-v1")
        || source.requires_arbiter || source.trust_level != "trusted" || !source.modes.is_empty()
        || !["protection.player.from_each_opponent","protection.typed.debt","target.revalidate_resolution"]
            .iter().all(|cap| source.has_capability(cap))
        || source.handlers != [json!({"handler_id":HANDLER,"schema_version":1,"event":"characteristics.evaluate"})]
    {
        return Err(err("player protection needs its exact opponent-controlled source scope"));
    }
    require_static_shell(source, "characteristics.evaluate")?;
    Ok(Some(AbilityKind::ControllerPlayerTargetProtection {
        protection: PlayerTargetProtection::ProtectionFromOpponents,
    }))
}
