//! Exact recipient sets and single-target resolution modifiers.

use super::{event_error, invalid_state};
use crate::game::artifacts::{CardType, Catalog, ObjectPredicate};
use crate::game::events::{self, EventKind};
use crate::game::layers::{self, MatchContext, Modifier};
use crate::game::scheduler::StackEntry;
use crate::game::state::{AttachmentTarget, ObjectRef, State, Zone};
use crate::game::wire::Error;

fn context(entry: &StackEntry) -> MatchContext {
    MatchContext {
        controller: entry.object.controller,
        source: entry.object.source,
    }
}

pub(super) fn modify_target(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: ObjectRef,
    modifier: &Modifier,
    condition: Option<&ObjectPredicate>,
) -> Result<bool, Error> {
    if let Some(predicate) = condition {
        let Some(facts) = layers::current_characteristics(state, catalog, target)? else {
            return Ok(false);
        };
        if !layers::matches(&facts, predicate, context(entry)) {
            return Ok(false);
        }
    }
    layers::add_until_end_of_turn(state, catalog, target, modifier.clone())?;
    Ok(true)
}

pub(super) fn modify_selection(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    predicate: &ObjectPredicate,
    modifier: &Modifier,
) -> Result<bool, Error> {
    let recipients = layers::select_battlefield(state, catalog, predicate, context(entry))?;
    if recipients.is_empty() {
        return Ok(false);
    }
    layers::add_until_end_of_turn_set(state, catalog, &recipients, modifier.clone())?;
    Ok(true)
}

pub(super) fn attach_source(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: ObjectRef,
) -> Result<bool, Error> {
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("equip resolution lost its source"))?;
    let Some(facts) = layers::current_characteristics(state, catalog, source)? else {
        return Ok(false);
    };
    if facts.zone != Zone::Battlefield
        || !facts.has_type(CardType::Artifact)
        || !facts.subtypes.iter().any(|subtype| subtype == "equipment")
    {
        return Ok(false);
    }
    let previous = match state.object(source).map_err(invalid_state)?.attached_to {
        Some(AttachmentTarget::Object(object)) if object == target => return Ok(false),
        Some(AttachmentTarget::Object(object)) => Some(object),
        _ => None,
    };
    state
        .attach_to_object(source, target)
        .map_err(invalid_state)?;
    events::emit(
        state,
        EventKind::AttachmentChanged {
            source,
            target,
            previous,
        },
    )
    .map_err(|error| event_error(entry, "attachment.equip", error))?;
    Ok(true)
}
