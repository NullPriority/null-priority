//! Validate and commit exact counter changes after replacement preparation.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub use np_rules_state_data::events::counters::{CounterPaymentCause};

use super::library_disclosure::emit_optional_cause;
use super::{EventError, EventId, EventKind, event_at, tail};
use crate::game::artifacts::{AbilityId, Catalog, CounterKind, cost::CostSlotId};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::host::EventsDomainsHost;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CounterDirection {
    Place,
    Remove,
    PayRemoval,
}

/// These inputs are the checked result amounts from effect preparation /
/// replacement ordering. Player payloads never contain them.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ResolvedCounterLeg {
    pub object: ObjectRef,
    pub counter: CounterKind,
    pub direction: CounterDirection,
    pub amount: u32,
    pub cause: Option<EventId>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CounterAmountUpdate {
    pub object: ObjectRef,
    pub counter: CounterKind,
    pub before: u32,
    pub after: u32,
}


#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PaidCounterRemoval {
    pub payer: SeatId,
    pub ability: AbilityId,
    pub slot: CostSlotId,
    pub subject: ObjectRef,
    pub counter: CounterKind,
    pub amount: u32,
}

impl PaidCounterRemoval {
    fn cause(&self) -> CounterPaymentCause {
        CounterPaymentCause {
            payer: self.payer,
            ability: self.ability.clone(),
            slot: self.slot,
        }
    }
}

struct CounterResult {
    update: CounterAmountUpdate,
    cause: Option<EventId>,
    payment: Option<CounterPaymentCause>,
    actor: Option<SeatId>,
}

pub struct PreparedCounters {
    updates: Vec<CounterAmountUpdate>,
    results: Vec<CounterResult>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CounterReceipt {
    pub event: EventId,
    pub update: CounterAmountUpdate,
}

pub fn counter_name(kind: CounterKind) -> &'static str {
    kind.name()
}

fn current_count(state: &State, object: ObjectRef, kind: CounterKind) -> Result<u32, EventError> {
    let card = state.object(object)?;
    if !state.counter_subject_is_live(card, kind) {
        return Err(EventError::Invalid(
            "counter placement or removal needs a supported live object",
        ));
    }
    Ok(card
        .counters
        .get(counter_name(kind))
        .copied()
        .unwrap_or_default())
}

/// Keep the actual before/after of each statement, while staging one final
/// update per exact permanent/counter lane for State's atomic mutation.
pub fn prepare_resolved_counters(
    state: &State,
    legs: Vec<ResolvedCounterLeg>,
) -> Result<PreparedCounters, EventError> {
    prepare_resolved_counters_with_actor(state, legs, None)
}

/// A placement prohibited by the current battlefield cannot pay a counter cost.
pub fn allows_permanent_counter_placement(
    read: &crate::game::layers::CharacteristicRead<'_>,
    recipient: &crate::game::layers::CharacteristicFacts,
    counter: CounterKind,
) -> Result<bool, crate::game::wire::Error> {
    use crate::game::artifacts::{AbilityKind, CounterProhibitionRelation, CounterProhibitionTargetKind};
    use crate::game::state::AttachmentTarget;

    let name = counter_name(counter);
    for permanent in read.state().battlefield() {
        let source = permanent.reference();
        let Some(active) = read
            .host()
            .active_source_abilities(read.state(), read.catalog(), source)?
        else {
            continue;
        };
        for ability in active.programs {
            let AbilityKind::CounterProhibition { rule } = &ability.kind else { continue; };
            if rule.target_kind != CounterProhibitionTargetKind::Permanent
                || rule.counter_name.as_deref().is_some_and(|kind| kind != name)
                || (!rule.types_any.is_empty() && !rule.types_any.iter().any(|kind| recipient.has_type(*kind)))
            {
                continue;
            }
            let prohibits = match rule.relation {
                CounterProhibitionRelation::Any => true,
                CounterProhibitionRelation::SelfPermanent => recipient.reference == source,
                CounterProhibitionRelation::You => recipient.controller == permanent.controller,
                CounterProhibitionRelation::Opponent => recipient.controller != permanent.controller,
                CounterProhibitionRelation::Attached => permanent.attached_to == Some(AttachmentTarget::Object(recipient.reference)),
                CounterProhibitionRelation::OpponentRemoval => false,
            };
            if prohibits { return Ok(false); }
        }
    }
    Ok(true)
}

