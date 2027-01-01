//! Snapshot one chosen public count before a draw can suspend, and finish its optional life result.

use crate::game::artifacts::{CardType, Catalog, TargetRequirement};
use crate::game::artifacts::instruction::PublicDrawCount;
use crate::game::effects::{EffectProgress, bindings, completed, effect_error, invalid_state};
use crate::game::{events, layers, scheduler::{SchedulerEvent, StackEntry}};
use crate::game::state::{SeatId, State, Zone};
use crate::game::wire::Error;

fn seat_bindings(catalog: &Catalog, entry: &StackEntry, quantity: PublicDrawCount)
    -> Result<(SeatId, SeatId), Error>
{
    let actor = entry.object.controller;
    if !quantity.uses_player_target() {
        return Ok((actor, actor));
    }
    let target = bindings::declared_player_target(catalog, entry, 0, TargetRequirement::Player)?;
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

pub(in crate::game::effects) fn execute(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, quantity: PublicDrawCount,
) -> Result<EffectProgress, Error> {
    if quantity.uses_player_target()
        && bindings::legal_player_target(state, catalog, entry, 0, TargetRequirement::Player)?.is_none()
    {
        return Ok(completed(false));
    }
    let (seat, target) = seat_bindings(catalog, entry, quantity)?;
    let count = match quantity {
        PublicDrawCount::TargetBasicLandTypes =>
            layers::count_controlled_distinct_basic_land_types(state, catalog, target)?
                .and_then(|value| u32::try_from(value).ok())
                .ok_or_else(|| invalid_state("draw domain lacks its target's basic land types"))?,
        PublicDrawCount::TargetGraveyardCreaturesThenControllerLifeLoss => {
            let read = layers::CharacteristicRead::new(state, catalog);
            let mut count = 0u32;
            for &id in state.objects_in(target, Zone::Graveyard) {
                let card = state.card(id).ok_or_else(|| invalid_state("stale graveyard card"))?;
                if read.current(card.reference())?.is_some_and(|facts| facts.has_type(CardType::Creature)) {
                    count = count.checked_add(1).ok_or_else(|| invalid_state("graveyard count overflow"))?;
                }
            }
            count
        }
        PublicDrawCount::ControllerArtifactsThenTargetLifeLoss =>
            u32::try_from(layers::count_controlled_type(state, catalog, entry.object.controller, CardType::Artifact)?)
                .map_err(|_| invalid_state("artifact count exceeds u32"))?,
        PublicDrawCount::TargetHalfLibraryThenHalfLife =>
            bounded_count(state.objects_in(target, Zone::Library).len().div_ceil(2))?,
        PublicDrawCount::DepartingCreatureToken => {
            let events::TriggerContext::SubscribedZone { subject, event } = entry.trigger_context
            else { return Err(invalid_state("token result lacks a departure occurrence")); };
            if !entry.trigger_occurrence.is_some_and(|occurrence| occurrence.cause == event) {
                return Err(invalid_state("token result changed its departure"));
            }
            let attacking = events::departure(state, subject)
                .filter(|receipt| receipt.event == event && receipt.before.origin == Zone::Battlefield
                    && receipt.destination != Zone::Battlefield && receipt.before.controller == seat
                    && receipt.before.physical.is_none()
                    && receipt.effective().is_some_and(|before| before.has_type(CardType::Creature)))
                .and_then(|receipt| receipt.attacking_before())
                .ok_or_else(|| invalid_state("token result lacks its sealed attacking state"))?;
            u32::from(attacking)
        }
        PublicDrawCount::ControllerToughnessThresholds => 1,
        PublicDrawCount::OpponentsWithAtMostOneCard =>
            bounded_count(state.live_seats().filter(|opponent| *opponent != seat
                && state.objects_in(*opponent, Zone::Hand).len() <= 1).count())?,
    };
    let cause = plan_parent(entry)
        .ok_or_else(|| invalid_state("public draw lacks its resolving receipt"))?;
    if events::events_after(state, cause).iter().any(|row| matches!(row.kind,
        events::EventKind::Scheduler(SchedulerEvent::PublicDrawCountSealed { stack, .. })
        if stack == entry.id))
    {
        return Err(invalid_state("public draw count was already bound"));
    }
    events::emit_caused(state, cause, events::EventKind::Scheduler(SchedulerEvent::PublicDrawCountSealed {
        stack: entry.id, seat, count,
    })).map_err(|error| effect_error(entry, error))?;
    if count == 0 {
        finish(state, catalog, entry, quantity)
    } else {
        super::start(state, catalog, entry, seat, count)
    }
}

fn plan_parent(entry: &StackEntry) -> Option<events::EventId> {
    entry.public_announcement.or_else(|| crate::game::effects::cause(entry))
}

fn receipt(state: &State, entry: &StackEntry) -> Option<(events::EventId, SeatId, u32)> {
    let cause = plan_parent(entry)?;
    let mut records = events::events_after(state, cause).iter().filter_map(|row| match row.kind {
        events::EventKind::Scheduler(SchedulerEvent::PublicDrawCountSealed { stack, seat, count })
            if row.cause == Some(cause) && stack == entry.id => Some((row.id, seat, count)),
        _ => None,
    });
    let first = records.next()?;
    records.next().is_none().then_some(first)
}

pub(super) fn draw_anchor(state: &State, entry: &StackEntry) -> Option<events::EventId> {
    receipt(state, entry).map(|(event, _, _)| event)
}

pub(super) fn read(
    state: &State, catalog: &Catalog, entry: &StackEntry, quantity: PublicDrawCount,
) -> Result<(SeatId, u32), Error> {
    let (drawer, _) = seat_bindings(catalog, entry, quantity)?;
    let (_, seat, count) = receipt(state, entry).filter(|(_, seat, _)| *seat == drawer)
        .ok_or_else(|| invalid_state("held public draw lacks one checked count"))?;
    Ok((seat, count))
}

pub(super) fn finish(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, quantity: PublicDrawCount,
) -> Result<EffectProgress, Error> {
    let (seat, count) = read(state, catalog, entry, quantity)?;
    if quantity == PublicDrawCount::ControllerToughnessThresholds {
        return toughness_followups(state, catalog, entry, seat);
    }
    if quantity == PublicDrawCount::DepartingCreatureToken && count == 0 {
        let losses = state.live_seats().filter(|opponent| *opponent != seat)
            .map(|opponent| (opponent, 1)).collect::<Vec<_>>();
        let source = crate::game::effects::bindings::source_facts(state, catalog, entry)?;
        let applied = events::lose_life_batch(state, catalog, &losses, source, crate::game::effects::cause(entry))
            .map_err(|error| effect_error(entry, error))?;
        return Ok(completed(!applied.is_empty()));
    }
    if matches!(quantity, PublicDrawCount::ControllerArtifactsThenTargetLifeLoss
        | PublicDrawCount::TargetHalfLibraryThenHalfLife)
        && bindings::legal_player_target(state, catalog, entry, 0, TargetRequirement::Player)?.is_none()
    {
        return Ok(completed(count > 0));
    }
    let loss = match quantity {
        PublicDrawCount::TargetBasicLandTypes | PublicDrawCount::OpponentsWithAtMostOneCard
        | PublicDrawCount::DepartingCreatureToken | PublicDrawCount::ControllerToughnessThresholds => 0,
        PublicDrawCount::TargetGraveyardCreaturesThenControllerLifeLoss
        | PublicDrawCount::ControllerArtifactsThenTargetLifeLoss => count,
        PublicDrawCount::TargetHalfLibraryThenHalfLife => {
            let life = state.player(seat).map_err(|error| effect_error(entry, error))?.life;
            u32::try_from(life.max(0)).map_err(|_| invalid_state("life loss exceeds u32"))?.div_ceil(2)
        }
    };
    if loss > 0 && state.result().is_none() && state.player(seat).is_ok_and(|player| player.in_game) {
        let source = crate::game::effects::bindings::source_facts(state, catalog, entry)?;
        events::lose_life(state, catalog, seat, loss, source, crate::game::effects::cause(entry))
            .map_err(|error| effect_error(entry, error))?;
    }
    Ok(completed(count != 0 || loss != 0))
}

fn toughness_followups(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, seat: SeatId,
) -> Result<EffectProgress, Error> {
    use crate::game::artifacts::{ControllerRelation, ObjectPredicate};
    use crate::game::artifacts::quantity::{EffectiveStat, PowerAggregateReduction, PublicCondition};
    let scope = layers::MatchContext { controller: seat, source: entry.object.source };
    let threshold = |minimum| PublicCondition::PublicPowerAggregateAtLeast {
        characteristic:EffectiveStat::Toughness, reduction:PowerAggregateReduction::Sum, minimum,
    };
    if state.result().is_some() {
        return Ok(completed(true));
    }
    if layers::public_condition_holds(state, catalog, &threshold(20), scope, None)? {
        let creatures = layers::select_battlefield(state, catalog, &ObjectPredicate {
            zones:vec![Zone::Battlefield], controller:ControllerRelation::ContextController,
            types_all:vec![CardType::Creature], ..Default::default()
        }, scope)?;
        events::commit_public_tap_state_snapshot(state, catalog, &creatures, false)
            .map_err(|error| effect_error(entry, error))?;
    }
    if layers::public_condition_holds(state, catalog, &threshold(40), scope, None)? {
        let losses = state.players().iter().filter(|player| player.id != seat && player.in_game)
            .map(|player| (player.id, (player.life.max(0) as u32).div_ceil(2))).collect::<Vec<_>>();
        let source = crate::game::effects::bindings::source_facts(state, catalog, entry)?;
        events::lose_life_batch(state, catalog, &losses, source, crate::game::effects::cause(entry))
            .map_err(|error| effect_error(entry, error))?;
    }
    Ok(completed(true))
}
