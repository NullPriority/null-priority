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
use super::costs::{checked_mana_vector, parse_printed_mana_cost};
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
use crate::game::artifacts::quantity::{
    ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction, ZoneScope,
};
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
const TWICE_PER_TURN_CAPABILITY: &str = "activation.usage.twice_per_turn";
const MANA_COST_OPTIONS_CAPABILITY: &str = "activation.mana_cost.fixed_complex";
const FIXED_MANA_RESULT_CAPABILITY: &str = "mana.activated.fixed_result";
const FIXED_MANA_OUTPUT_CAPABILITY: &str = "mana.activated.fixed_output";
const PUBLIC_QUANTITY_MANA_CAPABILITY: &str = "mana.production.public_quantity";
const CONTROLLED_LAND_SUBTYPE_PAIR_CAPABILITY: &str = "mana.production.controlled_land_subtype_pair";
const CONTROLLED_CREATURE_THRESHOLD_CAPABILITY: &str =
    "mana.production.controlled_creature_threshold";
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

const COLOR_KEYS: &[(&str, ManaColor)] = &[
    ("W", ManaColor::White),
    ("U", ManaColor::Blue),
    ("B", ManaColor::Black),
    ("R", ManaColor::Red),
    ("G", ManaColor::Green),
    ("C", ManaColor::Colorless),
];

const TWO_COLOR_HYBRIDS: &[&str] = &[
    "W/U", "W/B", "U/B", "U/R", "B/R", "B/G", "R/G", "R/W", "G/W", "G/U",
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
    require_another: bool,
    min_count: u16,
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
        require_another: false,
        min_count: 1,
    },
    SelectedCostRow {
        ir_kind: "discard_one",
        operation: SelectedOperation::Discard,
        access: PayerAccess::OwnHand,
        zone: "hand",
        payer_field: "owner",
        capability: SELECTED_ZONE_CHANGE_CAPABILITY,
        require_another: false,
        min_count: 1,
    },
    SelectedCostRow {
        ir_kind: "discard_multiple",
        operation: SelectedOperation::Discard,
        access: PayerAccess::OwnHand,
        zone: "hand",
        payer_field: "owner",
        capability: SELECTED_ZONE_CHANGE_CAPABILITY,
        require_another: false,
        min_count: 2,
    },
    SelectedCostRow {
        ir_kind: "exile_one_from_graveyard",
        operation: SelectedOperation::Exile,
        access: PayerAccess::OwnGraveyard,
        zone: "graveyard",
        payer_field: "owner",
        capability: SELECTED_ZONE_CHANGE_CAPABILITY,
        require_another: false,
        min_count: 1,
    },
    SelectedCostRow {
        ir_kind: "tap",
        operation: SelectedOperation::Tap,
        access: PayerAccess::ControlledBattlefield,
        zone: "battlefield",
        payer_field: "controller",
        capability: SELECTED_TAP_CAPABILITY,
        require_another: false,
        min_count: 1,
    },
    SelectedCostRow {
        ir_kind: "tap_other",
        operation: SelectedOperation::Tap,
        access: PayerAccess::ControlledBattlefield,
        zone: "battlefield",
        payer_field: "controller",
        capability: SELECTED_TAP_CAPABILITY,
        require_another: true,
        min_count: 1,
    },
    SelectedCostRow {
        ir_kind: "tap_multiple",
        operation: SelectedOperation::Tap,
        access: PayerAccess::ControlledBattlefield,
        zone: "battlefield",
        payer_field: "controller",
        capability: SELECTED_TAP_CAPABILITY,
        require_another: false,
        min_count: 2,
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
    // Older schema-v1 catalogs include `source_counter_removal_cost: null` explicitly;
    // oracle-ir-v1301 omits it when absent (keeping it on `costs` instead).
    if raw.contains_key("source_counter_removal_cost") {
        expected.insert("source_counter_removal_cost".into(), Value::Null);
    }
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

fn partition_handlers(ability: &AbilityIR) -> (Vec<&Value>, Vec<&Value>) {
    let mut catalogs = Vec::new();
    let mut authorities = Vec::new();
    for handler in &ability.handlers {
        if handler_id(handler) == Some(CATALOG) {
            catalogs.push(handler);
        } else {
            authorities.push(handler);
        }
    }
    (catalogs, authorities)
}

fn parse_handler_envelope<'a>(
    descriptor: &'a Value,
    expected_id: &str,
    expected_version: u64,
    require_complete: Option<bool>,
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let map = descriptor
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} descriptor must be a JSON object")))?;
    let expected_len = if require_complete.is_some() { 5 } else { 4 };
    if map.len() != expected_len
        || map.get("handler_id").and_then(Value::as_str) != Some(expected_id)
        || map.get("schema_version").and_then(Value::as_u64) != Some(expected_version)
        || map.get("event").and_then(Value::as_str) != Some("activate")
        || require_complete
            .is_some_and(|expected| map.get("requires_complete_card_program") != Some(&json!(expected)))
    {
        return Err(LoweringError::native(format!(
            "{label} requires its closed v{expected_version} handler envelope"
        )));
    }
    map.get("ability")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native(format!("{label} descriptor missing ability body")))
}

fn parse_catalog_context<'a>(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    catalog: &'a Value,
    label: &str,
) -> LoweringResult<(
    &'a Map<String, Value>,
    SourceMeta,
    ManaCost,
    ActivationFlags,
    Map<String, Value>,
)> {
    let raw = catalog
        .get("ability")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native(format!("malformed {label} catalog operands")))?;
    let meta = extract_metadata(ctx, ability, raw)?;
    let mana = checked_mana_vector(
        raw.get("mana")
            .ok_or_else(|| LoweringError::native(format!("{label} catalog missing mana")))?,
        true,
        &format!("{label} mana"),
    )?;
    let flags = parse_flags(raw)?;
    let expected = expected_catalog_map(&meta, &mana_cost_to_json(mana), flags, raw);
    Ok((raw, meta, mana, flags, expected))
}

fn require_ordinary_cost_text(cost_text: &str, expected: ManaCost, label: &str) -> LoweringResult<()> {
    let (parsed, complex) = parse_printed_mana_cost(Some(cost_text))?;
    if !complex.is_empty() || parsed != expected {
        return Err(LoweringError::native(format!(
            "{label} mana vector does not match its cost text {cost_text:?}"
        )));
    }
    Ok(())
}

