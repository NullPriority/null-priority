//! Clash reveals both tops before APNAP placement choices. Choices are held
//! against the revealed occurrences until every clashing player has answered.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::clash::{Phase, Request};

use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::library::ClashReward;
use np_card_program::artifacts::{CounterKind, LibraryInstruction, Operation};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::PendingInstruction;
use np_rules_state_data::events::library_disclosure::LibraryRevealReceipt;
use np_rules_state_data::events::library_results::LibraryActionKind;
use np_rules_state_data::events::{EventId, EventKind};
use np_rules_state_data::scheduler::{NativeDecisionReceipt, StackEntry};
use np_rules_state_data::state::{SeatId, StackId, State};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

use crate::compat::{completed, effect_error, invalid_state, pending_effect};
use crate::host::{CommittedLibraryAction, EffectProgress, EffectsLibraryHost};

const OPPONENT: &str = "clash_opponent";
const PLACEMENT: &str = "clash_placement";

pub fn begin(state: &State, entry: &StackEntry, path: InstructionPath) -> EffectProgress {
    let request = Request {
        stack: entry.id,
        path,
        controller: entry.object.controller,
        phase: Phase::Opponent,
    };
    if !state.live_seats().any(|seat| seat != request.controller) {
        return completed(false);
    }
    pending_effect(entry, PendingInstruction::Clash { request })
}

