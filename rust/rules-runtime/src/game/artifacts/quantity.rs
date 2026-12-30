//! Closed amount operands and stable public conditions shared by mechanics.

use serde::{Deserialize, Serialize};

use super::cost::CostSlotId;
use super::instruction::CounterKind;
use super::{CardType, ManaColor, ObjectPredicate};
use crate::game::state::{SeatId, Zone};
use crate::game::wire::{Error, ErrorCode};

/// Maximum nesting depth allowed for `AmountExpr::Adjusted`.
pub const MAX_AMOUNT_EXPR_DEPTH: usize = 4;

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum EffectiveStat {
    Power,
    Toughness,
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
}

impl ZoneScope {
    pub const fn matches(self, controller: SeatId, subject_seat: SeatId) -> bool {
        match self {
            Self::Controller => subject_seat.0 == controller.0,
            Self::Opponent => subject_seat.0 != controller.0,
            Self::AllPlayers => true,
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
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TurnMetric {
    OpponentsAttacked,
    SpellsCast { scope: ZoneScope },
    LifeGained { scope: ZoneScope },
    LifeLost { scope: ZoneScope },
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum QueryDomain {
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
}

impl QueryDomain {
    pub const fn expected_zone(self) -> Option<Zone> {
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
            Self::TurnHistory(_) => None,
        }
    }

    pub const fn requires_v6(self) -> bool {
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
    MaximumNameCount,
    Sum(EffectiveStat),
    Minimum(EffectiveStat),
    DistinctTypes,
    DistinctSubtypes,
    DistinctColors,
}

impl QueryReduction {
    /// Evaluate stat-valued reductions (`Maximum`, `Minimum`, `Sum`) with checked addition.
    pub fn eval_stats(self, values: impl IntoIterator<Item = i32>) -> Result<i32, Error> {
        match self {
            Self::Maximum(_) => Ok(values.into_iter().max().unwrap_or(0)),
            Self::Minimum(_) => Ok(values.into_iter().min().unwrap_or(0)),
            Self::Sum(_) => values.into_iter().try_fold(0i32, |acc, value| {
                acc.checked_add(value).ok_or_else(|| {
                    Error::new(ErrorCode::InvalidState, "query stat sum overflow")
                })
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
pub(crate) fn counter_requires_v6(counter: CounterKind) -> bool {
    !matches!(
        counter,
        CounterKind::PlusOnePlusOne | CounterKind::MinusOneMinusOne | CounterKind::Page
    )
}

/// True when `predicate` restricts strictly to creatures (via `types_all` or exact `types_any`).
pub(crate) fn is_creature_predicate(predicate: &ObjectPredicate) -> bool {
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
        if let QueryDomain::TurnHistory(_) = self.domain {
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

        self.predicate.validate()?;
        match self.domain {
            QueryDomain::ControllerDevotion(color) => {
                if color != ManaColor::Colorless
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
                if matches!(
                    self.reduction,
                    QueryReduction::Maximum(_)
                        | QueryReduction::Minimum(_)
                        | QueryReduction::Sum(_)
                ) && !is_creature_predicate(&self.predicate)
                {
                    return Err(unsupported("stat reduction requires a creature collection"));
                }
                Ok(())
            }
            QueryDomain::TurnHistory(_) => unreachable!("handled above"),
        }
    }

    pub fn requires_v4(&self) -> bool {
        self.domain == QueryDomain::ControllerHandCount
            || matches!(self.reduction, QueryReduction::Sum(_))
            || self.predicate.requires_v4()
    }

    pub fn requires_v5(&self) -> bool {
        self.reduction == QueryReduction::MaximumNameCount || self.predicate.requires_v5()
    }

    pub fn requires_v6(&self) -> bool {
        self.domain.requires_v6()
            || matches!(
                self.reduction,
                QueryReduction::Minimum(_)
                    | QueryReduction::DistinctTypes
                    | QueryReduction::DistinctSubtypes
                    | QueryReduction::DistinctColors
            )
            || self.predicate.requires_v6()
    }

    pub fn needs_completed_stats(&self) -> bool {
        self.predicate.needs_completed_facts()
            || matches!(
                self.reduction,
                QueryReduction::Maximum(_)
                    | QueryReduction::Minimum(_)
                    | QueryReduction::Sum(_)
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
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum BoundAmountRef {
    PaidObject {
        slot: CostSlotId,
        characteristic: EffectiveStat,
    },
    PriorZoneTargetStat {
        slot: u8,
        characteristic: EffectiveStat,
    },
    PaidAddonCount {
        slot: CostSlotId,
    },
    AnnouncedX,
    CommittedCastManaValue,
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
}

impl AmountExpr {
    pub fn requires_v4(&self) -> bool {
        match self {
            Self::PublicQuery { quantity, .. } => quantity.requires_v4(),
            Self::Captured(BoundAmountRef::PriorZoneTargetStat { .. }) => true,
            Self::Adjusted { expr, .. } => expr.requires_v4(),
            Self::Fixed(_) | Self::SourceStat { .. } | Self::Captured(_) => false,
        }
    }

    pub fn requires_v5(&self) -> bool {
        match self {
            Self::PublicQuery { quantity, .. } => quantity.requires_v5(),
            Self::Adjusted { expr, .. } => expr.requires_v5(),
            Self::Fixed(_) | Self::SourceStat { .. } | Self::Captured(_) => false,
        }
    }

    pub fn requires_v6(&self) -> bool {
        match self {
            Self::Captured(BoundAmountRef::PaidAddonCount { .. }) | Self::Adjusted { .. } => true,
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
            Self::Fixed(_) | Self::SourceStat { .. } | Self::Captured(_) => {}
        }
        Ok(())
    }

    /// Instruction owners additionally authorize the source or receipt in context.
    pub fn validate(&self) -> Result<(), Error> {
        self.validate_depth(0)
    }

    /// Recursively evaluate `Fixed` and `Adjusted` nodes while delegating
    /// runtime-dependent leaf operands (`SourceStat`, `PublicQuery`, `Captured`).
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
            Self::SourceStat { .. } | Self::PublicQuery { .. } | Self::Captured(_) => {
                resolve_leaf(self)
            }
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ConditionSubject {
    Source,
    Recipient,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum PublicCondition {
    ControllerCreatedTokenThisTurn,
    ObjectMatches {
        subject: ConditionSubject,
        predicate: ObjectPredicate,
    },
    QuantityAtLeast {
        subject: ConditionSubject,
        quantity: QueryQuantity,
        minimum: i32,
    },
    SourceCounterAtLeast {
        counter: CounterKind,
        minimum: u32,
    },
    ControllerControlsOwnCommander,
}

impl PublicCondition {
    pub fn requires_v6(&self) -> bool {
        match self {
            Self::QuantityAtLeast { quantity, .. } => quantity.requires_v6(),
            Self::SourceCounterAtLeast { counter, .. } => counter_requires_v6(*counter),
            Self::ObjectMatches { predicate, .. } => predicate.requires_v6(),
            Self::ControllerControlsOwnCommander | Self::ControllerCreatedTokenThisTurn => false,
        }
    }

    pub fn requires_v4(&self) -> bool {
        match self {
            Self::SourceCounterAtLeast { .. } | Self::ControllerControlsOwnCommander => true,
            Self::QuantityAtLeast { quantity, .. } => quantity.requires_v4(),
            Self::ObjectMatches { predicate, .. } => predicate.requires_v4(),
            Self::ControllerCreatedTokenThisTurn => false,
        }
    }

    pub fn requires_v5(&self) -> bool {
        match self {
            Self::ControllerCreatedTokenThisTurn => true,
            Self::QuantityAtLeast { quantity, .. } => quantity.requires_v5(),
            Self::ObjectMatches { predicate, .. } => predicate.requires_v5(),
            Self::SourceCounterAtLeast { counter, .. } => *counter == CounterKind::Page,
            Self::ControllerControlsOwnCommander => false,
        }
    }

    pub fn validate(&self) -> Result<(), Error> {
        match self {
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
                {
                    return Err(unsupported("unrepresented public quantity condition"));
                }
            }
            Self::SourceCounterAtLeast { minimum: 0, .. } => {
                return Err(unsupported("source counter threshold must be positive"));
            }
            Self::SourceCounterAtLeast { .. }
            | Self::ControllerControlsOwnCommander
            | Self::ControllerCreatedTokenThisTurn => {}
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DefinedStat {
    pub characteristic: EffectiveStat,
    pub quantity: QueryQuantity,
}

impl DefinedStat {
    pub fn validate(&self) -> Result<(), Error> {
        self.quantity.validate_stable()?;
        if self.quantity.domain != QueryDomain::Battlefield {
            return Err(unsupported(
                "characteristic definition requires a stable battlefield collection",
            ));
        }
        Ok(())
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
    use super::super::instruction::CounterKeyword;
    use super::*;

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
        assert!(!ColorSet::from_colors(&[ManaColor::White]).unwrap().is_valid_multi());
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
}
