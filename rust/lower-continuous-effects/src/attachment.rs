//! Attached permanent grants, form/type/color changes, quantified/qualified attachment, and soulbond.

pub mod activation;
pub mod base_stats;
pub mod goad;

pub mod type_changes;

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_i32, exact_str,
    keyword_from_name,
};
use np_lowering_input::input::AbilityIR;
use np_lower_queries::predicates::lower_object_predicate_ext;
use np_lower_queries::quantities::lower_modifier_keywords;

use np_card_program::artifacts::{AbilityKind, Keyword};
use np_card_program::artifacts::continuous::{
    AttachedFormChange, ContinuousModifier, ControlChange, GrantedAbility,
    QualifiedContinuousModifier, RecipientBinding, RecipientQuantityKind,
    RecipientQuantityModifier,
};
use np_card_program::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use np_card_program::artifacts::protection::ProtectionQuality;
use np_card_program::artifacts::quantity::{
    ConditionSubject, PublicCondition, QuantityModifier,
};
use np_card_program::combat_spec::declaration::DeclarationRestriction;
use np_card_program::layer_spec::Modifier;
use np_game_types::object::Zone;

use super::{
    CAP_ATTACHED_FIXED, CAP_DECLARATION_TYPED, CAP_QUALIFIED_ATTACHED, EVENT_EVALUATE,
    HANDLER_ATTACHED, HANDLER_CONDITIONAL, HANDLER_DECLARATION_COMPONENT,
    HANDLER_QUALIFIED_ATTACHED,
};
use super::common::{
    ATTACHMENT_MODIFIER_KEYS, ContinuousQualifiers, bare_creature_predicate, build_envelope,
    build_modifier, empty_modifier, has_exact_keys, is_attached_source, parse_fragment,
    parse_non_colorless_color, qualified_from_parts, require_capabilities, require_handler,
};
use super::query::{is_attached_distinct_colors_query, lower_attached_quantity};
use super::grants::{lower_granted_ability_fragment, lower_protection_quality};

pub fn lower_attached_grants(
    add_abilities: &Value,
    add_ability_fragments: &Value,
    schema_version: u16,
    is_fragment_marker_label: crate::IsFragmentMarkerLabelFn<'_>,
    lower_granted_activated: crate::LowerGrantedFragmentFn<'_>,
    lower_granted_triggered: crate::LowerGrantedFragmentFn<'_>,
) -> LoweringResult<(Vec<Keyword>, Vec<ProtectionQuality>, Vec<GrantedAbility>)> {
    let keywords_arr = add_abilities.as_array().ok_or_else(|| {
        LoweringError::native("continuous grant requires typed keywords and ability fragments")
    })?;
    let fragments_arr = add_ability_fragments.as_array().ok_or_else(|| {
        LoweringError::native("continuous grant requires typed keywords and ability fragments")
    })?;

    let protection_marker_count = keywords_arr
        .iter()
        .filter(|entry| entry.as_str() == Some("Protection"))
        .count();

    let mut protection = Vec::new();
    let mut granted_abilities = Vec::new();
    let mut has_protection_fragment = false;
    for fragment in fragments_arr {
        if fragment.get("kind").and_then(Value::as_str) == Some("protection") {
            has_protection_fragment = true;
            if schema_version < 4 || protection_marker_count != 1 {
                return Err(LoweringError::native(
                    "continuous protection marker must match a typed V4 grant",
                ));
            }
            let quality = lower_protection_quality(fragment)?;
            if protection.contains(&quality) {
                return Err(LoweringError::native(
                    "continuous grant repeats a protection quality",
                ));
            }
            protection.push(quality);
        } else {
            if schema_version < 6 {
                return Err(LoweringError::native(
                    "non-protection granted ability fragment requires schema-v6",
                ));
            }
            let ability = lower_granted_ability_fragment(
                fragment,
                lower_granted_activated,
                lower_granted_triggered,
            )?;
            if !granted_abilities.contains(&ability) {
                granted_abilities.push(ability);
            }
        }
    }
    if protection_marker_count > 0 && !has_protection_fragment {
        return Err(LoweringError::native(
            "continuous protection marker must match a typed V4 grant",
        ));
    }

    let mut plain_keywords = Vec::new();
    for entry in keywords_arr {
        let label = exact_str(entry, "add_abilities[]")?;
        if label.eq_ignore_ascii_case("flash") {
            if schema_version < 6 {
                return Err(LoweringError::native("granted Flash requires schema-v6"));
            }
            if !granted_abilities.contains(&GrantedAbility::Flash) {
                granted_abilities.push(GrantedAbility::Flash);
            }
            continue;
        }
        if is_fragment_marker_label(label)
            || granted_abilities.iter().any(|granted| {
                matches!(granted, GrantedAbility::Keyword(kw) if kw.label().eq_ignore_ascii_case(label))
            })
        {
            continue;
        }
        plain_keywords.push(entry.clone());
    }

    let keywords = lower_modifier_keywords(&Value::Array(plain_keywords), schema_version)?;
    Ok((keywords, protection, granted_abilities))
}


pub fn fragment_kinds(fragments: &[Value]) -> Vec<String> {
    let mut kinds: BTreeSet<String> = BTreeSet::new();
    for fragment in fragments {
        if let Some(kind) = fragment.get("kind").and_then(Value::as_str) {
            kinds.insert(kind.to_string());
        }
    }
    kinds.into_iter().collect()
}


/// The compiler expands "every creature type" in the pinned CR 205.3m
/// order, capitalizing each word (including after apostrophes and hyphens).
/// Compare every entry before replacing that expansion with the Layer 4 flag.
fn is_complete_creature_type_addition(operation: &Value) -> bool {
    use np_card_program::vocabulary::CREATURE_SUBTYPES;
    let Some(values) = operation.get("values").and_then(Value::as_array) else {
        return false;
    };
    operation.as_object().is_some_and(|map| map.len() == 3)
        && operation["field"] == "subtypes"
        && operation["op"] == "add_types"
        && values.len() == CREATURE_SUBTYPES.len()
        && values.iter().zip(CREATURE_SUBTYPES).all(|(value, name)| {
            let mut initial = true;
            let printed = name.bytes().map(|byte| {
                let result = if initial { byte.to_ascii_uppercase() } else { byte };
                initial = !byte.is_ascii_alphabetic();
                result
            });
            value.as_str().is_some_and(|text| text.bytes().eq(printed))
        })
}

fn single_subtype(operand: &Value, expected_op: &str) -> LoweringResult<String> {
    let map = has_exact_keys(
        operand,
        &["field", "op", "values"],
        "attached form needs one explicit creature subtype",
    )?;
    if exact_str(&map["field"], "type_op.field")? != "subtypes"
        || exact_str(&map["op"], "type_op.op")? != expected_op
    {
        return Err(LoweringError::native(
            "attached form needs one explicit creature subtype",
        ));
    }
    let values = map["values"].as_array().ok_or_else(|| {
        LoweringError::native("attached form needs one explicit creature subtype")
    })?;
    if values.len() != 1 {
        return Err(LoweringError::native(
            "attached form needs one explicit creature subtype",
        ));
    }
    let raw = exact_str(&values[0], "attached creature subtype")?;
    if raw.is_empty() || raw != raw.trim() {
        return Err(LoweringError::native(
            "unsupported attached creature subtype",
        ));
    }
    Ok(raw.to_lowercase())
}


pub fn is_empty_array(value: &Value) -> bool {
    value.as_array().is_some_and(Vec::is_empty)
}


pub fn require_attachment_defaults(
    modifier: &Map<String, Value>,
    skip: &[&str],
    label: &str,
) -> LoweringResult<()> {
    let check = |key: &str, ok: bool| -> LoweringResult<()> {
        if skip.contains(&key) || ok {
            Ok(())
        } else {
            Err(LoweringError::native(format!("{label} ({key})")))
        }
    };
    check(
        "add_rules_text",
        is_empty_array(&modifier["add_rules_text"]),
    )?;
    check("base_power", modifier["base_power"].is_null())?;
    check("base_toughness", modifier["base_toughness"].is_null())?;
    check(
        "color_operations",
        is_empty_array(&modifier["color_operations"]),
    )?;
    check("quantity", modifier["quantity"].is_null())?;
    check(
        "quantity_power",
        modifier["quantity_power"].as_i64() == Some(0),
    )?;
    check(
        "quantity_toughness",
        modifier["quantity_toughness"].as_i64() == Some(0),
    )?;
    check(
        "remove_abilities",
        is_empty_array(&modifier["remove_abilities"]),
    )?;
    check(
        "remove_all_abilities",
        modifier["remove_all_abilities"].as_bool() == Some(false),
    )?;
    check(
        "type_operations",
        is_empty_array(&modifier["type_operations"]),
    )?;
    Ok(())
}


fn lower_type_operation(operand: &Value) -> LoweringResult<Vec<AttachedFormChange>> {
    type_changes::lower_attached_type_operation(operand)
}


fn lower_color_operation(operand: &Value) -> LoweringResult<Vec<AttachedFormChange>> {
    let color_op = operand
        .as_object()
        .ok_or_else(|| LoweringError::native("attached form color operation must be an object"))?;
    let op = exact_str(color_op.get("op").unwrap_or(&Value::Null), "color_op.op")?;
    if op == "remove_all_colors" {
        if let Some(vals) = color_op.get("values") {
            if !vals.as_array().is_some_and(Vec::is_empty) {
                return Err(LoweringError::native(
                    "remove_all_colors cannot carry values",
                ));
            }
        }
        return Ok(vec![AttachedFormChange::SetColors { colors: Vec::new() }]);
    }
    let color_op = has_exact_keys(operand, &["op", "values"], "attached form color operation")?;
    let values = color_op["values"]
        .as_array()
        .ok_or_else(|| LoweringError::native("attached color_op.values must be an array"))?;
    match op {
        "add_colors" => {
            let mut out = Vec::with_capacity(values.len());
            for val in values {
                let sym = exact_str(val, "color_op value")?;
                out.push(AttachedFormChange::AddColor {
                    color: parse_non_colorless_color(sym, "attached color addition")?,
                });
            }
            Ok(out)
        }
        "set_colors" => {
            let mut colors = Vec::with_capacity(values.len());
            for val in values {
                let sym = exact_str(val, "color_op value")?;
                let color = parse_non_colorless_color(sym, "attached color setting")?;
                if !colors.contains(&color) {
                    colors.push(color);
                }
            }
            Ok(vec![AttachedFormChange::SetColors { colors }])
        }
        _ => Err(LoweringError::native(format!(
            "unsupported attached color operation {op:?}"
        ))),
    }
}


