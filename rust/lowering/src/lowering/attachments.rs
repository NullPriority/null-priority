//! Lower exact Enchant restrictions (creature, land, Forest, player), Umbra armor,
//! and verified attachment triggers (Ardenn, Equipment self-entry, Living Weapon,
//! For Mirrodin!, and Job Select).
//!
//! Faithfully mirrors `scripts/native_pack/attachments.py`, `living_weapon.py`,
//! and `entry_extensions.lower_enchant_forest` directly into `_np_rules_native::game::artifacts::*`.

pub(crate) mod operations;
pub(crate) mod source;
pub(crate) mod source_source_attachment;

use serde_json::{Map, Value, json};
use std::collections::BTreeSet;

use super::context::{
    LoweringContext, LoweringError, LoweringResult, allow_keys, card_type_from_name, exact_bool,
    exact_str, exact_u32, is_version_one, keyword_from_name, mana_color_from_symbol, require_keys,
};
use super::input::{AbilityIR, parse_type_line};
use super::predicates::{lower_object_predicate, lower_object_predicate_ext, lower_power_bound};
use super::tokens::{lower_fixed_token, register_token};
use _np_rules_native::game::artifacts::attachment::{AuraEnchant, PlayerEnchant};
use _np_rules_native::game::artifacts::object_predicate::{
    ControllerRelation, MAX_ANY_OF_BRANCHES, ManaValueFilter, ObjectPredicate,
};
use _np_rules_native::game::artifacts::{
    AbilityKind, CardType, Keyword, ManaColor, Operation, TargetRequirement, TokenDefinition,
};
use _np_rules_native::game::layers::Modifier;
use _np_rules_native::game::state::Zone;

const ENCHANT_HANDLER: &str = "ability.static.enchant.v1";
const ENCHANT_CAPABILITY: &str = "attachment.aura.simple_object";
const TYPED_ENCHANT_HANDLER: &str = "ability.static.enchant.typed.v2";
const TYPED_ENCHANT_CAPABILITY: &str = "attachment.aura.typed_restriction";
const TYPED_ENCHANT_V4_CAPABILITIES: &[&str] = &[
    "attachment.aura.public_state_restriction",
    "attachment.aura.typed_restriction",
    "target.revalidate_resolution",
];
const MODIFIED_ENCHANT_CAPABILITIES: &[&str] = &[
    "attachment.aura.public_state_restriction",
    "attachment.aura.typed_restriction",
    "state_query.permanent.public_state_predicate",
    "target.revalidate_resolution",
];
const ENCHANT_COVERAGE: &[&str] = &["generated_oracle_ir", "runtime_static_handler", "enchant"];

