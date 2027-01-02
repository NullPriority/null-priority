//! Evaluate typed quantities at the current instruction, with authenticated fallbacks.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use std::collections::{BTreeMap, BTreeSet};

use super::{effect_error, invalid_state};
pub mod recipient_receipts;

use recipient_receipts::{announced_opponents_creature_count, graveyard_target_value};

use np_rules_state_data::artifacts::quantity::{
    AmountArithmetic, AmountExpr, BoundAmountRef, EffectiveStat, MAX_AMOUNT_EXPR_DEPTH,
    ObjectRead, PaidObjectCharacteristic, QueryDomain, QueryQuantity, QueryReduction, RoundingMode,
    TurnMetric, ZoneScope,
};
use np_rules_state_data::artifacts::{CardType, Catalog, ObjectPredicate};
use np_rules_state_data::combat::CombatEvent;
use np_rules_state_data::events::{Event, EventKind, PaidDepartureKind, QuantityDemand};
use crate::compat::{counter_name, event_at, event_journal};
use crate::host::{BASIC_LAND_TYPES, EffectsCoreHost, ExtendedReduction, MatchContext, ReadStage};
use np_rules_state_data::scheduler::{SchedulerEvent, StackEntry};
use np_rules_state_data::state::{SeatId, State, Zone};
use np_rules_state_data::wire::{Error, ErrorCode, Target};

/// Resolution-time snapshot receipt for a typed public quantity read.
/// Preserves the signed raw value alongside the CR 107.1b clamped magnitude.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct QuantitySnapshot {
    pub raw: i32,
    pub magnitude: u32,
    pub from_departure: bool,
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

fn unsupported(detail: &'static str) -> Error {
    Error::new(ErrorCode::UnsupportedCapability, detail)
}

fn require_bound_scope(scope: ZoneScope) -> Result<(), Error> {
    match scope {
        ZoneScope::Controller | ZoneScope::Opponent | ZoneScope::AllPlayers => Ok(()),
        ZoneScope::TargetPlayer => Err(unsupported(
            "target_player scope requires an explicit seat binding",
        )),
        ZoneScope::EachPlayer => Err(unsupported(
            "each_player scope requires an explicit per-player seat binding",
        )),
    }
}

fn metric_scope(metric: &TurnMetric) -> Option<ZoneScope> {
    match metric {
        TurnMetric::OpponentsAttacked
        | TurnMetric::ControlsGreatestPowerCreature
        | TurnMetric::NontokenCreaturesDied
        | TurnMetric::NontokenCreaturesDiedIntoOwnGraveyard
        | TurnMetric::PermanentsOfSubtypeDied { .. }
        | TurnMetric::ControlledSubtypeEntries { .. }
        | TurnMetric::ControlledNontokenCreaturesEntered
        | TurnMetric::OpponentsWhoDrewAtLeastTwo
        | TurnMetric::OpponentsWhoHadTwoLandsEnter
        | TurnMetric::PlayersWhoDiscarded
        | TurnMetric::ControllerDamageReceived
        | TurnMetric::ControllerTokensCreated => None,
        TurnMetric::SpellsCast { scope }
        | TurnMetric::CreatureSpellsCast { scope }
        | TurnMetric::NoncreatureSpellsCast { scope }
        | TurnMetric::InstantOrSorcerySpellsCast { scope }
        | TurnMetric::CardsDrawn { scope }
        | TurnMetric::LifeGained { scope }
        | TurnMetric::LifeLost { scope }
        | TurnMetric::MaxPlayerLifeLost { scope }
        | TurnMetric::CreaturesDied { scope }
        | TurnMetric::PermanentsLeft { scope, .. }
        | TurnMetric::PermanentsEntered { scope, .. }
        | TurnMetric::CardsArrivedGraveyard { scope, .. }
        | TurnMetric::CreaturesAttacked { scope }
        | TurnMetric::SpellsWarped { scope }
        | TurnMetric::NonhandSpellsCast { scope }
        | TurnMetric::CardsDiscarded { scope }
        | TurnMetric::CardsLeftGraveyard { scope }
        | TurnMetric::PermanentsSacrificed { scope, .. }
        | TurnMetric::SpellsCastFromOrigin { scope, .. }
        | TurnMetric::CardsArrivedExile { scope }
        | TurnMetric::PermanentsArrivedHand { scope }
        | TurnMetric::CommittedCrime { scope }
        | TurnMetric::CompletedDungeon { scope } => Some(*scope),
    }
}

fn scope_matches(controller: SeatId, scope: ZoneScope, seat: SeatId) -> bool {
    match scope {
        ZoneScope::Controller => seat == controller,
        ZoneScope::Opponent => seat != controller,
        ZoneScope::AllPlayers => true,
        ZoneScope::TargetPlayer | ZoneScope::EachPlayer => false,
    }
}

fn scoped_seats(state: &State, controller: SeatId, scope: ZoneScope) -> Result<Option<Vec<SeatId>>, Error> {
    require_bound_scope(scope)?;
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
        ZoneScope::TargetPlayer | ZoneScope::EachPlayer => {
            Err(unsupported("unbound zone scope requires a seat binding"))
        }
    }
}

