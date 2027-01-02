//! Extracted pure data types from `rules-runtime/src/game/layers/soulbond.rs`.

use std::collections::BTreeSet;
use serde::{Deserialize, Serialize};
use super::{SourceContinuitySnapshot};
use crate::artifacts::CardType;
use crate::state::{Card, ObjectRef, SeatId};
use crate::wire::{Error, ErrorCode};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SoulbondMember {
    pub object: ObjectRef,
    pub history: SourceContinuitySnapshot}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SoulbondPair {
    pub id: u64,
    pub controller: SeatId,
    pub first: SoulbondMember,
    pub second: SoulbondMember}
