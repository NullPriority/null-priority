//! Lower source-bound continuous characteristic abilities into `crate::game::artifacts::*`.
//!
//! Covers anthems, fixed-query keyword/protection grants, public-state conditional modifiers
//! (e.g. `Puresteel Paladin`), attached fixed/quantified/form/protection modifiers (e.g.
//! `Lion Sash`, `Mantle of the Ancients`), soulbond paired grants, printed protection,
//! color-qualified hexproof, self-query characteristic modifiers, unlimited hand size,
//! chosen-color anthems, and fail-closed diagnostics for unported `leveler-bands-v1` and
//! non-protection granted ability fragments.

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_i32, exact_str, exact_u64,
    is_version_one, mana_color_from_symbol, require_keys,
};
use super::input::{AbilityIR, parse_type_line};
use super::predicates::lower_object_predicate_ext;
use super::quantities::{lower_modifier_keywords, lower_public_condition_ext, lower_public_query};
use crate::game::artifacts::continuous::{
    AttachedFormChange, ContinuousModifier, QualifiedContinuousModifier, RecipientBinding,
};
use crate::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use crate::game::artifacts::protection::ProtectionQuality;
use crate::game::artifacts::quantity::{
    ConditionSubject, PublicCondition, QuantityModifier, QueryDomain, QueryQuantity,
    QueryReduction, is_creature_predicate,
};
use crate::game::artifacts::{AbilityKind, CardType, Keyword, ManaColor};
use crate::game::layers::Modifier;
use crate::game::state::Zone;

const EVENT_EVALUATE: &str = "characteristics.evaluate";
const EVENT_CONTINUOUS: &str = "continuous";

const HANDLER_ANTHEM: &str = "continuous.anthem.fixed-query.v2";
const HANDLER_ATTACHED: &str = "continuous.attached.fixed-characteristics.v1";
const HANDLER_PAIRED: &str = "continuous.soulbond.paired-grant.v1";
const HANDLER_CONDITIONAL: &str = "continuous.characteristics.fixed-public-state.v1";
const HANDLER_CONDITIONAL_V2: &str = "continuous.characteristics.fixed-public-state.v2";
const HANDLER_KEYWORD_GRANT: &str = "continuous.ability.fixed-query-keyword-grant.v1";
const HANDLER_FIXED_QUERY_PROTECTION_GRANT: &str =
    "continuous.ability.fixed-query-protection-grant.v2";
const HANDLER_FIXED_QUERY_ABILITY_GRANT: &str = "continuous.ability.fixed-query-grant.v1";
const HANDLER_FIXED_QUERY_CHAR_GRANT: &str = "continuous.characteristics.fixed-query-grant.v1";
const HANDLER_CHOSEN_DESIGNATION: &str = "continuous.characteristics.chosen-designation.v1";
const HANDLER_SELF_QUERY_MODIFIER: &str = "ability.static.query-characteristic-modifier.v1";
const HANDLER_LEVELER_BANDS: &str = "continuous.characteristics.leveler-bands.v1";
const HANDLER_COMPONENT_SCOPE: &str = "ability.static.component-scope.v1";
const HANDLER_UNLIMITED_HAND_SIZE: &str = "rule.cleanup.no-maximum-hand-size.v1";
const HANDLER_PRINTED_PROTECTION: &str = "ability.static.protection.v1";

const CAP_FIXED_ANTHEM: &str = "continuous.power_toughness.fixed_anthem";
const CAP_KEYWORD_GRANT: &str = "continuous.ability.fixed_query_keyword_grant";
const CAP_FIXED_QUERY_GRANT: &str = "continuous.ability.fixed_query_grant";
const CAP_CHOSEN_DESIGNATION: &str = "continuous.characteristics.chosen_designation";
const CAP_UNLIMITED_HAND_SIZE: &str = "hand.cleanup.no_maximum";
const CAP_ATTACHED_FIXED: &str = "continuous.attached.fixed_characteristics";
const CAP_SOULBOND_GRANT: &str = "continuous.soulbond.paired_grant";
const CAP_SOULBOND_PAIRING: &str = "pairing.soulbond";
const CAP_CONDITIONAL: &str = "continuous.characteristics.fixed_public_state";
const CAP_CONDITIONAL_GRANT: &str = "continuous.ability.fixed_public_state_grant";
const CAP_CONDITIONAL_RECIPIENTS: &str = "continuous.characteristics.conditional_recipients";
const CAP_PROTECTION_DEBT: &str = "protection.typed.debt";
const CAP_HEXPROOF_QUALIFIED: &str = "target.protection.hexproof_qualified";
const CAP_QUERY_COUNT_MODIFIER: &str = "continuous.characteristics.query_count_modifier";
const CAP_LEVELER_BANDS: &str = "continuous.characteristics.leveler_bands";

const ATTACHMENT_MODIFIER_KEYS: &[&str] = &[
    "add_abilities",
    "add_ability_fragments",
    "add_rules_text",
    "base_power",
    "base_toughness",
    "color_operations",
    "power",
    "quantity",
    "quantity_power",
    "quantity_toughness",
    "remove_abilities",
    "remove_all_abilities",
    "toughness",
    "type_operations",
];

const QUERY_MODIFIER_V1_KEYS: &[&str] = &[
    "schema_version",
    "quantity",
    "calculation",
    "power",
    "toughness",
    "minimum_count",
    "add_abilities",
];

const FIXED_QUERY_TARGET_KEYS: &[&str] = &[
    "kind",
    "target_controller",
    "exclude_source",
    "types_all",
    "predicate",
];

fn has_exact_keys<'a>(
    value: &'a Value,
    expected: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let map = require_keys(value, expected, label)?;
    if map.len() != expected.len() {
        return Err(LoweringError::native(format!(
            "{label} contains unexpected extra fields"
        )));
    }
    Ok(map)
}

fn require_static_shell(ability: &AbilityIR, expected_event: &str) -> LoweringResult<()> {
    if ability.event != expected_event
        || ability.active_zone != "battlefield"
        || !ability.effects.is_empty()
        || ability.destination.is_some()
        || ability.event_condition.is_some()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some()
    {
        return Err(LoweringError::native(
            "unsupported continuous source scope or additional semantic operands",
        ));
    }
    Ok(())
}

fn require_handler<'a>(
    handler: &'a Value,
    handler_id: &str,
    schema_version: u64,
    event: &str,
    keys: &[&str],
) -> LoweringResult<&'a Map<String, Value>> {
    let map = has_exact_keys(
        handler,
        keys,
        &format!("unsupported continuous handler envelope for {handler_id}"),
    )?;
    if exact_str(&map["handler_id"], "handler_id")? != handler_id
        || exact_u64(&map["schema_version"], "handler schema_version")? != schema_version
        || exact_str(&map["event"], "handler event")? != event
    {
        return Err(LoweringError::native(format!(
            "unsupported continuous handler envelope for {handler_id}"
        )));
    }
    Ok(map)
}

fn require_capabilities(ability: &AbilityIR, required: &[&str]) -> LoweringResult<()> {
    let missing: Vec<&str> = required
        .iter()
        .copied()
        .filter(|cap| !ability.has_capability(cap))
        .collect();
    if !missing.is_empty() {
        return Err(LoweringError::native(format!(
            "continuous descriptor lacks required capabilities: {missing:?}"
        )));
    }
    Ok(())
}

