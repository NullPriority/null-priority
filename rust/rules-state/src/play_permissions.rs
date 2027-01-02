//! Scoped once-play permission for committed face-up exile occurrences.

use crate::ext_prelude::*;
pub use np_rules_state_data::state::play_permissions::{PlayPermissionId, PermittedPlayPrice, PlayPermissionDuration, Permission, ExileDesignationKind, ExileDesignation, GraveyardCastKind, GraveyardCastDesignation, ResolutionGraveyardCast, TemporaryCastTimingGrant, TurnCastReceipt, LibraryTopLifePlayGrant, ResolutionFreeCast, PlayPermissions, NextUncounterableGrant, ResolvedNextSpellCostGrant, ConsumedPlayPermission};

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};

use super::{ObjectId, ObjectRef, SeatId, State, StateError, Zone};
use np_rules_state_data::artifacts::instruction::TemporaryCastTimingScope;
use np_rules_state_data::artifacts::library::ImpulseDuration;
use np_rules_state_data::artifacts::{CardDefinition, CardType, Catalog, ObjectPredicate};
use crate::host::{FaceUpExileProof, MatchContext, StateHost, event_tail, events_after};
use np_rules_state_data::events::{EventId, EventKind};
use np_rules_state_data::scheduler::Step;

pub trait PlayPermissionDurationExt: Sized {
    fn from_impulse_duration(duration: ImpulseDuration) -> Self;
    fn is_default(&self) -> bool;
    fn requires_issued_turn(self) -> bool;
    fn is_this_turn_window(self) -> bool;
    fn is_active_only_on_later_turn(self) -> bool;
    fn expires_at_upkeep(self) -> bool;
    fn expires_after_upkeep(self) -> bool;
    fn expires_at_cleanup(self) -> bool;
    fn persists_while_exiled(self) -> bool;
    fn is_retained_at(self, issued_own_turn: u64, issued_turn: Option<u64>, current_turn: u64, actor_turns_begun: u64, is_actor_turn: bool, step: Step) -> bool;
    fn is_active_at(self, issued_own_turn: u64, issued_turn: Option<u64>, current_turn: u64, actor_turns_begun: u64, is_actor_turn: bool, step: Step) -> bool;
}

