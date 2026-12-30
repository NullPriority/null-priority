//! Resolve private library work through the shared State and Events owners.

use super::{bindings, cause, effect_error, invalid_state, path};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::library::{BasicLandDestination, LibraryInstruction};
use crate::game::artifacts::private_selection::{
    LandPlacement, LandSearch, LandSelector, LibrarySelection,
};
use crate::game::artifacts::{CardType, Catalog, CounterKind, Operation};
use crate::game::events::{
    self, CommittedLibraryAction, CounterDirection, EntryRequirement, LibraryActionKind,
    ResolvedCounterLeg, ZoneProgress, ZoneProposal,
};
use crate::game::scheduler::{StackEntry, replies};
use crate::game::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

pub(crate) const SURVEIL_TOP: &str = "surveil_top";
pub(crate) const SURVEIL_GRAVEYARD: &str = "surveil_graveyard";
pub(crate) const EXPLORE_TOP: &str = "explore_top";
pub(crate) const EXPLORE_GRAVEYARD: &str = "explore_graveyard";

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
    #[serde(default, skip_serializing_if = "Option::is_none")]
    subject: Option<ObjectRef>,
}

fn is_hand_revealed_search(instruction: LibraryInstruction) -> bool {
    matches!(
        instruction,
        LibraryInstruction::Selection {
            selection: LibrarySelection::SearchLand {
                search: LandSearch {
                    placement: LandPlacement::HandRevealed,
                    ..
                },
            },
        }
    )
}

