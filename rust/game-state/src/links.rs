//! Exact object relationships and retained source facts.

use std::collections::BTreeMap;

use np_game_types::identity::{CardId, CommanderDesignationId, ObjectRef, PhysicalCardId, SeatId};
use np_game_types::object::{ObjectKind, Zone};
use serde::{Deserialize, Serialize};

use crate::object_forms::{CopiedTokenForm, SyntheticTokenForm};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ObjectLki {
    pub reference: ObjectRef,
    pub physical: Option<PhysicalCardId>,
    pub definition: CardId,
    pub kind: ObjectKind,
    pub owner: SeatId,
    pub controller: SeatId,
    pub zone: Zone,
    pub timestamp: u64,
    pub commander: Option<CommanderDesignationId>,
    pub counters: BTreeMap<String, u32>,
    pub tapped: bool,
    pub face_down: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub copied_token_form: Option<CopiedTokenForm>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub synthetic_token_form: Option<SyntheticTokenForm>,
    pub phased_out: bool,
}
