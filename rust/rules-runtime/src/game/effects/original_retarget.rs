//! CR 115.7 new-target choices preserve every other sealed declaration.
use super::{bindings, invalid_state, resolution_ability, target_bindings};
use crate::game::actions;
use crate::game::artifacts::{Catalog, action_targets::DeclaredTargetGroup};
use crate::game::scheduler::StackEntry;
use crate::game::state::State;
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

fn target_slot(index: usize) -> String {
    format!("new_target_{index}")
}

fn announced_x(state: &State, catalog: &Catalog, original: &StackEntry) -> Option<u32> {
    original.paid_cost.as_ref().and_then(|paid| paid.declaration.announced_x)
        .or_else(|| crate::game::scheduler::copied_choices::announced_x(catalog, state, original))
}

pub(super) fn slots(
    state: &State,
    catalog: &Catalog,
    original: &StackEntry,
) -> Result<Vec<ChoiceSlot>, Error> {
    let ability = resolution_ability(catalog, original)?;
    let requirements = target_bindings(catalog, ability, original)?;
    let context = bindings::target_context(original);
    let mut slots = Vec::new();
    for (index, (requirement, current)) in requirements
        .iter()
        .zip(&original.object.targets)
        .enumerate()
    {
        let bound;
        let requirement = if requirement.uses_announced_x_bound() {
            let Some(x) = announced_x(state, catalog, original) else { continue };
            bound = actions::bind_copy_announced_target(requirement, x);
            &bound
        } else { *requirement };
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
) -> Result<Vec<DeclaredTargetGroup>, Error> {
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
    let mut groups = bindings::effective_target_groups(state, original)?.to_vec();
    if let Some(ability) = ability {
        let parts = actions::bound_mode_parts_for_entry(ability, original)?;
        let mut offset = 0;
        let mut group_offset = 0;
        for part in parts {
            offset += part.targets.len();
            let group_end = group_offset + part.target_groups.len();
            let declarations = groups.get_mut(group_offset..group_end)
                .ok_or_else(|| invalid_state("Target rewrite lost the original group span"))?;
            let end = offset + declarations.iter().map(|row| usize::from(row.count)).sum::<usize>();
            let before = original.object.targets.get(offset..end)
                .ok_or_else(|| invalid_state("Target rewrite lost its original subjects"))?;
            let after = targets.get(offset..end)
                .ok_or_else(|| invalid_state("Target rewrite lost its new subjects"))?;
            actions::rebind_copy_groups(state, catalog, original.object.controller,
                part.target_groups, declarations, before, after)?;
            offset = end;
            group_offset = group_end;
        }
        let mut proposal = original.clone();
        proposal.object.targets = targets.to_vec();
        if let Some(paid) = proposal.paid_cost.as_mut() {
            paid.declaration.target_groups.clone_from(&groups);
        } else {
            proposal.triggered_target_groups.clone_from(&groups);
        }
        actions::validate_stack_declaration_with_x(catalog, &proposal, ability,
            announced_x(state, catalog, original))
            .map_err(|error| Error::new(ErrorCode::InvalidSelection, error.to_string()))?;
    }
    Ok(groups)
}
