//! Shared public reductions at the requested layer boundary.

use crate::game::artifacts::CardDefinitionExt as _;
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
    ConditionSubject, EffectiveStat, HandCountComparison, NumericComparison,
    OpponentGreaterMetric, PlayerMaximumMetric, PowerAggregateReduction, PreviousTurnSpellMode,
    PublicCondition, QuantityModifier, QueryDomain, QueryQuantity, QueryReduction, TurnMetric,
    ZoneScope, is_valid_card_name, is_valid_player_maximum_subtype,
};
use crate::game::artifacts::instruction::CounterKind;
use crate::game::artifacts::{AbilityKind, CardType, Catalog, ManaColor, ObjectPredicate};
use crate::game::attachments::current_object_attachment;
use crate::game::combat::CombatEvent;
use crate::game::events::{self, Event, EventKind, controller_created_token_this_turn, counter_name};
use crate::game::scheduler::SchedulerEvent;
use crate::game::state::{Card, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode};

/// Canonical five basic land subtypes for Domain (CR 305.6).
pub const BASIC_LAND_TYPES: [&str; 5] = ["plains", "island", "swamp", "mountain", "forest"];

/// Canonical four creature subtypes for Party (CR 700.8b).
const PARTY_TYPES: [&str; 4] = ["cleric", "rogue", "warrior", "wizard"];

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
    MaximumPowerOrToughness,
    Minimum(EffectiveStat),
    Sum(EffectiveStat),
    DistinctTypes,
    DistinctPermanentTypes,
    DistinctSubtypes,
    DistinctColors,
    DistinctPublicNames,
    Distinct(EffectiveStat),
    MaximumManaValue,
    SumManaValue,
    DistinctManaValues,
    NamedCounterTotal(CounterKind),
}

