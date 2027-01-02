//! One exact pending ordinary draw movement inside an ordered instruction.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::draws::{DrawAttempt, DrawHold};

pub mod public_count;

use std::collections::BTreeSet;

use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::Operation;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::PendingInstruction;
use np_rules_state_data::events::library_disclosure::ExileFace;
use np_rules_state_data::events::{EventId, EventKind, ZoneChoice, ZoneContinuation};
use np_rules_state_data::scheduler::{SchedulerEvent, StackEntry};
use np_rules_state_data::state::{ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::{ChoiceSlot, Error, Selection, Target};

use crate::compat::{completed, effect_error, invalid_state, pending_effect};
use crate::host::{
    AdmittedInstruction, DrawMode, DrawProgress, DrawReplacementOutcome, DrawReplacementSpec,
    DrawResult, DrawWithReplacementResult, EffectProgress, EffectsLibraryHost,
    PreparedCanonicalEffect, ZoneProgress,
};

pub trait DrawHoldExt: Sized {
    fn miracle_reveal_source(&self) -> Option<ObjectRef>;
    fn seat(&self) -> SeatId;
    fn actor(&self) -> SeatId;
    fn committed_count(&self) -> usize;
    fn remaining(&self) -> u32;
    fn choice(&self) -> Option<&ZoneChoice>;
    fn slot(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
    ) -> Result<ChoiceSlot, Error>;
    fn validate(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<(), Error>;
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

impl DrawHoldExt for DrawHold {
    fn miracle_reveal_source(&self) -> Option<ObjectRef> {
        self.miracle.map(|reveal| reveal.source)
    }
    fn seat(&self) -> SeatId {
        self.seat
    }
    fn actor(&self) -> SeatId {
        self.choice().map_or(self.seat, |choice| choice.actor)
    }
    fn committed_count(&self) -> usize {
        self.committed.len()
    }
    fn remaining(&self) -> u32 {
        self.total.saturating_sub(self.committed.len() as u32)
    }
    fn choice(&self) -> Option<&ZoneChoice> {
        self.movement.as_ref().map(ZoneContinuation::choice)
    }
    fn slot(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
    ) -> Result<ChoiceSlot, Error> {
        match (&self.movement, self.miracle) {
            (Some(movement), None) => host.zone_choice_slot(movement.choice()),
            (None, Some(reveal)) => host.miracle_slot(&reveal, state, catalog, self.seat),
            _ => Err(invalid_state("Held draw has competing choice authority")),
        }
    }
    fn validate(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<(), Error> {
        let current = host
            .current_instruction(catalog, entry)?
            .ok_or_else(|| invalid_state("held draw has no exact active instruction"))?;
        let authored = host.operation_at(catalog, entry, path)?;
        let plan_operand = if matches!(
            authored,
            Operation::Library {
                instruction: np_card_program::artifacts::LibraryInstruction::RevealTopDrawIfCreature,
            }
        ) {
            authored
        } else {
            current.operation
        };
        let expected_plan: Vec<(SeatId, u32)> = match plan_operand {
            Operation::Library {
                instruction:
                    np_card_program::artifacts::LibraryInstruction::LookCreatureToHandOrDraw,
            } => {
                crate::library::require_creature_window_fallback(host, state, entry)?;
                vec![(entry.object.controller, 1)]
            }
            Operation::Library {
                instruction: np_card_program::artifacts::LibraryInstruction::RevealTopDrawIfCreature,
            } => {
                crate::library::require_revealed_creature(host, state, catalog, entry)?;
                vec![(entry.object.controller, 1)]
            }
            Operation::DrawRevealDiscardNonland => vec![(entry.object.controller, 1)],
            Operation::PlaceCountersThenFollowup {
                followup: np_card_program::artifacts::instruction::CounterSetFollowup::EnteredCreaturesDrawAtTwo,
            } if host.counter_placement_entered_creature_draw_committed(state, entry) => {
                vec![(entry.object.controller, 1)]
            }
            Operation::ReturnLinkedWithSubtypeDraw { subtypes } => {
                if !host.linked_exile_committed_subtype_draw(state, entry, subtypes)? {
                    return Err(invalid_state(
                        "subtype draw lacks its qualifying linked return",
                    ));
                }
                vec![(entry.object.controller, 1)]
            }
            Operation::DrawFromResult { result } => {
                crate::result_draws::plan(host, state, catalog, entry, *result)?
            }
            Operation::OfferSeatDraw { offer } => {
                crate::seat_draw_offer::draw_plan(host, state, catalog, entry, offer)?
            }
            Operation::DrawByPublicCount { quantity } => {
                let (seat, amount) = public_count::read(host, state, catalog, entry, *quantity)?;
                vec![(seat, amount)]
            }
            Operation::Library {
                instruction: np_card_program::artifacts::LibraryInstruction::Parley { .. },
            } => crate::parley::draw_plan(host, state),
            Operation::Library {
                instruction:
                    np_card_program::artifacts::LibraryInstruction::RevealLandTappedOtherwiseDraw,
            } => vec![(entry.object.controller, 1)],
            Operation::ApplyCreatureModifierPlan {
                plan: np_card_program::artifacts::instruction::CreatureModifierPlan::GrowAndDrawIfToxic,
            } if host.creature_modifiers_toxic_target(state, catalog, entry)? => {
                vec![(entry.object.controller, 1)]
            }
            Operation::DrawForSourceDeathCounter { counter } => vec![(
                entry.object.controller,
                host.source_death_counter_amount(state, entry, *counter)?,
            )],
            Operation::EntrantPower {
                effect:
                    np_card_program::artifacts::instruction::EntrantPowerEffect::DrawAtLeastThreeOtherwiseCounters,
            } => {
                let entrant = host.entrant_power_subject(state, entry)?;
                if host.entry_stats(state, catalog, entrant)?.0 < 3 {
                    return Err(invalid_state(
                        "held entrant draw requires the high-power branch",
                    ));
                }
                vec![(entry.object.controller, 1)]
            }
            Operation::SelectFromHand {
                instruction:
                    np_card_program::artifacts::HandSelection::BottomThenDraw {
                        event_player,
                        draw_offset,
                        ..
                    },
            } => {
                let seat = host
                    .private_selection_hand_redraw_player(state, entry, *event_player)?
                    .ok_or_else(|| invalid_state("hand redraw no longer has a live player"))?;
                let cause = host
                    .effect_cause(entry)
                    .ok_or_else(|| invalid_state("hand redraw lacks a resolving cause"))?;
                let count = host
                    .events_after(state, cause)
                    .iter()
                    .filter(|row| {
                        row.cause == Some(cause)
                            && matches!(
                                row.kind,
                                EventKind::ZoneChanged {
                                    origin: Zone::Hand,
                                    destination: Zone::Library,
                                    ..
                                }
                            )
                            && host
                                .hand_change_owner(state, row.id)
                                .is_none_or(|owner| owner == seat)
                    })
                    .count();
                let draws = u32::try_from(count)
                    .ok()
                    .and_then(|n| n.checked_add(u32::from(*draw_offset)))
                    .ok_or_else(|| invalid_state("hand redraw movement count overflow"))?;
                vec![(seat, draws)]
            }
            Operation::SelectFromHand {
                instruction: np_card_program::artifacts::HandSelection::ShuffleSelectedThenDraw,
            } => {
                let seat = entry.object.controller;
                let cause = host
                    .effect_cause(entry)
                    .ok_or_else(|| invalid_state("hand shuffle lost its activation"))?;
                let acted = host.events_after(state, cause);
                let mut shuffles = acted.iter().filter(|event| {
                    event.cause == Some(cause)
                        && matches!(event.kind, EventKind::LibraryShuffled { owner } if owner == seat)
                });
                let shuffle = shuffles
                    .next()
                    .filter(|_| shuffles.next().is_none())
                    .ok_or_else(|| invalid_state("held hand draw lost its unique shuffle"))?;
                let count = acted
                    .iter()
                    .filter(|row| {
                        row.id < shuffle.id
                            && row.cause == Some(cause)
                            && matches!(
                                row.kind,
                                EventKind::ZoneChanged {
                                    origin: Zone::Hand,
                                    destination: Zone::Library,
                                    ..
                                }
                            )
                            && host.hand_change_owner(state, row.id) == Some(seat)
                    })
                    .count();
                vec![(
                    seat,
                    u32::try_from(count)
                        .map_err(|_| invalid_state("held hand draw count overflow"))?,
                )]
            }
            Operation::DrawBySelfCombatD20 => {
                vec![(entry.object.controller, host.token_die_draw_count(state, entry)?)]
            }
            Operation::DrawOpponentHandSurplus | Operation::DrawTargetOpponentHandSurplus => {
                let required_opponent = if matches!(
                    current.operation,
                    Operation::DrawTargetOpponentHandSurplus
                ) {
                    let [Target::Player { seat }] = entry.object.targets.as_slice() else {
                        return Err(invalid_state("draw surplus lost its announced opponent"));
                    };
                    Some(*seat)
                } else {
                    None
                };
                vec![(
                    entry.object.controller,
                    host.choose_option_hand_surplus_receipt(
                        state,
                        entry,
                        self.committed
                            .iter()
                            .filter(|attempt| attempt.drawn.is_some())
                            .count(),
                        required_opponent,
                    )?,
                )]
            }
            Operation::ChooseCardsApnap { selection }
                if selection.action == np_card_program::artifacts::ApnapAction::DiscardDrawCount =>
            {
                let actor = entry.object.controller;
                let cause = host
                    .effect_cause(entry)
                    .ok_or_else(|| invalid_state("discard draw lost its resolving cause"))?;
                let mut owners = BTreeSet::new();
                let mut movements = BTreeSet::new();
                for event in host
                    .events_after(state, cause)
                    .iter()
                    .filter(|event| event.cause == Some(cause))
                {
                    if let EventKind::EffectDiscarded {
                        actor: by,
                        owner,
                        members,
                    } = &event.kind
                        && (*by != actor
                            || *owner == actor
                            || !owners.insert(*owner)
                            || members.len() != 1
                            || !movements.insert(members[0]))
                    {
                        return Err(invalid_state(
                            "discard draw changed its original payment count",
                        ));
                    }
                }
                let total = u32::try_from(movements.len())
                    .map_err(|_| invalid_state("discard draw count overflow"))?;
                if total == 0 {
                    return Err(invalid_state(
                        "discard draw lacks actual committed discards",
                    ));
                }
                vec![(actor, total)]
            }
            Operation::CounterStackFollowup {
                follow_if_uncounterable: true,
                target: 0,
                body,
                ..
            } if matches!(
                body.as_slice(),
                [Operation::DrawAmount {
                    amount: np_card_program::artifacts::quantity::AmountExpr::Captured(
                        np_card_program::artifacts::quantity::BoundAmountRef::CounterTargetManaValue
                    )
                }]
            ) =>
            {
                let snapshot = entry
                    .counter_target_snapshot
                    .as_ref()
                    .filter(|saved| {
                        matches!(
                            entry.object.targets.as_slice(),
                            [Target::Stack { stack }] if *stack == saved.stack
                        )
                    })
                    .ok_or_else(|| invalid_state("held counter draw lacks its stack snapshot"))?;
                vec![(entry.object.controller, snapshot.mana_value)]
            }
            Operation::DungeonMadWizardLair => {
                host.venture_wizard_frame(state, catalog, entry)?;
                vec![(entry.object.controller, 3)]
            }
            Operation::DrawAmount {
                amount:
                    amount @ np_card_program::artifacts::quantity::AmountExpr::Captured(
                        np_card_program::artifacts::quantity::BoundAmountRef::PaidObject { .. }
                        | np_card_program::artifacts::quantity::BoundAmountRef::CastManaColorCount
                        | np_card_program::artifacts::quantity::BoundAmountRef::PaidAddonCount { .. }
                        | np_card_program::artifacts::quantity::BoundAmountRef::TargetPlayerHandCount {
                            slot: 0,
                        },
                    ),
            } => vec![(
                entry.object.controller,
                host.amounts_magnitude(state, catalog, entry, amount)?,
            )],
            Operation::OptionalWholeHandRedraw { plan } => {
                crate::discard_hands::optional::draw_plan(host, state, catalog, entry, path, *plan)?
            }
            Operation::DiscardHandsDrawGreatest => {
                let cause = host
                    .effect_cause(entry)
                    .ok_or_else(|| invalid_state("held wheel lacks a resolving cause"))?;
                let mut owners = BTreeSet::new();
                let mut maximum = 0usize;
                for row in host.events_after(state, cause) {
                    if row.cause != Some(cause) {
                        continue;
                    }
                    if let EventKind::EffectDiscarded {
                        actor,
                        owner,
                        members,
                    } = &row.kind
                    {
                        if *actor != entry.object.controller
                            || !owners.insert(*owner)
                            || members.is_empty()
                        {
                            return Err(invalid_state("wheel discard receipts disagree"));
                        }
                        maximum = maximum.max(members.len());
                    }
                }
                let count = u32::try_from(maximum)
                    .map_err(|_| invalid_state("held draw count overflow"))?;
                if count == 0 {
                    return Err(invalid_state("held wheel has no discard receipts"));
                }
                host.apnap_order(state)
                    .into_iter()
                    .map(|seat| (seat, count))
                    .collect()
            }
            Operation::DrawControllerAndOpponents {
                controller_amount,
                opponent_amount,
            } => {
                let actor = entry.object.controller;
                host.apnap_order(state)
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
            _ => match host.normalized_prepare(state, catalog, entry, path)? {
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
        let followup = authored_draw_followup(host, state, catalog, entry)?;
        let cause = draw_cause(host, state, catalog, entry, followup.as_ref())?
            .ok_or_else(|| invalid_state("held draw has no exact resolving cause"))?;
        let actual = host
            .events_after(state, cause)
            .iter()
            .filter(|event| {
                event.cause == Some(cause) && host.is_library_departure_for(state, event, seat)
            })
            .map(|event| event.id);
        if !self.committed.iter().map(|attempt| attempt.movement).eq(actual) {
            return Err(invalid_state(
                "held draw omitted or repeated a committed movement",
            ));
        }
        let drawn = self
            .committed
            .iter()
            .filter(|attempt| attempt.drawn.is_some())
            .count();
        let expected_total = host
            .effective_draw_amount_before_attempts(state, catalog, seat, amount, drawn)
            .map_err(|error| effect_error(entry, error))?;
        if self.seat != seat
            || self.total != expected_total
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
            validate_attempt(host, state, seat, attempt)?;
        }
        match (&self.movement, self.miracle) {
            (Some(movement), None) => host
                .validate_draw_continuation(state, catalog, seat, Some(cause), movement)
                .map_err(|error| effect_error(entry, error)),
            (None, Some(reveal))
                if self.committed.last().and_then(|attempt| attempt.drawn) == Some(reveal.draw) =>
            {
                host.miracle_slot(&reveal, state, catalog, seat)?;
                Ok(())
            }
            _ => Err(invalid_state(
                "Miracle reveal changed its committed draw attempt",
            )),
        }
    }
    fn resume(
        self,
        host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<EffectProgress, Error> {
        let resumed = match (self.movement, self.miracle) {
            (Some(movement), None) if movement.choice().actor == actor => {
                let answer = host.decode_zone_choice(movement.choice(), selection)?;
                let progress = host
                    .resume_zone_change(state, catalog, movement, answer)
                    .map_err(|error| effect_error(entry, error))?;
                Some(DrawProgress::Zone(progress))
            }
            (None, Some(reveal)) => {
                host.miracle_respond(&reveal, state, catalog, actor, selection)?;
                None
            }
            _ => return Err(invalid_state("Held draw changed its choice or actor")),
        };
        run(
            host,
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

fn validate_attempt(
    host: &dyn EffectsLibraryHost,
    state: &State,
    seat: SeatId,
    attempt: &DrawAttempt,
) -> Result<(), Error> {
    let receipt = host
        .departure(state, attempt.previous)
        .ok_or_else(|| invalid_state("draw attempt has no exact retained departure"))?;
    let drawn = receipt.destination == Zone::Hand;
    if receipt.event != attempt.movement
        || receipt.arrival != attempt.arrival
        || receipt.before.owner != seat
        || receipt.before.origin != Zone::Library
        || drawn != attempt.drawn.is_some()
        || attempt
            .drawn
            .is_some_and(|event| !host.drawn_card_matches(state, seat, attempt.arrival, event))
    {
        return Err(invalid_state(
            "held draw has an unrelated committed result",
        ));
    }
    let emitted_draws: Vec<_> = host
        .events_after(state, attempt.movement)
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

pub fn start(
    host: &dyn EffectsLibraryHost,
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
        host,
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

pub fn apnap_plan(
    host: &dyn EffectsLibraryHost,
    state: &State,
    seats: &[SeatId],
    amount: u32,
) -> Result<Vec<(SeatId, u32)>, Error> {
    let plan: Vec<_> = host
        .apnap_order(state)
        .into_iter()
        .filter(|seat| seats.contains(seat))
        .map(|seat| (seat, amount))
        .collect();
    if plan.len() != seats.len() {
        return Err(invalid_state(
            "draw group has duplicate or inactive recipients",
        ));
    }
    Ok(plan)
}

pub fn start_many(
    host: &dyn EffectsLibraryHost,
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
            host,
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

#[allow(dead_code)]
pub fn apply_draw_replacement(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    seat: SeatId,
    spec: DrawReplacementSpec,
    dredge_source: Option<ObjectRef>,
) -> Result<DrawReplacementOutcome, Error> {
    let cause = host.effect_cause(entry);
    match spec {
        DrawReplacementSpec::Dredge { mill_count } => {
            let source = dredge_source
                .ok_or_else(|| invalid_state("dredge replacement requires a source card"))?;
            host.commit_dredge_draw(state, catalog, seat, source, mill_count, cause)
                .map_err(|error| effect_error(entry, error))
        }
        DrawReplacementSpec::WinEmptyLibrary => host
            .commit_win_empty_library(state, catalog, seat, cause)
            .map_err(|error| effect_error(entry, error)),
        DrawReplacementSpec::ExileTopTwoForTurnPlay => Err(invalid_state(
            "draw exile requires the live battlefield provider and exact library prefix",
        )),
        DrawReplacementSpec::MultiplyDraws { .. } => Err(invalid_state(
            "draw multiplication expands draw counts before individual attempts",
        )),
    }
}

#[allow(dead_code)]
pub fn start_with_replacements(
    host: &dyn EffectsLibraryHost,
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
        return start(host, state, catalog, entry, seat, amount);
    }
    let total = host
        .multiply_draw_amount(state, seat, amount, replacements)
        .map_err(|error| effect_error(entry, error))?;
    let win_empty = replacements
        .iter()
        .any(|spec| matches!(spec, DrawReplacementSpec::WinEmptyLibrary));
    let dredge_mill = replacements.iter().find_map(|spec| match spec {
        DrawReplacementSpec::Dredge { mill_count } => Some(*mill_count),
        _ => None,
    });
    let cause = host.effect_cause(entry);
    let mut committed = Vec::new();
    let mut replaced_count = 0usize;
    let mut attempted = 0usize;
    while attempted < total as usize {
        if state.top_of_library(seat).is_none() && win_empty {
            let result = host
                .commit_win_empty_library(state, catalog, seat, cause)
                .map_err(|error| effect_error(entry, error))?;
            if matches!(result, DrawReplacementOutcome::WinProhibited) {
                replaced_count += 1;
                attempted += 1;
                continue;
            }
            return Ok(completed(true));
        }
        if let (Some(source), Some(mill_count)) = (dredge_source, dredge_mill)
            && host.can_apply_dredge(state, seat, source, mill_count)
        {
            host.commit_dredge_draw(state, catalog, seat, source, mill_count, cause)
                .map_err(|error| effect_error(entry, error))?;
            replaced_count += 1;
            attempted += 1;
            continue;
        }
        let progress = host
            .prepare_draw_one(state, catalog, seat, cause)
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
        let (arrival, drawn) = match host
            .commit_draw_one(state, catalog, seat, DrawMode::DuringPlay, draft)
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
                    host.event_at(state, event).map(|row| &row.kind),
                    Some(EventKind::CardDrawn { seat: actual, .. }) if *actual == seat
                ) && host.drawn_card_matches(state, seat, arrival.object, event);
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

fn authored_draw_followup<'a>(
    host: &dyn EffectsLibraryHost,
    state: &State,
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<Option<AdmittedInstruction<'a>>, Error> {
    let mut owner = None;
    let rows = entry
        .public_announcement
        .map_or_else(|| host.journal(state), |anchor| host.events_after(state, anchor));
    for row in rows.iter().rev() {
        let candidate = match &row.kind {
            EventKind::Scheduler(SchedulerEvent::DrawOfferStage { stack, .. })
                if *stack == entry.id =>
            {
                DrawFollowup::SeatOffer
            }
            EventKind::OptionalHandRedrawCommitted { stack, path }
                if *stack == entry.id && path.root() == entry.instruction =>
            {
                DrawFollowup::OptionalRedraw
            }
            EventKind::Scheduler(SchedulerEvent::PublicDrawCountSealed { stack, .. })
                if *stack == entry.id =>
            {
                DrawFollowup::PublicCount
            }
            _ => continue,
        };
        if owner.is_some_and(|previous| previous != candidate) {
            return Err(invalid_state("draw has competing staged follow-ups"));
        }
        owner = Some(candidate);
    }
    let Some(owner) = owner else { return Ok(None) };
    let current = host
        .current_instruction(catalog, entry)?
        .ok_or_else(|| invalid_state("staged draw lacks its authored instruction"))?;
    if !matches!(
        (owner, current.operation),
        (DrawFollowup::SeatOffer, Operation::OfferSeatDraw { .. })
            | (
                DrawFollowup::OptionalRedraw,
                Operation::OptionalWholeHandRedraw { .. }
            )
            | (DrawFollowup::PublicCount, Operation::DrawByPublicCount { .. })
    ) {
        return Err(invalid_state(
            "staged draw receipt names a different instruction",
        ));
    }
    Ok(Some(current))
}

fn draw_cause(
    host: &dyn EffectsLibraryHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    followup: Option<&AdmittedInstruction<'_>>,
) -> Result<Option<EventId>, Error> {
    if let Some(current) = followup {
        let anchor = match current.operation {
            Operation::OptionalWholeHandRedraw { .. } => {
                crate::discard_hands::optional::committed(host, state, entry, &current.path)
            }
            Operation::OfferSeatDraw { .. } => {
                Some(crate::seat_draw_offer::draw_stage(host, state, entry)?.0)
            }
            Operation::DrawByPublicCount { .. } => public_count::draw_anchor(host, state, entry),
            _ => {
                return Err(invalid_state(
                    "draw anchor received an unrelated instruction",
                ));
            }
        };
        return anchor
            .map(Some)
            .ok_or_else(|| invalid_state("staged draw lost its exact anchor"));
    }
    let anchor = if entry
        .object
        .program
        .ability
        .as_deref()
        .and_then(|id| catalog.ability(id))
        .is_some_and(|ability| ability.instructions == [Operation::DrawRevealDiscardNonland])
    {
        reveal_draw_anchor(host, state, entry)
    } else if host.venture_wizard_is_room(catalog, entry)
        || host.linked_exile_copied_subtype_return(catalog, entry)
    {
        entry.public_announcement
    } else {
        host.effect_cause(entry)
    };
    Ok(anchor)
}

pub fn reveal_draw_anchor(
    host: &dyn EffectsLibraryHost,
    state: &State,
    entry: &StackEntry,
) -> Option<EventId> {
    host.effect_cause(entry).or_else(|| {
        host.journal(state)
            .iter()
            .rev()
            .find(|row| {
                matches!(
                    row.kind,
                    EventKind::Scheduler(SchedulerEvent::StackAdded { stack, .. })
                        if stack == entry.id
                )
            })
            .map(|row| row.id)
    })
}

#[allow(clippy::too_many_arguments)]
fn run(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    seat: SeatId,
    total: u32,
    mut committed: Vec<DrawAttempt>,
    mut resumed: Option<DrawProgress>,
    remaining: Vec<(SeatId, u32)>,
) -> Result<EffectProgress, Error> {
    let followup = authored_draw_followup(host, state, catalog, entry)?;
    let cause = draw_cause(host, state, catalog, entry, followup.as_ref())?;
    let total = if committed.is_empty() && resumed.is_none() {
        host.effective_draw_amount(state, catalog, seat, total)
            .map_err(|error| effect_error(entry, error))?
    } else {
        total
    };
    let mut exiled_attempts = 0usize;
    while committed.len() + exiled_attempts < total as usize {
        if host.venture_wizard_is_room(catalog, entry)
            && !host.available_dredge_options(state, catalog, seat).is_empty()
        {
            return Err(Error::new(
                np_rules_state_data::wire::ErrorCode::InvalidState,
                "captured draw requires a resolving dredge choice",
            ));
        }
        let progress = match resumed.take() {
            Some(old) => old,
            None => host
                .prepare_draw_one(state, catalog, seat, cause)
                .map_err(|error| effect_error(entry, error))?,
        };
        let draft = match progress {
            DrawProgress::Prohibited => break,
            DrawProgress::Empty => None,
            DrawProgress::Zone(ZoneProgress::Complete(draft)) => Some(draft),
            DrawProgress::Zone(ZoneProgress::Awaiting(movement)) => {
                if exiled_attempts > 0 {
                    return Err(invalid_state(
                        "draw hold cannot omit prior exile replacements",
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
                            remaining,
                        },
                    },
                ));
            }
        };
        let (arrival, drawn) = match host
            .commit_draw_with_miracle_window(state, catalog, seat, draft, cause)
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
                if host.venture_wizard_is_room(catalog, entry) {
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
        if let Some(reveal) = drawn.and_then(|event| host.miracle_request(state, catalog, seat, event))
        {
            if exiled_attempts != 0 {
                return Err(invalid_state(
                    "Miracle continuation cannot omit earlier replacement attempts",
                ));
            }
            return Ok(pending_effect(
                entry,
                PendingInstruction::Draw {
                    request: DrawHold {
                        seat,
                        total,
                        committed,
                        movement: None,
                        miracle: Some(reveal),
                        remaining,
                    },
                },
            ));
        }
    }
    if !remaining.is_empty() {
        return start_many(host, state, catalog, entry, remaining);
    }
    if let Some(current) = followup {
        return match current.operation {
            Operation::OfferSeatDraw { offer } => {
                crate::seat_draw_offer::finish(host, state, catalog, entry, offer)
            }
            Operation::OptionalWholeHandRedraw { plan } => {
                crate::discard_hands::optional::finish_draws(
                    host,
                    state,
                    catalog,
                    entry,
                    &current.path,
                    *plan,
                )
            }
            Operation::DrawByPublicCount { quantity } => {
                public_count::finish(host, state, catalog, entry, *quantity)
            }
            _ => Err(invalid_state(
                "draw follow-up changed after its authorization",
            )),
        };
    }
    if host.venture_wizard_is_room(catalog, entry) {
        return host.venture_wizard_finish_draws(state, catalog, entry);
    }
    if entry
        .object
        .program
        .ability
        .as_deref()
        .and_then(|id| catalog.ability(id))
        .is_some_and(|ability| ability.instructions == [Operation::DrawRevealDiscardNonland])
    {
        for attempt in committed {
            let Some(draw) = attempt.drawn else { continue };
            if !host.drawn_card_matches(state, seat, attempt.arrival, draw) {
                return Err(invalid_state("draw reveal lost its exact hand occurrence"));
            }
            let definition = state
                .object(attempt.arrival)
                .map_err(|error| effect_error(entry, error))?
                .definition
                .clone();
            host.publish_hand_disclosure(
                state,
                Some(draw),
                EventKind::HandRevealed {
                    owner: seat,
                    contents: vec![ExileFace {
                        object: attempt.arrival,
                        definition,
                    }],
                },
            )
            .map_err(|error| effect_error(entry, error))?;
        }
        return crate::discard_hands::execute_revealed_draws(host, state, catalog, entry);
    }
    Ok(completed(true))
}

#[cfg(test)]
mod tests {
    // Full test bodies live in rules-runtime/src/game/effects/draws.rs
    // and require the full Game/Driver/events integration harness.
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn draw_amount_emits_card_drawn_events_and_respects_replacement() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn draw_hold_validates_committed_attempts_and_resumes_choice() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn draw_empty_library_sets_loss_mark_unless_replaced() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn draw_many_respects_apnap_order() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn draw_with_replacements_multiplies_and_dredges() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn draw_win_empty_library_replaces_loss_mark() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn draw_miracle_window_suspends_and_resumes() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn draw_reveal_discard_nonland_reveals_each_drawn_card() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn draw_mad_wizard_lair_completes_room_draws() {}
}
