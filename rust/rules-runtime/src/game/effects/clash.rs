//! Clash reveals both tops before APNAP placement choices. Choices are held
//! against the revealed occurrences until every clashing player has answered.

use serde::{Deserialize, Serialize};

use crate::game::artifacts::{Catalog, CounterKind, LibraryInstruction, Operation};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::library::ClashReward;
use crate::game::events::{self, CommittedLibraryAction, EventId, EventKind, LibraryActionKind, LibraryRevealReceipt};
use crate::game::scheduler::{self, NativeDecisionReceipt, StackEntry};
use crate::game::state::{SeatId, StackId, State};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

use super::{EffectProgress, PendingInstruction, bindings, cause, completed, effect_error, invalid_state, path, pending_effect, place_counters};

const OPPONENT: &str = "clash_opponent";
const PLACEMENT: &str = "clash_placement";

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
enum Phase {
    Opponent,
    Placement {
        selected: EventId,
        revealed: Vec<LibraryRevealReceipt>,
        replies: Vec<EventId>,
    },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Request {
    stack: StackId,
    path: InstructionPath,
    controller: SeatId,
    phase: Phase,
}

pub(super) fn begin(state: &State, entry: &StackEntry, path: InstructionPath) -> EffectProgress {
    let request = Request { stack: entry.id, path, controller: entry.object.controller, phase: Phase::Opponent };
    if !state.live_seats().any(|seat| seat != request.controller) {
        return completed(false);
    }
    pending_effect(entry, PendingInstruction::Clash { request })
}

impl Request {
    pub(super) fn path(&self) -> &InstructionPath { &self.path }

    pub(super) fn actor(&self) -> SeatId {
        match &self.phase {
            Phase::Opponent => self.controller,
            Phase::Placement { revealed, replies, .. } =>
                revealed.get(replies.len()).map_or(self.controller, |row| row.owner()),
        }
    }

    fn reward(&self, catalog: &Catalog, entry: &StackEntry) -> Result<ClashReward, Error> {
        match path::operation_at(catalog, entry, &self.path)? {
            Operation::Library { instruction: LibraryInstruction::Clash { reward } } => Ok(*reward),
            _ => Err(invalid_state("clash lost its authored effect")),
        }
    }

    fn selected_opponent(&self, state: &State, entry: &StackEntry, selected: EventId) -> Result<SeatId, Error> {
        let row = events::event_at(state, selected)
            .ok_or_else(|| invalid_state("clash lost its selected opponent"))?;
        let EventKind::LibraryAction { actor, owner, action: LibraryActionKind::ClashOpponent { stack } } = row.kind
        else { return Err(invalid_state("clash has an unrelated opponent receipt")); };
        if stack != entry.id || actor != self.controller || owner == actor
            || row.cause != cause(entry) || !state.player(owner).is_ok_and(|player| player.in_game)
        {
            return Err(invalid_state("clash opponent receipt is inconsistent"));
        }
        Ok(owner)
    }

    fn placement(&self, state: &State, selected: EventId, actor: SeatId, reply: EventId) -> Result<bool, Error> {
        let row = events::event_at(state, reply).ok_or_else(|| invalid_state("clash placement is missing"))?;
        match row.kind {
            EventKind::LibraryAction { actor: a, owner, action: LibraryActionKind::ClashPlacement { stack, bottom } }
                if stack == self.stack && a == actor && owner == actor && row.cause == Some(selected) => Ok(bottom),
            _ => Err(invalid_state("clash placement differs from its committed choice")),
        }
    }

