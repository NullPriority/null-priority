//! Lower exact Enchant restrictions (creature, land, Forest, player), Umbra armor,
//! and verified attachment triggers (Ardenn, Equipment self-entry, Living Weapon).
//!
//! Faithfully mirrors `scripts/native_pack/attachments.py`, `living_weapon.py`,
//! and `entry_extensions.lower_enchant_forest` directly into `crate::game::artifacts::*`.

use serde_json::{Map, Value, json};
use std::collections::BTreeSet;

use super::context::{
    LoweringContext, LoweringError, LoweringResult, allow_keys, exact_str, is_version_one,
    require_keys,
};
use super::input::{AbilityIR, parse_type_line};
use super::predicates::lower_object_predicate;
use super::tokens::lower_fixed_token;
use crate::game::artifacts::attachment::{AuraEnchant, PlayerEnchant};
use crate::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use crate::game::artifacts::{AbilityKind, CardType, Keyword, Operation, TargetRequirement};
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

fn is_empty_array(value: &Value) -> bool {
    value.as_array().is_some_and(Vec::is_empty)
}

fn is_single_str_array(value: &Value, expected: &str) -> bool {
    value
        .as_array()
        .is_some_and(|items| items.len() == 1 && items[0].as_str() == Some(expected))
}

fn lower_typed_enchant_forest(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AuraEnchant> {
    if ctx.schema_version < 6 || ctx.face.is_none() || !ctx.is_current_face(ability) {
        return Err(LoweringError::native(
            "Enchant Forest requires a verified V6 Aura source face",
        ));
    }
    if !is_aura_face(ctx)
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
            "Enchant Forest requires its exact printed Aura static declaration",
        ));
    }

    let handler = has_exact_keys(
        &ability.handlers[0],
        &["handler_id", "schema_version", "event", "fragment"],
        "Enchant Forest handler",
    )?;
    if handler["handler_id"].as_str() != Some(TYPED_ENCHANT_HANDLER)
        || !is_version_one(&handler["schema_version"])
        || handler["event"].as_str() != Some("continuous")
    {
        return Err(LoweringError::native(
            "Enchant Forest handler contains an unrepresented field",
        ));
    }
    let fragment = has_exact_keys(&handler["fragment"], &["kind", "value"], "Enchant Forest fragment")?;
    if fragment["kind"].as_str() != Some("enchant_typed") {
        return Err(LoweringError::native(
            "Enchant Forest handler contains an unrepresented field",
        ));
    }
    let spec = has_exact_keys(&fragment["value"], TYPED_ENCHANT_SPEC_KEYS, "typed Enchant spec")?;
    let types_all_land = is_single_str_array(&spec["types_all"], "land");
    let types_all_empty = is_empty_array(&spec["types_all"]);
    if spec["schema_version"].as_u64() != Some(2)
        || spec["subject"].as_str() != Some("permanent")
        || spec["controller_relation"].as_str() != Some("any")
        || spec["player_relation"].as_str() != Some("any")
        || !(types_all_land || types_all_empty)
        || !is_single_str_array(&spec["subtypes_any"], "forest")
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
            "typed Enchant descriptor is outside the closed Enchant Forest domain",
        ));
    }

    let expected_target = if types_all_land {
        json!({
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "controller": "any",
            "count": 1,
            "source_exclusion": true,
            "types_all": ["land"],
            "subtypes_any": ["forest"],
        })
    } else {
        json!({
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "controller": "any",
            "count": 1,
            "source_exclusion": true,
            "subtypes_any": ["forest"],
        })
    };
    if ability.target_schema.as_ref() != Some(&expected_target) {
        return Err(LoweringError::native(
            "Enchant Forest target schema disagrees with its typed Enchant declaration",
        ));
    }

    let predicate = lower_object_predicate(
        &json!({ "types_all": ["land"], "subtypes_any": ["forest"] }),
        &[Zone::Battlefield],
        ControllerRelation::Any,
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

fn lower_typed_player_enchant(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AuraEnchant> {
    if ctx.schema_version < 6 || !face_source_node(ctx, ability, "static") {
        return Err(LoweringError::native(
            "Enchant player requires a verified current typed Aura source",
        ));
    }
    if !is_aura_face(ctx)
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
            "Enchant player requires its exact printed restriction and target domain",
        ));
    }

    let expected_spec = json!({
        "schema_version": 2,
        "subject": "player",
        "controller_relation": "any",
        "player_relation": "any",
        "types_any": [],
        "types_all": [],
        "types_none": [],
        "subtypes_any": [],
        "subtypes_none": [],
        "supertypes_any": [],
        "colors_any": [],
        "colors_none": [],
        "commander": null,
        "characteristic_forms_any": [],
    });
    let expected_handler = json!({
        "handler_id": TYPED_ENCHANT_HANDLER,
        "schema_version": 1,
        "event": "continuous",
        "fragment": { "kind": "enchant_typed", "value": expected_spec },
    });
    let expected_target = json!({
        "zones": ["player"],
        "categories": ["player"],
        "player_relation": "any",
        "count": 1,
    });
    if ability.handlers[0] != expected_handler || ability.target_schema.as_ref() != Some(&expected_target) {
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
    Ok(aura)
}

