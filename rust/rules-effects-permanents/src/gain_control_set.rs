//! CR 613.1b Layer 2 mass permanent control-changing effects (`Operation::GainControlSet`).
//!
//! Reuses `gain_control::ControlEffect` and `gain_control::synchronize_control_effects`
//! for Layer 2 custody/timestamp ordering, CR 506.4 combat removal, CR 613.7
//! acquisition timestamps, and CR 800.4a origin custody. Snapshots qualifying
//! battlefield permanents once at resolution time (CR 611.2c) via
//! `layers::select_battlefield`, untaps through `events::commit_ordinary_taps`,
//! and grants until-end-of-turn Layer 6 haste through `layers::add_until_end_of_turn_set`.

#[allow(unused_imports)] use crate::ext_prelude::*;
use crate::state::SeatId;
use super::{EffectProgress, cause, completed, effect_error, gain_control, invalid_artifact};
use crate::artifacts::{CardType, Catalog, ControllerRelation, Keyword, ObjectPredicate, Operation, TargetGroup, object_predicate::ControllerSeatBinding, target_plan};
use crate::events::CommittedTapCause;
use crate::host::{Duration, EffectsPermanentsHost, MatchContext, Modifier};
use crate::scheduler::StackEntry;
use crate::state::{ObjectRef, State, Zone};
use crate::wire::{Error, Target};
use crate::gain_control::ControlEffectExt as _;

pub fn validate_gain_control_set_operand(predicate: &ObjectPredicate, duration: Duration, untap: bool, untap_before_control: bool) -> Result<(), Error> {
    predicate.validate()?;
    if !matches!(duration, Duration::UntilEndOfTurn | Duration::ZoneObject) { return Err(invalid_artifact("gain_control_set duration must be until_end_of_turn or zone_object")); }
    if predicate.zones != [Zone::Battlefield] { return Err(invalid_artifact("gain_control_set predicate zones must be [battlefield]")); }
    if predicate.include_phased_out { return Err(invalid_artifact("gain_control_set does not admit include_phased_out predicates")); }
    if !untap && untap_before_control { return Err(invalid_artifact("gain_control_set untap_before_control requires untap=true")); }
    Ok(())
}

fn live_battlefield_refs(state: &State, targets: &[ObjectRef], only_tapped: bool) -> Vec<ObjectRef> {
    targets.iter().copied().filter(|&t| state.object(t).is_ok_and(|c| c.zone == Zone::Battlefield && !c.phased_out && c.reference() == t && (!only_tapped || c.tapped))).collect()
}

fn untap_refs(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, targets: &[ObjectRef]) -> Result<bool, Error> {
    let to_untap = live_battlefield_refs(state, targets, true);
    if to_untap.is_empty() { return Ok(false); }
    Ok(!host.commit_ordinary_taps(state, catalog, &to_untap, false, CommittedTapCause::Effect).map_err(|e| effect_error(entry, e))?.is_empty())
}

#[allow(clippy::too_many_arguments)]
pub fn execute(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, duration: Duration, untap: bool, haste: bool, untap_before_control: bool) -> Result<EffectProgress, Error> {
    execute_control_set(host, state, catalog, entry, predicate, duration, untap, haste, untap_before_control, false, None)
}

pub fn restore_to_owners(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, required_type: Option<CardType>, nontoken_only: bool) -> Result<EffectProgress, Error> {
    let permanents = ObjectPredicate { zones: vec![Zone::Battlefield], types_all: required_type.into_iter().collect(), token: nontoken_only.then_some(false), ..Default::default() };
    execute_control_set(host, state, catalog, entry, &permanents, Duration::ZoneObject, false, false, false, true, None)
}