fn read_basic_land_types_wide(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    scope: ZoneScope,
) -> Result<Option<i32>, Error> {
    require_bound_scope(scope)?;
    let Some(active) = active_controller_seat(state, controller)? else {
        return Ok(None);
    };
    let mut found = [false; 5];
    // host characteristic read
    for card in state.battlefield().filter(|card| !card.phased_out) {
        if !is_in_game(state, card.controller) || !scope_matches(active, scope, card.controller) {
            continue;
        }
        let Some(facts) = host.current_characteristics(state, catalog, card.reference())? else {
            continue;
        };
        if !facts.has_type(CardType::Land) {
            continue;
        }
        for (slot, land_type) in found.iter_mut().zip(BASIC_LAND_TYPES.iter()) {
            if !*slot
                && facts
                    .subtypes
                    .iter()
                    .any(|subtype| subtype.eq_ignore_ascii_case(land_type.as_str()))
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
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    quantity: &QueryQuantity,
    context: MatchContext,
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
    // host characteristic read
    let members: Vec<np_rules_state_data::state::ObjectRef> = card_ids.into_iter().filter_map(|id| {
        let card = state.card(id)?;
        if zone == Zone::Battlefield && card.phased_out { return None; }
        Some(card.reference())
    }).collect();
    let raw = host.reduce_extended(
        state, catalog, &quantity.predicate, ExtendedReduction::from(quantity.reduction), context, stage, members,
    )?;
    i32::try_from(raw)
        .map(Some)
        .map_err(|_| invalid_state("zone quantity exceeds signed i32 range"))
}

pub fn current_turn_events<'a>(host: &dyn EffectsCoreHost, state: &'a State) -> Result<Vec<&'a Event>, Error> {
    let current_turn = state.turn_sequence();
    let journal = event_journal(state);
    if host.has_event_time(state) {
        let mut rows = Vec::new();
        for row in journal {
            let stamp = host.event_time_info(state, row.id)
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

pub fn read_turn_history(
    host: &dyn EffectsCoreHost,
    state: &State,
    controller: SeatId,
    metric: &TurnMetric,
) -> Result<Option<i32>, Error> {
    if let Some(scope) = metric_scope(metric) {
        require_bound_scope(scope)?;
    }
    let Some(active) = active_controller_seat(state, controller)? else {
        return Ok(None);
    };
    if matches!(metric, TurnMetric::CompletedDungeon { scope: ZoneScope::Controller }) {
        return Ok(Some(i32::from(state.dungeon_journey(active)
            .is_some_and(|journey| journey.has_completed_any()))));
    }
    let turn_rows = current_turn_events(host, state)?;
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
                    && scope_matches(active, *scope, *seat)
                {
                    count = count
                        .checked_add(1)
                        .ok_or_else(|| invalid_state("spells cast count overflow"))?;
                }
            }
            count
        }
        TurnMetric::CreatureSpellsCast { scope } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::SpellCast { seat, facts, .. } = &row.kind
                    && scope_matches(active, *scope, *seat)
                {
                    let facts = facts.as_ref().ok_or_else(|| {
                        invalid_state("creature spells cast history lacks spell characteristics")
                    })?;
                    if facts.has_type(CardType::Creature) {
                        count = count.checked_add(1).ok_or_else(|| {
                            invalid_state("creature spells cast count overflow")
                        })?;
                    }
                }
            }
            count
        }
        TurnMetric::NoncreatureSpellsCast { scope } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::SpellCast { seat, facts, .. } = &row.kind
                    && scope_matches(active, *scope, *seat)
                {
                    let facts = facts.as_ref().ok_or_else(|| {
                        invalid_state("noncreature spells cast history lacks spell characteristics")
                    })?;
                    if !facts.has_type(CardType::Creature) {
                        count = count.checked_add(1).ok_or_else(|| {
                            invalid_state("noncreature spells cast count overflow")
                        })?;
                    }
                }
            }
            count
        }
        TurnMetric::InstantOrSorcerySpellsCast { scope } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::SpellCast { seat, facts, .. } = &row.kind
                    && scope_matches(active, *scope, *seat)
                {
                    let facts = facts.as_ref().ok_or_else(|| {
                        invalid_state(
                            "instant or sorcery spells cast history lacks spell characteristics",
                        )
                    })?;
                    if facts.has_type(CardType::Instant) || facts.has_type(CardType::Sorcery) {
                        count = count.checked_add(1).ok_or_else(|| {
                            invalid_state("instant or sorcery spells cast count overflow")
                        })?;
                    }
                }
            }
            count
        }
        TurnMetric::ControllerTokensCreated => {
            host.controller_tokens_created_this_turn(state, active)
                .map_err(|_| invalid_state("token creation turn count overflow"))?
        }
        TurnMetric::CardsDrawn { scope } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::CardDrawn { seat, .. } = &row.kind
                    && scope_matches(active, *scope, *seat)
                {
                    count = count
                        .checked_add(1)
                        .ok_or_else(|| invalid_state("cards drawn count overflow"))?;
                }
            }
            count
        }
        TurnMetric::LifeGained { scope } => {
            let mut total = 0i64;
            for row in turn_rows {
                let gained = match &row.kind {
                    EventKind::LifeGained { seat, amount, .. }
                        if scope_matches(active, *scope, *seat) =>
                    {
                        i64::from(*amount)
                    }
                    EventKind::LifeChanged { seat, delta }
                        if *delta > 0 && scope_matches(active, *scope, *seat) =>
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
        TurnMetric::ControllerDamageReceived =>
            host.damage_received_in_turn_rows(&turn_rows, active)
                .map_err(|_| invalid_state("damage received total overflow"))?,
        TurnMetric::LifeLost { scope } => {
            let mut total = 0i64;
            for row in turn_rows {
                let lost = match &row.kind {
                    EventKind::LifeLost { seat, amount, .. }
                    | EventKind::EntryLifePaid { seat, amount }
                    | EventKind::ActivationLifePaid { seat, amount, .. }
                        if scope_matches(active, *scope, *seat) =>
                    {
                        i64::from(*amount)
                    }
                    EventKind::LifeChanged { seat, delta }
                        if *delta < 0 && scope_matches(active, *scope, *seat) =>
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
        TurnMetric::MaxPlayerLifeLost { scope } => {
            let mut by_seat = BTreeMap::<SeatId, i64>::new();
            for row in turn_rows {
                let (seat, lost) = match &row.kind {
                    EventKind::LifeLost { seat, amount, .. }
                    | EventKind::EntryLifePaid { seat, amount }
                    | EventKind::ActivationLifePaid { seat, amount, .. }
                        if scope_matches(active, *scope, *seat) =>
                    {
                        (*seat, i64::from(*amount))
                    }
                    EventKind::LifeChanged { seat, delta }
                        if *delta < 0 && scope_matches(active, *scope, *seat) =>
                    {
                        (
                            *seat,
                            i64::from(*delta)
                                .checked_neg()
                                .ok_or_else(|| invalid_state("life lost delta overflow"))?,
                        )
                    }
                    _ => continue,
                };
                let entry = by_seat.entry(seat).or_insert(0);
                *entry = entry
                    .checked_add(lost)
                    .ok_or_else(|| invalid_state("life lost total overflow"))?;
            }
            by_seat.into_values().max().unwrap_or(0)
        }
        TurnMetric::CreaturesDied { .. }
        | TurnMetric::PermanentsLeft { .. }
        | TurnMetric::PermanentsEntered { .. }
        | TurnMetric::NontokenCreaturesDied
        | TurnMetric::NontokenCreaturesDiedIntoOwnGraveyard
        | TurnMetric::PermanentsOfSubtypeDied { .. }
        | TurnMetric::ControlledSubtypeEntries { .. }
        | TurnMetric::ControlledNontokenCreaturesEntered
        | TurnMetric::OpponentsWhoDrewAtLeastTwo
        | TurnMetric::OpponentsWhoHadTwoLandsEnter
        | TurnMetric::CardsArrivedGraveyard { .. } => {
            return Err(invalid_state(
                "zone turn-history metric requires catalog via read_quantity",
            ));
        }
        TurnMetric::CreaturesAttacked { scope } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::Combat(CombatEvent::AttackersDeclared {
                    player, attackers, ..
                }) = &row.kind
                    && scope_matches(active, *scope, *player)
                {
                    let declared = i64::try_from(attackers.len())
                        .map_err(|_| invalid_state("creatures attacked count overflow"))?;
                    count = count
                        .checked_add(declared)
                        .ok_or_else(|| invalid_state("creatures attacked count overflow"))?;
                }
            }
            count
        }
        TurnMetric::SpellsWarped { scope } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::SpellCast {
                    seat,
                    warped: true,
                    ..
                } = &row.kind
                    && scope_matches(active, *scope, *seat)
                {
                    count = count
                        .checked_add(1)
                        .ok_or_else(|| invalid_state("spells warped count overflow"))?;
                }
            }
            count
        }
        TurnMetric::NonhandSpellsCast { scope } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::SpellCast { seat, origin, .. } = &row.kind
                    && *origin != Zone::Hand
                    && scope_matches(active, *scope, *seat)
                {
                    count = count
                        .checked_add(1)
                        .ok_or_else(|| invalid_state("nonhand spells cast count overflow"))?;
                }
            }
            count
        }
        TurnMetric::CardsDiscarded { scope } => {
            let mut discarded = BTreeSet::new();
            for row in turn_rows {
                match &row.kind {
                    EventKind::EffectDiscarded { owner, members, .. }
                        if scope_matches(active, *scope, *owner) =>
                    {
                        for member in members {
                            discarded.insert(*member);
                        }
                    }
                    EventKind::Cycled {
                        seat,
                        discard_event,
                        ..
                    } if scope_matches(active, *scope, *seat) => {
                        discarded.insert(*discard_event);
                    }
                    _ => {}
                }
            }
            i64::try_from(discarded.len())
                .map_err(|_| invalid_state("cards discarded count overflow"))?
        }
        TurnMetric::PlayersWhoDiscarded => {
            let mut players = BTreeSet::new();
            for row in turn_rows {
                match &row.kind {
                    EventKind::EffectDiscarded { owner, .. } => {
                        players.insert(*owner);
                    }
                    EventKind::Cycled { seat, .. } => {
                        players.insert(*seat);
                    }
                    _ => {}
                }
            }
            i64::try_from(players.len())
                .map_err(|_| invalid_state("players who discarded count overflow"))?
        }
        TurnMetric::CardsLeftGraveyard { scope } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::ZoneChanged {
                    from,
                    origin: Zone::Graveyard,
                    to,
                    destination,
                    details,
                    ..
                } = &row.kind
                    && *destination != Zone::Graveyard
                {
                    let seat_ok = match *scope {
                        ZoneScope::AllPlayers => true,
                        ZoneScope::TargetPlayer | ZoneScope::EachPlayer => {
                            return Err(unsupported("unbound zone scope requires a seat binding"));
                        }
                        ZoneScope::Controller | ZoneScope::Opponent => {
                            let Some(seat) = host.event_changes_seats(state, row.id)
                                .and_then(|c| c.players.first().copied())
                                .or_else(|| to.and_then(|r| state.card(r.id)).map(|c| c.owner))
                                .or_else(|| from.and_then(|r| state.card(r.id)).map(|c| c.owner))
                                .or_else(|| {
                                    details
                                        .as_ref()
                                        .and_then(|d| d.before.as_ref())
                                        .map(|f| f.controller)
                                })
                            else {
                                return Err(invalid_state(
                                    "cards left graveyard history lacks subject seat",
                                ));
                            };
                            scope_matches(active, *scope, seat)
                        }
                    };
                    if seat_ok {
                        count = count.checked_add(1).ok_or_else(|| {
                            invalid_state("cards left graveyard count overflow")
                        })?;
                    }
                }
            }
            count
        }
        TurnMetric::PermanentsSacrificed { scope, card_type } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::ZoneChanged {
                    from,
                    origin: Zone::Battlefield,
                    to,
                    destination,
                    details,
                    ..
                } = &row.kind
                    && *destination != Zone::Battlefield
                    && details.as_ref().is_some_and(|d| d.sacrificed)
                {
                    if let Some(required) = *card_type {
                        let Some(before) = details.as_ref().and_then(|d| d.before.as_ref()) else {
                            return Err(invalid_state(
                                "permanents sacrificed history lacks departing characteristics",
                            ));
                        };
                        if !before.has_type(required) {
                            continue;
                        }
                    }
                    let seat_ok = match *scope {
                        ZoneScope::AllPlayers => true,
                        ZoneScope::TargetPlayer | ZoneScope::EachPlayer => {
                            return Err(unsupported("unbound zone scope requires a seat binding"));
                        }
                        ZoneScope::Controller | ZoneScope::Opponent => {
                            let Some(seat) = details
                                .as_ref()
                                .and_then(|d| d.before.as_ref().map(|f| f.controller))
                                .or_else(|| {
                                    host.event_changes_seats(state, row.id)
                                        .and_then(|c| c.players.last().copied())
                                })
                                .or_else(|| from.and_then(|r| state.card(r.id)).map(|c| c.owner))
                                .or_else(|| to.and_then(|r| state.card(r.id)).map(|c| c.owner))
                            else {
                                return Err(invalid_state(
                                    "permanents sacrificed history lacks departing controller",
                                ));
                            };
                            scope_matches(active, *scope, seat)
                        }
                    };
                    if seat_ok {
                        count = count.checked_add(1).ok_or_else(|| {
                            invalid_state("permanents sacrificed count overflow")
                        })?;
                    }
                }
            }
            count
        }
        TurnMetric::ControlsGreatestPowerCreature => {
            return Err(unsupported(
                "controls greatest power creature metric is not yet supported in turn history evaluation",
            ));
        }
        TurnMetric::SpellsCastFromOrigin { scope, origin } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::SpellCast {
                    seat,
                    origin: cast_origin,
                    ..
                } = &row.kind
                    && *cast_origin == *origin
                    && scope_matches(active, *scope, *seat)
                {
                    count = count
                        .checked_add(1)
                        .ok_or_else(|| invalid_state("spells cast from origin count overflow"))?;
                }
            }
            count
        }
        TurnMetric::CardsArrivedExile { .. } | TurnMetric::PermanentsArrivedHand { .. } => {
            return Err(unsupported(
                "zone-change turn history metric delegates to layers::read_quantity",
            ));
        }
        TurnMetric::CommittedCrime { scope } => {
            let turn = state.turn_sequence();
            match *scope {
                ZoneScope::Controller => {
                    i64::from(host.has_committed_crime_in_turn(state, turn, active))
                }
                ZoneScope::Opponent => i64::from(
                    host.crime_events_in_turn(state, turn, None)
                        .iter()
                        .any(|record| record.actor != active),
                ),
                ZoneScope::AllPlayers => {
                    i64::from(!host.crime_events_in_turn(state, turn, None).is_empty())
                }
                ZoneScope::TargetPlayer | ZoneScope::EachPlayer => {
                    return Err(unsupported("unbound zone scope requires a seat binding"));
                }
            }
        }
        TurnMetric::CompletedDungeon { .. } => {
            return Err(unsupported(
                "dungeon completion requires the controller",
            ));
        }
    };
    i32::try_from(value)
        .map(Some)
        .map_err(|_| invalid_state("turn history quantity exceeds signed i32 range"))
}

