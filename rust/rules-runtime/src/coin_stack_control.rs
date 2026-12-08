//! Match one complete ordered coin result for its already announced spell.

pub(crate) fn matches_spell(text: &str) -> bool {
    text.split_whitespace().collect::<Vec<_>>().join(" ").eq_ignore_ascii_case(concat!(
        "Choose target spell, then flip a coin. If you win the flip, gain control of that spell ",
        "and you may choose new targets for it. If you lose the flip, counter that spell.",
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn spell_choice_precedes_random_outcome_and_losing_counters_the_same_target() {
        let text = concat!(
            "Choose target spell, then flip a coin. If you win the flip, gain control of that spell ",
            "and you may choose new targets for it. If you lose the flip, counter that spell.",
        );
        assert!(matches_spell(text));
        assert!(!matches_spell(
            &text.replace("counter that spell", "counter a spell")
        ));
        assert!(!matches_spell(
            &text.replace("target spell", "target ability")
        ));
    }
}
