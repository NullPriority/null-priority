//! A defender chooses the exception to a same-turn declaration rule.

use super::{EffectProgress, bindings, completed, effect_error, invalid_state};
use crate::game::artifacts::{CardType, Catalog, TargetRequirement};
use crate::game::events::{self, EventKind};
use crate::game::layers::CharacteristicRead;
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, SeatId, State};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, Target};

fn domain(
    state: &State, catalog: &Catalog, entry: &StackEntry,
) -> Result<Option<(SeatId, Vec<ObjectRef>)>, Error> {
    let Some(target @ Target::Player { seat }) = bindings::current_bound_target(state, entry, 0)?
        else { return Ok(None); };
    if !crate::game::actions::target_is_legal(
        state, catalog, bindings::target_context(entry), &TargetRequirement::OpponentPlayer, &target,
    )? {
        return Ok(None);
    }
    let read = CharacteristicRead::new(state, catalog);
    let mut creatures = Vec::new();
    for card in state.battlefield().filter(|card| card.controller == seat && !card.phased_out) {
        let object = card.reference();
        if read.current(object)?.is_some_and(|facts| facts.has_type(CardType::Creature)) {
            creatures.push(object);
        }
    }
    Ok(Some((seat, creatures)))
}

pub(super) fn slot(
    state: &State, catalog: &Catalog, entry: &StackEntry,
) -> Result<Option<(SeatId, ChoiceSlot)>, Error> {
    let Some((actor, choices)) = domain(state, catalog, entry)? else { return Ok(None); };
    Ok((!choices.is_empty()).then(|| (actor, ChoiceSlot {
        id: "choose_lone_blocker".into(), min: 1, max: 1,
        options: choices.into_iter().map(|object|
            ChoiceValue::Target { target: Target::Object { object } }).collect(),
    })))
}

pub(super) fn commit(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, except: Option<ObjectRef>,
) -> Result<EffectProgress, Error> {
    let Some((defender, choices)) = domain(state, catalog, entry)? else { return Ok(completed(false)); };
    if !except.map_or_else(|| choices.is_empty(), |object| choices.contains(&object)) {
        return Err(invalid_state("Lone blocker choice no longer belongs to the target defender"));
    }
    let anchor = entry.public_announcement.ok_or_else(|| invalid_state("Lone blocker lacks its resolving cast"))?;
    let turn = state.turn_sequence();
    events::emit_caused(state, anchor, EventKind::LoneBlockerChosen { defender, except, turn })
        .map_err(|error| effect_error(entry, error))?;
    Ok(completed(true))
}
