//! Additional object payment slots, selection and canonical commit.

use std::collections::BTreeSet;

use crate::game::artifacts::cost::{
    CostDeclaration, CostSlotId, CostSpec, ObjectCost, ObjectCostChoice, PaidObjectCost,
};
use crate::game::artifacts::quantity::EffectiveStat;
use crate::game::artifacts::selected_cost::{PayerAccess, SelectedOperation, SourceRelation};
use crate::game::artifacts::{AbilityDefinition, CardType, ObjectPredicate};
use crate::game::events::{
    DepartureCause, DepartureDemand, PaidDepartureKind, QuantityDemand, ZoneProposal,
    move_zones_for_cost, pay_selected_tap,
};
use crate::game::layers::{CharacteristicRead, MatchContext, matches};
use crate::game::state::{Card, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Selection};

use super::{choice_values, reject};

const PREFIX: &str = "cost_";

fn slot_name(slot: CostSlotId) -> String {
    format!("{PREFIX}{}", slot.0)
}

pub(super) fn is_slot(id: &str) -> bool {
    id.strip_prefix(PREFIX)
        .and_then(|value| value.parse::<u16>().ok())
        .is_some_and(|value| slot_name(CostSlotId(value)) == id)
}

fn origin(cost: &ObjectCost) -> Zone {
    match cost {
        ObjectCost::Sacrifice { .. } => Zone::Battlefield,
        ObjectCost::Discard => Zone::Hand,
        ObjectCost::Selected { term } => term.access.zone(),
    }
}

fn payer_access_ok(card: &Card, actor: SeatId, access: PayerAccess) -> bool {
    match access {
        PayerAccess::ControlledBattlefield => card.controller == actor && !card.phased_out,
        PayerAccess::OwnHand => card.owner == actor,
        PayerAccess::OwnGraveyard => {
            card.owner == actor && card.physical.is_some() && !card.face_down
        }
    }
}

fn is_other_object(chosen: ObjectRef, source: ObjectRef) -> bool {
    chosen.id != source.id
}

fn matches_object_predicate(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    chosen: ObjectRef,
    predicate: &ObjectPredicate,
) -> Result<bool, Error> {
    Ok(frame.current(chosen)?.as_ref().is_some_and(|facts| {
        matches(
            facts,
            predicate,
            MatchContext {
                controller: actor,
                source: Some(source),
            },
        )
    }))
}

fn available(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    cost: &ObjectCost,
    chosen: ObjectRef,
) -> Result<bool, Error> {
    let Ok(card) = frame.state().object(chosen) else {
        return Ok(false);
    };
    if card.zone != origin(cost) || !card.known_to.contains(&actor) {
        return Ok(false);
    }
    match cost {
        ObjectCost::Discard => {
            Ok(is_other_object(chosen, source) && payer_access_ok(card, actor, PayerAccess::OwnHand))
        }
        ObjectCost::Sacrifice { predicate } => {
            if !payer_access_ok(card, actor, PayerAccess::ControlledBattlefield) {
                return Ok(false);
            }
            matches_object_predicate(frame, actor, source, chosen, predicate)
        }
        ObjectCost::Selected { term } => {
            term.validate()?;
            if !payer_access_ok(card, actor, term.access)
                || (term.source_relation == SourceRelation::Another
                    && !is_other_object(chosen, source))
                || (term.operation == SelectedOperation::Tap && card.tapped)
            {
                return Ok(false);
            }
            match &term.predicate {
                Some(predicate) => {
                    matches_object_predicate(frame, actor, source, chosen, predicate)
                }
                None => Ok(true),
            }
        }
    }
}

fn verify_chosen_object(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    cost: &ObjectCost,
    chosen: ObjectRef,
    detail: &str,
) -> Result<(), Error> {
    if !available(frame, actor, source, cost, chosen)? {
        return Err(reject(detail));
    }
    Ok(())
}

