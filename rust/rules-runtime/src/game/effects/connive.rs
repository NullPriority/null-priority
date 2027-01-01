//! Connive runtime helpers (CR 701.47).
//!
//! Reuses `events::prepare_draw_one` / `events::commit_draw_one`,
//! `events::prepare_zone_with_options` / `events::commit_zone_change`, and
//! `events::prepare_resolved_counters` / `events::commit_counters_with_catalog`.

#![allow(dead_code)]

use super::{cause, effect_error, invalid_state};
use crate::game::{
    artifacts::{CardType, Catalog, CounterKind},
    events::{
        self, CounterDirection, DrawMode, DrawProgress, DrawResult, ResolvedCounterLeg,
        ZoneOptions, ZoneProgress, ZoneProposal,
    },
    scheduler::StackEntry,
    state::{ObjectRef, SeatId, State, Zone},
    wire::Error,
};

pub(super) fn equipped_subject(
    state: &State, entry: &StackEntry,
) -> Result<(ObjectRef, u32), Error> {
    let events::TriggerContext::Damage { event } = entry.trigger_context
        else { return Err(invalid_state("Equipped connive requires a damage occurrence")); };
    if !entry.trigger_occurrence.is_some_and(|occurrence| occurrence.cause == event) {
        return Err(invalid_state("Equipped connive lost the committed damage receipt"));
    }
    let Some(events::EventKind::Damage { source, target: events::DamageTarget::Player(_),
        combat: true, dealt, equipment, .. }) = events::event_at(state, event).map(|row| &row.kind)
        else { return Err(invalid_state("Equipped connive requires committed player combat damage")); };
    let wearer = source.object.ok_or_else(|| invalid_state("Equipped damage lacks its wearer"))?;
    if *dealt == 0 || !equipment.iter().any(|observer|
        Some(observer.equipment) == entry.object.source && observer.wearer == wearer
            && observer.controller == entry.object.controller)
    {
        return Err(invalid_state("Equipped connive lost the original attachment observer"));
    }
    Ok((wearer, *dealt))
}

/// Publish once after all draw, discard, and counter legs of one connive.
pub(super) fn publish(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, subject: ObjectRef, actor: SeatId,
) -> Result<(), Error> {
    let (_, creature, _) = events::explorer_facts(state, catalog, subject)
        .map_err(|error| effect_error(entry, error))?;
    events::publish_library_result(state, catalog, events::CommittedLibraryAction {
        actor, library_owner: actor,
        kind: events::LibraryActionKind::Connive { subject, creature },
        cause: cause(entry),
    }).map_err(|error| effect_error(entry, error))?;
    Ok(())
}

/// Result of resolving one connive N instruction (CR 701.47a–b).
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub(crate) struct ConniveResult {
    /// Cards actually drawn (may be fewer than `N` if library emptied or draw was replaced).
    pub(crate) drawn: Vec<ObjectRef>,
    /// Cards actually discarded to the graveyard.
    pub(crate) discarded: Vec<ObjectRef>,
    /// Number of discarded cards that were nonland cards.
    pub(crate) nonland_discarded: u32,
    /// Number of `+1/+1` counters placed on the conniving permanent.
    pub(crate) counters_placed: u32,
}

fn is_land_card(state: &State, catalog: &Catalog, object: ObjectRef) -> bool {
    state
        .object(object)
        .ok()
        .and_then(|card| catalog.card(&card.definition))
        .is_some_and(|def| def.has_type(CardType::Land))
}

fn draw_one_card(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    controller: SeatId,
) -> Result<Option<ObjectRef>, Error> {
    let op_cause = cause(entry);
    let draft = match events::prepare_draw_one(state, catalog, controller, op_cause)
        .map_err(|error| effect_error(entry, error))?
    {
        DrawProgress::Prohibited => return Ok(None),
        DrawProgress::Empty => None,
        DrawProgress::Zone(ZoneProgress::Complete(draft)) => Some(draft),
        DrawProgress::Zone(ZoneProgress::Awaiting(_)) => {
            return Err(invalid_state(
                "connive draw requires a pending replacement choice",
            ));
        }
    };
    match events::commit_draw_one(state, catalog, controller, DrawMode::DuringPlay, draft)
        .map_err(|error| effect_error(entry, error))?
    {
        DrawResult::Drawn { card, .. } => Ok(Some(card)),
        DrawResult::Prohibited | DrawResult::Empty | DrawResult::Replaced { .. }
        | DrawResult::ExiledForTurn => Ok(None),
    }
}

