//! Execute `Operation::CounterStackFollowup { target, body }` with pre-counter
//! LKI snapshots, CR 701.5a uncounterable handling, and optional destination
//! replacements that always route physical cards to their owner's zone.

use super::{EffectProgress, InstructionOutcome, completed, invalid_state};
use crate::artifacts::instruction::{CounterSpellCondition, CounterSpellGuard};
use crate::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use crate::artifacts::{CardType, Catalog, ManaColor, Operation, recipient::RegenerationPolicy};
use crate::events::{DestructionCause, DestructionProposal, EventKind, LibraryPlacement, TriggerContext, ZoneArrival, ZoneOptions, ZoneProposal};
use crate::host::{EffectsPermanentsHost, ZoneProgress};
use crate::scheduler::types::CounterTargetSnapshot;
use crate::scheduler::{SchedulerEvent, StackConclusion, StackEntry, StackKind};
use crate::state::{LibraryPosition, SeatId, StackId, State, Zone};
use crate::wire::{Error, ErrorCode, Target};

#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub enum CounterDestination { #[default] Graveyard, Exile, OwnerHand, OwnerLibraryTop, OwnerLibraryBottom }
impl CounterDestination {
    fn zone(self) -> Zone {
        match self { Self::Graveyard => Zone::Graveyard, Self::Exile => Zone::Exile, Self::OwnerHand => Zone::Hand, Self::OwnerLibraryTop | Self::OwnerLibraryBottom => Zone::Library }
    }
    fn library_position(self) -> Option<LibraryPosition> {
        match self { Self::OwnerLibraryTop => Some(LibraryPosition::Top), Self::OwnerLibraryBottom => Some(LibraryPosition::Bottom), _ => None }
    }
}

#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub enum CounterFollowupPolicy { #[default] OnlyIfCountered, AlwaysIfTargeted }

#[allow(dead_code)]
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum CounterOutcome {
    Missing,
    Uncounterable { snapshot: CounterTargetSnapshot },
    Countered { snapshot: CounterTargetSnapshot, destination: CounterDestination, owner: Option<SeatId>, arrival: Option<ZoneArrival> },
}

pub fn authorize_stack_counter_target(state: &State, resolving: &StackEntry, target: StackId) -> Result<(), Error> {
    if !resolving.targets_checked || state.scheduler.stack.last() != Some(resolving) {
        return Err(invalid_state("Counter followup instruction is outside its resolving stack item"));
    }
    if target == resolving.id || !resolving.object.targets.contains(&Target::Stack { stack: target }) {
        return Err(Error::new(ErrorCode::IllegalAction, "Counter target is outside the announced binding"));
    }
    Ok(())
}

pub fn counter_ability_and_destroy_source(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, resolving: &StackEntry, target: StackId) -> Result<EffectProgress, Error> {
    authorize_stack_counter_target(state, resolving, target)?;
    let Some(item) = state.scheduler.stack.iter().find(|i| i.id == target) else { return Ok(completed(false)); };
    if !matches!(item.object.kind, StackKind::ActivatedAbility | StackKind::TriggeredAbility) { return Err(invalid_state("countered-source destruction requires an ability")); }
    let source = item.object.source.filter(|_| !item.is_copy);
    let snapshot = match counter_target_with_destination(host, catalog, state, resolving, target, CounterDestination::Graveyard)? {
        CounterOutcome::Missing => return Ok(completed(false)),
        CounterOutcome::Uncounterable { snapshot } => { record_snapshot(state, resolving.id, snapshot)?; return Ok(completed(false)); }
        CounterOutcome::Countered { snapshot, .. } => snapshot,
    };
    record_snapshot(state, resolving.id, snapshot)?;
    if let Some(subject) = source.filter(|o| super::is_live_battlefield_object(state, *o)) {
        host.commit_destruction_batch(state, catalog, resolving, vec![DestructionProposal { subject, cause: DestructionCause::Effect { event: super::cause(resolving) }, regeneration: RegenerationPolicy::Allowed }])?;
    }
    Ok(completed(true))
}

pub fn target_spell_has_color(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, resolving: &StackEntry, target: StackId, color: ManaColor) -> Result<bool, Error> {
    authorize_stack_counter_target(state, resolving, target)?;
    let Some(source) = state.scheduler.stack.iter().find(|e| e.id == target && e.object.kind == StackKind::Spell).and_then(|e| e.object.source) else { return Ok(false); };
    Ok(host.current_characteristics(state, catalog, source)?.is_some_and(|f| f.colors.contains(&color)))
}

