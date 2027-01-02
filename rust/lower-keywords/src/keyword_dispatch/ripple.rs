//! Printed Ripple closure for its native self-cast trigger.

use super::{AbilityDefinition, AbilityIR, CardRecord};
use np_card_program::artifacts::instruction::TopLibraryCast;

pub(super) fn printed_ripple_four(
    record: &CardRecord,
    ability: &AbilityDefinition,
    source: &AbilityIR,
    line: &str,
    hooks: &crate::KeywordDispatchHooks,
) -> bool {
    let Some(tail) = line.strip_prefix("Ripple 4") else { return false; };
    let printed_count = tail.is_empty()
        || tail.strip_prefix(" (").and_then(|reminder| reminder.strip_suffix(')'))
            .is_some_and(|reminder| !reminder.is_empty());
    printed_count
        && source.key == format!("{}:{}", record.oracle_id, source.ability_id)
        && source.resolved_face_id().zip(source.source_line()).is_some_and(|(face, line)|
            source.ability_id == format!("trigger:{face}:n{line}"))
        && (hooks.top_library_cast_plan)(source)
            == Some(TopLibraryCast::RevealFourSharedName)
        && TopLibraryCast::RevealFourSharedName.matches_ability(ability)
}
