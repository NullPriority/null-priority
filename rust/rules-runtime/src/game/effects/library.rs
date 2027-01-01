//! Resolve private library work through the shared State and Events owners.

use super::{bindings, cause, effect_error, invalid_state, path};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::library::{BasicLandDestination, LibraryInstruction, MillFollowup, MillPlayer};
use crate::game::artifacts::private_selection::{
    LandPlacement, LandSearch, LandSelector, LibrarySelection,
};
use crate::game::artifacts::quantity::AmountExpr;
use crate::game::artifacts::{
    CardType, Catalog, CounterKind, ObjectPredicate, Operation, RecipientRef,
};
use crate::game::events::{
    self, CommittedLibraryAction, CounterDirection, EntryRequirement, LibraryActionKind,
    ResolvedCounterLeg, ZoneArrival, ZoneProgress, ZoneProposal,
};
use crate::game::layers::{self, predicates::MatchContext};
use crate::game::scheduler::{StackEntry, replies};
use crate::game::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

pub(crate) const SURVEIL_TOP: &str = "surveil_top";
pub(crate) const SURVEIL_GRAVEYARD: &str = "surveil_graveyard";
pub(crate) const EXPLORE_TOP: &str = "explore_top";
pub(crate) const EXPLORE_GRAVEYARD: &str = "explore_graveyard";
pub(crate) const MILL_FOLLOWUP_CARDS: &str = "mill_followup_cards";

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

