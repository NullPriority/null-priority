#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::events::triggers::{TriggerId, TriggerSpec, Trigger, TriggerOrder, TriggerBatch, TriggerState};

use super::{DamageSource, EventError, EventId, EventKind, TriggerContext, emit_caused, tail};
use np_card_program::artifacts::{AbilityId, AbilityKind, CardId, Operation};
use np_rules_state_data::artifacts::Catalog;
pub use crate::host::{DelayBoundary, DelayCut, DelayedRegistration, DelayedTriggerRef};
use crate::host::EventsCoreHost;
use np_rules_state_data::effects::delayed::DelayedTrigger;
pub use np_rules_state_data::effects::delayed::{DelayClock, DelayRepetition, DelayedTriggerId};
use np_rules_state_data::state::{ObjectRef, SeatId, State};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeSet, VecDeque};


pub mod reanimation;


#[derive(Clone, Debug, Eq, PartialEq)]
pub enum TriggerProgress {
    Ready(Vec<Trigger>),
    Awaiting(TriggerOrder),
}


pub trait TriggerStateExt: Sized {
    fn waiting(&self) -> impl Iterator<Item = &Trigger>;
    fn waiting_from(&self, object: ObjectRef) -> bool;
    fn last_id(&self) -> u64;
    fn enqueue_bound(
        &mut self,
        spec: TriggerSpec,
        cause: EventId,
        context: TriggerContext,
        source_damage: Option<DamageSource>,
        discovery: EventId,
    ) -> Result<Trigger, EventError>;
    fn enqueue_granted_bound(
        &mut self,
        spec: TriggerSpec,
        cause: EventId,
        context: TriggerContext,
        source_damage: Option<DamageSource>,
        discovery: EventId,
        reflexive_body: Vec<Operation>,
    ) -> Result<Trigger, EventError>;
    fn enqueue_reflexive(
        &mut self,
        spec: TriggerSpec,
        cause: EventId,
        context: TriggerContext,
        reflexive_body: Vec<Operation>,
        reflexive_paid_x: Option<u32>,
    ) -> Result<Trigger, EventError>;
    fn reserve_ids(&self, count: usize) -> Result<(), EventError>;
    fn enqueue(&mut self, spec: TriggerSpec, cause: EventId) -> Result<(), EventError>;
    fn enqueue_inner(
        &mut self,
        spec: TriggerSpec,
        cause: EventId,
        context: TriggerContext,
        source_damage: Option<DamageSource>,
        discovery: Option<EventId>,
    ) -> Result<Trigger, EventError>;
    fn validate_catalog(&self, host: &dyn EventsCoreHost, catalog: &Catalog) -> Result<(), EventError>;
    fn validate(&self, host: &dyn EventsCoreHost, last_event: EventId) -> Result<(), EventError>;
}

