//! Typed static target-prohibition rules (`ability.static.target-prohibition.v1`,
//! CR 601.2c / 702.11 / 702.18 / 303.4).
//!
//! Covers static prohibitions such as:
//! - "Cards in graveyards can't be the targets of spells or abilities."
//! - "This creature can't be the target of nongreen spells or abilities from nongreen sources."
//! - "This creature can't be the target of black or red spells your opponents control."
//! - "Enchanted creature can't be the target of spells or abilities your opponents control."
//! - "Enchanted creature can't be the target of spells and can't be enchanted by other Auras."
//! - "Creatures you control can't be the targets of blue spells or abilities from blue sources."
//! - "Creatures can't be the targets of spells."
//! - "This permanent can't be the target of Aura spells."

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use super::{CardType, ManaColor};
use np_game_types::error::{Error, ErrorCode};

/// Affected entity scope in `ability.static.target-prohibition.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TargetProhibitionAffected {
    Source,
    AttachedCreature,
    GraveyardCards,
    ControlledCreatures,
    Creatures,
}

/// Source controller relation in `ability.static.target-prohibition.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TargetProhibitionControllerRelation {
    Any,
    ActingOpponent,
    SourceOpponent,
}

/// Stack source kind prohibited by `ability.static.target-prohibition.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TargetProhibitionSourceKind {
    Ability,
    Spell,
}

/// One restriction entry inside `ability.static.target-prohibition.v1`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TargetProhibitionRestriction {
    pub schema_version: u8,
    pub affected: TargetProhibitionAffected,
    pub controller_relation: TargetProhibitionControllerRelation,
    pub kinds: Vec<TargetProhibitionSourceKind>,
    pub colors_any: Vec<ManaColor>,
    pub colors_none: Vec<ManaColor>,
    pub types_all: Vec<CardType>,
    pub subtypes_all: Vec<String>,
    #[serde(default)]
    pub excludes_other_auras: bool,
}

impl TargetProhibitionRestriction {
    pub fn validate(&self) -> Result<(), Error> {
        if self.schema_version != 1 && self.schema_version != 2 {
            return Err(invalid(format!(
                "target-prohibition restriction schema_version must be 1 or 2, got {}",
                self.schema_version
            )));
        }
        if self.schema_version == 1 && self.excludes_other_auras {
            return Err(invalid(
                "target-prohibition restriction schema_version 1 cannot set excludes_other_auras",
            ));
        }
        if self.kinds.is_empty() {
            return Err(invalid(
                "target-prohibition restriction requires at least one source kind",
            ));
        }
        let mut seen_kinds = BTreeSet::new();
        for kind in &self.kinds {
            if !seen_kinds.insert(*kind) {
                return Err(invalid(format!(
                    "target-prohibition restriction has duplicate kind {kind:?}"
                )));
            }
        }
        let mut any_colors = BTreeSet::new();
        for color in &self.colors_any {
            validate_actual_color(*color, "colors_any")?;
            if !any_colors.insert(*color) {
                return Err(invalid(format!(
                    "target-prohibition restriction has duplicate colors_any entry {color:?}"
                )));
            }
        }
        let mut none_colors = BTreeSet::new();
        for color in &self.colors_none {
            validate_actual_color(*color, "colors_none")?;
            if !none_colors.insert(*color) {
                return Err(invalid(format!(
                    "target-prohibition restriction has duplicate colors_none entry {color:?}"
                )));
            }
            if any_colors.contains(color) {
                return Err(invalid(format!(
                    "target-prohibition restriction color {color:?} appears in both colors_any and colors_none"
                )));
            }
        }
        let mut seen_types = BTreeSet::new();
        for ty in &self.types_all {
            if !seen_types.insert(*ty) {
                return Err(invalid(format!(
                    "target-prohibition restriction has duplicate type {ty:?}"
                )));
            }
        }
        let mut seen_subtypes = BTreeSet::new();
        for subtype in &self.subtypes_all {
            if subtype.is_empty()
                || !subtype
                    .bytes()
                    .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_' || b == b'-')
            {
                return Err(invalid(format!(
                    "target-prohibition restriction subtype must be a non-empty lowercase token, got {subtype:?}"
                )));
            }
            if !seen_subtypes.insert(subtype.as_str()) {
                return Err(invalid(format!(
                    "target-prohibition restriction has duplicate subtype {subtype:?}"
                )));
            }
        }
        Ok(())
    }

