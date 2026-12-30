//! Closed instructions applied to a permanent as it enters (or replaces a discard).

use super::quantity::{AmountExpr, BoundAmountRef, ObjectRead, QueryDomain};
use super::{CardDefinition, CardType, CounterKind, ManaCost};
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

const MAX_ENTRY_AMOUNT: u32 = i32::MAX as u32;
const MAX_DYNAMIC_COEFFICIENT: u32 = 10;
const MAX_DYNAMIC_OFFSET: u32 = 10;

fn is_bounded_positive(amount: u32) -> bool {
    (1..=MAX_ENTRY_AMOUNT).contains(&amount)
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum IntrinsicCounterType {
    Planeswalker,
    Battle,
    Saga,
}

impl IntrinsicCounterType {
    pub fn expected_counter(self) -> CounterKind {
        match self {
            Self::Planeswalker => CounterKind::Loyalty,
            Self::Battle => CounterKind::Defense,
            Self::Saga => CounterKind::Lore,
        }
    }

    pub fn matches_definition(self, definition: &CardDefinition) -> bool {
        match self {
            Self::Planeswalker => definition.card_types.contains(&CardType::Planeswalker),
            Self::Battle => definition.card_types.contains(&CardType::Battle),
            Self::Saga => definition
                .subtypes
                .iter()
                .any(|subtype| subtype.eq_ignore_ascii_case("saga")),
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum EntryRule {
    Tapped,
    PlusOneCounters {
        amount: u32,
    },
    Counters {
        counter: CounterKind,
        amount: u32,
    },
    IntrinsicCounter {
        counter: CounterKind,
        amount: u32,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        required_type: Option<IntrinsicCounterType>,
    },
    DynamicCounters {
        counter: CounterKind,
        amount: AmountExpr,
        coefficient: u32,
        #[serde(default)]
        offset: u32,
    },
    IfKickedCounters {
        spec: super::cost::KickerEntryCounterSpec,
    },
    OpponentDiscardToBattlefield {
        #[serde(default)]
        entry_counters: u32,
    },
    MadnessDiscard {
        mana: ManaCost,
    },
    TappedUnlessLifePaid {
        amount: u32,
    },
    TappedUnlessControlledBasicType {
        basic_land_types: [BasicLandType; 2],
    },
    ChooseColor,
    ChooseSiegeMode,
}

#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub enum EntryAxis {
    Tapped,
    Counters,
    IntrinsicCounters,
    Color,
    SiegeMode,
    ZoneDestination,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BasicLandType {
    Plains,
    Island,
    Swamp,
    Mountain,
    Forest,
}

impl BasicLandType {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Plains => "plains",
            Self::Island => "island",
            Self::Swamp => "swamp",
            Self::Mountain => "mountain",
            Self::Forest => "forest",
        }
    }
}

impl EntryRule {
    pub fn stacking_axis(&self) -> EntryAxis {
        match self {
            Self::Tapped
            | Self::TappedUnlessLifePaid { .. }
            | Self::TappedUnlessControlledBasicType { .. } => EntryAxis::Tapped,
            Self::PlusOneCounters { .. }
            | Self::Counters { .. }
            | Self::DynamicCounters { .. }
            | Self::IfKickedCounters { .. } => EntryAxis::Counters,
            Self::IntrinsicCounter { .. } => EntryAxis::IntrinsicCounters,
            Self::OpponentDiscardToBattlefield { .. } | Self::MadnessDiscard { .. } => {
                EntryAxis::ZoneDestination
            }
            Self::ChooseColor => EntryAxis::Color,
            Self::ChooseSiegeMode => EntryAxis::SiegeMode,
        }
    }

    pub fn requires_entry_choice_carrier(&self) -> bool {
        !matches!(self, Self::Tapped | Self::PlusOneCounters { .. })
    }

    pub fn requires_v6(&self) -> bool {
        match self {
            Self::Counters { counter, .. } => {
                !matches!(counter, CounterKind::PlusOnePlusOne | CounterKind::Page)
            }
            Self::IntrinsicCounter { .. }
            | Self::DynamicCounters { .. }
            | Self::IfKickedCounters { .. }
            | Self::OpponentDiscardToBattlefield { .. }
            | Self::MadnessDiscard { .. } => true,
            Self::Tapped
            | Self::PlusOneCounters { .. }
            | Self::TappedUnlessLifePaid { .. }
            | Self::TappedUnlessControlledBasicType { .. }
            | Self::ChooseColor
            | Self::ChooseSiegeMode => false,
        }
    }

    pub fn fixed_counter(&self) -> Option<(CounterKind, u32)> {
        match self {
            Self::PlusOneCounters { amount } => Some((CounterKind::PlusOnePlusOne, *amount)),
            Self::Counters { counter, amount }
            | Self::IntrinsicCounter {
                counter, amount, ..
            } => Some((*counter, *amount)),
            _ => None,
        }
    }

    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::Tapped | Self::ChooseColor => Ok(()),
            Self::PlusOneCounters { amount } | Self::Counters { amount, .. } => {
                if !is_bounded_positive(*amount) {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "entry counter amount must be positive and bounded",
                    ));
                }
                Ok(())
            }
            Self::IntrinsicCounter {
                counter,
                amount,
                required_type,
            } => {
                if *amount > MAX_ENTRY_AMOUNT {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "intrinsic entry counter amount exceeds native bounds",
                    ));
                }
                match required_type {
                    Some(req) => {
                        if *counter != req.expected_counter() {
                            return Err(Error::new(
                                ErrorCode::InvalidArtifact,
                                "intrinsic entry counter kind disagrees with its card type",
                            ));
                        }
                        if *req == IntrinsicCounterType::Saga && *amount != 1 {
                            return Err(Error::new(
                                ErrorCode::InvalidArtifact,
                                "Saga intrinsic lore entry counter must equal 1 (CR 714.3a)",
                            ));
                        }
                    }
                    None if *amount == 0 => {
                        return Err(Error::new(
                            ErrorCode::InvalidArtifact,
                            "untyped intrinsic entry counter amount must be positive",
                        ));
                    }
                    None => {}
                }
                Ok(())
            }
            Self::DynamicCounters {
                amount,
                coefficient,
                offset,
                ..
            } => {
                if !(1..=MAX_DYNAMIC_COEFFICIENT).contains(coefficient)
                    || *offset > MAX_DYNAMIC_OFFSET
                {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "dynamic entry counter coefficient or offset is out of bounds",
                    ));
                }
                amount.validate()?;
                match amount {
                    AmountExpr::Captured(BoundAmountRef::AnnouncedX) => Ok(()),
                    AmountExpr::PublicQuery {
                        quantity,
                        read: ObjectRead::Current,
                    } if quantity.domain == QueryDomain::Battlefield => {
                        quantity.validate_stable()
                    }
                    _ => Err(Error::new(
                        ErrorCode::UnsupportedCapability,
                        "dynamic entry counter requires announced X or a stable battlefield count",
                    )),
                }
            }
            Self::IfKickedCounters { spec } => spec.validate(),
            Self::OpponentDiscardToBattlefield { entry_counters } => {
                if matches!(entry_counters, 0 | 2) {
                    Ok(())
                } else {
                    Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "opponent-discard entry accepts only 0 or 2 +1/+1 counters",
                    ))
                }
            }
            Self::MadnessDiscard { mana } => {
                if mana.generic == 0 && mana.colored == [0; 6] {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "madness discard replacement requires a positive mana cost",
                    ));
                }
                Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "madness discard exile-to-cast lifecycle requires events/zone.rs discard replacement wiring",
                ))
            }
            Self::TappedUnlessLifePaid { amount } if is_bounded_positive(*amount) => Ok(()),
            Self::TappedUnlessControlledBasicType { basic_land_types }
                if basic_land_types[0] != basic_land_types[1] =>
            {
                Ok(())
            }
            Self::ChooseSiegeMode => Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "named siege entry choice is not implemented in this executable source",
            )),
            Self::TappedUnlessLifePaid { .. } | Self::TappedUnlessControlledBasicType { .. } => {
                Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "invalid entry life or land-type operand",
                ))
            }
        }
    }
}

