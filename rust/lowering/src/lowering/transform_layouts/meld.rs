//! Meld result definition admission gate predicate (`lowering/mod.rs:682-685`).

/// Returns `true` when a card record matches the `lowering/mod.rs:682-685` gate
/// requiring derivative catalog admission (non-land `layout == "meld"` with
/// empty `mana_cost`).
pub(crate) fn is_meld_result_needing_catalog_admission(
    layout: &str,
    is_land: bool,
    raw_mana_cost: &str,
) -> bool {
    layout == "meld" && !is_land && raw_mana_cost.trim().is_empty()
}
