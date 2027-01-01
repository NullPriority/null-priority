//! CR 707.10c suspendable retargeting prompt for `Operation::CopyStackItem`.
//!
//! When copying a targeted spell or ability with `StackCopyTargetMode::Retarget`,
//! the copy's controller may choose new legal targets for each target slot.
//! If a slot currently has legal candidates containing the original target, the
//! slot is offered as `min: 1, max: 1` (selecting the original retains it). If
//! the original target is no longer legal while other legal candidates exist,
//! the slot is offered as `min: 0, max: 1` (omitting it retains the original
//! per CR 707.10c). Slots with no legal candidates are omitted and retain their
//! original target.

use super::{invalid_state};
use crate::game::actions::{self, TargetContext};
use crate::game::artifacts::{Catalog, TargetRequirement};
use crate::game::scheduler::{self, StackEntry};
use crate::game::state::{SeatId, StackId, State};
use crate::game::wire::{
    ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Selection, Target,
};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

/// Held prompt state for `Operation::CopyStackItem` with `StackCopyTargetMode::Retarget`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct CopyRetargetRequest {
    stack: StackId,
    actor: SeatId,
    original: StackId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    change_from: Option<Target>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    any_stack_item: bool,
}

impl CopyRetargetRequest {
    pub(super) fn matches_operation(&self, operation: &crate::game::artifacts::Operation) -> bool {
        use crate::game::artifacts::Operation;
        match operation {
            Operation::ChangeSingleSpellTarget => self.change_from.is_some() && !self.any_stack_item,
            Operation::ChangeSingleStackTarget => self.change_from.is_some() && self.any_stack_item,
            Operation::CopyStackItem { .. } => self.change_from.is_none() && !self.any_stack_item,
            _ => false,
        }
    }

    pub(super) fn mandatory(
        state: &State, catalog: &Catalog, entry: &StackEntry, original: StackId,
        any_stack_item: bool,
    ) -> Result<Option<Self>, Error> {
        let Some(spell) = scheduler::stack(state).iter().find(|item| item.id == original) else {
            return Ok(None);
        };
        let [old] = spell.object.targets.as_slice() else { return Ok(None) };
        let request = Self {
            stack: entry.id, actor: entry.object.controller,
            original, change_from: Some(*old), any_stack_item,
        };
        if request.mandatory_options(state, catalog, entry)?.is_empty() { return Ok(None); }
        Ok(Some(request))
    }

    fn mandatory_options(
        &self, state: &State, catalog: &Catalog, entry: &StackEntry,
    ) -> Result<Vec<Target>, Error> {
        let old = self.change_from.ok_or_else(|| invalid_state("Missing prior target"))?;
        let spell = scheduler::stack(state).iter().find(|e| e.id == self.original)
            .ok_or_else(|| invalid_state("Retargeted spell left the stack"))?;
        if !entry.targets_checked || entry.id != self.stack || entry.id == self.original
            || entry.object.controller != self.actor || !state.player(self.actor)?.in_game
            || entry.object.targets != [Target::Stack { stack: self.original }]
            || (!self.any_stack_item && spell.object.kind != scheduler::StackKind::Spell)
            || spell.targets_checked || spell.object.targets != [old]
        {
            return Err(invalid_state("Single-target spell changed before reply"));
        }
        if entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
            .is_some_and(|ability| matches!(ability.instructions.as_slice(),
                [payment] if payment.is_retarget_payment()))
            && !super::optional::retarget_declined(state, entry)?
        {
            return Err(invalid_state("Retargeting cannot bypass the original controller's payment"));
        }
        let requirement = if self.any_stack_item {
            stack_single_requirement(state, catalog, spell)?
        } else {
            single_requirement(state, catalog, spell)?
        };
        let mut choices = actions::legal_target_candidates(
            state, catalog, super::bindings::target_context(spell), &requirement,
        )?;
        choices.retain(|choice| *choice != old);
        if self.any_stack_item {
            let mut valid = Vec::new();
            for choice in choices {
                if legal_stack_single_change(state, catalog, spell, choice)? {
                    valid.push(choice);
                }
            }
            return Ok(valid);
        }
        Ok(choices)
    }

