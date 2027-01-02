//! [`EventsCoreHost`] implementation on [`EventsAdapter<C>`].

use np_card_program::artifacts::quantity::{PublicCondition, QueryQuantity};
use np_card_program::artifacts::{AbilityDefinition, CardDefinition, ManaColor, ObjectPredicate};
use np_card_program::event_spec::subscriptions::CaseSolveCondition;
use np_rules_events_core::host::{
    AttachmentLink as CoreAttachmentLink, DelayBoundary as CoreDelayBoundary,
    DelayCut as CoreDelayCut, DelayedRegistration as CoreDelayedRegistration, EventsCoreHost,
    MatchContext as CoreMatchContext, ReadStage as CoreReadStage,
};
use np_rules_events_core::subscriptions::{Observer as CoreObserver, Subscription};
use np_rules_events_domains::damage::ModifierStateExt as _;
use np_rules_events_domains::life_replacement::TurnGainProhibitionExt as _;
use np_rules_events_occurrences::turn_occurrences::TurnOccurrencesExt as _;
use np_rules_events_departures::events::departures::{DepartureHistoryExt as _, PrivateZoneLinkExt as _};
use np_rules_events_departures::events::destruction_regeneration::RegenerationStateExt as _;
use np_rules_state::StateObjectsExt as _;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::combat::BlockAssignment;
use np_rules_state_data::effects::delayed::{DelayClock, DelayedTrigger, DelayedTriggerId};
use np_rules_state_data::events::departures::{DepartureReceipt, PrivateZoneLink};
use np_rules_state_data::events::{
    DamageSource, EventError, EventId, EventKind, EventState, ModifierId, NewDamageModifier,
    Trigger, TriggerContext, TriggerSpec,
};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{Card, ObjectRef, SeatId, State, StateError, Zone};
use np_rules_state_data::wire::Error;

use crate::{EventsAdapter, EventsHostCallbacks};

#[inline]
pub fn to_core_match_context(ctx: np_rules_layers::MatchContext) -> CoreMatchContext {
    CoreMatchContext {
        controller: ctx.controller,
        source: ctx.source,
    }
}

#[inline]
fn from_core_match_context(ctx: CoreMatchContext) -> np_rules_layers::MatchContext {
    np_rules_layers::MatchContext {
        controller: ctx.controller,
        source: ctx.source,
    }
}

#[inline]
fn from_core_read_stage(stage: CoreReadStage) -> np_rules_layers::ReadStage {
    match stage {
        CoreReadStage::Printed | CoreReadStage::Base => np_rules_layers::ReadStage::StablePublic,
        CoreReadStage::Complete => np_rules_layers::ReadStage::Complete,
    }
}

impl<C: EventsHostCallbacks> EventsCoreHost for EventsAdapter<C> {
    fn change_control(
        &self,
        state: &mut State,
        permanent: ObjectRef,
        controller: SeatId,
    ) -> Result<(), StateError> {
        state.change_control(self.0.state_host(), permanent, controller)
    }

    fn set_battle_protector(
        &self,
        state: &mut State,
        catalog: &Catalog,
        arrived: ObjectRef,
        protector: SeatId,
    ) -> Result<(), StateError> {
        np_rules_state::StateObjectFormsPureExt::set_battle_protector(
            state, catalog, arrived, protector,
        )
    }

