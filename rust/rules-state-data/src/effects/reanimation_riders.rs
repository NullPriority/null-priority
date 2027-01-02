//! Extracted pure data types from `rules-runtime/src/game/effects/reanimation_riders.rs`.

use crate::artifacts::action_targets::TargetGroup;
use crate::artifacts::instruction::ReanimateCreatureRider;
use crate::artifacts::trigger::PlayerRelation;
use crate::artifacts::{
    AbilityDefinition, AbilityKind, CardType, Catalog, CounterKind, ObjectPredicate, Operation,
    TargetRequirement, TriggerEvent};
use crate::events::{
    self, ZoneArrival, ZoneProposal};
use crate::scheduler::{StackEntry, Step};
use crate::state::{State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ArrivalKeywordChoice {
    pub actor: crate::state::SeatId,
    pub object: crate::state::ObjectRef,
    pub arrival: events::EventId}
