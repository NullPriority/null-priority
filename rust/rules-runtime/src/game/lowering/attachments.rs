//! Lower exact Enchant restrictions (creature, land, Forest, player), Umbra armor,
//! and verified attachment triggers (Ardenn, Equipment self-entry, Living Weapon,
//! For Mirrodin!, and Job Select).
//!
//! Faithfully mirrors `scripts/native_pack/attachments.py`, `living_weapon.py`,
//! and `entry_extensions.lower_enchant_forest` directly into `crate::game::artifacts::*`.

use serde_json::{Map, Value, json};
use std::collections::BTreeSet;

use super::context::{
    LoweringContext, LoweringError, LoweringResult, allow_keys, card_type_from_name, exact_str,
    is_version_one, require_keys,
};
use super::input::{AbilityIR, parse_type_line};
use super::predicates::lower_object_predicate;
use super::tokens::{lower_fixed_token, register_token};
use crate::game::artifacts::attachment::{AuraEnchant, PlayerEnchant};
use crate::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use crate::game::artifacts::{
    AbilityKind, CardType, Keyword, Operation, TargetRequirement, TokenDefinition,
};
use crate::game::layers::Modifier;
use crate::game::state::Zone;

const ENCHANT_HANDLER: &str = "ability.static.enchant.v1";
const ENCHANT_CAPABILITY: &str = "attachment.aura.simple_object";
const TYPED_ENCHANT_HANDLER: &str = "ability.static.enchant.typed.v2";
const TYPED_ENCHANT_CAPABILITY: &str = "attachment.aura.typed_restriction";
const ENCHANT_COVERAGE: &[&str] = &["generated_oracle_ir", "runtime_static_handler", "enchant"];

const UMBRA_HANDLER: &str = "ability.static.umbra_armor.v1";
const UMBRA_EVENT: &str = "characteristics.evaluate";
const UMBRA_CAPABILITIES: &[&str] = &["ability.umbra_armor.fragment", "permanent.destroy.umbra_armor"];
const UMBRA_COVERAGE: &[&str] = &[
    "generated_oracle_ir",
    "runtime_static_handler",
    "umbra_armor_source_fragment",
    "umbra armor",
];

const ATTACH_TEMPLATE: &str = "fixed-source-equipment-attach-trigger-v1";
const CONTROLLED_SET_TEMPLATE: &str = "fixed-typed-effect-step-trigger-v1";
const CONTROLLED_SET_OPERATION: &str = "choose_controlled_attachment_set";
const CONTROLLED_SET_CAPABILITIES: &[&str] = &[
    "attachment.action.controlled_set_to_target",
    "attachment.action.fixed_source",
    "attachment.aura.typed_restriction",
    "target.revalidate_resolution",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
];
const CONTROLLED_SET_COVERAGE: &[&str] = &[
    "generated_oracle_ir",
    "triggered_ability",
    "current_ability_fragment_required",
    "cr-603-handling-triggered-abilities",
    "fixed-typed-event-effect-trigger",
    "controlled-attachment-set",
];

const ATTACH_AND_GRANT_TEMPLATE: &str = "bound-effect-program-v1";
const ATTACH_CAPABILITIES: &[&str] = &[
    "attachment.action.fixed_source",
    "target.revalidate_resolution",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
];
const ATTACH_AND_GRANT_EXTRA_CAPABILITIES: &[&str] = &[
    "combat.damage.participation.strike_steps",
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "resolution.effect_program.bound_references",
    "resolution.effect_program.closed_components",
];
const ATTACH_AND_GRANT_COVERAGE: &[&str] = &[
    "generated_oracle_ir",
    "triggered_ability",
    "current_ability_fragment_required",
    "cr-603-handling-triggered-abilities",
    "trigger-event-normalized-zone-change",
    "closed-effect-program",
    "bound-effect-program",
    "cr-701-3-attach",
    "cr-611-continuous-effects",
    "cr-115-targets",
    "first-strike",
];

const LEGENDARY_ATTACH_TEMPLATE: &str = "fixed-source-equipment-restricted-attach-trigger-v1";
const LEGENDARY_ATTACH_EXTRA_CAPABILITIES: &[&str] = &["target.permanent.characteristic_predicate"];
const LEGENDARY_ATTACH_COVERAGE: &[&str] = &[
    "generated_oracle_ir",
    "triggered_ability",
    "current_ability_fragment_required",
    "cr-603-handling-triggered-abilities",
    "trigger-event-normalized-zone-change",
    "cr-701-3-attach",
];

const TYPED_ENCHANT_SPEC_KEYS: &[&str] = &[
    "schema_version",
    "subject",
    "controller_relation",
    "player_relation",
    "types_any",
    "types_all",
    "types_none",
    "subtypes_any",
    "subtypes_none",
    "supertypes_any",
    "colors_any",
    "colors_none",
    "commander",
    "characteristic_forms_any",
];

fn has_exact_set(actual: &[String], expected: &[&str]) -> bool {
    let actual_set: BTreeSet<&str> = actual.iter().map(String::as_str).collect();
    let expected_set: BTreeSet<&str> = expected.iter().copied().collect();
    actual_set == expected_set
}

fn has_exact_set_union(actual: &[String], a: &[&str], b: &[&str]) -> bool {
    let actual_set: BTreeSet<&str> = actual.iter().map(String::as_str).collect();
    let expected_set: BTreeSet<&str> = a.iter().chain(b.iter()).copied().collect();
    actual_set == expected_set
}

