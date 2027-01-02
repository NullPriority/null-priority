//! Pure card-local mechanics, assembly, and normalization helpers over
//! `np-program-ir` descriptors.

pub use np_program_ir::artifacts::*;

pub mod attachment;
pub mod awaken;
pub mod cast_permissions;
pub mod cast_watch;
pub mod deck_construction;
pub mod derivative_address;
pub mod dungeon;
pub mod effect_operands;
pub mod entry;
pub mod reanimation_departure;
pub mod sticker_sheet;
pub mod target_plan;
pub mod temporary_activation;

use ring::digest::{SHA256, digest};
use serde::Serialize;
use serde_json::Value;
use std::fmt;

/// Read-only view over a card catalog required by mechanic shape predicates.
///
/// Implemented by `np_card_program::artifacts::ProgramRegistry`.
pub trait MechanicsCatalog {
    fn schema_version(&self) -> u16;
    fn card_for_ability(&self, id: &str) -> Option<&CardDefinition>;
    fn face_for_ability(&self, id: &str) -> Option<CardFaceRef<'_>>;
    fn token(&self, id: &str) -> Option<&CardDefinition>;
    fn token_at_instruction_root(
        &self,
        id: &str,
        parent_ability: &str,
        root: usize,
    ) -> Option<&CardDefinition>;
}

/// Write a `serde_json::Value` with deterministically sorted object keys.
pub fn write_canonical(value: &Value, bytes: &mut Vec<u8>) -> serde_json::Result<()> {
    match value {
        Value::Object(map) => {
            bytes.push(b'{');
            let mut fields = map.iter().collect::<Vec<_>>();
            fields.sort_unstable_by(|(left, _), (right, _)| left.cmp(right));
            for (index, (key, value)) in fields.into_iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                serde_json::to_writer(&mut *bytes, key)?;
                bytes.push(b':');
                write_canonical(value, bytes)?;
            }
            bytes.push(b'}');
            Ok(())
        }
        Value::Array(values) => {
            bytes.push(b'[');
            for (index, value) in values.iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                write_canonical(value, bytes)?;
            }
            bytes.push(b']');
            Ok(())
        }
        _ => serde_json::to_writer(bytes, value),
    }
}

/// Compute lowercase hex-encoded SHA-256 digest of `bytes`.
pub fn sha256_hex(bytes: &[u8]) -> String {
    use fmt::Write as _;
    let mut hex = String::with_capacity(64);
    for byte in digest(&SHA256, bytes).as_ref() {
        write!(hex, "{byte:02x}").expect("writing to a String succeeds");
    }
    hex
}

/// Compute the canonical JSON SHA-256 fingerprint of `value`, optionally
/// omitting one top-level object field.
pub fn fingerprint(value: &impl Serialize, omitted_field: &str) -> Result<String, ArtifactError> {
    let mut payload = serde_json::to_value(value).map_err(|error| {
        ArtifactError::new(format!("Cannot canonicalize native card pack: {error}"))
    })?;
    payload
        .as_object_mut()
        .expect("a serialized pack is an object")
        .remove(omitted_field);
    let mut canonical = Vec::new();
    write_canonical(&payload, &mut canonical).map_err(|error| {
        ArtifactError::new(format!("Cannot canonicalize native card pack: {error}"))
    })?;
    Ok(sha256_hex(&canonical))
}

/// Populate `definition_sha256` on any token definition whose digest is empty.
pub fn stamp_token_digests(token_definitions: &mut [TokenDefinition]) -> Result<(), ArtifactError> {
    for definition in token_definitions {
        if definition.definition_sha256.is_empty() {
            definition.definition_sha256 = fingerprint(definition, "definition_sha256")?;
        }
    }
    Ok(())
}
