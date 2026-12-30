//! Public disclosure of the exact current library top.

use serde::{Deserialize, Serialize};

use super::{ObjectRef, SeatId, State, StateError};
use crate::game::events::{self, EventId};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct LibraryTopDisclosure {
    pub(super) occurrence: ObjectRef,
    event: EventId,
}

impl State {
    /// Called only after the authenticated matching public reveal event has
    /// committed. The event and this exact top must still name one occurrence.
    pub(crate) fn reveal_exact_library_top(
        &mut self,
        owner: SeatId,
        occurrence: ObjectRef,
        event: EventId,
    ) -> Result<(), StateError> {
        self.require_live_seat(owner, "library owner is out of the game")?;
        if self.top_of_library(owner) != Some(occurrence)
            || self.library_candidate(owner, occurrence).is_err()
            || !events::public_library_top_matches(self, event, owner, occurrence)
        {
            return Err(StateError::InvalidMutation(
                "public disclosure does not match the current exact top",
            ));
        }
        if self
            .library_top_disclosures
            .get(&owner)
            .is_some_and(|existing| existing.occurrence != occurrence)
        {
            return Err(StateError::InvalidMutation(
                "previous library top disclosure must be retired before revealing a new top",
            ));
        }
        self.library_top_disclosures
            .insert(owner, LibraryTopDisclosure { occurrence, event });
        Ok(())
    }

    pub(crate) fn library_top_is_revealed(&self, occurrence: ObjectRef) -> bool {
        let Ok(card) = self.object(occurrence) else {
            return false;
        };
        card.zone == super::Zone::Library
            && self.player(card.owner).is_ok_and(|player| player.in_game)
            && self.top_of_library(card.owner) == Some(occurrence)
            && self
                .library_top_disclosures
                .get(&card.owner)
                .is_some_and(|proof| proof.occurrence == occurrence)
    }

    pub(super) fn remove_library_disclosure(&mut self, owner: SeatId, occurrence: ObjectRef) {
        if self
            .library_top_disclosures
            .get(&owner)
            .is_some_and(|reveal| reveal.occurrence == occurrence)
        {
            self.library_top_disclosures.remove(&owner);
        }
    }

    pub(super) fn preflight_library_disclosure_retirement(
        &self,
        owner: SeatId,
    ) -> Result<(), StateError> {
        if let Some(reveal) = self.library_top_disclosures.get(&owner) {
            self.library_candidate(owner, reveal.occurrence)?;
            reveal
                .occurrence
                .incarnation
                .checked_add(1)
                .ok_or(StateError::Limit("object incarnation"))?;
        }
        Ok(())
    }

    /// The outer library/zone transaction owns reservation of a fresh stamp
    /// if the previously public card remains in Library behind a new top.
    /// A card already moved out was rekeyed by its ordinary zone transition.
    pub(super) fn retire_obscured_library_top(&mut self, owner: SeatId) {
        let Some(reveal) = self.library_top_disclosures.get(&owner).copied() else {
            return;
        };
        if self.top_of_library(owner) == Some(reveal.occurrence) {
            return;
        }
        self.library_top_disclosures.remove(&owner);
        if self.library_candidate(owner, reveal.occurrence).is_ok() {
            self.renew_revealed_library_occurrence(reveal.occurrence.id);
        }
    }

    pub(super) fn validate_library_top_disclosures(&self) -> Result<(), StateError> {
        for (&owner, disclosure) in &self.library_top_disclosures {
            if !self.player(owner).is_ok_and(|player| player.in_game)
                || self.top_of_library(owner) != Some(disclosure.occurrence)
                || self.library_candidate(owner, disclosure.occurrence).is_err()
                || !events::public_library_top_matches(
                    self,
                    disclosure.event,
                    owner,
                    disclosure.occurrence,
                )
            {
                return Err(StateError::InvalidSnapshot(
                    "library top disclosure has stale occurrence or event proof",
                ));
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::{FixtureCard, ObjectKind, Zone};

    fn library_card(state: &mut State, owner: SeatId) -> ObjectRef {
        state
            .insert_card(
                FixtureCard {
                    definition: "fixture-definition".into(),
                    owner,
                    controller: owner,
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap()
    }

    #[test]
    fn obscuring_revealed_library_top_retires_incarnation_and_clears_disclosure() {
        let mut state = super::super::tests::match_state(901, 2);
        let alice = SeatId(0);
        let bob = SeatId(1);
        let first = library_card(&mut state, alice);
        state.object_mut(first).unwrap().revealed_to.insert(bob);
        state.library_top_disclosures.insert(
            alice,
            LibraryTopDisclosure {
                occurrence: first,
                event: EventId(1),
            },
        );
        assert!(state.library_top_is_revealed(first));

        // Placing another card on top obscures `first` and retires its exposed incarnation.
        let second = library_card(&mut state, alice);
        assert_eq!(state.top_of_library(alice), Some(second));
        assert!(!state.library_top_is_revealed(first));
        assert!(!state.library_top_is_revealed(second));
        assert!(state.library_top_disclosures.is_empty());
        assert_eq!(state.object(first), Err(StateError::StaleObject(first)));
        let renewed = state.card(first.id).unwrap();
        assert_eq!(renewed.incarnation, first.incarnation + 1);
        assert!(renewed.known_to.is_empty());
        assert!(renewed.revealed_to.is_empty());
    }

    #[test]
    fn departed_owner_and_unretired_disclosure_fail_closed() {
        use crate::game::events::{self, EventKind};

        let mut state = super::super::tests::match_state(902, 2);
        let alice = SeatId(0);
        let first = library_card(&mut state, alice);
        let ev1 = events::emit(
            &mut state,
            EventKind::LibraryTopRevealed {
                owner: alice,
                object: first,
                definition: "fixture-definition".into(),
            },
        )
        .unwrap();
        state.reveal_exact_library_top(alice, first, ev1).unwrap();
        assert!(state.library_top_is_revealed(first));
        assert!(state.validate_library_top_disclosures().is_ok());

        state.player_mut(alice).unwrap().in_game = false;
        assert!(!state.library_top_is_revealed(first));
        assert!(state.validate_library_top_disclosures().is_err());
    }
}
