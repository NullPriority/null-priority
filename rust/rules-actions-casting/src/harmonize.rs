//! Harmonize's optional tap and locked generic reduction.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use super::{funding::FundingGroup, object_payment, reject};
use crate::game::artifacts::{
    AbilityDefinition, CardDefinition, CardType, Catalog, ObjectPredicate,
    cost::{CostSlotId, PaidCostReceipt},
};
use crate::game::events::{self, EventKind};
use crate::game::layers::CharacteristicRead;
use crate::game::scheduler::{SchedulerEvent, StackEntry};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{ChoiceValue, Error, ErrorCode, Offer};
use std::borrow::Cow;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Choice {
    pub subject: ObjectRef,
    pub power: i32,
}

pub fn priced_spell<'a>(
    definition: &CardDefinition,
    ability: &'a AbilityDefinition,
    tap: bool,
) -> Result<Cow<'a, AbilityDefinition>, Error> {
    use crate::game::artifacts::{cost::ObjectCost, selected_cost::SelectedCost};
    if definition.harmonize_terms().is_none()
        || definition
            .spell_ability()
            .is_none_or(|printed| printed.id != ability.id)
    {
        return Err(reject(
            "Harmonize lacks the exact single-face spell and price",
        ));
    }
    if !tap {
        return Ok(Cow::Borrowed(ability));
    }
    let mut spell = ability.clone();
    spell
        .costs
        .get_or_insert_with(Default::default)
        .objects
        .push(ObjectCost::Selected {
            term: SelectedCost::tap_other(Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..Default::default()
            })),
        });
    Ok(Cow::Owned(spell))
}

pub fn choices(
    host: &dyn crate::host::ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    ability: &AbilityDefinition,
) -> Result<Vec<Choice>, Error> {
    let spec = ability
        .costs
        .as_ref()
        .ok_or_else(|| reject("Missing Harmonize tap price"))?;
    let frame = CharacteristicRead::with_host(state, catalog, host);
    let Some(slots) = host.offer_object_payment_slots(state, catalog, actor, source, spec)? else {
        return Ok(vec![]);
    };
    let [slot] = slots.as_slice() else {
        return Err(reject("Harmonize requires one exact creature tap slot"));
    };
    slot.options
        .iter()
        .map(|candidate| {
            let &ChoiceValue::CostObject { object } = candidate else {
                return Err(reject("Harmonize requires one creature choice"));
            };
            let power = frame
                .current(object)?
                .and_then(|facts| facts.power)
                .ok_or_else(|| reject("Harmonize creature has no effective power"))?;
            Ok(Choice {
                subject: object,
                power,
            })
        })
        .collect()
}

pub fn matches_offer(offer: &Offer, choice: Option<Choice>) -> bool {
    let id = object_payment::slot_name(CostSlotId(0));
    match choice {
        None => !offer.choices.iter().any(|slot| slot.id == id),
        Some(choice) => super::offering::matches_offer(offer, choice.subject),
    }
}

pub fn funding(fuel: &[FundingGroup], tap: Option<Choice>) -> Cow<'_, [FundingGroup]> {
    match tap {
        None => Cow::Borrowed(fuel),
        Some(tap) => Cow::Owned(
            fuel.iter()
                .filter(|group| group.source.id != tap.subject.id)
                .cloned()
                .collect(),
        ),
    }
}

#[allow(clippy::too_many_arguments)]
pub fn record_price_lock(
    host: &dyn crate::host::ActionsCastingHost,
    state: &mut State,
    actor: SeatId,
    spell: ObjectRef,
    ability: &str,
    tap: Option<Choice>,
    x: Option<u32>,
    price: ([u32; 6], u64),
    generic_before_tap: u64,
) -> Result<(), Error> {
    host.emit_event(
        state,
        EventKind::Scheduler(SchedulerEvent::HarmonizeCostLocked {
            actor,
            spell,
            ability: ability.to_owned(),
            creature: tap.map(|choice| choice.subject),
            power: tap.map(|choice| choice.power),
            x,
            colored: price.0,
            generic: price.1,
            generic_before_tap,
        }),
    )?;
    Ok(())
}

