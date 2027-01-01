//! Track turn-local paid mana and seal Expend threshold crossings.

use super::{
    Catalog, Event, EventError, EventId, EventKind, ObjectRef, SchedulerEvent, SeatId, State,
    Trigger, TriggerContext, Zone, emit, event_kind_at, matches, publish_timing_subscribers, turn,
};

pub(super) fn cast_mana_paid_since_turn_start(rows: &[Event], controller: SeatId) -> Option<u64> {
    let mut total = 0u64;
    for row in rows.iter().rev() {
        match &row.kind {
            EventKind::Scheduler(SchedulerEvent::TurnBegan { .. }) => return Some(total),
            EventKind::SpellCast { seat, spent, .. } if *seat == controller => {
                let paid = spent.iter().copied().map(u64::from).sum::<u64>();
                total = total.saturating_add(paid);
            }
            _ => {}
        }
    }
    None
}

pub(super) fn crosses_expend(
    before: u64,
    spent: crate::game::state::ManaPool,
    threshold: u32,
) -> bool {
    let threshold = u64::from(threshold);
    let paid = spent.iter().copied().map(u64::from).sum::<u64>();
    before < threshold && before.saturating_add(paid) >= threshold
}

/// Observe battlefield sources at the mana commitment, before later object
/// costs can move them. The enclosing cast transaction also commits the
/// final cast announcement or rolls back the payment and queued triggers.
pub(crate) fn publish_spell_mana_paid(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    source: ObjectRef,
    spent: crate::game::state::ManaPool,
) -> Result<(), EventError> {
    if !catalog.tracks_expend() || spent.iter().all(|amount| *amount == 0) {
        return Ok(());
    }
    let before = cast_mana_paid_since_turn_start(super::super::journal(state), seat).ok_or(
        EventError::Invalid("spell mana payment has no turn boundary"),
    )?;
    let event = emit(
        state,
        EventKind::SpellManaPaid {
            seat,
            source,
            spent,
        },
    )?;
    publish_timing_subscribers(
        state,
        catalog,
        event,
        &[Zone::Battlefield],
        |sub, observer| {
            Ok(match sub.timing {
                super::super::Timing::Expend { threshold }
                    if observer.controller == seat && crosses_expend(before, spent, threshold) =>
                {
                    Some(TriggerContext::Cast {
                        spell: source,
                        caster: seat,
                    })
                }
                _ => None,
            })
        },
    )
}

pub(super) fn bound_expend(
    state: &State,
    event: EventId,
    trigger: &Trigger,
    threshold: u32,
) -> bool {
    let TriggerContext::Cast { spell, caster } = trigger.context else {
        return false;
    };
    let Some(EventKind::SpellManaPaid {
        seat,
        source,
        spent,
    }) = event_kind_at(state, event)
    else {
        return false;
    };
    if (*seat, *source) != (caster, spell) || trigger.controller != caster {
        return false;
    }
    let rows = super::super::journal(state);
    let payment = rows.partition_point(|row| row.id < event);
    let Some(before) = cast_mana_paid_since_turn_start(&rows[..payment], caster) else {
        return false;
    };
    crosses_expend(before, *spent, threshold)
        && rows[payment + 1..]
            .iter()
            .take_while(|row| {
                !matches!(
                    row.kind,
                    EventKind::Scheduler(SchedulerEvent::TurnBegan { .. })
                )
            })
            .find_map(|row| match &row.kind {
                EventKind::SpellCast {
                    source,
                    seat,
                    spent,
                    ..
                } if *source == spell => Some((*seat, *spent)),
                _ => None,
            })
            == Some((caster, *spent))
}
