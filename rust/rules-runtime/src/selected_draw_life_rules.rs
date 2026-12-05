//! Compare closed optional-draw offers and committed selected-drawer results.

pub(crate) const OFFER_VERSION: i64 = 10;

pub(crate) fn selected_draw_life_amount(normalized: &str) -> Option<i64> {
    let tail = normalized.strip_prefix("each player may draw a card")?;
    let tail = [", then ", ". then ", ". "]
        .into_iter()
        .find_map(|prefix| tail.strip_prefix(prefix))?;
    let amount = tail
        .strip_prefix("each player who drew a card this way gains ")?
        .strip_suffix(" life.")?;
    if amount == "one" {
        return Some(1);
    }
    if amount.starts_with('0') || !amount.bytes().all(|digit| digit.is_ascii_digit()) {
        return None;
    }
    amount.parse::<i64>().ok().filter(|value| *value > 0)
}

fn sorted_unique_names(seats: &[String], controller: &str, selected: bool) -> bool {
    seats
        .iter()
        .all(|seat| !seat.is_empty() && (selected || seat != controller))
        && seats.windows(2).all(|pair| pair[0] < pair[1])
}

pub(crate) fn valid_receipt_seats(
    seats: &[String],
    drawers: &[String],
    controller: &str,
    selected: bool,
) -> bool {
    sorted_unique_names(seats, controller, selected)
        && sorted_unique_names(drawers, controller, selected)
        && drawers.iter().all(|seat| seats.binary_search(seat).is_ok())
}

pub(crate) fn observed_draw(
    seats: &[String],
    drawers: &[String],
    drawer: &str,
) -> Option<Vec<String>> {
    if seats
        .binary_search_by(|seat| seat.as_str().cmp(drawer))
        .is_err()
    {
        return None;
    }
    let insertion = drawers
        .binary_search_by(|seat| seat.as_str().cmp(drawer))
        .err()?;
    let mut updated = drawers.to_vec();
    updated.insert(insertion, drawer.to_owned());
    Some(updated)
}

pub(crate) fn known_answer(answer: &str) -> bool {
    matches!(answer, "draw" | "decline" | "unavailable")
}

pub(crate) fn accepted_players(order: &[String], choices: &[String]) -> Vec<String> {
    order
        .iter()
        .zip(choices)
        .filter_map(|(seat, answer)| (answer == "draw").then(|| seat.clone()))
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn selected_drawers_include_controller_and_only_actual_unique_recipients() {
        let seats = ["A".to_owned(), "C".to_owned()];
        assert!(valid_receipt_seats(&seats, &[], "A", true));
        assert!(!valid_receipt_seats(&seats, &[], "A", false));
        let after = observed_draw(&seats, &[], "A").unwrap();
        assert_eq!(after, ["A"]);
        assert!(observed_draw(&seats, &after, "B").is_none());
        assert!(observed_draw(&seats, &after, "A").is_none());
        assert_eq!(observed_draw(&seats, &after, "C").unwrap(), ["A", "C"]);
    }

    #[test]
    fn optional_draw_reward_needs_an_exact_completed_draw_clause() {
        assert_eq!(
            selected_draw_life_amount(
                "each player may draw a card. each player who drew a card this way gains 3 life."
            ),
            Some(3)
        );
        assert_eq!(
            selected_draw_life_amount(
                "each player may draw a card. each player who chose to draw a card gains 3 life."
            ),
            None
        );
        assert_eq!(
            selected_draw_life_amount(
                "each player may draw a card, then each player who drew a card this way gains 0 life."
            ),
            None
        );
    }
}
