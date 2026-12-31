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
    ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction, TurnMetric,
    ZoneScope,
};
use crate::game::artifacts::selected_cost::{
    PayerAccess, SelectedCost, SelectedOperation, SourceRelation,
};
use crate::game::artifacts::{
    AbilityKind, CardType, ControllerRelation, CounterKind, ManaColor, ManaCost, ObjectPredicate,
    Operation, TargetRequirement,
};
use crate::game::state::Zone;

const CATALOG: &str = "activation.catalog.pinned.v1";
const FIXED: &str = "ability.activated.mana.fixed-output.v1";
const FIXED_RESULT: &str = "ability.activated.mana.fixed-result.v2";
const PUBLIC_QUANTITY: &str = "ability.activated.mana.public-quantity.v1";
const IDENTITY: &str = "ability.activated.mana.commander-identity.v1";
const CHOSEN_COLOR: &str = "ability.activated.mana.source-chosen-color.v1";
const CYCLING: &str = "ability.activated.cycling.v1";
const TYPECYCLING: &str = "ability.activated.typecycling.v1";
const CREW: &str = "ability.activated.crew.v1";
const FIXED_COUNTER_KEYWORD: &str = "ability.activated.fixed-counter-keyword.v1";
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
const EXHAUST_ONCE_CAPABILITY: &str = "activation.exhaust.once_per_object";
const ONCE_PER_OBJECT_CAPABILITY: &str = "activation.usage.once_per_object";
const MANA_COST_OPTIONS_CAPABILITY: &str = "activation.mana_cost.fixed_complex";
const FIXED_MANA_RESULT_CAPABILITY: &str = "mana.activated.fixed_result";
const FIXED_MANA_OUTPUT_CAPABILITY: &str = "mana.activated.fixed_output";
const PUBLIC_QUANTITY_MANA_CAPABILITY: &str = "mana.production.public_quantity";
const CONTROLLED_LAND_SUBTYPE_PAIR_CAPABILITY: &str = "mana.production.controlled_land_subtype_pair";
const CONTROLLED_CREATURE_THRESHOLD_CAPABILITY: &str =
    "mana.production.controlled_creature_threshold";
