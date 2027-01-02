//! Public disclosure of the exact current library top.

use crate::ext_prelude::*;
pub use np_game_state::library_disclosure::{LibraryTopDisclosure};

use serde::{Deserialize, Serialize};

use super::{ObjectRef, SeatId, State, StateError};
use crate::host::StateHost;
use np_rules_state_data::events::EventId;

pub trait StateLibraryDisclosurePureExt: Sized {
    fn library_top_is_revealed(&self, occurrence: ObjectRef) -> bool;
    fn remove_library_disclosure(&mut self, owner: SeatId, occurrence: ObjectRef);
    fn preflight_library_disclosure_retirement(&self, owner: SeatId) -> Result<(), StateError>;
    fn retire_obscured_library_top(&mut self, owner: SeatId);
}

pub trait StateLibraryDisclosureExt: StateLibraryDisclosurePureExt {
    fn reveal_exact_library_top(&mut self, host: &impl StateHost, owner: SeatId, occurrence: ObjectRef, event: EventId) -> Result<(), StateError>;
    fn validate_library_top_disclosures(&self, host: &impl StateHost) -> Result<(), StateError>;
}

impl StateLibraryDisclosurePureExt for State {
    fn library_top_is_revealed(&self, occurrence: ObjectRef) -> bool {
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
    fn remove_library_disclosure(&mut self, owner: SeatId, occurrence: ObjectRef) {
        if self
            .library_top_disclosures
            .get(&owner)
            .is_some_and(|reveal| reveal.occurrence == occurrence)
        {
            self.library_top_disclosures.remove(&owner);
        }
    }
    fn preflight_library_disclosure_retirement(&self, owner: SeatId) -> Result<(), StateError> {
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
    fn retire_obscured_library_top(&mut self, owner: SeatId) {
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
}

impl StateLibraryDisclosureExt for State {
    fn reveal_exact_library_top(&mut self, host: &impl StateHost, owner: SeatId, occurrence: ObjectRef, event: EventId) -> Result<(), StateError> {
        self.require_live_seat(owner, "library owner is out of the game")?;
        if self.top_of_library(owner) != Some(occurrence)
            || self.library_candidate(owner, occurrence).is_err()
            || !host.public_library_top_matches(self, event, owner, occurrence)
        {
            return Err(StateError::InvalidMutation("public disclosure does not match the current exact top"));
        }
        if self
            .library_top_disclosures
            .get(&owner)
            .is_some_and(|existing| existing.occurrence != occurrence)
        {
            return Err(StateError::InvalidMutation("previous library top disclosure must be retired before revealing a new top"));
        }
        self.library_top_disclosures
            .insert(owner, LibraryTopDisclosure { occurrence, event });
        Ok(())
    }
    fn validate_library_top_disclosures(&self, host: &impl StateHost) -> Result<(), StateError> {
        for (&owner, disclosure) in &self.library_top_disclosures {
            if !self.player(owner).is_ok_and(|player| player.in_game)
                || self.top_of_library(owner) != Some(disclosure.occurrence)
                || self.library_candidate(owner, disclosure.occurrence).is_err()
                || !host.public_library_top_matches(
                    self,
                    disclosure.event,
                    owner,
                    disclosure.occurrence,
                )
            {
                return Err(StateError::InvalidSnapshot("library top disclosure has stale occurrence or event proof"));
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires np-rules-native events::emit"]
    fn obscuring_revealed_library_top_retires_incarnation_and_clears_disclosure() {}
    #[test]
    #[ignore = "requires np-rules-native events::emit"]
    fn departed_owner_and_unretired_disclosure_fail_closed() {}
}
