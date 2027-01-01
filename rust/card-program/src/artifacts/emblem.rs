//! Source-pinned closed spec descriptors for emblems created by card instructions.
//!
//! Addresses the top P2 gap in `lowering/w9_misc_tail.rs` (`create_compiled_emblem`:
//! 38 distinct / 56 corpus cards). This module is a standalone helper defining the
//! serde-versioned `EmblemDefinition` catalog entry and `CreateEmblemSpec` operand
//! payload for `Operation::CreateEmblem`.
//!
//! # Wiring notes (when integrating into the crate)
//! 1. `rust/rules-runtime/src/game/artifacts.rs`:
//!    - Add `pub mod emblem;`
//!    - Add `pub use emblem::{CreateEmblemSpec, EmblemDefinition, EMBLEM_DEFINITION_SCHEMA_VERSION};`
//!    - Optionally add `#[serde(default, skip_serializing_if = "Vec::is_empty")] pub emblems: Vec<EmblemDefinition>`
//!      to the pack/card artifact container and validate each entry during pack load.
//! 2. `rust/rules-runtime/src/game/artifacts/instruction.rs`:
//!    - Import `super::emblem::CreateEmblemSpec`.
//!    - Add `CreateEmblem(CreateEmblemSpec),` variant to `Operation`.
//!    - In `Operation::validate()`, dispatch `Self::CreateEmblem(spec) => spec.validate()`.
//!    - In `Operation::requires_v6()`, return `true` for `Self::CreateEmblem(spec) => spec.requires_v6()`.
//! 3. `rust/rules-runtime/src/game/effects.rs`:
//!    - Match `Operation::CreateEmblem(spec)` and execute by resolving `spec.recipient`
//!      (must be a player recipient), admitting `spec.emblem_id` from the pack's emblem
//!      catalog, and placing `spec.count` command-zone emblem objects under that player's
//!      ownership and control.

use super::instruction::is_player_recipient;
use super::instruction_path::InstructionPath;
use super::recipient::RecipientRef;
use super::{AbilityDefinition, AbilityId, AbilityKind, CardId};
use np_game_types::error::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

/// Minimum artifact schema version required for `EmblemDefinition` and `Operation::CreateEmblem`.
pub const EMBLEM_DEFINITION_SCHEMA_VERSION: u16 = 6;

fn default_emblem_count() -> u32 {
    1
}

fn invalid_artifact(detail: &'static str) -> Error {
    Error::new(ErrorCode::InvalidArtifact, detail)
}

fn validate_nonempty_id(value: &str, detail: &'static str) -> Result<(), Error> {
    if value.trim().is_empty() {
        Err(invalid_artifact(detail))
    } else {
        Ok(())
    }
}

/// Source-pinned definition for an emblem emitted by a compiled card instruction.
///
/// Emblems live in the command zone and carry only compiled ability references
/// admitted by the pack's emblem catalog.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EmblemDefinition {
    pub id: CardId,
    pub parent_card: CardId,
    pub parent_ability: AbilityId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub instruction_path: Option<InstructionPath>,
    pub definition_sha256: String,
    pub name: String,
    /// Compiled ability IDs owned by this emblem.
    pub ability_ids: Vec<AbilityId>,
    /// Embedded compiled ability definitions owned directly by this emblem.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub abilities: Vec<AbilityDefinition>,
    /// True when the emblem carries only static/continuous abilities (no triggers/activations).
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub static_only: bool,
}

impl EmblemDefinition {
    /// Whether this definition requires pack schema version 6 or later.
    pub const fn requires_v6(&self) -> bool {
        true
    }

    /// Validate structural invariants for a closed emblem catalog entry.
    pub fn validate(&self) -> Result<(), Error> {
        validate_nonempty_id(&self.id, "emblem definition id must not be empty")?;
        validate_nonempty_id(
            &self.parent_card,
            "emblem definition parent_card must not be empty",
        )?;
        validate_nonempty_id(
            &self.parent_ability,
            "emblem definition parent_ability must not be empty",
        )?;
        validate_nonempty_id(
            &self.definition_sha256,
            "emblem definition_sha256 must not be empty",
        )?;
        validate_nonempty_id(&self.name, "emblem definition name must not be empty")?;
        if self.ability_ids.is_empty() {
            return Err(invalid_artifact(
                "emblem definition must reference at least one compiled ability",
            ));
        }
        for ability_id in &self.ability_ids {
            validate_nonempty_id(
                ability_id,
                "emblem definition ability_id must not be empty",
            )?;
        }
        if !self.abilities.is_empty() {
            let mut seen_ids = std::collections::HashSet::with_capacity(self.abilities.len());
            for ability in &self.abilities {
                validate_nonempty_id(
                    &ability.id,
                    "emblem definition embedded ability id must not be empty",
                )?;
                if !seen_ids.insert(ability.id.as_str()) {
                    return Err(invalid_artifact(
                        "emblem definition contains duplicate embedded ability id",
                    ));
                }
                for body in ability.all_instruction_bodies() {
                    for op in body {
                        op.validate()?;
                    }
                }
                for target in ability.all_targets() {
                    target.validate().map_err(invalid_artifact)?;
                }
                if let Some(cost) = &ability.costs {
                    let checked = match &ability.kind {
                        AbilityKind::Activated { .. } => cost.validate_for_activation(),
                        _ => cost.validate(),
                    };
                    checked
                        .map_err(|err| Error::new(ErrorCode::InvalidArtifact, err.to_string()))?;
                }
            }
            for ability_id in &self.ability_ids {
                if !seen_ids.contains(ability_id.as_str()) {
                    return Err(invalid_artifact(
                        "emblem definition ability_id must exist in embedded abilities",
                    ));
                }
            }
        }
        Ok(())
    }
}

