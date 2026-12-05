//! Closed printed player-result sequence grammar.

pub(crate) const FIXED_PAIR_DRAW_TEMPLATE: &str = "fixed-pair-player-draw-v1";
pub(crate) const GROUP_ID: &str = "target_0";
pub(crate) const GROUP_REFERENCE: &str = "$target_group.target_0";

pub(crate) enum Sequence {
    DrawTwo,
    HalfLibrary,
    Shared {
        relation: &'static str,
        clauses: Vec<Clause>,
    },
}

pub(crate) struct Clause {
    pub material: String,
    pub controller_life: bool,
}

fn begins_word(text: &str, words: &[&str]) -> bool {
    words.iter().any(|word| {
        text.strip_prefix(word).is_some_and(|tail| {
            !tail
                .chars()
                .next()
                .is_some_and(|c| c.is_alphanumeric() || c == '_')
        })
    })
}

fn starts_controller_life(text: &str) -> bool {
    text.strip_prefix("you ")
        .is_some_and(|tail| begins_word(tail, &["gain", "lose"]))
}

fn starts_target_result(text: &str) -> bool {
    begins_word(
        text,
        &[
            "draws", "mills", "discards", "exiles", "loses", "gains", "gets", "chooses", "reveals",
        ],
    ) || text.strip_prefix("puts ").is_some_and(|tail| {
        ["a ", "one ", "two ", "three "]
            .iter()
            .any(|prefix| tail.starts_with(prefix))
    })
}

fn split_result_clauses<'a>(body: &'a str, lower: &str) -> Vec<&'a str> {
    let mut clauses = Vec::new();
    let mut start = 0;
    let mut next = 0;
    for (cursor, _) in lower.char_indices() {
        if cursor < next {
            continue;
        }
        let suffix = &lower[cursor..];
        let delimiter = [", and ", ", then ", " and ", " then ", ", "]
            .into_iter()
            .find(|separator| {
                suffix
                    .strip_prefix(separator)
                    .is_some_and(starts_target_result)
            })
            .or_else(|| {
                suffix
                    .strip_prefix(". ")
                    .filter(|tail| starts_controller_life(tail))
                    .map(|_| ". ")
            });
        if let Some(delimiter) = delimiter {
            clauses.push(&body[start..cursor]);
            next = cursor + delimiter.len();
            start = next;
        }
    }
    clauses.push(&body[start..]);
    clauses
}

pub(crate) fn parse(normalized: &str) -> Option<Sequence> {
    let lower = normalized.to_ascii_lowercase();
    if lower == "two target players each draw a card." {
        return Some(Sequence::DrawTwo);
    }
    if lower
        == "target player draws cards equal to half the number of cards in their library and loses half their life. round up each time."
    {
        return Some(Sequence::HalfLibrary);
    }
    if normalized.contains(['"', '(', ')', '{']) {
        return None;
    }
    let (relation, prefix) = [
        ("player", "target player "),
        ("opponent", "target opponent "),
    ]
    .into_iter()
    .find(|(_, prefix)| lower.starts_with(prefix))?;
    let body = normalized[prefix.len()..].replace(", and ", " and ");
    let lowercase_body = body.to_ascii_lowercase();
    let clauses: Vec<_> = split_result_clauses(&body, &lowercase_body)
        .into_iter()
        .map(|material| Clause {
            controller_life: starts_controller_life(&material.trim().to_ascii_lowercase()),
            material: material.trim().trim_end_matches('.').into(),
        })
        .collect();
    (2..=4)
        .contains(&clauses.len())
        .then_some(Sequence::Shared { relation, clauses })
}

pub(crate) fn is_shared_player_child<'a>(
    operation: &str,
    player: Option<&str>,
    references: impl IntoIterator<Item = &'a str>,
) -> Option<bool> {
    let mut targeted = false;
    for reference in references {
        if reference != "$target.0" {
            return None;
        }
        targeted = true;
    }
    let controller = operation == "life" && player == Some("$controller");
    (controller || targeted).then_some(controller)
}

pub(crate) fn ordinary_shared_operation(operation: &str) -> bool {
    matches!(
        operation,
        "draw"
            | "mill"
            | "life"
            | "lose_life"
            | "choose_cards_apnap"
            | "place_player_counters"
            | "fixed_hand_inspection"
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fixed_pair_does_not_match_fewer_or_unrestricted_targets() {
        assert!(matches!(
            parse("Two target players each draw a card."),
            Some(Sequence::DrawTwo)
        ));
        for near in [
            "One target player draws a card.",
            "Up to two target players each draw a card.",
            "Any number of target players each draw a card.",
            "Two target opponents each draw a card.",
            "Two target players each draw two cards.",
        ] {
            assert!(parse(near).is_none());
        }
    }

    #[test]
    fn legacy_shared_clauses_retain_printed_order_and_controller_role() {
        let Some(Sequence::Shared { relation, clauses }) =
            parse("Target opponent discards a card, and loses 2 life. You gain 2 life.")
        else {
            panic!("Expected ordinary shared player effects")
        };
        assert_eq!(relation, "opponent");
        assert_eq!(
            clauses
                .iter()
                .map(|clause| (clause.material.as_str(), clause.controller_life))
                .collect::<Vec<_>>(),
            [
                ("discards a card", false),
                ("loses 2 life", false),
                ("You gain 2 life", true)
            ],
        );
        assert_eq!(
            is_shared_player_child("draw", Some("$target.0"), ["$target.0"]),
            Some(false)
        );
        assert_eq!(
            is_shared_player_child("draw", Some("$target.0"), ["$target.1"]),
            None
        );
        assert_eq!(
            is_shared_player_child("life", Some("$controller"), []),
            Some(true)
        );
    }
}