fn source_face_types(ctx: &LoweringContext<'_>) -> LoweringResult<(Vec<String>, Vec<String>)> {
    let face = ctx
        .face
        .ok_or_else(|| LoweringError::native("continuous source requires its verified printed face"))?;
    let (_supertypes, types, subtypes) = parse_type_line(&face.type_line);
    Ok((types, subtypes))
}

fn is_attached_source(ctx: &LoweringContext<'_>) -> LoweringResult<bool> {
    let (card_types, subtypes) = source_face_types(ctx)?;
    let equipment = card_types.iter().any(|t| t == "artifact")
        && subtypes.iter().any(|s| s == "equipment");
    let aura = ctx.schema_version >= 3
        && card_types.iter().any(|t| t == "enchantment")
        && subtypes.iter().any(|s| s == "aura");
    Ok(equipment || aura)
}

fn parse_controller(raw: &str) -> LoweringResult<ControllerRelation> {
    match raw {
        "any" => Ok(ControllerRelation::Any),
        "source_controller" => Ok(ControllerRelation::ContextController),
        "source_opponents" => Ok(ControllerRelation::Opponent),
        _ => Err(LoweringError::native(
            "unsupported fixed-query continuous recipient",
        )),
    }
}

fn parse_non_colorless_color(symbol: &str, label: &str) -> LoweringResult<ManaColor> {
    let color = mana_color_from_symbol(symbol)
        .ok_or_else(|| LoweringError::native(format!("{label}: unsupported color {symbol:?}")))?;
    if color == ManaColor::Colorless {
        return Err(LoweringError::native(format!(
            "{label}: colorless is not a valid color"
        )));
    }
    Ok(color)
}

fn bare_creature_predicate() -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    }
}

fn source_object_recipient() -> RecipientBinding {
    RecipientBinding::SourceObject {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..ObjectPredicate::default()
        },
    }
}

fn build_modifier(
    power: i32,
    toughness: i32,
    keywords: Vec<Keyword>,
    protection: &[ProtectionQuality],
) -> LoweringResult<Modifier> {
    if power == 0 && toughness == 0 && keywords.is_empty() && protection.is_empty() {
        return Err(LoweringError::native(
            "continuous modifier requires a fixed nonempty stat or keyword change",
        ));
    }
    Ok(Modifier {
        power,
        toughness,
        keywords,
    })
}

fn build_envelope(
    ctx: &LoweringContext<'_>,
    recipients: RecipientBinding,
    modifier: Modifier,
    condition: Option<PublicCondition>,
    quantity: Option<QuantityModifier>,
    protection: Vec<ProtectionQuality>,
    form: Option<AttachedFormChange>,
    hexproof_from: Vec<ManaColor>,
) -> LoweringResult<AbilityKind> {
    let base = ContinuousModifier {
        recipients,
        modifier,
    };
    if condition.is_none()
        && quantity.is_none()
        && protection.is_empty()
        && form.is_none()
        && hexproof_from.is_empty()
    {
        base.validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(AbilityKind::Continuous { modifier: base });
    }
    let qualified = QualifiedContinuousModifier {
        base,
        condition,
        quantity,
        protection,
        declaration_rules: Vec::new(),
        form,
        hexproof_from,
    };
    qualified
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::QualifiedContinuous {
        modifier: qualified,
    })
}

fn equipped_condition(subject: ConditionSubject) -> PublicCondition {
    PublicCondition::QuantityAtLeast {
        subject,
        quantity: QueryQuantity {
            domain: QueryDomain::AttachedToSource,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Artifact],
                subtypes_any: vec!["equipment".to_string()],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        },
        minimum: 1,
    }
}

fn lower_conditional_receiver(
    raw: &Value,
    controller: ControllerRelation,
    exclude_source: bool,
    schema_version: u16,
    allow_token: bool,
) -> LoweringResult<(ObjectPredicate, Option<PublicCondition>)> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("conditional receiver must be a mapping"))?;
    let mut condition = None;
    let mut cloned;
    let query_value = if let Some(state_val) = map.get("state_predicate") {
        if !state_val.is_null() {
            let state = state_val.as_object().ok_or_else(|| {
                LoweringError::native("unrepresented stable attachment condition on recipient")
            })?;
            let is_equipped = state.get("equipped").and_then(Value::as_bool) == Some(true)
                && state.iter().all(|(key, value)| match key.as_str() {
                    "equipped" => true,
                    "entered_this_turn" => value.as_bool() == Some(false),
                    _ => value.is_null(),
                });
            if !is_equipped {
                return Err(LoweringError::native(
                    "unrepresented stable attachment condition on recipient",
                ));
            }
            cloned = map.clone();
            cloned.insert("state_predicate".to_string(), Value::Null);
            condition = Some(equipped_condition(ConditionSubject::Recipient));
            Value::Object(cloned)
        } else {
            raw.clone()
        }
    } else {
        raw.clone()
    };

    let predicate = lower_object_predicate_ext(
        &query_value,
        Some(&[Zone::Battlefield]),
        Some(controller),
        Some(exclude_source),
        schema_version,
        allow_token,
        false,
        false,
    )?;
    if predicate.power.is_some() {
        return Err(LoweringError::native(
            "live recipient needs earlier-stage facts",
        ));
    }
    Ok((predicate, condition))
}

fn lower_creature_receivers(
    ctx: &LoweringContext<'_>,
    condition: &Value,
    recipient_kind: RecipientKind,
    allow_token: bool,
) -> LoweringResult<(RecipientBinding, Option<PublicCondition>)> {
    let map = has_exact_keys(
        condition,
        &["target_controller", "predicate", "exclude_source"],
        "unsupported fixed-query continuous recipient",
    )?;
    let controller = parse_controller(exact_str(&map["target_controller"], "target_controller")?)?;
    let exclude_source = exact_bool(&map["exclude_source"], "exclude_source")?;
    let (predicate, guard) = if ctx.schema_version >= 3 {
        lower_conditional_receiver(
            &map["predicate"],
            controller,
            exclude_source,
            ctx.schema_version,
            allow_token,
        )?
    } else {
        let predicate = lower_object_predicate_ext(
            &map["predicate"],
            Some(&[Zone::Battlefield]),
            Some(controller),
            Some(exclude_source),
            ctx.schema_version,
            false,
            false,
            false,
        )?;
        (predicate, None)
    };
    if predicate.power.is_some() || !is_creature_predicate(&predicate) {
        return Err(LoweringError::native(
            "fixed modifier needs an earlier-stage creature predicate",
        ));
    }
    let binding = match recipient_kind {
        RecipientKind::Battlefield => RecipientBinding::Battlefield { predicate },
        RecipientKind::BattlefieldOfChosenColor => {
            RecipientBinding::BattlefieldOfChosenColor { predicate }
        }
    };
    Ok((binding, guard))
}

#[derive(Clone, Copy)]
enum RecipientKind {
    Battlefield,
    BattlefieldOfChosenColor,
}

#[allow(clippy::too_many_arguments)]
fn lower_fixed_query_modifier(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    condition: &Value,
    power: i32,
    toughness: i32,
    keywords: Vec<Keyword>,
    protection: Vec<ProtectionQuality>,
    recipient_kind: RecipientKind,
    allow_token: bool,
    extra_condition: Option<PublicCondition>,
) -> LoweringResult<AbilityKind> {
    if power != 0 || toughness != 0 {
        require_capabilities(ability, &[CAP_FIXED_ANTHEM])?;
    }
    let (recipients, guard) =
        lower_creature_receivers(ctx, condition, recipient_kind, allow_token)?;
    if extra_condition.is_some() && guard.is_some() {
        return Err(LoweringError::native(
            "fixed-query modifier carries both a recipient guard and an outer public condition",
        ));
    }
    let effective_condition = extra_condition.or(guard);
    let modifier = build_modifier(power, toughness, keywords, &protection)?;
    build_envelope(
        ctx,
        recipients,
        modifier,
        effective_condition,
        None,
        protection,
        None,
        Vec::new(),
    )
}

