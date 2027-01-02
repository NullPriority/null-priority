//! Extracted pure data types from `rules-runtime/src/game/combat/aims.rs`.

use super::{Attack, AttackAssignment, CombatEvent};
use crate::events::{self, EventId, EventKind};
use crate::scheduler::{Step};
use crate::artifacts::{CardType, Catalog};
use crate::events::DamageTarget;
use crate::state::{ObjectRef, SeatId, State, Zone};
use crate::wire::Target;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttackedPermanentKind {
    Planeswalker,
    Battle}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AttackedPermanent {
    pub object: ObjectRef,
    pub kind: AttackedPermanentKind}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AttackedObject {
    pub permanent: AttackedPermanent,
    pub defending_player: SeatId}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", content = "value")]
pub enum AttackRecipient {
    Player(SeatId),
    Object(AttackedObject)}