impl TriggerStateExt for TriggerState {
    fn waiting(&self) -> impl Iterator<Item = &Trigger> {
        self.pending.iter().flat_map(|batch| batch.triggers.iter())
    }
    fn waiting_from(&self, object: ObjectRef) -> bool {
        self.waiting().any(|trigger| trigger.source == Some(object))
    }
    fn last_id(&self) -> u64 {
        self.last_trigger
    }
    fn enqueue_bound(
        &mut self,
        spec: TriggerSpec,
        cause: EventId,
        context: TriggerContext,
        source_damage: Option<DamageSource>,
        discovery: EventId,
    ) -> Result<Trigger, EventError> {
        self.enqueue_inner(spec, cause, context, source_damage, Some(discovery))
    }
    fn enqueue_granted_bound(
        &mut self,
        spec: TriggerSpec,
        cause: EventId,
        context: TriggerContext,
        source_damage: Option<DamageSource>,
        discovery: EventId,
        reflexive_body: Vec<Operation>,
    ) -> Result<Trigger, EventError> {
        self.reserve_ids(1)?;
        self.last_trigger += 1;
        let trigger = Trigger {
            id: TriggerId(self.last_trigger),
            source: spec.source,
            controller: spec.controller,
            card: spec.card,
            ability: spec.ability,
            cause,
            context,
            source_damage,
            discovery: Some(discovery),
            reflexive_body,
            reflexive_paid_x: None,
            granted: true,
        };
        match self.pending.back_mut() {
            Some(batch) if !batch.started => batch.triggers.push(trigger.clone()),
            _ => self.pending.push_back(TriggerBatch {
                started: false,
                triggers: vec![trigger.clone()],
            }),
        }
        Ok(trigger)
    }
    fn enqueue_reflexive(
        &mut self,
        spec: TriggerSpec,
        cause: EventId,
        context: TriggerContext,
        reflexive_body: Vec<Operation>,
        reflexive_paid_x: Option<u32>,
    ) -> Result<Trigger, EventError> {
        self.reserve_ids(1)?;
        self.last_trigger += 1;
        let trigger = Trigger {
            id: TriggerId(self.last_trigger),
            source: spec.source,
            controller: spec.controller,
            card: spec.card,
            ability: spec.ability,
            cause,
            context,
            source_damage: None,
            discovery: None,
            reflexive_body,
            reflexive_paid_x,
            granted: false,
        };
        match self.pending.back_mut() {
            Some(batch) if !batch.started => batch.triggers.push(trigger.clone()),
            _ => self.pending.push_back(TriggerBatch {
                started: false,
                triggers: vec![trigger.clone()],
            }),
        }
        Ok(trigger)
    }
    fn reserve_ids(&self, count: usize) -> Result<(), EventError> {
        self.last_trigger
            .checked_add(
                u64::try_from(count).map_err(|_| EventError::Invalid("too many triggers"))?,
            )
            .ok_or(EventError::Invalid("trigger ID exhausted"))?;
        Ok(())
    }
    fn enqueue(&mut self, spec: TriggerSpec, cause: EventId) -> Result<(), EventError> {
        self.enqueue_inner(spec, cause, TriggerContext::None, None, None)
            .map(|_| ())
    }
    fn enqueue_inner(
        &mut self,
        spec: TriggerSpec,
        cause: EventId,
        context: TriggerContext,
        source_damage: Option<DamageSource>,
        discovery: Option<EventId>,
    ) -> Result<Trigger, EventError> {
        self.reserve_ids(1)?;
        self.last_trigger += 1;
        let trigger = Trigger {
            id: TriggerId(self.last_trigger),
            source: spec.source,
            controller: spec.controller,
            card: spec.card,
            ability: spec.ability,
            cause,
            context,
            source_damage,
            discovery,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            granted: false,
        };
        match self.pending.back_mut() {
            Some(batch) if !batch.started => batch.triggers.push(trigger.clone()),
            _ => self.pending.push_back(TriggerBatch {
                started: false,
                triggers: vec![trigger.clone()],
            }),
        }
        Ok(trigger)
    }
    fn validate_catalog(&self, host: &dyn EventsCoreHost, catalog: &Catalog) -> Result<(), EventError> {
        for batch in &self.pending {
            for trigger in &batch.triggers {
                if matches!(trigger.context, TriggerContext::Ward { .. }) {
                    if catalog.schema_version() < 6 || trigger.ability != "ward" {
                        return Err(EventError::Invalid("ward trigger is outside its native artifact"));
                    }
                } else if trigger.granted {
                    if trigger.reflexive_body.is_empty() {
                        return Err(EventError::Invalid("granted trigger lacks embedded body"));
                    }
                } else if !host.is_inherent_player_speed_trigger(trigger)
                    && !host.cascade_is_trigger(trigger)
                    && host
                        .miracle_permission_ability_id(catalog, &trigger.card)
                        .is_none_or(|ability| ability != trigger.ability)
                    && host
                        .suspend_permission_ability_id(catalog, &trigger.card)
                        .is_none_or(|ability| ability != trigger.ability)
                {
                    validate_program(catalog, &trigger.card, &trigger.ability)?;
                }
            }
        }
        for delay in &self.delayed {
            if delay.requires_live_source != source_bound_return(catalog, &delay.spec.ability)
                || (delay.requires_live_source && (delay.spec.source.is_none() || delay.referred().len() != 1))
            {
                return Err(EventError::Invalid("delayed source requirement disagrees with program"));
            }
            validate_program(catalog, &delay.spec.card, &delay.spec.ability)?;
        }
        Ok(())
    }
    fn validate(&self, host: &dyn EventsCoreHost, last_event: EventId) -> Result<(), EventError> {
        let mut previous_trigger = TriggerId(0);
        for (index, batch) in self.pending.iter().enumerate() {
            if batch.triggers.is_empty() || index > 0 && batch.started {
                return Err(EventError::Invalid("invalid waiting trigger batch"));
            }
            for trigger in &batch.triggers {
                if trigger.id <= previous_trigger
                    || trigger.id.0 > self.last_trigger
                    || trigger.card.is_empty()
                    || trigger.ability.is_empty()
                    || trigger.cause.0 == 0
                    || trigger.cause > last_event
                    || (!trigger.context.is_none() && trigger.discovery.is_none())
                    || trigger.discovery.is_some_and(|discovery| {
                        discovery <= trigger.cause || discovery > last_event
                    })
                {
                    return Err(EventError::Invalid("invalid waiting trigger receipt"));
                }
                previous_trigger = trigger.id;
            }
        }
        let mut previous_delay = DelayedTriggerId(0);
        for delay in &self.delayed {
            if delay.id <= previous_delay
                || delay.id.0 > self.last_delay
            {
                return Err(EventError::Invalid("invalid delayed trigger receipt"));
            }
            host.delayed_validate_receipt(delay, last_event)?;
            previous_delay = delay.id;
        }
        Ok(())
    }
}

/// Return whether any waiting (not yet placed on the stack) trigger exists.
pub fn has_waiting_triggers(state: &State) -> bool {
    state.events.triggers.waiting().next().is_some()
}

/// Return whether any waiting (not yet placed on the stack) trigger originated from `object`.
pub fn has_waiting_trigger_from(state: &State, object: ObjectRef) -> bool {
    state.events.triggers.waiting_from(object)
}

/// Return all waiting triggers whose exact source object is `object`.
pub fn waiting_triggers_for_source(state: &State, object: ObjectRef) -> Vec<Trigger> {
    state
        .events
        .triggers
        .waiting()
        .filter(|trigger| trigger.source == Some(object))
        .cloned()
        .collect()
}

/// Enqueue a CR 603.8 state-triggered ability unless an instance from the
/// same `(source, ability)` is already waiting in the trigger queue.
pub fn enqueue_state_trigger(
    state: &mut State,
    spec: TriggerSpec,
    cause: EventId,
) -> Result<bool, EventError> {
    if cause.0 == 0 || cause > state.events.last_event() {
        return Err(EventError::Invalid("state trigger cause is not committed"));
    }
    let duplicate = state.events.triggers.waiting().any(|trigger| {
        trigger.source == spec.source && trigger.ability == spec.ability
    });
    if duplicate {
        return Ok(false);
    }
    state.events.triggers.enqueue(spec, cause)?;
    Ok(true)
}