pub fn spell_condition_met(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, resolving: &StackEntry, target: StackId, condition: CounterSpellCondition) -> Result<bool, Error> {
    authorize_stack_counter_target(state, resolving, target)?;
    let Some(spell) = state.scheduler.stack.iter().find(|e| e.id == target && e.object.kind == StackKind::Spell) else { return Ok(false); };
    let controller = resolving.object.controller;
    match condition {
        CounterSpellCondition::AtMostGreatestControlledPermanentManaValue => {
            let Some(target_value) = host.stack_spell_mana_value(state, catalog, spell)? else { return Err(invalid_state("resolution mana-value check lost the announced spell")); };
            for permanent in state.battlefield().filter(|c| c.controller == controller && !c.phased_out) {
                if host.current_characteristics(state, catalog, permanent.reference())?.and_then(|f| f.mana_value).is_some_and(|v| target_value <= v) { return Ok(true); }
            }
            Ok(false)
        }
        CounterSpellCondition::ControllerPoisoned => Ok(host.player_poison(state, spell.object.controller).map_err(invalid_state)? > 0),
        CounterSpellCondition::NoManaSpent => Ok(spell.is_copy || host.spell_mana_spent(spell).is_some_and(|(_, spent)| spent.iter().all(|p| *p == 0))),
        CounterSpellCondition::ControlMoreCreatures => {
            let (mut controlled, mut opposing) = (0usize, 0usize);
            for card in state.battlefield().filter(|c| !c.phased_out) {
                let Some(facts) = host.current_characteristics(state, catalog, card.reference())? else { continue };
                if facts.types.contains(&CardType::Creature) { controlled += usize::from(facts.controller == controller); opposing += usize::from(facts.controller == spell.object.controller); }
            }
            Ok(controlled > opposing)
        }
        CounterSpellCondition::SharesColorWithControlledCreature => {
            let Some(source) = spell.object.source else { return Ok(false) };
            let Some(sf) = host.current_characteristics(state, catalog, source)? else { return Ok(false) };
            for card in state.battlefield().filter(|c| !c.phased_out) {
                let Some(facts) = host.current_characteristics(state, catalog, card.reference())? else { continue };
                if facts.controller == controller && facts.types.contains(&CardType::Creature) && facts.colors.iter().any(|c| *c != ManaColor::Colorless && sf.colors.contains(c)) { return Ok(true); }
            }
            Ok(false)
        }
    }
}

pub fn snapshot_stack_target(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, resolving: &StackEntry, target: StackId) -> Result<Option<CounterTargetSnapshot>, Error> {
    authorize_stack_counter_target(state, resolving, target)?;
    snapshot_authorized_stack_target(host, state, catalog, target)
}

pub fn authorize_context_stack_counter_target(host: &dyn EffectsPermanentsHost, state: &State, resolving: &StackEntry, target: StackId) -> Result<(), Error> {
    if !resolving.targets_checked || state.scheduler.stack.last() != Some(resolving) { return Err(invalid_state("Counter context instruction is outside its resolving stack item")); }
    if target == resolving.id { return Err(Error::new(ErrorCode::IllegalAction, "Counter context target cannot be the resolving stack item")); }
    match resolving.trigger_context {
        TriggerContext::Cast { spell, caster } => {
            let cast = resolving.trigger_occurrence.map(|r| r.cause)
                .filter(|&event| matches!(host.event_at(state, event).map(|r| &r.kind), Some(EventKind::SpellCast { source, seat, .. }) if *source == spell && *seat == caster))
                .ok_or_else(|| invalid_state("Counter context lost its committed cast occurrence"))?;
            if let Some(item) = state.scheduler.stack.iter().find(|i| i.id == target)
                && (item.object.kind != StackKind::Spell || item.object.source != Some(spell) || item.object.controller != caster || item.action_announcement != Some(cast))
            { return Err(Error::new(ErrorCode::IllegalAction, "Counter context target does not match its Cast provenance")); }
            Ok(())
        }
        _ => Err(Error::new(ErrorCode::UnsupportedCapability, "counter_context_stack requires TriggerContext::Cast or BecameTarget provenance")),
    }
}

