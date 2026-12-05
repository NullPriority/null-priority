//! Scope an unbounded hand-cast permission to its original committed combat occurrence.

pub(crate) const VERSION: i64 = 8;

pub(crate) fn matches_result(text: &str) -> bool {
    text.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .eq_ignore_ascii_case("You may cast a spell from your hand without paying its mana cost.")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_original_controllers_unrestricted_hand_result_matches() {
        assert!(matches_result(
            "You may cast a spell from your hand without paying its mana cost."
        ));
        for invalid in [
            "You may cast a spell from their hand without paying its mana cost.",
            "You may cast a creature spell from your hand without paying its mana cost.",
            "Cast a spell from your hand without paying its mana cost.",
            "You may cast a spell from your hand without paying its mana cost. Draw a card.",
        ] {
            assert!(!matches_result(invalid));
        }
    }
}
