use super::occurrences::discover_life;
use super::{DamageSource, EventError, EventId, EventKind, emit, emit_caused};
use crate::game::artifacts::Catalog;
use crate::game::artifacts::trigger::LifeDirection;
use crate::game::state::{SeatId, State};
use std::collections::BTreeMap;

fn require_live_recipient(
    state: &State,
    seat: SeatId,
    message: &'static str,
) -> Result<(), EventError> {
    if !state.player(seat)?.in_game {
        return Err(EventError::Invalid(message));
    }
    Ok(())
}

fn require_optional_cause(
    state: &State,
    cause: Option<EventId>,
    message: &'static str,
) -> Result<(), EventError> {
    if cause.is_some_and(|event| super::event_at(state, event).is_none()) {
        return Err(EventError::Invalid(message));
    }
    Ok(())
}

fn emit_optional_cause(
    state: &mut State,
    cause: Option<EventId>,
    kind: EventKind,
) -> Result<EventId, EventError> {
    match cause {
        Some(cause) => emit_caused(state, cause, kind),
        None => emit(state, kind),
    }
}

fn stage_life_delta(
    state: &State,
    changes: &mut BTreeMap<SeatId, i64>,
    seat: SeatId,
    delta: i64,
    participant_message: &'static str,
) -> Result<(), EventError> {
    require_live_recipient(state, seat, participant_message)?;
    let entry = changes.entry(seat).or_default();
    *entry = entry
        .checked_add(delta)
        .ok_or(EventError::Invalid("life result overflow"))?;
    Ok(())
}

fn commit_life_deltas(
    state: &mut State,
    changes: BTreeMap<SeatId, i64>,
    delta_overflow_message: &'static str,
) -> Result<(), EventError> {
    let commits = changes
        .into_iter()
        .map(|(seat, delta)| {
            let final_value = i64::from(state.player(seat)?.life) + delta;
            i32::try_from(final_value).map_err(|_| EventError::Invalid("life total overflow"))?;
            Ok((
                seat,
                i32::try_from(delta).map_err(|_| EventError::Invalid(delta_overflow_message))?,
            ))
        })
        .collect::<Result<Vec<_>, EventError>>()?;
    for (seat, delta) in commits {
        if delta != 0 {
            state.add_life(seat, delta)?;
        }
    }
    Ok(())
}

/// Apply a fixed life gain once and publish the actual positive result.
pub fn apply_life_gain(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    amount: u32,
    source: Option<DamageSource>,
) -> Result<(), EventError> {
    if amount == 0 {
        return Ok(());
    }
    let delta =
        i32::try_from(amount).map_err(|_| EventError::Invalid("life gain amount overflow"))?;
    require_live_recipient(state, seat, "life gain recipient has departed")?;
    state.add_life(seat, delta)?;
    publish_gain(state, catalog, seat, amount, source, None)
}

pub(super) fn publish_gain(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    amount: u32,
    source: Option<DamageSource>,
    cause: Option<EventId>,
) -> Result<(), EventError> {
    if amount == 0 {
        return Ok(());
    }
    let event = emit_optional_cause(
        state,
        cause,
        EventKind::LifeGained {
            seat,
            amount,
            source,
        },
    )?;
    discover_life(state, catalog, event, seat, LifeDirection::Gain)?;
    Ok(())
}

pub(super) fn publish_loss(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    amount: u32,
    source: DamageSource,
    cause: EventId,
) -> Result<(), EventError> {
    publish_loss_inner(state, catalog, seat, amount, Some(source), Some(cause))?;
    Ok(())
}

