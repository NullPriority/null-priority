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
        self.library_top_disclosures
            .insert(owner, LibraryTopDisclosure { occurrence, event });
        Ok(())
    }

    pub(crate) fn library_top_is_revealed(&self, occurrence: ObjectRef) -> bool {
        let Ok(card) = self.object(occurrence) else {
            return false;
        };
        self.player(card.owner).is_ok_and(|player| player.in_game)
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
            if self.top_of_library(owner) != Some(disclosure.occurrence)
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
