//! Evaluate typed quantities at the current instruction, with authenticated fallbacks.

use std::collections::{BTreeMap, BTreeSet};

use super::{effect_error, invalid_state};
mod recipient_receipts;

use recipient_receipts::{announced_opponents_creature_count, graveyard_target_value};

use crate::game::artifacts::quantity::{
    AmountArithmetic, AmountExpr, BoundAmountRef, EffectiveStat, MAX_AMOUNT_EXPR_DEPTH,
    ObjectRead, PaidObjectCharacteristic, QueryDomain, QueryQuantity, QueryReduction, RoundingMode,
    TurnMetric, ZoneScope,
};
use crate::game::artifacts::{CardType, Catalog, ObjectPredicate};
use crate::game::combat::CombatEvent;
use crate::game::events::{self, Event, EventKind, PaidDepartureKind, QuantityDemand};
use crate::game::layers::{self, CharacteristicRead, ExtendedReduction, ReadStage};
use crate::game::scheduler::{SchedulerEvent, StackEntry};
use crate::game::state::{SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode, Target};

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

pub(super) fn current_turn_events(state: &State) -> Result<Vec<&Event>, Error> {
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

pub(super) fn read_turn_history(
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
            crate::game::events::controller_tokens_created_this_turn(state, active)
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
            crate::game::events::damage_received_in_turn_rows(turn_rows, active)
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
                            let Some(seat) = events::event_changes(state, row.id)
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
                                    events::event_changes(state, row.id)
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
                    i64::from(events::has_committed_crime_in_turn(state, turn, active))
                }
                ZoneScope::Opponent => i64::from(
                    events::crime_events_in_turn(state, turn, None)
                        .iter()
                        .any(|record| record.actor != active),
                ),
                ZoneScope::AllPlayers => {
                    i64::from(!events::crime_events_in_turn(state, turn, None).is_empty())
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
    state: &State,
    catalog: &Catalog,
    quantity: &QueryQuantity,
    context: layers::MatchContext,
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
        } => read_basic_land_types_wide(state, catalog, context.controller, *scope),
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
            layers::read_quantity(state, catalog, quantity, context, stage)
        }
        QueryDomain::Graveyard { scope }
        | QueryDomain::Exile { scope }
        | QueryDomain::Library { scope }
        | QueryDomain::Hand { scope }
            if quantity.reduction != QueryReduction::Count =>
        {
            read_zone_reduction(state, catalog, quantity, context, stage, *scope)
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
        ) => layers::read_quantity(state, catalog, quantity, context, stage),
        QueryDomain::TurnHistory(metric) => read_turn_history(state, context.controller, metric),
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
                .get(events::counter_name(*counter))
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
            let count = card
                .counters
                .values()
                .copied()
                .fold(0u32, u32::saturating_add);
            i32::try_from(count)
                .map(Some)
                .map_err(|_| invalid_state("source counter quantity exceeds signed i32 range"))
        }
        QueryDomain::SourceStat { characteristic } => {
            let Some(source) = context.source else {
                return Err(invalid_state("source stat quantity has no exact source"));
            };
            layers::read_source_stat(state, catalog, source, *characteristic)
        }
        QueryDomain::ControllerLargestCreatureTypeGroup => {
            quantity.validate()?;
            let count = crate::game::layers::controller_largest_creature_type_group(state, catalog, context.controller)?;
            i32::try_from(count).map(Some).map_err(|_| invalid_state("creature-type maximum exceeds i32"))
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

pub(super) fn uses_target_player_battlefield_count(mut expr: &AmountExpr) -> bool {
    while let AmountExpr::Adjusted { expr: inner, .. } = expr {
        expr = inner;
    }
    matches!(expr, AmountExpr::TargetPlayerBattlefieldCount { slot: 0, .. })
}

/// Return `true` when `expr` contains an `AmountExpr::FractionOfSubject` leaf
/// (directly or wrapped inside `AmountExpr::Adjusted`).
pub(super) fn contains_fraction_of_subject(expr: &AmountExpr) -> bool {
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
pub(super) fn eval_fraction_of_subject(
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
    if entry.object.kind != crate::game::scheduler::StackKind::Spell {
        return Err(invalid_state("cast mana total requires a spell"));
    }
    if entry.is_copy {
        return Ok(0);
    }
    super::bindings::paid_spell_receipt(entry)?.total_mana_spent()
}

/// Read the actual spent portions of snow-source mana, regardless of payment symbol.
fn cast_snow_mana_count(state: &State, entry: &StackEntry) -> Result<u32, Error> {
    if entry.object.kind != crate::game::scheduler::StackKind::Spell {
        return Err(invalid_state("cast snow amount requires a spell"));
    }
    if entry.is_copy {
        return Ok(0);
    }
    let receipt = super::bindings::paid_spell_receipt(entry)?;
    let mut count = 0u32;
    for portion in &receipt.spent_sources {
        let Some(production) = portion.production_event else { continue; };
        let row = events::event_at(state, production)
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
pub(super) fn magnitude_with_subject(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    expr: &AmountExpr,
    subject_value: i32,
) -> Result<u32, Error> {
    if !contains_fraction_of_subject(expr) {
        return magnitude(state, catalog, entry, expr);
    }
    let value = signed_value_with_subject(state, catalog, entry, expr, Some(subject_value), 0)?;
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
    u32::try_from(paid.mana_colors_spent().count())
        .map_err(|_| invalid_state("cast_mana_color_count exceeds u32 range"))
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
            return super::bindings::paid_announced_x(state, catalog, entry);
        }
        AmountExpr::Captured(BoundAmountRef::PaidAddonCount { slot }) => {
            return paid_addon_magnitude(state, catalog, entry, *slot);
        }
        AmountExpr::Captured(BoundAmountRef::PaidEntryCopyCount) => {
            return paid_entry_copy_count(state, entry);
        }
        AmountExpr::Captured(BoundAmountRef::CommittedEventAmount) => {
            return committed_event_amount(state, catalog, entry);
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
        _ => signed_value(state, catalog, entry, expr)?,
    };
    // CR 107.1b: Damage, life magnitude, and token counts use zero for negative results.
    Ok(value.max(0) as u32)
}

/// CR 608.2h: a surviving target (e.g. indestructible) still has current
/// characteristics. Only the exact adjacent destroy-and-create pair seals
/// mana value for the departed incarnation. No other amount gets this fallback.
pub(super) fn token_quantity(
    state: &State, catalog: &Catalog, entry: &StackEntry, expr: &AmountExpr,
) -> Result<u32, Error> {
    if let AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
        slot, characteristic: PaidObjectCharacteristic::ManaValue,
    }) = expr
        && super::bindings::current_bound_target(state, entry, usize::from(*slot))?.is_none()
    {
        let prior = super::bindings::prior_zone_target(state, entry, usize::from(*slot))?;
        return prior.quantity(&QuantityDemand::DestroyedTargetManaValue)
            .and_then(|seal| seal.value)
            .and_then(|value| u32::try_from(value).ok())
            .ok_or_else(|| invalid_state("token amount has no authorized destroy target mana value"));
    }
    magnitude(state, catalog, entry, expr)
}

/// Narrowly typed attacking-token magnitude reader. For `SourceCounter`
/// queries (e.g., Anim Pakal's departed-source LKI case), reads the live
/// battlefield counter if present and phased in, otherwise reads the exact
/// incarnation's departure receipt `counters_before()` or authenticated
/// `object_lki`, distinguishing a missing counter on a verified snapshot (`0`)
/// from absent snapshot evidence (`Err`). All other amount expressions use
/// the ordinary `magnitude` path without broadening general `SourceCounter`.
#[allow(dead_code)]
pub(super) fn magnitude_with_source_counter_lki(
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
                .get(events::counter_name(counter))
                .copied()
                .unwrap_or(0));
        }
        if let Some(counters_before) =
            events::departure(state, source).and_then(|receipt| receipt.counters_before())
        {
            return Ok(counters_before
                .get(events::counter_name(counter))
                .copied()
                .unwrap_or(0));
        }
        if let Ok(lki) = state.object_lki(source) {
            return Ok(lki
                .counters
                .get(events::counter_name(counter))
                .copied()
                .unwrap_or(0));
        }
        return Err(invalid_state(
            "attacking token source counter lacks live state or departure LKI evidence",
        ));
    }
    magnitude(state, catalog, entry, expr)
}

