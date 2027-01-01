//! Closed amount operands and stable public conditions shared by mechanics.

use serde::{Deserialize, Serialize};

use super::{CardType, ManaColor, ObjectPredicate};
use crate::counters::CounterKind;
use np_game_types::error::{Error, ErrorCode};
use np_game_types::identity::CostSlotId;
use np_game_types::identity::SeatId;
use np_game_types::object::SiegeMode;
use np_game_types::object::Zone;

/// Maximum nesting depth allowed for `AmountExpr::Adjusted`.
pub const MAX_AMOUNT_EXPR_DEPTH: usize = 4;

/// Maximum nesting depth allowed for compound `PublicCondition::All` / `Any`.
pub const MAX_PUBLIC_CONDITION_DEPTH: usize = 4;

/// Maximum number of child conditions allowed in `PublicCondition::All` / `Any`.
pub const MAX_PUBLIC_CONDITION_CHILDREN: usize = 8;

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum EffectiveStat {
    Power,
    Toughness,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PaidObjectCharacteristic {
    Power,
    Toughness,
    ManaValue,
}

impl From<EffectiveStat> for PaidObjectCharacteristic {
    fn from(stat: EffectiveStat) -> Self {
        match stat {
            EffectiveStat::Power => Self::Power,
            EffectiveStat::Toughness => Self::Toughness,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ObjectRead {
    Current,
    CurrentOrDeparture,
}

/// Player ownership/control scope for zone queries and turn-history metrics.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ZoneScope {
    #[default]
    Controller,
    Opponent,
    AllPlayers,
    TargetPlayer,
    EachPlayer,
}

impl ZoneScope {
    pub const fn matches(self, controller: SeatId, subject_seat: SeatId) -> bool {
        match self {
            Self::Controller => subject_seat.0 == controller.0,
            Self::Opponent => subject_seat.0 != controller.0,
            Self::AllPlayers | Self::EachPlayer => true,
            Self::TargetPlayer => false,
        }
    }
}

/// Compact `Copy` bitmask over the five actual mana colors (W=0, U=1, B=2, R=3, G=4).
///
/// Excludes `ManaColor::Colorless` and prevents duplicate colors by construction.
#[derive(
    Clone, Copy, Debug, Default, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize,
)]
#[serde(transparent)]
pub struct ColorSet(pub u8);

impl ColorSet {
    pub const ALL_MASK: u8 = 0b1_1111;

    pub fn from_colors(colors: &[ManaColor]) -> Result<Self, Error> {
        let mut bits = 0u8;
        for color in colors {
            if *color == ManaColor::Colorless {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "color set cannot include colorless",
                ));
            }
            let mask = 1u8 << color.index();
            if (bits & mask) != 0 {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "color set cannot contain duplicate colors",
                ));
            }
            bits |= mask;
        }
        if bits == 0 {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "color set must be non-empty",
            ));
        }
        Ok(Self(bits))
    }

    pub const fn contains(self, color: ManaColor) -> bool {
        if matches!(color, ManaColor::Colorless) {
            return false;
        }
        (self.0 & (1u8 << color.index())) != 0
    }

    pub const fn len(self) -> usize {
        self.0.count_ones() as usize
    }

    pub const fn is_empty(self) -> bool {
        self.0 == 0
    }

    pub const fn is_valid_multi(self) -> bool {
        (self.0 & !Self::ALL_MASK) == 0 && self.0.count_ones() >= 2
    }

    pub fn to_colors(self) -> Vec<ManaColor> {
        ManaColor::ALL
            .into_iter()
            .filter(|color| self.contains(*color))
            .collect()
    }
}

/// Bounded per-turn history metric evaluated relative to the context controller.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TurnMetric {
    OpponentsAttacked,
    ControllerTokensCreated,
    SpellsCast {
        scope: ZoneScope,
    },
    CreatureSpellsCast {
        scope: ZoneScope,
    },
    NoncreatureSpellsCast {
        scope: ZoneScope,
    },
    InstantOrSorcerySpellsCast {
        scope: ZoneScope,
    },
    CardsDrawn {
        scope: ZoneScope,
    },
    LifeGained {
        scope: ZoneScope,
    },
    LifeLost {
        scope: ZoneScope,
    },
    ControllerDamageReceived,
    MaxPlayerLifeLost {
        scope: ZoneScope,
    },
    NontokenCreaturesDied,
    NontokenCreaturesDiedIntoOwnGraveyard,
    PermanentsOfSubtypeDied {
        subtype: String,
    },
    ControlledSubtypeEntries {
        subtype: String,
    },
    ControlledNontokenCreaturesEntered,
    OpponentsWhoDrewAtLeastTwo,
    OpponentsWhoHadTwoLandsEnter,
    CreaturesDied {
        scope: ZoneScope,
    },
    PermanentsLeft {
        scope: ZoneScope,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        exclude_lands: bool,
    },
    PermanentsEntered {
        scope: ZoneScope,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        card_type: Option<CardType>,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        exclude_lands: bool,
    },
    CardsArrivedGraveyard {
        scope: ZoneScope,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        from_battlefield_only: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        exclude_battlefield_origin: bool,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        types_all: Vec<CardType>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        types_any: Vec<CardType>,
    },
    CreaturesAttacked {
        scope: ZoneScope,
    },
    SpellsWarped {
        scope: ZoneScope,
    },
    NonhandSpellsCast {
        scope: ZoneScope,
    },
    CardsDiscarded {
        scope: ZoneScope,
    },
    CardsLeftGraveyard {
        scope: ZoneScope,
    },
    PermanentsSacrificed {
        scope: ZoneScope,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        card_type: Option<CardType>,
    },
    ControlsGreatestPowerCreature,
    SpellsCastFromOrigin {
        scope: ZoneScope,
        origin: Zone,
    },
    CardsArrivedExile {
        scope: ZoneScope,
    },
    PermanentsArrivedHand {
        scope: ZoneScope,
    },
    CommittedCrime {
        scope: ZoneScope,
    },
    CompletedDungeon {
        scope: ZoneScope,
    },
    PlayersWhoDiscarded,
}

/// The five public counts used by linked entry characteristic definitions.
/// The hand case reads only its size, never matching any hidden characteristics.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LinkedOpponentMetric {
    HandSize,
    Creatures,
    TappedLands,
    NonbasicLands,
    GreenCreatureCards,
}

