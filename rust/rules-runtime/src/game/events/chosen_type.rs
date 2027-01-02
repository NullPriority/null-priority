//! Thin shim forwarding to `np_rules_events_core::chosen_type`.

pub(super) use np_rules_events_core::chosen_type::requires_receipt;
pub(crate) use np_rules_events_core::chosen_type::{matches, validate_journal};
pub(super) fn is_known(chosen: &str) -> bool {
    np_card_program::vocabulary::CREATURE_SUBTYPES.iter().any(|known| *known == chosen)
}
