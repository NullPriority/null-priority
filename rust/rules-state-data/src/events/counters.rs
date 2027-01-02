//! Extracted pure data types from `rules-runtime/src/game/events/counters.rs`.

use super::{EventError, EventId, EventKind};
use crate::artifacts::{AbilityId, Catalog, CounterKind, cost::CostSlotId};
use crate::state::{ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CounterPaymentCause {
    pub payer: SeatId,
    pub ability: AbilityId,
    pub slot: CostSlotId}
