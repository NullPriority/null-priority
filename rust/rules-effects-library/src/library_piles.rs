#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::library_piles::{PileRequest, Round, Window};

use np_card_program::artifacts::{InstructionPath, Operation};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::PendingInstruction;
use np_rules_state_data::events::{
    EventKind, ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProposal,
};
use np_rules_state_data::scheduler::{LibraryPileReply, SchedulerEvent, StackEntry};
use np_rules_state_data::state::{ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

use crate::compat::{completed, effect_error, invalid_state, pending_effect};
use crate::host::{EffectProgress, EffectsLibraryHost, ZoneProgress};

const OPPONENT: &str = "library_piles_opponent";
const DIVIDE: &str = "library_piles_divide";
const TAKE: &str = "library_piles_take";

pub trait RoundExt: Sized {
    fn actor(&self, owner: SeatId, opponent_divides: bool) -> Option<SeatId>;
    fn accept(
        self,
        reply: &LibraryPileReply,
        opponents: &[SeatId],
        revealed: &[ObjectRef],
    ) -> Result<Self, Error>;
}

impl RoundExt for Round {
    fn actor(&self, owner: SeatId, opponent_divides: bool) -> Option<SeatId> {
        match self {
            Self::Opponent => Some(owner),
            Self::Divide { opponent } => Some(if opponent_divides { *opponent } else { owner }),
            Self::Take { opponent, .. } => Some(if opponent_divides { owner } else { *opponent }),
            Self::Move { .. } => None,
        }
    }
    fn accept(
        self,
        reply: &LibraryPileReply,
        opponents: &[SeatId],
        revealed: &[ObjectRef],
    ) -> Result<Self, Error> {
        match (self, reply) {
            (Self::Opponent, LibraryPileReply::Opponent { seat }) if opponents.contains(seat) => {
                Ok(Self::Divide { opponent: *seat })
            }
            (Self::Divide { opponent }, LibraryPileReply::Divide { first })
                if first.iter().all(|card| revealed.contains(card))
                    && first
                        .iter()
                        .enumerate()
                        .all(|(index, card)| !first[..index].contains(card)) =>
            {
                Ok(Self::Take {
                    opponent,
                    first: first.clone(),
                })
            }
            (Self::Take { first, .. }, LibraryPileReply::Take { first_pile }) => Ok(Self::Move {
                first,
                take_first: *first_pile,
            }),
            _ => Err(invalid_state(
                "library pile reply differs from its revealed domain or phase",
            )),
        }
    }
}

pub trait WindowExt: Sized {
    fn proposals(&self, state: &State, entry: &StackEntry) -> Result<Vec<ZoneProposal>, Error>;
    fn slot(&self) -> Result<ChoiceSlot, Error>;
    fn reply(&self, selection: &Selection) -> Result<LibraryPileReply, Error>;
}

impl WindowExt for Window {
    fn proposals(&self, state: &State, entry: &StackEntry) -> Result<Vec<ZoneProposal>, Error> {
        let Round::Move { first, take_first } = &self.round else {
            return Err(invalid_state("library pile move has no chosen pile"));
        };
        self.revealed
            .iter()
            .map(|&object| {
                let destination = if first.contains(&object) == *take_first {
                    Zone::Hand
                } else {
                    Zone::Graveyard
                };
                ZoneProposal::for_object(state, object, destination, None)
                    .map_err(|error| effect_error(entry, error))
            })
            .collect()
    }
    fn slot(&self) -> Result<ChoiceSlot, Error> {
        let (id, min, max, options) = match &self.round {
            Round::Opponent => (
                OPPONENT,
                1,
                1,
                self.opponents
                    .iter()
                    .map(|&seat| ChoiceValue::Target {
                        target: Target::Player { seat },
                    })
                    .collect(),
            ),
            Round::Divide { .. } => (
                DIVIDE,
                0,
                self.revealed.len() as u16,
                self.revealed
                    .iter()
                    .map(|&object| ChoiceValue::Target {
                        target: Target::Object { object },
                    })
                    .collect(),
            ),
            Round::Take { .. } => (
                TAKE,
                1,
                1,
                ["first", "second"]
                    .map(|id| ChoiceValue::Option { id: id.into() })
                    .to_vec(),
            ),
            Round::Move { .. } => {
                return Err(invalid_state("library pile movement needs a zone choice"));
            }
        };
        Ok(ChoiceSlot {
            id: id.into(),
            min,
            max,
            options,
        })
    }
    fn reply(&self, selection: &Selection) -> Result<LibraryPileReply, Error> {
        let invalid = || {
            Error::new(
                ErrorCode::InvalidSelection,
                "reply is outside the offered library pile choice",
            )
        };
        let slot = self.slot()?;
        let values = match selection.choices.as_slice() {
            [] if slot.min == 0 => &[][..],
            [input] if input.slot == slot.id => input.values.as_slice(),
            _ => return Err(invalid()),
        };
        if !(usize::from(slot.min)..=usize::from(slot.max)).contains(&values.len())
            || !values.iter().all(|value| slot.options.contains(value))
            || !values
                .iter()
                .enumerate()
                .all(|(index, value)| !values[..index].contains(value))
        {
            return Err(invalid());
        }
        match (&self.round, values) {
            (
                Round::Opponent,
                [
                    ChoiceValue::Target {
                        target: Target::Player { seat },
                    },
                ],
            ) => Ok(LibraryPileReply::Opponent { seat: *seat }),
            (Round::Divide { .. }, cards) => Ok(LibraryPileReply::Divide {
                first: cards
                    .iter()
                    .map(|value| match value {
                        ChoiceValue::Target {
                            target: Target::Object { object },
                        } => Ok(*object),
                        _ => Err(invalid()),
                    })
                    .collect::<Result<_, _>>()?,
            }),
            (Round::Take { .. }, [ChoiceValue::Option { id }]) => Ok(LibraryPileReply::Take {
                first_pile: id == "first",
            }),
            _ => Err(invalid()),
        }
    }
}

fn living_opponents(host: &dyn EffectsLibraryHost, state: &State, owner: SeatId) -> Vec<SeatId> {
    host.apnap_order(state)
        .into_iter()
        .filter(|seat| *seat != owner)
        .collect()
}

pub trait PileRequestExt: Sized {
    fn path(&self) -> &InstructionPath;
    fn actor(&self) -> SeatId;
    fn held_zone_choice(&self) -> Option<&ZoneChoice>;
    fn window(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Window, Error>;
    fn zone_options(&self) -> ZoneOptions;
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
    fn pending(self, entry: &StackEntry) -> EffectProgress;
    fn finish_move(
        self,
        host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        progress: ZoneProgress,
    ) -> Result<EffectProgress, Error>;
    fn resume(
        self,
        host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<EffectProgress, Error>;
}

impl PileRequestExt for PileRequest {
    fn path(&self) -> &InstructionPath {
        &self.path
    }
    fn actor(&self) -> SeatId {
        self.actor
    }
    fn held_zone_choice(&self) -> Option<&ZoneChoice> {
        self.movement.as_ref().map(ZoneContinuation::choice)
    }
    fn window(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Window, Error> {
        let Operation::PublicLibraryPiles { opponent_divides } =
            host.operation_at(catalog, entry, &self.path)?
        else {
            return Err(invalid_state(
                "library pile request lost its authored effect",
            ));
        };
        if !entry.targets_checked || self.stack != entry.id {
            return Err(invalid_state(
                "library pile request lost its resolving frame",
            ));
        }
        let owner = entry.object.controller;
        let row = host
            .event_at(state, self.reveal)
            .filter(|event| event.cause == host.effect_cause(entry))
            .ok_or_else(|| invalid_state("library piles lack the original public reveal"))?;
        let EventKind::SelectedLibraryRevealed {
            owner: reveal_owner,
            contents,
        } = &row.kind
        else {
            return Err(invalid_state(
                "library piles require a public library reveal",
            ));
        };
        let revealed = state
            .scry_candidates(owner, 5)
            .map_err(|error| effect_error(entry, error))?;
        let exact = !revealed.is_empty()
            && contents.len() == revealed.len()
            && contents.iter().zip(&revealed).all(|(face, object)| {
                face.object == *object
                    && state
                        .object(*object)
                        .is_ok_and(|card| card.definition == face.definition)
            });
        if *reveal_owner != owner || !exact {
            return Err(invalid_state(
                "library piles changed the exact revealed library prefix",
            ));
        }
        let opponents = living_opponents(host, state, owner);
        let mut round = match opponents.as_slice() {
            [] => return Err(invalid_state("library piles no longer have an opponent")),
            [opponent] => Round::Divide {
                opponent: *opponent,
            },
            _ => Round::Opponent,
        };
        for event in host.events_after(state, self.reveal) {
            let EventKind::Scheduler(SchedulerEvent::LibraryPileReply {
                actor,
                stack,
                path,
                reply,
            }) = &event.kind
            else {
                continue;
            };
            if *stack != self.stack {
                continue;
            }
            if *path != self.path
                || event.cause != Some(self.reveal)
                || round.actor(owner, *opponent_divides) != Some(*actor)
            {
                return Err(invalid_state(
                    "library pile receipt lost its authored phase and actor",
                ));
            }
            round = round.accept(reply, &opponents, &revealed)?;
        }
        Ok(Window {
            owner,
            opponent_divides: *opponent_divides,
            opponents,
            revealed,
            round,
        })
    }
    fn zone_options(&self) -> ZoneOptions {
        ZoneOptions {
            cause: Some(self.reveal),
            ..Default::default()
        }
    }
    fn validate(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        let window = self.window(host, state, catalog, entry)?;
        if let Some(movement) = &self.movement {
            if self.actor != movement.choice().actor
                || window.proposals(state, entry)? != movement.proposals()
                || &self.zone_options() != movement.options()
            {
                return Err(invalid_state(
                    "library pile continuation changed its chosen movement",
                ));
            }
            host.validate_zone_continuation(state, catalog, movement)
                .map_err(|error| effect_error(entry, error))
        } else if window.round.actor(window.owner, window.opponent_divides) == Some(self.actor) {
            Ok(())
        } else {
            Err(invalid_state(
                "library pile continuation changed its current choice actor",
            ))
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
        if let Some(movement) = &self.movement {
            host.zone_choice_slot(movement.choice())
        } else {
            self.window(host, state, catalog, entry)?.slot()
        }
    }
    fn pending(self, entry: &StackEntry) -> EffectProgress {
        pending_effect(
            entry,
            PendingInstruction::PublicLibraryPiles {
                request: Box::new(self),
            },
        )
    }
    fn finish_move(
        mut self,
        host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        progress: ZoneProgress,
    ) -> Result<EffectProgress, Error> {
        match progress {
            ZoneProgress::Complete(draft) => {
                host.commit_zone_change_with_demands(state, catalog, draft, Default::default())
                    .map_err(|error| effect_error(entry, error))?;
                Ok(completed(true))
            }
            ZoneProgress::Awaiting(movement) => {
                self.actor = movement.choice().actor;
                self.movement = Some(movement);
                Ok(self.pending(entry))
            }
        }
    }
    fn resume(
        mut self,
        host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<EffectProgress, Error> {
        self.validate(host, state, catalog, entry)?;
        if actor != self.actor {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "library piles belong to another actor",
            ));
        }
        if let Some(movement) = self.movement.take() {
            let answer = host.decode_zone_choice(movement.choice(), selection)?;
            let progress = host
                .resume_zone_change(state, catalog, movement, answer)
                .map_err(|error| effect_error(entry, error))?;
            return self.finish_move(host, state, catalog, entry, progress);
        }
        let window = self.window(host, state, catalog, entry)?;
        let reply = window.reply(selection)?;
        host.emit_caused(
            state,
            self.reveal,
            EventKind::Scheduler(SchedulerEvent::LibraryPileReply {
                actor,
                stack: self.stack,
                path: self.path.clone(),
                reply,
            }),
        )
        .map_err(|error| effect_error(entry, error))?;
        let window = self.window(host, state, catalog, entry)?;
        if let Some(actor) = window.round.actor(window.owner, window.opponent_divides) {
            self.actor = actor;
            return Ok(self.pending(entry));
        }
        let progress = host
            .prepare_zone_with_options(
                state,
                catalog,
                window.proposals(state, entry)?,
                self.zone_options(),
            )
            .map_err(|error| effect_error(entry, error))?;
        self.finish_move(host, state, catalog, entry, progress)
    }
}

pub fn begin(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    let owner = entry.object.controller;
    if !entry.targets_checked {
        return Err(invalid_state("library piles require resolution preflight"));
    }
    if living_opponents(host, state, owner).is_empty() {
        return Ok(completed(false));
    }
    let cards = state
        .scry_candidates(owner, 5)
        .map_err(|error| effect_error(entry, error))?;
    let Some(reveal) = host
        .publish_selected_library_reveal(state, owner, &cards, host.effect_cause(entry))
        .map_err(|error| effect_error(entry, error))?
    else {
        return Ok(completed(false));
    };
    let mut request = PileRequest {
        stack: entry.id,
        path: path.clone(),
        reveal,
        actor: owner,
        movement: None,
    };
    let window = request.window(host, state, catalog, entry)?;
    request.actor = window
        .round
        .actor(owner, window.opponent_divides)
        .ok_or_else(|| invalid_state("new library piles unexpectedly have a chosen result"))?;
    Ok(request.pending(entry))
}

#[cfg(test)]
mod tests {
    // Full integration test lives in rules-runtime/src/game/effects/library_piles.rs.
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn library_piles_opponent_divides_and_owner_chooses() {}
}
