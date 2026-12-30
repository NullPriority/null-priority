//! Scoped mode selection and exact retained body ordering.

use std::collections::BTreeSet;

use super::grouped_targets::{self, GroupAnnouncement, GroupQuote, parse_canonical_u16};
use super::payment::{PaymentQuote, QuoteDomainUpdate, invalid_selection};
use super::targets::{announced_scoped_requirements, scoped_requirements_in, target_slots_in};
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
    Some(ModeId(parse_canonical_u16(id.strip_prefix("mode_")?)?))
}

pub fn mode_target_index(slot: &str) -> Option<(ModeId, usize)> {
    let (mode, target) = mode_slot_parts(slot)?;
    Some((mode, super::target_index(target)?))
}

pub(super) fn mode_slot_parts(slot: &str) -> Option<(ModeId, &str)> {
    let (mode, target) = slot.strip_prefix("mode_")?.split_once('_')?;
    Some((ModeId(parse_canonical_u16(mode)?), target))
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

/// Inclusive mode-count range ready for `S11` (`min_modes` / `max_modes`)
/// alongside the existing exact `mode_count: Option<u16>` field.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) struct ModeBounds {
    pub min: u16,
    pub max: u16,
}

pub(super) fn mode_bounds(ability: &AbilityDefinition) -> ModeBounds {
    let exact = count(ability);
    ModeBounds {
        min: exact,
        max: exact,
    }
}

/// Complete modal selection rule covering variable `min_modes..=max_modes`,
/// CR 700.2d repeatable modes, CR 702.42 entwine, and CR 702.172 spree.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) struct ModeRule {
    pub bounds: ModeBounds,
    pub allow_repeat: bool,
    pub require_all: bool,
}

impl ModeRule {
    pub(super) fn from_ability(ability: &AbilityDefinition) -> Self {
        Self {
            bounds: mode_bounds(ability),
            allow_repeat: false,
            require_all: false,
        }
    }

    #[allow(dead_code)]
    pub(super) fn variable(min: u16, max: u16, allow_repeat: bool) -> Self {
        Self {
            bounds: ModeBounds { min, max },
            allow_repeat,
            require_all: false,
        }
    }

    #[allow(dead_code)]
    pub(super) fn entwine(base: ModeBounds, entwine_paid: bool, available: usize) -> Self {
        let all = u16::try_from(available).unwrap_or(u16::MAX);
        Self {
            bounds: if entwine_paid {
                ModeBounds { min: all, max: all }
            } else {
                base
            },
            allow_repeat: false,
            require_all: entwine_paid,
        }
    }

    #[allow(dead_code)]
    pub(super) fn spree(max: u16, allow_repeat: bool) -> Self {
        Self {
            bounds: ModeBounds { min: 1, max },
            allow_repeat,
            require_all: false,
        }
    }
}

pub(super) fn validate_mode_bounds(
    bounds: ModeBounds,
    available: usize,
    selected: usize,
    complete: bool,
) -> Result<(), Error> {
    if bounds.max == 0 || bounds.min > bounds.max || usize::from(bounds.max) > available {
        return Err(invalid("Authored mode count is outside the available modes"));
    }
    if selected > usize::from(bounds.max) || (complete && selected < usize::from(bounds.min)) {
        return Err(invalid(
            "Select the required number of distinct authored modes",
        ));
    }
    Ok(())
}

pub(super) fn validate_mode_bounds_for_rule(
    rule: ModeRule,
    available: usize,
    selected: usize,
    complete: bool,
) -> Result<(), Error> {
    if rule.bounds.max == 0
        || rule.bounds.min > rule.bounds.max
        || available == 0
        || (!rule.allow_repeat && usize::from(rule.bounds.max) > available)
        || (rule.require_all
            && (usize::from(rule.bounds.min) != available
                || usize::from(rule.bounds.max) != available))
    {
        return Err(invalid("Authored mode count is outside the available modes"));
    }
    if selected > usize::from(rule.bounds.max)
        || (complete && selected < usize::from(rule.bounds.min))
    {
        return Err(invalid(if rule.allow_repeat {
            "Select the required number of authored modes"
        } else {
            "Select the required number of distinct authored modes"
        }));
    }
    Ok(())
}

