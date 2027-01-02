//! Closed runtime helpers for `permission.action.opening-hand-reveal.v1`
//! (CR 103.6b, 603.7a, 603.7g).
//!
//! Covers the 5 opening-hand reveal cards sharing this envelope:
//! - *Chancellor of the Forge* (`first_upkeep`, token creation)
//! - *Chancellor of the Tangle* (`your_first_main`, mana `{G}`)
//! - *Chancellor of the Dross* (`first_upkeep`, actual opponent life loss transfer)
//! - *Devourer of Destiny* (`first_upkeep`, library select fixed controller)
//! - *Sphinx of Foresight* (`your_first_upkeep`, scry 3)


use np_card_program::artifacts::{AbilityId, AbilityKind};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::state::{ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::{Error, Viewer};

pub use np_card_program::permission_spec::opening_hand_reveal::{
    CAP_OPENING_HAND_REVEAL, HANDLER_OPENING_HAND_REVEAL, OpeningRevealTiming,
};

/// Returns all physical, face-up, phased-in cards in `seat`'s opening hand
/// carrying an [`AbilityKind::OpeningHandReveal`] ability while `seat` is in
/// the game, has kept its hand, and has not yet begun any turn.
pub fn opening_hand_reveal_candidates_for_seat(
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
) -> Result<Vec<(ObjectRef, AbilityId, OpeningRevealTiming)>, Error> {
    if catalog.schema_version() < 6 {
        return Ok(Vec::new());
    }
    let player = state.player(seat)?;
    if !player.in_game || !player.kept_hand || player.turns_begun != 0 {
        return Ok(Vec::new());
    }
    let mut out = Vec::new();
    for &id in state.objects_in(seat, Zone::Hand) {
        let Some(card) = state.card(id) else {
            continue;
        };
        if card.owner != seat || card.physical.is_none() || card.face_down || card.phased_out {
            continue;
        }
        let Some(definition) = catalog.card(&card.definition) else {
            continue;
        };
        for ability in &definition.abilities {
            if let AbilityKind::OpeningHandReveal { timing } = ability.kind {
                out.push((card.reference(), ability.id.clone(), timing));
            }
        }
    }
    Ok(out)
}

/// Hidden-info-safe pregame query for opening-hand reveal candidates.
/// Only `Viewer::Seat(seat)` may observe its eligible cards before reveal;
/// opponents and spectators always receive an empty list.
pub fn opening_hand_reveal_candidates_for_viewer(
    state: &State,
    catalog: &Catalog,
    viewer: Viewer,
    seat: SeatId,
) -> Result<Vec<ObjectRef>, Error> {
    if viewer != Viewer::Seat(seat) {
        return Ok(Vec::new());
    }
    let mut cards = Vec::new();
    for (card_ref, _, _) in opening_hand_reveal_candidates_for_seat(state, catalog, seat)? {
        if !cards.contains(&card_ref) {
            cards.push(card_ref);
        }
    }
    Ok(cards)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::ext_prelude::*;
    use super::*;

    #[test]
    fn opening_reveal_timing_wire_and_serde_roundtrip() {
        for (wire, expected) in [
            ("first_upkeep", OpeningRevealTiming::FirstUpkeep),
            ("your_first_upkeep", OpeningRevealTiming::YourFirstUpkeep),
            ("your_first_main", OpeningRevealTiming::YourFirstMain),
        ] {
            assert_eq!(OpeningRevealTiming::from_wire(wire), Some(expected));
            assert_eq!(expected.as_str(), wire);
            assert!(expected.validate().is_ok());
            let json = serde_json::to_string(&expected).unwrap();
            assert_eq!(json, format!("\"{wire}\""));
            let decoded: OpeningRevealTiming = serde_json::from_str(&json).unwrap();
            assert_eq!(decoded, expected);
        }
        assert_eq!(OpeningRevealTiming::from_wire("end_step"), None);
    }

    #[test]
    fn opening_reveal_timing_matches_expected_step_and_seat() {
        let p0 = SeatId(0);
        let p1 = SeatId(1);

        assert!(OpeningRevealTiming::FirstUpkeep.matches_upkeep(p0, p0));
        assert!(OpeningRevealTiming::FirstUpkeep.matches_upkeep(p1, p0));
        assert!(!OpeningRevealTiming::FirstUpkeep.matches_first_main(p0, p0));

        assert!(OpeningRevealTiming::YourFirstUpkeep.matches_upkeep(p0, p0));
        assert!(!OpeningRevealTiming::YourFirstUpkeep.matches_upkeep(p1, p0));
        assert!(!OpeningRevealTiming::YourFirstUpkeep.matches_first_main(p0, p0));

        assert!(!OpeningRevealTiming::YourFirstMain.matches_upkeep(p0, p0));
        assert!(OpeningRevealTiming::YourFirstMain.matches_first_main(p0, p0));
        assert!(!OpeningRevealTiming::YourFirstMain.matches_first_main(p1, p0));
    }

    // UNIQUE-DEFERRED-TO-RUNTIME: opening_hand_reveal_viewer_never_leaks_to_opponents_or_spectators (requires State::empty + fixture_catalog_v6)
    #[cfg(any())]
    #[test]
    fn opening_hand_reveal_viewer_never_leaks_to_opponents_or_spectators() {
        let state = np_rules_state_data::state::State::empty(
            "opening-hand-reveal-test".into(),
            1,
            SeatId(0),
            np_rules_state_data::state::GameConfig::default(),
            (0..2).map(|seat| (format!("player-{seat}"), 40)),
        )
        .unwrap();
        let catalog = np_card_program::artifacts::fixture_catalog_v6(Vec::new()).unwrap();
        let p0 = SeatId(0);
        let p1 = SeatId(1);
        assert!(
            opening_hand_reveal_candidates_for_viewer(&state, &catalog, Viewer::Seat(p1), p0)
                .unwrap()
                .is_empty()
        );
        assert!(
            opening_hand_reveal_candidates_for_viewer(&state, &catalog, Viewer::Spectator, p0)
                .unwrap()
                .is_empty()
        );
    }
}
