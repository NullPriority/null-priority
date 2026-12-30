//! Shared public reductions at the requested layer boundary.

use std::collections::BTreeMap;

use super::facts::battlefield_card;
use super::forms::{EarlyFacts, early_facts};
use super::modifiers::ResultValues;
use super::predicates::PredicateFacts;
use super::{
    CharacteristicRead, EffectiveCreature, MatchContext, definition, effective_creature, matches,
};
use crate::game::artifacts::quantity::{
    ConditionSubject, EffectiveStat, PublicCondition, QuantityModifier, QueryDomain, QueryQuantity,
    QueryReduction,
};
use crate::game::artifacts::{AbilityKind, CardType, Catalog};
use crate::game::attachments::current_object_attachment;
use crate::game::events::{controller_created_token_this_turn, counter_name};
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
    read_target_stat(state, catalog, source, characteristic)
}

/// Read only the nominated live battlefield incarnation, before any movement.
pub fn read_target_stat(
    state: &State,
    catalog: &Catalog,
    target: ObjectRef,
    characteristic: EffectiveStat,
) -> Result<Option<i32>, Error> {
    let Some(value) = live_creature_stats(state, catalog, target)? else {
        return Ok(None);
    };
    Ok(Some(match characteristic {
        EffectiveStat::Power => value.power,
        EffectiveStat::Toughness => value.toughness,
    }))
}

/// Read a quantity for a consumer whose operand range is a signed stat.
pub fn read_quantity(
    state: &State,
    catalog: &Catalog,
    quantity: &QueryQuantity,
    context: MatchContext,
    stage: ReadStage,
) -> Result<Option<i32>, Error> {
    read_quantity_wide(state, catalog, quantity, context, stage)?
        .map(|value| {
            i32::try_from(value)
                .map_err(|_| invalid_state("quantity exceeds the supported operand range"))
        })
        .transpose()
}

