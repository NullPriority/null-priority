//! One exact pending ordinary draw movement inside an ordered instruction.

pub(super) mod public_count;

use super::{
    EffectProgress, PendingInstruction, completed, effect_error, invalid_state, pending_effect,
};
use crate::game::artifacts::{Catalog, Operation};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::events::{
    self, DrawMode, DrawProgress, DrawReplacementOutcome, DrawReplacementSpec, DrawResult,
    DrawWithReplacementResult, EventId, EventKind, ZoneContinuation, ZoneProgress,
};
use crate::game::scheduler::{self, StackEntry};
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
    #[serde(default, skip_serializing_if = "Option::is_none")]
    movement: Option<ZoneContinuation>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    miracle: Option<scheduler::miracle::Reveal>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    remaining: Vec<(SeatId, u32)>,
}

impl DrawHold {
    pub(super) fn miracle_reveal_source(&self) -> Option<ObjectRef> {
        self.miracle.map(scheduler::miracle::Reveal::source)
    }

    pub(crate) fn seat(&self) -> SeatId {
        self.seat
    }

    pub(crate) fn actor(&self) -> SeatId {
        self.choice().map_or(self.seat, |choice| choice.actor)
    }

    pub(crate) fn committed_count(&self) -> usize {
        self.committed.len()
    }

    pub(crate) fn remaining(&self) -> u32 {
        self.total.saturating_sub(self.committed.len() as u32)
    }

    pub(super) fn choice(&self) -> Option<&events::ZoneChoice> {
        self.movement.as_ref().map(ZoneContinuation::choice)
    }

    pub(super) fn slot(&self, state: &State, catalog: &Catalog) -> Result<crate::game::wire::ChoiceSlot, Error> {
        match (&self.movement, self.miracle) {
            (Some(movement), None) => scheduler::zone_choice_slot(movement.choice()),
            (None, Some(reveal)) => reveal.slot(state, catalog, self.seat),
            _ => Err(invalid_state("Held draw has competing choice authority")),
        }
    }

