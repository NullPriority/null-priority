//! Two optional, disjoint destinations for a revealed library prefix.
#[cfg(feature = "python")]
use pyo3::prelude::*;
#[cfg(feature = "python")]
use pyo3::types::PyModule;

#[cfg_attr(feature = "python", pyfunction)]
fn native_revealed_land_hand_subtype(text: &str) -> Option<String> {
    let lower = text.to_ascii_lowercase();
    let subtype = lower
        .strip_prefix(concat!(
            "reveal the top six cards of your library. you may put up to one land card ",
            "from among them onto the battlefield tapped and up to one "
        ))?
        .strip_suffix(concat!(
            " card from among them into your hand. ",
            "put the rest on the bottom of your library in a random order."
        ))?;
    (!subtype.is_empty() && subtype.bytes().all(|c| c.is_ascii_lowercase()))
        .then(|| subtype.to_owned())
}

#[cfg_attr(feature = "python", pyfunction)]
fn native_top_six_graveyard(text: &str) -> Option<&'static str> {
    let lower = text.to_ascii_lowercase();
    match lower.strip_prefix("reveal the top six cards of your library. ")? {
        concat!(
            "put up to three enchantment cards from among them into your hand ",
            "and the rest of the revealed cards into your graveyard."
        ) => Some("enchantment_hand"),
        concat!(
            "you may put a permanent card from among them onto the battlefield ",
            "with an indestructible counter on it. you may put a permanent card from among them ",
            "into your hand. put the rest into your graveyard."
        ) => Some("permanent_entry_then_hand"),
        _ => None,
    }
}

// Indices are one-based positions in the committed public reveal. Zero declines a role.
#[cfg_attr(feature = "python", pyfunction)]
fn native_revealed_land_hand_pairs(rows: Vec<(bool, bool, bool)>) -> Vec<(usize, usize)> {
    if rows.len() > 6 {
        return vec![];
    }
    let mut pairs = Vec::new();
    for land in 0..=rows.len() {
        if land != 0 && (!rows[land - 1].0 || rows[land - 1].2) {
            continue;
        }
        for hand in 0..=rows.len() {
            if hand == 0 || (hand != land && rows[hand - 1].1) {
                pairs.push((land, hand));
            }
        }
    }
    pairs
}

#[cfg(feature = "python")]
pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_top_six_graveyard, module)?)?;
    module.add_function(wrap_pyfunction!(native_revealed_land_hand_subtype, module)?)?;
    module.add_function(wrap_pyfunction!(native_revealed_land_hand_pairs, module)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn topsix_kernel() {
        let reveal = concat!(
            "Reveal the top six cards of your library. Put up to three enchantment cards ",
            "from among them into your hand and the rest of the revealed cards into your graveyard."
        );
        assert_eq!(native_top_six_graveyard(reveal), Some("enchantment_hand"));
        assert_eq!(
            native_top_six_graveyard(&reveal.replace("Reveal", "Look at")),
            None
        );
        let entry = concat!(
            "Reveal the top six cards of your library. You may put a permanent card from among ",
            "them onto the battlefield with an indestructible counter on it. You may put a ",
            "permanent card from among them into your hand. Put the rest into your graveyard."
        );
        assert_eq!(
            native_top_six_graveyard(entry),
            Some("permanent_entry_then_hand")
        );
        assert_eq!(native_top_six_graveyard(&entry.replace("may ", "")), None);
        assert_eq!(
            native_revealed_land_hand_pairs(vec![(true, true, true)]),
            vec![(0, 0), (0, 1)]
        );
    }

    #[test]
    fn disjoint_optional_roles_exclude_prohibited_entries_only() {
        let rows = vec![
            (true, true, false),
            (true, true, true),
            (false, false, false),
        ];
        assert_eq!(
            native_revealed_land_hand_pairs(rows),
            vec![(0, 0), (0, 1), (0, 2), (1, 0), (1, 2)]
        );
        assert_eq!(native_revealed_land_hand_pairs(vec![]), vec![(0, 0)]);
        assert!(native_revealed_land_hand_pairs(vec![(true, true, false); 7]).is_empty());
    }
}