/// Evaluate ``offset + coefficient * raw`` for a verified nonnegative dynamic
/// entry counter fact, failing closed on overflow or negative inputs.
pub fn compute_dynamic_entry_amount(
    raw: i64,
    coefficient: u32,
    offset: u32,
) -> Result<u32, Error> {
    let raw = u32::try_from(raw).map_err(|_| {
        Error::new(
            ErrorCode::InvalidState,
            "dynamic entry counter fact must be nonnegative and bounded",
        )
    })?;
    let total = raw
        .checked_mul(coefficient)
        .and_then(|scaled| scaled.checked_add(offset))
        .ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "dynamic entry counter total overflowed",
            )
        })?;
    if total > MAX_ENTRY_AMOUNT {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "dynamic entry counter total exceeds native bounds",
        ));
    }
    Ok(total)
}

/// Map a closed kicked-entry keyword grant to its native keyword counter kind.
pub fn kicker_entry_keyword_counter(
    keyword: super::cost::KickerEntryKeyword,
) -> CounterKind {
    use super::cost::KickerEntryKeyword;
    use super::instruction::CounterKeyword;
    let kw = match keyword {
        KickerEntryKeyword::Flying => CounterKeyword::Flying,
        KickerEntryKeyword::FirstStrike => CounterKeyword::FirstStrike,
        KickerEntryKeyword::Haste => CounterKeyword::Haste,
        KickerEntryKeyword::Trample => CounterKeyword::Trample,
    };
    CounterKind::Keyword(kw)
}
