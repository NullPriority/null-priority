//! Count the distinct public colors of one actual original cast spell.

use std::collections::BTreeSet;

pub(crate) fn counter_subject(text: &str) -> Option<&str> {
    let text = text.strip_suffix('.').unwrap_or(text);
    let prefix = "put a +1/+1 counter on ";
    let (head, result) = text.split_at_checked(prefix.len())?;
    if !head.eq_ignore_ascii_case(prefix) {
        return None;
    }
    for suffix in [
        " for each of that spell's colors",
        " for each of that spell’s colors",
    ] {
        let Some(offset) = result.len().checked_sub(suffix.len()) else {
            continue;
        };
        let Some((subject, tail)) = result.split_at_checked(offset) else {
            continue;
        };
        if !subject.is_empty() && tail.eq_ignore_ascii_case(suffix) {
            return Some(subject);
        }
    }
    None
}

pub(crate) fn colors(values: Vec<String>) -> Option<Vec<String>> {
    if values
        .iter()
        .any(|name| !matches!(name.as_str(), "W" | "U" | "B" | "R" | "G"))
    {
        return None;
    }
    Some(
        values
            .into_iter()
            .collect::<BTreeSet<_>>()
            .into_iter()
            .collect(),
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn actual_spell_colors_are_distinct_and_exclude_colorless() {
        assert_eq!(
            colors(vec!["U".into(), "W".into(), "U".into()]),
            Some(vec!["U".into(), "W".into()])
        );
        assert_eq!(colors(vec!["C".into()]), None);
        assert_eq!(colors(vec![]), Some(vec![]));
        assert_eq!(
            counter_subject("Put a +1/+1 counter on Loomsmith for each of that spell’s colors."),
            Some("Loomsmith")
        );
        assert_eq!(
            counter_subject("Put a +1/+1 counter on Loomsmith for each color of mana spent."),
            None
        );
    }
}
