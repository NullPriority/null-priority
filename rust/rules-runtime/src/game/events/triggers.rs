use super::{DamageSource, EventError, EventId, EventKind, TriggerContext, emit_caused, tail};
use crate::game::artifacts::{AbilityId, AbilityKind, CardId, Catalog};
use crate::game::scheduler::apnap_order;
use crate::game::state::{ObjectRef, SeatId, State};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeSet, VecDeque};

#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd, Serialize, Deserialize)]
#[serde(transparent)]
pub struct TriggerId(pub u64);

#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd, Serialize, Deserialize)]
#[serde(transparent)]
pub struct DelayedTriggerId(pub u64);

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TriggerSpec {
    pub source: Option<ObjectRef>,
    pub controller: SeatId,
    pub card: CardId,
    pub ability: AbilityId,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Trigger {
    pub id: TriggerId,
    pub source: Option<ObjectRef>,
    pub controller: SeatId,
    pub card: CardId,
    pub ability: AbilityId,
    pub cause: EventId,
    #[serde(default, skip_serializing_if = "TriggerContext::is_none")]
    pub context: TriggerContext,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_damage: Option<DamageSource>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub discovery: Option<EventId>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TriggerOrder {
    pub actor: SeatId,
    pub triggers: Vec<Trigger>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum TriggerProgress {
    Ready(Vec<Trigger>),
    Awaiting(TriggerOrder),
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "boundary", rename_all = "snake_case")]
pub enum DelayClock {
    EndStep { turn: u64 },
    Upkeep { turn: u64, active: SeatId },
}

impl DelayClock {
    fn is_due(self, boundary: Self) -> bool {
        match (self, boundary) {
            (Self::EndStep { turn }, Self::EndStep { turn: actual }) => actual >= turn,
            (
                Self::Upkeep { turn, active },
                Self::Upkeep {
                    turn: actual,
                    active: actual_active,
                },
            ) => active == actual_active && actual >= turn,
            _ => false,
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct DelayedTrigger {
    id: DelayedTriggerId,
    clock: DelayClock,
    spec: TriggerSpec,
    cause: EventId,
}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct TriggerBatch {
    started: bool,
    triggers: Vec<Trigger>,
}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct TriggerState {
    last_trigger: u64,
    last_delay: u64,
    pending: VecDeque<TriggerBatch>,
    delayed: Vec<DelayedTrigger>,
}

impl TriggerState {
    pub(super) fn waiting(&self) -> impl Iterator<Item = &Trigger> {
        self.pending.iter().flat_map(|batch| batch.triggers.iter())
    }

    pub(super) fn last_id(&self) -> u64 {
        self.last_trigger
    }

    pub(super) fn enqueue_bound(
        &mut self,
        spec: TriggerSpec,
        cause: EventId,
        context: TriggerContext,
        source_damage: Option<DamageSource>,
        discovery: EventId,
    ) -> Result<Trigger, EventError> {
        self.enqueue_inner(spec, cause, context, source_damage, Some(discovery))
    }

    pub(super) fn reserve_ids(&self, count: usize) -> Result<(), EventError> {
        self.last_trigger
            .checked_add(
                u64::try_from(count).map_err(|_| EventError::Invalid("too many triggers"))?,
            )
            .ok_or(EventError::Invalid("trigger ID exhausted"))?;
        Ok(())
    }

    pub(super) fn enqueue(&mut self, spec: TriggerSpec, cause: EventId) -> Result<(), EventError> {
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

    pub(super) fn validate_catalog(&self, catalog: &Catalog) -> Result<(), EventError> {
        for batch in &self.pending {
            for trigger in &batch.triggers {
                validate_program(catalog, &trigger.card, &trigger.ability)?;
            }
        }
        for delay in &self.delayed {
            validate_program(catalog, &delay.spec.card, &delay.spec.ability)?;
        }
        Ok(())
    }
    pub(super) fn validate(&self, last_event: EventId) -> Result<(), EventError> {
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
                || delay.spec.card.is_empty()
                || delay.spec.ability.is_empty()
                || delay.cause.0 == 0
                || delay.cause > last_event
            {
                return Err(EventError::Invalid("invalid delayed trigger receipt"));
            }
            previous_delay = delay.id;
        }
        Ok(())
    }
}

/// Return the next APNAP controller group from the first pending batch.
/// A singleton is placed automatically. Multiples need a pilot order.
pub fn next_triggers(state: &mut State, apnap: &[SeatId]) -> Result<TriggerProgress, EventError> {
    let active: BTreeSet<_> = apnap.iter().copied().collect();
    if apnap != apnap_order(state) {
        return Err(EventError::Invalid(
            "trigger batch needs the current APNAP order",
        ));
    }
    let pending = &mut state.events.triggers.pending;
    while let Some(batch) = pending.front_mut() {
        batch
            .triggers
            .retain(|trigger| active.contains(&trigger.controller));
        let actor = apnap.iter().copied().find(|seat| {
            batch
                .triggers
                .iter()
                .any(|trigger| trigger.controller == *seat)
        });
        let Some(actor) = actor else {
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
        batch.triggers.retain(|trigger| trigger.controller != actor);
        if batch.triggers.is_empty() {
            pending.pop_front();
        }
        return Ok(TriggerProgress::Ready(triggers));
    }
    Ok(TriggerProgress::Ready(Vec::new()))
}

/// Rebind a serialized offer to the still-waiting APNAP group.
pub fn validate_trigger_order(state: &State, order: &TriggerOrder) -> Result<(), EventError> {
    let apnap = apnap_order(state);
    let Some(batch) = state.events.triggers.pending.front() else {
        return Err(EventError::Invalid("trigger batch is absent"));
    };
    if !batch.started
        || order.triggers.len() < 2
        || apnap.iter().find(|seat| {
            batch
                .triggers
                .iter()
                .any(|trigger| trigger.controller == **seat)
        }) != Some(&order.actor)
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
    state: &mut State,
    order: &TriggerOrder,
    refs: &[TriggerId],
) -> Result<Vec<Trigger>, EventError> {
    validate_trigger_order(state, order)?;
    let pending = &mut state.events.triggers.pending;
    let batch = pending
        .front_mut()
        .ok_or(EventError::Invalid("trigger batch is absent"))?;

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
    batch
        .triggers
        .retain(|trigger| trigger.controller != order.actor);
    if batch.triggers.is_empty() {
        pending.pop_front();
    }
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
    }) {
        return Err(EventError::Unsupported("trigger lacks its native ability"));
    }
    Ok(())
}
/// Schedule one closed occurrence for a represented future step boundary.
pub fn schedule_trigger(
    state: &mut State,
    catalog: &Catalog,
    clock: DelayClock,
    spec: TriggerSpec,
    cause: EventId,
) -> Result<DelayedTriggerId, EventError> {
    if cause.0 == 0
        || cause > tail(state)
        || spec.card.is_empty()
        || spec.ability.is_empty()
        || !state.player(spec.controller)?.in_game
    {
        return Err(EventError::Invalid("invalid delay authority"));
    }
    validate_program(catalog, &spec.card, &spec.ability)?;
    let triggers = &mut state.events.triggers;
    let id = DelayedTriggerId(
        triggers
            .last_delay
            .checked_add(1)
            .ok_or(EventError::Invalid("delay ID exhausted"))?,
    );
    triggers.last_delay = id.0;
    triggers.delayed.push(DelayedTrigger {
        id,
        clock,
        spec,
        cause,
    });
    Ok(id)
}

/// Take one registration cut before publishing any matching occurrence.
pub fn advance_delays(state: &mut State, clock: DelayClock) -> Result<(), EventError> {
    let owner = &state.events.triggers;
    let due = owner
        .delayed
        .iter()
        .filter(|delay| delay.clock.is_due(clock))
        .cloned()
        .collect::<Vec<_>>();
    let mut active = Vec::new();
    for delay in &due {
        if state.player(delay.spec.controller)?.in_game {
            active.push(delay);
        }
    }
    owner.reserve_ids(active.len())?;
    tail(state)
        .0
        .checked_add(
            u64::try_from(active.len()).map_err(|_| EventError::Invalid("too many delays"))?,
        )
        .ok_or(EventError::Invalid("event ID exhausted"))?;
    state
        .events
        .triggers
        .delayed
        .retain(|delay| !delay.clock.is_due(clock));
    for delay in active {
        let event = emit_caused(
            state,
            delay.cause,
            EventKind::DelayedTriggerFired {
                trigger: delay.id,
                controller: delay.spec.controller,
                clock,
            },
        )?;
        state.events.triggers.enqueue(delay.spec.clone(), event)?;
    }
    Ok(())
}