impl PlayPermissionDurationExt for PlayPermissionDuration {
    fn from_impulse_duration(duration: ImpulseDuration) -> Self {
        match duration {
            ImpulseDuration::UntilEndOfNextTurn => Self::ThroughEndOfNextTurn,
            ImpulseDuration::ThisTurn => Self::ThisTurn,
            ImpulseDuration::UntilNextEndStep => Self::UntilNextEndStep,
        }
    }
    fn is_default(&self) -> bool {
        *self == Self::ThroughNextOwnTurn
    }
    fn requires_issued_turn(self) -> bool {
        !matches!(self, Self::ThroughNextOwnTurn)
    }
    fn is_this_turn_window(self) -> bool {
        matches!(self, Self::ThisTurn | Self::WarpThisTurn)
    }
    fn is_active_only_on_later_turn(self) -> bool {
        matches!(self, Self::WhileForetold | Self::WhilePlotted)
    }
    fn expires_at_upkeep(self) -> bool {
        matches!(self, Self::UntilNextUpkeep)
    }
    fn expires_after_upkeep(self) -> bool {
        matches!(self, Self::ReboundNextUpkeep)
    }
    fn expires_at_cleanup(self) -> bool {
        matches!(
            self,
            Self::ThroughNextOwnTurn
                | Self::ThisTurn
                | Self::ThroughEndOfNextTurn
                | Self::WarpThisTurn
                | Self::UntilNextEndStep
        )
    }
    fn persists_while_exiled(self) -> bool {
        matches!(
            self,
            Self::WhileExiled | Self::WhileSuspended | Self::WhileForetold | Self::WhilePlotted
        )
    }
    fn is_retained_at(self, issued_own_turn: u64, issued_turn: Option<u64>, current_turn: u64, actor_turns_begun: u64, is_actor_turn: bool, step: Step) -> bool {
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
    fn is_active_at(self, issued_own_turn: u64, issued_turn: Option<u64>, current_turn: u64, actor_turns_begun: u64, is_actor_turn: bool, step: Step) -> bool {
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

pub trait ExileDesignationKindExt: Sized {
    fn duration(self) -> PlayPermissionDuration;
    fn expects_face_down(self) -> bool;
    fn expires_at_cleanup(self) -> bool;
    fn persists_while_exiled(self) -> bool;
}

impl ExileDesignationKindExt for ExileDesignationKind {
    fn duration(self) -> PlayPermissionDuration {
        match self {
            Self::Suspend | Self::Madness => PlayPermissionDuration::WhileSuspended,
            Self::Foretell => PlayPermissionDuration::WhileForetold,
            Self::Plot => PlayPermissionDuration::WhilePlotted,
            Self::Warp => PlayPermissionDuration::WarpThisTurn,
            Self::Rebound => PlayPermissionDuration::ReboundNextUpkeep,
            Self::Adventure => PlayPermissionDuration::WhileExiled,
        }
    }
    fn expects_face_down(self) -> bool {
        matches!(self, Self::Foretell)
    }
    fn expires_at_cleanup(self) -> bool {
        self.duration().expires_at_cleanup()
    }
    fn persists_while_exiled(self) -> bool {
        self.duration().persists_while_exiled()
    }
}

pub trait GraveyardCastKindExt: Sized {
    fn duration(self) -> PlayPermissionDuration;
    fn exiles_on_stack_departure(self) -> bool;
    fn requires_discard_this_turn(self) -> bool;
    fn requires_discard_additional_cost(self) -> bool;
    fn requires_land_discard(self) -> bool;
    fn requires_graveyard_exile_cost(self) -> bool;
    fn expires_at_cleanup(self) -> bool;
}

impl GraveyardCastKindExt for GraveyardCastKind {
    fn duration(self) -> PlayPermissionDuration {
        match self {
            Self::Mayhem => PlayPermissionDuration::ThisTurn,
            Self::Escape
            | Self::Flashback
            | Self::Retrace
            | Self::JumpStart
            | Self::Aftermath => PlayPermissionDuration::WhileExiled,
        }
    }
    fn exiles_on_stack_departure(self) -> bool {
        matches!(self, Self::Flashback | Self::JumpStart | Self::Aftermath)
    }
    fn requires_discard_this_turn(self) -> bool {
        matches!(self, Self::Mayhem)
    }
    fn requires_discard_additional_cost(self) -> bool {
        matches!(self, Self::Retrace | Self::JumpStart)
    }
    fn requires_land_discard(self) -> bool {
        matches!(self, Self::Retrace)
    }
    fn requires_graveyard_exile_cost(self) -> bool {
        matches!(self, Self::Escape)
    }
    fn expires_at_cleanup(self) -> bool {
        self.duration().expires_at_cleanup()
    }
}

pub trait TemporaryCastTimingGrantExt: Sized {
    fn is_one_shot(&self) -> bool;
    fn matches_card(&self, definition: &CardDefinition, physical_card: bool) -> bool;
}

impl TemporaryCastTimingGrantExt for TemporaryCastTimingGrant {
    fn is_one_shot(&self) -> bool {
        matches!(
            self.scope,
            TemporaryCastTimingScope::NextSorcery
                | TemporaryCastTimingScope::NextCreatureCard
                | TemporaryCastTimingScope::NextChosenType
        )
    }
    fn matches_card(&self, definition: &CardDefinition, physical_card: bool) -> bool {
        let is_land = definition.has_type(CardType::Land);
        match self.scope {
            TemporaryCastTimingScope::NextCreatureCard => {
                physical_card && definition.has_type(CardType::Creature)
            }
            TemporaryCastTimingScope::NextChosenType => {
                if is_land
                    || !(definition.has_type(CardType::Creature)
                        || definition.has_type(CardType::Kindred))
                {
                    return false;
                }
                self.chosen_subtype.as_deref().is_some_and(|chosen| {
                    definition
                        .subtypes
                        .iter()
                        .any(|subtype| subtype.eq_ignore_ascii_case(chosen))
                })
            }
            TemporaryCastTimingScope::Spells => !is_land,
            TemporaryCastTimingScope::CreatureSpells => {
                !is_land && definition.has_type(CardType::Creature)
            }
            TemporaryCastTimingScope::SorcerySpells | TemporaryCastTimingScope::NextSorcery => {
                !is_land && definition.has_type(CardType::Sorcery)
            }
        }
    }
}

/// A command branch rederives this immediately before commit. A held decision
/// serializes only its actual actor, occurrence and issued permission ID.
pub struct PreparedPlayPermission {
    id: PlayPermissionId,
    permission: Permission,
}

pub trait ConsumedPlayPermissionExt: Sized {
    fn actor(&self) -> SeatId;
    fn object(&self) -> ObjectRef;
    fn id(&self) -> PlayPermissionId;
    fn cause(&self) -> EventId;
    fn price(&self) -> PermittedPlayPrice;
}

impl ConsumedPlayPermissionExt for ConsumedPlayPermission {
    fn actor(&self) -> SeatId {
        self.permission.actor
    }
    fn object(&self) -> ObjectRef {
        self.permission.object
    }
    fn id(&self) -> PlayPermissionId {
        self.id
    }
    fn cause(&self) -> EventId {
        self.permission.cause
    }
    fn price(&self) -> PermittedPlayPrice {
        self.permission.price
    }
}

pub trait StatePlayPermissionsPureExt: Sized {
    fn play_permission(&self, actor: SeatId, object: ObjectRef) -> Option<PlayPermissionView>;
    fn play_permission_sources(&self, actor: SeatId) -> impl Iterator<Item = ObjectRef> + '_;
    fn prepare_play_permission(&self, actor: SeatId, object: ObjectRef, id: PlayPermissionId) -> Result<PreparedPlayPermission, StateError>;
    fn consume_play_permission(&mut self, prepared: PreparedPlayPermission) -> Result<ConsumedPlayPermission, StateError>;
    fn play_permission_is_active_at(&self, duration: PlayPermissionDuration, actor: SeatId, issued_own_turn: u64, issued_turn: Option<u64>) -> bool;
    fn has_retained_play_permission(&self, actor: SeatId, object: ObjectRef) -> bool;
    fn permission_is_retained(&self, permission: &Permission) -> bool;
    fn permission_is_live(&self, permission: &Permission) -> bool;
    fn expire_play_permissions_at_cleanup(&mut self, seat: SeatId, own_turn: u64);
    fn expire_temporary_cast_permissions_on_turn_start(&mut self, seat: SeatId, own_turn: u64);
    fn expire_play_permissions_at_upkeep(&mut self, seat: SeatId, own_turn: u64);
    fn expire_play_permissions_after_upkeep(&mut self, seat: SeatId, own_turn: u64);
    fn mark_exile_designation(&mut self, actor: SeatId, object: ObjectRef, kind: ExileDesignationKind) -> Result<ExileDesignation, StateError>;
    fn record_hand_special_exile_action(&mut self, actor: SeatId, object: ObjectRef, event: EventId) -> Result<(), StateError>;
    fn hand_special_exile_actions(&self) -> impl Iterator<Item = &ExileDesignation>;
    fn exile_designation(&self, object: ObjectRef) -> Option<ExileDesignation>;
    fn clear_exile_designation(&mut self, object: ObjectRef) -> Option<ExileDesignation>;
    fn has_live_suspended(&self, actor: SeatId, object: ObjectRef) -> bool;
    fn has_live_madness(&self, actor: SeatId, object: ObjectRef) -> bool;
    fn has_live_foretold(&self, actor: SeatId, object: ObjectRef) -> bool;
    fn has_live_plotted(&self, actor: SeatId, object: ObjectRef) -> bool;
    fn has_live_warped(&self, actor: SeatId, object: ObjectRef) -> bool;
    fn has_live_rebound(&self, actor: SeatId, object: ObjectRef) -> bool;
    fn has_live_adventure(&self, actor: SeatId, object: ObjectRef) -> bool;
    fn mark_graveyard_cast_designation(&mut self, actor: SeatId, object: ObjectRef, kind: GraveyardCastKind) -> Result<GraveyardCastDesignation, StateError>;
    fn graveyard_cast_designation(&self, object: ObjectRef) -> Option<GraveyardCastDesignation>;
    fn clear_graveyard_cast_designation(&mut self, object: ObjectRef) -> Option<GraveyardCastDesignation>;
    fn has_live_escape(&self, actor: SeatId, object: ObjectRef) -> bool;
    fn has_live_flashback(&self, actor: SeatId, object: ObjectRef) -> bool;
    fn has_live_retrace(&self, actor: SeatId, object: ObjectRef) -> bool;
    fn has_live_jump_start(&self, actor: SeatId, object: ObjectRef) -> bool;
    fn has_live_aftermath(&self, actor: SeatId, object: ObjectRef) -> bool;
    fn has_live_mayhem(&self, actor: SeatId, object: ObjectRef) -> bool;
    fn grant_resolution_graveyard_cast(
        &mut self,
        actor: SeatId,
        object: ObjectRef,
        without_mana_cost: bool,
        any_mana_type: bool,
        exile_on_stack_departure: bool,
        lock_further_spells_this_turn: bool,
        allow_land_play: bool,
        obey_timing_rules: bool,
    ) -> Result<ResolutionGraveyardCast, StateError>;
    fn resolution_graveyard_cast(&self, actor: SeatId, object: ObjectRef) -> Option<ResolutionGraveyardCast>;
    fn consume_resolution_graveyard_cast(&mut self, actor: SeatId, object: ObjectRef, stack_object: ObjectId) -> Option<ResolutionGraveyardCast>;
    fn grant_resolution_free_cast(&mut self, actor: SeatId, object: ObjectRef, origin: Zone) -> Result<ResolutionFreeCast, StateError>;
    fn resolution_free_cast(&self, actor: SeatId, object: ObjectRef) -> Option<ResolutionFreeCast>;
    fn consume_resolution_free_cast(&mut self, actor: SeatId, object: ObjectRef) -> Option<ResolutionFreeCast>;
    fn has_spell_cast_lock_this_turn(&self, actor: SeatId) -> bool;
    fn engage_noncreature_cast_lock_this_turn(&mut self, actor: SeatId);
    fn engage_creature_cast_lock_this_turn(&mut self, actor: SeatId);
    fn casting_locked_for_face(&self, actor: SeatId, creature: bool) -> bool;
    fn engage_spell_cast_lock_this_turn(&mut self, actor: SeatId);
    fn clear_stack_exile_on_departure(&mut self, object: ObjectId) -> bool;
    fn grant_temporary_cast_timing(
        &mut self,
        actor: SeatId,
        scope: TemporaryCastTimingScope,
        chosen_subtype: Option<String>,
        until_controller_next_turn: bool,
    ) -> Result<(), StateError>;
    fn temporary_cast_timing_is_live(&self, grant: &TemporaryCastTimingGrant, actor: SeatId) -> bool;
    fn temporary_cast_timing_allows_spell(&self, actor: SeatId, definition: &CardDefinition) -> bool;
    fn temporary_cast_timing_allows_bestow(&self, actor: SeatId) -> bool;
    fn has_next_creature_card_timing(&self, actor: SeatId) -> bool;
    fn grant_next_uncounterable(&mut self, actor: SeatId, scope: np_rules_state_data::artifacts::instruction::NextUncounterableScope) -> Result<(), StateError>;
    fn next_cast_is_uncounterable(&self, entry: &np_rules_state_data::scheduler::StackEntry) -> bool;
    fn grant_next_spell_cost(
        &mut self,
        actor: SeatId,
        predicate: ObjectPredicate,
        generic_reduction: Option<u32>,
        opponent_count: bool,
        face_down_only: bool,
        recurring: bool,
        until_controller_next_turn: bool,
    ) -> Result<(), StateError>;
    fn next_spell_cost_grant_is_live(&self, grant: &ResolvedNextSpellCostGrant, actor: SeatId) -> bool;
    fn has_live_next_spell_cost_grants(&self, actor: SeatId) -> bool;
    fn has_live_next_spell_free_grants(&self, actor: SeatId) -> bool;
    fn consume_temporary_cast_timing(&mut self, actor: SeatId, definition: &CardDefinition) -> bool;
    fn consume_temporary_bestow_timing(&mut self, actor: SeatId, definition: &CardDefinition) -> bool;
    fn consume_temporary_cast_timing_matching(&mut self, actor: SeatId, matches: impl Fn(&TemporaryCastTimingGrant) -> bool) -> bool;
    fn grant_graveyard_play_with_exile(&mut self, actor: SeatId) -> Result<(), StateError>;
    fn grant_graveyard_cast_with_exile(&mut self, actor: SeatId) -> Result<(), StateError>;
    fn graveyard_exile_this_turn(&self, owner: SeatId) -> bool;
    fn grant_current_legendary_graveyard_cards(&mut self, catalog: &np_rules_state_data::artifacts::Catalog, actor: SeatId) -> Result<bool, StateError>;
    fn can_play_from_graveyard_this_turn(&self, actor: SeatId, object: ObjectRef, definition: &CardDefinition) -> bool;
    fn can_cast_from_graveyard_this_turn(&self, actor: SeatId, object: ObjectRef, definition: &CardDefinition) -> bool;
    fn graveyard_turn_card_matches(&self, actor: SeatId, object: ObjectRef, definition: &CardDefinition) -> bool;
    fn grant_one_owned_graveyard_creature_cast(&mut self, actor: SeatId, source: ObjectRef) -> Result<(), StateError>;
    fn has_one_owned_graveyard_creature_cast(&self, actor: SeatId) -> bool;
    fn consume_one_owned_graveyard_creature_cast(&mut self, actor: SeatId) -> bool;
    fn grant_linked_exile_creature_cast(&mut self, actor: SeatId, source: ObjectRef) -> Result<(), StateError>;
    fn linked_exile_creature_cast_source(&self, actor: SeatId, subject: ObjectRef) -> Option<ObjectRef>;
    fn consume_linked_exile_creature_cast(&mut self, actor: SeatId, source: ObjectRef) -> bool;
    fn grant_library_top_life_play_turn(&mut self, actor: SeatId, source: ObjectRef) -> Result<(), StateError>;
    fn has_library_top_life_play_turn(&self, actor: SeatId) -> bool;
    fn has_live_graveyard_cast_designation(&self, actor: SeatId, object: ObjectRef, kind: GraveyardCastKind) -> bool;
    fn designation_matches_graveyard_card(&self, designation: &GraveyardCastDesignation) -> bool;
    fn graveyard_designation_is_retained(&self, designation: &GraveyardCastDesignation) -> bool;
    fn graveyard_designation_is_live(&self, designation: &GraveyardCastDesignation) -> bool;
    fn has_live_exile_designation(&self, actor: SeatId, object: ObjectRef, kind: ExileDesignationKind) -> bool;
    fn designation_matches_exile_card(&self, designation: &ExileDesignation) -> bool;
    fn designation_is_retained(&self, designation: &ExileDesignation) -> bool;
    fn designation_is_live(&self, designation: &ExileDesignation) -> bool;
    fn forget_object_play_permissions(&mut self, id: ObjectId);
    fn forget_player_play_permissions(&mut self, seat: SeatId);
}

pub trait StatePlayPermissionsExt: StatePlayPermissionsPureExt {
    fn bank_play_permissions(&mut self, host: &impl StateHost, proof: &FaceUpExileProof) -> Result<Vec<PlayPermissionId>, StateError>;
    fn valid_play_permission_departure(&self, host: &impl StateHost, receipt: &ConsumedPlayPermission) -> bool;
    fn play_permission_consumed(&self, host: &impl StateHost, receipt: &ConsumedPlayPermission) -> bool;
    fn validate_stack_play_permissions(&self, host: &impl StateHost, catalog: &Catalog) -> Result<(), StateError>;
    fn next_spell_cost_reduction(&self, host: &impl StateHost, actor: SeatId, facts: &np_rules_state_data::layers::CharacteristicFacts, face_down: bool) -> i64;
    fn has_next_spell_free_cast(&self, host: &impl StateHost, actor: SeatId, facts: &np_rules_state_data::layers::CharacteristicFacts) -> bool;
    fn consume_next_spell_cost_grants(
        &mut self,
        host: &impl StateHost,
        actor: SeatId,
        facts: &np_rules_state_data::layers::CharacteristicFacts,
        face_down: bool,
        used_free_cast: bool,
    );
    fn validate_play_permissions(&self, host: &impl StateHost) -> Result<(), StateError>;
}

impl StatePlayPermissionsPureExt for State {
    fn play_permission(&self, actor: SeatId, object: ObjectRef) -> Option<PlayPermissionView> {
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
    fn play_permission_sources(&self, actor: SeatId) -> impl Iterator<Item = ObjectRef> + '_ {
        self.play_permissions
            .active
            .values()
            .filter_map(move |permission| {
                (permission.actor == actor && self.permission_is_live(permission))
                    .then_some(permission.object)
            })
    }
    fn prepare_play_permission(&self, actor: SeatId, object: ObjectRef, id: PlayPermissionId) -> Result<PreparedPlayPermission, StateError> {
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
    fn consume_play_permission(&mut self, prepared: PreparedPlayPermission) -> Result<ConsumedPlayPermission, StateError> {
        let current = self.prepare_play_permission(
            prepared.permission.actor,
            prepared.permission.object,
            prepared.id,
        )?;
        if current.permission != prepared.permission {
            return Err(StateError::InvalidMutation("the play permission changed while preparing its use"));
        }
        self.play_permissions.active.remove(&prepared.id);
        Ok(ConsumedPlayPermission {
            id: prepared.id,
            permission: prepared.permission,
        })
    }
    fn play_permission_is_active_at(&self, duration: PlayPermissionDuration, actor: SeatId, issued_own_turn: u64, issued_turn: Option<u64>) -> bool {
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
    fn expire_play_permissions_at_cleanup(&mut self, seat: SeatId, own_turn: u64) {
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
        self.play_permissions.graveyard_play_with_exile.retain(|_, issued| *issued > turn);
        self.play_permissions.graveyard_cast_with_exile.retain(|_, issued| *issued > turn);
        self.play_permissions.legendary_graveyard_plays.retain(|_, grant| grant.issued_turn > turn);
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
            .resolution_free_casts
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
        self.play_permissions
            .no_noncreature_spells_turn
            .retain(|_, locked_turn| *locked_turn > turn);
        self.play_permissions.no_creature_spells_turn
            .retain(|_, locked_turn| *locked_turn > turn);
        let live_stack_exiles: BTreeSet<ObjectId> = self
            .play_permissions
            .stack_exile_on_departure
            .iter()
            .copied()
            .filter(|id| self.card(*id).is_some_and(|card| card.zone == Zone::Stack))
            .collect();
        self.play_permissions.stack_exile_on_departure = live_stack_exiles;
        self.play_permissions
            .temporary_cast_timing_grants
            .retain(|grant| grant.until_controller_next_turn || grant.issued_turn > turn);
        self.play_permissions
            .one_owned_graveyard_creature_casts
            .retain(|receipt| receipt.issued_turn > turn);
        self.play_permissions
            .linked_exile_creature_casts
            .retain(|receipt| receipt.issued_turn > turn);
        self.play_permissions
            .library_top_life_plays
            .retain(|grant| grant.issued_turn > turn);
        self.play_permissions.next_uncounterable.retain(|grant| grant.turn > turn);
        self.play_permissions
            .next_spell_cost_grants
            .retain(|grant| grant.until_controller_next_turn || grant.issued_turn > turn);
    }
    fn expire_temporary_cast_permissions_on_turn_start(&mut self, seat: SeatId, own_turn: u64) {
        self.play_permissions
            .temporary_cast_timing_grants
            .retain(|grant| {
                !(grant.until_controller_next_turn
                    && grant.actor == seat
                    && own_turn > grant.issued_own_turn)
            });
        self.play_permissions
            .next_spell_cost_grants
            .retain(|grant| {
                !(grant.until_controller_next_turn
                    && grant.actor == seat
                    && own_turn > grant.issued_own_turn)
            });
    }
    fn expire_play_permissions_at_upkeep(&mut self, seat: SeatId, own_turn: u64) {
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
    fn expire_play_permissions_after_upkeep(&mut self, seat: SeatId, own_turn: u64) {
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
    fn mark_exile_designation(&mut self, actor: SeatId, object: ObjectRef, kind: ExileDesignationKind) -> Result<ExileDesignation, StateError> {
        let player = self.player(actor)?;
        if !player.in_game {
            return Err(StateError::InvalidMutation("exile designation actor is out of the game"));
        }
        let issued_turn = self.turn_sequence();
        if issued_turn == 0 {
            return Err(StateError::InvalidMutation("exile designation requires an active turn"));
        }
        let card = self.object(object)?;
        if card.zone != Zone::Exile
            || card.owner != actor
            || card.face_down != kind.expects_face_down()
        {
            return Err(StateError::InvalidMutation("exile designation does not match the exiled card state"));
        }
        if self
            .play_permissions
            .exile_designations
            .contains_key(&object.id)
        {
            return Err(StateError::InvalidMutation("object already has an exile designation"));
        }
        let designation = ExileDesignation {
            action_event: None,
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
    fn record_hand_special_exile_action(&mut self, actor: SeatId, object: ObjectRef, event: EventId) -> Result<(), StateError> {
        let designation = self.play_permissions.exile_designations.get_mut(&object.id)
            .filter(|row| row.object == object && row.actor == actor && row.action_event.is_none())
            .ok_or(StateError::InvalidMutation("special action lacks its exact exile designation"))?;
        designation.action_event = Some(event);
        Ok(())
    }
    fn hand_special_exile_actions(&self) -> impl Iterator<Item = &ExileDesignation> {
        self.play_permissions.exile_designations.values().filter(|row|
            row.action_event.is_some() || matches!(row.kind, ExileDesignationKind::Foretell | ExileDesignationKind::Plot))
    }
    fn exile_designation(&self, object: ObjectRef) -> Option<ExileDesignation> {
        self.play_permissions
            .exile_designations
            .get(&object.id)
            .copied()
            .filter(|designation| {
                designation.object == object && self.designation_is_retained(designation)
            })
    }
    fn clear_exile_designation(&mut self, object: ObjectRef) -> Option<ExileDesignation> {
        let matches = self
            .play_permissions
            .exile_designations
            .get(&object.id)
            .is_some_and(|designation| designation.object == object);
        matches
            .then(|| self.play_permissions.exile_designations.remove(&object.id))
            .flatten()
    }
    fn has_live_suspended(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_exile_designation(actor, object, ExileDesignationKind::Suspend)
    }
    fn has_live_madness(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_exile_designation(actor, object, ExileDesignationKind::Madness)
    }
    fn has_live_foretold(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_exile_designation(actor, object, ExileDesignationKind::Foretell)
    }
    fn has_live_plotted(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_exile_designation(actor, object, ExileDesignationKind::Plot)
    }
    fn has_live_warped(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_exile_designation(actor, object, ExileDesignationKind::Warp)
    }
    fn has_live_rebound(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_exile_designation(actor, object, ExileDesignationKind::Rebound)
    }
    fn has_live_adventure(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_exile_designation(actor, object, ExileDesignationKind::Adventure)
    }
    fn mark_graveyard_cast_designation(&mut self, actor: SeatId, object: ObjectRef, kind: GraveyardCastKind) -> Result<GraveyardCastDesignation, StateError> {
        let player = self.player(actor)?;
        if !player.in_game {
            return Err(StateError::InvalidMutation("graveyard cast designation actor is out of the game"));
        }
        let issued_turn = self.turn_sequence();
        if issued_turn == 0 {
            return Err(StateError::InvalidMutation("graveyard cast designation requires an active turn"));
        }
        let card = self.object(object)?;
        if card.zone != Zone::Graveyard || card.owner != actor || card.face_down {
            return Err(StateError::InvalidMutation("graveyard cast designation does not match the graveyard card state"));
        }
        if self
            .play_permissions
            .graveyard_designations
            .contains_key(&object.id)
        {
            return Err(StateError::InvalidMutation("object already has a graveyard cast designation"));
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
    fn graveyard_cast_designation(&self, object: ObjectRef) -> Option<GraveyardCastDesignation> {
        self.play_permissions
            .graveyard_designations
            .get(&object.id)
            .copied()
            .filter(|designation| {
                designation.object == object && self.graveyard_designation_is_retained(designation)
            })
    }
    fn clear_graveyard_cast_designation(&mut self, object: ObjectRef) -> Option<GraveyardCastDesignation> {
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
    fn has_live_escape(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_graveyard_cast_designation(actor, object, GraveyardCastKind::Escape)
    }
    fn has_live_flashback(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_graveyard_cast_designation(actor, object, GraveyardCastKind::Flashback)
    }
    fn has_live_retrace(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_graveyard_cast_designation(actor, object, GraveyardCastKind::Retrace)
    }
    fn has_live_jump_start(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_graveyard_cast_designation(actor, object, GraveyardCastKind::JumpStart)
    }
    fn has_live_aftermath(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_graveyard_cast_designation(actor, object, GraveyardCastKind::Aftermath)
    }
    fn has_live_mayhem(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_graveyard_cast_designation(actor, object, GraveyardCastKind::Mayhem)
    }
    fn grant_resolution_graveyard_cast(
        &mut self,
        actor: SeatId,
        object: ObjectRef,
        without_mana_cost: bool,
        any_mana_type: bool,
        exile_on_stack_departure: bool,
        lock_further_spells_this_turn: bool,
        allow_land_play: bool,
        obey_timing_rules: bool,
    ) -> Result<ResolutionGraveyardCast, StateError> {
        let player = self.player(actor)?;
        if !player.in_game {
            return Err(StateError::InvalidMutation("resolution graveyard cast actor is out of the game"));
        }
        let issued_turn = self.turn_sequence();
        if issued_turn == 0 {
            return Err(StateError::InvalidMutation("resolution graveyard cast requires an active turn"));
        }
        let card = self.object(object)?;
        if card.zone != Zone::Graveyard || card.face_down {
            return Err(StateError::InvalidMutation("resolution graveyard cast card must be face up in a graveyard"));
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
            obey_timing_rules,
        };
        self.play_permissions
            .resolution_graveyard_casts
            .insert(object.id, grant);
        Ok(grant)
    }
    fn resolution_graveyard_cast(&self, actor: SeatId, object: ObjectRef) -> Option<ResolutionGraveyardCast> {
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
    fn consume_resolution_graveyard_cast(&mut self, actor: SeatId, object: ObjectRef, stack_object: ObjectId) -> Option<ResolutionGraveyardCast> {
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
    fn grant_resolution_free_cast(&mut self, actor: SeatId, object: ObjectRef, origin: Zone) -> Result<ResolutionFreeCast, StateError> {
        if !matches!(origin, Zone::Hand | Zone::Command) {
            return Err(StateError::InvalidMutation("resolution free cast origin must be hand or command zone"));
        }
        let player = self.player(actor)?;
        if !player.in_game {
            return Err(StateError::InvalidMutation("resolution free cast actor is out of the game"));
        }
        let issued_turn = self.turn_sequence();
        if issued_turn == 0 {
            return Err(StateError::InvalidMutation("resolution free cast requires an active turn"));
        }
        let card = self.object(object)?;
        if card.zone != origin || card.owner != actor || card.face_down {
            return Err(StateError::InvalidMutation("resolution free cast card must be face up in its owner's permitted origin zone"));
        }
        if origin == Zone::Command && card.commander.is_none() {
            return Err(StateError::InvalidMutation("resolution free cast from command zone requires a commander"));
        }
        let grant = ResolutionFreeCast {
            actor,
            object,
            origin,
            issued_own_turn: player.turns_begun,
            issued_turn,
        };
        self.play_permissions
            .resolution_free_casts
            .insert(object.id, grant);
        Ok(grant)
    }
    fn resolution_free_cast(&self, actor: SeatId, object: ObjectRef) -> Option<ResolutionFreeCast> {
        let grant = self
            .play_permissions
            .resolution_free_casts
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
        (card.zone == grant.origin
            && card.owner == actor
            && !card.face_down
            && (grant.origin != Zone::Command || card.commander.is_some()))
        .then_some(grant)
    }
    fn consume_resolution_free_cast(&mut self, actor: SeatId, object: ObjectRef) -> Option<ResolutionFreeCast> {
        let grant = self.resolution_free_cast(actor, object)?;
        self.play_permissions
            .resolution_free_casts
            .remove(&object.id);
        Some(grant)
    }
    fn has_spell_cast_lock_this_turn(&self, actor: SeatId) -> bool {
        let turn = self.turn_sequence();
        turn > 0
            && self
                .play_permissions
                .no_more_spells_turn
                .get(&actor)
                .is_some_and(|&locked| locked == turn)
    }
    fn engage_noncreature_cast_lock_this_turn(&mut self, actor: SeatId) {
        let turn = self.turn_sequence();
        if turn > 0 {
            self.play_permissions.no_noncreature_spells_turn.insert(actor, turn);
        }
    }
    fn engage_creature_cast_lock_this_turn(&mut self, actor: SeatId) {
        let turn = self.turn_sequence();
        if turn > 0 {
            self.play_permissions.no_creature_spells_turn.insert(actor, turn);
        }
    }
    fn casting_locked_for_face(&self, actor: SeatId, creature: bool) -> bool {
        let typed = if creature {
            &self.play_permissions.no_creature_spells_turn
        } else {
            &self.play_permissions.no_noncreature_spells_turn
        };
        self.has_spell_cast_lock_this_turn(actor)
            || typed.get(&actor).is_some_and(|&turn| turn > 0 && turn == self.turn_sequence())
    }
    fn engage_spell_cast_lock_this_turn(&mut self, actor: SeatId) {
        let turn = self.turn_sequence();
        if turn > 0 {
            self.play_permissions
                .no_more_spells_turn
                .insert(actor, turn);
        }
    }
    fn clear_stack_exile_on_departure(&mut self, object: ObjectId) -> bool {
        self.play_permissions
            .stack_exile_on_departure
            .remove(&object)
    }
    fn grant_temporary_cast_timing(
        &mut self,
        actor: SeatId,
        scope: TemporaryCastTimingScope,
        chosen_subtype: Option<String>,
        until_controller_next_turn: bool,
    ) -> Result<(), StateError> {
        let player = self.player(actor)?;
        if !player.in_game {
            return Err(StateError::InvalidMutation("temporary cast timing actor is out of the game"));
        }
        let issued_turn = self.turn_sequence();
        if issued_turn == 0 {
            return Err(StateError::InvalidMutation("temporary cast timing requires an active turn"));
        }
        if until_controller_next_turn && scope != TemporaryCastTimingScope::SorcerySpells {
            return Err(StateError::InvalidMutation("next-turn flash timing requires sorcery_spells scope"));
        }
        if (scope == TemporaryCastTimingScope::NextChosenType) != chosen_subtype.is_some() {
            return Err(StateError::InvalidMutation("next_chosen_type timing requires exactly one chosen creature type"));
        }
        let issued_own_turn = player.turns_begun;
        let grant = TemporaryCastTimingGrant {
            actor,
            scope,
            chosen_subtype,
            issued_own_turn,
            issued_turn,
            until_controller_next_turn,
        };
        if !self
            .play_permissions
            .temporary_cast_timing_grants
            .contains(&grant)
        {
            self.play_permissions.temporary_cast_timing_grants.push(grant);
        }
        Ok(())
    }
    fn temporary_cast_timing_is_live(&self, grant: &TemporaryCastTimingGrant, actor: SeatId) -> bool {
        let turn = self.turn_sequence();
        if grant.actor != actor
            || turn == 0
            || !self.player(actor).is_ok_and(|player| player.in_game)
        {
            return false;
        }
        if grant.until_controller_next_turn {
            self.player(actor)
                .is_ok_and(|player| player.turns_begun == grant.issued_own_turn)
        } else {
            grant.issued_turn == turn
        }
    }
    fn temporary_cast_timing_allows_spell(&self, actor: SeatId, definition: &CardDefinition) -> bool {
        self.play_permissions
            .temporary_cast_timing_grants
            .iter()
            .any(|grant| {
                self.temporary_cast_timing_is_live(grant, actor)
                    && grant.matches_card(definition, true)
            })
    }
    fn temporary_cast_timing_allows_bestow(&self, actor: SeatId) -> bool {
        self.play_permissions.temporary_cast_timing_grants.iter().any(|grant| {
            self.temporary_cast_timing_is_live(grant, actor)
                && matches!(grant.scope, TemporaryCastTimingScope::Spells
                    | TemporaryCastTimingScope::NextCreatureCard)
        })
    }
    fn has_next_creature_card_timing(&self, actor: SeatId) -> bool {
        self.play_permissions
            .temporary_cast_timing_grants
            .iter()
            .any(|grant| {
                self.temporary_cast_timing_is_live(grant, actor)
                    && grant.scope == TemporaryCastTimingScope::NextCreatureCard
            })
    }
    fn grant_next_uncounterable(&mut self, actor: SeatId, scope: np_rules_state_data::artifacts::instruction::NextUncounterableScope) -> Result<(), StateError> {
        self.require_live_seat(actor, "departed seat cannot receive cast protection")?;
        let turn = self.turn_sequence();
        if turn == 0 {
            return Err(StateError::InvalidMutation("cast protection requires an active turn"));
        }
        let after = event_tail(self);
        self.play_permissions.next_uncounterable.push(NextUncounterableGrant {
            actor, scope, turn, after,
        });
        Ok(())
    }
    fn next_cast_is_uncounterable(&self, entry: &np_rules_state_data::scheduler::StackEntry) -> bool {
        use np_rules_state_data::artifacts::instruction::NextUncounterableScope;
        if entry.is_copy || entry.object.kind != np_rules_state_data::scheduler::StackKind::Spell {
            return false;
        }
        let Some(object) = entry.object.source else { return false };
        self.play_permissions.next_uncounterable.iter().any(|grant| {
            if grant.turn != self.turn_sequence() { return false; }
            for row in events_after(self, grant.after) {
                if let EventKind::SpellCast { source, seat, facts, .. } = &row.kind {
                    if *seat != grant.actor { continue; }
                    let Some(facts) = facts else { return false };
                    if facts.reference != *source || facts.zone != Zone::Stack || facts.controller != *seat {
                        return false;
                    }
                    let eligible = match grant.scope {
                        NextUncounterableScope::Any => true,
                        NextUncounterableScope::Creature => facts.has_type(CardType::Creature),
                        NextUncounterableScope::InstantOrSorcery =>
                            facts.has_type(CardType::Instant) || facts.has_type(CardType::Sorcery),
                    };
                    if eligible { return *source == object; }
                }
            }
            false
        })
    }
    fn grant_next_spell_cost(
        &mut self,
        actor: SeatId,
        predicate: ObjectPredicate,
        generic_reduction: Option<u32>,
        opponent_count: bool,
        face_down_only: bool,
        recurring: bool,
        until_controller_next_turn: bool,
    ) -> Result<(), StateError> {
        let player = self.require_live_seat(actor, "departed seat cannot receive spell cost grants")?;
        let issued_turn = self.turn_sequence();
        if issued_turn == 0 {
            return Err(StateError::InvalidMutation("next-spell cost grant requires an active turn"));
        }
        let issued_own_turn = player.turns_begun;
        self.play_permissions
            .next_spell_cost_grants
            .push(ResolvedNextSpellCostGrant {
                actor,
                predicate,
                generic_reduction,
                opponent_count,
                face_down_only,
                recurring,
                until_controller_next_turn,
                issued_own_turn,
                issued_turn,
            });
        Ok(())
    }
    fn next_spell_cost_grant_is_live(&self, grant: &ResolvedNextSpellCostGrant, actor: SeatId) -> bool {
        let turn = self.turn_sequence();
        if grant.actor != actor
            || turn == 0
            || !self.player(actor).is_ok_and(|player| player.in_game)
        {
            return false;
        }
        if grant.until_controller_next_turn {
            self.player(actor)
                .is_ok_and(|player| player.turns_begun == grant.issued_own_turn)
        } else {
            grant.issued_turn == turn
        }
    }
    fn has_live_next_spell_cost_grants(&self, actor: SeatId) -> bool {
        self.play_permissions
            .next_spell_cost_grants
            .iter()
            .any(|grant| self.next_spell_cost_grant_is_live(grant, actor))
    }
    fn has_live_next_spell_free_grants(&self, actor: SeatId) -> bool {
        self.play_permissions
            .next_spell_cost_grants
            .iter()
            .any(|grant| {
                self.next_spell_cost_grant_is_live(grant, actor)
                    && grant.generic_reduction.is_none()
                    && !grant.opponent_count
            })
    }
    fn consume_temporary_cast_timing(&mut self, actor: SeatId, definition: &CardDefinition) -> bool {
        self.consume_temporary_cast_timing_matching(actor, |grant| grant.matches_card(definition, true))
    }
    fn consume_temporary_bestow_timing(&mut self, actor: SeatId, definition: &CardDefinition) -> bool {
        self.consume_temporary_cast_timing_matching(actor, |grant| {
            grant.scope == TemporaryCastTimingScope::NextCreatureCard
                && grant.matches_card(definition, true)
        })
    }
    fn consume_temporary_cast_timing_matching(&mut self, actor: SeatId, matches: impl Fn(&TemporaryCastTimingGrant) -> bool) -> bool {
        let mut consumed = false;
        let turn = self.turn_sequence();
        let own_turn = self.player(actor).map(|player| player.turns_begun).ok();
        self.play_permissions
            .temporary_cast_timing_grants
            .retain(|grant| {
                let live = grant.actor == actor
                    && turn > 0
                    && if grant.until_controller_next_turn {
                        own_turn == Some(grant.issued_own_turn)
                    } else {
                        grant.issued_turn == turn
                    };
                if live && grant.is_one_shot() && matches(grant) {
                    consumed = true;
                    false
                } else {
                    true
                }
            });
        consumed
    }
    fn grant_graveyard_play_with_exile(&mut self, actor: SeatId) -> Result<(), StateError> {
        let turn = self.turn_sequence();
        if turn == 0 || !self.player(actor)?.in_game {
            return Err(StateError::InvalidMutation("graveyard permission needs a live player and turn"));
        }
        self.play_permissions.graveyard_play_with_exile.insert(actor, turn);
        Ok(())
    }
    fn grant_graveyard_cast_with_exile(&mut self, actor: SeatId) -> Result<(), StateError> {
        let turn = self.turn_sequence();
        if turn == 0 || !self.player(actor)?.in_game {
            return Err(StateError::InvalidMutation("graveyard permission needs a live player and turn"));
        }
        self.play_permissions.graveyard_cast_with_exile.insert(actor, turn);
        Ok(())
    }
    fn graveyard_exile_this_turn(&self, owner: SeatId) -> bool {
        let turn = self.turn_sequence();
        turn > 0 && self.player(owner).is_ok_and(|player| player.in_game)
            && (self.play_permissions.graveyard_play_with_exile.get(&owner) == Some(&turn)
                || self.play_permissions.graveyard_cast_with_exile.get(&owner) == Some(&turn))
    }
    fn grant_current_legendary_graveyard_cards(&mut self, catalog: &np_rules_state_data::artifacts::Catalog, actor: SeatId) -> Result<bool, StateError> {
        let issued_turn = self.turn_sequence();
        if issued_turn == 0 || !self.player(actor)?.in_game {
            return Err(StateError::InvalidMutation("legendary permission needs a live player and turn"));
        }
        let mut grants = Vec::new();
        for &id in self.objects_in(actor, Zone::Graveyard) {
            let card = self.card(id).ok_or(StateError::InvalidMutation("stale graveyard member"))?;
            if card.owner != actor || card.face_down || !card.kind.is_card() { continue; }
            let definition = catalog.card(&card.definition)
                .ok_or(StateError::InvalidMutation("graveyard definition is absent"))?;
            if definition.legendary {
                grants.push((id, TurnCastReceipt { actor, source: card.reference(), issued_turn }));
            }
        }
        let changed = !grants.is_empty();
        self.play_permissions.legendary_graveyard_plays.extend(grants);
        Ok(changed)
    }
    fn can_play_from_graveyard_this_turn(&self, actor: SeatId, object: ObjectRef, definition: &CardDefinition) -> bool {
        self.graveyard_turn_card_matches(actor, object, definition)
            && (self.play_permissions.graveyard_play_with_exile.get(&actor) == Some(&self.turn_sequence())
                || (definition.legendary
            && self.play_permissions.legendary_graveyard_plays.get(&object.id).is_some_and(|grant|
                grant.source == object && grant.actor == actor && grant.issued_turn == self.turn_sequence())))
    }
    fn can_cast_from_graveyard_this_turn(&self, actor: SeatId, object: ObjectRef, definition: &CardDefinition) -> bool {
        self.can_play_from_graveyard_this_turn(actor, object, definition)
            || (self.graveyard_turn_card_matches(actor, object, definition)
                && self.play_permissions.graveyard_cast_with_exile.get(&actor) == Some(&self.turn_sequence()))
    }
    fn graveyard_turn_card_matches(&self, actor: SeatId, object: ObjectRef, definition: &CardDefinition) -> bool {
        self.turn_sequence() > 0 && self.player(actor).is_ok_and(|player| player.in_game)
            && self.object(object).is_ok_and(|card| card.owner == actor && card.zone == Zone::Graveyard
                && card.kind.is_card() && card.definition == definition.id && !card.face_down)
    }
    fn grant_one_owned_graveyard_creature_cast(&mut self, actor: SeatId, source: ObjectRef) -> Result<(), StateError> {
        if !self.player(actor).is_ok_and(|player| player.in_game) {
            return Err(StateError::InvalidMutation("graveyard creature cast grant actor is out of the game"));
        }
        let issued_turn = self.turn_sequence();
        if issued_turn == 0 {
            return Err(StateError::InvalidMutation("graveyard creature cast grant requires an active turn"));
        }
        let receipt = TurnCastReceipt {
            actor,
            source,
            issued_turn,
        };
        self.play_permissions
            .one_owned_graveyard_creature_casts
            .push(receipt);
        Ok(())
    }
    fn has_one_owned_graveyard_creature_cast(&self, actor: SeatId) -> bool {
        let turn = self.turn_sequence();
        turn > 0
            && self.player(actor).is_ok_and(|player| player.in_game)
            && self
                .play_permissions
                .one_owned_graveyard_creature_casts
                .iter()
                .any(|receipt| receipt.actor == actor && receipt.issued_turn == turn)
    }
    fn consume_one_owned_graveyard_creature_cast(&mut self, actor: SeatId) -> bool {
        let turn = self.turn_sequence();
        let Some(pos) = self
            .play_permissions
            .one_owned_graveyard_creature_casts
            .iter()
            .position(|receipt| receipt.actor == actor && receipt.issued_turn == turn)
        else {
            return false;
        };
        self.play_permissions
            .one_owned_graveyard_creature_casts
            .remove(pos);
        true
    }
    fn grant_linked_exile_creature_cast(&mut self, actor: SeatId, source: ObjectRef) -> Result<(), StateError> {
        if !self.player(actor).is_ok_and(|player| player.in_game) {
            return Err(StateError::InvalidMutation("linked exile creature cast grant actor is out of the game"));
        }
        let issued_turn = self.turn_sequence();
        if issued_turn == 0 {
            return Err(StateError::InvalidMutation("linked exile creature cast grant requires an active turn"));
        }
        let receipt = TurnCastReceipt {
            actor,
            source,
            issued_turn,
        };
        self.play_permissions
            .linked_exile_creature_casts
            .push(receipt);
        Ok(())
    }
    fn linked_exile_creature_cast_source(&self, actor: SeatId, subject: ObjectRef) -> Option<ObjectRef> {
        let turn = self.turn_sequence();
        if turn == 0 || !self.player(actor).is_ok_and(|player| player.in_game) {
            return None;
        }
        let card = self.object(subject).ok()?;
        if card.zone != Zone::Exile || card.face_down {
            return None;
        }
        let link = self.exile_link_for_subject(subject)?;
        if link.lifetime != super::ExileLinkLifetime::LinkedSourceEffect {
            return None;
        }
        self.play_permissions
            .linked_exile_creature_casts
            .iter()
            .find(|receipt| {
                receipt.actor == actor
                    && receipt.issued_turn == turn
                    && receipt.source == link.source
            })
            .map(|receipt| receipt.source)
    }
    fn consume_linked_exile_creature_cast(&mut self, actor: SeatId, source: ObjectRef) -> bool {
        let turn = self.turn_sequence();
        let Some(pos) = self
            .play_permissions
            .linked_exile_creature_casts
            .iter()
            .position(|receipt| {
                receipt.actor == actor && receipt.issued_turn == turn && receipt.source == source
            })
        else {
            return false;
        };
        self.play_permissions
            .linked_exile_creature_casts
            .remove(pos);
        true
    }
    fn grant_library_top_life_play_turn(&mut self, actor: SeatId, source: ObjectRef) -> Result<(), StateError> {
        if !self.player(actor).is_ok_and(|player| player.in_game) {
            return Err(StateError::InvalidMutation("library-top life play grant actor is out of the game"));
        }
        let issued_turn = self.turn_sequence();
        if issued_turn == 0 {
            return Err(StateError::InvalidMutation("library-top life play grant requires an active turn"));
        }
        let grant = LibraryTopLifePlayGrant {
            actor,
            source,
            issued_turn,
        };
        if !self
            .play_permissions
            .library_top_life_plays
            .contains(&grant)
        {
            self.play_permissions.library_top_life_plays.push(grant);
        }
        Ok(())
    }
    fn has_library_top_life_play_turn(&self, actor: SeatId) -> bool {
        let turn = self.turn_sequence();
        turn > 0
            && self.player(actor).is_ok_and(|player| player.in_game)
            && self
                .play_permissions
                .library_top_life_plays
                .iter()
                .any(|grant| grant.actor == actor && grant.issued_turn == turn)
    }
    fn has_live_graveyard_cast_designation(&self, actor: SeatId, object: ObjectRef, kind: GraveyardCastKind) -> bool {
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
    fn has_live_exile_designation(&self, actor: SeatId, object: ObjectRef, kind: ExileDesignationKind) -> bool {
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
    fn forget_object_play_permissions(&mut self, id: ObjectId) {
        self.play_permissions.legendary_graveyard_plays.remove(&id);
        self.play_permissions
            .active
            .retain(|_, grant| grant.object.id != id);
        self.play_permissions.exile_designations.remove(&id);
        self.play_permissions.graveyard_designations.remove(&id);
        self.play_permissions.resolution_free_casts.remove(&id);
    }
    fn forget_player_play_permissions(&mut self, seat: SeatId) {
        self.play_permissions.graveyard_play_with_exile.remove(&seat);
        self.play_permissions.graveyard_cast_with_exile.remove(&seat);
        self.play_permissions.legendary_graveyard_plays.retain(|_, grant| grant.actor != seat);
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
        self.play_permissions
            .resolution_free_casts
            .retain(|_, grant| grant.actor != seat);
        self.play_permissions.no_more_spells_turn.remove(&seat);
        self.play_permissions.no_noncreature_spells_turn.remove(&seat);
        self.play_permissions.no_creature_spells_turn.remove(&seat);
        self.play_permissions
            .temporary_cast_timing_grants
            .retain(|grant| grant.actor != seat);
        self.play_permissions
            .one_owned_graveyard_creature_casts
            .retain(|receipt| receipt.actor != seat);
        self.play_permissions
            .linked_exile_creature_casts
            .retain(|receipt| receipt.actor != seat);
        self.play_permissions
            .library_top_life_plays
            .retain(|grant| grant.actor != seat);
        self.play_permissions.next_uncounterable.retain(|grant| grant.actor != seat);
        self.play_permissions
            .next_spell_cost_grants
            .retain(|grant| grant.actor != seat);
    }
}

impl StatePlayPermissionsExt for State {
    fn bank_play_permissions(&mut self, host: &impl StateHost, proof: &FaceUpExileProof) -> Result<Vec<PlayPermissionId>, StateError> {
        let actor = proof.actor();
        let player = self.player(actor)?;
        if !player.in_game {
            return Err(StateError::InvalidMutation("permission grantee is out of the game"));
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
            return Err(StateError::InvalidMutation("exile permission issuance was not the current committed occurrence"));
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
            return Err(StateError::InvalidMutation("permission proof repeats an exact exile arrival"));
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
                || !host.face_up_exile_proof_matches_timing(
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
                return Err(StateError::InvalidMutation("permission proof does not match a new disclosed exile arrival"));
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
    fn valid_play_permission_departure(&self, host: &impl StateHost, receipt: &ConsumedPlayPermission) -> bool {
        self.permission_is_live(&receipt.permission) && self.play_permission_consumed(host, receipt)
    }
    fn play_permission_consumed(&self, host: &impl StateHost, receipt: &ConsumedPlayPermission) -> bool {
        receipt.id().0 != 0
            && receipt.id().0 <= self.play_permissions.next_id
            && !self.play_permissions.active.contains_key(&receipt.id())
            && host.face_up_exile_proof_matches_timing(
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
    fn validate_stack_play_permissions(&self, host: &impl StateHost, catalog: &Catalog) -> Result<(), StateError> {
        let mut used = BTreeSet::new();
        for card in self.cards() {
            if let Some(receipt) = &card.stack_play_permission {
                let origin = receipt.object();
                if card.zone != Zone::Stack
                    || card.controller != receipt.actor()
                    || card.id != origin.id
                    || origin.incarnation.checked_add(1) != Some(card.incarnation)
                    || !used.insert(receipt.id())
                    || !self.play_permission_consumed(host, receipt)
                {
                    return Err(StateError::InvalidSnapshot("stack card lacks its exact spent exile permission"));
                }
            } else if card.zone == Zone::Stack
                && card.controller != card.owner
                && !host.validates_foreign_resolution_cast(
                    self, catalog, card.reference(), card.controller,
                )
            {
                return Err(StateError::InvalidSnapshot("foreign-owned stack card has no spent exile permission"));
            }
        }
        Ok(())
    }
    fn next_spell_cost_reduction(&self, host: &impl StateHost, actor: SeatId, facts: &np_rules_state_data::layers::CharacteristicFacts, face_down: bool) -> i64 {
        let match_ctx = MatchContext {
            controller: actor,
            source: None,
        };
        let mut total = 0i64;
        let mut opponent_total: Option<i64> = None;
        for grant in &self.play_permissions.next_spell_cost_grants {
            if !self.next_spell_cost_grant_is_live(grant, actor) {
                continue;
            }
            if grant.generic_reduction.is_none() && !grant.opponent_count {
                continue;
            }
            if grant.face_down_only && !face_down {
                continue;
            }
            if !host.matches_predicate(facts, &grant.predicate, match_ctx) {
                continue;
            }
            if grant.opponent_count {
                let opponents = *opponent_total.get_or_insert_with(|| {
                    i64::try_from(self.live_seats().filter(|&seat| seat != actor).count())
                        .unwrap_or(i64::MAX)
                });
                total = total.saturating_add(opponents);
            } else if let Some(amount) = grant.generic_reduction {
                total = total.saturating_add(i64::from(amount));
            }
        }
        total
    }
    fn has_next_spell_free_cast(&self, host: &impl StateHost, actor: SeatId, facts: &np_rules_state_data::layers::CharacteristicFacts) -> bool {
        let match_ctx = MatchContext {
            controller: actor,
            source: None,
        };
        self.play_permissions
            .next_spell_cost_grants
            .iter()
            .any(|grant| {
                self.next_spell_cost_grant_is_live(grant, actor)
                    && grant.generic_reduction.is_none()
                    && !grant.opponent_count
                    && !grant.face_down_only
                    && host.matches_predicate(facts, &grant.predicate, match_ctx)
            })
    }
    fn consume_next_spell_cost_grants(
        &mut self,
        host: &impl StateHost,
        actor: SeatId,
        facts: &np_rules_state_data::layers::CharacteristicFacts,
        face_down: bool,
        used_free_cast: bool,
    ) {
        let turn = self.turn_sequence();
        let own_turn = self.player(actor).map(|player| player.turns_begun).ok();
        let match_ctx = MatchContext {
            controller: actor,
            source: None,
        };
        let mut consumed_free = false;
        self.play_permissions
            .next_spell_cost_grants
            .retain(|grant| {
                let live = grant.actor == actor
                    && turn > 0
                    && if grant.until_controller_next_turn {
                        own_turn == Some(grant.issued_own_turn)
                    } else {
                        grant.issued_turn == turn
                    };
                if !live || grant.recurring {
                    return true;
                }
                if grant.face_down_only && !face_down {
                    return true;
                }
                if !host.matches_predicate(facts, &grant.predicate, match_ctx) {
                    return true;
                }
                if grant.generic_reduction.is_none() && !grant.opponent_count {
                    if used_free_cast && !consumed_free {
                        consumed_free = true;
                        false
                    } else {
                        true
                    }
                } else {
                    false
                }
            });
    }
    fn validate_play_permissions(&self, host: &impl StateHost) -> Result<(), StateError> {
        for (&actor, &turn) in self.play_permissions.graveyard_play_with_exile.iter()
            .chain(&self.play_permissions.graveyard_cast_with_exile)
        {
            if turn == 0 || turn != self.turn_sequence() || !self.player(actor)?.in_game {
                return Err(StateError::InvalidSnapshot("expired graveyard turn authority"));
            }
        }
        for (&id, grant) in &self.play_permissions.legendary_graveyard_plays {
            if grant.source.id != id || grant.issued_turn == 0 || grant.issued_turn != self.turn_sequence()
                || !self.player(grant.actor)?.in_game
                || !self.object(grant.source).is_ok_and(|card|
                    card.owner == grant.actor && card.kind.is_card() && card.zone == Zone::Graveyard && !card.face_down)
            {
                return Err(StateError::InvalidSnapshot("stale legendary graveyard permission"));
            }
        }
        if !self.play_permissions.resolution_free_casts.is_empty() {
            return Err(StateError::InvalidSnapshot("a resolving cast cannot persist as a turn permission"));
        }
        let last = self.play_permissions.last_issued_event;
        if last.is_some_and(|event| event > event_tail(self))
            || (self.play_permissions.next_id == 0) != last.is_none()
        {
            return Err(StateError::InvalidSnapshot("invalid committed exile issuance cursor"));
        }
        let mut seen = BTreeSet::new();
        for (id, grant) in &self.play_permissions.active {
            if id.0 == 0
                || id.0 > self.play_permissions.next_id
                || last.is_none_or(|event| grant.cause > event)
                || !seen.insert((grant.actor, grant.object))
                || !self.permission_is_retained(grant)
                || !host.face_up_exile_proof_matches_timing(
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
                return Err(StateError::InvalidSnapshot("play permission lacks its live scoped exile proof"));
            }
        }
        for (&id, designation) in &self.play_permissions.exile_designations {
            if designation.object.id != id
                || designation.issued_turn == 0
                || designation.issued_turn > self.turn_sequence()
                || !self.designation_is_retained(designation)
            {
                return Err(StateError::InvalidSnapshot("exile designation lacks its live exiled card"));
            }
        }
        for (&id, designation) in &self.play_permissions.graveyard_designations {
            if designation.object.id != id
                || designation.issued_turn == 0
                || designation.issued_turn > self.turn_sequence()
                || !self.graveyard_designation_is_retained(designation)
            {
                return Err(StateError::InvalidSnapshot("graveyard cast designation lacks its live graveyard card"));
            }
        }
        for (&seat, &turn) in self.play_permissions.no_noncreature_spells_turn.iter()
            .chain(&self.play_permissions.no_more_spells_turn)
            .chain(&self.play_permissions.no_creature_spells_turn)
        {
            if turn == 0 || turn != self.turn_sequence() || !self.player(seat).is_ok_and(|p| p.in_game) {
                return Err(StateError::InvalidSnapshot("invalid temporary casting prohibition"));
            }
        }
        for grant in &self.play_permissions.next_uncounterable {
            if grant.turn == 0 || grant.turn != self.turn_sequence() || grant.after > event_tail(self)
                || !self.player(grant.actor).is_ok_and(|player| player.in_game)
            {
                return Err(StateError::InvalidSnapshot("invalid next-spell cast protection"));
            }
        }
        for grant in &self.play_permissions.temporary_cast_timing_grants {
            if grant.issued_turn == 0
                || grant.issued_turn > self.turn_sequence()
                || (grant.until_controller_next_turn
                    && grant.scope != TemporaryCastTimingScope::SorcerySpells)
                || ((grant.scope == TemporaryCastTimingScope::NextChosenType)
                    != grant.chosen_subtype.is_some())
            {
                return Err(StateError::InvalidSnapshot("temporary cast timing grant is malformed"));
            }
        }
        for receipt in self
            .play_permissions
            .one_owned_graveyard_creature_casts
            .iter()
            .chain(&self.play_permissions.linked_exile_creature_casts)
        {
            if receipt.issued_turn == 0 || receipt.issued_turn > self.turn_sequence() {
                return Err(StateError::InvalidSnapshot("turn cast receipt escaped its valid turn window"));
            }
        }
        for grant in &self.play_permissions.library_top_life_plays {
            if grant.issued_turn == 0 || grant.issued_turn > self.turn_sequence() {
                return Err(StateError::InvalidSnapshot("library-top life play grant escaped its valid turn window"));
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
    use crate::{FixtureCard, ObjectKind};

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
    fn next_spell_grants_wait_for_the_matching_cast_and_keep_recurring_grants() {
        use np_rules_state_data::artifacts::CardType;
        use np_rules_state_data::layers::CharacteristicFacts;
        let mut state = super::super::tests::match_state(302, 2);
        let alice = SeatId(0);
        let bob = SeatId(1);
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = alice;
        state.scheduler.turn.step = Step::PrecombatMain;
        let card = exiled_card(&mut state, alice, false);
        let mut facts = CharacteristicFacts {
            reference: card, zone: Zone::Stack, controller: alice, name: "Test spell".into(),
            types: vec![CardType::Creature], subtypes: vec![], all_creature_types: false,
            legendary:false, basic:false, snow:false, world:false, colors:vec![],
            mana_value:Some(3), power:Some(2), toughness:Some(2), keywords:vec![],
            protection:vec![], hexproof_from:vec![], hexproof_from_qualities:vec![], toxic_value:0,
            declaration_rules:vec![], band_qualities:vec![],
        };
        state.grant_next_spell_cost(alice, ObjectPredicate {
            zones:vec![Zone::Stack], types_any:vec![CardType::Instant, CardType::Sorcery],
            ..Default::default()
        }, Some(2), false, false, false, false).unwrap();
        state.grant_next_spell_cost(alice, ObjectPredicate {
            zones:vec![Zone::Stack], ..Default::default()
        }, Some(1), false, true, true, false).unwrap();
        assert_eq!(state.next_spell_cost_reduction(&crate::host::StubHost, alice, &facts, false), 0);
        assert_eq!(state.next_spell_cost_reduction(&crate::host::StubHost, bob, &facts, true), 0);
        assert_eq!(state.next_spell_cost_reduction(&crate::host::StubHost, alice, &facts, true), 1);
        state.consume_next_spell_cost_grants(&crate::host::StubHost, alice, &facts, true, false);
        assert_eq!(state.next_spell_cost_reduction(&crate::host::StubHost, alice, &facts, true), 1);
        facts.types = vec![CardType::Instant];
        assert_eq!(state.next_spell_cost_reduction(&crate::host::StubHost, alice, &facts, false), 2);
        state.consume_next_spell_cost_grants(&crate::host::StubHost, alice, &facts, false, false);
        assert_eq!(state.next_spell_cost_reduction(&crate::host::StubHost, alice, &facts, false), 0);
        state.scheduler.turn.number = 2;
        assert_eq!(state.next_spell_cost_reduction(&crate::host::StubHost, alice, &facts, true), 0);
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
        state.validate_play_permissions(&crate::host::StubHost, ).unwrap();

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
        state.validate_play_permissions(&crate::host::StubHost, ).unwrap();

        // Zone change clears designation with zero dangling refs.
        let moved = state.move_object(&crate::host::StubHost, adventure, Zone::Hand, None).unwrap();
        assert_ne!(moved, adventure);
        assert!(state.exile_designation(adventure).is_none());
        assert!(state.exile_designation(moved).is_none());
        state.validate_play_permissions(&crate::host::StubHost, ).unwrap();

        // Elimination clears all remaining designations for that player.
        state.forget_player_play_permissions(alice);
        assert!(state.play_permissions.exile_designations.is_empty());
        state.validate_play_permissions(&crate::host::StubHost, ).unwrap();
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
        state.validate_play_permissions(&crate::host::StubHost, ).unwrap();

        // Cleanup expires Mayhem while keeping non-Mayhem graveyard permissions.
        state.expire_play_permissions_at_cleanup(alice, 2);
        assert!(state.graveyard_cast_designation(c_mayhem).is_none());
        assert!(state.has_live_escape(alice, c_escape));
        assert!(state.has_live_flashback(alice, c_flashback));

        // Moving out of graveyard clears designation cleanly.
        let moved = state.move_object(&crate::host::StubHost, c_flashback, Zone::Stack, Some(alice)).unwrap();
        assert_ne!(moved, c_flashback);
        assert!(state.graveyard_cast_designation(c_flashback).is_none());
        state.validate_play_permissions(&crate::host::StubHost, ).unwrap();

        state.forget_player_play_permissions(alice);
        assert!(state.play_permissions.graveyard_designations.is_empty());
        state.validate_play_permissions(&crate::host::StubHost, ).unwrap();
    }

    #[test]
    fn temporary_cast_locks_check_face_seat_and_cleanup() {
        let mut state = super::super::tests::match_state(304, 2);
        let alice = SeatId(0);
        let bob = SeatId(1);
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = alice;
        state.scheduler.turn.step = Step::PrecombatMain;
        state.engage_noncreature_cast_lock_this_turn(bob);
        assert!(!state.play_permissions.is_default());
        assert!(!state.casting_locked_for_face(alice, false));
        assert!(!state.casting_locked_for_face(bob, true));
        assert!(state.casting_locked_for_face(bob, false));
        state.engage_spell_cast_lock_this_turn(bob);
        assert!(state.casting_locked_for_face(bob, true));
        state.expire_play_permissions_at_cleanup(alice, 1);
        assert!(!state.casting_locked_for_face(bob, true));
        assert!(!state.casting_locked_for_face(bob, false));
    }

    #[test]
    fn graveyard_play_with_exile_expires_and_snapshot_rejects_stale_authority() {
        let mut state = super::super::tests::match_state(304, 2);
        let actor = SeatId(0);
        state.scheduler.turn.number = 3;
        state.scheduler.turn.active = SeatId(1);
        state.scheduler.turn.step = Step::PrecombatMain;
        state.grant_graveyard_play_with_exile(actor).unwrap();
        assert!(state.graveyard_exile_this_turn(actor));
        assert!(!state.graveyard_exile_this_turn(SeatId(1)));
        assert!(!state.play_permissions.is_default());
        let wire = serde_json::to_string(&state.play_permissions).unwrap();
        state.play_permissions = serde_json::from_str(&wire).unwrap();
        state.validate_play_permissions(&crate::host::StubHost, ).unwrap();
        state.scheduler.turn.number = 4;
        assert!(!state.graveyard_exile_this_turn(actor));
        assert!(state.validate_play_permissions(&crate::host::StubHost, ).is_err());
        state.scheduler.turn.number = 3;
        state.expire_play_permissions_at_cleanup(SeatId(1), 1);
        assert!(!state.graveyard_exile_this_turn(actor));
        state.grant_graveyard_play_with_exile(actor).unwrap();
        state.forget_player_play_permissions(actor);
        assert!(!state.graveyard_exile_this_turn(actor));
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
            .grant_resolution_graveyard_cast(alice, opp_card, true, false, true, true, false, false)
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

    #[test]
    fn resolution_free_cast_lifecycle_hand_and_command() {
        let mut state = super::super::tests::match_state(305, 2);
        let alice = SeatId(0);
        let bob = SeatId(1);
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = alice;
        state.scheduler.turn.step = Step::PrecombatMain;
        let hand_card = state
            .insert_card(
                FixtureCard {
                    definition: "fixture-definition".into(),
                    owner: alice,
                    controller: alice,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap();
        let cmdr = state
            .insert_card(
                FixtureCard {
                    definition: "fixture-definition".into(),
                    owner: alice,
                    controller: alice,
                    zone: Zone::Command,
                    tapped: false,
                    commander: true,
                },
                ObjectKind::Card,
            )
            .unwrap();
        assert!(state.grant_resolution_free_cast(bob, hand_card, Zone::Hand).is_err());
        state
            .grant_resolution_free_cast(alice, hand_card, Zone::Hand)
            .unwrap();
        state
            .grant_resolution_free_cast(alice, cmdr, Zone::Command)
            .unwrap();
        assert!(state.resolution_free_cast(alice, hand_card).is_some());
        assert!(state.resolution_free_cast(alice, cmdr).is_some());
        assert!(state.consume_resolution_free_cast(alice, hand_card).is_some());
        assert!(state.resolution_free_cast(alice, hand_card).is_none());
        state.expire_play_permissions_at_cleanup(alice, 1);
        assert!(state.resolution_free_cast(alice, cmdr).is_none());
    }
}
