//! Committed proof of an alternate fixed payment, before a response can change the board.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use crate::game::artifacts::{
    AbilityDefinition, CardDefinition, CardType, Catalog,
    cast_permissions::{AlternativeCastCondition, FixedAlternatePayment},
};
use crate::game::events::{self, EventId, EventKind, PaidDepartureKind};
use crate::game::layers::CharacteristicFacts;
use crate::game::scheduler::StackEntry;
use crate::game::state::{SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode};
use crate::host::ActionsCastingHost;

/// Recognize only the derived quote for the unique, verified printed alternative.
pub fn quote_payment<'a>(
    printed: &'a CardDefinition,
    quote: &super::cast_costs::CastQuote<'_>,
) -> Option<&'a FixedAlternatePayment> {
    use crate::game::artifacts::cast_permissions::{CastMethod, bound_fixed_alternate};
    if quote.path.method != CastMethod::AlternativeFixedMana
        || quote.path.authority != super::cast_paths::OriginAuthority::AlternateCost
    {
        return None;
    }
    let spell = printed
        .spell_ability()
        .filter(|spell| spell.id == quote.ability.id)?;
    let (_, payment) = bound_fixed_alternate(printed, spell)?;
    (quote.ability.costs.as_ref() == Some(&payment.cost_spec())).then_some(payment)
}

pub fn prepare_land(
    host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    condition: &AlternativeCastCondition,
) -> Result<Option<CharacteristicFacts>, Error> {
    let AlternativeCastCondition::ControlsBasicLandType { subtype } = condition else {
        return Ok(None);
    };
    for card in state
        .battlefield()
        .filter(|card| card.controller == actor && !card.phased_out)
    {
        if let Some(facts) = host.current_characteristics(state, catalog, card.reference())?
            && matches_land(&facts, actor, subtype)
        {
            return Ok(Some(facts));
        }
    }
    Ok(None)
}

fn matches_land(facts: &CharacteristicFacts, actor: SeatId, subtype: &str) -> bool {
    facts.zone == Zone::Battlefield
        && facts.controller == actor
        && facts.has_type(CardType::Land)
        && facts
            .subtypes
            .iter()
            .any(|value| value.eq_ignore_ascii_case(subtype))
}

