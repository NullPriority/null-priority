//! Closed lowering helpers for face-down casting permissions (`morph`, `megamorph`,
//! `disguise`, `cloak`), `v2` hybrid symbol parsing/validation, and
//! `permanent.turned_face_up` trigger/cost validation.
//!
//! Directly reuses `crate::game::artifacts::*` and `crate::game::events::*` with zero
//! mirror structs.
//!
//! See `specs/face-down-disguise-megamorph-69.md`:
//! - In `corpus_enriched_jsonl`, `morph` uses outer key `"morph"`, while `disguise` and
//!   `megamorph` use outer key `"face_down_method"` with inner `"method": "disguise" | "megamorph"`.
//! - `disguise` also has 10 corpus cards carrying `schema_version: 2` with
//!   `"hybrid_symbols": [...]`; this module provides `parse_disguise_hybrid_symbols` and
//!   `validate_turn_face_up_cost` ready for when `CastPermission::Disguise` gains
//!   `extended_mana: Option<ExtendedManaCost>`.

use serde_json::{Map, Value};

use super::cast_permissions::{REQUIRES_COMPLETE_CARD_PROGRAM_FIELD, closed_carrier, has_exact_keys};
use super::context::{LoweringError, LoweringResult, exact_str, is_version_one};
use super::costs::checked_mana_vector;
use super::input::AbilityIR;
use crate::game::artifacts::cast_permissions::{CastPermission, FaceDownMethod};
use crate::game::artifacts::cost::{
    ExtendedManaCost, SpecialManaSymbol, parse_special_mana_symbol,
};
use crate::game::artifacts::{AbilityKind, ManaCost};
use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing};
use crate::game::state::Zone;

/// Static specification table entry for one face-down casting permission family.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FaceDownSpec {
    pub method: FaceDownMethod,
    pub handler_id: &'static str,
    pub capability: &'static str,
    pub event: &'static str,
    pub method_name: &'static str,
    pub label: &'static str,
}

pub const FACE_DOWN_SPECS: [FaceDownSpec; 4] = [
    FaceDownSpec {
        method: FaceDownMethod::Morph,
        handler_id: "casting.morph.fixed-mana.v1",
        capability: "casting.morph.fixed_mana",
        event: "morph.action",
        method_name: "morph",
        label: "Native Morph",
    },
    FaceDownSpec {
        method: FaceDownMethod::Megamorph,
        handler_id: "casting.megamorph.fixed-mana.v1",
        capability: "casting.megamorph.fixed_mana",
        event: "megamorph.action",
        method_name: "megamorph",
        label: "Native Megamorph",
    },
    FaceDownSpec {
        method: FaceDownMethod::Disguise,
        handler_id: "casting.disguise.fixed-mana.v1",
        capability: "casting.disguise.fixed_mana",
        event: "disguise.action",
        method_name: "disguise",
        label: "Native Disguise",
    },
    FaceDownSpec {
        method: FaceDownMethod::Cloak,
        handler_id: "casting.cloak.fixed-mana.v1",
        capability: "casting.cloak.fixed_mana",
        event: "cloak.action",
        method_name: "cloak",
        label: "Native Cloak",
    },
];

pub const MORPH_SPEC: FaceDownSpec = FACE_DOWN_SPECS[0];
pub const MEGAMORPH_SPEC: FaceDownSpec = FACE_DOWN_SPECS[1];
pub const DISGUISE_SPEC: FaceDownSpec = FACE_DOWN_SPECS[2];
pub const CLOAK_SPEC: FaceDownSpec = FACE_DOWN_SPECS[3];

/// Look up the closed specification for a `FaceDownMethod`.
pub fn spec_for_method(method: FaceDownMethod) -> FaceDownSpec {
    match method {
        FaceDownMethod::Morph => MORPH_SPEC,
        FaceDownMethod::Megamorph => MEGAMORPH_SPEC,
        FaceDownMethod::Disguise => DISGUISE_SPEC,
        FaceDownMethod::Cloak => CLOAK_SPEC,
    }
}

