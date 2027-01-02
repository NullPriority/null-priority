//! Extracted pure data types from `rules-runtime/src/game/effects/optional_payment.rs`.

use std::collections::BTreeSet;
use serde::{Deserialize, Serialize};
use super::{
    optional};
use crate::artifacts::cost::CostSlotId;
use crate::artifacts::instruction::{Operation, OptionalPaymentCost};
use crate::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use crate::artifacts::{Catalog, CounterKind, ObjectPredicate, RecipientRef};
use crate::events::{
    self, CommittedTapCause, DepartureCause, PaidDepartureKind, ZoneProposal};
use crate::layers::{self};
use crate::scheduler::StackEntry;
use crate::state::{ObjectRef, PlayerCounterName, SeatId, StackId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};

/// Held prompt state for `Operation::OfferOptionalPayment`.
/// Anchors the exact stack frame, `InstructionPath`, and authenticated payer
/// across suspend/resume.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalPaymentRequest {
    pub stack: StackId,
    pub path: InstructionPath,
    pub payer: SeatId,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub mandatory: bool}
