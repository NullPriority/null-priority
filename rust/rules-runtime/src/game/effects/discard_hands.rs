//! Whole-hand and random-hand discard wheels (`Operation::DiscardHands`).
//!
//! Both modes resolve `players: RecipientRef` to live seats in APNAP order,
//! snapshot hand memberships, commit all chosen discards as one simultaneous
//! zone-change batch to `Zone::Graveyard` with `discard_actor = actor`, and
//! emit `EventKind::EffectDiscarded` once per affected seat whose committed
//! arrival set is non-empty. Random discard draws from the deterministic
//! native state RNG stream (`"discard-random"`) without exposing stream
//! positions or unchosen hand card identities.

use super::{completed, effect_error, invalid_state, path, pending_effect, EffectProgress};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::{Catalog, Operation, RecipientRef};
use crate::game::events::{
    self, DepartureDemand, DrawMode, DrawProgress, DrawReplacementOutcome, DrawResult,
    DrawWithReplacementResult, EventKind, ZoneContinuation, ZoneOptions, ZoneProgress,
    ZoneProposal, ZoneSelection,
};
use crate::game::scheduler::{self, StackEntry};
use crate::game::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::Error;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

pub(crate) mod optional;

const RANDOM_DISCARD_STREAM: &str = "discard-random";

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct DiscardHandsMove {
    stack: StackId,
    path: InstructionPath,
    actor: SeatId,
    order: Vec<SeatId>,
    owners: Vec<SeatId>,
    objects: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    draw_offset: Option<i32>,
    continuation: ZoneContinuation,
}

