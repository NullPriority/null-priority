//! APNAP optional draw and matching token offers.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use np_card_program::artifacts::instruction::{DrawOffer, DrawOfferResult, DrawOfferSeats};
use np_card_program::artifacts::{Operation, TargetRequirement};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::PendingInstruction;
use np_rules_state_data::events::occurrences::TriggerContext;
use np_rules_state_data::events::{EventId, EventKind};
use np_rules_state_data::scheduler::{SchedulerEvent, StackEntry};
use np_rules_state_data::state::{SeatId, State};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};

use crate::compat::{completed, effect_error, invalid_state, pending_effect};
use crate::draws;
use crate::host::{EffectProgress, EffectsLibraryHost};

const SLOT: &str = "seat_draw_offer";

fn parent(host: &dyn EffectsLibraryHost, entry: &StackEntry) -> Result<EventId, Error> {
    entry
        .public_announcement
        .or_else(|| host.effect_cause(entry))
        .ok_or_else(|| invalid_state("seat offer lost its resolving cause"))
}

fn authored<'a>(
    host: &dyn EffectsLibraryHost,
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<&'a DrawOffer, Error> {
    let Some(Operation::OfferSeatDraw { offer }) = host
        .current_instruction(catalog, entry)?
        .map(|current| current.operation)
    else {
        return Err(invalid_state("seat offer lacks its authored result"));
    };
    Ok(offer)
}

fn seats(
    host: &dyn EffectsLibraryHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    offer: &DrawOffer,
) -> Result<Vec<SeatId>, Error> {
    let mut order = host.apnap_order(state);
    let actor = entry.object.controller;
    match offer.seats {
        DrawOfferSeats::All => Ok(order),
        DrawOfferSeats::ControllerOpponents => {
            let start = order
                .iter()
                .position(|seat| *seat == actor)
                .ok_or_else(|| invalid_state("matching offer lost its controller's turn order"))?;
            order.rotate_left(start);
            Ok(order.into_iter().skip(1).collect())
        }
        DrawOfferSeats::CasterOpponents => {
            let TriggerContext::Cast { spell, caster } = entry.trigger_context else {
                return Err(invalid_state("seat offer needs its cast occurrence"));
            };
            let cause = entry
                .trigger_occurrence
                .ok_or_else(|| invalid_state("seat offer lacks its exact cast receipt"))?
                .cause;
            if !matches!(host.event_at(state, cause).map(|row| &row.kind),
                Some(EventKind::SpellCast { seat, source, .. }) if (*seat, *source) == (caster, spell))
            {
                return Err(invalid_state("seat offer changed its original caster"));
            }
            Ok(order.into_iter().filter(|seat| *seat != caster).collect())
        }
        DrawOfferSeats::TargetOpponent => Ok(host
            .bindings_legal_player_target(state, catalog, entry, 0, TargetRequirement::OpponentPlayer)?
            .into_iter()
            .collect()),
    }
}

fn answers(
    host: &dyn EffectsLibraryHost,
    state: &State,
    entry: &StackEntry,
) -> Result<Vec<(SeatId, bool)>, Error> {
    let parent = parent(host, entry)?;
    Ok(host
        .events_after(state, parent)
        .iter()
        .filter_map(|row| match row.kind {
            EventKind::Scheduler(SchedulerEvent::DrawOfferAnswered {
                stack,
                seat,
                accepted,
            }) if stack == entry.id && row.cause == Some(parent) => Some((seat, accepted)),
            _ => None,
        })
        .collect())
}

fn progress(
    host: &dyn EffectsLibraryHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    offer: &DrawOffer,
) -> Result<(Option<SeatId>, Vec<SeatId>), Error> {
    let order = seats(host, state, catalog, entry, offer)?;
    let answers = answers(host, state, entry)?;
    if answers.len() > order.len()
        || !answers
            .iter()
            .map(|row| row.0)
            .eq(order.iter().copied().take(answers.len()))
    {
        return Err(invalid_state(
            "seat offer answers changed the APNAP order",
        ));
    }
    let selected = answers
        .iter()
        .filter_map(|(seat, accepted)| (*accepted).then_some(*seat))
        .collect();
    Ok((order.get(answers.len()).copied(), selected))
}

