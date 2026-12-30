//! Scoped once-play permission for committed face-up exile occurrences.

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};

use super::{ObjectId, ObjectRef, SeatId, State, StateError, Zone};
use crate::game::events::{self, EventId, FaceUpExileProof};
use crate::game::scheduler::Step;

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
    /// Playable through the end of the next turn globally (`issued_turn + 1`).
    ThroughEndOfNextTurn,
    /// Playable until the grantee's next upkeep step begins.
    UntilNextUpkeep,
    /// CR 702.62: Retained while face up in exile; cast trigger fires when last time counter is removed.
    WhileSuspended,
    /// CR 702.143: Retained while face up in exile; castable only on a later turn (`current_turn > issued_turn`).
    WhileForetold,
    /// CR 702.170: Retained while face up in exile; castable only on a later turn (`current_turn > issued_turn`).
    WhilePlotted,
    /// CR 702.88: Retained until the grantee's next upkeep; active only during that upkeep step.
    ReboundNextUpkeep,
    /// Playable from exile during the turn it was exiled; expires at cleanup.
    WarpThisTurn,
}

impl PlayPermissionDuration {
    pub fn is_default(&self) -> bool {
        *self == Self::ThroughNextOwnTurn
    }

    pub const fn requires_issued_turn(self) -> bool {
        !matches!(self, Self::ThroughNextOwnTurn)
    }

    pub const fn expires_at_cleanup(self) -> bool {
        matches!(
            self,
            Self::ThroughNextOwnTurn
                | Self::ThisTurn
                | Self::ThroughEndOfNextTurn
                | Self::WarpThisTurn
        )
    }

    pub const fn persists_while_exiled(self) -> bool {
        matches!(
            self,
            Self::WhileExiled | Self::WhileSuspended | Self::WhileForetold | Self::WhilePlotted
        )
    }

    /// True if a permission granted with `(issued_own_turn, issued_turn)` has
    /// not yet expired and may legally remain retained in state.
    pub fn is_retained_at(
        self,
        issued_own_turn: u64,
        issued_turn: Option<u64>,
        current_turn: u64,
        actor_turns_begun: u64,
        is_actor_turn: bool,
        step: Step,
    ) -> bool {
        if actor_turns_begun < issued_own_turn {
            return false;
        }
        match self {
            Self::ThroughNextOwnTurn => {
                issued_turn.is_none()
                    && issued_own_turn
                        .checked_add(1)
                        .is_some_and(|expiry| actor_turns_begun <= expiry)
            }
            Self::ThisTurn | Self::WarpThisTurn => {
                issued_turn.is_some_and(|issued| issued > 0 && issued == current_turn)
            }
            Self::ThroughEndOfNextTurn => issued_turn.is_some_and(|issued| {
                issued > 0
                    && current_turn >= issued
                    && issued
                        .checked_add(1)
                        .is_some_and(|expiry| current_turn <= expiry)
            }),
            Self::UntilNextUpkeep => {
                issued_turn.is_some_and(|issued| issued > 0 && current_turn >= issued)
                    && actor_turns_begun == issued_own_turn
            }
            Self::ReboundNextUpkeep => {
                issued_turn.is_some_and(|issued| issued > 0 && current_turn >= issued)
                    && match issued_own_turn.checked_add(1) {
                        Some(_) if actor_turns_begun == issued_own_turn => true,
                        Some(next_own) if actor_turns_begun == next_own => {
                            !is_actor_turn
                                || matches!(step, Step::Opening | Step::Untap | Step::Upkeep)
                        }
                        _ => false,
                    }
            }
            Self::WhileExiled | Self::WhileSuspended | Self::WhileForetold | Self::WhilePlotted => {
                issued_turn.is_some_and(|issued| issued > 0 && issued <= current_turn)
            }
        }
    }