    pub(super) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<(), Error> {
        use super::batch::canonical::PreparedCanonicalEffect;
        let current = super::current_instruction(catalog, entry)?
            .ok_or_else(|| invalid_state("held draw has no exact active instruction"))?;
        let authored = super::path::operation_at(catalog, entry, path)?;
        let plan_operand = if matches!(authored, Operation::Library {
            instruction: crate::game::artifacts::LibraryInstruction::RevealTopDrawIfCreature,
        }) { authored } else { current.operation };
        let expected_plan: Vec<(SeatId, u32)> = match plan_operand {
            Operation::Library { instruction: crate::game::artifacts::LibraryInstruction::LookCreatureToHandOrDraw } => {
                super::library::require_creature_window_fallback(state,entry)?;
                vec![(entry.object.controller,1)]
            }

            Operation::Library { instruction: crate::game::artifacts::LibraryInstruction::RevealTopDrawIfCreature } => {
                super::library::require_revealed_creature(state, catalog, entry)?;
                vec![(entry.object.controller,1)]
            }
            Operation::DrawRevealDiscardNonland => vec![(entry.object.controller, 1)],
            Operation::PlaceCountersThenFollowup {
                followup: crate::game::artifacts::instruction::CounterSetFollowup::EnteredCreaturesDrawAtTwo,
            } if super::counter_placement::entered_creature_draw_committed(state, entry) =>
                vec![(entry.object.controller, 1)],
            Operation::ReturnLinkedWithSubtypeDraw { subtypes } => {
                if !super::linked_exile::committed_subtype_draw(state, entry, subtypes)? {
                    return Err(invalid_state("subtype draw lacks its qualifying linked return"));
                }
                vec![(entry.object.controller, 1)]
            }
            Operation::DrawFromResult { result } =>
                super::result_draws::plan(state, catalog, entry, *result)?,
            Operation::OfferSeatDraw { offer } =>
                super::seat_draw_offer::draw_plan(state, catalog, entry, offer)?,
            Operation::DrawByPublicCount { quantity } => {
                let (seat, amount) = public_count::read(state, catalog, entry, *quantity)?;
                vec![(seat, amount)]
            }
            Operation::Library { instruction: crate::game::artifacts::LibraryInstruction::Parley { .. } } =>
                super::parley::draw_plan(state),
            Operation::Library { instruction: crate::game::artifacts::LibraryInstruction::RevealLandTappedOtherwiseDraw } =>
                vec![(entry.object.controller, 1)],
            Operation::ApplyCreatureModifierPlan {
                plan: crate::game::artifacts::instruction::CreatureModifierPlan::GrowAndDrawIfToxic,
            } if super::creature_modifiers::toxic_target(state, catalog, entry)? =>
                vec![(entry.object.controller, 1)],
            Operation::DrawForSourceDeathCounter { counter } =>
                vec![(entry.object.controller, super::source_death_counter_amount(state, entry, *counter)?)],
            Operation::EntrantPower { effect: crate::game::artifacts::instruction::EntrantPowerEffect::DrawAtLeastThreeOtherwiseCounters } => {
                let entrant = super::entrant_power_subject(state, entry)?;
                if super::entry_stats(state, catalog, entrant)?.0 < 3 {
                    return Err(invalid_state("held entrant draw requires the high-power branch"));
                }
                vec![(entry.object.controller, 1)]
            }
            Operation::SelectFromHand {
                instruction: crate::game::artifacts::HandSelection::BottomThenDraw { event_player, draw_offset, .. }
            } => {
                let seat = super::private_selection::hand_redraw_player(state, entry, *event_player)?
                    .ok_or_else(|| invalid_state("hand redraw no longer has a live player"))?;
                let cause = super::cause(entry)
                    .ok_or_else(|| invalid_state("hand redraw lacks a resolving cause"))?;
                let count = events::events_after(state, cause).iter().filter(|row| {
                    row.cause == Some(cause)
                    && matches!(row.kind, EventKind::ZoneChanged { origin: Zone::Hand, destination: Zone::Library, .. })
                    && events::hand_change_owner(state, row.id).is_none_or(|owner| owner == seat)
                }).count();
                let draws = u32::try_from(count).ok().and_then(|n| n.checked_add(u32::from(*draw_offset)))
                    .ok_or_else(|| invalid_state("hand redraw movement count overflow"))?;
                vec![(seat, draws)]
            }
            Operation::SelectFromHand {
                instruction:crate::game::artifacts::HandSelection::ShuffleSelectedThenDraw,
            } => {
                let seat = entry.object.controller;
                let cause = super::cause(entry).ok_or_else(||invalid_state("hand shuffle lost its activation"))?;
                let acted = events::events_after(state,cause);
                let mut shuffles = acted.iter().filter(|event| event.cause==Some(cause)
                    && matches!(event.kind,EventKind::LibraryShuffled {owner} if owner==seat));
                let shuffle = shuffles.next().filter(|_| shuffles.next().is_none())
                    .ok_or_else(||invalid_state("held hand draw lost its unique shuffle"))?;
                let count = acted.iter().filter(|row| row.id < shuffle.id && row.cause==Some(cause)
                    && matches!(row.kind,EventKind::ZoneChanged {origin:Zone::Hand,destination:Zone::Library,..})
                    && events::hand_change_owner(state,row.id)==Some(seat)).count();
                vec![(seat,u32::try_from(count).map_err(|_|invalid_state("held hand draw count overflow"))?)]
            }
            Operation::DrawBySelfCombatD20 => vec![(entry.object.controller,super::token_die::draw_count(state,entry)?)],
            Operation::DrawOpponentHandSurplus | Operation::DrawTargetOpponentHandSurplus => {
                let required_opponent = if matches!(current.operation, Operation::DrawTargetOpponentHandSurplus) {
                    let [crate::game::wire::Target::Player { seat }] = entry.object.targets.as_slice()
                        else { return Err(invalid_state("draw surplus lost its announced opponent")); };
                    Some(*seat)
                } else { None };
                vec![(entry.object.controller, super::choose_option::hand_surplus_receipt(
                    state, entry, self.committed.iter().filter(|attempt| attempt.drawn.is_some()).count(),
                    required_opponent,
                )?)]
            }
            Operation::ChooseCardsApnap { selection }
                if selection.action == crate::game::artifacts::ApnapAction::DiscardDrawCount =>
            {
                let actor = entry.object.controller;
                let cause = super::cause(entry).ok_or_else(|| invalid_state("discard draw lost its resolving cause"))?;
                let mut owners = BTreeSet::new();
                let mut movements = BTreeSet::new();
                for event in events::events_after(state, cause).iter().filter(|event| event.cause == Some(cause)) {
                    if let EventKind::EffectDiscarded { actor: by, owner, members } = &event.kind {
                        if *by != actor || *owner == actor || !owners.insert(*owner) || members.len() != 1
                            || !movements.insert(members[0])
                        {
                            return Err(invalid_state("discard draw changed its original payment count"));
                        }
                    }
                }
                let total = u32::try_from(movements.len()).map_err(|_| invalid_state("discard draw count overflow"))?;
                if total == 0 { return Err(invalid_state("discard draw lacks actual committed discards")); }
                vec![(actor, total)]
            }
            Operation::CounterStackFollowup { follow_if_uncounterable: true, target: 0, body, .. }
                if matches!(body.as_slice(), [Operation::DrawAmount {
                    amount: crate::game::artifacts::quantity::AmountExpr::Captured(
                        crate::game::artifacts::quantity::BoundAmountRef::CounterTargetManaValue
                    )
                }]) => {
                let snapshot = entry.counter_target_snapshot.as_ref()
                    .filter(|saved| matches!(entry.object.targets.as_slice(),
                        [crate::game::wire::Target::Stack { stack }] if *stack == saved.stack))
                    .ok_or_else(|| invalid_state("held counter draw lacks its stack snapshot"))?;
                vec![(entry.object.controller, snapshot.mana_value)]
            }
            Operation::DungeonMadWizardLair => {
                super::venture_wizard::frame(state, catalog, entry)?;
                vec![(entry.object.controller, 3)]
            }
            Operation::DrawAmount {
                amount: amount @ crate::game::artifacts::quantity::AmountExpr::Captured(
                    crate::game::artifacts::quantity::BoundAmountRef::PaidObject { .. }
                    | crate::game::artifacts::quantity::BoundAmountRef::CastManaColorCount
                    | crate::game::artifacts::quantity::BoundAmountRef::PaidAddonCount { .. }
                    | crate::game::artifacts::quantity::BoundAmountRef::TargetPlayerHandCount { slot: 0 }
                ),
            } => vec![(entry.object.controller, super::amounts::magnitude(state, catalog, entry, amount)?)],
            Operation::OptionalWholeHandRedraw { plan } =>
                super::discard_hands::optional::draw_plan(state, catalog, entry, path, *plan)?,
            Operation::DiscardHandsDrawGreatest => {
                // The whole-hand discard is the only instruction on this
                // frame. Recover counts from its committed public receipts.
                let cause = super::cause(entry)
                    .ok_or_else(|| invalid_state("held wheel lacks a resolving cause"))?;
                let mut owners = BTreeSet::new();
                let mut maximum = 0usize;
                for row in events::events_after(state, cause) {
                    if row.cause != Some(cause) { continue; }
                    if let EventKind::EffectDiscarded { actor, owner, members } = &row.kind {
                        if *actor != entry.object.controller || !owners.insert(*owner) || members.is_empty() {
                            return Err(invalid_state("wheel discard receipts disagree"));
                        }
                        maximum = maximum.max(members.len());
                    }
                }
                let count = u32::try_from(maximum).map_err(|_| invalid_state("held draw count overflow"))?;
                if count == 0 { return Err(invalid_state("held wheel has no discard receipts")); }
                scheduler::apnap_order(state).into_iter().map(|seat| (seat, count)).collect()
            }
            Operation::DrawControllerAndOpponents {
                controller_amount,
                opponent_amount,
            } => {
                let actor = entry.object.controller;
                scheduler::apnap_order(state)
                    .into_iter()
                    .map(|seat| {
                        let amt = if seat == actor {
                            *controller_amount
                        } else {
                            *opponent_amount
                        };
                        (seat, amt)
                    })
                    .collect()
            }
            _ => match super::normalized::prepare(state, catalog, entry, path)? {
                Some(PreparedCanonicalEffect::Draw { seat, amount }) => vec![(seat, amount)],
                Some(PreparedCanonicalEffect::DrawMany { plan }) => plan,
                _ => {
                    return Err(invalid_state(
                        "held draw lost its checked recipient or authored count",
                    ));
                }
            },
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
        let pos = expected_plan
            .iter()
            .position(|(seat, _)| *seat == self.seat)
            .ok_or_else(|| {
                invalid_state("held draw lost its checked recipient or authored count")
            })?;
        let (seat, amount) = expected_plan[pos];
        if self.remaining != expected_plan[pos + 1..] {
            return Err(invalid_state(
                "held draw remaining recipients disagree with the planned draw order",
            ));
        }
        let followup = authored_draw_followup(state, catalog, entry)?;
        let cause = draw_cause(state, catalog, entry, followup.as_ref())?
            .ok_or_else(|| invalid_state("held draw has no exact resolving cause"))?;
        // Library departures intentionally redact both references for a draw.
        // Authenticate against the retained private link, never a public from.
        let actual = events::events_after(state, cause)
            .iter()
            .filter(|event| event.cause == Some(cause)
                && events::departures::is_library_departure_for(state, event, seat))
            .map(|event| event.id);
        if !self.committed.iter().map(|attempt| attempt.movement).eq(actual) {
            return Err(invalid_state("held draw omitted or repeated a committed movement"));
        }
        let drawn = self.committed.iter().filter(|attempt| attempt.drawn.is_some()).count();
        let expected_total = events::effective_draw_amount_before_attempts(
            state, catalog, seat, amount, drawn,
        ).map_err(|error| effect_error(entry, error))?;
        if self.seat != seat || self.total != expected_total
            || self.committed.len() > self.total as usize
            || (self.miracle.is_none() && self.committed.len() == self.total as usize)
        {
            return Err(invalid_state(
                "held draw changed its requested actor or number of attempts",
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
        match (&self.movement, self.miracle) {
            (Some(movement), None) =>
                events::validate_draw_continuation(state, catalog, seat, Some(cause), movement)
                    .map_err(|error| effect_error(entry, error)),
            (None, Some(reveal)) if self.committed.last().and_then(|attempt| attempt.drawn) == Some(reveal.draw) => {
                reveal.slot(state, catalog, seat)?;
                Ok(())
            }
            _ => Err(invalid_state("Miracle reveal changed its committed draw attempt")),
        }
    }

    pub(super) fn resume(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &crate::game::wire::Selection,
        actor: SeatId,
    ) -> Result<EffectProgress, Error> {
        let resumed = match (self.movement, self.miracle) {
            (Some(movement), None) if movement.choice().actor == actor => {
                let answer = scheduler::decode_zone_choice(movement.choice(), selection)?;
                let progress = events::resume_zone_change(state, catalog, movement, answer)
                    .map_err(|error| effect_error(entry, error))?;
                Some(DrawProgress::Zone(progress))
            }
            (None, Some(reveal)) => {
                reveal.respond(state, catalog, actor, selection)?;
                None
            }
            _ => return Err(invalid_state("Held draw changed its choice or actor")),
        };
        run(
            state,
            catalog,
            entry,
            self.seat,
            self.total,
            self.committed,
            resumed,
            self.remaining,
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
    run(
        state,
        catalog,
        entry,
        seat,
        amount,
        Vec::new(),
        None,
        Vec::new(),
    )
}

/// CR 121.2c orders a single multi-player draw by active player, then turn
/// order. The order in which targets were announced is not the draw order.
pub(super) fn apnap_plan(
    state: &State, seats: &[SeatId], amount: u32,
) -> Result<Vec<(SeatId, u32)>, Error> {
    let plan: Vec<_> = scheduler::apnap_order(state).into_iter()
        .filter(|seat| seats.contains(seat))
        .map(|seat| (seat, amount))
        .collect();
    if plan.len() != seats.len() {
        return Err(invalid_state("draw group has duplicate or inactive recipients"));
    }
    Ok(plan)
}

/// Execute a multi-player draw sequence in exact APNAP order, carrying any
/// remaining `(seat, amount)` legs in `DrawHold` when a draw replacement pauses.
pub(super) fn start_many(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    plan: Vec<(SeatId, u32)>,
) -> Result<EffectProgress, Error> {
    let mut iter = plan.into_iter();
    while let Some((seat, amount)) = iter.next() {
        if amount == 0 {
            continue;
        }
        if !state
            .player(seat)
            .map_err(|error| effect_error(entry, error))?
            .in_game
        {
            continue;
        }
        let remaining: Vec<(SeatId, u32)> = iter.collect();
        return run(
            state,
            catalog,
            entry,
            seat,
            amount,
            Vec::new(),
            None,
            remaining,
        );
    }
    Ok(completed(false))
}

/// Apply one single-draw replacement (`Dredge` or `WinEmptyLibrary`) using the
/// canonical draw-replacement hooks in `events::draw_progress`.
#[allow(dead_code)]
pub(super) fn apply_draw_replacement(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    seat: SeatId,
    spec: DrawReplacementSpec,
    dredge_source: Option<ObjectRef>,
) -> Result<DrawReplacementOutcome, Error> {
    let cause = super::cause(entry);
    match spec {
        DrawReplacementSpec::Dredge { mill_count } => {
            let source = dredge_source
                .ok_or_else(|| invalid_state("dredge replacement requires a source card"))?;
            events::commit_dredge_draw(state, catalog, seat, source, mill_count, cause)
                .map_err(|error| effect_error(entry, error))
        }
        DrawReplacementSpec::WinEmptyLibrary => {
            events::commit_win_empty_library(state, catalog, seat, cause)
                .map_err(|error| effect_error(entry, error))
        }
        DrawReplacementSpec::ExileTopTwoForTurnPlay => Err(invalid_state(
            "draw exile requires the live battlefield provider and exact library prefix",
        )),
        DrawReplacementSpec::MultiplyDraws { .. } => Err(invalid_state(
            "draw multiplication expands draw counts before individual attempts",
        )),
    }
}

/// Execute an ordered draw batch with active `DrawReplacementSpec` hooks
/// (draw multiplication, optional dredge replacement, and empty-library win)
/// while keeping unreplaced `DrawHold` validation and snapshots unchanged.
#[allow(dead_code)]
pub(super) fn start_with_replacements(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    seat: SeatId,
    amount: u32,
    replacements: &[DrawReplacementSpec],
    dredge_source: Option<ObjectRef>,
) -> Result<EffectProgress, Error> {
    if amount == 0 {
        return Ok(completed(false));
    }
    if replacements.is_empty() {
        return start(state, catalog, entry, seat, amount);
    }
    let total = events::multiply_draw_amount(state, seat, amount, replacements)
        .map_err(|error| effect_error(entry, error))?;
    let win_empty = replacements
        .iter()
        .any(|spec| matches!(spec, DrawReplacementSpec::WinEmptyLibrary));
    let dredge_mill = replacements.iter().find_map(|spec| match spec {
        DrawReplacementSpec::Dredge { mill_count } => Some(*mill_count),
        _ => None,
    });
    let cause = super::cause(entry);
    let mut committed = Vec::new();
    let mut replaced_count = 0usize;
    let mut attempted = 0usize;
    while attempted < total as usize {
        if state.top_of_library(seat).is_none() && win_empty {
            let result = events::commit_win_empty_library(state, catalog, seat, cause)
                .map_err(|error| effect_error(entry, error))?;
            if matches!(result, DrawReplacementOutcome::WinProhibited) {
                replaced_count += 1;
                attempted += 1;
                continue;
            }
            return Ok(completed(true));
        }
        if let (Some(source), Some(mill_count)) = (dredge_source, dredge_mill) {
            if events::can_apply_dredge(state, seat, source, mill_count) {
                events::commit_dredge_draw(state, catalog, seat, source, mill_count, cause)
                    .map_err(|error| effect_error(entry, error))?;
                replaced_count += 1;
                attempted += 1;
                continue;
            }
        }
        let progress = events::prepare_draw_one(state, catalog, seat, cause)
            .map_err(|error| effect_error(entry, error))?;
        let draft = match progress {
            DrawProgress::Prohibited => break,
            DrawProgress::Empty => None,
            DrawProgress::Zone(ZoneProgress::Complete(draft)) => Some(draft),
            DrawProgress::Zone(ZoneProgress::Awaiting(movement)) => {
                if total != amount || replaced_count > 0 {
                    return Err(invalid_state(
                        "replaced or multiplied draw encountered an unrepresented replacement choice",
                    ));
                }
                return Ok(pending_effect(
                    entry,
                    PendingInstruction::Draw {
                        request: DrawHold {
                            seat,
                            total,
                            committed,
                            movement: Some(movement),
                            miracle: None,
                            remaining: Vec::new(),
                        },
                    },
                ));
            }
        };
        let (arrival, drawn) =
            match events::commit_draw_one(state, catalog, seat, DrawMode::DuringPlay, draft)
                .map_err(|error| effect_error(entry, error))?
            {
                DrawResult::Prohibited => break,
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
                DrawResult::ExiledForTurn => {
                    replaced_count += 1;
                    attempted += 1;
                    continue;
                }
                DrawResult::Replaced { arrival } => (arrival, None),
            };
        committed.push(DrawAttempt {
            previous: arrival.previous,
            arrival: arrival.object,
            movement: arrival.event,
            drawn,
        });
        attempted += 1;
    }
    Ok(completed(true))
}

#[derive(Clone, Copy, Eq, PartialEq)]
enum DrawFollowup {
    SeatOffer,
    OptionalRedraw,
    PublicCount,
}

/// Only the three staged draw owners publish these receipts. Ordinary draws
/// already have their recipient and amount when they enter this loop.
fn authored_draw_followup<'a>(
    state: &State,
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<Option<super::mode_body::AdmittedInstruction<'a>>, Error> {
    let mut owner = None;
    let rows = entry.public_announcement
        .map_or_else(|| events::journal(state), |anchor| events::events_after(state, anchor));
    for row in rows.iter().rev() {
        let candidate = match &row.kind {
            EventKind::Scheduler(scheduler::SchedulerEvent::DrawOfferStage { stack, .. })
                if *stack == entry.id => DrawFollowup::SeatOffer,
            EventKind::OptionalHandRedrawCommitted { stack, path }
                if *stack == entry.id && path.root() == entry.instruction =>
                    DrawFollowup::OptionalRedraw,
            EventKind::Scheduler(scheduler::SchedulerEvent::PublicDrawCountSealed { stack, .. })
                if *stack == entry.id => DrawFollowup::PublicCount,
            _ => continue,
        };
        if owner.is_some_and(|previous| previous != candidate) {
            return Err(invalid_state("draw has competing staged follow-ups"));
        }
        owner = Some(candidate);
    }
    let Some(owner) = owner else { return Ok(None) };
    let current = super::current_instruction(catalog, entry)?
        .ok_or_else(|| invalid_state("staged draw lacks its authored instruction"))?;
    if !matches!((owner, current.operation),
        (DrawFollowup::SeatOffer, Operation::OfferSeatDraw { .. })
        | (DrawFollowup::OptionalRedraw, Operation::OptionalWholeHandRedraw { .. })
        | (DrawFollowup::PublicCount, Operation::DrawByPublicCount { .. }))
    {
        return Err(invalid_state("staged draw receipt names a different instruction"));
    }
    Ok(Some(current))
}

fn draw_cause(
    state: &State, catalog: &Catalog, entry: &StackEntry,
    followup: Option<&super::mode_body::AdmittedInstruction<'_>>,
) -> Result<Option<EventId>, Error> {
    if let Some(current) = followup {
        let anchor = match current.operation {
            Operation::OptionalWholeHandRedraw { .. } =>
                super::discard_hands::optional::committed(state, entry, &current.path),
            Operation::OfferSeatDraw { .. } =>
                Some(super::seat_draw_offer::draw_stage(state, entry)?.0),
            Operation::DrawByPublicCount { .. } => public_count::draw_anchor(state, entry),
            _ => return Err(invalid_state("draw anchor received an unrelated instruction")),
        };
        return anchor.map(Some)
            .ok_or_else(|| invalid_state("staged draw lost its exact anchor"));
    }
    let anchor = if entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
        .is_some_and(|ability| ability.instructions == [Operation::DrawRevealDiscardNonland])
    {
        reveal_draw_anchor(state, entry)
    } else if super::venture_wizard::is_room(catalog, entry) || super::linked_exile::copied_subtype_return(catalog, entry) {
        entry.public_announcement
    } else {
        super::cause(entry)
    };
    Ok(anchor)
}

pub(super) fn reveal_draw_anchor(state: &State, entry: &StackEntry) -> Option<EventId> {
    super::cause(entry).or_else(|| events::journal(state).iter().rev()
        .find(|row| matches!(row.kind,
            EventKind::Scheduler(scheduler::SchedulerEvent::StackAdded { stack, .. })
                if stack == entry.id))
        .map(|row| row.id))
}

/// Executes ordered ordinary draws, expanding the initial draw count with
/// active `MultiplyDraws` replacements via `events::effective_draw_amount` and
/// committing each attempt via `events::commit_draw_one_with_replacements`
/// (handling `WinEmptyLibrary` cleanly without asserting `attempted_empty_draw`).
fn run(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    seat: SeatId,
    total: u32,
    mut committed: Vec<DrawAttempt>,
    mut resumed: Option<DrawProgress>,
    remaining: Vec<(SeatId, u32)>,
) -> Result<EffectProgress, Error> {
    let followup = authored_draw_followup(state, catalog, entry)?;
    let cause = draw_cause(state, catalog, entry, followup.as_ref())?;
    let total = if committed.is_empty() && resumed.is_none() {
        events::effective_draw_amount(state, catalog, seat, total)
            .map_err(|error| effect_error(entry, error))?
    } else {
        total
    };
    let mut exiled_attempts = 0usize;
    while committed.len() + exiled_attempts < total as usize {
        if super::venture_wizard::is_room(catalog, entry)
            && !events::available_dredge_options(state, catalog, seat).is_empty()
        {
            return Err(Error::unsupported(
                "resolution.captured_draw_cast", "Mad Wizard's Lair",
                "captured draw requires a resolving dredge choice",
            ));
        }
        let progress = match resumed.take() {
            Some(old) => old,
            None => events::prepare_draw_one(state, catalog, seat, cause)
                .map_err(|error| effect_error(entry, error))?,
        };
        let draft = match progress {
            DrawProgress::Prohibited => break,
            DrawProgress::Empty => None,
            DrawProgress::Zone(ZoneProgress::Complete(draft)) => Some(draft),
            DrawProgress::Zone(ZoneProgress::Awaiting(movement)) => {
                if exiled_attempts > 0 {
                    return Err(invalid_state("draw hold cannot omit prior exile replacements"));
                }
                return Ok(pending_effect(
                    entry,
                    PendingInstruction::Draw {
                        request: DrawHold {
                            seat,
                            total,
                            committed,
                            movement: Some(movement),
                            miracle: None,
                            remaining,
                        },
                    },
                ));
            }
        };
        let (arrival, drawn) = match events::commit_draw_with_miracle_window(
            state, catalog, seat, draft, cause,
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
                        "committed draw failed to publish its draw-count observer event",
                    ));
                }
                (arrival, Some(event))
            }
            DrawWithReplacementResult::Draw(DrawResult::ExiledForTurn) => {
                exiled_attempts += 1;
                continue;
            }
            DrawWithReplacementResult::Draw(DrawResult::Replaced { arrival }) => (arrival, None),
            DrawWithReplacementResult::Replaced(DrawReplacementOutcome::WonEmptyLibrary {
                ..
            }) => {
                if super::venture_wizard::is_room(catalog, entry) {
                    return Ok(completed(true));
                }
                break;
            }
            DrawWithReplacementResult::Replaced(DrawReplacementOutcome::WinProhibited) => {
                exiled_attempts += 1;
                continue;
            }
            DrawWithReplacementResult::Replaced(DrawReplacementOutcome::Dredged { .. }) => {
                return Err(invalid_state(
                    "unexpected dredge replacement without a selected dredge source",
                ));
            }
        };
        committed.push(DrawAttempt {
            previous: arrival.previous,
            arrival: arrival.object,
            movement: arrival.event,
            drawn,
        });
        if let Some(reveal) = drawn.and_then(|event| scheduler::miracle::request(state, catalog, seat, event)) {
            if exiled_attempts != 0 {
                return Err(invalid_state("Miracle continuation cannot omit earlier replacement attempts"));
            }
            return Ok(pending_effect(entry, PendingInstruction::Draw {
                request: DrawHold { seat, total, committed, movement: None, miracle: Some(reveal), remaining },
            }));
        }
    }
    if !remaining.is_empty() {
        // A replacement may interrupt any later player's leg. Its hold
        // becomes the active continuation of the same draw instruction.
        return start_many(state, catalog, entry, remaining);
    }
    if let Some(current) = followup {
        return match current.operation {
            Operation::OfferSeatDraw { offer } =>
                super::seat_draw_offer::finish(state, catalog, entry, offer),
            Operation::OptionalWholeHandRedraw { plan } =>
                super::discard_hands::optional::finish_draws(state, catalog, entry, &current.path, *plan),
            Operation::DrawByPublicCount { quantity } =>
                public_count::finish(state, catalog, entry, *quantity),
            _ => Err(invalid_state("draw follow-up changed after its authorization")),
        };
    }
    if super::venture_wizard::is_room(catalog, entry) {
        return super::venture_wizard::finish_draws(state, catalog, entry);
    }
    if entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id)).is_some_and(
        |ability| ability.instructions == [Operation::DrawRevealDiscardNonland],
    ) {
        for attempt in committed {
            let Some(draw) = attempt.drawn else { continue; };
            if !events::drawn_card_matches(state, seat, attempt.arrival, draw) {
                return Err(invalid_state("draw reveal lost its exact hand occurrence"));
            }
            let definition = state.object(attempt.arrival)?.definition.clone();
            events::publish_hand_disclosure(
                state, Some(draw), EventKind::HandRevealed { owner: seat,
                    contents: vec![events::ExileFace { object: attempt.arrival, definition }],
                },
            ).map_err(|error| effect_error(entry, error))?;
        }
        return super::discard_hands::execute_revealed_draws(state, catalog, entry);
    }
    Ok(completed(true))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{CardDefinition, CardType, ManaCost, fixture_card_provenance, fixture_catalog_v6};
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject, Step};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, GameResult, StackId};

    const CASTER: SeatId = SeatId(0);
    const CARD: &str = "00000000-0000-0000-0000-000000000710";

    fn fixture_setup(zones: &[Zone]) -> (Catalog, State, StackEntry) {
        let def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: CARD.into(),
            name: "Draw Hook Fixture".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: Some(1),
            toughness: Some(1),
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![crate::game::artifacts::fixture_ability(
                format!("{CARD}:spell"),
                crate::game::artifacts::AbilityKind::Spell,
                vec![],
                vec![],
            )],
            source: fixture_card_provenance(),
            saga_final_chapter: None,
        };
        let catalog = fixture_catalog_v6(vec![def]).unwrap();
        let cards = zones
            .iter()
            .map(|&zone| FixtureCard {
                definition: CARD.into(),
                owner: CASTER,
                controller: CASTER,
                zone,
                tapped: false,
                commander: false,
            })
            .collect();
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "effects-draws-replacements-test".into(),
                seed: 1,
                first_player: CASTER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "Caster".into(),
                        life: 20,
                    },
                    FixturePlayer {
                        label: "Opponent".into(),
                        life: 20,
                    },
                ],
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
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            object: StackObject {
                controller: CASTER,
                kind: StackKind::Spell,
                source: None,
                program: ProgramRef {
                    card: CARD.into(),
                    ability: None,
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
        };
        (catalog, state, entry)
    }

    #[test]
    fn captured_draw_replay_links_only_the_exact_public_parent_and_private_movements() {
        use crate::game::effects::venture_wizard::{captured, was_free_cast_source};
        use crate::game::effects::dungeon::DungeonId;
        use crate::game::scheduler::{PublicStackAnnouncement, SchedulerEvent, StackDisclosureBasis};
        let (catalog, mut state, mut entry) = fixture_setup(&[
            Zone::Hand, Zone::Library, Zone::Library, Zone::Library,
        ]);
        let prior = state.cards().find(|c| c.zone == Zone::Hand).unwrap().reference();
        let stack = StackId(17);
        let card = DungeonId::MadMage.ordinary_oracle_id().unwrap();
        use crate::game::effects::dungeon::{DungeonRoomRef, DungeonVisit, VentureMode};
        let room_source = ObjectRef { id: crate::game::state::ObjectId(50), incarnation: 1 };
        let precursor = events::emit(&mut state, EventKind::DungeonEntered {
            owner: CASTER, source: room_source, mode: VentureMode::Ordinary,
            visit: DungeonVisit {
                room: DungeonRoomRef::new(DungeonId::MadMage, 8), incarnation: 1,
            },
        }).unwrap();
        let announced = events::emit_caused(&mut state, precursor, EventKind::Scheduler(
            SchedulerEvent::StackAdded {
                stack, controller: CASTER,
                disclosure: Some(PublicStackAnnouncement {
                    declared_modes: Vec::new(),
                    source: room_source,
                    program: ProgramRef { card: card.into(), ability: Some(format!("{card}:room:front:8")) },
                    basis: StackDisclosureBasis::PublicSource,
                }),
            }
        )).unwrap();
        // Exercise the ordinary draw owner against a distinct, historical parent ID.
        entry.action_announcement = Some(announced);
        let execute = |state: &mut State| {
            assert!(matches!(start(state, &catalog, &entry, CASTER, 3).unwrap(),
                EffectProgress::Complete(_)));
            let (attempts, faces) = captured(state, CASTER, announced).unwrap();
            assert_eq!((attempts, faces.len()), (3, 3));
            assert!(!was_free_cast_source(state, stack, announced, faces[0].object));
            events::publish_hand_disclosure(state, Some(announced), EventKind::HandRevealed {
                owner: CASTER, contents: faces.clone(),
            }).unwrap();
            assert!(!was_free_cast_source(state, stack, announced, prior));
            assert!(!was_free_cast_source(state, StackId(16), announced, faces[0].object));
            assert!(!was_free_cast_source(state, stack, precursor, faces[0].object));
            for face in &faces {
                assert!(was_free_cast_source(state, stack, announced, face.object));
            }
            let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
            events::publish_hand_disclosure(state, Some(announced), EventKind::HandRevealed {
                owner: CASTER, contents: vec![faces[0].clone()],
            }).unwrap();
            assert!(!was_free_cast_source(state, stack, announced, faces[0].object));
            saved
        };
        let mut replay = state.clone();
        assert_eq!(execute(&mut state), execute(&mut replay));
    }

    #[test]
    fn staged_draw_requires_its_authored_ability_before_moving_any_card() {
        use crate::game::scheduler::SchedulerEvent;
        let (catalog, mut state, mut entry) = fixture_setup(&[Zone::Battlefield, Zone::Library]);
        let expected = state.objects_in(CASTER, Zone::Library).to_vec();
        entry.object.kind = StackKind::TriggeredAbility;
        entry.object.program.ability = None;
        events::emit(&mut state, EventKind::Scheduler(SchedulerEvent::PublicDrawCountSealed {
            stack: entry.id, seat: CASTER, count: 1,
        })).unwrap();
        let before = events::tail(&state);
        let Err(error) = start(&mut state, &catalog, &entry, CASTER, 1) else {
            panic!("unowned staged draw was accepted");
        };
        assert_eq!(error.code, crate::game::wire::ErrorCode::InvalidState);
        assert_eq!(events::tail(&state), before);
        assert_eq!(state.objects_in(CASTER, Zone::Library), expected);
        assert!(state.objects_in(CASTER, Zone::Hand).is_empty());
    }

    #[test]
    fn combat_result_draw_follows_the_sealed_hit_and_apnap_order() {
        use crate::game::artifacts::instruction::DrawResultSource;
        use crate::game::events::{DamageSource, DamageTarget, TriggerContext, TriggerId, TriggerReceiptId};
        use super::super::result_draws;

        let (catalog, mut state, mut entry) = fixture_setup(&[Zone::Battlefield, Zone::Library, Zone::Library]);
        let opponent = SeatId(1);
        state.scheduler.turn.active = opponent;
        let source = state.battlefield().next().unwrap().reference();
        let dealt = events::emit(&mut state, EventKind::Damage {
            source: DamageSource { object: Some(source), controller: CASTER,
                keywords: Default::default(), colors: Default::default(), protection_creature: Some(true) },
            target: DamageTarget::Player(opponent), attempted: 4, dealt: 2,
            combat: true, assigned_target: None, combat_source: None,
            affected: Some(opponent), equipment: vec![],
        }).unwrap();
        entry.object.kind = StackKind::TriggeredAbility;
        entry.object.source = Some(source);
        entry.trigger_context = TriggerContext::Damage { event: dealt };
        entry.trigger_occurrence = Some(TriggerReceiptId { id: TriggerId(1), cause: dealt, discovery: None });
        let role = DrawResultSource::CombatHitPlayers;
        assert_eq!(result_draws::plan(&state, &catalog, &entry, role).unwrap(),
            [(opponent, 2), (CASTER, 2)]);
        let mut forged = entry.clone();
        forged.trigger_occurrence = None;
        assert!(result_draws::plan(&state, &catalog, &forged, role).is_err());
        result_draws::execute(&mut state, &catalog, &entry, role).unwrap();
        assert_eq!(state.objects_in(CASTER, Zone::Hand).len(), 2);
        assert!(state.player(opponent).unwrap().attempted_empty_draw);
    }

    #[test]
    fn upkeep_result_draw_binds_the_scheduled_player_and_source_counters() {
        use crate::game::artifacts::{CounterKind, instruction::DrawResultSource};
        use crate::game::events::{CounterAmountUpdate, TriggerContext, TriggerId, TriggerReceiptId};
        use crate::game::scheduler::SchedulerEvent;
        use super::super::result_draws;

        let (catalog, mut state, mut entry) = fixture_setup(&[Zone::Battlefield, Zone::Library]);
        let opponent = SeatId(1);
        let source = state.battlefield().next().unwrap().reference();
        state.commit_counter_amounts(&[CounterAmountUpdate {
            object: source, counter: CounterKind::PlusOnePlusOne, before: 0, after: 2,
        }]).unwrap();
        let event = events::emit(&mut state, EventKind::Scheduler(SchedulerEvent::StepBegan {
            active: opponent, step: Step::Upkeep,
        })).unwrap();
        entry.object.kind = StackKind::TriggeredAbility;
        entry.object.source = Some(source);
        entry.trigger_context = TriggerContext::ActualStep { event, turn: 1, source_owner: CASTER };
        entry.trigger_occurrence = Some(TriggerReceiptId { id: TriggerId(1), cause: event, discovery: None });
        let role = DrawResultSource::UpkeepSourceCounters;
        assert_eq!(result_draws::plan(&state, &catalog, &entry, role).unwrap(), [(opponent, 2)]);
        let mut wrong = entry.clone();
        wrong.trigger_context = TriggerContext::None;
        assert!(result_draws::plan(&state, &catalog, &wrong, role).is_err());
        result_draws::execute(&mut state, &catalog, &entry, role).unwrap();
        assert!(state.player(opponent).unwrap().attempted_empty_draw);
        assert!(!state.player(CASTER).unwrap().attempted_empty_draw);
    }

    #[test]
    fn hand_result_draw_publishes_only_the_exact_opponent_hand() {
        use crate::game::artifacts::ManaColor;
        use crate::game::artifacts::entry::BasicLandType;
        use crate::game::artifacts::instruction::DrawResultSource;
        use crate::game::wire::Target;
        use super::super::result_draws;

        let (catalog, _, mut entry) = fixture_setup(&[]);
        let opponent = SeatId(1);
        let mut red = catalog.card(CARD).unwrap().clone();
        red.colors = vec![ManaColor::Red];
        red.color_identity = vec![ManaColor::Red];
        let catalog = fixture_catalog_v6(vec![red]).unwrap();
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "reveal-and-count-fixture".into(), seed: 7, first_player: CASTER,
            config: GameConfig::default(),
            players: vec![
                FixturePlayer { label:"A".into(), life:20 }, FixturePlayer { label:"B".into(), life:20 },
            ],
            cards: [(opponent, Zone::Hand), (CASTER, Zone::Hand), (CASTER, Zone::Library)].into_iter()
                .map(|(owner, zone)| FixtureCard {
                    definition: CARD.into(), owner, controller: owner, zone, tapped:false, commander:false,
                }).collect(),
        }).unwrap();
        let anchor = events::emit(&mut state, EventKind::LifeChanged { seat: CASTER, delta: 0 }).unwrap();
        entry.action_announcement = Some(anchor);
        entry.object.targets = vec![Target::Player { seat: opponent }];
        let hand = state.hand_objects(opponent).unwrap();
        let role = DrawResultSource::RevealedOpponentHand { land: BasicLandType::Mountain };
        assert!(result_draws::plan(&state, &catalog, &entry, role).is_err());
        result_draws::execute(&mut state, &catalog, &entry, role).unwrap();
        assert_eq!(state.objects_in(CASTER, Zone::Hand).len(), 2);
        let revealed = events::events_after(&state, anchor).iter().find_map(|row| match &row.kind {
            EventKind::HandRevealed { owner, contents } if *owner == opponent => Some(contents),
            _ => None,
        }).unwrap();
        assert_eq!(revealed.iter().map(|face| face.object).collect::<Vec<_>>(), hand);
    }

    #[test]
    fn grouped_draw_orders_targets_and_authenticates_hidden_attempts() {
        let (catalog, mut state, entry) = fixture_setup(&[Zone::Library, Zone::Library]);
        let other = SeatId(1);
        state.scheduler.turn.active = other;
        assert_eq!(apnap_plan(&state, &[CASTER, other], 2).unwrap(), vec![(other, 2), (CASTER, 2)]);
        assert!(apnap_plan(&state, &[CASTER, CASTER], 1).is_err());
        assert!(apnap_plan(&state, &[SeatId(9)], 1).is_err());
        let run_plan = |state: &mut State| {
            let before = events::tail(state);
            let result = start_many(state, &catalog, &entry, vec![(other, 1), (CASTER, 2)]).unwrap();
            assert!(matches!(result, EffectProgress::Complete(_)));
            let rows = events::events_after(state, before);
            let draws: Vec<_> = rows.iter().filter(|e| {
                events::departures::is_library_departure_for(state, e, CASTER)
            }).collect();
            assert_eq!(draws.len(), 2);
            assert!(draws.iter().all(|e| matches!(e.kind,
                EventKind::ZoneChanged { from: None, to: None, destination: Zone::Hand, .. }
            ) && !events::departures::is_library_departure_for(state, e, other)));
            assert!(state.player(other).unwrap().attempted_empty_draw);
            serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap()
        };
        let mut replay = state.clone();
        assert_eq!(run_plan(&mut state), run_plan(&mut replay));
    }

    #[test]
    fn start_with_replacements_handles_dredge_and_skips_card_drawn() {
        let (catalog, mut state, entry) = fixture_setup(&[
            Zone::Graveyard,
            Zone::Library,
            Zone::Library,
            Zone::Library,
        ]);
        let dredge_source = state
            .card(state.objects_in(CASTER, Zone::Graveyard)[0])
            .unwrap()
            .reference();
        let progress = start_with_replacements(
            &mut state,
            &catalog,
            &entry,
            CASTER,
            1,
            &[DrawReplacementSpec::Dredge { mill_count: 3 }],
            Some(dredge_source),
        )
        .unwrap();
        assert!(matches!(progress, EffectProgress::Complete(_)));
        assert_eq!(state.objects_in(CASTER, Zone::Library).len(), 0);
        assert_eq!(state.objects_in(CASTER, Zone::Graveyard).len(), 3);
        assert_eq!(state.objects_in(CASTER, Zone::Hand).len(), 1);
        assert!(
            !events::journal(&state)
                .iter()
                .any(|row| matches!(row.kind, EventKind::CardDrawn { .. }))
        );
    }

    #[test]
    fn start_with_replacements_handles_multiply_draws_and_after_first_skip() {
        let (catalog, mut state, entry) =
            fixture_setup(&[Zone::Library, Zone::Library, Zone::Library, Zone::Library]);
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = CASTER;
        state.scheduler.turn.step = Step::Draw;

        let after_first = [DrawReplacementSpec::MultiplyDraws {
            factor: 2,
            after_first_in_own_draw_step: true,
        }];
        // First draw in own draw step stays 1.
        start_with_replacements(&mut state, &catalog, &entry, CASTER, 1, &after_first, None)
            .unwrap();
        assert_eq!(state.objects_in(CASTER, Zone::Hand).len(), 1);
        // Second draw in own draw step doubles to 2 (total hand = 3).
        start_with_replacements(&mut state, &catalog, &entry, CASTER, 1, &after_first, None)
            .unwrap();
        assert_eq!(state.objects_in(CASTER, Zone::Hand).len(), 3);
    }

    #[test]
    fn start_with_replacements_handles_win_empty_library() {
        let (catalog, mut state, entry) = fixture_setup(&[]);
        let progress = start_with_replacements(
            &mut state,
            &catalog,
            &entry,
            CASTER,
            1,
            &[DrawReplacementSpec::WinEmptyLibrary],
            None,
        )
        .unwrap();
        assert!(matches!(progress, EffectProgress::Complete(_)));
        assert_eq!(state.result(), Some(GameResult::Winner(CASTER)));
        assert!(!state.player(CASTER).unwrap().attempted_empty_draw);
        assert!(
            !events::journal(&state)
                .iter()
                .any(|row| matches!(row.kind, EventKind::CardDrawn { .. }))
        );
    }
}