fn options() -> ChoiceSlot {
    ChoiceSlot {
        id: SLOT.into(),
        min: 1,
        max: 1,
        options: ["accept", "decline"]
            .into_iter()
            .map(|id| ChoiceValue::Option { id: id.into() })
            .collect(),
    }
}

pub fn slot(
    host: &dyn EffectsLibraryHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    seat: SeatId,
) -> Result<ChoiceSlot, Error> {
    let offer = authored(host, catalog, entry)?;
    let (next, _) = progress(host, state, catalog, entry, offer)?;
    let cause = parent(host, entry)?;
    if next != Some(seat)
        || host.events_after(state, cause).iter().any(|row| {
            row.cause == Some(cause)
                && matches!(
                    row.kind,
                    EventKind::Scheduler(SchedulerEvent::DrawOfferStage { stack, .. })
                        if stack == entry.id
                )
        })
    {
        return Err(invalid_state("seat offer changed its active chooser"));
    }
    Ok(options())
}

pub fn resume(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    seat: SeatId,
    actor: SeatId,
    selection: &Selection,
) -> Result<EffectProgress, Error> {
    slot(host, state, catalog, entry, seat)?;
    if seat != actor {
        return Err(invalid_state(
            "seat offer reply belongs to another player",
        ));
    }
    let selected = match selection.choices.as_slice() {
        [reply] if reply.slot == SLOT => reply.values.as_slice(),
        _ => &[],
    };
    let accepted = match selected {
        [ChoiceValue::Option { id }] if id == "accept" => true,
        [ChoiceValue::Option { id }] if id == "decline" => false,
        _ => {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Choose accept or decline",
            ));
        }
    };
    let cause = parent(host, entry)?;
    host.emit_caused(
        state,
        cause,
        EventKind::Scheduler(SchedulerEvent::DrawOfferAnswered {
            stack: entry.id,
            seat,
            accepted,
        }),
    )
    .map_err(|error| effect_error(entry, error))?;
    let offer = authored(host, catalog, entry)?;
    advance(host, state, catalog, entry, offer)
}

