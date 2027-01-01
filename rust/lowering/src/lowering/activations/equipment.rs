//! Equip, restricted equip, planeswalker equip, and reconfigure activation lowering.

use std::collections::BTreeSet;
use serde_json::{Map, Value, json};
use crate::lowering::context::{LoweringContext, LoweringError, LoweringResult};
use crate::lowering::costs::checked_mana_vector;
use crate::lowering::input::{AbilityIR, parse_type_line};
use _np_rules_native::game::artifacts::activation_requirements::AttachmentActivation;
use _np_rules_native::game::artifacts::ManaCost;

use super::catalog::{ActivationFlags, EQUIP_CAPABILITY, GRANTED_EQUIP_CAPABILITIES, PLANESWALKER_EQUIP_CAPABILITY, RECONFIGURE_CAPABILITY, RESTRICTED_EQUIP_CAPABILITY, SourceMeta, catalog_matches, expected_cost_schema, handler_id, mana_cost_to_json, mana_is_nonzero};

pub(super) fn equip_target_schema() -> Value {
    json!({
        "categories": ["permanent"],
        "controller": "you",
        "count": 1,
        "creature": true,
        "zones": ["battlefield"],
    })
}

pub(super) fn restricted_equip_target_schema() -> Value {
    json!({
        "categories": ["permanent"],
        "controller": "you",
        "count": 1,
        "creature": true,
        "supertypes_any": ["legendary"],
        "zones": ["battlefield"],
    })
}

pub(super) fn equip_planeswalker_target_schema() -> Value {
    json!({
        "categories": ["permanent"],
        "controller": "you",
        "count": 1,
        "types_all": ["planeswalker"],
        "zones": ["battlefield"],
    })
}

pub(super) fn verified_restricted_equip_target_schema(raw: &Map<String, Value>) -> Option<Value> {
    let schema = raw.get("target_schema")?.as_object()?;
    if schema.len() != 6
        || schema.get("categories") != Some(&json!(["permanent"]))
        || schema.get("controller") != Some(&json!("you"))
        || schema.get("count") != Some(&json!(1))
        || schema.get("creature") != Some(&json!(true))
        || schema.get("zones") != Some(&json!(["battlefield"]))
    {
        return None;
    }
    let has_valid_restriction = if schema.get("supertypes_any") == Some(&json!(["legendary"])) {
        true
    } else if schema.get("commander") == Some(&json!(true)) {
        true
    } else if schema.get("token") == Some(&json!(true)) {
        true
    } else if let Some(subtypes) = schema.get("subtypes_any").and_then(Value::as_array) {
        if subtypes.is_empty() {
            false
        } else {
            let mut seen = BTreeSet::new();
            subtypes.iter().all(|v| {
                v.as_str().is_some_and(|s| {
                    !s.is_empty()
                        && s == s.trim()
                        && s == s.to_ascii_lowercase()
                        && seen.insert(s)
                })
            })
        }
    } else {
        false
    };
    if has_valid_restriction {
        Some(Value::Object(schema.clone()))
    } else {
        None
    }
}

pub(super) fn reconfigure_target_schema() -> Value {
    json!({
        "categories": ["permanent"],
        "controller": "you",
        "count": 1,
        "creature": true,
        "source_exclusion": true,
        "zones": ["battlefield"],
    })
}

pub(super) fn attach_source_effect() -> Value {
    json!({
        "op": "attach",
        "source": "$source.zone_object",
        "target": "$target.0",
        "attachment_kind": "equipment",
    })
}

pub(super) fn unattach_source_effect() -> Value {
    json!({
        "op": "unattach",
        "source": "$source.zone_object",
    })
}

pub(super) fn reconfigure_unattach_condition() -> Value {
    json!([{
        "card_type": null,
        "kind": "source_attached_to_creature",
        "minimum": null,
    }])
}

