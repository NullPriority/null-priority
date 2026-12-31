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

#[allow(dead_code)]
#[derive(Serialize)]
struct ModalTokenAddress<'a> {
    kind: &'static str,
    ability: &'a str,
    mode_index: usize,
    path: &'a InstructionPath,
}

#[allow(dead_code)]
#[derive(Serialize)]
struct MultiFaceModalTokenAddress<'a> {
    kind: &'static str,
    ability: &'a str,
    face: DerivativeFace,
    mode_index: usize,
    path: &'a InstructionPath,
}

/// Parsed structural form of an authored derivative token identifier.
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum ParsedDerivativeId<'a> {
    Flat {
        ability: &'a str,
        face: DerivativeFace,
        root: usize,
    },
    NestedV4 {
        digest: &'a str,
    },
    MultiFaceV6 {
        digest: &'a str,
    },
    ModalV6 {
        digest: &'a str,
    },
}

fn parse_canonical_usize(raw: &str) -> Option<usize> {
    let value: usize = raw.parse().ok()?;
    (value.to_string() == raw).then_some(value)
}

#[allow(dead_code)]
fn is_canonical_sha256_hex(raw: &str) -> bool {
    raw.len() == 64
        && raw
            .bytes()
            .all(|byte| byte.is_ascii_hexdigit() && !byte.is_ascii_uppercase())
}