fn read_query_raw(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    quantity: &QueryQuantity,
    context: MatchContext,
    stage: ReadStage,
) -> Result<Option<i32>, Error> {
    match &quantity.domain {
        QueryDomain::OpponentCharacteristicValue(_) => Err(unsupported(
            "opponent characteristic value is not an authored effect amount",
        )),
        QueryDomain::Sum { terms } if terms.iter().any(|term|
            matches!(term.domain, QueryDomain::OpponentCharacteristicValue(_))) =>
        {
            Err(unsupported("opponent characteristic value is not an authored effect amount"))
        }
        QueryDomain::BasicLandTypes {
            scope: scope @ (ZoneScope::Opponent | ZoneScope::AllPlayers),
        } => read_basic_land_types_wide(host, state, catalog, context.controller, *scope),
        QueryDomain::BasicLandTypes {
            scope: scope @ (ZoneScope::TargetPlayer | ZoneScope::EachPlayer),
        } => {
            require_bound_scope(*scope)?;
            Ok(None)
        }
        QueryDomain::Graveyard {
            scope: ZoneScope::Controller,
        } if quantity.reduction == QueryReduction::DistinctTypes
            && quantity.predicate
                == ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                } =>
        {
            host.read_quantity(state, catalog, quantity, context, stage)
        }
        QueryDomain::Graveyard { scope }
        | QueryDomain::Exile { scope }
        | QueryDomain::Library { scope }
        | QueryDomain::Hand { scope }
            if quantity.reduction != QueryReduction::Count =>
        {
            read_zone_reduction(host, state, catalog, quantity, context, stage, *scope)
        }
        QueryDomain::TurnHistory(
            TurnMetric::CreaturesDied { .. }
            | TurnMetric::PermanentsLeft { .. }
            | TurnMetric::PermanentsEntered { .. }
            | TurnMetric::CardsArrivedGraveyard { .. }
            | TurnMetric::CreatureSpellsCast { .. }
            | TurnMetric::CardsArrivedExile { .. }
            | TurnMetric::PermanentsArrivedHand { .. }
            | TurnMetric::NontokenCreaturesDied
            | TurnMetric::NontokenCreaturesDiedIntoOwnGraveyard
            | TurnMetric::PermanentsOfSubtypeDied { .. }
            | TurnMetric::ControlledSubtypeEntries { .. }
            | TurnMetric::ControlledNontokenCreaturesEntered
            | TurnMetric::OpponentsWhoDrewAtLeastTwo
            | TurnMetric::OpponentsWhoHadTwoLandsEnter
            | TurnMetric::ControlsGreatestPowerCreature,
        ) => host.read_quantity(state, catalog, quantity, context, stage),
        QueryDomain::TurnHistory(metric) => read_turn_history(host, state, context.controller, metric),
        QueryDomain::SourceCounter { counter } => {
            let Some(source) = context.source else {
                return Err(invalid_state("source counter quantity has no exact source"));
            };
            let Ok(card) = state.object(source) else {
                return Ok(None);
            };
            if card.zone != Zone::Battlefield || card.phased_out {
                return Ok(None);
            }
            let count = card
                .counters
                .get(counter_name(*counter))
                .copied()
                .unwrap_or(0);
            i32::try_from(count)
                .map(Some)
                .map_err(|_| invalid_state("source counter quantity exceeds signed i32 range"))
        }
        QueryDomain::SourceTotalCounters => {
            let Some(source) = context.source else {
                return Err(invalid_state("source counter quantity has no exact source"));
            };
            let Ok(card) = state.object(source) else {
                return Ok(None);
            };
            if card.zone != Zone::Battlefield || card.phased_out {
                return Ok(None);
            }
            sum_source_counters(card.counters.values().copied()).map(Some)
        }
        QueryDomain::SourceStat { characteristic } => {
            let Some(source) = context.source else {
                return Err(invalid_state("source stat quantity has no exact source"));
            };
            host.read_source_stat(state, catalog, source, *characteristic)
        }
        QueryDomain::ControllerLargestCreatureTypeGroup => {
            quantity.validate()?;
            let count = host.controller_largest_creature_type_group(state, catalog, context.controller)?;
            Ok(count)
        }
        QueryDomain::ControllerExperienceCounters => {
            let Some(active) = active_controller_seat(state, context.controller)? else {
                return Ok(None);
            };
            let count = state
                .player_experience(active)
                .map_err(|_| invalid_state("experience counter quantity requires a known controller"))?;
            i32::try_from(count)
                .map(Some)
                .map_err(|_| invalid_state("experience counter quantity exceeds signed i32 range"))
        }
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
        | QueryDomain::Hand { .. }
        | QueryDomain::ControllerSpeed
        | QueryDomain::OpponentCount
        | QueryDomain::PartySize
        | QueryDomain::OpponentPoisonCounters
        | QueryDomain::ControllerLifeTotal
        | QueryDomain::ControllerCommanderCastCount
        | QueryDomain::PlayersAtOrBelowHalfStartingLife
        | QueryDomain::OpponentsWithMoreLands
        | QueryDomain::OpponentsWithFewerCreatures
        | QueryDomain::CreaturesAttackingController
        | QueryDomain::PlayersControllingMoreLands
        | QueryDomain::OpponentsBelowHalfStartingLife
        | QueryDomain::ControllerTransformedPermanents
        | QueryDomain::ControlledCreatureAuras
        | QueryDomain::ControllerUnspentMana
        | QueryDomain::AttachedObjectTotalCounters
        | QueryDomain::AttachedObjectManaValue
        | QueryDomain::OwnedCommandersMaxManaValue
        | QueryDomain::SourceLinkedExile
        | QueryDomain::LinkedOpponentDefinition(_)
        | QueryDomain::LinkedOpponentHand
        | QueryDomain::Sum { .. } => {
            host.read_quantity(state, catalog, quantity, context, stage)
        }
    }
}

pub fn snapshot_public_query(
    host: &dyn EffectsCoreHost,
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
    if let Some(raw) = read_query_raw(host, state, catalog, quantity, context, stage)? {
        return Ok(QuantitySnapshot {
            raw,
            magnitude: raw.max(0) as u32,
            from_departure: false,
            stage,
        });
    }
    if read == ObjectRead::CurrentOrDeparture
        && let Some(source) = entry.object.source
        && let Some(raw) = host.departure(state, source)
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
pub fn snapshot_maximum_stat(
    host: &dyn EffectsCoreHost,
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
    snapshot_public_query(host, state, catalog, entry, quantity, ObjectRead::Current)
}

pub fn uses_target_player_battlefield_count(mut expr: &AmountExpr) -> bool {
    while let AmountExpr::Adjusted { expr: inner, .. } = expr {
        expr = inner;
    }
    matches!(expr, AmountExpr::TargetPlayerBattlefieldCount { slot: 0, .. })
}

/// Return `true` when `expr` contains an `AmountExpr::FractionOfSubject` leaf
/// (directly or wrapped inside `AmountExpr::Adjusted`).
pub fn contains_fraction_of_subject(expr: &AmountExpr) -> bool {
    match expr {
        AmountExpr::FractionOfSubject { .. } => true,
        AmountExpr::Adjusted { expr: inner, .. } => contains_fraction_of_subject(inner),
        AmountExpr::Fixed(_)
        | AmountExpr::SourceStat { .. }
        | AmountExpr::PublicQuery { .. }
        | AmountExpr::Captured(_)
        | AmountExpr::ContextPlayerQuery { .. }
        | AmountExpr::TargetPlayerBattlefieldCount { .. }
        | AmountExpr::OpponentLifeLoss(_) => false,
    }
}

/// Evaluate `AmountExpr::FractionOfSubject { divisor, rounding }` against a
/// caller-bound signed subject value using Euclidean division with explicit
/// rounding (CR 107.1a).
pub fn eval_fraction_of_subject(
    divisor: u32,
    rounding: RoundingMode,
    subject_value: i32,
) -> Result<i32, Error> {
    if divisor < 2 {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            if divisor == 0 {
                "fraction of subject divisor cannot be zero"
            } else {
                "fraction of subject divisor of 1 is redundant"
            },
        ));
    }
    AmountArithmetic {
        multiplier: 1,
        offset: 0,
        divisor: Some(divisor),
        rounding: Some(rounding),
    }
    .apply(subject_value)
}

