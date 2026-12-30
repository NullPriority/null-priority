//! Shared public reductions at the requested layer boundary.

use std::collections::{BTreeMap, BTreeSet};

use super::facts::battlefield_card;
use super::forms::{EarlyFacts, early_facts};
use super::keyword_order::grant_keywords;
use super::modifiers::ResultValues;
use super::predicates::PredicateFacts;
use super::{
    CharacteristicRead, EffectiveCreature, MatchContext, definition, effective_creature, matches,
};
use crate::game::artifacts::quantity::{
    ConditionSubject, EffectiveStat, PublicCondition, QuantityModifier, QueryDomain, QueryQuantity,
    QueryReduction, TurnMetric, ZoneScope,
};
use crate::game::artifacts::{AbilityKind, CardType, Catalog, ManaColor, ObjectPredicate};
use crate::game::attachments::current_object_attachment;
use crate::game::combat::CombatEvent;
use crate::game::events::{self, Event, EventKind, controller_created_token_this_turn, counter_name};
use crate::game::scheduler::SchedulerEvent;
use crate::game::state::{Card, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode};

/// Canonical five basic land subtypes for Domain (CR 305.6).
pub const BASIC_LAND_TYPES: [&str; 5] = ["plains", "island", "swamp", "mountain", "forest"];

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ReadStage {
    StablePublic,
    Complete,
}

/// Extended reduction vocabulary matching `QueryReduction`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ExtendedReduction {
    Count,
    MaximumNameCount,
    Maximum(EffectiveStat),
    Minimum(EffectiveStat),
    Sum(EffectiveStat),
    DistinctTypes,
    DistinctSubtypes,
    DistinctColors,
    MaximumManaValue,
}

impl From<QueryReduction> for ExtendedReduction {
    fn from(reduction: QueryReduction) -> Self {
        match reduction {
            QueryReduction::Count => Self::Count,
            QueryReduction::MaximumNameCount => Self::MaximumNameCount,
            QueryReduction::Maximum(stat) => Self::Maximum(stat),
            QueryReduction::Minimum(stat) => Self::Minimum(stat),
            QueryReduction::Sum(stat) => Self::Sum(stat),
            QueryReduction::DistinctTypes => Self::DistinctTypes,
            QueryReduction::DistinctSubtypes => Self::DistinctSubtypes,
            QueryReduction::DistinctColors => Self::DistinctColors,
            QueryReduction::MaximumManaValue => Self::MaximumManaValue,
        }
    }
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
    let zone_ok = match quantity.domain {
        QueryDomain::ControllerHandCount
        | QueryDomain::TurnHistory(_)
        | QueryDomain::SourceCounter { .. }
        | QueryDomain::ControllerExperienceCounters => true,
        domain => domain
            .expected_zone()
            .is_some_and(|expected| quantity.predicate.zones.as_slice() == [expected]),
    };
    if !zone_ok || (stage == ReadStage::StablePublic && quantity.needs_completed_stats()) {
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
            count_devotion(state, catalog, context.controller, &[color])
        }
        QueryDomain::ControllerDevotionColors(colors) => {
            quantity.validate()?;
            count_devotion(state, catalog, context.controller, &colors.to_colors())
        }
        QueryDomain::BasicLandTypes { scope } => {
            quantity.validate()?;
            count_scoped_distinct_basic_land_types(state, catalog, context.controller, scope)
        }
        QueryDomain::Graveyard {
            scope: ZoneScope::Controller,
        } if quantity.reduction == QueryReduction::DistinctTypes
            && quantity.predicate
                == ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                } =>
        {
            quantity.validate()?;
            count_graveyard_distinct_types(state, catalog, context.controller)
        }
        QueryDomain::Graveyard { scope }
        | QueryDomain::Exile { scope }
        | QueryDomain::Library { scope }
        | QueryDomain::Hand { scope } => {
            quantity.validate()?;
            let zone = quantity
                .domain
                .expected_zone()
                .ok_or_else(|| invalid_state("zone domain lacks expected zone"))?;
            if quantity.reduction != QueryReduction::Count {
                let seats: Vec<SeatId> = match scope {
                    ZoneScope::Controller => {
                        let Some(controller) = active_controller(
                            state,
                            context.controller,
                            "zone count requires a known active seat",
                        )?
                        else {
                            return Ok(None);
                        };
                        vec![controller]
                    }
                    ZoneScope::AllPlayers => state
                        .players()
                        .iter()
                        .filter(|player| player.in_game)
                        .map(|player| player.id)
                        .collect(),
                    ZoneScope::Opponent => {
                        let Some(controller) = active_controller(
                            state,
                            context.controller,
                            "zone count requires a known active seat",
                        )?
                        else {
                            return Ok(None);
                        };
                        state
                            .players()
                            .iter()
                            .filter(|player| player.in_game && player.id != controller)
                            .map(|player| player.id)
                            .collect()
                    }
                };
                let mut card_ids = Vec::new();
                for seat in seats {
                    card_ids.extend_from_slice(state.objects_in(seat, zone));
                }
                let members = card_ids.into_iter().map(|id| Ok(state.card(id)));
                return reduce_extended(
                    &frame,
                    &quantity.predicate,
                    ExtendedReduction::from(quantity.reduction),
                    context,
                    stage,
                    members,
                )
                .map(Some);
            }
            match scope {
                ZoneScope::Controller => count_zone_objects(
                    state,
                    catalog,
                    Some(context.controller),
                    zone,
                    &quantity.predicate,
                    context,
                    stage,
                ),
                ZoneScope::AllPlayers => count_zone_objects(
                    state,
                    catalog,
                    None,
                    zone,
                    &quantity.predicate,
                    context,
                    stage,
                ),
                ZoneScope::Opponent => {
                    let Some(controller) = active_controller(
                        state,
                        context.controller,
                        "zone count requires a known active seat",
                    )?
                    else {
                        return Ok(None);
                    };
                    let opponents: Vec<SeatId> = state
                        .players()
                        .iter()
                        .filter(|player| player.in_game && player.id != controller)
                        .map(|player| player.id)
                        .collect();
                    let mut total = 0i64;
                    for opponent in opponents {
                        if let Some(count) = count_zone_objects(
                            state,
                            catalog,
                            Some(opponent),
                            zone,
                            &quantity.predicate,
                            context,
                            stage,
                        )? {
                            total = checked_add_i64(
                                total,
                                count,
                                "zone count exceeds the supported integer range",
                            )?;
                        }
                    }
                    Ok(Some(total))
                }
            }
        }
        QueryDomain::TurnHistory(metric) => {
            quantity.validate()?;
            read_turn_history(state, context.controller, metric)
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
        QueryDomain::SourceCounter { counter } => {
            quantity.validate()?;
            let Some(source) = context.source else {
                return Ok(None);
            };
            let Some(card) = battlefield_object(state, source)? else {
                return Ok(None);
            };
            let count = card
                .counters
                .get(counter_name(counter))
                .copied()
                .unwrap_or(0);
            Ok(Some(i64::from(count)))
        }
        QueryDomain::ControllerExperienceCounters => {
            quantity.validate()?;
            let Some(controller) = active_controller(
                state,
                context.controller,
                "experience counter count requires a known controller",
            )?
            else {
                return Ok(None);
            };
            let count = state.player_experience(controller).map_err(|_| {
                invalid_state("experience counter count requires a known controller")
            })?;
            Ok(Some(i64::from(count)))
        }
        QueryDomain::Battlefield => reduce_extended(
            &frame,
            &quantity.predicate,
            ExtendedReduction::from(quantity.reduction),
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
            reduce_extended(
                &frame,
                &quantity.predicate,
                ExtendedReduction::from(quantity.reduction),
                context,
                stage,
                attached,
            )
            .map(Some)
        }
    }
}

