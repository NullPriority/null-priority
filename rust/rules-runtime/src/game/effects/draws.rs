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
use std::collections::BTreeSet;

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
    pub(crate) fn seat(&self) -> SeatId {
        self.seat
    }

    pub(crate) fn actor(&self) -> SeatId {
        self.choice().actor
    }

    pub(crate) fn committed_count(&self) -> usize {
        self.committed.len()
    }

    pub(crate) fn remaining(&self) -> u32 {
        self.total.saturating_sub(self.committed.len() as u32)
    }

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
        if !state
            .player(self.seat)
            .map_err(|error| effect_error(entry, error))?
            .in_game
        {
            return Err(invalid_state(
                "held draw recipient is no longer in the game",
            ));
        }
        if self.seat != seat || self.total != amount || self.committed.len() >= amount as usize {
            return Err(invalid_state(
                "held draw changed its requested actor or number of attempts",
            ));
        }
        let cause = super::cause(entry)
            .ok_or_else(|| invalid_state("held draw has no exact resolving cause"))?;
        // Match any destination so draw replacements redirecting to graveyard,
        // exile, command, or battlefield validate cleanly alongside ordinary draws.
        let actual: Vec<_> = events::events_after(state, cause)
            .iter()
            .filter(|event| {
                event.cause == Some(cause)
                    && matches!(
                        event.kind,
                        EventKind::ZoneChanged {
                            origin: Zone::Library,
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
        let mut seen_movements = BTreeSet::new();
        let mut seen_previous = BTreeSet::new();
        let mut seen_arrivals = BTreeSet::new();
        for attempt in &self.committed {
            if !seen_movements.insert(attempt.movement)
                || !seen_previous.insert(attempt.previous)
                || !seen_arrivals.insert(attempt.arrival)
            {
                return Err(invalid_state(
                    "held draw repeated a movement or object occurrence",
                ));
            }
            validate_attempt(state, seat, attempt)?;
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

fn validate_attempt(state: &State, seat: SeatId, attempt: &DrawAttempt) -> Result<(), Error> {
    let receipt = events::departure(state, attempt.previous)
        .ok_or_else(|| invalid_state("draw attempt has no exact retained departure"))?;
    let drawn = receipt.destination == Zone::Hand;
    if receipt.event != attempt.movement
        || receipt.arrival != attempt.arrival
        || receipt.before.owner != seat
        || receipt.before.origin != Zone::Library
        || drawn != attempt.drawn.is_some()
        || attempt
            .drawn
            .is_some_and(|event| !events::drawn_card_matches(state, seat, attempt.arrival, event))
    {
        return Err(invalid_state("held draw has an unrelated committed result"));
    }
    // Verify draw-count observer events match the attempt exactly: one event
    // for an actual draw into hand, zero events for any replaced draw.
    let emitted_draws: Vec<_> = events::events_after(state, attempt.movement)
        .iter()
        .filter(|event| {
            event.cause == Some(attempt.movement)
                && matches!(event.kind, EventKind::CardDrawn { .. })
        })
        .map(|event| event.id)
        .collect();
    let expected_draws: &[EventId] = match &attempt.drawn {
        Some(event) => std::slice::from_ref(event),
        None => &[],
    };
    if emitted_draws.as_slice() != expected_draws {
        return Err(invalid_state(
            "held draw attempt disagrees with its committed draw observer event",
        ));
    }
    Ok(())
}

pub(super) fn start(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    seat: SeatId,
    amount: u32,
) -> Result<EffectProgress, Error> {
    if amount == 0 {
        return Ok(completed(false));
    }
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
        let (arrival, drawn) =
            match events::commit_draw_one(state, catalog, seat, DrawMode::DuringPlay, draft)
                .map_err(|error| effect_error(entry, error))?
            {
                DrawResult::Empty => {
                    if !state
                        .player(seat)
                        .map_err(|error| effect_error(entry, error))?
                        .attempted_empty_draw
                    {
                        return Err(invalid_state(
                            "empty draw attempt did not record the empty-library loss mark",
                        ));
                    }
                    break;
                }
                DrawResult::Drawn { event, arrival, .. } => {
                    let valid_observer = matches!(
                        events::event_at(state, event).map(|row| &row.kind),
                        Some(EventKind::CardDrawn { seat: actual, .. }) if *actual == seat
                    ) && events::drawn_card_matches(state, seat, arrival.object, event);
                    if !valid_observer {
                        return Err(invalid_state(
                            "committed draw failed to publish its draw-count observer event",
                        ));
                    }
                    (arrival, Some(event))
                }
                DrawResult::Replaced { arrival } => (arrival, None),
            };
        committed.push(DrawAttempt {
            previous: arrival.previous,
            arrival: arrival.object,
            movement: arrival.event,
            drawn,
        });
    }
    Ok(completed(true))
}