impl LinkedOpponentMetric {
    /// Evaluate in the chosen seat's context using existing stable reductions.
    pub fn collection(self) -> QueryQuantity {
        let mut predicate = ObjectPredicate::default();
        let domain = match self {
            Self::HandSize => {
                predicate.zones = vec![Zone::Hand];
                QueryDomain::ControllerHandCount
            }
            Self::GreenCreatureCards => {
                predicate.zones = vec![Zone::Graveyard];
                predicate.types_all = vec![CardType::Creature];
                predicate.colors_all = vec![ManaColor::Green];
                predicate.token = Some(false);
                QueryDomain::Graveyard {
                    scope: ZoneScope::Controller,
                }
            }
            Self::Creatures | Self::TappedLands | Self::NonbasicLands => {
                predicate.zones = vec![Zone::Battlefield];
                predicate.controller = super::ControllerRelation::ContextController;
                predicate.types_all = vec![if self == Self::Creatures {
                    CardType::Creature
                } else {
                    CardType::Land
                }];
                if self == Self::TappedLands {
                    predicate.tapped = Some(true);
                } else if self == Self::NonbasicLands {
                    predicate.supertypes_none = vec!["basic".into()];
                }
                QueryDomain::Battlefield
            }
        };
        QueryQuantity {
            domain,
            predicate,
            reduction: QueryReduction::Count,
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum QueryDomain {
    OpponentCharacteristicValue(OpponentCharacteristicMetric),
    Battlefield,
    AttachedToSource,
    ControllerHandCount,
    ControllerDevotion(ManaColor),
    ControllerDevotionColors(ColorSet),
    Graveyard { scope: ZoneScope },
    Exile { scope: ZoneScope },
    Library { scope: ZoneScope },
    Hand { scope: ZoneScope },
    BasicLandTypes { scope: ZoneScope },
    TurnHistory(TurnMetric),
    SourceCounter { counter: CounterKind },
    SourceTotalCounters,
    SourceStat { characteristic: EffectiveStat },
    ControllerExperienceCounters,
    ControllerLargestCreatureTypeGroup,
    ControllerSpeed,
    OpponentCount,
    PartySize,
    OpponentPoisonCounters,
    ControllerLifeTotal,
    ControllerCommanderCastCount,
    PlayersAtOrBelowHalfStartingLife,
    OpponentsWithMoreLands,
    OpponentsWithFewerCreatures,
    CreaturesAttackingController,
    PlayersControllingMoreLands,
    OpponentsBelowHalfStartingLife,
    ControllerTransformedPermanents,
    ControlledCreatureAuras,
    ControllerUnspentMana,
    AttachedObjectTotalCounters,
    AttachedObjectManaValue,
    OwnedCommandersMaxManaValue,
    SourceLinkedExile,
    LinkedOpponentHand,
    LinkedOpponentDefinition(LinkedOpponentMetric),
    Sum { terms: Vec<QueryQuantity> },
}

/// Closed public values for opponent-based characteristic definitions.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum OpponentCharacteristicMetric {
    LargestHand,
    HalfHighestLifeRoundedUp,
    PermanentsOfSourceChosenColor,
}

impl QueryDomain {
    pub const fn expected_zone(&self) -> Option<Zone> {
        match self {
            Self::Battlefield
            | Self::AttachedToSource
            | Self::ControllerDevotion(_)
            | Self::ControllerDevotionColors(_)
            | Self::BasicLandTypes { .. } => Some(Zone::Battlefield),
            Self::ControllerHandCount | Self::Hand { .. } => Some(Zone::Hand),
            Self::Graveyard { .. } => Some(Zone::Graveyard),
            Self::Exile { .. } => Some(Zone::Exile),
            Self::Library { .. } => Some(Zone::Library),
            Self::TurnHistory(_)
            | Self::SourceCounter { .. }
            | Self::SourceTotalCounters
            | Self::SourceStat { .. }
            | Self::ControllerExperienceCounters
            | Self::ControllerLargestCreatureTypeGroup
            | Self::ControllerSpeed
            | Self::OpponentCount
            | Self::PartySize
            | Self::OpponentPoisonCounters
            | Self::ControllerLifeTotal
            | Self::OpponentCharacteristicValue(_)
            | Self::ControllerCommanderCastCount
            | Self::PlayersAtOrBelowHalfStartingLife
            | Self::OpponentsWithMoreLands
            | Self::OpponentsWithFewerCreatures
            | Self::CreaturesAttackingController
            | Self::PlayersControllingMoreLands
            | Self::OpponentsBelowHalfStartingLife
            | Self::ControllerTransformedPermanents
            | Self::ControlledCreatureAuras
            | Self::ControllerUnspentMana
            | Self::AttachedObjectTotalCounters
            | Self::AttachedObjectManaValue
            | Self::OwnedCommandersMaxManaValue
            | Self::SourceLinkedExile
            | Self::LinkedOpponentDefinition(_)
            | Self::LinkedOpponentHand
            | Self::Sum { .. } => None,
        }
    }

    pub const fn requires_v6(&self) -> bool {
        !matches!(
            self,
            Self::Battlefield | Self::AttachedToSource | Self::ControllerHandCount
        )
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum QueryReduction {
    Count,
    Maximum(EffectiveStat),
    MaximumPowerOrToughness,
    MaximumNameCount,
    Sum(EffectiveStat),
    Minimum(EffectiveStat),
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

impl QueryReduction {
    /// Evaluate stat-valued reductions (`Maximum`, `Minimum`, `Sum`) with checked addition.
    pub fn eval_stats(self, values: impl IntoIterator<Item = i32>) -> Result<i32, Error> {
        match self {
            Self::Maximum(_) => Ok(values.into_iter().max().unwrap_or(0)),
            Self::Minimum(_) => Ok(values.into_iter().min().unwrap_or(0)),
            Self::Sum(_) => values.into_iter().try_fold(0i32, |acc, value| {
                acc.checked_add(value)
                    .ok_or_else(|| Error::new(ErrorCode::InvalidState, "query stat sum overflow"))
            }),
            _ => Err(Error::new(
                ErrorCode::InvalidArtifact,
                "eval_stats requires a stat query reduction",
            )),
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct QueryQuantity {
    pub domain: QueryDomain,
    pub predicate: ObjectPredicate,
    pub reduction: QueryReduction,
}

/// True for counter kinds admitted only under schema-v6 (Slice 5D and keyword/shield counters).
pub fn counter_requires_v6(counter: CounterKind) -> bool {
    !matches!(
        counter,
        CounterKind::PlusOnePlusOne | CounterKind::MinusOneMinusOne | CounterKind::Page
    )
}

/// True when `predicate` restricts strictly to creatures (via `types_all` or exact `types_any`).
pub fn is_creature_predicate(predicate: &ObjectPredicate) -> bool {
    predicate.types_all.contains(&CardType::Creature)
        || predicate.types_any.as_slice() == [CardType::Creature]
}

fn validate_stable_battlefield_predicate(predicate: &ObjectPredicate) -> Result<(), Error> {
    predicate.validate()?;
    if predicate.zones.as_slice() != [Zone::Battlefield] || predicate.needs_completed_facts() {
        return Err(unsupported(
            "stable condition requires earlier battlefield facts",
        ));
    }
    Ok(())
}

impl QueryQuantity {
    fn is_unfiltered_zone_count(&self, zone: Zone) -> bool {
        let unfiltered = ObjectPredicate {
            zones: vec![zone],
            ..ObjectPredicate::default()
        };
        self.reduction == QueryReduction::Count && self.predicate == unfiltered
    }

    pub fn validate(&self) -> Result<(), Error> {
        if self.reduction == QueryReduction::DistinctPermanentTypes {
            return if self.domain
                == (QueryDomain::Graveyard {
                    scope: ZoneScope::Controller,
                })
                && self.predicate
                    == (ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        ..Default::default()
                    })
            {
                Ok(())
            } else {
                Err(unsupported(
                    "permanent types require the controller's complete graveyard",
                ))
            };
        }
        if let QueryDomain::TurnHistory(metric) = &self.domain {
            if let TurnMetric::PermanentsOfSubtypeDied { subtype }
            | TurnMetric::ControlledSubtypeEntries { subtype } = metric
                && !is_valid_player_maximum_subtype(subtype)
            {
                return Err(unsupported("invalid history creature subtype"));
            }
            if let TurnMetric::CardsArrivedGraveyard {
                from_battlefield_only: true,
                exclude_battlefield_origin: true,
                ..
            } = metric
            {
                return Err(unsupported(
                    "cards arrived graveyard cannot both require and exclude battlefield origin",
                ));
            }
            return if self.reduction == QueryReduction::Count
                && self.predicate == ObjectPredicate::default()
            {
                Ok(())
            } else {
                Err(unsupported(
                    "turn-history metric requires a plain count and empty predicate",
                ))
            };
        }
        if matches!(
            &self.domain,
            QueryDomain::SourceCounter { .. }
                | QueryDomain::SourceTotalCounters
                | QueryDomain::SourceStat { .. }
                | QueryDomain::ControllerExperienceCounters
                | QueryDomain::ControllerLargestCreatureTypeGroup
        ) {
            return if self.reduction == QueryReduction::Count
                && self.predicate == ObjectPredicate::default()
            {
                Ok(())
            } else {
                Err(unsupported(
                    "counter quantity domain requires a plain count and empty predicate",
                ))
            };
        }
        if matches!(
            &self.domain,
            QueryDomain::ControllerSpeed
                | QueryDomain::OpponentCount
                | QueryDomain::PartySize
                | QueryDomain::OpponentPoisonCounters
                | QueryDomain::ControllerLifeTotal
                | QueryDomain::OpponentCharacteristicValue(_)
                | QueryDomain::ControllerCommanderCastCount
                | QueryDomain::PlayersAtOrBelowHalfStartingLife
                | QueryDomain::OpponentsWithMoreLands
                | QueryDomain::OpponentsWithFewerCreatures
                | QueryDomain::CreaturesAttackingController
                | QueryDomain::PlayersControllingMoreLands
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
        ) {
            let mana_color = self.domain == QueryDomain::ControllerUnspentMana
                && self.predicate
                    == (ObjectPredicate {
                        colors_all: vec![ManaColor::Green],
                        ..ObjectPredicate::default()
                    });
            return if self.reduction == QueryReduction::Count
                && (self.predicate == ObjectPredicate::default() || mana_color)
            {
                Ok(())
            } else {
                Err(unsupported(
                    "player scalar quantity domain requires a plain count and its exact filter",
                ))
            };
        }
        if self.reduction == QueryReduction::MaximumPowerOrToughness
            && self.domain != QueryDomain::Battlefield
        {
            return Err(unsupported(
                "combined power or toughness maximum requires the battlefield",
            ));
        }
        if let QueryDomain::Sum { terms } = &self.domain {
            if self.reduction != QueryReduction::Count
                || self.predicate != ObjectPredicate::default()
            {
                return Err(unsupported(
                    "sum quantity domain requires a plain count and empty predicate",
                ));
            }
            if !(2..=8).contains(&terms.len()) {
                return Err(unsupported(
                    "sum quantity domain requires 2 to 8 additive terms",
                ));
            }
            for term in terms {
                if matches!(term.domain, QueryDomain::Sum { .. }) {
                    return Err(unsupported("sum quantity domain cannot nest another sum"));
                }
                term.validate()?;
            }
            return Ok(());
        }

        self.predicate.validate()?;
        match &self.domain {
            QueryDomain::ControllerDevotion(color) => {
                if *color != ManaColor::Colorless
                    && self.is_unfiltered_zone_count(Zone::Battlefield)
                {
                    Ok(())
                } else {
                    Err(unsupported(
                        "devotion requires one actual color and all controlled permanents",
                    ))
                }
            }
            QueryDomain::ControllerDevotionColors(colors) => {
                if colors.is_valid_multi() && self.is_unfiltered_zone_count(Zone::Battlefield) {
                    Ok(())
                } else {
                    Err(unsupported(
                        "multi-color devotion requires 2..=5 colors and all controlled permanents",
                    ))
                }
            }
            QueryDomain::ControllerHandCount => {
                if self.is_unfiltered_zone_count(Zone::Hand) {
                    Ok(())
                } else {
                    Err(unsupported(
                        "hand quantity admits only an unfiltered controller hand count",
                    ))
                }
            }
            QueryDomain::BasicLandTypes { .. } => {
                let unfiltered = ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                };
                let land_only = ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Land],
                    ..ObjectPredicate::default()
                };
                if self.reduction == QueryReduction::Count
                    && (self.predicate == unfiltered || self.predicate == land_only)
                {
                    Ok(())
                } else {
                    Err(unsupported(
                        "domain basic land type count requires an unfiltered or land-only battlefield predicate",
                    ))
                }
            }
            QueryDomain::Battlefield => {
                if self.reduction == QueryReduction::MaximumPowerOrToughness
                    && self.predicate
                        != (ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            controller: super::ControllerRelation::ContextController,
                            exclude_source: true,
                            ..Default::default()
                        })
                {
                    return Err(unsupported(
                        "combined power or toughness maximum requires other controlled creatures",
                    ));
                }
                if self.predicate.zones.as_slice() != [Zone::Battlefield] {
                    return Err(unsupported(
                        "quantity requires an explicit battlefield predicate",
                    ));
                }
                if matches!(
                    self.reduction,
                    QueryReduction::Maximum(_)
                        | QueryReduction::Minimum(_)
                        | QueryReduction::Sum(_)
                        | QueryReduction::Distinct(_)
                ) && !is_creature_predicate(&self.predicate)
                {
                    return Err(unsupported("stat reduction requires a creature collection"));
                }
                Ok(())
            }
            QueryDomain::AttachedToSource => {
                if self.predicate.zones.as_slice() != [Zone::Battlefield] {
                    return Err(unsupported(
                        "quantity requires an explicit battlefield predicate",
                    ));
                }
                if self.predicate.exclude_source || self.reduction != QueryReduction::Count {
                    return Err(unsupported(
                        "attached quantity requires an unexcluded object count",
                    ));
                }
                Ok(())
            }
            QueryDomain::Graveyard { .. }
            | QueryDomain::Exile { .. }
            | QueryDomain::Library { .. }
            | QueryDomain::Hand { .. } => {
                let expected = self
                    .domain
                    .expected_zone()
                    .expect("zone domain has expected zone");
                if self.predicate.zones.as_slice() != [expected] {
                    return Err(unsupported(
                        "zone quantity predicate must match its domain zone",
                    ));
                }
                if matches!(self.domain, QueryDomain::Library { .. })
                    && self.predicate.exclude_source
                {
                    return Err(unsupported(
                        "library quantity cannot exclude the source object",
                    ));
                }
                if matches!(self.reduction, QueryReduction::NamedCounterTotal(_)) {
                    return Err(unsupported(
                        "named counter total reduction requires the battlefield domain",
                    ));
                }
                if matches!(
                    self.reduction,
                    QueryReduction::Maximum(_)
                        | QueryReduction::Minimum(_)
                        | QueryReduction::Sum(_)
                        | QueryReduction::Distinct(_)
                ) && !is_creature_predicate(&self.predicate)
                {
                    return Err(unsupported("stat reduction requires a creature collection"));
                }
                Ok(())
            }
            QueryDomain::TurnHistory(_)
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
            | QueryDomain::CreaturesAttackingController
            | QueryDomain::PlayersControllingMoreLands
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
            | QueryDomain::Sum { .. } => unreachable!("handled above"),
        }
    }

    pub fn requires_v4(&self) -> bool {
        if let QueryDomain::Sum { terms } = &self.domain {
            return terms.iter().any(QueryQuantity::requires_v4);
        }
        self.domain == QueryDomain::ControllerHandCount
            || matches!(self.reduction, QueryReduction::Sum(_))
            || self.predicate.requires_v4()
    }

    pub fn requires_v5(&self) -> bool {
        if let QueryDomain::Sum { terms } = &self.domain {
            return terms.iter().any(QueryQuantity::requires_v5);
        }
        self.reduction == QueryReduction::MaximumNameCount || self.predicate.requires_v5()
    }

    pub fn requires_v6(&self) -> bool {
        self.domain.requires_v6()
            || matches!(
                self.reduction,
                QueryReduction::Minimum(_)
                    | QueryReduction::DistinctTypes
                    | QueryReduction::DistinctPermanentTypes
                    | QueryReduction::DistinctSubtypes
                    | QueryReduction::DistinctColors
                    | QueryReduction::DistinctPublicNames
                    | QueryReduction::Distinct(_)
                    | QueryReduction::MaximumPowerOrToughness
                    | QueryReduction::MaximumManaValue
                    | QueryReduction::SumManaValue
                    | QueryReduction::DistinctManaValues
                    | QueryReduction::NamedCounterTotal(_)
            )
            || self.predicate.requires_v6()
    }

    pub fn needs_completed_stats(&self) -> bool {
        if let QueryDomain::Sum { terms } = &self.domain {
            return terms.iter().any(QueryQuantity::needs_completed_stats);
        }
        self.predicate.needs_completed_facts()
            || matches!(self.domain, QueryDomain::SourceStat { .. })
            || matches!(
                self.reduction,
                QueryReduction::Maximum(_)
                    | QueryReduction::MaximumPowerOrToughness
                    | QueryReduction::Minimum(_)
                    | QueryReduction::Sum(_)
                    | QueryReduction::Distinct(_)
            )
    }

    pub fn validate_stable(&self) -> Result<(), Error> {
        self.validate()?;
        if self.needs_completed_stats() {
            return Err(unsupported(
                "stable quantity cannot read completed characteristics",
            ));
        }
        Ok(())
    }

    pub fn can_seal_attachment_count(&self) -> bool {
        self.domain == QueryDomain::AttachedToSource
            && self.reduction == QueryReduction::Count
            && !self.predicate.exclude_source
            && !self.needs_completed_stats()
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SacrificePowerSubtype {
    Giant,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum BoundAmountRef {
    PaidObject {
        slot: CostSlotId,
        characteristic: PaidObjectCharacteristic,
    },
    PaidRevealedCreature {
        slot: CostSlotId,
        characteristic: PaidObjectCharacteristic,
    },
    PriorZoneTargetStat {
        slot: u8,
        characteristic: EffectiveStat,
    },
    PaidAddonCount {
        slot: CostSlotId,
    },
    PaidEntryCopyCount,
    AnnouncedX,
    SourceEntryX,
    CommittedCastManaValue,
    CommittedCastXValue,
    CommittedEventAmount,
    ReflexiveSacrificedCreaturePower {
        double_for_subtype: Option<SacrificePowerSubtype>,
    },
    /// Distinct colors of mana (W/U/B/R/G, excluding colorless per CR 105.4)
    /// spent to cast the resolving spell (converge / *Sweep the Skies*).
    CastManaColorCount,
    /// Actual colorless and colored mana units in the resolving spell's paid receipt.
    CastManaSpentTotal,
    CastSnowManaCount,
    TargetCharacteristic {
        slot: u8,
        characteristic: PaidObjectCharacteristic,
    },
    EventObjectCharacteristic {
        characteristic: PaidObjectCharacteristic,
        read: ObjectRead,
    },
    TargetPlayerHandCount {
        slot: u8,
    },
    TargetPlayerGraveyardCount {
        slot: u8,
    },
    GraveyardTargetManaValue,
    ContextCasterSpellsCastThisTurn,
    AnnouncedOpponentsCreatureCount,
    CounterTargetManaValue,
    CounterTargetPaidMana,
    ContextPlayerHandCount,
    ContextPlayerNoncreatureSpellsCastThisTurn,
    ContextPlayerNonattackingCreatures,
}

/// Rounding direction for integer division in `AmountArithmetic` (CR 107.1a).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RoundingMode {
    Down,
    Up,
}

fn default_multiplier() -> i32 {
    1
}

fn is_one(value: &i32) -> bool {
    *value == 1
}

fn is_zero(value: &i32) -> bool {
    *value == 0
}

/// Checked affine-and-divide transform applied to an `AmountExpr`:
/// `round((base * multiplier + offset) / divisor)`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct AmountArithmetic {
    #[serde(default = "default_multiplier", skip_serializing_if = "is_one")]
    pub multiplier: i32,
    #[serde(skip_serializing_if = "is_zero")]
    pub offset: i32,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub divisor: Option<u32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub rounding: Option<RoundingMode>,
}

impl Default for AmountArithmetic {
    fn default() -> Self {
        Self {
            multiplier: 1,
            offset: 0,
            divisor: None,
            rounding: None,
        }
    }
}

impl AmountArithmetic {
    pub const fn is_identity(&self) -> bool {
        self.multiplier == 1
            && self.offset == 0
            && self.divisor.is_none()
            && self.rounding.is_none()
    }

    pub fn validate(&self) -> Result<(), Error> {
        if self.multiplier == 0 {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "amount arithmetic multiplier cannot be zero",
            ));
        }
        match (self.divisor, self.rounding) {
            (None, None) => Ok(()),
            (Some(divisor), Some(_)) if divisor >= 2 => Ok(()),
            (Some(0), _) => Err(Error::new(
                ErrorCode::InvalidArtifact,
                "amount arithmetic divisor cannot be zero",
            )),
            (Some(1), _) => Err(Error::new(
                ErrorCode::InvalidArtifact,
                "amount arithmetic divisor of 1 is redundant",
            )),
            _ => Err(Error::new(
                ErrorCode::InvalidArtifact,
                "amount arithmetic divisor and rounding must be paired",
            )),
        }
    }

    /// Evaluate `round((base * multiplier + offset) / divisor)` with checked integer math.
    pub fn apply(&self, base: i32) -> Result<i32, Error> {
        self.validate()?;
        let scaled = i64::from(base)
            .checked_mul(i64::from(self.multiplier))
            .ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "amount arithmetic multiplication overflow",
                )
            })?;
        let shifted = scaled.checked_add(i64::from(self.offset)).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "amount arithmetic addition overflow",
            )
        })?;
        let result = match (self.divisor, self.rounding) {
            (None, None) => shifted,
            (Some(divisor), Some(rounding)) => {
                let d = i64::from(divisor);
                let quotient = shifted.checked_div_euclid(d).ok_or_else(|| {
                    Error::new(ErrorCode::InvalidState, "amount arithmetic division error")
                })?;
                let remainder = shifted.checked_rem_euclid(d).ok_or_else(|| {
                    Error::new(ErrorCode::InvalidState, "amount arithmetic remainder error")
                })?;
                match rounding {
                    RoundingMode::Down => quotient,
                    RoundingMode::Up if remainder > 0 => {
                        quotient.checked_add(1).ok_or_else(|| {
                            Error::new(
                                ErrorCode::InvalidState,
                                "amount arithmetic rounding overflow",
                            )
                        })?
                    }
                    RoundingMode::Up => quotient,
                }
            }
            _ => unreachable!("validated above"),
        };
        i32::try_from(result).map_err(|_| {
            Error::new(
                ErrorCode::InvalidState,
                "amount arithmetic result exceeds i32 range",
            )
        })
    }
}

/// The loss evaluated for each live opponent before any loss is committed.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum OpponentLifeLoss {
    PermanentCount { predicate: ObjectPredicate },
    NoMatchingPermanent { predicate: ObjectPredicate },
    PoisonThreshold { minimum: u32, loss: u32 },
    ActualTurnLoss,
    DirectAttackers,
}

impl OpponentLifeLoss {
    fn validate(&self) -> Result<(), Error> {
        match self {
            Self::PermanentCount { predicate } | Self::NoMatchingPermanent { predicate } => {
                validate_player_battlefield_count(predicate)
            }
            Self::PoisonThreshold { minimum, loss }
                if *minimum == 0 || *loss == 0 || i32::try_from(*loss).is_err() =>
            {
                Err(unsupported(
                    "poison threshold and life loss must be positive bounded values",
                ))
            }
            _ => Ok(()),
        }
    }
}

fn validate_player_battlefield_count(predicate: &ObjectPredicate) -> Result<(), Error> {
    use super::object_predicate::ControllerRelation;
    use np_game_types::object::Zone;
    predicate.validate()?;
    let expected = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        types_all: predicate.types_all.clone(),
        subtypes_all: predicate.subtypes_all.clone(),
        colors_all: predicate.colors_all.clone(),
        colors_any: predicate.colors_any.clone(),
        tapped: predicate.tapped,
        ..ObjectPredicate::default()
    };
    if *predicate != expected {
        return Err(unsupported(
            "player permanent count requires a closed battlefield control predicate",
        ));
    }
    Ok(())
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum AmountExpr {
    Fixed(i32),
    SourceStat {
        characteristic: EffectiveStat,
        read: ObjectRead,
    },
    PublicQuery {
        quantity: QueryQuantity,
        read: ObjectRead,
    },
    Captured(BoundAmountRef),
    Adjusted {
        expr: Box<AmountExpr>,
        arithmetic: AmountArithmetic,
    },
    FractionOfSubject {
        divisor: u32,
        rounding: RoundingMode,
    },
    ContextPlayerQuery {
        predicate: ObjectPredicate,
    },
    TargetPlayerBattlefieldCount {
        slot: u8,
        predicate: ObjectPredicate,
    },
    OpponentLifeLoss(OpponentLifeLoss),
}

impl AmountExpr {
    pub fn requires_v4(&self) -> bool {
        match self {
            Self::PublicQuery { quantity, .. } => quantity.requires_v4(),
            Self::Captured(BoundAmountRef::PriorZoneTargetStat { .. }) => true,
            Self::Adjusted { expr, .. } => expr.requires_v4(),
            Self::Fixed(_)
            | Self::SourceStat { .. }
            | Self::Captured(_)
            | Self::FractionOfSubject { .. }
            | Self::ContextPlayerQuery { .. }
            | Self::TargetPlayerBattlefieldCount { .. }
            | Self::OpponentLifeLoss(_) => false,
        }
    }

