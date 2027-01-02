//! Thin forwarding shim over `np_rules_scheduler_flows::phase_insertion`.

pub use np_rules_scheduler_flows::phase_insertion::{
    BeginningInsertionsExt, ExtraCombatAgendaExt, ExtraCombatScheduleKind, InsertedPhaseKindExt,
    PhaseBoundary, in_inserted_beginning, is_first_combat_phase_of_turn, schedule_extra_combat,
    should_untap_turn_attackers_at_beginning_combat,
};

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use super::super::{Step, TurnGrantSource};
    use crate::game::artifacts::InstructionPath;
    use crate::game::events::EventId;
    use crate::game::state::{SeatId, StackId};
    use np_rules_scheduler_flows::phase_insertion::after_skipped_combat;
    use np_rules_state_data::scheduler::phase_insertion::{
        BeginningGrant, BeginningInsertions, ExtraCombatAgenda,
    };

    #[test]
    fn two_insertions_keep_real_ordinals_and_the_same_elapsed_turn() {
        let main = PhaseBoundary {
            actor: SeatId(1),
            turn: 4,
            occurrence: 36,
            step_event: EventId(10),
        };
        let mut agenda = BeginningInsertions::after_postcombat_main(main);
        for id in [11, 12] {
            let source = TurnGrantSource {
                stack: StackId(id),
                object: None,
                instruction: InstructionPath::flat(0).unwrap(),
            };
            agenda
                .queue(
                    main,
                    Step::PostcombatMain,
                    BeginningGrant {
                        source,
                        scheduled: EventId(id),
                    },
                )
                .unwrap();
        }
        assert_eq!(
            Some(Step::Untap),
            agenda.after_step(main, Step::PostcombatMain).unwrap()
        );
        assert!(agenda.in_inserted_beginning());
        assert_eq!(EventId(12), agenda.active.as_ref().unwrap().scheduled);
        assert_eq!(None, agenda.after_step(main, Step::PostcombatMain).unwrap());
        assert_eq!(
            None,
            agenda
                .after_step(
                    PhaseBoundary {
                        occurrence: 38,
                        ..main
                    },
                    Step::Upkeep
                )
                .unwrap()
        );
        assert_eq!(
            Some(Step::Untap),
            agenda
                .after_step(
                    PhaseBoundary {
                        occurrence: 39,
                        ..main
                    },
                    Step::Draw
                )
                .unwrap()
        );
        assert_eq!(EventId(11), agenda.active.as_ref().unwrap().scheduled);
        assert_eq!(
            None,
            agenda
                .after_step(
                    PhaseBoundary {
                        occurrence: 39,
                        ..main
                    },
                    Step::Draw
                )
                .unwrap()
        );
        assert_eq!(
            Some(Step::End),
            agenda
                .after_step(
                    PhaseBoundary {
                        occurrence: 42,
                        ..main
                    },
                    Step::Draw
                )
                .unwrap()
        );
        assert!(!agenda.in_inserted_beginning());
        assert!(
            agenda
                .after_step(
                    PhaseBoundary {
                        turn: 5,
                        occurrence: 43,
                        ..main
                    },
                    Step::Untap
                )
                .is_err()
        );
    }

    #[test]
    fn skipped_inserted_combat_resumes_regular_combat() {
        let actor = SeatId(0);
        let boundary = PhaseBoundary {
            actor,
            turn: 1,
            occurrence: 1,
            step_event: EventId(1),
        };
        let mut agenda = ExtraCombatAgenda::new(1, actor, Step::PrecombatMain);
        agenda
            .apply_schedule(boundary, Step::PrecombatMain, ExtraCombatScheduleKind::OneCombat, EventId(10))
            .unwrap();
        assert_eq!(
            agenda.after_step(Step::PrecombatMain, false).unwrap(),
            Some(Step::BeginningCombat)
        );
        let mut active = Some(agenda);
        assert_eq!(after_skipped_combat(&mut active, actor, 1).unwrap(), Step::BeginningCombat);
        assert!(active.is_none());
        assert_eq!(after_skipped_combat(&mut active, actor, 1).unwrap(), Step::PostcombatMain);
    }

    #[test]
    fn aggravated_assault_in_precombat_main_returns_to_regular_combat() {
        let b = PhaseBoundary {
            actor: SeatId(0),
            turn: 1,
            occurrence: 1,
            step_event: EventId(1),
        };
        let mut agenda = ExtraCombatAgenda::new(1, SeatId(0), Step::PrecombatMain);
        agenda
            .apply_schedule(
                b,
                Step::PrecombatMain,
                ExtraCombatScheduleKind::CombatAndMain,
                EventId(10),
            )
            .unwrap();
        assert_eq!(
            agenda.after_step(Step::PrecombatMain, false).unwrap(),
            Some(Step::BeginningCombat)
        );
        assert_eq!(
            agenda.after_step(Step::EndCombat, false).unwrap(),
            Some(Step::PostcombatMain)
        );
        assert_eq!(
            agenda.after_step(Step::PostcombatMain, false).unwrap(),
            Some(Step::BeginningCombat)
        );
        assert!(agenda.is_done());
    }

    #[test]
    fn full_throttle_in_postcombat_main_runs_two_combats_with_untap_then_end() {
        let b = PhaseBoundary {
            actor: SeatId(0),
            turn: 2,
            occurrence: 10,
            step_event: EventId(2),
        };
        let mut agenda = ExtraCombatAgenda::new(2, SeatId(0), Step::PostcombatMain);
        agenda
            .apply_schedule(
                b,
                Step::PostcombatMain,
                ExtraCombatScheduleKind::TwoCombatsUntapTurnAttackersEachCombat,
                EventId(11),
            )
            .unwrap();
        assert_eq!(
            agenda.after_step(Step::PostcombatMain, true).unwrap(),
            Some(Step::BeginningCombat)
        );
        assert!(agenda.needs_turn_attacker_untap());
        assert_eq!(
            agenda.after_step(Step::EndCombat, false).unwrap(),
            Some(Step::BeginningCombat)
        );
        assert!(agenda.needs_turn_attacker_untap());
        assert_eq!(
            agenda.after_step(Step::EndCombat, false).unwrap(),
            Some(Step::End)
        );
        assert!(agenda.untap_turn_attackers_each_combat);
    }

    #[test]
    fn deferred_combats_preserve_grants_and_newer_main_insertions_run_first() {
        let actor = SeatId(0);
        let boundary = PhaseBoundary { actor, turn: 2, occurrence: 3, step_event: EventId(3) };
        let mut agenda = ExtraCombatAgenda::new(2, actor, Step::PostcombatMain);
        let delayed = ExtraCombatScheduleKind::CombatAndMainAfterFirstPostcombatMainUntapTurnAttackers;
        for id in [4, 5] {
            agenda.apply_schedule(boundary, Step::Upkeep, delayed, EventId(id)).unwrap();
        }
        let mut corrupt = agenda.clone();
        corrupt.after_first_postcombat_event = None;
        assert!(corrupt.after_step(Step::PostcombatMain, true).is_err());
        let mut mismatched = agenda.clone();
        mismatched.earlier_postcombat_events.clear();
        assert!(mismatched.after_step(Step::PostcombatMain, true).is_err());

        agenda.apply_schedule(
            PhaseBoundary { occurrence: 9, step_event: EventId(12), ..boundary },
            Step::PostcombatMain, ExtraCombatScheduleKind::OneCombat, EventId(13),
        ).unwrap();
        assert_eq!(agenda.after_step(Step::PostcombatMain, true).unwrap(), Some(Step::BeginningCombat));
        assert_eq!(agenda.active.as_ref().unwrap().scheduled, EventId(13));
        assert!(!agenda.needs_turn_attacker_untap());
        assert_eq!(agenda.after_step(Step::EndCombat, false).unwrap(), Some(Step::BeginningCombat));
        for id in [5, 4] {
            assert_eq!(agenda.active.as_ref().unwrap().scheduled, EventId(id));
            assert!(agenda.needs_turn_attacker_untap());
            assert_eq!(agenda.after_step(Step::EndCombat, false).unwrap(), Some(Step::PostcombatMain));
            let next = if id == 5 { Step::BeginningCombat } else { Step::End };
            assert_eq!(agenda.after_step(Step::PostcombatMain, false).unwrap(), Some(next));
        }
        assert!(agenda.is_done());
    }

    #[test]
    fn world_at_war_in_precombat_main_waits_for_first_postcombat_main() {
        let b = PhaseBoundary {
            actor: SeatId(0),
            turn: 3,
            occurrence: 20,
            step_event: EventId(3),
        };
        let mut agenda = ExtraCombatAgenda::new(3, SeatId(0), Step::PostcombatMain);
        agenda
            .apply_schedule(
                b,
                Step::PrecombatMain,
                ExtraCombatScheduleKind::CombatAndMainAfterFirstPostcombatMainUntapTurnAttackers,
                EventId(12),
            )
            .unwrap();
        assert_eq!(
            agenda.after_step(Step::PrecombatMain, false).unwrap(),
            None
        );
        assert_eq!(agenda.after_step(Step::EndCombat, false).unwrap(), None);
        assert_eq!(
            agenda.after_step(Step::PostcombatMain, true).unwrap(),
            Some(Step::BeginningCombat)
        );
        assert!(agenda.needs_turn_attacker_untap());
        assert_eq!(
            agenda.after_step(Step::EndCombat, false).unwrap(),
            Some(Step::PostcombatMain)
        );
        assert_eq!(
            agenda.after_step(Step::PostcombatMain, false).unwrap(),
            Some(Step::End)
        );
        assert!(agenda.is_done());
    }

    #[test]
    fn lifo_extra_combats_during_combat_resume_postcombat_main() {
        let b = PhaseBoundary {
            actor: SeatId(0),
            turn: 4,
            occurrence: 30,
            step_event: EventId(4),
        };
        let mut agenda = ExtraCombatAgenda::new(4, SeatId(0), Step::EndCombat);
        agenda
            .apply_schedule(
                b,
                Step::DeclareBlockers,
                ExtraCombatScheduleKind::OneCombat,
                EventId(13),
            )
            .unwrap();
        assert_eq!(
            agenda.after_step(Step::EndCombat, false).unwrap(),
            Some(Step::BeginningCombat)
        );
        assert_eq!(agenda.after_step(Step::EndCombat, false).unwrap(), None);
        assert!(agenda.is_done());
    }
}
