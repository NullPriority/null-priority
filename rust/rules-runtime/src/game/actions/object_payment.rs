//! Additional object payment slots, selection and canonical commit.

use crate::game::artifacts::cost::{
    CostDeclaration, CostSlotId, CostSpec, ObjectCost, ObjectCostChoice, PaidObjectCost,
};
use crate::game::artifacts::quantity::EffectiveStat;
use crate::game::artifacts::selected_cost::{PayerAccess, SelectedOperation, SourceRelation};
use crate::game::artifacts::{AbilityDefinition, CardType};
use crate::game::events::{
    DepartureCause, DepartureDemand, PaidDepartureKind, QuantityDemand, ZoneProposal,
    move_zones_for_cost, pay_selected_tap,
};
use crate::game::layers::{CharacteristicRead, MatchContext, matches};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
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
    if card.zone != origin(cost) {
        return Ok(false);
    }
    match cost {
        ObjectCost::Discard => {
            Ok(card.id != source.id && card.owner == actor && card.known_to.contains(&actor))
        }
        ObjectCost::Sacrifice { predicate } => {
            if card.controller != actor || card.phased_out || !card.known_to.contains(&actor) {
                return Ok(false);
            }
            let facts = frame.current(chosen)?;
            Ok(facts.as_ref().is_some_and(|facts| {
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
        ObjectCost::Selected { term } => {
            let payer = match term.access {
                PayerAccess::ControlledBattlefield => card.controller == actor && !card.phased_out,
                PayerAccess::OwnHand | PayerAccess::OwnGraveyard => card.owner == actor,
            };
            if !payer
                || !card.known_to.contains(&actor)
                || term.source_relation == SourceRelation::Another && chosen.id == source.id
                || term.operation == SelectedOperation::Tap && card.tapped
            {
                return Ok(false);
            }
            let Some(predicate) = &term.predicate else {
                return Ok(true);
            };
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
    }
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
                if !available(frame, actor, source, cost, *object)? {
                    return Err(reject("The proposed additional object cost cannot be paid"));
                }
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
        if !available(
            &CharacteristicRead::new(state, catalog),
            actor,
            source,
            cost,
            selected.object,
        )? {
            return Err(reject("Additional cost object changed before payment"));
        }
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
            ObjectCost::Selected { term } => match term.operation {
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
            },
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