pub fn parse_form_changes_and_grants(
    map: &Map<String, Value>,
    schema_version: u16,
    is_fragment_marker_label: crate::IsFragmentMarkerLabelFn<'_>,
    lower_granted_activated: crate::LowerGrantedFragmentFn<'_>,
    lower_granted_triggered: crate::LowerGrantedFragmentFn<'_>,
) -> LoweringResult<(
    i32,
    i32,
    Vec<Keyword>,
    Vec<ProtectionQuality>,
    Vec<GrantedAbility>,
    Vec<AttachedFormChange>,
)> {
    let type_ops = map["type_operations"]
        .as_array()
        .ok_or_else(|| LoweringError::native("continuous form requires ordered type_operations"))?;
    let colors = map["color_operations"].as_array().ok_or_else(|| {
        LoweringError::native("continuous form requires ordered color_operations")
    })?;
    let remove_all = exact_bool(&map["remove_all_abilities"], "remove_all_abilities")?;
    let remove_abilities = map["remove_abilities"].as_array().ok_or_else(|| {
        LoweringError::native("continuous form remove_abilities must be an array")
    })?;
    let power = exact_i32(&map["power"], "power")?;
    let toughness = exact_i32(&map["toughness"], "toughness")?;

    let mut form_changes = Vec::new();
    for op in type_ops {
        form_changes.extend(lower_type_operation(op)?);
    }
    for op in colors {
        form_changes.extend(lower_color_operation(op)?);
    }
    if remove_all {
        form_changes.push(AttachedFormChange::RemoveAllAbilities);
    }
    if !remove_abilities.is_empty() {
        let mut keywords = Vec::with_capacity(remove_abilities.len());
        for entry in remove_abilities {
            let name = exact_str(entry, "remove_abilities[]")?;
            let kw = keyword_from_name(name).ok_or_else(|| {
                LoweringError::native(format!("unsupported removed keyword {name:?}"))
            })?;
            if !keywords.contains(&kw) {
                keywords.push(kw);
            }
        }
        form_changes.push(AttachedFormChange::RemoveKeywords { keywords });
    }
    match (map["base_power"].is_null(), map["base_toughness"].is_null()) {
        (true, true) => {}
        (false, false) => {
            let base_power = exact_i32(&map["base_power"], "base_power")?;
            let base_toughness = exact_i32(&map["base_toughness"], "base_toughness")?;
            form_changes.push(AttachedFormChange::SetBasePowerToughness {
                base_power,
                base_toughness,
            });
        }
        _ => {
            return Err(LoweringError::native(
                "base P/T override requires both base_power and base_toughness",
            ));
        }
    }
    let (keywords, protection, granted_abilities) = lower_attached_grants(
        &map["add_abilities"],
        &map["add_ability_fragments"],
        schema_version,
        is_fragment_marker_label,
        lower_granted_activated,
        lower_granted_triggered,
    )?;
    Ok((
        power,
        toughness,
        keywords,
        protection,
        granted_abilities,
        form_changes,
    ))
}


#[allow(clippy::too_many_arguments)]
fn lower_attached_form(
    ctx: &LoweringContext<'_>,
    recipients: RecipientBinding,
    modifier: &Value,
    is_attached_source_fn: crate::IsAttachedSourceFn<'_>,
    is_fragment_marker_label: crate::IsFragmentMarkerLabelFn<'_>,
    lower_granted_activated: crate::LowerGrantedFragmentFn<'_>,
    lower_granted_triggered: crate::LowerGrantedFragmentFn<'_>,
) -> LoweringResult<AbilityKind> {
    let is_attached = is_attached_source(ctx, is_attached_source_fn)?;
    let map = has_exact_keys(
        modifier,
        ATTACHMENT_MODIFIER_KEYS,
        "earlier form needs its exact authored attachment modifier envelope",
    )?;
    if !is_attached || !map["quantity"].is_null() {
        return Err(LoweringError::native(
            "earlier form needs its exact authored attachment modifier envelope",
        ));
    }
    require_attachment_defaults(
        map,
        &[
            "base_power",
            "base_toughness",
            "color_operations",
            "remove_abilities",
            "remove_all_abilities",
            "type_operations",
        ],
        "attached form carries additional unsupported modifier operands",
    )?;
    let type_ops = map["type_operations"]
        .as_array()
        .ok_or_else(|| LoweringError::native("attached form requires its ordered operations"))?;
    let colors = map["color_operations"]
        .as_array()
        .ok_or_else(|| LoweringError::native("attached form requires its ordered operations"))?;
    let remove_all = exact_bool(&map["remove_all_abilities"], "remove_all_abilities")?;
    let remove_abilities = map["remove_abilities"]
        .as_array()
        .ok_or_else(|| LoweringError::native("attached form remove_abilities must be an array"))?;

    // One attached subtype form with optional stats, keywords and protection.
    if type_ops.len() == 1
        && !remove_all
        && remove_abilities.is_empty()
        && colors.is_empty()
        && map["base_power"].is_null()
        && map["base_toughness"].is_null()
        && type_ops[0].get("field").and_then(Value::as_str) == Some("subtypes")
    {
        let form = if ctx.schema_version >= 6 && is_complete_creature_type_addition(&type_ops[0]) {
            Some(AttachedFormChange::AllCreatureTypes)
        } else {
            single_subtype(&type_ops[0], "add_types")
                .ok()
                .map(|subtype| AttachedFormChange::AddCreatureSubtype { subtype })
        };
        if let Some(form) = form {
            let (keywords, protection, granted_abilities) = lower_attached_grants(
                &map["add_abilities"],
                &map["add_ability_fragments"],
                ctx.schema_version,
                is_fragment_marker_label,
                lower_granted_activated,
                lower_granted_triggered,
            )?;
            let power = exact_i32(&map["power"], "power")?;
            let toughness = exact_i32(&map["toughness"], "toughness")?;
            let built =
                build_modifier(power, toughness, keywords, &protection, &granted_abilities)?;
            return build_envelope(
                ctx,
                recipients,
                built,
                ContinuousQualifiers {
                    protection,
                    granted_abilities,
                    form: Some(form),
                    ..ContinuousQualifiers::default()
                },
            );
        }
        let is_all_creature_types_op = matches!(
            type_ops[0].get("op").and_then(Value::as_str),
            Some("add_all_creature_types" | "all_creature_types")
        ) || (type_ops[0].get("op").and_then(Value::as_str) == Some("set_types")
            && type_ops[0]
                .get("values")
                .and_then(Value::as_array)
                .is_some_and(|vals| {
                    vals.len() == 1
                        && vals[0]
                            .as_str()
                            .is_some_and(|s| s.eq_ignore_ascii_case("all_creature_types"))
                }));
        let is_small_subtype_add = type_ops[0].get("op").and_then(Value::as_str)
            == Some("add_types")
            && type_ops[0]
                .get("values")
                .and_then(Value::as_array)
                .is_some_and(|vals| vals.len() > 1 && vals.len() <= 16);
        let is_subtype_set_or_remove = matches!(
            type_ops[0].get("op").and_then(Value::as_str),
            Some("set_types" | "remove_types")
        );
        if !is_small_subtype_add && !is_all_creature_types_op && !is_subtype_set_or_remove {
            return Err(LoweringError::native(
                "attached form needs one explicit creature subtype",
            ));
        }
    }

    // Fast path: canonical creature replacement form (`Creature <Subtype>`, optional color, base P/T, remove all).
    let first_op_ok = type_ops.first().is_some_and(|op| {
        op.as_object().is_some_and(|obj| {
            obj.len() == 3
                && obj.get("field").and_then(Value::as_str) == Some("card_types")
                && obj.get("op").and_then(Value::as_str) == Some("set_types")
                && obj
                    .get("values")
                    .and_then(Value::as_array)
                    .is_some_and(|vals| vals.len() == 1 && vals[0].as_str() == Some("Creature"))
        })
    });
    let power = exact_i32(&map["power"], "power")?;
    let toughness = exact_i32(&map["toughness"], "toughness")?;
    if type_ops.len() == 2
        && first_op_ok
        && remove_all
        && remove_abilities.is_empty()
        && is_empty_array(&map["add_abilities"])
        && is_empty_array(&map["add_ability_fragments"])
        && power == 0
        && toughness == 0
        && !map["base_power"].is_null()
        && !map["base_toughness"].is_null()
        && colors.len() <= 1
    {
        if let Ok(subtype) = single_subtype(&type_ops[1], "set_types") {
            let base_power = exact_i32(&map["base_power"], "base_power")?;
            let base_toughness = exact_i32(&map["base_toughness"], "base_toughness")?;
            let color = if colors.is_empty() {
                None
            } else {
                let color_op = has_exact_keys(
                    &colors[0],
                    &["op", "values"],
                    "attached form needs at most one supported color setting",
                )?;
                if exact_str(&color_op["op"], "color_op.op")? != "set_colors" {
                    return Err(LoweringError::native(
                        "attached form needs at most one supported color setting",
                    ));
                }
                let values = color_op["values"].as_array().ok_or_else(|| {
                    LoweringError::native("attached form needs at most one supported color setting")
                })?;
                if values.len() != 1 {
                    return Err(LoweringError::native(
                        "attached form needs at most one supported color setting",
                    ));
                }
                let sym = exact_str(&values[0], "color_op value")?;
                Some(parse_non_colorless_color(sym, "attached form color")?)
            };
            return build_envelope(
                ctx,
                recipients,
                empty_modifier(),
                ContinuousQualifiers {
                    form: Some(AttachedFormChange::CreatureForm {
                        subtype,
                        color,
                        base_power,
                        base_toughness,
                    }),
                    ..ContinuousQualifiers::default()
                },
            );
        }
    }

    // Generalized path: ordered multi-op color/type/subtype/ability/base-PT edits.
    let mut form_changes = Vec::new();
    for op in type_ops {
        form_changes.extend(lower_type_operation(op)?);
    }
    for op in colors {
        form_changes.extend(lower_color_operation(op)?);
    }
    if remove_all {
        form_changes.push(AttachedFormChange::RemoveAllAbilities);
    }
    if !remove_abilities.is_empty() {
        let mut keywords = Vec::with_capacity(remove_abilities.len());
        for entry in remove_abilities {
            let name = exact_str(entry, "remove_abilities[]")?;
            let kw = keyword_from_name(name).ok_or_else(|| {
                LoweringError::native(format!("unsupported removed keyword {name:?}"))
            })?;
            if !keywords.contains(&kw) {
                keywords.push(kw);
            }
        }
        form_changes.push(AttachedFormChange::RemoveKeywords { keywords });
    }
    match (map["base_power"].is_null(), map["base_toughness"].is_null()) {
        (true, true) => {}
        (false, false) => {
            let base_power = exact_i32(&map["base_power"], "base_power")?;
            let base_toughness = exact_i32(&map["base_toughness"], "base_toughness")?;
            form_changes.push(AttachedFormChange::SetBasePowerToughness {
                base_power,
                base_toughness,
            });
        }
        _ => {
            return Err(LoweringError::native(
                "attached base P/T override requires both base_power and base_toughness",
            ));
        }
    }
    if form_changes.is_empty() {
        return Err(LoweringError::native(
            "unsupported attached creature replacement form",
        ));
    }
    let (keywords, protection, granted_abilities) = lower_attached_grants(
        &map["add_abilities"],
        &map["add_ability_fragments"],
        ctx.schema_version,
        is_fragment_marker_label,
        lower_granted_activated,
        lower_granted_triggered,
    )?;
    let built = Modifier {
        granted_abilities: Vec::new(),
        power,
        toughness,
        keywords,
        remove_keywords: Vec::new(),
        protection: Vec::new(),
    };
    build_envelope(
        ctx,
        recipients,
        built,
        ContinuousQualifiers {
            protection,
            granted_abilities,
            form_changes,
            ..ContinuousQualifiers::default()
        },
    )
}


fn is_recipient_attachment_count(raw: &Value) -> bool {
    raw == &serde_json::json!({
        "schema_version":2, "scope":"attached_to_recipient", "reduction":"object_count",
        "counter_name":null, "exclude_attached_object":false, "exclude_source":false,
        "mana_colors":[], "multiplier":1, "offset":0,
        "query":{
            "colorless":null,"colors_all":[],"colors_any":[],"controller":null,
            "exclude_ref":null,"excluded_subtypes":[],"excluded_types":[],
            "include_phased_out":false,"keywords_all":[],"known_to_actor":null,
            "owner":null,"state_predicate":null,"subtypes_all":[],
            "subtypes_any":["aura","equipment"],"supertypes_all":[],"tapped":null,
            "token":null,"types_all":[],"types_any":["artifact","enchantment"],
            "zones":["battlefield"]
        }
    })
}