fn stack_activation(
    access: ActivationAccess,
    timing: ActivationTiming,
    cost: ActivationCost,
    requirements: ActivationRequirements,
    supplemental: Option<&CostSpec>,
) -> LoweringResult<AbilityKind> {
    let activation = ActivationSpec {
        access,
        timing,
        cost,
        result: ActivationResult::Stack,
        spend_restriction: None,
        requirements,
    };
    activation
        .validate(supplemental)
        .map_err(LoweringError::native)?;
    Ok(AbilityKind::Activated { activation })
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
            .and_then(|v| checked_mana_vector(v, true, "attachment mana").ok())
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
        .and_then(|v| checked_mana_vector(v, true, "restricted Equip mana").ok())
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
    if ctx.schema_version < 6
        || !ability.has_capability(FIXED_MANA_RESULT_CAPABILITY)
        || !ability.has_capability(FIXED_MANA_OUTPUT_CAPABILITY)
    {
        return Err(LoweringError::native(
            "mana self-damage requires schema-v6 fixed-result v2 authority",
        ));
    }
    let spec = parse_handler_envelope(descriptor, FIXED_RESULT, 2, None, "mana self-damage")?;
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
    let spec_mana_cost = checked_mana_vector(spec_mana, true, "mana self-damage mana_cost")?;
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

#[allow(clippy::too_many_arguments)]
fn lower_mana_result(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
    tap_source: bool,
    sacrifice_source: bool,
    life_payment: u32,
) -> LoweringResult<(ManaOutput, Option<u32>)> {
    let tag = handler_id(descriptor);
    if tag == Some(FIXED_RESULT) {
        if !tap_source || sacrifice_source {
            return Err(LoweringError::native(
                "mana self-damage requires a tap-only non-sacrifice cost",
            ));
        }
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
    body.insert("tap_source".into(), json!(tap_source));
    body.insert("sacrifice_source".into(), json!(sacrifice_source));
    body.insert("life_payment".into(), json!(life_payment));

    match tag {
        Some(FIXED) => {
            let raw_modes = raw.get("fixed_mana_outputs").ok_or_else(|| {
                LoweringError::native("fixed mana provider has no declared output modes")
            })?;
            let output = lower_fixed_modes(raw_modes)?;
            let is_tap_sacrifice_five = tap_source
                && sacrifice_source
                && !mana_is_nonzero(mana)
                && raw
                    .get("mana_spend_restriction")
                    .is_none_or(Value::is_null)
                && matches!(
                    &output,
                    ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors))
                        if colors.as_slice() == &ManaColor::ALL[..5]
                );
            if !tap_source || (sacrifice_source && !is_tap_sacrifice_five) {
                return Err(LoweringError::native(
                    "fixed mana output requires tap-only or unpriced five-color tap-and-sacrifice cost",
                ));
            }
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
            if !tap_source || sacrifice_source {
                return Err(LoweringError::native(
                    "commander identity mana requires a tap-only non-sacrifice cost",
                ));
            }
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
    if !ability.has_capability(CHOSEN_COLOR_CAPABILITY) {
        return Err(LoweringError::native(
            "chosen-color output has an unsupported stock authority",
        ));
    }
    let spec = parse_handler_envelope(descriptor, CHOSEN_COLOR, 1, None, "chosen-color")?;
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
    let cost_mana_parsed = checked_mana_vector(cost_mana, true, "chosen-color mana_cost")?;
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

fn parse_single_fixed_color(output: &Map<String, Value>, label: &str) -> LoweringResult<ManaColor> {
    let selection = output.get("selection").and_then(Value::as_str);
    if selection == Some("combination") {
        return Err(LoweringError::native(format!(
            "{label} selection \"combination\" has no ManaOutput::Combination variant"
        )));
    }
    if selection != Some("fixed") {
        return Err(LoweringError::native(format!(
            "{label} requires fixed single-color selection (ManaOutput has no ColorChoice variant)"
        )));
    }
    let colors = output
        .get("colors")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{label} missing colors array")))?;
    if colors.len() != 1 {
        return Err(LoweringError::native(format!(
            "{label} requires exactly one output color"
        )));
    }
    let sym = exact_str(&colors[0], "mana output color")?;
    COLOR_KEYS
        .iter()
        .find(|(code, _)| *code == sym)
        .map(|(_, color)| *color)
        .ok_or_else(|| LoweringError::native(format!("{label} has unsupported color {sym:?}")))
}

fn public_quantity_mana(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
) -> LoweringResult<ManaOutput> {
    if ctx.schema_version < 6 || !ability.has_capability(PUBLIC_QUANTITY_MANA_CAPABILITY) {
        return Err(LoweringError::native(
            "dynamic mana quantity requires schema-v6 public-quantity v1 authority",
        ));
    }
    let spec = parse_handler_envelope(
        descriptor,
        PUBLIC_QUANTITY,
        1,
        None,
        "public-quantity mana",
    )?;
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
    let cost_mana_parsed = checked_mana_vector(cost_mana, true, "public-quantity mana_cost")?;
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

    if let Some(restriction) = output.get("restriction").filter(|v| !v.is_null()) {
        if restriction.as_str() != Some("creature_spell_only")
            || !ability.has_capability(RESTRICTED_MANA_CAPABILITY)
        {
            return Err(LoweringError::native(format!(
                "dynamic mana spend restriction {restriction} is unsupported \
                 (artifacts::ManaSpendRestriction only admits \"creature_spell_only\")"
            )));
        }
    }
    if output.get("selection").and_then(Value::as_str) == Some("combination") {
        return Err(LoweringError::native(
            "dynamic mana selection \"combination\" has no ManaOutput::Combination variant",
        ));
    }

    let amount = output
        .get("amount")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("dynamic mana quantity missing amount object"))?;
    let mana_output = match amount.get("kind").and_then(Value::as_str) {
        Some("controlled_land_subtype_pair_mana") => {
            if !ability.has_capability(CONTROLLED_LAND_SUBTYPE_PAIR_CAPABILITY) {
                return Err(LoweringError::native(
                    "controlled_land_subtype_pair_mana lacks capability proof",
                ));
            }
            let raw_subtypes = amount
                .get("land_subtypes")
                .and_then(Value::as_array)
                .ok_or_else(|| {
                    LoweringError::native(
                        "controlled_land_subtype_pair_mana missing land_subtypes array",
                    )
                })?;
            if raw_subtypes.len() != 2 {
                return Err(LoweringError::native(
                    "controlled_land_subtype_pair_mana requires exactly two land subtypes",
                ));
            }
            let s0 = exact_str(&raw_subtypes[0], "land_subtypes[0]")?.to_ascii_lowercase();
            let s1 = exact_str(&raw_subtypes[1], "land_subtypes[1]")?.to_ascii_lowercase();
            let enhanced = exact_u32(
                amount.get("enhanced_amount").unwrap_or(&Value::Null),
                "enhanced_amount",
            )?;
            let color = parse_single_fixed_color(output, "controlled_land_subtype_pair_mana")?;
            let mut bundle = [0u32; 6];
            bundle[color.index()] = enhanced;
            ManaOutput::ControlledLandSubtypePair {
                subtypes: [s0, s1],
                output: bundle,
            }
        }
        Some("controlled_creature_threshold_mana") => {
            if !ability.has_capability(CONTROLLED_CREATURE_THRESHOLD_CAPABILITY) {
                return Err(LoweringError::native(
                    "controlled_creature_threshold_mana lacks capability proof",
                ));
            }
            let minimum_count = exact_u32(
                amount.get("minimum_creatures").unwrap_or(&Value::Null),
                "minimum_creatures",
            )?;
            let bundle = if let Some(raw_bundle) = amount.get("output").filter(|v| !v.is_null()) {
                parse_color_bundle(raw_bundle)?
            } else if let Some(raw_enhanced) =
                amount.get("enhanced_amount").filter(|v| !v.is_null())
            {
                let color =
                    parse_single_fixed_color(output, "controlled_creature_threshold_mana")?;
                let enhanced = exact_u32(raw_enhanced, "enhanced_amount")?;
                let mut out = [0u32; 6];
                out[color.index()] = enhanced;
                out
            } else {
                return Err(LoweringError::native(
                    "controlled_creature_threshold_mana missing explicit output bundle or enhanced_amount",
                ));
            };
            let predicate = match amount.get("predicate").filter(|v| !v.is_null()) {
                None => None,
                Some(raw_pred) => Some(lower_object_predicate_ext(
                    raw_pred,
                    Some(&[Zone::Battlefield]),
                    Some(ControllerRelation::ContextController),
                    Some(false),
                    ctx.schema_version,
                    true,
                    false,
                    false,
                )?),
            };
            ManaOutput::ControlledCreatureThreshold {
                minimum_count,
                output: bundle,
                predicate,
            }
        }
        Some("public_board_mana") => {
            let query_value = amount
                .get("quantity")
                .or_else(|| amount.get("query"))
                .ok_or_else(|| {
                    LoweringError::native(
                        "public_board_mana {fact, names} lacks a QueryQuantity representation for ManaOutput::PublicBoard",
                    )
                })?;
            let quantity = lower_public_query(query_value, ctx.schema_version)?;
            let color = parse_single_fixed_color(output, "public_board_mana")?;
            let per_unit = match amount.get("per_unit").filter(|v| !v.is_null()) {
                None => 1,
                Some(val) => exact_u32(val, "public_board_mana.per_unit")?,
            };
            ManaOutput::PublicBoard {
                quantity,
                color,
                per_unit,
            }
        }
        Some("opponents_attacked_this_turn") => {
            let color = parse_single_fixed_color(output, "opponents_attacked_this_turn")?;
            let per_opponent = match amount.get("per_opponent").filter(|v| !v.is_null()) {
                None => 1,
                Some(val) => exact_u32(val, "opponents_attacked_this_turn.per_opponent")?,
            };
            ManaOutput::OpponentsAttackedThisTurn {
                color,
                per_opponent,
            }
        }
        Some("public_query_effect_amount") => {
            let query_value = amount.get("quantity").ok_or_else(|| {
                LoweringError::native("public_query_effect_amount dynamic mana missing quantity")
            })?;
            let quantity = lower_public_query(query_value, ctx.schema_version)?;
            ManaOutput::Quantity { quantity }
        }
        _ if amount.contains_key("query") => {
            let quantity =
                lower_public_query(output.get("amount").expect("checked Some"), ctx.schema_version)?;
            ManaOutput::Quantity { quantity }
        }
        other => {
            let kind = other.unwrap_or("unknown");
            return Err(LoweringError::native(format!(
                "dynamic mana amount {kind:?} has no QueryQuantity representation in artifacts::ManaOutput"
            )));
        }
    };
    mana_output
        .validate()
        .map_err(LoweringError::native)?;
    Ok(mana_output)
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

fn push_activation_limit(
    requirements: &mut ActivationRequirements,
    limit: ActivationUseLimit,
) -> LoweringResult<()> {
    if requirements.limit.is_none() {
        requirements.limit = Some(limit);
    } else if requirements.limit != Some(limit) && !requirements.extra_limits.contains(&limit) {
        requirements.extra_limits.push(limit);
    }
    requirements
        .validate_limits()
        .map_err(|err| LoweringError::native(err.detail))
}

fn activation_limit_value(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw_limit: &Value,
) -> LoweringResult<Option<ActivationUseLimit>> {
    if raw_limit.is_null() {
        return Ok(None);
    }
    let limit = exact_str(raw_limit, "activation_limit")?;
    match limit {
        "once_per_turn" => {
            if ctx.schema_version < 6 || !ability.has_capability(ONCE_PER_TURN_CAPABILITY) {
                return Err(LoweringError::native(
                    "activation use limit \"once_per_turn\" requires schema-v6 capability proof",
                ));
            }
            Ok(Some(ActivationUseLimit::OncePerTurn))
        }
        "twice_per_turn" => {
            if ctx.schema_version < 6 || !ability.has_capability(TWICE_PER_TURN_CAPABILITY) {
                return Err(LoweringError::native(
                    "activation use limit \"twice_per_turn\" requires schema-v6 capability proof",
                ));
            }
            Ok(Some(ActivationUseLimit::TwicePerTurn))
        }
        "your_turn_only" => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "activation use limit \"your_turn_only\" requires schema-v6",
                ));
            }
            Ok(Some(ActivationUseLimit::YourTurnOnly))
        }
        "combat_only" => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "activation use limit \"combat_only\" requires schema-v6",
                ));
            }
            Ok(Some(ActivationUseLimit::CombatOnly))
        }
        "sorcery_timing" => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "activation use limit \"sorcery_timing\" requires schema-v6",
                ));
            }
            Ok(Some(ActivationUseLimit::SorceryTiming))
        }
        "once_per_object" | "exhaust_once" | "power_up_once" => {
            Err(LoweringError::native(format!(
                "activation_limit {limit:?} is not yet represented in artifacts::ActivationUseLimit"
            )))
        }
        other => Err(LoweringError::native(format!(
            "unsupported activation_limit {other:?}"
        ))),
    }
}

