//! [`EventsDomainsHost`] implementation on [`EventsAdapter<C>`].

use std::collections::BTreeMap;

use np_card_program::artifacts::action_targets::{DeclaredTargetGroup, TargetGroupId};
use np_card_program::artifacts::activation::ActivationSpec;
use np_card_program::artifacts::continuous::GrantedAbility;
use np_card_program::artifacts::cost::CostSlotId;
use np_card_program::artifacts::damage_rules::PreventionProhibition;
use np_card_program::artifacts::quantity::{PublicCondition, QueryQuantity};
use np_card_program::artifacts::trigger::LifeDirection;
use np_card_program::artifacts::{
    AbilityDefinition, AbilityId, CardType, ManaColor, ManaCost, ObjectPredicate, Operation,
};
use np_card_program::event_spec::Timing;
use np_game_state::mana::ManaSourceLot;
use np_rules_events_core::modifiers::CatalogModifierExt as _;
use np_rules_events_domains::damage::{
    CounterRemovalSpec, DamageModifier, DamageProposal, DamageTarget, ModifierId,
    SourceColorsExt as _,
};
use np_rules_events_domains::events::{
    DepartureCause as DomDepartureCause, DepartureDemand as DomDepartureDemand,
    DrawMode as DomDrawMode, ZoneDraft as DomZoneDraft, ZoneProgress as DomZoneProgress,
};
use np_rules_events_domains::host::{
    ActiveAbilities as DomActiveAbilities, AttachmentLink as DomAttachmentLink, EventsDomainsHost,
    MatchContext as DomMatchContext, ReadStage as DomReadStage,
};
use np_rules_events_zones::events::zone::ZoneProposalExt as _;
use np_rules_layers::CharacteristicFactsExt as _;
use np_rules_state::{
    StateCountersExt2 as _, StateGoadExt as _, StateLibraryPureExt as _, StateManaExt as _,
    StateManaPureExt as _, StateObjectsExt as _, StateObjectsPureExt as _,
    StatePlayPermissionsExt as _,
};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::departures::{DepartureReceipt, PaidDepartureKind};
use np_rules_state_data::events::modifiers::{CatalogModifier, ScopedPreventionRule};
use np_rules_state_data::events::occurrences::TriggerContext;
use np_rules_state_data::events::triggers::{Trigger, TriggerSpec};
use np_rules_state_data::events::zone::{ZoneArrival, ZoneContinuation, ZoneOptions, ZoneProposal};
use np_rules_state_data::events::{DamageSource, EventError, EventId, EventKind, SourceColors};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::state::{Card, ObjectRef, SeatId, State, StateError, Zone};
use np_rules_state_data::wire::{Error, Target};

use crate::{EventsAdapter, EventsHostCallbacks};

#[inline]
fn from_dom_match_context(ctx: DomMatchContext) -> np_rules_layers::MatchContext {
    np_rules_layers::MatchContext {
        controller: ctx.controller,
        source: ctx.source,
    }
}

#[inline]
fn from_dom_read_stage(stage: DomReadStage) -> np_rules_layers::ReadStage {
    match stage {
        DomReadStage::StablePublic => np_rules_layers::ReadStage::StablePublic,
        DomReadStage::Complete => np_rules_layers::ReadStage::Complete,
    }
}

#[inline]
fn from_dom_departure_demand(
    d: DomDepartureDemand,
) -> np_rules_events_zones::data_ext::DepartureDemand {
    np_rules_events_zones::data_ext::DepartureDemand {
        effective: d.effective,
        offering_cost: d.offering_cost,
        damage: d.damage,
        attachments: d.attachments,
        attack_declaration: d.attack_declaration,
        quantities: d.quantities,
        counters: d.counters,
        modified: d.modified,
        attacking: d.attacking,
    }
}

#[inline]
fn to_dom_event_time(
    ts: np_rules_events_core::event_time_index::EventTimeStamp,
) -> np_rules_events_domains::events::EventTimeStamp {
    np_rules_events_domains::events::EventTimeStamp {
        revision: ts.revision,
        turn_sequence: ts.turn_sequence,
        active_player: ts.active_player,
        phase: ts.phase,
        step: ts.step,
        step_occurrence: ts.step_occurrence,
    }
}

