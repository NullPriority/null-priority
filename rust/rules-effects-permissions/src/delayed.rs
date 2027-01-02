#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::delayed::{DelayedTriggerId, DelayClock, DelayRepetition, DelayStatus, Registration, DelayedTrigger};

use np_card_program::artifacts::instruction::{NextCastSpellScope, TokenCleanup};
use crate::host::EffectsPermissionsHost;
use np_rules_state_data::artifacts::Catalog;
use crate::event_reads as events;
use np_rules_state_data::events::{ EventError, EventId, EventKind, TriggerSpec};
use np_rules_state_data::scheduler::{ SchedulerEvent, Step};
use np_rules_state_data::state::{ExileDesignationKind, ObjectKind, ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

pub mod arrival_watch;
pub use arrival_watch::{prepare_arrival_cut, proves_arrival_firing};


/// A waiting ability has a stable reference independent of each fired occurrence.
#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd, Serialize, Deserialize)]
#[serde(transparent)]
pub struct DelayedTriggerRef(DelayedTriggerId);


pub trait DelayClockExt: Sized {
    fn from_step(turn: u64, active: SeatId, step: Step) -> Option<Self>;
    fn first_turn(self) -> u64;
    fn is_due(self, boundary: Self) -> bool;
}

impl DelayClockExt for DelayClock {
    fn from_step(turn: u64, active: SeatId, step: Step) -> Option<Self> {
        match step {
            Step::Upkeep => Some(Self::Upkeep { turn, active }),
            Step::BeginningCombat => Some(Self::BeginningCombat { turn }),
            Step::EndCombat => Some(Self::EndOfCombat { turn }),
            Step::End => Some(Self::EndStep { turn }),
            _ => None,
        }
    }
    fn first_turn(self) -> u64 {
        match self {
            Self::EndStep { turn }
            | Self::EndOfCombat { turn }
            | Self::BeginningCombat { turn }
            | Self::Upkeep { turn, .. }
            | Self::AnyUpkeep { turn }
            | Self::SameTurnAttack { turn, .. }
            | Self::SameTurnSpellCast { turn, .. }
            | Self::SameTurnCreatureOrEnchantmentEntry { turn, .. } => turn,
        }
    }
    fn is_due(self, boundary: Self) -> bool {
        match (self, boundary) {
            (Self::SameTurnAttack { turn, attacker },
                Self::SameTurnAttack { turn: actual, attacker: active }) => turn == actual && attacker == active,
            (Self::EndStep { turn }, Self::EndStep { turn: actual }) => actual >= turn,
            (Self::EndOfCombat { turn }, Self::EndOfCombat { turn: actual }) => actual >= turn,
            (Self::BeginningCombat { turn }, Self::BeginningCombat { turn: actual }) => actual >= turn,
            (
                Self::Upkeep { turn, active },
                Self::Upkeep {
                    turn: actual,
                    active: actual_active,
                },
            ) => active == actual_active && actual >= turn,
            (Self::AnyUpkeep { turn }, Self::Upkeep { turn: actual, .. }) => actual >= turn,
            _ => false,
        }
    }
}

/// Step boundary for delayed cleanup and keyword schedules, including combat
/// endings that are outside the legacy `DelayClock` wire enum.
#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd, Serialize, Deserialize)]
#[serde(tag = "boundary", rename_all = "snake_case", deny_unknown_fields)]
pub enum CleanupBoundary {
    EndStep { turn: u64 },
    EndOfCombat { turn: u64 },
    NextOwnUpkeep { turn: u64, active: SeatId },
}

impl CleanupBoundary {
    pub(crate) fn from_step(turn: u64, active: SeatId, step: Step) -> Option<Self> {
        match step {
            Step::End => Some(Self::EndStep { turn }),
            Step::EndCombat => Some(Self::EndOfCombat { turn }),
            Step::Upkeep => Some(Self::NextOwnUpkeep { turn, active }),
            _ => None,
        }
    }

    pub(crate) const fn from_token_cleanup(cleanup: TokenCleanup, turn: u64) -> Self {
        match cleanup {
            TokenCleanup::SacrificeAtEndStep | TokenCleanup::SacrificeCreatedGroupAtEndStep | TokenCleanup::ExileAtEndStep => {
                Self::EndStep { turn }
            }
            TokenCleanup::SacrificeAtEndOfCombat | TokenCleanup::ExileAtEndOfCombat => {
                Self::EndOfCombat { turn }
            }
        }
    }

    pub(crate) const fn turn(self) -> u64 {
        match self {
            Self::EndStep { turn }
            | Self::EndOfCombat { turn }
            | Self::NextOwnUpkeep { turn, .. } => turn,
        }
    }

    pub(crate) fn is_due(self, boundary: Self) -> bool {
        match (self, boundary) {
            (Self::EndStep { turn }, Self::EndStep { turn: actual }) => actual >= turn,
            (Self::EndOfCombat { turn }, Self::EndOfCombat { turn: actual }) => actual >= turn,
            (
                Self::NextOwnUpkeep { turn, active },
                Self::NextOwnUpkeep {
                    turn: actual,
                    active: actual_active,
                },
            ) => active == actual_active && actual >= turn,
            _ => false,
        }
    }

    /// Map boundaries representable in the current `DelayClock` wire enum.
    pub(crate) const fn as_delay_clock(self) -> Option<DelayClock> {
        match self {
            Self::EndStep { turn } => Some(DelayClock::EndStep { turn }),
            Self::EndOfCombat { turn } => Some(DelayClock::EndOfCombat { turn }),
            Self::NextOwnUpkeep { turn, active } => Some(DelayClock::Upkeep { turn, active }),
        }
    }
}

/// Closed delayed cleanup / keyword action scheduled for a future step boundary.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum DelayedCleanupKind {
    TokenSacrificeAtEndStep,
    TokenExileAtEndStep,
    TokenSacrificeAtEndOfCombat,
    TokenExileAtEndOfCombat,
    WarpExileAtEndStep,
    DashReturnToHandAtEndStep,
    BlitzSacrificeAtEndStep,
    ReboundCastNextUpkeep,
}

pub trait DelayedCleanupKindExt: Sized {
    fn from_token_cleanup(cleanup: TokenCleanup) -> Self;
    fn origin_zone(self) -> Zone;
    fn destination(self) -> Zone;
    fn boundary_for_turn(self, turn: u64, active: SeatId) -> Result<CleanupBoundary, EventError>;
    fn is_end_of_combat(self) -> bool;
    fn is_upkeep(self) -> bool;
    fn is_sacrifice(self) -> bool;
    fn grants_rebound_cast(self) -> bool;
    fn grants_warp_exile(self) -> bool;
    fn grants_blitz_draw_on_departure(self) -> bool;
}

