//! Exact private domains and checked post-movement library partition.

use np_game_types::identity::{ObjectRef, SeatId};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "zone", rename_all = "snake_case", deny_unknown_fields)]
pub enum PrivateZoneScope {
    Hand,
    Library,
    LibraryTop { requested: usize },
}

/// A closed private read scope. Only the authenticated scheduler frame can
/// authorize its actor to select a member. The receipt seals current data.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PrivateDomain {
    pub actor: SeatId,
    pub owner: SeatId,
    pub scope: PrivateZoneScope,
    pub subjects: Vec<ObjectRef>,
}

impl PrivateDomain {
    pub fn new(
        actor: SeatId,
        owner: SeatId,
        scope: PrivateZoneScope,
        subjects: Vec<ObjectRef>,
    ) -> Self {
        Self {
            actor,
            owner,
            scope,
            subjects,
        }
    }

    pub fn actor(&self) -> SeatId {
        self.actor
    }
    pub fn owner(&self) -> SeatId {
        self.owner
    }
    pub fn scope(&self) -> PrivateZoneScope {
        self.scope
    }
    pub fn subjects(&self) -> &[ObjectRef] {
        &self.subjects
    }
}

/// Detached mutation preflight. A held choice serializes PrivateDomain and
/// its declared operands. This value is prepared again on the accepted reply.
pub struct PreparedLibraryParcel {
    pub owner: SeatId,
    pub inspected: Vec<ObjectRef>,
    pub removals: Vec<ObjectRef>,
    pub keep_top: Vec<ObjectRef>,
    pub put_bottom: Vec<ObjectRef>,
}
