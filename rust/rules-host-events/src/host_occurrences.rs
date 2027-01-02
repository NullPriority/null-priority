//! [`EventOccurrencesHost`] implementation on [`EventsAdapter<C>`].

use std::collections::BTreeMap;

use np_card_program::artifacts::continuous::GrantedAbility;
use np_card_program::artifacts::quantity::{EffectiveStat, PublicCondition};
use np_card_program::artifacts::trigger::PlayerRelation;
use np_card_program::artifacts::{
    AbilityDefinition, CardDefinition, ManaCost, ObjectPredicate, TriggerEvent,
};
use np_card_program::event_spec::death_observers::DiesObserverFilter;
use np_card_program::event_spec::subscriptions::{Subscription, Timing};
use np_card_program::event_spec::InterveningCondition;
use np_game_catalog::artifacts::Catalog;
use np_game_types::identity::CostSlotId;
use np_rules_events_core::subscriptions::{
    Observer as CoreObserver, SubscriptionContext as CoreSubscriptionContext,
    ZoneMember as CoreZoneMember,
};
use np_rules_events_occurrences::host::{
    ActiveAbilities as OccActiveAbilities, AttachmentLink as OccAttachmentLink,
    CharacteristicRead as OccCharacteristicRead, CombatError, CrimeRecord as OccCrimeRecord,
    EventOccurrencesHost, LiveAbilityPrograms as OccLiveAbilityPrograms,
    MatchContext as OccMatchContext, ObservationWindow as OccObservationWindow,
    Observer as OccObserver, PhaseStatusUpdate as OccPhaseStatusUpdate,
    SourceCombatHit as OccSourceCombatHit, SubscriptionContext as OccSubscriptionContext,
    ZoneMember as OccZoneMember,
};
use np_rules_state::StateExileLinksPureExt as _;
use np_rules_state::StateGoadPureExt as _;
use np_rules_state::StateObjectFormsExt as _;
use np_rules_state::StateObjectFormsPureExt as _;
use np_rules_state::StatePlayPermissionsPureExt as _;
use np_rules_state_data::attachments::AttachedCombatObserver;
use np_rules_state_data::combat::enlist::EnlistReceipt;
use np_rules_state_data::combat::{AttackRecipient, BlockAssignment};
use np_rules_state_data::effects::DelayClock;
use np_rules_state_data::events::departures::{DepartureReceipt, PaidDepartureKind};
use np_rules_state_data::events::subscriptions::DrawFacts;
use np_rules_state_data::events::{Event, EventError, EventId, EventKind, Trigger};
use np_rules_state_data::layers::{CharacteristicFacts, PhaseReturn};
use np_rules_layers::PhaseStatusUpdate;
use np_rules_state_data::scheduler::{StackEntry, Step};
use np_rules_state_data::state::{
    Card, ExileLink, GoadDesignation, GoadExpiry, ManaPool, ObjectRef, SeatId, State, StateError,
    Zone,
};
use np_rules_state_data::wire::Error;

use crate::{EventsAdapter, EventsHostCallbacks};

#[inline]
fn from_occ_match_context(ctx: OccMatchContext) -> np_rules_layers::MatchContext {
    np_rules_layers::MatchContext {
        controller: ctx.controller,
        source: ctx.source,
    }
}

#[inline]
fn to_core_match_context(ctx: OccMatchContext) -> np_rules_events_core::host::MatchContext {
    np_rules_events_core::host::MatchContext {
        controller: ctx.controller,
        source: ctx.source,
    }
}

#[inline]
fn to_occ_phase_update(u: PhaseStatusUpdate) -> OccPhaseStatusUpdate {
    OccPhaseStatusUpdate {
        object: u.object,
        expected: u.expected,
        after: u.after,
        tap_on_return: u.tap_on_return,
    }
}

#[inline]
fn from_occ_phase_update(u: &OccPhaseStatusUpdate) -> np_rules_state::host::PhaseStatusUpdate {
    np_rules_state::host::PhaseStatusUpdate {
        object: u.object,
        expected: u.expected,
        after: u.after,
        tap_on_return: u.tap_on_return,
    }
}

#[inline]
fn to_core_observer(o: OccObserver) -> CoreObserver {
    CoreObserver {
        source: o.source,
        owner: o.owner,
        controller: o.controller,
        zone: o.zone,
    }
}

#[inline]
fn to_occ_subscription_context(ctx: CoreSubscriptionContext) -> OccSubscriptionContext {
    match ctx {
        CoreSubscriptionContext::Zone { members } => OccSubscriptionContext::Zone { members },
        CoreSubscriptionContext::ActualStep {
            event,
            turn,
            active,
            step,
        } => OccSubscriptionContext::ActualStep {
            event,
            turn,
            active,
            step,
        },
    }
}

#[inline]
fn to_core_zone_member<'a>(m: &'a OccZoneMember<'a>) -> CoreZoneMember<'a> {
    CoreZoneMember {
        event: m.event,
        origin: m.origin,
        destination: m.destination,
        before: m.before,
        arrival: m.arrival,
        token: m.token,
        mana_value: m.mana_value,
        commander_owner: m.commander_owner,
        kicked_entry: m.kicked_entry,
        paid_entry_copy: m.paid_entry_copy,
        equipped: m.equipped,
        sacrificed: m.sacrificed,
        participants: m.participants,
        active_player: m.active_player,
    }
}

impl<C: EventsHostCallbacks> EventOccurrencesHost for EventsAdapter<C> {
    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error> {
        np_rules_layers::current_characteristics(self.0.layer_host(), state, catalog, object)
    }

