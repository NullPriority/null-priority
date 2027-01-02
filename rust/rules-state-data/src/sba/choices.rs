//! Extracted pure data types from `rules-runtime/src/game/sba/choices.rs`.

use super::{Error, pass::PassBasis};
use crate::state::{ObjectRef, SeatId};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CommanderZoneDecision {
    pub owner: SeatId,
    pub object: ObjectRef}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum SbaChoice {
    Legend {
        controller: SeatId,
        candidates: Vec<ObjectRef>},
    Commander(CommanderZoneDecision),
    BattleProtector {
        controller: SeatId,
        object: ObjectRef,
        options: Vec<SeatId>}}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum SbaSelection {
    KeepLegend { object: ObjectRef },
    CommanderZone { move_to_command: bool },
    BattleProtector { protector: SeatId }}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SbaContinuation {
    pub version: u16,
    pub basis: PassBasis,
    pub accepted: Vec<SbaSelection>,
    pub pending: SbaChoice}
