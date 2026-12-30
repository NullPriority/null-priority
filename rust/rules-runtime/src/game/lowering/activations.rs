//! Lower source-bound activated abilities and selected activation object costs.
//!
//! Faithfully ports `scripts/native_pack/activated_actions.py` and
//! `scripts/native_pack/activation_extensions.py` directly onto
//! `crate::game::artifacts::*` with zero mirror structs.

use std::collections::BTreeSet;

use serde_json::{Map, Value, json};

use super::context::{
    LoweringContext, LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_i32,
    exact_str, exact_u16, exact_u32, is_version_one,
};
use super::input::{AbilityIR, parse_type_line};
use super::predicates::lower_object_predicate_ext;
use super::quantities::{lower_counter_kind, lower_public_condition, lower_public_query};
use super::targets::lower_targets;
use crate::game::artifacts::activation::{
    ActivationAccess, ActivationCost, ActivationResult, ActivationSpec, ActivationTiming,
    ManaBundle, ManaColorDomain, ManaOutput, ManaSpendRestriction,
};
use crate::game::artifacts::activation_requirements::{
    ActivationPriceOption, ActivationRequirements, ActivationUseLimit, AttachmentActivation,
    PriceOptionId, SourceCounterCost,
};
use crate::game::artifacts::cost::{CostSpec, ObjectCost, validate_priced_mana_input};
use crate::game::artifacts::selected_cost::{
    PayerAccess, SelectedCost, SelectedOperation, SourceRelation,
};
use crate::game::artifacts::{
    AbilityKind, CardType, ControllerRelation, ManaColor, ManaCost, ObjectPredicate, Operation,
    TargetRequirement,
};
use crate::game::state::Zone;

const CATALOG: &str = "activation.catalog.pinned.v1";
const FIXED: &str = "ability.activated.mana.fixed-output.v1";
const FIXED_RESULT: &str = "ability.activated.mana.fixed-result.v2";
const PUBLIC_QUANTITY: &str = "ability.activated.mana.public-quantity.v1";
const IDENTITY: &str = "ability.activated.mana.commander-identity.v1";
const CHOSEN_COLOR: &str = "ability.activated.mana.source-chosen-color.v1";
const CYCLING: &str = "ability.activated.cycling.v1";
const CREW: &str = "ability.activated.crew.v1";
const UNEARTH: &str = "ability.activated.unearth.v1";
const ENCORE: &str = "ability.activated.encore.v1";
const GRAVEYARD_COPY: &str = "ability.activated.graveyard-copy-keyword.v1";
const SELF_ZONE_MOVE: &str = "ability.activated.self-zone-move.v1";

const EQUIP_CAPABILITY: &str = "attachment.equip.fixed_mana";
const RESTRICTED_EQUIP_CAPABILITY: &str = "attachment.equip.fixed_restricted";
const RECONFIGURE_CAPABILITY: &str = "attachment.reconfigure.fixed_mana";
const SELECTED_ZONE_CHANGE_CAPABILITY: &str = "activation.selected_zone_change.fixed";
const SELECTED_TAP_CAPABILITY: &str = "activation.selected_tap.fixed";
const SOURCE_COUNTER_CAPABILITY: &str = "activation.source_counter_removal.fixed";
const ONCE_PER_TURN_CAPABILITY: &str = "activation.usage.once_per_turn";
const MANA_COST_OPTIONS_CAPABILITY: &str = "activation.mana_cost.fixed_complex";
const FIXED_MANA_RESULT_CAPABILITY: &str = "mana.activated.fixed_result";
const FIXED_MANA_OUTPUT_CAPABILITY: &str = "mana.activated.fixed_output";
const PUBLIC_QUANTITY_MANA_CAPABILITY: &str = "mana.production.public_quantity";
const CREW_CAPABILITY: &str = "activation.crew.fixed_power";
const UNEARTH_CAPABILITY: &str = "activation.unearth.fixed_mana";
const ENCORE_CAPABILITY: &str = "combat.entry.lifecycle.fixed_public";
const GRAVEYARD_COPY_CAPABILITY: &str = "activation.graveyard_copy_keyword.fixed_mana";
const CHOSEN_COLOR_CAPABILITY: &str = "mana.production.source_chosen_color";
const RESTRICTED_MANA_CAPABILITY: &str = "mana.activated.restricted_fixed_output";

const GRANTED_EQUIP_CAPABILITIES: &[&str] = &[
    "attachment.action.fixed_source",
    EQUIP_CAPABILITY,
    "target.revalidate_resolution",
];

const SOURCE_FIELDS: &[&str] = &[
    "ability_id",
    "line_index",
    "oracle_line",
    "cost_text",
    "effect_text",
];

const ACTIVATION_BOOL_FLAGS: &[&str] = &[
    "tap_source",
    "sacrifice_source",
    "mana_ability",
    "sorcery_speed",
];

const MANA_KEYS: &[&str] = &["GENERIC", "W", "U", "B", "R", "G", "C"];
const COLOR_KEYS: &[(&str, ManaColor)] = &[
    ("W", ManaColor::White),
    ("U", ManaColor::Blue),
    ("B", ManaColor::Black),
    ("R", ManaColor::Red),
    ("G", ManaColor::Green),
    ("C", ManaColor::Colorless),
];

const MAX_COMPLEX_OPTIONS: usize = 128;

const BASE_CHOICE_KEYS: &[&str] = &["kind", "count", "zone", "card_type", "another"];

struct SelectedCostRow {
    ir_kind: &'static str,
    operation: SelectedOperation,
    access: PayerAccess,
    zone: &'static str,
    payer_field: &'static str,
    capability: &'static str,
}

/// Closed declarative table mapping upstream `CostChoice.kind` to `artifacts::SelectedCost`.
const SELECTED_COST_TABLE: &[SelectedCostRow] = &[
    SelectedCostRow {
        ir_kind: "sacrifice_one",
        operation: SelectedOperation::Sacrifice,
        access: PayerAccess::ControlledBattlefield,
        zone: "battlefield",
        payer_field: "controller",
        capability: SELECTED_ZONE_CHANGE_CAPABILITY,
    },
    SelectedCostRow {
        ir_kind: "discard_one",
        operation: SelectedOperation::Discard,
        access: PayerAccess::OwnHand,
        zone: "hand",
        payer_field: "owner",
        capability: SELECTED_ZONE_CHANGE_CAPABILITY,
    },
    SelectedCostRow {
        ir_kind: "exile_one_from_graveyard",
        operation: SelectedOperation::Exile,
        access: PayerAccess::OwnGraveyard,
        zone: "graveyard",
        payer_field: "owner",
        capability: SELECTED_ZONE_CHANGE_CAPABILITY,
    },
    SelectedCostRow {
        ir_kind: "tap",
        operation: SelectedOperation::Tap,
        access: PayerAccess::ControlledBattlefield,
        zone: "battlefield",
        payer_field: "controller",
        capability: SELECTED_TAP_CAPABILITY,
    },
];

#[derive(Clone, Debug)]
struct SourceMeta {
    ability_id: String,
    line_index: u32,
    oracle_line: String,
    cost_text: String,
    effect_text: String,
}

#[derive(Clone, Copy, Debug)]
struct ActivationFlags {
    tap_source: bool,
    sacrifice_source: bool,
    mana_ability: bool,
    sorcery_speed: bool,
}

fn zero_mana() -> ManaCost {
    ManaCost {
        generic: 0,
        colored: [0; 6],
    }
}

fn base_cost(mana: ManaCost, tap_source: bool, sacrifice_source: bool) -> ActivationCost {
    ActivationCost {
        mana,
        tap_source,
        sacrifice_source,
        life_payment: 0,
        loyalty_delta: None,
        crew_power: None,
    }
}

fn mana_is_nonzero(mana: ManaCost) -> bool {
    mana.generic > 0 || mana.colored.iter().any(|&amount| amount != 0)
}

fn equip_target_schema() -> Value {
    json!({
        "categories": ["permanent"],
        "controller": "you",
        "count": 1,
        "creature": true,
        "zones": ["battlefield"],
    })
}

fn restricted_equip_target_schema() -> Value {
    json!({
        "categories": ["permanent"],
        "controller": "you",
        "count": 1,
        "creature": true,
        "supertypes_any": ["legendary"],
        "zones": ["battlefield"],
    })
}

fn reconfigure_target_schema() -> Value {
    json!({
        "categories": ["permanent"],
        "controller": "you",
        "count": 1,
        "creature": true,
        "source_exclusion": true,
        "zones": ["battlefield"],
    })
}

fn attach_source_effect() -> Value {
    json!({
        "op": "attach",
        "source": "$source.zone_object",
        "target": "$target.0",
        "attachment_kind": "equipment",
    })
}

fn unattach_source_effect() -> Value {
    json!({
        "op": "unattach",
        "source": "$source.zone_object",
    })
}

fn crew_effect() -> Value {
    json!({
        "op": "add_types_until_end_of_turn",
        "card": "$source.zone_object",
        "types": ["Artifact", "Creature"],
    })
}

fn common_activation_cost_defaults(map: &mut Map<String, Value>) {
    map.insert("complex_symbols".into(), json!([]));
    map.insert("discard_source".into(), json!(false));
    map.insert("exile_source".into(), json!(false));
    map.insert("untap_source".into(), json!(false));
    map.insert("life_payment".into(), json!(0));
    map.insert("energy_payment".into(), json!(0));
    map.insert("loyalty_delta".into(), Value::Null);
    map.insert("choices".into(), json!([]));
    map.insert("uncompiled_costs".into(), json!([]));
}

fn expected_catalog_map(
    meta: &SourceMeta,
    mana: &Value,
    flags: ActivationFlags,
    raw: &Map<String, Value>,
) -> Map<String, Value> {
    let mut expected = Map::new();
    common_activation_cost_defaults(&mut expected);
    expected.insert("ability_id".into(), json!(meta.ability_id));
    expected.insert("line_index".into(), json!(meta.line_index));
    expected.insert("oracle_line".into(), json!(meta.oracle_line));
    expected.insert("cost_text".into(), json!(meta.cost_text));
    expected.insert("effect_text".into(), json!(meta.effect_text));
    expected.insert("mana".into(), mana.clone());
    expected.insert("tap_source".into(), json!(flags.tap_source));
    expected.insert("sacrifice_source".into(), json!(flags.sacrifice_source));
    expected.insert("mana_ability".into(), json!(flags.mana_ability));
    expected.insert("sorcery_speed".into(), json!(flags.sorcery_speed));
    expected.insert("activation_conditions".into(), json!([]));
    expected.insert("activation_limit".into(), Value::Null);
    expected.insert("crew_threshold".into(), Value::Null);
    expected.insert("dynamic_mana_output".into(), Value::Null);
    expected.insert("generic_reduction_per_legendary_creature".into(), json!(0));
    expected.insert("library_search_types".into(), json!([]));
    expected.insert(
        "mana_spend_restriction".into(),
        raw.get("mana_spend_restriction")
            .cloned()
            .unwrap_or(Value::Null),
    );
    expected.insert("source_counter_removal_cost".into(), Value::Null);
    expected.insert("schema_version".into(), json!(1));
    expected.insert("zones".into(), json!(["battlefield"]));
    expected.insert(
        "target_schema".into(),
        raw.get("target_schema").cloned().unwrap_or(Value::Null),
    );
    expected.insert(
        "builtin_semantic_key".into(),
        raw.get("builtin_semantic_key")
            .cloned()
            .unwrap_or(Value::Null),
    );
    expected.insert(
        "fixed_mana_outputs".into(),
        raw.get("fixed_mana_outputs").cloned().unwrap_or(Value::Null),
    );
    expected.insert(
        "color_set_mana_output".into(),
        raw.get("color_set_mana_output")
            .cloned()
            .unwrap_or(Value::Null),
    );
    expected
}

fn catalog_envelope(ability_payload: Value) -> Value {
    json!({
        "handler_id": CATALOG,
        "schema_version": 1,
        "event": "activate",
        "ability": ability_payload,
    })
}

