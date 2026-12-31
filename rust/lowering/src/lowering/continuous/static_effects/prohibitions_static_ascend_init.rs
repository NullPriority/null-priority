//! Static controller-player target protection and target prohibition lowering
//! (`ability.static.controller-player-target-protection.v1` and
//! `ability.static.target-prohibition.v1`, CR 601.2c / 702.11 / 702.18).
//!
//! Partitioned verbatim from `w8_static_ascend_init.rs`.

#![allow(dead_code)]

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};
use serde_json::Value;

use _np_rules_native::game::artifacts::{CardType, ManaColor};

use crate::lowering::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_str, exact_str_list,
    has_exact_keys,
};
use crate::lowering::continuous::static_effects::ascend::{
    require_capability, require_handler_envelope, require_static_shell, require_v6,
};
use crate::lowering::input::AbilityIR;
use crate::lowering::predicates::parse_card_type;

pub(crate) const HANDLER_CONTROLLER_PLAYER_TARGET_PROTECTION_V1: &str =
    "ability.static.controller-player-target-protection.v1";
pub(crate) const HANDLER_TARGET_PROHIBITION_V1: &str = "ability.static.target-prohibition.v1";

pub(crate) const CAP_PLAYER_STATIC_HEXPROOF_SHROUD: &str = "target.player.static_hexproof_shroud";
pub(crate) const CAP_TARGET_PROHIBITION: &str = "target.prohibition.fixed_source_quality";
pub(crate) const CAP_EXCLUDES_OTHER_AURAS: &str = "attachment.aura.excludes_other_auras";

const HANDLER_PROTECTION_KEYS: &[&str] = &["event", "handler_id", "keyword", "schema_version"];
const HANDLER_PROHIBITION_KEYS: &[&str] =
    &["event", "handler_id", "restrictions", "schema_version"];

const TARGET_PROHIBITION_V1_KEYS: &[&str] = &[
    "affected",
    "colors_any",
    "colors_none",
    "controller_relation",
    "kinds",
    "schema_version",
    "subtypes_all",
    "types_all",
];
const TARGET_PROHIBITION_V2_KEYS: &[&str] = &[
    "affected",
    "colors_any",
    "colors_none",
    "controller_relation",
    "excludes_other_auras",
    "kinds",
    "schema_version",
    "subtypes_all",
    "types_all",
];

/// Player protection keyword granted by `ability.static.controller-player-target-protection.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum PlayerProtectionKeyword {
    Hexproof,
    Shroud,
}

impl PlayerProtectionKeyword {
    pub(crate) fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "hexproof" => Ok(Self::Hexproof),
            "shroud" => Ok(Self::Shroud),
            other => Err(LoweringError::native(format!(
                "unsupported controller-player-target-protection.v1 keyword {other:?}"
            ))),
        }
    }
}

/// Typed spec for `ability.static.controller-player-target-protection.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ControllerPlayerTargetProtectionSpec {
    pub(crate) keyword: PlayerProtectionKeyword,
}

impl ControllerPlayerTargetProtectionSpec {
    pub(crate) const fn requires_v6(&self) -> bool {
        true
    }
}

/// Affected entity scope in `ability.static.target-prohibition.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum TargetProhibitionAffected {
    Source,
    AttachedCreature,
    GraveyardCards,
    ControlledCreatures,
    Creatures,
}

impl TargetProhibitionAffected {
    pub(crate) fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "source" => Ok(Self::Source),
            "attached_creature" => Ok(Self::AttachedCreature),
            "graveyard_cards" => Ok(Self::GraveyardCards),
            "controlled_creatures" => Ok(Self::ControlledCreatures),
            "creatures" => Ok(Self::Creatures),
            other => Err(LoweringError::native(format!(
                "unsupported target-prohibition.v1 affected {other:?}"
            ))),
        }
    }
}

/// Source controller relation in `ability.static.target-prohibition.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum TargetProhibitionControllerRelation {
    Any,
    ActingOpponent,
    SourceOpponent,
}

impl TargetProhibitionControllerRelation {
    pub(crate) fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "any" => Ok(Self::Any),
            "acting_opponent" => Ok(Self::ActingOpponent),
            "source_opponent" => Ok(Self::SourceOpponent),
            other => Err(LoweringError::native(format!(
                "unsupported target-prohibition.v1 controller_relation {other:?}"
            ))),
        }
    }
}

/// Source stack kind prohibited by `ability.static.target-prohibition.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum TargetProhibitionSourceKind {
    Ability,
    Spell,
}

impl TargetProhibitionSourceKind {
    pub(crate) fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "ability" => Ok(Self::Ability),
            "spell" => Ok(Self::Spell),
            other => Err(LoweringError::native(format!(
                "unsupported target-prohibition.v1 kind {other:?}"
            ))),
        }
    }
}

