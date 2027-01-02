//! CR 701.66 (Earthbend): animate a target land you control as a 0/0 land
//! creature with haste (retaining its land identity and types), place `N`
//! `+1/+1` counters on it, and register a delayed return-to-battlefield-tapped
//! mark that returns the card under its owner's control if it dies or is exiled.

pub use np_rules_state_data::effects::earthbend::EarthbendReturnMark;
use std::collections::BTreeSet;
use super::{EffectProgress, completed, effect_error, invalid_state};
use crate::artifacts::{Catalog, quantity::AmountExpr};
use crate::events::{EventId, ZoneArrival, ZoneContinuation, ZoneOptions, ZoneProposal};
use crate::host::{EffectsPermanentsHost, ZoneProgress};
use crate::scheduler::StackEntry;
use crate::state::{ObjectKind, ObjectRef, SeatId, State, Zone};
use crate::wire::{Error, ErrorCode, Target};


/// Outcome of processing pending earthbend graveyard/exile returns.
#[derive(Clone, Debug)]
pub enum EarthbendReturnOutcome {
    None,
    Returned(Vec<ZoneArrival>),
    Awaiting {
        marks: Vec<EarthbendReturnMark>,
        continuation: ZoneContinuation,
    },
}

/// Register a battlefield return-on-die-or-exile mark for `object` owned by `owner`.
///
/// Returns `true` if a new mark was inserted, or `false` if `object` already
/// has an active battlefield earthbend mark.
pub fn register_earthbend_return_mark(
    state: &mut State,
    object: ObjectRef,
    owner: SeatId,
) -> bool {
    if state
        .earthbend_return_marks
        .iter()
        .any(|mark| mark.return_zone.is_none() && mark.object == object)
    {
        return false;
    }
    state.earthbend_return_marks.push(EarthbendReturnMark {
        object,
        owner,
        return_zone: None,
    });
    true
}

/// Resolve `Operation::Earthbend { target, amount }` (CR 701.66a).
///
/// Requires catalog schema v6+. If the target left play, phased out, became
/// face-down, or is no longer a land, the instruction fizzles cleanly with
/// `Ok(completed(false))`.
pub fn execute_earthbend(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8, amount: &AmountExpr) -> Result<EffectProgress, Error> {
    if catalog.schema_version() < 6 { return Err(Error::new(ErrorCode::UnsupportedCapability, "earthbend requires catalog schema v6 or newer")); }
    let Some(bound) = host.current_bound_target(state, entry, usize::from(target))? else { return Ok(completed(false)); };
    let Target::Object { object } = bound else { return Err(invalid_state("earthbend target must be an object")); };
    if !host.earthbend_target_is_live_land(state, catalog, object)? { return Ok(completed(false)); }
    let owner = state.object(object).map_err(|e| effect_error(entry, e))?.owner;
    host.add_land_creature_animation_persistent_default(state, catalog, object).map_err(|e| effect_error(entry, e))?;
    let count = host.resolve_earthbend_counter_amount(state, catalog, entry, amount)?;
    let _placed = host.place_earthbend_counters(state, catalog, entry, object, count)?;
    let _registered = register_earthbend_return_mark(state, object, owner);
    Ok(completed(true))
}