/// CR 700.5: Count single- or multi-color devotion across phased-in, face-up
/// battlefield permanents controlled by `controller`. Each colored mana symbol
/// counts at most once even when multiple colors are requested.
pub fn count_devotion(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    colors: &[ManaColor],
) -> Result<Option<i64>, Error> {
    let mut color_mask = [false; 5];
    for &color in colors {
        if color != ManaColor::Colorless {
            color_mask[color.index()] = true;
        }
    }
    let Some(controller) =
        active_controller(state, controller, "devotion requires a known controller")?
    else {
        return Ok(None);
    };
    state
        .battlefield()
        .filter(|card| card.controller == controller && !card.phased_out && !card.face_down)
        .try_fold(0i64, |total, card| {
            let symbols: u64 = definition(catalog, card)?.mana_cost.map_or(0, |cost| {
                color_mask
                    .iter()
                    .enumerate()
                    .filter(|(_, included)| **included)
                    .map(|(index, _)| u64::from(cost.colored[index]))
                    .sum()
            });
            let delta = i64::try_from(symbols)
                .map_err(|_| invalid_state("devotion exceeds the supported integer range"))?;
            checked_add_i64(total, delta, "devotion exceeds the supported integer range")
        })
        .map(Some)
}

/// Unified zone object count for battlefield, hand, graveyard, exile, and command.
/// Pass `seat = None` to aggregate across all in-game seats.
pub fn count_zone_objects(
    state: &State,
    catalog: &Catalog,
    seat: Option<SeatId>,
    zone: Zone,
    predicate: &ObjectPredicate,
    context: MatchContext,
    stage: ReadStage,
) -> Result<Option<i64>, Error> {
    if matches!(zone, Zone::Stack | Zone::Outside) {
        return Err(unsupported(
            "zone count requires an indexed game zone (battlefield/hand/graveyard/exile/command)",
        ));
    }
    if stage == ReadStage::StablePublic && predicate.needs_completed_facts() {
        return Err(unsupported(
            "zone count cannot read completed characteristics at stable public stage",
        ));
    }
    let frame = CharacteristicRead::new(state, catalog);
    let seats: Vec<SeatId> = match seat {
        Some(target) => {
            let Some(active) = active_controller(
                state,
                target,
                "zone count requires a known active seat",
            )?
            else {
                return Ok(None);
            };
            vec![active]
        }
        None => state
            .players()
            .iter()
            .filter(|player| player.in_game)
            .map(|player| player.id)
            .collect(),
    };
    let mut total = 0i64;
    for seat_id in seats {
        let members = state.objects_in(seat_id, zone).iter().map(|&id| {
            let Some(card) = state.card(id) else {
                return Ok(None);
            };
            if zone == Zone::Battlefield && card.phased_out {
                return Ok(None);
            }
            Ok(Some(card))
        });
        let count = reduce_extended(
            &frame,
            predicate,
            ExtendedReduction::Count,
            context,
            stage,
            members,
        )?;
        total = checked_add_i64(total, count, "zone count exceeds the supported integer range")?;
    }
    Ok(Some(total))
}

/// Delirium helper: count distinct `CardType` values (including `CardType::Kindred`)
/// among cards in `owner`'s graveyard (CR 308.1).
pub fn count_graveyard_distinct_types(
    state: &State,
    catalog: &Catalog,
    owner: SeatId,
) -> Result<Option<i64>, Error> {
    let Some(owner) = active_controller(state, owner, "delirium requires a known graveyard owner")?
    else {
        return Ok(None);
    };
    let mut distinct = BTreeSet::<CardType>::new();
    for &id in state.objects_in(owner, Zone::Graveyard) {
        let Some(card) = state.card(id) else {
            continue;
        };
        let early = early_facts(state, catalog, card)?;
        for &kind in early.types.iter() {
            distinct.insert(kind);
        }
    }
    i64::try_from(distinct.len())
        .map(Some)
        .map_err(|_| invalid_state("distinct graveyard type count overflow"))
}

/// Domain helper (CR 305.6): count distinct basic land types among phased-in
/// lands controlled by `controller`.
pub fn count_controlled_distinct_basic_land_types(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
) -> Result<Option<i64>, Error> {
    count_scoped_distinct_basic_land_types(state, catalog, controller, ZoneScope::Controller)
}

fn count_scoped_distinct_basic_land_types(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    scope: ZoneScope,
) -> Result<Option<i64>, Error> {
    let Some(controller) =
        active_controller(state, controller, "domain requires a known controller")?
    else {
        return Ok(None);
    };
    let mut found = [false; 5];
    for card in state.battlefield().filter(|card| {
        !card.phased_out
            && state
                .player(card.controller)
                .is_ok_and(|player| player.in_game)
            && scope.matches(controller, card.controller)
    }) {
        let early = early_facts(state, catalog, card)?;
        if !early.has_type(CardType::Land) {
            continue;
        }
        for (slot, land_type) in found.iter_mut().zip(BASIC_LAND_TYPES.iter()) {
            if !*slot && early.has_subtype(land_type) {
                *slot = true;
            }
        }
        if found.iter().all(|present| *present) {
            break;
        }
    }
    Ok(Some(found.into_iter().filter(|present| *present).count() as i64))
}

fn active_controller(
    state: &State,
    controller: SeatId,
    detail: &'static str,
) -> Result<Option<SeatId>, Error> {
    let player = state.player(controller).map_err(|_| invalid_state(detail))?;
    Ok(player.in_game.then_some(player.id))
}

pub(crate) fn checked_add_i64(lhs: i64, rhs: i64, detail: &'static str) -> Result<i64, Error> {
    lhs.checked_add(rhs).ok_or_else(|| invalid_state(detail))
}