/// Dispatch an ability across all four closed face-down permission families
/// (`morph`, `megamorph`, `disguise`, `cloak`).
pub fn lower_any_face_down_permission(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    for spec in FACE_DOWN_SPECS {
        if let Some(kind) = lower_face_down_permission(ability, &spec)? {
            return Ok(Some(kind));
        }
    }
    Ok(None)
}

/// Lower a `morph` fixed-mana face-down permission.
pub fn lower_morph(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    lower_face_down_permission(ability, &MORPH_SPEC)
}

/// Lower a `megamorph` fixed-mana face-down permission.
pub fn lower_megamorph(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    lower_face_down_permission(ability, &MEGAMORPH_SPEC)
}

/// Lower a `disguise` fixed-mana face-down permission.
pub fn lower_disguise(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    lower_face_down_permission(ability, &DISGUISE_SPEC)
}

/// Lower a `cloak` fixed-mana face-down permission.
pub fn lower_cloak(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    lower_face_down_permission(ability, &CLOAK_SPEC)
}

/// Lower one closed v1 face-down casting permission according to `spec`.
///
/// Accepts:
/// - outer key `"face_down_method"` with exact inner keys
///   `["schema_version", "method", "requirements"]` and matching `"method"`;
/// - legacy outer key `spec.method_name` (used by corpus `morph` handlers) with either
///   `["schema_version", "requirements"]` or
///   `["schema_version", "method", "requirements"]` (matching `"method"`).
///
/// Rejects simultaneous `"face_down_method"` + `spec.method_name` keys, mismatched or
/// missing inner `"method"` under `"face_down_method"`, `schema_version: 2` hybrid
/// descriptors (pending `ExtendedManaCost` on `CastPermission::Disguise`),
/// `schema_version: 3` nonmana costs, and `schema_version: 4` variable-X costs.
pub fn lower_face_down_permission(
    ability: &AbilityIR,
    spec: &FaceDownSpec,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[spec.handler_id],
        Some(spec.event),
        None,
        &[spec.capability],
    )?
    else {
        return Ok(None);
    };
    let (spec_key, descriptor) = extract_face_down_descriptor(checked, spec)?;
    let spec_version = descriptor.get("schema_version").and_then(Value::as_u64);
    match (spec.method, spec_version) {
        (FaceDownMethod::Disguise, Some(2)) => {
            let (mana, extended) = parse_disguise_v2_hybrid_cost(checked)?;
            let permission = CastPermission::Disguise {
                mana,
                extended_mana: Some(extended),
            };
            permission
                .validate()
                .map_err(|msg| LoweringError::native(msg.to_string()))?;
            return Ok(Some(AbilityKind::CastPermission { permission }));
        }
        (_, Some(2)) => {
            return Err(LoweringError::native(format!(
                "{} hybrid_symbols (schema_version 2) require ExtendedManaCost on CastPermission",
                spec.label
            )));
        }
        (_, Some(3)) => {
            return Err(LoweringError::native(format!(
                "{} nonmana face-down cost (schema_version 3) is not yet represented on CastPermission",
                spec.label
            )));
        }
        (_, Some(4)) => {
            return Err(LoweringError::native(format!(
                "{} variable-X face-down cost (schema_version 4) is not yet represented on CastPermission",
                spec.label
            )));
        }
        _ => {}
    }
    if !is_version_one(&descriptor["schema_version"]) {
        return Err(LoweringError::native(format!(
            "{} supports fixed ordinary mana (schema_version 1) only",
            spec.label
        )));
    }
    let valid_shape = if spec_key == "face_down_method" {
        has_exact_keys(descriptor, &["schema_version", "method", "requirements"])
            && exact_str(&descriptor["method"], spec.label)? == spec.method_name
    } else {
        has_exact_keys(descriptor, &["schema_version", "requirements"])
            || (has_exact_keys(descriptor, &["schema_version", "method", "requirements"])
                && exact_str(&descriptor["method"], spec.label)? == spec.method_name)
    };
    if !valid_shape {
        return Err(LoweringError::native(format!(
            "{} descriptor fields are closed",
            spec.label
        )));
    }
    let mana = checked_mana_vector(&descriptor["requirements"], true, spec.label)?;
    validate_turn_face_up_cost(spec.method, mana, None)?;
    let permission = match spec.method {
        FaceDownMethod::Morph => CastPermission::Morph { mana },
        FaceDownMethod::Megamorph => CastPermission::Megamorph { mana },
        FaceDownMethod::Disguise => CastPermission::Disguise {
            mana,
            extended_mana: None,
        },
        FaceDownMethod::Cloak => CastPermission::Cloak { mana },
    };
    permission
        .validate()
        .map_err(|msg| LoweringError::native(msg.to_string()))?;
    Ok(Some(AbilityKind::CastPermission { permission }))
}

