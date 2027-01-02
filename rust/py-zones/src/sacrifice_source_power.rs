//! Recognize a closed optional other-creature result sourced by the trigger's power.

pub(crate) fn source_name(text: &str) -> Option<String> {
    let prefix = concat!(
        "whenever you sacrifice another nontoken permanent during your turn, ",
        "put a number of +1/+1 counters equal to ",
    );
    let text = text.split_whitespace().collect::<Vec<_>>().join(" ");
    let (lead, result) = text.split_at_checked(prefix.len())?;
    if !lead.eq_ignore_ascii_case(prefix) {
        return None;
    }
    for suffix in [
        "'s power on up to one other target creature.",
        "’s power on up to one other target creature.",
    ] {
        let Some(offset) = result.len().checked_sub(suffix.len()) else {
            continue;
        };
        let Some((subject, end)) = result.split_at_checked(offset) else {
            continue;
        };
        if !subject.is_empty() && end.eq_ignore_ascii_case(suffix) {
            return Some(subject.to_owned());
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn grammar_retains_own_turn_original_source_and_exact_optional_target() {
        let text = concat!(
            "Whenever you sacrifice another nontoken permanent during your turn, ",
            "put a number of +1/+1 counters equal to Fens Keeper’s power on up to one other target creature.",
        );
        assert_eq!(source_name(text).as_deref(), Some("Fens Keeper"));
        assert_eq!(source_name(&text.replace("nontoken", "token")), None);
        assert_eq!(source_name(&text.replace("up to one other", "one")), None);
    }
}
