//! Scoped once-play permission for committed face-up exile occurrences.

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};

use super::{ObjectId, ObjectRef, SeatId, State, StateError, Zone};
use crate::game::events::{self, EventId, FaceUpExileProof};

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(transparent)]
pub struct PlayPermissionId(u64);

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PermittedPlayPrice {
    Printed,
    PrintedOrWithoutBaseManaCost,
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PlayPermissionDuration {
    #[default]
    ThroughNextOwnTurn,
    ThisTurn,
    WhileExiled,
}

impl PlayPermissionDuration {
    pub fn is_default(&self) -> bool {
        *self == Self::ThroughNextOwnTurn
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PlayPermissionView {
    pub id: PlayPermissionId,
    pub price: PermittedPlayPrice,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct Permission {
    actor: SeatId,
    object: ObjectRef,
    cause: EventId,
    issued_own_turn: u64,
    price: PermittedPlayPrice,
    #[serde(default, skip_serializing_if = "PlayPermissionDuration::is_default")]
    duration: PlayPermissionDuration,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    issued_turn: Option<u64>,
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct PlayPermissions {
    next_id: u64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    last_issued_event: Option<EventId>,
    active: BTreeMap<PlayPermissionId, Permission>,
}

/// A command branch rederives this immediately before commit. A held decision
/// serializes only its actual actor, occurrence and issued permission ID.
pub(crate) struct PreparedPlayPermission {
    id: PlayPermissionId,
    permission: Permission,
}

/// An exact spent source grant, carried by the committed move and its Stack incarnation.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ConsumedPlayPermission {
    id: PlayPermissionId,
    permission: Permission,
}

impl ConsumedPlayPermission {
    pub(crate) fn actor(&self) -> SeatId {
        self.permission.actor
    }
    pub(crate) fn object(&self) -> ObjectRef {
        self.permission.object
    }
    pub(crate) fn id(&self) -> PlayPermissionId {
        self.id
    }
    pub(crate) fn cause(&self) -> EventId {
        self.permission.cause
    }
    pub(crate) fn price(&self) -> PermittedPlayPrice {
        self.permission.price
    }
}

impl PlayPermissions {
    pub(super) fn is_default(&self) -> bool {
        self.next_id == 0 && self.last_issued_event.is_none() && self.active.is_empty()
    }
}

impl State {
    /// Called through the actual public exile occurrence owner. No selection
    /// reply, printed text, or old stale card supplies a proof.
    pub(crate) fn bank_play_permissions(
        &mut self,
        proof: &FaceUpExileProof,
    ) -> Result<Vec<PlayPermissionId>, StateError> {
        let actor = proof.actor();
        let player = self.player(actor)?;
        if !player.in_game {
            return Err(StateError::InvalidMutation(
                "permission grantee is out of the game",
            ));
        }
        let issued_own_turn = proof.issued_own_turn();
        let duration = proof.duration();
        let issued_turn = proof.issued_turn();
        if issued_own_turn != player.turns_begun
            || match duration {
                PlayPermissionDuration::ThroughNextOwnTurn => issued_turn.is_some(),
                _ => issued_turn != Some(self.turn_sequence()) || self.turn_sequence() == 0,
            }
            || self
                .play_permissions
                .last_issued_event
                .is_some_and(|event| event >= proof.event())
        {
            return Err(StateError::InvalidMutation(
                "exile permission issuance was not the current committed occurrence",
            ));
        }
        if duration == PlayPermissionDuration::ThroughNextOwnTurn {
            issued_own_turn
                .checked_add(1)
                .ok_or(StateError::Limit("play permission expiry"))?;
        }
        let arrivals = proof.arrivals();
        if arrivals.is_empty() {
            return Ok(Vec::new());
        }
        let unique = arrivals.iter().copied().collect::<BTreeSet<_>>();
        if arrivals.len() != unique.len() {
            return Err(StateError::InvalidMutation(
                "permission proof repeats an exact exile arrival",
            ));
        }
        let last = self
            .play_permissions
            .next_id
            .checked_add(arrivals.len() as u64)
            .ok_or(StateError::Limit("play permission identities"))?;
        for &object in arrivals {
            let card = self.object(object)?;
            if card.zone != Zone::Exile
                || card.face_down
                || self.play_permission(actor, object).is_some()
                || !events::face_up_exile_proof_matches_timing(
                    self,
                    proof.event(),
                    actor,
                    object,
                    proof.price(),
                    issued_own_turn,
                    duration,
                    issued_turn,
                )
            {
                return Err(StateError::InvalidMutation(
                    "permission proof does not match a new disclosed exile arrival",
                ));
            }
        }
        let mut issued = Vec::with_capacity(arrivals.len());
        for &object in arrivals {
            self.play_permissions.next_id += 1;
            let id = PlayPermissionId(self.play_permissions.next_id);
            let row = Permission {
                actor,
                object,
                cause: proof.event(),
                issued_own_turn,
                price: proof.price(),
                duration,
                issued_turn,
            };
            self.play_permissions.active.insert(id, row);
            issued.push(id);
        }
        self.play_permissions.last_issued_event = Some(proof.event());
        debug_assert_eq!(last, self.play_permissions.next_id);
        Ok(issued)
    }

    pub(crate) fn play_permission(
        &self,
        actor: SeatId,
        object: ObjectRef,
    ) -> Option<PlayPermissionView> {
        self.play_permissions
            .active
            .iter()
            .find_map(|(&id, permission)| {
                (permission.actor == actor
                    && permission.object == object
                    && self.permission_is_live(permission))
                .then_some(PlayPermissionView {
                    id,
                    price: permission.price,
                })
            })
    }

    pub(crate) fn play_permission_sources(
        &self,
        actor: SeatId,
    ) -> impl Iterator<Item = ObjectRef> + '_ {
        self.play_permissions
            .active
            .values()
            .filter_map(move |permission| {
                (permission.actor == actor && self.permission_is_live(permission))
                    .then_some(permission.object)
            })
    }

    pub(crate) fn prepare_play_permission(
        &self,
        actor: SeatId,
        object: ObjectRef,
        id: PlayPermissionId,
    ) -> Result<PreparedPlayPermission, StateError> {
        let row = self
            .play_permissions
            .active
            .get(&id)
            .filter(|row| {
                row.actor == actor && row.object == object && self.permission_is_live(row)
            })
            .copied()
            .ok_or(StateError::InvalidMutation(
                "the issued play permission is no longer current",
            ))?;
        Ok(PreparedPlayPermission {
            id,
            permission: row,
        })
    }

    pub(crate) fn consume_play_permission(
        &mut self,
        prepared: PreparedPlayPermission,
    ) -> Result<ConsumedPlayPermission, StateError> {
        let current = self.prepare_play_permission(
            prepared.permission.actor,
            prepared.permission.object,
            prepared.id,
        )?;
        if current.permission != prepared.permission {
            return Err(StateError::InvalidMutation(
                "the play permission changed while preparing its use",
            ));
        }
        self.play_permissions.active.remove(&prepared.id);
        Ok(ConsumedPlayPermission {
            id: prepared.id,
            permission: prepared.permission,
        })
    }

    pub(crate) fn valid_play_permission_departure(&self, receipt: &ConsumedPlayPermission) -> bool {
        self.permission_is_live(&receipt.permission) && self.play_permission_consumed(receipt)
    }

    pub(crate) fn play_permission_consumed(&self, receipt: &ConsumedPlayPermission) -> bool {
        receipt.id().0 != 0
            && receipt.id().0 <= self.play_permissions.next_id
            && !self.play_permissions.active.contains_key(&receipt.id())
            && events::face_up_exile_proof_matches_timing(
                self,
                receipt.cause(),
                receipt.actor(),
                receipt.object(),
                receipt.price(),
                receipt.permission.issued_own_turn,
                receipt.permission.duration,
                receipt.permission.issued_turn,
            )
    }

    pub(super) fn validate_stack_play_permissions(&self) -> Result<(), StateError> {
        let mut used = BTreeSet::new();
        for card in self.cards() {
            if let Some(receipt) = &card.stack_play_permission {
                let origin = receipt.object();
                if card.zone != Zone::Stack
                    || card.controller != receipt.actor()
                    || card.id != origin.id
                    || origin.incarnation.checked_add(1) != Some(card.incarnation)
                    || !used.insert(receipt.id())
                    || !self.play_permission_consumed(receipt)
                {
                    return Err(StateError::InvalidSnapshot(
                        "stack card lacks its exact spent exile permission",
                    ));
                }
            } else if card.zone == Zone::Stack && card.controller != card.owner {
                return Err(StateError::InvalidSnapshot(
                    "foreign-owned stack card has no spent exile permission",
                ));
            }
        }
        Ok(())
    }

    fn permission_is_live(&self, permission: &Permission) -> bool {
        self.player(permission.actor).is_ok_and(|actor| {
            actor.in_game
                && actor.turns_begun >= permission.issued_own_turn
                && match permission.duration {
                    PlayPermissionDuration::ThroughNextOwnTurn => {
                        permission.issued_turn.is_none()
                            && permission
                                .issued_own_turn
                                .checked_add(1)
                                .is_some_and(|expiry| actor.turns_begun <= expiry)
                    }
                    PlayPermissionDuration::ThisTurn => {
                        permission.issued_turn == Some(self.turn_sequence())
                    }
                    PlayPermissionDuration::WhileExiled => permission
                        .issued_turn
                        .is_some_and(|turn| turn > 0 && turn <= self.turn_sequence()),
                }
        }) && self
            .object(permission.object)
            .is_ok_and(|card| card.zone == Zone::Exile && !card.face_down)
    }

    /// Called after actual completed cleanup, after any required repeat. An
    /// extra or skipped turn is interpreted only by the owning turn scheduler.
    pub(crate) fn expire_play_permissions_at_cleanup(&mut self, seat: SeatId, own_turn: u64) {
        let turn = self.turn_sequence();
        self.play_permissions
            .active
            .retain(|_, grant| match grant.duration {
                PlayPermissionDuration::ThroughNextOwnTurn => {
                    grant.actor != seat
                        || grant
                            .issued_own_turn
                            .checked_add(1)
                            .is_some_and(|expiry| expiry > own_turn)
                }
                PlayPermissionDuration::ThisTurn => {
                    grant.issued_turn.is_some_and(|issued| issued > turn)
                }
                PlayPermissionDuration::WhileExiled => true,
            });
    }

    pub(super) fn forget_object_play_permissions(&mut self, id: ObjectId) {
        self.play_permissions
            .active
            .retain(|_, grant| grant.object.id != id);
    }

    pub(super) fn forget_player_play_permissions(&mut self, seat: SeatId) {
        self.play_permissions
            .active
            .retain(|_, grant| grant.actor != seat);
    }

    pub(super) fn validate_play_permissions(&self) -> Result<(), StateError> {
        let last = self.play_permissions.last_issued_event;
        if last.is_some_and(|event| event > events::tail(self))
            || (self.play_permissions.next_id == 0) != last.is_none()
        {
            return Err(StateError::InvalidSnapshot(
                "invalid committed exile issuance cursor",
            ));
        }
        let mut seen = BTreeSet::new();
        for (id, grant) in &self.play_permissions.active {
            if id.0 == 0
                || id.0 > self.play_permissions.next_id
                || last.is_none_or(|event| grant.cause > event)
                || !seen.insert((grant.actor, grant.object))
                || !self.permission_is_live(grant)
                || !events::face_up_exile_proof_matches_timing(
                    self,
                    grant.cause,
                    grant.actor,
                    grant.object,
                    grant.price,
                    grant.issued_own_turn,
                    grant.duration,
                    grant.issued_turn,
                )
            {
                return Err(StateError::InvalidSnapshot(
                    "play permission lacks its live scoped exile proof",
                ));
            }
        }
        Ok(())
    }
}