    /// Prepare a CR 707.10c retargeting prompt for `original`.
    ///
    /// Returns `Ok(None)` when `original` is no longer on the stack, has no
    /// targets, or currently has no legal candidates for any slot (caller copies
    /// retaining original targets directly). Fails closed with
    /// `UnsupportedCapability` for grouped or multi-mode target layouts.
    pub(crate) fn prepare(
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        original: StackId,
    ) -> Result<Option<Self>, Error> {
        let Some(orig) = scheduler::stack(state).iter().find(|e| e.id == original) else {
            return Ok(None);
        };
        if orig.object.targets.is_empty() {
            return Ok(None);
        }
        let actor = entry.object.controller;
        if !state.player(actor)?.in_game {
            return Ok(None);
        }
        let reqs = resolve_requirements(state, catalog, orig)?;
        let ctx = TargetContext {
            actor,
            source: orig.object.source,
            source_stack: None,
        };
        let mut has_any_candidate = false;
        for req in reqs.iter() {
            if !actions::legal_target_candidates(state, catalog, ctx, req)?.is_empty() {
                has_any_candidate = true;
                break;
            }
        }
        if !has_any_candidate {
            return Ok(None);
        }
        Ok(Some(Self {
            stack: entry.id,
            actor,
            original,
            change_from: None,
            any_stack_item: false,
        }))
    }

    pub(crate) fn actor(&self) -> SeatId {
        self.actor
    }

    pub(crate) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if !entry.targets_checked {
            return Err(invalid_state(
                "copy retarget prompt requires a target-checked stack frame",
            ));
        }
        if entry.id != self.stack || entry.object.controller != self.actor {
            return Err(invalid_state(
                "copy retarget prompt lost its resolving stack anchor",
            ));
        }
        if !state.player(self.actor)?.in_game {
            return Err(invalid_state(
                "copy retarget chooser is no longer in the game",
            ));
        }
        let Some(orig) = scheduler::stack(state).iter().find(|e| e.id == self.original) else {
            return Err(invalid_state(
                "copy retarget prompt lost its original stack item",
            ));
        };
        if self.change_from.is_some() {
            if self.mandatory_options(state, catalog, entry)?.is_empty() {
                return Err(invalid_state("Mandatory change lost every legal alternative"));
            }
            return Ok(());
        }
        let _ = resolve_requirements(state, catalog, orig)?;
        Ok(())
    }

    pub(crate) fn slots(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        self.validate(state, catalog, entry)?;
        if self.change_from.is_some() {
            let options = self.mandatory_options(state, catalog, entry)?.into_iter()
                .map(|target| ChoiceValue::Target { target }).collect();
            return Ok(vec![ChoiceSlot { id: CHANGE_SLOT.into(), min: 1, max: 1, options }]);
        }
        let orig = scheduler::stack(state)
            .iter()
            .find(|e| e.id == self.original)
            .ok_or_else(|| invalid_state("copy retarget prompt lost its original stack item"))?;
        let reqs = resolve_requirements(state, catalog, orig)?;
        let ctx = TargetContext {
            actor: self.actor,
            source: orig.object.source,
            source_stack: None,
        };
        let mut slots = Vec::new();
        for (index, (req, current)) in reqs.iter().zip(&orig.object.targets).enumerate() {
            let candidates = actions::legal_target_candidates(state, catalog, ctx, req)?;
            if candidates.is_empty() {
                continue;
            }
            let min = u8::from(candidates.contains(current));
            let options = candidates
                .into_iter()
                .map(|target| ChoiceValue::Target { target })
                .collect();
            slots.push(ChoiceSlot {
                id: copy_target_slot_id(index),
                min: min.into(),
                max: 1,
                options,
            });
        }
        Ok(slots)
    }

    pub(crate) fn resume(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<bool, Error> {
        self.validate(state, catalog, entry)?;
        if actor != self.actor {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "copy retarget reply belongs to another player",
            )
            .with_context(ErrorContext {
                slot: None,
                source: entry.object.source,
                ability: entry.object.program.ability.clone(),
                controller: Some(entry.object.controller),
            }));
        }
        let orig = scheduler::stack(state)
            .iter()
            .find(|e| e.id == self.original)
            .ok_or_else(|| invalid_state("copy retarget prompt lost its original stack item"))?;
        if let Some(old) = self.change_from {
            let choices = self.mandatory_options(state, catalog, entry)?;
            let new = decode_change(selection, &choices)?;
            scheduler::change_single_target(state, catalog, entry, self.original, old, new, self.any_stack_item)?;
            return Ok(true);
        }
        let reqs = resolve_requirements(state, catalog, orig)?;
        let orig_targets = orig.object.targets.clone();
        let orig_source = orig.object.source;
        let ctx = TargetContext {
            actor: self.actor,
            source: orig_source,
            source_stack: None,
        };

        let mut per_slot: Vec<(String, Vec<Target>, Target)> = Vec::with_capacity(reqs.len());
        let mut offered_ids = BTreeSet::new();
        for (index, (req, current)) in reqs.iter().zip(&orig_targets).enumerate() {
            let candidates = actions::legal_target_candidates(state, catalog, ctx, req)?;
            let slot_id = copy_target_slot_id(index);
            if !candidates.is_empty() {
                offered_ids.insert(slot_id.clone());
            }
            per_slot.push((slot_id, candidates, *current));
        }

        let mut seen = BTreeSet::new();
        for input in &selection.choices {
            if !offered_ids.contains(&input.slot) {
                return Err(slot_error(
                    &input.slot,
                    "Choice slot was not offered for copy retargeting",
                ));
            }
            if !seen.insert(input.slot.as_str()) {
                return Err(slot_error(
                    &input.slot,
                    "Repeated choice slot for copy retargeting",
                ));
            }
        }

        let mut chosen = Vec::with_capacity(per_slot.len());
        for (slot_id, candidates, current) in per_slot {
            if candidates.is_empty() {
                chosen.push(current);
                continue;
            }
            let input = selection.choices.iter().find(|c| c.slot == slot_id);
            let original_legal = candidates.contains(&current);
            match input {
                Some(choice) => match choice.values.as_slice() {
                    [ChoiceValue::Target { target }] => {
                        if !candidates.contains(target) {
                            return Err(slot_error(
                                &slot_id,
                                "Selected target is not legal for this copy",
                            ));
                        }
                        chosen.push(*target);
                    }
                    [] if !original_legal => chosen.push(current),
                    _ => {
                        return Err(slot_error(
                            &slot_id,
                            "Expected at most one legal target for copy slot",
                        ));
                    }
                },
                None if !original_legal => chosen.push(current),
                None => {
                    return Err(slot_error(
                        &slot_id,
                        "Missing required copy target choice slot",
                    ));
                }
            }
        }

        let copied =
            scheduler::copy_stack_item(catalog, state, self.original, self.actor, Some(chosen))?;
        Ok(copied.is_some())
    }
}