impl DelayedCleanupKindExt for DelayedCleanupKind {
    fn from_token_cleanup(cleanup: TokenCleanup) -> Self {
        match cleanup {
            TokenCleanup::SacrificeAtEndStep | TokenCleanup::SacrificeCreatedGroupAtEndStep => Self::TokenSacrificeAtEndStep,
            TokenCleanup::ExileAtEndStep => Self::TokenExileAtEndStep,
            TokenCleanup::SacrificeAtEndOfCombat => Self::TokenSacrificeAtEndOfCombat,
            TokenCleanup::ExileAtEndOfCombat => Self::TokenExileAtEndOfCombat,
        }
    }
    fn origin_zone(self) -> Zone {
        match self {
            Self::ReboundCastNextUpkeep => Zone::Exile,
            Self::TokenSacrificeAtEndStep
            | Self::TokenExileAtEndStep
            | Self::TokenSacrificeAtEndOfCombat
            | Self::TokenExileAtEndOfCombat
            | Self::WarpExileAtEndStep
            | Self::DashReturnToHandAtEndStep
            | Self::BlitzSacrificeAtEndStep => Zone::Battlefield,
        }
    }
    fn destination(self) -> Zone {
        match self {
            Self::TokenSacrificeAtEndStep
            | Self::TokenSacrificeAtEndOfCombat
            | Self::BlitzSacrificeAtEndStep => Zone::Graveyard,
            Self::TokenExileAtEndStep
            | Self::TokenExileAtEndOfCombat
            | Self::WarpExileAtEndStep
            | Self::ReboundCastNextUpkeep => Zone::Exile,
            Self::DashReturnToHandAtEndStep => Zone::Hand,
        }
    }
    fn boundary_for_turn(self, turn: u64, active: SeatId) -> Result<CleanupBoundary, EventError> {
        if turn == 0 {
            return Err(EventError::Invalid(
                "delayed cleanup requires an active turn sequence",
            ));
        }
        Ok(match self {
            Self::TokenSacrificeAtEndOfCombat | Self::TokenExileAtEndOfCombat => {
                CleanupBoundary::EndOfCombat { turn }
            }
            Self::TokenSacrificeAtEndStep
            | Self::TokenExileAtEndStep
            | Self::WarpExileAtEndStep
            | Self::DashReturnToHandAtEndStep
            | Self::BlitzSacrificeAtEndStep => CleanupBoundary::EndStep { turn },
            Self::ReboundCastNextUpkeep => {
                let next_turn = turn
                    .checked_add(1)
                    .ok_or(EventError::Invalid("rebound upkeep turn overflow"))?;
                CleanupBoundary::NextOwnUpkeep {
                    turn: next_turn,
                    active,
                }
            }
        })
    }
    fn is_end_of_combat(self) -> bool {
        matches!(
            self,
            Self::TokenSacrificeAtEndOfCombat | Self::TokenExileAtEndOfCombat
        )
    }
    fn is_upkeep(self) -> bool {
        matches!(self, Self::ReboundCastNextUpkeep)
    }
    fn is_sacrifice(self) -> bool {
        matches!(
            self,
            Self::TokenSacrificeAtEndStep
                | Self::TokenSacrificeAtEndOfCombat
                | Self::BlitzSacrificeAtEndStep
        )
    }
    fn grants_rebound_cast(self) -> bool {
        matches!(self, Self::ReboundCastNextUpkeep)
    }
    fn grants_warp_exile(self) -> bool {
        matches!(self, Self::WarpExileAtEndStep)
    }
    fn grants_blitz_draw_on_departure(self) -> bool {
        matches!(self, Self::BlitzSacrificeAtEndStep)
    }
}

/// Authenticated record of a scheduled delayed cleanup or keyword action.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScheduledCleanup {
    pub kind: DelayedCleanupKind,
    pub boundary: CleanupBoundary,
    pub controller: SeatId,
    pub objects: Vec<ObjectRef>,
    pub cause: EventId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub scheduled_trigger: Option<DelayedTriggerId>,
}

impl ScheduledCleanup {
    pub(crate) fn validate(&self, state: &State) -> Result<(), EventError> {
        if self.cause.0 == 0 || crate::event_reads::event_at(state, self.cause).is_none() {
            return Err(EventError::Invalid(
                "scheduled cleanup lacks a committed cause event",
            ));
        }
        if self.boundary.turn() == 0 || self.objects.is_empty() {
            return Err(EventError::Invalid(
                "scheduled cleanup requires a valid turn and at least one object",
            ));
        }
        state.player(self.controller)?;
        let unique: BTreeSet<_> = self.objects.iter().copied().collect();
        if unique.len() != self.objects.len() {
            return Err(EventError::Invalid(
                "scheduled cleanup repeats an exact object occurrence",
            ));
        }
        match (self.kind.is_end_of_combat(), self.boundary) {
            (true, CleanupBoundary::EndOfCombat { .. }) => {}
            (false, CleanupBoundary::NextOwnUpkeep { active, .. })
                if self.kind.is_upkeep() && active == self.controller => {}
            (false, CleanupBoundary::EndStep { .. })
                if !self.kind.is_end_of_combat() && !self.kind.is_upkeep() => {}
            _ => {
                return Err(EventError::Invalid(
                    "scheduled cleanup boundary disagrees with its kind",
                ));
            }
        }
        if self.scheduled_trigger.is_some() && self.boundary.as_delay_clock().is_none() {
            return Err(EventError::Invalid(
                "end-of-combat cleanup cannot claim a legacy DelayClock trigger id",
            ));
        }
        Ok(())
    }

    pub(crate) fn live_objects(&self, state: &State) -> Vec<ObjectRef> {
        let origin = self.kind.origin_zone();
        self.objects
            .iter()
            .copied()
            .filter(|&object| {
                state.object(object).is_ok_and(|card| {
                    card.zone == origin
                        && !card.phased_out
                        && (!self.kind.grants_rebound_cast()
                            || (!card.face_down && card.owner == self.controller))
                })
            })
            .collect()
    }
}

fn validate_cleanup_objects(
    state: &State,
    controller: SeatId,
    objects: &[ObjectRef],
    origin: Zone,
    require_owner: bool,
    require_face_up: bool,
) -> Result<(), EventError> {
    if !state.player(controller)?.in_game {
        return Err(EventError::Invalid(
            "delayed cleanup controller is out of the game",
        ));
    }
    if objects.is_empty() {
        return Err(EventError::Invalid(
            "delayed cleanup requires at least one exact object",
        ));
    }
    let mut seen = BTreeSet::new();
    for &object in objects {
        if !seen.insert(object) {
            return Err(EventError::Invalid(
                "delayed cleanup repeats an exact object occurrence",
            ));
        }
        let card = state.object(object)?;
        if card.zone != origin || card.phased_out {
            return Err(EventError::Invalid(
                "delayed cleanup object is not live in its required zone",
            ));
        }
        if require_owner && card.owner != controller {
            return Err(EventError::Invalid(
                "delayed keyword schedule requires the card owner",
            ));
        }
        if require_face_up && card.face_down {
            return Err(EventError::Invalid(
                "delayed keyword schedule requires a face-up object",
            ));
        }
    }
    Ok(())
}

fn maybe_schedule_delay_trigger(
    host: &dyn EffectsPermissionsHost,
    state: &mut State,
    catalog: &Catalog,
    boundary: CleanupBoundary,
    spec: Option<TriggerSpec>,
    cause: EventId,
    objects: &[ObjectRef],
) -> Result<Option<DelayedTriggerId>, EventError> {
    let Some(spec) = spec else {
        return Ok(None);
    };
    let Some(clock) = boundary.as_delay_clock() else {
        return Err(EventError::Unsupported(
            "end-of-combat delayed trigger spec requires a DelayClock::EndOfCombat boundary",
        ));
    };
    let id = host.schedule_registered_trigger(
        state,
        catalog,
        clock,
        spec,
        cause,
        DelayRepetition::Once,
        if crate::event_reads::has_event_time(state) {
            Some(boundary.turn())
        } else {
            None
        },
        objects.to_vec(),
    )?;
    Ok(Some(id))
}