fn publish_loss_inner(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    amount: u32,
    source: Option<DamageSource>,
    cause: Option<EventId>,
) -> Result<Option<EventId>, EventError> {
    if amount == 0 {
        return Ok(None);
    }
    let event = if let (Some(source), Some(cause)) = (source, cause) {
        emit_caused(
            state,
            cause,
            EventKind::LifeLost {
                seat,
                amount,
                source,
            },
        )?
    } else {
        let delta = i32::try_from(-i64::from(amount))
            .map_err(|_| EventError::Invalid("individual life loss overflow"))?;
        emit_optional_cause(state, cause, EventKind::LifeChanged { seat, delta })?
    };
    discover_life(state, catalog, event, seat, LifeDirection::Loss)?;
    Ok(Some(event))
}

/// Returns whether `seat` may pay `amount` life under CR 119.4.
/// A player can always pay 0 life while in the game (CR 119.4b).
pub fn can_pay_life(state: &State, seat: SeatId, amount: u32) -> Result<bool, EventError> {
    let payer = state.player(seat)?;
    if !payer.in_game {
        return Ok(false);
    }
    Ok(amount == 0 || i64::from(payer.life) >= i64::from(amount))
}

/// Lose a fixed amount of life (CR 119.3). Unlike life payment, loss of life
/// may drop a player's life total below 0. Emits a life-loss event and triggers
/// life-loss discovery for positive amounts.
pub fn lose_life(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    amount: u32,
    source: Option<DamageSource>,
    cause: Option<EventId>,
) -> Result<Option<EventId>, EventError> {
    require_optional_cause(state, cause, "life loss has no committed cause")?;
    require_live_recipient(state, seat, "life loss recipient has departed")?;
    if amount == 0 {
        return Ok(None);
    }
    let delta = i32::try_from(-i64::from(amount))
        .map_err(|_| EventError::Invalid("life loss amount overflow"))?;
    let mut changes = BTreeMap::new();
    stage_life_delta(
        state,
        &mut changes,
        seat,
        i64::from(delta),
        "life loss recipient has departed",
    )?;
    commit_life_deltas(state, changes, "life loss amount overflow")?;
    publish_loss_inner(state, catalog, seat, amount, source, cause)
}

/// Stage and commit a batch of simultaneous life losses atomically. Life totals
/// may drop below 0 (CR 119.3). Emits one life-loss event per positive loss leg.
pub fn lose_life_batch(
    state: &mut State,
    catalog: &Catalog,
    losses: &[(SeatId, u32)],
    source: Option<DamageSource>,
    cause: Option<EventId>,
) -> Result<Vec<EventId>, EventError> {
    require_optional_cause(state, cause, "life loss batch has no committed cause")?;
    let mut changes = BTreeMap::new();
    for &(seat, amount) in losses {
        stage_life_delta(
            state,
            &mut changes,
            seat,
            -i64::from(amount),
            "life loss recipient has departed",
        )?;
    }
    commit_life_deltas(state, changes, "life change overflow")?;
    let mut emitted = Vec::new();
    for &(seat, amount) in losses {
        if let Some(event) = publish_loss_inner(state, catalog, seat, amount, source, cause)? {
            emitted.push(event);
        }
    }
    Ok(emitted)
}

/// Pay life under CR 119.4 and publish the corresponding life-loss event
/// (e.g. painlands such as Yavimaya Coast or generic life-payment costs).
pub fn pay_life_with_event(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    amount: u32,
    source: Option<DamageSource>,
    cause: Option<EventId>,
) -> Result<Option<EventId>, EventError> {
    require_optional_cause(state, cause, "life payment has no committed cause")?;
    pay_life(state, seat, amount)?;
    publish_loss_inner(state, catalog, seat, amount, source, cause)
}

#[derive(Clone, Copy, Debug)]
pub enum LifeGainPlan {
    None,
    Fixed { seat: SeatId, amount: u32 },
    ActualLossSum { seat: SeatId },
}

pub struct LifeBatch {
    pub losses: Vec<(SeatId, u32)>,
    pub gain: LifeGainPlan,
    pub source: Option<DamageSource>,
    pub cause: Option<EventId>,
}