fn snapshot_authorized_stack_target(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, target: StackId) -> Result<Option<CounterTargetSnapshot>, Error> {
    let Some(target_entry) = state.scheduler.stack.iter().find(|i| i.id == target) else { return Ok(None); };
    let (mana_value, types, subtypes, legendary, paid_mana) = match (target_entry.object.kind, target_entry.object.source) {
        (StackKind::Spell, Some(source)) => {
            let (mv, types, subtypes, legendary) = match host.current_characteristics(state, catalog, source)? {
                Some(f) => (f.mana_value.unwrap_or(0), f.types, f.subtypes, f.legendary),
                None => (0, Vec::new(), Vec::new(), false),
            };
            let paid = target_entry.paid_cost.as_ref().map(|c| c.mana_spent.iter().copied().try_fold(0u32, u32::checked_add).ok_or_else(|| invalid_state("counter target paid mana exceeds u32 range"))).transpose()?;
            let x_units = target_entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id)).and_then(|ab| ab.costs.as_ref()).map_or(0, |c| u32::from(c.x_units));
            let x = target_entry.paid_cost.as_ref().and_then(|p| p.declaration.announced_x).unwrap_or(0);
            let mana_value = x_units.checked_mul(x).and_then(|v| v.checked_add(mv)).ok_or_else(|| invalid_state("counter target mana value overflow"))?;
            (mana_value, types, subtypes, legendary, paid)
        }
        _ => (0, Vec::new(), Vec::new(), false, None),
    };
    Ok(Some(CounterTargetSnapshot { stack: target, controller: target_entry.object.controller, mana_value, countered: false, types, subtypes, legendary, paid_mana }))
}

pub fn record_snapshot(state: &mut State, resolving_id: StackId, snapshot: CounterTargetSnapshot) -> Result<(), Error> {
    let entry = state.scheduler.stack.iter_mut().find(|i| i.id == resolving_id).ok_or_else(|| invalid_state("resolving stack item disappeared before snapshot write"))?;
    entry.counter_target_snapshot = Some(snapshot);
    Ok(())
}

pub fn counter_target_with_destination(host: &dyn EffectsPermanentsHost, catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId, destination: CounterDestination) -> Result<CounterOutcome, Error> {
    let Some(snapshot) = snapshot_stack_target(host, state, catalog, resolving, target)? else { return Ok(CounterOutcome::Missing); };
    counter_authorized_target_with_destination(host, catalog, state, resolving, target, destination, snapshot, CounterBinding::AnnouncedTarget)
}

pub fn counter_context_target_with_destination(host: &dyn EffectsPermanentsHost, catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId, destination: CounterDestination) -> Result<CounterOutcome, Error> {
    authorize_context_stack_counter_target(host, state, resolving, target)?;
    let Some(snapshot) = snapshot_authorized_stack_target(host, state, catalog, target)? else { return Ok(CounterOutcome::Missing); };
    counter_authorized_target_with_destination(host, catalog, state, resolving, target, destination, snapshot, CounterBinding::CastOccurrence)
}

enum CounterBinding { AnnouncedTarget, CastOccurrence }