#[allow(clippy::too_many_arguments)]
fn expected_cost_schema(
    mana: &Value,
    cost_text: &str,
    tap_source: bool,
    sacrifice_source: bool,
    discard_source: bool,
    exile_source: bool,
    life_payment: u32,
    loyalty_delta: Option<i32>,
    source_counter_removal_cost: Option<&Value>,
    choices: Option<&Value>,
    complex_symbols: Option<&Value>,
    mana_cost_options: Option<&Value>,
    activation_limit: Option<&str>,
) -> Value {
    let mut schema = Map::new();
    common_activation_cost_defaults(&mut schema);
    schema.insert("mana".into(), mana.clone());
    schema.insert("tap_source".into(), json!(tap_source));
    schema.insert("sacrifice_source".into(), json!(sacrifice_source));
    schema.insert("discard_source".into(), json!(discard_source));
    schema.insert("exile_source".into(), json!(exile_source));
    schema.insert("life_payment".into(), json!(life_payment));
    schema.insert(
        "loyalty_delta".into(),
        loyalty_delta.map_or(Value::Null, Value::from),
    );
    schema.insert("text".into(), json!(cost_text));
    schema.insert(
        "source_counter_removal_cost".into(),
        source_counter_removal_cost.cloned().unwrap_or(Value::Null),
    );
    if let Some(value) = choices {
        schema.insert("choices".into(), value.clone());
    }
    if let Some(value) = complex_symbols {
        schema.insert("complex_symbols".into(), value.clone());
    }
    if let Some(value) = mana_cost_options {
        schema.insert("mana_cost_options".into(), value.clone());
    }
    if let Some(value) = activation_limit {
        schema.insert("activation_limit".into(), json!(value));
    }
    Value::Object(schema)
}

fn handler_id(handler: &Value) -> Option<&str> {
    handler.get("handler_id").and_then(Value::as_str)
}

fn parse_mana_cost(value: &Value, allow_zero: bool, label: &str) -> LoweringResult<ManaCost> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a complete typed mana vector")))?;
    if map.len() != MANA_KEYS.len() || !MANA_KEYS.iter().all(|key| map.contains_key(*key)) {
        return Err(LoweringError::native(format!(
            "{label} requires a complete typed mana vector"
        )));
    }
    let generic = exact_u16(&map["GENERIC"], label)?;
    let mut colored = [0u16; 6];
    for (symbol, color) in COLOR_KEYS {
        colored[color.index()] = exact_u16(&map[*symbol], label)?;
    }
    let cost = ManaCost { generic, colored };
    if !allow_zero && !mana_is_nonzero(cost) {
        return Err(LoweringError::native(format!(
            "{label} requires a positive bounded ordinary mana vector"
        )));
    }
    Ok(cost)
}

fn mana_cost_to_json(cost: ManaCost) -> Value {
    json!({
        "GENERIC": cost.generic,
        "W": cost.colored[0],
        "U": cost.colored[1],
        "B": cost.colored[2],
        "R": cost.colored[3],
        "G": cost.colored[4],
        "C": cost.colored[5],
    })
}

fn parse_color_bundle(value: &Value) -> LoweringResult<ManaBundle> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native("expected a complete colored mana vector"))?;
    if map.len() != COLOR_KEYS.len() || !COLOR_KEYS.iter().all(|(sym, _)| map.contains_key(*sym)) {
        return Err(LoweringError::native(
            "expected a complete colored mana vector",
        ));
    }
    let mut bundle = [0u32; 6];
    for (symbol, color) in COLOR_KEYS {
        bundle[color.index()] = exact_u32(&map[*symbol], "mana bundle quantity")?;
    }
    Ok(bundle)
}

fn parse_flags(raw: &Map<String, Value>) -> LoweringResult<ActivationFlags> {
    for key in ACTIVATION_BOOL_FLAGS {
        if !raw.contains_key(*key) {
            return Err(LoweringError::native(
                "activation catalog flags must be booleans",
            ));
        }
    }
    Ok(ActivationFlags {
        tap_source: exact_bool(&raw["tap_source"], "tap_source")?,
        sacrifice_source: exact_bool(&raw["sacrifice_source"], "sacrifice_source")?,
        mana_ability: exact_bool(&raw["mana_ability"], "mana_ability")?,
        sorcery_speed: exact_bool(&raw["sorcery_speed"], "sorcery_speed")?,
    })
}

fn extract_metadata(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
) -> LoweringResult<SourceMeta> {
    for field in SOURCE_FIELDS {
        if !raw.contains_key(*field) {
            return Err(LoweringError::native(
                "activation catalog does not name the bound source ability",
            ));
        }
    }
    let suffix = exact_str(&raw["ability_id"], "ability_id")?;
    if suffix.is_empty() {
        return Err(LoweringError::native(
            "activation catalog does not name the bound source ability",
        ));
    }
    let line_index = exact_u32(&raw["line_index"], "line_index")?;
    let oracle_line = exact_str(&raw["oracle_line"], "oracle_line")?;
    let cost_text = exact_str(&raw["cost_text"], "cost_text")?;
    let effect_text = exact_str(&raw["effect_text"], "effect_text")?;

    let builtin_key = raw.get("builtin_semantic_key").and_then(Value::as_str);
    let mut identity = ability.ability_id == format!("ability:{suffix}")
        || (builtin_key == Some("builtin:equip")
            && ability.ability_id == format!("ability:catalog:front:{suffix}"));

    if !identity && ctx.schema_version >= 6 {
        if let Some(face) = ctx.face {
            if ctx.is_current_face(ability)
                && ability
                    .ability_id
                    .starts_with(&format!("ability:granted:{}:", face.face_id))
                && GRANTED_EQUIP_CAPABILITIES
                    .iter()
                    .all(|cap| ability.has_capability(cap))
            {
                identity = true;
            }
        }
    }

    if !identity && ctx.schema_version >= 4 && ctx.record.layout == "modal_dfc" {
        if let Some(face) = ctx.face {
            if ctx.is_current_face(ability)
                && suffix
                    .strip_prefix("ab")
                    .is_some_and(|rest| !rest.is_empty() && rest.bytes().all(|b| b.is_ascii_digit()))
            {
                let qualified = format!("ability:{suffix}:face:{}", face.face_id);
                let expected_key = format!("{}:{qualified}", ctx.record.oracle_id);
                identity = ability.ability_id == qualified
                    && ability.key == expected_key
                    && builtin_key == Some(ability.key.as_str());
            }
        }
    }

    if !identity {
        return Err(LoweringError::native(
            "activation catalog does not name the bound source ability",
        ));
    }

    Ok(SourceMeta {
        ability_id: suffix.to_string(),
        line_index,
        oracle_line: oracle_line.to_string(),
        cost_text: cost_text.to_string(),
        effect_text: effect_text.to_string(),
    })
}

fn common_attachment_catalog_ok(raw: &Map<String, Value>, allow_zero_mana: bool) -> bool {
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
        && raw.get("activation_limit") == Some(&Value::Null)
        && raw.get("crew_threshold") == Some(&Value::Null)
        && raw.get("library_search_types") == Some(&json!([]))
        && raw.get("fixed_mana_outputs") == Some(&json!([]))
        && raw.get("color_set_mana_output") == Some(&Value::Null)
        && raw.get("dynamic_mana_output") == Some(&Value::Null)
        && raw.get("mana_spend_restriction") == Some(&Value::Null)
        && raw.get("source_counter_removal_cost") == Some(&Value::Null)
        && raw.get("activation_conditions") == Some(&json!([]));
    if !default_checks {
        return false;
    }
    allow_zero_mana
        || raw
            .get("mana")
            .and_then(|v| parse_mana_cost(v, true, "attachment mana").ok())
            .is_some_and(mana_is_nonzero)
}

fn verified_equipment_face<'a>(
    ctx: &LoweringContext<'a>,
    required_types: &[&str],
    required_subtypes: &[&str],
    label: &str,
) -> LoweringResult<&'a super::input::FaceIR> {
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

fn restricted_equip_requirement(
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
        .and_then(|v| parse_mana_cost(v, true, "restricted Equip mana").ok())
        == Some(mana);
    // Any mismatch between the pinned catalog and verified upstream declaration
    // (e.g. Blackblade Reforged ab2) must fail closed as an upstream blocker.
    if authorization.len() != 1
        || raw.get("builtin_semantic_key").and_then(Value::as_str) != Some("builtin:equip")
        || raw.get("target_schema") != Some(&restricted_equip_target_schema())
        || !raw_mana_matches
        || !common_attachment_catalog_ok(raw, true)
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

fn reconfigure_activation(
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
        || !common_attachment_catalog_ok(raw, false)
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
    if ability.cost_schema.as_ref() != Some(&expected_cost)
        || raw.get("mana") != Some(&mana_json)
    {
        return Err(LoweringError::native(
            "Reconfigure activation cost differs from its pinned catalog declaration",
        ));
    }
    let reconfig_target = reconfigure_target_schema();
    if ability.target_schema.as_ref() == Some(&reconfig_target)
        && raw.get("target_schema") == Some(&reconfig_target)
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

fn granted_equip_activation(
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
        || !common_attachment_catalog_ok(raw, true)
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

fn canonical_equip(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    catalog: &Value,
    expected: &Value,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    flags: ActivationFlags,
    mana: ManaCost,
) -> LoweringResult<bool> {
    if raw.get("builtin_semantic_key").and_then(Value::as_str) != Some("builtin:equip") {
        return Ok(false);
    }
    let face = ctx
        .face
        .ok_or_else(|| LoweringError::native("Equipment activation requires the verified source face"))?;
    if ctx.schema_version >= 6
        && raw
            .get("target_schema")
            .and_then(Value::as_object)
            .and_then(|schema| schema.get("supertypes_any"))
            == Some(&json!(["legendary"]))
    {
        restricted_equip_requirement(ctx, ability, raw, meta.line_index, mana)?;
        if catalog == expected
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
    let (_, types, subtypes) = parse_type_line(&face.type_line);
    let authorization = equip_keyword_authorization(ctx, ability, meta.line_index, EQUIP_CAPABILITY);
    Ok(types.iter().any(|t| t == "artifact")
        && subtypes.iter().any(|st| st == "equipment")
        && authorization.len() == 1
        && catalog == expected
        && raw.get("target_schema") == Some(&equip_target_schema())
        && flags.sorcery_speed
        && !flags.tap_source
        && !flags.sacrifice_source
        && (ctx.schema_version >= 4 || mana_is_nonzero(mana))
        && ability.cost_schema.is_none()
        && ability.target_schema.is_none()
        && ability.effects.is_empty())
}

fn lower_fixed_modes(modes: &Value) -> LoweringResult<ManaOutput> {
    let list = modes
        .as_array()
        .ok_or_else(|| LoweringError::native("fixed mana provider has no declared output modes"))?;
    if list.is_empty() {
        return Err(LoweringError::native(
            "fixed mana provider has no declared output modes",
        ));
    }
    let mut bundles: Vec<ManaBundle> = Vec::with_capacity(list.len());
    for mode in list {
        let obj = mode.as_object().ok_or_else(|| {
            LoweringError::native("a mana mode carries an unported restriction or result")
        })?;
        if obj.len() != 1 || !obj.contains_key("bundle") {
            return Err(LoweringError::native(
                "a mana mode carries an unported restriction or result",
            ));
        }
        let bundle = parse_color_bundle(&obj["bundle"])?;
        if !bundle.iter().any(|&q| q > 0) || bundles.contains(&bundle) {
            return Err(LoweringError::native(
                "fixed mana modes must be positive and distinct",
            ));
        }
        bundles.push(bundle);
    }
    if bundles.len() == 1 {
        return Ok(ManaOutput::FixedBundle(bundles[0]));
    }
    if bundles
        .iter()
        .any(|bundle| bundle.iter().map(|&q| u64::from(q)).sum::<u64>() != 1)
    {
        return Err(LoweringError::native(
            "alternative multi-unit bundles require a different funding closure",
        ));
    }
    let colors: Vec<ManaColor> = ManaColor::ALL
        .into_iter()
        .filter(|color| bundles.iter().any(|bundle| bundle[color.index()] > 0))
        .collect();
    Ok(ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors)))
}

fn mana_self_damage_result(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
) -> LoweringResult<(ManaOutput, u32)> {
    let map = descriptor.as_object().ok_or_else(|| {
        LoweringError::native("mana self-damage requires schema-v6 fixed-result v2 authority")
    })?;
    if ctx.schema_version < 6
        || map.get("handler_id").and_then(Value::as_str) != Some(FIXED_RESULT)
        || map.get("schema_version").and_then(Value::as_u64) != Some(2)
        || map.get("event").and_then(Value::as_str) != Some("activate")
        || !ability.has_capability(FIXED_MANA_RESULT_CAPABILITY)
        || !ability.has_capability(FIXED_MANA_OUTPUT_CAPABILITY)
    {
        return Err(LoweringError::native(
            "mana self-damage requires schema-v6 fixed-result v2 authority",
        ));
    }
    let spec = map
        .get("ability")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("invalid fixed mana self-damage descriptor"))?;
    let result = spec
        .get("result")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native("fixed mana result is outside the admitted damage_controller shape")
        })?;
    if !is_version_one(result.get("schema_version").unwrap_or(&Value::Null))
        || result.get("kind").and_then(Value::as_str) != Some("damage_controller")
    {
        return Err(LoweringError::native(
            "fixed mana result is outside the admitted damage_controller shape",
        ));
    }
    let amount = exact_u32(
        result.get("amount").unwrap_or(&Value::Null),
        "mana self-damage amount",
    )?;
    if amount == 0 {
        return Err(LoweringError::native(
            "fixed mana result damage amount must be positive",
        ));
    }
    let spec_mana = spec
        .get("mana_cost")
        .ok_or_else(|| LoweringError::native("mana self-damage descriptor missing mana_cost"))?;
    let spec_mana_cost = parse_mana_cost(spec_mana, true, "mana self-damage mana_cost")?;
    let empty_array = json!([]);
    if spec.get("tap_source") != Some(&json!(true))
        || spec.get("sacrifice_source") != Some(&json!(false))
        || spec.get("life_payment") != Some(&json!(0))
        || spec.get("spend_restriction").unwrap_or(&Value::Null) != &Value::Null
        || spec.get("choices").unwrap_or(&empty_array) != &empty_array
        || spec.get("activation_conditions").unwrap_or(&empty_array) != &empty_array
        || spec.get("activation_limit").unwrap_or(&Value::Null) != &Value::Null
        || spec
            .get("source_counter_removal_cost")
            .unwrap_or(&Value::Null)
            != &Value::Null
        || spec.get("mana_cost_options").unwrap_or(&empty_array) != &empty_array
        || mana_is_nonzero(spec_mana_cost)
        || mana_is_nonzero(mana)
        || spec_mana_cost != mana
        || raw.get("life_payment") != Some(&json!(0))
        || raw.get("color_set_mana_output") != Some(&Value::Null)
        || raw.get("dynamic_mana_output") != Some(&Value::Null)
        || raw.get("mana_spend_restriction") != Some(&Value::Null)
        || spec.get("ability_id").and_then(Value::as_str) != Some(meta.ability_id.as_str())
        || spec.get("line_index").and_then(Value::as_u64) != Some(u64::from(meta.line_index))
        || spec.get("oracle_line").and_then(Value::as_str) != Some(meta.oracle_line.as_str())
        || spec.get("cost_text").and_then(Value::as_str) != Some(meta.cost_text.as_str())
        || spec.get("effect_text").and_then(Value::as_str) != Some(meta.effect_text.as_str())
        || raw.get("fixed_mana_outputs") != spec.get("modes")
    {
        return Err(LoweringError::native(
            "mana self-damage descriptor and activation catalog disagree",
        ));
    }
    let output = lower_fixed_modes(
        raw.get("fixed_mana_outputs")
            .ok_or_else(|| LoweringError::native("fixed mana provider has no output modes"))?,
    )?;
    Ok((output, amount))
}

