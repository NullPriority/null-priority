//! Evaluate typed quantities at the current instruction, with authenticated fallbacks.

use std::collections::BTreeSet;

use super::{effect_error, invalid_state};
use crate::game::artifacts::quantity::{
    AmountExpr, BoundAmountRef, EffectiveStat, MAX_AMOUNT_EXPR_DEPTH, ObjectRead, QueryDomain,
    QueryQuantity, QueryReduction, TurnMetric, ZoneScope,
};
use crate::game::artifacts::{CardType, Catalog, ObjectPredicate};
use crate::game::combat::CombatEvent;
use crate::game::events::{self, Event, EventKind, PaidDepartureKind, QuantityDemand};
use crate::game::layers::{self, CharacteristicRead, ExtendedReduction, ReadStage};
use crate::game::scheduler::{SchedulerEvent, StackEntry};
use crate::game::state::{SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode};

/// Resolution-time snapshot receipt for a typed public quantity read.
/// Preserves the signed raw value alongside the CR 107.1b clamped magnitude.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) struct QuantitySnapshot {
    pub(super) raw: i32,
    pub(super) magnitude: u32,
    pub(super) from_departure: bool,
    pub(super) stage: ReadStage,
}

fn active_controller_seat(state: &State, controller: SeatId) -> Result<Option<SeatId>, Error> {
    let player = state
        .player(controller)
        .map_err(|_| invalid_state("quantity requires a known controller"))?;
    Ok(player.in_game.then_some(player.id))
}

fn is_in_game(state: &State, seat: SeatId) -> bool {
    state.player(seat).is_ok_and(|player| player.in_game)
}

fn scope_matches(controller: SeatId, scope: ZoneScope, seat: SeatId) -> bool {
    match scope {
        ZoneScope::Controller => seat == controller,
        ZoneScope::Opponent => seat != controller,
        ZoneScope::AllPlayers => true,
    }
}

fn scoped_seats(state: &State, controller: SeatId, scope: ZoneScope) -> Result<Option<Vec<SeatId>>, Error> {
    match scope {
        ZoneScope::Controller => Ok(active_controller_seat(state, controller)?.map(|seat| vec![seat])),
        ZoneScope::Opponent => {
            let Some(active) = active_controller_seat(state, controller)? else {
                return Ok(None);
            };
            Ok(Some(
                state
                    .players()
                    .iter()
                    .filter(|player| player.in_game && player.id != active)
                    .map(|player| player.id)
                    .collect(),
            ))
        }
        ZoneScope::AllPlayers => Ok(Some(
            state
                .players()
                .iter()
                .filter(|player| player.in_game)
                .map(|player| player.id)
                .collect(),
        )),
    }
}

fn read_basic_land_types_wide(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    scope: ZoneScope,
) -> Result<Option<i32>, Error> {
    let Some(active) = active_controller_seat(state, controller)? else {
        return Ok(None);
    };
    let mut found = [false; 5];
    let frame = CharacteristicRead::new(state, catalog);
    for card in state.battlefield().filter(|card| !card.phased_out) {
        if !is_in_game(state, card.controller) || !scope_matches(active, scope, card.controller) {
            continue;
        }
        let Some(facts) = frame.current(card.reference())? else {
            continue;
        };
        if !facts.has_type(CardType::Land) {
            continue;
        }
        for (slot, land_type) in found.iter_mut().zip(layers::BASIC_LAND_TYPES.iter()) {
            if !*slot
                && facts
                    .subtypes
                    .iter()
                    .any(|subtype| subtype.eq_ignore_ascii_case(land_type))
            {
                *slot = true;
            }
        }
        if found.iter().all(|present| *present) {
            break;
        }
    }
    Ok(Some(
        found.into_iter().filter(|present| *present).count() as i32
    ))
}

fn read_zone_reduction(
    state: &State,
    catalog: &Catalog,
    quantity: &QueryQuantity,
    context: layers::MatchContext,
    stage: ReadStage,
    scope: ZoneScope,
) -> Result<Option<i32>, Error> {
    let zone = quantity
        .domain
        .expected_zone()
        .ok_or_else(|| invalid_state("zone domain lacks expected zone"))?;
    let Some(seats) = scoped_seats(state, context.controller, scope)? else {
        return Ok(None);
    };
    let mut card_ids = Vec::new();
    for seat in seats {
        card_ids.extend_from_slice(state.objects_in(seat, zone));
    }
    let frame = CharacteristicRead::new(state, catalog);
    let members = card_ids.into_iter().map(|id| {
        let Some(card) = state.card(id) else {
            return Ok(None);
        };
        if zone == Zone::Battlefield && card.phased_out {
            return Ok(None);
        }
        Ok(Some(card))
    });
    let raw = layers::reduce_extended(
        &frame,
        &quantity.predicate,
        ExtendedReduction::from(quantity.reduction),
        context,
        stage,
        members,
    )?;
    i32::try_from(raw)
        .map(Some)
        .map_err(|_| invalid_state("zone quantity exceeds signed i32 range"))
}