fn has_exact_keys<'a>(
    value: &'a Value,
    keys: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let map = require_keys(value, keys, label)?;
    allow_keys(value, keys, label)?;
    Ok(map)
}

fn face_source_node(ctx: &LoweringContext<'_>, ability: &AbilityIR, kind: &str) -> bool {
    let Some(face) = ctx.face else {
        return false;
    };
    if face.face_id != "front" || !ctx.is_current_face(ability) {
        return false;
    }
    let prefix = format!("{}:{kind}:front:n", ctx.record.oracle_id);
    let Some(number) = ability.key.strip_prefix(&prefix) else {
        return false;
    };
    !number.is_empty()
        && number.bytes().all(|b| b.is_ascii_digit())
        && !number.starts_with('0')
        && number.len() <= 10
        && number.parse::<u32>().is_ok()
        && ability.provenance.get("face_id").and_then(Value::as_str) == Some("front")
}

const BASIC_LAND_SUBTYPES: &[&str] = &["plains", "island", "swamp", "mountain", "forest"];

const ADMITTED_PERMANENT_ENCHANT_TYPES: &[CardType] = &[
    CardType::Creature,
    CardType::Land,
    CardType::Planeswalker,
    CardType::Battle,
    CardType::Artifact,
    CardType::Enchantment,
];

fn is_aura_face(ctx: &LoweringContext<'_>) -> bool {
    let Some(face) = ctx.face else {
        return false;
    };
    let (_, types, subtypes) = parse_type_line(&face.type_line);
    types.len() == 1
        && types[0] == "enchantment"
        && subtypes.iter().any(|s| s == "aura")
        && !subtypes
            .iter()
            .any(|s| s == "equipment" || s == "fortification")
}

