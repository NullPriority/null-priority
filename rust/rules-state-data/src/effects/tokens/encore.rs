//! Extracted pure data types from `rules-runtime/src/game/effects/tokens/encore.rs`.

use serde::{Deserialize, Serialize};
use crate::artifacts::instruction::{TokenCleanup, TokenCopyException};
use crate::artifacts::{Catalog, Keyword};
use crate::scheduler::{self, StackEntry};
use crate::state::{CopiedTokenForm, ObjectKind, ObjectRef, SeatId, State, Zone};
use crate::wire::{Error, ErrorCode};

/// Per-turn mandatory attack assignment produced by Encore (CR 702.141a):
/// `attacker` must attack `defender` directly during `turn` if able.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ForcedAttackTarget {
    pub attacker: ObjectRef,
    pub defender: SeatId,
    pub turn: u64}
