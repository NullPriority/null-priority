//! Execute `Operation::ScheduleExtraCombat` reusing existing tap, goad,
//! temporary keyword, combat attacker, and scheduler phase-insertion hooks.

use std::collections::BTreeSet;

use super::{EffectProgress, completed, effect_error, goad};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::{
    CardType, Catalog, ExtraCombatPhaseMode, ExtraCombatPlan, ExtraCombatRider,
    ExtraCombatUntapScope, Keyword,
};
use crate::game::combat::{self, CombatEvent};
use crate::game::events::{self, EventKind};
use crate::game::layers::{self, Modifier};
use crate::game::scheduler::{self, ExtraCombatScheduleKind, StackEntry, Step};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::Error;

/// Collect every `ObjectRef` declared as an attacker during `turn_sequence`
/// from the committed event journal.
fn turn_attacker_refs(state: &State, turn_sequence: u64) -> BTreeSet<ObjectRef> {
    let mut attackers = BTreeSet::new();
    let mut current_turn: Option<u64> = None;
    for row in events::journal(state) {
        match &row.kind {
            EventKind::Scheduler(scheduler::SchedulerEvent::TurnBegan { number, .. }) => {
                current_turn = Some(*number);
            }
            EventKind::Combat(CombatEvent::AttackersDeclared {
                attackers: declared,
                ..
            }) if current_turn == Some(turn_sequence) => {
                for attack in declared {
                    attackers.insert(attack.attacker);
                }
            }
            _ => {}
        }
    }
    attackers
}

/// Collect live, phased-in, face-up battlefield creatures matching `scope`.
fn collect_scope_creatures(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    controller: SeatId,
    scope: ExtraCombatUntapScope,
) -> Result<Vec<ObjectRef>, Error> {
    match scope {
        ExtraCombatUntapScope::None => Ok(Vec::new()),
        ExtraCombatUntapScope::AttackingCreatures => {
            Ok(combat::current_attackers(state).collect())
        }
        ExtraCombatUntapScope::ControlledCreatures => {
            let mut objects = Vec::new();
            for card in state.battlefield() {
                if card.zone != Zone::Battlefield || card.phased_out || card.face_down {
                    continue;
                }
                let reference = card.reference();
                let Some(facts) = layers::current_characteristics(state, catalog, reference)
                    .map_err(|error| effect_error(entry, error))?
                else {
                    continue;
                };
                if facts.controller == controller && facts.has_type(CardType::Creature) {
                    objects.push(reference);
                }
            }
            Ok(objects)
        }
        ExtraCombatUntapScope::TurnAttackers | ExtraCombatUntapScope::ControlledTurnAttackers => {
            let turn_num = scheduler::turn(state).number;
            let declared = turn_attacker_refs(state, turn_num);
            if declared.is_empty() {
                return Ok(Vec::new());
            }
            let controlled_only = scope == ExtraCombatUntapScope::ControlledTurnAttackers;
            let mut objects = Vec::new();
            for card in state.battlefield() {
                if card.zone != Zone::Battlefield || card.phased_out || card.face_down {
                    continue;
                }
                let reference = card.reference();
                if !declared.contains(&reference) {
                    continue;
                }
                let Some(facts) = layers::current_characteristics(state, catalog, reference)
                    .map_err(|error| effect_error(entry, error))?
                else {
                    continue;
                };
                if facts.has_type(CardType::Creature)
                    && (!controlled_only || facts.controller == controller)
                {
                    objects.push(reference);
                }
            }
            Ok(objects)
        }
    }
}

/// Collect live battlefield creatures currently controlled by `controller` for
/// keyword riders that do not perform an untap (Response // Resurgence).
fn collect_controlled_creatures(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    controller: SeatId,
) -> Result<Vec<ObjectRef>, Error> {
    collect_scope_creatures(
        state,
        catalog,
        entry,
        controller,
        ExtraCombatUntapScope::ControlledCreatures,
    )
}

