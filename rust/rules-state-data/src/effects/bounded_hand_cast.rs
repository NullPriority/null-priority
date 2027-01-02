//! Extracted pure data types from `rules-runtime/src/game/effects/bounded_hand_cast.rs`.

use super::{PendingInstruction};
use crate::artifacts::instruction_path::InstructionPath;
use crate::artifacts::{CardDefinition, CardType, Catalog, Operation};
use crate::artifacts::instruction::BoundedHandCastLimit;
use crate::artifacts::quantity::{AmountExpr, BoundAmountRef};
use crate::events;
use crate::scheduler::child_cast::{self, ChildAuthority};
use crate::scheduler::{NativeDecisionReceipt, StackEntry};
use crate::state::{ObjectRef, SeatId, State, Zone};
use crate::wire::{Action, ChoiceSlot, ChoiceValue, Error, Offer, OfferId, Selection};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BoundedHandCastRequest {
    pub actor: SeatId,
    pub path: InstructionPath,
    pub candidates: Vec<ObjectRef>,
    pub limit: u32,
    #[serde(default = "hand", skip_serializing_if = "is_hand")]
    pub origin: Zone}

pub fn hand() -> Zone { Zone::Hand }

pub fn is_hand(zone: &Zone) -> bool { *zone == Zone::Hand }