#[allow(clippy::too_many_arguments)]
pub fn validate_receipt(
    host: &dyn crate::host::ActionsCastingHost,
    state: &State,
    entry: &StackEntry,
    definition: &CardDefinition,
    ability: &AbilityDefinition,
    paid: Option<&PaidCostReceipt>,
    source: ObjectRef,
    actor: SeatId,
) -> Result<bool, Error> {
    let invalid = |message| Error::new(ErrorCode::InvalidState, message);
    let (_, variable) = definition
        .harmonize_terms()
        .ok_or_else(|| invalid("Harmonize lost its printed authority"))?;
    let paid = paid.ok_or_else(|| invalid("Harmonize lacks its paid cast"))?;
    let cast = entry
        .action_announcement
        .and_then(|id| events::event_at(state, id))
        .ok_or_else(|| invalid("Harmonize lacks its cast occurrence"))?;
    let EventKind::SpellCast {
        seat,
        source: announced,
        ability: announced_ability,
        origin: Zone::Graveyard,
        spent,
        announced_x,
        ..
    } = &cast.kind
    else {
        return Err(invalid("Harmonize cast must originate in the graveyard"));
    };
    let arrival = super::cast_paths::committed_graveyard_cast_arrival(host, state, entry, cast.id)
        .ok_or_else(|| invalid("Harmonize lacks its exact committed graveyard cast arrival"))?;
    if *seat != actor
        || *announced != source
        || announced_ability != &ability.id
        || paid.payer != actor
        || paid.ability != ability.id
        || *spent != paid.mana_spent
        || paid.declaration.play_permission.is_some()
        || paid.declaration.resolution_parent.is_some()
        || *announced_x != paid.declaration.announced_x
        || variable != announced_x.is_some()
    {
        return Ok(false);
    }
    let mut locks = events::journal(state).iter().filter(|row| {
        matches!(&row.kind,
        EventKind::Scheduler(SchedulerEvent::HarmonizeCostLocked { spell, .. }) if *spell == source)
    });
    let lock = locks
        .next()
        .ok_or_else(|| invalid("Harmonize lacks its committed price lock"))?;
    let EventKind::Scheduler(SchedulerEvent::HarmonizeCostLocked {
        actor: locked_actor,
        ability: locked_ability,
        creature,
        power,
        x,
        colored,
        generic,
        generic_before_tap,
        ..
    }) = &lock.kind
    else {
        unreachable!()
    };
    if locks.next().is_some()
        || lock.id <= arrival
        || lock.id >= cast.id
        || *locked_actor != actor
        || locked_ability != &ability.id
        || x != announced_x
    {
        return Ok(false);
    }
    let paid_generic = spent
        .iter()
        .zip(colored)
        .try_fold(0u64, |total, (&value, &pip)| {
            value
                .checked_sub(pip)
                .map(|remainder| total + u64::from(remainder))
        });
    if paid_generic != Some(*generic)
        || generic_before_tap.saturating_sub(u64::try_from(power.unwrap_or(0).max(0)).unwrap_or(0))
            != *generic
    {
        return Ok(false);
    }
    match (creature, power, paid.objects.as_slice()) {
        (None, None, []) => Ok(true),
        (Some(creature), Some(_), [choice])
            if *creature == choice.object
                && choice.tap_paid
                && choice.slot == CostSlotId(0)
                && choice.occurrence == 0
                && choice.departure_event > lock.id
                && choice.departure_event < cast.id =>
        {
            host.validate_selected_tap_payment(
                state,
                choice.departure_event,
                *creature,
                actor,
                &ability.id,
                choice.slot,
                choice.occurrence,
            )?;
            Ok(
                matches!(events::event_at(state, choice.departure_event).map(|row| &row.kind),
                Some(EventKind::TapChanged { before, .. }) if before.has_type(CardType::Creature)),
            )
        }
        _ => Ok(false),
    }
}
