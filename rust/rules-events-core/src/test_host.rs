//! Minimal `EventsCoreHost` implementation used solely by `np-rules-events-core` unit tests.

use np_card_program::artifacts::quantity::{PublicCondition, QueryQuantity};
use np_card_program::artifacts::{
    AbilityDefinition, CardDefinition, ControllerRelation, ManaColor, ObjectPredicate,
};
use np_card_program::event_spec::subscriptions::CaseSolveCondition;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::combat::BlockAssignment;
use np_rules_state_data::effects::delayed::{
    DelayClock, DelayedTrigger, DelayedTriggerId,
};
use np_rules_state_data::events::departures::{DepartureReceipt, PrivateZoneLink};
use np_rules_state_data::events::{
    DamageSource, EventError, EventId, EventKind, EventState, ModifierId, NewDamageModifier,
    Trigger, TriggerContext, TriggerSpec,
};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{Card, ObjectRef, SeatId, State, StateError, Zone};
use np_rules_state_data::wire::Error;

use crate::host::{
    AttachmentLink, DelayBoundary, DelayCut, DelayedRegistration, EventsCoreHost, MatchContext,
    ReadStage,
};
use crate::subscriptions::{Observer, Subscription};

pub(crate) struct TestHost;

/// Lightweight characteristic predicate matcher for pure unit tests in this crate.
/// Matches only the pure `CharacteristicFacts` fields carried by test fixtures;
/// full layer/state predicate evaluation remains owned by `rules-layers` / `rules-runtime`.
pub(crate) fn match_facts_for_test(
    facts: &CharacteristicFacts,
    predicate: &ObjectPredicate,
    context: MatchContext,
) -> bool {
    if !predicate.zones.is_empty() && !predicate.zones.contains(&facts.zone) {
        return false;
    }
    if predicate.is_source && context.source != Some(facts.reference) {
        return false;
    }
    if predicate.exclude_source && context.source == Some(facts.reference) {
        return false;
    }
    let controller_ok = match predicate.controller {
        ControllerRelation::Any => true,
        ControllerRelation::ContextController => facts.controller == context.controller,
        ControllerRelation::Opponent => facts.controller != context.controller,
    };
    if !controller_ok {
        return false;
    }
    if !predicate.types_all.iter().all(|ty| facts.types.contains(ty)) {
        return false;
    }
    if !predicate.types_any.is_empty()
        && !predicate.types_any.iter().any(|ty| facts.types.contains(ty))
    {
        return false;
    }
    if predicate.types_none.iter().any(|ty| facts.types.contains(ty)) {
        return false;
    }
    let has_subtype = |expected: &str| {
        facts.all_creature_types
            || facts
                .subtypes
                .iter()
                .any(|sub| sub.eq_ignore_ascii_case(expected))
    };
    if !predicate.subtypes_all.iter().all(|sub| has_subtype(sub)) {
        return false;
    }
    if !predicate.subtypes_any.is_empty()
        && !predicate.subtypes_any.iter().any(|sub| has_subtype(sub))
    {
        return false;
    }
    if let Some(legendary) = predicate.legendary
        && facts.legendary != legendary
    {
        return false;
    }
    if let Some(ref cmp) = predicate.mana_value {
        let Some(mv) = facts.mana_value else {
            return false;
        };
        if !cmp.matches(mv) {
            return false;
        }
    }
    if predicate.owner.is_some() {
        // Without live state, owner filters fail closed.
        return false;
    }
    true
}

