//! Scoped mode selection and exact retained body ordering.

use std::collections::BTreeSet;

use super::grouped_targets::{self, GroupAnnouncement, GroupQuote};
use super::payment::{PaymentQuote, QuoteDomainUpdate, QuotedSlotDomain};
use super::targets::{announced_scoped_requirements, scoped_requirements_in};
use super::{TargetContext, choice_values, target_is_legal};
use crate::game::artifacts::action_targets::{DamageShare, DeclaredTargetGroup, TargetGroup};
use crate::game::artifacts::cost::{CostDeclaration, ModeId};
use crate::game::artifacts::{
    AbilityDefinition, Catalog, ModeDefinition, Operation, TargetRequirement,
};
use crate::game::events::Trigger;
use crate::game::layers::CharacteristicRead;
use crate::game::scheduler::StackEntry;
use crate::game::state::State;
use crate::game::wire::{
    ChoiceInput, ChoiceSlot, ChoiceValue, Error, ErrorCode, Offer, Selection, Target,
};

pub(super) const MODE_SLOT: &str = "mode";

pub(crate) struct DeclaredTriggerTargets {
    pub modes: Vec<ModeId>,
    pub targets: Vec<Target>,
    pub target_groups: Vec<DeclaredTargetGroup>,
}
pub(super) struct ModalAnnouncement {
    pub modes: Vec<ModeId>,
    pub targets: Vec<Target>,
    pub target_groups: Vec<DeclaredTargetGroup>,
    pub damage_shares: Vec<DamageShare>,
}

fn option(mode: ModeId) -> ChoiceValue {
    ChoiceValue::Option {
        id: format!("mode_{}", mode.0),
    }
}
fn scoped_slot(mode: ModeId, slot: &str) -> String {
    format!("mode_{}_{slot}", mode.0)
}

pub fn mode_id(choice: &ChoiceValue) -> Option<ModeId> {
    let ChoiceValue::Option { id } = choice else {
        return None;
    };
    let mode = ModeId(id.strip_prefix("mode_")?.parse().ok()?);
    (&option(mode) == choice).then_some(mode)
}

pub fn mode_target_index(slot: &str) -> Option<(ModeId, usize)> {
    let (mode, target) = mode_slot_parts(slot)?;
    Some((mode, super::target_index(target)?))
}

pub(super) fn mode_slot_parts(slot: &str) -> Option<(ModeId, &str)> {
    let (mode, target) = slot.strip_prefix("mode_")?.split_once('_')?;
    let mode = ModeId(mode.parse().ok()?);
    (scoped_slot(mode, target) == slot).then_some((mode, target))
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

fn count(ability: &AbilityDefinition) -> u16 {
    ability.mode_count.unwrap_or(1)
}

pub(super) fn offer(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    ability: &AbilityDefinition,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    offer_in(frame, context, None, ability)
}

fn branch_slots(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    trigger: Option<&Trigger>,
    branch: &ModeDefinition,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    if branch.target_groups.is_empty() {
        scoped_requirements_in(frame, context, trigger, &branch.targets)
    } else {
        grouped_targets::group_slots(frame, context, trigger, &branch.target_groups)
    }
}

fn offer_in(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    trigger: Option<&Trigger>,
    ability: &AbilityDefinition,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    let mut options = Vec::new();
    let mut dependent = Vec::new();
    for branch in &ability.modes {
        let Some(slots) = branch_slots(frame, context, trigger, branch)? else {
            continue;
        };
        options.push(option(branch.id));
        for mut slot in slots {
            slot.id = scoped_slot(branch.id, &slot.id);
            slot.min = 0;
            dependent.push(slot);
        }
    }
    let exact = count(ability);
    if exact == 0 || options.len() < usize::from(exact) {
        return Ok(None);
    }
    let mut slots = vec![ChoiceSlot {
        id: MODE_SLOT.into(),
        min: exact,
        max: exact,
        options,
    }];
    slots.extend(dependent);
    Ok(Some(slots))
}

fn selected<'a>(
    ability: &'a AbilityDefinition,
    selection: &Selection,
    complete: bool,
) -> Result<Vec<&'a ModeDefinition>, Error> {
    let mut selected = BTreeSet::new();
    for value in choice_values(selection, MODE_SLOT) {
        let mode = mode_id(value).ok_or_else(|| invalid("Expected an exact authored mode"))?;
        if !selected.insert(mode) {
            return Err(invalid("A mode was selected twice"));
        }
    }
    let ordered: Vec<_> = ability
        .modes
        .iter()
        .filter(|branch| selected.contains(&branch.id))
        .collect();
    let exact = if ability.modes.is_empty() {
        0
    } else {
        usize::from(count(ability))
    };
    if ordered.len() != selected.len()
        || ordered.len() > exact
        || complete && ordered.len() != exact
    {
        return Err(invalid(
            "Select the exact number of distinct authored modes",
        ));
    }
    for input in &selection.choices {
        if input.slot.starts_with("mode_")
            && mode_slot_parts(&input.slot).is_none_or(|(id, _)| !selected.contains(&id))
        {
            return Err(invalid("A dependent value belongs to an unselected mode"));
        }
    }
    Ok(ordered)
}

