//! W8_HOOKLIST:
//! Wave 8P ZERO-COMPILE strict-validation audit module (middle 1/3 by normalized
//! reason cluster) derived from `np_project_v6_wave7_final/results.jsonl`.
//!
//! Slice definition:
//!   - Corpus: `np_project_v6_wave7_final/results.jsonl` (36,929 lines; 199 total
//!     `strict_issues` strings across 25 normalized root-cause reason families).
//!   - Slice: middle 1/3 of normalized reason clusters (ranks #9..#17, 0-based 8..16).
//!   - Families covered: 9 exact root-cause families.
//!   - Total exact strict issues / cards in slice: 24.
//!
//! Families & Wave 8 status:
//!   1. `incompatible_target_for_op` (6 cards, `StillOpen`)
//!      - Emitter: `rust/rules-runtime/src/game/effects/admission.rs:794,864`
//!   2. `land_play_or_library_disclosure` (4 cards, `StillOpen`)
//!      - Emitter: `rust/rules-runtime/src/game/effects/admission.rs:98`
//!   3. `attack_occurrence_binding_missing` (2 cards, `PartiallyAddressedStillOpen`)
//!      - Emitter: `rust/rules-runtime/src/game/effects/admission.rs:916,1142`
//!      - Related Wave 8 edit: `w8f_04_effects_batch_attack.json` (`effects/batch.rs`)
//!   4. `target_controller_token_preceding_removal` (2 cards, `PartiallyAddressedStillOpen`)
//!      - Emitter: `rust/rules-runtime/src/game/effects/admission.rs:818`
//!      - Related Wave 8 edit: `w8b_39_zone_results.json` (`effects/zone_results.rs`)
//!   5. `cast_price_qualifier_scope` (2 cards, `StillOpen`)
//!      - Emitter: `rust/rules-runtime/src/game/artifacts/validation.rs:1189,1196,1210`
//!   6. `entry_rule_v5_or_duplicate_axis` (2 cards, `StillOpen`)
//!      - Emitter: `rust/rules-runtime/src/game/artifacts/validation.rs:1915`
//!   7. `invalid_authored_mode_inventory` (2 cards, `StillOpen`)
//!      - Emitter: `rust/rules-runtime/src/game/artifacts/validation.rs:1604`
//!   8. `parent_instruction_derivative_mismatch` (2 cards, `PartiallyAddressedStillOpen`)
//!      - Emitter: `rust/rules-runtime/src/game/artifacts/validation.rs:2273`
//!      - Related Wave 8 edit: `w8d_08_derivative_address.json` (`artifacts/derivative_address.rs`)
//!   9. `unsupported_card_form_cost_or_token` (2 cards, `PartiallyAddressedStillOpen`)
//!      - Emitter: `rust/rules-runtime/src/game/artifacts/validation.rs:505,592,710`
//!      - Related Wave 8 state: CR 301.7b Vehicle P/T & combat-keyword helpers in
//!        `artifacts/validation.rs:456-475,696-702`
//!
//! Integration registration (not performed in zero-compile edit):
//! ```ignore
//! mod w8_strict_audit_b;
//! ```
//!
//! Zero card-name dispatch, zero `todo!`/`unimplemented!`, zero edits to existing files.

use serde::{Deserialize, Serialize};

/// Audit tier for Wave 8P strict-validation reporting.
pub const STRICT_AUDIT_TIER: &str = "strict";

/// Normalized cluster rank window covered by this slice (1-based inclusive).
pub const CLUSTER_RANK_WINDOW: (u16, u16) = (9, 17);

/// Exact number of `strict_issues` strings / cards in this middle 1/3 slice.
pub const SLICE_CARDS_EST: usize = 24;

/// Resolution status of a strict-validation root-cause family relative to Wave 8 edits.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Wave8StrictStatus {
    /// Fully resolved by Wave 8 edits and no longer gated by strict admission/validation.
    FixedByWave8,
    /// Related runtime/addressing support landed in Wave 8, but the strict gate remains open.
    PartiallyAddressedStillOpen,
    /// No Wave 8 fix removes the strict admission/validation rejection yet.
    StillOpen,
}

/// Source layer where the strict diagnostic is emitted.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum StrictEmitterLayer {
    EffectsAdmission,
    ArtifactValidation,
}