fn recipient_attachment_count_kind(raw: &Value) -> Option<RecipientQuantityKind> {
    if is_recipient_attachment_count(raw) {
        return Some(RecipientQuantityKind::AttachedAurasAndEquipment);
    }
    let mut expected = serde_json::json!({
        "schema_version":2, "scope":"attached_to_recipient", "reduction":"object_count",
        "counter_name":null, "exclude_attached_object":false, "exclude_source":false,
        "mana_colors":[], "multiplier":1, "offset":0,
        "query":{
            "colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
            "excluded_types":[],"include_phased_out":false,"keywords_all":[],
            "known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],
            "tapped":null,"token":null,"types_all":[],"types_any":[],"zones":["battlefield"]
        }
    });
    for (kind, card_type, subtype) in [
        (RecipientQuantityKind::AttachedAuras, "enchantment", "aura"),
        (RecipientQuantityKind::AttachedEquipment, "artifact", "equipment"),
    ] {
        expected["query"]["types_all"] = serde_json::json!([card_type]);
        expected["query"]["subtypes_all"] = serde_json::json!([subtype]);
        if *raw == expected {
            return Some(kind);
        }
    }
    None
}

fn lower_quantified_attached(
    ctx: &LoweringContext<'_>,
    recipients: RecipientBinding,
    modifier: &Map<String, Value>,
    is_fragment_marker_label: crate::IsFragmentMarkerLabelFn<'_>,
    lower_granted_activated: crate::LowerGrantedFragmentFn<'_>,
    lower_granted_triggered: crate::LowerGrantedFragmentFn<'_>,
) -> LoweringResult<AbilityKind> {
    let raw_qty = &modifier["quantity"];
    if ctx.schema_version < 6
        && let Some(counter_name) = raw_qty.get("counter_name").filter(|v| !v.is_null())
    {
        return Err(LoweringError::native(format!(
            "attached source-counter quantity {counter_name} requires V6 counter-scaled wire lowering"
        )));
    }
    if ctx.schema_version >= 6 {
        require_attachment_defaults(
            modifier,
            &[
                "quantity",
                "quantity_power",
                "quantity_toughness",
                "type_operations",
            ],
            "quantified attachment carries unrepresented modifier behavior",
        )?;
    } else {
        require_attachment_defaults(
            modifier,
            &["quantity", "quantity_power", "quantity_toughness"],
            "quantified attachment carries unrepresented modifier behavior",
        )?;
    }
    let power = exact_i32(&modifier["power"], "power")?;
    let toughness = exact_i32(&modifier["toughness"], "toughness")?;
    let type_ops = modifier["type_operations"]
        .as_array()
        .ok_or_else(|| LoweringError::native("quantified attachment type_operations must be an array"))?;
    if ctx.schema_version < 6
        && (power != 0
            || toughness != 0
            || !is_empty_array(&modifier["add_ability_fragments"])
            || !type_ops.is_empty()
            || (ctx.schema_version < 4 && !is_empty_array(&modifier["add_abilities"])))
    {
        return Err(LoweringError::native(
            "quantified attachment carries unrepresented modifier behavior",
        ));
    }
    let power_per = exact_i32(&modifier["quantity_power"], "quantity_power")?;
    let toughness_per = exact_i32(&modifier["quantity_toughness"], "quantity_toughness")?;
    if power_per == 0 && toughness_per == 0 {
        return Err(LoweringError::native(
            "quantified attachment carries unrepresented modifier behavior",
        ));
    }
    let (keywords, protection, granted_abilities) = if ctx.schema_version >= 6 {
        lower_attached_grants(
            &modifier["add_abilities"],
            &modifier["add_ability_fragments"],
            ctx.schema_version,
            is_fragment_marker_label,
            lower_granted_activated,
            lower_granted_triggered,
        )?
    } else {
        (
            lower_modifier_keywords(&modifier["add_abilities"], ctx.schema_version)?,
            Vec::new(),
            Vec::new(),
        )
    };
    let mut form_changes = Vec::new();
    for op in type_ops {
        form_changes.extend(lower_type_operation(op)?);
    }
    let attachment_count = match &recipients {
        RecipientBinding::AttachedObject { .. } => recipient_attachment_count_kind(raw_qty),
        _ => None,
    };
    if ctx.schema_version >= 6 && (attachment_count.is_some() || is_attached_distinct_colors_query(raw_qty)?) {
        let admitted_grant = attachment_count == Some(RecipientQuantityKind::AttachedAurasAndEquipment)
            && matches!(granted_abilities.as_slice(), [GrantedAbility::WardGeneric { mana_cost: 2 }]);
        if power != 0
            || toughness != 0
            || !protection.is_empty()
            || (!granted_abilities.is_empty() && !admitted_grant)
            || !form_changes.is_empty()
        {
            return Err(LoweringError::native(
                "quantified attachment carries unrepresented modifier behavior",
            ));
        }
        return build_envelope(
            ctx,
            recipients,
            Modifier {
                granted_abilities: Vec::new(),
                power: 0,
                toughness: 0,
                keywords,
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
            ContinuousQualifiers {
                recipient_quantity: Some(RecipientQuantityModifier {
                    kind: attachment_count.unwrap_or(RecipientQuantityKind::Colors),
                    maximum: None,
                    power_per,
                    toughness_per,
                }),
                granted_abilities,
                ..ContinuousQualifiers::default()
            },
        );
    }
    let (quantity, exclude_recipient_from_quantity) =
        lower_attached_quantity(raw_qty, ctx.schema_version)?;
    if quantity.predicate.power.is_some() {
        return Err(LoweringError::native(
            "attached stat modifier would recurse through completed P/T",
        ));
    }
    let scaled = QuantityModifier {
        quantity,
        power_per,
        toughness_per,
    };
    build_envelope(
        ctx,
        recipients,
        Modifier {
            granted_abilities: Vec::new(),
            power,
            toughness,
            keywords,
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        },
        ContinuousQualifiers {
            quantity: Some(scaled),
            exclude_recipient_from_quantity,
            protection,
            granted_abilities,
            form_changes,
            ..ContinuousQualifiers::default()
        },
    )
}


/// CR 502.2. Keep the attached characteristic modifier and the controller-step
/// prohibition together. An absolute restraint also needs permission checks
/// outside the untap step and cannot use this representation.
pub fn lower_attached_untap_pair(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    is_attached_source_fn: crate::IsAttachedSourceFn<'_>,
    lower_continuous: crate::LowerContinuousFn<'_>,
) -> LoweringResult<(AbilityKind, AbilityKind)> {
    use np_card_program::artifacts::{UntapStepRule, UntapStepRuleKind};
    use serde_json::json;

    let invalid = || LoweringError::native("unsupported attached untap restraint pair");
    super::common::require_static_shell(ability, EVENT_EVALUATE)?;
    let [primary, restraint] = ability.handlers.as_slice() else {
        return Err(invalid());
    };
    if ctx.schema_version < 6
        || !ability.modes.is_empty()
        || ability.template_id() != Some("attached-static-untap-restraint-v1")
        || !is_attached_source(ctx, is_attached_source_fn)?
    {
        return Err(invalid());
    }
    require_capabilities(
        ability,
        &[
            "untap.permission.attached_static_restraint",
            "untap.step.static_participation",
        ],
    )?;
    let modifier = has_exact_keys(
        &primary["modifier"],
        ATTACHMENT_MODIFIER_KEYS,
        "unsupported attached restraint modifier",
    )?;
    if !is_empty_array(&modifier["add_abilities"])
        || !is_empty_array(&modifier["add_ability_fragments"])
    {
        return Err(invalid());
    }
    let filter = match primary["handler_id"].as_str() {
        Some(HANDLER_ATTACHED) => {
            require_attachment_defaults(modifier, &[], "expected fixed attached stats")?;
            if primary["condition"] != json!({
                "relation": "source_attached_object", "types_all": ["creature"]
            }) {
                return Err(invalid());
            }
            Some(bare_creature_predicate())
        }
        Some(super::HANDLER_FIXED_SETTING_V1) => {
            require_attachment_defaults(
                modifier,
                &["remove_all_abilities"],
                "expected attached ability removal",
            )?;
            if modifier["remove_all_abilities"] != true
                || modifier["power"] != 0
                || modifier["toughness"] != 0
                || primary["target"]["kind"] != "attached"
            {
                return Err(invalid());
            }
            let predicate = lower_object_predicate_ext(
                &primary["target"]["predicate"],
                Some(&[Zone::Battlefield]),
                Some(ControllerRelation::Any),
                Some(false),
                ctx.schema_version,
                true,
                false,
                false,
            )?;
            if predicate != (ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            }) {
                return Err(invalid());
            }
            None
        }
        _ => return Err(invalid()),
    };
    let types = if filter.is_some() { vec!["creature"] } else { vec![] };
    if restraint != &json!({
        "event": EVENT_EVALUATE,
        "handler_id": "ability.static.attached-untap-restraint.v1",
        "schema_version": 1,
        "fragment": {
            "kind": "attached_untap_restraint",
            "value": { "schema_version": 1, "mode": "controller_step", "types_all": types }
        }
    }) {
        return Err(invalid());
    }
    let mut single = ability.clone();
    single.handlers = vec![primary.clone()];
    let modifier = lower_continuous(ctx, &single)?.ok_or_else(invalid)?;
    let rule = UntapStepRule::new(UntapStepRuleKind::ProhibitAttached {
        filter,
        source_must_be_untapped: false,
    });
    Ok((modifier, AbilityKind::UntapStepRule { rule }))
}