/// Shared offer dispatch for both spell casts and stack activations so both
/// honor `target_groups`, `modes`, and plain `targets` uniformly.
pub(super) fn offer_ability_targets(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    ability: &AbilityDefinition,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    if !ability.target_groups.is_empty() {
        grouped_targets::group_slots(frame, context, None, &ability.target_groups)
    } else if ability.modes.is_empty() {
        target_slots_in(frame, context, ability)
    } else {
        offer(frame, context, ability)
    }
}

/// Shared declaration dispatch for both spell casts and stack activations.
pub(super) fn declare_ability_targets(
    state: &State,
    catalog: &Catalog,
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    ability: &AbilityDefinition,
    addons: &[crate::game::artifacts::cost::DeclaredAddon],
    selection: &Selection,
) -> Result<(Vec<ModeId>, Vec<Target>, Option<GroupAnnouncement>), Error> {
    if !ability.target_groups.is_empty() {
        let group = grouped_targets::announce_groups(
            frame,
            context,
            None,
            &ability.target_groups,
            addons,
            selection,
        )?;
        let targets = group.targets.clone();
        Ok((Vec::new(), targets, Some(group)))
    } else if ability.modes.is_empty() {
        let targets = super::announced_targets(state, catalog, context, ability, selection)?;
        Ok((Vec::new(), targets, None))
    } else {
        let chosen = declare(state, catalog, context, ability, selection)?;
        Ok((chosen.modes, chosen.targets, None))
    }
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

fn check_unique_authored_modes(ability: &AbilityDefinition) -> Result<(), Error> {
    let mut seen = BTreeSet::new();
    for branch in &ability.modes {
        if !seen.insert(branch.id) {
            return Err(saved("Ability contains duplicate authored mode IDs"));
        }
    }
    Ok(())
}

fn offer_in(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    trigger: Option<&Trigger>,
    ability: &AbilityDefinition,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    offer_in_with_rule(
        frame,
        context,
        trigger,
        ability,
        ModeRule::from_ability(ability),
    )
}

#[allow(dead_code)]
fn offer_in_with_rule(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    trigger: Option<&Trigger>,
    ability: &AbilityDefinition,
    rule: ModeRule,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    check_unique_authored_modes(ability)?;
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
    let bounds = rule.bounds;
    if bounds.max == 0
        || bounds.min > bounds.max
        || options.is_empty()
        || (!rule.allow_repeat && options.len() < usize::from(bounds.min))
        || (rule.require_all && options.len() != ability.modes.len())
    {
        return Ok(None);
    }
    let max = if rule.allow_repeat {
        bounds.max
    } else {
        bounds
            .max
            .min(u16::try_from(options.len()).unwrap_or(u16::MAX))
    };
    let mut slots = vec![ChoiceSlot {
        id: MODE_SLOT.into(),
        min: bounds.min,
        max,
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
    select_modes_with_rule(ability, selection, ModeRule::from_ability(ability), complete)
}

fn select_modes_with_rule<'a>(
    ability: &'a AbilityDefinition,
    selection: &Selection,
    rule: ModeRule,
    complete: bool,
) -> Result<Vec<&'a ModeDefinition>, Error> {
    check_unique_authored_modes(ability)?;
    if !ability.modes.is_empty() {
        validate_mode_bounds_for_rule(rule, ability.modes.len(), 0, false)?;
    }
    let mut selected_set = BTreeSet::new();
    let mut chosen_order = Vec::new();
    for value in choice_values(selection, MODE_SLOT) {
        let mode = mode_id(value).ok_or_else(|| invalid("Expected an exact authored mode"))?;
        if !selected_set.insert(mode) && !rule.allow_repeat {
            return Err(invalid("A mode was selected twice"));
        }
        let Some(branch) = ability.modes.iter().find(|branch| branch.id == mode) else {
            return Err(invalid("Selected mode does not belong to this ability"));
        };
        chosen_order.push(branch);
    }
    let ordered: Vec<_> = if rule.allow_repeat {
        chosen_order
    } else {
        ability
            .modes
            .iter()
            .filter(|branch| selected_set.contains(&branch.id))
            .collect()
    };
    if !ability.modes.is_empty() {
        validate_mode_bounds_for_rule(rule, ability.modes.len(), ordered.len(), complete)?;
    } else if !ordered.is_empty() {
        return Err(invalid("Non-modal ability cannot accept mode selections"));
    }
    for input in &selection.choices {
        if input.slot.starts_with("mode_")
            && mode_slot_parts(&input.slot).is_none_or(|(id, _)| !selected_set.contains(&id))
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
    quote_modes_with_rule(
        state,
        catalog,
        context,
        trigger,
        ability,
        ModeRule::from_ability(ability),
        prefix,
    )
}

#[allow(dead_code)]
fn quote_modes_with_rule(
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    trigger: Option<&Trigger>,
    ability: &AbilityDefinition,
    rule: ModeRule,
    prefix: &Selection,
) -> Result<GroupQuote, Error> {
    let selected = select_modes_with_rule(ability, prefix, rule, false)?;
    let frame = CharacteristicRead::new(state, catalog);
    let bounds = rule.bounds;
    let complete =
        selected.len() >= usize::from(bounds.min) && selected.len() <= usize::from(bounds.max);
    let mut result = GroupQuote {
        next: Vec::new(),
        updates: Vec::new(),
        complete,
    };
    let envelope = offer_in_with_rule(&frame, context, trigger, ability, rule)?
        .ok_or_else(|| illegal("The authored modes no longer have enough eligible branches"))?;
    if selected.len() < usize::from(bounds.min) {
        result
            .next
            .extend(envelope.iter().filter(|slot| slot.id == MODE_SLOT).cloned());
    }
    if bounds.min != bounds.max || selected.len() < usize::from(bounds.min) {
        if let Some(mode_slot) = envelope.iter().find(|slot| slot.id == MODE_SLOT) {
            result
                .updates
                .push(QuoteDomainUpdate::constrained(mode_slot));
        }
    }
    for slot in envelope {
        if mode_slot_parts(&slot.id)
            .is_some_and(|(id, _)| !selected.iter().any(|branch| branch.id == id))
        {
            result.updates.push(QuoteDomainUpdate::inactive(slot.id));
        }
    }
    let mut quoted_branches = BTreeSet::new();
    for branch in selected {
        if !quoted_branches.insert(branch.id) {
            continue;
        }
        if branch.target_groups.is_empty() {
            let slots = branch_slots(&frame, context, trigger, branch)?
                .ok_or_else(|| illegal("Selected mode has no legal current target assignment"))?;
            for mut slot in slots {
                slot.id = scoped_slot(branch.id, &slot.id);
                result.updates.push(QuoteDomainUpdate::constrained(&slot));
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
    declare_in_with_rule(
        state,
        catalog,
        context,
        trigger,
        ability,
        ModeRule::from_ability(ability),
        selection,
    )
}

#[allow(dead_code)]
fn declare_in_with_rule(
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    trigger: Option<&Trigger>,
    ability: &AbilityDefinition,
    rule: ModeRule,
    selection: &Selection,
) -> Result<ModalAnnouncement, Error> {
    let branches = select_modes_with_rule(ability, selection, rule, true)?;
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
    debug_assert!(ability.mode_count.is_some() || modes.len() <= 1);
    if ability.mode_count.is_none() && modes.len() <= 1 {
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
    bound_mode_parts_with_rule(ability, modes, ModeRule::from_ability(ability))
}

pub(super) fn bound_mode_parts_with_rule<'a>(
    ability: &'a AbilityDefinition,
    modes: &[ModeId],
    rule: ModeRule,
) -> Result<Vec<BoundAbilityBody<'a>>, Error> {
    if ability.modes.is_empty() {
        if ability.mode_count.is_some() || !modes.is_empty() {
            return Err(saved(
                "Saved modal declaration changed the exact mode count",
            ));
        }
        return Ok(vec![BoundAbilityBody {
            targets: &ability.targets,
            target_groups: &ability.target_groups,
            instructions: &ability.instructions,
            mode: None,
        }]);
    }
    check_unique_authored_modes(ability)?;
    validate_mode_bounds_for_rule(rule, ability.modes.len(), modes.len(), true)
        .map_err(|_| saved("Saved modal declaration changed the exact mode count"))?;
    let selected: Vec<_> = if rule.allow_repeat {
        modes
            .iter()
            .map(|mode| {
                ability
                    .modes
                    .iter()
                    .find(|branch| branch.id == *mode)
                    .ok_or_else(|| saved("Saved mode choice is outside the authored modes"))
            })
            .collect::<Result<Vec<_>, Error>>()?
    } else {
        let mut seen = BTreeSet::new();
        for mode in modes {
            if !seen.insert(*mode) {
                return Err(saved("Saved mode choices contain a duplicate mode"));
            }
            if !ability.modes.iter().any(|branch| branch.id == *mode) {
                return Err(saved("Saved mode choice is outside the authored modes"));
            }
        }
        let ordered: Vec<_> = ability
            .modes
            .iter()
            .filter(|branch| seen.contains(&branch.id))
            .collect();
        if !ordered
            .iter()
            .map(|branch| branch.id)
            .eq(modes.iter().copied())
        {
            return Err(saved(
                "Saved mode choices changed the distinct printed order",
            ));
        }
        ordered
    };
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
    if !entry.triggered_modes.is_empty() {
        &entry.triggered_modes
    } else {
        entry
            .paid_cost
            .as_ref()
            .map_or(&[], |receipt| receipt.declaration.modes())
    }
}

pub(crate) fn validate_stack_declaration(
    entry: &StackEntry,
    ability: &AbilityDefinition,
) -> Result<(), Error> {
    if !entry.triggered_modes.is_empty()
        && entry
            .paid_cost
            .as_ref()
            .is_some_and(|paid| !paid.declaration.modes().is_empty())
    {
        return Err(saved(
            "Stack entry carries both triggered and paid modal choices",
        ));
    }
    if !entry.triggered_target_groups.is_empty()
        && entry
            .paid_cost
            .as_ref()
            .is_some_and(|paid| !paid.declaration.target_groups.is_empty())
    {
        return Err(saved(
            "Stack entry carries both triggered and paid target groups",
        ));
    }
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
            target_cursor = target_cursor
                .checked_add(body.targets.len())
                .ok_or_else(|| saved("Saved target cursor overflow"))?;
            continue;
        }
        let group_end = group_cursor
            .checked_add(body.target_groups.len())
            .ok_or_else(|| saved("Saved target group cursor overflow"))?;
        let declared = groups
            .get(group_cursor..group_end)
            .ok_or_else(|| saved("Saved target group count changed"))?;
        let target_delta = declared
            .iter()
            .try_fold(0usize, |sum, group| sum.checked_add(usize::from(group.count)))
            .ok_or_else(|| saved("Saved target count overflow"))?;
        let target_end = target_cursor
            .checked_add(target_delta)
            .ok_or_else(|| saved("Saved target cursor overflow"))?;
        let targets = entry
            .object
            .targets
            .get(target_cursor..target_end)
            .ok_or_else(|| saved("Saved target range changed"))?;
        let share_delta = body
            .target_groups
            .iter()
            .zip(declared)
            .filter(|(group, _)| group.division.is_some() || group.division_spec.is_some())
            .try_fold(0usize, |sum, (_, decl)| sum.checked_add(usize::from(decl.count)))
            .ok_or_else(|| saved("Saved damage allocation count overflow"))?;
        let share_end = share_cursor
            .checked_add(share_delta)
            .ok_or_else(|| saved("Saved damage allocation cursor overflow"))?;
        let selected = shares
            .get(share_cursor..share_end)
            .ok_or_else(|| saved("Saved damage allocation range changed"))?;
        let announced_x = entry
            .paid_cost
            .as_ref()
            .and_then(|paid| paid.declaration.announced_x);
        grouped_targets::validate_locked_groups_with_x(
            body.target_groups,
            declared,
            targets,
            addons,
            selected,
            announced_x,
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
    invalid_selection(detail)
}
fn illegal(detail: impl Into<String>) -> Error {
    Error::new(ErrorCode::IllegalAction, detail)
}
fn saved(detail: impl Into<String>) -> Error {
    Error::new(ErrorCode::InvalidState, detail)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::AbilityKind;

    fn modal_ability(mode_count: Option<u16>, mode_ids: &[u16]) -> AbilityDefinition {
        AbilityDefinition {
            id: "test:modal".into(),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: mode_ids
                .iter()
                .map(|&id| ModeDefinition {
                    id: ModeId(id),
                    targets: Vec::new(),
                    instructions: vec![Operation::Draw {
                        amount: u32::from(id) + 1,
                    }],
                    target_groups: Vec::new(),
                })
                .collect(),
            mode_count,
            target_groups: Vec::new(),
        }
    }

    fn mode_selection(ids: &[u16]) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: MODE_SLOT.into(),
                values: ids.iter().map(|&id| option(ModeId(id))).collect(),
            }],
        }
    }

    #[test]
    fn bound_mode_parts_enforces_cardinality_uniqueness_range_and_order() {
        let ability = modal_ability(Some(2), &[0, 1, 2, 3]);
        let parts = bound_mode_parts(&ability, &[ModeId(0), ModeId(3)]).unwrap();
        assert_eq!(parts.len(), 2);
        assert_eq!(parts[0].mode, Some(ModeId(0)));
        assert_eq!(parts[1].mode, Some(ModeId(3)));

        assert!(bound_mode_parts(&ability, &[ModeId(0)]).is_err());
        assert!(bound_mode_parts(&ability, &[ModeId(0), ModeId(1), ModeId(2)]).is_err());
        assert!(bound_mode_parts(&ability, &[ModeId(1), ModeId(1)]).is_err());
        assert!(bound_mode_parts(&ability, &[ModeId(1), ModeId(9)]).is_err());
        assert!(bound_mode_parts(&ability, &[ModeId(3), ModeId(0)]).is_err());

        let bad_zero = modal_ability(Some(0), &[0, 1]);
        assert!(bound_mode_parts(&bad_zero, &[]).is_err());

        let bad_high = modal_ability(Some(3), &[0, 1]);
        assert!(bound_mode_parts(&bad_high, &[ModeId(0), ModeId(1)]).is_err());

        let bad_dup = modal_ability(Some(1), &[0, 0]);
        assert!(bound_mode_parts(&bad_dup, &[ModeId(0)]).is_err());

        let bad_non_modal = modal_ability(Some(1), &[]);
        assert!(bound_mode_parts(&bad_non_modal, &[]).is_err());
    }

    #[test]
    fn selected_rejects_duplicate_out_of_range_and_unselected_dependent_slots() {
        let ability = modal_ability(Some(2), &[0, 1, 2, 3]);
        let ok = selected(&ability, &mode_selection(&[2, 0]), true).unwrap();
        assert_eq!(
            ok.iter().map(|branch| branch.id).collect::<Vec<_>>(),
            vec![ModeId(0), ModeId(2)]
        );
        assert!(selected(&ability, &mode_selection(&[1, 1]), false).is_err());
        assert!(selected(&ability, &mode_selection(&[4]), false).is_err());
        assert!(selected(&ability, &mode_selection(&[0]), true).is_err());

        // Variable min/max mode range helper checks.
        let variable = ModeBounds { min: 1, max: 3 };
        assert!(validate_mode_bounds(variable, 4, 0, false).is_ok());
        assert!(validate_mode_bounds(variable, 4, 0, true).is_err());
        assert!(validate_mode_bounds(variable, 4, 2, true).is_ok());
        assert!(validate_mode_bounds(variable, 4, 4, true).is_err());
        assert!(validate_mode_bounds(ModeBounds { min: 3, max: 2 }, 4, 2, true).is_err());
        assert!(validate_mode_bounds(ModeBounds { min: 0, max: 0 }, 4, 0, true).is_err());
        assert!(validate_mode_bounds(ModeBounds { min: 1, max: 5 }, 4, 1, true).is_err());

        let with_stray = Selection {
            choices: vec![
                ChoiceInput {
                    slot: MODE_SLOT.into(),
                    values: vec![option(ModeId(0)), option(ModeId(1))],
                },
                ChoiceInput {
                    slot: "mode_2_target_0".into(),
                    values: vec![],
                },
            ],
        };
        assert!(selected(&ability, &with_stray, true).is_err());
    }

    #[test]
    fn mode_slot_parsing_and_two_role_indices_reject_noncanonical_ids() {
        assert_eq!(mode_id(&option(ModeId(3))), Some(ModeId(3)));
        assert_eq!(
            mode_id(&ChoiceValue::Option {
                id: "mode_03".into(),
            }),
            None
        );
        assert_eq!(mode_target_index("mode_1_target_0"), Some((ModeId(1), 0)));
        assert_eq!(mode_target_index("mode_1_target_1"), Some((ModeId(1), 1)));
        assert_eq!(mode_target_index("mode_01_target_0"), None);
        assert_eq!(mode_target_index("mode_1_target_00"), None);

        // Single-mode (Elder Gargaroth) vs multi-mode (Austere Command) recording.
        let single = modal_ability(None, &[0, 1, 2]);
        let mut single_decl = CostDeclaration::default();
        record_modes(&mut single_decl, &single, vec![ModeId(2)]);
        assert_eq!(single_decl.mode, Some(ModeId(2)));
        assert!(single_decl.declared_modes.is_empty());

        let multi = modal_ability(Some(2), &[0, 1, 2, 3]);
        let mut multi_decl = CostDeclaration::default();
        record_modes(&mut multi_decl, &multi, vec![ModeId(1), ModeId(3)]);
        assert_eq!(multi_decl.mode, None);
        assert_eq!(multi_decl.declared_modes, vec![ModeId(1), ModeId(3)]);
    }

    #[test]
    fn mode_rules_handle_variable_bounds_repeat_entwine_and_spree() {
        let ability = modal_ability(Some(3), &[0, 1, 2]);
        // Variable min..=max distinct modes (1..=2 of 3).
        let var_rule = ModeRule {
            bounds: ModeBounds { min: 1, max: 2 },
            allow_repeat: false,
            require_all: false,
        };
        assert_eq!(
            select_modes_with_rule(&ability, &mode_selection(&[2]), var_rule, true)
                .unwrap()
                .len(),
            1
        );
        assert!(select_modes_with_rule(&ability, &mode_selection(&[]), var_rule, true).is_err());
        assert!(
            select_modes_with_rule(&ability, &mode_selection(&[0, 1, 2]), var_rule, true).is_err()
        );

        // Repeatable modes (CR 700.2d) preserve selection order and allow max > available.
        let repeat_rule = ModeRule {
            bounds: ModeBounds { min: 3, max: 3 },
            allow_repeat: true,
            require_all: false,
        };
        let repeated =
            select_modes_with_rule(&ability, &mode_selection(&[2, 0, 2]), repeat_rule, true)
                .unwrap();
        assert_eq!(
            repeated.iter().map(|b| b.id).collect::<Vec<_>>(),
            vec![ModeId(2), ModeId(0), ModeId(2)]
        );
        let bound_repeated =
            bound_mode_parts_with_rule(&ability, &[ModeId(2), ModeId(0), ModeId(2)], repeat_rule)
                .unwrap();
        assert_eq!(
            bound_repeated.iter().map(|p| p.mode).collect::<Vec<_>>(),
            vec![Some(ModeId(2)), Some(ModeId(0)), Some(ModeId(2))]
        );

        // Entwine (CR 702.42): unpaid = 1 mode; paid = all modes in printed order.
        let entwine_unpaid = ModeRule::entwine(ModeBounds { min: 1, max: 1 }, false, 3);
        assert!(
            bound_mode_parts_with_rule(&ability, &[ModeId(1)], entwine_unpaid).is_ok()
        );
        assert!(
            bound_mode_parts_with_rule(&ability, &[ModeId(0), ModeId(1)], entwine_unpaid).is_err()
        );
        let entwine_paid = ModeRule::entwine(ModeBounds { min: 1, max: 1 }, true, 3);
        assert!(
            bound_mode_parts_with_rule(&ability, &[ModeId(0), ModeId(1), ModeId(2)], entwine_paid)
                .is_ok()
        );
        assert!(
            bound_mode_parts_with_rule(&ability, &[ModeId(0), ModeId(1)], entwine_paid).is_err()
        );

        // Variable repeatable modes (CR 700.2d): 1..=3 with repeats allowed.
        let var_repeat = ModeRule::variable(1, 3, true);
        let one_pick =
            select_modes_with_rule(&ability, &mode_selection(&[1]), var_repeat, true).unwrap();
        assert_eq!(one_pick.len(), 1);
        let quad_err =
            select_modes_with_rule(&ability, &mode_selection(&[1, 1, 1, 1]), var_repeat, false);
        assert!(quad_err.is_err());

        // Spree (CR 702.172): requires at least 1 mode.
        let spree = ModeRule::spree(3, false);
        assert!(bound_mode_parts_with_rule(&ability, &[], spree).is_err());
        assert!(bound_mode_parts_with_rule(&ability, &[ModeId(0), ModeId(2)], spree).is_ok());
    }
}