pub trait RequestExt2: Sized {
    fn path(&self) -> &InstructionPath;
    fn actor(&self) -> SeatId;
    fn reward(
        &self,
        host: &dyn EffectsLibraryHost,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ClashReward, Error>;
    fn selected_opponent(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        entry: &StackEntry,
        selected: EventId,
    ) -> Result<SeatId, Error>;
    fn placement(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        selected: EventId,
        actor: SeatId,
        reply: EventId,
    ) -> Result<bool, Error>;
    fn validate(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn slot(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error>;
    fn resume(
        self,
        host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error>;
    fn record(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        actor: SeatId,
        owner: SeatId,
        kind: LibraryActionKind,
        cause: Option<EventId>,
    ) -> Result<EventId, Error>;
    fn finish(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<EffectProgress, Error>;
}

impl RequestExt2 for Request {
    fn path(&self) -> &InstructionPath {
        &self.path
    }
    fn actor(&self) -> SeatId {
        match &self.phase {
            Phase::Opponent => self.controller,
            Phase::Placement {
                revealed, replies, ..
            } => revealed
                .get(replies.len())
                .map_or(self.controller, |row| row.owner()),
        }
    }
    fn reward(
        &self,
        host: &dyn EffectsLibraryHost,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ClashReward, Error> {
        match host.operation_at(catalog, entry, &self.path)? {
            Operation::Library {
                instruction: LibraryInstruction::Clash { reward },
            } => Ok(*reward),
            _ => Err(invalid_state("clash lost its authored effect")),
        }
    }
    fn selected_opponent(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        entry: &StackEntry,
        selected: EventId,
    ) -> Result<SeatId, Error> {
        let row = host
            .event_at(state, selected)
            .ok_or_else(|| invalid_state("clash lost its selected opponent"))?;
        let EventKind::LibraryAction {
            actor,
            owner,
            action: LibraryActionKind::ClashOpponent { stack },
        } = row.kind
        else {
            return Err(invalid_state("clash has an unrelated opponent receipt"));
        };
        if stack != entry.id
            || actor != self.controller
            || owner == actor
            || row.cause != host.effect_cause(entry)
            || !state.player(owner).is_ok_and(|player| player.in_game)
        {
            return Err(invalid_state("clash opponent receipt is inconsistent"));
        }
        Ok(owner)
    }
    fn placement(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        selected: EventId,
        actor: SeatId,
        reply: EventId,
    ) -> Result<bool, Error> {
        let row = host
            .event_at(state, reply)
            .ok_or_else(|| invalid_state("clash placement is missing"))?;
        match row.kind {
            EventKind::LibraryAction {
                actor: a,
                owner,
                action: LibraryActionKind::ClashPlacement { stack, bottom },
            } if stack == self.stack && a == actor && owner == actor && row.cause == Some(selected) => {
                Ok(bottom)
            }
            _ => Err(invalid_state("clash placement differs from its committed choice")),
        }
    }
    fn validate(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if catalog.schema_version() < 6
            || self.stack != entry.id
            || self.controller != entry.object.controller
            || !entry.targets_checked
            || entry.trigger_occurrence.is_none()
            || host.stack(state).last() != Some(entry)
            || !state.player(self.controller).is_ok_and(|player| player.in_game)
        {
            return Err(invalid_state(
                "clash continuation differs from its resolving trigger",
            ));
        }
        self.reward(host, catalog, entry)?;
        let opponent_events = host.journal(state).iter().filter_map(|row| match row.kind {
            EventKind::LibraryAction {
                action: LibraryActionKind::ClashOpponent { stack },
                ..
            } if stack == self.stack => Some(row.id),
            _ => None,
        });
        match &self.phase {
            Phase::Opponent if opponent_events.clone().next().is_none() => Ok(()),
            Phase::Opponent => Err(invalid_state("clash opponent has already answered")),
            Phase::Placement {
                selected,
                revealed,
                replies,
            } => {
                if !opponent_events.eq(std::iter::once(*selected))
                    || replies.len() >= revealed.len()
                {
                    return Err(invalid_state("clash has inconsistent placement progress"));
                }
                let opponent = self.selected_opponent(host, state, entry, *selected)?;
                let owners = host.apnap_order(state).into_iter().filter(|seat| {
                    (*seat == self.controller || *seat == opponent)
                        && state.top_of_library(*seat).is_some()
                });
                if !owners.eq(revealed.iter().map(LibraryRevealReceipt::owner)) {
                    return Err(invalid_state("clash reveal order or cohort changed"));
                }
                for row in revealed {
                    host.validate_held_public_library_reveal_caused(state, row, Some(*selected))
                        .map_err(|error| effect_error(entry, error))?;
                }
                let committed = host.events_after(state, *selected).iter().filter_map(|row| {
                    match row.kind {
                        EventKind::LibraryAction {
                            action: LibraryActionKind::ClashPlacement { stack, .. },
                            ..
                        } if stack == self.stack => Some(row.id),
                        _ => None,
                    }
                });
                if !committed.eq(replies.iter().copied()) {
                    return Err(invalid_state("clash lost a committed placement"));
                }
                for (reveal, reply) in revealed.iter().zip(replies) {
                    self.placement(host, state, *selected, reveal.owner(), *reply)?;
                }
                Ok(())
            }
        }
    }
    fn slot(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate(host, state, catalog, entry)?;
        let (id, options) = match self.phase {
            Phase::Opponent => (
                OPPONENT,
                state
                    .live_seats()
                    .filter(|seat| *seat != self.controller)
                    .map(|seat| ChoiceValue::Target {
                        target: Target::Player { seat },
                    })
                    .collect(),
            ),
            Phase::Placement { .. } => (
                PLACEMENT,
                ["top", "bottom"]
                    .into_iter()
                    .map(|id| ChoiceValue::Option { id: id.into() })
                    .collect(),
            ),
        };
        Ok(ChoiceSlot {
            id: id.into(),
            min: 1,
            max: 1,
            options,
        })
    }
    fn resume(
        mut self,
        host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error> {
        let slot = self.slot(host, state, catalog, entry)?;
        let invalid = || Error::new(ErrorCode::InvalidSelection, "invalid clash choice");
        let [choice] = selection.choices.as_slice() else {
            return Err(invalid());
        };
        let [value] = choice.values.as_slice() else {
            return Err(invalid());
        };
        let actor = self.actor();
        if choice.slot != slot.id || !slot.options.contains(value) || grant.actor != actor {
            return Err(invalid());
        }
        match value {
            ChoiceValue::Target {
                target: Target::Player { seat: opponent },
            } => {
                let selected = self.record(
                    host,
                    state,
                    catalog,
                    entry,
                    actor,
                    *opponent,
                    LibraryActionKind::ClashOpponent { stack: self.stack },
                    host.effect_cause(entry),
                )?;
                let mut revealed = Vec::new();
                for owner in host.apnap_order(state) {
                    if (owner == self.controller || owner == *opponent)
                        && let Some(row) = host
                            .reveal_public_library_top_caused(state, owner, Some(selected))
                            .map_err(|error| effect_error(entry, error))?
                    {
                        revealed.push(row);
                    }
                }
                if revealed.is_empty() {
                    return Ok(completed(false));
                }
                self.phase = Phase::Placement {
                    selected,
                    revealed,
                    replies: Vec::new(),
                };
            }
            ChoiceValue::Option { id } => {
                let Phase::Placement { selected, .. } = self.phase else {
                    return Err(invalid());
                };
                let reply = self.record(
                    host,
                    state,
                    catalog,
                    entry,
                    actor,
                    actor,
                    LibraryActionKind::ClashPlacement {
                        stack: self.stack,
                        bottom: id == "bottom",
                    },
                    Some(selected),
                )?;
                let Phase::Placement {
                    revealed, replies, ..
                } = &mut self.phase
                else {
                    return Err(invalid());
                };
                replies.push(reply);
                if replies.len() == revealed.len() {
                    return self.finish(host, state, catalog, entry);
                }
            }
            _ => return Err(invalid()),
        }
        Ok(pending_effect(
            entry,
            PendingInstruction::Clash { request: self },
        ))
    }
    fn record(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        actor: SeatId,
        owner: SeatId,
        kind: LibraryActionKind,
        cause: Option<EventId>,
    ) -> Result<EventId, Error> {
        host.publish_library_result(
            state,
            catalog,
            CommittedLibraryAction {
                actor,
                library_owner: owner,
                kind,
                cause,
            },
        )
        .map_err(|error| effect_error(entry, error))
    }
    fn finish(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<EffectProgress, Error> {
        let Phase::Placement {
            selected,
            revealed,
            replies,
        } = &self.phase
        else {
            return Err(invalid_state("clash cannot finish before revealing"));
        };
        let positions = revealed
            .iter()
            .zip(replies)
            .map(|(row, reply)| {
                Ok((row, self.placement(host, state, *selected, row.owner(), *reply)?))
            })
            .collect::<Result<Vec<_>, Error>>()?;
        let mut controller_value = None;
        let mut opponent_value = None;
        for (row, _) in &positions {
            let facts = host
                .current_characteristics(state, catalog, row.object())?
                .ok_or_else(|| invalid_state("clash reveal lacks its card characteristics"))?;
            let value = facts
                .mana_value
                .ok_or_else(|| invalid_state("clash card lacks its mana value"))?;
            if row.owner() == self.controller {
                controller_value = Some(value);
            } else {
                opponent_value = Some(value);
            }
        }
        for (row, bottom) in positions {
            let cards = [row.object()];
            let (top, bottom): (&[_], &[_]) = if bottom { (&[], &cards) } else { (&cards, &[]) };
            state
                .finish_scry(row.owner(), 1, &cards, top, bottom)
                .map_err(|error| effect_error(entry, error))?;
        }
        if controller_value.is_some_and(|value| opponent_value.is_none_or(|other| value > other))
            && let Some(source) = host.bindings_live_battlefield_source(state, entry)
        {
            match self.reward(host, catalog, entry)? {
                ClashReward::SourcePlusOneCounter => {
                    host.place_counters(state, catalog, entry, source, CounterKind::PlusOnePlusOne, 1)?
                }
            }
        }
        Ok(completed(true))
    }
}