fn branch_selection(branch: ModeId, selection: &Selection) -> Selection {
    Selection {
        choices: selection
            .choices
            .iter()
            .filter_map(|input| {
                let (mode, slot) = mode_slot_parts(&input.slot)?;
                (mode == branch).then(|| ChoiceInput {
                    slot: slot.into(),
                    values: input.values.clone(),
                })
            })
            .collect(),
    }
}

fn quote_modes(
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    trigger: Option<&Trigger>,
    ability: &AbilityDefinition,
    prefix: &Selection,
) -> Result<GroupQuote, Error> {
    let selected = selected(ability, prefix, false)?;
    let frame = CharacteristicRead::new(state, catalog);
    let complete = selected.len() == usize::from(count(ability));
    let mut result = GroupQuote {
        next: Vec::new(),
        updates: Vec::new(),
        complete,
    };
    let envelope = offer_in(&frame, context, trigger, ability)?
        .ok_or_else(|| illegal("The authored modes no longer have enough eligible branches"))?;
    if !complete {
        result
            .next
            .extend(envelope.iter().filter(|slot| slot.id == MODE_SLOT).cloned());
    }
    for slot in envelope {
        if mode_slot_parts(&slot.id)
            .is_some_and(|(id, _)| !selected.iter().any(|branch| branch.id == id))
        {
            result.updates.push(QuoteDomainUpdate {
                slot: slot.id,
                domain: QuotedSlotDomain::Inactive,
            });
        }
    }
    for branch in selected {
        if branch.target_groups.is_empty() {
            let slots = branch_slots(&frame, context, trigger, branch)?
                .ok_or_else(|| illegal("Selected mode has no legal current target assignment"))?;
            for mut slot in slots {
                slot.id = scoped_slot(branch.id, &slot.id);
                result.updates.push(QuoteDomainUpdate {
                    slot: slot.id.clone(),
                    domain: QuotedSlotDomain::Constrained {
                        min: slot.min,
                        max: slot.max,
                        options: slot.options.clone(),
                    },
                });
                if choice_values(prefix, &slot.id).len() < usize::from(slot.min) {
                    result.complete = false;
                    result.next.push(slot);
                }
            }
        } else {
            let selection = branch_selection(branch.id, prefix);
            let grouped = grouped_targets::quote_groups(
                &frame,
                context,
                trigger,
                &branch.target_groups,
                &[],
                &selection,
            )?;
            result.complete &= grouped.complete;
            result.next.extend(grouped.next.into_iter().map(|mut slot| {
                slot.id = scoped_slot(branch.id, &slot.id);
                slot
            }));
            result
                .updates
                .extend(grouped.updates.into_iter().map(|mut slot| {
                    slot.slot = scoped_slot(branch.id, &slot.slot);
                    slot
                }));
        }
    }
    Ok(result)
}

pub(super) fn modal_quote(
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    ability: &AbilityDefinition,
    prefix: &Selection,
) -> Result<GroupQuote, Error> {
    if ability.modes.is_empty() {
        return Ok(GroupQuote {
            next: Vec::new(),
            updates: Vec::new(),
            complete: true,
        });
    }
    quote_modes(state, catalog, context, None, ability, prefix)
}

pub(super) fn extend_required(
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    ability: &AbilityDefinition,
    prefix: &Selection,
    required: &mut Vec<ChoiceSlot>,
) -> Result<bool, Error> {
    let quote = modal_quote(state, catalog, context, ability, prefix)?;
    let ready = !quote.next.iter().any(|slot| slot.id == MODE_SLOT);
    required.extend(quote.next);
    Ok(ready)
}

pub(super) fn declare(
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    ability: &AbilityDefinition,
    selection: &Selection,
) -> Result<ModalAnnouncement, Error> {
    declare_in(state, catalog, context, None, ability, selection)
}