/// Closed operand payload for `Operation::CreateEmblem`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CreateEmblemSpec {
    /// Catalog identifier matching an [`EmblemDefinition::id`] in the same pack.
    pub emblem_id: CardId,
    /// Player recipient who receives the emblem in the command zone.
    pub recipient: RecipientRef,
    /// Number of emblems to create for each resolved recipient (defaults to 1).
    #[serde(default = "default_emblem_count")]
    pub count: u32,
}

impl CreateEmblemSpec {
    /// Whether this operation requires pack schema version 6 or later.
    pub const fn requires_v6(&self) -> bool {
        true
    }

    /// Validate structural invariants for `Operation::CreateEmblem`.
    pub fn validate(&self) -> Result<(), Error> {
        validate_nonempty_id(&self.emblem_id, "create_emblem emblem_id must not be empty")?;
        self.recipient.validate()?;
        if !is_player_recipient(&self.recipient) {
            return Err(invalid_artifact(
                "create_emblem recipient must be a player recipient",
            ));
        }
        if self.count == 0 {
            return Err(invalid_artifact(
                "create_emblem count must be at least 1",
            ));
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_definition() -> EmblemDefinition {
        EmblemDefinition {
            id: "emblem:elspeth:0".to_string(),
            parent_card: "card:elspeth_suns_champion".to_string(),
            parent_ability: "loyalty:minus_7".to_string(),
            instruction_path: None,
            definition_sha256: "0000000000000000000000000000000000000000000000000000000000000000"
                .to_string(),
            name: "Elspeth Emblem".to_string(),
            ability_ids: vec!["emblem:elspeth:0:static:0".to_string()],
            abilities: Vec::new(),
            static_only: true,
        }
    }

    fn sample_spec() -> CreateEmblemSpec {
        CreateEmblemSpec {
            emblem_id: "emblem:elspeth:0".to_string(),
            recipient: RecipientRef::Controller,
            count: 1,
        }
    }

    #[test]
    fn definition_validates_and_requires_v6() {
        let def = sample_definition();
        assert!(def.requires_v6());
        assert!(def.validate().is_ok());

        let json = serde_json::to_string(&def).expect("serialize emblem definition");
        let parsed: EmblemDefinition =
            serde_json::from_str(&json).expect("deserialize emblem definition");
        assert_eq!(parsed, def);
    }

    #[test]
    fn definition_rejects_empty_fields() {
        let mut def = sample_definition();
        def.ability_ids.clear();
        assert!(def.validate().is_err());

        let mut def = sample_definition();
        def.name = "   ".to_string();
        assert!(def.validate().is_err());
    }

    #[test]
    fn spec_validates_and_round_trips() {
        let spec = sample_spec();
        assert!(spec.requires_v6());
        assert!(spec.validate().is_ok());

        let json = serde_json::to_string(&spec).expect("serialize create emblem spec");
        let parsed: CreateEmblemSpec =
            serde_json::from_str(&json).expect("deserialize create emblem spec");
        assert_eq!(parsed, spec);
    }

    #[test]
    fn spec_rejects_zero_count_and_non_player_recipient() {
        let mut spec = sample_spec();
        spec.count = 0;
        assert!(spec.validate().is_err());

        let mut spec = sample_spec();
        spec.recipient = RecipientRef::HandOfTarget { slot: 0 };
        assert!(spec.validate().is_err());

        let mut spec = sample_spec();
        spec.recipient = RecipientRef::DeclaredAttack;
        assert!(spec.validate().is_ok());
    }

    #[test]
    fn definition_validates_embedded_abilities_and_ids() {
        let mut def = sample_definition();
        let ability_id = "emblem:elspeth:0:static:0".to_string();
        def.abilities = vec![AbilityDefinition {
            id: ability_id.clone(),
            kind: AbilityKind::UnlimitedHandSize,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }];
        assert!(def.validate().is_ok());

        let json = serde_json::to_string(&def).expect("serialize emblem with abilities");
        let parsed: EmblemDefinition =
            serde_json::from_str(&json).expect("deserialize emblem with abilities");
        assert_eq!(parsed, def);

        // Missing ability_id in embedded abilities must fail validation.
        let mut missing = def.clone();
        missing.ability_ids.push("emblem:elspeth:0:missing".to_string());
        assert!(missing.validate().is_err());

        // Duplicate embedded ability id must fail validation.
        let mut dup = def.clone();
        dup.abilities.push(dup.abilities[0].clone());
        assert!(dup.validate().is_err());

        // Empty embedded ability id must fail validation.
        let mut empty_id = def;
        empty_id.abilities[0].id = "   ".to_string();
        assert!(empty_id.validate().is_err());

        // Backward compatibility: empty abilities omits field in JSON and still parses.
        let legacy = sample_definition();
        let legacy_json = serde_json::to_string(&legacy).expect("serialize legacy emblem");
        assert!(!legacy_json.contains("\"abilities\""));
        let reparsed: EmblemDefinition =
            serde_json::from_str(&legacy_json).expect("deserialize legacy emblem");
        assert_eq!(reparsed, legacy);
    }

    #[test]
    fn deny_unknown_fields_is_enforced() {
        let raw = r#"{"emblem_id":"e1","recipient":"controller","count":1,"extra":true}"#;
        assert!(serde_json::from_str::<CreateEmblemSpec>(raw).is_err());
    }
}
