//! Lower exact additional casting operands, printed mana prices, kicker,
//! repeatable multikicker add-ons, Escape lifecycles, and spell cost reductions.
//!
//! Directly reuses `crate::game::artifacts::*` with zero mirror structs.
//! Ported from `scripts/native_pack/costs.py` and the cost-modifier path in
//! `scripts/native_pack/cast_permissions.py`.

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use super::cast_permissions::{
    REQUIRES_COMPLETE_CARD_PROGRAM_FIELD, closed_carrier, has_exact_keys, is_valid_instance_id,
    overload_price, validate_ab_line, validate_complete_card_carrier, verify_front_source_line,
};
use super::context::{
    LoweringContext, LoweringError, LoweringResult, card_type_from_name, exact_i32, exact_str,
    exact_u16, exact_u32, is_version_one, keyword_from_name, mana_color_from_symbol,
};
use super::input::AbilityIR;
use super::predicates::{lower_object_predicate, lower_object_predicate_ext};
use crate::game::artifacts::action_targets::AffectedSpellController;
use crate::game::artifacts::cost::{
    CostSlotId, CostSpec, ExtendedManaCost, KickerEntryCounterSpec, KickerEntryKeyword,
    ObjectCost, RepeatableAddon, parse_special_mana_symbol,
};
use crate::game::artifacts::object_predicate::{
    ControllerRelation, MAX_ANY_OF_BRANCHES, ManaValueFilter, ObjectPredicate, PowerBound,
};
use crate::game::artifacts::quantity::{EffectiveStat, QueryDomain, QueryQuantity, QueryReduction};
use crate::game::artifacts::selected_cost::{
    PayerAccess, SelectedCost, SelectedOperation, SourceRelation,
};
use crate::game::artifacts::{AbilityKind, CardType, CastCostModifier, Keyword, ManaColor, ManaCost};
use crate::game::state::Zone;

const SACRIFICE_CAPABILITY: &str = "casting.additional_cost.fixed_sacrifice";
const DISCARD_CAPABILITY: &str = "casting.additional_cost.zone_change.fixed_discard";
const EXILE_CAPABILITY: &str = "casting.additional_cost.zone_change.fixed_exile";
const RETURN_TO_OWNER_HAND_CAPABILITY: &str =
    "casting.additional_cost.zone_change.fixed_return_to_owner_hand";
const TAP_CAPABILITY: &str = "casting.additional_cost.fixed_tap";
const COLOR_TAP_CAPABILITY: &str = "casting.additional_cost.fixed_color_tap";
const FOUR_FLYING_TAP_CAPABILITY: &str = "casting.alternative_cost.white_and_four_flying_taps";
const LIFE_PAYMENT_CAPABILITY: &str = "casting.additional_cost.fixed_life_payment";

const SACRIFICE_COST_KIND: &str = "sacrifice";
const ZONE_CHANGE_COST_KIND: &str = "zone_change";
const TAP_COST_KIND: &str = "tap";
const TAP_ADDITIONAL_COST_KIND: &str = "fixed_tap";
const LIFE_PAYMENT_COST_KIND: &str = "fixed_life_payment";
const COUNTER_PLACEMENT_COST_KIND: &str = "counter_placement";
const FIXED_MANA_PAYMENT_COST_KIND: &str = "fixed_mana_payment";
const SACRIFICE_ONE_COST: &str = "sacrifice_one";
const DISCARD_ONE_COST: &str = "discard_one";
const EXILE_ONE_FROM_GRAVEYARD_COST: &str = "exile_one_from_graveyard";
const EXILE_ONE_FROM_HAND_COST: &str = "exile_one_from_hand";
const EXILE_ONE_FROM_BATTLEFIELD_COST: &str = "exile_one_from_battlefield";
const RETURN_ONE_TO_OWNER_HAND_COST: &str = "return_one_to_owner_hand";

const KICKER_CAPABILITY_ID: &str = "casting.kicker.fixed_mana";
const KICKER_COST_HANDLER_ID: &str = "casting.kicker.fixed-mana.v1";
const NONMANA_KICKER_HANDLER_ID: &str = "casting.kicker.fixed-nonmana.v1";
const KICKED_ENTRY_CAPABILITY_ID: &str = "replacement.kicker.fixed_entry";
const KICKED_ENTRY_HANDLER_ID: &str = "replacement.zone.kicked-entry.v1";

const MULTIKICKER_CAPABILITY: &str = "casting.multikicker.fixed_mana";
pub(super) const MULTIKICKER_COST_HANDLER: &str = "casting.multikicker.fixed-mana.v1";

const FIXED_CAST_LIFECYCLE_HANDLER_ID: &str = "casting.lifecycle.fixed-public.v1";
const FIXED_CAST_LIFECYCLE_CAPABILITY_ID: &str = "casting.lifecycle.fixed_public";
const FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID: &str = "casting.lifecycle.fixed_zone_cast";

const FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID: &str = "casting.cost.modifier.fixed_query";
const FIXED_SPELL_COST_REDUCTION_EVENT: &str = "cast.cost.modify";
const FIXED_SPELL_COST_REDUCTION_HANDLER_ID: &str = "modification.cast-cost.fixed-query.v1";
const CONDITIONAL_SPELL_COST_HANDLER_ID: &str = "modification.cast-cost.public-state.v1";
const CHOSEN_TYPE_CAST_COST_HANDLER_ID: &str = "modification.cast-cost.chosen-creature-type.v1";
const MINIMUM_SPELL_POWER_CAPABILITY: &str = "casting.cost.modifier.minimum_spell_power";

const SPELL_MANA_FLOOR_HANDLER_ID: &str = "modification.cast-cost.untapped-mana-floor.v1";
const SPELL_MANA_FLOOR_CAPABILITY: &str = "casting.cost.minimum_mana.untapped_source";

const SELF_SPELL_COST_REDUCTION_CAPABILITY_ID: &str = "casting.cost.self_public_reduction";
const SELF_SPELL_COST_REDUCTION_HANDLER_ID: &str = "modification.cast-cost.self-public.v1";
const PUBLIC_AGGREGATE_CAPABILITY: &str = "quantity_expression.public_characteristic_aggregate";

const DECLARED_AMOUNT_CAPABILITY: &str = "quantity_expression.declared_effect_amount";

const MANA_KEYS: [&str; 7] = ["GENERIC", "W", "U", "B", "R", "G", "C"];
const TWO_COLOR_HYBRIDS: [&str; 10] = [
    "W/U", "W/B", "U/B", "U/R", "B/R", "B/G", "R/G", "R/W", "G/W", "G/U",
];