fn next_batch_actor(batch: &TriggerBatch, apnap: &[SeatId]) -> Option<SeatId> {
    apnap.iter().copied().find(|seat| {
        batch
            .triggers
            .iter()
            .any(|trigger| trigger.controller == *seat)
    })
}

fn remove_actor_triggers(pending: &mut VecDeque<TriggerBatch>, actor: SeatId) {
    let Some(batch) = pending.front_mut() else {
        return;
    };
    batch.triggers.retain(|trigger| trigger.controller != actor);
    if batch.triggers.is_empty() {
        pending.pop_front();
    }
}

/// Return the next APNAP controller group from the first pending batch.
/// A singleton is placed automatically. Multiples need a pilot order.
pub fn next_triggers(
    host: &dyn EventsCoreHost,
    state: &mut State,
    apnap: &[SeatId],
) -> Result<TriggerProgress, EventError> {
    let active: BTreeSet<_> = apnap.iter().copied().collect();
    if apnap != host.apnap_order(state) {
        return Err(EventError::Invalid(
            "trigger batch needs the current APNAP order",
        ));
    }
    let pending = &mut state.events.triggers.pending;
    while let Some(batch) = pending.front_mut() {
        batch
            .triggers
            .retain(|trigger| active.contains(&trigger.controller));
        let Some(actor) = next_batch_actor(batch, apnap) else {
            pending.pop_front();
            continue;
        };
        batch.started = true;
        let triggers = batch
            .triggers
            .iter()
            .filter(|trigger| trigger.controller == actor)
            .cloned()
            .collect::<Vec<_>>();
        if triggers.len() > 1 {
            return Ok(TriggerProgress::Awaiting(TriggerOrder { actor, triggers }));
        }
        remove_actor_triggers(pending, actor);
        return Ok(TriggerProgress::Ready(triggers));
    }
    Ok(TriggerProgress::Ready(Vec::new()))
}

/// Rebind a serialized offer to the still-waiting APNAP group.
pub fn validate_trigger_order(
    host: &dyn EventsCoreHost,
    state: &State,
    order: &TriggerOrder,
) -> Result<(), EventError> {
    let apnap = host.apnap_order(state);
    let Some(batch) = state.events.triggers.pending.front() else {
        return Err(EventError::Invalid("trigger batch is absent"));
    };
    if !batch.started
        || order.triggers.len() < 2
        || next_batch_actor(batch, &apnap) != Some(order.actor)
    {
        return Err(EventError::Invalid(
            "trigger batch actor or boundary changed",
        ));
    }
    if !batch
        .triggers
        .iter()
        .filter(|trigger| trigger.controller == order.actor)
        .eq(order.triggers.iter())
    {
        return Err(EventError::Invalid(
            "trigger order does not name the waiting occurrences",
        ));
    }
    Ok(())
}

/// Validate the complete bottom-to-top permutation before removing its group.
pub fn order_triggers(
    host: &dyn EventsCoreHost,
    state: &mut State,
    order: &TriggerOrder,
    refs: &[TriggerId],
) -> Result<Vec<Trigger>, EventError> {
    validate_trigger_order(host, state, order)?;
    let ids: BTreeSet<_> = refs.iter().copied().collect();
    if ids.len() != refs.len() || ids != order.triggers.iter().map(|trigger| trigger.id).collect() {
        return Err(EventError::Invalid(
            "trigger order must use each occurrence exactly once",
        ));
    }
    let ordered = refs
        .iter()
        .filter_map(|id| order.triggers.iter().find(|trigger| trigger.id == *id))
        .cloned()
        .collect();
    remove_actor_triggers(&mut state.events.triggers.pending, order.actor);
    Ok(ordered)
}

fn validate_program(catalog: &Catalog, card: &str, ability: &str) -> Result<(), EventError> {
    let Some(definition) = catalog.card(card) else {
        return Err(EventError::Unsupported(
            "trigger has no native card definition",
        ));
    };
    if !definition.abilities.iter().any(|candidate| {
        candidate.id == ability && matches!(candidate.kind, AbilityKind::Triggered { .. })
    }) && !definition.prepared_next_cast_pair().is_some_and(|(_, companion)| companion.id == ability)
        && catalog.reanimation_companion(card, ability).is_none() {
        return Err(EventError::Unsupported("trigger lacks its native ability"));
    }
    Ok(())
}
/// Schedule one closed occurrence for a represented future step boundary.
pub fn schedule_trigger(
    host: &dyn EventsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    clock: DelayClock,
    spec: TriggerSpec,
    cause: EventId,
) -> Result<DelayedTriggerId, EventError> {
    let registration = super::has_event_time(state).then_some(DelayedRegistration {
        repetition: DelayRepetition::Once,
        expires_turn: None,
        referred: Vec::new(),
    });
    schedule_delay(host, state, catalog, clock, spec, cause, registration)
}

pub fn schedule_registered_trigger(
    host: &dyn EventsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    clock: DelayClock,
    spec: TriggerSpec,
    cause: EventId,
    registration: DelayedRegistration,
) -> Result<DelayedTriggerId, EventError> {
    if !super::has_event_time(state) {
        return Err(EventError::Unsupported("registered delayed triggers need exact event time"));
    }
    schedule_delay(host, state, catalog, clock, spec, cause, Some(registration))
}