/// Schedule any closed delayed cleanup/keyword kind on its authentic boundary.
pub fn schedule_cleanup_for_kind(
    host: &dyn EffectsPermissionsHost,
    state: &mut State,
    catalog: &Catalog,
    controller: SeatId,
    objects: &[ObjectRef],
    kind: DelayedCleanupKind,
    cause: EventId,
    spec: Option<TriggerSpec>,
) -> Result<ScheduledCleanup, EventError> {
    if cause.0 == 0 || crate::event_reads::event_at(state, cause).is_none() {
        return Err(EventError::Invalid(
            "delayed cleanup lacks its committed cause event",
        ));
    }
    let require_owner = kind.grants_rebound_cast();
    let require_face_up = kind.grants_rebound_cast();
    validate_cleanup_objects(
        state,
        controller,
        objects,
        kind.origin_zone(),
        require_owner,
        require_face_up,
    )?;
    let boundary = kind.boundary_for_turn(state.turn_sequence(), controller)?;
    let scheduled_trigger =
        maybe_schedule_delay_trigger(host, state, catalog, boundary, spec, cause, objects)?;
    let record = ScheduledCleanup {
        kind,
        boundary,
        controller,
        objects: objects.to_vec(),
        cause,
        scheduled_trigger,
    };
    record.validate(state)?;
    Ok(record)
}

pub fn valid_created_token_group(state: &State, spec: &TriggerSpec, cause: EventId, objects: &[ObjectRef]) -> bool {
    let Some(row) = crate::event_reads::event_at(state, cause) else { return false; };
    let EventKind::Scheduler(SchedulerEvent::CreatedTokenGroupCleanup { announcement }) = row.kind else { return false; };
    let Some(creation) = row.cause.and_then(|id| crate::event_reads::event_at(state, id)) else { return false; };
    let Some(parent) = crate::event_reads::event_at(state, announcement) else { return false; };
    !objects.is_empty() && announcement < creation.id && creation.id < cause
        && matches!(&creation.kind, EventKind::TokensCreated { creator, objects: arrived, .. }
            if *creator == spec.controller && arrived == objects)
        && matches!(&parent.kind, EventKind::Scheduler(SchedulerEvent::StackAdded {
            controller, disclosure: Some(disclosure), ..
        }) if *controller == spec.controller && Some(disclosure.source) == spec.source
            && disclosure.program.card == spec.card
            && disclosure.program.ability.as_ref().is_some_and(|id| spec.ability == format!("{id}:delayed:0")))
}

/// Schedule delayed end-step or end-of-combat cleanup for created tokens
/// (`CreateToken`, `CreateTokenAmount`, `CreateTokenCopy`).
pub fn schedule_token_cleanup(
    host: &dyn EffectsPermissionsHost,
    state: &mut State,
    catalog: &Catalog,
    controller: SeatId,
    objects: &[ObjectRef],
    cleanup: TokenCleanup,
    cause: EventId,
    spec: Option<TriggerSpec>,
) -> Result<ScheduledCleanup, EventError> {
    if cleanup == TokenCleanup::SacrificeCreatedGroupAtEndStep {
        let spec = spec.ok_or(EventError::Invalid("token group cleanup requires its trigger"))?;
        if spec.controller != controller || !valid_created_token_group(state, &spec, cause, objects) {
            return Err(EventError::Invalid("token group cleanup lost its exact creation"));
        }
        validate_cleanup_objects(state, controller, objects, Zone::Battlefield, true, true)?;
        let turn = state.turn_sequence();
        let id = host.schedule_registered_trigger(
            state, catalog, DelayClock::EndStep { turn }, spec, cause,
            DelayRepetition::Once, None, objects.to_vec(),
        )?;
        return Ok(ScheduledCleanup {
            kind: DelayedCleanupKind::TokenSacrificeAtEndStep, boundary: CleanupBoundary::EndStep { turn },
            controller, objects: objects.to_vec(), cause, scheduled_trigger: Some(id),
        });
    }
    schedule_cleanup_for_kind(
        host,
        state,
        catalog,
        controller,
        objects,
        DelayedCleanupKind::from_token_cleanup(cleanup),
        cause,
        spec,
    )
}

/// Schedule delayed end-step exile for a permanent cast via Warp.
pub fn schedule_warp_exile(
    host: &dyn EffectsPermissionsHost,
    state: &mut State,
    catalog: &Catalog,
    controller: SeatId,
    permanent: ObjectRef,
    cause: EventId,
    spec: Option<TriggerSpec>,
) -> Result<ScheduledCleanup, EventError> {
    schedule_cleanup_for_kind(
        host,
        state,
        catalog,
        controller,
        &[permanent],
        DelayedCleanupKind::WarpExileAtEndStep,
        cause,
        spec,
    )
}

/// Schedule delayed end-step return-to-hand for a permanent cast via Dash (CR 702.109a).
pub fn schedule_dash_return(
    host: &dyn EffectsPermissionsHost,
    state: &mut State,
    catalog: &Catalog,
    controller: SeatId,
    permanent: ObjectRef,
    cause: EventId,
    spec: Option<TriggerSpec>,
) -> Result<ScheduledCleanup, EventError> {
    schedule_cleanup_for_kind(
        host,
        state,
        catalog,
        controller,
        &[permanent],
        DelayedCleanupKind::DashReturnToHandAtEndStep,
        cause,
        spec,
    )
}

/// Schedule delayed end-step sacrifice for a permanent cast via Blitz (CR 702.152a).
pub fn schedule_blitz_sacrifice(
    host: &dyn EffectsPermissionsHost,
    state: &mut State,
    catalog: &Catalog,
    controller: SeatId,
    permanent: ObjectRef,
    cause: EventId,
    spec: Option<TriggerSpec>,
) -> Result<ScheduledCleanup, EventError> {
    schedule_cleanup_for_kind(
        host,
        state,
        catalog,
        controller,
        &[permanent],
        DelayedCleanupKind::BlitzSacrificeAtEndStep,
        cause,
        spec,
    )
}

/// Schedule the next-own-upkeep cast opportunity for a card exiled by Rebound (CR 702.88a).
pub fn schedule_rebound_upkeep(
    host: &dyn EffectsPermissionsHost,
    state: &mut State,
    catalog: &Catalog,
    controller: SeatId,
    exiled_spell: ObjectRef,
    cause: EventId,
    spec: Option<TriggerSpec>,
) -> Result<ScheduledCleanup, EventError> {
    schedule_cleanup_for_kind(
        host,
        state,
        catalog,
        controller,
        &[exiled_spell],
        DelayedCleanupKind::ReboundCastNextUpkeep,
        cause,
        spec,
    )
}

/// Execute a due `ScheduledCleanup` through the ordinary event zone-change owner.
/// For `ReboundCastNextUpkeep`, returns the live face-up exiled spell references
/// eligible to be cast without forcing a zone move.
pub fn execute_scheduled_cleanup(
    host: &dyn EffectsPermissionsHost,
    state: &mut State,
    catalog: &Catalog,
    cleanup: &ScheduledCleanup,
) -> Result<Vec<ObjectRef>, EventError> {
    cleanup.validate(state)?;
    let live = cleanup.live_objects(state);
    if live.is_empty() {
        return Ok(Vec::new());
    }
    if cleanup.kind.grants_rebound_cast() {
        return Ok(live);
    }
    let destination = cleanup.kind.destination();
    let proposals = live
        .iter()
        .map(|&object| np_rules_state_data::events::ZoneProposal::for_object(state, object, destination, None))
        .collect::<Result<Vec<_>, _>>()?;
    let options = np_rules_state_data::events::ZoneOptions {
        cause: Some(cleanup.cause),
        ..np_rules_state_data::events::ZoneOptions::default()
    };
    let arrivals = host
        .commit_zone_change_proposals(state, catalog, proposals, options)
        .map_err(|_| EventError::Unsupported("delayed cleanup zone change failed"))?;
    let mut moved = Vec::with_capacity(arrivals.len());
    for arrival in arrivals {
        if cleanup.kind.grants_warp_exile() && arrival.destination == Zone::Exile {
            let mark = state.object(arrival.object).ok().and_then(|card| {
                (card.kind == ObjectKind::Card
                    && !card.face_down
                    && !state.play_permissions.exile_designations.contains_key(&arrival.object.id)
                    && state.player(card.owner).is_ok_and(|player| player.in_game))
                .then_some(card.owner)
            });
            if let Some(actor) = mark {
                let issued_own_turn = state.player(actor).map(|p| p.turns_begun).unwrap_or(0);
                let issued_turn = state.turn_sequence();
                state.play_permissions.exile_designations.insert(
                    arrival.object.id,
                    np_rules_state_data::state::ExileDesignation {
                        action_event: None,
                        actor,
                        object: arrival.object,
                        kind: ExileDesignationKind::Warp,
                        issued_own_turn,
                        issued_turn,
                    },
                );
            }
        }
        moved.push(arrival.object);
    }
    Ok(moved)
}