fn lower_mana_result(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
    life_payment: u32,
) -> LoweringResult<(ManaOutput, Option<u32>)> {
    let tag = handler_id(descriptor);
    if tag == Some(FIXED_RESULT) {
        let (output, damage) = mana_self_damage_result(ctx, ability, descriptor, raw, meta, mana)?;
        return Ok((output, Some(damage)));
    }
    let mana_json = mana_cost_to_json(mana);
    let mut body = Map::new();
    body.insert("ability_id".into(), json!(meta.ability_id));
    body.insert("line_index".into(), json!(meta.line_index));
    body.insert("oracle_line".into(), json!(meta.oracle_line));
    body.insert("cost_text".into(), json!(meta.cost_text));
    body.insert("effect_text".into(), json!(meta.effect_text));
    body.insert("mana_cost".into(), mana_json);
    body.insert("tap_source".into(), json!(true));
    body.insert("sacrifice_source".into(), json!(false));
    body.insert("life_payment".into(), json!(life_payment));

    match tag {
        Some(FIXED) => {
            let raw_modes = raw.get("fixed_mana_outputs").ok_or_else(|| {
                LoweringError::native("fixed mana provider has no declared output modes")
            })?;
            let output = lower_fixed_modes(raw_modes)?;
            body.insert("modes".into(), raw_modes.clone());
            if let Some(restriction) = raw.get("mana_spend_restriction").filter(|v| !v.is_null()) {
                body.insert("spend_restriction".into(), restriction.clone());
            }
            let expected = json!({
                "handler_id": FIXED,
                "schema_version": 1,
                "event": "activate",
                "ability": body,
            });
            if descriptor != &expected
                || raw.get("color_set_mana_output") != Some(&Value::Null)
                || !ability.has_capability(FIXED_MANA_OUTPUT_CAPABILITY)
            {
                return Err(LoweringError::native(
                    "fixed output and activation catalog must agree",
                ));
            }
            Ok((output, None))
        }
        Some(IDENTITY) => {
            if raw
                .get("mana_spend_restriction")
                .is_some_and(|v| !v.is_null())
            {
                return Err(LoweringError::native(
                    "commander identity has no supported combined spending restriction",
                ));
            }
            body.insert("relation".into(), json!("commander_identity"));
            body.insert("selection".into(), json!("choose_one"));
            body.insert("query".into(), Value::Null);
            let body_value = Value::Object(body);
            let expected = json!({
                "handler_id": IDENTITY,
                "schema_version": 1,
                "event": "activate",
                "ability": body_value,
            });
            if descriptor != &expected
                || raw.get("color_set_mana_output") != Some(&body_value)
                || raw.get("fixed_mana_outputs") != Some(&json!([]))
                || !ability.has_capability("mana.activated.color_set")
                || !ability.has_capability("mana.activated.commander_identity")
            {
                return Err(LoweringError::native(
                    "commander identity and activation catalog must agree",
                ));
            }
            Ok((ManaOutput::OneFrom(ManaColorDomain::CommanderIdentity), None))
        }
        _ => Err(LoweringError::native(
            "the mana source has no admitted native output authority",
        )),
    }
}

fn source_chosen_color(
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
) -> LoweringResult<ManaOutput> {
    let map = descriptor
        .as_object()
        .ok_or_else(|| LoweringError::native("chosen-color output has an unsupported stock authority"))?;
    if map.len() != 4
        || map.get("event").and_then(Value::as_str) != Some("activate")
        || map.get("handler_id").and_then(Value::as_str) != Some(CHOSEN_COLOR)
        || !is_version_one(map.get("schema_version").unwrap_or(&Value::Null))
        || !ability.has_capability(CHOSEN_COLOR_CAPABILITY)
    {
        return Err(LoweringError::native(
            "chosen-color output has an unsupported stock authority",
        ));
    }
    let spec = map
        .get("ability")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("chosen-color descriptor missing ability body"))?;
    let expected_output = json!({
        "kind": "source_chosen_color_mana",
        "schema_version": 1,
        "amount": 1,
        "fixed_alternative": null,
        "restriction": null,
    });
    let output = spec.get("output").unwrap_or(&Value::Null);
    let costs = spec
        .get("costs")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("chosen-color descriptor missing costs"))?;
    let cost_mana = costs
        .get("mana_cost")
        .ok_or_else(|| LoweringError::native("chosen-color costs missing mana_cost"))?;
    let cost_mana_parsed = parse_mana_cost(cost_mana, true, "chosen-color mana_cost")?;
    if output != &expected_output
        || raw.get("dynamic_mana_output") != Some(&expected_output)
        || raw.get("fixed_mana_outputs") != Some(&json!([]))
        || raw.get("color_set_mana_output") != Some(&Value::Null)
        || raw.get("mana_spend_restriction") != Some(&Value::Null)
        || meta.cost_text != "{T}"
        || raw.get("tap_source") != Some(&json!(true))
        || mana_is_nonzero(mana)
        || raw.get("sacrifice_source") != Some(&json!(false))
        || raw.get("life_payment") != Some(&json!(0))
        || cost_mana_parsed != mana
        || costs.get("ability_id").and_then(Value::as_str) != Some(meta.ability_id.as_str())
        || costs.get("line_index").and_then(Value::as_u64) != Some(u64::from(meta.line_index))
        || costs.get("cost_text").and_then(Value::as_str) != Some(meta.cost_text.as_str())
        || costs.get("effect_text").and_then(Value::as_str) != Some(meta.effect_text.as_str())
        || costs.get("oracle_line").and_then(Value::as_str) != Some(meta.oracle_line.as_str())
        || costs.get("tap_source") != Some(&json!(true))
        || costs.get("sacrifice_source") != Some(&json!(false))
        || costs.get("life_payment") != Some(&json!(0))
    {
        return Err(LoweringError::native(
            "chosen-color output falls outside the bound single-unit ordinary tap",
        ));
    }
    Ok(ManaOutput::ChosenColor)
}

fn public_quantity_mana(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
) -> LoweringResult<ManaOutput> {
    let map = descriptor.as_object().ok_or_else(|| {
        LoweringError::native("dynamic mana quantity requires schema-v6 public-quantity v1 authority")
    })?;
    if ctx.schema_version < 6
        || map.len() != 4
        || map.get("handler_id").and_then(Value::as_str) != Some(PUBLIC_QUANTITY)
        || !is_version_one(map.get("schema_version").unwrap_or(&Value::Null))
        || map.get("event").and_then(Value::as_str) != Some("activate")
        || !ability.has_capability(PUBLIC_QUANTITY_MANA_CAPABILITY)
    {
        return Err(LoweringError::native(
            "dynamic mana quantity requires schema-v6 public-quantity v1 authority",
        ));
    }
    let spec = map
        .get("ability")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("invalid public-quantity mana descriptor"))?;
    let costs = spec
        .get("costs")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("public-quantity mana descriptor missing costs"))?;
    let output = spec
        .get("output")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("public-quantity mana descriptor missing output"))?;
    let cost_mana = costs
        .get("mana_cost")
        .ok_or_else(|| LoweringError::native("public-quantity costs missing mana_cost"))?;
    let cost_mana_parsed = parse_mana_cost(cost_mana, true, "public-quantity mana_cost")?;
    if spec.get("output") != raw.get("dynamic_mana_output")
        || raw.get("fixed_mana_outputs") != Some(&json!([]))
        || raw.get("color_set_mana_output") != Some(&Value::Null)
        || raw.get("mana_spend_restriction").unwrap_or(&Value::Null)
            != output.get("restriction").unwrap_or(&Value::Null)
        || costs.get("ability_id").and_then(Value::as_str) != Some(meta.ability_id.as_str())
        || costs.get("line_index").and_then(Value::as_u64) != Some(u64::from(meta.line_index))
        || costs.get("oracle_line").and_then(Value::as_str) != Some(meta.oracle_line.as_str())
        || costs.get("cost_text").and_then(Value::as_str) != Some(meta.cost_text.as_str())
        || costs.get("effect_text").and_then(Value::as_str) != Some(meta.effect_text.as_str())
        || cost_mana_parsed != mana
        || costs.get("tap_source") != raw.get("tap_source")
        || costs.get("sacrifice_source") != raw.get("sacrifice_source")
        || costs.get("life_payment") != raw.get("life_payment")
    {
        return Err(LoweringError::native(
            "dynamic mana quantity descriptor and activation catalog disagree",
        ));
    }

    let amount = output
        .get("amount")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("dynamic mana quantity missing amount object"))?;
    let query_value = if amount.get("kind").and_then(Value::as_str) == Some("public_query_effect_amount")
    {
        amount.get("quantity").ok_or_else(|| {
            LoweringError::native("public_query_effect_amount dynamic mana missing quantity")
        })?
    } else if amount.contains_key("query") {
        output.get("amount").expect("checked Some")
    } else {
        let kind = amount
            .get("kind")
            .and_then(Value::as_str)
            .unwrap_or("unknown");
        return Err(LoweringError::native(format!(
            "dynamic mana amount {kind:?} has no QueryQuantity representation in artifacts::ManaOutput"
        )));
    };
    let quantity = lower_public_query(query_value, ctx.schema_version)?;
    quantity
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(ManaOutput::Quantity { quantity })
}

