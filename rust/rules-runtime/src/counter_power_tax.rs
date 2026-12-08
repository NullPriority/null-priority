//! Recognize the closed ordered announced-counter and maximum-power-toll result.

pub(crate) fn matches_result(text: &str) -> bool {
    text.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .eq_ignore_ascii_case(concat!(
            "Put X +1/+1 counters on target creature you control. ",
            "Then counter up to one target spell unless its controller pays mana equal to ",
            "the greatest power among creatures you control.",
        ))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn keeps_separate_target_counts_and_result_order() {
        let text = concat!(
            "Put X +1/+1 counters on target creature you control. ",
            "Then counter up to one target spell unless its controller pays mana equal to ",
            "the greatest power among creatures you control.",
        );
        assert!(matches_result(text));
        assert!(!matches_result(&text.replace("up to one ", "")));
        assert!(!matches_result(&text.replace(
            "greatest power among creatures you control",
            "that creature's power"
        )));
    }
}