    pub fn needs_source_facts(&self) -> bool {
        !self.colors_any.is_empty()
            || !self.colors_none.is_empty()
            || !self.types_all.is_empty()
            || !self.subtypes_all.is_empty()
    }
}

/// Typed static rule for `ability.static.target-prohibition.v1`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TargetProhibitionRule {
    pub restrictions: Vec<TargetProhibitionRestriction>,
}

impl TargetProhibitionRule {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> Result<(), Error> {
        if self.restrictions.is_empty() {
            return Err(invalid(
                "target-prohibition rule requires at least one restriction",
            ));
        }
        for restriction in &self.restrictions {
            restriction.validate()?;
        }
        Ok(())
    }

    pub fn has_excludes_other_auras(&self) -> bool {
        self.restrictions.iter().any(|r| r.excludes_other_auras)
    }
}

fn validate_actual_color(color: ManaColor, label: &str) -> Result<(), Error> {
    if matches!(color, ManaColor::Colorless) {
        return Err(invalid(format!(
            "target-prohibition restriction {label} forbids colorless"
        )));
    }
    Ok(())
}

fn invalid(message: impl Into<String>) -> Error {
    Error::new(ErrorCode::InvalidArtifact, message)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn target_prohibition_rule_validates_v1_v2_and_rejects_invalid() {
        let ground_seal = TargetProhibitionRule {
            restrictions: vec![TargetProhibitionRestriction {
                schema_version: 1,
                affected: TargetProhibitionAffected::GraveyardCards,
                controller_relation: TargetProhibitionControllerRelation::Any,
                kinds: vec![
                    TargetProhibitionSourceKind::Ability,
                    TargetProhibitionSourceKind::Spell,
                ],
                colors_any: Vec::new(),
                colors_none: Vec::new(),
                types_all: Vec::new(),
                subtypes_all: Vec::new(),
                excludes_other_auras: false,
            }],
        };
        ground_seal.validate().expect("ground seal valid");
        let encoded = serde_json::to_string(&ground_seal).expect("serialize");
        let decoded: TargetProhibitionRule = serde_json::from_str(&encoded).expect("deserialize");
        assert_eq!(decoded, ground_seal);

        let anti_magic = TargetProhibitionRule {
            restrictions: vec![TargetProhibitionRestriction {
                schema_version: 2,
                affected: TargetProhibitionAffected::AttachedCreature,
                controller_relation: TargetProhibitionControllerRelation::Any,
                kinds: vec![TargetProhibitionSourceKind::Spell],
                colors_any: Vec::new(),
                colors_none: Vec::new(),
                types_all: Vec::new(),
                subtypes_all: Vec::new(),
                excludes_other_auras: true,
            }],
        };
        anti_magic.validate().expect("anti-magic aura valid");
        assert!(anti_magic.has_excludes_other_auras());

        // Reject empty restrictions
        assert!(
            TargetProhibitionRule {
                restrictions: vec![]
            }
            .validate()
            .is_err()
        );

        // Reject v1 with excludes_other_auras = true
        let mut bad_v1 = anti_magic.clone();
        bad_v1.restrictions[0].schema_version = 1;
        assert!(bad_v1.validate().is_err());

        // Reject overlapping colors_any / colors_none
        let mut overlap = ground_seal.clone();
        overlap.restrictions[0].colors_any = vec![ManaColor::Green];
        overlap.restrictions[0].colors_none = vec![ManaColor::Green];
        assert!(overlap.validate().is_err());

        // Reject colorless
        let mut colorless = ground_seal.clone();
        colorless.restrictions[0].colors_any = vec![ManaColor::Colorless];
        assert!(colorless.validate().is_err());

        // Reject unknown fields
        let unknown: Result<TargetProhibitionRule, _> =
            serde_json::from_str(r#"{"restrictions":[],"extra":true}"#);
        assert!(unknown.is_err());
    }
}