pub fn lower_type_replacement_grant(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    is_attached_source_fn: crate::IsAttachedSourceFn<'_>,
) -> LoweringResult<AbilityKind> {
    use np_card_program::artifacts::CardType;
    use serde_json::json;
    let bad = || LoweringError::native("unsupported type-replacement grant");
    let map = require_handler(handler, "continuous.characteristics.type-replacement-grant.v2",
        2, EVENT_EVALUATE, &["event", "handler_id", "schema_version", "target", "modifier"])?;
    require_capabilities(ability, &[super::CAP_COMPOSITE_GRANT, super::CAP_FIXED_QUERY_GRANT,
        "continuous.characteristics.fixed_public_setting", "continuous.characteristics.fixed_type_replacement"])?;
    let target = has_exact_keys(&map["target"], &["controller", "exclude_source", "kind", "predicate"],
        "unsupported type replacement target")?;
    if !is_attached_source(ctx, is_attached_source_fn)? || !target["controller"].is_null()
        || target["exclude_source"].as_bool() != Some(false)
        || target["kind"].as_str() != Some("attached") {
        return Err(bad());
    }
    let predicate = lower_object_predicate_ext(&target["predicate"], Some(&[Zone::Battlefield]),
        None, Some(false), ctx.schema_version, false, false, false)?;
    if predicate != (ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() }) {
        return Err(bad());
    }
    let m = has_exact_keys(&map["modifier"], ATTACHMENT_MODIFIER_KEYS, "type replacement modifier")?;
    require_attachment_defaults(m, &["type_operations", "color_operations", "remove_all_abilities"],
        "unsupported type replacement operand")?;
    if !is_empty_array(&m["add_abilities"]) || m["power"].as_i64() != Some(0)
        || m["toughness"].as_i64() != Some(0) {
        return Err(bad());
    }
    let (form_changes, granted_abilities) = if m["type_operations"] ==
        json!([{"field":"card_types","op":"set_types","values":["Enchantment"]}])
    {
        if !is_empty_array(&m["add_ability_fragments"]) || !is_empty_array(&m["color_operations"])
            || m["remove_all_abilities"].as_bool() != Some(false) { return Err(bad()); }
        (vec![AttachedFormChange::SetCardTypes { card_types: vec![CardType::Enchantment] }], vec![])
    } else {
        require_capabilities(ability, &["mana.activated.fixed_output", "mana.activated.restricted_fixed_output"])?;
        if m["remove_all_abilities"].as_bool() != Some(true) { return Err(bad()); }
        let suffix = ability.ability_id.strip_prefix("static:").ok_or_else(bad)?;
        let key = format!("ability:granted:{suffix}:quote:1");
        let semantic = format!("{}:{key}", ctx.record.oracle_id);
        let mut value = json!({
            "ability_id":key, "semantic_key":semantic, "mana":{}, "tap_source":true,
            "mana_ability":true, "sorcery_speed":false, "schema_version":1, "cost_text":"{T}",
            "effect_text":"Add {C}.", "fixed_mana_outputs":[{"C":1}]
        });
        let (forms, grant) = if m["type_operations"] ==
            json!([{"field":"card_types","op":"set_types","values":["Land"]}])
            && m["color_operations"] == json!([{"op":"remove_all_colors"}])
        {
            (vec![
                AttachedFormChange::SetCardTypes { card_types: vec![CardType::Land] },
                AttachedFormChange::SetColors { colors: vec![] },
                AttachedFormChange::RemoveAllAbilities,
            ], GrantedAbility::ColorlessLandManaTap)
        } else if m["type_operations"] == json!([
            {"field":"card_types","op":"set_types","values":["Artifact"]},
            {"field":"subtypes","op":"set_types","values":["Treasure"]}
        ]) && is_empty_array(&m["color_operations"]) {
            value["schema_version"] = json!(2);
            value["cost_text"] = json!("{T}, Sacrifice this artifact");
            value["effect_text"] = json!("Add one mana of any color.");
            value["fixed_mana_outputs"] = json!([{"W":1},{"U":1},{"B":1},{"R":1},{"G":1}]);
            value["sacrifice_source"] = json!(true);
            value["untap_source"] = json!(false);
            value["choices"] = json!([]);
            value["life_payment"] = json!(0);
            value["mana_spend_restriction"] = Value::Null;
            (vec![AttachedFormChange::SetTreasureArtifact, AttachedFormChange::RemoveAllAbilities],
                GrantedAbility::TreasureManaTap)
        } else {
            return Err(bad());
        };
        if m["add_ability_fragments"] != json!([{"kind":"granted_activated", "value":value}]) {
            return Err(bad());
        }
        (forms, vec![grant])
    };
    build_envelope(ctx, RecipientBinding::AttachedObject { predicate }, empty_modifier(),
        ContinuousQualifiers { form_changes, granted_abilities, ..Default::default() })
}

/// Two earlier-layer settings with an extra descriptor operand. Do not
/// treat their base stats as a later additive adjustment.
fn lower_attached_setting(
    ctx: &LoweringContext<'_>, ability: &AbilityIR, recipients: RecipientBinding, raw: &Value,
) -> LoweringResult<AbilityKind> {
    use serde_json::json;
    let invalid = || LoweringError::native("unsupported attached name or variable base stats");
    if ctx.schema_version < 6 || !ability.modes.is_empty()
        || ability.template_id() != Some("continuous-attached-fixed-characteristics-v1")
        || !matches!(&recipients, RecipientBinding::AttachedObject { predicate }
            if predicate == &bare_creature_predicate())
    {
        return Err(invalid());
    }
    let mut body = raw.clone();
    let map = body.as_object_mut().ok_or_else(invalid)?;
    let name = map.remove("set_name");
    let life = map.remove("base_stats_from_quantity");
    let map = has_exact_keys(&body, ATTACHMENT_MODIFIER_KEYS, "unsupported attached setting fields")?;
    if map["power"] != 0 || map["toughness"] != 0
        || !is_empty_array(&map["add_abilities"]) || !is_empty_array(&map["add_ability_fragments"])
    {
        return Err(invalid());
    }
    let mut forms = Vec::new();
    match (name, life) {
        (None, Some(Value::Bool(true))) => {
            require_capabilities(ability, &["quantity_expression.current_player_value"])?;
            require_attachment_defaults(map, &["quantity"], "unexpected variable base stat operand")?;
            if map["quantity"] != json!({
                "schema_version":11, "scope":"defining_life_total", "counter_name":null,
                "exclude_attached_object":false, "exclude_source":false, "query":null
            }) {
                return Err(invalid());
            }
            forms.push(AttachedFormChange::SetBaseToControllerLife);
        }
        (Some(Value::String(name)), None) => {
            require_capabilities(ability, &["continuous.attached.fixed_name_setting"])?;
            require_attachment_defaults(map, &["base_power", "base_toughness", "color_operations",
                "type_operations", "remove_all_abilities"], "unexpected named form operand")?;
            let [types, subtypes] = map["type_operations"].as_array().ok_or_else(invalid)?.as_slice()
                else { return Err(invalid()) };
            let [colors] = map["color_operations"].as_array().ok_or_else(invalid)?.as_slice()
                else { return Err(invalid()) };
            if types != &json!({"op":"set_types","field":"card_types","values":["Creature"]})
                || map["remove_all_abilities"] != true || colors["op"] != "set_colors"
                || colors["values"].as_array().is_none_or(|values| values.len() != 2 || values[0] == values[1])
            {
                return Err(invalid());
            }
            forms.push(AttachedFormChange::SetName { name });
            forms.push(AttachedFormChange::CreatureForm {
                subtype: single_subtype(subtypes, "set_types")?, color: None,
                base_power: exact_i32(&map["base_power"], "base_power")?,
                base_toughness: exact_i32(&map["base_toughness"], "base_toughness")?,
            });
            forms.extend(lower_color_operation(colors)?);
        }
        _ => return Err(invalid()),
    }
    build_envelope(ctx, recipients, empty_modifier(), ContinuousQualifiers {
        form_changes: forms, ..Default::default()
    })
}

pub fn lower_relationship_grant(
    ctx: &LoweringContext<'_>, ability: &AbilityIR, handler: &Value, id: &str,
) -> LoweringResult<AbilityKind> {
    use serde_json::json;
    let invalid = || LoweringError::native("unsupported relationship grant");
    let (types, subtypes) = super::common::source_face_types(ctx)?;
    if ctx.schema_version < 6 || !ability.modes.is_empty() || ability.handlers.len() != 1 {
        return Err(invalid());
    }
    if id == "continuous.attached.combat-counterpart-first-strike.v1" {
        require_capabilities(ability, &[CAP_ATTACHED_FIXED, "combat.damage.participation.strike_steps",
            "combat.declaration.typed_components", "continuous.attached.combat_counterpart_first_strike"])?;
        let map = require_handler(handler, id, 1, EVENT_EVALUATE,
            &["handler_id","event","schema_version","counterpart"])?;
        if !types.iter().any(|t| t == "artifact") || !subtypes.iter().any(|s| s == "equipment")
            || ability.template_id() != Some("continuous-equipped-combat-counterpart-first-strike-v1")
        {
            return Err(invalid());
        }
        let predicate = lower_object_predicate_ext(&map["counterpart"], Some(&[Zone::Battlefield]),
            Some(ControllerRelation::Any), Some(false), 6, false, false, false)?;
        let mut expected = bare_creature_predicate();
        expected.subtypes_any = vec!["goblin".into(), "orc".into()];
        if predicate != expected { return Err(invalid()); }
        return build_envelope(ctx, RecipientBinding::EquippedCombatCounterpart {
            predicate: bare_creature_predicate(), subtypes: predicate.subtypes_any,
        }, build_modifier(0, 0, vec![Keyword::FirstStrike], &[], &[])?, Default::default());
    }
    if !types.iter().any(|t| t == "enchantment") || !subtypes.iter().any(|s| s == "aura")
        || ability.template_id() != Some("static-enchanted-player-scope-v1")
    {
        return Err(invalid());
    }
    let mut predicate = bare_creature_predicate();
    if id == "ability.static.enchanted-player-attack.v1" {
        require_capabilities(ability, &["combat.declaration.typed_components", "combat.requirement.enchanted_player"])?;
        let map = require_handler(handler, id, 1, EVENT_EVALUATE, &["handler_id","event","schema_version","fragment"])?;
        if map["fragment"] != json!({"kind":"enchanted_player_attack_requirement","value":{"schema_version":1}}) {
            return Err(invalid());
        }
        return build_envelope(ctx, RecipientBinding::EnchantedPlayerCreatures { predicate },
            empty_modifier(), ContinuousQualifiers {
                declaration_rules: vec![DeclarationRestriction::AttackEachCombatIfAble],
                ..Default::default()
            });
    }
    require_capabilities(ability, &["continuous.characteristics.enchanted_player_query",
        "continuous.characteristics.fixed_public_setting"])?;
    let map = require_handler(handler, "continuous.characteristics.enchanted-player.v1", 1, EVENT_EVALUATE,
        &["handler_id","event","schema_version","modifier","target"])?;
    let modifier = has_exact_keys(&map["modifier"], ATTACHMENT_MODIFIER_KEYS, "enchanted player modifier")?;
    if !is_empty_array(&modifier["add_abilities"]) || !is_empty_array(&modifier["add_ability_fragments"]) {
        return Err(invalid());
    }
    if map["target"] == json!({"nonlegendary":false}) {
        require_attachment_defaults(modifier, &[], "unexpected enchanted player adjustment")?;
        let power = exact_i32(&modifier["power"],"power")?;
        let toughness = exact_i32(&modifier["toughness"],"toughness")?;
        return build_envelope(ctx, RecipientBinding::EnchantedPlayerCreatures { predicate },
            build_modifier(power, toughness, vec![], &[], &[])?, Default::default());
    }
    require_attachment_defaults(modifier, &["base_power","base_toughness","type_operations"],
        "unexpected enchanted player form")?;
    let [removal] = modifier["type_operations"].as_array().ok_or_else(invalid)?.as_slice()
        else { return Err(invalid()) };
    if map["target"] != json!({"nonlegendary":true}) || modifier["power"] != 0 || modifier["toughness"] != 0
        || removal["op"] != "remove_types"
    {
        return Err(invalid());
    }
    let removal = has_exact_keys(removal, &["field","op","values"], "remove creature types")?;
    let names = removal["values"].as_array().ok_or_else(invalid)?;
    if removal["field"] != "subtypes"
        || !np_card_program::vocabulary::complete_creature_subtype_sequence(
            names.iter().map(|name| name.as_str().unwrap_or_default()))
    { return Err(invalid()); }
    predicate.legendary = Some(false);
    build_envelope(ctx, RecipientBinding::EnchantedPlayerCreatures { predicate },
        empty_modifier(), ContinuousQualifiers {
            form_changes: vec![
                AttachedFormChange::RemoveAllCreatureSubtypes,
                AttachedFormChange::SetBasePowerToughness {
                    base_power: exact_i32(&modifier["base_power"], "base_power")?,
                    base_toughness: exact_i32(&modifier["base_toughness"], "base_toughness")?,
                },
            ],
            ..Default::default()
        })
}

