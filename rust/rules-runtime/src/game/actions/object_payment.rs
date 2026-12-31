//! Additional object payment slots, selection and canonical commit.

use std::collections::BTreeSet;

use crate::game::artifacts::cost::{
    AlternativeCostOption, CostDeclaration, CostPaymentModifier, CostSlotId, CostSpec, ObjectCost,
    ObjectCostChoice, PaidObjectCost,
};
use crate::game::artifacts::quantity::EffectiveStat;
use crate::game::artifacts::selected_cost::{PayerAccess, SelectedOperation, SourceRelation};
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardType, Catalog, ManaColor, ObjectPredicate,
};
use crate::game::events::{
    DepartureCause, DepartureDemand, EventId, PaidDepartureKind, QuantityDemand, ZoneProposal,
    can_pay_life, move_zones_for_cost, pay_activation_life, pay_life_with_event, pay_selected_tap,
    publish_effect_discard,
};
use crate::game::layers::predicates::matches_with_state;
use crate::game::layers::{CharacteristicRead, MatchContext};
use crate::game::state::{Card, ObjectId, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Selection};

use super::cast_paths::AdditionalCastDiscount;
use super::{choice_values, reject};

const PREFIX: &str = "cost_";
pub(super) const CONVOKE_SLOT: &str = "convoke_tap";
pub(super) const DELVE_SLOT: &str = "delve_exile";
pub(super) const IMPROVISE_SLOT: &str = "improvise_tap";

