//! Snapshot one chosen public count before a draw can suspend, and finish its optional life result.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use np_card_program::artifacts::instruction::PublicDrawCount;
use np_card_program::artifacts::{CardType, TargetRequirement};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::occurrences::TriggerContext;
use np_rules_state_data::events::{EventId, EventKind};
use np_rules_state_data::scheduler::{SchedulerEvent, StackEntry};
use np_rules_state_data::state::{SeatId, State, Zone};
use np_rules_state_data::wire::Error;

use crate::compat::{completed, effect_error, invalid_state};
use crate::host::{EffectProgress, EffectsLibraryHost, MatchContext};

fn seat_bindings(
    host: &dyn EffectsLibraryHost,
    catalog: &Catalog,
    entry: &StackEntry,
    quantity: PublicDrawCount,
) -> Result<(SeatId, SeatId), Error> {
    let actor = entry.object.controller;
    if !quantity.uses_player_target() {
        return Ok((actor, actor));
    }
    let target =
        host.bindings_declared_player_target(catalog, entry, 0, TargetRequirement::Player)?;
    let drawer = if quantity == PublicDrawCount::TargetGraveyardCreaturesThenControllerLifeLoss {
        actor
    } else {
        target
    };
    Ok((drawer, target))
}

fn bounded_count(value: usize) -> Result<u32, Error> {
    u32::try_from(value).map_err(|_| invalid_state("public draw count exceeds u32"))
}

pub fn execute(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    quantity: PublicDrawCount,
) -> Result<EffectProgress, Error> {
    if quantity.uses_player_target()
        && host
            .bindings_legal_player_target(state, catalog, entry, 0, TargetRequirement::Player)?
            .is_none()
    {
        return Ok(completed(false));
    }
    let (seat, target) = seat_bindings(host, catalog, entry, quantity)?;
    let count = match quantity {
        PublicDrawCount::TargetBasicLandTypes => host
            .count_controlled_distinct_basic_land_types(state, catalog, target)?
            .and_then(|value| u32::try_from(value).ok())
            .ok_or_else(|| invalid_state("draw domain lacks its target's basic land types"))?,
        PublicDrawCount::TargetGraveyardCreaturesThenControllerLifeLoss => {
            let mut count = 0u32;
            for &id in state.objects_in(target, Zone::Graveyard) {
                let card = state
                    .card(id)
                    .ok_or_else(|| invalid_state("stale graveyard card"))?;
                if host
                    .current_characteristics(state, catalog, card.reference())?
                    .is_some_and(|facts| facts.has_type(CardType::Creature))
                {
                    count = count
                        .checked_add(1)
                        .ok_or_else(|| invalid_state("graveyard count overflow"))?;
                }
            }
            count
        }
        PublicDrawCount::ControllerArtifactsThenTargetLifeLoss => u32::try_from(
            host.count_controlled_type(state, catalog, entry.object.controller, CardType::Artifact)?,
        )
        .map_err(|_| invalid_state("artifact count exceeds u32"))?,
        PublicDrawCount::TargetHalfLibraryThenHalfLife => {
            bounded_count(state.objects_in(target, Zone::Library).len().div_ceil(2))?
        }
        PublicDrawCount::DepartingCreatureToken => {
            let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
                return Err(invalid_state("token result lacks a departure occurrence"));
            };
            if !entry
                .trigger_occurrence
                .is_some_and(|occurrence| occurrence.cause == event)
            {
                return Err(invalid_state("token result changed its departure"));
            }
            let attacking = host
                .departure(state, subject)
                .filter(|receipt| {
                    receipt.event == event
                        && receipt.before.origin == Zone::Battlefield
                        && receipt.destination != Zone::Battlefield
                        && receipt.before.controller == seat
                        && receipt.before.physical.is_none()
                        && receipt
                            .effective()
                            .is_some_and(|before| before.has_type(CardType::Creature))
                })
                .and_then(|receipt| receipt.attacking_before())
                .ok_or_else(|| invalid_state("token result lacks its sealed attacking state"))?;
            u32::from(attacking)
        }
        PublicDrawCount::ControllerToughnessThresholds => 1,
        PublicDrawCount::OpponentsWithAtMostOneCard => bounded_count(
            state
                .live_seats()
                .filter(|opponent| {
                    *opponent != seat && state.objects_in(*opponent, Zone::Hand).len() <= 1
                })
                .count(),
        )?,
    };
    let cause = plan_parent(host, entry)
        .ok_or_else(|| invalid_state("public draw lacks its resolving receipt"))?;
    if host.events_after(state, cause).iter().any(|row| {
        matches!(
            row.kind,
            EventKind::Scheduler(SchedulerEvent::PublicDrawCountSealed { stack, .. })
                if stack == entry.id
        )
    }) {
        return Err(invalid_state("public draw count was already bound"));
    }
    host.emit_caused(
        state,
        cause,
        EventKind::Scheduler(SchedulerEvent::PublicDrawCountSealed {
            stack: entry.id,
            seat,
            count,
        }),
    )
    .map_err(|error| effect_error(entry, error))?;
    if count == 0 {
        finish(host, state, catalog, entry, quantity)
    } else {
        super::start(host, state, catalog, entry, seat, count)
    }
}

fn plan_parent(host: &dyn EffectsLibraryHost, entry: &StackEntry) -> Option<EventId> {
    entry.public_announcement.or_else(|| host.effect_cause(entry))
}