    pub fn requires_v5(&self) -> bool {
        match self {
            Self::PublicQuery { quantity, .. } => quantity.requires_v5(),
            Self::Adjusted { expr, .. } => expr.requires_v5(),
            Self::Fixed(_)
            | Self::SourceStat { .. }
            | Self::Captured(_)
            | Self::FractionOfSubject { .. }
            | Self::ContextPlayerQuery { .. }
            | Self::TargetPlayerBattlefieldCount { .. }
            | Self::OpponentLifeLoss(_) => false,
        }
    }

    pub fn requires_v6(&self) -> bool {
        match self {
            Self::Captured(
                BoundAmountRef::PaidAddonCount { .. }
                | BoundAmountRef::CommittedCastXValue
                | BoundAmountRef::PaidEntryCopyCount
                | BoundAmountRef::CommittedEventAmount
                | BoundAmountRef::ReflexiveSacrificedCreaturePower { .. }
                | BoundAmountRef::CastManaColorCount
                | BoundAmountRef::CastManaSpentTotal
                | BoundAmountRef::CastSnowManaCount
                | BoundAmountRef::SourceEntryX
                | BoundAmountRef::TargetPlayerHandCount { .. }
                | BoundAmountRef::TargetPlayerGraveyardCount { .. }
                | BoundAmountRef::GraveyardTargetManaValue
                | BoundAmountRef::ContextCasterSpellsCastThisTurn
                | BoundAmountRef::AnnouncedOpponentsCreatureCount
                | BoundAmountRef::CounterTargetManaValue
                | BoundAmountRef::CounterTargetPaidMana
                | BoundAmountRef::ContextPlayerHandCount
                | BoundAmountRef::ContextPlayerNoncreatureSpellsCastThisTurn
                | BoundAmountRef::ContextPlayerNonattackingCreatures
                | BoundAmountRef::EventObjectCharacteristic { .. }
                | BoundAmountRef::PaidRevealedCreature { .. }
                | BoundAmountRef::PaidObject {
                    characteristic: PaidObjectCharacteristic::ManaValue,
                    ..
                },
            )
            | Self::Adjusted { .. }
            | Self::FractionOfSubject { .. }
            | Self::ContextPlayerQuery { .. }
            | Self::TargetPlayerBattlefieldCount { .. }
            | Self::OpponentLifeLoss(_) => true,
            Self::PublicQuery { quantity, .. } => quantity.requires_v6(),
            Self::Fixed(_) | Self::SourceStat { .. } | Self::Captured(_) => false,
        }
    }

    fn validate_depth(&self, depth: usize) -> Result<(), Error> {
        if depth > MAX_AMOUNT_EXPR_DEPTH {
            return Err(unsupported(
                "amount expression exceeds maximum nesting depth",
            ));
        }
        match self {
            Self::PublicQuery { quantity, read } => {
                quantity.validate()?;
                if *read == ObjectRead::CurrentOrDeparture && !quantity.can_seal_attachment_count()
                {
                    return Err(unsupported(
                        "only a stable attached count can read a departure quantity",
                    ));
                }
            }
            Self::Adjusted { expr, arithmetic } => {
                if arithmetic.is_identity() {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "adjusted amount expression cannot use identity arithmetic",
                    ));
                }
                arithmetic.validate()?;
                expr.validate_depth(depth + 1)?;
            }
            Self::FractionOfSubject { divisor, .. } => match *divisor {
                0 => {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "fraction of subject divisor cannot be zero",
                    ));
                }
                1 => {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "fraction of subject divisor of 1 is redundant",
                    ));
                }
                _ => {}
            },
            Self::ContextPlayerQuery { predicate } => {
                predicate.validate()?;
            }
            Self::TargetPlayerBattlefieldCount { slot, predicate } => {
                if *slot != 0 {
                    return Err(unsupported(
                        "target player battlefield count requires slot zero",
                    ));
                }
                validate_player_battlefield_count(predicate)?;
            }
            Self::OpponentLifeLoss(loss) => loss.validate()?,
            Self::Fixed(_) | Self::SourceStat { .. } | Self::Captured(_) => {}
        }
        Ok(())
    }

    /// Instruction owners additionally authorize the source or receipt in context.
    pub fn validate(&self) -> Result<(), Error> {
        self.validate_depth(0)
    }

    /// Recursively evaluate `Fixed` and `Adjusted` nodes while delegating
    /// runtime-dependent leaf operands (`SourceStat`, `PublicQuery`, `Captured`,
    /// `FractionOfSubject`).
    pub fn eval<F>(&self, resolve_leaf: &mut F) -> Result<i32, Error>
    where
        F: FnMut(&Self) -> Result<i32, Error>,
    {
        match self {
            Self::Fixed(value) => Ok(*value),
            Self::Adjusted { expr, arithmetic } => {
                let inner = expr.eval(resolve_leaf)?;
                arithmetic.apply(inner)
            }
            Self::SourceStat { .. }
            | Self::PublicQuery { .. }
            | Self::Captured(_)
            | Self::FractionOfSubject { .. }
            | Self::ContextPlayerQuery { .. }
            | Self::TargetPlayerBattlefieldCount { .. }
            | Self::OpponentLifeLoss(_) => resolve_leaf(self),
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ConditionSubject {
    Source,
    Recipient,
    SourceAttachment,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CastOriginFilter {
    Graveyard,
    Exile,
    Nonhand,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum HandCountComparison {
    AtLeast,
    AtMost,
    Equal,
}

/// Predicate over spells cast during the immediately preceding turn.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PreviousTurnSpellMode {
    NoSpells,
    OnePlayerTwoOrMore,
}

/// Ordering comparison for numeric creature characteristic checks.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum NumericComparison {
    AtLeast,
    AtMost,
}

/// Reduction applied to creature power/toughness aggregates in `PublicCondition`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PowerAggregateReduction {
    Sum,
    DistinctCount,
}

/// Public per-player metric used by `unique_player_maximum` intervening checks
/// (strictly greater than every other in-game player's value).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum PlayerMaximumMetric {
    Life,
    HandCount,
    CreatureCount,
    Subtype { subtype: String },
}

/// Validates normalized lowercase creature subtype names for `PlayerMaximumMetric::Subtype`.
pub fn is_valid_player_maximum_subtype(subtype: &str) -> bool {
    !subtype.is_empty()
        && subtype.len() <= 64
        && subtype
            .bytes()
            .all(|byte| byte.is_ascii_lowercase() || byte == b'-')
}

/// Public per-player metric used by `opponent_has_greater_metric` intervening checks
/// (strictly greater than the controller's value).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum OpponentGreaterMetric {
    Life,
    CreatureCount,
}

