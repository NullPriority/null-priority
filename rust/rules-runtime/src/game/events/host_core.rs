//! Thin `np-rules-native` callback wiring for [`np_rules_host_events`].

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use np_card_program::artifacts::action_targets::{DeclaredTargetGroup, TargetGroupId};
use np_card_program::artifacts::activation::ActivationSpec;
use np_card_program::artifacts::cost::{CostSlotId, CostSpec, KickerEntryCounterSpec};
use np_card_program::artifacts::{AbilityDefinition, AbilityId, CardDefinition, CardId, ManaCost};
use np_card_program::event_spec::subscriptions::CaseSolveCondition;
use np_rules_combat::combat::PaidUnblockedDeparture;
use np_rules_events_core::host::{
    DelayBoundary as CoreDelayBoundary, DelayCut as CoreDelayCut,
    DelayedRegistration as CoreDelayedRegistration, MatchContext as CoreMatchContext,
};
use np_rules_host_events::callbacks::{EventsHostCallbacks, TurnSnapshot};
use np_rules_host_events::EventsAdapter;
use np_rules_state_data::artifacts::cost::PaidCostReceipt;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::delayed::{DelayClock, DelayedTrigger, DelayedTriggerId};
use np_rules_state_data::events::zone::{ZoneArrival, ZoneOptions, ZoneProposal};
use np_rules_state_data::events::{EventError, EventId, Trigger, TriggerSpec};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::child_cast::ChildQuote;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{Card, ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::{Error, ErrorCode, Target};

use crate::game::effects::delayed;
use crate::game::layers;

#[derive(Clone, Copy, Debug, Default)]
pub(crate) struct RuntimeEventsCallbacks;

#[allow(non_upper_case_globals)]
pub(crate) const RuntimeEventsCoreHost: EventsAdapter<RuntimeEventsCallbacks> =
    EventsAdapter::new(RuntimeEventsCallbacks);

#[inline]
pub(super) fn to_core_match_context(ctx: layers::MatchContext) -> CoreMatchContext {
    np_rules_host_events::host_core::to_core_match_context(ctx)
}

#[inline]
fn from_core_delay_boundary(
    state: &State,
    boundary: CoreDelayBoundary,
) -> Result<delayed::DelayBoundary, EventError> {
    match boundary {
        CoreDelayBoundary::Legacy(clock) => Ok(delayed::DelayBoundary::legacy(clock)),
        CoreDelayBoundary::Actual { event, .. } => delayed::DelayBoundary::actual(state, event),
        CoreDelayBoundary::Attack { event, .. } => delayed::DelayBoundary::attack(state, event),
    }
}

#[inline]
fn invalid_state(err: impl std::fmt::Debug) -> Error {
    Error::new(ErrorCode::InvalidState, format!("{err:?}"))
}

impl EventsHostCallbacks for RuntimeEventsCallbacks {
    type StateHost = crate::game::state::runtime_host::RuntimeStateHost;
    type LayerHost = crate::game::layers::runtime_host::RuntimeLayerHost;
    type CombatHost = crate::game::combat::runtime_host::RuntimeCombatHost;

    fn state_host(&self) -> &Self::StateHost {
        &crate::game::state::runtime_host::RuntimeStateHost
    }

    fn layer_host(&self) -> &'static Self::LayerHost {
        &crate::game::layers::runtime_host::RuntimeLayerHost
    }

    fn combat_host(&self) -> &Self::CombatHost {
        &crate::game::combat::runtime_host::RuntimeCombatHost
    }

    // -- actions --
    fn actions_uses_native_mana_receipts(&self, state: &State) -> bool {
        crate::game::actions::uses_native_mana_receipts(state)
    }

    fn actions_uses_native_prepayment_placement(&self, state: &State) -> bool {
        crate::game::actions::uses_native_prepayment_placement(state)
    }

    fn actions_validate_cast_method_receipt(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        ability: &AbilityDefinition,
        origin: Zone,
    ) -> Result<(), Error> {
        crate::game::actions::cast_paths::validate_cast_method_receipt(
            state, catalog, entry, ability, origin,
        )
    }

    fn actions_graveyard_flashback_validate_history(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<(), EventError> {
        crate::game::actions::graveyard_flashback::validate_history(state, catalog)
    }

    fn actions_disguise_arrival(&self, state: &State, permanent: ObjectRef) -> Option<EventId> {
        crate::game::actions::disguise::arrival(state, permanent)
    }

    fn actions_disguise_is_disguised_spell(&self, entry: &StackEntry) -> bool {
        crate::game::actions::disguise::is_disguised_spell(entry)
    }

    fn actions_disguise_turn_price(&self, definition: &CardDefinition) -> Option<ManaCost> {
        crate::game::actions::disguise::turn_price(definition)
    }

    fn actions_disguise_reveal_current(
        &self,
        state: &mut State,
        departing: Option<&[SeatId]>,
    ) -> Result<(), EventError> {
        crate::game::actions::disguise::reveal_current(state, departing)
            .map_err(EventError::Dependency)
    }

    fn actions_sneak_is_cast(&self, entry: &StackEntry) -> bool {
        crate::game::actions::sneak::is_cast(entry)
    }

    fn actions_sneak_proof(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<Option<PaidUnblockedDeparture>, Error> {
        crate::game::actions::sneak::proof(state, entry).map(|opt| {
            opt.map(|p| PaidUnblockedDeparture {
                attacker: p.attacker,
                combat: p.combat,
                aim: p.aim,
                cause: p.cause,
            })
        })
    }

    fn actions_apply_global_activation_cost_modifiers(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        spec: &ActivationSpec,
        base: ManaCost,
        declared_targets: Option<&[ObjectRef]>,
    ) -> Result<ManaCost, Error> {
        crate::game::actions::activation::apply_global_activation_cost_modifiers(
            &crate::game::actions::hosts::RuntimeCastingHost,
            state,
            catalog,
            actor,
            source,
            spec,
            base,
            declared_targets,
        )
    }

    fn actions_is_temporary_black_mana_ability(&self, card: &Card, ability: &AbilityId) -> bool {
        crate::game::actions::activation::is_temporary_black_mana_ability(card, ability)
    }

    fn actions_synthesized_intrinsic_mana_ability(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
        ability: &str,
    ) -> Option<AbilityDefinition> {
        let read = layers::CharacteristicRead::new(state, catalog);
        crate::game::actions::activation::synthesized_intrinsic_mana_ability(&read, card, ability)
            .ok()
            .flatten()
    }

    fn actions_synthesized_intrinsic_mana_abilities(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
    ) -> Vec<AbilityDefinition> {
        let read = layers::CharacteristicRead::new(state, catalog);
        crate::game::actions::activation::synthesized_intrinsic_mana_abilities(&read, card)
            .unwrap_or_default()
    }

    fn actions_bound_group<'a>(
        &self,
        groups: &[DeclaredTargetGroup],
        targets: &'a [Target],
        group: TargetGroupId,
    ) -> Result<&'a [Target], Error> {
        crate::game::actions::bound_group(groups, targets, group)
    }

    // -- effects --
    fn effects_cause(&self, entry: &StackEntry) -> Option<EventId> {
        crate::game::effects::cause(entry)
    }

    fn effects_granted_definition<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Option<&'a AbilityDefinition> {
        crate::game::effects::granted_definition(catalog, entry)
    }

    fn effects_is_case(&self, catalog: &Catalog, card: &Card) -> bool {
        crate::game::effects::cases::is_case(catalog, card)
    }

    fn effects_case_solve_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        controller: SeatId,
        condition: CaseSolveCondition,
    ) -> Result<bool, Error> {
        crate::game::effects::cases::solve_condition_holds(
            state, catalog, source, controller, condition,
        )
        .map_err(invalid_state)
    }

    fn effects_cipher_authorizes_copy_cast_move(
        &self,
        state: &State,
        catalog: &Catalog,
        proposal: &ZoneProposal,
        creation: EventId,
    ) -> bool {
        crate::game::effects::cipher::authorizes_copy_cast_move(state, catalog, proposal, creation)
    }

    fn effects_cipher_validate_trigger(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
    ) -> Result<(), Error> {
        crate::game::effects::cipher::validate_trigger(state, catalog, trigger)
            .map_err(invalid_state)
    }

    fn effects_day_night_enters_on_night_face(
        &self,
        state: &State,
        catalog: &Catalog,
        definition: &CardId,
        face_down: bool,
    ) -> bool {
        crate::game::effects::day_night::enters_on_night_face(state, catalog, definition, face_down)
    }

    fn effects_day_night_on_entry(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        event: EventId,
    ) -> Result<(), Error> {
        crate::game::effects::day_night::on_entry(state, catalog, object, event)
            .map_err(invalid_state)
    }

    fn effects_reconcile_static_ascend(
        &self,
        catalog: &Catalog,
        state: &mut State,
    ) -> Result<(), Error> {
        crate::game::effects::designations::reconcile_static_ascend(catalog, state)
    }

    fn effects_earthbend_record_zone_arrivals(&self, state: &mut State, arrivals: &[ZoneArrival]) {
        crate::game::effects::earthbend::record_zone_arrivals(state, arrivals)
    }

    fn effects_reconcile_attached_source_control(
        &self,
        state: &mut State,
        catalog: &Catalog,
        source: ObjectRef,
        cause: EventId,
    ) -> Result<(), Error> {
        crate::game::effects::gain_control::reconcile_attached_source_control(
            state, catalog, source, cause,
        )
    }

    fn effects_reconcile_departed_attachment_control(
        &self,
        state: &mut State,
        catalog: &Catalog,
        arrivals: &[ZoneArrival],
    ) -> Result<(), Error> {
        crate::game::effects::gain_control::reconcile_departed_attachment_control(
            state, catalog, arrivals,
        )
        .map(|_| ())
    }

    fn effects_spell_names_record_cast(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
    ) -> Result<(), Error> {
        crate::game::effects::spell_names::record_cast(state, catalog, event).map(|_| ())
    }

    fn effects_effective_tap_mana_multiplier(
        &self,
        state: &State,
        controller: SeatId,
        is_basic_land: bool,
        _excluded: &[ObjectRef],
    ) -> Result<u32, Error> {
        crate::game::effects::static_permissions::effective_tap_mana_multiplier(
            state,
            controller,
            is_basic_land,
            &[],
        )
    }

    fn effects_temporary_activation_active(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Vec<AbilityDefinition>, Error> {
        crate::game::effects::temporary_activation::active(state, catalog, object)
            .map(|abilities| abilities.into_iter().cloned().collect())
    }

    fn effects_throne_validate_entry_option(
        &self,
        state: &State,
        catalog: &Catalog,
        options: &ZoneOptions,
        proposals: &[ZoneProposal],
    ) -> Result<(), Error> {
        crate::game::effects::throne::validate_entry_option(state, catalog, options, proposals)
    }

    // -- delayed triggers --
    fn delayed_valid_created_token_group(
        &self,
        state: &State,
        spec: &TriggerSpec,
        cause: EventId,
        referred: &[ObjectRef],
    ) -> bool {
        delayed::valid_created_token_group(state, spec, cause, referred)
    }

    fn delayed_prepare_actual_boundary(
        &self,
        state: &State,
        event: EventId,
    ) -> Result<CoreDelayBoundary, EventError> {
        let boundary = delayed::DelayBoundary::actual(state, event)?;
        let turn = crate::game::scheduler::turn(state);
        Ok(CoreDelayBoundary::Actual {
            event,
            turn: turn.number,
            cleanup: turn.step == crate::game::scheduler::Step::Cleanup,
            clock: boundary.clock(),
        })
    }

    fn delayed_prepare_attack_boundary(
        &self,
        state: &State,
        event: EventId,
    ) -> Result<CoreDelayBoundary, EventError> {
        let boundary = delayed::DelayBoundary::attack(state, event)?;
        let turn = crate::game::scheduler::turn(state);
        let clock = boundary
            .clock()
            .ok_or(EventError::Invalid("attack boundary lacks its clock"))?;
        Ok(CoreDelayBoundary::Attack {
            event,
            turn: turn.number,
            clock,
        })
    }

    fn delayed_prepare_cut(
        &self,
        state: &State,
        rows: &[DelayedTrigger],
        boundary: CoreDelayBoundary,
    ) -> Result<CoreDelayCut, EventError> {
        let native = from_core_delay_boundary(state, boundary)?;
        let cut = delayed::prepare_cut(state, rows, native)?;
        Ok(CoreDelayCut {
            rows: cut.rows,
            fired: cut.fired,
        })
    }

    fn delayed_prepare_spell_cast_cut(
        &self,
        state: &State,
        rows: &[DelayedTrigger],
        cast_event: EventId,
        turn: u64,
        caster: SeatId,
        facts: &CharacteristicFacts,
    ) -> Result<CoreDelayCut, EventError> {
        let cut = delayed::prepare_spell_cast_cut(state, rows, cast_event, turn, caster, facts)?;
        Ok(CoreDelayCut {
            rows: cut.rows,
            fired: cut.fired,
        })
    }

    fn delayed_prepare_arrival_cut(
        &self,
        state: &State,
        rows: &[DelayedTrigger],
        event: EventId,
    ) -> Result<(CoreDelayCut, Option<ObjectRef>), EventError> {
        let (cut, subject) = delayed::prepare_arrival_cut(state, rows, event)?;
        Ok((
            CoreDelayCut {
                rows: cut.rows,
                fired: cut.fired,
            },
            subject,
        ))
    }

    fn delayed_new_registered(
        &self,
        state: &State,
        id: DelayedTriggerId,
        clock: DelayClock,
        spec: TriggerSpec,
        cause: EventId,
        registration: CoreDelayedRegistration,
        exact_linked: bool,
    ) -> Result<DelayedTrigger, EventError> {
        DelayedTrigger::registered(
            state,
            id,
            clock,
            spec,
            cause,
            delayed::DelayedRegistration {
                repetition: registration.repetition,
                expires_turn: registration.expires_turn,
                referred: registration.referred,
            },
            exact_linked,
        )
    }

    fn delayed_new_legacy(
        &self,
        id: DelayedTriggerId,
        clock: DelayClock,
        spec: TriggerSpec,
        cause: EventId,
    ) -> DelayedTrigger {
        DelayedTrigger::legacy(id, clock, spec, cause)
    }

    fn delayed_validate_receipt(
        &self,
        delay: &DelayedTrigger,
        last_event: EventId,
    ) -> Result<(), EventError> {
        delay.validate_receipt(last_event)
    }

    fn delayed_proves_firing(
        &self,
        delay: &DelayedTrigger,
        state: &State,
        boundary: EventId,
        clock: DelayClock,
    ) -> bool {
        delay.proves_firing(state, boundary, clock)
    }

    fn delayed_proves_spell_cast_firing(
        &self,
        delay: &DelayedTrigger,
        state: &State,
        boundary: EventId,
        clock: DelayClock,
        referred: &[ObjectRef],
    ) -> bool {
        delay.proves_spell_cast_firing(state, boundary, clock, referred)
    }

    fn delayed_proves_arrival_firing(
        &self,
        state: &State,
        delay: &DelayedTrigger,
        boundary: EventId,
        referred: &[ObjectRef],
    ) -> bool {
        delayed::proves_arrival_firing(state, delay, boundary, referred)
    }

    fn delayed_valid_reanimation_cut(&self, delay: &DelayedTrigger, state: &State) -> bool {
        delay.valid_reanimation_cut(state)
    }

    // -- scheduler --
    fn scheduler_apnap_order(&self, state: &State) -> Vec<SeatId> {
        crate::game::scheduler::apnap_order(state)
    }

    fn scheduler_active_player(&self, state: &State) -> SeatId {
        crate::game::scheduler::active_player(state)
    }

    fn scheduler_turn(&self, state: &State) -> TurnSnapshot {
        let t = crate::game::scheduler::turn(state);
        TurnSnapshot {
            number: t.number,
            step: t.step,
        }
    }

    fn scheduler_pending_trigger_frames<'a>(&self, state: &'a State) -> Vec<&'a Trigger> {
        crate::game::scheduler::pending_trigger_frames(state).collect()
    }

    fn scheduler_original_trigger_cause(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<EventId, Error> {
        crate::game::scheduler::placement::original_trigger_cause(state, entry)
    }

    fn scheduler_miracle_is_permission(&self, ability: &AbilityDefinition) -> bool {
        crate::game::scheduler::miracle::is_permission(ability)
    }

    fn scheduler_miracle_permission_ability_id<'a>(
        &self,
        catalog: &'a Catalog,
        card: &str,
    ) -> Option<&'a str> {
        crate::game::scheduler::miracle::permission(catalog, card).map(|ability| ability.id.as_str())
    }

    fn scheduler_miracle_revealed(
        &self,
        state: &State,
        controller: SeatId,
        source: ObjectRef,
        card: &str,
        cause: EventId,
    ) -> bool {
        crate::game::scheduler::miracle::revealed(state, controller, source, card, cause)
    }

    fn scheduler_miracle_validate_trigger(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
    ) -> Result<(), Error> {
        crate::game::scheduler::miracle::validate_trigger(state, catalog, trigger)
            .map_err(invalid_state)
    }

    fn scheduler_suspend_is_permission(&self, ability: &AbilityDefinition) -> bool {
        crate::game::scheduler::suspend::is_permission(ability)
    }

    fn scheduler_suspend_permission<'a>(
        &self,
        catalog: &'a Catalog,
        definition: &str,
    ) -> Option<&'a AbilityDefinition> {
        crate::game::scheduler::suspend::permission(catalog, definition)
    }

    fn scheduler_suspend_upkeep_candidates(
        &self,
        state: &State,
        active: SeatId,
    ) -> Vec<(ObjectRef, u32)> {
        crate::game::scheduler::suspend::upkeep_candidates(state, active)
    }

    fn scheduler_suspend_validate_trigger(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
    ) -> Result<(), Error> {
        crate::game::scheduler::suspend::validate_trigger(state, catalog, trigger)
            .map_err(invalid_state)
    }

    fn scheduler_cascade_discover(
        &self,
        state: &mut State,
        catalog: &Catalog,
        cast: EventId,
    ) -> Result<(), Error> {
        crate::game::scheduler::cascade::discover(state, catalog, cast).map_err(invalid_state)
    }

    fn scheduler_cascade_is_trigger(&self, trigger: &Trigger) -> bool {
        crate::game::scheduler::cascade::is_trigger(trigger)
    }

    fn scheduler_cascade_validate_trigger(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
    ) -> Result<(), Error> {
        crate::game::scheduler::cascade::validate_trigger(state, catalog, trigger)
            .map_err(invalid_state)
    }

    fn scheduler_permits_foreign_exile_placement(
        &self,
        quote: &ChildQuote,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        actor: SeatId,
    ) -> bool {
        quote.permits_foreign_exile_placement(state, catalog, source, actor)
    }

    // -- artifacts::cost --
    fn artifacts_kicker_counters_for(
        &self,
        spec: &KickerEntryCounterSpec,
        receipt: &PaidCostReceipt,
        cost: Option<&CostSpec>,
    ) -> Result<u32, Error> {
        spec.counters_for(receipt, cost)
    }

    fn artifacts_paid_cost_validate_for(
        &self,
        receipt: &PaidCostReceipt,
        cost: Option<&CostSpec>,
    ) -> Result<(), Error> {
        receipt.validate_for(cost)
    }

    fn artifacts_paid_cost_checked_addon_count(
        &self,
        receipt: &PaidCostReceipt,
        cost: Option<&CostSpec>,
        slot: CostSlotId,
    ) -> Result<u32, Error> {
        receipt.checked_addon_count(cost, slot)
    }
}
