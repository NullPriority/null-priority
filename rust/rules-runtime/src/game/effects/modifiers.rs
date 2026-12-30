//! Exact recipient sets and single-target resolution modifiers.

use super::{bindings, effect_error, invalid_state};
use crate::game::artifacts::quantity::QuantityModifier;
use crate::game::artifacts::{Catalog, Keyword, ObjectPredicate};
use crate::game::attachments::{self, AttachmentPurpose};
use crate::game::events::{self, EventKind};
use crate::game::layers::{self, MatchContext, Modifier};
use crate::game::scheduler::{StackEntry, StackKind};
use crate::game::state::{ObjectRef, State};
use crate::game::wire::Error;

enum EotPayload<'a> {
    Fixed(&'a Modifier),
    Quantity {
        quantity: &'a QuantityModifier,
        keywords: &'a [Keyword],
    },
}

fn context(entry: &StackEntry) -> MatchContext {
    MatchContext {
        controller: entry.object.controller,
        source: entry.object.source,
    }
}

fn target_matches_condition(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: ObjectRef,
    condition: Option<&ObjectPredicate>,
) -> Result<bool, Error> {
    let Some(predicate) = condition else {
        return Ok(true);
    };
    let Some(facts) = layers::current_characteristics(state, catalog, target)? else {
        return Ok(false);
    };
    Ok(layers::matches(&facts, predicate, context(entry)))
}

fn apply_eot_modifiers(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    recipients: &[ObjectRef],
    payload: EotPayload<'_>,
) -> Result<bool, Error> {
    if recipients.is_empty() {
        return Ok(false);
    }
    match payload {
        EotPayload::Fixed(modifier) => {
            layers::add_until_end_of_turn_set(state, catalog, recipients, modifier.clone())?;
            Ok(true)
        }
        EotPayload::Quantity { quantity, keywords } => match recipients {
            [target] => layers::add_quantity_until_end_of_turn(
                state,
                catalog,
                *target,
                quantity,
                keywords.to_vec(),
                context(entry),
            ),
            _ => layers::add_quantity_until_end_of_turn_set(
                state,
                catalog,
                recipients,
                quantity,
                keywords.to_vec(),
                context(entry),
            ),
        },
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
    if !target_matches_condition(state, catalog, entry, target, condition)? {
        return Ok(false);
    }
    apply_eot_modifiers(state, catalog, entry, &[target], EotPayload::Fixed(modifier))
}

#[allow(dead_code)]
pub(super) fn modify_target_quantity(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: ObjectRef,
    quantity: &QuantityModifier,
    keywords: &[Keyword],
    condition: Option<&ObjectPredicate>,
) -> Result<bool, Error> {
    if !target_matches_condition(state, catalog, entry, target, condition)? {
        return Ok(false);
    }
    apply_eot_modifiers(
        state,
        catalog,
        entry,
        &[target],
        EotPayload::Quantity { quantity, keywords },
    )
}

#[allow(dead_code)]
pub(super) fn modify_source(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    modifier: &Modifier,
) -> Result<bool, Error> {
    let Some(source) = bindings::live_battlefield_source(state, entry) else {
        return Ok(false);
    };
    apply_eot_modifiers(state, catalog, entry, &[source], EotPayload::Fixed(modifier))
}

#[allow(dead_code)]
pub(super) fn modify_source_quantity(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    quantity: &QuantityModifier,
    keywords: &[Keyword],
) -> Result<bool, Error> {
    let Some(source) = bindings::live_battlefield_source(state, entry) else {
        return Ok(false);
    };
    apply_eot_modifiers(
        state,
        catalog,
        entry,
        &[source],
        EotPayload::Quantity { quantity, keywords },
    )
}

pub(super) fn modify_selection(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    predicate: &ObjectPredicate,
    modifier: &Modifier,
) -> Result<bool, Error> {
    let recipients = layers::select_battlefield(state, catalog, predicate, context(entry))?;
    apply_eot_modifiers(state, catalog, entry, &recipients, EotPayload::Fixed(modifier))
}

#[allow(dead_code)]
pub(super) fn modify_quantity_selection(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    predicate: &ObjectPredicate,
    quantity: &QuantityModifier,
    keywords: &[Keyword],
) -> Result<bool, Error> {
    let recipients = layers::select_battlefield(state, catalog, predicate, context(entry))?;
    apply_eot_modifiers(
        state,
        catalog,
        entry,
        &recipients,
        EotPayload::Quantity { quantity, keywords },
    )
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
        let slot = entry
            .object
            .targets
            .iter()
            .position(|candidate| {
                matches!(candidate, crate::game::wire::Target::Object { object } if *object == target)
            })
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