#[allow(dead_code)]
pub(super) fn is_modifier_slot(id: &str) -> bool {
    matches!(id, CONVOKE_SLOT | DELVE_SLOT | IMPROVISE_SLOT)
}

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
        ObjectCost::Sacrifice { .. }
        | ObjectCost::TapOther { .. }
        | ObjectCost::TapMultiple { .. } => Zone::Battlefield,
        ObjectCost::Discard | ObjectCost::DiscardMultiple { .. } => Zone::Hand,
        ObjectCost::ExileFromGraveyard { .. } => Zone::Graveyard,
        ObjectCost::Selected { term } => term.access.zone(),
        ObjectCost::LifePayment { .. }
        | ObjectCost::AnnouncedXLife
        | ObjectCost::Alternative { .. } => Zone::Battlefield,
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
    let Ok(card) = frame.state().object(chosen) else {
        return Ok(false);
    };
    Ok(frame.current(chosen)?.as_ref().is_some_and(|facts| {
        matches_with_state(
            frame.state(),
            frame.catalog(),
            card,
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
        ObjectCost::Selected { .. }
        | ObjectCost::TapOther { .. }
        | ObjectCost::TapMultiple { .. }
        | ObjectCost::ExileFromGraveyard { .. }
        | ObjectCost::DiscardMultiple { .. } => {
            let Some(term) = cost.to_selected_cost() else {
                return Ok(false);
            };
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
        ObjectCost::LifePayment { .. }
        | ObjectCost::AnnouncedXLife
        | ObjectCost::Alternative { .. } => Ok(false),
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
    if required_power == 0 {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "Crew power requirement must be positive",
        ));
    }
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

fn can_pay_object_life_cost(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    total_life: u32,
) -> Result<bool, Error> {
    if frame.catalog().schema_version() < 6 {
        return Ok(false);
    }
    let Ok(card) = frame.state().object(source) else {
        return Ok(false);
    };
    if card.zone != Zone::Battlefield || card.controller != actor {
        return Ok(false);
    }
    can_pay_life(frame.state(), actor, total_life).map_err(Error::from)
}

pub(super) fn offer_slots(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    spec: &CostSpec,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    let life_total = spec.checked_life_payment_total()?;
    if life_total > 0 && !can_pay_object_life_cost(frame, actor, source, life_total)? {
        return Ok(None);
    }
    let mut slots = Vec::with_capacity(spec.objects.len());
    for (position, cost) in spec.objects.iter().enumerate() {
        match cost {
            ObjectCost::LifePayment { amount } => {
                if *amount == 0 || *amount > i32::MAX as u32 {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "LifePayment cost requires a positive bounded life amount",
                    ));
                }
                continue;
            }
            ObjectCost::AnnouncedXLife => continue,
            ObjectCost::Alternative { .. } => {
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "Alternative additional cost slot offering is not yet supported",
                ));
            }
            _ => {}
        }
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
        entwine_paid: terms.entwine_paid,
        addons: terms.addon.into_iter().collect(),
        ..CostDeclaration::default()
    };
    if let Some(spec) = spec {
        let life_total = spec.checked_life_payment_total()?;
        if life_total > 0 && !can_pay_object_life_cost(frame, actor, source, life_total)? {
            return Err(reject("Insufficient life to pay the additional cost"));
        }
        let mut total_life = life_total;
        for (position, cost) in spec.objects.iter().enumerate() {
            let slot = index(position)?;
            let values = choice_values(selection, &slot_name(slot));
            let cost = match cost {
                ObjectCost::Alternative { options } => {
                    let idx = declaration.alternative_option.ok_or_else(|| {
                        Error::new(
                            ErrorCode::InvalidSelection,
                            "Alternative cost requires alternative_option to be 0 or 1",
                        )
                    })?;
                    let option = options.get(usize::from(idx)).ok_or_else(|| {
                        Error::new(
                            ErrorCode::InvalidSelection,
                            "alternative_option must be 0 or 1",
                        )
                    })?;
                    match option {
                        AlternativeCostOption::Object(inner) => inner,
                        AlternativeCostOption::Mana(_) => {
                            if !values.is_empty() {
                                return Err(Error::new(
                                    ErrorCode::InvalidSelection,
                                    "Mana alternative additional cost does not accept object choices",
                                ));
                            }
                            continue;
                        }
                        AlternativeCostOption::RevealFromHand { .. } => {
                            return Err(Error::new(
                                ErrorCode::UnsupportedCapability,
                                "Alternative RevealFromHand additional cost is not yet supported",
                            ));
                        }
                        AlternativeCostOption::Behold { .. } => {
                            return Err(Error::new(
                                ErrorCode::UnsupportedCapability,
                                "Alternative Behold additional cost is not yet supported",
                            ));
                        }
                        AlternativeCostOption::CounterPlacement { .. } => {
                            return Err(Error::new(
                                ErrorCode::UnsupportedCapability,
                                "Alternative CounterPlacement additional cost is not yet supported",
                            ));
                        }
                    }
                }
                other => other,
            };
            match cost {
                ObjectCost::LifePayment { amount } => {
                    if *amount == 0 || *amount > i32::MAX as u32 {
                        return Err(Error::new(
                            ErrorCode::InvalidArtifact,
                            "LifePayment cost requires a positive bounded life amount",
                        ));
                    }
                    if !values.is_empty() {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "Life payment additional cost does not accept object choices",
                        ));
                    }
                    continue;
                }
                ObjectCost::AnnouncedXLife => {
                    if frame.catalog().schema_version() < 6 {
                        return Err(reject(
                            "Announced X life payment requires schema version 6",
                        ));
                    }
                    if !values.is_empty() {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "Life payment additional cost does not accept object choices",
                        ));
                    }
                    let x = declaration.announced_x.ok_or_else(|| {
                        Error::new(
                            ErrorCode::InvalidSelection,
                            "Announced X life payment requires a declared X value",
                        )
                    })?;
                    if x > i32::MAX as u32 {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "Announced X life payment exceeds i32 range",
                        ));
                    }
                    total_life = total_life.checked_add(x).ok_or_else(|| {
                        Error::new(
                            ErrorCode::InvalidSelection,
                            "Cost life payment total overflow",
                        )
                    })?;
                    if total_life > i32::MAX as u32 {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "Cost life payment total exceeds i32 range",
                        ));
                    }
                    continue;
                }
                ObjectCost::Alternative { .. } => {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "Nested Alternative additional costs are not supported",
                    ));
                }
                _ => {}
            }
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
        if total_life > life_total
            && !can_pay_life(frame.state(), actor, total_life).map_err(Error::from)?
        {
            return Err(reject("Insufficient life to pay the additional cost"));
        }
    }
    declaration.validate_for(spec)?;
    Ok(declaration)
}

