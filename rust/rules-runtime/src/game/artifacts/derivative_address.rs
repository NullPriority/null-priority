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
            let prefix = format!("token:{ability}:");
            let index = id.strip_prefix(&prefix).ok_or_else(invalid)?;
            let root: usize = index.parse().map_err(|_| invalid())?;
            if root.to_string() != index {
                return Err(invalid());
            }
            InstructionPath::flat(root).ok_or_else(invalid)?
        }
    };
    if derivative_id(ability, &path)? != id {
        return Err(invalid());
    }
    Ok(path)
}
