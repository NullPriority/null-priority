//! Committed Goad designations on the current permanent incarnation.

use serde::{Deserialize, Serialize};

use super::{ObjectRef, RulesEdition, SeatId, State, StateError, Zone};
use crate::game::{
    events::{EventId, EventKind, event_at, event_time, tail},
    scheduler::{DepartedTurnBoundary, has_departed_turn_visit_after},
};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum GoadExpiry {
    NextTurn { turns_begun: u64 },
    RestOfGame,
}

impl GoadExpiry {
    fn expired_at(self, turn: u64) -> bool {
        matches!(self, Self::NextTurn { turns_begun } if turns_begun <= turn)
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct GoadDesignation {
    pub goader: SeatId,
    pub expiry: GoadExpiry,
    pub created: EventId,
}

impl State {
    /// Return the new applicable lifetime, or None if the same goader's
    /// existing designation already supplies this full duration.
    pub(crate) fn prepare_goad_designation(
        &self,
        object: ObjectRef,
        goader: SeatId,
        rest_of_game: bool,
    ) -> Result<Option<GoadExpiry>, StateError> {
        let card = self.require_present_permanent(
            object,
            "goad requires a present exact permanent and active goader",
        )?;
        let player = self.require_live_seat(
            goader,
            "goad requires a present exact permanent and active goader",
        )?;
        if self.rules_profile().edition() != RulesEdition::StateAuthority {
            return Err(StateError::InvalidMutation(
                "goad requires a present exact permanent and active goader",
            ));
        }
        let expiry = if rest_of_game {
            GoadExpiry::RestOfGame
        } else {
            GoadExpiry::NextTurn {
                turns_begun: player
                    .turns_begun
                    .checked_add(1)
                    .ok_or(StateError::Limit("goad expiration turn"))?,
            }
        };
        let already = card.goad_designations.iter().any(|entry| {
            entry.goader == goader
                && (entry.expiry == GoadExpiry::RestOfGame || entry.expiry == expiry)
        });
        Ok((!already).then_some(expiry))
    }

    pub(crate) fn commit_goad_designation(
        &mut self,
        object: ObjectRef,
        designation: GoadDesignation,
    ) -> Result<(), StateError> {
        if self.prepare_goad_designation(
            object,
            designation.goader,
            designation.expiry == GoadExpiry::RestOfGame,
        )? != Some(designation.expiry)
            || tail(self) != designation.created
            || !self.goad_receipt_matches(object, designation)
        {
            return Err(StateError::InvalidMutation(
                "goad lacks its actual current designation event",
            ));
        }
        let entries = &mut self.object_mut(object)?.goad_designations;
        match entries.binary_search_by_key(&designation.goader, |entry| entry.goader) {
            Ok(index) => entries[index] = designation,
            Err(index) => entries.insert(index, designation),
        }
        Ok(())
    }

    pub(crate) fn expire_goad_at_departed_turn(
        &mut self,
        boundary: DepartedTurnBoundary,
    ) -> Result<Vec<ObjectRef>, StateError> {
        boundary.validate(self).map_err(|_| {
            StateError::InvalidMutation("goad expiry has no departed turn boundary")
        })?;
        let owner = boundary.owner();
        let player = self.player(owner)?;
        if player.in_game {
            return Err(StateError::InvalidMutation(
                "departed goad expiry requires a departed seat",
            ));
        }
        let due = player
            .turns_begun
            .checked_add(1)
            .ok_or(StateError::Limit("departed goad expiry turn"))?;
        Ok(self.expire_goad_designations(owner, due))
    }

    pub(crate) fn has_goad_expiring_for(&self, owner: SeatId) -> bool {
        let Some(turns_begun) = self
            .player(owner)
            .ok()
            .and_then(|player| player.turns_begun.checked_add(1))
        else {
            return false;
        };
        self.battlefield().any(|card| {
            card.goad_designations
                .iter()
                .any(|entry| entry.goader == owner && entry.expiry.expired_at(turns_begun))
        })
    }

    pub(super) fn expire_goad_designations(
        &mut self,
        goader: SeatId,
        turns_begun: u64,
    ) -> Vec<ObjectRef> {
        let affected = self
            .battlefield()
            .filter(|card| {
                card.goad_designations
                    .iter()
                    .any(|entry| entry.goader == goader && entry.expiry.expired_at(turns_begun))
            })
            .map(super::Card::reference)
            .collect::<Vec<_>>();
        for &object in &affected {
            self.object_mut(object)
                .expect("goad expiry matches the current incarnation")
                .goad_designations
                .retain(|entry| entry.goader != goader || !entry.expiry.expired_at(turns_begun));
        }
        affected
    }

    pub(super) fn validate_goad_designations(&self, card: &super::Card) -> Result<(), StateError> {
        if card.goad_designations.is_empty() {
            return Ok(());
        }
        if self.rules_profile().edition() != RulesEdition::StateAuthority
            || card.zone != Zone::Battlefield
            || card
                .goad_designations
                .windows(2)
                .any(|pair| pair[0].goader >= pair[1].goader)
            || card.goad_designations.iter().any(|&entry| {
                !self.goad_expiry_is_current(entry)
                    || !self.goad_receipt_matches(card.reference(), entry)
            })
        {
            return Err(StateError::InvalidSnapshot(
                "invalid retained goad designation",
            ));
        }
        Ok(())
    }

    fn goad_expiry_is_current(&self, entry: GoadDesignation) -> bool {
        let Ok(player) = self.player(entry.goader) else {
            return false;
        };
        match entry.expiry {
            GoadExpiry::NextTurn { turns_begun } => {
                player.turns_begun.checked_add(1) == Some(turns_begun)
                    && (player.in_game
                        || !has_departed_turn_visit_after(self, entry.goader, entry.created))
            }
            GoadExpiry::RestOfGame => true,
        }
    }

    fn goad_receipt_matches(&self, object: ObjectRef, designation: GoadDesignation) -> bool {
        event_time(self, designation.created).is_some_and(|time| {
            time.turn_sequence > 0 && time.turn_sequence <= self.turn_sequence()
        }) && matches!(
            event_at(self, designation.created).map(|event| &event.kind),
            Some(EventKind::PermanentGoaded { permanent, goader, expiry })
                if (*permanent, *goader, *expiry) == (object, designation.goader, designation.expiry)
        )
    }
}
