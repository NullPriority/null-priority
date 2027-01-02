#![cfg(test)]
//! Minimal `#[cfg(test)]` stub implementation of [`EventsDomainsHost`] for unit tests
//! that do not require the full `np-rules-native` runtime.

use crate::events::damage::PreventionAftermath;
use crate::events::{
    CommittedTapCause, CounterAmountUpdate, DamageSource, DepartureCause, DepartureDemand,
    DepartureReceipt, DrawFacts, DrawMode, EventError, EventId, EventKind, EventTimeStamp,
    PaidDepartureKind, Trigger, TriggerContext, TriggerSpec, ZoneArrival, ZoneContinuation,
    ZoneDraft, ZoneOptions, ZoneProgress, ZoneProposal,
};
use crate::game::artifacts::cost::CostSpec;
use crate::game::artifacts::{
    AbilityDefinition, AbilityId, CardType, Catalog, CounterKind, ManaColor, ObjectPredicate,
    QueryQuantity,
};
use crate::game::layers::CharacteristicFacts;
use crate::game::state::{Card, ObjectRef, SeatId, State};
use crate::game::wire::Error;
use crate::host::{ActiveAbilities, AttachmentLink, EventsDomainsHost, MatchContext, ReadStage};
use np_card_program::artifacts::quantity::PublicCondition;
use np_card_program::event_spec::Timing;
use np_rules_state_data::events::modifiers::ScopedPreventionRule;

#[derive(Default)]
pub(crate) struct StubHost;

