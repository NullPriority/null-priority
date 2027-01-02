//! Extracted pure data types from `rules-runtime/src/game/effects/delayed.rs`.

use crate::artifacts::instruction::{NextCastSpellScope, TokenCleanup};
use crate::artifacts::Catalog;
use crate::events::{self, EventError, EventId, EventKind, TriggerSpec};
use crate::scheduler::{self, SchedulerEvent, Step};
use crate::state::{ExileDesignationKind, ObjectKind, ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd, Serialize, Deserialize)]
#[serde(transparent)]
pub struct DelayedTriggerId(pub u64);

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "boundary", rename_all = "snake_case", deny_unknown_fields)]
pub enum DelayClock {
    SameTurnCreatureOrEnchantmentEntry { turn: u64, controller: SeatId },
    SameTurnAttack { turn: u64, attacker: SeatId },
    EndStep { turn: u64 },
    BeginningCombat { turn: u64 },
    EndOfCombat { turn: u64 },
    Upkeep { turn: u64, active: SeatId },
    AnyUpkeep { turn: u64 },
    SameTurnSpellCast {
        turn: u64,
        caster: SeatId,
        scope: NextCastSpellScope,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        maximum_mana_value: Option<u32>}}

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum DelayRepetition {
    #[default]
    Once,
    EachBoundary}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum DelayStatus {
    Waiting,
    Fired { boundary: EventId },
    Expired { boundary: EventId }}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Registration {
    pub created_turn: u64,
    pub created_after: EventId,
    pub expiration: Option<u64>,
    pub repetition: DelayRepetition,
    pub referred: Vec<ObjectRef>,
    pub status: DelayStatus,
    pub last_fired: Option<EventId>}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DelayedTrigger {
    pub id: DelayedTriggerId,
    pub clock: DelayClock,
    pub spec: TriggerSpec,
    pub cause: EventId,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub requires_live_source: bool,
    // Older native archives represent a one-shot row by its queue membership.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub registration: Option<Registration>}