/// Prepare resolved counter changes with their authoritative player. Placement
/// and exile time-counter removal observers use this witness. Other removal
/// events keep their existing payload.
pub fn prepare_resolved_counters_with_actor(
    state: &State,
    legs: Vec<ResolvedCounterLeg>,
    actor: Option<SeatId>,
) -> Result<PreparedCounters, EventError> {
    let mut updates: Vec<CounterAmountUpdate> = Vec::new();
    let mut results = Vec::new();
    for leg in legs {
        if leg
            .cause
            .is_some_and(|event| event_at(state, event).is_none())
        {
            return Err(EventError::Invalid("counter result has no committed cause"));
        }
        let initial = current_count(state, leg.object, leg.counter)?;
        let known = updates
            .iter_mut()
            .find(|row| row.object == leg.object && row.counter == leg.counter);
        let before = known.as_ref().map_or(initial, |row| row.after);
        let after = match leg.direction {
            CounterDirection::Place => before.checked_add(leg.amount).ok_or(
                EventError::Invalid("counter placement exceeds supported count"),
            )?,
            CounterDirection::Remove => before.saturating_sub(leg.amount),
            CounterDirection::PayRemoval => before
                .checked_sub(leg.amount)
                .ok_or(EventError::Invalid("counter cost can no longer be paid"))?,
        };
        if before == after {
            continue;
        }
        let update = CounterAmountUpdate {
            object: leg.object,
            counter: leg.counter,
            before,
            after,
        };
        if let Some(known) = known {
            known.after = after;
        } else {
            updates.push(update);
        }
        results.push(CounterResult {
            update,
            cause: leg.cause,
            payment: None,
            actor: actor.filter(|_| leg.direction == CounterDirection::Place
                || (leg.direction == CounterDirection::Remove && leg.counter == CounterKind::Time
                    && state.object(leg.object).is_ok_and(|card| card.zone == Zone::Exile))),
        });
    }
    Ok(PreparedCounters { updates, results })
}

/// All APNAP choices are locked before the first change. Carry each placing
/// player's identity through the shared simultaneous counter transaction.
pub fn prepare_player_counter_choices(
    state: &State, choices: &[(SeatId, ObjectRef)], cause: Option<EventId>,
) -> Result<PreparedCounters, EventError> {
    let mut seen = std::collections::BTreeSet::new();
    let mut actors = std::collections::BTreeSet::new();
    let mut legs = Vec::new();
    for &(actor, object) in choices {
        if !state.player(actor)?.in_game || !actors.insert(actor) || !seen.insert(object) {
            return Err(EventError::Invalid("duplicate or inactive counter choice"));
        }
        legs.push(ResolvedCounterLeg {
            object, counter: CounterKind::PlusOnePlusOne, direction: CounterDirection::Place, amount: 2, cause,
        });
    }
    let mut prepared = prepare_resolved_counters(state, legs)?;
    if prepared.results.len() != choices.len() {
        return Err(EventError::Invalid("counter choice lost its player"));
    }
    for (result, &(actor, object)) in prepared.results.iter_mut().zip(choices) {
        if result.update.object != object {
            return Err(EventError::Invalid("counter choice changed its subject"));
        }
        result.actor = Some(actor);
    }
    Ok(prepared)
}

/// This admission binds the actual paid object and reason; the existing
/// mutation atom and CounterRemoved receipt still commit the result.
pub fn prepare_counter_payment(
    state: &State,
    paid: &PaidCounterRemoval,
) -> Result<PreparedCounters, EventError> {
    prepare_selected_counter_payment(state, paid, false)
}

