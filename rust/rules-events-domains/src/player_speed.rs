//! CR 702.179 and 704.5aa, player speed and its inherent triggered ability.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use super::{
    EventError, EventId, EventKind, Trigger, TriggerContext, TriggerSpec, emit, emit_caused,
    event_at, event_time, journal,
};
use crate::game::artifacts::Catalog;
use crate::game::scheduler::{ProgramRef, SchedulerEvent, StackEntry, StackKind, active_player};
use crate::game::state::{SeatId, State, StateError};
use crate::game::wire::{Error, ErrorCode};
use crate::host::EventsDomainsHost;

const RULES_PROGRAM: &str = "builtin:player-speed";
const INCREASE: &str = "builtin:player-speed:increase";

pub fn is_inherent_program(program: &ProgramRef) -> bool {
    program.card == RULES_PROGRAM || program.ability.as_deref() == Some(INCREASE)
}

pub fn is_inherent_trigger(trigger: &Trigger) -> bool {
    trigger.card == RULES_PROGRAM || trigger.ability == INCREASE
}

fn committed_loser(kind: &EventKind) -> Option<SeatId> {
    match *kind {
        EventKind::LifeChanged { seat, delta } if delta < 0 => Some(seat),
        EventKind::LifeLost {
            seat, amount: 1.., ..
        }
        | EventKind::EntryLifePaid { seat, amount: 1.. }
        | EventKind::ActivationLifePaid {
            seat, amount: 1.., ..
        } => Some(seat),
        _ => None,
    }
}

pub fn discover_increase(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    loser: SeatId,
    loss: EventId,
) -> Result<(), EventError> {
    if catalog.schema_version() < 6 || state.turn_sequence() == 0 {
        return Ok(());
    }
    let seat = active_player(state);
    let player = state.player(seat)?;
    if seat == loser
        || !player.in_game
        || !state.player(loser)?.in_game
        || !matches!(player.speed, Some(1..=3))
    {
        return Ok(());
    }
    let turn = state.turn_sequence();
    if !event_time(state, loss)
        .is_some_and(|time| time.active_player == Some(seat) && time.turn_sequence == turn)
        || event_at(state, loss).and_then(|row| committed_loser(&row.kind)) != Some(loser)
    {
        return Err(EventError::Invalid(
            "speed increase needs its committed own-turn life loss",
        ));
    }
    // The discovery remains in history after it resolves, is copied, or is
    // countered. Waiting and on-stack queues are not the once-per-turn guard.
    let already_triggered = journal(state)
        .iter()
        .rev()
        .take_while(|row| event_time(state, row.id).is_some_and(|time| time.turn_sequence == turn))
        .any(|row| {
            matches!(&row.kind, EventKind::TriggerDiscovered { occurrence }
            if occurrence.controller == seat && is_inherent_trigger(occurrence))
        });
    if !already_triggered {
        host.enqueue_discoveries(
            state,
            loss,
            vec![(
                TriggerSpec {
                    source: None,
                    controller: seat,
                    card: RULES_PROGRAM.into(),
                    ability: INCREASE.into(),
                },
                TriggerContext::Life { event: loss },
                None,
            )],
        )?;
    }
    Ok(())
}

pub fn validate_trigger(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
) -> Result<(), EventError> {
    let (Some(discovered), TriggerContext::Life { event }) = (trigger.discovery, &trigger.context)
    else {
        return Err(EventError::Invalid(
            "inherent speed trigger lost its discovery receipt",
        ));
    };
    let cause = trigger.cause;
    if catalog.schema_version() < 6 || *event != cause
        || trigger.card != RULES_PROGRAM || trigger.ability != INCREASE
        || trigger.source.is_some() || trigger.source_damage.is_some()
        || trigger.granted || !trigger.reflexive_body.is_empty() || trigger.reflexive_paid_x.is_some()
        || !event_at(state, cause).and_then(|row| committed_loser(&row.kind))
            .is_some_and(|loser| loser != trigger.controller && state.player(loser).is_ok())
        || !event_time(state, cause).is_some_and(|time| time.active_player == Some(trigger.controller))
        || !event_at(state, discovered).is_some_and(|row| row.cause == Some(cause)
            && matches!(&row.kind, EventKind::TriggerDiscovered { occurrence } if occurrence == trigger))
    {
        return Err(EventError::Invalid("inherent speed trigger has invalid provenance"));
    }
    let time =
        event_time(state, cause).ok_or(EventError::Invalid("speed trigger lost event time"))?;
    let mut speed_before = None;
    for row in journal(state).iter().take_while(|row| row.id < cause) {
        match &row.kind {
            EventKind::PlayerSpeedChanged { seat, after, .. } if *seat == trigger.controller => {
                speed_before = Some(*after);
            }
            EventKind::TriggerDiscovered { occurrence }
                if occurrence.controller == trigger.controller
                    && is_inherent_trigger(occurrence)
                    && event_time(state, row.id)
                        .is_some_and(|prior| prior.turn_sequence == time.turn_sequence) =>
            {
                return Err(EventError::Invalid(
                    "second inherent speed trigger in the same turn",
                ));
            }
            _ => {}
        }
    }
    if !matches!(speed_before, Some(1..=3)) {
        return Err(EventError::Invalid(
            "speed trigger was discovered without a speed below four",
        ));
    }
    Ok(())
}