/// Validates a non-empty trimmed card name for `PublicCondition::ControllerHasOtherNamedCreature`.
pub fn is_valid_card_name(name: &str) -> bool {
    !name.is_empty() && name.len() <= 128 && name.trim() == name
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum PublicCondition {
    ControllerCreatedTokenThisTurn,
    ControllerCompletedDungeon,
    SourceCaseSolved,
    ControllerAttackedWithTwoDistinctCreatures,
    CurrentCombatAfterBlockers,
    FirstCombatBeforeDamage,
    ControlledCreatureCounterTotalAtLeast {
        minimum: u32,
    },
    OpponentHasEmptyHand,
    ControllerUnlockedRoomDoorsAtLeast {
        minimum: u32,
    },
    OpponentHasLargerHand,
    AnyLibraryCountAtMost {
        maximum: u16,
    },
    AnyGraveyardCountAtLeast {
        minimum: u16,
    },
    AnyHandCountAtMost {
        maximum: u16,
    },
    OpponentGraveyardCountAtLeast {
        minimum: u16,
    },
    OpponentLandCountAtLeast {
        minimum: u16,
    },
    Not {
        condition: Box<PublicCondition>,
    },
    ControllerAttackedThisTurn,
    ControllerHasLargestHand,
    ControllerPutPlusOneOnRecipientThisTurn,
    ControllerPutPlusOneOnSourceThisTurn,
    ControlledSubtypeEnteredThisTurn {
        subtype: String,
    },
    ObjectMatches {
        subject: ConditionSubject,
        predicate: ObjectPredicate,
    },
    QuantityAtLeast {
        subject: ConditionSubject,
        quantity: QueryQuantity,
        minimum: i32,
    },
    QuantityAtMost {
        quantity: QueryQuantity,
        maximum: i32,
    },
    SourceCounterAtLeast {
        counter: CounterKind,
        minimum: u32,
    },
    SourceTotalCountersAtLeast {
        minimum: u32,
    },
    ControllerControlsOwnCommander,
    ControllerTurn,
    OtherTurn,
    OpponentPoisonAtLeast {
        minimum: u32,
    },
    ControllerHasCitysBlessing,
    ControllerMaxSpeed,
    SourceRenowned,
    SourceEnteredThisTurn,
    ControllerIsMonarch,
    ControllerLifeAtLeast {
        minimum: i32,
    },
    ControllerLifeAtMost {
        maximum: i32,
    },
    OpponentLifeAtMost {
        maximum: i32,
    },
    AllPlayersLifeAtMost {
        maximum: i32,
    },
    ControllerGraveyardReceivedPermanentTypeThisTurn {
        card_type: CardType,
    },
    ControllerControlsGreatestCreatureStat {
        stat: EffectiveStat,
    },
    All {
        conditions: Vec<PublicCondition>,
    },
    Any {
        conditions: Vec<PublicCondition>,
    },
    UpkeepParticipantHandCount {
        comparison: HandCountComparison,
        threshold: i32,
    },
    ControllerControlsDistinctCreaturePowersAtLeast {
        minimum: u32,
    },
    ManaSpentAtLeast {
        mana_type: crate::ManaColor,
        minimum: u32,
    },
    CastDuringOwnMainPhase,
    CastFromOrigin {
        origin: CastOriginFilter,
    },
    PaidSacrificeCharacteristic {
        subject: String,
        r#trait: String,
        #[serde(default)]
        suspected: bool,
    },
    DeclaredCastCost {
        cost_kind: String,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        instance_id: Option<String>,
    },
    AbilityResolutionOrdinal {
        ordinal: u32,
    },
    ControllerLostLifePreviousTurn,
    PreviousTurnSpellCondition {
        mode: PreviousTurnSpellMode,
    },
    ControllerCreatureNumericExists {
        characteristic: EffectiveStat,
        comparison: NumericComparison,
        value: i32,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        exclude_source: bool,
    },
    PublicPowerAggregateAtLeast {
        characteristic: EffectiveStat,
        reduction: PowerAggregateReduction,
        minimum: i32,
    },
    SourceAttackedThisTurn,
    SourceAttackedBattleThisTurn,
    ControllerAttackedWithDistinctCreaturesAtLeast {
        minimum: u32,
    },
    ControllerAttackedWithSubtypeAtLeast {
        subtype: String,
        minimum: u32,
    },
    PermanentColorIsMostCommon {
        color: ManaColor,
    },
    ControllerMoreLifeThanOpponent,
    UniquePlayerMaximum {
        metric: PlayerMaximumMetric,
    },
    IsNight,
    TargetMatches {
        slot: u8,
        predicate: ObjectPredicate,
    },
    TargetEnteredThisTurn {
        slot: u8,
    },
    TargetCharacteristicAtMost {
        slot: u8,
        characteristic: PaidObjectCharacteristic,
        maximum: i32,
    },
    OriginalTargetControllerEqualsResolver {
        slot: u8,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        optional: bool,
    },
    ControllerDevotionAtLeastLibrarySize {
        color: ManaColor,
    },
    SourceDealtDamageToOpponentThisTurn {
        #[serde(default)]
        require_combat: bool,
    },
    SourceEnteredBeforeThisTurn,
    ControllerLifeAboveStartingAtLeast {
        minimum: i32,
    },
    OpponentIsMonarch,
    AnyOpponentCreatureCountAtLeast {
        minimum: i32,
    },
    SourceReceivedCounterThisTurn,
    ControllerPutPlusOneOnCreatureThisTurn,
    OtherCreatureEnteredThisTurnAtLeast {
        minimum: i32,
    },
    ControlsGreatestManaValueArtifact,
    ControlsEachGreatestPowerCreature,
    OtherPermanentSubtypeEnteredThisTurn {
        subtype: String,
    },
    OtherPermanentSubtypeDiedThisTurn {
        subtype: String,
    },
    ArtifactSubtypeSacrificedThisTurn {
        subtype: String,
    },
    ControllerBelowStartingLife,
    ControllerAtOrBelowHalfStartingLife,
    OpponentHasGreaterMetric {
        metric: OpponentGreaterMetric,
    },
    ControllerLargestCreatureTypeGroup {
        minimum: u32,
    },
    NamedEquipmentOnControlledCreature {
        name: String,
    },
    ControllerHasOtherNamedCreature {
        name: String,
    },
    AttachedControllerHasOtherCreature {
        required: bool,
    },
    AttachedCreatureHasGreatestPower,
    NoCurrentMonarch,
    ControllerLacksRingBearer,
    ControllerHasTheInitiative,
    SourceSiegeModeEquals {
        mode: SiegeMode,
    },
    ActivePlayerControlsMoreOfTypeThanController {
        card_type: CardType,
    },
}

impl PublicCondition {
    pub fn validate_for_effect(&self) -> Result<(), Error> {
        if self.is_controlled_flying_creature_threshold()
            && let Self::QuantityAtLeast { quantity, .. } = self
        {
            return quantity.validate();
        }
        self.validate()
    }

    pub fn is_controlled_flying_creature_threshold(&self) -> bool {
        use super::{ControllerRelation, Keyword};
        matches!(self, Self::QuantityAtLeast {
            subject: ConditionSubject::Source, quantity, minimum: 1,
        } if *quantity == QueryQuantity {
            domain: QueryDomain::Battlefield, reduction: QueryReduction::Count,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                controller: ControllerRelation::ContextController,
                keywords_all: vec![Keyword::Flying], ..ObjectPredicate::default()
            },
        })
    }

    pub fn requires_v6(&self) -> bool {
        match self {
            Self::ControllerPutPlusOneOnCreatureThisTurn => true,
            Self::ControllerCompletedDungeon
            | Self::SourceCaseSolved
            | Self::ControllerAttackedWithTwoDistinctCreatures
            | Self::CurrentCombatAfterBlockers
            | Self::FirstCombatBeforeDamage
            | Self::ControlledCreatureCounterTotalAtLeast { .. }
            | Self::OpponentHasEmptyHand
            | Self::ControllerUnlockedRoomDoorsAtLeast { .. }
            | Self::OpponentHasLargerHand
            | Self::AnyLibraryCountAtMost { .. }
            | Self::AnyGraveyardCountAtLeast { .. }
            | Self::AnyHandCountAtMost { .. }
            | Self::OpponentGraveyardCountAtLeast { .. }
            | Self::OpponentLandCountAtLeast { .. }
            | Self::Not { .. } => true,
            Self::QuantityAtLeast { quantity, .. } => quantity.requires_v6(),
            Self::SourceCounterAtLeast { counter, .. } => counter_requires_v6(*counter),
            Self::ObjectMatches { predicate, .. } => predicate.requires_v6(),
            Self::ControllerControlsOwnCommander | Self::ControllerCreatedTokenThisTurn => false,
            Self::All { .. }
            | Self::Any { .. }
            | Self::QuantityAtMost { .. }
            | Self::ControllerTurn
            | Self::OtherTurn
            | Self::OpponentPoisonAtLeast { .. }
            | Self::ControllerHasCitysBlessing
            | Self::ControllerMaxSpeed
            | Self::SourceRenowned
            | Self::SourceEnteredThisTurn
            | Self::ControllerIsMonarch
            | Self::ControllerLifeAtLeast { .. }
            | Self::ControllerLifeAtMost { .. }
            | Self::OpponentLifeAtMost { .. }
            | Self::AllPlayersLifeAtMost { .. }
            | Self::ControllerGraveyardReceivedPermanentTypeThisTurn { .. }
            | Self::ControllerControlsGreatestCreatureStat { .. }
            | Self::ControllerAttackedThisTurn
            | Self::ControllerHasLargestHand
            | Self::ControllerPutPlusOneOnSourceThisTurn
            | Self::ControllerPutPlusOneOnRecipientThisTurn
            | Self::ControlledSubtypeEnteredThisTurn { .. }
            | Self::SourceTotalCountersAtLeast { .. }
            | Self::UpkeepParticipantHandCount { .. }
            | Self::ControllerControlsDistinctCreaturePowersAtLeast { .. }
            | Self::ManaSpentAtLeast { .. }
            | Self::CastDuringOwnMainPhase
            | Self::CastFromOrigin { .. }
            | Self::PaidSacrificeCharacteristic { .. }
            | Self::DeclaredCastCost { .. }
            | Self::AbilityResolutionOrdinal { .. }
            | Self::ControllerLostLifePreviousTurn
            | Self::PreviousTurnSpellCondition { .. }
            | Self::ControllerCreatureNumericExists { .. }
            | Self::PublicPowerAggregateAtLeast { .. }
            | Self::SourceAttackedThisTurn
            | Self::SourceAttackedBattleThisTurn
            | Self::ControllerAttackedWithDistinctCreaturesAtLeast { .. }
            | Self::ControllerAttackedWithSubtypeAtLeast { .. }
            | Self::PermanentColorIsMostCommon { .. }
            | Self::ControllerMoreLifeThanOpponent
            | Self::UniquePlayerMaximum { .. }
            | Self::IsNight
            | Self::TargetMatches { .. }
            | Self::TargetEnteredThisTurn { .. }
            | Self::TargetCharacteristicAtMost { .. }
            | Self::OriginalTargetControllerEqualsResolver { .. }
            | Self::ControllerDevotionAtLeastLibrarySize { .. }
            | Self::SourceDealtDamageToOpponentThisTurn { .. }
            | Self::SourceEnteredBeforeThisTurn
            | Self::ControllerLifeAboveStartingAtLeast { .. }
            | Self::OpponentIsMonarch
            | Self::AnyOpponentCreatureCountAtLeast { .. }
            | Self::SourceReceivedCounterThisTurn
            | Self::OtherCreatureEnteredThisTurnAtLeast { .. }
            | Self::ControlsGreatestManaValueArtifact
            | Self::ControlsEachGreatestPowerCreature
            | Self::OtherPermanentSubtypeEnteredThisTurn { .. }
            | Self::OtherPermanentSubtypeDiedThisTurn { .. }
            | Self::ArtifactSubtypeSacrificedThisTurn { .. }
            | Self::ControllerBelowStartingLife
            | Self::ControllerAtOrBelowHalfStartingLife
            | Self::OpponentHasGreaterMetric { .. }
            | Self::ControllerLargestCreatureTypeGroup { .. }
            | Self::NamedEquipmentOnControlledCreature { .. }
            | Self::ControllerHasOtherNamedCreature { .. }
            | Self::AttachedControllerHasOtherCreature { .. }
            | Self::AttachedCreatureHasGreatestPower
            | Self::NoCurrentMonarch
            | Self::ControllerLacksRingBearer
            | Self::ControllerHasTheInitiative
            | Self::SourceSiegeModeEquals { .. }
            | Self::ActivePlayerControlsMoreOfTypeThanController { .. } => true,
        }
    }

    pub fn requires_v4(&self) -> bool {
        match self {
            Self::ControllerPutPlusOneOnCreatureThisTurn => false,
            Self::ControllerCompletedDungeon
            | Self::SourceCaseSolved
            | Self::ControllerAttackedWithTwoDistinctCreatures
            | Self::CurrentCombatAfterBlockers
            | Self::FirstCombatBeforeDamage
            | Self::ControlledCreatureCounterTotalAtLeast { .. }
            | Self::OpponentHasEmptyHand
            | Self::ControllerUnlockedRoomDoorsAtLeast { .. }
            | Self::OpponentHasLargerHand
            | Self::AnyLibraryCountAtMost { .. }
            | Self::AnyGraveyardCountAtLeast { .. }
            | Self::AnyHandCountAtMost { .. }
            | Self::OpponentGraveyardCountAtLeast { .. }
            | Self::OpponentLandCountAtLeast { .. } => false,
            Self::Not { condition } => condition.requires_v4(),
            Self::SourceCounterAtLeast { .. } | Self::ControllerControlsOwnCommander => true,
            Self::QuantityAtLeast { quantity, .. } | Self::QuantityAtMost { quantity, .. } => {
                quantity.requires_v4()
            }
            Self::ObjectMatches { predicate, .. } => predicate.requires_v4(),
            Self::All { conditions } | Self::Any { conditions } => {
                conditions.iter().any(Self::requires_v4)
            }
            Self::ControllerCreatedTokenThisTurn
            | Self::ControllerAttackedThisTurn
            | Self::ControllerHasLargestHand
            | Self::ControllerPutPlusOneOnSourceThisTurn
            | Self::ControllerPutPlusOneOnRecipientThisTurn
            | Self::ControlledSubtypeEnteredThisTurn { .. }
            | Self::ControllerTurn
            | Self::OtherTurn
            | Self::OpponentPoisonAtLeast { .. }
            | Self::ControllerHasCitysBlessing
            | Self::ControllerMaxSpeed
            | Self::SourceRenowned
            | Self::SourceEnteredThisTurn
            | Self::ControllerIsMonarch
            | Self::ControllerLifeAtLeast { .. }
            | Self::ControllerLifeAtMost { .. }
            | Self::OpponentLifeAtMost { .. }
            | Self::AllPlayersLifeAtMost { .. }
            | Self::ControllerGraveyardReceivedPermanentTypeThisTurn { .. }
            | Self::ControllerControlsGreatestCreatureStat { .. }
            | Self::SourceTotalCountersAtLeast { .. }
            | Self::UpkeepParticipantHandCount { .. }
            | Self::ControllerControlsDistinctCreaturePowersAtLeast { .. }
            | Self::ManaSpentAtLeast { .. }
            | Self::CastDuringOwnMainPhase
            | Self::CastFromOrigin { .. }
            | Self::PaidSacrificeCharacteristic { .. }
            | Self::DeclaredCastCost { .. }
            | Self::AbilityResolutionOrdinal { .. }
            | Self::ControllerLostLifePreviousTurn
            | Self::PreviousTurnSpellCondition { .. }
            | Self::ControllerCreatureNumericExists { .. }
            | Self::PublicPowerAggregateAtLeast { .. }
            | Self::SourceAttackedThisTurn
            | Self::SourceAttackedBattleThisTurn
            | Self::ControllerAttackedWithDistinctCreaturesAtLeast { .. }
            | Self::ControllerAttackedWithSubtypeAtLeast { .. }
            | Self::PermanentColorIsMostCommon { .. }
            | Self::ControllerMoreLifeThanOpponent
            | Self::UniquePlayerMaximum { .. }
            | Self::IsNight
            | Self::TargetMatches { .. }
            | Self::TargetEnteredThisTurn { .. }
            | Self::TargetCharacteristicAtMost { .. }
            | Self::OriginalTargetControllerEqualsResolver { .. }
            | Self::ControllerDevotionAtLeastLibrarySize { .. }
            | Self::SourceDealtDamageToOpponentThisTurn { .. }
            | Self::SourceEnteredBeforeThisTurn
            | Self::ControllerLifeAboveStartingAtLeast { .. }
            | Self::OpponentIsMonarch
            | Self::AnyOpponentCreatureCountAtLeast { .. }
            | Self::SourceReceivedCounterThisTurn
            | Self::OtherCreatureEnteredThisTurnAtLeast { .. }
            | Self::ControlsGreatestManaValueArtifact
            | Self::ControlsEachGreatestPowerCreature
            | Self::OtherPermanentSubtypeEnteredThisTurn { .. }
            | Self::OtherPermanentSubtypeDiedThisTurn { .. }
            | Self::ArtifactSubtypeSacrificedThisTurn { .. }
            | Self::ControllerBelowStartingLife
            | Self::ControllerAtOrBelowHalfStartingLife
            | Self::OpponentHasGreaterMetric { .. }
            | Self::ControllerLargestCreatureTypeGroup { .. }
            | Self::NamedEquipmentOnControlledCreature { .. }
            | Self::ControllerHasOtherNamedCreature { .. }
            | Self::AttachedControllerHasOtherCreature { .. }
            | Self::AttachedCreatureHasGreatestPower
            | Self::NoCurrentMonarch
            | Self::ControllerLacksRingBearer
            | Self::ControllerHasTheInitiative
            | Self::SourceSiegeModeEquals { .. }
            | Self::ActivePlayerControlsMoreOfTypeThanController { .. } => false,
        }
    }

    pub fn requires_v5(&self) -> bool {
        match self {
            Self::ControllerPutPlusOneOnCreatureThisTurn => false,
            Self::ControllerCompletedDungeon
            | Self::SourceCaseSolved
            | Self::ControllerAttackedWithTwoDistinctCreatures
            | Self::CurrentCombatAfterBlockers
            | Self::FirstCombatBeforeDamage
            | Self::ControlledCreatureCounterTotalAtLeast { .. }
            | Self::OpponentHasEmptyHand
            | Self::ControllerUnlockedRoomDoorsAtLeast { .. }
            | Self::OpponentHasLargerHand
            | Self::AnyLibraryCountAtMost { .. }
            | Self::AnyGraveyardCountAtLeast { .. }
            | Self::AnyHandCountAtMost { .. }
            | Self::OpponentGraveyardCountAtLeast { .. }
            | Self::OpponentLandCountAtLeast { .. } => false,
            Self::Not { condition } => condition.requires_v5(),
            Self::ControllerCreatedTokenThisTurn => true,
            Self::QuantityAtLeast { quantity, .. } | Self::QuantityAtMost { quantity, .. } => {
                quantity.requires_v5()
            }
            Self::ObjectMatches { predicate, .. } => predicate.requires_v5(),
            Self::SourceCounterAtLeast { counter, .. } => *counter == CounterKind::Page,
            Self::All { conditions } | Self::Any { conditions } => {
                conditions.iter().any(Self::requires_v5)
            }
            Self::ControllerControlsOwnCommander
            | Self::ControllerAttackedThisTurn
            | Self::ControllerHasLargestHand
            | Self::ControllerPutPlusOneOnSourceThisTurn
            | Self::ControllerPutPlusOneOnRecipientThisTurn
            | Self::ControlledSubtypeEnteredThisTurn { .. }
            | Self::ControllerTurn
            | Self::OtherTurn
            | Self::OpponentPoisonAtLeast { .. }
            | Self::ControllerHasCitysBlessing
            | Self::ControllerMaxSpeed
            | Self::SourceRenowned
            | Self::SourceEnteredThisTurn
            | Self::ControllerIsMonarch
            | Self::ControllerLifeAtLeast { .. }
            | Self::ControllerLifeAtMost { .. }
            | Self::OpponentLifeAtMost { .. }
            | Self::AllPlayersLifeAtMost { .. }
            | Self::ControllerGraveyardReceivedPermanentTypeThisTurn { .. }
            | Self::ControllerControlsGreatestCreatureStat { .. }
            | Self::SourceTotalCountersAtLeast { .. }
            | Self::UpkeepParticipantHandCount { .. }
            | Self::ControllerControlsDistinctCreaturePowersAtLeast { .. }
            | Self::ManaSpentAtLeast { .. }
            | Self::CastDuringOwnMainPhase
            | Self::CastFromOrigin { .. }
            | Self::PaidSacrificeCharacteristic { .. }
            | Self::DeclaredCastCost { .. }
            | Self::AbilityResolutionOrdinal { .. }
            | Self::ControllerLostLifePreviousTurn
            | Self::PreviousTurnSpellCondition { .. }
            | Self::ControllerCreatureNumericExists { .. }
            | Self::PublicPowerAggregateAtLeast { .. }
            | Self::SourceAttackedThisTurn
            | Self::SourceAttackedBattleThisTurn
            | Self::ControllerAttackedWithDistinctCreaturesAtLeast { .. }
            | Self::ControllerAttackedWithSubtypeAtLeast { .. }
            | Self::PermanentColorIsMostCommon { .. }
            | Self::ControllerMoreLifeThanOpponent
            | Self::UniquePlayerMaximum { .. }
            | Self::IsNight
            | Self::TargetMatches { .. }
            | Self::TargetEnteredThisTurn { .. }
            | Self::TargetCharacteristicAtMost { .. }
            | Self::OriginalTargetControllerEqualsResolver { .. }
            | Self::ControllerDevotionAtLeastLibrarySize { .. }
            | Self::SourceDealtDamageToOpponentThisTurn { .. }
            | Self::SourceEnteredBeforeThisTurn
            | Self::ControllerLifeAboveStartingAtLeast { .. }
            | Self::OpponentIsMonarch
            | Self::AnyOpponentCreatureCountAtLeast { .. }
            | Self::SourceReceivedCounterThisTurn
            | Self::OtherCreatureEnteredThisTurnAtLeast { .. }
            | Self::ControlsGreatestManaValueArtifact
            | Self::ControlsEachGreatestPowerCreature
            | Self::OtherPermanentSubtypeEnteredThisTurn { .. }
            | Self::OtherPermanentSubtypeDiedThisTurn { .. }
            | Self::ArtifactSubtypeSacrificedThisTurn { .. }
            | Self::ControllerBelowStartingLife
            | Self::ControllerAtOrBelowHalfStartingLife
            | Self::OpponentHasGreaterMetric { .. }
            | Self::ControllerLargestCreatureTypeGroup { .. }
            | Self::NamedEquipmentOnControlledCreature { .. }
            | Self::ControllerHasOtherNamedCreature { .. }
            | Self::AttachedControllerHasOtherCreature { .. }
            | Self::AttachedCreatureHasGreatestPower
            | Self::NoCurrentMonarch
            | Self::ControllerLacksRingBearer
            | Self::ControllerHasTheInitiative
            | Self::SourceSiegeModeEquals { .. }
            | Self::ActivePlayerControlsMoreOfTypeThanController { .. } => false,
        }
    }

    fn validate_depth(&self, depth: usize) -> Result<(), Error> {
        if depth > MAX_PUBLIC_CONDITION_DEPTH {
            return Err(unsupported(
                "public condition exceeds maximum nesting depth",
            ));
        }
        match self {
            Self::ControllerAttackedWithSubtypeAtLeast { subtype, minimum }
                if *minimum == 0
                    || !is_valid_player_maximum_subtype(subtype)
                    || crate::subtypes::CREATURE_SUBTYPES
                        .binary_search(&subtype.as_str())
                        .is_err() =>
            {
                return Err(unsupported(
                    "declared subtype attack history requires a creature type and positive threshold",
                ));
            }
            Self::ControllerUnlockedRoomDoorsAtLeast { minimum: 0 }
            | Self::ControllerAttackedWithDistinctCreaturesAtLeast { minimum: 0 }
            | Self::ControlledCreatureCounterTotalAtLeast { minimum: 0 } => {
                return Err(unsupported("public count threshold must be positive"));
            }
            Self::ControllerPutPlusOneOnCreatureThisTurn => {}
            Self::SourceCaseSolved => {
                return Err(unsupported(
                    "solved Case condition requires its exact static role",
                ));
            }
            Self::ControllerCompletedDungeon
            | Self::ControllerAttackedWithTwoDistinctCreatures
            | Self::CurrentCombatAfterBlockers
            | Self::FirstCombatBeforeDamage
            | Self::ControlledCreatureCounterTotalAtLeast { .. }
            | Self::OpponentHasEmptyHand
            | Self::ControllerUnlockedRoomDoorsAtLeast { .. }
            | Self::OpponentHasLargerHand
            | Self::AnyLibraryCountAtMost { .. }
            | Self::AnyGraveyardCountAtLeast { .. }
            | Self::AnyHandCountAtMost { .. }
            | Self::OpponentGraveyardCountAtLeast { .. }
            | Self::OpponentLandCountAtLeast { .. } => {}
            Self::Not { condition } => condition.validate_depth(depth + 1)?,
            Self::ObjectMatches { predicate, .. } => {
                validate_stable_battlefield_predicate(predicate)?;
            }
            Self::QuantityAtLeast {
                subject,
                quantity,
                minimum,
            } => {
                quantity.validate_stable()?;
                if *minimum < 0
                    || (*subject == ConditionSubject::Recipient
                        && quantity.domain != QueryDomain::AttachedToSource)
                    || *subject == ConditionSubject::SourceAttachment
                {
                    return Err(unsupported("unrepresented public quantity condition"));
                }
            }
            Self::QuantityAtMost { quantity, maximum } => {
                quantity.validate_stable()?;
                if *maximum < 0 {
                    return Err(unsupported("unrepresented public quantity condition"));
                }
            }
            Self::SourceCounterAtLeast { minimum: 0, .. } => {
                return Err(unsupported("source counter threshold must be positive"));
            }
            Self::SourceTotalCountersAtLeast { minimum: 0 } => {
                return Err(unsupported(
                    "source total counter threshold must be positive",
                ));
            }
            Self::OpponentPoisonAtLeast { minimum: 0 } => {
                return Err(unsupported("opponent poison threshold must be positive"));
            }
            Self::ManaSpentAtLeast { minimum: 0, .. } => {
                return Err(unsupported("mana spent threshold must be positive"));
            }
            Self::ControllerControlsDistinctCreaturePowersAtLeast { minimum: 0 } => {
                return Err(unsupported("distinct power threshold must be positive"));
            }
            Self::PaidSacrificeCharacteristic { subject, .. } if subject.is_empty() => {
                return Err(unsupported("paid sacrifice subject cannot be empty"));
            }
            Self::DeclaredCastCost { cost_kind, .. } if cost_kind.is_empty() => {
                return Err(unsupported("declared cast cost kind cannot be empty"));
            }
            Self::AbilityResolutionOrdinal { ordinal: 0 } => {
                return Err(unsupported("ability resolution ordinal must be positive"));
            }
            Self::ControllerCreatureNumericExists { value, .. } if *value < 0 => {
                return Err(unsupported(
                    "controller creature numeric threshold must be non-negative",
                ));
            }
            Self::PublicPowerAggregateAtLeast { minimum, .. } if *minimum <= 0 => {
                return Err(unsupported("power aggregate threshold must be positive"));
            }
            Self::PermanentColorIsMostCommon {
                color: ManaColor::Colorless,
            } => {
                return Err(unsupported(
                    "most common color condition requires an actual color",
                ));
            }
            Self::ControlledSubtypeEnteredThisTurn { subtype }
                if !is_valid_player_maximum_subtype(subtype) =>
            {
                return Err(unsupported("invalid controlled entry subtype"));
            }
            Self::UniquePlayerMaximum {
                metric: PlayerMaximumMetric::Subtype { subtype },
            } if !is_valid_player_maximum_subtype(subtype) => {
                return Err(unsupported(
                    "unique player maximum subtype must be a normalized lowercase name",
                ));
            }
            Self::TargetMatches { predicate, .. } => {
                predicate.validate()?;
                if predicate.zones.as_slice() != [Zone::Battlefield] {
                    return Err(unsupported(
                        "target condition predicate requires battlefield zone",
                    ));
                }
            }
            Self::TargetCharacteristicAtMost {
                characteristic: PaidObjectCharacteristic::ManaValue,
                maximum,
                ..
            } if *maximum < 0 => {
                return Err(unsupported(
                    "target mana value threshold must be non-negative",
                ));
            }
            Self::ControllerDevotionAtLeastLibrarySize { color } => {
                if *color == ManaColor::Colorless {
                    return Err(unsupported(
                        "devotion-to-library-size condition requires an actual color",
                    ));
                }
            }
            Self::All { conditions } | Self::Any { conditions } => {
                if conditions.is_empty() {
                    return Err(unsupported("compound public condition cannot be empty"));
                }
                if conditions.len() > MAX_PUBLIC_CONDITION_CHILDREN {
                    return Err(unsupported(
                        "compound public condition exceeds maximum branch count",
                    ));
                }
                for child in conditions {
                    child.validate_depth(depth + 1)?;
                }
            }
            Self::SourceCounterAtLeast { .. }
            | Self::SourceTotalCountersAtLeast { .. }
            | Self::ControllerControlsOwnCommander
            | Self::ControllerCreatedTokenThisTurn
            | Self::ControllerAttackedThisTurn
            | Self::ControllerHasLargestHand
            | Self::ControllerPutPlusOneOnSourceThisTurn
            | Self::ControllerPutPlusOneOnRecipientThisTurn
            | Self::ControlledSubtypeEnteredThisTurn { .. }
            | Self::ControllerTurn
            | Self::OtherTurn
            | Self::OpponentPoisonAtLeast { .. }
            | Self::ControllerHasCitysBlessing
            | Self::ControllerMaxSpeed
            | Self::SourceRenowned
            | Self::SourceEnteredThisTurn
            | Self::ControllerIsMonarch
            | Self::ControllerLifeAtLeast { .. }
            | Self::ControllerLifeAtMost { .. }
            | Self::OpponentLifeAtMost { .. }
            | Self::AllPlayersLifeAtMost { .. }
            | Self::ControllerGraveyardReceivedPermanentTypeThisTurn { .. }
            | Self::ControllerControlsGreatestCreatureStat { .. }
            | Self::UpkeepParticipantHandCount { .. }
            | Self::ControllerControlsDistinctCreaturePowersAtLeast { .. }
            | Self::ManaSpentAtLeast { .. }
            | Self::CastDuringOwnMainPhase
            | Self::CastFromOrigin { .. }
            | Self::PaidSacrificeCharacteristic { .. }
            | Self::DeclaredCastCost { .. }
            | Self::AbilityResolutionOrdinal { .. }
            | Self::ControllerLostLifePreviousTurn
            | Self::PreviousTurnSpellCondition { .. }
            | Self::ControllerCreatureNumericExists { .. }
            | Self::PublicPowerAggregateAtLeast { .. }
            | Self::SourceAttackedThisTurn
            | Self::SourceAttackedBattleThisTurn
            | Self::ControllerAttackedWithDistinctCreaturesAtLeast { .. }
            | Self::ControllerAttackedWithSubtypeAtLeast { .. }
            | Self::PermanentColorIsMostCommon { .. }
            | Self::ControllerMoreLifeThanOpponent
            | Self::UniquePlayerMaximum { .. }
            | Self::IsNight
            | Self::TargetEnteredThisTurn { .. }
            | Self::TargetCharacteristicAtMost { .. }
            | Self::OriginalTargetControllerEqualsResolver { .. }
            | Self::SourceDealtDamageToOpponentThisTurn { .. }
            | Self::SourceEnteredBeforeThisTurn
            | Self::ControllerLifeAboveStartingAtLeast { .. }
            | Self::OpponentIsMonarch
            | Self::SourceReceivedCounterThisTurn
            | Self::ControlsGreatestManaValueArtifact
            | Self::ControlsEachGreatestPowerCreature
            | Self::ControllerBelowStartingLife
            | Self::ControllerAtOrBelowHalfStartingLife
            | Self::OpponentHasGreaterMetric { .. }
            | Self::AttachedControllerHasOtherCreature { .. }
            | Self::AttachedCreatureHasGreatestPower
            | Self::NoCurrentMonarch
            | Self::ControllerLacksRingBearer
            | Self::ControllerHasTheInitiative
            | Self::SourceSiegeModeEquals { .. }
            | Self::ActivePlayerControlsMoreOfTypeThanController { .. } => {}
            Self::ControllerLargestCreatureTypeGroup { minimum: 0 } => {
                return Err(unsupported(
                    "creature type group threshold must be positive",
                ));
            }
            Self::ControllerLargestCreatureTypeGroup { .. } => {}
            Self::NamedEquipmentOnControlledCreature { name } => {
                if !is_valid_card_name(name) || name.chars().any(char::is_control) {
                    return Err(unsupported("invalid Equipment name"));
                }
            }
            Self::ControllerHasOtherNamedCreature { name } => {
                if !is_valid_card_name(name) {
                    return Err(unsupported(
                        "named creature condition requires a non-empty trimmed name",
                    ));
                }
            }
            Self::AnyOpponentCreatureCountAtLeast { minimum }
            | Self::OtherCreatureEnteredThisTurnAtLeast { minimum } => {
                if *minimum < 0 {
                    return Err(unsupported(
                        "public condition count threshold must be non-negative",
                    ));
                }
            }
            Self::OtherPermanentSubtypeEnteredThisTurn { subtype }
            | Self::OtherPermanentSubtypeDiedThisTurn { subtype }
            | Self::ArtifactSubtypeSacrificedThisTurn { subtype } => {
                if !is_valid_player_maximum_subtype(subtype) {
                    return Err(unsupported(
                        "public condition subtype must be a normalized lowercase name",
                    ));
                }
            }
        }
        Ok(())
    }

    pub fn validate(&self) -> Result<(), Error> {
        self.validate_depth(0)
    }

    pub fn validate_stable(&self) -> Result<(), Error> {
        self.validate()
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DefinedStat {
    pub characteristic: EffectiveStat,
    pub quantity: QueryQuantity,
    #[serde(default, skip_serializing_if = "is_zero")]
    pub offset: i32,
}

impl DefinedStat {
    /// These are the only additive forms admitted for characteristic definitions.
    /// Keep ordinary sum queries independent of the stricter stat-domain contract.
    fn valid_definition_sum(terms: &[QueryQuantity], offset: i32) -> bool {
        use super::ControllerRelation;
        let [first, second] = terms else { return false };
        if first.reduction != QueryReduction::Count || second.reduction != QueryReduction::Count {
            return false;
        }
        if first.domain
            == (QueryDomain::SourceCounter {
                counter: CounterKind::Age,
            })
        {
            return first == second && offset == 1;
        }
        if offset != 0 || first.domain != QueryDomain::Battlefield {
            return false;
        }
        let subtype = |zone, controller, name: &str| ObjectPredicate {
            zones: vec![zone],
            controller,
            subtypes_all: vec![name.to_string()],
            token: (zone == Zone::Graveyard).then_some(false),
            ..ObjectPredicate::default()
        };
        let controlled = ControllerRelation::ContextController;
        let any = ControllerRelation::Any;
        if second.domain == QueryDomain::Battlefield {
            let mut forest = subtype(Zone::Battlefield, controlled, "forest");
            forest.types_all = vec![CardType::Land];
            return first.predicate == forest
                && second.predicate == subtype(Zone::Battlefield, controlled, "treefolk");
        }
        let (controller, name) = match second.domain {
            QueryDomain::Graveyard {
                scope: ZoneScope::AllPlayers,
            } => (any, "zombie"),
            QueryDomain::Graveyard {
                scope: ZoneScope::Controller,
            } => (controlled, "elf"),
            _ => return false,
        };
        first.predicate == subtype(Zone::Battlefield, controller, name)
            && second.predicate == subtype(Zone::Graveyard, any, name)
    }

    pub fn doubled_spell_graveyard_count(term: &QueryQuantity) -> bool {
        term.domain
            == (QueryDomain::Graveyard {
                scope: ZoneScope::Controller,
            })
            && term.reduction == QueryReduction::Count
            && term.predicate
                == (ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_any: vec![CardType::Instant, CardType::Sorcery],
                    token: Some(false),
                    ..ObjectPredicate::default()
                })
    }

    pub fn validate(&self) -> Result<(), Error> {
        if let QueryDomain::Sum { terms } = &self.quantity.domain
            && let [left, right] = terms.as_slice()
            && self.offset == 0
            && left == right
            && left.reduction == QueryReduction::Count
            && (left.domain == QueryDomain::ControllerHandCount
                || Self::doubled_spell_graveyard_count(left)
                || (left.domain
                    == (QueryDomain::BasicLandTypes {
                        scope: ZoneScope::Controller,
                    })
                    && left.predicate
                        == (ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Land],
                            ..Default::default()
                        })))
        {
            return self.quantity.validate_stable();
        }
        self.quantity.validate_stable()?;
        if let QueryDomain::Sum { terms } = &self.quantity.domain {
            let spell_zones = self.offset == 0
                && matches!(terms.as_slice(), [exile, graveyard]
                if Self::doubled_spell_graveyard_count(graveyard)
                    && exile.domain == (QueryDomain::Exile { scope: ZoneScope::Controller })
                    && exile.reduction == QueryReduction::Count
                    && exile.predicate == ObjectPredicate {
                        zones: vec![Zone::Exile], ..graveyard.predicate.clone()
                    });
            return if spell_zones || Self::valid_definition_sum(terms, self.offset) {
                Ok(())
            } else {
                Err(unsupported(
                    "unsupported additive characteristic definition",
                ))
            };
        }
        if matches!(
            self.quantity.domain,
            QueryDomain::SourceCounter {
                counter: CounterKind::Time | CounterKind::Fade
            }
        ) && self.offset == 0
        {
            return Ok(());
        }
        if matches!(
            self.quantity.domain,
            QueryDomain::ControllerLifeTotal | QueryDomain::OpponentCharacteristicValue(_)
        ) && self.offset == 0
        {
            return Ok(());
        }
        if !matches!(
            self.quantity.domain,
            QueryDomain::Battlefield
                | QueryDomain::Graveyard { .. }
                | QueryDomain::Exile { .. }
                | QueryDomain::Hand { .. }
                | QueryDomain::LinkedOpponentDefinition(_)
                | QueryDomain::ControllerHandCount
                | QueryDomain::ControllerExperienceCounters
                | QueryDomain::ControllerDevotion(_)
                | QueryDomain::ControllerDevotionColors(_)
                | QueryDomain::BasicLandTypes { .. }
        ) {
            return Err(unsupported(
                "characteristic definition requires a stable public collection",
            ));
        }
        Ok(())
    }

    pub fn requires_v6(&self) -> bool {
        self.offset != 0 || self.quantity.requires_v6()
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct QuantityModifier {
    pub quantity: QueryQuantity,
    pub power_per: i32,
    pub toughness_per: i32,
}

impl QuantityModifier {
    pub fn validate(&self) -> Result<(), Error> {
        self.quantity.validate_stable()?;
        if self.power_per == 0 && self.toughness_per == 0 {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "quantity modifier changes no stat",
            ));
        }
        Ok(())
    }

    /// Compute the checked `(power_delta, toughness_delta)` for a resolved quantity count.
    pub fn eval(&self, count: i32) -> Result<(i32, i32), Error> {
        self.validate()?;
        let dp = self.power_per.checked_mul(count).ok_or_else(|| {
            Error::new(ErrorCode::InvalidState, "quantity modifier power overflow")
        })?;
        let dt = self.toughness_per.checked_mul(count).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "quantity modifier toughness overflow",
            )
        })?;
        Ok((dp, dt))
    }
}