pub(crate) fn derivative_id(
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

/// Build the canonical v6 modal derivative identifier for an instruction path
/// inside a mode body on the front face (`"token:v6m:<sha256>"`).
#[allow(dead_code)]
pub(crate) fn derivative_id_for_mode(
    ability: &str,
    mode_index: usize,
    path: &InstructionPath,
) -> Result<String, ArtifactError> {
    derivative_id_for_face_and_mode(ability, DerivativeFace::Front, mode_index, path)
}

/// Build the canonical v6 modal derivative identifier for an instruction path
/// inside a mode body on the given card face (`"token:v6m:<sha256>"`).
#[allow(dead_code)]
pub(super) fn derivative_id_for_face_and_mode(
    ability: &str,
    face: DerivativeFace,
    mode_index: usize,
    path: &InstructionPath,
) -> Result<String, ArtifactError> {
    if face == DerivativeFace::Front {
        let address = ModalTokenAddress {
            kind: "native-modal-token-v6",
            ability,
            mode_index,
            path,
        };
        return Ok(format!("token:v6m:{}", fingerprint(&address, "")?));
    }
    let address = MultiFaceModalTokenAddress {
        kind: "native-multiface-modal-token-v6",
        ability,
        face,
        mode_index,
        path,
    };
    Ok(format!("token:v6m:{}", fingerprint(&address, "")?))
}

/// Parse an authored derivative identifier into its namespace variant without
/// falling through from malformed digest-addressed forms into flat parsing.
#[allow(dead_code)]
pub(super) fn parse_derivative_id(id: &str) -> Option<ParsedDerivativeId<'_>> {
    let body = id.strip_prefix("token:")?;
    if let Some(digest) = body.strip_prefix("v6m:") {
        return is_canonical_sha256_hex(digest).then_some(ParsedDerivativeId::ModalV6 { digest });
    }
    if let Some(digest) = body.strip_prefix("v6:") {
        return is_canonical_sha256_hex(digest)
            .then_some(ParsedDerivativeId::MultiFaceV6 { digest });
    }
    if let Some(digest) = body.strip_prefix("v4:") {
        return is_canonical_sha256_hex(digest).then_some(ParsedDerivativeId::NestedV4 { digest });
    }
    let (prefix, index_raw) = body.rsplit_once(':')?;
    if prefix.is_empty() {
        return None;
    }
    let root = parse_canonical_usize(index_raw)?;
    if let Some((ability, face_raw)) = prefix.rsplit_once(':') {
        if let Some(face) = DerivativeFace::parse(face_raw) {
            if face == DerivativeFace::Front || ability.is_empty() {
                return None;
            }
            return Some(ParsedDerivativeId::Flat {
                ability,
                face,
                root,
            });
        }
    }
    Some(ParsedDerivativeId::Flat {
        ability: prefix,
        face: DerivativeFace::Front,
        root,
    })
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

/// Validate a v6 modal derivative identifier against its authored parent ability,
/// mode index, schema version, and instruction path.
#[allow(dead_code)]
pub(super) fn require_derivative_path_for_mode(
    id: &str,
    ability: &str,
    mode_index: usize,
    schema_version: u16,
    path: Option<&InstructionPath>,
) -> Result<InstructionPath, ArtifactError> {
    require_derivative_path_for_face_and_mode(
        id,
        ability,
        DerivativeFace::Front,
        mode_index,
        schema_version,
        path,
    )
}

/// Validate a v6 modal derivative identifier against its authored parent ability,
/// card face, mode index, schema version, and instruction path.
#[allow(dead_code)]
pub(super) fn require_derivative_path_for_face_and_mode(
    id: &str,
    ability: &str,
    face: DerivativeFace,
    mode_index: usize,
    schema_version: u16,
    path: Option<&InstructionPath>,
) -> Result<InstructionPath, ArtifactError> {
    let invalid = || {
        ArtifactError::new(format!(
            "Token {id}: invalid authored parent instruction address"
        ))
    };
    if schema_version < 6 {
        return Err(invalid());
    }
    if !matches!(
        parse_derivative_id(id),
        Some(ParsedDerivativeId::ModalV6 { .. })
    ) {
        return Err(invalid());
    }
    let path = path.ok_or_else(invalid)?;
    if path.children().len() > super::instruction_path::MAX_CHILD_DEPTH {
        return Err(invalid());
    }
    if derivative_id_for_face_and_mode(ability, face, mode_index, path)? != id {
        return Err(invalid());
    }
    Ok(path.clone())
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

    #[test]
    fn modal_derivative_addresses_round_trip_and_parse_v6m() {
        let flat = InstructionPath::flat(1).unwrap();
        let flat_modal_id = derivative_id_for_mode(ABILITY, 0, &flat).unwrap();
        let flat_digest = flat_modal_id.strip_prefix("token:v6m:").unwrap();
        assert_eq!(flat_digest.len(), 64);
        assert_eq!(
            parse_derivative_id(&flat_modal_id),
            Some(ParsedDerivativeId::ModalV6 {
                digest: flat_digest
            })
        );
        assert!(parse_flat_derivative_index(&flat_modal_id, ABILITY).is_none());
        assert!(parse_flat_derivative_index_with_face(&flat_modal_id, ABILITY).is_none());
        assert_eq!(
            require_derivative_path_for_mode(&flat_modal_id, ABILITY, 0, 6, Some(&flat)).unwrap(),
            flat
        );
        assert!(require_derivative_path_for_mode(&flat_modal_id, ABILITY, 0, 6, None).is_err());

        let nested = flat.child(InstructionBranch::Sequence, 2).unwrap();
        let nested_modal_id = derivative_id_for_mode(ABILITY, 1, &nested).unwrap();
        let nested_digest = nested_modal_id.strip_prefix("token:v6m:").unwrap();
        assert_eq!(
            parse_derivative_id(&nested_modal_id),
            Some(ParsedDerivativeId::ModalV6 {
                digest: nested_digest
            })
        );
        assert_eq!(
            require_derivative_path_for_mode(&nested_modal_id, ABILITY, 1, 6, Some(&nested))
                .unwrap(),
            nested
        );

        let back_modal_id =
            derivative_id_for_face_and_mode(ABILITY, DerivativeFace::Back, 0, &nested).unwrap();
        let back_digest = back_modal_id.strip_prefix("token:v6m:").unwrap();
        assert_eq!(
            parse_derivative_id(&back_modal_id),
            Some(ParsedDerivativeId::ModalV6 {
                digest: back_digest
            })
        );
        assert_eq!(
            require_derivative_path_for_face_and_mode(
                &back_modal_id,
                ABILITY,
                DerivativeFace::Back,
                0,
                6,
                Some(&nested),
            )
            .unwrap(),
            nested
        );

        // Verify parse_derivative_id preserves existing address forms too.
        let front_flat = derivative_id(ABILITY, &flat).unwrap();
        assert_eq!(
            parse_derivative_id(&front_flat),
            Some(ParsedDerivativeId::Flat {
                ability: ABILITY,
                face: DerivativeFace::Front,
                root: 1,
            })
        );
        let back_flat = derivative_id_for_face(ABILITY, DerivativeFace::Back, &flat).unwrap();
        assert_eq!(
            parse_derivative_id(&back_flat),
            Some(ParsedDerivativeId::Flat {
                ability: ABILITY,
                face: DerivativeFace::Back,
                root: 1,
            })
        );
        assert!(parse_derivative_id("token:card:resolve:0:front:1").is_none());
        let nested_v4 = derivative_id(ABILITY, &nested).unwrap();
        assert_eq!(
            parse_derivative_id(&nested_v4),
            Some(ParsedDerivativeId::NestedV4 {
                digest: nested_v4.strip_prefix("token:v4:").unwrap()
            })
        );
        let back_v6 = derivative_id_for_face(ABILITY, DerivativeFace::Back, &nested).unwrap();
        assert_eq!(
            parse_derivative_id(&back_v6),
            Some(ParsedDerivativeId::MultiFaceV6 {
                digest: back_v6.strip_prefix("token:v6:").unwrap()
            })
        );
    }

    #[test]
    fn modal_derivative_namespaces_do_not_collide() {
        use std::collections::BTreeSet;

        let flat = InstructionPath::flat(0).unwrap();
        let nested = flat.child(InstructionBranch::Then, 0).unwrap();

        let front_flat_m0 = derivative_id_for_mode(ABILITY, 0, &flat).unwrap();
        let front_flat_m1 = derivative_id_for_mode(ABILITY, 1, &flat).unwrap();
        let front_flat_m2 = derivative_id_for_mode(ABILITY, 2, &flat).unwrap();
        let front_nested_m0 = derivative_id_for_mode(ABILITY, 0, &nested).unwrap();
        let front_nested_m1 = derivative_id_for_mode(ABILITY, 1, &nested).unwrap();
        let other_ability_m0 = derivative_id_for_mode("card:resolve:1", 0, &flat).unwrap();

        let back_flat_m0 =
            derivative_id_for_face_and_mode(ABILITY, DerivativeFace::Back, 0, &flat).unwrap();
        let transform_flat_m0 =
            derivative_id_for_face_and_mode(ABILITY, DerivativeFace::Transform, 0, &flat).unwrap();
        let melded_flat_m0 =
            derivative_id_for_face_and_mode(ABILITY, DerivativeFace::Melded, 0, &flat).unwrap();
        let adventure_flat_m0 =
            derivative_id_for_face_and_mode(ABILITY, DerivativeFace::Adventure, 0, &flat).unwrap();

        let non_modal_flat = derivative_id(ABILITY, &flat).unwrap();
        let non_modal_nested = derivative_id(ABILITY, &nested).unwrap();
        let non_modal_back_flat =
            derivative_id_for_face(ABILITY, DerivativeFace::Back, &flat).unwrap();
        let non_modal_back_nested =
            derivative_id_for_face(ABILITY, DerivativeFace::Back, &nested).unwrap();

        let all = [
            &front_flat_m0,
            &front_flat_m1,
            &front_flat_m2,
            &front_nested_m0,
            &front_nested_m1,
            &other_ability_m0,
            &back_flat_m0,
            &transform_flat_m0,
            &melded_flat_m0,
            &adventure_flat_m0,
            &non_modal_flat,
            &non_modal_nested,
            &non_modal_back_flat,
            &non_modal_back_nested,
        ];
        let unique: BTreeSet<&str> = all.iter().map(|id| id.as_str()).collect();
        assert_eq!(unique.len(), all.len());

        assert!(require_derivative_path_for_mode(&front_flat_m0, ABILITY, 1, 6, Some(&flat)).is_err());
        assert!(
            require_derivative_path_for_mode(&front_flat_m0, "card:resolve:1", 0, 6, Some(&flat))
                .is_err()
        );
        assert!(
            require_derivative_path_for_mode(&front_flat_m0, ABILITY, 0, 6, Some(&nested)).is_err()
        );
        assert!(
            require_derivative_path_for_face_and_mode(
                &front_flat_m0,
                ABILITY,
                DerivativeFace::Back,
                0,
                6,
                Some(&flat),
            )
            .is_err()
        );
        assert!(
            require_derivative_path_for_face_and_mode(
                &back_flat_m0,
                ABILITY,
                DerivativeFace::Front,
                0,
                6,
                Some(&flat),
            )
            .is_err()
        );
        assert!(
            require_derivative_path_for_face_and_mode(
                &back_flat_m0,
                ABILITY,
                DerivativeFace::Transform,
                0,
                6,
                Some(&flat),
            )
            .is_err()
        );
    }

    #[test]
    fn modal_derivative_addresses_gate_on_v6() {
        let flat = InstructionPath::flat(0).unwrap();
        let nested = flat.child(InstructionBranch::Optional, 0).unwrap();
        let front_flat = derivative_id_for_mode(ABILITY, 0, &flat).unwrap();
        let front_nested = derivative_id_for_mode(ABILITY, 0, &nested).unwrap();
        let back_nested =
            derivative_id_for_face_and_mode(ABILITY, DerivativeFace::Back, 0, &nested).unwrap();

        for version in [0, 1, 3, 4, 5] {
            assert!(
                require_derivative_path_for_mode(&front_flat, ABILITY, 0, version, Some(&flat))
                    .is_err()
            );
            assert!(
                require_derivative_path_for_mode(&front_nested, ABILITY, 0, version, Some(&nested))
                    .is_err()
            );
            assert!(
                require_derivative_path_for_face_and_mode(
                    &back_nested,
                    ABILITY,
                    DerivativeFace::Back,
                    0,
                    version,
                    Some(&nested),
                )
                .is_err()
            );
        }

        assert_eq!(
            require_derivative_path_for_mode(&front_flat, ABILITY, 0, 6, Some(&flat)).unwrap(),
            flat
        );
        assert_eq!(
            require_derivative_path_for_mode(&front_nested, ABILITY, 0, 7, Some(&nested)).unwrap(),
            nested
        );
        assert_eq!(
            require_derivative_path_for_face_and_mode(
                &back_nested,
                ABILITY,
                DerivativeFace::Back,
                0,
                6,
                Some(&nested),
            )
            .unwrap(),
            nested
        );
    }

    #[test]
    fn modal_derivative_parser_and_validator_reject_tampered_digests() {
        let flat = InstructionPath::flat(0).unwrap();
        let valid_id = derivative_id_for_mode(ABILITY, 0, &flat).unwrap();
        let valid_digest = valid_id.strip_prefix("token:v6m:").unwrap();

        let flipped_last = if valid_digest.ends_with('0') { '1' } else { '0' };
        let tampered_hex = format!(
            "token:v6m:{}{flipped_last}",
            &valid_digest[..valid_digest.len() - 1]
        );
        assert!(matches!(
            parse_derivative_id(&tampered_hex),
            Some(ParsedDerivativeId::ModalV6 { .. })
        ));
        assert!(
            require_derivative_path_for_mode(&tampered_hex, ABILITY, 0, 6, Some(&flat)).is_err()
        );

        let uppercase = format!("token:v6m:{}", valid_digest.to_ascii_uppercase());
        let truncated = format!("token:v6m:{}", &valid_digest[..63]);
        let extended = format!("token:v6m:{valid_digest}0");
        let non_hex = format!("token:v6m:{}g", &valid_digest[..63]);
        let wrong_prefix_v6 = format!("token:v6:{valid_digest}");
        let wrong_prefix_v4 = format!("token:v4:{valid_digest}");
        let short_v4 = "token:v4:123";
        let short_v6 = "token:v6:123";
        let empty_v6m = "token:v6m:";

        for rejected_parse in [
            uppercase.as_str(),
            truncated.as_str(),
            extended.as_str(),
            non_hex.as_str(),
            short_v4,
            short_v6,
            empty_v6m,
        ] {
            assert!(
                parse_derivative_id(rejected_parse).is_none(),
                "expected parse rejection for {rejected_parse}"
            );
            assert!(
                require_derivative_path_for_mode(rejected_parse, ABILITY, 0, 6, Some(&flat))
                    .is_err(),
                "expected validation rejection for {rejected_parse}"
            );
        }

        assert!(
            require_derivative_path_for_mode(&wrong_prefix_v6, ABILITY, 0, 6, Some(&flat)).is_err()
        );
        assert!(
            require_derivative_path_for_mode(&wrong_prefix_v4, ABILITY, 0, 6, Some(&flat)).is_err()
        );

        let nested = flat.child(InstructionBranch::Then, 0).unwrap();
        let non_modal_v6 = derivative_id_for_face(ABILITY, DerivativeFace::Back, &nested).unwrap();
        assert!(
            require_derivative_path_for_mode(&non_modal_v6, ABILITY, 0, 6, Some(&nested)).is_err()
        );
    }
}
