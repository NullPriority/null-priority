//! Whole-hand and random-hand discard wheels (`Operation::DiscardHands`).

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use self::optional::RequestExt5;
pub use np_rules_state_data::effects::discard_hands::DiscardHandsMove;

use std::collections::{BTreeMap, BTreeSet};

use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::{CardType, Operation, RecipientRef};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::PendingInstruction;
use np_rules_state_data::events::damage::DamageTarget;
use np_rules_state_data::events::occurrences::TriggerContext;
use np_rules_state_data::events::{
    EventId, EventKind, LibraryPlacement, ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProposal,
    ZoneSelection,
};
use np_rules_state_data::scheduler::{SchedulerEvent, StackEntry, Step};
use np_rules_state_data::state::{LibraryPosition, ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::Error;

use crate::compat::{completed, effect_error, invalid_state, pending_effect};
use crate::host::{
    DepartureDemand, DrawMode, DrawProgress, DrawReplacementOutcome, DrawResult,
    DrawWithReplacementResult, EffectProgress, EffectsLibraryHost, ZoneDraft, ZoneProgress,
};

pub mod optional;

const RANDOM_DISCARD_STREAM: &str = "discard-random";

pub trait DiscardHandsMoveExt: Sized {
    fn actor(&self) -> SeatId;
    fn path(&self) -> &InstructionPath;
    fn choice(&self) -> &ZoneChoice;
    fn validate_random_recipient(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        players: &RecipientRef,
        count: u32,
    ) -> Result<(), Error>;
    fn validate(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn resume(
        self,
        host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selected: ZoneSelection,
    ) -> Result<EffectProgress, Error>;
}

impl DiscardHandsMoveExt for DiscardHandsMove {
    fn actor(&self) -> SeatId {
        self.continuation.choice().actor
    }
    fn path(&self) -> &InstructionPath {
        &self.path
    }
    fn choice(&self) -> &ZoneChoice {
        self.continuation.choice()
    }
    fn validate_random_recipient(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        players: &RecipientRef,
        count: u32,
    ) -> Result<(), Error> {
        let order = resolve_random_players(host, state, catalog, entry, players)?;
        let [owner] = order.as_slice() else {
            return Err(invalid_state(
                "random discard lost its sole live recipient",
            ));
        };
        let hand = state
            .hand_objects(*owner)
            .map_err(|error| effect_error(entry, error))?;
        if order != self.order
            || self.owners.iter().any(|seat| seat != owner)
            || self.objects.len()
                != usize::try_from(count)
                    .unwrap_or(usize::MAX)
                    .min(hand.len())
            || self.objects.iter().any(|object| !hand.contains(object))
            || self.objects.iter().collect::<BTreeSet<_>>().len() != self.objects.len()
        {
            return Err(invalid_state(
                "held random discard differs from its count or hand",
            ));
        }
        Ok(())
    }
    fn validate(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if !entry.targets_checked || entry.id != self.stack || entry.object.controller != self.actor
        {
            return Err(invalid_state(
                "held discard-hands move no longer matches its active stack entry",
            ));
        }
        match host.operation_at(catalog, entry, &self.path)? {
            Operation::OptionalWholeHandRedraw { plan } if self.draw_offset.is_none() => {
                return optional::validate_move(host, state, catalog, entry, self, *plan);
            }
            Operation::DrawRevealDiscardNonland if self.draw_offset.is_none() => {
                let actor = entry.object.controller;
                let objects = revealed_nonland_draws(host, state, catalog, entry)?;
                if self.order != [actor]
                    || self.objects != objects
                    || self.owners != vec![actor; objects.len()]
                {
                    return Err(invalid_state(
                        "held discard differs from the revealed card draw",
                    ));
                }
            }
            Operation::ShuffleHandThenDraw { all_players } if self.draw_offset.is_none() => {
                let (order, owners, objects) =
                    shuffle_snapshot(host, state, catalog, entry, *all_players)?;
                if objects.is_empty()
                    || order != self.order
                    || owners != self.owners
                    || objects != self.objects
                {
                    return Err(invalid_state(
                        "held hand shuffle no longer matches live hands",
                    ));
                }
                let (proposals, options) = shuffle_batch(host, state, entry, &objects)?;
                if proposals != self.continuation.proposals()
                    || &options != self.continuation.options()
                {
                    return Err(invalid_state(
                        "held hand shuffle changed proposals or options",
                    ));
                }
                return host
                    .validate_zone_continuation(state, catalog, &self.continuation)
                    .map_err(|err| effect_error(entry, err));
            }
            Operation::DiscardRandomAmount { amount } if self.draw_offset.is_none() => {
                let count = host.amounts_magnitude(state, catalog, entry, amount)?;
                self.validate_random_recipient(
                    host,
                    state,
                    catalog,
                    entry,
                    &RecipientRef::AnnouncedTarget { slot: 0 },
                    count,
                )?;
            }
            Operation::DiscardHands {
                players: players @ (RecipientRef::ContextPlayer | RecipientRef::DeclaredAttack),
                random_count: Some(1),
            } if self.draw_offset.is_none() => {
                self.validate_random_recipient(host, state, catalog, entry, players, 1)?;
            }
            Operation::DiscardHands {
                players: RecipientRef::ContextPlayer,
                random_count: None,
            } if self.draw_offset.is_none() => {
                validate_context_discard_player(host, state, entry, false)?;
                let order = resolve_live_players_apnap(
                    host,
                    state,
                    catalog,
                    entry,
                    &RecipientRef::ContextPlayer,
                )?;
                let mut owners = Vec::new();
                let mut objects = Vec::new();
                for &seat in &order {
                    for card in state
                        .hand_objects(seat)
                        .map_err(|error| effect_error(entry, error))?
                    {
                        owners.push(seat);
                        objects.push(card);
                    }
                }
                if order != self.order || owners != self.owners || objects != self.objects {
                    return Err(invalid_state("held event discard lost its exact hand"));
                }
            }
            Operation::DiscardHands {
                players: players @ RecipientRef::AnnouncedPlayerSet { .. },
                random_count: None,
            } if self.draw_offset.is_none() => {
                let order = resolve_live_players_apnap(host, state, catalog, entry, players)?;
                let mut owners = Vec::new();
                let mut objects = Vec::new();
                for &seat in &order {
                    for card in state
                        .hand_objects(seat)
                        .map_err(|error| effect_error(entry, error))?
                    {
                        owners.push(seat);
                        objects.push(card);
                    }
                }
                if order != self.order || owners != self.owners || objects != self.objects {
                    return Err(invalid_state(
                        "held selected-player discard lost its original hands",
                    ));
                }
            }
            Operation::DiscardHandsDrawGreatest if self.draw_offset == Some(0) => {
                let order = resolve_live_players_apnap(
                    host,
                    state,
                    catalog,
                    entry,
                    &RecipientRef::AllPlayers,
                )?;
                let mut owners = Vec::new();
                let mut objects = Vec::new();
                for &seat in &order {
                    for card in state
                        .hand_objects(seat)
                        .map_err(|error| effect_error(entry, error))?
                    {
                        owners.push(seat);
                        objects.push(card);
                    }
                }
                if order != self.order || owners != self.owners || objects != self.objects {
                    return Err(invalid_state("held wheel does not match the live hands"));
                }
            }
            Operation::DiscardHands { .. } if self.draw_offset.is_none() => {}
            Operation::DiscardHandsThenDraw { draw_offset, .. }
                if self.draw_offset == Some(*draw_offset) => {}
            _ => {
                return Err(invalid_state(
                    "held discard-hands move no longer matches its authored operand",
                ));
            }
        }
        if self.objects.is_empty() || self.owners.len() != self.objects.len() {
            return Err(invalid_state(
                "held discard-hands move has mismatched owners and objects",
            ));
        }
        let (proposals, options, _) = build_batch(host, state, entry, self.actor, &self.objects)?;
        if proposals != self.continuation.proposals() || &options != self.continuation.options() {
            return Err(invalid_state(
                "held discard-hands move changed its checked proposals or options",
            ));
        }
        host.validate_zone_continuation(state, catalog, &self.continuation)
            .map_err(|error| effect_error(entry, error))
    }
    fn resume(
        self,
        host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selected: ZoneSelection,
    ) -> Result<EffectProgress, Error> {
        if let Operation::OptionalWholeHandRedraw { plan } =
            host.operation_at(catalog, entry, &self.path)?
        {
            let plan = *plan;
            self.validate(host, state, catalog, entry)?;
            let progress = host
                .resume_zone_change(state, catalog, self.continuation.clone(), selected)
                .map_err(|error| effect_error(entry, error))?;
            return optional::finish_move(host, state, catalog, entry, &self.path, plan, progress);
        }
        let op = host.operation_at(catalog, entry, &self.path)?;
        let shuffle = matches!(op, Operation::ShuffleHandThenDraw { .. });
        let greatest = matches!(op, Operation::DiscardHandsDrawGreatest);
        if shuffle || greatest || matches!(op, Operation::DrawRevealDiscardNonland) {
            self.validate(host, state, catalog, entry)?;
        }
        let progress = host
            .resume_zone_change(state, catalog, self.continuation, selected)
            .map_err(|error| effect_error(entry, error))?;
        if shuffle {
            return finish_shuffle(
                host,
                state,
                catalog,
                entry,
                self.path,
                self.order,
                self.owners,
                self.objects,
                progress,
            );
        }
        finish_commit(
            host,
            state,
            catalog,
            entry,
            self.path,
            self.actor,
            self.order,
            self.owners,
            self.objects,
            self.draw_offset,
            greatest,
            progress,
        )
    }
}

pub fn execute(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    players: &RecipientRef,
    random_count: Option<u32>,
) -> Result<EffectProgress, Error> {
    if !entry.targets_checked {
        return Err(invalid_state(
            "discard hands has not passed resolution preflight",
        ));
    }
    if matches!(random_count, Some(0)) {
        return Err(invalid_state("random discard count must be positive"));
    }
    let actor = entry.object.controller;
    if *players == RecipientRef::ContextPlayer && random_count.is_none() {
        validate_context_discard_player(host, state, entry, false)?;
    }
    let order = if random_count.is_some() {
        resolve_random_players(host, state, catalog, entry, players)?
    } else {
        resolve_live_players_apnap(host, state, catalog, entry, players)?
    };
    let (owners, objects) = collect_discard_objects(host, state, entry, &order, random_count)?;
    if objects.is_empty() {
        return Ok(completed(false));
    }
    let (proposals, options, _) = build_batch(host, state, entry, actor, &objects)?;
    let progress = host
        .prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(|error| effect_error(entry, error))?;
    finish_commit(
        host,
        state,
        catalog,
        entry,
        path.clone(),
        actor,
        order,
        owners,
        objects,
        None,
        false,
        progress,
    )
}

pub fn execute_then_draw(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    players: &RecipientRef,
    draw_offset: i32,
) -> Result<EffectProgress, Error> {
    execute_wheel(host, state, catalog, entry, path, players, draw_offset, false)
}

#[allow(clippy::too_many_arguments)]
pub fn execute_wheel(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    players: &RecipientRef,
    draw_offset: i32,
    greatest: bool,
) -> Result<EffectProgress, Error> {
    if greatest && (draw_offset != 0 || !matches!(players, RecipientRef::AllPlayers)) {
        return Err(invalid_state(
            "greatest discard count needs all players and no offset",
        ));
    }
    if !entry.targets_checked {
        return Err(invalid_state(
            "discard hands then draw has not passed resolution preflight",
        ));
    }
    let actor = entry.object.controller;
    let order = resolve_live_players_apnap(host, state, catalog, entry, players)?;
    let (owners, objects) = collect_discard_objects(host, state, entry, &order, None)?;
    if objects.is_empty() {
        let discarded_counts = BTreeMap::new();
        let drew_any =
            draw_wheel_cards(host, state, catalog, entry, &order, &discarded_counts, draw_offset)?;
        return Ok(completed(drew_any));
    }
    let (proposals, options, _) = build_batch(host, state, entry, actor, &objects)?;
    let progress = host
        .prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(|error| effect_error(entry, error))?;
    finish_commit(
        host,
        state,
        catalog,
        entry,
        path.clone(),
        actor,
        order,
        owners,
        objects,
        Some(draw_offset),
        greatest,
        progress,
    )
}

fn revealed_nonland_draws(
    host: &dyn EffectsLibraryHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<ObjectRef>, Error> {
    let actor = entry.object.controller;
    let anchor = crate::draws::reveal_draw_anchor(host, state, entry)
        .ok_or_else(|| invalid_state("draw reveal has no resolving anchor"))?;
    let mut result = Vec::new();
    for row in host.events_after(state, anchor) {
        let EventKind::HandRevealed { owner, contents } = &row.kind else {
            continue;
        };
        let Some(draw) = row.cause.and_then(|id| host.event_at(state, id)) else {
            continue;
        };
        if draw
            .cause
            .and_then(|id| host.event_at(state, id))
            .is_none_or(|movement| movement.cause != Some(anchor))
        {
            continue;
        }
        let [card] = contents.as_slice() else {
            return Err(invalid_state(
                "draw reveal has more than one drawn occurrence",
            ));
        };
        if *owner != actor
            || !host.drawn_card_matches(state, actor, card.object, draw.id)
            || state
                .object(card.object)
                .map_err(|error| effect_error(entry, error))?
                .definition
                != card.definition
        {
            return Err(invalid_state(
                "draw reveal lacks its authoritative hand occurrence",
            ));
        }
        let definition = catalog
            .card(&card.definition)
            .ok_or_else(|| invalid_state("revealed drawn card lost its definition"))?;
        if !definition.has_type(CardType::Land) {
            result.push(card.object);
        }
    }
    Ok(result)
}

pub fn execute_revealed_draws(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    let objects = revealed_nonland_draws(host, state, catalog, entry)?;
    if objects.is_empty() {
        return Ok(completed(true));
    }
    let actor = entry.object.controller;
    let owners = vec![actor; objects.len()];
    let path = InstructionPath::flat(0)
        .ok_or_else(|| invalid_state("draw reveal lost its sole instruction path"))?;
    let (proposals, options, _) = build_batch(host, state, entry, actor, &objects)?;
    let progress = host
        .prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(|error| effect_error(entry, error))?;
    finish_commit(
        host,
        state,
        catalog,
        entry,
        path,
        actor,
        vec![actor],
        owners,
        objects,
        None,
        false,
        progress,
    )
}

fn shuffle_snapshot(
    host: &dyn EffectsLibraryHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    all_players: bool,
) -> Result<(Vec<SeatId>, Vec<SeatId>, Vec<ObjectRef>), Error> {
    let players = if all_players {
        RecipientRef::AllPlayers
    } else {
        RecipientRef::Controller
    };
    let order = resolve_live_players_apnap(host, state, catalog, entry, &players)?;
    let mut owners = Vec::new();
    let mut objects = Vec::new();
    for &seat in &order {
        for object in state
            .hand_objects(seat)
            .map_err(|err| effect_error(entry, err))?
        {
            owners.push(seat);
            objects.push(object);
        }
    }
    Ok((order, owners, objects))
}

fn shuffle_batch(
    host: &dyn EffectsLibraryHost,
    state: &State,
    entry: &StackEntry,
    objects: &[ObjectRef],
) -> Result<(Vec<ZoneProposal>, ZoneOptions), Error> {
    let mut proposals = Vec::with_capacity(objects.len());
    let mut options = ZoneOptions {
        cause: host.effect_cause(entry),
        ..Default::default()
    };
    for &object in objects {
        proposals.push(
            ZoneProposal::for_object(state, object, Zone::Library, None)
                .map_err(|err| effect_error(entry, err))?,
        );
        options.library_positions.push(LibraryPlacement {
            object,
            position: LibraryPosition::Shuffle,
        });
    }
    Ok((proposals, options))
}

pub fn execute_shuffle(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    all_players: bool,
) -> Result<EffectProgress, Error> {
    if !entry.targets_checked || catalog.schema_version() < 6 {
        return Err(invalid_state(
            "hand shuffle requires v6 and checked targets",
        ));
    }
    let (order, owners, objects) = shuffle_snapshot(host, state, catalog, entry, all_players)?;
    if objects.is_empty() {
        return complete_shuffle(host, state, catalog, entry, &order, &BTreeMap::new());
    }
    let (proposals, options) = shuffle_batch(host, state, entry, &objects)?;
    let progress = host
        .prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(|err| effect_error(entry, err))?;
    finish_shuffle(
        host,
        state,
        catalog,
        entry,
        path.clone(),
        order,
        owners,
        objects,
        progress,
    )
}

#[allow(clippy::too_many_arguments)]
fn finish_shuffle(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
    order: Vec<SeatId>,
    owners: Vec<SeatId>,
    objects: Vec<ObjectRef>,
    progress: ZoneProgress,
) -> Result<EffectProgress, Error> {
    let draft = match progress {
        ZoneProgress::Complete(draft) => draft,
        ZoneProgress::Awaiting(continuation) => {
            return Ok(pending_effect(
                entry,
                PendingInstruction::DiscardHandsMove {
                    request: DiscardHandsMove {
                        stack: entry.id,
                        path,
                        actor: entry.object.controller,
                        order,
                        owners,
                        objects,
                        draw_offset: None,
                        continuation,
                    },
                },
            ));
        }
    };
    let by_object: BTreeMap<_, _> = objects.into_iter().zip(owners).collect();
    let demands = by_object
        .keys()
        .map(|&object| (object, DepartureDemand::default()))
        .collect();
    let arrivals = host
        .commit_zone_change_with_demands(state, catalog, draft, demands)
        .map_err(|err| effect_error(entry, err))?;
    let mut counts = BTreeMap::new();
    let mut seen = BTreeSet::new();
    for arrival in arrivals {
        let owner = *by_object
            .get(&arrival.previous)
            .ok_or_else(|| invalid_state("unexpected hand shuffle arrival"))?;
        if !seen.insert(arrival.previous) {
            return Err(invalid_state("duplicate hand shuffle arrival"));
        }
        if arrival.destination == Zone::Library {
            *counts.entry(owner).or_insert(0usize) += 1;
        }
    }
    complete_shuffle(host, state, catalog, entry, &order, &counts)
}

fn complete_shuffle(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    order: &[SeatId],
    counts: &BTreeMap<SeatId, usize>,
) -> Result<EffectProgress, Error> {
    for &seat in order {
        host.shuffle_library_for_effect(state, seat, host.effect_cause(entry))
            .map_err(|err| effect_error(entry, err))?;
    }
    draw_wheel_cards(host, state, catalog, entry, order, counts, 0)?;
    Ok(completed(!order.is_empty()))
}

fn draw_wheel_cards(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    order: &[SeatId],
    discarded_counts: &BTreeMap<SeatId, usize>,
    draw_offset: i32,
) -> Result<bool, Error> {
    let cause = host.effect_cause(entry);
    let mut drew_any = false;
    for &seat in order {
        let discarded = discarded_counts.get(&seat).copied().unwrap_or(0);
        let raw_amount = (discarded as i64) + i64::from(draw_offset);
        if raw_amount <= 0 {
            continue;
        }
        let amount = raw_amount.min(i64::from(u32::MAX)) as u32;
        let total = host
            .effective_draw_amount(state, catalog, seat, amount)
            .map_err(|error| effect_error(entry, error))?;
        for _ in 0..total {
            drew_any = true;
            let progress = host
                .prepare_draw_one(state, catalog, seat, cause)
                .map_err(|error| effect_error(entry, error))?;
            let draft = match progress {
                DrawProgress::Prohibited => break,
                DrawProgress::Empty => None,
                DrawProgress::Zone(ZoneProgress::Complete(draft)) => Some(draft),
                DrawProgress::Zone(ZoneProgress::Awaiting(_)) => {
                    return Err(invalid_state(
                        "wheel discard-and-draw encountered a pending draw replacement choice",
                    ));
                }
            };
            match host
                .commit_draw_one_with_replacements(
                    state,
                    catalog,
                    seat,
                    DrawMode::DuringPlay,
                    draft,
                    cause,
                    None,
                )
                .map_err(|error| effect_error(entry, error))?
            {
                DrawWithReplacementResult::Draw(DrawResult::Prohibited) => break,
                DrawWithReplacementResult::Draw(DrawResult::Empty) => {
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
                DrawWithReplacementResult::Draw(DrawResult::Drawn { event, arrival, .. }) => {
                    let valid_observer = matches!(
                        host.event_at(state, event).map(|row| &row.kind),
                        Some(EventKind::CardDrawn { seat: actual, .. }) if *actual == seat
                    ) && host.drawn_card_matches(state, seat, arrival.object, event);
                    if !valid_observer {
                        return Err(invalid_state(
                            "committed wheel draw failed to publish its draw-count observer event",
                        ));
                    }
                }
                DrawWithReplacementResult::Draw(
                    DrawResult::Replaced { .. } | DrawResult::ExiledForTurn,
                ) => {}
                DrawWithReplacementResult::Replaced(DrawReplacementOutcome::WonEmptyLibrary {
                    ..
                }) => {
                    break;
                }
                DrawWithReplacementResult::Replaced(DrawReplacementOutcome::WinProhibited) => {}
                DrawWithReplacementResult::Replaced(DrawReplacementOutcome::Dredged { .. }) => {
                    return Err(invalid_state(
                        "unexpected dredge replacement without a selected dredge source",
                    ));
                }
            }
        }
    }
    Ok(drew_any)
}

fn resolve_random_players(
    host: &dyn EffectsLibraryHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    players: &RecipientRef,
) -> Result<Vec<SeatId>, Error> {
    if *players == RecipientRef::ContextPlayer {
        validate_context_discard_player(host, state, entry, true)?;
    }
    resolve_live_players_apnap(host, state, catalog, entry, players)
}

fn validate_context_discard_player(
    host: &dyn EffectsLibraryHost,
    state: &State,
    entry: &StackEntry,
    random: bool,
) -> Result<(), Error> {
    let event = match entry.trigger_context {
        TriggerContext::Damage { event } => event,
        TriggerContext::ActualStep { event, .. } if random => event,
        _ => {
            return Err(invalid_state(
                "event discard lacks a damage or upkeep receipt",
            ));
        }
    };
    let agrees = entry
        .trigger_occurrence
        .is_some_and(|receipt| receipt.cause == event)
        && match (
            entry.trigger_context,
            host.event_at(state, event).map(|row| &row.kind),
        ) {
            (
                TriggerContext::Damage { .. },
                Some(EventKind::Damage {
                    source,
                    target: DamageTarget::Player(target),
                    dealt,
                    ..
                }),
            ) => {
                source.object.is_some()
                    && source.object == entry.object.source
                    && *dealt > 0
                    && (random || *target != entry.object.controller)
            }
            (
                TriggerContext::ActualStep { .. },
                Some(EventKind::Scheduler(SchedulerEvent::StepBegan {
                    step: Step::Upkeep, ..
                })),
            ) => random,
            _ => false,
        };
    if !agrees {
        return Err(invalid_state(
            "event discard differs from its original positive hit or upkeep",
        ));
    }
    Ok(())
}

fn resolve_live_players_apnap(
    host: &dyn EffectsLibraryHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    players: &RecipientRef,
) -> Result<Vec<SeatId>, Error> {
    let bound: BTreeSet<SeatId> = host
        .bindings_bind_players(
            state,
            catalog,
            entry,
            players,
            "discard hands requires player recipients",
        )?
        .into_iter()
        .collect();
    Ok(host
        .apnap_order(state)
        .into_iter()
        .filter(|seat| bound.contains(seat))
        .collect())
}

fn collect_discard_objects(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    entry: &StackEntry,
    order: &[SeatId],
    random_count: Option<u32>,
) -> Result<(Vec<SeatId>, Vec<ObjectRef>), Error> {
    let mut owners = Vec::new();
    let mut objects = Vec::new();
    for &seat in order {
        let mut hand = state
            .hand_objects(seat)
            .map_err(|error| effect_error(entry, error))?;
        if hand.is_empty() {
            continue;
        }
        if let Some(count) = random_count {
            hand.sort_unstable();
            let take = usize::try_from(count).unwrap_or(usize::MAX).min(hand.len());
            if take < hand.len() {
                for index in 0..take {
                    let remaining = (hand.len() - index) as u64;
                    let offset = host
                        .random_below(state, Some(RANDOM_DISCARD_STREAM), remaining)
                        .map_err(|error| effect_error(entry, error))?
                        as usize;
                    hand.swap(index, index + offset);
                }
                hand.truncate(take);
            }
        }
        for object in hand {
            owners.push(seat);
            objects.push(object);
        }
    }
    Ok((owners, objects))
}

fn build_batch(
    host: &dyn EffectsLibraryHost,
    state: &State,
    entry: &StackEntry,
    actor: SeatId,
    objects: &[ObjectRef],
) -> Result<
    (
        Vec<ZoneProposal>,
        ZoneOptions,
        BTreeMap<ObjectRef, DepartureDemand>,
    ),
    Error,
> {
    let mut proposals = Vec::with_capacity(objects.len());
    let mut demands = BTreeMap::new();
    for &object in objects {
        let proposal = ZoneProposal::for_object(state, object, Zone::Graveyard, None)
            .map_err(|error| effect_error(entry, error))?
            .with_discard_actor(actor)
            .map_err(|error| effect_error(entry, error))?;
        proposals.push(proposal);
        demands.insert(object, DepartureDemand::default());
    }
    let options = ZoneOptions {
        cause: host.effect_cause(entry),
        ..ZoneOptions::default()
    };
    Ok((proposals, options, demands))
}

#[allow(clippy::too_many_arguments)]
fn finish_commit(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
    actor: SeatId,
    order: Vec<SeatId>,
    owners: Vec<SeatId>,
    objects: Vec<ObjectRef>,
    draw_offset: Option<i32>,
    greatest: bool,
    progress: ZoneProgress,
) -> Result<EffectProgress, Error> {
    let draft = match progress {
        ZoneProgress::Complete(draft) => draft,
        ZoneProgress::Awaiting(continuation) => {
            return Ok(pending_effect(
                entry,
                PendingInstruction::DiscardHandsMove {
                    request: DiscardHandsMove {
                        stack: entry.id,
                        path,
                        actor,
                        order,
                        owners,
                        objects,
                        draw_offset,
                        continuation,
                    },
                },
            ));
        }
    };
    let discarded_counts = commit_discard_batch(
        host,
        state,
        catalog,
        entry,
        actor,
        &order,
        &owners,
        &objects,
        draft,
        host.effect_cause(entry),
    )?;
    if greatest {
        let amount = u32::try_from(discarded_counts.values().copied().max().unwrap_or(0))
            .map_err(|_| invalid_state("discard count exceeds the draw limit"))?;
        return crate::draws::start_many(
            host,
            state,
            catalog,
            entry,
            order.into_iter().map(|seat| (seat, amount)).collect(),
        );
    }
    if let Some(offset) = draw_offset {
        draw_wheel_cards(host, state, catalog, entry, &order, &discarded_counts, offset)?;
    }
    Ok(completed(true))
}

#[allow(clippy::too_many_arguments)]
fn commit_discard_batch(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    order: &[SeatId],
    owners: &[SeatId],
    objects: &[ObjectRef],
    draft: ZoneDraft,
    cause: Option<EventId>,
) -> Result<BTreeMap<SeatId, usize>, Error> {
    let demands = objects
        .iter()
        .map(|&object| (object, DepartureDemand::default()))
        .collect();
    let arrivals = host
        .commit_zone_change_with_demands(state, catalog, draft, demands)
        .map_err(|error| effect_error(entry, error))?;
    if arrivals.len() != owners.len() {
        return Err(invalid_state(
            "discard hands commit returned a mismatched arrival count",
        ));
    }
    let mut discarded_counts = BTreeMap::new();
    for &seat in order {
        let seat_arrivals: Vec<_> = arrivals
            .iter()
            .zip(owners)
            .filter(|(_, owner)| **owner == seat)
            .map(|(arrival, _)| arrival.clone())
            .collect();
        if !seat_arrivals.is_empty() {
            discarded_counts.insert(seat, seat_arrivals.len());
            host.publish_effect_discard(state, catalog, actor, seat, &seat_arrivals, cause)
                .map_err(|error| effect_error(entry, error))?;
        }
    }
    Ok(discarded_counts)
}

#[cfg(test)]
mod tests {
    // Full test bodies live in rules-runtime/src/game/effects/discard_hands.rs
    // and require the full Game/Driver/events integration harness.
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discard_hands_emits_effect_discarded_per_non_empty_seat() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discard_hands_random_selects_deterministically() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discard_hands_then_draw_uses_committed_count_plus_offset() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discard_hands_empty_hand_with_positive_offset_still_draws() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discard_hands_draw_greatest_uses_max_discard_count() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discard_hands_shuffle_hand_then_draw_shuffles_even_empty() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discard_hands_validates_random_recipient_and_count() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discard_hands_context_player_requires_matching_event() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discard_hands_suspends_and_resumes_zone_replacement() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discard_hands_revealed_draws_discards_nonlands_only() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discard_hands_rejects_zero_random_count() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discard_hands_rejects_unchecked_targets() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn optional_redraw_collects_apnap_decisions_before_batch() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn optional_redraw_damage_targets_discarding_opponents() {}
}
