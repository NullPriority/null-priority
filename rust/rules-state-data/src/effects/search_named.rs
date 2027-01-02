//! Extracted pure data types from `rules-runtime/src/game/effects/search_named.rs`.

use std::collections::BTreeMap;
use serde::{Deserialize, Serialize};
use super::{library};
use crate::artifacts::instruction_path::InstructionPath;
use crate::artifacts::{Catalog, Operation};
use crate::events::{self, ZoneOptions, ZoneProposal};
use crate::scheduler::{StackEntry};
use crate::state::{
    ObjectRef, PrivateDomain, PrivateZoneScope, SeatId, StackId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SearchNamedRequest {
    pub stack: StackId,
    pub actor: SeatId,
    pub path: InstructionPath,
    pub name: String,
    pub optional: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub target_slot: Option<u8>,
    pub library_domain: PrivateDomain,
    pub graveyard: Vec<ObjectRef>}
