//! W8_HOOKLIST:
//! // Wave 8P (`w8_strict_audit_c`) — additive zero-compile strict-validation audit module
//! // covering the last 1/3 of `strict_issues` reason clusters mined from
//! // `np_project_v6_wave7_final/results.jsonl` (199 total `strict_issues` strings across
//! // 30 raw reason strings / 25 collapsed root-cause families).
//! //
//! // Slice C owns the 9 tail collapsed families (indices 16..=24 by frequency descending,
//! // 12 exact cards total; also strictly contains all 10 raw singleton clusters 20..=29
//! // except the 2 `incompatible target` singletons grouped with family 8):
//! //   1. `unsupported card form, cost, characteristics or token` (2)
//! //      - Brotherhood Vertibird (`3b000071-3768-44cf-8957-180d0e94c988`)
//! //      - Lumbering Worldwagon (`7e60a641-1f2d-45ff-b3f2-d389be938b22`)
//! //      Owner: `artifacts/validation.rs:695-710` (`vehicle_printed_pt` rejects `*/*` Vehicles)
//! //   2. `unsupported or duplicated printed characteristics` (2)
//! //      - Maelstrom Wanderer (`ad9b7fbc-61c8-43ee-a65c-99206fd1e4df`)
//! //      - Apex Devastator (`b4d6747c-3516-4e71-be30-af007c6b1dc4`)
//! //      Owner: `artifacts/validation.rs:658-674` (`!unique(&card.keywords)` rejects multi-cascade)
//! //   3. `unsupported static ability form` (2)
//! //      - Demolition Stomper (`282e5e5f-365a-4e11-aeac-ead71d1cf68a`)
//! //      - Crib Swap (`2987c385-011a-4032-a516-a46d1e9dc9e8`)
//! //      Owner: `artifacts/validation.rs:2187-2195` (`check_static_shell`)
//! //   4. `invalid dynamic creature selection modifier` (1)
//! //      - Haldir, Lórien Lieutenant (`653217b1-1e92-49a7-81d9-fc4d70d4f27f`)
//! //      Owner: `effects/admission.rs:1264-1278`
//! //   5. `invalid fixed creature selection modifier` (1)
//! //      - Gnarling Targ (`1fc59e37-0dc0-4e24-af71-6bab4a2b56ca`)
//! //      Owner: `effects/admission.rs:1245-1261`
//! //   6. `cast permission requires a V5 printed spell source` (1)
//! //      - Zoetic Cavern (`3763de30-28e1-4689-a71c-07d2fea3a466`)
//! //      Owner: `artifacts/validation.rs:928-935` (`land` rejected for `CastPermission`)
//! //   7. `unsupported mixed Aura source form` (1)
//! //      - Bound in Silence (`b8cee34a-710d-4c09-b475-0e4754eccd66`)
//! //      Owner: `artifacts/validation.rs:603-611` (`card.card_types != [Enchantment]`)
//! //   8. `unsupported triggered ability form` (1)
//! //      - Aqueous Form (`3378fef3-4d8c-4d9e-a338-4abb6f70d410`)
//! //      Owner: `artifacts/validation.rs:1118-1132`
//! //   9. `zero stack payment requires the exact V4 ordinary Equip result` (1)
//! //      - Puresteel Paladin (`74a62c7b-4753-4af2-b7a1-9a4ae8988801`)
//! //      Owner: `artifacts/validation.rs:1098-1114`
//! //
//! // Wire-up hook (no existing files modified by this audit):
//! //   1. `lowering/mod.rs`: `mod w8_strict_audit_c;`
//! //   2. Reuse `STRICT_AUDIT_C_FAMILIES`, `STRICT_AUDIT_C_CARDS`, and
//! //      `evaluate_regression_check` when landing targeted fixes in
//! //      `artifacts/validation.rs` and `effects/admission.rs`.
//! //
//! // Wave 8 fix verification (`git diff` on `validation.rs` and `admission.rs`):
//! //   - ALL 9 tail families remain `StillOpen` at the strict validator/admission boundary.
//! //   - `w8_kindred_ext.rs` already catalogues *Bound in Silence* and *Crib Swap* in its
//! //     spec list, but has NOT yet relaxed `validation.rs:610` or `validation.rs:2193`.

