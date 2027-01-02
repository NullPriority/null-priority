//! Thin forwarding shim over `np_rules_scheduler_flows::turn_agenda`.

pub use np_rules_scheduler_flows::turn_agenda::{
    BoundarySkipEntry, BoundarySkipEntryExt, BoundarySkipQueue, BoundarySkipQueueExt,
    DelayedCleanupKind, DelayedCleanupKindTurnAgendaExt, OptionalUntapPlan, OptionalUntapSource,
    ScheduledEndCleanupQueue, ScheduledEndCleanupQueueExt, SkippableBoundary, TurnAgendaExt,
    TurnEntry, TurnEntryExt, TurnEntryId, TurnGrantSource, TurnSkipResumeKind,
};

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use super::super::Direction;
    use crate::game::artifacts::InstructionPath;
    use crate::game::events::EventId;
    use crate::game::state::{ObjectRef, SeatId, StackId};
    use np_rules_scheduler_flows::turn_agenda::TurnBoundary;
    use np_rules_state_data::scheduler::turn_agenda::TurnAgenda;

    fn source(id: u64) -> TurnGrantSource {
        TurnGrantSource {
            stack: StackId(id),
            object: None,
            instruction: InstructionPath::flat(0).unwrap(),
        }
    }

    fn schedule_extra(agenda: &mut TurnAgenda, seat: SeatId, event: u64, turn: u64) -> TurnEntry {
        let planned = agenda
            .prepare_extra(seat, source(event), turn, |_| true)
            .unwrap();
        agenda.commit_extra(planned, EventId(event)).unwrap()
    }

    #[test]
    fn scoped_combat_skip_binds_only_the_recipients_next_actual_turn() {
        use crate::game::artifacts::instruction::TurnSkipScope;
        let [a, b] = [SeatId(0), SeatId(1)];
        let mut agenda = TurnAgenda::from_ordinary(a, 1, EventId(1), EventId(2)).unwrap();
        let combat = SkippableBoundary::CombatPhase;
        let id = agenda
            .schedule_scoped_combat_skip(b, TurnSkipScope::AllOfNextTurn, 1, Some(source(3)), |_| true)
            .unwrap();
        agenda.note_turn_began(a, 2);
        assert_eq!(agenda.consume_scheduled_boundary_skip(a, combat, 2).unwrap(), None);
        agenda.note_turn_began(b, 3);
        for _ in 0..2 {
            assert_eq!(agenda.consume_scheduled_boundary_skip(b, combat, 3).unwrap(), Some(id));
        }
        agenda.note_turn_began(b, 4);
        assert_eq!(agenda.consume_scheduled_boundary_skip(b, combat, 4).unwrap(), None);
    }

    #[test]
    fn competing_boundary_skips_leave_both_grants_pending() {
        let a = SeatId(0);
        let mut agenda = TurnAgenda::from_ordinary(a, 1, EventId(1), EventId(2)).unwrap();
        let draw = SkippableBoundary::DrawStep;
        for id in 3..=4 {
            agenda.schedule_boundary_skip(a, draw, 1, Some(source(id)), |_| true).unwrap();
        }
        let before = agenda.clone();
        assert!(agenda.consume_scheduled_boundary_skip(a, draw, 1).is_err());
        assert_eq!(agenda, before);
    }

    #[test]
    fn boundary_skip_queue_tracks_competing_skips_and_optional_untaps() {
        let [a, b] = [SeatId(0), SeatId(1)];
        let mut queue = BoundarySkipQueue::default();
        let first = queue
            .schedule(a, SkippableBoundary::DrawStep, 2, Some(source(1)), |_| true)
            .unwrap();
        let second = queue
            .schedule(a, SkippableBoundary::DrawStep, 1, None, |_| true)
            .unwrap();
        queue
            .schedule(b, SkippableBoundary::NextTurn, 1, None, |_| true)
            .unwrap();
        assert!(queue.has_competing_choices(a, SkippableBoundary::DrawStep));
        assert_eq!(
            TurnSkipResumeKind::for_boundary(SkippableBoundary::DrawStep).tag(),
            "turn_boundary_skip"
        );
        assert_eq!(
            TurnSkipResumeKind::for_boundary(SkippableBoundary::NextTurn).tag(),
            "turn_start_skip"
        );
        assert_eq!(
            SkippableBoundary::CombatPhase.skip_target_step(),
            Some(super::super::Step::PostcombatMain)
        );
        assert!(SkippableBoundary::CombatPhase.matches_step(super::super::Step::DeclareAttackers));
        assert_eq!(SkippableBoundary::NextTurn.skip_target_step(), None);

        let consumed = queue.consume(second, a, SkippableBoundary::DrawStep).unwrap();
        assert_eq!(consumed.id, second);
        assert!(!queue.has_competing_choices(a, SkippableBoundary::DrawStep));
        queue.consume(first, a, SkippableBoundary::DrawStep).unwrap();
        assert_eq!(queue.pending_for(a, SkippableBoundary::DrawStep).len(), 1);
        assert_eq!(queue.retire_owner(b).len(), 1);
        queue.validate(|_| true).unwrap();

        let obj_keep = ObjectRef {
            id: crate::game::state::ObjectId(1),
            incarnation: 0,
        };
        let obj_untap = ObjectRef {
            id: crate::game::state::ObjectId(2),
            incarnation: 0,
        };
        let mut plan = OptionalUntapPlan::new(a, 5);
        plan.record(OptionalUntapSource {
            object: obj_keep,
            controller: a,
            stays_tapped: true,
            ability: None,
        })
        .unwrap();
        assert!(
            plan.record(OptionalUntapSource {
                object: obj_keep,
                controller: a,
                stays_tapped: false,
                ability: None,
            })
            .is_err()
        );
        assert_eq!(plan.filter_untapping([obj_keep, obj_untap]), vec![obj_untap]);
        plan.validate(a, 5).unwrap();
        assert!(plan.validate(b, 5).is_err());
        assert!(plan.validate(a, 0).is_err());
        assert!(
            OptionalUntapPlan::default()
                .record(OptionalUntapSource {
                    object: obj_untap,
                    controller: SeatId(0),
                    stays_tapped: false,
                    ability: None,
                })
                .is_err()
        );

        let queue_json = serde_json::to_value(&queue).unwrap();
        assert_eq!(
            serde_json::from_value::<BoundarySkipQueue>(queue_json).unwrap(),
            queue
        );
        let empty_queue = BoundarySkipQueue::default();
        assert!(empty_queue.is_pristine());
        assert_eq!(serde_json::to_value(&empty_queue).unwrap(), serde_json::json!({}));
        let mut competing = BoundarySkipQueue::default();
        competing
            .schedule(a, SkippableBoundary::DrawStep, 1, None, |_| true)
            .unwrap();
        competing
            .schedule(a, SkippableBoundary::DrawStep, 1, None, |_| true)
            .unwrap();
        let mut reordered = competing.clone();
        reordered.entries.swap(0, 1);
        assert!(reordered.validate(|_| true).is_err());
        assert!(
            super::super::turn::resolve_step_skip(
                super::super::Step::Draw,
                competing.entries(),
                a,
            )
            .is_err()
        );
        let mut zero_remaining = queue.clone();
        zero_remaining.entries[0].remaining = 0;
        assert!(zero_remaining.validate(|_| true).is_err());
        assert!(
            serde_json::from_value::<BoundarySkipQueue>(serde_json::json!({
                "entries": [{
                    "id": 1,
                    "player": 0,
                    "boundary": "draw_step",
                    "remaining": 1
                }]
            }))
            .unwrap()
            .validate(|_| true)
            .is_err()
        );
        assert!(
            super::super::turn::resolve_step_skip(
                super::super::Step::Draw,
                &zero_remaining.entries,
                a,
            )
            .is_err()
        );

        let plan_json = serde_json::to_value(&plan).unwrap();
        assert_eq!(
            serde_json::from_value::<OptionalUntapPlan>(plan_json).unwrap(),
            plan
        );
        assert!(serde_json::from_str::<OptionalUntapPlan>("{}").is_err());
    }

    #[test]
    fn newest_matching_extra_spends_skip_without_moving_normal_rotation() {
        let [a, b, c] = [SeatId(0), SeatId(1), SeatId(2)];
        let mut agenda = TurnAgenda::from_ordinary(a, 1, EventId(1), EventId(2)).unwrap();
        let live = |_| true;
        let first = schedule_extra(&mut agenda, b, 1, 1);
        let middle = schedule_extra(&mut agenda, c, 2, 1);
        let newest = schedule_extra(&mut agenda, b, 3, 1);
        let skip = agenda.schedule_skip(b, 1, live).unwrap();
        assert_eq!(None, agenda.immediate_next_live(b, live));
        assert_eq!(
            TurnBoundary::Skipped {
                entry: newest,
                grant: skip.id
            },
            agenda.advance(b, 1, live).unwrap()
        );
        assert_eq!(a, agenda.current().player);
        assert_eq!(a, agenda.last_normal());
        assert_eq!(Some(c), agenda.immediate_next_live(b, live));
        assert_eq!(
            TurnBoundary::Begun(middle),
            agenda.advance(b, 1, live).unwrap()
        );
        assert_eq!(
            TurnBoundary::Begun(first),
            agenda.advance(b, 2, live).unwrap()
        );
        assert_eq!(a, agenda.last_normal());
        let TurnBoundary::Begun(normal) = agenda.advance(b, 3, live).unwrap() else {
            panic!("expected ordinary rotation")
        };
        assert_eq!(TurnEntryId::Normal(2), normal.id);
        assert_eq!(b, agenda.last_normal());
        agenda.validate(4, b, Direction::Forward, live).unwrap();
    }

    #[test]
    fn departed_extra_and_skipped_normal_are_not_begun_turns() {
        let [a, b, c, d] = [SeatId(0), SeatId(1), SeatId(2), SeatId(3)];
        let mut agenda = TurnAgenda::from_ordinary(a, 7, EventId(1), EventId(2)).unwrap();
        let departed = schedule_extra(&mut agenda, c, 8, 7);
        assert_eq!(Direction::Reverse, agenda.reverse().unwrap());
        let live = |seat| seat != c;
        let skip = agenda.schedule_skip(d, 1, live).unwrap();
        assert_eq!(
            TurnBoundary::Departed(departed),
            agenda.advance(d, 7, live).unwrap()
        );
        let TurnBoundary::Skipped { entry, grant } = agenda.advance(d, 7, live).unwrap() else {
            panic!("expected skipped normal")
        };
        assert_eq!(skip.id, grant);
        assert_eq!(TurnEntryId::Normal(8), entry.id);
        assert_eq!(d, agenda.last_normal());
        assert_eq!(a, agenda.current().player);
        let TurnBoundary::Begun(entry) = agenda.advance(b, 7, live).unwrap() else {
            panic!("expected next live normal")
        };
        assert_eq!(TurnEntryId::Normal(9), entry.id);
        assert_eq!(7, entry.created_sequence);
        agenda.validate(8, b, Direction::Reverse, |_| true).unwrap();
    }

    #[test]
    fn restore_rejects_reordered_extras_and_unknown_owners() {
        let [a, b] = [SeatId(0), SeatId(1)];
        let mut agenda = TurnAgenda::from_ordinary(a, 1, EventId(1), EventId(2)).unwrap();
        schedule_extra(&mut agenda, b, 1, 1);
        schedule_extra(&mut agenda, a, 2, 1);
        assert!(
            agenda
                .validate(1, a, Direction::Forward, |seat| seat == a)
                .is_err()
        );
        agenda.extra.swap(0, 1);
        assert!(agenda.validate(1, a, Direction::Forward, |_| true).is_err());
        assert!(agenda.schedule_skip(b, 1, |_| false).is_err());
    }

    #[test]
    fn scheduled_cleanup_queue_drains_by_step_and_retires_departed_seats() {
        use crate::game::state::ObjectId;
        let [a, b] = [SeatId(0), SeatId(1)];
        let obj = |id| ObjectRef {
            id: ObjectId(id),
            incarnation: 1,
        };
        let mut queue = ScheduledEndCleanupQueue::default();
        assert!(queue.is_pristine());
        let combat_tok = queue
            .schedule(
                obj(1),
                a,
                2,
                DelayedCleanupKind::TokenExileAtEndOfCombat,
                None,
                |_| true,
            )
            .unwrap();
        let dash = queue
            .schedule(
                obj(2),
                a,
                2,
                DelayedCleanupKind::DashReturnToHand,
                Some(source(1)),
                |_| true,
            )
            .unwrap();
        let departed = queue
            .schedule(obj(3), b, 2, DelayedCleanupKind::BlitzSacrifice, None, |_| {
                true
            })
            .unwrap();
        assert!(queue.validate(|_| true).is_ok());
        assert_eq!(queue.retire_owner(b), vec![departed]);
        let combat_due = queue.drain_due_for_step(super::super::Step::EndCombat, 2, |_| true);
        assert_eq!(combat_due.len(), 1);
        assert_eq!(combat_due[0].id, combat_tok);
        let end_due = queue.drain_due_for_step(super::super::Step::End, 2, |_| true);
        assert_eq!(end_due.len(), 1);
        assert_eq!(end_due[0].id, dash);
        assert!(queue.is_empty());
        assert!(!queue.is_pristine());
    }
}
