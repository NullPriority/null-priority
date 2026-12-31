#![allow(dead_code)]

use crate::lowering::context::{LoweringResult, err};
use crate::lowering::instructions::control_stack_turns::counterspell::require_schema_v6;

/// Fail-closed validation hook for `card.cycled.self` triggers (`schema_version >= 6`).
/// Ensures callers validate envelope shape while refusing to alias onto `Timing::Discard`.
pub(crate) fn validate_cycled_self_trigger_envelope(
    schema_version: u32,
    ability_kind: &str,
    active_zone: &str,
    event: &str,
) -> LoweringResult<()> {
    require_schema_v6(schema_version, "card.cycled.self trigger")?;
    if ability_kind != "triggered" || active_zone != "hand" || event != "card.cycled.self" {
        return Err(err(format!(
            "unsupported cycling trigger envelope ({ability_kind}, {active_zone}, {event})"
        )));
    }
    Err(err(
        "card.cycled.self trigger requires a dedicated Timing::Cycled event (separate from Timing::Discard to avoid double-triggering)",
    ))
}