fn own_graveyard_return(
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String, Value>,
    mana: ManaCost,
) -> LoweringResult<ActivationAccess> {
    let mut stock_shadow = raw.clone();
    stock_shadow.insert("builtin_semantic_key".into(), Value::Null);
    let expected = json!({
        "event": "activate",
        "handler_id": SELF_ZONE_MOVE,
        "requires_complete_card_program": true,
        "schema_version": 1,
        "move": {
            "ability": stock_shadow,
            "origin": "graveyard",
            "destination": "battlefield",
            "requires_complete_card_program": true,
            "schema_version": 1,
            "source_form": "card",
            "tapped": true,
        },
    });
    if descriptor != &expected
        || ability.event != "activate"
        || ability.active_zone != "graveyard"
        || ability.template_id() != Some("activated-self-zone-move-v1")
        || raw.get("zones") != Some(&json!(["graveyard"]))
        || raw.get("mana_ability") != Some(&json!(false))
        || raw.get("sorcery_speed") != Some(&json!(false))
        || raw.get("tap_source") != Some(&json!(false))
        || raw.get("sacrifice_source") != Some(&json!(false))
        || raw.get("discard_source") != Some(&json!(false))
        || !mana_is_nonzero(mana)
        || ability.target_schema.is_some()
        || raw.get("target_schema") != Some(&Value::Null)
        || ability.effects.len() != 1
        || ability.effects[0].get("op").and_then(Value::as_str) != Some("self_zone_move")
    {
        return Err(LoweringError::native(
            "other-zone activation requires the exact owned graveyard return carrier",
        ));
    }
    Ok(ActivationAccess::OwnGraveyard)
}

fn checked_life_payment(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
) -> LoweringResult<u32> {
    let raw_life = match raw.get("life_payment") {
        None => return Ok(0),
        Some(value) => exact_u32(value, "activation life_payment")?,
    };
    if raw_life == 0 {
        return Ok(0);
    }
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "activation life_payment requires schema-v6",
        ));
    }
    if ability
        .cost_schema
        .as_ref()
        .and_then(|schema| schema.get("life_payment"))
        != Some(&json!(raw_life))
    {
        return Err(LoweringError::native(
            "activation life_payment differs from its bound cost_schema",
        ));
    }
    Ok(raw_life)
}

fn loyalty_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    mana: ManaCost,
) -> LoweringResult<Option<i32>> {
    let Some(raw_delta) = raw.get("loyalty_delta").filter(|v| !v.is_null()) else {
        return Ok(None);
    };
    let delta = exact_i32(raw_delta, "loyalty_delta")?;
    if ctx.schema_version < 6
        || ability.active_zone != "battlefield"
        || raw.get("zones") != Some(&json!(["battlefield"]))
        || raw.get("sorcery_speed") != Some(&json!(true))
        || raw.get("mana_ability") != Some(&json!(false))
        || raw.get("tap_source") != Some(&json!(false))
        || raw.get("sacrifice_source") != Some(&json!(false))
        || raw.get("discard_source") != Some(&json!(false))
        || raw.get("exile_source") != Some(&json!(false))
        || raw.get("untap_source") != Some(&json!(false))
        || raw.get("life_payment") != Some(&json!(0))
        || mana_is_nonzero(mana)
        || ability
            .cost_schema
            .as_ref()
            .and_then(|schema| schema.get("loyalty_delta"))
            != Some(&json!(delta))
        || ability.effects.is_empty()
    {
        return Err(LoweringError::native(
            "loyalty activation requires schema-v6 sorcery-speed loyalty-only cost",
        ));
    }
    Ok(Some(delta))
}

fn source_counter_cost(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    receipt: &Value,
) -> LoweringResult<Option<SourceCounterCost>> {
    if receipt.is_null() {
        return Ok(None);
    }
    let map = receipt.as_object().ok_or_else(|| {
        LoweringError::native("source counter price lacks its exact verified removal declaration")
    })?;
    if map.len() != 3
        || !is_version_one(map.get("schema_version").unwrap_or(&Value::Null))
        || !map.contains_key("amount")
        || !map.contains_key("counter_name")
        || ability
            .cost_schema
            .as_ref()
            .and_then(|schema| schema.get("source_counter_removal_cost"))
            != Some(receipt)
        || !ability.has_capability(SOURCE_COUNTER_CAPABILITY)
    {
        return Err(LoweringError::native(
            "source counter price lacks its exact verified removal declaration",
        ));
    }
    let amount = exact_u32(&map["amount"], "source counter removal amount")?;
    if amount == 0 {
        return Err(LoweringError::native(
            "source counter removal amount must be positive",
        ));
    }
    let counter_name = exact_str(&map["counter_name"], "source counter_name")?;
    if ctx.schema_version < 6 && (counter_name != "page" || amount != 1) {
        return Err(LoweringError::native(
            "source counter price outside page/1 requires schema-v6",
        ));
    }
    let counter = lower_counter_kind(counter_name, ctx.schema_version)?;
    Ok(Some(SourceCounterCost { counter, amount }))
}

fn activation_limit_value(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw_limit: &Value,
) -> LoweringResult<Option<ActivationUseLimit>> {
    if raw_limit.is_null() {
        return Ok(None);
    }
    if ctx.schema_version < 6
        || raw_limit.as_str() != Some("once_per_turn")
        || !ability.has_capability(ONCE_PER_TURN_CAPABILITY)
    {
        return Err(LoweringError::native(
            "activation use limit requires schema-v6 once_per_turn capability proof",
        ));
    }
    Ok(Some(ActivationUseLimit::OncePerTurn))
}

fn complex_symbol_choices(token: &str) -> Option<Vec<(Option<ManaColor>, u16, u32, u16)>> {
    // Each arm is `(optional_colored_mana, generic_mana, life_payment, snow_payment)`.
    if token == "S" {
        return Some(vec![(None, 0, 0, 1)]);
    }
    if !token.contains('/') {
        return None;
    }
    let mut choices = Vec::new();
    for part in token.split('/') {
        let arm = match part {
            "P" => (None, 0, 2, 0),
            "2" => (None, 2, 0, 0),
            "W" => (Some(ManaColor::White), 0, 0, 0),
            "U" => (Some(ManaColor::Blue), 0, 0, 0),
            "B" => (Some(ManaColor::Black), 0, 0, 0),
            "R" => (Some(ManaColor::Red), 0, 0, 0),
            "G" => (Some(ManaColor::Green), 0, 0, 0),
            "C" => (Some(ManaColor::Colorless), 0, 0, 0),
            _ => return None,
        };
        choices.push(arm);
    }
    Some(choices)
}

fn expand_complex_price_options(
    base_mana: ManaCost,
    complex_symbols: &[String],
) -> LoweringResult<Vec<ActivationPriceOption>> {
    if complex_symbols.is_empty() {
        return Ok(Vec::new());
    }
    // Canonical sort key matching Python `_option_key`: (life, snow, generic, W, U, B, R, G, C).
    type OptionKey = (u32, u16, u16, [u16; 6]);
    let mut variants: Vec<OptionKey> = vec![(0, 0, base_mana.generic, base_mana.colored)];
    for raw_symbol in complex_symbols {
        let upper = raw_symbol.to_ascii_uppercase();
        if upper == "X" {
            return Err(LoweringError::native(
                "variable X activation mana options are not supported",
            ));
        }
        let choices = complex_symbol_choices(&upper).ok_or_else(|| {
            LoweringError::native(format!(
                "activation complex mana symbol {raw_symbol:?} is unsupported"
            ))
        })?;
        let mut expanded = Vec::with_capacity(variants.len() * choices.len());
        for (life, snow, generic, colored) in &variants {
            for (color_opt, add_generic, add_life, add_snow) in &choices {
                if *add_snow != 0 {
                    return Err(LoweringError::native(
                        "activation snow payment options are not admitted natively",
                    ));
                }
                let mut next_colored = *colored;
                if let Some(color) = color_opt {
                    next_colored[color.index()] = next_colored[color.index()]
                        .checked_add(1)
                        .ok_or_else(|| LoweringError::native("activation mana option overflow"))?;
                }
                let next_generic = generic
                    .checked_add(*add_generic)
                    .ok_or_else(|| LoweringError::native("activation generic option overflow"))?;
                let next_life = life
                    .checked_add(*add_life)
                    .ok_or_else(|| LoweringError::native("activation life option overflow"))?;
                let next_snow = snow
                    .checked_add(*add_snow)
                    .ok_or_else(|| LoweringError::native("activation snow option overflow"))?;
                expanded.push((next_life, next_snow, next_generic, next_colored));
            }
        }
        expanded.sort_unstable();
        expanded.dedup();
        if expanded.len() > MAX_COMPLEX_OPTIONS {
            return Err(LoweringError::native(
                "activation price options exceed closed expansion bounds",
            ));
        }
        variants = expanded;
    }
    let mut lowered = Vec::with_capacity(variants.len());
    for (ordinal, (life, snow, generic, colored)) in variants.into_iter().enumerate() {
        let id = u16::try_from(ordinal)
            .map_err(|_| LoweringError::native("activation price option id exceeds u16"))?;
        lowered.push(ActivationPriceOption {
            id: PriceOptionId(id),
            mana: ManaCost { generic, colored },
            life,
            snow,
        });
    }
    Ok(lowered)
}

fn parse_raw_price_option(raw: &Value) -> LoweringResult<(String, Option<(u32, u16, u16, [u16; 6])>)> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("activation mana-cost option must be an object"))?;
    if map.len() != 5
        || !is_version_one(map.get("schema_version").unwrap_or(&Value::Null))
        || !map.contains_key("id")
        || !map.contains_key("requirements")
        || !map.contains_key("life_payment")
        || !map.contains_key("snow_payment")
    {
        return Err(LoweringError::native(
            "activation mana-cost options use a closed schema",
        ));
    }
    let id = exact_str(&map["id"], "activation option id")?;
    if id.trim().is_empty() {
        return Err(LoweringError::native(
            "activation mana-cost option identity is invalid",
        ));
    }
    let mana = parse_mana_cost(&map["requirements"], true, "activation option requirements")?;
    let life = exact_u32(&map["life_payment"], "activation option life_payment")?;
    let snow = exact_u16(&map["snow_payment"], "activation option snow_payment")?;
    Ok((id.to_string(), Some((life, snow, mana.generic, mana.colored))))
}

