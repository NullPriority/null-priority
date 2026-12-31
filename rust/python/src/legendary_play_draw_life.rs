//! Closed current-controller legendary play and cast result.

pub(crate) fn fixed_legendary_play_loss(text: &str) -> Option<i64> {
    let body = [
        "whenever you play a legendary land or cast a legendary spell, ",
        "whenever you cast a legendary spell or play a legendary land, ",
    ]
    .into_iter()
    .find_map(|prefix| text.strip_prefix(prefix))?;
    let body = body
        .strip_prefix("you draw a card and ")
        .or_else(|| body.strip_prefix("draw a card and "))?;
    let body = body
        .strip_prefix("you lose ")
        .or_else(|| body.strip_prefix("lose "))?;
    let amount = body.strip_suffix(" life.")?;
    if amount == "one" {
        return Some(1);
    }
    if amount.starts_with('0') || !amount.bytes().all(|value| value.is_ascii_digit()) {
        return None;
    }
    amount.parse::<i64>().ok().filter(|amount| *amount > 0)
}

pub(crate) fn played_legendary_land(types: &[String], supertypes: &[String]) -> bool {
    types.iter().any(|value| value.eq_ignore_ascii_case("land"))
        && supertypes
            .iter()
            .any(|value| value.eq_ignore_ascii_case("legendary"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn both_ordinary_actions_are_required_and_the_loss_is_fixed() {
        let format = "whenever you cast a legendary spell or play a legendary land, draw a card and lose 3 life.";
        assert_eq!(fixed_legendary_play_loss(format), Some(3));
        assert_eq!(
            fixed_legendary_play_loss(&format.replace(
                "play a legendary land",
                "put a legendary land onto the battlefield"
            )),
            None
        );
        assert_eq!(
            fixed_legendary_play_loss(&format.replace("3 life", "0 life")),
            None
        );
        assert!(played_legendary_land(
            &["land".into()],
            &["legendary".into()]
        ));
        assert!(!played_legendary_land(
            &["creature".into()],
            &["legendary".into()]
        ));
        assert!(!played_legendary_land(&["land".into()], &["snow".into()]));
    }
}