const UMBRA_HANDLER: &str = "ability.static.umbra_armor.v1";
const UMBRA_EVENT: &str = "characteristics.evaluate";
const UMBRA_CAPABILITIES: &[&str] = &[
    "ability.umbra_armor.fragment",
    "permanent.destroy.umbra_armor",
];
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
const ATTACH_AND_GRANT_BASE_COVERAGE: &[&str] = &[
    "generated_oracle_ir",
    "triggered_ability",
    "current_ability_fragment_required",
    "cr-603-handling-triggered-abilities",
    "trigger-event-normalized-zone-change",
    "closed-effect-program",
    "bound-effect-program",
    "cr-701-3-attach",
    "cr-115-targets",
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

const TYPED_ENCHANT_V3_SPEC_KEYS: &[&str] = &[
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
    "keywords_none",
    "mana_value_max",
    "numeric_characteristic",
];

const TYPED_ENCHANT_V4_SPEC_KEYS: &[&str] = &[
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
    "public_state",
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

use super::context::has_exact_keys;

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

fn enchant_face_source_node(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> bool {
    if face_source_node(ctx, ability, "static") {
        return true;
    }
    if ctx.schema_version < 6 {
        return false;
    }
    let Some(face) = ctx.face else {
        return false;
    };
    let face_id = face.face_id.as_str();
    if face_id.is_empty()
        || face_id.trim() != face_id
        || face_id.contains(':')
        || face_id.chars().any(char::is_control)
        || !ctx.is_current_face(ability)
    {
        return false;
    }
    let prefix = format!("{}:static:{face_id}:n", ctx.record.oracle_id);
    let Some(number) = ability.key.strip_prefix(&prefix) else {
        return false;
    };
    !number.is_empty()
        && number.bytes().all(|b| b.is_ascii_digit())
        && !number.starts_with('0')
        && number.len() <= 10
        && number.parse::<u32>().is_ok()
        && ability.provenance.get("face_id").and_then(Value::as_str) == Some(face_id)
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

pub(super) fn is_aura_face(ctx: &LoweringContext<'_>) -> bool {
    let Some(face) = ctx.face else {
        return false;
    };
    let (_, types, subtypes) = parse_type_line(&face.type_line);
    let non_kindred_types: Vec<&str> = types
        .iter()
        .map(String::as_str)
        .filter(|t| ctx.schema_version < 6 || *t != "kindred")
        .collect();
    non_kindred_types.len() == 1
        && non_kindred_types[0] == "enchantment"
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

fn parse_enchant_types(value: &Value, label: &str) -> LoweringResult<(Vec<String>, Vec<CardType>)> {
    let items = value
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an array")))?;
    let mut names = Vec::with_capacity(items.len());
    let mut types = Vec::with_capacity(items.len());
    for item in items {
        let raw = exact_str(item, label)?;
        if raw.is_empty() || raw.trim() != raw || raw.to_ascii_lowercase() != raw {
            return Err(LoweringError::native(format!(
                "{label} entries must be canonical lowercase"
            )));
        }
        let card_type = card_type_from_name(raw).ok_or_else(|| {
            LoweringError::native(format!("unsupported typed Enchant card type {raw:?}"))
        })?;
        if !ADMITTED_PERMANENT_ENCHANT_TYPES.contains(&card_type) {
            return Err(LoweringError::native(format!(
                "typed Enchant card type {raw:?} is not an admitted permanent type"
            )));
        }
        if types.contains(&card_type) {
            return Err(LoweringError::native(format!(
                "{label} contains duplicate card type {raw:?}"
            )));
        }
        names.push(raw.to_string());
        types.push(card_type);
    }
    Ok((names, types))
}

fn parse_enchant_subtypes(value: &Value, label: &str) -> LoweringResult<Vec<String>> {
    let items = value
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an array")))?;
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        let raw = exact_str(item, label)?;
        let normalized = raw.trim().to_ascii_lowercase();
        if normalized.is_empty() || normalized != raw {
            return Err(LoweringError::native(format!(
                "{label} entries must be canonical lowercase"
            )));
        }
        if out.contains(&normalized) {
            return Err(LoweringError::native(format!(
                "{label} contains duplicate subtype {raw:?}"
            )));
        }
        out.push(normalized);
    }
    Ok(out)
}

fn parse_enchant_supertypes(value: &Value, label: &str) -> LoweringResult<Vec<String>> {
    let out = parse_enchant_subtypes(value, label)?;
    if out.len() > 1 {
        return Err(LoweringError::native(
            "typed Enchant supports at most one supertype",
        ));
    }
    Ok(out)
}

fn parse_enchant_colors(
    value: &Value,
    label: &str,
) -> LoweringResult<(Vec<String>, Vec<ManaColor>)> {
    let items = value
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an array")))?;
    let mut codes = Vec::with_capacity(items.len());
    let mut colors = Vec::with_capacity(items.len());
    for item in items {
        let raw = exact_str(item, label)?;
        if !matches!(raw, "W" | "U" | "B" | "R" | "G") {
            return Err(LoweringError::native(format!(
                "{label} contains unsupported color code {raw:?}"
            )));
        }
        let color = mana_color_from_symbol(raw).ok_or_else(|| {
            LoweringError::native(format!("{label} contains unsupported color code {raw:?}"))
        })?;
        if colors.contains(&color) {
            return Err(LoweringError::native(format!(
                "{label} contains duplicate color code {raw:?}"
            )));
        }
        codes.push(raw.to_string());
        colors.push(color);
    }
    Ok((codes, colors))
}

fn parse_enchant_characteristic_forms(value: &Value) -> LoweringResult<Vec<ObjectPredicate>> {
    let branches = value.as_array().ok_or_else(|| {
        LoweringError::native("typed Enchant characteristic_forms_any must be an array")
    })?;
    if branches.is_empty() {
        return Ok(Vec::new());
    }
    if branches.len() < 2 || branches.len() > MAX_ANY_OF_BRANCHES {
        return Err(LoweringError::native(
            "typed Enchant characteristic_forms_any requires 2..=8 branches",
        ));
    }
    let mut out = Vec::with_capacity(branches.len());
    for branch in branches {
        require_keys(
            branch,
            &["types_all", "subtypes_any", "supertypes_any"],
            "typed Enchant characteristic_forms_any branch",
        )?;
        let map = allow_keys(
            branch,
            &[
                "types_all",
                "subtypes_any",
                "supertypes_any",
                "subtypes_none",
            ],
            "typed Enchant characteristic_forms_any branch",
        )?;
        let (_, mut types_all) =
            parse_enchant_types(&map["types_all"], "characteristic_forms_any.types_all")?;
        let mut subtypes_any = parse_enchant_subtypes(
            &map["subtypes_any"],
            "characteristic_forms_any.subtypes_any",
        )?;
        let supertypes_all = parse_enchant_supertypes(
            &map["supertypes_any"],
            "characteristic_forms_any.supertypes_any",
        )?;
        let mut subtypes_none = match map.get("subtypes_none") {
            Some(v) => parse_enchant_subtypes(v, "characteristic_forms_any.subtypes_none")?,
            None => Vec::new(),
        };
        if types_all.is_empty()
            && subtypes_any.is_empty()
            && subtypes_none.is_empty()
            && supertypes_all.is_empty()
        {
            return Err(LoweringError::native(
                "typed Enchant characteristic_forms_any branch must constrain at least one characteristic",
            ));
        }
        if subtypes_any
            .iter()
            .any(|st| BASIC_LAND_SUBTYPES.contains(&st.as_str()))
            && !types_all.contains(&CardType::Land)
        {
            return Err(LoweringError::native(
                "typed Enchant basic land subtype branch requires CardType::Land",
            ));
        }
        types_all.sort();
        subtypes_any.sort();
        subtypes_none.sort();
        out.push(ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::Any,
            exclude_source: false,
            types_all,
            subtypes_any,
            subtypes_none,
            supertypes_all,
            ..ObjectPredicate::default()
        });
    }
    Ok(out)
}

fn parse_enchant_keywords(
    value: &Value,
    label: &str,
) -> LoweringResult<(Vec<String>, Vec<Keyword>)> {
    let items = value
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an array")))?;
    let mut names = Vec::with_capacity(items.len());
    let mut keywords = Vec::with_capacity(items.len());
    for item in items {
        let raw = exact_str(item, label)?;
        if raw.is_empty() || raw.trim() != raw || raw.to_ascii_lowercase() != raw {
            return Err(LoweringError::native(format!(
                "{label} entries must be canonical lowercase"
            )));
        }
        let kw = keyword_from_name(raw).ok_or_else(|| {
            LoweringError::native(format!("unsupported typed Enchant keyword {raw:?}"))
        })?;
        if keywords.contains(&kw) {
            return Err(LoweringError::native(format!(
                "{label} contains duplicate keyword {raw:?}"
            )));
        }
        names.push(raw.to_string());
        keywords.push(kw);
    }
    Ok((names, keywords))
}

fn lower_simple_enchant_subject(
    subject: &str,
    relation: &str,
    schema_version: u16,
) -> LoweringResult<(ControllerRelation, Value, Value)> {
    let v6_compound = match subject {
        "permanent" if schema_version >= 6 => {
            Some((false, json!({}), json!({ "permanent": true })))
        }
        "nonland permanent" if schema_version >= 6 => Some((
            false,
            json!({ "excluded_types": ["land"] }),
            json!({ "permanent": true, "land": false }),
        )),
        "artifact or creature" if schema_version >= 6 => Some((
            false,
            json!({ "types_any": ["artifact", "creature"] }),
            json!({ "types_any": ["artifact", "creature"] }),
        )),
        "red or green creature" if schema_version >= 6 => Some((
            true,
            json!({ "types_all": ["creature"], "colors_any": ["R", "G"] }),
            json!({ "types_all": ["creature"], "colors_any": ["R", "G"] }),
        )),
        "tapped creature" if schema_version >= 6 => Some((
            true,
            json!({ "types_all": ["creature"], "tapped": true }),
            json!({ "types_all": ["creature"], "tapped": true }),
        )),
        _ => None,
    };

    let (allow_opponent, raw_pred, extra_target) = if let Some(entry) = v6_compound {
        entry
    } else {
        let subject_type = card_type_from_name(subject).filter(|t| {
            ADMITTED_PERMANENT_ENCHANT_TYPES.contains(t)
                && (*t == CardType::Creature
                    || (*t == CardType::Land && schema_version >= 4)
                    || schema_version >= 6)
        });
        if subject_type.is_none() {
            return Err(LoweringError::native(
                "Enchant restriction is outside the admitted permanent domain",
            ));
        }
        (
            schema_version >= 6,
            json!({ "types_all": [subject] }),
            json!({ "types_all": [subject] }),
        )
    };

    let controller = match relation {
        "any" => ControllerRelation::Any,
        "you" => ControllerRelation::ContextController,
        "opponent" if allow_opponent => ControllerRelation::Opponent,
        _ => {
            return Err(LoweringError::native(
                "Enchant restriction is outside the admitted controller domain",
            ));
        }
    };

    let mut expected = Map::new();
    expected.insert("count".to_string(), json!(1));
    expected.insert("source_exclusion".to_string(), json!(true));
    expected.insert("controller".to_string(), json!(relation));
    expected.insert("zones".to_string(), json!(["battlefield"]));
    expected.insert("categories".to_string(), json!(["permanent"]));
    if let Value::Object(extra) = extra_target {
        expected.extend(extra);
    }
    Ok((controller, raw_pred, Value::Object(expected)))
}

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
    let spec_version = fragment["value"]
        .get("schema_version")
        .and_then(Value::as_u64);
    let spec = match spec_version {
        Some(2) => {
            if !has_exact_set(
                &ability.capability_dependencies,
                &[TYPED_ENCHANT_CAPABILITY],
            ) {
                return Err(LoweringError::native(
                    "typed Enchant requires its exact printed Aura static declaration",
                ));
            }
            has_exact_keys(
                &fragment["value"],
                TYPED_ENCHANT_SPEC_KEYS,
                "typed Enchant spec",
            )?
        }
        Some(3) => {
            if !has_exact_set(
                &ability.capability_dependencies,
                &[TYPED_ENCHANT_CAPABILITY],
            ) {
                return Err(LoweringError::native(
                    "typed Enchant requires its exact printed Aura static declaration",
                ));
            }
            require_keys(
                &fragment["value"],
                TYPED_ENCHANT_SPEC_KEYS,
                "typed Enchant spec",
            )?;
            allow_keys(
                &fragment["value"],
                TYPED_ENCHANT_V3_SPEC_KEYS,
                "typed Enchant spec",
            )?
        }
        Some(4) => {
            let caps = if fragment["value"]["public_state"]["kind"] == "modified_creature" {
                MODIFIED_ENCHANT_CAPABILITIES
            } else {
                TYPED_ENCHANT_V4_CAPABILITIES
            };
            if !has_exact_set(&ability.capability_dependencies, caps) {
                return Err(LoweringError::native(
                    "typed Enchant public_state requires its exact capability set",
                ));
            }
            has_exact_keys(
                &fragment["value"],
                TYPED_ENCHANT_V4_SPEC_KEYS,
                "typed Enchant spec",
            )?
        }
        _ => {
            return Err(LoweringError::native(
                "typed Enchant descriptor requires schema_version 2, 3, or 4",
            ));
        }
    };

    let mut supertypes_none_raw: Vec<String> = Vec::new();
    if spec_version == Some(4) {
        let public_state = has_exact_keys(
            &spec["public_state"],
            &["kind", "schema_version"],
            "typed Enchant public_state",
        )?;
        if !is_version_one(&public_state["schema_version"]) {
            return Err(LoweringError::native(
                "typed Enchant public_state requires schema_version 1",
            ));
        }
        match exact_str(&public_state["kind"], "typed Enchant public_state.kind")? {
            "modified_creature" => return lower_modified_creature_enchant(ctx, ability, spec),
            "creature_with_other_aura" => return lower_other_aura_enchant(ctx, ability, spec),
            "nonbasic_land" => {
                if spec["subject"].as_str() != Some("permanent")
                    || spec["controller_relation"].as_str() != Some("any")
                    || spec["player_relation"].as_str() != Some("any")
                    || !is_single_str_array(&spec["types_all"], "land")
                    || !is_empty_array(&spec["types_any"])
                    || !is_empty_array(&spec["types_none"])
                    || !is_empty_array(&spec["subtypes_any"])
                    || !is_empty_array(&spec["subtypes_none"])
                    || !is_empty_array(&spec["supertypes_any"])
                    || !is_empty_array(&spec["colors_any"])
                    || !is_empty_array(&spec["colors_none"])
                    || !spec["commander"].is_null()
                    || !is_empty_array(&spec["characteristic_forms_any"])
                {
                    return Err(LoweringError::native(
                        "typed Enchant nonbasic_land requires its exact unrestricted land domain",
                    ));
                }
                supertypes_none_raw.push("basic".to_string());
            }
            other => {
                return Err(LoweringError::native(format!(
                    "typed Enchant public_state kind {other:?} is not supported by AuraEnchant::validate"
                )));
            }
        }
    }

    let (keywords_none_raw, mut keywords_none_parsed) = match spec.get("keywords_none") {
        Some(v) => parse_enchant_keywords(v, "typed Enchant keywords_none")?,
        None => (Vec::new(), Vec::new()),
    };
    let (mana_value_max_raw, mana_value) = match spec.get("mana_value_max") {
        Some(v) if !v.is_null() => {
            let max = exact_u32(v, "typed Enchant mana_value_max")?;
            (Some(max), Some(ManaValueFilter::AtMost(max)))
        }
        _ => (None, None),
    };
    let (numeric_characteristic_raw, power) = match spec.get("numeric_characteristic") {
        Some(v) if !v.is_null() => {
            let bound = lower_power_bound(v)?;
            (Some(v), Some(bound))
        }
        _ => (None, None),
    };

    // Enchant player / Enchant opponent.
    if spec["subject"].as_str() == Some("player") {
        if !face_source_node(ctx, ability, "static") {
            return Err(LoweringError::native(
                "Enchant player requires a verified current typed Aura source",
            ));
        }
        let player_relation_str =
            exact_str(&spec["player_relation"], "typed Enchant player_relation")?;
        let player_enchant = match player_relation_str {
            "any" => PlayerEnchant::Any,
            "opponent" => PlayerEnchant::Opponent,
            _ => {
                return Err(LoweringError::native(
                    "Enchant player requires its exact printed restriction and target domain",
                ));
            }
        };
        let expected_target = json!({
            "zones": ["player"],
            "categories": ["player"],
            "player_relation": player_relation_str,
            "count": 1,
        });
        if spec["controller_relation"].as_str() != Some("any")
            || !is_empty_array(&spec["types_any"])
            || !is_empty_array(&spec["types_all"])
            || !is_empty_array(&spec["types_none"])
            || !is_empty_array(&spec["subtypes_any"])
            || !is_empty_array(&spec["subtypes_none"])
            || !is_empty_array(&spec["supertypes_any"])
            || !is_empty_array(&spec["colors_any"])
            || !is_empty_array(&spec["colors_none"])
            || !keywords_none_raw.is_empty()
            || mana_value_max_raw.is_some()
            || numeric_characteristic_raw.is_some()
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
            player: Some(player_enchant),
        };
        aura.validate_for_pack(&ctx.record.oracle_id, ctx.schema_version)
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(aura);
    }

    // Permanent typed Enchant covering admitted permanent filters and v6 characteristic_forms_any.
    if spec["subject"].as_str() != Some("permanent") {
        return Err(LoweringError::native(
            "typed Enchant subject is outside permanent/player domain",
        ));
    }
    if spec["player_relation"].as_str() != Some("any") {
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
    let (types_all_raw, types_all_parsed) =
        parse_enchant_types(&spec["types_all"], "typed Enchant types_all")?;
    if types_all_raw.len() > 2 {
        return Err(LoweringError::native(
            "typed Enchant supports at most two required permanent card types",
        ));
    }
    let (types_any_raw, mut types_any_parsed) =
        parse_enchant_types(&spec["types_any"], "typed Enchant types_any")?;
    let (types_none_raw, mut types_none_parsed) =
        parse_enchant_types(&spec["types_none"], "typed Enchant types_none")?;
    let subtypes_any_raw =
        parse_enchant_subtypes(&spec["subtypes_any"], "typed Enchant subtypes_any")?;
    if subtypes_any_raw.len() > 2 {
        return Err(LoweringError::native(
            "typed Enchant supports at most two subtypes",
        ));
    }
    let mut subtypes_none_raw =
        parse_enchant_subtypes(&spec["subtypes_none"], "typed Enchant subtypes_none")?;
    let supertypes_any_raw =
        parse_enchant_supertypes(&spec["supertypes_any"], "typed Enchant supertypes_any")?;
    let (colors_any_raw, mut colors_any_parsed) =
        parse_enchant_colors(&spec["colors_any"], "typed Enchant colors_any")?;
    let (colors_none_raw, mut colors_none_parsed) =
        parse_enchant_colors(&spec["colors_none"], "typed Enchant colors_none")?;
    let commander = if spec["commander"].is_null() {
        None
    } else {
        Some(exact_bool(&spec["commander"], "typed Enchant commander")?)
    };
    let any_of = parse_enchant_characteristic_forms(&spec["characteristic_forms_any"])?;

    let mut predicate_types_all = types_all_parsed;
    let has_basic_land_subtype = subtypes_any_raw
        .iter()
        .any(|st| BASIC_LAND_SUBTYPES.contains(&st.as_str()));
    if has_basic_land_subtype && predicate_types_all.is_empty() {
        if subtypes_any_raw
            .iter()
            .all(|st| BASIC_LAND_SUBTYPES.contains(&st.as_str()))
        {
            predicate_types_all.push(CardType::Land);
        } else {
            return Err(LoweringError::native(
                "typed Enchant mixing basic land subtypes with other subtypes requires explicit CardType::Land",
            ));
        }
    }

    if predicate_types_all.is_empty()
        && types_any_parsed.is_empty()
        && types_none_parsed.is_empty()
        && subtypes_any_raw.is_empty()
        && subtypes_none_raw.is_empty()
        && supertypes_any_raw.is_empty()
        && colors_any_parsed.is_empty()
        && colors_none_parsed.is_empty()
        && keywords_none_parsed.is_empty()
        && mana_value.is_none()
        && power.is_none()
        && commander.is_none()
        && any_of.is_empty()
    {
        return Err(LoweringError::native(
            "typed Enchant permanent descriptor requires a card type, subtype, or filter",
        ));
    }

    let mut expected_target = Map::new();
    expected_target.insert("zones".to_string(), json!(["battlefield"]));
    expected_target.insert("categories".to_string(), json!(["permanent"]));
    expected_target.insert("controller".to_string(), json!(relation));
    expected_target.insert("count".to_string(), json!(1));
    expected_target.insert("source_exclusion".to_string(), json!(true));
    if !types_all_raw.is_empty() {
        expected_target.insert("types_all".to_string(), json!(types_all_raw));
    }
    if !types_any_raw.is_empty() {
        expected_target.insert("types_any".to_string(), json!(types_any_raw));
    }
    if !types_none_raw.is_empty() {
        expected_target.insert("types_none".to_string(), json!(types_none_raw));
    }
    if !subtypes_any_raw.is_empty() {
        expected_target.insert("subtypes_any".to_string(), json!(subtypes_any_raw));
    }
    if !subtypes_none_raw.is_empty() {
        expected_target.insert("subtypes_none".to_string(), json!(subtypes_none_raw));
    }
    if !supertypes_any_raw.is_empty() {
        expected_target.insert("supertypes_any".to_string(), json!(supertypes_any_raw));
    }
    if !supertypes_none_raw.is_empty() {
        expected_target.insert("supertypes_none".to_string(), json!(supertypes_none_raw));
    }
    if !colors_any_raw.is_empty() {
        expected_target.insert("colors_any".to_string(), json!(colors_any_raw));
    }
    if !colors_none_raw.is_empty() {
        expected_target.insert("colors_none".to_string(), json!(colors_none_raw));
    }
    if !keywords_none_raw.is_empty() {
        expected_target.insert("keywords_none".to_string(), json!(keywords_none_raw));
    }
    if let Some(max) = mana_value_max_raw {
        expected_target.insert("mana_value_max".to_string(), json!(max));
    }
    if let Some(raw_nc) = numeric_characteristic_raw {
        expected_target.insert("numeric_characteristic".to_string(), raw_nc.clone());
    }
    if let Some(flag) = commander {
        expected_target.insert("commander".to_string(), json!(flag));
    }
    if !any_of.is_empty() {
        expected_target.insert(
            "characteristic_forms_any".to_string(),
            spec["characteristic_forms_any"].clone(),
        );
    }
    if ability.target_schema.as_ref() != Some(&Value::Object(expected_target)) {
        return Err(LoweringError::native(
            "typed Enchant target schema disagrees with its declaration",
        ));
    }

    types_any_parsed.sort();
    types_none_parsed.sort();
    subtypes_none_raw.sort();
    colors_any_parsed.sort();
    colors_none_parsed.sort();
    keywords_none_parsed.sort();

    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller,
        types_all: predicate_types_all,
        types_any: types_any_parsed,
        types_none: types_none_parsed,
        commander,
        subtypes_any: subtypes_any_raw,
        subtypes_none: subtypes_none_raw,
        supertypes_all: supertypes_any_raw,
        supertypes_none: supertypes_none_raw,
        colors_any: colors_any_parsed,
        colors_none: colors_none_parsed,
        keywords_none: keywords_none_parsed,
        mana_value,
        power,
        any_of,
        exclude_source: true,
        ..ObjectPredicate::default()
    };
    predicate
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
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
/// for unsupported permanent domains or controllers.
/// Modified is evaluated against the exact recipient's current controller,
/// attachments and counters through the same native predicate used at cast
/// announcement, resolution, and ongoing Aura attachment legality.
fn lower_modified_creature_enchant(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    spec: &Map<String, Value>,
) -> LoweringResult<AuraEnchant> {
    use _np_rules_native::game::artifacts::object_predicate::ObjectStatePredicate;
    ctx.require_version(6, "modified creature Enchant")?;
    let exact_domain = json!({
        "characteristic_forms_any": [], "colors_any": [], "colors_none": [],
        "commander": null, "controller_relation": "any", "player_relation": "any",
        "public_state": {"kind": "modified_creature", "schema_version": 1},
        "schema_version": 4, "subject": "permanent", "subtypes_any": [],
        "subtypes_none": [], "supertypes_any": [], "types_all": ["creature"],
        "types_any": [], "types_none": [],
    });
    let exact_target = json!({
        "categories": ["permanent"], "controller": "any", "count": 1, "source_exclusion": true,
        "state_predicate": {"attacking": null, "blocking": null, "counter_name": null,
            "enchanted": null, "entered_this_turn": false, "equipped": null,
            "minimum_counter_count": null, "modified": true, "monstrous": null, "tapped": null},
        "types_all": ["creature"], "zones": ["battlefield"],
    });
    if exact_domain.as_object() != Some(spec) || ability.target_schema.as_ref() != Some(&exact_target) {
        return Err(LoweringError::native("modified creature Enchant requires its exact recipient state"));
    }
    let aura = AuraEnchant {
        ability: ability.key.clone(),
        predicate: Some(ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            exclude_source: true,
            state_predicate: Some(ObjectStatePredicate { modified: Some(true), ..Default::default() }),
            ..Default::default()
        }),
        player: None,
    };
    aura.validate_for_pack(&ctx.record.oracle_id, ctx.schema_version)
        .map_err(|error| LoweringError::native(error.to_string()))?;
    Ok(aura)
}

fn lower_other_aura_enchant(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    spec: &Map<String, Value>,
) -> LoweringResult<AuraEnchant> {
    use _np_rules_native::game::artifacts::object_predicate::ObjectStatePredicate;

    ctx.require_version(6, "creature with another Aura Enchant")?;
    let exact_domain = json!({
        "characteristic_forms_any": [], "colors_any": [], "colors_none": [],
        "commander": null, "controller_relation": "any", "player_relation": "any",
        "public_state": {"kind": "creature_with_other_aura", "schema_version": 1},
        "schema_version": 4, "subject": "permanent", "subtypes_any": [],
        "subtypes_none": [], "supertypes_any": [], "types_all": ["creature"],
        "types_any": [], "types_none": [],
    });
    let exact_target = json!({
        "categories": ["permanent"], "controller": "any", "count": 1, "source_exclusion": true,
        "predicate": "other_aura_attached", "types_all": ["creature"], "zones": ["battlefield"],
    });
    if exact_domain.as_object() != Some(spec) || ability.target_schema.as_ref() != Some(&exact_target) {
        return Err(LoweringError::native("Enchant creature with another Aura requires its exact recipient state"));
    }
    let aura = AuraEnchant {
        ability: ability.key.clone(),
        predicate: Some(ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            exclude_source: true,
            state_predicate: Some(ObjectStatePredicate { other_aura: true, ..Default::default() }),
            ..Default::default()
        }),
        player: None,
    };
    aura.validate_for_pack(&ctx.record.oracle_id, ctx.schema_version)
        .map_err(|error| LoweringError::native(error.to_string()))?;
    Ok(aura)
}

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
    if !authored_enchant {
        return Ok(None);
    }

    if !enchant_face_source_node(ctx, ability)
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
    let relation = exact_str(&value["controller_relation"], "Enchant controller_relation")?;
    let (controller, raw_pred, expected_target) =
        lower_simple_enchant_subject(subject, relation, ctx.schema_version)?;
    if ability.target_schema.as_ref() != Some(&expected_target) {
        return Err(LoweringError::native(
            "The Aura target does not match its compiled Enchant restriction",
        ));
    }

    let predicate = lower_object_predicate(
        &raw_pred,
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
    let is_plain_equipment_etb_token = !has_attach_keyword
        && ctx.schema_version >= 6
        && is_attachable_equipment_face(ctx)
        && ability.has_capability("trigger.event.normalized_zone_change")
        && ability.has_capability("trigger.placement.apnap");
    if ability.event != "permanent.enter.self"
        || ability.active_zone != "battlefield"
        || ability.target_schema.is_some()
        || ability.effects.len() != 1
        || !ability.has_capability("attachment.action.fixed_source")
        || !ability.has_capability("token.creation.fixed_definition")
        || !(has_attach_keyword || is_plain_equipment_etb_token)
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
    {
        return Err(LoweringError::native(
            "Living Weapon / For Mirrodin! / Job Select needs its checked entry, fixed source and created recipient",
        ));
    }
    let extra_mechanics: Vec<&str> = if has_attach_keyword {
        if !is_single_str_array(&map["token_mechanics"], "cr-111-tokens") {
            return Err(LoweringError::native(
                "Living Weapon / For Mirrodin! / Job Select needs its checked entry, fixed source and created recipient",
            ));
        }
        Vec::new()
    } else {
        let mechanics = map["token_mechanics"].as_array().ok_or_else(|| {
            LoweringError::native(
                "Equipment token-entry trigger requires an array of token_mechanics",
            )
        })?;
        let mut names = Vec::with_capacity(mechanics.len());
        let mut has_cr_111 = false;
        for entry in mechanics {
            let name = exact_str(entry, "Equipment token_mechanics entry")?;
            if name == "cr-111-tokens" {
                has_cr_111 = true;
            } else {
                names.push(name);
            }
        }
        if !has_cr_111 {
            return Err(LoweringError::native(
                "Equipment token-entry trigger requires cr-111-tokens in token_mechanics",
            ));
        }
        names
    };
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
    for mechanic in extra_mechanics {
        let covered = token.keywords.iter().any(|kw| {
            let label = kw.label();
            label.eq_ignore_ascii_case(mechanic)
                || label.to_ascii_lowercase().replace(' ', "-") == mechanic
        });
        if !covered {
            return Err(LoweringError::native(format!(
                "Equipment token-entry trigger token_mechanics entry {mechanic:?} is not represented on the lowered token"
            )));
        }
    }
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

    if first_op == Some("offer_optional_effect")
        && ability.event == "permanent.enter.self"
        && ability.effects[0].get("effects").and_then(Value::as_array).is_some_and(|body|
            body.iter().any(|child| child.get("targeted_equipment_version").is_some()))
    {
        use _np_rules_native::game::artifacts::recipient::OptionalControlled;
        use _np_rules_native::game::artifacts::RecipientRef;
        let expected = json!({"op":"offer_optional_effect","player":"$controller", "effects":[{
            "op":"attach","attachment_kind":"equipment","targeted_equipment_version":1,
            "source":"$target_group.target_0","target":"$target_group.target_1"
        }]});
        let schema = json!({"groups":[
            {"categories":["permanent"],"controller_relation":"you","count":1,"id":"target_0",
                "subtypes_any":["equipment"],"zones":["battlefield"]},
            {"categories":["permanent"],"controller_relation":"you","count":1,"id":"target_1",
                "types_any":["creature"],"zones":["battlefield"]}
        ]});
        if ctx.schema_version < 6 || ability.active_zone != "battlefield" || ability.effects != [expected]
            || ability.cost_schema.is_some() || ability.trigger_limit.is_some() || ability.event_condition.is_some()
            || ability.destination.is_some() || ability.requires_arbiter || ability.trust_level != "trusted"
            || !ability.handlers.is_empty() || !ability.modes.is_empty()
            || !["attachment.action.fixed_source","attachment.action.targeted_equipment","effect.choice.optional_fixed",
                "target.revalidate_resolution","trigger.event.normalized_zone_change","trigger.placement.apnap"]
                .iter().all(|cap| ability.has_capability(cap))
            || ability.target_schema.as_ref() != Some(&schema)
        {
            return Err(LoweringError::native("optional Equipment attachment needs both fixed controlled targets"));
        }
        return Ok(Some((vec![],vec![Operation::OptionalControlled { optional: OptionalControlled {
            actor: RecipientRef::Controller, body: vec![Operation::AttachTargetEquipment { to_source: false }],
        }}])));
    }

    // Living Weapon / For Mirrodin! / Job Select.
    if first_op == Some("create_token_then_attach_source") {
        return lower_living_weapon_trigger(ctx, ability, &ability.effects[0], derivatives)
            .map(Some);
    }

    if first_op == Some("attach")
        && ability.effects[0].get("targeted_equipment_version").is_some()
        && matches!(ability.event.as_str(), "step.begin" | "permanent.enter.self")
    {
        let self_entry = ability.event == "permanent.enter.self";
        let to_source = ability.effects[0].get("target").and_then(Value::as_str) == Some("$source.zone_object");
        let effect = json!({
            "op":"attach", "attachment_kind":"equipment", "targeted_equipment_version":1,
            "source":"$target_group.target_0",
            "target": if to_source { "$source.zone_object" } else { "$target_group.target_1" },
        });
        let mut equipment = json!({
            "categories": ["permanent"], "controller_relation": "you", "id": "target_0",
            "subtypes_any": ["equipment"], "zones": ["battlefield"]
        });
        equipment[if self_entry { "count" } else { "up_to" }] = json!(1);
        let mut groups = vec![equipment];
        if !to_source {
            groups.push(if self_entry {
                json!({
                    "categories": ["permanent"], "controller_relation": "you", "id": "target_1",
                    "types_any": ["creature"], "up_to": 1, "zones": ["battlefield"]
                })
            } else {
                json!({
                    "categories": ["permanent"], "controller_relation": "you", "id": "target_1",
                    "subtypes_any": ["rebel"], "count": 1, "zones": ["battlefield"]
                })
            });
        }
        let schema = json!({ "groups": groups });
        if ctx.schema_version < 6 || ability.active_zone != "battlefield"
            || (self_entry && to_source) || ability.effects != [effect]
            || ability.requires_arbiter || ability.trust_level != "trusted"
            || ability.trigger_limit.is_some() || ability.cost_schema.is_some()
            || ability.destination.is_some() || !ability.handlers.is_empty()
            || !ability.modes.is_empty()
            || !["attachment.action.fixed_source","attachment.action.targeted_equipment",
                "target.revalidate_resolution","trigger.placement.apnap"].iter().all(|cap| ability.has_capability(cap))
            || ability.target_schema.as_ref() != Some(&schema)
        {
            return Err(LoweringError::native("unsupported controlled Equipment trigger operands"));
        }
        return Ok(Some((vec![], vec![Operation::AttachTargetEquipment { to_source }])));
    }

    // Targeted entry attachment (e.g. Kemba, Kha Enduring; Sokka and Suki).
    if first_op == Some("attach")
        && ability.effects[0]
            .get("targeted_equipment_version")
            .is_some()
    {
        let expected_effect = json!({
            "op": "attach",
            "attachment_kind": "equipment",
            "source": "$target_group.target_0",
            "target": "$event.entry_object",
            "targeted_equipment_version": 1,
        });
        let expected_target_schema = json!({
            "groups": [
                {
                    "categories": ["permanent"],
                    "controller_relation": "you",
                    "id": "target_0",
                    "subtypes_any": ["equipment"],
                    "up_to": 1,
                    "zones": ["battlefield"],
                }
            ]
        });
        if ctx.schema_version < 6
            || ability.event != "permanent.enter"
            || ability.active_zone != "battlefield"
            || ability.target_schema.as_ref() != Some(&expected_target_schema)
            || ability.requires_arbiter
            || ability.trust_level != "trusted"
            || ability.trigger_limit.is_some()
            || ability.cost_schema.is_some()
            || ability.destination.is_some()
            || !ability.handlers.is_empty()
            || ability.effects.len() != 1
            || ability.effects[0] != expected_effect
        {
            return Err(LoweringError::native(
                "targeted entry attachment requires Operation::AttachTargetToEntry",
            ));
        }
        let op = Operation::AttachTargetToEntry { target: 0 };
        op.validate()
            .map_err(|e| LoweringError::native(format!("invalid AttachTargetToEntry: {e}")))?;
        return Ok(Some((
            vec![TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    subtypes_any: vec!["equipment".to_string()],
                    ..ObjectPredicate::default()
                },
            }],
            vec![op],
        )));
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
            || !has_exact_set(
                &ability.capability_dependencies,
                CONTROLLED_SET_CAPABILITIES,
            )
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

    let restricted_raw_predicate = if restricted {
        let Some(target) = ability.target_schema.as_ref() else {
            return Err(LoweringError::native(
                "Equipment/Fortification entry attachment is outside the exact targeted self-entry profile",
            ));
        };
        if target == &legendary_target {
            Some(json!({
                "zones": ["battlefield"],
                "types_all": ["creature"],
                "supertypes_all": ["legendary"],
            }))
        } else {
            let map = require_keys(
                target,
                &["categories", "controller_relation", "count", "zones"],
                "restricted Equipment entry target",
            )?;
            allow_keys(
                target,
                &[
                    "categories",
                    "controller_relation",
                    "count",
                    "zones",
                    "types_all",
                    "types_any",
                    "subtypes_any",
                    "subtypes_none",
                ],
                "restricted Equipment entry target",
            )?;
            if !is_single_str_array(&map["categories"], "permanent")
                || map["controller_relation"].as_str() != Some("you")
                || !is_version_one(&map["count"])
                || !is_single_str_array(&map["zones"], "battlefield")
            {
                return Err(LoweringError::native(
                    "Equipment/Fortification entry attachment is outside the exact targeted self-entry profile",
                ));
            }
            let obj = target.as_object().expect("checked by require_keys");
            let has_creature_all = obj
                .get("types_all")
                .is_some_and(|v| is_single_str_array(v, "creature"))
                && !obj.contains_key("types_any");
            let has_creature_any = obj
                .get("types_any")
                .is_some_and(|v| is_single_str_array(v, "creature"))
                && !obj.contains_key("types_all");
            if has_creature_all
                && obj.contains_key("subtypes_any")
                && !obj.contains_key("subtypes_none")
            {
                let subtypes = parse_enchant_subtypes(
                    &obj["subtypes_any"],
                    "restricted Equipment entry subtypes_any",
                )?;
                if subtypes.is_empty() {
                    return Err(LoweringError::native(
                        "Equipment/Fortification entry attachment is outside the exact targeted self-entry profile",
                    ));
                }
                Some(json!({
                    "zones": ["battlefield"],
                    "types_all": ["creature"],
                    "subtypes_any": subtypes,
                }))
            } else if has_creature_any
                && obj.contains_key("subtypes_none")
                && !obj.contains_key("subtypes_any")
            {
                let subtypes = parse_enchant_subtypes(
                    &obj["subtypes_none"],
                    "restricted Equipment entry subtypes_none",
                )?;
                if subtypes.is_empty() {
                    return Err(LoweringError::native(
                        "Equipment/Fortification entry attachment is outside the exact targeted self-entry profile",
                    ));
                }
                Some(json!({
                    "zones": ["battlefield"],
                    "types_any": ["creature"],
                    "excluded_subtypes": subtypes,
                }))
            } else {
                return Err(LoweringError::native(
                    "Equipment/Fortification entry attachment is outside the exact targeted self-entry profile",
                ));
            }
        }
    } else {
        None
    };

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
        || (!restricted && ability.target_schema.as_ref() != Some(expected_target))
    {
        return Err(LoweringError::native(
            "Equipment/Fortification entry attachment is outside the exact targeted self-entry profile",
        ));
    }

    if let Some(raw_predicate) = restricted_raw_predicate {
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
            &raw_predicate,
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

    if ability.effects.len() < 2 || ability.effects[0] != expected_attach_effect {
        return Err(LoweringError::native(
            "Equipment entry attachment must retain its complete ordered follow-up effects",
        ));
    }

    let expected_grant_effect = json!({
        "op": "grant_keyword_until_end_of_turn",
        "card": "$target.0",
        "keyword": "First Strike",
    });
    if ctx.schema_version == 5 {
        if !has_exact_set_union(
            &ability.capability_dependencies,
            ATTACH_CAPABILITIES,
            ATTACH_AND_GRANT_EXTRA_CAPABILITIES,
        ) || !has_exact_set(&ability.coverage, ATTACH_AND_GRANT_COVERAGE)
            || ability.effects.len() != 2
            || ability.effects[1] != expected_grant_effect
        {
            return Err(LoweringError::native(
                "Equipment entry attachment must retain its complete ordered first strike grant",
            ));
        }
        return Ok(Some((
            targets,
            vec![
                Operation::AttachSource { target: 0 },
                Operation::ModifyTarget {
                    target: 0,
                    modifier: Modifier {
                        granted_abilities: Vec::new(),
                        power: 0,
                        toughness: 0,
                        keywords: vec![Keyword::FirstStrike],
                        remove_keywords: Vec::new(),
                        protection: Vec::new(),
                    },
                    condition: None,
                },
            ],
        )));
    }

    let mut expected_caps: BTreeSet<&str> = ATTACH_CAPABILITIES.iter().copied().collect();
    expected_caps.insert("resolution.effect_program.bound_references");
    expected_caps.insert("resolution.effect_program.closed_components");
    let mut expected_cov: BTreeSet<&str> = ATTACH_AND_GRANT_BASE_COVERAGE.iter().copied().collect();
    let mut ops = vec![Operation::AttachSource { target: 0 }];

    for effect in &ability.effects[1..] {
        match effect.get("op").and_then(Value::as_str) {
            Some("untap") => {
                let map = has_exact_keys(effect, &["op", "card"], "Equipment entry untap")?;
                if map["card"].as_str() != Some("$target.0") {
                    return Err(LoweringError::native(
                        "Equipment entry untap must target $target.0",
                    ));
                }
                expected_caps.insert("permanent.untap.effect");
                expected_cov.insert("tap-and-untap");
                ops.push(Operation::UntapTarget { target: 0 });
            }
            Some("grant_keyword_until_end_of_turn") => {
                require_keys(
                    effect,
                    &["op", "card", "keyword"],
                    "Equipment entry keyword grant",
                )?;
                let map = allow_keys(
                    effect,
                    &["op", "card", "keyword", "target_condition"],
                    "Equipment entry keyword grant",
                )?;
                if map["card"].as_str() != Some("$target.0") {
                    return Err(LoweringError::native(
                        "Equipment entry keyword grant must target $target.0",
                    ));
                }
                let kw_raw = exact_str(&map["keyword"], "Equipment entry keyword grant")?;
                let (kw, kw_cap, kw_cov) = match keyword_from_name(kw_raw) {
                    Some(Keyword::FirstStrike) => (
                        Keyword::FirstStrike,
                        "combat.damage.participation.strike_steps",
                        "first-strike",
                    ),
                    Some(Keyword::DoubleStrike) => (
                        Keyword::DoubleStrike,
                        "combat.damage.participation.strike_steps",
                        "double-strike",
                    ),
                    Some(Keyword::Deathtouch) => {
                        expected_caps.insert("damage.result.deathtouch");
                        (
                            Keyword::Deathtouch,
                            "combat.damage.assignment.deathtouch",
                            "deathtouch",
                        )
                    }
                    Some(Keyword::Wither) => (Keyword::Wither, "damage.result.wither", "wither"),
                    Some(Keyword::Indestructible) => (
                        Keyword::Indestructible,
                        "permanent.indestructible.ordinary",
                        "indestructible",
                    ),
                    Some(Keyword::Hexproof) => (
                        Keyword::Hexproof,
                        "target.protection.hexproof_permanent",
                        "hexproof",
                    ),
                    Some(Keyword::Shroud) => (
                        Keyword::Shroud,
                        "target.protection.shroud_permanent",
                        "shroud",
                    ),
                    _ => {
                        return Err(LoweringError::native(format!(
                            "Equipment entry keyword grant {kw_raw:?} is outside the admitted domain"
                        )));
                    }
                };
                let condition = if let Some(raw_cond) = map.get("target_condition") {
                    let cond_map = has_exact_keys(
                        raw_cond,
                        &["has_any_counter", "queries_any"],
                        "Equipment entry target_condition",
                    )?;
                    if cond_map["has_any_counter"].as_bool() != Some(false) {
                        return Err(LoweringError::native(
                            "Equipment entry target_condition requires has_any_counter: false",
                        ));
                    }
                    let queries = cond_map["queries_any"].as_array().ok_or_else(|| {
                        LoweringError::native(
                            "Equipment entry target_condition queries_any must be an array",
                        )
                    })?;
                    if queries.len() != 1 {
                        return Err(LoweringError::native(
                            "Equipment entry target_condition requires exactly one query",
                        ));
                    }
                    let predicate = lower_object_predicate_ext(
                        &queries[0],
                        None,
                        None,
                        None,
                        ctx.schema_version,
                        ctx.schema_version >= 6,
                        ctx.schema_version >= 6,
                        false,
                    )?;
                    expected_caps.insert("continuous.resolution.temporary_target_interactions");
                    expected_cov.insert("temporary-target-interaction");
                    Some(predicate)
                } else {
                    None
                };
                expected_caps
                    .insert("continuous.resolution.fixed_characteristics_until_end_of_turn");
                expected_caps.insert(kw_cap);
                expected_cov.insert("cr-611-continuous-effects");
                expected_cov.insert(kw_cov);
                ops.push(Operation::ModifyTarget {
                    target: 0,
                    modifier: Modifier {
                        granted_abilities: Vec::new(),
                        power: 0,
                        toughness: 0,
                        keywords: vec![kw],
                        remove_keywords: Vec::new(),
                        protection: Vec::new(),
                    },
                    condition,
                });
            }
            _ => {
                return Err(LoweringError::native(
                    "Equipment entry attachment must retain its complete ordered follow-up effects",
                ));
            }
        }
    }

    let actual_caps: BTreeSet<&str> = ability
        .capability_dependencies
        .iter()
        .map(String::as_str)
        .collect();
    let actual_cov: BTreeSet<&str> = ability.coverage.iter().map(String::as_str).collect();
    if actual_caps != expected_caps || actual_cov != expected_cov {
        return Err(LoweringError::native(
            "Equipment entry attachment capabilities or coverage disagree with its ordered follow-up effects",
        ));
    }

    Ok(Some((targets, ops)))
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
    use crate::lowering::input::{CardProgram, CardRecord, FaceIR};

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
            (
                "any",
                vec!["planeswalker"],
                vec![],
                Some(CardType::Planeswalker),
                None,
            ),
            ("any", vec!["battle"], vec![], Some(CardType::Battle), None),
            (
                "any",
                vec!["artifact"],
                vec![],
                Some(CardType::Artifact),
                None,
            ),
            (
                "any",
                vec!["enchantment"],
                vec![],
                Some(CardType::Enchantment),
                None,
            ),
            (
                "any",
                vec!["land"],
                vec!["swamp"],
                Some(CardType::Land),
                Some("swamp"),
            ),
            (
                "opponent",
                vec!["creature"],
                vec![],
                Some(CardType::Creature),
                None,
            ),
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
            assert_eq!(
                pred.types_all,
                expected_type.into_iter().collect::<Vec<_>>()
            );
            assert_eq!(
                pred.subtypes_any,
                expected_subtype
                    .map(|s| vec![s.to_string()])
                    .unwrap_or_default()
            );
        }

        // Opponent non-creature single type is admitted on v6 (Relic Bind shape).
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
        let pred = lower_enchant(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
            .predicate
            .unwrap();
        assert_eq!(pred.controller, ControllerRelation::Opponent);
        assert_eq!(pred.types_all, vec![CardType::Artifact]);
    }

    fn simple_enchant_ability(
        object_kind: &str,
        controller_relation: &str,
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
                "handler_id": ENCHANT_HANDLER,
                "schema_version": 1,
                "event": "continuous",
                "fragment": {
                    "kind": "enchant",
                    "value": {
                        "schema_version": 1,
                        "object_kind": object_kind,
                        "controller_relation": controller_relation,
                    }
                }
            })],
            capability_dependencies: vec![ENCHANT_CAPABILITY.to_string()],
            coverage: ENCHANT_COVERAGE.iter().map(|s| s.to_string()).collect(),
            provenance: json!({
                "face_id": "front",
                "template_id": "printed-keyword-list-v1",
            }),
            ..Default::default()
        }
    }

    fn typed_enchant_ability_full(
        spec_overrides: Vec<(&str, Value)>,
        target_schema: Value,
    ) -> AbilityIR {
        let mut spec = Map::new();
        spec.insert("schema_version".into(), json!(2));
        spec.insert("subject".into(), json!("permanent"));
        spec.insert("controller_relation".into(), json!("any"));
        spec.insert("player_relation".into(), json!("any"));
        for k in [
            "types_any",
            "types_all",
            "types_none",
            "subtypes_any",
            "subtypes_none",
            "supertypes_any",
            "colors_any",
            "colors_none",
            "characteristic_forms_any",
        ] {
            spec.insert(k.into(), json!([]));
        }
        spec.insert("commander".into(), Value::Null);
        for (k, v) in spec_overrides {
            spec.insert(k.into(), v);
        }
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
                    "value": Value::Object(spec),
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
    fn simple_enchant_v6_compound_subjects_and_rejections() {
        let cases = [
            (
                "permanent",
                "any",
                json!({
                    "zones": ["battlefield"], "categories": ["permanent"],
                    "controller": "any", "count": 1, "source_exclusion": true,
                    "permanent": true,
                }),
            ),
            (
                "nonland permanent",
                "any",
                json!({
                    "zones": ["battlefield"], "categories": ["permanent"],
                    "controller": "any", "count": 1, "source_exclusion": true,
                    "permanent": true, "land": false,
                }),
            ),
            (
                "artifact or creature",
                "any",
                json!({
                    "zones": ["battlefield"], "categories": ["permanent"],
                    "controller": "any", "count": 1, "source_exclusion": true,
                    "types_any": ["artifact", "creature"],
                }),
            ),
            (
                "artifact or creature",
                "you",
                json!({
                    "zones": ["battlefield"], "categories": ["permanent"],
                    "controller": "you", "count": 1, "source_exclusion": true,
                    "types_any": ["artifact", "creature"],
                }),
            ),
            (
                "red or green creature",
                "any",
                json!({
                    "zones": ["battlefield"], "categories": ["permanent"],
                    "controller": "any", "count": 1, "source_exclusion": true,
                    "types_all": ["creature"], "colors_any": ["R", "G"],
                }),
            ),
            (
                "tapped creature",
                "any",
                json!({
                    "zones": ["battlefield"], "categories": ["permanent"],
                    "controller": "any", "count": 1, "source_exclusion": true,
                    "types_all": ["creature"], "tapped": true,
                }),
            ),
        ];

        for (kind, ctrl, target) in cases {
            let ab = simple_enchant_ability(kind, ctrl, target.clone());
            let (record, program) = aura_record_program(ab);

            // Rejected on schema v5.
            let base_v5 = LoweringContext::new(&record, &program, 5);
            let ctx_v5 = base_v5.for_ability(&program.abilities[0]).unwrap();
            assert!(lower_enchant(&ctx_v5, &program.abilities[0]).is_err());

            // Accepted on schema v6.
            let base = LoweringContext::new(&record, &program, 6);
            let ctx = base.for_ability(&program.abilities[0]).unwrap();
            let pred = lower_enchant(&ctx, &program.abilities[0])
                .unwrap()
                .unwrap()
                .predicate
                .unwrap();
            assert_eq!(pred.zones, vec![Zone::Battlefield]);
            assert!(pred.exclude_source);
            match kind {
                "permanent" => assert!(pred.types_all.is_empty() && pred.types_none.is_empty()),
                "nonland permanent" => assert_eq!(pred.types_none, vec![CardType::Land]),
                "artifact or creature" => {
                    assert!(pred.types_any.contains(&CardType::Artifact));
                    assert!(pred.types_any.contains(&CardType::Creature));
                    assert_eq!(pred.types_any.len(), 2);
                }
                "red or green creature" => {
                    assert_eq!(pred.types_all, vec![CardType::Creature]);
                    assert!(pred.colors_any.contains(&ManaColor::Red));
                    assert!(pred.colors_any.contains(&ManaColor::Green));
                    assert_eq!(pred.colors_any.len(), 2);
                }
                "tapped creature" => {
                    assert_eq!(pred.types_all, vec![CardType::Creature]);
                    assert_eq!(pred.tapped, Some(true));
                }
                _ => unreachable!(),
            }
        }

        // Rejected: opponent controller on non-creature, unknown object_kind.
        let opp_perm = simple_enchant_ability(
            "permanent",
            "opponent",
            json!({
                "zones": ["battlefield"], "categories": ["permanent"],
                "controller": "opponent", "count": 1, "source_exclusion": true,
                "permanent": true,
            }),
        );
        let (record, program) = aura_record_program(opp_perm);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        assert!(lower_enchant(&ctx, &program.abilities[0]).is_err());

        let unknown = simple_enchant_ability(
            "historic permanent",
            "any",
            json!({
                "zones": ["battlefield"], "categories": ["permanent"],
                "controller": "any", "count": 1, "source_exclusion": true,
                "permanent": true,
            }),
        );
        let (record, program) = aura_record_program(unknown);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        assert!(lower_enchant(&ctx, &program.abilities[0]).is_err());
    }

    #[test]
    fn non_enchant_ability_with_capability_is_ignored_and_kindred_aura_is_v6() {
        // Non-Enchant ability carrying ENCHANT_CAPABILITY returns Ok(None).
        let triggered = AbilityIR {
            key: format!("{ORACLE_ID}:trigger:front:n1"),
            ability_id: format!("{ORACLE_ID}:trigger:front:n1"),
            face_id: Some("front".to_string()),
            event: "permanent.enter.self".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![ENCHANT_CAPABILITY.to_string()],
            coverage: vec!["generated_oracle_ir".to_string()],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let (record, program) = aura_record_program(triggered);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        assert!(
            lower_enchant(&ctx, &program.abilities[0])
                .unwrap()
                .is_none()
        );

        // Kindred Enchantment — Lhurgoyf Aura passes is_aura_face on v6 only.
        let enchant_creature = simple_enchant_ability(
            "creature",
            "any",
            json!({
                "zones": ["battlefield"], "categories": ["permanent"],
                "controller": "any", "count": 1, "source_exclusion": true,
                "types_all": ["creature"],
            }),
        );
        let (mut record, mut program) = aura_record_program(enchant_creature);
        let kindred_type_line = "Kindred Enchantment \u{2014} Lhurgoyf Aura".to_string();
        record.type_line = kindred_type_line.clone();
        program.faces[0].type_line = kindred_type_line;

        let base_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v5 = base_v5.for_ability(&program.abilities[0]).unwrap();
        assert!(!is_aura_face(&ctx_v5));
        assert!(lower_enchant(&ctx_v5, &program.abilities[0]).is_err());

        let base_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v6 = base_v6.for_ability(&program.abilities[0]).unwrap();
        assert!(is_aura_face(&ctx_v6));
        assert!(
            lower_enchant(&ctx_v6, &program.abilities[0])
                .unwrap()
                .is_some()
        );
    }

    #[test]
    fn typed_enchant_v6_extended_filters_and_rejections() {
        // types_any.
        let ab = typed_enchant_ability_full(
            vec![("types_any", json!(["creature", "land"]))],
            json!({
                "zones": ["battlefield"], "categories": ["permanent"],
                "controller": "any", "count": 1, "source_exclusion": true,
                "types_any": ["creature", "land"],
            }),
        );
        let (record, program) = aura_record_program(ab);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let pred = lower_enchant(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
            .predicate
            .unwrap();
        assert!(pred.types_any.contains(&CardType::Creature));
        assert!(pred.types_any.contains(&CardType::Land));

        // supertypes_any ["legendary"] maps to supertypes_all with legendary: None.
        let ab = typed_enchant_ability_full(
            vec![
                ("types_all", json!(["creature"])),
                ("supertypes_any", json!(["legendary"])),
            ],
            json!({
                "zones": ["battlefield"], "categories": ["permanent"],
                "controller": "any", "count": 1, "source_exclusion": true,
                "types_all": ["creature"],
                "supertypes_any": ["legendary"],
            }),
        );
        let (record, program) = aura_record_program(ab);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let pred = lower_enchant(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
            .predicate
            .unwrap();
        assert_eq!(pred.supertypes_all, vec!["legendary".to_string()]);
        assert_eq!(pred.legendary, None);

        // colors_none + subtypes_none + commander.
        let ab = typed_enchant_ability_full(
            vec![
                ("types_all", json!(["creature"])),
                ("colors_none", json!(["B"])),
                ("subtypes_none", json!(["wall"])),
                ("commander", json!(false)),
            ],
            json!({
                "zones": ["battlefield"], "categories": ["permanent"],
                "controller": "any", "count": 1, "source_exclusion": true,
                "types_all": ["creature"],
                "colors_none": ["B"],
                "subtypes_none": ["wall"],
                "commander": false,
            }),
        );
        let (record, program) = aura_record_program(ab);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let pred = lower_enchant(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
            .predicate
            .unwrap();
        assert_eq!(pred.colors_none, vec![ManaColor::Black]);
        assert_eq!(pred.subtypes_none, vec!["wall".to_string()]);
        assert_eq!(pred.commander, Some(false));

        // characteristic_forms_any with subtypes_none branch (Puppet Crafting).
        let forms = json!([
            { "types_all": ["artifact"], "subtypes_any": [], "supertypes_any": [] },
            { "types_all": ["enchantment"], "subtypes_any": [], "subtypes_none": ["aura"], "supertypes_any": [] },
        ]);
        let ab = typed_enchant_ability_full(
            vec![("characteristic_forms_any", forms.clone())],
            json!({
                "zones": ["battlefield"], "categories": ["permanent"],
                "controller": "any", "count": 1, "source_exclusion": true,
                "characteristic_forms_any": forms,
            }),
        );
        let (record, program) = aura_record_program(ab);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let pred = lower_enchant(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
            .predicate
            .unwrap();
        assert_eq!(pred.any_of.len(), 2);
        assert!(
            pred.any_of
                .iter()
                .all(|b| !b.exclude_source && b.controller == ControllerRelation::Any)
        );
        assert_eq!(pred.any_of[1].subtypes_none, vec!["aura".to_string()]);

        // Rejected: characteristic_forms_any len == 1, supertypes_any len == 2,
        // and bare basic land subtype branch.
        // (Opponent with types_any is admitted in Wave 7 — see Seatower Imprisonment test below.)
        let one_form =
            json!([{ "types_all": ["creature"], "subtypes_any": [], "supertypes_any": [] }]);
        let ab = typed_enchant_ability_full(
            vec![("characteristic_forms_any", one_form.clone())],
            json!({
                "zones": ["battlefield"], "categories": ["permanent"],
                "controller": "any", "count": 1, "source_exclusion": true,
                "characteristic_forms_any": one_form,
            }),
        );
        let (record, program) = aura_record_program(ab);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        assert!(lower_enchant(&ctx, &program.abilities[0]).is_err());

        let ab = typed_enchant_ability_full(
            vec![
                ("types_all", json!(["land"])),
                ("supertypes_any", json!(["basic", "snow"])),
            ],
            json!({
                "zones": ["battlefield"], "categories": ["permanent"],
                "controller": "any", "count": 1, "source_exclusion": true,
                "types_all": ["land"],
                "supertypes_any": ["basic", "snow"],
            }),
        );
        let (record, program) = aura_record_program(ab);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        assert!(lower_enchant(&ctx, &program.abilities[0]).is_err());

        let bad_forms = json!([
            { "types_all": [], "subtypes_any": ["forest"], "supertypes_any": [] },
            { "types_all": ["creature"], "subtypes_any": [], "supertypes_any": [] },
        ]);
        let ab = typed_enchant_ability_full(
            vec![("characteristic_forms_any", bad_forms.clone())],
            json!({
                "zones": ["battlefield"], "categories": ["permanent"],
                "controller": "any", "count": 1, "source_exclusion": true,
                "characteristic_forms_any": bad_forms,
            }),
        );
        let (record, program) = aura_record_program(ab);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        assert!(lower_enchant(&ctx, &program.abilities[0]).is_err());
    }

    #[test]
    fn optional_entry_equipment_attachment_requires_both_targets_before_the_choice() {
        let mut ab = AbilityIR {
            event: "permanent.enter.self".into(), active_zone:"battlefield".into(), trust_level:"trusted".into(),
            capability_dependencies: ["attachment.action.fixed_source","attachment.action.targeted_equipment",
                "effect.choice.optional_fixed","target.revalidate_resolution","trigger.event.normalized_zone_change",
                "trigger.placement.apnap"].map(str::to_owned).to_vec(),
            effects: vec![json!({"op":"offer_optional_effect","player":"$controller","effects":[{
                "op":"attach","attachment_kind":"equipment","targeted_equipment_version":1,
                "source":"$target_group.target_0","target":"$target_group.target_1"
            }]})],
            target_schema: Some(json!({"groups":[
                {"categories":["permanent"],"controller_relation":"you","count":1,"id":"target_0",
                    "subtypes_any":["equipment"],"zones":["battlefield"]},
                {"categories":["permanent"],"controller_relation":"you","count":1,"id":"target_1",
                    "types_any":["creature"],"zones":["battlefield"]}
            ]})),
            ..Default::default()
        };
        let (record, program) = equipment_record_program(ab.clone());
        let ctx = LoweringContext::new(&record, &program, 6);
        let run = |ability: &crate::lowering::AbilityIR| lower_attachment_trigger_with_derivatives(&ctx, ability, &mut vec![]);
        let (flat, operations) = run(&ab).unwrap().unwrap();
        assert!(flat.is_empty());
        assert!(matches!(operations.as_slice(), [Operation::OptionalControlled { optional }]
            if optional.has_closed_body()
                && optional.body == [Operation::AttachTargetEquipment { to_source:false }]));
        assert_eq!(Operation::optional_entry_equipment_groups()[1].count,
            _np_rules_native::game::artifacts::action_targets::TargetCount::Fixed(1));
        ab.target_schema.as_mut().unwrap()["groups"][1]["count"] = json!(0);
        assert!(run(&ab).is_err());
    }

    #[test]
    fn grouped_equipment_trigger_preserves_optional_recipient_and_source() {
        for (to_source, self_entry) in [(true,false), (false,false), (false,true)] {
            let mut group = json!({"categories":["permanent"],"controller_relation":"you",
                "id":"target_0","subtypes_any":["equipment"],"zones":["battlefield"]});
            group[if self_entry { "count" } else { "up_to" }] = json!(1);
            let mut groups = vec![group];
            if !to_source {
                groups.push(if self_entry {
                    json!({"categories":["permanent"],"controller_relation":"you","id":"target_1",
                        "types_any":["creature"],"up_to":1,"zones":["battlefield"]})
                } else {
                    json!({"categories":["permanent"],"controller_relation":"you","id":"target_1",
                        "subtypes_any":["rebel"],"count":1,"zones":["battlefield"]})
                });
            }
            let mut ab = AbilityIR {
                event: if self_entry { "permanent.enter.self".into() } else { "step.begin".into() },
                active_zone:"battlefield".into(), trust_level:"trusted".into(),
                capability_dependencies:["attachment.action.fixed_source","attachment.action.targeted_equipment",
                    "target.revalidate_resolution","trigger.placement.apnap"].map(str::to_owned).to_vec(),
                // Beginning-combat operands captured from Sokka and Barret.
                event_condition: (!self_entry).then(|| json!({"all": [
                    {"field":"player","op":"eq","value":"$source.controller"},
                    {"field":"step","op":"eq","value":"beginning_combat"}
                ]})),
                effects:vec![json!({"op":"attach","source":"$target_group.target_0",
                    "attachment_kind":"equipment","targeted_equipment_version":1,
                    "target":if to_source {"$source.zone_object"} else {"$target_group.target_1"}})],
                target_schema:Some(json!({"groups":groups})), ..Default::default()
            };
            let (record, program) = equipment_record_program(ab.clone());
            let ctx = LoweringContext::new(&record, &program, 6);
            let run = |ab: &AbilityIR| lower_attachment_trigger_with_derivatives(&ctx,ab,&mut Vec::new());
            let (flat, ops) = run(&ab).unwrap().unwrap();
            assert!(flat.is_empty());
            assert_eq!(ops, [Operation::AttachTargetEquipment { to_source }]);
            let mut wrong_controller = ab.clone();
            wrong_controller.target_schema.as_mut().unwrap()["groups"][0]["controller_relation"] =
                json!("opponent");
            assert!(run(&wrong_controller).is_err());
            ab.target_schema.as_mut().unwrap()["globally_distinct"] = json!(false);
            assert!(run(&ab).is_err());
        }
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
            let lowered = lower_attachment_trigger_with_derivatives(
                &ctx,
                &program.abilities[0],
                &mut derivatives,
            )
            .unwrap()
            .unwrap();
            assert_eq!(derivatives.len(), 1);
            assert!(matches!(
                lowered.1.as_slice(),
                [Operation::CreateTokenThenAttachSource { token }] if *token == derivatives[0].id
            ));
        }
    }

    fn equipment_record_program(ability: AbilityIR) -> (CardRecord, CardProgram) {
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
        (record, program)
    }

    #[test]
    fn non_keyword_equipment_etb_token_attach_and_mechanics_check() {
        let make_ability = |mechanics: Value, keywords: Vec<&str>| AbilityIR {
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
                "token_mechanics": mechanics,
                "token": {
                    "op": "create_token",
                    "controller": "$controller",
                    "name": "Thopter Token",
                    "quantity": 1,
                    "characteristics": {
                        "type_line": "Token Artifact Creature \u{2014} Thopter",
                        "colors": [],
                        "power": "1",
                        "toughness": "1",
                        "keywords": keywords,
                        "literal_token_name_version": 1,
                    }
                }
            })],
            capability_dependencies: vec![
                "attachment.action.fixed_source".to_string(),
                "token.creation.fixed_definition".to_string(),
                "trigger.event.normalized_zone_change".to_string(),
                "trigger.placement.apnap".to_string(),
            ],
            coverage: vec!["generated_oracle_ir".to_string()],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };

        // Vanilla token (Foot Chopper shape).
        let (record, program) =
            equipment_record_program(make_ability(json!(["cr-111-tokens"]), vec![]));
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let mut derivatives = Vec::new();
        let lowered = lower_attachment_trigger_with_derivatives(
            &ctx,
            &program.abilities[0],
            &mut derivatives,
        )
        .unwrap()
        .unwrap();
        assert_eq!(derivatives.len(), 1);
        assert!(matches!(
            lowered.1.as_slice(),
            [Operation::CreateTokenThenAttachSource { token }] if *token == derivatives[0].id
        ));

        // Keyworded token (Barbed Spike shape).
        let (record, program) = equipment_record_program(make_ability(
            json!(["cr-111-tokens", "flying"]),
            vec!["Flying"],
        ));
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let mut derivatives = Vec::new();
        let lowered = lower_attachment_trigger_with_derivatives(
            &ctx,
            &program.abilities[0],
            &mut derivatives,
        )
        .unwrap()
        .unwrap();
        assert_eq!(derivatives[0].keywords, vec![Keyword::Flying]);
        assert!(matches!(
            lowered.1.as_slice(),
            [Operation::CreateTokenThenAttachSource { token }] if *token == derivatives[0].id
        ));

        // Rejected: token_mechanics entry not present on lowered token.
        let (record, program) = equipment_record_program(make_ability(
            json!(["cr-111-tokens", "menace"]),
            vec!["Flying"],
        ));
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let mut derivatives = Vec::new();
        assert!(
            lower_attachment_trigger_with_derivatives(
                &ctx,
                &program.abilities[0],
                &mut derivatives
            )
            .is_err()
        );
    }

    #[test]
    fn restricted_equipment_entry_attach_subtype_and_excluded_subtype() {
        let caps: Vec<String> = ATTACH_CAPABILITIES
            .iter()
            .chain(LEGENDARY_ATTACH_EXTRA_CAPABILITIES.iter())
            .map(|s| s.to_string())
            .collect();
        let cov: Vec<String> = LEGENDARY_ATTACH_COVERAGE
            .iter()
            .map(|s| s.to_string())
            .collect();
        let make_ability = |target_schema: Value| AbilityIR {
            key: format!("{ORACLE_ID}:trigger:front:n1"),
            ability_id: format!("{ORACLE_ID}:trigger:front:n1"),
            face_id: Some("front".to_string()),
            event: "permanent.enter.self".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            target_schema: Some(target_schema),
            effects: vec![json!({
                "op": "attach",
                "source": "$source.zone_object",
                "target": "$target.0",
                "attachment_kind": "equipment",
            })],
            capability_dependencies: caps.clone(),
            coverage: cov.clone(),
            provenance: json!({
                "face_id": "front",
                "template_id": LEGENDARY_ATTACH_TEMPLATE,
            }),
            ..Default::default()
        };

        // Shining Armor shape: Knight you control.
        let (record, program) = equipment_record_program(make_ability(json!({
            "categories": ["permanent"],
            "controller_relation": "you",
            "count": 1,
            "subtypes_any": ["knight"],
            "types_all": ["creature"],
            "zones": ["battlefield"],
        })));
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let (targets, ops) = lower_attachment_trigger(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap();
        assert_eq!(ops, vec![Operation::AttachSource { target: 0 }]);
        match &targets[0] {
            TargetRequirement::Object { predicate } => {
                assert_eq!(predicate.controller, ControllerRelation::ContextController);
                assert_eq!(predicate.types_all, vec![CardType::Creature]);
                assert_eq!(predicate.subtypes_any, vec!["knight".to_string()]);
            }
            other => panic!("expected Object target, got {other:?}"),
        }

        // Rosethorn Halberd shape: non-Human creature you control.
        let (record, program) = equipment_record_program(make_ability(json!({
            "categories": ["permanent"],
            "controller_relation": "you",
            "count": 1,
            "subtypes_none": ["human"],
            "types_any": ["creature"],
            "zones": ["battlefield"],
        })));
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let (targets, ops) = lower_attachment_trigger(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap();
        assert_eq!(ops, vec![Operation::AttachSource { target: 0 }]);
        match &targets[0] {
            TargetRequirement::Object { predicate } => {
                assert_eq!(predicate.controller, ControllerRelation::ContextController);
                assert_eq!(predicate.types_any, vec![CardType::Creature]);
                assert_eq!(predicate.subtypes_none, vec!["human".to_string()]);
            }
            other => panic!("expected Object target, got {other:?}"),
        }

        // Existing legendary creature shape remains accepted.
        let (record, program) = equipment_record_program(make_ability(json!({
            "categories": ["permanent"],
            "controller_relation": "you",
            "count": 1,
            "supertypes_any": ["legendary"],
            "types_any": ["creature"],
            "zones": ["battlefield"],
        })));
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let (targets, ops) = lower_attachment_trigger(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap();
        assert_eq!(ops, vec![Operation::AttachSource { target: 0 }]);
        match &targets[0] {
            TargetRequirement::Object { predicate } => {
                assert_eq!(predicate.controller, ControllerRelation::ContextController);
                assert_eq!(predicate.types_all, vec![CardType::Creature]);
                assert_eq!(predicate.legendary, Some(true));
                assert!(predicate.supertypes_all.is_empty());
            }
            other => panic!("expected Object target, got {other:?}"),
        }
    }

    #[test]
    fn player_opponent_two_type_two_subtype_keywords_none_and_relic_bind() {
        // PlayerEnchant::Opponent (Overencumbered shape).
        let opp_player = typed_enchant_ability_full(
            vec![
                ("subject", json!("player")),
                ("player_relation", json!("opponent")),
            ],
            json!({
                "zones": ["player"],
                "categories": ["player"],
                "player_relation": "opponent",
                "count": 1,
            }),
        );
        let (record, program) = aura_record_program(opp_player);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let aura = lower_enchant(&ctx, &program.abilities[0]).unwrap().unwrap();
        assert_eq!(aura.player, Some(PlayerEnchant::Opponent));
        assert!(aura.predicate.is_none());

        // Simple enchant opponent artifact (Relic Bind shape).
        let relic_bind = simple_enchant_ability(
            "artifact",
            "opponent",
            json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "controller": "opponent",
                "count": 1,
                "source_exclusion": true,
                "types_all": ["artifact"],
            }),
        );
        let (record, program) = aura_record_program(relic_bind);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let pred = lower_enchant(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
            .predicate
            .unwrap();
        assert_eq!(pred.controller, ControllerRelation::Opponent);
        assert_eq!(pred.types_all, vec![CardType::Artifact]);

        // Two types_all (Domineer shape).
        let domineer = typed_enchant_ability_full(
            vec![("types_all", json!(["artifact", "creature"]))],
            json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "controller": "any",
                "count": 1,
                "source_exclusion": true,
                "types_all": ["artifact", "creature"],
            }),
        );
        let (record, program) = aura_record_program(domineer);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let pred = lower_enchant(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
            .predicate
            .unwrap();
        assert_eq!(pred.types_all, vec![CardType::Artifact, CardType::Creature]);

        // Two basic land subtypes without explicit types_all (Corrupted Roots shape).
        let corrupted = typed_enchant_ability_full(
            vec![("subtypes_any", json!(["forest", "plains"]))],
            json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "controller": "any",
                "count": 1,
                "source_exclusion": true,
                "subtypes_any": ["forest", "plains"],
            }),
        );
        let (record, program) = aura_record_program(corrupted);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let pred = lower_enchant(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
            .predicate
            .unwrap();
        assert_eq!(pred.types_all, vec![CardType::Land]);
        assert_eq!(
            pred.subtypes_any,
            vec!["forest".to_string(), "plains".to_string()]
        );

        // schema_version 3 keywords_none (Roots / Trapped in the Tower shape).
        let roots = typed_enchant_ability_full(
            vec![
                ("schema_version", json!(3)),
                ("types_all", json!(["creature"])),
                ("keywords_none", json!(["flying"])),
                ("mana_value_max", Value::Null),
                ("numeric_characteristic", Value::Null),
            ],
            json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "controller": "any",
                "count": 1,
                "source_exclusion": true,
                "types_all": ["creature"],
                "keywords_none": ["flying"],
            }),
        );
        let (record, program) = aura_record_program(roots);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let pred = lower_enchant(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
            .predicate
            .unwrap();
        assert_eq!(pred.types_all, vec![CardType::Creature]);
        assert_eq!(pred.keywords_none, vec![Keyword::Flying]);

        // Admitted: schema_version 3 mana_value_max and numeric_characteristic (power).
        let threads = typed_enchant_ability_full(
            vec![
                ("schema_version", json!(3)),
                ("types_all", json!(["creature"])),
                ("keywords_none", json!([])),
                ("mana_value_max", json!(2)),
                ("numeric_characteristic", Value::Null),
            ],
            json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "controller": "any",
                "count": 1,
                "source_exclusion": true,
                "types_all": ["creature"],
                "mana_value_max": 2,
            }),
        );
        let (record, program) = aura_record_program(threads);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let aura = lower_enchant(&ctx, &program.abilities[0]).unwrap().unwrap();
        let pred = aura.predicate.unwrap();
        assert_eq!(pred.types_all, vec![CardType::Creature]);
        assert_eq!(pred.mana_value, Some(ManaValueFilter::AtMost(2)));

        let runners = typed_enchant_ability_full(
            vec![
                ("schema_version", json!(3)),
                ("types_all", json!(["creature"])),
                ("keywords_none", json!([])),
                ("mana_value_max", Value::Null),
                (
                    "numeric_characteristic",
                    json!({ "characteristic": "power", "comparison": "at_most", "value": 3 }),
                ),
            ],
            json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "controller": "any",
                "count": 1,
                "source_exclusion": true,
                "types_all": ["creature"],
                "numeric_characteristic": { "characteristic": "power", "comparison": "at_most", "value": 3 },
            }),
        );
        let (record, program) = aura_record_program(runners);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let aura = lower_enchant(&ctx, &program.abilities[0]).unwrap().unwrap();
        let pred = aura.predicate.unwrap();
        assert_eq!(pred.types_all, vec![CardType::Creature]);
        assert_eq!(
            pred.power,
            Some(_np_rules_native::game::artifacts::object_predicate::PowerBound::AtMost(3))
        );

        // Admitted: opponent controller relation with types_any (Seatower Imprisonment).
        let seatower = typed_enchant_ability_full(
            vec![
                ("controller_relation", json!("opponent")),
                ("types_any", json!(["creature", "planeswalker"])),
            ],
            json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "controller": "opponent",
                "count": 1,
                "source_exclusion": true,
                "types_any": ["creature", "planeswalker"],
            }),
        );
        let (record, program) = aura_record_program(seatower);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let aura = lower_enchant(&ctx, &program.abilities[0]).unwrap().unwrap();
        let pred = aura.predicate.unwrap();
        assert_eq!(pred.controller, ControllerRelation::Opponent);
        assert_eq!(
            pred.types_any,
            vec![CardType::Creature, CardType::Planeswalker]
        );

        // Rejected: mixed basic + nonbasic land subtype without explicit CardType::Land.
        let mixed = typed_enchant_ability_full(
            vec![("subtypes_any", json!(["forest", "locus"]))],
            json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "controller": "any",
                "count": 1,
                "source_exclusion": true,
                "subtypes_any": ["forest", "locus"],
            }),
        );
        let (record, program) = aura_record_program(mixed);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        assert!(lower_enchant(&ctx, &program.abilities[0]).is_err());
    }

    #[test]
    fn equipment_entry_attach_followup_keywords_and_untap() {
        let make = |effects: Vec<Value>, extra_caps: &[&str], extra_cov: &[&str]| {
            let mut caps: Vec<String> = ATTACH_CAPABILITIES
                .iter()
                .chain(
                    [
                        "resolution.effect_program.bound_references",
                        "resolution.effect_program.closed_components",
                    ]
                    .iter(),
                )
                .chain(extra_caps.iter())
                .map(|s| s.to_string())
                .collect();
            caps.sort();
            caps.dedup();
            let mut cov: Vec<String> = ATTACH_AND_GRANT_BASE_COVERAGE
                .iter()
                .chain(extra_cov.iter())
                .map(|s| s.to_string())
                .collect();
            cov.sort();
            cov.dedup();
            AbilityIR {
                key: format!("{ORACLE_ID}:trigger:front:n2"),
                ability_id: format!("{ORACLE_ID}:trigger:front:n2"),
                face_id: Some("front".to_string()),
                event: "permanent.enter.self".to_string(),
                active_zone: "battlefield".to_string(),
                trust_level: "trusted".to_string(),
                target_schema: Some(json!({
                    "categories": ["permanent"],
                    "controller": "you",
                    "count": 1,
                    "creature": true,
                    "zones": ["battlefield"],
                })),
                effects,
                capability_dependencies: caps,
                coverage: cov,
                provenance: json!({
                    "face_id": "front",
                    "template_id": ATTACH_AND_GRANT_TEMPLATE,
                }),
                ..Default::default()
            }
        };

        let attach = json!({
            "op": "attach",
            "source": "$source.zone_object",
            "target": "$target.0",
            "attachment_kind": "equipment",
        });

        // Super Suit / Galadhrim Bow: attach + untap.
        let (record, program) = equipment_record_program(make(
            vec![
                attach.clone(),
                json!({ "op": "untap", "card": "$target.0" }),
            ],
            &["permanent.untap.effect"],
            &["tap-and-untap"],
        ));
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let (_, ops) = lower_attachment_trigger(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap();
        assert_eq!(
            ops,
            vec![
                Operation::AttachSource { target: 0 },
                Operation::UntapTarget { target: 0 },
            ]
        );

        // Barbed Bloodletter: attach + Wither.
        let (record, program) = equipment_record_program(make(
            vec![
                attach.clone(),
                json!({
                    "op": "grant_keyword_until_end_of_turn",
                    "card": "$target.0",
                    "keyword": "Wither",
                }),
            ],
            &[
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "damage.result.wither",
            ],
            &["cr-611-continuous-effects", "wither"],
        ));
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let (_, ops) = lower_attachment_trigger(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap();
        assert_eq!(ops.len(), 2);
        assert!(matches!(
            &ops[1],
            Operation::ModifyTarget { target: 0, modifier, condition: None }
                if modifier.keywords == vec![Keyword::Wither]
        ));

        // Celestial Armor: attach + Hexproof + Indestructible.
        let (record, program) = equipment_record_program(make(
            vec![
                attach.clone(),
                json!({
                    "op": "grant_keyword_until_end_of_turn",
                    "card": "$target.0",
                    "keyword": "Hexproof",
                }),
                json!({
                    "op": "grant_keyword_until_end_of_turn",
                    "card": "$target.0",
                    "keyword": "Indestructible",
                }),
            ],
            &[
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "target.protection.hexproof_permanent",
                "permanent.indestructible.ordinary",
            ],
            &["cr-611-continuous-effects", "hexproof", "indestructible"],
        ));
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let (_, ops) = lower_attachment_trigger(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap();
        assert_eq!(ops.len(), 3);
        assert!(matches!(
            &ops[1],
            Operation::ModifyTarget { target: 0, modifier, condition: None }
                if modifier.keywords == vec![Keyword::Hexproof]
        ));
        assert!(matches!(
            &ops[2],
            Operation::ModifyTarget { target: 0, modifier, condition: None }
                if modifier.keywords == vec![Keyword::Indestructible]
        ));

        // Rejected: mismatched capability (missing damage.result.wither).
        let (record, program) = equipment_record_program(make(
            vec![
                attach.clone(),
                json!({
                    "op": "grant_keyword_until_end_of_turn",
                    "card": "$target.0",
                    "keyword": "Wither",
                }),
            ],
            &["continuous.resolution.fixed_characteristics_until_end_of_turn"],
            &["cr-611-continuous-effects", "wither"],
        ));
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        assert!(lower_attachment_trigger(&ctx, &program.abilities[0]).is_err());

        // Hidden Blade shape: attach + conditional Deathtouch if Assassin.
        let assassin_query = json!({
            "colorless": null,
            "colors_all": [],
            "colors_any": [],
            "controller": null,
            "exclude_ref": null,
            "excluded_subtypes": [],
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": null,
            "owner": null,
            "state_predicate": null,
            "subtypes_all": [],
            "subtypes_any": ["assassin"],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": [],
            "types_any": [],
            "zones": ["battlefield"],
        });
        let (record, program) = equipment_record_program(make(
            vec![
                attach.clone(),
                json!({
                    "op": "grant_keyword_until_end_of_turn",
                    "card": "$target.0",
                    "keyword": "Deathtouch",
                    "target_condition": {
                        "has_any_counter": false,
                        "queries_any": [assassin_query.clone()],
                    },
                }),
            ],
            &[
                "combat.damage.assignment.deathtouch",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "continuous.resolution.temporary_target_interactions",
                "damage.result.deathtouch",
            ],
            &[
                "cr-611-continuous-effects",
                "deathtouch",
                "temporary-target-interaction",
            ],
        ));
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let (_, ops) = lower_attachment_trigger(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap();
        assert_eq!(ops.len(), 2);
        assert_eq!(ops[0], Operation::AttachSource { target: 0 });
        match &ops[1] {
            Operation::ModifyTarget {
                target: 0,
                modifier,
                condition: Some(pred),
            } => {
                assert_eq!(modifier.power, 0);
                assert_eq!(modifier.toughness, 0);
                assert_eq!(modifier.keywords, vec![Keyword::Deathtouch]);
                assert_eq!(pred.zones, vec![Zone::Battlefield]);
                assert_eq!(pred.subtypes_any, vec!["assassin".to_string()]);
            }
            other => panic!("expected conditional ModifyTarget, got {other:?}"),
        }

        // Rejected: target_condition with has_any_counter: true.
        let (record, program) = equipment_record_program(make(
            vec![
                attach.clone(),
                json!({
                    "op": "grant_keyword_until_end_of_turn",
                    "card": "$target.0",
                    "keyword": "Deathtouch",
                    "target_condition": {
                        "has_any_counter": true,
                        "queries_any": [assassin_query.clone()],
                    },
                }),
            ],
            &[
                "combat.damage.assignment.deathtouch",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "continuous.resolution.temporary_target_interactions",
                "damage.result.deathtouch",
            ],
            &[
                "cr-611-continuous-effects",
                "deathtouch",
                "temporary-target-interaction",
            ],
        ));
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        assert!(lower_attachment_trigger(&ctx, &program.abilities[0]).is_err());

        // Rejected: target_condition missing temporary_target_interactions capability.
        let (record, program) = equipment_record_program(make(
            vec![
                attach.clone(),
                json!({
                    "op": "grant_keyword_until_end_of_turn",
                    "card": "$target.0",
                    "keyword": "Deathtouch",
                    "target_condition": {
                        "has_any_counter": false,
                        "queries_any": [assassin_query.clone()],
                    },
                }),
            ],
            &[
                "combat.damage.assignment.deathtouch",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "damage.result.deathtouch",
            ],
            &[
                "cr-611-continuous-effects",
                "deathtouch",
                "temporary-target-interaction",
            ],
        ));
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        assert!(lower_attachment_trigger(&ctx, &program.abilities[0]).is_err());

        // Rejected: target_condition with multiple queries_any entries.
        let (record, program) = equipment_record_program(make(
            vec![
                attach,
                json!({
                    "op": "grant_keyword_until_end_of_turn",
                    "card": "$target.0",
                    "keyword": "Deathtouch",
                    "target_condition": {
                        "has_any_counter": false,
                        "queries_any": [assassin_query.clone(), assassin_query],
                    },
                }),
            ],
            &[
                "combat.damage.assignment.deathtouch",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "continuous.resolution.temporary_target_interactions",
                "damage.result.deathtouch",
            ],
            &[
                "cr-611-continuous-effects",
                "deathtouch",
                "temporary-target-interaction",
            ],
        ));
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        assert!(lower_attachment_trigger(&ctx, &program.abilities[0]).is_err());
    }

    #[test]
    fn typed_enchant_modified_creature_preserves_exact_recipient_state_and_source_exclusion() {
        let target = json!({
            "categories":["permanent"], "controller":"any", "count":1, "source_exclusion":true,
            "state_predicate":{"attacking":null,"blocking":null,"counter_name":null,"enchanted":null,
                "entered_this_turn":false,"equipped":null,"minimum_counter_count":null,
                "modified":true,"monstrous":null,"tapped":null},
            "types_all":["creature"], "zones":["battlefield"],
        });
        let mut ab = typed_enchant_ability_full(vec![
            ("schema_version", json!(4)), ("types_all", json!(["creature"])),
            ("public_state", json!({"kind":"modified_creature","schema_version":1})),
        ], target);
        ab.capability_dependencies = MODIFIED_ENCHANT_CAPABILITIES.iter().map(|cap| (*cap).into()).collect();
        let (record, program) = aura_record_program(ab);
        let check = |version, ab: &AbilityIR| {
            let base = LoweringContext::new(&record, &program, version);
            lower_enchant(&base.for_ability(ab).unwrap(), ab)
        };
        let ab = &program.abilities[0];
        let aura = check(6, ab).unwrap().unwrap();
        let predicate = aura.predicate.unwrap();
        assert_eq!(predicate.types_all, [CardType::Creature]);
        assert_eq!(predicate.state_predicate.unwrap().modified, Some(true));
        assert!(predicate.exclude_source);
        assert!(check(5, ab).is_err());
        let mut forged = ab.clone();
        forged.target_schema.as_mut().unwrap()["state_predicate"]["modified"] = json!(false);
        assert!(check(6, &forged).is_err());
        let mut forged = ab.clone();
        forged.target_schema.as_mut().unwrap()["source_exclusion"] = json!(false);
        assert!(check(6, &forged).is_err());
    }

    #[test]
    fn typed_enchant_v4_nonbasic_land_and_public_state_rejections() {
        let mut ab = typed_enchant_ability_full(
            vec![
                ("schema_version", json!(4)),
                ("types_all", json!(["land"])),
                (
                    "public_state",
                    json!({ "kind": "nonbasic_land", "schema_version": 1 }),
                ),
            ],
            json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "controller": "any",
                "count": 1,
                "source_exclusion": true,
                "types_all": ["land"],
                "supertypes_none": ["basic"],
            }),
        );
        ab.capability_dependencies = TYPED_ENCHANT_V4_CAPABILITIES
            .iter()
            .map(|s| s.to_string())
            .collect();
        let (record, program) = aura_record_program(ab);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let pred = lower_enchant(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
            .predicate
            .unwrap();
        assert_eq!(pred.types_all, vec![CardType::Land]);
        assert_eq!(pred.supertypes_none, vec!["basic".to_string()]);

        // Missing capability set fails closed.
        let mut bad_caps = program.abilities[0].clone();
        bad_caps.capability_dependencies = vec![TYPED_ENCHANT_CAPABILITY.to_string()];
        let (record, program) = aura_record_program(bad_caps);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        assert!(lower_enchant(&ctx, &program.abilities[0]).is_err());

        // Incorrect source-state declarations fail closed.
        for (kind, types_all, target) in [
            (
                "modified_creature",
                json!(["creature"]),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "controller": "any",
                    "count": 1,
                    "source_exclusion": true,
                    "types_all": ["creature"],
                    "state_predicate": { "modified": true },
                }),
            ),
            (
                "creature_with_other_aura",
                json!(["creature"]),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "controller": "any",
                    "count": 1,
                    "source_exclusion": true,
                    "types_all": ["creature"],
                    "predicate": "enchanted",
                }),
            ),
        ] {
            let mut rejected = typed_enchant_ability_full(
                vec![
                    ("schema_version", json!(4)),
                    ("types_all", types_all),
                    ("public_state", json!({ "kind": kind, "schema_version": 1 })),
                ],
                target,
            );
            rejected.capability_dependencies = TYPED_ENCHANT_V4_CAPABILITIES
                .iter()
                .map(|s| s.to_string())
                .collect();
            let (record, program) = aura_record_program(rejected);
            let base = LoweringContext::new(&record, &program, 6);
            let ctx = base.for_ability(&program.abilities[0]).unwrap();
            assert!(lower_enchant(&ctx, &program.abilities[0]).is_err());
        }
    }

    #[test]
    fn legacy_enchant_accepts_named_dfc_face_on_v6_and_rejects_mismatches() {
        let make_named_face_enchant = |face_id: &str,
                                       key_face_id: &str,
                                       prov_face_id: &str,
                                       type_line: &str,
                                       controller_relation: &str| {
            let ability = AbilityIR {
                key: format!("{ORACLE_ID}:static:{key_face_id}:n1"),
                ability_id: format!("static:{key_face_id}:n1"),
                face_id: Some(face_id.to_string()),
                event: "continuous".to_string(),
                active_zone: "battlefield".to_string(),
                trust_level: "trusted".to_string(),
                target_schema: Some(json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "controller": controller_relation,
                    "count": 1,
                    "source_exclusion": true,
                    "types_all": ["creature"],
                })),
                handlers: vec![json!({
                    "handler_id": ENCHANT_HANDLER,
                    "schema_version": 1,
                    "event": "continuous",
                    "fragment": {
                        "kind": "enchant",
                        "value": {
                            "schema_version": 1,
                            "object_kind": "creature",
                            "controller_relation": controller_relation,
                        }
                    }
                })],
                capability_dependencies: vec![ENCHANT_CAPABILITY.to_string()],
                coverage: ENCHANT_COVERAGE.iter().map(|s| s.to_string()).collect(),
                provenance: json!({
                    "face_id": prov_face_id,
                    "template_id": "printed-keyword-list-v1",
                }),
                ..Default::default()
            };
            let record = CardRecord {
                oracle_id: ORACLE_ID.to_string(),
                name: format!("{face_id} // Back Face"),
                layout: "modal_dfc".to_string(),
                type_line: format!("{type_line} // Land"),
                mana_cost: Some("{2}{G}".to_string()),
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
                faces: vec![
                    FaceIR {
                        face_id: "Back Face".to_string(),
                        type_line: "Land".to_string(),
                        ..Default::default()
                    },
                    FaceIR {
                        face_id: face_id.to_string(),
                        type_line: type_line.to_string(),
                        ..Default::default()
                    },
                ],
                abilities: vec![ability],
                ..Default::default()
            };
            (record, program)
        };

        // Positive: modal DFC Aura (Strength of the Harvest pattern).
        let (record, program) = make_named_face_enchant(
            "Strength of the Harvest",
            "Strength of the Harvest",
            "Strength of the Harvest",
            "Enchantment \u{2014} Aura",
            "any",
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let aura = lower_enchant(&ctx, &program.abilities[0]).unwrap().unwrap();
        assert_eq!(
            aura.ability,
            format!("{ORACLE_ID}:static:Strength of the Harvest:n1")
        );
        let pred = aura.predicate.unwrap();
        assert_eq!(pred.types_all, vec![CardType::Creature]);
        assert_eq!(pred.controller, ControllerRelation::Any);

        // Positive: legendary transforming DFC Aura with controller "you" (Journey to Eternity pattern).
        let (record, program) = make_named_face_enchant(
            "Journey to Eternity",
            "Journey to Eternity",
            "Journey to Eternity",
            "Legendary Enchantment \u{2014} Aura",
            "you",
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let aura = lower_enchant(&ctx, &program.abilities[0]).unwrap().unwrap();
        let pred = aura.predicate.unwrap();
        assert_eq!(pred.types_all, vec![CardType::Creature]);
        assert_eq!(pred.controller, ControllerRelation::ContextController);

        // Negative: schema_version < 6 rejects named non-"front" face.
        let (record, program) = make_named_face_enchant(
            "Strength of the Harvest",
            "Strength of the Harvest",
            "Strength of the Harvest",
            "Enchantment \u{2014} Aura",
            "any",
        );
        let base = LoweringContext::new(&record, &program, 5);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        assert!(lower_enchant(&ctx, &program.abilities[0]).is_err());

        // Negative: mismatched provenance face_id fails closed.
        let (record, program) = make_named_face_enchant(
            "Strength of the Harvest",
            "Strength of the Harvest",
            "front",
            "Enchantment \u{2014} Aura",
            "any",
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        assert!(lower_enchant(&ctx, &program.abilities[0]).is_err());

        // Negative: mismatched key face_id fails closed.
        let (record, program) = make_named_face_enchant(
            "Strength of the Harvest",
            "front",
            "Strength of the Harvest",
            "Enchantment \u{2014} Aura",
            "any",
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        assert!(lower_enchant(&ctx, &program.abilities[0]).is_err());

        // Negative: colon inside face_id fails closed.
        let (record, program) = make_named_face_enchant(
            "Bad:Face",
            "Bad:Face",
            "Bad:Face",
            "Enchantment \u{2014} Aura",
            "any",
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        assert!(lower_enchant(&ctx, &program.abilities[0]).is_err());
    }
}
