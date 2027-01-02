//! CR 707.10c suspendable retargeting prompt for `Operation::CopyStackItem`.
//!
//! When copying a targeted spell or ability with `StackCopyTargetMode::Retarget`,
//! the copy's controller may choose new legal targets for each target slot.
//! A copy retains every target by default. Each slot offers the legal values,
//! and omitting a slot retains its original target even if it is now illegal.

pub use np_rules_state_data::effects::copy_retarget::CopyRetargetRequest;
use super::invalid_state;
use crate::artifacts::{Catalog, TargetRequirement, instruction::{Operation, StackCopySource, StackCopyTargetMode}};
use crate::events::{EventKind, TriggerContext};
use crate::host::{EffectsPermanentsHost, TargetContext};
use crate::scheduler::{StackEntry, StackKind};
use crate::state::{SeatId, StackId, State};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Selection, Target};
use std::collections::BTreeSet;

pub fn original_for_copy(host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry, source: &StackCopySource) -> Result<Option<StackId>, Error> {
    let original = match source {
        StackCopySource::Target { slot } => {
            let Some(bound) = host.current_bound_target(state, entry, usize::from(*slot))? else { return Ok(None); };
            match bound { Target::Stack { stack } => stack, _ => return Err(invalid_state("copy_stack_item target must be a stack item")) }
        }
        StackCopySource::EventSpellCopySource => {
            let spell = match entry.trigger_context {
                TriggerContext::Cast { spell, .. } => spell,
                TriggerContext::Delayed { event } => match host.event_at(state, event).map(|r| &r.kind) {
                    Some(EventKind::DelayedTriggerFired { referred, .. }) => match referred.as_slice() {
                        [spell] => *spell,
                        _ => return Err(invalid_state("copy_stack_item delayed spell copy requires exactly one referred spell")),
                    },
                    _ => return Err(invalid_state("copy_stack_item delayed spell copy lacks a DelayedTriggerFired event")),
                },
                _ => return Err(invalid_state("copy_stack_item event spell source requires a cast or delayed trigger context")),
            };
            let Some(found) = state.scheduler.stack.iter().find(|e| e.object.kind == StackKind::Spell && e.object.source == Some(spell)) else { return Ok(None); };
            found.id
        }
        StackCopySource::ActivationCopySource | StackCopySource::DeclaredAttackCopySource =>
            return Err(Error::new(ErrorCode::UnsupportedCapability, "copy_stack_item context source requires TriggerContext StackId binding")),
    };
    Ok(Some(original))
}