fn receipt(
    host: &dyn EffectsLibraryHost,
    state: &State,
    entry: &StackEntry,
) -> Option<(EventId, SeatId, u32)> {
    let cause = plan_parent(host, entry)?;
    let mut records = host
        .events_after(state, cause)
        .iter()
        .filter_map(|row| match row.kind {
            EventKind::Scheduler(SchedulerEvent::PublicDrawCountSealed { stack, seat, count })
                if row.cause == Some(cause) && stack == entry.id =>
            {
                Some((row.id, seat, count))
            }
            _ => None,
        });
    let first = records.next()?;
    records.next().is_none().then_some(first)
}

pub fn draw_anchor(
    host: &dyn EffectsLibraryHost,
    state: &State,
    entry: &StackEntry,
) -> Option<EventId> {
    receipt(host, state, entry).map(|(event, _, _)| event)
}

pub fn read(
    host: &dyn EffectsLibraryHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    quantity: PublicDrawCount,
) -> Result<(SeatId, u32), Error> {
    let (drawer, _) = seat_bindings(host, catalog, entry, quantity)?;
    let (_, seat, count) = receipt(host, state, entry)
        .filter(|(_, seat, _)| *seat == drawer)
        .ok_or_else(|| invalid_state("held public draw lacks one checked count"))?;
    Ok((seat, count))
}

pub fn finish(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    quantity: PublicDrawCount,
) -> Result<EffectProgress, Error> {
    let (seat, count) = read(host, state, catalog, entry, quantity)?;
    if quantity == PublicDrawCount::ControllerToughnessThresholds {
        return toughness_followups(host, state, catalog, entry, seat);
    }
    if quantity == PublicDrawCount::DepartingCreatureToken && count == 0 {
        let losses = state
            .live_seats()
            .filter(|opponent| *opponent != seat)
            .map(|opponent| (opponent, 1))
            .collect::<Vec<_>>();
        let source = host.bindings_source_facts(state, catalog, entry)?;
        let applied = host
            .lose_life_batch(state, catalog, &losses, source, host.effect_cause(entry))
            .map_err(|error| effect_error(entry, error))?;
        return Ok(completed(!applied.is_empty()));
    }
    if matches!(
        quantity,
        PublicDrawCount::ControllerArtifactsThenTargetLifeLoss
            | PublicDrawCount::TargetHalfLibraryThenHalfLife
    ) && host
        .bindings_legal_player_target(state, catalog, entry, 0, TargetRequirement::Player)?
        .is_none()
    {
        return Ok(completed(count > 0));
    }
    let loss = match quantity {
        PublicDrawCount::TargetBasicLandTypes
        | PublicDrawCount::OpponentsWithAtMostOneCard
        | PublicDrawCount::DepartingCreatureToken
        | PublicDrawCount::ControllerToughnessThresholds => 0,
        PublicDrawCount::TargetGraveyardCreaturesThenControllerLifeLoss
        | PublicDrawCount::ControllerArtifactsThenTargetLifeLoss => count,
        PublicDrawCount::TargetHalfLibraryThenHalfLife => {
            let life = state
                .player(seat)
                .map_err(|error| effect_error(entry, error))?
                .life;
            u32::try_from(life.max(0))
                .map_err(|_| invalid_state("life loss exceeds u32"))?
                .div_ceil(2)
        }
    };
    if loss > 0 && state.result().is_none() && state.player(seat).is_ok_and(|player| player.in_game) {
        let source = host.bindings_source_facts(state, catalog, entry)?;
        host.lose_life(state, catalog, seat, loss, source, host.effect_cause(entry))
            .map_err(|error| effect_error(entry, error))?;
    }
    Ok(completed(count != 0 || loss != 0))
}

fn toughness_followups(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    seat: SeatId,
) -> Result<EffectProgress, Error> {
    use np_card_program::artifacts::quantity::{
        EffectiveStat, PowerAggregateReduction, PublicCondition,
    };
    use np_card_program::artifacts::{ControllerRelation, ObjectPredicate};
    let scope = MatchContext {
        controller: seat,
        source: entry.object.source,
    };
    let threshold = |minimum| PublicCondition::PublicPowerAggregateAtLeast {
        characteristic: EffectiveStat::Toughness,
        reduction: PowerAggregateReduction::Sum,
        minimum,
    };
    if state.result().is_some() {
        return Ok(completed(true));
    }
    if host.public_condition_holds(state, catalog, &threshold(20), scope, None)? {
        let creatures = host.select_battlefield(
            state,
            catalog,
            &ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                ..Default::default()
            },
            scope,
        )?;
        host.commit_public_tap_state_snapshot(state, catalog, &creatures, false)
            .map_err(|error| effect_error(entry, error))?;
    }
    if host.public_condition_holds(state, catalog, &threshold(40), scope, None)? {
        let losses = state
            .players()
            .iter()
            .filter(|player| player.id != seat && player.in_game)
            .map(|player| (player.id, (player.life.max(0) as u32).div_ceil(2)))
            .collect::<Vec<_>>();
        let source = host.bindings_source_facts(state, catalog, entry)?;
        host.lose_life_batch(state, catalog, &losses, source, host.effect_cause(entry))
            .map_err(|error| effect_error(entry, error))?;
    }
    Ok(completed(true))
}
