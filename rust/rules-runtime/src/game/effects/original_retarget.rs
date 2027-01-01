//! CR 115.7 new-target choices preserve every other sealed declaration.
use super::{bindings, invalid_state, resolution_ability, target_bindings};
use crate::game::actions;
use crate::game::artifacts::Catalog;
use crate::game::scheduler::StackEntry;
use crate::game::state::State;
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

fn target_slot(index: usize) -> String {
    format!("new_target_{index}")
}

fn has_locked_relations(
    ability: &crate::game::artifacts::AbilityDefinition,
    original: &StackEntry,
) -> Result<bool, Error> {
    Ok(actions::bound_mode_parts_for_entry(ability, original)?
        .iter()
        .any(|part| {
            part.target_groups.iter().any(|group| {
                group.distinct_controllers
                    || group.same_owner
                    || group.same_player_group.is_some()
                    || group.shared_permanent_type_group.is_some()
                    || group.activation_opponent_comparison.is_some()
            })
        }))
}

pub(super) fn slots(
    state: &State,
    catalog: &Catalog,
    original: &StackEntry,
) -> Result<Vec<ChoiceSlot>, Error> {
    let ability = resolution_ability(catalog, original)?;
    if let Some(ability) = ability
        && has_locked_relations(ability, original)?
    {
        return Ok(Vec::new());
    }
    let requirements = target_bindings(catalog, ability, original)?;
    let context = bindings::target_context(original);
    let mut slots = Vec::new();
    for (index, (requirement, current)) in requirements
        .iter()
        .zip(&original.object.targets)
        .enumerate()
    {
        let options: Vec<_> =
            actions::legal_target_candidates(state, catalog, context, requirement)?
                .into_iter()
                .filter(|candidate| candidate != current)
                .map(|target| ChoiceValue::Target { target })
                .collect();
        if !options.is_empty() {
            slots.push(ChoiceSlot {
                id: target_slot(index),
                min: 0,
                max: 1,
                options,
            });
        }
    }
    Ok(slots)
}

pub(super) fn read_selection(
    state: &State,
    catalog: &Catalog,
    original: &StackEntry,
    selection: &Selection,
) -> Result<Vec<Target>, Error> {
    let available = slots(state, catalog, original)?;
    let mut targets = original.object.targets.clone();
    let mut seen = std::collections::BTreeSet::new();
    for input in &selection.choices {
        let Some((index, slot)) = (0..targets.len()).find_map(|index| {
            available
                .iter()
                .find(|slot| slot.id == input.slot && slot.id == target_slot(index))
                .map(|slot| (index, slot))
        }) else {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "New target slot was not offered",
            ));
        };
        if !seen.insert(index) {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "New target slot was repeated",
            ));
        }
        let [value @ ChoiceValue::Target { target }] = input.values.as_slice() else {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "New target slot requires a target",
            ));
        };
        if !slot.options.contains(value) {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "New target was outside the issued domain",
            ));
        }
        targets[index] = *target;
    }
    Ok(targets)
}

pub(crate) fn validate_replacements(
    state: &State,
    catalog: &Catalog,
    original: &StackEntry,
    targets: &[Target],
) -> Result<(), Error> {
    let ability = resolution_ability(catalog, original)?;
    let requirements = target_bindings(catalog, ability, original)?;
    if requirements.len() != targets.len() || targets.len() != original.object.targets.len() {
        return Err(invalid_state(
            "New targets must retain the declared occurrence count",
        ));
    }
    let context = bindings::target_context(original);
    for ((requirement, previous), target) in requirements
        .iter()
        .zip(&original.object.targets)
        .zip(targets)
    {
        if previous != target
            && !actions::target_is_legal(state, catalog, context, requirement, target)?
        {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Changed target is not legal for the original controller",
            ));
        }
    }
    let mut proposal = original.clone();
    proposal.object.targets = targets.to_vec();
    if let Some(ability) = ability {
        actions::validate_stack_declaration(catalog, &proposal, ability)?;
    }
    // Live group relations need their own reattachment of sealed controller
    // and owner information; do not accept a replacement that drops it.
    if let Some(ability) = ability
        && targets != original.object.targets
        && has_locked_relations(ability, original)?
    {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "New targets cannot rewrite the sealed owner/controller group relations",
        ));
    }
    Ok(())
}
