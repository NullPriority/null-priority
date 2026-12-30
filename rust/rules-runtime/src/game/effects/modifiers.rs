//! Exact recipient sets and single-target resolution modifiers.

use super::{effect_error, invalid_state};
use crate::game::artifacts::{Catalog, ObjectPredicate};
use crate::game::attachments::{self, AttachmentPurpose};
use crate::game::events::{self, EventKind};
use crate::game::layers::{self, MatchContext, Modifier};
use crate::game::scheduler::{StackEntry, StackKind};
use crate::game::state::{ObjectRef, State};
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
    let requirements;
    let purpose = if entry.object.kind == StackKind::ActivatedAbility {
        let ability = super::resolution_ability(catalog, entry)?;
        requirements = super::target_bindings(ability, entry)?;
        let slot = entry.object.targets.iter()
            .position(|candidate| matches!(candidate, crate::game::wire::Target::Object {object} if *object == target))
            .ok_or_else(|| invalid_state("equip resolution lost its exact target role"))?;
        let requirement = requirements.get(slot).copied().ok_or_else(|| {
            invalid_state("equip resolution lost its authored target requirement")
        })?;
        AttachmentPurpose::Equip {
            activator: entry.object.controller,
            requirement,
        }
    } else {
        AttachmentPurpose::Effect
    };
    let Some(prepared) =
        attachments::prepare_equipment_attachment(state, catalog, source, target, purpose)?
    else {
        return Ok(false);
    };
    state
        .attach_to_object(prepared.source, prepared.recipient)
        .map_err(|error| effect_error(entry, error))?;
    events::emit(
        state,
        EventKind::AttachmentChanged {
            source: prepared.source,
            target: prepared.recipient,
            previous: prepared.previous,
        },
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(true)
}