/// Lower the sole supported Aura `Enchant` restriction (creature, land, Forest, or player).
pub fn lower_enchant(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AuraEnchant>> {
    let has_typed = ability
        .handlers
        .iter()
        .any(|h| h.get("handler_id").and_then(Value::as_str) == Some(TYPED_ENCHANT_HANDLER));
    if has_typed {
        let is_forest = ability
            .target_schema
            .as_ref()
            .and_then(Value::as_object)
            .and_then(|map| map.get("subtypes_any"))
            .is_some_and(|subtypes| is_single_str_array(subtypes, "forest"));
        let aura = if is_forest {
            lower_typed_enchant_forest(ctx, ability)?
        } else {
            lower_typed_player_enchant(ctx, ability)?
        };
        return Ok(Some(aura));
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
        || !is_aura_face(ctx)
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
    if !(subject == "creature" || (subject == "land" && ctx.schema_version >= 4)) {
        return Err(LoweringError::native(
            "Enchant restriction is outside the admitted creature or land domain",
        ));
    }
    let relation = exact_str(&value["controller_relation"], "Enchant controller_relation")?;
    let controller = match relation {
        "any" => ControllerRelation::Any,
        "you" => ControllerRelation::ContextController,
        _ => {
            return Err(LoweringError::native(
                "Enchant restriction is outside the admitted creature or land domain",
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
) -> LoweringResult<(Vec<TargetRequirement>, Vec<Operation>)> {
    if ability.event != "permanent.enter.self"
        || ability.active_zone != "battlefield"
        || ability.target_schema.is_some()
        || ability.effects.len() != 1
        || !ability.has_capability("attachment.action.fixed_source")
        || !ability.has_capability("token.creation.fixed_definition")
        || !ability.has_capability("trigger.keyword.living_weapon")
    {
        return Err(LoweringError::native(
            "Living Weapon needs its checked entry, fixed source and created recipient",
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
        "Living Weapon effect",
    )?;
    if map["op"].as_str() != Some("create_token_then_attach_source")
        || !is_version_one(&map["schema_version"])
        || map["source"].as_str() != Some("$source.zone_object")
        || map["controller"].as_str() != Some("$controller")
        || !is_single_str_array(&map["token_mechanics"], "cr-111-tokens")
    {
        return Err(LoweringError::native(
            "Living Weapon needs its checked entry, fixed source and created recipient",
        ));
    }
    let token_val = &map["token"];
    let token_obj = token_val.as_object().ok_or_else(|| {
        LoweringError::native("Living Weapon requires exactly its actor's actual created Germ")
    })?;
    if !token_obj.get("quantity").is_some_and(is_version_one)
        || token_obj.get("controller").and_then(Value::as_str) != Some("$controller")
    {
        return Err(LoweringError::native(
            "Living Weapon requires exactly its actor's actual created Germ",
        ));
    }
    let token_ctx = match ctx.current_instruction_index {
        Some(_) => *ctx,
        None => ctx.for_instruction(0),
    };
    let token = lower_fixed_token(&token_ctx, token_val)?;
    Ok((
        Vec::new(),
        vec![Operation::CreateTokenThenAttachSource { token: token.id }],
    ))
}

/// Lower verified triggered attachment choices (Ardenn controlled attachment set,
/// Equipment self-entry attach / attach-and-grant / legendary-restricted attach,
/// and Living Weapon).
pub fn lower_attachment_trigger(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<(Vec<TargetRequirement>, Vec<Operation>)>> {
    let first_op = ability
        .effects
        .first()
        .and_then(|e| e.get("op"))
        .and_then(Value::as_str);
    let template = ability.template_id();

    // Living Weapon.
    if first_op == Some("create_token_then_attach_source") {
        return lower_living_weapon_trigger(ctx, ability, &ability.effects[0]).map(Some);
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

    let equip_creature_target = json!({
        "categories": ["permanent"],
        "controller": "you",
        "count": 1,
        "creature": true,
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
    } else {
        &equip_creature_target
    };
    let expected_attach_effect = json!({
        "op": "attach",
        "source": "$source.zone_object",
        "target": "$target.0",
        "attachment_kind": "equipment",
    });

    if !face_source_node(ctx, ability, "trigger")
        || !(3..=6).contains(&ctx.schema_version)
        || !is_equipment_face(ctx)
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
            "Equipment entry attachment is outside the exact targeted self-entry profile",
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

    let targets = vec![controlled_creature_target()];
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