/// Closed registration data for a catalog-bound delayed ability.
pub struct DelayedRegistration {
    pub repetition: DelayRepetition,
    /// Inclusive: the current turn may fire before its cleanup boundary.
    pub expires_turn: Option<u64>,
    pub referred: Vec<ObjectRef>,
}


pub trait RegistrationExt: Sized {
    fn is_valid_boundary(&self, id: EventId, last_event: EventId) -> bool;
    fn anchors_boundary(&self, boundary: EventId) -> bool;
    fn is_expired(&self, actual: ActualBoundary) -> bool;
}

impl RegistrationExt for Registration {
    fn is_valid_boundary(&self, id: EventId, last_event: EventId) -> bool {
        id > self.created_after && id <= last_event
    }
    fn anchors_boundary(&self, boundary: EventId) -> bool {
        if boundary <= self.created_after {
            return false;
        }
        match self.repetition {
            DelayRepetition::Once => {
                self.status == DelayStatus::Fired { boundary }
                    && self.last_fired == Some(boundary)
            }
            DelayRepetition::EachBoundary => {
                self.last_fired.is_some_and(|latest| boundary <= latest)
                    && match self.status {
                        DelayStatus::Waiting => true,
                        DelayStatus::Expired { boundary: exp } => boundary < exp,
                        DelayStatus::Fired { .. } => false,
                    }
            }
        }
    }
    fn is_expired(&self, actual: ActualBoundary) -> bool {
        self.expiration.is_some_and(|expires| {
            actual.turn > expires || actual.cleanup && actual.turn == expires
        })
    }
}


pub trait DelayedTriggerExt: Sized {
    fn exact_linked_boundary_registration(&self, next_combat: bool) -> bool;
    fn matches_active_step(&self, state: &State, event: EventId) -> bool;
    fn granted_turn_can_no_longer_end(&self, state: &State, boundary: EventId) -> bool;
    fn exact_reanimation_registration(&self) -> bool;
    fn valid_reanimation_cut(&self, state: &State) -> bool;
    fn repeats(&self) -> bool;
    fn legacy(
        id: DelayedTriggerId,
        clock: DelayClock,
        spec: TriggerSpec,
        cause: EventId,
    ) -> Self;
    fn registered(
        state: &State,
        id: DelayedTriggerId,
        clock: DelayClock,
        spec: TriggerSpec,
        cause: EventId,
        registration: DelayedRegistration,
        committed_source_history: bool,
    ) -> Result<Self, EventError>;
    fn reference(&self) -> DelayedTriggerRef;
    fn awaits_attack(&self) -> bool;
    fn is_registered(&self) -> bool;
    fn referred(&self) -> &[ObjectRef];
    fn validate_receipt(&self, last_event: EventId) -> Result<(), EventError>;
    fn proves_firing(
        &self,
        state: &State,
        boundary: EventId,
        clock: DelayClock,
    ) -> bool;
    fn proves_spell_cast_firing(
        &self,
        state: &State,
        boundary: EventId,
        clock: DelayClock,
        referred: &[ObjectRef],
    ) -> bool;
}

