//! Extracted pure data types from `rules-runtime/src/game/effects/tokens/attacking.rs`.

use crate::artifacts::instruction::{
    AttackDestinationScope, AttackingTokenSource, CopySpecOrigin, TokenCleanup, TokenCopyException};
use crate::artifacts::quantity::AmountExpr;
use crate::artifacts::{CardType, Catalog, Operation};
use crate::combat::{self, AttackRecipient, AttackedPermanentKind};
use crate::effects::{
    PendingInstruction};
use crate::events::EventId;
use crate::scheduler::{self, StackEntry, Step};
use crate::state::{ObjectRef, SeatId, State};
use crate::wire::{ChoiceSlot, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", tag = "kind")]
pub enum PreparedEntry {
    /// Enters the battlefield legally without a combat assignment (CR 506.3).
    NonAttacking,
    /// Exactly one legal destination; committed without emitting a choice slot.
    Forced { aim: AttackRecipient },
    /// Two or more legal destinations; resolved via the matching `PreparedTokenSlot`.
    Choice}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PreparedTokenSlot {
    pub ordinal: usize,
    pub candidates: Vec<AttackRecipient>}

/// Sealed, serializable continuation for `Operation::ChooseAttackingTokenDestinations`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttackingTokenRequest {
    pub actor: SeatId,
    pub combat_epoch: EventId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub copy_target: Option<ObjectRef>,
    pub count_per_group: u32,
    pub total_tokens: usize,
    pub tapped: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub cleanup: Option<TokenCleanup>,
    pub destination_scope: AttackDestinationScope,
    pub entries: Vec<PreparedEntry>,
    pub slots: Vec<PreparedTokenSlot>}
