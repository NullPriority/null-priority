//! Stable authored addresses for definitions derived by executable instructions.

use super::instruction_path::InstructionPath;
use super::{ArtifactError, fingerprint};
use serde::{Deserialize, Serialize};

/// Authored card face owning a derived token or source slot.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub(super) enum DerivativeFace {
    #[default]
    Front,
    Back,
    Transform,
    Melded,
    Adventure,
}

impl DerivativeFace {
    pub(super) const fn wire_name(self) -> &'static str {
        match self {
            Self::Front => "front",
            Self::Back => "back",
            Self::Transform => "transform",
            Self::Melded => "melded",
            Self::Adventure => "adventure",
        }
    }

    pub(super) fn parse(raw: &str) -> Option<Self> {
        match raw {
            "front" => Some(Self::Front),
            "back" => Some(Self::Back),
            "transform" => Some(Self::Transform),
            "melded" => Some(Self::Melded),
            "adventure" => Some(Self::Adventure),
            _ => None,
        }
    }

    pub(super) const fn requires_v6(self) -> bool {
        !matches!(self, Self::Front)
    }
}

#[derive(Serialize)]
struct NestedTokenAddress<'a> {
    kind: &'static str,
    ability: &'a str,
    path: &'a InstructionPath,
}

#[derive(Serialize)]
struct MultiFaceTokenAddress<'a> {
    kind: &'static str,
    ability: &'a str,
    face: DerivativeFace,
    path: &'a InstructionPath,
}

fn parse_canonical_usize(raw: &str) -> Option<usize> {
    let value: usize = raw.parse().ok()?;
    (value.to_string() == raw).then_some(value)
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

#[allow(dead_code)]
pub(super) fn derivative_id_for_face(
    ability: &str,
    face: DerivativeFace,
    path: &InstructionPath,
) -> Result<String, ArtifactError> {
    if face == DerivativeFace::Front {
        return derivative_id(ability, path);
    }
    if path.children().is_empty() {
        return Ok(format!("token:{ability}:{}:{}", face.wire_name(), path.root()));
    }
    let address = MultiFaceTokenAddress {
        kind: "native-multiface-token-v6",
        ability,
        face,
        path,
    };
    Ok(format!("token:v6:{}", fingerprint(&address, "")?))
}

pub(super) fn parse_flat_derivative_index(id: &str, ability: &str) -> Option<usize> {
    let prefix = format!("token:{ability}:");
    parse_canonical_usize(id.strip_prefix(&prefix)?)
}

#[allow(dead_code)]
pub(super) fn parse_flat_derivative_index_with_face(
    id: &str,
    ability: &str,
) -> Option<(DerivativeFace, usize)> {
    let prefix = format!("token:{ability}:");
    let tail = id.strip_prefix(&prefix)?;
    if let Some((face_raw, index_raw)) = tail.split_once(':') {
        let face = DerivativeFace::parse(face_raw).filter(|face| *face != DerivativeFace::Front)?;
        return Some((face, parse_canonical_usize(index_raw)?));
    }
    Some((DerivativeFace::Front, parse_canonical_usize(tail)?))
}

pub(super) fn require_derivative_path(
    id: &str,
    ability: &str,
    schema_version: u16,
    path: Option<&InstructionPath>,
) -> Result<InstructionPath, ArtifactError> {
    require_derivative_path_for_face(id, ability, DerivativeFace::Front, schema_version, path)
}

pub(super) fn require_derivative_path_for_face(
    id: &str,
    ability: &str,
    face: DerivativeFace,
    schema_version: u16,
    path: Option<&InstructionPath>,
) -> Result<InstructionPath, ArtifactError> {
    let invalid = || {
        ArtifactError::new(format!(
            "Token {id}: invalid authored parent instruction address"
        ))
    };
    if face.requires_v6() && schema_version < 6 {
        return Err(invalid());
    }
    let path = match path {
        Some(path) if schema_version >= 4 && !path.children().is_empty() => path.clone(),
        Some(_) => return Err(invalid()),
        None => {
            let (parsed_face, root) =
                parse_flat_derivative_index_with_face(id, ability).ok_or_else(invalid)?;
            if parsed_face != face {
                return Err(invalid());
            }
            InstructionPath::flat(root).ok_or_else(invalid)?
        }
    };
    if derivative_id_for_face(ability, face, &path)? != id {
        return Err(invalid());
    }
    Ok(path)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::instruction_path::InstructionBranch;

    const ABILITY: &str = "card:resolve:0";

    #[test]
    fn flat_and_nested_front_addresses_remain_exact() {
        let flat = InstructionPath::flat(2).unwrap();
        let flat_id = derivative_id(ABILITY, &flat).unwrap();
        assert_eq!(flat_id, "token:card:resolve:0:2");
        assert_eq!(parse_flat_derivative_index(&flat_id, ABILITY), Some(2));
        assert_eq!(
            parse_flat_derivative_index_with_face(&flat_id, ABILITY),
            Some((DerivativeFace::Front, 2))
        );
        assert_eq!(
            require_derivative_path(&flat_id, ABILITY, 4, None).unwrap(),
            flat
        );
        assert!(parse_flat_derivative_index("token:card:resolve:0:02", ABILITY).is_none());

        let nested = flat.child(InstructionBranch::Sequence, 1).unwrap();
        let nested_id = derivative_id(ABILITY, &nested).unwrap();
        assert!(nested_id.starts_with("token:v4:"));
        assert_eq!(
            require_derivative_path(&nested_id, ABILITY, 4, Some(&nested)).unwrap(),
            nested
        );
        assert!(require_derivative_path(&nested_id, ABILITY, 3, Some(&nested)).is_err());
    }

    #[test]
    fn multiface_derivative_addresses_gate_on_v6_and_reject_mismatched_faces() {
        let flat = InstructionPath::flat(0).unwrap();
        let back_id = derivative_id_for_face(ABILITY, DerivativeFace::Back, &flat).unwrap();
        assert_eq!(back_id, "token:card:resolve:0:back:0");
        assert_eq!(
            parse_flat_derivative_index_with_face(&back_id, ABILITY),
            Some((DerivativeFace::Back, 0))
        );
        assert!(parse_flat_derivative_index(&back_id, ABILITY).is_none());
        assert!(
            require_derivative_path_for_face(&back_id, ABILITY, DerivativeFace::Back, 5, None)
                .is_err()
        );
        assert_eq!(
            require_derivative_path_for_face(&back_id, ABILITY, DerivativeFace::Back, 6, None)
                .unwrap(),
            flat
        );
        assert!(
            require_derivative_path_for_face(&back_id, ABILITY, DerivativeFace::Transform, 6, None)
                .is_err()
        );

        let nested = flat.child(InstructionBranch::Then, 0).unwrap();
        let adv_id =
            derivative_id_for_face(ABILITY, DerivativeFace::Adventure, &nested).unwrap();
        assert!(adv_id.starts_with("token:v6:"));
        assert_eq!(
            require_derivative_path_for_face(
                &adv_id,
                ABILITY,
                DerivativeFace::Adventure,
                6,
                Some(&nested)
            )
            .unwrap(),
            nested
        );
        assert!(
            require_derivative_path_for_face(
                &adv_id,
                ABILITY,
                DerivativeFace::Back,
                6,
                Some(&nested)
            )
            .is_err()
        );
        assert!(DerivativeFace::parse("front") == Some(DerivativeFace::Front));
        assert!(DerivativeFace::parse("invalid").is_none());
    }
}
