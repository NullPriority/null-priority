use crate::game::artifacts::Catalog;
use crate::game::events::{self, EventKind};
use crate::game::scheduler::{SchedulerEvent, StackEntry};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::Error;

/// The basis is the maximum current mana value of an owned commander in
/// one of the two relevant zones. Controller identity does not affect it.
pub fn reduction(
    host: &dyn crate::host::ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<u32, Error> {
    let read = crate::game::layers::CharacteristicRead::with_host(state, catalog, host);
    let mut maximum = 0;
    for card in state.cards().filter(|card| {
        card.owner == actor
            && card.commander.is_some()
            && matches!(card.zone, Zone::Battlefield | Zone::Command)
            && !card.phased_out
    }) {
        maximum = maximum.max(
            read.current(card.reference())?
                .and_then(|facts| facts.mana_value)
                .unwrap_or(0),
        );
    }
    Ok(maximum)
}

pub fn validate_lock(
    host: &dyn crate::host::ActionsCastingHost,
    state: &State,
    entry: &StackEntry,
    source: ObjectRef,
    actor: SeatId,
) -> bool {
    let Some(cast) = entry
        .action_announcement
        .and_then(|id| events::event_at(state, id))
    else {
        return false;
    };
    let Some(paid) = entry.paid_cost.as_ref() else {
        return false;
    };
    let Some(arrival) = super::cast_paths::committed_graveyard_cast_arrival(host, state, entry, cast.id)
    else {
        return false;
    };
    let mut matching = events::events_after(state, arrival)
        .iter()
        .take_while(|row| row.id < cast.id)
        .filter_map(|row| match &row.kind {
            EventKind::Scheduler(SchedulerEvent::CommanderFlashbackLocked {
                seat,
                spell,
                colored,
                generic,
                ..
            }) if *spell == source => Some((*seat, colored, *generic)),
            _ => None,
        });
    let Some((seat, colored, generic)) = matching.next() else {
        return false;
    };
    seat == actor
        && matching.next().is_none()
        && matches!(&cast.kind, EventKind::SpellCast { seat: actual, source: spell,
            origin: Zone::Graveyard, spent, .. }
            if *actual == actor && *spell == source && *spent == paid.mana_spent
                && spent.iter().zip(colored).try_fold(0u64, |n, (&actual, &fixed)| {
                    actual.checked_sub(fixed).map(|rest| n + u64::from(rest))
                }) == Some(generic))
}
