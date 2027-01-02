//! Execute `Operation::ScheduleExtraCombat` reusing existing tap, goad,
//! temporary keyword, combat attacker, and scheduler phase-insertion hooks.

use std::collections::BTreeSet;
use super::{EffectProgress, completed, effect_error, goad};
use crate::artifacts::instruction_path::InstructionPath;
use crate::artifacts::{CardType, Catalog, ControllerRelation, ExtraCombatPhaseMode, ExtraCombatPlan, ExtraCombatRider, ExtraCombatUntapScope, Keyword};
use crate::combat::CombatEvent;
use crate::compat::CharacteristicFactsAccessExt as _;
use crate::events::{CommittedTapCause, EventKind, TriggerContext};
use crate::host::{EffectsPermanentsHost, MatchContext, Modifier};
use crate::scheduler::{ExtraCombatScheduleKind, SchedulerEvent, StackEntry, Step};
use crate::state::{ObjectRef, SeatId, State, Zone};
use crate::wire::Error;

fn turn_attacker_refs(host: &dyn EffectsPermanentsHost, state: &State, turn_sequence: u64) -> BTreeSet<ObjectRef> {
    let mut attackers = BTreeSet::new();
    let mut current_turn: Option<u64> = None;
    for row in host.journal(state) {
        match &row.kind {
            EventKind::Scheduler(SchedulerEvent::TurnBegan { number, .. }) => current_turn = Some(*number),
            EventKind::Combat(CombatEvent::AttackersDeclared { attackers: declared, .. }) if current_turn == Some(turn_sequence) => {
                for attack in declared { attackers.insert(attack.attacker); }
            }
            _ => {}
        }
    }
    attackers
}

fn collect_scope_creatures(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, controller: SeatId, scope: ExtraCombatUntapScope) -> Result<Vec<ObjectRef>, Error> {
    match scope {
        ExtraCombatUntapScope::None => Ok(Vec::new()),
        ExtraCombatUntapScope::Source => Ok(host.live_battlefield_source(state, entry).into_iter().collect()),
        ExtraCombatUntapScope::TargetCreature => Ok(host.legal_target_object(state, catalog, entry, 0)?.into_iter().collect()),
        ExtraCombatUntapScope::AttackingCreatures | ExtraCombatUntapScope::AttackingCreaturesAfterFirstMostLifeAttack => Ok(host.current_attackers(state)),
        ExtraCombatUntapScope::ControlledCreatures | ExtraCombatUntapScope::ControlledCreaturesExcludingSource => {
            let exclude_source = scope == ExtraCombatUntapScope::ControlledCreaturesExcludingSource;
            let mut objects = Vec::new();
            for card in state.battlefield().filter(|c| c.zone == Zone::Battlefield && !c.phased_out) {
                let reference = card.reference();
                if exclude_source && entry.object.source == Some(reference) { continue; }
                if host.current_characteristics(state, catalog, reference).map_err(|e| effect_error(entry, e))?.is_some_and(|f| f.controller == controller && f.has_type(CardType::Creature)) {
                    objects.push(reference);
                }
            }
            Ok(objects)
        }
        ExtraCombatUntapScope::ControlledModifiedCreatures => {
            let mut predicate = ExtraCombatPlan::modified_attack_predicate();
            predicate.controller = ControllerRelation::ContextController;
            let context = MatchContext { controller, source: entry.object.source };
            let mut objects = Vec::new();
            for card in state.battlefield().filter(|c| !c.phased_out) {
                let reference = card.reference();
                if let Some(facts) = host.current_characteristics(state, catalog, reference).map_err(|e| effect_error(entry, e))?
                    && host.matches_with_state(state, catalog, card, &facts, &predicate, context)
                { objects.push(reference); }
            }
            Ok(objects)
        }
        ExtraCombatUntapScope::EquippedCreature => {
            let TriggerContext::Attack { attacker, .. } = &entry.trigger_context else { return Err(super::invalid_state("untap requires an attack occurrence")); };
            Ok(state.object(*attacker).ok().filter(|c| c.zone == Zone::Battlefield && !c.phased_out).map(|_| *attacker).into_iter().collect())
        }
        ExtraCombatUntapScope::SourceAndControlledSamurai => {
            let mut objects = Vec::new();
            for card in state.battlefield().filter(|c| c.zone == Zone::Battlefield && !c.phased_out) {
                let reference = card.reference();
                if entry.object.source == Some(reference) { objects.push(reference); continue; }
                if host.current_characteristics(state, catalog, reference).map_err(|e| effect_error(entry, e))?.is_some_and(|f| f.controller == controller && f.subtypes.iter().any(|s| s.eq_ignore_ascii_case("samurai"))) {
                    objects.push(reference);
                }
            }
            Ok(objects)
        }
        ExtraCombatUntapScope::TurnAttackers | ExtraCombatUntapScope::ControlledTurnAttackers => {
            let declared = turn_attacker_refs(host, state, state.scheduler.turn.number);
            if declared.is_empty() { return Ok(Vec::new()); }
            let controlled_only = scope == ExtraCombatUntapScope::ControlledTurnAttackers;
            let mut objects = Vec::new();
            for card in state.battlefield().filter(|c| c.zone == Zone::Battlefield && !c.phased_out) {
                let reference = card.reference();
                if !declared.contains(&reference) { continue; }
                if host.current_characteristics(state, catalog, reference).map_err(|e| effect_error(entry, e))?.is_some_and(|f| f.has_type(CardType::Creature) && (!controlled_only || f.controller == controller)) {
                    objects.push(reference);
                }
            }
            Ok(objects)
        }
    }
}