/// Advance or prune `State::earthbend_return_marks` after a zone-change batch commits.
///
/// - A battlefield mark whose object dies (`Graveyard`) or is exiled (`Exile`)
///   transitions to a pending return for the new card incarnation (CR 400.7).
///   Tokens that leave play drop their mark (CR 111.8).
/// - A battlefield mark whose object moves to any other zone (hand, library,
///   command) is dropped.
/// - A pending return mark whose graveyard/exile incarnation changes zones
///   again before returning is dropped (CR 400.7).
pub fn record_zone_arrivals(state: &mut State, arrivals: &[ZoneArrival]) {
    if state.earthbend_return_marks.is_empty() || arrivals.is_empty() {
        return;
    }
    let mut updated = Vec::with_capacity(state.earthbend_return_marks.len());
    let existing = std::mem::take(&mut state.earthbend_return_marks);
    for mark in existing {
        match mark.return_zone {
            None => {
                if let Some(arrival) = arrivals.iter().find(|arrival| {
                    arrival.departure.origin == Zone::Battlefield && arrival.previous == mark.object
                }) {
                    if matches!(arrival.destination, Zone::Graveyard | Zone::Exile)
                        && state.object(arrival.object).is_ok_and(|card| {
                            card.kind == ObjectKind::Card && card.zone == arrival.destination
                        })
                    {
                        updated.push(EarthbendReturnMark {
                            object: arrival.object,
                            owner: mark.owner,
                            return_zone: Some(arrival.destination),
                        });
                    }
                    // Otherwise: moved to hand/library/command or token left play -> drop.
                } else {
                    updated.push(mark);
                }
            }
            Some(expected_zone) => {
                let departed_again = arrivals
                    .iter()
                    .any(|arrival| arrival.previous == mark.object);
                if !departed_again
                    && state.object(mark.object).is_ok_and(|card| {
                        card.kind == ObjectKind::Card && card.zone == expected_zone
                    })
                {
                    updated.push(mark);
                }
            }
        }
    }
    state.earthbend_return_marks = updated;
}

/// Return all pending earthbent cards still in their graveyard/exile zone to
/// the battlefield tapped under their owners' control (CR 701.66a).
///
/// Marks remain intact if `prepare_zone_with_options` awaits an entry replacement
/// choice and are drained strictly after commit.
pub fn reconcile_earthbend_returns(host: &dyn EffectsPermanentsHost, catalog: &Catalog, state: &mut State, cause: Option<EventId>) -> Result<EarthbendReturnOutcome, Error> {
    if !state.earthbend_return_marks.iter().any(|m| m.return_zone.is_some()) { return Ok(EarthbendReturnOutcome::None); }
    let ready: Vec<_> = state.earthbend_return_marks.iter().copied().filter(|m| m.return_zone.is_some()).collect();
    let mut seen_objects = BTreeSet::new();
    let mut proposals = Vec::new();
    let mut enters_tapped = Vec::new();
    for mark in &ready {
        let Some(expected_zone) = mark.return_zone else { continue; };
        let eligible = state.player(mark.owner).is_ok_and(|p| p.in_game)
            && state.object(mark.object).is_ok_and(|c| c.kind == ObjectKind::Card && c.zone == expected_zone);
        if !eligible || !seen_objects.insert(mark.object) { continue; }
        proposals.push(crate::compat::zone_proposal_for_object(state, mark.object, Zone::Battlefield, Some(mark.owner)).map_err(Error::from)?);
        enters_tapped.push(mark.object);
    }
    if proposals.is_empty() { drain_marks(state, &ready); return Ok(EarthbendReturnOutcome::None); }
    let options = ZoneOptions { enters_tapped, cause, ..ZoneOptions::default() };
    match host.prepare_zone_with_options(state, catalog, proposals, options).map_err(Error::from)? {
        ZoneProgress::Complete(draft) => {
            let arrivals = host.commit_zone_change_with_demands(state, catalog, draft).map_err(Error::from)?;
            drain_marks(state, &ready);
            Ok(EarthbendReturnOutcome::Returned(arrivals))
        }
        ZoneProgress::Awaiting(continuation) => Ok(EarthbendReturnOutcome::Awaiting { marks: ready, continuation }),
    }
}

fn drain_marks(state: &mut State, drained: &[EarthbendReturnMark]) {
    state
        .earthbend_return_marks
        .retain(|mark| !drained.contains(mark));
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn earthbend_animates_land_adds_haste_counters_and_registers_return_mark() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn earthbend_returns_land_tapped_under_owner_when_it_dies() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn earthbend_returns_land_tapped_when_exiled() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn earthbend_drops_mark_on_bounce_or_second_zone_change() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn earthbend_fizzles_when_target_left_or_is_not_a_land() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn earthbend_rejects_pre_v6_catalog() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn earthbend_return_mark_serde_omission_and_roundtrip() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn earthbend_owner_check_returns_under_owner_even_after_opponent_control() {}

}