fn current_instruction(
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    expected: LibraryInstruction,
) -> Result<(), Error> {
    let executable =
        expected.is_closed() || (is_hand_revealed_search(expected) && expected.validate().is_ok());
    if !entry.targets_checked || !executable {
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
        LibraryInstruction::Scry { count } | LibraryInstruction::Surveil { count } => {
            state.scry_candidates(owner, usize::from(count))
        }
        LibraryInstruction::SearchBasicLand { .. }
        | LibraryInstruction::Selection {
            selection:
                LibrarySelection::SearchLand {
                    search:
                        LandSearch {
                            placement: LandPlacement::HandRevealed,
                            ..
                        },
                },
        } => {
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

/// Move a checked sequence of cards from library to `destination` through the
/// ordinary zone-change event batch.
fn move_library_cards(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    cards: &[ObjectRef],
    destination: Zone,
) -> Result<(), Error> {
    move_library_cards_with_cause(state, catalog, entry, cards, destination, None)
}

fn move_library_cards_with_cause(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    cards: &[ObjectRef],
    destination: Zone,
    move_cause: Option<events::EventId>,
) -> Result<(), Error> {
    if cards.is_empty() {
        return Ok(());
    }
    let proposals = cards
        .iter()
        .map(|&object| {
            ZoneProposal::for_object(state, object, destination, None)
                .map_err(|error| effect_error(entry, error))
        })
        .collect::<Result<Vec<_>, _>>()?;
    let ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
        state,
        catalog,
        proposals,
        events::ZoneOptions {
            cause: move_cause,
            ..events::ZoneOptions::default()
        },
    )
    .map_err(|error| effect_error(entry, error))?
    else {
        return Err(invalid_state(
            "library zone move encountered an unrepresented destination choice",
        ));
    };
    events::commit_zone_change_with_demands(
        state,
        catalog,
        draft,
        std::collections::BTreeMap::new(),
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(())
}

/// Put the top `count` cards of `owner`'s library into their graveyard (CR 701.13).
pub(super) fn mill(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    owner: SeatId,
    count: usize,
) -> Result<(), Error> {
    if count == 0 {
        return Ok(());
    }
    let cards = state
        .scry_candidates(owner, count)
        .map_err(|error| effect_error(entry, error))?;
    move_library_cards(state, catalog, entry, &cards, Zone::Graveyard)
}

fn explore_subject(
    state: &State,
    entry: &StackEntry,
    target: Option<u8>,
) -> Result<Option<(ObjectRef, SeatId)>, Error> {
    let subject = match target {
        None => bindings::live_battlefield_source(state, entry),
        Some(slot) => match bindings::current_bound_target(state, entry, usize::from(slot))? {
            Some(Target::Object { object }) => Some(object),
            Some(_) => {
                return Err(invalid_state(
                    "explore target must name a permanent object",
                ));
            }
            None => None,
        },
    };
    let Some(subject) = subject else {
        return Ok(None);
    };
    let subject_card = state
        .object(subject)
        .map_err(|error| effect_error(entry, error))?;
    if subject_card.zone != Zone::Battlefield || subject_card.phased_out {
        return Ok(None);
    }
    let controller = subject_card.controller;
    if !state
        .player(controller)
        .map_err(|error| effect_error(entry, error))?
        .in_game
    {
        return Ok(None);
    }
    Ok(Some((subject, controller)))
}

fn place_explore_counter(
    state: &mut State,
    entry: &StackEntry,
    subject: ObjectRef,
) -> Result<(), Error> {
    let prepared = events::prepare_resolved_counters(
        state,
        vec![ResolvedCounterLeg {
            object: subject,
            counter: CounterKind::PlusOnePlusOne,
            direction: CounterDirection::Place,
            amount: 1,
            cause: cause(entry),
        }],
    )
    .map_err(|error| effect_error(entry, error))?;
    events::commit_counters(state, prepared).map_err(|error| effect_error(entry, error))?;
    Ok(())
}

/// Resolve Explore (CR 701.44): reveal the top card of the exploring permanent's
/// controller's library; land goes to hand, otherwise place a +1/+1 counter and
/// prompt for keeping on top vs putting into the graveyard. With an empty library,
/// place a +1/+1 counter without prompting (CR 701.44b).
fn begin_explore(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
    instruction: LibraryInstruction,
    target: Option<u8>,
) -> Result<LibraryProgress, Error> {
    let Some((subject, controller)) = explore_subject(state, entry, target)? else {
        return Ok(LibraryProgress::Complete);
    };
    let top = state
        .scry_candidates(controller, 1)
        .map_err(|error| effect_error(entry, error))?;
    let Some(&top_card) = top.first() else {
        place_explore_counter(state, entry, subject)?;
        return Ok(LibraryProgress::Complete);
    };
    events::publish_selected_library_reveal(state, controller, &top, cause(entry))
        .map_err(|error| effect_error(entry, error))?;
    let card = state
        .object(top_card)
        .map_err(|error| effect_error(entry, error))?;
    let definition = catalog
        .card(&card.definition)
        .ok_or_else(|| invalid_state("explored card lacks its immutable definition"))?;
    if definition.has_type(CardType::Land) {
        move_library_cards(state, catalog, entry, &top, Zone::Hand)?;
        return Ok(LibraryProgress::Complete);
    }
    place_explore_counter(state, entry, subject)?;
    state
        .begin_scry_knowledge(controller, 1, &top)
        .map_err(|error| effect_error(entry, error))?;
    Ok(LibraryProgress::Pending(LibraryRequest {
        stack: entry.id,
        actor: controller,
        path,
        instruction,
        inspected: top,
        subject: Some(subject),
    }))
}

fn decode_library_partition(
    selection: &Selection,
    observed: &[ObjectRef],
    top_slot: &str,
    graveyard_slot: &str,
) -> Result<(Vec<ObjectRef>, Vec<ObjectRef>), Error> {
    let allowed: BTreeSet<ObjectRef> = observed.iter().copied().collect();
    if allowed.len() != observed.len() {
        return Err(invalid_state(
            "issued library choice contains duplicate incarnations",
        ));
    }
    let mut seen = BTreeSet::new();
    let mut top = Vec::new();
    let mut graveyard = Vec::new();
    let mut top_received = false;
    let mut graveyard_received = false;
    for choice in &selection.choices {
        let lane = if choice.slot == top_slot && !top_received {
            top_received = true;
            &mut top
        } else if choice.slot == graveyard_slot && !graveyard_received {
            graveyard_received = true;
            &mut graveyard
        } else {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Unexpected or repeated library partition slot",
            ));
        };
        for value in &choice.values {
            let ChoiceValue::Target {
                target: Target::Object { object },
            } = value
            else {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "Expected an offered library object",
                ));
            };
            if !allowed.contains(object) || !seen.insert(*object) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "Library object was duplicated or outside the current offer",
                ));
            }
            lane.push(*object);
        }
    }
    if seen.len() != allowed.len() {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "Library partition must assign every observed card",
        ));
    }
    Ok((top, graveyard))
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
    match instruction {
        LibraryInstruction::Mill { count } => {
            mill(
                state,
                catalog,
                entry,
                entry.object.controller,
                usize::from(count),
            )?;
            return Ok(LibraryProgress::Complete);
        }
        LibraryInstruction::Explore { target } => {
            return begin_explore(state, catalog, entry, path, instruction, target);
        }
        _ => {}
    }
    let inspected = inspect(state, entry, instruction)?;
    match instruction {
        LibraryInstruction::Scry { count } => {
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
        LibraryInstruction::Surveil { count } => {
            state
                .begin_scry_knowledge(entry.object.controller, usize::from(count), &inspected)
                .map_err(|error| effect_error(entry, error))?;
            if inspected.is_empty() {
                return Ok(LibraryProgress::Complete);
            }
        }
        _ => {}
    }
    // A mandatory restricted search may fail to find. Even with no matching
    // cards it retains the authorized inspection and completes the shuffle.
    Ok(LibraryProgress::Pending(LibraryRequest {
        stack: entry.id,
        actor: entry.object.controller,
        path,
        instruction,
        inspected,
        subject: None,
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
        if entry.id != self.stack {
            return Err(invalid_state(
                "library request no longer matches its stack entry",
            ));
        }
        if let LibraryInstruction::Explore { target } = self.instruction {
            if self
                .subject
                .is_none_or(|subject| {
                    explore_subject(state, entry, target).ok().flatten()
                        != Some((subject, self.actor))
                })
                || self.inspected.len() != 1
                || state
                    .scry_candidates(self.actor, 1)
                    .map_err(|error| effect_error(entry, error))?
                    != self.inspected
                || !state.library_known_to(self.actor, self.inspected[0])
            {
                return Err(invalid_state(
                    "held explore no longer matches its actor, subject, or revealed top card",
                ));
            }
            return Ok(());
        }
        if entry.object.controller != self.actor
            || inspect(state, entry, self.instruction)? != self.inspected
        {
            return Err(invalid_state(
                "library request no longer matches its actor, path, or inspected scope",
            ));
        }
        if matches!(
            self.instruction,
            LibraryInstruction::Scry { .. } | LibraryInstruction::Surveil { .. }
        ) && (self.inspected.is_empty()
            || !self
                .inspected
                .iter()
                .all(|&reference| state.library_known_to(self.actor, reference)))
        {
            return Err(invalid_state(
                "held library look lacks its owner's exact private look",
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

    fn land_candidates(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        selector: LandSelector,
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
            if super::private_selection::matches_land_selector(definition, Some(selector)) {
                candidates.push(reference);
            }
        }
        Ok(candidates)
    }

    fn basic_candidates(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ObjectRef>, Error> {
        self.land_candidates(state, catalog, entry, LandSelector::Basic)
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
        let partition_slots = |first_id: &str, second_id: &str, label: &str| -> Result<Vec<ChoiceSlot>, Error> {
            let max = u16::try_from(self.inspected.len())
                .map_err(|_| invalid_state(label))?;
            Ok(vec![
                slot(first_id, &self.inspected, max),
                slot(second_id, &self.inspected, max),
            ])
        };
        match self.instruction {
            LibraryInstruction::Scry { .. } => partition_slots(
                replies::SCRY_TOP,
                replies::SCRY_BOTTOM,
                "scry partition exceeds its issued bound",
            ),
            LibraryInstruction::Surveil { .. } => partition_slots(
                SURVEIL_TOP,
                SURVEIL_GRAVEYARD,
                "surveil partition exceeds its issued bound",
            ),
            LibraryInstruction::Explore { .. } => Ok(vec![
                slot(EXPLORE_TOP, &self.inspected, 1),
                slot(EXPLORE_GRAVEYARD, &self.inspected, 1),
            ]),
            LibraryInstruction::SearchBasicLand { .. } => {
                let candidates = self.basic_candidates(state, catalog, entry)?;
                Ok(vec![slot(
                    replies::SEARCH_CARDS,
                    &candidates,
                    u16::from(!candidates.is_empty()),
                )])
            }
            LibraryInstruction::Selection {
                selection:
                    LibrarySelection::SearchLand {
                        search:
                            LandSearch {
                                selector,
                                placement: LandPlacement::HandRevealed,
                            },
                    },
            } => {
                let candidates = self.land_candidates(state, catalog, entry, selector)?;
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

    fn select_land_candidate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        selector: LandSelector,
    ) -> Result<Option<ObjectRef>, Error> {
        let candidates = self.land_candidates(state, catalog, entry, selector)?;
        let chosen = replies::decode_search_cards(
            selection,
            &candidates,
            0,
            usize::from(!candidates.is_empty()),
        )?;
        state
            .validate_library_selection(self.actor, &self.inspected, &chosen)
            .map_err(|error| effect_error(entry, error))?;
        Ok(chosen.into_iter().next())
    }

    fn select_basic_candidate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
    ) -> Result<Option<ObjectRef>, Error> {
        self.select_land_candidate(state, catalog, entry, selection, LandSelector::Basic)
    }

    /// Move up to one authorized land matching `selector` from the actor's
    /// library to hand, optionally revealing the chosen card publicly before
    /// shuffling.
    pub(super) fn resume_search_land_to_hand(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        selector: LandSelector,
        reveal: bool,
    ) -> Result<(), Error> {
        self.validate(state, catalog, entry)?;
        let chosen = self.select_land_candidate(state, catalog, entry, selection, selector)?;
        if let Some(object) = chosen {
            let cards = [object];
            if reveal {
                events::publish_selected_library_reveal(
                    state,
                    self.actor,
                    &cards,
                    cause(entry),
                )
                .map_err(|error| effect_error(entry, error))?;
            }
            move_library_cards_with_cause(
                state,
                catalog,
                entry,
                &cards,
                Zone::Hand,
                cause(entry),
            )?;
        }
        finish_search(
            state,
            catalog,
            entry,
            self.actor,
            self.actor,
            usize::from(chosen.is_some()),
        )
    }

    /// Move up to one authorized basic land from the actor's library to hand,
    /// optionally revealing the chosen card publicly before shuffling.
    pub(super) fn resume_search_basic_land_to_hand(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        reveal: bool,
    ) -> Result<(), Error> {
        self.resume_search_land_to_hand(
            state,
            catalog,
            entry,
            selection,
            LandSelector::Basic,
            reveal,
        )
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
            LibraryInstruction::Surveil { count } => {
                let (keep_top, to_graveyard) = decode_library_partition(
                    selection,
                    &self.inspected,
                    SURVEIL_TOP,
                    SURVEIL_GRAVEYARD,
                )?;
                let mut staged_top = Vec::with_capacity(self.inspected.len());
                staged_top.extend_from_slice(&to_graveyard);
                staged_top.extend_from_slice(&keep_top);
                state
                    .finish_scry(
                        self.actor,
                        usize::from(count),
                        &self.inspected,
                        &staged_top,
                        &[],
                    )
                    .map_err(|error| effect_error(entry, error))?;
                if !to_graveyard.is_empty() {
                    let live_graveyard = to_graveyard
                        .iter()
                        .map(|old| {
                            state
                                .card(old.id)
                                .ok_or_else(|| {
                                    invalid_state("surveilled card vanished before graveyard move")
                                })
                                .map(|card| card.reference())
                        })
                        .collect::<Result<Vec<_>, _>>()?;
                    move_library_cards(state, catalog, entry, &live_graveyard, Zone::Graveyard)?;
                }
                Ok(())
            }
            LibraryInstruction::Explore { .. } => {
                let (_keep_top, to_graveyard) = decode_library_partition(
                    selection,
                    &self.inspected,
                    EXPLORE_TOP,
                    EXPLORE_GRAVEYARD,
                )?;
                if !to_graveyard.is_empty() {
                    move_library_cards(state, catalog, entry, &to_graveyard, Zone::Graveyard)?;
                }
                Ok(())
            }
            LibraryInstruction::SearchBasicLand {
                destination: BasicLandDestination::HandRevealed,
            } => self.resume_search_basic_land_to_hand(state, catalog, entry, selection, true),
            LibraryInstruction::Selection {
                selection:
                    LibrarySelection::SearchLand {
                        search:
                            LandSearch {
                                selector,
                                placement: placement @ LandPlacement::HandRevealed,
                            },
                    },
            } => self.resume_search_land_to_hand(
                state,
                catalog,
                entry,
                selection,
                selector,
                placement.reveals_selection(),
            ),
            LibraryInstruction::SearchBasicLand {
                destination: BasicLandDestination::BattlefieldTapped,
            } => {
                let chosen = self.select_basic_candidate(state, catalog, entry, selection)?;
                if let Some(object) = chosen {
                    let proposal = ZoneProposal::for_object(
                        state,
                        object,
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
                finish_search(
                    state,
                    catalog,
                    entry,
                    self.actor,
                    self.actor,
                    usize::from(chosen.is_some()),
                )
            }
            _ => Err(invalid_state(
                "current library instruction has no legacy reply",
            )),
        }
    }
}