fn price_options(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw_options: &Value,
    raw_symbols: Option<&Value>,
    mana: ManaCost,
) -> LoweringResult<Vec<ActivationPriceOption>> {
    let list = raw_options.as_array().ok_or_else(|| {
        LoweringError::native("activation mana cost options must be a JSON array")
    })?;
    if list.is_empty() {
        return Ok(Vec::new());
    }
    let symbols_value = raw_symbols.ok_or_else(|| {
        LoweringError::native(
            "activation mana cost options require schema-v6 verified complex price proof",
        )
    })?;
    let symbols_list = symbols_value.as_array().ok_or_else(|| {
        LoweringError::native(
            "activation mana cost options require schema-v6 verified complex price proof",
        )
    })?;
    if ctx.schema_version < 6
        || list.len() > usize::from(u16::MAX)
        || symbols_list.is_empty()
        || !ability.has_capability(MANA_COST_OPTIONS_CAPABILITY)
        || ability
            .cost_schema
            .as_ref()
            .and_then(|s| s.get("mana_cost_options"))
            != Some(raw_options)
        || ability
            .cost_schema
            .as_ref()
            .and_then(|s| s.get("complex_symbols"))
            != Some(symbols_value)
    {
        return Err(LoweringError::native(
            "activation mana cost options require schema-v6 verified complex price proof",
        ));
    }
    let mut symbols = Vec::with_capacity(symbols_list.len());
    for entry in symbols_list {
        let token = exact_str(entry, "complex symbol")?;
        if token.is_empty() || !token.is_ascii() {
            return Err(LoweringError::native(format!(
                "activation complex mana price contains a malformed symbol {token:?}"
            )));
        }
        let upper = token.to_ascii_uppercase();
        if matches!(upper.as_str(), "W" | "U" | "B" | "R" | "G" | "C")
            || upper.bytes().all(|b| b.is_ascii_digit())
        {
            return Err(LoweringError::native(format!(
                "activation complex mana price mixes ordinary symbol {token:?} into complex_symbols"
            )));
        }
        symbols.push(upper);
    }

    let expected = expand_complex_price_options(mana, &symbols)?;
    if expected.is_empty() || list.len() != expected.len() {
        return Err(LoweringError::native(
            "activation mana cost options do not match their exact complex symbol expansion",
        ));
    }
    let multiple = expected.len() > 1;
    let mut seen_ids = BTreeSet::new();
    for (index, (raw_opt, exp)) in list.iter().zip(&expected).enumerate() {
        let (id, key) = parse_raw_price_option(raw_opt)?;
        let expected_id = if multiple {
            format!("complex-{}", index + 1)
        } else {
            "complex".to_string()
        };
        let expected_key = Some((exp.life, exp.snow, exp.mana.generic, exp.mana.colored));
        if id != expected_id || key != expected_key || !seen_ids.insert(id) {
            return Err(LoweringError::native(
                "activation mana cost options do not match their exact complex symbol expansion",
            ));
        }
    }
    Ok(expected)
}

fn is_fixed_basic_land_search(effect: &Value, schema_version: u16) -> bool {
    let Some(map) = effect.as_object() else {
        return false;
    };
    let count_ok = map
        .get("count")
        .and_then(Value::as_object)
        .is_some_and(|count| {
            count.len() == 2
                && is_version_one(count.get("minimum").unwrap_or(&Value::Null))
                && is_version_one(count.get("maximum").unwrap_or(&Value::Null))
        });
    if !count_ok
        || map.get("op").and_then(Value::as_str) != Some("search")
        || map.get("zone").and_then(Value::as_str) != Some("library")
        || map.get("shuffle_after") != Some(&json!(true))
        || map.get("selector") != Some(&json!({"supertypes": ["basic"], "types": ["land"]}))
    {
        return false;
    }
    let tapped_bf = map.len() == 7
        && map.get("destination").and_then(Value::as_str) == Some("battlefield")
        && map.get("enters_tapped_override") == Some(&json!(true));
    let hand_revealed = schema_version >= 6
        && map.len() == 7
        && map.get("destination").and_then(Value::as_str) == Some("hand")
        && map.get("reveal") == Some(&json!(true));
    tapped_bf || hand_revealed
}

fn expected_compact_choice(choice: &Map<String, Value>) -> Value {
    let mut compact = Map::new();
    compact.insert("k".into(), choice["kind"].clone());
    compact.insert("n".into(), choice["count"].clone());
    compact.insert("z".into(), choice["zone"].clone());
    if !choice["card_type"].is_null() {
        compact.insert("t".into(), choice["card_type"].clone());
    }
    if choice["another"] == json!(true) {
        compact.insert("other".into(), json!(1));
    }
    if let Some(predicate) = choice.get("predicate") {
        compact.insert("q".into(), predicate.clone());
    }
    Value::Object(compact)
}

fn lower_selected_predicate(
    raw_pred: &Value,
    zone: Zone,
    zone_name: &str,
    payer_field: &str,
    schema_version: u16,
) -> LoweringResult<(ObjectPredicate, bool)> {
    let map = raw_pred.as_object().ok_or_else(|| {
        LoweringError::native("selected activation cost predicate must be an object")
    })?;
    let zones_ok = map
        .get("zones")
        .and_then(Value::as_array)
        .is_some_and(|zones| zones.len() == 1 && zones[0].as_str() == Some(zone_name));
    if !zones_ok
        || map.get("known_to_actor") != Some(&json!(true))
        || map.get(payer_field).and_then(Value::as_str) != Some("$actor")
    {
        return Err(LoweringError::native(
            "selected activation cost predicate deviates from exact payer/zone access",
        ));
    }
    let other_payer = if payer_field == "controller" {
        "owner"
    } else {
        "controller"
    };
    if map.get(other_payer).is_some_and(|v| !v.is_null()) {
        return Err(LoweringError::native(
            "selected activation cost predicate mixes payer ownership and control",
        ));
    }
    let exclude_source = match map.get("exclude_ref") {
        None | Some(Value::Null) => false,
        Some(value) => match value.as_str() {
            Some("$source") | Some("$source.ref") => true,
            _ => {
                return Err(LoweringError::native(
                    "selected activation cost carries an unsupported source exclusion",
                ));
            }
        },
    };
    let mut native = map.clone();
    native.remove("known_to_actor");
    native.remove(payer_field);
    native.remove("exclude_ref");
    if let Some(subtypes_all) = map.get("subtypes_all").and_then(Value::as_array) {
        if !subtypes_all.is_empty() {
            let has_any = map
                .get("subtypes_any")
                .and_then(Value::as_array)
                .is_some_and(|arr| !arr.is_empty());
            if subtypes_all.len() != 1 || has_any {
                return Err(LoweringError::native(
                    "selected activation cost requires a single subtype or subtypes_any",
                ));
            }
            native.remove("subtypes_all");
            native.insert("subtypes_any".into(), Value::Array(subtypes_all.clone()));
        }
    }
    let predicate = lower_object_predicate_ext(
        &Value::Object(native),
        Some(&[zone]),
        Some(ControllerRelation::Any),
        Some(false),
        schema_version,
        true,
        true,
        false,
    )?;
    Ok((predicate, exclude_source))
}

fn is_legacy_goblin_query(value: &Value) -> bool {
    let Some(map) = value.as_object() else {
        return false;
    };
    let has_goblin = map
        .get("subtypes_all")
        .and_then(Value::as_array)
        .is_some_and(|arr| arr.len() == 1 && arr[0].as_str() == Some("goblin"));
    let zones_ok = map
        .get("zones")
        .and_then(Value::as_array)
        .is_some_and(|arr| arr.len() == 1 && arr[0].as_str() == Some("battlefield"));
    has_goblin
        && zones_ok
        && map.get("controller").and_then(Value::as_str) == Some("$actor")
        && map.get("known_to_actor") == Some(&json!(true))
        && map.iter().all(|(key, val)| match key.as_str() {
            "zones" | "controller" | "known_to_actor" | "subtypes_all" | "_serialization_version" => {
                true
            }
            "include_phased_out" | "controlled_by_nonowner" => val == &json!(false),
            _ => val.is_null() || val.as_array().is_some_and(Vec::is_empty),
        })
}

fn parse_zone_name(zone: &str) -> Option<Zone> {
    match zone {
        "battlefield" => Some(Zone::Battlefield),
        "hand" => Some(Zone::Hand),
        "graveyard" => Some(Zone::Graveyard),
        _ => None,
    }
}

fn selected_object_payment(
    ability: &AbilityIR,
    catalog_choices: Option<&Value>,
    schema_version: u16,
) -> LoweringResult<Option<CostSpec>> {
    let Some(choices_value) = catalog_choices.filter(|v| !v.is_null()) else {
        return Ok(None);
    };
    let list = choices_value.as_array().ok_or_else(|| {
        LoweringError::native("selected activation costs require exactly one closed choice entry")
    })?;
    if list.is_empty() {
        return Ok(None);
    }
    if list.len() != 1 {
        return Err(LoweringError::native(
            "selected activation costs require exactly one closed choice entry",
        ));
    }
    let choice = list[0].as_object().ok_or_else(|| {
        LoweringError::native("selected activation costs require exactly one closed choice entry")
    })?;
    let expected_len = if choice.contains_key("predicate") {
        BASE_CHOICE_KEYS.len() + 1
    } else {
        BASE_CHOICE_KEYS.len()
    };
    if choice.len() != expected_len || !BASE_CHOICE_KEYS.iter().all(|key| choice.contains_key(*key))
    {
        return Err(LoweringError::native(
            "selected activation cost retains an unported choice field",
        ));
    }
    let kind = exact_str(&choice["kind"], "choice kind")?;
    let row = SELECTED_COST_TABLE
        .iter()
        .find(|entry| entry.ir_kind == kind)
        .ok_or_else(|| {
            LoweringError::native(format!("selected activation cost kind {kind:?} is not admitted"))
        })?;
    let count = exact_u16(&choice["count"], "selected cost count")?;
    let mut another = exact_bool(&choice["another"], "selected cost another")?;
    if count == 0
        || choice["zone"].as_str() != Some(row.zone)
        || !ability.has_capability(row.capability)
    {
        return Err(LoweringError::native(
            "selected activation cost lacks exact count, zone, or capability proof",
        ));
    }
    let compact = expected_compact_choice(choice);
    if ability
        .cost_schema
        .as_ref()
        .and_then(|schema| schema.get("choices"))
        != Some(&Value::Array(vec![compact]))
    {
        return Err(LoweringError::native(
            "selected activation cost differs from its bound cost_schema",
        ));
    }

    // Preserve exact V5/V6 legacy encoding for single controlled-Goblin sacrifice.
    if kind == "sacrifice_one"
        && count == 1
        && !another
        && choice["card_type"].is_null()
        && choice
            .get("predicate")
            .is_some_and(is_legacy_goblin_query)
    {
        let predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            subtypes_any: vec!["goblin".to_string()],
            ..ObjectPredicate::default()
        };
        let spec = CostSpec {
            objects: vec![ObjectCost::Sacrifice { predicate }],
            x_units: 0,
            kicker: None,
            addons: Vec::new(),
        };
        spec.validate_for_activation()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(Some(spec));
    }

    if schema_version < 6 {
        return Err(LoweringError::native(
            "generalized selected object activation costs require schema-v6",
        ));
    }
    if another
        && !matches!(
            row.operation,
            SelectedOperation::Sacrifice | SelectedOperation::Exile
        )
    {
        return Err(LoweringError::native(
            "source exclusion is only admitted for selected sacrifice or graveyard exile",
        ));
    }

    let zone = parse_zone_name(row.zone).ok_or_else(|| {
        LoweringError::native("selected activation cost zone is unsupported")
    })?;
    let predicate = if let Some(raw_pred) = choice.get("predicate") {
        if !choice["card_type"].is_null() {
            return Err(LoweringError::native(
                "selected activation cost cannot mix card_type and predicate",
            ));
        }
        let (pred, pred_excludes_source) = lower_selected_predicate(
            raw_pred,
            zone,
            row.zone,
            row.payer_field,
            schema_version,
        )?;
        another = another || pred_excludes_source;
        Some(pred)
    } else if !choice["card_type"].is_null() {
        let type_name = exact_str(&choice["card_type"], "selected cost card_type")?;
        let card_type = card_type_from_name(type_name).ok_or_else(|| {
            LoweringError::native(format!(
                "selected activation cost card_type {type_name:?} is unsupported"
            ))
        })?;
        if matches!(card_type, CardType::Planeswalker | CardType::Battle) {
            return Err(LoweringError::native(format!(
                "selected activation cost card_type {type_name:?} is unsupported"
            )));
        }
        Some(ObjectPredicate {
            zones: vec![zone],
            controller: ControllerRelation::Any,
            types_any: vec![card_type],
            ..ObjectPredicate::default()
        })
    } else {
        None
    };

    let term = SelectedCost {
        operation: row.operation,
        access: row.access,
        source_relation: if another {
            SourceRelation::Another
        } else {
            SourceRelation::Eligible
        },
        count,
        predicate,
    };
    let spec = CostSpec {
        objects: vec![ObjectCost::Selected { term }],
        x_units: 0,
        kicker: None,
        addons: Vec::new(),
    };
    spec.validate_for_activation()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(spec))
}