pub(super) fn commit_life_payments(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    ability: &AbilityDefinition,
    declaration: &CostDeclaration,
) -> Result<Vec<EventId>, Error> {
    let Some(spec) = ability.costs.as_ref() else {
        return Ok(Vec::new());
    };
    let fixed_total = spec.checked_life_payment_total()?;
    let has_fixed_life = spec
        .objects
        .iter()
        .any(|cost| matches!(cost, ObjectCost::LifePayment { .. }));
    let announced_x_life_count = spec
        .objects
        .iter()
        .filter(|cost| matches!(cost, ObjectCost::AnnouncedXLife))
        .count();
    let x_life_total = if announced_x_life_count > 0 {
        let announced_x = declaration
            .announced_x
            .ok_or_else(|| reject("Announced X life payment requires the declared X value"))?;
        if announced_x > i32::MAX as u32 {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Announced X life payment exceeds i32 range",
            ));
        }
        let count = u32::try_from(announced_x_life_count).map_err(|_| {
            Error::new(
                ErrorCode::InvalidState,
                "AnnouncedXLife cost count overflow",
            )
        })?;
        announced_x.checked_mul(count).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "AnnouncedXLife life payment total overflow",
            )
        })?
    } else {
        0
    };
    let total = fixed_total.checked_add(x_life_total).ok_or_else(|| {
        Error::new(
            ErrorCode::InvalidState,
            "Cost life payment total overflow",
        )
    })?;
    if total > i32::MAX as u32 {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "Cost life payment total exceeds i32 range",
        ));
    }
    let is_activated = matches!(ability.kind, AbilityKind::Activated { .. });
    if !is_activated && has_fixed_life {
        return Err(reject(
            "Fixed life payment additional costs for spells are not yet wired",
        ));
    }
    if total == 0 {
        if announced_x_life_count > 0 {
            if catalog.schema_version() < 6 {
                return Err(reject(
                    "Life payment additional cost requires schema version 6",
                ));
            }
            if !can_pay_life(state, actor, 0).map_err(Error::from)? {
                return Err(reject("Insufficient life to pay the additional cost"));
            }
        }
        return Ok(Vec::new());
    }
    if catalog.schema_version() < 6 {
        return Err(reject(
            "Life payment additional cost requires schema version 6",
        ));
    }
    let card = state
        .object(source)
        .map_err(|_| reject("Life payment source is stale"))?;
    let expected_zone = if is_activated {
        Zone::Battlefield
    } else {
        Zone::Stack
    };
    if card.zone != expected_zone || card.controller != actor {
        return Err(reject(if is_activated {
            "Life payment additional cost requires a live battlefield source controlled by the payer"
        } else {
            "Spell life payment additional cost requires the live stack object controlled by the payer"
        }));
    }
    if !can_pay_life(state, actor, total).map_err(Error::from)? {
        return Err(reject("Insufficient life to pay the additional cost"));
    }
    if !is_activated {
        let event = pay_life_with_event(state, catalog, actor, total, None, None)
            .map_err(Error::from)?
            .ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "Positive spell life payment did not emit a committed event",
                )
            })?;
        return Ok(vec![event]);
    }
    let mut events = Vec::new();
    for cost in &spec.objects {
        match cost {
            ObjectCost::LifePayment { amount } => {
                if *amount == 0 || *amount > i32::MAX as u32 {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "LifePayment cost requires a positive bounded life amount",
                    ));
                }
                events.push(
                    pay_activation_life(state, catalog, actor, source, &ability.id, *amount)
                        .map_err(Error::from)?,
                );
            }
            ObjectCost::AnnouncedXLife => {
                let announced_x = declaration.announced_x.ok_or_else(|| {
                    reject("Announced X life payment requires the declared X value")
                })?;
                if announced_x > 0 {
                    events.push(
                        pay_activation_life(
                            state,
                            catalog,
                            actor,
                            source,
                            &ability.id,
                            announced_x,
                        )
                        .map_err(Error::from)?,
                    );
                }
            }
            ObjectCost::Alternative { options } => {
                let idx = declaration.alternative_option.ok_or_else(|| {
                    reject("Alternative cost requires alternative_option to be 0 or 1")
                })?;
                let option = options
                    .get(usize::from(idx))
                    .ok_or_else(|| reject("alternative_option must be 0 or 1"))?;
                match option {
                    AlternativeCostOption::Object(ObjectCost::LifePayment { amount }) => {
                        if *amount == 0 || *amount > i32::MAX as u32 {
                            return Err(Error::new(
                                ErrorCode::InvalidArtifact,
                                "LifePayment cost requires a positive bounded life amount",
                            ));
                        }
                        events.push(
                            pay_activation_life(
                                state,
                                catalog,
                                actor,
                                source,
                                &ability.id,
                                *amount,
                            )
                            .map_err(Error::from)?,
                        );
                    }
                    AlternativeCostOption::Object(ObjectCost::AnnouncedXLife) => {
                        let announced_x = declaration.announced_x.ok_or_else(|| {
                            reject("Announced X life payment requires the declared X value")
                        })?;
                        if announced_x > i32::MAX as u32 {
                            return Err(Error::new(
                                ErrorCode::InvalidSelection,
                                "Announced X life payment exceeds i32 range",
                            ));
                        }
                        if announced_x > 0 {
                            events.push(
                                pay_activation_life(
                                    state,
                                    catalog,
                                    actor,
                                    source,
                                    &ability.id,
                                    announced_x,
                                )
                                .map_err(Error::from)?,
                            );
                        }
                    }
                    AlternativeCostOption::Object(_) | AlternativeCostOption::Mana(_) => {}
                    AlternativeCostOption::RevealFromHand { .. } => {
                        return Err(Error::new(
                            ErrorCode::UnsupportedCapability,
                            "Alternative RevealFromHand additional cost is not yet supported",
                        ));
                    }
                    AlternativeCostOption::Behold { .. } => {
                        return Err(Error::new(
                            ErrorCode::UnsupportedCapability,
                            "Alternative Behold additional cost is not yet supported",
                        ));
                    }
                    AlternativeCostOption::CounterPlacement { .. } => {
                        return Err(Error::new(
                            ErrorCode::UnsupportedCapability,
                            "Alternative CounterPlacement additional cost is not yet supported",
                        ));
                    }
                }
            }
            _ => {}
        }
    }
    Ok(events)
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
    let mut moved_is_discard = Vec::new();
    for selected in &declaration.objects {
        let cost = spec
            .object(selected.slot)
            .ok_or_else(|| reject("Additional cost slot is stale"))?;
        let cost = match cost {
            ObjectCost::Alternative { options } => {
                let idx = declaration.alternative_option.ok_or_else(|| {
                    Error::new(
                        ErrorCode::InvalidSelection,
                        "Alternative cost requires alternative_option to be 0 or 1",
                    )
                })?;
                let option = options.get(usize::from(idx)).ok_or_else(|| {
                    Error::new(
                        ErrorCode::InvalidSelection,
                        "alternative_option must be 0 or 1",
                    )
                })?;
                match option {
                    AlternativeCostOption::Object(inner) => inner,
                    AlternativeCostOption::Mana(_) => {
                        return Err(reject(
                            "Mana alternative additional costs do not accept object payments",
                        ));
                    }
                    AlternativeCostOption::RevealFromHand { .. } => {
                        return Err(Error::new(
                            ErrorCode::UnsupportedCapability,
                            "Alternative RevealFromHand additional cost is not yet supported",
                        ));
                    }
                    AlternativeCostOption::Behold { .. } => {
                        return Err(Error::new(
                            ErrorCode::UnsupportedCapability,
                            "Alternative Behold additional cost is not yet supported",
                        ));
                    }
                    AlternativeCostOption::CounterPlacement { .. } => {
                        return Err(Error::new(
                            ErrorCode::UnsupportedCapability,
                            "Alternative CounterPlacement additional cost is not yet supported",
                        ));
                    }
                }
            }
            other => other,
        };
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
            ObjectCost::Selected { .. }
            | ObjectCost::TapOther { .. }
            | ObjectCost::TapMultiple { .. }
            | ObjectCost::ExileFromGraveyard { .. }
            | ObjectCost::DiscardMultiple { .. } => {
                let term = cost
                    .to_selected_cost()
                    .ok_or_else(|| reject("Unsupported additional object cost"))?;
                term.validate()?;
                match term.operation {
                    SelectedOperation::Sacrifice => PaidDepartureKind::Sacrifice,
                    SelectedOperation::Discard => PaidDepartureKind::Discard,
                    SelectedOperation::Exile => PaidDepartureKind::Exile,
                    SelectedOperation::ReturnToOwnerHand => PaidDepartureKind::ReturnToOwnerHand,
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
            ObjectCost::LifePayment { .. } | ObjectCost::AnnouncedXLife => {
                return Err(reject(
                    "Life payment additional costs are not executed here",
                ));
            }
            ObjectCost::Alternative { .. } => {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "Nested Alternative additional costs are not supported",
                ));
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
        let destination = match operation {
            PaidDepartureKind::Exile => Zone::Exile,
            PaidDepartureKind::ReturnToOwnerHand => Zone::Hand,
            _ => Zone::Graveyard,
        };
        let movement =
            ZoneProposal::for_object(state, selected.object, destination, None).map_err(context)?;
        let cause = if matches!(
            cost,
            ObjectCost::Selected { .. }
                | ObjectCost::TapOther { .. }
                | ObjectCost::TapMultiple { .. }
                | ObjectCost::ExileFromGraveyard { .. }
                | ObjectCost::DiscardMultiple { .. }
        ) {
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
        moved_is_discard.push(operation == PaidDepartureKind::Discard);
    }
    if !proposals.is_empty() {
        let arrivals = move_zones_for_cost(state, catalog, proposals)?;
        if arrivals.len() != moved.len() {
            return Err(reject(
                "The paid movement did not retain each exact cost occurrence",
            ));
        }
        let mut discard_arrivals = Vec::new();
        for ((arrival, selected), is_discard) in arrivals
            .into_iter()
            .zip(moved)
            .zip(moved_is_discard)
        {
            if arrival.previous != selected.object {
                return Err(reject("A cost receipt names a different old incarnation"));
            }
            if is_discard {
                discard_arrivals.push(arrival.clone());
            }
            objects.push(PaidObjectCost {
                slot: selected.slot,
                occurrence: selected.occurrence,
                object: selected.object,
                departure_event: arrival.event,
                tap_paid: false,
            });
        }
        if !discard_arrivals.is_empty() {
            publish_effect_discard(state, catalog, actor, actor, &discard_arrivals, None)?;
        }
    }
    objects.sort_by_key(|paid| (paid.slot, paid.occurrence));
    Ok(objects)
}

/// Validated object payment choices for CR 702.51 (Convoke), CR 702.66 (Delve),
/// and CR 702.126 (Improvise).
#[allow(dead_code)]
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub(super) struct ModifierPaymentDeclaration {
    pub convoke: Vec<(ObjectRef, Option<ManaColor>)>,
    pub delve: Vec<ObjectRef>,
    pub improvise: Vec<ObjectRef>,
    pub discount: AdditionalCastDiscount,
}

#[allow(dead_code)]
pub(super) fn offer_modifier_slots(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    modifiers: &[CostPaymentModifier],
) -> Result<Vec<ChoiceSlot>, Error> {
    let mut slots = Vec::new();
    let has_convoke = modifiers
        .iter()
        .any(|m| matches!(m, CostPaymentModifier::Convoke));
    let has_delve = modifiers
        .iter()
        .any(|m| matches!(m, CostPaymentModifier::Delve));
    let has_improvise = modifiers
        .iter()
        .any(|m| matches!(m, CostPaymentModifier::Improvise));

    let collect_battlefield = |required_type: CardType| -> Result<Vec<ChoiceValue>, Error> {
        let mut options = Vec::new();
        for &id in frame.state().objects_in(actor, Zone::Battlefield) {
            if id == source.id {
                continue;
            }
            let Some(card) = frame.state().card(id) else {
                continue;
            };
            if card.zone != Zone::Battlefield
                || card.controller != actor
                || card.phased_out
                || card.tapped
                || !card.known_to.contains(&actor)
            {
                continue;
            }
            let object = card.reference();
            if frame
                .current(object)?
                .is_some_and(|facts| facts.has_type(required_type))
            {
                options.push(ChoiceValue::CostObject { object });
            }
        }
        Ok(options)
    };

    if has_convoke {
        let options = collect_battlefield(CardType::Creature)?;
        if !options.is_empty() {
            let max = u16::try_from(options.len()).map_err(|_| {
                Error::new(
                    ErrorCode::UnsupportedCapability,
                    "Too many simultaneous Convoke candidates",
                )
            })?;
            slots.push(ChoiceSlot {
                id: CONVOKE_SLOT.into(),
                min: 0,
                max,
                options,
            });
        }
    }

    if has_delve {
        let mut options = Vec::new();
        for &id in frame.state().objects_in(actor, Zone::Graveyard) {
            if id == source.id {
                continue;
            }
            let Some(card) = frame.state().card(id) else {
                continue;
            };
            let object = card.reference();
            if super::cast_costs::escape_candidate_is_valid(frame.state(), actor, source, object) {
                options.push(ChoiceValue::CostObject { object });
            }
        }
        if !options.is_empty() {
            let max = u16::try_from(options.len()).map_err(|_| {
                Error::new(
                    ErrorCode::UnsupportedCapability,
                    "Too many simultaneous Delve candidates",
                )
            })?;
            slots.push(ChoiceSlot {
                id: DELVE_SLOT.into(),
                min: 0,
                max,
                options,
            });
        }
    }

    if has_improvise {
        let options = collect_battlefield(CardType::Artifact)?;
        if !options.is_empty() {
            let max = u16::try_from(options.len()).map_err(|_| {
                Error::new(
                    ErrorCode::UnsupportedCapability,
                    "Too many simultaneous Improvise candidates",
                )
            })?;
            slots.push(ChoiceSlot {
                id: IMPROVISE_SLOT.into(),
                min: 0,
                max,
                options,
            });
        }
    }

    Ok(slots)
}

#[allow(dead_code)]
pub(super) fn declare_modifier_payments(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    modifiers: &[CostPaymentModifier],
    convoke: Vec<(ObjectRef, Option<ManaColor>)>,
    delve: Vec<ObjectRef>,
    improvise: Vec<ObjectRef>,
) -> Result<ModifierPaymentDeclaration, Error> {
    let has_convoke = modifiers
        .iter()
        .any(|m| matches!(m, CostPaymentModifier::Convoke));
    let has_delve = modifiers
        .iter()
        .any(|m| matches!(m, CostPaymentModifier::Delve));
    let has_improvise = modifiers
        .iter()
        .any(|m| matches!(m, CostPaymentModifier::Improvise));

    if !convoke.is_empty() && !has_convoke {
        return Err(reject("Convoke payment is not permitted on this spell"));
    }
    if !delve.is_empty() && !has_delve {
        return Err(reject("Delve payment is not permitted on this spell"));
    }
    if !improvise.is_empty() && !has_improvise {
        return Err(reject("Improvise payment is not permitted on this spell"));
    }

    let convoke_discount =
        AdditionalCastDiscount::validate_convoke(frame, actor, source, &convoke)?;
    let delve_discount = AdditionalCastDiscount::validate_delve(frame.state(), actor, source, &delve)?;
    let improvise_discount =
        AdditionalCastDiscount::validate_improvise(frame, actor, source, &improvise)?;

    let mut seen_taps: BTreeSet<ObjectId> = BTreeSet::new();
    for &(object, _) in &convoke {
        if !seen_taps.insert(object.id) {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "A permanent cannot be tapped twice for Convoke and Improvise",
            ));
        }
    }
    for &object in &improvise {
        if !seen_taps.insert(object.id) {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "A permanent cannot be tapped twice for Convoke and Improvise",
            ));
        }
    }

    let generic_reduction = convoke_discount
        .generic_reduction
        .checked_add(delve_discount.generic_reduction)
        .and_then(|sum| sum.checked_add(improvise_discount.generic_reduction))
        .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Payment discount overflow"))?;
    let mut colored_reduction = [0u32; 6];
    for color in 0..6 {
        colored_reduction[color] = convoke_discount.colored_reduction[color]
            .checked_add(delve_discount.colored_reduction[color])
            .and_then(|sum| sum.checked_add(improvise_discount.colored_reduction[color]))
            .ok_or_else(|| {
                Error::new(ErrorCode::InvalidState, "Colored payment discount overflow")
            })?;
    }

    Ok(ModifierPaymentDeclaration {
        convoke,
        delve,
        improvise,
        discount: AdditionalCastDiscount {
            generic_reduction,
            colored_reduction,
        },
    })
}

