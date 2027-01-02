//! Thin forwarding shim over `np_rules_scheduler_core::scheduler::rule_modes`.

pub use np_rules_scheduler_core::scheduler::rule_modes::{
    IdenticalTriggerOrder, IdenticalTriggerOrderExt, MulliganBottomTiming,
    MulliganBottomTimingExt, PriorityFenceModeExt, SchedulerRuleModes, SchedulerRuleModesExt,
};

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::rules_profile::MarkerPresence;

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
