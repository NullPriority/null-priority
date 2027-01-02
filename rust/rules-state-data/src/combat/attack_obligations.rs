//! Extracted pure data types from `rules-runtime/src/game/combat/attack_obligations.rs`.

use super::declaration_rules::DeclarationRestriction;
use super::{AttackRecipient};
use crate::artifacts::{CardType, Catalog, Keyword};
use crate::events::{self, EventId, EventKind};
use crate::scheduler::{SchedulerEvent, Step};
use crate::state::{Card, ObjectKind, ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

/// One resolving requirement for either a stated blocker or any legal
/// blocker of this exact attacker, within this actual combat.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BlockingRequirement {
    pub cause: EventId,
    pub member: u16,
    pub attacker: ObjectRef,
    pub blocker: Option<ObjectRef>}