/// Typed regression-check descriptor for a single strict-validation root-cause family.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StrictRegressionDescriptor {
    pub family_id: String,
    pub normalized_rank: u16,
    pub cards_est: usize,
    pub tier: String,
    pub emitter_layer: StrictEmitterLayer,
    pub emitter_location: String,
    pub message_needle: String,
    pub wave8_status: Wave8StrictStatus,
    pub related_wave8_report: Option<String>,
    pub regression_invariant: String,
    pub min_schema_version: u16,
}

impl StrictRegressionDescriptor {
    /// Returns true if a raw `strict_issues` string belongs to this root-cause family.
    pub fn matches_issue(&self, issue: &str) -> bool {
        issue.contains(&self.message_needle)
    }

    /// Returns true if the family still requires strict-gate follow-up work.
    pub fn is_open(&self) -> bool {
        !matches!(self.wave8_status, Wave8StrictStatus::FixedByWave8)
    }
}

/// Static catalog row backing the typed descriptors without runtime allocation overhead.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct StrictFamilySpec {
    pub family_id: &'static str,
    pub normalized_rank: u16,
    pub cards_est: usize,
    pub emitter_layer: StrictEmitterLayer,
    pub emitter_location: &'static str,
    pub message_needle: &'static str,
    pub wave8_status: Wave8StrictStatus,
    pub related_wave8_report: Option<&'static str>,
    pub regression_invariant: &'static str,
    pub min_schema_version: u16,
}

impl StrictFamilySpec {
    pub fn to_descriptor(self) -> StrictRegressionDescriptor {
        StrictRegressionDescriptor {
            family_id: self.family_id.to_owned(),
            normalized_rank: self.normalized_rank,
            cards_est: self.cards_est,
            tier: STRICT_AUDIT_TIER.to_owned(),
            emitter_layer: self.emitter_layer,
            emitter_location: self.emitter_location.to_owned(),
            message_needle: self.message_needle.to_owned(),
            wave8_status: self.wave8_status,
            related_wave8_report: self.related_wave8_report.map(str::to_owned),
            regression_invariant: self.regression_invariant.to_owned(),
            min_schema_version: self.min_schema_version,
        }
    }
}