impl From<QueryReduction> for ExtendedReduction {
    fn from(reduction: QueryReduction) -> Self {
        match reduction {
            QueryReduction::Count => Self::Count,
            QueryReduction::MaximumNameCount => Self::MaximumNameCount,
            QueryReduction::Maximum(stat) => Self::Maximum(stat),
            QueryReduction::MaximumPowerOrToughness => Self::MaximumPowerOrToughness,
            QueryReduction::Minimum(stat) => Self::Minimum(stat),
            QueryReduction::Sum(stat) => Self::Sum(stat),
            QueryReduction::DistinctTypes => Self::DistinctTypes,
            QueryReduction::DistinctPermanentTypes => Self::DistinctPermanentTypes,
            QueryReduction::DistinctSubtypes => Self::DistinctSubtypes,
            QueryReduction::DistinctColors => Self::DistinctColors,
            QueryReduction::DistinctPublicNames => Self::DistinctPublicNames,
            QueryReduction::Distinct(stat) => Self::Distinct(stat),
            QueryReduction::MaximumManaValue => Self::MaximumManaValue,
            QueryReduction::SumManaValue => Self::SumManaValue,
            QueryReduction::DistinctManaValues => Self::DistinctManaValues,
            QueryReduction::NamedCounterTotal(counter) => Self::NamedCounterTotal(counter),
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

mod opponent_characteristics;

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
    let zone_ok = match &quantity.domain {
        QueryDomain::ControllerHandCount
        | QueryDomain::TurnHistory(_)
        | QueryDomain::SourceCounter { .. }
        | QueryDomain::SourceTotalCounters
        | QueryDomain::SourceStat { .. }
        | QueryDomain::ControllerExperienceCounters
        | QueryDomain::ControllerLargestCreatureTypeGroup
        | QueryDomain::ControllerSpeed
        | QueryDomain::OpponentCount
        | QueryDomain::PartySize
        | QueryDomain::OpponentPoisonCounters
        | QueryDomain::ControllerLifeTotal
        | QueryDomain::OpponentCharacteristicValue(_)
        | QueryDomain::ControllerCommanderCastCount
        | QueryDomain::PlayersAtOrBelowHalfStartingLife
        | QueryDomain::OpponentsWithMoreLands
        | QueryDomain::OpponentsWithFewerCreatures
        | QueryDomain::OpponentsBelowHalfStartingLife
        | QueryDomain::ControllerTransformedPermanents
        | QueryDomain::ControlledCreatureAuras
        | QueryDomain::ControllerUnspentMana
        | QueryDomain::AttachedObjectTotalCounters
        | QueryDomain::AttachedObjectManaValue
        | QueryDomain::OwnedCommandersMaxManaValue
        | QueryDomain::SourceLinkedExile
        | QueryDomain::LinkedOpponentDefinition(_)
        | QueryDomain::LinkedOpponentHand
        | QueryDomain::Sum { .. }
        | QueryDomain::CreaturesAttackingController
        | QueryDomain::PlayersControllingMoreLands => true,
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
    match &quantity.domain {
        QueryDomain::ControllerDevotion(color) => {
            quantity.validate()?;
            count_devotion(state, catalog, context.controller, &[*color])
        }
        QueryDomain::ControllerDevotionColors(colors) => {
            quantity.validate()?;
            count_devotion(state, catalog, context.controller, &colors.to_colors())
        }
        QueryDomain::BasicLandTypes { scope } => {
            quantity.validate()?;
            count_scoped_distinct_basic_land_types(state, catalog, context.controller, *scope)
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
            require_bound_scope(*scope)?;
            let zone = quantity
                .domain
                .expected_zone()
                .ok_or_else(|| invalid_state("zone domain lacks expected zone"))?;
            if quantity.reduction != QueryReduction::Count {
                let seats: Vec<SeatId> = match *scope {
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
                    ZoneScope::TargetPlayer | ZoneScope::EachPlayer => {
                        return Err(unsupported("unbound zone scope requires a seat binding"));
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
            match *scope {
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
                ZoneScope::TargetPlayer | ZoneScope::EachPlayer => {
                    Err(unsupported("unbound zone scope requires a seat binding"))
                }
            }
        }
        QueryDomain::TurnHistory(metric) => {
            quantity.validate()?;
            read_turn_history(state, catalog, context.controller, metric)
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
                .get(counter_name(*counter))
                .copied()
                .unwrap_or(0);
            Ok(Some(i64::from(count)))
        }
        QueryDomain::SourceTotalCounters => {
            quantity.validate()?;
            let Some(source) = context.source else {
                return Ok(None);
            };
            let Some(card) = battlefield_object(state, source)? else {
                return Ok(None);
            };
            let count = card
                .counters
                .values()
                .copied()
                .fold(0u32, u32::saturating_add);
            Ok(Some(i64::from(count)))
        }
        QueryDomain::SourceStat { characteristic } => {
            quantity.validate()?;
            let Some(source) = context.source else {
                return Ok(None);
            };
            let Some(value) = read_source_stat(state, catalog, source, *characteristic)? else {
                return Ok(None);
            };
            Ok(Some(i64::from(value)))
        }
        QueryDomain::ControllerLargestCreatureTypeGroup => {
            quantity.validate()?;
            controller_largest_creature_type_group(state, catalog, context.controller)
                .map(|count| Some(i64::from(count)))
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
        QueryDomain::ControllerSpeed => {
            quantity.validate()?;
            let Some(controller) = active_controller(
                state,
                context.controller,
                "speed count requires a known controller",
            )?
            else {
                return Ok(None);
            };
            let player = state
                .player(controller)
                .map_err(|_| invalid_state("speed count requires a known controller"))?;
            Ok(Some(i64::from(player.speed.unwrap_or(0))))
        }
        QueryDomain::OpponentCount => {
            quantity.validate()?;
            let Some(controller) = active_controller(
                state,
                context.controller,
                "opponent count requires a known controller",
            )?
            else {
                return Ok(None);
            };
            let count = state
                .players()
                .iter()
                .filter(|player| player.in_game && player.id != controller)
                .count();
            i64::try_from(count)
                .map(Some)
                .map_err(|_| invalid_state("opponent count exceeds the supported integer range"))
        }
        QueryDomain::PartySize => {
            quantity.validate()?;
            count_party_size(state, catalog, context.controller)
        }
        QueryDomain::OpponentPoisonCounters => {
            quantity.validate()?;
            let Some(controller) = active_controller(
                state,
                context.controller,
                "opponent poison count requires a known controller",
            )?
            else {
                return Ok(None);
            };
            let mut total = 0i64;
            for player in state
                .players()
                .iter()
                .filter(|player| player.in_game && player.id != controller)
            {
                total = total
                    .checked_add(i64::from(player.poison))
                    .ok_or_else(|| {
                        invalid_state("opponent poison count exceeds the supported integer range")
                    })?;
            }
            Ok(Some(total))
        }
        QueryDomain::OpponentCharacteristicValue(metric) => {
            quantity.validate()?;
            opponent_characteristics::read(state, catalog, context, *metric)
        }
        QueryDomain::ControllerLifeTotal => {
            quantity.validate()?;
            let Some(controller) = active_controller(
                state,
                context.controller,
                "controller life total requires a known controller",
            )?
            else {
                return Ok(None);
            };
            let player = state
                .player(controller)
                .map_err(|_| invalid_state("controller life total requires a known controller"))?;
            Ok(Some(i64::from(player.life)))
        }
        QueryDomain::ControllerCommanderCastCount => {
            quantity.validate()?;
            let Some(controller) = active_controller(
                state,
                context.controller,
                "commander cast count requires a known controller",
            )?
            else {
                return Ok(None);
            };
            let player = state
                .player(controller)
                .map_err(|_| invalid_state("commander cast count requires a known controller"))?;
            let mut total = 0i64;
            for count in player.commander_casts.values() {
                total = total.checked_add(i64::from(*count)).ok_or_else(|| {
                    invalid_state("commander cast count exceeds the supported integer range")
                })?;
            }
            Ok(Some(total))
        }
        QueryDomain::PlayersAtOrBelowHalfStartingLife => {
            quantity.validate()?;
            let starting_life = i64::from(state.config().starting_life);
            let count = state
                .players()
                .iter()
                .filter(|player| player.in_game && i64::from(player.life) * 2 <= starting_life)
                .count();
            i64::try_from(count).map(Some).map_err(|_| {
                invalid_state(
                    "players at or below half starting life exceeds the supported integer range",
                )
            })
        }
        // The controller never controls strictly more lands than themself.
        // Both wordings count the same set of other live players.
        QueryDomain::OpponentsWithMoreLands | QueryDomain::PlayersControllingMoreLands
        | QueryDomain::OpponentsWithFewerCreatures => {
            quantity.validate()?;
            let Some(controller) = active_controller(
                state,
                context.controller,
                "relative permanent count requires a known controller",
            )?
            else {
                return Ok(None);
            };
            let fewer_creatures = matches!(quantity.domain, QueryDomain::OpponentsWithFewerCreatures);
            let card_type = if fewer_creatures { CardType::Creature } else { CardType::Land };
            let controller_count = count_controlled_type(state, catalog, controller, card_type)?;
            let mut count = 0i64;
            for player in state
                .players()
                .iter()
                .filter(|player| player.in_game && player.id != controller)
            {
                let opponent_count = count_controlled_type(state, catalog, player.id, card_type)?;
                let qualifies = if fewer_creatures {
                    opponent_count < controller_count
                } else {
                    opponent_count > controller_count
                };
                if qualifies {
                    count = count.checked_add(1).ok_or_else(|| {
                        invalid_state("relative permanent count exceeds the supported integer range")
                    })?;
                }
            }
            Ok(Some(count))
        }
        QueryDomain::OpponentsBelowHalfStartingLife => {
            quantity.validate()?;
            let Some(controller) = active_controller(
                state,
                context.controller,
                "opponent half starting life count requires a known controller",
            )?
            else {
                return Ok(None);
            };
            let starting_life = i64::from(state.config().starting_life);
            let count = state
                .players()
                .iter()
                .filter(|player| {
                    player.in_game
                        && player.id != controller
                        && i64::from(player.life) * 2 < starting_life
                })
                .count();
            i64::try_from(count).map(Some).map_err(|_| {
                invalid_state(
                    "opponents below half starting life exceeds the supported integer range",
                )
            })
        }
        QueryDomain::ControllerTransformedPermanents => {
            quantity.validate()?;
            let Some(controller) = active_controller(
                state,
                context.controller,
                "transformed permanent count requires a known controller",
            )?
            else {
                return Ok(None);
            };
            let count = state
                .battlefield()
                .filter(|card| {
                    card.controller == controller
                        && !card.phased_out
                        && state.is_transformed(card.reference())
                })
                .count();
            i64::try_from(count).map(Some).map_err(|_| {
                invalid_state("transformed permanent count exceeds the supported integer range")
            })
        }
        QueryDomain::ControlledCreatureAuras => {
            quantity.validate()?;
            let Some(controller) = active_controller(
                state,
                context.controller,
                "controlled creature aura count requires a known controller",
            )?
            else {
                return Ok(None);
            };
            let mut count = 0i64;
            for card in state
                .battlefield()
                .filter(|card| card.controller == controller && !card.phased_out)
            {
                let early = early_facts(state, catalog, card)?;
                if !early.has_subtype("aura") {
                    continue;
                }
                let Some(link) = current_object_attachment(state, card.reference())? else {
                    continue;
                };
                let Some(recipient) = battlefield_object(state, link.recipient)? else {
                    continue;
                };
                if recipient.phased_out {
                    continue;
                }
                if early_facts(state, catalog, recipient)?.has_type(CardType::Creature) {
                    count = checked_add_i64(
                        count,
                        1,
                        "controlled creature aura count exceeds the supported integer range",
                    )?;
                }
            }
            Ok(Some(count))
        }
        QueryDomain::ControllerUnspentMana => {
            quantity.validate()?;
            let Some(controller) = active_controller(
                state,
                context.controller,
                "unspent mana count requires a known controller",
            )?
            else {
                return Ok(None);
            };
            let player = state
                .player(controller)
                .map_err(|_| invalid_state("unspent mana count requires a known controller"))?;
            if let [color] = quantity.predicate.colors_all.as_slice() {
                return Ok(Some(i64::from(player.mana[color.index()])));
            }
            let total = player.mana.iter().try_fold(0i64, |acc, &amount| {
                checked_add_i64(
                    acc,
                    i64::from(amount),
                    "unspent mana count exceeds the supported integer range",
                )
            })?;
            Ok(Some(total))
        }
        QueryDomain::AttachedObjectTotalCounters => {
            quantity.validate()?;
            let Some(source) = context.source else {
                return Ok(None);
            };
            let Some(link) = current_object_attachment(state, source)? else {
                return Ok(None);
            };
            let Some(recipient) = battlefield_object(state, link.recipient)? else {
                return Ok(None);
            };
            if recipient.phased_out {
                return Ok(None);
            }
            let count = recipient
                .counters
                .values()
                .copied()
                .fold(0u32, u32::saturating_add);
            Ok(Some(i64::from(count)))
        }
        QueryDomain::AttachedObjectManaValue => {
            quantity.validate()?;
            let Some(source) = context.source else {
                return Ok(None);
            };
            let Some(link) = current_object_attachment(state, source)? else {
                return Ok(None);
            };
            let Some(recipient) = battlefield_object(state, link.recipient)? else {
                return Ok(None);
            };
            if recipient.phased_out {
                return Ok(None);
            }
            let mv = early_facts(state, catalog, recipient)?.mana_value();
            Ok(Some(i64::from(mv)))
        }
        QueryDomain::OwnedCommandersMaxManaValue => {
            quantity.validate()?;
            let Some(controller) = active_controller(
                state,
                context.controller,
                "owned commander mana value requires a known controller",
            )?
            else {
                return Ok(None);
            };
            let mut max_mv: Option<u32> = None;
            for card in state.cards().filter(|card| {
                card.owner == controller
                    && card.commander.is_some()
                    && card.zone != Zone::Outside
                    && !(card.zone == Zone::Battlefield && card.phased_out)
            }) {
                let mv = early_facts(state, catalog, card)?.mana_value();
                max_mv = Some(max_mv.map_or(mv, |prior| prior.max(mv)));
            }
            Ok(Some(i64::from(max_mv.unwrap_or(0))))
        }
        QueryDomain::SourceLinkedExile => {
            quantity.validate()?;
            let Some(source) = context.source else {
                return Ok(None);
            };
            if battlefield_object(state, source)?.is_none() {
                return Ok(None);
            }
            let mut seen = BTreeSet::new();
            let mut count = 0i64;
            for link in state.all_exile_links() {
                if link.source != source
                    || matches!(link.lifetime, crate::game::state::ExileLinkLifetime::Encoded { .. })
                    || !seen.insert(link.subject)
                {
                    continue;
                }
                if state
                    .object(link.subject)
                    .is_ok_and(|card| card.zone == Zone::Exile)
                {
                    count = checked_add_i64(
                        count,
                        1,
                        "source linked exile count exceeds the supported integer range",
                    )?;
                }
            }
            Ok(Some(count))
        }
        QueryDomain::LinkedOpponentDefinition(metric) => {
            quantity.validate()?;
            // A CDA applies in every zone. Without a current entry choice
            // the count is zero and the defining offset still applies.
            let Some(opponent) = context.source
                .and_then(|source| state.chosen_opponent(source))
                .filter(|seat| state.player(*seat).is_ok_and(|player| player.in_game))
            else {
                return Ok(Some(0));
            };
            read_quantity_wide(
                state,
                catalog,
                &metric.collection(),
                MatchContext { controller: opponent, ..context },
                stage,
            )
        }
        QueryDomain::LinkedOpponentHand => {
            quantity.validate()?;
            let Some(source) = context.source else {
                return Ok(None);
            };
            let Some(opponent) = state.chosen_opponent(source) else {
                return Ok(None);
            };
            if !state.player(opponent).is_ok_and(|player| player.in_game) {
                return Ok(None);
            }
            i64::try_from(state.objects_in(opponent, Zone::Hand).len())
                .map(Some)
                .map_err(|_| {
                    invalid_state("linked opponent hand count exceeds the supported integer range")
                })
        }
        QueryDomain::Sum { terms } => {
            quantity.validate()?;
            let mut total = 0i64;
            for term in terms {
                let term_stage = if term.needs_completed_stats() {
                    if stage == ReadStage::StablePublic {
                        return Err(unsupported(
                            "sum quantity term requires completed stats at stable public stage",
                        ));
                    }
                    ReadStage::Complete
                } else {
                    stage
                };
                let Some(value) = read_quantity_wide(state, catalog, term, context, term_stage)?
                else {
                    return Ok(None);
                };
                total = checked_add_i64(
                    total,
                    value,
                    "sum quantity exceeds the supported integer range",
                )?;
            }
            Ok(Some(total))
        }
        QueryDomain::CreaturesAttackingController => {
            quantity.validate()?;
            let Some(controller) = active_controller(
                state,
                context.controller,
                "creatures attacking controller requires a known controller",
            )?
            else {
                return Ok(None);
            };
            let mut count = 0usize;
            for attack in state.combat.attacks() {
                if attack.defender != controller || attack.permanent.is_some() {
                    continue;
                }
                let Some(card) = battlefield_object(state, attack.attacker)? else {
                    continue;
                };
                if card.phased_out {
                    continue;
                }
                let Some(facts) = frame.current(card.reference())? else {
                    continue;
                };
                if facts.has_type(CardType::Creature) {
                    count += 1;
                }
            }
            i64::try_from(count).map(Some).map_err(|_| {
                invalid_state(
                    "creatures attacking controller exceeds the supported integer range",
                )
            })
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
            if zone == Zone::Exile && card.face_down
                && (!predicate.types_any.is_empty() || !predicate.types_all.is_empty())
            {
                return Ok(None);
            }
            // A face-down exiled card cannot supply a public creature type.
            if zone == Zone::Exile && card.face_down && predicate.types_all.contains(&CardType::Creature) {
                return Ok(None);
            }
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
    require_bound_scope(scope)?;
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
    let mut distinct_stats = BTreeSet::<i32>::new();
    let mut maximum_mana_value: Option<u32> = None;
    let mut sum_mana_value = 0i64;
    let mut distinct_mana_values = BTreeSet::<u32>::new();
    let mut named_counter_total = 0i64;
    for member in members {
        let Some(card) = member? else { continue };
        let (completed, stable) = match stage {
            ReadStage::StablePublic => {
                let early = early_facts(frame.state(), frame.catalog(), card)?;
                let facts = PredicateFacts::before_modifiers_with_state(
                    frame.state(),
                    frame.catalog(),
                    card,
                    &early,
                    predicate
                        .state_predicate
                        .as_ref()
                        .is_some_and(|s| s.modified.is_some()),
                    predicate.combat_state.is_some(),
                    context.source,
                );
                if !facts.matches(predicate, context) {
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
            ExtendedReduction::DistinctTypes | ExtendedReduction::DistinctPermanentTypes => {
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
            ExtendedReduction::DistinctPublicNames => {
                let name = stable
                    .as_ref()
                    .map(EarlyFacts::name)
                    .or_else(|| completed.as_ref().map(|facts| facts.name.as_str()))
                    .ok_or_else(|| invalid_state("distinct public name count requires an available object name"))?;
                if name.is_empty() {
                    continue;
                }
                name_counts.entry(name.to_owned()).or_insert(1);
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
            ExtendedReduction::SumManaValue => {
                let value = if let Some(early) = &stable {
                    early.mana_value()
                } else if let Some(facts) = &completed {
                    facts.mana_value.ok_or_else(|| {
                        invalid_state("sum_mana_value requires an available mana value")
                    })?
                } else {
                    continue;
                };
                sum_mana_value =
                    checked_add_i64(sum_mana_value, i64::from(value), "sum_mana_value overflow")?;
            }
            ExtendedReduction::DistinctManaValues => {
                let value = if let Some(early) = &stable {
                    early.mana_value()
                } else if let Some(facts) = &completed {
                    facts.mana_value.ok_or_else(|| {
                        invalid_state("distinct_mana_values requires an available mana value")
                    })?
                } else {
                    continue;
                };
                distinct_mana_values.insert(value);
            }
            ExtendedReduction::NamedCounterTotal(counter) => {
                let count = card
                    .counters
                    .get(counter_name(counter))
                    .copied()
                    .unwrap_or(0);
                named_counter_total = checked_add_i64(
                    named_counter_total,
                    i64::from(count),
                    "named counter total overflow",
                )?;
            }
            ExtendedReduction::MaximumPowerOrToughness => {
                let facts = completed.ok_or_else(|| unsupported("stat reduction requires completed facts"))?;
                let (Some(power), Some(toughness)) = (facts.power, facts.toughness) else {
                    return Err(unsupported("selected object has no admitted creature P/T"));
                };
                let value = power.max(toughness);
                maximum = Some(maximum.map_or(value, |prior| prior.max(value)));
            }
            ExtendedReduction::Maximum(characteristic)
            | ExtendedReduction::Minimum(characteristic)
            | ExtendedReduction::Sum(characteristic)
            | ExtendedReduction::Distinct(characteristic) => {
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
                    ExtendedReduction::Distinct(_) => {
                        distinct_stats.insert(value);
                    }
                    ExtendedReduction::Count
                    | ExtendedReduction::MaximumNameCount
                    | ExtendedReduction::MaximumPowerOrToughness
                    | ExtendedReduction::DistinctTypes
                    | ExtendedReduction::DistinctPermanentTypes
                    | ExtendedReduction::DistinctSubtypes
                    | ExtendedReduction::DistinctColors
                    | ExtendedReduction::DistinctPublicNames
                    | ExtendedReduction::MaximumManaValue
                    | ExtendedReduction::SumManaValue
                    | ExtendedReduction::DistinctManaValues
                    | ExtendedReduction::NamedCounterTotal(_) => {
                        unreachable!()
                    }
                }
            }
        }
    }
    if reduction == ExtendedReduction::DistinctPermanentTypes {
        distinct_types.retain(|kind| matches!(kind,
            CardType::Artifact | CardType::Battle | CardType::Creature | CardType::Enchantment
            | CardType::Land | CardType::Planeswalker));
    }
    Ok(match reduction {
        ExtendedReduction::Count => count,
        ExtendedReduction::MaximumNameCount => largest_group,
        ExtendedReduction::Maximum(_) | ExtendedReduction::MaximumPowerOrToughness =>
            i64::from(maximum.unwrap_or(0)),
        ExtendedReduction::Minimum(_) => i64::from(minimum.unwrap_or(0)),
        ExtendedReduction::Sum(_) => sum,
        ExtendedReduction::DistinctTypes | ExtendedReduction::DistinctPermanentTypes => i64::try_from(distinct_types.len())
            .map_err(|_| invalid_state("distinct type count overflow"))?,
        ExtendedReduction::DistinctSubtypes => i64::try_from(distinct_subtypes.len())
            .map_err(|_| invalid_state("distinct subtype count overflow"))?,
        ExtendedReduction::DistinctColors => {
            i64::try_from(distinct_colors.into_iter().filter(|present| *present).count())
                .map_err(|_| invalid_state("distinct color count overflow"))?
        }
        ExtendedReduction::DistinctPublicNames => i64::try_from(name_counts.len())
            .map_err(|_| invalid_state("distinct public name count overflow"))?,
        ExtendedReduction::Distinct(_) => i64::try_from(distinct_stats.len())
            .map_err(|_| invalid_state("distinct stat count overflow"))?,
        ExtendedReduction::MaximumManaValue => i64::from(maximum_mana_value.unwrap_or(0)),
        ExtendedReduction::SumManaValue => sum_mana_value,
        ExtendedReduction::DistinctManaValues => i64::try_from(distinct_mana_values.len())
            .map_err(|_| invalid_state("distinct mana values count overflow"))?,
        ExtendedReduction::NamedCounterTotal(_) => named_counter_total,
    })
}

pub(crate) fn current_creature_counts(
    state: &State,
    catalog: &Catalog,
) -> Result<BTreeMap<SeatId, i64>, Error> {
    let mut counts: BTreeMap<_, _> = state.live_seats().map(|seat| (seat, 0)).collect();
    let frame = CharacteristicRead::new(state, catalog);
    for card in state.battlefield().filter(|card| !card.phased_out) {
        let Some(facts) = frame.current(card.reference())? else { continue };
        if facts.has_type(CardType::Creature)
            && let Some(count) = counts.get_mut(&facts.controller)
        {
            *count = checked_add_i64(*count, 1, "creature count overflow")?;
        }
    }
    Ok(counts)
}

fn unique_leader(counts: &BTreeMap<SeatId, i64>) -> Option<SeatId> {
    let maximum = counts.values().max()?;
    let mut leaders = counts.iter().filter(|(_, value)| *value == maximum);
    let first = leaders.next().map(|(seat, _)| *seat);
    if leaders.next().is_none() { first } else { None }
}

/// Read live seats and current characteristics for both CR 603.4 checks
/// and for the resolution-time recipient. A tied maximum selects no one.
pub(crate) fn unique_player_maximum(
    state: &State,
    catalog: &Catalog,
    metric: &PlayerMaximumMetric,
) -> Result<Option<SeatId>, Error> {
    let mut counts = BTreeMap::<SeatId, i64>::new();
    for player in state.players() {
        if player.in_game {
            counts.insert(player.id, 0);
        }
    }
    if counts.len() < 2 {
        return Ok(None);
    }
    match metric {
        PlayerMaximumMetric::Life => {
            for player in state.players() {
                if let Some(slot) = counts.get_mut(&player.id) {
                    *slot = i64::from(player.life);
                }
            }
        }
        PlayerMaximumMetric::HandCount => {
            for player in state.players() {
                if let Some(slot) = counts.get_mut(&player.id) {
                    *slot = i64::try_from(state.objects_in(player.id, Zone::Hand).len())
                        .map_err(|_| {
                            invalid_state("hand count exceeds the supported integer range")
                        })?;
                }
            }
        }
        PlayerMaximumMetric::CreatureCount => {
            return Ok(unique_leader(&current_creature_counts(state, catalog)?));
        }
        PlayerMaximumMetric::Subtype { subtype } => {
            if !is_valid_player_maximum_subtype(subtype) {
                return Err(unsupported(
                    "unique player maximum subtype must be a normalized lowercase name",
                ));
            }
            let frame = CharacteristicRead::new(state, catalog);
            for card in state.battlefield() {
                if card.phased_out {
                    continue;
                }
                let Some(facts) = frame.current(card.reference())? else {
                    continue;
                };
                let matches_subtype = facts
                    .subtypes
                    .iter()
                    .any(|actual| actual.eq_ignore_ascii_case(subtype))
                    || (facts.all_creature_types
                        && (facts.has_type(CardType::Creature)
                            || facts.has_type(CardType::Kindred))
                        && super::forms::is_creature_subtype(subtype));
                if !matches_subtype {
                    continue;
                }
                if let Some(slot) = counts.get_mut(&facts.controller) {
                    *slot = checked_add_i64(*slot, 1, "subtype count overflow")?;
                }
            }
        }
    }
    Ok(unique_leader(&counts))
}

/// Evaluate an admitted source or recipient condition before additive P/T.
pub(crate) fn controller_largest_creature_type_group(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
) -> Result<u32, Error> {
    let frame = CharacteristicRead::new(state, catalog);
    let mut subtype_counts = BTreeMap::<String, u32>::new();
    let mut changelings = 0u32;
    for card in state.battlefield() {
        if card.phased_out {
            continue;
        }
        let Some(facts) = frame.current(card.reference())? else {
            continue;
        };
        if facts.controller != controller || !facts.has_type(CardType::Creature) {
            continue;
        }
        if facts.all_creature_types {
            changelings = changelings.saturating_add(1);
        } else {
            let mut seen = BTreeSet::new();
            for subtype in &facts.subtypes {
                let lowered = subtype.to_ascii_lowercase();
                if !super::forms::is_non_creature_subtype(&lowered) {
                    seen.insert(lowered);
                }
            }
            for lowered in seen {
                *subtype_counts.entry(lowered).or_insert(0) += 1;
            }
        }
    }
    let max_named = subtype_counts.values().copied().max().unwrap_or(0);
    Ok(max_named.saturating_add(changelings))
}

/// The payment and effect phases can inspect completed characteristics.
pub(crate) fn public_effect_condition_holds(
    state: &State, catalog: &Catalog, condition: &PublicCondition,
    context: MatchContext, recipient: Option<ObjectRef>,
) -> Result<bool, Error> {
    if condition.is_controlled_flying_creature_threshold()
        && let PublicCondition::QuantityAtLeast { quantity, minimum, .. } = condition
    {
        return Ok(read_quantity(state, catalog, quantity, context, ReadStage::Complete)?
            .is_some_and(|value| value >= *minimum));
    }
    public_condition_holds(state, catalog, condition, context, recipient)
}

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
        ConditionSubject::SourceAttachment => None,
    };
    match condition {
        PublicCondition::ControllerCreatedTokenThisTurn => Ok(controller_created_token_this_turn(
            state,
            context.controller,
        )),
        PublicCondition::ControllerHasLargestHand => Ok(
            unique_player_maximum(state, catalog, &PlayerMaximumMetric::HandCount)?
                == Some(context.controller)
        ),
        PublicCondition::ControllerPutPlusOneOnSourceThisTurn
        | PublicCondition::ControllerPutPlusOneOnRecipientThisTurn => {
            let object = match condition {
                PublicCondition::ControllerPutPlusOneOnRecipientThisTurn => recipient,
                _ => context.source,
            }.ok_or_else(|| invalid_state("missing exact object for counter history"))?;
            Ok(current_turn_events(state)?.into_iter().any(|row| matches!(
                &row.kind, EventKind::CounterPlaced {
                    subject, counter, amount, actor: Some(actor), ..
                } if *subject == object && *actor == context.controller && *amount > 0
                    && counter == counter_name(CounterKind::PlusOnePlusOne)
            )))
        }
        PublicCondition::ControlledSubtypeEnteredThisTurn { subtype } => {
            if !is_valid_player_maximum_subtype(subtype) || super::forms::is_non_creature_subtype(subtype) {
                return Err(unsupported("invalid creature subtype for entry history"));
            }
            for event in current_turn_events(state)? {
                let EventKind::ZoneChanged { origin, destination: Zone::Battlefield, to, entry, .. }
                    = &event.kind else { continue };
                if *origin == Zone::Battlefield { continue; }
                let facts = entry.as_ref().filter(|facts| {
                    Some(facts.reference) == *to && facts.zone == Zone::Battlefield
                }).ok_or_else(|| invalid_state("controlled subtype entry lacks its arrival facts"))?;
                if facts.controller == context.controller
                    && zone_change_has_subtype(state, catalog, *to, Some(facts), subtype)
                {
                    return Ok(true);
                }
            }
            Ok(false)
        }
        PublicCondition::SourceCaseSolved => Ok(context.source
            .and_then(|source| state.object(source).ok())
            .is_some_and(|card| card.zone == Zone::Battlefield && !card.face_down && !card.phased_out
                && card.permanent_statuses().case_solved
                && crate::game::effects::cases::is_case(catalog, card))),
        PublicCondition::ControllerCompletedDungeon => Ok(
            state.player(context.controller).is_ok_and(|player| player.in_game)
                && state.dungeon_journey(context.controller).is_some_and(|journey| journey.has_completed_any())
        ),
        PublicCondition::CurrentCombatAfterBlockers => {
            use crate::game::scheduler::Step;
            Ok(matches!(crate::game::scheduler::turn(state).step,
                Step::DeclareBlockers | Step::CombatDamage | Step::EndCombat)
                && !state.combat().blockers_declared().is_empty())
        }
        PublicCondition::FirstCombatBeforeDamage => {
            use crate::game::scheduler::{SchedulerEvent, Step};
            let step = crate::game::scheduler::turn(state).step;
            Ok(step.phase_index() < Step::CombatDamage.phase_index()
                && !current_turn_events(state)?.iter().any(|row| matches!(row.kind,
                    EventKind::Scheduler(SchedulerEvent::StepBegan {
                        step: Step::CombatDamage | Step::EndCombat, ..
                    }))))
        }
        PublicCondition::ControlledCreatureCounterTotalAtLeast { minimum } => {
            let creatures = super::select_battlefield(state, catalog, &ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                controller: crate::game::artifacts::ControllerRelation::ContextController,
                ..ObjectPredicate::default()
            }, context)?;
            let mut remaining = *minimum;
            for object in creatures {
                for &count in state.object(object)?.counters.values() {
                    remaining = remaining.saturating_sub(count);
                    if remaining == 0 { return Ok(true); }
                }
            }
            Ok(false)
        }
        PublicCondition::OpponentHasEmptyHand => Ok(state.live_seats().any(|seat|
            seat != context.controller && state.objects_in(seat, Zone::Hand).is_empty()
        )),
        PublicCondition::ControllerUnlockedRoomDoorsAtLeast { minimum } => {
            use crate::game::artifacts::ControllerRelation;
            use crate::game::state::RoomDoor;
            let predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Enchantment],
                subtypes_any: vec!["room".into()], controller: ControllerRelation::ContextController,
                ..ObjectPredicate::default()
            };
            let objects = super::select_battlefield(state, catalog, &predicate, context)?;
            let mut count = 0u32;
            for object in objects {
                if let Some(doors) = &state.object(object)?.unlocked_doors {
                    count += u32::from(doors.is_unlocked(RoomDoor::Left));
                    count += u32::from(doors.is_unlocked(RoomDoor::Right));
                    if count >= *minimum { return Ok(true); }
                }
            }
            Ok(false)
        }
        PublicCondition::OpponentHasLargerHand => {
            let own = state.objects_in(context.controller, Zone::Hand).len();
            Ok(state.live_seats().any(|seat| seat != context.controller && state.objects_in(seat, Zone::Hand).len() > own))
        }
        PublicCondition::AnyLibraryCountAtMost { maximum } => Ok(state.live_seats()
            .any(|seat| state.objects_in(seat, Zone::Library).len() <= usize::from(*maximum))),
        PublicCondition::AnyHandCountAtMost { maximum } => Ok(state.live_seats()
            .any(|seat| state.objects_in(seat, Zone::Hand).len() <= usize::from(*maximum))),
        PublicCondition::OpponentLandCountAtLeast { minimum } => {
            let query = QueryQuantity {
                domain: QueryDomain::Battlefield, reduction: QueryReduction::Count,
                predicate: ObjectPredicate { zones:vec![Zone::Battlefield], types_all:vec![CardType::Land],
                    controller:crate::game::artifacts::ControllerRelation::ContextController, ..Default::default() },
            };
            for seat in state.live_seats().filter(|seat| *seat != context.controller) {
                if read_quantity(state,catalog,&query,MatchContext { controller:seat, source:context.source },
                    ReadStage::StablePublic)?.is_some_and(|count| count >= i32::from(*minimum))
                { return Ok(true); }
            }
            Ok(false)
        }
        PublicCondition::OpponentGraveyardCountAtLeast { minimum } => Ok(state.live_seats()
            .filter(|seat| *seat != context.controller)
            .any(|seat| state.objects_in(seat, Zone::Graveyard).len() >= usize::from(*minimum))),
        PublicCondition::Not { condition } =>
            Ok(!public_condition_holds(state, catalog, condition, context, recipient)?),
        PublicCondition::AnyGraveyardCountAtLeast { minimum } => Ok(state.live_seats()
            .any(|seat| state.objects_in(seat, Zone::Graveyard).len() >= usize::from(*minimum))),
        PublicCondition::ControllerAttackedWithTwoDistinctCreatures
        | PublicCondition::ControllerAttackedWithDistinctCreaturesAtLeast { .. } => {
            let minimum = match condition {
                PublicCondition::ControllerAttackedWithDistinctCreaturesAtLeast { minimum } => *minimum as usize,
                _ => 2,
            };
            Ok(distinct_attackers_this_turn(state, Some(context.controller))? >= minimum)
        }
        PublicCondition::ControllerAttackedWithSubtypeAtLeast { subtype, minimum } => {
            if crate::game::effects::CREATURE_SUBTYPES.binary_search(&subtype.as_str()).is_err() || *minimum == 0 {
                return Err(unsupported("attack history requires a valid creature subtype and positive threshold"));
            }
            let mut attackers = BTreeSet::new();
            for row in current_turn_events(state)? {
                let EventKind::Combat(CombatEvent::AttackersDeclared { player, attackers: assignments, declaration }) =
                    &row.kind else { continue; };
                if *player != context.controller || assignments.is_empty() { continue; }
                let declaration = declaration.as_ref().filter(|declaration|
                    declaration.active == *player && declaration.members.len() == assignments.len()
                ).ok_or_else(|| invalid_state("subtype attack history lost its sealed attacker facts"))?;
                for (assignment, member) in assignments.iter().zip(&declaration.members) {
                    let facts = &member.facts;
                    if facts.reference != assignment.attacker || facts.controller != *player
                        || !facts.has_type(CardType::Creature)
                    {
                        return Err(invalid_state("subtype attack history no longer names the declared creatures"));
                    }
                    if facts.all_creature_types || facts.subtypes.iter().any(|kind| kind == subtype) {
                        attackers.insert(facts.reference);
                    }
                }
            }
            Ok(attackers.len() >= *minimum as usize)
        }
        PublicCondition::ControllerAttackedThisTurn => {
            let Some(active) = active_controller(
                state,
                context.controller,
                "attacked condition requires a known controller",
            )?
            else {
                return Ok(false);
            };
            let turn_rows = current_turn_events(state)?;
            Ok(turn_rows.into_iter().any(|row| {
                if let EventKind::Combat(CombatEvent::AttackersDeclared {
                    player, attackers, ..
                }) = &row.kind
                {
                    *player == active && !attackers.is_empty()
                } else {
                    false
                }
            }))
        }
        PublicCondition::ObjectMatches { subject, predicate } => {
            if predicate.needs_completed_facts() {
                return Err(unsupported(
                    "stable condition cannot read completed characteristics",
                ));
            }
            let reference = if *subject == ConditionSubject::SourceAttachment {
                let Some(source) = context.source else { return Ok(false); };
                let Some(attachment) = current_object_attachment(state, source)? else { return Ok(false); };
                attachment.recipient
            } else {
                subject_ref(*subject)
                    .ok_or_else(|| invalid_state("public condition has no bound object"))?
            };
            let Some(card) = battlefield_object(state, reference)? else {
                return Ok(false);
            };
            let early = early_facts(state, catalog, card)?;
            Ok(PredicateFacts::before_modifiers_with_state(
                state,
                catalog,
                card,
                &early,
                super::predicates::ExtendedObjectFilters::from_object_predicate(predicate)
                    .needs_attachment_facts(),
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
            let source = match &quantity.domain {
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
                | QueryDomain::SourceTotalCounters
                | QueryDomain::SourceStat { .. }
                | QueryDomain::ControllerExperienceCounters
                | QueryDomain::ControllerLargestCreatureTypeGroup
                | QueryDomain::ControllerSpeed
                | QueryDomain::OpponentCount
                | QueryDomain::PartySize
                | QueryDomain::OpponentPoisonCounters
                | QueryDomain::ControllerLifeTotal
        | QueryDomain::OpponentCharacteristicValue(_)
                | QueryDomain::ControllerCommanderCastCount
                | QueryDomain::PlayersAtOrBelowHalfStartingLife
                | QueryDomain::OpponentsWithMoreLands
                | QueryDomain::OpponentsWithFewerCreatures
                | QueryDomain::OpponentsBelowHalfStartingLife
                | QueryDomain::ControllerTransformedPermanents
                | QueryDomain::ControlledCreatureAuras
                | QueryDomain::ControllerUnspentMana
                | QueryDomain::AttachedObjectTotalCounters
                | QueryDomain::AttachedObjectManaValue
                | QueryDomain::OwnedCommandersMaxManaValue
                | QueryDomain::SourceLinkedExile
                | QueryDomain::LinkedOpponentDefinition(_)
                | QueryDomain::LinkedOpponentHand
                | QueryDomain::Sum { .. }
                | QueryDomain::CreaturesAttackingController
                | QueryDomain::PlayersControllingMoreLands => context.source,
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
        PublicCondition::ControllerDevotionAtLeastLibrarySize { color } => {
            let Some(devotion) = count_devotion(state, catalog, context.controller, &[*color])?
            else {
                return Ok(false);
            };
            let _ = state
                .player(context.controller)
                .map_err(|_| invalid_state("devotion-library condition requires a known seat"))?;
            let library_len = state.objects_in(context.controller, Zone::Library).len();
            let library_len = i64::try_from(library_len)
                .map_err(|_| invalid_state("library size exceeds supported integer range"))?;
            Ok(devotion >= library_len)
        }
        PublicCondition::ControllerMaxSpeed => {
            let player = state
                .player(context.controller)
                .map_err(|_| invalid_state("max speed condition requires a known seat"))?;
            Ok(player.in_game && player.speed == Some(4))
        }
        PublicCondition::SourceRenowned => {
            let source = context.source.ok_or_else(|| invalid_state("renown requires a source"))?;
            Ok(battlefield_object(state, source)?.is_some() && state.is_renowned(source))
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
        PublicCondition::AllPlayersLifeAtMost { maximum } => {
            let controller = state
                .player(context.controller)
                .map_err(|_| invalid_state("life condition requires a known seat"))?;
            Ok(controller.in_game && state.players().iter().all(|player| {
                !player.in_game || player.life <= *maximum
            }))
        }
        PublicCondition::ControllerGraveyardReceivedPermanentTypeThisTurn { card_type } => {
            let Some(controller) = active_controller(
                state, context.controller, "graveyard movement requires a known seat",
            )? else {
                return Ok(false);
            };
            Ok(current_turn_events(state)?.into_iter().any(|event| {
                let EventKind::ZoneChanged {
                    from, origin: Zone::Battlefield, to, destination: Zone::Graveyard,
                    details: Some(details), ..
                } = &event.kind else {
                    return false;
                };
                details.before.as_ref().is_some_and(|facts| facts.has_type(*card_type))
                    && details.committed_owner().or_else(|| {
                        (*to).or(*from)
                            .and_then(|object| state.card(object.id))
                            .map(|card| card.owner)
                    }) == Some(controller)
            }))
        }
        PublicCondition::ControllerControlsGreatestCreatureStat { stat } => {
            let Some(controller) = active_controller(
                state, context.controller, "greatest creature stat requires a known seat",
            )? else {
                return Ok(false);
            };
            controls_creature_with_greatest_stat(state, catalog, controller, *stat)
        }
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
        PublicCondition::UpkeepParticipantHandCount {
            comparison,
            threshold,
        } => {
            let active = state.active_player();
            let _ = state
                .player(active)
                .map_err(|_| invalid_state("hand count condition requires a known active seat"))?;
            let count = i32::try_from(state.objects_in(active, Zone::Hand).len())
                .map_err(|_| invalid_state("hand count exceeds the supported integer range"))?;
            Ok(match comparison {
                HandCountComparison::AtLeast => count >= *threshold,
                HandCountComparison::AtMost => count <= *threshold,
                HandCountComparison::Equal => count == *threshold,
            })
        }
        PublicCondition::ControllerControlsDistinctCreaturePowersAtLeast { minimum } => {
            let mut powers = BTreeSet::new();
            for card in state.battlefield() {
                if card.controller != context.controller || card.phased_out {
                    continue;
                }
                if let Some(creature) = effective_creature(state, catalog, card.reference())? {
                    powers.insert(creature.power);
                }
            }
            Ok(powers.len() >= usize::try_from(*minimum).unwrap_or(usize::MAX))
        }
        PublicCondition::AbilityResolutionOrdinal { .. } => Err(unsupported(
            "ability resolution ordinal condition requires an ordinal counter",
        )),
        PublicCondition::ControllerLostLifePreviousTurn => {
            let Some(rows) = previous_turn_events(state)? else { return Ok(false) };
            Ok(rows.iter().any(|row| match &row.kind {
                EventKind::LifeLost { seat, amount, .. }
                | EventKind::EntryLifePaid { seat, amount }
                | EventKind::ActivationLifePaid { seat, amount, .. } =>
                    *seat == context.controller && *amount > 0,
                EventKind::LifeChanged { seat, delta } => *seat == context.controller && *delta < 0,
                _ => false,
            }))
        }
        PublicCondition::PreviousTurnSpellCondition { mode } => {
            let Some(prev_rows) = previous_turn_events(state)? else {
                return Ok(false);
            };
            let mut counts = BTreeMap::<SeatId, u32>::new();
            let mut total = 0u32;
            for row in prev_rows {
                if let EventKind::SpellCast { seat, .. } = &row.kind {
                    total = total.saturating_add(1);
                    let entry = counts.entry(*seat).or_insert(0);
                    *entry = entry.saturating_add(1);
                }
            }
            Ok(match mode {
                PreviousTurnSpellMode::NoSpells => total == 0,
                PreviousTurnSpellMode::OnePlayerTwoOrMore => {
                    counts.values().any(|count| *count >= 2)
                }
            })
        }
        PublicCondition::ManaSpentAtLeast { .. }
        | PublicCondition::CastDuringOwnMainPhase
        | PublicCondition::CastFromOrigin { .. }
        | PublicCondition::PaidSacrificeCharacteristic { .. }
        | PublicCondition::DeclaredCastCost { .. } => Err(unsupported(
            "cast-fact condition requires stack entry context",
        )),
        PublicCondition::ControllerCreatureNumericExists {
            characteristic,
            comparison,
            value,
            exclude_source,
        } => {
            if *exclude_source && context.source.is_none() {
                return Err(invalid_state(
                    "creature numeric condition exclusion requires an exact bound source",
                ));
            }
            let frame = CharacteristicRead::new(state, catalog);
            for card in state.battlefield() {
                if card.controller != context.controller || card.phased_out {
                    continue;
                }
                let card_ref = card.reference();
                if *exclude_source && context.source == Some(card_ref) {
                    continue;
                }
                let Some(facts) = frame.current(card_ref)? else {
                    continue;
                };
                if !facts.has_type(CardType::Creature) {
                    continue;
                }
                let stat = match characteristic {
                    EffectiveStat::Power => facts.power,
                    EffectiveStat::Toughness => facts.toughness,
                }
                .ok_or_else(|| {
                    invalid_state("admitted creature needs fixed power and toughness")
                })?;
                let matched = match comparison {
                    NumericComparison::AtLeast => stat >= *value,
                    NumericComparison::AtMost => stat <= *value,
                };
                if matched {
                    return Ok(true);
                }
            }
            Ok(false)
        }
        PublicCondition::PublicPowerAggregateAtLeast {
            characteristic,
            reduction,
            minimum,
        } => {
            let frame = CharacteristicRead::new(state, catalog);
            let mut sum = 0i64;
            let mut distinct = BTreeSet::new();
            for card in state.battlefield() {
                if card.controller != context.controller || card.phased_out {
                    continue;
                }
                let Some(facts) = frame.current(card.reference())? else {
                    continue;
                };
                if !facts.has_type(CardType::Creature) {
                    continue;
                }
                let stat = match characteristic {
                    EffectiveStat::Power => facts.power,
                    EffectiveStat::Toughness => facts.toughness,
                }
                .ok_or_else(|| {
                    invalid_state("admitted creature needs fixed power and toughness")
                })?;
                match reduction {
                    PowerAggregateReduction::Sum => {
                        sum =
                            checked_add_i64(sum, i64::from(stat), "power aggregate sum overflow")?;
                    }
                    PowerAggregateReduction::DistinctCount => {
                        distinct.insert(stat);
                    }
                }
            }
            match reduction {
                PowerAggregateReduction::Sum => Ok(sum >= i64::from(*minimum)),
                PowerAggregateReduction::DistinctCount => {
                    let count = i64::try_from(distinct.len())
                        .map_err(|_| invalid_state("distinct creature stat count overflow"))?;
                    Ok(count >= i64::from(*minimum))
                }
            }
        }
        PublicCondition::SourceAttackedThisTurn | PublicCondition::SourceAttackedBattleThisTurn => {
            let requires_battle = matches!(condition, PublicCondition::SourceAttackedBattleThisTurn);
            let source = context.source.ok_or_else(|| {
                invalid_state("source attacked condition requires its exact source")
            })?;
            let turn_rows = current_turn_events(state)?;
            Ok(turn_rows.into_iter().any(|row| {
                if let EventKind::Combat(CombatEvent::AttackersDeclared { attackers, .. }) =
                    &row.kind
                {
                    attackers
                        .iter()
                        .any(|assignment| assignment.attacker == source && (!requires_battle
                            || assignment.permanent.is_some_and(|recipient|
                                recipient.kind == crate::game::combat::AttackedPermanentKind::Battle)))
                } else {
                    false
                }
            }))
        }
        PublicCondition::PermanentColorIsMostCommon { color } => {
            if *color == ManaColor::Colorless {
                return Err(unsupported(
                    "most common color condition requires an actual color",
                ));
            }
            let mut counts = [0u64; 5];
            for card in state.battlefield() {
                if card.phased_out {
                    continue;
                }
                let early = early_facts(state, catalog, card)?;
                let mut seen = [false; 5];
                for &card_color in early.colors.iter() {
                    if card_color != ManaColor::Colorless {
                        let idx = card_color.index();
                        if !seen[idx] {
                            seen[idx] = true;
                            counts[idx] = counts[idx].saturating_add(1);
                        }
                    }
                }
            }
            let max_count = counts.into_iter().max().unwrap_or(0);
            Ok(max_count > 0 && counts[color.index()] == max_count)
        }
        PublicCondition::ControllerMoreLifeThanOpponent => {
            let controller = state
                .player(context.controller)
                .map_err(|_| invalid_state("life condition requires a known seat"))?;
            Ok(controller.in_game
                && state.players().iter().any(|player| {
                    player.in_game
                        && player.id != context.controller
                        && controller.life > player.life
                }))
        }
        PublicCondition::IsNight => Ok(state.is_night()),
        PublicCondition::TargetMatches { .. }
        | PublicCondition::TargetEnteredThisTurn { .. }
        | PublicCondition::TargetCharacteristicAtMost { .. }
        | PublicCondition::OriginalTargetControllerEqualsResolver { .. } => {
            Err(unsupported(
                "target-slot public condition requires resolving stack entry context",
            ))
        }
        PublicCondition::UniquePlayerMaximum { metric } => {
            Ok(unique_player_maximum(state, catalog, metric)?.is_some())
        }
        PublicCondition::SourceDealtDamageToOpponentThisTurn { require_combat } => {
            let source = context.source.ok_or_else(|| {
                invalid_state("source damage history condition requires its exact source")
            })?;
            let turn_rows = current_turn_events(state)?;
            Ok(turn_rows.into_iter().any(|row| {
                matches!(
                    &row.kind,
                    EventKind::Damage {
                        source: dmg_source,
                        target: events::DamageTarget::Player(seat),
                        dealt,
                        combat,
                        ..
                    } if *dealt > 0
                        && dmg_source.object == Some(source)
                        && (!*require_combat || *combat)
                        && *seat != context.controller
                )
            }))
        }
        PublicCondition::SourceEnteredBeforeThisTurn => {
            let source = context.source.ok_or_else(|| {
                invalid_state("entered-before-this-turn condition requires its exact source")
            })?;
            let turn = state.turn_sequence();
            Ok(battlefield_object(state, source)?
                .is_some_and(|card| turn > 0 && card.entered_on < turn))
        }
        PublicCondition::ControllerLifeAboveStartingAtLeast { minimum } => {
            let player = state
                .player(context.controller)
                .map_err(|_| invalid_state("life condition requires a known seat"))?;
            Ok(player.in_game
                && i64::from(player.life) - i64::from(state.config().starting_life)
                    >= i64::from(*minimum))
        }
        PublicCondition::OpponentIsMonarch => {
            let controller_active = state
                .player(context.controller)
                .is_ok_and(|player| player.in_game);
            Ok(controller_active
                && state.monarch().is_some_and(|holder| {
                    holder != context.controller
                        && state.player(holder).is_ok_and(|player| player.in_game)
                }))
        }
        PublicCondition::AnyOpponentCreatureCountAtLeast { minimum } => {
            if *minimum < 0 {
                return Err(unsupported(
                    "opponent creature count threshold must be non-negative",
                ));
            }
            let mut counts = BTreeMap::<SeatId, i64>::new();
            for player in state.players() {
                if player.in_game && player.id != context.controller {
                    counts.insert(player.id, 0);
                }
            }
            if *minimum == 0 {
                return Ok(!counts.is_empty());
            }
            let frame = CharacteristicRead::new(state, catalog);
            for card in state.battlefield() {
                if card.phased_out {
                    continue;
                }
                let Some(facts) = frame.current(card.reference())? else {
                    continue;
                };
                if !facts.has_type(CardType::Creature) {
                    continue;
                }
                if let Some(slot) = counts.get_mut(&facts.controller) {
                    *slot = checked_add_i64(*slot, 1, "opponent creature count overflow")?;
                }
            }
            Ok(counts.values().any(|&count| count >= i64::from(*minimum)))
        }
        PublicCondition::ControllerPutPlusOneOnCreatureThisTurn => {
            let mut found = false;
            for event in current_turn_events(state)? {
                let EventKind::CounterPlaced {
                    counter, actor: Some(actor), amount, was_creature, ..
                } = &event.kind else { continue };
                if *actor != context.controller || *amount == 0
                    || counter != counter_name(CounterKind::PlusOnePlusOne)
                {
                    continue;
                }
                found |= was_creature.ok_or_else(|| unsupported("counter lacks placement-time type"))?;
            }
            Ok(found)
        }
        PublicCondition::SourceReceivedCounterThisTurn => {
            let source = context.source.ok_or_else(|| {
                invalid_state("source counter history condition requires its exact source")
            })?;
            let turn_rows = current_turn_events(state)?;
            Ok(turn_rows.into_iter().any(|row| {
                matches!(
                    &row.kind,
                    EventKind::CounterPlaced {
                        subject,
                        amount,
                        ..
                    } if *amount > 0 && *subject == source
                )
            }))
        }
        PublicCondition::OtherCreatureEnteredThisTurnAtLeast { minimum } => {
            if *minimum < 0 {
                return Err(unsupported(
                    "other creature entered threshold must be non-negative",
                ));
            }
            let source = context.source.ok_or_else(|| {
                invalid_state("other creature entered condition requires its exact source")
            })?;
            let turn_rows = current_turn_events(state)?;
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::ZoneChanged {
                    origin,
                    to,
                    destination: Zone::Battlefield,
                    entry,
                    ..
                } = &row.kind
                    && *origin != Zone::Battlefield
                    && *to != Some(source)
                    && zone_change_has_type(
                        state,
                        catalog,
                        *to,
                        entry.as_ref(),
                        CardType::Creature,
                    )
                {
                    let Some(seat) = zone_change_entering_seat(state, row.id, *to, entry.as_ref())
                    else {
                        return Err(invalid_state(
                            "other creature entered history lacks entering controller",
                        ));
                    };
                    if seat == context.controller {
                        count = checked_add_i64(
                            count,
                            1,
                            "other creature entered count overflow",
                        )?;
                    }
                }
            }
            Ok(count >= i64::from(*minimum))
        }
        PublicCondition::ControlsGreatestManaValueArtifact => {
            let frame = CharacteristicRead::new(state, catalog);
            let mut global_max: Option<u32> = None;
            let mut controller_max: Option<u32> = None;
            for card in state.battlefield() {
                if card.phased_out {
                    continue;
                }
                let Some(facts) = frame.current(card.reference())? else {
                    continue;
                };
                if !facts.has_type(CardType::Artifact) {
                    continue;
                }
                let mv = facts.mana_value.ok_or_else(|| {
                    invalid_state(
                        "greatest mana value artifact check requires an available mana value",
                    )
                })?;
                global_max = Some(global_max.map_or(mv, |prior| prior.max(mv)));
                if facts.controller == context.controller {
                    controller_max = Some(controller_max.map_or(mv, |prior| prior.max(mv)));
                }
            }
            Ok(matches!(
                (controller_max, global_max),
                (Some(ctrl), Some(all)) if ctrl >= all
            ))
        }
        PublicCondition::ControlsEachGreatestPowerCreature => {
            let frame = CharacteristicRead::new(state, catalog);
            let mut global_max: Option<i32> = None;
            let mut controller_has_max = false;
            let mut opponent_has_max = false;
            for card in state.battlefield() {
                if card.phased_out {
                    continue;
                }
                let Some(facts) = frame.current(card.reference())? else {
                    continue;
                };
                if !facts.has_type(CardType::Creature) {
                    continue;
                }
                let power = facts.power.ok_or_else(|| {
                    invalid_state("admitted creature needs fixed power and toughness")
                })?;
                match global_max {
                    None => {
                        global_max = Some(power);
                        controller_has_max = facts.controller == context.controller;
                        opponent_has_max = facts.controller != context.controller;
                    }
                    Some(current) if power > current => {
                        global_max = Some(power);
                        controller_has_max = facts.controller == context.controller;
                        opponent_has_max = facts.controller != context.controller;
                    }
                    Some(current) if power == current => {
                        if facts.controller == context.controller {
                            controller_has_max = true;
                        } else {
                            opponent_has_max = true;
                        }
                    }
                    Some(_) => {}
                }
            }
            Ok(global_max.is_some() && controller_has_max && !opponent_has_max)
        }
        PublicCondition::OtherPermanentSubtypeEnteredThisTurn { subtype } => {
            if !is_valid_player_maximum_subtype(subtype) {
                return Err(unsupported(
                    "subtype entered condition must use a normalized lowercase name",
                ));
            }
            let source = context.source.ok_or_else(|| {
                invalid_state("other subtype entered condition requires its exact source")
            })?;
            let turn_rows = current_turn_events(state)?;
            Ok(turn_rows.into_iter().any(|row| {
                matches!(
                    &row.kind,
                    EventKind::ZoneChanged {
                        origin,
                        to,
                        destination: Zone::Battlefield,
                        entry,
                        ..
                    } if *origin != Zone::Battlefield
                        && *to != Some(source)
                        && zone_change_has_subtype(state, catalog, *to, entry.as_ref(), subtype)
                        && zone_change_entering_seat(state, row.id, *to, entry.as_ref())
                            == Some(context.controller)
                )
            }))
        }
        PublicCondition::OtherPermanentSubtypeDiedThisTurn { subtype } => {
            if !is_valid_player_maximum_subtype(subtype) {
                return Err(unsupported(
                    "subtype died condition must use a normalized lowercase name",
                ));
            }
            let source = context.source.ok_or_else(|| {
                invalid_state("other subtype died condition requires its exact source")
            })?;
            let turn_rows = current_turn_events(state)?;
            Ok(turn_rows.into_iter().any(|row| {
                if let EventKind::ZoneChanged {
                    from,
                    origin: Zone::Battlefield,
                    to,
                    destination: Zone::Graveyard,
                    details,
                    ..
                } = &row.kind
                    && *from != Some(source)
                {
                    let before = details.as_ref().and_then(|d| d.before.as_ref());
                    zone_change_has_subtype(state, catalog, *from, before, subtype)
                        && zone_change_departing_seat(state, row.id, *from, *to, details.as_ref())
                            == Some(context.controller)
                } else {
                    false
                }
            }))
        }
        PublicCondition::ArtifactSubtypeSacrificedThisTurn { subtype } => {
            if !is_valid_player_maximum_subtype(subtype) {
                return Err(unsupported(
                    "artifact subtype sacrificed condition must use a normalized lowercase name",
                ));
            }
            let turn_rows = current_turn_events(state)?;
            Ok(turn_rows.into_iter().any(|row| {
                if let EventKind::ZoneChanged {
                    from,
                    origin: Zone::Battlefield,
                    to,
                    destination,
                    details,
                    ..
                } = &row.kind
                    && *destination != Zone::Battlefield
                    && details.as_ref().is_some_and(|d| d.sacrificed)
                {
                    let before = details.as_ref().and_then(|d| d.before.as_ref());
                    zone_change_has_type(state, catalog, *from, before, CardType::Artifact)
                        && zone_change_has_subtype(state, catalog, *from, before, subtype)
                        && zone_change_departing_seat(state, row.id, *from, *to, details.as_ref())
                            == Some(context.controller)
                } else {
                    false
                }
            }))
        }
        PublicCondition::ControllerAtOrBelowHalfStartingLife => {
            let player = state
                .player(context.controller)
                .map_err(|_| invalid_state("life condition requires a known seat"))?;
            Ok(player.in_game && i64::from(player.life) * 2 <= i64::from(state.config().starting_life))
        }
        PublicCondition::ControllerBelowStartingLife => {
            let player = state
                .player(context.controller)
                .map_err(|_| invalid_state("life condition requires a known seat"))?;
            Ok(player.in_game && player.life < state.config().starting_life)
        }
        PublicCondition::OpponentHasGreaterMetric { metric } => {
            let controller = state
                .player(context.controller)
                .map_err(|_| invalid_state("opponent metric condition requires a known seat"))?;
            if !controller.in_game {
                return Ok(false);
            }
            match metric {
                OpponentGreaterMetric::Life => Ok(state.players().iter().any(|player| {
                    player.in_game
                        && player.id != context.controller
                        && player.life > controller.life
                })),
                OpponentGreaterMetric::CreatureCount => {
                    let mut counts = BTreeMap::<SeatId, i64>::new();
                    for player in state.players() {
                        if player.in_game {
                            counts.insert(player.id, 0);
                        }
                    }
                    let frame = CharacteristicRead::new(state, catalog);
                    for card in state.battlefield() {
                        if card.phased_out {
                            continue;
                        }
                        let Some(facts) = frame.current(card.reference())? else {
                            continue;
                        };
                        if !facts.has_type(CardType::Creature) {
                            continue;
                        }
                        if let Some(slot) = counts.get_mut(&facts.controller) {
                            *slot = checked_add_i64(*slot, 1, "creature count overflow")?;
                        }
                    }
                    let own = counts.get(&context.controller).copied().unwrap_or(0);
                    Ok(counts
                        .iter()
                        .any(|(&seat, &count)| seat != context.controller && count > own))
                }
            }
        }
        PublicCondition::ControllerLargestCreatureTypeGroup { minimum } => {
            if *minimum == 0 {
                return Err(unsupported(
                    "creature type group threshold must be positive",
                ));
            }
            Ok(controller_largest_creature_type_group(state, catalog, context.controller)? >= *minimum)
        }
        PublicCondition::NamedEquipmentOnControlledCreature { name } => {
            condition.validate_stable()?;
            for card in state.battlefield() {
                if card.phased_out || card.attached_to.is_none() {
                    continue;
                }
                let equipment = early_facts(state, catalog, card)?;
                if !equipment.has_type(CardType::Artifact)
                    || !equipment.has_subtype("equipment")
                    || !equipment.name().eq_ignore_ascii_case(name)
                {
                    continue;
                }
                let Some(link) = current_object_attachment(state, card.reference())? else {
                    continue;
                };
                let Some(wearer) = battlefield_object(state, link.recipient)? else {
                    continue;
                };
                if wearer.controller == context.controller
                    && early_facts(state, catalog, wearer)?.has_type(CardType::Creature)
                {
                    return Ok(true);
                }
            }
            Ok(false)
        }
        PublicCondition::ControllerHasOtherNamedCreature { name } => {
            if !is_valid_card_name(name) {
                return Err(unsupported(
                    "named creature condition requires a non-empty trimmed name",
                ));
            }
            let source = context.source.ok_or_else(|| {
                invalid_state("named creature condition requires its exact source")
            })?;
            let frame = CharacteristicRead::new(state, catalog);
            for card in state.battlefield() {
                if card.phased_out || card.reference() == source {
                    continue;
                }
                let Some(facts) = frame.current(card.reference())? else {
                    continue;
                };
                if facts.controller == context.controller
                    && facts.has_type(CardType::Creature)
                    && facts.name.eq_ignore_ascii_case(name)
                {
                    return Ok(true);
                }
            }
            Ok(false)
        }
        PublicCondition::AttachedControllerHasOtherCreature { required } => {
            let source = context.source.ok_or_else(|| invalid_state("missing attachment source"))?;
            let Some(link) = current_object_attachment(state, source)? else { return Ok(false) };
            if recipient != Some(link.recipient) {
                return Ok(false);
            }
            let Some(host) = battlefield_object(state, link.recipient)? else { return Ok(false) };
            if !early_facts(state, catalog, host)?.has_type(CardType::Creature) {
                return Ok(false);
            }
            // Layer 6 depends only on the recipient's controller and Layer 4
            // types. Reading completed characteristics here would recurse.
            for other in state.battlefield() {
                if !other.phased_out && other.controller == host.controller
                    && other.reference() != link.recipient
                    && early_facts(state, catalog, other)?.has_type(CardType::Creature)
                {
                    return Ok(*required);
                }
            }
            Ok(!*required)
        }
        PublicCondition::AttachedCreatureHasGreatestPower => {
            let source = context.source.ok_or_else(|| {
                invalid_state("attached creature condition requires its exact source")
            })?;
            let Some(link) = current_object_attachment(state, source)? else {
                return Ok(false);
            };
            let frame = CharacteristicRead::new(state, catalog);
            let Some(host_facts) = frame.current(link.recipient)? else {
                return Ok(false);
            };
            if !host_facts.has_type(CardType::Creature) {
                return Ok(false);
            }
            let host_power = host_facts.power.ok_or_else(|| {
                invalid_state("admitted creature needs fixed power and toughness")
            })?;
            let mut max_power: Option<i32> = None;
            for card in state.battlefield() {
                if card.phased_out {
                    continue;
                }
                let Some(facts) = frame.current(card.reference())? else {
                    continue;
                };
                if !facts.has_type(CardType::Creature) {
                    continue;
                }
                let power = facts.power.ok_or_else(|| {
                    invalid_state("admitted creature needs fixed power and toughness")
                })?;
                max_power = Some(max_power.map_or(power, |prior| prior.max(power)));
            }
            Ok(max_power.is_some_and(|max| host_power >= max))
        }
        PublicCondition::ControllerLacksRingBearer => {
            let player = state.player(context.controller)
                .map_err(|_| invalid_state("Ring-bearer condition lost its controller"))?;
            Ok(player.in_game && player.ring_state.as_ref()
                .and_then(|ring| ring.current_ring_bearer(state, context.controller)).is_none())
        }
        PublicCondition::NoCurrentMonarch => Ok(state
            .monarch()
            .is_none_or(|holder| !state.player(holder).is_ok_and(|player| player.in_game))),
        PublicCondition::ControllerHasTheInitiative => {
            let controller_active = state
                .player(context.controller)
                .is_ok_and(|player| player.in_game);
            Ok(controller_active && state.initiative() == Some(context.controller))
        }
        PublicCondition::SourceSiegeModeEquals { mode } => {
            let source = context.source.ok_or_else(|| {
                invalid_state("source siege mode condition requires its exact source")
            })?;
            Ok(battlefield_object(state, source)?.is_some()
                && state.chosen_siege_mode(source) == Some(*mode))
        }
        PublicCondition::ActivePlayerControlsMoreOfTypeThanController { card_type } => {
            let active = state.active_player();
            if active == context.controller
                || !state.player(active).is_ok_and(|player| player.in_game)
                || !state
                    .player(context.controller)
                    .is_ok_and(|player| player.in_game)
            {
                return Ok(false);
            }
            let frame = CharacteristicRead::new(state, catalog);
            let mut active_count = 0i64;
            let mut controller_count = 0i64;
            for card in state.battlefield() {
                if card.phased_out {
                    continue;
                }
                let Some(facts) = frame.current(card.reference())? else {
                    continue;
                };
                if !facts.has_type(*card_type) {
                    continue;
                }
                if facts.controller == active {
                    active_count =
                        checked_add_i64(active_count, 1, "active permanent count overflow")?;
                } else if facts.controller == context.controller {
                    controller_count = checked_add_i64(
                        controller_count,
                        1,
                        "controller permanent count overflow",
                    )?;
                }
            }
            Ok(active_count > controller_count)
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
    let mut values = ResultValues::printed(early.printed, card);
    if early.has_type(CardType::Creature) && super::owned_creature_flash(state, catalog, card)? {
        grant_keywords(&mut values.keywords, &[crate::game::artifacts::Keyword::Flash]);
    }
    if card.zone == Zone::Battlefield && card.permanent_statuses().unearthed {
        grant_keywords(&mut values.keywords, &[crate::game::artifacts::Keyword::Haste]);
    }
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
        .flat_map(|printed| printed.live_programs(card))
    {
        let AbilityKind::StatDefinition { definition } = &ability.kind else {
            continue;
        };
        // A CDA reads the precise current card even off the battlefield.
        // Ordinary resolving SourceCounter operands still need a live permanent.
        let read_term = |term: &QueryQuantity| -> Result<i32, Error> {
            if let QueryDomain::SourceCounter { counter } = term.domain {
                let count = card.counters.get(counter_name(counter)).copied().unwrap_or(0);
                return i32::try_from(count).map_err(|_| invalid_state("stat counter overflow"));
            }
            read_quantity(state, catalog, term, context, ReadStage::StablePublic)?
                .ok_or_else(|| invalid_state("characteristic definition requires available public facts"))
        };
        let quantity = match &definition.quantity.domain {
            QueryDomain::Sum { terms } => {
                let mut total = 0i32;
                for term in terms {
                    total = total.checked_add(read_term(term)?)
                        .ok_or_else(|| invalid_state("stat sum overflow"))?;
                }
                total
            }
            _ => read_term(&definition.quantity)?,
        };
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
        let target_ref = card.reference();
        // The earlier type layer has already seen the copy. Read its Layer 1
        // stats before rejecting a creature whose printed face has no stats.
        if card.zone == Zone::Battlefield {
            let copied_stat = |get: fn(&super::forms::CopyValues) -> Option<Option<i32>>| {
                state.continuous_effects.iter().enumerate().filter_map(|(index, effect)| {
                    if effect.target != target_ref || super::forms::copy_duration_survived_cleanup(
                        effect.duration, effect.applied_turn, state.turn_sequence(),
                    ) {
                        return None;
                    }
                    let copy = effect.copy_values.as_ref()?;
                    let stat = get(copy).or_else(|| {
                        (copy.power.is_none() && copy.toughness.is_none()
                            && copy.card_types.as_ref().is_some_and(|types| !types.contains(&CardType::Creature)))
                            .then_some(None)
                    })?;
                    Some((effect.copy_timestamp.unwrap_or(0), index, stat))
                }).max_by_key(|&(timestamp, index, _)| (timestamp, index))
                    .and_then(|(_, _, stat)| stat)
            };
            values.power = values.power.or_else(|| copied_stat(|copy| copy.power));
            values.toughness = values.toughness.or_else(|| copied_stat(|copy| copy.toughness));
        }
        for effect in &state.continuous_effects {
            if effect.target == target_ref {
                if let Some(p) = effect.base_power {
                    values.power = Some(p);
                }
                if let Some(t) = effect.base_toughness {
                    values.toughness = Some(t);
                }
            }
        }
        if values.power.is_none() || values.toughness.is_none() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "admitted creature lacks a fixed or defined stat",
            ));
        }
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
    let quantity_opt = match (excluded_recipient, &modifier.quantity.domain) {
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

/// CR 700.8b: Count the maximum number of party roles (`Cleric`, `Rogue`,
/// `Warrior`, `Wizard`) that can be filled simultaneously by distinct
/// phased-in creatures controlled by `controller`, each creature filling at
/// most one role. Exact bitmask matching over all 16 role subsets (`0..=4`).
fn count_party_size(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
) -> Result<Option<i64>, Error> {
    let Some(controller) = active_controller(
        state,
        controller,
        "party size requires a known controller",
    )?
    else {
        return Ok(None);
    };
    let mut reachable = [false; 16];
    reachable[0] = true;
    for card in state
        .battlefield()
        .filter(|card| card.controller == controller && !card.phased_out)
    {
        let early = early_facts(state, catalog, card)?;
        if !early.has_type(CardType::Creature) {
            continue;
        }
        let mut role_mask = 0usize;
        for (bit, party_type) in PARTY_TYPES.iter().enumerate() {
            if early.all_creature_types || early.has_subtype(party_type) {
                role_mask |= 1usize << bit;
            }
        }
        if role_mask == 0 {
            continue;
        }
        for mask in (0..16).rev() {
            if !reachable[mask] {
                continue;
            }
            let mut rem = role_mask & !mask;
            while rem != 0 {
                let bit = rem & rem.wrapping_neg();
                reachable[mask | bit] = true;
                rem &= rem - 1;
            }
        }
        if reachable[0b1111] {
            return Ok(Some(4));
        }
    }
    let max_roles = (0usize..16)
        .filter(|&mask| reachable[mask])
        .map(|mask| mask.count_ones())
        .max()
        .unwrap_or(0);
    Ok(Some(i64::from(max_roles)))
}

fn require_bound_scope(scope: ZoneScope) -> Result<(), Error> {
    match scope {
        ZoneScope::Controller | ZoneScope::Opponent | ZoneScope::AllPlayers => Ok(()),
        ZoneScope::TargetPlayer => Err(unsupported(
            "target_player scope requires an explicit seat binding",
        )),
        ZoneScope::EachPlayer => Err(unsupported(
            "each_player scope requires an explicit per-player seat binding",
        )),
    }
}

fn metric_scope(metric: &TurnMetric) -> Option<ZoneScope> {
    match metric {
        TurnMetric::OpponentsAttacked
        | TurnMetric::ControlsGreatestPowerCreature
        | TurnMetric::NontokenCreaturesDied
        | TurnMetric::NontokenCreaturesDiedIntoOwnGraveyard
        | TurnMetric::PermanentsOfSubtypeDied { .. }
        | TurnMetric::ControlledSubtypeEntries { .. }
        | TurnMetric::ControlledNontokenCreaturesEntered
        | TurnMetric::OpponentsWhoDrewAtLeastTwo
        | TurnMetric::OpponentsWhoHadTwoLandsEnter
        | TurnMetric::PlayersWhoDiscarded
        | TurnMetric::ControllerDamageReceived
        | TurnMetric::ControllerTokensCreated => None,
        TurnMetric::SpellsCast { scope }
        | TurnMetric::CreatureSpellsCast { scope }
        | TurnMetric::NoncreatureSpellsCast { scope }
        | TurnMetric::InstantOrSorcerySpellsCast { scope }
        | TurnMetric::CardsDrawn { scope }
        | TurnMetric::LifeGained { scope }
        | TurnMetric::LifeLost { scope }
        | TurnMetric::MaxPlayerLifeLost { scope }
        | TurnMetric::CreaturesDied { scope }
        | TurnMetric::PermanentsLeft { scope, .. }
        | TurnMetric::PermanentsEntered { scope, .. }
        | TurnMetric::CardsArrivedGraveyard { scope, .. }
        | TurnMetric::CreaturesAttacked { scope }
        | TurnMetric::SpellsWarped { scope }
        | TurnMetric::NonhandSpellsCast { scope }
        | TurnMetric::CardsDiscarded { scope }
        | TurnMetric::CardsLeftGraveyard { scope }
        | TurnMetric::PermanentsSacrificed { scope, .. }
        | TurnMetric::SpellsCastFromOrigin { scope, .. }
        | TurnMetric::CardsArrivedExile { scope }
        | TurnMetric::PermanentsArrivedHand { scope }
        | TurnMetric::CommittedCrime { scope }
        | TurnMetric::CompletedDungeon { scope } => Some(*scope),
    }
}

fn scope_matches(controller: SeatId, scope: ZoneScope, seat: SeatId) -> bool {
    match scope {
        ZoneScope::Controller => seat == controller,
        ZoneScope::Opponent => seat != controller,
        ZoneScope::AllPlayers => true,
        ZoneScope::TargetPlayer | ZoneScope::EachPlayer => false,
    }
}

/// Exact declared player attacks by the same object incarnation in the current turn.
pub(crate) fn players_attacked_by_source(
    state: &State,
    source: crate::game::state::ObjectRef,
) -> Result<std::collections::BTreeSet<crate::game::state::SeatId>, Error> {
    let mut players = std::collections::BTreeSet::new();
    for event in current_turn_events(state)? {
        if let EventKind::Combat(CombatEvent::AttackersDeclared { attackers, .. }) = &event.kind {
            players.extend(attackers.iter().filter(|attack| {
                attack.attacker == source && attack.permanent.is_none()
            }).map(|attack| attack.defender));
        }
    }
    Ok(players)
}

pub(crate) fn distinct_attackers_this_turn(
    state: &State,
    controller: Option<SeatId>,
) -> Result<usize, Error> {
    let mut seen = BTreeSet::new();
    for event in current_turn_events(state)? {
        if let EventKind::Combat(CombatEvent::AttackersDeclared { player, attackers, .. }) = &event.kind
            && controller.is_none_or(|controller| controller == *player)
        {
            seen.extend(attackers.iter().map(|assignment| assignment.attacker));
        }
    }
    Ok(seen.len())
}

pub(crate) fn current_turn_events(state: &State) -> Result<Vec<&Event>, Error> {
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

fn previous_turn_events(state: &State) -> Result<Option<Vec<&Event>>, Error> {
    let current_turn = state.turn_sequence();
    if current_turn <= 1 {
        return Ok(None);
    }
    let prev_turn = current_turn - 1;
    let journal = events::journal(state);
    if events::has_event_time(state) {
        let mut rows = Vec::new();
        let mut found_prev = false;
        for row in journal {
            let stamp = events::event_time(state, row.id)
                .ok_or_else(|| invalid_state("event time index lacks a retained journal row"))?;
            if stamp.turn_sequence == prev_turn {
                found_prev = true;
                rows.push(row);
            }
        }
        if !found_prev {
            return Err(invalid_state(
                "turn history lacks its previous turn boundary",
            ));
        }
        return Ok(Some(rows));
    }
    let mut seen_turn: Option<u64> = None;
    let mut found_prev = false;
    let mut rows = Vec::new();
    for row in journal {
        if let EventKind::Scheduler(SchedulerEvent::TurnBegan { number, .. }) = row.kind {
            seen_turn = Some(number);
            if number == prev_turn {
                found_prev = true;
            }
            continue;
        }
        if seen_turn == Some(prev_turn) {
            rows.push(row);
        }
    }
    if !found_prev {
        return Err(invalid_state(
            "turn history lacks its previous turn boundary",
        ));
    }
    Ok(Some(rows))
}

fn zone_change_has_type(
    state: &State,
    catalog: &Catalog,
    object_ref: Option<ObjectRef>,
    facts: Option<&super::CharacteristicFacts>,
    card_type: CardType,
) -> bool {
    if let Some(facts) = facts {
        return facts.has_type(card_type);
    }
    object_ref
        .and_then(|reference| state.card(reference.id))
        .and_then(|card| catalog.card(&card.definition))
        .is_some_and(|def| def.card_types.contains(&card_type))
}

fn zone_change_has_subtype(
    state: &State,
    catalog: &Catalog,
    object_ref: Option<ObjectRef>,
    facts: Option<&super::CharacteristicFacts>,
    subtype: &str,
) -> bool {
    if let Some(facts) = facts {
        return facts
            .subtypes
            .iter()
            .any(|actual| actual.eq_ignore_ascii_case(subtype))
            || (facts.all_creature_types
                && (facts.has_type(CardType::Creature) || facts.has_type(CardType::Kindred))
                && super::forms::is_creature_subtype(subtype));
    }
    object_ref
        .and_then(|reference| state.card(reference.id))
        .and_then(|card| catalog.card(&card.definition))
        .is_some_and(|def| {
            def.subtypes
                .iter()
                .any(|actual| actual.eq_ignore_ascii_case(subtype))
        })
}

fn zone_change_departing_seat(
    state: &State,
    event_id: events::EventId,
    from: Option<ObjectRef>,
    to: Option<ObjectRef>,
    details: Option<&events::ZoneDetails>,
) -> Option<SeatId> {
    details
        .and_then(|d| d.before.as_ref().map(|f| f.controller))
        .or_else(|| events::event_changes(state, event_id).and_then(|c| c.players.last().copied()))
        .or_else(|| from.and_then(|r| state.card(r.id)).map(|c| c.owner))
        .or_else(|| to.and_then(|r| state.card(r.id)).map(|c| c.owner))
}

fn zone_change_entering_seat(
    state: &State,
    event_id: events::EventId,
    to: Option<ObjectRef>,
    entry: Option<&super::CharacteristicFacts>,
) -> Option<SeatId> {
    entry
        .map(|f| f.controller)
        .or_else(|| events::event_changes(state, event_id).and_then(|c| c.players.last().copied()))
        .or_else(|| to.and_then(|r| state.card(r.id)).map(|c| c.controller))
}

fn zone_change_graveyard_seat(
    state: &State,
    event_id: events::EventId,
    from: Option<ObjectRef>,
    to: Option<ObjectRef>,
    details: Option<&events::ZoneDetails>,
    from_battlefield_only: bool,
) -> Option<SeatId> {
    if from_battlefield_only {
        return zone_change_departing_seat(state, event_id, from, to, details);
    }
    events::event_changes(state, event_id)
        .and_then(|c| c.players.first().copied())
        .or_else(|| to.and_then(|r| state.card(r.id)).map(|c| c.owner))
        .or_else(|| from.and_then(|r| state.card(r.id)).map(|c| c.owner))
        .or_else(|| {
            details
                .and_then(|d| d.before.as_ref())
                .map(|f| f.controller)
        })
}

fn controls_creature_with_greatest_stat(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    stat: EffectiveStat,
) -> Result<bool, Error> {
    let frame = CharacteristicRead::new(state, catalog);
    let mut global_max = None::<i32>;
    let mut controller_max = None::<i32>;
    for card in state.battlefield() {
        if card.phased_out {
            continue;
        }
        let Some(facts) = frame.current(card.reference())? else {
            continue;
        };
        if !facts.has_type(CardType::Creature) {
            continue;
        }
        let value = match stat {
            EffectiveStat::Power => facts.power,
            EffectiveStat::Toughness => facts.toughness,
        }
        .ok_or_else(|| invalid_state("admitted creature needs fixed power and toughness"))?;
        global_max = Some(global_max.map_or(value, |prior| prior.max(value)));
        if card.controller == controller {
            controller_max = Some(controller_max.map_or(value, |prior| prior.max(value)));
        }
    }
    Ok(matches!(
        (controller_max, global_max),
        (Some(controlled), Some(all)) if controlled == all
    ))
}

fn read_turn_history(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    metric: &TurnMetric,
) -> Result<Option<i64>, Error> {
    if let Some(scope) = metric_scope(metric) {
        require_bound_scope(scope)?;
    }
    let Some(active) = active_controller(
        state,
        controller,
        "quantity requires a known controller",
    )?
    else {
        return Ok(None);
    };
    match metric {
        TurnMetric::ControlsGreatestPowerCreature => {
            let has_greatest = controls_creature_with_greatest_stat(
                state, catalog, active, EffectiveStat::Power,
            )?;
            return Ok(Some(i64::from(has_greatest)));
        }
        TurnMetric::CommittedCrime { scope } => {
            let turn = state.turn_sequence();
            let committed = match *scope {
                ZoneScope::Controller => {
                    events::has_committed_crime_in_turn(state, turn, active)
                }
                ZoneScope::Opponent => events::crime_events_in_turn(state, turn, None)
                    .iter()
                    .any(|record| record.actor != active),
                ZoneScope::AllPlayers => {
                    !events::crime_events_in_turn(state, turn, None).is_empty()
                }
                ZoneScope::TargetPlayer | ZoneScope::EachPlayer => {
                    return Err(unsupported("unbound zone scope requires a seat binding"));
                }
            };
            return Ok(Some(i64::from(committed)));
        }
        // This fact is cumulative across the game. The current journey can
        // be absent after completion, so consult the persistent seat history.
        TurnMetric::CompletedDungeon { scope: ZoneScope::Controller } => {
            return Ok(Some(i64::from(state.dungeon_journey(active)
                .is_some_and(|journey| journey.has_completed_any()))));
        }
        TurnMetric::CompletedDungeon { .. } => {
            return Err(unsupported("dungeon completion requires the controller"));
        }
        _ => {}
    }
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
                    && scope_matches(active, *scope, *seat)
                {
                    count = count
                        .checked_add(1)
                        .ok_or_else(|| invalid_state("spells cast count overflow"))?;
                }
            }
            count
        }
        TurnMetric::SpellsCastFromOrigin { scope, origin } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::SpellCast {
                    seat,
                    origin: cast_origin,
                    ..
                } = &row.kind
                    && *cast_origin == *origin
                    && scope_matches(active, *scope, *seat)
                {
                    count = count
                        .checked_add(1)
                        .ok_or_else(|| invalid_state("spells cast from origin count overflow"))?;
                }
            }
            count
        }
        TurnMetric::CardsArrivedExile { scope } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::ZoneChanged {
                    from,
                    origin,
                    to,
                    destination: Zone::Exile,
                    details,
                    ..
                } = &row.kind
                    && *origin != Zone::Exile
                    && !details.as_ref().is_some_and(|d| d.token)
                {
                    let seat_ok = match *scope {
                        ZoneScope::AllPlayers => true,
                        ZoneScope::TargetPlayer | ZoneScope::EachPlayer => {
                            return Err(unsupported("unbound zone scope requires a seat binding"));
                        }
                        ZoneScope::Controller | ZoneScope::Opponent => {
                            let Some(seat) = zone_change_graveyard_seat(
                                state,
                                row.id,
                                *from,
                                *to,
                                details.as_ref(),
                                false,
                            ) else {
                                return Err(invalid_state(
                                    "cards arrived exile history lacks subject seat",
                                ));
                            };
                            scope_matches(active, *scope, seat)
                        }
                    };
                    if seat_ok {
                        count = count
                            .checked_add(1)
                            .ok_or_else(|| invalid_state("cards arrived exile count overflow"))?;
                    }
                }
            }
            count
        }
        TurnMetric::PermanentsArrivedHand { scope } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::ZoneChanged {
                    from,
                    origin: Zone::Battlefield,
                    to,
                    destination: Zone::Hand,
                    ..
                } = &row.kind
                {
                    let seat_ok = match *scope {
                        ZoneScope::AllPlayers => true,
                        ZoneScope::TargetPlayer | ZoneScope::EachPlayer => {
                            return Err(unsupported("unbound zone scope requires a seat binding"));
                        }
                        ZoneScope::Controller | ZoneScope::Opponent => {
                            let Some(owner) = to
                                .and_then(|r| state.card(r.id))
                                .map(|c| c.owner)
                                .or_else(|| from.and_then(|r| state.card(r.id)).map(|c| c.owner))
                            else {
                                return Err(invalid_state(
                                    "permanents arrived hand history lacks card owner",
                                ));
                            };
                            scope_matches(active, *scope, owner)
                        }
                    };
                    if seat_ok {
                        count = count.checked_add(1).ok_or_else(|| {
                            invalid_state("permanents arrived hand count overflow")
                        })?;
                    }
                }
            }
            count
        }
        TurnMetric::CreatureSpellsCast { scope } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::SpellCast {
                    seat,
                    source,
                    facts,
                    ..
                } = &row.kind
                    && scope_matches(active, *scope, *seat)
                {
                    let is_creature = if let Some(facts) = facts.as_ref() {
                        facts.has_type(CardType::Creature)
                    } else if let Some(def) = state
                        .card(source.id)
                        .and_then(|card| catalog.card(&card.definition))
                    {
                        def.card_types.contains(&CardType::Creature)
                    } else {
                        return Err(invalid_state(
                            "creature spells cast history lacks spell characteristics",
                        ));
                    };
                    if is_creature {
                        count = count.checked_add(1).ok_or_else(|| {
                            invalid_state("creature spells cast count overflow")
                        })?;
                    }
                }
            }
            count
        }
        TurnMetric::NoncreatureSpellsCast { scope } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::SpellCast { seat, facts, .. } = &row.kind
                    && scope_matches(active, *scope, *seat)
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
                    && scope_matches(active, *scope, *seat)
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
        TurnMetric::ControllerTokensCreated => {
            crate::game::events::controller_tokens_created_this_turn(state, active)
                .map_err(|_| invalid_state("token creation turn count overflow"))?
        }
        TurnMetric::CardsDrawn { scope } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::CardDrawn { seat, .. } = &row.kind
                    && scope_matches(active, *scope, *seat)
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
                        if scope_matches(active, *scope, *seat) =>
                    {
                        i64::from(*amount)
                    }
                    EventKind::LifeChanged { seat, delta }
                        if *delta > 0 && scope_matches(active, *scope, *seat) =>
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
        TurnMetric::ControllerDamageReceived =>
            crate::game::events::damage_received_in_turn_rows(turn_rows, active)
                .map_err(|_| invalid_state("damage received total overflow"))?,
        TurnMetric::LifeLost { scope } => {
            let mut total = 0i64;
            for row in turn_rows {
                let lost = match &row.kind {
                    EventKind::LifeLost { seat, amount, .. }
                    | EventKind::EntryLifePaid { seat, amount }
                    | EventKind::ActivationLifePaid { seat, amount, .. }
                        if scope_matches(active, *scope, *seat) =>
                    {
                        i64::from(*amount)
                    }
                    EventKind::LifeChanged { seat, delta }
                        if *delta < 0 && scope_matches(active, *scope, *seat) =>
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
        TurnMetric::MaxPlayerLifeLost { scope } => {
            let mut by_seat = BTreeMap::<SeatId, i64>::new();
            for row in turn_rows {
                let (seat, lost) = match &row.kind {
                    EventKind::LifeLost { seat, amount, .. }
                    | EventKind::EntryLifePaid { seat, amount }
                    | EventKind::ActivationLifePaid { seat, amount, .. }
                        if scope_matches(active, *scope, *seat) =>
                    {
                        (*seat, i64::from(*amount))
                    }
                    EventKind::LifeChanged { seat, delta }
                        if *delta < 0 && scope_matches(active, *scope, *seat) =>
                    {
                        (
                            *seat,
                            i64::from(*delta)
                                .checked_neg()
                                .ok_or_else(|| invalid_state("life lost delta overflow"))?,
                        )
                    }
                    _ => continue,
                };
                let entry = by_seat.entry(seat).or_insert(0);
                *entry = entry
                    .checked_add(lost)
                    .ok_or_else(|| invalid_state("life lost total overflow"))?;
            }
            by_seat.into_values().max().unwrap_or(0)
        }
        TurnMetric::NontokenCreaturesDied
        | TurnMetric::NontokenCreaturesDiedIntoOwnGraveyard
        | TurnMetric::PermanentsOfSubtypeDied { .. } => {
            let mut count = 0i64;
            for row in turn_rows {
                let EventKind::ZoneChanged {
                    origin: Zone::Battlefield, destination: Zone::Graveyard,
                    from, to, details, ..
                } = &row.kind else { continue };
                let (Some(from), Some(to), Some(details)) = (from, to, details) else {
                    return Err(invalid_state("filtered death lacks public move identity"));
                };
                let before = details.before.as_ref().filter(|facts| {
                    facts.zone == Zone::Battlefield && facts.reference == *from
                        && from.id == to.id && from.incarnation.checked_add(1) == Some(to.incarnation)
                }).ok_or_else(|| invalid_state("filtered death lacks exact last-known facts"))?;
                let counts = if let TurnMetric::PermanentsOfSubtypeDied { subtype } = metric {
                    if super::forms::is_non_creature_subtype(subtype) {
                        return Err(unsupported("death history requires a creature subtype"));
                    }
                    zone_change_has_subtype(state, catalog, Some(*from), Some(before), subtype)
                } else if details.token || !before.has_type(CardType::Creature) {
                    false
                } else if matches!(metric, TurnMetric::NontokenCreaturesDiedIntoOwnGraveyard) {
                    state.retained_object_owner(from.id)
                        .ok_or_else(|| invalid_state("death history lacks the graveyard owner"))? == active
                } else {
                    true
                };
                if counts {
                    count = count.checked_add(1).ok_or_else(|| invalid_state("death count overflow"))?;
                }
            }
            count
        }
        TurnMetric::OpponentsWhoDrewAtLeastTwo | TurnMetric::OpponentsWhoHadTwoLandsEnter => {
            let mut counts = BTreeMap::<SeatId, u8>::new();
            for row in turn_rows {
                let seat = match (metric, &row.kind) {
                    (TurnMetric::OpponentsWhoDrewAtLeastTwo, EventKind::CardDrawn { seat, .. }) => *seat,
                    (TurnMetric::OpponentsWhoHadTwoLandsEnter, EventKind::ZoneChanged {
                        origin, destination: Zone::Battlefield, entry, to, ..
                    }) if *origin != Zone::Battlefield => {
                        let facts = entry.as_ref().filter(|facts| {
                            facts.zone == Zone::Battlefield && Some(facts.reference) == *to
                        }).ok_or_else(|| invalid_state("land event lacks entry facts"))?;
                        if !facts.has_type(CardType::Land) { continue; }
                        facts.controller
                    }
                    _ => continue,
                };
                let player = state.player(seat)
                    .map_err(|_| invalid_state("opponent threshold has an unknown player"))?;
                if seat != active && player.in_game {
                    let n = counts.entry(seat).or_default();
                    *n = n.saturating_add(1).min(2);
                }
            }
            i64::try_from(counts.values().filter(|&&count| count == 2).count())
                .map_err(|_| invalid_state("opponent threshold count overflow"))?
        }
        TurnMetric::ControlledSubtypeEntries { subtype } => {
            if !is_valid_player_maximum_subtype(subtype) || super::forms::is_non_creature_subtype(subtype) {
                return Err(unsupported("invalid controlled subtype history"));
            }
            let mut count = 0i64;
            for row in turn_rows {
                let EventKind::ZoneChanged {
                    origin, destination: Zone::Battlefield, to, entry, ..
                } = &row.kind else { continue };
                if *origin == Zone::Battlefield { continue; }
                let facts = entry.as_ref().filter(|facts| {
                    facts.zone == Zone::Battlefield && Some(facts.reference) == *to
                }).ok_or_else(|| invalid_state("controlled subtype history lost its arrival facts"))?;
                if facts.controller == active
                    && zone_change_has_subtype(state, catalog, *to, Some(facts), subtype)
                {
                    count = checked_add_i64(count, 1, "subtype entry count overflow")?;
                }
            }
            count
        }
        TurnMetric::ControlledNontokenCreaturesEntered => {
            let mut count = 0i64;
            for row in turn_rows {
                let EventKind::ZoneChanged {
                    origin, destination: Zone::Battlefield, to, entry, details, ..
                } = &row.kind else { continue };
                if *origin == Zone::Battlefield { continue; }
                let details = details.as_ref().ok_or_else(|| invalid_state("entry lacks token identity"))?;
                if details.token { continue; }
                let facts = entry.as_ref().filter(|facts| {
                    facts.zone == Zone::Battlefield && Some(facts.reference) == *to
                }).ok_or_else(|| invalid_state("entry history lacks committed characteristics"))?;
                if facts.controller == active && facts.has_type(CardType::Creature) {
                    count = count.checked_add(1).ok_or_else(|| invalid_state("entry count overflow"))?;
                }
            }
            count
        }
        TurnMetric::CreaturesDied { scope } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::ZoneChanged {
                    from,
                    origin: Zone::Battlefield,
                    to,
                    destination: Zone::Graveyard,
                    details,
                    ..
                } = &row.kind
                {
                    let before = details.as_ref().and_then(|d| d.before.as_ref());
                    if !zone_change_has_type(state, catalog, *from, before, CardType::Creature) {
                        continue;
                    }
                    let seat_ok = match *scope {
                        ZoneScope::AllPlayers => true,
                        ZoneScope::TargetPlayer | ZoneScope::EachPlayer => {
                            return Err(unsupported("unbound zone scope requires a seat binding"));
                        }
                        ZoneScope::Controller | ZoneScope::Opponent => {
                            let Some(seat) = zone_change_departing_seat(
                                state,
                                row.id,
                                *from,
                                *to,
                                details.as_ref(),
                            ) else {
                                return Err(invalid_state(
                                    "creatures died history lacks departing controller",
                                ));
                            };
                            scope_matches(active, *scope, seat)
                        }
                    };
                    if seat_ok {
                        count = count
                            .checked_add(1)
                            .ok_or_else(|| invalid_state("creatures died count overflow"))?;
                    }
                }
            }
            count
        }
        TurnMetric::PermanentsLeft {
            scope,
            exclude_lands,
        } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::ZoneChanged {
                    from,
                    origin: Zone::Battlefield,
                    to,
                    destination,
                    details,
                    ..
                } = &row.kind
                    && *destination != Zone::Battlefield
                {
                    let before = details.as_ref().and_then(|d| d.before.as_ref());
                    if *exclude_lands
                        && zone_change_has_type(state, catalog, *from, before, CardType::Land)
                    {
                        continue;
                    }
                    let seat_ok = match *scope {
                        ZoneScope::AllPlayers => true,
                        ZoneScope::TargetPlayer | ZoneScope::EachPlayer => {
                            return Err(unsupported("unbound zone scope requires a seat binding"));
                        }
                        ZoneScope::Controller | ZoneScope::Opponent => {
                            let Some(seat) = zone_change_departing_seat(
                                state,
                                row.id,
                                *from,
                                *to,
                                details.as_ref(),
                            ) else {
                                return Err(invalid_state(
                                    "permanents left history lacks departing controller",
                                ));
                            };
                            scope_matches(active, *scope, seat)
                        }
                    };
                    if seat_ok {
                        count = count
                            .checked_add(1)
                            .ok_or_else(|| invalid_state("permanents left count overflow"))?;
                    }
                }
            }
            count
        }
        TurnMetric::PermanentsEntered {
            scope,
            card_type,
            exclude_lands,
        } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::ZoneChanged {
                    origin,
                    to,
                    destination: Zone::Battlefield,
                    entry,
                    ..
                } = &row.kind
                    && *origin != Zone::Battlefield
                {
                    if *exclude_lands
                        && zone_change_has_type(
                            state,
                            catalog,
                            *to,
                            entry.as_ref(),
                            CardType::Land,
                        )
                    {
                        continue;
                    }
                    if let Some(required) = *card_type
                        && !zone_change_has_type(state, catalog, *to, entry.as_ref(), required)
                    {
                        continue;
                    }
                    let seat_ok = match *scope {
                        ZoneScope::AllPlayers => true,
                        ZoneScope::TargetPlayer | ZoneScope::EachPlayer => {
                            return Err(unsupported("unbound zone scope requires a seat binding"));
                        }
                        ZoneScope::Controller | ZoneScope::Opponent => {
                            let Some(seat) =
                                zone_change_entering_seat(state, row.id, *to, entry.as_ref())
                            else {
                                return Err(invalid_state(
                                    "permanents entered history lacks entering controller",
                                ));
                            };
                            scope_matches(active, *scope, seat)
                        }
                    };
                    if seat_ok {
                        count = count
                            .checked_add(1)
                            .ok_or_else(|| invalid_state("permanents entered count overflow"))?;
                    }
                }
            }
            count
        }
        TurnMetric::CardsArrivedGraveyard {
            scope,
            from_battlefield_only,
            exclude_battlefield_origin,
            types_all,
            types_any,
        } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::ZoneChanged {
                    from,
                    origin,
                    to,
                    destination: Zone::Graveyard,
                    details,
                    ..
                } = &row.kind
                    && *origin != Zone::Graveyard
                    && (!*from_battlefield_only || *origin == Zone::Battlefield)
                    && (!*exclude_battlefield_origin || *origin != Zone::Battlefield)
                {
                    if !types_all.is_empty() || !types_any.is_empty() {
                        let before = details.as_ref().and_then(|d| d.before.as_ref());
                        let type_ref = to.filter(|r| state.card(r.id).is_some()).or(*from);
                        let all_ok = types_all.iter().all(|ty| {
                            zone_change_has_type(state, catalog, type_ref, before, *ty)
                        });
                        let any_ok = types_any.is_empty()
                            || types_any.iter().any(|ty| {
                                zone_change_has_type(state, catalog, type_ref, before, *ty)
                            });
                        if !all_ok || !any_ok {
                            continue;
                        }
                    }
                    let seat_ok = match *scope {
                        ZoneScope::AllPlayers => true,
                        ZoneScope::TargetPlayer | ZoneScope::EachPlayer => {
                            return Err(unsupported("unbound zone scope requires a seat binding"));
                        }
                        ZoneScope::Controller | ZoneScope::Opponent => {
                            let Some(seat) = zone_change_graveyard_seat(
                                state,
                                row.id,
                                *from,
                                *to,
                                details.as_ref(),
                                *from_battlefield_only,
                            ) else {
                                return Err(invalid_state(
                                    "cards arrived graveyard history lacks subject seat",
                                ));
                            };
                            scope_matches(active, *scope, seat)
                        }
                    };
                    if seat_ok {
                        count = count.checked_add(1).ok_or_else(|| {
                            invalid_state("cards arrived graveyard count overflow")
                        })?;
                    }
                }
            }
            count
        }
        TurnMetric::CreaturesAttacked { scope } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::Combat(CombatEvent::AttackersDeclared {
                    player, attackers, ..
                }) = &row.kind
                    && scope_matches(active, *scope, *player)
                {
                    let declared = i64::try_from(attackers.len())
                        .map_err(|_| invalid_state("creatures attacked count overflow"))?;
                    count = count
                        .checked_add(declared)
                        .ok_or_else(|| invalid_state("creatures attacked count overflow"))?;
                }
            }
            count
        }
        TurnMetric::SpellsWarped { scope } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::SpellCast {
                    seat,
                    warped: true,
                    ..
                } = &row.kind
                    && scope_matches(active, *scope, *seat)
                {
                    count = count
                        .checked_add(1)
                        .ok_or_else(|| invalid_state("spells warped count overflow"))?;
                }
            }
            count
        }
        TurnMetric::NonhandSpellsCast { scope } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::SpellCast { seat, origin, .. } = &row.kind
                    && *origin != Zone::Hand
                    && scope_matches(active, *scope, *seat)
                {
                    count = count
                        .checked_add(1)
                        .ok_or_else(|| invalid_state("nonhand spells cast count overflow"))?;
                }
            }
            count
        }
        TurnMetric::CardsDiscarded { scope } => {
            let mut discarded = BTreeSet::new();
            for row in turn_rows {
                match &row.kind {
                    EventKind::EffectDiscarded { owner, members, .. }
                        if scope_matches(active, *scope, *owner) =>
                    {
                        for member in members {
                            discarded.insert(*member);
                        }
                    }
                    EventKind::Cycled {
                        seat,
                        discard_event,
                        ..
                    } if scope_matches(active, *scope, *seat) => {
                        discarded.insert(*discard_event);
                    }
                    _ => {}
                }
            }
            i64::try_from(discarded.len())
                .map_err(|_| invalid_state("cards discarded count overflow"))?
        }
        TurnMetric::PlayersWhoDiscarded => {
            let mut players = BTreeSet::new();
            for row in turn_rows {
                match &row.kind {
                    EventKind::EffectDiscarded { owner, .. } => {
                        players.insert(*owner);
                    }
                    EventKind::Cycled { seat, .. } => {
                        players.insert(*seat);
                    }
                    _ => {}
                }
            }
            i64::try_from(players.len())
                .map_err(|_| invalid_state("players who discarded count overflow"))?
        }
        TurnMetric::CardsLeftGraveyard { scope } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::ZoneChanged {
                    from,
                    origin: Zone::Graveyard,
                    to,
                    destination,
                    details,
                    ..
                } = &row.kind
                    && *destination != Zone::Graveyard
                {
                    let seat_ok = match *scope {
                        ZoneScope::AllPlayers => true,
                        ZoneScope::TargetPlayer | ZoneScope::EachPlayer => {
                            return Err(unsupported("unbound zone scope requires a seat binding"));
                        }
                        ZoneScope::Controller | ZoneScope::Opponent => {
                            let Some(seat) = zone_change_graveyard_seat(
                                state,
                                row.id,
                                *from,
                                *to,
                                details.as_ref(),
                                false,
                            ) else {
                                return Err(invalid_state(
                                    "cards left graveyard history lacks subject seat",
                                ));
                            };
                            scope_matches(active, *scope, seat)
                        }
                    };
                    if seat_ok {
                        count = count.checked_add(1).ok_or_else(|| {
                            invalid_state("cards left graveyard count overflow")
                        })?;
                    }
                }
            }
            count
        }
        TurnMetric::PermanentsSacrificed { scope, card_type } => {
            let mut count = 0i64;
            for row in turn_rows {
                if let EventKind::ZoneChanged {
                    from,
                    origin: Zone::Battlefield,
                    to,
                    destination,
                    details,
                    ..
                } = &row.kind
                    && *destination != Zone::Battlefield
                    && details.as_ref().is_some_and(|d| d.sacrificed)
                {
                    let before = details.as_ref().and_then(|d| d.before.as_ref());
                    if let Some(required) = *card_type
                        && !zone_change_has_type(state, catalog, *from, before, required)
                    {
                        continue;
                    }
                    let seat_ok = match *scope {
                        ZoneScope::AllPlayers => true,
                        ZoneScope::TargetPlayer | ZoneScope::EachPlayer => {
                            return Err(unsupported("unbound zone scope requires a seat binding"));
                        }
                        ZoneScope::Controller | ZoneScope::Opponent => {
                            let Some(seat) = zone_change_departing_seat(
                                state,
                                row.id,
                                *from,
                                *to,
                                details.as_ref(),
                            ) else {
                                return Err(invalid_state(
                                    "permanents sacrificed history lacks departing controller",
                                ));
                            };
                            scope_matches(active, *scope, seat)
                        }
                    };
                    if seat_ok {
                        count = count.checked_add(1).ok_or_else(|| {
                            invalid_state("permanents sacrificed count overflow")
                        })?;
                    }
                }
            }
            count
        }
        TurnMetric::ControlsGreatestPowerCreature
        | TurnMetric::CommittedCrime { .. }
        | TurnMetric::CompletedDungeon { .. } => {
            unreachable!("handled before turn event lookup")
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
            layout: Default::default(),
            secondary_face: None,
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
        let mut hidden = state.clone();
        let original = hidden.card(hidden.objects_in(A, Zone::Battlefield)[1]).unwrap().reference();
        let exiled = hidden.move_object(original, Zone::Exile, None).unwrap();
        let creatures = ObjectPredicate {
            zones: vec![Zone::Exile], types_all: vec![CardType::Creature], ..Default::default()
        };
        let count_exiled = |s:&State| count_zone_objects(
            s, &catalog, Some(A), Zone::Exile, &creatures, ctx, ReadStage::StablePublic,
        ).unwrap();
        assert_eq!(count_exiled(&hidden), Some(1));
        hidden.object_mut(exiled).unwrap().face_down = true;
        assert_eq!(count_exiled(&hidden), Some(0));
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
    fn effect_flying_threshold_reads_completed_keywords_and_never_stable_feedback() {
        let creature = def(SMALL_CREATURE,"Flyer",vec![CardType::Creature],vec!["bird"],vec![ManaColor::Blue],
            Some(ManaCost { generic:0, colored:[0,1,0,0,0,0] }),Some((2,2)),AbilityKind::Spell);
        let mut flyer = creature;
        flyer.keywords = vec![crate::game::artifacts::Keyword::Flying];
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![flyer]).unwrap();
        let state = State::from_fixture(&catalog, Fixture {
            game_id:"completed-flying".into(), seed:7, first_player:A, config:GameConfig::default(),
            players: vec![FixturePlayer { label:"A".into(),life:40 }, FixturePlayer { label:"B".into(),life:40 }],
            cards: vec![FixtureCard {definition:SMALL_CREATURE.into(),owner:A,controller:A,
                zone:Zone::Battlefield,tapped:false,commander:false}],
        }).unwrap();
        let predicate = ObjectPredicate {
            zones:vec![Zone::Battlefield], types_all:vec![CardType::Creature],
            controller:crate::game::artifacts::ControllerRelation::ContextController,
            keywords_all:vec![crate::game::artifacts::Keyword::Flying], ..Default::default()
        };
        let condition = PublicCondition::QuantityAtLeast { subject:ConditionSubject::Source,minimum:1,
            quantity:QueryQuantity {domain:QueryDomain::Battlefield,predicate,reduction:QueryReduction::Count} };
        assert!(condition.validate_for_effect().is_ok());
        assert!(condition.validate_stable().is_err());
        assert!(public_effect_condition_holds(&state,&catalog,&condition,MatchContext {controller:A,source:None},None).unwrap());
        assert!(!public_effect_condition_holds(&state,&catalog,&condition,MatchContext {controller:B,source:None},None).unwrap());
        let mut bad = condition.clone();
        let PublicCondition::QuantityAtLeast { quantity, .. } = &mut bad else { panic!(); };
        quantity.predicate.keywords_all = vec![crate::game::artifacts::Keyword::Haste];
        assert!(bad.validate_for_effect().is_err());
        assert!(public_condition_holds(&state,&catalog,&PublicCondition::OpponentHasEmptyHand,
            MatchContext {controller:A,source:None},None).unwrap());
        assert!(!public_condition_holds(&state,&catalog,&PublicCondition::ControllerUnlockedRoomDoorsAtLeast { minimum:2 },
            MatchContext {controller:A,source:None},None).unwrap());
    }

    #[test]
    fn subtype_attack_history_uses_declaration_facts_after_attacker_leaves() {
        use crate::game::combat::{AttackAssignment, AttackDeclaration, DeclaredAttack};
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![def(
            SMALL_CREATURE, "School Scout", vec![CardType::Creature], vec!["merfolk"],
            vec![ManaColor::Blue], Some(ManaCost { generic: 1, colored: [0; 6] }),
            Some((2, 2)), AbilityKind::Spell,
        )]).unwrap();
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "subtype-attack-history".into(), seed: 7, first_player: A,
            config: GameConfig::default(), players: vec![
                FixturePlayer { label: "A".into(), life: 20 },
                FixturePlayer { label: "B".into(), life: 20 },
            ], cards: vec![FixtureCard { definition: SMALL_CREATURE.into(), owner: A,
                controller: A, zone: Zone::Battlefield, tapped: false, commander: false }],
        }).unwrap();
        let attacker = state.battlefield().next().unwrap().reference();
        let assignment = AttackAssignment { attacker, defender: B, permanent: None };
        let facts = crate::game::layers::current_characteristics(&state, &catalog, attacker).unwrap().unwrap();
        let declaration = AttackDeclaration { active: A, members: vec![DeclaredAttack {
            facts, recipient: assignment.recipient(), commander: None, token: Some(false),
            attached_attack_sources: vec![], had_counter: false, equipment: vec![], saddled: false,
        }] };
        let holds = |state: &State, controller, minimum, subtype: &str| {
            public_condition_holds(state, &catalog,
                &PublicCondition::ControllerAttackedWithSubtypeAtLeast { subtype: subtype.into(), minimum },
                MatchContext { controller, source: None }, None).unwrap()
        };
        assert!(!holds(&state, A, 1, "merfolk"));
        events::publish_attack_declaration(&mut state, &catalog, declaration.clone(), vec![assignment]).unwrap();
        events::publish_attack_declaration(&mut state, &catalog, declaration, vec![assignment]).unwrap();
        state.move_object(attacker, Zone::Graveyard, None).unwrap();
        assert!(holds(&state, A, 1, "merfolk"));
        assert!(!holds(&state, A, 2, "merfolk"));
        assert!(!holds(&state, B, 1, "merfolk"));
        assert!(!holds(&state, A, 1, "bear"));
    }

    #[test]
    fn public_green_mana_quantity_tracks_controller_pool_and_refuses_other_colors() {
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![def(
            SMALL_CREATURE, "Grizzly", vec![CardType::Creature], vec!["bear"],
            vec![ManaColor::Green], Some(ManaCost { generic: 1, colored: [0; 6] }),
            Some((2, 2)), AbilityKind::Spell,
        )]).unwrap();
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "green-mana-quantity".into(), seed: 7, first_player: A,
            config: GameConfig::default(), players: vec![
                FixturePlayer { label: "A".into(), life: 20 },
                FixturePlayer { label: "B".into(), life: 20 },
            ], cards: vec![],
        }).unwrap();
        let mut pool = [0; 6];
        pool[ManaColor::Green.index()] = 3;
        pool[ManaColor::Red.index()] = 5;
        state.set_mana(A, pool).unwrap();
        state.set_mana(B, [1; 6]).unwrap();
        let mut quantity = QueryQuantity { domain: QueryDomain::ControllerUnspentMana,
            reduction: QueryReduction::Count, predicate: ObjectPredicate {
                colors_all: vec![ManaColor::Green], ..ObjectPredicate::default()
            }
        };
        let read = |state: &State, controller, quantity: &QueryQuantity| {
            read_quantity(state, &catalog, quantity, MatchContext { controller, source: None }, ReadStage::StablePublic)
        };
        assert_eq!(read(&state, A, &quantity).unwrap(), Some(3));
        assert_eq!(read(&state, B, &quantity).unwrap(), Some(1));
        pool[ManaColor::Green.index()] = 0;
        state.set_mana(A, pool).unwrap();
        assert_eq!(read(&state, A, &quantity).unwrap(), Some(0));
        quantity.predicate.colors_all = vec![ManaColor::Red];
        assert!(read(&state, A, &quantity).is_err());
    }

    #[test]
    fn extended_public_conditions_evaluate_live_state_and_fail_closed_for_blessing() {
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![def(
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
        assert!(!public_condition_holds(&state, &catalog, &PublicCondition::SourceRenowned, ctx, None).unwrap());
        state.commit_permanent_status_change(source_ref, crate::game::layers::PermanentStatusChange::BecomeRenowned).unwrap();
        assert!(public_condition_holds(&state, &catalog, &PublicCondition::SourceRenowned, ctx, None).unwrap());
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

        // Empty library with 0 devotion satisfies devotion >= library size (Thassa's Oracle).
        assert!(public_condition_holds(
            &state,
            &catalog,
            &PublicCondition::ControllerDevotionAtLeastLibrarySize {
                color: ManaColor::Blue,
            },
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
                    warped: false,
                    evoked: false,
                    offering: None,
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

        // Prior spells were all cast from Zone::Hand, so non-hand count starts at 0.
        assert_eq!(
            read(TurnMetric::NonhandSpellsCast {
                scope: ZoneScope::Controller,
            }),
            Some(0)
        );
        for (id, seat, origin) in [
            (901u64, A, Zone::Exile),
            (902u64, B, Zone::Graveyard),
        ] {
            events::emit(
                &mut state,
                EventKind::SpellCast {
                    seat,
                    source: ObjectRef {
                        id: ObjectId(id),
                        incarnation: 1,
                    },
                    origin,
                    ability: format!("spell:{id}"),
                    targets: vec![],
                    spent: [0; 6],
                    spent_sources: vec![],
                    kicker_paid: false,
                    warped: false,
                    evoked: false,
                    offering: None,
                    announced_x: None,
                    addons: vec![],
                    default_destination: None,
                    facts: None,
                },
            )
            .unwrap();
        }
        let read_nonhand = |scope: ZoneScope| {
            read_quantity_wide(
                &state,
                &catalog,
                &QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::NonhandSpellsCast { scope }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                ctx,
                ReadStage::StablePublic,
            )
            .unwrap()
        };
        assert_eq!(
            read_nonhand(ZoneScope::Controller),
            Some(1)
        );
        assert_eq!(
            read_nonhand(ZoneScope::Opponent),
            Some(1)
        );
        assert_eq!(
            read_nonhand(ZoneScope::AllPlayers),
            Some(2)
        );

        let read_discarded = |s: &State| {
            read_quantity_wide(
                s,
                &catalog,
                &QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::PlayersWhoDiscarded),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                ctx,
                ReadStage::StablePublic,
            )
            .unwrap()
        };
        assert_eq!(read_discarded(&state), Some(0));
        events::emit(
            &mut state,
            EventKind::EffectDiscarded {
                actor: A,
                owner: A,
                members: vec![events::EventId(1)],
            },
        )
        .unwrap();
        events::emit(
            &mut state,
            EventKind::EffectDiscarded {
                actor: A,
                owner: A,
                members: vec![events::EventId(2)],
            },
        )
        .unwrap();
        assert_eq!(read_discarded(&state), Some(1));
        events::emit(
            &mut state,
            EventKind::Cycled {
                seat: B,
                source: ObjectRef {
                    id: ObjectId(903),
                    incarnation: 1,
                },
                ability: "cycle:903".into(),
                discard_event: events::EventId(3),
            },
        )
        .unwrap();
        assert_eq!(read_discarded(&state), Some(2));
    }

    #[test]
    fn linked_hand_count_is_scalar_and_bound_to_one_source_incarnation() {
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![def(
            SMALL_CREATURE, "Fixture", vec![CardType::Creature], vec![], vec![ManaColor::Green],
            Some(ManaCost { generic: 0, colored: [0, 0, 0, 0, 1, 0] }),
            Some((1, 1)), AbilityKind::Spell,
        )]).unwrap();
        let c = SeatId(2);
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "linked-hand-count".into(), seed: 12, first_player: A,
            config: GameConfig::default(),
            players: ["Alice", "Bob", "Carol"].into_iter()
                .map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: [A, B, B, c].into_iter().map(|owner| FixtureCard {
                definition: SMALL_CREATURE.into(), owner, controller: owner, zone: Zone::Hand,
                tapped: false, commander: false,
            }).collect(),
        }).unwrap();
        let card = state.card(state.objects_in(A, Zone::Hand)[0]).unwrap().reference();
        let source = state.move_object(card, Zone::Battlefield, Some(A)).unwrap();
        state.install_entry_opponent(source, B).unwrap();
        let read = |state: &State, source| read_quantity(
            state, &catalog,
            &QueryQuantity {
                domain: QueryDomain::LinkedOpponentHand,
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            MatchContext { controller: A, source: Some(source) },
            ReadStage::StablePublic,
        ).unwrap();
        assert_eq!(read(&state, source), Some(2));
        let mut inspected = QueryQuantity {
            domain: QueryDomain::LinkedOpponentHand,
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        };
        inspected.predicate.types_any = vec![CardType::Creature];
        assert!(inspected.validate().is_err());
        let departed = state.move_object(source, Zone::Exile, None).unwrap();
        let returned = state.move_object(departed, Zone::Battlefield, Some(A)).unwrap();
        assert_eq!(read(&state, source), None);
        assert_eq!(read(&state, returned), None);
        state.install_entry_opponent(returned, c).unwrap();
        assert_eq!(read(&state, returned), Some(1));
        state.eliminate_many(&[c]).unwrap();
        assert_eq!(read(&state, returned), None);
    }

    #[test]
    fn linked_opponent_definition_tracks_only_the_current_entry_choice() {
        const PLAINS_ID: &str = "30000000-0000-0000-0000-000000000091";
        let seat_c = SeatId(2);
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![def(
            PLAINS_ID,
            "Plains",
            vec![CardType::Land],
            vec!["plains"],
            vec![],
            None,
            None,
            AbilityKind::Activated {
                activation: ActivationSpec::from_v1(ManaColor::White),
            },
        )])
        .unwrap();
        let land = |owner: SeatId| FixtureCard {
            definition: PLAINS_ID.into(),
            owner,
            controller: owner,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let make_state = |cards: Vec<FixtureCard>| {
            State::from_fixture(
                &catalog,
                Fixture {
                    game_id: "fixture-linked-opponent".into(),
                    seed: 19,
                    first_player: A,
                    config: GameConfig::default(),
                    players: vec![
                        FixturePlayer {
                            label: "Alice".into(),
                            life: 40,
                        },
                        FixturePlayer {
                            label: "Bob".into(),
                            life: 40,
                        },
                        FixturePlayer {
                            label: "Carol".into(),
                            life: 40,
                        },
                    ],
                    cards,
                },
            )
            .unwrap()
        };
        use crate::game::artifacts::quantity::LinkedOpponentMetric;
        let mut state = make_state(vec![
            FixtureCard { zone: Zone::Hand, ..land(A) },
            FixtureCard { tapped: true, ..land(B) },
            land(B),
            FixtureCard { tapped: true, ..land(seat_c) },
            FixtureCard { zone: Zone::Hand, ..land(B) },
            FixtureCard { zone: Zone::Hand, ..land(seat_c) },
        ]);
        let initial = state.card(state.objects_in(A, Zone::Hand)[0]).unwrap().reference();
        let source = state.move_object(initial, Zone::Battlefield, Some(A)).unwrap();
        let read = |state: &State, metric| {
            read_quantity(state, &catalog, &QueryQuantity {
                domain: QueryDomain::LinkedOpponentDefinition(metric),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            }, MatchContext { controller: A, source: Some(source) }, ReadStage::StablePublic)
                .unwrap()
        };
        assert_eq!(read(&state, LinkedOpponentMetric::TappedLands), Some(0));
        state.install_entry_opponent(source, B).unwrap();
        assert_eq!(read(&state, LinkedOpponentMetric::TappedLands), Some(1));
        assert_eq!(read(&state, LinkedOpponentMetric::HandSize), Some(1));
        assert_eq!(read(&state, LinkedOpponentMetric::Creatures), Some(0));
        state.player_mut(B).unwrap().in_game = false;
        assert_eq!(read(&state, LinkedOpponentMetric::HandSize), Some(0));
    }

    #[test]
    fn opponents_with_more_lands_counts_live_phased_in_opponents() {
        const PLAINS_ID: &str = "30000000-0000-0000-0000-000000000091";
        let seat_c = SeatId(2);
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![def(
            PLAINS_ID,
            "Plains",
            vec![CardType::Land],
            vec!["plains"],
            vec![],
            None,
            None,
            AbilityKind::Activated {
                activation: ActivationSpec::from_v1(ManaColor::White),
            },
        )])
        .unwrap();
        let land = |owner: SeatId| FixtureCard {
            definition: PLAINS_ID.into(),
            owner,
            controller: owner,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let make_state = |cards: Vec<FixtureCard>| {
            State::from_fixture(
                &catalog,
                Fixture {
                    game_id: "fixture-opponents-more-lands".into(),
                    seed: 19,
                    first_player: A,
                    config: GameConfig::default(),
                    players: vec![
                        FixturePlayer {
                            label: "Alice".into(),
                            life: 40,
                        },
                        FixturePlayer {
                            label: "Bob".into(),
                            life: 40,
                        },
                        FixturePlayer {
                            label: "Carol".into(),
                            life: 40,
                        },
                    ],
                    cards,
                },
            )
            .unwrap()
        };
        let read_more = |state: &State, controller: SeatId| {
            read_quantity(
                state,
                &catalog,
                &QueryQuantity {
                    domain: QueryDomain::OpponentsWithMoreLands,
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                MatchContext {
                    controller,
                    source: None,
                },
                ReadStage::StablePublic,
            )
            .unwrap()
        };

        // Tie (1 each) -> 0.
        let tied = make_state(vec![land(A), land(B), land(seat_c)]);
        assert_eq!(read_more(&tied, A), Some(0));

        // B has 2, C has 3, A has 1 -> 2 opponents ahead; B sees 1 (C); C sees 0.
        let mut ahead = make_state(vec![
            land(A),
            land(B),
            land(B),
            land(seat_c),
            land(seat_c),
            land(seat_c),
        ]);
        assert_eq!(read_more(&ahead, A), Some(2));
        assert_eq!(read_more(&ahead, B), Some(1));
        assert_eq!(read_more(&ahead, seat_c), Some(0));

        // Eliminated opponent is excluded; eliminated controller returns None.
        ahead.player_mut(seat_c).unwrap().in_game = false;
        assert_eq!(read_more(&ahead, A), Some(1));
        ahead.player_mut(A).unwrap().in_game = false;
        assert_eq!(read_more(&ahead, A), None);
    }

    #[test]
    fn opponents_with_fewer_creatures_uses_current_phased_in_control() {
        let seat_c = SeatId(2);
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![def(
            SMALL_CREATURE, "Creature", vec![CardType::Creature], Vec::new(),
            Vec::new(), Some(ManaCost { generic: 1, colored: [0; 6] }), Some((1, 1)),
            AbilityKind::Spell,
        )]).unwrap();
        let creature = |owner, controller| FixtureCard {
            definition: SMALL_CREATURE.into(), owner, controller,
            zone: Zone::Battlefield, tapped: false, commander: false,
        };
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "fewer-creatures".into(),
            seed: 1,
            first_player: A,
            config: GameConfig::default(),
            players: ["A", "B", "C"].into_iter().map(|label| FixturePlayer {
                label: label.into(), life: 40,
            }).collect(),
            cards: vec![creature(A, A), creature(B, A), creature(B, B), creature(seat_c, B)],
        }).unwrap();
        let quantity = QueryQuantity {
            domain: QueryDomain::OpponentsWithFewerCreatures,
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        };
        let count = |state: &State| read_quantity(
            state, &catalog, &quantity, MatchContext { controller: A, source: None },
            ReadStage::StablePublic,
        ).unwrap();
        // A and B tie at two each. C owns a creature but controls none.
        assert_eq!(count(&state), Some(1));
        let phased = state.battlefield().find(|card| card.owner == seat_c).unwrap().reference();
        state.object_mut(phased).unwrap().phased_out = true;
        assert_eq!(count(&state), Some(2));
        state.player_mut(seat_c).unwrap().in_game = false;
        assert_eq!(count(&state), Some(1));
        let malformed = QueryQuantity { reduction: QueryReduction::MaximumNameCount, ..quantity };
        assert!(malformed.validate().is_err());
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

    #[test]
    fn filtered_deaths_use_departure_facts_and_replay_after_reentry() {
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::artifacts::instruction::Operation;
        use crate::game::artifacts::quantity::{AmountExpr, ObjectRead};
        let quantity = |metric| QueryQuantity {
            domain: QueryDomain::TurnHistory(metric),
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        };
        let mut spell = def(ENCHANTMENT_CARD, "Memories", vec![CardType::Sorcery], vec![],
            vec![], Some(ManaCost { generic: 1, colored: [0; 6] }), None, AbilityKind::Spell);
        spell.abilities[0].instructions = vec![Operation::DrawAmount {
            amount: AmountExpr::PublicQuery {
                quantity: quantity(TurnMetric::NontokenCreaturesDied), read: ObjectRead::Current,
            },
        }];
        let body = def(SMALL_CREATURE, "Test Bear", vec![CardType::Creature], vec!["bear"],
            vec![], Some(ManaCost { generic: 1, colored: [0; 6] }), Some((2, 2)), AbilityKind::Spell);
        let catalog = fixture_catalog_v6(vec![spell, body]).unwrap();
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "filtered-history".into(), seed: 42, first_player: A,
            config: GameConfig::default(),
            players: [A, B].map(|seat| FixturePlayer { label: format!("P{}", seat.0), life: 40 }).to_vec(),
            cards: vec![FixtureCard {
                definition: SMALL_CREATURE.into(), owner: A, controller: B,
                zone: Zone::Battlefield, tapped: false, commander: false,
            }],
        }).unwrap();
        let prior = state.battlefield().next().unwrap().reference();
        let run = |state: &mut State| {
            let death = events::ZoneProposal::for_object(state, prior, Zone::Graveyard, None).unwrap();
            let grave = events::move_zone(state, &catalog, death).unwrap().object;
            let reenter = events::ZoneProposal::for_object(state, grave, Zone::Battlefield, Some(A)).unwrap();
            events::move_zone(state, &catalog, reenter).unwrap();
            for seat in [A, A, B, B, B] {
                events::emit(state, EventKind::CardDrawn { seat, facts: None }).unwrap();
            }
            let read = |controller, metric| read_quantity_wide(
                state, &catalog, &quantity(metric), MatchContext { controller, source: None },
                ReadStage::StablePublic,
            ).unwrap();
            assert_eq!(read(A, TurnMetric::OpponentsWhoDrewAtLeastTwo), Some(1));
            assert_eq!(read(A, TurnMetric::OpponentsWhoHadTwoLandsEnter), Some(0));
            assert_eq!(read(A, TurnMetric::NontokenCreaturesDied), Some(1));
            assert_eq!(read(A, TurnMetric::NontokenCreaturesDiedIntoOwnGraveyard), Some(1));
            assert_eq!(read(B, TurnMetric::NontokenCreaturesDiedIntoOwnGraveyard), Some(0));
            assert_eq!(read(B, TurnMetric::CreaturesDied { scope: ZoneScope::Controller }), Some(1));
            assert_eq!(read(A, TurnMetric::PermanentsOfSubtypeDied { subtype: "bear".into() }), Some(1));
            assert_eq!(read(A, TurnMetric::PermanentsOfSubtypeDied { subtype: "elf".into() }), Some(0));
            assert_eq!(read(A, TurnMetric::ControlledSubtypeEntries { subtype: "bear".into() }), Some(1));
            assert_eq!(read(B, TurnMetric::ControlledSubtypeEntries { subtype: "bear".into() }), Some(0));
            assert_eq!(read(A, TurnMetric::ControlledSubtypeEntries { subtype: "elf".into() }), Some(0));
            assert_eq!(read(A, TurnMetric::ControlledNontokenCreaturesEntered), Some(1));
            assert_eq!(read(B, TurnMetric::ControlledNontokenCreaturesEntered), Some(0));
            serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap()
        };
        let mut replay = state.clone();
        assert_eq!(run(&mut state), run(&mut replay));

        // Start a fresh turn to ensure the previous death is no longer counted.
        let next = state.turn_sequence() + 1;
        state.scheduler.turn.number = next;
        events::emit(&mut state, EventKind::Scheduler(SchedulerEvent::TurnBegan {
            active: A, number: next,
        })).unwrap();
        let query = quantity(TurnMetric::NontokenCreaturesDied);
        let read = |state: &State| read_quantity_wide(
            state, &catalog, &query, MatchContext { controller: A, source: None }, ReadStage::StablePublic,
        );
        assert_eq!(read(&state).unwrap(), Some(0));
        // A missing before image must not borrow printed stats from a new incarnation.
        events::emit(&mut state, EventKind::ZoneChanged {
            from: Some(prior), origin: Zone::Battlefield, to: None,
            destination: Zone::Graveyard, entry: None, details: None,
        }).unwrap();
        assert!(read(&state).is_err());
    }

    #[test]
    fn hand_lead_and_placed_counter_are_controller_and_incarnation_specific() {
        use crate::game::artifacts::fixture_catalog_v6;
        let catalog = fixture_catalog_v6(vec![def(
            SMALL_CREATURE, "Test", vec![CardType::Creature], vec!["frog"], vec![],
            Some(ManaCost { generic: 1, colored: [0; 6] }), Some((2, 2)), AbilityKind::Spell,
        )]).unwrap();
        let make = |seat, zone| FixtureCard {
            definition: SMALL_CREATURE.into(), owner: seat, controller: seat,
            zone, tapped: false, commander: false,
        };
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id:"condition-replay".into(), seed: 19, first_player:A,
            config:GameConfig::default(),
            players:[A,B].map(|seat|FixturePlayer {label:format!("P{}",seat.0),life:40}).to_vec(),
            cards:vec![make(A, Zone::Hand), make(B, Zone::Hand), make(A, Zone::Battlefield)],
        }).unwrap();
        let source = state.battlefield().next().unwrap().reference();
        let holds = |state: &State, controller, source, condition| {
            public_condition_holds(state, &catalog, &condition, MatchContext {
                controller, source:Some(source)
            }, None).unwrap()
        };
        assert!(!holds(&state, A, source, PublicCondition::ControllerHasLargestHand));
        let hand = state.card(state.objects_in(B, Zone::Hand)[0]).unwrap().reference();
        let proposal = events::ZoneProposal::for_object(&state, hand, Zone::Battlefield, Some(B)).unwrap();
        events::move_zone(&mut state, &catalog, proposal).unwrap();
        assert!(holds(&state, A, source, PublicCondition::ControllerHasLargestHand));
        assert!(!holds(&state, B, source, PublicCondition::ControllerHasLargestHand));
        let subtype = PublicCondition::ControlledSubtypeEnteredThisTurn { subtype:"frog".into() };
        assert!(!holds(&state, A, source, subtype.clone()));
        assert!(holds(&state, B, source, subtype));
        for actor in [B, A] {
            let prepared = events::prepare_resolved_counters_with_actor(
                &state, vec![events::ResolvedCounterLeg {
                    object: source, counter: CounterKind::PlusOnePlusOne,
                    direction: events::CounterDirection::Place, amount: 1, cause: None,
                }], Some(actor),
            ).unwrap();
            events::commit_counters_with_catalog(&mut state, &catalog, prepared).unwrap();
            assert_eq!(holds(&state, A, source, PublicCondition::ControllerPutPlusOneOnSourceThisTurn), actor == A);
        }
        let next = ObjectRef { incarnation: source.incarnation + 1, ..source };
        assert!(!holds(&state, A, next, PublicCondition::ControllerPutPlusOneOnSourceThisTurn));
    }

    #[test]
    fn v6_zone_history_metrics_and_raid_attack_condition_evaluate_current_turn_events() {
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::combat::{
            AttackAssignment, AttackedPermanent, AttackedPermanentKind, CombatEvent,
        };
        use crate::game::events::ZoneDetails;
        use crate::game::layers::CharacteristicFacts;
        use crate::game::state::ObjectId;

        let catalog = fixture_catalog_v6(vec![
            def(
                DUAL_LAND,
                "Forest",
                vec![CardType::Land],
                vec!["forest"],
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
                game_id: "v6-turn-history-raid-test".into(),
                seed: 11,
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
                    make(SMALL_CREATURE, A, Zone::Graveyard),
                    make(DUAL_LAND, A, Zone::Battlefield),
                    make(ENCHANTMENT_CARD, B, Zone::Battlefield),
                ],
            },
        )
        .unwrap();
        let facts_for =
            |reference: ObjectRef, controller: SeatId, zone: Zone, types: Vec<CardType>| {
                CharacteristicFacts {
                    reference,
                    zone,
                    controller,
                    name: "Fixture".into(),
                    types,
                    subtypes: Vec::new(),
                    all_creature_types: false,
                    legendary: false,
                    basic: false,
                    snow: false,
                    world: false,
                    colors: Vec::new(),
                    mana_value: None,
                    power: None,
                    toughness: None,
                    keywords: Vec::new(),
                    protection: Vec::new(),
                    hexproof_from: Vec::new(),
                    hexproof_from_qualities: Vec::new(),
                    toxic_value: 0,
                    declaration_rules: Vec::new(),
                    band_qualities: Vec::new(),
                }
            };
        let before_details = |before: CharacteristicFacts| -> ZoneDetails {
            serde_json::from_value(serde_json::json!({
                "before": before,
                "token": false,
                "mana_value": null,
            }))
            .unwrap()
        };
        let obj = |id: u64, incarnation: u32| ObjectRef {
            id: ObjectId(id),
            incarnation,
        };
        let ctx_a = MatchContext {
            controller: A,
            source: None,
        };
        let ctx_b = MatchContext {
            controller: B,
            source: None,
        };

        // Turn 1 creature death must be ignored once turn 2 begins.
        events::emit(
            &mut state,
            EventKind::ZoneChanged {
                from: Some(obj(10, 0)),
                origin: Zone::Battlefield,
                to: Some(obj(10, 1)),
                destination: Zone::Graveyard,
                entry: None,
                details: Some(before_details(facts_for(
                    obj(10, 0),
                    A,
                    Zone::Battlefield,
                    vec![CardType::Creature],
                ))),
            },
        )
        .unwrap();
        state.scheduler.turn.number = 2;
        state.scheduler.turn.active = A;
        events::emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::TurnBegan {
                active: A,
                number: 2,
            }),
        )
        .unwrap();

        // A's creature dies (battlefield -> graveyard) with explicit before facts.
        events::emit(
            &mut state,
            EventKind::ZoneChanged {
                from: Some(obj(20, 0)),
                origin: Zone::Battlefield,
                to: Some(obj(20, 1)),
                destination: Zone::Graveyard,
                entry: None,
                details: Some(before_details(facts_for(
                    obj(20, 0),
                    A,
                    Zone::Battlefield,
                    vec![CardType::Creature],
                ))),
            },
        )
        .unwrap();

        // A's land leaves battlefield to hand (excluded when exclude_lands: true).
        events::emit(
            &mut state,
            EventKind::ZoneChanged {
                from: Some(obj(21, 0)),
                origin: Zone::Battlefield,
                to: None,
                destination: Zone::Hand,
                entry: None,
                details: Some(before_details(facts_for(
                    obj(21, 0),
                    A,
                    Zone::Battlefield,
                    vec![CardType::Land],
                ))),
            },
        )
        .unwrap();

        let placed = |state: &State| public_condition_holds(
            state, &catalog, &PublicCondition::ControllerPutPlusOneOnCreatureThisTurn, ctx_a, None,
        );
        for (actor, name, was_creature, expected) in [
            (B, "+1/+1", Some(true), Some(false)),
            (A, "charge", Some(true), Some(false)),
            (A, "+1/+1", Some(false), Some(false)),
            (A, "+1/+1", Some(true), Some(true)),
            (A, "+1/+1", None, None),
        ] {
            events::emit(&mut state, EventKind::CounterPlaced {
                subject: obj(20, 0), actor: Some(actor), amount: 1, counter: name.into(), was_creature,
                recipient_controller: None,
            }).unwrap();
            assert_eq!(placed(&state).ok(), expected);
        }

        // B's enchantment enters battlefield from hand (nonland, not a creature).
        let ench_ref = state
            .battlefield()
            .find(|card| card.definition == ENCHANTMENT_CARD)
            .unwrap()
            .reference();
        events::emit(
            &mut state,
            EventKind::ZoneChanged {
                from: None,
                origin: Zone::Hand,
                to: Some(ench_ref),
                destination: Zone::Battlefield,
                entry: Some(facts_for(
                    ench_ref,
                    B,
                    Zone::Battlefield,
                    vec![CardType::Enchantment],
                )),
                details: None,
            },
        )
        .unwrap();

        // A's land enters battlefield (no entry facts -> falls back to catalog definition).
        let land_ref = state
            .battlefield()
            .find(|card| card.definition == DUAL_LAND)
            .unwrap()
            .reference();
        events::emit(
            &mut state,
            EventKind::ZoneChanged {
                from: None,
                origin: Zone::Hand,
                to: Some(land_ref),
                destination: Zone::Battlefield,
                entry: None,
                details: None,
            },
        )
        .unwrap();

        // A's creature arrives in graveyard from library (not from battlefield).
        let gy_ref = state.card(state.objects_in(A, Zone::Graveyard)[0]).unwrap().reference();
        events::emit(
            &mut state,
            EventKind::ZoneChanged {
                from: None,
                origin: Zone::Library,
                to: Some(gy_ref),
                destination: Zone::Graveyard,
                entry: None,
                details: None,
            },
        )
        .unwrap();

        let read = |ctx: MatchContext, metric: TurnMetric| {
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
            read(
                ctx_a,
                TurnMetric::CreaturesDied {
                    scope: ZoneScope::Controller,
                },
            ),
            Some(1)
        );
        assert_eq!(
            read(
                ctx_a,
                TurnMetric::CreaturesDied {
                    scope: ZoneScope::Opponent,
                },
            ),
            Some(0)
        );
        assert_eq!(
            read(
                ctx_a,
                TurnMetric::CreaturesDied {
                    scope: ZoneScope::AllPlayers,
                },
            ),
            Some(1)
        );
        assert_eq!(
            read(
                ctx_a,
                TurnMetric::PermanentsLeft {
                    scope: ZoneScope::Controller,
                    exclude_lands: false,
                },
            ),
            Some(2)
        );
        assert_eq!(
            read(
                ctx_a,
                TurnMetric::PermanentsLeft {
                    scope: ZoneScope::Controller,
                    exclude_lands: true,
                },
            ),
            Some(1)
        );
        assert_eq!(
            read(
                ctx_a,
                TurnMetric::PermanentsEntered {
                    scope: ZoneScope::Controller,
                    card_type: None,
                    exclude_lands: true,
                },
            ),
            Some(0)
        );
        assert_eq!(
            read(
                ctx_a,
                TurnMetric::PermanentsEntered {
                    scope: ZoneScope::Controller,
                    card_type: Some(CardType::Land),
                    exclude_lands: false,
                },
            ),
            Some(1)
        );
        assert_eq!(
            read(
                ctx_b,
                TurnMetric::PermanentsEntered {
                    scope: ZoneScope::Controller,
                    card_type: None,
                    exclude_lands: true,
                },
            ),
            Some(1)
        );
        assert_eq!(
            read(
                ctx_a,
                TurnMetric::PermanentsEntered {
                    scope: ZoneScope::AllPlayers,
                    card_type: Some(CardType::Enchantment),
                    exclude_lands: true,
                },
            ),
            Some(1)
        );
        assert_eq!(
            read(
                ctx_a,
                TurnMetric::CardsArrivedGraveyard {
                    scope: ZoneScope::Controller,
                    from_battlefield_only: false,
                    exclude_battlefield_origin: false,
                    types_all: Vec::new(),
                    types_any: Vec::new(),
                },
            ),
            Some(2)
        );
        assert_eq!(
            read(
                ctx_a,
                TurnMetric::CardsArrivedGraveyard {
                    scope: ZoneScope::Controller,
                    from_battlefield_only: true,
                    exclude_battlefield_origin: false,
                    types_all: Vec::new(),
                    types_any: Vec::new(),
                },
            ),
            Some(1)
        );

        assert_eq!(read(ctx_a, TurnMetric::PermanentsEntered {
            scope: ZoneScope::Controller, card_type: Some(CardType::Land), exclude_lands: false,
        }), Some(1));
        assert_eq!(read(ctx_b, TurnMetric::PermanentsEntered {
            scope: ZoneScope::Controller, card_type: Some(CardType::Land), exclude_lands: false,
        }), Some(0));

        assert!(!public_condition_holds(&state, &catalog,
            &PublicCondition::ControllerCompletedDungeon, ctx_a, None).unwrap());
        assert!(public_condition_holds(&state, &catalog,
            &PublicCondition::AnyLibraryCountAtMost { maximum: 20 }, ctx_a, None).unwrap());
        assert!(!public_condition_holds(&state, &catalog,
            &PublicCondition::AnyGraveyardCountAtLeast { minimum: 20 }, ctx_a, None).unwrap());
        let mut combats = state.clone();
        for (id, expected) in [(30, false), (30, false), (31, true)] {
            events::emit(&mut combats, EventKind::Combat(CombatEvent::AttackersDeclared {
                player: A, attackers: vec![AttackAssignment {
                    attacker: obj(id, 0), defender: B, permanent: None,
                }], declaration: None,
            })).unwrap();
            assert_eq!(public_condition_holds(&combats, &catalog,
                &PublicCondition::ControllerAttackedWithTwoDistinctCreatures, ctx_a, None).unwrap(), expected);
            assert!(!public_condition_holds(&combats, &catalog,
                &PublicCondition::ControllerAttackedWithTwoDistinctCreatures, ctx_b, None).unwrap());
        }

        // Raid: false before attackers declared, true even when attacking a planeswalker.
        assert!(
            !public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::ControllerAttackedThisTurn,
                ctx_a,
                None,
            )
            .unwrap()
        );
        events::emit(
            &mut state,
            EventKind::Combat(CombatEvent::AttackersDeclared {
                player: A,
                attackers: vec![AttackAssignment {
                    attacker: obj(30, 0),
                    defender: B,
                    permanent: Some(AttackedPermanent {
                        object: obj(31, 0),
                        kind: AttackedPermanentKind::Planeswalker,
                    }),
                }],
                declaration: None,
            }),
        )
        .unwrap();
        assert!(
            public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::ControllerAttackedThisTurn,
                ctx_a,
                None,
            )
            .unwrap()
        );
        assert!(
            !public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::ControllerAttackedThisTurn,
                ctx_b,
                None,
            )
            .unwrap()
        );
    }

    #[test]
    fn wave4_speed_opponents_party_sum_mv_max_speed_and_creature_spells_cast() {
        use crate::game::artifacts::{Keyword, fixture_catalog_v6};
        use crate::game::layers::CharacteristicFacts;
        use crate::game::state::ObjectId;

        const C: SeatId = SeatId(2);
        const CLERIC_ROGUE: &str = "31000000-0000-0000-0000-000000000001";
        const CLERIC: &str = "31000000-0000-0000-0000-000000000002";
        const WARRIOR: &str = "31000000-0000-0000-0000-000000000003";
        const WIZARD: &str = "31000000-0000-0000-0000-000000000004";
        const CHANGELING: &str = "31000000-0000-0000-0000-000000000005";
        const KINDRED_ENCHANT: &str = "31000000-0000-0000-0000-000000000006";

        let mut changeling_def = def(
            CHANGELING,
            "Chameleon",
            vec![CardType::Creature],
            vec![],
            vec![ManaColor::Blue],
            Some(ManaCost {
                generic: 2,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            Some((2, 2)),
            AbilityKind::Spell,
        );
        changeling_def.keywords = vec![Keyword::Changeling];

        let mut kindred_def = def(
            KINDRED_ENCHANT,
            "Tribal Enchantment",
            vec![CardType::Enchantment],
            vec!["wizard"],
            vec![ManaColor::White],
            Some(ManaCost {
                generic: 1,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            None,
            AbilityKind::Spell,
        );
        kindred_def.keywords = vec![Keyword::Changeling];

        let catalog = fixture_catalog_v6(vec![
            def(
                CLERIC_ROGUE,
                "Shadow Priest",
                vec![CardType::Creature],
                vec!["cleric", "rogue"],
                vec![ManaColor::Black],
                Some(ManaCost {
                    generic: 1,
                    colored: [0, 0, 1, 0, 0, 0],
                }),
                Some((1, 1)),
                AbilityKind::Spell,
            ),
            def(
                CLERIC,
                "Village Cleric",
                vec![CardType::Creature],
                vec!["cleric"],
                vec![ManaColor::White],
                Some(ManaCost {
                    generic: 0,
                    colored: [1, 0, 0, 0, 0, 0],
                }),
                Some((1, 2)),
                AbilityKind::Spell,
            ),
            def(
                WARRIOR,
                "Blade Runner",
                vec![CardType::Creature],
                vec!["warrior"],
                vec![ManaColor::Red],
                Some(ManaCost {
                    generic: 2,
                    colored: [0, 0, 0, 1, 0, 0],
                }),
                Some((3, 2)),
                AbilityKind::Spell,
            ),
            def(
                WIZARD,
                "Arcane Sage",
                vec![CardType::Creature],
                vec!["wizard"],
                vec![ManaColor::Blue],
                Some(ManaCost {
                    generic: 3,
                    colored: [0, 1, 0, 0, 0, 0],
                }),
                Some((2, 3)),
                AbilityKind::Spell,
            ),
            changeling_def,
            kindred_def,
        ])
        .unwrap();

        let make_state = |cards: Vec<FixtureCard>| {
            State::from_fixture(
                &catalog,
                Fixture {
                    game_id: "fixture-wave4-qty".into(),
                    seed: 42,
                    first_player: A,
                    config: GameConfig::default(),
                    players: vec![
                        FixturePlayer {
                            label: "Alice".into(),
                            life: 40,
                        },
                        FixturePlayer {
                            label: "Bob".into(),
                            life: 40,
                        },
                        FixturePlayer {
                            label: "Carol".into(),
                            life: 40,
                        },
                    ],
                    cards,
                },
            )
            .unwrap()
        };
        let bf_card = |id: &str, owner: SeatId| FixtureCard {
            definition: id.into(),
            owner,
            controller: owner,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let ctx_a = MatchContext {
            controller: A,
            source: None,
        };
        let ctx_b = MatchContext {
            controller: B,
            source: None,
        };
        let read_scalar = |state: &State, ctx: MatchContext, domain: QueryDomain| {
            read_quantity(
                state,
                &catalog,
                &QueryQuantity {
                    domain,
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                ctx,
                ReadStage::StablePublic,
            )
        };

        // ControllerSpeed + ControllerMaxSpeed (CR 702.179) + OpponentCount.
        let mut state = make_state(vec![bf_card(CLERIC_ROGUE, A)]);
        assert_eq!(
            read_scalar(&state, ctx_a, QueryDomain::ControllerSpeed).unwrap(),
            Some(0)
        );
        assert!(
            !public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::ControllerMaxSpeed,
                ctx_a,
                None,
            )
            .unwrap()
        );
        state.player_mut(A).unwrap().speed = Some(3);
        assert_eq!(
            read_scalar(&state, ctx_a, QueryDomain::ControllerSpeed).unwrap(),
            Some(3)
        );
        assert!(
            !public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::ControllerMaxSpeed,
                ctx_a,
                None,
            )
            .unwrap()
        );
        state.player_mut(A).unwrap().speed = Some(4);
        assert_eq!(
            read_scalar(&state, ctx_a, QueryDomain::ControllerSpeed).unwrap(),
            Some(4)
        );
        assert!(
            public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::ControllerMaxSpeed,
                ctx_a,
                None,
            )
            .unwrap()
        );
        assert_eq!(
            read_scalar(&state, ctx_a, QueryDomain::OpponentCount).unwrap(),
            Some(2)
        );
        state.player_mut(C).unwrap().in_game = false;
        assert_eq!(
            read_scalar(&state, ctx_a, QueryDomain::OpponentCount).unwrap(),
            Some(1)
        );
        state.player_mut(B).unwrap().poison = 3;
        state.player_mut(A).unwrap().life = 13;
        assert_eq!(
            read_scalar(&state, ctx_a, QueryDomain::OpponentPoisonCounters).unwrap(),
            Some(3)
        );
        assert_eq!(
            read_scalar(&state, ctx_a, QueryDomain::ControllerLifeTotal).unwrap(),
            Some(13)
        );
        let half = state.config().starting_life / 2;
        assert_eq!(
            read_scalar(&state, ctx_a, QueryDomain::PlayersAtOrBelowHalfStartingLife).unwrap(),
            Some(i32::from(13 <= half))
        );
        state.player_mut(B).unwrap().life = half;
        assert_eq!(
            read_scalar(&state, ctx_a, QueryDomain::PlayersAtOrBelowHalfStartingLife).unwrap(),
            Some(1 + i32::from(13 <= half))
        );
        assert_eq!(
            read_scalar(&state, ctx_a, QueryDomain::ControllerCommanderCastCount).unwrap(),
            Some(0)
        );
        state.player_mut(A).unwrap().in_game = false;
        assert_eq!(
            read_scalar(&state, ctx_a, QueryDomain::ControllerSpeed).unwrap(),
            None
        );
        assert_eq!(
            read_scalar(&state, ctx_a, QueryDomain::OpponentPoisonCounters).unwrap(),
            None
        );
        assert_eq!(
            read_scalar(&state, ctx_a, QueryDomain::ControllerLifeTotal).unwrap(),
            None
        );
        assert_eq!(
            read_scalar(&state, ctx_a, QueryDomain::ControllerCommanderCastCount).unwrap(),
            None
        );
        assert_eq!(
            read_scalar(&state, ctx_a, QueryDomain::OpponentCount).unwrap(),
            None
        );
        assert!(
            !public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::ControllerMaxSpeed,
                ctx_a,
                None,
            )
            .unwrap()
        );

        // PartySize exact bipartite matching (CR 700.8b).
        let empty = make_state(vec![bf_card(KINDRED_ENCHANT, A)]);
        assert_eq!(
            read_scalar(&empty, ctx_a, QueryDomain::PartySize).unwrap(),
            Some(0)
        );
        let one_dual = make_state(vec![bf_card(CLERIC_ROGUE, A)]);
        assert_eq!(
            read_scalar(&one_dual, ctx_a, QueryDomain::PartySize).unwrap(),
            Some(1)
        );
        let dual_plus_cleric = make_state(vec![bf_card(CLERIC_ROGUE, A), bf_card(CLERIC, A)]);
        assert_eq!(
            read_scalar(&dual_plus_cleric, ctx_a, QueryDomain::PartySize).unwrap(),
            Some(2)
        );
        let changeling_party = make_state(vec![
            bf_card(CLERIC_ROGUE, A),
            bf_card(CLERIC, A),
            bf_card(CHANGELING, A),
        ]);
        assert_eq!(
            read_scalar(&changeling_party, ctx_a, QueryDomain::PartySize).unwrap(),
            Some(3)
        );
        let mut full_party = make_state(vec![
            bf_card(CLERIC_ROGUE, A),
            bf_card(CLERIC, A),
            bf_card(WARRIOR, A),
            bf_card(WIZARD, A),
            bf_card(KINDRED_ENCHANT, A),
        ]);
        assert_eq!(
            read_scalar(&full_party, ctx_a, QueryDomain::PartySize).unwrap(),
            Some(4)
        );
        let wizard_ref = full_party
            .battlefield()
            .find(|card| card.definition == WIZARD)
            .unwrap()
            .reference();
        full_party.object_mut(wizard_ref).unwrap().phased_out = true;
        assert_eq!(
            read_scalar(&full_party, ctx_a, QueryDomain::PartySize).unwrap(),
            Some(3)
        );

        // SumManaValue across battlefield creatures (2 + 1 + 3 + 4 = 10; phased-out Wizard excluded => 6).
        let sum_mv_qty = QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::SumManaValue,
        };
        assert_eq!(
            read_quantity(&full_party, &catalog, &sum_mv_qty, ctx_a, ReadStage::StablePublic)
                .unwrap(),
            Some(6)
        );
        assert_eq!(
            read_quantity(&empty, &catalog, &sum_mv_qty, ctx_a, ReadStage::StablePublic).unwrap(),
            Some(0)
        );

        // CreatureSpellsCast: counts facts=Some(Creature) AND facts=None catalog fallback.
        let mut cast_state = make_state(vec![bf_card(CLERIC, A), bf_card(KINDRED_ENCHANT, A)]);
        let creature_ref = cast_state
            .battlefield()
            .find(|card| card.definition == CLERIC)
            .unwrap()
            .reference();
        let enchant_ref = cast_state
            .battlefield()
            .find(|card| card.definition == KINDRED_ENCHANT)
            .unwrap()
            .reference();
        cast_state.scheduler.turn.number = 1;
        cast_state.scheduler.turn.active = A;
        events::emit(
            &mut cast_state,
            EventKind::Scheduler(SchedulerEvent::TurnBegan {
                active: A,
                number: 1,
            }),
        )
        .unwrap();
        let emit_spell = |state: &mut State,
                          seat: SeatId,
                          source: ObjectRef,
                          facts: Option<CharacteristicFacts>| {
            events::emit(
                state,
                EventKind::SpellCast {
                    seat,
                    source,
                    origin: Zone::Hand,
                    ability: "spell:test".into(),
                    targets: vec![],
                    spent: [0; 6],
                    spent_sources: vec![],
                    kicker_paid: false,
                    warped: false,
                    evoked: false,
                    offering: None,
                    announced_x: None,
                    addons: vec![],
                    default_destination: None,
                    facts,
                },
            )
            .unwrap();
        };
        let creature_facts = CharacteristicFacts {
            reference: ObjectRef {
                id: ObjectId(99),
                incarnation: 0,
            },
            zone: Zone::Stack,
            controller: B,
            name: "Cast Creature".into(),
            types: vec![CardType::Creature],
            subtypes: Vec::new(),
            all_creature_types: false,
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            colors: Vec::new(),
            mana_value: Some(2),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            protection: Vec::new(),
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            toxic_value: 0,
            declaration_rules: Vec::new(),
            band_qualities: Vec::new(),
        };
        emit_spell(&mut cast_state, A, creature_ref, None);
        emit_spell(&mut cast_state, A, enchant_ref, None);
        emit_spell(
            &mut cast_state,
            B,
            ObjectRef {
                id: ObjectId(99),
                incarnation: 0,
            },
            Some(creature_facts),
        );
        assert_eq!(
            read_scalar(
                &cast_state,
                ctx_a,
                QueryDomain::TurnHistory(TurnMetric::CreatureSpellsCast {
                    scope: ZoneScope::Controller,
                }),
            )
            .unwrap(),
            Some(1)
        );
        assert_eq!(
            read_scalar(
                &cast_state,
                ctx_b,
                QueryDomain::TurnHistory(TurnMetric::CreatureSpellsCast {
                    scope: ZoneScope::Controller,
                }),
            )
            .unwrap(),
            Some(1)
        );
        assert_eq!(
            read_scalar(
                &cast_state,
                ctx_a,
                QueryDomain::TurnHistory(TurnMetric::CreatureSpellsCast {
                    scope: ZoneScope::AllPlayers,
                }),
            )
            .unwrap(),
            Some(2)
        );

        // Missing object with facts: None fails closed.
        emit_spell(
            &mut cast_state,
            A,
            ObjectRef {
                id: ObjectId(7777),
                incarnation: 0,
            },
            None,
        );
        assert!(
            read_scalar(
                &cast_state,
                ctx_a,
                QueryDomain::TurnHistory(TurnMetric::CreatureSpellsCast {
                    scope: ZoneScope::Controller,
                }),
            )
            .is_err()
        );

        // Unbound ZoneScope::{TargetPlayer, EachPlayer} fail closed with UnsupportedCapability.
        for scope in [ZoneScope::TargetPlayer, ZoneScope::EachPlayer] {
            let err = read_quantity(
                &empty,
                &catalog,
                &QueryQuantity {
                    domain: QueryDomain::BasicLandTypes { scope },
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::Count,
                },
                ctx_a,
                ReadStage::StablePublic,
            )
            .unwrap_err();
            assert_eq!(err.code, ErrorCode::UnsupportedCapability);

            let err = read_quantity(
                &empty,
                &catalog,
                &QueryQuantity {
                    domain: QueryDomain::Graveyard { scope },
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::Count,
                },
                ctx_a,
                ReadStage::StablePublic,
            )
            .unwrap_err();
            assert_eq!(err.code, ErrorCode::UnsupportedCapability);

            let err = read_scalar(
                &empty,
                ctx_a,
                QueryDomain::TurnHistory(TurnMetric::CreatureSpellsCast { scope }),
            )
            .unwrap_err();
            assert_eq!(err.code, ErrorCode::UnsupportedCapability);
        }
    }

    #[test]
    fn wave5a_public_conditions_and_turn_metrics_evaluate_live_state() {
        const BIG_G: &str = "30000000-0000-0000-0000-000000000501";
        const MID_UG: &str = "30000000-0000-0000-0000-000000000502";
        const SMALL_U: &str = "30000000-0000-0000-0000-000000000503";
        const WALL_W: &str = "30000000-0000-0000-0000-000000000504";

        let catalog = fixture_catalog(vec![
            def(
                BIG_G,
                "Baloth",
                vec![CardType::Creature],
                vec!["beast"],
                vec![ManaColor::Green],
                Some(ManaCost {
                    generic: 2,
                    colored: [0, 0, 0, 0, 2, 0],
                }),
                Some((4, 4)),
                AbilityKind::Spell,
            ),
            def(
                MID_UG,
                "Coiling",
                vec![CardType::Creature],
                vec!["snake"],
                vec![ManaColor::Blue, ManaColor::Green],
                Some(ManaCost {
                    generic: 0,
                    colored: [0, 1, 0, 0, 1, 0],
                }),
                Some((2, 3)),
                AbilityKind::Spell,
            ),
            def(
                SMALL_U,
                "Merfolk",
                vec![CardType::Creature],
                vec!["merfolk"],
                vec![ManaColor::Blue],
                Some(ManaCost {
                    generic: 1,
                    colored: [0, 1, 0, 0, 0, 0],
                }),
                Some((2, 1)),
                AbilityKind::Spell,
            ),
            def(
                WALL_W,
                "Wall",
                vec![CardType::Creature],
                vec!["wall"],
                vec![ManaColor::White],
                Some(ManaCost {
                    generic: 1,
                    colored: [1, 0, 0, 0, 0, 0],
                }),
                Some((0, 5)),
                AbilityKind::Spell,
            ),
        ])
        .unwrap();

        let make_card = |id: &str, owner: SeatId| FixtureCard {
            definition: id.into(),
            owner,
            controller: owner,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let make_state = |life_a: i32, life_b: i32, cards: Vec<FixtureCard>| {
            State::from_fixture(
                &catalog,
                Fixture {
                    game_id: "wave5a-quantities-test".into(),
                    seed: 17,
                    first_player: A,
                    config: GameConfig::default(),
                    players: vec![
                        FixturePlayer {
                            label: "A".into(),
                            life: life_a,
                        },
                        FixturePlayer {
                            label: "B".into(),
                            life: life_b,
                        },
                    ],
                    cards,
                },
            )
            .unwrap()
        };
        let read_metric = |state: &State, controller: SeatId, metric: TurnMetric| {
            read_quantity(
                state,
                &catalog,
                &QueryQuantity {
                    domain: QueryDomain::TurnHistory(metric),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                MatchContext {
                    controller,
                    source: None,
                },
                ReadStage::StablePublic,
            )
        };

        let mut state = make_state(
            25,
            20,
            vec![
                make_card(BIG_G, A),
                make_card(MID_UG, A),
                make_card(SMALL_U, A),
                make_card(WALL_W, B),
            ],
        );
        let big_ref = state
            .battlefield()
            .find(|card| card.definition == BIG_G)
            .unwrap()
            .reference();
        let small_ref = state
            .battlefield()
            .find(|card| card.definition == SMALL_U)
            .unwrap()
            .reference();
        let ctx_a = MatchContext {
            controller: A,
            source: Some(big_ref),
        };
        let ctx_b = MatchContext {
            controller: B,
            source: None,
        };

        // ControllerCreatureNumericExists (including exclude_source and at_most).
        assert!(
            public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::ControllerCreatureNumericExists {
                    characteristic: EffectiveStat::Power,
                    comparison: NumericComparison::AtLeast,
                    value: 4,
                    exclude_source: false,
                },
                ctx_a,
                None,
            )
            .unwrap()
        );
        assert!(
            !public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::ControllerCreatureNumericExists {
                    characteristic: EffectiveStat::Power,
                    comparison: NumericComparison::AtLeast,
                    value: 4,
                    exclude_source: true,
                },
                ctx_a,
                None,
            )
            .unwrap()
        );
        assert!(
            public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::ControllerCreatureNumericExists {
                    characteristic: EffectiveStat::Power,
                    comparison: NumericComparison::AtMost,
                    value: 0,
                    exclude_source: false,
                },
                ctx_b,
                None,
            )
            .unwrap()
        );
        assert!(
            public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::ControllerCreatureNumericExists {
                    characteristic: EffectiveStat::Power,
                    comparison: NumericComparison::AtLeast,
                    value: 4,
                    exclude_source: true,
                },
                MatchContext {
                    controller: A,
                    source: None,
                },
                None,
            )
            .is_err()
        );

        // PublicPowerAggregateAtLeast: A has powers [4, 2, 2] -> sum 8, distinct 2.
        assert!(
            public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::PublicPowerAggregateAtLeast {
                    characteristic: EffectiveStat::Power,
                    reduction: PowerAggregateReduction::Sum,
                    minimum: 8,
                },
                ctx_a,
                None,
            )
            .unwrap()
        );
        assert!(
            !public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::PublicPowerAggregateAtLeast {
                    characteristic: EffectiveStat::Power,
                    reduction: PowerAggregateReduction::Sum,
                    minimum: 9,
                },
                ctx_a,
                None,
            )
            .unwrap()
        );
        assert!(
            public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::PublicPowerAggregateAtLeast {
                    characteristic: EffectiveStat::Power,
                    reduction: PowerAggregateReduction::DistinctCount,
                    minimum: 2,
                },
                ctx_a,
                None,
            )
            .unwrap()
        );
        assert!(
            !public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::PublicPowerAggregateAtLeast {
                    characteristic: EffectiveStat::Power,
                    reduction: PowerAggregateReduction::DistinctCount,
                    minimum: 3,
                },
                ctx_a,
                None,
            )
            .unwrap()
        );

        // SourceAttackedThisTurn matches exact ObjectRef incarnation.
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = A;
        events::emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::TurnBegan {
                active: A,
                number: 1,
            }),
        )
        .unwrap();
        assert!(
            !public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::SourceAttackedThisTurn,
                ctx_a,
                None,
            )
            .unwrap()
        );
        events::emit(
            &mut state,
            EventKind::Combat(CombatEvent::AttackersDeclared {
                player: A,
                attackers: vec![crate::game::combat::AttackAssignment {
                    attacker: big_ref,
                    defender: B,
                    permanent: None,
                }],
                declaration: None,
            }),
        )
        .unwrap();
        assert_eq!(players_attacked_by_source(&state, big_ref).unwrap(), std::collections::BTreeSet::from([B]));
        let mut returned = big_ref;
        returned.incarnation += 1;
        assert!(players_attacked_by_source(&state, returned).unwrap().is_empty());
        assert!(
            public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::SourceAttackedThisTurn,
                ctx_a,
                None,
            )
            .unwrap()
        );
        assert!(
            !public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::SourceAttackedThisTurn,
                MatchContext {
                    controller: A,
                    source: Some(small_ref),
                },
                None,
            )
            .unwrap()
        );
        assert!(
            !public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::SourceAttackedThisTurn,
                MatchContext {
                    controller: A,
                    source: Some(ObjectRef {
                        id: big_ref.id,
                        incarnation: big_ref.incarnation + 1,
                    }),
                },
                None,
            )
            .unwrap()
        );

        // PermanentColorIsMostCommon: G=2, U=2, W=1 (G and U tied for most common).
        for (color, expected) in [
            (ManaColor::Green, true),
            (ManaColor::Blue, true),
            (ManaColor::White, false),
            (ManaColor::Black, false),
        ] {
            assert_eq!(
                public_condition_holds(
                    &state,
                    &catalog,
                    &PublicCondition::PermanentColorIsMostCommon { color },
                    ctx_a,
                    None,
                )
                .unwrap(),
                expected
            );
        }
        assert_eq!(
            public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::PermanentColorIsMostCommon {
                    color: ManaColor::Colorless,
                },
                ctx_a,
                None,
            )
            .unwrap_err()
            .code,
            ErrorCode::UnsupportedCapability
        );
        let empty = make_state(20, 20, Vec::new());
        assert!(
            !public_condition_holds(
                &empty,
                &catalog,
                &PublicCondition::PermanentColorIsMostCommon {
                    color: ManaColor::Green,
                },
                ctx_b,
                None,
            )
            .unwrap()
        );

        // ControllerMoreLifeThanOpponent: strict inequality.
        assert!(
            public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::ControllerMoreLifeThanOpponent,
                ctx_a,
                None,
            )
            .unwrap()
        );
        assert!(
            !public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::ControllerMoreLifeThanOpponent,
                ctx_b,
                None,
            )
            .unwrap()
        );
        assert!(
            !public_condition_holds(
                &empty,
                &catalog,
                &PublicCondition::ControllerMoreLifeThanOpponent,
                ctx_b,
                None,
            )
            .unwrap()
        );

        // TurnMetric::ControlsGreatestPowerCreature (empty, strict lead, tie, phased out).
        assert_eq!(
            read_metric(&empty, A, TurnMetric::ControlsGreatestPowerCreature).unwrap(),
            Some(0)
        );
        assert_eq!(
            read_metric(&state, A, TurnMetric::ControlsGreatestPowerCreature).unwrap(),
            Some(1)
        );
        assert_eq!(
            read_metric(&state, B, TurnMetric::ControlsGreatestPowerCreature).unwrap(),
            Some(0)
        );
        let tied = make_state(20, 20, vec![make_card(BIG_G, A), make_card(BIG_G, B)]);
        assert_eq!(
            read_metric(&tied, A, TurnMetric::ControlsGreatestPowerCreature).unwrap(),
            Some(1)
        );
        assert_eq!(
            read_metric(&tied, B, TurnMetric::ControlsGreatestPowerCreature).unwrap(),
            Some(1)
        );
        let losing = make_state(20, 20, vec![make_card(SMALL_U, A), make_card(BIG_G, B)]);
        assert_eq!(
            read_metric(&losing, A, TurnMetric::ControlsGreatestPowerCreature).unwrap(),
            Some(0)
        );
        assert_eq!(
            read_metric(&losing, B, TurnMetric::ControlsGreatestPowerCreature).unwrap(),
            Some(1)
        );
        state.object_mut(big_ref).unwrap().phased_out = true;
        // Phasing out big_ref (4/4 G) drops A's max power to 2 (still >= B's 0)
        // and leaves Blue strictly most common (U=2, G=1, W=1).
        assert!(
            !public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::ControllerCreatureNumericExists {
                    characteristic: EffectiveStat::Power,
                    comparison: NumericComparison::AtLeast,
                    value: 4,
                    exclude_source: false,
                },
                ctx_a,
                None,
            )
            .unwrap()
        );
        assert!(
            public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::PermanentColorIsMostCommon {
                    color: ManaColor::Blue,
                },
                ctx_a,
                None,
            )
            .unwrap()
        );
        assert!(
            !public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::PermanentColorIsMostCommon {
                    color: ManaColor::Green,
                },
                ctx_a,
                None,
            )
            .unwrap()
        );
        assert_eq!(
            read_metric(&state, A, TurnMetric::ControlsGreatestPowerCreature).unwrap(),
            Some(1)
        );

        // Check an empty crime ledger and cumulative controller dungeon history.
        assert_eq!(
            read_metric(
                &state,
                A,
                TurnMetric::CommittedCrime {
                    scope: ZoneScope::Controller,
                },
            )
            .unwrap(),
            Some(0)
        );
        let completed = TurnMetric::CompletedDungeon { scope: ZoneScope::Controller };
        assert_eq!(read_metric(&state, A, completed.clone()).unwrap(), Some(0));
        let mut after = state.clone();
        let mut history = after.take_dungeon_state();
        history.journey_mut(A).completed = 2;
        after.set_dungeon_state(history);
        assert_eq!(read_metric(&after, A, completed.clone()).unwrap(), Some(1));
        assert_eq!(read_metric(&after, B, completed.clone()).unwrap(), Some(0));
        after.scheduler.turn.number += 1;
        assert_eq!(read_metric(&after, A, completed).unwrap(), Some(1));
        for metric in [
            TurnMetric::CommittedCrime {
                scope: ZoneScope::TargetPlayer,
            },
            TurnMetric::CompletedDungeon {
                scope: ZoneScope::EachPlayer,
            },
        ] {
            let err = read_metric(&state, A, metric).unwrap_err();
            assert_eq!(err.code, ErrorCode::UnsupportedCapability);
        }
    }

    #[test]
    fn w8_perm_enter_self_public_conditions_evaluate_accurately() {
        use crate::game::artifacts::{Keyword, fixture_catalog_v6};

        const FAERIE: &str = "32000000-0000-0000-0000-000000000001";
        const ELF_ONE: &str = "32000000-0000-0000-0000-000000000002";
        const BEAR: &str = "32000000-0000-0000-0000-000000000003";
        const GIANT: &str = "32000000-0000-0000-0000-000000000004";
        const CHANGELING: &str = "32000000-0000-0000-0000-000000000005";
        const AURA: &str = "32000000-0000-0000-0000-000000000006";

        let mut changeling_def = def(
            CHANGELING,
            "Kinseeker",
            vec![CardType::Creature],
            vec![],
            vec![ManaColor::Blue],
            Some(ManaCost {
                generic: 3,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            Some((3, 3)),
            AbilityKind::Spell,
        );
        changeling_def.keywords = vec![Keyword::Changeling];

        let mut aura_def = def(
            AURA,
            "Historian's Wisdom",
            vec![CardType::Enchantment],
            vec!["aura"],
            vec![ManaColor::Green],
            Some(ManaCost {
                generic: 2,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            None,
            AbilityKind::Spell,
        );
        let enchant = crate::game::artifacts::attachment::AuraEnchant {
            ability: format!("{AURA}:static:front:n1"),
            predicate: Some(crate::game::artifacts::attachment::creature_predicate(
                crate::game::artifacts::ControllerRelation::Any,
                true,
            )),
            player: None,
        };
        aura_def.abilities[0].targets = vec![enchant.target_requirement()];
        aura_def.aura_enchant = Some(enchant);

        let catalog = fixture_catalog_v6(vec![
            def(
                FAERIE,
                "Faerie Miscreant",
                vec![CardType::Creature],
                vec!["faerie", "rogue"],
                vec![ManaColor::Blue],
                Some(ManaCost {
                    generic: 0,
                    colored: [0, 1, 0, 0, 0, 0],
                }),
                Some((1, 1)),
                AbilityKind::Spell,
            ),
            def(
                ELF_ONE,
                "Elf Scout",
                vec![CardType::Creature],
                vec!["elf", "scout"],
                vec![ManaColor::Green],
                Some(ManaCost {
                    generic: 0,
                    colored: [0, 0, 0, 0, 1, 0],
                }),
                Some((1, 1)),
                AbilityKind::Spell,
            ),
            def(
                BEAR,
                "Grizzly",
                vec![CardType::Creature],
                vec!["bear"],
                vec![ManaColor::Green],
                Some(ManaCost {
                    generic: 1,
                    colored: [0, 0, 0, 0, 1, 0],
                }),
                Some((2, 2)),
                AbilityKind::Spell,
            ),
            def(
                GIANT,
                "Hill Giant",
                vec![CardType::Creature],
                vec!["giant"],
                vec![ManaColor::Red],
                Some(ManaCost {
                    generic: 3,
                    colored: [0, 0, 0, 1, 0, 0],
                }),
                Some((3, 3)),
                AbilityKind::Spell,
            ),
            changeling_def,
            aura_def,
        ])
        .unwrap();

        let make = |id: &str, owner: SeatId| FixtureCard {
            definition: id.into(),
            owner,
            controller: owner,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w8-perm-enter-self-public-conds".into(),
                seed: 7,
                first_player: A,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 15,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 20,
                    },
                ],
                cards: vec![
                    make(FAERIE, A),
                    make(ELF_ONE, A),
                    make(ELF_ONE, A),
                    make(CHANGELING, A),
                    make(BEAR, A),
                    make(AURA, A),
                    make(GIANT, B),
                ],
            },
        )
        .unwrap();

        let faerie_ref = state
            .battlefield()
            .find(|c| c.definition == FAERIE)
            .unwrap()
            .reference();
        let aura_ref = state
            .battlefield()
            .find(|c| c.definition == AURA)
            .unwrap()
            .reference();
        let bear_ref = state
            .battlefield()
            .find(|c| c.definition == BEAR)
            .unwrap()
            .reference();
        let giant_ref = state
            .battlefield()
            .find(|c| c.definition == GIANT)
            .unwrap()
            .reference();
        let ctx_a = MatchContext {
            controller: A,
            source: Some(faerie_ref),
        };
        let ctx_b = MatchContext {
            controller: B,
            source: Some(giant_ref),
        };

        // Compare with the configured starting total, including the inclusive boundary.
        let starting = state.config().starting_life;
        for (life, expected) in [(starting / 2, true), (starting / 2 + 1, false)] {
            state.player_mut(B).unwrap().life = life;
            assert_eq!(public_condition_holds(
                &state, &catalog, &PublicCondition::ControllerAtOrBelowHalfStartingLife, ctx_b, None,
            ).unwrap(), expected);
        }

        // ControllerBelowStartingLife (default starting_life is 40).
        assert!(
            public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::ControllerBelowStartingLife,
                ctx_a,
                None,
            )
            .unwrap()
        );
        let starting_life = state.config().starting_life;
        state.player_mut(B).unwrap().life = starting_life;
        assert!(
            !public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::ControllerBelowStartingLife,
                ctx_b,
                None,
            )
            .unwrap()
        );

        // OpponentHasGreaterMetric: life & creature_count.
        assert!(
            public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::OpponentHasGreaterMetric {
                    metric: OpponentGreaterMetric::Life,
                },
                ctx_a,
                None,
            )
            .unwrap()
        );
        assert!(
            !public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::OpponentHasGreaterMetric {
                    metric: OpponentGreaterMetric::Life,
                },
                ctx_b,
                None,
            )
            .unwrap()
        );
        assert!(
            public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::OpponentHasGreaterMetric {
                    metric: OpponentGreaterMetric::CreatureCount,
                },
                ctx_b,
                None,
            )
            .unwrap()
        );
        assert!(
            !public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::OpponentHasGreaterMetric {
                    metric: OpponentGreaterMetric::CreatureCount,
                },
                ctx_a,
                None,
            )
            .unwrap()
        );

        // ControllerLargestCreatureTypeGroup: 2 Elves + 1 Changeling = 3.
        assert!(
            public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::ControllerLargestCreatureTypeGroup { minimum: 3 },
                ctx_a,
                None,
            )
            .unwrap()
        );
        assert!(
            !public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::ControllerLargestCreatureTypeGroup { minimum: 4 },
                ctx_a,
                None,
            )
            .unwrap()
        );

        // ControllerHasOtherNamedCreature: excludes source itself.
        assert!(
            !public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::ControllerHasOtherNamedCreature {
                    name: "Faerie Miscreant".into(),
                },
                ctx_a,
                None,
            )
            .unwrap()
        );
        assert!(
            public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::ControllerHasOtherNamedCreature {
                    name: "Elf Scout".into(),
                },
                ctx_a,
                None,
            )
            .unwrap()
        );

        // AttachedCreatureHasGreatestPower: unattached false, bear (2) < giant (3) false, giant (3) >= 3 true.
        let aura_ctx = MatchContext {
            controller: A,
            source: Some(aura_ref),
        };
        assert!(
            !public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::AttachedCreatureHasGreatestPower,
                aura_ctx,
                None,
            )
            .unwrap()
        );
        state
            .attach_to_object_with_effect(aura_ref, bear_ref, None)
            .unwrap();
        assert!(
            !public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::AttachedCreatureHasGreatestPower,
                aura_ctx,
                None,
            )
            .unwrap()
        );
        state
            .attach_to_object_with_effect(aura_ref, giant_ref, None)
            .unwrap();
        assert!(
            public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::AttachedCreatureHasGreatestPower,
                aura_ctx,
                None,
            )
            .unwrap()
        );

        // The Aura is controlled by A. Its wearer is B's sole creature.
        let other = |state: &State, host, required| public_condition_holds(
            state, &catalog, &PublicCondition::AttachedControllerHasOtherCreature { required },
            aura_ctx, Some(host),
        ).unwrap();
        assert!(other(&state, giant_ref, false));
        assert!(!other(&state, giant_ref, true));
        assert!(!other(&state, bear_ref, false));
        let mut switched = state.clone();
        switched.change_control(bear_ref, B).unwrap();
        assert!(other(&switched, giant_ref, true));
        switched.object_mut(bear_ref).unwrap().phased_out = true;
        assert!(!other(&switched, giant_ref, true));

        // NoCurrentMonarch: unclaimed -> true, after acquiring -> false.
        assert!(
            public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::NoCurrentMonarch,
                ctx_a,
                None,
            )
            .unwrap()
        );
        let mut designations = std::mem::take(state.designations_mut());
        crate::game::effects::intrinsic::IntrinsicRule::AcquireMonarch { player: B }
            .execute_monarch(&mut state, &catalog, &mut designations, None)
            .unwrap();
        *state.designations_mut() = designations;
        assert!(
            !public_condition_holds(
                &state,
                &catalog,
                &PublicCondition::NoCurrentMonarch,
                ctx_a,
                None,
            )
            .unwrap()
        );
    }

    #[test]
    fn w8_step_begin_env_public_conditions_evaluate_live_state() {
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![def(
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
                game_id: "w8-step-begin-env-cond-test".into(),
                seed: 19,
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
                    FixtureCard {
                        definition: SMALL_CREATURE.into(),
                        owner: A,
                        controller: A,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: SMALL_CREATURE.into(),
                        owner: B,
                        controller: B,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: SMALL_CREATURE.into(),
                        owner: B,
                        controller: B,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let hand_id = state.objects_in(A, Zone::Hand)[0];
        let hand_ref = state.card(hand_id).unwrap().reference();
        let source_ref = state.move_object(hand_ref, Zone::Battlefield, Some(A)).unwrap();
        let ctx = MatchContext {
            controller: A,
            source: Some(source_ref),
        };
        // ControllerHasTheInitiative
        assert!(!public_condition_holds(&state, &catalog, &PublicCondition::ControllerHasTheInitiative, ctx, None).unwrap());
        state.dungeon_state = Some(crate::game::effects::dungeon::DungeonState {
            initiative: Some(A),
            ..Default::default()
        });
        assert!(public_condition_holds(&state, &catalog, &PublicCondition::ControllerHasTheInitiative, ctx, None).unwrap());
        state.dungeon_state = Some(crate::game::effects::dungeon::DungeonState {
            initiative: Some(B),
            ..Default::default()
        });
        assert!(!public_condition_holds(&state, &catalog, &PublicCondition::ControllerHasTheInitiative, ctx, None).unwrap());

        // NoCurrentMonarch
        assert!(public_condition_holds(&state, &catalog, &PublicCondition::NoCurrentMonarch, ctx, None).unwrap());
        state
            .designations
            .apply(crate::game::effects::designations::DesignationChange::new(
                None,
                Some(B),
            ))
            .unwrap();
        assert!(!public_condition_holds(&state, &catalog, &PublicCondition::NoCurrentMonarch, ctx, None).unwrap());

        // SourceSiegeModeEquals (and face-down concealment)
        assert!(!public_condition_holds(&state, &catalog, &PublicCondition::SourceSiegeModeEquals {
            mode: crate::game::state::SiegeMode::Khans,
        }, ctx, None).unwrap());
        state
            .install_entry_siege_mode(source_ref, crate::game::state::SiegeMode::Khans)
            .unwrap();
        assert!(public_condition_holds(&state, &catalog, &PublicCondition::SourceSiegeModeEquals {
            mode: crate::game::state::SiegeMode::Khans,
        }, ctx, None).unwrap());
        assert!(!public_condition_holds(&state, &catalog, &PublicCondition::SourceSiegeModeEquals {
            mode: crate::game::state::SiegeMode::Dragons,
        }, ctx, None).unwrap());
        state.object_mut(source_ref).unwrap().face_down = true;
        assert!(!public_condition_holds(&state, &catalog, &PublicCondition::SourceSiegeModeEquals {
            mode: crate::game::state::SiegeMode::Khans,
        }, ctx, None).unwrap());
        state.object_mut(source_ref).unwrap().face_down = false;

        // ActivePlayerControlsMoreOfTypeThanController (Keeper of the Accord)
        let more_creatures = PublicCondition::ActivePlayerControlsMoreOfTypeThanController {
            card_type: CardType::Creature,
        };
        state.scheduler.turn.active = A;
        assert!(!public_condition_holds(&state, &catalog, &more_creatures, ctx, None).unwrap());
        state.scheduler.turn.active = B;
        assert!(public_condition_holds(&state, &catalog, &more_creatures, ctx, None).unwrap());
        let b_id = state.objects_in(B, Zone::Battlefield)[0];
        let b_ref = state.card(b_id).unwrap().reference();
        state.object_mut(b_ref).unwrap().phased_out = true;
        assert!(!public_condition_holds(&state, &catalog, &more_creatures, ctx, None).unwrap());
    }
}