#![allow(dead_code)]

/// Exact root-cause family identifier for the last 1/3 of `strict_issues` clusters.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub(crate) enum StrictFamilyIdC {
    VehicleStatDefinitionPt,
    DuplicatePrintedKeywords,
    UnsupportedStaticShell,
    InvalidDynamicSelectionModifier,
    InvalidFixedSelectionModifier,
    CastPermissionOnLandSource,
    MixedKindredAuraSourceForm,
    UnsupportedTriggeredAbilityForm,
    ZeroStackPaymentNonOrdinaryEquip,
}

/// Whether Wave 8 edits in the current worktree have already resolved the strict gate.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub(crate) enum Wave8FixStatus {
    /// Gate was relaxed/fixed by a Wave 8 edit in `validation.rs` or `admission.rs`.
    AlreadyFixed,
    /// Spec exists in a Wave 8 lowering module, but strict validator/admission still rejects it.
    CataloguedOnlyStillOpen,
    /// No Wave 8 edit addresses this strict validator/admission guard yet.
    StillOpen,
}

/// Module owning the strict check that rejects the card.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub(crate) enum StrictValidatorOwner {
    ArtifactsValidation,
    EffectsAdmission,
}

/// Typed regression-check input mirroring the exact invariant tested at the validator boundary.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum StrictRegressionCheckC {
    /// CR 301.7b: Artifact Vehicle with `power_definitions == 1 && toughness_definitions == 1`
    /// and no printed fixed P/T (`*/*` Vehicle stat definition).
    VehicleStatDefinition {
        schema_version: u16,
        is_artifact_vehicle: bool,
        has_power_stat_def: bool,
        has_toughness_stat_def: bool,
        has_printed_power: bool,
        has_printed_toughness: bool,
    },
    /// CR 702.85b: Multiple instances of a repeatable printed keyword (e.g. Cascade).
    RepeatableKeywordInstances {
        schema_version: u16,
        has_duplicate_keywords: bool,
        all_duplicates_are_repeatable: bool,
    },
    /// Static shell gate (`check_static_shell`) for Instant/Sorcery changeling or Vehicle evasion.
    StaticShellForm {
        schema_version: u16,
        is_instant_or_sorcery: bool,
        is_changeling_cda: bool,
        has_static_shell: bool,
    },
    /// `ModifySelectionDynamic` battlefield creature predicate validation.
    DynamicSelectionModifier {
        schema_version: u16,
        battlefield_only: bool,
        is_creature_or_subtype_only: bool,
        keywords_unique: bool,
    },
    /// `ModifySelection` fixed modifier validation.
    FixedSelectionModifier {
        schema_version: u16,
        battlefield_only: bool,
        is_creature_or_subtype_only_v6: bool,
        keyword_only: bool,
        modifier_is_valid: bool,
    },
    /// `CastPermission` on a printed Land source (e.g. Morph on Zoetic Cavern).
    CastPermissionSource {
        schema_version: u16,
        is_land: bool,
        is_token: bool,
        is_face_down_permission: bool,
    },
    /// Kindred Aura (`[Kindred, Enchantment]` with subtype `aura`, no equipment/fortification).
    MixedAuraSource {
        schema_version: u16,
        has_enchantment: bool,
        has_only_enchantment_and_kindred: bool,
        has_equipment_or_fortification: bool,
    },
    /// Triggered ability gate (`is_closed`, schema version, and equipment requirement).
    TriggeredAbilityGate {
        schema_version: u16,
        is_closed: bool,
        has_instructions_or_modes: bool,
        requires_equipment: bool,
        is_equipment_source: bool,
    },
    /// Zero-mana Equip activation granted outside ordinary Equipment context.
    ZeroStackPaymentEquip {
        schema_version: u16,
        has_any_payment: bool,
        is_ordinary_equip: bool,
        is_granted_zero_equip_rule: bool,
    },
}