fn current_turn_events(state: &State) -> Result<Vec<&Event>, Error> {
    let current_turn = state.turn_sequence();
    let journal = events::journal(state);
    if events::has_event_time(state) {
        let mut rows = Vec::new();
        for row in journal {
            let stamp = events::event_time(state, row.id)
                .ok_or_else(|| invalid_state("event time index lacks a retained journal row"))?;
            if stamp.turn_sequence == current_turn {
                rows.push(row);
            }
        }
        return Ok(rows);
    }
    let mut seen_turn = (current_turn == 0).then_some(0);
    let mut found_current = current_turn == 0;
    let mut rows = Vec::new();
    for row in journal {
        if let EventKind::Scheduler(SchedulerEvent::TurnBegan { number, .. }) = row.kind {
            seen_turn = Some(number);
            if number == current_turn {
                found_current = true;
            }
            continue;
        }
        if seen_turn == Some(current_turn) {
            rows.push(row);
        }
    }
    if !found_current {
        return Err(invalid_state(
            "turn history lacks its current turn boundary",
        ));
    }
    Ok(rows)
}

fn read_turn_history(
    state: &State,
    controller: SeatId,
    metric: TurnMetric,
) -> Result<Option<i32>, Error> {
    let Some(active) = active_controller_seat(state, controller)? else {
        return Ok(None);
    };
    let turn_rows = current_turn_events(state)?;
    let value: i64 = match metric {
        TurnMetric::OpponentsAttacked => {
            let mut attacked = BTreeSet::new();
            for row in turn_rows {
                if let EventKind::Combat(CombatEvent::AttackersDeclared {
                    player, attackers, ..
                }) = &row.kind
                    && *player == active
                {
                    for assignment in attackers {
                        if assignment.permanent.is_none() && assignment.defender != active {
                            attacked.insert(assignment.defender);
                        }
                    }
                }
            }
            i64::try_from(attacked.len())
                .map_err(|_| invalid_state("attacked opponents count overflow"))?
        }
        TurnMetric::SpellsCast { scope } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::SpellCast { seat, .. } = &row.kind
                    && scope_matches(active, scope, *seat)
                {
                    count = count
                        .checked_add(1)
                        .ok_or_else(|| invalid_state("spells cast count overflow"))?;
                }
            }
            count
        }
        TurnMetric::LifeGained { scope } => {
            let mut total = 0i64;
            for row in turn_rows {
                let gained = match &row.kind {
                    EventKind::LifeGained { seat, amount, .. }
                        if scope_matches(active, scope, *seat) =>
                    {
                        i64::from(*amount)
                    }
                    EventKind::LifeChanged { seat, delta }
                        if *delta > 0 && scope_matches(active, scope, *seat) =>
                    {
                        i64::from(*delta)
                    }
                    _ => continue,
                };
                total = total
                    .checked_add(gained)
                    .ok_or_else(|| invalid_state("life gained total overflow"))?;
            }
            total
        }
        TurnMetric::LifeLost { scope } => {
            let mut total = 0i64;
            for row in turn_rows {
                let lost = match &row.kind {
                    EventKind::LifeLost { seat, amount, .. }
                    | EventKind::EntryLifePaid { seat, amount }
                    | EventKind::ActivationLifePaid { seat, amount, .. }
                        if scope_matches(active, scope, *seat) =>
                    {
                        i64::from(*amount)
                    }
                    EventKind::LifeChanged { seat, delta }
                        if *delta < 0 && scope_matches(active, scope, *seat) =>
                    {
                        i64::from(*delta)
                            .checked_neg()
                            .ok_or_else(|| invalid_state("life lost delta overflow"))?
                    }
                    _ => continue,
                };
                total = total
                    .checked_add(lost)
                    .ok_or_else(|| invalid_state("life lost total overflow"))?;
            }
            total
        }
    };
    i32::try_from(value)
        .map(Some)
        .map_err(|_| invalid_state("turn history quantity exceeds signed i32 range"))
}

