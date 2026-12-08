//! Bind a private search to colors observed after the preceding Ring choice.

use std::collections::BTreeSet;

pub(crate) fn ring_legendary_color_search_text(normalized: &str) -> bool {
    normalized
        == "the ring tempts you. search your library for a card that shares a color with a legendary creature you control, reveal it, put it into your hand, then shuffle."
}

pub(crate) fn union_public_colors(
    values: impl IntoIterator<Item = impl IntoIterator<Item = String>>,
) -> Vec<String> {
    values
        .into_iter()
        .flatten()
        .filter(|value| matches!(value.as_str(), "W" | "U" | "B" | "R" | "G"))
        .collect::<BTreeSet<_>>()
        .into_iter()
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn zero_colors_remain_empty_and_only_distinct_real_colors_are_retained() {
        assert!(union_public_colors(Vec::<Vec<String>>::new()).is_empty());
        assert_eq!(
            union_public_colors([["G".into(), "U".into()], ["G".into(), "C".into()]]),
            ["G", "U"]
        );
    }
}