impl DelayedTriggerExt for DelayedTrigger {
    fn exact_linked_boundary_registration(&self, next_combat: bool) -> bool {
        self.registration.as_ref().is_some_and(|r| {
            r.repetition == DelayRepetition::Once && r.expiration.is_none() && r.referred.is_empty()
                && self.clock == if next_combat {
                    DelayClock::BeginningCombat { turn: r.created_turn }
                } else {
                    DelayClock::EndStep { turn: r.created_turn }
                }
        })
    }
    fn matches_active_step(&self, state: &State, event: EventId) -> bool {
        if matches!(crate::event_reads::event_at(state, self.cause).map(|row| &row.kind),
            Some(EventKind::Scheduler(SchedulerEvent::ExtraTurnScheduled { .. })))
        {
            let Some(time) = crate::event_reads::event_time(state, event) else { return false; };
            return time.step == Step::End && time.active_player == Some(self.spec.controller)
                && crate::event_reads::journal(state).iter().rev().find(|row| row.id < event
                    && matches!(row.kind, EventKind::Scheduler(SchedulerEvent::TurnEntryBegan { .. })))
                    .is_some_and(|row| matches!(&row.kind,
                        EventKind::Scheduler(SchedulerEvent::TurnEntryBegan { entry, number })
                        if *number == time.turn_sequence && entry.grant_event == Some(self.cause)
                            && entry.player == self.spec.controller));
        }
        let controllers_next = crate::event_reads::event_at(state, self.cause).is_some_and(|row| matches!(
            row.kind, EventKind::Scheduler(SchedulerEvent::ReanimationDepartureRegistered {
                controllers_next: true, ..
            })
        ));
        !controllers_next || crate::event_reads::event_time(state, event)
            .is_some_and(|stamp| stamp.active_player == Some(self.spec.controller))
    }
    fn granted_turn_can_no_longer_end(&self, state: &State, boundary: EventId) -> bool {
        if !matches!(crate::event_reads::event_at(state, self.cause).map(|row| &row.kind),
            Some(EventKind::Scheduler(SchedulerEvent::ExtraTurnScheduled { .. })))
        {
            return false;
        }
        let Some(time) = crate::event_reads::event_time(state, boundary) else { return false; };
        crate::event_reads::events_after(state, self.cause).iter().take_while(|row| row.id < boundary).any(|row| {
            match &row.kind {
                EventKind::Scheduler(SchedulerEvent::TurnSkipped { entry, .. }
                    | SchedulerEvent::ExtraTurnDeparted { entry }) => entry.grant_event == Some(self.cause),
                EventKind::Scheduler(SchedulerEvent::TurnEntryBegan { entry, number }) =>
                    entry.grant_event == Some(self.cause) && *number < time.turn_sequence,
                _ => false,
            }
        })
    }
    fn exact_reanimation_registration(&self) -> bool {
        self.registration.as_ref().is_some_and(|r|
            r.created_turn == self.clock.first_turn() && r.created_after == self.cause
            && r.repetition == DelayRepetition::Once && r.expiration.is_none() && r.referred.len() == 1)
            && !self.requires_live_source
    }
    fn valid_reanimation_cut(&self, state: &State) -> bool {
        let Some(registration) = &self.registration else { return false; };
        let first = crate::event_reads::events_after(state, registration.created_after).iter()
            .find(|row| matches!(row.kind, EventKind::Scheduler(SchedulerEvent::StepBegan { step: Step::End, .. }))
                && self.matches_active_step(state, row.id)
                && crate::event_reads::event_time(state, row.id).is_some_and(|stamp| stamp.turn_sequence >= self.clock.first_turn()));
        match registration.status {
            DelayStatus::Waiting => first.is_none(),
            DelayStatus::Fired { boundary } => first.is_some_and(|row| row.id == boundary)
                && crate::event_reads::events_after(state, boundary).iter().any(|row| matches!(row.kind,
                    EventKind::DelayedTriggerFired { trigger, boundary: Some(cut), .. }
                    if trigger == self.id && cut == boundary)),
            DelayStatus::Expired { boundary } => first.is_none_or(|row| row.id >= boundary)
                && crate::event_reads::journal(state).iter().take_while(|row| row.id < boundary).any(|row|
                    matches!(row.kind, EventKind::Scheduler(SchedulerEvent::PlayerEliminated { seat })
                        if seat == self.spec.controller))
                && crate::event_reads::event_at(state, boundary).is_some_and(|row| matches!(row.kind,
                    EventKind::Scheduler(SchedulerEvent::StepBegan { .. }))),
        }
    }
    fn repeats(&self) -> bool {
        self.registration.as_ref().is_some_and(|registration| registration.repetition == DelayRepetition::EachBoundary)
    }
    fn legacy(
        id: DelayedTriggerId,
        clock: DelayClock,
        spec: TriggerSpec,
        cause: EventId,
    ) -> Self {
        Self {
            id,
            clock,
            spec,
            cause,
            requires_live_source: false,
            registration: None,
        }
    }
    fn registered(
        state: &State,
        id: DelayedTriggerId,
        clock: DelayClock,
        spec: TriggerSpec,
        cause: EventId,
        registration: DelayedRegistration,
        committed_source_history: bool,
    ) -> Result<Self, EventError> {
        let created_after =
            crate::event_reads::journal(state)
                .last()
                .map(|event| event.id)
                .ok_or(EventError::Invalid(
                    "delay lacks its committed creation event",
                ))?;
        let created_turn = state.turn_sequence();
        if let Some(source) = spec.source {
            if !committed_source_history && !valid_created_token_group(state, &spec, cause, &registration.referred) {
                let card = state.object(source)?;
                if card.definition != spec.card {
                    return Err(EventError::Invalid("delayed source differs from its registered program"));
                }
            }
        }
        for object in &registration.referred {
            let referred = state.object(*object)?;
            // This registration form publishes its referred identities when
            // the trigger fires. Hidden references need a separate grant.
            if referred.face_down
                || referred.phased_out
                || !matches!(
                    referred.zone,
                    Zone::Battlefield
                        | Zone::Graveyard
                        | Zone::Exile
                        | Zone::Command
                        | Zone::Stack
                )
            {
                return Err(EventError::Unsupported(
                    "this delayed trigger only registers public referred objects",
                ));
            }
        }
        if let DelayClock::Upkeep { active, .. } = clock {
            state.player(active)?;
        }
        if let DelayClock::SameTurnSpellCast { caster, .. } = clock {
            state.player(caster)?;
        }
        let row = Self {
            id,
            clock,
            spec,
            cause,
            requires_live_source: false,
            registration: Some(Registration {
                created_turn,
                created_after,
                expiration: registration.expires_turn,
                repetition: registration.repetition,
                referred: registration.referred,
                status: DelayStatus::Waiting,
                last_fired: None,
            }),
        };
        row.validate_receipt(created_after)?;
        Ok(row)
    }
    fn reference(&self) -> DelayedTriggerRef {
        DelayedTriggerRef(self.id)
    }
    fn awaits_attack(&self) -> bool {
        matches!(self.clock, DelayClock::SameTurnAttack { .. })
            && self.registration.as_ref().is_some_and(|r| r.status == DelayStatus::Waiting)
    }
    fn is_registered(&self) -> bool {
        self.registration.is_some()
    }
    fn referred(&self) -> &[ObjectRef] {
        self.registration
            .as_ref()
            .map_or(&[], |registration| registration.referred.as_slice())
    }
    fn validate_receipt(&self, last_event: EventId) -> Result<(), EventError> {
        if self.id.0 == 0
            || self.spec.card.is_empty()
            || self.spec.ability.is_empty()
            || self.cause.0 == 0
            || self.cause > last_event
        {
            return Err(EventError::Invalid("invalid delayed trigger receipt"));
        }
        if let DelayClock::SameTurnAttack { turn, attacker } = self.clock
            && (self.spec.controller != attacker || self.spec.source.is_some()
                || !self.registration.as_ref().is_some_and(|r|
                    r.created_turn == turn && r.expiration == Some(turn)
                    && r.repetition == DelayRepetition::Once && r.referred.is_empty()))
        {
            return Err(EventError::Invalid("invalid next-attack registration"));
        }
        if let DelayClock::SameTurnCreatureOrEnchantmentEntry { turn, controller } = self.clock
            && (controller != self.spec.controller || self.spec.source.is_some()
                || !self.registration.as_ref().is_some_and(|r| r.created_turn == turn
                    && r.expiration == Some(turn) && r.repetition == DelayRepetition::EachBoundary
                    && r.referred.is_empty()))
        {
            return Err(EventError::Invalid("invalid recurring creature or enchantment entry registration"));
        }
        if let DelayClock::SameTurnSpellCast { turn, caster, scope, maximum_mana_value } = self.clock
            && (matches!(scope, NextCastSpellScope::Creature | NextCastSpellScope::Noncreature)
                || self.registration.as_ref().is_some_and(|r| r.repetition == DelayRepetition::EachBoundary))
            && (caster != self.spec.controller || self.spec.source.is_some() || maximum_mana_value.is_some()
                || !self.registration.as_ref().is_some_and(|registration|
                    registration.created_turn == turn && registration.expiration == Some(turn)
                    && registration.repetition == DelayRepetition::EachBoundary
                    && registration.referred.is_empty()))
        {
            return Err(EventError::Invalid("invalid repeating creature cast delay registration"));
        }
        let Some(registration) = &self.registration else {
            return Ok(());
        };
        if registration.created_turn == 0
            || self.clock.first_turn() < registration.created_turn
            || registration.created_after < self.cause
            || registration.created_after > last_event
            || registration
                .expiration
                .is_some_and(|turn| turn < self.clock.first_turn())
            || registration.referred.iter().collect::<BTreeSet<_>>().len()
                != registration.referred.len()
            || registration
                .last_fired
                .is_some_and(|id| !registration.is_valid_boundary(id, last_event))
        {
            return Err(EventError::Invalid("invalid delayed trigger registration"));
        }
        match registration.status {
            DelayStatus::Waiting => {
                if registration.repetition == DelayRepetition::Once
                    && registration.last_fired.is_some()
                {
                    return Err(EventError::Invalid(
                        "consumed one-shot delay remains active",
                    ));
                }
            }
            DelayStatus::Fired { boundary } => {
                if registration.repetition != DelayRepetition::Once
                    || registration.last_fired != Some(boundary)
                    || !registration.is_valid_boundary(boundary, last_event)
                {
                    return Err(EventError::Invalid("invalid one-shot delay conclusion"));
                }
            }
            DelayStatus::Expired { boundary } => {
                if !registration.is_valid_boundary(boundary, last_event)
                    || registration
                        .last_fired
                        .is_some_and(|prior| prior >= boundary)
                {
                    return Err(EventError::Invalid("invalid delay expiration boundary"));
                }
            }
        }
        Ok(())
    }
    fn proves_firing(
        &self,
        state: &State,
        boundary: EventId,
        clock: DelayClock,
    ) -> bool {
        let Some(registration) = &self.registration else {
            return false;
        };
        if !registration.anchors_boundary(boundary) || !self.clock.is_due(clock)
            || !self.matches_active_step(state, boundary)
        {
            return false;
        }
        let Some(time) = crate::event_reads::event_time(state, boundary) else {
            return false;
        };
        if time.turn_sequence != clock.first_turn()
            || registration
                .expiration
                .is_some_and(|expiration| expiration < time.turn_sequence)
        {
            return false;
        }
        let Some(event) = crate::event_reads::event_at(state, boundary) else {
            return false;
        };
        if let DelayClock::SameTurnAttack { turn, attacker } = clock {
            let is_attack = |row: &np_rules_state_data::events::Event| matches!(&row.kind,
                EventKind::Combat(np_rules_state_data::combat::CombatEvent::AttackersDeclared {
                    player, attackers, declaration: Some(declaration)
                }) if *player == attacker && declaration.active == attacker && !attackers.is_empty()
                    && declaration.members.len() == attackers.len());
            return time.step == Step::DeclareAttackers && time.active_player == Some(attacker)
                && time.turn_sequence == turn && is_attack(event)
                && !crate::event_reads::journal(state).iter().any(|row| row.id > registration.created_after
                    && row.id < boundary && is_attack(row));
        }
        let EventKind::Scheduler(SchedulerEvent::StepBegan { active, step }) = &event.kind else {
            return false;
        };
        // V6 time index must match the exact step occurrence and active seat.
        if time.step != *step || time.active_player != Some(*active) {
            return false;
        }
        if matches!(crate::event_reads::event_at(state, self.cause).map(|row| &row.kind),
            Some(EventKind::Scheduler(SchedulerEvent::CreatedTokenGroupCleanup { .. }
                | SchedulerEvent::ReanimationDepartureRegistered { .. })))
            && crate::event_reads::events_after(state, registration.created_after).iter().take_while(|row| row.id < boundary)
                .any(|row| matches!(row.kind, EventKind::Scheduler(SchedulerEvent::StepBegan { step: Step::End, .. }))
                    && self.matches_active_step(state, row.id))
        {
            return false;
        }
        DelayClock::from_step(time.turn_sequence, *active, *step) == Some(clock)
    }
    fn proves_spell_cast_firing(
        &self,
        state: &State,
        boundary: EventId,
        clock: DelayClock,
        referred: &[ObjectRef],
    ) -> bool {
        let DelayClock::SameTurnSpellCast {
            turn,
            caster,
            scope,
            maximum_mana_value,
        } = clock
        else {
            return false;
        };
        let Some(registration) = &self.registration else {
            return false;
        };
        if self.clock != clock || !registration.anchors_boundary(boundary) {
            return false;
        }
        let Some(time) = crate::event_reads::event_time(state, boundary) else {
            return false;
        };
        if time.turn_sequence != turn
            || registration
                .expiration
                .is_some_and(|expiration| expiration < time.turn_sequence)
        {
            return false;
        }
        let Some(event) = crate::event_reads::event_at(state, boundary) else {
            return false;
        };
        let EventKind::SpellCast {
            seat,
            source,
            facts: Some(facts),
            ..
        } = &event.kind
        else {
            return false;
        };
        let [only] = referred else {
            return false;
        };
        *seat == caster
            && facts.reference == *source
            && *only == *source
            && scope.matches_facts(facts)
            && maximum_mana_value
                .is_none_or(|max_mv| facts.mana_value.is_some_and(|mv| mv <= max_mv))
    }
}