fn cast_mana_spent_total(entry: &StackEntry) -> Result<u32, Error> {
    if entry.object.kind != np_rules_state_data::scheduler::StackKind::Spell {
        return Err(invalid_state("cast mana total requires a spell"));
    }
    if entry.is_copy {
        return Ok(0);
    }
    super::bindings::paid_spell_receipt(entry)?.total_mana_spent()
}

/// Read the actual spent portions of snow-source mana, regardless of payment symbol.
fn cast_snow_mana_count(state: &State, entry: &StackEntry) -> Result<u32, Error> {
    if entry.object.kind != np_rules_state_data::scheduler::StackKind::Spell {
        return Err(invalid_state("cast snow amount requires a spell"));
    }
    if entry.is_copy {
        return Ok(0);
    }
    let receipt = super::bindings::paid_spell_receipt(entry)?;
    let mut count = 0u32;
    for portion in &receipt.spent_sources {
        let Some(production) = portion.production_event else { continue; };
        let row = event_at(state, production)
            .ok_or_else(|| invalid_state("cast snow attribution lacks its mana production"))?;
        let snow = match &row.kind {
            EventKind::ManaProduced { seat, source, snow, .. }
            | EventKind::TriggeredManaProduced { seat, provider: source, snow, .. }
                if *seat == receipt.payer && *source == portion.source => *snow,
            _ => return Err(invalid_state("cast snow attribution changed its payer or source")),
        };
        if snow {
            count = portion.amounts.into_iter().try_fold(count, |sum, units| {
                sum.checked_add(u32::from(units))
                    .ok_or_else(|| invalid_state("cast snow amount overflow"))
            })?;
        }
    }
    if count > receipt.total_mana_spent()? {
        return Err(invalid_state("cast snow amount exceeds the committed price"));
    }
    Ok(count)
}

/// Evaluate a non-negative effect magnitude with a caller-bound subject value
/// for `AmountExpr::FractionOfSubject` leaves (CR 107.1a-b). Expressions that
/// do not contain `FractionOfSubject` delegate directly to `magnitude`.
pub fn magnitude_with_subject(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    expr: &AmountExpr,
    subject_value: i32,
) -> Result<u32, Error> {
    if !contains_fraction_of_subject(expr) {
        return magnitude(host, state, catalog, entry, expr);
    }
    let value = signed_value_with_subject(host, state, catalog, entry, expr, Some(subject_value), 0)?;
    // CR 107.1b: Ordinary effect magnitudes use zero for negative results.
    Ok(value.max(0) as u32)
}

/// Count distinct colors of mana (W/U/B/R/G, excluding colorless per CR 105.4)
/// spent to cast `entry` (converge / *Sweep the Skies*).
///
/// Copies of spells (CR 707.10) had no mana spent to cast them and return `0`.
fn cast_mana_color_count(entry: &StackEntry) -> Result<u32, Error> {
    if entry.is_copy {
        return Ok(0);
    }
    let paid = entry
        .paid_cost
        .as_ref()
        .ok_or_else(|| invalid_state("cast_mana_color_count lacks a paid cost receipt"))?;
    u32::try_from(paid.mana_colors_spent().len())
        .map_err(|_| invalid_state("cast_mana_color_count exceeds u32 range"))
}

/// Evaluate a non-negative effect magnitude (CR 107.1b: damage, life magnitude,
/// draw counts, and token counts clamp negative signed results to zero).
pub fn magnitude(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    expr: &AmountExpr,
) -> Result<u32, Error> {
    let value = match expr {
        AmountExpr::PublicQuery { quantity, read } => {
            return Ok(snapshot_public_query(host, state, catalog, entry, quantity, *read)?.magnitude);
        }
        AmountExpr::Captured(BoundAmountRef::AnnouncedX) => {
            return super::bindings::paid_announced_x(host, state, catalog, entry);
        }
        AmountExpr::Captured(BoundAmountRef::PaidAddonCount { slot }) => {
            return paid_addon_magnitude(host, state, catalog, entry, *slot);
        }
        AmountExpr::Captured(BoundAmountRef::PaidEntryCopyCount) => {
            return paid_entry_copy_count(host, state, entry);
        }
        AmountExpr::Captured(BoundAmountRef::CommittedEventAmount) => {
            return committed_event_amount(host, state, catalog, entry);
        }
        AmountExpr::Captured(BoundAmountRef::CastManaColorCount) => {
            return cast_mana_color_count(entry);
        }
        AmountExpr::Captured(BoundAmountRef::CastManaSpentTotal) => {
            return cast_mana_spent_total(entry);
        }
        AmountExpr::Captured(BoundAmountRef::CastSnowManaCount) => {
            return cast_snow_mana_count(state, entry);
        }
        _ => signed_value(host, state, catalog, entry, expr)?,
    };
    // CR 107.1b: Damage, life magnitude, and token counts use zero for negative results.
    Ok(value.max(0) as u32)
}

/// CR 608.2h: a surviving target (e.g. indestructible) still has current
/// characteristics. Only the exact adjacent destroy-and-create pair seals
/// mana value for the departed incarnation. No other amount gets this fallback.
pub fn token_quantity(
    host: &dyn EffectsCoreHost,
    state: &State, catalog: &Catalog, entry: &StackEntry, expr: &AmountExpr,
) -> Result<u32, Error> {
    if let AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
        slot, characteristic: PaidObjectCharacteristic::ManaValue,
    }) = expr
        && super::bindings::current_bound_target(state, entry, usize::from(*slot))?.is_none()
    {
        let prior = super::bindings::prior_zone_target(host, state, entry, usize::from(*slot))?;
        return prior.quantity(&QuantityDemand::DestroyedTargetManaValue)
            .and_then(|seal| seal.value)
            .and_then(|value| u32::try_from(value).ok())
            .ok_or_else(|| invalid_state("token amount has no authorized destroy target mana value"));
    }
    magnitude(host, state, catalog, entry, expr)
}

/// Narrowly typed attacking-token magnitude reader. For `SourceCounter`
/// queries (e.g., Anim Pakal's departed-source LKI case), reads the live
/// battlefield counter if present and phased in, otherwise reads the exact
/// incarnation's departure receipt `counters_before()` or authenticated
/// `object_lki`, distinguishing a missing counter on a verified snapshot (`0`)
/// from absent snapshot evidence (`Err`). All other amount expressions use
/// the ordinary `magnitude` path without broadening general `SourceCounter`.
#[allow(dead_code)]
pub fn magnitude_with_source_counter_lki(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    expr: &AmountExpr,
) -> Result<u32, Error> {
    if let AmountExpr::PublicQuery { quantity, .. } = expr
        && let QueryDomain::SourceCounter { counter } = quantity.domain
        && quantity.reduction == QueryReduction::Count
    {
        quantity.validate()?;
        let Some(source) = entry.object.source else {
            return Err(invalid_state(
                "attacking token source counter quantity has no exact source",
            ));
        };
        if let Ok(card) = state.object(source)
            && card.zone == Zone::Battlefield
            && !card.phased_out
        {
            return Ok(card
                .counters
                .get(counter_name(counter))
                .copied()
                .unwrap_or(0));
        }
        if let Some(counters_before) =
            host.departure(state, source).and_then(|receipt| receipt.counters_before())
        {
            return Ok(counters_before
                .get(counter_name(counter))
                .copied()
                .unwrap_or(0));
        }
        if let Ok(lki) = state.object_lki(source) {
            return Ok(lki
                .counters
                .get(counter_name(counter))
                .copied()
                .unwrap_or(0));
        }
        return Err(invalid_state(
            "attacking token source counter lacks live state or departure LKI evidence",
        ));
    }
    magnitude(host, state, catalog, entry, expr)
}

fn committed_cast_x_value(host: &dyn EffectsCoreHost, state: &State, entry: &StackEntry) -> Result<u32, Error> {
    use np_rules_state_data::events::TriggerContext;
    let TriggerContext::Cast { spell, caster } = entry.trigger_context else {
        return Err(invalid_state(
            "committed_cast_x_value requires a cast trigger context",
        ));
    };
    let receipt = entry.trigger_occurrence.ok_or_else(|| {
        invalid_state("committed_cast_x_value requires a triggering occurrence")
    })?;
    let ev = event_at(state, receipt.cause)
        .ok_or_else(|| invalid_state("committed_cast_x_value event missing from journal"))?;
    match &ev.kind {
        EventKind::SpellCast {
            source,
            seat,
            announced_x,
            ..
        } if (*source, *seat) == (spell, caster) => Ok(announced_x.unwrap_or(0)),
        _ => Err(invalid_state(
            "committed_cast_x_value event lacks matching committed cast facts",
        )),
    }
}

pub fn committed_cast_mana_value(host: &dyn EffectsCoreHost, state: &State, entry: &StackEntry) -> Result<u32, Error> {
    use np_rules_state_data::events::TriggerContext;
    let TriggerContext::Cast { spell, caster } = entry.trigger_context else {
        return Err(invalid_state(
            "committed_cast_mana_value requires a cast trigger context",
        ));
    };
    let receipt = entry.trigger_occurrence.ok_or_else(|| {
        invalid_state("committed_cast_mana_value requires a triggering occurrence")
    })?;
    let ev = event_at(state, receipt.cause)
        .ok_or_else(|| invalid_state("committed_cast_mana_value event missing from journal"))?;
    match &ev.kind {
        EventKind::SpellCast {
            source,
            seat,
            facts: Some(facts),
            ..
        } if (*source, *seat) == (spell, caster) => facts.mana_value.ok_or_else(|| {
            invalid_state("committed_cast_mana_value event facts lack mana_value")
        }),
        _ => Err(invalid_state(
            "committed_cast_mana_value event lacks matching committed cast facts",
        )),
    }
}