// ---------------------------------------------------------------------------
// Shared mana-cost and query helpers (reused by `cast_permissions.rs`)
// ---------------------------------------------------------------------------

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
        let qualifier = if allow_zero {
            "nonnegative"
        } else {
            "positive"
        };
        LoweringError::native(format!(
            "{label} requires one {qualifier} bounded ordinary mana vector"
        ))
    })?;
    if !has_exact_keys(map, &MANA_KEYS) {
        let qualifier = if allow_zero {
            "nonnegative"
        } else {
            "positive"
        };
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

pub(crate) fn require_matching_ordinary_cost_text(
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

pub(crate) fn other_query_fields_are_default(
    map: &Map<String, Value>,
    allowed_non_default: &[&str],
) -> bool {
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

pub(crate) fn is_empty_value_or_array(value: Option<&Value>) -> bool {
    match value {
        None | Some(Value::Null) => true,
        Some(Value::Array(items)) => items.is_empty(),
        _ => false,
    }
}

pub(crate) fn fold_singleton_subtypes_all(raw: &Value) -> LoweringResult<Value> {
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
    owned.insert(
        "subtypes_any".to_string(),
        Value::Array(subtypes_all.clone()),
    );
    owned.insert("subtypes_all".to_string(), Value::Array(Vec::new()));
    Ok(Value::Object(owned))
}

// ---------------------------------------------------------------------------
// Kicker, Multikicker, Kicked-entry, and Escape lifecycle cost carriers
// ---------------------------------------------------------------------------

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
    validate_ab_line(spec, "Native kicker")?;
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
    let counter_amount = exact_u32(
        &entry["counter_amount"],
        "Native kicked entry counter_amount",
    )?;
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

/// Validate one printed Escape cast-cost carrier (alternate mana + exile N other graveyard cards).
pub fn lower_escape_lifecycle(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<(ManaCost, u16)>> {
    if ctx.schema_version < 6 || ability.event != "cast.cost" || ability.active_zone != "all" {
        return Ok(None);
    }
    let is_escape = ability.handlers.iter().any(|row| {
        row.get("handler_id").and_then(Value::as_str) == Some(FIXED_CAST_LIFECYCLE_HANDLER_ID)
            && row
                .get("lifecycle")
                .and_then(|lc| lc.get("kind"))
                .and_then(Value::as_str)
                == Some("escape")
    });
    if !is_escape {
        return Ok(None);
    }
    let Some(descriptor) = closed_carrier(
        ability,
        &[FIXED_CAST_LIFECYCLE_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &[
            FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
            FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID,
            EXILE_CAPABILITY,
        ],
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
            "lifecycle",
        ],
        FIXED_CAST_LIFECYCLE_HANDLER_ID,
        "cast.cost",
        "Native Escape",
    )?;
    let lifecycle = descriptor["lifecycle"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Native Escape lifecycle must be an object"))?;
    if !has_exact_keys(
        lifecycle,
        &[
            "schema_version",
            "ability_id",
            "line_index",
            "oracle_line",
            "kind",
            "cost_text",
            "mana_cost",
            "counter_count",
            "exile_count",
        ],
    ) || lifecycle["schema_version"].as_u64() != Some(3)
        || !lifecycle["counter_count"].is_null()
    {
        return Err(LoweringError::native(
            "Native Escape requires printed schema_version 3, positive exile count, and fixed mana",
        ));
    }
    let (line, oracle_line) = validate_ab_line(lifecycle, "Native Escape")?;
    verify_front_source_line(ctx, ability, line, oracle_line, "Native Escape")?;
    let exile_count = exact_u16(&lifecycle["exile_count"], "Native Escape exile_count")?;
    if exile_count == 0 {
        return Err(LoweringError::native(
            "Native Escape requires a positive bounded graveyard exile count",
        ));
    }
    let cost_text = exact_str(&lifecycle["cost_text"], "Native Escape cost_text")?;
    let mana = checked_mana_vector(&lifecycle["mana_cost"], false, "Native Escape")?;
    require_matching_ordinary_cost_text(cost_text, mana, "Native Escape")?;
    Ok(Some((mana, exile_count)))
}

// ---------------------------------------------------------------------------
// Additional object costs (sacrifice, discard, graveyard exile, tap, life)
// ---------------------------------------------------------------------------

fn lower_sacrifice_cost(
    descriptor: &Map<String, Value>,
    schema_version: u16,
    is_zone_change: bool,
) -> LoweringResult<ObjectCost> {
    if is_zone_change {
        if schema_version < 6 {
            return Err(LoweringError::native(
                "Zone-change sacrifice additional cost requires schema-v6",
            ));
        }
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
            || exact_str(&descriptor["kind"], "sacrifice cost")? != ZONE_CHANGE_COST_KIND
            || exact_str(&descriptor["operation"], "sacrifice cost operation")?
                != SACRIFICE_ONE_COST
            || exact_str(&descriptor["choice_field"], "sacrifice cost choice_field")?
                != "sacrifice_cards"
        {
            return Err(LoweringError::native(
                "Native zone-change sacrifice price requires a closed v1 descriptor",
            ));
        }
    } else if !has_exact_keys(
        descriptor,
        &["schema_version", "kind", "count", "choice_field", "predicate"],
    ) || !is_version_one(&descriptor["schema_version"])
        || exact_str(&descriptor["kind"], "sacrifice cost")? != SACRIFICE_COST_KIND
        || exact_str(&descriptor["choice_field"], "sacrifice cost choice_field")?
            != "sacrifice_cards"
    {
        return Err(LoweringError::native(
            "Native sacrifice price requires a closed v1 descriptor",
        ));
    }
    let count = exact_u16(&descriptor["count"], "sacrifice cost count")?;
    if count == 0 {
        return Err(LoweringError::native(
            "Native sacrifice price requires a positive count",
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
    if count == 1
        && zones.is_some()
        && controller == Some("$actor")
        && types_any.is_some()
        && known == Some(true)
        && other_query_fields_are_default(
            raw_pred,
            &["zones", "controller", "types_any", "known_to_actor"],
        )
    {
        let predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_any: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        return Ok(ObjectCost::Sacrifice { predicate });
    }
    if schema_version < 6 || zones.is_none() || controller != Some("$actor") || known != Some(true) {
        return Err(LoweringError::native(
            "Native sacrifice price requires one controlled creature",
        ));
    }
    let mut cleaned = raw_pred.clone();
    cleaned.remove("known_to_actor");
    cleaned.remove("controller");
    let predicate = lower_object_predicate(
        &Value::Object(cleaned),
        &[Zone::Battlefield],
        ControllerRelation::Any,
        false,
        schema_version,
        false,
        false,
    )?;
    let term = SelectedCost {
        operation: SelectedOperation::Sacrifice,
        access: PayerAccess::ControlledBattlefield,
        source_relation: SourceRelation::Eligible,
        count,
        predicate: Some(predicate),
    };
    term.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(ObjectCost::Selected { term })
}

fn lower_discard_cost(
    descriptor: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<ObjectCost> {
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
        || exact_str(&descriptor["choice_field"], "discard cost choice_field")? != "discard_cards"
    {
        return Err(LoweringError::native(
            "Native discard price requires a closed v1 descriptor",
        ));
    }
    let count = exact_u16(&descriptor["count"], "discard cost count")?;
    if count == 0 {
        return Err(LoweringError::native(
            "Native discard price requires a positive count",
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
    if count == 1
        && zones.is_some()
        && owner == Some("$actor")
        && known == Some(true)
        && other_query_fields_are_default(raw_pred, &["zones", "owner", "known_to_actor"])
    {
        return Ok(ObjectCost::Discard);
    }
    if schema_version < 6 || zones.is_none() || owner != Some("$actor") || known != Some(true) {
        return Err(LoweringError::native(
            "Native discard price requires one other card in the payer's hand",
        ));
    }
    let predicate = if other_query_fields_are_default(raw_pred, &["zones", "owner", "known_to_actor"])
    {
        None
    } else {
        let mut cleaned = raw_pred.clone();
        cleaned.remove("owner");
        cleaned.remove("known_to_actor");
        Some(lower_object_predicate(
            &Value::Object(cleaned),
            &[Zone::Hand],
            ControllerRelation::Any,
            false,
            schema_version,
            false,
            false,
        )?)
    };
    let term = SelectedCost {
        operation: SelectedOperation::Discard,
        access: PayerAccess::OwnHand,
        source_relation: SourceRelation::Another,
        count,
        predicate,
    };
    term.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(ObjectCost::Selected { term })
}

fn lower_exile_cost(
    descriptor: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<ObjectCost> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "Exile additional cost requires schema-v6",
        ));
    }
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
        || exact_str(&descriptor["kind"], "exile cost")? != ZONE_CHANGE_COST_KIND
    {
        return Err(LoweringError::native(
            "Native exile price requires a closed v1 zone_change descriptor",
        ));
    }
    let operation = exact_str(&descriptor["operation"], "exile cost operation")?;
    let (access, expected_zone, expected_zone_name, source_relation, requires_controller, zone_error) =
        match operation {
            EXILE_ONE_FROM_GRAVEYARD_COST => (
                PayerAccess::OwnGraveyard,
                Zone::Graveyard,
                "graveyard",
                SourceRelation::Another,
                false,
                "Native exile price requires cards in the payer's own graveyard",
            ),
            EXILE_ONE_FROM_HAND_COST => (
                PayerAccess::OwnHand,
                Zone::Hand,
                "hand",
                SourceRelation::Another,
                false,
                "Native exile price requires cards in the payer's own hand",
            ),
            EXILE_ONE_FROM_BATTLEFIELD_COST => (
                PayerAccess::ControlledBattlefield,
                Zone::Battlefield,
                "battlefield",
                SourceRelation::Eligible,
                true,
                "Native exile price requires controlled permanents on the battlefield",
            ),
            other => {
                return Err(LoweringError::native(format!(
                    "Unsupported exile additional cost operation {other:?}"
                )));
            }
        };
    let count = exact_u16(&descriptor["count"], "exile cost count")?;
    if count == 0 {
        return Err(LoweringError::native(
            "Native exile price requires a positive count",
        ));
    }
    let raw_pred = descriptor["predicate"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Exile additional-cost predicate is malformed"))?;
    let zones = raw_pred
        .get("zones")
        .and_then(Value::as_array)
        .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some(expected_zone_name));
    let known = raw_pred.get("known_to_actor").and_then(Value::as_bool);
    let predicate = if requires_controller {
        let controller = raw_pred.get("controller").and_then(Value::as_str);
        if zones.is_none() || controller != Some("$actor") || known != Some(true) {
            return Err(LoweringError::native(zone_error));
        }
        let mut cleaned = raw_pred.clone();
        cleaned.remove("controller");
        cleaned.remove("known_to_actor");
        Some(lower_object_predicate(
            &Value::Object(cleaned),
            &[expected_zone],
            ControllerRelation::Any,
            false,
            schema_version,
            false,
            false,
        )?)
    } else {
        let owner = raw_pred.get("owner").and_then(Value::as_str);
        if zones.is_none() || owner != Some("$actor") || known != Some(true) {
            return Err(LoweringError::native(zone_error));
        }
        if other_query_fields_are_default(raw_pred, &["zones", "owner", "known_to_actor"]) {
            None
        } else {
            let mut cleaned = raw_pred.clone();
            cleaned.remove("owner");
            cleaned.remove("known_to_actor");
            Some(lower_object_predicate(
                &Value::Object(cleaned),
                &[expected_zone],
                ControllerRelation::Any,
                false,
                schema_version,
                false,
                false,
            )?)
        }
    };
    let term = SelectedCost {
        operation: SelectedOperation::Exile,
        access,
        source_relation,
        count,
        predicate,
    };
    term.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(ObjectCost::Selected { term })
}

fn lower_return_to_owner_hand_cost(
    descriptor: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<ObjectCost> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "Return-to-hand additional cost requires schema-v6",
        ));
    }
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
        || exact_str(&descriptor["kind"], "return-to-hand cost")? != ZONE_CHANGE_COST_KIND
        || exact_str(&descriptor["operation"], "return-to-hand cost operation")?
            != RETURN_ONE_TO_OWNER_HAND_COST
        || exact_str(&descriptor["choice_field"], "return-to-hand choice_field")? != "return_cards"
    {
        return Err(LoweringError::native(
            "Native return-to-hand price requires a closed v1 descriptor",
        ));
    }
    let count = exact_u16(&descriptor["count"], "return-to-hand cost count")?;
    if count == 0 {
        return Err(LoweringError::native(
            "Native return-to-hand price requires a positive count",
        ));
    }
    let raw_pred = descriptor["predicate"].as_object().ok_or_else(|| {
        LoweringError::native("Return-to-hand additional-cost predicate is malformed")
    })?;
    let zones = raw_pred
        .get("zones")
        .and_then(Value::as_array)
        .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("battlefield"));
    let controller = raw_pred.get("controller").and_then(Value::as_str);
    let known = raw_pred.get("known_to_actor").and_then(Value::as_bool);
    if zones.is_none() || controller != Some("$actor") || known != Some(true) {
        return Err(LoweringError::native(
            "Native return-to-hand price requires controlled permanents on the battlefield",
        ));
    }
    let mut cleaned = raw_pred.clone();
    cleaned.remove("controller");
    cleaned.remove("known_to_actor");
    let predicate = lower_object_predicate(
        &Value::Object(cleaned),
        &[Zone::Battlefield],
        ControllerRelation::Any,
        false,
        schema_version,
        false,
        false,
    )?;
    let term = SelectedCost {
        operation: SelectedOperation::ReturnToOwnerHand,
        access: PayerAccess::ControlledBattlefield,
        source_relation: SourceRelation::Eligible,
        count,
        predicate: Some(predicate),
    };
    term.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(ObjectCost::Selected { term })
}

fn lower_tap_cost(
    descriptor: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<ObjectCost> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "Tap additional cost requires schema-v6",
        ));
    }
    if !has_exact_keys(
        descriptor,
        &["schema_version", "kind", "count", "choice_field", "predicate"],
    ) || !is_version_one(&descriptor["schema_version"])
        || exact_str(&descriptor["kind"], "tap cost")? != TAP_COST_KIND
    {
        return Err(LoweringError::native(
            "Native tap price requires a closed v1 descriptor",
        ));
    }
    let count = exact_u16(&descriptor["count"], "tap cost count")?;
    if count == 0 {
        return Err(LoweringError::native(
            "Native tap price requires a positive count",
        ));
    }
    let raw_pred = descriptor["predicate"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Tap additional-cost predicate is malformed"))?;
    let zones = raw_pred
        .get("zones")
        .and_then(Value::as_array)
        .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("battlefield"));
    let controller = raw_pred.get("controller").and_then(Value::as_str);
    if zones.is_none() || controller != Some("$actor") {
        return Err(LoweringError::native(
            "Native tap price requires controlled permanents on the battlefield",
        ));
    }
    let mut cleaned = raw_pred.clone();
    cleaned.remove("known_to_actor");
    cleaned.remove("tapped");
    cleaned.remove("controller");
    let predicate = lower_object_predicate(
        &Value::Object(cleaned),
        &[Zone::Battlefield],
        ControllerRelation::Any,
        false,
        schema_version,
        false,
        false,
    )?;
    let term = SelectedCost {
        operation: SelectedOperation::Tap,
        access: PayerAccess::ControlledBattlefield,
        source_relation: SourceRelation::Eligible,
        count,
        predicate: Some(predicate),
    };
    term.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(ObjectCost::Selected { term })
}

fn parse_canonical_str_list<'a>(
    raw: &'a Value,
    label: &str,
) -> LoweringResult<Vec<&'a str>> {
    let arr = raw
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an array")))?;
    if arr.is_empty() {
        return Err(LoweringError::native(format!(
            "{label} must be a non-empty canonical array"
        )));
    }
    let mut items = Vec::with_capacity(arr.len());
    for entry in arr {
        items.push(exact_str(entry, label)?);
    }
    if !items.windows(2).all(|pair| pair[0] < pair[1]) {
        return Err(LoweringError::native(format!(
            "{label} must be strictly sorted and deduplicated"
        )));
    }
    Ok(items)
}

