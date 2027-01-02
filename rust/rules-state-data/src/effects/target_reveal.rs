//! Extracted pure data types from `rules-runtime/src/game/effects/target_reveal.rs`.

use super::{
    PendingInstruction};
use crate::artifacts::library::LibraryInstruction;
use crate::artifacts::instruction_path::InstructionPath;
use crate::artifacts::{CardType, Catalog, Operation, RecipientRef};
use crate::attachments::{
    AuraEntryChoice};
use crate::events::{self, EventId, LibraryRevealReceipt, ZoneArrival, ZoneProposal};
use crate::scheduler::StackEntry;
use crate::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, Target};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

/// One adjacent result kept on the resolving stack entry. The event journal,
/// not this handle, owns the actual shuffle and original departure facts.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EffectResultReceipt {
    pub stack: StackId,
    pub actor: SeatId,
    pub authored: InstructionPath,
    pub result: CompletedEffectResult}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum CompletedEffectResult {
    OwnerLibraryShuffle {
        departure: EventId,
        shuffle: EventId}}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AuraHost {
    pub choice: AuraEntryChoice,
    pub recipient: crate::state::ObjectRef,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub approval: Option<crate::scheduler::NativeDecisionReceipt>}
