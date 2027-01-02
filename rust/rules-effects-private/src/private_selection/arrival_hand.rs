//! Resolve only the confirmed private hand entry and its committed arrival.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use super::{
    CardType, Catalog, Error, LibraryCardFilter, SeatId, StackEntry, State, Zone,
};
use crate::compat::{cause, effect_error, invalid_state, journal};
use crate::host::{EffectsPrivateHost, LifeBatch, LifeGainPlan};
use np_rules_state_data::events::{self, AttackingHandEntry, EventKind, ZoneArrival};

pub fn land_count_bounded_permanent_filter(
    host: &dyn EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
) -> Result<LibraryCardFilter, Error> {
    let maximum = controlled_land_count(host, state, catalog, controller)?;
    Ok(LibraryCardFilter {
        types_any: vec![
            CardType::Artifact,
            CardType::Battle,
            CardType::Creature,
            CardType::Enchantment,
            CardType::Land,
            CardType::Planeswalker,
        ],
        mana_value: Some(
            np_card_program::artifacts::object_predicate::ManaValueFilter::AtMost(maximum),
        ),
        ..Default::default()
    })
}

pub fn controlled_land_count(
    host: &dyn EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
) -> Result<u32, Error> {
    let mut maximum = 0u32;
    for card in state.battlefield().filter(|card| !card.phased_out) {
        if host
            .current_characteristics(state, catalog, card.reference())?
            .is_some_and(|facts| facts.controller == controller && facts.has_type(CardType::Land))
        {
            maximum = maximum
                .checked_add(1)
                .ok_or_else(|| invalid_state("land count overflow"))?;
        }
    }
    Ok(maximum)
}

pub fn apply_put_land_life(
    host: &dyn EffectsPrivateHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    subtype: &str,
    amount: u32,
    arrivals: &[ZoneArrival],
) -> Result<(), Error> {
    if let [arrival] = arrivals
        && arrival.departure.origin == Zone::Hand
        && arrival.destination == Zone::Battlefield
        && host
            .current_characteristics(state, catalog, arrival.object)?
            .is_some_and(|facts| {
                facts
                    .subtypes
                    .iter()
                    .any(|item| item.eq_ignore_ascii_case(subtype))
            })
    {
        let source = host.bindings_source_facts(state, catalog, entry)?;
        host.apply_life_batch(
            state,
            catalog,
            LifeBatch {
                losses: Vec::new(),
                gain: LifeGainPlan::Fixed {
                    seat: actor,
                    amount,
                },
                source,
                cause: Some(arrival.event),
            },
        )
        .map_err(|error| effect_error(entry, error))?;
    }
    Ok(())
}

pub const ATTACK_AIM: &str = "hand_attack_aim";

