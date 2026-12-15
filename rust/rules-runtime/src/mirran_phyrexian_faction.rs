//! Printed faction branch grammar for artifact cast and end-step artifact count results.

const ENTRY: &str = "as this enchantment enters, choose mirran or phyrexian.";
const MIRRAN: &str = "• mirran — whenever you cast an artifact spell, create a 1/1 colorless myr artifact creature token.";
const PHYREXIAN: &str = concat!(
    "• phyrexian — at the beginning of your end step, draw a card, then discard a card. ",
    "then if there are fifteen or more artifact cards in your graveyard, target opponent loses the game."
);

#[cfg_attr(feature = "python", pyo3::pyfunction)]
pub(crate) fn native_mirran_phyrexian_family(entry: &str, mirran: &str, phyrexian: &str) -> bool {
    (entry, mirran, phyrexian) == (ENTRY, MIRRAN, PHYREXIAN)
}

#[cfg_attr(feature = "python", pyo3::pyfunction)]
pub(crate) fn native_mirran_phyrexian_branch(line: &str) -> Option<&'static str> {
    match line {
        MIRRAN => Some("Mirran"),
        PHYREXIAN => Some("Phyrexian"),
        _ => None,
    }
}