fn is_current_combat_condition(value: &Value) -> bool {
    let Some(map) = value.as_object() else {
        return false;
    };
    map.get("kind").and_then(Value::as_str) == Some("public_fact_at_least")
        && exact_u32(map.get("schema_version").unwrap_or(&Value::Null), "condition.schema_version")
            .ok()
            == Some(4)
        && map.get("fact").and_then(Value::as_str) == Some("current_combat")
        && is_version_one(map.get("amount").unwrap_or(&Value::Null))
        && map.get("fact_parameter").is_none_or(Value::is_null)
        && map.get("counter_name").is_none_or(Value::is_null)
        && map.get("predicate").is_none_or(Value::is_null)
        && map.get("quantity").is_none_or(Value::is_null)
}

fn lower_stock_activation_condition(
    ctx: &LoweringContext<'_>,
    cond_obj: &Map<String, Value>,
    requirements: &mut ActivationRequirements,
) -> LoweringResult<bool> {
    let has_base_keys = cond_obj.len() == 3
        && cond_obj.contains_key("kind")
        && cond_obj.contains_key("minimum")
        && cond_obj.contains_key("card_type");
    let has_query_keys = cond_obj.len() == 5
        && cond_obj.contains_key("kind")
        && cond_obj.contains_key("minimum")
        && cond_obj.contains_key("card_type")
        && cond_obj.contains_key("maximum")
        && cond_obj.contains_key("query");
    if !has_base_keys && !has_query_keys {
        return Ok(false);
    }
    let kind = exact_str(&cond_obj["kind"], "activation_conditions[].kind")?;
    let set_condition = |reqs: &mut ActivationRequirements, cond: PublicCondition| -> LoweringResult<()> {
        if reqs.condition.is_some() {
            return Err(LoweringError::native(
                "activation requires at most one PublicCondition in ActivationRequirements",
            ));
        }
        cond.validate()
            .map_err(|err| LoweringError::native(err.detail))?;
        reqs.condition = Some(cond);
        Ok(())
    };
    match kind {
        "controllers_turn"
            if has_base_keys && cond_obj["minimum"].is_null() && cond_obj["card_type"].is_null() =>
        {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "controllers_turn activation limit requires schema-v6",
                ));
            }
            push_activation_limit(requirements, ActivationUseLimit::YourTurnOnly)?;
            Ok(true)
        }
        "token_created_this_turn"
            if has_base_keys && cond_obj["minimum"].is_null() && cond_obj["card_type"].is_null() =>
        {
            set_condition(requirements, PublicCondition::ControllerCreatedTokenThisTurn)?;
            Ok(true)
        }
        "controls_three_same_named_lands"
            if has_base_keys && cond_obj["minimum"].is_null() && cond_obj["card_type"].is_null() =>
        {
            let predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Land],
                ..ObjectPredicate::default()
            };
            let quantity = QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate,
                reduction: QueryReduction::MaximumNameCount,
            };
            set_condition(
                requirements,
                PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity,
                    minimum: 3,
                },
            )?;
            Ok(true)
        }
        "controls_type" if has_base_keys => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "controls_type activation condition requires schema-v6",
                ));
            }
            let minimum = exact_i32(&cond_obj["minimum"], "controls_type.minimum")?;
            let type_name = exact_str(&cond_obj["card_type"], "controls_type.card_type")?;
            let card_type = card_type_from_name(type_name).ok_or_else(|| {
                LoweringError::native(format!(
                    "controls_type activation condition type {type_name:?} is unsupported"
                ))
            })?;
            let predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![card_type],
                ..ObjectPredicate::default()
            };
            let quantity = QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate,
                reduction: QueryReduction::Count,
            };
            set_condition(
                requirements,
                PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity,
                    minimum,
                },
            )?;
            Ok(true)
        }
        "graveyard_distinct_types" if has_base_keys && cond_obj["card_type"].is_null() => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "graveyard_distinct_types activation condition requires schema-v6",
                ));
            }
            let minimum = exact_i32(&cond_obj["minimum"], "graveyard_distinct_types.minimum")?;
            let quantity = QueryQuantity {
                domain: QueryDomain::Graveyard {
                    scope: ZoneScope::Controller,
                },
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::DistinctTypes,
            };
            set_condition(
                requirements,
                PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity,
                    minimum,
                },
            )?;
            Ok(true)
        }
        "public_query_count" if has_query_keys && cond_obj["card_type"].is_null() => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "public_query_count activation condition requires schema-v6",
                ));
            }
            if !cond_obj["maximum"].is_null() {
                return Err(LoweringError::native(
                    "public_query_count upper bound (maximum) is not yet represented in artifacts::PublicCondition",
                ));
            }
            let minimum = exact_i32(&cond_obj["minimum"], "public_query_count.minimum")?;
            let query_map = cond_obj["query"].as_object().ok_or_else(|| {
                LoweringError::native("public_query_count query must be a JSON object")
            })?;
            let zones = query_map
                .get("zones")
                .and_then(Value::as_array)
                .ok_or_else(|| LoweringError::native("public_query_count query missing zones"))?;
            if zones.len() != 1 {
                return Err(LoweringError::native(
                    "public_query_count requires exactly one zone",
                ));
            }
            let zone_name = exact_str(&zones[0], "public_query_count.query.zones[0]")?;
            let (domain, zone, controller) = match zone_name {
                "battlefield" => (
                    QueryDomain::Battlefield,
                    Zone::Battlefield,
                    ControllerRelation::ContextController,
                ),
                "graveyard" => (
                    QueryDomain::Graveyard {
                        scope: ZoneScope::Controller,
                    },
                    Zone::Graveyard,
                    ControllerRelation::Any,
                ),
                "hand" => (
                    QueryDomain::Hand {
                        scope: ZoneScope::Controller,
                    },
                    Zone::Hand,
                    ControllerRelation::Any,
                ),
                other => {
                    return Err(LoweringError::native(format!(
                        "public_query_count zone {other:?} is unsupported"
                    )));
                }
            };
            let predicate = lower_object_predicate_ext(
                &cond_obj["query"],
                Some(&[zone]),
                Some(controller),
                Some(false),
                ctx.schema_version,
                true,
                false,
                false,
            )?;
            let quantity = QueryQuantity {
                domain,
                predicate,
                reduction: QueryReduction::Count,
            };
            set_condition(
                requirements,
                PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity,
                    minimum,
                },
            )?;
            Ok(true)
        }
        other => Err(LoweringError::native(format!(
            "activation condition {other:?} is not yet represented in artifacts::PublicCondition or ActivationUseLimit"
        ))),
    }
}