    fn card_live_programs<'a>(
        &self,
        definition: &'a CardDefinition,
        card: &Card,
    ) -> Vec<&'a AbilityDefinition> {
        np_rules_events_zones::data_ext::CardDefinitionExt::live_programs(definition, card)
            .into_iter()
            .collect()
    }

    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error> {
        np_rules_layers::current_characteristics(self.0.layer_host(), state, catalog, object)
    }

    fn layers_matches(
        &self,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: CoreMatchContext,
    ) -> bool {
        np_rules_layers::matches(facts, predicate, from_core_match_context(context))
    }

    fn layers_matches_source_facts(
        &self,
        object: Option<ObjectRef>,
        controller: SeatId,
        colors: &[ManaColor],
        predicate: &ObjectPredicate,
        context: CoreMatchContext,
    ) -> bool {
        np_rules_layers::matches_source_facts(
            object,
            controller,
            colors,
            predicate,
            from_core_match_context(context),
        )
    }

    fn layers_matches_with_state(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: CoreMatchContext,
    ) -> bool {
        np_rules_layers::matches_with_state(
            self.0.layer_host(),
            state,
            catalog,
            card,
            facts,
            predicate,
            from_core_match_context(context),
        )
    }

    fn layers_select_battlefield(
        &self,
        state: &State,
        catalog: &Catalog,
        predicate: &ObjectPredicate,
        context: CoreMatchContext,
    ) -> Result<Vec<ObjectRef>, Error> {
        np_rules_layers::select_battlefield(
            self.0.layer_host(),
            state,
            catalog,
            predicate,
            from_core_match_context(context),
        )
    }

    fn component_ability_active(
        &self,
        state: &State,
        card: &Card,
        definition: &CardDefinition,
        ability_id: &str,
    ) -> bool {
        np_rules_layers::component_ability_active(
            self.0.layer_host(),
            state,
            card,
            definition,
            ability_id,
        )
    }

    fn attachment_flags(&self, state: &State, catalog: &Catalog, card: &Card) -> (bool, bool) {
        let (attached, equipped, _) =
            np_rules_layers::predicates::attachment_flags(self.0.layer_host(), state, catalog, card);
        (attached, equipped)
    }

    fn public_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        condition: &PublicCondition,
        context: CoreMatchContext,
        _amount: Option<i32>,
    ) -> Result<bool, Error> {
        np_rules_layers::public_condition_holds(
            self.0.layer_host(),
            state,
            catalog,
            condition,
            from_core_match_context(context),
            None,
        )
    }

    fn read_quantity(
        &self,
        state: &State,
        catalog: &Catalog,
        quantity: &QueryQuantity,
        context: CoreMatchContext,
        stage: CoreReadStage,
    ) -> Result<Option<i32>, Error> {
        np_rules_layers::read_quantity(
            self.0.layer_host(),
            state,
            catalog,
            quantity,
            from_core_match_context(context),
            from_core_read_stage(stage),
        )
    }

    fn current_object_attachment(
        &self,
        state: &State,
        source: ObjectRef,
    ) -> Result<Option<CoreAttachmentLink>, Error> {
        Ok(
            np_rules_combat::attachments::current_object_attachment(state, source)?.map(|link| {
                CoreAttachmentLink {
                    source: link.source,
                    recipient: link.recipient,
                    timestamp: link.timestamp,
                    effect: link.effect,
                }
            }),
        )
    }

    fn attack_scope_receipt(&self, state: &State) -> Option<EventId> {
        np_rules_combat::combat::attack_scope_receipt(state)
    }

    fn effective_blocks(&self, state: &State) -> Vec<BlockAssignment> {
        np_rules_combat::combat::CombatStateExt::effective_blocks(&state.combat)
    }

    fn apnap_order(&self, state: &State) -> Vec<SeatId> {
        self.0.scheduler_apnap_order(state)
    }

    fn pending_trigger_frames<'a>(&self, state: &'a State) -> Vec<&'a Trigger> {
        self.0.scheduler_pending_trigger_frames(state)
    }

    fn miracle_permission_ability_id<'a>(&self, catalog: &'a Catalog, card: &str) -> Option<&'a str> {
        self.0.scheduler_miracle_permission_ability_id(catalog, card)
    }

    fn miracle_revealed(
        &self,
        state: &State,
        controller: SeatId,
        source: ObjectRef,
        card: &str,
        cause: EventId,
    ) -> bool {
        self.0
            .scheduler_miracle_revealed(state, controller, source, card, cause)
    }

    fn suspend_permission_ability_id<'a>(&self, catalog: &'a Catalog, card: &str) -> Option<&'a str> {
        self.0
            .scheduler_suspend_permission(catalog, card)
            .map(|ability| ability.id.as_str())
    }

    fn cascade_is_trigger(&self, trigger: &Trigger) -> bool {
        self.0.scheduler_cascade_is_trigger(trigger)
    }

    fn is_case(&self, catalog: &Catalog, card: &Card) -> bool {
        self.0.effects_is_case(catalog, card)
    }

    fn case_solve_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        controller: SeatId,
        condition: CaseSolveCondition,
    ) -> Result<bool, Error> {
        self.0
            .effects_case_solve_condition_holds(state, catalog, source, controller, condition)
    }

    fn effect_cause(&self, entry: &StackEntry) -> Option<EventId> {
        self.0.effects_cause(entry)
    }

    fn valid_created_token_group(
        &self,
        state: &State,
        spec: &TriggerSpec,
        cause: EventId,
        referred: &[ObjectRef],
    ) -> bool {
        self.0
            .delayed_valid_created_token_group(state, spec, cause, referred)
    }

    fn delayed_prepare_actual_boundary(
        &self,
        state: &State,
        event: EventId,
    ) -> Result<CoreDelayBoundary, EventError> {
        self.0.delayed_prepare_actual_boundary(state, event)
    }

    fn delayed_prepare_attack_boundary(
        &self,
        state: &State,
        event: EventId,
    ) -> Result<CoreDelayBoundary, EventError> {
        self.0.delayed_prepare_attack_boundary(state, event)
    }

    fn delayed_prepare_cut(
        &self,
        state: &State,
        rows: &[DelayedTrigger],
        boundary: CoreDelayBoundary,
    ) -> Result<CoreDelayCut, EventError> {
        self.0.delayed_prepare_cut(state, rows, boundary)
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
        self.0
            .delayed_prepare_spell_cast_cut(state, rows, cast_event, turn, caster, facts)
    }

    fn delayed_prepare_arrival_cut(
        &self,
        state: &State,
        rows: &[DelayedTrigger],
        event: EventId,
    ) -> Result<(CoreDelayCut, Option<ObjectRef>), EventError> {
        self.0.delayed_prepare_arrival_cut(state, rows, event)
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
        self.0
            .delayed_new_registered(state, id, clock, spec, cause, registration, exact_linked)
    }

    fn delayed_new_legacy(
        &self,
        id: DelayedTriggerId,
        clock: DelayClock,
        spec: TriggerSpec,
        cause: EventId,
    ) -> DelayedTrigger {
        self.0.delayed_new_legacy(id, clock, spec, cause)
    }

    fn delayed_validate_receipt(
        &self,
        delay: &DelayedTrigger,
        last_event: EventId,
    ) -> Result<(), EventError> {
        self.0.delayed_validate_receipt(delay, last_event)
    }

    fn delayed_proves_firing(
        &self,
        delay: &DelayedTrigger,
        state: &State,
        boundary: EventId,
        clock: DelayClock,
    ) -> bool {
        self.0.delayed_proves_firing(delay, state, boundary, clock)
    }

    fn delayed_proves_spell_cast_firing(
        &self,
        delay: &DelayedTrigger,
        state: &State,
        boundary: EventId,
        clock: DelayClock,
        referred: &[ObjectRef],
    ) -> bool {
        self.0
            .delayed_proves_spell_cast_firing(delay, state, boundary, clock, referred)
    }

    fn delayed_proves_arrival_firing(
        &self,
        state: &State,
        delay: &DelayedTrigger,
        boundary: EventId,
        referred: &[ObjectRef],
    ) -> bool {
        self.0
            .delayed_proves_arrival_firing(state, delay, boundary, referred)
    }

    fn delayed_valid_reanimation_cut(&self, delay: &DelayedTrigger, state: &State) -> bool {
        self.0.delayed_valid_reanimation_cut(delay, state)
    }

    fn validate_graveyard_flashback_history(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<(), EventError> {
        self.0
            .actions_graveyard_flashback_validate_history(state, catalog)
    }

    fn validate_remaining_event_state(&self, events: &EventState) -> Result<(), EventError> {
        events.damage.validate()?;
        events.regeneration.validate(&events.journal)?;
        if events.event_time.is_none()
            && events.journal.iter().any(|row| {
                matches!(
                    &row.kind,
                    EventKind::SpellCast { spent_sources, .. }
                        | EventKind::TurnedFaceUp { spent_sources, .. }
                        | EventKind::AbilityActivated { spent_sources, .. }
                        if !spent_sources.is_empty()
                )
            })
        {
            return Err(EventError::Invalid(
                "final mana attribution requires current event history",
            ));
        }
        if events.event_time.is_none()
            && events.journal.iter().any(|event| {
                matches!(
                    event.kind,
                    EventKind::ManaProduced { treasure: true, .. }
                        | EventKind::TriggeredManaProduced { treasure: true, .. }
                )
            })
        {
            return Err(EventError::Invalid(
                "Treasure mana provenance requires the V6 event carrier",
            ));
        }
        for (id, link) in &events.private_zone_links {
            if !np_rules_events_core::history::event_at_rows(&events.journal, *id)
                .is_some_and(|event| link.validate_event(event))
            {
                return Err(EventError::Invalid(
                    "private movement has no sanitized committed event",
                ));
            }
        }
        events
            .departures
            .validate(&events.journal, &events.private_zone_links)
    }

    fn validate_remaining_event_timing(
        &self,
        events: &EventState,
        committed_turn: u64,
    ) -> Result<(), EventError> {
        if events
            .life_gain_prohibition
            .as_ref()
            .is_some_and(|rule| !rule.valid_for_turn(committed_turn))
        {
            return Err(EventError::Invalid("malformed turn life gain prohibition"));
        }
        events.regeneration.validate_turn(committed_turn)
    }

    fn validate_remaining_event_catalog(
        &self,
        events: &EventState,
        catalog: &Catalog,
    ) -> Result<(), EventError> {
        np_rules_events_occurrences::occurrences::validate_soulbond_pair_events(
            &events.journal,
            catalog,
        )?;
        np_rules_events_departures::events::destruction_regeneration::validate_source_regeneration_receipts(
            &events.journal,
            catalog,
        )
    }

    fn validate_remaining_turn_occurrences(&self, state: &State) -> Result<(), EventError> {
        state.events.turn_occurrences.validate(state)?;
        if state.events.event_time.is_some() {
            np_rules_events_domains::draw_progress::validate_draw_history(state)?;
            np_rules_events_domains::damage::validate_damage_outcomes(state)?;
            np_rules_events_occurrences::occurrences::validate_target_announcements(self, state)?;
            np_rules_events_domains::mana_production::validate_final_mana_history(state)?;
        }
        Ok(())
    }

    fn normalize_legacy_departures(&self, events: &mut EventState) -> Result<(), EventError> {
        events.departures.restore_legacy(
            std::mem::take(&mut events.attack_departures),
            std::mem::take(&mut events.damage_departures),
        )
    }

    fn private_zone_link_validate_participants(
        &self,
        link: &PrivateZoneLink,
        state: &State,
        event: EventId,
        owner: SeatId,
    ) -> bool {
        link.validate_participants(state, event, owner)
    }

    fn departure<'a>(&self, state: &'a State, subject: ObjectRef) -> Option<&'a DepartureReceipt> {
        np_rules_events_departures::events::departures::departure(state, subject)
    }

    fn counter_placement_creature_fact(
        &self,
        state: &State,
        catalog: &Catalog,
        arrived: ObjectRef,
    ) -> Result<Option<bool>, EventError> {
        np_rules_events_domains::counters::placement_creature_fact(state, catalog, self, arrived)
    }

    fn discover_counter_placed(
        &self,
        state: &mut State,
        catalog: &Catalog,
        placed: EventId,
        arrived: ObjectRef,
        counter: &str,
        amount: u32,
    ) -> Result<(), EventError> {
        np_rules_events_occurrences::occurrences::discover_counter_placed(
            self, state, catalog, placed, arrived, counter, amount,
        )
    }

    fn is_face_down_or_phased_out_entry(
        &self,
        state: &State,
        catalog: &Catalog,
        arrived: ObjectRef,
    ) -> Result<bool, EventError> {
        let form = np_rules_events_zones::events::entry_observers::classify_entry_form(
            state, catalog, arrived,
        )?;
        Ok(matches!(
            form,
            np_rules_events_zones::events::entry_observers::EntryForm::FaceDown(_)
                | np_rules_events_zones::events::entry_observers::EntryForm::PhasedOut
        ))
    }

    fn is_inherent_player_speed_trigger(&self, trigger: &Trigger) -> bool {
        np_rules_events_domains::player_speed::is_inherent_trigger(trigger)
    }

    fn put_counter_on_creature_this_turn(
        &self,
        state: &State,
        controller: SeatId,
    ) -> Result<bool, EventError> {
        np_rules_events_occurrences::turn_occurrences::put_counter_on_creature_this_turn(
            state, controller,
        )
    }

    fn historical_first_draw(
        &self,
        state: &State,
        seat: SeatId,
        card: ObjectRef,
        definition_id: &str,
        draw: EventId,
    ) -> bool {
        np_rules_events_domains::draw_progress::historical_first_draw(
            state,
            seat,
            card,
            definition_id,
            draw,
        )
    }

    fn validate_final_action_mana(&self, state: &State, kind: &EventKind) -> Result<(), EventError> {
        np_rules_events_domains::mana_production::validate_final_action_mana(state, kind)
    }

    fn damage_source_for_object(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<DamageSource>, EventError> {
        np_rules_events_occurrences::occurrences::damage_source_for_object(
            self, state, catalog, object,
        )
    }

    fn register_damage_modifier(
        &self,
        state: &mut State,
        spec: NewDamageModifier,
    ) -> Result<ModifierId, EventError> {
        np_rules_events_domains::damage::register_damage_modifier(state, spec)
    }

    fn publish_hand_disclosure(
        &self,
        state: &mut State,
        cause: Option<EventId>,
        kind: EventKind,
    ) -> Result<EventId, EventError> {
        np_rules_events_departures::events::library_disclosure::publish_hand_disclosure(
            state, cause, kind,
        )
    }

    fn source_programs_for_object(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
    ) -> Result<Option<(CardDefinition, Vec<AbilityDefinition>)>, EventError> {
        let read = np_rules_events_occurrences::host::CharacteristicRead::new(self, state, catalog);
        Ok(
            np_rules_events_occurrences::occurrences::source_programs(&read, catalog, card)?.map(
                |(owner, abilities)| (owner.clone(), abilities.into_iter().cloned().collect()),
            ),
        )
    }

    fn enqueue_discovery(
        &self,
        state: &mut State,
        cause: EventId,
        spec: TriggerSpec,
        context: TriggerContext,
        source_damage: Option<DamageSource>,
    ) -> Result<(), EventError> {
        np_rules_events_occurrences::occurrences::enqueue_discovery(
            state,
            cause,
            spec,
            context,
            source_damage,
        )
    }

    fn enqueue_discoveries(
        &self,
        state: &mut State,
        cause: EventId,
        items: Vec<(TriggerSpec, TriggerContext, Option<DamageSource>)>,
    ) -> Result<(), EventError> {
        np_rules_events_occurrences::occurrences::enqueue_discoveries(state, cause, items)
    }

    fn publish_timing_subscribers(
        &self,
        state: &mut State,
        catalog: &Catalog,
        cause: EventId,
        zones: &[Zone],
        matcher: &mut dyn FnMut(
            &State,
            &Catalog,
            &Subscription,
            CoreObserver,
        ) -> Result<Option<TriggerContext>, EventError>,
    ) -> Result<(), EventError> {
        np_rules_events_occurrences::occurrences::publish_timing_subscribers_with_read(
            self,
            state,
            catalog,
            cause,
            zones,
            |state, read, subscription, observer| {
                matcher(
                    state,
                    read.catalog(),
                    subscription,
                    CoreObserver {
                        source: observer.source,
                        owner: observer.owner,
                        controller: observer.controller,
                        zone: observer.zone,
                    },
                )
            },
        )
    }
}