#[allow(clippy::too_many_arguments)]
pub fn lower_attached_like(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Map<String, Value>,
    expected_relation: &str,
    required_caps: &[&str],
    is_soulbond: bool,
    allow_quantity: bool,
    allow_form: bool,
    allow_protection: bool,
    is_attached_source_fn: crate::IsAttachedSourceFn<'_>,
    extract_declaration_restriction_fragments: crate::ExtractDeclarationFragmentsFn<'_>,
    is_fragment_marker_label: crate::IsFragmentMarkerLabelFn<'_>,
    lower_granted_activated: crate::LowerGrantedFragmentFn<'_>,
    lower_granted_triggered: crate::LowerGrantedFragmentFn<'_>,
) -> LoweringResult<AbilityKind> {
    require_capabilities(ability, required_caps)?;
    let condition = handler["condition"].as_object().ok_or_else(|| {
        LoweringError::native("unsupported recipient relation for attachment/paired grant")
    })?;
    let recipients = if is_soulbond {
        let relation_ok = condition.len() == 2
            && condition.get("relation").and_then(Value::as_str) == Some(expected_relation)
            && condition
                .get("types_all")
                .and_then(Value::as_array)
                .is_some_and(|types| types.len() == 1 && types[0].as_str() == Some("creature"));
        if !relation_ok {
            return Err(LoweringError::native(format!(
                "unsupported recipient relation {expected_relation:?}"
            )));
        }
        RecipientBinding::SoulbondPair {
            predicate: bare_creature_predicate(),
        }
    } else if expected_relation == "source_attached_object" && ctx.schema_version >= 6 {
        np_lower_attachments::attachments::source_source_attachment::parse_source_attached_object_condition(&handler["condition"])?
    } else {
        let relation_ok = condition.len() == 2
            && condition.get("relation").and_then(Value::as_str) == Some(expected_relation)
            && condition
                .get("types_all")
                .and_then(Value::as_array)
                .is_some_and(|types| types.len() == 1 && types[0].as_str() == Some("creature"));
        if !relation_ok {
            return Err(LoweringError::native(format!(
                "unsupported recipient relation {expected_relation:?}"
            )));
        }
        RecipientBinding::AttachedObject {
            predicate: bare_creature_predicate(),
        }
    };

    let modifier_val = &handler["modifier"];
    if allow_form && !is_soulbond
        && (modifier_val.get("set_name").is_some() || modifier_val.get("base_stats_from_quantity").is_some())
    {
        return lower_attached_setting(ctx, ability, recipients, modifier_val);
    }
    let modifier = has_exact_keys(
        modifier_val,
        ATTACHMENT_MODIFIER_KEYS,
        "unsupported additional modifier fields for attached/paired grant",
    )?;

    if allow_quantity && ctx.schema_version >= 3 && !modifier["quantity"].is_null() {
        return lower_quantified_attached(
            ctx,
            recipients,
            modifier,
            is_fragment_marker_label,
            lower_granted_activated,
            lower_granted_triggered,
        );
    }
    if allow_form
        && ctx.schema_version >= 6
        && (!is_empty_array(&modifier["type_operations"])
            || !is_empty_array(&modifier["color_operations"])
            || !is_empty_array(&modifier["remove_abilities"])
            || !modifier["base_power"].is_null()
            || !modifier["base_toughness"].is_null()
            || modifier["remove_all_abilities"].as_bool() == Some(true))
    {
        return lower_attached_form(
            ctx,
            recipients,
            modifier_val,
            is_attached_source_fn,
            is_fragment_marker_label,
            lower_granted_activated,
            lower_granted_triggered,
        );
    }
    require_attachment_defaults(
        modifier,
        &[],
        "unsupported additional modifier fields for attached/paired grant",
    )?;

    let (keywords, protection, granted_abilities, declaration_rules) = if allow_protection {
        let (decl_rules, remaining_frags) = extract_declaration_restriction_fragments(
            &modifier["add_ability_fragments"],
            ctx.schema_version,
        )?;
        let (kws, prot, granted) = lower_attached_grants(
            &modifier["add_abilities"],
            &remaining_frags,
            ctx.schema_version,
            is_fragment_marker_label,
            lower_granted_activated,
            lower_granted_triggered,
        )?;
        if prot.iter().any(|quality| matches!(quality,
            ProtectionQuality::AttachedSourceFixedColor(_) | ProtectionQuality::AttachedSourceEnchantment
        )) {
            require_capabilities(ability, &["protection.attachment.source_aura_exception"])?;
            if prot.contains(&ProtectionQuality::AttachedSourceEnchantment) {
                require_capabilities(ability, &["protection.attachment.source_aura_fixed_type"])?;
            }
            if ctx.schema_version < 6 || !is_attached_source(ctx, is_attached_source_fn)?
                || !matches!(&recipients, RecipientBinding::AttachedObject { predicate }
                    if *predicate == bare_creature_predicate())
            {
                return Err(LoweringError::native("protection exception requires an attached creature"));
            }
        }
        (kws, prot, granted, decl_rules)
    } else {
        if !is_empty_array(&modifier["add_ability_fragments"]) {
            return Err(LoweringError::native(
                "unsupported granted ability fragments for paired grant",
            ));
        }
        (
            lower_modifier_keywords(&modifier["add_abilities"], ctx.schema_version)?,
            Vec::new(),
            Vec::new(),
            Vec::new(),
        )
    };
    let power = exact_i32(&modifier["power"], "power")?;
    let toughness = exact_i32(&modifier["toughness"], "toughness")?;
    let built = if !declaration_rules.is_empty()
        && power == 0
        && toughness == 0
        && keywords.is_empty()
        && protection.is_empty()
        && granted_abilities.is_empty()
    {
        empty_modifier()
    } else {
        build_modifier(power, toughness, keywords, &protection, &granted_abilities)?
    };
    build_envelope(
        ctx,
        recipients,
        built,
        ContinuousQualifiers {
            protection,
            granted_abilities,
            declaration_rules,
            ..ContinuousQualifiers::default()
        },
    )
}


#[allow(clippy::too_many_arguments)]
pub fn lower_qualified_attached(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    is_attached_source_fn: crate::IsAttachedSourceFn<'_>,
    is_fragment_marker_label: crate::IsFragmentMarkerLabelFn<'_>,
    lower_granted_activated: crate::LowerGrantedFragmentFn<'_>,
    lower_granted_triggered: crate::LowerGrantedFragmentFn<'_>,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "qualified attachment characteristics require schema-v6",
        ));
    }
    let map = require_handler(
        handler,
        HANDLER_QUALIFIED_ATTACHED,
        1,
        EVENT_EVALUATE,
        &[
            "handler_id",
            "schema_version",
            "event",
            "receiver_query",
            "modifier",
        ],
    )?;
    if !is_attached_source(ctx, is_attached_source_fn)? {
        return Err(LoweringError::native(
            "qualified attachment characteristics require an attachment source",
        ));
    }
    require_capabilities(ability, &[CAP_QUALIFIED_ATTACHED])?;
    let predicate = lower_object_predicate_ext(
        &map["receiver_query"],
        Some(&[Zone::Battlefield]),
        Some(ControllerRelation::Any),
        Some(false),
        ctx.schema_version,
        true,
        false,
        false,
    )?;
    let recipients = RecipientBinding::AttachedObject { predicate };
    let mod_map = has_exact_keys(
        &map["modifier"],
        ATTACHMENT_MODIFIER_KEYS,
        "unsupported qualified attachment modifier",
    )?;
    if !mod_map["quantity"].is_null() {
        return lower_quantified_attached(
            ctx,
            recipients,
            mod_map,
            is_fragment_marker_label,
            lower_granted_activated,
            lower_granted_triggered,
        );
    }
    let (power, toughness, keywords, protection, granted_abilities, form_changes) =
        parse_form_changes_and_grants(
            mod_map,
            ctx.schema_version,
            is_fragment_marker_label,
            lower_granted_activated,
            lower_granted_triggered,
        )?;
    let modifier = Modifier {
        granted_abilities: Vec::new(),
        power,
        toughness,
        keywords,
        remove_keywords: Vec::new(),
        protection: Vec::new(),
    };
    build_envelope(
        ctx,
        recipients,
        modifier,
        ContinuousQualifiers {
            protection,
            granted_abilities,
            form_changes,
            ..ContinuousQualifiers::default()
        },
    )
}


pub fn into_qualified_modifier(
    kind: AbilityKind,
    label: &str,
) -> LoweringResult<QualifiedContinuousModifier> {
    match kind {
        AbilityKind::QualifiedContinuous { modifier } => Ok(modifier),
        AbilityKind::Continuous { modifier } => {
            Ok(qualified_from_parts(modifier, ContinuousQualifiers::default()))
        }
        _ => Err(LoweringError::native(label)),
    }
}


#[allow(clippy::too_many_arguments)]
pub fn lower_paired_attached_conditional(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    is_attached_source_fn: crate::IsAttachedSourceFn<'_>,
    lower_conditional: crate::LowerConditionalFn<'_>,
    extract_declaration_restriction_fragments: crate::ExtractDeclarationFragmentsFn<'_>,
    is_fragment_marker_label: crate::IsFragmentMarkerLabelFn<'_>,
    lower_granted_activated: crate::LowerGrantedFragmentFn<'_>,
    lower_granted_triggered: crate::LowerGrantedFragmentFn<'_>,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 || !is_attached_source(ctx, is_attached_source_fn)? || ability.handlers.len() != 2 {
        return Err(LoweringError::native(
            "paired attached conditional grant requires two verified handlers on an attachment source",
        ));
    }
    let base_handler = require_handler(
        &ability.handlers[0],
        HANDLER_ATTACHED,
        1,
        EVENT_EVALUATE,
        &[
            "handler_id",
            "schema_version",
            "event",
            "condition",
            "modifier",
        ],
    )?;
    let _ = require_handler(
        &ability.handlers[1],
        HANDLER_CONDITIONAL,
        1,
        EVENT_EVALUATE,
        &[
            "handler_id",
            "schema_version",
            "event",
            "source_condition",
            "target",
            "modifier",
        ],
    )?;
    let base_kind = lower_attached_like(
        ctx,
        ability,
        base_handler,
        "source_attached_object",
        &[CAP_ATTACHED_FIXED],
        false,
        true,
        true,
        true,
        is_attached_source_fn,
        extract_declaration_restriction_fragments,
        is_fragment_marker_label,
        lower_granted_activated,
        lower_granted_triggered,
    )?;
    let cond_kind = lower_conditional(ctx, ability, &ability.handlers[1])?;
    let mut base_mod = into_qualified_modifier(
        base_kind,
        "paired attached conditional base handler must produce a continuous modifier",
    )?;
    // `QualifiedContinuousModifier::validate` requires at least one qualifier.
    // The base attachment handler already binds `AttachedObject { bare_creature_predicate() }`,
    // so adding the identical `ObjectMatches` recipient condition is tautological and lossless.
    if !base_mod.has_qualifier()
        && matches!(
            &base_mod.base.recipients,
            RecipientBinding::AttachedObject { predicate }
                if predicate == &bare_creature_predicate()
        )
    {
        base_mod.condition = Some(PublicCondition::ObjectMatches {
            subject: ConditionSubject::Recipient,
            predicate: bare_creature_predicate(),
        });
    }
    base_mod
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    let cond_mod = into_qualified_modifier(
        cond_kind,
        "paired attached conditional second handler must produce a continuous modifier",
    )?;
    if !matches!(
        cond_mod.base.recipients,
        RecipientBinding::AttachedObject { .. }
    ) {
        return Err(LoweringError::native(
            "paired attached conditional second handler must address the attached object",
        ));
    }
    cond_mod
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::QualifiedContinuousGroup {
        modifiers: vec![base_mod, cond_mod],
    })
}


