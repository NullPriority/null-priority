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
use super::{AbilityDefinition, AbilityId, CardId, invalid_artifact};
use np_game_types::error::Error;
use serde::{Deserialize, Serialize};

/// Minimum artifact schema version required for `EmblemDefinition` and `Operation::CreateEmblem`.
pub const EMBLEM_DEFINITION_SCHEMA_VERSION: u16 = 6;

fn default_emblem_count() -> u32 {
    1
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

