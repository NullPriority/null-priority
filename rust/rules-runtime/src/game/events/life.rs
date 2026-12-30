use super::occurrences::discover_life;
use super::{DamageSource, EventError, EventId, EventKind, emit, emit_caused};
use crate::game::artifacts::Catalog;
use crate::game::artifacts::trigger::LifeDirection;
use crate::game::state::{SeatId, State};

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
    if !state.player(seat)?.in_game {
        return Err(EventError::Invalid("life gain recipient has departed"));
    }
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
    let kind = EventKind::LifeGained {
        seat,
        amount,
        source,
    };
    let event = match cause {
        Some(cause) => emit_caused(state, cause, kind)?,
        None => emit(state, kind)?,
    };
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
    if amount == 0 {
        return Ok(());
    }
    let event = emit_caused(
        state,
        cause,
        EventKind::LifeLost {
            seat,
            amount,
            source,
        },
    )?;
    discover_life(state, catalog, event, seat, LifeDirection::Loss)?;
    Ok(())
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
    if batch
        .cause
        .is_some_and(|event| super::event_at(state, event).is_none())
    {
        return Err(EventError::Invalid("life batch has no committed cause"));
    }
    let mut changes = std::collections::BTreeMap::<SeatId, i64>::new();
    let mut total = 0u32;
    for &(seat, amount) in &batch.losses {
        if !state.player(seat)?.in_game {
            return Err(EventError::Invalid("life loss recipient has departed"));
        }
        total = total
            .checked_add(amount)
            .ok_or(EventError::Invalid("life loss total overflow"))?;
        let delta = changes.entry(seat).or_default();
        *delta = delta
            .checked_sub(i64::from(amount))
            .ok_or(EventError::Invalid("life result overflow"))?;
    }
    let gain = match batch.gain {
        LifeGainPlan::None => None,
        LifeGainPlan::Fixed { seat, amount } => Some((seat, amount)),
        LifeGainPlan::ActualLossSum { seat } => Some((seat, total)),
    };
    if let Some((seat, amount)) = gain {
        if !state.player(seat)?.in_game {
            return Err(EventError::Invalid("life gain recipient has departed"));
        }
        let delta = changes.entry(seat).or_default();
        *delta = delta
            .checked_add(i64::from(amount))
            .ok_or(EventError::Invalid("life result overflow"))?;
    }
    let commits = changes
        .into_iter()
        .map(|(seat, delta)| {
            let final_value = i64::from(state.player(seat)?.life) + delta;
            i32::try_from(final_value).map_err(|_| EventError::Invalid("life total overflow"))?;
            Ok((
                seat,
                i32::try_from(delta).map_err(|_| EventError::Invalid("life change overflow"))?,
            ))
        })
        .collect::<Result<Vec<_>, EventError>>()?;
    for (seat, delta) in commits {
        if delta != 0 {
            state.add_life(seat, delta)?;
        }
    }
    for (seat, amount) in batch.losses {
        if amount == 0 {
            continue;
        }
        if let (Some(source), Some(cause)) = (batch.source, batch.cause) {
            publish_loss(state, catalog, seat, amount, source, cause)?;
        } else {
            let delta = i32::try_from(-i64::from(amount))
                .map_err(|_| EventError::Invalid("individual life loss overflow"))?;
            let kind = EventKind::LifeChanged { seat, delta };
            let event = match batch.cause {
                Some(cause) => emit_caused(state, cause, kind)?,
                None => emit(state, kind)?,
            };
            discover_life(state, catalog, event, seat, LifeDirection::Loss)?;
        }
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
    pay_life(state,seat,amount)?;
    let kind = EventKind::EntryLifePaid { seat, amount };
    let event = match cause {
        Some(cause) => emit_caused(state, cause, kind)?,
        None => emit(state, kind)?,
    };
    discover_life(state, catalog, event, seat, LifeDirection::Loss)?;
    Ok(event)
}

fn pay_life(state:&mut State,seat:SeatId,amount:u32)->Result<(),EventError> {
    let signed=i32::try_from(amount).map_err(|_|EventError::Invalid("life payment amount overflow"))?;
    let payer=state.player(seat)?;
    if !payer.in_game || amount==0 || payer.life<signed {return Err(EventError::Invalid("cannot pay the actual life cost"));}
    state.add_life(seat,-signed)?;
    Ok(())
}

pub(crate) fn pay_activation_life(
    state:&mut State,catalog:&Catalog,payer:SeatId,source:crate::game::state::ObjectRef,ability:&str,amount:u32,
)->Result<EventId,EventError> {
    let card=state.object(source)?;
    if catalog.schema_version()<6 || card.controller!=payer || card.zone!=crate::game::state::Zone::Battlefield
        || !catalog.card(&card.definition).is_some_and(|definition|definition.abilities.iter().any(|item|item.id==ability)) {
        return Err(EventError::Invalid("activation life payment requires its actual current source"));
    }
    pay_life(state,payer,amount)?;
    let event=emit(state,EventKind::ActivationLifePaid{seat:payer,source,ability:ability.to_owned(),amount})?;
    discover_life(state,catalog,event,payer,LifeDirection::Loss)?;
    Ok(event)
}