/// Outcome of evaluating a strict regression check against the current Wave 8 validator model.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum RegressionOutcome {
    AcceptedCurrent,
    RejectedCurrentButShouldPassUnderV6,
    RejectedInvalidShape,
}

/// Audit record for one root-cause family in Slice C.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) struct StrictFamilyAuditC {
    pub id: StrictFamilyIdC,
    pub error_substring: &'static str,
    pub owner: StrictValidatorOwner,
    pub owner_location: &'static str,
    pub wave8_status: Wave8FixStatus,
    pub card_count: usize,
    pub root_cause_summary: &'static str,
    pub proposed_fix_summary: &'static str,
}

/// Per-card evidence entry linking exact `oracle_id` + regression check descriptor.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) struct StrictCardEvidenceC {
    pub family: StrictFamilyIdC,
    pub oracle_id: &'static str,
    pub name: &'static str,
    pub regression_check: StrictRegressionCheckC,
}

pub(crate) const STRICT_AUDIT_C_FAMILIES: &[StrictFamilyAuditC] = &[
    StrictFamilyAuditC {
        id: StrictFamilyIdC::VehicleStatDefinitionPt,
        error_substring: "unsupported card form, cost, characteristics or token",
        owner: StrictValidatorOwner::ArtifactsValidation,
        owner_location: "artifacts/validation.rs:695-710",
        wave8_status: Wave8FixStatus::StillOpen,
        card_count: 2,
        root_cause_summary: "vehicle_printed_pt requires card.power.is_some() && card.toughness.is_some(), rejecting Artifact Vehicles whose P/T comes from a pair of StatDefinition abilities.",
        proposed_fix_summary: "Extend vehicle_printed_pt under version >= 6 to accept (card.power.is_some() || power_definitions == 1) && (card.toughness.is_some() || toughness_definitions == 1).",
    },
    StrictFamilyAuditC {
        id: StrictFamilyIdC::DuplicatePrintedKeywords,
        error_substring: "unsupported or duplicated printed characteristics",
        owner: StrictValidatorOwner::ArtifactsValidation,
        owner_location: "artifacts/validation.rs:658-674",
        wave8_status: Wave8FixStatus::StillOpen,
        card_count: 2,
        root_cause_summary: "!unique(&card.keywords) rejects cards with multiple instances of repeatable keywords such as Cascade (CR 702.85b).",
        proposed_fix_summary: "Allow duplicate entries in card.keywords when every duplicated keyword is marked repeatable under schema_version >= 6.",
    },
    StrictFamilyAuditC {
        id: StrictFamilyIdC::UnsupportedStaticShell,
        error_substring: "unsupported static ability form",
        owner: StrictValidatorOwner::ArtifactsValidation,
        owner_location: "artifacts/validation.rs:2187-2195",
        wave8_status: Wave8FixStatus::CataloguedOnlyStillOpen,
        card_count: 2,
        root_cause_summary: "check_static_shell rejects Instant/Sorcery Changeling CDAs (instant_or_sorcery == true) and non-static-shell blocker_restriction on Vehicles; Crib Swap is catalogued in w8_kindred_ext.rs only.",
        proposed_fix_summary: "Allow Changeling characteristic-defining static abilities on Kindred instants/sorceries and ensure Vehicle blocker_restriction lowers with a static shell.",
    },
    StrictFamilyAuditC {
        id: StrictFamilyIdC::InvalidDynamicSelectionModifier,
        error_substring: "invalid dynamic creature selection modifier",
        owner: StrictValidatorOwner::EffectsAdmission,
        owner_location: "effects/admission.rs:1264-1278",
        wave8_status: Wave8FixStatus::StillOpen,
        card_count: 1,
        root_cause_summary: "ModifySelectionDynamic requires battlefield_creature(predicate), unlike ModifySelection which also admits subtype_only_v6 predicates.",
        proposed_fix_summary: "Mirror the subtype_only_v6 allowance from ModifySelection inside ModifySelectionDynamic when schema_version >= 6 and types_none omits Creature.",
    },
    StrictFamilyAuditC {
        id: StrictFamilyIdC::InvalidFixedSelectionModifier,
        error_substring: "invalid fixed creature selection modifier",
        owner: StrictValidatorOwner::EffectsAdmission,
        owner_location: "effects/admission.rs:1245-1261",
        wave8_status: Wave8FixStatus::StillOpen,
        card_count: 1,
        root_cause_summary: "Gnarling Targ trigger:front:n2 emits ModifySelection failing battlefield_only, creature/subtype_only_v6, or modifier.is_valid().",
        proposed_fix_summary: "Verify lowering emits Creature type filter or valid subtype-only predicate and valid Modifier on Gnarling Targ attack trigger.",
    },
    StrictFamilyAuditC {
        id: StrictFamilyIdC::CastPermissionOnLandSource,
        error_substring: "cast permission requires a V5 printed spell source",
        owner: StrictValidatorOwner::ArtifactsValidation,
        owner_location: "artifacts/validation.rs:928-935",
        wave8_status: Wave8FixStatus::StillOpen,
        card_count: 1,
        root_cause_summary: "CastPermission unconditionally rejects card.has_type(CardType::Land), blocking face-down Morph cast permission on Zoetic Cavern.",
        proposed_fix_summary: "Under schema_version >= 6, permit face-down CastPermission variants on Land sources while keeping non-morph spell cast permissions rejected.",
    },
    StrictFamilyAuditC {
        id: StrictFamilyIdC::MixedKindredAuraSourceForm,
        error_substring: "unsupported mixed Aura source form",
        owner: StrictValidatorOwner::ArtifactsValidation,
        owner_location: "artifacts/validation.rs:603-611",
        wave8_status: Wave8FixStatus::CataloguedOnlyStillOpen,
        card_count: 1,
        root_cause_summary: "validate_card_types enforces card.card_types == [CardType::Enchantment], rejecting Kindred Enchantment Auras; Bound in Silence is catalogued in w8_kindred_ext.rs only.",
        proposed_fix_summary: "Under schema_version >= 6, allow Aura card_types to be [CardType::Enchantment] or {Kindred, Enchantment} without equipment/fortification subtypes.",
    },
    StrictFamilyAuditC {
        id: StrictFamilyIdC::UnsupportedTriggeredAbilityForm,
        error_substring: "unsupported triggered ability form",
        owner: StrictValidatorOwner::ArtifactsValidation,
        owner_location: "artifacts/validation.rs:1118-1132",
        wave8_status: Wave8FixStatus::StillOpen,
        card_count: 1,
        root_cause_summary: "Aqueous Form trigger:front:n3 fails the triggered ability closedness/version/equipment gate in validate_card.",
        proposed_fix_summary: "Confirm the authored TriggerEvent emitted by enchanted-creature attack triggers is marked closed and does not set requires_equipment.",
    },
    StrictFamilyAuditC {
        id: StrictFamilyIdC::ZeroStackPaymentNonOrdinaryEquip,
        error_substring: "zero stack payment requires the exact V4 ordinary Equip result",
        owner: StrictValidatorOwner::ArtifactsValidation,
        owner_location: "artifacts/validation.rs:1098-1114",
        wave8_status: Wave8FixStatus::StillOpen,
        card_count: 1,
        root_cause_summary: "Puresteel Paladin grants a zero-cost Equip activated ability on a non-Equipment creature where has_equip && ordinary_equip(ability) evaluates false.",
        proposed_fix_summary: "Admit granted zero-cost Equip abilities under schema_version >= 6 when tied to an authored Metalcraft/conditional equipment-grant rule.",
    },
];

