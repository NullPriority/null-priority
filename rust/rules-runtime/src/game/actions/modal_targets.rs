//! Scoped choose-one target declarations over canonical compiled mode branches.

use super::targets::{announced_requirements, requirement_slots_in};
use super::{TargetContext, choice_values, target_is_legal};
use crate::game::artifacts::cost::ModeId;
use crate::game::artifacts::{AbilityDefinition, Catalog, ModeDefinition, TargetRequirement};
use crate::game::layers::CharacteristicRead;
use crate::game::state::State;
use crate::game::wire::{
    ChoiceInput, ChoiceSlot, ChoiceValue, Error, ErrorCode, Offer, Selection, Target,
};

pub(super) const MODE_SLOT: &str = "mode";

#[derive(Clone, Debug)]
pub(super) struct ModalAnnouncement {
    pub mode: ModeId,
    pub targets: Vec<Target>,
}

fn option(mode: ModeId) -> ChoiceValue {
    ChoiceValue::Option {
        id: format!("mode_{}", mode.0),
    }
}

pub fn mode_id(choice: &ChoiceValue) -> Option<ModeId> {
    let ChoiceValue::Option { id } = choice else {
        return None;
    };
    let value = ModeId(id.strip_prefix("mode_")?.parse().ok()?);
    (&option(value) == choice).then_some(value)
}

pub fn mode_target_index(slot: &str) -> Option<(ModeId, usize)> {
    let (mode, target) = slot.strip_prefix("mode_")?.split_once('_')?;
    let mode = ModeId(mode.parse().ok()?);
    let index = super::target_index(target)?;
    (scoped_slot(mode, target) == slot).then_some((mode, index))
}

pub fn offered_modal_branches<'a>(
    offer: &'a Offer,
    ability: &'a AbilityDefinition,
) -> impl Iterator<Item = &'a ModeDefinition> + 'a {
    let slot = offer.choices.iter().find(|slot| slot.id == MODE_SLOT);
    ability.modes.iter().filter(move |branch| {
        slot.is_some_and(|slot| {
            slot.options
                .iter()
                .any(|choice| mode_id(choice) == Some(branch.id))
        })
    })
}

fn scoped_slot(mode: ModeId, slot: &str) -> String {
    format!("mode_{}_{slot}", mode.0)
}

/// The first issued envelope includes each feasible branch independently.
/// Its conditional slots become required only for the declared branch.
pub(super) fn offer(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    branches: &[ModeDefinition],
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    let mut mode_options = Vec::new();
    let mut target_options = Vec::new();
    for branch in branches {
        let Some(slots) = requirement_slots_in(frame, context, &branch.targets)? else {
            continue;
        };
        mode_options.push(option(branch.id));
        for mut slot in slots {
            slot.id = scoped_slot(branch.id, &slot.id);
            slot.min = 0;
            target_options.push(slot);
        }
    }
    if mode_options.is_empty() {
        return Ok(None);
    }
    let mut slots = vec![ChoiceSlot {
        id: MODE_SLOT.into(),
        min: 1,
        max: 1,
        options: mode_options,
    }];
    slots.extend(target_options);
    Ok(Some(slots))
}

pub(super) fn selected_branch<'a>(
    branches: &'a [ModeDefinition],
    selection: &Selection,
) -> Result<Option<&'a ModeDefinition>, Error> {
    match choice_values(selection, MODE_SLOT) {
        [] => Ok(None),
        [selected] => branches
            .iter()
            .find(|branch| option(branch.id) == *selected)
            .map(Some)
            .ok_or_else(|| Error::new(ErrorCode::InvalidSelection, "Select an admitted mode")),
        _ => Err(Error::new(
            ErrorCode::InvalidSelection,
            "This action declares one exact mode",
        )),
    }
}

pub(super) fn next_targets(
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    branch: &ModeDefinition,
) -> Result<Vec<ChoiceSlot>, Error> {
    let slots = requirement_slots_in(
        &CharacteristicRead::new(state, catalog),
        context,
        &branch.targets,
    )?
    .ok_or_else(|| {
        Error::new(
            ErrorCode::IllegalAction,
            "The selected mode has no legal target assignment",
        )
    })?;
    Ok(slots
        .into_iter()
        .map(|mut slot| {
            slot.id = scoped_slot(branch.id, &slot.id);
            slot
        })
        .collect())
}

