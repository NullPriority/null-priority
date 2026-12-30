//! Announcement-time activation prerequisites and exact source counter payment.

use crate::game::artifacts::activation_requirements::{
    ActivationRequirements, PaidCounterCost, SourceCounterCost,
};
use crate::game::artifacts::cost::CostSlotId;
use crate::game::artifacts::{AbilityId, Catalog};
use crate::game::events::{
    PaidCounterRemoval, commit_counters, counter_name, prepare_counter_payment,
};
use crate::game::layers::{MatchContext, public_condition_holds};
use crate::game::state::{Card, ObjectRef, SeatId, State};
use crate::game::wire::{Error, ErrorCode};

pub(super) fn holds(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: &Card,
    requirements: &ActivationRequirements,
) -> Result<bool, Error> {
    if let Some(cost) = requirements.source_counter {
        let current = source
            .counters
            .get(counter_name(cost.counter))
            .copied()
            .unwrap_or_default();
        if current < cost.amount {
            return Ok(false);
        }
    }
    let Some(condition) = &requirements.condition else {
        return Ok(true);
    };
    public_condition_holds(
        state,
        catalog,
        condition,
        MatchContext {
            controller: actor,
            source: Some(source.reference()),
        },
        None,
    )
}

pub(super) fn pay_source_counter(
    state: &mut State,
    actor: SeatId,
    source: ObjectRef,
    ability: &AbilityId,
    price: Option<SourceCounterCost>,
) -> Result<Option<PaidCounterCost>, Error> {
    let Some(price) = price else {
        return Ok(None);
    };
    let exact = prepare_counter_payment(
        state,
        &PaidCounterRemoval {
            payer: actor,
            ability: ability.clone(),
            slot: CostSlotId::SOURCE,
            subject: source,
            counter: price.counter,
            amount: price.amount,
        },
    )?;
    let results = commit_counters(state, exact)?;
    let [actual] = results.as_slice() else {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "Exact counter payment did not publish a removal receipt",
        ));
    };
    Ok(Some(PaidCounterCost {
        object: source,
        counter: price.counter,
        amount: price.amount,
        removal: actual.event,
    }))
}