fn lower_fixed_tap_cost(
    descriptor: &Map<String, Value>,
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<ObjectCost> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "Fixed tap additional cost requires schema-v6",
        ));
    }
    let version = exact_u32(
        descriptor.get("schema_version").unwrap_or(&Value::Null),
        "fixed_tap schema_version",
    )?;
    if exact_str(&descriptor["kind"], "fixed_tap kind")? != TAP_ADDITIONAL_COST_KIND {
        return Err(LoweringError::native(
            "Fixed tap additional cost kind mismatch",
        ));
    }
    let expected_keys: &[&str] = match version {
        1 => &["schema_version", "kind", "count", "permanent_types"],
        2 => &[
            "schema_version",
            "kind",
            "count",
            "permanent_types",
            "creature_subtypes",
        ],
        3 | 5 => &[
            "schema_version",
            "kind",
            "count",
            "permanent_types",
            "colors_all",
        ],
        4 => &[
            "schema_version",
            "kind",
            "count",
            "permanent_types",
            "keywords_all",
        ],
        other => {
            return Err(LoweringError::native(format!(
                "Unsupported fixed_tap additional cost schema_version {other}"
            )));
        }
    };
    if !has_exact_keys(descriptor, expected_keys) {
        return Err(LoweringError::native(
            "Fixed tap cost descriptor fields are malformed",
        ));
    }
    let count = exact_u16(&descriptor["count"], "fixed_tap count")?;
    if count == 0 {
        return Err(LoweringError::native(
            "Fixed tap additional cost requires a positive count",
        ));
    }
    let raw_types = parse_canonical_str_list(&descriptor["permanent_types"], "permanent_types")?;
    let mut parsed_types = Vec::with_capacity(raw_types.len());
    for name in &raw_types {
        let card_type = card_type_from_name(name).ok_or_else(|| {
            LoweringError::native(format!("Unsupported fixed_tap permanent type {name:?}"))
        })?;
        if !matches!(
            card_type,
            CardType::Artifact
                | CardType::Battle
                | CardType::Creature
                | CardType::Enchantment
                | CardType::Land
                | CardType::Planeswalker
        ) {
            return Err(LoweringError::native(format!(
                "fixed_tap permanent type {name:?} is not a permanent card type"
            )));
        }
        parsed_types.push(card_type);
    }

    let mut subtypes_any = Vec::new();
    let mut colors_all = Vec::new();
    let mut keywords_all = Vec::new();

    match version {
        2 => {
            if raw_types.as_slice() != ["creature"] {
                return Err(LoweringError::native(
                    "Subtype tap prices require permanent_types ['creature']",
                ));
            }
            for subtype in
                parse_canonical_str_list(&descriptor["creature_subtypes"], "creature_subtypes")?
            {
                let normalized = subtype.trim().to_ascii_lowercase();
                if normalized.is_empty() || normalized != subtype {
                    return Err(LoweringError::native(format!(
                        "fixed_tap creature subtype {subtype:?} must be canonical lowercase"
                    )));
                }
                subtypes_any.push(normalized);
            }
        }
        3 | 5 => {
            if !ability.has_capability(COLOR_TAP_CAPABILITY) {
                return Err(LoweringError::native(
                    "Color tap additional cost lacks casting.additional_cost.fixed_color_tap capability",
                ));
            }
            if raw_types.as_slice() != ["creature"] || (version == 3 && count != 1) {
                return Err(LoweringError::native(
                    "Color tap requires controlled creatures matching version count bounds",
                ));
            }
            let raw_colors = parse_canonical_str_list(&descriptor["colors_all"], "colors_all")?;
            if raw_colors.len() != 1 {
                return Err(LoweringError::native(
                    "Color tap requires exactly one color in colors_all",
                ));
            }
            let color = mana_color_from_symbol(raw_colors[0]).ok_or_else(|| {
                LoweringError::native(format!("Invalid fixed_tap color {:?}", raw_colors[0]))
            })?;
            if color == ManaColor::Colorless {
                return Err(LoweringError::native(
                    "Color tap cannot specify colorless",
                ));
            }
            colors_all.push(color);
        }
        4 => {
            if !ability.has_capability(FOUR_FLYING_TAP_CAPABILITY) {
                return Err(LoweringError::native(
                    "Flying tap additional cost lacks casting.alternative_cost.white_and_four_flying_taps capability",
                ));
            }
            if count != 4 || raw_types.as_slice() != ["creature"] {
                return Err(LoweringError::native(
                    "Flying tap price requires four untapped controlled creatures with Flying",
                ));
            }
            let raw_keywords =
                parse_canonical_str_list(&descriptor["keywords_all"], "keywords_all")?;
            if raw_keywords.as_slice() != ["flying"] {
                return Err(LoweringError::native(
                    "Flying tap price requires keywords_all ['flying']",
                ));
            }
            let kw = keyword_from_name(raw_keywords[0]).ok_or_else(|| {
                LoweringError::native(format!("Unsupported fixed_tap keyword {:?}", raw_keywords[0]))
            })?;
            debug_assert_eq!(kw, Keyword::Flying);
            keywords_all.push(kw);
        }
        _ => {}
    }

    let (types_all, types_any) = if parsed_types.len() == 1 {
        (parsed_types, Vec::new())
    } else {
        (Vec::new(), parsed_types)
    };
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::Any,
        types_all,
        types_any,
        subtypes_any,
        colors_all,
        keywords_all,
        ..ObjectPredicate::default()
    };
    let term = SelectedCost {
        operation: SelectedOperation::Tap,
        access: PayerAccess::ControlledBattlefield,
        source_relation: SourceRelation::Eligible,
        count,
        predicate: Some(predicate),
    };
    term.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(ObjectCost::Selected { term })
}

fn lower_life_payment_cost(descriptor: &Map<String, Value>) -> LoweringResult<ObjectCost> {
    if !has_exact_keys(descriptor, &["schema_version", "kind", "amount"])
        || !is_version_one(&descriptor["schema_version"])
        || exact_str(&descriptor["kind"], "life payment cost")? != LIFE_PAYMENT_COST_KIND
    {
        return Err(LoweringError::native(
            "Fixed life additional-cost descriptor fields are closed",
        ));
    }
    let amount = exact_u32(&descriptor["amount"], "life payment amount")?;
    if amount == 0 || amount > i32::MAX as u32 {
        return Err(LoweringError::native(
            "Fixed life additional costs require a positive bounded amount",
        ));
    }
    let cost = ObjectCost::LifePayment { amount };
    cost.validate(false)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(cost)
}

fn parse_extended_mana_cost(complex_symbols: &[String]) -> LoweringResult<Option<ExtendedManaCost>> {
    if complex_symbols.is_empty() || complex_symbols.iter().all(|symbol| symbol == "X") {
        return Ok(None);
    }
    if complex_symbols.iter().any(|symbol| symbol == "X") {
        return Err(LoweringError::native(
            "Printed {X} combined with hybrid/twobrid/Phyrexian/snow symbols is not yet supported in CostSpec",
        ));
    }
    let mut symbols = Vec::with_capacity(complex_symbols.len());
    for raw in complex_symbols {
        let parsed =
            parse_special_mana_symbol(raw).map_err(|err| LoweringError::native(err.to_string()))?;
        symbols.push(parsed);
    }
    let extended = ExtendedManaCost {
        symbols,
        x_count: 0,
    };
    extended
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(extended))
}

// ---------------------------------------------------------------------------
// Printed X & stack spell cost lowering
// ---------------------------------------------------------------------------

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
    let x_count = complex_symbols.iter().filter(|s| s.as_str() == "X").count();
    let all_x = x_count == complex_symbols.len();
    let has_declared_amount = ability.has_capability(DECLARED_AMOUNT_CAPABILITY)
        || (ctx.schema_version >= 6 && ability.destination.as_deref() == Some("battlefield"));
    if ctx.schema_version < 4
        || !all_x
        || (ctx.schema_version < 6 && x_count != 1)
        || ability.event != "resolve"
        || ability.active_zone != "stack"
        || !has_declared_amount
        || has_count_parameter
    {
        return Err(LoweringError::native(
            "Printed X lacks a closed native amount and fixed target shape",
        ));
    }
    u16::try_from(x_count)
        .map_err(|_| LoweringError::native("Printed X count exceeds supported u16 range"))
}