/// Fail-closed CR 702.122 Crew aggregate-power payment validator.
///
/// Verifies that `creatures` are distinct, live incarnations of untapped
/// creatures controlled by `actor` on the battlefield (excluding the Vehicle
/// `source` itself by object id), whose summed effective power is at least
/// `required_power`. Summoning sickness does not apply because Crew uses the
/// word "tap" rather than the tap symbol (CR 702.122a / CR 302.6).
#[allow(dead_code)]
pub(super) fn validate_crew_tap(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    required_power: u32,
    creatures: &[ObjectRef],
) -> Result<i64, Error> {
    let mut seen = BTreeSet::new();
    let mut total_power = 0i64;
    for &chosen in creatures {
        if !is_other_object(chosen, source) {
            return Err(reject("A Vehicle cannot tap itself to pay its crew cost"));
        }
        if !seen.insert(chosen.id) {
            return Err(reject("Crew payment requires distinct creatures"));
        }
        let card = frame.state().object(chosen)?;
        if card.zone != Zone::Battlefield
            || !payer_access_ok(card, actor, PayerAccess::ControlledBattlefield)
            || !card.known_to.contains(&actor)
            || card.tapped
        {
            return Err(reject(
                "Crew payment requires untapped creatures controlled by the actor",
            ));
        }
        let Some(facts) = frame.current(chosen)? else {
            return Err(reject("Crew creature characteristics are unavailable"));
        };
        if !facts.has_type(CardType::Creature) {
            return Err(reject("Only creatures may be tapped to pay a crew cost"));
        }
        let power = facts.power.ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidArtifact,
                "Crew creature lacks a resolved power value",
            )
        })?;
        total_power = total_power
            .checked_add(i64::from(power))
            .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Crew total power overflowed"))?;
    }
    if total_power < i64::from(required_power) {
        return Err(reject("Tapped creatures do not meet the required crew power"));
    }
    Ok(total_power)
}

fn index(value: usize) -> Result<CostSlotId, Error> {
    u16::try_from(value).map(CostSlotId).map_err(|_| {
        Error::new(
            ErrorCode::InvalidArtifact,
            "Additional object price has too many slots",
        )
    })
}

pub(super) fn offer_slots(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    spec: &CostSpec,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    let mut slots = Vec::with_capacity(spec.objects.len());
    for (position, cost) in spec.objects.iter().enumerate() {
        let id = index(position)?;
        let mut options = Vec::new();
        for &object in frame.state().objects_in(actor, origin(cost)) {
            let card = frame.state().card(object).ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "Cost candidate is missing from its zone",
                )
            })?;
            let object = card.reference();
            if available(frame, actor, source, cost, object)? {
                options.push(ChoiceValue::CostObject { object });
            }
        }
        if options.len() < usize::from(cost.count()) {
            return Ok(None);
        }
        slots.push(ChoiceSlot {
            id: slot_name(id),
            min: cost.count(),
            max: cost.count(),
            options,
        });
    }
    Ok(Some(slots))
}

pub(super) fn declare(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    spec: Option<&CostSpec>,
    selection: &Selection,
    terms: super::declaration::Terms,
) -> Result<CostDeclaration, Error> {
    let mut declaration = CostDeclaration {
        announced_x: terms.announced_x,
        kicker_paid: terms.kicker_paid,
        addons: terms.addon.into_iter().collect(),
        ..CostDeclaration::default()
    };
    if let Some(spec) = spec {
        for (position, cost) in spec.objects.iter().enumerate() {
            let slot = index(position)?;
            let values = choice_values(selection, &slot_name(slot));
            if values.len() != usize::from(cost.count()) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "An exact object price choice is required",
                ));
            }
            for (value, occurrence) in values.iter().zip(0..cost.count()) {
                let ChoiceValue::CostObject { object } = value else {
                    return Err(reject("Expected an issued price object"));
                };
                verify_chosen_object(
                    frame,
                    actor,
                    source,
                    cost,
                    *object,
                    "The proposed additional object cost cannot be paid",
                )?;
                declaration.objects.push(ObjectCostChoice {
                    slot,
                    occurrence,
                    object: *object,
                });
            }
        }
    }
    declaration.validate_for(spec)?;
    Ok(declaration)
}

