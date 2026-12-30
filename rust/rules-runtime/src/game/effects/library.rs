//! Resolve private library work through the shared State and Events owners.

use super::{cause, effect_error, invalid_state, path};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::library::{BasicLandDestination, LibraryInstruction};
use crate::game::artifacts::{CardType, Catalog, Operation};
use crate::game::events::{
    self, CommittedLibraryAction, EntryRequirement, LibraryActionKind, ZoneProposal,
};
use crate::game::scheduler::{StackEntry, replies};
use crate::game::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug)]
pub(super) enum LibraryProgress {
    Complete,
    Pending(LibraryRequest),
}

pub(crate) struct AuthorizedLibraryPrompt<'a> {
    pub instruction: LibraryInstruction,
    pub owner: SeatId,
    pub observed: &'a [ObjectRef],
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct LibraryRequest {
    stack: StackId,
    actor: SeatId,
    path: InstructionPath,
    instruction: LibraryInstruction,
    inspected: Vec<ObjectRef>,
}

fn current_instruction(
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    expected: LibraryInstruction,
) -> Result<(), Error> {
    if !entry.targets_checked || !expected.is_closed() {
        return Err(invalid_state(
            "library instruction has not reached its authenticated resolution stage",
        ));
    }
    if !matches!(path::operation_at(catalog, entry, path)?, Operation::Library { instruction } if *instruction == expected)
    {
        return Err(invalid_state(
            "library request names another authored instruction",
        ));
    }
    Ok(())
}

fn inspect(
    state: &State,
    entry: &StackEntry,
    instruction: LibraryInstruction,
) -> Result<Vec<ObjectRef>, Error> {
    let owner = entry.object.controller;
    if !state
        .player(owner)
        .map_err(|error| effect_error(entry, error))?
        .in_game
    {
        return Err(invalid_state(
            "library instruction has no active controller",
        ));
    }
    let inspected = match instruction {
        LibraryInstruction::Scry { count } => state.scry_candidates(owner, usize::from(count)),
        LibraryInstruction::SearchBasicLand { .. } => {
            state.library_objects(owner).map(|mut cards| {
                // A search authorizes card identities; the offer needn't publish
                // the previous library order to its viewer.
                cards.sort_unstable();
                cards
            })
        }
        _ => {
            return Err(invalid_state(
                "current library instruction requires the shared private selector",
            ));
        }
    };
    inspected.map_err(|error| effect_error(entry, error))
}

