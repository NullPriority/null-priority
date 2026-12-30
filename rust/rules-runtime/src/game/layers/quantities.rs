//! Shared public reductions at the requested layer boundary.

use super::facts::available_card;
use super::modifiers::ResultValues;
use super::predicates::PredicateFacts;
use super::{CharacteristicRead, MatchContext, definition, effective_creature, matches};
use crate::game::artifacts::quantity::{
    ConditionSubject, EffectiveStat, PublicCondition, QuantityModifier, QueryDomain, QueryQuantity,
    QueryReduction,
};
use crate::game::artifacts::{AbilityKind, CardDefinition, CardType, Catalog};
use crate::game::attachments::current_object_attachment;
use crate::game::state::{Card, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ReadStage {
    StablePublic,
    Complete,
}

/// Read the exact live battlefield source. Effects own permitted LKI fallback.
pub fn read_source_stat(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    characteristic: EffectiveStat,
) -> Result<Option<i32>, Error> {
    let Some(card) = battlefield_object(state, source)? else {
        return Ok(None);
    };
    let value = effective_creature(state, catalog, card.reference())?
        .ok_or_else(|| unsupported("the live source has no admitted creature P/T"))?;
    Ok(Some(match characteristic {
        EffectiveStat::Power => value.power,
        EffectiveStat::Toughness => value.toughness,
    }))
}

/// None denotes an unavailable exact attached receiver, not an empty collection.
pub fn read_quantity(
    state: &State,
    catalog: &Catalog,
    quantity: &QueryQuantity,
    context: MatchContext,
    stage: ReadStage,
) -> Result<Option<i32>, Error> {
    if quantity.predicate.zones.as_slice() != [Zone::Battlefield]
        || (stage == ReadStage::StablePublic && quantity.needs_completed_stats())
    {
        return Err(unsupported(
            "quantity is outside its admitted zone or fact stage",
        ));
    }
    if quantity.predicate.exclude_source && context.source.is_none() {
        return Err(invalid_state(
            "quantity exclusion requires an exact bound source",
        ));
    }
    let frame = CharacteristicRead::new(state, catalog);
    match quantity.domain {
        QueryDomain::Battlefield => reduce(
            &frame,
            quantity,
            context,
            stage,
            state
                .battlefield()
                .filter(|card| !card.phased_out)
                .map(|card| Ok(Some(card))),
        )
        .map(Some),
        QueryDomain::AttachedToSource => {
            let source = context.source.ok_or_else(|| {
                invalid_state("attached quantity requires an exact bound receiver")
            })?;
            let Some(receiver) = battlefield_object(state, source)? else {
                return Ok(None);
            };
            let attached = receiver.attachments.iter().map(|&reference| {
                let Some(card) = battlefield_object(state, reference)? else {
                    return Ok(None);
                };
                let Some(link) = current_object_attachment(state, reference)? else {
                    return Err(invalid_state("live attachment lost its reciprocal link"));
                };
                if link.recipient != source {
                    return Err(invalid_state(
                        "attachment quantity has a different receiver",
                    ));
                }
                Ok(Some(card))
            });
            reduce(&frame, quantity, context, stage, attached).map(Some)
        }
    }
}

fn battlefield_object(state: &State, reference: ObjectRef) -> Result<Option<&Card>, Error> {
    Ok(available_card(state, reference)?.filter(|card| card.zone == Zone::Battlefield))
}

fn reduce<'a>(
    frame: &CharacteristicRead<'a>,
    quantity: &QueryQuantity,
    context: MatchContext,
    stage: ReadStage,
    members: impl Iterator<Item = Result<Option<&'a Card>, Error>>,
) -> Result<i32, Error> {
    let mut count = 0i32;
    let mut maximum: Option<i32> = None;
    for member in members {
        let Some(card) = member? else { continue };
        let completed = match stage {
            ReadStage::StablePublic => {
                let Some(card) = battlefield_object(frame.state(), card.reference())? else {
                    continue;
                };
                let printed = definition(frame.catalog(), card)?;
                if !PredicateFacts::before_modifiers(card, printed)
                    .matches(&quantity.predicate, context)
                {
                    continue;
                }
                None
            }
            ReadStage::Complete => {
                let Some(facts) = frame.current(card.reference())? else {
                    continue;
                };
                if !matches(&facts, &quantity.predicate, context) {
                    continue;
                }
                Some(facts)
            }
        };
        match quantity.reduction {
            QueryReduction::Count => {
                count = count.checked_add(1).ok_or_else(|| {
                    invalid_state("selected quantity exceeds the supported integer range")
                })?;
            }
            QueryReduction::Maximum(characteristic) => {
                let facts =
                    completed.ok_or_else(|| unsupported("maximum requires completed facts"))?;
                let value = match characteristic {
                    EffectiveStat::Power => facts.power,
                    EffectiveStat::Toughness => facts.toughness,
                }
                .ok_or_else(|| unsupported("selected object has no admitted creature P/T"))?;
                maximum = Some(maximum.map_or(value, |prior| prior.max(value)));
            }
        }
    }
    Ok(match quantity.reduction {
        QueryReduction::Count => count,
        QueryReduction::Maximum(_) => maximum.unwrap_or(0),
    })
}