#[inline]
fn from_dom_draw_mode(mode: DomDrawMode) -> np_rules_events_occurrences::events::DrawMode {
    match mode {
        DomDrawMode::Opening => np_rules_events_occurrences::events::DrawMode::Opening,
        DomDrawMode::DuringPlay => np_rules_events_occurrences::events::DrawMode::DuringPlay,
    }
}

impl<C: EventsHostCallbacks> EventsDomainsHost for EventsAdapter<C> {
    fn emit(&self, state: &mut State, kind: EventKind) -> Result<EventId, EventError> {
        np_rules_events_core::emit(state, kind)
    }

    fn emit_caused(
        &self,
        state: &mut State,
        cause: EventId,
        kind: EventKind,
    ) -> Result<EventId, EventError> {
        np_rules_events_core::emit_caused(state, cause, kind)
    }

    fn event_time(
        &self,
        state: &State,
        id: EventId,
    ) -> Option<np_rules_events_domains::events::EventTimeStamp> {
        np_rules_events_core::event_time(state, id).map(to_dom_event_time)
    }

    fn emit_optional_cause(
        &self,
        state: &mut State,
        cause: Option<EventId>,
        kind: EventKind,
    ) -> Result<EventId, EventError> {
        np_rules_events_departures::events::library_disclosure::emit_optional_cause(state, cause, kind)
    }

    fn require_live_seat(&self, state: &State, seat: SeatId) -> Result<(), EventError> {
        np_rules_events_departures::events::library_disclosure::require_live_seat(
            state,
            seat,
            "seat is not in the game",
        )
    }

    fn require_optional_cause(
        &self,
        state: &State,
        cause: Option<EventId>,
    ) -> Result<(), EventError> {
        np_rules_events_departures::events::library_disclosure::require_optional_cause(
            state,
            cause,
            "event cause is missing",
        )
    }

    fn require_nonzero_event(&self, id: EventId) -> Result<(), EventError> {
        np_rules_events_core::replacement_order::require_nonzero_event(
            id,
            "event ID must be non-zero",
        )
    }

    fn departure(&self, state: &State, object: ObjectRef) -> Option<DepartureReceipt> {
        np_rules_events_departures::events::departures::departure(state, object).cloned()
    }

    fn paid_departure(
        &self,
        state: &State,
        object: ObjectRef,
        departure_event: EventId,
        actor: SeatId,
        ability: &str,
        slot: CostSlotId,
        kind: PaidDepartureKind,
    ) -> Result<DepartureReceipt, EventError> {
        np_rules_events_departures::events::departures::paid_departure(
            state,
            object,
            departure_event,
            actor,
            ability,
            slot,
            kind,
        )
        .cloned()
    }

    fn paid_selected_departure(
        &self,
        state: &State,
        object: ObjectRef,
        departure_event: EventId,
        actor: SeatId,
        ability: &str,
        slot: CostSlotId,
        occurrence: u16,
        kind: PaidDepartureKind,
    ) -> Result<DepartureReceipt, EventError> {
        np_rules_events_departures::events::departures::paid_selected_departure(
            state,
            object,
            departure_event,
            actor,
            ability,
            slot,
            occurrence,
            kind,
        )
        .cloned()
    }

    fn move_zone_for_cost(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposal: ZoneProposal,
        cause: DomDepartureCause,
        demand: DomDepartureDemand,
    ) -> Result<ZoneArrival, EventError> {
        np_rules_events_zones::events::zone::move_zone_for_cost(
            self,
            state,
            catalog,
            proposal,
            cause,
            from_dom_departure_demand(demand),
        )
    }

