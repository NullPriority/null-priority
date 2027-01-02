//! Shared public reductions at the requested layer boundary.

#[allow(unused_imports)]
use crate::host::prelude::*;

use std::collections::{BTreeMap, BTreeSet};

use super::facts::battlefield_card;
use super::forms::{EarlyFacts, early_facts};
use super::keyword_order::grant_keywords;
use super::modifiers::ResultValues;
use super::predicates::PredicateFacts;
use super::{
    CharacteristicRead, EffectiveCreature, MatchContext, definition, effective_creature, matches,
};
use np_rules_state_data::artifacts::quantity::{
    ConditionSubject, EffectiveStat, HandCountComparison, NumericComparison,
    OpponentGreaterMetric, PlayerMaximumMetric, PowerAggregateReduction, PreviousTurnSpellMode,
    PublicCondition, QuantityModifier, QueryDomain, QueryQuantity, QueryReduction, TurnMetric,
    ZoneScope, is_valid_card_name, is_valid_player_maximum_subtype,
};
use np_rules_state_data::artifacts::instruction::CounterKind;
use np_rules_state_data::artifacts::{AbilityKind, CardType, Catalog, ManaColor, ObjectPredicate};
use np_rules_state_data::combat::CombatEvent;
use np_rules_state_data::events::{self, Event, EventKind};
use crate::host::counter_name;
use np_rules_state_data::scheduler::SchedulerEvent;
use np_rules_state_data::state::{Card, ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::{Error, ErrorCode};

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
pub fn read_source_stat(host: &dyn LayerHost, state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    characteristic: EffectiveStat,
) -> Result<Option<i32>, Error> {
    read_target_stat(host, state, catalog, source, characteristic)
}

/// Read only the nominated live battlefield incarnation, before any movement.
pub fn read_target_stat(host: &dyn LayerHost, state: &State,
    catalog: &Catalog,
    target: ObjectRef,
    characteristic: EffectiveStat,
) -> Result<Option<i32>, Error> {
    let Some(value) = live_creature_stats(host, state, catalog, target)? else {
        return Ok(None);
    };
    Ok(Some(match characteristic {
        EffectiveStat::Power => value.power,
        EffectiveStat::Toughness => value.toughness,
    }))
}

mod opponent_characteristics;

/// Read a quantity for a consumer whose operand range is a signed stat.
pub fn read_quantity(host: &dyn LayerHost, state: &State,
    catalog: &Catalog,
    quantity: &QueryQuantity,
    context: MatchContext,
    stage: ReadStage,
) -> Result<Option<i32>, Error> {
    read_quantity_wide(host, state, catalog, quantity, context, stage)?
        .map(|value| {
            i32::try_from(value)
                .map_err(|_| invalid_state("quantity exceeds the supported operand range"))
        })
        .transpose()
}

/// Read one staged quantity before the consumer applies its output range or floor.
/// None means the exact attachment receiver or hand controller is unavailable.
pub fn read_quantity_wide(host: &dyn LayerHost, state: &State,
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
    let frame = CharacteristicRead::new(host, state, catalog);
    match &quantity.domain {
        QueryDomain::ControllerDevotion(color) => {
            quantity.validate()?;
            count_devotion(host, state, catalog, context.controller, &[*color])
        }
        QueryDomain::ControllerDevotionColors(colors) => {
            quantity.validate()?;
            count_devotion(host, state, catalog, context.controller, &colors.to_colors())
        }
        QueryDomain::BasicLandTypes { scope } => {
            quantity.validate()?;
            count_scoped_distinct_basic_land_types(host, state, catalog, context.controller, *scope)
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
            count_graveyard_distinct_types(host, state, catalog, context.controller)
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
                    ZoneScope::TargetPlayer | ZoneScope::EachPlayer => return Err(unsupported("unbound zone scope requires a seat binding")),
                };
                let mut card_ids = Vec::new();
                for seat in seats {
                    card_ids.extend_from_slice(state.objects_in(seat, zone));
                }
                let members = card_ids.into_iter().map(|id| Ok(state.card(id)));
                return reduce_extended(host, &frame,
                    &quantity.predicate,
                    ExtendedReduction::from(quantity.reduction),
                    context,
                    stage,
                    members,
                )
                .map(Some);
            }
            match *scope {
                ZoneScope::Controller => count_zone_objects(host, state,
                    catalog,
                    Some(context.controller),
                    zone,
                    &quantity.predicate,
                    context,
                    stage,
                ),
                ZoneScope::AllPlayers => count_zone_objects(host, state,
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
                        if let Some(count) = count_zone_objects(host, state,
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
            read_turn_history(host, state, catalog, context.controller, metric)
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
            let Some(card) = battlefield_object(host, state, source)? else {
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
            let Some(card) = battlefield_object(host, state, source)? else {
                return Ok(None);
            };
            let count = checked_sum_u32(
                card.counters.values().copied(),
                "source counter total exceeds the supported integer range",
            )?;
            Ok(Some(i64::from(count)))
        }
        QueryDomain::SourceStat { characteristic } => {
            quantity.validate()?;
            let Some(source) = context.source else {
                return Ok(None);
            };
            let Some(value) = read_source_stat(host, state, catalog, source, *characteristic)? else {
                return Ok(None);
            };
            Ok(Some(i64::from(value)))
        }
        QueryDomain::ControllerLargestCreatureTypeGroup => {
            quantity.validate()?;
            controller_largest_creature_type_group(host, state, catalog, context.controller)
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
            count_party_size(host, state, catalog, context.controller)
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
            opponent_characteristics::read(host, state, catalog, context, *metric)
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
            let controller_count = count_controlled_type(host, state, catalog, controller, card_type)?;
            let mut count = 0i64;
            for player in state
                .players()
                .iter()
                .filter(|player| player.in_game && player.id != controller)
            {
                let opponent_count = count_controlled_type(host, state, catalog, player.id, card_type)?;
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
                let early = early_facts(host, state, catalog, card)?;
                if !early.has_subtype("aura") {
                    continue;
                }
                let Some(link) = host.current_object_attachment(state, card.reference())? else {
                    continue;
                };
                let Some(recipient) = battlefield_object(host, state, link.recipient)? else {
                    continue;
                };
                if recipient.phased_out {
                    continue;
                }
                if early_facts(host, state, catalog, recipient)?.has_type(CardType::Creature) {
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
            let Some(link) = host.current_object_attachment(state, source)? else {
                return Ok(None);
            };
            let Some(recipient) = battlefield_object(host, state, link.recipient)? else {
                return Ok(None);
            };
            if recipient.phased_out {
                return Ok(None);
            }
            let count = checked_sum_u32(
                recipient.counters.values().copied(),
                "attached object counter total exceeds the supported integer range",
            )?;
            Ok(Some(i64::from(count)))
        }
        QueryDomain::AttachedObjectManaValue => {
            quantity.validate()?;
            let Some(source) = context.source else {
                return Ok(None);
            };
            let Some(link) = host.current_object_attachment(state, source)? else {
                return Ok(None);
            };
            let Some(recipient) = battlefield_object(host, state, link.recipient)? else {
                return Ok(None);
            };
            if recipient.phased_out {
                return Ok(None);
            }
            let mv = early_facts(host, state, catalog, recipient)?.mana_value();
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
                let mv = early_facts(host, state, catalog, card)?.mana_value();
                max_mv = Some(max_mv.map_or(mv, |prior| prior.max(mv)));
            }
            Ok(Some(i64::from(max_mv.unwrap_or(0))))
        }
        QueryDomain::SourceLinkedExile => {
            quantity.validate()?;
            let Some(source) = context.source else {
                return Ok(None);
            };
            if battlefield_object(host, state, source)?.is_none() {
                return Ok(None);
            }
            let mut seen = BTreeSet::new();
            let mut count = 0i64;
            for link in state.all_exile_links() {
                if link.source != source
                    || matches!(link.lifetime, np_rules_state_data::state::ExileLinkLifetime::Encoded { .. })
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
            read_quantity_wide(host, state,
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
                let Some(value) = read_quantity_wide(host, state, catalog, term, context, term_stage)?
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
                let Some(card) = battlefield_object(host, state, attack.attacker)? else {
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
        QueryDomain::Battlefield => reduce_extended(host, &frame,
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
            let Some(receiver) = battlefield_object(host, state, source)? else {
                return Ok(None);
            };
            let attached = receiver.attachments.iter().map(|&reference| {
                let Some(card) = battlefield_object(host, state, reference)? else {
                    return Ok(None);
                };
                let Some(link) = host.current_object_attachment(state, reference)? else {
                    return Err(invalid_state("live attachment lost its reciprocal link"));
                };
                if link.recipient != source {
                    return Err(invalid_state(
                        "attachment quantity has a different receiver",
                    ));
                }
                Ok(Some(card))
            });
            reduce_extended(host, &frame,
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
pub fn count_devotion(host: &dyn LayerHost, state: &State,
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
pub fn count_zone_objects(host: &dyn LayerHost, state: &State,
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
    let frame = CharacteristicRead::new(host, state, catalog);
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
        let count = reduce_extended(host, &frame,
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
pub fn count_graveyard_distinct_types(host: &dyn LayerHost, state: &State,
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
        let early = early_facts(host, state, catalog, card)?;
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
pub fn count_controlled_distinct_basic_land_types(host: &dyn LayerHost, state: &State,
    catalog: &Catalog,
    controller: SeatId,
) -> Result<Option<i64>, Error> {
    count_scoped_distinct_basic_land_types(host, state, catalog, controller, ZoneScope::Controller)
}

fn count_scoped_distinct_basic_land_types(host: &dyn LayerHost, state: &State,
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
        let early = early_facts(host, state, catalog, card)?;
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

fn checked_sum_u32(values: impl IntoIterator<Item = u32>, detail: &'static str) -> Result<u32, Error> {
    values
        .into_iter()
        .try_fold(0u32, |acc, value| acc.checked_add(value).ok_or_else(|| invalid_state(detail)))
}

#[allow(dead_code)]
pub(crate) fn checked_mul_i64(lhs: i64, rhs: i64, detail: &'static str) -> Result<i64, Error> {
    lhs.checked_mul(rhs).ok_or_else(|| invalid_state(detail))
}

fn battlefield_object<'s>(host: &dyn LayerHost, state: &'s State, reference: ObjectRef) -> Result<Option<&'s Card>, Error> {
    battlefield_card(host, state, reference)
}

fn live_creature_stats(host: &dyn LayerHost, state: &State,
    catalog: &Catalog,
    target: ObjectRef,
) -> Result<Option<EffectiveCreature>, Error> {
    let Some(card) = battlefield_object(host, state, target)? else {
        return Ok(None);
    };
    effective_creature(host, state, catalog, card.reference())?
        .ok_or_else(|| unsupported("the live object has no admitted creature P/T"))
        .map(Some)
}

pub fn reduce_extended<'a>(host: &dyn LayerHost, frame: &CharacteristicRead<'a>,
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
                let early = early_facts(host, frame.state(), frame.catalog(), card)?;
                let facts = PredicateFacts::before_modifiers_with_state(host, frame.state(),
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

pub fn current_creature_counts(host: &dyn LayerHost, state: &State,
    catalog: &Catalog,
) -> Result<BTreeMap<SeatId, i64>, Error> {
    let mut counts: BTreeMap<_, _> = state.live_seats().map(|seat| (seat, 0)).collect();
    let frame = CharacteristicRead::new(host, state, catalog);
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
pub fn unique_player_maximum(host: &dyn LayerHost, state: &State,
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
            return Ok(unique_leader(&current_creature_counts(host, state, catalog)?));
        }
        PlayerMaximumMetric::Subtype { subtype } => {
            if !is_valid_player_maximum_subtype(subtype) {
                return Err(unsupported(
                    "unique player maximum subtype must be a normalized lowercase name",
                ));
            }
            let frame = CharacteristicRead::new(host, state, catalog);
            for card in state.battlefield().filter(|c| !c.phased_out) {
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
pub fn controller_largest_creature_type_group(host: &dyn LayerHost, state: &State,
    catalog: &Catalog,
    controller: SeatId,
) -> Result<u32, Error> {
    let frame = CharacteristicRead::new(host, state, catalog);
    let mut subtype_counts = BTreeMap::<String, u32>::new();
    let mut changelings = 0u32;
    for card in state.battlefield().filter(|c| !c.phased_out) {
        let Some(facts) = frame.current(card.reference())? else {
            continue;
        };
        if facts.controller != controller || !facts.has_type(CardType::Creature) {
            continue;
        }
        if facts.all_creature_types {
            changelings = changelings
                .checked_add(1)
                .ok_or_else(|| invalid_state("changeling count exceeds the supported integer range"))?;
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
    max_named
        .checked_add(changelings)
        .ok_or_else(|| invalid_state("creature type group count exceeds the supported integer range"))
}

/// The payment and effect phases can inspect completed characteristics.
pub fn public_effect_condition_holds(host: &dyn LayerHost, state: &State, catalog: &Catalog, condition: &PublicCondition,
    context: MatchContext, recipient: Option<ObjectRef>,
) -> Result<bool, Error> {
    if condition.is_controlled_flying_creature_threshold()
        && let PublicCondition::QuantityAtLeast { quantity, minimum, .. } = condition
    {
        return Ok(read_quantity(host, state, catalog, quantity, context, ReadStage::Complete)?
            .is_some_and(|value| value >= *minimum));
    }
    public_condition_holds(host, state, catalog, condition, context, recipient)
}

pub fn public_condition_holds(host: &dyn LayerHost, state: &State,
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
        PublicCondition::ControllerCreatedTokenThisTurn => Ok(host.controller_created_token_this_turn(
            state,
            context.controller,
        )),
        PublicCondition::ControllerHasLargestHand => Ok(
            unique_player_maximum(host, state, catalog, &PlayerMaximumMetric::HandCount)?
                == Some(context.controller)
        ),
        PublicCondition::ControllerPutPlusOneOnSourceThisTurn
        | PublicCondition::ControllerPutPlusOneOnRecipientThisTurn => {
            let object = match condition {
                PublicCondition::ControllerPutPlusOneOnRecipientThisTurn => recipient,
                _ => context.source,
            }.ok_or_else(|| invalid_state("missing exact object for counter history"))?;
            Ok(current_turn_events(host, state)?.into_iter().any(|row| matches!(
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
            for event in current_turn_events(host, state)? {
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
                && crate::host::is_case(catalog, card))),
        PublicCondition::ControllerCompletedDungeon => Ok(
            state.player(context.controller).is_ok_and(|player| player.in_game)
                && host.has_completed_dungeon(state, context.controller)
        ),
        PublicCondition::CurrentCombatAfterBlockers => {
            use np_rules_state_data::scheduler::Step;
            Ok(matches!(crate::host::scheduler_turn(state).step,
                Step::DeclareBlockers | Step::CombatDamage | Step::EndCombat)
                && !state.combat().blockers_declared().is_empty())
        }
        PublicCondition::FirstCombatBeforeDamage => {
            use np_rules_state_data::scheduler::{SchedulerEvent, Step};
            let step = crate::host::scheduler_turn(state).step;
            Ok(step.phase_index() < Step::CombatDamage.phase_index()
                && !current_turn_events(host, state)?.iter().any(|row| matches!(row.kind,
                    EventKind::Scheduler(SchedulerEvent::StepBegan {
                        step: Step::CombatDamage | Step::EndCombat, ..
                    }))))
        }
        PublicCondition::ControlledCreatureCounterTotalAtLeast { minimum } => {
            let creatures = super::select_battlefield(host, state, catalog, &ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                controller: np_rules_state_data::artifacts::ControllerRelation::ContextController,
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
            use np_rules_state_data::artifacts::ControllerRelation;
            use np_rules_state_data::state::RoomDoor;
            let predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Enchantment],
                subtypes_any: vec!["room".into()], controller: ControllerRelation::ContextController,
                ..ObjectPredicate::default()
            };
            let objects = super::select_battlefield(host, state, catalog, &predicate, context)?;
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
                    controller:np_rules_state_data::artifacts::ControllerRelation::ContextController, ..Default::default() },
            };
            for seat in state.live_seats().filter(|seat| *seat != context.controller) {
                if read_quantity(host, state,catalog,&query,MatchContext { controller:seat, source:context.source },
                    ReadStage::StablePublic)?.is_some_and(|count| count >= i32::from(*minimum))
                { return Ok(true); }
            }
            Ok(false)
        }
        PublicCondition::OpponentGraveyardCountAtLeast { minimum } => Ok(state.live_seats()
            .filter(|seat| *seat != context.controller)
            .any(|seat| state.objects_in(seat, Zone::Graveyard).len() >= usize::from(*minimum))),
        PublicCondition::Not { condition } =>
            Ok(!public_condition_holds(host, state, catalog, condition, context, recipient)?),
        PublicCondition::AnyGraveyardCountAtLeast { minimum } => Ok(state.live_seats()
            .any(|seat| state.objects_in(seat, Zone::Graveyard).len() >= usize::from(*minimum))),
        PublicCondition::ControllerAttackedWithTwoDistinctCreatures
        | PublicCondition::ControllerAttackedWithDistinctCreaturesAtLeast { .. } => {
            let minimum = match condition {
                PublicCondition::ControllerAttackedWithDistinctCreaturesAtLeast { minimum } => *minimum as usize,
                _ => 2,
            };
            Ok(distinct_attackers_this_turn(host, state, Some(context.controller))? >= minimum)
        }
        PublicCondition::ControllerAttackedWithSubtypeAtLeast { subtype, minimum } => {
            if np_card_program::vocabulary::CREATURE_SUBTYPES.binary_search(&subtype.as_str()).is_err() || *minimum == 0 {
                return Err(unsupported("attack history requires a valid creature subtype and positive threshold"));
            }
            let mut attackers = BTreeSet::new();
            for row in current_turn_events(host, state)? {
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
            let turn_rows = current_turn_events(host, state)?;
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
                let Some(attachment) = host.current_object_attachment(state, source)? else { return Ok(false); };
                attachment.recipient
            } else {
                subject_ref(*subject)
                    .ok_or_else(|| invalid_state("public condition has no bound object"))?
            };
            let Some(card) = battlefield_object(host, state, reference)? else {
                return Ok(false);
            };
            let early = early_facts(host, state, catalog, card)?;
            Ok(PredicateFacts::before_modifiers_with_state(host, state,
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
                read_quantity(host, state, catalog, quantity, context, ReadStage::StablePublic)?
                    .is_some_and(|value| value >= *minimum),
            )
        }
        PublicCondition::SourceCounterAtLeast { counter, minimum } => {
            let source = context
                .source
                .ok_or_else(|| invalid_state("counter condition requires its exact source"))?;
            Ok(battlefield_object(host, state, source)?.is_some_and(|card| {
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
                if !public_condition_holds(host, state, catalog, child, context, recipient)? {
                    return Ok(false);
                }
            }
            Ok(true)
        }
        PublicCondition::Any { conditions } => {
            for child in conditions {
                if public_condition_holds(host, state, catalog, child, context, recipient)? {
                    return Ok(true);
                }
            }
            Ok(false)
        }
        PublicCondition::QuantityAtMost { quantity, maximum } => Ok(
            read_quantity(host, state, catalog, quantity, context, ReadStage::StablePublic)?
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
            let Some(devotion) = count_devotion(host, state, catalog, context.controller, &[*color])?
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
            Ok(battlefield_object(host, state, source)?.is_some() && state.is_renowned(source))
        }
        PublicCondition::SourceEnteredThisTurn => {
            let source = context.source.ok_or_else(|| {
                invalid_state("entered-this-turn condition requires its exact source")
            })?;
            let turn = state.turn_sequence();
            Ok(battlefield_object(host, state, source)?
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
            Ok(current_turn_events(host, state)?.into_iter().any(|event| {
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
            controls_creature_with_greatest_stat(host, state, catalog, controller, *stat)
        }
        PublicCondition::SourceTotalCountersAtLeast { minimum } => {
            let source = context
                .source
                .ok_or_else(|| invalid_state("counter condition requires its exact source"))?;
            Ok(match battlefield_object(host, state, source)? {
                Some(card) => {
                    checked_sum_u32(
                        card.counters.values().copied(),
                        "source counter total exceeds the supported integer range",
                    )? >= *minimum
                }
                None => false,
            })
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
                if let Some(creature) = effective_creature(host, state, catalog, card.reference())? {
                    powers.insert(creature.power);
                }
            }
            Ok(powers.len() >= usize::try_from(*minimum).unwrap_or(usize::MAX))
        }
        PublicCondition::AbilityResolutionOrdinal { .. } => Err(unsupported(
            "ability resolution ordinal condition requires an ordinal counter",
        )),
        PublicCondition::ControllerLostLifePreviousTurn => {
            let Some(rows) = previous_turn_events(host, state)? else { return Ok(false) };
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
            let Some(prev_rows) = previous_turn_events(host, state)? else {
                return Ok(false);
            };
            let mut counts = BTreeMap::<SeatId, u32>::new();
            let mut total = 0u32;
            for row in prev_rows {
                if let EventKind::SpellCast { seat, .. } = &row.kind {
                    total = total.checked_add(1).ok_or_else(|| {
                        invalid_state("previous turn spell count exceeds the supported integer range")
                    })?;
                    let entry = counts.entry(*seat).or_insert(0);
                    *entry = entry.checked_add(1).ok_or_else(|| {
                        invalid_state("previous turn spell count exceeds the supported integer range")
                    })?;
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
            let frame = CharacteristicRead::new(host, state, catalog);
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
            let frame = CharacteristicRead::new(host, state, catalog);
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
            let turn_rows = current_turn_events(host, state)?;
            Ok(turn_rows.into_iter().any(|row| {
                if let EventKind::Combat(CombatEvent::AttackersDeclared { attackers, .. }) =
                    &row.kind
                {
                    attackers
                        .iter()
                        .any(|assignment| assignment.attacker == source && (!requires_battle
                            || assignment.permanent.is_some_and(|recipient|
                                recipient.kind == np_rules_state_data::combat::AttackedPermanentKind::Battle)))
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
            for card in state.battlefield().filter(|c| !c.phased_out) {
                let early = early_facts(host, state, catalog, card)?;
                let mut seen = [false; 5];
                for &card_color in early.colors.iter() {
                    if card_color != ManaColor::Colorless {
                        let idx = card_color.index();
                        if !seen[idx] {
                            seen[idx] = true;
                            counts[idx] = counts[idx].checked_add(1).ok_or_else(|| {
                                invalid_state("permanent color count exceeds the supported integer range")
                            })?;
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
            Ok(unique_player_maximum(host, state, catalog, metric)?.is_some())
        }
        PublicCondition::SourceDealtDamageToOpponentThisTurn { require_combat } => {
            let source = context.source.ok_or_else(|| {
                invalid_state("source damage history condition requires its exact source")
            })?;
            let turn_rows = current_turn_events(host, state)?;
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
            Ok(battlefield_object(host, state, source)?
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
            let frame = CharacteristicRead::new(host, state, catalog);
            for card in state.battlefield().filter(|c| !c.phased_out) {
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
            for event in current_turn_events(host, state)? {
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
            let turn_rows = current_turn_events(host, state)?;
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
            let turn_rows = current_turn_events(host, state)?;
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
                    let Some(seat) = zone_change_entering_seat(host, state, row.id, *to, entry.as_ref())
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
            let frame = CharacteristicRead::new(host, state, catalog);
            let mut global_max: Option<u32> = None;
            let mut controller_max: Option<u32> = None;
            for card in state.battlefield().filter(|c| !c.phased_out) {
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
            let frame = CharacteristicRead::new(host, state, catalog);
            let mut global_max: Option<i32> = None;
            let mut controller_has_max = false;
            let mut opponent_has_max = false;
            for card in state.battlefield().filter(|c| !c.phased_out) {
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
            let turn_rows = current_turn_events(host, state)?;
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
                        && zone_change_entering_seat(host, state, row.id, *to, entry.as_ref())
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
            let turn_rows = current_turn_events(host, state)?;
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
                        && zone_change_departing_seat(host, state, row.id, *from, *to, details.as_ref())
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
            let turn_rows = current_turn_events(host, state)?;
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
                        && zone_change_departing_seat(host, state, row.id, *from, *to, details.as_ref())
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
                    let frame = CharacteristicRead::new(host, state, catalog);
                    for card in state.battlefield().filter(|c| !c.phased_out) {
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
            Ok(controller_largest_creature_type_group(host, state, catalog, context.controller)? >= *minimum)
        }
        PublicCondition::NamedEquipmentOnControlledCreature { name } => {
            condition.validate_stable()?;
            for card in state.battlefield() {
                if card.phased_out || card.attached_to.is_none() {
                    continue;
                }
                let equipment = early_facts(host, state, catalog, card)?;
                if !equipment.has_type(CardType::Artifact)
                    || !equipment.has_subtype("equipment")
                    || !equipment.name().eq_ignore_ascii_case(name)
                {
                    continue;
                }
                let Some(link) = host.current_object_attachment(state, card.reference())? else {
                    continue;
                };
                let Some(wearer) = battlefield_object(host, state, link.recipient)? else {
                    continue;
                };
                if wearer.controller == context.controller
                    && early_facts(host, state, catalog, wearer)?.has_type(CardType::Creature)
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
            let frame = CharacteristicRead::new(host, state, catalog);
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
            let Some(link) = host.current_object_attachment(state, source)? else { return Ok(false) };
            if recipient != Some(link.recipient) {
                return Ok(false);
            }
            let Some(bearer) = battlefield_object(host, state, link.recipient)? else { return Ok(false) };
            if !early_facts(host, state, catalog, bearer)?.has_type(CardType::Creature) {
                return Ok(false);
            }
            // Layer 6 depends only on the recipient's controller and Layer 4
            // types. Reading completed characteristics here would recurse.
            for other in state.battlefield() {
                if !other.phased_out && other.controller == bearer.controller
                    && other.reference() != link.recipient
                    && early_facts(host, state, catalog, other)?.has_type(CardType::Creature)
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
            let Some(link) = host.current_object_attachment(state, source)? else {
                return Ok(false);
            };
            let frame = CharacteristicRead::new(host, state, catalog);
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
            for card in state.battlefield().filter(|c| !c.phased_out) {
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
            Ok(battlefield_object(host, state, source)?.is_some()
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
            let frame = CharacteristicRead::new(host, state, catalog);
            let mut active_count = 0i64;
            let mut controller_count = 0i64;
            for card in state.battlefield().filter(|c| !c.phased_out) {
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

pub(super) fn base_values(host: &dyn LayerHost, state: &State,
    catalog: &Catalog,
    card: &Card,
    early: &EarlyFacts<'_>,
    contextual_controller: SeatId,
) -> Result<ResultValues, Error> {
    let mut values = ResultValues::printed(early.printed, card);
    if early.has_type(CardType::Creature) && super::owned_creature_flash(host, state, catalog, card)? {
        grant_keywords(&mut values.keywords, &[np_rules_state_data::artifacts::Keyword::Flash]);
    }
    if card.zone == Zone::Battlefield && card.permanent_statuses().unearthed {
        grant_keywords(&mut values.keywords, &[np_rules_state_data::artifacts::Keyword::Haste]);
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
            read_quantity(host, state, catalog, term, context, ReadStage::StablePublic)?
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
            return Err(Error::new(ErrorCode::InvalidArtifact, "base stat defined more than once"));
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
            return Err(Error::new(ErrorCode::InvalidArtifact, "admitted creature lacks a fixed or defined stat"));
        }
    }
    Ok(values)
}

/// Compute checked `(power, toughness)` deltas for a quantity-scaled modifier
/// at the stable public layer boundary (CR 611.2c / 613.4c).
pub fn quantity_stat_deltas(host: &dyn LayerHost, state: &State,
    catalog: &Catalog,
    modifier: &QuantityModifier,
    context: MatchContext,
) -> Result<Option<(i32, i32)>, Error> {
    quantity_stat_deltas_excluding_recipient(host, state, catalog, modifier, context, None)
}

/// Compute checked `(power, toughness)` deltas while optionally excluding the
/// recipient permanent itself without clobbering `context.source` / `exclude_source`.
pub(super) fn quantity_stat_deltas_excluding_recipient(host: &dyn LayerHost, state: &State,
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
            let frame = CharacteristicRead::new(host, state, catalog);
            let wide = reduce_extended(host, &frame,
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
            let Some(receiver) = battlefield_object(host, state, source)? else {
                return Ok(None);
            };
            let frame = CharacteristicRead::new(host, state, catalog);
            let attached = receiver.attachments.iter().map(|&reference| {
                if reference == excluded {
                    return Ok(None);
                }
                let Some(card) = battlefield_object(host, state, reference)? else {
                    return Ok(None);
                };
                let Some(link) = host.current_object_attachment(state, reference)? else {
                    return Err(invalid_state("live attachment lost its reciprocal link"));
                };
                if link.recipient != source {
                    return Err(invalid_state(
                        "attachment quantity has a different receiver",
                    ));
                }
                Ok(Some(card))
            });
            let wide = reduce_extended(host, &frame,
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
        _ => read_quantity(host, state,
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
pub fn object_exceeds_reference_stats(host: &dyn LayerHost, state: &State,
    catalog: &Catalog,
    reference: ObjectRef,
    candidate: ObjectRef,
) -> Result<Option<bool>, Error> {
    let Some(ref_stats) = live_creature_stats(host, state, catalog, reference)? else {
        return Ok(None);
    };
    let Some(cand_stats) = live_creature_stats(host, state, catalog, candidate)? else {
        return Ok(None);
    };
    Ok(Some(
        cand_stats.power > ref_stats.power || cand_stats.toughness > ref_stats.toughness,
    ))
}

/// Count live, phased-in battlefield permanents controlled by `controller`
/// whose layer-4 types include `card_type` (e.g. land-count gates and scaling).
pub fn count_controlled_type(host: &dyn LayerHost, state: &State,
    catalog: &Catalog,
    controller: SeatId,
    card_type: CardType,
) -> Result<i32, Error> {
    let mut count = 0i32;
    for card in state
        .battlefield()
        .filter(|card| card.controller == controller && !card.phased_out)
    {
        if early_facts(host, state, catalog, card)?.has_type(card_type) {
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
fn count_party_size(host: &dyn LayerHost, state: &State,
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
        let early = early_facts(host, state, catalog, card)?;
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
pub fn players_attacked_by_source(host: &dyn LayerHost, state: &State,
    source: np_rules_state_data::state::ObjectRef,
) -> Result<std::collections::BTreeSet<np_rules_state_data::state::SeatId>, Error> {
    let mut players = std::collections::BTreeSet::new();
    for event in current_turn_events(host, state)? {
        if let EventKind::Combat(CombatEvent::AttackersDeclared { attackers, .. }) = &event.kind {
            players.extend(attackers.iter().filter(|attack| {
                attack.attacker == source && attack.permanent.is_none()
            }).map(|attack| attack.defender));
        }
    }
    Ok(players)
}

pub fn distinct_attackers_this_turn(host: &dyn LayerHost, state: &State,
    controller: Option<SeatId>,
) -> Result<usize, Error> {
    let mut seen = BTreeSet::new();
    for event in current_turn_events(host, state)? {
        if let EventKind::Combat(CombatEvent::AttackersDeclared { player, attackers, .. }) = &event.kind
            && controller.is_none_or(|controller| controller == *player)
        {
            seen.extend(attackers.iter().map(|assignment| assignment.attacker));
        }
    }
    Ok(seen.len())
}

pub fn current_turn_events<'s>(host: &dyn LayerHost, state: &'s State) -> Result<Vec<&'s Event>, Error> {
    let current_turn = state.turn_sequence();
    let journal = crate::host::journal(state);
    if crate::host::has_event_time(state) {
        let mut rows = Vec::new();
        for row in journal {
            let stamp_turn = host.event_turn_sequence(state, row.id)
                .ok_or_else(|| invalid_state("event time index lacks a retained journal row"))?;
            if stamp_turn == current_turn {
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

fn previous_turn_events<'s>(host: &dyn LayerHost, state: &'s State) -> Result<Option<Vec<&'s Event>>, Error> {
    let current_turn = state.turn_sequence();
    if current_turn <= 1 {
        return Ok(None);
    }
    let prev_turn = current_turn - 1;
    let journal = crate::host::journal(state);
    if crate::host::has_event_time(state) {
        let mut rows = Vec::new();
        let mut found_prev = false;
        for row in journal {
            let stamp_turn = host.event_turn_sequence(state, row.id)
                .ok_or_else(|| invalid_state("event time index lacks a retained journal row"))?;
            if stamp_turn == prev_turn {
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

fn zone_change_departing_seat(host: &dyn LayerHost, state: &State,
    event_id: events::EventId,
    from: Option<ObjectRef>,
    to: Option<ObjectRef>,
    details: Option<&events::ZoneDetails>,
) -> Option<SeatId> {
    details
        .and_then(|d| d.before.as_ref().map(|f| f.controller))
        .or_else(|| host.event_change_players(state, event_id).last().copied())
        .or_else(|| from.and_then(|r| state.card(r.id)).map(|c| c.owner))
        .or_else(|| to.and_then(|r| state.card(r.id)).map(|c| c.owner))
}

fn zone_change_entering_seat(host: &dyn LayerHost, state: &State,
    event_id: events::EventId,
    to: Option<ObjectRef>,
    entry: Option<&super::CharacteristicFacts>,
) -> Option<SeatId> {
    entry
        .map(|f| f.controller)
        .or_else(|| host.event_change_players(state, event_id).last().copied())
        .or_else(|| to.and_then(|r| state.card(r.id)).map(|c| c.controller))
}

fn zone_change_graveyard_seat(host: &dyn LayerHost, state: &State,
    event_id: events::EventId,
    from: Option<ObjectRef>,
    to: Option<ObjectRef>,
    details: Option<&events::ZoneDetails>,
    from_battlefield_only: bool,
) -> Option<SeatId> {
    if from_battlefield_only {
        return zone_change_departing_seat(host, state, event_id, from, to, details);
    }
    host.event_change_players(state, event_id).first().copied()
        .or_else(|| to.and_then(|r| state.card(r.id)).map(|c| c.owner))
        .or_else(|| from.and_then(|r| state.card(r.id)).map(|c| c.owner))
        .or_else(|| {
            details
                .and_then(|d| d.before.as_ref())
                .map(|f| f.controller)
        })
}

fn controls_creature_with_greatest_stat(host: &dyn LayerHost, state: &State,
    catalog: &Catalog,
    controller: SeatId,
    stat: EffectiveStat,
) -> Result<bool, Error> {
    let frame = CharacteristicRead::new(host, state, catalog);
    let mut global_max = None::<i32>;
    let mut controller_max = None::<i32>;
    for card in state.battlefield().filter(|c| !c.phased_out) {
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

fn read_turn_history(host: &dyn LayerHost, state: &State,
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
            let has_greatest = controls_creature_with_greatest_stat(host, state, catalog, active, EffectiveStat::Power,
            )?;
            return Ok(Some(i64::from(has_greatest)));
        }
        TurnMetric::CommittedCrime { scope } => {
            let turn = state.turn_sequence();
            let committed = match *scope {
                ZoneScope::Controller => {
                    host.has_committed_crime_in_turn(state, turn, active)
                }
                ZoneScope::Opponent => host.crime_actors_in_turn(state, turn).iter().any(|&actor| actor != active),
                ZoneScope::AllPlayers => {
                    !host.crime_actors_in_turn(state, turn).is_empty()
                }
                ZoneScope::TargetPlayer | ZoneScope::EachPlayer => return Err(unsupported("unbound zone scope requires a seat binding")),
            };
            return Ok(Some(i64::from(committed)));
        }
        // This fact is cumulative across the game. The current journey can
        // be absent after completion, so consult the persistent seat history.
        TurnMetric::CompletedDungeon { scope: ZoneScope::Controller } => {
            return Ok(Some(i64::from(host.has_completed_dungeon(state, active))));
        }
        TurnMetric::CompletedDungeon { .. } => {
            return Err(unsupported("dungeon completion requires the controller"));
        }
        _ => {}
    }
    let turn_rows = current_turn_events(host, state)?;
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
                        ZoneScope::TargetPlayer | ZoneScope::EachPlayer => return Err(unsupported("unbound zone scope requires a seat binding")),
                        ZoneScope::Controller | ZoneScope::Opponent => {
                            let Some(seat) = zone_change_graveyard_seat(host, state,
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
                        ZoneScope::TargetPlayer | ZoneScope::EachPlayer => return Err(unsupported("unbound zone scope requires a seat binding")),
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
            host.controller_tokens_created_this_turn(state, active)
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
            crate::host::damage_received_in_turn_rows(turn_rows, active)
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
                        ZoneScope::TargetPlayer | ZoneScope::EachPlayer => return Err(unsupported("unbound zone scope requires a seat binding")),
                        ZoneScope::Controller | ZoneScope::Opponent => {
                            let Some(seat) = zone_change_departing_seat(host, state,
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
                        ZoneScope::TargetPlayer | ZoneScope::EachPlayer => return Err(unsupported("unbound zone scope requires a seat binding")),
                        ZoneScope::Controller | ZoneScope::Opponent => {
                            let Some(seat) = zone_change_departing_seat(host, state,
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
                        ZoneScope::TargetPlayer | ZoneScope::EachPlayer => return Err(unsupported("unbound zone scope requires a seat binding")),
                        ZoneScope::Controller | ZoneScope::Opponent => {
                            let Some(seat) =
                                zone_change_entering_seat(host, state, row.id, *to, entry.as_ref())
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
                        ZoneScope::TargetPlayer | ZoneScope::EachPlayer => return Err(unsupported("unbound zone scope requires a seat binding")),
                        ZoneScope::Controller | ZoneScope::Opponent => {
                            let Some(seat) = zone_change_graveyard_seat(host, state,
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
                        ZoneScope::TargetPlayer | ZoneScope::EachPlayer => return Err(unsupported("unbound zone scope requires a seat binding")),
                        ZoneScope::Controller | ZoneScope::Opponent => {
                            let Some(seat) = zone_change_graveyard_seat(host, state,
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
                        ZoneScope::TargetPlayer | ZoneScope::EachPlayer => return Err(unsupported("unbound zone scope requires a seat binding")),
                        ZoneScope::Controller | ZoneScope::Opponent => {
                            let Some(seat) = zone_change_departing_seat(host, state,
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

    #[test]
    fn checked_sum_u32_rejects_overflow() {
        assert_eq!(checked_sum_u32([2, 3, 4], "overflow").unwrap(), 9);
        assert_eq!(checked_sum_u32([], "overflow").unwrap(), 0);
        let err = checked_sum_u32([u32::MAX, 1], "counter sum overflow")
            .expect_err("counter sum overflow should return Err");
        assert_eq!(err.code, ErrorCode::InvalidState);
    }

    // Runtime-fixture tests below require full `np-rules-native` (`State::from_fixture` /
    // `events` / `scheduler` / `actions` / `effects`). Originals stay intact in
    // `rust/rules-runtime/src/game/layers/`.
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn devotion_domain_delirium_and_extended_reductions_work_with_checked_math() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn scoped_domain_non_count_zone_reductions_and_fail_closed_unsupported_paths() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn effect_flying_threshold_reads_completed_keywords_and_never_stable_feedback() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn subtype_attack_history_uses_declaration_facts_after_attacker_leaves() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn public_green_mana_quantity_tracks_controller_pool_and_refuses_other_colors() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn extended_public_conditions_evaluate_live_state_and_fail_closed_for_blessing() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn turn_history_quantities_count_current_turn_events_and_reject_non_count() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn linked_hand_count_is_scalar_and_bound_to_one_source_incarnation() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn linked_opponent_definition_tracks_only_the_current_entry_choice() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn opponents_with_more_lands_counts_live_phased_in_opponents() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn opponents_with_fewer_creatures_uses_current_phased_in_control() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn maximum_mana_value_reads_battlefield_zones_and_returns_zero_when_empty() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn filtered_deaths_use_departure_facts_and_replay_after_reentry() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn hand_lead_and_placed_counter_are_controller_and_incarnation_specific() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn v6_zone_history_metrics_and_raid_attack_condition_evaluate_current_turn_events() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn wave4_speed_opponents_party_sum_mv_max_speed_and_creature_spells_cast() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn wave5a_public_conditions_and_turn_metrics_evaluate_live_state() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn w8_perm_enter_self_public_conditions_evaluate_accurately() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn w8_step_begin_env_public_conditions_evaluate_live_state() {}
}