const CHANGE_SLOT: &str = "change_spell_target";

fn decode_change(selection: &Selection, choices: &[Target]) -> Result<Target, Error> {
    if let [input] = selection.choices.as_slice()
        && input.slot == CHANGE_SLOT
        && let [ChoiceValue::Target { target }] = input.values.as_slice()
        && choices.contains(target)
    {
        return Ok(*target);
    }
    Err(slot_error(CHANGE_SLOT, "Expected exactly one different legal target"))
}

pub(crate) fn legal_single_change(
    state: &State, catalog: &Catalog, spell: &StackEntry, replacement: &Target,
) -> Result<bool, Error> {
    let requirement = single_requirement(state, catalog, spell)?;
    actions::target_is_legal(
        state, catalog, super::bindings::target_context(spell), requirement.as_ref(), replacement,
    )
}

pub(crate) fn legal_stack_single_change(
    state: &State,
    catalog: &Catalog,
    item: &StackEntry,
    replacement: Target,
) -> Result<bool, Error> {
    let mut proposed = item.clone();
    let [target] = proposed.object.targets.as_mut_slice() else { return Ok(false) };
    *target = replacement;
    super::validate_resolution_targets(state, catalog, &proposed)
}

fn stack_single_requirement<'a>(
    state: &State,
    catalog: &'a Catalog,
    item: &'a StackEntry,
) -> Result<std::borrow::Cow<'a, TargetRequirement>, Error> {
    if let Some(bestow) = super::bestow_resolution_target(state, catalog, item)? {
        return Ok(std::borrow::Cow::Owned(bestow));
    }
    let ability = super::resolution_ability(catalog, item)?;
    let requirements = super::target_bindings(catalog, ability, item)?;
    let [requirement] = requirements.as_slice() else {
        return Err(invalid_state("Target change requires one bound requirement"));
    };
    Ok(std::borrow::Cow::Borrowed(*requirement))
}