/// A selected cost may admit an owned suspended card if that printed price
/// explicitly allows it. The ordinary source-counter path remains battlefield-only.
pub fn prepare_selected_counter_payment(
    state: &State,
    paid: &PaidCounterRemoval,
    include_suspended_exile: bool,
) -> Result<PreparedCounters, EventError> {
    let source = state.object(paid.subject)?;
    let authorized = match source.zone {
        Zone::Battlefield => source.controller == paid.payer && !source.phased_out,
        Zone::Exile => include_suspended_exile
            && paid.amount == 1
            && paid.counter == CounterKind::Time
            && source.owner == paid.payer
            && state.counter_subject_is_live(source, paid.counter),
        _ => false,
    };
    if paid.amount == 0
        || paid.ability.is_empty()
        || !state.player(paid.payer)?.in_game
        || source.face_down
        || !authorized
    {
        return Err(EventError::Invalid(
            "counter payment lacks its authorized exact source",
        ));
    }
    let mut prepared = prepare_resolved_counters(
        state,
        vec![ResolvedCounterLeg {
            object: paid.subject,
            counter: paid.counter,
            direction: CounterDirection::PayRemoval,
            amount: paid.amount,
            cause: None,
        }],
    )?;
    let [result] = prepared.results.as_mut_slice() else {
        return Err(EventError::Invalid(
            "paid counter removal has no actual result",
        ));
    };
    result.payment = Some(paid.cause());
    Ok(prepared)
}

pub fn validate_paid_counter_removal(
    state: &State,
    removal: EventId,
    paid: &PaidCounterRemoval,
) -> Result<(), EventError> {
    if !matches!(event_at(state, removal).map(|row| &row.kind),
        Some(EventKind::CounterRemoved { subject, counter, amount, payment: Some(cause), .. })
            if (*subject, counter.as_str(), *amount, cause)
                == (paid.subject, counter_name(paid.counter), paid.amount, &paid.cause()))
    {
        return Err(EventError::Invalid(
            "paid counter removal does not match the actual committed cost",
        ));
    }
    Ok(())
}

impl PreparedCounters {
    /// Entry counters are placed by the entering permanent's controller.
    pub fn bind_entry_actors(&mut self, state: &State) -> Result<(), EventError> {
        for result in &mut self.results {
            if result.update.after > result.update.before {
                result.actor = Some(state.object(result.update.object)?.controller);
            }
        }
        Ok(())
    }
}

pub fn placement_creature_fact(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    object: ObjectRef,
) -> Result<Option<bool>, EventError> {
    if catalog.schema_version() < 6 { return Ok(None); }
    let facts = host
        .current_characteristics(state, catalog, object)
        .map_err(EventError::Dependency)?
        .ok_or(EventError::Invalid("counter placement lacks battlefield characteristics"))?;
    Ok(Some(facts.has_type(crate::game::artifacts::CardType::Creature)))
}

pub fn commit_counters(
    state: &mut State,
    host: &dyn EventsDomainsHost,
    prepared: PreparedCounters,
) -> Result<Vec<CounterReceipt>, EventError> {
    commit_counters_recording_types(state, None, host, prepared)
}

/// Keep the existing observer policy at each caller. Only the typed placement
/// owner has both the catalog and exact recipient before the batch commits.
pub fn commit_counters_recording_types(
    state: &mut State,
    catalog: Option<&Catalog>,
    host: &dyn EventsDomainsHost,
    prepared: PreparedCounters,
) -> Result<Vec<CounterReceipt>, EventError> {
    let count = u64::try_from(prepared.results.len())
        .map_err(|_| EventError::Invalid("too many counter occurrences"))?;
    tail(state)
        .0
        .checked_add(count)
        .ok_or(EventError::Invalid("counter event span overflow"))?;
    for update in &prepared.updates {
        if current_count(state, update.object, update.counter)? != update.before {
            return Err(EventError::Invalid("prepared counter subjects changed"));
        }
    }
    let ordered = prepared.results.iter().map(|row| row.update).collect::<Vec<_>>();
    let mut facts = std::collections::BTreeMap::new();
    if let Some(catalog) = catalog {
        for result in &prepared.results {
            let update = result.update;
            let card = state.object(update.object)?;
            if result.actor.is_some() && update.after > update.before && card.zone == Zone::Battlefield
                && !facts.contains_key(&update.object)
                && let Some(was_creature) = placement_creature_fact(state, catalog, host, update.object)?
            {
                facts.insert(update.object, (was_creature, card.controller));
            }
        }
    }
    host.commit_ordered_counter_amounts(state, &ordered)?;
    let mut receipts = Vec::with_capacity(prepared.results.len());
    for result in prepared.results {
        let update = result.update;
        let counter = counter_name(update.counter).into();
        let kind = if update.after > update.before {
            EventKind::CounterPlaced {
                subject: update.object,
                counter,
                amount: update.after - update.before,
                actor: result.actor,
                was_creature: facts.get(&update.object).map(|fact| fact.0),
                recipient_controller: facts.get(&update.object).map(|fact| fact.1),
            }
        } else {
            EventKind::CounterRemoved {
                subject: update.object,
                counter,
                amount: update.before - update.after,
                payment: result.payment,
                actor: result.actor,
            }
        };
        let event = emit_optional_cause(state, result.cause, kind)?;
        receipts.push(CounterReceipt { event, update });
    }
    Ok(receipts)
}

