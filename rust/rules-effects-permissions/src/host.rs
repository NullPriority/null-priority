//! Object-safe host trait bridging `np-rules-effects-permissions` to
//! `np-rules-host-effects-flow` and runtime layers/events/scheduler callbacks.

use np_card_program::artifacts::instruction::{
    CastPermissionGrant, DelayedFixedObjectAction, ReanimateDelayedDeparture,
};
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::quantity::PublicCondition;
use np_card_program::artifacts::{AbilityDefinition, CardDefinition, ObjectPredicate};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::{
    Event, EventError, EventId, EventKind, TriggerSpec, ZoneOptions, ZoneProposal,
};
use np_rules_state_data::layers::{CharacteristicFacts, PhaseReturn};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{
    AttachmentEffect, Card, ObjectRef, SeatId, State, Zone,
};
use np_rules_state_data::wire::{Error, Offer, Selection};

/// Match context passed to layer predicate/condition evaluators.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct MatchContext {
    pub controller: SeatId,
    pub source: Option<ObjectRef>,
}

/// Active object-to-object attachment link.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct AttachmentLink {
    pub source: ObjectRef,
    pub recipient: ObjectRef,
    pub timestamp: Option<u64>,
    pub effect: Option<AttachmentEffect>,
}

/// Re-exported authoritative child cast authority DTO.
pub use np_rules_state_data::scheduler::child_cast::ChildAuthority;

/// Authoritative bridge DTO for a child cast request matching
/// `np_rules_scheduler_flows::child_cast::ChildRequest`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ChildRequest {
    pub source: ObjectRef,
    pub origin: Zone,
    pub limit: u32,
    pub authority: ChildAuthority,
}

/// Active abilities on a battlefield permanent paired with its registry owner.
#[derive(Clone, Debug)]
pub struct ActiveAbilities<'a> {
    pub registry_owner: &'a CardDefinition,
    pub programs: Vec<&'a AbilityDefinition>,
}

/// Object-safe host interface for `np-rules-effects-permissions`.
pub trait EffectsPermissionsHost {
    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error>;
    fn component_ability_active(
        &self,
        state: &State,
        card: &Card,
        definition: &CardDefinition,
        ability_id: &str,
    ) -> bool;
    fn active_source_abilities<'a>(
        &self,
        state: &'a State,
        catalog: &'a Catalog,
        object: ObjectRef,
    ) -> Result<Option<ActiveAbilities<'a>>, Error>;
    fn public_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        condition: &PublicCondition,
        context: MatchContext,
        amount: Option<i32>,
    ) -> Result<bool, Error>;
    fn current_object_attachment(
        &self,
        state: &State,
        source: ObjectRef,
    ) -> Result<Option<AttachmentLink>, Error>;
    fn event_at<'a>(&self, state: &'a State, event: EventId) -> Option<&'a Event>;
    fn emit(&self, state: &mut State, kind: EventKind) -> Result<EventId, EventError>;
    fn emit_caused(
        &self,
        state: &mut State,
        cause: EventId,
        kind: EventKind,
    ) -> Result<EventId, EventError>;
    fn events_after<'a>(&self, state: &'a State, cursor: EventId) -> &'a [Event];
    fn is_current_turn_discard_arrival(
        &self,
        state: &State,
        actor: SeatId,
        object: ObjectRef,
    ) -> bool;
    fn validate_selected_tap_payment(
        &self,
        state: &State,
        event: EventId,
        object: ObjectRef,
        actor: SeatId,
        ability: &str,
        slot: np_card_program::artifacts::cost::CostSlotId,
        occurrence: u16,
    ) -> Result<(), EventError>;
    fn execute_grant_cast_permission(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        grant: &CastPermissionGrant,
    ) -> Result<crate::EffectProgress, Error>;
    fn schedule_registered_trigger(
        &self,
        state: &mut State,
        catalog: &Catalog,
        clock: np_rules_state_data::effects::delayed::DelayClock,
        spec: TriggerSpec,
        cause: EventId,
        repetition: np_rules_state_data::effects::delayed::DelayRepetition,
        expires_turn: Option<u64>,
        referred: Vec<ObjectRef>,
    ) -> Result<np_rules_state_data::effects::delayed::DelayedTriggerId, EventError>;
    fn commit_effect_phase_out(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        objects: &[ObjectRef],
        phase_return: PhaseReturn,
    ) -> Result<bool, Error>;
    fn destroy_permanent_for_delay(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        object: ObjectRef,
        regeneration: bool,
    ) -> Result<bool, Error>;
    fn register_departure(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        arrival: &np_rules_state_data::events::ZoneArrival,
        departure: np_card_program::artifacts::instruction::ReanimateDelayedDeparture,
    ) -> Result<(), EventError>;
    fn bound_departure(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        action: np_card_program::artifacts::instruction::DelayedFixedObjectAction,
    ) -> Result<ObjectRef, EventError>;
    fn has_spell_cast_lock_this_turn(&self, state: &State, actor: SeatId) -> bool;
    fn grant_resolution_graveyard_cast(
        &self,
        state: &mut State,
        actor: SeatId,
        object: ObjectRef,
        without_mana_cost: bool,
        any_mana_type: bool,
        exile_on_stack_departure: bool,
        lock_further_spells_this_turn: bool,
        allow_land_play: bool,
        face_down: bool,
    ) -> Result<(), Error>;
    fn synthetic_token_form<'a>(
        &self,
        state: &'a State,
        object: ObjectRef,
    ) -> Option<&'a np_rules_state_data::state::SyntheticTokenForm>;
    fn start_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<crate::EffectProgress, Error>;
    fn child_cast_declare(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: ChildRequest,
    ) -> Result<Option<Offer>, Error>;
    fn child_cast_cast_declared(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: ChildRequest,
        selection: &Selection,
        grant: &np_rules_state_data::scheduler::NativeDecisionReceipt,
    ) -> Result<(), Error>;
    fn validate_paid_selected_departure(
        &self,
        state: &State,
        object: ObjectRef,
        event: EventId,
        actor: SeatId,
        ability: &str,
        slot: np_card_program::artifacts::cost::CostSlotId,
        occurrence: u16,
        kind: np_rules_state_data::events::PaidDepartureKind,
    ) -> Result<(), EventError>;
    fn commit_zone_change_proposals(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<Vec<np_rules_state_data::events::ZoneArrival>, Error>;
    fn commit_zone_change_with_demands(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
        demanded: Vec<ObjectRef>,
    ) -> Result<Vec<np_rules_state_data::events::ZoneArrival>, Error>;
}