/// Untap all live tapped battlefield creatures that were declared as attackers
/// earlier this turn (called at `Step::BeginningCombat` for Full Throttle and
/// World at War).
pub(crate) fn untap_turn_attackers(state: &mut State, catalog: &Catalog) -> Result<(), Error> {
    let turn_num = scheduler::turn(state).number;
    let declared = turn_attacker_refs(state, turn_num);
    if declared.is_empty() {
        return Ok(());
    }
    let mut objects = Vec::new();
    for card in state.battlefield() {
        if card.zone != Zone::Battlefield || card.phased_out || card.face_down || !card.tapped {
            continue;
        }
        let reference = card.reference();
        if !declared.contains(&reference) {
            continue;
        }
        let Some(facts) = layers::current_characteristics(state, catalog, reference)? else {
            continue;
        };
        if facts.has_type(CardType::Creature) {
            objects.push(reference);
        }
    }
    if !objects.is_empty() {
        events::commit_ordinary_taps(
            state,
            catalog,
            &objects,
            false,
            events::CommittedTapCause::Effect,
        )?;
    }
    Ok(())
}

/// Returns whether a `Step::PostcombatMain` has already begun during `turn_num`.
fn has_postcombat_main_begun(state: &State, turn_num: u64, active: SeatId) -> bool {
    let mut current_turn: Option<u64> = None;
    for row in events::journal(state) {
        match row.kind {
            EventKind::Scheduler(scheduler::SchedulerEvent::TurnBegan { number, .. }) => {
                current_turn = Some(number);
            }
            EventKind::Scheduler(scheduler::SchedulerEvent::StepBegan {
                active: step_active,
                step: Step::PostcombatMain,
            }) if current_turn == Some(turn_num) && step_active == active => {
                return true;
            }
            _ => {}
        }
    }
    false
}

/// Returns whether the current step is the first `Step::PostcombatMain` of
/// `turn_num`.
fn is_currently_first_postcombat_main(state: &State, turn_num: u64, active: SeatId) -> bool {
    if scheduler::turn(state).step != Step::PostcombatMain {
        return false;
    }
    let last_step_event = events::journal(state).iter().rev().find_map(|row| {
        matches!(
            row.kind,
            EventKind::Scheduler(scheduler::SchedulerEvent::StepBegan {
                active: step_active,
                step: Step::PostcombatMain,
            }) if step_active == active
        )
        .then_some(row.id)
    });
    last_step_event.is_some_and(|event_id| {
        events::subscriptions::is_first_postcombat_main_of_turn(
            state, event_id, turn_num, active,
        )
    })
}

