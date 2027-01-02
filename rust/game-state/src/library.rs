//! Checked library order and exact hidden-occurrence data records.

use std::collections::BTreeMap;

use np_game_types::identity::{ObjectRef, SeatId};
use serde::{Deserialize, Serialize};

/// Non-mutating classification of the top library card for explore (CR 701.40).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ExplorePeek {
    pub owner: SeatId,
    pub card: Option<ObjectRef>,
    pub is_land: bool,
}

/// Checked outcome of a filtered or unrestricted library search, including CR 701.19b fail-to-find.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct LibrarySearchReceipt {
    pub owner: SeatId,
    pub issued_domain: Vec<ObjectRef>,
    pub selected: Vec<ObjectRef>,
    pub failed_to_find: bool,
    pub filtered: bool,
    pub max_matches: usize,
}

/// Private knowledge of an exact occurrence created by an authorized library look.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LibraryKnowledge {
    pub viewer: SeatId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub owner: Option<SeatId>,
    pub incarnation: u32,
    pub issued_revision: u64,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub other_viewers: BTreeMap<SeatId, u64>,
}

/// Private knowledge of an exact hand occurrence created by an authorized hand look.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct HandKnowledge {
    pub viewer: SeatId,
    pub owner: SeatId,
    pub incarnation: u32,
    pub issued_revision: u64,
}