    fn active_source_abilities<'a>(
        &self,
        read: &OccCharacteristicRead<'a>,
        source: ObjectRef,
    ) -> Result<Option<OccActiveAbilities<'a>>, Error> {
        let local =
            np_rules_layers::CharacteristicRead::new(self.0.layer_host(), read.state(), read.catalog());
        Ok(np_rules_layers::active_source_abilities(&local, source)?.map(|active| {
            let (first, second) = active.programs.as_pair();
            OccActiveAbilities {
                registry_owner: active.registry_owner,
                programs: OccLiveAbilityPrograms::pair(first, second),
            }
        }))
    }

    fn active_granted_abilities(
        &self,
        read: &OccCharacteristicRead<'_>,
        source: ObjectRef,
    ) -> Result<Vec<GrantedAbility>, Error> {
        let local =
            np_rules_layers::CharacteristicRead::new(self.0.layer_host(), read.state(), read.catalog());
        np_rules_layers::active_granted_abilities(&local, source)
    }

    fn active_granted_triggers(
        &self,
        read: &OccCharacteristicRead<'_>,
        source: ObjectRef,
    ) -> Result<Vec<AbilityDefinition>, Error> {
        let local =
            np_rules_layers::CharacteristicRead::new(self.0.layer_host(), read.state(), read.catalog());
        np_rules_layers::active_granted_triggers(&local, source)
    }

    fn retains_ability_granted_at(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        timestamp: u64,
    ) -> Result<bool, Error> {
        np_rules_layers::retains_ability_granted_at(
            self.0.layer_host(),
            state,
            catalog,
            source,
            timestamp,
        )
    }

    fn component_ability_active(
        &self,
        state: &State,
        card: &Card,
        owner: &CardDefinition,
        ability_id: &str,
    ) -> bool {
        np_rules_layers::component_ability_active(
            self.0.layer_host(),
            state,
            card,
            owner,
            ability_id,
        )
    }

    fn station_ability_active(
        &self,
        card: &Card,
        owner: &CardDefinition,
        ability_id: &str,
    ) -> bool {
        np_rules_layers::station_ability_active(card, owner, ability_id)
    }

    fn base_power(
        &self,
        state: &State,
        catalog: &Catalog,
        target: ObjectRef,
    ) -> Result<Option<i32>, Error> {
        np_rules_layers::base_power(self.0.layer_host(), state, catalog, target)
    }

    fn read_target_stat(
        &self,
        state: &State,
        catalog: &Catalog,
        target: ObjectRef,
        stat: EffectiveStat,
    ) -> Result<Option<i32>, Error> {
        np_rules_layers::read_target_stat(self.0.layer_host(), state, catalog, target, stat)
    }

    fn current_turn_events<'s>(&self, state: &'s State) -> Result<Vec<&'s Event>, Error> {
        np_rules_layers::current_turn_events(self.0.layer_host(), state)
    }

    fn matches_facts(
        &self,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: OccMatchContext,
    ) -> bool {
        np_rules_layers::matches(facts, predicate, from_occ_match_context(context))
    }

    fn matches_with_state(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
        facts: &CharacteristicFacts,
        query: &ObjectPredicate,
        context: OccMatchContext,
    ) -> bool {
        np_rules_layers::matches_with_state(
            self.0.layer_host(),
            state,
            catalog,
            card,
            facts,
            query,
            from_occ_match_context(context),
        )
    }

    fn select_battlefield(
        &self,
        state: &State,
        catalog: &Catalog,
        query: &ObjectPredicate,
        context: OccMatchContext,
    ) -> Result<Vec<ObjectRef>, Error> {
        np_rules_layers::select_battlefield(
            self.0.layer_host(),
            state,
            catalog,
            query,
            from_occ_match_context(context),
        )
    }

    fn public_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        condition: &PublicCondition,
        context: OccMatchContext,
        recipient: Option<ObjectRef>,
    ) -> Result<bool, Error> {
        np_rules_layers::public_condition_holds(
            self.0.layer_host(),
            state,
            catalog,
            condition,
            from_occ_match_context(context),
            recipient,
        )
    }

    fn plan_departure_phase_in(
        &self,
        state: &State,
        departures: &[ObjectRef],
    ) -> Result<Vec<OccPhaseStatusUpdate>, Error> {
        Ok(
            np_rules_layers::plan_departure_phase_in(self.0.layer_host(), state, departures)?
                .into_iter()
                .map(to_occ_phase_update)
                .collect(),
        )
    }

    fn plan_phase_out(
        &self,
        state: &State,
        roots: &[ObjectRef],
        requested: PhaseReturn,
    ) -> Result<Vec<OccPhaseStatusUpdate>, Error> {
        Ok(
            np_rules_layers::plan_phase_out(self.0.layer_host(), state, roots, requested)?
                .into_iter()
                .map(to_occ_phase_update)
                .collect(),
        )
    }

    fn plan_untap_phasing(
        &self,
        state: &State,
        catalog: &Catalog,
        active: SeatId,
    ) -> Result<Vec<OccPhaseStatusUpdate>, Error> {
        Ok(
            np_rules_layers::plan_untap_phasing(self.0.layer_host(), state, catalog, active)?
                .into_iter()
                .map(to_occ_phase_update)
                .collect(),
        )
    }

    fn soulbond_candidates(
        &self,
        read: &OccCharacteristicRead<'_>,
        source: ObjectRef,
        controller: SeatId,
        entered: Option<ObjectRef>,
    ) -> Result<Vec<ObjectRef>, Error> {
        let local =
            np_rules_layers::CharacteristicRead::new(self.0.layer_host(), read.state(), read.catalog());
        np_rules_layers::soulbond_candidates(&local, source, controller, entered)
    }

    fn current_object_attachment(
        &self,
        state: &State,
        source: ObjectRef,
    ) -> Result<Option<OccAttachmentLink>, Error> {
        Ok(
            np_rules_combat::attachments::current_object_attachment(state, source)?.map(|link| {
                OccAttachmentLink {
                    source: link.source,
                    recipient: link.recipient,
                    timestamp: link.timestamp,
                    effect: link.effect,
                }
            }),
        )
    }

    fn current_equipment_observer(
        &self,
        read: &OccCharacteristicRead<'_>,
        equipment: ObjectRef,
    ) -> Result<Option<AttachedCombatObserver>, Error> {
        let local = np_rules_combat::host::CharacteristicRead::new(
            read.state(),
            read.catalog(),
            self.0.combat_host(),
        );
        np_rules_combat::attachments::current_equipment_observer(&local, equipment)
    }

    fn enlist_receipt_is_valid(&self, state: &State, receipt: &EnlistReceipt) -> bool {
        np_rules_combat::combat::enlist::receipt_is_valid(state, receipt)
    }

    fn attack_recipient(&self, state: &State, attacker: ObjectRef) -> Option<AttackRecipient> {
        np_rules_combat::combat::attack_recipient(state, attacker)
    }

    fn attack_recipient_for_declaration(
        &self,
        state: &State,
        declaration: EventId,
        attacker: ObjectRef,
    ) -> Result<Option<AttackRecipient>, CombatError> {
        np_rules_combat::combat::attack_recipient_for_declaration(state, declaration, attacker)
    }

    fn current_attackers(&self, state: &State) -> Vec<ObjectRef> {
        np_rules_combat::combat::current_attackers(state).collect()
    }

    fn declaration_id(&self, state: &State) -> Option<EventId> {
        np_rules_combat::combat::declaration_id(state)
    }

    fn finalized_block_pairs(
        &self,
        state: &State,
        declaration: EventId,
    ) -> Result<Vec<BlockAssignment>, CombatError> {
        np_rules_combat::combat::finalized_block_pairs(self.0.combat_host(), state, declaration)
    }

    fn uses_native_mana_receipts(&self, state: &State) -> bool {
        self.0.actions_uses_native_mana_receipts(state)
    }

    fn uses_native_prepayment_placement(&self, state: &State) -> bool {
        self.0.actions_uses_native_prepayment_placement(state)
    }

    fn validate_cast_method_receipt(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        ability: &AbilityDefinition,
        origin: Zone,
    ) -> Result<(), Error> {
        self.0
            .actions_validate_cast_method_receipt(state, catalog, entry, ability, origin)
    }

    fn disguise_arrival(&self, state: &State, permanent: ObjectRef) -> Option<EventId> {
        self.0.actions_disguise_arrival(state, permanent)
    }

    fn disguise_turn_price(&self, definition: &CardDefinition) -> Option<ManaCost> {
        self.0.actions_disguise_turn_price(definition)
    }

    fn printed_manifest_price(&self, catalog: &Catalog, card: &Card) -> Option<ManaCost> {
        State::printed_manifest_price(catalog, card)
    }

    fn manifest_origin(&self, state: &State, reference: ObjectRef) -> Option<EventId> {
        state.manifest_origin(reference)
    }

    fn has_live_suspended(&self, state: &State, actor: SeatId, object: ObjectRef) -> bool {
        state.has_live_suspended(actor, object)
    }

    fn encoded_cipher_at_damage(&self, state: &State, damage: EventId) -> Vec<(ExileLink, SeatId)> {
        state.encoded_cipher_at_damage(damage)
    }

    fn prepare_goad_designation(
        &self,
        state: &State,
        object: ObjectRef,
        goader: SeatId,
        rest_of_game: bool,
    ) -> Result<Option<GoadExpiry>, StateError> {
        state.prepare_goad_designation(object, goader, rest_of_game)
    }

    fn commit_goad_designation(
        &self,
        state: &mut State,
        object: ObjectRef,
        designation: GoadDesignation,
    ) -> Result<(), StateError> {
        state.commit_goad_designation(object, designation)
    }

    fn apply_phase_status_updates(
        &self,
        state: &mut State,
        updates: &[OccPhaseStatusUpdate],
    ) -> Result<(), StateError> {
        let local: Vec<_> = updates.iter().map(from_occ_phase_update).collect();
        state.apply_phase_status_updates(self.0.state_host(), &local)
    }

    fn effect_cause(&self, entry: &StackEntry) -> Option<EventId> {
        self.0.effects_cause(entry)
    }

    fn granted_definition<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Option<&'a AbilityDefinition> {
        self.0.effects_granted_definition(catalog, entry)
    }

    fn validate_cipher_trigger(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
    ) -> Result<(), Error> {
        self.0
            .effects_cipher_validate_trigger(state, catalog, trigger)
    }

    fn reconcile_static_ascend(
        &self,
        catalog: &Catalog,
        state: &mut State,
    ) -> Result<(), Error> {
        self.0.effects_reconcile_static_ascend(catalog, state)
    }

    fn reconcile_attached_source_control(
        &self,
        state: &mut State,
        catalog: &Catalog,
        source: ObjectRef,
        cause: EventId,
    ) -> Result<(), Error> {
        self.0
            .effects_reconcile_attached_source_control(state, catalog, source, cause)
    }

    fn record_cast_spell_name(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
    ) -> Result<(), Error> {
        self.0
            .effects_spell_names_record_cast(state, catalog, event)
    }

    fn original_trigger_cause(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<EventId, Error> {
        self.0.scheduler_original_trigger_cause(state, entry)
    }

    fn read_ahead_allows_chapter_trigger(
        &self,
        has_read_ahead: bool,
        entered_turn: Option<u64>,
        current_turn: u64,
        prev_lore: u32,
        new_lore: u32,
        chapter: u8,
    ) -> bool {
        if chapter == 0 {
            return false;
        }
        let ch = u32::from(chapter);
        let crossed = prev_lore < ch && new_lore >= ch;
        if !crossed {
            return false;
        }
        if has_read_ahead && entered_turn == Some(current_turn) {
            new_lore == ch
        } else {
            true
        }
    }

    fn cascade_discover(
        &self,
        state: &mut State,
        catalog: &Catalog,
        cast: EventId,
    ) -> Result<(), Error> {
        self.0.scheduler_cascade_discover(state, catalog, cast)
    }

    fn cascade_is_trigger(&self, trigger: &Trigger) -> bool {
        self.0.scheduler_cascade_is_trigger(trigger)
    }

    fn cascade_validate_trigger(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
    ) -> Result<(), Error> {
        self.0
            .scheduler_cascade_validate_trigger(state, catalog, trigger)
    }

    fn miracle_is_permission(&self, ability: &AbilityDefinition) -> bool {
        self.0.scheduler_miracle_is_permission(ability)
    }

    fn miracle_validate_trigger(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
    ) -> Result<(), Error> {
        self.0
            .scheduler_miracle_validate_trigger(state, catalog, trigger)
    }

    fn suspend_is_permission(&self, ability: &AbilityDefinition) -> bool {
        self.0.scheduler_suspend_is_permission(ability)
    }

    fn suspend_permission<'a>(
        &self,
        catalog: &'a Catalog,
        definition: &str,
    ) -> Option<&'a AbilityDefinition> {
        self.0.scheduler_suspend_permission(catalog, definition)
    }

    fn suspend_upkeep_candidates(&self, state: &State, active: SeatId) -> Vec<(ObjectRef, u32)> {
        self.0.scheduler_suspend_upkeep_candidates(state, active)
    }

    fn suspend_validate_trigger(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
    ) -> Result<(), Error> {
        self.0
            .scheduler_suspend_validate_trigger(state, catalog, trigger)
    }

    fn intervening_condition_holds_in_state(
        &self,
        condition: &InterveningCondition,
        state: &State,
        catalog: &Catalog,
        context: OccMatchContext,
    ) -> Result<bool, EventError> {
        np_rules_events_core::subscriptions::InterveningConditionRuntime::holds(
            condition,
            self,
            state,
            catalog,
            to_core_match_context(context),
        )
    }

    fn match_actual_step_in_state(
        &self,
        state: &State,
        subscription: &Subscription,
        observer: OccObserver,
        event: EventId,
        turn: u64,
        active: SeatId,
        actual: Step,
    ) -> Result<Option<OccSubscriptionContext>, EventError> {
        Ok(np_rules_events_core::subscriptions::match_actual_step_in_state(
            state,
            subscription,
            to_core_observer(observer),
            event,
            turn,
            active,
            actual,
        )?
        .map(to_occ_subscription_context))
    }

    fn match_zone_batch(
        &self,
        subscription: &Subscription,
        observer: OccObserver,
        window: OccObservationWindow,
        members: &[OccZoneMember<'_>],
    ) -> Result<Vec<OccSubscriptionContext>, EventError> {
        let local_members: Vec<_> = members.iter().map(to_core_zone_member).collect();
        Ok(np_rules_events_core::subscriptions::match_zone_batch(
            self,
            subscription,
            to_core_observer(observer),
            window,
            &local_members,
        )?
        .into_iter()
        .map(to_occ_subscription_context)
        .collect())
    }

    fn match_zone_batch_with_counters(
        &self,
        subscription: &Subscription,
        observer: OccObserver,
        window: OccObservationWindow,
        members: &[OccZoneMember<'_>],
        counters_before: &dyn Fn(EventId, ObjectRef) -> Option<BTreeMap<String, u32>>,
    ) -> Result<Vec<OccSubscriptionContext>, EventError> {
        let local_members: Vec<_> = members.iter().map(to_core_zone_member).collect();
        let cache: BTreeMap<(EventId, ObjectRef), BTreeMap<String, u32>> = local_members
            .iter()
            .filter_map(|m| {
                let before = m.before?;
                let map = counters_before(m.event, before.reference)?;
                Some(((m.event, before.reference), map))
            })
            .collect();
        Ok(
            np_rules_events_core::subscriptions::match_zone_batch_with_counters(
                self,
                subscription,
                to_core_observer(observer),
                window,
                &local_members,
                |ev, obj| cache.get(&(ev, obj)),
            )?
            .into_iter()
            .map(to_occ_subscription_context)
            .collect(),
        )
    }

    fn matches_spell_cast_base(
        &self,
        timing: &Timing,
        source: ObjectRef,
        controller: SeatId,
        facts: &CharacteristicFacts,
    ) -> bool {
        np_rules_events_core::subscriptions::matches_spell_cast_base(
            self, timing, source, controller, facts,
        )
    }

    fn matches_spell_cast_base_with_state(
        &self,
        state: &State,
        catalog: &Catalog,
        timing: &Timing,
        source: ObjectRef,
        controller: SeatId,
        facts: &CharacteristicFacts,
    ) -> bool {
        np_rules_events_core::subscriptions::matches_spell_cast_base_with_state(
            self, state, catalog, timing, source, controller, facts,
        )
    }

    fn matches_spell_cast_facts(
        &self,
        timing: &Timing,
        source: ObjectRef,
        controller: SeatId,
        facts: &CharacteristicFacts,
    ) -> bool {
        np_rules_events_core::subscriptions::matches_spell_cast_facts(
            self, timing, source, controller, facts,
        )
    }

    fn matches_attachment_changed(
        &self,
        timing: &Timing,
        source: ObjectRef,
        controller: SeatId,
        facts: &CharacteristicFacts,
        target_is_player: bool,
    ) -> bool {
        np_rules_events_core::subscriptions::matches_attachment_changed(
            self,
            timing,
            source,
            controller,
            facts,
            target_is_player,
        )
    }

    fn matches_card_cycled(
        &self,
        subscription: &Subscription,
        observer: OccObserver,
        cycled_by: SeatId,
        cycled_source: ObjectRef,
    ) -> bool {
        np_rules_events_core::subscriptions::matches_card_cycled(
            subscription,
            to_core_observer(observer),
            cycled_by,
            cycled_source,
        )
    }

    fn matches_counter_placed(
        &self,
        timing: &Timing,
        source: ObjectRef,
        controller: SeatId,
        facts: &CharacteristicFacts,
        counter: &str,
        amount: u32,
        actor: Option<SeatId>,
    ) -> bool {
        np_rules_events_core::subscriptions::matches_counter_placed(
            self, timing, source, controller, facts, counter, amount, actor,
        )
    }

    fn matches_counter_removed(
        &self,
        timing: &Timing,
        source: ObjectRef,
        controller: SeatId,
        facts: &CharacteristicFacts,
        counter: &str,
        before: u32,
        after: u32,
    ) -> bool {
        np_rules_events_core::subscriptions::matches_counter_removed(
            self, timing, source, controller, facts, counter, before, after,
        )
    }

    fn matches_cycled(
        &self,
        subscription: &Subscription,
        observer: OccObserver,
        cycled_by: SeatId,
        cycled_source: ObjectRef,
    ) -> bool {
        np_rules_events_core::subscriptions::matches_cycled(
            subscription,
            to_core_observer(observer),
            cycled_by,
            cycled_source,
        )
    }

    fn matches_discard(
        &self,
        subscription: &Subscription,
        observer: OccObserver,
        owner: SeatId,
    ) -> bool {
        np_rules_events_core::subscriptions::matches_discard(
            subscription,
            to_core_observer(observer),
            owner,
        )
    }

    fn matches_draw(
        &self,
        subscription: &Subscription,
        observer: OccObserver,
        seat: SeatId,
        facts: DrawFacts,
    ) -> bool {
        np_rules_events_core::subscriptions::matches_draw(
            subscription,
            to_core_observer(observer),
            seat,
            facts,
        )
    }

    fn matches_land_played(
        &self,
        subscription: &Subscription,
        observer: OccObserver,
        actor: SeatId,
        land: ObjectRef,
        origin: Zone,
        legendary: bool,
    ) -> bool {
        np_rules_events_core::subscriptions::matches_land_played(
            subscription,
            to_core_observer(observer),
            actor,
            land,
            origin,
            legendary,
        )
    }

    fn matches_self_became_monstrous(
        &self,
        subscription: &Subscription,
        observer: OccObserver,
        controller: SeatId,
        permanent: ObjectRef,
    ) -> bool {
        np_rules_events_core::subscriptions::matches_self_became_monstrous(
            subscription,
            to_core_observer(observer),
            controller,
            permanent,
        )
    }

    fn matches_self_exerted(
        &self,
        subscription: &Subscription,
        observer: OccObserver,
        controller: SeatId,
        permanent: ObjectRef,
        linked_program: &str,
    ) -> bool {
        np_rules_events_core::subscriptions::matches_self_exerted(
            subscription,
            to_core_observer(observer),
            controller,
            permanent,
            linked_program,
        )
    }

    fn matches_self_exploited(
        &self,
        subscription: &Subscription,
        observer: OccObserver,
        controller: SeatId,
        exploiter: ObjectRef,
    ) -> bool {
        np_rules_events_core::subscriptions::matches_self_exploited(
            subscription,
            to_core_observer(observer),
            controller,
            exploiter,
        )
    }

    fn crime_for_placement(&self, state: &State, id: EventId) -> Option<OccCrimeRecord> {
        np_rules_events_core::history::crime_for_placement(state, id).map(|r| OccCrimeRecord {
            event: r.event,
            stack: r.stack,
            actor: r.actor,
            turn_sequence: r.turn_sequence,
        })
    }

    fn crime_matches_actor(
        &self,
        actor: SeatId,
        relative_to: SeatId,
        relation: PlayerRelation,
    ) -> bool {
        np_rules_events_core::history::crime_matches_actor(actor, relative_to, relation)
    }

    fn crime_object_at(
        &self,
        state: &State,
        event: EventId,
        object: ObjectRef,
    ) -> Option<(Zone, SeatId)> {
        np_rules_events_core::history::crime_object_at(state, event, object)
    }

    fn matches_dies_observer_with_chosen_type(
        &self,
        receipt: &DepartureReceipt,
        observer: OccObserver,
        filter: &DiesObserverFilter,
        counters_before: Option<&BTreeMap<String, u32>>,
        chosen_creature_type: Option<&str>,
    ) -> bool {
        let z_obs = np_rules_events_departures::data_ext::Observer {
            source: observer.source,
            owner: observer.owner,
            controller: observer.controller,
            zone: observer.zone,
        };
        np_rules_events_departures::events::death_observers::matches_dies_observer_with_chosen_type(
            receipt,
            z_obs,
            filter,
            counters_before,
            chosen_creature_type,
        )
    }

    fn combat_defending_player_has_most_life(
        &self,
        state: &State,
        declaration: EventId,
        member: u32,
    ) -> Result<bool, EventError> {
        np_rules_events_domains::combat_observers::defending_player_has_most_life(
            state, declaration, member,
        )
    }

    fn combat_has_stronger_co_attacker(
        &self,
        state: &State,
        declaration: EventId,
        attacker: ObjectRef,
    ) -> Result<bool, EventError> {
        np_rules_events_domains::combat_observers::has_stronger_co_attacker(
            state, declaration, attacker,
        )
    }

    fn combat_matches_receipt(
        &self,
        state: &State,
        trigger: &Trigger,
        subscription: &Subscription,
        source: ObjectRef,
    ) -> Result<bool, EventError> {
        np_rules_events_domains::combat_observers::matches_receipt(
            state,
            trigger,
            subscription,
            source,
        )
    }

    fn combat_publish_blocks(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
    ) -> Result<(), EventError> {
        np_rules_events_domains::combat_observers::publish_blocks(state, catalog, self, event)
    }

    fn combat_source_hits(
        &self,
        state: &State,
        event: EventId,
        source: ObjectRef,
        opponents_only: bool,
        include_object_targets: bool,
    ) -> Result<Vec<OccSourceCombatHit>, EventError> {
        Ok(np_rules_events_domains::combat_observers::source_hits(
            state,
            event,
            source,
            opponents_only,
            include_object_targets,
        )?
        .into_iter()
        .map(|h| OccSourceCombatHit {
            event: h.event,
            source: h.source,
            controller: h.controller,
            target: h.target,
            dealt: h.dealt,
        })
        .collect())
    }

    fn combat_source_player_hit_amount(
        &self,
        state: &State,
        event: EventId,
        source: ObjectRef,
        recipient: SeatId,
    ) -> Result<u32, EventError> {
        np_rules_events_domains::combat_observers::source_player_hit_amount(
            state, event, source, recipient,
        )
    }

    fn controlled_trample_damage_total(
        &self,
        state: &State,
        event: EventId,
        controller: SeatId,
        recipient: SeatId,
    ) -> Result<u32, EventError> {
        np_rules_events_domains::combat_observers::controlled_trample_damage_total(
            state, event, controller, recipient,
        )
    }

    fn is_trample_damage_cohort(&self, event: &TriggerEvent) -> bool {
        np_rules_events_domains::combat_observers::is_trample_damage_cohort(event)
    }

    fn committed_tokens_observes(
        &self,
        state: &State,
        catalog: &Catalog,
        cause: EventId,
        subscription: &Subscription,
        source: ObjectRef,
        controller: SeatId,
    ) -> bool {
        np_rules_events_core::committed_tokens::observes(
            state,
            catalog,
            cause,
            subscription,
            source,
            controller,
        )
    }

    fn committed_tokens_publish(
        &self,
        state: &mut State,
        catalog: &Catalog,
        cause: EventId,
    ) -> Result<(), EventError> {
        np_rules_events_core::committed_tokens::publish(self, state, catalog, cause)
    }

    fn is_draw_beyond_first_own_step(
        &self,
        state: &State,
        drawer: SeatId,
        event: EventId,
    ) -> bool {
        np_rules_events_domains::draw_progress::is_draw_beyond_first_own_step(state, drawer, event)
    }

    fn validate_draw_arrival(
        &self,
        state: &State,
        owner: SeatId,
        movement: Option<EventId>,
    ) -> Result<(), EventError> {
        np_rules_events_domains::draw_progress::validate_draw_arrival(state, owner, movement)
    }

    fn entrant_name_absent(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
        subject: ObjectRef,
        event: EventId,
        resolving: bool,
    ) -> Result<bool, EventError> {
        np_rules_events_zones::events::entry_observers::entrant_name_absent(
            self, state, catalog, controller, subject, event, resolving,
        )
    }

    fn needs_departure_names(
        &self,
        state: &State,
        catalog: &Catalog,
        subject: ObjectRef,
    ) -> bool {
        np_rules_events_zones::events::entry_observers::needs_departure_names(
            state, catalog, subject,
        )
    }

    fn other_entered_land_subtype_count(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
        entrant: ObjectRef,
        event: EventId,
        subtype: &str,
        minimum: i32,
    ) -> Result<bool, EventError> {
        np_rules_events_zones::events::entry_observers::other_entered_land_subtype_count(
            self, state, catalog, controller, entrant, event, subtype, minimum,
        )
    }

    fn hand_change_owner(&self, state: &State, id: EventId) -> Option<SeatId> {
        np_rules_events_core::event_context::hand_change_owner(state, id)
    }

    fn first_draw_reveal_validates(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
        basic_land: bool,
    ) -> bool {
        np_rules_events_core::first_draw_reveal::validates(self, state, catalog, trigger, basic_land)
    }

    fn haunt_discover(
        &self,
        state: &mut State,
        catalog: &Catalog,
        events: &[EventId],
    ) -> Result<(), EventError> {
        np_rules_events_core::haunt::discover(self, state, catalog, events)
    }

    fn haunt_validates(&self, state: &State, trigger: &Trigger) -> bool {
        np_rules_events_core::haunt::validates(self, state, trigger)
    }

    fn initiative_holder_at(&self, state: &State, declaration: EventId) -> Option<SeatId> {
        np_rules_events_domains::initiative::holder_at(state, declaration)
    }

    fn initiative_is_program(
        &self,
        catalog: &Catalog,
        card: &str,
        ability: Option<&str>,
    ) -> bool {
        np_rules_events_domains::initiative::is_program(catalog, card, ability)
    }

    fn initiative_publish_upkeep(
        &self,
        state: &mut State,
        catalog: &Catalog,
        active: SeatId,
        step: Step,
        cause: EventId,
    ) -> Result<(), EventError> {
        np_rules_events_domains::initiative::publish_upkeep(state, catalog, self, active, step, cause)
    }

    fn initiative_validate_trigger(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
    ) -> Result<(), EventError> {
        np_rules_events_domains::initiative::validate_trigger(state, catalog, trigger)
    }

    fn investigations_is_first(&self, state: &State, event: EventId, seat: SeatId) -> bool {
        np_rules_events_core::investigations::is_first(state, event, seat)
    }

    fn discard_receipt(&self, state: &State, event: EventId) -> Option<(SeatId, Vec<ObjectRef>)> {
        np_rules_events_departures::events::library_disclosure::discard_receipt(state, event)
    }

    fn mana_added_by_ability_this_turn(
        &self,
        state: &State,
        actor: SeatId,
        source: ObjectRef,
        ability: &str,
    ) -> Result<bool, EventError> {
        np_rules_events_core::mana_added_by_ability_this_turn(state, actor, source, ability)
    }

    fn mana_was_produced_by_treasure(
        &self,
        state: &State,
        event: EventId,
        provider: ObjectRef,
    ) -> Option<bool> {
        np_rules_events_domains::mana_production::mana_was_produced_by_treasure(
            state, event, provider,
        )
    }

    fn validate_final_action_mana(
        &self,
        state: &State,
        kind: &EventKind,
    ) -> Result<(), EventError> {
        np_rules_events_domains::mana_production::validate_final_action_mana(state, kind)
    }

    fn exact_mana_cost_payment(&self, spent: &ManaPool, price: &ManaCost) -> bool {
        np_rules_events_domains::mana_production::exact_mana_cost_payment(spent, price)
    }

    fn paid_departure<'a>(
        &self,
        state: &'a State,
        reference: ObjectRef,
        event: EventId,
        payer: SeatId,
        ability: &str,
        slot: CostSlotId,
        kind: PaidDepartureKind,
    ) -> Result<&'a DepartureReceipt, EventError> {
        np_rules_events_departures::events::departures::paid_departure(
            state, reference, event, payer, ability, slot, kind,
        )
    }

    fn paid_selected_departure<'a>(
        &self,
        state: &'a State,
        reference: ObjectRef,
        event: EventId,
        payer: SeatId,
        ability: &str,
        slot: CostSlotId,
        occurrence: u16,
        kind: PaidDepartureKind,
    ) -> Result<&'a DepartureReceipt, EventError> {
        np_rules_events_departures::events::departures::paid_selected_departure(
            state, reference, event, payer, ability, slot, occurrence, kind,
        )
    }

    fn player_speed_discover_increase(
        &self,
        state: &mut State,
        catalog: &Catalog,
        loser: SeatId,
        loss: EventId,
    ) -> Result<(), EventError> {
        np_rules_events_domains::player_speed::discover_increase(state, catalog, self, loser, loss)
    }

    fn player_speed_is_inherent_trigger(&self, trigger: &Trigger) -> bool {
        np_rules_events_domains::player_speed::is_inherent_trigger(trigger)
    }

    fn player_speed_validate_trigger(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
    ) -> Result<(), EventError> {
        np_rules_events_domains::player_speed::validate_trigger(state, catalog, trigger)
    }

    fn renown_matches_receipt(
        &self,
        state: &State,
        trigger: &Trigger,
        subscription: &Subscription,
        source: ObjectRef,
    ) -> bool {
        np_rules_events_core::renown::matches_receipt(state, trigger, subscription, source)
    }

    fn chosen_type_matches(
        &self,
        state: &State,
        source: ObjectRef,
        facts: &CharacteristicFacts,
    ) -> bool {
        np_rules_events_core::chosen_type::matches(state, source, facts)
    }

    fn validate_tap_subscription(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
        subscription: &Subscription,
        source: ObjectRef,
    ) -> bool {
        np_rules_events_domains::tap::validate_tap_subscription(
            state, catalog, self, trigger, subscription, source,
        )
    }

    fn token_observers_matches_receipt(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
        subscription: &Subscription,
    ) -> Result<bool, EventError> {
        np_rules_events_zones::events::token_observers::matches_receipt(
            state, catalog, trigger, subscription,
        )
    }

    fn advance_delays(&self, state: &mut State, clock: DelayClock) -> Result<(), EventError> {
        np_rules_events_core::triggers::advance_delays(self, state, clock)
    }

    fn advance_attack_delays_at(
        &self,
        state: &mut State,
        event: EventId,
    ) -> Result<(), EventError> {
        np_rules_events_core::triggers::advance_attack_delays_at(self, state, event)
    }

    fn advance_delays_at(&self, state: &mut State, boundary: EventId) -> Result<(), EventError> {
        np_rules_events_core::triggers::advance_delays_at(self, state, boundary)
    }

    fn advance_spell_cast_delays_at(
        &self,
        state: &mut State,
        cast_event: EventId,
        facts: &CharacteristicFacts,
    ) -> Result<(), EventError> {
        np_rules_events_core::triggers::advance_spell_cast_delays_at(
            self, state, cast_event, facts,
        )
    }

    fn valid_delayed_binding(&self, state: &State, trigger: &Trigger, event: EventId) -> bool {
        np_rules_events_core::triggers::valid_delayed_binding(self, state, trigger, event)
    }

    fn counter_count_at_occurrence(
        &self,
        state: &State,
        event: EventId,
        subject: ObjectRef,
        counter: &str,
    ) -> Option<u32> {
        np_rules_events_core::counters::counter_count_at_occurrence(state, event, subject, counter)
    }

    fn ward_receipt(
        &self,
        state: &State,
        trigger: &Trigger,
    ) -> Option<np_rules_state_data::actions::WardPaymentCost> {
        np_rules_events_core::ward::ward_receipt(state, trigger)
    }

    fn bound_expend(&self, state: &State, event: EventId, trigger: &Trigger, threshold: u32) -> bool {
        np_rules_events_core::expend::bound_expend(state, event, trigger, threshold)
    }

    fn entered_using_escape(&self, state: &State, subject: ObjectRef, event: EventId) -> bool {
        np_rules_events_core::paid_entry_method::entered_using_escape(state, subject, event)
    }

    fn entered_using_surge(&self, state: &State, subject: ObjectRef, event: EventId) -> bool {
        np_rules_events_core::paid_entry_method::entered_using_surge(state, subject, event)
    }

    fn record_entry_paid_method(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<np_rules_state_data::events::subscriptions::EntryPaidMethod>, EventError> {
        np_rules_events_core::paid_entry_method::record_entry_paid_method(
            state,
            catalog,
            entry,
            |s, c, e, a, o| self.validate_cast_method_receipt(s, c, e, a, o),
        )
    }

    fn entry_cast_population_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
        subject: ObjectRef,
        event: EventId,
        population: &np_card_program::event_spec::subscriptions::EntryCastPopulation,
        source_entry_cast_holds: &dyn Fn(
            &State,
            SeatId,
            ObjectRef,
            EventId,
            Option<Zone>,
            np_card_program::event_spec::subscriptions::CasterScope,
        ) -> bool,
    ) -> Result<bool, EventError> {
        np_rules_events_core::entry_cast_population::holds(
            state,
            catalog,
            controller,
            subject,
            event,
            population,
            source_entry_cast_holds,
            |s, c, pred, ctx| {
                self.select_battlefield(
                    s,
                    c,
                    pred,
                    OccMatchContext {
                        controller: ctx.controller,
                        source: ctx.source,
                    },
                )
            },
            |s, c, r| self.current_characteristics(s, c, r),
        )
    }

    fn spell_targets_candidates(
        &self,
        state: &State,
        catalog: &Catalog,
        event: EventId,
    ) -> Option<(SeatId, Vec<(ObjectRef, SeatId)>)> {
        np_rules_events_core::spell_targets::spell_target_candidates(state, catalog, event)
    }

    fn spell_targets_source_observes(
        &self,
        subscription: &Subscription,
        controller: SeatId,
        caster: SeatId,
    ) -> bool {
        np_rules_events_core::spell_targets::source_observes(subscription, controller, caster)
    }

    fn spell_targets_matches_receipt(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
        subscription: &Subscription,
        source: ObjectRef,
    ) -> bool {
        np_rules_events_core::spell_targets::matches_receipt(
            state,
            catalog,
            trigger,
            subscription,
            source,
        )
    }

    fn bound_enlist_donor(
        &self,
        state: &State,
        catalog: &Catalog,
        cause: EventId,
        source: ObjectRef,
        controller: SeatId,
        definition: &str,
        ability: &str,
        reflexive: bool,
    ) -> Option<ObjectRef> {
        np_rules_events_core::enlist::bound_enlist_donor(
            state,
            catalog,
            cause,
            source,
            controller,
            definition,
            ability,
            reflexive,
            |s, r| self.enlist_receipt_is_valid(s, r),
        )
    }

    fn phasing_enlisted_power(
        &self,
        state: &State,
        catalog: &Catalog,
        phased_out: &[ObjectRef],
    ) -> Result<Vec<(ObjectRef, i32)>, EventError> {
        np_rules_events_core::phasing::phasing_enlisted_power(
            state,
            catalog,
            phased_out,
            |s, c, cause, src, ctrl, def, ab, refl| {
                self.bound_enlist_donor(s, c, cause, src, ctrl, def, ab, refl)
            },
            |s, c, r, stat| self.read_target_stat(s, c, r, stat),
        )
    }

    fn phasing_attached_damage_sources(
        &self,
        state: &State,
        catalog: &Catalog,
        phased_out: &[ObjectRef],
    ) -> Result<Vec<np_rules_state_data::events::damage::DamageSource>, EventError> {
        np_rules_events_core::phasing::phasing_attached_damage_sources(
            state,
            catalog,
            phased_out,
            |s, c, r| {
                np_rules_events_occurrences::occurrences::damage_source_for_object(self, s, c, r)
            },
        )
    }

    fn equipped_phasing_activation<'a>(
        &self,
        state: &'a State,
        entry: &StackEntry,
    ) -> Option<(&'a Event, Option<ObjectRef>)> {
        np_rules_events_core::phasing::equipped_phasing_activation(state, entry)
    }

    fn copied_phase_trigger_event(&self, state: &State, entry: &StackEntry) -> Option<EventId> {
        np_rules_events_core::phasing::copied_phase_trigger_event(state, entry)
    }
}