fn read_query_raw(
    state: &State,
    catalog: &Catalog,
    quantity: &QueryQuantity,
    context: layers::MatchContext,
    stage: ReadStage,
) -> Result<Option<i32>, Error> {
    match quantity.domain {
        QueryDomain::BasicLandTypes {
            scope: scope @ (ZoneScope::Opponent | ZoneScope::AllPlayers),
        } => read_basic_land_types_wide(state, catalog, context.controller, scope),
        QueryDomain::Graveyard {
            scope: ZoneScope::Controller,
        } if quantity.reduction == QueryReduction::DistinctTypes
            && quantity.predicate
                == ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                } =>
        {
            layers::read_quantity(state, catalog, quantity, context, stage)
        }
        QueryDomain::Graveyard { scope }
        | QueryDomain::Exile { scope }
        | QueryDomain::Library { scope }
        | QueryDomain::Hand { scope }
            if quantity.reduction != QueryReduction::Count =>
        {
            read_zone_reduction(state, catalog, quantity, context, stage, scope)
        }
        QueryDomain::TurnHistory(metric) => read_turn_history(state, context.controller, metric),
        QueryDomain::Battlefield
        | QueryDomain::AttachedToSource
        | QueryDomain::ControllerHandCount
        | QueryDomain::ControllerDevotion(_)
        | QueryDomain::ControllerDevotionColors(_)
        | QueryDomain::BasicLandTypes {
            scope: ZoneScope::Controller,
        }
        | QueryDomain::Graveyard { .. }
        | QueryDomain::Exile { .. }
        | QueryDomain::Library { .. }
        | QueryDomain::Hand { .. } => {
            layers::read_quantity(state, catalog, quantity, context, stage)
        }
    }
}

pub(super) fn snapshot_public_query(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    quantity: &QueryQuantity,
    read: ObjectRead,
) -> Result<QuantitySnapshot, Error> {
    quantity.validate()?;
    if read == ObjectRead::CurrentOrDeparture && !quantity.can_seal_attachment_count() {
        return Err(invalid_state(
            "only a stable attached count can read a departure quantity",
        ));
    }
    let context = super::match_context(entry);
    let stage = if quantity.needs_completed_stats() {
        ReadStage::Complete
    } else {
        ReadStage::StablePublic
    };
    if let Some(raw) = read_query_raw(state, catalog, quantity, context, stage)? {
        return Ok(QuantitySnapshot {
            raw,
            magnitude: raw.max(0) as u32,
            from_departure: false,
            stage,
        });
    }
    if read == ObjectRead::CurrentOrDeparture
        && let Some(source) = entry.object.source
        && let Some(raw) = events::departure(state, source)
            .and_then(|receipt| receipt.quantity(&QuantityDemand::AttachedQuery(quantity.clone())))
            .and_then(|seal| seal.value)
    {
        return Ok(QuantitySnapshot {
            raw,
            magnitude: raw.max(0) as u32,
            from_departure: true,
            stage,
        });
    }
    Err(invalid_state(
        "public quantity lacks current or required departure facts",
    ))
}

/// Snapshot a live maximum creature characteristic (e.g., greatest power among
/// creatures you control) at `ReadStage::Complete`, failing closed on any other
/// reduction or invalid domain.
pub(super) fn snapshot_maximum_stat(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    quantity: &QueryQuantity,
) -> Result<QuantitySnapshot, Error> {
    if !matches!(quantity.reduction, QueryReduction::Maximum(_)) {
        return Err(invalid_state(
            "maximum stat snapshot requires a maximum reduction",
        ));
    }
    snapshot_public_query(state, catalog, entry, quantity, ObjectRead::Current)
}

/// Evaluate a non-negative effect magnitude (CR 107.1b: damage, life magnitude,
/// draw counts, and token counts clamp negative signed results to zero).
pub(super) fn magnitude(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    expr: &AmountExpr,
) -> Result<u32, Error> {
    let value = match expr {
        AmountExpr::PublicQuery { quantity, read } => {
            return Ok(snapshot_public_query(state, catalog, entry, quantity, *read)?.magnitude);
        }
        AmountExpr::Captured(BoundAmountRef::AnnouncedX) => {
            let (costs, declaration) = super::bindings::paid_spell_declaration(catalog, entry)?;
            if costs.x_units == 0 {
                return Err(invalid_state("X amount lacks its authored variable cost"));
            }
            return declaration
                .announced_x
                .ok_or_else(|| invalid_state("X quantity is missing its announced value"));
        }
        AmountExpr::Captured(BoundAmountRef::PaidAddonCount { slot }) => {
            let (costs, _declaration) = super::bindings::paid_spell_declaration(catalog, entry)?;
            let paid = entry
                .paid_cost
                .as_ref()
                .ok_or_else(|| invalid_state("paid addon quantity has no paid cast receipt"))?;
            return paid.checked_addon_count(Some(costs), *slot);
        }
        _ => signed_value(state, catalog, entry, expr)?,
    };
    // CR 107.1b: Damage, life magnitude, and token counts use zero for negative results.
    Ok(value.max(0) as u32)
}

