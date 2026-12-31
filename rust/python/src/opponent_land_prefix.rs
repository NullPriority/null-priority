//! Exact complete opponent-prefix contract shared by compiler and host scan.

pub(crate) fn matches_trigger(text: &str) -> bool {
    text.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .eq_ignore_ascii_case(concat!(
            "Whenever you cast a spell, each opponent reveals cards from the top of their library ",
            "until they reveal a land card, then puts those cards into their graveyard.",
        ))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_revealed_cards_include_the_stopping_land() {
        let text = concat!(
            "Whenever you cast a spell, each opponent reveals cards from the top of their library ",
            "until they reveal a land card, then puts those cards into their graveyard.",
        );
        assert!(matches_trigger(text));
        assert!(!matches_trigger(
            &text.replace("those cards", "the other cards")
        ));
        assert!(!matches_trigger(
            &text.replace("each opponent", "target opponent")
        ));
    }
}