fn declare_in(
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    trigger: Option<&Trigger>,
    ability: &AbilityDefinition,
    selection: &Selection,
) -> Result<ModalAnnouncement, Error> {
    let branches = selected(ability, selection, true)?;
    let mut result = ModalAnnouncement {
        modes: Vec::new(),
        targets: Vec::new(),
        target_groups: Vec::new(),
        damage_shares: Vec::new(),
    };
    let frame = CharacteristicRead::new(state, catalog);
    for branch in branches {
        let selection = branch_selection(branch.id, selection);
        result.modes.push(branch.id);
        if branch.target_groups.is_empty() {
            result.targets.extend(announced_scoped_requirements(
                state,
                catalog,
                context,
                trigger,
                &branch.targets,
                &selection,
            )?);
        } else {
            let GroupAnnouncement {
                targets,
                groups,
                shares,
            } = grouped_targets::announce_groups(
                &frame,
                context,
                trigger,
                &branch.target_groups,
                &[],
                &selection,
            )?;
            result.targets.extend(targets);
            result.target_groups.extend(groups);
            result.damage_shares.extend(shares);
        }
    }
    Ok(result)
}

pub(super) fn record_modes(
    declaration: &mut CostDeclaration,
    ability: &AbilityDefinition,
    modes: Vec<ModeId>,
) {
    if ability.mode_count.is_none() {
        declaration.mode = modes.first().copied();
    } else {
        declaration.declared_modes = modes;
    }
}

fn trigger_context(trigger: &Trigger) -> TargetContext {
    TargetContext {
        actor: trigger.controller,
        source: trigger.source,
        source_stack: None,
    }
}

pub(crate) fn trigger_declaration_slots(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    ability: &AbilityDefinition,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    let context = trigger_context(trigger);
    let frame = CharacteristicRead::new(state, catalog);
    if !ability.modes.is_empty() {
        return offer_in(&frame, context, Some(trigger), ability);
    }
    if !ability.target_groups.is_empty() {
        return grouped_targets::group_slots(
            &frame,
            context,
            Some(trigger),
            &ability.target_groups,
        );
    }
    scoped_requirements_in(&frame, context, Some(trigger), &ability.targets)
}

pub(crate) fn quote_trigger_targets(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    ability: &AbilityDefinition,
    prefix: &Selection,
) -> Result<PaymentQuote, Error> {
    let context = trigger_context(trigger);
    let quote = if !ability.modes.is_empty() {
        quote_modes(state, catalog, context, Some(trigger), ability, prefix)?
    } else if !ability.target_groups.is_empty() {
        grouped_targets::quote_groups(
            &CharacteristicRead::new(state, catalog),
            context,
            Some(trigger),
            &ability.target_groups,
            &[],
            prefix,
        )?
    } else {
        let next = trigger_declaration_slots(state, catalog, trigger, ability)?
            .ok_or_else(|| illegal("The trigger lost its legal target domain"))?
            .into_iter()
            .filter(|slot| choice_values(prefix, &slot.id).len() < usize::from(slot.min))
            .collect::<Vec<_>>();
        GroupQuote {
            complete: next.is_empty(),
            next,
            updates: Vec::new(),
        }
    };
    Ok(PaymentQuote {
        next: quote.next,
        can_finish: quote.complete,
        updates: quote.updates,
        price: None,
    })
}

pub(crate) fn announced_trigger_declaration(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    ability: &AbilityDefinition,
    selection: &Selection,
) -> Result<DeclaredTriggerTargets, Error> {
    let context = trigger_context(trigger);
    if !ability.modes.is_empty() {
        let result = declare_in(state, catalog, context, Some(trigger), ability, selection)?;
        if !result.damage_shares.is_empty() {
            return Err(invalid(
                "This trigger cannot declare a cast damage division",
            ));
        }
        return Ok(DeclaredTriggerTargets {
            modes: result.modes,
            targets: result.targets,
            target_groups: result.target_groups,
        });
    }
    if !ability.target_groups.is_empty() {
        let result = grouped_targets::announce_groups(
            &CharacteristicRead::new(state, catalog),
            context,
            Some(trigger),
            &ability.target_groups,
            &[],
            selection,
        )?;
        if !result.shares.is_empty() {
            return Err(invalid(
                "This trigger cannot declare a cast damage division",
            ));
        }
        return Ok(DeclaredTriggerTargets {
            modes: Vec::new(),
            targets: result.targets,
            target_groups: result.groups,
        });
    }
    Ok(DeclaredTriggerTargets {
        modes: Vec::new(),
        target_groups: Vec::new(),
        targets: announced_scoped_requirements(
            state,
            catalog,
            context,
            Some(trigger),
            &ability.targets,
            selection,
        )?,
    })
}

/// Immutable portions of the exact announced body in printed mode order.
pub(crate) struct BoundAbilityBody<'a> {
    pub targets: &'a [TargetRequirement],
    pub target_groups: &'a [TargetGroup],
    pub instructions: &'a [Operation],
    pub mode: Option<ModeId>,
}