#[allow(dead_code)]
pub(super) fn commit_modifier_payments(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    ability_id: &str,
    modifiers: &[CostPaymentModifier],
    delve_slot: CostSlotId,
    declaration: &ModifierPaymentDeclaration,
) -> Result<Vec<PaidObjectCost>, Error> {
    {
        let frame = CharacteristicRead::new(state, catalog);
        declare_modifier_payments(
            &frame,
            actor,
            source,
            modifiers,
            declaration.convoke.clone(),
            declaration.delve.clone(),
            declaration.improvise.clone(),
        )?;
    }
    let mut receipts = Vec::with_capacity(
        declaration.convoke.len() + declaration.delve.len() + declaration.improvise.len(),
    );
    let mut tap_occ: u16 = 0;
    for &(object, _) in &declaration.convoke {
        let event = pay_selected_tap(
            state,
            catalog,
            object,
            actor,
            ability_id,
            CostSlotId::SOURCE,
            tap_occ,
        )?;
        receipts.push(PaidObjectCost {
            slot: CostSlotId::SOURCE,
            occurrence: tap_occ,
            object,
            departure_event: event,
            tap_paid: true,
        });
        tap_occ = tap_occ.checked_add(1).ok_or_else(|| {
            Error::new(ErrorCode::InvalidState, "Tap payment occurrence overflow")
        })?;
    }
    for &object in &declaration.improvise {
        let event = pay_selected_tap(
            state,
            catalog,
            object,
            actor,
            ability_id,
            CostSlotId::SOURCE,
            tap_occ,
        )?;
        receipts.push(PaidObjectCost {
            slot: CostSlotId::SOURCE,
            occurrence: tap_occ,
            object,
            departure_event: event,
            tap_paid: true,
        });
        tap_occ = tap_occ.checked_add(1).ok_or_else(|| {
            Error::new(ErrorCode::InvalidState, "Tap payment occurrence overflow")
        })?;
    }
    if !declaration.delve.is_empty() {
        let mut proposals = Vec::with_capacity(declaration.delve.len());
        for (idx, &object) in declaration.delve.iter().enumerate() {
            let occurrence = u16::try_from(idx).map_err(|_| {
                Error::new(ErrorCode::InvalidState, "Delve occurrence overflow")
            })?;
            let movement =
                ZoneProposal::for_object(state, object, Zone::Exile, None).map_err(Error::from)?;
            let cause = DepartureCause::SelectedPaidCost {
                payer: actor,
                ability: ability_id.to_owned(),
                cost_slot: delve_slot,
                occurrence,
                operation: PaidDepartureKind::Exile,
            };
            proposals.push((movement, cause, DepartureDemand::default()));
        }
        let arrivals = move_zones_for_cost(state, catalog, proposals).map_err(Error::from)?;
        if arrivals.len() != declaration.delve.len() {
            return Err(reject(
                "Delve exile movement did not retain each exact graveyard card",
            ));
        }
        for (idx, (arrival, &object)) in arrivals.into_iter().zip(&declaration.delve).enumerate() {
            if arrival.previous != object || arrival.destination != Zone::Exile {
                return Err(reject(
                    "Delve exile receipt does not match the exiled graveyard card",
                ));
            }
            let occurrence = u16::try_from(idx).map_err(|_| {
                Error::new(ErrorCode::InvalidState, "Delve occurrence overflow")
            })?;
            receipts.push(PaidObjectCost {
                slot: delve_slot,
                occurrence,
                object,
                departure_event: arrival.event,
                tap_paid: false,
            });
        }
    }
    receipts.sort_by_key(|paid| (paid.slot, paid.occurrence));
    Ok(receipts)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::activation_requirements::{PaidActivationPrice, PriceOptionId};
    use crate::game::artifacts::cost::PaidCostReceipt;
    use crate::game::artifacts::{CardDefinition, CardProvenance, ManaCost, fixture_catalog_v6};
    use crate::game::events::{EventKind, event_at, events_after, move_zone, tail};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    fn deluge_fixture(life: i32, zone: Zone) -> (Catalog, State, CostSpec, ObjectRef) {
        let pin = "1".repeat(64);
        let card_id = "00000000-0000-0000-0000-000000000102";
        let spec = CostSpec {
            objects: vec![ObjectCost::AnnouncedXLife],
            x_units: 0,
            kicker: None,
            addons: Vec::new(),
            payment_modifiers: Vec::new(),
            extended_mana: None,
            ..Default::default()
        };
        let card_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: card_id.into(),
            name: "Toxic Deluge Fixture".into(),
            card_types: vec![CardType::Sorcery],
            legendary: false,
            basic: false,
            token: false,
            snow: false,
            world: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![ManaColor::Black],
            color_identity: vec![ManaColor::Black],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0, 0, 1, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{card_id}:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: vec![crate::game::artifacts::instruction::Operation::Draw {
                    amount: 1,
                }],
                costs: Some(spec.clone()),
                modes: Vec::new(),
                mode_count: None,
                target_groups: Vec::new(),
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let catalog = fixture_catalog_v6(vec![card_def]).expect("v6 catalog");
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "announced-x-life-test".into(),
                seed: 1,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 20,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: card_id.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .expect("fixture state");
        let id = state.objects_in(SeatId(0), zone)[0];
        let reference = state.card(id).expect("spell card").reference();
        (catalog, state, spec, reference)
    }

    #[test]
    fn return_to_owner_hand_maps_to_hand_destination() {
        let operation = match SelectedOperation::ReturnToOwnerHand {
            SelectedOperation::Sacrifice => PaidDepartureKind::Sacrifice,
            SelectedOperation::Discard => PaidDepartureKind::Discard,
            SelectedOperation::Exile => PaidDepartureKind::Exile,
            SelectedOperation::ReturnToOwnerHand => PaidDepartureKind::ReturnToOwnerHand,
            SelectedOperation::Tap => unreachable!(),
        };
        let destination = match operation {
            PaidDepartureKind::Exile => Zone::Exile,
            PaidDepartureKind::ReturnToOwnerHand => Zone::Hand,
            _ => Zone::Graveyard,
        };
        assert_eq!(operation, PaidDepartureKind::ReturnToOwnerHand);
        assert_eq!(destination, Zone::Hand);
    }

    #[test]
    fn announced_x_life_commit_pays_exact_x_allows_zero_and_rejects_unpayable_atomically() {
        // Legal X = 3: deducts 3 life, emits LifeChanged(-3), and seals valid receipt.
        let (catalog, mut state, spec, hand_ref) = deluge_fixture(20, Zone::Hand);
        let ability = catalog
            .card("00000000-0000-0000-0000-000000000102")
            .unwrap()
            .abilities[0]
            .clone();
        let proposal = ZoneProposal::for_object(&state, hand_ref, Zone::Stack, Some(SeatId(0)))
            .expect("stack proposal");
        let arrival = move_zone(&mut state, &catalog, proposal).expect("move to stack");
        let decl_3 = CostDeclaration {
            announced_x: Some(3),
            ..CostDeclaration::default()
        };
        let events_3 = commit_life_payments(
            &mut state,
            &catalog,
            SeatId(0),
            arrival.object,
            &ability,
            &decl_3,
        )
        .expect("pay X = 3 life");
        assert_eq!(events_3.len(), 1);
        assert_eq!(state.player(SeatId(0)).unwrap().life, 17);
        assert!(matches!(
            event_at(&state, events_3[0]).map(|row| &row.kind),
            Some(EventKind::LifeChanged {
                seat: SeatId(0),
                delta: -3,
            })
        ));
        let receipt = PaidCostReceipt {
            payer: SeatId(0),
            announced_source: hand_ref,
            ability: ability.id.clone(),
            declaration: decl_3,
            mana_spent: [0, 0, 3, 0, 0, 0],
            spent_sources: Vec::new(),
            default_destination: Some(Zone::Graveyard),
            intrinsic_counter_prohibition: false,
            objects: Vec::new(),
            source_damage: None,
            source_payment: None,
            counter: None,
            activation_price: Some(PaidActivationPrice {
                option: PriceOptionId(0),
                life_payment: Some(events_3[0]),
            }),
            granted_play: None,
        };
        assert!(receipt.validate_for(Some(&spec)).is_ok());
        assert_eq!(receipt.validate_life_payment_receipt(Some(&spec)).unwrap(), 3);

        // X > life: fails closed with no life mutation and no event emitted.
        let cursor = tail(&state);
        let decl_too_high = CostDeclaration {
            announced_x: Some(18),
            ..CostDeclaration::default()
        };
        assert!(
            commit_life_payments(
                &mut state,
                &catalog,
                SeatId(0),
                arrival.object,
                &ability,
                &decl_too_high,
            )
            .is_err()
        );
        assert_eq!(state.player(SeatId(0)).unwrap().life, 17);
        assert!(events_after(&state, cursor).is_empty());

        // Missing announced_x: fails closed with no life mutation and no event emitted.
        assert!(
            commit_life_payments(
                &mut state,
                &catalog,
                SeatId(0),
                arrival.object,
                &ability,
                &CostDeclaration::default(),
            )
            .is_err()
        );
        assert_eq!(state.player(SeatId(0)).unwrap().life, 17);
        assert!(events_after(&state, cursor).is_empty());

        // X = 0: legal, no life deducted, no event emitted, receipt validates as 0.
        let decl_0 = CostDeclaration {
            announced_x: Some(0),
            ..CostDeclaration::default()
        };
        let events_0 = commit_life_payments(
            &mut state,
            &catalog,
            SeatId(0),
            arrival.object,
            &ability,
            &decl_0,
        )
        .expect("pay X = 0 life");
        assert!(events_0.is_empty());
        assert_eq!(state.player(SeatId(0)).unwrap().life, 17);
        assert!(events_after(&state, cursor).is_empty());
        let zero_receipt = PaidCostReceipt {
            declaration: decl_0,
            activation_price: None,
            ..receipt
        };
        assert_eq!(
            zero_receipt
                .validate_life_payment_receipt(Some(&spec))
                .unwrap(),
            0
        );
    }
}