pub(super) fn execute(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    plan: ExtraCombatPlan,
) -> Result<EffectProgress, Error> {
    let controller = entry.object.controller;
    let current = scheduler::turn(state);
    let step = current.step;
    let active = current.active;
    let turn_num = current.number;
    let own_turn = active == controller;
    let in_main = matches!(step, Step::PrecombatMain | Step::PostcombatMain);

    let mut changed = false;

    // 1. Snapshot recipients before untapping (important for attacking-creature riders).
    let scope_objects = collect_scope_creatures(state, catalog, entry, controller, plan.untap)?;
    let tapped_objects: Vec<ObjectRef> = scope_objects
        .iter()
        .copied()
        .filter(|&reference| state.object(reference).is_ok_and(|card| card.tapped))
        .collect();

    if !tapped_objects.is_empty() {
        let emitted = events::commit_ordinary_taps(
            state,
            catalog,
            &tapped_objects,
            false,
            events::CommittedTapCause::Effect,
        )
        .map_err(|error| effect_error(entry, error))?;
        changed |= !emitted.is_empty();
    }

    // 2. Apply rider effects to the matched creature set.
    match plan.rider {
        ExtraCombatRider::None => {}
        ExtraCombatRider::GrantTrampleLifelinkHasteUntilEndOfTurn => {
            if !scope_objects.is_empty() {
                let modifier = Modifier {
                    power: 0,
                    toughness: 0,
                    keywords: vec![Keyword::Trample, Keyword::Lifelink, Keyword::Haste],
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                    granted_abilities: Vec::new(),
                };
                layers::add_until_end_of_turn_set(state, catalog, &scope_objects, modifier)
                    .map_err(|error| effect_error(entry, error))?;
                changed = true;
            }
        }
        ExtraCombatRider::GrantFirstStrikeVigilanceUntilEndOfTurn => {
            let recipients = collect_controlled_creatures(state, catalog, entry, controller)?;
            if !recipients.is_empty() {
                let modifier = Modifier {
                    power: 0,
                    toughness: 0,
                    keywords: vec![Keyword::FirstStrike, Keyword::Vigilance],
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                    granted_abilities: Vec::new(),
                };
                layers::add_until_end_of_turn_set(state, catalog, &recipients, modifier)
                    .map_err(|error| effect_error(entry, error))?;
                changed = true;
            }
        }
        ExtraCombatRider::GoadAttackingCreatures => {
            if !scope_objects.is_empty() {
                let batch = goad::execute_goad_many(state, catalog, entry, &scope_objects, false)?;
                changed |= !batch.goaded.is_empty();
            }
        }
    }

    // 3. Schedule phase insertion if the timing condition holds.
    let schedule_kind = match plan.phase_mode {
        ExtraCombatPhaseMode::OneCombatAfterCurrent => {
            (in_main || step.is_combat()).then_some(ExtraCombatScheduleKind::OneCombat)
        }
        ExtraCombatPhaseMode::OneCombatAfterCurrentOwnTurn => {
            (own_turn && (in_main || step.is_combat()))
                .then_some(ExtraCombatScheduleKind::OneCombat)
        }
        ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat => {
            (own_turn
                && step.is_combat()
                && scheduler::is_first_combat_phase_of_turn(state, turn_num, active))
            .then_some(ExtraCombatScheduleKind::OneCombat)
        }
        ExtraCombatPhaseMode::OneCombatAfterOwnMain => {
            (own_turn && in_main).then_some(ExtraCombatScheduleKind::OneCombat)
        }
        ExtraCombatPhaseMode::CombatAndMainAfterMain => {
            in_main.then_some(ExtraCombatScheduleKind::CombatAndMain)
        }
        ExtraCombatPhaseMode::CombatAndMainAfterOwnMain => {
            (own_turn && in_main).then_some(ExtraCombatScheduleKind::CombatAndMain)
        }
        ExtraCombatPhaseMode::TwoCombatsAfterMainUntapTurnAttackersEachCombat => in_main
            .then_some(ExtraCombatScheduleKind::TwoCombatsUntapTurnAttackersEachCombat),
        ExtraCombatPhaseMode::CombatAndMainAfterFirstPostcombatMainUntapTurnAttackers => {
            let before_first_postcombat = matches!(step, Step::PrecombatMain)
                || (step.is_combat() && !has_postcombat_main_begun(state, turn_num, active));
            let in_first_postcombat =
                is_currently_first_postcombat_main(state, turn_num, active);
            (before_first_postcombat || in_first_postcombat).then_some(
                ExtraCombatScheduleKind::CombatAndMainAfterFirstPostcombatMainUntapTurnAttackers,
            )
        }
    };

    if let Some(kind) = schedule_kind {
        scheduler::schedule_extra_combat(catalog, state, entry, path, kind)?;
        changed = true;
    }

    Ok(completed(changed))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn extra_combat_plan_validate_rejects_mismatched_riders() {
        let valid_najeela = ExtraCombatPlan {
            untap: ExtraCombatUntapScope::AttackingCreatures,
            phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
            rider: ExtraCombatRider::GrantTrampleLifelinkHasteUntilEndOfTurn,
        };
        assert!(valid_najeela.validate().is_ok());

        let valid_resurgence = ExtraCombatPlan {
            untap: ExtraCombatUntapScope::None,
            phase_mode: ExtraCombatPhaseMode::CombatAndMainAfterOwnMain,
            rider: ExtraCombatRider::GrantFirstStrikeVigilanceUntilEndOfTurn,
        };
        assert!(valid_resurgence.validate().is_ok());

        let bad_goad = ExtraCombatPlan {
            untap: ExtraCombatUntapScope::ControlledCreatures,
            phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
            rider: ExtraCombatRider::GoadAttackingCreatures,
        };
        assert!(bad_goad.validate().is_err());

        let bad_resurgence = ExtraCombatPlan {
            untap: ExtraCombatUntapScope::ControlledCreatures,
            phase_mode: ExtraCombatPhaseMode::CombatAndMainAfterOwnMain,
            rider: ExtraCombatRider::GrantFirstStrikeVigilanceUntilEndOfTurn,
        };
        assert!(bad_resurgence.validate().is_err());
    }
}