fn is_hand_revealed_search(instruction: &LibraryInstruction) -> bool {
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

fn is_mill_followup(instruction: &LibraryInstruction) -> bool {
    matches!(
        instruction,
        LibraryInstruction::MillAndFollowup { .. }
            | LibraryInstruction::MillAmountAndFollowup { .. }
    )
}

fn current_instruction(
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    expected: LibraryInstruction,
) -> Result<(), Error> {
    let executable = expected.clone().is_closed()
        || ((is_hand_revealed_search(&expected)
            || is_mill_followup(&expected)
            || matches!(
                expected,
                LibraryInstruction::MillAmount { .. }
                    | LibraryInstruction::RevealUntil { .. }
                    | LibraryInstruction::ExileTop { .. }
            ))
            && expected.clone().validate().is_ok());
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
    move_library_cards_with_cause(state, catalog, entry, cards, destination, None).map(|_| ())
}

pub(super) fn move_library_cards_with_cause(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    cards: &[ObjectRef],
    destination: Zone,
    move_cause: Option<events::EventId>,
) -> Result<Vec<ZoneArrival>, Error> {
    if cards.is_empty() {
        return Ok(Vec::new());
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
    .map_err(|error| effect_error(entry, error))
}

fn resolve_mill_owners(
    state: &State,
    entry: &StackEntry,
    player: MillPlayer,
) -> Result<Vec<SeatId>, Error> {
    let recipient = match player {
        MillPlayer::Controller => RecipientRef::Controller,
        MillPlayer::Target { slot } => RecipientRef::AnnouncedTarget { slot },
        MillPlayer::AllActive => RecipientRef::AllPlayers,
        MillPlayer::Opponents => RecipientRef::Opponents,
        MillPlayer::EventRecipient => RecipientRef::ContextPlayer,
        MillPlayer::TargetCurrentController { slot } => RecipientRef::TargetController { slot },
        MillPlayer::DefendingPlayer => RecipientRef::DeclaredAttack,
    };
    bindings::bound_player_set(state, entry, &recipient)
}

fn mill_players(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    owners: &[SeatId],
    count: usize,
) -> Result<Vec<ObjectRef>, Error> {
    if count == 0 || owners.is_empty() {
        return Ok(Vec::new());
    }
    let mut cards = Vec::new();
    for &owner in owners {
        let top = state
            .scry_candidates(owner, count)
            .map_err(|error| effect_error(entry, error))?;
        cards.extend(top);
    }
    let arrivals =
        move_library_cards_with_cause(state, catalog, entry, &cards, Zone::Graveyard, None)?;
    Ok(arrivals
        .into_iter()
        .filter(|arrival| arrival.destination == Zone::Graveyard)
        .filter_map(|arrival| {
            state
                .object(arrival.object)
                .ok()
                .filter(|card| card.zone == Zone::Graveyard)
                .map(|_| arrival.object)
        })
        .collect())
}

fn mill_players_fraction(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    owners: &[SeatId],
    amount: &AmountExpr,
) -> Result<Vec<ObjectRef>, Error> {
    if owners.is_empty() {
        return Ok(Vec::new());
    }
    let mut cards = Vec::new();
    for &owner in owners {
        let lib_len = i32::try_from(state.objects_in(owner, Zone::Library).len())
            .map_err(|_| invalid_state("library size exceeds signed i32 range"))?;
        let count = super::amounts::magnitude_with_subject(state, catalog, entry, amount, lib_len)?;
        let count = usize::try_from(count)
            .map_err(|_| invalid_state("mill amount exceeds addressable library bound"))?;
        if count > 0 {
            let top = state
                .scry_candidates(owner, count)
                .map_err(|error| effect_error(entry, error))?;
            cards.extend(top);
        }
    }
    if cards.is_empty() {
        return Ok(Vec::new());
    }
    let arrivals =
        move_library_cards_with_cause(state, catalog, entry, &cards, Zone::Graveyard, None)?;
    Ok(arrivals
        .into_iter()
        .filter(|arrival| arrival.destination == Zone::Graveyard)
        .filter_map(|arrival| {
            state
                .object(arrival.object)
                .ok()
                .filter(|card| card.zone == Zone::Graveyard)
                .map(|_| arrival.object)
        })
        .collect())
}

/// Exile the top `count` cards of each resolved owner's library without
/// granting a play permission. Empty libraries are clean no-ops. When
/// `face_down` is true, cards arriving in exile are marked face-down.
fn exile_top_players(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    owners: &[SeatId],
    count: usize,
    face_down: bool,
) -> Result<Vec<ObjectRef>, Error> {
    if count == 0 || owners.is_empty() {
        return Ok(Vec::new());
    }
    let mut cards = Vec::new();
    for &owner in owners {
        let top = state
            .scry_candidates(owner, count)
            .map_err(|error| effect_error(entry, error))?;
        cards.extend(top);
    }
    if cards.is_empty() {
        return Ok(Vec::new());
    }
    let arrivals = move_library_cards_with_cause(state, catalog, entry, &cards, Zone::Exile, None)?;
    let mut exiled = Vec::new();
    for arrival in arrivals {
        if arrival.destination != Zone::Exile {
            continue;
        }
        if let Ok(card) = state.object_mut(arrival.object) {
            if card.zone == Zone::Exile {
                if face_down {
                    card.face_down = true;
                }
                exiled.push(arrival.object);
            }
        }
    }
    Ok(exiled)
}

/// Filter actually-milled graveyard references against `predicate` using live
/// graveyard characteristics.
fn filter_milled_candidates(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    milled: &[ObjectRef],
    predicate: &ObjectPredicate,
) -> Result<Vec<ObjectRef>, Error> {
    let context = MatchContext {
        controller: entry.object.controller,
        source: bindings::live_battlefield_source(state, entry),
    };
    let mut candidates = Vec::new();
    for &object in milled {
        let Ok(card) = state.object(object) else {
            continue;
        };
        if card.zone != Zone::Graveyard {
            continue;
        }
        let Some(facts) = layers::current_characteristics(state, catalog, object)
            .map_err(|error| effect_error(entry, error))?
        else {
            continue;
        };
        if layers::predicates::matches_with_state(
            state, catalog, card, &facts, predicate, context,
        ) {
            candidates.push(object);
        }
    }
    Ok(candidates)
}

/// Put the top `count` cards of `owner`'s library into their graveyard (CR 701.13).
pub(super) fn mill(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    owner: SeatId,
    count: usize,
) -> Result<(), Error> {
    mill_players(state, catalog, entry, &[owner], count).map(|_| ())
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
    current_instruction(catalog, entry, &path, instruction.clone())?;
    match &instruction.clone() {
        LibraryInstruction::RevealUntil {
            predicate_groups,
            selection,
            stop_count,
            selected_destination,
            entry_tapped,
            remainder_destination,
            remainder_order,
        } => {
            return super::reveal_until::begin(
                state,
                catalog,
                entry,
                path,
                instruction,
                predicate_groups,
                *selection,
                *stop_count,
                *selected_destination,
                *entry_tapped,
                *remainder_destination,
                *remainder_order,
            );
        }
        LibraryInstruction::Mill { count, player } => {
            let owners = resolve_mill_owners(state, entry, *player)?;
            mill_players(state, catalog, entry, &owners, usize::from(*count))?;
            return Ok(LibraryProgress::Complete);
        }
        LibraryInstruction::ExileTop {
            count,
            player,
            face_down,
        } => {
            let owners = resolve_mill_owners(state, entry, *player)?;
            exile_top_players(
                state,
                catalog,
                entry,
                &owners,
                usize::from(*count),
                *face_down,
            )?;
            return Ok(LibraryProgress::Complete);
        }
        LibraryInstruction::MillAmount { amount, player } => {
            let owners = resolve_mill_owners(state, entry, *player)?;
            if super::amounts::contains_fraction_of_subject(amount) {
                mill_players_fraction(state, catalog, entry, &owners, amount)?;
                return Ok(LibraryProgress::Complete);
            }
            let count = super::amounts::magnitude(state, catalog, entry, amount)?;
            let count = usize::try_from(count)
                .map_err(|_| invalid_state("mill amount exceeds addressable library bound"))?;
            if count == 0 {
                return Ok(LibraryProgress::Complete);
            }
            mill_players(state, catalog, entry, &owners, count)?;
            return Ok(LibraryProgress::Complete);
        }
        LibraryInstruction::MillAndFollowup {
            count,
            player,
            followup:
                MillFollowup::FilteredMilledToHand {
                    maximum,
                    predicate,
                    ..
                },
        } => {
            let owners = resolve_mill_owners(state, entry, *player)?;
            let milled = mill_players(state, catalog, entry, &owners, usize::from(*count))?;
            if *maximum == 0 {
                return Ok(LibraryProgress::Complete);
            }
            let candidates = filter_milled_candidates(state, catalog, entry, &milled, predicate)?;
            if candidates.is_empty() {
                return Ok(LibraryProgress::Complete);
            }
            return Ok(LibraryProgress::Pending(LibraryRequest {
                stack: entry.id,
                actor: entry.object.controller,
                path,
                instruction: instruction.clone(),
                inspected: candidates,
                subject: None,
            }));
        }
        LibraryInstruction::MillAmountAndFollowup {
            amount,
            player,
            followup:
                MillFollowup::FilteredMilledToHand {
                    maximum,
                    predicate,
                    ..
                },
        } => {
            let owners = resolve_mill_owners(state, entry, *player)?;
            let milled = if super::amounts::contains_fraction_of_subject(amount) {
                mill_players_fraction(state, catalog, entry, &owners, amount)?
            } else {
                let count = super::amounts::magnitude(state, catalog, entry, amount)?;
                let count = usize::try_from(count)
                    .map_err(|_| invalid_state("mill amount exceeds addressable library bound"))?;
                if count == 0 {
                    return Ok(LibraryProgress::Complete);
                }
                mill_players(state, catalog, entry, &owners, count)?
            };
            if milled.is_empty() {
                return Ok(LibraryProgress::Complete);
            }
            if *maximum == 0 {
                return Ok(LibraryProgress::Complete);
            }
            let candidates = filter_milled_candidates(state, catalog, entry, &milled, predicate)?;
            if candidates.is_empty() {
                return Ok(LibraryProgress::Complete);
            }
            return Ok(LibraryProgress::Pending(LibraryRequest {
                stack: entry.id,
                actor: entry.object.controller,
                path,
                instruction: instruction.clone(),
                inspected: candidates,
                subject: None,
            }));
        }
        LibraryInstruction::Explore { target } => {
            return begin_explore(state, catalog, entry, path, instruction.clone(), *target);
        }
        _ => {}
    }
    let inspected = inspect(state, entry, instruction.clone())?;
    match &instruction.clone() {
        LibraryInstruction::Scry { count } => {
            state
                .begin_scry_knowledge(entry.object.controller, usize::from(*count), &inspected)
                .map_err(|error| effect_error(entry, error))?;
            if inspected.is_empty() {
                publish(
                    state,
                    catalog,
                    entry,
                    entry.object.controller,
                    entry.object.controller,
                    LibraryActionKind::Scry {
                        requested: u32::from(*count),
                        looked: 0,
                        bottom: 0,
                    },
                )?;
                return Ok(LibraryProgress::Complete);
            }
        }
        LibraryInstruction::Surveil { count } => {
            state
                .begin_scry_knowledge(entry.object.controller, usize::from(*count), &inspected)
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

    pub(super) fn reveal_until_bottom_request(
        entry: &StackEntry,
        actor: SeatId,
        path: InstructionPath,
        instruction: LibraryInstruction,
        remainder: Vec<ObjectRef>,
    ) -> Self {
        Self {
            stack: entry.id,
            actor,
            path,
            instruction,
            inspected: remainder,
            subject: None,
        }
    }

    pub(crate) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        current_instruction(catalog, entry, &self.path, self.instruction.clone())?;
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
        if is_mill_followup(&self.instruction) {
            let allowed: BTreeSet<ObjectRef> = self.inspected.iter().copied().collect();
            if entry.object.controller != self.actor
                || self.inspected.is_empty()
                || allowed.len() != self.inspected.len()
                || self.inspected.iter().any(|&object| {
                    !state
                        .object(object)
                        .is_ok_and(|card| card.zone == Zone::Graveyard)
                })
            {
                return Err(invalid_state(
                    "held mill followup no longer matches its actor or milled graveyard candidates",
                ));
            }
            return Ok(());
        }
        if matches!(self.instruction, LibraryInstruction::RevealUntil { .. }) {
            let allowed: BTreeSet<ObjectRef> = self.inspected.iter().copied().collect();
            if entry.object.controller != self.actor
                || self.inspected.len() < 2
                || allowed.len() != self.inspected.len()
                || state
                    .scry_candidates(self.actor, self.inspected.len())
                    .map_err(|error| effect_error(entry, error))?
                    != self.inspected
                || !self
                    .inspected
                    .iter()
                    .all(|&reference| state.library_known_to(self.actor, reference))
            {
                return Err(invalid_state(
                    "held reveal-until remainder no longer matches its actor or library prefix",
                ));
            }
            return Ok(());
        }
        if entry.object.controller != self.actor
            || inspect(state, entry, self.instruction.clone())? != self.inspected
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
            instruction: self.instruction.clone(),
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
            LibraryInstruction::MillAndFollowup {
                followup:
                    MillFollowup::FilteredMilledToHand {
                        minimum, maximum, ..
                    },
                ..
            }
            | LibraryInstruction::MillAmountAndFollowup {
                followup:
                    MillFollowup::FilteredMilledToHand {
                        minimum, maximum, ..
                    },
                ..
            } => {
                let candidates_len = u16::try_from(self.inspected.len())
                    .map_err(|_| invalid_state("mill followup candidates exceed issued bound"))?;
                let min = minimum.min(candidates_len);
                let max = maximum.min(candidates_len);
                Ok(vec![ChoiceSlot {
                    id: MILL_FOLLOWUP_CARDS.into(),
                    min,
                    max,
                    options: self
                        .inspected
                        .iter()
                        .map(|&object| ChoiceValue::Target {
                            target: Target::Object { object },
                        })
                        .collect(),
                }])
            }
            LibraryInstruction::RevealUntil { .. } => {
                let count = u16::try_from(self.inspected.len()).map_err(|_| {
                    invalid_state("reveal-until bottom order exceeds issued bound")
                })?;
                Ok(vec![ChoiceSlot {
                    id: super::reveal_until::REVEAL_UNTIL_BOTTOM.into(),
                    min: count,
                    max: count,
                    options: self
                        .inspected
                        .iter()
                        .map(|&object| ChoiceValue::Target {
                            target: Target::Object { object },
                        })
                        .collect(),
                }])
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
            LibraryInstruction::MillAndFollowup {
                followup:
                    MillFollowup::FilteredMilledToHand {
                        minimum, maximum, ..
                    },
                ..
            }
            | LibraryInstruction::MillAmountAndFollowup {
                followup:
                    MillFollowup::FilteredMilledToHand {
                        minimum, maximum, ..
                    },
                ..
            } => {
                let candidates_len = self.inspected.len();
                let min = usize::from(minimum).min(candidates_len);
                let max = usize::from(maximum).min(candidates_len);
                let allowed: BTreeSet<ObjectRef> = self.inspected.iter().copied().collect();
                if selection.choices.len() != 1 {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Expected one mill followup card selection slot",
                    ));
                }
                let choice = &selection.choices[0];
                if choice.slot != MILL_FOLLOWUP_CARDS {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Unexpected mill followup selection slot",
                    ));
                }
                let mut seen = BTreeSet::new();
                let mut chosen = Vec::with_capacity(choice.values.len());
                for value in &choice.values {
                    let ChoiceValue::Target {
                        target: Target::Object { object },
                    } = value
                    else {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "Expected an offered milled card object",
                        ));
                    };
                    if !allowed.contains(object) || !seen.insert(*object) {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "Milled card was duplicated or outside the current offer",
                        ));
                    }
                    let card = state
                        .object(*object)
                        .map_err(|error| effect_error(entry, error))?;
                    if card.zone != Zone::Graveyard {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "Selected milled card is no longer in a graveyard",
                        ));
                    }
                    chosen.push(*object);
                }
                if chosen.len() < min || chosen.len() > max {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Selected milled card count is outside the permitted range",
                    ));
                }
                if !chosen.is_empty() {
                    move_library_cards_with_cause(
                        state,
                        catalog,
                        entry,
                        &chosen,
                        Zone::Hand,
                        cause(entry),
                    )?;
                }
                Ok(())
            }
            LibraryInstruction::RevealUntil { .. } => {
                let bottom = super::reveal_until::decode_bottom_order(selection, &self.inspected)?;
                state
                    .finish_scry(self.actor, self.inspected.len(), &self.inspected, &[], &bottom)
                    .map_err(|error| effect_error(entry, error))
            }
            _ => Err(invalid_state(
                "current library instruction has no legacy reply",
            )),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, ManaColor, ManaCost,
        TargetRequirement, fixture_catalog_v6_with_tokens,
    };
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    const MILL_SPELL: &str = "20000000-0000-0000-0000-000000000001";
    const MILL_CARD: &str = "20000000-0000-0000-0000-000000000002";

    fn card_def(
        id: &str,
        card_type: CardType,
        targets: Vec<TargetRequirement>,
        instructions: Vec<Operation>,
    ) -> CardDefinition {
        let pin = "1".repeat(64);
        let abilities = vec![AbilityDefinition {
            id: format!("{id}:spell"),
            kind: AbilityKind::Spell,
            targets,
            instructions,
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }];
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: id.into(),
            card_types: vec![card_type],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::Blue],
            color_identity: vec![ManaColor::Blue],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities,
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    fn mill_fixture(
        player_count: u16,
        instruction: LibraryInstruction,
        targets: Vec<Target>,
    ) -> (Catalog, State, StackEntry) {
        let reqs = if matches!(
            instruction,
            LibraryInstruction::Mill {
                player: MillPlayer::Target { .. },
                ..
            } | LibraryInstruction::MillAmount {
                player: MillPlayer::Target { .. },
                ..
            } | LibraryInstruction::MillAndFollowup {
                player: MillPlayer::Target { .. },
                ..
            } | LibraryInstruction::MillAmountAndFollowup {
                player: MillPlayer::Target { .. },
                ..
            }
        ) {
            vec![TargetRequirement::Player]
        } else {
            Vec::new()
        };
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                card_def(
                    MILL_SPELL,
                    CardType::Sorcery,
                    reqs,
                    vec![Operation::Library { instruction }],
                ),
                card_def(MILL_CARD, CardType::Artifact, vec![], vec![]),
            ],
            vec![],
        )
        .unwrap();
        let mut cards = vec![FixtureCard {
            definition: MILL_SPELL.into(),
            owner: SeatId(0),
            controller: SeatId(0),
            zone: Zone::Hand,
            tapped: false,
            commander: false,
        }];
        for seat in 0..player_count {
            for _ in 0..3 {
                cards.push(FixtureCard {
                    definition: MILL_CARD.into(),
                    owner: SeatId(seat),
                    controller: SeatId(seat),
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                });
            }
        }
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-mill-players".into(),
                seed: 11,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: (0..player_count)
                    .map(|seat| FixturePlayer {
                        label: format!("P{seat}"),
                        life: 40,
                    })
                    .collect(),
                cards,
            },
        )
        .unwrap();
        let spell_id = state.objects_in(SeatId(0), Zone::Hand)[0];
        let spell_ref = state.card(spell_id).unwrap().reference();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(SeatId(0)))
            .unwrap();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            object: StackObject {
                controller: SeatId(0),
                kind: StackKind::Spell,
                source: Some(stack_source),
                program: ProgramRef {
                    card: MILL_SPELL.into(),
                    ability: Some(format!("{MILL_SPELL}:spell")),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        (catalog, state, entry)
    }

    #[test]
    fn mill_player_variants_route_to_matching_graveyards() {
        let cases = [
            (
                MillPlayer::Controller,
                vec![],
                [2, 0, 0],
            ),
            (
                MillPlayer::Target { slot: 0 },
                vec![Target::Player { seat: SeatId(2) }],
                [0, 0, 2],
            ),
            (
                MillPlayer::Opponents,
                vec![],
                [0, 2, 2],
            ),
            (
                MillPlayer::AllActive,
                vec![],
                [2, 2, 2],
            ),
        ];
        for (player, targets, expected_gy) in cases {
            let instruction = LibraryInstruction::Mill { count: 2, player };
            let (catalog, mut state, entry) = mill_fixture(3, instruction.clone(), targets);
            let progress = begin(
                &mut state,
                &catalog,
                &entry,
                InstructionPath::flat(0).unwrap(),
                instruction,
            )
            .unwrap();
            assert!(matches!(progress, LibraryProgress::Complete));
            for (seat, expected) in expected_gy.into_iter().enumerate() {
                let seat_id = SeatId(seat as u16);
                assert_eq!(
                    state.objects_in(seat_id, Zone::Graveyard).len(),
                    expected,
                    "player {player:?} seat {seat} graveyard"
                );
                assert_eq!(
                    state.objects_in(seat_id, Zone::Library).len(),
                    3 - expected,
                    "player {player:?} seat {seat} library"
                );
            }
        }
    }

    #[test]
    fn mill_target_rejects_non_player_target() {
        let instruction = LibraryInstruction::Mill {
            count: 1,
            player: MillPlayer::Target { slot: 0 },
        };
        let (catalog, mut state, mut entry) = mill_fixture(2, instruction.clone(), vec![]);
        let card_id = state.objects_in(SeatId(1), Zone::Library)[0];
        let obj = state.card(card_id).unwrap().reference();
        entry.object.targets = vec![Target::Object { object: obj }];
        assert!(
            begin(
                &mut state,
                &catalog,
                &entry,
                InstructionPath::flat(0).unwrap(),
                instruction,
            )
            .is_err()
        );
    }

    #[test]
    fn mill_amount_evaluates_dynamic_magnitude_and_noops_on_zero() {
        use crate::game::artifacts::quantity::AmountExpr;

        let cases = [
            (AmountExpr::Fixed(2), MillPlayer::Controller, vec![], [2, 0]),
            (
                AmountExpr::Fixed(2),
                MillPlayer::Target { slot: 0 },
                vec![Target::Player { seat: SeatId(1) }],
                [0, 2],
            ),
            (AmountExpr::Fixed(0), MillPlayer::Controller, vec![], [0, 0]),
            (AmountExpr::Fixed(-2), MillPlayer::Controller, vec![], [0, 0]),
        ];
        for (amount, player, targets, expected_gy) in cases {
            let instruction = LibraryInstruction::MillAmount { amount, player };
            let (catalog, mut state, entry) = mill_fixture(2, instruction.clone(), targets);
            let progress = begin(
                &mut state,
                &catalog,
                &entry,
                InstructionPath::flat(0).unwrap(),
                instruction,
            )
            .unwrap();
            assert!(matches!(progress, LibraryProgress::Complete));
            for (seat, expected) in expected_gy.into_iter().enumerate() {
                let seat_id = SeatId(seat as u16);
                assert_eq!(
                    state.objects_in(seat_id, Zone::Graveyard).len(),
                    expected,
                    "player {player:?} seat {seat} graveyard"
                );
                assert_eq!(
                    state.objects_in(seat_id, Zone::Library).len(),
                    3 - expected,
                    "player {player:?} seat {seat} library"
                );
            }
        }
    }

    #[test]
    fn mill_amount_and_followup_offers_and_moves_filtered_milled_card() {
        use crate::game::artifacts::quantity::AmountExpr;
        use crate::game::wire::ChoiceInput;

        let instruction = LibraryInstruction::MillAmountAndFollowup {
            amount: AmountExpr::Fixed(2),
            player: MillPlayer::Controller,
            followup: MillFollowup::FilteredMilledToHand {
                minimum: 0,
                maximum: 1,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_any: vec![CardType::Artifact],
                    ..ObjectPredicate::default()
                },
            },
        };
        let (catalog, mut state, entry) = mill_fixture(2, instruction.clone(), vec![]);
        let progress = begin(
            &mut state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
            instruction,
        )
        .unwrap();
        let LibraryProgress::Pending(request) = progress else {
            panic!("expected pending mill amount followup request");
        };
        assert_eq!(request.inspected.len(), 2);
        let offered = request.slots(&state, &catalog, &entry).unwrap();
        assert_eq!(offered.len(), 1);
        assert_eq!(offered[0].id, MILL_FOLLOWUP_CARDS);
        assert_eq!(offered[0].min, 0);
        assert_eq!(offered[0].max, 1);
        assert_eq!(offered[0].options.len(), 2);

        let chosen = request.inspected[0];
        let selection = Selection {
            choices: vec![ChoiceInput {
                slot: MILL_FOLLOWUP_CARDS.into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object: chosen },
                }],
            }],
        };
        request
            .resume(&mut state, &catalog, &entry, &selection)
            .unwrap();
        assert_eq!(state.objects_in(SeatId(0), Zone::Library).len(), 1);
        assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 1);
        assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 1);
        assert_eq!(state.card(chosen.id).unwrap().zone, Zone::Hand);
    }

    #[test]
    fn mill_amount_and_followup_zero_is_noop() {
        use crate::game::artifacts::quantity::AmountExpr;

        let instruction = LibraryInstruction::MillAmountAndFollowup {
            amount: AmountExpr::Fixed(0),
            player: MillPlayer::Controller,
            followup: MillFollowup::FilteredMilledToHand {
                minimum: 0,
                maximum: 1,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_any: vec![CardType::Artifact],
                    ..ObjectPredicate::default()
                },
            },
        };
        let (catalog, mut state, entry) = mill_fixture(2, instruction.clone(), vec![]);
        let progress = begin(
            &mut state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
            instruction,
        )
        .unwrap();
        assert!(matches!(progress, LibraryProgress::Complete));
        assert_eq!(state.objects_in(SeatId(0), Zone::Library).len(), 3);
        assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 0);
        assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 0);
    }

    #[test]
    fn exile_top_controller_moves_top_card_face_up_and_handles_empty_library() {
        let instruction = LibraryInstruction::ExileTop {
            count: 1,
            player: MillPlayer::Controller,
            face_down: false,
        };
        let (catalog, mut state, entry) = mill_fixture(2, instruction.clone(), vec![]);
        let top_before = *state.objects_in(SeatId(0), Zone::Library).last().unwrap();

        let progress = begin(
            &mut state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
            instruction.clone(),
        )
        .unwrap();
        assert!(matches!(progress, LibraryProgress::Complete));
        assert_eq!(state.objects_in(SeatId(0), Zone::Library).len(), 2);
        let exiled = state.objects_in(SeatId(0), Zone::Exile);
        assert_eq!(exiled.len(), 1);
        let exiled_card = state.card(exiled[0]).unwrap();
        assert_eq!(exiled_card.zone, Zone::Exile);
        assert!(!exiled_card.face_down);
        assert_eq!(exiled_card.id, top_before);

        // Drain the rest and verify empty library is a clean no-op.
        let _ = exile_top_players(&mut state, &catalog, &entry, &[SeatId(0)], 5, false).unwrap();
        assert_eq!(state.objects_in(SeatId(0), Zone::Library).len(), 0);
        let progress = begin(
            &mut state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
            instruction,
        )
        .unwrap();
        assert!(matches!(progress, LibraryProgress::Complete));
        assert_eq!(state.objects_in(SeatId(0), Zone::Exile).len(), 3);
    }

    #[test]
    fn exile_top_opponents_and_face_down_visibility() {
        let instruction = LibraryInstruction::ExileTop {
            count: 2,
            player: MillPlayer::Opponents,
            face_down: true,
        };
        let (catalog, mut state, entry) = mill_fixture(3, instruction.clone(), vec![]);

        let progress = begin(
            &mut state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
            instruction,
        )
        .unwrap();
        assert!(matches!(progress, LibraryProgress::Complete));
        assert_eq!(state.objects_in(SeatId(0), Zone::Library).len(), 3);
        assert_eq!(state.objects_in(SeatId(0), Zone::Exile).len(), 0);
        for opp in [SeatId(1), SeatId(2)] {
            assert_eq!(state.objects_in(opp, Zone::Library).len(), 1);
            let exiled = state.objects_in(opp, Zone::Exile);
            assert_eq!(exiled.len(), 2);
            for id in exiled {
                assert!(state.card(*id).unwrap().face_down);
            }
        }
    }

    #[test]
    fn exile_top_event_recipient_resolves_damaged_player_on_ingest_trigger() {
        let instruction = LibraryInstruction::ExileTop {
            count: 1,
            player: MillPlayer::EventRecipient,
            face_down: false,
        };
        let pin = "1".repeat(64);
        let trigger_id = format!("{MILL_SPELL}:ingest");
        let trigger_card = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: MILL_SPELL.into(),
            name: MILL_SPELL.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(1),
            toughness: Some(1),
            keywords: vec![],
            colors: vec![ManaColor::Blue],
            color_identity: vec![ManaColor::Blue],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![
                AbilityDefinition {
                    id: format!("{MILL_SPELL}:spell"),
                    kind: AbilityKind::Spell,
                    targets: Vec::new(),
                    instructions: Vec::new(),
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
                AbilityDefinition {
                    id: trigger_id.clone(),
                    kind: AbilityKind::Triggered {
                        event: crate::game::artifacts::TriggerEvent::SelfEnteredBattlefield,
                    },
                    targets: Vec::new(),
                    instructions: vec![Operation::Library {
                        instruction: instruction.clone(),
                    }],
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
            ],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                trigger_card,
                card_def(MILL_CARD, CardType::Artifact, vec![], vec![]),
            ],
            vec![],
        )
        .unwrap();
        let mut cards = vec![FixtureCard {
            definition: MILL_SPELL.into(),
            owner: SeatId(0),
            controller: SeatId(0),
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        }];
        for seat in 0..2u16 {
            for _ in 0..3 {
                cards.push(FixtureCard {
                    definition: MILL_CARD.into(),
                    owner: SeatId(seat),
                    controller: SeatId(seat),
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                });
            }
        }
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-mill-players".into(),
                seed: 11,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: (0..2u16)
                    .map(|seat| FixturePlayer {
                        label: format!("P{seat}"),
                        life: 40,
                    })
                    .collect(),
                cards,
            },
        )
        .unwrap();
        let source_id = state.objects_in(SeatId(0), Zone::Battlefield)[0];
        let source_ref = state.card(source_id).unwrap().reference();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: crate::game::events::TriggerContext::CombatHits {
                event: crate::game::events::EventId(0),
                recipient: SeatId(1),
            },
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            object: StackObject {
                controller: SeatId(0),
                kind: StackKind::TriggeredAbility,
                source: Some(source_ref),
                program: ProgramRef {
                    card: MILL_SPELL.into(),
                    ability: Some(trigger_id),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };

        let progress = begin(
            &mut state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
            instruction,
        )
        .unwrap();
        assert!(matches!(progress, LibraryProgress::Complete));
        assert_eq!(state.objects_in(SeatId(0), Zone::Library).len(), 3);
        assert_eq!(state.objects_in(SeatId(0), Zone::Exile).len(), 0);
        assert_eq!(state.objects_in(SeatId(1), Zone::Library).len(), 2);
        let exiled = state.objects_in(SeatId(1), Zone::Exile);
        assert_eq!(exiled.len(), 1);
        assert!(!state.card(exiled[0]).unwrap().face_down);
    }

    #[test]
    fn mill_amount_fraction_of_subject_evaluates_per_owner() {
        use crate::game::artifacts::quantity::RoundingMode;
        let run_case = |sizes: [usize; 3], rounding: RoundingMode| -> [usize; 3] {
            let instruction = LibraryInstruction::MillAmount {
                amount: AmountExpr::FractionOfSubject {
                    divisor: 2,
                    rounding,
                },
                player: MillPlayer::AllActive,
            };
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                card_def(
                    MILL_SPELL,
                    CardType::Sorcery,
                    vec![],
                    vec![Operation::Library {
                        instruction: instruction.clone(),
                    }],
                ),
                card_def(MILL_CARD, CardType::Artifact, vec![], vec![]),
            ],
            vec![],
        )
        .unwrap();
            let mut cards = Vec::new();
            for (seat, &count) in sizes.iter().enumerate() {
                for _ in 0..count {
                    cards.push(FixtureCard {
                        definition: MILL_CARD.into(),
                        owner: SeatId(seat as u16),
                        controller: SeatId(seat as u16),
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    });
                }
            }
            let mut state = State::from_fixture(
                &catalog,
                Fixture {
                    game_id: "fixture-mill-fraction".into(),
                    seed: 13,
                    first_player: SeatId(0),
                    config: GameConfig::default(),
                    players: (0..3u16)
                        .map(|seat| FixturePlayer {
                            label: format!("P{seat}"),
                            life: 40,
                        })
                        .collect(),
                    cards,
                },
            )
            .unwrap();
            let entry = StackEntry {
                id: StackId(1),
                note: None,
                public_announcement: None,
                paid_cost: None,
                previous_effect_result: None,
                action_announcement: None,
                trigger_context: Default::default(),
                trigger_source_damage: None,
                triggered_modes: Vec::new(),
                triggered_target_groups: Vec::new(),
                triggered_damage_shares: Vec::new(),
                trigger_declaration: None,
                trigger_occurrence: None,
                counter_target_snapshot: None,
                is_copy: false,
                ward_payment: None,
                object: StackObject {
                    controller: SeatId(0),
                    kind: StackKind::Spell,
                    source: None,
                    program: ProgramRef {
                        card: MILL_SPELL.into(),
                        ability: Some(format!("{MILL_SPELL}:spell")),
                    },
                    targets: Vec::new(),
                },
                instruction: 0,
                targets_checked: true,
                reflexive_body: Vec::new(),
                reflexive_paid_x: None,
            };
            let progress = begin(
                &mut state,
                &catalog,
                &entry,
                InstructionPath::flat(0).unwrap(),
                instruction,
            )
            .unwrap();
            assert!(matches!(progress, LibraryProgress::Complete));
            [
                state.objects_in(SeatId(0), Zone::Graveyard).len(),
                state.objects_in(SeatId(1), Zone::Graveyard).len(),
                state.objects_in(SeatId(2), Zone::Graveyard).len(),
            ]
        };

        assert_eq!(run_case([0, 1, 3], RoundingMode::Up), [0, 1, 2]);
        assert_eq!(run_case([0, 1, 3], RoundingMode::Down), [0, 0, 1]);
        assert_eq!(run_case([2, 4, 5], RoundingMode::Up), [1, 2, 3]);
        assert_eq!(run_case([2, 4, 5], RoundingMode::Down), [1, 2, 2]);
    }
}