/// Return the printed `{X}` unit count for a permanent face that has no
/// authored `resolve` spell program (schema v6+, e.g. Benevolent Hydra,
/// Walking Ballista, Altered Ego).
///
/// Leaves pre-v6 behavior, non-X symbols, and instant/sorcery spells unchanged:
/// returns `Ok(0)` when `schema_version < 6` or no `"X"` is present, and rejects
/// `"X"` combined with hybrid/twobrid/Phyrexian/snow symbols.
pub fn permanent_printed_x_units(
    schema_version: u16,
    complex_symbols: &[String],
) -> LoweringResult<u16> {
    if schema_version < 6 || !complex_symbols.iter().any(|s| s == "X") {
        return Ok(0);
    }
    let x_count = complex_symbols.iter().filter(|s| s.as_str() == "X").count();
    if x_count != complex_symbols.len() {
        return Err(LoweringError::native(
            "Printed {X} combined with hybrid/twobrid/Phyrexian/snow symbols is not yet supported in CostSpec",
        ));
    }
    u16::try_from(x_count)
        .map_err(|_| LoweringError::native("Printed X count exceeds supported u16 range"))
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
    let Some(body) = ability
        .provenance
        .get("source_span")
        .and_then(Value::as_object)
    else {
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
/// printed X units, and sacrifice/discard/exile/tap object costs) for the
/// actual trusted stack spell program.
pub fn lower_spell_cost(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<CostSpec>> {
    let mut x_units = 0u16;
    let mut kicker: Option<ManaCost> = None;
    let mut addons: Vec<RepeatableAddon> = Vec::new();
    let mut objects: Vec<ObjectCost> = Vec::new();
    let mut extended_mana: Option<ExtendedManaCost> = None;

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
        if ctx.schema_version >= 6 {
            extended_mana = parse_extended_mana_cost(&complex_symbols)?;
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
        if x_units == 0 && kicker.is_none() && addons.is_empty() && extended_mana.is_none() {
            return Ok(None);
        }
        let spec = CostSpec {
            objects,
            x_units,
            kicker,
            addons,
            payment_modifiers: Vec::new(),
            extended_mana,
        };
        spec.validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(Some(spec));
    };

    if ctx.schema_version >= 5 && schema.as_object().is_some_and(|obj| obj.contains_key("overload"))
    {
        overload_price(ctx, ability)?;
        if x_units > 0 || kicker.is_some() || !addons.is_empty() || extended_mana.is_some() {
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
        .filter(|arr| {
            if ctx.schema_version >= 6 {
                !arr.is_empty()
            } else {
                arr.len() == 1
            }
        })
        .ok_or_else(|| {
            LoweringError::native("Native additional prices require one or more exact object operands")
        })?;
    for row in rows {
        let descriptor = row.as_object().ok_or_else(|| {
            LoweringError::native("Native additional prices require exact object operand records")
        })?;
        let kind = descriptor.get("kind").and_then(Value::as_str);
        let payment = match kind {
            Some(SACRIFICE_COST_KIND) if ability.has_capability(SACRIFICE_CAPABILITY) => {
                lower_sacrifice_cost(descriptor, ctx.schema_version, false)?
            }
            Some(ZONE_CHANGE_COST_KIND) => {
                let op = descriptor.get("operation").and_then(Value::as_str);
                if op == Some(SACRIFICE_ONE_COST) && ability.has_capability(SACRIFICE_CAPABILITY) {
                    lower_sacrifice_cost(descriptor, ctx.schema_version, true)?
                } else if op == Some(DISCARD_ONE_COST) && ability.has_capability(DISCARD_CAPABILITY)
                {
                    lower_discard_cost(descriptor, ctx.schema_version)?
                } else if matches!(
                    op,
                    Some(
                        EXILE_ONE_FROM_GRAVEYARD_COST
                            | EXILE_ONE_FROM_HAND_COST
                            | EXILE_ONE_FROM_BATTLEFIELD_COST
                    )
                ) && ability.has_capability(EXILE_CAPABILITY)
                {
                    lower_exile_cost(descriptor, ctx.schema_version)?
                } else if op == Some(RETURN_ONE_TO_OWNER_HAND_COST)
                    && ability.has_capability(RETURN_TO_OWNER_HAND_CAPABILITY)
                {
                    lower_return_to_owner_hand_cost(descriptor, ctx.schema_version)?
                } else {
                    return Err(LoweringError::native(
                        "Additional price lacks its admitted kind and capability",
                    ));
                }
            }
            Some(TAP_COST_KIND) if ability.has_capability(TAP_CAPABILITY) => {
                lower_tap_cost(descriptor, ctx.schema_version)?
            }
            Some(TAP_ADDITIONAL_COST_KIND) if ability.has_capability(TAP_CAPABILITY) => {
                lower_fixed_tap_cost(descriptor, ctx.schema_version, ability)?
            }
            Some(LIFE_PAYMENT_COST_KIND) if ability.has_capability(LIFE_PAYMENT_CAPABILITY) => {
                lower_life_payment_cost(descriptor)?
            }
            Some(COUNTER_PLACEMENT_COST_KIND) => {
                return Err(LoweringError::native(
                    "Counter-placement additional cost has no ObjectCost::CounterPlacement variant yet",
                ));
            }
            Some(FIXED_MANA_PAYMENT_COST_KIND) => {
                return Err(LoweringError::native(
                    "Fixed mana additional cost has no ObjectCost::ManaPayment variant yet",
                ));
            }
            _ => {
                return Err(LoweringError::native(
                    "Additional price lacks its admitted kind and capability",
                ));
            }
        };
        objects.push(payment);
    }

    let spec = CostSpec {
        objects,
        x_units,
        kicker,
        addons,
        payment_modifiers: Vec::new(),
        extended_mana,
    };
    spec.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(spec))
}

// ---------------------------------------------------------------------------
// Cost modifiers (`cast.cost.modify`)
// ---------------------------------------------------------------------------

fn lower_sum_stat_reduction(raw: &Value, schema_version: u16) -> LoweringResult<QueryQuantity> {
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

fn lower_self_public_reduction(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if !has_exact_keys(
        handler,
        &["event", "handler_id", "reduction", "schema_version"],
    ) || exact_str(&handler["event"], "self cost reduction")? != FIXED_SPELL_COST_REDUCTION_EVENT
        || !is_version_one(&handler["schema_version"])
    {
        return Err(LoweringError::native(
            "only one declared public count price term is represented",
        ));
    }
    let reduction = handler["reduction"]
        .as_object()
        .filter(|obj| {
            has_exact_keys(obj, &["schema_version", "terms"])
                && is_version_one(&obj["schema_version"])
        })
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
        LoweringError::native("public price term must reduce generic mana per object")
    })?;
    if per_map.len() != 1 || !per_map.contains_key("GENERIC") {
        let keys: Vec<&str> = per_map.keys().map(String::as_str).collect();
        return Err(LoweringError::native(format!(
            "color-specific self cost reduction {keys:?} cannot be lowered into CastCostModifier.generic_reduction"
        )));
    }
    let generic_reduction = exact_u16(&per_map["GENERIC"], "self cost reduction GENERIC")?;
    if generic_reduction == 0 {
        return Err(LoweringError::native(
            "public price term must reduce positive generic mana per object",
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
        return Err(LoweringError::native(
            "unsupported public cast price metric",
        ));
    }

    let kind = exact_str(
        metric
            .get("kind")
            .ok_or_else(|| LoweringError::native("unsupported public cast price metric"))?,
        "public cast price metric kind",
    )?;
    let is_object_count_v1 = has_exact_keys(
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
    ) && is_version_one(&metric["schema_version"]);
    let is_object_count_v2 = kind == "object_count"
        && ctx.schema_version >= 6
        && has_exact_keys(
            metric,
            &[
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
        && exact_u32(&metric["schema_version"], "object count metric schema_version")? == 2
        && metric["counter_name"].is_null();
    let quantity = if kind == "object_count" && (is_object_count_v1 || is_object_count_v2) {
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
            "opponents_combined" if ctx.schema_version >= 6 => ControllerRelation::Opponent,
            _ => {
                return Err(LoweringError::native(
                    "public count price needs an exact supported battlefield scope",
                ));
            }
        };
        let query_val = fold_singleton_subtypes_all(&raw_count["query"])?;
        let predicate = lower_object_predicate_ext(
            &query_val,
            Some(&[Zone::Battlefield]),
            Some(controller),
            Some(false),
            ctx.schema_version,
            ctx.schema_version >= 6,
            false,
            false,
        )?;
        if predicate.power.is_some() && ctx.schema_version < 6 {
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
        return Err(LoweringError::native(
            "unsupported public cast price metric",
        ));
    };

    let modifier = CastCostModifier {
        predicate: ObjectPredicate {
            zones: vec![Zone::Stack],
            ..ObjectPredicate::default()
        },
        affected_controller: AffectedSpellController::SourceController,
        generic_reduction,
        generic_increase: 0,
        quantity: Some(quantity),
        applies_to_self: true,
        condition: None,
    };
    modifier
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::CastCost { modifier })
}

fn validate_mana_floor_modifier(
    ability: &AbilityIR,
    descriptor: &Map<String, Value>,
) -> LoweringResult<u16> {
    validate_complete_card_carrier(
        descriptor,
        &[
            "handler_id",
            "schema_version",
            "event",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "floor",
        ],
        SPELL_MANA_FLOOR_HANDLER_ID,
        FIXED_SPELL_COST_REDUCTION_EVENT,
        "Untapped spell mana floor",
    )?;
    let _ = ability;
    let floor = descriptor["floor"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Spell mana floor descriptor must be an object"))?;
    if !has_exact_keys(floor, &["schema_version", "minimum_mana"])
        || !is_version_one(&floor["schema_version"])
    {
        return Err(LoweringError::native(
            "The untapped spell minimum has a closed cost descriptor",
        ));
    }
    let min_mana = exact_u16(&floor["minimum_mana"], "minimum_mana")?;
    if min_mana != 3 {
        return Err(LoweringError::native(
            "The untapped spell minimum requires its versioned three-mana floor",
        ));
    }
    Ok(min_mana)
}

fn parse_mana_value_filter(modifier_map: &Map<String, Value>) -> LoweringResult<Option<ManaValueFilter>> {
    let min_raw = modifier_map
        .get("minimum_mana_value")
        .filter(|v| !v.is_null());
    let max_raw = modifier_map
        .get("maximum_mana_value")
        .filter(|v| !v.is_null());
    match (min_raw, max_raw) {
        (None, None) => Ok(None),
        (Some(min_val), None) => Ok(Some(ManaValueFilter::AtLeast(exact_u32(
            min_val,
            "minimum_mana_value",
        )?))),
        (None, Some(max_val)) => Ok(Some(ManaValueFilter::AtMost(exact_u32(
            max_val,
            "maximum_mana_value",
        )?))),
        (Some(min_val), Some(max_val)) => {
            let min = exact_u32(min_val, "minimum_mana_value")?;
            let max = exact_u32(max_val, "maximum_mana_value")?;
            if min == max {
                Ok(Some(ManaValueFilter::Equal(min)))
            } else {
                Err(LoweringError::native(
                    "Cast cost modifier mana value range requires min == max or a single bound",
                ))
            }
        }
    }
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

/// Unified entry point for self-public count/sum reductions, fixed-query stack
/// spell cost reductions, and validated mana-floor diagnostics (`cast.cost.modify`).
pub fn lower_cost_modifier(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 3 {
        return Ok(None);
    }

    if ability.event == "cast.cost"
        && ability
            .handlers
            .iter()
            .any(|row| row.get("handler_id").and_then(Value::as_str) == Some(NONMANA_KICKER_HANDLER_ID))
    {
        return Err(LoweringError::native(
            "Nonmana kicker requires CostSpec optional nonmana kicker support",
        ));
    }

    if ability.event != FIXED_SPELL_COST_REDUCTION_EVENT {
        return Ok(None);
    }

    if ability.handlers.iter().any(|row| {
        row.get("handler_id").and_then(Value::as_str) == Some(CONDITIONAL_SPELL_COST_HANDLER_ID)
    }) {
        return Err(LoweringError::native(
            "Conditional public-state spell cost modifier requires CastCostModifier source_condition support",
        ));
    }

    if ability.handlers.iter().any(|row| {
        row.get("handler_id").and_then(Value::as_str) == Some(CHOSEN_TYPE_CAST_COST_HANDLER_ID)
    }) {
        return Err(LoweringError::native(
            "Chosen-creature-type spell cost modifier has no CastCostModifier chosen_type field yet",
        ));
    }

    if ability
        .handlers
        .iter()
        .any(|row| row.get("handler_id").and_then(Value::as_str) == Some(SPELL_MANA_FLOOR_HANDLER_ID))
    {
        let Some(descriptor) = closed_carrier(
            ability,
            &[SPELL_MANA_FLOOR_HANDLER_ID],
            Some(FIXED_SPELL_COST_REDUCTION_EVENT),
            Some("battlefield"),
            &[SPELL_MANA_FLOOR_CAPABILITY],
        )?
        else {
            return Ok(None);
        };
        let min_mana = validate_mana_floor_modifier(ability, descriptor)?;
        return Err(LoweringError::native(format!(
            "Minimum spell mana floor ({min_mana}) has no floor field on CastCostModifier yet"
        )));
    }

    if ability.handlers.iter().any(|row| {
        row.get("handler_id").and_then(Value::as_str) == Some(SELF_SPELL_COST_REDUCTION_HANDLER_ID)
    }) {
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

    let handler_version = descriptor.get("schema_version").and_then(Value::as_u64);
    if handler_version == Some(1) {
        if !has_exact_keys(
            descriptor,
            &[
                "handler_id",
                "schema_version",
                "event",
                "affected_controller",
                "predicate",
                "generic_reduction",
            ],
        ) || exact_str(&descriptor["affected_controller"], "legacy reduction")?
            != "source_controller"
        {
            return Err(LoweringError::native(
                "invalid legacy fixed spell price modifier",
            ));
        }
        let generic_reduction = exact_u16(&descriptor["generic_reduction"], "generic_reduction")?;
        if generic_reduction == 0 {
            return Err(LoweringError::native(
                "Spell-cost reduction must be a positive generic amount",
            ));
        }
        let predicate = lower_object_predicate(
            &descriptor["predicate"],
            &[Zone::Stack],
            ControllerRelation::Any,
            false,
            ctx.schema_version,
            false,
            false,
        )?;
        let modifier = CastCostModifier {
            predicate,
            affected_controller: AffectedSpellController::SourceController,
            generic_reduction,
            generic_increase: 0,
            quantity: None,
            applies_to_self: false,
            condition: None,
        };
        modifier
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(Some(AbilityKind::CastCost { modifier }));
    }

    if !matches!(handler_version, Some(2 | 3)) {
        return Ok(None);
    }
    if !has_exact_keys(
        descriptor,
        &["handler_id", "schema_version", "event", "modifier"],
    ) {
        return Err(LoweringError::native(
            "invalid typed fixed spell price modifier",
        ));
    }
    let modifier_map = descriptor["modifier"]
        .as_object()
        .ok_or_else(|| LoweringError::native("invalid typed fixed spell price modifier"))?;

    let affected_controller = match modifier_map
        .get("affected_controller")
        .and_then(Value::as_str)
    {
        Some("source_controller") => AffectedSpellController::SourceController,
        Some("all_players") => AffectedSpellController::AllPlayers,
        Some("source_opponents") => AffectedSpellController::Opponents,
        other => {
            return Err(LoweringError::native(format!(
                "fixed spell reduction affected_controller {other:?} is outside CastCostModifier"
            )));
        }
    };
    let ordinal = modifier_map.get("ordinal").and_then(Value::as_str);
    let turn_relation = modifier_map.get("turn_relation").and_then(Value::as_str);
    let requires_x_cost = modifier_map
        .get("requires_x_cost")
        .and_then(Value::as_bool)
        .unwrap_or(false);
    if ordinal != Some("any") {
        return Err(LoweringError::native(format!(
            "fixed spell reduction ordinal {ordinal:?} has no CastCostModifier ordinal field yet"
        )));
    }
    if turn_relation != Some("any") {
        return Err(LoweringError::native(format!(
            "fixed spell reduction turn_relation {turn_relation:?} has no CastCostModifier turn_relation field yet"
        )));
    }
    if !is_empty_value_or_array(modifier_map.get("cast_origin_zones"))
        || !is_empty_value_or_array(modifier_map.get("excluded_cast_origin_zones"))
    {
        return Err(LoweringError::native(
            "fixed spell reduction cast_origin_zones filter has no CastCostModifier field yet",
        ));
    }
    if modifier_map.get("multiplier").is_some_and(|v| !v.is_null()) {
        return Err(LoweringError::native(
            "fixed spell reduction multiplier (e.g. experience or counter scaling) is not yet supported on CastCostModifier",
        ));
    }
    if modifier_map
        .get("spell_qualification")
        .is_some_and(|v| !v.is_null())
    {
        return Err(LoweringError::native(
            "fixed spell reduction spell_qualification (adventure/omen) is not yet supported on CastCostModifier",
        ));
    }
    if requires_x_cost {
        return Err(LoweringError::native(
            "fixed spell reduction requires_x_cost has no CastCostModifier field yet",
        ));
    }

    let mana_value_filter = parse_mana_value_filter(modifier_map)?;

    let predicates_any = modifier_map
        .get("predicates_any")
        .and_then(Value::as_array)
        .filter(|arr| {
            arr.len() == 1
                || (ctx.schema_version >= 6 && (2..=MAX_ANY_OF_BRANCHES).contains(&arr.len()))
        })
        .ok_or_else(|| {
            LoweringError::native(
                "fixed spell reduction has unrepresented ordinal, origin, union or price terms",
            )
        })?;

    let adjustment = if handler_version == Some(2) {
        exact_i32(
            modifier_map
                .get("generic_adjustment")
                .unwrap_or(&Value::Null),
            "generic_adjustment",
        )?
    } else {
        let (symbol, adjustment) = match modifier_map.get("mana_adjustment") {
            Some(Value::Object(obj)) => {
                if obj.len() != 1 {
                    return Err(LoweringError::native(
                        "only fixed generic spell discounts are admitted",
                    ));
                }
                let (key, val) = obj.iter().next().expect("checked len == 1");
                (key.as_str(), exact_i32(val, "mana adjustment amount")?)
            }
            Some(Value::Array(arr)) if arr.len() == 1 => match arr[0].as_array() {
                Some(pair) if pair.len() == 2 => {
                    let sym = exact_str(&pair[0], "mana adjustment symbol")?;
                    let adj = exact_i32(&pair[1], "mana adjustment amount")?;
                    (sym, adj)
                }
                _ => {
                    if let Some(obj) = arr[0].as_object() {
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
            },
            _ => {
                return Err(LoweringError::native(
                    "fixed spell reduction has unrepresented ordinal, origin, union or price terms",
                ));
            }
        };
        if symbol != "GENERIC" {
            return Err(LoweringError::native(format!(
                "color-specific spell reduction {symbol:?} cannot be lowered into CastCostModifier.generic_reduction"
            )));
        }
        adjustment
    };
    let (generic_reduction, generic_increase) = if (-65535..0).contains(&adjustment) {
        ((-adjustment) as u16, 0u16)
    } else if (1..=65535).contains(&adjustment) {
        (0u16, adjustment as u16)
    } else {
        return Err(LoweringError::native(
            "only fixed nonzero bounded generic spell cost adjustments are admitted",
        ));
    };

    let mod_version = exact_u32(
        modifier_map
            .get("schema_version")
            .unwrap_or(&Value::Null),
        "fixed spell reduction schema_version",
    )?;
    let raw_power = modifier_map
        .get("minimum_spell_power")
        .filter(|v| !v.is_null());
    let power_bound = if mod_version == 4 {
        let power_val = raw_power.ok_or_else(|| {
            LoweringError::native("unsupported fixed power-based cast reduction operands")
        })?;
        let power = exact_i32(power_val, "minimum_spell_power")?;
        if power < 0
            || generic_increase > 0
            || predicates_any.len() != 1
            || !is_creature_only_stack_query(&predicates_any[0])
            || !ability.has_capability(MINIMUM_SPELL_POWER_CAPABILITY)
        {
            return Err(LoweringError::native(
                "unsupported fixed power-based cast reduction operands",
            ));
        }
        Some(PowerBound::AtLeast(power))
    } else if matches!(mod_version, 1 | 2) && ctx.schema_version >= 5 && raw_power.is_none() {
        None
    } else {
        return Err(LoweringError::native(
            "unsupported fixed cast reduction modifier version",
        ));
    };

    let mut predicate = if predicates_any.len() == 1 {
        lower_object_predicate(
            &predicates_any[0],
            &[Zone::Stack],
            ControllerRelation::Any,
            false,
            ctx.schema_version,
            false,
            false,
        )?
    } else {
        let mut branches = Vec::with_capacity(predicates_any.len());
        for query in predicates_any {
            branches.push(lower_object_predicate(
                query,
                &[Zone::Stack],
                ControllerRelation::Any,
                false,
                ctx.schema_version,
                false,
                false,
            )?);
        }
        ObjectPredicate {
            zones: vec![Zone::Stack],
            any_of: branches,
            ..ObjectPredicate::default()
        }
    };
    predicate.power = power_bound;
    if mana_value_filter.is_some() {
        predicate.mana_value = mana_value_filter;
    }

    let modifier = CastCostModifier {
        predicate,
        affected_controller,
        generic_reduction,
        generic_increase,
        quantity: None,
        applies_to_self: false,
        condition: None,
    };
    modifier
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(AbilityKind::CastCost { modifier }))
}

// ---------------------------------------------------------------------------
// Cohesive unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;
    use crate::game::lowering::input::{CardProgram, CardRecord, FaceIR};

    fn mana_json(generic: u16, w: u16, u: u16, b: u16, r: u16, g: u16, c: u16) -> Value {
        json!({
            "GENERIC": generic,
            "W": w,
            "U": u,
            "B": b,
            "R": r,
            "G": g,
            "C": c
        })
    }

    fn base_record(oracle_id: &str, oracle_text: &str, mana_cost: Option<&str>) -> CardRecord {
        CardRecord {
            oracle_id: oracle_id.to_string(),
            name: "Cost Test".to_string(),
            layout: "normal".to_string(),
            type_line: "Sorcery".to_string(),
            mana_cost: mana_cost.map(str::to_string),
            oracle_text: oracle_text.to_string(),
            ..CardRecord::default()
        }
    }

    fn base_program(
        oracle_id: &str,
        oracle_text: &str,
        mana_cost: Option<&str>,
        abilities: Vec<AbilityIR>,
    ) -> CardProgram {
        CardProgram {
            oracle_id: oracle_id.to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                name: "Cost Test".to_string(),
                type_line: "Sorcery".to_string(),
                mana_cost: mana_cost.map(str::to_string),
                oracle_text: oracle_text.to_string(),
                ..FaceIR::default()
            }],
            abilities,
            ..CardProgram::default()
        }
    }

    #[test]
    fn parses_ordinary_and_complex_mana_costs_losslessly() {
        let (mana, complex) = parse_printed_mana_cost(Some("{2}{W}{U}{X}{G/W}{U/P}{S}{2/R}")).unwrap();
        assert_eq!(
            mana,
            ManaCost {
                generic: 2,
                colored: [1, 1, 0, 0, 0, 0],
            }
        );
        assert_eq!(complex, vec!["X", "G/W", "U/P", "S", "2/R"]);
        assert!(parse_printed_mana_cost(Some("{01}")).is_err());
        assert!(parse_printed_mana_cost(Some("{Z}")).is_err());
    }

    #[test]
    fn checked_mana_vector_enforces_zero_and_keys() {
        assert!(checked_mana_vector(&mana_json(0, 0, 0, 0, 0, 0, 0), false, "t").is_err());
        assert_eq!(
            checked_mana_vector(&mana_json(0, 0, 0, 0, 0, 0, 0), true, "t").unwrap(),
            ManaCost {
                generic: 0,
                colored: [0; 6]
            }
        );
        assert!(checked_mana_vector(&json!({"GENERIC": 1}), true, "t").is_err());
    }

    #[test]
    fn lowers_kicker_and_multikicker() {
        let kicker_ab = AbilityIR {
            key: "oid:static:front:n1".to_string(),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "cast.cost".to_string(),
            active_zone: "all".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![KICKER_CAPABILITY_ID.to_string()],
            handlers: vec![json!({
                "handler_id": KICKER_COST_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "kicker": {
                    "schema_version": 1,
                    "ability_id": "ab1",
                    "line_index": 0,
                    "oracle_line": "Kicker {1}{R}",
                    "cost_text": "{1}{R}",
                    "mana_cost": mana_json(1, 0, 0, 0, 1, 0, 0)
                }
            })],
            ..AbilityIR::default()
        };
        let rec = base_record("oid", "Kicker {1}{R}", Some("{1}{R}"));
        let prog = base_program("oid", "Kicker {1}{R}", Some("{1}{R}"), vec![kicker_ab.clone()]);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        assert_eq!(
            ordinary_kicker(&ctx, &kicker_ab).unwrap(),
            Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 1, 0, 0]
            })
        );

        let mk_ab = AbilityIR {
            key: "oid:static:front:n1".to_string(),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "cast.cost".to_string(),
            active_zone: "all".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![MULTIKICKER_CAPABILITY.to_string()],
            handlers: vec![json!({
                "handler_id": MULTIKICKER_COST_HANDLER,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "multikicker": {
                    "schema_version": 1,
                    "instance_id": "mk:1",
                    "requirements": mana_json(2, 0, 0, 0, 0, 0, 0)
                }
            })],
            ..AbilityIR::default()
        };
        let mk_prog = base_program("oid", "Multikicker {2}", Some("{G}"), vec![mk_ab.clone()]);
        let mk_ctx = LoweringContext::new(&rec, &mk_prog, 6);
        assert_eq!(
            repeatable_addon(&mk_ctx, &mk_ab).unwrap(),
            Some(RepeatableAddon {
                slot: CostSlotId(0),
                mana: ManaCost {
                    generic: 2,
                    colored: [0; 6]
                }
            })
        );
    }

    #[test]
    fn lowers_escape_and_object_additional_costs() {
        let line = "Escape—{2}{B}, Exile three other cards from your graveyard.";
        let escape_ab = AbilityIR {
            key: "oid:static:front:n1".to_string(),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "cast.cost".to_string(),
            active_zone: "all".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![
                FIXED_CAST_LIFECYCLE_CAPABILITY_ID.to_string(),
                FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID.to_string(),
                EXILE_CAPABILITY.to_string(),
            ],
            handlers: vec![json!({
                "handler_id": FIXED_CAST_LIFECYCLE_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "lifecycle": {
                    "schema_version": 3,
                    "ability_id": "ab1",
                    "line_index": 0,
                    "oracle_line": line,
                    "kind": "escape",
                    "cost_text": "{2}{B}",
                    "mana_cost": mana_json(2, 0, 0, 1, 0, 0, 0),
                    "counter_count": null,
                    "exile_count": 3
                }
            })],
            provenance: json!({ "source_span": { "start": 0, "end": line.chars().count(), "line": 1 } }),
            ..AbilityIR::default()
        };
        let rec = base_record("oid", line, Some("{1}{B}"));
        let prog = base_program("oid", line, Some("{1}{B}"), vec![escape_ab.clone()]);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        assert_eq!(
            lower_escape_lifecycle(&ctx, &escape_ab).unwrap(),
            Some((
                ManaCost {
                    generic: 2,
                    colored: [0, 0, 1, 0, 0, 0]
                },
                3
            ))
        );

        let exile_spell = AbilityIR {
            key: "oid:spell:front".to_string(),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![EXILE_CAPABILITY.to_string()],
            cost_schema: Some(json!({
                "additional_costs": [{
                    "schema_version": 1,
                    "kind": "zone_change",
                    "operation": "exile_one_from_graveyard",
                    "count": 2,
                    "choice_field": "exile_cards",
                    "predicate": {
                        "zones": ["graveyard"],
                        "owner": "$actor",
                        "known_to_actor": true
                    }
                }]
            })),
            ..AbilityIR::default()
        };
        let exile_prog = base_program("oid", "Exile", Some("{1}{B}"), vec![exile_spell.clone()]);
        let exile_ctx = LoweringContext::new(&rec, &exile_prog, 6);
        let spec = lower_spell_cost(&exile_ctx, &exile_spell).unwrap().unwrap();
        assert_eq!(
            spec.objects,
            vec![ObjectCost::Selected {
                term: SelectedCost {
                    operation: SelectedOperation::Exile,
                    access: PayerAccess::OwnGraveyard,
                    source_relation: SourceRelation::Another,
                    count: 2,
                    predicate: None,
                }
            }]
        );

        let life_spell = AbilityIR {
            capability_dependencies: vec![LIFE_PAYMENT_CAPABILITY.to_string()],
            cost_schema: Some(json!({
                "additional_costs": [{
                    "schema_version": 1,
                    "kind": "fixed_life_payment",
                    "amount": 2
                }]
            })),
            ..exile_spell.clone()
        };
        let life_spec = lower_spell_cost(&exile_ctx, &life_spell).unwrap().unwrap();
        assert_eq!(life_spec.objects, vec![ObjectCost::LifePayment { amount: 2 }]);

        let zero_life_spell = AbilityIR {
            cost_schema: Some(json!({
                "additional_costs": [{
                    "schema_version": 1,
                    "kind": "fixed_life_payment",
                    "amount": 0
                }]
            })),
            ..life_spell.clone()
        };
        assert!(lower_spell_cost(&exile_ctx, &zero_life_spell).is_err());

        let fixed_tap_spell = AbilityIR {
            capability_dependencies: vec![
                TAP_CAPABILITY.to_string(),
                COLOR_TAP_CAPABILITY.to_string(),
            ],
            cost_schema: Some(json!({
                "additional_costs": [{
                    "schema_version": 5,
                    "kind": "fixed_tap",
                    "count": 2,
                    "permanent_types": ["creature"],
                    "colors_all": ["W"]
                }]
            })),
            ..exile_spell.clone()
        };
        let tap_spec = lower_spell_cost(&exile_ctx, &fixed_tap_spell).unwrap().unwrap();
        assert_eq!(tap_spec.objects.len(), 1);
        assert!(matches!(
            &tap_spec.objects[0],
            ObjectCost::Selected { term }
                if term.operation == SelectedOperation::Tap
                    && term.count == 2
                    && term.predicate.as_ref().is_some_and(|p| p.colors_all == [ManaColor::White])
        ));

        let combo_spell = AbilityIR {
            capability_dependencies: vec![
                EXILE_CAPABILITY.to_string(),
                LIFE_PAYMENT_CAPABILITY.to_string(),
            ],
            cost_schema: Some(json!({
                "additional_costs": [
                    {
                        "schema_version": 1,
                        "kind": "zone_change",
                        "operation": "exile_one_from_graveyard",
                        "count": 2,
                        "choice_field": "exile_cards",
                        "predicate": {
                            "zones": ["graveyard"],
                            "owner": "$actor",
                            "known_to_actor": true
                        }
                    },
                    {
                        "schema_version": 1,
                        "kind": "fixed_life_payment",
                        "amount": 3
                    }
                ]
            })),
            ..exile_spell.clone()
        };
        let combo_spec = lower_spell_cost(&exile_ctx, &combo_spell).unwrap().unwrap();
        assert_eq!(combo_spec.objects.len(), 2);
        assert_eq!(combo_spec.objects[1], ObjectCost::LifePayment { amount: 3 });

        let counter_spell = AbilityIR {
            cost_schema: Some(json!({
                "additional_costs": [{ "schema_version": 1, "kind": "counter_placement" }]
            })),
            ..exile_spell
        };
        assert!(
            lower_spell_cost(&exile_ctx, &counter_spell)
                .unwrap_err()
                .message
                .contains("CounterPlacement")
        );
    }

    #[test]
    fn lowers_zone_change_sacrifice_one_v1_and_rejects_adjacent_versions() {
        let rec = base_record("oid", "Sacrifice two creatures. Draw three cards.", Some("{1}{B}"));
        let sac_spell = AbilityIR {
            key: "oid:spell:front".to_string(),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![SACRIFICE_CAPABILITY.to_string()],
            cost_schema: Some(json!({
                "additional_costs": [{
                    "schema_version": 1,
                    "kind": "zone_change",
                    "operation": "sacrifice_one",
                    "count": 2,
                    "choice_field": "sacrifice_cards",
                    "predicate": {
                        "zones": ["battlefield"],
                        "controller": "$actor",
                        "known_to_actor": true,
                        "types_all": ["creature"]
                    }
                }]
            })),
            ..AbilityIR::default()
        };
        let prog = base_program(
            "oid",
            "Sacrifice two creatures. Draw three cards.",
            Some("{1}{B}"),
            vec![sac_spell.clone()],
        );
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let spec = lower_spell_cost(&ctx, &sac_spell).unwrap().unwrap();
        assert_eq!(spec.objects.len(), 1);
        assert!(matches!(
            &spec.objects[0],
            ObjectCost::Selected { term }
                if term.operation == SelectedOperation::Sacrifice
                    && term.access == PayerAccess::ControlledBattlefield
                    && term.source_relation == SourceRelation::Eligible
                    && term.count == 2
                    && term.predicate.as_ref().is_some_and(|p| p.types_all == [CardType::Creature])
        ));

        // Reject dynamic X sacrifice (v3 with count_parameter)
        let dynamic_x_sac = AbilityIR {
            cost_schema: Some(json!({
                "additional_costs": [{
                    "schema_version": 3,
                    "kind": "zone_change",
                    "operation": "sacrifice_one",
                    "count_parameter": "x",
                    "choice_field": "sacrifice_cards",
                    "predicate": {
                        "zones": ["battlefield"],
                        "controller": "$actor",
                        "known_to_actor": true,
                        "types_all": ["creature"]
                    }
                }]
            })),
            ..sac_spell.clone()
        };
        assert!(lower_spell_cost(&ctx, &dynamic_x_sac).is_err());

        // Reject damage-dealt-this-turn sacrifice (v9)
        let damage_dealt_sac = AbilityIR {
            cost_schema: Some(json!({
                "additional_costs": [{
                    "schema_version": 9,
                    "kind": "zone_change",
                    "operation": "sacrifice_one",
                    "count": 1,
                    "choice_field": "sacrifice_cards",
                    "predicate": {
                        "zones": ["battlefield"],
                        "controller": "$actor",
                        "known_to_actor": true,
                        "types_all": ["creature"]
                    }
                }]
            })),
            ..sac_spell
        };
        assert!(lower_spell_cost(&ctx, &damage_dealt_sac).is_err());
    }

    #[test]
    fn lowers_extended_mana_costs_and_rejects_mixed_x() {
        let hybrid_spell = AbilityIR {
            key: "oid:spell:front".to_string(),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            trust_level: "trusted".to_string(),
            ..AbilityIR::default()
        };
        let rec = base_record("oid", "Hybrid test", Some("{1}{G/W}{U/P}{S}"));
        let prog = base_program(
            "oid",
            "Hybrid test",
            Some("{1}{G/W}{U/P}{S}"),
            vec![hybrid_spell.clone()],
        );
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let spec = lower_spell_cost(&ctx, &hybrid_spell).unwrap().unwrap();
        let ext = spec.extended_mana.expect("expected extended_mana");
        assert_eq!(ext.symbols.len(), 3);
        assert!(ext.has_hybrid());
        assert!(ext.has_phyrexian());
        assert!(ext.has_snow());

        let mixed_rec = base_record("oid", "Mixed X", Some("{X}{G/W}"));
        let mixed_prog = base_program(
            "oid",
            "Mixed X",
            Some("{X}{G/W}"),
            vec![hybrid_spell.clone()],
        );
        let mixed_ctx = LoweringContext::new(&mixed_rec, &mixed_prog, 6);
        assert!(
            lower_spell_cost(&mixed_ctx, &hybrid_spell)
                .unwrap_err()
                .message
                .contains("combined with")
        );
    }

    #[test]
    fn lowers_fixed_query_modifiers_and_rejects_unrepresented_floors_and_colors() {
        let rec = base_record("oid", "Spells cost {1} less.", Some("{2}"));
        let prog = base_program("oid", "Spells cost {1} less.", Some("{2}"), vec![]);
        let ctx = LoweringContext::new(&rec, &prog, 6);

        let v3_ab = AbilityIR {
            key: "oid:static:front:n1".to_string(),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string()],
            handlers: vec![json!({
                "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                "schema_version": 3,
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "modifier": {
                    "schema_version": 2,
                    "affected_controller": "source_controller",
                    "ordinal": "any",
                    "turn_relation": "any",
                    "cast_origin_zones": [],
                    "excluded_cast_origin_zones": [],
                    "minimum_mana_value": 4,
                    "predicates_any": [{ "types_all": ["creature"] }],
                    "mana_adjustment": [["GENERIC", -2]]
                }
            })],
            ..AbilityIR::default()
        };
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx, &v3_ab).unwrap()
        else {
            panic!("expected CastCost modifier");
        };
        assert_eq!(modifier.generic_reduction, 2);
        assert_eq!(modifier.predicate.mana_value, Some(ManaValueFilter::AtLeast(4)));

        let colored_ab = AbilityIR {
            handlers: vec![json!({
                "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                "schema_version": 3,
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "modifier": {
                    "schema_version": 2,
                    "affected_controller": "source_controller",
                    "ordinal": "any",
                    "turn_relation": "any",
                    "cast_origin_zones": [],
                    "excluded_cast_origin_zones": [],
                    "predicates_any": [{ "types_all": ["creature"] }],
                    "mana_adjustment": [["G", -1]]
                }
            })],
            ..v3_ab.clone()
        };
        assert!(
            lower_cost_modifier(&ctx, &colored_ab)
                .unwrap_err()
                .message
                .contains("color-specific")
        );

        let floor_ab = AbilityIR {
            capability_dependencies: vec![SPELL_MANA_FLOOR_CAPABILITY.to_string()],
            handlers: vec![json!({
                "handler_id": SPELL_MANA_FLOOR_HANDLER_ID,
                "schema_version": 1,
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "requires_complete_card_program": true,
                "floor": { "schema_version": 1, "minimum_mana": 3 }
            })],
            ..v3_ab.clone()
        };
        assert!(
            lower_cost_modifier(&ctx, &floor_ab)
                .unwrap_err()
                .message
                .contains("floor")
        );

        let cond_ab = AbilityIR {
            handlers: vec![json!({
                "handler_id": CONDITIONAL_SPELL_COST_HANDLER_ID,
                "schema_version": 4,
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "modifier": {},
                "source_condition": {}
            })],
            ..v3_ab.clone()
        };
        assert!(
            lower_cost_modifier(&ctx, &cond_ab)
                .unwrap_err()
                .message
                .contains("source_condition")
        );

        let chosen_ab = AbilityIR {
            handlers: vec![json!({
                "handler_id": CHOSEN_TYPE_CAST_COST_HANDLER_ID,
                "schema_version": 1,
                "event": FIXED_SPELL_COST_REDUCTION_EVENT
            })],
            ..v3_ab
        };
        assert!(
            lower_cost_modifier(&ctx, &chosen_ab)
                .unwrap_err()
                .message
                .contains("chosen_type")
        );
    }

    #[test]
    fn lowers_object_mana_adjustment_with_minimum_spell_power_and_rejects_adjacent() {
        let rec = base_record(
            "oid",
            "Creature spells you cast with power 4 or greater cost {2} less to cast.",
            Some("{3}{G}"),
        );
        let prog = base_program(
            "oid",
            "Creature spells you cast with power 4 or greater cost {2} less to cast.",
            Some("{3}{G}"),
            vec![],
        );
        let ctx = LoweringContext::new(&rec, &prog, 6);

        let base_ab = AbilityIR {
            key: "oid:static:front:n1".to_string(),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![
                FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string(),
                MINIMUM_SPELL_POWER_CAPABILITY.to_string(),
            ],
            handlers: vec![json!({
                "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                "schema_version": 3,
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "modifier": {
                    "schema_version": 4,
                    "affected_controller": "source_controller",
                    "ordinal": "any",
                    "turn_relation": "any",
                    "cast_origin_zones": [],
                    "excluded_cast_origin_zones": [],
                    "minimum_mana_value": null,
                    "maximum_mana_value": null,
                    "minimum_spell_power": 4,
                    "multiplier": null,
                    "predicates_any": [{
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
                        "types_all": ["creature"],
                        "types_any": [],
                        "zones": []
                    }],
                    "mana_adjustment": { "GENERIC": -2 }
                }
            })],
            ..AbilityIR::default()
        };

        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx, &base_ab).unwrap()
        else {
            panic!("expected CastCost modifier");
        };
        assert_eq!(modifier.generic_reduction, 2);
        assert_eq!(modifier.predicate.power, Some(PowerBound::AtLeast(4)));
        assert_eq!(modifier.predicate.types_all, vec![CardType::Creature]);

        let multi_ab = AbilityIR {
            handlers: vec![json!({
                "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                "schema_version": 3,
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "modifier": {
                    "schema_version": 4,
                    "affected_controller": "source_controller",
                    "ordinal": "any",
                    "turn_relation": "any",
                    "cast_origin_zones": [],
                    "excluded_cast_origin_zones": [],
                    "minimum_spell_power": 4,
                    "predicates_any": [{ "types_all": ["creature"] }],
                    "mana_adjustment": { "GENERIC": -2, "G": -1 }
                }
            })],
            ..base_ab.clone()
        };
        assert!(lower_cost_modifier(&ctx, &multi_ab).is_err());

        let colored_obj_ab = AbilityIR {
            handlers: vec![json!({
                "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                "schema_version": 3,
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "modifier": {
                    "schema_version": 4,
                    "affected_controller": "source_controller",
                    "ordinal": "any",
                    "turn_relation": "any",
                    "cast_origin_zones": [],
                    "excluded_cast_origin_zones": [],
                    "minimum_spell_power": 4,
                    "predicates_any": [{ "types_all": ["creature"] }],
                    "mana_adjustment": { "G": -1 }
                }
            })],
            ..base_ab.clone()
        };
        assert!(
            lower_cost_modifier(&ctx, &colored_obj_ab)
                .unwrap_err()
                .message
                .contains("color-specific")
        );

        let zero_obj_ab = AbilityIR {
            handlers: vec![json!({
                "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                "schema_version": 3,
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "modifier": {
                    "schema_version": 4,
                    "affected_controller": "source_controller",
                    "ordinal": "any",
                    "turn_relation": "any",
                    "cast_origin_zones": [],
                    "excluded_cast_origin_zones": [],
                    "minimum_spell_power": 4,
                    "predicates_any": [{ "types_all": ["creature"] }],
                    "mana_adjustment": { "GENERIC": 0 }
                }
            })],
            ..base_ab
        };
        assert!(lower_cost_modifier(&ctx, &zero_obj_ab).is_err());
    }

    #[test]
    fn lowers_public_count_reduction_with_token_qualifier_on_v6_and_rejects_v5() {
        let rec = base_record(
            "oid",
            "This spell costs {1} less to cast for each token you control.",
            Some("{4}{G}"),
        );
        let prog = base_program(
            "oid",
            "This spell costs {1} less to cast for each token you control.",
            Some("{4}{G}"),
            vec![],
        );
        let ab = AbilityIR {
            key: "oid:static:front:n1".to_string(),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
            active_zone: "all".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string()],
            handlers: vec![json!({
                "handler_id": SELF_SPELL_COST_REDUCTION_HANDLER_ID,
                "schema_version": 1,
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "reduction": {
                    "schema_version": 1,
                    "terms": [{
                        "schema_version": 1,
                        "reduction": { "GENERIC": 1 },
                        "metric": {
                            "color": null,
                            "kind": "object_count",
                            "maximum": null,
                            "minimum": null,
                            "queries": [{
                                "query": {
                                    "token": true,
                                    "types_all": ["creature"]
                                },
                                "schema_version": 1,
                                "scope": "controller_zone"
                            }],
                            "require_all": false,
                            "schema_version": 1,
                            "turn_fact": null
                        }
                    }]
                }
            })],
            ..AbilityIR::default()
        };

        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &ab).unwrap()
        else {
            panic!("expected CastCost modifier");
        };
        let qty = modifier.quantity.expect("expected count quantity");
        assert_eq!(qty.predicate.token, Some(true));
        assert_eq!(qty.predicate.types_all, vec![CardType::Creature]);

        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        assert!(lower_cost_modifier(&ctx_v5, &ab).is_err());
    }

    #[test]
    fn lowers_multi_x_and_permanent_spell_x_on_v6_and_rejects_adjacent() {
        // Multi-X spell (e.g. Empty the Pits: {X}{X}{B}{B}{B}{B})
        let multi_x_spell = AbilityIR {
            key: "oid:spell:front".to_string(),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![DECLARED_AMOUNT_CAPABILITY.to_string()],
            ..AbilityIR::default()
        };
        let multi_rec = base_record("oid", "Create X 2/2 tokens.", Some("{X}{X}{B}{B}{B}{B}"));
        let multi_prog = base_program(
            "oid",
            "Create X 2/2 tokens.",
            Some("{X}{X}{B}{B}{B}{B}"),
            vec![multi_x_spell.clone()],
        );
        let spec = lower_spell_cost(&LoweringContext::new(&multi_rec, &multi_prog, 6), &multi_x_spell)
            .unwrap()
            .expect("expected CostSpec");
        assert_eq!(spec.x_units, 2);
        assert!(spec.extended_mana.is_none());

        // Reject multi-X on schema v5
        assert!(
            lower_spell_cost(&LoweringContext::new(&multi_rec, &multi_prog, 5), &multi_x_spell)
                .is_err()
        );

        // Permanent spell X cost binding without declared_effect_amount (e.g. Ivy Elemental)
        let perm_x_spell = AbilityIR {
            key: "oid:spell:front".to_string(),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("battlefield".to_string()),
            trust_level: "trusted".to_string(),
            ..AbilityIR::default()
        };
        let perm_rec = base_record("oid", "Enters with X +1/+1 counters.", Some("{X}{G}"));
        let perm_prog = base_program(
            "oid",
            "Enters with X +1/+1 counters.",
            Some("{X}{G}"),
            vec![perm_x_spell.clone()],
        );
        let perm_spec = lower_spell_cost(&LoweringContext::new(&perm_rec, &perm_prog, 6), &perm_x_spell)
            .unwrap()
            .expect("expected CostSpec");
        assert_eq!(perm_spec.x_units, 1);

        // Reject permanent X without declared_effect_amount on schema v5
        assert!(
            lower_spell_cost(&LoweringContext::new(&perm_rec, &perm_prog, 5), &perm_x_spell)
                .is_err()
        );

        // Reject instant/sorcery X without declared_effect_amount even on schema v6
        let non_perm_no_cap = AbilityIR {
            destination: Some("graveyard".to_string()),
            ..perm_x_spell
        };
        let non_perm_rec = base_record("oid", "Draw X cards.", Some("{X}{U}"));
        let non_perm_prog = base_program(
            "oid",
            "Draw X cards.",
            Some("{X}{U}"),
            vec![non_perm_no_cap.clone()],
        );
        assert!(
            lower_spell_cost(
                &LoweringContext::new(&non_perm_rec, &non_perm_prog, 6),
                &non_perm_no_cap,
            )
            .is_err()
        );
    }

    #[test]
    fn lowers_exile_from_hand_and_exile_from_battlefield() {
        let rec = base_record("oid", "Exile a card from your hand.", Some("{1}{U}"));
        let exile_hand_spell = AbilityIR {
            key: "oid:spell:front".to_string(),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![EXILE_CAPABILITY.to_string()],
            cost_schema: Some(json!({
                "additional_costs": [{
                    "schema_version": 1,
                    "kind": "zone_change",
                    "operation": "exile_one_from_hand",
                    "count": 1,
                    "choice_field": "exile_cards",
                    "predicate": {
                        "zones": ["hand"],
                        "owner": "$actor",
                        "known_to_actor": true
                    }
                }]
            })),
            ..AbilityIR::default()
        };
        let prog = base_program(
            "oid",
            "Exile a card from your hand.",
            Some("{1}{U}"),
            vec![exile_hand_spell.clone()],
        );
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let spec = lower_spell_cost(&ctx, &exile_hand_spell)
            .unwrap()
            .expect("expected CostSpec");
        assert_eq!(
            spec.objects,
            vec![ObjectCost::Selected {
                term: SelectedCost {
                    operation: SelectedOperation::Exile,
                    access: PayerAccess::OwnHand,
                    source_relation: SourceRelation::Another,
                    count: 1,
                    predicate: None,
                }
            }]
        );

        let exile_bf_spell = AbilityIR {
            cost_schema: Some(json!({
                "additional_costs": [{
                    "schema_version": 1,
                    "kind": "zone_change",
                    "operation": "exile_one_from_battlefield",
                    "count": 1,
                    "choice_field": "exile_cards",
                    "predicate": {
                        "zones": ["battlefield"],
                        "controller": "$actor",
                        "known_to_actor": true,
                        "types_all": ["creature"]
                    }
                }]
            })),
            ..exile_hand_spell.clone()
        };
        let bf_spec = lower_spell_cost(&ctx, &exile_bf_spell)
            .unwrap()
            .expect("expected CostSpec");
        assert_eq!(bf_spec.objects.len(), 1);
        assert!(matches!(
            &bf_spec.objects[0],
            ObjectCost::Selected { term }
                if term.operation == SelectedOperation::Exile
                    && term.access == PayerAccess::ControlledBattlefield
                    && term.source_relation == SourceRelation::Eligible
                    && term.count == 1
                    && term.predicate.as_ref().is_some_and(|p| p.types_all == [CardType::Creature])
        ));

        // Reject exile from battlefield without controller: "$actor" or on schema v5
        let bad_exile_bf = AbilityIR {
            cost_schema: Some(json!({
                "additional_costs": [{
                    "schema_version": 1,
                    "kind": "zone_change",
                    "operation": "exile_one_from_battlefield",
                    "count": 1,
                    "choice_field": "exile_cards",
                    "predicate": {
                        "zones": ["battlefield"],
                        "owner": "$actor",
                        "known_to_actor": true
                    }
                }]
            })),
            ..exile_hand_spell
        };
        assert!(lower_spell_cost(&ctx, &bad_exile_bf).is_err());
        assert!(lower_spell_cost(&LoweringContext::new(&rec, &prog, 5), &exile_bf_spell).is_err());
    }

    #[test]
    fn lowers_return_one_to_owner_hand_and_rejects_invalid() {
        let rec = base_record(
            "oid",
            "As an additional cost to cast this spell, return a land you control to its owner's hand.",
            Some("{U}{U}"),
        );
        let bounce_spell = AbilityIR {
            key: "oid:spell:front".to_string(),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![RETURN_TO_OWNER_HAND_CAPABILITY.to_string()],
            cost_schema: Some(json!({
                "additional_costs": [{
                    "schema_version": 1,
                    "kind": "zone_change",
                    "operation": "return_one_to_owner_hand",
                    "count": 1,
                    "choice_field": "return_cards",
                    "predicate": {
                        "zones": ["battlefield"],
                        "controller": "$actor",
                        "known_to_actor": true,
                        "types_all": ["land"]
                    }
                }]
            })),
            ..AbilityIR::default()
        };
        let prog = base_program("oid", &rec.oracle_text, Some("{U}{U}"), vec![bounce_spell.clone()]);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let spec = lower_spell_cost(&ctx, &bounce_spell)
            .unwrap()
            .expect("expected CostSpec");
        assert_eq!(spec.objects.len(), 1);
        assert!(matches!(
            &spec.objects[0],
            ObjectCost::Selected { term }
                if term.operation == SelectedOperation::ReturnToOwnerHand
                    && term.access == PayerAccess::ControlledBattlefield
                    && term.source_relation == SourceRelation::Eligible
                    && term.count == 1
                    && term.predicate.as_ref().is_some_and(|p| p.types_all == [CardType::Land])
        ));

        let no_cap = AbilityIR {
            capability_dependencies: Vec::new(),
            ..bounce_spell.clone()
        };
        assert!(lower_spell_cost(&ctx, &no_cap).is_err());
        assert!(lower_spell_cost(&LoweringContext::new(&rec, &prog, 5), &bounce_spell).is_err());

        let wrong_choice = AbilityIR {
            cost_schema: Some(json!({
                "additional_costs": [{
                    "schema_version": 1,
                    "kind": "zone_change",
                    "operation": "return_one_to_owner_hand",
                    "count": 1,
                    "choice_field": "exile_cards",
                    "predicate": {
                        "zones": ["battlefield"],
                        "controller": "$actor",
                        "known_to_actor": true
                    }
                }]
            })),
            ..bounce_spell
        };
        assert!(lower_spell_cost(&ctx, &wrong_choice).is_err());
    }

    #[test]
    fn lowers_self_public_opponents_scope_power_filter_and_v2_state_predicates() {
        let rec = base_record("oid", "Self reduction test", Some("{6}{G}"));
        let prog = base_program("oid", "Self reduction test", Some("{6}{G}"), vec![]);
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);

        let make_ab = |metric: Value| AbilityIR {
            key: "oid:static:front:n1".to_string(),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
            active_zone: "all".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string()],
            handlers: vec![json!({
                "handler_id": SELF_SPELL_COST_REDUCTION_HANDLER_ID,
                "schema_version": 1,
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "reduction": {
                    "schema_version": 1,
                    "terms": [{
                        "schema_version": 1,
                        "reduction": { "GENERIC": 1 },
                        "metric": metric
                    }]
                }
            })],
            ..AbilityIR::default()
        };

        // Primeval Protector: opponents_combined scope
        let opp_ab = make_ab(json!({
            "color": null,
            "kind": "object_count",
            "maximum": null,
            "minimum": null,
            "queries": [{
                "query": { "types_all": ["creature"], "zones": ["battlefield"] },
                "schema_version": 1,
                "scope": "opponents_combined"
            }],
            "require_all": false,
            "schema_version": 1,
            "turn_fact": null
        }));
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &opp_ab).unwrap()
        else {
            panic!("expected CastCost modifier");
        };
        assert_eq!(
            modifier.quantity.unwrap().predicate.controller,
            ControllerRelation::Opponent
        );
        assert!(lower_cost_modifier(&ctx_v5, &opp_ab).is_err());

        // Spectral Denial: numeric_characteristic power >= 4
        let power_ab = make_ab(json!({
            "color": null,
            "kind": "object_count",
            "maximum": null,
            "minimum": null,
            "queries": [{
                "query": {
                    "types_all": ["creature"],
                    "zones": ["battlefield"],
                    "numeric_characteristic": {
                        "characteristic": "power",
                        "comparison": "at_least",
                        "value": 4
                    }
                },
                "schema_version": 1,
                "scope": "controller_zone"
            }],
            "require_all": false,
            "schema_version": 1,
            "turn_fact": null
        }));
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &power_ab).unwrap()
        else {
            panic!("expected CastCost modifier");
        };
        assert_eq!(
            modifier.quantity.unwrap().predicate.power,
            Some(PowerBound::AtLeast(4))
        );
        assert!(lower_cost_modifier(&ctx_v5, &power_ab).is_err());

        // Hamza: schema_version 2 object_count with +1/+1 counter state_predicate
        let counter_ab = make_ab(json!({
            "color": null,
            "counter_name": null,
            "kind": "object_count",
            "maximum": null,
            "minimum": null,
            "queries": [{
                "query": {
                    "types_all": ["creature"],
                    "zones": ["battlefield"],
                    "state_predicate": {
                        "counter_name": "+1/+1",
                        "entered_this_turn": false,
                        "minimum_counter_count": 1,
                        "tapped": null
                    }
                },
                "schema_version": 1,
                "scope": "controller_zone"
            }],
            "require_all": false,
            "schema_version": 2,
            "turn_fact": null
        }));
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &counter_ab).unwrap()
        else {
            panic!("expected CastCost modifier");
        };
        assert!(
            modifier
                .quantity
                .unwrap()
                .predicate
                .state_predicate
                .and_then(|s| s.counter_minimum)
                .is_some_and(|c| c.counter_name == "+1/+1" && c.minimum == 1)
        );
        assert!(lower_cost_modifier(&ctx_v5, &counter_ab).is_err());

        // Embercleave: schema_version 2 object_count with attacking: true
        let attacking_ab = make_ab(json!({
            "color": null,
            "counter_name": null,
            "kind": "object_count",
            "maximum": null,
            "minimum": null,
            "queries": [{
                "query": {
                    "types_all": ["creature"],
                    "zones": ["battlefield"],
                    "state_predicate": {
                        "attacking": true,
                        "blocking": null,
                        "modified": null,
                        "monstrous": null
                    }
                },
                "schema_version": 1,
                "scope": "controller_zone"
            }],
            "require_all": false,
            "schema_version": 2,
            "turn_fact": null
        }));
        assert!(lower_cost_modifier(&ctx_v6, &attacking_ab).unwrap().is_some());

        // Walking Skyscraper: modified: true must still fail closed
        let modified_ab = make_ab(json!({
            "color": null,
            "counter_name": null,
            "kind": "object_count",
            "maximum": null,
            "minimum": null,
            "queries": [{
                "query": {
                    "types_all": ["creature"],
                    "zones": ["battlefield"],
                    "state_predicate": { "modified": true }
                },
                "schema_version": 1,
                "scope": "controller_zone"
            }],
            "require_all": false,
            "schema_version": 2,
            "turn_fact": null
        }));
        assert!(lower_cost_modifier(&ctx_v6, &modified_ab).is_err());
    }

    #[test]
    fn lowers_fixed_query_predicates_any_union_on_v6_and_rejects_v5() {
        let rec = base_record("oid", "Historic spells you cast cost {1} less.", Some("{4}"));
        let prog = base_program("oid", &rec.oracle_text, Some("{4}"), vec![]);
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);

        let union_ab = AbilityIR {
            key: "oid:static:front:n1".to_string(),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string()],
            handlers: vec![json!({
                "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                "schema_version": 3,
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "modifier": {
                    "schema_version": 2,
                    "affected_controller": "source_controller",
                    "ordinal": "any",
                    "turn_relation": "any",
                    "cast_origin_zones": [],
                    "excluded_cast_origin_zones": [],
                    "predicates_any": [
                        { "types_all": ["artifact"], "zones": [] },
                        { "supertypes_all": ["legendary"], "zones": [] },
                        { "subtypes_all": ["saga"], "zones": [] }
                    ],
                    "mana_adjustment": { "GENERIC": -1 }
                }
            })],
            ..AbilityIR::default()
        };
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &union_ab).unwrap()
        else {
            panic!("expected CastCost modifier");
        };
        assert_eq!(modifier.generic_reduction, 1);
        assert_eq!(modifier.predicate.zones, vec![Zone::Stack]);
        assert_eq!(modifier.predicate.any_of.len(), 3);
        assert_eq!(modifier.predicate.any_of[0].types_all, vec![CardType::Artifact]);
        assert_eq!(modifier.predicate.any_of[1].legendary, Some(true));
        assert_eq!(modifier.predicate.any_of[2].subtypes_all, vec!["saga"]);

        assert!(lower_cost_modifier(&ctx_v5, &union_ab).is_err());

        // Reject > MAX_ANY_OF_BRANCHES
        let too_many: Vec<Value> = (0..=MAX_ANY_OF_BRANCHES)
            .map(|_| json!({ "types_all": ["artifact"], "zones": [] }))
            .collect();
        let over_ab = AbilityIR {
            handlers: vec![json!({
                "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                "schema_version": 3,
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "modifier": {
                    "schema_version": 2,
                    "affected_controller": "source_controller",
                    "ordinal": "any",
                    "turn_relation": "any",
                    "cast_origin_zones": [],
                    "excluded_cast_origin_zones": [],
                    "predicates_any": too_many,
                    "mana_adjustment": { "GENERIC": -1 }
                }
            })],
            ..union_ab
        };
        assert!(lower_cost_modifier(&ctx_v6, &over_ab).is_err());
    }

    #[test]
    fn lowers_tax_and_symmetrical_cast_cost_modifiers() {
        let rec = base_record("oid", "Spells cost {1} more to cast.", Some("{2}"));
        let prog = base_program("oid", "Spells cost {1} more to cast.", Some("{2}"), vec![]);
        let ctx = LoweringContext::new(&rec, &prog, 6);

        let base_ab = AbilityIR {
            key: "oid:static:front:n1".to_string(),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string()],
            handlers: vec![json!({
                "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                "schema_version": 3,
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "modifier": {
                    "schema_version": 2,
                    "affected_controller": "all_players",
                    "ordinal": "any",
                    "turn_relation": "any",
                    "cast_origin_zones": [],
                    "excluded_cast_origin_zones": [],
                    "predicates_any": [{ "types_all": [] }],
                    "mana_adjustment": { "GENERIC": 1 }
                }
            })],
            ..AbilityIR::default()
        };
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx, &base_ab).unwrap()
        else {
            panic!("expected CastCost modifier");
        };
        assert_eq!(modifier.affected_controller, AffectedSpellController::AllPlayers);
        assert_eq!(modifier.generic_increase, 1);
        assert_eq!(modifier.generic_reduction, 0);

        let opp_ab = AbilityIR {
            handlers: vec![json!({
                "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                "schema_version": 3,
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "modifier": {
                    "schema_version": 2,
                    "affected_controller": "source_opponents",
                    "ordinal": "any",
                    "turn_relation": "any",
                    "cast_origin_zones": [],
                    "excluded_cast_origin_zones": [],
                    "predicates_any": [{ "types_all": [] }],
                    "mana_adjustment": { "GENERIC": 2 }
                }
            })],
            ..base_ab.clone()
        };
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx, &opp_ab).unwrap()
        else {
            panic!("expected CastCost modifier");
        };
        assert_eq!(modifier.affected_controller, AffectedSpellController::Opponents);
        assert_eq!(modifier.generic_increase, 2);
        assert_eq!(modifier.generic_reduction, 0);

        let sym_discount_ab = AbilityIR {
            handlers: vec![json!({
                "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                "schema_version": 3,
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "modifier": {
                    "schema_version": 2,
                    "affected_controller": "all_players",
                    "ordinal": "any",
                    "turn_relation": "any",
                    "cast_origin_zones": [],
                    "excluded_cast_origin_zones": [],
                    "predicates_any": [{ "types_any": ["instant", "sorcery"] }],
                    "mana_adjustment": { "GENERIC": -2 }
                }
            })],
            ..base_ab.clone()
        };
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx, &sym_discount_ab).unwrap()
        else {
            panic!("expected CastCost modifier");
        };
        assert_eq!(modifier.affected_controller, AffectedSpellController::AllPlayers);
        assert_eq!(modifier.generic_reduction, 2);
        assert_eq!(modifier.generic_increase, 0);

        let unknown_ctrl_ab = AbilityIR {
            handlers: vec![json!({
                "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                "schema_version": 3,
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "modifier": {
                    "schema_version": 2,
                    "affected_controller": "target_player",
                    "ordinal": "any",
                    "turn_relation": "any",
                    "cast_origin_zones": [],
                    "excluded_cast_origin_zones": [],
                    "predicates_any": [{ "types_all": [] }],
                    "mana_adjustment": { "GENERIC": 1 }
                }
            })],
            ..base_ab.clone()
        };
        assert!(lower_cost_modifier(&ctx, &unknown_ctrl_ab).is_err());

        let zero_ab = AbilityIR {
            handlers: vec![json!({
                "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                "schema_version": 3,
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "modifier": {
                    "schema_version": 2,
                    "affected_controller": "all_players",
                    "ordinal": "any",
                    "turn_relation": "any",
                    "cast_origin_zones": [],
                    "excluded_cast_origin_zones": [],
                    "predicates_any": [{ "types_all": [] }],
                    "mana_adjustment": { "GENERIC": 0 }
                }
            })],
            ..base_ab
        };
        assert!(lower_cost_modifier(&ctx, &zero_ab).is_err());
    }

    #[test]
    fn permanent_printed_x_units_handles_v6_and_rejects_mixed_symbols() {
        let single_x = vec!["X".to_string()];
        let double_x = vec!["X".to_string(), "X".to_string()];
        let hybrid = vec!["W/U".to_string()];
        let mixed = vec!["X".to_string(), "G/P".to_string()];

        assert_eq!(permanent_printed_x_units(6, &single_x).unwrap(), 1);
        assert_eq!(permanent_printed_x_units(6, &double_x).unwrap(), 2);
        assert_eq!(permanent_printed_x_units(6, &[]).unwrap(), 0);
        assert_eq!(permanent_printed_x_units(6, &hybrid).unwrap(), 0);
        assert_eq!(permanent_printed_x_units(5, &single_x).unwrap(), 0);
        assert!(permanent_printed_x_units(6, &mixed).is_err());
    }
}
