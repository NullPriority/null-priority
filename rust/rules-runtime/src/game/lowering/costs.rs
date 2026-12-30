//! Lower exact additional casting operands, printed mana prices, kicker,
//! repeatable multikicker add-ons, and spell cost reductions.
//!
//! Directly reuses `crate::game::artifacts::*` with zero mirror structs.
//! Ported from `scripts/native_pack/costs.py` and the cost-modifier path in
//! `scripts/native_pack/cast_permissions.py`.

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use super::cast_permissions::{closed_carrier, overload_price};
use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_i32, exact_str, exact_u16,
    exact_u32, exact_u64, is_version_one,
};
use super::input::AbilityIR;
use super::predicates::lower_object_predicate;
use crate::game::artifacts::cost::{
    CostSlotId, CostSpec, KickerEntryCounterSpec, KickerEntryKeyword, ObjectCost, RepeatableAddon,
};
use crate::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate, PowerBound};
use crate::game::artifacts::quantity::{EffectiveStat, QueryDomain, QueryQuantity, QueryReduction};
use crate::game::artifacts::{AbilityKind, CardType, CastCostModifier, ManaCost};
use crate::game::state::Zone;

const SACRIFICE_CAPABILITY: &str = "casting.additional_cost.fixed_sacrifice";
const DISCARD_CAPABILITY: &str = "casting.additional_cost.zone_change.fixed_discard";
const SACRIFICE_COST_KIND: &str = "sacrifice";
const ZONE_CHANGE_COST_KIND: &str = "zone_change";
const DISCARD_ONE_COST: &str = "discard_one";

const KICKER_CAPABILITY_ID: &str = "casting.kicker.fixed_mana";
const KICKER_COST_HANDLER_ID: &str = "casting.kicker.fixed-mana.v1";
const KICKED_ENTRY_CAPABILITY_ID: &str = "replacement.kicker.fixed_entry";
const KICKED_ENTRY_HANDLER_ID: &str = "replacement.zone.kicked-entry.v1";

const MULTIKICKER_CAPABILITY: &str = "casting.multikicker.fixed_mana";
const MULTIKICKER_COST_HANDLER: &str = "casting.multikicker.fixed-mana.v1";

const FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID: &str = "casting.cost.modifier.fixed_query";
const FIXED_SPELL_COST_REDUCTION_EVENT: &str = "cast.cost.modify";
const FIXED_SPELL_COST_REDUCTION_HANDLER_ID: &str = "modification.cast-cost.fixed-query.v1";
const MINIMUM_SPELL_POWER_CAPABILITY: &str = "casting.cost.modifier.minimum_spell_power";

const SELF_SPELL_COST_REDUCTION_CAPABILITY_ID: &str = "casting.cost.self_public_reduction";
const SELF_SPELL_COST_REDUCTION_HANDLER_ID: &str = "modification.cast-cost.self-public.v1";
const PUBLIC_AGGREGATE_CAPABILITY: &str = "quantity_expression.public_characteristic_aggregate";

const DECLARED_AMOUNT_CAPABILITY: &str = "quantity_expression.declared_effect_amount";
const REQUIRES_COMPLETE_CARD_PROGRAM_FIELD: &str = "requires_complete_card_program";

const MANA_KEYS: [&str; 7] = ["GENERIC", "W", "U", "B", "R", "G", "C"];
const TWO_COLOR_HYBRIDS: [&str; 10] = [
    "W/U", "W/B", "U/B", "U/R", "B/R", "B/G", "R/G", "R/W", "G/W", "G/U",
];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn is_valid_instance_id(value: &str) -> bool {
    !value.is_empty()
        && value
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b':' | b'_' | b'-'))
}