pub fn candidates(
    host: &dyn EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<Vec<np_rules_state_data::combat::AttackRecipient>, Error> {
    if state.active_player() != actor || host.beginning_combat_receipt(state).is_none() {
        return Ok(Vec::new());
    }
    host.attacking_entry_candidates(state, catalog, actor)
}

struct InvalidInput;
impl InvalidInput {
    fn error(message:impl Into<String>)->Error {Error::new(np_rules_state_data::wire::ErrorCode::InvalidSelection,message)}
}

pub fn aim_target(aim:np_rules_state_data::combat::AttackRecipient)->np_rules_state_data::wire::Target {
    use np_rules_state_data::wire::Target;
    match aim {
        np_rules_state_data::combat::AttackRecipient::Player(seat)=>Target::Player {seat},
        np_rules_state_data::combat::AttackRecipient::Object(object)=>Target::Object {object:object.permanent.object},
    }
}

pub fn capture_aim(
    host: &dyn EffectsPrivateHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    selected: &[np_rules_state_data::state::ObjectRef],
    input: Option<&np_rules_state_data::wire::ChoiceInput>,
) -> Result<(), Error> {
    use np_rules_state_data::scheduler::SchedulerEvent;
    use np_rules_state_data::wire::ChoiceValue;
    let actor = entry.object.controller;
    if selected.is_empty() {
        if input.is_some_and(|choice| !choice.values.is_empty()) {
            return Err(InvalidInput::error("cannot aim an unchosen creature"));
        }
        return Ok(());
    }
    let [object] = selected else {
        return Err(InvalidInput::error("choose one creature"));
    };
    let aims = candidates(host, state, catalog, actor)?;
    let values = input.map_or(&[][..], |choice| choice.values.as_slice());
    let chosen = match (aims.as_slice(), values) {
        ([], []) => return Ok(()),
        ([only], []) => *only,
        (_, [ChoiceValue::Target { target }]) => aims
            .into_iter()
            .find(|aim| aim_target(*aim) == *target)
            .ok_or_else(|| InvalidInput::error("choose a legal attack recipient"))?,
        _ => {
            return Err(InvalidInput::error(
                "choose one attack recipient for the entering creature",
            ));
        }
    };
    let combat = host
        .beginning_combat_receipt(state)
        .ok_or_else(|| invalid_state("entering creature lost its combat occurrence"))?;
    let parent =
        cause(entry).ok_or_else(|| invalid_state("attacking hand entry lacks a resolving cause"))?;
    host.emit_caused(
        state,
        parent,
        EventKind::Scheduler(SchedulerEvent::EnteringAttackChosen {
            actor,
            stack: entry.id,
            object: *object,
            combat,
            aim: chosen,
        }),
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(())
}

pub fn checked_aim(
    host: &dyn EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    previous: np_rules_state_data::state::ObjectRef,
) -> Result<Option<AttackingHandEntry>, Error> {
    use np_rules_state_data::scheduler::SchedulerEvent;
    let actor = entry.object.controller;
    let legal = candidates(host, state, catalog, actor)?;
    let expected_cause = cause(entry);
    let mut receipts = journal(state).iter().filter_map(|row| match row.kind {
        EventKind::Scheduler(SchedulerEvent::EnteringAttackChosen {
            actor: chooser,
            stack,
            object,
            combat,
            aim,
        }) if chooser == actor
            && stack == entry.id
            && object == previous
            && row.cause == expected_cause =>
        {
            Some(AttackingHandEntry {
                previous,
                actor,
                combat,
                aim,
                receipt: row.id,
            })
        }
        _ => None,
    });
    let found = receipts.next();
    if receipts.next().is_some()
        || match found {
            Some(row) => {
                !legal.contains(&row.aim) || host.beginning_combat_receipt(state) != Some(row.combat)
            }
            None => !legal.is_empty(),
        }
    {
        return Err(invalid_state(
            "private attacking entry changed its chosen combat recipient",
        ));
    }
    Ok(found)
}

pub fn eligible_attackers(
    host: &dyn EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    cards: impl IntoIterator<Item = np_rules_state_data::state::ObjectRef>,
    filter: &np_card_program::artifacts::private_selection::HandAttackerFilter,
) -> Result<Vec<np_rules_state_data::state::ObjectRef>, Error> {
    use np_card_program::artifacts::private_selection::HandAttackerFilter;
    let ceiling = if *filter == HandAttackerFilter::AttackingCreatureCount {
        let mut count = 0u32;
        for assignment in &state.combat.attacks {
            if host
                .current_characteristics(state, catalog, assignment.assignment.attacker)?
                .is_some_and(|facts| facts.controller == actor && facts.has_type(CardType::Creature))
            {
                count = count
                    .checked_add(1)
                    .ok_or_else(|| invalid_state("attacking creature count overflow"))?;
            }
        }
        Some(count)
    } else {
        None
    };
    let mut eligible = Vec::new();
    for reference in cards {
        let Some(facts) = host.current_characteristics(state, catalog, reference)? else {
            continue;
        };
        if !facts.has_type(CardType::Creature) {
            continue;
        }
        let matches = match filter {
            HandAttackerFilter::Subtype { subtype } => {
                facts.all_creature_types
                    || facts
                        .subtypes
                        .iter()
                        .any(|found| found.eq_ignore_ascii_case(subtype))
            }
            HandAttackerFilter::AttackingCreatureCount => facts
                .mana_value
                .zip(ceiling)
                .is_some_and(|(value, limit)| value <= limit),
        };
        if matches {
            eligible.push(reference);
        }
    }
    Ok(eligible)
}
