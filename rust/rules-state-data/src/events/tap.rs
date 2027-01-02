//! Extracted pure data types from `rules-runtime/src/game/events/tap.rs`.

use super::subscriptions::{Timing};
use super::{EventError, EventId, EventKind, TriggerContext};
use crate::artifacts::{AbilityId, CardType, Catalog, cost::CostSlotId, object_predicate::ObjectPredicate};
use crate::layers::{
    CharacteristicFacts};
use crate::state::{AttachmentTarget, ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};
pub use np_card_program::event_spec::TapManaScope;

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum CommittedTapCause {
    Effect,
    Cost,
    Attack,
    Enlist,
    PowerCost { permanent: ObjectRef, saddle: bool, own_main_phase: bool },
    Regeneration { receipt: EventId },
    UntapStep,
    ManaCost { positive_output: bool }}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SelectedTapPayment {
    pub payer: SeatId,
    pub ability: AbilityId,
    pub slot: CostSlotId,
    pub occurrence: u16}