/// Middle 1/3 normalized `strict_issues` root-cause families (ranks #9..#17, 24 cards total).
pub const STRICT_AUDIT_B_FAMILIES: &[StrictFamilySpec] = &[
    StrictFamilySpec {
        family_id: "incompatible_target_for_op",
        normalized_rank: 9,
        cards_est: 6,
        emitter_layer: StrictEmitterLayer::EffectsAdmission,
        emitter_location: "rust/rules-runtime/src/game/effects/admission.rs:794,864",
        message_needle: "has an incompatible target for ",
        wave8_status: Wave8StrictStatus::StillOpen,
        related_wave8_report: None,
        regression_invariant: "operation_target_is_supported must align with declared slot predicates across ModifyTarget, CreateDamagePreventionShield, Damage, CreateTokenCopy, and CounterStackFollowup under schema v6",
        min_schema_version: 6,
    },
    StrictFamilySpec {
        family_id: "land_play_or_library_disclosure",
        normalized_rank: 10,
        cards_est: 4,
        emitter_layer: StrictEmitterLayer::EffectsAdmission,
        emitter_location: "rust/rules-runtime/src/game/effects/admission.rs:98",
        message_needle: "effect requires authoritative land-play or library-disclosure support",
        wave8_status: Wave8StrictStatus::StillOpen,
        related_wave8_report: None,
        regression_invariant: "Operation::AdditionalLandPlay and LibraryInstruction::RevealLandOrHand require authoritative runtime support before admission gate removal",
        min_schema_version: 6,
    },
    StrictFamilySpec {
        family_id: "attack_occurrence_binding_missing",
        normalized_rank: 11,
        cards_est: 2,
        emitter_layer: StrictEmitterLayer::EffectsAdmission,
        emitter_location: "rust/rules-runtime/src/game/effects/admission.rs:916,1142",
        message_needle: "lacks an attack occurrence binding",
        wave8_status: Wave8StrictStatus::PartiallyAddressedStillOpen,
        related_wave8_report: Some("w8f_04_effects_batch_attack.json"),
        regression_invariant: "DeclaredAttack DamageTo/LifeBatch consumers require is_attack_occurrence_binding to accept the trigger event shape alongside Binding::bind_players",
        min_schema_version: 6,
    },
    StrictFamilySpec {
        family_id: "target_controller_token_preceding_removal",
        normalized_rank: 12,
        cards_est: 2,
        emitter_layer: StrictEmitterLayer::EffectsAdmission,
        emitter_location: "rust/rules-runtime/src/game/effects/admission.rs:818",
        message_needle: "target-controller token lacks preceding destruction or exile of the same target",
        wave8_status: Wave8StrictStatus::PartiallyAddressedStillOpen,
        related_wave8_report: Some("w8b_39_zone_results.json"),
        regression_invariant: "admission.rs target_controller_slot predecessor check must stay in parity with zone_results.rs departure demands (including ReturnToHand + LifeBatch)",
        min_schema_version: 6,
    },
    StrictFamilySpec {
        family_id: "cast_price_qualifier_scope",
        normalized_rank: 13,
        cards_est: 2,
        emitter_layer: StrictEmitterLayer::ArtifactValidation,
        emitter_location: "rust/rules-runtime/src/game/artifacts/validation.rs:1189,1196,1210",
        message_needle: "cast price qualifier is outside this versioned prospective source scope",
        wave8_status: Wave8StrictStatus::StillOpen,
        related_wave8_report: None,
        regression_invariant: "CastCost modifiers with prospective stack predicates or quantities must explicitly pass versioned v5/v6 scope checks",
        min_schema_version: 6,
    },
    StrictFamilySpec {
        family_id: "entry_rule_v5_or_duplicate_axis",
        normalized_rank: 14,
        cards_est: 2,
        emitter_layer: StrictEmitterLayer::ArtifactValidation,
        emitter_location: "rust/rules-runtime/src/game/artifacts/validation.rs:1915",
        message_needle: "entry rule requires schema-v5 or repeats an authored entry axis",
        wave8_status: Wave8StrictStatus::StillOpen,
        related_wave8_report: None,
        regression_invariant: "Entry rules must carry schema >= 5 when using choice carriers or multiple rules and must never duplicate rule.stacking_axis()",
        min_schema_version: 5,
    },
    StrictFamilySpec {
        family_id: "invalid_authored_mode_inventory",
        normalized_rank: 15,
        cards_est: 2,
        emitter_layer: StrictEmitterLayer::ArtifactValidation,
        emitter_location: "rust/rules-runtime/src/game/artifacts/validation.rs:1604",
        message_needle: "invalid complete authored mode inventory",
        wave8_status: Wave8StrictStatus::StillOpen,
        related_wave8_report: None,
        regression_invariant: "Modal abilities must satisfy mode_count bounds, 2..=16 modes, valid sequential mode ids, non-empty instructions, and target_slots_within_limit",
        min_schema_version: 6,
    },
    StrictFamilySpec {
        family_id: "parent_instruction_derivative_mismatch",
        normalized_rank: 16,
        cards_est: 2,
        emitter_layer: StrictEmitterLayer::ArtifactValidation,
        emitter_location: "rust/rules-runtime/src/game/artifacts/validation.rs:2273",
        message_needle: "parent instruction does not create this exact derivative",
        wave8_status: Wave8StrictStatus::PartiallyAddressedStillOpen,
        related_wave8_report: Some("w8d_08_derivative_address.json"),
        regression_invariant: "Every derivative token template must resolve via derivative_address to the exact parent instruction path whose token_definition matches token.id",
        min_schema_version: 6,
    },
    StrictFamilySpec {
        family_id: "unsupported_card_form_cost_or_token",
        normalized_rank: 17,
        cards_est: 2,
        emitter_layer: StrictEmitterLayer::ArtifactValidation,
        emitter_location: "rust/rules-runtime/src/game/artifacts/validation.rs:505,592,710",
        message_needle: "unsupported card form, cost, characteristics or token",
        wave8_status: Wave8StrictStatus::PartiallyAddressedStillOpen,
        related_wave8_report: None,
        regression_invariant: "Non-creature keyword gating, printed P/T parity (including CR 301.7b Vehicles), and card-type/cost combinations must validate consistently under schema v6",
        min_schema_version: 6,
    },
];

/// Classifies a raw `strict_issues` string against the middle 1/3 root-cause families.
pub fn classify_strict_issue_b(issue: &str) -> Option<&'static StrictFamilySpec> {
    STRICT_AUDIT_B_FAMILIES
        .iter()
        .find(|spec| issue.contains(spec.message_needle))
}

/// Returns the total `cards_est` summed across all descriptors in this slice.
pub fn total_cards_est() -> usize {
    STRICT_AUDIT_B_FAMILIES.iter().map(|spec| spec.cards_est).sum()
}