pub(super) fn commit(
    state: &mut State,
    catalog: &crate::game::artifacts::Catalog,
    actor: SeatId,
    source: ObjectRef,
    ability: &AbilityDefinition,
    declaration: &CostDeclaration,
    mut source_demand: DepartureDemand,
) -> Result<Vec<PaidObjectCost>, Error> {
    declaration.validate_for(ability.costs.as_ref())?;
    let Some(spec) = ability.costs.as_ref() else {
        return Ok(Vec::new());
    };
    let mut objects = Vec::with_capacity(declaration.objects.len());
    let mut proposals = Vec::new();
    let mut moved = Vec::new();
    for selected in &declaration.objects {
        let cost = spec
            .object(selected.slot)
            .ok_or_else(|| reject("Additional cost slot is stale"))?;
        verify_chosen_object(
            &CharacteristicRead::new(state, catalog),
            actor,
            source,
            cost,
            selected.object,
            "Additional cost object changed before payment",
        )?;
        let mut demand = if selected.object == source {
            std::mem::take(&mut source_demand)
        } else {
            DepartureDemand::default()
        };
        let operation = match cost {
            ObjectCost::Sacrifice { predicate } => {
                if predicate.types_any.contains(&CardType::Creature) {
                    demand
                        .quantities
                        .push(QuantityDemand::SourceStat(EffectiveStat::Power));
                }
                PaidDepartureKind::Sacrifice
            }
            ObjectCost::Discard => PaidDepartureKind::Discard,
            ObjectCost::Selected { term } => {
                term.validate()?;
                match term.operation {
                SelectedOperation::Sacrifice => PaidDepartureKind::Sacrifice,
                SelectedOperation::Discard => PaidDepartureKind::Discard,
                SelectedOperation::Exile => PaidDepartureKind::Exile,
                SelectedOperation::Tap => {
                    let event = pay_selected_tap(
                        state,
                        catalog,
                        selected.object,
                        actor,
                        &ability.id,
                        selected.slot,
                        selected.occurrence,
                    )?;
                    objects.push(PaidObjectCost {
                        slot: selected.slot,
                        occurrence: selected.occurrence,
                        object: selected.object,
                        departure_event: event,
                        tap_paid: true,
                    });
                    continue;
                }
                }
            }
        };
        let context = |error: crate::game::events::EventError| {
            Error::from(error).with_context(ErrorContext {
                slot: Some(slot_name(selected.slot)),
                source: Some(selected.object),
                ability: Some(ability.id.clone()),
                controller: Some(actor),
            })
        };
        let destination = if matches!(operation, PaidDepartureKind::Exile) {
            Zone::Exile
        } else {
            Zone::Graveyard
        };
        let movement =
            ZoneProposal::for_object(state, selected.object, destination, None).map_err(context)?;
        let cause = if matches!(cost, ObjectCost::Selected { .. }) {
            DepartureCause::SelectedPaidCost {
                payer: actor,
                ability: ability.id.clone(),
                cost_slot: selected.slot,
                occurrence: selected.occurrence,
                operation,
            }
        } else {
            DepartureCause::PaidCost {
                payer: actor,
                ability: ability.id.clone(),
                cost_slot: selected.slot,
                operation,
            }
        };
        proposals.push((movement, cause, demand));
        moved.push(selected);
    }
    if !proposals.is_empty() {
        let arrivals = move_zones_for_cost(state, catalog, proposals)?;
        if arrivals.len() != moved.len() {
            return Err(reject(
                "The paid movement did not retain each exact cost occurrence",
            ));
        }
        for (arrival, selected) in arrivals.into_iter().zip(moved) {
            if arrival.previous != selected.object {
                return Err(reject("A cost receipt names a different old incarnation"));
            }
            objects.push(PaidObjectCost {
                slot: selected.slot,
                occurrence: selected.occurrence,
                object: selected.object,
                departure_event: arrival.event,
                tap_paid: false,
            });
        }
    }
    objects.sort_by_key(|paid| (paid.slot, paid.occurrence));
    Ok(objects)
}
