//! Track turn-local paid mana and seal Expend threshold crossings.

use crate::history::event_kind_at;
use crate::{
    Catalog, Event, EventError, EventId, EventKind, ObjectRef, SchedulerEvent, SeatId, State,
    Timing, Trigger, TriggerContext, emit, journal,
};
use np_rules_state_data::state::ManaPool;

pub fn cast_mana_paid_since_turn_start(rows: &[Event], controller: SeatId) -> Option<u64> {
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

pub fn crosses_expend(before: u64, spent: ManaPool, threshold: u32) -> bool {
    let threshold = u64::from(threshold);
    let paid = spent.iter().copied().map(u64::from).sum::<u64>();
    before < threshold && before.saturating_add(paid) >= threshold
}

/// Observe battlefield sources at the mana commitment, before later object
/// costs can move them. The enclosing cast transaction also commits the
/// final cast announcement or rolls back the payment and queued triggers.
pub fn publish_spell_mana_paid(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    source: ObjectRef,
    spent: ManaPool,
    publish_expend: impl FnOnce(
        &mut State,
        &Catalog,
        EventId,
        u64,
        ManaPool,
        SeatId,
        ObjectRef,
    ) -> Result<(), EventError>,
) -> Result<(), EventError> {
    if !catalog.tracks_expend() || spent.iter().all(|amount| *amount == 0) {
        return Ok(());
    }
    let before = cast_mana_paid_since_turn_start(journal(state), seat).ok_or(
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
    publish_expend(state, catalog, event, before, spent, seat, source)
}

pub fn resolve_expend_timing(
    timing: &Timing,
    observer_controller: SeatId,
    before: u64,
    spent: ManaPool,
    seat: SeatId,
    source: ObjectRef,
) -> Option<TriggerContext> {
    match *timing {
        Timing::Expend { threshold }
            if observer_controller == seat && crosses_expend(before, spent, threshold) =>
        {
            Some(TriggerContext::Cast {
                spell: source,
                caster: seat,
            })
        }
        _ => None,
    }
}

pub fn bound_expend(state: &State, event: EventId, trigger: &Trigger, threshold: u32) -> bool {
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
    let rows = journal(state);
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::Zone;
    use np_rules_state_data::state::ObjectId;

    #[test]
    fn expend_tracks_mana_since_turn_start_and_crossings() {
        let rows = vec![
            Event {
                id: EventId(1),
                cause: None,
                kind: EventKind::Scheduler(SchedulerEvent::TurnBegan { active: SeatId(0), number: 1 }),
            },
            Event {
                id: EventId(2),
                cause: None,
                kind: EventKind::SpellCast {
                    seat: SeatId(0), source: ObjectRef { id: ObjectId(1), incarnation: 1 }, origin: Zone::Hand, ability: "a".into(),
                    spent: [1, 2, 0, 0, 0, 0], spent_sources: Vec::new(), targets: Vec::new(),
                    kicker_paid: false, warped: false, evoked: false, offering: None,
                    announced_x: None, addons: Vec::new(), default_destination: None, facts: None,
                },
            },
            Event {
                id: EventId(3),
                cause: None,
                kind: EventKind::SpellCast {
                    seat: SeatId(1), source: ObjectRef { id: ObjectId(2), incarnation: 1 }, origin: Zone::Hand, ability: "b".into(),
                    spent: [4, 0, 0, 0, 0, 0], spent_sources: Vec::new(), targets: Vec::new(),
                    kicker_paid: false, warped: false, evoked: false, offering: None,
                    announced_x: None, addons: Vec::new(), default_destination: None, facts: None,
                },
            },
        ];
        assert_eq!(cast_mana_paid_since_turn_start(&rows, SeatId(0)), Some(3));
        assert_eq!(cast_mana_paid_since_turn_start(&rows, SeatId(1)), Some(4));
        assert_eq!(cast_mana_paid_since_turn_start(&rows[1..], SeatId(0)), None);
        assert!(crosses_expend(3, [1, 0, 0, 0, 0, 0], 4));
        assert!(!crosses_expend(4, [1, 0, 0, 0, 0, 0], 4));
        assert!(!crosses_expend(2, [1, 0, 0, 0, 0, 0], 4));
    }
}
