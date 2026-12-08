//! A private draw from a controlled source's actual noncombat damage to an opponent.

pub(crate) fn noncombat_opponent_draw_text(normalized: &str) -> bool {
    matches!(
        normalized.strip_suffix('.').unwrap_or(normalized),
        "whenever a source you control deals noncombat damage to an opponent, you draw that many cards"
            | "whenever a source you control deals noncombat damage to an opponent, draw that many cards"
    )
}

pub(crate) fn distinct_known_players(source: &str, target: &str) -> bool {
    !source.is_empty()
        && !target.is_empty()
        && !source.starts_with('$')
        && !target.starts_with('$')
        && source != target
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn controlled_source_and_opponent_noncombat_qualifiers_are_independent() {
        let original = "whenever a source you control deals noncombat damage to an opponent, draw that many cards.";
        assert!(noncombat_opponent_draw_text(original));
        assert!(!noncombat_opponent_draw_text(
            &original.replace("noncombat", "combat")
        ));
        assert!(!noncombat_opponent_draw_text(
            &original.replace("an opponent", "a permanent")
        ));
        assert!(distinct_known_players("A", "B"));
        assert!(!distinct_known_players("A", "A"));
        assert!(!distinct_known_players("A", "$context.target"));
    }
}