fn collect_controlled_creatures(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, controller: SeatId) -> Result<Vec<ObjectRef>, Error> {
    collect_scope_creatures(host, state, catalog, entry, controller, ExtraCombatUntapScope::ControlledCreatures)
}

pub fn untap_turn_attackers(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog) -> Result<(), Error> {
    let declared = turn_attacker_refs(host, state, state.scheduler.turn.number);
    if declared.is_empty() { return Ok(()); }
    let mut objects = Vec::new();
    for card in state.battlefield().filter(|c| c.zone == Zone::Battlefield && !c.phased_out && c.tapped) {
        let reference = card.reference();
        if !declared.contains(&reference) { continue; }
        if host.current_characteristics(state, catalog, reference)?.is_some_and(|f| f.has_type(CardType::Creature)) { objects.push(reference); }
    }
    if !objects.is_empty() { host.commit_ordinary_taps(state, catalog, &objects, false, CommittedTapCause::Effect)?; }
    Ok(())
}

fn has_postcombat_main_begun(host: &dyn EffectsPermanentsHost, state: &State, turn_num: u64, active: SeatId) -> bool {
    let mut current_turn: Option<u64> = None;
    for row in host.journal(state) {
        match row.kind {
            EventKind::Scheduler(SchedulerEvent::TurnBegan { number, .. }) => current_turn = Some(number),
            EventKind::Scheduler(SchedulerEvent::StepBegan { active: a, step: Step::PostcombatMain }) if current_turn == Some(turn_num) && a == active => return true,
            _ => {}
        }
    }
    false
}

fn is_currently_first_postcombat_main(host: &dyn EffectsPermanentsHost, state: &State, turn_num: u64, active: SeatId) -> bool {
    if state.scheduler.turn.step != Step::PostcombatMain { return false; }
    let last_step_event = host.journal(state).iter().rev().find_map(|row| {
        matches!(row.kind, EventKind::Scheduler(SchedulerEvent::StepBegan { active: a, step: Step::PostcombatMain }) if a == active).then_some(row.id)
    });
    last_step_event.is_some_and(|id| host.is_first_postcombat_main_of_turn(state, id, turn_num, active))
}