#[allow(dead_code)]
pub(crate) fn checked_mul_i64(lhs: i64, rhs: i64, detail: &'static str) -> Result<i64, Error> {
    lhs.checked_mul(rhs).ok_or_else(|| invalid_state(detail))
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

pub(crate) fn reduce_extended<'a>(
    frame: &CharacteristicRead<'a>,
    predicate: &ObjectPredicate,
    reduction: ExtendedReduction,
    context: MatchContext,
    stage: ReadStage,
    members: impl Iterator<Item = Result<Option<&'a Card>, Error>>,
) -> Result<i64, Error> {
    let mut count = 0i64;
    let mut maximum: Option<i32> = None;
    let mut minimum: Option<i32> = None;
    let mut sum = 0i64;
    let mut name_counts = BTreeMap::<String, i64>::new();
    let mut largest_group = 0i64;
    let mut distinct_types = BTreeSet::<CardType>::new();
    let mut distinct_subtypes = BTreeSet::<String>::new();
    let mut distinct_colors = [false; 5];
    let mut maximum_mana_value: Option<u32> = None;
    for member in members {
        let Some(card) = member? else { continue };
        let (completed, stable) = match stage {
            ReadStage::StablePublic => {
                let early = early_facts(frame.state(), frame.catalog(), card)?;
                if !PredicateFacts::before_modifiers(card, &early).matches(predicate, context) {
                    continue;
                }
                (None, Some(early))
            }
            ReadStage::Complete => {
                let Some(facts) = frame.current(card.reference())? else {
                    continue;
                };
                if !matches(&facts, predicate, context) {
                    continue;
                }
                (Some(facts), None)
            }
        };
        match reduction {
            ExtendedReduction::Count => {
                count = checked_add_i64(
                    count,
                    1,
                    "selected quantity exceeds the supported integer range",
                )?;
            }
            ExtendedReduction::MaximumNameCount => {
                let name = stable
                    .as_ref()
                    .map(EarlyFacts::name)
                    .or_else(|| completed.as_ref().map(|facts| facts.name.as_str()))
                    .ok_or_else(|| invalid_state("name group requires an available object name"))?;
                if name.is_empty() {
                    continue;
                }
                let next_count = match name_counts.get_mut(name) {
                    Some(entry) => {
                        *entry = checked_add_i64(*entry, 1, "name group count overflow")?;
                        *entry
                    }
                    None => {
                        name_counts.insert(name.to_owned(), 1);
                        1
                    }
                };
                largest_group = largest_group.max(next_count);
            }
            ExtendedReduction::DistinctTypes => {
                if let Some(early) = &stable {
                    distinct_types.extend(early.types.iter().copied());
                } else if let Some(facts) = &completed {
                    distinct_types.extend(facts.types.iter().copied());
                }
            }
            ExtendedReduction::DistinctSubtypes => {
                if let Some(early) = &stable {
                    distinct_subtypes
                        .extend(early.subtypes.iter().map(|subtype| subtype.to_ascii_lowercase()));
                } else if let Some(facts) = &completed {
                    distinct_subtypes
                        .extend(facts.subtypes.iter().map(|subtype| subtype.to_ascii_lowercase()));
                }
            }
            ExtendedReduction::DistinctColors => {
                let colors = stable
                    .as_ref()
                    .map(|early| early.colors.as_ref())
                    .or_else(|| completed.as_ref().map(|facts| facts.colors.as_slice()))
                    .unwrap_or(&[]);
                for &color in colors {
                    if color != ManaColor::Colorless {
                        distinct_colors[color.index()] = true;
                    }
                }
            }
            ExtendedReduction::MaximumManaValue => {
                let value = if let Some(early) = &stable {
                    early.mana_value()
                } else if let Some(facts) = &completed {
                    facts.mana_value.ok_or_else(|| {
                        invalid_state("maximum_mana_value requires an available mana value")
                    })?
                } else {
                    continue;
                };
                maximum_mana_value = Some(maximum_mana_value.map_or(value, |prior| prior.max(value)));
            }
            ExtendedReduction::Maximum(characteristic)
            | ExtendedReduction::Minimum(characteristic)
            | ExtendedReduction::Sum(characteristic) => {
                let facts = completed
                    .ok_or_else(|| unsupported("stat reduction requires completed facts"))?;
                let value = match characteristic {
                    EffectiveStat::Power => facts.power,
                    EffectiveStat::Toughness => facts.toughness,
                }
                .ok_or_else(|| unsupported("selected object has no admitted creature P/T"))?;
                match reduction {
                    ExtendedReduction::Sum(_) => {
                        sum = checked_add_i64(sum, i64::from(value), "stat sum overflow")?;
                    }
                    ExtendedReduction::Maximum(_) => {
                        maximum = Some(maximum.map_or(value, |prior| prior.max(value)));
                    }
                    ExtendedReduction::Minimum(_) => {
                        minimum = Some(minimum.map_or(value, |prior| prior.min(value)));
                    }
                    ExtendedReduction::Count
                    | ExtendedReduction::MaximumNameCount
                    | ExtendedReduction::DistinctTypes
                    | ExtendedReduction::DistinctSubtypes
                    | ExtendedReduction::DistinctColors
                    | ExtendedReduction::MaximumManaValue => {
                        unreachable!()
                    }
                }
            }
        }
    }
    Ok(match reduction {
        ExtendedReduction::Count => count,
        ExtendedReduction::MaximumNameCount => largest_group,
        ExtendedReduction::Maximum(_) => i64::from(maximum.unwrap_or(0)),
        ExtendedReduction::Minimum(_) => i64::from(minimum.unwrap_or(0)),
        ExtendedReduction::Sum(_) => sum,
        ExtendedReduction::DistinctTypes => i64::try_from(distinct_types.len())
            .map_err(|_| invalid_state("distinct type count overflow"))?,
        ExtendedReduction::DistinctSubtypes => i64::try_from(distinct_subtypes.len())
            .map_err(|_| invalid_state("distinct subtype count overflow"))?,
        ExtendedReduction::DistinctColors => {
            i64::try_from(distinct_colors.into_iter().filter(|present| *present).count())
                .map_err(|_| invalid_state("distinct color count overflow"))?
        }
        ExtendedReduction::MaximumManaValue => i64::from(maximum_mana_value.unwrap_or(0)),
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
            Ok(PredicateFacts::before_modifiers_with_state(
                state,
                catalog,
                card,
                &early,
                false,
                predicate.combat_state.is_some(),
                context.source,
            )
            .matches(predicate, context))
        }
        PublicCondition::QuantityAtLeast {
            subject,
            quantity,
            minimum,
        } => {
            let source = match quantity.domain {
                QueryDomain::Battlefield
                | QueryDomain::ControllerHandCount
                | QueryDomain::ControllerDevotion(_)
                | QueryDomain::ControllerDevotionColors(_)
                | QueryDomain::Graveyard { .. }
                | QueryDomain::Exile { .. }
                | QueryDomain::Library { .. }
                | QueryDomain::Hand { .. }
                | QueryDomain::BasicLandTypes { .. }
                | QueryDomain::TurnHistory(_)
                | QueryDomain::SourceCounter { .. }
                | QueryDomain::ControllerExperienceCounters => context.source,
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
        PublicCondition::All { conditions } => {
            for child in conditions {
                if !public_condition_holds(state, catalog, child, context, recipient)? {
                    return Ok(false);
                }
            }
            Ok(true)
        }
        PublicCondition::Any { conditions } => {
            for child in conditions {
                if public_condition_holds(state, catalog, child, context, recipient)? {
                    return Ok(true);
                }
            }
            Ok(false)
        }
        PublicCondition::QuantityAtMost { quantity, maximum } => Ok(
            read_quantity(state, catalog, quantity, context, ReadStage::StablePublic)?
                .is_some_and(|value| value <= *maximum),
        ),
        PublicCondition::ControllerTurn => Ok(state.active_player() == context.controller),
        PublicCondition::OtherTurn => Ok(state.active_player() != context.controller),
        PublicCondition::OpponentPoisonAtLeast { minimum } => Ok(state
            .players()
            .iter()
            .any(|player| {
                player.in_game && player.id != context.controller && player.poison >= *minimum
            })),
        PublicCondition::ControllerHasCitysBlessing => {
            Ok(state.has_citys_blessing(context.controller))
        }
        PublicCondition::SourceEnteredThisTurn => {
            let source = context.source.ok_or_else(|| {
                invalid_state("entered-this-turn condition requires its exact source")
            })?;
            let turn = state.turn_sequence();
            Ok(battlefield_object(state, source)?
                .is_some_and(|card| turn > 0 && card.entered_on == turn))
        }
        PublicCondition::ControllerIsMonarch => Ok(state.monarch() == Some(context.controller)),
        PublicCondition::ControllerLifeAtLeast { minimum } => {
            let player = state
                .player(context.controller)
                .map_err(|_| invalid_state("life condition requires a known seat"))?;
            Ok(player.in_game && player.life >= *minimum)
        }
        PublicCondition::ControllerLifeAtMost { maximum } => {
            let player = state
                .player(context.controller)
                .map_err(|_| invalid_state("life condition requires a known seat"))?;
            Ok(player.in_game && player.life <= *maximum)
        }
        PublicCondition::OpponentLifeAtMost { maximum } => Ok(state
            .players()
            .iter()
            .any(|player| {
                player.in_game && player.id != context.controller && player.life <= *maximum
            })),
        PublicCondition::SourceTotalCountersAtLeast { minimum } => {
            let source = context
                .source
                .ok_or_else(|| invalid_state("counter condition requires its exact source"))?;
            Ok(battlefield_object(state, source)?.is_some_and(|card| {
                card.counters
                    .values()
                    .copied()
                    .fold(0u32, u32::saturating_add)
                    >= *minimum
            }))
        }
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
    if card.zone == Zone::Battlefield && catalog.schema_version() >= 6 {
        if let Some(exc) = state
            .copied_token_form(card.reference())
            .and_then(|f| f.exception.as_ref())
        {
            grant_keywords(&mut values.keywords, &exc.add_keywords);
        }
    }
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
        let value = quantity
            .checked_add(definition.offset)
            .ok_or_else(|| invalid_state("stat definition offset overflow"))?;
        let slot = match definition.characteristic {
            EffectiveStat::Power => &mut values.power,
            EffectiveStat::Toughness => &mut values.toughness,
        };
        if slot.replace(value).is_some() {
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
    quantity_stat_deltas_excluding_recipient(state, catalog, modifier, context, None)
}

/// Compute checked `(power, toughness)` deltas while optionally excluding the
/// recipient permanent itself without clobbering `context.source` / `exclude_source`.
pub(super) fn quantity_stat_deltas_excluding_recipient(
    state: &State,
    catalog: &Catalog,
    modifier: &QuantityModifier,
    context: MatchContext,
    excluded_recipient: Option<ObjectRef>,
) -> Result<Option<(i32, i32)>, Error> {
    let quantity_opt = match (excluded_recipient, modifier.quantity.domain) {
        (Some(excluded), QueryDomain::Battlefield) => {
            if modifier.quantity.predicate.zones.as_slice() != [Zone::Battlefield]
                || modifier.quantity.needs_completed_stats()
            {
                return Err(unsupported(
                    "quantity is outside its admitted zone or fact stage",
                ));
            }
            if modifier.quantity.predicate.exclude_source && context.source.is_none() {
                return Err(invalid_state(
                    "quantity exclusion requires an exact bound source",
                ));
            }
            let frame = CharacteristicRead::new(state, catalog);
            let wide = reduce_extended(
                &frame,
                &modifier.quantity.predicate,
                ExtendedReduction::from(modifier.quantity.reduction),
                context,
                ReadStage::StablePublic,
                state
                    .battlefield()
                    .filter(|card| !card.phased_out && card.reference() != excluded)
                    .map(|card| Ok(Some(card))),
            )?;
            Some(
                i32::try_from(wide)
                    .map_err(|_| invalid_state("quantity exceeds the supported operand range"))?,
            )
        }
        (Some(excluded), QueryDomain::AttachedToSource) => {
            if modifier.quantity.predicate.zones.as_slice() != [Zone::Battlefield]
                || modifier.quantity.needs_completed_stats()
            {
                return Err(unsupported(
                    "quantity is outside its admitted zone or fact stage",
                ));
            }
            let source = context.source.ok_or_else(|| {
                invalid_state("attached quantity requires an exact bound receiver")
            })?;
            let Some(receiver) = battlefield_object(state, source)? else {
                return Ok(None);
            };
            let frame = CharacteristicRead::new(state, catalog);
            let attached = receiver.attachments.iter().map(|&reference| {
                if reference == excluded {
                    return Ok(None);
                }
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
            let wide = reduce_extended(
                &frame,
                &modifier.quantity.predicate,
                ExtendedReduction::from(modifier.quantity.reduction),
                context,
                ReadStage::StablePublic,
                attached,
            )?;
            Some(
                i32::try_from(wide)
                    .map_err(|_| invalid_state("quantity exceeds the supported operand range"))?,
            )
        }
        _ => read_quantity(
            state,
            catalog,
            &modifier.quantity,
            context,
            ReadStage::StablePublic,
        )?,
    };
    let Some(quantity) = quantity_opt else {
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

fn scope_matches(controller: SeatId, scope: ZoneScope, seat: SeatId) -> bool {
    match scope {
        ZoneScope::Controller => seat == controller,
        ZoneScope::Opponent => seat != controller,
        ZoneScope::AllPlayers => true,
    }
}

fn current_turn_events(state: &State) -> Result<Vec<&Event>, Error> {
    let current_turn = state.turn_sequence();
    let journal = events::journal(state);
    if events::has_event_time(state) {
        let mut rows = Vec::new();
        for row in journal {
            let stamp = events::event_time(state, row.id)
                .ok_or_else(|| invalid_state("event time index lacks a retained journal row"))?;
            if stamp.turn_sequence == current_turn {
                rows.push(row);
            }
        }
        return Ok(rows);
    }
    let mut seen_turn = (current_turn == 0).then_some(0);
    let mut found_current = current_turn == 0;
    let mut rows = Vec::new();
    for row in journal {
        if let EventKind::Scheduler(SchedulerEvent::TurnBegan { number, .. }) = row.kind {
            seen_turn = Some(number);
            if number == current_turn {
                found_current = true;
            }
            continue;
        }
        if seen_turn == Some(current_turn) {
            rows.push(row);
        }
    }
    if !found_current {
        return Err(invalid_state(
            "turn history lacks its current turn boundary",
        ));
    }
    Ok(rows)
}

fn read_turn_history(
    state: &State,
    controller: SeatId,
    metric: TurnMetric,
) -> Result<Option<i64>, Error> {
    let Some(active) = active_controller(
        state,
        controller,
        "quantity requires a known controller",
    )?
    else {
        return Ok(None);
    };
    let turn_rows = current_turn_events(state)?;
    let value: i64 = match metric {
        TurnMetric::OpponentsAttacked => {
            let mut attacked = BTreeSet::new();
            for row in turn_rows {
                if let EventKind::Combat(CombatEvent::AttackersDeclared {
                    player, attackers, ..
                }) = &row.kind
                    && *player == active
                {
                    for assignment in attackers {
                        if assignment.permanent.is_none() && assignment.defender != active {
                            attacked.insert(assignment.defender);
                        }
                    }
                }
            }
            i64::try_from(attacked.len())
                .map_err(|_| invalid_state("attacked opponents count overflow"))?
        }
        TurnMetric::SpellsCast { scope } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::SpellCast { seat, .. } = &row.kind
                    && scope_matches(active, scope, *seat)
                {
                    count = count
                        .checked_add(1)
                        .ok_or_else(|| invalid_state("spells cast count overflow"))?;
                }
            }
            count
        }
        TurnMetric::NoncreatureSpellsCast { scope } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::SpellCast { seat, facts, .. } = &row.kind
                    && scope_matches(active, scope, *seat)
                {
                    let facts = facts.as_ref().ok_or_else(|| {
                        invalid_state("noncreature spells cast history lacks spell characteristics")
                    })?;
                    if !facts.has_type(CardType::Creature) {
                        count = count.checked_add(1).ok_or_else(|| {
                            invalid_state("noncreature spells cast count overflow")
                        })?;
                    }
                }
            }
            count
        }
        TurnMetric::InstantOrSorcerySpellsCast { scope } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::SpellCast { seat, facts, .. } = &row.kind
                    && scope_matches(active, scope, *seat)
                {
                    let facts = facts.as_ref().ok_or_else(|| {
                        invalid_state(
                            "instant or sorcery spells cast history lacks spell characteristics",
                        )
                    })?;
                    if facts.has_type(CardType::Instant) || facts.has_type(CardType::Sorcery) {
                        count = count.checked_add(1).ok_or_else(|| {
                            invalid_state("instant or sorcery spells cast count overflow")
                        })?;
                    }
                }
            }
            count
        }
        TurnMetric::CardsDrawn { scope } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::CardDrawn { seat, .. } = &row.kind
                    && scope_matches(active, scope, *seat)
                {
                    count = count
                        .checked_add(1)
                        .ok_or_else(|| invalid_state("cards drawn count overflow"))?;
                }
            }
            count
        }
        TurnMetric::LifeGained { scope } => {
            let mut total = 0i64;
            for row in turn_rows {
                let gained = match &row.kind {
                    EventKind::LifeGained { seat, amount, .. }
                        if scope_matches(active, scope, *seat) =>
                    {
                        i64::from(*amount)
                    }
                    EventKind::LifeChanged { seat, delta }
                        if *delta > 0 && scope_matches(active, scope, *seat) =>
                    {
                        i64::from(*delta)
                    }
                    _ => continue,
                };
                total = total
                    .checked_add(gained)
                    .ok_or_else(|| invalid_state("life gained total overflow"))?;
            }
            total
        }
        TurnMetric::LifeLost { scope } => {
            let mut total = 0i64;
            for row in turn_rows {
                let lost = match &row.kind {
                    EventKind::LifeLost { seat, amount, .. }
                    | EventKind::EntryLifePaid { seat, amount }
                    | EventKind::ActivationLifePaid { seat, amount, .. }
                        if scope_matches(active, scope, *seat) =>
                    {
                        i64::from(*amount)
                    }
                    EventKind::LifeChanged { seat, delta }
                        if *delta < 0 && scope_matches(active, scope, *seat) =>
                    {
                        i64::from(*delta)
                            .checked_neg()
                            .ok_or_else(|| invalid_state("life lost delta overflow"))?
                    }
                    _ => continue,
                };
                total = total
                    .checked_add(lost)
                    .ok_or_else(|| invalid_state("life lost total overflow"))?;
            }
            total
        }
    };
    Ok(Some(value))
}

