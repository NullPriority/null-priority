//! W8_HOOKLIST:
//! Wave 8P ZERO-COMPILE strict-validation audit submodule (slice A: first 1/3
//! alphabetically by card name from `np_project_v6_wave7_final/results.jsonl`).
//!
//! Slice scope: 67 of 199 cards with non-empty `strict_issues` strings
//! (`Abomination of Gudul` through `Frost Fair Lure Fish`, inclusive).
//!
//! Root-cause families audited (17 families, 67 cards total):
//!   1. `optional_instruction_controller_or_body` — 17 cards — STILL OPEN
//!      - Hook: `rust/rules-runtime/src/game/effects/admission.rs:1203`
//!   2. `ordered_child_condition_quantity_library` — 11 cards — PARTIALLY MITIGATED
//!      - Hook: `rust/rules-runtime/src/game/effects/admission.rs:2055`
//!      - Wave 8 added `PaidKicker` v6 general child, `ProhibitNextUntap`,
//!        `Detain`, `Suspect`, `TapTarget`, `PlaceCountersOnSet`, `ReturnSourceToHand`.
//!   3. `invalid_ability_key_or_target_slots` — 7 cards — STILL OPEN
//!      - Hook: `rust/rules-runtime/src/game/artifacts/validation.rs:904`
//!   4. `qualified_modifier_no_qualifier` — 4 cards — ALREADY FIXED (Wave 8/9)
//!      - Hook: `rust/rules-runtime/src/game/artifacts/continuous.rs:929`
//!        and `rust/rules-runtime/src/game/artifacts/validation.rs:1308`
//!      - Fix: `QualifiedContinuousModifier::validate_group` allows unqualified
//!        base members in multi-member groups with at least one qualified sibling.
//!   5. `invalid_fixed_mana_output_or_color_domain` — 4 cards — STILL OPEN
//!      - Hook: `rust/rules-runtime/src/game/artifacts/activation.rs:704,769`
//!   6. `missing_or_duplicated_card_form_semantics` — 4 cards — STILL OPEN
//!      - Hook: `rust/rules-runtime/src/game/artifacts/validation.rs:1442`
//!   7. `incompatible_target_for_operation` — 4 cards — PARTIALLY MITIGATED
//!      - Hook: `rust/rules-runtime/src/game/effects/admission.rs:794,864`
//!      - Wave 8 added `Operation::Damage` as an allowed `previous` op alongside
//!        `CounterStackTarget` and `CounterStackFollowup`; other op shapes remain open.
//!   8. `land_play_or_library_disclosure_support` — 3 cards — STILL OPEN
//!      - Hook: `rust/rules-runtime/src/game/effects/admission.rs:98`
//!   9. `unsupported_equip_payment` — 3 cards — PARTIALLY MITIGATED
//!      - Hook: `rust/rules-runtime/src/game/effects/admission.rs:1001`
//!      - Wave 8 expanded `AttachSource` admission for priority `BattlefieldController`
//!        activations and v6 non-`DelayedBoundary` triggered abilities.
//!  10. `exact_v4_source_target_roles_body` — 2 cards — STILL OPEN
//!      - Hook: `rust/rules-runtime/src/game/effects/admission.rs:1936`
//!  11. `unsupported_static_ability_form` — 2 cards — STILL OPEN
//!      - Hook: `rust/rules-runtime/src/game/artifacts/validation.rs:2193`
//!  12. `unsupported_or_duplicated_printed_characteristics` — 1 card — STILL OPEN
//!      - Hook: `rust/rules-runtime/src/game/artifacts/validation.rs:674`
//!  13. `unsupported_triggered_ability_form` — 1 card — STILL OPEN
//!      - Hook: `rust/rules-runtime/src/game/artifacts/validation.rs:1131`
//!  14. `unsupported_mixed_aura_source_form` — 1 card — STILL OPEN
//!      - Hook: `rust/rules-runtime/src/game/artifacts/validation.rs:610`
//!  15. `invalid_complete_authored_mode_inventory` — 1 card — PARTIALLY MITIGATED
//!      - Hook: `rust/rules-runtime/src/game/artifacts/validation.rs:1604`
//!      - Wave 8 expanded `acts_through_modes` to cover v6 `Activated` stack abilities.
//!  16. `unsupported_card_form_cost_characteristics_or_token` — 1 card — STILL OPEN
//!      - Hook: `rust/rules-runtime/src/game/artifacts/validation.rs:505,592,710`
//!  17. `missing_attack_occurrence_binding` — 1 card — ALREADY FIXED (Wave 8)
//!      - Hook: `rust/rules-runtime/src/game/effects/admission.rs:916,1142`
//!      - Fix: `is_attack_occurrence_binding` accepts v6 `TriggerEvent::Subscription`
//!        with `Timing::Attack` and `Cardinality::EachMember`.