fn single_requirement<'a>(
    state: &State, catalog: &'a Catalog, spell: &StackEntry,
) -> Result<std::borrow::Cow<'a, TargetRequirement>, Error> {
    if let Some(requirement) = super::bestow_resolution_target(state, catalog, spell)? {
        return Ok(std::borrow::Cow::Owned(requirement));
    }
    let ability = spell.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
        .ok_or_else(|| invalid_state("Retargeted spell lacks an authored ability"))?;
    actions::validate_stack_declaration(catalog, spell, ability)?;
    let parts = actions::bound_mode_parts_for_entry(ability, spell)?;
    let mut declarations = super::bindings::declared_target_groups(spell)?.iter();
    let mut selected = None;
    for part in parts {
        for requirement in part.targets {
            if selected.replace(requirement).is_some() {
                return Err(invalid_state("Spell has more than one target"));
            }
        }
        for group in part.target_groups {
            let declared = declarations.next().ok_or_else(|| invalid_state("Missing target group"))?;
            if declared.count == 0 { continue; }
            if declared.count != 1 || !declared.controllers.is_empty()
                || group.distinct_controllers || group.same_player_group.is_some()
                || group.shared_permanent_type_group.is_some()
                || group.activation_opponent_comparison.is_some()
                || selected.replace(&group.requirement).is_some()
            {
                return Err(invalid_state("Change would invalidate a locked target group"));
            }
        }
    }
    selected.map(std::borrow::Cow::Borrowed)
        .ok_or_else(|| invalid_state("Mandatory target change lacks a bound requirement"))
}

#[test]
fn mandatory_change_rejects_missing_old_and_duplicate_targets() {
    use crate::game::wire::ChoiceInput;
    let old = Target::Player { seat: SeatId(1) };
    let new = Target::Player { seat: SeatId(2) };
    let mut reply = Selection::default();
    assert!(decode_change(&reply, &[new]).is_err());
    reply.choices.push(ChoiceInput { slot: CHANGE_SLOT.into(), values: vec![ChoiceValue::Target { target: old }] });
    assert!(decode_change(&reply, &[new]).is_err());
    reply.choices[0].values = vec![ChoiceValue::Target { target: new }];
    assert_eq!(decode_change(&reply, &[new]).unwrap(), new);
    reply.choices.push(reply.choices[0].clone());
    assert!(decode_change(&reply, &[new]).is_err());
}

fn copy_target_slot_id(index: usize) -> String {
    format!("copy_target_{index}")
}

fn resolve_requirements<'a>(
    state: &State,
    catalog: &'a Catalog,
    orig: &StackEntry,
) -> Result<std::borrow::Cow<'a, [TargetRequirement]>, Error> {
    if let Some(requirement) = super::bestow_resolution_target(state, catalog, orig)? {
        return Ok(std::borrow::Cow::Owned(vec![requirement]));
    }
    if !orig.triggered_target_groups.is_empty() {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "copy_stack_item retargeting for grouped targets is unsupported",
        ));
    }
    let card = catalog
        .card(&orig.object.program.card)
        .ok_or_else(|| invalid_state("copied stack item definition is missing from catalog"))?;
    let Some(ability_id) = orig.object.program.ability.as_deref() else {
        return Err(invalid_state("copied stack item lacks an ability id"));
    };
    let ability = card
        .abilities
        .iter()
        .find(|candidate| candidate.id == ability_id)
        .ok_or_else(|| invalid_state("copied stack item ability is missing from catalog"))?;
    if ability.targets.len() == orig.object.targets.len() {
        return Ok(std::borrow::Cow::Borrowed(&ability.targets));
    }
    if ability.targets.is_empty() && orig.triggered_modes.len() == 1 {
        let mode_id = orig.triggered_modes[0];
        if let Some(mode) = ability.modes.iter().find(|m| m.id == mode_id)
            && mode.targets.len() == orig.object.targets.len()
        {
            return Ok(std::borrow::Cow::Borrowed(&mode.targets));
        }
    }
    Err(Error::new(
        ErrorCode::UnsupportedCapability,
        "copy_stack_item retargeting for multi-mode or mismatched target layouts is unsupported",
    ))
}

fn slot_error(slot: &str, detail: &'static str) -> Error {
    Error::new(ErrorCode::InvalidSelection, detail).with_context(ErrorContext {
        slot: Some(slot.to_string()),
        source: None,
        ability: None,
        controller: None,
    })
}
