//! Shared pure fixtures and probes for compiler/runtime conformance harnesses.
//!
//! Enabled only by the non-default `test-support` feature or this crate's unit
//! tests. This module may depend on authored program contracts and pure compiler
//! code. It must never acquire a runtime dependency or construct a playable
//! runtime catalog. Pack admission remains at the public checked boundary.

use std::collections::BTreeMap;

use super::{
    AbilityFinding, BlockerClass, CardProjection, CardStatus, DerivativeAbilitySource,
    PackEmitConfig, PackProvenanceInput, PackScope, ProgramMetadata, ProjectedCardRow,
    ProjectedPackCard, ProjectionInput, ProjectionOptions, compute_definition_sha256,
};
use np_card_program::artifacts::{
    AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationResult,
    ActivationSpec, ActivationTiming, CapabilityProfile, CardDefinition, CardProvenance,
    CardType, Keyword, ManaColor, ManaCost, ManaOutput, TokenDefinition,
    activation_requirements::ActivationRequirements,
    projection::ProjectionCardSlots,
};

/// One canonical pinned capture shared with the execution conformance harness.
pub const ELDRAZI_CONFLUENCE_CAPTURE: &str = include_str!("fixtures/eldrazi_confluence_capture.json");

    pub const HEX40: &str = "0123456789abcdef0123456789abcdef01234567";

    pub const HEX64_A: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";

    pub const HEX64_B: &str = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";

    pub const HEX64_C: &str = "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc";

    pub const HEX64_D: &str = "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd";

    pub const HEX64_E: &str = "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee";

    pub const HEX64_F: &str = "ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff";

    pub const HEX64_1: &str = "1111111111111111111111111111111111111111111111111111111111111111";

    pub fn sample_provenance_input() -> PackProvenanceInput {
        PackProvenanceInput {
            source_revision: Some(HEX40.to_owned()),
            compiler_version: Some("oracle-ir-v1301".to_owned()),
            card_program_schema_version: Some(2),
            profile: Some("commander_review".to_owned()),
            rules_source_sha256: Some(HEX64_A.to_owned()),
            oracle_source_sha256: Some(HEX64_B.to_owned()),
            rulings_source_sha256: Some(HEX64_C.to_owned()),
            capability_registry_fingerprint: Some(HEX64_D.to_owned()),
            capability_evidence_fingerprint: Some(HEX64_E.to_owned()),
            authoring_inputs_sha256: Some(HEX64_F.to_owned()),
            producer_extension_sha256: Some(HEX64_1.to_owned()),
        }
    }

    pub fn sample_config() -> PackEmitConfig {
        PackEmitConfig {
            schema_version: 6,
            profile: CapabilityProfile::CommanderReview,
            scope: PackScope::Lowered,
            allow_partial: false,
            provenance: sample_provenance_input(),
            decks: Vec::new(),
        }
    }

    pub fn sample_metadata() -> ProgramMetadata {
        ProgramMetadata {
            compiler_version: Some("oracle-ir-v1301".to_owned()),
            printed_front_x: None,
            printed_special_prices: vec![],
            printed_siege: None,
            multikicker_price: None,
            keyword_cast_price: None,
            authored_spell_price: None,
        bargain_reduction: None,
            nonlegendary_partner: None,
            token_trigger: None,
            derivative_abilities: Vec::new(),
            station_keyword_lines: BTreeMap::new(),
            schema_version: Some(2),
            capability_profile: Some("commander_review".to_owned()),
            capability_registry_fingerprint: Some(HEX64_D.to_owned()),
            stock_preflight_program_fingerprint: Some(HEX64_A.to_owned()),
        }
    }

    pub fn sample_finding(
        key: &str,
        face_id: &str,
        line: Option<u32>,
        native_kind: Option<&str>,
        keywords: Vec<&str>,
    ) -> AbilityFinding {
        AbilityFinding {
            key: key.to_owned(),
            ability_id: key.to_owned(),
            face_id: Some(face_id.to_owned()),
            line,
            event: "none".to_owned(),
            active_zone: "battlefield".to_owned(),
            template_id: None,
            capabilities: Vec::new(),
            effect_ops: Vec::new(),
            handler_ids: Vec::new(),
            status: CardStatus::Lowered,
            native_kind: native_kind.map(str::to_owned),
            native_ops: Vec::new(),
            keywords: keywords.into_iter().map(str::to_owned).collect(),
            qualified_keyword_tags: Vec::new(),
            nonfunctional_ability_word: None,
            reason: None,
        }
    }

    pub fn sample_card(
        id: &str,
        name: &str,
        card_types: Vec<CardType>,
        legendary: bool,
        basic: bool,
        abilities: Vec<AbilityDefinition>,
        keywords: Vec<Keyword>,
    ) -> CardDefinition {
        let is_creature = card_types.contains(&CardType::Creature);
        let is_land = card_types.contains(&CardType::Land);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.to_owned(),
            name: name.to_owned(),
            card_types,
            legendary,
            basic,
            snow: false,
            world: false,
            token: false,
            subtypes: if basic && is_land {
                vec!["Plains".to_owned()]
            } else if is_creature {
                vec!["Soldier".to_owned()]
            } else {
                Vec::new()
            },
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords,
            colors: if is_land {
                Vec::new()
            } else {
                vec![ManaColor::White]
            },
            color_identity: vec![ManaColor::White],
            mana_cost: (!is_land).then_some(ManaCost {
                generic: 1,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities,
            source: CardProvenance {
                oracle_source_hash: HEX64_B.to_owned(),
                rulings_source_hash: HEX64_C.to_owned(),
                card_program_fingerprint: HEX64_A.to_owned(),
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    pub fn sample_implicit_spell(card_id: &str, face_id: &str) -> AbilityDefinition {
        AbilityDefinition {
            id: format!("{card_id}:spell:{face_id}"),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }
    }

    pub fn sample_tap_mana_ability(id: &str) -> AbilityDefinition {
        AbilityDefinition {
            id: id.to_owned(),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 0,
                            colored: [0; 6],
                        },
                        tap_source: true,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Mana(ManaOutput::FixedBundle([1, 0, 0, 0, 0, 0])),
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }
    }

    pub fn make_entry(
        card: CardDefinition,
        findings: Vec<AbilityFinding>,
        derivatives: Vec<TokenDefinition>,
    ) -> ProjectedPackCard {
        let sha = compute_definition_sha256(&card);
        let row = ProjectedCardRow {
            oracle_id: card.id.clone(),
            name: card.name.clone(),
            commander_legal: true,
            status: CardStatus::Lowered,
            card_issue: None,
            findings,
            strict_issues: Vec::new(),
            definition_sha256: sha,
            sticker_sheet: None,
            derivative_count: derivatives.len(),
            rejected_native_count: 0,
            rejected_upstream_count: 0,
            card_level_only: false,
            blocker_class: BlockerClass::None,
        };
        ProjectedPackCard {
            row,
            card: Some(card),
            derivatives,
            metadata: sample_metadata(),
        }
    }

/// Invoke the exact single-card producer without duplicating its implementation.
pub fn project_one_full(
    input: &ProjectionInput,
    metadata: ProgramMetadata,
    options: &ProjectionOptions,
) -> ProjectedPackCard {
    super::project_one_full(input, metadata, options)
}

/// Probe the same checked source-slot construction used by verified pack emission.
pub fn build_card_slots_for_projection(
    card: &CardDefinition,
    findings: &[AbilityFinding],
    metadata: &ProgramMetadata,
    schema_version: u16,
) -> Result<ProjectionCardSlots, String> {
    super::build_card_slots_for_projection(card, findings, metadata, schema_version)
}

/// Inspect checked derivative provenance without exposing mutable metadata fields.
pub fn derivative_ability_sources(
    input: &ProjectionInput,
    projected: &CardProjection,
    version: u16,
) -> Vec<DerivativeAbilitySource> {
    super::derivative_ability_sources(input, projected, version)
}

impl DerivativeAbilitySource {
    pub fn line(&self) -> u32 { self.line }
    pub fn parent(&self) -> &str { &self.parent }
    pub fn token(&self) -> &str { &self.token }
}