/// One restriction entry inside `ability.static.target-prohibition.v1`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct TargetProhibitionRestriction {
    pub(crate) schema_version: u8,
    pub(crate) affected: TargetProhibitionAffected,
    pub(crate) controller_relation: TargetProhibitionControllerRelation,
    pub(crate) kinds: Vec<TargetProhibitionSourceKind>,
    pub(crate) colors_any: Vec<ManaColor>,
    pub(crate) colors_none: Vec<ManaColor>,
    pub(crate) types_all: Vec<CardType>,
    pub(crate) subtypes_all: Vec<String>,
    pub(crate) excludes_other_auras: bool,
}

impl TargetProhibitionRestriction {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if self.schema_version != 1 && self.schema_version != 2 {
            return Err(LoweringError::native(format!(
                "target-prohibition.v1 restriction schema_version must be 1 or 2, got {}",
                self.schema_version
            )));
        }
        if self.schema_version == 1 && self.excludes_other_auras {
            return Err(LoweringError::native(
                "target-prohibition.v1 restriction schema_version 1 cannot set excludes_other_auras",
            ));
        }
        if self.kinds.is_empty() {
            return Err(LoweringError::native(
                "target-prohibition.v1 restriction requires at least one source kind",
            ));
        }
        let mut seen_kinds = BTreeSet::new();
        for kind in &self.kinds {
            if !seen_kinds.insert(*kind) {
                return Err(LoweringError::native(format!(
                    "target-prohibition.v1 restriction has duplicate kind {kind:?}"
                )));
            }
        }
        let mut any_colors = BTreeSet::new();
        for color in &self.colors_any {
            if !any_colors.insert(*color) {
                return Err(LoweringError::native(format!(
                    "target-prohibition.v1 restriction has duplicate colors_any entry {color:?}"
                )));
            }
        }
        let mut none_colors = BTreeSet::new();
        for color in &self.colors_none {
            if !none_colors.insert(*color) {
                return Err(LoweringError::native(format!(
                    "target-prohibition.v1 restriction has duplicate colors_none entry {color:?}"
                )));
            }
            if any_colors.contains(color) {
                return Err(LoweringError::native(format!(
                    "target-prohibition.v1 restriction color {color:?} appears in both colors_any and colors_none"
                )));
            }
        }
        let mut seen_types = BTreeSet::new();
        for ty in &self.types_all {
            if !seen_types.insert(*ty) {
                return Err(LoweringError::native(format!(
                    "target-prohibition.v1 restriction has duplicate type {ty:?}"
                )));
            }
        }
        let mut seen_subtypes = BTreeSet::new();
        for subtype in &self.subtypes_all {
            validate_lowercase_token(subtype, "target_prohibition.subtypes_all")?;
            if !seen_subtypes.insert(subtype.as_str()) {
                return Err(LoweringError::native(format!(
                    "target-prohibition.v1 restriction has duplicate subtype {subtype:?}"
                )));
            }
        }
        Ok(())
    }
}

/// Typed spec for `ability.static.target-prohibition.v1`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct TargetProhibitionSpec {
    pub(crate) restrictions: Vec<TargetProhibitionRestriction>,
}

impl TargetProhibitionSpec {
    pub(crate) const fn requires_v6(&self) -> bool {
        true
    }

    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if self.restrictions.is_empty() {
            return Err(LoweringError::native(
                "target-prohibition.v1 requires at least one restriction",
            ));
        }
        for restriction in &self.restrictions {
            restriction.validate()?;
        }
        Ok(())
    }
}

fn validate_lowercase_token(token: &str, label: &str) -> LoweringResult<()> {
    if token.is_empty()
        || !token
            .bytes()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_' || b == b'-')
    {
        return Err(LoweringError::native(format!(
            "{label} must be a non-empty lowercase token, got {token:?}"
        )));
    }
    Ok(())
}

fn parse_mana_color(raw: &str, label: &str) -> LoweringResult<ManaColor> {
    match raw {
        "W" => Ok(ManaColor::White),
        "U" => Ok(ManaColor::Blue),
        "B" => Ok(ManaColor::Black),
        "R" => Ok(ManaColor::Red),
        "G" => Ok(ManaColor::Green),
        other => Err(LoweringError::native(format!(
            "{label} unsupported mana color {other:?}"
        ))),
    }
}

