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
}

impl CopyRetargetRequest {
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
        let reqs = resolve_requirements(catalog, orig)?;
        let ctx = TargetContext {
            actor,
            source: orig.object.source,
            source_stack: None,
        };
        let mut has_any_candidate = false;
        for req in reqs {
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
        let _ = resolve_requirements(catalog, orig)?;
        Ok(())
    }

    pub(crate) fn slots(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        self.validate(state, catalog, entry)?;
        let orig = scheduler::stack(state)
            .iter()
            .find(|e| e.id == self.original)
            .ok_or_else(|| invalid_state("copy retarget prompt lost its original stack item"))?;
        let reqs = resolve_requirements(catalog, orig)?;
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
        let reqs = resolve_requirements(catalog, orig)?;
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

fn copy_target_slot_id(index: usize) -> String {
    format!("copy_target_{index}")
}

fn resolve_requirements<'a>(
    catalog: &'a Catalog,
    orig: &StackEntry,
) -> Result<&'a [TargetRequirement], Error> {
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
        return Ok(&ability.targets);
    }
    if ability.targets.is_empty() && orig.triggered_modes.len() == 1 {
        let mode_id = orig.triggered_modes[0];
        if let Some(mode) = ability.modes.iter().find(|m| m.id == mode_id)
            && mode.targets.len() == orig.object.targets.len()
        {
            return Ok(&mode.targets);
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