fn publish(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    owner: SeatId,
    kind: LibraryActionKind,
) -> Result<(), Error> {
    events::publish_library_result(
        state,
        catalog,
        CommittedLibraryAction {
            actor,
            library_owner: owner,
            kind,
            cause: cause(entry),
        },
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(())
}

/// Commit one shuffle and one actual search summary from the resolved result.
/// V1–V4 retain their historical summary-only publication.
pub(super) fn finish_search(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    owner: SeatId,
    moved: usize,
) -> Result<(), Error> {
    if catalog.schema_version() >= 5 {
        events::shuffle_library_for_effect(state, owner, cause(entry))
            .map_err(|error| effect_error(entry, error))?;
    } else {
        state
            .shuffle_library(owner)
            .map_err(|error| effect_error(entry, error))?;
    }
    publish(
        state,
        catalog,
        entry,
        actor,
        owner,
        LibraryActionKind::Search {
            searched: true,
            moved: u32::try_from(moved)
                .map_err(|_| invalid_state("search result exceeds its checked bound"))?,
            shuffled: true,
        },
    )
}

pub(super) fn begin(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
    instruction: LibraryInstruction,
) -> Result<LibraryProgress, Error> {
    current_instruction(catalog, entry, &path, instruction)?;
    let inspected = inspect(state, entry, instruction)?;
    if let LibraryInstruction::Scry { count } = instruction {
        state
            .begin_scry_knowledge(entry.object.controller, usize::from(count), &inspected)
            .map_err(|error| effect_error(entry, error))?;
        if inspected.is_empty() {
            publish(
                state,
                catalog,
                entry,
                entry.object.controller,
                entry.object.controller,
                LibraryActionKind::Scry {
                    requested: u32::from(count),
                    looked: 0,
                    bottom: 0,
                },
            )?;
            return Ok(LibraryProgress::Complete);
        }
    }
    // A mandatory restricted search may fail to find. Even with no matching
    // cards it retains the authorized inspection and completes the shuffle.
    Ok(LibraryProgress::Pending(LibraryRequest {
        stack: entry.id,
        actor: entry.object.controller,
        path,
        instruction,
        inspected,
    }))
}

impl LibraryRequest {
    pub(crate) fn actor(&self) -> SeatId {
        self.actor
    }

    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }

    pub(crate) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        current_instruction(catalog, entry, &self.path, self.instruction)?;
        if entry.id != self.stack
            || entry.object.controller != self.actor
            || inspect(state, entry, self.instruction)? != self.inspected
        {
            return Err(invalid_state(
                "library request no longer matches its actor, path, or inspected scope",
            ));
        }
        if matches!(self.instruction, LibraryInstruction::Scry { .. })
            && (self.inspected.is_empty()
                || !self
                    .inspected
                    .iter()
                    .all(|&reference| state.library_known_to(self.actor, reference)))
        {
            return Err(invalid_state(
                "held scry lacks its owner's exact private look",
            ));
        }
        Ok(())
    }

    /// Used only by the viewer-scoped adapter for this exact pending request.
    /// These refs are not part of the general observation or public event.
    pub(crate) fn authorized_prompt<'a>(
        &'a self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<AuthorizedLibraryPrompt<'a>, Error> {
        if viewer != self.actor {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "library inspection belongs to another pilot",
            ));
        }
        self.validate(state, catalog, entry)?;
        Ok(AuthorizedLibraryPrompt {
            instruction: self.instruction,
            owner: self.actor,
            observed: &self.inspected,
        })
    }

    fn basic_candidates(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ObjectRef>, Error> {
        let mut candidates = Vec::new();
        for &reference in &self.inspected {
            let card = state
                .object(reference)
                .map_err(|error| effect_error(entry, error))?;
            if card.owner != self.actor || card.zone != Zone::Library {
                return Err(invalid_state(
                    "search reference is outside the authorized library",
                ));
            }
            let definition = catalog
                .card(&card.definition)
                .ok_or_else(|| invalid_state("search reference lacks its immutable definition"))?;
            if definition.basic && definition.has_type(CardType::Land) {
                candidates.push(reference);
            }
        }
        Ok(candidates)
    }

    pub(crate) fn slots(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        self.validate(state, catalog, entry)?;
        let slot = |id: &str, objects: &[ObjectRef], max: u16| ChoiceSlot {
            id: id.into(),
            min: 0,
            max,
            options: objects
                .iter()
                .map(|&object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        };
        match self.instruction {
            LibraryInstruction::Scry { .. } => {
                let max = u16::try_from(self.inspected.len())
                    .map_err(|_| invalid_state("scry partition exceeds its issued bound"))?;
                Ok(vec![
                    slot(replies::SCRY_TOP, &self.inspected, max),
                    slot(replies::SCRY_BOTTOM, &self.inspected, max),
                ])
            }
            LibraryInstruction::SearchBasicLand { .. } => {
                let candidates = self.basic_candidates(state, catalog, entry)?;
                Ok(vec![slot(
                    replies::SEARCH_CARDS,
                    &candidates,
                    u16::from(!candidates.is_empty()),
                )])
            }
            _ => Err(invalid_state(
                "current library instruction has no legacy offer",
            )),
        }
    }

    pub(super) fn resume(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
    ) -> Result<(), Error> {
        self.validate(state, catalog, entry)?;
        match self.instruction {
            LibraryInstruction::Scry { count } => {
                let partition = replies::decode_scry_partition(selection, &self.inspected)?;
                state
                    .finish_scry(
                        self.actor,
                        usize::from(count),
                        &self.inspected,
                        &partition.top,
                        &partition.bottom,
                    )
                    .map_err(|error| effect_error(entry, error))?;
                publish(
                    state,
                    catalog,
                    entry,
                    self.actor,
                    self.actor,
                    LibraryActionKind::Scry {
                        requested: u32::from(count),
                        looked: self.inspected.len() as u32,
                        bottom: partition.bottom.len() as u32,
                    },
                )
            }
            LibraryInstruction::SearchBasicLand {
                destination: BasicLandDestination::BattlefieldTapped,
            } => {
                let candidates = self.basic_candidates(state, catalog, entry)?;
                let chosen = replies::decode_search_cards(
                    selection,
                    &candidates,
                    0,
                    usize::from(!candidates.is_empty()),
                )?;
                state
                    .validate_library_selection(self.actor, &self.inspected, &chosen)
                    .map_err(|error| effect_error(entry, error))?;
                if let [object] = chosen.as_slice() {
                    let proposal = ZoneProposal::for_object(
                        state,
                        *object,
                        Zone::Battlefield,
                        Some(self.actor),
                    )
                    .map_err(|error| effect_error(entry, error))?;
                    events::move_zone_search_result(
                        state,
                        catalog,
                        proposal,
                        EntryRequirement::Tapped,
                    )
                    .map_err(|error| effect_error(entry, error))?;
                }
                finish_search(state, catalog, entry, self.actor, self.actor, chosen.len())
            }
            _ => Err(invalid_state(
                "current library instruction has no legacy reply",
            )),
        }
    }
}