impl EventsCoreHost for TestHost {
    fn change_control(
        &self,
        _state: &mut State,
        _permanent: ObjectRef,
        _controller: SeatId,
    ) -> Result<(), StateError> {
        unreachable!("TestHost::change_control")
    }
    fn set_battle_protector(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _arrived: ObjectRef,
        _protector: SeatId,
    ) -> Result<(), StateError> {
        unreachable!("TestHost::set_battle_protector")
    }
    fn card_live_programs<'a>(
        &self,
        definition: &'a CardDefinition,
        _card: &Card,
    ) -> Vec<&'a AbilityDefinition> {
        definition.abilities.iter().collect()
    }
    fn current_characteristics(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error> {
        Ok(None)
    }
    fn layers_matches(
        &self,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: MatchContext,
    ) -> bool {
        match_facts_for_test(facts, predicate, context)
    }
    fn layers_matches_source_facts(
        &self,
        _object: Option<ObjectRef>,
        _controller: SeatId,
        _colors: &[ManaColor],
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
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: MatchContext,
    ) -> bool {
        match_facts_for_test(facts, predicate, context)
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
    fn attachment_flags(&self, _state: &State, _catalog: &Catalog, _card: &Card) -> (bool, bool) {
        (false, false)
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
    fn current_object_attachment(
        &self,
        _state: &State,
        _source: ObjectRef,
    ) -> Result<Option<AttachmentLink>, Error> {
        Ok(None)
    }
    fn attack_scope_receipt(&self, _state: &State) -> Option<EventId> {
        None
    }
    fn effective_blocks(&self, _state: &State) -> Vec<BlockAssignment> {
        Vec::new()
    }
    fn apnap_order(&self, _state: &State) -> Vec<SeatId> {
        Vec::new()
    }
    fn pending_trigger_frames<'a>(&self, _state: &'a State) -> Vec<&'a Trigger> {
        Vec::new()
    }
    fn miracle_permission_ability_id<'a>(&self, _catalog: &'a Catalog, _card: &str) -> Option<&'a str> {
        None
    }
    fn miracle_revealed(
        &self,
        _state: &State,
        _controller: SeatId,
        _source: ObjectRef,
        _card: &str,
        _cause: EventId,
    ) -> bool {
        false
    }
    fn suspend_permission_ability_id<'a>(&self, _catalog: &'a Catalog, _card: &str) -> Option<&'a str> {
        None
    }
    fn cascade_is_trigger(&self, _trigger: &Trigger) -> bool {
        false
    }
    fn is_case(&self, _catalog: &Catalog, _card: &Card) -> bool {
        false
    }
    fn case_solve_condition_holds(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _source: ObjectRef,
        _controller: SeatId,
        _condition: CaseSolveCondition,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn effect_cause(&self, _entry: &StackEntry) -> Option<EventId> {
        None
    }
    fn valid_created_token_group(
        &self,
        _state: &State,
        _spec: &TriggerSpec,
        _cause: EventId,
        _referred: &[ObjectRef],
    ) -> bool {
        false
    }
    fn delayed_prepare_actual_boundary(
        &self,
        _state: &State,
        _event: EventId,
    ) -> Result<DelayBoundary, EventError> {
        unreachable!("TestHost::delayed_prepare_actual_boundary")
    }
    fn delayed_prepare_attack_boundary(
        &self,
        _state: &State,
        _event: EventId,
    ) -> Result<DelayBoundary, EventError> {
        unreachable!("TestHost::delayed_prepare_attack_boundary")
    }
    fn delayed_prepare_cut(
        &self,
        _state: &State,
        _rows: &[DelayedTrigger],
        _boundary: DelayBoundary,
    ) -> Result<DelayCut, EventError> {
        unreachable!("TestHost::delayed_prepare_cut")
    }
    fn delayed_prepare_spell_cast_cut(
        &self,
        _state: &State,
        _rows: &[DelayedTrigger],
        _cast_event: EventId,
        _turn: u64,
        _caster: SeatId,
        _facts: &CharacteristicFacts,
    ) -> Result<DelayCut, EventError> {
        unreachable!("TestHost::delayed_prepare_spell_cast_cut")
    }
    fn delayed_prepare_arrival_cut(
        &self,
        _state: &State,
        _rows: &[DelayedTrigger],
        _event: EventId,
    ) -> Result<(DelayCut, Option<ObjectRef>), EventError> {
        unreachable!("TestHost::delayed_prepare_arrival_cut")
    }
    fn delayed_new_registered(
        &self,
        _state: &State,
        _id: DelayedTriggerId,
        _clock: DelayClock,
        _spec: TriggerSpec,
        _cause: EventId,
        _registration: DelayedRegistration,
        _exact_linked: bool,
    ) -> Result<DelayedTrigger, EventError> {
        unreachable!("TestHost::delayed_new_registered")
    }
    fn delayed_new_legacy(
        &self,
        _id: DelayedTriggerId,
        _clock: DelayClock,
        _spec: TriggerSpec,
        _cause: EventId,
    ) -> DelayedTrigger {
        unreachable!("TestHost::delayed_new_legacy")
    }
    fn delayed_validate_receipt(
        &self,
        _delay: &DelayedTrigger,
        _last_event: EventId,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn delayed_proves_firing(
        &self,
        _delay: &DelayedTrigger,
        _state: &State,
        _boundary: EventId,
        _clock: DelayClock,
    ) -> bool {
        false
    }
    fn delayed_proves_spell_cast_firing(
        &self,
        _delay: &DelayedTrigger,
        _state: &State,
        _boundary: EventId,
        _clock: DelayClock,
        _referred: &[ObjectRef],
    ) -> bool {
        false
    }
    fn delayed_proves_arrival_firing(
        &self,
        _state: &State,
        _delay: &DelayedTrigger,
        _boundary: EventId,
        _referred: &[ObjectRef],
    ) -> bool {
        false
    }
    fn delayed_valid_reanimation_cut(&self, _delay: &DelayedTrigger, _state: &State) -> bool {
        false
    }
    fn validate_graveyard_flashback_history(
        &self,
        _state: &State,
        _catalog: &Catalog,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn validate_remaining_event_state(&self, _events: &EventState) -> Result<(), EventError> {
        Ok(())
    }
    fn validate_remaining_event_timing(
        &self,
        _events: &EventState,
        _committed_turn: u64,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn validate_remaining_event_catalog(
        &self,
        _events: &EventState,
        _catalog: &Catalog,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn validate_remaining_turn_occurrences(&self, _state: &State) -> Result<(), EventError> {
        Ok(())
    }
    fn normalize_legacy_departures(&self, _events: &mut EventState) -> Result<(), EventError> {
        Ok(())
    }
    fn private_zone_link_validate_participants(
        &self,
        _link: &PrivateZoneLink,
        _state: &State,
        _event: EventId,
        _owner: SeatId,
    ) -> bool {
        false
    }
    fn departure<'a>(&self, _state: &'a State, _subject: ObjectRef) -> Option<&'a DepartureReceipt> {
        None
    }
    fn counter_placement_creature_fact(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _arrived: ObjectRef,
    ) -> Result<Option<bool>, EventError> {
        Ok(None)
    }
    fn discover_counter_placed(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _placed: EventId,
        _arrived: ObjectRef,
        _counter: &str,
        _amount: u32,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn is_face_down_or_phased_out_entry(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _arrived: ObjectRef,
    ) -> Result<bool, EventError> {
        Ok(false)
    }
    fn is_inherent_player_speed_trigger(&self, _trigger: &Trigger) -> bool {
        false
    }
    fn put_counter_on_creature_this_turn(
        &self,
        _state: &State,
        _controller: SeatId,
    ) -> Result<bool, EventError> {
        Ok(false)
    }
    fn historical_first_draw(
        &self,
        _state: &State,
        _seat: SeatId,
        _card: ObjectRef,
        _definition_id: &str,
        _draw: EventId,
    ) -> bool {
        false
    }
    fn validate_final_action_mana(
        &self,
        _state: &State,
        _kind: &EventKind,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn damage_source_for_object(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _object: ObjectRef,
    ) -> Result<Option<DamageSource>, EventError> {
        Ok(None)
    }
    fn register_damage_modifier(
        &self,
        _state: &mut State,
        _spec: NewDamageModifier,
    ) -> Result<ModifierId, EventError> {
        unreachable!("TestHost::register_damage_modifier")
    }
    fn publish_hand_disclosure(
        &self,
        _state: &mut State,
        _cause: Option<EventId>,
        _kind: EventKind,
    ) -> Result<EventId, EventError> {
        unreachable!("TestHost::publish_hand_disclosure")
    }
    fn source_programs_for_object(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _card: &Card,
    ) -> Result<Option<(CardDefinition, Vec<AbilityDefinition>)>, EventError> {
        Ok(None)
    }
    fn enqueue_discovery(
        &self,
        _state: &mut State,
        _cause: EventId,
        _spec: TriggerSpec,
        _context: TriggerContext,
        _source_damage: Option<DamageSource>,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn enqueue_discoveries(
        &self,
        _state: &mut State,
        _cause: EventId,
        _items: Vec<(TriggerSpec, TriggerContext, Option<DamageSource>)>,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn publish_timing_subscribers(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _cause: EventId,
        _zones: &[Zone],
        _matcher: &mut dyn FnMut(
            &State,
            &Catalog,
            &Subscription,
            Observer,
        ) -> Result<Option<TriggerContext>, EventError>,
    ) -> Result<(), EventError> {
        Ok(())
    }
}
