#![cfg(test)]
//! Minimal `EffectsRulesHost` implementation used solely by unit tests in
//! `np-rules-effects-rules`.

use np_card_program::artifacts::quantity::{PublicCondition, QueryQuantity};
use np_card_program::artifacts::{AbilityDefinition, CardDefinition, ObjectPredicate, TargetRequirement};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::combat::declaration_rules::DeclarationRestriction;
use np_rules_state_data::events::{
    Event, EventError, EventId, EventKind, TriggerContext, TriggerSpec,
};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{Card, FaceState, ObjectRef, SeatId, State};
use np_rules_state_data::wire::{Error, Target};

use crate::host::{AttachmentLink, EffectsRulesHost, MatchContext, ReadStage};

pub(crate) struct TestHost;

impl EffectsRulesHost for TestHost {
    fn commit_resolved_counters(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _legs: Vec<crate::host::ResolvedCounterLeg>,
    ) -> Result<Vec<crate::host::CounterReceipt>, Error> {
        Ok(Vec::new())
    }
    fn current_characteristics(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error> {
        Ok(None)
    }
    fn printed_mana_value(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _object: ObjectRef,
    ) -> Result<Option<u32>, Error> {
        Ok(None)
    }
    fn layers_matches(
        &self,
        _facts: &CharacteristicFacts,
        _predicate: &ObjectPredicate,
        _context: MatchContext,
    ) -> bool {
        false
    }
    fn layers_matches_with_state(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _card: &Card,
        _facts: &CharacteristicFacts,
        _predicate: &ObjectPredicate,
        _context: MatchContext,
    ) -> bool {
        false
    }
    fn layers_select_battlefield(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _predicate: &ObjectPredicate,
        _context: MatchContext,
    ) -> Result<Vec<ObjectRef>, Error> {
        Ok(Vec::new())
    }
    fn component_ability_active(
        &self,
        _state: &State,
        _card: &Card,
        _definition: &CardDefinition,
        _ability_id: &str,
    ) -> bool {
        true
    }
    fn active_source_abilities<'a>(
        &self,
        _state: &'a State,
        _catalog: &'a Catalog,
        _object: ObjectRef,
    ) -> Result<Option<crate::host::ActiveAbilities<'a>>, Error> {
        Ok(None)
    }
    fn public_condition_holds(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _condition: &PublicCondition,
        _context: MatchContext,
        _amount: Option<i32>,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn read_quantity(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _quantity: &QueryQuantity,
        _context: MatchContext,
        _stage: ReadStage,
    ) -> Result<Option<i32>, Error> {
        Ok(None)
    }
    fn grant_throne_hexproof(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _target: ObjectRef,
        _player: SeatId,
    ) -> Result<(), Error> {
        Ok(())
    }
    fn event_at<'a>(&self, state: &'a State, event: EventId) -> Option<&'a Event> {
        state.events.journal.iter().find(|row| row.id == event)
    }
    fn emit(&self, state: &mut State, kind: EventKind) -> Result<EventId, EventError> {
        let prev = state
            .events
            .journal
            .last()
            .map_or(state.events.prefix_through, |e| e.id);
        let id = EventId(prev.0 + 1);
        state.events.journal.push(Event {
            id,
            cause: None,
            kind,
        });
        Ok(id)
    }
    fn emit_caused(
        &self,
        state: &mut State,
        cause: EventId,
        kind: EventKind,
    ) -> Result<EventId, EventError> {
        let prev = state
            .events
            .journal
            .last()
            .map_or(state.events.prefix_through, |e| e.id);
        let id = EventId(prev.0 + 1);
        state.events.journal.push(Event {
            id,
            cause: Some(cause),
            kind,
        });
        Ok(id)
    }
    fn events_after<'a>(&self, state: &'a State, cursor: EventId) -> &'a [Event] {
        let idx = state.events.journal.partition_point(|e| e.id <= cursor);
        &state.events.journal[idx..]
    }
    fn tail(&self, state: &State) -> EventId {
        state
            .events
            .journal
            .last()
            .map_or(state.events.prefix_through, |e| e.id)
    }
    fn publish_transformation(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _before: CharacteristicFacts,
        _from_face: FaceState,
        _cause: Option<EventId>,
    ) -> Result<(), EventError> {
        unreachable!("TestHost::publish_transformation")
    }
    fn validate_selected_tap_payment(
        &self,
        _state: &State,
        _event: EventId,
        _object: ObjectRef,
        _actor: SeatId,
        _ability: &str,
        _slot: np_card_program::artifacts::cost::CostSlotId,
        _occurrence: u16,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn schedule_trigger(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _clock: np_rules_state_data::effects::delayed::DelayClock,
        _spec: TriggerSpec,
        _cause: EventId,
    ) -> Result<np_rules_state_data::effects::delayed::DelayedTriggerId, EventError> {
        Ok(np_rules_state_data::effects::delayed::DelayedTriggerId(0))
    }
    fn bind_encoded_cipher(
        &self,
        _state: &mut State,
        _creature: ObjectRef,
        _actor: SeatId,
        _choice: EventId,
        _arrival: &np_rules_state_data::events::ZoneArrival,
    ) -> Result<(), np_rules_state_data::state::StateError> {
        Ok(())
    }
    fn valid_cipher_custody(
        &self,
        _state: &State,
        _link: np_rules_state_data::state::ExileLink,
        _choice: EventId,
    ) -> bool {
        false
    }
    fn create_cipher_copy(
        &self,
        _state: &mut State,
        _actor: SeatId,
        _original: ObjectRef,
    ) -> Result<ObjectRef, np_rules_state_data::state::StateError> {
        unreachable!("TestHost::create_cipher_copy")
    }
    fn transform_cohort(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _members: &[ObjectRef],
    ) -> Result<(), np_rules_state_data::state::StateError> {
        Ok(())
    }
    fn install_transformed_entry(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _occurrence: ObjectRef,
    ) -> Result<(), np_rules_state_data::state::StateError> {
        Ok(())
    }
    fn has_waiting_trigger_from(&self, _state: &State, _source: ObjectRef) -> bool {
        false
    }
    fn validate_trigger_receipt(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _trigger: &np_rules_state_data::events::Trigger,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn waiting_triggers_for_source(
        &self,
        _state: &State,
        _source: ObjectRef,
    ) -> Vec<np_rules_state_data::events::Trigger> {
        Vec::new()
    }
    fn move_object_outside(
        &self,
        _state: &mut State,
        _object: ObjectRef,
    ) -> Result<(), np_rules_state_data::state::StateError> {
        Ok(())
    }
    fn publish_library_result(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _actor: SeatId,
        _owner: SeatId,
        _action: np_rules_state_data::events::LibraryActionKind,
        _cause: Option<EventId>,
    ) -> Result<EventId, EventError> {
        Ok(EventId(0))
    }
    fn optional_payment_is_payable(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _cost: &np_card_program::artifacts::instruction::OptionalPaymentCost,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn optional_payment_slots(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _request: &np_rules_state_data::effects::optional_payment::OptionalPaymentRequest,
        _cost: &np_card_program::artifacts::instruction::OptionalPaymentCost,
    ) -> Result<Vec<np_rules_state_data::wire::ChoiceSlot>, Error> {
        Ok(Vec::new())
    }
    fn optional_payment_commit(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _request: &np_rules_state_data::effects::optional_payment::OptionalPaymentRequest,
        _cost: &np_card_program::artifacts::instruction::OptionalPaymentCost,
        _actor: SeatId,
        _selection: &np_rules_state_data::wire::Selection,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn produce_fixed_effect_mana(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _seat: SeatId,
        _bundle: [u32; 6],
    ) -> Result<(), Error> {
        Ok(())
    }
    fn dungeon_announcement(
        &self,
        _state: &State,
        _stack: np_rules_state_data::state::StackId,
    ) -> Option<(EventId, EventId, SeatId, bool)> {
        None
    }
    fn owner_draw_object(
        &self,
        _state: &State,
        _owner: SeatId,
        _event: EventId,
    ) -> Option<(ObjectRef, String, Option<EventId>)> {
        None
    }
    fn pending_trigger_frames<'a>(
        &self,
        _state: &'a State,
    ) -> Vec<&'a np_rules_state_data::events::Trigger> {
        Vec::new()
    }
    fn insert_dungeon_card(
        &self,
        _state: &mut State,
        _definition: &str,
        _owner: SeatId,
    ) -> Result<ObjectRef, np_rules_state_data::state::StateError> {
        unreachable!("TestHost::insert_dungeon_card")
    }
    fn enqueue_discovery_with_multipliers(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _cause: EventId,
        _spec: TriggerSpec,
        _context: TriggerContext,
        _source_damage: Option<np_rules_state_data::events::DamageSource>,
        _multipliable: bool,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn publish_dungeon_completion_observers(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _completed: EventId,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn validate_room_cause(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _cause: EventId,
        _arrival: Option<EventId>,
        _owner: SeatId,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn is_initiative_program(
        &self,
        _catalog: &Catalog,
        _card: &str,
        _ability: Option<&str>,
    ) -> bool {
        false
    }
    fn publish_effect_discard(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _actor: SeatId,
        _owner: SeatId,
        _arrivals: &[np_rules_state_data::events::ZoneArrival],
        _cause: Option<EventId>,
    ) -> Result<Option<EventId>, EventError> {
        Ok(Some(EventId(0)))
    }
    fn commit_ordinary_taps(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _objects: &[ObjectRef],
        _tapped: bool,
        _cause: np_rules_state_data::events::tap::CommittedTapCause,
    ) -> Result<Vec<EventId>, Error> {
        Ok(Vec::new())
    }
    fn draw_and_publish(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _seat: SeatId,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn draws_start(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _actor: SeatId,
        _amount: u32,
    ) -> Result<crate::EffectProgress, Error> {
        Ok(crate::completed(false))
    }
    fn transform_object(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _permanent: ObjectRef,
    ) -> Result<FaceState, Error> {
        unreachable!("TestHost::transform_object")
    }
    fn publish_day_night_observers(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _event: EventId,
    ) -> Result<(), Error> {
        Ok(())
    }
    fn set_battle_protector(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _battle: ObjectRef,
        _protector: SeatId,
    ) -> Result<(), np_rules_state_data::state::StateError> {
        Ok(())
    }
    fn bind_card_exile_links(
        &self,
        _state: &mut State,
        _source: ObjectRef,
        _lifetime: np_rules_state_data::state::ExileLinkLifetime,
        _arrivals: &[np_rules_state_data::events::ZoneArrival],
    ) -> Result<(), np_rules_state_data::state::StateError> {
        Ok(())
    }
    fn exile_object_for_linked_effect(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _proposal: np_rules_state_data::events::ZoneProposal,
        _cause: Option<EventId>,
    ) -> Result<Option<Vec<np_rules_state_data::events::ZoneArrival>>, Error> {
        Ok(Some(Vec::new()))
    }
    fn scry_candidates(
        &self,
        _state: &State,
        _actor: SeatId,
        _count: usize,
    ) -> Result<Vec<ObjectRef>, Error> {
        Ok(Vec::new())
    }
    fn encoded_cipher_copy_source(
        &self,
        _state: &State,
        _link: np_rules_state_data::state::ExileLink,
        _damage: EventId,
        _actor: SeatId,
    ) -> Option<ObjectRef> {
        None
    }
    fn synthetic_token_form<'a>(
        &self,
        _state: &'a State,
        _object: ObjectRef,
    ) -> Option<&'a np_rules_state_data::state::SyntheticTokenForm> {
        None
    }
    fn start_zone_change(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _proposals: Vec<np_rules_state_data::events::ZoneProposal>,
        _options: np_rules_state_data::events::ZoneOptions,
    ) -> Result<crate::EffectProgress, Error> {
        Ok(crate::completed(false))
    }
    fn place_counters(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _target: ObjectRef,
        _counter: np_card_program::artifacts::CounterKind,
        _amount: u32,
    ) -> Result<crate::EffectProgress, Error> {
        Ok(crate::completed(false))
    }
    fn child_cast_declare(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _request: crate::host::ChildRequest,
    ) -> Result<Option<np_rules_state_data::wire::Offer>, Error> {
        Ok(None)
    }
    fn child_cast_cast_declared(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _request: crate::host::ChildRequest,
        _selection: &np_rules_state_data::wire::Selection,
        _grant: &np_rules_state_data::scheduler::NativeDecisionReceipt,
    ) -> Result<(), Error> {
        Ok(())
    }
    fn execute_v4_path(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _path: &np_card_program::artifacts::instruction_path::InstructionPath,
    ) -> Result<crate::EffectProgress, Error> {
        Ok(crate::completed(false))
    }
    fn publish_selected_library_reveal(
        &self,
        _state: &mut State,
        _owner: SeatId,
        _objects: &[ObjectRef],
        _cause: Option<EventId>,
    ) -> Result<Option<EventId>, Error> {
        Ok(None)
    }
    fn shuffle_library_for_effect(
        &self,
        _state: &mut State,
        _owner: SeatId,
        _cause: Option<EventId>,
    ) -> Result<(), Error> {
        Ok(())
    }
    fn commit_zone_change_proposals(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _proposals: Vec<np_rules_state_data::events::ZoneProposal>,
        _options: np_rules_state_data::events::ZoneOptions,
    ) -> Result<Vec<np_rules_state_data::events::ZoneArrival>, Error> {
        Ok(Vec::new())
    }
    fn commit_zone_change_with_demands(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _proposals: Vec<np_rules_state_data::events::ZoneProposal>,
        _options: np_rules_state_data::events::ZoneOptions,
        _demanded: Vec<ObjectRef>,
    ) -> Result<Vec<np_rules_state_data::events::ZoneArrival>, Error> {
        Ok(Vec::new())
    }
    fn allows_permanent_counter_placement(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _facts: &CharacteristicFacts,
        _counter: np_card_program::artifacts::CounterKind,
    ) -> Result<bool, Error> {
        Ok(true)
    }
    fn is_life_gain_prohibited(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _seat: SeatId,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn apply_life_gain(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _seat: SeatId,
        _amount: u32,
        _cause: Option<EventId>,
    ) -> Result<(), Error> {
        Ok(())
    }
    fn apply_life_loss(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _seat: SeatId,
        _amount: u32,
        _cause: Option<EventId>,
    ) -> Result<(), Error> {
        Ok(())
    }
    fn layers_add_eot_modifier(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _objects: &[ObjectRef],
        _granted: Vec<np_card_program::artifacts::continuous::GrantedAbility>,
    ) -> Result<(), Error> {
        Ok(())
    }
    fn layers_active_granted_abilities(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _source: ObjectRef,
    ) -> Result<Vec<np_card_program::artifacts::continuous::GrantedAbility>, Error> {
        Ok(Vec::new())
    }
    fn commit_resolution_mana(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _request: &crate::host::ResolutionManaRequest,
        _selection: &np_rules_state_data::wire::Selection,
    ) -> Result<crate::host::ResolutionPaymentAnswer, Error> {
        Ok(crate::host::ResolutionPaymentAnswer::Declined)
    }
    fn publish_resolution_mana_paid(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _stack: np_rules_state_data::state::StackId,
        _payer: SeatId,
        _spent: np_rules_state_data::state::ManaPool,
        _cause: Option<EventId>,
        _target_spell: Option<np_rules_state_data::state::StackId>,
    ) -> Result<(), Error> {
        Ok(())
    }
    fn historical_spell_targets_match(
        &self,
        _catalog: &Catalog,
        _state: &State,
        _parent: &Event,
        _announcement: EventId,
        _selected: &[Target],
        _expected: &[Target],
    ) -> bool {
        false
    }
    fn restored_target_matches(
        &self,
        _catalog: &Catalog,
        _state: &State,
        _entry: &StackEntry,
        _expected: &[Target],
    ) -> bool {
        false
    }
    fn apnap_order(&self, state: &State) -> Vec<SeatId> {
        state.players.iter().filter(|p| p.in_game).map(|p| p.id).collect()
    }
    fn original_source_transform_cause(
        &self,
        _state: &State,
        _entry: &StackEntry,
    ) -> Option<EventId> {
        None
    }
    fn paid_or_inherited_gift(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Result<Option<SeatId>, Error> {
        Ok(None)
    }
    fn target_is_legal(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _requirement: &TargetRequirement,
        _target: &Target,
        _context: MatchContext,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn uses_native_prepayment_placement(&self, _state: &State) -> bool {
        false
    }
    fn declaration_restrictions(
        &self,
        _state: &State,
        _catalog: &Catalog,
    ) -> Vec<DeclarationRestriction> {
        Vec::new()
    }
    fn scheduler_counter_stack(
        &self,
        _catalog: &Catalog,
        _state: &mut State,
        _entry: &StackEntry,
        _target: np_rules_state_data::state::StackId,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn counter_payment_decline(
        &self,
        _catalog: &Catalog,
        _state: &mut State,
        _entry: &StackEntry,
        _target: np_rules_state_data::state::StackId,
        _exile: bool,
        _record_snapshot: bool,
    ) -> Result<bool, Error> {
        Ok(false)
    }
}