#[allow(clippy::too_many_arguments)]
pub fn lower_paired_attached_declaration(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    is_attached_source_fn: crate::IsAttachedSourceFn<'_>,
    lower_decl_restriction_rules_and_condition: crate::LowerDeclarationRestrictionFn<'_>,
    extract_declaration_restriction_fragments: crate::ExtractDeclarationFragmentsFn<'_>,
    is_fragment_marker_label: crate::IsFragmentMarkerLabelFn<'_>,
    lower_granted_activated: crate::LowerGrantedFragmentFn<'_>,
    lower_granted_triggered: crate::LowerGrantedFragmentFn<'_>,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 5 || !is_attached_source(ctx, is_attached_source_fn)? || ability.handlers.len() != 2 {
        return Err(LoweringError::native(
            "paired attached declaration grant requires two verified handlers on an attachment source",
        ));
    }
    let char_handler = ability.handlers[0].as_object().ok_or_else(|| {
        LoweringError::native("paired attached declaration grant requires object handler")
    })?;
    let decl_map = require_handler(
        &ability.handlers[1],
        HANDLER_DECLARATION_COMPONENT,
        1,
        EVENT_EVALUATE,
        &["handler_id", "schema_version", "event", "fragment"],
    )?;
    let decl_val = parse_fragment(
        &decl_map["fragment"],
        "declaration_restriction",
        "unsupported declaration restriction component",
    )?;
    let decl_obj = decl_val.as_object().ok_or_else(|| {
        LoweringError::native("declaration restriction component must be an object")
    })?;
    let template_id = decl_obj.get("template_id").and_then(Value::as_str);
    let (rules, decl_condition) = if ctx.schema_version >= 6 {
        require_capabilities(ability, &[CAP_DECLARATION_TYPED])?;
        let scope = exact_str(
            decl_obj.get("scope").unwrap_or(&Value::Null),
            "declaration_restriction.scope",
        )?;
        if !matches!(scope, "attached" | "attached_option") {
            return Err(LoweringError::native(
                "paired attached declaration grant requires attached or attached_option scope",
            ));
        }
        lower_decl_restriction_rules_and_condition(decl_obj, ctx.schema_version, true)?
    } else {
        if template_id != Some("intrinsic-unblockable-v1") {
            return Err(LoweringError::native(
                "paired attached declaration grant requires intrinsic-unblockable-v1",
            ));
        }
        let rule = DeclarationRestriction::CantBeBlocked;
        rule.validate(ctx.schema_version)
            .map_err(|err| LoweringError::native(err.to_string()))?;
        (vec![rule], None)
    };
    let attached_kind = lower_attached_like(
        ctx,
        ability,
        char_handler,
        "source_attached_object",
        &[CAP_ATTACHED_FIXED],
        false,
        true,
        true,
        true,
        is_attached_source_fn,
        extract_declaration_restriction_fragments,
        is_fragment_marker_label,
        lower_granted_activated,
        lower_granted_triggered,
    )?;
    let mut qualified = into_qualified_modifier(
        attached_kind,
        "paired attached declaration component must produce a continuous modifier",
    )?;
    if let Some(cond) = decl_condition {
        if qualified.condition.is_some() {
            return Err(LoweringError::native(
                "paired attached declaration grant cannot combine two conditions",
            ));
        }
        qualified.condition = Some(cond);
    }
    qualified.declaration_rules.extend(rules);
    qualified
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::QualifiedContinuous {
        modifier: qualified,
    })
}


pub const HANDLER_ATTACHED_CONTROL: &str = "continuous.control.attached-source.v1";
pub const CAP_ATTACHED_CONTROL: &str = "continuous.control.attached_source";


/// Lower `continuous.control.attached-source.v1` (e.g. Control Magic, Mind Control,
/// Steal Artifact, Confiscate, Equipment control) strictly on schema v6+ into
/// `AbilityKind::QualifiedContinuous` carrying `ControlChange::AttachedSourceController`.
pub fn lower_attached_control(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    is_attached_source_fn: crate::IsAttachedSourceFn<'_>,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "attached-source control change requires schema-v6",
        ));
    }
    let map = require_handler(
        handler,
        HANDLER_ATTACHED_CONTROL,
        1,
        EVENT_EVALUATE,
        &["handler_id", "schema_version", "event", "controller"],
    )?;
    let controller = exact_str(&map["controller"], "controller")?;
    if controller != "source_controller" {
        return Err(LoweringError::native(format!(
            "unsupported attached-source control controller {controller:?}"
        )));
    }
    require_capabilities(ability, &[CAP_ATTACHED_CONTROL])?;
    if !is_attached_source(ctx, is_attached_source_fn)? {
        return Err(LoweringError::native(
            "attached-source control change requires an attachment source",
        ));
    }
    let recipients = RecipientBinding::AttachedObject {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..ObjectPredicate::default()
        },
    };
    let base = ContinuousModifier {
        recipients,
        modifier: empty_modifier(),
    };
    let mut qualified = qualified_from_parts(base, ContinuousQualifiers::default());
    qualified.control_change = Some(ControlChange::AttachedSourceController {
        recipient_predicate: None,
    });
    qualified
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::QualifiedContinuous {
        modifier: qualified,
    })
}


