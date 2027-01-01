//! Scoped once-play permission for committed face-up exile occurrences.

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};

use super::{ObjectId, ObjectRef, SeatId, State, StateError, Zone};
use crate::game::artifacts::library::ImpulseDuration;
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
    /// CR 601.2f: Playable for its printed mana cost plus an additional generic mana tax.
    PrintedPlusGenericTax { generic: u16 },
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
    /// Playable until the next end step.
    UntilNextEndStep,
}

impl PlayPermissionDuration {
    pub(crate) const fn from_impulse_duration(duration: ImpulseDuration) -> Self {
        match duration {
            ImpulseDuration::UntilEndOfNextTurn => Self::ThroughEndOfNextTurn,
            ImpulseDuration::ThisTurn => Self::ThisTurn,
            ImpulseDuration::UntilNextEndStep => Self::UntilNextEndStep,
        }
    }

    pub fn is_default(&self) -> bool {
        *self == Self::ThroughNextOwnTurn
    }

    pub const fn requires_issued_turn(self) -> bool {
        !matches!(self, Self::ThroughNextOwnTurn)
    }

    pub const fn is_this_turn_window(self) -> bool {
        matches!(self, Self::ThisTurn | Self::WarpThisTurn)
    }

    pub const fn is_active_only_on_later_turn(self) -> bool {
        matches!(self, Self::WhileForetold | Self::WhilePlotted)
    }

    pub const fn expires_at_upkeep(self) -> bool {
        matches!(self, Self::UntilNextUpkeep)
    }

    pub const fn expires_after_upkeep(self) -> bool {
        matches!(self, Self::ReboundNextUpkeep)
    }