fn event_object_characteristic(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    characteristic: PaidObjectCharacteristic,
    read: ObjectRead,
) -> Result<i32, Error> {
    use np_rules_state_data::events::TriggerContext;
    let (subject, event_id) = match entry.trigger_context {
        TriggerContext::BlockPair { .. } | TriggerContext::None
            if characteristic == PaidObjectCharacteristic::Power
                && let Ok(attacker) = super::bindings::blocked_attacker(state, entry) =>
            (attacker, entry.trigger_occurrence.map(|receipt| receipt.cause)),
        TriggerContext::Entry { permanent } => {
            (permanent, entry.trigger_occurrence.map(|receipt| receipt.cause))
        }
        TriggerContext::None if characteristic == PaidObjectCharacteristic::Power => {
            let occurrence = entry.trigger_occurrence.ok_or_else(|| invalid_state("Enlist power lacks an exact occurrence"))?;
            let attacker = entry.object.source.ok_or_else(|| invalid_state("Enlist power lacks an attacker"))?;
            let ability = entry.object.program.ability.as_deref().ok_or_else(|| invalid_state("Enlist power lacks an ability"))?;
            let donor = host.bound_enlist_donor(
                state, catalog, occurrence.cause, attacker, entry.object.controller,
                &entry.object.program.card, ability, true,
            ).ok_or_else(|| invalid_state("Enlist power lost the paid donor"))?;
            (donor, Some(occurrence.cause))
        }
        TriggerContext::SubscribedZone { subject, event } => (subject, Some(event)),
        TriggerContext::Cast { spell, .. } => {
            (spell, entry.trigger_occurrence.map(|receipt| receipt.cause))
        }
        TriggerContext::Attack { attacker, .. } => (attacker, None),
        TriggerContext::CounterPlaced { subject, event }
        | TriggerContext::CounterRemoved { subject, event } => (subject, Some(event)),
        TriggerContext::AttachmentChanged { attachment, event } => (attachment, Some(event)),
        TriggerContext::Mutated { permanent, event }
        | TriggerContext::TurnedFaceUp { permanent, event }
        | TriggerContext::ClassLevelChanged { permanent, event } => (permanent, Some(event)),
        TriggerContext::Tap { event } => match event_at(state, event).map(|row| &row.kind) {
            Some(EventKind::TapChanged { before, .. }) => (before.reference, Some(event)),
            _ => {
                return Err(invalid_state(
                    "event_object_characteristic tap trigger lacks TapChanged event object",
                ));
            }
        },
        _ => {
            return Err(invalid_state(
                "event_object_characteristic requires a triggering event object",
            ));
        }
    };
    if state
        .object(subject)
        .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
    {
        let live = match characteristic {
            PaidObjectCharacteristic::Power => {
                host.read_target_stat(state, catalog, subject, EffectiveStat::Power)?
            }
            PaidObjectCharacteristic::Toughness => {
                host.read_target_stat(state, catalog, subject, EffectiveStat::Toughness)?
            }
            PaidObjectCharacteristic::ManaValue => {
                host.mana_value_of(state, catalog, subject)?
                    .map(|value| {
                        i32::try_from(value).map_err(|_| {
                            invalid_state("event object mana value exceeds signed i32 range")
                        })
                    })
                    .transpose()?
            }
        };
        if let Some(value) = live {
            return Ok(value);
        }
        if matches!(entry.trigger_context, TriggerContext::None) {
            // A live donor that is no longer a creature has no power (CR 107.2).
            return Ok(0);
        }
    }
    if read != ObjectRead::CurrentOrDeparture {
        return Err(invalid_state(
            "event_object_characteristic requires a live phased-in battlefield object",
        ));
    }
    // CR 608.2h: Prefer the exact incarnation's pre-departure receipt (which captures
    // last known information if an entering permanent was modified and then left the
    // battlefield before resolution) before falling back to the triggering ZoneChanged
    // snapshot.
    if let Some(receipt) = host.departure(state, subject) {
        let from_receipt = match characteristic {
            PaidObjectCharacteristic::Power | PaidObjectCharacteristic::Toughness => {
                let stat = match characteristic {
                    PaidObjectCharacteristic::Power => EffectiveStat::Power,
                    PaidObjectCharacteristic::Toughness => EffectiveStat::Toughness,
                    PaidObjectCharacteristic::ManaValue => unreachable!(),
                };
                receipt
                    .quantity(&QuantityDemand::SourceStat(stat))
                    .and_then(|seal| seal.value)
                    .or_else(|| {
                        receipt.effective().and_then(|facts| match stat {
                            EffectiveStat::Power => facts.power,
                            EffectiveStat::Toughness => facts.toughness,
                        })
                    })
            }
            PaidObjectCharacteristic::ManaValue => receipt
                .effective()
                .and_then(|facts| facts.mana_value)
                .map(|value| {
                    i32::try_from(value).map_err(|_| {
                        invalid_state("event object mana value exceeds signed i32 range")
                    })
                })
                .transpose()?,
        };
        if let Some(value) = from_receipt {
            return Ok(value);
        }
    }
    if matches!(entry.trigger_context, TriggerContext::None)
        && let Some(occurrence) = event_id
        && let Some(power) = event_journal(state).iter().rev().take_while(|row| row.id > occurrence)
            .find_map(|row| match &row.kind {
                EventKind::PermanentPhased { enlisted_power, .. } =>
                    enlisted_power.iter().find(|(object, _)| *object == subject).map(|(_, value)| *value),
                _ => None,
            })
    {
        return Ok(power);
    }
    if let Some(EventKind::ZoneChanged {
        from,
        origin,
        to,
        destination,
        entry: entry_facts,
        details,
    }) = event_id
        .and_then(|id| event_at(state, id))
        .map(|row| &row.kind)
    {
        let on_departure = *from == Some(subject) && *origin == Zone::Battlefield;
        let on_entry = *to == Some(subject) && *destination == Zone::Battlefield;
        let snapshot = if on_departure {
            details.as_ref().and_then(|d| d.before.as_ref())
        } else if on_entry {
            entry_facts.as_ref()
        } else {
            None
        };
        let from_event = match characteristic {
            PaidObjectCharacteristic::Power => snapshot.and_then(|facts| facts.power),
            PaidObjectCharacteristic::Toughness => snapshot.and_then(|facts| facts.toughness),
            PaidObjectCharacteristic::ManaValue => snapshot
                .and_then(|facts| facts.mana_value)
                .or_else(|| {
                    if on_departure || on_entry {
                        details.as_ref().and_then(|d| d.mana_value)
                    } else {
                        None
                    }
                })
                .map(|value| {
                    i32::try_from(value).map_err(|_| {
                        invalid_state("event object mana value exceeds signed i32 range")
                    })
                })
                .transpose()?,
        };
        if let Some(value) = from_event {
            return Ok(value);
        }
    }
    Err(invalid_state(
        "event_object_characteristic lacks live state or departure LKI evidence",
    ))
}

/// Read through the exact cast -> entry -> trigger chain. A blink or
/// reanimation is a new occurrence and does not inherit an earlier payment.
fn entry_cast_amount(
    host: &dyn EffectsCoreHost,
    state: &State,
    entry: &StackEntry,
    addon: Option<np_rules_state_data::artifacts::cost::CostSlotId>,
) -> Result<u32, Error> {
    use np_rules_state_data::events::TriggerContext;
    if entry.object.kind != np_rules_state_data::scheduler::StackKind::TriggeredAbility {
        return Err(unsupported("entry payment requires a self-entry trigger"));
    }
    let entry_id = entry.trigger_occurrence
        .ok_or_else(|| invalid_state("entry payment lacks its occurrence"))?.cause;
    let source = match entry.trigger_context {
        TriggerContext::Entry { permanent } => permanent,
        TriggerContext::SubscribedZone { event, subject } if event == entry_id => subject,
        _ => return Err(invalid_state("entry payment has no entering object")),
    };
    let movement = event_at(state, entry_id)
        .ok_or_else(|| invalid_state("entry payment lost its arrival"))?;
    let EventKind::ZoneChanged {
        origin, destination: Zone::Battlefield, from, to: Some(arrived), ..
    } = &movement.kind else { return Err(invalid_state("payment requires battlefield entry")); };
    if *arrived != source || entry.object.source != Some(source) || *origin == Zone::Battlefield {
        return Err(invalid_state("entry payment names a different source"));
    }
    if *origin != Zone::Stack { return Ok(0); }
    let Some(prior) = *from else { return Err(invalid_state("entry payment lost stack identity")); };
    let cast = movement.cause.and_then(|id| event_at(state, id))
        .ok_or_else(|| invalid_state("entry payment lacks its spell cast"))?;
    let EventKind::SpellCast { source: spell, announced_x, addons, .. } = &cast.kind
        else { return Err(invalid_state("entry payment does not refer to a cast")); };
    if *spell != prior || prior.id != source.id || prior.incarnation.checked_add(1) != Some(source.incarnation)
        || cast.id >= movement.id
    {
        return Err(invalid_state("entry payment is not for this spell incarnation"));
    }
    match addon {
        Some(slot) => match addons.as_slice() {
            [chosen] if chosen.slot == slot => Ok(chosen.repetitions),
            _ => Err(invalid_state("multikicker does not match the paid entry slot")),
        },
        None => announced_x.ok_or_else(|| invalid_state("entry X was not announced")),
    }
}