fn invalid_state(detail: &'static str) -> Error {
    Error::new(ErrorCode::InvalidState, detail)
}

fn unsupported(detail: &'static str) -> Error {
    Error::new(ErrorCode::UnsupportedCapability, detail)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        ActivationSpec, CardDefinition, CardProvenance, ManaCost, fixture_ability, fixture_catalog,
    };
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);
    const DUAL_LAND: &str = "30000000-0000-0000-0000-000000000001";
    const CREATURE_UG: &str = "30000000-0000-0000-0000-000000000002";
    const SMALL_CREATURE: &str = "30000000-0000-0000-0000-000000000003";
    const ENCHANTMENT_CARD: &str = "30000000-0000-0000-0000-000000000004";

    fn def(
        id: &str,
        name: &str,
        card_types: Vec<CardType>,
        subtypes: Vec<&str>,
        colors: Vec<ManaColor>,
        mana_cost: Option<ManaCost>,
        pt: Option<(i32, i32)>,
        ability: AbilityKind,
    ) -> CardDefinition {
        let pin = "2".repeat(64);
        CardDefinition {
            id: id.into(),
            name: name.into(),
            card_types,
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: subtypes.into_iter().map(str::to_owned).collect(),
            power: pt.map(|(p, _)| p),
            toughness: pt.map(|(_, t)| t),
            keywords: Vec::new(),
            color_identity: colors.clone(),
            colors,
            mana_cost,
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{id}:main"),
                ability,
                Vec::new(),
                Vec::new(),
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    #[test]
    fn devotion_domain_delirium_and_extended_reductions_work_with_checked_math() {
        let catalog = fixture_catalog(vec![
            def(
                DUAL_LAND,
                "Breeding Pool",
                vec![CardType::Land],
                vec!["forest", "island"],
                vec![],
                None,
                None,
                AbilityKind::Activated {
                    activation: ActivationSpec::from_v1(ManaColor::Green),
                },
            ),
            def(
                CREATURE_UG,
                "Simic Hybrid",
                vec![CardType::Creature],
                vec!["elf"],
                vec![ManaColor::Blue, ManaColor::Green],
                Some(ManaCost {
                    generic: 0,
                    colored: [0, 1, 0, 0, 2, 0],
                }),
                Some((4, 5)),
                AbilityKind::Spell,
            ),
            def(
                SMALL_CREATURE,
                "Grizzly",
                vec![CardType::Creature],
                vec!["bear"],
                vec![ManaColor::Green],
                Some(ManaCost {
                    generic: 0,
                    colored: [0, 0, 0, 0, 1, 0],
                }),
                Some((2, 2)),
                AbilityKind::Spell,
            ),
            def(
                ENCHANTMENT_CARD,
                "Study",
                vec![CardType::Enchantment],
                vec![],
                vec![ManaColor::Blue],
                Some(ManaCost {
                    generic: 0,
                    colored: [0, 1, 0, 0, 0, 0],
                }),
                None,
                AbilityKind::Spell,
            ),
        ])
        .unwrap();
        let make = |id: &str, zone: Zone| FixtureCard {
            definition: id.into(),
            owner: A,
            controller: A,
            zone,
            tapped: false,
            commander: false,
        };
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "quantities-test".into(),
                seed: 3,
                first_player: A,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    make(DUAL_LAND, Zone::Battlefield),
                    make(CREATURE_UG, Zone::Battlefield),
                    make(SMALL_CREATURE, Zone::Battlefield),
                    make(DUAL_LAND, Zone::Graveyard),
                    make(CREATURE_UG, Zone::Graveyard),
                    make(ENCHANTMENT_CARD, Zone::Graveyard),
                    make(ENCHANTMENT_CARD, Zone::Exile),
                ],
            },
        )
        .unwrap();

        assert_eq!(
            count_devotion(&state, &catalog, A, &[ManaColor::Green]).unwrap(),
            Some(3)
        );
        assert_eq!(
            count_devotion(&state, &catalog, A, &[ManaColor::Blue, ManaColor::Green]).unwrap(),
            Some(4)
        );
        assert_eq!(
            count_controlled_distinct_basic_land_types(&state, &catalog, A).unwrap(),
            Some(2)
        );
        assert_eq!(
            count_graveyard_distinct_types(&state, &catalog, A).unwrap(),
            Some(3)
        );
        let ctx = MatchContext {
            controller: A,
            source: None,
        };
        let any_exile = ObjectPredicate {
            zones: vec![Zone::Exile],
            ..ObjectPredicate::default()
        };
        assert_eq!(
            count_zone_objects(
                &state,
                &catalog,
                Some(A),
                Zone::Exile,
                &any_exile,
                ctx,
                ReadStage::StablePublic,
            )
            .unwrap(),
            Some(1)
        );
        assert_eq!(
            count_zone_objects(
                &state,
                &catalog,
                Some(B),
                Zone::Exile,
                &any_exile,
                ctx,
                ReadStage::StablePublic,
            )
            .unwrap(),
            Some(0)
        );
        assert!(
            count_zone_objects(
                &state,
                &catalog,
                Some(A),
                Zone::Stack,
                &any_exile,
                ctx,
                ReadStage::StablePublic,
            )
            .is_err()
        );

        let creatures = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        let frame = CharacteristicRead::new(&state, &catalog);
        let members = || state.battlefield().map(|card| Ok(Some(card)));
        assert_eq!(
            reduce_extended(
                &frame,
                &creatures,
                ExtendedReduction::Minimum(EffectiveStat::Power),
                ctx,
                ReadStage::Complete,
                members(),
            )
            .unwrap(),
            2
        );
        assert_eq!(
            reduce_extended(
                &frame,
                &creatures,
                ExtendedReduction::Maximum(EffectiveStat::Toughness),
                ctx,
                ReadStage::Complete,
                members(),
            )
            .unwrap(),
            5
        );
        assert_eq!(
            reduce_extended(
                &frame,
                &creatures,
                ExtendedReduction::Sum(EffectiveStat::Power),
                ctx,
                ReadStage::Complete,
                members(),
            )
            .unwrap(),
            6
        );
        assert!(checked_add_i64(i64::MAX, 1, "overflow").is_err());
        assert!(checked_mul_i64(i64::MAX, 2, "overflow").is_err());
    }

    #[test]
    fn scoped_domain_non_count_zone_reductions_and_fail_closed_unsupported_paths() {
        use crate::game::artifacts::Keyword;
        use crate::game::artifacts::quantity::TurnMetric;

        const SWAMP_LAND: &str = "30000000-0000-0000-0000-000000000005";
        let catalog = fixture_catalog(vec![
            def(
                DUAL_LAND,
                "Breeding Pool",
                vec![CardType::Land],
                vec!["forest", "island"],
                vec![],
                None,
                None,
                AbilityKind::Activated {
                    activation: ActivationSpec::from_v1(ManaColor::Green),
                },
            ),
            def(
                SWAMP_LAND,
                "Swamp",
                vec![CardType::Land],
                vec!["swamp"],
                vec![],
                None,
                None,
                AbilityKind::Activated {
                    activation: ActivationSpec::from_v1(ManaColor::Black),
                },
            ),
            def(
                CREATURE_UG,
                "Simic Hybrid",
                vec![CardType::Creature],
                vec!["elf"],
                vec![ManaColor::Blue, ManaColor::Green],
                Some(ManaCost {
                    generic: 0,
                    colored: [0, 1, 0, 0, 2, 0],
                }),
                Some((4, 5)),
                AbilityKind::Spell,
            ),
            def(
                ENCHANTMENT_CARD,
                "Study",
                vec![CardType::Enchantment],
                vec![],
                vec![ManaColor::Blue],
                Some(ManaCost {
                    generic: 0,
                    colored: [0, 1, 0, 0, 0, 0],
                }),
                None,
                AbilityKind::Spell,
            ),
        ])
        .unwrap();
        let make = |id: &str, owner: SeatId, zone: Zone| FixtureCard {
            definition: id.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        };
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "quantities-unsupported-test".into(),
                seed: 7,
                first_player: A,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    make(DUAL_LAND, A, Zone::Battlefield),
                    make(CREATURE_UG, A, Zone::Battlefield),
                    make(SWAMP_LAND, B, Zone::Battlefield),
                    make(DUAL_LAND, A, Zone::Graveyard),
                    make(ENCHANTMENT_CARD, A, Zone::Graveyard),
                    make(CREATURE_UG, B, Zone::Graveyard),
                ],
            },
        )
        .unwrap();
        let land_ref = state
            .battlefield()
            .find(|card| card.definition == DUAL_LAND)
            .unwrap()
            .reference();
        let ctx = MatchContext {
            controller: A,
            source: Some(land_ref),
        };
        let bf_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..ObjectPredicate::default()
        };
        let gy_pred = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            ..ObjectPredicate::default()
        };

        // Newly closed: BasicLandTypes Opponent / AllPlayers scopes.
        assert_eq!(
            read_quantity_wide(
                &state,
                &catalog,
                &QueryQuantity {
                    domain: QueryDomain::BasicLandTypes {
                        scope: ZoneScope::Controller,
                    },
                    predicate: bf_pred.clone(),
                    reduction: QueryReduction::Count,
                },
                ctx,
                ReadStage::StablePublic,
            )
            .unwrap(),
            Some(2)
        );
        assert_eq!(
            read_quantity_wide(
                &state,
                &catalog,
                &QueryQuantity {
                    domain: QueryDomain::BasicLandTypes {
                        scope: ZoneScope::Opponent,
                    },
                    predicate: bf_pred.clone(),
                    reduction: QueryReduction::Count,
                },
                ctx,
                ReadStage::StablePublic,
            )
            .unwrap(),
            Some(1)
        );
        assert_eq!(
            read_quantity_wide(
                &state,
                &catalog,
                &QueryQuantity {
                    domain: QueryDomain::BasicLandTypes {
                        scope: ZoneScope::AllPlayers,
                    },
                    predicate: bf_pred.clone(),
                    reduction: QueryReduction::Count,
                },
                ctx,
                ReadStage::StablePublic,
            )
            .unwrap(),
            Some(3)
        );

        // Newly closed: non-count zone reductions routed through reduce_extended.
        assert_eq!(
            read_quantity_wide(
                &state,
                &catalog,
                &QueryQuantity {
                    domain: QueryDomain::Graveyard {
                        scope: ZoneScope::AllPlayers,
                    },
                    predicate: gy_pred.clone(),
                    reduction: QueryReduction::DistinctTypes,
                },
                ctx,
                ReadStage::StablePublic,
            )
            .unwrap(),
            Some(3)
        );
        assert_eq!(
            read_quantity_wide(
                &state,
                &catalog,
                &QueryQuantity {
                    domain: QueryDomain::Graveyard {
                        scope: ZoneScope::Opponent,
                    },
                    predicate: gy_pred,
                    reduction: QueryReduction::DistinctTypes,
                },
                ctx,
                ReadStage::StablePublic,
            )
            .unwrap(),
            Some(1)
        );

        // Fail-closed unsupported sites.
        let completed_bf = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            keywords_all: vec![Keyword::Flying],
            ..ObjectPredicate::default()
        };
        let wrong_zone_qty = QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Hand],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        };
        assert_eq!(
            read_quantity_wide(&state, &catalog, &wrong_zone_qty, ctx, ReadStage::Complete)
                .unwrap_err()
                .code,
            ErrorCode::UnsupportedCapability
        );
        let turn_history_qty = QueryQuantity {
            domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                scope: ZoneScope::Controller,
            }),
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        };
        assert_eq!(
            read_quantity_wide(&state, &catalog, &turn_history_qty, ctx, ReadStage::Complete)
                .unwrap(),
            Some(0)
        );
        let invalid_turn_history_qty = QueryQuantity {
            domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                scope: ZoneScope::Controller,
            }),
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        };
        assert_eq!(
            read_quantity_wide(
                &state,
                &catalog,
                &invalid_turn_history_qty,
                ctx,
                ReadStage::Complete,
            )
            .unwrap_err()
            .code,
            ErrorCode::UnsupportedCapability
        );
        assert_eq!(
            count_zone_objects(
                &state,
                &catalog,
                Some(A),
                Zone::Stack,
                &bf_pred,
                ctx,
                ReadStage::StablePublic,
            )
            .unwrap_err()
            .code,
            ErrorCode::UnsupportedCapability
        );
        assert_eq!(
            count_zone_objects(
                &state,
                &catalog,
                Some(A),
                Zone::Battlefield,
                &completed_bf,
                ctx,
                ReadStage::StablePublic,
            )
            .unwrap_err()
            .code,
            ErrorCode::UnsupportedCapability
        );
        assert_eq!(
            read_target_stat(&state, &catalog, land_ref, EffectiveStat::Power)
                .unwrap_err()
                .code,
            ErrorCode::UnsupportedCapability
        );
        let frame = CharacteristicRead::new(&state, &catalog);
        let land_only = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Land],
            ..ObjectPredicate::default()
        };
        assert_eq!(
            reduce_extended(
                &frame,
                &bf_pred,
                ExtendedReduction::Maximum(EffectiveStat::Power),
                ctx,
                ReadStage::StablePublic,
                state.battlefield().map(|card| Ok(Some(card))),
            )
            .unwrap_err()
            .code,
            ErrorCode::UnsupportedCapability
        );
        assert_eq!(
            reduce_extended(
                &frame,
                &land_only,
                ExtendedReduction::Maximum(EffectiveStat::Power),
                ctx,
                ReadStage::Complete,
                state.battlefield().map(|card| Ok(Some(card))),
            )
            .unwrap_err()
            .code,
            ErrorCode::UnsupportedCapability
        );
        assert_eq!(
            public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::ObjectMatches {
                    subject: ConditionSubject::Source,
                    predicate: completed_bf.clone(),
                },
                ctx,
                None,
            )
            .unwrap_err()
            .code,
            ErrorCode::UnsupportedCapability
        );
        let completed_bf_qty = QuantityModifier {
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: completed_bf.clone(),
                reduction: QueryReduction::Count,
            },
            power_per: 1,
            toughness_per: 1,
        };
        assert_eq!(
            quantity_stat_deltas_excluding_recipient(
                &state,
                &catalog,
                &completed_bf_qty,
                ctx,
                Some(land_ref),
            )
            .unwrap_err()
            .code,
            ErrorCode::UnsupportedCapability
        );
        let completed_attached_qty = QuantityModifier {
            quantity: QueryQuantity {
                domain: QueryDomain::AttachedToSource,
                predicate: completed_bf,
                reduction: QueryReduction::Count,
            },
            power_per: 1,
            toughness_per: 1,
        };
        assert_eq!(
            quantity_stat_deltas_excluding_recipient(
                &state,
                &catalog,
                &completed_attached_qty,
                ctx,
                Some(land_ref),
            )
            .unwrap_err()
            .code,
            ErrorCode::UnsupportedCapability
        );
    }

    #[test]
    fn extended_public_conditions_evaluate_live_state_and_fail_closed_for_blessing() {
        let catalog = fixture_catalog(vec![def(
            SMALL_CREATURE,
            "Grizzly",
            vec![CardType::Creature],
            vec!["bear"],
            vec![ManaColor::Green],
            Some(ManaCost {
                generic: 0,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            Some((2, 2)),
            AbilityKind::Spell,
        )])
        .unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "public-cond-test".into(),
                seed: 7,
                first_player: A,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 25,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 10,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: SMALL_CREATURE.into(),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let source_ref = state.battlefield().next().unwrap().reference();
        state.scheduler.turn.number = 3;
        state.scheduler.turn.active = A;
        state.object_mut(source_ref).unwrap().entered_on = 3;
        {
            let card = state.object_mut(source_ref).unwrap();
            card.counters.insert("+1/+1".into(), 2);
            card.counters.insert("page".into(), 1);
        }
        state.player_mut(B).unwrap().poison = 3;
        state
            .designations
            .apply(crate::game::effects::designations::DesignationChange::new(
                None,
                Some(A),
            ))
            .unwrap();

        let ctx = MatchContext {
            controller: A,
            source: Some(source_ref),
        };
        let holds = |cond: &PublicCondition| {
            public_condition_holds(&state, &catalog, cond, ctx, None).unwrap()
        };

        assert!(holds(&PublicCondition::ControllerTurn));
        assert!(!holds(&PublicCondition::OtherTurn));
        assert!(holds(&PublicCondition::OpponentPoisonAtLeast { minimum: 3 }));
        assert!(!holds(&PublicCondition::OpponentPoisonAtLeast { minimum: 4 }));
        assert!(holds(&PublicCondition::SourceEnteredThisTurn));
        assert!(holds(&PublicCondition::ControllerIsMonarch));
        assert!(holds(&PublicCondition::ControllerLifeAtLeast { minimum: 25 }));
        assert!(!holds(&PublicCondition::ControllerLifeAtLeast { minimum: 26 }));
        assert!(holds(&PublicCondition::ControllerLifeAtMost { maximum: 25 }));
        assert!(!holds(&PublicCondition::ControllerLifeAtMost { maximum: 24 }));
        assert!(holds(&PublicCondition::OpponentLifeAtMost { maximum: 10 }));
        assert!(!holds(&PublicCondition::OpponentLifeAtMost { maximum: 9 }));
        assert!(holds(&PublicCondition::SourceTotalCountersAtLeast {
            minimum: 3
        }));
        assert!(!holds(&PublicCondition::SourceTotalCountersAtLeast {
            minimum: 4
        }));

        let hand_qty = QueryQuantity {
            domain: QueryDomain::ControllerHandCount,
            predicate: ObjectPredicate {
                zones: vec![Zone::Hand],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        };
        assert!(holds(&PublicCondition::QuantityAtMost {
            quantity: hand_qty.clone(),
            maximum: 0,
        }));
        assert!(!holds(&PublicCondition::QuantityAtMost {
            quantity: hand_qty,
            maximum: -1,
        }));

        assert!(holds(&PublicCondition::All {
            conditions: vec![
                PublicCondition::ControllerTurn,
                PublicCondition::ControllerIsMonarch,
            ],
        }));
        assert!(!holds(&PublicCondition::All {
            conditions: vec![
                PublicCondition::ControllerTurn,
                PublicCondition::OtherTurn,
            ],
        }));
        assert!(holds(&PublicCondition::Any {
            conditions: vec![
                PublicCondition::OtherTurn,
                PublicCondition::SourceEnteredThisTurn,
            ],
        }));
        assert!(!holds(&PublicCondition::Any {
            conditions: vec![
                PublicCondition::OtherTurn,
                PublicCondition::OpponentPoisonAtLeast { minimum: 10 },
            ],
        }));

        assert!(!public_condition_holds(
            &state,
            &catalog,
            &PublicCondition::ControllerHasCitysBlessing,
            ctx,
            None,
        )
        .unwrap());
        assert!(state.grant_citys_blessing(A).unwrap());
        assert!(public_condition_holds(
            &state,
            &catalog,
            &PublicCondition::ControllerHasCitysBlessing,
            ctx,
            None,
        )
        .unwrap());
    }

    #[test]
    fn turn_history_quantities_count_current_turn_events_and_reject_non_count() {
        use crate::game::artifacts::quantity::TurnMetric;
        use crate::game::state::ObjectId;

        let catalog = fixture_catalog(vec![def(
            SMALL_CREATURE,
            "Grizzly",
            vec![CardType::Creature],
            vec!["bear"],
            vec![ManaColor::Green],
            Some(ManaCost {
                generic: 0,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            Some((2, 2)),
            AbilityKind::Spell,
        )])
        .unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "turn-history-test".into(),
                seed: 42,
                first_player: A,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 20,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 20,
                    },
                ],
                cards: vec![],
            },
        )
        .unwrap();
        let ctx = MatchContext {
            controller: A,
            source: None,
        };
        let emit_cast = |state: &mut State, id: u64, seat: SeatId| {
            events::emit(
                state,
                EventKind::SpellCast {
                    seat,
                    source: ObjectRef {
                        id: ObjectId(id),
                        incarnation: 1,
                    },
                    origin: Zone::Hand,
                    ability: format!("spell:{id}"),
                    targets: vec![],
                    spent: [0; 6],
                    spent_sources: vec![],
                    kicker_paid: false,
                    announced_x: None,
                    addons: vec![],
                    default_destination: None,
                    facts: None,
                },
            )
            .unwrap();
        };

        // Prior-turn spell must be ignored once turn 2 begins.
        emit_cast(&mut state, 1, A);
        state.scheduler.turn.number = 2;
        state.scheduler.turn.active = B;
        events::emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::TurnBegan {
                active: B,
                number: 2,
            }),
        )
        .unwrap();

        emit_cast(&mut state, 2, A);
        emit_cast(&mut state, 3, B);
        emit_cast(&mut state, 4, B);
        events::emit(&mut state, EventKind::CardDrawn { seat: A, facts: None }).unwrap();
        events::emit(&mut state, EventKind::LifeChanged { seat: A, delta: 3 }).unwrap();
        events::emit(&mut state, EventKind::LifeChanged { seat: A, delta: -2 }).unwrap();

        let read = |metric: TurnMetric| {
            read_quantity_wide(
                &state,
                &catalog,
                &QueryQuantity {
                    domain: QueryDomain::TurnHistory(metric),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                ctx,
                ReadStage::StablePublic,
            )
            .unwrap()
        };

        assert_eq!(
            read(TurnMetric::SpellsCast {
                scope: ZoneScope::Controller,
            }),
            Some(1)
        );
        assert_eq!(
            read(TurnMetric::SpellsCast {
                scope: ZoneScope::Opponent,
            }),
            Some(2)
        );
        assert_eq!(
            read(TurnMetric::SpellsCast {
                scope: ZoneScope::AllPlayers,
            }),
            Some(3)
        );
        assert_eq!(
            read(TurnMetric::CardsDrawn {
                scope: ZoneScope::Controller,
            }),
            Some(1)
        );
        assert_eq!(
            read(TurnMetric::LifeGained {
                scope: ZoneScope::Controller,
            }),
            Some(3)
        );
        assert_eq!(
            read(TurnMetric::LifeLost {
                scope: ZoneScope::Controller,
            }),
            Some(2)
        );
        assert_eq!(read(TurnMetric::OpponentsAttacked), Some(0));

        let bad_reduction = QueryQuantity {
            domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                scope: ZoneScope::AllPlayers,
            }),
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::DistinctTypes,
        };
        assert_eq!(
            read_quantity_wide(&state, &catalog, &bad_reduction, ctx, ReadStage::Complete)
                .unwrap_err()
                .code,
            ErrorCode::UnsupportedCapability
        );
    }

    #[test]
    fn maximum_mana_value_reads_battlefield_zones_and_returns_zero_when_empty() {
        let catalog = fixture_catalog(vec![
            def(
                DUAL_LAND,
                "Breeding Pool",
                vec![CardType::Land],
                vec!["forest", "island"],
                vec![],
                None,
                None,
                AbilityKind::Activated {
                    activation: ActivationSpec::from_v1(ManaColor::Green),
                },
            ),
            def(
                SMALL_CREATURE,
                "Grizzly",
                vec![CardType::Creature],
                vec!["bear"],
                vec![ManaColor::Green],
                Some(ManaCost {
                    generic: 0,
                    colored: [0, 0, 0, 0, 1, 0],
                }),
                Some((2, 2)),
                AbilityKind::Spell,
            ),
            def(
                CREATURE_UG,
                "Simic Hybrid",
                vec![CardType::Creature],
                vec!["elf"],
                vec![ManaColor::Blue, ManaColor::Green],
                Some(ManaCost {
                    generic: 0,
                    colored: [0, 1, 0, 0, 2, 0],
                }),
                Some((4, 5)),
                AbilityKind::Spell,
            ),
            def(
                ENCHANTMENT_CARD,
                "Study",
                vec![CardType::Enchantment],
                vec![],
                vec![ManaColor::Blue],
                Some(ManaCost {
                    generic: 0,
                    colored: [0, 1, 0, 0, 0, 0],
                }),
                None,
                AbilityKind::Spell,
            ),
        ])
        .unwrap();
        let make = |id: &str, owner: SeatId, zone: Zone| FixtureCard {
            definition: id.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "max-mv-test".into(),
                seed: 9,
                first_player: A,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    make(DUAL_LAND, A, Zone::Battlefield),
                    make(SMALL_CREATURE, A, Zone::Battlefield),
                    make(CREATURE_UG, A, Zone::Battlefield),
                    make(ENCHANTMENT_CARD, A, Zone::Graveyard),
                    make(CREATURE_UG, A, Zone::Graveyard),
                ],
            },
        )
        .unwrap();
        let ctx = MatchContext {
            controller: A,
            source: None,
        };
        let bf_all = QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::MaximumManaValue,
        };
        assert_eq!(
            read_quantity_wide(&state, &catalog, &bf_all, ctx, ReadStage::StablePublic).unwrap(),
            Some(3)
        );
        assert_eq!(
            read_quantity_wide(&state, &catalog, &bf_all, ctx, ReadStage::Complete).unwrap(),
            Some(3)
        );

        // Land-only predicate has mana value 0.
        let bf_lands = QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Land],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::MaximumManaValue,
        };
        assert_eq!(
            read_quantity_wide(&state, &catalog, &bf_lands, ctx, ReadStage::StablePublic).unwrap(),
            Some(0)
        );

        // Empty matching set (no artifacts on battlefield) returns 0.
        let bf_artifacts = QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Artifact],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::MaximumManaValue,
        };
        assert_eq!(
            read_quantity_wide(&state, &catalog, &bf_artifacts, ctx, ReadStage::StablePublic)
                .unwrap(),
            Some(0)
        );

        // Graveyard: controller has mv 3 and 1; opponent graveyard is empty -> 0.
        let gy_self = QueryQuantity {
            domain: QueryDomain::Graveyard {
                scope: ZoneScope::Controller,
            },
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::MaximumManaValue,
        };
        assert_eq!(
            read_quantity_wide(&state, &catalog, &gy_self, ctx, ReadStage::StablePublic).unwrap(),
            Some(3)
        );
        let gy_opp = QueryQuantity {
            domain: QueryDomain::Graveyard {
                scope: ZoneScope::Opponent,
            },
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::MaximumManaValue,
        };
        assert_eq!(
            read_quantity_wide(&state, &catalog, &gy_opp, ctx, ReadStage::StablePublic).unwrap(),
            Some(0)
        );

        // Phased-out permanent on battlefield is excluded.
        let ug_ref = state
            .battlefield()
            .find(|card| card.definition == CREATURE_UG)
            .unwrap()
            .reference();
        state.object_mut(ug_ref).unwrap().phased_out = true;
        assert_eq!(
            read_quantity_wide(&state, &catalog, &bf_all, ctx, ReadStage::StablePublic).unwrap(),
            Some(1)
        );

        // Adjacent reject: face-down permanent without admitted form fails closed.
        let small_ref = state
            .battlefield()
            .find(|card| card.definition == SMALL_CREATURE)
            .unwrap()
            .reference();
        state.object_mut(small_ref).unwrap().face_down = true;
        assert_eq!(
            read_quantity_wide(&state, &catalog, &bf_all, ctx, ReadStage::StablePublic)
                .unwrap_err()
                .code,
            ErrorCode::UnsupportedCapability
        );
    }
}