    pub(super) fn validate(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error> {
        if catalog.schema_version() < 6 || self.stack != entry.id || self.controller != entry.object.controller
            || !entry.targets_checked || entry.trigger_occurrence.is_none()
            || scheduler::stack(state).last() != Some(entry)
            || !state.player(self.controller).is_ok_and(|player| player.in_game)
        {
            return Err(invalid_state("clash continuation differs from its resolving trigger"));
        }
        self.reward(catalog, entry)?;
        let opponent_events = events::journal(state).iter().filter_map(|row| match row.kind {
            EventKind::LibraryAction { action: LibraryActionKind::ClashOpponent { stack }, .. }
                if stack == self.stack => Some(row.id),
            _ => None,
        });
        match &self.phase {
            Phase::Opponent if opponent_events.clone().next().is_none() => Ok(()),
            Phase::Opponent => Err(invalid_state("clash opponent has already answered")),
            Phase::Placement { selected, revealed, replies } => {
                if !opponent_events.eq(std::iter::once(*selected)) || replies.len() >= revealed.len() {
                    return Err(invalid_state("clash has inconsistent placement progress"));
                }
                let opponent = self.selected_opponent(state, entry, *selected)?;
                let owners = scheduler::apnap_order(state).into_iter()
                    .filter(|seat| (*seat == self.controller || *seat == opponent)
                        && state.top_of_library(*seat).is_some());
                if !owners.eq(revealed.iter().map(LibraryRevealReceipt::owner)) {
                    return Err(invalid_state("clash reveal order or cohort changed"));
                }
                for row in revealed {
                    events::validate_held_public_library_reveal_caused(state, row, Some(*selected))
                        .map_err(|error| effect_error(entry, error))?;
                }
                let committed = events::events_after(state, *selected).iter().filter_map(|row| match row.kind {
                    EventKind::LibraryAction { action: LibraryActionKind::ClashPlacement { stack, .. }, .. }
                        if stack == self.stack => Some(row.id),
                    _ => None,
                });
                if !committed.eq(replies.iter().copied()) {
                    return Err(invalid_state("clash lost a committed placement"));
                }
                for (reveal, reply) in revealed.iter().zip(replies) {
                    self.placement(state, *selected, reveal.owner(), *reply)?;
                }
                Ok(())
            }
        }
    }

    pub(super) fn slot(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<ChoiceSlot, Error> {
        self.validate(state, catalog, entry)?;
        let (id, options) = match self.phase {
            Phase::Opponent => (OPPONENT, state.live_seats().filter(|seat| *seat != self.controller)
                .map(|seat| ChoiceValue::Target { target: Target::Player { seat } }).collect()),
            Phase::Placement { .. } => (PLACEMENT, ["top", "bottom"].into_iter()
                .map(|id| ChoiceValue::Option { id: id.into() }).collect()),
        };
        Ok(ChoiceSlot { id: id.into(), min: 1, max: 1, options })
    }

    pub(super) fn resume(
        mut self, state: &mut State, catalog: &Catalog, entry: &StackEntry,
        selection: &Selection, grant: NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error> {
        let slot = self.slot(state, catalog, entry)?;
        let invalid = || Error::new(ErrorCode::InvalidSelection, "invalid clash choice");
        let [choice] = selection.choices.as_slice() else { return Err(invalid()) };
        let [value] = choice.values.as_slice() else { return Err(invalid()) };
        let actor = self.actor();
        if choice.slot != slot.id || !slot.options.contains(value) || grant.actor() != actor {
            return Err(invalid());
        }
        match value {
            ChoiceValue::Target { target: Target::Player { seat: opponent } } => {
                let selected = self.record(state, catalog, entry, actor, *opponent,
                    LibraryActionKind::ClashOpponent { stack: self.stack }, cause(entry))?;
                let mut revealed = Vec::new();
                for owner in scheduler::apnap_order(state) {
                    if (owner == self.controller || owner == *opponent)
                        && let Some(row) = events::reveal_public_library_top_caused(state, owner, Some(selected))
                            .map_err(|error| effect_error(entry, error))?
                    {
                        revealed.push(row);
                    }
                }
                if revealed.is_empty() {
                    return Ok(completed(false));
                }
                self.phase = Phase::Placement { selected, revealed, replies: Vec::new() };
            }
            ChoiceValue::Option { id } => {
                let Phase::Placement { selected, .. } = self.phase else { return Err(invalid()) };
                let reply = self.record(state, catalog, entry, actor, actor,
                    LibraryActionKind::ClashPlacement { stack: self.stack, bottom: id == "bottom" }, Some(selected))?;
                let Phase::Placement { revealed, replies, .. } = &mut self.phase else { return Err(invalid()) };
                replies.push(reply);
                if replies.len() == revealed.len() {
                    return self.finish(state, catalog, entry);
                }
            }
            _ => return Err(invalid()),
        }
        Ok(pending_effect(entry, PendingInstruction::Clash { request: self }))
    }

    fn record(
        &self, state: &mut State, catalog: &Catalog, entry: &StackEntry,
        actor: SeatId, owner: SeatId, kind: LibraryActionKind, cause: Option<EventId>,
    ) -> Result<EventId, Error> {
        events::publish_library_result(state, catalog, CommittedLibraryAction {
            actor, library_owner: owner, kind, cause,
        }).map_err(|error| effect_error(entry, error))
    }

    fn finish(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<EffectProgress, Error> {
        let Phase::Placement { selected, revealed, replies } = &self.phase
        else { return Err(invalid_state("clash cannot finish before revealing")); };
        let positions = revealed.iter().zip(replies).map(|(row, reply)| {
            Ok((row, self.placement(state, *selected, row.owner(), *reply)?))
        }).collect::<Result<Vec<_>, Error>>()?;
        let mut controller_value = None;
        let mut opponent_value = None;
        for (row, _) in &positions {
            let facts = crate::game::layers::current_characteristics(state, catalog, row.object())?
                .ok_or_else(|| invalid_state("clash reveal lacks its card characteristics"))?;
            let value = facts.mana_value.ok_or_else(|| invalid_state("clash card lacks its mana value"))?;
            if row.owner() == self.controller { controller_value = Some(value); } else { opponent_value = Some(value); }
        }
        for (row, bottom) in positions {
            let cards = [row.object()];
            let (top, bottom): (&[_], &[_]) = if bottom { (&[], &cards) } else { (&cards, &[]) };
            state.finish_scry(row.owner(), 1, &cards, top, bottom)
                .map_err(|error| effect_error(entry, error))?;
        }
        if controller_value.is_some_and(|value| opponent_value.is_none_or(|other| value > other))
            && let Some(source) = bindings::live_battlefield_source(state, entry)
        {
            match self.reward(catalog, entry)? {
                ClashReward::SourcePlusOneCounter =>
                    place_counters(state, catalog, entry, source, CounterKind::PlusOnePlusOne, 1)?,
            }
        }
        Ok(completed(true))
    }
}