fn lower_fixed_query_target(
    target: &Value,
    required_controller: Option<&str>,
    require_exclude_source: Option<bool>,
) -> LoweringResult<Value> {
    let map = has_exact_keys(
        target,
        FIXED_QUERY_TARGET_KEYS,
        "unsupported fixed-query public-state target",
    )?;
    if exact_str(&map["kind"], "target.kind")? != "fixed_query" {
        return Err(LoweringError::native(
            "unsupported fixed-query public-state target",
        ));
    }
    if let Some(expected_ctrl) = required_controller {
        if exact_str(&map["target_controller"], "target.target_controller")? != expected_ctrl {
            return Err(LoweringError::native(
                "conditional fixed-query target lost its required controller scope",
            ));
        }
    }
    if let Some(expected_excl) = require_exclude_source {
        if exact_bool(&map["exclude_source"], "target.exclude_source")? != expected_excl {
            return Err(LoweringError::native(
                "conditional fixed-query target lost its source exclusion",
            ));
        }
    }
    let types_all = map["types_all"].as_array().ok_or_else(|| {
        LoweringError::native("conditional fixed-query target carries unsupported outer types_all")
    })?;
    if !types_all.is_empty() {
        return Err(LoweringError::native(
            "conditional fixed-query target carries unsupported outer types_all",
        ));
    }
    let mut query = Map::new();
    query.insert(
        "target_controller".to_string(),
        map["target_controller"].clone(),
    );
    query.insert("predicate".to_string(), map["predicate"].clone());
    query.insert("exclude_source".to_string(), map["exclude_source"].clone());
    Ok(Value::Object(query))
}

fn lower_protection_quality(fragment: &Value) -> LoweringResult<ProtectionQuality> {
    let map = has_exact_keys(
        fragment,
        &["kind", "value"],
        "unsupported continuous granted ability fragment",
    )?;
    if exact_str(&map["kind"], "fragment.kind")? != "protection" {
        return Err(LoweringError::native(
            "unsupported continuous granted ability fragment",
        ));
    }
    let value = map["value"]
        .as_object()
        .ok_or_else(|| LoweringError::native("protection fragment value must be an object"))?;

    if value.len() == 3
        && value.contains_key("quality")
        && value.contains_key("quality_kind")
        && value.contains_key("schema_version")
    {
        if is_version_one(&value["schema_version"]) {
            let quality_kind = exact_str(&value["quality_kind"], "quality_kind")?;
            if quality_kind == "card_type" && value["quality"].as_str() == Some("creature") {
                return Ok(ProtectionQuality::Creature);
            }
            if quality_kind == "color" {
                let raw_color = exact_str(&value["quality"], "protection color quality")?;
                let color = parse_non_colorless_color(raw_color, "protection color")?;
                return Ok(ProtectionQuality::Color(color));
            }
        }
    }

    if value.len() == 4
        && value.contains_key("quality")
        && value.contains_key("quality_kind")
        && value.contains_key("schema_version")
        && value.contains_key("source_predicate")
        && value["quality"].is_null()
        && value["quality_kind"].as_str() == Some("predicate")
        && value["schema_version"].as_u64() == Some(2)
    {
        let pred = value["source_predicate"].as_object().ok_or_else(|| {
            LoweringError::native("protection source_predicate must be an object")
        })?;
        let is_multicolored = pred.len() == 6
            && pred.get("color_count").and_then(Value::as_str) == Some("multicolored")
            && pred
                .get("excluded_subtypes")
                .and_then(Value::as_array)
                .is_some_and(Vec::is_empty)
            && pred.get("minimum_mana_value").is_some_and(Value::is_null)
            && pred
                .get("subtypes_all")
                .and_then(Value::as_array)
                .is_some_and(Vec::is_empty)
            && pred
                .get("supertypes_all")
                .and_then(Value::as_array)
                .is_some_and(Vec::is_empty)
            && pred
                .get("types_all")
                .and_then(Value::as_array)
                .is_some_and(Vec::is_empty);
        if is_multicolored {
            return Ok(ProtectionQuality::Multicolored);
        }
    }

    Err(LoweringError::native(
        "protection quality is outside the fixed native source predicates",
    ))
}

fn lower_attached_grants(
    add_abilities: &Value,
    add_ability_fragments: &Value,
    schema_version: u16,
) -> LoweringResult<(Vec<Keyword>, Vec<ProtectionQuality>)> {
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
    let filtered_keywords: Value;
    if !fragments_arr.is_empty() || protection_marker_count > 0 {
        if schema_version < 4 || protection_marker_count != 1 || fragments_arr.is_empty() {
            return Err(LoweringError::native(
                "continuous protection marker must match a typed V4 grant",
            ));
        }
        for fragment in fragments_arr {
            let quality = lower_protection_quality(fragment)?;
            if protection.contains(&quality) {
                return Err(LoweringError::native(
                    "continuous grant repeats a protection quality",
                ));
            }
            protection.push(quality);
        }
        filtered_keywords = Value::Array(
            keywords_arr
                .iter()
                .filter(|entry| entry.as_str() != Some("Protection"))
                .cloned()
                .collect(),
        );
    } else {
        filtered_keywords = add_abilities.clone();
    }

    let keywords = lower_modifier_keywords(&filtered_keywords, schema_version)?;
    Ok((keywords, protection))
}

fn fragment_kinds(fragments: &[Value]) -> Vec<String> {
    let mut kinds: BTreeSet<String> = BTreeSet::new();
    for fragment in fragments {
        if let Some(kind) = fragment.get("kind").and_then(Value::as_str) {
            kinds.insert(kind.to_string());
        }
    }
    kinds.into_iter().collect()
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
        return Err(LoweringError::native("unsupported attached creature subtype"));
    }
    Ok(raw.to_lowercase())
}

fn is_empty_array(value: &Value) -> bool {
    value.as_array().is_some_and(Vec::is_empty)
}