#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;
    use np_lowering_input::input::{CardProgram, CardRecord, FaceIR};

    fn test_reject_fragment(_: &Value) -> LoweringResult<GrantedAbility> {
        Err(LoweringError::native("unexpected granted fragment in unit test"))
    }

    fn test_is_marker(label: &str) -> bool {
        let lower = label.to_ascii_lowercase();
        lower == "protection" || lower == "flash" || lower.starts_with("ward {")
    }

    fn test_no_decl_fragments(frags: &Value, _: u16) -> LoweringResult<(Vec<DeclarationRestriction>, Value)> {
        Ok((Vec::new(), frags.clone()))
    }

    fn test_lower_continuous(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
        let handler = &ability.handlers[0];
        let map = handler.as_object().ok_or_else(|| LoweringError::native("expected object handler"))?;
        match handler["handler_id"].as_str() {
            Some(HANDLER_ATTACHED) => lower_attached_like(
                ctx, ability, map, "source_attached_object", &[CAP_ATTACHED_FIXED],
                false, true, true, true,
                &crate::common::test_is_attached_source,
                &test_no_decl_fragments,
                &test_is_marker,
                &test_reject_fragment,
                &test_reject_fragment,
            ).map(Some),
            Some(crate::HANDLER_FIXED_SETTING_V1) => crate::static_effects::lower_fixed_setting(
                ctx, ability, handler, false,
                &crate::common::test_is_attached_source,
                &test_is_marker,
                &test_reject_fragment,
                &test_reject_fragment,
            ).map(Some),
            _ => Ok(None),
        }
    }

    fn test_record_and_program(type_line: &str, oracle_text: &str) -> (CardRecord, CardProgram) {
        let record = CardRecord {
            oracle_id: "test-attach-ctrl".into(),
            name: "Test Control Aura".into(),
            layout: "normal".into(),
            type_line: type_line.into(),
            oracle_text: oracle_text.into(),
            ..CardRecord::default()
        };
        let program = CardProgram {
            oracle_id: "test-attach-ctrl".into(),
            faces: vec![FaceIR {
                face_id: "front".into(),
                name: "Test Control Aura".into(),
                type_line: type_line.into(),
                oracle_text: oracle_text.into(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        };
        (record, program)
    }

    fn ctrl_ability(caps: &[&str]) -> AbilityIR {
        AbilityIR {
            key: "static:front:n2".into(),
            ability_id: "static:front:n2".into(),
            event: EVENT_EVALUATE.into(),
            active_zone: "battlefield".into(),
            capability_dependencies: caps.iter().map(|c| (*c).to_string()).collect(),
            provenance: json!({ "template_id": "static-attached-control-v1" }),
            ..AbilityIR::default()
        }
    }

    fn ctrl_handler(controller: &str) -> Value {
        json!({
            "handler_id": HANDLER_ATTACHED_CONTROL,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "controller": controller,
        })
    }

    #[test]
    fn attachment_count_requires_the_recipient_and_the_exact_union() {
        let mut query = json!({
            "schema_version":2, "scope":"attached_to_recipient", "reduction":"object_count",
            "counter_name":null, "exclude_attached_object":false, "exclude_source":false,
            "mana_colors":[], "multiplier":1, "offset":0,
            "query":{
                "colorless":null,"colors_all":[],"colors_any":[],"controller":null,
                "exclude_ref":null,"excluded_subtypes":[],"excluded_types":[],
                "include_phased_out":false,"keywords_all":[],"known_to_actor":null,
                "owner":null,"state_predicate":null,"subtypes_all":[],
                "subtypes_any":["aura","equipment"],"supertypes_all":[],"tapped":null,
                "token":null,"types_all":[],"types_any":["artifact","enchantment"],
                "zones":["battlefield"]
            }
        });
        assert!(is_recipient_attachment_count(&query));
        query["exclude_source"] = json!(true);
        assert!(!is_recipient_attachment_count(&query));
        query["exclude_source"] = json!(false);
        query["query"]["subtypes_any"] = json!(["equipment"]);
        assert!(!is_recipient_attachment_count(&query));
    }

    #[test]
    fn lowers_attached_control_on_aura_v6() {
        let (rec, prog) = test_record_and_program(
            "Enchantment — Aura",
            "Enchant permanent\nYou control enchanted permanent.",
        );
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let ab = ctrl_ability(&[CAP_ATTACHED_CONTROL]);
        let kind = lower_attached_control(&ctx, &ab, &ctrl_handler("source_controller"), &crate::common::test_is_attached_source)
            .expect("aura attached control should lower on v6");
        match kind {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.control_change,
                    Some(ControlChange::AttachedSourceController {
                        recipient_predicate: None,
                    })
                );
                assert_eq!(
                    modifier.base.recipients,
                    RecipientBinding::AttachedObject {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            ..ObjectPredicate::default()
                        },
                    }
                );
                assert!(modifier.condition.is_none());
                assert!(modifier.quantity.is_none());
                assert_eq!(modifier.base.modifier, empty_modifier());
            }
            other => panic!("expected QualifiedContinuous, got {other:?}"),
        }
    }

    #[test]
    fn lowers_attached_control_on_equipment_v6() {
        let (rec, prog) = test_record_and_program(
            "Artifact — Equipment",
            "You control equipped creature.",
        );
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let ab = ctrl_ability(&[CAP_ATTACHED_CONTROL]);
        let kind = lower_attached_control(&ctx, &ab, &ctrl_handler("source_controller"), &crate::common::test_is_attached_source)
            .expect("equipment attached control should lower on v6");
        assert!(matches!(
            kind,
            AbilityKind::QualifiedContinuous { modifier }
                if modifier.control_change
                    == Some(ControlChange::AttachedSourceController {
                        recipient_predicate: None,
                    })
        ));
    }

    #[test]
    fn rejects_attached_control_below_v6() {
        let (rec, prog) = test_record_and_program(
            "Enchantment — Aura",
            "Enchant creature\nYou control enchanted creature.",
        );
        let ctx = LoweringContext::new(&rec, &prog, 5);
        let ab = ctrl_ability(&[CAP_ATTACHED_CONTROL]);
        let err = lower_attached_control(&ctx, &ab, &ctrl_handler("source_controller"), &crate::common::test_is_attached_source)
            .expect_err("v5 must reject attached-source control change");
        assert!(err.to_string().contains("schema-v6"), "got: {err}");
    }

    #[test]
    fn rejects_attached_control_non_attachment_source() {
        let (rec, prog) = test_record_and_program("Creature — Human Wizard", "");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let ab = ctrl_ability(&[CAP_ATTACHED_CONTROL]);
        let err = lower_attached_control(&ctx, &ab, &ctrl_handler("source_controller"), &crate::common::test_is_attached_source)
            .expect_err("non-attachment source must fail closed");
        assert!(
            err.to_string().contains("attachment source"),
            "got: {err}"
        );
    }

    #[test]
    fn rejects_attached_control_missing_capability() {
        let (rec, prog) = test_record_and_program(
            "Enchantment — Aura",
            "Enchant creature\nYou control enchanted creature.",
        );
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let ab = ctrl_ability(&[]);
        let err = lower_attached_control(&ctx, &ab, &ctrl_handler("source_controller"), &crate::common::test_is_attached_source)
            .expect_err("missing capability must fail closed");
        assert!(
            err.to_string().contains(CAP_ATTACHED_CONTROL),
            "got: {err}"
        );
    }

    #[test]
    fn rejects_attached_control_wrong_controller() {
        let (rec, prog) = test_record_and_program(
            "Enchantment — Aura",
            "Enchant creature\nYou control enchanted creature.",
        );
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let ab = ctrl_ability(&[CAP_ATTACHED_CONTROL]);
        let err = lower_attached_control(&ctx, &ab, &ctrl_handler("source_owner"), &crate::common::test_is_attached_source)
            .expect_err("unsupported controller must fail closed");
        assert!(err.to_string().contains("source_owner"), "got: {err}");
    }

    #[test]
    fn rejects_attached_control_extra_handler_key() {
        let (rec, prog) = test_record_and_program(
            "Enchantment — Aura",
            "Enchant creature\nYou control enchanted creature.",
        );
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let ab = ctrl_ability(&[CAP_ATTACHED_CONTROL]);
        let handler = json!({
            "handler_id": HANDLER_ATTACHED_CONTROL,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "controller": "source_controller",
            "extra": true,
        });
        let err = lower_attached_control(&ctx, &ab, &handler, &crate::common::test_is_attached_source)
            .expect_err("extra handler key must fail closed");
        assert!(
            err.to_string().contains("unexpected extra fields"),
            "got: {err}"
        );
    }

    fn base_attachment_modifier() -> Map<String, Value> {
        json!({
            "add_abilities": [],
            "add_ability_fragments": [],
            "add_rules_text": [],
            "base_power": null,
            "base_toughness": null,
            "color_operations": [],
            "power": 0,
            "quantity": null,
            "quantity_power": 0,
            "quantity_toughness": 0,
            "remove_abilities": [],
            "remove_all_abilities": false,
            "toughness": 0,
            "type_operations": [],
        })
        .as_object()
        .cloned()
        .expect("modifier object")
    }

    #[test]
    fn attached_step_restraint_requires_its_exact_companion_and_scope() {
        use np_card_program::artifacts::UntapStepRuleKind;
        let (rec, prog) = test_record_and_program("Artifact — Equipment", "");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ability = ctrl_ability(&[
            CAP_ATTACHED_FIXED,
            "untap.permission.attached_static_restraint",
            "untap.step.static_participation",
        ]);
        ability.provenance = json!({"template_id": "attached-static-untap-restraint-v1"});
        let mut modifier = base_attachment_modifier();
        modifier.insert("power".into(), json!(4));
        modifier.insert("toughness".into(), json!(2));
        ability.handlers = vec![
            json!({
                "handler_id": HANDLER_ATTACHED, "schema_version": 1, "event": EVENT_EVALUATE,
                "condition": {"relation": "source_attached_object", "types_all": ["creature"]},
                "modifier": modifier
            }),
            json!({
                "handler_id": "ability.static.attached-untap-restraint.v1",
                "schema_version": 1, "event": EVENT_EVALUATE,
                "fragment": {"kind": "attached_untap_restraint", "value": {
                    "schema_version": 1, "mode": "controller_step", "types_all": ["creature"]
                }}
            }),
        ];
        let (_, AbilityKind::UntapStepRule { rule }) =
            lower_attached_untap_pair(&ctx, &ability, &crate::common::test_is_attached_source, &test_lower_continuous).unwrap()
        else {
            panic!("expected a separate untap rule");
        };
        assert_eq!(rule.rule, UntapStepRuleKind::ProhibitAttached {
            filter: Some(bare_creature_predicate()),
            source_must_be_untapped: false,
        });
        assert!(lower_attached_untap_pair(&LoweringContext::new(&rec, &prog, 5), &ability, &crate::common::test_is_attached_source, &test_lower_continuous).is_err());
        for (key, value) in [
            ("mode", json!("all_untaps")),
            ("types_all", json!([])),
            ("extra", json!(true)),
        ] {
            let mut bad = ability.clone();
            bad.handlers[1]["fragment"]["value"][key] = value;
            assert!(lower_attached_untap_pair(&ctx, &bad, &crate::common::test_is_attached_source, &test_lower_continuous).is_err());
        }
        let mut bad = ability.clone();
        bad.modes.push(json!({"effects": []}));
        assert!(lower_attached_untap_pair(&ctx, &bad, &crate::common::test_is_attached_source, &test_lower_continuous).is_err());
        bad.modes.clear();
        bad.capability_dependencies.pop();
        assert!(lower_attached_untap_pair(&ctx, &bad, &crate::common::test_is_attached_source, &test_lower_continuous).is_err());
        let (rec, prog) = test_record_and_program("Enchantment — Aura", "Enchant artifact or creature");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        ability.capability_dependencies[0] = super::super::CAP_FIXED_SETTING.into();
        let mut removal = base_attachment_modifier();
        removal.insert("remove_all_abilities".into(), json!(true));
        ability.handlers[0] = json!({
            "handler_id": super::super::HANDLER_FIXED_SETTING_V1,
            "schema_version": 1, "event": EVENT_EVALUATE,
            "target": {
                "controller": null,
                "exclude_source": false,
                "kind": "attached",
                "predicate": {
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
                    "zones": [
                        "battlefield"
                    ]
                }
            },
            "modifier": removal
        });
        ability.handlers[1]["fragment"]["value"]["types_all"] = json!([]);
        let (_, AbilityKind::UntapStepRule { rule }) =
            lower_attached_untap_pair(&ctx, &ability, &crate::common::test_is_attached_source, &test_lower_continuous).unwrap()
        else {
            panic!("expected a separate untap rule");
        };
        assert!(matches!(rule.rule, UntapStepRuleKind::ProhibitAttached { filter: None, .. }));
        ability.handlers[0]["target"]["kind"] = json!("source");
        assert!(lower_attached_untap_pair(&ctx, &ability, &crate::common::test_is_attached_source, &test_lower_continuous).is_err());
    }

    fn artifact_controller_zone_quantity() -> Value {
        json!({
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
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": ["artifact"],
                "types_any": [],
                "zones": ["battlefield"],
            },
            "schema_version": 1,
            "scope": "controller_zone",
        })
    }

    #[test]
    fn expanded_creature_types_preserve_attached_bonuses_and_reject_near_misses() {
        use np_card_program::vocabulary::CREATURE_SUBTYPES;
        let names: Vec<String> = CREATURE_SUBTYPES.iter().map(|name| {
            let mut result = String::new();
            for word in name.split_inclusive(|c: char| !c.is_ascii_alphabetic()) {
                result.push_str(&word[..1].to_ascii_uppercase());
                result.push_str(&word[1..]);
            }
            result
        }).collect();
        assert_eq!(names.len(), 367);
        let operation = json!({"op":"add_types", "field":"subtypes", "values":names});
        for (face, power, toughness, reach) in [
            ("Artifact — Equipment", 1, 1, false),
            ("Artifact — Equipment", 3, 0, false),
            ("Enchantment — Aura", 2, 2, true),
        ] {
            let (rec, prog) = test_record_and_program(face, "");
            let lower = |op: Value, version| {
                let ctx = LoweringContext::new(&rec, &prog, version);
                let mut modifier = base_attachment_modifier();
                modifier.insert("power".into(), json!(power));
                modifier.insert("toughness".into(), json!(toughness));
                modifier.insert("type_operations".into(), json!([op]));
                if reach {
                    modifier.insert("add_abilities".into(), json!(["Reach"]));
                }
                lower_attached_form(
                    &ctx,
                    RecipientBinding::AttachedObject { predicate: bare_creature_predicate() },
                    &Value::Object(modifier), &crate::common::test_is_attached_source, &test_is_marker, &test_reject_fragment, &test_reject_fragment)
            };
            let AbilityKind::QualifiedContinuous { modifier } = lower(operation.clone(), 6).unwrap()
            else { panic!("expected a qualified attachment") };
            assert_eq!(modifier.form, Some(AttachedFormChange::AllCreatureTypes));
            assert!(modifier.form_changes.is_empty());
            assert_eq!(modifier.base.modifier.power, power);
            assert_eq!(modifier.base.modifier.toughness, toughness);
            assert_eq!(modifier.base.modifier.keywords.contains(&Keyword::Reach), reach);
            assert!(lower(operation.clone(), 5).is_err());
            let mut partial = operation.clone();
            partial["values"].as_array_mut().unwrap().pop();
            assert!(lower(partial, 6).is_err());
            let mut duplicate = operation.clone();
            duplicate["values"][190] = json!(names[189]);
            assert!(lower(duplicate, 6).is_err());
            let mut foreign = operation.clone();
            foreign["values"][101] = json!("Equipment");
            assert!(lower(foreign, 6).is_err());
            let mut extra = operation.clone();
            extra["except"] = json!("Elf");
            assert!(lower(extra, 6).is_err());
        }
    }

    #[test]
    fn attached_name_and_controller_life_preserve_the_full_form() {
        use np_card_program::artifacts::ManaColor;
        let (rec, prog) = test_record_and_program("Enchantment — Aura", "Enchant creature");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ability = ctrl_ability(&[CAP_ATTACHED_FIXED, "continuous.attached.fixed_name_setting",
            "quantity_expression.current_player_value"]);
        ability.provenance = json!({"template_id":"continuous-attached-fixed-characteristics-v1"});
        let lower = |raw: &Value| lower_attached_setting(&ctx, &ability,
            RecipientBinding::AttachedObject { predicate: bare_creature_predicate() }, raw);
        let mut named = Value::Object(base_attachment_modifier());
        named["set_name"] = json!("New Name");
        named["remove_all_abilities"] = json!(true);
        named["base_power"] = json!(1);
        named["base_toughness"] = json!(1);
        named["type_operations"] = json!([
            {"field":"card_types","op":"set_types","values":["Creature"]},
            {"field":"subtypes","op":"set_types","values":["Citizen"]}
        ]);
        named["color_operations"] = json!([{"op":"set_colors","values":["G","W"]}]);
        let AbilityKind::QualifiedContinuous { modifier } = lower(&named).unwrap()
            else { panic!("expected named form") };
        assert_eq!(modifier.form_changes, vec![
            AttachedFormChange::SetName { name: "New Name".into() },
            AttachedFormChange::CreatureForm { subtype: "citizen".into(), base_power: 1,
                base_toughness: 1, color: None },
            AttachedFormChange::SetColors { colors: vec![ManaColor::Green, ManaColor::White] },
        ]);
        named["remove_all_abilities"] = json!(false);
        assert!(lower(&named).is_err());
        let mut life = Value::Object(base_attachment_modifier());
        life["base_stats_from_quantity"] = json!(true);
        life["quantity"] = json!({
            "schema_version":11,"scope":"defining_life_total","counter_name":null,
            "exclude_attached_object":false,"exclude_source":false,"query":null
        });
        assert!(matches!(lower(&life).unwrap(), AbilityKind::QualifiedContinuous { modifier }
            if modifier.form_changes == [AttachedFormChange::SetBaseToControllerLife]));
        life["quantity"]["scope"] = json!("opponent_life_total");
        assert!(lower(&life).is_err());
    }

    #[test]
    fn enchanted_player_rule_keeps_its_target_and_rejects_extra_clauses() {
        let (rec, prog) = test_record_and_program("Enchantment — Aura Curse", "Enchant player");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ability = ctrl_ability(&["continuous.characteristics.enchanted_player_query",
            "continuous.characteristics.fixed_public_setting"]);
        ability.provenance = json!({"template_id":"static-enchanted-player-scope-v1"});
        let mut modifier = Value::Object(base_attachment_modifier());
        modifier["power"] = json!(-1);
        modifier["toughness"] = json!(-1);
        let id = "continuous.characteristics.enchanted-player.v1";
        let mut handler = json!({"handler_id":id,"schema_version":1,
            "event":EVENT_EVALUATE,"target":{"nonlegendary":false},"modifier":modifier});
        ability.handlers = vec![handler.clone()];
        assert!(matches!(lower_relationship_grant(&ctx,&ability,&handler,id).unwrap(),
            AbilityKind::Continuous { modifier } if matches!(modifier.recipients,
                RecipientBinding::EnchantedPlayerCreatures { .. }) && modifier.modifier.power == -1));
        handler["target"]["opponent"] = json!(true);
        assert!(lower_relationship_grant(&ctx,&ability,&handler,id).is_err());
        assert!(!np_card_program::vocabulary::complete_creature_subtype_sequence(
            ["Advisor", "Zubera"].into_iter()));
    }

    #[test]
    fn lowers_attached_form_all_creature_types_variants() {
        let (rec, prog) = test_record_and_program("Artifact — Equipment", "Equipped creature has all creature types.");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let recipients = RecipientBinding::AttachedObject {
            predicate: bare_creature_predicate(),
        };
        let ops = [
            json!({ "field": "subtypes", "op": "add_all_creature_types", "values": [] }),
            json!({ "field": "subtypes", "op": "all_creature_types", "values": [] }),
            json!({ "field": "subtypes", "op": "set_types", "values": ["all_creature_types"] }),
        ];
        for op in ops {
            let mut mod_map = base_attachment_modifier();
            mod_map.insert("type_operations".into(), json!([op]));
            let kind = lower_attached_form(&ctx, recipients.clone(), &Value::Object(mod_map), &crate::common::test_is_attached_source, &test_is_marker, &test_reject_fragment, &test_reject_fragment)
                .expect("all_creature_types op should lower");
            match kind {
                AbilityKind::QualifiedContinuous { modifier } => {
                    assert_eq!(
                        modifier.form_changes,
                        vec![AttachedFormChange::AllCreatureTypes]
                    );
                }
                other => panic!("expected QualifiedContinuous, got {other:?}"),
            }
        }
    }

    #[test]
    fn lowers_quantified_attached_with_fixed_stats_v6() {
        let (rec, prog) = test_record_and_program("Artifact — Equipment", "Equipped creature gets +1/+1 for each artifact you control and +0/+1.");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let recipients = RecipientBinding::AttachedObject {
            predicate: bare_creature_predicate(),
        };
        let mut mod_map = base_attachment_modifier();
        mod_map.insert("quantity".into(), artifact_controller_zone_quantity());
        mod_map.insert("quantity_power".into(), json!(1));
        mod_map.insert("toughness".into(), json!(1));
        let kind = lower_quantified_attached(&ctx, recipients, &mod_map, &test_is_marker, &test_reject_fragment, &test_reject_fragment)
            .expect("v6 quantified attachment with fixed toughness should lower");
        match kind {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(modifier.base.modifier.power, 0);
                assert_eq!(modifier.base.modifier.toughness, 1);
                let qty = modifier.quantity.expect("quantity modifier");
                assert_eq!(qty.power_per, 1);
                assert_eq!(qty.toughness_per, 0);
            }
            other => panic!("expected QualifiedContinuous, got {other:?}"),
        }
    }

    #[test]
    fn lowers_quantified_attached_with_ward_fragment_v6() {
        let (rec, prog) = test_record_and_program("Artifact — Equipment", "Equipped creature gets +1/+1 for each artifact you control and has ward {2}.");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let recipients = RecipientBinding::AttachedObject {
            predicate: bare_creature_predicate(),
        };
        let mut mod_map = base_attachment_modifier();
        mod_map.insert("quantity".into(), artifact_controller_zone_quantity());
        mod_map.insert("quantity_power".into(), json!(1));
        mod_map.insert("quantity_toughness".into(), json!(1));
        mod_map.insert("add_abilities".into(), json!(["Ward {2}"]));
        mod_map.insert(
            "add_ability_fragments".into(),
            json!([{ "kind": "ward", "value": { "generic_cost": 2, "schema_version": 1 } }]),
        );
        let kind = lower_quantified_attached(&ctx, recipients, &mod_map, &test_is_marker, &test_reject_fragment, &test_reject_fragment)
            .expect("v6 quantified attachment with ward fragment should lower");
        match kind {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.granted_abilities,
                    vec![GrantedAbility::WardGeneric { mana_cost: 2 }]
                );
            }
            other => panic!("expected QualifiedContinuous, got {other:?}"),
        }
    }

    #[test]
    fn lowers_quantified_attached_with_type_operations_v6() {
        let (rec, prog) = test_record_and_program("Artifact — Equipment", "Equipped creature gets +2/+2 for each artifact you control and is a Robot in addition to its other types.");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let recipients = RecipientBinding::AttachedObject {
            predicate: bare_creature_predicate(),
        };
        let mut mod_map = base_attachment_modifier();
        mod_map.insert("quantity".into(), artifact_controller_zone_quantity());
        mod_map.insert("quantity_power".into(), json!(2));
        mod_map.insert("quantity_toughness".into(), json!(2));
        mod_map.insert(
            "type_operations".into(),
            json!([{ "field": "subtypes", "op": "add_types", "values": ["Robot"] }]),
        );
        let kind = lower_quantified_attached(&ctx, recipients, &mod_map, &test_is_marker, &test_reject_fragment, &test_reject_fragment)
            .expect("v6 quantified attachment with subtype add should lower");
        match kind {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.form_changes,
                    vec![AttachedFormChange::AddCreatureSubtype {
                        subtype: "robot".into()
                    }]
                );
            }
            other => panic!("expected QualifiedContinuous, got {other:?}"),
        }
    }

    #[test]
    fn rejects_quantified_attached_extras_below_v6() {
        let (rec, prog) = test_record_and_program("Artifact — Equipment", "Equipped creature gets +1/+1 for each artifact you control.");
        let ctx = LoweringContext::new(&rec, &prog, 5);
        let recipients = RecipientBinding::AttachedObject {
            predicate: bare_creature_predicate(),
        };

        let mut fixed_stat = base_attachment_modifier();
        fixed_stat.insert("quantity".into(), artifact_controller_zone_quantity());
        fixed_stat.insert("quantity_power".into(), json!(1));
        fixed_stat.insert("toughness".into(), json!(1));
        assert!(lower_quantified_attached(&ctx, recipients.clone(), &fixed_stat, &test_is_marker, &test_reject_fragment, &test_reject_fragment).is_err());

        let mut with_frag = base_attachment_modifier();
        with_frag.insert("quantity".into(), artifact_controller_zone_quantity());
        with_frag.insert("quantity_power".into(), json!(1));
        with_frag.insert("add_abilities".into(), json!(["Ward {2}"]));
        with_frag.insert(
            "add_ability_fragments".into(),
            json!([{ "kind": "ward", "value": { "generic_cost": 2, "schema_version": 1 } }]),
        );
        assert!(lower_quantified_attached(&ctx, recipients.clone(), &with_frag, &test_is_marker, &test_reject_fragment, &test_reject_fragment).is_err());

        let mut with_type_op = base_attachment_modifier();
        with_type_op.insert("quantity".into(), artifact_controller_zone_quantity());
        with_type_op.insert("quantity_power".into(), json!(2));
        with_type_op.insert(
            "type_operations".into(),
            json!([{ "field": "subtypes", "op": "add_types", "values": ["Robot"] }]),
        );
        assert!(lower_quantified_attached(&ctx, recipients, &with_type_op, &test_is_marker, &test_reject_fragment, &test_reject_fragment).is_err());
    }

    #[test]
    fn lowers_attached_form_set_remove_subtypes_and_add_supertype() {
        let (rec, prog) = test_record_and_program(
            "Enchantment — Aura",
            "Enchanted creature loses all abilities and is a colorless Noggle with base power and toughness 1/1.",
        );
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let recipients = RecipientBinding::AttachedObject {
            predicate: bare_creature_predicate(),
        };

        // SetCreatureSubtypes + SetColors([]) + RemoveAllAbilities + SetBasePowerToughness
        let mut noggle_mod = base_attachment_modifier();
        noggle_mod.insert("base_power".into(), json!(1));
        noggle_mod.insert("base_toughness".into(), json!(1));
        noggle_mod.insert("remove_all_abilities".into(), json!(true));
        noggle_mod.insert(
            "color_operations".into(),
            json!([{ "op": "remove_all_colors" }]),
        );
        noggle_mod.insert(
            "type_operations".into(),
            json!([{ "field": "subtypes", "op": "set_types", "values": ["Noggle"] }]),
        );
        match lower_attached_form(&ctx, recipients.clone(), &Value::Object(noggle_mod), &crate::common::test_is_attached_source, &test_is_marker, &test_reject_fragment, &test_reject_fragment)
            .expect("set_types subtypes with remove_all_colors should lower")
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.form_changes,
                    vec![
                        AttachedFormChange::SetCreatureSubtypes {
                            subtypes: vec!["noggle".into()]
                        },
                        AttachedFormChange::SetColors { colors: vec![] },
                        AttachedFormChange::RemoveAllAbilities,
                        AttachedFormChange::SetBasePowerToughness {
                            base_power: 1,
                            base_toughness: 1,
                        },
                    ]
                );
            }
            other => panic!("expected QualifiedContinuous, got {other:?}"),
        }

        // RemoveCreatureSubtypes + AddCreatureSubtype
        let mut replace_mod = base_attachment_modifier();
        replace_mod.insert(
            "type_operations".into(),
            json!([
                { "field": "subtypes", "op": "remove_types", "values": ["Elf", "Human"] },
                { "field": "subtypes", "op": "add_types", "values": ["Spirit"] },
            ]),
        );
        match lower_attached_form(&ctx, recipients.clone(), &Value::Object(replace_mod), &crate::common::test_is_attached_source, &test_is_marker, &test_reject_fragment, &test_reject_fragment)
            .expect("remove_types + add_types subtypes should lower")
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.form_changes,
                    vec![
                        AttachedFormChange::RemoveCreatureSubtypes {
                            subtypes: vec!["elf".into(), "human".into()]
                        },
                        AttachedFormChange::AddCreatureSubtype {
                            subtype: "spirit".into()
                        },
                    ]
                );
            }
            other => panic!("expected QualifiedContinuous, got {other:?}"),
        }

        // AddSupertype on single-op fast-path fallthrough
        let mut super_mod = base_attachment_modifier();
        super_mod.insert("power".into(), json!(1));
        super_mod.insert("toughness".into(), json!(1));
        super_mod.insert(
            "type_operations".into(),
            json!([{ "field": "supertypes", "op": "add_types", "values": ["Legendary"] }]),
        );
        match lower_attached_form(&ctx, recipients, &Value::Object(super_mod), &crate::common::test_is_attached_source, &test_is_marker, &test_reject_fragment, &test_reject_fragment)
            .expect("supertypes add_types should lower")
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.form_changes,
                    vec![AttachedFormChange::AddSupertype {
                        supertype: "legendary".into()
                    }]
                );
            }
            other => panic!("expected QualifiedContinuous, got {other:?}"),
        }
    }
}
