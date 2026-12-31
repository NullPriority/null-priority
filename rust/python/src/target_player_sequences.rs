//! Closed printed player-result sequence grammar.

pub(crate) const FIXED_PAIR_DRAW_TEMPLATE: &str = "fixed-pair-player-draw-v1";
pub(crate) const GROUP_ID: &str = "target_0";
pub(crate) const GROUP_REFERENCE: &str = "$target_group.target_0";

pub(crate) enum Sequence {
    DrawTwo,
    HalfLibrary,
    TappedLoss(&'static str),
    RevealThenGain,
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

/// Split the three independent results without including either connective in
/// a child span. Python source spans count Unicode scalars, not UTF-8 bytes.
pub(crate) fn life_damage_draw(line: &str, source: &str) -> Option<[(usize, usize); 3]> {
    let (life, rest) = line.split_once(", ")?;
    let (damage, draw) = rest.rsplit_once(", then ")?;
    let life_amount = life
        .strip_prefix("Target player gains ")?
        .strip_suffix(" life")?;
    let damage_amount = damage
        .strip_prefix(source)?
        .strip_prefix(" deals ")?
        .strip_suffix(" damage to any target")?;
    let draw_amount = draw.strip_prefix("you draw ")?.strip_suffix(" cards.")?;
    if source.is_empty()
        || ![life_amount, damage_amount]
            .iter()
            .all(|value| matches!(value.as_bytes(), [b'1'..=b'9']))
        || !matches!(draw_amount, "two" | "three" | "four" | "five")
    {
        return None;
    }
    let first = life.chars().count();
    let second = first + 2 + damage.chars().count();
    Some([
        (0, first),
        (first + 2, second),
        (second + 7, line.chars().count()),
    ])
}

/// The second target is optional. The first player's draw and loss are
/// inseparable and must still share a single target on resolution.
pub(crate) fn draw_loss_counter(line: &str) -> Option<[(usize, usize); 2]> {
    let (first, second) = line.split_once(". ")?;
    if second != "Put a +1/+1 counter on up to one target creature." {
        return None;
    }
    let (draw, loss) = first
        .strip_prefix("Target player draws ")?
        .strip_suffix(" life")?
        .split_once(" cards and loses ")?;
    if !matches!(draw, "two" | "three" | "four" | "five")
        || !matches!(loss.as_bytes(), [b'1'..=b'9'])
    {
        return None;
    }
    // Both clauses are entirely ASCII.
    Some([(0, first.len() + 1), (first.len() + 2, line.len())])
}

/// Independent public targets in different zones. Keep the period on each
/// span so the existing component compilers certify the original text.
pub(crate) fn mixed_public_pair(line: &str, source: &str) -> Option<[(usize, usize); 2]> {
    let (first, second) = line.split_once(". ")?;
    match first {
        "Target player takes an extra turn after this one" => {
            if source.is_empty()
                || second
                    != format!(
                        "Return up to one target nonland permanent to its owner's hand. Exile {source}."
                    )
            {
                return None;
            }
        }
        "Destroy target land" if second == "Up to two target creatures can't block this turn." => {}
        "Exile target creature" | "Exile target nonartifact creature" => {
            if second != "Exile up to one target instant or sorcery card from a graveyard." {
                return None;
            }
        }
        "Destroy target creature" | "Destroy target nonartifact creature" => {
            if second != "Return up to one target creature card from your graveyard to your hand." {
                return None;
            }
        }
        "Return target permanent to its owner's hand"
        | "Return target nonland permanent to its owner's hand" => {
            if second != "Return target permanent card from your graveyard to your hand." {
                return None;
            }
        }
        "Destroy target nonbasic land" | "Destroy target land" => {
            let amount = second
                .strip_prefix(source)?
                .strip_prefix(" deals ")?
                .strip_suffix(" damage to target opponent or planeswalker.")?;
            if source.is_empty() || !matches!(amount.as_bytes(), [b'1'..=b'9']) {
                return None;
            }
        }
        _ => return None,
    }
    let end = first.len() + 1;
    Some([(0, end), (end + 1, line.chars().count())])
}

/// Only the second occurrence excludes the first. Its original span still
/// contains "other" while its component body uses the local target domain.
pub(crate) fn optional_other_boost(line: &str) -> Option<([(usize, usize); 2], String)> {
    fn stats(body: &str) -> bool {
        matches!(
            body.strip_suffix(" until end of turn").map(str::as_bytes),
            Some([b'+', b'1'..=b'9', b'/', b'+', b'1'..=b'9'])
        )
    }
    let (first, second) = line.split_once(". ")?;
    if !stats(first.strip_prefix("Target creature gets ")?)
        || !stats(
            second
                .strip_prefix("Up to one other target creature gets ")?
                .strip_suffix('.')?,
        )
    {
        return None;
    }
    Some((
        [(0, first.len() + 1), (first.len() + 2, line.len())],
        second.replacen("other target", "target", 1),
    ))
}

pub(crate) fn parse(normalized: &str) -> Option<Sequence> {
    let lower = normalized.to_ascii_lowercase();
    if matches!(
        lower.as_str(),
        "target player reveals their hand. you gain life equal to the number of cards in that player's hand."
            | "target player reveals their hand. you gain life equal to the number of cards in their hand."
    ) {
        return Some(Sequence::RevealThenGain);
    }
    if let Some(kind) = lower
        .strip_prefix("target player loses 1 life for each tapped ")
        .and_then(|body| body.strip_suffix(" they control."))
    {
        return ["artifact", "creature", "land"]
            .into_iter()
            .find(|candidate| *candidate == kind)
            .map(Sequence::TappedLoss);
    }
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
    if lowercase_body.contains("at random")
        && lowercase_body != "discards a card at random, then discards a card."
    {
        return None;
    }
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
            | "discard_random_cards"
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
    fn committed_random_discard_precedes_one_choice_by_the_same_player() {
        let line = "Target opponent discards a card at random, then discards a card.";
        assert!(matches!(
            parse(line),
            Some(Sequence::Shared {
                relation: "opponent",
                ..
            })
        ));
        assert!(parse(&line.replace("then discards", "then draws")).is_none());
        assert!(parse(&line.replace("a card at random", "two cards at random")).is_none());
    }

    #[test]
    fn optional_other_marks_only_the_second_occurrence() {
        let line = "Target creature gets +1/+3 until end of turn. Up to one other target creature gets +2/+2 until end of turn.";
        let (spans, body) = optional_other_boost(line).unwrap();
        assert!(line[spans[1].0..].starts_with("Up to one other target"));
        assert!(body.starts_with("Up to one target"));
        assert!(optional_other_boost(&line.replace("one other", "two other")).is_none());
        assert!(
            optional_other_boost(&line.replace("creature gets", "creature you control gets"))
                .is_none()
        );
    }

    #[test]
    fn loss_counts_tapped_objects_of_the_target_player_only() {
        let text = "Target player loses 1 life for each tapped artifact they control.";
        assert!(matches!(
            parse(text),
            Some(Sequence::TappedLoss("artifact"))
        ));
        for near in [
            "artifact you control",
            "artifact they own",
            "artifact card in their graveyard",
        ] {
            assert!(parse(&text.replace("artifact they control", near)).is_none());
        }
    }

    #[test]
    fn mixed_pairs_reject_linkage_other_owners_and_other_sources() {
        let pair = "Return target permanent to its owner's hand. Return target permanent card from your graveyard to your hand.";
        assert!(mixed_public_pair(pair, "Test").is_some());
        assert!(
            mixed_public_pair(&pair.replace("your graveyard", "a graveyard"), "Test").is_none()
        );
        let damage = "Destroy target land. Test deals 3 damage to target opponent or planeswalker.";
        assert!(mixed_public_pair(damage, "Test").is_some());
        assert!(mixed_public_pair(damage, "Other").is_none());
        assert!(
            mixed_public_pair(&damage.replace(". Test", ". If you do, Test"), "Test").is_none()
        );
    }

    #[test]
    fn paired_draw_and_loss_only_precede_an_independent_optional_counter() {
        let text = "Target player draws three cards and loses 1 life. Put a +1/+1 counter on up to one target creature.";
        let [first, second] = draw_loss_counter(text).unwrap();
        assert_eq!(
            &text[first.0..first.1],
            "Target player draws three cards and loses 1 life."
        );
        assert_eq!(
            &text[second.0..second.1],
            "Put a +1/+1 counter on up to one target creature."
        );
        for near in ["you lose", "may lose", "gains"] {
            assert!(draw_loss_counter(&text.replace("loses", near)).is_none());
        }
        assert!(draw_loss_counter(&text.replace("up to one", "another")).is_none());
    }

    #[test]
    fn independent_results_bind_exact_source_and_connectives() {
        let line = "Target player gains 2 life, Élan, Dawn deals 4 damage to any target, then you draw three cards.";
        let spans = life_damage_draw(line, "Élan, Dawn").unwrap();
        let parts = spans.map(|(start, end)| {
            line.chars()
                .skip(start)
                .take(end - start)
                .collect::<String>()
        });
        assert_eq!(
            parts,
            [
                "Target player gains 2 life",
                "Élan, Dawn deals 4 damage to any target",
                "you draw three cards."
            ]
        );
        assert!(life_damage_draw(line, "Dawn").is_none());
        for near in ["then you may draw", "unless you draw", "then they draw"] {
            assert!(life_damage_draw(&line.replace("then you draw", near), "Élan, Dawn").is_none());
        }
    }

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