fn lower_activation_conditions(
    ctx: &LoweringContext<'_>,
    cond_list: &[Value],
    requirements: &mut ActivationRequirements,
) -> LoweringResult<()> {
    for entry in cond_list {
        if let Some(cond_obj) = entry.as_object() {
            if cond_obj.len() == 1 {
                if let Some((key, val)) = cond_obj.iter().next() {
                    match key.as_str() {
                        "your_turn" if val == &json!(true) => {
                            if ctx.schema_version < 6 {
                                return Err(LoweringError::native(
                                    "your_turn activation limit requires schema-v6",
                                ));
                            }
                            push_activation_limit(requirements, ActivationUseLimit::YourTurnOnly)?;
                            continue;
                        }
                        "combat_only" if val == &json!(true) => {
                            if ctx.schema_version < 6 {
                                return Err(LoweringError::native(
                                    "combat_only activation limit requires schema-v6",
                                ));
                            }
                            push_activation_limit(requirements, ActivationUseLimit::CombatOnly)?;
                            continue;
                        }
                        "sorcery_timing" if val == &json!(true) => {
                            if ctx.schema_version < 6 {
                                return Err(LoweringError::native(
                                    "sorcery_timing activation limit requires schema-v6",
                                ));
                            }
                            push_activation_limit(requirements, ActivationUseLimit::SorceryTiming)?;
                            continue;
                        }
                        "not_your_turn" => {
                            return Err(LoweringError::native(
                                "activation condition \"not_your_turn\" is not yet represented in artifacts::ActivationUseLimit",
                            ));
                        }
                        _ => {}
                    }
                }
            }
            if cond_obj.len() == 3
                && cond_obj.get("kind").and_then(Value::as_str) == Some("fixed_public_state")
                && exact_u32(
                    cond_obj.get("schema_version").unwrap_or(&Value::Null),
                    "activation_conditions[].schema_version",
                )
                .ok()
                    == Some(2)
            {
                let inner = cond_obj.get("condition").unwrap_or(&Value::Null);
                if ctx.schema_version >= 6 && is_current_combat_condition(inner) {
                    push_activation_limit(requirements, ActivationUseLimit::CombatOnly)?;
                    continue;
                }
                if requirements.condition.is_some() {
                    return Err(LoweringError::native(
                        "activation requires at most one PublicCondition in ActivationRequirements",
                    ));
                }
                let condition = lower_public_condition(inner, ctx.schema_version)?;
                requirements.condition = Some(condition);
                continue;
            }
            if lower_stock_activation_condition(ctx, cond_obj, requirements)? {
                continue;
            }
        }
        if requirements.condition.is_some() {
            return Err(LoweringError::native(
                "activation requires at most one PublicCondition in ActivationRequirements",
            ));
        }
        let condition = lower_public_condition(entry, ctx.schema_version)?;
        requirements.condition = Some(condition);
    }
    Ok(())
}

fn describe_unported_catalog_field(raw: &Map<String, Value>) -> Option<&'static str> {
    if raw.get("untap_source") == Some(&json!(true)) {
        return Some("untap_source (missing from ActivationCost)");
    }
    if raw.get("exile_source") == Some(&json!(true)) {
        return Some("exile_source (battlefield exile-self cost missing from ActivationCost)");
    }
    if raw.get("discard_source") == Some(&json!(true)) {
        return Some("discard_source (battlefield discard-self cost missing from ActivationCost)");
    }
    if raw.get("energy_payment").and_then(Value::as_u64).is_some_and(|v| v > 0) {
        return Some("energy_payment (missing from ActivationCost)");
    }
    if raw.get("ticket_payment").and_then(Value::as_u64).is_some_and(|v| v > 0) {
        return Some("ticket_payment (missing from ActivationCost)");
    }
    if raw.get("random_discard_payment").and_then(Value::as_u64).is_some_and(|v| v > 0) {
        return Some("random_discard_payment (missing from CostSpec)");
    }
    if raw.get("mill_library_cost").and_then(Value::as_u64).is_some_and(|v| v > 0) {
        return Some("mill_library_cost (missing from ActivationCost)");
    }
    if raw.get("exert_source") == Some(&json!(true)) {
        return Some("exert_source (missing from ActivationCost)");
    }
    if raw.get("discard_hand") == Some(&json!(true)) {
        return Some("discard_hand (missing from ActivationCost)");
    }
    if raw.get("exile_library_top") == Some(&json!(true)) {
        return Some("exile_library_top (missing from ActivationCost)");
    }
    if raw.get("loyalty_x") == Some(&json!(true)) {
        return Some("loyalty_x (missing from ActivationCost)");
    }
    if raw.get("boast") == Some(&json!(true)) {
        return Some("boast (missing from ActivationRequirements)");
    }
    if raw.get("forecast") == Some(&json!(true)) {
        return Some("forecast (missing from ActivationAccess/ActivationRequirements)");
    }
    if raw.get("saddle_threshold").is_some_and(|v| !v.is_null()) {
        return Some("saddle_threshold (missing from ActivationCost)");
    }
    if raw.get("power_up").is_some_and(|v| !v.is_null()) {
        return Some("power_up (missing from ActivationRequirements)");
    }
    if raw.get("waterbend").is_some_and(|v| !v.is_null()) {
        return Some("waterbend (missing from ActivationCost)");
    }
    if raw.get("fractional_life_payment").is_some_and(|v| !v.is_null()) {
        return Some("fractional_life_payment (missing from ActivationCost)");
    }
    if raw.get("source_counter_placement_cost").is_some_and(|v| !v.is_null()) {
        return Some("source_counter_placement_cost (missing from ActivationRequirements)");
    }
    if raw.get("announced_x_symbols").is_some_and(|v| !v.is_null()) {
        return Some("announced_x_symbols (missing from ActivationCost)");
    }
    if raw.get("uncompiled_costs").and_then(Value::as_array).is_some_and(|a| !a.is_empty()) {
        return Some("uncompiled_costs (non-empty uncompiled cost tokens)");
    }
    if raw.get("generic_reduction_per_legendary_creature").and_then(Value::as_u64).is_some_and(|v| v > 0) {
        return Some("generic_reduction_per_legendary_creature (missing from ActivationRequirements)");
    }
    None
}