    /// True if a permission granted with `(issued_own_turn, issued_turn)` is
    /// currently within its permitted play/cast window.
    pub fn is_active_at(
        self,
        issued_own_turn: u64,
        issued_turn: Option<u64>,
        current_turn: u64,
        actor_turns_begun: u64,
        is_actor_turn: bool,
        step: Step,
    ) -> bool {
        if !self.is_retained_at(
            issued_own_turn,
            issued_turn,
            current_turn,
            actor_turns_begun,
            is_actor_turn,
            step,
        ) {
            return false;
        }
        match self {
            Self::ReboundNextUpkeep => {
                issued_own_turn.checked_add(1) == Some(actor_turns_begun)
                    && is_actor_turn
                    && step == Step::Upkeep
            }
            Self::WhileForetold | Self::WhilePlotted => {
                issued_turn.is_some_and(|issued| current_turn > issued)
            }
            Self::ThroughNextOwnTurn
            | Self::ThisTurn
            | Self::ThroughEndOfNextTurn
            | Self::UntilNextUpkeep
            | Self::WhileExiled
            | Self::WhileSuspended
            | Self::WarpThisTurn => true,
        }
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

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum ExileDesignationKind {
    /// CR 702.35: Exiled face up by madness; castable while its window remains open.
    Madness,
    /// CR 702.143: Exiled face down via foretell; castable on a later turn (`current_turn > issued_turn`).
    Foretell,
    /// CR 702.170: Exiled face up via plot; castable on a later turn (`current_turn > issued_turn`).
    Plot,
}

impl ExileDesignationKind {
    pub(crate) const fn duration(self) -> PlayPermissionDuration {
        match self {
            Self::Madness => PlayPermissionDuration::WhileSuspended,
            Self::Foretell => PlayPermissionDuration::WhileForetold,
            Self::Plot => PlayPermissionDuration::WhilePlotted,
        }
    }

    pub(crate) const fn expects_face_down(self) -> bool {
        matches!(self, Self::Foretell)
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ExileDesignation {
    pub(crate) actor: SeatId,
    pub(crate) object: ObjectRef,
    pub(crate) kind: ExileDesignationKind,
    pub(crate) issued_own_turn: u64,
    pub(crate) issued_turn: u64,
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct PlayPermissions {
    next_id: u64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    last_issued_event: Option<EventId>,
    active: BTreeMap<PlayPermissionId, Permission>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    exile_designations: BTreeMap<ObjectId, ExileDesignation>,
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
        self.next_id == 0
            && self.last_issued_event.is_none()
            && self.active.is_empty()
            && self.exile_designations.is_empty()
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
                PlayPermissionDuration::ThisTurn
                | PlayPermissionDuration::WhileExiled
                | PlayPermissionDuration::ThroughEndOfNextTurn
                | PlayPermissionDuration::UntilNextUpkeep
                | PlayPermissionDuration::WhileSuspended
                | PlayPermissionDuration::WhileForetold
                | PlayPermissionDuration::WhilePlotted
                | PlayPermissionDuration::ReboundNextUpkeep
                | PlayPermissionDuration::WarpThisTurn => {
                    issued_turn != Some(self.turn_sequence()) || self.turn_sequence() == 0
                }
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
        match duration {
            PlayPermissionDuration::ThroughNextOwnTurn
            | PlayPermissionDuration::ReboundNextUpkeep => {
                issued_own_turn
                    .checked_add(1)
                    .ok_or(StateError::Limit("play permission expiry"))?;
            }
            PlayPermissionDuration::ThroughEndOfNextTurn => {
                issued_turn
                    .and_then(|turn| turn.checked_add(1))
                    .ok_or(StateError::Limit("play permission expiry"))?;
            }
            PlayPermissionDuration::ThisTurn
            | PlayPermissionDuration::WhileExiled
            | PlayPermissionDuration::UntilNextUpkeep
            | PlayPermissionDuration::WhileSuspended
            | PlayPermissionDuration::WhileForetold
            | PlayPermissionDuration::WhilePlotted
            | PlayPermissionDuration::WarpThisTurn => {}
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
                || self.has_retained_play_permission(actor, object)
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

    pub(crate) fn play_permission_is_active_at(
        &self,
        duration: PlayPermissionDuration,
        actor: SeatId,
        issued_own_turn: u64,
        issued_turn: Option<u64>,
    ) -> bool {
        self.player(actor).is_ok_and(|player| {
            player.in_game
                && duration.is_active_at(
                    issued_own_turn,
                    issued_turn,
                    self.turn_sequence(),
                    player.turns_begun,
                    self.active_player() == actor,
                    self.scheduler.turn.step,
                )
        })
    }

    fn has_retained_play_permission(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.play_permissions.active.values().any(|permission| {
            permission.actor == actor
                && permission.object == object
                && self.permission_is_retained(permission)
        })
    }

    fn permission_is_retained(&self, permission: &Permission) -> bool {
        self.player(permission.actor).is_ok_and(|actor| {
            actor.in_game
                && permission.duration.is_retained_at(
                    permission.issued_own_turn,
                    permission.issued_turn,
                    self.turn_sequence(),
                    actor.turns_begun,
                    self.active_player() == permission.actor,
                    self.scheduler.turn.step,
                )
        }) && self
            .object(permission.object)
            .is_ok_and(|card| card.zone == Zone::Exile && !card.face_down)
    }

    fn permission_is_live(&self, permission: &Permission) -> bool {
        self.player(permission.actor).is_ok_and(|actor| {
            actor.in_game
                && permission.duration.is_active_at(
                    permission.issued_own_turn,
                    permission.issued_turn,
                    self.turn_sequence(),
                    actor.turns_begun,
                    self.active_player() == permission.actor,
                    self.scheduler.turn.step,
                )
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
                PlayPermissionDuration::ThisTurn | PlayPermissionDuration::WarpThisTurn => {
                    grant.issued_turn.is_some_and(|issued| issued > turn)
                }
                PlayPermissionDuration::ThroughEndOfNextTurn => grant
                    .issued_turn
                    .and_then(|issued| issued.checked_add(1))
                    .is_some_and(|expiry| expiry > turn),
                PlayPermissionDuration::UntilNextUpkeep => {
                    grant.actor != seat || grant.issued_own_turn >= own_turn
                }
                PlayPermissionDuration::ReboundNextUpkeep => {
                    grant.actor != seat
                        || grant
                            .issued_own_turn
                            .checked_add(1)
                            .is_some_and(|next_own| next_own > own_turn)
                }
                PlayPermissionDuration::WhileExiled
                | PlayPermissionDuration::WhileSuspended
                | PlayPermissionDuration::WhileForetold
                | PlayPermissionDuration::WhilePlotted => true,
            });
    }

    /// Called when `seat` enters its upkeep step to expire `UntilNextUpkeep` grants.
    pub(crate) fn expire_play_permissions_at_upkeep(&mut self, seat: SeatId, own_turn: u64) {
        self.play_permissions
            .active
            .retain(|_, grant| match grant.duration {
                PlayPermissionDuration::UntilNextUpkeep => {
                    grant.actor != seat || grant.issued_own_turn >= own_turn
                }
                _ => true,
            });
    }

    /// Called when `seat` leaves its upkeep step to expire uncast `ReboundNextUpkeep` grants.
    pub(crate) fn expire_play_permissions_after_upkeep(&mut self, seat: SeatId, own_turn: u64) {
        self.play_permissions
            .active
            .retain(|_, grant| match grant.duration {
                PlayPermissionDuration::ReboundNextUpkeep => {
                    grant.actor != seat
                        || grant
                            .issued_own_turn
                            .checked_add(1)
                            .is_some_and(|next_own| next_own > own_turn)
                }
                _ => true,
            });
    }

    /// Records a Madness, Foretell, or Plot exile designation on an object
    /// currently in exile with the matching face orientation.
    pub(crate) fn mark_exile_designation(
        &mut self,
        actor: SeatId,
        object: ObjectRef,
        kind: ExileDesignationKind,
    ) -> Result<ExileDesignation, StateError> {
        let player = self.player(actor)?;
        if !player.in_game {
            return Err(StateError::InvalidMutation(
                "exile designation actor is out of the game",
            ));
        }
        let issued_turn = self.turn_sequence();
        if issued_turn == 0 {
            return Err(StateError::InvalidMutation(
                "exile designation requires an active turn",
            ));
        }
        let card = self.object(object)?;
        if card.zone != Zone::Exile
            || card.owner != actor
            || card.face_down != kind.expects_face_down()
        {
            return Err(StateError::InvalidMutation(
                "exile designation does not match the exiled card state",
            ));
        }
        if self
            .play_permissions
            .exile_designations
            .contains_key(&object.id)
        {
            return Err(StateError::InvalidMutation(
                "object already has an exile designation",
            ));
        }
        let designation = ExileDesignation {
            actor,
            object,
            kind,
            issued_own_turn: player.turns_begun,
            issued_turn,
        };
        self.play_permissions
            .exile_designations
            .insert(object.id, designation);
        Ok(designation)
    }

    pub(crate) fn exile_designation(&self, object: ObjectRef) -> Option<ExileDesignation> {
        self.play_permissions
            .exile_designations
            .get(&object.id)
            .copied()
            .filter(|designation| {
                designation.object == object && self.designation_is_retained(designation)
            })
    }

    pub(crate) fn clear_exile_designation(&mut self, object: ObjectRef) -> Option<ExileDesignation> {
        let matches = self
            .play_permissions
            .exile_designations
            .get(&object.id)
            .is_some_and(|designation| designation.object == object);
        matches
            .then(|| self.play_permissions.exile_designations.remove(&object.id))
            .flatten()
    }

    pub(crate) fn has_live_madness(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_exile_designation(actor, object, ExileDesignationKind::Madness)
    }

    pub(crate) fn has_live_foretold(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_exile_designation(actor, object, ExileDesignationKind::Foretell)
    }

    pub(crate) fn has_live_plotted(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_exile_designation(actor, object, ExileDesignationKind::Plot)
    }

    fn has_live_exile_designation(
        &self,
        actor: SeatId,
        object: ObjectRef,
        kind: ExileDesignationKind,
    ) -> bool {
        self.play_permissions
            .exile_designations
            .get(&object.id)
            .is_some_and(|designation| {
                designation.actor == actor
                    && designation.object == object
                    && designation.kind == kind
                    && self.designation_is_live(designation)
            })
    }

    fn designation_matches_exile_card(&self, designation: &ExileDesignation) -> bool {
        self.object(designation.object).is_ok_and(|card| {
            card.zone == Zone::Exile
                && card.owner == designation.actor
                && card.face_down == designation.kind.expects_face_down()
        })
    }

    fn designation_is_retained(&self, designation: &ExileDesignation) -> bool {
        self.player(designation.actor).is_ok_and(|actor| {
            actor.in_game
                && designation.kind.duration().is_retained_at(
                    designation.issued_own_turn,
                    Some(designation.issued_turn),
                    self.turn_sequence(),
                    actor.turns_begun,
                    self.active_player() == designation.actor,
                    self.scheduler.turn.step,
                )
        }) && self.designation_matches_exile_card(designation)
    }

    fn designation_is_live(&self, designation: &ExileDesignation) -> bool {
        self.play_permission_is_active_at(
            designation.kind.duration(),
            designation.actor,
            designation.issued_own_turn,
            Some(designation.issued_turn),
        ) && self.designation_matches_exile_card(designation)
    }

    pub(super) fn forget_object_play_permissions(&mut self, id: ObjectId) {
        self.play_permissions
            .active
            .retain(|_, grant| grant.object.id != id);
        self.play_permissions.exile_designations.remove(&id);
    }

    pub(super) fn forget_player_play_permissions(&mut self, seat: SeatId) {
        self.play_permissions
            .active
            .retain(|_, grant| grant.actor != seat);
        self.play_permissions
            .exile_designations
            .retain(|_, designation| designation.actor != seat);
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
                || !self.permission_is_retained(grant)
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
        for (&id, designation) in &self.play_permissions.exile_designations {
            if designation.object.id != id
                || designation.issued_turn == 0
                || designation.issued_turn > self.turn_sequence()
                || !self.designation_is_retained(designation)
            {
                return Err(StateError::InvalidSnapshot(
                    "exile designation lacks its live exiled card",
                ));
            }
        }
        Ok(())
    }
}