/// A legacy call can drive its legacy rows. Current registered rows require
/// the actual occurrence reached by the scheduler.
#[derive(Clone, Copy)]
pub struct DelayBoundary {
    clock: Option<DelayClock>,
    actual: Option<ActualBoundary>,
}

#[derive(Clone, Copy)]
struct ActualBoundary {
    event: EventId,
    turn: u64,
    cleanup: bool,
}

impl DelayBoundary {
    pub fn legacy(clock: DelayClock) -> Self {
        Self {
            clock: Some(clock),
            actual: None,
        }
    }

    pub fn attack(state: &State, event: EventId) -> Result<Self, EventError> {
        let turn = &state.scheduler.turn;
        let Some(EventKind::Combat(np_rules_state_data::combat::CombatEvent::AttackersDeclared {
            player, attackers, declaration: Some(declaration),
        })) = crate::event_reads::event_at(state, event).map(|row| &row.kind) else {
            return Err(EventError::Invalid("next attack requires a committed declaration"));
        };
        if attackers.is_empty() || attackers.len() != declaration.members.len()
            || *player != turn.active || declaration.active != *player || turn.step != Step::DeclareAttackers
            || !crate::event_reads::event_time(state, event).is_some_and(|time|
                time.turn_sequence == turn.number && time.step == turn.step && time.active_player == Some(*player)
                && time.step_occurrence == state.scheduler().step_occurrence)
        {
            return Err(EventError::Invalid("next attack differs from active declaration"));
        }
        Ok(Self {
            clock: Some(DelayClock::SameTurnAttack { turn: turn.number, attacker: *player }),
            actual: Some(ActualBoundary { event, turn: turn.number, cleanup: false }),
        })
    }

    pub fn actual(state: &State, event: EventId) -> Result<Self, EventError> {
        let row = crate::event_reads::event_at(state, event)
            .ok_or(EventError::Invalid("delay boundary has not been committed"))?;
        let EventKind::Scheduler(SchedulerEvent::StepBegan { active, step }) = &row.kind else {
            return Err(EventError::Invalid("delay boundary requires a step event"));
        };
        let turn = &state.scheduler.turn;
        let current = match crate::event_reads::event_time(state, event) {
            Some(time) => {
                time.turn_sequence == turn.number
                    && time.step_occurrence == state.scheduler().step_occurrence
                    && time.step == *step
                    && time.active_player == Some(*active)
            }
            None => crate::event_reads::journal(state)
                .iter()
                .rev()
                .find(|row| {
                    matches!(
                        &row.kind,
                        EventKind::Scheduler(SchedulerEvent::StepBegan { .. })
                    )
                })
                .is_some_and(|current| current.id == event),
        };
        if !current || *active != turn.active || *step != turn.step {
            return Err(EventError::Invalid(
                "delay event is not the current boundary",
            ));
        }
        let clock = DelayClock::from_step(turn.number, *active, *step);
        Ok(Self {
            clock,
            actual: Some(ActualBoundary {
                event,
                turn: turn.number,
                cleanup: *step == Step::Cleanup,
            }),
        })
    }

    pub(crate) fn event(self) -> Option<EventId> {
        self.actual.map(|actual| actual.event)
    }

    pub fn clock(self) -> Option<DelayClock> {
        self.clock
    }
}

pub struct DelayCut {
    pub rows: Vec<DelayedTrigger>,
    pub fired: Vec<DelayedTrigger>,
}