/// Evaluate an admitted source or recipient condition before additive P/T.
pub fn public_condition_holds(
    state: &State,
    catalog: &Catalog,
    condition: &PublicCondition,
    context: MatchContext,
    recipient: Option<ObjectRef>,
) -> Result<bool, Error> {
    let subject_ref = |subject| match subject {
        ConditionSubject::Source => context.source,
        ConditionSubject::Recipient => recipient,
    };
    match condition {
        PublicCondition::ObjectMatches { subject, predicate } => {
            if predicate.power.is_some() {
                return Err(unsupported("stable condition cannot read completed P/T"));
            }
            let reference = subject_ref(*subject)
                .ok_or_else(|| invalid_state("public condition has no bound object"))?;
            let Some(card) = battlefield_object(state, reference)? else {
                return Ok(false);
            };
            let printed = definition(catalog, card)?;
            Ok(PredicateFacts::before_modifiers(card, printed).matches(predicate, context))
        }
        PublicCondition::QuantityAtLeast {
            subject,
            quantity,
            minimum,
        } => {
            let source = match quantity.domain {
                QueryDomain::Battlefield => context.source,
                QueryDomain::AttachedToSource => Some(
                    subject_ref(*subject)
                        .ok_or_else(|| invalid_state("attached condition has no bound receiver"))?,
                ),
            };
            let context = MatchContext { source, ..context };
            Ok(
                read_quantity(state, catalog, quantity, context, ReadStage::StablePublic)?
                    .is_some_and(|value| value >= *minimum),
            )
        }
    }
}

pub(super) fn base_values(
    state: &State,
    catalog: &Catalog,
    card: &Card,
    printed: &CardDefinition,
    contextual_controller: SeatId,
) -> Result<ResultValues, Error> {
    let mut values = ResultValues::printed(printed);
    let context = MatchContext {
        controller: contextual_controller,
        source: Some(card.reference()),
    };
    for ability in &printed.abilities {
        let AbilityKind::StatDefinition { definition } = &ability.kind else {
            continue;
        };
        let quantity = read_quantity(
            state,
            catalog,
            &definition.quantity,
            context,
            ReadStage::StablePublic,
        )?
        .ok_or_else(|| {
            invalid_state("characteristic definition requires available public facts")
        })?;
        let slot = match definition.characteristic {
            EffectiveStat::Power => &mut values.power,
            EffectiveStat::Toughness => &mut values.toughness,
        };
        if slot.replace(quantity).is_some() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "base stat defined more than once",
            ));
        }
    }
    if printed.has_type(CardType::Creature)
        && (values.power.is_none() || values.toughness.is_none())
    {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "admitted creature lacks a fixed or defined stat",
        ));
    }
    Ok(values)
}

pub(super) fn quantity_stat_deltas(
    state: &State,
    catalog: &Catalog,
    modifier: &QuantityModifier,
    context: MatchContext,
) -> Result<Option<(i32, i32)>, Error> {
    let Some(quantity) = read_quantity(
        state,
        catalog,
        &modifier.quantity,
        context,
        ReadStage::StablePublic,
    )?
    else {
        return Ok(None);
    };
    let multiply = |coefficient: i32| {
        coefficient.checked_mul(quantity).ok_or_else(|| {
            invalid_state("quantity-based P/T delta exceeds the supported integer range")
        })
    };
    Ok(Some((
        multiply(modifier.power_per)?,
        multiply(modifier.toughness_per)?,
    )))
}

fn invalid_state(detail: &'static str) -> Error {
    Error::new(ErrorCode::InvalidState, detail)
}

fn unsupported(detail: &'static str) -> Error {
    Error::new(ErrorCode::UnsupportedCapability, detail)
}