fn lower_cycling(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 4
        || ability.active_zone != "hand"
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.destination.is_some()
        || ability.handlers.len() != 2
        || ability.target_schema.is_some()
        || ability.effects
            != [json!({"op": "draw", "count": 1, "player": "$controller", "private": true})]
        || !ability.has_capability("activation.cycling.hand")
        || !ability.has_capability("zone.draw.library_to_hand")
    {
        return Err(LoweringError::native(
            "only fixed ordinary Cycling from the payer's hand is supported",
        ));
    }
    let cycling = ability
        .handlers
        .iter()
        .find(|h| handler_id(h) == Some(CYCLING))
        .ok_or_else(|| {
            LoweringError::native("Cycling requires its source and pinned ability catalog")
        })?;
    let catalog = ability
        .handlers
        .iter()
        .find(|h| handler_id(h) == Some(CATALOG))
        .ok_or_else(|| {
            LoweringError::native("Cycling requires its source and pinned ability catalog")
        })?;
    let desc_map = cycling.as_object().ok_or_else(|| {
        LoweringError::native("Cycling descriptor has a changed authority envelope")
    })?;
    let encoded = desc_map
        .get("ability")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("invalid ordinary Cycling source operand"))?;
    let expected_keys = [
        "ability_id",
        "line_index",
        "oracle_line",
        "cost_text",
        "mana_cost",
    ];
    if desc_map.len() != 4
        || !is_version_one(desc_map.get("schema_version").unwrap_or(&Value::Null))
        || desc_map.get("event").and_then(Value::as_str) != Some("activate")
        || encoded.len() != expected_keys.len()
        || !expected_keys.iter().all(|k| encoded.contains_key(*k))
    {
        return Err(LoweringError::native(
            "Cycling operand adds an unsupported price or access clause",
        ));
    }
    let mana = parse_mana_cost(&encoded["mana_cost"], false, "Cycling mana_cost")?;
    let raw = catalog
        .get("ability")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("malformed Cycling catalog operands"))?;
    let meta = extract_metadata(ctx, ability, raw)?;
    let flags = ActivationFlags {
        tap_source: false,
        sacrifice_source: false,
        mana_ability: false,
        sorcery_speed: false,
    };
    let mana_json = mana_cost_to_json(mana);
    let mut expected = expected_catalog_map(&meta, &mana_json, flags, raw);
    expected.insert("zones".into(), json!(["hand"]));
    expected.insert("discard_source".into(), json!(true));
    expected.insert("builtin_semantic_key".into(), json!(ability.key));
    expected.insert("fixed_mana_outputs".into(), json!([]));
    expected.insert("color_set_mana_output".into(), Value::Null);
    expected.insert("target_schema".into(), Value::Null);
    let expected_cost = expected_cost_schema(
        &mana_json,
        &meta.cost_text,
        false,
        false,
        true,
        false,
        0,
        None,
        None,
        None,
        None,
        None,
        None,
    );
    if encoded["ability_id"].as_str() != Some(meta.ability_id.as_str())
        || encoded["line_index"].as_u64() != Some(u64::from(meta.line_index))
        || encoded["oracle_line"].as_str() != Some(meta.oracle_line.as_str())
        || encoded["cost_text"].as_str() != Some(meta.cost_text.as_str())
        || ability.cost_schema.as_ref() != Some(&expected_cost)
        || catalog != &catalog_envelope(Value::Object(expected))
    {
        return Err(LoweringError::native(
            "Cycling's exact hand discard and fixed mana catalog disagree",
        ));
    }
    Ok(AbilityKind::Activated {
        activation: ActivationSpec {
            access: ActivationAccess::CyclingHand,
            timing: ActivationTiming::Priority,
            cost: base_cost(mana, false, false),
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        },
    })
}

fn channel_hand_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
) -> LoweringResult<ActivationAccess> {
    if ctx.schema_version < 6
        || ability.active_zone != "hand"
        || raw.get("zones") != Some(&json!(["hand"]))
        || raw.get("discard_source") != Some(&json!(true))
        || raw.get("tap_source") != Some(&json!(false))
        || raw.get("sacrifice_source") != Some(&json!(false))
        || raw.get("exile_source") != Some(&json!(false))
        || raw.get("mana_ability") != Some(&json!(false))
        || raw.get("sorcery_speed") != Some(&json!(false))
        || raw.get("builtin_semantic_key").and_then(Value::as_str) != Some(ability.key.as_str())
        || !mana_is_nonzero(mana)
        || ability.effects.is_empty()
    {
        return Err(LoweringError::native(
            "Channel hand activation requires schema-v6 hand discard and nonzero mana",
        ));
    }
    let mana_json = mana_cost_to_json(mana);
    let expected_cost = expected_cost_schema(
        &mana_json,
        &meta.cost_text,
        false,
        false,
        true,
        false,
        0,
        None,
        None,
        None,
        None,
        None,
        None,
    );
    if ability.cost_schema.as_ref() != Some(&expected_cost)
        || ability.target_schema.as_ref().unwrap_or(&Value::Null)
            != raw.get("target_schema").unwrap_or(&Value::Null)
    {
        return Err(LoweringError::native(
            "Channel activation price or targets differ from source declarations",
        ));
    }
    Ok(ActivationAccess::HandOwner)
}

fn crew_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
    descriptor: &Value,
) -> LoweringResult<(u32, ActivationRequirements)> {
    let map = descriptor.as_object().ok_or_else(|| {
        LoweringError::native("Crew activation requires its exact crew.v1 handler descriptor")
    })?;
    if ctx.schema_version < 6
        || ability.event != "activate"
        || ability.active_zone != "battlefield"
        || !ability.has_capability(CREW_CAPABILITY)
        || map.get("handler_id").and_then(Value::as_str) != Some(CREW)
        || !is_version_one(map.get("schema_version").unwrap_or(&Value::Null))
        || map.get("event").and_then(Value::as_str) != Some("activate")
    {
        return Err(LoweringError::native(
            "Crew activation requires schema-v6 battlefield authority",
        ));
    }
    let spec = map
        .get("ability")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("invalid Crew activation descriptor"))?;
    let threshold = exact_u32(
        spec.get("threshold").unwrap_or(&Value::Null),
        "Crew threshold",
    )?;
    if threshold == 0
        || raw.get("crew_threshold").and_then(Value::as_u64) != Some(u64::from(threshold))
        || raw.get("tap_source") != Some(&json!(false))
        || raw.get("sacrifice_source") != Some(&json!(false))
        || raw.get("mana_ability") != Some(&json!(false))
        || raw.get("sorcery_speed") != Some(&json!(false))
        || raw.get("life_payment") != Some(&json!(0))
        || raw.get("loyalty_delta").unwrap_or(&Value::Null) != &Value::Null
        || mana_is_nonzero(mana)
        || ability.target_schema.is_some()
        || raw.get("target_schema").unwrap_or(&Value::Null) != &Value::Null
        || ability.effects != [crew_effect()]
        || spec.get("ability_id").and_then(Value::as_str) != Some(meta.ability_id.as_str())
        || spec.get("line_index").and_then(Value::as_u64) != Some(u64::from(meta.line_index))
        || spec.get("oracle_line").and_then(Value::as_str) != Some(meta.oracle_line.as_str())
    {
        return Err(LoweringError::native(
            "Crew activation catalog, cost, or effect differs from its Crew spec",
        ));
    }
    let mut requirements = ActivationRequirements::default();
    if spec.get("once_each_turn") == Some(&json!(true)) {
        if !ability.has_capability(ONCE_PER_TURN_CAPABILITY) {
            return Err(LoweringError::native(
                "once-per-turn Crew activation lacks usage limit capability proof",
            ));
        }
        requirements.limit = Some(ActivationUseLimit::OncePerTurn);
    }
    Ok((threshold, requirements))
}

fn unearth_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
) -> LoweringResult<AbilityKind> {
    let map = descriptor.as_object().ok_or_else(|| {
        LoweringError::native("Unearth requires its closed fixed-mana v1 handler descriptor")
    })?;
    if ctx.schema_version < 6
        || ability.active_zone != "graveyard"
        || !ability.has_capability(UNEARTH_CAPABILITY)
        || map.get("handler_id").and_then(Value::as_str) != Some(UNEARTH)
        || !is_version_one(map.get("schema_version").unwrap_or(&Value::Null))
        || map.get("event").and_then(Value::as_str) != Some("activate")
        || map.get("requires_complete_card_program") != Some(&json!(true))
    {
        return Err(LoweringError::native(
            "Unearth activation requires schema-v6 graveyard authority",
        ));
    }
    let spec = map
        .get("ability")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("invalid Unearth activation descriptor"))?;
    let mana_value = spec
        .get("mana_cost")
        .ok_or_else(|| LoweringError::native("Unearth descriptor missing mana_cost"))?;
    let mana = parse_mana_cost(mana_value, false, "Unearth")?;
    let cost_text = exact_str(spec.get("cost_text").unwrap_or(&Value::Null), "Unearth cost_text")?;
    let expected_cost = expected_cost_schema(
        &mana_cost_to_json(mana),
        cost_text,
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
    if ability.cost_schema.as_ref() != Some(&expected_cost)
        || ability.effects != [json!({"op": "unearth", "action": "return"})]
    {
        return Err(LoweringError::native(
            "Unearth cost or effect differs from its verified descriptor",
        ));
    }
    Ok(AbilityKind::Activated {
        activation: ActivationSpec {
            access: ActivationAccess::GraveyardOwner,
            timing: ActivationTiming::Sorcery,
            cost: base_cost(mana, false, false),
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        },
    })
}

fn encore_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
) -> LoweringResult<AbilityKind> {
    let map = descriptor.as_object().ok_or_else(|| {
        LoweringError::native("Encore requires its closed fixed-mana v1 handler descriptor")
    })?;
    if ctx.schema_version < 6
        || ability.active_zone != "graveyard"
        || !ability.has_capability(ENCORE_CAPABILITY)
        || map.get("handler_id").and_then(Value::as_str) != Some(ENCORE)
        || !is_version_one(map.get("schema_version").unwrap_or(&Value::Null))
        || map.get("event").and_then(Value::as_str) != Some("activate")
        || map.get("requires_complete_card_program") != Some(&json!(true))
    {
        return Err(LoweringError::native(
            "Encore activation requires schema-v6 graveyard authority",
        ));
    }
    let spec = map
        .get("ability")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("invalid Encore activation descriptor"))?;
    let mana_value = spec
        .get("mana_cost")
        .ok_or_else(|| LoweringError::native("Encore descriptor missing mana_cost"))?;
    let mana = parse_mana_cost(mana_value, false, "Encore")?;
    let cost_text = exact_str(spec.get("cost_text").unwrap_or(&Value::Null), "Encore cost_text")?;
    let expected_cost = expected_cost_schema(
        &mana_cost_to_json(mana),
        cost_text,
        false,
        false,
        false,
        true,
        0,
        None,
        None,
        None,
        None,
        None,
        None,
    );
    if ability.cost_schema.as_ref() != Some(&expected_cost) || ability.effects.is_empty() {
        return Err(LoweringError::native(
            "Encore cost or effect differs from its verified descriptor",
        ));
    }
    Ok(AbilityKind::Activated {
        activation: ActivationSpec {
            access: ActivationAccess::GraveyardOwner,
            timing: ActivationTiming::Sorcery,
            cost: base_cost(mana, false, false),
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        },
    })
}

fn graveyard_copy_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    descriptor: &Value,
    mana: ManaCost,
) -> LoweringResult<AbilityKind> {
    let map = descriptor.as_object().ok_or_else(|| {
        LoweringError::native("Embalm/Eternalize requires its closed graveyard exile-copy carrier")
    })?;
    let keyword = map.get("keyword").and_then(Value::as_str);
    if ctx.schema_version < 6
        || ability.active_zone != "graveyard"
        || !ability.has_capability(GRAVEYARD_COPY_CAPABILITY)
        || map.get("handler_id").and_then(Value::as_str) != Some(GRAVEYARD_COPY)
        || !is_version_one(map.get("schema_version").unwrap_or(&Value::Null))
        || map.get("event").and_then(Value::as_str) != Some("activate")
        || map.get("requires_complete_card_program") != Some(&json!(true))
        || !matches!(keyword, Some("embalm" | "eternalize"))
        || raw.get("zones") != Some(&json!(["graveyard"]))
        || raw.get("exile_source") != Some(&json!(true))
        || raw.get("sorcery_speed") != Some(&json!(true))
        || raw.get("tap_source") != Some(&json!(false))
        || raw.get("sacrifice_source") != Some(&json!(false))
        || raw.get("discard_source") != Some(&json!(false))
        || raw.get("mana_ability") != Some(&json!(false))
        || ability.effects.is_empty()
    {
        return Err(LoweringError::native(
            "Embalm/Eternalize requires its closed graveyard exile-copy carrier",
        ));
    }
    Ok(AbilityKind::Activated {
        activation: ActivationSpec {
            access: ActivationAccess::GraveyardOwner,
            timing: ActivationTiming::Sorcery,
            cost: base_cost(mana, false, false),
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        },
    })
}