/// Evaluate a signed `AmountExpr` without clamping negative results (CR 107.1a).
/// Callers requiring a non-negative effect magnitude should call `magnitude`.
pub(super) fn signed_value(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    expr: &AmountExpr,
) -> Result<i32, Error> {
    signed_value_at_depth(state, catalog, entry, expr, 0)
}

fn signed_value_at_depth(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    expr: &AmountExpr,
    depth: usize,
) -> Result<i32, Error> {
    if depth > MAX_AMOUNT_EXPR_DEPTH {
        return Err(invalid_state(
            "amount expression exceeds maximum nesting depth",
        ));
    }
    match expr {
        AmountExpr::Fixed(value) => Ok(*value),
        AmountExpr::SourceStat {
            characteristic,
            read,
        } => {
            let source = entry
                .object
                .source
                .ok_or_else(|| invalid_state("source quantity has no exact source"))?;
            let current = layers::read_source_stat(state, catalog, source, *characteristic)?;
            current
                .or_else(|| {
                    if *read != ObjectRead::CurrentOrDeparture {
                        return None;
                    }
                    events::departure(state, source)
                        .and_then(|receipt| {
                            receipt.quantity(&QuantityDemand::SourceStat(*characteristic))
                        })
                        .and_then(|seal| seal.value)
                })
                .ok_or_else(|| {
                    invalid_state("source quantity lacks current or required departure facts")
                })
        }
        AmountExpr::PublicQuery { quantity, read } => {
            Ok(snapshot_public_query(state, catalog, entry, quantity, *read)?.raw)
        }
        AmountExpr::Captured(BoundAmountRef::PaidObject {
            slot,
            characteristic,
        }) => {
            let paid = entry
                .paid_cost
                .as_ref()
                .ok_or_else(|| invalid_state("paid quantity lacks a cost receipt"))?;
            let object = paid
                .object_for_slot(*slot)
                .ok_or_else(|| invalid_state("paid quantity lacks its exact object slot"))?;
            let receipt = events::paid_departure(
                state,
                object.object,
                object.departure_event,
                entry.object.controller,
                entry
                    .object
                    .program
                    .ability
                    .as_deref()
                    .ok_or_else(|| invalid_state("paid quantity lacks an ability"))?,
                *slot,
                PaidDepartureKind::Sacrifice,
            )
            .map_err(|error| effect_error(entry, error))?;
            receipt
                .quantity(&QuantityDemand::SourceStat(*characteristic))
                .and_then(|seal| seal.value)
                .or_else(|| {
                    receipt.effective().and_then(|facts| match characteristic {
                        EffectiveStat::Power => facts.power,
                        EffectiveStat::Toughness => facts.toughness,
                    })
                })
                .ok_or_else(|| {
                    invalid_state("paid quantity lacks its pre-sacrifice characteristic")
                })
        }
        AmountExpr::Captured(BoundAmountRef::AnnouncedX) => {
            let (costs, declaration) = super::bindings::paid_spell_declaration(catalog, entry)?;
            if costs.x_units == 0 {
                return Err(invalid_state("X amount lacks its authored variable cost"));
            }
            let x = declaration
                .announced_x
                .ok_or_else(|| invalid_state("X quantity is missing its announced value"))?;
            i32::try_from(x).map_err(|_| invalid_state("X amount exceeds signed i32 range"))
        }
        AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat {
            slot,
            characteristic,
        }) => {
            let departure = super::bindings::prior_zone_target(state, entry, usize::from(*slot))?;
            departure
                .quantity(&events::QuantityDemand::SourceStat(*characteristic))
                .and_then(|sealed| sealed.value)
                .ok_or_else(|| invalid_state("prior zone result has no authorized retained stat"))
        }
        AmountExpr::Captured(BoundAmountRef::PaidAddonCount { slot }) => {
            let (costs, _declaration) = super::bindings::paid_spell_declaration(catalog, entry)?;
            let paid = entry
                .paid_cost
                .as_ref()
                .ok_or_else(|| invalid_state("paid addon quantity has no paid cast receipt"))?;
            let count = paid.checked_addon_count(Some(costs), *slot)?;
            i32::try_from(count)
                .map_err(|_| invalid_state("paid addon quantity exceeds signed i32 range"))
        }
        AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue) => Err(Error::unsupported(
            "resolution.effect_amount.captured",
            entry
                .object
                .program
                .ability
                .as_deref()
                .unwrap_or(&entry.object.program.card),
            "announced and paid cast quantity need their exact authorized input",
        )),
        AmountExpr::Adjusted { expr, arithmetic } => {
            if arithmetic.is_identity() {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "adjusted amount expression cannot use identity arithmetic",
                ));
            }
            let inner = signed_value_at_depth(state, catalog, entry, expr, depth + 1)?;
            arithmetic.apply(inner)
        }
    }
}