fn committed_cast_x_value(state: &State, entry: &StackEntry) -> Result<u32, Error> {
    use crate::game::events::TriggerContext;
    let TriggerContext::Cast { spell, caster } = entry.trigger_context else {
        return Err(invalid_state(
            "committed_cast_x_value requires a cast trigger context",
        ));
    };
    let receipt = entry.trigger_occurrence.ok_or_else(|| {
        invalid_state("committed_cast_x_value requires a triggering occurrence")
    })?;
    let ev = events::event_at(state, receipt.cause)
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

pub(super) fn committed_cast_mana_value(state: &State, entry: &StackEntry) -> Result<u32, Error> {
    use crate::game::events::TriggerContext;
    let TriggerContext::Cast { spell, caster } = entry.trigger_context else {
        return Err(invalid_state(
            "committed_cast_mana_value requires a cast trigger context",
        ));
    };
    let receipt = entry.trigger_occurrence.ok_or_else(|| {
        invalid_state("committed_cast_mana_value requires a triggering occurrence")
    })?;
    let ev = events::event_at(state, receipt.cause)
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
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    characteristic: PaidObjectCharacteristic,
    read: ObjectRead,
) -> Result<i32, Error> {
    use crate::game::events::TriggerContext;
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
            let donor = events::bound_enlist_donor(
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
        TriggerContext::Tap { event } => match events::event_at(state, event).map(|row| &row.kind) {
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
                layers::read_target_stat(state, catalog, subject, EffectiveStat::Power)?
            }
            PaidObjectCharacteristic::Toughness => {
                layers::read_target_stat(state, catalog, subject, EffectiveStat::Toughness)?
            }
            PaidObjectCharacteristic::ManaValue => {
                layers::predicates::mana_value_of(state, catalog, subject)?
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
    if let Some(receipt) = events::departure(state, subject) {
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
        && let Some(power) = events::journal(state).iter().rev().take_while(|row| row.id > occurrence)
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
        .and_then(|id| events::event_at(state, id))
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
    state: &State,
    entry: &StackEntry,
    addon: Option<crate::game::artifacts::cost::CostSlotId>,
) -> Result<u32, Error> {
    use crate::game::events::TriggerContext;
    if entry.object.kind != crate::game::scheduler::StackKind::TriggeredAbility {
        return Err(unsupported("entry payment requires a self-entry trigger"));
    }
    let entry_id = entry.trigger_occurrence
        .ok_or_else(|| invalid_state("entry payment lacks its occurrence"))?.cause;
    let source = match entry.trigger_context {
        TriggerContext::Entry { permanent } => permanent,
        TriggerContext::SubscribedZone { event, subject } if event == entry_id => subject,
        _ => return Err(invalid_state("entry payment has no entering object")),
    };
    let movement = events::event_at(state, entry_id)
        .ok_or_else(|| invalid_state("entry payment lost its arrival"))?;
    let EventKind::ZoneChanged {
        origin, destination: Zone::Battlefield, from, to: Some(arrived), ..
    } = &movement.kind else { return Err(invalid_state("payment requires battlefield entry")); };
    if *arrived != source || entry.object.source != Some(source) || *origin == Zone::Battlefield {
        return Err(invalid_state("entry payment names a different source"));
    }
    if *origin != Zone::Stack { return Ok(0); }
    let Some(prior) = *from else { return Err(invalid_state("entry payment lost stack identity")); };
    let cast = movement.cause.and_then(|id| events::event_at(state, id))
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
    state: &State, catalog: &Catalog, entry: &StackEntry,
    slot: crate::game::artifacts::cost::CostSlotId,
) -> Result<u32, Error> {
    if entry.object.kind == crate::game::scheduler::StackKind::TriggeredAbility {
        return entry_cast_amount(state, entry, Some(slot));
    }
    let (costs, _) = super::bindings::paid_spell_declaration(catalog, entry)?;
    entry.paid_cost.as_ref().ok_or_else(|| invalid_state("missing paid cast"))?
        .checked_addon_count(Some(costs), slot)
}

fn paid_entry_copy_count(state: &State, entry: &StackEntry) -> Result<u32, Error> {
    use crate::game::events::TriggerContext;
    let TriggerContext::SubscribedZone { event, .. } = &entry.trigger_context else {
        return Err(invalid_state(
            "paid_entry_copy_count requires a SubscribedZone trigger context",
        ));
    };
    let ev = events::event_at(state, *event)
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

fn committed_event_amount(state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<u32, Error> {
    use crate::game::events::TriggerContext;
    if let TriggerContext::CombatHits { event, recipient } = entry.trigger_context
        && entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
            .is_some_and(|ability| matches!(&ability.kind,
                crate::game::artifacts::AbilityKind::Triggered { event }
                    if events::is_trample_damage_cohort(event)))
    {
        if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event) {
            return Err(invalid_state("trample damage total lacks its triggering combat receipt"));
        }
        let amount = events::controlled_trample_damage_total(state, event, entry.object.controller, recipient)
            .map_err(|error| invalid_state(error.to_string()))?;
        return (amount > 0).then_some(amount)
            .ok_or_else(|| invalid_state("trample damage total has no qualifying damage"));
    }
    if let TriggerContext::Discard { event } = entry.trigger_context {
        if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event) {
            return Err(invalid_state("discard count lost its triggering receipt"));
        }
        let Some(EventKind::EffectDiscarded { owner, members, .. }) =
            events::event_at(state, event).map(|row| &row.kind)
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
    let ev = events::event_at(state, event_id)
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
    let context = layers::MatchContext { controller: seat, source: entry.object.source };
    let stage = if quantity.needs_completed_stats() {
        ReadStage::Complete
    } else {
        ReadStage::StablePublic
    };
    read_query_raw(state, catalog, &quantity, context, stage)?
        .ok_or_else(|| invalid_state("player query lacks current battlefield facts"))
}

/// Snapshot one opponent's loss while the batch still has its original state.
pub(super) fn opponent_life_loss(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    seat: SeatId,
    loss: &crate::game::artifacts::quantity::OpponentLifeLoss,
) -> Result<u32, Error> {
    use crate::game::artifacts::quantity::OpponentLifeLoss;

    let player = state.player(seat).map_err(invalid_state)?;
    if !player.in_game || seat == entry.object.controller {
        return Err(invalid_state("opponent life loss requires a live opponent"));
    }
    let amount = match loss {
        OpponentLifeLoss::PermanentCount { predicate } => {
            read_player_battlefield_count(state, catalog, entry, seat, predicate)?
        }
        OpponentLifeLoss::NoMatchingPermanent { predicate } => {
            i32::from(read_player_battlefield_count(state, catalog, entry, seat, predicate)? == 0)
        }
        OpponentLifeLoss::PoisonThreshold { minimum, loss } => {
            return Ok(if player.poison >= *minimum { *loss } else { 0 });
        }
        OpponentLifeLoss::ActualTurnLoss => read_turn_history(
            state, seat, &TurnMetric::LifeLost { scope: ZoneScope::Controller },
        )?.ok_or_else(|| invalid_state("opponent life loss lacks turn history"))?,
        OpponentLifeLoss::DirectAttackers => {
            let quantity = QueryQuantity {
                domain: QueryDomain::CreaturesAttackingController,
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            };
            let context = layers::MatchContext { controller: seat, source: entry.object.source };
            read_query_raw(state, catalog, &quantity, context, ReadStage::StablePublic)?
                .ok_or_else(|| invalid_state("opponent life loss lacks combat facts"))?
        }
    };
    u32::try_from(amount).map_err(|_| invalid_state("opponent life loss has a negative amount"))
}

pub(super) fn signed_value(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    expr: &AmountExpr,
) -> Result<i32, Error> {
    signed_value_with_subject(state, catalog, entry, expr, None, 0)
}

fn signed_value_with_subject(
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
        AmountExpr::Captured(BoundAmountRef::PaidRevealedCreature { slot, characteristic }) => {
            let ability = super::resolution_ability(catalog, entry)?
                .ok_or_else(|| invalid_state("revealed amount lost its authored spell"))?;
            let Some(crate::game::artifacts::cost::ObjectCost::RevealCreature { colorless }) =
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
            let facts = events::revealed_payment::verify(state, paid, *choice, *colorless)?;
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
            let (object, receipt) = paid_sacrifice_receipt(state, catalog, entry, *slot)?;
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
                        None => layers::predicates::mana_value_of(state, catalog, object)?,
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
            let x = super::bindings::paid_announced_x(state, catalog, entry)?;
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
                    layers::read_target_stat(state, catalog, object, EffectiveStat::Power)?
                        .ok_or_else(|| invalid_state("bound target lacks current power"))
                }
                PaidObjectCharacteristic::Toughness => {
                    layers::read_target_stat(state, catalog, object, EffectiveStat::Toughness)?
                        .ok_or_else(|| invalid_state("bound target lacks current toughness"))
                }
                PaidObjectCharacteristic::ManaValue => {
                    let value = layers::predicates::mana_value_of(state, catalog, object)?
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
            let facts = events::occurrences::paid_reflexive_creature_facts(state, cause, entry.object.controller, source, ability)
                .ok_or_else(|| invalid_state("reflexive damage lost its committed sacrifice"))?;
            let multiplier = if matches!(double_for_subtype, Some(crate::game::artifacts::quantity::SacrificePowerSubtype::Giant))
                && (facts.all_creature_types || facts.subtypes.iter().any(|candidate| candidate.eq_ignore_ascii_case("giant")))
            { 2 } else { 1 };
            facts.power.unwrap_or(0).max(0).checked_mul(multiplier)
                .ok_or_else(|| invalid_state("paid creature damage overflow"))
        }
        AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
            characteristic,
            read,
        }) => event_object_characteristic(state, catalog, entry, *characteristic, *read),
        AmountExpr::Captured(BoundAmountRef::GraveyardTargetManaValue) => {
            graveyard_target_value(state, catalog, entry)
        }
        AmountExpr::Captured(BoundAmountRef::AnnouncedOpponentsCreatureCount) => {
            announced_opponents_creature_count(state, catalog, entry)
        }
        AmountExpr::Captured(BoundAmountRef::ContextCasterSpellsCastThisTurn) => {
            let events::TriggerContext::Cast { spell, caster } = entry.trigger_context else {
                return Err(invalid_state("caster turn count has no committed cast context"));
            };
            let receipt = entry.trigger_occurrence.ok_or_else(|| invalid_state("caster turn count has no cast receipt"))?;
            if !events::event_at(state, receipt.cause).is_some_and(|row| matches!(row.kind,
                EventKind::SpellCast { source, seat, .. } if source == spell && seat == caster))
            {
                return Err(invalid_state("caster turn count has a different cast receipt"));
            }
            read_turn_history(state, caster, &TurnMetric::SpellsCast { scope: ZoneScope::Controller })?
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
            for row in current_turn_events(state)? {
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
            for row in current_turn_events(state)? {
                if let EventKind::Combat(CombatEvent::AttackersDeclared { attackers, .. }) =
                    &row.kind
                {
                    for assignment in attackers {
                        attacked.insert(assignment.attacker);
                    }
                }
            }
            let frame = CharacteristicRead::new(state, catalog);
            let mut count = 0i32;
            for card in state.battlefield() {
                if card.phased_out || card.controller != seat {
                    continue;
                }
                let obj_ref = card.reference();
                if attacked.contains(&obj_ref) {
                    continue;
                }
                let Some(facts) = frame.current(obj_ref)? else {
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
            read_player_battlefield_count(state, catalog, entry, seat, predicate)
        }
        AmountExpr::TargetPlayerBattlefieldCount { slot, predicate } => {
            let target = super::bindings::current_bound_target(state, entry, usize::from(*slot))?;
            let Some(Target::Player { seat }) = target else {
                return Err(invalid_state("public battlefield count lost its exact player target"));
            };
            read_player_battlefield_count(state, catalog, entry, seat, predicate)
        }
        AmountExpr::OpponentLifeLoss(_) => Err(unsupported(
            "opponent life loss needs its affected seat from a life-loss batch",
        )),
        AmountExpr::Captured(BoundAmountRef::PaidAddonCount { slot }) => {
            let count = paid_addon_magnitude(state, catalog, entry, *slot)?;
            i32::try_from(count)
                .map_err(|_| invalid_state("paid addon quantity exceeds signed i32 range"))
        }
        AmountExpr::Captured(BoundAmountRef::PaidEntryCopyCount) => {
            let count = paid_entry_copy_count(state, entry)?;
            i32::try_from(count)
                .map_err(|_| invalid_state("paid_entry_copy_count exceeds signed i32 range"))
        }
        AmountExpr::Captured(BoundAmountRef::CommittedEventAmount) => {
            let amount = committed_event_amount(state, catalog, entry)?;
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
            let mv = committed_cast_mana_value(state, entry)?;
            i32::try_from(mv)
                .map_err(|_| invalid_state("committed_cast_mana_value exceeds signed i32 range"))
        }
        AmountExpr::Captured(BoundAmountRef::CommittedCastXValue) => {
            let x = committed_cast_x_value(state, entry)?;
            i32::try_from(x)
                .map_err(|_| invalid_state("committed_cast_x_value exceeds signed i32 range"))
        }
        AmountExpr::Captured(BoundAmountRef::CounterTargetManaValue) => {
            let snapshot = entry.counter_target_snapshot.as_ref().filter(|receipt| {
                matches!(entry.object.targets.as_slice(), [crate::game::wire::Target::Stack { stack }]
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
            i32::try_from(entry_cast_amount(state, entry, None)?)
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
                signed_value_with_subject(state, catalog, entry, expr, subject_value, depth + 1)?;
            arithmetic.apply(inner)
        }
    }
}

pub(super) fn paid_sacrifice_receipt<'a>(
    state: &'a State,
    catalog: &Catalog,
    entry: &StackEntry,
    slot: crate::game::artifacts::cost::CostSlotId,
) -> Result<(crate::game::state::ObjectRef, &'a crate::game::events::DepartureReceipt), Error> {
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
        events::departure(state, object.object).map(|receipt| &receipt.cause),
        Some(events::DepartureCause::SelectedPaidCost { .. })
    ) {
        // Generalized one-creature sacrifice prices are authenticated
        // by occurrence, not by the legacy PaidCost event shape.
        let cost = super::resolution_ability(catalog, entry)?
            .and_then(|ab| ab.costs.as_ref())
            .and_then(|costs| costs.object(slot));
        if paid.payer != entry.object.controller || paid.ability != ability
            || object.tap_paid || object.occurrence != 0
            || !matches!(cost, Some(crate::game::artifacts::cost::ObjectCost::Selected { term })
                if term.is_sacrifice() && term.count == 1)
            || !paid.declaration.objects.iter().any(|choice|
                choice.slot == slot && choice.occurrence == object.occurrence
                    && choice.object == object.object)
        {
            return Err(invalid_state("paid stat lacks its unique selected sacrifice"));
        }
        events::paid_selected_departure(
            state, object.object, object.departure_event, entry.object.controller,
            ability, slot, object.occurrence, PaidDepartureKind::Sacrifice,
        )
    } else {
        events::paid_departure(
            state, object.object, object.departure_event, entry.object.controller,
            ability, slot, PaidDepartureKind::Sacrifice,
        )
    }.map_err(|error| effect_error(entry, error))?;
    Ok((object.object, receipt))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::fixture_catalog_v6;
    use crate::game::layers::CharacteristicFacts;
    use crate::game::state::{Fixture, FixturePlayer, GameConfig, ObjectId, ObjectRef};

    const ALICE: SeatId = SeatId(0);
    const BOB: SeatId = SeatId(1);

    fn turn_history_state() -> State {
        let catalog = fixture_catalog_v6(vec![]).unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-turn-metrics".into(),
                seed: 7,
                first_player: ALICE,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "Alice".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "Bob".into(),
                        life: 40,
                    },
                ],
                cards: vec![],
            },
        )
        .unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = ALICE;
        events::emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::TurnBegan {
                active: ALICE,
                number: 1,
            }),
        )
        .unwrap();
        state
    }

    fn spell_facts(id: u64, controller: SeatId, types: Vec<CardType>) -> CharacteristicFacts {
        CharacteristicFacts {
            reference: ObjectRef {
                id: ObjectId(id),
                incarnation: 1,
            },
            zone: Zone::Stack,
            controller,
            name: format!("Spell {id}"),
            types,
            subtypes: vec![],
            all_creature_types: false,
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            colors: vec![],
            mana_value: Some(1),
            power: None,
            toughness: None,
            keywords: vec![],
            protection: vec![],
            hexproof_from: vec![],
            hexproof_from_qualities: vec![],
            toxic_value: 0,
            declaration_rules: vec![],
            band_qualities: vec![],
        }
    }

    fn emit_cast(
        state: &mut State,
        id: u64,
        seat: SeatId,
        facts: Option<CharacteristicFacts>,
    ) {
        events::emit(
            state,
            EventKind::SpellCast {
                seat,
                source: ObjectRef {
                    id: ObjectId(id),
                    incarnation: 1,
                },
                origin: Zone::Hand,
                ability: format!("spell:{id}"),
                targets: vec![],
                spent: [0; 6],
                spent_sources: vec![],
                kicker_paid: false,
                warped: false,
                evoked: false,
                offering: None,
                announced_x: None,
                addons: vec![],
                default_destination: None,
                facts,
            },
        )
        .unwrap();
    }

    #[test]
    fn characteristic_only_queries_read_in_layers_but_are_refused_as_effect_amounts() {
        use crate::game::artifacts::quantity::OpponentCharacteristicMetric as Metric;
        let state = turn_history_state();
        let catalog = fixture_catalog_v6(vec![]).unwrap();
        let context = layers::MatchContext { controller: ALICE, source: None };
        let make_quantity = |domain| QueryQuantity {
            domain, predicate: ObjectPredicate::default(), reduction: QueryReduction::Count,
        };
        for (metric, value) in [(Metric::LargestHand, 0), (Metric::HalfHighestLifeRoundedUp, 20),
            (Metric::PermanentsOfSourceChosenColor, 0)]
        {
            let quantity = make_quantity(QueryDomain::OpponentCharacteristicValue(metric));
            assert_eq!(layers::read_quantity(&state, &catalog, &quantity, context, ReadStage::StablePublic)
                .unwrap(), Some(value));
            let error = read_query_raw(&state, &catalog, &quantity, context, ReadStage::StablePublic)
                .unwrap_err();
            assert!(error.detail.contains("not an authored effect amount"));
        }
        let life = make_quantity(QueryDomain::ControllerLifeTotal);
        assert_eq!(read_query_raw(&state, &catalog, &life, context, ReadStage::StablePublic)
            .unwrap(), Some(40));
        let sum = |second| make_quantity(QueryDomain::Sum { terms: vec![life.clone(), second] });
        assert_eq!(read_query_raw(&state, &catalog, &sum(life.clone()), context, ReadStage::StablePublic)
            .unwrap(), Some(80));
        let unbound = sum(make_quantity(QueryDomain::OpponentCharacteristicValue(Metric::LargestHand)));
        assert!(read_query_raw(&state, &catalog, &unbound, context, ReadStage::StablePublic).is_err());
    }

    #[test]
    fn dungeon_completions_are_personal_and_survive_turn_changes() {
        let mut state = turn_history_state();
        let metric = TurnMetric::CompletedDungeon { scope: ZoneScope::Controller };
        assert_eq!(read_turn_history(&state, ALICE, &metric).unwrap(), Some(0));
        let mut dungeon = state.take_dungeon_state();
        let journey = dungeon.journey_mut(ALICE);
        journey.completed = 2;
        journey.completed_by_dungeon.insert(crate::game::effects::dungeon::DungeonId::LostMine, 2);
        state.set_dungeon_state(dungeon);
        state.scheduler.turn.number += 1;
        assert_eq!(read_turn_history(&state, ALICE, &metric).unwrap(), Some(1));
        assert_eq!(read_turn_history(&state, BOB, &metric).unwrap(), Some(0));
        assert!(read_turn_history(&state, ALICE,
            &TurnMetric::CompletedDungeon { scope: ZoneScope::Opponent }).is_err());
    }

    #[test]
    fn turn_history_counts_typed_spells_and_cards_drawn() {
        let mut state = turn_history_state();
        // Turn 1 events that must be ignored once turn 2 begins.
        emit_cast(&mut state, 1, ALICE, Some(spell_facts(1, ALICE, vec![CardType::Instant])));
        events::emit(
            &mut state,
            EventKind::CardDrawn {
                seat: ALICE,
                facts: None,
            },
        )
        .unwrap();

        state.scheduler.turn.number = 2;
        state.scheduler.turn.active = BOB;
        events::emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::TurnBegan {
                active: BOB,
                number: 2,
            }),
        )
        .unwrap();

        emit_cast(&mut state, 2, ALICE, Some(spell_facts(2, ALICE, vec![CardType::Creature])));
        emit_cast(&mut state, 3, ALICE, Some(spell_facts(3, ALICE, vec![CardType::Instant])));
        emit_cast(&mut state, 4, ALICE, Some(spell_facts(4, ALICE, vec![CardType::Artifact])));
        emit_cast(&mut state, 5, BOB, Some(spell_facts(5, BOB, vec![CardType::Sorcery])));
        emit_cast(
            &mut state,
            6,
            BOB,
            Some(spell_facts(6, BOB, vec![CardType::Artifact, CardType::Creature])),
        );
        for seat in [ALICE, ALICE, BOB] {
            events::emit(&mut state, EventKind::CardDrawn { seat, facts: None }).unwrap();
        }

        assert_eq!(
            read_turn_history(
                &state,
                ALICE,
                &TurnMetric::NoncreatureSpellsCast {
                    scope: ZoneScope::Controller,
                },
            )
            .unwrap(),
            Some(2)
        );
        assert_eq!(
            read_turn_history(
                &state,
                ALICE,
                &TurnMetric::NoncreatureSpellsCast {
                    scope: ZoneScope::Opponent,
                },
            )
            .unwrap(),
            Some(1)
        );
        assert_eq!(
            read_turn_history(
                &state,
                ALICE,
                &TurnMetric::NoncreatureSpellsCast {
                    scope: ZoneScope::AllPlayers,
                },
            )
            .unwrap(),
            Some(3)
        );
        assert_eq!(
            read_turn_history(
                &state,
                ALICE,
                &TurnMetric::InstantOrSorcerySpellsCast {
                    scope: ZoneScope::Controller,
                },
            )
            .unwrap(),
            Some(1)
        );
        assert_eq!(
            read_turn_history(
                &state,
                ALICE,
                &TurnMetric::InstantOrSorcerySpellsCast {
                    scope: ZoneScope::AllPlayers,
                },
            )
            .unwrap(),
            Some(2)
        );
        assert_eq!(
            read_turn_history(
                &state,
                ALICE,
                &TurnMetric::CardsDrawn {
                    scope: ZoneScope::Controller,
                },
            )
            .unwrap(),
            Some(2)
        );
        assert_eq!(
            read_turn_history(
                &state,
                ALICE,
                &TurnMetric::CardsDrawn {
                    scope: ZoneScope::Opponent,
                },
            )
            .unwrap(),
            Some(1)
        );
        assert_eq!(
            read_turn_history(
                &state,
                ALICE,
                &TurnMetric::CardsDrawn {
                    scope: ZoneScope::AllPlayers,
                },
            )
            .unwrap(),
            Some(3)
        );
    }

    #[test]
    fn turn_history_typed_spell_metrics_fail_closed_without_facts() {
        let mut state = turn_history_state();
        emit_cast(&mut state, 10, ALICE, None);

        assert!(
            read_turn_history(
                &state,
                ALICE,
                &TurnMetric::NoncreatureSpellsCast {
                    scope: ZoneScope::Controller,
                },
            )
            .is_err()
        );
        assert!(
            read_turn_history(
                &state,
                ALICE,
                &TurnMetric::InstantOrSorcerySpellsCast {
                    scope: ZoneScope::Controller,
                },
            )
            .is_err()
        );
    }

    fn target_char_fixture() -> (Catalog, State, ObjectRef) {
        target_char_fixture_with_animation(None)
    }

    fn target_char_fixture_with_animation(
        animation: Option<crate::game::artifacts::Operation>,
    ) -> (Catalog, State, ObjectRef) {
        use crate::game::artifacts::{
            AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, ManaColor, ManaCost,
            Operation,
        };
        use crate::game::state::FixtureCard;

        let pin = "1".repeat(64);
        let spell_id = "99000000-0000-0000-0000-000000000001";
        let creature_id = "99000000-0000-0000-0000-000000000002";
        let catalog = fixture_catalog_v6(vec![
            CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                id: spell_id.into(),
                name: "Test Spell".into(),
                card_types: vec![CardType::Sorcery],
                world: false,
                legendary: false,
                snow: false,
                basic: false,
                token: false,
                subtypes: vec![],
                power: None,
                toughness: None,
                keywords: vec![],
                colors: vec![ManaColor::Green],
                color_identity: vec![ManaColor::Green],
                mana_cost: Some(ManaCost {
                    generic: 1,
                    colored: [0, 0, 0, 0, 1, 0],
                }),
                aura_enchant: None,
                abilities: vec![AbilityDefinition {
                    id: format!("{spell_id}:spell"),
                    kind: AbilityKind::Spell,
                    targets: if animation.is_some() {
                        vec![crate::game::artifacts::TargetRequirement::Creature]
                    } else {
                        Vec::new()
                    },
                    instructions: vec![animation.unwrap_or(Operation::Draw { amount: 1 })],
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                }],
                source: CardProvenance {
                    oracle_source_hash: pin.clone(),
                    rulings_source_hash: pin.clone(),
                    card_program_fingerprint: pin.clone(),
                    commander_legal: true,
                },
                saga_final_chapter: None,
            },
            CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                id: creature_id.into(),
                name: "Target Creature".into(),
                card_types: vec![CardType::Creature],
                world: false,
                legendary: false,
                snow: false,
                basic: false,
                token: false,
                subtypes: vec![],
                power: Some(3),
                toughness: Some(4),
                keywords: vec![],
                colors: vec![ManaColor::Green],
                color_identity: vec![ManaColor::Green],
                mana_cost: Some(ManaCost {
                    generic: 2,
                    colored: [0, 0, 0, 0, 1, 0],
                }),
                aura_enchant: None,
                abilities: vec![AbilityDefinition {
                    id: format!("{creature_id}:spell"),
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
                }],
                source: CardProvenance {
                    oracle_source_hash: pin.clone(),
                    rulings_source_hash: pin.clone(),
                    card_program_fingerprint: pin,
                    commander_legal: true,
                },
                saga_final_chapter: None,
            },
        ])
        .unwrap();
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-target-char".into(),
                seed: 23,
                first_player: ALICE,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "Alice".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "Bob".into(),
                        life: 40,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: creature_id.into(),
                    owner: BOB,
                    controller: BOB,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let target_ref = state.battlefield().next().unwrap().reference();
        (catalog, state, target_ref)
    }

    fn target_char_entry(targets: Vec<Target>) -> StackEntry {
        use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
        use crate::game::state::StackId;

        let spell_id = "99000000-0000-0000-0000-000000000001";
        StackEntry {
            id: StackId(1),
            trigger_context: Default::default(),
            trigger_source_damage: None,
            trigger_occurrence: None,
            public_announcement: None,
            paid_cost: None,
            action_announcement: None,
            note: None,
            previous_effect_result: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            ward_payment: None,
            counter_target_snapshot: None,
            is_copy: false,
            object: StackObject {
                controller: ALICE,
                kind: StackKind::Spell,
                source: None,
                program: ProgramRef {
                    card: spell_id.into(),
                    ability: Some(format!("{spell_id}:spell")),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    #[test]
    fn announced_x_activation_reads_exact_receipt_and_rejects_mismatches() {
        use crate::game::artifacts::cost::{CostDeclaration, PaidCostReceipt};
        use crate::game::scheduler::StackKind;

        let (catalog, state, source) = target_char_fixture();
        let mut card = catalog.card("99000000-0000-0000-0000-000000000002").unwrap().clone();
        let id = format!("{}:ability:ab1", card.id);
        card.abilities.push(serde_json::from_value(serde_json::json!({
            "id":id, "kind":{"kind":"activated","activation":{
                "timing":"priority", "cost":{"mana":{"generic":0,"colored":[0,0,0,0,0,0]},
                    "tap_source":true,"sacrifice_source":false},"result":{"kind":"stack"}
            }},
            "targets":["player"],"instructions":[{"op":"library","instruction":{
                "kind":"mill_amount","amount":{"captured":"announced_x"},"player":{"target":{"slot":0}}
            }}],"costs":{"x_units":2}
        })).unwrap());
        let mut entry = target_char_entry(vec![Target::Player { seat: ALICE }]);
        entry.object.kind = StackKind::ActivatedAbility;
        entry.object.controller = BOB;
        entry.object.source = Some(source);
        entry.object.program.card = card.id.clone();
        entry.object.program.ability = Some(id.clone());
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let operand = AmountExpr::Captured(BoundAmountRef::AnnouncedX);
        let read = |frame: &StackEntry| magnitude(&state, &catalog, frame, &operand);
        assert!(read(&entry).is_err());
        for x in [0u32, 2] {
            entry.paid_cost = Some(PaidCostReceipt {
                payer: BOB, announced_source: source, ability: id.clone(),
                declaration: CostDeclaration { announced_x: Some(x), ..Default::default() },
                mana_spent: [0, 0, 0, 0, 0, 2 * x], spent_sources: vec![],
                default_destination: None, intrinsic_counter_prohibition: false,
                objects: vec![], source_damage: None, source_payment: None, counter: None,
                activation_price: None, granted_play: None,
            });
            assert_eq!(read(&entry).unwrap(), x);
            assert_eq!(signed_value(&state, &catalog, &entry, &operand).unwrap(), x as i32);
            assert!(super::super::bindings::paid_spell_declaration(&catalog, &entry).is_err());
        }
        let mut wrong = entry.clone();
        wrong.paid_cost.as_mut().unwrap().payer = ALICE;
        assert!(read(&wrong).is_err());
        let mut wrong = entry.clone();
        wrong.paid_cost.as_mut().unwrap().announced_source.incarnation += 1;
        assert!(read(&wrong).is_err());
        let mut wrong = entry.clone();
        wrong.object.program.ability = Some("another-ability".into());
        assert!(read(&wrong).is_err());
        entry.paid_cost.as_mut().unwrap().declaration.announced_x = None;
        assert!(read(&entry).is_err());
    }

    #[test]
    fn selected_sacrifice_quantity_binds_both_stats_to_one_authenticated_occurrence() {
        use crate::game::artifacts::cost::{
            CostDeclaration, CostSlotId, CostSpec, ObjectCost, ObjectCostChoice, PaidCostReceipt, PaidObjectCost,
        };
        use crate::game::artifacts::selected_cost::{SelectedCost, SourceRelation};

        let (base, mut state, object) = target_char_fixture();
        let mut entry = target_char_entry(vec![]);
        entry.object.controller = BOB;
        let mut spell = base.card(&entry.object.program.card).unwrap().clone();
        let creature = base.card(&state.object(object).unwrap().definition).unwrap().clone();
        let slot = CostSlotId(0);
        let ability = entry.object.program.ability.clone().unwrap();
        spell.abilities[0].costs = Some(CostSpec {
            objects: vec![ObjectCost::Selected { term: SelectedCost::sacrifice(
                1, SourceRelation::Another, Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                })
            ) }], ..CostSpec::default()
        });
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let announced = state.insert_card(crate::game::state::FixtureCard {
            definition: entry.object.program.card.clone(), owner: BOB, controller: BOB,
            zone: Zone::Hand, tapped: false, commander: false,
        }, crate::game::state::ObjectKind::Card).unwrap();
        entry.object.source = Some(state.move_object(announced, Zone::Stack, Some(BOB)).unwrap());
        let proposal = events::ZoneProposal::for_object(&state, object, Zone::Graveyard, None).unwrap();
        let arrival = events::move_zone_for_cost(
            &mut state, &catalog, proposal,
            events::DepartureCause::SelectedPaidCost {
                payer: BOB, ability: ability.clone(), cost_slot: slot, occurrence: 0,
                operation: PaidDepartureKind::Sacrifice,
            },
            events::DepartureDemand {
                quantities: vec![QuantityDemand::SourceStat(EffectiveStat::Power),
                    QuantityDemand::SourceStat(EffectiveStat::Toughness)],
                ..Default::default()
            },
        ).unwrap();
        entry.paid_cost = Some(PaidCostReceipt {
            payer: BOB, announced_source: announced, ability,
            declaration: CostDeclaration {
                objects: vec![ObjectCostChoice { slot, occurrence: 0, object }], ..Default::default()
            },
            mana_spent: [0; 6], spent_sources: vec![], default_destination: None,
            intrinsic_counter_prohibition: false, objects: vec![PaidObjectCost {
                slot, occurrence: 0, object, departure_event: arrival.event, tap_paid: false,
            }], source_damage: None, source_payment: None, counter: None,
            activation_price: None, granted_play: None,
        });
        let read = |frame: &StackEntry, characteristic| magnitude(&state, &catalog, frame,
            &AmountExpr::Captured(BoundAmountRef::PaidObject { slot, characteristic }));
        let replay: StackEntry = serde_json::from_slice(&serde_json::to_vec(&entry).unwrap()).unwrap();
        assert_eq!(read(&replay, PaidObjectCharacteristic::Power).unwrap(), 3);
        assert_eq!(read(&replay, PaidObjectCharacteristic::Toughness).unwrap(), 4);
        let mut wrong = replay.clone();
        wrong.paid_cost.as_mut().unwrap().objects[0].occurrence = 1;
        assert!(read(&wrong, PaidObjectCharacteristic::Power).is_err());
        let mut wrong = replay;
        wrong.paid_cost.as_mut().unwrap().payer = ALICE;
        assert!(read(&wrong, PaidObjectCharacteristic::Power).is_err());
    }

    #[test]
    fn target_animation_sets_base_before_counters_and_obeys_cleanup() {
        use crate::game::artifacts::{CardType, Operation};
        use crate::game::artifacts::instruction_path::InstructionPath;
        for persistent in [false, true] {
            let operation = Operation::ModifyTargetCharacteristics {
                until_controller_next_turn: false,
                target: 0,
                derived_base: Some(AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                    slot: 0,
                    characteristic: PaidObjectCharacteristic::ManaValue,
                })),
                persistent,
                base_power: None,
                base_toughness: None,
                card_types: Some(vec![CardType::Artifact, CardType::Creature]),
                colors: None,
                subtypes: None,
                keywords: Vec::new(),
                retain_types: true,
                retain_creature_subtypes: true,
                remove_all_abilities: false,
            };
            let (catalog, mut state, object) =
                target_char_fixture_with_animation(Some(operation.clone()));
            state.object_mut(object).unwrap().counters.insert("+1/+1".into(), 1);
            let entry = target_char_entry(vec![Target::Object { object }]);
            super::super::execute_instruction(
                &mut state, &catalog, &entry, &operation, &InstructionPath::flat(0).unwrap(),
            ).unwrap();
            let read = |state: &State| {
                layers::current_characteristics(state, &catalog, object).unwrap().unwrap()
            };
            let changed = read(&state);
            assert_eq!((changed.power, changed.toughness), (Some(4), Some(4)));
            layers::expire_end_of_turn(&mut state);
            let after = read(&state);
            assert_eq!(after.toughness, Some(if persistent { 4 } else { 5 }));
        }
    }

    #[test]
    fn target_characteristic_reads_power_toughness_and_mana_value_of_bound_object() {
        let (catalog, mut state, target_ref) = target_char_fixture();
        let entry = target_char_entry(vec![Target::Object { object: target_ref }]);
        let power = AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
            slot: 0,
            characteristic: PaidObjectCharacteristic::Power,
        });
        let toughness = AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
            slot: 0,
            characteristic: PaidObjectCharacteristic::Toughness,
        });
        let mana_value = AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
            slot: 0,
            characteristic: PaidObjectCharacteristic::ManaValue,
        });

        assert_eq!(signed_value(&state, &catalog, &entry, &power).unwrap(), 3);
        assert_eq!(
            signed_value(&state, &catalog, &entry, &toughness).unwrap(),
            4
        );
        assert_eq!(
            signed_value(&state, &catalog, &entry, &mana_value).unwrap(),
            3
        );

        state
            .object_mut(target_ref)
            .unwrap()
            .counters
            .insert("+1/+1".into(), 1);
        assert_eq!(signed_value(&state, &catalog, &entry, &power).unwrap(), 4);
        assert_eq!(
            signed_value(&state, &catalog, &entry, &toughness).unwrap(),
            5
        );
        assert_eq!(
            signed_value(&state, &catalog, &entry, &mana_value).unwrap(),
            3
        );
    }

    #[test]
    fn graveyard_mana_value_survives_only_the_bound_move_and_cause() {
        for seal in [false, true] {
            let (catalog, mut state, original) = target_char_fixture();
            let grave = state.move_object(original, Zone::Graveyard, None).unwrap();
            let mut entry = target_char_entry(vec![Target::Object { object: grave }]);
            let cause = events::emit(&mut state, EventKind::LifeChanged { seat: ALICE, delta: -1 }).unwrap();
            entry.action_announcement = Some(cause);
            let amount = AmountExpr::Captured(BoundAmountRef::GraveyardTargetManaValue);
            assert_eq!(magnitude(&state, &catalog, &entry, &amount).unwrap(), 3);
            let proposal = events::ZoneProposal::for_object(&state, grave, Zone::Battlefield, Some(ALICE)).unwrap();
            let events::ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
                &state, &catalog, vec![proposal],
                events::ZoneOptions { cause: Some(cause), ..events::ZoneOptions::default() },
            ).unwrap() else { panic!("expected a committed reanimation"); };
            let demand = events::DepartureDemand {
                quantities: if seal { vec![QuantityDemand::GraveyardTargetManaValue] } else { vec![] },
                ..Default::default()
            };
            events::commit_zone_change_with_demands(&mut state, &catalog, draft,
                BTreeMap::from([(grave, demand)])).unwrap();
            let restored: State = serde_json::from_slice(&serde_json::to_vec(&state).unwrap()).unwrap();
            if seal {
                assert_eq!(magnitude(&restored, &catalog, &entry, &amount).unwrap(), 3);
            } else {
                assert!(magnitude(&restored, &catalog, &entry, &amount).is_err());
            }
            entry.action_announcement = None;
            assert!(magnitude(&restored, &catalog, &entry, &amount).is_err());
        }
    }

    #[test]
    fn spell_event_turn_count_tracks_the_caster_and_rejects_an_unrelated_occurrence() {
        let (catalog, mut state, _) = target_char_fixture();
        emit_cast(&mut state, 90, ALICE, None);
        emit_cast(&mut state, 91, BOB, None);
        let trigger = events::journal(&state).last().unwrap().id;
        let spell = ObjectRef { id:ObjectId(91), incarnation:1 };
        let mut entry = event_char_entry(
            events::TriggerContext::Cast { spell, caster: BOB },
            Some(events::TriggerReceiptId { id:events::TriggerId(1), cause:trigger, discovery:None }),
        );
        let amount = AmountExpr::Captured(BoundAmountRef::ContextCasterSpellsCastThisTurn);
        assert_eq!(magnitude(&state, &catalog, &entry, &amount).unwrap(), 1);
        emit_cast(&mut state, 92, ALICE, None);
        emit_cast(&mut state, 93, BOB, None);
        assert_eq!(magnitude(&state, &catalog, &entry, &amount).unwrap(), 2);
        entry.trigger_context = events::TriggerContext::Cast { spell, caster:ALICE };
        assert!(magnitude(&state, &catalog, &entry, &amount).is_err());
    }

    #[test]
    fn destroy_token_quantity_only_follows_a_sealed_departure() {
        use crate::game::artifacts::recipient::RegenerationPolicy;
        let amount = AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
            slot: 0, characteristic: PaidObjectCharacteristic::ManaValue,
        });
        for sealed in [false, true] {
            let (catalog, mut state, object) = target_char_fixture();
            let entry = target_char_entry(vec![Target::Object { object }]);
            assert_eq!(token_quantity(&state, &catalog, &entry, &amount).unwrap(), 3);
            let draft = events::prepare_destructions(&state, &catalog, vec![
                events::DestructionProposal {
                    subject: object, cause: events::DestructionCause::Effect { event: None },
                    regeneration: RegenerationPolicy::Prohibited,
                }
            ], vec![]).unwrap();
            let mut demands = BTreeMap::new();
            if sealed {
                demands.insert(object, events::DepartureDemand {
                    quantities: vec![QuantityDemand::DestroyedTargetManaValue],
                    ..Default::default()
                });
            }
            draft.commit_with_demands(&mut state, &catalog, demands).unwrap();
            assert!(magnitude(&state, &catalog, &entry, &amount).is_err());
            let count = token_quantity(&state, &catalog, &entry, &amount);
            if sealed {
                assert_eq!(count.unwrap(), 3);
                let arrival = state.card(object.id).unwrap().reference();
                assert_ne!(arrival, object);
                state.move_object(arrival, Zone::Battlefield, Some(BOB)).unwrap();
                assert_eq!(token_quantity(&state, &catalog, &entry, &amount).unwrap(), 3);
            } else {
                assert!(count.is_err());
            }
        }
    }

    #[test]
    fn target_characteristic_fails_closed_for_non_object_missing_slot_and_departed_target() {
        let (catalog, mut state, target_ref) = target_char_fixture();
        let power = AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
            slot: 0,
            characteristic: PaidObjectCharacteristic::Power,
        });
        let missing_slot = AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
            slot: 1,
            characteristic: PaidObjectCharacteristic::ManaValue,
        });

        let player_entry = target_char_entry(vec![Target::Player { seat: BOB }]);
        assert!(signed_value(&state, &catalog, &player_entry, &power).is_err());

        let object_entry = target_char_entry(vec![Target::Object { object: target_ref }]);
        assert!(signed_value(&state, &catalog, &object_entry, &missing_slot).is_err());

        state
            .move_object(target_ref, Zone::Graveyard, Some(BOB))
            .unwrap();
        assert!(signed_value(&state, &catalog, &object_entry, &power).is_err());
    }

    fn event_char_entry(
        context: events::TriggerContext,
        occurrence: Option<events::TriggerReceiptId>,
    ) -> StackEntry {
        let mut entry = target_char_entry(Vec::new());
        entry.object.kind = crate::game::scheduler::StackKind::TriggeredAbility;
        entry.trigger_context = context;
        entry.trigger_occurrence = occurrence;
        entry
    }

    #[test]
    fn entrant_power_uses_updated_stats_and_rejects_a_changed_event_subject() {
        use crate::game::artifacts::instruction::EntrantPowerEffect;
        use super::super::resolve_entrant_power;
        let (catalog, mut state, subject) = target_char_fixture();
        let facts = layers::current_characteristics(&state, &catalog, subject).unwrap().unwrap();
        let event = events::emit(&mut state, EventKind::ZoneChanged {
            from: None, origin: Zone::Hand, to: Some(subject), destination: Zone::Battlefield,
            entry: Some(facts), details: None,
        }).unwrap();
        let mut entry = event_char_entry(events::TriggerContext::SubscribedZone { subject, event },
            Some(events::TriggerReceiptId { id: events::TriggerId(1), cause: event, discovery: None }));
        let initial = state.player(BOB).unwrap().life;
        resolve_entrant_power(&mut state, &catalog, &entry,
            EntrantPowerEffect::OpponentLosesStatDifference, Some(Target::Player { seat: BOB })).unwrap();
        assert_eq!(state.player(BOB).unwrap().life, initial - 1);
        state.object_mut(subject).unwrap().counters.insert("+1/+1".into(), 2);
        resolve_entrant_power(&mut state, &catalog, &entry,
            EntrantPowerEffect::CountersEqualPower, None).unwrap();
        assert_eq!(state.object(subject).unwrap().counters["+1/+1"], 7);
        entry.trigger_context = events::TriggerContext::SubscribedZone {
            subject: ObjectRef { incarnation: subject.incarnation + 1, ..subject }, event,
        };
        assert!(resolve_entrant_power(&mut state, &catalog, &entry,
            EntrantPowerEffect::CountersEqualPower, None).is_err());
        assert_eq!(state.object(subject).unwrap().counters["+1/+1"], 7);
    }

    #[test]
    fn entry_payment_replay_preserves_incarnation_x_and_addon_slots() {
        use crate::game::artifacts::cost::{CostSlotId, DeclaredAddon};
        let mut state = turn_history_state();
        let spell = ObjectRef { id:ObjectId(201), incarnation:1 };
        let source = ObjectRef { incarnation:2, ..spell };
        let cast = events::emit(&mut state, EventKind::SpellCast {
            seat:ALICE, source:spell, origin:Zone::Hand, ability:"test:spell".into(),
            targets:vec![], spent:[0;6], spent_sources:vec![], kicker_paid:false, warped:false, evoked:false, offering:None,
            announced_x:Some(4), addons:vec![],
            default_destination:None, facts:None,
        }).unwrap();
        let movement = events::emit_caused(&mut state, cast, EventKind::ZoneChanged {
            from:Some(spell), origin:Zone::Stack, to:Some(source), destination:Zone::Battlefield,
            entry:None, details:None,
        }).unwrap();
        let mut frame = event_char_entry(
            events::TriggerContext::Entry { permanent:source },
            Some(events::TriggerReceiptId { id:events::TriggerId(1), cause:movement, discovery:None }),
        );
        frame.object.source = Some(source);
        let mut replay: StackEntry = serde_json::from_slice(&serde_json::to_vec(&frame).unwrap()).unwrap();
        assert_eq!(entry_cast_amount(&state,&replay,None).unwrap(),4);
        assert!(entry_cast_amount(&state,&replay,Some(CostSlotId(0))).is_err());
        let paid_cast = events::emit(&mut state, EventKind::SpellCast {
            seat:ALICE, source:spell, origin:Zone::Hand, ability:"test:spell".into(),
            targets:vec![], spent:[0;6], spent_sources:vec![], kicker_paid:false, warped:false, evoked:false, offering:None,
            announced_x:None, addons:vec![DeclaredAddon { slot:CostSlotId(0), repetitions:2 }],
            default_destination:None, facts:None,
        }).unwrap();
        let paid_entry = events::emit_caused(&mut state, paid_cast, EventKind::ZoneChanged {
            from:Some(spell), origin:Zone::Stack, to:Some(source), destination:Zone::Battlefield,
            entry:None, details:None,
        }).unwrap();
        replay.trigger_occurrence.as_mut().unwrap().cause = paid_entry;
        assert_eq!(entry_cast_amount(&state,&replay,Some(CostSlotId(0))).unwrap(),2);
        assert!(entry_cast_amount(&state,&replay,Some(CostSlotId(1))).is_err());
        replay.object.source = Some(spell);
        assert!(entry_cast_amount(&state,&replay,None).is_err());
        let arrival = events::emit(&mut state, EventKind::ZoneChanged {
            from:Some(spell),origin:Zone::Graveyard,to:Some(source),destination:Zone::Battlefield,
            entry:None,details:None,
        }).unwrap();
        frame.trigger_occurrence.as_mut().unwrap().cause = arrival;
        assert_eq!(entry_cast_amount(&state,&frame,None).unwrap(),0);
    }

    #[test]
    fn event_object_characteristic_reads_live_and_lki_stats_and_fails_closed() {
        let (catalog, mut state, subject_ref) = target_char_fixture();
        let power = AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
            characteristic: PaidObjectCharacteristic::Power,
            read: ObjectRead::CurrentOrDeparture,
        });
        let toughness = AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
            characteristic: PaidObjectCharacteristic::Toughness,
            read: ObjectRead::CurrentOrDeparture,
        });
        let mana_value = AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
            characteristic: PaidObjectCharacteristic::ManaValue,
            read: ObjectRead::CurrentOrDeparture,
        });
        let current_only_power = AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
            characteristic: PaidObjectCharacteristic::Power,
            read: ObjectRead::Current,
        });

        // No event object in TriggerContext::None fails closed.
        let none_entry = event_char_entry(events::TriggerContext::None, None);
        assert!(signed_value(&state, &catalog, &none_entry, &power).is_err());

        // Live ETB object reads live power/toughness/mana_value (including counters).
        let entry_facts = layers::current_characteristics(&state, &catalog, subject_ref)
            .unwrap()
            .unwrap();
        let enter_details: events::ZoneDetails = serde_json::from_value(serde_json::json!({
            "before": null,
            "token": false,
            "mana_value": 3,
        }))
        .unwrap();
        let enter_event = events::emit(
            &mut state,
            EventKind::ZoneChanged {
                from: None,
                origin: Zone::Hand,
                to: Some(subject_ref),
                destination: Zone::Battlefield,
                entry: Some(entry_facts),
                details: Some(enter_details),
            },
        )
        .unwrap();
        let enter_entry = event_char_entry(
            events::TriggerContext::Entry {
                permanent: subject_ref,
            },
            Some(events::TriggerReceiptId {
                id: events::TriggerId(1),
                cause: enter_event,
                discovery: None,
            }),
        );
        assert_eq!(signed_value(&state, &catalog, &enter_entry, &power).unwrap(), 3);
        assert_eq!(
            signed_value(&state, &catalog, &enter_entry, &toughness).unwrap(),
            4
        );
        assert_eq!(
            signed_value(&state, &catalog, &enter_entry, &mana_value).unwrap(),
            3
        );

        // Live counter pump updates live reads.
        state
            .object_mut(subject_ref)
            .unwrap()
            .counters
            .insert("+1/+1".into(), 2);
        assert_eq!(signed_value(&state, &catalog, &enter_entry, &power).unwrap(), 5);
        assert_eq!(
            signed_value(&state, &catalog, &enter_entry, &toughness).unwrap(),
            6
        );
        assert_eq!(
            signed_value(&state, &catalog, &enter_entry, &mana_value).unwrap(),
            3
        );

        // Death trigger reads final pre-departure LKI from ZoneChanged.details.before.
        let before_facts = layers::current_characteristics(&state, &catalog, subject_ref)
            .unwrap()
            .unwrap();
        let died_ref = state
            .move_object(subject_ref, Zone::Graveyard, Some(BOB))
            .unwrap();
        let die_details: events::ZoneDetails = serde_json::from_value(serde_json::json!({
            "before": before_facts,
            "token": false,
            "mana_value": null,
        }))
        .unwrap();
        let die_event = events::emit(
            &mut state,
            EventKind::ZoneChanged {
                from: Some(subject_ref),
                origin: Zone::Battlefield,
                to: Some(died_ref),
                destination: Zone::Graveyard,
                entry: None,
                details: Some(die_details),
            },
        )
        .unwrap();
        let die_entry = event_char_entry(
            events::TriggerContext::SubscribedZone {
                subject: subject_ref,
                event: die_event,
            },
            Some(events::TriggerReceiptId {
                id: events::TriggerId(2),
                cause: die_event,
                discovery: None,
            }),
        );
        assert_eq!(signed_value(&state, &catalog, &die_entry, &power).unwrap(), 5);
        assert_eq!(
            signed_value(&state, &catalog, &die_entry, &toughness).unwrap(),
            6
        );
        assert_eq!(
            signed_value(&state, &catalog, &die_entry, &mana_value).unwrap(),
            3
        );
        // ObjectRead::Current fails closed after departure.
        assert!(signed_value(&state, &catalog, &die_entry, &current_only_power).is_err());

        // CR 107.1a / 107.1b: negative stats preserve sign in signed_value and clamp to 0 in magnitude.
        let (catalog2, mut state2, neg_ref) = target_char_fixture();
        state2
            .object_mut(neg_ref)
            .unwrap()
            .counters
            .insert("-1/-1".into(), 5);
        let neg_entry = event_char_entry(
            events::TriggerContext::Entry { permanent: neg_ref },
            None,
        );
        assert_eq!(signed_value(&state2, &catalog2, &neg_entry, &power).unwrap(), -2);
        assert_eq!(magnitude(&state2, &catalog2, &neg_entry, &power).unwrap(), 0);
        assert_eq!(
            signed_value(&state2, &catalog2, &neg_entry, &toughness).unwrap(),
            -1
        );
        assert_eq!(
            magnitude(&state2, &catalog2, &neg_entry, &toughness).unwrap(),
            0
        );
    }

    #[test]
    fn target_battlefield_count_resolves_tapped_objects_for_the_bound_player() {
        use crate::game::artifacts::{CardType, ControllerRelation};
        let (catalog, mut state, creature) = target_char_fixture();
        let count = AmountExpr::TargetPlayerBattlefieldCount {
            slot: 0,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                tapped: Some(true),
                ..ObjectPredicate::default()
            },
        };
        let bob = target_char_entry(vec![Target::Player { seat: BOB }]);
        let alice = target_char_entry(vec![Target::Player { seat: ALICE }]);
        assert_eq!(magnitude(&state, &catalog, &bob, &count).unwrap(), 0);
        state.object_mut(creature).unwrap().tapped = true;
        assert_eq!(magnitude(&state, &catalog, &bob, &count).unwrap(), 1);
        assert_eq!(magnitude(&state, &catalog, &alice, &count).unwrap(), 0);
        state.object_mut(creature).unwrap().phased_out = true;
        assert_eq!(magnitude(&state, &catalog, &bob, &count).unwrap(), 0);
        let wrong = target_char_entry(vec![Target::Object { object: creature }]);
        assert!(magnitude(&state, &catalog, &wrong, &count).is_err());
        state.player_mut(BOB).unwrap().in_game = false;
        assert!(magnitude(&state, &catalog, &bob, &count).is_err());
    }

    #[test]
    fn target_player_hand_count_reads_player_hand_and_fails_closed() {
        let (catalog, mut state, target_ref) = target_char_fixture();
        let hand_count = AmountExpr::Captured(BoundAmountRef::TargetPlayerHandCount { slot: 0 });
        let missing_slot = AmountExpr::Captured(BoundAmountRef::TargetPlayerHandCount { slot: 1 });

        let bob_entry = target_char_entry(vec![Target::Player { seat: BOB }]);
        let alice_entry = target_char_entry(vec![Target::Player { seat: ALICE }]);
        assert_eq!(
            signed_value(&state, &catalog, &bob_entry, &hand_count).unwrap(),
            0
        );

        state
            .move_object(target_ref, Zone::Hand, Some(BOB))
            .unwrap();
        assert_eq!(
            signed_value(&state, &catalog, &bob_entry, &hand_count).unwrap(),
            1
        );
        assert_eq!(
            signed_value(&state, &catalog, &alice_entry, &hand_count).unwrap(),
            0
        );

        // Non-player target fails closed.
        let object_entry = target_char_entry(vec![Target::Object { object: target_ref }]);
        assert!(signed_value(&state, &catalog, &object_entry, &hand_count).is_err());

        // Out-of-range target slot fails closed.
        assert!(signed_value(&state, &catalog, &bob_entry, &missing_slot).is_err());
    }

    #[test]
    fn target_player_graveyard_count_reads_player_graveyard_and_fails_closed() {
        let (catalog, mut state, target_ref) = target_char_fixture();
        let gy_count =
            AmountExpr::Captured(BoundAmountRef::TargetPlayerGraveyardCount { slot: 0 });
        let missing_slot =
            AmountExpr::Captured(BoundAmountRef::TargetPlayerGraveyardCount { slot: 1 });

        let bob_entry = target_char_entry(vec![Target::Player { seat: BOB }]);
        let alice_entry = target_char_entry(vec![Target::Player { seat: ALICE }]);
        assert_eq!(
            signed_value(&state, &catalog, &bob_entry, &gy_count).unwrap(),
            0
        );

        state
            .move_object(target_ref, Zone::Graveyard, Some(BOB))
            .unwrap();
        assert_eq!(
            signed_value(&state, &catalog, &bob_entry, &gy_count).unwrap(),
            1
        );
        assert_eq!(
            signed_value(&state, &catalog, &alice_entry, &gy_count).unwrap(),
            0
        );

        let object_entry = target_char_entry(vec![Target::Object { object: target_ref }]);
        assert!(signed_value(&state, &catalog, &object_entry, &gy_count).is_err());
        assert!(signed_value(&state, &catalog, &bob_entry, &missing_slot).is_err());
    }

    #[test]
    fn committed_player_damage_excludes_independent_life_loss_and_other_recipients() {
        let (catalog, mut state, creature) = target_char_fixture();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = ALICE;
        events::emit(&mut state, EventKind::Scheduler(SchedulerEvent::TurnBegan {
            active: ALICE, number: 1,
        })).unwrap();
        events::apply_life_batch(&mut state, &catalog, events::LifeBatch {
            source: None, cause: None, losses: vec![(ALICE, 4)], gain: events::LifeGainPlan::None,
        }).unwrap();
        let source = events::damage_source_for_resolution(&state, &catalog, creature, None)
            .unwrap().unwrap();
        let events::DamageProgress::Complete(draft) = events::prepare_damage_with_catalog(
            &state, &catalog, vec![
                events::DamageProposal { source, target: events::DamageTarget::Player(ALICE), amount: 3, combat: false },
                events::DamageProposal { source, target: events::DamageTarget::Player(BOB), amount: 2, combat: false },
            ],
        ).unwrap() else { panic!("unexpected replacement on the fixture damage") };
        events::commit_damage_with_catalog(&mut state, &catalog, draft).unwrap();
        assert_eq!(read_turn_history(&state, ALICE, &TurnMetric::ControllerDamageReceived).unwrap(), Some(3));
        assert_eq!(read_turn_history(&state, BOB, &TurnMetric::ControllerDamageReceived).unwrap(), Some(2));
        assert_eq!(read_turn_history(&state, ALICE, &TurnMetric::LifeLost { scope: ZoneScope::Controller }).unwrap(), Some(7));
    }

    #[test]
    fn players_who_discarded_counts_distinct_seats() {
        let mut state = turn_history_state();
        assert_eq!(
            read_turn_history(&state, ALICE, &TurnMetric::PlayersWhoDiscarded).unwrap(),
            Some(0)
        );
        events::emit(
            &mut state,
            EventKind::EffectDiscarded {
                actor: ALICE,
                owner: ALICE,
                members: vec![events::EventId(1)],
            },
        )
        .unwrap();
        events::emit(
            &mut state,
            EventKind::EffectDiscarded {
                actor: ALICE,
                owner: ALICE,
                members: vec![events::EventId(2)],
            },
        )
        .unwrap();
        assert_eq!(
            read_turn_history(&state, ALICE, &TurnMetric::PlayersWhoDiscarded).unwrap(),
            Some(1)
        );
        events::emit(
            &mut state,
            EventKind::Cycled {
                seat: BOB,
                source: ObjectRef {
                    id: ObjectId(99),
                    incarnation: 1,
                },
                ability: "cycle:99".into(),
                discard_event: events::EventId(3),
            },
        )
        .unwrap();
        assert_eq!(
            read_turn_history(&state, ALICE, &TurnMetric::PlayersWhoDiscarded).unwrap(),
            Some(2)
        );
    }

    #[test]
    fn wave4_creature_spells_cast_and_unsupported_amounts_and_scopes() {
        let mut state = turn_history_state();
        emit_cast(
            &mut state,
            10,
            ALICE,
            Some(spell_facts(10, ALICE, vec![CardType::Creature])),
        );
        emit_cast(
            &mut state,
            11,
            ALICE,
            Some(spell_facts(11, ALICE, vec![CardType::Instant])),
        );
        emit_cast(
            &mut state,
            12,
            BOB,
            Some(spell_facts(
                12,
                BOB,
                vec![CardType::Artifact, CardType::Creature],
            )),
        );
        assert_eq!(
            read_turn_history(
                &state,
                ALICE,
                &TurnMetric::CreatureSpellsCast {
                    scope: ZoneScope::Controller,
                },
            )
            .unwrap(),
            Some(1)
        );
        assert_eq!(
            read_turn_history(
                &state,
                ALICE,
                &TurnMetric::CreatureSpellsCast {
                    scope: ZoneScope::Opponent,
                },
            )
            .unwrap(),
            Some(1)
        );
        assert_eq!(
            read_turn_history(
                &state,
                ALICE,
                &TurnMetric::CreatureSpellsCast {
                    scope: ZoneScope::AllPlayers,
                },
            )
            .unwrap(),
            Some(2)
        );

        let empty_state = turn_history_state();
        for scope in [ZoneScope::TargetPlayer, ZoneScope::EachPlayer] {
            let err = read_turn_history(
                &empty_state,
                ALICE,
                &TurnMetric::CreatureSpellsCast { scope },
            )
            .unwrap_err();
            assert_eq!(err.code, ErrorCode::UnsupportedCapability);
            let err = scoped_seats(&empty_state, ALICE, scope).unwrap_err();
            assert_eq!(err.code, ErrorCode::UnsupportedCapability);
        }

        let (catalog, state, target_ref) = target_char_fixture();
        let entry = target_char_entry(vec![Target::Object { object: target_ref }]);
        let entry_x = AmountExpr::Captured(BoundAmountRef::SourceEntryX);
        let err = signed_value(&state, &catalog, &entry, &entry_x).unwrap_err();
        assert_eq!(err.code, ErrorCode::UnsupportedCapability);

        let frac = AmountExpr::FractionOfSubject {
            divisor: 2,
            rounding: RoundingMode::Down,
        };
        let err = signed_value(&state, &catalog, &entry, &frac).unwrap_err();
        assert_eq!(err.code, ErrorCode::UnsupportedCapability);
    }

    #[test]
    fn fraction_of_subject_rounds_per_cr_107_1a_with_floor() {
        let (catalog, state, target_ref) = target_char_fixture();
        let entry = target_char_entry(vec![Target::Object { object: target_ref }]);
        let half_up = AmountExpr::FractionOfSubject {
            divisor: 2,
            rounding: RoundingMode::Up,
        };
        let half_down = AmountExpr::FractionOfSubject {
            divisor: 2,
            rounding: RoundingMode::Down,
        };
        for (subject, expected_up, expected_down) in [
            (0, 0, 0),
            (1, 1, 0),
            (2, 1, 1),
            (3, 2, 1),
            (39, 20, 19),
            (40, 20, 20),
            (-1, 0, 0),
            (-5, 0, 0),
        ] {
            assert_eq!(
                magnitude_with_subject(&state, &catalog, &entry, &half_up, subject).unwrap(),
                expected_up,
                "half_up({subject})"
            );
            assert_eq!(
                magnitude_with_subject(&state, &catalog, &entry, &half_down, subject).unwrap(),
                expected_down,
                "half_down({subject})"
            );
        }
        assert_eq!(eval_fraction_of_subject(2, RoundingMode::Up, -1).unwrap(), 0);
        assert_eq!(
            eval_fraction_of_subject(2, RoundingMode::Down, -1).unwrap(),
            -1
        );
        assert_eq!(eval_fraction_of_subject(3, RoundingMode::Up, 4).unwrap(), 2);
        assert_eq!(
            eval_fraction_of_subject(3, RoundingMode::Down, 4).unwrap(),
            1
        );
        assert_eq!(
            eval_fraction_of_subject(0, RoundingMode::Down, 4)
                .unwrap_err()
                .code,
            ErrorCode::InvalidArtifact
        );
        assert_eq!(
            eval_fraction_of_subject(1, RoundingMode::Up, 4)
                .unwrap_err()
                .code,
            ErrorCode::InvalidArtifact
        );
        assert_eq!(
            magnitude_with_subject(&state, &catalog, &entry, &AmountExpr::Fixed(5), 11).unwrap(),
            5
        );
    }

    #[test]
    fn snow_cast_count_distinguishes_actual_spent_lots_and_checks_source() {
        use crate::game::artifacts::cost::{CostDeclaration, PaidCostReceipt};
        use crate::game::state::{ObjectId, SpentManaPortion};
        let (catalog, mut state, _) = target_char_fixture();
        let mut entry = target_char_entry(vec![]);
        let source = ObjectRef { id: ObjectId(99), incarnation: 1 };
        let provider = ObjectRef { id: ObjectId(100), incarnation: 0 };
        entry.object.source = Some(source);
        let produce = |state: &mut State, snow| {
            events::emit(state, EventKind::ManaProduced {
                seat: ALICE, source: provider, ability: "mana".into(),
                bundle: [0, 0, 0, 2, 0, 0], input_spent: None, restriction: None,
                snow, treasure: false,
            }).unwrap()
        };
        let ordinary = produce(&mut state, false);
        let snow = produce(&mut state, true);
        entry.paid_cost = Some(PaidCostReceipt {
            payer: ALICE, announced_source: ObjectRef { incarnation: 0, ..source },
            ability: entry.object.program.ability.clone().unwrap(),
            declaration: CostDeclaration::default(), mana_spent: [0, 0, 0, 3, 0, 0],
            spent_sources: vec![
                SpentManaPortion { source: provider, production_event: Some(ordinary), amounts: [0, 0, 0, 1, 0, 0] },
                SpentManaPortion { source: provider, production_event: Some(snow), amounts: [0, 0, 0, 2, 0, 0] },
            ],
            default_destination: None, intrinsic_counter_prohibition: false,
            objects: vec![], source_damage: None, source_payment: None,
            counter: None, activation_price: None, granted_play: None,
        });
        let amount = AmountExpr::Captured(BoundAmountRef::CastSnowManaCount);
        assert_eq!(magnitude(&state, &catalog, &entry, &amount).unwrap(), 2);
        entry.paid_cost.as_mut().unwrap().spent_sources[1].source = source;
        assert!(magnitude(&state, &catalog, &entry, &amount).is_err());
        entry.is_copy = true;
        assert_eq!(magnitude(&state, &catalog, &entry, &amount).unwrap(), 0);
    }

    #[test]
    fn cast_mana_window_counts_every_paid_unit_and_authenticates_source() {
        use crate::game::artifacts::cost::{CostDeclaration, PaidCostReceipt};
        use crate::game::state::ObjectId;

        let (catalog, state, _) = target_char_fixture();
        let expr = AmountExpr::Captured(BoundAmountRef::CastManaSpentTotal);
        let mut entry = target_char_entry(vec![]);
        let source = ObjectRef { id: ObjectId(99), incarnation: 1 };
        entry.object.source = Some(source);
        assert!(magnitude(&state, &catalog, &entry, &expr).is_err());
        entry.paid_cost = Some(PaidCostReceipt {
            payer: ALICE,
            announced_source: ObjectRef { incarnation: 0, ..source },
            ability: entry.object.program.ability.clone().unwrap(),
            declaration: CostDeclaration::default(),
            mana_spent: [0, 2, 0, 0, 0, 5],
            spent_sources: Vec::new(),
            default_destination: None,
            intrinsic_counter_prohibition: false,
            objects: Vec::new(),
            source_damage: None,
            source_payment: None,
            counter: None,
            activation_price: None,
            granted_play: None,
        });
        assert_eq!(magnitude(&state, &catalog, &entry, &expr).unwrap(), 7);
        entry.paid_cost.as_mut().unwrap().announced_source.incarnation = 2;
        assert!(magnitude(&state, &catalog, &entry, &expr).is_err());
        entry.is_copy = true;
        assert_eq!(magnitude(&state, &catalog, &entry, &expr).unwrap(), 0);
    }

    #[test]
    fn cast_mana_color_count_counts_distinct_wubrg_colors_only() {
        use crate::game::artifacts::cost::{CostDeclaration, PaidCostReceipt};
        use crate::game::state::ObjectId;

        let (catalog, state, target_ref) = target_char_fixture();
        let expr = AmountExpr::Captured(BoundAmountRef::CastManaColorCount);

        let make_entry = |mana_spent: [u32; 6], is_copy: bool, has_receipt: bool| {
            let mut e = target_char_entry(vec![Target::Object { object: target_ref }]);
            e.is_copy = is_copy;
            e.paid_cost = has_receipt.then(|| PaidCostReceipt {
                payer: ALICE,
                announced_source: ObjectRef {
                    id: ObjectId(99),
                    incarnation: 0,
                },
                ability: "99000000-0000-0000-0000-000000000001:spell".into(),
                declaration: CostDeclaration::default(),
                mana_spent,
                spent_sources: Vec::new(),
                default_destination: None,
                intrinsic_counter_prohibition: false,
                objects: Vec::new(),
                source_damage: None,
                source_payment: None,
                counter: None,
                activation_price: None,
                granted_play: None,
            });
            e
        };

        // Cast without paying mana cost -> 0 colors.
        assert_eq!(magnitude(&state, &catalog, &make_entry([0; 6], false, true), &expr).unwrap(), 0);
        // {0}{U}{U} -> 1 color (Blue).
        assert_eq!(
            magnitude(&state, &catalog, &make_entry([0, 2, 0, 0, 0, 0], false, true), &expr).unwrap(),
            1
        );
        // {C}{U}{U} -> colorless excluded per CR 105.4 -> 1 color.
        assert_eq!(
            magnitude(&state, &catalog, &make_entry([0, 2, 0, 0, 0, 1], false, true), &expr).unwrap(),
            1
        );
        // {W}{U}{U} -> 2 colors.
        assert_eq!(
            magnitude(&state, &catalog, &make_entry([1, 2, 0, 0, 0, 0], false, true), &expr).unwrap(),
            2
        );
        // {W}{U}{U}{B}{R}{G} + {C} -> 5 colors.
        assert_eq!(
            magnitude(&state, &catalog, &make_entry([1, 2, 1, 1, 1, 3], false, true), &expr).unwrap(),
            5
        );
        assert_eq!(
            signed_value(&state, &catalog, &make_entry([1, 2, 0, 1, 0, 0], false, true), &expr).unwrap(),
            3
        );
        // Copy of a spell had no mana spent to cast it (CR 707.10) -> 0.
        assert_eq!(
            magnitude(&state, &catalog, &make_entry([1, 1, 1, 1, 1, 0], true, false), &expr).unwrap(),
            0
        );
        // Non-copy without a paid cost receipt fails closed.
        assert!(magnitude(&state, &catalog, &make_entry([0; 6], false, false), &expr).is_err());
    }
}