fn is_valid_complex_symbol(token: &str) -> bool {
    if matches!(token, "X" | "S") || TWO_COLOR_HYBRIDS.contains(&token) {
        return true;
    }
    if let Some(base) = token.strip_suffix("/P") {
        return matches!(base, "W" | "U" | "B" | "R" | "G") || TWO_COLOR_HYBRIDS.contains(&base);
    }
    if let Some(color) = token
        .strip_prefix("2/")
        .or_else(|| token.strip_prefix("C/"))
    {
        return matches!(color, "W" | "U" | "B" | "R" | "G");
    }
    false
}

fn complex_symbol_choices(token: &str) -> Option<Vec<(Option<ManaColor>, u16, u32, u16)>> {
    // Each arm is `(optional_colored_mana, generic_mana, life_payment, snow_payment)`.
    if token == "S" {
        return Some(vec![(None, 0, 0, 1)]);
    }
    if !is_valid_complex_symbol(token) || token == "X" {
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
    let mana = checked_mana_vector(&map["requirements"], true, "activation option requirements")?;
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
    if let Some(version) = choice.get("tap_schema_version") {
        compact.insert("tap_schema_version".into(), version.clone());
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
    let has_predicate = choice.contains_key("predicate");
    let has_tap_version = choice.contains_key("tap_schema_version");
    let expected_len = BASE_CHOICE_KEYS.len()
        + usize::from(has_predicate)
        + usize::from(has_tap_version);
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
    if has_tap_version {
        let tap_version = exact_u32(&choice["tap_schema_version"], "tap_schema_version")?;
        if row.operation != SelectedOperation::Tap
            || !has_predicate
            || !choice["card_type"].is_null()
            || !matches!(tap_version, 3 | 4)
        {
            return Err(LoweringError::native(
                "tap_schema_version requires a predicated selected tap cost with version 3 or 4",
            ));
        }
    }
    let count = exact_u16(&choice["count"], "selected cost count")?;
    let mut another = exact_bool(&choice["another"], "selected cost another")?;
    if count < row.min_count
        || choice["zone"].as_str() != Some(row.zone)
        || !ability.has_capability(row.capability)
    {
        return Err(LoweringError::native(
            "selected activation cost lacks exact count, zone, or capability proof",
        ));
    }
    if row.require_another {
        another = true;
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
            payment_modifiers: Vec::new(),
            extended_mana: None,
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
        payment_modifiers: Vec::new(),
        extended_mana: None,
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
    let encoded = parse_handler_envelope(cycling, CYCLING, 1, None, "Cycling")?;
    let expected_keys = [
        "ability_id",
        "line_index",
        "oracle_line",
        "cost_text",
        "mana_cost",
    ];
    if encoded.len() != expected_keys.len()
        || !expected_keys.iter().all(|k| encoded.contains_key(*k))
    {
        return Err(LoweringError::native(
            "Cycling operand adds an unsupported price or access clause",
        ));
    }
    let mana = checked_mana_vector(&encoded["mana_cost"], false, "Cycling mana_cost")?;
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
    flags: ActivationFlags,
    life_payment: u32,
) -> LoweringResult<(ActivationAccess, ActivationTiming)> {
    if ctx.schema_version < 6
        || ability.active_zone != "hand"
        || raw.get("zones") != Some(&json!(["hand"]))
        || raw.get("discard_source") != Some(&json!(true))
        || flags.tap_source
        || flags.sacrifice_source
        || raw.get("exile_source") != Some(&json!(false))
        || flags.mana_ability
        || raw.get("builtin_semantic_key").and_then(Value::as_str) != Some(ability.key.as_str())
        || (!mana_is_nonzero(mana) && life_payment == 0)
        || ability.effects.is_empty()
    {
        return Err(LoweringError::native(
            "Channel hand activation requires schema-v6 hand discard and nonzero mana or life cost",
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
        life_payment,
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
    let timing = if flags.sorcery_speed {
        ActivationTiming::Sorcery
    } else {
        ActivationTiming::Priority
    };
    Ok((ActivationAccess::HandOwner, timing))
}

fn crew_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
    descriptor: &Value,
) -> LoweringResult<(u32, ActivationRequirements)> {
    if ctx.schema_version < 6
        || ability.event != "activate"
        || ability.active_zone != "battlefield"
        || !ability.has_capability(CREW_CAPABILITY)
    {
        return Err(LoweringError::native(
            "Crew activation requires schema-v6 battlefield authority",
        ));
    }
    let spec = parse_handler_envelope(descriptor, CREW, 1, None, "Crew activation")?;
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
    if ctx.schema_version < 6
        || ability.active_zone != "graveyard"
        || !ability.has_capability(UNEARTH_CAPABILITY)
    {
        return Err(LoweringError::native(
            "Unearth activation requires schema-v6 graveyard authority",
        ));
    }
    let spec = parse_handler_envelope(descriptor, UNEARTH, 1, Some(true), "Unearth")?;
    let mana_value = spec
        .get("mana_cost")
        .ok_or_else(|| LoweringError::native("Unearth descriptor missing mana_cost"))?;
    let mana = checked_mana_vector(mana_value, false, "Unearth")?;
    let cost_text = exact_str(spec.get("cost_text").unwrap_or(&Value::Null), "Unearth cost_text")?;
    require_ordinary_cost_text(cost_text, mana, "Unearth")?;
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
    stack_activation(
        ActivationAccess::GraveyardOwner,
        ActivationTiming::Sorcery,
        base_cost(mana, false, false),
        ActivationRequirements::default(),
        None,
    )
}

fn encore_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6
        || ability.active_zone != "graveyard"
        || !ability.has_capability(ENCORE_CAPABILITY)
    {
        return Err(LoweringError::native(
            "Encore activation requires schema-v6 graveyard authority",
        ));
    }
    let spec = parse_handler_envelope(descriptor, ENCORE, 1, Some(true), "Encore")?;
    let mana_value = spec
        .get("mana_cost")
        .ok_or_else(|| LoweringError::native("Encore descriptor missing mana_cost"))?;
    let mana = checked_mana_vector(mana_value, false, "Encore")?;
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
    stack_activation(
        ActivationAccess::GraveyardOwner,
        ActivationTiming::Sorcery,
        base_cost(mana, false, false),
        ActivationRequirements::default(),
        None,
    )
}

fn graveyard_copy_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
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
    let expected_cost = expected_cost_schema(
        &mana_cost_to_json(mana),
        &meta.cost_text,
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
    if ability.cost_schema.as_ref() != Some(&expected_cost) || ability.target_schema.is_some() {
        return Err(LoweringError::native(
            "Embalm/Eternalize cost or target schema differs from source declarations",
        ));
    }
    stack_activation(
        ActivationAccess::GraveyardOwner,
        ActivationTiming::Sorcery,
        base_cost(mana, false, false),
        ActivationRequirements::default(),
        None,
    )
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
            let (raw, meta, mana, flags, mut expected) =
                parse_catalog_context(ctx, ability, catalog, "Channel activation")?;
            let life_payment = checked_life_payment(ctx, ability, raw)?;
            if life_payment > 0 {
                expected.insert("life_payment".into(), json!(life_payment));
            }
            expected.insert("zones".into(), json!(["hand"]));
            expected.insert("discard_source".into(), json!(true));
            if catalog != &catalog_envelope(Value::Object(expected)) {
                return Err(LoweringError::native(
                    "Channel activation catalog retains an unported field",
                ));
            }
            let (access, timing) =
                channel_hand_activation(ctx, ability, raw, &meta, mana, flags, life_payment)?;
            let cost = ActivationCost {
                mana,
                tap_source: false,
                sacrifice_source: false,
                life_payment,
                loyalty_delta: None,
                crew_power: None,
            };
            return stack_activation(access, timing, cost, ActivationRequirements::default(), None)
                .map(Some);
        }
        return lower_cycling(ctx, ability).map(Some);
    }

    if ability.active_zone == "graveyard" && ctx.schema_version >= 6 {
        let (catalogs, authorities) = partition_handlers(ability);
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
            let (raw, meta, mana, _flags, mut expected) =
                parse_catalog_context(ctx, ability, catalog, "graveyard copy activation")?;
            expected.insert("zones".into(), json!(["graveyard"]));
            expected.insert("exile_source".into(), json!(true));
            if catalog != &catalog_envelope(Value::Object(expected)) {
                return Err(LoweringError::native(
                    "Embalm/Eternalize catalog retains an unported field",
                ));
            }
            return graveyard_copy_activation(ctx, ability, raw, &meta, authorities[0], mana)
                .map(Some);
        }
    }

    if ability.active_zone == "exile" {
        return Err(LoweringError::native(
            "exile-zone activation lacks a closed native owner-zone authority",
        ));
    }

    // Note: Morph/Megamorph/Disguise/Cloak casting permissions are lowered in
    // `cast_permissions.rs` (`FaceDownMethod`). Turn-face-up is a special action
    // (CR 702.37e / 116.2b), not an activated ability in `ActivationSpec`.
    if ability.handlers.iter().any(|h| {
        matches!(
            handler_id(h),
            Some(id)
                if id.contains("turn_face_up")
                    || id.contains("turn-face-up")
                    || id.contains("morph")
                    || id.contains("disguise")
                    || id.contains("manifest")
                    || id.contains("cloak")
        )
    }) {
        return Err(LoweringError::native(
            "face-down turn-face-up is a special action (CR 702.37e), not an activated ability in ActivationSpec",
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

    let (catalogs, authorities) = partition_handlers(ability);

    // Standalone Crew ability without pinned catalog wrapper.
    if catalogs.is_empty()
        && ctx.schema_version >= 6
        && authorities.len() == 1
        && handler_id(authorities[0]) == Some(CREW)
    {
        let spec = parse_handler_envelope(authorities[0], CREW, 1, None, "Crew activation")?;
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
        return stack_activation(
            ActivationAccess::BattlefieldController,
            ActivationTiming::Priority,
            ActivationCost {
                crew_power: Some(threshold),
                ..base_cost(zero_mana(), false, false)
            },
            requirements,
            None,
        )
        .map(Some);
    }

    if catalogs.len() != 1 {
        return Err(LoweringError::native(
            "activation must have a unique pinned catalog entry",
        ));
    }
    let catalog = catalogs[0];
    let (raw, meta, mana, flags, mut expected) =
        parse_catalog_context(ctx, ability, catalog, "activation")?;
    let mana_json = mana_cost_to_json(mana);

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
                lower_activation_conditions(ctx, cond_list, &mut requirements)?;
                expected.insert("activation_conditions".into(), raw_conditions.clone());
            }
        }

        if let Some(raw_limit) = raw.get("activation_limit") {
            if let Some(limit) = activation_limit_value(ctx, ability, raw_limit)? {
                push_activation_limit(&mut requirements, limit)?;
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
        if let Some(field) = describe_unported_catalog_field(raw) {
            return Err(LoweringError::native(format!(
                "activation catalog retains unported payment or requirement field: {field}"
            )));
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
    let limit_wire = raw.get("activation_limit").and_then(Value::as_str);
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
    let allow_sorcery_stack = ctx.schema_version >= 6
        && !flags.mana_ability
        && !graveyard
        && access == ActivationAccess::BattlefieldController;
    if raw.get("builtin_semantic_key").and_then(Value::as_str) != Some(ability.key.as_str())
        || ability.cost_schema.as_ref() != Some(&expected_cost)
        || ability.target_schema.as_ref().unwrap_or(&Value::Null)
            != raw.get("target_schema").unwrap_or(&Value::Null)
        || (flags.sorcery_speed && loyalty_delta.is_none() && !allow_sorcery_stack)
    {
        return Err(LoweringError::native(
            "activation price, targets or timing differ from source declarations",
        ));
    }

    if flags.mana_ability {
        if authorities.len() != 1
            || !flags.tap_source
            || flags.sorcery_speed
            || !ability.effects.is_empty()
            || ability.target_schema.is_some()
        {
            return Err(LoweringError::native(
                "the admitted mana source requires a closed tap price and no result rider",
            ));
        }
        let (output, self_damage) = match chosen_output {
            Some(output) => {
                if flags.sacrifice_source {
                    return Err(LoweringError::native(
                        "dynamic mana output does not support sacrifice_source",
                    ));
                }
                (output, None)
            }
            None => lower_mana_result(
                ctx,
                ability,
                authorities[0],
                raw,
                &meta,
                mana,
                flags.tap_source,
                flags.sacrifice_source,
                life_payment,
            )?,
        };
        let is_dynamic_quantity = ctx.schema_version >= 6 && output.is_dynamic();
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
                || flags.sacrifice_source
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
        return stack_activation(
            access,
            ActivationTiming::Priority,
            cost,
            ActivationRequirements::default(),
            None,
        )
        .map(Some);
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
        return stack_activation(
            ActivationAccess::BattlefieldController,
            ActivationTiming::Sorcery,
            cost,
            requirements,
            supplemental.as_ref(),
        )
        .map(Some);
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

    let timing = if flags.sorcery_speed {
        ActivationTiming::Sorcery
    } else {
        ActivationTiming::Priority
    };
    stack_activation(
        ActivationAccess::BattlefieldController,
        timing,
        cost,
        requirements,
        supplemental.as_ref(),
    )
    .map(Some)
}

/// Return the canonical target and effect payload for an admitted Equip or Reconfigure activation.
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
    let is_equip = raw.get("builtin_semantic_key").and_then(Value::as_str) == Some("builtin:equip");
    let is_reconfigure =
        ctx.schema_version >= 6 && ability.has_capability(RECONFIGURE_CAPABILITY);
    if !is_equip && !is_reconfigure {
        return Ok(None);
    }
    let Some(AbilityKind::Activated { activation }) = lower_activation(ctx, ability)? else {
        return Err(LoweringError::native("unsupported Equip activation carrier"));
    };
    if activation.timing != ActivationTiming::Sorcery {
        return Err(LoweringError::native("unsupported Equip activation carrier"));
    }
    if is_reconfigure {
        return match activation.requirements.attachment {
            Some(AttachmentActivation::ReconfigureAttach) => {
                let targets = lower_targets(ctx, &reconfigure_target_schema())?;
                Ok(Some((targets, vec![Operation::AttachSource { target: 0 }])))
            }
            Some(AttachmentActivation::ReconfigureUnattach) => {
                Ok(Some((Vec::new(), vec![Operation::UnattachSource])))
            }
            _ => Err(LoweringError::native(
                "unsupported Reconfigure activation payload",
            )),
        };
    }
    let target_schema = if ctx.schema_version >= 6
        && raw
            .get("target_schema")
            .and_then(Value::as_object)
            .and_then(|schema| schema.get("supertypes_any"))
            == Some(&json!(["legendary"]))
    {
        restricted_equip_target_schema()
    } else {
        equip_target_schema()
    };
    let targets = lower_targets(ctx, &target_schema)?;
    Ok(Some((targets, vec![Operation::AttachSource { target: 0 }])))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};

    fn base_ctx(
        type_line: &str,
        abilities: Vec<AbilityIR>,
    ) -> (CardRecord, CardProgram) {
        let face = FaceIR {
            face_id: "front".to_string(),
            name: "Test Card".to_string(),
            type_line: type_line.to_string(),
            ..FaceIR::default()
        };
        let record = CardRecord {
            oracle_id: "00000000-0000-0000-0000-000000000001".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: type_line.to_string(),
            ..CardRecord::default()
        };
        let program = CardProgram {
            oracle_id: record.oracle_id.clone(),
            trust_level: "trusted".to_string(),
            abilities,
            faces: vec![face],
            ..CardProgram::default()
        };
        (record, program)
    }

    fn catalog_ability(
        mana: ManaCost,
        cost_text: &str,
        flags: ActivationFlags,
        raw_overrides: &[(&str, Value)],
        cost_overrides: &[(&str, Value)],
        extra_handlers: Vec<Value>,
        capabilities: &[&str],
        effects: Vec<Value>,
        active_zone: &str,
    ) -> AbilityIR {
        let key = "00000000-0000-0000-0000-000000000001:ability:ab1".to_string();
        let meta = SourceMeta {
            ability_id: "ab1".to_string(),
            line_index: 0,
            oracle_line: format!("{cost_text}: Effect."),
            cost_text: cost_text.to_string(),
            effect_text: "Effect.".to_string(),
        };
        let mana_json = mana_cost_to_json(mana);
        let mut seed = Map::new();
        seed.insert("builtin_semantic_key".into(), json!(key));
        seed.insert("fixed_mana_outputs".into(), json!([]));
        seed.insert("color_set_mana_output".into(), Value::Null);
        seed.insert("mana_spend_restriction".into(), Value::Null);
        seed.insert("target_schema".into(), Value::Null);
        for (k, v) in raw_overrides {
            seed.insert((*k).to_string(), v.clone());
        }
        let mut payload = expected_catalog_map(&meta, &mana_json, flags, &seed);
        for (k, v) in raw_overrides {
            payload.insert((*k).to_string(), v.clone());
        }

        let mut cost_schema = expected_cost_schema(
            &mana_json,
            cost_text,
            flags.tap_source,
            flags.sacrifice_source,
            payload.get("discard_source") == Some(&json!(true)),
            payload.get("exile_source") == Some(&json!(true)),
            payload
                .get("life_payment")
                .and_then(Value::as_u64)
                .unwrap_or(0) as u32,
            payload
                .get("loyalty_delta")
                .and_then(Value::as_i64)
                .map(|v| v as i32),
            payload.get("source_counter_removal_cost"),
            None,
            None,
            None,
            None,
        );
        if let Some(obj) = cost_schema.as_object_mut() {
            for (k, v) in cost_overrides {
                obj.insert((*k).to_string(), v.clone());
            }
        }

        let mut handlers = vec![catalog_envelope(Value::Object(payload))];
        handlers.extend(extra_handlers);

        AbilityIR {
            key,
            ability_id: "ability:ab1".to_string(),
            face_id: Some("front".to_string()),
            event: "activate".to_string(),
            active_zone: active_zone.to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: capabilities.iter().map(|s| (*s).to_string()).collect(),
            effects,
            handlers,
            cost_schema: Some(cost_schema),
            ..AbilityIR::default()
        }
    }

    #[test]
    fn lowers_fixed_mana_and_tap_sacrifice_five_color_mana() {
        let flags = ActivationFlags {
            tap_source: true,
            sacrifice_source: true,
            mana_ability: true,
            sorcery_speed: false,
        };
        let modes = json!([
            { "bundle": { "W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0 } },
        ]);
        let handler = json!({
            "handler_id": FIXED,
            "schema_version": 1,
            "event": "activate",
            "ability": {
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": "{T}, Sacrifice: Effect.",
                "cost_text": "{T}, Sacrifice",
                "effect_text": "Effect.",
                "mana_cost": mana_cost_to_json(zero_mana()),
                "tap_source": true,
                "sacrifice_source": true,
                "life_payment": 0,
                "modes": modes,
            }
        });
        let ability = catalog_ability(
            zero_mana(),
            "{T}, Sacrifice",
            flags,
            &[("fixed_mana_outputs", modes)],
            &[],
            vec![handler],
            &[FIXED_MANA_OUTPUT_CAPABILITY],
            vec![],
            "battlefield",
        );
        let (record, program) = base_ctx("Artifact", vec![ability]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let kind = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap();
        match kind {
            AbilityKind::Activated { activation } => {
                assert!(activation.is_tap_sacrifice_mana());
                assert_eq!(
                    activation.result,
                    ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(
                        ManaColor::ALL[..5].to_vec()
                    )))
                );
            }
            other => panic!("expected Activated, got {other:?}"),
        }
    }

    #[test]
    fn lowers_selected_object_costs_including_tap_other_and_tap_multiple() {
        for (kind, count, another, zone, cap, expected_op, expected_rel) in [
            (
                "sacrifice_one",
                1u16,
                false,
                "battlefield",
                SELECTED_ZONE_CHANGE_CAPABILITY,
                SelectedOperation::Sacrifice,
                SourceRelation::Eligible,
            ),
            (
                "discard_one",
                1u16,
                false,
                "hand",
                SELECTED_ZONE_CHANGE_CAPABILITY,
                SelectedOperation::Discard,
                SourceRelation::Eligible,
            ),
            (
                "exile_one_from_graveyard",
                1u16,
                true,
                "graveyard",
                SELECTED_ZONE_CHANGE_CAPABILITY,
                SelectedOperation::Exile,
                SourceRelation::Another,
            ),
            (
                "tap_other",
                1u16,
                true,
                "battlefield",
                SELECTED_TAP_CAPABILITY,
                SelectedOperation::Tap,
                SourceRelation::Another,
            ),
            (
                "tap_multiple",
                2u16,
                false,
                "battlefield",
                SELECTED_TAP_CAPABILITY,
                SelectedOperation::Tap,
                SourceRelation::Eligible,
            ),
        ] {
            let choice = json!([{
                "kind": kind,
                "count": count,
                "zone": zone,
                "card_type": null,
                "another": another,
            }]);
            let compact = expected_compact_choice(choice[0].as_object().unwrap());
            let ability = catalog_ability(
                zero_mana(),
                "Cost",
                ActivationFlags {
                    tap_source: false,
                    sacrifice_source: false,
                    mana_ability: false,
                    sorcery_speed: false,
                },
                &[("choices", choice)],
                &[("choices", json!([compact]))],
                vec![],
                &[cap],
                vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})],
                "battlefield",
            );
            let (record, program) = base_ctx("Artifact", vec![ability]);
            let ctx = LoweringContext::new(&record, &program, 6);
            let cost = lower_object_costs(&ctx, &program.abilities[0])
                .unwrap()
                .unwrap();
            assert_eq!(
                cost.objects,
                vec![ObjectCost::Selected {
                    term: SelectedCost {
                        operation: expected_op,
                        access: match zone {
                            "battlefield" => PayerAccess::ControlledBattlefield,
                            "hand" => PayerAccess::OwnHand,
                            "graveyard" => PayerAccess::OwnGraveyard,
                            _ => unreachable!(),
                        },
                        source_relation: expected_rel,
                        count,
                        predicate: None,
                    }
                }]
            );
        }

        // tap_multiple requires count >= 2
        let bad_tap = json!([{
            "kind": "tap_multiple",
            "count": 1,
            "zone": "battlefield",
            "card_type": null,
            "another": false,
        }]);
        let bad_compact = expected_compact_choice(bad_tap[0].as_object().unwrap());
        let bad_ability = catalog_ability(
            zero_mana(),
            "Cost",
            ActivationFlags {
                tap_source: false,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: false,
            },
            &[("choices", bad_tap)],
            &[("choices", json!([bad_compact]))],
            vec![],
            &[SELECTED_TAP_CAPABILITY],
            vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})],
            "battlefield",
        );
        let (record, program) = base_ctx("Artifact", vec![bad_ability]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_object_costs(&ctx, &program.abilities[0]).is_err());
    }

    #[test]
    fn lowers_life_payment_loyalty_sorcery_timing_and_crew() {
        let draw_effect =
            vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})];
        let life_ability = catalog_ability(
            zero_mana(),
            "Pay 2 life",
            ActivationFlags {
                tap_source: false,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: true,
            },
            &[("life_payment", json!(2))],
            &[],
            vec![],
            &[],
            draw_effect.clone(),
            "battlefield",
        );
        let (record, program) = base_ctx("Artifact", vec![life_ability]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated");
        };
        assert_eq!(activation.cost.life_payment, 2);
        assert_eq!(activation.timing, ActivationTiming::Sorcery);

        let loyalty_ability = catalog_ability(
            zero_mana(),
            "-2",
            ActivationFlags {
                tap_source: false,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: true,
            },
            &[("loyalty_delta", json!(-2))],
            &[],
            vec![],
            &[],
            draw_effect,
            "battlefield",
        );
        let (record, program) = base_ctx("Planeswalker", vec![loyalty_ability]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated");
        };
        assert_eq!(activation.cost.loyalty_delta, Some(-2));
        assert_eq!(activation.timing, ActivationTiming::Sorcery);

        let crew_ability = AbilityIR {
            key: "oracle:crew".to_string(),
            ability_id: "ability:ab1".to_string(),
            face_id: Some("front".to_string()),
            event: "activate".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![
                CREW_CAPABILITY.to_string(),
                ONCE_PER_TURN_CAPABILITY.to_string(),
            ],
            effects: vec![crew_effect()],
            handlers: vec![json!({
                "handler_id": CREW,
                "schema_version": 1,
                "event": "activate",
                "ability": {
                    "ability_id": "ab1",
                    "line_index": 0,
                    "oracle_line": "Crew 3",
                    "threshold": 3,
                    "once_each_turn": true,
                }
            })],
            ..AbilityIR::default()
        };
        let (record, program) = base_ctx("Artifact — Vehicle", vec![crew_ability]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated");
        };
        assert_eq!(activation.cost.crew_power, Some(3));
        assert_eq!(activation.requirements.limit, Some(ActivationUseLimit::OncePerTurn));
    }

    #[test]
    fn validates_activation_limit_price_options_and_fail_closed_cases() {
        let ability = AbilityIR {
            capability_dependencies: vec![
                ONCE_PER_TURN_CAPABILITY.to_string(),
                TWICE_PER_TURN_CAPABILITY.to_string(),
            ],
            ..AbilityIR::default()
        };
        let (record, program) = base_ctx("Artifact", vec![ability]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert_eq!(
            activation_limit_value(&ctx, &program.abilities[0], &json!("once_per_turn")).unwrap(),
            Some(ActivationUseLimit::OncePerTurn)
        );
        assert_eq!(
            activation_limit_value(&ctx, &program.abilities[0], &json!("twice_per_turn")).unwrap(),
            Some(ActivationUseLimit::TwicePerTurn)
        );
        assert_eq!(
            activation_limit_value(&ctx, &program.abilities[0], &json!("your_turn_only")).unwrap(),
            Some(ActivationUseLimit::YourTurnOnly)
        );
        assert_eq!(
            activation_limit_value(&ctx, &program.abilities[0], &json!("combat_only")).unwrap(),
            Some(ActivationUseLimit::CombatOnly)
        );
        assert_eq!(
            activation_limit_value(&ctx, &program.abilities[0], &json!("sorcery_timing")).unwrap(),
            Some(ActivationUseLimit::SorceryTiming)
        );
        assert!(
            activation_limit_value(&ctx, &program.abilities[0], &json!("once_per_object"))
                .unwrap_err()
                .message
                .contains("once_per_object")
        );

        let mut reqs = ActivationRequirements::default();
        push_activation_limit(&mut reqs, ActivationUseLimit::OncePerTurn).unwrap();
        push_activation_limit(&mut reqs, ActivationUseLimit::YourTurnOnly).unwrap();
        push_activation_limit(&mut reqs, ActivationUseLimit::CombatOnly).unwrap();
        assert_eq!(reqs.limit, Some(ActivationUseLimit::OncePerTurn));
        assert_eq!(
            reqs.extra_limits,
            vec![
                ActivationUseLimit::YourTurnOnly,
                ActivationUseLimit::CombatOnly,
            ]
        );
        assert!(push_activation_limit(&mut reqs, ActivationUseLimit::TwicePerTurn).is_err());

        let mut cond_reqs = ActivationRequirements::default();
        lower_activation_conditions(
            &ctx,
            &[
                json!({"kind": "controllers_turn", "minimum": null, "card_type": null}),
                json!({
                    "schema_version": 2,
                    "kind": "fixed_public_state",
                    "condition": {
                        "schema_version": 4,
                        "kind": "public_fact_at_least",
                        "fact": "current_combat",
                        "fact_parameter": null,
                        "amount": 1,
                        "counter_name": null,
                        "predicate": null,
                        "quantity": null
                    }
                }),
                json!({"kind": "token_created_this_turn", "minimum": null, "card_type": null}),
            ],
            &mut cond_reqs,
        )
        .unwrap();
        assert_eq!(cond_reqs.limit, Some(ActivationUseLimit::YourTurnOnly));
        assert_eq!(cond_reqs.extra_limits, vec![ActivationUseLimit::CombatOnly]);
        assert_eq!(
            cond_reqs.condition,
            Some(PublicCondition::ControllerCreatedTokenThisTurn)
        );

        let hybrid = expand_complex_price_options(zero_mana(), &["W/U".to_string()]).unwrap();
        assert_eq!(
            hybrid,
            vec![
                ActivationPriceOption {
                    id: PriceOptionId(0),
                    mana: ManaCost {
                        generic: 0,
                        colored: [0, 1, 0, 0, 0, 0],
                    },
                    life: 0,
                    snow: 0,
                },
                ActivationPriceOption {
                    id: PriceOptionId(1),
                    mana: ManaCost {
                        generic: 0,
                        colored: [1, 0, 0, 0, 0, 0],
                    },
                    life: 0,
                    snow: 0,
                },
            ]
        );
        let phyrexian = expand_complex_price_options(zero_mana(), &["W/U/P".to_string()]).unwrap();
        assert_eq!(phyrexian.len(), 3);
        assert_eq!(phyrexian[2].life, 2);
        assert!(expand_complex_price_options(zero_mana(), &["W/W".to_string()]).is_err());
        assert!(expand_complex_price_options(zero_mana(), &["2/2".to_string()]).is_err());
        assert!(expand_complex_price_options(zero_mana(), &["S".to_string()]).is_err());

        // Exile-zone activations fail closed.
        let exile_ability = AbilityIR {
            event: "activate".to_string(),
            active_zone: "exile".to_string(),
            ..AbilityIR::default()
        };
        let (record, program) = base_ctx("Artifact", vec![exile_ability]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).is_err());

        // Mismatched restricted Equip (e.g. Blackblade Reforged ab2) stays upstream-blocked.
        let mut raw_map = Map::new();
        raw_map.insert("builtin_semantic_key".into(), json!("builtin:equip"));
        raw_map.insert("target_schema".into(), restricted_equip_target_schema());
        raw_map.insert("mana".into(), mana_cost_to_json(ManaCost { generic: 3, colored: [0; 6] }));
        let equip_ability = AbilityIR {
            ability_id: "ability:ab2".to_string(),
            face_id: Some("front".to_string()),
            event: "activate".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            ..AbilityIR::default()
        };
        let (record, program) = base_ctx("Artifact — Equipment", vec![equip_ability]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let err = restricted_equip_requirement(
            &ctx,
            &program.abilities[0],
            &raw_map,
            1,
            ManaCost { generic: 3, colored: [0; 6] },
        )
        .unwrap_err();
        assert!(err.upstream, "expected upstream error, got: {err}");
    }
}