fn source_bound_return(catalog: &Catalog, ability: &str) -> bool {
    catalog.ability(ability).is_some_and(|ab| matches!(ab.instructions.as_slice(),
        [Operation::OptionalControlled { optional }]
            if matches!(optional.body.as_slice(), [Operation::ApplyDelayedReferredObject {
                action: np_card_program::artifacts::instruction::DelayedFixedObjectAction::ReturnWhileSourcePresent,
            }])
    ))
}

fn schedule_delay(
    host: &dyn EventsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    clock: DelayClock,
    spec: TriggerSpec,
    cause: EventId,
    registration: Option<DelayedRegistration>,
) -> Result<DelayedTriggerId, EventError> {
    if super::event_at(state, cause).is_none() || !state.player(spec.controller)?.in_game {
        return Err(EventError::Invalid("invalid delay authority"));
    }
    validate_program(catalog, &spec.card, &spec.ability)?;
    let group = catalog.ability(&spec.ability).is_some_and(|ability| ability.is_created_group_sacrifice());
    let group_cause = matches!(super::event_at(state, cause).map(|row| &row.kind),
        Some(EventKind::Scheduler(np_rules_state_data::scheduler::SchedulerEvent::CreatedTokenGroupCleanup { .. })));
    if group != group_cause || group && (!matches!(clock, DelayClock::EndStep { .. })
        || !registration.as_ref().is_some_and(|r| r.repetition == DelayRepetition::Once
            && r.expires_turn.is_none() && host.valid_created_token_group(state, &spec, cause, &r.referred))
        || state.events.triggers.delayed.iter().any(|delay|
            delay.cause == cause || super::event_at(state, delay.cause).is_some_and(|old|
                matches!(old.kind, EventKind::Scheduler(np_rules_state_data::scheduler::SchedulerEvent::CreatedTokenGroupCleanup { .. }))
                    && old.cause == super::event_at(state, cause).and_then(|row| row.cause))))
    {
        return Err(EventError::Invalid("invalid or repeated created-token group registration"));
    }
    let id = DelayedTriggerId(
        state.events.triggers.last_delay
            .checked_add(1)
            .ok_or(EventError::Invalid("delay ID exhausted"))?,
    );
    let linked = linked_boundary_program(catalog, &spec);
    let reanimation = reanimation::is_receipt(state, cause);
    if reanimation && registration.is_none() {
        return Err(EventError::Invalid("reanimation departure requires timed registration"));
    }
    let mut row = match registration {
        Some(registration) => host.delayed_new_registered(
            state, id, clock, spec, cause, registration, linked.is_some() || reanimation,
        )?,
        None => host.delayed_new_legacy(id, clock, spec, cause),
    };
    row.requires_live_source = source_bound_return(catalog, &row.spec.ability);
    if row.requires_live_source && (row.spec.source.is_none() || row.referred().len() != 1) {
        return Err(EventError::Invalid("source-bound return needs a source and one graveyard arrival"));
    }
    host.delayed_validate_receipt(&row, tail(state))?;
    reanimation::validate_registration(state, catalog, &row)?;
    if reanimation && state.events.triggers.delayed.iter().any(|prior|
        reanimation::is_receipt(state, prior.cause)
            && super::event_at(state, prior.cause).and_then(|event| event.cause)
                == super::event_at(state, cause).and_then(|event| event.cause))
    {
        return Err(EventError::Invalid("reanimation arrival registered twice"));
    }
    validate_saga_cast_rider(state, catalog, &row)?;
    validate_creature_enchantment_watcher(state, catalog, &row)?;
    validate_granted_turn_loss(state, catalog, &row)?;
    validate_linked_boundary_history(state, &row, linked)?;
    state.events.triggers.last_delay = id.0;
    state.events.triggers.delayed.push(row);
    Ok(id)
}

pub fn enqueue_reflexive_trigger(
    state: &mut State,
    spec: TriggerSpec,
    cause: EventId,
    context: TriggerContext,
    reflexive_body: Vec<np_card_program::artifacts::instruction::Operation>,
    reflexive_paid_x: Option<u32>,
) -> Result<Trigger, EventError> {
    state.events.triggers.enqueue_reflexive(
        spec,
        cause,
        context,
        reflexive_body,
        reflexive_paid_x,
    )
}

pub fn advance_delays(
    host: &dyn EventsCoreHost,
    state: &mut State,
    clock: DelayClock,
) -> Result<(), EventError> {
    apply_delayed_cut(host, state, DelayBoundary::Legacy(clock))
}

pub fn advance_delays_at(
    host: &dyn EventsCoreHost,
    state: &mut State,
    boundary: EventId,
) -> Result<(), EventError> {
    let boundary = host.delayed_prepare_actual_boundary(state, boundary)?;
    apply_delayed_cut(host, state, boundary)
}

pub fn advance_attack_delays_at(
    host: &dyn EventsCoreHost,
    state: &mut State,
    event: EventId,
) -> Result<(), EventError> {
    if state.events.triggers.delayed.iter().any(DelayedTrigger::awaits_attack) {
        let boundary = host.delayed_prepare_attack_boundary(state, event)?;
        apply_delayed_cut(host, state, boundary)?;
    }
    Ok(())
}