/// Publish `discover_counter_placed` for every actual positive counter
/// placement receipt across all counter kinds (including lore, defense,
/// loyalty, finality, stun, poison, rad, energy, +1/+1, -1/-1, and keyword
/// counters).
pub fn discover_placed_counters(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    receipts: &[CounterReceipt],
) -> Result<(), EventError> {
    for receipt in receipts {
        if receipt.update.after > receipt.update.before {
            host.discover_counter_placed(
                state,
                catalog,
                receipt.event,
                receipt.update.object,
                counter_name(receipt.update.counter),
                receipt.update.after - receipt.update.before,
            )?;
        }
    }
    Ok(())
}

/// Publish `discover_counter_removed` for every actual positive counter
/// removal receipt across all counter kinds (including time counters for
/// CR 702.63 Vanishing).
pub fn discover_removed_counters(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    receipts: &[CounterReceipt],
) -> Result<(), EventError> {
    for receipt in receipts {
        if receipt.update.after < receipt.update.before {
            let event = receipt.event;
            let subject = receipt.update.object;
            let counter = counter_name(receipt.update.counter);
            let amount = receipt.update.before - receipt.update.after;
            let before = receipt.update.before;
            let after = receipt.update.after;
            host.discover_counter_removed(
                state, catalog, event, subject, counter, amount, before, after,
            )?;
            if receipt.update.counter == CounterKind::Time && after == 0 && before > 0
                && state.object(subject).is_ok_and(|card| card.zone == Zone::Exile)
            {
                host.enqueue_suspend(
                    state,
                    catalog,
                    subject,
                    event,
                    super::TriggerContext::CounterRemoved { event, subject },
                )?;
            }
        }
    }
    Ok(())
}

/// CR 702.63a (Vanishing) / CR 310.11b (Battle Siege): true when a transition
/// actually removes the last counter of `counter` from a permanent
/// (`before > 0 && after == 0`).
pub fn is_last_counter_removed(update: CounterAmountUpdate, counter: CounterKind) -> bool {
    update.counter == counter && update.before > 0 && update.after == 0
}

/// True when a committed counter placement transitions strictly across
/// `threshold` (`before < threshold && after >= threshold`, `threshold > 0`)
/// for the matching counter kind. Derived strictly from the transition delta
/// rather than the final total alone.
pub fn is_counter_threshold_crossed(
    update: CounterAmountUpdate,
    counter: CounterKind,
    threshold: u32,
) -> bool {
    update.counter == counter
        && threshold > 0
        && update.before < threshold
        && update.after >= threshold
}

/// Number of trigger occurrences implied by one committed counter update:
/// `0` if counters did not increase, `after - before` for per-counter triggers
/// (`counter.single_put`), and `1` for one-or-more batch triggers (`counter.put`).
pub fn counter_placed_occurrence_count(
    update: CounterAmountUpdate,
    per_counter: bool,
) -> u32 {
    if update.after <= update.before {
        0
    } else if per_counter {
        update.after - update.before
    } else {
        1
    }
}

/// Commit prepared counter changes and discover placed-counter triggers for
/// every actual positive placement without altering `commit_counters`'s
/// signature for existing callers that lack a `&Catalog`.
pub fn commit_counters_with_catalog(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    prepared: PreparedCounters,
) -> Result<Vec<CounterReceipt>, EventError> {
    let receipts = commit_counters_recording_types(state, Some(catalog), host, prepared)?;
    discover_placed_counters(state, catalog, host, &receipts)?;
    discover_removed_counters(state, catalog, host, &receipts)?;
    Ok(receipts)
}