fn is_bestow_face(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> bool {
    let Some(face) = ctx.face else {
        return false;
    };
    if ctx.schema_version < 6 {
        return false;
    }
    let (_, types, subtypes) = parse_type_line(&face.type_line);
    types.iter().any(|t| t == "enchantment")
        && types.iter().any(|t| t == "creature")
        && !subtypes
            .iter()
            .any(|s| s == "equipment" || s == "fortification")
        && (ability.has_capability("cast.alternative.bestow") || ability.has_coverage("bestow"))
}

fn is_equipment_face(ctx: &LoweringContext<'_>) -> bool {
    let Some(face) = ctx.face else {
        return false;
    };
    let (_, types, subtypes) = parse_type_line(&face.type_line);
    types.len() == 1
        && types[0] == "artifact"
        && subtypes.iter().any(|s| s == "equipment")
        && !subtypes.iter().any(|s| s == "aura" || s == "fortification")
}

fn is_reconfigure_face(ctx: &LoweringContext<'_>) -> bool {
    let Some(face) = ctx.face else {
        return false;
    };
    if ctx.schema_version < 6 {
        return false;
    }
    let (_, types, subtypes) = parse_type_line(&face.type_line);
    types.iter().any(|t| t == "artifact")
        && types.iter().any(|t| t == "creature")
        && subtypes.iter().any(|s| s == "equipment")
        && !subtypes.iter().any(|s| s == "aura" || s == "fortification")
}

fn is_fortification_face(ctx: &LoweringContext<'_>) -> bool {
    let Some(face) = ctx.face else {
        return false;
    };
    if ctx.schema_version < 6 {
        return false;
    }
    let (_, types, subtypes) = parse_type_line(&face.type_line);
    types.len() == 1
        && types[0] == "artifact"
        && subtypes.iter().any(|s| s == "fortification")
        && !subtypes.iter().any(|s| s == "aura" || s == "equipment")
}

fn is_attachable_equipment_face(ctx: &LoweringContext<'_>) -> bool {
    is_equipment_face(ctx) || is_reconfigure_face(ctx)
}

fn is_empty_array(value: &Value) -> bool {
    value.as_array().is_some_and(Vec::is_empty)
}

fn is_single_str_array(value: &Value, expected: &str) -> bool {
    value
        .as_array()
        .is_some_and(|items| items.len() == 1 && items[0].as_str() == Some(expected))
}

const EQUIP_TOKEN_TRIGGER_CAPABILITIES: &[&str] = &[
    "trigger.keyword.living_weapon",
    "trigger.keyword.for_mirrodin",
    "trigger.keyword.job_select",
];

fn lower_typed_enchant(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AuraEnchant> {
    if ctx.schema_version < 6 || ctx.face.is_none() || !ctx.is_current_face(ability) {
        return Err(LoweringError::native(
            "typed Enchant requires a verified V6 Aura source face",
        ));
    }
    if !(is_aura_face(ctx) || is_bestow_face(ctx, ability))
        || ability.template_id() != Some("printed-keyword-list-v1")
        || ability.event != "continuous"
        || ability.active_zone != "battlefield"
        || ability.requires_arbiter
        || ability.trust_level != "trusted"
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.cost_schema.is_some()
        || ability.destination.is_some()
        || !ability.effects.is_empty()
        || ability.handlers.len() != 1
        || !has_exact_set(&ability.coverage, ENCHANT_COVERAGE)
        || !has_exact_set(&ability.capability_dependencies, &[TYPED_ENCHANT_CAPABILITY])
    {
        return Err(LoweringError::native(
            "typed Enchant requires its exact printed Aura static declaration",
        ));
    }

    let handler = has_exact_keys(
        &ability.handlers[0],
        &["handler_id", "schema_version", "event", "fragment"],
        "typed Enchant handler",
    )?;
    if handler["handler_id"].as_str() != Some(TYPED_ENCHANT_HANDLER)
        || !is_version_one(&handler["schema_version"])
        || handler["event"].as_str() != Some("continuous")
    {
        return Err(LoweringError::native(
            "typed Enchant handler contains an unrepresented field",
        ));
    }
    let fragment = has_exact_keys(
        &handler["fragment"],
        &["kind", "value"],
        "typed Enchant fragment",
    )?;
    if fragment["kind"].as_str() != Some("enchant_typed") {
        return Err(LoweringError::native(
            "typed Enchant handler contains an unrepresented field",
        ));
    }
    let spec = has_exact_keys(&fragment["value"], TYPED_ENCHANT_SPEC_KEYS, "typed Enchant spec")?;
    if spec["schema_version"].as_u64() != Some(2) {
        return Err(LoweringError::native(
            "typed Enchant descriptor requires schema_version 2",
        ));
    }

    // Enchant player.
    if spec["subject"].as_str() == Some("player") {
        if !face_source_node(ctx, ability, "static") {
            return Err(LoweringError::native(
                "Enchant player requires a verified current typed Aura source",
            ));
        }
        let expected_target = json!({
            "zones": ["player"],
            "categories": ["player"],
            "player_relation": "any",
            "count": 1,
        });
        if spec["controller_relation"].as_str() != Some("any")
            || spec["player_relation"].as_str() != Some("any")
            || !is_empty_array(&spec["types_any"])
            || !is_empty_array(&spec["types_all"])
            || !is_empty_array(&spec["types_none"])
            || !is_empty_array(&spec["subtypes_any"])
            || !is_empty_array(&spec["subtypes_none"])
            || !is_empty_array(&spec["supertypes_any"])
            || !is_empty_array(&spec["colors_any"])
            || !is_empty_array(&spec["colors_none"])
            || !spec["commander"].is_null()
            || !is_empty_array(&spec["characteristic_forms_any"])
            || ability.target_schema.as_ref() != Some(&expected_target)
        {
            return Err(LoweringError::native(
                "Enchant player requires its exact printed restriction and target domain",
            ));
        }
        let aura = AuraEnchant {
            ability: ability.key.clone(),
            predicate: None,
            player: Some(PlayerEnchant::Any),
        };
        aura.validate_for_pack(&ctx.record.oracle_id, ctx.schema_version)
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(aura);
    }

    // Permanent typed Enchant covering all admitted permanent types, subtypes, and controllers.
    if spec["subject"].as_str() != Some("permanent") {
        return Err(LoweringError::native(
            "typed Enchant subject is outside permanent/player domain",
        ));
    }
    if spec["player_relation"].as_str() != Some("any")
        || !is_empty_array(&spec["types_any"])
        || !is_empty_array(&spec["types_none"])
        || !is_empty_array(&spec["subtypes_none"])
        || !is_empty_array(&spec["supertypes_any"])
        || !is_empty_array(&spec["colors_any"])
        || !is_empty_array(&spec["colors_none"])
        || !spec["commander"].is_null()
        || !is_empty_array(&spec["characteristic_forms_any"])
    {
        return Err(LoweringError::native(
            "typed Enchant descriptor is outside the closed AuraEnchant::validate domain",
        ));
    }
    let relation = exact_str(
        &spec["controller_relation"],
        "typed Enchant controller_relation",
    )?;
    let controller = match relation {
        "any" => ControllerRelation::Any,
        "you" => ControllerRelation::ContextController,
        "opponent" => ControllerRelation::Opponent,
        other => {
            return Err(LoweringError::native(format!(
                "typed Enchant controller_relation {other:?} is outside AuraEnchant::validate domain"
            )));
        }
    };
    let types_all = spec["types_all"]
        .as_array()
        .ok_or_else(|| LoweringError::native("typed Enchant types_all must be an array"))?;
    let subtypes_any = spec["subtypes_any"]
        .as_array()
        .ok_or_else(|| LoweringError::native("typed Enchant subtypes_any must be an array"))?;

    let base_type = match types_all.as_slice() {
        [] => None,
        [single] => {
            let name = exact_str(single, "typed Enchant types_all[0]")?;
            let card_type = card_type_from_name(name).ok_or_else(|| {
                LoweringError::native(format!("unsupported typed Enchant card type {name:?}"))
            })?;
            if !ADMITTED_PERMANENT_ENCHANT_TYPES.contains(&card_type) {
                return Err(LoweringError::native(format!(
                    "typed Enchant card type {name:?} is not an admitted permanent type"
                )));
            }
            Some((name.to_ascii_lowercase(), card_type))
        }
        _ => {
            return Err(LoweringError::native(
                "typed Enchant supports at most one required permanent card type",
            ));
        }
    };

    let subtype = match subtypes_any.as_slice() {
        [] => None,
        [single] => {
            let raw = exact_str(single, "typed Enchant subtypes_any[0]")?;
            let normalized = raw.trim().to_ascii_lowercase();
            if normalized.is_empty() || normalized != raw {
                return Err(LoweringError::native(
                    "typed Enchant subtype must be canonical lowercase",
                ));
            }
            Some(normalized)
        }
        _ => {
            return Err(LoweringError::native(
                "typed Enchant supports at most one subtype",
            ));
        }
    };

    let effective_base_type = match (&base_type, &subtype) {
        (Some((_, kind)), _) => Some(*kind),
        (None, Some(st)) => {
            if BASIC_LAND_SUBTYPES.contains(&st.as_str()) {
                Some(CardType::Land)
            } else {
                None
            }
        }
        (None, None) => {
            return Err(LoweringError::native(
                "typed Enchant permanent descriptor requires a card type or subtype",
            ));
        }
    };
    if controller == ControllerRelation::Opponent && effective_base_type != Some(CardType::Creature)
    {
        return Err(LoweringError::native(
            "typed Enchant opponent controller relation is only admitted for creatures",
        ));
    }

    let mut expected_target = Map::new();
    expected_target.insert("zones".to_string(), json!(["battlefield"]));
    expected_target.insert("categories".to_string(), json!(["permanent"]));
    expected_target.insert("controller".to_string(), json!(relation));
    expected_target.insert("count".to_string(), json!(1));
    expected_target.insert("source_exclusion".to_string(), json!(true));
    if let Some((type_name, _)) = &base_type {
        expected_target.insert("types_all".to_string(), json!([type_name]));
    }
    if let Some(st) = &subtype {
        expected_target.insert("subtypes_any".to_string(), json!([st]));
    }
    if ability.target_schema.as_ref() != Some(&Value::Object(expected_target)) {
        return Err(LoweringError::native(
            "typed Enchant target schema disagrees with its declaration",
        ));
    }

    let mut raw_pred = Map::new();
    match (&base_type, &subtype) {
        (Some((type_name, _)), Some(st)) => {
            raw_pred.insert("types_all".to_string(), json!([type_name]));
            raw_pred.insert("subtypes_any".to_string(), json!([st]));
        }
        (Some((type_name, _)), None) => {
            raw_pred.insert("types_all".to_string(), json!([type_name]));
        }
        (None, Some(st)) => {
            if BASIC_LAND_SUBTYPES.contains(&st.as_str()) {
                raw_pred.insert("types_all".to_string(), json!(["land"]));
            }
            raw_pred.insert("subtypes_any".to_string(), json!([st]));
        }
        (None, None) => unreachable!("checked above"),
    }

    let predicate = lower_object_predicate(
        &Value::Object(raw_pred),
        &[Zone::Battlefield],
        controller,
        true,
        ctx.schema_version,
        false,
        false,
    )?;
    let aura = AuraEnchant {
        ability: ability.key.clone(),
        predicate: Some(predicate),
        player: None,
    };
    aura.validate_for_pack(&ctx.record.oracle_id, ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(aura)
}

/// Lower the sole supported Aura `Enchant` restriction (creature, creature-you-control,
/// land, land-you-control, Forest, or player), failing closed with domain-specific errors
/// for artifact, planeswalker, battle, or non-Forest subtypes.
pub fn lower_enchant(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AuraEnchant>> {
    let has_typed = ability
        .handlers
        .iter()
        .any(|h| h.get("handler_id").and_then(Value::as_str) == Some(TYPED_ENCHANT_HANDLER));
    if has_typed {
        return Ok(Some(lower_typed_enchant(ctx, ability)?));
    }

    let authored_enchant = ability
        .handlers
        .iter()
        .any(|h| h.get("handler_id").and_then(Value::as_str) == Some(ENCHANT_HANDLER));
    if !authored_enchant && !ability.has_capability(ENCHANT_CAPABILITY) {
        return Ok(None);
    }

    if !face_source_node(ctx, ability, "static")
        || !(3..=6).contains(&ctx.schema_version)
        || !(is_aura_face(ctx) || is_bestow_face(ctx, ability))
        || ability.template_id() != Some("printed-keyword-list-v1")
        || ability.event != "continuous"
        || ability.active_zone != "battlefield"
        || ability.requires_arbiter
        || ability.trust_level != "trusted"
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.cost_schema.is_some()
        || ability.destination.is_some()
        || !ability.effects.is_empty()
        || ability.handlers.len() != 1
        || !has_exact_set(&ability.coverage, ENCHANT_COVERAGE)
        || !has_exact_set(&ability.capability_dependencies, &[ENCHANT_CAPABILITY])
    {
        return Err(LoweringError::native(
            "Aura requires one exact source-bound Enchant fragment",
        ));
    }

    let handler = has_exact_keys(
        &ability.handlers[0],
        &["handler_id", "schema_version", "event", "fragment"],
        "Enchant handler",
    )?;
    if handler["handler_id"].as_str() != Some(ENCHANT_HANDLER)
        || !is_version_one(&handler["schema_version"])
        || handler["event"].as_str() != Some("continuous")
    {
        return Err(LoweringError::native(
            "Enchant restriction is outside the admitted creature or land domain",
        ));
    }
    let fragment = has_exact_keys(&handler["fragment"], &["kind", "value"], "Enchant fragment")?;
    if fragment["kind"].as_str() != Some("enchant") {
        return Err(LoweringError::native(
            "Enchant restriction is outside the admitted creature or land domain",
        ));
    }
    let value = has_exact_keys(
        &fragment["value"],
        &["schema_version", "object_kind", "controller_relation"],
        "Enchant value",
    )?;
    if !is_version_one(&value["schema_version"]) {
        return Err(LoweringError::native(
            "Enchant restriction is outside the admitted creature or land domain",
        ));
    }
    let subject = exact_str(&value["object_kind"], "Enchant object_kind")?;
    let subject_type = card_type_from_name(subject).filter(|t| {
        ADMITTED_PERMANENT_ENCHANT_TYPES.contains(t)
            && (*t == CardType::Creature
                || (*t == CardType::Land && ctx.schema_version >= 4)
                || ctx.schema_version >= 6)
    });
    if subject_type.is_none() {
        return Err(LoweringError::native(
            "Enchant restriction is outside the admitted permanent domain",
        ));
    }
    let relation = exact_str(&value["controller_relation"], "Enchant controller_relation")?;
    let controller = match relation {
        "any" => ControllerRelation::Any,
        "you" => ControllerRelation::ContextController,
        "opponent" if subject_type == Some(CardType::Creature) && ctx.schema_version >= 6 => {
            ControllerRelation::Opponent
        }
        _ => {
            return Err(LoweringError::native(
                "Enchant restriction is outside the admitted controller domain",
            ));
        }
    };

    let expected_target = json!({
        "count": 1,
        "source_exclusion": true,
        "controller": relation,
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_all": [subject],
    });
    if ability.target_schema.as_ref() != Some(&expected_target) {
        return Err(LoweringError::native(
            "The Aura target does not match its compiled Enchant restriction",
        ));
    }

    let predicate = lower_object_predicate(
        &json!({ "types_all": [subject] }),
        &[Zone::Battlefield],
        controller,
        true,
        ctx.schema_version,
        false,
        false,
    )?;
    let aura = AuraEnchant {
        ability: ability.key.clone(),
        predicate: Some(predicate),
        player: None,
    };
    aura.validate_for_pack(&ctx.record.oracle_id, ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(aura))
}

/// Lower a V6 `Umbra armor` Aura static declaration into `AbilityKind::UmbraArmor`.
pub fn lower_umbra(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let has_umbra = ability
        .handlers
        .iter()
        .any(|h| h.get("handler_id").and_then(Value::as_str) == Some(UMBRA_HANDLER));
    if !has_umbra {
        return Ok(None);
    }
    if ctx.schema_version != 6 || !face_source_node(ctx, ability, "static") {
        return Err(LoweringError::native(
            "Umbra armor requires its verified V6 front Aura source",
        ));
    }
    if !is_aura_face(ctx)
        || ability.template_id() != Some("umbra-armor-source-fragment-v1")
        || ability.event != UMBRA_EVENT
        || ability.active_zone != "battlefield"
        || ability.requires_arbiter
        || ability.trust_level != "trusted"
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.destination.is_some()
        || !ability.effects.is_empty()
        || ability.handlers.len() != 1
        || !has_exact_set(&ability.capability_dependencies, UMBRA_CAPABILITIES)
        || !has_exact_set(&ability.coverage, UMBRA_COVERAGE)
    {
        return Err(LoweringError::native(
            "Umbra armor source omits a required identity, type, or compiled qualifier",
        ));
    }
    let expected_handler = json!({
        "handler_id": UMBRA_HANDLER,
        "schema_version": 1,
        "event": UMBRA_EVENT,
        "fragment": {
            "kind": "umbra_armor",
            "value": { "schema_version": 1 },
        },
    });
    if ability.handlers[0] != expected_handler {
        return Err(LoweringError::native(
            "Umbra armor handler contains an unrepresented field",
        ));
    }
    Ok(Some(AbilityKind::UmbraArmor))
}

fn controlled_creature_target() -> TargetRequirement {
    TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        },
    }
}

fn lower_living_weapon_trigger(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    effect: &Value,
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<(Vec<TargetRequirement>, Vec<Operation>)> {
    let has_attach_keyword = EQUIP_TOKEN_TRIGGER_CAPABILITIES
        .iter()
        .any(|cap| ability.has_capability(cap));
    if ability.event != "permanent.enter.self"
        || ability.active_zone != "battlefield"
        || ability.target_schema.is_some()
        || ability.effects.len() != 1
        || !ability.has_capability("attachment.action.fixed_source")
        || !ability.has_capability("token.creation.fixed_definition")
        || !has_attach_keyword
    {
        return Err(LoweringError::native(
            "Living Weapon / For Mirrodin! / Job Select needs its checked entry, fixed source and created recipient",
        ));
    }
    let map = has_exact_keys(
        effect,
        &[
            "op",
            "schema_version",
            "source",
            "controller",
            "token",
            "token_mechanics",
        ],
        "Equipment token-entry effect",
    )?;
    if map["op"].as_str() != Some("create_token_then_attach_source")
        || !is_version_one(&map["schema_version"])
        || map["source"].as_str() != Some("$source.zone_object")
        || map["controller"].as_str() != Some("$controller")
        || !is_single_str_array(&map["token_mechanics"], "cr-111-tokens")
    {
        return Err(LoweringError::native(
            "Living Weapon / For Mirrodin! / Job Select needs its checked entry, fixed source and created recipient",
        ));
    }
    let token_val = &map["token"];
    let token_obj = token_val.as_object().ok_or_else(|| {
        LoweringError::native("Equipment token-entry trigger requires exactly its created token")
    })?;
    if !token_obj.get("quantity").is_some_and(is_version_one)
        || token_obj.get("controller").and_then(Value::as_str) != Some("$controller")
    {
        return Err(LoweringError::native(
            "Equipment token-entry trigger requires one controller-owned token",
        ));
    }
    let token_ctx = match ctx.current_instruction_index {
        Some(_) => *ctx,
        None => ctx.for_instruction(0),
    };
    let token = lower_fixed_token(&token_ctx, token_val)?;
    let token_id = register_token(derivatives, token);
    Ok((
        Vec::new(),
        vec![Operation::CreateTokenThenAttachSource { token: token_id }],
    ))
}

/// Lower verified triggered attachment choices (Ardenn controlled attachment set,
/// Equipment self-entry attach / attach-and-grant / legendary-restricted attach,
/// Living Weapon, For Mirrodin!, and Job Select).
///
/// Registers any derived token definitions into `derivatives`.
pub fn lower_attachment_trigger_with_derivatives(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Option<(Vec<TargetRequirement>, Vec<Operation>)>> {
    let first_op = ability
        .effects
        .first()
        .and_then(|e| e.get("op"))
        .and_then(Value::as_str);
    let template = ability.template_id();

    // Living Weapon / For Mirrodin! / Job Select.
    if first_op == Some("create_token_then_attach_source") {
        return lower_living_weapon_trigger(ctx, ability, &ability.effects[0], derivatives)
            .map(Some);
    }

    // Targeted entry attachment (e.g. Kemba Cat-entry attach) lacks an Operation variant.
    if first_op == Some("attach")
        && ability.effects[0].get("targeted_equipment_version").is_some()
    {
        return Err(LoweringError::native(
            "targeted entry attachment requires Operation::AttachTargetToEntry",
        ));
    }

    // Ardenn `choose_controlled_attachment_set` beginning-of-combat trigger.
    if first_op == Some(CONTROLLED_SET_OPERATION) {
        let expected_condition = json!({
            "all": [
                { "field": "player", "op": "eq", "value": "$source.controller" },
                { "field": "step", "op": "eq", "value": "beginning_combat" },
            ]
        });
        let expected_target = json!({
            "zones": ["player", "battlefield"],
            "categories": ["player", "permanent"],
            "count": 1,
        });
        let expected_effect = json!({
            "op": CONTROLLED_SET_OPERATION,
            "schema_version": 1,
            "target": "$target.0",
        });
        if ctx.schema_version < 6
            || template != Some(CONTROLLED_SET_TEMPLATE)
            || !face_source_node(ctx, ability, "trigger")
            || ability.event != "step.begin"
            || ability.active_zone != "battlefield"
            || ability.event_condition.as_ref() != Some(&expected_condition)
            || ability.target_schema.as_ref() != Some(&expected_target)
            || ability.requires_arbiter
            || ability.trust_level != "trusted"
            || ability.trigger_limit.is_some()
            || ability.cost_schema.is_some()
            || ability.destination.is_some()
            || !ability.handlers.is_empty()
            || ability.effects.len() != 1
            || ability.effects[0] != expected_effect
            || !has_exact_set(&ability.capability_dependencies, CONTROLLED_SET_CAPABILITIES)
            || !has_exact_set(&ability.coverage, CONTROLLED_SET_COVERAGE)
        {
            return Err(LoweringError::native(
                "Controlled attachment set lacks its exact beginning-of-combat source and target",
            ));
        }
        return Ok(Some((
            vec![TargetRequirement::PermanentOrPlayer],
            vec![Operation::ControlledAttachmentSet { target: 0 }],
        )));
    }

    let attach_and_grant = ctx.schema_version >= 5
        && template == Some(ATTACH_AND_GRANT_TEMPLATE)
        && first_op == Some("attach");
    let restricted = ctx.schema_version == 6 && template == Some(LEGENDARY_ATTACH_TEMPLATE);
    if template != Some(ATTACH_TEMPLATE) && !(attach_and_grant || restricted) {
        return Ok(None);
    }

    let is_fortify = is_fortification_face(ctx);
    let attach_kind = if is_fortify {
        "fortification"
    } else {
        "equipment"
    };
    let equip_creature_target = json!({
        "categories": ["permanent"],
        "controller": "you",
        "count": 1,
        "creature": true,
        "zones": ["battlefield"],
    });
    let fortify_land_target = json!({
        "categories": ["permanent"],
        "controller": "you",
        "count": 1,
        "types_all": ["land"],
        "zones": ["battlefield"],
    });
    let legendary_target = json!({
        "categories": ["permanent"],
        "controller_relation": "you",
        "count": 1,
        "supertypes_any": ["legendary"],
        "types_any": ["creature"],
        "zones": ["battlefield"],
    });
    let expected_target = if restricted {
        &legendary_target
    } else if is_fortify {
        &fortify_land_target
    } else {
        &equip_creature_target
    };
    let expected_attach_effect = json!({
        "op": "attach",
        "source": "$source.zone_object",
        "target": "$target.0",
        "attachment_kind": attach_kind,
    });

    if !face_source_node(ctx, ability, "trigger")
        || !(3..=6).contains(&ctx.schema_version)
        || !(is_attachable_equipment_face(ctx) || is_fortify)
        || ability.event != "permanent.enter.self"
        || ability.active_zone != "battlefield"
        || ability.requires_arbiter
        || ability.trust_level != "trusted"
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.cost_schema.is_some()
        || ability.destination.is_some()
        || !ability.handlers.is_empty()
        || !ability.has_coverage("current_ability_fragment_required")
        || ability.target_schema.as_ref() != Some(expected_target)
    {
        return Err(LoweringError::native(
            "Equipment/Fortification entry attachment is outside the exact targeted self-entry profile",
        ));
    }

    if restricted {
        if !has_exact_set_union(
            &ability.capability_dependencies,
            ATTACH_CAPABILITIES,
            LEGENDARY_ATTACH_EXTRA_CAPABILITIES,
        ) || !has_exact_set(&ability.coverage, LEGENDARY_ATTACH_COVERAGE)
            || ability.effects.len() != 1
            || ability.effects[0] != expected_attach_effect
        {
            return Err(LoweringError::native(
                "Legendary entry attachment lacks its exact complete source",
            ));
        }
        let predicate = lower_object_predicate(
            &json!({
                "zones": ["battlefield"],
                "types_all": ["creature"],
                "supertypes_all": ["legendary"],
            }),
            &[Zone::Battlefield],
            ControllerRelation::ContextController,
            false,
            ctx.schema_version,
            false,
            false,
        )?;
        return Ok(Some((
            vec![TargetRequirement::Object { predicate }],
            vec![Operation::AttachSource { target: 0 }],
        )));
    }

    let targets = if is_fortify {
        vec![TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Land],
                ..ObjectPredicate::default()
            },
        }]
    } else {
        vec![controlled_creature_target()]
    };
    if !attach_and_grant {
        if !has_exact_set(&ability.capability_dependencies, ATTACH_CAPABILITIES)
            || ability.effects.len() != 1
            || ability.effects[0] != expected_attach_effect
        {
            return Err(LoweringError::native(
                "Equipment entry attachment is outside the exact targeted self-entry profile",
            ));
        }
        return Ok(Some((targets, vec![Operation::AttachSource { target: 0 }])));
    }

    let expected_grant_effect = json!({
        "op": "grant_keyword_until_end_of_turn",
        "card": "$target.0",
        "keyword": "First Strike",
    });
    if !has_exact_set_union(
        &ability.capability_dependencies,
        ATTACH_CAPABILITIES,
        ATTACH_AND_GRANT_EXTRA_CAPABILITIES,
    ) || !has_exact_set(&ability.coverage, ATTACH_AND_GRANT_COVERAGE)
        || ability.effects.len() != 2
        || ability.effects[0] != expected_attach_effect
        || ability.effects[1] != expected_grant_effect
    {
        return Err(LoweringError::native(
            "Equipment entry attachment must retain its complete ordered first strike grant",
        ));
    }

    Ok(Some((
        targets,
        vec![
            Operation::AttachSource { target: 0 },
            Operation::ModifyTarget {
                target: 0,
                modifier: Modifier {
                    power: 0,
                    toughness: 0,
                    keywords: vec![Keyword::FirstStrike],
                },
                condition: None,
            },
        ],
    )))
}

/// Backwards-compatible wrapper that discards derived tokens.
/// Prefer [`lower_attachment_trigger_with_derivatives`] when registering token definitions.
pub fn lower_attachment_trigger(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<(Vec<TargetRequirement>, Vec<Operation>)>> {
    let mut derivatives = Vec::new();
    lower_attachment_trigger_with_derivatives(ctx, ability, &mut derivatives)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{CardProgram, CardRecord, FaceIR};

    const ORACLE_ID: &str = "70000000-0000-4000-8000-000000000099";

    fn aura_record_program(ability: AbilityIR) -> (CardRecord, CardProgram) {
        let record = CardRecord {
            oracle_id: ORACLE_ID.to_string(),
            name: "Test Aura".to_string(),
            layout: "normal".to_string(),
            type_line: "Enchantment \u{2014} Aura".to_string(),
            mana_cost: Some("{1}{G}".to_string()),
            colors: vec!["G".to_string()],
            color_identity: vec!["G".to_string()],
            keywords: vec!["Enchant".to_string()],
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: "Enchantment \u{2014} Aura".to_string(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn typed_enchant_ability(
        subject: &str,
        controller_relation: &str,
        types_all: Vec<&str>,
        subtypes_any: Vec<&str>,
        target_schema: Value,
    ) -> AbilityIR {
        AbilityIR {
            key: format!("{ORACLE_ID}:static:front:n1"),
            ability_id: format!("{ORACLE_ID}:static:front:n1"),
            face_id: Some("front".to_string()),
            event: "continuous".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            target_schema: Some(target_schema),
            handlers: vec![json!({
                "handler_id": TYPED_ENCHANT_HANDLER,
                "schema_version": 1,
                "event": "continuous",
                "fragment": {
                    "kind": "enchant_typed",
                    "value": {
                        "schema_version": 2,
                        "subject": subject,
                        "controller_relation": controller_relation,
                        "player_relation": "any",
                        "types_any": [],
                        "types_all": types_all,
                        "types_none": [],
                        "subtypes_any": subtypes_any,
                        "subtypes_none": [],
                        "supertypes_any": [],
                        "colors_any": [],
                        "colors_none": [],
                        "commander": null,
                        "characteristic_forms_any": [],
                    }
                }
            })],
            capability_dependencies: vec![TYPED_ENCHANT_CAPABILITY.to_string()],
            coverage: ENCHANT_COVERAGE.iter().map(|s| s.to_string()).collect(),
            provenance: json!({
                "face_id": "front",
                "template_id": "printed-keyword-list-v1",
            }),
            ..Default::default()
        }
    }

    #[test]
    fn enchant_forest_you_and_widened_permanent_domains() {
        let forest_you = typed_enchant_ability(
            "permanent",
            "you",
            vec!["land"],
            vec!["forest"],
            json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "controller": "you",
                "count": 1,
                "source_exclusion": true,
                "types_all": ["land"],
                "subtypes_any": ["forest"],
            }),
        );
        let (record, program) = aura_record_program(forest_you);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let lowered = lower_enchant(&ctx, &program.abilities[0]).unwrap().unwrap();
        assert_eq!(
            lowered.predicate.unwrap().controller,
            ControllerRelation::ContextController
        );

        for (relation, types_all, subtypes_any, expected_type, expected_subtype) in [
            ("any", vec!["planeswalker"], vec![], Some(CardType::Planeswalker), None),
            ("any", vec!["battle"], vec![], Some(CardType::Battle), None),
            ("any", vec!["artifact"], vec![], Some(CardType::Artifact), None),
            ("any", vec!["enchantment"], vec![], Some(CardType::Enchantment), None),
            ("any", vec!["land"], vec!["swamp"], Some(CardType::Land), Some("swamp")),
            ("opponent", vec!["creature"], vec![], Some(CardType::Creature), None),
        ] {
            let mut target = serde_json::Map::new();
            target.insert("zones".into(), json!(["battlefield"]));
            target.insert("categories".into(), json!(["permanent"]));
            target.insert("controller".into(), json!(relation));
            target.insert("count".into(), json!(1));
            target.insert("source_exclusion".into(), json!(true));
            if !types_all.is_empty() {
                target.insert("types_all".into(), json!(types_all));
            }
            if !subtypes_any.is_empty() {
                target.insert("subtypes_any".into(), json!(subtypes_any));
            }
            let ab = typed_enchant_ability(
                "permanent",
                relation,
                types_all,
                subtypes_any,
                Value::Object(target),
            );
            let (record, program) = aura_record_program(ab);
            let base = LoweringContext::new(&record, &program, 6);
            let ctx = base.for_ability(&program.abilities[0]).unwrap();
            let lowered = lower_enchant(&ctx, &program.abilities[0]).unwrap().unwrap();
            let pred = lowered.predicate.unwrap();
            assert_eq!(pred.types_all, expected_type.into_iter().collect::<Vec<_>>());
            assert_eq!(
                pred.subtypes_any,
                expected_subtype
                    .map(|s| vec![s.to_string()])
                    .unwrap_or_default()
            );
        }

        // Opponent non-creature remains rejected.
        let opp_artifact = typed_enchant_ability(
            "permanent",
            "opponent",
            vec!["artifact"],
            vec![],
            json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "controller": "opponent",
                "count": 1,
                "source_exclusion": true,
                "types_all": ["artifact"],
            }),
        );
        let (record, program) = aura_record_program(opp_artifact);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        assert!(lower_enchant(&ctx, &program.abilities[0]).is_err());
    }

    #[test]
    fn equipment_token_triggers_register_derivatives() {
        for (cap, name, type_line, color, p, t) in [
            (
                "trigger.keyword.living_weapon",
                "Phyrexian Germ",
                "Token Artifact Creature \u{2014} Phyrexian Germ",
                "B",
                "0",
                "0",
            ),
            (
                "trigger.keyword.for_mirrodin",
                "Rebel",
                "Token Creature \u{2014} Rebel",
                "R",
                "2",
                "2",
            ),
            (
                "trigger.keyword.job_select",
                "Hero",
                "Token Creature \u{2014} Hero",
                "W",
                "1",
                "1",
            ),
        ] {
            let ability = AbilityIR {
                key: format!("{ORACLE_ID}:trigger:front:n1"),
                ability_id: format!("{ORACLE_ID}:trigger:front:n1"),
                face_id: Some("front".to_string()),
                event: "permanent.enter.self".to_string(),
                active_zone: "battlefield".to_string(),
                trust_level: "trusted".to_string(),
                effects: vec![json!({
                    "op": "create_token_then_attach_source",
                    "schema_version": 1,
                    "source": "$source.zone_object",
                    "controller": "$controller",
                    "token_mechanics": ["cr-111-tokens"],
                    "token": {
                        "op": "create_token",
                        "controller": "$controller",
                        "name": name,
                        "quantity": 1,
                        "characteristics": {
                            "type_line": type_line,
                            "colors": [color],
                            "power": p,
                            "toughness": t,
                            "literal_token_name_version": 1,
                        }
                    }
                })],
                capability_dependencies: vec![
                    "attachment.action.fixed_source".to_string(),
                    "token.creation.fixed_definition".to_string(),
                    cap.to_string(),
                ],
                coverage: vec!["generated_oracle_ir".to_string()],
                provenance: json!({ "face_id": "front" }),
                ..Default::default()
            };
            let record = CardRecord {
                oracle_id: ORACLE_ID.to_string(),
                name: "Test Equipment".to_string(),
                layout: "normal".to_string(),
                type_line: "Artifact \u{2014} Equipment".to_string(),
                mana_cost: Some("{2}".to_string()),
                commander_legal: true,
                ..Default::default()
            };
            let program = CardProgram {
                oracle_id: ORACLE_ID.to_string(),
                oracle_source_hash: "0".repeat(64),
                rulings_source_hash: "0".repeat(64),
                fingerprint: "0".repeat(64),
                trust_level: "trusted".to_string(),
                faces: vec![FaceIR {
                    face_id: "front".to_string(),
                    type_line: "Artifact \u{2014} Equipment".to_string(),
                    ..Default::default()
                }],
                abilities: vec![ability],
                ..Default::default()
            };
            let base = LoweringContext::new(&record, &program, 6);
            let ctx = base.for_ability(&program.abilities[0]).unwrap();
            let mut derivatives = Vec::new();
            let lowered =
                lower_attachment_trigger_with_derivatives(&ctx, &program.abilities[0], &mut derivatives)
                    .unwrap()
                    .unwrap();
            assert_eq!(derivatives.len(), 1);
            assert!(matches!(
                lowered.1.as_slice(),
                [Operation::CreateTokenThenAttachSource { token }] if *token == derivatives[0].id
            ));
        }
    }
}