fn common_attachment_catalog_ok(
    raw: &Map<String, Value>,
    allow_zero_mana: bool,
    allow_reconfigure_unattach_condition: bool,
    allow_once_per_turn: bool,
) -> bool {
    let conditions_ok = raw.get("activation_conditions") == Some(&json!([]))
        || (allow_reconfigure_unattach_condition
            && raw.get("activation_conditions") == Some(&reconfigure_unattach_condition()));
    let limit_ok = if allow_once_per_turn {
        raw.get("activation_limit")
            .is_none_or(|v| v.is_null() || v == &json!("once_per_turn"))
    } else {
        raw.get("activation_limit") == Some(&Value::Null)
    };
    let default_checks = raw.get("zones") == Some(&json!(["battlefield"]))
        && raw.get("sorcery_speed") == Some(&json!(true))
        && raw.get("tap_source") == Some(&json!(false))
        && raw.get("sacrifice_source") == Some(&json!(false))
        && raw.get("mana_ability") == Some(&json!(false))
        && raw.get("discard_source") == Some(&json!(false))
        && raw.get("exile_source") == Some(&json!(false))
        && raw.get("untap_source") == Some(&json!(false))
        && raw.get("life_payment") == Some(&json!(0))
        && raw.get("energy_payment") == Some(&json!(0))
        && raw.get("loyalty_delta") == Some(&Value::Null)
        && raw.get("choices") == Some(&json!([]))
        && raw.get("uncompiled_costs") == Some(&json!([]))
        && raw.get("complex_symbols") == Some(&json!([]))
        && limit_ok
        && raw.get("crew_threshold") == Some(&Value::Null)
        && raw.get("library_search_types") == Some(&json!([]))
        && raw.get("fixed_mana_outputs") == Some(&json!([]))
        && raw.get("color_set_mana_output") == Some(&Value::Null)
        && raw.get("dynamic_mana_output") == Some(&Value::Null)
        && raw.get("mana_spend_restriction") == Some(&Value::Null)
        && raw
            .get("source_counter_removal_cost")
            .is_none_or(Value::is_null)
        && conditions_ok;
    if !default_checks {
        return false;
    }
    allow_zero_mana
        || raw
            .get("mana")
            .and_then(|v| checked_mana_vector(v, true, "attachment mana").ok())
            .is_some_and(mana_is_nonzero)
}

fn verified_equipment_face<'a>(
    ctx: &LoweringContext<'a>,
    required_types: &[&str],
    required_subtypes: &[&str],
    label: &str,
) -> LoweringResult<&'a crate::lowering::input::FaceIR> {
    let face = ctx
        .face
        .ok_or_else(|| LoweringError::native(format!("{label} requires a verified source face")))?;
    let (_, types, subtypes) = parse_type_line(&face.type_line);
    if !required_types.iter().all(|t| types.iter().any(|x| x == t))
        || !required_subtypes
            .iter()
            .all(|st| subtypes.iter().any(|x| x == st))
    {
        return Err(LoweringError::native(format!(
            "{label} requires the printed {} {} face",
            required_types.join("/"),
            required_subtypes.join("/")
        )));
    }
    Ok(face)
}

fn equip_keyword_authorization<'a>(
    ctx: &LoweringContext<'a>,
    ability: &AbilityIR,
    line_index: u32,
    required_capability: &str,
) -> Vec<&'a AbilityIR> {
    ctx.program
        .abilities
        .iter()
        .filter(|sibling| {
            !std::ptr::eq(*sibling, ability)
                && sibling.trust_level == "trusted"
                && sibling.active_zone == "battlefield"
                && ctx.is_current_face(sibling)
                && sibling.source_line() == Some(line_index.saturating_add(1))
                && sibling.template_id() == Some("printed-keyword-list-v1")
                && sibling.has_capability(required_capability)
                && sibling.coverage.len() == 3
                && sibling.has_coverage("generated_oracle_ir")
                && sibling.has_coverage("activated_ability")
                && sibling.has_coverage("equip")
                && sibling.handlers.is_empty()
                && sibling.effects.is_empty()
                && sibling.target_schema.is_none()
                && sibling.cost_schema.is_none()
        })
        .collect()
}

pub(super) fn restricted_equip_requirement(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    line_index: u32,
    mana: ManaCost,
) -> LoweringResult<AttachmentActivation> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "restricted Equip requires schema-v6 and a verified source face",
        ));
    }
    verified_equipment_face(ctx, &["artifact"], &["equipment"], "Restricted Equip")?;
    let authorization =
        equip_keyword_authorization(ctx, ability, line_index, RESTRICTED_EQUIP_CAPABILITY);
    let raw_mana_matches = raw
        .get("mana")
        .and_then(|v| checked_mana_vector(v, true, "restricted Equip mana").ok())
        == Some(mana);
    // Any mismatch between the pinned catalog and verified upstream declaration
    // (e.g. Blackblade Reforged ab2) must fail closed as an upstream blocker.
    if authorization.len() != 1
        || raw.get("builtin_semantic_key").and_then(Value::as_str) != Some("builtin:equip")
        || verified_restricted_equip_target_schema(raw).is_none()
        || !raw_mana_matches
        || !common_attachment_catalog_ok(raw, true, false, true)
        || ability.cost_schema.is_some()
        || ability.target_schema.is_some()
        || !ability.effects.is_empty()
    {
        return Err(LoweringError::upstream(
            "Restricted Equip activation differs from its verified upstream declaration",
        ));
    }
    Ok(AttachmentActivation::Equip)
}