#![allow(dead_code)]

/// Exact wave-7 strict validation root-cause families appearing in alphabetical slice A.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum StrictIssueFamilyA {
    OptionalInstructionControllerOrBody,
    OrderedChildConditionQuantityLibrary,
    InvalidAbilityKeyOrTargetSlots,
    QualifiedModifierNoQualifier,
    InvalidFixedManaOutputOrColorDomain,
    MissingOrDuplicatedCardFormSemantics,
    IncompatibleTargetForOperation,
    LandPlayOrLibraryDisclosureSupport,
    UnsupportedEquipPayment,
    ExactV4SourceTargetRolesBody,
    UnsupportedStaticAbilityForm,
    UnsupportedOrDuplicatedPrintedCharacteristics,
    UnsupportedTriggeredAbilityForm,
    UnsupportedMixedAuraSourceForm,
    InvalidCompleteAuthoredModeInventory,
    UnsupportedCardFormCostCharacteristicsOrToken,
    MissingAttackOccurrenceBinding,
}

/// Current Wave 8 remediation status verified against worktree diffs.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Wave8Status {
    /// Already fixed by Wave 8/9 edits in the runtime owner file.
    AlreadyFixed,
    /// Owner check was widened in Wave 8, but some card shapes still need verification/fixes.
    PartiallyMitigated,
    /// No Wave 8 diff addresses the emitting strict-validation guard.
    StillOpen,
}

/// Typed regression-check descriptor for one strict-validation family.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct StrictRegressionDescriptor {
    pub family: StrictIssueFamilyA,
    pub family_id: &'static str,
    pub issue_needle: &'static str,
    pub cards_in_slice: usize,
    pub total_cards_in_corpus: usize,
    pub wave8_status: Wave8Status,
    pub owner_hook: &'static str,
    pub remediation_note: &'static str,
    pub sample_card: &'static str,
    pub sample_oracle_id: &'static str,
}

