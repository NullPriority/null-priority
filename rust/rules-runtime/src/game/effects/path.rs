//! Traverse the compiled child path without interpreting an effect body twice.

use super::invalid_state;
use crate::game::artifacts::instruction_path::{
    EffectCondition, InstructionBranch, InstructionPath, MAX_CHILD_DEPTH,
};
use crate::game::artifacts::{Catalog, Operation};
use crate::game::scheduler::StackEntry;
use crate::game::state::{State, Zone};
use crate::game::wire::Error;

fn children(operation: &Operation, branch: InstructionBranch) -> Result<&[Operation], Error> {
    branch
        .body(operation)
        .ok_or_else(|| invalid_state("child path does not match the actual authored branch"))
}

pub(crate) fn operation_at<'a>(
    catalog: &'a Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<&'a Operation, Error> {
    let current = super::current_instruction(catalog, entry)?
        .ok_or_else(|| invalid_state("instruction path has no active root"))?;
    if path.root() != current.path.root() || path.children().len() > MAX_CHILD_DEPTH {
        return Err(invalid_state(
            "instruction path is outside the active stack cursor",
        ));
    }
    let mut operation = current.operation;
    for child in path.children() {
        if let Operation::Conditional {
            condition: EffectCondition::PaidKicker,
            ..
        } = operation
            && paid_kicker_branch(catalog, entry)? != child.branch
        {
            return Err(invalid_state(
                "restored branch contradicts its paid declaration",
            ));
        }
        operation = children(operation, child.branch)?
            .get(usize::from(child.slot))
            .ok_or_else(|| invalid_state("instruction path names an absent authored child"))?;
    }
    Ok(operation)
}

/// Condition selection runs only when the parent is first evaluated.
/// Pending child requests retain the selected path, never the predicate.
pub(super) fn select_branch(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    path: &InstructionPath,
) -> Result<Option<InstructionPath>, Error> {
    let branch = match operation {
        Operation::Sequence { .. } => InstructionBranch::Sequence,
        Operation::Conditional { condition, .. } => {
            conditional_branch(state, catalog, entry, *condition)?
        }
        _ => {
            return Err(invalid_state(
                "instruction does not select a mandatory child branch",
            ));
        }
    };
    enter_branch(operation, path, branch)
}

fn conditional_branch(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    condition: EffectCondition,
) -> Result<InstructionBranch, Error> {
    let EffectCondition::PriorZoneCardType {
        slot,
        origin,
        card_type,
    } = condition
    else {
        return paid_kicker_branch(catalog, entry);
    };
    let receipt = super::bindings::prior_zone_target_in(state, entry, usize::from(slot), origin)?;
    let public = matches!(
        receipt.destination,
        Zone::Battlefield | Zone::Graveyard | Zone::Exile | Zone::Command | Zone::Stack
    );
    let current = if public
        && state
            .object(receipt.arrival)
            .is_ok_and(|card| !card.face_down)
    {
        crate::game::layers::current_characteristics(state, catalog, receipt.arrival)?
    } else {
        None
    };
    let matches = match current {
        Some(facts) => facts.has_type(card_type),
        None => catalog
            .card(&receipt.before.definition)
            .ok_or_else(|| invalid_state("committed target has no actual prior card type"))?
            .has_type(card_type),
    };
    Ok(if matches {
        InstructionBranch::Then
    } else {
        InstructionBranch::Else
    })
}

pub(super) fn validate_held_conditions(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    active: &InstructionPath,
) -> Result<(), Error> {
    let mut parent = InstructionPath::flat(active.root())
        .ok_or_else(|| invalid_state("invalid held instruction root"))?;
    for step in active.children() {
        if let Operation::Conditional { condition, .. } = operation_at(catalog, entry, &parent)?
            && conditional_branch(state, catalog, entry, *condition)? != step.branch
        {
            return Err(invalid_state(
                "held branch contradicts its authenticated condition",
            ));
        }
        parent = parent
            .child(step.branch, usize::from(step.slot))
            .ok_or_else(|| invalid_state("invalid held child"))?;
    }
    Ok(())
}

fn paid_kicker_branch(catalog: &Catalog, entry: &StackEntry) -> Result<InstructionBranch, Error> {
    let (costs, declaration) = super::bindings::paid_spell_declaration(catalog, entry)?;
    if costs.kicker.is_none() {
        return Err(invalid_state(
            "conditional instruction lacks its authored kicker cost",
        ));
    }
    Ok(if declaration.kicker_paid {
        InstructionBranch::Then
    } else {
        InstructionBranch::Else
    })
}

/// Optional callers use this only after scheduler validates and consumes
/// the authorized Apply response. It cannot switch a running branch.
pub(super) fn enter_branch(
    operation: &Operation,
    path: &InstructionPath,
    branch: InstructionBranch,
) -> Result<Option<InstructionPath>, Error> {
    if children(operation, branch)?.is_empty() {
        return Ok(None);
    }
    path.child(branch, 0)
        .map(Some)
        .ok_or_else(|| invalid_state("authored child exceeds the admitted continuation depth"))
}

/// Advance only after the ordinary executor reports Applied or Skipped.
/// None means the whole root completed and scheduler may advance it once.
/// Sibling lookup stays in the chosen branch, including Then/Else.
pub(super) fn after_child_commit(
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<Option<InstructionPath>, Error> {
    operation_at(catalog, entry, path)?;
    let mut current = path.clone();
    while let Some(child) = current.children().last().copied() {
        let parent = current
            .parent()
            .ok_or_else(|| invalid_state("child path lost its parent"))?;
        let parent_operation = operation_at(catalog, entry, &parent)?;
        let next = usize::from(child.slot) + 1;
        if next < children(parent_operation, child.branch)?.len() {
            return parent
                .child(child.branch, next)
                .map(Some)
                .ok_or_else(|| invalid_state("next sibling exceeds the admitted path"));
        }
        current = parent;
    }
    Ok(None)
}