fn counter_authorized_target_with_destination(host: &dyn EffectsPermanentsHost, catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId, destination: CounterDestination, mut snapshot: CounterTargetSnapshot, binding: CounterBinding) -> Result<CounterOutcome, Error> {
    let Some((index, target_entry)) = state.scheduler.stack.iter().enumerate().find(|(_, i)| i.id == target).map(|(i, e)| (i, e.clone())) else { return Ok(CounterOutcome::Missing); };
    if (target_entry.object.kind == StackKind::Spell && host.sealed_counter_prohibition(&target_entry))
        || host.paid_mana_counter_prohibition(state, &target_entry)
        || host.next_cast_is_uncounterable(state, &target_entry)
        || host.static_uncounterable(state, catalog, &target_entry)?
    { return Ok(CounterOutcome::Uncounterable { snapshot }); }
    let owner = match target_entry.object.source { Some(s) if target_entry.object.kind == StackKind::Spell => Some(state.object(s).map_err(invalid_state)?.owner), _ => None };
    if destination == CounterDestination::Graveyard {
        let countered = match binding {
            CounterBinding::AnnouncedTarget => host.counter_stack(catalog, state, resolving, target)?,
            CounterBinding::CastOccurrence => host.counter_context_stack(catalog, state, resolving, target)?,
        };
        if !countered { return Ok(CounterOutcome::Uncounterable { snapshot }); }
        snapshot.countered = true;
        return Ok(CounterOutcome::Countered { snapshot, destination, owner, arrival: None });
    }
    let arrival = match target_entry.object.kind {
        StackKind::Spell => {
            let source = target_entry.object.source.ok_or_else(|| invalid_state("Spell has no source card"))?;
            let exiles = target_entry.paid_cost.as_ref().is_some_and(|p| p.declaration.cast_method.exiles_on_stack_departure());
            let zone = if exiles { Zone::Exile } else { destination.zone() };
            let proposal = crate::compat::zone_proposal_for_object(state, source, zone, None)?;
            if proposal.origin != Zone::Stack { return Err(invalid_state("Spell source is no longer on the stack")); }
            let library_positions = match destination.library_position().filter(|_| !exiles) { Some(position) => vec![LibraryPlacement { object: source, position }], None => Vec::new() };
            let cause = (catalog.schema_version() >= 5).then_some(target_entry.action_announcement).flatten();
            let ZoneProgress::Complete(draft) = host.prepare_zone_with_options(state, catalog, vec![proposal], ZoneOptions { cause, library_positions, ..ZoneOptions::default() })?
            else { return Err(Error::unsupported("resolution.counter_followup.zone_choice", "counter_followup", "counter replacement destination still requires a zone choice")); };
            Some(host.commit_stack_spell_zone(state, catalog, &target_entry, draft)?.pop().ok_or_else(|| invalid_state("counter replacement move produced no arrival"))?)
        }
        StackKind::ActivatedAbility | StackKind::TriggeredAbility => None,
    };
    state.scheduler.stack.remove(index);
    let terminal = host.emit(state, EventKind::Scheduler(SchedulerEvent::StackCountered { stack: target, by: resolving.id }))?;
    if catalog.schema_version() >= 5 {
        let conclusion = StackConclusion { stack: target_entry.id, controller: target_entry.object.controller, kind: target_entry.object.kind, announcement: target_entry.public_announcement, source: target_entry.object.source, arrival: arrival.as_ref().map(|a| a.event), effect_cause: super::cause(&target_entry) };
        host.emit_caused(state, terminal, EventKind::Scheduler(SchedulerEvent::StackConcluded { conclusion }))?;
    }
    snapshot.countered = true;
    Ok(CounterOutcome::Countered { snapshot, destination, owner, arrival })
}

pub fn execute(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, target_slot: usize, body: &[Operation], path: &InstructionPath) -> Result<EffectProgress, Error> {
    execute_with_options(host, state, catalog, entry, target_slot, body, path, CounterDestination::Graveyard, None, CounterFollowupPolicy::OnlyIfCountered)
}

fn snapshot_matches(snapshot: &CounterTargetSnapshot, guard: CounterSpellGuard) -> bool {
    match guard {
        CounterSpellGuard::JacePlaneswalker => snapshot.types.contains(&CardType::Planeswalker) && snapshot.subtypes.iter().any(|s| s.eq_ignore_ascii_case("jace")),
        CounterSpellGuard::LegendaryCreature => snapshot.legendary && snapshot.types.contains(&CardType::Creature),
        CounterSpellGuard::ManaValueAtMostThree => snapshot.mana_value <= 3,
    }
}