fn paid_addon_magnitude(
    host: &dyn EffectsCoreHost,
    state: &State, catalog: &Catalog, entry: &StackEntry,
    slot: np_rules_state_data::artifacts::cost::CostSlotId,
) -> Result<u32, Error> {
    if entry.object.kind == np_rules_state_data::scheduler::StackKind::TriggeredAbility {
        return entry_cast_amount(host, state, entry, Some(slot));
    }
    let (costs, _) = super::bindings::paid_spell_declaration(host, catalog, entry)?;
    entry.paid_cost.as_ref().ok_or_else(|| invalid_state("missing paid cast"))?
        .checked_addon_count(Some(costs), slot)
}

fn paid_entry_copy_count(host: &dyn EffectsCoreHost, state: &State, entry: &StackEntry) -> Result<u32, Error> {
    use np_rules_state_data::events::TriggerContext;
    let TriggerContext::SubscribedZone { event, .. } = &entry.trigger_context else {
        return Err(invalid_state(
            "paid_entry_copy_count requires a SubscribedZone trigger context",
        ));
    };
    let ev = event_at(state, *event)
        .ok_or_else(|| invalid_state("paid_entry_copy_count event missing from journal"))?;
    let EventKind::ZoneChanged {
        origin: Zone::Stack,
        destination: Zone::Battlefield,
        details: Some(details),
        ..
    } = &ev.kind
    else {
        return Err(invalid_state(
            "paid_entry_copy_count event is not a stack-to-battlefield entry",
        ));
    };
    let receipt = details
        .paid_entry_copy
        .as_ref()
        .ok_or_else(|| invalid_state("paid_entry_copy_count event lacks a paid receipt"))?;
    if receipt.count == 0 {
        return Err(invalid_state(
            "paid_entry_copy_count receipt count must be positive",
        ));
    }
    Ok(receipt.count)
}

fn committed_event_amount(host: &dyn EffectsCoreHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<u32, Error> {
    use np_rules_state_data::events::TriggerContext;
    if let TriggerContext::CombatHits { event, recipient } = entry.trigger_context
        && entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
            .is_some_and(|ability| matches!(&ability.kind,
                np_rules_state_data::artifacts::AbilityKind::Triggered { event }
                    if host.is_trample_damage_cohort(event)))
    {
        if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event) {
            return Err(invalid_state("trample damage total lacks its triggering combat receipt"));
        }
        let amount = host.controlled_trample_damage_total(state, event, entry.object.controller, recipient)
            .map_err(|error| invalid_state(error.to_string()))?;
        return (amount > 0).then_some(amount)
            .ok_or_else(|| invalid_state("trample damage total has no qualifying damage"));
    }
    if let TriggerContext::Discard { event } = entry.trigger_context {
        if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event) {
            return Err(invalid_state("discard count lost its triggering receipt"));
        }
        let Some(EventKind::EffectDiscarded { owner, members, .. }) =
            event_at(state, event).map(|row| &row.kind)
        else {
            return Err(invalid_state("discard count requires a committed batch"));
        };
        if *owner != entry.object.controller || members.is_empty() {
            return Err(invalid_state("discard count differs from the triggering controller"));
        }
        return u32::try_from(members.len()).map_err(|_| invalid_state("discard batch exceeds u32"));
    }
    let event_id = match &entry.trigger_context {
        TriggerContext::Damage { event }
        | TriggerContext::CombatHits { event, .. }
        | TriggerContext::Life { event }
        | TriggerContext::CounterPlaced { event, .. }
        | TriggerContext::CounterRemoved { event, .. }
        | TriggerContext::Delayed { event } => *event,
        TriggerContext::None => {
            entry
                .trigger_occurrence
                .ok_or_else(|| {
                    invalid_state("committed_event_amount requires a triggering occurrence")
                })?
                .cause
        }
        _ => {
            return Err(invalid_state(
                "committed_event_amount triggering context carries no scalar amount",
            ));
        }
    };
    let ev = event_at(state, event_id)
        .ok_or_else(|| invalid_state("committed_event_amount event missing from journal"))?;
    match &ev.kind {
        EventKind::Damage { dealt, .. } => Ok(*dealt),
        EventKind::LifeGained { amount, .. }
        | EventKind::LifeLost { amount, .. }
        | EventKind::CounterPlaced { amount, .. }
        | EventKind::CounterRemoved { amount, .. } => Ok(*amount),
        EventKind::LifeChanged { delta, .. } => Ok(delta.unsigned_abs()),
        _ => Err(invalid_state(
            "committed_event_amount event kind carries no scalar amount",
        )),
    }
}

/// Evaluate a signed `AmountExpr` without clamping negative results (CR 107.1a).
/// Callers requiring a non-negative effect magnitude should call `magnitude`.
fn read_player_battlefield_count(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    seat: SeatId,
    predicate: &ObjectPredicate,
) -> Result<i32, Error> {
    let quantity = QueryQuantity {
        domain: QueryDomain::Battlefield,
        predicate: predicate.clone(),
        reduction: QueryReduction::Count,
    };
    let context = MatchContext { controller: seat, source: entry.object.source };
    let stage = if quantity.needs_completed_stats() {
        ReadStage::Complete
    } else {
        ReadStage::StablePublic
    };
    read_query_raw(host, state, catalog, &quantity, context, stage)?
        .ok_or_else(|| invalid_state("player query lacks current battlefield facts"))
}

/// Snapshot one opponent's loss while the batch still has its original state.
pub fn opponent_life_loss(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    seat: SeatId,
    loss: &np_rules_state_data::artifacts::quantity::OpponentLifeLoss,
) -> Result<u32, Error> {
    use np_rules_state_data::artifacts::quantity::OpponentLifeLoss;

    let player = state.player(seat).map_err(invalid_state)?;
    if !player.in_game || seat == entry.object.controller {
        return Err(invalid_state("opponent life loss requires a live opponent"));
    }
    let amount = match loss {
        OpponentLifeLoss::PermanentCount { predicate } => {
            read_player_battlefield_count(host, state, catalog, entry, seat, predicate)?
        }
        OpponentLifeLoss::NoMatchingPermanent { predicate } => {
            i32::from(read_player_battlefield_count(host, state, catalog, entry, seat, predicate)? == 0)
        }
        OpponentLifeLoss::PoisonThreshold { minimum, loss } => {
            return Ok(if player.poison >= *minimum { *loss } else { 0 });
        }
        OpponentLifeLoss::ActualTurnLoss => read_turn_history(
            host, state, seat, &TurnMetric::LifeLost { scope: ZoneScope::Controller },
        )?.ok_or_else(|| invalid_state("opponent life loss lacks turn history"))?,
        OpponentLifeLoss::DirectAttackers => {
            let quantity = QueryQuantity {
                domain: QueryDomain::CreaturesAttackingController,
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            };
            let context = MatchContext { controller: seat, source: entry.object.source };
            read_query_raw(host, state, catalog, &quantity, context, ReadStage::StablePublic)?
                .ok_or_else(|| invalid_state("opponent life loss lacks combat facts"))?
        }
    };
    u32::try_from(amount).map_err(|_| invalid_state("opponent life loss has a negative amount"))
}

pub fn signed_value(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    expr: &AmountExpr,
) -> Result<i32, Error> {
    signed_value_with_subject(host, state, catalog, entry, expr, None, 0)
}