/// Stage all affected seats and publish each positive actual change. In the
/// represented profile no admitted rule can replace a life-loss leg. A future
/// replacement owner can supply its actual result before this commit.
pub fn apply_life_batch(
    state: &mut State,
    catalog: &Catalog,
    batch: LifeBatch,
) -> Result<(), EventError> {
    require_optional_cause(state, batch.cause, "life batch has no committed cause")?;
    let mut changes = BTreeMap::new();
    let mut total = 0u32;
    for &(seat, amount) in &batch.losses {
        total = total
            .checked_add(amount)
            .ok_or(EventError::Invalid("life loss total overflow"))?;
        stage_life_delta(
            state,
            &mut changes,
            seat,
            -i64::from(amount),
            "life loss recipient has departed",
        )?;
    }
    let gain = match batch.gain {
        LifeGainPlan::None => None,
        LifeGainPlan::Fixed { seat, amount } => Some((seat, amount)),
        LifeGainPlan::ActualLossSum { seat } => Some((seat, total)),
    };
    if let Some((seat, amount)) = gain {
        stage_life_delta(
            state,
            &mut changes,
            seat,
            i64::from(amount),
            "life gain recipient has departed",
        )?;
    }
    commit_life_deltas(state, changes, "life change overflow")?;
    for (seat, amount) in batch.losses {
        publish_loss_inner(state, catalog, seat, amount, batch.source, batch.cause)?;
    }
    if let Some((seat, amount)) = gain {
        publish_gain(state, catalog, seat, amount, batch.source, batch.cause)?;
    }
    Ok(())
}

/// Pay an actual authorized entry cost. Its loss occurrence is discovered
/// while the permanent has yet to enter and normal priority is still held.
pub(super) fn apply_entry_life_payment(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    amount: u32,
    cause: Option<EventId>,
) -> Result<EventId, EventError> {
    if amount == 0 {
        return Err(EventError::Invalid("cannot pay the actual life cost"));
    }
    pay_life(state, seat, amount)?;
    let event = emit_optional_cause(state, cause, EventKind::EntryLifePaid { seat, amount })?;
    discover_life(state, catalog, event, seat, LifeDirection::Loss)?;
    Ok(event)
}

/// Deduct a life payment from `seat` under CR 119.4. Players cannot pay a
/// positive amount of life they do not have; paying 0 life always succeeds for
/// a living seat (CR 119.4b).
pub fn pay_life(state: &mut State, seat: SeatId, amount: u32) -> Result<(), EventError> {
    let payer = state.player(seat)?;
    if !payer.in_game {
        return Err(EventError::Invalid("cannot pay the actual life cost"));
    }
    if amount == 0 {
        return Ok(());
    }
    let signed = i32::try_from(amount)
        .map_err(|_| EventError::Invalid("life payment amount overflow"))?;
    if payer.life < signed {
        return Err(EventError::Invalid("cannot pay the actual life cost"));
    }
    state.add_life(seat, -signed)?;
    Ok(())
}

pub(crate) fn pay_activation_life(
    state: &mut State,
    catalog: &Catalog,
    payer: SeatId,
    source: crate::game::state::ObjectRef,
    ability: &str,
    amount: u32,
) -> Result<EventId, EventError> {
    let card = state.object(source)?;
    if catalog.schema_version() < 6
        || card.controller != payer
        || card.zone != crate::game::state::Zone::Battlefield
        || !catalog
            .card(&card.definition)
            .is_some_and(|definition| definition.abilities.iter().any(|item| item.id == ability))
    {
        return Err(EventError::Invalid(
            "activation life payment requires its actual current source",
        ));
    }
    if amount == 0 {
        return Err(EventError::Invalid("cannot pay the actual life cost"));
    }
    pay_life(state, payer, amount)?;
    let event = emit(
        state,
        EventKind::ActivationLifePaid {
            seat: payer,
            source,
            ability: ability.to_owned(),
            amount,
        },
    )?;
    discover_life(state, catalog, event, payer, LifeDirection::Loss)?;
    Ok(event)
}