pub(crate) const STRICT_AUDIT_C_CARDS: &[StrictCardEvidenceC] = &[
    StrictCardEvidenceC {
        family: StrictFamilyIdC::VehicleStatDefinitionPt,
        oracle_id: "3b000071-3768-44cf-8957-180d0e94c988",
        name: "Brotherhood Vertibird",
        regression_check: StrictRegressionCheckC::VehicleStatDefinition {
            schema_version: 6,
            is_artifact_vehicle: true,
            has_power_stat_def: true,
            has_toughness_stat_def: true,
            has_printed_power: false,
            has_printed_toughness: false,
        },
    },
    StrictCardEvidenceC {
        family: StrictFamilyIdC::VehicleStatDefinitionPt,
        oracle_id: "7e60a641-1f2d-45ff-b3f2-d389be938b22",
        name: "Lumbering Worldwagon",
        regression_check: StrictRegressionCheckC::VehicleStatDefinition {
            schema_version: 6,
            is_artifact_vehicle: true,
            has_power_stat_def: true,
            has_toughness_stat_def: true,
            has_printed_power: false,
            has_printed_toughness: false,
        },
    },
    StrictCardEvidenceC {
        family: StrictFamilyIdC::DuplicatePrintedKeywords,
        oracle_id: "ad9b7fbc-61c8-43ee-a65c-99206fd1e4df",
        name: "Maelstrom Wanderer",
        regression_check: StrictRegressionCheckC::RepeatableKeywordInstances {
            schema_version: 6,
            has_duplicate_keywords: true,
            all_duplicates_are_repeatable: true,
        },
    },
    StrictCardEvidenceC {
        family: StrictFamilyIdC::DuplicatePrintedKeywords,
        oracle_id: "b4d6747c-3516-4e71-be30-af007c6b1dc4",
        name: "Apex Devastator",
        regression_check: StrictRegressionCheckC::RepeatableKeywordInstances {
            schema_version: 6,
            has_duplicate_keywords: true,
            all_duplicates_are_repeatable: true,
        },
    },
    StrictCardEvidenceC {
        family: StrictFamilyIdC::UnsupportedStaticShell,
        oracle_id: "282e5e5f-365a-4e11-aeac-ead71d1cf68a",
        name: "Demolition Stomper",
        regression_check: StrictRegressionCheckC::StaticShellForm {
            schema_version: 6,
            is_instant_or_sorcery: false,
            is_changeling_cda: false,
            has_static_shell: false,
        },
    },
    StrictCardEvidenceC {
        family: StrictFamilyIdC::UnsupportedStaticShell,
        oracle_id: "2987c385-011a-4032-a516-a46d1e9dc9e8",
        name: "Crib Swap",
        regression_check: StrictRegressionCheckC::StaticShellForm {
            schema_version: 6,
            is_instant_or_sorcery: true,
            is_changeling_cda: true,
            has_static_shell: true,
        },
    },
    StrictCardEvidenceC {
        family: StrictFamilyIdC::InvalidDynamicSelectionModifier,
        oracle_id: "653217b1-1e92-49a7-81d9-fc4d70d4f27f",
        name: "Haldir, Lórien Lieutenant",
        regression_check: StrictRegressionCheckC::DynamicSelectionModifier {
            schema_version: 6,
            battlefield_only: true,
            is_creature_or_subtype_only: true,
            keywords_unique: true,
        },
    },
    StrictCardEvidenceC {
        family: StrictFamilyIdC::InvalidFixedSelectionModifier,
        oracle_id: "1fc59e37-0dc0-4e24-af71-6bab4a2b56ca",
        name: "Gnarling Targ",
        regression_check: StrictRegressionCheckC::FixedSelectionModifier {
            schema_version: 6,
            battlefield_only: true,
            is_creature_or_subtype_only_v6: true,
            keyword_only: false,
            modifier_is_valid: true,
        },
    },
    StrictCardEvidenceC {
        family: StrictFamilyIdC::CastPermissionOnLandSource,
        oracle_id: "3763de30-28e1-4689-a71c-07d2fea3a466",
        name: "Zoetic Cavern",
        regression_check: StrictRegressionCheckC::CastPermissionSource {
            schema_version: 6,
            is_land: true,
            is_token: false,
            is_face_down_permission: true,
        },
    },
    StrictCardEvidenceC {
        family: StrictFamilyIdC::MixedKindredAuraSourceForm,
        oracle_id: "b8cee34a-710d-4c09-b475-0e4754eccd66",
        name: "Bound in Silence",
        regression_check: StrictRegressionCheckC::MixedAuraSource {
            schema_version: 6,
            has_enchantment: true,
            has_only_enchantment_and_kindred: true,
            has_equipment_or_fortification: false,
        },
    },
    StrictCardEvidenceC {
        family: StrictFamilyIdC::UnsupportedTriggeredAbilityForm,
        oracle_id: "3378fef3-4d8c-4d9e-a338-4abb6f70d410",
        name: "Aqueous Form",
        regression_check: StrictRegressionCheckC::TriggeredAbilityGate {
            schema_version: 6,
            is_closed: false,
            has_instructions_or_modes: true,
            requires_equipment: false,
            is_equipment_source: false,
        },
    },
    StrictCardEvidenceC {
        family: StrictFamilyIdC::ZeroStackPaymentNonOrdinaryEquip,
        oracle_id: "74a62c7b-4753-4af2-b7a1-9a4ae8988801",
        name: "Puresteel Paladin",
        regression_check: StrictRegressionCheckC::ZeroStackPaymentEquip {
            schema_version: 6,
            has_any_payment: false,
            is_ordinary_equip: false,
            is_granted_zero_equip_rule: true,
        },
    },
];