pub fn advance_spell_cast_delays_at(
    host: &dyn EventsCoreHost,
    state: &mut State,
    cast_event: EventId,
    facts: &np_rules_state_data::layers::CharacteristicFacts,
) -> Result<(), EventError> {
    let Some(EventKind::SpellCast { seat, source, .. }) =
        super::event_at(state, cast_event).map(|row| &row.kind)
    else {
        return Err(EventError::Invalid(
            "spell-cast delay watcher requires a committed SpellCast event",
        ));
    };
    let (caster, spell_source) = (*seat, *source);
    if spell_source != facts.reference {
        return Err(EventError::Invalid(
            "spell-cast delay watcher facts do not match the committed SpellCast object",
        ));
    }
    let turn = crate::compat::turn(state).number;
    let owner = &state.events.triggers;
    let cut = host.delayed_prepare_spell_cast_cut(state, &owner.delayed, cast_event, turn, caster, facts)?;
    publish_watched_occurrence(host, state, cut, cast_event, spell_source)
}

pub fn advance_entry_delays_at(
    host: &dyn EventsCoreHost,
    state: &mut State,
    event: EventId,
) -> Result<(), EventError> {
    if !state.events.triggers.delayed.iter().any(|delay| matches!(
        delay.clock, DelayClock::SameTurnCreatureOrEnchantmentEntry { .. }
    )) {
        return Ok(());
    }
    let (cut, entrant) = host.delayed_prepare_arrival_cut(state, &state.events.triggers.delayed, event)?;
    let Some(entrant) = entrant else { return Ok(()); };
    publish_watched_occurrence(host, state, cut, event, entrant)
}

fn publish_watched_occurrence(
    host: &dyn EventsCoreHost,
    state: &mut State, cut: DelayCut, boundary: EventId, subject: ObjectRef,
) -> Result<(), EventError> {
    state.events.triggers.reserve_ids(cut.fired.len())?;
    let event_span = cut
        .fired
        .len()
        .checked_mul(2)
        .ok_or(EventError::Invalid("too many delays"))?;
    super::history::reserve_event_ids(state, event_span, "event ID exhausted")?;
    state.events.triggers.delayed = cut.rows;
    for delay in cut.fired {
        let event = emit_caused(
            state,
            delay.cause,
            EventKind::DelayedTriggerFired {
                trigger: delay.id,
                controller: delay.spec.controller,
                clock: delay.clock,
                boundary: Some(boundary),
                referred: vec![subject],
            },
        )?;
        host.enqueue_discovery(
            state,
            event,
            delay.spec,
            TriggerContext::Delayed { event },
            None,
        )?;
    }
    Ok(())
}

fn apply_delayed_cut(
    host: &dyn EventsCoreHost,
    state: &mut State, boundary: DelayBoundary,
) -> Result<(), EventError> {
    let owner = &state.events.triggers;
    let cut = host.delayed_prepare_cut(state, &owner.delayed, boundary)?;
    owner.reserve_ids(cut.fired.len())?;
    let event_span = cut
        .fired
        .len()
        .checked_mul(2)
        .ok_or(EventError::Invalid("too many delays"))?;
    super::history::reserve_event_ids(state, event_span, "event ID exhausted")?;
    state.events.triggers.delayed = cut.rows;
    for delay in cut.fired {
        let clock = boundary.clock().ok_or(EventError::Invalid("delay fired without a clock"))?;
        let actual = boundary.event();
        let event = emit_caused(
            state,
            delay.cause,
            EventKind::DelayedTriggerFired {
                trigger: delay.id,
                controller: delay.spec.controller,
                clock,
                boundary: actual,
                referred: delay.referred().to_vec(),
            },
        )?;
        if actual.is_some() {
            host.enqueue_discovery(
                state, event, delay.spec, TriggerContext::Delayed { event }, None,
            )?;
        } else {
            state.events.triggers.enqueue(delay.spec, event)?;
        }
    }
    Ok(())
}

fn registered_firing<'a>(
    host: &dyn EventsCoreHost,
    state: &'a State, event: EventId,
) -> Option<(&'a DelayedTrigger, EventId)> {
    let row = super::event_at(state, event)?;
    let EventKind::DelayedTriggerFired {
        trigger: id, controller, clock, boundary: Some(boundary), referred,
    } = &row.kind else {
        return None;
    };
    if *boundary >= event || super::event_time(state, *boundary) != super::event_time(state, event) {
        return None;
    }
    let delay = state.events.triggers.delayed.iter().find(|delay| {
        delay.id == *id && row.cause == Some(delay.cause) && delay.spec.controller == *controller
    })?;
    let valid = match *clock {
        DelayClock::SameTurnSpellCast { .. } => {
            delay.clock == *clock
                && host.delayed_proves_spell_cast_firing(delay, state, *boundary, *clock, referred)
        }
        DelayClock::SameTurnCreatureOrEnchantmentEntry { .. } =>
            delay.clock == *clock && host.delayed_proves_arrival_firing(state, delay, *boundary, referred),
        _ => delay.referred() == referred && host.delayed_proves_firing(delay, state, *boundary, *clock),
    };
    valid.then_some((delay, *boundary))
}

pub fn valid_delayed_binding(
    host: &dyn EventsCoreHost,
    state: &State, trigger: &Trigger, event: EventId,
) -> bool {
    registered_firing(host, state, event).is_some_and(|(delay, _)| {
        trigger.cause == event && delay.spec.controller == trigger.controller
            && delay.spec.source == trigger.source && delay.spec.card == trigger.card
            && delay.spec.ability == trigger.ability
    })
}