fn require_attachment_defaults(
    modifier: &Map<String, Value>,
    skip: &[&str],
    label: &str,
) -> LoweringResult<()> {
    let check = |key: &str, ok: bool| -> LoweringResult<()> {
        if skip.contains(&key) || ok {
            Ok(())
        } else {
            Err(LoweringError::native(format!(
                "{label} ({key})"
            )))
        }
    };
    check("add_rules_text", is_empty_array(&modifier["add_rules_text"]))?;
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

fn lower_attached_form(
    ctx: &LoweringContext<'_>,
    recipients: RecipientBinding,
    modifier: &Value,
) -> LoweringResult<AbilityKind> {
    let (types, subtypes) = source_face_types(ctx)?;
    let is_aura =
        types.iter().any(|t| t == "enchantment") && subtypes.iter().any(|s| s == "aura");
    let map = has_exact_keys(
        modifier,
        ATTACHMENT_MODIFIER_KEYS,
        "earlier form needs its exact authored Aura and modifier envelope",
    )?;
    if !is_aura || !map["quantity"].is_null() {
        return Err(LoweringError::native(
            "earlier form needs its exact authored Aura and modifier envelope",
        ));
    }
    require_attachment_defaults(
        map,
        &[
            "base_power",
            "base_toughness",
            "color_operations",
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

    if type_ops.len() == 1
        && !remove_all
        && colors.is_empty()
        && map["base_power"].is_null()
        && map["base_toughness"].is_null()
    {
        let subtype = single_subtype(&type_ops[0], "add_types")?;
        let (keywords, protection) = lower_attached_grants(
            &map["add_abilities"],
            &map["add_ability_fragments"],
            ctx.schema_version,
        )?;
        let power = exact_i32(&map["power"], "power")?;
        let toughness = exact_i32(&map["toughness"], "toughness")?;
        let built = build_modifier(power, toughness, keywords, &protection)?;
        return build_envelope(
            ctx,
            recipients,
            built,
            None,
            None,
            protection,
            Some(AttachedFormChange::AddCreatureSubtype { subtype }),
            Vec::new(),
        );
    }

    let first_op_ok = type_ops.first().is_some_and(|op| {
        op.as_object().is_some_and(|obj| {
            obj.len() == 3
                && obj.get("field").and_then(Value::as_str) == Some("card_types")
                && obj.get("op").and_then(Value::as_str) == Some("set_types")
                && obj.get("values").and_then(Value::as_array).is_some_and(|vals| {
                    vals.len() == 1 && vals[0].as_str() == Some("Creature")
                })
        })
    });
    let power = exact_i32(&map["power"], "power")?;
    let toughness = exact_i32(&map["toughness"], "toughness")?;
    if type_ops.len() != 2
        || !first_op_ok
        || !remove_all
        || !is_empty_array(&map["add_abilities"])
        || !is_empty_array(&map["add_ability_fragments"])
        || power != 0
        || toughness != 0
    {
        return Err(LoweringError::native(
            "unsupported attached creature replacement form",
        ));
    }
    let base_power = exact_i32(&map["base_power"], "base_power")?;
    let base_toughness = exact_i32(&map["base_toughness"], "base_toughness")?;
    let subtype = single_subtype(&type_ops[1], "set_types")?;

    let color = if colors.is_empty() {
        None
    } else if colors.len() == 1 {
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
    } else {
        return Err(LoweringError::native(
            "attached form needs at most one supported color setting",
        ));
    };

    build_envelope(
        ctx,
        recipients,
        Modifier {
            power: 0,
            toughness: 0,
            keywords: Vec::new(),
        },
        None,
        None,
        Vec::new(),
        Some(AttachedFormChange::CreatureForm {
            subtype,
            color,
            base_power,
            base_toughness,
        }),
        Vec::new(),
    )
}

fn lower_quantified_attached(
    ctx: &LoweringContext<'_>,
    recipients: RecipientBinding,
    modifier: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    let raw_qty = &modifier["quantity"];
    if let Some(counter_name) = raw_qty.get("counter_name").filter(|v| !v.is_null()) {
        return Err(LoweringError::native(format!(
            "attached source-counter quantity {counter_name} requires V6 counter-scaled wire lowering"
        )));
    }
    require_attachment_defaults(
        modifier,
        &["quantity", "quantity_power", "quantity_toughness"],
        "quantified attachment carries unrepresented modifier behavior",
    )?;
    if exact_i32(&modifier["power"], "power")? != 0
        || exact_i32(&modifier["toughness"], "toughness")? != 0
        || !is_empty_array(&modifier["add_ability_fragments"])
        || (ctx.schema_version < 4 && !is_empty_array(&modifier["add_abilities"]))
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
    let quantity = lower_public_query(raw_qty, ctx.schema_version)?;
    if quantity.predicate.power.is_some() {
        return Err(LoweringError::native(
            "attached stat modifier would recurse through completed P/T",
        ));
    }
    let keywords = lower_modifier_keywords(&modifier["add_abilities"], ctx.schema_version)?;
    let base = Modifier {
        power: 0,
        toughness: 0,
        keywords,
    };
    let scaled = QuantityModifier {
        quantity,
        power_per,
        toughness_per,
    };
    build_envelope(
        ctx,
        recipients,
        base,
        None,
        Some(scaled),
        Vec::new(),
        None,
        Vec::new(),
    )
}

#[allow(clippy::too_many_arguments)]
fn lower_attached_like(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Map<String, Value>,
    expected_relation: &str,
    required_caps: &[&str],
    is_soulbond: bool,
    allow_quantity: bool,
    allow_form: bool,
    allow_protection: bool,
) -> LoweringResult<AbilityKind> {
    require_capabilities(ability, required_caps)?;
    let condition = handler["condition"].as_object().ok_or_else(|| {
        LoweringError::native("unsupported recipient relation for attachment/paired grant")
    })?;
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
    let recipients = if is_soulbond {
        RecipientBinding::SoulbondPair {
            predicate: bare_creature_predicate(),
        }
    } else {
        RecipientBinding::AttachedObject {
            predicate: bare_creature_predicate(),
        }
    };

    let modifier_val = &handler["modifier"];
    let modifier = has_exact_keys(
        modifier_val,
        ATTACHMENT_MODIFIER_KEYS,
        "unsupported additional modifier fields for attached/paired grant",
    )?;

    if allow_quantity && ctx.schema_version >= 3 && !modifier["quantity"].is_null() {
        return lower_quantified_attached(ctx, recipients, modifier);
    }
    if allow_form
        && ctx.schema_version >= 6
        && (!is_empty_array(&modifier["type_operations"])
            || modifier["remove_all_abilities"].as_bool() == Some(true))
    {
        return lower_attached_form(ctx, recipients, modifier_val);
    }
    require_attachment_defaults(
        modifier,
        &[],
        "unsupported additional modifier fields for attached/paired grant",
    )?;

    let (keywords, protection) = if allow_protection {
        if let Some(fragments) = modifier["add_ability_fragments"].as_array() {
            if !fragments.is_empty() {
                let kinds = fragment_kinds(fragments);
                if kinds != ["protection"] {
                    return Err(LoweringError::native(format!(
                        "attached granted ability fragments {kinds:?} require V6 granted-ability wire lowering"
                    )));
                }
            }
        }
        lower_attached_grants(
            &modifier["add_abilities"],
            &modifier["add_ability_fragments"],
            ctx.schema_version,
        )?
    } else {
        if !is_empty_array(&modifier["add_ability_fragments"]) {
            return Err(LoweringError::native(
                "unsupported granted ability fragments for paired grant",
            ));
        }
        (
            lower_modifier_keywords(&modifier["add_abilities"], ctx.schema_version)?,
            Vec::new(),
        )
    };
    let power = exact_i32(&modifier["power"], "power")?;
    let toughness = exact_i32(&modifier["toughness"], "toughness")?;
    let built = build_modifier(power, toughness, keywords, &protection)?;
    build_envelope(
        ctx,
        recipients,
        built,
        None,
        None,
        protection,
        None,
        Vec::new(),
    )
}

fn lower_anthem(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    condition: &Value,
    modifier: &Value,
    recipient_kind: RecipientKind,
) -> LoweringResult<AbilityKind> {
    let mod_map = has_exact_keys(
        modifier,
        &["power", "toughness"],
        "unsupported fixed-query anthem descriptor",
    )?;
    let power = exact_i32(&mod_map["power"], "anthem.power")?;
    let toughness = exact_i32(&mod_map["toughness"], "anthem.toughness")?;
    lower_fixed_query_modifier(
        ctx,
        ability,
        condition,
        power,
        toughness,
        Vec::new(),
        Vec::new(),
        recipient_kind,
        false,
        None,
    )
}

fn lower_fixed_query_grant(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Map<String, Value>,
    handler_id: &str,
) -> LoweringResult<AbilityKind> {
    let modifier = &handler["modifier"];
    if handler_id == HANDLER_FIXED_QUERY_PROTECTION_GRANT {
        if ctx.schema_version < 4 {
            return Err(LoweringError::native(
                "unsupported fixed-query protection grant descriptor",
            ));
        }
        let mod_map = has_exact_keys(
            modifier,
            &["add_abilities", "add_ability_fragments"],
            "unsupported fixed-query protection grant descriptor",
        )?;
        require_capabilities(ability, &[CAP_KEYWORD_GRANT])?;
        let (keywords, protection) = lower_attached_grants(
            &mod_map["add_abilities"],
            &mod_map["add_ability_fragments"],
            ctx.schema_version,
        )?;
        if protection.is_empty() && keywords.is_empty() {
            return Err(LoweringError::native(
                "fixed-query protection grant has no keywords or protection qualities",
            ));
        }
        return lower_fixed_query_modifier(
            ctx,
            ability,
            &handler["condition"],
            0,
            0,
            keywords,
            protection,
            RecipientKind::Battlefield,
            true,
            None,
        );
    }
    let keyword_only = handler_id == HANDLER_KEYWORD_GRANT;
    let keys: &[&str] = if keyword_only {
        &["add_abilities"]
    } else {
        &["add_abilities", "power", "toughness"]
    };
    let mod_map = has_exact_keys(
        modifier,
        keys,
        "unsupported fixed-query characteristic grant",
    )?;
    require_capabilities(ability, &[CAP_KEYWORD_GRANT])?;
    let keywords = lower_modifier_keywords(&mod_map["add_abilities"], ctx.schema_version)?;
    if keywords.is_empty() {
        return Err(LoweringError::native(
            "fixed-query characteristic grant has no keywords",
        ));
    }
    let power = if keyword_only {
        0
    } else {
        exact_i32(&mod_map["power"], "grant.power")?
    };
    let toughness = if keyword_only {
        0
    } else {
        exact_i32(&mod_map["toughness"], "grant.toughness")?
    };
    lower_fixed_query_modifier(
        ctx,
        ability,
        &handler["condition"],
        power,
        toughness,
        keywords,
        Vec::new(),
        RecipientKind::Battlefield,
        true,
        None,
    )
}

fn lower_fixed_query_granted_ability(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    let map = require_handler(
        handler,
        HANDLER_FIXED_QUERY_ABILITY_GRANT,
        1,
        EVENT_EVALUATE,
        &["handler_id", "schema_version", "event", "condition", "modifier"],
    )?;
    require_capabilities(ability, &[CAP_FIXED_QUERY_GRANT])?;
    let modifier = map["modifier"].as_object().ok_or_else(|| {
        LoweringError::native("fixed-query ability grant carries unsupported modifier fields")
    })?;
    if !modifier
        .keys()
        .all(|k| k == "add_abilities" || k == "add_ability_fragments")
    {
        return Err(LoweringError::native(
            "fixed-query ability grant carries unsupported modifier fields",
        ));
    }
    let empty_arr = Value::Array(Vec::new());
    let fragments_val = modifier.get("add_ability_fragments").unwrap_or(&empty_arr);
    let fragments = fragments_val.as_array().ok_or_else(|| {
        LoweringError::native("fixed-query ability grant requires typed ability fragments")
    })?;
    let add_abilities = modifier.get("add_abilities").unwrap_or(&empty_arr);
    if fragments.is_empty() {
        let keywords = lower_modifier_keywords(add_abilities, ctx.schema_version)?;
        if keywords.is_empty() {
            return Err(LoweringError::native(
                "fixed-query ability grant has no keywords or typed ability fragments",
            ));
        }
        return lower_fixed_query_modifier(
            ctx,
            ability,
            &map["condition"],
            0,
            0,
            keywords,
            Vec::new(),
            RecipientKind::Battlefield,
            true,
            None,
        );
    }
    let kinds = fragment_kinds(fragments);
    let has_protection_marker = add_abilities
        .as_array()
        .is_some_and(|arr| arr.iter().any(|entry| entry.as_str() == Some("Protection")));
    if ctx.schema_version >= 4 && kinds == ["protection"] && has_protection_marker {
        let (keywords, protection) =
            lower_attached_grants(add_abilities, fragments_val, ctx.schema_version)?;
        return lower_fixed_query_modifier(
            ctx,
            ability,
            &map["condition"],
            0,
            0,
            keywords,
            protection,
            RecipientKind::Battlefield,
            true,
            None,
        );
    }
    Err(LoweringError::native(format!(
        "fixed-query granted ability fragments {kinds:?} require V6 granted-ability wire lowering"
    )))
}

fn lower_chosen_anthem(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    let map = require_handler(
        handler,
        HANDLER_CHOSEN_DESIGNATION,
        1,
        EVENT_EVALUATE,
        &["handler_id", "schema_version", "event", "designation", "body"],
    )?;
    if exact_str(&map["designation"], "designation")? != "color" {
        return Err(LoweringError::native("unsupported chosen designation scope"));
    }
    require_capabilities(ability, &[CAP_CHOSEN_DESIGNATION])?;
    let body = require_handler(
        &map["body"],
        HANDLER_ANTHEM,
        2,
        EVENT_EVALUATE,
        &["handler_id", "schema_version", "event", "condition", "modifier"],
    )?;
    lower_anthem(
        ctx,
        ability,
        &body["condition"],
        &body["modifier"],
        RecipientKind::BattlefieldOfChosenColor,
    )
}

fn lower_unlimited_hand_size(ability: &AbilityIR, handler: &Value) -> LoweringResult<AbilityKind> {
    let map = has_exact_keys(
        handler,
        &["handler_id", "schema_version", "event", "spec"],
        "unlimited hand size requires its exact continuous source",
    )?;
    let spec = has_exact_keys(
        &map["spec"],
        &["schema_version"],
        "unlimited hand size requires its exact continuous source",
    )?;
    if !is_version_one(&spec["schema_version"]) {
        return Err(LoweringError::native(
            "unlimited hand size requires its exact continuous source",
        ));
    }
    require_capabilities(ability, &[CAP_UNLIMITED_HAND_SIZE])?;
    Ok(AbilityKind::UnlimitedHandSize)
}

fn is_target_shape(target: &Value, expected_kind: &str, expected_types: &[&str]) -> bool {
    target.as_object().is_some_and(|map| {
        map.len() == 5
            && map.get("exclude_source").and_then(Value::as_bool) == Some(false)
            && map.get("kind").and_then(Value::as_str) == Some(expected_kind)
            && map.get("predicate").is_some_and(Value::is_null)
            && map.get("target_controller").is_some_and(Value::is_null)
            && map
                .get("types_all")
                .and_then(Value::as_array)
                .is_some_and(|vals| {
                    vals.len() == expected_types.len()
                        && vals
                            .iter()
                            .zip(expected_types.iter())
                            .all(|(v, exp)| v.as_str() == Some(*exp))
                })
    })
}

fn lower_conditional_target(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    target: &Value,
    modifier: &Value,
    condition_raw: &Value,
) -> LoweringResult<AbilityKind> {
    let mod_map = has_exact_keys(
        modifier,
        &["add_abilities", "power", "toughness"],
        "unsupported continuous public condition or modifier",
    )?;
    let keywords = lower_modifier_keywords(&mod_map["add_abilities"], ctx.schema_version)?;
    let power = exact_i32(&mod_map["power"], "modifier.power")?;
    let toughness = exact_i32(&mod_map["toughness"], "modifier.toughness")?;

    if is_target_shape(target, "source", &[]) {
        let (types, _subtypes) = source_face_types(ctx)?;
        if !types.iter().any(|t| t == "creature") {
            return Err(LoweringError::native(
                "source-scoped public modifier requires a creature source",
            ));
        }
        let condition = lower_public_condition_ext(condition_raw, ctx.schema_version, false)?;
        let built = build_modifier(power, toughness, keywords, &[])?;
        return build_envelope(
            ctx,
            RecipientBinding::SourceObject {
                predicate: bare_creature_predicate(),
            },
            built,
            Some(condition),
            None,
            Vec::new(),
            None,
            Vec::new(),
        );
    }

    if ctx.schema_version >= 5 && is_target_shape(target, "attached", &["creature"]) {
        if !is_attached_source(ctx)? {
            return Err(LoweringError::native(
                "recipient-scoped public modifier needs an admitted attachment source",
            ));
        }
        require_capabilities(ability, &[CAP_ATTACHED_FIXED])?;
        let condition = lower_public_condition_ext(condition_raw, ctx.schema_version, true)?;
        let built = build_modifier(power, toughness, keywords, &[])?;
        return build_envelope(
            ctx,
            RecipientBinding::AttachedObject {
                predicate: bare_creature_predicate(),
            },
            built,
            Some(condition),
            None,
            Vec::new(),
            None,
            Vec::new(),
        );
    }

    if ctx.schema_version >= 6 && target.get("kind").and_then(Value::as_str) == Some("fixed_query") {
        let query = lower_fixed_query_target(target, None, None)?;
        let condition = lower_public_condition_ext(condition_raw, ctx.schema_version, false)?;
        if !keywords.is_empty() {
            require_capabilities(ability, &[CAP_KEYWORD_GRANT])?;
        }
        return lower_fixed_query_modifier(
            ctx,
            ability,
            &query,
            power,
            toughness,
            keywords,
            Vec::new(),
            RecipientKind::Battlefield,
            true,
            Some(condition),
        );
    }

    Err(LoweringError::native("unsupported public-state recipient domain"))
}

fn lower_conditional(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    let map = has_exact_keys(
        handler,
        &[
            "handler_id",
            "schema_version",
            "event",
            "source_condition",
            "target",
            "modifier",
        ],
        "unsupported continuous public condition or modifier",
    )?;
    require_capabilities(ability, &[CAP_CONDITIONAL])?;
    lower_conditional_target(
        ctx,
        ability,
        &map["target"],
        &map["modifier"],
        &map["source_condition"],
    )
}

fn lower_conditional_grant_v2(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "unsupported conditional granted-ability descriptor",
        ));
    }
    let map = require_handler(
        handler,
        HANDLER_CONDITIONAL_V2,
        2,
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
    require_capabilities(ability, &[CAP_CONDITIONAL_GRANT])?;
    let mod_map = has_exact_keys(
        &map["modifier"],
        &["add_abilities", "add_ability_fragments", "power", "toughness"],
        "conditional granted-ability modifier contains unrepresented fields",
    )?;
    let fragments = mod_map["add_ability_fragments"].as_array().ok_or_else(|| {
        LoweringError::native(
            "conditional granted-ability modifier requires typed ability fragments",
        )
    })?;
    if fragments.is_empty() {
        return Err(LoweringError::native(
            "conditional granted-ability modifier requires typed ability fragments",
        ));
    }
    if exact_i32(&mod_map["power"], "power")? != 0
        || exact_i32(&mod_map["toughness"], "toughness")? != 0
    {
        return Err(LoweringError::native(
            "conditional granted-ability modifier carries unsupported stat deltas",
        ));
    }
    let condition = lower_public_condition_ext(&map["source_condition"], ctx.schema_version, false)?;
    let query = lower_fixed_query_target(&map["target"], None, None)?;
    let controller = parse_controller(exact_str(
        &query["target_controller"],
        "target.target_controller",
    )?)?;
    let exclude_source = exact_bool(&query["exclude_source"], "target.exclude_source")?;
    let (predicate, extra) = lower_conditional_receiver(
        &query["predicate"],
        controller,
        exclude_source,
        ctx.schema_version,
        false,
    )?;
    if extra.is_some() {
        return Err(LoweringError::native(
            "conditional granted-ability recipient carries nested guard conditions",
        ));
    }
    let kinds = fragment_kinds(fragments);
    let has_protection_marker = mod_map["add_abilities"]
        .as_array()
        .is_some_and(|arr| arr.iter().any(|entry| entry.as_str() == Some("Protection")));
    if kinds == ["protection"] && has_protection_marker {
        let (keywords, protection) = lower_attached_grants(
            &mod_map["add_abilities"],
            &mod_map["add_ability_fragments"],
            ctx.schema_version,
        )?;
        return lower_fixed_query_modifier(
            ctx,
            ability,
            &query,
            0,
            0,
            keywords,
            protection,
            RecipientKind::Battlefield,
            true,
            Some(condition),
        );
    }
    Err(LoweringError::native(format!(
        "conditional granted-ability fragments {kinds:?} are pending V6 wire lowering (controller={controller:?}, subtypes={:?})",
        predicate.subtypes_any
    )))
}

fn lower_conditional_group(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "unsupported continuous source scope or recipient group",
        ));
    }
    require_capabilities(ability, &[CAP_CONDITIONAL_RECIPIENTS])?;
    let mut roles: BTreeSet<String> = BTreeSet::new();
    let mut modifiers: Vec<QualifiedContinuousModifier> = Vec::new();
    for component in &ability.handlers {
        let map = require_handler(
            component,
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
                "recipient",
            ],
        )?;
        let declared = has_exact_keys(
            &map["recipient"],
            &["role", "schema_version"],
            "conditional group does not identify its distinct recipient roles",
        )?;
        if !is_version_one(&declared["schema_version"]) {
            return Err(LoweringError::native(
                "conditional group does not identify its distinct recipient roles",
            ));
        }
        let role = exact_str(&declared["role"], "recipient.role")?;
        if !roles.insert(role.to_string()) {
            return Err(LoweringError::native(
                "conditional group does not identify its distinct recipient roles",
            ));
        }
        let child_kind = match role {
            "source" => {
                require_capabilities(ability, &[CAP_CONDITIONAL])?;
                let target_map = has_exact_keys(
                    &map["target"],
                    FIXED_QUERY_TARGET_KEYS,
                    "conditional group source role does not bind the source",
                )?;
                if exact_str(&target_map["kind"], "target.kind")? != "source" {
                    return Err(LoweringError::native(
                        "conditional group source role does not bind the source",
                    ));
                }
                lower_conditional_target(
                    ctx,
                    ability,
                    &map["target"],
                    &map["modifier"],
                    &map["source_condition"],
                )?
            }
            "other_creatures" => {
                let query = lower_fixed_query_target(
                    &map["target"],
                    Some("source_controller"),
                    Some(true),
                )?;
                let mod_map = has_exact_keys(
                    &map["modifier"],
                    &["add_abilities", "power", "toughness"],
                    "conditional group carries an additional recipient or stat operand",
                )?;
                let keywords =
                    lower_modifier_keywords(&mod_map["add_abilities"], ctx.schema_version)?;
                let power = exact_i32(&mod_map["power"], "modifier.power")?;
                let toughness = exact_i32(&mod_map["toughness"], "modifier.toughness")?;
                let condition =
                    lower_public_condition_ext(&map["source_condition"], ctx.schema_version, false)?;
                lower_fixed_query_modifier(
                    ctx,
                    ability,
                    &query,
                    power,
                    toughness,
                    keywords,
                    Vec::new(),
                    RecipientKind::Battlefield,
                    false,
                    Some(condition),
                )?
            }
            _ => {
                return Err(LoweringError::native(
                    "unsupported conditional modifier recipient role",
                ));
            }
        };
        match child_kind {
            AbilityKind::QualifiedContinuous { modifier } => modifiers.push(modifier),
            _ => {
                return Err(LoweringError::native(
                    "conditional group member must produce a qualified continuous modifier",
                ));
            }
        }
    }
    if !(roles.len() == 2 && roles.contains("source") && roles.contains("other_creatures")) {
        return Err(LoweringError::native(
            "conditional group needs every declared source and other-creatures component",
        ));
    }
    Ok(AbilityKind::QualifiedContinuousGroup { modifiers })
}

