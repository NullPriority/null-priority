//! Stable identifiers and exact object occurrences shared by engine contracts.

use serde::{Deserialize, Serialize};

macro_rules! identity {
    ($name:ident, $inner:ty) => {
        #[derive(
            Clone,
            Copy,
            Debug,
            Default,
            Deserialize,
            Eq,
            Hash,
            Ord,
            PartialEq,
            PartialOrd,
            Serialize,
        )]
        #[serde(transparent)]
        pub struct $name(pub $inner);
    };
}

identity!(SeatId, u16);
identity!(ObjectId, u64);
identity!(PhysicalCardId, u64);
identity!(StackId, u64);
identity!(CommanderDesignationId, PhysicalCardId);

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ObjectRef {
    pub id: ObjectId,
    pub incarnation: u32,
}

#[derive(Clone, Copy, Debug, Default, Eq, Ord, PartialEq, PartialOrd, Serialize, Deserialize)]
#[serde(transparent)]
pub struct EventId(pub u64);

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(transparent)]
pub struct DecisionId(pub u64);

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(transparent)]
pub struct OfferId(pub u32);

/// Stable zero-based position in the normalized price, independent of targets.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(transparent)]
pub struct CostSlotId(pub u16);

/// Stable normalized mode ordinal, never inferred from a selected target or price.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(transparent)]
pub struct ModeId(pub u16);

impl CostSlotId {
    /// Reserved for a printed cost paid with the ability's own source.
    pub const SOURCE: Self = Self(u16::MAX);
    /// Reserved for CR 702.78 Conspire tap payments (distinct from `SOURCE`).
    pub const CONSPIRE_TAP: Self = Self(u16::MAX - 1);
    /// Reserved for CR 702.166 Bargain optional sacrifice payments.
    pub const BARGAIN_SACRIFICE: Self = Self(u16::MAX - 2);
    /// Reserved for CR 702.49 Ninjutsu unblocked-attacker return payments.
    pub const NINJUTSU_RETURN: Self = Self(u16::MAX - 3);
    /// Reserved for CR 702.153 Casualty optional creature sacrifice payments.
    pub const CASUALTY_SACRIFICE: Self = Self(u16::MAX - 4);
    /// Reserved for CR 602.2b / 701.9c random-discard activation cost payments.
    pub const RANDOM_DISCARD: Self = Self(u16::MAX - 5);
    /// Reserved for CR 702.47 Splice nonmana cost payments (tap / zone-change).
    pub const SPLICE_COST: Self = Self(u16::MAX - 6);
    /// Distinct from the source tap and all selected spell prices.
    pub const WATERBEND: Self = Self(u16::MAX - 7);
    pub const DISCARD_HAND: Self = Self(u16::MAX - 8);
}

pub type CardId = String;
pub type AbilityId = String;
