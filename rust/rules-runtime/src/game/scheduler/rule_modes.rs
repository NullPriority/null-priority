//! Immutable scheduler behavior selected by the verified rules profile.

use crate::game::rules_profile::MarkerPresence;
use crate::game::wire::Error;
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
enum PriorityFenceMode {
    #[default]
    Established,
    VersionOne,
}

impl PriorityFenceMode {
    fn from_marker(marker: &str, presence: MarkerPresence) -> Result<Self, Error> {
        match presence {
            MarkerPresence::Absent => Ok(Self::Established),
            MarkerPresence::Version(1) => Ok(Self::VersionOne),
            _ => Err(unsupported(marker)),
        }
    }

    fn is_established(&self) -> bool {
        *self == Self::Established
    }
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SchedulerRuleModes {
    mulligan_bottom_timing: MulliganBottomTiming,
    identical_trigger_order: IdenticalTriggerOrder,
    upkeep_completion: bool,
    #[serde(default, skip_serializing_if = "PriorityFenceMode::is_established")]
    concession_stabilization: PriorityFenceMode,
    #[serde(default, skip_serializing_if = "PriorityFenceMode::is_established")]
    post_resolution_priority: PriorityFenceMode,
}

impl SchedulerRuleModes {
    pub fn established() -> Self {
        Self::default()
    }

    pub fn current() -> Self {
        Self {
            mulligan_bottom_timing: MulliganBottomTiming::AtKeep,
            identical_trigger_order: IdenticalTriggerOrder::IgnoreUnusedDrawOrdinals,
            upkeep_completion: true,
            concession_stabilization: PriorityFenceMode::VersionOne,
            post_resolution_priority: PriorityFenceMode::VersionOne,
        }
    }

    pub fn verified_stock(
        mulligan: MarkerPresence,
        identical_order: MarkerPresence,
        upkeep: MarkerPresence,
    ) -> Result<Self, Error> {
        let mulligan_bottom_timing = match mulligan {
            MarkerPresence::Absent => MulliganBottomTiming::AfterRedraw,
            MarkerPresence::Version(1) => MulliganBottomTiming::AtKeep,
            _ => return Err(unsupported("mulligan_bottom_on_keep_version")),
        };
        let identical_trigger_order = match identical_order {
            MarkerPresence::Absent => IdenticalTriggerOrder::AskController,
            MarkerPresence::Version(1) => IdenticalTriggerOrder::ExactOccurrences,
            MarkerPresence::Version(2) => IdenticalTriggerOrder::IgnoreUnusedDrawOrdinals,
            _ => return Err(unsupported("identical_trigger_order_version")),
        };
        let upkeep_completion = match upkeep {
            MarkerPresence::Absent => false,
            MarkerPresence::Version(1) => true,
            _ => return Err(unsupported("upkeep_completion_version")),
        };
        Ok(Self {
            mulligan_bottom_timing,
            identical_trigger_order,
            upkeep_completion,
            ..Self::established()
        })
    }

    pub fn with_verified_stock_priority_fences(
        mut self,
        concession: MarkerPresence,
        post_resolution: MarkerPresence,
    ) -> Result<Self, Error> {
        self.concession_stabilization = PriorityFenceMode::from_marker(
            "priority_concession_stabilization_version",
            concession,
        )?;
        self.post_resolution_priority =
            PriorityFenceMode::from_marker("post_resolution_priority_version", post_resolution)?;
        Ok(self)
    }

    pub(super) fn stabilizes_priority_concessions(self) -> bool {
        !self.concession_stabilization.is_established()
    }

    pub(super) fn tracks_post_resolution_priority(self) -> bool {
        !self.post_resolution_priority.is_established()
    }

    pub fn mulligan_bottom_timing(self) -> MulliganBottomTiming {
        self.mulligan_bottom_timing
    }

    pub fn identical_trigger_order(self) -> IdenticalTriggerOrder {
        self.identical_trigger_order
    }

    pub fn tracks_upkeep_completion(self) -> bool {
        self.upkeep_completion
    }
}

fn unsupported(marker: &str) -> Error {
    Error::unsupported(
        "rules.scheduler_marker",
        marker,
        "Unsupported active scheduler marker",
    )
}