pub fn validate_stack(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    entry: &StackEntry,
) -> Result<(), Error> {
    let invalid = || {
        Error::new(
            ErrorCode::InvalidState,
            "invalid inherent speed stack entry",
        )
    };
    let object = &entry.object;
    if catalog.schema_version() < 6
        || object.kind != StackKind::TriggeredAbility
        || object.program.card != RULES_PROGRAM
        || object.program.ability.as_deref() != Some(INCREASE)
        || !state.player(object.controller)?.in_game
        || object.source.is_some()
        || !object.targets.is_empty()
        || entry.instruction != 0
        || entry.targets_checked
        || entry.trigger_source_damage.is_some()
        || entry.ward_payment.is_some()
        || entry.action_announcement.is_some()
        || entry.paid_cost.is_some()
        || entry.public_announcement.is_some()
        || entry.note.is_some()
        || entry.trigger_declaration.is_some()
        || !entry.triggered_modes.is_empty()
        || !entry.triggered_target_groups.is_empty()
        || !entry.triggered_damage_shares.is_empty()
        || !entry.reflexive_body.is_empty()
        || entry.reflexive_paid_x.is_some()
        || entry.previous_effect_result.is_some()
        || entry.counter_target_snapshot.is_some()
    {
        return Err(invalid());
    }
    if entry.is_copy {
        if !entry.trigger_context.is_none()
            || entry.trigger_occurrence.is_some()
            || !journal(state).iter().any(|row| {
                matches!(&row.kind,
                EventKind::Scheduler(SchedulerEvent::TriggerCopyDeclared {
                    stack, controller, targets, ..
                }) if *stack == entry.id && *controller == object.controller && targets.is_empty())
            })
        {
            return Err(invalid());
        }
        return Ok(());
    }
    let receipt = entry.trigger_occurrence.ok_or_else(invalid)?;
    host.validate_trigger_receipt(
        state,
        catalog,
        &Trigger {
            id: receipt.id,
            cause: receipt.cause,
            discovery: receipt.discovery,
            source: None,
            controller: object.controller,
            card: object.program.card.clone(),
            ability: INCREASE.into(),
            context: entry.trigger_context.clone(),
            source_damage: None,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            granted: false,
        },
    )?;
    Ok(())
}

pub fn start(state: &mut State, seat: SeatId) -> Result<(), EventError> {
    let player = state.player_mut(seat)?;
    if !player.in_game || !player.start_your_engines_speed() {
        return Err(EventError::Invalid(
            "start-your-engines SBA no longer applies",
        ));
    }
    emit(
        state,
        EventKind::PlayerSpeedChanged {
            seat,
            before: None,
            after: 1,
        },
    )?;
    Ok(())
}

pub fn resolve_increase(state: &mut State, entry: &StackEntry) -> Result<(), EventError> {
    let seat = entry.object.controller;
    let player = state.player_mut(seat)?;
    let before = player.speed;
    let after = match before {
        Some(4) => return Ok(()),
        Some(speed @ 1..=3) => speed + 1,
        // A copied ability is controlled by the copier. It can increase that
        // player's speed from absent (treated as zero by the effect).
        None if entry.is_copy => 1,
        _ => {
            return Err(EventError::Invalid(
                "speed ability controller has invalid speed",
            ));
        }
    };
    player.speed = Some(after);
    let kind = EventKind::PlayerSpeedChanged {
        seat,
        before,
        after,
    };
    if let Some(cause) = crate::game::effects::cause(entry) {
        emit_caused(state, cause, kind)?;
    } else {
        emit(state, kind)?;
    }
    Ok(())
}

pub fn validate_designations(state: &State, catalog: &Catalog) -> Result<(), StateError> {
    let invalid =
        || StateError::InvalidSnapshot("saved player speed differs from its public history");
    let mut history = std::collections::BTreeMap::new();
    for row in journal(state) {
        if let EventKind::PlayerSpeedChanged {
            seat,
            before,
            after,
        } = row.kind
        {
            state.player(seat)?;
            if catalog.schema_version() < 6
                || history.get(&seat).copied() != before
                || !matches!(after, 1..=4)
                || after != before.unwrap_or(0) + 1
            {
                return Err(invalid());
            }
            history.insert(seat, after);
        }
    }
    for player in state.players() {
        if player.speed != history.get(&player.id).copied() {
            return Err(invalid());
        }
    }
    Ok(())
}