/// Extract and validate the outer envelope and descriptor object for a face-down handler.
fn extract_face_down_descriptor<'a>(
    checked: &'a Map<String, Value>,
    spec: &FaceDownSpec,
) -> LoweringResult<(&'static str, &'a Map<String, Value>)> {
    let has_face_down_key = checked.contains_key("face_down_method");
    let has_method_key = checked.contains_key(spec.method_name);
    if has_face_down_key && has_method_key {
        return Err(LoweringError::native(format!(
            "{} requires a closed v1 face-down handler",
            spec.label
        )));
    }
    let spec_key = if has_face_down_key {
        "face_down_method"
    } else {
        spec.method_name
    };
    let valid_outer = has_exact_keys(
        checked,
        &[
            "handler_id",
            "schema_version",
            "event",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            spec_key,
        ],
    ) || has_exact_keys(checked, &["handler_id", "schema_version", "event", spec_key]);
    if !valid_outer {
        return Err(LoweringError::native(format!(
            "{} requires a closed v1 face-down handler",
            spec.label
        )));
    }
    if !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some(spec.event)
    {
        return Err(LoweringError::native(format!(
            "{} handler version or event changed",
            spec.label
        )));
    }
    if checked.contains_key(REQUIRES_COMPLETE_CARD_PROGRAM_FIELD)
        && checked[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD].as_bool() != Some(true)
    {
        return Err(LoweringError::native(format!(
            "{} requires complete card program",
            spec.label
        )));
    }
    let descriptor = checked[spec_key].as_object().ok_or_else(|| {
        LoweringError::native(format!("{} descriptor must be an object", spec.label))
    })?;
    Ok((spec_key, descriptor))
}

/// Parse a closed `v2` Disguise `face_down_method` descriptor into `(ManaCost, ExtendedManaCost)`.
///
/// Requires:
/// - `spec_key == "face_down_method"` with exact keys
///   `["schema_version", "method", "requirements", "hybrid_symbols"]`;
/// - `schema_version == 2` and `"method" == "disguise"`;
/// - non-empty `"hybrid_symbols"` array containing only valid two-color hybrid tokens
///   (e.g. `"B/R"`, `"G/W"`, `"{R/G}"`).
///
/// This helper is decoupled from `CastPermission::Disguise` so it can be wired in directly
/// once `extended_mana: Option<ExtendedManaCost>` lands on `CastPermission::Disguise`.
pub fn parse_disguise_v2_hybrid_cost(
    checked: &Map<String, Value>,
) -> LoweringResult<(ManaCost, ExtendedManaCost)> {
    let (spec_key, descriptor) = extract_face_down_descriptor(checked, &DISGUISE_SPEC)?;
    if spec_key != "face_down_method" {
        return Err(LoweringError::native(
            "Native Disguise v2 hybrid requires face_down_method descriptor key",
        ));
    }
    if descriptor.get("schema_version").and_then(Value::as_u64) != Some(2) {
        return Err(LoweringError::native(
            "Native Disguise v2 hybrid requires schema_version 2",
        ));
    }
    if !has_exact_keys(
        descriptor,
        &["schema_version", "method", "requirements", "hybrid_symbols"],
    ) || exact_str(&descriptor["method"], DISGUISE_SPEC.label)? != "disguise"
    {
        return Err(LoweringError::native(
            "Native Disguise v2 hybrid descriptor fields are closed",
        ));
    }
    let mana = checked_mana_vector(&descriptor["requirements"], true, DISGUISE_SPEC.label)?;
    let extended = parse_disguise_hybrid_symbols(&descriptor["hybrid_symbols"])?;
    validate_turn_face_up_cost(FaceDownMethod::Disguise, mana, Some(&extended))?;
    Ok((mana, extended))
}