fn try_non_battlefield_access(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.active_zone == "hand" && ctx.schema_version >= 4 {
        let has_cycling = ability
            .handlers
            .iter()
            .any(|row| handler_id(row) == Some(CYCLING));
        if has_cycling || ctx.schema_version < 6 {
            return lower_cycling(ctx, ability).map(Some);
        }
        if ability.handlers.len() == 1 && handler_id(&ability.handlers[0]) == Some(CATALOG) {
            let catalog = &ability.handlers[0];
            let raw = catalog
                .get("ability")
                .and_then(Value::as_object)
                .ok_or_else(|| LoweringError::native("malformed Channel activation catalog"))?;
            let meta = extract_metadata(ctx, ability, raw)?;
            let mana = parse_mana_cost(
                raw.get("mana")
                    .ok_or_else(|| LoweringError::native("Channel catalog missing mana"))?,
                true,
                "Channel mana",
            )?;
            let flags = parse_flags(raw)?;
            let mut expected = expected_catalog_map(&meta, &mana_cost_to_json(mana), flags, raw);
            expected.insert("zones".into(), json!(["hand"]));
            expected.insert("discard_source".into(), json!(true));
            if catalog != &catalog_envelope(Value::Object(expected)) {
                return Err(LoweringError::native(
                    "Channel activation catalog retains an unported field",
                ));
            }
            let access = channel_hand_activation(ctx, ability, raw, &meta, mana)?;
            return Ok(Some(AbilityKind::Activated {
                activation: ActivationSpec {
                    access,
                    timing: ActivationTiming::Priority,
                    cost: base_cost(mana, false, false),
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            }));
        }
        return lower_cycling(ctx, ability).map(Some);
    }

    if ability.active_zone == "graveyard" && ctx.schema_version >= 6 {
        let catalogs: Vec<&Value> = ability
            .handlers
            .iter()
            .filter(|h| handler_id(h) == Some(CATALOG))
            .collect();
        let authorities: Vec<&Value> = ability
            .handlers
            .iter()
            .filter(|h| handler_id(h) != Some(CATALOG))
            .collect();
        if catalogs.is_empty() && authorities.len() == 1 {
            match handler_id(authorities[0]) {
                Some(UNEARTH) => return unearth_activation(ctx, ability, authorities[0]).map(Some),
                Some(ENCORE) => return encore_activation(ctx, ability, authorities[0]).map(Some),
                _ => {}
            }
        }
        if catalogs.len() == 1
            && authorities.len() == 1
            && handler_id(authorities[0]) == Some(GRAVEYARD_COPY)
        {
            let catalog = catalogs[0];
            let raw = catalog
                .get("ability")
                .and_then(Value::as_object)
                .ok_or_else(|| {
                    LoweringError::native("malformed graveyard copy activation catalog operands")
                })?;
            let meta = extract_metadata(ctx, ability, raw)?;
            let mana = parse_mana_cost(
                raw.get("mana").ok_or_else(|| {
                    LoweringError::native("graveyard copy catalog missing mana")
                })?,
                true,
                "graveyard copy mana",
            )?;
            let flags = parse_flags(raw)?;
            let mut expected = expected_catalog_map(&meta, &mana_cost_to_json(mana), flags, raw);
            expected.insert("zones".into(), json!(["graveyard"]));
            expected.insert("exile_source".into(), json!(true));
            if catalog != &catalog_envelope(Value::Object(expected)) {
                return Err(LoweringError::native(
                    "Embalm/Eternalize catalog retains an unported field",
                ));
            }
            return graveyard_copy_activation(ctx, ability, raw, authorities[0], mana).map(Some);
        }
    }

    if ability.active_zone == "exile" {
        return Err(LoweringError::native(
            "exile-zone activation lacks a closed native owner-zone authority",
        ));
    }

    Ok(None)
}

/// Emit the legacy fixed tap-for-one carrier for an intrinsic mana color.
pub fn fixed_one_mana(color: ManaColor) -> AbilityKind {
    let mut bundle = [0u32; 6];
    bundle[color.index()] = 1;
    AbilityKind::Activated {
        activation: ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: base_cost(zero_mana(), true, false),
            result: ActivationResult::Mana(ManaOutput::FixedBundle(bundle)),
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        },
    }
}

