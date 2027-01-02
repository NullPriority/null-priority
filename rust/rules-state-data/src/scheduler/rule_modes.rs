//! Extracted pure data types from `rules-runtime/src/game/scheduler/rule_modes.rs`.

use crate::rules_profile::{ConfigMarker, MarkerPresence, StateMarker};
use crate::wire::Error;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum MulliganBottomTiming {
    #[default]
    NativeCombinedKeep,
    AtKeep,
    AfterRedraw,
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum IdenticalTriggerOrder {
    #[default]
    NativeEstablished,
    AskController,
    ExactOccurrences,
    IgnoreUnusedDrawOrdinals,
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PriorityFenceMode {
    #[default]
    Established,
    VersionOne,
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SchedulerRuleModes {
    pub mulligan_bottom_timing: MulliganBottomTiming,
    pub identical_trigger_order: IdenticalTriggerOrder,
    pub upkeep_completion: bool,
    #[serde(default, skip_serializing_if = "PriorityFenceMode::is_established")]
    pub concession_stabilization: PriorityFenceMode,
    #[serde(default, skip_serializing_if = "PriorityFenceMode::is_established")]
    pub post_resolution_priority: PriorityFenceMode,
}

impl PriorityFenceMode {
    pub fn is_established(&self) -> bool {
        *self == Self::Established
    }
}

impl SchedulerRuleModes {
    pub const fn established() -> Self {
        Self {
            mulligan_bottom_timing: MulliganBottomTiming::NativeCombinedKeep,
            identical_trigger_order: IdenticalTriggerOrder::NativeEstablished,
            upkeep_completion: false,
            concession_stabilization: PriorityFenceMode::Established,
            post_resolution_priority: PriorityFenceMode::Established,
        }
    }

    pub const fn current() -> Self {
        Self {
            mulligan_bottom_timing: MulliganBottomTiming::AtKeep,
            identical_trigger_order: IdenticalTriggerOrder::IgnoreUnusedDrawOrdinals,
            upkeep_completion: true,
            concession_stabilization: PriorityFenceMode::VersionOne,
            post_resolution_priority: PriorityFenceMode::VersionOne,
        }
    }
}