fn lower_leveler_bands(ability: &AbilityIR) -> LoweringResult<AbilityKind> {
    require_static_shell(ability, EVENT_EVALUATE)?;
    let handler_ids = ability.handler_ids();
    if !handler_ids.iter().any(|id| id == HANDLER_LEVELER_BANDS) {
        return Err(LoweringError::native(
            "leveler-bands ability is missing its band handler descriptor",
        ));
    }
    require_capabilities(ability, &[CAP_LEVELER_BANDS])?;
    let missing_scope = !handler_ids.iter().any(|id| id == HANDLER_COMPONENT_SCOPE);
    Err(LoweringError::native(format!(
        "leveler-bands-v1 requires native level-counter band wire lowering (handlers={handler_ids:?}, missing_component_scope={missing_scope})"
    )))
}

/// Lower `ability.static.protection.v1` on a `continuous` event.
pub fn lower_printed_protection(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 4 || ability.event != EVENT_CONTINUOUS {
        return Ok(None);
    }
    let has_protection = ability
        .handlers
        .iter()
        .any(|h| h.get("handler_id").and_then(Value::as_str) == Some(HANDLER_PRINTED_PROTECTION));
    if !has_protection {
        return Ok(None);
    }
    require_static_shell(ability, EVENT_CONTINUOUS)?;
    require_capabilities(ability, &[CAP_PROTECTION_DEBT])?;
    let mut protection = Vec::new();
    for handler in &ability.handlers {
        let map = require_handler(
            handler,
            HANDLER_PRINTED_PROTECTION,
            1,
            EVENT_CONTINUOUS,
            &["event", "fragment", "handler_id", "schema_version"],
        )?;
        let quality = lower_protection_quality(&map["fragment"])?;
        if protection.contains(&quality) {
            return Err(LoweringError::native(
                "printed protection repeats a protection quality",
            ));
        }
        protection.push(quality);
    }
    build_envelope(
        ctx,
        source_object_recipient(),
        Modifier {
            power: 0,
            toughness: 0,
            keywords: Vec::new(),
        },
        None,
        None,
        protection,
        None,
        Vec::new(),
    )
    .map(Some)
}

