//! Thin forwarding shim over `np_rules_scheduler_flows::opening`.

pub use np_rules_scheduler_flows::opening::{
    BottomCohortExt, MulliganStatus, OpeningDecisionKind, OpeningDecisionScope,
    OpeningHandAction, OpeningHandActionKind, OpeningHandReply, mulligan_penalty, mulligan_round,
    mulligan_status, opening_decision_scope,
};

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::state::SeatId;
    use np_rules_scheduler_flows::opening::OpeningHandCohort;

    #[test]
    fn opening_hand_cohort_serde_omits_empty_responses_and_rejects_unknown_fields() {
        let cohort = OpeningHandCohort {
            actors: vec![SeatId(0), SeatId(1)],
            responses: Vec::new(),
        };
        let value = serde_json::to_value(&cohort).unwrap();
        assert!(value.get("responses").is_none());
        assert_eq!(
            serde_json::from_value::<OpeningHandCohort>(value).unwrap(),
            cohort
        );
        assert!(serde_json::from_str::<OpeningHandCohort>("{}").is_err());
        assert!(
            serde_json::from_value::<OpeningHandCohort>(serde_json::json!({
                "actors": [0],
                "extra": true
            }))
            .is_err()
        );
    }
}
