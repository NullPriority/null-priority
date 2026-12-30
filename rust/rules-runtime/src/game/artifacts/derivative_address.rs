//! Stable authored addresses for definitions derived by executable instructions.

use super::instruction_path::InstructionPath;
use super::{ArtifactError, fingerprint};
use serde::Serialize;

#[derive(Serialize)]
struct NestedTokenAddress<'a> {
    kind: &'static str,
    ability: &'a str,
    path: &'a InstructionPath,
}

pub(super) fn derivative_id(
    ability: &str,
    path: &InstructionPath,
) -> Result<String, ArtifactError> {
    if path.children().is_empty() {
        return Ok(format!("token:{ability}:{}", path.root()));
    }
    let address = NestedTokenAddress {
        kind: "native-nested-token-v4",
        ability,
        path,
    };
    Ok(format!("token:v4:{}", fingerprint(&address, "")?))
}

pub(super) fn parse_flat_derivative_index(id: &str, ability: &str) -> Option<usize> {
    let prefix = format!("token:{ability}:");
    let raw = id.strip_prefix(&prefix)?;
    let root: usize = raw.parse().ok()?;
    (root.to_string() == raw).then_some(root)
}

pub(super) fn require_derivative_path(
    id: &str,
    ability: &str,
    schema_version: u16,
    path: Option<&InstructionPath>,
) -> Result<InstructionPath, ArtifactError> {
    let invalid = || {
        ArtifactError::new(format!(
            "Token {id}: invalid authored parent instruction address"
        ))
    };
    let path = match path {
        Some(path) if schema_version >= 4 && !path.children().is_empty() => path.clone(),
        Some(_) => return Err(invalid()),
        None => {
            let root = parse_flat_derivative_index(id, ability).ok_or_else(invalid)?;
            InstructionPath::flat(root).ok_or_else(invalid)?
        }
    };
    if derivative_id(ability, &path)? != id {
        return Err(invalid());
    }
    Ok(path)
}