/// Lower color-qualified hexproof (e.g. `Hexproof from white`) from its verified printed span.
pub fn lower_printed_qualified_hexproof(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 6
        || ability.event != EVENT_CONTINUOUS
        || !ability.has_capability(CAP_HEXPROOF_QUALIFIED)
    {
        return Ok(None);
    }
    require_static_shell(ability, EVENT_CONTINUOUS)?;
    if !ability.handlers.is_empty()
        || ability.template_id() != Some("printed-keyword-list-v1")
    {
        return Err(LoweringError::native(
            "qualified hexproof requires its exact battlefield printed source",
        ));
    }
    let face = ctx
        .face
        .ok_or_else(|| LoweringError::native("qualified hexproof requires its verified printed span"))?;
    let span = ability
        .provenance
        .get("source_span")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("qualified hexproof requires its verified printed span"))?;
    let start = span
        .get("start")
        .and_then(Value::as_u64)
        .and_then(|v| usize::try_from(v).ok())
        .ok_or_else(|| LoweringError::native("qualified hexproof requires its verified printed span"))?;
    let end = span
        .get("end")
        .and_then(Value::as_u64)
        .and_then(|v| usize::try_from(v).ok())
        .ok_or_else(|| LoweringError::native("qualified hexproof requires its verified printed span"))?;
    let char_count = face.oracle_text.chars().count();
    if start >= end || end > char_count {
        return Err(LoweringError::native(
            "qualified hexproof requires its verified printed span",
        ));
    }
    let raw_slice: String = face
        .oracle_text
        .chars()
        .skip(start)
        .take(end - start)
        .collect();
    let clause = raw_slice
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_lowercase();
    let color = match clause.as_str() {
        "hexproof from white" => ManaColor::White,
        "hexproof from blue" => ManaColor::Blue,
        "hexproof from black" => ManaColor::Black,
        "hexproof from red" => ManaColor::Red,
        "hexproof from green" => ManaColor::Green,
        _ => {
            return Err(LoweringError::native(
                "unsupported or incomplete printed hexproof qualification",
            ));
        }
    };
    let coverage: BTreeSet<&str> = ability
        .coverage
        .iter()
        .map(String::as_str)
        .filter(|tag| *tag != "generated_oracle_ir" && *tag != "activated_ability")
        .collect();
    if coverage.len() != 1 || !coverage.contains(clause.as_str()) {
        return Err(LoweringError::native(
            "unsupported or incomplete printed hexproof qualification",
        ));
    }
    build_envelope(
        ctx,
        source_object_recipient(),
        Modifier {
            power: 0,
            toughness: 0,
            keywords: Vec::new(),
        },
        None,
        None,
        Vec::new(),
        None,
        vec![color],
    )
    .map(Some)
}

