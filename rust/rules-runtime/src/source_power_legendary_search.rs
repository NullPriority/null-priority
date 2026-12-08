//! Exact grammar and exclusive bound for a source-power legendary permanent search.

pub(crate) fn source_subject(text: &str) -> Option<String> {
    let prefix = "search your library for a legendary permanent card with mana value less than ";
    let normalized = text.split_whitespace().collect::<Vec<_>>().join(" ");
    let (head, tail) = normalized.split_at_checked(prefix.len())?;
    if !head.eq_ignore_ascii_case(prefix) {
        return None;
    }
    for suffix in [
        "'s power, put that card onto the battlefield, then shuffle.",
        "’s power, put that card onto the battlefield, then shuffle.",
    ] {
        let Some(split) = tail.len().checked_sub(suffix.len()) else {
            continue;
        };
        let Some((source, rest)) = tail.split_at_checked(split) else {
            continue;
        };
        if !source.is_empty() && rest.eq_ignore_ascii_case(suffix) {
            return Some(source.to_owned());
        }
    }
    None
}

pub(crate) fn inclusive_bound(power: u64) -> Option<u64> {
    power.checked_sub(1)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn exclusive_search_bound_distinguishes_no_match_from_zero_value() {
        assert_eq!(inclusive_bound(0), None);
        assert_eq!(inclusive_bound(1), Some(0));
        assert_eq!(inclusive_bound(5), Some(4));
    }

    #[test]
    fn grammar_retains_original_source_and_direct_placement() {
        let text = "Search your library for a legendary permanent card with mana value less than the Speaker’s power, put that card onto the battlefield, then shuffle.";
        assert_eq!(source_subject(text).as_deref(), Some("the Speaker"));
        assert_eq!(source_subject(&text.replace("less than", "equal to")), None);
        assert_eq!(
            source_subject(&text.replace("battlefield", "graveyard")),
            None
        );
    }
}