impl EventsDomainsHost for StubHost {
    fn emit(&self, state: &mut State, kind: EventKind) -> Result<EventId, EventError> {
        crate::events::emit(state, kind)
    }
    fn emit_caused(
        &self,
        state: &mut State,
        cause: EventId,
        kind: EventKind,
    ) -> Result<EventId, EventError> {
        crate::events::emit_caused(state, cause, kind)
    }
    fn event_time(&self, _state: &State, _id: EventId) -> Option<EventTimeStamp> {
        None
    }
    fn emit_optional_cause(
        &self,
        state: &mut State,
        cause: Option<EventId>,
        kind: EventKind,
    ) -> Result<EventId, EventError> {
        match cause {
            Some(c) => crate::events::emit_caused(state, c, kind),
            None => crate::events::emit(state, kind),
        }
    }
    fn require_live_seat(&self, state: &State, seat: SeatId) -> Result<(), EventError> {
        use crate::data_ext::StateDataExt;
        state.require_live_seat(seat, "seat is out of the game").map(|_| ()).map_err(EventError::State)
    }
    fn require_optional_cause(
        &self,
        _state: &State,
        _cause: Option<EventId>,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn require_nonzero_event(&self, id: EventId) -> Result<(), EventError> {
        if id.0 == 0 {
            Err(EventError::Invalid("event id must be nonzero"))
        } else {
            Ok(())
        }
    }
    fn departure(&self, state: &State, object: ObjectRef) -> Option<DepartureReceipt> {
        crate::events::departure(state, object).cloned()
    }
    fn paid_departure(
        &self,
        _state: &State,
        _object: ObjectRef,
        _departure_event: EventId,
        _actor: SeatId,
        _ability: &str,
        _slot: crate::game::artifacts::cost::CostSlotId,
        _kind: PaidDepartureKind,
    ) -> Result<DepartureReceipt, EventError> {
        Err(EventError::Unsupported("StubHost::paid_departure"))
    }
    fn paid_selected_departure(
        &self,
        _state: &State,
        _object: ObjectRef,
        _departure_event: EventId,
        _actor: SeatId,
        _ability: &str,
        _slot: crate::game::artifacts::cost::CostSlotId,
        _occurrence: u16,
        _kind: PaidDepartureKind,
    ) -> Result<DepartureReceipt, EventError> {
        Err(EventError::Unsupported("StubHost::paid_selected_departure"))
    }
    fn move_zone_for_cost(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _proposal: ZoneProposal,
        _cause: DepartureCause,
        _demand: DepartureDemand,
    ) -> Result<ZoneArrival, EventError> {
        Err(EventError::Unsupported("StubHost::move_zone_for_cost"))
    }
    fn prepare_zone_with_options(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _proposals: Vec<ZoneProposal>,
        _options: ZoneOptions,
    ) -> Result<ZoneProgress, EventError> {
        Err(EventError::Unsupported("StubHost::prepare_zone_with_options"))
    }
    fn commit_zone_change_with_demands(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _draft: ZoneDraft,
        _demands: std::collections::BTreeMap<ObjectRef, DepartureDemand>,
    ) -> Result<Vec<ZoneArrival>, EventError> {
        Err(EventError::Unsupported("StubHost::commit_zone_change_with_demands"))
    }
    fn publish_exile_draw_permissions(
        &self,
        _state: &mut State,
        _seat: SeatId,
        _arrivals: &[ZoneArrival],
        _cause: Option<EventId>,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn validate_zone_continuation(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _continuation: &ZoneContinuation,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn damage_source_for_object(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _object: ObjectRef,
    ) -> Result<DamageSource, EventError> {
        Err(EventError::Unsupported("StubHost::damage_source_for_object"))
    }
    fn discover_life(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _event: EventId,
        _seat: SeatId,
        _direction: np_card_program::artifacts::trigger::LifeDirection,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn discover_counter_placed(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _event: EventId,
        _object: ObjectRef,
        _counter: &str,
        _amount: u32,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn discover_counter_removed(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _event: EventId,
        _object: ObjectRef,
        _counter: &str,
        _amount: u32,
        _before: u32,
        _after: u32,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn commit_ordered_counter_amounts(
        &self,
        _state: &mut State,
        _updates: &[CounterAmountUpdate],
    ) -> Result<(), crate::game::state::StateError> {
        Ok(())
    }
    fn publish_timing_subscribers(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _timing: Timing,
        _context: TriggerContext,
        _cause: EventId,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn publish_committed_draw_with_cause(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _seat: SeatId,
        _mode: DrawMode,
        _cause: Option<EventId>,
    ) -> Result<EventId, EventError> {
        Ok(EventId(0))
    }
    fn publish_first_draw_reveal(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _seat: SeatId,
        _drawn: ObjectRef,
        _cause: EventId,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn enqueue_discoveries(
        &self,
        _state: &mut State,
        _cause: EventId,
        _pending: Vec<(TriggerSpec, TriggerContext, Option<DamageSource>)>,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn validate_trigger_receipt(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _trigger: &Trigger,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn enqueue_suspend(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _object: ObjectRef,
        _cause: EventId,
        _context: TriggerContext,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn active_granted_trigger_programs(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _object: ObjectRef,
    ) -> Result<Vec<AbilityDefinition>, EventError> {
        Ok(Vec::new())
    }
    fn source_programs(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _card: &Card,
    ) -> Result<Option<(String, Vec<AbilityDefinition>)>, EventError> {
        Ok(None)
    }
    fn apnap_ranks(&self, state: &State) -> Vec<(SeatId, usize)> {
        crate::game::scheduler::apnap_order(state)
            .into_iter()
            .enumerate()
            .map(|(i, s)| (s, i))
            .collect()
    }
    fn modifier_active_prevent_all_damage(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _target: Option<ObjectRef>,
    ) -> Result<bool, EventError> {
        Ok(false)
    }
    fn current_characteristics(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error> {
        Ok(None)
    }
    fn active_source_abilities(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _object: ObjectRef,
    ) -> Result<Option<ActiveAbilities>, Error> {
        Ok(None)
    }
    fn active_granted_abilities(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _object: ObjectRef,
    ) -> Result<Vec<AbilityDefinition>, Error> {
        Ok(Vec::new())
    }
    fn ability_available(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _source: ObjectRef,
        _ability: &str,
    ) -> Result<bool, Error> {
        Ok(true)
    }
    fn player_has_protection_from_opponents(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _seat: SeatId,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn select_battlefield(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _predicate: &ObjectPredicate,
        _ctx: MatchContext,
    ) -> Result<Vec<ObjectRef>, Error> {
        Ok(Vec::new())
    }
    fn public_condition_holds(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _condition: &PublicCondition,
        _ctx: MatchContext,
        _subject: Option<ObjectRef>,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn read_quantity_wide(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _quantity: &QueryQuantity,
        _ctx: MatchContext,
        _stage: ReadStage,
    ) -> Result<Option<i64>, Error> {
        Ok(None)
    }
    fn matches_predicate(
        &self,
        _facts: &CharacteristicFacts,
        _predicate: &ObjectPredicate,
        _ctx: MatchContext,
    ) -> bool {
        false
    }
    fn matches_predicate_with_state(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _card: &Card,
        _facts: &CharacteristicFacts,
        _predicate: &ObjectPredicate,
        _ctx: MatchContext,
    ) -> bool {
        false
    }
    fn mana_value_of(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _object: ObjectRef,
    ) -> Result<Option<u32>, Error> {
        Ok(Some(0))
    }
    fn count_controlled_distinct_basic_land_types(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _controller: SeatId,
    ) -> Result<u32, Error> {
        Ok(0)
    }
    fn controller_largest_creature_type_group(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _controller: SeatId,
    ) -> Result<u32, Error> {
        Ok(0)
    }
    fn match_outcome_prohibited(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _seat: SeatId,
        _win: bool,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn protected_from(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _target: ObjectRef,
        _source_colors: &[ManaColor],
        _source_types: &[CardType],
        _source_ref: Option<ObjectRef>,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn current_attackers(&self, _state: &State) -> Vec<ObjectRef> {
        Vec::new()
    }
    fn current_object_attachment(
        &self,
        _state: &State,
        _source: ObjectRef,
    ) -> Result<Option<AttachmentLink>, Error> {
        Ok(None)
    }
    fn apnap_order(&self, state: &State) -> Vec<SeatId> {
        crate::game::scheduler::apnap_order(state)
    }
    fn active_player(&self, state: &State) -> SeatId {
        state.active_player()
    }
    fn reveal_current_disguise(
        &self,
        _state: &mut State,
        _departing: Option<&[SeatId]>,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn reveal_foretold_cards(
        &self,
        _state: &mut State,
        _departing: Option<&[SeatId]>,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn effective_tap_mana_multiplier(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _controller: SeatId,
        _source: ObjectRef,
    ) -> Result<u32, Error> {
        Ok(1)
    }
    fn apply_global_activation_cost_modifiers(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _actor: SeatId,
        _source: ObjectRef,
        _spec: &crate::game::artifacts::activation::ActivationSpec,
        base: crate::game::artifacts::ManaCost,
        _declared_targets: Option<&[ObjectRef]>,
    ) -> Result<crate::game::artifacts::ManaCost, Error> {
        Ok(base)
    }
    fn is_temporary_black_mana_ability(
        &self,
        _state: &State,
        _source: ObjectRef,
        _ability: &AbilityId,
    ) -> bool {
        false
    }
    fn synthesized_intrinsic_mana_ability(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _source: ObjectRef,
        _ability: &str,
    ) -> Option<AbilityDefinition> {
        None
    }
    fn synthesized_intrinsic_mana_abilities(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _source: ObjectRef,
    ) -> Vec<AbilityDefinition> {
        Vec::new()
    }
    fn miracle_permission(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _actor: SeatId,
        _card: ObjectRef,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn temporary_activation_active(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _object: ObjectRef,
    ) -> Result<Vec<AbilityDefinition>, Error> {
        Ok(Vec::new())
    }
    fn gather_with_counter_removals(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _proposals: &[np_rules_state_data::events::damage::DamageProposal],
        _active: &[np_rules_state_data::events::damage::DamageModifier],
    ) -> Result<
        (
            Vec<np_rules_state_data::events::modifiers::CatalogModifier>,
            Vec<(
                np_rules_state_data::events::damage::ModifierId,
                np_rules_state_data::events::damage::CounterRemovalSpec,
            )>,
        ),
        EventError,
    > {
        Ok((Vec::new(), Vec::new()))
    }
    fn gather_prevention_prohibitions(
        &self,
        _state: &State,
        _catalog: &Catalog,
    ) -> Result<
        Vec<(
            SeatId,
            np_card_program::artifacts::damage_rules::PreventionProhibition,
        )>,
        EventError,
    > {
        Ok(Vec::new())
    }
    fn gather_scoped_prevention_prohibitions(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _proposals: &[np_rules_state_data::events::damage::DamageProposal],
        _active: &[np_rules_state_data::events::damage::DamageModifier],
    ) -> Result<Vec<ScopedPreventionRule>, EventError> {
        Ok(Vec::new())
    }
    fn is_goaded_including_attached(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _object: ObjectRef,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn catalog_modifier_matches_with_subtypes(
        &self,
        _provider: &np_rules_state_data::events::modifiers::CatalogModifier,
        _source: DamageSource,
        _combat: bool,
        _target_object: Option<ObjectRef>,
        _target_controller: SeatId,
        _target_is_player: bool,
        _target_types: &[CardType],
        _target_is_snow: bool,
        _target_is_attacking: bool,
        _target_subtypes: &[String],
    ) -> bool {
        false
    }
    fn live_soulbond_partner(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _recipient: ObjectRef,
    ) -> Result<Option<ObjectRef>, Error> {
        Ok(None)
    }
    fn discover_dealt(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _event: EventId,
        _target: np_rules_state_data::events::damage::DamageTarget,
        _combat: bool,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn remove_counters_of_name(
        &self,
        _state: &mut State,
        _object: ObjectRef,
        _name: &str,
        _amount: u32,
    ) -> Result<u32, crate::game::state::StateError> {
        Ok(0)
    }
    fn add_counters(
        &self,
        _state: &mut State,
        _object: ObjectRef,
        _name: &str,
        _amount: u32,
    ) -> Result<u32, crate::game::state::StateError> {
        Ok(0)
    }
    fn mill_with_cause(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _owner: SeatId,
        _count: usize,
        _cause: EventId,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn create_and_publish_tokens(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _controller: SeatId,
        _token: &str,
        _count: usize,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn mark_permanent_activation(
        &self,
        _state: &mut State,
        _object: ObjectRef,
    ) -> Result<(), crate::game::state::StateError> {
        Ok(())
    }
    fn record_activation_use_with_limit(
        &self,
        _state: &mut State,
        _object: ObjectRef,
        _ability: &str,
        _limit: u32,
    ) -> Result<(), crate::game::state::StateError> {
        Ok(())
    }
    fn activation_uses_this_turn(&self, _state: &State, _object: ObjectRef, _ability: &str) -> u32 {
        0
    }
    fn commit_mana_production_state(
        &self,
        _state: &mut State,
        _actor: SeatId,
        _tap_source: Option<ObjectRef>,
        _lots: &[np_game_state::mana::ManaSourceLot],
    ) -> Result<(), crate::game::state::StateError> {
        Ok(())
    }
    fn commit_departed_mana_production(
        &self,
        _state: &mut State,
        _actor: SeatId,
        _lots: &[np_game_state::mana::ManaSourceLot],
        _source: ObjectRef,
        _departure_event: EventId,
    ) -> Result<(), crate::game::state::StateError> {
        Ok(())
    }
    fn exert_permanent(
        &self,
        _state: &mut State,
        _object: ObjectRef,
    ) -> Result<(), crate::game::state::StateError> {
        Ok(())
    }
    fn publish_exerted(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _object: ObjectRef,
        _ability: &str,
    ) -> Result<Option<EventId>, EventError> {
        Ok(None)
    }
    fn bind_mana_production_events(
        &self,
        _state: &mut State,
        _actor: SeatId,
        _first_new_lot: usize,
        _ids: &[EventId],
    ) -> Result<(), crate::game::state::StateError> {
        Ok(())
    }
    fn prohibit_actor_untap(
        &self,
        _state: &mut State,
        _source: ObjectRef,
        _actor: SeatId,
    ) -> Result<(), crate::game::state::StateError> {
        Ok(())
    }
    fn clear_mana_reversibility(
        &self,
        _state: &mut State,
        _actor: SeatId,
    ) -> Result<(), crate::game::state::StateError> {
        Ok(())
    }
    fn mark_source_sacrifice(
        &self,
        draft: &mut ZoneDraft,
        source: ObjectRef,
        controller: SeatId,
    ) -> Result<(), EventError> {
        draft.source_sacrifice = Some((source, controller));
        Ok(())
    }
    fn record_mana_lot(
        &self,
        _state: &mut State,
        _actor: SeatId,
        _lot: np_game_state::mana::ManaSourceLot,
    ) -> Result<(), crate::game::state::StateError> {
        Ok(())
    }
    fn bound_ability_body(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _ability: &str,
    ) -> Option<Vec<np_card_program::artifacts::Operation>> {
        None
    }
    fn bound_group<'a>(
        &self,
        _groups: &[np_card_program::artifacts::action_targets::DeclaredTargetGroup],
        _targets: &'a [np_rules_state_data::wire::Target],
        _group: np_card_program::artifacts::action_targets::TargetGroupId,
    ) -> Result<&'a [np_rules_state_data::wire::Target], Error> {
        Err(np_rules_state_data::wire::Error::new(
            np_rules_state_data::wire::ErrorCode::InvalidState,
            "bound_group is not available on StubHost",
        ))
    }
    fn active_granted_ability_kinds(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _object: ObjectRef,
    ) -> Result<Vec<np_card_program::artifacts::continuous::GrantedAbility>, Error> {
        Ok(Vec::new())
    }
    fn mana_multiplier_factor(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _actor: SeatId,
        _is_basic_land: bool,
        _excluded: &[ObjectRef],
    ) -> Result<u32, Error> {
        Ok(1)
    }
    fn set_tapped(
        &self,
        state: &mut State,
        reference: ObjectRef,
        tapped: bool,
    ) -> Result<(), np_rules_state_data::state::StateError> {
        use crate::data_ext::StateDataExt;
        state.set_tapped(reference, tapped)
    }
}
