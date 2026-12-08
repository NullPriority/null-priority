//! Select independent counter placements for a newly entered commander.

pub fn commander_entry_counter_riders(
    commander: bool,
    entered_turn: u64,
    current_turn: u64,
    creature: bool,
    planeswalker: bool,
) -> Option<Vec<&'static str>> {
    if !commander || entered_turn == 0 || entered_turn != current_turn {
        return None;
    }
    Some(
        [(creature, "+1/+1"), (planeswalker, "loyalty")]
            .into_iter()
            .filter_map(|(present, counter)| present.then_some(counter))
            .collect(),
    )
}

#[cfg(feature = "python")]
pub mod python {
    #[pyo3::pyfunction]
    pub fn commander_entry_counter_riders(
        commander: bool,
        entered_turn: u64,
        current_turn: u64,
        creature: bool,
        planeswalker: bool,
    ) -> Option<Vec<&'static str>> {
        super::commander_entry_counter_riders(
            commander,
            entered_turn,
            current_turn,
            creature,
            planeswalker,
        )
    }
}

#[cfg(test)]
mod tests {
    use super::commander_entry_counter_riders as riders;

    #[test]
    fn independent_current_types_share_the_same_eligible_target() {
        assert_eq!(
            riders(true, 3, 3, true, true),
            Some(vec!["+1/+1", "loyalty"])
        );
        assert_eq!(riders(true, 3, 3, true, false), Some(vec!["+1/+1"]));
        assert_eq!(riders(true, 3, 3, false, true), Some(vec!["loyalty"]));
        assert_eq!(riders(true, 3, 3, false, false), Some(vec![]));
        assert_eq!(riders(false, 3, 3, true, true), None);
        assert_eq!(riders(true, 2, 3, true, true), None);
        assert_eq!(riders(true, 0, 0, true, true), None);
    }
}