/// Parse a non-empty JSON array of pure two-color hybrid mana symbols into a validated
/// `ExtendedManaCost` with `x_count == 0`.
pub fn parse_disguise_hybrid_symbols(raw: &Value) -> LoweringResult<ExtendedManaCost> {
    let items = raw.as_array().ok_or_else(|| {
        LoweringError::native("Native Disguise hybrid_symbols must be a JSON array")
    })?;
    if items.is_empty() {
        return Err(LoweringError::native(
            "Native Disguise hybrid_symbols must be non-empty",
        ));
    }
    let mut symbols = Vec::with_capacity(items.len());
    for item in items {
        let token = exact_str(item, "Native Disguise hybrid symbol")?;
        let parsed = parse_special_mana_symbol(token).map_err(|err| {
            LoweringError::native(format!(
                "Native Disguise hybrid symbol {token:?} is invalid: {err}"
            ))
        })?;
        match parsed {
            SpecialManaSymbol::Hybrid { .. } => symbols.push(parsed),
            _ => {
                return Err(LoweringError::native(format!(
                    "Native Disguise hybrid_symbols accepts only two-color hybrid symbols, got {token:?}"
                )));
            }
        }
    }
    let extended = ExtendedManaCost {
        symbols,
        x_count: 0,
    };
    extended
        .validate()
        .map_err(|err| LoweringError::native(format!("Invalid Disguise hybrid cost: {err}")))?;
    Ok(extended)
}

/// Validate a face-down turn-face-up mana cost pair `(base_mana, optional_extended_mana)`.
///
/// Currently only `FaceDownMethod::Disguise` permits `Some(extended)` (and only non-empty
/// pure hybrid symbols with `x_count == 0`).
pub fn validate_turn_face_up_cost(
    method: FaceDownMethod,
    _mana: ManaCost,
    extended: Option<&ExtendedManaCost>,
) -> LoweringResult<()> {
    let Some(ext) = extended else {
        return Ok(());
    };
    if method != FaceDownMethod::Disguise {
        return Err(LoweringError::native(format!(
            "{} does not support ExtendedManaCost on turn-face-up cost",
            spec_for_method(method).label
        )));
    }
    if ext.is_empty() {
        return Err(LoweringError::native(
            "Native Disguise extended_mana must be non-empty when present",
        ));
    }
    if ext.x_count > 0 {
        return Err(LoweringError::native(
            "Native Disguise extended_mana does not support variable X",
        ));
    }
    if !ext
        .symbols
        .iter()
        .all(|sym| matches!(sym, SpecialManaSymbol::Hybrid { .. }))
    {
        return Err(LoweringError::native(
            "Native Disguise extended_mana accepts only two-color hybrid symbols",
        ));
    }
    ext.validate()
        .map_err(|err| LoweringError::native(format!("Invalid Disguise extended_mana: {err}")))?;
    Ok(())
}