pub fn created_token_group_firing<'a>(
    host: &dyn EventsCoreHost,
    state: &'a State, entry: &np_rules_state_data::scheduler::StackEntry,
) -> Option<&'a [ObjectRef]> {
    let TriggerContext::Delayed { event } = entry.trigger_context else { return None; };
    let (delay, _) = registered_firing(host, state, event)?;
    (entry.object.kind == np_rules_state_data::scheduler::StackKind::TriggeredAbility
        && entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
        && entry.object.controller == delay.spec.controller && entry.object.source == delay.spec.source
        && entry.object.program.card == delay.spec.card
        && entry.object.program.ability.as_deref() == Some(delay.spec.ability.as_str())
        && host.valid_created_token_group(state, &delay.spec, delay.cause, delay.referred()))
        .then(|| delay.referred())
}

pub fn validate_saga_cast_rider_history(
    host: &dyn EventsCoreHost,
    state: &State, catalog: &Catalog,
) -> Result<(), EventError> {
    reanimation::validate_history(host, state, catalog, &state.events.triggers.delayed)?;
    for delay in &state.events.triggers.delayed {
        validate_saga_cast_rider(state, catalog, delay)?;
        validate_creature_enchantment_watcher(state, catalog, delay)?;
        validate_granted_turn_loss(state, catalog, delay)?;
        validate_linked_boundary_history(state, delay, linked_boundary_program(catalog, &delay.spec))?;
    }
    use np_rules_state_data::scheduler::SchedulerEvent;
    for row in super::journal(state) {
        let EventKind::Scheduler(SchedulerEvent::ExtraTurnScheduled { entry }) = &row.kind else { continue; };
        let Some(source) = &entry.source else { continue; };
        if let Some((ability, _)) = granted_turn_source_ability(state, catalog, row.id, source, entry.player)
            && matches!(ability.instructions.as_slice(), [Operation::ExtraTurnWithEndStepLoss { .. }])
            && state.events.triggers.delayed.iter().filter(|delay| delay.cause == row.id).count() != 1
        {
            return Err(EventError::Invalid("granted-turn loss lost its single delayed registration"));
        }
    }
    Ok(())
}

fn linked_boundary_program<'a>(catalog: &'a Catalog, spec: &TriggerSpec)
    -> Option<(&'a str, bool)>
{
    use np_card_program::artifacts::instruction::DelayedScheduleTiming;
    let parent = catalog.ability(spec.ability.strip_suffix(":delayed:1")?)?;
    let child = catalog.ability(&spec.ability)?;
    if !np_card_program::artifacts::projection::verify_scheduled_linked_return(parent, child, 1) {
        return None;
    }
    let Some(Operation::ScheduleDelayedTrigger { timing, .. }) = parent.instructions.last() else {
        return None;
    };
    Some((&parent.id, *timing == DelayedScheduleTiming::LinkedReturnNextCombat))
}

fn validate_linked_boundary_history(
    state: &State, delay: &DelayedTrigger, program: Option<(&str, bool)>,
) -> Result<(), EventError> {
    use np_rules_state_data::scheduler::SchedulerEvent;

    let Some((parent, next_combat)) = program else {
        if matches!(delay.clock, DelayClock::BeginningCombat { .. }) {
            return Err(EventError::Invalid("beginning-combat registration lost its linked return pair"));
        }
        return Ok(());
    };
    let invalid = || EventError::Invalid("linked return registration differs from its source or boundary");
    let source = delay.spec.source.ok_or_else(invalid)?;
    let valid_source = state.recognized_incarnation(source)
        && state.retained_object_definition(source.id) == Some(delay.spec.card.as_str());
    let valid_origin = super::event_at(state, delay.cause).is_some_and(|row| match &row.kind {
        EventKind::SpellCast { seat, ability, source: cast, .. }
        | EventKind::AbilityActivated { seat, ability, source: cast, .. } =>
            *seat == delay.spec.controller && ability == parent && *cast == source,
        EventKind::Scheduler(SchedulerEvent::StackAdded {
            controller, disclosure: Some(disclosure), ..
        }) => *controller == delay.spec.controller && disclosure.source == source
            && disclosure.program.card == delay.spec.card
            && disclosure.program.ability.as_deref() == Some(parent),
        _ => false,
    });
    if valid_source && valid_origin && !delay.requires_live_source
        && delay.exact_linked_boundary_registration(next_combat)
    {
        Ok(())
    } else {
        Err(invalid())
    }
}

fn validate_creature_enchantment_watcher(
    state: &State, catalog: &Catalog, delay: &DelayedTrigger,
) -> Result<(), EventError> {
    use np_card_program::artifacts::instruction::DelayedScheduleTiming;
    use np_rules_state_data::scheduler::SchedulerEvent;
    let parent_key = delay.spec.ability.strip_suffix(":delayed:0");
    let parent = parent_key.and_then(|id| catalog.ability(id));
    let authored = parent.is_some_and(|parent| {
        matches!(parent.kind, AbilityKind::Spell) && parent.targets.is_empty()
            && parent.target_groups.is_empty() && !parent.has_mode_shape()
            && matches!(parent.instructions.as_slice(), [Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::SameTurnCreatureOrEnchantmentEntries,
                ability_id, bind_source: false, object_binding: None,
            }] if ability_id == &delay.spec.ability)
            && catalog.ability(&delay.spec.ability).is_some_and(|child|
                child.targets.is_empty() && child.target_groups.is_empty() && !child.has_mode_shape()
                && child.costs.is_none() && matches!(child.instructions.as_slice(), [Operation::Draw { amount: 1 }]))
    });
    let entry_watch = matches!(delay.clock, DelayClock::SameTurnCreatureOrEnchantmentEntry { .. });
    if !authored && !entry_watch { return Ok(()); }
    let valid_origin = super::event_at(state, delay.cause).is_some_and(|row| match &row.kind {
        EventKind::SpellCast { seat, ability, .. } =>
            *seat == delay.spec.controller && Some(ability.as_str()) == parent_key,
        EventKind::Scheduler(SchedulerEvent::StackAdded { controller, disclosure: Some(disclosure), .. }) =>
            *controller == delay.spec.controller && disclosure.program.ability.as_deref() == parent_key,
        _ => false,
    });
    if authored && entry_watch && valid_origin
        && matches!(delay.clock, DelayClock::SameTurnCreatureOrEnchantmentEntry { turn, .. }
            if super::event_time(state, delay.cause).is_some_and(|stamp| stamp.turn_sequence == turn))
    {
        return Ok(());
    }
    Err(EventError::Invalid("saved creature or enchantment entry watcher lost its resolving spell"))
}