/// Ordered replacement modification on a counter placement (e.g. Hardened
/// Scales, Doubling Season, Vorinclex). Under CR 614.6 / CR 122.6, placing 0
/// counters is unaffected by replacement effects.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CounterModification {
    Add(u32),
    Multiply(u32),
}

pub fn apply_counter_modifications(
    amount: u32,
    modifiers: &[CounterModification],
) -> Result<u32, EventError> {
    if amount == 0 {
        return Ok(0);
    }
    let mut current = amount;
    for modifier in modifiers {
        current = match *modifier {
            CounterModification::Add(delta) => current
                .checked_add(delta)
                .ok_or(EventError::Invalid("counter placement modification overflow"))?,
            CounterModification::Multiply(factor) => current
                .checked_mul(factor)
                .ok_or(EventError::Invalid("counter placement multiplication overflow"))?,
        };
    }
    Ok(current)
}

/// CR 704.5q: compute annihilated pairs and surviving counts for `+1/+1` and
/// `-1/-1` counters on the same permanent.
pub fn pair_annihilated_pt_counters(plus_one: u32, minus_one: u32) -> (u32, u32, u32) {
    let removed = plus_one.min(minus_one);
    (removed, plus_one - removed, minus_one - removed)
}

/// Construct the CR 122.1d replacement leg removing one stun counter instead
/// of untapping a tapped permanent.
pub fn stun_removal_leg(object: ObjectRef) -> ResolvedCounterLeg {
    ResolvedCounterLeg {
        object,
        counter: CounterKind::Stun,
        direction: CounterDirection::Remove,
        amount: 1,
        cause: None,
    }
}

