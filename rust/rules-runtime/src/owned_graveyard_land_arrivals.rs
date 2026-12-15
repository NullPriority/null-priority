//! Group actual graveyard arrivals with one result per physical owner.

pub(crate) fn from_anywhere_land_draw(normalized: &str) -> bool {
    normalized
        == "whenever one or more land cards are put into your graveyard from anywhere, draw a card."
}

pub(crate) fn own_turn_creature_arrival_body(text: &str) -> Option<&str> {
    const PREFIX: &str = "Whenever one or more creature cards are put into your graveyard from anywhere during your turn, ";
    let (head, body) = text.split_at_checked(PREFIX.len())?;
    (head.eq_ignore_ascii_case(PREFIX) && !body.is_empty() && !body.contains('\n')).then_some(body)
}

pub(crate) fn library_arrival_body(text: &str) -> Option<(&'static str, &str)> {
    for (kind, prefix) in [
        (
            "creature",
            "whenever one or more creature cards are put into your graveyard from your library, ",
        ),
        (
            "land",
            "whenever one or more land cards are put into your graveyard from your library, ",
        ),
    ] {
        let Some((head, body)) = text.split_at_checked(prefix.len()) else {
            continue;
        };
        if head.eq_ignore_ascii_case(prefix) && !body.is_empty() && !body.contains('\n') {
            return Some((kind, body));
        }
    }
    None
}

pub(crate) fn is_graveyard_arrival(
    origin: &str,
    destination: &str,
    required_origin: Option<&str>,
    physical: bool,
    card: bool,
    token: bool,
) -> bool {
    physical
        && card
        && !token
        && destination == "graveyard"
        && origin != "graveyard"
        && required_origin.is_none_or(|required| required == origin)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn qualification_uses_actual_destination_and_distinct_physical_presence() {
        assert!(is_graveyard_arrival(
            "battlefield",
            "graveyard",
            None,
            true,
            true,
            false
        ));
        assert!(is_graveyard_arrival(
            "hand",
            "graveyard",
            None,
            true,
            true,
            false
        ));
        assert!(is_graveyard_arrival(
            "library",
            "graveyard",
            Some("library"),
            true,
            true,
            false
        ));
        for (origin, actual, required, physical, card, token) in [
            ("hand", "exile", None, true, true, false),
            ("hand", "graveyard", Some("library"), true, true, false),
            ("battlefield", "graveyard", None, false, true, false),
            ("battlefield", "graveyard", None, true, true, true),
            ("graveyard", "graveyard", None, true, true, false),
        ] {
            assert!(!is_graveyard_arrival(
                origin, actual, required, physical, card, token
            ));
        }
    }
}
