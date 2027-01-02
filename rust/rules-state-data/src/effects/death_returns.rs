//! Extracted pure data types from `rules-runtime/src/game/effects/death_returns.rs`.

use super::{
    PendingInstruction};
use crate::artifacts::instruction::{
    AttachmentReturnGraveyardScope, AttachmentReturnTiming, Operation, ReanimateReturnController};
use crate::artifacts::instruction_path::InstructionPath;
use crate::artifacts::{AbilityKind, AuraEnchant, CardType, Catalog, TriggerEvent};
use crate::attachments::{
    AuraEntryChoice};
use crate::events::{
    self, DepartureReceipt, EventId, EventKind, TriggerContext, ZoneContinuation, ZoneOptions,
    ZoneProposal};
use crate::scheduler::{self, NativeDecisionReceipt, StackEntry, StackKind};
use crate::state::{AttachmentTarget, ObjectRef, SeatId, State, Zone};
use crate::wire::{ChoiceSlot, Error, Selection};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AuraReturn {
    pub choice: AuraEntryChoice,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub held: Option<AuraReturnZone>}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AuraReturnZone {
    pub recipient: ObjectRef,
    pub approval: NativeDecisionReceipt,
    pub continuation: ZoneContinuation}
