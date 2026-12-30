//! Immutable scheduler behavior selected by the verified rules profile.

use crate::game::rules_profile::{ConfigMarker, MarkerPresence, StateMarker};
use crate::game::wire::Error;
use serde::{Deserialize, Serialize};

const UPKEEP_COMPLETION_MARKER: &str = "upkeep_completion_version";

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum MulliganBottomTiming {
    #[default]
    NativeCombinedKeep,
    AtKeep,
    AfterRedraw,
}

impl MulliganBottomTiming {
    fn from_marker(presence: MarkerPresence) -> Result<Self, Error> {
        let marker = ConfigMarker::MulliganBottomOnKeepVersion;
        match presence {
            MarkerPresence::Absent => Ok(Self::AfterRedraw),
            MarkerPresence::Version(1) if marker.supported_value() == Some(1) => Ok(Self::AtKeep),
            MarkerPresence::Null | MarkerPresence::Version(_) => {
                Err(unsupported(marker.wire_name()))
            }
        }
    }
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

impl IdenticalTriggerOrder {
    fn from_marker(presence: MarkerPresence) -> Result<Self, Error> {
        let marker = ConfigMarker::IdenticalTriggerOrderVersion;
        match presence {
            MarkerPresence::Absent => Ok(Self::AskController),
            MarkerPresence::Version(1) => Ok(Self::ExactOccurrences),
            MarkerPresence::Version(2) => Ok(Self::IgnoreUnusedDrawOrdinals),
            MarkerPresence::Null | MarkerPresence::Version(_) => {
                Err(unsupported(marker.wire_name()))
            }
        }
    }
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
        if parse_version_one_flag(marker, presence)? {
            Ok(Self::VersionOne)
        } else {
            Ok(Self::Established)
        }
    }

    fn is_established(&self) -> bool {
        *self == Self::Established
    }
}

fn parse_version_one_flag(marker: &str, presence: MarkerPresence) -> Result<bool, Error> {
    match presence {
        MarkerPresence::Absent => Ok(false),
        MarkerPresence::Version(1) => Ok(true),
        MarkerPresence::Null | MarkerPresence::Version(_) => Err(unsupported(marker)),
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

    pub fn verified_stock(
        mulligan: MarkerPresence,
        identical_order: MarkerPresence,
        upkeep: MarkerPresence,
    ) -> Result<Self, Error> {
        let mulligan_bottom_timing = MulliganBottomTiming::from_marker(mulligan)?;
        let identical_trigger_order = IdenticalTriggerOrder::from_marker(identical_order)?;
        let upkeep_completion = parse_version_one_flag(UPKEEP_COMPLETION_MARKER, upkeep)?;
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
            StateMarker::PriorityConcessionStabilizationVersion.wire_name(),
            concession,
        )?;
        self.post_resolution_priority = PriorityFenceMode::from_marker(
            StateMarker::PostResolutionPriorityVersion.wire_name(),
            post_resolution,
        )?;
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn marker_decoders_fail_closed_for_null_and_unknown_versions() {
        let modes = SchedulerRuleModes::verified_stock(
            MarkerPresence::Absent,
            MarkerPresence::Absent,
            MarkerPresence::Absent,
        )
        .unwrap();
        assert_eq!(
            modes.mulligan_bottom_timing(),
            MulliganBottomTiming::AfterRedraw
        );
        assert_eq!(
            modes.identical_trigger_order(),
            IdenticalTriggerOrder::AskController
        );
        assert!(!modes.tracks_upkeep_completion());
        assert!(!modes.stabilizes_priority_concessions());
        assert!(!modes.tracks_post_resolution_priority());

        let upgraded = SchedulerRuleModes::verified_stock(
            MarkerPresence::Version(1),
            MarkerPresence::Version(2),
            MarkerPresence::Version(1),
        )
        .unwrap()
        .with_verified_stock_priority_fences(MarkerPresence::Version(1), MarkerPresence::Version(1))
        .unwrap();
        assert_eq!(upgraded, SchedulerRuleModes::current());

        assert!(
            SchedulerRuleModes::verified_stock(
                MarkerPresence::Null,
                MarkerPresence::Absent,
                MarkerPresence::Absent,
            )
            .is_err()
        );
        assert!(
            SchedulerRuleModes::verified_stock(
                MarkerPresence::Version(2),
                MarkerPresence::Absent,
                MarkerPresence::Absent,
            )
            .is_err()
        );
        assert!(
            SchedulerRuleModes::verified_stock(
                MarkerPresence::Absent,
                MarkerPresence::Version(0),
                MarkerPresence::Absent,
            )
            .is_err()
        );
        assert!(
            SchedulerRuleModes::verified_stock(
                MarkerPresence::Absent,
                MarkerPresence::Version(3),
                MarkerPresence::Absent,
            )
            .is_err()
        );
        assert!(
            SchedulerRuleModes::verified_stock(
                MarkerPresence::Absent,
                MarkerPresence::Null,
                MarkerPresence::Absent,
            )
            .is_err()
        );
        assert!(
            SchedulerRuleModes::verified_stock(
                MarkerPresence::Absent,
                MarkerPresence::Absent,
                MarkerPresence::Version(2),
            )
            .is_err()
        );
        assert!(
            modes
                .with_verified_stock_priority_fences(MarkerPresence::Null, MarkerPresence::Absent)
                .is_err()
        );
        assert!(
            modes
                .with_verified_stock_priority_fences(
                    MarkerPresence::Absent,
                    MarkerPresence::Version(2),
                )
                .is_err()
        );
    }

    #[test]
    fn serde_omits_established_fences_and_rejects_missing_base_fields() {
        let established = SchedulerRuleModes::established();
        let json = serde_json::to_value(established).unwrap();
        assert!(json.get("concession_stabilization").is_none());
        assert!(json.get("post_resolution_priority").is_none());
        assert_eq!(
            serde_json::from_value::<SchedulerRuleModes>(json).unwrap(),
            established
        );

        let current = SchedulerRuleModes::current();
        let current_json = serde_json::to_value(current).unwrap();
        assert_eq!(
            serde_json::from_value::<SchedulerRuleModes>(current_json).unwrap(),
            current
        );

        assert!(serde_json::from_str::<SchedulerRuleModes>("{}").is_err());
        assert!(
            serde_json::from_value::<SchedulerRuleModes>(serde_json::json!({
                "mulligan_bottom_timing": "at_keep",
                "identical_trigger_order": "exact_occurrences",
                "upkeep_completion": true,
                "unknown_field": 1
            }))
            .is_err()
        );
    }
}
