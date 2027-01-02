//! Extracted pure data types from `rules-runtime/src/game/effects/venture_wizard.rs`.

use super::dungeon::{DungeonId, DungeonRoomRef};
use super::{
    PendingInstruction, draws};
use crate::artifacts::{Catalog, Operation};
use crate::events::{self, EventId, EventKind, ExileFace};
use crate::scheduler::{NativeDecisionReceipt, StackEntry, StackKind, child_cast};
use crate::state::{FaceState, ObjectRef, SeatId, StackId, State, Zone};
use crate::wire::{Action, ChoiceSlot, ChoiceValue, Error, ErrorCode, Offer, OfferId, Selection, Target, Viewer};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct WizardOffer {
    pub candidates: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub declarations: Vec<Offer>}