fn record_stage(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    entry: &StackEntry,
    stage: u8,
) -> Result<(), Error> {
    let cause = parent(host, entry)?;
    host.emit_caused(
        state,
        cause,
        EventKind::Scheduler(SchedulerEvent::DrawOfferStage {
            stack: entry.id,
            stage,
        }),
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(())
}

pub fn draw_stage(
    host: &dyn EffectsLibraryHost,
    state: &State,
    entry: &StackEntry,
) -> Result<(EventId, u8), Error> {
    let cause = parent(host, entry)?;
    let mut prior = None;
    for row in host.events_after(state, cause) {
        if let EventKind::Scheduler(SchedulerEvent::DrawOfferStage { stack, stage }) = row.kind
            && stack == entry.id
            && row.cause == Some(cause)
        {
            if prior.map_or(Some(0), |(_, previous): (EventId, u8)| {
                previous.checked_add(1)
            }) != Some(stage)
            {
                return Err(invalid_state("seat offer changed its draw stage order"));
            }
            prior = Some((row.id, stage));
        } else if prior.is_some()
            && row.cause == Some(cause)
            && matches!(
                row.kind,
                EventKind::Scheduler(SchedulerEvent::DrawOfferAnswered { stack, .. })
                    if stack == entry.id
            )
        {
            return Err(invalid_state(
                "seat offer recorded an answer after draws began",
            ));
        }
    }
    prior.ok_or_else(|| invalid_state("seat offer lacks its committed draw stage"))
}

pub fn advance(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    offer: &DrawOffer,
) -> Result<EffectProgress, Error> {
    let (next, selected) = progress(host, state, catalog, entry, offer)?;
    if let Some(seat) = next {
        return Ok(pending_effect(
            entry,
            PendingInstruction::SeatDrawOffer { seat },
        ));
    }
    if selected.is_empty() {
        return Ok(completed(false));
    }
    if let DrawOfferResult::MatchedTokens { token, paid_x } = &offer.result {
        let amount = if *paid_x {
            host.bindings_paid_announced_x(state, catalog, entry)?
        } else {
            1
        };
        let repetitions = selected.len();
        let assigned = selected
            .into_iter()
            .map(|seat| (seat, amount))
            .collect::<Vec<_>>();
        let mut applied =
            host.tokens_create_one_definition_batch(state, catalog, entry, token, &assigned)?;
        if *paid_x {
            for _ in 0..repetitions {
                applied |= host.tokens_create_one_definition_batch(
                    state,
                    catalog,
                    entry,
                    token,
                    &[(entry.object.controller, amount)],
                )?;
            }
        } else {
            let count = u32::try_from(repetitions)
                .map_err(|_| invalid_state("token offer seat count overflow"))?;
            applied |= host.tokens_create_one_definition_batch(
                state,
                catalog,
                entry,
                token,
                &[(entry.object.controller, count)],
            )?;
        }
        return Ok(completed(applied));
    }
    record_stage(host, state, entry, 0)?;
    let plan = draw_plan(host, state, catalog, entry, offer)?;
    draws::start_many(host, state, catalog, entry, plan)
}

pub fn draw_plan(
    host: &dyn EffectsLibraryHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    offer: &DrawOffer,
) -> Result<Vec<(SeatId, u32)>, Error> {
    let (_, stage) = draw_stage(host, state, entry)?;
    let (next, selected) = progress(host, state, catalog, entry, offer)?;
    if next.is_some()
        || selected.is_empty()
        || matches!(offer.result, DrawOfferResult::MatchedTokens { .. })
    {
        return Err(invalid_state(
            "seat draws started before their exact optional choices completed",
        ));
    }
    if stage == 0 {
        return Ok(selected.into_iter().map(|seat| (seat, 1)).collect());
    }
    if matches!(offer.result, DrawOfferResult::MatchedDrawAndTokens { .. })
        && usize::from(stage) <= selected.len()
    {
        return Ok(vec![(entry.object.controller, 1)]);
    }
    Err(invalid_state(
        "nonmatching seat offer received a second draw stage",
    ))
}

pub fn finish(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    offer: &DrawOffer,
) -> Result<EffectProgress, Error> {
    let plan = draw_plan(host, state, catalog, entry, offer)?;
    let (anchor, stage) = draw_stage(host, state, entry)?;
    if state.result().is_some() {
        return Ok(completed(true));
    }
    match &offer.result {
        DrawOfferResult::Draw => {}
        DrawOfferResult::DrawThenGainLife => {
            let drew: std::collections::BTreeSet<_> = host
                .events_after(state, anchor)
                .iter()
                .filter_map(|row| match row.kind {
                    EventKind::CardDrawn { seat, .. }
                        if row
                            .cause
                            .and_then(|movement| host.event_at(state, movement))
                            .is_some_and(|movement| movement.cause == Some(anchor)) =>
                    {
                        Some(seat)
                    }
                    _ => None,
                })
                .collect();
            let recipients = plan
                .into_iter()
                .map(|(seat, _)| seat)
                .filter(|seat| {
                    drew.contains(seat) && state.player(*seat).is_ok_and(|player| player.in_game)
                })
                .collect::<Vec<_>>();
            let source = host.bindings_source_facts(state, catalog, entry)?;
            host.apply_simultaneous_life_gains(state, catalog, &recipients, 1, source, Some(anchor))
                .map_err(|error| effect_error(entry, error))?;
        }
        DrawOfferResult::MatchedDrawAndTokens { token } => {
            host.tokens_create_one_definition_batch(state, catalog, entry, token, &plan)?;
            let (_, accepted) = progress(host, state, catalog, entry, offer)?;
            if usize::from(stage) < accepted.len() {
                let next = stage
                    .checked_add(1)
                    .ok_or_else(|| invalid_state("draw stage overflow"))?;
                record_stage(host, state, entry, next)?;
                let matched = draw_plan(host, state, catalog, entry, offer)?;
                return draws::start_many(host, state, catalog, entry, matched);
            }
        }
        DrawOfferResult::MatchedTokens { .. } => {
            return Err(invalid_state("token-only offer entered a draw finish"));
        }
    }
    Ok(completed(true))
}