fn is_canonical_ordinary_token(token: &str) -> bool {
    token == "0"
        || (!token.is_empty()
            && token.as_bytes()[0].is_ascii_digit()
            && token.as_bytes()[0] != b'0'
            && token.bytes().all(|byte| byte.is_ascii_digit()))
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

/// Parse one verified printed mana cost string into fixed `ManaCost` plus all
/// valid complex CR 107.4 symbols preserved verbatim in source order.
///
/// Handles ordinary (`{G}`, `{2}`, `{C}`), hybrid (`{G/W}`), twobrid (`{2/R}`,
/// `{C/G}`), Phyrexian (`{U/P}`, `{W/U/P}`), snow (`{S}`), and `{X}` symbols
/// without silently dropping or flattening complex symbols into generic mana.
///
/// Color array order matches `crate::game::artifacts::ManaColor`: `[W, U, B, R, G, C]`.
pub fn parse_printed_mana_cost(raw: Option<&str>) -> LoweringResult<(ManaCost, Vec<String>)> {
    let mut cost = ManaCost {
        generic: 0,
        colored: [0; 6],
    };
    let mut complex = Vec::new();
    let Some(raw_text) = raw else {
        return Ok((cost, complex));
    };
    // Preserve the land preflight sentinel for empty printed mana cost.
    if raw_text.is_empty() {
        return Ok((cost, complex));
    }
    if !raw_text.is_ascii() {
        return Err(LoweringError::native(format!(
            "malformed printed mana price {raw_text:?}: non-ASCII symbol"
        )));
    }
    if !raw_text.starts_with('{') || !raw_text.ends_with('}') {
        return Err(LoweringError::native(format!(
            "malformed printed mana price {raw_text:?}: expected consecutive braced mana symbols"
        )));
    }

    let mut rest = raw_text;
    while !rest.is_empty() {
        let after_open = rest.strip_prefix('{').ok_or_else(|| {
            LoweringError::native(format!(
                "malformed printed mana price {raw_text:?}: expected '{{'"
            ))
        })?;
        let (symbol_raw, after_close) = after_open.split_once('}').ok_or_else(|| {
            LoweringError::native(format!(
                "malformed printed mana price {raw_text:?}: unclosed '{{'"
            ))
        })?;
        if symbol_raw.is_empty() || symbol_raw.contains('{') {
            return Err(LoweringError::native(format!(
                "malformed printed mana price {raw_text:?}: invalid symbol delimiters"
            )));
        }
        let token = symbol_raw.to_ascii_uppercase();
        match token.as_str() {
            "W" => {
                cost.colored[0] = cost.colored[0].checked_add(1).ok_or_else(|| {
                    LoweringError::native(format!("mana count overflow in {raw_text:?}"))
                })?;
            }
            "U" => {
                cost.colored[1] = cost.colored[1].checked_add(1).ok_or_else(|| {
                    LoweringError::native(format!("mana count overflow in {raw_text:?}"))
                })?;
            }
            "B" => {
                cost.colored[2] = cost.colored[2].checked_add(1).ok_or_else(|| {
                    LoweringError::native(format!("mana count overflow in {raw_text:?}"))
                })?;
            }
            "R" => {
                cost.colored[3] = cost.colored[3].checked_add(1).ok_or_else(|| {
                    LoweringError::native(format!("mana count overflow in {raw_text:?}"))
                })?;
            }
            "G" => {
                cost.colored[4] = cost.colored[4].checked_add(1).ok_or_else(|| {
                    LoweringError::native(format!("mana count overflow in {raw_text:?}"))
                })?;
            }
            "C" => {
                cost.colored[5] = cost.colored[5].checked_add(1).ok_or_else(|| {
                    LoweringError::native(format!("mana count overflow in {raw_text:?}"))
                })?;
            }
            other if is_canonical_ordinary_token(other) => {
                let amount: u16 = other.parse().map_err(|_| {
                    LoweringError::native(format!("generic mana overflow in {raw_text:?}"))
                })?;
                cost.generic = cost.generic.checked_add(amount).ok_or_else(|| {
                    LoweringError::native(format!("generic mana overflow in {raw_text:?}"))
                })?;
            }
            other if is_valid_complex_symbol(other) => {
                complex.push(token);
            }
            _ => {
                return Err(LoweringError::native(format!(
                    "malformed printed mana price {raw_text:?}: invalid printed mana symbol {symbol_raw:?}"
                )));
            }
        }
        rest = after_close;
    }

    Ok((cost, complex))
}

/// Validate and normalize one bounded ordinary mana vector JSON object to `ManaCost`.
pub fn checked_mana_vector(raw: &Value, allow_zero: bool, label: &str) -> LoweringResult<ManaCost> {
    let map = raw.as_object().ok_or_else(|| {
        let qualifier = if allow_zero { "nonnegative" } else { "positive" };
        LoweringError::native(format!(
            "{label} requires one {qualifier} bounded ordinary mana vector"
        ))
    })?;
    if !has_exact_keys(map, &MANA_KEYS) {
        let qualifier = if allow_zero { "nonnegative" } else { "positive" };
        return Err(LoweringError::native(format!(
            "{label} requires one {qualifier} bounded ordinary mana vector"
        )));
    }
    let generic = exact_u16(&map["GENERIC"], label)?;
    let colored = [
        exact_u16(&map["W"], label)?,
        exact_u16(&map["U"], label)?,
        exact_u16(&map["B"], label)?,
        exact_u16(&map["R"], label)?,
        exact_u16(&map["G"], label)?,
        exact_u16(&map["C"], label)?,
    ];
    if !allow_zero && generic == 0 && colored == [0; 6] {
        return Err(LoweringError::native(format!(
            "{label} requires one positive bounded ordinary mana vector"
        )));
    }
    Ok(ManaCost { generic, colored })
}

fn require_matching_ordinary_cost_text(
    cost_text: &str,
    expected: ManaCost,
    label: &str,
) -> LoweringResult<()> {
    let (parsed, complex) = parse_printed_mana_cost(Some(cost_text))?;
    if !complex.is_empty() || parsed != expected {
        return Err(LoweringError::native(format!(
            "{label} mana vector does not match its cost text {cost_text:?}"
        )));
    }
    Ok(())
}

fn validate_complete_card_carrier(
    descriptor: &Map<String, Value>,
    expected_keys: &[&str],
    handler_id: &str,
    event: &str,
    label: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(descriptor, expected_keys)
        || exact_str(&descriptor["handler_id"], label)? != handler_id
        || !is_version_one(&descriptor["schema_version"])
        || exact_str(&descriptor["event"], label)? != event
        || !exact_bool(&descriptor[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD], label)?
    {
        return Err(LoweringError::native(format!(
            "{label} requires a closed complete-card v1 carrier"
        )));
    }
    Ok(())
}

fn validate_ab_line_identity<'a>(
    spec: &'a Map<String, Value>,
    label: &str,
) -> LoweringResult<(u64, &'a str)> {
    let line_index = exact_u64(&spec["line_index"], label)?;
    let ability_id = exact_str(&spec["ability_id"], label)?;
    let expected_id = format!(
        "ab{}",
        line_index
            .checked_add(1)
            .ok_or_else(|| LoweringError::native(format!("{label} line_index overflow")))?
    );
    if ability_id != expected_id {
        return Err(LoweringError::native(format!(
            "{label} ability ID does not match its source line"
        )));
    }
    let oracle_line = exact_str(&spec["oracle_line"], label)?;
    if oracle_line.is_empty() {
        return Err(LoweringError::native(format!(
            "{label} Oracle line is required"
        )));
    }
    Ok((line_index, oracle_line))
}

