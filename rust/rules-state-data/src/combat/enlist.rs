//! Extracted pure data types from `rules-runtime/src/game/combat/enlist.rs`.

use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;
use super::{
    CombatEvent};
use crate::artifacts::{AbilityKind, CardType, Catalog, TriggerEvent};
use crate::events::{self, CommittedTapCause, EventId, EventKind};
use crate::layers::{self};
use crate::state::{ObjectRef, SeatId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Target};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EnlistReceipt {
    pub definition: String,
    pub declaration: EventId,
    pub tap: EventId,
    pub controller: SeatId,
    pub attacker: ObjectRef,
    pub donor: ObjectRef,
    pub program: String}