fn validate_saga_cast_rider(state: &State, catalog: &Catalog, delay: &DelayedTrigger) -> Result<(), EventError> {
    use np_card_program::artifacts::instruction::{DelayedScheduleTiming, NextCastSpellScope};
    let authored = delay.spec.ability.strip_suffix(":delayed:0").and_then(|id| catalog.ability(id))
        .and_then(|parent| match parent.instructions.as_slice() {
            [Operation::ScheduleDelayedTrigger { timing: DelayedScheduleTiming::SagaCastRider { rider }, .. }] =>
                Some((parent, *rider)),
            _ => None,
        });
    let repeated_cast = delay.repeats() && matches!(delay.clock,
        DelayClock::SameTurnSpellCast { scope, .. } if scope != NextCastSpellScope::Creature);
    if authored.is_none() && !repeated_cast {
        return Ok(());
    }
    let invalid = || EventError::Invalid("saved recurring cast watcher differs from its Saga chapter occurrence");
    let (parent, rider) = authored.ok_or_else(invalid)?;
    let companion = catalog.ability(&delay.spec.ability).ok_or_else(invalid)?;
    let EventKind::TriggerDiscovered { occurrence } = &super::event_at(state, delay.cause).ok_or_else(invalid)?.kind
        else { return Err(invalid()); };
    if !repeated_cast || !rider.matches_pair(parent, companion)
        || delay.spec.source.is_some() || !delay.referred().is_empty()
        || occurrence.controller != delay.spec.controller || occurrence.card != delay.spec.card
        || occurrence.ability != parent.id
        || !matches!(delay.clock, DelayClock::SameTurnSpellCast {
            caster, scope, maximum_mana_value: None, turn,
        } if caster == delay.spec.controller && scope == rider.scope()
            && super::event_time(state, delay.cause).is_some_and(|stamp| stamp.turn_sequence == turn))
    {
        return Err(invalid());
    }
    Ok(())
}

fn validate_granted_turn_loss(state: &State, catalog: &Catalog, delay: &DelayedTrigger) -> Result<(), EventError> {
    use np_rules_state_data::scheduler::SchedulerEvent;
    use np_card_program::artifacts::{AbilityKind, TriggerEvent};
    let is_loss = catalog.ability(&delay.spec.ability).is_some_and(|ability|
        matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary })
            && ability.instructions == [Operation::LoseControllerAtGrantedEndStep]);
    let Some(EventKind::Scheduler(SchedulerEvent::ExtraTurnScheduled { entry })) =
        super::event_at(state, delay.cause).map(|row| &row.kind)
    else {
        return if is_loss { Err(EventError::Invalid("granted-turn loss lacks the original grant")) } else { Ok(()) };
    };
    let invalid = || EventError::Invalid("granted-turn loss differs from its exact extra turn spell");
    let Some(source) = &entry.source else { return Err(invalid()); };
    if !is_loss || delay.spec.source.is_some() || entry.player != delay.spec.controller
        || source.instruction != np_card_program::artifacts::InstructionPath::flat(0).ok_or_else(invalid)?
        || !delay.exact_linked_boundary_registration(false)
        || delay.clock != (DelayClock::EndStep { turn: entry.created_sequence })
    {
        return Err(invalid());
    }
    let matched = granted_turn_source_ability(state, catalog, delay.cause, source, entry.player)
        .is_some_and(|(ability, card)| {
            card == delay.spec.card && matches!(ability.kind, AbilityKind::Spell)
                && ability.instructions == [Operation::ExtraTurnWithEndStepLoss { ability_id: delay.spec.ability.clone() }]
        });
    if !matched { return Err(invalid()); }
    Ok(())
}

fn granted_turn_source_ability<'a>(
    state: &'a State, catalog: &'a Catalog, grant: EventId,
    source: &np_rules_state_data::scheduler::TurnGrantSource, player: SeatId,
) -> Option<(&'a np_card_program::artifacts::AbilityDefinition, &'a str)> {
    use np_rules_state_data::scheduler::SchedulerEvent;
    super::journal(state).iter().take_while(|row| row.id < grant).find_map(|row| {
        let EventKind::Scheduler(SchedulerEvent::StackAdded { stack, controller, disclosure: Some(disclosure) }) = &row.kind
        else { return None; };
        if *stack != source.stack || *controller != player || Some(disclosure.source) != source.object {
            return None;
        }
        let ability = catalog.ability(disclosure.program.ability.as_deref()?)?;
        Some((ability, disclosure.program.card.as_str()))
    })
}