pub fn execute(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, plan: ExtraCombatPlan) -> Result<EffectProgress, Error> {
    let controller = entry.object.controller;
    let current = &state.scheduler.turn;
    let (step, active, turn_num) = (current.step, current.active, current.number);
    let own_turn = active == controller;
    let in_main = matches!(step, Step::PrecombatMain | Step::PostcombatMain);
    let equipment_attack = matches!((plan.untap, plan.rider), (ExtraCombatUntapScope::EquippedCreature | ExtraCombatUntapScope::AttackingCreatures, ExtraCombatRider::None));
    if plan.phase_mode == ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat
        && matches!(plan.untap, ExtraCombatUntapScope::EquippedCreature | ExtraCombatUntapScope::AttackingCreatures)
        && (!step.is_combat() || (!own_turn && !equipment_attack) || !host.is_first_combat_phase_of_turn(state, turn_num, active))
    { return Ok(completed(false)); }
    if equipment_attack && plan.phase_mode == ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat {
        let TriggerContext::Attack { declaration, member, attacker, recipient } = &entry.trigger_context else { return Err(super::invalid_state("equipped attack requires a declared attacker")); };
        let sealed = host.event_at(state, *declaration).and_then(|row| match &row.kind {
            EventKind::Combat(CombatEvent::AttackersDeclared { declaration: Some(batch), .. }) => batch.members.get(*member as usize),
            _ => None,
        });
        if !sealed.is_some_and(|a| a.facts.reference == *attacker && a.recipient == *recipient && a.equipment.iter().any(|o| Some(o.equipment) == entry.object.source && o.wearer == *attacker)) {
            return Err(super::invalid_state("equipped attack differs from its declaration"));
        }
    }
    let mut changed = false;
    let scope_objects = collect_scope_creatures(host, state, catalog, entry, controller, plan.untap)?;
    let tapped_objects: Vec<_> = scope_objects.iter().copied().filter(|&r| state.object(r).is_ok_and(|c| c.tapped)).collect();
    if !tapped_objects.is_empty() {
        let emitted = if matches!(plan.untap, ExtraCombatUntapScope::Source | ExtraCombatUntapScope::TargetCreature | ExtraCombatUntapScope::ControlledModifiedCreatures) {
            host.commit_public_tap_state_snapshot(state, catalog, &tapped_objects, false)
        } else { host.commit_ordinary_taps(state, catalog, &tapped_objects, false, CommittedTapCause::Effect) }.map_err(|e| effect_error(entry, e))?;
        changed |= !emitted.is_empty();
    }
    match plan.rider {
        ExtraCombatRider::None => {}
        ExtraCombatRider::GrantTrampleLifelinkHasteUntilEndOfTurn if !scope_objects.is_empty() => {
            host.add_until_end_of_turn_set(state, catalog, &scope_objects, Modifier { keywords: vec![Keyword::Trample, Keyword::Lifelink, Keyword::Haste], ..Modifier::default() }).map_err(|e| effect_error(entry, e))?;
            changed = true;
        }
        ExtraCombatRider::GrantFirstStrikeUntilEndOfTurn if !scope_objects.is_empty() => {
            host.add_until_end_of_turn_set(state, catalog, &scope_objects, Modifier { keywords: vec![Keyword::FirstStrike], ..Modifier::default() }).map_err(|e| effect_error(entry, e))?;
            changed = true;
        }
        ExtraCombatRider::GrantFirstStrikeVigilanceUntilEndOfTurn => {
            let recipients = collect_controlled_creatures(host, state, catalog, entry, controller)?;
            if !recipients.is_empty() {
                host.add_until_end_of_turn_set(state, catalog, &recipients, Modifier { keywords: vec![Keyword::FirstStrike, Keyword::Vigilance], ..Modifier::default() }).map_err(|e| effect_error(entry, e))?;
                changed = true;
            }
        }
        ExtraCombatRider::GoadAttackingCreatures if !scope_objects.is_empty() => {
            changed |= !goad::execute_goad_many(host, state, catalog, entry, &scope_objects, false)?.goaded.is_empty();
        }
        _ => {}
    }
    let schedule_kind = match plan.phase_mode {
        ExtraCombatPhaseMode::OneCombatAfterCurrent => (in_main || step.is_combat()).then_some(ExtraCombatScheduleKind::OneCombat),
        ExtraCombatPhaseMode::OneCombatAfterCurrentOwnTurn => (own_turn && (in_main || step.is_combat())).then_some(ExtraCombatScheduleKind::OneCombat),
        ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat => ((own_turn || equipment_attack) && step.is_combat() && host.is_first_combat_phase_of_turn(state, turn_num, active)).then_some(ExtraCombatScheduleKind::OneCombat),
        ExtraCombatPhaseMode::OneCombatAfterOwnMain => (own_turn && in_main).then_some(ExtraCombatScheduleKind::OneCombat),
        ExtraCombatPhaseMode::CombatAndMainAfterMain => in_main.then_some(ExtraCombatScheduleKind::CombatAndMain),
        ExtraCombatPhaseMode::CombatAndMainAfterOwnMain => (own_turn && in_main).then_some(ExtraCombatScheduleKind::CombatAndMain),
        ExtraCombatPhaseMode::TwoCombatsAfterMainUntapTurnAttackersEachCombat => in_main.then_some(ExtraCombatScheduleKind::TwoCombatsUntapTurnAttackersEachCombat),
        ExtraCombatPhaseMode::CombatAndMainAfterFirstPostcombatMainUntapTurnAttackers => {
            let before = (matches!(step, Step::Untap | Step::Upkeep | Step::Draw | Step::PrecombatMain) || step.is_combat()) && !has_postcombat_main_begun(host, state, turn_num, active);
            (before || is_currently_first_postcombat_main(host, state, turn_num, active)).then_some(ExtraCombatScheduleKind::CombatAndMainAfterFirstPostcombatMainUntapTurnAttackers)
        }
    };
    if let Some(kind) = schedule_kind { host.schedule_extra_combat(catalog, state, entry, path, kind)?; changed = true; }
    Ok(completed(changed))
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn extra_combat_plan_validate_rejects_mismatched_riders() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn extra_combat_untaps_only_the_trigger_source_and_still_schedules_if_absent() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn v2_combat_celebrant_untaps_other_controlled_creatures_only() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn v8_genji_glove_untaps_equipped_creature_and_checks_first_combat() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn v9_karlach_untaps_attackers_grants_first_strike_and_gates_first_combat() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn v11_godo_untaps_source_and_controlled_samurai_only() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn v12_hexplate_wallbreaker_untaps_attackers_in_first_combat() {}

}
