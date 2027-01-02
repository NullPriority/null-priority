//! CR 702.48 Offering declaration and committed sacrifice witness.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use crate::game::actions::{object_payment, reject};
use crate::game::artifacts::cast_permissions::offering_subtype;
use crate::game::artifacts::cost::{CostSlotId, PaidCostReceipt};
use crate::game::artifacts::{AbilityDefinition, CardDefinition, Catalog, ManaCost};
use crate::game::events::{self, EventKind, PaidDepartureKind};
use crate::game::layers::CharacteristicRead;
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{ChoiceValue, Error, ErrorCode, Offer};
use crate::host::ActionsPaymentHost;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Choice {
    pub subject: ObjectRef,
    pub credit: ManaCost,
}

pub fn choices(
    host: &dyn ActionsPaymentHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    ability: &AbilityDefinition,
) -> Result<Vec<Choice>, Error> {
    let spec = ability
        .costs
        .as_ref()
        .ok_or_else(|| reject("Offering is missing its sacrifice"))?;
    let frame = CharacteristicRead::new(host, state, catalog);
    let Some(slots) = object_payment::offer_slots(&frame, actor, source, spec)? else {
        return Ok(Vec::new());
    };
    let [slot] = slots.as_slice() else {
        return Err(reject("Offering requires one sacrifice slot"));
    };
    let mut choices = Vec::new();
    for candidate in &slot.options {
        let ChoiceValue::CostObject { object } = candidate else {
            return Err(reject("Offering requires an exact sacrifice object"));
        };
        if let Some(credit) = host.current_fixed_mana_cost(state, catalog, state.object(*object)?)? {
            choices.push(Choice {
                subject: *object,
                credit,
            });
        }
    }
    Ok(choices)
}

pub fn matches_offer(offer: &Offer, subject: ObjectRef) -> bool {
    let slot_id = object_payment::slot_name(CostSlotId(0));
    offer.choices.iter().any(|slot| {
        slot.id == slot_id
            && slot.min == 1
            && slot.max == 1
            && slot.options == [ChoiceValue::CostObject { object: subject }]
    })
}

pub fn validate_receipt(
    host: &dyn ActionsPaymentHost,
    state: &State,
    entry: &StackEntry,
    printed: &CardDefinition,
    ability: &AbilityDefinition,
    paid: Option<&PaidCostReceipt>,
    source: ObjectRef,
    actor: SeatId,
) -> Result<bool, Error> {
    let invalid = |reason| Error::new(ErrorCode::InvalidState, reason);
    let subtype =
        offering_subtype(printed).ok_or_else(|| invalid("Offering lacks its printed price"))?;
    let paid = paid.ok_or_else(|| invalid("Offering lacks its paid receipt"))?;
    let [choice] = paid.objects.as_slice() else {
        return Err(invalid("Offering needs one exact paid sacrifice"));
    };
    let event = entry
        .action_announcement
        .and_then(|id| events::event_at(state, id))
        .ok_or_else(|| invalid("Offering lacks its cast occurrence"))?;
    let EventKind::SpellCast {
        offering: Some(proof),
        seat,
        origin: Zone::Hand,
        source: announced,
        ability: announced_ability,
        spent,
        ..
    } = &event.kind
    else {
        return Err(invalid("Offering lacks its locked cast price"));
    };
    let departure = host.paid_selected_departure(
        state,
        choice.object,
        choice.departure_event,
        actor,
        &ability.id,
        choice.slot,
        choice.occurrence,
        PaidDepartureKind::Sacrifice,
    )
    .map_err(|_| invalid("Offering lacks its exact sacrifice event"))?;
    let generic_spent = spent
        .iter()
        .zip(proof.colored)
        .try_fold(0u64, |total, (&mana, pip)| {
            mana.checked_sub(pip)
                .map(|surplus| total + u64::from(surplus))
        });
    Ok(*seat == actor
        && paid.payer == actor
        && *announced == source
        && announced_ability == &ability.id
        && paid.ability == ability.id
        && paid.announced_source.id == source.id
        && paid.announced_source.incarnation.checked_add(1) == Some(source.incarnation)
        && *spent == paid.mana_spent
        && state.object(source)?.owner == actor
        && paid.declaration.play_permission.is_none()
        && !choice.tap_paid
        && choice.object.id != source.id
        && proof.subject == choice.object
        && proof.departure == departure.event
        && departure.event < event.id
        && departure.before.origin == Zone::Battlefield
        && departure.before.controller == actor
        && departure.facts.offering_credit == Some(proof.credit)
        && departure.effective().is_some_and(|facts| {
            facts.reference == choice.object
                && (facts.all_creature_types
                    || facts
                        .subtypes
                        .iter()
                        .any(|actual| actual.eq_ignore_ascii_case(subtype)))
        })
        && generic_spent == Some(proof.generic))
}