pub(crate) fn bound_mode_parts<'a>(
    ability: &'a AbilityDefinition,
    modes: &[ModeId],
) -> Result<Vec<BoundAbilityBody<'a>>, Error> {
    if ability.modes.is_empty() && modes.is_empty() {
        return Ok(vec![BoundAbilityBody {
            targets: &ability.targets,
            target_groups: &ability.target_groups,
            instructions: &ability.instructions,
            mode: None,
        }]);
    }
    if ability.modes.is_empty() || modes.len() != usize::from(count(ability)) {
        return Err(saved(
            "Saved modal declaration changed the exact mode count",
        ));
    }
    let selected: Vec<_> = ability
        .modes
        .iter()
        .filter(|branch| modes.contains(&branch.id))
        .collect();
    if !selected
        .iter()
        .map(|branch| branch.id)
        .eq(modes.iter().copied())
    {
        return Err(saved(
            "Saved mode choices changed the distinct printed order",
        ));
    }
    Ok(selected
        .into_iter()
        .map(|branch| BoundAbilityBody {
            targets: &branch.targets,
            target_groups: &branch.target_groups,
            instructions: &branch.instructions,
            mode: Some(branch.id),
        })
        .collect())
}

pub(crate) fn bound_ability_body<'a>(
    ability: &'a AbilityDefinition,
    paid: Option<&super::PaidCostReceipt>,
) -> Result<BoundAbilityBody<'a>, Error> {
    let mut parts =
        bound_mode_parts(ability, paid.map_or(&[], |paid| paid.declaration.modes()))?.into_iter();
    let body = parts
        .next()
        .ok_or_else(|| saved("Missing announced body"))?;
    if parts.next().is_some() {
        return Err(saved(
            "Multiple announced modes require the ordered body cursor",
        ));
    }
    Ok(body)
}

pub(crate) fn stack_mode_ids(entry: &StackEntry) -> &[ModeId] {
    entry
        .paid_cost
        .as_ref()
        .map_or(&entry.triggered_modes, |receipt| {
            receipt.declaration.modes()
        })
}

pub(crate) fn validate_stack_declaration(
    entry: &StackEntry,
    ability: &AbilityDefinition,
) -> Result<(), Error> {
    let parts = bound_mode_parts(ability, stack_mode_ids(entry))?;
    let (groups, shares, addons) = entry.paid_cost.as_ref().map_or(
        (entry.triggered_target_groups.as_slice(), &[][..], &[][..]),
        |paid| {
            (
                paid.declaration.target_groups.as_slice(),
                paid.declaration.damage_shares.as_slice(),
                paid.declaration.addons.as_slice(),
            )
        },
    );
    let mut target_cursor = 0usize;
    let mut group_cursor = 0usize;
    let mut share_cursor = 0usize;
    for body in parts {
        if body.target_groups.is_empty() {
            target_cursor += body.targets.len();
            continue;
        }
        let group_end = group_cursor + body.target_groups.len();
        let declared = groups
            .get(group_cursor..group_end)
            .ok_or_else(|| saved("Saved target group count changed"))?;
        let target_end = target_cursor
            + declared
                .iter()
                .map(|group| usize::from(group.count))
                .sum::<usize>();
        let targets = entry
            .object
            .targets
            .get(target_cursor..target_end)
            .ok_or_else(|| saved("Saved target range changed"))?;
        let share_end = share_cursor
            + body
                .target_groups
                .iter()
                .zip(declared)
                .filter(|(group, _)| group.division.is_some())
                .map(|(_, decl)| usize::from(decl.count))
                .sum::<usize>();
        let selected = shares
            .get(share_cursor..share_end)
            .ok_or_else(|| saved("Saved damage allocation range changed"))?;
        grouped_targets::validate_locked_groups(
            body.target_groups,
            declared,
            targets,
            addons,
            selected,
        )
        .map_err(|error| saved(error.to_string()))?;
        target_cursor = target_end;
        group_cursor = group_end;
        share_cursor = share_end;
    }
    if target_cursor != entry.object.targets.len()
        || group_cursor != groups.len()
        || share_cursor != shares.len()
    {
        return Err(saved(
            "Saved activation includes unbound targets, groups or shares",
        ));
    }
    Ok(())
}

pub(crate) fn surviving_targets(
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    requirements: &[TargetRequirement],
    announced: &[Target],
) -> Result<Vec<Option<Target>>, Error> {
    if requirements.len() != announced.len() {
        return Err(saved("Target occurrence count differs from declaration"));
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

fn invalid(detail: impl Into<String>) -> Error {
    Error::new(ErrorCode::InvalidSelection, detail)
}
fn illegal(detail: impl Into<String>) -> Error {
    Error::new(ErrorCode::IllegalAction, detail)
}
fn saved(detail: impl Into<String>) -> Error {
    Error::new(ErrorCode::InvalidState, detail)
}