fn equip_planeswalker_requirement(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    line_index: u32,
    mana: ManaCost,
) -> LoweringResult<AttachmentActivation> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "Equip planeswalker requires schema-v6 and a verified source face",
        ));
    }
    verified_equipment_face(ctx, &["artifact"], &["equipment"], "Equip planeswalker")?;
    let authorization =
        equip_keyword_authorization(ctx, ability, line_index, PLANESWALKER_EQUIP_CAPABILITY);
    let raw_mana_matches = raw
        .get("mana")
        .and_then(|v| checked_mana_vector(v, true, "equip planeswalker mana").ok())
        == Some(mana);
    if authorization.len() != 1
        || raw.get("builtin_semantic_key").and_then(Value::as_str)
            != Some("builtin:equip-planeswalker")
        || raw.get("target_schema") != Some(&equip_planeswalker_target_schema())
        || !raw_mana_matches
        || !common_attachment_catalog_ok(raw, true, false, false)
        || ability.cost_schema.is_some()
        || ability.target_schema.is_some()
        || !ability.effects.is_empty()
    {
        return Err(LoweringError::upstream(
            "Equip planeswalker activation differs from its verified upstream declaration",
        ));
    }
    Ok(AttachmentActivation::Equip)
}

pub(super) fn reconfigure_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
) -> LoweringResult<AttachmentActivation> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "Reconfigure activation requires schema-v6 and a verified source face",
        ));
    }
    verified_equipment_face(
        ctx,
        &["artifact", "creature"],
        &["equipment"],
        "Reconfigure activation",
    )?;
    if ability.event != "activate"
        || ability.active_zone != "battlefield"
        || ability.handlers.len() != 1
        || !ability.has_capability(RECONFIGURE_CAPABILITY)
        || !common_attachment_catalog_ok(raw, false, true, false)
    {
        return Err(LoweringError::native(
            "Reconfigure activation falls outside the closed fixed-mana Equipment pair",
        ));
    }
    let mana_json = mana_cost_to_json(mana);
    let expected_cost = expected_cost_schema(
        &mana_json,
        &meta.cost_text,
        false,
        false,
        false,
        false,
        0,
        None,
        None,
        None,
        None,
        None,
        None,
    );
    if ability.cost_schema.as_ref() != Some(&expected_cost) || raw.get("mana") != Some(&mana_json) {
        return Err(LoweringError::native(
            "Reconfigure activation cost differs from its pinned catalog declaration",
        ));
    }
    let reconfig_target = reconfigure_target_schema();
    if ability.target_schema.as_ref() == Some(&reconfig_target)
        && raw.get("target_schema") == Some(&reconfig_target)
        && raw.get("activation_conditions") == Some(&json!([]))
        && ability.effects == [attach_source_effect()]
    {
        return Ok(AttachmentActivation::ReconfigureAttach);
    }
    if ability.target_schema.is_none()
        && raw.get("target_schema") == Some(&Value::Null)
        && ability.effects == [unattach_source_effect()]
    {
        return Ok(AttachmentActivation::ReconfigureUnattach);
    }
    Err(LoweringError::native(
        "Reconfigure activation requires an exact attach or unattach payload",
    ))
}

