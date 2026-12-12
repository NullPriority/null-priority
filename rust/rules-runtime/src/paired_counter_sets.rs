//! Closed, versioned recipient rules for paired creature and planeswalker counters.

pub(crate) fn paired_loyalty_grammar(normalized: &str) -> Option<i64> {
    let prefix = "put a +1/+1 counter on each creature you control and a loyalty counter on each ";
    let suffix = normalized
        .strip_suffix('.')
        .unwrap_or(normalized)
        .strip_prefix(prefix)?;
    match suffix {
        "other planeswalker you control" => Some(1),
        "planeswalker you control" => Some(2),
        _ => None,
    }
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
