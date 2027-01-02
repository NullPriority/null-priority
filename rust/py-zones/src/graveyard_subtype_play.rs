//! Match the complete optional play instruction while retaining its canonical subtype.

pub(crate) fn subtype(text: &str) -> Option<String> {
    let prefix = "you may play target ";
    let suffix = " card from your graveyard without paying its mana cost.";
    let text = text.split_whitespace().collect::<Vec<_>>().join(" ");
    let (head, tail) = text.split_at_checked(prefix.len())?;
    if !head.eq_ignore_ascii_case(prefix) {
        return None;
    }
    let (term, remainder) = tail.split_at_checked(tail.len().checked_sub(suffix.len())?)?;
    (!term.is_empty() && remainder.eq_ignore_ascii_case(suffix)).then(|| term.to_owned())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn full_instruction_keeps_owned_graveyard_and_optional_play() {
        let text =
            "You may play target Squirrel card from your graveyard without paying its mana cost.";
        assert_eq!(subtype(text).as_deref(), Some("Squirrel"));
        assert_eq!(subtype(&text.replace("play", "cast")), None);
        assert_eq!(
            subtype(&text.replace("your graveyard", "any graveyard")),
            None
        );
    }
}