pub fn granted_turn_loss_firing(
    host: &dyn EventsCoreHost,
    state: &State, entry: &np_rules_state_data::scheduler::StackEntry,
) -> bool {
    use np_rules_state_data::scheduler::{SchedulerEvent, StackKind};
    let TriggerContext::Delayed { event } = entry.trigger_context else { return false; };
    let Some((delay, _)) = registered_firing(host, state, event) else { return false; };
    entry.object.kind == StackKind::TriggeredAbility
        && entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
        && entry.object.controller == delay.spec.controller && entry.object.source == delay.spec.source
        && entry.object.program.card == delay.spec.card
        && entry.object.program.ability.as_deref() == Some(delay.spec.ability.as_str())
        && matches!(super::event_at(state, delay.cause).map(|row| &row.kind),
            Some(EventKind::Scheduler(SchedulerEvent::ExtraTurnScheduled { .. })))
}

pub fn validate_delayed_firings(
    host: &dyn EventsCoreHost,
    state: &State,
) -> Result<(), EventError> {
    use np_rules_state_data::scheduler::SchedulerEvent;
    let mut cohorts = BTreeSet::new();
    for delay in &state.events.triggers.delayed {
        if let Some(row) = super::event_at(state, delay.cause)
            && matches!(row.kind, EventKind::Scheduler(SchedulerEvent::CreatedTokenGroupCleanup { .. }))
            && (!row.cause.is_some_and(|creation| cohorts.insert(creation))
                || !host.valid_created_token_group(state, &delay.spec, delay.cause, delay.referred()))
        {
            return Err(EventError::Invalid("saved token group differs from its creation"));
        }
    }
    let mut boundaries = BTreeSet::new();
    for row in super::journal(state) {
        if matches!(row.kind, EventKind::DelayedTriggerFired { .. })
            && !registered_firing(host, state, row.id).is_some_and(|(delay, boundary)| {
                boundaries.insert((delay.id, boundary))
            })
        {
            return Err(EventError::Invalid("saved delayed firing lacks its exact original registration or step"));
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::ext_prelude::*;
    use super::*;
    use np_rules_state_data::state::ObjectId;

    #[test]
    fn waiting_trigger_source_lookup_is_exact() {
        let mut triggers = TriggerState::default();
        let battle = ObjectRef {
            id: ObjectId(1),
            incarnation: 1,
        };
        let other = ObjectRef {
            id: ObjectId(2),
            incarnation: 1,
        };
        let stale = ObjectRef {
            id: ObjectId(1),
            incarnation: 0,
        };
        assert!(triggers.waiting().next().is_none());
        assert!(!triggers.waiting_from(battle));

        triggers
            .enqueue(
                TriggerSpec {
                    source: Some(battle),
                    controller: SeatId(0),
                    card: "card-a".into(),
                    ability: "ab-1".into(),
                },
                EventId(1),
            )
            .unwrap();

        assert!(triggers.waiting().next().is_some());
        assert!(triggers.waiting_from(battle));
        assert!(!triggers.waiting_from(other));
        assert!(!triggers.waiting_from(stale));
    }

    #[test]
    fn apnap_helpers_pick_next_actor_and_remove_group() {
        let mut triggers = TriggerState::default();
        let apnap = [SeatId(1), SeatId(0)];
        for (seat, ability) in [(SeatId(0), "s0"), (SeatId(1), "s1a"), (SeatId(1), "s1b")] {
            triggers
                .enqueue(
                    TriggerSpec {
                        source: None,
                        controller: seat,
                        card: "card".into(),
                        ability: ability.into(),
                    },
                    EventId(1),
                )
                .unwrap();
        }
        assert_eq!(
            next_batch_actor(triggers.pending.front().unwrap(), &apnap),
            Some(SeatId(1))
        );
        remove_actor_triggers(&mut triggers.pending, SeatId(1));
        assert_eq!(
            next_batch_actor(triggers.pending.front().unwrap(), &apnap),
            Some(SeatId(0))
        );
        remove_actor_triggers(&mut triggers.pending, SeatId(0));
        assert!(triggers.pending.is_empty());
    }

    #[test]
    fn validate_rejects_future_or_non_monotonic_trigger_receipts() {
        let mut triggers = TriggerState::default();
        triggers
            .enqueue(
                TriggerSpec {
                    source: None,
                    controller: SeatId(0),
                    card: "card".into(),
                    ability: "ab".into(),
                },
                EventId(2),
            )
            .unwrap();
        triggers.validate(&crate::test_host::TestHost, EventId(2)).unwrap();
        assert!(triggers.validate(&crate::test_host::TestHost, EventId(1)).is_err());

        triggers.pending.back_mut().unwrap().triggers[0].discovery = Some(EventId(2));
        assert!(triggers.validate(&crate::test_host::TestHost, EventId(5)).is_err());
        triggers.pending.back_mut().unwrap().triggers[0].discovery = Some(EventId(3));
        triggers.validate(&crate::test_host::TestHost, EventId(3)).unwrap();
        assert!(triggers.validate(&crate::test_host::TestHost, EventId(2)).is_err());

        triggers
            .enqueue(
                TriggerSpec {
                    source: None,
                    controller: SeatId(0),
                    card: "card".into(),
                    ability: "ab2".into(),
                },
                EventId(2),
            )
            .unwrap();
        triggers.pending.back_mut().unwrap().triggers[1].id = TriggerId(1);
        assert!(triggers.validate(&crate::test_host::TestHost, EventId(3)).is_err());
    }
}