    pub const fn expires_at_cleanup(self) -> bool {
        matches!(
            self,
            Self::ThroughNextOwnTurn
                | Self::ThisTurn
                | Self::ThroughEndOfNextTurn
                | Self::WarpThisTurn
                | Self::UntilNextEndStep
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
            Self::ThisTurn | Self::WarpThisTurn | Self::UntilNextEndStep => {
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
            | Self::UntilNextEndStep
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
    /// CR 702.62: Exiled face up by suspend; cast trigger fires when the last time counter is removed.
    Suspend,
    /// CR 702.35: Exiled face up by madness; castable while its window remains open.
    Madness,
    /// CR 702.143: Exiled face down via foretell; castable on a later turn (`current_turn > issued_turn`).
    Foretell,
    /// CR 702.170: Exiled face up via plot; castable on a later turn (`current_turn > issued_turn`).
    Plot,
    /// Exiled face up via warp; playable from exile during the turn it was exiled, expiring at cleanup.
    Warp,
    /// CR 702.88: Exiled face up via rebound; castable without paying mana cost during next own upkeep.
    Rebound,
    /// CR 715.3d: Exiled face up on an adventure; creature half castable while exiled.
    Adventure,
}

impl ExileDesignationKind {
    pub(crate) const fn duration(self) -> PlayPermissionDuration {
        match self {
            Self::Suspend | Self::Madness => PlayPermissionDuration::WhileSuspended,
            Self::Foretell => PlayPermissionDuration::WhileForetold,
            Self::Plot => PlayPermissionDuration::WhilePlotted,
            Self::Warp => PlayPermissionDuration::WarpThisTurn,
            Self::Rebound => PlayPermissionDuration::ReboundNextUpkeep,
            Self::Adventure => PlayPermissionDuration::WhileExiled,
        }
    }

    pub(crate) const fn expects_face_down(self) -> bool {
        matches!(self, Self::Foretell)
    }

    pub(crate) const fn expires_at_cleanup(self) -> bool {
        self.duration().expires_at_cleanup()
    }

    pub(crate) const fn persists_while_exiled(self) -> bool {
        self.duration().persists_while_exiled()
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

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum GraveyardCastKind {
    /// CR 702.138: Cast from graveyard for escape cost plus exiling other graveyard cards.
    Escape,
    /// CR 702.34: Cast from graveyard for flashback cost; exiled when leaving the stack.
    Flashback,
    /// CR 702.81: Cast from graveyard by discarding a land card as an additional cost.
    Retrace,
    /// CR 702.133: Cast from graveyard by discarding a card as an additional cost; exiled on stack departure.
    JumpStart,
    /// CR 702.127: Aftermath half cast from graveyard; exiled when leaving the stack.
    Aftermath,
    /// CR 702.187: Cast from graveyard during the turn it was discarded; expires at cleanup.
    Mayhem,
}

impl GraveyardCastKind {
    pub(crate) const fn duration(self) -> PlayPermissionDuration {
        match self {
            Self::Mayhem => PlayPermissionDuration::ThisTurn,
            Self::Escape
            | Self::Flashback
            | Self::Retrace
            | Self::JumpStart
            | Self::Aftermath => PlayPermissionDuration::WhileExiled,
        }
    }

    pub(crate) const fn exiles_on_stack_departure(self) -> bool {
        matches!(self, Self::Flashback | Self::JumpStart | Self::Aftermath)
    }

    pub(crate) const fn requires_discard_this_turn(self) -> bool {
        matches!(self, Self::Mayhem)
    }

    pub(crate) const fn requires_discard_additional_cost(self) -> bool {
        matches!(self, Self::Retrace | Self::JumpStart)
    }

    pub(crate) const fn requires_land_discard(self) -> bool {
        matches!(self, Self::Retrace)
    }

    pub(crate) const fn requires_graveyard_exile_cost(self) -> bool {
        matches!(self, Self::Escape)
    }

    pub(crate) const fn expires_at_cleanup(self) -> bool {
        self.duration().expires_at_cleanup()
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct GraveyardCastDesignation {
    pub(crate) actor: SeatId,
    pub(crate) object: ObjectRef,
    pub(crate) kind: GraveyardCastKind,
    pub(crate) issued_own_turn: u64,
    pub(crate) issued_turn: u64,
}

/// Scoped cast permission granted by `Operation::CastTargetedGraveyardSpell` (CR 608.2g).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ResolutionGraveyardCast {
    pub(crate) actor: SeatId,
    pub(crate) object: ObjectRef,
    pub(crate) issued_own_turn: u64,
    pub(crate) issued_turn: u64,
    pub(crate) without_mana_cost: bool,
    pub(crate) any_mana_type: bool,
    pub(crate) exile_on_stack_departure: bool,
    pub(crate) lock_further_spells_this_turn: bool,
    pub(crate) allow_land_play: bool,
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
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    graveyard_designations: BTreeMap<ObjectId, GraveyardCastDesignation>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    resolution_graveyard_casts: BTreeMap<ObjectId, ResolutionGraveyardCast>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    no_more_spells_turn: BTreeMap<SeatId, u64>,
    #[serde(default, skip_serializing_if = "BTreeSet::is_empty")]
    stack_exile_on_departure: BTreeSet<ObjectId>,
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
            && self.graveyard_designations.is_empty()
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
                | PlayPermissionDuration::WarpThisTurn
                | PlayPermissionDuration::UntilNextEndStep => {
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
            | PlayPermissionDuration::WarpThisTurn
            | PlayPermissionDuration::UntilNextEndStep => {}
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
        self.play_permissions.active.retain(|_, grant| {
            retained_at_cleanup(
                grant.duration,
                grant.actor,
                grant.issued_own_turn,
                grant.issued_turn,
                seat,
                own_turn,
                turn,
            )
        });
        self.play_permissions
            .exile_designations
            .retain(|_, designation| {
                retained_at_cleanup(
                    designation.kind.duration(),
                    designation.actor,
                    designation.issued_own_turn,
                    Some(designation.issued_turn),
                    seat,
                    own_turn,
                    turn,
                )
            });
        self.play_permissions
            .graveyard_designations
            .retain(|_, designation| {
                retained_at_cleanup(
                    designation.kind.duration(),
                    designation.actor,
                    designation.issued_own_turn,
                    Some(designation.issued_turn),
                    seat,
                    own_turn,
                    turn,
                )
            });
        self.play_permissions
            .resolution_graveyard_casts
            .retain(|_, grant| {
                retained_at_cleanup(
                    PlayPermissionDuration::ThisTurn,
                    grant.actor,
                    grant.issued_own_turn,
                    Some(grant.issued_turn),
                    seat,
                    own_turn,
                    turn,
                )
            });
        self.play_permissions
            .no_more_spells_turn
            .retain(|_, locked_turn| *locked_turn > turn);
        let live_stack_exiles: BTreeSet<ObjectId> = self
            .play_permissions
            .stack_exile_on_departure
            .iter()
            .copied()
            .filter(|id| self.card(*id).is_some_and(|card| card.zone == Zone::Stack))
            .collect();
        self.play_permissions.stack_exile_on_departure = live_stack_exiles;
    }

    /// Called when `seat` enters its upkeep step to expire `UntilNextUpkeep` grants.
    pub(crate) fn expire_play_permissions_at_upkeep(&mut self, seat: SeatId, own_turn: u64) {
        self.play_permissions.active.retain(|_, grant| {
            retained_at_upkeep(grant.duration, grant.actor, grant.issued_own_turn, seat, own_turn)
        });
        self.play_permissions
            .exile_designations
            .retain(|_, designation| {
                retained_at_upkeep(
                    designation.kind.duration(),
                    designation.actor,
                    designation.issued_own_turn,
                    seat,
                    own_turn,
                )
            });
        self.play_permissions
            .graveyard_designations
            .retain(|_, designation| {
                retained_at_upkeep(
                    designation.kind.duration(),
                    designation.actor,
                    designation.issued_own_turn,
                    seat,
                    own_turn,
                )
            });
    }

    /// Called when `seat` leaves its upkeep step to expire uncast `ReboundNextUpkeep` grants.
    pub(crate) fn expire_play_permissions_after_upkeep(&mut self, seat: SeatId, own_turn: u64) {
        self.play_permissions.active.retain(|_, grant| {
            retained_after_upkeep(grant.duration, grant.actor, grant.issued_own_turn, seat, own_turn)
        });
        self.play_permissions
            .exile_designations
            .retain(|_, designation| {
                retained_after_upkeep(
                    designation.kind.duration(),
                    designation.actor,
                    designation.issued_own_turn,
                    seat,
                    own_turn,
                )
            });
        self.play_permissions
            .graveyard_designations
            .retain(|_, designation| {
                retained_after_upkeep(
                    designation.kind.duration(),
                    designation.actor,
                    designation.issued_own_turn,
                    seat,
                    own_turn,
                )
            });
    }

    /// Records a Suspend, Madness, Foretell, Plot, Warp, or Adventure exile
    /// designation on an object currently in exile with the matching face orientation.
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

    pub(crate) fn has_live_suspended(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_exile_designation(actor, object, ExileDesignationKind::Suspend)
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

    pub(crate) fn has_live_warped(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_exile_designation(actor, object, ExileDesignationKind::Warp)
    }

    pub(crate) fn has_live_rebound(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_exile_designation(actor, object, ExileDesignationKind::Rebound)
    }

    pub(crate) fn has_live_adventure(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_exile_designation(actor, object, ExileDesignationKind::Adventure)
    }

    /// Records an Escape, Flashback, Retrace, JumpStart, Aftermath, or Mayhem
    /// cast designation on a face-up card currently in its owner's graveyard.
    pub(crate) fn mark_graveyard_cast_designation(
        &mut self,
        actor: SeatId,
        object: ObjectRef,
        kind: GraveyardCastKind,
    ) -> Result<GraveyardCastDesignation, StateError> {
        let player = self.player(actor)?;
        if !player.in_game {
            return Err(StateError::InvalidMutation(
                "graveyard cast designation actor is out of the game",
            ));
        }
        let issued_turn = self.turn_sequence();
        if issued_turn == 0 {
            return Err(StateError::InvalidMutation(
                "graveyard cast designation requires an active turn",
            ));
        }
        let card = self.object(object)?;
        if card.zone != Zone::Graveyard || card.owner != actor || card.face_down {
            return Err(StateError::InvalidMutation(
                "graveyard cast designation does not match the graveyard card state",
            ));
        }
        if self
            .play_permissions
            .graveyard_designations
            .contains_key(&object.id)
        {
            return Err(StateError::InvalidMutation(
                "object already has a graveyard cast designation",
            ));
        }
        let designation = GraveyardCastDesignation {
            actor,
            object,
            kind,
            issued_own_turn: player.turns_begun,
            issued_turn,
        };
        self.play_permissions
            .graveyard_designations
            .insert(object.id, designation);
        Ok(designation)
    }

    pub(crate) fn graveyard_cast_designation(
        &self,
        object: ObjectRef,
    ) -> Option<GraveyardCastDesignation> {
        self.play_permissions
            .graveyard_designations
            .get(&object.id)
            .copied()
            .filter(|designation| {
                designation.object == object && self.graveyard_designation_is_retained(designation)
            })
    }

    pub(crate) fn clear_graveyard_cast_designation(
        &mut self,
        object: ObjectRef,
    ) -> Option<GraveyardCastDesignation> {
        let matches = self
            .play_permissions
            .graveyard_designations
            .get(&object.id)
            .is_some_and(|designation| designation.object == object);
        matches
            .then(|| {
                self.play_permissions
                    .graveyard_designations
                    .remove(&object.id)
            })
            .flatten()
    }

    pub(crate) fn has_live_escape(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_graveyard_cast_designation(actor, object, GraveyardCastKind::Escape)
    }

    pub(crate) fn has_live_flashback(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_graveyard_cast_designation(actor, object, GraveyardCastKind::Flashback)
    }

    pub(crate) fn has_live_retrace(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_graveyard_cast_designation(actor, object, GraveyardCastKind::Retrace)
    }

    pub(crate) fn has_live_jump_start(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_graveyard_cast_designation(actor, object, GraveyardCastKind::JumpStart)
    }

    pub(crate) fn has_live_aftermath(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_graveyard_cast_designation(actor, object, GraveyardCastKind::Aftermath)
    }

    pub(crate) fn has_live_mayhem(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_graveyard_cast_designation(actor, object, GraveyardCastKind::Mayhem)
    }

    /// Grant a turn-scoped graveyard spell cast permission from a resolving effect.
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn grant_resolution_graveyard_cast(
        &mut self,
        actor: SeatId,
        object: ObjectRef,
        without_mana_cost: bool,
        any_mana_type: bool,
        exile_on_stack_departure: bool,
        lock_further_spells_this_turn: bool,
        allow_land_play: bool,
    ) -> Result<ResolutionGraveyardCast, StateError> {
        let player = self.player(actor)?;
        if !player.in_game {
            return Err(StateError::InvalidMutation(
                "resolution graveyard cast actor is out of the game",
            ));
        }
        let issued_turn = self.turn_sequence();
        if issued_turn == 0 {
            return Err(StateError::InvalidMutation(
                "resolution graveyard cast requires an active turn",
            ));
        }
        let card = self.object(object)?;
        if card.zone != Zone::Graveyard || card.face_down {
            return Err(StateError::InvalidMutation(
                "resolution graveyard cast card must be face up in a graveyard",
            ));
        }
        let grant = ResolutionGraveyardCast {
            actor,
            object,
            issued_own_turn: player.turns_begun,
            issued_turn,
            without_mana_cost,
            any_mana_type,
            exile_on_stack_departure,
            lock_further_spells_this_turn,
            allow_land_play,
        };
        self.play_permissions
            .resolution_graveyard_casts
            .insert(object.id, grant);
        Ok(grant)
    }

    /// Read a live resolution-granted graveyard cast permission for `(actor, object)`.
    pub(crate) fn resolution_graveyard_cast(
        &self,
        actor: SeatId,
        object: ObjectRef,
    ) -> Option<ResolutionGraveyardCast> {
        let grant = self
            .play_permissions
            .resolution_graveyard_casts
            .get(&object.id)
            .copied()?;
        let turn = self.turn_sequence();
        if grant.actor != actor
            || grant.object != object
            || turn == 0
            || grant.issued_turn != turn
            || !self.player(actor).is_ok_and(|player| player.in_game)
        {
            return None;
        }
        let card = self.object(object).ok()?;
        (card.zone == Zone::Graveyard && !card.face_down).then_some(grant)
    }

    /// Consume a resolution-granted graveyard cast permission upon casting.
    /// Marks `stack_object` for exile-instead-of-graveyard if required and
    /// engages the Conduit-of-Worlds turn spell lock if required.
    pub(crate) fn consume_resolution_graveyard_cast(
        &mut self,
        actor: SeatId,
        object: ObjectRef,
        stack_object: ObjectId,
    ) -> Option<ResolutionGraveyardCast> {
        let grant = self.resolution_graveyard_cast(actor, object)?;
        self.play_permissions
            .resolution_graveyard_casts
            .remove(&object.id);
        if grant.exile_on_stack_departure {
            self.play_permissions
                .stack_exile_on_departure
                .insert(stack_object);
        }
        if grant.lock_further_spells_this_turn {
            self.engage_spell_cast_lock_this_turn(actor);
        }
        Some(grant)
    }

    /// True if `actor` cannot cast additional spells this turn (e.g., Conduit of Worlds).
    pub(crate) fn has_spell_cast_lock_this_turn(&self, actor: SeatId) -> bool {
        let turn = self.turn_sequence();
        turn > 0
            && self
                .play_permissions
                .no_more_spells_turn
                .get(&actor)
                .is_some_and(|&locked| locked == turn)
    }

    pub(crate) fn engage_spell_cast_lock_this_turn(&mut self, actor: SeatId) {
        let turn = self.turn_sequence();
        if turn > 0 {
            self.play_permissions
                .no_more_spells_turn
                .insert(actor, turn);
        }
    }

    pub(crate) fn clear_stack_exile_on_departure(&mut self, object: ObjectId) -> bool {
        self.play_permissions
            .stack_exile_on_departure
            .remove(&object)
    }

    fn has_live_graveyard_cast_designation(
        &self,
        actor: SeatId,
        object: ObjectRef,
        kind: GraveyardCastKind,
    ) -> bool {
        self.play_permissions
            .graveyard_designations
            .get(&object.id)
            .is_some_and(|designation| {
                designation.actor == actor
                    && designation.object == object
                    && designation.kind == kind
                    && self.graveyard_designation_is_live(designation)
            })
    }

    fn designation_matches_graveyard_card(&self, designation: &GraveyardCastDesignation) -> bool {
        self.object(designation.object).is_ok_and(|card| {
            card.zone == Zone::Graveyard && card.owner == designation.actor && !card.face_down
        })
    }

    fn graveyard_designation_is_retained(&self, designation: &GraveyardCastDesignation) -> bool {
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
        }) && self.designation_matches_graveyard_card(designation)
    }

    fn graveyard_designation_is_live(&self, designation: &GraveyardCastDesignation) -> bool {
        self.play_permission_is_active_at(
            designation.kind.duration(),
            designation.actor,
            designation.issued_own_turn,
            Some(designation.issued_turn),
        ) && self.designation_matches_graveyard_card(designation)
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
        self.play_permissions.graveyard_designations.remove(&id);
    }

    pub(super) fn forget_player_play_permissions(&mut self, seat: SeatId) {
        self.play_permissions
            .active
            .retain(|_, grant| grant.actor != seat);
        self.play_permissions
            .exile_designations
            .retain(|_, designation| designation.actor != seat);
        self.play_permissions
            .graveyard_designations
            .retain(|_, designation| designation.actor != seat);
        self.play_permissions
            .resolution_graveyard_casts
            .retain(|_, grant| grant.actor != seat);
        self.play_permissions.no_more_spells_turn.remove(&seat);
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
        for (&id, designation) in &self.play_permissions.graveyard_designations {
            if designation.object.id != id
                || designation.issued_turn == 0
                || designation.issued_turn > self.turn_sequence()
                || !self.graveyard_designation_is_retained(designation)
            {
                return Err(StateError::InvalidSnapshot(
                    "graveyard cast designation lacks its live graveyard card",
                ));
            }
        }
        Ok(())
    }
}

fn retained_at_cleanup(
    duration: PlayPermissionDuration,
    actor: SeatId,
    issued_own_turn: u64,
    issued_turn: Option<u64>,
    seat: SeatId,
    own_turn: u64,
    current_turn: u64,
) -> bool {
    match duration {
        PlayPermissionDuration::ThroughNextOwnTurn => {
            actor != seat
                || issued_own_turn
                    .checked_add(1)
                    .is_some_and(|expiry| expiry > own_turn)
        }
        PlayPermissionDuration::ThisTurn
        | PlayPermissionDuration::WarpThisTurn
        | PlayPermissionDuration::UntilNextEndStep => {
            issued_turn.is_some_and(|issued| issued > current_turn)
        }
        PlayPermissionDuration::ThroughEndOfNextTurn => issued_turn
            .and_then(|issued| issued.checked_add(1))
            .is_some_and(|expiry| expiry > current_turn),
        PlayPermissionDuration::UntilNextUpkeep => actor != seat || issued_own_turn >= own_turn,
        PlayPermissionDuration::ReboundNextUpkeep => {
            actor != seat
                || issued_own_turn
                    .checked_add(1)
                    .is_some_and(|next_own| next_own > own_turn)
        }
        PlayPermissionDuration::WhileExiled
        | PlayPermissionDuration::WhileSuspended
        | PlayPermissionDuration::WhileForetold
        | PlayPermissionDuration::WhilePlotted => true,
    }
}

fn retained_at_upkeep(
    duration: PlayPermissionDuration,
    actor: SeatId,
    issued_own_turn: u64,
    seat: SeatId,
    own_turn: u64,
) -> bool {
    match duration {
        PlayPermissionDuration::UntilNextUpkeep => actor != seat || issued_own_turn >= own_turn,
        _ => true,
    }
}

fn retained_after_upkeep(
    duration: PlayPermissionDuration,
    actor: SeatId,
    issued_own_turn: u64,
    seat: SeatId,
    own_turn: u64,
) -> bool {
    match duration {
        PlayPermissionDuration::ReboundNextUpkeep => {
            actor != seat
                || issued_own_turn
                    .checked_add(1)
                    .is_some_and(|next_own| next_own > own_turn)
        }
        _ => true,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::{FixtureCard, ObjectKind};

    fn exiled_card(state: &mut State, owner: SeatId, face_down: bool) -> ObjectRef {
        let card = state
            .insert_card(
                FixtureCard {
                    definition: "fixture-definition".into(),
                    owner,
                    controller: owner,
                    zone: Zone::Exile,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap();
        if face_down {
            let entry = state.object_mut(card).unwrap();
            entry.face_down = true;
            entry.known_to.clear();
            entry.known_to.insert(owner);
            entry.revealed_to.clear();
        }
        card
    }

    #[test]
    fn exile_designations_validate_orientation_timing_cleanup_and_zone_change() {
        let mut state = super::super::tests::match_state(301, 2);
        let alice = SeatId(0);
        let bob = SeatId(1);
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = alice;
        state.scheduler.turn.step = Step::PrecombatMain;
        state.player_mut(alice).unwrap().turns_begun = 1;

        let suspended = exiled_card(&mut state, alice, false);
        let madness = exiled_card(&mut state, alice, false);
        let foretold = exiled_card(&mut state, alice, true);
        let plotted = exiled_card(&mut state, alice, false);
        let warped = exiled_card(&mut state, alice, false);
        let adventure = exiled_card(&mut state, alice, false);

        // Orientation mismatch fails closed.
        assert!(
            state
                .mark_exile_designation(alice, foretold, ExileDesignationKind::Plot)
                .is_err()
        );
        assert!(
            state
                .mark_exile_designation(alice, plotted, ExileDesignationKind::Foretell)
                .is_err()
        );
        assert!(
            state
                .mark_exile_designation(bob, plotted, ExileDesignationKind::Plot)
                .is_err()
        );

        let d_susp = state
            .mark_exile_designation(alice, suspended, ExileDesignationKind::Suspend)
            .unwrap();
        let d_mad = state
            .mark_exile_designation(alice, madness, ExileDesignationKind::Madness)
            .unwrap();
        let d_fore = state
            .mark_exile_designation(alice, foretold, ExileDesignationKind::Foretell)
            .unwrap();
        let d_plot = state
            .mark_exile_designation(alice, plotted, ExileDesignationKind::Plot)
            .unwrap();
        let d_warp = state
            .mark_exile_designation(alice, warped, ExileDesignationKind::Warp)
            .unwrap();
        let d_adv = state
            .mark_exile_designation(alice, adventure, ExileDesignationKind::Adventure)
            .unwrap();

        // Duplicate designation is rejected.
        assert!(
            state
                .mark_exile_designation(alice, suspended, ExileDesignationKind::Adventure)
                .is_err()
        );

        // Serde round-trip for every variant.
        for d in [d_susp, d_mad, d_fore, d_plot, d_warp, d_adv] {
            let json = serde_json::to_string(&d).unwrap();
            let round: ExileDesignation = serde_json::from_str(&json).unwrap();
            assert_eq!(round, d);
        }

        // Same turn: Suspend/Madness/Warp/Adventure live; Foretell/Plot retained but not yet live.
        assert!(state.has_live_suspended(alice, suspended));
        assert!(state.has_live_madness(alice, madness));
        assert!(state.has_live_warped(alice, warped));
        assert!(state.has_live_adventure(alice, adventure));
        assert!(!state.has_live_foretold(alice, foretold));
        assert!(!state.has_live_plotted(alice, plotted));
        assert_eq!(
            state.exile_designation(foretold).map(|d| d.kind),
            Some(ExileDesignationKind::Foretell)
        );
        assert_eq!(
            state.exile_designation(plotted).map(|d| d.kind),
            Some(ExileDesignationKind::Plot)
        );
        state.validate_play_permissions().unwrap();

        // Cleanup expires Warp designation immediately.
        assert!(ExileDesignationKind::Warp.expires_at_cleanup());
        assert!(!ExileDesignationKind::Foretell.expires_at_cleanup());
        state.expire_play_permissions_at_cleanup(alice, 1);
        assert!(state.exile_designation(warped).is_none());
        assert!(!state.has_live_warped(alice, warped));

        // Next turn: Foretell & Plot become live.
        state.scheduler.turn.number = 2;
        state.scheduler.turn.active = bob;
        assert!(state.has_live_foretold(alice, foretold));
        assert!(state.has_live_plotted(alice, plotted));
        state.validate_play_permissions().unwrap();

        // Zone change clears designation with zero dangling refs.
        let moved = state.move_object(adventure, Zone::Hand, None).unwrap();
        assert_ne!(moved, adventure);
        assert!(state.exile_designation(adventure).is_none());
        assert!(state.exile_designation(moved).is_none());
        state.validate_play_permissions().unwrap();

        // Elimination clears all remaining designations for that player.
        state.forget_player_play_permissions(alice);
        assert!(state.play_permissions.exile_designations.is_empty());
        state.validate_play_permissions().unwrap();
    }

    #[test]
    fn play_permission_is_active_at_respects_duration_windows() {
        let mut state = super::super::tests::match_state(302, 2);
        let alice = SeatId(0);
        let bob = SeatId(1);
        state.scheduler.turn.number = 3;
        state.scheduler.turn.active = alice;
        state.scheduler.turn.step = Step::PrecombatMain;
        state.player_mut(alice).unwrap().turns_begun = 2;

        // Rebound: not active on issue turn, active on next own upkeep only.
        assert!(!state.play_permission_is_active_at(
            PlayPermissionDuration::ReboundNextUpkeep,
            alice,
            2,
            Some(3),
        ));
        assert!(state.play_permission_is_active_at(
            PlayPermissionDuration::WarpThisTurn,
            alice,
            2,
            Some(3),
        ));
        assert!(!state.play_permission_is_active_at(
            PlayPermissionDuration::WhileForetold,
            alice,
            2,
            Some(3),
        ));
        assert!(state.play_permission_is_active_at(
            PlayPermissionDuration::ThroughEndOfNextTurn,
            alice,
            2,
            Some(3),
        ));

        state.scheduler.turn.number = 4;
        state.scheduler.turn.active = bob;
        assert!(state.play_permission_is_active_at(
            PlayPermissionDuration::WhileForetold,
            alice,
            2,
            Some(3),
        ));
        assert!(state.play_permission_is_active_at(
            PlayPermissionDuration::ThroughEndOfNextTurn,
            alice,
            2,
            Some(3),
        ));
        assert!(!state.play_permission_is_active_at(
            PlayPermissionDuration::WarpThisTurn,
            alice,
            2,
            Some(3),
        ));

        state.scheduler.turn.number = 5;
        state.scheduler.turn.active = alice;
        state.scheduler.turn.step = Step::Upkeep;
        state.player_mut(alice).unwrap().turns_begun = 3;
        assert!(state.play_permission_is_active_at(
            PlayPermissionDuration::ReboundNextUpkeep,
            alice,
            2,
            Some(3),
        ));
        assert!(!state.play_permission_is_active_at(
            PlayPermissionDuration::ThroughEndOfNextTurn,
            alice,
            2,
            Some(3),
        ));
    }

    #[test]
    fn impulse_rebound_and_graveyard_cast_designations_enforce_expiry_and_rules() {
        assert_eq!(
            PlayPermissionDuration::from_impulse_duration(ImpulseDuration::ThisTurn),
            PlayPermissionDuration::ThisTurn
        );
        assert_eq!(
            PlayPermissionDuration::from_impulse_duration(ImpulseDuration::UntilEndOfNextTurn),
            PlayPermissionDuration::ThroughEndOfNextTurn
        );
        assert_eq!(
            PlayPermissionDuration::from_impulse_duration(ImpulseDuration::UntilNextEndStep),
            PlayPermissionDuration::UntilNextEndStep
        );
        assert!(PlayPermissionDuration::ThisTurn.is_this_turn_window());
        assert!(PlayPermissionDuration::WarpThisTurn.is_this_turn_window());
        assert!(PlayPermissionDuration::WhileForetold.is_active_only_on_later_turn());
        assert!(PlayPermissionDuration::WhilePlotted.is_active_only_on_later_turn());
        assert!(PlayPermissionDuration::UntilNextUpkeep.expires_at_upkeep());
        assert!(PlayPermissionDuration::ReboundNextUpkeep.expires_after_upkeep());

        let mut state = super::super::tests::match_state(303, 2);
        let alice = SeatId(0);
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = alice;
        state.scheduler.turn.step = Step::PrecombatMain;
        state.player_mut(alice).unwrap().turns_begun = 1;

        // Rebound exile designation: retained on issue turn, live only during next own upkeep.
        let rebound_card = exiled_card(&mut state, alice, false);
        let d_rebound = state
            .mark_exile_designation(alice, rebound_card, ExileDesignationKind::Rebound)
            .unwrap();
        assert_eq!(d_rebound.kind.duration(), PlayPermissionDuration::ReboundNextUpkeep);
        assert!(!state.has_live_rebound(alice, rebound_card));
        assert!(state.exile_designation(rebound_card).is_some());

        state.scheduler.turn.number = 3;
        state.scheduler.turn.active = alice;
        state.scheduler.turn.step = Step::Upkeep;
        state.player_mut(alice).unwrap().turns_begun = 2;
        assert!(state.has_live_rebound(alice, rebound_card));
        state.expire_play_permissions_after_upkeep(alice, 2);
        assert!(state.exile_designation(rebound_card).is_none());

        // Graveyard cast designations cover all 6 graveyard-origin families.
        let gy_card = |state: &mut State| {
            state
                .insert_card(
                    FixtureCard {
                        definition: "fixture-definition".into(),
                        owner: alice,
                        controller: alice,
                        zone: Zone::Graveyard,
                        tapped: false,
                        commander: false,
                    },
                    ObjectKind::Card,
                )
                .unwrap()
        };
        let c_escape = gy_card(&mut state);
        let c_flashback = gy_card(&mut state);
        let c_retrace = gy_card(&mut state);
        let c_jump = gy_card(&mut state);
        let c_aftermath = gy_card(&mut state);
        let c_mayhem = gy_card(&mut state);

        for (card, kind) in [
            (c_escape, GraveyardCastKind::Escape),
            (c_flashback, GraveyardCastKind::Flashback),
            (c_retrace, GraveyardCastKind::Retrace),
            (c_jump, GraveyardCastKind::JumpStart),
            (c_aftermath, GraveyardCastKind::Aftermath),
            (c_mayhem, GraveyardCastKind::Mayhem),
        ] {
            let d = state
                .mark_graveyard_cast_designation(alice, card, kind)
                .unwrap();
            let json = serde_json::to_string(&d).unwrap();
            let round: GraveyardCastDesignation = serde_json::from_str(&json).unwrap();
            assert_eq!(round, d);
        }

        assert!(GraveyardCastKind::Flashback.exiles_on_stack_departure());
        assert!(GraveyardCastKind::JumpStart.exiles_on_stack_departure());
        assert!(GraveyardCastKind::Aftermath.exiles_on_stack_departure());
        assert!(!GraveyardCastKind::Escape.exiles_on_stack_departure());
        assert!(GraveyardCastKind::Escape.requires_graveyard_exile_cost());
        assert!(GraveyardCastKind::Retrace.requires_land_discard());
        assert!(GraveyardCastKind::Retrace.requires_discard_additional_cost());
        assert!(GraveyardCastKind::JumpStart.requires_discard_additional_cost());
        assert!(GraveyardCastKind::Mayhem.requires_discard_this_turn());
        assert!(GraveyardCastKind::Mayhem.expires_at_cleanup());

        assert!(state.has_live_escape(alice, c_escape));
        assert!(state.has_live_flashback(alice, c_flashback));
        assert!(state.has_live_retrace(alice, c_retrace));
        assert!(state.has_live_jump_start(alice, c_jump));
        assert!(state.has_live_aftermath(alice, c_aftermath));
        assert!(state.has_live_mayhem(alice, c_mayhem));
        state.validate_play_permissions().unwrap();

        // Cleanup expires Mayhem while keeping non-Mayhem graveyard permissions.
        state.expire_play_permissions_at_cleanup(alice, 2);
        assert!(state.graveyard_cast_designation(c_mayhem).is_none());
        assert!(state.has_live_escape(alice, c_escape));
        assert!(state.has_live_flashback(alice, c_flashback));

        // Moving out of graveyard clears designation cleanly.
        let moved = state.move_object(c_flashback, Zone::Stack, Some(alice)).unwrap();
        assert_ne!(moved, c_flashback);
        assert!(state.graveyard_cast_designation(c_flashback).is_none());
        state.validate_play_permissions().unwrap();

        state.forget_player_play_permissions(alice);
        assert!(state.play_permissions.graveyard_designations.is_empty());
        state.validate_play_permissions().unwrap();
    }

    #[test]
    fn resolution_graveyard_cast_lifecycle_exile_and_lock() {
        let mut state = super::super::tests::match_state(304, 2);
        let alice = SeatId(0);
        let bob = SeatId(1);
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = alice;
        state.scheduler.turn.step = Step::PrecombatMain;
        let opp_card = state
            .insert_card(
                FixtureCard {
                    definition: "fixture-definition".into(),
                    owner: bob,
                    controller: bob,
                    zone: Zone::Graveyard,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap();
        state
            .grant_resolution_graveyard_cast(alice, opp_card, true, false, true, true, false)
            .unwrap();
        assert!(state.resolution_graveyard_cast(alice, opp_card).is_some());
        assert!(!state.has_spell_cast_lock_this_turn(alice));
        let consumed = state
            .consume_resolution_graveyard_cast(alice, opp_card, opp_card.id)
            .unwrap();
        assert!(consumed.exile_on_stack_departure);
        assert!(state.has_spell_cast_lock_this_turn(alice));
        assert!(state.clear_stack_exile_on_departure(opp_card.id));
        assert!(!state.clear_stack_exile_on_departure(opp_card.id));
        state.expire_play_permissions_at_cleanup(alice, 1);
        assert!(!state.has_spell_cast_lock_this_turn(alice));
    }
}