fn signed_value_with_subject(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    expr: &AmountExpr,
    subject_value: Option<i32>,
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
            let current = host.read_source_stat(state, catalog, source, *characteristic)?;
            current
                .or_else(|| {
                    if *read != ObjectRead::CurrentOrDeparture {
                        return None;
                    }
                    host.departure(state, source)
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
            Ok(snapshot_public_query(host, state, catalog, entry, quantity, *read)?.raw)
        }
        AmountExpr::Captured(BoundAmountRef::PaidRevealedCreature { slot, characteristic }) => {
            let ability = super::resolution_ability(host, catalog, entry)?
                .ok_or_else(|| invalid_state("revealed amount lost its authored spell"))?;
            let Some(np_rules_state_data::artifacts::cost::ObjectCost::RevealCreature { colorless }) =
                ability.costs.as_ref().and_then(|cost| cost.object(*slot))
            else { return Err(invalid_state("revealed amount lost its authored price")); };
            let paid = entry.paid_cost.as_ref().ok_or_else(|| invalid_state("revealed amount lost its paid cast"))?;
            if paid.payer != entry.object.controller || paid.ability != ability.id {
                return Err(invalid_state("revealed amount belongs to a different cast"));
            }
            let [choice] = paid.objects.as_slice()
                else { return Err(invalid_state("revealed amount lost its exact payment")); };
            if choice.slot != *slot || entry.action_announcement.is_none_or(|event| choice.departure_event >= event) {
                return Err(invalid_state("revealed amount requires its pre-announcement payment"));
            }
            let facts = host.revealed_payment_verify(state, paid, *choice, *colorless)?;
            match characteristic {
                PaidObjectCharacteristic::Power => facts.power.ok_or_else(|| invalid_state("revealed creature lacks power")),
                PaidObjectCharacteristic::ManaValue => i32::try_from(facts.mana_value)
                    .map_err(|_| invalid_state("revealed mana value exceeds i32")),
                PaidObjectCharacteristic::Toughness => Err(invalid_state("reveal does not retain toughness")),
            }
        }
        AmountExpr::Captured(BoundAmountRef::PaidObject {
            slot,
            characteristic,
        }) => {
            let (object, receipt) = paid_sacrifice_receipt(host, state, catalog, entry, *slot)?;
            match characteristic {
                PaidObjectCharacteristic::Power | PaidObjectCharacteristic::Toughness => {
                    let stat = match characteristic {
                        PaidObjectCharacteristic::Power => EffectiveStat::Power,
                        PaidObjectCharacteristic::Toughness => EffectiveStat::Toughness,
                        PaidObjectCharacteristic::ManaValue => unreachable!(),
                    };
                    receipt
                        .quantity(&QuantityDemand::SourceStat(stat))
                        .and_then(|seal| seal.value)
                        .or_else(|| {
                            receipt.effective().and_then(|facts| match stat {
                                EffectiveStat::Power => facts.power,
                                EffectiveStat::Toughness => facts.toughness,
                            })
                        })
                        .ok_or_else(|| {
                            invalid_state("paid quantity lacks its pre-sacrifice characteristic")
                        })
                }
                PaidObjectCharacteristic::ManaValue => {
                    let mv = match receipt.effective().and_then(|facts| facts.mana_value) {
                        Some(mv) => Some(mv),
                        None => host.mana_value_of(state, catalog, object)?,
                    };
                    mv.ok_or_else(|| {
                        invalid_state("paid quantity lacks its pre-sacrifice mana value")
                    })
                    .and_then(|value| {
                        i32::try_from(value).map_err(|_| {
                            invalid_state("paid mana value exceeds signed i32 range")
                        })
                    })
                }
            }
        }
        AmountExpr::Captured(BoundAmountRef::AnnouncedX) => {
            let x = super::bindings::paid_announced_x(host, state, catalog, entry)?;
            i32::try_from(x).map_err(|_| invalid_state("X amount exceeds signed i32 range"))
        }
        AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat {
            slot,
            characteristic,
        }) => {
            let departure = super::bindings::prior_zone_target(host, state, entry, usize::from(*slot))?;
            departure
                .quantity(&QuantityDemand::SourceStat(*characteristic))
                .and_then(|sealed| sealed.value)
                .ok_or_else(|| invalid_state("prior zone result has no authorized retained stat"))
        }
        AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
            slot,
            characteristic,
        }) => {
            let target = super::bindings::current_bound_target(state, entry, usize::from(*slot))?
                .ok_or_else(|| invalid_state("bound target is no longer available"))?;
            let Target::Object { object } = target else {
                return Err(invalid_state(
                    "bound target characteristic requires an object target",
                ));
            };
            match characteristic {
                PaidObjectCharacteristic::Power => {
                    host.read_target_stat(state, catalog, object, EffectiveStat::Power)?
                        .ok_or_else(|| invalid_state("bound target lacks current power"))
                }
                PaidObjectCharacteristic::Toughness => {
                    host.read_target_stat(state, catalog, object, EffectiveStat::Toughness)?
                        .ok_or_else(|| invalid_state("bound target lacks current toughness"))
                }
                PaidObjectCharacteristic::ManaValue => {
                    let value = host.mana_value_of(state, catalog, object)?
                        .ok_or_else(|| invalid_state("bound target lacks current mana value"))?;
                    i32::try_from(value)
                        .map_err(|_| invalid_state("target mana value exceeds signed i32 range"))
                }
            }
        }
        AmountExpr::Captured(BoundAmountRef::ReflexiveSacrificedCreaturePower { double_for_subtype }) => {
            let cause = entry.trigger_occurrence.ok_or_else(|| invalid_state("reflexive damage has no payment receipt"))?.cause;
            let source = entry.object.source.ok_or_else(|| invalid_state("reflexive damage has no originating source"))?;
            let ability = entry.object.program.ability.as_deref().ok_or_else(|| invalid_state("reflexive damage has no originating ability"))?;
            let facts = host.occurrence_paid_reflexive_creature_facts(state, cause, entry.object.controller, source, ability)
                .ok_or_else(|| invalid_state("reflexive damage lost its committed sacrifice"))?;
            let multiplier = if matches!(double_for_subtype, Some(np_rules_state_data::artifacts::quantity::SacrificePowerSubtype::Giant))
                && (facts.all_creature_types || facts.subtypes.iter().any(|candidate| candidate.eq_ignore_ascii_case("giant")))
            { 2 } else { 1 };
            facts.power.unwrap_or(0).max(0).checked_mul(multiplier)
                .ok_or_else(|| invalid_state("paid creature damage overflow"))
        }
        AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
            characteristic,
            read,
        }) => event_object_characteristic(host, state, catalog, entry, *characteristic, *read),
        AmountExpr::Captured(BoundAmountRef::GraveyardTargetManaValue) => {
            graveyard_target_value(host, state, catalog, entry)
        }
        AmountExpr::Captured(BoundAmountRef::AnnouncedOpponentsCreatureCount) => {
            announced_opponents_creature_count(host, state, catalog, entry)
        }
        AmountExpr::Captured(BoundAmountRef::ContextCasterSpellsCastThisTurn) => {
            let np_rules_state_data::events::TriggerContext::Cast { spell, caster } = entry.trigger_context else {
                return Err(invalid_state("caster turn count has no committed cast context"));
            };
            let receipt = entry.trigger_occurrence.ok_or_else(|| invalid_state("caster turn count has no cast receipt"))?;
            if !event_at(state, receipt.cause).is_some_and(|row| matches!(row.kind,
                EventKind::SpellCast { source, seat, .. } if source == spell && seat == caster))
            {
                return Err(invalid_state("caster turn count has a different cast receipt"));
            }
            read_turn_history(host, state, caster, &TurnMetric::SpellsCast { scope: ZoneScope::Controller })?
                .ok_or_else(|| invalid_state("cast turn count lacks a live event player"))
        }
        AmountExpr::Captured(BoundAmountRef::TargetPlayerHandCount { slot }) => {
            let target = super::bindings::current_bound_target(state, entry, usize::from(*slot))?
                .ok_or_else(|| invalid_state("bound target is no longer available"))?;
            let Target::Player { seat } = target else {
                return Err(invalid_state(
                    "target_player_hand_count requires a player target",
                ));
            };
            i32::try_from(state.objects_in(seat, Zone::Hand).len())
                .map_err(|_| invalid_state("target player hand count exceeds signed i32 range"))
        }
        AmountExpr::Captured(BoundAmountRef::TargetPlayerGraveyardCount { slot }) => {
            let target = super::bindings::current_bound_target(state, entry, usize::from(*slot))?
                .ok_or_else(|| invalid_state("bound target is no longer available"))?;
            let Target::Player { seat } = target else {
                return Err(invalid_state(
                    "target_player_graveyard_count requires a player target",
                ));
            };
            i32::try_from(state.objects_in(seat, Zone::Graveyard).len()).map_err(|_|
                invalid_state("target player graveyard count exceeds signed i32 range")
            )
        }
        AmountExpr::Captured(BoundAmountRef::ContextPlayerHandCount) => {
            let seat = super::bindings::context_player(state, entry)?;
            i32::try_from(state.objects_in(seat, Zone::Hand).len())
                .map_err(|_| invalid_state("context player hand count exceeds signed i32 range"))
        }
        AmountExpr::Captured(BoundAmountRef::ContextPlayerNoncreatureSpellsCastThisTurn) => {
            let seat = super::bindings::context_player(state, entry)?;
            let mut count = 0i32;
            for row in current_turn_events(host, state)? {
                if let EventKind::SpellCast {
                    seat: cast_seat,
                    facts,
                    ..
                } = &row.kind
                    && *cast_seat == seat
                {
                    let facts = facts.as_ref().ok_or_else(|| {
                        invalid_state(
                            "context_player_noncreature_spells_cast_this_turn requires spell cast facts",
                        )
                    })?;
                    if !facts.has_type(CardType::Creature) {
                        count = count.checked_add(1).ok_or_else(|| {
                            invalid_state("noncreature spell cast count overflow")
                        })?;
                    }
                }
            }
            Ok(count)
        }
        AmountExpr::Captured(BoundAmountRef::ContextPlayerNonattackingCreatures) => {
            let seat = super::bindings::context_player(state, entry)?;
            let mut attacked = BTreeSet::new();
            for row in current_turn_events(host, state)? {
                if let EventKind::Combat(CombatEvent::AttackersDeclared { attackers, .. }) =
                    &row.kind
                {
                    for assignment in attackers {
                        attacked.insert(assignment.attacker);
                    }
                }
            }
            // host characteristic read
            let mut count = 0i32;
            for card in state.battlefield() {
                if card.phased_out || card.controller != seat {
                    continue;
                }
                let obj_ref = card.reference();
                if attacked.contains(&obj_ref) {
                    continue;
                }
                let Some(facts) = host.current_characteristics(state, catalog, obj_ref)? else {
                    continue;
                };
                if facts.has_type(CardType::Creature) {
                    count = count.checked_add(1).ok_or_else(|| {
                        invalid_state("nonattacking creature count overflow")
                    })?;
                }
            }
            Ok(count)
        }
        AmountExpr::ContextPlayerQuery { predicate } => {
            let seat = super::bindings::context_player(state, entry)?;
            read_player_battlefield_count(host, state, catalog, entry, seat, predicate)
        }
        AmountExpr::TargetPlayerBattlefieldCount { slot, predicate } => {
            let target = super::bindings::current_bound_target(state, entry, usize::from(*slot))?;
            let Some(Target::Player { seat }) = target else {
                return Err(invalid_state("public battlefield count lost its exact player target"));
            };
            read_player_battlefield_count(host, state, catalog, entry, seat, predicate)
        }
        AmountExpr::OpponentLifeLoss(_) => Err(unsupported(
            "opponent life loss needs its affected seat from a life-loss batch",
        )),
        AmountExpr::Captured(BoundAmountRef::PaidAddonCount { slot }) => {
            let count = paid_addon_magnitude(host, state, catalog, entry, *slot)?;
            i32::try_from(count)
                .map_err(|_| invalid_state("paid addon quantity exceeds signed i32 range"))
        }
        AmountExpr::Captured(BoundAmountRef::PaidEntryCopyCount) => {
            let count = paid_entry_copy_count(host, state, entry)?;
            i32::try_from(count)
                .map_err(|_| invalid_state("paid_entry_copy_count exceeds signed i32 range"))
        }
        AmountExpr::Captured(BoundAmountRef::CommittedEventAmount) => {
            let amount = committed_event_amount(host, state, catalog, entry)?;
            i32::try_from(amount)
                .map_err(|_| invalid_state("committed_event_amount exceeds signed i32 range"))
        }
        AmountExpr::Captured(BoundAmountRef::CastManaColorCount) => {
            let count = cast_mana_color_count(entry)?;
            i32::try_from(count)
                .map_err(|_| invalid_state("cast_mana_color_count exceeds signed i32 range"))
        }
        AmountExpr::Captured(BoundAmountRef::CastManaSpentTotal) => {
            i32::try_from(cast_mana_spent_total(entry)?)
                .map_err(|_| invalid_state("cast mana total exceeds signed amount range"))
        }
        AmountExpr::Captured(BoundAmountRef::CastSnowManaCount) => {
            i32::try_from(cast_snow_mana_count(state, entry)?)
                .map_err(|_| invalid_state("cast snow amount exceeds signed amount range"))
        }
        AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue) => {
            let mv = committed_cast_mana_value(host, state, entry)?;
            i32::try_from(mv)
                .map_err(|_| invalid_state("committed_cast_mana_value exceeds signed i32 range"))
        }
        AmountExpr::Captured(BoundAmountRef::CommittedCastXValue) => {
            let x = committed_cast_x_value(host, state, entry)?;
            i32::try_from(x)
                .map_err(|_| invalid_state("committed_cast_x_value exceeds signed i32 range"))
        }
        AmountExpr::Captured(BoundAmountRef::CounterTargetManaValue) => {
            let snapshot = entry.counter_target_snapshot.as_ref().filter(|receipt| {
                matches!(entry.object.targets.as_slice(), [np_rules_state_data::wire::Target::Stack { stack }]
                    if *stack == receipt.stack && *stack != entry.id)
            }).ok_or_else(|| {
                invalid_state("counter_target_mana_value lacks the matching stack snapshot")
            })?;
            i32::try_from(snapshot.mana_value).map_err(|_| {
                invalid_state("counter target mana value exceeds signed i32 range")
            })
        }
        AmountExpr::Captured(BoundAmountRef::CounterTargetPaidMana) => {
            let snapshot = entry.counter_target_snapshot.as_ref().ok_or_else(|| {
                invalid_state("counter_target_paid_mana lacks a counter target snapshot")
            })?;
            let paid = snapshot.paid_mana.ok_or_else(|| {
                invalid_state("counter target snapshot lacks paid_mana receipt")
            })?;
            i32::try_from(paid)
                .map_err(|_| invalid_state("counter target paid mana exceeds signed i32 range"))
        }
        AmountExpr::Captured(BoundAmountRef::SourceEntryX) => {
            i32::try_from(entry_cast_amount(host, state, entry, None)?)
                .map_err(|_| invalid_state("entry X exceeds signed amount range"))
        }
        AmountExpr::FractionOfSubject { divisor, rounding } => {
            let subject = subject_value.ok_or_else(|| {
                unsupported("fraction_of_subject requires a subject binding")
            })?;
            eval_fraction_of_subject(*divisor, *rounding, subject)
        }
        AmountExpr::Adjusted { expr, arithmetic } => {
            if arithmetic.is_identity() {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "adjusted amount expression cannot use identity arithmetic",
                ));
            }
            let inner =
                signed_value_with_subject(host, state, catalog, entry, expr, subject_value, depth + 1)?;
            arithmetic.apply(inner)
        }
    }
}