/// Evaluate a typed regression check against the current validator boundary vs desired v6 rule.
pub(crate) fn evaluate_regression_check(check: StrictRegressionCheckC) -> RegressionOutcome {
    match check {
        StrictRegressionCheckC::VehicleStatDefinition {
            schema_version,
            is_artifact_vehicle,
            has_power_stat_def,
            has_toughness_stat_def,
            has_printed_power,
            has_printed_toughness,
        } => {
            if !is_artifact_vehicle {
                return RegressionOutcome::RejectedInvalidShape;
            }
            let current_accepts = schema_version >= 6 && has_printed_power && has_printed_toughness;
            if current_accepts {
                RegressionOutcome::AcceptedCurrent
            } else if schema_version >= 6
                && (has_printed_power || has_power_stat_def)
                && (has_printed_toughness || has_toughness_stat_def)
            {
                RegressionOutcome::RejectedCurrentButShouldPassUnderV6
            } else {
                RegressionOutcome::RejectedInvalidShape
            }
        }
        StrictRegressionCheckC::RepeatableKeywordInstances {
            schema_version,
            has_duplicate_keywords,
            all_duplicates_are_repeatable,
        } => {
            if !has_duplicate_keywords {
                RegressionOutcome::AcceptedCurrent
            } else if schema_version >= 6 && all_duplicates_are_repeatable {
                RegressionOutcome::RejectedCurrentButShouldPassUnderV6
            } else {
                RegressionOutcome::RejectedInvalidShape
            }
        }
        StrictRegressionCheckC::StaticShellForm {
            schema_version,
            is_instant_or_sorcery,
            is_changeling_cda,
            has_static_shell,
        } => {
            if !is_instant_or_sorcery && has_static_shell {
                RegressionOutcome::AcceptedCurrent
            } else if schema_version >= 6 && is_instant_or_sorcery && is_changeling_cda {
                RegressionOutcome::RejectedCurrentButShouldPassUnderV6
            } else {
                RegressionOutcome::RejectedInvalidShape
            }
        }
        StrictRegressionCheckC::DynamicSelectionModifier {
            schema_version,
            battlefield_only,
            is_creature_or_subtype_only,
            keywords_unique,
        } => {
            if battlefield_only && is_creature_or_subtype_only && keywords_unique {
                if schema_version >= 6 {
                    RegressionOutcome::RejectedCurrentButShouldPassUnderV6
                } else {
                    RegressionOutcome::RejectedInvalidShape
                }
            } else {
                RegressionOutcome::RejectedInvalidShape
            }
        }
        StrictRegressionCheckC::FixedSelectionModifier {
            schema_version,
            battlefield_only,
            is_creature_or_subtype_only_v6,
            keyword_only,
            modifier_is_valid,
        } => {
            if !battlefield_only || !modifier_is_valid {
                RegressionOutcome::RejectedInvalidShape
            } else if keyword_only || (schema_version >= 6 && is_creature_or_subtype_only_v6) {
                RegressionOutcome::AcceptedCurrent
            } else {
                RegressionOutcome::RejectedInvalidShape
            }
        }
        StrictRegressionCheckC::CastPermissionSource {
            schema_version,
            is_land,
            is_token,
            is_face_down_permission,
        } => {
            if is_token || schema_version < 5 {
                RegressionOutcome::RejectedInvalidShape
            } else if !is_land {
                RegressionOutcome::AcceptedCurrent
            } else if schema_version >= 6 && is_face_down_permission {
                RegressionOutcome::RejectedCurrentButShouldPassUnderV6
            } else {
                RegressionOutcome::RejectedInvalidShape
            }
        }
        StrictRegressionCheckC::MixedAuraSource {
            schema_version,
            has_enchantment,
            has_only_enchantment_and_kindred,
            has_equipment_or_fortification,
        } => {
            if !has_enchantment || has_equipment_or_fortification {
                RegressionOutcome::RejectedInvalidShape
            } else if schema_version >= 6 && has_only_enchantment_and_kindred {
                RegressionOutcome::RejectedCurrentButShouldPassUnderV6
            } else {
                RegressionOutcome::RejectedInvalidShape
            }
        }
        StrictRegressionCheckC::TriggeredAbilityGate {
            schema_version,
            is_closed,
            has_instructions_or_modes,
            requires_equipment,
            is_equipment_source,
        } => {
            if !has_instructions_or_modes || (requires_equipment && !is_equipment_source) {
                RegressionOutcome::RejectedInvalidShape
            } else if is_closed && schema_version >= 4 {
                RegressionOutcome::AcceptedCurrent
            } else {
                RegressionOutcome::RejectedInvalidShape
            }
        }
        StrictRegressionCheckC::ZeroStackPaymentEquip {
            schema_version,
            has_any_payment,
            is_ordinary_equip,
            is_granted_zero_equip_rule,
        } => {
            if has_any_payment || (schema_version >= 4 && is_ordinary_equip) {
                RegressionOutcome::AcceptedCurrent
            } else if schema_version >= 6 && is_granted_zero_equip_rule {
                RegressionOutcome::RejectedCurrentButShouldPassUnderV6
            } else {
                RegressionOutcome::RejectedInvalidShape
            }
        }
    }
}

