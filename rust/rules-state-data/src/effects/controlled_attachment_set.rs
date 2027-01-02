//! Extracted pure data types from `rules-runtime/src/game/effects/controlled_attachment_set.rs`.

use std::collections::BTreeMap;
use serde::{Deserialize, Serialize};
use crate::{
    artifacts::{Catalog, TargetRequirement},
    attachments::{self},
    events::{self, EventKind},
    scheduler::{self, StackEntry, StackKind},
    state::{AttachmentTarget, ObjectRef, SeatId, State},
    wire::{ChoiceSlot, ChoiceValue, Error, Selection, Target}};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ControlledAttachmentChoice {
    pub actor: SeatId,
    pub recipient: Target,
    pub candidates: Vec<ObjectRef>}