pub(super) fn extend_required(
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    modes: &[ModeDefinition],
    prefix: &Selection,
    required: &mut Vec<ChoiceSlot>,
) -> Result<bool, Error> {
    if modes.is_empty() {
        return Ok(true);
    }
    let Some(branch) = selected_branch(modes, prefix)? else {
        if prefix
            .choices
            .iter()
            .any(|input| input.slot.starts_with("mode_"))
        {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Declare the mode before its targets",
            ));
        }
        return Ok(false);
    };
    let branch_prefix = format!("mode_{}_", branch.id.0);
    if prefix
        .choices
        .iter()
        .any(|input| input.slot.starts_with("mode_") && !input.slot.starts_with(&branch_prefix))
    {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "Target choice belongs to another mode",
        ));
    }
    required.extend(
        next_targets(state, catalog, context, branch)?
            .into_iter()
            .filter(|slot| choice_values(prefix, &slot.id).len() < usize::from(slot.min)),
    );
    Ok(true)
}

pub(super) fn declare(
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    branches: &[ModeDefinition],
    selection: &Selection,
) -> Result<ModalAnnouncement, Error> {
    let branch = selected_branch(branches, selection)?.ok_or_else(|| {
        Error::new(
            ErrorCode::InvalidSelection,
            "A mode must be declared before its targets",
        )
    })?;
    let prefix = format!("mode_{}_", branch.id.0);
    let mut target_choices = Vec::new();
    for input in &selection.choices {
        if !input.slot.starts_with("mode_") {
            continue;
        }
        let slot = input.slot.strip_prefix(&prefix).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidSelection,
                "Target choice belongs to another mode",
            )
        })?;
        target_choices.push(ChoiceInput {
            slot: slot.into(),
            values: input.values.clone(),
        });
    }
    let targets = announced_requirements(
        state,
        catalog,
        context,
        &branch.targets,
        &Selection {
            choices: target_choices,
        },
    )?;
    Ok(ModalAnnouncement {
        mode: branch.id,
        targets,
    })
}

/// The immutable body selected at announcement. Never reconsider mode at
/// restore/resolution or infer it from the remaining legal targets.
pub(crate) struct BoundAbilityBody<'a> {
    pub targets: &'a [TargetRequirement],
    pub instructions: &'a [crate::game::artifacts::Operation],
    pub mode: Option<ModeId>,
}

pub(crate) fn bound_ability_body<'a>(
    ability: &'a AbilityDefinition,
    paid: Option<&super::PaidCostReceipt>,
) -> Result<BoundAbilityBody<'a>, Error> {
    let selected = paid.and_then(|receipt| receipt.declaration.mode);
    if ability.modes.is_empty() {
        if selected.is_some() {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Nonmodal ability carries a mode receipt",
            ));
        }
        return Ok(BoundAbilityBody {
            targets: &ability.targets,
            instructions: &ability.instructions,
            mode: None,
        });
    }
    let mode = selected
        .and_then(|id| ability.modes.iter().find(|branch| branch.id == id))
        .ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "Modal ability lacks its exact admitted mode receipt",
            )
        })?;
    Ok(BoundAbilityBody {
        targets: &mode.targets,
        instructions: &mode.instructions,
        mode: Some(mode.id),
    })
}

/// Preserve positional identity on resolution. Effects checks whether a
/// specific instruction needs a given subset, rather than flattening survivors.
pub(crate) fn surviving_targets(
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    requirements: &[TargetRequirement],
    announced: &[Target],
) -> Result<Vec<Option<Target>>, Error> {
    if requirements.len() != announced.len() {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "Target occurrence count differs from declaration",
        ));
    }
    requirements
        .iter()
        .zip(announced)
        .map(|(requirement, target)| {
            target_is_legal(state, catalog, context, requirement, target)
                .map(|legal| legal.then_some(*target))
        })
        .collect()
}