    fn prepare_zone_with_options(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<DomZoneProgress, EventError> {
        match np_rules_events_zones::events::zone::prepare_zone_with_options(
            self, state, catalog, proposals, options,
        )? {
            np_rules_events_zones::events::zone::ZoneProgress::Complete(draft) => {
                Ok(DomZoneProgress::Complete(DomZoneDraft {
                    proposals: draft.proposals().to_vec(),
                    options: draft.options().clone(),
                    source_sacrifice: None,
                }))
            }
            np_rules_events_zones::events::zone::ZoneProgress::Awaiting(cont) => {
                Ok(DomZoneProgress::Awaiting(cont))
            }
        }
    }

    fn commit_zone_change_with_demands(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: DomZoneDraft,
        demands: BTreeMap<ObjectRef, DomDepartureDemand>,
    ) -> Result<Vec<ZoneArrival>, EventError> {
        let np_rules_events_zones::events::zone::ZoneProgress::Complete(mut real_draft) =
            np_rules_events_zones::events::zone::prepare_zone_with_options(
                self,
                state,
                catalog,
                draft.proposals,
                draft.options,
            )?
        else {
            return Err(EventError::Invalid(
                "zone draft no longer resolves without a replacement choice",
            ));
        };
        if let Some((source, controller)) = draft.source_sacrifice {
            real_draft.mark_source_sacrifice(source, controller)?;
        }
        let real_demands = demands
            .into_iter()
            .map(|(k, v)| (k, from_dom_departure_demand(v)))
            .collect();
        np_rules_events_zones::events::zone::commit_zone_change_with_demands(
            self,
            state,
            catalog,
            real_draft,
            real_demands,
        )
    }

    fn publish_exile_draw_permissions(
        &self,
        state: &mut State,
        seat: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
    ) -> Result<(), EventError> {
        let proof = np_rules_events_departures::events::library_disclosure::publish_face_up_exile_with_duration(
            state,
            seat,
            arrivals,
            cause,
            np_rules_state_data::state::PermittedPlayPrice::Printed,
            np_rules_state_data::state::PlayPermissionDuration::ThisTurn,
        )?;
        if !proof.arrivals().is_empty() {
            let state_proof = np_rules_state::host::FaceUpExileProof::new(
                proof.event(),
                proof.actor(),
                proof.price(),
                proof.issued_own_turn(),
                proof.duration(),
                proof.issued_turn(),
                proof.arrivals().to_vec(),
            );
            state.bank_play_permissions(self.0.state_host(), &state_proof)?;
        }
        Ok(())
    }

    fn validate_zone_continuation(
        &self,
        state: &State,
        catalog: &Catalog,
        continuation: &ZoneContinuation,
    ) -> Result<(), EventError> {
        np_rules_events_zones::events::zone::validate_zone_continuation(
            self,
            state,
            catalog,
            continuation,
        )
    }

    fn damage_source_for_object(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<DamageSource, EventError> {
        np_rules_events_occurrences::occurrences::damage_source_for_object(
            self, state, catalog, object,
        )?
        .ok_or(EventError::Invalid("damage source is unavailable"))
    }

    fn discover_life(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
        seat: SeatId,
        direction: LifeDirection,
    ) -> Result<(), EventError> {
        np_rules_events_occurrences::occurrences::discover_life(
            self, state, catalog, event, seat, direction,
        )
    }

    fn discover_counter_placed(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
        object: ObjectRef,
        counter: &str,
        amount: u32,
    ) -> Result<(), EventError> {
        np_rules_events_occurrences::occurrences::discover_counter_placed(
            self, state, catalog, event, object, counter, amount,
        )
    }

    fn discover_counter_removed(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
        object: ObjectRef,
        counter: &str,
        amount: u32,
        before: u32,
        after: u32,
    ) -> Result<(), EventError> {
        np_rules_events_occurrences::occurrences::discover_counter_removed(
            self, state, catalog, event, object, counter, amount, before, after,
        )
    }

    fn commit_ordered_counter_amounts(
        &self,
        state: &mut State,
        updates: &[np_rules_events_domains::events::CounterAmountUpdate],
    ) -> Result<(), StateError> {
        let mapped: Vec<np_rules_state::host::CounterAmountUpdate> = updates
            .iter()
            .map(|u| np_rules_state::host::CounterAmountUpdate {
                object: u.object,
                counter: u.counter,
                before: u.before,
                after: u.after,
            })
            .collect();
        state.commit_ordered_counter_amounts(&mapped)
    }

    fn publish_timing_subscribers(
        &self,
        state: &mut State,
        catalog: &Catalog,
        timing: Timing,
        context: TriggerContext,
        cause: EventId,
    ) -> Result<(), EventError> {
        np_rules_events_occurrences::occurrences::publish_timing_subscribers(
            self,
            state,
            catalog,
            cause,
            &[Zone::Battlefield],
            |subscription, _observer| Ok((subscription.timing == timing).then_some(context)),
        )
    }

    fn publish_committed_draw_with_cause(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        mode: DomDrawMode,
        cause: Option<EventId>,
    ) -> Result<EventId, EventError> {
        np_rules_events_occurrences::occurrences::publish_committed_draw_with_cause(
            self,
            state,
            catalog,
            seat,
            from_dom_draw_mode(mode),
            cause,
        )
    }

    fn publish_first_draw_reveal(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        drawn: ObjectRef,
        cause: EventId,
    ) -> Result<(), EventError> {
        np_rules_events_core::first_draw_reveal::publish(self, state, catalog, seat, drawn, cause)
    }

    fn enqueue_discoveries(
        &self,
        state: &mut State,
        cause: EventId,
        pending: Vec<(TriggerSpec, TriggerContext, Option<DamageSource>)>,
    ) -> Result<(), EventError> {
        np_rules_events_occurrences::occurrences::enqueue_discoveries(state, cause, pending)
    }

    fn validate_trigger_receipt(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
    ) -> Result<(), EventError> {
        np_rules_events_occurrences::occurrences::validate_trigger_receipt(
            self, state, catalog, trigger,
        )
    }

    fn enqueue_suspend(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        cause: EventId,
        context: TriggerContext,
    ) -> Result<(), EventError> {
        np_rules_events_occurrences::occurrences::enqueue_suspend(
            self, state, catalog, object, cause, context,
        )
    }

    fn active_granted_trigger_programs(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Vec<AbilityDefinition>, EventError> {
        let card = state.object(object)?;
        let read = np_rules_events_occurrences::host::CharacteristicRead::new(self, state, catalog);
        np_rules_events_occurrences::occurrences::active_granted_trigger_programs(
            &read, catalog, card,
        )
    }

    fn source_programs(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
    ) -> Result<Option<(String, Vec<AbilityDefinition>)>, EventError> {
        let read = np_rules_events_occurrences::host::CharacteristicRead::new(self, state, catalog);
        Ok(
            np_rules_events_occurrences::occurrences::source_programs(&read, catalog, card)?.map(
                |(owner, abilities)| (owner.id.clone(), abilities.into_iter().cloned().collect()),
            ),
        )
    }

    fn apnap_ranks(&self, state: &State) -> Vec<(SeatId, usize)> {
        self.0
            .scheduler_apnap_order(state)
            .into_iter()
            .enumerate()
            .map(|(idx, seat)| (seat, idx))
            .collect()
    }

    fn modifier_active_prevent_all_damage(
        &self,
        state: &State,
        _catalog: &Catalog,
        target: Option<ObjectRef>,
    ) -> Result<bool, EventError> {
        use np_rules_state_data::events::damage::{
            DamageModifierEffect, DamageScope, PreventionAmount,
        };
        let turn = state.turn_sequence();
        if state.events.damage.prevention_prohibited_turn == Some(turn) {
            return Ok(false);
        }
        Ok(state.events.damage.active.iter().any(|modifier| {
            modifier
                .spec
                .expires_after_turn
                .is_none_or(|expiry| turn <= expiry)
                && matches!(
                    modifier.spec.effect,
                    DamageModifierEffect::Prevent {
                        amount: PreventionAmount::All,
                        ..
                    }
                )
                && match modifier.spec.scope {
                    DamageScope::Any => true,
                    DamageScope::Target(DamageTarget::Object(object))
                    | DamageScope::Source(object)
                    | DamageScope::Protection(object) => target == Some(object),
                    DamageScope::ControlledBy(seat)
                    | DamageScope::ControllerAndCreatures(seat)
                    | DamageScope::ProtectionFromOpponents(seat) => target.is_some_and(|object| {
                        state
                            .object(object)
                            .is_ok_and(|card| card.controller == seat)
                    }),
                    DamageScope::Target(DamageTarget::Player(_))
                    | DamageScope::ControllerSourcesToOpponents { .. } => false,
                }
        }))
    }

    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error> {
        np_rules_layers::current_characteristics(self.0.layer_host(), state, catalog, object)
    }

    fn active_source_abilities(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<DomActiveAbilities>, Error> {
        let read = np_rules_layers::CharacteristicRead::new(self.0.layer_host(), state, catalog);
        Ok(np_rules_layers::active_source_abilities(&read, object)?.map(|active| {
            DomActiveAbilities {
                registry_owner: active.registry_owner.id.clone(),
                programs: active.programs.into_iter().cloned().collect(),
            }
        }))
    }

    fn active_granted_abilities(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Vec<AbilityDefinition>, Error> {
        let read = np_rules_layers::CharacteristicRead::new(self.0.layer_host(), state, catalog);
        let _ = np_rules_layers::active_granted_abilities(&read, object)?;
        Ok(Vec::new())
    }

    fn ability_available(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        ability: &str,
    ) -> Result<bool, Error> {
        let read = np_rules_layers::CharacteristicRead::new(self.0.layer_host(), state, catalog);
        Ok(np_rules_layers::active_source_abilities(&read, source)?
            .is_some_and(|active| active.programs.into_iter().any(|p| p.id == ability)))
    }

    fn player_has_protection_from_opponents(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
    ) -> Result<bool, Error> {
        let read = np_rules_layers::CharacteristicRead::new(self.0.layer_host(), state, catalog);
        np_rules_layers::player_has_protection_from_opponents(&read, seat)
    }

    fn select_battlefield(
        &self,
        state: &State,
        catalog: &Catalog,
        predicate: &ObjectPredicate,
        ctx: DomMatchContext,
    ) -> Result<Vec<ObjectRef>, Error> {
        np_rules_layers::select_battlefield(
            self.0.layer_host(),
            state,
            catalog,
            predicate,
            from_dom_match_context(ctx),
        )
    }

    fn public_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        condition: &PublicCondition,
        ctx: DomMatchContext,
        subject: Option<ObjectRef>,
    ) -> Result<bool, Error> {
        np_rules_layers::public_condition_holds(
            self.0.layer_host(),
            state,
            catalog,
            condition,
            from_dom_match_context(ctx),
            subject,
        )
    }

    fn read_quantity_wide(
        &self,
        state: &State,
        catalog: &Catalog,
        quantity: &QueryQuantity,
        ctx: DomMatchContext,
        stage: DomReadStage,
    ) -> Result<Option<i64>, Error> {
        np_rules_layers::read_quantity_wide(
            self.0.layer_host(),
            state,
            catalog,
            quantity,
            from_dom_match_context(ctx),
            from_dom_read_stage(stage),
        )
    }

    fn matches_predicate(
        &self,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        ctx: DomMatchContext,
    ) -> bool {
        np_rules_layers::matches(facts, predicate, from_dom_match_context(ctx))
    }

    fn matches_predicate_with_state(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        ctx: DomMatchContext,
    ) -> bool {
        np_rules_layers::matches_with_state(
            self.0.layer_host(),
            state,
            catalog,
            card,
            facts,
            predicate,
            from_dom_match_context(ctx),
        )
    }

    fn mana_value_of(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<u32>, Error> {
        np_rules_layers::predicates::mana_value_of(self.0.layer_host(), state, catalog, object)
    }

    fn count_controlled_distinct_basic_land_types(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
    ) -> Result<u32, Error> {
        Ok(np_rules_layers::count_controlled_distinct_basic_land_types(
            self.0.layer_host(),
            state,
            catalog,
            controller,
        )?
        .unwrap_or(0)
        .clamp(0, i64::from(u32::MAX)) as u32)
    }

    fn controller_largest_creature_type_group(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
    ) -> Result<u32, Error> {
        np_rules_layers::controller_largest_creature_type_group(
            self.0.layer_host(),
            state,
            catalog,
            controller,
        )
    }

    fn match_outcome_prohibited(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        win: bool,
    ) -> Result<bool, Error> {
        let read = np_rules_layers::CharacteristicRead::new(self.0.layer_host(), state, catalog);
        np_rules_layers::match_outcome_prohibited(&read, seat, win)
    }

    fn protected_from(
        &self,
        state: &State,
        catalog: &Catalog,
        target: ObjectRef,
        source_colors: &[ManaColor],
        source_types: &[CardType],
        source_ref: Option<ObjectRef>,
    ) -> Result<bool, Error> {
        let qualities =
            np_rules_layers::current_characteristics(self.0.layer_host(), state, catalog, target)?
                .map_or_else(Vec::new, |facts| facts.protection);
        let src = source_ref.and_then(|obj| {
            np_rules_layers::current_characteristics(self.0.layer_host(), state, catalog, obj)
                .ok()
                .flatten()
                .map(|facts| {
                    np_rules_combat::combat::protection::ProtectionSource::new(
                        facts.has_type(CardType::Creature),
                        SourceColors::from_colors(source_colors),
                    )
                })
        });
        let _ = source_types;
        np_rules_combat::combat::protection::protected_from(&qualities, src)
    }

    fn current_attackers(&self, state: &State) -> Vec<ObjectRef> {
        np_rules_combat::combat::current_attackers(state).collect()
    }

    fn current_object_attachment(
        &self,
        state: &State,
        source: ObjectRef,
    ) -> Result<Option<DomAttachmentLink>, Error> {
        Ok(
            np_rules_combat::attachments::current_object_attachment(state, source)?.map(|link| {
                DomAttachmentLink {
                    source: link.source,
                    recipient: link.recipient,
                }
            }),
        )
    }

    fn apnap_order(&self, state: &State) -> Vec<SeatId> {
        self.0.scheduler_apnap_order(state)
    }

    fn active_player(&self, state: &State) -> SeatId {
        self.0.scheduler_active_player(state)
    }

    fn reveal_current_disguise(
        &self,
        state: &mut State,
        departing: Option<&[SeatId]>,
    ) -> Result<(), EventError> {
        self.0.actions_disguise_reveal_current(state, departing)
    }

    fn reveal_foretold_cards(
        &self,
        state: &mut State,
        departing: Option<&[SeatId]>,
    ) -> Result<(), EventError> {
        np_rules_events_core::reveal_foretold_cards(state, departing)
    }

    fn effective_tap_mana_multiplier(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
        source: ObjectRef,
    ) -> Result<u32, Error> {
        let is_basic_land =
            np_rules_layers::current_characteristics(self.0.layer_host(), state, catalog, source)?
                .is_some_and(|f| f.has_type(CardType::Land) && f.basic);
        self.0
            .effects_effective_tap_mana_multiplier(state, controller, is_basic_land, &[])
    }

    fn apply_global_activation_cost_modifiers(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        spec: &ActivationSpec,
        base: ManaCost,
        declared_targets: Option<&[ObjectRef]>,
    ) -> Result<ManaCost, Error> {
        self.0.actions_apply_global_activation_cost_modifiers(
            state,
            catalog,
            actor,
            source,
            spec,
            base,
            declared_targets,
        )
    }

    fn is_temporary_black_mana_ability(
        &self,
        state: &State,
        source: ObjectRef,
        ability: &AbilityId,
    ) -> bool {
        state
            .object(source)
            .is_ok_and(|card| self.0.actions_is_temporary_black_mana_ability(card, ability))
    }

    fn synthesized_intrinsic_mana_ability(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        ability: &str,
    ) -> Option<AbilityDefinition> {
        let card = state.object(source).ok()?;
        self.0
            .actions_synthesized_intrinsic_mana_ability(state, catalog, card, ability)
    }

    fn synthesized_intrinsic_mana_abilities(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
    ) -> Vec<AbilityDefinition> {
        let Ok(card) = state.object(source) else {
            return Vec::new();
        };
        self.0
            .actions_synthesized_intrinsic_mana_abilities(state, catalog, card)
    }

    fn miracle_permission(
        &self,
        state: &State,
        catalog: &Catalog,
        _actor: SeatId,
        card: ObjectRef,
    ) -> Result<bool, Error> {
        let obj = state.object(card)?;
        Ok(self
            .0
            .scheduler_miracle_permission_ability_id(catalog, &obj.definition)
            .is_some())
    }

    fn temporary_activation_active(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Vec<AbilityDefinition>, Error> {
        self.0
            .effects_temporary_activation_active(state, catalog, object)
    }

    fn gather_with_counter_removals(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: &[DamageProposal],
        active: &[DamageModifier],
    ) -> Result<(Vec<CatalogModifier>, Vec<(ModifierId, CounterRemovalSpec)>), EventError> {
        np_rules_events_core::modifiers::gather_with_counter_removals(
            self, state, catalog, proposals, active,
        )
    }

    fn gather_prevention_prohibitions(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<Vec<(SeatId, PreventionProhibition)>, EventError> {
        np_rules_events_core::modifiers::gather_prevention_prohibitions(self, state, catalog)
    }

    fn gather_scoped_prevention_prohibitions(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: &[DamageProposal],
        active: &[DamageModifier],
    ) -> Result<Vec<ScopedPreventionRule>, EventError> {
        np_rules_events_core::modifiers::gather_scoped_prevention_prohibitions(
            self, state, catalog, proposals, active,
        )
    }

    fn is_goaded_including_attached(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<bool, Error> {
        state.is_goaded_including_attached(self.0.state_host(), catalog, object)
    }

    #[allow(clippy::too_many_arguments)]
    fn catalog_modifier_matches_with_subtypes(
        &self,
        provider: &CatalogModifier,
        source: DamageSource,
        combat: bool,
        target_object: Option<ObjectRef>,
        target_controller: SeatId,
        target_is_player: bool,
        target_types: &[CardType],
        target_is_snow: bool,
        target_is_attacking: bool,
        target_subtypes: &[String],
    ) -> bool {
        provider.matches_with_subtypes(
            source,
            combat,
            target_object,
            target_controller,
            target_is_player,
            target_types,
            target_is_snow,
            target_is_attacking,
            target_subtypes,
        )
    }

    fn live_soulbond_partner(
        &self,
        state: &State,
        catalog: &Catalog,
        recipient: ObjectRef,
    ) -> Result<Option<ObjectRef>, Error> {
        let read = np_rules_layers::CharacteristicRead::new(self.0.layer_host(), state, catalog);
        np_rules_layers::live_soulbond_partner(&read, recipient)
    }

    fn discover_dealt(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
        target: DamageTarget,
        combat: bool,
    ) -> Result<(), EventError> {
        np_rules_events_occurrences::occurrences::discover_dealt(
            self, state, catalog, event, target, combat,
        )
    }

    fn remove_counters_of_name(
        &self,
        state: &mut State,
        object: ObjectRef,
        name: &str,
        amount: u32,
    ) -> Result<u32, StateError> {
        state.remove_counters_of_name(object, name, amount)
    }

    fn add_counters(
        &self,
        state: &mut State,
        object: ObjectRef,
        name: &str,
        amount: u32,
    ) -> Result<u32, StateError> {
        state.add_counters(object, name, amount)
    }

    fn mill_with_cause(
        &self,
        state: &mut State,
        catalog: &Catalog,
        owner: SeatId,
        count: usize,
        cause: EventId,
    ) -> Result<(), EventError> {
        if count == 0 {
            return Ok(());
        }
        let cards = state.scry_candidates(owner, count)?;
        if cards.is_empty() {
            return Ok(());
        }
        let proposals = cards
            .into_iter()
            .map(|object| ZoneProposal::for_object(state, object, Zone::Graveyard, None))
            .collect::<Result<Vec<_>, _>>()?;
        let np_rules_events_zones::events::zone::ZoneProgress::Complete(draft) =
            np_rules_events_zones::events::zone::prepare_zone_with_options(
                self,
                state,
                catalog,
                proposals,
                ZoneOptions {
                    cause: Some(cause),
                    ..ZoneOptions::default()
                },
            )?
        else {
            return Err(EventError::Unsupported(
                "milled card zone replacement choice during damage replacement",
            ));
        };
        np_rules_events_zones::events::zone::commit_zone_change_with_demands(
            self,
            state,
            catalog,
            draft,
            BTreeMap::new(),
        )?;
        Ok(())
    }

    fn create_and_publish_tokens(
        &self,
        state: &mut State,
        catalog: &Catalog,
        controller: SeatId,
        token: &str,
        count: usize,
    ) -> Result<(), EventError> {
        if count == 0 || !state.player(controller)?.in_game {
            return Ok(());
        }
        if catalog.token(token).is_none() {
            return Err(EventError::Invalid(
                "prevention token aftermath references unknown token",
            ));
        }
        let mut created = Vec::with_capacity(count);
        for _ in 0..count {
            created.push(state.create_token(token.to_owned(), controller)?);
        }
        if catalog.schema_version() >= 5 {
            np_rules_events_zones::events::zone::publish_created_token_entries(
                self, state, catalog, controller, &created,
            )
            .map(|_| ())
        } else {
            np_rules_events_zones::events::zone::publish_token_entries(
                self, state, catalog, &created,
            )
            .map(|_| ())
        }
    }

    fn mark_permanent_activation(
        &self,
        state: &mut State,
        object: ObjectRef,
    ) -> Result<(), StateError> {
        state.mark_permanent_activation(object)
    }

    fn record_activation_use_with_limit(
        &self,
        state: &mut State,
        object: ObjectRef,
        ability: &str,
        limit: u32,
    ) -> Result<(), StateError> {
        state
            .record_activation_use_with_limit(object, &ability.to_owned(), limit)
            .map(|_| ())
    }

    fn activation_uses_this_turn(&self, state: &State, object: ObjectRef, ability: &str) -> u32 {
        state.activation_uses_this_turn(object, &ability.to_owned())
    }

    fn commit_mana_production_state(
        &self,
        state: &mut State,
        actor: SeatId,
        tap_source: Option<ObjectRef>,
        lots: &[ManaSourceLot],
    ) -> Result<(), StateError> {
        state.commit_mana_production(self.0.state_host(), actor, tap_source, lots)
    }

    fn commit_departed_mana_production(
        &self,
        state: &mut State,
        actor: SeatId,
        lots: &[ManaSourceLot],
        source: ObjectRef,
        departure_event: EventId,
    ) -> Result<(), StateError> {
        state.commit_departed_mana_production(actor, lots, source, departure_event)
    }

    fn exert_permanent(&self, state: &mut State, object: ObjectRef) -> Result<(), StateError> {
        state.exert_permanent(object)
    }

    fn publish_exerted(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        ability: &str,
    ) -> Result<Option<EventId>, EventError> {
        np_rules_events_occurrences::occurrences::publish_exerted(
            self, state, catalog, object, ability,
        )
    }

    fn bind_mana_production_events(
        &self,
        state: &mut State,
        actor: SeatId,
        first_new_lot: usize,
        ids: &[EventId],
    ) -> Result<(), StateError> {
        state.bind_mana_production_events(self.0.state_host(), actor, first_new_lot, ids)
    }

    fn prohibit_actor_untap(
        &self,
        state: &mut State,
        source: ObjectRef,
        actor: SeatId,
    ) -> Result<(), StateError> {
        state.prohibit_actor_untap(source, actor)
    }

    fn clear_mana_reversibility(&self, state: &mut State, actor: SeatId) -> Result<(), StateError> {
        state.clear_mana_reversibility(actor)
    }

    fn mark_source_sacrifice(
        &self,
        draft: &mut DomZoneDraft,
        source: ObjectRef,
        controller: SeatId,
    ) -> Result<(), EventError> {
        draft.source_sacrifice = Some((source, controller));
        Ok(())
    }

    fn record_mana_lot(
        &self,
        state: &mut State,
        actor: SeatId,
        lot: ManaSourceLot,
    ) -> Result<(), StateError> {
        state.record_mana_lot(actor, lot)
    }

    fn bound_ability_body(
        &self,
        _state: &State,
        catalog: &Catalog,
        ability: &str,
    ) -> Option<Vec<Operation>> {
        catalog
            .ability(ability)
            .map(|def| def.instructions.clone())
    }

    fn bound_group<'a>(
        &self,
        groups: &[DeclaredTargetGroup],
        targets: &'a [Target],
        group: TargetGroupId,
    ) -> Result<&'a [Target], Error> {
        self.0.actions_bound_group(groups, targets, group)
    }

    fn active_granted_ability_kinds(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Vec<GrantedAbility>, Error> {
        let read = np_rules_layers::CharacteristicRead::new(self.0.layer_host(), state, catalog);
        np_rules_layers::active_granted_abilities(&read, object)
    }

    fn mana_multiplier_factor(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        is_basic_land: bool,
        _excluded: &[ObjectRef],
    ) -> Result<u32, Error> {
        let _ = catalog;
        self.0
            .effects_effective_tap_mana_multiplier(state, actor, is_basic_land, &[])
    }

    fn set_tapped(
        &self,
        state: &mut State,
        reference: ObjectRef,
        tapped: bool,
    ) -> Result<(), StateError> {
        state.set_tapped(self.0.state_host(), reference, tapped)
    }
}