/// Read one staged quantity before the consumer applies its output range or floor.
/// None means the exact attachment receiver or hand controller is unavailable.
pub fn read_quantity_wide(
    state: &State,
    catalog: &Catalog,
    quantity: &QueryQuantity,
    context: MatchContext,
    stage: ReadStage,
) -> Result<Option<i64>, Error> {
    if (quantity.domain != QueryDomain::ControllerHandCount
        && quantity.predicate.zones.as_slice() != [Zone::Battlefield])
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
        QueryDomain::ControllerDevotion(color) => {
            quantity.validate()?;
            let Some(controller) =
                active_controller(state, context.controller, "devotion requires a known controller")?
            else {
                return Ok(None);
            };
            state
                .battlefield()
                .filter(|card| {
                    card.controller == controller && !card.phased_out && !card.face_down
                })
                .try_fold(0i64, |total, card| {
                    let symbols = definition(catalog, card)?
                        .mana_cost
                        .map_or(0, |cost| cost.colored[color.index()]);
                    checked_add_i64(
                        total,
                        i64::from(symbols),
                        "devotion exceeds the supported integer range",
                    )
                })
                .map(Some)
        }
        QueryDomain::ControllerHandCount => {
            quantity.validate()?;
            let Some(controller) = active_controller(
                state,
                context.controller,
                "hand count requires a known controller",
            )?
            else {
                return Ok(None);
            };
            i64::try_from(state.objects_in(controller, Zone::Hand).len())
                .map(Some)
                .map_err(|_| invalid_state("hand count exceeds the supported integer range"))
        }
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

fn active_controller(
    state: &State,
    controller: SeatId,
    detail: &'static str,
) -> Result<Option<SeatId>, Error> {
    let player = state.player(controller).map_err(|_| invalid_state(detail))?;
    Ok(player.in_game.then_some(player.id))
}

fn checked_add_i64(lhs: i64, rhs: i64, detail: &'static str) -> Result<i64, Error> {
    lhs.checked_add(rhs).ok_or_else(|| invalid_state(detail))
}

fn battlefield_object(state: &State, reference: ObjectRef) -> Result<Option<&Card>, Error> {
    battlefield_card(state, reference)
}

fn live_creature_stats(
    state: &State,
    catalog: &Catalog,
    target: ObjectRef,
) -> Result<Option<EffectiveCreature>, Error> {
    let Some(card) = battlefield_object(state, target)? else {
        return Ok(None);
    };
    effective_creature(state, catalog, card.reference())?
        .ok_or_else(|| unsupported("the live object has no admitted creature P/T"))
        .map(Some)
}

fn reduce<'a>(
    frame: &CharacteristicRead<'a>,
    quantity: &QueryQuantity,
    context: MatchContext,
    stage: ReadStage,
    members: impl Iterator<Item = Result<Option<&'a Card>, Error>>,
) -> Result<i64, Error> {
    let mut count = 0i64;
    let mut maximum: Option<i32> = None;
    let mut sum = 0i64;
    let mut name_counts = BTreeMap::<String, i64>::new();
    let mut largest_group = 0i64;
    for member in members {
        let Some(card) = member? else { continue };
        let (completed, stable_name) = match stage {
            ReadStage::StablePublic => {
                let Some(card) = battlefield_object(frame.state(), card.reference())? else {
                    continue;
                };
                let early = early_facts(frame.state(), frame.catalog(), card)?;
                if !PredicateFacts::before_modifiers(card, &early)
                    .matches(&quantity.predicate, context)
                {
                    continue;
                }
                (None, Some(early.name()))
            }
            ReadStage::Complete => {
                let Some(facts) = frame.current(card.reference())? else {
                    continue;
                };
                if !matches(&facts, &quantity.predicate, context) {
                    continue;
                }
                (Some(facts), None)
            }
        };
        match quantity.reduction {
            QueryReduction::Count => {
                count = checked_add_i64(
                    count,
                    1,
                    "selected quantity exceeds the supported integer range",
                )?;
            }
            QueryReduction::MaximumNameCount => {
                let name = stable_name
                    .or_else(|| completed.as_ref().map(|facts| facts.name.as_str()))
                    .ok_or_else(|| invalid_state("name group requires an available object name"))?;
                if name.is_empty() {
                    continue;
                }
                let count = match name_counts.get_mut(name) {
                    Some(count) => {
                        *count = checked_add_i64(*count, 1, "name group count overflow")?;
                        *count
                    }
                    None => {
                        name_counts.insert(name.to_owned(), 1);
                        1
                    }
                };
                largest_group = largest_group.max(count);
            }
            QueryReduction::Maximum(characteristic) | QueryReduction::Sum(characteristic) => {
                let facts = completed
                    .ok_or_else(|| unsupported("stat reduction requires completed facts"))?;
                let value = match characteristic {
                    EffectiveStat::Power => facts.power,
                    EffectiveStat::Toughness => facts.toughness,
                }
                .ok_or_else(|| unsupported("selected object has no admitted creature P/T"))?;
                if matches!(quantity.reduction, QueryReduction::Sum(_)) {
                    sum = checked_add_i64(sum, i64::from(value), "stat sum overflow")?;
                } else {
                    maximum = Some(maximum.map_or(value, |prior| prior.max(value)));
                }
            }
        }
    }
    Ok(match quantity.reduction {
        QueryReduction::Count => count,
        QueryReduction::MaximumNameCount => largest_group,
        QueryReduction::Maximum(_) => i64::from(maximum.unwrap_or(0)),
        QueryReduction::Sum(_) => sum,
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
        PublicCondition::ControllerCreatedTokenThisTurn => Ok(controller_created_token_this_turn(
            state,
            context.controller,
        )),
        PublicCondition::ObjectMatches { subject, predicate } => {
            if predicate.needs_completed_facts() {
                return Err(unsupported(
                    "stable condition cannot read completed characteristics",
                ));
            }
            let reference = subject_ref(*subject)
                .ok_or_else(|| invalid_state("public condition has no bound object"))?;
            let Some(card) = battlefield_object(state, reference)? else {
                return Ok(false);
            };
            let early = early_facts(state, catalog, card)?;
            Ok(PredicateFacts::before_modifiers(card, &early).matches(predicate, context))
        }
        PublicCondition::QuantityAtLeast {
            subject,
            quantity,
            minimum,
        } => {
            let source = match quantity.domain {
                QueryDomain::Battlefield
                | QueryDomain::ControllerHandCount
                | QueryDomain::ControllerDevotion(_) => context.source,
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
        PublicCondition::SourceCounterAtLeast { counter, minimum } => {
            let source = context
                .source
                .ok_or_else(|| invalid_state("counter condition requires its exact source"))?;
            Ok(battlefield_object(state, source)?.is_some_and(|card| {
                card.counters
                    .get(counter_name(*counter))
                    .copied()
                    .unwrap_or(0)
                    >= *minimum
            }))
        }
        PublicCondition::ControllerControlsOwnCommander => Ok(state.battlefield().any(|card| {
            card.owner == context.controller
                && card.controller == context.controller
                && card.commander.is_some()
                && !card.phased_out
        })),
    }
}

pub(super) fn base_values(
    state: &State,
    catalog: &Catalog,
    card: &Card,
    early: &EarlyFacts<'_>,
    contextual_controller: SeatId,
) -> Result<ResultValues, Error> {
    let mut values = ResultValues::printed(early.printed);
    let context = MatchContext {
        controller: contextual_controller,
        source: Some(card.reference()),
    };
    for ability in early
        .printed
        .filter(|_| early.ability_loss_at.is_none())
        .into_iter()
        .flat_map(|printed| &printed.abilities)
    {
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
    if let Some((power, toughness)) = early.base_override {
        values.power = Some(power);
        values.toughness = Some(toughness);
    }
    if !early.has_type(CardType::Creature) {
        values.power = None;
        values.toughness = None;
    } else if values.power.is_none() || values.toughness.is_none() {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "admitted creature lacks a fixed or defined stat",
        ));
    }
    Ok(values)
}

/// Compute checked `(power, toughness)` deltas for a quantity-scaled modifier
/// at the stable public layer boundary (CR 611.2c / 613.4c).
pub fn quantity_stat_deltas(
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

/// Compare two live battlefield creatures' effective power/toughness (e.g. evolve).
/// Returns `Ok(None)` if either incarnation is no longer on the battlefield.
pub fn object_exceeds_reference_stats(
    state: &State,
    catalog: &Catalog,
    reference: ObjectRef,
    candidate: ObjectRef,
) -> Result<Option<bool>, Error> {
    let Some(ref_stats) = live_creature_stats(state, catalog, reference)? else {
        return Ok(None);
    };
    let Some(cand_stats) = live_creature_stats(state, catalog, candidate)? else {
        return Ok(None);
    };
    Ok(Some(
        cand_stats.power > ref_stats.power || cand_stats.toughness > ref_stats.toughness,
    ))
}

/// Count live, phased-in battlefield permanents controlled by `controller`
/// whose layer-4 types include `card_type` (e.g. land-count gates and scaling).
pub fn count_controlled_type(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    card_type: CardType,
) -> Result<i32, Error> {
    let mut count = 0i32;
    for card in state
        .battlefield()
        .filter(|card| card.controller == controller && !card.phased_out)
    {
        if early_facts(state, catalog, card)?.has_type(card_type) {
            count = count
                .checked_add(1)
                .ok_or_else(|| invalid_state("controlled permanent count overflow"))?;
        }
    }
    Ok(count)
}

fn invalid_state(detail: &'static str) -> Error {
    Error::new(ErrorCode::InvalidState, detail)
}

fn unsupported(detail: &'static str) -> Error {
    Error::new(ErrorCode::UnsupportedCapability, detail)
}