/// Find the root-cause family matching an exact `strict_issues` message substring.
pub(crate) fn lookup_family_by_error_substring(message: &str) -> Option<&'static StrictFamilyAuditC> {
    STRICT_AUDIT_C_FAMILIES
        .iter()
        .find(|family| message.contains(family.error_substring))
}

/// Count total cards covered by open (not yet fixed in Wave 8) families.
pub(crate) fn count_open_cards() -> usize {
    STRICT_AUDIT_C_FAMILIES
        .iter()
        .filter(|family| family.wave8_status != Wave8FixStatus::AlreadyFixed)
        .map(|family| family.card_count)
        .sum()
}

/// Count total cards covered by families already fixed in Wave 8.
pub(crate) fn count_fixed_cards() -> usize {
    STRICT_AUDIT_C_FAMILIES
        .iter()
        .filter(|family| family.wave8_status == Wave8FixStatus::AlreadyFixed)
        .map(|family| family.card_count)
        .sum()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn strict_audit_c_covers_all_nine_families_and_twelve_cards() {
        assert_eq!(STRICT_AUDIT_C_FAMILIES.len(), 9);
        assert_eq!(STRICT_AUDIT_C_CARDS.len(), 12);
        let family_total: usize = STRICT_AUDIT_C_FAMILIES.iter().map(|f| f.card_count).sum();
        assert_eq!(family_total, STRICT_AUDIT_C_CARDS.len());
    }

    #[test]
    fn strict_audit_c_all_nine_tail_families_remain_open_at_validator_boundary() {
        assert_eq!(count_fixed_cards(), 0);
        assert_eq!(count_open_cards(), 12);
        let catalogued = STRICT_AUDIT_C_FAMILIES
            .iter()
            .filter(|f| f.wave8_status == Wave8FixStatus::CataloguedOnlyStillOpen)
            .count();
        assert_eq!(catalogued, 2);
    }

    #[test]
    fn strict_audit_c_regression_checks_match_exact_card_conditions() {
        let vertibird = STRICT_AUDIT_C_CARDS
            .iter()
            .find(|c| c.name == "Brotherhood Vertibird")
            .unwrap();
        assert_eq!(
            evaluate_regression_check(vertibird.regression_check),
            RegressionOutcome::RejectedCurrentButShouldPassUnderV6
        );

        let maelstrom = STRICT_AUDIT_C_CARDS
            .iter()
            .find(|c| c.name == "Maelstrom Wanderer")
            .unwrap();
        assert_eq!(
            evaluate_regression_check(maelstrom.regression_check),
            RegressionOutcome::RejectedCurrentButShouldPassUnderV6
        );

        let bound = STRICT_AUDIT_C_CARDS
            .iter()
            .find(|c| c.name == "Bound in Silence")
            .unwrap();
        assert_eq!(
            evaluate_regression_check(bound.regression_check),
            RegressionOutcome::RejectedCurrentButShouldPassUnderV6
        );

        let non_vehicle = StrictRegressionCheckC::VehicleStatDefinition {
            schema_version: 6,
            is_artifact_vehicle: false,
            has_power_stat_def: true,
            has_toughness_stat_def: true,
            has_printed_power: false,
            has_printed_toughness: false,
        };
        assert_eq!(
            evaluate_regression_check(non_vehicle),
            RegressionOutcome::RejectedInvalidShape
        );
    }

    #[test]
    fn strict_audit_c_error_substring_lookup_classifies_known_and_unknown() {
        let msg = "Puresteel Paladin (74a62c7b-4753-4af2-b7a1-9a4ae8988801): zero stack payment requires the exact V4 ordinary Equip result";
        let found = lookup_family_by_error_substring(msg).unwrap();
        assert_eq!(found.id, StrictFamilyIdC::ZeroStackPaymentNonOrdinaryEquip);
        assert_eq!(found.owner, StrictValidatorOwner::ArtifactsValidation);

        let msg_dyn = "Haldir, Lórien Lieutenant: 653217b1-1e92-49a7-81d9-fc4d70d4f27f:ability:ab3: InvalidArtifact: invalid dynamic creature selection modifier";
        let found_dyn = lookup_family_by_error_substring(msg_dyn).unwrap();
        assert_eq!(found_dyn.id, StrictFamilyIdC::InvalidDynamicSelectionModifier);
        assert_eq!(found_dyn.owner, StrictValidatorOwner::EffectsAdmission);

        assert!(lookup_family_by_error_substring("completely unrelated error").is_none());
    }
}