/// Build ordered single-counter removal transitions (e.g. shield counters
/// removed across a simultaneous replacement batch) against live permanents.
pub fn ordered_removal_updates(
    state: &State,
    counter: CounterKind,
    subjects: impl IntoIterator<Item = ObjectRef>,
) -> Result<Vec<CounterAmountUpdate>, EventError> {
    let mut balances = std::collections::BTreeMap::new();
    let mut updates = Vec::new();
    for object in subjects {
        let initial = current_count(state, object, counter)?;
        let remaining = balances.entry(object).or_insert(initial);
        let before = *remaining;
        let after = before
            .checked_sub(1)
            .ok_or(EventError::Invalid("counter no longer exists for removal"))?;
        updates.push(CounterAmountUpdate {
            object,
            counter,
            before,
            after,
        });
        *remaining = after;
    }
    Ok(updates)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::state::ObjectId;

    #[test]
    fn counter_modifications_respect_order_zero_noop_and_overflow() {
        assert_eq!(
            apply_counter_modifications(
                0,
                &[CounterModification::Add(1), CounterModification::Multiply(2)],
            )
            .unwrap(),
            0
        );
        // Add then multiply: (1 + 1) * 2 = 4.
        assert_eq!(
            apply_counter_modifications(
                1,
                &[CounterModification::Add(1), CounterModification::Multiply(2)],
            )
            .unwrap(),
            4
        );
        // Multiply then add: (1 * 2) + 1 = 3.
        assert_eq!(
            apply_counter_modifications(
                1,
                &[CounterModification::Multiply(2), CounterModification::Add(1)],
            )
            .unwrap(),
            3
        );
        assert!(apply_counter_modifications(u32::MAX, &[CounterModification::Add(1)]).is_err());
        assert!(
            apply_counter_modifications(u32::MAX, &[CounterModification::Multiply(2)]).is_err()
        );
    }

    #[test]
    fn pt_counter_annihilation_and_stun_leg_match_cr_rules() {
        assert_eq!(pair_annihilated_pt_counters(3, 2), (2, 1, 0));
        assert_eq!(pair_annihilated_pt_counters(2, 5), (2, 0, 3));
        assert_eq!(pair_annihilated_pt_counters(4, 4), (4, 0, 0));
        assert_eq!(pair_annihilated_pt_counters(0, 3), (0, 0, 3));

        let object = ObjectRef {
            id: ObjectId(5),
            incarnation: 1,
        };
        let leg = stun_removal_leg(object);
        assert_eq!(leg.object, object);
        assert_eq!(leg.counter, CounterKind::Stun);
        assert_eq!(leg.direction, CounterDirection::Remove);
        assert_eq!(leg.amount, 1);
        assert_eq!(leg.cause, None);
    }

    #[test]
    fn last_counter_removed_matches_vanishing_transition() {
        let object = ObjectRef {
            id: ObjectId(7),
            incarnation: 1,
        };
        let make = |counter, before, after| CounterAmountUpdate {
            object,
            counter,
            before,
            after,
        };

        assert!(is_last_counter_removed(
            make(CounterKind::Time, 1, 0),
            CounterKind::Time
        ));
        assert!(is_last_counter_removed(
            make(CounterKind::Time, 3, 0),
            CounterKind::Time
        ));
        assert!(!is_last_counter_removed(
            make(CounterKind::Time, 2, 1),
            CounterKind::Time
        ));
        assert!(!is_last_counter_removed(
            make(CounterKind::Time, 0, 0),
            CounterKind::Time
        ));
        assert!(!is_last_counter_removed(
            make(CounterKind::Time, 0, 1),
            CounterKind::Time
        ));
        assert!(!is_last_counter_removed(
            make(CounterKind::PlusOnePlusOne, 1, 0),
            CounterKind::Time
        ));
        assert!(is_last_counter_removed(
            make(CounterKind::Defense, 1, 0),
            CounterKind::Defense
        ));
        assert!(is_last_counter_removed(
            make(CounterKind::Defense, 4, 0),
            CounterKind::Defense
        ));
        assert!(!is_last_counter_removed(
            make(CounterKind::Defense, 2, 1),
            CounterKind::Defense
        ));
        assert!(!is_last_counter_removed(
            make(CounterKind::Defense, 0, 0),
            CounterKind::Defense
        ));
        assert!(!is_last_counter_removed(
            make(CounterKind::Time, 1, 0),
            CounterKind::Defense
        ));
    }

    #[test]
    fn threshold_crossing_and_occurrence_multiplicity_follow_delta() {
        let object = ObjectRef {
            id: ObjectId(11),
            incarnation: 1,
        };
        let make = |counter, before, after| CounterAmountUpdate {
            object,
            counter,
            before,
            after,
        };

        // Exact landing and overshoot (e.g., replacement doubler) cross threshold 12.
        assert!(is_counter_threshold_crossed(
            make(CounterKind::Hour, 11, 12),
            CounterKind::Hour,
            12
        ));
        assert!(is_counter_threshold_crossed(
            make(CounterKind::Hour, 10, 13),
            CounterKind::Hour,
            12
        ));
        // Already at/above threshold, unchanged, unrelated kind, or threshold 0 never cross.
        assert!(!is_counter_threshold_crossed(
            make(CounterKind::Hour, 12, 13),
            CounterKind::Hour,
            12
        ));
        assert!(!is_counter_threshold_crossed(
            make(CounterKind::Hour, 12, 12),
            CounterKind::Hour,
            12
        ));
        assert!(!is_counter_threshold_crossed(
            make(CounterKind::PlusOnePlusOne, 11, 12),
            CounterKind::Hour,
            12
        ));
        assert!(!is_counter_threshold_crossed(
            make(CounterKind::Hour, 0, 1),
            CounterKind::Hour,
            0
        ));

        // Two counters in one change: 2 per-counter occurrences vs 1 batch occurrence.
        let batch_two = make(CounterKind::PlusOnePlusOne, 1, 3);
        assert_eq!(counter_placed_occurrence_count(batch_two, true), 2);
        assert_eq!(counter_placed_occurrence_count(batch_two, false), 1);

        // Two separate single-counter changes: 1 + 1 = 2 under both modes.
        let first = make(CounterKind::PlusOnePlusOne, 1, 2);
        let second = make(CounterKind::PlusOnePlusOne, 2, 3);
        assert_eq!(
            counter_placed_occurrence_count(first, false)
                + counter_placed_occurrence_count(second, false),
            2
        );
        // Zero delta or removal emits zero placed occurrences.
        assert_eq!(
            counter_placed_occurrence_count(make(CounterKind::PlusOnePlusOne, 3, 3), true),
            0
        );
        assert_eq!(
            counter_placed_occurrence_count(make(CounterKind::PlusOnePlusOne, 3, 2), false),
            0
        );
    }
}