impl DiscardHandsMove {
    pub(crate) fn actor(&self) -> SeatId {
        self.continuation.choice().actor
    }

    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }

    pub(crate) fn choice(&self) -> &events::ZoneChoice {
        self.continuation.choice()
    }

    fn validate_random_recipient(
        &self, state: &State, catalog: &Catalog, entry: &StackEntry,
        players: &RecipientRef, count: u32,
    ) -> Result<(), Error> {
        let order = resolve_random_players(state, catalog, entry, players)?;
        let [owner] = order.as_slice() else {
            return Err(invalid_state("random discard lost its sole live recipient"));
        };
        let hand = state.hand_objects(*owner).map_err(|error| effect_error(entry, error))?;
        if order != self.order || self.owners.iter().any(|seat| seat != owner)
            || self.objects.len() != usize::try_from(count).unwrap_or(usize::MAX).min(hand.len())
            || self.objects.iter().any(|object| !hand.contains(object))
            || self.objects.iter().collect::<BTreeSet<_>>().len() != self.objects.len()
        {
            return Err(invalid_state("held random discard differs from its count or hand"));
        }
        Ok(())
    }

    pub(crate) fn validate(
        &self,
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
        match path::operation_at(catalog, entry, &self.path)? {
            Operation::OptionalWholeHandRedraw { plan } if self.draw_offset.is_none() =>
                return optional::validate_move(state, catalog, entry, self, *plan),
            Operation::DrawRevealDiscardNonland if self.draw_offset.is_none() => {
                let actor = entry.object.controller;
                let objects = revealed_nonland_draws(state, catalog, entry)?;
                if self.order != [actor] || self.objects != objects
                    || self.owners != vec![actor; objects.len()]
                {
                    return Err(invalid_state("held discard differs from the revealed card draw"));
                }
            }
            Operation::ShuffleHandThenDraw { all_players } if self.draw_offset.is_none() => {
                let (order, owners, objects) = shuffle_snapshot(state, catalog, entry, *all_players)?;
                if objects.is_empty() || order != self.order || owners != self.owners || objects != self.objects {
                    return Err(invalid_state("held hand shuffle no longer matches live hands"));
                }
                let (proposals, options) = shuffle_batch(state, entry, &objects)?;
                if proposals != self.continuation.proposals() || &options != self.continuation.options() {
                    return Err(invalid_state("held hand shuffle changed proposals or options"));
                }
                return events::validate_zone_continuation(state, catalog, &self.continuation)
                    .map_err(|err| effect_error(entry, err));
            }
            Operation::DiscardRandomAmount { amount } if self.draw_offset.is_none() => {
                let count = super::amounts::magnitude(state, catalog, entry, amount)?;
                self.validate_random_recipient(state, catalog, entry,
                    &RecipientRef::AnnouncedTarget { slot: 0 }, count)?;
            }
            Operation::DiscardHands {
                players: players @ (RecipientRef::ContextPlayer | RecipientRef::DeclaredAttack),
                random_count: Some(1),
            } if self.draw_offset.is_none() => {
                self.validate_random_recipient(state, catalog, entry, players, 1)?;
            }
            Operation::DiscardHands { players: RecipientRef::ContextPlayer, random_count: None }
                if self.draw_offset.is_none() => {
                validate_context_discard_player(state, entry, false)?;
                let order = resolve_live_players_apnap(state, catalog, entry, &RecipientRef::ContextPlayer)?;
                let mut owners = Vec::new();
                let mut objects = Vec::new();
                for &seat in &order {
                    for card in state.hand_objects(seat).map_err(|error| effect_error(entry, error))? {
                        owners.push(seat);
                        objects.push(card);
                    }
                }
                if order != self.order || owners != self.owners || objects != self.objects {
                    return Err(invalid_state("held event discard lost its exact hand"));
                }
            }
            Operation::DiscardHands { players: players @ RecipientRef::AnnouncedPlayerSet { .. },
                random_count: None } if self.draw_offset.is_none() => {
                let order = resolve_live_players_apnap(state, catalog, entry, players)?;
                let mut owners = Vec::new();
                let mut objects = Vec::new();
                for &seat in &order {
                    for card in state.hand_objects(seat).map_err(|error| effect_error(entry, error))? {
                        owners.push(seat);
                        objects.push(card);
                    }
                }
                if order != self.order || owners != self.owners || objects != self.objects {
                    return Err(invalid_state("held selected-player discard lost its original hands"));
                }
            }
            Operation::DiscardHandsDrawGreatest if self.draw_offset == Some(0) => {
                let order = resolve_live_players_apnap(state, catalog, entry, &RecipientRef::AllPlayers)?;
                let mut owners = Vec::new();
                let mut objects = Vec::new();
                for &seat in &order {
                    for card in state.hand_objects(seat).map_err(|error| effect_error(entry, error))? {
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
        let (proposals, options, _) = build_batch(state, entry, self.actor, &self.objects)?;
        if proposals != self.continuation.proposals() || &options != self.continuation.options() {
            return Err(invalid_state(
                "held discard-hands move changed its checked proposals or options",
            ));
        }
        events::validate_zone_continuation(state, catalog, &self.continuation)
            .map_err(|error| effect_error(entry, error))
    }

    pub(crate) fn resume(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selected: ZoneSelection,
    ) -> Result<EffectProgress, Error> {
        if let Operation::OptionalWholeHandRedraw { plan } = path::operation_at(catalog, entry, &self.path)? {
            let plan = *plan;
            self.validate(state, catalog, entry)?;
            let progress = events::resume_zone_change(state, catalog, self.continuation.clone(), selected)
                .map_err(|error| effect_error(entry, error))?;
            return optional::finish_move(state, catalog, entry, &self.path, plan, progress);
        }
        let shuffle = matches!(path::operation_at(catalog, entry, &self.path)?,
            Operation::ShuffleHandThenDraw { .. });
        let greatest = matches!(path::operation_at(catalog, entry, &self.path)?,
            Operation::DiscardHandsDrawGreatest);
        if shuffle || greatest || matches!(path::operation_at(catalog, entry, &self.path)?,
            Operation::DrawRevealDiscardNonland)
        {
            self.validate(state, catalog, entry)?;
        }
        let progress = events::resume_zone_change(state, catalog, self.continuation, selected)
            .map_err(|error| effect_error(entry, error))?;
        if shuffle {
            return finish_shuffle(state, catalog, entry, self.path, self.order, self.owners,
                self.objects, progress);
        }
        finish_commit(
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

pub(super) fn execute(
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
        validate_context_discard_player(state, entry, false)?;
    }
    let order = if random_count.is_some() {
        resolve_random_players(state, catalog, entry, players)?
    } else {
        resolve_live_players_apnap(state, catalog, entry, players)?
    };
    let (owners, objects) = collect_discard_objects(state, entry, &order, random_count)?;
    if objects.is_empty() {
        return Ok(completed(false));
    }
    let (proposals, options, _) = build_batch(state, entry, actor, &objects)?;
    let progress = events::prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(|error| effect_error(entry, error))?;
    finish_commit(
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

/// Whole-hand discard wheel with per-player count capture and draw offset (CR 701.8).
///
/// Each resolved live player discards their entire hand simultaneously. After
/// committed zone-change arrivals and `EventKind::EffectDiscarded` events are
/// published, each resolved player draws `max(0, committed_discarded + draw_offset)`
/// cards in APNAP order. An empty hand with a positive `draw_offset` (e.g.
/// Heartwarming Redemption) still draws `draw_offset` cards with zero discard events.
pub(super) fn execute_then_draw(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    players: &RecipientRef,
    draw_offset: i32,
) -> Result<EffectProgress, Error> {
    execute_wheel(state, catalog, entry, path, players, draw_offset, false)
}

pub(super) fn execute_wheel(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    players: &RecipientRef,
    draw_offset: i32,
    greatest: bool,
) -> Result<EffectProgress, Error> {
    if greatest && (draw_offset != 0 || !matches!(players, RecipientRef::AllPlayers)) {
        return Err(invalid_state("greatest discard count needs all players and no offset"));
    }
    if !entry.targets_checked {
        return Err(invalid_state(
            "discard hands then draw has not passed resolution preflight",
        ));
    }
    let actor = entry.object.controller;
    let order = resolve_live_players_apnap(state, catalog, entry, players)?;
    let (owners, objects) = collect_discard_objects(state, entry, &order, None)?;
    if objects.is_empty() {
        let discarded_counts = BTreeMap::new();
        let drew_any =
            draw_wheel_cards(state, catalog, entry, &order, &discarded_counts, draw_offset)?;
        return Ok(completed(drew_any));
    }
    let (proposals, options, _) = build_batch(state, entry, actor, &objects)?;
    let progress = events::prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(|error| effect_error(entry, error))?;
    finish_commit(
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
    state: &State, catalog: &Catalog, entry: &StackEntry,
) -> Result<Vec<ObjectRef>, Error> {
    let actor = entry.object.controller;
    let anchor = super::draws::reveal_draw_anchor(state, entry)
        .ok_or_else(|| invalid_state("draw reveal has no resolving anchor"))?;
    let mut result = Vec::new();
    for row in events::events_after(state, anchor) {
        let EventKind::HandRevealed { owner, contents } = &row.kind else { continue; };
        let Some(draw) = row.cause.and_then(|id| events::event_at(state, id)) else { continue; };
        if draw.cause.and_then(|id| events::event_at(state, id))
            .is_none_or(|movement| movement.cause != Some(anchor)) { continue; }
        let [card] = contents.as_slice() else {
            return Err(invalid_state("draw reveal has more than one drawn occurrence"));
        };
        if *owner != actor || !events::drawn_card_matches(state, actor, card.object, draw.id)
            || state.object(card.object)?.definition != card.definition
        {
            return Err(invalid_state("draw reveal lacks its authoritative hand occurrence"));
        }
        let definition = catalog.card(&card.definition)
            .ok_or_else(|| invalid_state("revealed drawn card lost its definition"))?;
        if !definition.has_type(crate::game::artifacts::CardType::Land) {
            result.push(card.object);
        }
    }
    Ok(result)
}

pub(super) fn execute_revealed_draws(
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    let objects = revealed_nonland_draws(state, catalog, entry)?;
    if objects.is_empty() { return Ok(completed(true)); }
    let actor = entry.object.controller;
    let owners = vec![actor; objects.len()];
    let path = InstructionPath::flat(0)
        .ok_or_else(|| invalid_state("draw reveal lost its sole instruction path"))?;
    let (proposals, options, _) = build_batch(state, entry, actor, &objects)?;
    let progress = events::prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(|error| effect_error(entry, error))?;
    finish_commit(state, catalog, entry, path, actor, vec![actor], owners,
        objects, None, false, progress)
}

fn shuffle_snapshot(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    all_players: bool,
) -> Result<(Vec<SeatId>, Vec<SeatId>, Vec<ObjectRef>), Error> {
    let players = if all_players { RecipientRef::AllPlayers } else { RecipientRef::Controller };
    let order = resolve_live_players_apnap(state, catalog, entry, &players)?;
    let mut owners = Vec::new();
    let mut objects = Vec::new();
    for &seat in &order {
        for object in state.hand_objects(seat).map_err(|err| effect_error(entry, err))? {
            owners.push(seat);
            objects.push(object);
        }
    }
    Ok((order, owners, objects))
}

fn shuffle_batch(
    state: &State,
    entry: &StackEntry,
    objects: &[ObjectRef],
) -> Result<(Vec<ZoneProposal>, ZoneOptions), Error> {
    use crate::game::events::LibraryPlacement;
    use crate::game::state::LibraryPosition;
    let mut proposals = Vec::with_capacity(objects.len());
    let mut options = ZoneOptions { cause: super::cause(entry), ..Default::default() };
    for &object in objects {
        proposals.push(ZoneProposal::for_object(state, object, Zone::Library, None)
            .map_err(|err| effect_error(entry, err))?);
        options.library_positions.push(LibraryPlacement {
            object, position: LibraryPosition::Shuffle,
        });
    }
    Ok((proposals, options))
}

pub(super) fn execute_shuffle(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    all_players: bool,
) -> Result<EffectProgress, Error> {
    if !entry.targets_checked || catalog.schema_version() < 6 {
        return Err(invalid_state("hand shuffle requires v6 and checked targets"));
    }
    let (order, owners, objects) = shuffle_snapshot(state, catalog, entry, all_players)?;
    if objects.is_empty() {
        return complete_shuffle(state, catalog, entry, &order, &BTreeMap::new());
    }
    let (proposals, options) = shuffle_batch(state, entry, &objects)?;
    let progress = events::prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(|err| effect_error(entry, err))?;
    finish_shuffle(state, catalog, entry, path.clone(), order, owners, objects, progress)
}

#[allow(clippy::too_many_arguments)]
fn finish_shuffle(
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
            return Ok(pending_effect(entry, super::PendingInstruction::DiscardHandsMove {
                request: DiscardHandsMove {
                    stack: entry.id, path, actor: entry.object.controller, order,
                    owners, objects, draw_offset: None, continuation,
                },
            }));
        }
    };
    let by_object: BTreeMap<_, _> = objects.into_iter().zip(owners).collect();
    let demands = by_object.keys().map(|&object| (object, DepartureDemand::default())).collect();
    let arrivals = events::commit_zone_change_with_demands(state, catalog, draft, demands)
        .map_err(|err| effect_error(entry, err))?;
    let mut counts = BTreeMap::new();
    let mut seen = BTreeSet::new();
    for arrival in arrivals {
        let owner = *by_object.get(&arrival.previous)
            .ok_or_else(|| invalid_state("unexpected hand shuffle arrival"))?;
        if !seen.insert(arrival.previous) {
            return Err(invalid_state("duplicate hand shuffle arrival"));
        }
        if arrival.destination == Zone::Library {
            *counts.entry(owner).or_insert(0usize) += 1;
        }
    }
    complete_shuffle(state, catalog, entry, &order, &counts)
}

fn complete_shuffle(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    order: &[SeatId],
    counts: &BTreeMap<SeatId, usize>,
) -> Result<EffectProgress, Error> {
    // Even an empty hand instructs its owner to shuffle (CR 701.20).
    for &seat in order {
        events::shuffle_library_for_effect(state, seat, super::cause(entry))
            .map_err(|err| effect_error(entry, err))?;
    }
    draw_wheel_cards(state, catalog, entry, order, counts, 0)?;
    Ok(completed(!order.is_empty()))
}

fn draw_wheel_cards(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    order: &[SeatId],
    discarded_counts: &BTreeMap<SeatId, usize>,
    draw_offset: i32,
) -> Result<bool, Error> {
    let cause = super::cause(entry);
    let mut drew_any = false;
    for &seat in order {
        let discarded = discarded_counts.get(&seat).copied().unwrap_or(0);
        let raw_amount = (discarded as i64) + i64::from(draw_offset);
        if raw_amount <= 0 {
            continue;
        }
        let amount = raw_amount.min(i64::from(u32::MAX)) as u32;
        let total = events::effective_draw_amount(state, catalog, seat, amount)
            .map_err(|error| effect_error(entry, error))?;
        for _ in 0..total {
            drew_any = true;
            let progress = events::prepare_draw_one(state, catalog, seat, cause)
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
            match events::commit_draw_one_with_replacements(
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
                        events::event_at(state, event).map(|row| &row.kind),
                        Some(EventKind::CardDrawn { seat: actual, .. }) if *actual == seat
                    ) && events::drawn_card_matches(state, seat, arrival.object, event);
                    if !valid_observer {
                        return Err(invalid_state(
                            "committed wheel draw failed to publish its draw-count observer event",
                        ));
                    }
                }
                DrawWithReplacementResult::Draw(DrawResult::Replaced { .. } | DrawResult::ExiledForTurn) => {}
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
    state: &State, catalog: &Catalog, entry: &StackEntry, players: &RecipientRef,
) -> Result<Vec<SeatId>, Error> {
    if *players == RecipientRef::ContextPlayer {
        validate_context_discard_player(state, entry, true)?;
    }
    resolve_live_players_apnap(state, catalog, entry, players)
}

fn validate_context_discard_player(state: &State, entry: &StackEntry, random: bool) -> Result<(), Error> {
    use events::TriggerContext;
    let event = match entry.trigger_context {
        TriggerContext::Damage { event } => event,
        TriggerContext::ActualStep { event, .. } if random => event,
        _ => return Err(invalid_state("event discard lacks a damage or upkeep receipt")),
    };
    let agrees = entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
        && match (entry.trigger_context, events::event_at(state, event).map(|row| &row.kind)) {
            (TriggerContext::Damage { .. }, Some(EventKind::Damage {
                source, target: events::DamageTarget::Player(target), dealt, ..
            })) => source.object.is_some() && source.object == entry.object.source && *dealt > 0
                && (random || *target != entry.object.controller),
            (TriggerContext::ActualStep { .. }, Some(EventKind::Scheduler(scheduler::SchedulerEvent::StepBegan {
                step: scheduler::Step::Upkeep, ..
            }))) => random,
            _ => false,
        };
    if !agrees {
        return Err(invalid_state("event discard differs from its original positive hit or upkeep"));
    }
    Ok(())
}

fn resolve_live_players_apnap(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    players: &RecipientRef,
) -> Result<Vec<SeatId>, Error> {
    let bound: BTreeSet<SeatId> = super::batch::Binding::new(state, catalog, entry)
        .bind_players(players, "discard hands requires player recipients")?
        .into_iter()
        .collect();
    Ok(scheduler::apnap_order(state)
        .into_iter()
        .filter(|seat| bound.contains(seat))
        .collect())
}

fn collect_discard_objects(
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
                    let offset = state
                        .random_below(Some(RANDOM_DISCARD_STREAM), remaining)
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
    state: &State,
    entry: &StackEntry,
    actor: SeatId,
    objects: &[ObjectRef],
) -> Result<(Vec<ZoneProposal>, ZoneOptions, BTreeMap<ObjectRef, DepartureDemand>), Error> {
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
        cause: super::cause(entry),
        ..ZoneOptions::default()
    };
    Ok((proposals, options, demands))
}

#[allow(clippy::too_many_arguments)]
fn finish_commit(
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
                super::PendingInstruction::DiscardHandsMove {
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
        state, catalog, entry, actor, &order, &owners, &objects, draft, super::cause(entry),
    )?;
    if greatest {
        let amount = u32::try_from(discarded_counts.values().copied().max().unwrap_or(0))
            .map_err(|_| invalid_state("discard count exceeds the draw limit"))?;
        return super::draws::start_many(
            state, catalog, entry, order.into_iter().map(|seat| (seat, amount)).collect(),
        );
    }
    if let Some(offset) = draw_offset {
        draw_wheel_cards(state, catalog, entry, &order, &discarded_counts, offset)?;
    }
    Ok(completed(true))
}

#[allow(clippy::too_many_arguments)]
fn commit_discard_batch(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, actor: SeatId,
    order: &[SeatId], owners: &[SeatId], objects: &[ObjectRef], draft: events::ZoneDraft,
    cause: Option<events::EventId>,
) -> Result<BTreeMap<SeatId, usize>, Error> {
    let demands = objects
        .iter()
        .map(|&object| (object, DepartureDemand::default()))
        .collect();
    let arrivals = events::commit_zone_change_with_demands(state, catalog, draft, demands)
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
            events::publish_effect_discard(
                state,
                catalog,
                actor,
                seat,
                &seat_arrivals,
                cause,
            )
            .map_err(|error| effect_error(entry, error))?;
        }
    }
    Ok(discarded_counts)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor,
        ManaCost, fixture_catalog_v6_with_tokens, fixture_catalog_with_tokens,
    };
    use crate::game::effects::InstructionOutcome;
    use crate::game::events::EventKind;
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, Snapshot};

    fn test_card_def(card_id: &str, name: &str) -> CardDefinition {
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: card_id.into(),
            name: name.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            colors: vec![ManaColor::Black],
            color_identity: vec![ManaColor::Black],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 1, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{card_id}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    fn test_entry(card_id: &str, controller: SeatId) -> StackEntry {
        StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller,
                kind: StackKind::Spell,
                source: None,
                program: ProgramRef {
                    card: card_id.into(),
                    ability: Some(format!("{card_id}:spell")),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    fn build_state(
        seed: u64,
        player_count: usize,
        hands: &[(SeatId, usize)],
    ) -> (Catalog, State, String) {
        let card_id = "20000000-0000-0000-0000-000000000050";
        let catalog =
            fixture_catalog_with_tokens(vec![test_card_def(card_id, "Hand Card")], vec![]).unwrap();
        let players = (0..player_count)
            .map(|i| FixturePlayer {
                label: format!("P{i}"),
                life: 40,
            })
            .collect();
        let mut cards = Vec::new();
        for &(owner, count) in hands {
            for _ in 0..count {
                cards.push(FixtureCard {
                    definition: card_id.into(),
                    owner,
                    controller: owner,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                });
            }
        }
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "discard-hands-test".into(),
                seed,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players,
                cards,
            },
        )
        .unwrap();
        (catalog, state, card_id.into())
    }

    fn effect_discard_events(state: &State) -> Vec<(SeatId, SeatId, usize)> {
        events::journal(state)
            .iter()
            .filter_map(|event| match &event.kind {
                EventKind::EffectDiscarded {
                    actor,
                    owner,
                    members,
                } => Some((*actor, *owner, members.len())),
                _ => None,
            })
            .collect()
    }

    #[test]
    fn discard_batch_once_per_owner_and_opponent_effect_only_replays() {
        use crate::game::artifacts::cost::CostSlotId;
        use crate::game::artifacts::trigger::{PlayerRelation, TriggerEvent};
        use crate::game::events::{
            Cardinality, DepartureCause, PaidDepartureKind, SourceRoster, Subscription, Timing,
        };

        let id = "20000000-0000-0000-0000-000000000051";
        let mut card = test_card_def(id, "Discard observer");
        let mut sub = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Discard { player: PlayerRelation::Controller },
            cardinality: Cardinality::OneOrMore,
            limit: None,
            intervening: None,
        };
        sub.validate().unwrap();
        sub.timing = Timing::Discard { player: PlayerRelation::Opponent };
        assert!(sub.validate().is_err());
        sub.timing = Timing::Discard { player: PlayerRelation::Controller };
        for (label, event) in [
            ("batch", TriggerEvent::Subscription(sub)),
            ("self", TriggerEvent::SelfDiscardedByOpponentEffect),
        ] {
            let mut ability = card.abilities[0].clone();
            ability.id = format!("{id}:{label}");
            ability.kind = AbilityKind::Triggered { event };
            ability.instructions = vec![Operation::GainLife { amount: 1 }];
            card.abilities.push(ability);
        }
        let catalog = fixture_catalog_v6_with_tokens(vec![card], vec![]).unwrap();
        let owner = SeatId(0);
        let opponent = SeatId(1);
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "discard-action".into(),
            seed: 51,
            first_player: owner,
            config: GameConfig::default(),
            players: (0..2).map(|i| FixturePlayer { label: format!("P{i}"), life: 40 }).collect(),
            cards: [Zone::Battlefield, Zone::Hand, Zone::Hand, Zone::Hand, Zone::Hand]
                .into_iter().map(|zone| FixtureCard {
                    definition: id.into(), owner, controller: owner, zone, tapped: false, commander: false,
                }).collect(),
        }).unwrap();
        events::enable_event_time(&mut state).unwrap();
        let hand = state.objects_in(owner, Zone::Hand).iter()
            .map(|&object| state.card(object).unwrap().reference()).collect::<Vec<_>>();
        let proposals = hand[..2].iter().map(|&object| {
            ZoneProposal::for_object(&state, object, Zone::Graveyard, None)
                .unwrap().with_discard_actor(opponent).unwrap()
        }).collect();
        let arrivals = events::move_zones(&mut state, &catalog, proposals).unwrap();
        let count = |state: &State, suffix: &str| events::journal(state).iter()
            .filter(|row| matches!(&row.kind, EventKind::TriggerDiscovered { occurrence }
                if occurrence.ability.ends_with(suffix))).count();
        assert_eq!(count(&state, ":batch"), 0);
        assert_eq!(count(&state, ":self"), 0);
        assert!(events::publish_effect_discard(
            &mut state, &catalog, owner, owner, &arrivals, None
        ).is_err());
        let event = events::publish_effect_discard(
            &mut state, &catalog, opponent, owner, &arrivals, None
        ).unwrap().unwrap();
        assert_eq!(count(&state, ":batch"), 1);
        assert_eq!(count(&state, ":self"), 2);
        let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let mut reopened = serde_json::from_slice::<Snapshot>(&saved).unwrap().restore(&catalog).unwrap();
        events::validate_waiting_trigger_receipts(&reopened, &catalog).unwrap();
        assert!(events::publish_effect_discard(
            &mut reopened, &catalog, opponent, owner, &arrivals, None
        ).is_err());
        assert_eq!(saved, serde_json::to_vec(&reopened.snapshot(catalog.fingerprint())).unwrap());
        let mut forged = events::journal(&reopened).iter().find_map(|row| match &row.kind {
            EventKind::TriggerDiscovered { occurrence } if occurrence.cause == event =>
                Some(occurrence.clone()),
            _ => None,
        }).unwrap();
        forged.cause = arrivals[0].event;
        assert!(events::validate_trigger_receipt(&reopened, &catalog, &forged).is_err());

        let proposal = ZoneProposal::for_object(&reopened, hand[2], Zone::Graveyard, None).unwrap();
        let price = DepartureCause::PaidCost {
            payer: owner, ability: format!("{id}:spell"), cost_slot: CostSlotId(0),
            operation: PaidDepartureKind::Discard,
        };
        let paid = events::move_zones_for_cost(
            &mut reopened, &catalog, vec![(proposal, price, DepartureDemand::default())]
        ).unwrap();
        assert!(events::publish_effect_discard(
            &mut reopened, &catalog, opponent, owner, &paid, None
        ).is_err());
        events::publish_effect_discard(&mut reopened, &catalog, owner, owner, &paid, None).unwrap();
        assert_eq!(count(&reopened, ":batch"), 2);
        assert_eq!(count(&reopened, ":self"), 2);
        let moved = ZoneProposal::for_object(&reopened, hand[3], Zone::Graveyard, None).unwrap();
        let unmarked = events::move_zones(&mut reopened, &catalog, vec![moved]).unwrap();
        assert!(events::publish_effect_discard(
            &mut reopened, &catalog, owner, owner, &unmarked, None
        ).is_err());
        events::validate_waiting_trigger_receipts(&reopened, &catalog).unwrap();
    }

    #[test]
    fn whole_hand_wheel_discards_all_nonempty_hands_and_emits_per_seat() {
        let (catalog, mut state, card_id) = build_state(
            7,
            3,
            &[(SeatId(0), 2), (SeatId(1), 0), (SeatId(2), 3)],
        );
        let entry = test_entry(&card_id, SeatId(0));
        let path = InstructionPath::flat(0).unwrap();

        let progress = execute(
            &mut state,
            &catalog,
            &entry,
            &path,
            &RecipientRef::AllPlayers,
            None,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 0);
        assert_eq!(state.objects_in(SeatId(1), Zone::Hand).len(), 0);
        assert_eq!(state.objects_in(SeatId(2), Zone::Hand).len(), 0);
        assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 2);
        assert_eq!(state.objects_in(SeatId(1), Zone::Graveyard).len(), 0);
        assert_eq!(state.objects_in(SeatId(2), Zone::Graveyard).len(), 3);
        assert_eq!(
            effect_discard_events(&state),
            vec![(SeatId(0), SeatId(0), 2), (SeatId(0), SeatId(2), 3)]
        );
    }

    #[test]
    fn random_discard_never_truncates_x_or_samples_past_the_live_hand() {
        let (_, mut state, card_id) = build_state(18, 2, &[(SeatId(0), 6), (SeatId(1), 2)]);
        let entry = test_entry(&card_id, SeatId(1));
        let before = state.rng_position(Some(RANDOM_DISCARD_STREAM));
        let (owners, objects) = collect_discard_objects(&mut state, &entry, &[SeatId(0)], Some(256)).unwrap();
        assert_eq!(owners, vec![SeatId(0); 6]);
        assert_eq!(objects.len(), 6);
        assert_eq!(state.rng_position(Some(RANDOM_DISCARD_STREAM)), before);
        let (_, random) = collect_discard_objects(&mut state, &entry, &[SeatId(0)], Some(5)).unwrap();
        assert_eq!(random.iter().collect::<BTreeSet<_>>().len(), 5);
        assert!(random.iter().all(|obj| objects.contains(obj)));
    }

    #[test]
    fn damage_discard_binds_only_the_authenticated_damaged_player() {
        let (catalog, mut state, card) = build_state(53, 3, &[(SeatId(1), 3), (SeatId(2), 3)]);
        let mut entry = test_entry(&card, SeatId(0));
        let source = ObjectRef { id: crate::game::state::ObjectId(77), incarnation: 1 };
        entry.object.kind = StackKind::TriggeredAbility;
        entry.object.source = Some(source);
        let event = events::emit(&mut state, EventKind::Damage {
            source: events::DamageSource { object: Some(source), controller: SeatId(0),
                keywords: events::DamageKeywords::default(), colors: events::SourceColors::default(),
                protection_creature: None },
            target: events::DamageTarget::Player(SeatId(2)), attempted: 2, dealt: 2,
            combat: false, assigned_target: None, combat_source: None, affected: Some(SeatId(2)),
            equipment: Vec::new(),
        }).unwrap();
        entry.trigger_context = events::TriggerContext::Damage { event };
        let check = |entry: &StackEntry| resolve_random_players(&state, &catalog, entry,
            &RecipientRef::ContextPlayer);
        assert!(check(&entry).is_err());
        entry.trigger_occurrence = Some(events::TriggerReceiptId {
            id: events::TriggerId(1), cause: event, discovery: None,
        });
        assert_eq!(check(&entry).unwrap(), vec![SeatId(2)]);
        entry.object.source = Some(ObjectRef { incarnation: 2, ..source });
        assert!(check(&entry).is_err());
    }

    #[test]
    fn random_discard_is_reproducible_across_snapshot_reopen() {
        let (catalog, mut state_a, card_id) = build_state(42, 2, &[(SeatId(0), 5)]);
        let entry = test_entry(&card_id, SeatId(1));
        let path = InstructionPath::flat(0).unwrap();

        // Advance RNG once, then snapshot and reopen so both runs share the exact RNG position.
        let _ = state_a.random_below(Some(RANDOM_DISCARD_STREAM), 10).unwrap();
        let before_pos = state_a.rng_position(Some(RANDOM_DISCARD_STREAM));
        let checkpoint = serde_json::to_vec(&state_a.snapshot(catalog.fingerprint())).unwrap();
        let mut state_b = serde_json::from_slice::<Snapshot>(&checkpoint)
            .unwrap()
            .restore(&catalog)
            .unwrap();
        assert_eq!(state_b.rng_position(Some(RANDOM_DISCARD_STREAM)), before_pos);

        let progress_a = execute(
            &mut state_a,
            &catalog,
            &entry,
            &path,
            &RecipientRef::AllPlayers,
            Some(2),
        )
        .unwrap();
        let progress_b = execute(
            &mut state_b,
            &catalog,
            &entry,
            &path,
            &RecipientRef::AllPlayers,
            Some(2),
        )
        .unwrap();

        assert!(matches!(
            progress_a,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert!(matches!(
            progress_b,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state_a.objects_in(SeatId(0), Zone::Hand).len(), 3);
        assert_eq!(state_a.objects_in(SeatId(0), Zone::Graveyard).len(), 2);
        assert_eq!(
            state_a.objects_in(SeatId(0), Zone::Graveyard),
            state_b.objects_in(SeatId(0), Zone::Graveyard)
        );
        assert_eq!(
            state_a.objects_in(SeatId(0), Zone::Hand),
            state_b.objects_in(SeatId(0), Zone::Hand)
        );
        assert!(state_a.rng_position(Some(RANDOM_DISCARD_STREAM)) > before_pos);
        assert_eq!(
            state_a.rng_position(Some(RANDOM_DISCARD_STREAM)),
            state_b.rng_position(Some(RANDOM_DISCARD_STREAM))
        );
        assert_eq!(
            effect_discard_events(&state_a),
            vec![(SeatId(1), SeatId(0), 2)]
        );
        assert_eq!(
            effect_discard_events(&state_b),
            vec![(SeatId(1), SeatId(0), 2)]
        );
    }

    #[test]
    fn random_discard_exceeding_hand_size_discards_whole_hand_without_rng_draw() {
        let (catalog, mut state, card_id) = build_state(9, 2, &[(SeatId(0), 2)]);
        let entry = test_entry(&card_id, SeatId(0));
        let path = InstructionPath::flat(0).unwrap();
        let before_pos = state.rng_position(Some(RANDOM_DISCARD_STREAM));

        let progress = execute(
            &mut state,
            &catalog,
            &entry,
            &path,
            &RecipientRef::Controller,
            Some(4),
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 0);
        assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 2);
        assert_eq!(state.rng_position(Some(RANDOM_DISCARD_STREAM)), before_pos);
        assert_eq!(
            effect_discard_events(&state),
            vec![(SeatId(0), SeatId(0), 2)]
        );
    }

    #[test]
    fn empty_hands_are_noop_with_no_discard_events() {
        let (catalog, mut state, card_id) = build_state(11, 2, &[(SeatId(0), 0), (SeatId(1), 0)]);
        let entry = test_entry(&card_id, SeatId(0));
        let path = InstructionPath::flat(0).unwrap();

        let whole = execute(
            &mut state,
            &catalog,
            &entry,
            &path,
            &RecipientRef::AllPlayers,
            None,
        )
        .unwrap();
        let random = execute(
            &mut state,
            &catalog,
            &entry,
            &path,
            &RecipientRef::AllPlayers,
            Some(2),
        )
        .unwrap();
        assert!(matches!(
            whole,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert!(matches!(
            random,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert!(effect_discard_events(&state).is_empty());
    }

    #[test]
    fn eliminated_player_is_skipped() {
        let (catalog, mut state, card_id) = build_state(
            13,
            3,
            &[(SeatId(0), 1), (SeatId(1), 2), (SeatId(2), 1)],
        );
        state.eliminate_many(&[SeatId(1)]).unwrap();
        let entry = test_entry(&card_id, SeatId(0));
        let path = InstructionPath::flat(0).unwrap();

        let progress = execute(
            &mut state,
            &catalog,
            &entry,
            &path,
            &RecipientRef::AllPlayers,
            None,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 1);
        assert_eq!(state.objects_in(SeatId(1), Zone::Graveyard).len(), 0);
        assert_eq!(state.objects_in(SeatId(2), Zone::Graveyard).len(), 1);
        assert_eq!(
            effect_discard_events(&state),
            vec![(SeatId(0), SeatId(0), 1), (SeatId(0), SeatId(2), 1)]
        );
    }

    fn build_wheel_state(
        seed: u64,
        player_count: usize,
        hands: &[(SeatId, usize)],
        libraries: &[(SeatId, usize)],
    ) -> (Catalog, State, String) {
        let card_id = "20000000-0000-0000-0000-000000000050";
        let catalog =
            fixture_catalog_v6_with_tokens(vec![test_card_def(card_id, "Wheel Card")], vec![])
                .unwrap();
        let players = (0..player_count)
            .map(|i| FixturePlayer {
                label: format!("P{i}"),
                life: 40,
            })
            .collect();
        let mut cards = Vec::new();
        for &(owner, count) in hands {
            for _ in 0..count {
                cards.push(FixtureCard {
                    definition: card_id.into(),
                    owner,
                    controller: owner,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                });
            }
        }
        for &(owner, count) in libraries {
            for _ in 0..count {
                cards.push(FixtureCard {
                    definition: card_id.into(),
                    owner,
                    controller: owner,
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                });
            }
        }
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "discard-hands-wheel-test".into(),
                seed,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players,
                cards,
            },
        )
        .unwrap();
        (catalog, state, card_id.into())
    }

    fn card_drawn_counts(state: &State) -> BTreeMap<SeatId, usize> {
        let mut counts = BTreeMap::new();
        for event in events::journal(state) {
            if let EventKind::CardDrawn { seat, .. } = event.kind {
                *counts.entry(seat).or_insert(0) += 1;
            }
        }
        counts
    }

    #[test]
    fn hand_shuffle_redraw_counts_each_hand_and_never_discards() {
        for all_players in [false, true] {
            let (catalog, mut state, id) = build_wheel_state(11, 3,
                &[(SeatId(0), 2), (SeatId(2), 3)],
                &[(SeatId(0), 5), (SeatId(1), 5), (SeatId(2), 5)]);
            let mut entry = test_entry(&id, SeatId(0));
            let path = InstructionPath::flat(0).unwrap();
            entry.targets_checked = false;
            assert!(execute_shuffle(&mut state, &catalog, &entry, &path, all_players).is_err());
            entry.targets_checked = true;
            let result = execute_shuffle(&mut state, &catalog, &entry, &path, all_players).unwrap();
            assert!(matches!(result, EffectProgress::Complete(InstructionOutcome::Applied)));
            let drawn = card_drawn_counts(&state);
            assert_eq!(drawn.get(&SeatId(0)).copied(), Some(2));
            assert_eq!(drawn.get(&SeatId(1)), None);
            assert_eq!(drawn.get(&SeatId(2)).copied(), all_players.then_some(3));
            assert!(effect_discard_events(&state).is_empty());
            let shuffled: Vec<_> = events::journal(&state).iter().filter_map(|e| match &e.kind {
                EventKind::LibraryShuffled { owner } => Some(*owner),
                _ => None,
            }).collect();
            assert_eq!(shuffled, if all_players { vec![SeatId(0), SeatId(1), SeatId(2)] }
                else { vec![SeatId(0)] });
            for seat in [SeatId(0), SeatId(1), SeatId(2)] {
                assert_eq!(state.objects_in(seat, Zone::Library).len(), 5);
                assert!(state.objects_in(seat, Zone::Graveyard).is_empty());
            }
        }
    }

    #[test]
    fn greatest_wheel_counts_committed_discards_once_and_replays() {
        let (catalog, mut state, id) = build_wheel_state(
            21, 3, &[(SeatId(0), 2), (SeatId(2), 3)],
            &[(SeatId(0), 5), (SeatId(1), 5), (SeatId(2), 5)],
        );
        let entry = test_entry(&id, SeatId(0));
        let path = InstructionPath::flat(0).unwrap();
        let mut replay = state.clone();
        for run in [&mut state, &mut replay] {
            execute_wheel(run, &catalog, &entry, &path, &RecipientRef::AllPlayers, 0, true).unwrap();
            assert_eq!(effect_discard_events(run), vec![
                (SeatId(0), SeatId(0), 2), (SeatId(0), SeatId(2), 3),
            ]);
            for seat in [SeatId(0), SeatId(1), SeatId(2)] {
                assert_eq!(run.objects_in(seat, Zone::Hand).len(), 3);
                assert_eq!(card_drawn_counts(run).get(&seat), Some(&3));
            }
        }
        assert_eq!(state, replay);
        assert!(execute_wheel(&mut state, &catalog, &entry, &path,
            &RecipientRef::Opponents, 0, true).is_err());
    }

    #[test]
    fn wheel_all_players_captures_per_player_discard_count() {
        let (catalog, mut state, card_id) = build_wheel_state(
            21,
            3,
            &[(SeatId(0), 2), (SeatId(1), 0), (SeatId(2), 3)],
            &[(SeatId(0), 5), (SeatId(1), 5), (SeatId(2), 5)],
        );
        let entry = test_entry(&card_id, SeatId(0));
        let path = InstructionPath::flat(0).unwrap();

        let progress = execute_then_draw(
            &mut state,
            &catalog,
            &entry,
            &path,
            &RecipientRef::AllPlayers,
            0,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 2);
        assert_eq!(state.objects_in(SeatId(1), Zone::Graveyard).len(), 0);
        assert_eq!(state.objects_in(SeatId(2), Zone::Graveyard).len(), 3);
        assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 2);
        assert_eq!(state.objects_in(SeatId(1), Zone::Hand).len(), 0);
        assert_eq!(state.objects_in(SeatId(2), Zone::Hand).len(), 3);
        assert_eq!(
            effect_discard_events(&state),
            vec![(SeatId(0), SeatId(0), 2), (SeatId(0), SeatId(2), 3)]
        );
        let drawn = card_drawn_counts(&state);
        assert_eq!(drawn.get(&SeatId(0)).copied(), Some(2));
        assert_eq!(drawn.get(&SeatId(1)).copied(), None);
        assert_eq!(drawn.get(&SeatId(2)).copied(), Some(3));
    }

    #[test]
    fn wheel_empty_hand_with_positive_offset_still_draws() {
        let (catalog, mut state, card_id) =
            build_wheel_state(23, 2, &[(SeatId(0), 0)], &[(SeatId(0), 3)]);
        let entry = test_entry(&card_id, SeatId(0));
        let path = InstructionPath::flat(0).unwrap();

        let progress = execute_then_draw(
            &mut state,
            &catalog,
            &entry,
            &path,
            &RecipientRef::Controller,
            1,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 0);
        assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 1);
        assert!(effect_discard_events(&state).is_empty());
        assert_eq!(card_drawn_counts(&state).get(&SeatId(0)).copied(), Some(1));
    }

    #[test]
    fn wheel_empty_hand_with_zero_offset_is_skipped() {
        let (catalog, mut state, card_id) =
            build_wheel_state(25, 2, &[(SeatId(0), 0)], &[(SeatId(0), 3)]);
        let entry = test_entry(&card_id, SeatId(0));
        let path = InstructionPath::flat(0).unwrap();

        let progress = execute_then_draw(
            &mut state,
            &catalog,
            &entry,
            &path,
            &RecipientRef::Controller,
            0,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert!(effect_discard_events(&state).is_empty());
        assert!(card_drawn_counts(&state).is_empty());
    }

    #[test]
    fn wheel_nonempty_hand_with_offset_one_draws_count_plus_one() {
        let (catalog, mut state, card_id) =
            build_wheel_state(27, 2, &[(SeatId(0), 2)], &[(SeatId(0), 5)]);
        let entry = test_entry(&card_id, SeatId(0));
        let path = InstructionPath::flat(0).unwrap();

        let progress = execute_then_draw(
            &mut state,
            &catalog,
            &entry,
            &path,
            &RecipientRef::Controller,
            1,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 2);
        assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 3);
        assert_eq!(
            effect_discard_events(&state),
            vec![(SeatId(0), SeatId(0), 2)]
        );
        assert_eq!(card_drawn_counts(&state).get(&SeatId(0)).copied(), Some(3));
    }
}