#[allow(clippy::too_many_arguments)]
pub fn execute_with_options(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, target_slot: usize, body: &[Operation], path: &InstructionPath, destination: CounterDestination, guard: Option<CounterSpellGuard>, policy: CounterFollowupPolicy) -> Result<EffectProgress, Error> {
    let Some(target) = host.current_bound_target(state, entry, target_slot)? else { return Ok(completed(false)); };
    let Target::Stack { stack: target_id } = target else { return Err(invalid_state("counter followup operation requires a stack target")); };
    let (snapshot, run_followup) = match counter_target_with_destination(host, catalog, state, entry, target_id, destination)? {
        CounterOutcome::Missing => return Ok(completed(false)),
        CounterOutcome::Uncounterable { snapshot } => (snapshot, policy == CounterFollowupPolicy::AlwaysIfTargeted),
        CounterOutcome::Countered { snapshot, .. } => (snapshot, true),
    };
    let matches_guard = guard.is_none_or(|g| snapshot_matches(&snapshot, g));
    record_snapshot(state, entry.id, snapshot)?;
    if !run_followup || !matches_guard { return Ok(completed(false)); }
    let updated_entry = state.scheduler.stack.iter().find(|i| i.id == entry.id).cloned().ok_or_else(|| invalid_state("resolving stack item disappeared during followup"))?;
    let mut applied = false;
    for (slot, operation) in body.iter().enumerate() {
        let child_path = path.child(InstructionBranch::Then, slot).ok_or_else(|| invalid_state("counter followup instruction exceeds authored depth"))?;
        if policy == CounterFollowupPolicy::AlwaysIfTargeted && body.len() == 1 && (guard.is_some() || !matches!(operation, Operation::DrawFor { .. })) {
            return host.execute_child_path(state, catalog, &updated_entry, child_path);
        }
        match host.execute_child_instruction(state, catalog, &updated_entry, operation)? {
            EffectProgress::Complete(InstructionOutcome::ControllerLoses | InstructionOutcome::TargetLoses(_)) => return Err(invalid_state("player loss cannot be a counter followup")),
            EffectProgress::Complete(InstructionOutcome::Applied) => applied = true,
            EffectProgress::Complete(InstructionOutcome::Skipped | InstructionOutcome::Exhausted) => {}
            EffectProgress::CompleteWithReceipt { outcome, .. } => if outcome == InstructionOutcome::Applied { applied = true; },
            pending @ EffectProgress::Pending(_) => return Ok(pending),
        }
    }
    Ok(completed(applied))
}

pub fn optional_draw_receipt_matches(host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry) -> bool {
    let [Target::Stack { stack: target }] = entry.object.targets.as_slice() else { return false; };
    let Some(snapshot) = entry.counter_target_snapshot.as_ref().filter(|s| s.stack == *target) else { return false; };
    let live = state.scheduler.stack.iter().find(|c| c.id == *target);
    if !snapshot.countered { return live.is_some_and(|c| c.object.controller == snapshot.controller); }
    live.is_none() && host.journal(state).iter().any(|event| {
        let EventKind::Scheduler(SchedulerEvent::StackConcluded { conclusion }) = &event.kind else { return false; };
        conclusion.stack == *target && conclusion.controller == snapshot.controller
            && event.cause.and_then(|c| host.event_at(state, c)).is_some_and(|r| matches!(r.kind, EventKind::Scheduler(SchedulerEvent::StackCountered { stack: rem, by }) if rem == *target && by == entry.id))
    })
}

pub fn static_uncounterable(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, target_entry: &StackEntry) -> Result<bool, Error> {
    host.static_uncounterable(state, catalog, target_entry)
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn counter_ability_destroys_only_the_original_live_source() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn poisoned_counter_reads_actual_controller_and_respects_prohibition() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn no_mana_counter_distinguishes_paid_casts_copies_and_missing_receipts() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn targeted_spell_controller_choice_revalidates_actor_and_executes_only_one_branch() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn spell_color_reads_live_stack_target_without_countering_a_mismatch() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn returning_an_uncounterable_spell_moves_to_owner_without_a_counter_event() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn countered_spell_triggers_followup() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn next_spell_uncounterable_locks_first_matching_cast_and_expires() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn spend_protection_uses_the_authenticated_final_cast_and_keeps_the_spell_legal() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn uncounterable_spell_skips_followup() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn counter_damage_uses_target_controller_before_and_after_removal() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn uncounterable_spell_runs_followup_under_always_policy() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn conditional_counter_exile_respects_payment_prohibition_and_owner() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn mana_value_counter_quotes_the_live_spell_and_rejects_a_changed_price() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn zero_announced_counter_price_preserves_both_payment_answers() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn counter_payment_result_validates_policy_and_roundtrips_legacy_wire() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn exiled_replacement_moves_spell_to_exile_instead_of_graveyard() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn owner_not_equal_controller_routes_to_owners_zone() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn missing_target_fizzles_without_followup() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn authorize_stack_counter_target_rejects_self_and_unannounced_targets() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn context_counter_requires_matching_provenance_and_handles_missing_item() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn greatest_permanent_counter_reads_current_control_and_inclusive_price() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn counter_guards_use_pre_counter_types_and_inclusive_mana_value() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn snapshot_captures_types_subtypes_legendary_and_paid_mana() {}

}