const CREW_CAPABILITY: &str = "activation.crew.fixed_power";
const COUNTER_KEYWORD_CAPABILITY: &str = "activation.counter_keyword.fixed";
const TYPECYCLING_CAPABILITY: &str = "activation.typecycling.hand";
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
    capability: Option<&'static str>,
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
        capability: Some(SELECTED_ZONE_CHANGE_CAPABILITY),
        require_another: false,
        min_count: 1,
    },
    SelectedCostRow {
        ir_kind: "sacrifice",
        operation: SelectedOperation::Sacrifice,
        access: PayerAccess::ControlledBattlefield,
        zone: "battlefield",
        payer_field: "controller",
        capability: None,
        require_another: false,
        min_count: 1,
    },
    SelectedCostRow {
        ir_kind: "return_one_to_owner_hand",
        operation: SelectedOperation::ReturnToOwnerHand,
        access: PayerAccess::ControlledBattlefield,
        zone: "battlefield",
        payer_field: "controller",
        capability: Some(SELECTED_ZONE_CHANGE_CAPABILITY),
        require_another: false,
        min_count: 1,
    },
    SelectedCostRow {
        ir_kind: "exile_one_from_battlefield",
        operation: SelectedOperation::Exile,
        access: PayerAccess::ControlledBattlefield,
        zone: "battlefield",
        payer_field: "controller",
        capability: Some(SELECTED_ZONE_CHANGE_CAPABILITY),
        require_another: false,
        min_count: 1,
    },
    SelectedCostRow {
        ir_kind: "discard",
        operation: SelectedOperation::Discard,
        access: PayerAccess::OwnHand,
        zone: "hand",
        payer_field: "owner",
        capability: None,
        require_another: false,
        min_count: 1,
    },
    SelectedCostRow {
        ir_kind: "discard_one",
        operation: SelectedOperation::Discard,
        access: PayerAccess::OwnHand,
        zone: "hand",
        payer_field: "owner",
        capability: Some(SELECTED_ZONE_CHANGE_CAPABILITY),
        require_another: false,
        min_count: 1,
    },
    SelectedCostRow {
        ir_kind: "discard_multiple",
        operation: SelectedOperation::Discard,
        access: PayerAccess::OwnHand,
        zone: "hand",
        payer_field: "owner",
        capability: Some(SELECTED_ZONE_CHANGE_CAPABILITY),
        require_another: false,
        min_count: 2,
    },
    SelectedCostRow {
        ir_kind: "exile_one_from_graveyard",
        operation: SelectedOperation::Exile,
        access: PayerAccess::OwnGraveyard,
        zone: "graveyard",
        payer_field: "owner",
        capability: Some(SELECTED_ZONE_CHANGE_CAPABILITY),
        require_another: false,
        min_count: 1,
    },
    SelectedCostRow {
        ir_kind: "tap",
        operation: SelectedOperation::Tap,
        access: PayerAccess::ControlledBattlefield,
        zone: "battlefield",
        payer_field: "controller",
        capability: Some(SELECTED_TAP_CAPABILITY),
        require_another: false,
        min_count: 1,
    },
    SelectedCostRow {
        ir_kind: "tap_other",
        operation: SelectedOperation::Tap,
        access: PayerAccess::ControlledBattlefield,
        zone: "battlefield",
        payer_field: "controller",
        capability: Some(SELECTED_TAP_CAPABILITY),
        require_another: true,
        min_count: 1,
    },
    SelectedCostRow {
        ir_kind: "tap_multiple",
        operation: SelectedOperation::Tap,
        access: PayerAccess::ControlledBattlefield,
        zone: "battlefield",
        payer_field: "controller",
        capability: Some(SELECTED_TAP_CAPABILITY),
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
        exile_source: false,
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

/// Exact structural match for a pinned activation catalog envelope, permitting
/// an optional `requires_complete_card_program: true` marker emitted by `oracle-ir-v1301`.
fn catalog_matches(catalog: &Value, expected_ability: Value) -> bool {
    let Some(map) = catalog.as_object() else {
        return false;
    };
    let has_rccp = map.contains_key("requires_complete_card_program");
    let rccp_ok = !has_rccp || map.get("requires_complete_card_program") == Some(&json!(true));
    let expected_len = if has_rccp { 5 } else { 4 };
    map.len() == expected_len
        && rccp_ok
        && map.get("handler_id").and_then(Value::as_str) == Some(CATALOG)
        && map.get("schema_version").and_then(Value::as_u64) == Some(1)
        && map.get("event").and_then(Value::as_str) == Some("activate")
        && map.get("ability") == Some(&expected_ability)
}

fn is_valid_public_activation_marker(value: &Value, sorcery_speed: bool) -> bool {
    let Some(map) = value.as_object() else {
        return false;
    };
    let expected_timing = if sorcery_speed { "sorcery" } else { "priority" };
    map.len() == 2
        && is_version_one(map.get("schema_version").unwrap_or(&Value::Null))
        && map.get("timing").and_then(Value::as_str) == Some(expected_timing)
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

    let is_ab_suffix = suffix
        .strip_prefix("ab")
        .is_some_and(|rest| !rest.is_empty() && rest.bytes().all(|b| b.is_ascii_digit()));

    if !identity && ctx.schema_version >= 6 {
        if let Some(face) = ctx.face {
            if ctx.is_current_face(ability)
                && ability
                    .ability_id
                    .starts_with(&format!("ability:granted:{}:", face.face_id))
                && (GRANTED_EQUIP_CAPABILITIES
                    .iter()
                    .all(|cap| ability.has_capability(cap))
                    || (is_ab_suffix && builtin_key == Some(ability.key.as_str())))
            {
                identity = true;
            }
        }
    }

    if !identity && ctx.schema_version >= 4 && ctx.record.layout == "modal_dfc" {
        if let Some(face) = ctx.face {
            if ctx.is_current_face(ability) && is_ab_suffix {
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

fn reconfigure_unattach_condition() -> Value {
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
) -> bool {
    let conditions_ok = raw.get("activation_conditions") == Some(&json!([]))
        || (allow_reconfigure_unattach_condition
            && raw.get("activation_conditions") == Some(&reconfigure_unattach_condition()));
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
        && raw.get("source_counter_removal_cost")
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
        || !common_attachment_catalog_ok(raw, true, false)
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
        || !common_attachment_catalog_ok(raw, false, true)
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
        || !common_attachment_catalog_ok(raw, true, false)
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
    let catalog_ok = catalog_matches(
        catalog,
        expected.get("ability").cloned().unwrap_or(Value::Null),
    );
    if ctx.schema_version >= 6
        && raw
            .get("target_schema")
            .and_then(Value::as_object)
            .and_then(|schema| schema.get("supertypes_any"))
            == Some(&json!(["legendary"]))
    {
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
    let (_, types, subtypes) = parse_type_line(&face.type_line);
    let authorization = equip_keyword_authorization(ctx, ability, meta.line_index, EQUIP_CAPABILITY);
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

fn parse_mana_spend_restriction(
    schema_version: u16,
    value: &Value,
    mana_ability: bool,
    has_capability: bool,
) -> LoweringResult<ManaSpendRestriction> {
    if schema_version < 4 || !mana_ability || !has_capability {
        return Err(LoweringError::native(
            "mana restriction lacks its exact V4 creature-only producer proof",
        ));
    }
    let raw = value
        .as_str()
        .ok_or_else(|| LoweringError::native("mana spend restriction must be a string"))?;
    if raw == "creature_spell_only" {
        return Ok(ManaSpendRestriction::CreatureSpellOnly);
    }
    if schema_version < 6 {
        return Err(LoweringError::native(
            "mana restriction lacks its exact V4 creature-only producer proof",
        ));
    }
    match raw {
        "nonartifact_spell_prohibited" => Ok(ManaSpendRestriction::NonartifactSpellProhibited),
        "artifact_spell_only" => Ok(ManaSpendRestriction::SpellTypesAny(vec![
            CardType::Artifact,
        ])),
        _ => {
            if let Some(clause) = raw.strip_prefix("mana-restriction-v1|") {
                if let Some(types_csv) = clause.strip_prefix("spell.types_any=") {
                    // Fail closed if any additional clause (e.g. `|ability.any=*`) is present.
                    if types_csv.is_empty() || types_csv.contains('|') {
                        return Err(LoweringError::native(format!(
                            "mana spend restriction `{raw}` contains unsupported or composite clauses"
                        )));
                    }
                    let mut types = Vec::new();
                    for part in types_csv.split(',') {
                        let name = part.trim().to_ascii_lowercase();
                        let card_type = card_type_from_name(&name).ok_or_else(|| {
                            LoweringError::native(format!(
                                "mana spend restriction `{raw}` has unsupported card type `{part}`"
                            ))
                        })?;
                        if !types.contains(&card_type) {
                            types.push(card_type);
                        }
                    }
                    if !types.is_empty() {
                        return Ok(ManaSpendRestriction::SpellTypesAny(types));
                    }
                }
            }
            Err(LoweringError::native(format!(
                "mana spend restriction `{raw}` is not supported"
            )))
        }
    }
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
        || raw
            .get("fixed_mana_result")
            .is_some_and(|value| Some(value) != spec.get("result"))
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
            let is_sacrifice_admitted = (tap_source || ctx.schema_version >= 6)
                && sacrifice_source
                && raw
                    .get("mana_spend_restriction")
                    .is_none_or(Value::is_null)
                && (matches!(
                    &output,
                    ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors))
                        if colors.as_slice() == &ManaColor::ALL[..5]
                ) || matches!(&output, ManaOutput::FixedBundle(_)));
            if (!tap_source && !(ctx.schema_version >= 6 && is_sacrifice_admitted))
                || (sacrifice_source && !is_sacrifice_admitted)
            {
                return Err(LoweringError::native(
                    "fixed mana output requires tap-only or admitted sacrifice cost",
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
        parse_mana_spend_restriction(
            ctx.schema_version,
            restriction,
            true,
            ability.has_capability(RESTRICTED_MANA_CAPABILITY),
        )?;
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

#[allow(clippy::too_many_arguments)]
fn is_aura_self_bounce_return(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String, Value>,
    mana: ManaCost,
    flags: ActivationFlags,
    exile_source: bool,
    life_payment: u32,
    loyalty_delta: Option<i32>,
    requirements: &ActivationRequirements,
    supplemental: Option<&CostSpec>,
) -> bool {
    if ctx.schema_version < 6
        || ability.event != "activate"
        || ability.active_zone != "battlefield"
        || !ability.has_capability("zone.self_move.activated")
        || !ctx.face.is_some_and(|face| {
            let (_, _, subtypes) = parse_type_line(&face.type_line);
            subtypes.iter().any(|st| st == "aura")
        })
        || flags.mana_ability
        || flags.sorcery_speed
        || flags.tap_source
        || flags.sacrifice_source
        || exile_source
        || life_payment != 0
        || loyalty_delta.is_some()
        || !mana_is_nonzero(mana)
        || !requirements.is_empty()
        || supplemental.is_some()
        || ability.target_schema.is_some()
        || raw.get("zones") != Some(&json!(["battlefield"]))
        || raw.get("target_schema") != Some(&Value::Null)
        || raw.get("fixed_mana_outputs") != Some(&json!([]))
        || raw.get("color_set_mana_output") != Some(&Value::Null)
        || ability.effects.len() != 1
        || ability.effects[0]
            != json!({
                "op": "self_zone_move",
                "origin": "battlefield",
                "destination": "hand",
                "source_form": "aura",
                "tapped": false,
            })
    {
        return false;
    }
    let mut stock_shadow = raw.clone();
    stock_shadow.insert("builtin_semantic_key".into(), Value::Null);
    let expected = json!({
        "event": "activate",
        "handler_id": SELF_ZONE_MOVE,
        "requires_complete_card_program": false,
        "schema_version": 1,
        "move": {
            "ability": stock_shadow,
            "origin": "battlefield",
            "destination": "hand",
            "requires_complete_card_program": false,
            "schema_version": 1,
            "source_form": "aura",
            "tapped": false,
        },
    });
    descriptor == &expected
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
    let is_planeswalker_face = ctx.face.is_some_and(|face| {
        let (_, types, _) = parse_type_line(&face.type_line);
        types.iter().any(|t| t == "planeswalker")
    });
    // `oracle-ir-v1301` emits `sorcery_speed: false` on printed planeswalker loyalty
    // abilities; CR 606.3 always forces sorcery timing, which `lower_activation` emits
    // unconditionally and `artifacts/validation.rs` + `actions/activation.rs` enforce.
    let sorcery_flag_ok = raw.get("sorcery_speed") == Some(&json!(true))
        || (raw.get("sorcery_speed") == Some(&json!(false)) && is_planeswalker_face);
    if ctx.schema_version < 6
        || ability.active_zone != "battlefield"
        || raw.get("zones") != Some(&json!(["battlefield"]))
        || !sorcery_flag_ok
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
        || (ability.effects.is_empty()
            && !(ctx.schema_version >= 6 && !ability.modes.is_empty()))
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
        "exhaust_once" => {
            if ctx.schema_version < 6 || !ability.has_capability(EXHAUST_ONCE_CAPABILITY) {
                return Err(LoweringError::native(
                    "activation use limit \"exhaust_once\" requires schema-v6 capability proof",
                ));
            }
            Ok(Some(ActivationUseLimit::ExhaustOnce))
        }
        "once_per_object" => {
            if ctx.schema_version < 6 || !ability.has_capability(ONCE_PER_OBJECT_CAPABILITY) {
                return Err(LoweringError::native(
                    "activation use limit \"once_per_object\" requires schema-v6 capability proof",
                ));
            }
            Ok(Some(ActivationUseLimit::OncePerObject))
        }
        "power_up_once" => Err(LoweringError::native(format!(
            "activation_limit {limit:?} is not yet represented in artifacts::ActivationUseLimit"
        ))),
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
        "controllers_turn_before_attackers"
            if has_base_keys && cond_obj["minimum"].is_null() && cond_obj["card_type"].is_null() =>
        {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "controllers_turn_before_attackers activation limit requires schema-v6",
                ));
            }
            push_activation_limit(requirements, ActivationUseLimit::YourTurnBeforeAttackers)?;
            Ok(true)
        }
        "controllers_upkeep"
            if has_base_keys && cond_obj["minimum"].is_null() && cond_obj["card_type"].is_null() =>
        {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "controllers_upkeep activation limit requires schema-v6",
                ));
            }
            push_activation_limit(requirements, ActivationUseLimit::YourUpkeepOnly)?;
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
            let minimum = exact_i32(&cond_obj["minimum"], "public_query_count.minimum")?;
            let maximum = if cond_obj["maximum"].is_null() {
                None
            } else {
                let max = exact_i32(&cond_obj["maximum"], "public_query_count.maximum")?;
                if minimum < 0 || max < minimum {
                    return Err(LoweringError::native(
                        "public_query_count bounds must satisfy 0 <= minimum <= maximum",
                    ));
                }
                Some(max)
            };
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
            let condition = match maximum {
                None => PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity,
                    minimum,
                },
                Some(max) if minimum == 0 => PublicCondition::QuantityAtMost {
                    quantity,
                    maximum: max,
                },
                Some(max) => PublicCondition::All {
                    conditions: vec![
                        PublicCondition::QuantityAtLeast {
                            subject: ConditionSubject::Source,
                            quantity: quantity.clone(),
                            minimum,
                        },
                        PublicCondition::QuantityAtMost {
                            quantity,
                            maximum: max,
                        },
                    ],
                },
            };
            set_condition(requirements, condition)?;
            Ok(true)
        }
        "not_controllers_turn"
            if has_base_keys && cond_obj["minimum"].is_null() && cond_obj["card_type"].is_null() =>
        {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "not_controllers_turn activation condition requires schema-v6",
                ));
            }
            set_condition(requirements, PublicCondition::OtherTurn)?;
            Ok(true)
        }
        "controller_has_citys_blessing"
            if has_base_keys && cond_obj["minimum"].is_null() && cond_obj["card_type"].is_null() =>
        {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "controller_has_citys_blessing activation condition requires schema-v6",
                ));
            }
            set_condition(requirements, PublicCondition::ControllerHasCitysBlessing)?;
            Ok(true)
        }
        "opponent_lost_life_this_turn"
            if has_base_keys && cond_obj["minimum"].is_null() && cond_obj["card_type"].is_null() =>
        {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "opponent_lost_life_this_turn activation condition requires schema-v6",
                ));
            }
            set_condition(
                requirements,
                PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::LifeLost {
                            scope: ZoneScope::Opponent,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum: 1,
                },
            )?;
            Ok(true)
        }
        "controller_cast_instant_sorcery_this_turn"
            if has_base_keys && cond_obj["minimum"].is_null() && cond_obj["card_type"].is_null() =>
        {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "controller_cast_instant_sorcery_this_turn activation condition requires schema-v6",
                ));
            }
            set_condition(
                requirements,
                PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::InstantOrSorcerySpellsCast {
                            scope: ZoneScope::Controller,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum: 1,
                },
            )?;
            Ok(true)
        }
        "source_no_charge_counters"
            if has_base_keys && cond_obj["minimum"].is_null() && cond_obj["card_type"].is_null() =>
        {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "source_no_charge_counters activation condition requires schema-v6",
                ));
            }
            set_condition(
                requirements,
                PublicCondition::QuantityAtMost {
                    quantity: QueryQuantity {
                        domain: QueryDomain::SourceCounter {
                            counter: CounterKind::Charge,
                        },
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    maximum: 0,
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
                        "not_your_turn" if val == &json!(true) => {
                            if ctx.schema_version < 6 {
                                return Err(LoweringError::native(
                                    "not_your_turn activation condition requires schema-v6",
                                ));
                            }
                            if requirements.condition.is_some() {
                                return Err(LoweringError::native(
                                    "activation requires at most one PublicCondition in ActivationRequirements",
                                ));
                            }
                            requirements.condition = Some(PublicCondition::OtherTurn);
                            continue;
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
    if raw.get("ability_local_mana_reduction").is_some_and(|v| !v.is_null()) {
        return Some("ability_local_mana_reduction (missing from ActivationRequirements)");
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

fn tail_has_unexpected_mana_symbol(tail: &str) -> bool {
    let mut rest = tail;
    while let Some((_, after_open)) = rest.split_once('{') {
        let Some((symbol, after_close)) = after_open.split_once('}') else {
            return true;
        };
        let upper = symbol.to_ascii_uppercase();
        if upper == "Q" || (upper != "T" && is_valid_complex_symbol(&upper)) {
            return true;
        }
        rest = after_close;
    }
    false
}

fn derive_complex_symbols_from_cost_text(
    cost_text: &str,
    mana: ManaCost,
) -> LoweringResult<Vec<String>> {
    if cost_text.to_ascii_lowercase().contains(" or ") {
        return Err(LoweringError::native(
            "activation mana cost options require schema-v6 verified complex price proof",
        ));
    }
    let (head, tail) = match cost_text.split_once(',') {
        Some((head, tail)) => (head.trim(), Some(tail)),
        None => (cost_text.trim(), None),
    };
    if tail.is_some_and(tail_has_unexpected_mana_symbol) {
        return Err(LoweringError::native(
            "activation mana cost options require schema-v6 verified complex price proof",
        ));
    }
    let (parsed_mana, parsed_complex) = parse_printed_mana_cost(Some(head))?;
    if parsed_mana != mana || parsed_complex.is_empty() {
        return Err(LoweringError::native(
            "activation mana cost options require schema-v6 verified complex price proof",
        ));
    }
    Ok(parsed_complex)
}

fn is_verified_gain_life_builtin_key(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    flags: ActivationFlags,
) -> bool {
    if ctx.schema_version < 6 || flags.mana_ability {
        return false;
    }
    let Some(suffix) = raw
        .get("builtin_semantic_key")
        .and_then(Value::as_str)
        .and_then(|key| key.strip_prefix("builtin:gain-life:"))
    else {
        return false;
    };
    let Ok(amount) = suffix.parse::<u32>() else {
        return false;
    };
    amount > 0
        && suffix == amount.to_string()
        && ability.template_id() == Some("gain-life-controller-v1")
        && ability.has_capability("life.change.effect")
        && ability.target_schema.is_none()
        && raw.get("target_schema").is_none_or(Value::is_null)
        && ability.effects == [json!({"op": "life", "player": "$controller", "delta": amount})]
}

fn is_verified_equip_builtin_key(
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

#[allow(clippy::too_many_arguments)]
fn compact_cost_schema_matches(
    cost_schema: Option<&Value>,
    mana: ManaCost,
    flags: ActivationFlags,
    exile_source: bool,
    life_payment: u32,
    loyalty_delta: Option<i32>,
    has_price_options: bool,
    has_supplemental: bool,
    has_source_counter_cost: bool,
    has_limit: bool,
) -> bool {
    if exile_source
        || life_payment > 0
        || loyalty_delta.is_some()
        || has_price_options
        || has_supplemental
        || has_source_counter_cost
        || has_limit
    {
        return false;
    }
    let Some(map) = cost_schema.and_then(Value::as_object) else {
        return false;
    };
    if map.is_empty()
        || !map
            .keys()
            .all(|key| matches!(key.as_str(), "mana" | "tap" | "tap_source" | "sacrifice_source"))
        || (map.contains_key("tap") && map.contains_key("tap_source"))
    {
        return false;
    }
    let Some(mana_str) = map.get("mana").and_then(Value::as_str) else {
        return false;
    };
    let Ok((parsed_mana, complex)) = parse_printed_mana_cost(Some(mana_str)) else {
        return false;
    };
    if !complex.is_empty() || parsed_mana != mana {
        return false;
    }
    let tap_matches = match map.get("tap").or_else(|| map.get("tap_source")) {
        None => !flags.tap_source,
        Some(value) => value.as_bool() == Some(flags.tap_source),
    };
    let sac_matches = match map.get("sacrifice_source") {
        None => !flags.sacrifice_source,
        Some(value) => value.as_bool() == Some(flags.sacrifice_source),
    };
    tap_matches && sac_matches
}

fn derive_fixed_alternative_price_options(
    cost_text: &str,
    base_mana: ManaCost,
    tap_source: bool,
    raw_list: &[Value],
) -> LoweringResult<Vec<ActivationPriceOption>> {
    let expected_tail = if tap_source { Some("{T}") } else { None };
    let mut parts: Vec<&str> = Vec::new();
    let mut rest = cost_text;
    while let Some((left, right)) = rest.split_once(" or ") {
        parts.push(left.trim());
        rest = right;
    }
    parts.push(rest.trim());
    if parts.len() < 2 || parts.len() != raw_list.len() {
        return Err(LoweringError::native(
            "activation mana cost options require schema-v6 verified complex price proof",
        ));
    }

    let mut alts = Vec::with_capacity(parts.len());
    for part in parts {
        let (mana_part, tail) = match part.split_once(',') {
            Some((head, tail)) => (head.trim(), Some(tail.trim())),
            None => (part, None),
        };
        if tail != expected_tail {
            return Err(LoweringError::native(
                "activation mana cost options require schema-v6 verified complex price proof",
            ));
        }
        let (parsed_mana, parsed_complex) = parse_printed_mana_cost(Some(mana_part))?;
        if !parsed_complex.is_empty() || !mana_is_nonzero(parsed_mana) {
            return Err(LoweringError::native(
                "activation mana cost options require schema-v6 verified complex price proof",
            ));
        }
        alts.push(parsed_mana);
    }

    if alts[0] != base_mana {
        return Err(LoweringError::native(
            "activation mana cost options require schema-v6 verified complex price proof",
        ));
    }

    let mut seen_ids = BTreeSet::new();
    let mut seen_prices = BTreeSet::new();
    let mut lowered = Vec::with_capacity(alts.len());
    for (index, (raw_opt, alt_mana)) in raw_list.iter().zip(alts).enumerate() {
        let (id, key) = parse_raw_price_option(raw_opt)?;
        let expected_id = format!("fixed-alternative:{}", index + 1);
        let expected_key = Some((0u32, 0u16, alt_mana.generic, alt_mana.colored));
        let price_tuple = (alt_mana.generic, alt_mana.colored);
        if id != expected_id
            || key != expected_key
            || !seen_ids.insert(id)
            || !seen_prices.insert(price_tuple)
        {
            return Err(LoweringError::native(
                "activation mana cost options do not match their exact fixed-alternative price proof",
            ));
        }
        let ordinal = u16::try_from(index)
            .map_err(|_| LoweringError::native("activation price option id exceeds u16"))?;
        lowered.push(ActivationPriceOption {
            id: PriceOptionId(ordinal),
            mana: alt_mana,
            life: 0,
            snow: 0,
        });
    }
    Ok(lowered)
}

fn price_options(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw_options: &Value,
    raw_symbols: Option<&Value>,
    mana: ManaCost,
    cost_text: &str,
    tap_source: bool,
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
    // `oracle-ir-v1301` omits complex symbols from `complex_symbols` while keeping them
    // in `cost_text` and emitting the expanded `mana_cost_options`. Re-derive and verify
    // the exact expansion against `cost_text` instead of trusting unproved options.
    if symbols_list.is_empty() && cost_text.contains(" or ") {
        return derive_fixed_alternative_price_options(cost_text, mana, tap_source, list);
    }
    let symbols = if symbols_list.is_empty() {
        derive_complex_symbols_from_cost_text(cost_text, mana)?
    } else {
        let mut parsed = Vec::with_capacity(symbols_list.len());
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
            parsed.push(upper);
        }
        parsed
    };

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

const BASIC_LAND_SUBTYPES: &[&str] = &["plains", "island", "swamp", "mountain", "forest"];

fn basic_land_subtype_pair(value: &Value) -> Option<BTreeSet<&str>> {
    let items = value.as_array()?;
    if items.len() != 2 {
        return None;
    }
    let mut subtypes = BTreeSet::new();
    for item in items {
        let subtype = item.as_str()?;
        if !BASIC_LAND_SUBTYPES.contains(&subtype) || !subtypes.insert(subtype) {
            return None;
        }
    }
    Some(subtypes)
}

fn is_fixed_basic_land_search(
    effect: &Value,
    search_types: &Value,
    schema_version: u16,
) -> bool {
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
    {
        return false;
    }
    let selector = map.get("selector").unwrap_or(&Value::Null);
    let is_basic_selector =
        selector == &json!({"supertypes": ["basic"], "types": ["land"]});
    let is_subtype_pair_selector = schema_version >= 6
        && selector.as_object().is_some_and(|sel| {
            sel.len() == 2
                && sel.get("types") == Some(&json!(["land"]))
                && sel
                    .get("subtypes_any")
                    .and_then(basic_land_subtype_pair)
                    .is_some_and(|pair| {
                        basic_land_subtype_pair(search_types).as_ref() == Some(&pair)
                    })
        });
    let selector_corroborated = (is_basic_selector && search_types == &json!(["basic land"]))
        || is_subtype_pair_selector;
    if !selector_corroborated {
        return false;
    }
    let dest = map.get("destination").and_then(Value::as_str);
    let tapped_bf = map.len() == 7
        && dest == Some("battlefield")
        && map.get("enters_tapped_override") == Some(&json!(true));
    let untapped_bf = schema_version >= 6
        && map.len() == 6
        && dest == Some("battlefield")
        && !map.contains_key("enters_tapped_override");
    let hand_revealed = schema_version >= 6
        && is_basic_selector
        && map.len() == 7
        && dest == Some("hand")
        && map.get("reveal") == Some(&json!(true));
    tapped_bf || untapped_bf || hand_revealed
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
    if let Some(version) = choice.get("sacrifice_schema_version") {
        compact.insert("sacrifice_schema_version".into(), version.clone());
    }
    if let Some(version) = choice.get("return_schema_version") {
        compact.insert("return_schema_version".into(), version.clone());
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

fn lower_single_selected_choice(
    ability: &AbilityIR,
    choice: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<(Value, ObjectCost)> {
    let has_predicate = choice.contains_key("predicate");
    let has_tap_version = choice.contains_key("tap_schema_version");
    let has_sacrifice_version = choice.contains_key("sacrifice_schema_version");
    let has_return_version = choice.contains_key("return_schema_version");
    let expected_len = BASE_CHOICE_KEYS.len()
        + usize::from(has_predicate)
        + usize::from(has_tap_version)
        + usize::from(has_sacrifice_version)
        + usize::from(has_return_version);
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
    if has_sacrifice_version {
        let sac_version =
            exact_u32(&choice["sacrifice_schema_version"], "sacrifice_schema_version")?;
        if row.operation != SelectedOperation::Sacrifice
            || !has_predicate
            || !choice["card_type"].is_null()
            || !matches!(sac_version, 8 | 80)
        {
            return Err(LoweringError::native(
                "sacrifice_schema_version requires a predicated selected sacrifice cost with version 8 or 80",
            ));
        }
    }
    if has_return_version {
        let ret_version = exact_u32(&choice["return_schema_version"], "return_schema_version")?;
        if row.operation != SelectedOperation::ReturnToOwnerHand
            || !has_predicate
            || !choice["card_type"].is_null()
            || ret_version != 7
        {
            return Err(LoweringError::native(
                "return_schema_version requires a predicated selected return cost with version 7",
            ));
        }
    }
    let count = exact_u16(&choice["count"], "selected cost count")?;
    let mut another = exact_bool(&choice["another"], "selected cost another")?;
    if count < row.min_count
        || choice["zone"].as_str() != Some(row.zone)
        || row
            .capability
            .is_some_and(|cap| !ability.has_capability(cap))
    {
        return Err(LoweringError::native(
            "selected activation cost lacks exact count, zone, or capability proof",
        ));
    }
    if row.require_another {
        another = true;
    }
    let compact = expected_compact_choice(choice);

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
        return Ok((compact, ObjectCost::Sacrifice { predicate }));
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
    Ok((compact, ObjectCost::Selected { term }))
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
    if list.len() > 1 && schema_version < 6 {
        return Err(LoweringError::native(
            "selected activation costs require exactly one closed choice entry",
        ));
    }
    let mut compacts = Vec::with_capacity(list.len());
    let mut objects = Vec::with_capacity(list.len());
    for entry in list {
        let choice = entry.as_object().ok_or_else(|| {
            LoweringError::native("selected activation costs require exactly one closed choice entry")
        })?;
        let (compact, object_cost) = lower_single_selected_choice(ability, choice, schema_version)?;
        compacts.push(compact);
        objects.push(object_cost);
    }
    if ability
        .cost_schema
        .as_ref()
        .and_then(|schema| schema.get("choices"))
        != Some(&Value::Array(compacts))
    {
        return Err(LoweringError::native(
            "selected activation cost differs from its bound cost_schema",
        ));
    }
    let spec = CostSpec {
        objects,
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
        || !catalog_matches(catalog, Value::Object(expected))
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

fn lower_typecycling(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6
        || ability.active_zone != "hand"
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.destination.is_some()
        || ability.handlers.len() != 2
        || ability.target_schema.is_some()
        || ability.effects.len() != 1
        || !ability.has_capability(TYPECYCLING_CAPABILITY)
    {
        return Err(LoweringError::native(
            "only fixed typecycling from the payer's hand is supported",
        ));
    }
    let typecycling = ability
        .handlers
        .iter()
        .find(|h| handler_id(h) == Some(TYPECYCLING))
        .ok_or_else(|| {
            LoweringError::native("Typecycling requires its source and pinned ability catalog")
        })?;
    let catalog = ability
        .handlers
        .iter()
        .find(|h| handler_id(h) == Some(CATALOG))
        .ok_or_else(|| {
            LoweringError::native("Typecycling requires its source and pinned ability catalog")
        })?;
    let encoded = parse_handler_envelope(typecycling, TYPECYCLING, 1, None, "Typecycling")?;
    let expected_keys = [
        "ability_id",
        "line_index",
        "oracle_line",
        "cost_text",
        "mana_cost",
        "label",
        "search_selector",
    ];
    if encoded.len() != expected_keys.len()
        || !expected_keys.iter().all(|k| encoded.contains_key(*k))
    {
        return Err(LoweringError::native(
            "Typecycling operand adds an unsupported price, selector, or access clause",
        ));
    }
    let label = exact_str(&encoded["label"], "Typecycling label")?;
    if label.is_empty() {
        return Err(LoweringError::native(
            "Typecycling label must be a non-empty string",
        ));
    }
    let mana = checked_mana_vector(&encoded["mana_cost"], false, "Typecycling mana_cost")?;
    let effect = ability.effects[0].as_object().ok_or_else(|| {
        LoweringError::native("Typecycling effect must be a closed library search object")
    })?;
    let effect_keys = [
        "op",
        "zone",
        "count",
        "selector",
        "destination",
        "reveal",
        "shuffle_after",
    ];
    if effect.len() != effect_keys.len()
        || !effect_keys.iter().all(|k| effect.contains_key(*k))
        || effect.get("op").and_then(Value::as_str) != Some("search")
        || effect.get("zone").and_then(Value::as_str) != Some("library")
        || effect.get("destination").and_then(Value::as_str) != Some("hand")
        || effect.get("reveal") != Some(&json!(true))
        || effect.get("shuffle_after") != Some(&json!(true))
        || effect.get("count") != Some(&json!({"minimum": 1, "maximum": 1}))
        || effect.get("selector") != Some(&encoded["search_selector"])
    {
        return Err(LoweringError::native(
            "Typecycling search effect differs from its handler selector or fixed hand-reveal shape",
        ));
    }
    let raw = catalog
        .get("ability")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("malformed Typecycling catalog operands"))?;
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
        || !catalog_matches(catalog, Value::Object(expected))
    {
        return Err(LoweringError::native(
            "Typecycling's exact hand discard and fixed mana catalog disagree",
        ));
    }
    stack_activation(
        ActivationAccess::CyclingHand,
        ActivationTiming::Priority,
        base_cost(mana, false, false),
        ActivationRequirements::default(),
        None,
    )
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
    let builtin_key_ok = raw.get("builtin_semantic_key").and_then(Value::as_str)
        == Some(ability.key.as_str())
        || is_verified_gain_life_builtin_key(ctx, ability, raw, flags);
    if ctx.schema_version < 6
        || ability.active_zone != "hand"
        || raw.get("zones") != Some(&json!(["hand"]))
        || raw.get("discard_source") != Some(&json!(true))
        || flags.tap_source
        || flags.sacrifice_source
        || raw.get("exile_source") != Some(&json!(false))
        || flags.mana_ability
        || !builtin_key_ok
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

fn level_up_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
    flags: ActivationFlags,
    descriptor: &Value,
) -> LoweringResult<ActivationCost> {
    if ctx.schema_version < 6
        || ability.event != "activate"
        || ability.active_zone != "battlefield"
        || !ability.has_capability(COUNTER_KEYWORD_CAPABILITY)
    {
        return Err(LoweringError::native(
            "Level up activation requires schema-v6 battlefield authority",
        ));
    }
    let spec = parse_handler_envelope(
        descriptor,
        FIXED_COUNTER_KEYWORD,
        1,
        None,
        "Level up activation",
    )?;
    let (expected_tap, expected_counter) = match spec.get("mechanic").and_then(Value::as_str) {
        Some("level up") => (false, "level"),
        Some("outlast") => (true, "+1/+1"),
        _ => {
            return Err(LoweringError::native(
                "Level up activation catalog, cost, or effect differs from its fixed-counter-keyword spec",
            ));
        }
    };
    let mana_json = mana_cost_to_json(mana);
    let expected_cost = expected_cost_schema(
        &mana_json,
        &meta.cost_text,
        expected_tap,
        false,
        false,
        false,
        0,
        None,
        raw.get("source_counter_removal_cost"),
        None,
        None,
        None,
        None,
    );
    let expected_effect = json!({
        "op": "place_counters",
        "counter": expected_counter,
        "amount": 1,
        "card": "$source.zone_object",
        "source": "$source",
    });
    let spec_cost_text = spec.get("cost_text").and_then(Value::as_str);
    let cost_text_matches = match expected_tap {
        false => spec_cost_text == Some(meta.cost_text.as_str()),
        true => {
            spec_cost_text == Some(meta.cost_text.as_str())
                || spec_cost_text.is_some_and(|s| {
                    format!("{s}, {{T}}") == meta.cost_text
                        && matches!(
                            parse_printed_mana_cost(Some(s)),
                            Ok((parsed, complex)) if complex.is_empty() && parsed == mana
                        )
                })
        }
    };
    if spec.len() != 7
        || spec.get("amount") != Some(&json!(1))
        || spec.get("ability_id").and_then(Value::as_str) != Some(meta.ability_id.as_str())
        || spec.get("line_index").and_then(Value::as_u64) != Some(u64::from(meta.line_index))
        || spec.get("oracle_line").and_then(Value::as_str) != Some(meta.oracle_line.as_str())
        || !cost_text_matches
        || spec.get("mana_cost") != Some(&mana_json)
        || !mana_is_nonzero(mana)
        || !flags.sorcery_speed
        || flags.mana_ability
        || flags.tap_source != expected_tap
        || flags.sacrifice_source
        || raw.get("discard_source") != Some(&json!(false))
        || raw.get("exile_source") != Some(&json!(false))
        || raw.get("untap_source") != Some(&json!(false))
        || raw.get("life_payment") != Some(&json!(0))
        || raw.get("energy_payment") != Some(&json!(0))
        || raw.get("loyalty_delta").is_some_and(|v| !v.is_null())
        || raw.get("crew_threshold").is_some_and(|v| !v.is_null())
        || raw.get("target_schema").is_some_and(|v| !v.is_null())
        || ability.target_schema.is_some()
        || raw.get("builtin_semantic_key").and_then(Value::as_str) != Some(ability.key.as_str())
        || ability.cost_schema.as_ref() != Some(&expected_cost)
        || ability.effects != [expected_effect]
    {
        return Err(LoweringError::native(
            "Level up activation catalog, cost, or effect differs from its fixed-counter-keyword spec",
        ));
    }
    Ok(base_cost(mana, expected_tap, false))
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
    catalog_cost_text: Option<&str>,
    catalog_mana: Option<ManaCost>,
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
    let schema_cost_text = if let Some(cat_text) = catalog_cost_text {
        let expected_cat_text = format!("{cost_text}, exile this card from your graveyard");
        if cat_text != expected_cat_text || catalog_mana != Some(mana) {
            return Err(LoweringError::native(
                "Encore catalog cost differs from its verified descriptor",
            ));
        }
        expected_cat_text
    } else {
        cost_text.to_string()
    };
    let expected_cost = expected_cost_schema(
        &mana_cost_to_json(mana),
        &schema_cost_text,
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
        ActivationCost {
            exile_source: true,
            ..base_cost(mana, false, false)
        },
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
        ActivationCost {
            exile_source: true,
            ..base_cost(mana, false, false)
        },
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
        if ability
            .handlers
            .iter()
            .any(|row| handler_id(row) == Some(TYPECYCLING))
        {
            return lower_typecycling(ctx, ability).map(Some);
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
            if let Some(search) = raw.get("library_search_types") {
                if search != &json!([]) {
                    if ctx.schema_version < 6
                        || search != &json!(["basic land"])
                        || flags.mana_ability
                        || flags.sorcery_speed
                        || ability.target_schema.is_some()
                        || ability.effects.len() != 1
                        || !is_fixed_basic_land_search(
                            &ability.effects[0],
                            search,
                            ctx.schema_version,
                        )
                    {
                        return Err(LoweringError::native(
                            "Channel basic-land search body was not corroborated",
                        ));
                    }
                    expected.insert("library_search_types".into(), search.clone());
                }
            }
            if !catalog_matches(catalog, Value::Object(expected)) {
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
                exile_source: false,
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
                Some(ENCORE) => {
                    return encore_activation(ctx, ability, authorities[0], None, None).map(Some);
                }
                _ => {}
            }
        }
        if catalogs.len() == 1 && authorities.len() == 1 {
            match handler_id(authorities[0]) {
                Some(UNEARTH) => {
                    let catalog = catalogs[0];
                    let (_raw, _meta, _mana, flags, mut expected) =
                        parse_catalog_context(ctx, ability, catalog, "Unearth activation")?;
                    expected.insert("zones".into(), json!(["graveyard"]));
                    if !flags.sorcery_speed
                        || flags.tap_source
                        || flags.sacrifice_source
                        || flags.mana_ability
                        || !catalog_matches(catalog, Value::Object(expected))
                    {
                        return Err(LoweringError::native(
                            "Unearth activation catalog retains an unported field",
                        ));
                    }
                    return unearth_activation(ctx, ability, authorities[0]).map(Some);
                }
                Some(ENCORE) => {
                    let catalog = catalogs[0];
                    let (_raw, meta, mana, flags, mut expected) =
                        parse_catalog_context(ctx, ability, catalog, "Encore activation")?;
                    expected.insert("zones".into(), json!(["graveyard"]));
                    expected.insert("exile_source".into(), json!(true));
                    if !flags.sorcery_speed
                        || flags.tap_source
                        || flags.sacrifice_source
                        || flags.mana_ability
                        || !catalog_matches(catalog, Value::Object(expected))
                    {
                        return Err(LoweringError::native(
                            "Encore activation catalog retains an unported field",
                        ));
                    }
                    return encore_activation(
                        ctx,
                        ability,
                        authorities[0],
                        Some(&meta.cost_text),
                        Some(mana),
                    )
                    .map(Some);
                }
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
            if !catalog_matches(catalog, Value::Object(expected)) {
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

const ALLOWED_GRANTED_CHOICE_KEYS: &[&str] = &["k", "n", "z", "t", "other", "q"];

const ALLOWED_GRANTED_COST_SCHEMA_KEYS: &[&str] = &[
    "mana",
    "tap_source",
    "sacrifice_source",
    "exile_source",
    "discard_source",
    "untap_source",
    "life_payment",
    "energy_payment",
    "loyalty_delta",
    "complex_symbols",
    "choices",
    "uncompiled_costs",
    "text",
    "source_counter_removal_cost",
    "activation_limit",
    "activation_conditions",
    "sorcery_speed",
    "mana_ability",
];

fn is_catalogless_granted_battlefield_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> bool {
    if ctx.schema_version < 6
        || ability.event != "activate"
        || ability.active_zone != "battlefield"
        || ability.destination.is_some()
        || ability.trigger_limit.is_some()
        || ability.event_condition.is_some()
        || !ability.handlers.is_empty()
    {
        return false;
    }
    let Some(face) = ctx.face else {
        return false;
    };
    let granted_prefix = format!("ability:granted:{}:", face.face_id);
    ctx.is_current_face(ability)
        && ability.ability_id.starts_with(&granted_prefix)
        && ability.ability_id.len() > granted_prefix.len()
}

fn compact_choice_to_verbose(compact: &Map<String, Value>) -> LoweringResult<Map<String, Value>> {
    if compact
        .keys()
        .any(|key| !ALLOWED_GRANTED_CHOICE_KEYS.contains(&key.as_str()))
        || !compact.contains_key("k")
        || !compact.contains_key("n")
        || !compact.contains_key("z")
    {
        return Err(LoweringError::native(
            "catalogless granted activation choice retains an unported or missing field",
        ));
    }
    let another = match compact.get("other") {
        None | Some(Value::Null) => false,
        Some(Value::Bool(flag)) => *flag,
        Some(value) if value == &json!(1) => true,
        Some(_) => {
            return Err(LoweringError::native(
                "catalogless granted activation choice 'other' must be 1 or boolean",
            ));
        }
    };
    let mut verbose = Map::new();
    verbose.insert("kind".into(), compact["k"].clone());
    verbose.insert("count".into(), compact["n"].clone());
    verbose.insert("zone".into(), compact["z"].clone());
    verbose.insert(
        "card_type".into(),
        compact.get("t").cloned().unwrap_or(Value::Null),
    );
    verbose.insert("another".into(), json!(another));
    if let Some(predicate) = compact.get("q") {
        verbose.insert("predicate".into(), predicate.clone());
    }
    Ok(verbose)
}

fn lower_compact_granted_choices(
    ability: &AbilityIR,
    cost_map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<Option<CostSpec>> {
    let Some(choices_value) = cost_map.get("choices").filter(|v| !v.is_null()) else {
        return Ok(None);
    };
    let list = choices_value.as_array().ok_or_else(|| {
        LoweringError::native("catalogless granted activation choices must be a JSON array")
    })?;
    if list.is_empty() {
        return Ok(None);
    }
    let mut objects = Vec::with_capacity(list.len());
    for entry in list {
        let compact = entry.as_object().ok_or_else(|| {
            LoweringError::native("catalogless granted activation choice must be an object")
        })?;
        let verbose = compact_choice_to_verbose(compact)?;
        let (roundtrip, object_cost) =
            lower_single_selected_choice(ability, &verbose, schema_version)?;
        if &roundtrip != entry {
            return Err(LoweringError::native(
                "catalogless granted activation choice differs from canonical compact encoding",
            ));
        }
        objects.push(object_cost);
    }
    let spec = CostSpec {
        objects,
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

fn lower_catalogless_granted_with_choices(
    ability: &AbilityIR,
    cost_map: &Map<String, Value>,
    supplemental: &CostSpec,
) -> LoweringResult<AbilityKind> {
    if ability.effects.is_empty() {
        return Err(LoweringError::native(
            "catalogless granted activation requires non-empty effects",
        ));
    }
    for key in cost_map.keys() {
        if !ALLOWED_GRANTED_COST_SCHEMA_KEYS.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "catalogless granted activation cost_schema retains unported field {key:?}"
            )));
        }
    }
    let mana = checked_mana_vector(
        cost_map
            .get("mana")
            .ok_or_else(|| LoweringError::native("granted activation cost_schema missing mana"))?,
        true,
        "granted activation mana",
    )?;
    let tap_source = exact_bool(
        cost_map.get("tap_source").ok_or_else(|| {
            LoweringError::native("granted activation cost_schema missing tap_source")
        })?,
        "tap_source",
    )?;
    let sacrifice_source = exact_bool(
        cost_map.get("sacrifice_source").ok_or_else(|| {
            LoweringError::native("granted activation cost_schema missing sacrifice_source")
        })?,
        "sacrifice_source",
    )?;
    let exile_source = match cost_map.get("exile_source") {
        None | Some(Value::Null) => false,
        Some(value) => exact_bool(value, "exile_source")?,
    };
    if exile_source && sacrifice_source {
        return Err(LoweringError::native(
            "catalogless granted activation cannot set both exile_source and sacrifice_source",
        ));
    }
    for flag_key in ["discard_source", "untap_source", "mana_ability"] {
        if let Some(value) = cost_map.get(flag_key).filter(|v| !v.is_null()) {
            if exact_bool(value, flag_key)? {
                return Err(LoweringError::native(format!(
                    "catalogless granted activation does not admit {flag_key:?} = true"
                )));
            }
        }
    }
    for list_key in ["complex_symbols", "uncompiled_costs", "activation_conditions"] {
        match cost_map.get(list_key) {
            None | Some(Value::Null) => {}
            Some(Value::Array(items)) if items.is_empty() => {}
            Some(_) => {
                return Err(LoweringError::native(format!(
                    "catalogless granted activation with choices retains unported cost field {list_key:?}"
                )));
            }
        }
    }
    for null_key in ["loyalty_delta", "source_counter_removal_cost", "activation_limit"] {
        if cost_map.get(null_key).is_some_and(|v| !v.is_null()) {
            return Err(LoweringError::native(format!(
                "catalogless granted activation with choices does not admit {null_key:?}"
            )));
        }
    }
    if let Some(energy) = cost_map.get("energy_payment").filter(|v| !v.is_null()) {
        if exact_u32(energy, "energy_payment")? > 0 {
            return Err(LoweringError::native(
                "catalogless granted activation does not admit energy_payment",
            ));
        }
    }
    let life_payment = match cost_map.get("life_payment") {
        None | Some(Value::Null) => 0,
        Some(value) => exact_u32(value, "life_payment")?,
    };
    if let Some(text) = cost_map.get("text").filter(|v| !v.is_null()) {
        let _ = exact_str(text, "cost_schema.text")?;
    }
    let sorcery_speed = match cost_map.get("sorcery_speed") {
        None | Some(Value::Null) => false,
        Some(value) => exact_bool(value, "sorcery_speed")?,
    };
    let timing = if sorcery_speed {
        ActivationTiming::Sorcery
    } else {
        ActivationTiming::Priority
    };
    let cost = ActivationCost {
        mana,
        tap_source,
        sacrifice_source,
        exile_source,
        life_payment,
        loyalty_delta: None,
        crew_power: None,
    };
    stack_activation(
        ActivationAccess::BattlefieldController,
        timing,
        cost,
        ActivationRequirements::default(),
        Some(supplemental),
    )
}

/// Lower selected object activation costs (sacrifice/discard/exile/tap) for a schema-v5+ activation.
pub fn lower_object_costs(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<CostSpec>> {
    if ctx.schema_version < 5 || ability.event != "activate" {
        return Ok(None);
    }
    if is_catalogless_granted_battlefield_activation(ctx, ability) {
        let cost_map = ability
            .cost_schema
            .as_ref()
            .and_then(Value::as_object)
            .ok_or_else(|| {
                LoweringError::native(
                    "catalogless granted activation requires a typed cost_schema object",
                )
            })?;
        return lower_compact_granted_choices(ability, cost_map, ctx.schema_version);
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

    if catalogs.is_empty()
        && authorities.is_empty()
        && is_catalogless_granted_battlefield_activation(ctx, ability)
    {
        let cost_map = ability
            .cost_schema
            .as_ref()
            .and_then(Value::as_object)
            .ok_or_else(|| {
                LoweringError::native(
                    "catalogless granted activation requires a typed cost_schema object",
                )
            })?;
        if let Some(supplemental) =
            lower_compact_granted_choices(ability, cost_map, ctx.schema_version)?
        {
            return lower_catalogless_granted_with_choices(ability, cost_map, &supplemental)
                .map(Some);
        }
        return super::w9_activation_granted::lower_catalogless_granted_activation(ctx, ability);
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
        if attachment == AttachmentActivation::ReconfigureUnattach
            && raw.get("activation_conditions") == Some(&reconfigure_unattach_condition())
        {
            expected_reconfig.insert(
                "activation_conditions".into(),
                reconfigure_unattach_condition(),
            );
        }
        if !authorities.is_empty() || !catalog_matches(catalog, Value::Object(expected_reconfig))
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
        if !catalog_matches(catalog, Value::Object(expected)) {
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

    // Catalog-wrapped Level up activation (schema-v6, `CounterKind::Level`).
    if ctx.schema_version >= 6
        && authorities.len() == 1
        && handler_id(authorities[0]) == Some(FIXED_COUNTER_KEYWORD)
    {
        if !catalog_matches(catalog, Value::Object(expected)) {
            return Err(LoweringError::native(
                "Level up activation catalog retains an unported field",
            ));
        }
        let cost =
            level_up_activation(ctx, ability, raw, &meta, mana, flags, authorities[0])?;
        return stack_activation(
            ActivationAccess::BattlefieldController,
            ActivationTiming::Sorcery,
            cost,
            ActivationRequirements::default(),
            None,
        )
        .map(Some);
    }

    let exile_source = match raw.get("exile_source") {
        None | Some(Value::Null) => false,
        Some(value) => exact_bool(value, "exile_source")?,
    };
    if exile_source {
        if ctx.schema_version < 6
            || flags.mana_ability
            || flags.sacrifice_source
            || (graveyard && flags.tap_source)
            || raw.get("discard_source") == Some(&json!(true))
            || raw.get("untap_source") == Some(&json!(true))
        {
            return Err(LoweringError::native(
                "exile_source requires a schema-v6 battlefield or graveyard stack ability without sacrifice_source",
            ));
        }
        expected.insert("exile_source".into(), json!(true));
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
            if exile_source && ctx.schema_version >= 6 {
                if !authorities.is_empty() {
                    return Err(LoweringError::native(
                        "graveyard exile_source activation cannot carry an unported authority handler",
                    ));
                }
                access = ActivationAccess::GraveyardOwner;
                expected.insert("zones".into(), json!(["graveyard"]));
            } else {
                if authorities.len() != 1 {
                    return Err(LoweringError::native(
                        "graveyard activation requires its unique self-return authority",
                    ));
                }
                access = own_graveyard_return(ability, authorities[0], raw, mana)?;
                expected.insert("zones".into(), json!(["graveyard"]));
            }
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
            let options = price_options(
                ctx,
                ability,
                raw_options,
                raw.get("complex_symbols"),
                mana,
                &meta.cost_text,
                flags.tap_source,
            )?;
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

        if flags.mana_ability
            && authorities.len() == 1
            && handler_id(authorities[0]) == Some(FIXED_RESULT)
        {
            if let Some(raw_result) = raw.get("fixed_mana_result") {
                let handler_result = authorities[0]
                    .get("ability")
                    .and_then(Value::as_object)
                    .and_then(|body| body.get("result"));
                if handler_result == Some(raw_result)
                    && raw_result.get("kind").and_then(Value::as_str) == Some("damage_controller")
                {
                    expected.insert("fixed_mana_result".into(), raw_result.clone());
                }
            }
        }

        let is_conditional_mana_candidate = flags.mana_ability
            && !graveyard
            && supplemental.is_none()
            && !flags.sacrifice_source
            && !exile_source
            && flags.tap_source
            && mana.generic == 0
            && mana.colored == [0; 6]
            && loyalty_delta.is_none()
            && requirements.condition.is_some()
            && requirements.source_counter.is_none()
            && requirements.limit.is_none()
            && requirements.extra_limits.is_empty()
            && requirements.price_options.is_empty()
            && requirements.attachment.is_none()
            && requirements.mana_self_damage.is_none();
        if (!requirements.is_empty() || supplemental.is_some())
            && (graveyard || (flags.mana_ability && !is_conditional_mana_candidate))
        {
            if !graveyard && flags.mana_ability {
                if let Some(result) =
                    super::w7_inst_mana::try_lower_w8_mana_condition(ctx.schema_version, raw)
                {
                    let err = match result {
                        Err(err) => err,
                        Ok(_) => LoweringError::native(
                            "admitted mana condition spec requires catalog verification before lowering",
                        ),
                    };
                    return Err(LoweringError::native(format!(
                        "this activation's checked conditions or selected prices require a battlefield stack ability ({})",
                        err.message
                    )));
                }
            }
            return Err(LoweringError::native(
                "this activation's checked conditions or selected prices require a battlefield stack ability",
            ));
        }
    }

    if let Some(search) = raw.get("library_search_types") {
        if search != &json!([]) {
            let is_basic_list = search == &json!(["basic land"]);
            let is_subtype_pair =
                ctx.schema_version >= 6 && basic_land_subtype_pair(search).is_some();
            let effect_tapped_bf = ability.effects.len() == 1
                && ability.effects[0]
                    .as_object()
                    .is_some_and(|map| {
                        map.get("destination").and_then(Value::as_str) == Some("battlefield")
                            && map.get("enters_tapped_override") == Some(&json!(true))
                    });
            let sac_ok = flags.sacrifice_source
                || (ctx.schema_version >= 6
                    && is_basic_list
                    && flags.tap_source
                    && mana_is_nonzero(mana)
                    && effect_tapped_bf);
            if ctx.schema_version < 4
                || (!is_basic_list && !is_subtype_pair)
                || flags.mana_ability
                || flags.sorcery_speed
                || (ctx.schema_version < 5 && !flags.tap_source)
                || !sac_ok
                || ability.target_schema.is_some()
                || ability.effects.len() != 1
                || !is_fixed_basic_land_search(&ability.effects[0], search, ctx.schema_version)
            {
                return Err(LoweringError::native(
                    "the activation's exact typed basic-land search body was not corroborated",
                ));
            }
            expected.insert("library_search_types".into(), search.clone());
        }
    }

    let expected_ability = Value::Object(expected);
    let expected_catalog = catalog_envelope(expected_ability.clone());
    if !catalog_matches(catalog, expected_ability) {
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
        exile_source,
        life_payment,
        loyalty_delta,
        crew_power: None,
    };

    let spend_restriction = match raw.get("mana_spend_restriction").filter(|v| !v.is_null()) {
        None => None,
        Some(value) => Some(parse_mana_spend_restriction(
            ctx.schema_version,
            value,
            flags.mana_ability,
            ability.has_capability(RESTRICTED_MANA_CAPABILITY),
        )?),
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
                return Ok(Some(AbilityKind::GrantedEquip { activation }));
            }
        }
    }

    let has_price_options = !requirements.price_options.is_empty();
    let limit_wire = raw.get("activation_limit").and_then(Value::as_str);
    let mut expected_cost = expected_cost_schema(
        &mana_json,
        &meta.cost_text,
        flags.tap_source,
        flags.sacrifice_source,
        false,
        exile_source,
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
    if let Some(public_activation) = ability
        .cost_schema
        .as_ref()
        .and_then(|schema| schema.get("public_activation"))
    {
        if is_valid_public_activation_marker(public_activation, flags.sorcery_speed) {
            if let Some(obj) = expected_cost.as_object_mut() {
                obj.insert("public_activation".into(), public_activation.clone());
            }
        }
    }
    let allow_sorcery_stack = ctx.schema_version >= 6
        && !flags.mana_ability
        && ((!graveyard && access == ActivationAccess::BattlefieldController)
            || (graveyard && exile_source && access == ActivationAccess::GraveyardOwner));
    let verified_equip_key = is_verified_equip_builtin_key(ctx, ability, raw, flags);
    let builtin_key_ok = raw.get("builtin_semantic_key").and_then(Value::as_str)
        == Some(ability.key.as_str())
        || is_verified_gain_life_builtin_key(ctx, ability, raw, flags)
        || verified_equip_key;
    let cost_schema_ok = ability.cost_schema.as_ref() == Some(&expected_cost)
        || compact_cost_schema_matches(
            ability.cost_schema.as_ref(),
            mana,
            flags,
            exile_source,
            life_payment,
            loyalty_delta,
            has_price_options,
            supplemental.is_some(),
            requirements.source_counter.is_some(),
            limit_wire.is_some(),
        );
    if !builtin_key_ok
        || !cost_schema_ok
        || ability.target_schema.as_ref().unwrap_or(&Value::Null)
            != raw.get("target_schema").unwrap_or(&Value::Null)
        || (flags.sorcery_speed && loyalty_delta.is_none() && !allow_sorcery_stack)
    {
        return Err(LoweringError::native(
            "activation price, targets or timing differ from source declarations",
        ));
    }

    if flags.mana_ability {
        if ctx.schema_version >= 6
            && !flags.tap_source
            && !flags.sorcery_speed
            && ability.target_schema.is_none()
        {
            let activation = super::w7_inst_mana::lower_tap_free_mana_activation(
                ctx.schema_version,
                raw,
                &ability.effects,
            )
            .map_err(|err| {
                LoweringError::native(format!(
                    "the admitted mana source requires a closed tap price and no result rider ({})",
                    err.message
                ))
            })?;
            if authorities.len() != 1
                || !ability.effects.is_empty()
                || chosen_output.is_some()
                || spend_restriction.is_some()
                || !requirements.is_empty()
                || supplemental.is_some()
            {
                return Err(LoweringError::native(
                    "the admitted mana source requires a closed tap price and no result rider",
                ));
            }
            let (expected_output, self_damage) = lower_mana_result(
                ctx,
                ability,
                authorities[0],
                raw,
                &meta,
                mana,
                flags.tap_source,
                flags.sacrifice_source,
                life_payment,
            )?;
            if self_damage.is_some()
                || activation.result != ActivationResult::Mana(expected_output)
                || activation.cost != cost
            {
                return Err(LoweringError::native(
                    "tap-free mana activation differs from its authoritative handler",
                ));
            }
            activation
                .validate(None)
                .map_err(LoweringError::native)?;
            return Ok(Some(AbilityKind::Activated { activation }));
        }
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
        if mana_is_nonzero(mana) {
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
        let timing = if flags.sorcery_speed {
            ActivationTiming::Sorcery
        } else {
            ActivationTiming::Priority
        };
        if raw.get("fixed_mana_outputs") != Some(&json!([]))
            || raw.get("color_set_mana_output") != Some(&Value::Null)
            || spend_restriction.is_some()
            || (ability.effects.is_empty()
                && !(ctx.schema_version >= 6 && !ability.modes.is_empty()))
        {
            return Err(LoweringError::native(
                "other-zone stack activation requires a closed non-mana body and effect",
            ));
        }
        return stack_activation(
            access,
            timing,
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

    let aura_self_bounce = authorities.len() == 1
        && handler_id(authorities[0]) == Some(SELF_ZONE_MOVE)
        && is_aura_self_bounce_return(
            ctx,
            ability,
            authorities[0],
            raw,
            mana,
            flags,
            exile_source,
            life_payment,
            loyalty_delta,
            &requirements,
            supplemental.as_ref(),
        );

    if (ability.handlers.len() != 1 && !aura_self_bounce)
        || raw.get("fixed_mana_outputs") != Some(&json!([]))
        || raw.get("color_set_mana_output") != Some(&Value::Null)
        || (!flags.tap_source
            && !flags.sacrifice_source
            && !exile_source
            && !mana_is_nonzero(mana)
            && life_payment == 0
            && supplemental.is_none()
            && requirements.source_counter.is_none()
            && !has_price_options)
        || (ability.effects.is_empty()
            && !(ctx.schema_version >= 6 && !ability.modes.is_empty()))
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
    if verified_equip_key && requirements.attachment.is_none() {
        requirements.attachment = Some(AttachmentActivation::Equip);
    }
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
        seed.insert("builtin_semantic_key".into(), json!(&key));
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
        assert!(
            activation_limit_value(&ctx, &program.abilities[0], &json!("power_up_once"))
                .unwrap_err()
                .message
                .contains("power_up_once")
        );
        let once_obj_ability = AbilityIR {
            capability_dependencies: vec![ONCE_PER_OBJECT_CAPABILITY.to_string()],
            ..AbilityIR::default()
        };
        let (once_obj_record, once_obj_program) = base_ctx("Artifact", vec![once_obj_ability]);
        let once_obj_v5 = LoweringContext::new(&once_obj_record, &once_obj_program, 5);
        assert!(
            activation_limit_value(
                &once_obj_v5,
                &once_obj_program.abilities[0],
                &json!("once_per_object"),
            )
            .is_err()
        );
        let once_obj_v6 = LoweringContext::new(&once_obj_record, &once_obj_program, 6);
        assert_eq!(
            activation_limit_value(
                &once_obj_v6,
                &once_obj_program.abilities[0],
                &json!("once_per_object"),
            )
            .unwrap(),
            Some(ActivationUseLimit::OncePerObject)
        );
        let mut once_obj_reqs = ActivationRequirements::default();
        push_activation_limit(&mut once_obj_reqs, ActivationUseLimit::OncePerObject).unwrap();
        push_activation_limit(&mut once_obj_reqs, ActivationUseLimit::YourTurnOnly).unwrap();
        assert_eq!(once_obj_reqs.limit, Some(ActivationUseLimit::OncePerObject));
        assert_eq!(
            once_obj_reqs.extra_limits,
            vec![ActivationUseLimit::YourTurnOnly]
        );
        // Re-pushing the same limit is idempotent and does not duplicate it.
        push_activation_limit(&mut once_obj_reqs, ActivationUseLimit::OncePerObject).unwrap();
        assert_eq!(once_obj_reqs.limit, Some(ActivationUseLimit::OncePerObject));
        assert_eq!(
            once_obj_reqs.extra_limits,
            vec![ActivationUseLimit::YourTurnOnly]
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
        let snow = expand_complex_price_options(zero_mana(), &["S".to_string()]).unwrap();
        assert_eq!(
            snow,
            vec![ActivationPriceOption {
                id: PriceOptionId(0),
                mana: zero_mana(),
                life: 0,
                snow: 1,
            }]
        );

        // Fixed-alternative mana options (e.g. Skeleton Shard `{3}, {T} or {B}, {T}`).
        let generic_three = ManaCost {
            generic: 3,
            colored: [0; 6],
        };
        let black_one = ManaCost {
            generic: 0,
            colored: [0, 0, 1, 0, 0, 0],
        };
        let shard_opts = vec![
            json!({
                "id": "fixed-alternative:1",
                "life_payment": 0,
                "requirements": mana_cost_to_json(generic_three),
                "schema_version": 1,
                "snow_payment": 0,
            }),
            json!({
                "id": "fixed-alternative:2",
                "life_payment": 0,
                "requirements": mana_cost_to_json(black_one),
                "schema_version": 1,
                "snow_payment": 0,
            }),
        ];
        let parsed_shard = derive_fixed_alternative_price_options(
            "{3}, {T} or {B}, {T}",
            generic_three,
            true,
            &shard_opts,
        )
        .unwrap();
        assert_eq!(parsed_shard.len(), 2);
        assert_eq!(parsed_shard[0].id, PriceOptionId(0));
        assert_eq!(parsed_shard[0].mana, generic_three);
        assert_eq!(parsed_shard[1].id, PriceOptionId(1));
        assert_eq!(parsed_shard[1].mana, black_one);
        // Mismatched tap tail, wrong base mana, and untap `{Q}` fail closed.
        assert!(derive_fixed_alternative_price_options(
            "{3}, {T} or {B}",
            generic_three,
            true,
            &shard_opts,
        )
        .is_err());
        assert!(derive_fixed_alternative_price_options(
            "{3}, {T} or {B}, {T}",
            black_one,
            true,
            &shard_opts,
        )
        .is_err());
        assert!(derive_fixed_alternative_price_options(
            "{3}, {Q} or {B}, {Q}",
            generic_three,
            false,
            &shard_opts,
        )
        .is_err());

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

    #[test]
    fn lowers_fixed_mana_result_self_damage_and_rejects_mismatch() {
        let flags = ActivationFlags {
            tap_source: true,
            sacrifice_source: false,
            mana_ability: true,
            sorcery_speed: false,
        };
        let modes = json!([
            { "bundle": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0 } },
        ]);
        let result = json!({
            "schema_version": 1,
            "kind": "damage_controller",
            "amount": 1,
        });
        let handler = json!({
            "handler_id": FIXED_RESULT,
            "schema_version": 2,
            "event": "activate",
            "ability": {
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": "{T}: Effect.",
                "cost_text": "{T}",
                "effect_text": "Effect.",
                "mana_cost": mana_cost_to_json(zero_mana()),
                "tap_source": true,
                "sacrifice_source": false,
                "life_payment": 0,
                "modes": modes,
                "result": result,
            }
        });
        let ability = catalog_ability(
            zero_mana(),
            "{T}",
            flags,
            &[
                ("fixed_mana_outputs", modes.clone()),
                ("fixed_mana_result", result.clone()),
            ],
            &[],
            vec![handler],
            &[FIXED_MANA_OUTPUT_CAPABILITY, FIXED_MANA_RESULT_CAPABILITY],
            vec![],
            "battlefield",
        );
        let (record, program) = base_ctx("Land", vec![ability]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated");
        };
        assert_eq!(activation.requirements.mana_self_damage, Some(1));
        assert_eq!(
            activation.result,
            ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(vec![
                ManaColor::Red,
                ManaColor::Green,
            ])))
        );

        // Adjacent rejection: mismatched fixed_mana_result amount.
        let bad_result = json!({
            "schema_version": 1,
            "kind": "damage_controller",
            "amount": 2,
        });
        let bad_handler = json!({
            "handler_id": FIXED_RESULT,
            "schema_version": 2,
            "event": "activate",
            "ability": {
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": "{T}: Effect.",
                "cost_text": "{T}",
                "effect_text": "Effect.",
                "mana_cost": mana_cost_to_json(zero_mana()),
                "tap_source": true,
                "sacrifice_source": false,
                "life_payment": 0,
                "modes": modes,
                "result": result,
            }
        });
        let bad_ability = catalog_ability(
            zero_mana(),
            "{T}",
            flags,
            &[
                ("fixed_mana_outputs", modes),
                ("fixed_mana_result", bad_result),
            ],
            &[],
            vec![bad_handler],
            &[FIXED_MANA_OUTPUT_CAPABILITY, FIXED_MANA_RESULT_CAPABILITY],
            vec![],
            "battlefield",
        );
        let (record, program) = base_ctx("Land", vec![bad_ability]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
    }

    #[test]
    fn lowers_complex_price_options_with_empty_symbols_from_cost_text() {
        let flags = ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        };
        let options = json!([
            {
                "id": "complex-1",
                "life_payment": 0,
                "requirements": mana_cost_to_json(ManaCost { generic: 0, colored: [0, 0, 0, 1, 0, 0] }),
                "schema_version": 1,
                "snow_payment": 0,
            },
            {
                "id": "complex-2",
                "life_payment": 0,
                "requirements": mana_cost_to_json(ManaCost { generic: 0, colored: [0, 1, 0, 0, 0, 0] }),
                "schema_version": 1,
                "snow_payment": 0,
            },
        ]);
        let draw = vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})];
        let ability = catalog_ability(
            zero_mana(),
            "{U/R}",
            flags,
            &[("mana_cost_options", options.clone())],
            &[("mana_cost_options", options.clone())],
            vec![],
            &[MANA_COST_OPTIONS_CAPABILITY],
            draw.clone(),
            "battlefield",
        );
        let (record, program) = base_ctx("Creature", vec![ability]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated");
        };
        assert_eq!(activation.requirements.price_options.len(), 2);

        // Adjacent rejection: `or` alternative cost and snow symbol stay rejected.
        let or_ability = catalog_ability(
            zero_mana(),
            "{3}, {T} or {B}, {T}",
            flags,
            &[("mana_cost_options", options.clone())],
            &[("mana_cost_options", options)],
            vec![],
            &[MANA_COST_OPTIONS_CAPABILITY],
            draw.clone(),
            "battlefield",
        );
        let (record, program) = base_ctx("Artifact", vec![or_ability]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).is_err());

        // Snow payment option lowers on v6+ and fails closed on v5.
        let snow_options = json!([{
            "id": "complex",
            "life_payment": 0,
            "requirements": mana_cost_to_json(ManaCost { generic: 1, colored: [0; 6] }),
            "schema_version": 1,
            "snow_payment": 1,
        }]);
        let snow_ability = catalog_ability(
            ManaCost { generic: 1, colored: [0; 6] },
            "{1}{S}",
            flags,
            &[("mana_cost_options", snow_options.clone())],
            &[("mana_cost_options", snow_options)],
            vec![],
            &[MANA_COST_OPTIONS_CAPABILITY],
            draw,
            "battlefield",
        );
        let (record, program) = base_ctx("Creature", vec![snow_ability]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation: snow_act } =
            lower_activation(&ctx, &program.abilities[0])
                .unwrap()
                .unwrap()
        else {
            panic!("expected Activated");
        };
        assert_eq!(snow_act.requirements.price_options.len(), 1);
        assert_eq!(snow_act.requirements.price_options[0].snow, 1);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        assert!(lower_activation(&ctx_v5, &program.abilities[0]).is_err());
    }

    #[test]
    fn lowers_verified_gain_life_builtin_key_and_planeswalker_loyalty_sorcery_false() {
        let life_eff = vec![json!({"op": "life", "player": "$controller", "delta": 2})];
        let mut gain_life = catalog_ability(
            ManaCost { generic: 1, colored: [0; 6] },
            "{1}, {T}",
            ActivationFlags {
                tap_source: true,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: false,
            },
            &[("builtin_semantic_key", json!("builtin:gain-life:2"))],
            &[],
            vec![],
            &["life.change.effect"],
            life_eff,
            "battlefield",
        );
        gain_life.provenance = json!({"template_id": "gain-life-controller-v1"});
        let (record, program) = base_ctx("Artifact", vec![gain_life]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).unwrap().is_some());

        // Adjacent rejection: mismatched builtin:gain-life delta.
        let mut bad_gain_life = catalog_ability(
            ManaCost { generic: 1, colored: [0; 6] },
            "{1}, {T}",
            ActivationFlags {
                tap_source: true,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: false,
            },
            &[("builtin_semantic_key", json!("builtin:gain-life:3"))],
            &[],
            vec![],
            &["life.change.effect"],
            vec![json!({"op": "life", "player": "$controller", "delta": 2})],
            "battlefield",
        );
        bad_gain_life.provenance = json!({"template_id": "gain-life-controller-v1"});
        let (record, program) = base_ctx("Artifact", vec![bad_gain_life]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).is_err());

        // Planeswalker loyalty with `sorcery_speed: false` still lowers to ActivationTiming::Sorcery.
        let draw = vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})];
        let pw_loyalty = catalog_ability(
            zero_mana(),
            "+1",
            ActivationFlags {
                tap_source: false,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: false,
            },
            &[("loyalty_delta", json!(1))],
            &[],
            vec![],
            &[],
            draw.clone(),
            "battlefield",
        );
        let (record, program) = base_ctx("Legendary Planeswalker — Test", vec![pw_loyalty]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated");
        };
        assert_eq!(activation.timing, ActivationTiming::Sorcery);
        assert_eq!(activation.cost.loyalty_delta, Some(1));

        // Adjacent rejection: non-planeswalker face with `sorcery_speed: false` loyalty stays rejected.
        let non_pw = catalog_ability(
            zero_mana(),
            "+1",
            ActivationFlags {
                tap_source: false,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: false,
            },
            &[("loyalty_delta", json!(1))],
            &[],
            vec![],
            &[],
            draw,
            "battlefield",
        );
        let (record, program) = base_ctx("Artifact", vec![non_pw]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
    }

    #[test]
    fn lowers_exile_source_and_rejects_invalid_combinations() {
        let draw = vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})];
        let exile_only = catalog_ability(
            zero_mana(),
            "Exile this artifact",
            ActivationFlags {
                tap_source: false,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: false,
            },
            &[("exile_source", json!(true))],
            &[],
            vec![],
            &[],
            draw.clone(),
            "battlefield",
        );
        let (record, program) = base_ctx("Artifact Creature", vec![exile_only]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated");
        };
        assert!(activation.cost.exile_source);
        assert!(!activation.cost.sacrifice_source);
        assert_eq!(activation.timing, ActivationTiming::Priority);

        // Schema-v5 rejects exile_source.
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        assert!(lower_activation(&ctx_v5, &program.abilities[0]).is_err());

        // Mutually exclusive with sacrifice_source.
        let both = catalog_ability(
            ManaCost { generic: 2, colored: [0; 6] },
            "{2}, {T}, Sacrifice, Exile",
            ActivationFlags {
                tap_source: true,
                sacrifice_source: true,
                mana_ability: false,
                sorcery_speed: false,
            },
            &[("exile_source", json!(true))],
            &[],
            vec![],
            &[],
            draw.clone(),
            "battlefield",
        );
        let (record, program) = base_ctx("Artifact", vec![both]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).is_err());

        // Rejected on mana abilities.
        let mana_exile = catalog_ability(
            zero_mana(),
            "{T}, Exile",
            ActivationFlags {
                tap_source: true,
                sacrifice_source: false,
                mana_ability: true,
                sorcery_speed: false,
            },
            &[("exile_source", json!(true))],
            &[],
            vec![],
            &[],
            vec![],
            "battlefield",
        );
        let (record, program) = base_ctx("Land", vec![mana_exile]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
    }

    #[test]
    fn admits_priced_and_bundle_tap_sacrifice_mana_results() {
        let make_meta = |cost_text: &str| SourceMeta {
            ability_id: "ab1".to_string(),
            line_index: 0,
            oracle_line: format!("{cost_text}: Effect."),
            cost_text: cost_text.to_string(),
            effect_text: "Effect.".to_string(),
        };
        let flags = ActivationFlags {
            tap_source: true,
            sacrifice_source: true,
            mana_ability: true,
            sorcery_speed: false,
        };
        let make_fixed = |mana: ManaCost, meta: &SourceMeta, modes: Value| {
            let handler = json!({
                "handler_id": FIXED,
                "schema_version": 1,
                "event": "activate",
                "ability": {
                    "ability_id": "ab1",
                    "line_index": 0,
                    "oracle_line": meta.oracle_line,
                    "cost_text": meta.cost_text,
                    "effect_text": meta.effect_text,
                    "mana_cost": mana_cost_to_json(mana),
                    "tap_source": true,
                    "sacrifice_source": true,
                    "life_payment": 0,
                    "modes": modes,
                }
            });
            catalog_ability(
                mana,
                &meta.cost_text,
                flags,
                &[("fixed_mana_outputs", modes)],
                &[],
                vec![handler],
                &[FIXED_MANA_OUTPUT_CAPABILITY],
                vec![],
                "battlefield",
            )
        };
        let five_modes = json!([
            { "bundle": { "W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0 } },
        ]);
        let one_generic = ManaCost { generic: 1, colored: [0; 6] };
        let five_generic = ManaCost { generic: 5, colored: [0; 6] };
        let wubrg_bundle = json!([
            { "bundle": { "W": 1, "U": 1, "B": 1, "R": 1, "G": 1, "C": 0 } },
        ]);
        let bb_bundle = json!([
            { "bundle": { "W": 0, "U": 0, "B": 2, "R": 0, "G": 0, "C": 0 } },
        ]);

        // Chromatic Star / Golden Egg shape ({1}, {T}, Sac: any color).
        let star_meta = make_meta("{1}, {T}, Sacrifice");
        let star = make_fixed(one_generic, &star_meta, five_modes.clone());
        let (record, program) = base_ctx("Artifact", vec![star]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let raw = program.abilities[0].handlers[0].get("ability").unwrap().as_object().unwrap();
        let (out, dmg) = lower_mana_result(&ctx, &program.abilities[0], &program.abilities[0].handlers[1], raw, &star_meta, one_generic, true, true, 0).unwrap();
        assert_eq!(dmg, None);
        assert_eq!(out, ManaOutput::OneFrom(ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec())));

        // Kaleidostone shape ({5}, {T}, Sac: WUBRG).
        let kaleido_meta = make_meta("{5}, {T}, Sacrifice");
        let kaleido = make_fixed(five_generic, &kaleido_meta, wubrg_bundle);
        let (record, program) = base_ctx("Artifact", vec![kaleido]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let raw = program.abilities[0].handlers[0].get("ability").unwrap().as_object().unwrap();
        let (out, _) = lower_mana_result(&ctx, &program.abilities[0], &program.abilities[0].handlers[1], raw, &kaleido_meta, five_generic, true, true, 0).unwrap();
        assert_eq!(out, ManaOutput::FixedBundle([1, 1, 1, 1, 1, 0]));

        // Ebon Stronghold shape ({T}, Sac: BB).
        let ebon_meta = make_meta("{T}, Sacrifice");
        let ebon = make_fixed(zero_mana(), &ebon_meta, bb_bundle);
        let (record, program) = base_ctx("Land", vec![ebon]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let raw = program.abilities[0].handlers[0].get("ability").unwrap().as_object().unwrap();
        let (out, _) = lower_mana_result(&ctx, &program.abilities[0], &program.abilities[0].handlers[1], raw, &ebon_meta, zero_mana(), true, true, 0).unwrap();
        assert_eq!(out, ManaOutput::FixedBundle([0, 0, 2, 0, 0, 0]));

        // Adjacent rejection: non-tap sacrifice stays rejected.
        let bad = make_fixed(one_generic, &star_meta, five_modes);
        let (record, program) = base_ctx("Artifact", vec![bad]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let raw = program.abilities[0].handlers[0].get("ability").unwrap().as_object().unwrap();
        assert!(lower_mana_result(&ctx, &program.abilities[0], &program.abilities[0].handlers[1], raw, &star_meta, one_generic, false, true, 0).is_err());
    }

    #[test]
    fn corroborates_fetchlands_prismatic_vista_and_frontier_guide() {
        let search_untapped = |selector: Value| {
            vec![json!({
                "op": "search",
                "zone": "library",
                "destination": "battlefield",
                "count": { "minimum": 1, "maximum": 1 },
                "shuffle_after": true,
                "selector": selector,
            })]
        };
        let search_tapped = |selector: Value| {
            vec![json!({
                "op": "search",
                "zone": "library",
                "destination": "battlefield",
                "count": { "minimum": 1, "maximum": 1 },
                "shuffle_after": true,
                "enters_tapped_override": true,
                "selector": selector,
            })]
        };
        let sac_flags = ActivationFlags {
            tap_source: true,
            sacrifice_source: true,
            mana_ability: false,
            sorcery_speed: false,
        };
        // Classic fetchland (Arid Mesa: life 1, reversed order vs selector).
        let arid = catalog_ability(
            zero_mana(),
            "{T}, Pay 1 life, Sacrifice",
            sac_flags,
            &[("library_search_types", json!(["plains", "mountain"])), ("life_payment", json!(1))],
            &[],
            vec![],
            &[],
            search_untapped(json!({"types": ["land"], "subtypes_any": ["mountain", "plains"]})),
            "battlefield",
        );
        let (record, program) = base_ctx("Land", vec![arid]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).unwrap().is_some());

        // Mirage slow fetch (Bad River: life 0, untapped).
        let bad_river = catalog_ability(
            zero_mana(),
            "{T}, Sacrifice",
            sac_flags,
            &[("library_search_types", json!(["island", "swamp"]))],
            &[],
            vec![],
            &[],
            search_untapped(json!({"types": ["land"], "subtypes_any": ["island", "swamp"]})),
            "battlefield",
        );
        let (record, program) = base_ctx("Land", vec![bad_river]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).unwrap().is_some());

        // Prismatic Vista (basic land, untapped, life 1).
        let vista = catalog_ability(
            zero_mana(),
            "{T}, Pay 1 life, Sacrifice",
            sac_flags,
            &[("library_search_types", json!(["basic land"])), ("life_payment", json!(1))],
            &[],
            vec![],
            &[],
            search_untapped(json!({"supertypes": ["basic"], "types": ["land"]})),
            "battlefield",
        );
        let (record, program) = base_ctx("Land", vec![vista]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).unwrap().is_some());

        // Frontier Guide (mana-paid, tap, non-sac, basic land, tapped).
        let fg_mana = ManaCost { generic: 3, colored: [0, 0, 0, 0, 1, 0] };
        let frontier = catalog_ability(
            fg_mana,
            "{3}{G}, {T}",
            ActivationFlags {
                tap_source: true,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: false,
            },
            &[("library_search_types", json!(["basic land"]))],
            &[],
            vec![],
            &[],
            search_tapped(json!({"supertypes": ["basic"], "types": ["land"]})),
            "battlefield",
        );
        let (record, program) = base_ctx("Creature — Elf Scout", vec![frontier]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).unwrap().is_some());

        // Adjacent rejections: non-basic subtype pair and mismatched search list.
        let bad_subtype = catalog_ability(
            zero_mana(),
            "{T}, Sacrifice",
            sac_flags,
            &[("library_search_types", json!(["gate", "desert"]))],
            &[],
            vec![],
            &[],
            search_untapped(json!({"types": ["land"], "subtypes_any": ["gate", "desert"]})),
            "battlefield",
        );
        let (record, program) = base_ctx("Land", vec![bad_subtype]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).is_err());

        let mismatch = catalog_ability(
            zero_mana(),
            "{T}, Sacrifice",
            sac_flags,
            &[("library_search_types", json!(["island", "mountain"]))],
            &[],
            vec![],
            &[],
            search_untapped(json!({"types": ["land"], "subtypes_any": ["island", "swamp"]})),
            "battlefield",
        );
        let (record, program) = base_ctx("Land", vec![mismatch]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).is_err());

        // Unpriced non-sac fetch stays rejected.
        let free_non_sac = catalog_ability(
            zero_mana(),
            "{T}",
            ActivationFlags {
                tap_source: true,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: false,
            },
            &[("library_search_types", json!(["basic land"]))],
            &[],
            vec![],
            &[],
            search_tapped(json!({"supertypes": ["basic"], "types": ["land"]})),
            "battlefield",
        );
        let (record, program) = base_ctx("Creature", vec![free_non_sac]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
    }

    #[test]
    fn lowers_level_up_fixed_counter_keyword_and_rejects_mismatch() {
        let mana = ManaCost { generic: 4, colored: [0; 6] };
        let handler = json!({
            "handler_id": FIXED_COUNTER_KEYWORD,
            "schema_version": 1,
            "event": "activate",
            "ability": {
                "ability_id": "ab1",
                "amount": 1,
                "cost_text": "{4}",
                "line_index": 0,
                "mana_cost": mana_cost_to_json(mana),
                "mechanic": "level up",
                "oracle_line": "{4}: Effect.",
            }
        });
        let level_eff = vec![json!({
            "op": "place_counters",
            "counter": "level",
            "amount": 1,
            "card": "$source.zone_object",
            "source": "$source",
        })];
        let ab = catalog_ability(
            mana,
            "{4}",
            ActivationFlags {
                tap_source: false,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: true,
            },
            &[],
            &[],
            vec![handler],
            &[COUNTER_KEYWORD_CAPABILITY, "counter.producer.fixed_effect"],
            level_eff.clone(),
            "battlefield",
        );
        let (record, program) = base_ctx("Creature — Human Rogue", vec![ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated");
        };
        assert_eq!(activation.timing, ActivationTiming::Sorcery);
        assert_eq!(activation.cost.mana, mana);

        // Adjacent rejection: non-level-up mechanic or instant speed stays rejected.
        let bad_handler = json!({
            "handler_id": FIXED_COUNTER_KEYWORD,
            "schema_version": 1,
            "event": "activate",
            "ability": {
                "ability_id": "ab1",
                "amount": 1,
                "cost_text": "{4}",
                "line_index": 0,
                "mana_cost": mana_cost_to_json(mana),
                "mechanic": "outlast",
                "oracle_line": "{4}: Effect.",
            }
        });
        let bad_ab = catalog_ability(
            mana,
            "{4}",
            ActivationFlags {
                tap_source: false,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: true,
            },
            &[],
            &[],
            vec![bad_handler],
            &[COUNTER_KEYWORD_CAPABILITY, "counter.producer.fixed_effect"],
            level_eff,
            "battlefield",
        );
        let (record, program) = base_ctx("Creature", vec![bad_ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
    }

    #[test]
    fn lowers_catalog_wrapped_unearth_and_rejects_unported_catalog() {
        let mana = ManaCost {
            generic: 3,
            colored: [0, 0, 1, 0, 0, 0],
        };
        let handler = json!({
            "handler_id": UNEARTH,
            "schema_version": 1,
            "event": "activate",
            "requires_complete_card_program": true,
            "ability": {
                "ability_id": "ab1",
                "cost_text": "{3}{B}",
                "line_index": 0,
                "mana_cost": mana_cost_to_json(mana),
                "oracle_line": "Unearth {3}{B}",
                "schema_version": 1,
            }
        });
        let sorcery_flags = ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: true,
        };
        let ab = catalog_ability(
            mana,
            "{3}{B}",
            sorcery_flags,
            &[("zones", json!(["graveyard"]))],
            &[],
            vec![handler.clone()],
            &[UNEARTH_CAPABILITY],
            vec![json!({"op": "unearth", "action": "return"})],
            "graveyard",
        );
        let (record, program) = base_ctx("Artifact Creature — Necron", vec![ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated");
        };
        assert_eq!(activation.access, ActivationAccess::GraveyardOwner);
        assert_eq!(activation.timing, ActivationTiming::Sorcery);
        assert_eq!(activation.cost.mana, mana);

        // Adjacent rejection: catalog carries an unported life_payment.
        let bad_ab = catalog_ability(
            mana,
            "{3}{B}",
            sorcery_flags,
            &[("zones", json!(["graveyard"])), ("life_payment", json!(2))],
            &[],
            vec![handler],
            &[UNEARTH_CAPABILITY],
            vec![json!({"op": "unearth", "action": "return"})],
            "graveyard",
        );
        let (record, program) = base_ctx("Artifact Creature — Necron", vec![bad_ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
    }

    #[test]
    fn lowers_catalog_wrapped_encore_and_rejects_mismatch() {
        let mana = ManaCost {
            generic: 7,
            colored: [0, 0, 0, 2, 0, 0],
        };
        let handler = json!({
            "handler_id": ENCORE,
            "schema_version": 1,
            "event": "activate",
            "requires_complete_card_program": true,
            "ability": {
                "ability_id": "ab1",
                "cost_text": "{7}{R}{R}",
                "line_index": 0,
                "mana_cost": mana_cost_to_json(mana),
                "oracle_line": "Encore {7}{R}{R}",
                "schema_version": 1,
            }
        });
        let sorcery_flags = ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: true,
        };
        let effects = vec![json!({
            "op": "encore_tokens",
            "copy_snapshot": "$context.encore_copy_snapshot",
            "copy_source_logical_object_id": "$context.encore_copy_source_logical_object_id",
            "source_zone": "$context.encore_source_zone",
        })];
        let ab = catalog_ability(
            mana,
            "{7}{R}{R}, exile this card from your graveyard",
            sorcery_flags,
            &[("zones", json!(["graveyard"])), ("exile_source", json!(true))],
            &[],
            vec![handler.clone()],
            &[ENCORE_CAPABILITY],
            effects.clone(),
            "graveyard",
        );
        let (record, program) = base_ctx("Creature — Incarnation", vec![ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated");
        };
        assert_eq!(activation.access, ActivationAccess::GraveyardOwner);
        assert_eq!(activation.timing, ActivationTiming::Sorcery);
        assert_eq!(activation.cost.mana, mana);
        assert!(activation.cost.exile_source);
        assert!(!activation.cost.sacrifice_source);
        assert!(!activation.cost.tap_source);

        // Adjacent rejection: catalog omits exile_source.
        let bad_ab = catalog_ability(
            mana,
            "{7}{R}{R}, exile this card from your graveyard",
            sorcery_flags,
            &[("zones", json!(["graveyard"]))],
            &[],
            vec![handler.clone()],
            &[ENCORE_CAPABILITY],
            effects.clone(),
            "graveyard",
        );
        let (record, program) = base_ctx("Creature — Incarnation", vec![bad_ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).is_err());

        // Adjacent rejection: mismatched catalog cost_text.
        let bad_text = catalog_ability(
            mana,
            "{7}{R}{R}",
            sorcery_flags,
            &[("zones", json!(["graveyard"])), ("exile_source", json!(true))],
            &[],
            vec![handler],
            &[ENCORE_CAPABILITY],
            effects,
            "graveyard",
        );
        let (record, program) = base_ctx("Creature — Incarnation", vec![bad_text]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
    }

    #[test]
    fn graveyard_copy_activation_preserves_exile_source() {
        let mana = ManaCost {
            generic: 2,
            colored: [2, 0, 0, 0, 0, 0],
        };
        let handler = json!({
            "handler_id": GRAVEYARD_COPY,
            "schema_version": 1,
            "event": "activate",
            "requires_complete_card_program": true,
            "keyword": "embalm",
        });
        let sorcery_flags = ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: true,
        };
        let effects = vec![json!({"op": "create_token_copy"})];
        let ab = catalog_ability(
            mana,
            "{2}{W}{W}",
            sorcery_flags,
            &[("zones", json!(["graveyard"])), ("exile_source", json!(true))],
            &[],
            vec![handler.clone()],
            &[GRAVEYARD_COPY_CAPABILITY],
            effects.clone(),
            "graveyard",
        );
        let (record, program) = base_ctx("Creature — Cat", vec![ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated");
        };
        assert_eq!(activation.access, ActivationAccess::GraveyardOwner);
        assert_eq!(activation.timing, ActivationTiming::Sorcery);
        assert_eq!(activation.cost.mana, mana);
        assert!(activation.cost.exile_source);
        assert!(!activation.cost.sacrifice_source);
        assert!(!activation.cost.tap_source);

        // Pre-v6 gate: schema-v5 rejects graveyard copy activation.
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        assert!(lower_activation(&ctx_v5, &program.abilities[0]).is_err());

        // Adjacent rejections: omitted or false exile_source.
        for raw_overrides in [
            vec![("zones", json!(["graveyard"]))],
            vec![
                ("zones", json!(["graveyard"])),
                ("exile_source", json!(false)),
            ],
        ] {
            let bad = catalog_ability(
                mana,
                "{2}{W}{W}",
                sorcery_flags,
                &raw_overrides,
                &[],
                vec![handler.clone()],
                &[GRAVEYARD_COPY_CAPABILITY],
                effects.clone(),
                "graveyard",
            );
            let (record, program) = base_ctx("Creature — Cat", vec![bad]);
            let ctx = LoweringContext::new(&record, &program, 6);
            assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
        }
    }

    #[test]
    fn lowers_graveyard_exile_source_and_preserves_gates() {
        let mana_4g = ManaCost {
            generic: 4,
            colored: [0, 0, 0, 0, 1, 0],
        };
        let mana_3rr = ManaCost {
            generic: 3,
            colored: [0, 0, 0, 2, 0, 0],
        };
        let draw = vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})];
        let sorcery_flags = ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: true,
        };
        let priority_flags = ActivationFlags {
            sorcery_speed: false,
            ..sorcery_flags
        };

        // Positive: sorcery-speed graveyard mana + exile_source (e.g. Sagu Pummeler / Rot-Curse Rakshasa shape).
        let gy_sorcery = catalog_ability(
            mana_4g,
            "{4}{G}, Exile this card from your graveyard",
            sorcery_flags,
            &[("zones", json!(["graveyard"])), ("exile_source", json!(true))],
            &[],
            vec![],
            &[],
            draw.clone(),
            "graveyard",
        );
        let (record, program) = base_ctx("Creature — Beast", vec![gy_sorcery]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated");
        };
        assert_eq!(activation.access, ActivationAccess::GraveyardOwner);
        assert_eq!(activation.timing, ActivationTiming::Sorcery);
        assert_eq!(activation.cost.mana, mana_4g);
        assert!(activation.cost.exile_source);
        assert!(!activation.cost.sacrifice_source);
        assert!(!activation.cost.tap_source);

        // Pre-v6 gate: schema-v5 rejects graveyard exile_source.
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        assert!(lower_activation(&ctx_v5, &program.abilities[0]).is_err());

        // Positive: priority-speed graveyard mana + exile_source (e.g. Seasoned Pyromancer shape).
        let gy_priority = catalog_ability(
            mana_3rr,
            "{3}{R}{R}, Exile this card from your graveyard",
            priority_flags,
            &[("zones", json!(["graveyard"])), ("exile_source", json!(true))],
            &[],
            vec![],
            &[],
            draw.clone(),
            "graveyard",
        );
        let (record, program) = base_ctx("Creature — Human Shaman", vec![gy_priority]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated");
        };
        assert_eq!(activation.access, ActivationAccess::GraveyardOwner);
        assert_eq!(activation.timing, ActivationTiming::Priority);
        assert_eq!(activation.cost.mana, mana_3rr);
        assert!(activation.cost.exile_source);

        // Positive: zero-mana exile-only graveyard activation on schema-v6.
        let gy_exile_only = catalog_ability(
            zero_mana(),
            "Exile this card from your graveyard",
            priority_flags,
            &[("zones", json!(["graveyard"])), ("exile_source", json!(true))],
            &[],
            vec![],
            &[],
            draw.clone(),
            "graveyard",
        );
        let (record, program) = base_ctx("Creature — Spirit", vec![gy_exile_only]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated");
        };
        assert_eq!(activation.access, ActivationAccess::GraveyardOwner);
        assert_eq!(activation.cost.mana, zero_mana());
        assert!(activation.cost.exile_source);

        // Positive: graveyard exile_source + life_payment on schema-v6.
        let gy_life = catalog_ability(
            zero_mana(),
            "Pay 2 life, Exile this card from your graveyard",
            priority_flags,
            &[
                ("zones", json!(["graveyard"])),
                ("exile_source", json!(true)),
                ("life_payment", json!(2)),
            ],
            &[],
            vec![],
            &[],
            draw.clone(),
            "graveyard",
        );
        let (record, program) = base_ctx("Creature — Demon", vec![gy_life]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated");
        };
        assert_eq!(activation.access, ActivationAccess::GraveyardOwner);
        assert_eq!(activation.cost.life_payment, 2);
        assert!(activation.cost.exile_source);

        // Adjacent rejections on schema-v6.
        let extra_authority = json!({
            "handler_id": "ability.activated.unknown.v1",
            "schema_version": 1,
            "event": "activate",
        });
        let rejects = vec![
            (
                "Creature",
                catalog_ability(
                    mana_4g,
                    "{4}{G}, {T}, Exile this card from your graveyard",
                    ActivationFlags {
                        tap_source: true,
                        ..priority_flags
                    },
                    &[("zones", json!(["graveyard"])), ("exile_source", json!(true))],
                    &[],
                    vec![],
                    &[],
                    draw.clone(),
                    "graveyard",
                ),
            ),
            (
                "Creature",
                catalog_ability(
                    mana_4g,
                    "{4}{G}, Sacrifice, Exile this card from your graveyard",
                    ActivationFlags {
                        sacrifice_source: true,
                        ..priority_flags
                    },
                    &[("zones", json!(["graveyard"])), ("exile_source", json!(true))],
                    &[],
                    vec![],
                    &[],
                    draw.clone(),
                    "graveyard",
                ),
            ),
            (
                "Creature",
                catalog_ability(
                    zero_mana(),
                    "Exile this card from your graveyard",
                    ActivationFlags {
                        mana_ability: true,
                        ..priority_flags
                    },
                    &[("zones", json!(["graveyard"])), ("exile_source", json!(true))],
                    &[],
                    vec![],
                    &[],
                    vec![],
                    "graveyard",
                ),
            ),
            (
                "Creature",
                catalog_ability(
                    mana_4g,
                    "{4}{G}, Discard, Exile this card from your graveyard",
                    priority_flags,
                    &[
                        ("zones", json!(["graveyard"])),
                        ("exile_source", json!(true)),
                        ("discard_source", json!(true)),
                    ],
                    &[],
                    vec![],
                    &[],
                    draw.clone(),
                    "graveyard",
                ),
            ),
            (
                "Creature",
                catalog_ability(
                    mana_4g,
                    "{4}{G}, {Q}, Exile this card from your graveyard",
                    priority_flags,
                    &[
                        ("zones", json!(["graveyard"])),
                        ("exile_source", json!(true)),
                        ("untap_source", json!(true)),
                    ],
                    &[],
                    vec![],
                    &[],
                    draw.clone(),
                    "graveyard",
                ),
            ),
            (
                "Creature",
                catalog_ability(
                    mana_4g,
                    "{4}{G}, Exile this card from your graveyard",
                    priority_flags,
                    &[("zones", json!(["graveyard"])), ("exile_source", json!(true))],
                    &[],
                    vec![],
                    &[],
                    vec![],
                    "graveyard",
                ),
            ),
            (
                "Creature",
                catalog_ability(
                    mana_4g,
                    "{4}{G}, Exile this card from your graveyard",
                    priority_flags,
                    &[
                        ("zones", json!(["battlefield"])),
                        ("exile_source", json!(true)),
                    ],
                    &[],
                    vec![],
                    &[],
                    draw.clone(),
                    "graveyard",
                ),
            ),
            (
                "Creature",
                catalog_ability(
                    mana_4g,
                    "{4}{G}, Exile this card from your graveyard",
                    priority_flags,
                    &[("zones", json!(["graveyard"])), ("exile_source", json!(true))],
                    &[],
                    vec![extra_authority],
                    &[],
                    draw.clone(),
                    "graveyard",
                ),
            ),
            (
                "Legendary Planeswalker — Test",
                catalog_ability(
                    zero_mana(),
                    "+1, Exile this card from your graveyard",
                    sorcery_flags,
                    &[
                        ("zones", json!(["graveyard"])),
                        ("exile_source", json!(true)),
                        ("loyalty_delta", json!(1)),
                    ],
                    &[],
                    vec![],
                    &[],
                    draw.clone(),
                    "graveyard",
                ),
            ),
            (
                "Creature",
                catalog_ability(
                    mana_4g,
                    "{4}{G}, Exile this card from your graveyard",
                    priority_flags,
                    &[
                        ("zones", json!(["graveyard"])),
                        ("exile_source", json!(true)),
                        ("fixed_mana_outputs", json!([{"G": 1}])),
                    ],
                    &[],
                    vec![],
                    &[],
                    draw.clone(),
                    "graveyard",
                ),
            ),
            (
                "Creature",
                catalog_ability(
                    mana_4g,
                    "{4}{G}, Exile this card from your graveyard",
                    priority_flags,
                    &[
                        ("zones", json!(["graveyard"])),
                        ("exile_source", json!(true)),
                        ("mana_spend_restriction", json!("creature_spell_only")),
                    ],
                    &[],
                    vec![],
                    &[RESTRICTED_MANA_CAPABILITY],
                    draw,
                    "graveyard",
                ),
            ),
        ];

        for (idx, (type_line, bad)) in rejects.into_iter().enumerate() {
            let (bad_rec, bad_prog) = base_ctx(type_line, vec![bad]);
            let bad_ctx = LoweringContext::new(&bad_rec, &bad_prog, 6);
            assert!(
                lower_activation(&bad_ctx, &bad_prog.abilities[0]).is_err(),
                "graveyard exile_source reject case {idx} should fail closed"
            );
        }
    }

    #[test]
    fn parses_v4_and_v6_mana_spend_restrictions_and_fails_closed() {
        // V4 keeps creature_spell_only and rejects V6-only restrictions.
        assert_eq!(
            parse_mana_spend_restriction(4, &json!("creature_spell_only"), true, true).unwrap(),
            ManaSpendRestriction::CreatureSpellOnly
        );
        assert!(
            parse_mana_spend_restriction(
                5,
                &json!("mana-restriction-v1|spell.types_any=instant,sorcery"),
                true,
                true
            )
            .is_err()
        );
        assert!(
            parse_mana_spend_restriction(5, &json!("nonartifact_spell_prohibited"), true, true)
                .is_err()
        );
        // Missing capability or non-mana ability still fails closed.
        assert!(
            parse_mana_spend_restriction(6, &json!("nonartifact_spell_prohibited"), false, true)
                .is_err()
        );
        assert!(
            parse_mana_spend_restriction(6, &json!("nonartifact_spell_prohibited"), true, false)
                .is_err()
        );

        // Powerstone-style restriction (`nonartifact_spell_prohibited`).
        assert_eq!(
            parse_mana_spend_restriction(6, &json!("nonartifact_spell_prohibited"), true, true)
                .unwrap(),
            ManaSpendRestriction::NonartifactSpellProhibited
        );
        // Legacy artifact_spell_only alias.
        assert_eq!(
            parse_mana_spend_restriction(6, &json!("artifact_spell_only"), true, true).unwrap(),
            ManaSpendRestriction::SpellTypesAny(vec![CardType::Artifact])
        );
        // Tablet of Discovery (`mana-restriction-v1|spell.types_any=instant,sorcery`).
        assert_eq!(
            parse_mana_spend_restriction(
                6,
                &json!("mana-restriction-v1|spell.types_any=instant,sorcery"),
                true,
                true
            )
            .unwrap(),
            ManaSpendRestriction::SpellTypesAny(vec![CardType::Instant, CardType::Sorcery])
        );
        // Interplanar Beacon (`mana-restriction-v1|spell.types_any=planeswalker`).
        assert_eq!(
            parse_mana_spend_restriction(
                6,
                &json!("mana-restriction-v1|spell.types_any=planeswalker"),
                true,
                true
            )
            .unwrap(),
            ManaSpendRestriction::SpellTypesAny(vec![CardType::Planeswalker])
        );

        // Guidelight Optimizer (`mana-restriction-v1|ability.any=*|spell.types_any=artifact`)
        // MUST fail closed rather than silently dropping `ability.any=*`.
        assert!(
            parse_mana_spend_restriction(
                6,
                &json!("mana-restriction-v1|ability.any=*|spell.types_any=artifact"),
                true,
                true
            )
            .is_err()
        );
        // Trailing composite clause, negated type, subtype, and unknown card type all fail closed.
        for bad in [
            "mana-restriction-v1|spell.types_any=artifact|ability.any=*",
            "mana-restriction-v1|spell.types_none=creature",
            "mana-restriction-v1|spell.subtypes_any=dragon",
            "mana-restriction-v1|spell.types_any=",
            "mana-restriction-v1|spell.types_any=bogus",
            "commander_spell_only",
        ] {
            assert!(
                parse_mana_spend_restriction(6, &json!(bad), true, true).is_err(),
                "expected `{bad}` to fail closed"
            );
        }
    }

    #[test]
    fn lowers_exhaust_once_before_attackers_and_upkeep_limits() {
        let mana = ManaCost {
            generic: 2,
            colored: [0; 6],
        };
        let flags = ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        };
        let draw_eff = vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})];

        // exhaust_once requires schema-v6 + EXHAUST_ONCE_CAPABILITY.
        let exhaust_ab = catalog_ability(
            mana,
            "{2}",
            flags,
            &[("activation_limit", json!("exhaust_once"))],
            &[("activation_limit", json!("exhaust_once"))],
            vec![],
            &[EXHAUST_ONCE_CAPABILITY],
            draw_eff.clone(),
            "battlefield",
        );
        let (record, program) = base_ctx("Creature", vec![exhaust_ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated");
        };
        assert_eq!(activation.requirements.limit, Some(ActivationUseLimit::ExhaustOnce));

        // Reject exhaust_once without capability proof.
        let bad_exhaust = catalog_ability(
            mana,
            "{2}",
            flags,
            &[("activation_limit", json!("exhaust_once"))],
            &[("activation_limit", json!("exhaust_once"))],
            vec![],
            &[],
            draw_eff.clone(),
            "battlefield",
        );
        let (record, program) = base_ctx("Creature", vec![bad_exhaust]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).is_err());

        // controllers_turn_before_attackers -> YourTurnBeforeAttackers.
        let before_ab = catalog_ability(
            mana,
            "{2}",
            flags,
            &[(
                "activation_conditions",
                json!([{"card_type": null, "kind": "controllers_turn_before_attackers", "minimum": null}]),
            )],
            &[],
            vec![],
            &[],
            draw_eff.clone(),
            "battlefield",
        );
        let (record, program) = base_ctx("Creature", vec![before_ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated");
        };
        assert_eq!(
            activation.requirements.limit,
            Some(ActivationUseLimit::YourTurnBeforeAttackers)
        );

        // controllers_upkeep -> YourUpkeepOnly (combinable with once_per_turn).
        let upkeep_ab = catalog_ability(
            mana,
            "{2}",
            flags,
            &[
                (
                    "activation_conditions",
                    json!([{"card_type": null, "kind": "controllers_upkeep", "minimum": null}]),
                ),
                ("activation_limit", json!("once_per_turn")),
            ],
            &[("activation_limit", json!("once_per_turn"))],
            vec![],
            &[ONCE_PER_TURN_CAPABILITY],
            draw_eff,
            "battlefield",
        );
        let (record, program) = base_ctx("Artifact", vec![upkeep_ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated");
        };
        assert_eq!(
            activation.requirements.limit,
            Some(ActivationUseLimit::YourUpkeepOnly)
        );
        assert_eq!(
            activation.requirements.extra_limits,
            vec![ActivationUseLimit::OncePerTurn]
        );
    }

    #[test]
    fn lowers_return_exile_bf_discard_versioned_and_multi_choice_selected_costs() {
        let bf_land_pred = json!({
            "colors_all": [],
            "colors_any": [],
            "controller": "$actor",
            "exclude_ref": null,
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": true,
            "owner": null,
            "subtypes_all": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": ["land"],
            "types_any": [],
            "zones": ["battlefield"],
        });
        let ret_choice = json!({
            "another": false,
            "card_type": null,
            "count": 2,
            "kind": "return_one_to_owner_hand",
            "predicate": bf_land_pred,
            "return_schema_version": 7,
            "zone": "battlefield",
        });
        let ret_compact = json!({
            "k": "return_one_to_owner_hand",
            "n": 2,
            "q": bf_land_pred,
            "return_schema_version": 7,
            "z": "battlefield",
        });
        let ab = catalog_ability(
            zero_mana(),
            "Return two lands you control",
            ActivationFlags {
                tap_source: false,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: false,
            },
            &[("choices", json!([ret_choice]))],
            &[("choices", json!([ret_compact]))],
            vec![],
            &[SELECTED_ZONE_CHANGE_CAPABILITY],
            vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})],
            "battlefield",
        );
        let (record, program) = base_ctx("Creature", vec![ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let cost = lower_object_costs(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap();
        let ObjectCost::Selected { term } = &cost.objects[0] else {
            panic!("expected Selected");
        };
        assert_eq!(term.operation, SelectedOperation::ReturnToOwnerHand);
        assert_eq!(term.access, PayerAccess::ControlledBattlefield);
        assert_eq!(term.count, 2);

        // exile_one_from_battlefield on ControlledBattlefield.
        let exile_pred = json!({
            "colors_all": [],
            "colors_any": [],
            "controller": "$actor",
            "exclude_ref": null,
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": true,
            "owner": null,
            "subtypes_all": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": ["creature"],
            "types_any": [],
            "zones": ["battlefield"],
        });
        let exile_choice = json!({
            "another": false,
            "card_type": null,
            "count": 1,
            "kind": "exile_one_from_battlefield",
            "predicate": exile_pred,
            "zone": "battlefield",
        });
        let exile_compact = json!({
            "k": "exile_one_from_battlefield",
            "n": 1,
            "q": exile_pred,
            "z": "battlefield",
        });
        let exile_ab = catalog_ability(
            zero_mana(),
            "Exile a creature you control",
            ActivationFlags {
                tap_source: true,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: false,
            },
            &[("choices", json!([exile_choice]))],
            &[("choices", json!([exile_compact]))],
            vec![],
            &[SELECTED_ZONE_CHANGE_CAPABILITY],
            vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})],
            "battlefield",
        );
        let (record, program) = base_ctx("Land", vec![exile_ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let cost = lower_object_costs(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap();
        let ObjectCost::Selected { term } = &cost.objects[0] else {
            panic!("expected Selected");
        };
        assert_eq!(term.operation, SelectedOperation::Exile);
        assert_eq!(term.access, PayerAccess::ControlledBattlefield);

        // Multi-choice: discard + sacrifice (Bloodsoaked Altar shape).
        let multi_choices = json!([
            {"another": false, "card_type": null, "count": 1, "kind": "discard", "zone": "hand"},
            {"another": false, "card_type": "creature", "count": 1, "kind": "sacrifice", "zone": "battlefield"},
        ]);
        let multi_compacts = json!([
            {"k": "discard", "n": 1, "z": "hand"},
            {"k": "sacrifice", "n": 1, "t": "creature", "z": "battlefield"},
        ]);
        let multi_ab = catalog_ability(
            zero_mana(),
            "{T}, Pay 2 life, Discard a card, Sacrifice a creature",
            ActivationFlags {
                tap_source: true,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: false,
            },
            &[("choices", multi_choices), ("life_payment", json!(2))],
            &[("choices", multi_compacts), ("life_payment", json!(2))],
            vec![],
            &[],
            vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})],
            "battlefield",
        );
        let (record, program) = base_ctx("Artifact", vec![multi_ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let cost = lower_object_costs(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap();
        assert_eq!(cost.objects.len(), 2);

        // Negative: sacrifice_name / sacrifice_schema_version 79 must stay rejected.
        let named_choice = json!({
            "another": false,
            "card_type": null,
            "count": 1,
            "kind": "sacrifice_one",
            "predicate": exile_pred,
            "sacrifice_name": "Festering Newt",
            "sacrifice_schema_version": 79,
            "zone": "battlefield",
        });
        let named_compact = json!({
            "k": "sacrifice_one",
            "n": 1,
            "q": exile_pred,
            "sacrifice_name": "Festering Newt",
            "sacrifice_schema_version": 79,
            "z": "battlefield",
        });
        let bad_ab = catalog_ability(
            zero_mana(),
            "Sacrifice a creature named Festering Newt",
            ActivationFlags {
                tap_source: false,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: false,
            },
            &[("choices", json!([named_choice]))],
            &[("choices", json!([named_compact]))],
            vec![],
            &[SELECTED_ZONE_CHANGE_CAPABILITY],
            vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})],
            "battlefield",
        );
        let (record, program) = base_ctx("Artifact", vec![bad_ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_object_costs(&ctx, &program.abilities[0]).is_err());

        // Positive: sacrifice_schema_version 8 with keywords_all: ["defender"] (Flamewright shape).
        let defender_pred = json!({
            "colors_all": [],
            "colors_any": [],
            "controller": "$actor",
            "exclude_ref": null,
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": ["defender"],
            "known_to_actor": true,
            "owner": null,
            "subtypes_all": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": ["creature"],
            "types_any": [],
            "zones": ["battlefield"],
        });
        let def_choice = json!({
            "another": false,
            "card_type": null,
            "count": 1,
            "kind": "sacrifice_one",
            "predicate": defender_pred,
            "sacrifice_schema_version": 8,
            "zone": "battlefield",
        });
        let def_compact = json!({
            "k": "sacrifice_one",
            "n": 1,
            "q": defender_pred,
            "sacrifice_schema_version": 8,
            "z": "battlefield",
        });
        let def_ab = catalog_ability(
            zero_mana(),
            "Sacrifice a creature with defender",
            ActivationFlags {
                tap_source: false,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: false,
            },
            &[("choices", json!([def_choice]))],
            &[("choices", json!([def_compact]))],
            vec![],
            &[SELECTED_ZONE_CHANGE_CAPABILITY],
            vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})],
            "battlefield",
        );
        let (record, program) = base_ctx("Creature", vec![def_ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_object_costs(&ctx, &program.abilities[0]).is_ok());
    }

    #[test]
    fn lowers_outlast_and_public_activation_marker_and_rejects_mismatch() {
        let mana = ManaCost {
            generic: 0,
            colored: [1, 0, 0, 0, 0, 0],
        };
        let outlast_handler = json!({
            "handler_id": FIXED_COUNTER_KEYWORD,
            "schema_version": 1,
            "event": "activate",
            "ability": {
                "ability_id": "ab1",
                "amount": 1,
                "cost_text": "{W}",
                "line_index": 0,
                "mana_cost": mana_cost_to_json(mana),
                "mechanic": "outlast",
                "oracle_line": "{W}: Effect.",
            }
        });
        let outlast_eff = vec![json!({
            "op": "place_counters",
            "counter": "+1/+1",
            "amount": 1,
            "card": "$source.zone_object",
            "source": "$source",
        })];
        let outlast_ab = catalog_ability(
            mana,
            "{W}",
            ActivationFlags {
                tap_source: true,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: true,
            },
            &[],
            &[],
            vec![outlast_handler],
            &[COUNTER_KEYWORD_CAPABILITY, "counter.producer.fixed_effect"],
            outlast_eff,
            "battlefield",
        );
        let (record, program) = base_ctx("Creature — Human Cleric", vec![outlast_ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated");
        };
        assert!(activation.cost.tap_source);
        assert_eq!(activation.timing, ActivationTiming::Sorcery);

        // Matching public_activation marker succeeds; mismatched timing fails closed.
        let eff = vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})];
        let ok_pa = catalog_ability(
            ManaCost {
                generic: 1,
                colored: [0; 6],
            },
            "{1}",
            ActivationFlags {
                tap_source: false,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: false,
            },
            &[],
            &[(
                "public_activation",
                json!({"schema_version": 1, "timing": "priority"}),
            )],
            vec![],
            &[],
            eff.clone(),
            "battlefield",
        );
        let (record, program) = base_ctx("Creature", vec![ok_pa]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).is_ok());

        let bad_pa = catalog_ability(
            ManaCost {
                generic: 1,
                colored: [0; 6],
            },
            "{1}",
            ActivationFlags {
                tap_source: false,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: false,
            },
            &[],
            &[(
                "public_activation",
                json!({"schema_version": 3, "timing": "opponents_sorcery"}),
            )],
            vec![],
            &[],
            eff,
            "battlefield",
        );
        let (record, program) = base_ctx("Creature", vec![bad_pa]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
    }

    #[test]
    fn lowers_reconfigure_unattach_with_rccp_and_channel_gain_life_builtin() {
        let mana = ManaCost {
            generic: 5,
            colored: [0; 6],
        };
        let mut unattach_ab = catalog_ability(
            mana,
            "{5}",
            ActivationFlags {
                tap_source: false,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: true,
            },
            &[
                ("reconfigure", json!(true)),
                ("activation_conditions", reconfigure_unattach_condition()),
            ],
            &[],
            vec![],
            &[RECONFIGURE_CAPABILITY],
            vec![unattach_source_effect()],
            "battlefield",
        );
        if let Some(obj) = unattach_ab.handlers[0].as_object_mut() {
            obj.insert("requires_complete_card_program".into(), json!(true));
            if let Some(body) = obj.get_mut("ability").and_then(Value::as_object_mut) {
                body.remove("source_counter_removal_cost");
            }
        }
        let (record, program) = base_ctx("Artifact Creature — Equipment Boar", vec![unattach_ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated");
        };
        assert_eq!(
            activation.requirements.attachment,
            Some(AttachmentActivation::ReconfigureUnattach)
        );

        // Channel with verified builtin:gain-life:4 key (Ghost-Lit Redeemer shape).
        let ch_mana = ManaCost {
            generic: 1,
            colored: [1, 0, 0, 0, 0, 0],
        };
        let mut ch_ab = catalog_ability(
            ch_mana,
            "{1}{W}",
            ActivationFlags {
                tap_source: false,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: false,
            },
            &[
                ("zones", json!(["hand"])),
                ("discard_source", json!(true)),
                ("builtin_semantic_key", json!("builtin:gain-life:4")),
            ],
            &[],
            vec![],
            &["life.change.effect"],
            vec![json!({"op": "life", "player": "$controller", "delta": 4})],
            "hand",
        );
        ch_ab.provenance = json!({ "template_id": "gain-life-controller-v1" });
        let (record, program) = base_ctx("Creature — Spirit", vec![ch_ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated");
        };
        assert_eq!(activation.access, ActivationAccess::HandOwner);
        assert_eq!(activation.cost.mana, ch_mana);
    }

    #[test]
    fn extract_metadata_accepts_granted_ab_with_matching_key() {
        let mut ab = catalog_ability(
            zero_mana(),
            "{T}",
            ActivationFlags {
                tap_source: true,
                sacrifice_source: false,
                mana_ability: true,
                sorcery_speed: false,
            },
            &[],
            &[],
            vec![],
            &[FIXED_MANA_OUTPUT_CAPABILITY],
            vec![],
            "battlefield",
        );
        ab.ability_id = "ability:granted:front:n1".to_string();
        ab.key = "00000000-0000-0000-0000-000000000001:ability:granted:front:n1".to_string();
        if let Some(body) = ab.handlers[0]
            .get_mut("ability")
            .and_then(Value::as_object_mut)
        {
            body.insert("builtin_semantic_key".into(), json!(ab.key));
        }
        let (record, program) = base_ctx("Enchantment", vec![ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let raw = program.abilities[0].handlers[0]
            .get("ability")
            .and_then(Value::as_object)
            .unwrap();
        let meta = extract_metadata(&ctx, &program.abilities[0], raw).unwrap();
        assert_eq!(meta.ability_id, "ab1");
    }

    #[test]
    fn lowers_typecycling_and_rejects_mismatched_selector() {
        let mana = ManaCost {
            generic: 2,
            colored: [0; 6],
        };
        let selector = json!({
            "subtypes_any": ["plains"],
            "types": ["land"],
        });
        let key = "00000000-0000-0000-0000-000000000001:ability:ab1".to_string();
        let meta = SourceMeta {
            ability_id: "ab1".to_string(),
            line_index: 0,
            oracle_line: "Plainscycling {2}".to_string(),
            cost_text: "{2}".to_string(),
            effect_text: "Search your library for a Plains card, reveal it, put it into your hand, then shuffle.".to_string(),
        };
        let mana_json = mana_cost_to_json(mana);
        let flags = ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        };
        let mut seed = Map::new();
        seed.insert("builtin_semantic_key".into(), json!(&key));
        seed.insert("fixed_mana_outputs".into(), json!([]));
        seed.insert("color_set_mana_output".into(), Value::Null);
        seed.insert("mana_spend_restriction".into(), Value::Null);
        seed.insert("target_schema".into(), Value::Null);
        let mut cat_payload = expected_catalog_map(&meta, &mana_json, flags, &seed);
        cat_payload.insert("zones".into(), json!(["hand"]));
        cat_payload.insert("discard_source".into(), json!(true));
        let cost_schema = expected_cost_schema(
            &mana_json,
            "{2}",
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
        let tc_handler = json!({
            "handler_id": TYPECYCLING,
            "schema_version": 1,
            "event": "activate",
            "ability": {
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": "Plainscycling {2}",
                "cost_text": "{2}",
                "mana_cost": mana_json,
                "label": "Plains",
                "search_selector": selector.clone(),
            }
        });
        let search_effect = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": selector,
            "destination": "hand",
            "reveal": true,
            "shuffle_after": true,
        });
        let ab = AbilityIR {
            key,
            ability_id: "ability:ab1".to_string(),
            face_id: Some("front".to_string()),
            event: "activate".to_string(),
            active_zone: "hand".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![TYPECYCLING_CAPABILITY.to_string()],
            effects: vec![search_effect],
            handlers: vec![tc_handler, catalog_envelope(Value::Object(cat_payload))],
            cost_schema: Some(cost_schema),
            ..AbilityIR::default()
        };
        let (record, program) = base_ctx("Creature — Dragon Spirit", vec![ab.clone()]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated");
        };
        assert_eq!(activation.access, ActivationAccess::CyclingHand);
        assert_eq!(activation.timing, ActivationTiming::Priority);
        assert_eq!(activation.cost.mana, mana);

        let mut bad = ab;
        bad.effects[0]["selector"] = json!({"subtypes_any": ["island"], "types": ["land"]});
        let (record, program) = base_ctx("Creature — Dragon Spirit", vec![bad]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
    }

    #[test]
    fn lowers_catalogless_granted_activation_with_and_without_choices() {
        let granted_id = "ability:granted:front:n1".to_string();
        let key = format!("00000000-0000-0000-0000-000000000001:{granted_id}");
        let mut cost = expected_cost_schema(
            &mana_cost_to_json(zero_mana()),
            "{T}",
            true,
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
        if let Some(obj) = cost.as_object_mut() {
            obj.insert("choices".into(), json!([]));
        }
        let ab = AbilityIR {
            key: key.clone(),
            ability_id: granted_id.clone(),
            face_id: Some("front".to_string()),
            event: "activate".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![],
            effects: vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})],
            handlers: vec![],
            cost_schema: Some(cost),
            ..AbilityIR::default()
        };
        let (record, program) = base_ctx("Creature — Sliver", vec![ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated");
        };
        assert!(activation.cost.tap_source);
        assert!(lower_object_costs(&ctx, &program.abilities[0]).unwrap().is_none());

        let discard_choice = json!({
            "k": "discard_one",
            "n": 1,
            "z": "hand",
            "q": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": true,
                "owner": "$actor",
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [],
                "types_any": [],
                "zones": ["hand"],
            },
        });
        let mut choice_cost = expected_cost_schema(
            &mana_cost_to_json(zero_mana()),
            "Discard a card",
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
        if let Some(obj) = choice_cost.as_object_mut() {
            obj.insert("choices".into(), json!([discard_choice]));
        }
        let ab_ch = AbilityIR {
            key,
            ability_id: granted_id,
            face_id: Some("front".to_string()),
            event: "activate".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![SELECTED_ZONE_CHANGE_CAPABILITY.to_string()],
            effects: vec![json!({"op": "draw", "count": 1, "player": "$controller", "private": true})],
            handlers: vec![],
            cost_schema: Some(choice_cost),
            ..AbilityIR::default()
        };
        let (record, program) = base_ctx("Enchantment — Aura", vec![ab_ch]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated");
        };
        assert!(!activation.cost.tap_source);
        let spec = lower_object_costs(&ctx, &program.abilities[0]).unwrap().unwrap();
        assert_eq!(spec.objects.len(), 1);
    }

    #[test]
    fn lowers_priced_dynamic_mana_lands_and_rejects_sacrifice_or_untapped() {
        let mana = ManaCost {
            generic: 3,
            colored: [0; 6],
        };
        let dynamic_output = json!({
            "amount": {
                "counter_name": null,
                "exclude_attached_object": false,
                "exclude_source": false,
                "query": {
                    "colors_all": [],
                    "colors_any": [],
                    "controller": null,
                    "exclude_ref": null,
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "known_to_actor": null,
                    "owner": null,
                    "subtypes_all": ["swamp"],
                    "supertypes_all": ["basic"],
                    "tapped": null,
                    "token": null,
                    "types_all": ["land"],
                    "types_any": [],
                    "zones": ["battlefield"],
                },
                "schema_version": 1,
                "scope": "controller_zone",
            },
            "colors": ["B"],
            "kind": "public_quantity_mana",
            "restriction": null,
            "schema_version": 1,
            "selection": "fixed",
        });
        let handler = json!({
            "handler_id": PUBLIC_QUANTITY,
            "schema_version": 1,
            "event": "activate",
            "ability": {
                "costs": {
                    "ability_id": "ab1",
                    "cost_text": "{3}, {T}",
                    "effect_text": "Effect.",
                    "life_payment": 0,
                    "line_index": 0,
                    "mana_cost": mana_cost_to_json(mana),
                    "modes": [{ "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0 } }],
                    "oracle_line": "{3}, {T}: Effect.",
                    "sacrifice_source": false,
                    "tap_source": true,
                },
                "output": dynamic_output,
            },
        });
        let ab = catalog_ability(
            mana,
            "{3}, {T}",
            ActivationFlags {
                tap_source: true,
                sacrifice_source: false,
                mana_ability: true,
                sorcery_speed: false,
            },
            &[("dynamic_mana_output", dynamic_output.clone())],
            &[],
            vec![handler],
            &[PUBLIC_QUANTITY_MANA_CAPABILITY],
            vec![],
            "battlefield",
        );
        let (record, program) = base_ctx("Land", vec![ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated dynamic mana");
        };
        assert_eq!(activation.cost.mana, mana);
        assert!(matches!(
            activation.result,
            ActivationResult::Mana(ManaOutput::Quantity { .. })
        ));

        // Sacrifice-source priced dynamic mana must still fail closed.
        let bad_handler = json!({
            "handler_id": PUBLIC_QUANTITY,
            "schema_version": 1,
            "event": "activate",
            "ability": {
                "costs": {
                    "ability_id": "ab1",
                    "cost_text": "{3}, {T}",
                    "effect_text": "Effect.",
                    "life_payment": 0,
                    "line_index": 0,
                    "mana_cost": mana_cost_to_json(mana),
                    "modes": [{ "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0 } }],
                    "oracle_line": "{3}, {T}: Effect.",
                    "sacrifice_source": true,
                    "tap_source": true,
                },
                "output": dynamic_output,
            },
        });
        let bad_ab = catalog_ability(
            mana,
            "{3}, {T}",
            ActivationFlags {
                tap_source: true,
                sacrifice_source: true,
                mana_ability: true,
                sorcery_speed: false,
            },
            &[("dynamic_mana_output", dynamic_output)],
            &[],
            vec![bad_handler],
            &[PUBLIC_QUANTITY_MANA_CAPABILITY],
            vec![],
            "battlefield",
        );
        let (record, program) = base_ctx("Land", vec![bad_ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
    }

    #[test]
    fn lowers_outlast_with_keyword_cost_text_and_rejects_mismatch() {
        let mana = ManaCost {
            generic: 1,
            colored: [0, 0, 1, 0, 0, 0],
        };
        let outlast_handler = json!({
            "handler_id": FIXED_COUNTER_KEYWORD,
            "schema_version": 1,
            "event": "activate",
            "ability": {
                "ability_id": "ab1",
                "amount": 1,
                "cost_text": "{1}{B}",
                "line_index": 0,
                "mana_cost": mana_cost_to_json(mana),
                "mechanic": "outlast",
                "oracle_line": "{1}{B}, {T}: Effect.",
            },
        });
        let outlast_eff = vec![json!({
            "op": "place_counters",
            "counter": "+1/+1",
            "amount": 1,
            "card": "$source.zone_object",
            "source": "$source",
        })];
        let ok_ab = catalog_ability(
            mana,
            "{1}{B}, {T}",
            ActivationFlags {
                tap_source: true,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: true,
            },
            &[],
            &[],
            vec![outlast_handler],
            &[COUNTER_KEYWORD_CAPABILITY, "counter.producer.fixed_effect"],
            outlast_eff.clone(),
            "battlefield",
        );
        let (record, program) = base_ctx("Creature — Human Warrior", vec![ok_ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated outlast");
        };
        assert!(activation.cost.tap_source);
        assert_eq!(activation.cost.mana, mana);
        assert_eq!(activation.timing, ActivationTiming::Sorcery);

        let bad_handler = json!({
            "handler_id": FIXED_COUNTER_KEYWORD,
            "schema_version": 1,
            "event": "activate",
            "ability": {
                "ability_id": "ab1",
                "amount": 1,
                "cost_text": "{2}{B}",
                "line_index": 0,
                "mana_cost": mana_cost_to_json(mana),
                "mechanic": "outlast",
                "oracle_line": "{1}{B}, {T}: Effect.",
            },
        });
        let bad_ab = catalog_ability(
            mana,
            "{1}{B}, {T}",
            ActivationFlags {
                tap_source: true,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: true,
            },
            &[],
            &[],
            vec![bad_handler],
            &[COUNTER_KEYWORD_CAPABILITY, "counter.producer.fixed_effect"],
            outlast_eff,
            "battlefield",
        );
        let (record, program) = base_ctx("Creature — Human Warrior", vec![bad_ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).is_err());
    }

    #[test]
    fn lowers_nonmana_builtin_equip_and_compact_cost_schema_and_rejects_mismatch() {
        let equip_target = equip_target_schema();
        let equip_eff = vec![json!({
            "op": "attach",
            "equipment": "$source.zone_object",
            "creature": "$target.0",
            "reason": "Equip",
        })];
        let mut equip_ab = catalog_ability(
            zero_mana(),
            "Pay 3 life",
            ActivationFlags {
                tap_source: false,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: true,
            },
            &[
                ("builtin_semantic_key", json!("builtin:equip")),
                ("life_payment", json!(3)),
                ("target_schema", equip_target.clone()),
            ],
            &[],
            vec![],
            &["attachment.action.fixed_source", "attachment.equip.fixed_nonmana"],
            equip_eff,
            "battlefield",
        );
        equip_ab.target_schema = Some(equip_target);
        let (record, program) = base_ctx("Artifact — Equipment", vec![equip_ab.clone()]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated non-mana Equip");
        };
        assert_eq!(activation.cost.life_payment, 3);
        assert_eq!(activation.timing, ActivationTiming::Sorcery);
        assert_eq!(activation.requirements.attachment, Some(AttachmentActivation::Equip));

        // Non-equipment face must fail closed.
        let (bad_rec, bad_prog) = base_ctx("Artifact", vec![equip_ab]);
        let bad_ctx = LoweringContext::new(&bad_rec, &bad_prog, 6);
        assert!(lower_activation(&bad_ctx, &bad_prog.abilities[0]).is_err());

        // Compact cost_schema matches exact mana + tap / tap_source flags.
        let flags_tap = ActivationFlags {
            tap_source: true,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        };
        let mana_1g = ManaCost {
            generic: 1,
            colored: [0, 0, 0, 0, 1, 0],
        };
        assert!(compact_cost_schema_matches(
            Some(&json!({"mana": "{1}{G}", "tap": true})),
            mana_1g,
            flags_tap,
            false,
            0,
            None,
            false,
            false,
            false,
            false,
        ));
        assert!(compact_cost_schema_matches(
            Some(&json!({"mana": "{1}{G}", "tap_source": true})),
            mana_1g,
            flags_tap,
            false,
            0,
            None,
            false,
            false,
            false,
            false,
        ));
        assert!(!compact_cost_schema_matches(
            Some(&json!({"mana": "{1}{G}", "tap": true, "tap_source": true})),
            mana_1g,
            flags_tap,
            false,
            0,
            None,
            false,
            false,
            false,
            false,
        ));
        assert!(!compact_cost_schema_matches(
            Some(&json!({"mana": "{2}{G}", "tap": true})),
            mana_1g,
            flags_tap,
            false,
            0,
            None,
            false,
            false,
            false,
            false,
        ));
        assert!(!compact_cost_schema_matches(
            Some(&json!({"mana": "{1}{G}", "tap": false})),
            mana_1g,
            flags_tap,
            false,
            0,
            None,
            false,
            false,
            false,
            false,
        ));
    }

    #[test]
    fn lowers_channel_basic_land_search_and_names_local_mana_reduction() {
        let mana = ManaCost {
            generic: 2,
            colored: [0, 0, 0, 0, 1, 0],
        };
        let search_eff = vec![json!({
            "op": "search",
            "zone": "library",
            "destination": "battlefield",
            "enters_tapped_override": true,
            "shuffle_after": true,
            "count": {"minimum": 1, "maximum": 1},
            "selector": {"supertypes": ["basic"], "types": ["land"]},
        })];
        let tanuki = catalog_ability(
            mana,
            "{2}{G}, Discard this card",
            ActivationFlags {
                tap_source: false,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: false,
            },
            &[
                ("zones", json!(["hand"])),
                ("discard_source", json!(true)),
                ("library_search_types", json!(["basic land"])),
            ],
            &[],
            vec![],
            &["activation.source_zone_change.fixed", "library.search.fixed_to_battlefield"],
            search_eff,
            "hand",
        );
        let (record, program) = base_ctx("Enchantment Creature — Dog", vec![tanuki]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated Channel basic-land search");
        };
        assert_eq!(activation.access, ActivationAccess::HandOwner);
        assert_eq!(activation.cost.mana, mana);

        let mut reduction_raw = Map::new();
        reduction_raw.insert(
            "ability_local_mana_reduction".into(),
            json!({"scope": "controller_zone"}),
        );
        assert_eq!(
            describe_unported_catalog_field(&reduction_raw),
            Some("ability_local_mana_reduction (missing from ActivationRequirements)")
        );
    }

    #[test]
    fn lowers_snow_payment_options_and_rejects_mismatch_or_pre_v6() {
        let mana = ManaCost {
            generic: 1,
            colored: [0; 6],
        };
        let options = json!([{
            "id": "complex",
            "life_payment": 0,
            "requirements": {
                "B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0
            },
            "schema_version": 1,
            "snow_payment": 1
        }]);
        let yeti = catalog_ability(
            mana,
            "{1}{S}",
            ActivationFlags {
                tap_source: false,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: false,
            },
            &[
                ("complex_symbols", json!([])),
                ("mana_cost_options", options.clone()),
            ],
            &[
                ("complex_symbols", json!([])),
                ("mana_cost_options", options.clone()),
            ],
            vec![],
            &[MANA_COST_OPTIONS_CAPABILITY],
            vec![json!({"op": "noop"})],
            "battlefield",
        );
        let (record, program) = base_ctx("Creature — Yeti", vec![yeti]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated snow option");
        };
        assert_eq!(
            activation.requirements.price_options,
            vec![ActivationPriceOption {
                id: PriceOptionId(0),
                mana,
                life: 0,
                snow: 1,
            }]
        );

        // Pre-v6 must still reject snow price options.
        let v5_ctx = LoweringContext::new(&record, &program, 5);
        assert!(lower_activation(&v5_ctx, &program.abilities[0]).is_err());

        // Mismatched snow_payment (2 vs printed {S}) must fail closed.
        let bad_options = json!([{
            "id": "complex",
            "life_payment": 0,
            "requirements": {
                "B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0
            },
            "schema_version": 1,
            "snow_payment": 2
        }]);
        let bad = catalog_ability(
            mana,
            "{1}{S}",
            ActivationFlags {
                tap_source: false,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: false,
            },
            &[
                ("complex_symbols", json!([])),
                ("mana_cost_options", bad_options.clone()),
            ],
            &[
                ("complex_symbols", json!([])),
                ("mana_cost_options", bad_options),
            ],
            vec![],
            &[MANA_COST_OPTIONS_CAPABILITY],
            vec![json!({"op": "noop"})],
            "battlefield",
        );
        let (bad_rec, bad_prog) = base_ctx("Creature — Yeti", vec![bad]);
        let bad_ctx = LoweringContext::new(&bad_rec, &bad_prog, 6);
        assert!(lower_activation(&bad_ctx, &bad_prog.abilities[0]).is_err());

        // Pure {S} with zero ordinary mana must also validate.
        let pure_snow_opts = json!([{
            "id": "complex",
            "life_payment": 0,
            "requirements": {
                "B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0
            },
            "schema_version": 1,
            "snow_payment": 1
        }]);
        let pure_snow = catalog_ability(
            zero_mana(),
            "{S}",
            ActivationFlags {
                tap_source: false,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: false,
            },
            &[
                ("complex_symbols", json!([])),
                ("mana_cost_options", pure_snow_opts.clone()),
            ],
            &[
                ("complex_symbols", json!([])),
                ("mana_cost_options", pure_snow_opts),
            ],
            vec![],
            &[MANA_COST_OPTIONS_CAPABILITY],
            vec![json!({"op": "noop"})],
            "battlefield",
        );
        let (shade_rec, shade_prog) = base_ctx("Creature — Shade", vec![pure_snow]);
        let shade_ctx = LoweringContext::new(&shade_rec, &shade_prog, 6);
        let AbilityKind::Activated { activation } =
            lower_activation(&shade_ctx, &shade_prog.abilities[0])
                .unwrap()
                .unwrap()
        else {
            panic!("expected Activated pure snow option");
        };
        assert_eq!(activation.requirements.price_options[0].snow, 1);
    }

    #[test]
    fn lowers_extended_public_conditions_and_rejects_invalid_bounds() {
        let (record, program) = base_ctx("Creature — Lizard", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let v5_ctx = LoweringContext::new(&record, &program, 5);

        let check = |cond: Value| -> LoweringResult<Option<PublicCondition>> {
            let mut reqs = ActivationRequirements::default();
            lower_activation_conditions(&ctx, &[cond], &mut reqs)?;
            Ok(reqs.condition)
        };

        assert_eq!(
            check(json!({"kind": "not_controllers_turn", "minimum": null, "card_type": null}))
                .unwrap(),
            Some(PublicCondition::OtherTurn)
        );
        assert_eq!(
            check(json!({"not_your_turn": true})).unwrap(),
            Some(PublicCondition::OtherTurn)
        );
        assert_eq!(
            check(json!({"kind": "controller_has_citys_blessing", "minimum": null, "card_type": null}))
                .unwrap(),
            Some(PublicCondition::ControllerHasCitysBlessing)
        );
        assert_eq!(
            check(json!({"kind": "opponent_lost_life_this_turn", "minimum": null, "card_type": null}))
                .unwrap(),
            Some(PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::LifeLost {
                        scope: ZoneScope::Opponent,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                minimum: 1,
            })
        );
        assert_eq!(
            check(json!({"kind": "controller_cast_instant_sorcery_this_turn", "minimum": null, "card_type": null}))
                .unwrap(),
            Some(PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::InstantOrSorcerySpellsCast {
                        scope: ZoneScope::Controller,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                minimum: 1,
            })
        );
        assert_eq!(
            check(json!({"kind": "source_no_charge_counters", "minimum": null, "card_type": null}))
                .unwrap(),
            Some(PublicCondition::QuantityAtMost {
                quantity: QueryQuantity {
                    domain: QueryDomain::SourceCounter {
                        counter: CounterKind::Charge,
                    },
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                maximum: 0,
            })
        );

        let hand_query = json!({
            "colors_all": [],
            "colors_any": [],
            "controller": null,
            "exclude_ref": null,
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": null,
            "owner": null,
            "subtypes_all": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": [],
            "types_any": [],
            "zones": ["hand"]
        });
        assert!(matches!(
            check(json!({
                "kind": "public_query_count",
                "minimum": 0,
                "maximum": 0,
                "card_type": null,
                "query": hand_query,
            }))
            .unwrap(),
            Some(PublicCondition::QuantityAtMost { maximum: 0, .. })
        ));
        assert!(matches!(
            check(json!({
                "kind": "public_query_count",
                "minimum": 7,
                "maximum": 7,
                "card_type": null,
                "query": hand_query,
            }))
            .unwrap(),
            Some(PublicCondition::All { ref conditions }) if conditions.len() == 2
        ));

        // Adjacent rejects: inverted bounds, negative min, pre-v6, and false shorthand.
        assert!(
            check(json!({
                "kind": "public_query_count",
                "minimum": 5,
                "maximum": 3,
                "card_type": null,
                "query": hand_query,
            }))
            .is_err()
        );
        assert!(
            check(json!({
                "kind": "public_query_count",
                "minimum": -1,
                "maximum": 0,
                "card_type": null,
                "query": hand_query,
            }))
            .is_err()
        );
        assert!(check(json!({"not_your_turn": false})).is_err());
        let mut v5_reqs = ActivationRequirements::default();
        assert!(
            lower_activation_conditions(
                &v5_ctx,
                &[json!({"kind": "not_controllers_turn", "minimum": null, "card_type": null})],
                &mut v5_reqs
            )
            .is_err()
        );
    }

    #[test]
    fn granted_equip_requires_conditional_fixed_public_state_grant_and_rejects_unconditional_query_grant()
    {
        let mana = ManaCost {
            generic: 0,
            colored: [0; 6],
        };
        let mut granted = catalog_ability(
            mana,
            "{0}",
            ActivationFlags {
                tap_source: false,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: true,
            },
            &[("target_schema", equip_target_schema())],
            &[],
            vec![],
            GRANTED_EQUIP_CAPABILITIES,
            vec![attach_source_effect()],
            "battlefield",
        );
        granted.ability_id = "ability:granted:front:n2".into();
        if let Some(body) = granted.handlers[0]
            .get_mut("ability")
            .and_then(Value::as_object_mut)
        {
            body.insert("builtin_semantic_key".into(), json!("builtin:equip"));
        }
        granted.target_schema = Some(equip_target_schema());
        let conditional_static = AbilityIR {
            ability_id: "static:front:n2".into(),
            key: "k:static".into(),
            face_id: Some("front".into()),
            event: "characteristics.evaluate".into(),
            active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            capability_dependencies: vec!["continuous.ability.fixed_public_state_grant".into()],
            handlers: vec![json!({
                "handler_id": "continuous.characteristics.fixed-public-state.v2",
                "schema_version": 2,
                "event": "characteristics.evaluate",
                "source_condition": {
                    "kind": "query_count_at_least",
                    "amount": 3,
                },
            })],
            ..AbilityIR::default()
        };
        let (record, program) = base_ctx(
            "Creature — Human Knight",
            vec![granted.clone(), conditional_static.clone()],
        );
        let ctx = LoweringContext::new(&record, &program, 6);
        let AbilityKind::GrantedEquip { activation } = lower_activation(&ctx, &program.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected GrantedEquip granted equip");
        };
        assert_eq!(activation.requirements.attachment, Some(AttachmentActivation::Equip));

        // Unconditional fixed-query-grant.v1 sibling without source_condition must fail closed.
        let mut unconditional_static = conditional_static.clone();
        unconditional_static.capability_dependencies = vec![
            "continuous.ability.fixed_query_grant".into(),
            EQUIP_CAPABILITY.into(),
        ];
        unconditional_static.handlers = vec![json!({
            "handler_id": "continuous.ability.fixed-query-grant.v1",
            "schema_version": 1,
            "event": "characteristics.evaluate",
        })];
        let (uncond_rec, uncond_prog) = base_ctx(
            "Legendary Creature — Human Warrior",
            vec![granted.clone(), unconditional_static],
        );
        let uncond_ctx = LoweringContext::new(&uncond_rec, &uncond_prog, 6);
        assert!(lower_activation(&uncond_ctx, &uncond_prog.abilities[0]).is_err());

        // fixed_public_state_grant sibling lacking a non-null source_condition must fail closed.
        let mut no_cond_static = conditional_static;
        no_cond_static.handlers = vec![json!({
            "handler_id": "continuous.characteristics.fixed-public-state.v2",
            "schema_version": 2,
            "event": "characteristics.evaluate",
            "source_condition": Value::Null,
        })];
        let (bad_rec, bad_prog) = base_ctx(
            "Creature — Human Knight",
            vec![granted, no_cond_static],
        );
        let bad_ctx = LoweringContext::new(&bad_rec, &bad_prog, 6);
        assert!(lower_activation(&bad_ctx, &bad_prog.abilities[0]).is_err());
    }

    #[test]
    fn lowers_aura_self_bounce_and_rejects_mismatched_carriers() {
        let make_aura_bounce = |mana: ManaCost,
                                cost_text: &str,
                                flags: ActivationFlags,
                                destination: &str,
                                source_form: &str,
                                tapped: bool,
                                handler_rccp: bool,
                                move_rccp: bool,
                                null_shadow_key: bool,
                                caps: &[&str],
                                target: Option<Value>| {
            let effect = json!({
                "op": "self_zone_move",
                "origin": "battlefield",
                "destination": destination,
                "source_form": source_form,
                "tapped": tapped,
            });
            let mut ab = catalog_ability(
                mana,
                cost_text,
                flags,
                &[],
                &[],
                vec![],
                caps,
                vec![effect],
                "battlefield",
            );
            let mut shadow = ab.handlers[0]["ability"]
                .as_object()
                .expect("catalog payload")
                .clone();
            if null_shadow_key {
                shadow.insert("builtin_semantic_key".into(), Value::Null);
            }
            if let Some(ref tgt) = target {
                if let Some(cat_obj) = ab.handlers[0]["ability"].as_object_mut() {
                    cat_obj.insert("target_schema".into(), tgt.clone());
                }
                shadow.insert("target_schema".into(), tgt.clone());
                ab.target_schema = Some(tgt.clone());
            }
            ab.handlers.push(json!({
                "event": "activate",
                "handler_id": SELF_ZONE_MOVE,
                "requires_complete_card_program": handler_rccp,
                "schema_version": 1,
                "move": {
                    "ability": shadow,
                    "origin": "battlefield",
                    "destination": destination,
                    "requires_complete_card_program": move_rccp,
                    "schema_version": 1,
                    "source_form": source_form,
                    "tapped": tapped,
                },
            }));
            ab
        };

        let white = ManaCost {
            generic: 0,
            colored: [1, 0, 0, 0, 0, 0],
        };
        let priority_flags = ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        };
        let valid_ab = make_aura_bounce(
            white,
            "{W}",
            priority_flags,
            "hand",
            "aura",
            false,
            false,
            false,
            true,
            &["zone.self_move.activated"],
            None,
        );

        let (rec, prog) = base_ctx("Enchantment — Aura", vec![valid_ab.clone()]);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let AbilityKind::Activated { activation } =
            lower_activation(&ctx, &prog.abilities[0]).unwrap().unwrap()
        else {
            panic!("expected Activated aura self-bounce");
        };
        assert_eq!(activation.access, ActivationAccess::BattlefieldController);
        assert_eq!(activation.timing, ActivationTiming::Priority);
        assert_eq!(activation.cost.mana, white);
        assert!(!activation.cost.tap_source);
        assert!(!activation.cost.sacrifice_source);
        assert!(!activation.cost.exile_source);
        assert_eq!(activation.cost.life_payment, 0);
        assert_eq!(activation.cost.loyalty_delta, None);
        assert_eq!(activation.result, ActivationResult::Stack);
        assert!(activation.requirements.is_empty());
        assert!(activation.validate(None).is_ok());

        // Pre-v6 must fail closed.
        let v5_ctx = LoweringContext::new(&rec, &prog, 5);
        assert!(lower_activation(&v5_ctx, &prog.abilities[0]).is_err());

        // Non-Aura face must fail closed.
        let (non_aura_rec, non_aura_prog) = base_ctx("Enchantment", vec![valid_ab]);
        let non_aura_ctx = LoweringContext::new(&non_aura_rec, &non_aura_prog, 6);
        assert!(lower_activation(&non_aura_ctx, &non_aura_prog.abilities[0]).is_err());

        let rejects = [
            // Wrong destination
            make_aura_bounce(
                white,
                "{W}",
                priority_flags,
                "graveyard",
                "aura",
                false,
                false,
                false,
                true,
                &["zone.self_move.activated"],
                None,
            ),
            // Wrong source form
            make_aura_bounce(
                white,
                "{W}",
                priority_flags,
                "hand",
                "card",
                false,
                false,
                false,
                true,
                &["zone.self_move.activated"],
                None,
            ),
            // Tapped flag true
            make_aura_bounce(
                white,
                "{W}",
                priority_flags,
                "hand",
                "aura",
                true,
                false,
                false,
                true,
                &["zone.self_move.activated"],
                None,
            ),
            // requires_complete_card_program true on handler or move
            make_aura_bounce(
                white,
                "{W}",
                priority_flags,
                "hand",
                "aura",
                false,
                true,
                false,
                true,
                &["zone.self_move.activated"],
                None,
            ),
            make_aura_bounce(
                white,
                "{W}",
                priority_flags,
                "hand",
                "aura",
                false,
                false,
                true,
                true,
                &["zone.self_move.activated"],
                None,
            ),
            // Non-null builtin_semantic_key in shadow
            make_aura_bounce(
                white,
                "{W}",
                priority_flags,
                "hand",
                "aura",
                false,
                false,
                false,
                false,
                &["zone.self_move.activated"],
                None,
            ),
            // Zero mana cost
            make_aura_bounce(
                zero_mana(),
                "{0}",
                priority_flags,
                "hand",
                "aura",
                false,
                false,
                false,
                true,
                &["zone.self_move.activated"],
                None,
            ),
            // Missing capability
            make_aura_bounce(
                white,
                "{W}",
                priority_flags,
                "hand",
                "aura",
                false,
                false,
                false,
                true,
                &[],
                None,
            ),
            // Sorcery speed or tap_source
            make_aura_bounce(
                white,
                "{W}",
                ActivationFlags {
                    sorcery_speed: true,
                    ..priority_flags
                },
                "hand",
                "aura",
                false,
                false,
                false,
                true,
                &["zone.self_move.activated"],
                None,
            ),
            make_aura_bounce(
                white,
                "{W}",
                ActivationFlags {
                    tap_source: true,
                    ..priority_flags
                },
                "hand",
                "aura",
                false,
                false,
                false,
                true,
                &["zone.self_move.activated"],
                None,
            ),
            // Extra target_schema
            make_aura_bounce(
                white,
                "{W}",
                priority_flags,
                "hand",
                "aura",
                false,
                false,
                false,
                true,
                &["zone.self_move.activated"],
                Some(equip_target_schema()),
            ),
        ];

        for (idx, bad) in rejects.into_iter().enumerate() {
            let (bad_rec, bad_prog) = base_ctx("Enchantment — Aura", vec![bad]);
            let bad_ctx = LoweringContext::new(&bad_rec, &bad_prog, 6);
            assert!(
                lower_activation(&bad_ctx, &bad_prog.abilities[0]).is_err(),
                "reject case {idx} should fail closed"
            );
        }
    }

    #[test]
    fn lowers_v6_tap_free_sacrifice_source_mana_and_preserves_cost() {
        let flags = ActivationFlags {
            tap_source: false,
            sacrifice_source: true,
            mana_ability: true,
            sorcery_speed: false,
        };
        let make_sac_mana = |mana: ManaCost, cost_text: &str, modes: Value| {
            let handler = json!({
                "handler_id": FIXED,
                "schema_version": 1,
                "event": "activate",
                "ability": {
                    "ability_id": "ab1",
                    "line_index": 0,
                    "oracle_line": format!("{cost_text}: Effect."),
                    "cost_text": cost_text,
                    "effect_text": "Effect.",
                    "mana_cost": mana_cost_to_json(mana),
                    "tap_source": false,
                    "sacrifice_source": true,
                    "life_payment": 0,
                    "modes": modes,
                }
            });
            catalog_ability(
                mana,
                cost_text,
                flags,
                &[("fixed_mana_outputs", modes)],
                &[],
                vec![handler],
                &[FIXED_MANA_OUTPUT_CAPABILITY],
                vec![],
                "battlefield",
            )
        };
        let five_modes = json!([
            { "bundle": { "W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0 } },
        ]);
        let one_generic = ManaCost {
            generic: 1,
            colored: [0; 6],
        };
        let ubr_bundle = json!([
            { "bundle": { "W": 0, "U": 1, "B": 1, "R": 1, "G": 0, "C": 0 } },
        ]);
        let c_bundle = json!([
            { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 1 } },
        ]);

        // Wild Cantor shape ({0}, Sacrifice: any color).
        let cantor = make_sac_mana(zero_mana(), "Sacrifice", five_modes.clone());
        let (rec, prog) = base_ctx("Creature — Human Druid", vec![cantor]);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &prog.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated tap-free sacrifice mana");
        };
        assert!(!activation.cost.tap_source);
        assert!(activation.cost.sacrifice_source);
        assert_eq!(
            activation.result,
            ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(
                ManaColor::ALL[..5].to_vec()
            )))
        );

        // Crosis's Attendant shape ({1}, Sacrifice: {U}{B}{R}).
        let attendant = make_sac_mana(one_generic, "{1}, Sacrifice", ubr_bundle);
        let (rec, prog) = base_ctx("Artifact Creature — Golem", vec![attendant]);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &prog.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated priced tap-free sacrifice mana");
        };
        assert!(!activation.cost.tap_source);
        assert!(activation.cost.sacrifice_source);
        assert_eq!(activation.cost.mana, one_generic);
        assert_eq!(
            activation.result,
            ActivationResult::Mana(ManaOutput::FixedBundle([0, 1, 1, 1, 0, 0]))
        );

        // Incubator Drone / Scion shape ({0}, Sacrifice: {C}).
        let drone_sac = make_sac_mana(zero_mana(), "Sacrifice", c_bundle.clone());
        let (rec, prog) = base_ctx("Creature — Eldrazi Scion", vec![drone_sac]);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx, &prog.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated colorless tap-free sacrifice mana");
        };
        assert!(!activation.cost.tap_source);
        assert!(activation.cost.sacrifice_source);
        assert_eq!(
            activation.result,
            ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]))
        );

        // Pre-v6 must still reject tap-free sacrifice mana.
        let v5_ctx = LoweringContext::new(&rec, &prog, 5);
        assert!(lower_activation(&v5_ctx, &prog.abilities[0]).is_err());

        // Tap-free non-sacrifice mana must still fail closed on v6.
        let no_cost_flags = ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: true,
            sorcery_speed: false,
        };
        let no_cost_handler = json!({
            "handler_id": FIXED,
            "schema_version": 1,
            "event": "activate",
            "ability": {
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": "{0}: Effect.",
                "cost_text": "{0}",
                "effect_text": "Effect.",
                "mana_cost": mana_cost_to_json(zero_mana()),
                "tap_source": false,
                "sacrifice_source": false,
                "life_payment": 0,
                "modes": c_bundle.clone(),
            }
        });
        let no_cost = catalog_ability(
            zero_mana(),
            "{0}",
            no_cost_flags,
            &[("fixed_mana_outputs", c_bundle)],
            &[],
            vec![no_cost_handler],
            &[FIXED_MANA_OUTPUT_CAPABILITY],
            vec![],
            "battlefield",
        );
        let (bad_rec, bad_prog) = base_ctx("Artifact", vec![no_cost]);
        let bad_ctx = LoweringContext::new(&bad_rec, &bad_prog, 6);
        assert!(lower_activation(&bad_ctx, &bad_prog.abilities[0]).is_err());
    }

    #[test]
    fn surfaces_w8_mana_diagnostics_for_blocked_tap_free_and_conditional_mana() {
        let make_fixed_handler = |mana: ManaCost, cost_text: &str, tap: bool, sac: bool, modes: Value| {
            json!({
                "handler_id": FIXED,
                "schema_version": 1,
                "event": "activate",
                "ability": {
                    "ability_id": "ab1",
                    "line_index": 0,
                    "oracle_line": format!("{cost_text}: Effect."),
                    "cost_text": cost_text,
                    "effect_text": "Effect.",
                    "mana_cost": mana_cost_to_json(mana),
                    "tap_source": tap,
                    "sacrifice_source": sac,
                    "life_payment": 0,
                    "modes": modes,
                }
            })
        };
        let five_modes = json!([
            { "bundle": { "W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0 } },
        ]);
        let triple_five_modes = json!([
            { "bundle": { "W": 3, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 3, "B": 0, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": 3, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": 0, "R": 3, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 3, "C": 0 } },
        ]);
        let c_bundle = json!([
            { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 1 } },
        ]);

        // 1. Tap-free filter mana ({1}{G}: any color) fails closed with W8 diagnostic on v6.
        let filter_mana = ManaCost {
            generic: 1,
            colored: [0, 0, 0, 0, 1, 0],
        };
        let filter_ab = catalog_ability(
            filter_mana,
            "{1}{G}",
            ActivationFlags {
                tap_source: false,
                sacrifice_source: false,
                mana_ability: true,
                sorcery_speed: false,
            },
            &[("fixed_mana_outputs", five_modes.clone())],
            &[],
            vec![make_fixed_handler(filter_mana, "{1}{G}", false, false, five_modes)],
            &[FIXED_MANA_OUTPUT_CAPABILITY],
            vec![],
            "battlefield",
        );
        let (rec, prog) = base_ctx("Creature — Elf", vec![filter_ab]);
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let err = lower_activation(&ctx_v6, &prog.abilities[0])
            .expect_err("filter mana must fail closed until validate_priced_mana_input admits it");
        assert!(err
            .message
            .contains("the admitted mana source requires a closed tap price and no result rider"));
        assert!(err.message.contains("validate_priced_mana_input"));

        // Pre-v6 must skip the W8 hook and keep the baseline error message.
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        let err_v5 = lower_activation(&ctx_v5, &prog.abilities[0]).expect_err("v5 must reject");
        assert_eq!(
            err_v5.message,
            "the admitted mana source requires a closed tap price and no result rider"
        );

        // 2. Tap-free triple-color sacrifice mana (Verdant Eidolon) fails closed with W8 diagnostic.
        let g_mana = ManaCost {
            generic: 0,
            colored: [0, 0, 0, 0, 1, 0],
        };
        let verdant_ab = catalog_ability(
            g_mana,
            "{G}, Sacrifice",
            ActivationFlags {
                tap_source: false,
                sacrifice_source: true,
                mana_ability: true,
                sorcery_speed: false,
            },
            &[("fixed_mana_outputs", triple_five_modes.clone())],
            &[],
            vec![make_fixed_handler(
                g_mana,
                "{G}, Sacrifice",
                false,
                true,
                triple_five_modes,
            )],
            &[FIXED_MANA_OUTPUT_CAPABILITY],
            vec![],
            "battlefield",
        );
        let (rec, prog) = base_ctx("Creature — Spirit", vec![verdant_ab]);
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let err = lower_activation(&ctx_v6, &prog.abilities[0])
            .expect_err("triple-color sacrifice mana must fail closed");
        assert!(err
            .message
            .contains("the admitted mana source requires a closed tap price and no result rider"));
        assert!(err.message.contains("MultipleOfOneColor"));

        // 3. Battlefield mana with source_counter_removal_cost preserves baseline substring
        //    and surfaces the exact W8 mana-condition diagnostic.
        let counter_cost = json!({
            "amount": 1,
            "counter_name": "charge",
            "schema_version": 1
        });
        let cond_ab = catalog_ability(
            zero_mana(),
            "{T}, Remove a charge counter",
            ActivationFlags {
                tap_source: true,
                sacrifice_source: false,
                mana_ability: true,
                sorcery_speed: false,
            },
            &[
                ("fixed_mana_outputs", c_bundle.clone()),
                ("source_counter_removal_cost", counter_cost),
            ],
            &[],
            vec![make_fixed_handler(
                zero_mana(),
                "{T}, Remove a charge counter",
                true,
                false,
                c_bundle,
            )],
            &[FIXED_MANA_OUTPUT_CAPABILITY, SOURCE_COUNTER_CAPABILITY],
            vec![],
            "battlefield",
        );
        let (rec, prog) = base_ctx("Artifact", vec![cond_ab]);
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let err = lower_activation(&ctx_v6, &prog.abilities[0])
            .expect_err("source_counter_removal_cost mana must fail closed");
        assert!(err.message.contains(
            "this activation's checked conditions or selected prices require a battlefield stack ability"
        ));
        assert!(err.message.contains("ActivationSpec::validate()"));
    }

    #[test]
    fn lowers_v6_modal_stack_activation_with_empty_effects() {
        let mana = ManaCost {
            generic: 2,
            colored: [0; 6],
        };
        let flags = ActivationFlags {
            tap_source: false,
            sacrifice_source: true,
            mana_ability: false,
            sorcery_speed: false,
        };
        let mut ab = catalog_ability(
            mana,
            "{2}, Sacrifice",
            flags,
            &[],
            &[],
            vec![],
            &[],
            vec![],
            "battlefield",
        );
        // Insidious Fungus shape: modes populated while ability.effects is empty.
        ab.modes = vec![
            json!({ "effects": [{ "op": "destroy_target" }] }),
            json!({ "effects": [{ "op": "draw_cards", "count": 1 }] }),
        ];

        let (rec, prog) = base_ctx("Creature — Fungus", vec![ab.clone()]);
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let AbilityKind::Activated { activation } = lower_activation(&ctx_v6, &prog.abilities[0])
            .unwrap()
            .unwrap()
        else {
            panic!("expected Activated modal stack ability");
        };
        assert_eq!(activation.result, ActivationResult::Stack);
        assert_eq!(activation.cost.mana, mana);
        assert!(activation.cost.sacrifice_source);

        // Pre-v6 must still reject empty effects even when modes is non-empty.
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        assert!(lower_activation(&ctx_v5, &prog.abilities[0]).is_err());

        // Empty effects with empty modes must still fail closed on v6.
        let mut empty_ab = ab;
        empty_ab.modes = vec![];
        let (empty_rec, empty_prog) = base_ctx("Creature — Fungus", vec![empty_ab]);
        let empty_ctx = LoweringContext::new(&empty_rec, &empty_prog, 6);
        assert!(lower_activation(&empty_ctx, &empty_prog.abilities[0]).is_err());
    }
}