/// Validate a lowered `permanent.turned_face_up` trigger `Subscription` against the
/// closed v6 face-down trigger invariants.
///
/// Checks:
/// - `schema_version >= 6`;
/// - `timing` is `Timing::TurnedFaceUp { subject, predicate, .. }`;
/// - `source == SourceRoster::Battlefield`;
/// - `cardinality == Cardinality::EachMember`;
/// - `predicate.zones == [Zone::Battlefield]`;
/// - `subject != SubjectRelation::OwnedCommander`;
/// - `subscription.validate()` succeeds.
pub fn validate_turned_face_up_trigger(
    schema_version: u16,
    subscription: &Subscription,
) -> LoweringResult<()> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "permanent.turned_face_up trigger requires schema-v6",
        ));
    }
    let Timing::TurnedFaceUp {
        subject, predicate, ..
    } = &subscription.timing
    else {
        return Err(LoweringError::native(
            "Expected Timing::TurnedFaceUp subscription",
        ));
    };
    if subscription.source != SourceRoster::Battlefield {
        return Err(LoweringError::native(
            "permanent.turned_face_up trigger must observe the battlefield",
        ));
    }
    if subscription.cardinality != Cardinality::EachMember {
        return Err(LoweringError::native(
            "permanent.turned_face_up trigger requires EachMember cardinality",
        ));
    }
    if predicate.zones.as_slice() != [Zone::Battlefield] {
        return Err(LoweringError::native(
            "permanent.turned_face_up predicate must be scoped to Zone::Battlefield",
        ));
    }
    if *subject == SubjectRelation::OwnedCommander {
        return Err(LoweringError::native(
            "permanent.turned_face_up does not support OwnedCommander subject",
        ));
    }
    subscription.validate().map_err(|err| {
        LoweringError::native(format!("Invalid permanent.turned_face_up trigger: {err}"))
    })?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::ManaColor;
    use crate::game::artifacts::object_predicate::ObjectPredicate;
    use crate::game::artifacts::trigger::PlayerRelation;
    use serde_json::json;

    fn mana_json(generic: u16, w: u16, u: u16, b: u16, r: u16, g: u16, c: u16) -> Value {
        json!({
            "GENERIC": generic,
            "W": w,
            "U": u,
            "B": b,
            "R": r,
            "G": g,
            "C": c,
        })
    }

    fn face_down_ability(event: &str, cap: &str, handler: Value) -> AbilityIR {
        AbilityIR {
            key: format!("oid:{event}"),
            ability_id: event.to_string(),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: "all".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![cap.to_string()],
            handlers: vec![handler],
            ..AbilityIR::default()
        }
    }

    #[test]
    fn disguise_v1_face_down_method_shape() {
        let ability = face_down_ability(
            "disguise.action",
            "casting.disguise.fixed_mana",
            json!({
                "handler_id": "casting.disguise.fixed-mana.v1",
                "schema_version": 1,
                "event": "disguise.action",
                "requires_complete_card_program": true,
                "face_down_method": {
                    "schema_version": 1,
                    "method": "disguise",
                    "requirements": mana_json(1, 0, 1, 0, 0, 0, 0),
                },
            }),
        );
        let kind = lower_disguise(&ability).unwrap().unwrap();
        assert_eq!(
            kind,
            AbilityKind::CastPermission {
                permission: CastPermission::Disguise {
                    mana: ManaCost {
                        generic: 1,
                        colored: [0, 1, 0, 0, 0, 0],
                    },
                    extended_mana: None,
                },
            }
        );
    }

    #[test]
    fn megamorph_v1_face_down_method_shape() {
        let ability = face_down_ability(
            "megamorph.action",
            "casting.megamorph.fixed_mana",
            json!({
                "handler_id": "casting.megamorph.fixed-mana.v1",
                "schema_version": 1,
                "event": "megamorph.action",
                "requires_complete_card_program": true,
                "face_down_method": {
                    "schema_version": 1,
                    "method": "megamorph",
                    "requirements": mana_json(1, 0, 1, 0, 0, 0, 0),
                },
            }),
        );
        let kind = lower_megamorph(&ability).unwrap().unwrap();
        assert_eq!(
            kind,
            AbilityKind::CastPermission {
                permission: CastPermission::Megamorph {
                    mana: ManaCost {
                        generic: 1,
                        colored: [0, 1, 0, 0, 0, 0],
                    },
                },
            }
        );
    }

    #[test]
    fn morph_legacy_key_shape() {
        let ability = face_down_ability(
            "morph.action",
            "casting.morph.fixed_mana",
            json!({
                "handler_id": "casting.morph.fixed-mana.v1",
                "schema_version": 1,
                "event": "morph.action",
                "requires_complete_card_program": true,
                "morph": {
                    "schema_version": 1,
                    "requirements": mana_json(1, 0, 0, 0, 0, 0, 1),
                },
            }),
        );
        let kind = lower_any_face_down_permission(&ability).unwrap().unwrap();
        assert_eq!(
            kind,
            AbilityKind::CastPermission {
                permission: CastPermission::Morph {
                    mana: ManaCost {
                        generic: 1,
                        colored: [0, 0, 0, 0, 0, 1],
                    },
                },
            }
        );
    }

    #[test]
    fn cloak_v1_face_down_method_shape() {
        let ability = face_down_ability(
            "cloak.action",
            "casting.cloak.fixed_mana",
            json!({
                "handler_id": "casting.cloak.fixed-mana.v1",
                "schema_version": 1,
                "event": "cloak.action",
                "requires_complete_card_program": true,
                "face_down_method": {
                    "schema_version": 1,
                    "method": "cloak",
                    "requirements": mana_json(2, 0, 0, 0, 0, 0, 0),
                },
            }),
        );
        let kind = lower_cloak(&ability).unwrap().unwrap();
        assert_eq!(
            kind,
            AbilityKind::CastPermission {
                permission: CastPermission::Cloak {
                    mana: ManaCost {
                        generic: 2,
                        colored: [0; 6],
                    },
                },
            }
        );
    }

    #[test]
    fn rejects_mismatched_and_missing_inner_method() {
        let mismatched = face_down_ability(
            "disguise.action",
            "casting.disguise.fixed_mana",
            json!({
                "handler_id": "casting.disguise.fixed-mana.v1",
                "schema_version": 1,
                "event": "disguise.action",
                "requires_complete_card_program": true,
                "face_down_method": {
                    "schema_version": 1,
                    "method": "megamorph",
                    "requirements": mana_json(1, 0, 0, 0, 0, 0, 0),
                },
            }),
        );
        assert!(lower_disguise(&mismatched).is_err());

        let missing = face_down_ability(
            "disguise.action",
            "casting.disguise.fixed_mana",
            json!({
                "handler_id": "casting.disguise.fixed-mana.v1",
                "schema_version": 1,
                "event": "disguise.action",
                "requires_complete_card_program": true,
                "face_down_method": {
                    "schema_version": 1,
                    "requirements": mana_json(1, 0, 0, 0, 0, 0, 0),
                },
            }),
        );
        assert!(lower_disguise(&missing).is_err());
    }

    #[test]
    fn rejects_both_spec_keys_simultaneously() {
        let both = face_down_ability(
            "disguise.action",
            "casting.disguise.fixed_mana",
            json!({
                "handler_id": "casting.disguise.fixed-mana.v1",
                "schema_version": 1,
                "event": "disguise.action",
                "requires_complete_card_program": true,
                "disguise": {
                    "schema_version": 1,
                    "requirements": mana_json(1, 0, 0, 0, 0, 0, 0),
                },
                "face_down_method": {
                    "schema_version": 1,
                    "method": "disguise",
                    "requirements": mana_json(1, 0, 0, 0, 0, 0, 0),
                },
            }),
        );
        assert!(lower_disguise(&both).is_err());
    }

    #[test]
    fn rejects_v2_v3_v4_with_explicit_errors() {
        let v2 = face_down_ability(
            "disguise.action",
            "casting.disguise.fixed_mana",
            json!({
                "handler_id": "casting.disguise.fixed-mana.v1",
                "schema_version": 1,
                "event": "disguise.action",
                "requires_complete_card_program": true,
                "face_down_method": {
                    "schema_version": 2,
                    "method": "disguise",
                    "requirements": mana_json(2, 0, 0, 0, 0, 0, 0),
                    "hybrid_symbols": ["B/R", "B/R"],
                },
            }),
        );
        let kind = lower_disguise(&v2).unwrap().unwrap();
        assert_eq!(
            kind,
            AbilityKind::CastPermission {
                permission: CastPermission::Disguise {
                    mana: ManaCost {
                        generic: 2,
                        colored: [0, 0, 0, 0, 0, 0],
                    },
                    extended_mana: Some(ExtendedManaCost {
                        symbols: vec![
                            SpecialManaSymbol::Hybrid {
                                left: ManaColor::Black,
                                right: ManaColor::Red,
                            },
                            SpecialManaSymbol::Hybrid {
                                left: ManaColor::Black,
                                right: ManaColor::Red,
                            },
                        ],
                        x_count: 0,
                    }),
                },
            }
        );

        let v3 = face_down_ability(
            "morph.action",
            "casting.morph.fixed_mana",
            json!({
                "handler_id": "casting.morph.fixed-mana.v1",
                "schema_version": 1,
                "event": "morph.action",
                "requires_complete_card_program": true,
                "morph": {
                    "schema_version": 3,
                    "requirements": mana_json(0, 0, 0, 0, 0, 0, 0),
                },
            }),
        );
        assert!(lower_morph(&v3).unwrap_err().message.contains("nonmana"));

        let v4 = face_down_ability(
            "disguise.action",
            "casting.disguise.fixed_mana",
            json!({
                "handler_id": "casting.disguise.fixed-mana.v1",
                "schema_version": 1,
                "event": "disguise.action",
                "requires_complete_card_program": true,
                "face_down_method": {
                    "schema_version": 4,
                    "method": "disguise",
                    "requirements": mana_json(1, 0, 0, 0, 0, 0, 0),
                    "x_symbols": 1,
                },
            }),
        );
        assert!(lower_disguise(&v4).unwrap_err().message.contains("variable-X"));
    }

    #[test]
    fn parses_valid_v2_hybrid_symbols_for_disguise() {
        let handler = json!({
            "handler_id": "casting.disguise.fixed-mana.v1",
            "schema_version": 1,
            "event": "disguise.action",
            "requires_complete_card_program": true,
            "face_down_method": {
                "schema_version": 2,
                "method": "disguise",
                "requirements": mana_json(2, 0, 0, 0, 0, 0, 0),
                "hybrid_symbols": ["B/R", "{B/R}"],
            },
        });
        let (mana, ext) = parse_disguise_v2_hybrid_cost(handler.as_object().unwrap()).unwrap();
        assert_eq!(
            mana,
            ManaCost {
                generic: 2,
                colored: [0; 6],
            }
        );
        assert_eq!(ext.x_count, 0);
        assert_eq!(
            ext.symbols,
            vec![
                SpecialManaSymbol::Hybrid {
                    left: ManaColor::Black,
                    right: ManaColor::Red,
                },
                SpecialManaSymbol::Hybrid {
                    left: ManaColor::Black,
                    right: ManaColor::Red,
                },
            ]
        );
    }

    #[test]
    fn rejects_empty_non_hybrid_and_twobrid_symbols() {
        assert!(parse_disguise_hybrid_symbols(&json!([])).is_err());
        assert!(parse_disguise_hybrid_symbols(&json!(["G/P"])).is_err());
        assert!(parse_disguise_hybrid_symbols(&json!(["2/R"])).is_err());
        assert!(parse_disguise_hybrid_symbols(&json!(["S"])).is_err());
        assert!(parse_disguise_hybrid_symbols(&json!("B/R")).is_err());

        let with_x = ExtendedManaCost {
            symbols: vec![SpecialManaSymbol::Hybrid {
                left: ManaColor::Green,
                right: ManaColor::White,
            }],
            x_count: 1,
        };
        assert!(
            validate_turn_face_up_cost(
                FaceDownMethod::Disguise,
                ManaCost {
                    generic: 0,
                    colored: [0; 6],
                },
                Some(&with_x)
            )
            .is_err()
        );
        let valid_ext = ExtendedManaCost {
            symbols: vec![SpecialManaSymbol::Hybrid {
                left: ManaColor::Green,
                right: ManaColor::White,
            }],
            x_count: 0,
        };
        assert!(
            validate_turn_face_up_cost(
                FaceDownMethod::Morph,
                ManaCost {
                    generic: 0,
                    colored: [0; 6],
                },
                Some(&valid_ext)
            )
            .is_err()
        );
    }

    #[test]
    fn validates_turned_face_up_subscription_and_rejects_invalid_envelopes() {
        let valid = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::TurnedFaceUp {
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                actor: PlayerRelation::Controller,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(validate_turned_face_up_trigger(6, &valid).is_ok());
        assert!(validate_turned_face_up_trigger(5, &valid).is_err());

        let wrong_zone = Subscription {
            timing: Timing::TurnedFaceUp {
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                },
                actor: PlayerRelation::Controller,
            },
            ..valid.clone()
        };
        assert!(validate_turned_face_up_trigger(6, &wrong_zone).is_err());

        let owned_commander = Subscription {
            timing: Timing::TurnedFaceUp {
                subject: SubjectRelation::OwnedCommander,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                actor: PlayerRelation::Controller,
            },
            ..valid
        };
        assert!(validate_turned_face_up_trigger(6, &owned_commander).is_err());
    }
}