/// Lowers `ability.static.controller-player-target-protection.v1`.
pub(crate) fn lower_controller_player_target_protection_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<ControllerPlayerTargetProtectionSpec> {
    require_v6(ctx, HANDLER_CONTROLLER_PLAYER_TARGET_PROTECTION_V1)?;
    require_static_shell(ability, HANDLER_CONTROLLER_PLAYER_TARGET_PROTECTION_V1)?;
    require_capability(
        ability,
        CAP_PLAYER_STATIC_HEXPROOF_SHROUD,
        HANDLER_CONTROLLER_PLAYER_TARGET_PROTECTION_V1,
    )?;
    let map = require_handler_envelope(
        handler,
        HANDLER_PROTECTION_KEYS,
        HANDLER_CONTROLLER_PLAYER_TARGET_PROTECTION_V1,
        HANDLER_CONTROLLER_PLAYER_TARGET_PROTECTION_V1,
    )?;
    let keyword = PlayerProtectionKeyword::parse(exact_str(
        &map["keyword"],
        "controller_player_target_protection.keyword",
    )?)?;
    Ok(ControllerPlayerTargetProtectionSpec { keyword })
}

/// Lowers `ability.static.target-prohibition.v1`.
pub(crate) fn lower_target_prohibition_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<TargetProhibitionSpec> {
    require_v6(ctx, HANDLER_TARGET_PROHIBITION_V1)?;
    require_static_shell(ability, HANDLER_TARGET_PROHIBITION_V1)?;
    require_capability(
        ability,
        CAP_TARGET_PROHIBITION,
        HANDLER_TARGET_PROHIBITION_V1,
    )?;
    let map = require_handler_envelope(
        handler,
        HANDLER_PROHIBITION_KEYS,
        HANDLER_TARGET_PROHIBITION_V1,
        HANDLER_TARGET_PROHIBITION_V1,
    )?;
    let arr = map["restrictions"].as_array().ok_or_else(|| {
        LoweringError::native("target-prohibition.v1 restrictions must be an array")
    })?;
    let mut restrictions = Vec::with_capacity(arr.len());
    for (idx, item) in arr.iter().enumerate() {
        let label = format!("target_prohibition.restrictions[{idx}]");
        let obj = item
            .as_object()
            .ok_or_else(|| LoweringError::native(format!("{label} must be an object")))?;
        let raw_sv = obj
            .get("schema_version")
            .and_then(Value::as_u64)
            .ok_or_else(|| {
                LoweringError::native(format!("{label}.schema_version must be an integer"))
            })?;
        let (schema_version, rmap, excludes_other_auras) = match raw_sv {
            1 => {
                let rmap = has_exact_keys(item, TARGET_PROHIBITION_V1_KEYS, &label)?;
                (1u8, rmap, false)
            }
            2 => {
                let rmap = has_exact_keys(item, TARGET_PROHIBITION_V2_KEYS, &label)?;
                let excludes = exact_bool(
                    &rmap["excludes_other_auras"],
                    &format!("{label}.excludes_other_auras"),
                )?;
                if excludes {
                    require_capability(ability, CAP_EXCLUDES_OTHER_AURAS, &label)?;
                }
                (2u8, rmap, excludes)
            }
            other => {
                return Err(LoweringError::native(format!(
                    "{label}.schema_version must be 1 or 2, got {other}"
                )));
            }
        };
        let affected = TargetProhibitionAffected::parse(exact_str(
            &rmap["affected"],
            &format!("{label}.affected"),
        )?)?;
        let controller_relation = TargetProhibitionControllerRelation::parse(exact_str(
            &rmap["controller_relation"],
            &format!("{label}.controller_relation"),
        )?)?;
        let mut kinds = Vec::new();
        for raw_kind in exact_str_list(&rmap["kinds"], &format!("{label}.kinds"))? {
            kinds.push(TargetProhibitionSourceKind::parse(raw_kind)?);
        }
        let mut colors_any = Vec::new();
        for raw_color in exact_str_list(&rmap["colors_any"], &format!("{label}.colors_any"))? {
            colors_any.push(parse_mana_color(raw_color, &format!("{label}.colors_any"))?);
        }
        let mut colors_none = Vec::new();
        for raw_color in exact_str_list(&rmap["colors_none"], &format!("{label}.colors_none"))? {
            colors_none.push(parse_mana_color(
                raw_color,
                &format!("{label}.colors_none"),
            )?);
        }
        let mut types_all = Vec::new();
        for raw_ty in exact_str_list(&rmap["types_all"], &format!("{label}.types_all"))? {
            types_all.push(parse_card_type(raw_ty)?);
        }
        let subtypes_all = exact_str_list(&rmap["subtypes_all"], &format!("{label}.subtypes_all"))?
            .into_iter()
            .map(str::to_string)
            .collect();
        restrictions.push(TargetProhibitionRestriction {
            schema_version,
            affected,
            controller_relation,
            kinds,
            colors_any,
            colors_none,
            types_all,
            subtypes_all,
            excludes_other_auras,
        });
    }
    let spec = TargetProhibitionSpec { restrictions };
    spec.validate()?;
    Ok(spec)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::continuous::static_effects::ascend::EVENT_EVALUATE;
    use crate::lowering::input::{CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn sample_program() -> CardProgram {
        CardProgram {
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        }
    }

    fn make_ability(capabilities: &[&str], handler: Value) -> AbilityIR {
        AbilityIR {
            event: EVENT_EVALUATE.to_string(),
            active_zone: "battlefield".to_string(),
            capability_dependencies: capabilities.iter().map(|s| (*s).to_string()).collect(),
            handlers: vec![handler],
            ..AbilityIR::default()
        }
    }

    #[test]
    fn controller_player_target_protection_v1_accepts_hexproof_and_shroud() {
        let record = CardRecord::default();
        let program = sample_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        for (kw, expected) in [
            ("hexproof", PlayerProtectionKeyword::Hexproof),
            ("shroud", PlayerProtectionKeyword::Shroud),
        ] {
            let handler = json!({
                "event": "characteristics.evaluate",
                "handler_id": HANDLER_CONTROLLER_PLAYER_TARGET_PROTECTION_V1,
                "keyword": kw,
                "schema_version": 1
            });
            let ab = make_ability(&[CAP_PLAYER_STATIC_HEXPROOF_SHROUD], handler);
            let spec = lower_controller_player_target_protection_v1(&ctx_v6, &ab, &ab.handlers[0])
                .expect("protection lowers");
            assert_eq!(spec.keyword, expected);
        }

        let bad_kw = json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_CONTROLLER_PLAYER_TARGET_PROTECTION_V1,
            "keyword": "ward",
            "schema_version": 1
        });
        let ab_bad = make_ability(&[CAP_PLAYER_STATIC_HEXPROOF_SHROUD], bad_kw);
        assert!(
            lower_controller_player_target_protection_v1(&ctx_v6, &ab_bad, &ab_bad.handlers[0])
                .is_err()
        );
    }

    #[test]
    fn target_prohibition_v1_accepts_v1_and_v2_and_rejects_invalid() {
        let record = CardRecord::default();
        let program = sample_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        // Ground Seal / Silent Gravestone shape (v1)
        let gy_handler = json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_TARGET_PROHIBITION_V1,
            "restrictions": [{
                "affected": "graveyard_cards",
                "colors_any": [],
                "colors_none": [],
                "controller_relation": "any",
                "kinds": ["ability", "spell"],
                "schema_version": 1,
                "subtypes_all": [],
                "types_all": []
            }],
            "schema_version": 1
        });
        let ab_gy = make_ability(&[CAP_TARGET_PROHIBITION], gy_handler);
        let spec_gy = lower_target_prohibition_v1(&ctx_v6, &ab_gy, &ab_gy.handlers[0])
            .expect("graveyard prohibition lowers");
        assert_eq!(spec_gy.restrictions.len(), 1);
        assert_eq!(
            spec_gy.restrictions[0].affected,
            TargetProhibitionAffected::GraveyardCards
        );

        // Anti-Magic Aura shape (v2 with excludes_other_auras)
        let aura_handler = json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_TARGET_PROHIBITION_V1,
            "restrictions": [{
                "affected": "attached_creature",
                "colors_any": [],
                "colors_none": [],
                "controller_relation": "any",
                "excludes_other_auras": true,
                "kinds": ["spell"],
                "schema_version": 2,
                "subtypes_all": [],
                "types_all": []
            }],
            "schema_version": 1
        });
        let ab_aura = make_ability(
            &[CAP_TARGET_PROHIBITION, CAP_EXCLUDES_OTHER_AURAS],
            aura_handler.clone(),
        );
        let spec_aura = lower_target_prohibition_v1(&ctx_v6, &ab_aura, &ab_aura.handlers[0])
            .expect("v2 excludes_other_auras lowers");
        assert!(spec_aura.restrictions[0].excludes_other_auras);

        let ab_aura_missing_cap = make_ability(&[CAP_TARGET_PROHIBITION], aura_handler);
        assert!(
            lower_target_prohibition_v1(
                &ctx_v6,
                &ab_aura_missing_cap,
                &ab_aura_missing_cap.handlers[0]
            )
            .is_err()
        );

        let overlapping_colors = json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_TARGET_PROHIBITION_V1,
            "restrictions": [{
                "affected": "source",
                "colors_any": ["G"],
                "colors_none": ["G"],
                "controller_relation": "any",
                "kinds": ["spell"],
                "schema_version": 1,
                "subtypes_all": [],
                "types_all": []
            }],
            "schema_version": 1
        });
        let ab_overlap = make_ability(&[CAP_TARGET_PROHIBITION], overlapping_colors);
        assert!(
            lower_target_prohibition_v1(&ctx_v6, &ab_overlap, &ab_overlap.handlers[0]).is_err()
        );
    }
}