/// Plan a whole registration cut before the Event owner reserves IDs or
/// publishes any layer of derived occurrences.
pub fn prepare_cut(
    state: &State,
    rows: &[DelayedTrigger],
    boundary: DelayBoundary,
) -> Result<DelayCut, EventError> {
    let mut cut = DelayCut {
        rows: Vec::with_capacity(rows.len()),
        fired: Vec::new(),
    };
    for delay in rows {
        let mut updated = delay.clone();
        let due = boundary
            .clock
            .is_some_and(|clock| delay.clock.is_due(clock))
            && boundary.actual.is_none_or(|actual| delay.matches_active_step(state, actual.event));
        let controller_active = state.player(delay.spec.controller)?.in_game;
        let Some(registration) = &mut updated.registration else {
            if due {
                if controller_active {
                    cut.fired.push(updated);
                }
            } else {
                cut.rows.push(updated);
            }
            continue;
        };
        if let Some(actual) = boundary.actual
            && registration.status == DelayStatus::Waiting
            && actual.event > registration.created_after
            && registration
                .last_fired
                .is_none_or(|previous| previous < actual.event)
        {
            let missing_source = due && delay.requires_live_source
                && !delay.spec.source.is_some_and(|source| state.object(source)
                    .is_ok_and(|card| card.zone == np_rules_state_data::state::Zone::Battlefield && !card.phased_out));
            // Priority can recur during cleanup. A duration of "this turn" is
            // still active then, until a later turn actually begins.
            let expiry_boundary = if matches!(delay.clock, DelayClock::SameTurnSpellCast { .. }
                | DelayClock::SameTurnCreatureOrEnchantmentEntry { .. })
                && registration.repetition == DelayRepetition::EachBoundary
            {
                ActualBoundary { cleanup: false, ..actual }
            } else {
                actual
            };
            if missing_source || !controller_active || registration.is_expired(expiry_boundary)
                || delay.granted_turn_can_no_longer_end(state, actual.event)
            {
                registration.status = DelayStatus::Expired {
                    boundary: actual.event,
                };
            } else if due {
                registration.last_fired = Some(actual.event);
                if registration.repetition == DelayRepetition::Once {
                    registration.status = DelayStatus::Fired {
                        boundary: actual.event,
                    };
                }
                cut.fired.push(updated.clone());
            }
        }
        cut.rows.push(updated);
    }
    Ok(cut)
}

