//! Extracted pure data types from `rules-runtime/src/game/effects/cast_targeted_graveyard.rs`.

use super::{
    PendingInstruction};
use crate::artifacts::instruction::{
    GraveyardSpellExile, GraveyardSpellOwner, GraveyardSpellPayment, GraveyardSpellSource};
use crate::artifacts::instruction_path::InstructionPath;
use crate::artifacts::{CardDefinition, CardType, Catalog};
use crate::events::{self, EventKind};
use crate::layers;
use crate::scheduler::{self, SchedulerEvent, StackEntry};
use crate::state::{ObjectRef, SeatId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};

/// Serialized continuation state for `PendingInstruction::CastTargetedGraveyard`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastTargetedGraveyardRequest {
    pub actor: SeatId,
    pub path: InstructionPath,
    /// Single targeted card (`Some`) or untargeted candidate roster (`None`).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub target: Option<ObjectRef>,
    /// Offered face-up graveyard candidates when `target` is `None`.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub candidates: Vec<ObjectRef>,
    pub owner: GraveyardSpellOwner,
    pub payment: GraveyardSpellPayment,
    pub exile_on_graveyard: GraveyardSpellExile,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mana_value_max: Option<u32>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub types_any: Vec<CardType>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub subtype: Option<String>,
    #[serde(default)]
    pub allow_land_play: bool,
    pub issued_turn: u64}
