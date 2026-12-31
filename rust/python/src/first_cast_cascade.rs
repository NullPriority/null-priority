//! Exact printed grammar and original cast ordinal for first-spell Cascade.

pub(crate) fn matches_grant(text: &str) -> bool {
    text.eq_ignore_ascii_case("the first spell you cast each turn has cascade")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ordinary_first_spell_grammar_does_not_recognize_a_filtered_cast() {
        assert!(matches_grant(
            "the first spell you cast each turn has cascade"
        ));
        assert!(!matches_grant(
            "the first spell you cast from exile each turn has cascade"
        ));
        assert!(!matches_grant(
            "the first legendary spell you cast each turn has cascade"
        ));
    }
}
