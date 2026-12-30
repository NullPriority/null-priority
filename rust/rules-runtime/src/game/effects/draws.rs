//! One exact pending ordinary draw movement inside an ordered instruction.

use super::{
    EffectProgress, PendingInstruction, completed, effect_error, invalid_state, pending_effect,
};
use crate::game::artifacts::Catalog;
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::events::{
    self, DrawMode, DrawProgress, DrawResult, EventId, EventKind, ZoneContinuation, ZoneProgress,
    ZoneSelection,
};
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::Error;
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct DrawAttempt {
    previous: ObjectRef,
    arrival: ObjectRef,
    movement: EventId,
    drawn: Option<EventId>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct DrawHold {
    seat: SeatId,
    total: u32,
    committed: Vec<DrawAttempt>,
    movement: ZoneContinuation,
}

impl DrawHold {
    pub(super) fn choice(&self) -> &events::ZoneChoice {
        self.movement.choice()
    }

    pub(super) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<(), Error> {
        use super::batch::canonical::PreparedCanonicalEffect;
        let Some(PreparedCanonicalEffect::Draw { seat, amount }) =
            super::normalized::prepare(state, catalog, entry, path)?
        else {
            return Err(invalid_state(
                "held draw lost its checked recipient or authored count",
            ));
        };
        if self.seat != seat || self.total != amount || self.committed.len() >= amount as usize {
            return Err(invalid_state(
                "held draw changed its requested actor or number of attempts",
            ));
        }
        let cause = super::cause(entry)
            .ok_or_else(|| invalid_state("held draw has no exact resolving cause"))?;
        let actual: Vec<_> = events::events_after(state, cause)
            .iter()
            .filter(|event| {
                event.cause == Some(cause)
                    && matches!(
                        event.kind,
                        EventKind::ZoneChanged {
                            origin: Zone::Library,
                            destination: Zone::Hand | Zone::Command,
                            ..
                        }
                    )
            })
            .map(|event| event.id)
            .collect();
        if !self
            .committed
            .iter()
            .map(|attempt| attempt.movement)
            .eq(actual)
        {
            return Err(invalid_state(
                "held draw omitted or repeated a committed movement",
            ));
        }
        for attempt in &self.committed {
            let receipt = events::departure(state, attempt.previous)
                .ok_or_else(|| invalid_state("draw attempt has no exact retained departure"))?;
            let drawn = receipt.destination == Zone::Hand;
            if receipt.event != attempt.movement
                || receipt.arrival != attempt.arrival
                || receipt.before.owner != seat
                || receipt.before.origin != Zone::Library
                || drawn != attempt.drawn.is_some()
                || (!drawn && receipt.destination != Zone::Command)
                || attempt.drawn.is_some_and(|event| {
                    !events::drawn_card_matches(state, seat, attempt.arrival, event)
                })
            {
                return Err(invalid_state("held draw has an unrelated committed result"));
            }
        }
        events::validate_draw_continuation(state, catalog, seat, Some(cause), &self.movement)
            .map_err(|error| effect_error(entry, error))
    }

    pub(super) fn resume(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: ZoneSelection,
    ) -> Result<EffectProgress, Error> {
        let progress = events::resume_zone_change(state, catalog, self.movement, selection)
            .map_err(|error| effect_error(entry, error))?;
        run(
            state,
            catalog,
            entry,
            self.seat,
            self.total,
            self.committed,
            Some(DrawProgress::Zone(progress)),
        )
    }
}

pub(super) fn start(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    seat: SeatId,
    amount: u32,
) -> Result<EffectProgress, Error> {
    run(state, catalog, entry, seat, amount, Vec::new(), None)
}

fn run(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    seat: SeatId,
    total: u32,
    mut committed: Vec<DrawAttempt>,
    mut resumed: Option<DrawProgress>,
) -> Result<EffectProgress, Error> {
    while committed.len() < total as usize {
        let progress = match resumed.take() {
            Some(old) => old,
            None => events::prepare_draw_one(state, catalog, seat, super::cause(entry))
                .map_err(|error| effect_error(entry, error))?,
        };
        let draft = match progress {
            DrawProgress::Empty => None,
            DrawProgress::Zone(ZoneProgress::Complete(draft)) => Some(draft),
            DrawProgress::Zone(ZoneProgress::Awaiting(movement)) => {
                return Ok(pending_effect(
                    entry,
                    PendingInstruction::Draw {
                        request: DrawHold {
                            seat,
                            total,
                            committed,
                            movement,
                        },
                    },
                ));
            }
        };
        match events::commit_draw_one(state, catalog, seat, DrawMode::DuringPlay, draft)
            .map_err(|error| effect_error(entry, error))?
        {
            DrawResult::Empty => break,
            DrawResult::Drawn { event, arrival, .. } => committed.push(DrawAttempt {
                previous: arrival.previous,
                arrival: arrival.object,
                movement: arrival.event,
                drawn: Some(event),
            }),
            DrawResult::Replaced { arrival } => committed.push(DrawAttempt {
                previous: arrival.previous,
                arrival: arrival.object,
                movement: arrival.event,
                drawn: None,
            }),
        }
    }
    Ok(completed(true))
}