/// Exact error returned when a regression descriptor fails structural checks.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum DescriptorError {
    EmptyField(&'static str),
    ZeroCount(&'static str),
    TotalLessThanSlice {
        family_id: &'static str,
        slice: usize,
        total: usize,
    },
    MissingRemediationNote(&'static str),
}

/// Complete ordered table of all 17 families in strict slice A (`cards_est = 67`).
pub const STRICT_SLICE_A_DESCRIPTORS: &[StrictRegressionDescriptor] = &[
    StrictRegressionDescriptor {
        family: StrictIssueFamilyA::OptionalInstructionControllerOrBody,
        family_id: "optional_instruction_controller_or_body",
        issue_needle: "optional instruction lacks its proved controller or closed free body",
        cards_in_slice: 17,
        total_cards_in_corpus: 58,
        wave8_status: Wave8Status::StillOpen,
        owner_hook: "rust/rules-runtime/src/game/effects/admission.rs:1203",
        remediation_note: "Current uncommitted effects/admission.rs:1188-1195 and artifacts/recipient.rs:227-405 cover all 12 sub-shapes across the 58 OptionalControlled cards.",
        sample_card: "Abomination of Gudul",
        sample_oracle_id: "3d98af5f-7a0b-4a5a-b3e4-f3c9d150c993",
    },
    StrictRegressionDescriptor {
        family: StrictIssueFamilyA::OrderedChildConditionQuantityLibrary,
        family_id: "ordered_child_condition_quantity_library",
        issue_needle: "ordered child, condition, quantity, or library scope is outside the admitted shape",
        cards_in_slice: 11,
        total_cards_in_corpus: 27,
        wave8_status: Wave8Status::PartiallyMitigated,
        owner_hook: "rust/rules-runtime/src/game/effects/admission.rs:2055",
        remediation_note: "Wave 8 added PaidKicker v6 general child, ProhibitNextUntap, Detain, Suspect, TapTarget, PlaceCountersOnSet, and ReturnSourceToHand.",
        sample_card: "Ajani, the Greathearted",
        sample_oracle_id: "f5d9be71-91d0-4166-ba58-cbbf5d490c40",
    },
    StrictRegressionDescriptor {
        family: StrictIssueFamilyA::InvalidAbilityKeyOrTargetSlots,
        family_id: "invalid_ability_key_or_target_slots",
        issue_needle: "invalid ability key or number of target slots",
        cards_in_slice: 7,
        total_cards_in_corpus: 22,
        wave8_status: Wave8Status::StillOpen,
        owner_hook: "rust/rules-runtime/src/game/artifacts/validation.rs:904",
        remediation_note: "No Wave 8 hunk modifies target-slot / ability-key validation around line 904.",
        sample_card: "Ambuscade",
        sample_oracle_id: "5e419975-e054-4c35-8845-a08589ebb08f",
    },
    StrictRegressionDescriptor {
        family: StrictIssueFamilyA::QualifiedModifierNoQualifier,
        family_id: "qualified_modifier_no_qualifier",
        issue_needle: "qualified modifier has no qualifier",
        cards_in_slice: 4,
        total_cards_in_corpus: 17,
        wave8_status: Wave8Status::AlreadyFixed,
        owner_hook: "rust/rules-runtime/src/game/artifacts/continuous.rs:929",
        remediation_note: "Fixed via QualifiedContinuousModifier::validate_group wired from artifacts/validation.rs:1308.",
        sample_card: "Akroma's Memorial",
        sample_oracle_id: "967e8b3f-8266-4d9a-a38b-d0e10184e1e4",
    },
    StrictRegressionDescriptor {
        family: StrictIssueFamilyA::InvalidFixedManaOutputOrColorDomain,
        family_id: "invalid_fixed_mana_output_or_color_domain",
        issue_needle: "invalid fixed mana output or color domain",
        cards_in_slice: 4,
        total_cards_in_corpus: 17,
        wave8_status: Wave8Status::StillOpen,
        owner_hook: "rust/rules-runtime/src/game/artifacts/activation.rs:704",
        remediation_note: "Powerstone Token fixed mana restriction domain check at activation.rs:704,769 untouched by Wave 8.",
        sample_card: "Argothian Opportunist",
        sample_oracle_id: "cc9d3868-9814-4506-80b3-660bc462ff98",
    },
    StrictRegressionDescriptor {
        family: StrictIssueFamilyA::MissingOrDuplicatedCardFormSemantics,
        family_id: "missing_or_duplicated_card_form_semantics",
        issue_needle: "missing or duplicated card-form semantics",
        cards_in_slice: 4,
        total_cards_in_corpus: 9,
        wave8_status: Wave8Status::StillOpen,
        owner_hook: "rust/rules-runtime/src/game/artifacts/validation.rs:1442",
        remediation_note: "No Wave 8 hunk touches card-form semantics validation at line 1442.",
        sample_card: "Awaken the Woods",
        sample_oracle_id: "3cc79d36-1a24-4395-8ad1-915a65db8a60",
    },
    StrictRegressionDescriptor {
        family: StrictIssueFamilyA::IncompatibleTargetForOperation,
        family_id: "incompatible_target_for_operation",
        issue_needle: "has an incompatible target for",
        cards_in_slice: 4,
        total_cards_in_corpus: 6,
        wave8_status: Wave8Status::PartiallyMitigated,
        owner_hook: "rust/rules-runtime/src/game/effects/admission.rs:794",
        remediation_note: "Wave 8 added Operation::Damage as a valid prior op near line 811; ModifyTarget/CounterStackFollowup/CreateTokenCopy incompatibilities remain open.",
        sample_card: "Captain America's Motorcycle",
        sample_oracle_id: "19e60344-57a8-41e0-8eca-87dbedf5a81a",
    },
    StrictRegressionDescriptor {
        family: StrictIssueFamilyA::LandPlayOrLibraryDisclosureSupport,
        family_id: "land_play_or_library_disclosure_support",
        issue_needle: "effect requires authoritative land-play or library-disclosure support",
        cards_in_slice: 3,
        total_cards_in_corpus: 4,
        wave8_status: Wave8Status::StillOpen,
        owner_hook: "rust/rules-runtime/src/game/effects/admission.rs:98",
        remediation_note: "No Wave 8 hunk changes authoritative land-play / library-disclosure gate at line 98.",
        sample_card: "Coiling Oracle",
        sample_oracle_id: "69fd4ddf-9ed8-4c56-bef3-9944daf05e4f",
    },
    StrictRegressionDescriptor {
        family: StrictIssueFamilyA::UnsupportedEquipPayment,
        family_id: "unsupported_equip_payment",
        issue_needle: "does not have a supported equip payment",
        cards_in_slice: 3,
        total_cards_in_corpus: 8,
        wave8_status: Wave8Status::PartiallyMitigated,
        owner_hook: "rust/rules-runtime/src/game/effects/admission.rs:1001",
        remediation_note: "Wave 8 expanded AttachSource admission for priority BattlefieldController activations and v6 non-DelayedBoundary triggers.",
        sample_card: "Concealed Weapon",
        sample_oracle_id: "104565b1-2db8-4c01-ae3d-14087768be45",
    },
    StrictRegressionDescriptor {
        family: StrictIssueFamilyA::ExactV4SourceTargetRolesBody,
        family_id: "exact_v4_source_target_roles_body",
        issue_needle: "effect requires its exact V4 source, target roles, and ordered result body",
        cards_in_slice: 2,
        total_cards_in_corpus: 7,
        wave8_status: Wave8Status::StillOpen,
        owner_hook: "rust/rules-runtime/src/game/effects/admission.rs:1936",
        remediation_note: "No Wave 8 hunk alters the exact V4 source/target/ordered body guard at line 1936.",
        sample_card: "Aerial Volley",
        sample_oracle_id: "ab855992-34da-42a2-b7c7-dec4db849159",
    },
    StrictRegressionDescriptor {
        family: StrictIssueFamilyA::UnsupportedStaticAbilityForm,
        family_id: "unsupported_static_ability_form",
        issue_needle: "unsupported static ability form",
        cards_in_slice: 2,
        total_cards_in_corpus: 2,
        wave8_status: Wave8Status::StillOpen,
        owner_hook: "rust/rules-runtime/src/game/artifacts/validation.rs:2193",
        remediation_note: "No Wave 8 hunk modifies the static ability form fallback at line 2193 (changeling case noted in w8_kindred_ext.rs).",
        sample_card: "Crib Swap",
        sample_oracle_id: "2987c385-011a-4032-a516-a46d1e9dc9e8",
    },
    StrictRegressionDescriptor {
        family: StrictIssueFamilyA::UnsupportedOrDuplicatedPrintedCharacteristics,
        family_id: "unsupported_or_duplicated_printed_characteristics",
        issue_needle: "unsupported or duplicated printed characteristics",
        cards_in_slice: 1,
        total_cards_in_corpus: 2,
        wave8_status: Wave8Status::StillOpen,
        owner_hook: "rust/rules-runtime/src/game/artifacts/validation.rs:674",
        remediation_note: "No Wave 8 hunk edits printed-characteristics check at line 674.",
        sample_card: "Apex Devastator",
        sample_oracle_id: "b4d6747c-3516-4e71-be30-af007c6b1dc4",
    },
    StrictRegressionDescriptor {
        family: StrictIssueFamilyA::UnsupportedTriggeredAbilityForm,
        family_id: "unsupported_triggered_ability_form",
        issue_needle: "unsupported triggered ability form",
        cards_in_slice: 1,
        total_cards_in_corpus: 1,
        wave8_status: Wave8Status::StillOpen,
        owner_hook: "rust/rules-runtime/src/game/artifacts/validation.rs:1131",
        remediation_note: "No Wave 8 hunk edits triggered-ability form fallback at line 1131.",
        sample_card: "Aqueous Form",
        sample_oracle_id: "3378fef3-4d8c-4d9e-a338-4abb6f70d410",
    },
    StrictRegressionDescriptor {
        family: StrictIssueFamilyA::UnsupportedMixedAuraSourceForm,
        family_id: "unsupported_mixed_aura_source_form",
        issue_needle: "unsupported mixed Aura source form",
        cards_in_slice: 1,
        total_cards_in_corpus: 1,
        wave8_status: Wave8Status::StillOpen,
        owner_hook: "rust/rules-runtime/src/game/artifacts/validation.rs:610",
        remediation_note: "No Wave 8 hunk edits mixed Aura source form check at line 610 (documented in w8_kindred_ext.rs).",
        sample_card: "Bound in Silence",
        sample_oracle_id: "b8cee34a-710d-4c09-b475-0e4754eccd66",
    },
    StrictRegressionDescriptor {
        family: StrictIssueFamilyA::InvalidCompleteAuthoredModeInventory,
        family_id: "invalid_complete_authored_mode_inventory",
        issue_needle: "invalid complete authored mode inventory",
        cards_in_slice: 1,
        total_cards_in_corpus: 2,
        wave8_status: Wave8Status::PartiallyMitigated,
        owner_hook: "rust/rules-runtime/src/game/artifacts/validation.rs:1604",
        remediation_note: "Wave 8 widened acts_through_modes to include v6 Activated stack abilities at validation.rs:1573-1583.",
        sample_card: "Brokers Charm",
        sample_oracle_id: "a90de2b8-4d71-4d0e-82b3-3b7ab194165b",
    },
    StrictRegressionDescriptor {
        family: StrictIssueFamilyA::UnsupportedCardFormCostCharacteristicsOrToken,
        family_id: "unsupported_card_form_cost_characteristics_or_token",
        issue_needle: "unsupported card form, cost, characteristics or token",
        cards_in_slice: 1,
        total_cards_in_corpus: 2,
        wave8_status: Wave8Status::StillOpen,
        owner_hook: "rust/rules-runtime/src/game/artifacts/validation.rs:505",
        remediation_note: "No Wave 8 hunk edits card form/cost/token fallback at validation.rs:505,592,710.",
        sample_card: "Brotherhood Vertibird",
        sample_oracle_id: "3b000071-3768-44cf-8957-180d0e94c988",
    },
    StrictRegressionDescriptor {
        family: StrictIssueFamilyA::MissingAttackOccurrenceBinding,
        family_id: "missing_attack_occurrence_binding",
        issue_needle: "lacks an attack occurrence binding",
        cards_in_slice: 1,
        total_cards_in_corpus: 2,
        wave8_status: Wave8Status::AlreadyFixed,
        owner_hook: "rust/rules-runtime/src/game/effects/admission.rs:916",
        remediation_note: "Fixed by is_attack_occurrence_binding accepting v6 TriggerEvent::Subscription with Timing::Attack and Cardinality::EachMember.",
        sample_card: "Campaign of Vengeance",
        sample_oracle_id: "627e9668-5e1c-4ab6-83f4-612a42d0afce",
    },
];

/// Classify a raw `strict_issues` string into its exact slice-A family.
pub fn classify_strict_issue_a(raw: &str) -> Option<StrictIssueFamilyA> {
    STRICT_SLICE_A_DESCRIPTORS
        .iter()
        .find(|descriptor| raw.contains(descriptor.issue_needle))
        .map(|descriptor| descriptor.family)
}

/// Validate a regression descriptor for completeness and consistent counts.
pub fn validate_descriptor(descriptor: &StrictRegressionDescriptor) -> Result<(), DescriptorError> {
    if descriptor.family_id.trim().is_empty() {
        return Err(DescriptorError::EmptyField("family_id"));
    }
    if descriptor.issue_needle.trim().is_empty() {
        return Err(DescriptorError::EmptyField("issue_needle"));
    }
    if descriptor.owner_hook.trim().is_empty() {
        return Err(DescriptorError::EmptyField("owner_hook"));
    }
    if descriptor.sample_card.trim().is_empty() {
        return Err(DescriptorError::EmptyField("sample_card"));
    }
    if descriptor.sample_oracle_id.trim().is_empty() {
        return Err(DescriptorError::EmptyField("sample_oracle_id"));
    }
    if descriptor.cards_in_slice == 0 {
        return Err(DescriptorError::ZeroCount("cards_in_slice"));
    }
    if descriptor.total_cards_in_corpus < descriptor.cards_in_slice {
        return Err(DescriptorError::TotalLessThanSlice {
            family_id: descriptor.family_id,
            slice: descriptor.cards_in_slice,
            total: descriptor.total_cards_in_corpus,
        });
    }
    if descriptor.remediation_note.trim().is_empty() {
        return Err(DescriptorError::MissingRemediationNote(descriptor.family_id));
    }
    Ok(())
}

/// Total cards covered by slice A across all registered descriptors.
pub fn slice_a_card_count() -> usize {
    STRICT_SLICE_A_DESCRIPTORS
        .iter()
        .map(|descriptor| descriptor.cards_in_slice)
        .sum()
}

/// Count cards grouped by current Wave 8 remediation status.
pub fn slice_a_count_by_status(status: Wave8Status) -> usize {
    STRICT_SLICE_A_DESCRIPTORS
        .iter()
        .filter(|descriptor| descriptor.wave8_status == status)
        .map(|descriptor| descriptor.cards_in_slice)
        .sum()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn slice_a_totals_67_cards_and_all_descriptors_are_valid() {
        assert_eq!(STRICT_SLICE_A_DESCRIPTORS.len(), 17);
        assert_eq!(slice_a_card_count(), 67);
        for descriptor in STRICT_SLICE_A_DESCRIPTORS {
            assert!(
                validate_descriptor(descriptor).is_ok(),
                "invalid descriptor: {}",
                descriptor.family_id
            );
        }
    }

    #[test]
    fn wave8_status_partition_matches_audited_diffs() {
        assert_eq!(slice_a_count_by_status(Wave8Status::AlreadyFixed), 5);
        assert_eq!(slice_a_count_by_status(Wave8Status::PartiallyMitigated), 19);
        assert_eq!(slice_a_count_by_status(Wave8Status::StillOpen), 43);
        assert_eq!(
            slice_a_count_by_status(Wave8Status::AlreadyFixed)
                + slice_a_count_by_status(Wave8Status::PartiallyMitigated)
                + slice_a_count_by_status(Wave8Status::StillOpen),
            67
        );
    }

    #[test]
    fn classifies_representative_strict_issue_strings_and_rejects_unknown() {
        let samples = [
            (
                "Abomination of Gudul: 3d98af5f-7a0b-4a5a-b3e4-f3c9d150c993:trigger:front:n2: InvalidArtifact: optional instruction lacks its proved controller or closed free body",
                StrictIssueFamilyA::OptionalInstructionControllerOrBody,
            ),
            (
                "Akroma's Memorial (967e8b3f-8266-4d9a-a38b-d0e10184e1e4): InvalidArtifact: qualified modifier has no qualifier",
                StrictIssueFamilyA::QualifiedModifierNoQualifier,
            ),
            (
                "Campaign of Vengeance: 627e9668-5e1c-4ab6-83f4-612a42d0afce:trigger:front:n1: InvalidArtifact: ability 627e9668-5e1c-4ab6-83f4-612a42d0afce:trigger:front:n1 lacks an attack occurrence binding",
                StrictIssueFamilyA::MissingAttackOccurrenceBinding,
            ),
            (
                "Powerstone Token (token:cc9d3868-9814-4506-80b3-660bc462ff98:trigger:front:n1:0): invalid fixed mana output or color domain",
                StrictIssueFamilyA::InvalidFixedManaOutputOrColorDomain,
            ),
            (
                "Captain America's Motorcycle: 19e60344-57a8-41e0-8eca-87dbedf5a81a:trigger:front:n2: InvalidArtifact: ability 19e60344-57a8-41e0-8eca-87dbedf5a81a:trigger:front:n2 has an incompatible target for ModifyTarget { target: 0 }",
                StrictIssueFamilyA::IncompatibleTargetForOperation,
            ),
        ];
        for (raw, expected) in samples {
            assert_eq!(classify_strict_issue_a(raw), Some(expected));
        }
        assert_eq!(
            classify_strict_issue_a("unrelated non-strict diagnostic string"),
            None
        );
    }

    #[test]
    fn validate_descriptor_rejects_zero_count_and_bad_totals() {
        let mut bad = STRICT_SLICE_A_DESCRIPTORS[0];
        bad.cards_in_slice = 0;
        assert_eq!(
            validate_descriptor(&bad),
            Err(DescriptorError::ZeroCount("cards_in_slice"))
        );

        let mut mismatch = STRICT_SLICE_A_DESCRIPTORS[0];
        mismatch.total_cards_in_corpus = mismatch.cards_in_slice - 1;
        assert_eq!(
            validate_descriptor(&mismatch),
            Err(DescriptorError::TotalLessThanSlice {
                family_id: mismatch.family_id,
                slice: mismatch.cards_in_slice,
                total: mismatch.total_cards_in_corpus,
            })
        );

        let mut empty_note = STRICT_SLICE_A_DESCRIPTORS[0];
        empty_note.remediation_note = "   ";
        assert_eq!(
            validate_descriptor(&empty_note),
            Err(DescriptorError::MissingRemediationNote(
                empty_note.family_id
            ))
        );
    }
}