pub fn paid_sacrifice_receipt<'a>(
    host: &dyn EffectsCoreHost,
    state: &'a State,
    catalog: &Catalog,
    entry: &StackEntry,
    slot: np_rules_state_data::artifacts::cost::CostSlotId,
) -> Result<(np_rules_state_data::state::ObjectRef, &'a np_rules_state_data::events::DepartureReceipt), Error> {
    let paid = entry
        .paid_cost
        .as_ref()
        .ok_or_else(|| invalid_state("paid quantity lacks a cost receipt"))?;
    let object = paid
        .object_for_slot(slot)
        .ok_or_else(|| invalid_state("paid quantity lacks its exact object slot"))?;
    let ability = entry.object.program.ability.as_deref()
        .ok_or_else(|| invalid_state("paid quantity lacks an ability"))?;
    let receipt = if matches!(
        host.departure(state, object.object).map(|receipt| &receipt.cause),
        Some(np_rules_state_data::events::DepartureCause::SelectedPaidCost { .. })
    ) {
        // Generalized one-creature sacrifice prices are authenticated
        // by occurrence, not by the legacy PaidCost event shape.
        let cost = super::resolution_ability(host, catalog, entry)?
            .and_then(|ab| ab.costs.as_ref())
            .and_then(|costs| costs.object(slot));
        if paid.payer != entry.object.controller || paid.ability != ability
            || object.tap_paid || object.occurrence != 0
            || !matches!(cost, Some(np_rules_state_data::artifacts::cost::ObjectCost::Selected { term })
                if term.is_sacrifice() && term.count == 1)
            || !paid.declaration.objects.iter().any(|choice|
                choice.slot == slot && choice.occurrence == object.occurrence
                    && choice.object == object.object)
        {
            return Err(invalid_state("paid stat lacks its unique selected sacrifice"));
        }
        host.paid_selected_departure(
            state, object.object, object.departure_event, entry.object.controller,
            ability, slot, object.occurrence, PaidDepartureKind::Sacrifice,
        )
    } else {
        host.paid_departure(
            state, object.object, object.departure_event, entry.object.controller,
            ability, slot, PaidDepartureKind::Sacrifice,
        )
    }.map_err(|error| effect_error(entry, error))?;
    Ok((object.object, receipt))
}

fn sum_source_counters(values: impl IntoIterator<Item = u32>) -> Result<i32, Error> {
    let count = values
        .into_iter()
        .try_fold(0u32, u32::checked_add)
        .ok_or_else(|| invalid_state("source counter quantity exceeds u32 range"))?;
    i32::try_from(count)
        .map_err(|_| invalid_state("source counter quantity exceeds signed i32 range"))
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn characteristic_only_queries_read_in_layers_but_are_refused_as_effect_amounts() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn dungeon_completions_are_personal_and_survive_turn_changes() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn turn_history_counts_typed_spells_and_cards_drawn() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn turn_history_typed_spell_metrics_fail_closed_without_facts() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn announced_x_activation_reads_exact_receipt_and_rejects_mismatches() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn selected_sacrifice_quantity_binds_both_stats_to_one_authenticated_occurrence() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn target_animation_sets_base_before_counters_and_obeys_cleanup() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn target_characteristic_reads_power_toughness_and_mana_value_of_bound_object() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn graveyard_mana_value_survives_only_the_bound_move_and_cause() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn spell_event_turn_count_tracks_the_caster_and_rejects_an_unrelated_occurrence() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn destroy_token_quantity_only_follows_a_sealed_departure() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn target_characteristic_fails_closed_for_non_object_missing_slot_and_departed_target() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn entrant_power_uses_updated_stats_and_rejects_a_changed_event_subject() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn entry_payment_replay_preserves_incarnation_x_and_addon_slots() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn event_object_characteristic_reads_live_and_lki_stats_and_fails_closed() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn target_battlefield_count_resolves_tapped_objects_for_the_bound_player() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn target_player_hand_count_reads_player_hand_and_fails_closed() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn target_player_graveyard_count_reads_player_graveyard_and_fails_closed() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn committed_player_damage_excludes_independent_life_loss_and_other_recipients() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn players_who_discarded_counts_distinct_seats() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn wave4_creature_spells_cast_and_unsupported_amounts_and_scopes() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn fraction_of_subject_rounds_per_cr_107_1a_with_floor() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn snow_cast_count_distinguishes_actual_spent_lots_and_checks_source() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn cast_mana_window_counts_every_paid_unit_and_authenticates_source() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn cast_mana_color_count_counts_distinct_wubrg_colors_only() {}

    #[test]
    fn sum_source_counters_rejects_u32_overflow_instead_of_clamping() {
        assert_eq!(super::sum_source_counters([2, 3, 5]).unwrap(), 10);
        let err = super::sum_source_counters([u32::MAX, 1])
            .expect_err("counter sum exceeding u32::MAX must return an error");
        assert!(format!("{err:?}").contains("source counter quantity exceeds u32 range"));
        let err = super::sum_source_counters([i32::MAX as u32, 1])
            .expect_err("counter sum exceeding i32::MAX must return an error");
        assert!(format!("{err:?}").contains("source counter quantity exceeds signed i32 range"));
    }

}
