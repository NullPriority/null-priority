//! Closed, versioned recipient rules for paired creature and planeswalker counters.

fn counter_count_word(word: &str) -> Option<i64> {
    match word {
        "a" | "one" => Some(1),
        "two" => Some(2),
        "three" => Some(3),
        "four" => Some(4),
        "five" => Some(5),
        "six" => Some(6),
        "seven" => Some(7),
        "eight" => Some(8),
        "nine" => Some(9),
        "ten" => Some(10),
        _ => None,
    }
}

pub(crate) fn paired_loyalty_grammar_with_amount(normalized: &str) -> Option<(i64, i64)> {
    let trimmed = normalized.strip_suffix('.').unwrap_or(normalized);
    let rest = trimmed.strip_prefix("put ")?;
    let (creature_count_raw, after_creature_count) = rest.split_once(" +1/+1 counter")?;
    let creature_amount = counter_count_word(creature_count_raw)?;
    let mid = if creature_amount == 1 {
        " on each creature you control and "
    } else {
        "s on each creature you control and "
    };
    let after_mid = after_creature_count.strip_prefix(mid)?;
    let (loyalty_count_raw, after_loyalty_count) = after_mid.split_once(" loyalty counter")?;
    let loyalty_amount = counter_count_word(loyalty_count_raw)?;
    if loyalty_amount != creature_amount {
        return None;
    }
    let tail_prefix = if loyalty_amount == 1 {
        " on each "
    } else {
        "s on each "
    };
    let suffix = after_loyalty_count.strip_prefix(tail_prefix)?;
    let version = match suffix {
        "other planeswalker you control" => 1,
        "planeswalker you control" => 2,
        _ => return None,
    };
    Some((version, creature_amount))
}

pub(crate) fn paired_loyalty_grammar(normalized: &str) -> Option<i64> {
    paired_loyalty_grammar_with_amount(normalized)
        .filter(|(_, amount)| *amount == 1)
        .map(|(version, _)| version)
}

pub(crate) fn excluded_creature_color(subject: &str) -> Option<&'static str> {
    match subject {
        "nonwhite creature" => Some("W"),
        "nonblue creature" => Some("U"),
        "nonblack creature" => Some("B"),
        "nonred creature" => Some("R"),
        "nongreen creature" => Some("G"),
        _ => None,
    }
}

pub(crate) fn includes_source(version: i64) -> Option<bool> {
    match version {
        1 => Some(false),
        2 => Some(true),
        _ => None,
    }
}

pub(crate) fn exclude_source(include: bool, is_battlefield: bool, same_incarnation: bool) -> bool {
    !include && is_battlefield && same_incarnation
}

pub(crate) fn source_and_subtype(text: &str) -> Option<(&str, &str)> {
    fn boundary(text: &str, pattern: &str) -> Option<usize> {
        text.char_indices().find_map(|(offset, _)| {
            text.get(offset..offset + pattern.len())
                .filter(|head| head.eq_ignore_ascii_case(pattern))
                .map(|_| offset)
        })
    }
    let start = "put a +1/+1 counter on ";
    let mid = " and a +1/+1 counter on each ";
    let end = " you control.";
    let (head, tail) = text.split_at_checked(start.len())?;
    let (tail, suffix) = tail.split_at_checked(tail.len().checked_sub(end.len())?)?;
    if !head.eq_ignore_ascii_case(start) || !suffix.eq_ignore_ascii_case(end) || tail.contains('\n')
    {
        return None;
    }
    let split = boundary(tail, mid)?;
    let source = &tail[..split];
    let subtype = &tail[split + mid.len()..];
    (!source.is_empty() && !subtype.is_empty()).then_some((source, subtype))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn paired_loyalty_wire_versions_preserve_incarnation_exclusion() {
        let fixed =
            "put a +1/+1 counter on each creature you control and a loyalty counter on each ";
        assert_eq!(
            paired_loyalty_grammar(&format!("{fixed}planeswalker you control.")),
            Some(2)
        );
        assert_eq!(
            paired_loyalty_grammar(&format!("{fixed}other planeswalker you control.")),
            Some(1)
        );
        assert_eq!(
            paired_loyalty_grammar(&format!("{fixed}planeswalker an opponent controls.")),
            None
        );
        assert_eq!(
            paired_loyalty_grammar_with_amount(
                "put five +1/+1 counters on each creature you control and five loyalty counters on each other planeswalker you control."
            ),
            Some((1, 5))
        );
        assert_eq!(
            paired_loyalty_grammar_with_amount(
                "put five +1/+1 counters on each creature you control and two loyalty counters on each other planeswalker you control."
            ),
            None
        );
        assert_eq!(
            paired_loyalty_grammar_with_amount(
                "put zero +1/+1 counters on each creature you control and zero loyalty counters on each other planeswalker you control."
            ),
            None
        );
        assert_eq!(includes_source(3), None);
        assert!(exclude_source(includes_source(1).unwrap(), true, true));
        assert!(!exclude_source(includes_source(1).unwrap(), true, false));
        assert!(!exclude_source(includes_source(2).unwrap(), true, true));
    }

    #[test]
    fn preserves_source_and_subtype_spelling() {
        assert_eq!(
            source_and_subtype(
                "Put a +1/+1 counter on This Creature and a +1/+1 counter on each Drakes you Control."
            ),
            Some(("This Creature", "Drakes"))
        );
    }
}