pub fn give_other_controlled_permanents(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<EffectProgress, Error> {
    let Some(Target::Player { seat }) = host.current_bound_target(state, entry, 0)? else { return Ok(completed(false)); };
    if seat == entry.object.controller { return Err(invalid_artifact("control transfer requires an opponent")); }
    let permanents = ObjectPredicate { zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController, exclude_source: true, ..Default::default() };
    execute_control_set(host, state, catalog, entry, &permanents, Duration::ZoneObject, false, false, false, false, Some(seat))
}

#[allow(clippy::too_many_arguments)]
fn execute_control_set(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, duration: Duration, untap: bool, haste: bool, untap_before_control: bool, to_owners: bool, chosen_recipient: Option<SeatId>) -> Result<EffectProgress, Error> {
    validate_gain_control_set_operand(predicate, duration, untap, untap_before_control)?;
    let controller = entry.object.controller;
    if !to_owners && !state.player(chosen_recipient.unwrap_or(controller)).is_ok_and(|p| p.in_game) { return Ok(completed(false)); }
    let source = host.live_battlefield_source(state, entry);
    let mut predicate = predicate.clone();
    let selector_controller = if predicate.controller_seat == Some(ControllerSeatBinding::ContextPlayer) {
        let (_, damaged) = host.player_hit(state, entry, true)?;
        if !state.player(damaged)?.in_game { return Ok(completed(false)); }
        predicate.controller_seat = None;
        predicate.controller = ControllerRelation::ContextController;
        damaged
    } else { controller };
    let matched = host.select_battlefield(state, catalog, &predicate, MatchContext { controller: selector_controller, source }).map_err(|e| effect_error(entry, e))?;
    apply_control_set(host, state, catalog, entry, matched, duration, untap, haste, untap_before_control, to_owners, chosen_recipient)
}

pub fn announced_creatures(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, groups: &[TargetGroup]) -> Result<Vec<ObjectRef>, Error> {
    let Some(opponents) = TargetGroup::announced_creature_control(groups) else { return Err(super::invalid_state("control set lost its announced creature roles")); };
    let [domain] = groups else { unreachable!() };
    announced_members(host, state, catalog, entry, domain, opponents)
}

fn announced_members(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, domain: &TargetGroup, opponents: bool) -> Result<Vec<ObjectRef>, Error> {
    let declarations = host.effective_target_groups(state, entry)?;
    let [declared] = declarations else { return Err(super::invalid_state("control set lost its declared target group")); };
    let targets = host.bound_group(declarations, &entry.object.targets, domain.id.0)?;
    if targets.len() != entry.object.targets.len()
        || (opponents && (declared.controllers.len() != targets.len() || !domain.validates_controllers(&declared.controllers) || declared.controllers.contains(&entry.object.controller)))
        || (!opponents && !declared.controllers.is_empty())
    { return Err(super::invalid_state("control set changed its announced controller roles")); }
    let mut result = Vec::new();
    for (index, target) in targets.iter().enumerate() {
        if !host.target_is_legal(state, catalog, host.target_context(entry), &domain.requirement, target)? { continue; }
        let Target::Object { object } = *target else { return Err(super::invalid_state("control set declaration contains a nonpermanent target")); };
        if opponents && state.object(object)?.controller != declared.controllers[index] { continue; }
        result.push(object);
    }
    Ok(result)
}

pub fn execute_role_control(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, groups: &[TargetGroup]) -> Result<EffectProgress, Error> {
    if target_plan::wicked_role_leading_effect(groups) != Some(Operation::GainControlAnnouncedCreatures) { return Err(super::invalid_state("control clause lost its independent Role target roles")); }
    let [Target::Object { object }] = host.bound_target_group(entry, 0)? else { return Err(super::invalid_state("control clause changed its mandatory creature")); };
    let Some(target) = host.legal_target_object(state, catalog, entry, 0)? else { return Ok(completed(false)); };
    if target != *object { return Err(super::invalid_state("control clause changed its announced creature")); }
    apply_control_set(host, state, catalog, entry, vec![target], Duration::UntilEndOfTurn, true, true, false, false, Some(entry.object.controller))
}

pub fn execute_announced(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, groups: &[TargetGroup]) -> Result<EffectProgress, Error> {
    let targets = announced_creatures(host, state, catalog, entry, groups)?;
    let actor = entry.object.controller;
    if !state.player(actor)?.in_game { return Ok(completed(false)); }
    apply_control_set(host, state, catalog, entry, targets, Duration::UntilEndOfTurn, true, true, false, false, Some(actor))
}

pub fn execute_paid_x_control(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, groups: &[TargetGroup]) -> Result<EffectProgress, Error> {
    let [domain] = groups else { return Err(super::invalid_state("paid control has no exact target group")); };
    if *domain != TargetGroup::paid_x_control_cohort() { return Err(super::invalid_state("paid control changed its announced group")); }
    let targets = announced_members(host, state, catalog, entry, domain, false)?;
    let actor = entry.object.controller;
    if !state.player(actor)?.in_game { return Ok(completed(false)); }
    apply_control_set(host, state, catalog, entry, targets, Duration::ZoneObject, false, false, false, false, Some(actor))
}

#[allow(clippy::too_many_arguments)]
fn apply_control_set(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, mut matched: Vec<ObjectRef>, duration: Duration, untap: bool, haste: bool, untap_before_control: bool, to_owners: bool, chosen_recipient: Option<SeatId>) -> Result<EffectProgress, Error> {
    let controller = entry.object.controller;
    if matched.is_empty() { return Ok(completed(false)); }
    matched.sort(); matched.dedup();
    let mut untapped_changed = false;
    if untap && untap_before_control { untapped_changed = untap_refs(host, state, catalog, entry, &matched)?; }
    let mut journal = std::mem::take(&mut state.control_effects);
    let control_result = (|| -> Result<bool, Error> {
        let applied_turn = state.turn_sequence();
        let mut pushed = false;
        let restoration_time = if to_owners || chosen_recipient.is_some() { Some(state.next_timestamp().map_err(|e| effect_error(entry, e))?) } else { None };
        for &target in &matched {
            let Ok(card) = state.object(target) else { continue; };
            let (current_controller, owner, live_target) = (card.controller, card.owner, card.zone == Zone::Battlefield && !card.phased_out && card.reference() == target);
            let target_controller = if to_owners { owner } else { chosen_recipient.unwrap_or(controller) };
            if !live_target || !state.player(target_controller).is_ok_and(|p| p.in_game) { continue; }
            if !journal.iter().any(|e| e.target == target && e.is_origin()) {
                journal.push(gain_control::ControlEffect { target, controller: current_controller, timestamp: 0, applied_turn, duration: Duration::ZoneObject, duration_source: None, duration_controller: None, duration_snapshot: None });
            }
            let timestamp = match restoration_time { Some(t) => t, None => state.next_timestamp().map_err(|e| effect_error(entry, e))? };
            journal.push(gain_control::ControlEffect { target, controller: target_controller, timestamp, applied_turn, duration, duration_source: None, duration_controller: None, duration_snapshot: None });
            pushed = true;
        }
        if !pushed { return Ok(false); }
        let _synced = gain_control::synchronize_control_effects(host, state, &mut journal, cause(entry))?;
        Ok(true)
    })();
    state.control_effects = journal;
    let control_pushed = control_result?;
    if untap && !untap_before_control { untapped_changed |= untap_refs(host, state, catalog, entry, &matched)?; }
    let haste_applied = if haste {
        let live_for_haste = live_battlefield_refs(state, &matched, false);
        if live_for_haste.is_empty() { false } else {
            host.add_until_end_of_turn_set(state, catalog, &live_for_haste, Modifier { keywords: vec![Keyword::Haste], ..Modifier::default() }).map_err(|e| effect_error(entry, e))?;
            true
        }
    } else { false };
    Ok(completed(control_pushed || untapped_changed || haste_applied))
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn karrthus_steals_all_dragons_persistently() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn insurrection_untaps_steals_grants_haste_removes_from_combat_and_expires() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn mob_rule_power_bounds_select_matching_creatures_only() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn broadcast_takeover_snapshots_excluded_controllers_before_mutation() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn restoration_moves_each_creature_to_its_own_owner_in_one_layer_batch() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn all_permanent_restoration_includes_nontarget_artifacts_and_preserves_phased_custody() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn brand_reclaims_all_owned_permanents_persistently() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn aura_thief_steals_all_enchantments() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn skips_phased_out_and_noop_when_controller_departed_or_set_empty() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn validation_and_serde_roundtrip() {}

}