/// Equipment token children are paid on the token, never on its creator.
pub(in crate::lowering) fn validate_token_equip_child(
    ctx: &LoweringContext<'_>,
    child: &AbilityIR,
    fragment: &Value,
) -> LoweringResult<()> {
    let invalid = || LoweringError::native("token Equip child disagrees with its grant");
    let [catalog] = child.handlers.as_slice() else {
        return Err(invalid());
    };
    let (raw, meta, mana, _, expected) =
        super::catalog::parse_catalog_context(ctx, child, catalog, "token Equip")?;
    let target = equip_target_schema();
    let cost = expected_cost_schema(
        &mana_cost_to_json(mana), &meta.cost_text, false, false, false, false, 0,
        None, None, None, None, None, None,
    );
    if child.event != "activate"
        || meta.ability_id != "ab1"
        || meta.line_index != 0
        || child.template_id() != Some("fixed-source-equipment-attach-trigger-v1")
        || !GRANTED_EQUIP_CAPABILITIES.iter().all(|cap| child.has_capability(cap))
        || !catalog_matches(catalog, Value::Object(expected))
        || !common_attachment_catalog_ok(raw, false, false, false)
        || raw.get("builtin_semantic_key") != Some(&json!("builtin:equip"))
        || raw.get("target_schema") != Some(&target)
        || child.target_schema.as_ref() != Some(&target)
        || child.cost_schema.as_ref() != Some(&cost)
        || child.effects != [attach_source_effect()]
        || meta.oracle_line != format!("Equip {}", meta.cost_text)
        || meta.cost_text != format!("{{{}}}", mana.generic)
        || mana.colored != [0; 6]
        || fragment != &json!({
            "kind": "granted_activated",
            "value": {
                "schema_version": 1, "semantic_key": child.key,
                "ability_id": child.ability_id, "mana": {"GENERIC": mana.generic},
                "cost_text": meta.cost_text, "effect_text": meta.effect_text,
                "fixed_mana_outputs": [], "mana_ability": false,
                "tap_source": false, "sorcery_speed": true
            }
        })
    {
        return Err(invalid());
    }
    Ok(())
}

pub(super) fn granted_equip_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
) -> LoweringResult<AttachmentActivation> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "Granted Equip activation requires schema-v6 and a verified source face",
        ));
    }
    let face = verified_equipment_face(ctx, &[], &[], "Granted Equip activation")?;
    let prefix = format!("ability:granted:{}:", face.face_id);
    let suffix = ability.ability_id.strip_prefix(&prefix).ok_or_else(|| {
        LoweringError::native("Granted Equip activation lacks a face-scoped granted identity")
    })?;
    let static_id = format!("static:{}:{suffix}", face.face_id);
    let grant_count = ctx
        .program
        .abilities
        .iter()
        .filter(|sibling| {
            !std::ptr::eq(*sibling, ability)
                && sibling.ability_id == static_id
                && sibling.active_zone == "battlefield"
                && ctx.is_current_face(sibling)
                && sibling.has_capability("continuous.ability.fixed_public_state_grant")
                && sibling.handlers.iter().any(|handler| {
                    handler_id(handler) == Some("continuous.characteristics.fixed-public-state.v2")
                        && handler
                            .get("source_condition")
                            .is_some_and(|cond| !cond.is_null())
                })
        })
        .count();
    let mana_json = mana_cost_to_json(mana);
    let expected_cost = expected_cost_schema(
        &mana_json,
        &meta.cost_text,
        false,
        false,
        false,
        false,
        0,
        None,
        None,
        None,
        None,
        None,
        None,
    );
    let equip_target = equip_target_schema();
    if suffix.is_empty()
        || grant_count != 1
        || ability.event != "activate"
        || ability.active_zone != "battlefield"
        || ability.handlers.len() != 1
        || !GRANTED_EQUIP_CAPABILITIES
            .iter()
            .all(|cap| ability.has_capability(cap))
        || !common_attachment_catalog_ok(raw, true, false, false)
        || raw.get("mana") != Some(&mana_json)
        || ability.cost_schema.as_ref() != Some(&expected_cost)
        || ability.target_schema.as_ref() != Some(&equip_target)
        || raw.get("target_schema") != Some(&equip_target)
        || ability.effects != [attach_source_effect()]
    {
        return Err(LoweringError::native(
            "Granted Equip activation lacks its verified static grant or exact attach payload",
        ));
    }
    Ok(AttachmentActivation::Equip)
}