fn discard_one_card(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    controller: SeatId,
    card: ObjectRef,
) -> Result<bool, Error> {
    let proposal = ZoneProposal::for_object(state, card, Zone::Graveyard, None)
        .map_err(|error| effect_error(entry, error))?;
    if proposal.origin != Zone::Hand || proposal.owner != controller {
        return Err(invalid_state(
            "connive discard must originate in the conniving controller's hand",
        ));
    }
    let proposal = proposal
        .with_discard_actor(controller)
        .map_err(|error| effect_error(entry, error))?;
    let op_cause = cause(entry);
    let draft = match events::prepare_zone_with_options(
        state,
        catalog,
        vec![proposal],
        ZoneOptions {
            cause: op_cause,
            ..ZoneOptions::default()
        },
    )
    .map_err(|error| effect_error(entry, error))?
    {
        ZoneProgress::Complete(draft) => draft,
        ZoneProgress::Awaiting(_) => {
            return Err(invalid_state(
                "connive discard requires a pending replacement choice",
            ));
        }
    };
    let arrivals = events::commit_zone_change(state, catalog, draft)
        .map_err(|error| effect_error(entry, error))?;
    if !arrivals.is_empty() {
        events::publish_effect_discard(
            state,
            catalog,
            controller,
            controller,
            &arrivals,
            cause(entry),
        )
        .map_err(|error| effect_error(entry, error))?;
    }
    Ok(!arrivals.is_empty())
}

fn place_connive_counters(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    permanent: ObjectRef,
    controller: SeatId,
    amount: u32,
) -> Result<u32, Error> {
    if amount == 0 {
        return Ok(0);
    }
    // CR 701.47a: If the conniving permanent has left the battlefield before
    // counter placement, the draw and discard still occurred, and no counters
    // are placed.
    let still_live = state
        .object(permanent)
        .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out);
    if !still_live {
        return Ok(0);
    }
    let prepared = events::prepare_resolved_counters_with_actor(
        state,
        vec![ResolvedCounterLeg {
            object: permanent,
            counter: CounterKind::PlusOnePlusOne,
            direction: CounterDirection::Place,
            amount,
            cause: cause(entry),
        }],
        Some(controller),
    )
    .map_err(|error| effect_error(entry, error))?;
    let receipts = events::commit_counters_with_catalog(state, catalog, prepared)
        .map_err(|error| effect_error(entry, error))?;
    Ok(receipts
        .iter()
        .map(|receipt| receipt.update.after.saturating_sub(receipt.update.before))
        .sum())
}

/// Execute connive `count` (CR 701.47a–b):
/// 1. `controller` draws `count` cards via `events::prepare_draw_one` /
///    `events::commit_draw_one`.
/// 2. `choose_discard` picks one card from `controller`'s hand per discard leg
///    (up to `count` cards, stopping early if the hand is empty).
/// 3. For each nonland card discarded, place a `+1/+1` counter on `permanent`
///    via `events::prepare_resolved_counters` / `events::commit_counters_with_catalog`.
pub(crate) fn execute_connive<F>(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    permanent: ObjectRef,
    controller: SeatId,
    count: u32,
    mut choose_discard: F,
) -> Result<ConniveResult, Error>
where
    F: FnMut(&State, SeatId, usize) -> Option<ObjectRef>,
{
    let mut result = ConniveResult::default();
    if count == 0 {
        return Ok(result);
    }
    for _ in 0..count {
        if let Some(drawn) = draw_one_card(state, catalog, entry, controller)? {
            result.drawn.push(drawn);
        }
    }
    for discard_index in 0..(count as usize) {
        let Some(chosen) = choose_discard(state, controller, discard_index) else {
            break;
        };
        let was_nonland = !is_land_card(state, catalog, chosen);
        if discard_one_card(state, catalog, entry, controller, chosen)? {
            result.discarded.push(chosen);
            if was_nonland {
                result.nonland_discarded = result.nonland_discarded.saturating_add(1);
            }
        }
    }
    result.counters_placed = place_connive_counters(
        state,
        catalog,
        entry,
        permanent,
        controller,
        result.nonland_discarded,
    )?;
    Ok(result)
}

/// Convenience wrapper for single connive (CR 701.47a).
pub(crate) fn execute_connive_one<F>(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    permanent: ObjectRef,
    controller: SeatId,
    mut choose_discard: F,
) -> Result<ConniveResult, Error>
where
    F: FnMut(&State, SeatId) -> Option<ObjectRef>,
{
    execute_connive(state, catalog, entry, permanent, controller, 1, |s, c, _| {
        choose_discard(s, c)
    })
}