/// Validate one attached-to-the-card ordinary fixed-mana kicker carrier.
pub fn ordinary_kicker(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<ManaCost>> {
    if ctx.schema_version < 4 || ability.event != "cast.cost" || ability.active_zone != "all" {
        return Ok(None);
    }
    let Some(descriptor) = closed_carrier(
        ability,
        &[KICKER_COST_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &[KICKER_CAPABILITY_ID],
    )?
    else {
        return Ok(None);
    };
    validate_complete_card_carrier(
        descriptor,
        &[
            "handler_id",
            "schema_version",
            "event",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "kicker",
        ],
        KICKER_COST_HANDLER_ID,
        "cast.cost",
        "Native kicker",
    )?;
    let spec = descriptor["kicker"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Kicker descriptor must be an object"))?;
    if !has_exact_keys(
        spec,
        &[
            "schema_version",
            "ability_id",
            "line_index",
            "oracle_line",
            "cost_text",
            "mana_cost",
        ],
    ) {
        return Err(LoweringError::native(
            "fixed-mana Kicker descriptor has unexpected or missing fields",
        ));
    }
    if !is_version_one(&spec["schema_version"]) {
        return Err(LoweringError::native(
            "Native kicker requires schema_version 1",
        ));
    }
    validate_ab_line_identity(spec, "Native kicker")?;
    let cost_text = exact_str(&spec["cost_text"], "Native kicker cost_text")?;
    let mana = checked_mana_vector(&spec["mana_cost"], false, "Native kicker")?;
    require_matching_ordinary_cost_text(cost_text, mana, "Native kicker")?;
    Ok(Some(mana))
}

struct VerifiedAddon<'a> {
    instance_id: &'a str,
    addon: RepeatableAddon,
}

fn verified_repeatable_addon<'a>(
    ctx: &LoweringContext<'_>,
    ability: &'a AbilityIR,
) -> LoweringResult<Option<VerifiedAddon<'a>>> {
    if ctx.schema_version < 6 || ability.event != "cast.cost" || ability.active_zone != "all" {
        return Ok(None);
    }
    let Some(descriptor) = closed_carrier(
        ability,
        &[MULTIKICKER_COST_HANDLER],
        Some("cast.cost"),
        Some("all"),
        &[MULTIKICKER_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    validate_complete_card_carrier(
        descriptor,
        &[
            "handler_id",
            "schema_version",
            "event",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "multikicker",
        ],
        MULTIKICKER_COST_HANDLER,
        "cast.cost",
        "Native multikicker",
    )?;
    let declared = descriptor["multikicker"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Multikicker descriptor must be an object"))?;
    if !has_exact_keys(declared, &["schema_version", "instance_id", "requirements"]) {
        return Err(LoweringError::native(
            "Repeated additional mana cost fields are malformed",
        ));
    }
    if !is_version_one(&declared["schema_version"]) {
        return Err(LoweringError::native(
            "Native multikicker requires schema_version 1",
        ));
    }
    let instance_id = exact_str(&declared["instance_id"], "Native multikicker instance_id")?;
    if !is_valid_instance_id(instance_id) {
        return Err(LoweringError::native(
            "Native multikicker instance_id is malformed",
        ));
    }
    let mana = checked_mana_vector(&declared["requirements"], false, "Native multikicker")?;
    Ok(Some(VerifiedAddon {
        instance_id,
        addon: RepeatableAddon {
            slot: CostSlotId(0),
            mana,
        },
    }))
}

/// Validate one attached fixed-mana Multikicker cast-cost carrier.
pub fn repeatable_addon(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<RepeatableAddon>> {
    Ok(verified_repeatable_addon(ctx, ability)?.map(|binding| binding.addon))
}

fn verified_repeatable_addons(ctx: &LoweringContext<'_>) -> LoweringResult<Vec<RepeatableAddon>> {
    if ctx.schema_version < 6 {
        return Ok(Vec::new());
    }
    let mut addons = Vec::new();
    let mut seen_ids = BTreeSet::new();
    for source in &ctx.program.abilities {
        if !ctx.is_current_face(source) {
            continue;
        }
        let Some(binding) = verified_repeatable_addon(ctx, source)? else {
            continue;
        };
        if ctx.face.is_none() || ctx.record.layout != "normal" || !ctx.record.faces.is_empty() {
            return Err(LoweringError::native(
                "Native multikicker requires a single normal verified face",
            ));
        }
        if !seen_ids.insert(binding.instance_id) || !addons.is_empty() {
            return Err(LoweringError::native(
                "Native price admits at most one repeatable multikicker add-on",
            ));
        }
        addons.push(binding.addon);
    }
    Ok(addons)
}

/// Validate one kicked self-entry +1/+1 counter replacement carrier.
pub fn lower_kicker_entry(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<KickerEntryCounterSpec>> {
    if ctx.schema_version < 6 || ability.event != "zone.change" || ability.active_zone != "all" {
        return Ok(None);
    }
    let Some(descriptor) = closed_carrier(
        ability,
        &[KICKED_ENTRY_HANDLER_ID],
        Some("zone.change"),
        Some("all"),
        &[KICKED_ENTRY_CAPABILITY_ID],
    )?
    else {
        return Ok(None);
    };
    if ctx.face.is_none() || !ctx.is_current_face(ability) {
        return Err(LoweringError::native(
            "Native kicked entry lacks its verified source face",
        ));
    }
    if !has_exact_keys(descriptor, &["handler_id", "schema_version", "event", "entry"])
        || exact_str(&descriptor["handler_id"], "Native kicked entry")? != KICKED_ENTRY_HANDLER_ID
        || !is_version_one(&descriptor["schema_version"])
        || exact_str(&descriptor["event"], "Native kicked entry")? != "zone.change"
    {
        return Err(LoweringError::native(
            "Native kicked entry requires a closed v1 carrier",
        ));
    }
    let entry = descriptor["entry"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Kicked-entry descriptor must be an object"))?;
    if !has_exact_keys(entry, &["schema_version", "counter_amount", "keyword"])
        || !is_version_one(&entry["schema_version"])
    {
        return Err(LoweringError::native(
            "Kicked-entry descriptor has invalid schema fields",
        ));
    }
    let counter_amount = exact_u32(&entry["counter_amount"], "Native kicked entry counter_amount")?;
    let keyword = match &entry["keyword"] {
        Value::Null => None,
        raw => match exact_str(raw, "Native kicked entry keyword")? {
            "flying" => Some(KickerEntryKeyword::Flying),
            "first strike" => Some(KickerEntryKeyword::FirstStrike),
            "haste" => Some(KickerEntryKeyword::Haste),
            "trample" => Some(KickerEntryKeyword::Trample),
            _ => {
                return Err(LoweringError::native(
                    "Native kicked entry counter or keyword is outside the closed family",
                ));
            }
        },
    };
    let spec = KickerEntryCounterSpec {
        counter_amount,
        keyword,
    };
    spec.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;

    let mut kicker_count = 0usize;
    for source in &ctx.program.abilities {
        if ctx.is_current_face(source) && ordinary_kicker(ctx, source)?.is_some() {
            kicker_count += 1;
        }
    }
    if kicker_count != 1 {
        return Err(LoweringError::native(
            "Native kicked entry requires one unique ordinary kicker carrier on the same face",
        ));
    }
    Ok(Some(spec))
}

fn lower_sacrifice_cost(descriptor: &Map<String, Value>) -> LoweringResult<ObjectCost> {
    if !has_exact_keys(
        descriptor,
        &["schema_version", "kind", "count", "choice_field", "predicate"],
    ) || !is_version_one(&descriptor["schema_version"])
        || exact_str(&descriptor["kind"], "sacrifice cost")? != SACRIFICE_COST_KIND
        || exact_u64(&descriptor["count"], "sacrifice cost count")? != 1
        || exact_str(&descriptor["choice_field"], "sacrifice cost choice_field")?
            != "sacrifice_cards"
    {
        return Err(LoweringError::native(
            "Native sacrifice price requires one controlled creature",
        ));
    }
    let raw_pred = descriptor["predicate"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Sacrifice additional-cost predicate is malformed"))?;
    let zones = raw_pred
        .get("zones")
        .and_then(Value::as_array)
        .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("battlefield"));
    let controller = raw_pred.get("controller").and_then(Value::as_str);
    let types_any = raw_pred
        .get("types_any")
        .and_then(Value::as_array)
        .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("creature"));
    let known = raw_pred.get("known_to_actor").and_then(Value::as_bool);
    if zones.is_none()
        || controller != Some("$actor")
        || types_any.is_none()
        || known != Some(true)
        || !other_query_fields_are_default(
            raw_pred,
            &["zones", "controller", "types_any", "known_to_actor"],
        )
    {
        return Err(LoweringError::native(
            "Native sacrifice price requires one controlled creature",
        ));
    }
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        types_any: vec![CardType::Creature],
        ..ObjectPredicate::default()
    };
    Ok(ObjectCost::Sacrifice { predicate })
}

fn lower_discard_cost(descriptor: &Map<String, Value>) -> LoweringResult<ObjectCost> {
    if !has_exact_keys(
        descriptor,
        &[
            "schema_version",
            "kind",
            "operation",
            "count",
            "choice_field",
            "predicate",
        ],
    ) || !is_version_one(&descriptor["schema_version"])
        || exact_str(&descriptor["kind"], "discard cost")? != ZONE_CHANGE_COST_KIND
        || exact_str(&descriptor["operation"], "discard cost operation")? != DISCARD_ONE_COST
        || exact_u64(&descriptor["count"], "discard cost count")? != 1
        || exact_str(&descriptor["choice_field"], "discard cost choice_field")? != "discard_cards"
    {
        return Err(LoweringError::native(
            "Native discard price requires one other card in the payer's hand",
        ));
    }
    let raw_pred = descriptor["predicate"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Discard additional-cost predicate is malformed"))?;
    let zones = raw_pred
        .get("zones")
        .and_then(Value::as_array)
        .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("hand"));
    let owner = raw_pred.get("owner").and_then(Value::as_str);
    let known = raw_pred.get("known_to_actor").and_then(Value::as_bool);
    if zones.is_none()
        || owner != Some("$actor")
        || known != Some(true)
        || !other_query_fields_are_default(raw_pred, &["zones", "owner", "known_to_actor"])
    {
        return Err(LoweringError::native(
            "Native discard price requires one other card in the payer's hand",
        ));
    }
    Ok(ObjectCost::Discard)
}

fn other_query_fields_are_default(map: &Map<String, Value>, allowed_non_default: &[&str]) -> bool {
    map.iter().all(|(key, value)| {
        if allowed_non_default.contains(&key.as_str()) || key == "_serialization_version" {
            return true;
        }
        match key.as_str() {
            "include_phased_out" | "controlled_by_nonowner" => value.as_bool() == Some(false),
            _ => value.is_null() || value.as_array().is_some_and(Vec::is_empty),
        }
    })
}

fn printed_x_units(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    complex_symbols: &[String],
) -> LoweringResult<u16> {
    if !complex_symbols.iter().any(|s| s == "X") {
        return Ok(0);
    }
    let has_count_parameter = ability
        .target_schema
        .as_ref()
        .and_then(Value::as_object)
        .is_some_and(|obj| obj.contains_key("count_parameter"));
    if ctx.schema_version < 4
        || complex_symbols != ["X"]
        || ability.event != "resolve"
        || ability.active_zone != "stack"
        || !ability.has_capability(DECLARED_AMOUNT_CAPABILITY)
        || has_count_parameter
    {
        return Err(LoweringError::native(
            "Printed X lacks a closed native amount and fixed target shape",
        ));
    }
    Ok(1)
}

fn separate_fixed_resolution(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> bool {
    let Some(face) = ctx.face else {
        return false;
    };
    let has_count_parameter = ability
        .target_schema
        .as_ref()
        .and_then(Value::as_object)
        .is_some_and(|obj| obj.contains_key("count_parameter"));
    if ability.cost_schema.is_some()
        || ability.trust_level != "trusted"
        || ability.requires_arbiter
        || ability.has_capability(DECLARED_AMOUNT_CAPABILITY)
        || has_count_parameter
    {
        return false;
    }
    let Some(body) = ability.provenance.get("source_span").and_then(Value::as_object) else {
        return false;
    };
    let (Some(start), Some(end), Some(line)) = (
        body.get("start").and_then(Value::as_u64),
        body.get("end").and_then(Value::as_u64),
        body.get("line").and_then(Value::as_u64),
    ) else {
        return false;
    };
    let text_len = face.oracle_text.chars().count() as u64;
    if !(start < end && end <= text_len) {
        return false;
    }
    ctx.program.residuals.iter().any(|residual| {
        let Some(res) = residual.as_object() else {
            return false;
        };
        if res.get("kind").and_then(Value::as_str) != Some("trigger_effect")
            || res.get("material").and_then(Value::as_bool) != Some(true)
            || res.get("face_id").and_then(Value::as_str) != Some(face.face_id.as_str())
        {
            return false;
        }
        let Some(span) = res.get("span").and_then(Value::as_object) else {
            return false;
        };
        let (Some(sib_start), Some(sib_end), Some(sib_line)) = (
            span.get("start").and_then(Value::as_u64),
            span.get("end").and_then(Value::as_u64),
            span.get("line").and_then(Value::as_u64),
        ) else {
            return false;
        };
        sib_start < sib_end && sib_end <= start && sib_line > 0 && sib_line < line
    })
}

/// Return the supplemental `CostSpec` (kicker, repeatable multikicker add-ons,
/// printed X units, and sacrifice/discard object costs) for the actual trusted
/// stack spell program.
pub fn lower_spell_cost(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<CostSpec>> {
    let mut x_units = 0u16;
    let mut kicker: Option<ManaCost> = None;
    let mut addons: Vec<RepeatableAddon> = Vec::new();
    let mut objects: Vec<ObjectCost> = Vec::new();

    if ctx.schema_version >= 4 {
        if ability.event != "resolve" || ability.active_zone != "stack" {
            return Err(LoweringError::native(
                "Declared price requires the exact stack spell program",
            ));
        }
        let face = ctx.face.ok_or_else(|| {
            LoweringError::native("Declared price requires the verified source face")
        })?;
        if !ctx.is_current_face(ability) {
            return Err(LoweringError::native(
                "Declared price requires the verified source face",
            ));
        }
        let (_, complex_symbols) = parse_printed_mana_cost(face.mana_cost.as_deref())?;
        let mut kickers = Vec::new();
        for source in &ctx.program.abilities {
            if !ctx.is_current_face(source) {
                continue;
            }
            if let Some(term) = ordinary_kicker(ctx, source)? {
                kickers.push(term);
            }
        }
        addons = verified_repeatable_addons(ctx)?;
        if kickers.is_empty()
            && addons.is_empty()
            && complex_symbols == ["X"]
            && separate_fixed_resolution(ctx, ability)
        {
            return Ok(None);
        }
        x_units = printed_x_units(ctx, ability, &complex_symbols)?;
        if kickers.len() > 1
            || addons.len() > 1
            || (x_units > 0 && !kickers.is_empty())
            || (!kickers.is_empty() && !addons.is_empty())
        {
            return Err(LoweringError::native(
                "The native price admits one fixed kicker, one repeatable addon, or one printed X",
            ));
        }
        kicker = kickers.into_iter().next();
    }

    let Some(schema) = &ability.cost_schema else {
        if x_units == 0 && kicker.is_none() && addons.is_empty() {
            return Ok(None);
        }
        let spec = CostSpec {
            objects,
            x_units,
            kicker,
            addons,
        };
        spec.validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(Some(spec));
    };

    if ctx.schema_version >= 5
        && schema.as_object().is_some_and(|obj| obj.contains_key("overload"))
    {
        overload_price(ctx, ability)?;
        if x_units > 0 || kicker.is_some() || !addons.is_empty() {
            return Err(LoweringError::native(
                "The admitted Overload shape carries only its correlated alternate price",
            ));
        }
        return Ok(None);
    }

    let schema_obj = schema
        .as_object()
        .filter(|obj| has_exact_keys(obj, &["additional_costs"]))
        .ok_or_else(|| LoweringError::native("Unsupported additional spell price envelope"))?;
    if ctx.schema_version < 3
        || ability.event != "resolve"
        || ability.active_zone != "stack"
        || ability.trust_level != "trusted"
        || ability.requires_arbiter
    {
        return Err(LoweringError::native(
            "Unsupported additional spell price envelope",
        ));
    }
    let rows = schema_obj["additional_costs"]
        .as_array()
        .filter(|arr| arr.len() == 1)
        .ok_or_else(|| {
            LoweringError::native("Native additional prices require one exact object operand")
        })?;
    let descriptor = rows[0].as_object().ok_or_else(|| {
        LoweringError::native("Native additional prices require one exact object operand")
    })?;
    let kind = descriptor.get("kind").and_then(Value::as_str);
    let payment = match kind {
        Some(SACRIFICE_COST_KIND) if ability.has_capability(SACRIFICE_CAPABILITY) => {
            lower_sacrifice_cost(descriptor)?
        }
        Some(ZONE_CHANGE_COST_KIND) if ability.has_capability(DISCARD_CAPABILITY) => {
            lower_discard_cost(descriptor)?
        }
        _ => {
            return Err(LoweringError::native(
                "Additional price lacks its admitted kind and capability",
            ));
        }
    };
    objects.push(payment);

    let spec = CostSpec {
        objects,
        x_units,
        kicker,
        addons,
    };
    spec.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(spec))
}

fn lower_sum_stat_reduction(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<QueryQuantity> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("unrepresented public characteristic reduction"))?;
    if !has_exact_keys(
        map,
        &[
            "characteristic",
            "controller_relation",
            "query",
            "reduction",
            "schema_version",
        ],
    ) || !is_version_one(&map["schema_version"])
        || exact_str(&map["reduction"], "stat reduction")? != "sum"
        || exact_str(&map["controller_relation"], "stat reduction")? != "source_controller"
    {
        return Err(LoweringError::native(
            "unrepresented public characteristic reduction",
        ));
    }
    let stat = match exact_str(&map["characteristic"], "stat reduction characteristic")? {
        "power" => EffectiveStat::Power,
        "toughness" => EffectiveStat::Toughness,
        _ => {
            return Err(LoweringError::native(
                "unrepresented public characteristic reduction",
            ));
        }
    };
    let query_val = fold_singleton_subtypes_all(&map["query"])?;
    let predicate = lower_object_predicate(
        &query_val,
        &[Zone::Battlefield],
        ControllerRelation::ContextController,
        false,
        schema_version,
        false,
        false,
    )?;
    if !predicate.types_all.contains(&CardType::Creature)
        && predicate.types_any.as_slice() != [CardType::Creature]
    {
        return Err(LoweringError::native(
            "stat reduction requires a creature collection",
        ));
    }
    Ok(QueryQuantity {
        domain: QueryDomain::Battlefield,
        predicate,
        reduction: QueryReduction::Sum(stat),
    })
}

fn fold_singleton_subtypes_all(raw: &Value) -> LoweringResult<Value> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("quantity requires a canonical object query"))?;
    let Some(subtypes_all) = map.get("subtypes_all").and_then(Value::as_array) else {
        return Ok(raw.clone());
    };
    if subtypes_all.is_empty() {
        return Ok(raw.clone());
    }
    let has_subtypes_any = map
        .get("subtypes_any")
        .and_then(Value::as_array)
        .is_some_and(|values| !values.is_empty());
    if subtypes_all.len() != 1 || has_subtypes_any {
        return Err(LoweringError::native(
            "public quantity supports a singleton required subtype or a subtype union",
        ));
    }
    let mut owned = map.clone();
    owned.insert("subtypes_any".to_string(), Value::Array(subtypes_all.clone()));
    owned.insert("subtypes_all".to_string(), Value::Array(Vec::new()));
    Ok(Value::Object(owned))
}

fn lower_self_public_reduction(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if !has_exact_keys(handler, &["event", "handler_id", "reduction", "schema_version"])
        || exact_str(&handler["event"], "self cost reduction")? != FIXED_SPELL_COST_REDUCTION_EVENT
        || !is_version_one(&handler["schema_version"])
    {
        return Err(LoweringError::native(
            "only one declared public count price term is represented",
        ));
    }
    let reduction = handler["reduction"]
        .as_object()
        .filter(|obj| has_exact_keys(obj, &["schema_version", "terms"]) && is_version_one(&obj["schema_version"]))
        .ok_or_else(|| {
            LoweringError::native("only one declared public count price term is represented")
        })?;
    let terms = reduction["terms"]
        .as_array()
        .filter(|arr| arr.len() == 1)
        .ok_or_else(|| {
            LoweringError::native("only one declared public count price term is represented")
        })?;
    let term = terms[0]
        .as_object()
        .filter(|obj| {
            has_exact_keys(obj, &["metric", "reduction", "schema_version"])
                && is_version_one(&obj["schema_version"])
        })
        .ok_or_else(|| {
            LoweringError::native("only one declared public count price term is represented")
        })?;
    let per_map = term["reduction"].as_object().ok_or_else(|| {
        LoweringError::native("public price term must reduce one generic mana per object")
    })?;
    if !has_exact_keys(per_map, &["GENERIC"]) || !is_version_one(&per_map["GENERIC"]) {
        return Err(LoweringError::native(
            "public price term must reduce one generic mana per object",
        ));
    }
    let metric = term["metric"]
        .as_object()
        .ok_or_else(|| LoweringError::native("unsupported public cast price metric"))?;
    if metric.get("color").is_some_and(|v| !v.is_null())
        || metric.get("maximum").is_some_and(|v| !v.is_null())
        || metric.get("minimum").is_some_and(|v| !v.is_null())
        || metric.get("turn_fact").is_some_and(|v| !v.is_null())
        || metric.get("require_all").and_then(Value::as_bool) != Some(false)
    {
        return Err(LoweringError::native("unsupported public cast price metric"));
    }

    let kind = exact_str(
        metric
            .get("kind")
            .ok_or_else(|| LoweringError::native("unsupported public cast price metric"))?,
        "public cast price metric kind",
    )?;
    let quantity = if kind == "object_count"
        && has_exact_keys(
            metric,
            &[
                "color",
                "kind",
                "maximum",
                "minimum",
                "queries",
                "require_all",
                "schema_version",
                "turn_fact",
            ],
        )
        && is_version_one(&metric["schema_version"])
    {
        let queries = metric["queries"]
            .as_array()
            .filter(|arr| arr.len() == 1)
            .ok_or_else(|| {
                LoweringError::native("public count price requires its exact cast query")
            })?;
        let raw_count = queries[0].as_object().ok_or_else(|| {
            LoweringError::native("public count price requires its exact cast query")
        })?;
        if !has_exact_keys(raw_count, &["query", "schema_version", "scope"])
            || !is_version_one(&raw_count["schema_version"])
        {
            return Err(LoweringError::native(
                "public count price requires its exact cast query",
            ));
        }
        let scope = exact_str(&raw_count["scope"], "public count price scope")?;
        let controller = match scope {
            "all_zones" => ControllerRelation::Any,
            "controller_zone" => ControllerRelation::ContextController,
            _ => {
                return Err(LoweringError::native(
                    "public count price needs an exact supported battlefield scope",
                ));
            }
        };
        let query_val = fold_singleton_subtypes_all(&raw_count["query"])?;
        let predicate = lower_object_predicate(
            &query_val,
            &[Zone::Battlefield],
            controller,
            false,
            ctx.schema_version,
            false,
            false,
        )?;
        if predicate.power.is_some() {
            return Err(LoweringError::native(
                "public count price needs earlier battlefield facts",
            ));
        }
        QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate,
            reduction: QueryReduction::Count,
        }
    } else if ctx.schema_version >= 4
        && kind == "public_characteristic_aggregate"
        && has_exact_keys(
            metric,
            &[
                "aggregate",
                "color",
                "counter_name",
                "kind",
                "maximum",
                "minimum",
                "queries",
                "require_all",
                "schema_version",
                "turn_fact",
            ],
        )
        && exact_u32(&metric["schema_version"], "aggregate metric schema_version")? == 3
        && metric["counter_name"].is_null()
        && metric["queries"].as_array().is_some_and(Vec::is_empty)
        && ability.has_capability(PUBLIC_AGGREGATE_CAPABILITY)
    {
        lower_sum_stat_reduction(&metric["aggregate"], ctx.schema_version)?
    } else {
        return Err(LoweringError::native("unsupported public cast price metric"));
    };

    let modifier = CastCostModifier {
        predicate: ObjectPredicate {
            zones: vec![Zone::Stack],
            ..ObjectPredicate::default()
        },
        generic_reduction: 1,
        quantity: Some(quantity),
        applies_to_self: true,
    };
    modifier
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::CastCost { modifier })
}