fn unsupported(detail: &'static str) -> Error {
    Error::new(ErrorCode::UnsupportedCapability, detail)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::counters::CounterKeyword;

    #[test]
    fn source_counter_at_least_version_gating_covers_all_v6_counters() {
        let plus_one = PublicCondition::SourceCounterAtLeast {
            counter: CounterKind::PlusOnePlusOne,
            minimum: 1,
        };
        assert!(plus_one.requires_v4());
        assert!(!plus_one.requires_v5());
        assert!(!plus_one.requires_v6());
        assert!(plus_one.validate().is_ok());

        let page = PublicCondition::SourceCounterAtLeast {
            counter: CounterKind::Page,
            minimum: 2,
        };
        assert!(page.requires_v5());
        assert!(!page.requires_v6());
        assert!(page.validate().is_ok());

        for kind in [
            CounterKind::Shield,
            CounterKind::Stun,
            CounterKind::Loyalty,
            CounterKind::Lore,
            CounterKind::Charge,
            CounterKind::Fate,
            CounterKind::Oil,
            CounterKind::Time,
            CounterKind::Finality,
            CounterKind::Quest,
            CounterKind::Age,
            CounterKind::Verse,
            CounterKind::Storage,
            CounterKind::Ice,
            CounterKind::Blaze,
            CounterKind::Spore,
            CounterKind::Level,
            CounterKind::Defense,
            CounterKind::Keyword(CounterKeyword::Flying),
        ] {
            let cond = PublicCondition::SourceCounterAtLeast {
                counter: kind,
                minimum: 1,
            };
            assert!(cond.requires_v6(), "{kind:?} should require schema-v6");
            assert!(cond.validate().is_ok(), "{kind:?} should validate");
        }

        assert!(
            PublicCondition::SourceCounterAtLeast {
                counter: CounterKind::Loyalty,
                minimum: 0,
            }
            .validate()
            .is_err()
        );
    }

    #[test]
    fn color_set_enforces_unique_actual_colors() {
        let br = ColorSet::from_colors(&[ManaColor::Black, ManaColor::Red]).unwrap();
        assert!(br.is_valid_multi());
        assert_eq!(br.len(), 2);
        assert!(br.contains(ManaColor::Black));
        assert!(br.contains(ManaColor::Red));
        assert!(!br.contains(ManaColor::Green));
        assert!(!br.contains(ManaColor::Colorless));
        assert_eq!(br.to_colors(), vec![ManaColor::Black, ManaColor::Red]);

        assert!(ColorSet::from_colors(&[]).is_err());
        assert!(ColorSet::from_colors(&[ManaColor::Colorless]).is_err());
        assert!(ColorSet::from_colors(&[ManaColor::Blue, ManaColor::Blue]).is_err());
        assert!(
            !ColorSet::from_colors(&[ManaColor::White])
                .unwrap()
                .is_valid_multi()
        );
    }

    #[test]
    fn widened_domains_and_reductions_validate_and_require_v6() {
        let delirium = QueryQuantity {
            domain: QueryDomain::Graveyard {
                scope: ZoneScope::Controller,
            },
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::DistinctTypes,
        };
        assert!(delirium.validate_stable().is_ok());
        assert!(delirium.requires_v6());

        let domain = QueryQuantity {
            domain: QueryDomain::BasicLandTypes {
                scope: ZoneScope::Controller,
            },
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Land],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        };
        assert!(domain.validate_stable().is_ok());
        assert!(domain.requires_v6());

        let devotion_multi = QueryQuantity {
            domain: QueryDomain::ControllerDevotionColors(
                ColorSet::from_colors(&[ManaColor::Black, ManaColor::Red]).unwrap(),
            ),
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        };
        assert!(devotion_multi.validate_stable().is_ok());
        assert!(devotion_multi.requires_v6());

        let spells_cast = QueryQuantity {
            domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                scope: ZoneScope::AllPlayers,
            }),
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        };
        assert!(spells_cast.validate_stable().is_ok());
        assert!(spells_cast.requires_v6());

        let bad_library_exclude = QueryQuantity {
            domain: QueryDomain::Library {
                scope: ZoneScope::Controller,
            },
            predicate: ObjectPredicate {
                zones: vec![Zone::Library],
                exclude_source: true,
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        };
        assert!(bad_library_exclude.validate().is_err());

        let min_power = QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Minimum(EffectiveStat::Power),
        };
        assert!(min_power.validate().is_ok());
        assert!(min_power.requires_v6());
        assert!(min_power.needs_completed_stats());
        assert!(min_power.validate_stable().is_err());
    }

    #[test]
    fn amount_arithmetic_is_checked_and_uses_mtg_rounding() {
        let half_down = AmountArithmetic {
            divisor: Some(2),
            rounding: Some(RoundingMode::Down),
            ..AmountArithmetic::default()
        };
        assert_eq!(half_down.apply(5).unwrap(), 2);
        assert_eq!(half_down.apply(4).unwrap(), 2);
        assert_eq!(half_down.apply(-5).unwrap(), -3);
        assert_eq!(half_down.apply(-4).unwrap(), -2);
        assert_eq!(half_down.apply(0).unwrap(), 0);

        let half_up = AmountArithmetic {
            divisor: Some(2),
            rounding: Some(RoundingMode::Up),
            ..AmountArithmetic::default()
        };
        assert_eq!(half_up.apply(5).unwrap(), 3);
        assert_eq!(half_up.apply(4).unwrap(), 2);
        assert_eq!(half_up.apply(-5).unwrap(), -2);
        assert_eq!(half_up.apply(-4).unwrap(), -2);
        assert_eq!(half_up.apply(0).unwrap(), 0);

        let scaled = AmountArithmetic {
            multiplier: 3,
            offset: -1,
            divisor: Some(2),
            rounding: Some(RoundingMode::Up),
        };
        assert_eq!(scaled.apply(4).unwrap(), 6);

        let overflow = AmountArithmetic {
            multiplier: 2,
            ..AmountArithmetic::default()
        };
        assert!(overflow.apply(i32::MAX).is_err());
        assert!(overflow.apply(i32::MIN).is_err());

        assert!(
            AmountArithmetic {
                multiplier: 0,
                ..AmountArithmetic::default()
            }
            .validate()
            .is_err()
        );
        assert!(
            AmountArithmetic {
                divisor: Some(0),
                rounding: Some(RoundingMode::Down),
                ..AmountArithmetic::default()
            }
            .validate()
            .is_err()
        );
        assert!(
            AmountArithmetic {
                divisor: Some(1),
                rounding: Some(RoundingMode::Up),
                ..AmountArithmetic::default()
            }
            .validate()
            .is_err()
        );
        assert!(
            AmountArithmetic {
                divisor: Some(2),
                rounding: None,
                ..AmountArithmetic::default()
            }
            .validate()
            .is_err()
        );
        assert!(
            AmountArithmetic {
                divisor: None,
                rounding: Some(RoundingMode::Up),
                ..AmountArithmetic::default()
            }
            .validate()
            .is_err()
        );

        let identity_expr = AmountExpr::Adjusted {
            expr: Box::new(AmountExpr::Fixed(3)),
            arithmetic: AmountArithmetic::default(),
        };
        assert!(identity_expr.validate().is_err());

        let valid_expr = AmountExpr::Adjusted {
            expr: Box::new(AmountExpr::Fixed(5)),
            arithmetic: half_up,
        };
        assert!(valid_expr.validate().is_ok());
        assert!(valid_expr.requires_v6());
        assert_eq!(valid_expr.eval(&mut |_| unreachable!()).unwrap(), 3);

        assert_eq!(
            QueryReduction::Maximum(EffectiveStat::Power)
                .eval_stats([1, 4, 2])
                .unwrap(),
            4
        );
        assert_eq!(
            QueryReduction::Minimum(EffectiveStat::Power)
                .eval_stats([1, 4, 2])
                .unwrap(),
            1
        );
        assert_eq!(
            QueryReduction::Sum(EffectiveStat::Power)
                .eval_stats([1, 4, 2])
                .unwrap(),
            7
        );
        assert!(
            QueryReduction::Sum(EffectiveStat::Power)
                .eval_stats([i32::MAX, 1])
                .is_err()
        );
        assert!(QueryReduction::Count.eval_stats([1]).is_err());

        assert!(ZoneScope::Controller.matches(SeatId(0), SeatId(0)));
        assert!(!ZoneScope::Controller.matches(SeatId(0), SeatId(1)));
        assert!(ZoneScope::Opponent.matches(SeatId(0), SeatId(1)));
        assert!(ZoneScope::AllPlayers.matches(SeatId(0), SeatId(2)));
    }

    #[test]
    fn defined_stat_widened_domains_offset_serde_and_v6_gating() {
        let battlefield = QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        };
        let stat_no_offset = DefinedStat {
            characteristic: EffectiveStat::Power,
            quantity: battlefield.clone(),
            offset: 0,
        };
        assert!(stat_no_offset.validate().is_ok());
        assert!(!stat_no_offset.requires_v6());
        let json_zero = serde_json::to_string(&stat_no_offset).unwrap();
        assert!(!json_zero.contains("\"offset\""));
        let roundtrip_zero: DefinedStat = serde_json::from_str(&json_zero).unwrap();
        assert_eq!(roundtrip_zero, stat_no_offset);

        let stat_with_offset = DefinedStat {
            characteristic: EffectiveStat::Toughness,
            quantity: battlefield,
            offset: 1,
        };
        assert!(stat_with_offset.validate().is_ok());
        assert!(stat_with_offset.requires_v6());
        let json_nonzero = serde_json::to_string(&stat_with_offset).unwrap();
        assert!(json_nonzero.contains("\"offset\":1"));
        let roundtrip_nonzero: DefinedStat = serde_json::from_str(&json_nonzero).unwrap();
        assert_eq!(roundtrip_nonzero, stat_with_offset);

        let allowed_quantities = [
            QueryQuantity {
                domain: QueryDomain::Graveyard {
                    scope: ZoneScope::AllPlayers,
                },
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
            QueryQuantity {
                domain: QueryDomain::Exile {
                    scope: ZoneScope::Controller,
                },
                predicate: ObjectPredicate {
                    zones: vec![Zone::Exile],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
            QueryQuantity {
                domain: QueryDomain::Hand {
                    scope: ZoneScope::Opponent,
                },
                predicate: ObjectPredicate {
                    zones: vec![Zone::Hand],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
            QueryQuantity {
                domain: QueryDomain::ControllerHandCount,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Hand],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
            QueryQuantity {
                domain: QueryDomain::ControllerDevotion(ManaColor::Green),
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
            QueryQuantity {
                domain: QueryDomain::ControllerDevotionColors(
                    ColorSet::from_colors(&[ManaColor::Black, ManaColor::Red]).unwrap(),
                ),
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
            QueryQuantity {
                domain: QueryDomain::BasicLandTypes {
                    scope: ZoneScope::Controller,
                },
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Land],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
        ];
        for quantity in allowed_quantities {
            let domain = quantity.domain.clone();
            let stat = DefinedStat {
                characteristic: EffectiveStat::Power,
                quantity,
                offset: 0,
            };
            assert!(stat.validate().is_ok(), "{domain:?} should validate");
        }

        let rejected_quantities = [
            QueryQuantity {
                domain: QueryDomain::AttachedToSource,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
            QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                    scope: ZoneScope::Controller,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            QueryQuantity {
                domain: QueryDomain::Library {
                    scope: ZoneScope::Controller,
                },
                predicate: ObjectPredicate {
                    zones: vec![Zone::Library],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
            QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Sum(EffectiveStat::Power),
            },
        ];
        for quantity in rejected_quantities {
            let domain = quantity.domain.clone();
            let stat = DefinedStat {
                characteristic: EffectiveStat::Power,
                quantity,
                offset: 0,
            };
            assert!(stat.validate().is_err(), "{domain:?} should be rejected");
        }
    }

    #[test]
    fn v6_counter_domains_and_paid_object_mana_value_validate_and_roundtrip() {
        let source_counter = QueryQuantity {
            domain: QueryDomain::SourceCounter {
                counter: CounterKind::Storage,
            },
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        };
        assert_eq!(source_counter.domain.expected_zone(), None);
        assert!(source_counter.validate_stable().is_ok());
        assert!(source_counter.requires_v6());
        let json = serde_json::to_string(&source_counter).unwrap();
        let roundtrip: QueryQuantity = serde_json::from_str(&json).unwrap();
        assert_eq!(roundtrip, source_counter);

        let bad_source_counter_pred = QueryQuantity {
            domain: QueryDomain::SourceCounter {
                counter: CounterKind::Storage,
            },
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        };
        assert!(bad_source_counter_pred.validate().is_err());

        let bad_source_counter_reduction = QueryQuantity {
            domain: QueryDomain::SourceCounter {
                counter: CounterKind::Storage,
            },
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::DistinctTypes,
        };
        assert!(bad_source_counter_reduction.validate().is_err());

        let experience = QueryQuantity {
            domain: QueryDomain::ControllerExperienceCounters,
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        };
        assert_eq!(experience.domain.expected_zone(), None);
        assert!(experience.validate_stable().is_ok());
        assert!(experience.requires_v6());
        let json = serde_json::to_string(&experience).unwrap();
        let roundtrip: QueryQuantity = serde_json::from_str(&json).unwrap();
        assert_eq!(roundtrip, experience);

        let bad_experience_pred = QueryQuantity {
            domain: QueryDomain::ControllerExperienceCounters,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        };
        assert!(bad_experience_pred.validate().is_err());

        let source_total_counters = QueryQuantity {
            domain: QueryDomain::SourceTotalCounters,
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        };
        assert_eq!(source_total_counters.domain.expected_zone(), None);
        assert!(source_total_counters.domain.requires_v6());
        assert!(source_total_counters.validate_stable().is_ok());
        assert!(!source_total_counters.requires_v4());
        assert!(!source_total_counters.requires_v5());
        assert!(source_total_counters.requires_v6());
        let json = serde_json::to_string(&source_total_counters).unwrap();
        assert!(json.contains("\"source_total_counters\""));
        let roundtrip: QueryQuantity = serde_json::from_str(&json).unwrap();
        assert_eq!(roundtrip, source_total_counters);

        let bad_source_total_pred = QueryQuantity {
            domain: QueryDomain::SourceTotalCounters,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        };
        assert!(bad_source_total_pred.validate().is_err());

        let bad_source_total_reduction = QueryQuantity {
            domain: QueryDomain::SourceTotalCounters,
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::DistinctTypes,
        };
        assert!(bad_source_total_reduction.validate().is_err());

        let paid_power = AmountExpr::Captured(BoundAmountRef::PaidObject {
            slot: CostSlotId(0),
            characteristic: PaidObjectCharacteristic::Power,
        });
        assert!(paid_power.validate().is_ok());
        assert!(!paid_power.requires_v6());
        let json = serde_json::to_string(&paid_power).unwrap();
        assert!(json.contains("\"power\""));
        assert_eq!(
            serde_json::from_str::<AmountExpr>(&json).unwrap(),
            paid_power
        );

        let paid_toughness = AmountExpr::Captured(BoundAmountRef::PaidObject {
            slot: CostSlotId(1),
            characteristic: PaidObjectCharacteristic::Toughness,
        });
        assert!(paid_toughness.validate().is_ok());
        assert!(!paid_toughness.requires_v6());
        let json = serde_json::to_string(&paid_toughness).unwrap();
        assert!(json.contains("\"toughness\""));
        assert_eq!(
            serde_json::from_str::<AmountExpr>(&json).unwrap(),
            paid_toughness
        );

        let paid_mv = AmountExpr::Captured(BoundAmountRef::PaidObject {
            slot: CostSlotId(2),
            characteristic: PaidObjectCharacteristic::ManaValue,
        });
        assert!(paid_mv.validate().is_ok());
        assert!(paid_mv.requires_v6());
        let json = serde_json::to_string(&paid_mv).unwrap();
        assert!(json.contains("\"mana_value\""));
        assert_eq!(serde_json::from_str::<AmountExpr>(&json).unwrap(), paid_mv);

        assert_eq!(
            PaidObjectCharacteristic::from(EffectiveStat::Power),
            PaidObjectCharacteristic::Power
        );
        assert_eq!(
            PaidObjectCharacteristic::from(EffectiveStat::Toughness),
            PaidObjectCharacteristic::Toughness
        );
    }

    #[test]
    fn v6_public_conditions_and_turn_metrics_validate_roundtrip_and_gate() {
        let devotion_red = QueryQuantity {
            domain: QueryDomain::ControllerDevotion(ManaColor::Red),
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        };
        let qty_at_most = PublicCondition::QuantityAtMost {
            quantity: devotion_red.clone(),
            maximum: 4,
        };
        assert!(qty_at_most.validate_stable().is_ok());
        assert!(qty_at_most.requires_v6());
        let json = serde_json::to_string(&qty_at_most).unwrap();
        assert!(json.contains("\"kind\":\"quantity_at_most\""));
        assert_eq!(
            serde_json::from_str::<PublicCondition>(&json).unwrap(),
            qty_at_most
        );

        let negative_max = PublicCondition::QuantityAtMost {
            quantity: devotion_red,
            maximum: -1,
        };
        assert!(negative_max.validate_stable().is_err());

        let unstable_max = PublicCondition::QuantityAtMost {
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Maximum(EffectiveStat::Power),
            },
            maximum: 3,
        };
        assert!(unstable_max.validate_stable().is_err());

        let v6_conditions = [
            PublicCondition::ControllerTurn,
            PublicCondition::OtherTurn,
            PublicCondition::OpponentPoisonAtLeast { minimum: 3 },
            PublicCondition::ControllerHasCitysBlessing,
            PublicCondition::SourceRenowned,
            PublicCondition::SourceEnteredThisTurn,
            PublicCondition::ControllerIsMonarch,
            PublicCondition::ControllerLifeAtLeast { minimum: 40 },
            PublicCondition::ControllerLifeAtLeast { minimum: 0 },
            PublicCondition::ControllerLifeAtMost { maximum: 5 },
            PublicCondition::ControllerLifeAtMost { maximum: -3 },
            PublicCondition::OpponentLifeAtMost { maximum: 10 },
            PublicCondition::SourceTotalCountersAtLeast { minimum: 3 },
            PublicCondition::All {
                conditions: vec![
                    PublicCondition::ControllerTurn,
                    PublicCondition::ControllerIsMonarch,
                ],
            },
            PublicCondition::Any {
                conditions: vec![
                    PublicCondition::OtherTurn,
                    PublicCondition::ControllerHasCitysBlessing,
                ],
            },
        ];
        for cond in v6_conditions {
            assert!(cond.validate_stable().is_ok(), "{cond:?} should validate");
            assert!(cond.requires_v6(), "{cond:?} should require schema-v6");
            let json = serde_json::to_string(&cond).unwrap();
            let roundtrip: PublicCondition = serde_json::from_str(&json).unwrap();
            assert_eq!(roundtrip, cond, "{cond:?} should roundtrip");
        }

        // Reject zero thresholds on counter/poison conditions.
        assert!(
            PublicCondition::OpponentPoisonAtLeast { minimum: 0 }
                .validate_stable()
                .is_err()
        );
        assert!(
            PublicCondition::SourceTotalCountersAtLeast { minimum: 0 }
                .validate_stable()
                .is_err()
        );

        // Compound condition bounds and child validation.
        assert!(
            PublicCondition::All {
                conditions: Vec::new(),
            }
            .validate_stable()
            .is_err()
        );
        assert!(
            PublicCondition::Any {
                conditions: Vec::new(),
            }
            .validate_stable()
            .is_err()
        );
        assert!(
            PublicCondition::All {
                conditions: vec![
                    PublicCondition::ControllerTurn;
                    MAX_PUBLIC_CONDITION_CHILDREN + 1
                ],
            }
            .validate_stable()
            .is_err()
        );
        assert!(
            PublicCondition::Any {
                conditions: vec![PublicCondition::OtherTurn; MAX_PUBLIC_CONDITION_CHILDREN + 1],
            }
            .validate_stable()
            .is_err()
        );
        assert!(
            PublicCondition::All {
                conditions: vec![PublicCondition::SourceTotalCountersAtLeast { minimum: 0 }],
            }
            .validate_stable()
            .is_err()
        );

        let mut nested = PublicCondition::ControllerTurn;
        for _ in 0..MAX_PUBLIC_CONDITION_DEPTH {
            nested = PublicCondition::All {
                conditions: vec![nested],
            };
        }
        assert!(nested.validate_stable().is_ok());
        let too_deep = PublicCondition::Any {
            conditions: vec![nested],
        };
        assert!(too_deep.validate_stable().is_err());

        // Version flag propagation through wrappers.
        let hand_max = PublicCondition::QuantityAtMost {
            quantity: QueryQuantity {
                domain: QueryDomain::ControllerHandCount,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Hand],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
            maximum: 2,
        };
        assert!(hand_max.requires_v4());
        assert!(hand_max.requires_v6());
        let all_v5 = PublicCondition::All {
            conditions: vec![PublicCondition::ControllerCreatedTokenThisTurn],
        };
        assert!(all_v5.requires_v5());
        assert!(all_v5.requires_v6());
        let any_v4 = PublicCondition::Any {
            conditions: vec![PublicCondition::ControllerControlsOwnCommander],
        };
        assert!(any_v4.requires_v4());
        assert!(any_v4.requires_v6());

        // Existing unit-variant wire compatibility.
        assert_eq!(
            serde_json::from_str::<PublicCondition>(
                "{\"kind\":\"controller_created_token_this_turn\"}"
            )
            .unwrap(),
            PublicCondition::ControllerCreatedTokenThisTurn
        );
        assert_eq!(
            serde_json::from_str::<PublicCondition>(
                "{\"kind\":\"controller_controls_own_commander\"}"
            )
            .unwrap(),
            PublicCondition::ControllerControlsOwnCommander
        );

        // New TurnMetric variants.
        for metric in [
            TurnMetric::CardsDrawn {
                scope: ZoneScope::Controller,
            },
            TurnMetric::NoncreatureSpellsCast {
                scope: ZoneScope::Opponent,
            },
            TurnMetric::InstantOrSorcerySpellsCast {
                scope: ZoneScope::AllPlayers,
            },
            TurnMetric::CreaturesDied {
                scope: ZoneScope::AllPlayers,
            },
            TurnMetric::PermanentsLeft {
                scope: ZoneScope::Controller,
                exclude_lands: true,
            },
            TurnMetric::PermanentsLeft {
                scope: ZoneScope::Opponent,
                exclude_lands: false,
            },
            TurnMetric::PermanentsEntered {
                scope: ZoneScope::Controller,
                card_type: None,
                exclude_lands: true,
            },
            TurnMetric::PermanentsEntered {
                scope: ZoneScope::AllPlayers,
                card_type: Some(CardType::Creature),
                exclude_lands: false,
            },
            TurnMetric::CardsArrivedGraveyard {
                scope: ZoneScope::Controller,
                from_battlefield_only: false,
                exclude_battlefield_origin: false,
                types_all: Vec::new(),
                types_any: Vec::new(),
            },
            TurnMetric::CardsArrivedGraveyard {
                scope: ZoneScope::AllPlayers,
                from_battlefield_only: true,
                exclude_battlefield_origin: false,
                types_all: Vec::new(),
                types_any: Vec::new(),
            },
        ] {
            let quantity = QueryQuantity {
                domain: QueryDomain::TurnHistory(metric),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            };
            assert!(quantity.validate_stable().is_ok());
            assert!(quantity.requires_v6());
            let json = serde_json::to_string(&quantity).unwrap();
            let roundtrip: QueryQuantity = serde_json::from_str(&json).unwrap();
            assert_eq!(roundtrip, quantity);

            let cond = PublicCondition::QuantityAtMost {
                quantity,
                maximum: 1,
            };
            assert!(cond.validate_stable().is_ok());
            assert!(cond.requires_v6());
            let json = serde_json::to_string(&cond).unwrap();
            assert_eq!(
                serde_json::from_str::<PublicCondition>(&json).unwrap(),
                cond
            );
        }

        // ControllerAttackedThisTurn (Raid) validation, v6 gating, and serde roundtrip.
        let attacked = PublicCondition::ControllerAttackedThisTurn;
        assert!(attacked.validate_stable().is_ok());
        assert!(!attacked.requires_v4());
        assert!(!attacked.requires_v5());
        assert!(attacked.requires_v6());
        let json = serde_json::to_string(&attacked).unwrap();
        assert_eq!(json, "{\"kind\":\"controller_attacked_this_turn\"}");
        assert_eq!(
            serde_json::from_str::<PublicCondition>(&json).unwrap(),
            attacked
        );

        // Defaulted optional bool/card_type fields deserialize cleanly when omitted.
        let left_default: TurnMetric =
            serde_json::from_str("{\"permanents_left\":{\"scope\":\"controller\"}}").unwrap();
        assert_eq!(
            left_default,
            TurnMetric::PermanentsLeft {
                scope: ZoneScope::Controller,
                exclude_lands: false,
            }
        );
        let entered_default: TurnMetric =
            serde_json::from_str("{\"permanents_entered\":{\"scope\":\"controller\"}}").unwrap();
        assert_eq!(
            entered_default,
            TurnMetric::PermanentsEntered {
                scope: ZoneScope::Controller,
                card_type: None,
                exclude_lands: false,
            }
        );
        let gy_default: TurnMetric =
            serde_json::from_str("{\"cards_arrived_graveyard\":{\"scope\":\"all_players\"}}")
                .unwrap();
        assert_eq!(
            gy_default,
            TurnMetric::CardsArrivedGraveyard {
                scope: ZoneScope::AllPlayers,
                from_battlefield_only: false,
                exclude_battlefield_origin: false,
                types_all: Vec::new(),
                types_any: Vec::new(),
            }
        );
        assert!(
            QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::CreaturesDied {
                    scope: ZoneScope::AllPlayers,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::DistinctTypes,
            }
            .validate()
            .is_err()
        );
    }

    #[test]
    fn maximum_mana_value_validates_without_creature_predicate_and_requires_v6() {
        let bf_any = QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::MaximumManaValue,
        };
        assert!(bf_any.validate().is_ok());
        assert!(bf_any.validate_stable().is_ok());
        assert!(!bf_any.needs_completed_stats());
        assert!(!bf_any.requires_v4());
        assert!(!bf_any.requires_v5());
        assert!(bf_any.requires_v6());
        let json = serde_json::to_string(&bf_any).unwrap();
        assert!(json.contains("\"reduction\":\"maximum_mana_value\""));
        assert_eq!(
            serde_json::from_str::<QueryQuantity>(&json).unwrap(),
            bf_any
        );

        let gy_non_token = QueryQuantity {
            domain: QueryDomain::Graveyard {
                scope: ZoneScope::Controller,
            },
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                token: Some(false),
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::MaximumManaValue,
        };
        assert!(gy_non_token.validate_stable().is_ok());
        assert!(gy_non_token.requires_v6());

        // Adjacent rejects: domains requiring Count and stat-only eval_stats.
        assert!(
            QueryQuantity {
                domain: QueryDomain::AttachedToSource,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::MaximumManaValue,
            }
            .validate()
            .is_err()
        );
        assert!(
            QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                    scope: ZoneScope::Controller,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::MaximumManaValue,
            }
            .validate()
            .is_err()
        );
        assert!(
            QueryQuantity {
                domain: QueryDomain::SourceCounter {
                    counter: CounterKind::Storage,
                },
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::MaximumManaValue,
            }
            .validate()
            .is_err()
        );
        assert!(
            QueryQuantity {
                domain: QueryDomain::ControllerDevotion(ManaColor::Red),
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::MaximumManaValue,
            }
            .validate()
            .is_err()
        );
        assert!(
            QueryQuantity {
                domain: QueryDomain::BasicLandTypes {
                    scope: ZoneScope::Controller,
                },
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::MaximumManaValue,
            }
            .validate()
            .is_err()
        );
        assert!(
            QueryQuantity {
                domain: QueryDomain::Library {
                    scope: ZoneScope::Controller,
                },
                predicate: ObjectPredicate {
                    zones: vec![Zone::Library],
                    exclude_source: true,
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::MaximumManaValue,
            }
            .validate()
            .is_err()
        );
        assert!(QueryReduction::MaximumManaValue.eval_stats([1, 2]).is_err());
    }

    #[test]
    fn wave6m2_turn_metrics_and_ability_resolution_ordinal_validate_roundtrip_and_gate() {
        for metric in [
            TurnMetric::CreaturesAttacked {
                scope: ZoneScope::Controller,
            },
            TurnMetric::SpellsWarped {
                scope: ZoneScope::Controller,
            },
            TurnMetric::CardsDiscarded {
                scope: ZoneScope::Opponent,
            },
            TurnMetric::CardsLeftGraveyard {
                scope: ZoneScope::AllPlayers,
            },
            TurnMetric::PermanentsSacrificed {
                scope: ZoneScope::Controller,
                card_type: None,
            },
            TurnMetric::PermanentsSacrificed {
                scope: ZoneScope::AllPlayers,
                card_type: Some(CardType::Artifact),
            },
        ] {
            let quantity = QueryQuantity {
                domain: QueryDomain::TurnHistory(metric),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            };
            assert!(quantity.validate_stable().is_ok());
            assert!(!quantity.requires_v4());
            assert!(!quantity.requires_v5());
            assert!(quantity.requires_v6());
            let json = serde_json::to_string(&quantity).unwrap();
            let roundtrip: QueryQuantity = serde_json::from_str(&json).unwrap();
            assert_eq!(roundtrip, quantity);
        }

        let sac_no_type_json = serde_json::to_string(&TurnMetric::PermanentsSacrificed {
            scope: ZoneScope::Controller,
            card_type: None,
        })
        .unwrap();
        assert_eq!(
            sac_no_type_json,
            "{\"permanents_sacrificed\":{\"scope\":\"controller\"}}"
        );
        assert_eq!(
            serde_json::from_str::<TurnMetric>(&sac_no_type_json).unwrap(),
            TurnMetric::PermanentsSacrificed {
                scope: ZoneScope::Controller,
                card_type: None,
            }
        );

        let ordinal = PublicCondition::AbilityResolutionOrdinal { ordinal: 2 };
        assert!(ordinal.validate_stable().is_ok());
        assert!(!ordinal.requires_v4());
        assert!(!ordinal.requires_v5());
        assert!(ordinal.requires_v6());
        let json = serde_json::to_string(&ordinal).unwrap();
        assert_eq!(
            json,
            "{\"kind\":\"ability_resolution_ordinal\",\"ordinal\":2}"
        );
        assert_eq!(
            serde_json::from_str::<PublicCondition>(&json).unwrap(),
            ordinal
        );
        assert!(
            PublicCondition::AbilityResolutionOrdinal { ordinal: 0 }
                .validate_stable()
                .is_err()
        );
    }

    #[test]
    fn wave4_previous_turn_spell_condition_and_typed_graveyard_arrival_roundtrip() {
        for (mode, expected_mode_json) in [
            (PreviousTurnSpellMode::NoSpells, "no_spells"),
            (
                PreviousTurnSpellMode::OnePlayerTwoOrMore,
                "one_player_two_or_more",
            ),
        ] {
            let cond = PublicCondition::PreviousTurnSpellCondition { mode };
            assert!(cond.validate_stable().is_ok());
            assert!(!cond.requires_v4());
            assert!(!cond.requires_v5());
            assert!(cond.requires_v6());
            let json = serde_json::to_string(&cond).unwrap();
            assert_eq!(
                json,
                format!(
                    "{{\"kind\":\"previous_turn_spell_condition\",\"mode\":\"{expected_mode_json}\"}}"
                )
            );
            assert_eq!(
                serde_json::from_str::<PublicCondition>(&json).unwrap(),
                cond
            );
        }

        let typed_gy = TurnMetric::CardsArrivedGraveyard {
            scope: ZoneScope::Controller,
            from_battlefield_only: false,
            exclude_battlefield_origin: true,
            types_all: vec![CardType::Artifact],
            types_any: vec![CardType::Instant, CardType::Sorcery],
        };
        let qty = QueryQuantity {
            domain: QueryDomain::TurnHistory(typed_gy.clone()),
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        };
        assert!(qty.validate_stable().is_ok());
        assert!(qty.requires_v6());
        let json = serde_json::to_string(&typed_gy).unwrap();
        assert_eq!(serde_json::from_str::<TurnMetric>(&json).unwrap(), typed_gy);

        let contradictory = QueryQuantity {
            domain: QueryDomain::TurnHistory(TurnMetric::CardsArrivedGraveyard {
                scope: ZoneScope::AllPlayers,
                from_battlefield_only: true,
                exclude_battlefield_origin: true,
                types_all: Vec::new(),
                types_any: Vec::new(),
            }),
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        };
        assert!(contradictory.validate_stable().is_err());

        let warped_json = serde_json::to_string(&TurnMetric::SpellsWarped {
            scope: ZoneScope::Controller,
        })
        .unwrap();
        assert_eq!(
            warped_json,
            "{\"spells_warped\":{\"scope\":\"controller\"}}"
        );
        assert_eq!(
            serde_json::from_str::<TurnMetric>(&warped_json).unwrap(),
            TurnMetric::SpellsWarped {
                scope: ZoneScope::Controller,
            }
        );

        let nonhand_json = serde_json::to_string(&TurnMetric::NonhandSpellsCast {
            scope: ZoneScope::Controller,
        })
        .unwrap();
        assert_eq!(
            nonhand_json,
            "{\"nonhand_spells_cast\":{\"scope\":\"controller\"}}"
        );
        assert_eq!(
            serde_json::from_str::<TurnMetric>(&nonhand_json).unwrap(),
            TurnMetric::NonhandSpellsCast {
                scope: ZoneScope::Controller,
            }
        );

        let discard_players_json = serde_json::to_string(&TurnMetric::PlayersWhoDiscarded).unwrap();
        assert_eq!(discard_players_json, "\"players_who_discarded\"");
        assert_eq!(
            serde_json::from_str::<TurnMetric>(&discard_players_json).unwrap(),
            TurnMetric::PlayersWhoDiscarded
        );
    }

    #[test]
    fn target_player_graveyard_count_roundtrips_and_gates_v6() {
        let expr = AmountExpr::Captured(BoundAmountRef::TargetPlayerGraveyardCount { slot: 0 });
        assert!(expr.validate().is_ok());
        assert!(!expr.requires_v4());
        assert!(!expr.requires_v5());
        assert!(expr.requires_v6());
        let wire = serde_json::to_string(&expr).unwrap();
        assert_eq!(serde_json::from_str::<AmountExpr>(&wire).unwrap(), expr);
    }

    #[test]
    fn wave4_tier1_quantity_variants_validate_roundtrip_and_gate() {
        for (domain, expected_json) in [
            (QueryDomain::ControllerSpeed, "\"controller_speed\""),
            (QueryDomain::OpponentCount, "\"opponent_count\""),
            (QueryDomain::PartySize, "\"party_size\""),
            (
                QueryDomain::OpponentPoisonCounters,
                "\"opponent_poison_counters\"",
            ),
            (
                QueryDomain::ControllerLifeTotal,
                "\"controller_life_total\"",
            ),
            (
                QueryDomain::ControllerCommanderCastCount,
                "\"controller_commander_cast_count\"",
            ),
            (
                QueryDomain::PlayersAtOrBelowHalfStartingLife,
                "\"players_at_or_below_half_starting_life\"",
            ),
            (
                QueryDomain::CreaturesAttackingController,
                "\"creatures_attacking_controller\"",
            ),
            (
                QueryDomain::PlayersControllingMoreLands,
                "\"players_controlling_more_lands\"",
            ),
            (
                QueryDomain::OpponentsWithMoreLands,
                "\"opponents_with_more_lands\"",
            ),
        ] {
            assert_eq!(domain.expected_zone(), None);
            assert!(domain.requires_v6());
            let qty = QueryQuantity {
                domain: domain.clone(),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            };
            assert!(qty.validate_stable().is_ok());
            assert!(!qty.requires_v4());
            assert!(!qty.requires_v5());
            assert!(qty.requires_v6());
            assert!(!qty.needs_completed_stats());
            let json = serde_json::to_string(&qty).unwrap();
            assert!(
                json.contains(expected_json),
                "missing {expected_json} in {json}"
            );
            assert_eq!(serde_json::from_str::<QueryQuantity>(&json).unwrap(), qty);

            assert!(
                QueryQuantity {
                    domain: domain.clone(),
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::Count,
                }
                .validate()
                .is_err()
            );
            assert!(
                QueryQuantity {
                    domain,
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::SumManaValue,
                }
                .validate()
                .is_err()
            );
        }

        let sum_mv = QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::SumManaValue,
        };
        assert!(sum_mv.validate_stable().is_ok());
        assert!(!sum_mv.needs_completed_stats());
        assert!(!sum_mv.requires_v4());
        assert!(!sum_mv.requires_v5());
        assert!(sum_mv.requires_v6());
        let sum_mv_json = serde_json::to_string(&sum_mv).unwrap();
        assert!(sum_mv_json.contains("\"reduction\":\"sum_mana_value\""));
        assert_eq!(
            serde_json::from_str::<QueryQuantity>(&sum_mv_json).unwrap(),
            sum_mv
        );
        assert!(QueryReduction::SumManaValue.eval_stats([1, 2]).is_err());

        let event_obj_power = AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
            characteristic: PaidObjectCharacteristic::Power,
            read: ObjectRead::CurrentOrDeparture,
        });
        assert!(event_obj_power.validate().is_ok());
        assert!(!event_obj_power.requires_v4());
        assert!(!event_obj_power.requires_v5());
        assert!(event_obj_power.requires_v6());
        let event_obj_json = serde_json::to_string(&event_obj_power).unwrap();
        assert!(event_obj_json.contains("\"event_object_characteristic\""));
        assert!(event_obj_json.contains("\"power\""));
        assert!(event_obj_json.contains("\"current_or_departure\""));
        assert_eq!(
            serde_json::from_str::<AmountExpr>(&event_obj_json).unwrap(),
            event_obj_power
        );

        let event_obj_mv = AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
            characteristic: PaidObjectCharacteristic::ManaValue,
            read: ObjectRead::Current,
        });
        assert!(event_obj_mv.validate().is_ok());
        assert!(event_obj_mv.requires_v6());
        let event_obj_mv_json = serde_json::to_string(&event_obj_mv).unwrap();
        assert_eq!(
            serde_json::from_str::<AmountExpr>(&event_obj_mv_json).unwrap(),
            event_obj_mv
        );

        let entry_x = AmountExpr::Captured(BoundAmountRef::SourceEntryX);
        assert!(entry_x.validate().is_ok());
        assert!(!entry_x.requires_v4());
        assert!(!entry_x.requires_v5());
        assert!(entry_x.requires_v6());
        let entry_x_json = serde_json::to_string(&entry_x).unwrap();
        assert!(entry_x_json.contains("\"source_entry_x\""));
        assert_eq!(
            serde_json::from_str::<AmountExpr>(&entry_x_json).unwrap(),
            entry_x
        );

        let half_subject = AmountExpr::FractionOfSubject {
            divisor: 2,
            rounding: RoundingMode::Up,
        };
        assert!(half_subject.validate().is_ok());
        assert!(!half_subject.requires_v4());
        assert!(!half_subject.requires_v5());
        assert!(half_subject.requires_v6());
        let half_json = serde_json::to_string(&half_subject).unwrap();
        assert!(half_json.contains("\"fraction_of_subject\""));
        assert_eq!(
            serde_json::from_str::<AmountExpr>(&half_json).unwrap(),
            half_subject
        );
        assert_eq!(
            half_subject
                .eval(&mut |expr| {
                    assert_eq!(expr, &half_subject);
                    Ok(3)
                })
                .unwrap(),
            3
        );
        assert!(
            AmountExpr::FractionOfSubject {
                divisor: 0,
                rounding: RoundingMode::Down,
            }
            .validate()
            .is_err()
        );
        assert!(
            AmountExpr::FractionOfSubject {
                divisor: 1,
                rounding: RoundingMode::Up,
            }
            .validate()
            .is_err()
        );

        let max_speed = PublicCondition::ControllerMaxSpeed;
        assert!(max_speed.validate_stable().is_ok());
        assert!(!max_speed.requires_v4());
        assert!(!max_speed.requires_v5());
        assert!(max_speed.requires_v6());
        let max_speed_json = serde_json::to_string(&max_speed).unwrap();
        assert_eq!(max_speed_json, "{\"kind\":\"controller_max_speed\"}");
        assert_eq!(
            serde_json::from_str::<PublicCondition>(&max_speed_json).unwrap(),
            max_speed
        );

        for (scope, expected_scope_json) in [
            (ZoneScope::TargetPlayer, "\"target_player\""),
            (ZoneScope::EachPlayer, "\"each_player\""),
        ] {
            assert_eq!(serde_json::to_string(&scope).unwrap(), expected_scope_json);
            assert_eq!(
                serde_json::from_str::<ZoneScope>(expected_scope_json).unwrap(),
                scope
            );
        }
        assert!(ZoneScope::EachPlayer.matches(SeatId(0), SeatId(0)));
        assert!(ZoneScope::EachPlayer.matches(SeatId(0), SeatId(2)));
        assert!(!ZoneScope::TargetPlayer.matches(SeatId(0), SeatId(0)));
        assert!(!ZoneScope::TargetPlayer.matches(SeatId(0), SeatId(1)));

        let creature_cast = TurnMetric::CreatureSpellsCast {
            scope: ZoneScope::Controller,
        };
        let creature_cast_qty = QueryQuantity {
            domain: QueryDomain::TurnHistory(creature_cast.clone()),
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        };
        assert!(creature_cast_qty.validate_stable().is_ok());
        assert!(creature_cast_qty.requires_v6());
        let creature_cast_json = serde_json::to_string(&creature_cast).unwrap();
        assert_eq!(
            creature_cast_json,
            "{\"creature_spells_cast\":{\"scope\":\"controller\"}}"
        );
        assert_eq!(
            serde_json::from_str::<TurnMetric>(&creature_cast_json).unwrap(),
            creature_cast
        );
        let creature_cast_target = TurnMetric::CreatureSpellsCast {
            scope: ZoneScope::TargetPlayer,
        };
        assert_eq!(
            serde_json::to_string(&creature_cast_target).unwrap(),
            "{\"creature_spells_cast\":{\"scope\":\"target_player\"}}"
        );
    }

    #[test]
    fn wave5a_public_conditions_and_turn_metrics_validate_roundtrip_and_gate() {
        let numeric_exists_default = PublicCondition::ControllerCreatureNumericExists {
            characteristic: EffectiveStat::Power,
            comparison: NumericComparison::AtLeast,
            value: 4,
            exclude_source: false,
        };
        assert!(numeric_exists_default.validate_stable().is_ok());
        assert!(!numeric_exists_default.requires_v4());
        assert!(!numeric_exists_default.requires_v5());
        assert!(numeric_exists_default.requires_v6());
        let json = serde_json::to_string(&numeric_exists_default).unwrap();
        assert!(!json.contains("exclude_source"));
        assert_eq!(
            serde_json::from_str::<PublicCondition>(&json).unwrap(),
            numeric_exists_default
        );
        let numeric_exists_deser: PublicCondition = serde_json::from_str(
            "{\"kind\":\"controller_creature_numeric_exists\",\"characteristic\":\"toughness\",\"comparison\":\"at_most\",\"value\":0}",
        )
        .unwrap();
        assert_eq!(
            numeric_exists_deser,
            PublicCondition::ControllerCreatureNumericExists {
                characteristic: EffectiveStat::Toughness,
                comparison: NumericComparison::AtMost,
                value: 0,
                exclude_source: false,
            }
        );
        assert!(
            PublicCondition::ControllerCreatureNumericExists {
                characteristic: EffectiveStat::Power,
                comparison: NumericComparison::AtLeast,
                value: -1,
                exclude_source: false,
            }
            .validate_stable()
            .is_err()
        );

        let agg = PublicCondition::PublicPowerAggregateAtLeast {
            characteristic: EffectiveStat::Power,
            reduction: PowerAggregateReduction::Sum,
            minimum: 8,
        };
        assert!(agg.validate_stable().is_ok());
        assert!(!agg.requires_v4());
        assert!(!agg.requires_v5());
        assert!(agg.requires_v6());
        let json = serde_json::to_string(&agg).unwrap();
        assert_eq!(serde_json::from_str::<PublicCondition>(&json).unwrap(), agg);
        assert!(
            PublicCondition::PublicPowerAggregateAtLeast {
                characteristic: EffectiveStat::Power,
                reduction: PowerAggregateReduction::DistinctCount,
                minimum: 0,
            }
            .validate_stable()
            .is_err()
        );

        for (cond, expected_json) in [
            (
                PublicCondition::SourceAttackedThisTurn,
                "{\"kind\":\"source_attacked_this_turn\"}",
            ),
            (
                PublicCondition::PermanentColorIsMostCommon {
                    color: ManaColor::Green,
                },
                "{\"kind\":\"permanent_color_is_most_common\",\"color\":\"green\"}",
            ),
            (
                PublicCondition::ControllerMoreLifeThanOpponent,
                "{\"kind\":\"controller_more_life_than_opponent\"}",
            ),
            (
                PublicCondition::UniquePlayerMaximum {
                    metric: PlayerMaximumMetric::Subtype {
                        subtype: "wizard".to_string(),
                    },
                },
                "{\"kind\":\"unique_player_maximum\",\"metric\":{\"kind\":\"subtype\",\"subtype\":\"wizard\"}}",
            ),
        ] {
            assert!(cond.validate_stable().is_ok());
            assert!(!cond.requires_v4());
            assert!(!cond.requires_v5());
            assert!(cond.requires_v6());
            let json = serde_json::to_string(&cond).unwrap();
            assert_eq!(json, expected_json);
            assert_eq!(
                serde_json::from_str::<PublicCondition>(&json).unwrap(),
                cond
            );
        }
        assert!(
            PublicCondition::PermanentColorIsMostCommon {
                color: ManaColor::Colorless,
            }
            .validate_stable()
            .is_err()
        );

        for (metric, expected_json) in [
            (
                TurnMetric::ControlsGreatestPowerCreature,
                "\"controls_greatest_power_creature\"",
            ),
            (
                TurnMetric::CommittedCrime {
                    scope: ZoneScope::Controller,
                },
                "{\"committed_crime\":{\"scope\":\"controller\"}}",
            ),
            (
                TurnMetric::CompletedDungeon {
                    scope: ZoneScope::Controller,
                },
                "{\"completed_dungeon\":{\"scope\":\"controller\"}}",
            ),
            (
                TurnMetric::MaxPlayerLifeLost {
                    scope: ZoneScope::AllPlayers,
                },
                "{\"max_player_life_lost\":{\"scope\":\"all_players\"}}",
            ),
        ] {
            let qty = QueryQuantity {
                domain: QueryDomain::TurnHistory(metric.clone()),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            };
            assert!(qty.validate_stable().is_ok());
            assert!(!qty.requires_v4());
            assert!(!qty.requires_v5());
            assert!(qty.requires_v6());
            let metric_json = serde_json::to_string(&metric).unwrap();
            assert_eq!(metric_json, expected_json);
            assert_eq!(
                serde_json::from_str::<TurnMetric>(&metric_json).unwrap(),
                metric
            );
        }
    }

    #[test]
    fn public_condition_target_characteristic_and_original_controller_roundtrip() {
        let mv_at_most = PublicCondition::TargetCharacteristicAtMost {
            slot: 0,
            characteristic: PaidObjectCharacteristic::ManaValue,
            maximum: 2,
        };
        assert!(mv_at_most.validate_stable().is_ok());
        assert!(!mv_at_most.requires_v4());
        assert!(!mv_at_most.requires_v5());
        assert!(mv_at_most.requires_v6());
        let mv_json = serde_json::to_string(&mv_at_most).unwrap();
        assert_eq!(
            serde_json::from_str::<PublicCondition>(&mv_json).unwrap(),
            mv_at_most
        );
        assert!(
            PublicCondition::TargetCharacteristicAtMost {
                slot: 0,
                characteristic: PaidObjectCharacteristic::ManaValue,
                maximum: -1,
            }
            .validate_stable()
            .is_err()
        );

        let ctrl_eq = PublicCondition::OriginalTargetControllerEqualsResolver {
            slot: 0,
            optional: false,
        };
        let ctrl_opt = PublicCondition::OriginalTargetControllerEqualsResolver {
            slot: 0,
            optional: true,
        };
        for cond in [&ctrl_eq, &ctrl_opt] {
            assert!(cond.validate_stable().is_ok());
            assert!(cond.requires_v6());
            let encoded = serde_json::to_string(cond).unwrap();
            assert_eq!(
                serde_json::from_str::<PublicCondition>(&encoded).unwrap(),
                *cond
            );
        }
        assert!(
            !serde_json::to_string(&ctrl_eq)
                .unwrap()
                .contains("optional")
        );
    }
}