pub(super) fn canonical_equip(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    catalog: &Value,
    expected: &Value,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    flags: ActivationFlags,
    mana: ManaCost,
) -> LoweringResult<bool> {
    let builtin_key = raw.get("builtin_semantic_key").and_then(Value::as_str);
    let is_equip_planeswalker =
        ctx.schema_version >= 6 && builtin_key == Some("builtin:equip-planeswalker");
    if builtin_key != Some("builtin:equip") && !is_equip_planeswalker {
        return Ok(false);
    }
    let face = ctx.face.ok_or_else(|| {
        LoweringError::native("Equipment activation requires the verified source face")
    })?;
    let catalog_ok = catalog_matches(
        catalog,
        expected.get("ability").cloned().unwrap_or(Value::Null),
    );
    if is_equip_planeswalker {
        equip_planeswalker_requirement(ctx, ability, raw, meta.line_index, mana)?;
        if catalog_ok
            && flags.sorcery_speed
            && !flags.tap_source
            && !flags.sacrifice_source
            && ability.cost_schema.is_none()
            && ability.target_schema.is_none()
            && ability.effects.is_empty()
        {
            return Ok(true);
        }
        return Err(LoweringError::upstream(
            "Equip planeswalker activation differs from its verified upstream declaration",
        ));
    }
    if ctx.schema_version >= 6 && verified_restricted_equip_target_schema(raw).is_some() {
        restricted_equip_requirement(ctx, ability, raw, meta.line_index, mana)?;
        if catalog_ok
            && flags.sorcery_speed
            && !flags.tap_source
            && !flags.sacrifice_source
            && ability.cost_schema.is_none()
            && ability.target_schema.is_none()
            && ability.effects.is_empty()
        {
            return Ok(true);
        }
        return Err(LoweringError::upstream(
            "Restricted Equip activation differs from its verified upstream declaration",
        ));
    }
    if face.face_id != "front" && ability.ability_id.starts_with("ability:catalog:") {
        let mut printed_faces = ctx.record.faces.iter().filter(|printed| {
            printed.face_id == face.face_id
        });
        let printed_line = printed_faces.next()
            .filter(|printed| printed.name == face.name && printed.type_line == face.type_line)
            .and_then(|printed| printed.oracle_text.lines().nth(meta.line_index as usize))
            .map(str::trim);
        let cost = &meta.cost_text;
        let ordinary_line = format!("Equip {cost}");
        let reminder_line = format!(
            "{ordinary_line} ({cost}: Attach to target creature you control. Equip only as a sorcery.)"
        );
        if printed_faces.next().is_some()
            || !cost.starts_with('{')
            || (meta.oracle_line != ordinary_line && meta.oracle_line != reminder_line)
            || printed_line != Some(meta.oracle_line.as_str())
            || meta.effect_text != "Attach this Equipment to target creature you control. Activate only as a sorcery."
        {
            return Err(LoweringError::native("face-local Equip catalog lacks its exact printed line and price"));
        }
        super::catalog::require_ordinary_cost_text(&meta.cost_text, mana, "face-local Equip")?;
    }
    let (_, types, subtypes) = parse_type_line(&face.type_line);
    let authorization =
        equip_keyword_authorization(ctx, ability, meta.line_index, EQUIP_CAPABILITY);
    Ok(types.iter().any(|t| t == "artifact")
        && subtypes.iter().any(|st| st == "equipment")
        && authorization.len() == 1
        && catalog_ok
        && raw.get("target_schema") == Some(&equip_target_schema())
        && flags.sorcery_speed
        && !flags.tap_source
        && !flags.sacrifice_source
        && (ctx.schema_version >= 4 || mana_is_nonzero(mana))
        && ability.cost_schema.is_none()
        && ability.target_schema.is_none()
        && ability.effects.is_empty())
}

pub(super) fn is_verified_equip_builtin_key(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    flags: ActivationFlags,
) -> bool {
    if ctx.schema_version < 6 || flags.mana_ability || !flags.sorcery_speed {
        return false;
    }
    if raw.get("builtin_semantic_key").and_then(Value::as_str) != Some("builtin:equip") {
        return false;
    }
    if verified_equipment_face(ctx, &["artifact"], &["equipment"], "Equip").is_err() {
        return false;
    }
    if !ability.has_capability(EQUIP_CAPABILITY)
        && !ability.has_capability("attachment.equip.fixed_nonmana")
    {
        return false;
    }
    let equip_target = equip_target_schema();
    let nonmana_equip_effect = json!({
        "op": "attach",
        "equipment": "$source.zone_object",
        "creature": "$target.0",
        "reason": "Equip",
    });
    ability.target_schema.as_ref() == Some(&equip_target)
        && raw.get("target_schema") == Some(&equip_target)
        && ability.effects == [nonmana_equip_effect]
}