/// Lower selected object activation costs (sacrifice/discard/exile/tap) for a schema-v5+ activation.
pub fn lower_object_costs(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<CostSpec>> {
    if ctx.schema_version < 5 || ability.event != "activate" {
        return Ok(None);
    }
    let catalogs: Vec<&Map<String, Value>> = ability
        .handlers
        .iter()
        .filter(|h| handler_id(h) == Some(CATALOG))
        .filter_map(|h| h.get("ability").and_then(Value::as_object))
        .collect();
    if catalogs.len() != 1 {
        return Err(LoweringError::native(
            "selected activation costs require the unique pinned catalog",
        ));
    }
    selected_object_payment(ability, catalogs[0].get("choices"), ctx.schema_version)
}

/// Lower a checked activation into `artifacts::AbilityKind::Activated`.
pub fn lower_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "activate" {
        return Ok(None);
    }
    if let Some(non_bf) = try_non_battlefield_access(ctx, ability)? {
        return Ok(Some(non_bf));
    }
    let graveyard = ctx.schema_version >= 5 && ability.active_zone == "graveyard";
    if (!graveyard && ability.active_zone != "battlefield")
        || ability.destination.is_some()
        || ability.trigger_limit.is_some()
        || ability.event_condition.is_some()
    {
        return Err(LoweringError::native(
            "activation requires the ordinary battlefield window",
        ));
    }

    let catalogs: Vec<&Value> = ability
        .handlers
        .iter()
        .filter(|h| handler_id(h) == Some(CATALOG))
        .collect();
    let authorities: Vec<&Value> = ability
        .handlers
        .iter()
        .filter(|h| handler_id(h) != Some(CATALOG))
        .collect();

    // Standalone Crew ability without pinned catalog wrapper.
    if catalogs.is_empty()
        && ctx.schema_version >= 6
        && authorities.len() == 1
        && handler_id(authorities[0]) == Some(CREW)
    {
        let spec = authorities[0]
            .get("ability")
            .and_then(Value::as_object)
            .ok_or_else(|| LoweringError::native("invalid standalone Crew descriptor"))?;
        let meta = SourceMeta {
            ability_id: exact_str(spec.get("ability_id").unwrap_or(&Value::Null), "ability_id")?
                .to_string(),
            line_index: exact_u32(spec.get("line_index").unwrap_or(&Value::Null), "line_index")?,
            oracle_line: exact_str(
                spec.get("oracle_line").unwrap_or(&Value::Null),
                "oracle_line",
            )?
            .to_string(),
            cost_text: String::new(),
            effect_text: String::new(),
        };
        let mut synthetic_raw = Map::new();
        synthetic_raw.insert(
            "crew_threshold".into(),
            spec.get("threshold").cloned().unwrap_or(Value::Null),
        );
        synthetic_raw.insert("tap_source".into(), json!(false));
        synthetic_raw.insert("sacrifice_source".into(), json!(false));
        synthetic_raw.insert("mana_ability".into(), json!(false));
        synthetic_raw.insert("sorcery_speed".into(), json!(false));
        synthetic_raw.insert("life_payment".into(), json!(0));
        synthetic_raw.insert("loyalty_delta".into(), Value::Null);
        synthetic_raw.insert("target_schema".into(), Value::Null);
        let (threshold, requirements) =
            crew_activation(ctx, ability, &synthetic_raw, &meta, zero_mana(), authorities[0])?;
        let activation = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                crew_power: Some(threshold),
                ..base_cost(zero_mana(), false, false)
            },
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements,
        };
        activation
            .validate(None)
            .map_err(LoweringError::native)?;
        return Ok(Some(AbilityKind::Activated { activation }));
    }

    if catalogs.len() != 1 {
        return Err(LoweringError::native(
            "activation must have a unique pinned catalog entry",
        ));
    }
    let catalog = catalogs[0];
    let raw = catalog
        .get("ability")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("malformed activation catalog operands"))?;
    let meta = extract_metadata(ctx, ability, raw)?;
    let mana = parse_mana_cost(
        raw.get("mana")
            .ok_or_else(|| LoweringError::native("activation catalog missing mana"))?,
        true,
        "activation mana",
    )?;
    let flags = parse_flags(raw)?;
    let mana_json = mana_cost_to_json(mana);
    let mut expected = expected_catalog_map(&meta, &mana_json, flags, raw);

    // Reconfigure pair (schema-v6).
    if ctx.schema_version >= 6 && ability.has_capability(RECONFIGURE_CAPABILITY) {
        let attachment = reconfigure_activation(ctx, ability, raw, &meta, mana)?;
        let mut expected_reconfig = expected;
        if raw.get("reconfigure") == Some(&json!(true)) {
            expected_reconfig.insert("reconfigure".into(), json!(true));
        }
        if !authorities.is_empty() || catalog != &catalog_envelope(Value::Object(expected_reconfig))
        {
            return Err(LoweringError::native(
                "Reconfigure activation catalog retains an unported field or handler",
            ));
        }
        let activation = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Sorcery,
            cost: base_cost(mana, flags.tap_source, flags.sacrifice_source),
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements {
                attachment: Some(attachment),
                ..ActivationRequirements::default()
            },
        };
        activation
            .validate(None)
            .map_err(LoweringError::native)?;
        return Ok(Some(AbilityKind::Activated { activation }));
    }

    // Catalog-wrapped Crew activation (schema-v6).
    if ctx.schema_version >= 6
        && authorities.len() == 1
        && handler_id(authorities[0]) == Some(CREW)
    {
        let (threshold, requirements) =
            crew_activation(ctx, ability, raw, &meta, mana, authorities[0])?;
        expected.insert("crew_threshold".into(), json!(threshold));
        if requirements.limit.is_some() {
            expected.insert(
                "activation_limit".into(),
                raw.get("activation_limit").cloned().unwrap_or(Value::Null),
            );
        }
        if catalog != &catalog_envelope(Value::Object(expected)) {
            return Err(LoweringError::native(
                "Crew activation catalog retains an unported field",
            ));
        }
        let activation = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                crew_power: Some(threshold),
                ..base_cost(mana, false, false)
            },
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements,
        };
        activation
            .validate(None)
            .map_err(LoweringError::native)?;
        return Ok(Some(AbilityKind::Activated { activation }));
    }

    let life_payment = checked_life_payment(ctx, ability, raw)?;
    if life_payment > 0 {
        expected.insert("life_payment".into(), json!(life_payment));
    }

    let loyalty_delta = loyalty_activation(ctx, ability, raw, mana)?;
    if let Some(delta) = loyalty_delta {
        expected.insert("loyalty_delta".into(), json!(delta));
    }

    let mut access = ActivationAccess::BattlefieldController;
    let mut supplemental: Option<CostSpec> = None;
    let mut chosen_output: Option<ManaOutput> = None;
    let mut requirements = ActivationRequirements::default();

    if ctx.schema_version >= 5 {
        if graveyard {
            if authorities.len() != 1 {
                return Err(LoweringError::native(
                    "graveyard activation requires its unique self-return authority",
                ));
            }
            access = own_graveyard_return(ability, authorities[0], raw, mana)?;
            expected.insert("zones".into(), json!(["graveyard"]));
        }

        supplemental = selected_object_payment(ability, raw.get("choices"), ctx.schema_version)?;
        if supplemental.is_some() {
            expected.insert("choices".into(), raw["choices"].clone());
        }

        if let Some(raw_counter) = raw.get("source_counter_removal_cost") {
            if let Some(counter) = source_counter_cost(ctx, ability, raw_counter)? {
                requirements.source_counter = Some(counter);
                expected.insert("source_counter_removal_cost".into(), raw_counter.clone());
            }
        }

        if let Some(raw_conditions) = raw.get("activation_conditions") {
            let cond_list = raw_conditions.as_array().ok_or_else(|| {
                LoweringError::native("activation_conditions must be a JSON array")
            })?;
            if !cond_list.is_empty() {
                if cond_list.len() != 1 {
                    return Err(LoweringError::native(
                        "activation needs one exact shared public condition",
                    ));
                }
                let condition = lower_public_condition(&cond_list[0], ctx.schema_version)?;
                requirements.condition = Some(condition);
                expected.insert("activation_conditions".into(), raw_conditions.clone());
            }
        }

        if let Some(raw_limit) = raw.get("activation_limit") {
            if let Some(limit) = activation_limit_value(ctx, ability, raw_limit)? {
                requirements.limit = Some(limit);
                expected.insert("activation_limit".into(), raw_limit.clone());
            }
        }

        if let Some(raw_options) = raw.get("mana_cost_options").filter(|v| !v.is_null()) {
            let options = price_options(ctx, ability, raw_options, raw.get("complex_symbols"), mana)?;
            if !options.is_empty() {
                requirements.price_options = options;
                expected.insert("mana_cost_options".into(), raw_options.clone());
                expected.insert(
                    "complex_symbols".into(),
                    raw.get("complex_symbols").cloned().unwrap_or(json!([])),
                );
            }
        }

        if raw
            .get("dynamic_mana_output")
            .is_some_and(|v| !v.is_null())
        {
            if !flags.mana_ability || authorities.len() != 1 {
                return Err(LoweringError::native(
                    "dynamic mana needs one exact activated production authority",
                ));
            }
            let output = if ctx.schema_version >= 6
                && handler_id(authorities[0]) == Some(PUBLIC_QUANTITY)
            {
                public_quantity_mana(ctx, ability, authorities[0], raw, &meta, mana)?
            } else {
                source_chosen_color(ability, authorities[0], raw, &meta, mana)?
            };
            chosen_output = Some(output);
            expected.insert(
                "dynamic_mana_output".into(),
                raw["dynamic_mana_output"].clone(),
            );
        }

        if (!requirements.is_empty() || supplemental.is_some())
            && (graveyard || flags.mana_ability)
        {
            return Err(LoweringError::native(
                "this activation's checked conditions or selected prices require a battlefield stack ability",
            ));
        }
    }

    if let Some(search) = raw.get("library_search_types") {
        if search != &json!([]) {
            if ctx.schema_version < 4
                || search != &json!(["basic land"])
                || flags.mana_ability
                || flags.sorcery_speed
                || (ctx.schema_version < 5 && !flags.tap_source)
                || !flags.sacrifice_source
                || ability.target_schema.is_some()
                || ability.effects.len() != 1
                || !is_fixed_basic_land_search(&ability.effects[0], ctx.schema_version)
            {
                return Err(LoweringError::native(
                    "the activation's exact typed basic-land search body was not corroborated",
                ));
            }
            expected.insert("library_search_types".into(), search.clone());
        }
    }

    let expected_catalog = catalog_envelope(Value::Object(expected));
    if catalog != &expected_catalog {
        // Check if this is a mismatched restricted Equip carrier before falling back.
        if raw.get("builtin_semantic_key").and_then(Value::as_str) == Some("builtin:equip")
            && ctx.schema_version >= 6
            && raw
                .get("target_schema")
                .and_then(Value::as_object)
                .and_then(|schema| schema.get("supertypes_any"))
                == Some(&json!(["legendary"]))
        {
            return Err(LoweringError::upstream(
                "Restricted Equip activation differs from its verified upstream declaration",
            ));
        }
        return Err(LoweringError::native(
            "activation catalog retains an unported condition, payment or handler field",
        ));
    }

    let cost = ActivationCost {
        mana,
        tap_source: flags.tap_source,
        sacrifice_source: flags.sacrifice_source,
        life_payment,
        loyalty_delta,
        crew_power: None,
    };

    let spend_restriction = match raw.get("mana_spend_restriction").filter(|v| !v.is_null()) {
        None => None,
        Some(value) => {
            if ctx.schema_version < 4
                || value.as_str() != Some("creature_spell_only")
                || !flags.mana_ability
                || !ability.has_capability(RESTRICTED_MANA_CAPABILITY)
            {
                return Err(LoweringError::native(
                    "mana restriction lacks its exact V4 creature-only producer proof",
                ));
            }
            Some(ManaSpendRestriction::CreatureSpellOnly)
        }
    };

    // Canonical Equip (including restricted-Equip verification).
    if canonical_equip(ctx, ability, catalog, &expected_catalog, raw, &meta, flags, mana)? {
        if ability.handlers.len() != 1
            || !requirements.is_empty()
            || supplemental.is_some()
            || life_payment > 0
            || loyalty_delta.is_some()
        {
            return Err(LoweringError::native(
                "Equip source carries an unported activation handler",
            ));
        }
        let activation = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Sorcery,
            cost,
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        };
        activation
            .validate(None)
            .map_err(LoweringError::native)?;
        return Ok(Some(AbilityKind::Activated { activation }));
    }

    // Granted Equip activation (schema-v6).
    if ctx.schema_version >= 6 {
        if let Some(face) = ctx.face {
            if ability
                .ability_id
                .starts_with(&format!("ability:granted:{}:", face.face_id))
                && GRANTED_EQUIP_CAPABILITIES
                    .iter()
                    .all(|cap| ability.has_capability(cap))
            {
                if ability.handlers.len() != 1
                    || !requirements.is_empty()
                    || supplemental.is_some()
                    || life_payment > 0
                    || loyalty_delta.is_some()
                {
                    return Err(LoweringError::native(
                        "Granted Equip source carries an unported activation handler or requirement",
                    ));
                }
                let attachment = granted_equip_activation(ctx, ability, raw, &meta, mana)?;
                let activation = ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Sorcery,
                    cost,
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements {
                        attachment: Some(attachment),
                        ..ActivationRequirements::default()
                    },
                };
                activation
                    .validate(None)
                    .map_err(LoweringError::native)?;
                return Ok(Some(AbilityKind::Activated { activation }));
            }
        }
    }

    let has_price_options = !requirements.price_options.is_empty();
    let limit_wire = requirements.limit.map(|limit| match limit {
        ActivationUseLimit::OncePerTurn => "once_per_turn",
    });
    let expected_cost = expected_cost_schema(
        &mana_json,
        &meta.cost_text,
        flags.tap_source,
        flags.sacrifice_source,
        false,
        false,
        life_payment,
        loyalty_delta,
        raw.get("source_counter_removal_cost"),
        if supplemental.is_some() {
            ability
                .cost_schema
                .as_ref()
                .and_then(|schema| schema.get("choices"))
        } else {
            None
        },
        if has_price_options {
            raw.get("complex_symbols")
        } else {
            None
        },
        if has_price_options {
            raw.get("mana_cost_options")
        } else {
            None
        },
        limit_wire,
    );
    if raw.get("builtin_semantic_key").and_then(Value::as_str) != Some(ability.key.as_str())
        || ability.cost_schema.as_ref() != Some(&expected_cost)
        || ability.target_schema.as_ref().unwrap_or(&Value::Null)
            != raw.get("target_schema").unwrap_or(&Value::Null)
        || (flags.sorcery_speed && loyalty_delta.is_none())
    {
        return Err(LoweringError::native(
            "activation price, targets or timing differ from source declarations",
        ));
    }

    if flags.mana_ability {
        if authorities.len() != 1
            || !flags.tap_source
            || flags.sacrifice_source
            || !ability.effects.is_empty()
            || ability.target_schema.is_some()
        {
            return Err(LoweringError::native(
                "the admitted mana source requires a closed tap price and no result rider",
            ));
        }
        let (output, self_damage) = match chosen_output {
            Some(output) => (output, None),
            None => lower_mana_result(ctx, ability, authorities[0], raw, &meta, mana, life_payment)?,
        };
        let is_dynamic_quantity =
            ctx.schema_version >= 6 && matches!(output, ManaOutput::Quantity { .. });
        if mana_is_nonzero(mana) && !is_dynamic_quantity {
            if ctx.schema_version < 3 {
                return Err(LoweringError::native(
                    "priced mana requires the current native bundle version",
                ));
            }
            validate_priced_mana_input(cost, &output)
                .map_err(|err| LoweringError::native(err.to_string()))?;
        }
        if spend_restriction.is_some()
            && !is_dynamic_quantity
            && (mana_is_nonzero(mana)
                || !matches!(
                    &output,
                    ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors))
                        if colors.as_slice() == &ManaColor::ALL[..5]
                ))
        {
            return Err(LoweringError::native(
                "restricted tap requires a wholly fixed five-color output domain",
            ));
        }
        let mana_requirements = ActivationRequirements {
            mana_self_damage: self_damage,
            ..ActivationRequirements::default()
        };
        let activation = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost,
            result: ActivationResult::Mana(output),
            spend_restriction,
            requirements: mana_requirements,
        };
        activation
            .validate(None)
            .map_err(LoweringError::native)?;
        return Ok(Some(AbilityKind::Activated { activation }));
    }

    if access != ActivationAccess::BattlefieldController {
        let activation = ActivationSpec {
            access,
            timing: ActivationTiming::Priority,
            cost,
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        };
        activation
            .validate(None)
            .map_err(LoweringError::native)?;
        return Ok(Some(AbilityKind::Activated { activation }));
    }

    if loyalty_delta.is_some() {
        if ability.handlers.len() != 1
            || raw.get("fixed_mana_outputs") != Some(&json!([]))
            || raw.get("color_set_mana_output") != Some(&Value::Null)
        {
            return Err(LoweringError::native(
                "loyalty activation carries an unported handler or mana output",
            ));
        }
        let activation = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Sorcery,
            cost,
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements,
        };
        activation
            .validate(supplemental.as_ref())
            .map_err(LoweringError::native)?;
        return Ok(Some(AbilityKind::Activated { activation }));
    }

    if ability.handlers.len() != 1
        || raw.get("fixed_mana_outputs") != Some(&json!([]))
        || raw.get("color_set_mana_output") != Some(&Value::Null)
        || (!flags.tap_source
            && !flags.sacrifice_source
            && !mana_is_nonzero(mana)
            && life_payment == 0
            && supplemental.is_none()
            && requirements.source_counter.is_none()
            && !has_price_options)
        || ability.effects.is_empty()
    {
        return Err(LoweringError::native(
            "ordinary activation requires an admitted paid price and ordered result",
        ));
    }

    let activation = ActivationSpec {
        access: ActivationAccess::BattlefieldController,
        timing: ActivationTiming::Priority,
        cost,
        result: ActivationResult::Stack,
        spend_restriction: None,
        requirements,
    };
    activation
        .validate(supplemental.as_ref())
        .map_err(LoweringError::native)?;
    Ok(Some(AbilityKind::Activated { activation }))
}

/// Return the canonical target and effect payload for an admitted Equip activation.
pub fn equip_payload(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<(Vec<TargetRequirement>, Vec<Operation>)>> {
    if ability.handlers.len() != 1 {
        return Ok(None);
    }
    let Some(raw) = ability.handlers[0].get("ability").and_then(Value::as_object) else {
        return Ok(None);
    };
    if raw.get("builtin_semantic_key").and_then(Value::as_str) != Some("builtin:equip") {
        return Ok(None);
    }
    let Some(AbilityKind::Activated { activation }) = lower_activation(ctx, ability)? else {
        return Err(LoweringError::native("unsupported Equip activation carrier"));
    };
    if activation.timing != ActivationTiming::Sorcery {
        return Err(LoweringError::native("unsupported Equip activation carrier"));
    }
    let target_schema = equip_target_schema();
    let targets = lower_targets(ctx, &target_schema)?;
    Ok(Some((targets, vec![Operation::AttachSource { target: 0 }])))
}
