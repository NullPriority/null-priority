//! Pair a private controller look with permission to play only the top land.

use super::{
    AbilityIR, AbilityKind, CastPermission, HANDLER_LIBRARY_TOP_VISIBILITY,
    LIBRARY_TOP_ACTION_CAPABILITY, LIBRARY_TOP_ACTION_HANDLER_ID,
    LIBRARY_TOP_VISIBILITY_CAPABILITY, LibraryTopScope, LibraryTopVisibility,
    LoweringContext, LoweringError, LoweringResult, StaticActionPermission, TopOfLibraryFilter,
    char_slice, lower_library_top_action, lower_static_action_permission, source_span,
    verify_front_source_line,
};
use serde_json::Value;

const PRINTED_CLAUSE: &str =
    "You may look at the top card of your library any time, and you may play lands from the top of your library.";

pub(super) fn lower_combined(
    ctx: &LoweringContext<'_>, ability: &AbilityIR,
) -> LoweringResult<Option<StaticActionPermission>> {
    let handler = |id| ability.handlers.iter()
        .find(|row| row.get("handler_id").and_then(Value::as_str) == Some(id));
    let (Some(look), Some(play)) =
        (handler(HANDLER_LIBRARY_TOP_VISIBILITY), handler(LIBRARY_TOP_ACTION_HANDLER_ID))
    else { return Ok(None); };
    let invalid = || LoweringError::native("private top-land permission lacks its exact printed pair");
    if ctx.schema_version < 6 || ability.handlers.len() != 2
        || !ability.has_capability(LIBRARY_TOP_ACTION_CAPABILITY)
        || !ability.has_capability(LIBRARY_TOP_VISIBILITY_CAPABILITY)
    {
        return Err(invalid());
    }
    let (start,end,line) = source_span(ability).ok_or_else(invalid)?;
    verify_front_source_line(ctx,ability,line,PRINTED_CLAUSE,"private top-land permission")?;
    if char_slice(&ctx.face.ok_or_else(invalid)?.oracle_text,start,end) != Some(PRINTED_CLAUSE) {
        return Err(invalid());
    }

    // Apply each ordinary carrier's closed checks with the exact two handlers
    // already authenticated on the same source slot.
    let mut component = ability.clone();
    component.handlers = vec![look.clone()];
    if lower_static_action_permission(ctx,&component)? != Some(StaticActionPermission::LibraryTopVisibility {
        visibility: LibraryTopVisibility::Controller, scope: LibraryTopScope::Controller,
    }) {
        return Err(invalid());
    }
    component.handlers = vec![play.clone()];
    if lower_library_top_action(&component)? != Some(AbilityKind::CastPermission {
        permission: CastPermission::PlayFromTopOfLibrary { filter: TopOfLibraryFilter::Lands },
    }) {
        return Err(invalid());
    }
    Ok(Some(StaticActionPermission::LookAndPlayOwnLibraryTopLands))
}