/// Builds owned serializable descriptors for all families matching the given Wave 8 status.
pub fn descriptors_by_status(status: Wave8StrictStatus) -> Vec<StrictRegressionDescriptor> {
    STRICT_AUDIT_B_FAMILIES
        .iter()
        .copied()
        .filter(|spec| spec.wave8_status == status)
        .map(StrictFamilySpec::to_descriptor)
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn middle_slice_accounts_for_all_24_strict_issues_and_exact_cards_est() {
        assert_eq!(STRICT_AUDIT_B_FAMILIES.len(), 9);
        assert_eq!(total_cards_est(), SLICE_CARDS_EST);
        assert_eq!(CLUSTER_RANK_WINDOW, (9, 17));
        for (idx, spec) in STRICT_AUDIT_B_FAMILIES.iter().enumerate() {
            assert_eq!(spec.normalized_rank, 9 + idx as u16);
            assert!(!spec.family_id.is_empty());
            assert!(!spec.emitter_location.is_empty());
            assert!(!spec.message_needle.is_empty());
            assert!(!spec.regression_invariant.is_empty());
        }
    }

    #[test]
    fn classify_strict_issue_b_matches_each_family_and_rejects_out_of_slice() {
        let samples = [
            (
                "ability 19e60344-57a8-41e0-8eca-87dbedf5a81a:trigger:front:n2 has an incompatible target for ModifyTarget { target: 0 }",
                "incompatible_target_for_op",
            ),
            (
                "InvalidArtifact: effect requires authoritative land-play or library-disclosure support",
                "land_play_or_library_disclosure",
            ),
            (
                "InvalidArtifact: ability f02557b0-f422-48cb-875e-2c814c39967d:trigger:front:n2 lacks an attack occurrence binding",
                "attack_occurrence_binding_missing",
            ),
            (
                "InvalidArtifact: target-controller token lacks preceding destruction or exile of the same target",
                "target_controller_token_preceding_removal",
            ),
            (
                "cast price qualifier is outside this versioned prospective source scope",
                "cast_price_qualifier_scope",
            ),
            (
                "entry rule requires schema-v5 or repeats an authored entry axis",
                "entry_rule_v5_or_duplicate_axis",
            ),
            (
                "invalid complete authored mode inventory",
                "invalid_authored_mode_inventory",
            ),
            (
                "parent instruction does not create this exact derivative",
                "parent_instruction_derivative_mismatch",
            ),
            (
                "unsupported card form, cost, characteristics or token",
                "unsupported_card_form_cost_or_token",
            ),
        ];

        for (issue, expected_id) in samples {
            let matched = classify_strict_issue_b(issue)
                .expect("sample strict issue should match a middle-slice family");
            assert_eq!(matched.family_id, expected_id);
        }

        assert!(classify_strict_issue_b("invalid fixed mana output or color domain").is_none());
        assert!(classify_strict_issue_b("unsupported mixed Aura source form").is_none());
    }

    #[test]
    fn wave8_partial_fixes_are_distinguished_from_fully_open_families() {
        let fixed = descriptors_by_status(Wave8StrictStatus::FixedByWave8);
        let partial = descriptors_by_status(Wave8StrictStatus::PartiallyAddressedStillOpen);
        let open = descriptors_by_status(Wave8StrictStatus::StillOpen);

        assert!(fixed.is_empty());
        assert_eq!(partial.len(), 4);
        assert_eq!(open.len(), 5);
        assert_eq!(
            partial.iter().map(|d| d.cards_est).sum::<usize>()
                + open.iter().map(|d| d.cards_est).sum::<usize>(),
            SLICE_CARDS_EST
        );
        assert!(partial.iter().all(StrictRegressionDescriptor::is_open));
        assert!(open.iter().all(StrictRegressionDescriptor::is_open));
    }

    #[test]
    fn descriptor_round_trip_serde_and_deny_unknown_fields() {
        let descriptor = STRICT_AUDIT_B_FAMILIES[0].to_descriptor();
        let json = serde_json::to_string(&descriptor).expect("descriptor should serialize");
        let parsed: StrictRegressionDescriptor =
            serde_json::from_str(&json).expect("descriptor should deserialize");
        assert_eq!(parsed, descriptor);
        assert_eq!(parsed.tier, STRICT_AUDIT_TIER);

        let mut value: serde_json::Value =
            serde_json::from_str(&json).expect("descriptor JSON should parse as Value");
        value
            .as_object_mut()
            .expect("descriptor JSON should be an object")
            .insert("unexpected".to_owned(), serde_json::Value::Bool(true));
        assert!(serde_json::from_value::<StrictRegressionDescriptor>(value).is_err());
    }
}