fn is_creature_only_stack_query(raw: &Value) -> bool {
    let Some(map) = raw.as_object() else {
        return false;
    };
    let types_all = map
        .get("types_all")
        .and_then(Value::as_array)
        .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("creature"));
    types_all.is_some() && other_query_fields_are_default(map, &["types_all"])
}

fn is_empty_value_or_array(value: Option<&Value>) -> bool {
    match value {
        None | Some(Value::Null) => true,
        Some(Value::Array(items)) => items.is_empty(),
        _ => false,
    }
}

/// Unified entry point for self-public count reductions and fixed-query spell
/// cost reductions (`cast.cost.modify`).
pub fn lower_cost_modifier(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 3 || ability.event != FIXED_SPELL_COST_REDUCTION_EVENT {
        return Ok(None);
    }
    if ability
        .handlers
        .iter()
        .any(|row| row.get("handler_id").and_then(Value::as_str) == Some(SELF_SPELL_COST_REDUCTION_HANDLER_ID))
    {
        let Some(descriptor) = closed_carrier(
            ability,
            &[SELF_SPELL_COST_REDUCTION_HANDLER_ID],
            Some(FIXED_SPELL_COST_REDUCTION_EVENT),
            Some("all"),
            &[SELF_SPELL_COST_REDUCTION_CAPABILITY_ID],
        )?
        else {
            return Ok(None);
        };
        return lower_self_public_reduction(ctx, ability, descriptor).map(Some);
    }

    let Some(descriptor) = closed_carrier(
        ability,
        &[FIXED_SPELL_COST_REDUCTION_HANDLER_ID],
        Some(FIXED_SPELL_COST_REDUCTION_EVENT),
        Some("battlefield"),
        &[FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID],
    )?
    else {
        return Ok(None);
    };
    if descriptor.get("schema_version").and_then(Value::as_u64) != Some(3) {
        return Ok(None);
    }
    if !has_exact_keys(descriptor, &["handler_id", "schema_version", "event", "modifier"]) {
        return Err(LoweringError::native(
            "invalid typed fixed spell price modifier",
        ));
    }
    let modifier_map = descriptor["modifier"]
        .as_object()
        .ok_or_else(|| LoweringError::native("invalid typed fixed spell price modifier"))?;

    let affected_controller = modifier_map
        .get("affected_controller")
        .and_then(Value::as_str);
    let ordinal = modifier_map.get("ordinal").and_then(Value::as_str);
    let turn_relation = modifier_map.get("turn_relation").and_then(Value::as_str);
    let requires_x_cost = modifier_map
        .get("requires_x_cost")
        .and_then(Value::as_bool)
        .unwrap_or(false);
    if affected_controller != Some("source_controller")
        || ordinal != Some("any")
        || turn_relation != Some("any")
        || !is_empty_value_or_array(modifier_map.get("cast_origin_zones"))
        || !is_empty_value_or_array(modifier_map.get("excluded_cast_origin_zones"))
        || modifier_map.get("multiplier").is_some_and(|v| !v.is_null())
        || modifier_map
            .get("minimum_mana_value")
            .is_some_and(|v| !v.is_null())
        || modifier_map
            .get("maximum_mana_value")
            .is_some_and(|v| !v.is_null())
        || modifier_map
            .get("spell_qualification")
            .is_some_and(|v| !v.is_null())
        || requires_x_cost
    {
        return Err(LoweringError::native(
            "fixed spell reduction has unrepresented ordinal, origin, union or price terms",
        ));
    }

    let predicates_any = modifier_map
        .get("predicates_any")
        .and_then(Value::as_array)
        .filter(|arr| arr.len() == 1)
        .ok_or_else(|| {
            LoweringError::native(
                "fixed spell reduction has unrepresented ordinal, origin, union or price terms",
            )
        })?;
    let mana_adjustment = modifier_map
        .get("mana_adjustment")
        .and_then(Value::as_array)
        .filter(|arr| arr.len() == 1)
        .ok_or_else(|| {
            LoweringError::native(
                "fixed spell reduction has unrepresented ordinal, origin, union or price terms",
            )
        })?;

    let (symbol, adjustment) = match mana_adjustment[0].as_array() {
        Some(pair) if pair.len() == 2 => {
            let sym = exact_str(&pair[0], "mana adjustment symbol")?;
            let adj = exact_i32(&pair[1], "mana adjustment amount")?;
            (sym, adj)
        }
        _ => {
            if let Some(obj) = mana_adjustment[0].as_object() {
                if obj.len() != 1 {
                    return Err(LoweringError::native(
                        "only fixed generic spell discounts are admitted",
                    ));
                }
                let (key, val) = obj.iter().next().expect("checked len == 1");
                (key.as_str(), exact_i32(val, "mana adjustment amount")?)
            } else {
                return Err(LoweringError::native(
                    "only fixed generic spell discounts are admitted",
                ));
            }
        }
    };
    if symbol != "GENERIC" || !(-65535..0).contains(&adjustment) {
        return Err(LoweringError::native(
            "only fixed generic spell discounts are admitted",
        ));
    }
    let generic_reduction = (-adjustment) as u16;

    let query = &predicates_any[0];
    let mod_version = exact_u32(
        modifier_map
            .get("schema_version")
            .unwrap_or(&Value::Null),
        "fixed spell reduction schema_version",
    )?;
    let raw_power = modifier_map.get("minimum_spell_power").filter(|v| !v.is_null());
    let power_bound = if mod_version == 4 {
        let power_val = raw_power.ok_or_else(|| {
            LoweringError::native("unsupported fixed power-based cast reduction operands")
        })?;
        let power = exact_i32(power_val, "minimum_spell_power")?;
        if power < 0
            || !is_creature_only_stack_query(query)
            || !ability.has_capability(MINIMUM_SPELL_POWER_CAPABILITY)
        {
            return Err(LoweringError::native(
                "unsupported fixed power-based cast reduction operands",
            ));
        }
        Some(PowerBound::AtLeast(power))
    } else if mod_version == 2 && ctx.schema_version >= 5 && raw_power.is_none() {
        None
    } else {
        return Err(LoweringError::native(
            "unsupported fixed cast reduction modifier version",
        ));
    };

    let mut predicate = lower_object_predicate(
        query,
        &[Zone::Stack],
        ControllerRelation::Any,
        false,
        ctx.schema_version,
        false,
        false,
    )?;
    predicate.power = power_bound;

    let modifier = CastCostModifier {
        predicate,
        generic_reduction,
        quantity: None,
        applies_to_self: false,
    };
    modifier
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(AbilityKind::CastCost { modifier }))
}