/// Lower `ability.static.query-characteristic-modifier.v1` on a creature source.
pub fn lower_self_query_characteristic_modifier(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 3 || ability.event != EVENT_CONTINUOUS {
        return Ok(None);
    }
    let has_handler = ability
        .handlers
        .iter()
        .any(|h| h.get("handler_id").and_then(Value::as_str) == Some(HANDLER_SELF_QUERY_MODIFIER));
    if !has_handler {
        return Ok(None);
    }
    require_static_shell(ability, EVENT_CONTINUOUS)?;
    if ability.handlers.len() != 1 {
        return Err(LoweringError::native(
            "self query characteristic modifier requires a single handler",
        ));
    }
    let map = require_handler(
        &ability.handlers[0],
        HANDLER_SELF_QUERY_MODIFIER,
        1,
        EVENT_CONTINUOUS,
        &["event", "fragment", "handler_id", "schema_version"],
    )?;
    require_capabilities(ability, &[CAP_QUERY_COUNT_MODIFIER])?;
    let fragment = has_exact_keys(
        &map["fragment"],
        &["kind", "value"],
        "unsupported self query characteristic modifier fragment",
    )?;
    if exact_str(&fragment["kind"], "fragment.kind")? != "query_characteristic_modifier" {
        return Err(LoweringError::native(
            "unsupported self query characteristic modifier fragment",
        ));
    }
    let value = has_exact_keys(
        &fragment["value"],
        QUERY_MODIFIER_V1_KEYS,
        "unsupported self query characteristic modifier schema version or fields",
    )?;
    if !is_version_one(&value["schema_version"]) {
        return Err(LoweringError::native(
            "unsupported self query characteristic modifier schema version or fields",
        ));
    }
    let (types, _subtypes) = source_face_types(ctx)?;
    if !types.iter().any(|t| t == "creature") {
        return Err(LoweringError::native(
            "self query characteristic modifier requires a creature source",
        ));
    }
    let calculation = exact_str(&value["calculation"], "calculation")?;
    let minimum_count = exact_i32(&value["minimum_count"], "minimum_count")?;
    let power = exact_i32(&value["power"], "power")?;
    let toughness = exact_i32(&value["toughness"], "toughness")?;
    if minimum_count < 0 {
        return Err(LoweringError::native(
            "self query characteristic modifier carries out-of-range numeric operands",
        ));
    }
    let quantity = lower_public_query(&value["quantity"], ctx.schema_version)?;
    if quantity.predicate.power.is_some() {
        return Err(LoweringError::native(
            "self query characteristic modifier cannot recurse through completed P/T",
        ));
    }
    let keywords = lower_modifier_keywords(&value["add_abilities"], ctx.schema_version)?;
    let recipients = RecipientBinding::SourceObject {
        predicate: bare_creature_predicate(),
    };

    match calculation {
        "fixed_if_threshold" => {
            if minimum_count <= 0 {
                return Err(LoweringError::native(
                    "threshold self query modifier requires a positive minimum_count",
                ));
            }
            let condition = PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity,
                minimum: minimum_count,
            };
            let built = build_modifier(power, toughness, keywords, &[])?;
            build_envelope(
                ctx,
                recipients,
                built,
                Some(condition),
                None,
                Vec::new(),
                None,
                Vec::new(),
            )
            .map(Some)
        }
        "per_matching_object" => {
            if minimum_count != 0 || (power == 0 && toughness == 0) {
                return Err(LoweringError::native(
                    "per-object self query modifier requires zero threshold and nonzero stat delta",
                ));
            }
            let scaled = QuantityModifier {
                quantity,
                power_per: power,
                toughness_per: toughness,
            };
            build_envelope(
                ctx,
                recipients,
                Modifier {
                    power: 0,
                    toughness: 0,
                    keywords,
                },
                None,
                Some(scaled),
                Vec::new(),
                None,
                Vec::new(),
            )
            .map(Some)
        }
        other => Err(LoweringError::native(format!(
            "unsupported self query characteristic calculation {other:?}"
        ))),
    }
}

