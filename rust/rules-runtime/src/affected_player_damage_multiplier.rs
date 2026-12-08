//! Close the affected-player multiplier independently of any damage source.

pub(crate) fn source_damage_multiplier_subject(text: &str) -> Option<&str> {
    let prefix_splits = ["when ", "whenever "];
    let prefix = prefix_splits.into_iter().find_map(|prefix| {
        text.get(..prefix.len())
            .filter(|head| head.eq_ignore_ascii_case(prefix))
            .map(|_| prefix.len())
    })?;
    let tail = " deals combat damage to a player, until your next turn, if a source would deal damage to that player or a permanent that player controls, it deals double that damage instead.";
    let remainder = &text[prefix..];
    let offset = remainder.len().checked_sub(tail.len())?;
    let (source, effect) = remainder.split_at_checked(offset)?;
    (!source.is_empty() && effect.eq_ignore_ascii_case(tail)).then_some(source)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn attacker_only_establishes_the_affected_player() {
        let encoded = "When Wharf Pilot deals combat damage to a player, until your next turn, if a source would deal damage to that player or a permanent that player controls, it deals double that damage instead.";
        assert_eq!(
            source_damage_multiplier_subject(encoded),
            Some("Wharf Pilot")
        );
        assert_eq!(
            source_damage_multiplier_subject(
                &encoded.replace("a source would deal", "a source you control would deal")
            ),
            None
        );
        assert_eq!(
            source_damage_multiplier_subject(
                &encoded.replace("until your next turn", "until end of turn")
            ),
            None
        );
    }
}