/// Plan a cut of waiting `DelayClock::SameTurnSpellCast` watchers against a
/// committed `EventKind::SpellCast` occurrence on `turn`.
pub fn prepare_spell_cast_cut(
    state: &State,
    rows: &[DelayedTrigger],
    cast_event: EventId,
    turn: u64,
    caster: SeatId,
    facts: &np_rules_state_data::layers::CharacteristicFacts,
) -> Result<DelayCut, EventError> {
    let mut cut = DelayCut {
        rows: Vec::with_capacity(rows.len()),
        fired: Vec::new(),
    };
    for delay in rows {
        let mut updated = delay.clone();
        if let DelayClock::SameTurnSpellCast {
            turn: watch_turn,
            caster: watch_caster,
            scope,
            maximum_mana_value,
        } = delay.clock
            && let Some(registration) = &mut updated.registration
            && registration.status == DelayStatus::Waiting
            && cast_event > registration.created_after
            && registration.last_fired.is_none_or(|prior| cast_event > prior)
        {
            let controller_active = state.player(delay.spec.controller)?.in_game;
            if !controller_active || turn > watch_turn {
                registration.status = DelayStatus::Expired {
                    boundary: cast_event,
                };
            } else if turn == watch_turn
                && caster == watch_caster
                && scope.matches_facts(facts)
                && maximum_mana_value
                    .is_none_or(|max_mv| facts.mana_value.is_some_and(|mv| mv <= max_mv))
            {
                registration.last_fired = Some(cast_event);
                if registration.repetition == DelayRepetition::Once {
                    registration.status = DelayStatus::Fired { boundary: cast_event };
                }
                cut.fired.push(updated.clone());
            }
        }
        cut.rows.push(updated);
    }
    Ok(cut)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::ext_prelude::*;
    use super::*;
    use np_rules_state_data::state::ObjectId;

    fn sample_spec() -> TriggerSpec {
        TriggerSpec {
            source: None,
            controller: SeatId(0),
            card: "card-a".into(),
            ability: "card-a:trig".into(),
        }
    }

    fn sample_delay(registration: Registration, clock: DelayClock) -> DelayedTrigger {
        DelayedTrigger {
            id: DelayedTriggerId(1),
            clock,
            spec: sample_spec(),
            cause: EventId(1),
            requires_live_source: false,
            registration: Some(registration),
        }
    }

    #[test]
    fn delay_clock_checks_boundary_turn_and_upkeep_owner() {
        let end = DelayClock::EndStep { turn: 2 };
        assert!(!end.is_due(DelayClock::EndStep { turn: 1 }));
        assert!(end.is_due(DelayClock::EndStep { turn: 2 }));
        assert!(end.is_due(DelayClock::EndStep { turn: 3 }));
        assert!(!end.is_due(DelayClock::Upkeep {
            turn: 2,
            active: SeatId(0),
        }));

        let upkeep = DelayClock::Upkeep {
            turn: 2,
            active: SeatId(1),
        };
        assert!(!upkeep.is_due(DelayClock::Upkeep {
            turn: 2,
            active: SeatId(0),
        }));
        assert!(upkeep.is_due(DelayClock::Upkeep {
            turn: 2,
            active: SeatId(1),
        }));
        assert!(upkeep.is_due(DelayClock::Upkeep {
            turn: 4,
            active: SeatId(1),
        }));
    }

    #[test]
    fn any_upkeep_clock_matches_any_seat_and_serde_round_trips() {
        let any_upkeep = DelayClock::AnyUpkeep { turn: 2 };
        assert_eq!(any_upkeep.first_turn(), 2);
        assert!(!any_upkeep.is_due(DelayClock::Upkeep {
            turn: 1,
            active: SeatId(0),
        }));
        assert!(any_upkeep.is_due(DelayClock::Upkeep {
            turn: 2,
            active: SeatId(0),
        }));
        assert!(any_upkeep.is_due(DelayClock::Upkeep {
            turn: 2,
            active: SeatId(1),
        }));
        assert!(any_upkeep.is_due(DelayClock::Upkeep {
            turn: 3,
            active: SeatId(0),
        }));
        assert!(!any_upkeep.is_due(DelayClock::EndStep { turn: 2 }));

        let json = serde_json::to_string(&any_upkeep).unwrap();
        assert_eq!(json, r#"{"boundary":"any_upkeep","turn":2}"#);
        let decoded: DelayClock = serde_json::from_str(&json).unwrap();
        assert_eq!(decoded, any_upkeep);
    }

    #[test]
    fn end_of_combat_clock_matches_step_and_serde_round_trips() {
        let eoc = DelayClock::EndOfCombat { turn: 3 };
        assert_eq!(eoc.first_turn(), 3);
        assert_eq!(
            DelayClock::from_step(3, SeatId(0), Step::EndCombat),
            Some(eoc)
        );
        assert!(!eoc.is_due(DelayClock::EndOfCombat { turn: 2 }));
        assert!(eoc.is_due(DelayClock::EndOfCombat { turn: 3 }));
        assert!(eoc.is_due(DelayClock::EndOfCombat { turn: 4 }));
        assert!(!eoc.is_due(DelayClock::EndStep { turn: 3 }));
        assert!(!eoc.is_due(DelayClock::Upkeep {
            turn: 3,
            active: SeatId(0),
        }));

        let json = serde_json::to_string(&eoc).unwrap();
        assert_eq!(json, r#"{"boundary":"end_of_combat","turn":3}"#);
        let decoded: DelayClock = serde_json::from_str(&json).unwrap();
        assert_eq!(decoded, eoc);
    }

    #[test]
    fn cleanup_boundaries_map_tokens_warp_dash_blitz_and_rebound() {
        let seat = SeatId(0);
        let eoc = CleanupBoundary::from_token_cleanup(TokenCleanup::ExileAtEndOfCombat, 3);
        assert_eq!(eoc, CleanupBoundary::EndOfCombat { turn: 3 });
        assert_eq!(eoc.as_delay_clock(), Some(DelayClock::EndOfCombat { turn: 3 }));
        assert!(eoc.is_due(CleanupBoundary::EndOfCombat { turn: 3 }));
        assert!(!eoc.is_due(CleanupBoundary::EndStep { turn: 3 }));

        let eos = CleanupBoundary::from_token_cleanup(TokenCleanup::SacrificeAtEndStep, 3);
        assert_eq!(eos.as_delay_clock(), Some(DelayClock::EndStep { turn: 3 }));

        assert_eq!(
            DelayedCleanupKind::WarpExileAtEndStep
                .boundary_for_turn(2, seat)
                .unwrap(),
            CleanupBoundary::EndStep { turn: 2 }
        );
        assert_eq!(
            DelayedCleanupKind::DashReturnToHandAtEndStep
                .boundary_for_turn(2, seat)
                .unwrap(),
            CleanupBoundary::EndStep { turn: 2 }
        );
        assert_eq!(
            DelayedCleanupKind::BlitzSacrificeAtEndStep
                .boundary_for_turn(2, seat)
                .unwrap(),
            CleanupBoundary::EndStep { turn: 2 }
        );
        assert!(DelayedCleanupKind::BlitzSacrificeAtEndStep.grants_blitz_draw_on_departure());
        let rebound = DelayedCleanupKind::ReboundCastNextUpkeep
            .boundary_for_turn(2, seat)
            .unwrap();
        assert_eq!(
            rebound,
            CleanupBoundary::NextOwnUpkeep {
                turn: 3,
                active: seat
            }
        );
        assert_eq!(
            rebound.as_delay_clock(),
            Some(DelayClock::Upkeep {
                turn: 3,
                active: seat
            })
        );
        assert!(
            DelayedCleanupKind::ReboundCastNextUpkeep
                .boundary_for_turn(0, seat)
                .is_err()
        );
    }

    #[test]
    fn registration_anchors_and_expiration_enforce_repetition_contracts() {
        let once = Registration {
            created_turn: 1,
            created_after: EventId(2),
            expiration: Some(2),
            repetition: DelayRepetition::Once,
            referred: vec![ObjectRef {
                id: ObjectId(9),
                incarnation: 3,
            }],
            status: DelayStatus::Fired {
                boundary: EventId(10),
            },
            last_fired: Some(EventId(10)),
        };
        assert!(!once.anchors_boundary(EventId(2)));
        assert!(once.anchors_boundary(EventId(10)));
        assert!(!once.anchors_boundary(EventId(11)));

        let mut repeated = Registration {
            created_turn: 1,
            created_after: EventId(2),
            expiration: Some(2),
            repetition: DelayRepetition::EachBoundary,
            referred: vec![],
            status: DelayStatus::Waiting,
            last_fired: Some(EventId(15)),
        };
        assert!(repeated.anchors_boundary(EventId(10)));
        assert!(repeated.anchors_boundary(EventId(15)));
        assert!(!repeated.anchors_boundary(EventId(16)));
        assert!(!repeated.is_expired(ActualBoundary {
            event: EventId(16),
            turn: 2,
            cleanup: false,
        }));
        assert!(repeated.is_expired(ActualBoundary {
            event: EventId(16),
            turn: 2,
            cleanup: true,
        }));
        assert!(repeated.is_expired(ActualBoundary {
            event: EventId(16),
            turn: 3,
            cleanup: false,
        }));

        repeated.status = DelayStatus::Expired {
            boundary: EventId(20),
        };
        assert!(repeated.anchors_boundary(EventId(15)));
        assert!(!repeated.anchors_boundary(EventId(20)));
    }

    #[test]
    fn validate_receipt_rejects_inconsistent_delay_states() {
        let referred = ObjectRef {
            id: ObjectId(5),
            incarnation: 2,
        };
        let consumed_waiting = sample_delay(
            Registration {
                created_turn: 1,
                created_after: EventId(2),
                expiration: None,
                repetition: DelayRepetition::Once,
                referred: vec![],
                status: DelayStatus::Waiting,
                last_fired: Some(EventId(5)),
            },
            DelayClock::EndStep { turn: 1 },
        );
        assert!(consumed_waiting.validate_receipt(EventId(10)).is_err());

        let duplicate_referred = sample_delay(
            Registration {
                created_turn: 1,
                created_after: EventId(2),
                expiration: None,
                repetition: DelayRepetition::Once,
                referred: vec![referred, referred],
                status: DelayStatus::Waiting,
                last_fired: None,
            },
            DelayClock::EndStep { turn: 1 },
        );
        assert!(duplicate_referred.validate_receipt(EventId(10)).is_err());

        let repeated_fired = sample_delay(
            Registration {
                created_turn: 1,
                created_after: EventId(2),
                expiration: None,
                repetition: DelayRepetition::EachBoundary,
                referred: vec![],
                status: DelayStatus::Fired {
                    boundary: EventId(5),
                },
                last_fired: Some(EventId(5)),
            },
            DelayClock::EndStep { turn: 1 },
        );
        assert!(repeated_fired.validate_receipt(EventId(10)).is_err());

        let expired_before_fire = sample_delay(
            Registration {
                created_turn: 1,
                created_after: EventId(2),
                expiration: Some(2),
                repetition: DelayRepetition::EachBoundary,
                referred: vec![],
                status: DelayStatus::Expired {
                    boundary: EventId(6),
                },
                last_fired: Some(EventId(6)),
            },
            DelayClock::EndStep { turn: 1 },
        );
        assert!(expired_before_fire.validate_receipt(EventId(10)).is_err());
    }

    #[test]
    fn next_attack_clock_rejects_other_players_steps_and_later_turns() {
        let clock = DelayClock::SameTurnAttack { turn: 7, attacker: SeatId(1) };
        assert!(clock.is_due(clock));
        assert!(!clock.is_due(DelayClock::SameTurnAttack { turn: 7, attacker: SeatId(0) }));
        assert!(!clock.is_due(DelayClock::SameTurnAttack { turn: 8, attacker: SeatId(1) }));
        assert!(!clock.is_due(DelayClock::EndStep { turn: 7 }));
        assert_eq!(serde_json::from_value::<DelayClock>(serde_json::to_value(clock).unwrap()).unwrap(), clock);
    }

    #[test]
    fn same_turn_spell_cast_clock_serde_and_step_non_trigger() {
        let clock = DelayClock::SameTurnSpellCast {
            turn: 3,
            caster: SeatId(1),
            scope: NextCastSpellScope::InstantOrSorcery,
            maximum_mana_value: Some(4),
        };
        assert_eq!(clock.first_turn(), 3);
        assert!(!clock.is_due(DelayClock::EndStep { turn: 3 }));
        assert!(!clock.is_due(DelayClock::Upkeep {
            turn: 3,
            active: SeatId(1),
        }));
        let json = serde_json::to_string(&clock).unwrap();
        assert_eq!(
            json,
            r#"{"boundary":"same_turn_spell_cast","turn":3,"caster":1,"scope":"instant_or_sorcery","maximum_mana_value":4}"#
        );
        let decoded: DelayClock = serde_json::from_str(&json).unwrap();
        assert_eq!(decoded, clock);

        let unbounded = DelayClock::SameTurnSpellCast {
            turn: 2,
            caster: SeatId(0),
            scope: NextCastSpellScope::Lesson,
            maximum_mana_value: None,
        };
        let unbounded_json = serde_json::to_string(&unbounded).unwrap();
        assert_eq!(
            unbounded_json,
            r#"{"boundary":"same_turn_spell_cast","turn":2,"caster":0,"scope":"lesson"}"#
        );
        let decoded_unbounded: DelayClock = serde_json::from_str(&unbounded_json).unwrap();
        assert_eq!(decoded_unbounded, unbounded);
    }
}