/// Dispatch continuous abilities for both `continuous` (printed protection, qualified hexproof,
/// self-query modifiers) and `characteristics.evaluate` (anthems, attached, paired, conditional,
/// chosen designation, unlimited hand size, and fail-closed diagnostics).
pub fn lower_continuous(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event == EVENT_CONTINUOUS {
        if let Some(kind) = lower_printed_protection(ctx, ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_printed_qualified_hexproof(ctx, ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_self_query_characteristic_modifier(ctx, ability)? {
            return Ok(Some(kind));
        }
        return Ok(None);
    }

    if ability.event != EVENT_EVALUATE {
        return Ok(None);
    }
    require_static_shell(ability, EVENT_EVALUATE)?;

    if ability.handlers.len() != 1 {
        if ability
            .handlers
            .iter()
            .any(|h| h.get("handler_id").and_then(Value::as_str) == Some(HANDLER_LEVELER_BANDS))
        {
            return lower_leveler_bands(ability).map(Some);
        }
        return lower_conditional_group(ctx, ability).map(Some);
    }

    let handler = &ability.handlers[0];
    let handler_obj = handler
        .as_object()
        .ok_or_else(|| LoweringError::native("unsupported continuous handler envelope"))?;
    if exact_str(&handler_obj.get("event").unwrap_or(&Value::Null), "handler.event")?
        != EVENT_EVALUATE
    {
        return Err(LoweringError::native(
            "unsupported continuous handler envelope",
        ));
    }
    let version = exact_u64(
        handler_obj.get("schema_version").unwrap_or(&Value::Null),
        "handler.schema_version",
    )?;
    let handler_id = exact_str(
        handler_obj.get("handler_id").unwrap_or(&Value::Null),
        "handler.handler_id",
    )?;

    match (handler_id, version) {
        (HANDLER_CONDITIONAL, 1) if ctx.schema_version >= 3 => {
            lower_conditional(ctx, ability, handler).map(Some)
        }
        (HANDLER_CONDITIONAL_V2, 2) if ctx.schema_version >= 6 => {
            lower_conditional_grant_v2(ctx, ability, handler).map(Some)
        }
        (HANDLER_CHOSEN_DESIGNATION, 1) if ctx.schema_version >= 5 => {
            lower_chosen_anthem(ctx, ability, handler).map(Some)
        }
        (HANDLER_UNLIMITED_HAND_SIZE, 1) if ctx.schema_version >= 5 => {
            lower_unlimited_hand_size(ability, handler).map(Some)
        }
        (HANDLER_LEVELER_BANDS, 1) => lower_leveler_bands(ability).map(Some),
        _ => {
            let map = has_exact_keys(
                handler,
                &["handler_id", "schema_version", "event", "condition", "modifier"],
                "unsupported continuous handler envelope",
            )?;
            match (handler_id, version) {
                (HANDLER_ANTHEM, 2) => lower_anthem(
                    ctx,
                    ability,
                    &map["condition"],
                    &map["modifier"],
                    RecipientKind::Battlefield,
                )
                .map(Some),
                (HANDLER_ATTACHED, 1) => {
                    if !is_attached_source(ctx)? {
                        return Err(LoweringError::native(
                            "unsupported attached characteristic descriptor or attachment form",
                        ));
                    }
                    lower_attached_like(
                        ctx,
                        ability,
                        map,
                        "source_attached_object",
                        &[CAP_ATTACHED_FIXED],
                        false,
                        true,
                        true,
                        true,
                    )
                    .map(Some)
                }
                (HANDLER_PAIRED, 1) => {
                    if ctx.schema_version < 6 {
                        return Err(LoweringError::native(
                            "unsupported paired characteristic grant",
                        ));
                    }
                    lower_attached_like(
                        ctx,
                        ability,
                        map,
                        "source_pair",
                        &[CAP_SOULBOND_GRANT, CAP_SOULBOND_PAIRING],
                        true,
                        false,
                        false,
                        false,
                    )
                    .map(Some)
                }
                (HANDLER_FIXED_QUERY_CHAR_GRANT, 1) | (HANDLER_KEYWORD_GRANT, 1)
                    if ctx.schema_version >= 5 =>
                {
                    lower_fixed_query_grant(ctx, ability, map, handler_id).map(Some)
                }
                (HANDLER_FIXED_QUERY_PROTECTION_GRANT, 2) if ctx.schema_version >= 4 => {
                    lower_fixed_query_grant(ctx, ability, map, handler_id).map(Some)
                }
                (HANDLER_FIXED_QUERY_ABILITY_GRANT, 1) => {
                    lower_fixed_query_granted_ability(ctx, ability, handler).map(Some)
                }
                _ => Err(LoweringError::native(
                    "unsupported continuous handler family or version",
                )),
            }
        }
    }
}