pub trait CopyRetargetRequestExt: Sized {
    fn matches_operation(&self, host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry, operation: &Operation) -> Result<bool, Error>;
    fn mandatory(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, original: StackId, any_stack_item: bool) -> Result<Option<Self>, Error>;
    fn mandatory_options(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Vec<Target>, Error>;
    fn prepare(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, original: StackId) -> Result<Option<Self>, Error>;
    fn prepare_original(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, original: StackId) -> Result<Option<Self>, Error>;
    fn prepare_source_redirect(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, original: StackId, optional: bool) -> Result<Option<Self>, Error>;
    fn source_redirect_options(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Vec<ChoiceValue>, Error>;
    fn actor(&self) -> SeatId;
    fn validate(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error>;
    fn slots(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Vec<ChoiceSlot>, Error>;
    fn resume(self, host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, selection: &Selection, actor: SeatId) -> Result<bool, Error>;
}

impl CopyRetargetRequestExt for CopyRetargetRequest {
    fn matches_operation(&self, host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry, operation: &Operation) -> Result<bool, Error> {
        if let Some(_optional) = self.source_directed {
            return Ok(operation == &Operation::RedirectStackTargetToSource { optional: _optional }
                && entry.object.targets == [Target::Stack { stack: self.original }]
                && self.change_from.is_none() && !self.rewrite_original && !self.any_stack_item);
        }
        if self.rewrite_original { return Ok(*operation == Operation::ChooseNewStackTargets && self.change_from.is_none() && !self.any_stack_item); }
        Ok(match operation {
            Operation::ChangeSingleSpellTarget => self.change_from.is_some() && !self.any_stack_item,
            Operation::ChangeSingleStackTarget => self.change_from.is_some() && self.any_stack_item,
            Operation::CopyStackItem { source, target_mode: StackCopyTargetMode::Retarget } =>
                self.change_from.is_none() && !self.any_stack_item && original_for_copy(host, state, entry, source)? == Some(self.original)
                    && !state.scheduler.stack.iter().find(|i| i.id == self.original).is_none_or(|i| i.targets_checked),
            _ => false,
        })
    }
    fn mandatory(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, original: StackId, any_stack_item: bool) -> Result<Option<Self>, Error> {
        let Some(spell) = state.scheduler.stack.iter().find(|i| i.id == original) else { return Ok(None); };
        let [old] = spell.object.targets.as_slice() else { return Ok(None) };
        let request = Self { stack: entry.id, actor: entry.object.controller, original, change_from: Some(*old), any_stack_item, rewrite_original: false, source_directed: None };
        if request.mandatory_options(host, state, catalog, entry)?.is_empty() { return Ok(None); }
        Ok(Some(request))
    }
    fn mandatory_options(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Vec<Target>, Error> {
        let old = self.change_from.ok_or_else(|| invalid_state("Missing prior target"))?;
        let spell = state.scheduler.stack.iter().find(|e| e.id == self.original).ok_or_else(|| invalid_state("Retargeted spell left the stack"))?;
        if !entry.targets_checked || entry.id != self.stack || entry.id == self.original || entry.object.controller != self.actor || !state.player(self.actor)?.in_game
            || entry.object.targets != [Target::Stack { stack: self.original }] || (!self.any_stack_item && spell.object.kind != StackKind::Spell)
            || spell.targets_checked || spell.object.targets != [old]
        { return Err(invalid_state("Single-target spell changed before reply")); }
        if entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id)).is_some_and(|a| matches!(a.instructions.as_slice(), [p] if p.is_retarget_payment()))
            && !host.retarget_declined(state, entry)?
        { return Err(invalid_state("Retargeting cannot bypass the original controller's payment")); }
        let requirement = if self.any_stack_item { stack_single_requirement(host, state, catalog, spell)? } else { single_requirement(host, state, catalog, spell)? };
        let mut choices = host.legal_target_candidates(state, catalog, host.target_context(spell), &requirement)?;
        choices.retain(|c| *c != old);
        if self.any_stack_item {
            let mut valid = Vec::new();
            for choice in choices { if legal_stack_single_change(host, state, catalog, spell, choice)? { valid.push(choice); } }
            return Ok(valid);
        }
        Ok(choices)
    }
    fn prepare(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, original: StackId) -> Result<Option<Self>, Error> {
        let Some(orig) = state.scheduler.stack.iter().find(|e| e.id == original) else { return Ok(None); };
        if orig.object.targets.is_empty() || !state.player(entry.object.controller)?.in_game { return Ok(None); }
        let actor = entry.object.controller;
        let reqs = resolve_requirements(host, state, catalog, orig)?;
        let ctx = TargetContext { controller: actor, source: orig.object.source, source_stack: None };
        let mut has_any = false;
        for req in reqs.iter() { if !host.legal_target_candidates(state, catalog, ctx, req)?.is_empty() { has_any = true; break; } }
        if !has_any { return Ok(None); }
        Ok(Some(Self { stack: entry.id, actor, original, change_from: None, any_stack_item: false, rewrite_original: false, source_directed: None }))
    }
    fn prepare_original(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, original: StackId) -> Result<Option<Self>, Error> {
        let Some(item) = state.scheduler.stack.iter().find(|i| i.id == original) else { return Ok(None); };
        if super::original_retarget::slots(host, state, catalog, item)?.is_empty() { return Ok(None); }
        let request = Self { stack: entry.id, actor: entry.object.controller, original, change_from: None, any_stack_item: false, rewrite_original: true, source_directed: None };
        request.validate(host, state, catalog, entry)?;
        Ok(Some(request))
    }
    fn prepare_source_redirect(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, original: StackId, optional: bool) -> Result<Option<Self>, Error> {
        let request = Self { stack: entry.id, actor: entry.object.controller, original, source_directed: Some(optional), change_from: None, any_stack_item: false, rewrite_original: false };
        if request.source_redirect_options(host, state, catalog, entry)?.is_empty() { return Ok(None); }
        request.validate(host, state, catalog, entry)?;
        Ok(Some(request))
    }
    fn source_redirect_options(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Vec<ChoiceValue>, Error> {
        let Some(source) = host.live_battlefield_source(state, entry) else { return Ok(Vec::new()); };
        let Some(original) = state.scheduler.stack.iter().find(|i| i.id == self.original) else { return Ok(Vec::new()); };
        if original.targets_checked || original.id == entry.id { return Ok(Vec::new()); }
        let replacement = Target::Object { object: source };
        let mut options = Vec::new();
        for (index, &old) in original.object.targets.iter().enumerate() {
            if old == replacement { continue; }
            let mut changed = original.object.targets.clone();
            changed[index] = replacement;
            match super::original_retarget::validate_replacements(host, state, catalog, original, &changed) {
                Ok(_) => options.push(ChoiceValue::Option { id: format!("occurrence_{index}") }),
                Err(e) if e.code == ErrorCode::InvalidSelection => {}
                Err(e) => return Err(e),
            }
        }
        Ok(options)
    }
    fn actor(&self) -> SeatId { self.actor }
    fn validate(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error> {
        if !entry.targets_checked { return Err(invalid_state("copy retarget prompt requires a target-checked stack frame")); }
        if entry.id != self.stack || entry.object.controller != self.actor { return Err(invalid_state("copy retarget prompt lost its resolving stack anchor")); }
        if !state.player(self.actor)?.in_game { return Err(invalid_state("copy retarget chooser is no longer in the game")); }
        let Some(orig) = state.scheduler.stack.iter().find(|e| e.id == self.original) else { return Err(invalid_state("copy retarget prompt lost its original stack item")); };
        if self.source_directed.is_some() {
            if entry.object.targets != [Target::Stack { stack: self.original }] || self.change_from.is_some() || self.any_stack_item || self.rewrite_original || self.source_redirect_options(host, state, catalog, entry)?.is_empty() {
                return Err(invalid_state("Source target change lost its checked source or legal occurrence"));
            }
            return Ok(());
        }
        if self.rewrite_original {
            if self.change_from.is_some() || self.any_stack_item || orig.targets_checked || entry.id == orig.id || entry.object.targets != [Target::Stack { stack: orig.id }] || super::original_retarget::slots(host, state, catalog, orig)?.is_empty() {
                return Err(invalid_state("Optional target change lost its original stack binding"));
            }
            return Ok(());
        }
        if self.change_from.is_some() {
            if self.mandatory_options(host, state, catalog, entry)?.is_empty() { return Err(invalid_state("Mandatory change lost every legal alternative")); }
            return Ok(());
        }
        let _ = resolve_requirements(host, state, catalog, orig)?;
        Ok(())
    }
    fn slots(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Vec<ChoiceSlot>, Error> {
        self.validate(host, state, catalog, entry)?;
        if let Some(optional) = self.source_directed {
            return Ok(vec![ChoiceSlot { id: SOURCE_REDIRECT_SLOT.into(), min: u16::from(!optional), max: 1, options: self.source_redirect_options(host, state, catalog, entry)? }]);
        }
        if self.rewrite_original {
            let original = state.scheduler.stack.iter().find(|i| i.id == self.original).ok_or_else(|| invalid_state("Optional target change lost its stack item"))?;
            return super::original_retarget::slots(host, state, catalog, original);
        }
        if self.change_from.is_some() {
            let options = self.mandatory_options(host, state, catalog, entry)?.into_iter().map(|target| ChoiceValue::Target { target }).collect();
            return Ok(vec![ChoiceSlot { id: CHANGE_SLOT.into(), min: 1, max: 1, options }]);
        }
        let orig = state.scheduler.stack.iter().find(|e| e.id == self.original).ok_or_else(|| invalid_state("copy retarget prompt lost its original stack item"))?;
        let reqs = resolve_requirements(host, state, catalog, orig)?;
        let ctx = TargetContext { controller: self.actor, source: orig.object.source, source_stack: None };
        let mut slots = Vec::new();
        for (index, req) in reqs.iter().enumerate() {
            let candidates = host.legal_target_candidates(state, catalog, ctx, req)?;
            if candidates.is_empty() { continue; }
            slots.push(ChoiceSlot { id: copy_target_slot_id(index), min: 0, max: 1, options: candidates.into_iter().map(|target| ChoiceValue::Target { target }).collect() });
        }
        Ok(slots)
    }
    fn resume(self, host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, selection: &Selection, actor: SeatId) -> Result<bool, Error> {
        self.validate(host, state, catalog, entry)?;
        if actor != self.actor {
            return Err(Error::new(ErrorCode::ForeignPilot, "copy retarget reply belongs to another player").with_context(ErrorContext { slot: None, source: entry.object.source, ability: entry.object.program.ability.clone(), controller: Some(entry.object.controller) }));
        }
        let orig = state.scheduler.stack.iter().find(|e| e.id == self.original).ok_or_else(|| invalid_state("copy retarget prompt lost its original stack item"))?;
        if let Some(optional) = self.source_directed {
            if optional && selection.choices.iter().all(|s| s.slot == SOURCE_REDIRECT_SLOT && s.values.is_empty()) { return Ok(false); }
            let options = self.source_redirect_options(host, state, catalog, entry)?;
            let [slot] = selection.choices.as_slice() else { return Err(slot_error(SOURCE_REDIRECT_SLOT, "Pick one announced target occurrence")); };
            let [option @ ChoiceValue::Option { id }] = slot.values.as_slice() else { return Err(slot_error(SOURCE_REDIRECT_SLOT, "Pick one announced target occurrence")); };
            if slot.slot != SOURCE_REDIRECT_SLOT || !options.contains(option) { return Err(slot_error(SOURCE_REDIRECT_SLOT, "Target occurrence was not offered")); }
            let index = id.strip_prefix("occurrence_").and_then(|r| r.parse::<usize>().ok()).ok_or_else(|| invalid_state("Source redirect lost its issued target index"))?;
            let source = host.live_battlefield_source(state, entry).ok_or_else(|| invalid_state("Source redirect lost its source incarnation"))?;
            let mut targets = orig.object.targets.clone();
            targets[index] = Target::Object { object: source };
            return host.change_stack_targets(state, catalog, entry, self.original, targets);
        }
        if self.rewrite_original {
            let changed = super::original_retarget::read_selection(host, state, catalog, orig, selection)?;
            return host.change_stack_targets(state, catalog, entry, self.original, changed);
        }
        if let Some(old) = self.change_from {
            let choices = self.mandatory_options(host, state, catalog, entry)?;
            let new = decode_change(selection, &choices)?;
            host.change_single_target(state, catalog, entry, self.original, old, new, self.any_stack_item)?;
            return Ok(true);
        }
        let reqs = resolve_requirements(host, state, catalog, orig)?;
        let (orig_targets, orig_source) = (orig.object.targets.clone(), orig.object.source);
        let ctx = TargetContext { controller: self.actor, source: orig_source, source_stack: None };
        let mut per_slot = Vec::with_capacity(reqs.len());
        let mut offered_ids = BTreeSet::new();
        for (index, (req, current)) in reqs.iter().zip(&orig_targets).enumerate() {
            let candidates = host.legal_target_candidates(state, catalog, ctx, req)?;
            let slot_id = copy_target_slot_id(index);
            if !candidates.is_empty() { offered_ids.insert(slot_id.clone()); }
            per_slot.push((slot_id, candidates, *current));
        }
        let mut seen = BTreeSet::new();
        for input in &selection.choices {
            if !offered_ids.contains(&input.slot) { return Err(slot_error(&input.slot, "Choice slot was not offered for copy retargeting")); }
            if !seen.insert(input.slot.as_str()) { return Err(slot_error(&input.slot, "Repeated choice slot for copy retargeting")); }
        }
        let mut chosen = Vec::with_capacity(per_slot.len());
        for (slot_id, candidates, current) in per_slot {
            if candidates.is_empty() { chosen.push(current); continue; }
            match selection.choices.iter().find(|c| c.slot == slot_id) {
                Some(choice) => match choice.values.as_slice() {
                    [ChoiceValue::Target { target }] => {
                        if !candidates.contains(target) { return Err(slot_error(&slot_id, "Selected target is not legal for this copy")); }
                        chosen.push(*target);
                    }
                    [] => chosen.push(current),
                    _ => return Err(slot_error(&slot_id, "Expected at most one legal target for copy slot")),
                },
                None => chosen.push(current),
            }
        }
        if let Some(ability) = host.resolution_ability(catalog, orig)? {
            let mut declared = orig.clone();
            declared.object.targets.clone_from(&chosen);
            let x = orig.paid_cost.as_ref().and_then(|p| p.declaration.announced_x).or_else(|| host.copied_announced_x(catalog, state, orig));
            host.validate_stack_declaration_with_x(catalog, &declared, ability, x)?;
        }
        Ok(host.copy_stack_item_during_resolution(catalog, state, entry, self.original, Some(chosen))?.is_some())
    }
}

const CHANGE_SLOT: &str = "change_spell_target";
const SOURCE_REDIRECT_SLOT: &str = "source_redirect_occurrence";

fn decode_change(selection: &Selection, choices: &[Target]) -> Result<Target, Error> {
    if let [input] = selection.choices.as_slice() && input.slot == CHANGE_SLOT
        && let [ChoiceValue::Target { target }] = input.values.as_slice() && choices.contains(target)
    { return Ok(*target); }
    Err(slot_error(CHANGE_SLOT, "Expected exactly one different legal target"))
}

pub fn legal_single_change(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, spell: &StackEntry, replacement: &Target) -> Result<bool, Error> {
    let requirement = single_requirement(host, state, catalog, spell)?;
    host.target_is_legal(state, catalog, host.target_context(spell), requirement.as_ref(), replacement)
}

pub fn legal_stack_single_change(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, item: &StackEntry, replacement: Target) -> Result<bool, Error> {
    let mut proposed = item.clone();
    let [target] = proposed.object.targets.as_mut_slice() else { return Ok(false) };
    *target = replacement;
    host.validate_resolution_targets(state, catalog, &proposed)
}

fn stack_single_requirement<'a>(host: &dyn EffectsPermanentsHost, state: &State, catalog: &'a Catalog, item: &'a StackEntry) -> Result<std::borrow::Cow<'a, TargetRequirement>, Error> {
    if let Some(bestow) = host.bestow_resolution_target(state, catalog, item)? { return Ok(std::borrow::Cow::Owned(bestow)); }
    let ability = host.resolution_ability(catalog, item)?;
    let requirements = host.target_bindings(catalog, ability, item)?;
    let [requirement] = requirements.as_slice() else { return Err(invalid_state("Target change requires one bound requirement")); };
    Ok(std::borrow::Cow::Borrowed(*requirement))
}

fn single_requirement<'a>(host: &dyn EffectsPermanentsHost, state: &State, catalog: &'a Catalog, spell: &'a StackEntry) -> Result<std::borrow::Cow<'a, TargetRequirement>, Error> {
    if let Some(requirement) = host.bestow_resolution_target(state, catalog, spell)? { return Ok(std::borrow::Cow::Owned(requirement)); }
    let ability = spell.object.program.ability.as_deref().and_then(|id| catalog.ability(id)).ok_or_else(|| invalid_state("Retargeted spell lacks an authored ability"))?;
    host.validate_stack_declaration(catalog, spell, ability)?;
    let parts = host.bound_mode_parts_for_entry(ability, spell)?;
    let mut declarations = host.declared_target_groups(spell)?.iter();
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
    use crate::wire::ChoiceInput;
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

fn copy_target_slot_id(index: usize) -> String { format!("copy_target_{index}") }

fn resolve_requirements<'a>(host: &dyn EffectsPermanentsHost, state: &State, catalog: &'a Catalog, orig: &StackEntry) -> Result<std::borrow::Cow<'a, [TargetRequirement]>, Error> {
    if let Some(requirement) = host.bestow_resolution_target(state, catalog, orig)? { return Ok(std::borrow::Cow::Owned(vec![requirement])); }
    let ability = host.resolution_ability(catalog, orig)?;
    let requirements = host.target_bindings(catalog, ability, orig)?;
    let x = orig.paid_cost.as_ref().and_then(|p| p.declaration.announced_x).or_else(|| host.copied_announced_x(catalog, state, orig));
    let bound = requirements.into_iter().map(|r| {
        if !r.uses_announced_x_bound() { return Ok(r.clone()); }
        Ok(host.bind_copy_announced_target(r, x.ok_or_else(|| invalid_state("copied operand lacks the original X"))?))
    }).collect::<Result<Vec<_>, Error>>()?;
    Ok(std::borrow::Cow::Owned(bound))
}

fn slot_error(slot: &str, detail: &'static str) -> Error {
    Error::new(ErrorCode::InvalidSelection, detail).with_context(ErrorContext { slot: Some(slot.to_string()), source: None, ability: None, controller: None })
}