pub fn validate_receipt(
    host: &dyn ActionsCastingHost,
    state: &State,
    entry: &StackEntry,
    ability: &AbilityDefinition,
    condition: &AlternativeCastCondition,
    payment: &FixedAlternatePayment,
) -> Result<bool, Error> {
    let invalid = |message| Error::new(ErrorCode::InvalidState, message);
    let paid = entry
        .paid_cost
        .as_ref()
        .ok_or_else(|| invalid("fixed alternate payment lacks a receipt"))?;
    let cast = entry
        .action_announcement
        .and_then(|id| events::event_at(state, id))
        .ok_or_else(|| invalid("fixed alternate payment lacks its committed cast"))?;
    let actor = entry.object.controller;
    let spell = entry
        .object
        .source
        .ok_or_else(|| invalid("fixed alternate payment lacks its source"))?;
    let same_time = |event: EventId| {
        host.event_time(state, event)
            .zip(host.event_time(state, cast.id))
            .is_some_and(|(a, b)| {
                a.revision == b.revision && a.step_occurrence == b.step_occurrence
            })
    };
    if !matches!(&cast.kind, EventKind::SpellCast {seat, source, origin: Zone::Hand, ability: key, ..}
        if *seat == actor && *source == spell && key == &ability.id)
    {
        return Err(invalid("fixed alternate payment has a foreign cast"));
    }
    let mut proofs = events::journal(state).iter().filter(|row| row.id < cast.id && matches!(&row.kind,
        EventKind::FixedAlternateAuthorized { seat, source, .. } if *seat == actor && *source == spell));
    let proof = proofs
        .next()
        .ok_or_else(|| invalid("fixed alternate payment has no announcement proof"))?;
    let EventKind::FixedAlternateAuthorized { land, .. } = &proof.kind else {
        unreachable!()
    };
    if proofs.next().is_some() || !same_time(proof.id)
        || !proof.cause.and_then(|id| events::event_at(state, id)).is_some_and(|arrival|
            arrival.id < proof.id && same_time(arrival.id)
                && arrival.kind.matches_cast_arrival(Zone::Hand, paid.announced_source, spell))
        || !match condition {
            AlternativeCastCondition::ControlsBasicLandType { subtype } => land.as_ref().is_some_and(|facts|
                matches_land(facts, actor, subtype) && state.recognized_incarnation(facts.reference)),
            AlternativeCastCondition::Always => land.is_none(),
            _ => false,
        }
    {
        return Err(invalid("fixed alternate condition or cast provenance changed"));
    }
    let amount = match payment {
        FixedAlternatePayment::Life { amount }
        | FixedAlternatePayment::LifeAndHandExile { amount, .. } => *amount,
        FixedAlternatePayment::DiscardIslandAndAnother => 0,
    };
    if amount > 0 {
        let debit = paid
            .activation_price
            .filter(|price| price.option.0 == 0)
            .and_then(|price| price.life_payment)
            .and_then(|id| events::event_at(state, id))
            .ok_or_else(|| invalid("fixed alternate life payment lacks its committed debit"))?;
        if debit.id <= proof.id
            || debit.id >= cast.id
            || debit.cause != proof.cause
            || !same_time(debit.id)
            || !matches!(&debit.kind,
            EventKind::LifeChanged { seat, delta } if *seat == actor && *delta < 0 && delta.unsigned_abs() == amount)
        {
            return Err(invalid(
                "fixed alternate life debit differs from its exact price",
            ));
        }
    }
    match payment {
        FixedAlternatePayment::LifeAndHandExile { color, .. } => {
            let [choice] = paid.objects.as_slice() else {
                return Err(invalid("fixed alternate price needs one hand exile"));
            };
            let departure = host.paid_selected_departure(
                state,
                choice.object,
                choice.departure_event,
                actor,
                &ability.id,
                choice.slot,
                choice.occurrence,
                PaidDepartureKind::Exile,
            )?;
            if choice.tap_paid
                || choice.object.id == spell.id
                || choice.departure_event >= cast.id
                || !same_time(choice.departure_event)
                || departure.before.origin != Zone::Hand
                || departure.before.owner != actor
                || departure.destination != Zone::Exile
                || !departure
                    .effective()
                    .is_some_and(|facts| facts.colors.contains(color))
            {
                return Err(invalid(
                    "fixed alternate exile is not its exact colored hand card",
                ));
            }
        }
        FixedAlternatePayment::DiscardIslandAndAnother => {
            let [island, other] = paid.objects.as_slice() else {
                return Err(invalid("Island discard price needs two distinct cards"));
            };
            if island.object.id == other.object.id
                || island.object.id == spell.id
                || other.object.id == spell.id
                || [island, other].into_iter().any(|choice| {
                    choice.tap_paid
                        || choice.departure_event >= cast.id
                        || !same_time(choice.departure_event)
                })
            {
                return Err(invalid(
                    "Island discard price repeats or changes its selected cards",
                ));
            }
            let receipt = host.paid_selected_departure(
                state,
                island.object,
                island.departure_event,
                actor,
                &ability.id,
                island.slot,
                island.occurrence,
                PaidDepartureKind::Discard,
            )?;
            let another = host.paid_departure(
                state,
                other.object,
                other.departure_event,
                actor,
                &ability.id,
                other.slot,
                PaidDepartureKind::Discard,
            )?;
            if receipt.before.origin != Zone::Hand
                || receipt.before.owner != actor
                || receipt.before.discard_actor != Some(actor)
                || another.before.origin != Zone::Hand
                || another.before.owner != actor
                || another.before.discard_actor != Some(actor)
                || !receipt.effective().is_some_and(|facts| {
                    facts.has_type(CardType::Land)
                        && facts
                            .subtypes
                            .iter()
                            .any(|value| value.eq_ignore_ascii_case("island"))
                })
            {
                return Err(invalid(
                    "Island discard price lacks the authored Island card and another hand card",
                ));
            }
        }
        FixedAlternatePayment::Life { .. } => {}
    }
    Ok(true)
}
