//! As-enters application in the canonical zone transaction.

use super::{EventError, EventId, EventKind, ZoneDeparture, emit_caused};
use crate::game::artifacts::Catalog;
use crate::game::artifacts::entry::EntryRule;
use crate::game::state::{ObjectRef, State, Zone};

pub(super) fn prepare_entry(
    catalog: &Catalog,
    before: &ZoneDeparture,
    destination: Zone,
) -> Result<Option<EntryRule>, EventError> {
    if destination != Zone::Battlefield {
        return Ok(None);
    }
    let card = catalog
        .card(&before.definition)
        .ok_or(EventError::Invalid("entry has no loaded card definition"))?;
    let mut rules = card.entry_rules();
    let first = rules.next().copied();
    if rules.next().is_some() {
        return Err(EventError::Unsupported(
            "multiple entry replacements require an explicit order",
        ));
    }
    Ok(first)
}

pub(super) fn commit_entry(
    state: &mut State,
    arrived: ObjectRef,
    rule: Option<EntryRule>,
) -> Result<(), EventError> {
    match rule {
        Some(EntryRule::Tapped) => state.set_tapped(arrived, true)?,
        Some(EntryRule::PlusOneCounters { amount }) => {
            state.add_counters(arrived, "+1/+1", amount)?;
        }
        None => {}
    }
    Ok(())
}

pub(super) fn record_entry_counters(
    state: &mut State,
    arrived: ObjectRef,
    event: EventId,
    rule: Option<EntryRule>,
) -> Result<(), EventError> {
    if let Some(EntryRule::PlusOneCounters { amount }) = rule {
        emit_caused(
            state,
            event,
            EventKind::CounterPlaced {
                subject: arrived,
                counter: "+1/+1".into(),
                amount,
            },
        )?;
    }
    Ok(())
}
