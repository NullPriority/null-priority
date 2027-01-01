//! Exact announcements of original and copied room triggers.
use super::{ProgramRef, SchedulerEvent, StackEntry, StackKind};
use super::types::StackDisclosureBasis;
use crate::game::effects::dungeon::DungeonRoomRef;
use crate::game::events::{self, Event, EventId, EventKind};
use crate::game::state::{ObjectRef, SeatId, StackId, State};

#[derive(Clone, Copy)]
pub(crate) struct RoomAnnouncement {
    pub id: EventId,
    pub controller: SeatId,
    pub source: ObjectRef,
    pub entered: EventId,
    pub copied: bool,
}

fn exact_program(room: DungeonRoomRef, program: &ProgramRef) -> bool {
    room.dungeon.ordinary_oracle_id() == Some(program.card.as_str())
        && program.ability.as_deref()
            == Some(format!("{}:room:front:{}", program.card, room.index).as_str())
}

fn placement(state: &State, id: StackId) -> Option<&Event> {
    let mut rows = events::journal(state).iter().filter(|row| matches!(
        row.kind, EventKind::Scheduler(SchedulerEvent::StackAdded { stack, .. }) if stack == id
    ));
    let first = rows.next()?;
    rows.next().is_none().then_some(first)
}

pub(super) fn copy_predecessor(
    state: &State, copy: StackId, controller: SeatId, before: Option<EventId>,
) -> Option<&Event> {
    let mut rows = events::journal(state).iter().filter_map(|row| match &row.kind {
        EventKind::Scheduler(SchedulerEvent::TriggerCopyDeclared {
            stack, original, controller: actor, targets,
        }) if *stack == copy => Some((row, *original, *actor, targets)),
        _ => None,
    });
    let (proof, original, actor, targets) = rows.next()?;
    if rows.next().is_some() || original >= copy || actor != controller
        || !targets.is_empty() || before.is_some_and(|bound| proof.id >= bound)
    {
        return None;
    }
    let placed = placement(state, original)?;
    if proof.cause != Some(placed.id) || placed.id >= proof.id
        || events::events_after(state, placed.id).iter().take_while(|event| event.id < proof.id)
            .any(|row| matches!(row.kind, EventKind::Scheduler(
                SchedulerEvent::StackResolved { stack: gone }
                | SchedulerEvent::StackCountered { stack: gone, .. }
                | SchedulerEvent::StackFizzled { stack: gone, .. }
                | SchedulerEvent::StackRemovedByEffect { stack: gone, .. }
                | SchedulerEvent::StackTriggerConditionFailed { stack: gone, .. }
            ) if gone == original))
    {
        return None;
    }
    Some(placed)
}

fn entry_cause<'a>(
    state: &'a State, room: DungeonRoomRef, mut row: &'a Event, source: ObjectRef,
) -> Option<EventId> {
    loop {
        let EventKind::Scheduler(SchedulerEvent::StackAdded {
            stack, controller, disclosure: Some(public),
        }) = &row.kind else { return None; };
        if public.source != source || public.basis != StackDisclosureBasis::PublicSource
            || !exact_program(room, &public.program)
        { return None; }
        if let Some(cause) = row.cause {
            let EventKind::DungeonEntered { owner, visit, source: entered, .. } =
                &events::event_at(state, cause)?.kind else { return None; };
            return (*owner == *controller && *entered == source && visit.room == room
                && visit.incarnation > 0 && cause < row.id).then_some(cause);
        }
        row = copy_predecessor(state, *stack, *controller, Some(row.id))?;
    }
}

pub(crate) fn announcement(state: &State, id: StackId, room: DungeonRoomRef) -> Option<RoomAnnouncement> {
    let row = placement(state, id)?;
    let EventKind::Scheduler(SchedulerEvent::StackAdded {
        controller, disclosure: Some(public), ..
    }) = &row.kind else { return None; };
    let entered = entry_cause(state, room, row, public.source)?;
    Some(RoomAnnouncement {
        id: row.id, controller: *controller, source: public.source,
        entered, copied: row.cause.is_none(),
    })
}

pub(crate) fn disclosed_copy(
    state: &State, entry: &StackEntry, room: DungeonRoomRef, source: ObjectRef,
) -> bool {
    entry.is_copy && entry.object.kind == StackKind::TriggeredAbility
        && entry.object.source == Some(source) && exact_program(room, &entry.object.program)
        && copy_predecessor(state, entry.id, entry.object.controller, entry.public_announcement)
            .and_then(|row| entry_cause(state, room, row, source)).is_some()
}
