//! Lower exact additional casting operands, printed mana prices, kicker,
//! repeatable multikicker add-ons, Escape lifecycles, and spell cost reductions.
//!
//! Directly reuses `_np_rules_native::game::artifacts::*` with zero mirror structs.
//! Ported from `scripts/native_pack/costs.py` and the cost-modifier path in
//! `scripts/native_pack/cast_permissions.py`.

pub(crate) mod announced_x;
pub(crate) mod energy;
pub(crate) mod multikicker;
pub(crate) mod reductions;
pub(crate) mod sacrifice;

pub(crate) mod additional;
mod declared_targets;
mod opponent_limits;
pub(crate) mod optional_life_color;
pub(crate) mod alternative;
pub(crate) mod splice;

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use super::cast_permissions::{
    REQUIRES_COMPLETE_CARD_PROGRAM_FIELD, closed_carrier, has_exact_keys, is_valid_instance_id,
    cleave_price, overload_price, validate_ab_line, validate_complete_card_carrier,
    verify_front_source_line,
};
use super::context::{
    LoweringContext, LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_i32,
    exact_str, exact_u16, exact_u32, is_version_one, keyword_from_name, mana_color_from_symbol,
};
use super::input::AbilityIR;
use super::predicates::{lower_object_predicate, lower_object_predicate_ext, parse_color};
use super::quantities::{lower_counter_kind, lower_public_condition};
use _np_rules_native::game::artifacts::action_targets::{AffectedSpellController, CastPriceRule};
use _np_rules_native::game::artifacts::cost::{
    BargainCostSpec, CasualtyCostSpec, ConspireCostSpec, CostSlotId, CostSpec, EntwineCostSpec,
    EscalateCostSpec,
    EscalateKind, ExtendedManaCost, GiftCostSpec, GiftKind, KickerEntryCounterSpec,
    KickerEntryKeyword, ModeId, ModeManaPriceSpec, ObjectCost, PaidEntryCopyCostSpec,
    PaidEntryCopyKeyword, RepeatableAddon, RepeatableModeSpec, ReplicateCostSpec,
    parse_special_mana_symbol,
};
use _np_rules_native::game::artifacts::object_predicate::{
    CombatStateFilter, ControllerRelation, DamageHistoryFilter, MAX_ANY_OF_BRANCHES,
    ManaValueFilter, ObjectPredicate, PowerBound,
};
use _np_rules_native::game::artifacts::quantity::{
    ConditionSubject, EffectiveStat, PublicCondition, QueryDomain, QueryQuantity, QueryReduction,
    TurnMetric, ZoneScope,
};
use _np_rules_native::game::artifacts::selected_cost::{
    PayerAccess, SelectedCost, SelectedOperation, SourceRelation,
};
use _np_rules_native::game::artifacts::{
    AbilityKind, CardType, CastCostModifier, Keyword, ManaColor, ManaCost,
};
use _np_rules_native::game::state::Zone;

const SACRIFICE_CAPABILITY: &str = "casting.additional_cost.fixed_sacrifice";
const DISCARD_CAPABILITY: &str = "casting.additional_cost.zone_change.fixed_discard";
const FIXED_DISCARD_SACRIFICE_CAPABILITY: &str = "casting.additional_cost.fixed_discard_sacrifice";
const AUTO_WHOLE_DISCARD_SACRIFICE_CAPABILITY: &str =
    "casting.additional_cost.automatic_whole_discard_sacrifice";
const EXILE_CAPABILITY: &str = "casting.additional_cost.zone_change.fixed_exile";
const RETURN_TO_OWNER_HAND_CAPABILITY: &str =
    "casting.additional_cost.zone_change.fixed_return_to_owner_hand";
const TAP_CAPABILITY: &str = "casting.additional_cost.fixed_tap";
const COLOR_TAP_CAPABILITY: &str = "casting.additional_cost.fixed_color_tap";
const FOUR_FLYING_TAP_CAPABILITY: &str = "casting.alternative_cost.white_and_four_flying_taps";
const LIFE_PAYMENT_CAPABILITY: &str = "casting.additional_cost.fixed_life_payment";
const ANNOUNCED_X_LIFE_CAPABILITY: &str = "casting.additional_cost.announced_x_life";

const SACRIFICE_COST_KIND: &str = "sacrifice";
const ZONE_CHANGE_COST_KIND: &str = "zone_change";
const TAP_COST_KIND: &str = "tap";
const TAP_ADDITIONAL_COST_KIND: &str = "fixed_tap";
const LIFE_PAYMENT_COST_KIND: &str = "fixed_life_payment";
const ANNOUNCED_X_LIFE_COST_KIND: &str = "announced_x_life";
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
mod kicker;
pub(crate) use kicker::selected_kicker;

const NONMANA_KICKER_HANDLER_ID: &str = "casting.kicker.fixed-nonmana.v1";
const KICKED_ENTRY_CAPABILITY_ID: &str = "replacement.kicker.fixed_entry";
const KICKED_ENTRY_HANDLER_ID: &str = "replacement.zone.kicked-entry.v1";

const MULTIKICKER_CAPABILITY: &str = "casting.multikicker.fixed_mana";
pub(super) const MULTIKICKER_COST_HANDLER: &str = "casting.multikicker.fixed-mana.v1";
const REPLICATE_CAPABILITY: &str = "casting.additional_cost.replicate_fixed_mana";
const PAID_ENTRY_COPY_CAPABILITY: &str = "casting.additional.paid_entry_copy";

const FIXED_CAST_LIFECYCLE_HANDLER_ID: &str = "casting.lifecycle.fixed-public.v1";
const FIXED_CAST_LIFECYCLE_CAPABILITY_ID: &str = "casting.lifecycle.fixed_public";
const FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID: &str = "casting.lifecycle.fixed_zone_cast";

const FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID: &str = "casting.cost.modifier.fixed_query";
const FIXED_SPELL_COST_REDUCTION_EVENT: &str = "cast.cost.modify";
const FIXED_SPELL_COST_REDUCTION_HANDLER_ID: &str = "modification.cast-cost.fixed-query.v1";
const CONDITIONAL_SPELL_COST_HANDLER_ID: &str = "modification.cast-cost.public-state.v1";
const FIXED_PUBLIC_STATE_CAPABILITY: &str = "continuous.characteristics.fixed_public_state";
const CHOSEN_TYPE_CAST_COST_HANDLER_ID: &str = "modification.cast-cost.chosen-creature-type.v1";
const MINIMUM_SPELL_POWER_CAPABILITY: &str = "casting.cost.modifier.minimum_spell_power";
const CONTROLLER_EXPERIENCE_COST_CAPABILITY: &str = "casting.cost.modifier.controller_experience";

const SPELL_MANA_FLOOR_HANDLER_ID: &str = "modification.cast-cost.untapped-mana-floor.v1";
const SPELL_MANA_FLOOR_CAPABILITY: &str = "casting.cost.minimum_mana.untapped_source";

const SELF_SPELL_COST_REDUCTION_CAPABILITY_ID: &str = "casting.cost.self_public_reduction";
const SELF_SPELL_COST_REDUCTION_HANDLER_ID: &str = "modification.cast-cost.self-public.v1";
const TARGETED_SELF_REDUCTION_CAPABILITY: &str = "casting.cost.self_target_generic_reduction";
const TARGETED_FIXED_GENERIC_CAPABILITY: &str = "casting.cost.targeted_fixed_generic";
const SELF_DISTINCT_GRAVEYARD_CARD_TYPES_CAPABILITY: &str =
    "casting.cost.self_distinct_graveyard_card_types";
const PUBLIC_AGGREGATE_CAPABILITY: &str = "quantity_expression.public_characteristic_aggregate";
const DEVOTION_CAPABILITY: &str = "state_query.devotion.current";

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
/// Color array order matches `_np_rules_native::game::artifacts::ManaColor`: `[W, U, B, R, G, C]`.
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

pub fn fixed_life_kicker(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<u32>> {
    if ctx.schema_version < 6 || !ability.has_capability("casting.additional_cost.fixed_life_payment") {
        return Ok(None);
    }
    let Some(raw) = closed_carrier(ability, &[NONMANA_KICKER_HANDLER_ID],
        Some("cast.cost"), Some("all"),
        &["casting.kicker.fixed_nonmana", "casting.additional_cost.fixed_life_payment"],
    )? else { return Ok(None) };
    validate_complete_card_carrier(
        raw, &["handler_id", "schema_version", "event", REQUIRES_COMPLETE_CARD_PROGRAM_FIELD, "kicker"],
        NONMANA_KICKER_HANDLER_ID, "cast.cost", "Life kicker",
    )?;
    let spec = raw["kicker"].as_object().ok_or_else(|| LoweringError::native("missing life kicker operands"))?;
    if !has_exact_keys(spec, &["schema_version", "ability_id", "line_index", "oracle_line",
        "cost_text", "mana_cost", "additional_costs"])
        || !is_version_one(&spec["schema_version"])
        || checked_mana_vector(&spec["mana_cost"], true, "Life kicker")? != (ManaCost { generic: 0, colored: [0; 6] })
    {
        return Err(LoweringError::native("unrepresented life kicker descriptor"));
    }
    let (line, oracle_line) = validate_ab_line(spec, "Life kicker")?;
    let index = usize::try_from(line - 1).map_err(|_| LoweringError::native("invalid life kicker line"))?;
    let face = ctx.face.ok_or_else(|| LoweringError::native("life kicker lacks its source face"))?;
    let [additional] = spec["additional_costs"].as_array().map(Vec::as_slice).unwrap_or_default()
        else { return Err(LoweringError::native("life kicker requires one payment")) };
    let amount = exact_u32(&additional["amount"], "Life kicker amount")?;
    let printed_cost = format!("Pay {amount} life");
    if amount == 0 || amount > i32::MAX as u32
        || additional != &serde_json::json!({"kind":"fixed_life_payment", "amount":amount, "schema_version":1})
        || spec["cost_text"] != printed_cost.as_str()
        || face.oracle_text.lines().nth(index) != Some(oracle_line)
        || !oracle_line.strip_prefix(&format!("Kicker—{printed_cost}")).is_some_and(|rest| rest == "." || rest.starts_with(". ("))
    {
        return Err(LoweringError::native("life kicker does not match the exact printed payment"));
    }
    Ok(Some(amount))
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

pub(crate) struct VerifiedReplicate {
    pub(crate) addon: RepeatableAddon,
    pub(crate) spec: ReplicateCostSpec,
}

pub(crate) fn verified_replicate_addon(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<VerifiedReplicate>> {
    if ctx.schema_version < 6 || ability.event != "cast.cost" || ability.active_zone != "all" {
        return Ok(None);
    }
    let Some(descriptor) = closed_carrier(
        ability,
        &[additional::REPLICATE_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &[REPLICATE_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    let parsed = additional::parse_replicate_handler(ctx.schema_version, descriptor)?;
    if parsed.aura_spell == Some(true) {
        return Err(LoweringError::native(
            "Replicate handler with aura_spell=true is not yet admitted",
        ));
    }
    let is_nonzero = parsed.requirements.generic > 0
        || parsed.requirements.colored.iter().any(|&c| c > 0);
    if !is_nonzero {
        return Err(LoweringError::native(
            "Native replicate requires a nonzero mana cost",
        ));
    }
    let spec = ReplicateCostSpec {
        instance_id: parsed.instance_id,
        slot: CostSlotId(0),
    };
    spec.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(VerifiedReplicate {
        addon: RepeatableAddon {
            slot: CostSlotId(0),
            mana: parsed.requirements,
        },
        spec,
    }))
}

/// Validate one attached fixed-mana Replicate cast-cost carrier (CR 702.56).
pub fn replicate_addon(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<RepeatableAddon>> {
    Ok(verified_replicate_addon(ctx, ability)?.map(|binding| binding.addon))
}

fn verified_repeatable_replicate(
    ctx: &LoweringContext<'_>,
) -> LoweringResult<Option<VerifiedReplicate>> {
    if ctx.schema_version < 6 {
        return Ok(None);
    }
    let mut found: Option<VerifiedReplicate> = None;
    for source in &ctx.program.abilities {
        if !ctx.is_current_face(source) {
            continue;
        }
        let Some(binding) = verified_replicate_addon(ctx, source)? else {
            continue;
        };
        if ctx.face.is_none() || ctx.record.layout != "normal" || !ctx.record.faces.is_empty() {
            return Err(LoweringError::native(
                "Native replicate requires a single normal verified face",
            ));
        }
        if found.is_some() {
            return Err(LoweringError::native(
                "Native price admits at most one replicate cast-cost carrier",
            ));
        }
        found = Some(binding);
    }
    Ok(found)
}

/// Verified fixed-mana Offspring (CR 702.175) or Squad (CR 702.157) binding.
pub(crate) struct VerifiedPaidEntryCopy {
    pub(crate) addon: RepeatableAddon,
    pub(crate) spec: PaidEntryCopyCostSpec,
}

/// Validate one attached fixed-mana `casting.additional.paid-entry-copy.v1` carrier.
pub(crate) fn paid_entry_copy_binding(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<VerifiedPaidEntryCopy>> {
    if ctx.schema_version < 6 || ability.event != "cast.cost" || ability.active_zone != "all" {
        return Ok(None);
    }
    let Some(descriptor) = closed_carrier(
        ability,
        &[super::entry::paid_copy::PAID_ENTRY_COPY_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &[PAID_ENTRY_COPY_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    let parsed = super::entry::paid_copy::parse_paid_entry_copy_handler(ctx.schema_version, descriptor)?;
    if parsed.exile_graveyard_per_payment.is_some() {
        return Err(LoweringError::native(
            "Paid entry copy v2 (exile_graveyard_per_payment) is not yet admitted",
        ));
    }
    let is_nonzero = parsed.requirements.generic > 0
        || parsed.requirements.colored.iter().any(|&c| c > 0);
    if !is_nonzero {
        return Err(LoweringError::native(
            "Native paid entry copy requires a nonzero mana cost",
        ));
    }
    let keyword = match parsed.keyword {
        super::entry::paid_copy::PaidEntryCopyKeyword::Offspring => PaidEntryCopyKeyword::Offspring,
        super::entry::paid_copy::PaidEntryCopyKeyword::Squad => PaidEntryCopyKeyword::Squad,
    };
    let spec = PaidEntryCopyCostSpec {
        instance_id: parsed.instance_id,
        keyword,
        slot: CostSlotId(0),
    };
    spec.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(VerifiedPaidEntryCopy {
        addon: RepeatableAddon {
            slot: CostSlotId(0),
            mana: parsed.requirements,
        },
        spec,
    }))
}

fn verified_repeatable_paid_entry_copy(
    ctx: &LoweringContext<'_>,
) -> LoweringResult<Option<VerifiedPaidEntryCopy>> {
    if ctx.schema_version < 6 {
        return Ok(None);
    }
    let mut found: Option<VerifiedPaidEntryCopy> = None;
    for source in &ctx.program.abilities {
        if !ctx.is_current_face(source) {
            continue;
        }
        let Some(binding) = paid_entry_copy_binding(ctx, source)? else {
            continue;
        };
        if ctx.face.is_none() || ctx.record.layout != "normal" || !ctx.record.faces.is_empty() {
            return Err(LoweringError::native(
                "Native paid entry copy requires a single normal verified face",
            ));
        }
        if found.is_some() {
            return Err(LoweringError::native(
                "Native price admits at most one paid entry copy cast-cost carrier",
            ));
        }
        found = Some(binding);
    }
    Ok(found)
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
    if !has_exact_keys(
        descriptor,
        &["handler_id", "schema_version", "event", "entry"],
    ) || exact_str(&descriptor["handler_id"], "Native kicked entry")? != KICKED_ENTRY_HANDLER_ID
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
        if ctx.is_current_face(source)
            && (ordinary_kicker(ctx, source)?.is_some() || fixed_life_kicker(ctx, source)?.is_some()
                || selected_kicker(ctx, source)?.is_some())
        {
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
        if descriptor.get("schema_version").and_then(Value::as_u64) == Some(9) {
            let mut ordinary = descriptor.clone();
            ordinary.insert("schema_version".into(), Value::from(1));
            let ObjectCost::Selected { mut term } = lower_sacrifice_cost(&ordinary, schema_version, true)?
            else { return Err(LoweringError::native("damage sacrifice requires a creature")); };
            let mut predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..Default::default()
            };
            if term.count != 1 || term.predicate.as_ref() != Some(&predicate) {
                return Err(LoweringError::native("damage sacrifice requires exactly one creature"));
            }
            predicate.damage_history = Some(DamageHistoryFilter::DealtDamage);
            term.predicate = Some(predicate);
            term.validate().map_err(|e| LoweringError::native(e.to_string()))?;
            return Ok(ObjectCost::Selected { term });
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
        &[
            "schema_version",
            "kind",
            "count",
            "choice_field",
            "predicate",
        ],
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
    if schema_version < 6 || zones.is_none() || controller != Some("$actor") || known != Some(true)
    {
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
    if schema_version >= 6
        && descriptor.get("schema_version").and_then(Value::as_u64) == Some(3)
        && has_exact_keys(
            descriptor,
            &[
                "schema_version",
                "kind",
                "operation",
                "count_parameter",
                "choice_field",
                "predicate",
            ],
        )
        && exact_str(&descriptor["kind"], "discard cost")? == ZONE_CHANGE_COST_KIND
        && exact_str(&descriptor["operation"], "discard cost operation")? == DISCARD_ONE_COST
        && exact_str(&descriptor["choice_field"], "discard cost choice_field")? == "discard_cards"
        && exact_str(
            &descriptor["count_parameter"],
            "discard cost count_parameter",
        )? == "x"
    {
        return Err(LoweringError::native(
            "Announced-X discard additional cost (count_parameter=\"x\") has no ObjectCost::AnnouncedXDiscard variant yet",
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
    let predicate =
        if other_query_fields_are_default(raw_pred, &["zones", "owner", "known_to_actor"]) {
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
    let (
        access,
        expected_zone,
        expected_zone_name,
        source_relation,
        requires_controller,
        zone_error,
    ) = match operation {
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
        &[
            "schema_version",
            "kind",
            "count",
            "choice_field",
            "predicate",
        ],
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

fn parse_canonical_str_list<'a>(raw: &'a Value, label: &str) -> LoweringResult<Vec<&'a str>> {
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
                return Err(LoweringError::native("Color tap cannot specify colorless"));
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
                LoweringError::native(format!(
                    "Unsupported fixed_tap keyword {:?}",
                    raw_keywords[0]
                ))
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

fn lower_announced_x_life_cost(
    descriptor: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<ObjectCost> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "Announced X life additional costs require schema_version >= 6",
        ));
    }
    if !has_exact_keys(descriptor, &["schema_version", "kind", "parameter"])
        || !is_version_one(&descriptor["schema_version"])
        || exact_str(&descriptor["kind"], "announced X life cost")? != ANNOUNCED_X_LIFE_COST_KIND
        || exact_str(&descriptor["parameter"], "announced X life parameter")? != "x"
    {
        return Err(LoweringError::native(
            "Announced X life additional-cost descriptor fields are closed",
        ));
    }
    let cost = ObjectCost::AnnouncedXLife;
    cost.validate(false)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(cost)
}

pub(super) fn parse_extended_mana_cost(
    complex_symbols: &[String],
) -> LoweringResult<Option<ExtendedManaCost>> {
    if complex_symbols.is_empty() || complex_symbols.iter().all(|symbol| symbol == "X") {
        return Ok(None);
    }
    let mut symbols = Vec::with_capacity(complex_symbols.len());
    for raw in complex_symbols.iter().filter(|symbol| symbol.as_str() != "X") {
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

fn is_bound_x_ref(value: &Value) -> bool {
    matches!(value.as_str(), Some("$x" | "$X"))
}

fn has_closed_counter_aftermath(map: &Map<String, Value>) -> bool {
    let Some(items) = map.get("aftermath").and_then(Value::as_array) else {
        return false;
    };
    if items.len() != 1 {
        return false;
    }
    let Some(item) = items[0].as_object() else {
        return false;
    };
    item.get("kind").and_then(Value::as_str) == Some("place_counters")
        && item.get("subject").and_then(Value::as_str) == Some("$target.0")
        && item.get("placing_player").and_then(Value::as_str) == Some("$controller")
        && item.get("per_prevented").and_then(Value::as_u64) == Some(1)
        && item.get("fixed_amount").and_then(Value::as_u64) == Some(0)
        && item
            .get("counter_name")
            .and_then(Value::as_str)
            .is_some_and(|s| !s.is_empty())
}

fn is_cast_x_effect_amount_ref(value: &Value) -> bool {
    let Some(map) = value.as_object() else {
        return false;
    };
    if !has_exact_keys(map, &["coefficient", "kind", "schema_version"])
        || map.get("kind").and_then(Value::as_str) != Some("cast_x_effect_amount")
    {
        return false;
    }
    let Some(coeff) = map.get("coefficient").and_then(Value::as_i64) else {
        return false;
    };
    match map.get("schema_version").and_then(Value::as_u64) {
        Some(1) => matches!(coeff, -1 | 1),
        Some(2) => matches!(coeff, -3 | -2 | 2 | 3),
        _ => false,
    }
}

fn is_bound_neg_x_ref(value: &Value) -> bool {
    matches!(value.as_str(), Some("$neg_x"))
}

fn is_modify_stats_bound_x_ref(value: &Value) -> bool {
    is_bound_x_ref(value) || is_bound_neg_x_ref(value) || is_cast_x_effect_amount_ref(value)
}

fn has_modify_stats_bound_x(effects: &[Value]) -> bool {
    effects.iter().any(|node| {
        let Some(map) = node.as_object() else {
            return false;
        };
        map.get("op").and_then(Value::as_str) == Some("modify_stats_until_end_of_turn")
            && (map.get("power").is_some_and(is_modify_stats_bound_x_ref)
                || map.get("toughness").is_some_and(is_modify_stats_bound_x_ref))
    })
}

fn has_bound_announced_x_prevention_shield(ability: &AbilityIR) -> bool {
    if ability.trust_level != "trusted" || ability.requires_arbiter {
        return false;
    }
    if ability.template_id() == Some("divine-deflection-prevent-and-deal-v1") {
        return ability.has_capability("spell.prevent_next_x_damage_deal_prevented_to_any_target")
            && ability.effects.len() == 1
            && ability.effects[0].as_object().is_some_and(|map| {
                map.get("op").and_then(Value::as_str) == Some("divine_deflection_prevent_and_deal")
                    && map.get("version").and_then(Value::as_u64) == Some(1)
                    && map.get("player").and_then(Value::as_str) == Some("$controller")
            });
    }
    if !ability.has_capability("damage.prevention.persistent_amount") {
        return false;
    }
    ability.effects.iter().any(|node| {
        let Some(map) = node.as_object() else {
            return false;
        };
        let base_match = map.get("op").and_then(Value::as_str)
            == Some("create_damage_prevention_shield")
            && map.get("source").and_then(Value::as_str) == Some("$source")
            && map.get("duration").and_then(Value::as_str) == Some("until_end_of_turn")
            && map.get("mode").and_then(Value::as_str) == Some("amount")
            && map.get("amount").is_some_and(is_bound_x_ref)
            && matches!(
                map.get("subject").and_then(Value::as_str),
                Some("$controller" | "$source" | "$target.0")
            )
            && !map.contains_key("source_subject_version")
            && !map.contains_key("source_combat_direction");
        if !base_match {
            return false;
        }
        if !map.contains_key("aftermath") {
            return true;
        }
        map.get("subject").and_then(Value::as_str) == Some("$target.0")
            && has_closed_counter_aftermath(map)
    })
}

fn has_closed_multikicker_printed_x(ability: &AbilityIR) -> bool {
    if !ability.has_capability("casting.multikicker.fixed_mana")
        || !ability.has_capability("target.cardinality.multikicker_distinct")
        || ability.effects.len() != 1
        || !ability
            .target_schema
            .as_ref()
            .and_then(Value::as_object)
            .is_some_and(|obj| obj.contains_key("multikicker_target_cost"))
    {
        return false;
    }
    let Some(map) = ability.effects[0].as_object() else {
        return false;
    };
    if map.get("source").and_then(Value::as_str) != Some("$source")
        || map
            .get("multikicker_target_spell_version")
            .and_then(Value::as_u64)
            != Some(1)
    {
        return false;
    }
    match map.get("op").and_then(Value::as_str) {
        Some("damage_fixed_set") => ability.has_capability("damage.batch.fixed_set"),
        Some("place_counters_on_targets") => {
            ability.has_capability("counter.producer.fixed_permanent_target_set_effect")
        }
        _ => false,
    }
}

fn has_closed_printed_x_amount(ability: &AbilityIR) -> bool {
    if ability.trust_level != "trusted" || ability.requires_arbiter {
        return false;
    }
    match ability.template_id() {
        Some("temporary-target-interaction-v1") | Some("composed-spell-effect-sequence-v1") => {
            has_modify_stats_bound_x(&ability.effects)
        }
        Some("red-suns-zenith-damage-exile-shuffle-v1") => {
            ability.has_capability("spell.x_damage_any_target_die_exile_shuffle_self")
                && ability.effects.len() == 1
                && ability.effects[0].as_object().is_some_and(|map| {
                    map.get("op").and_then(Value::as_str)
                        == Some("red_suns_zenith_damage_exile_shuffle")
                        && map.get("version").and_then(Value::as_u64) == Some(1)
                        && map.get("player").and_then(Value::as_str) == Some("$controller")
                })
        }
        Some("damage-prevention-counter-aftermath-v1") => {
            has_bound_announced_x_prevention_shield(ability)
        }
        Some("divine-deflection-prevent-and-deal-v1") => {
            has_bound_announced_x_prevention_shield(ability)
        }
        Some("mill-drain-lilianas-indignation-v1") => {
            ability.has_capability("spell.mill_x.target_player_loses_2_per_creature")
                && ability.effects.len() == 1
                && ability.effects[0].as_object().is_some_and(|map| {
                    map.get("op").and_then(Value::as_str)
                        == Some("mill_x_target_player_loses_2_per_creature")
                        && map.get("player").and_then(Value::as_str) == Some("$controller")
                })
        }
        Some("legendary-sorcery-announced-x-each-target-v1") => {
            ability.has_capability("damage.batch.announced_x_each_target")
                && ability.effects.len() == 1
                && ability.effects[0].as_object().is_some_and(|map| {
                    map.get("op").and_then(Value::as_str) == Some("damage_fixed_set")
                        && map.get("source").and_then(Value::as_str) == Some("$source")
                        && map
                            .get("spell_x_each_target_version")
                            .and_then(Value::as_u64)
                            == Some(1)
                })
        }
        Some("spent-mana-color-count-result-v1") => {
            ability.has_capability("quantity_expression.spent_mana_color_count")
                && ability.effects.len() == 1
                && ability.effects[0].as_object().is_some_and(|map| {
                    map.get("op").and_then(Value::as_str) == Some("create_token")
                        && map
                            .get("quantity")
                            .and_then(Value::as_object)
                            .and_then(|q| q.get("origin"))
                            .and_then(Value::as_str)
                            == Some("cast_mana_color_count")
                })
        }
        Some("player-capped-reveal-until-lands-v3") => {
            is_player_capped_reveal_until_lands(ability)
        }
        Some("multikicker-distinct-targets-v1") => has_closed_multikicker_printed_x(ability),
        _ => false,
    }
}

fn is_player_capped_reveal_until_lands(ability: &AbilityIR) -> bool {
    ability.trust_level == "trusted"
        && !ability.requires_arbiter
        && ability.template_id() == Some("player-capped-reveal-until-lands-v3")
        && ability.has_capability("library.select.player_capped_announced_land_reveal")
        && ability.effects.len() == 1
        && ability.effects[0].as_object().is_some_and(|map| {
            map.get("op").and_then(Value::as_str) == Some("reveal_until_library_selection")
                && map.get("stop_count").and_then(Value::as_str) == Some("$x")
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
    if ctx.schema_version >= 6 {
        if ability.event != "resolve" || ability.active_zone != "stack" {
            return Err(LoweringError::native(
                "Printed X lacks a closed native amount and fixed target shape",
            ));
        }
        let x_units =
            crate::lowering::costs::announced_x::parse_printed_x_units_v6(ctx.schema_version, complex_symbols)?;
        return match ability.destination.as_deref() {
            Some("battlefield") => {
                let has_count_parameter = ability
                    .target_schema
                    .as_ref()
                    .and_then(Value::as_object)
                    .is_some_and(|obj| obj.contains_key("count_parameter"));
                if has_count_parameter {
                    return Err(LoweringError::native(
                        "Printed X permanent spell with count_parameter target shape has no CostSpec::target_shape field yet",
                    ));
                }
                Ok(x_units)
            }
            Some(dest @ ("graveyard" | "exile")) => {
                if x_units == 2 && dest == "graveyard"
                    && crate::lowering::instructions::give_control::has_paid_x_control_cohort(ability)
                {
                    return Ok(x_units);
                }
                if x_units == 1 && crate::lowering::instructions::counters_tokens::time_travel::has_announced_time_counter_modes(ability) {
                    return Ok(x_units);
                }
                if ability.target_schema.as_ref().is_some_and(super::targets::exact_stack_x_target) {
                    if x_units != 1 || !ability.has_capability("target.mana_value.announced_cast_x_equal")
                        || !ability.has_capability("stack.counter.effect")
                        || !ability.has_capability("target.revalidate_resolution")
                        || !matches!(ability.effects.as_slice(), [effect] if effect == &serde_json::json!({
                            "op":"counter_stack_target", "stack":"$target.0"
                        }))
                    {
                        return Err(LoweringError::native("stack X requires a closed counter"));
                    }
                    return Ok(x_units);
                }
                let spec = crate::lowering::costs::announced_x::parse_printed_x_spell_cost_spec(
                    ctx.schema_version,
                    complex_symbols,
                    dest,
                    &ability.capability_dependencies,
                    ability.target_schema.as_ref(),
                )?;
                match spec.target_shape {
                    crate::lowering::costs::announced_x::PrintedXTargetShape::FixedTargets => {
                        if ability.has_capability(DECLARED_AMOUNT_CAPABILITY)
                            || has_bound_announced_x_prevention_shield(ability)
                            || has_closed_printed_x_amount(ability)
                        {
                            Ok(spec.x_units)
                        } else {
                            Err(LoweringError::native(
                                "Printed X lacks a closed native amount and fixed target shape",
                            ))
                        }
                    }
                    crate::lowering::costs::announced_x::PrintedXTargetShape::DamageAllocation(alloc) => {
                        if alloc.schema_version != 2 || !ability.has_capability("damage.batch.announced_variable_allocation") {
                            return Err(LoweringError::native(
                                "Printed X allocation requires the declared V2 damage pool",
                            ));
                        }
                        let total = alloc.to_target_division_total()?;
                        if !matches!(total, _np_rules_native::game::artifacts::action_targets::TargetDivisionTotal::AnnouncedX {
                            increment: 0, double_from: None,
                        }) && !ability.target_schema.as_ref().is_some_and(|schema| {
                            schema["groups"].as_array().is_some_and(|groups| groups.len() == 1)
                                && matches!(ability.effects.as_slice(), [node] if
                                    node["op"] == "damage_fixed_set" && node["source"] == "$source"
                                    && node["announced_allocation"] == true
                                    && node["amount"] == schema["damage_allocation"])
                        }) {
                            return Err(LoweringError::native("scaled X allocation needs one matching effect and one target group"));
                        }
                        Ok(spec.x_units)
                    }
                    crate::lowering::costs::announced_x::PrintedXTargetShape::AnnouncedCountParameter(cp) => {
                        let _ = cp.to_target_count()?;
                        if ability.has_capability("target.cardinality.mana_announced_x")
                            || ability.has_capability(DECLARED_AMOUNT_CAPABILITY)
                        {
                            Ok(spec.x_units)
                        } else {
                            Err(LoweringError::native(format!(
                                "Printed X count_parameter (selection={:?}, x_units={}) lacks target.cardinality.mana_announced_x capability",
                                cp.selection, spec.x_units
                            )))
                        }
                    }
                    crate::lowering::costs::announced_x::PrintedXTargetShape::AnnouncedManaValueLimit(amvl) => {
                        use announced_x::{AnnouncedManaValueScope, ManaValueComparison};
                        use _np_rules_native::game::artifacts::object_predicate::TargetPredicateFilter;
                        let invalid = || LoweringError::native(
                            "announced_mana_value_limit requires a closed paid X target domain",
                        );
                        let scope = (amvl.schema_version, amvl.scope, amvl.comparison);
                        match scope {
                            (2, Some(AnnouncedManaValueScope::OwnGraveyardCreature), ManaValueComparison::AtMost)
                            | (5, Some(AnnouncedManaValueScope::NonlandPermanent), ManaValueComparison::Equal) =>
                                return paid_x_move_target_units(ctx, ability, amvl.scope, spec.x_units),
                            _ => {}
                        }
                        let (capability, filter) = match scope {
                            (1, None, ManaValueComparison::AtMost) => (
                                "target.mana_value.announced_cast_x",
                                TargetPredicateFilter::ManaValueAtMostAnnouncedX,
                            ),
                            (7, Some(AnnouncedManaValueScope::BattlefieldCreature), ManaValueComparison::Equal) => (
                                "target.mana_value.announced_cast_x_equal",
                                TargetPredicateFilter::ManaValueEqualsAnnouncedX,
                            ),
                            _ => return Err(invalid()),
                        };
                        if !ability.has_capability(capability)
                            || !ability.has_capability("target.revalidate_resolution")
                            || ability.trust_level != "trusted" || ability.requires_arbiter
                        {
                            return Err(invalid());
                        }
                        let schema = ability.target_schema.as_ref().ok_or_else(invalid)?;
                        let targets = super::targets::lower_targets(ctx, schema)?;
                        if !matches!(targets.as_slice(),
                            [_np_rules_native::game::artifacts::action_targets::TargetRequirement::Object { predicate }]
                            if predicate.target_predicate == Some(filter)
                                && predicate.zones == [Zone::Battlefield]
                                && predicate.types_any == [CardType::Creature])
                        {
                            return Err(invalid());
                        }
                        Ok(spec.x_units)
                    }
                }
            }
            _ => {
                let has_count_parameter = ability
                    .target_schema
                    .as_ref()
                    .and_then(Value::as_object)
                    .is_some_and(|obj| obj.contains_key("count_parameter"));
                if ability.has_capability(DECLARED_AMOUNT_CAPABILITY) && !has_count_parameter {
                    Ok(x_units)
                } else {
                    Err(LoweringError::native(
                        "Printed X lacks a closed native amount and fixed target shape",
                    ))
                }
            }
        };
    }
    let has_count_parameter = ability
        .target_schema
        .as_ref()
        .and_then(Value::as_object)
        .is_some_and(|obj| obj.contains_key("count_parameter"));
    let x_count = complex_symbols.iter().filter(|s| s.as_str() == "X").count();
    let all_x = x_count == complex_symbols.len();
    let has_declared_amount = ability.has_capability(DECLARED_AMOUNT_CAPABILITY);
    if ctx.schema_version < 4
        || !all_x
        || x_count != 1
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

/// X can determine which card may be moved even when the movement itself is fixed.
fn paid_x_move_target_units(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    scope: Option<announced_x::AnnouncedManaValueScope>,
    units: u16,
) -> LoweringResult<u16> {
    use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
    use _np_rules_native::game::artifacts::object_predicate::TargetPredicateFilter;
    use _np_rules_native::game::state::Zone;
    use announced_x::AnnouncedManaValueScope;
    use serde_json::json;

    let invalid = || LoweringError::native("paid X move differs from its exact target and result");
    if units != 1 || ability.trust_level != "trusted" || ability.requires_arbiter
        || ability.destination.as_deref() != Some("graveyard") || !ability.modes.is_empty()
    {
        return Err(invalid());
    }
    let targets = super::targets::lower_targets(ctx, ability.target_schema.as_ref().ok_or_else(invalid)?)?;
    let valid = match (scope, targets.as_slice(), ability.effects.as_slice()) {
        (Some(AnnouncedManaValueScope::OwnGraveyardCreature),
            [TargetRequirement::OwnGraveyard { predicate, maximum_mana_value: None }], [reanimate]) =>
            predicate.zones == [Zone::Graveyard] && predicate.types_any == [CardType::Creature]
                && predicate.target_predicate == Some(TargetPredicateFilter::ManaValueAtMostAnnouncedX)
                && ability.has_capability("target.mana_value.announced_own_graveyard_x")
                && ability.has_capability("zone.reanimate.fixed_target")
                && reanimate == &json!({
                    "op":"reanimate","card":"$target.0","controller":"$controller","tapped":false
                }),
        (Some(AnnouncedManaValueScope::NonlandPermanent),
            [TargetRequirement::Object { predicate }], [bounce, draw]) =>
            predicate.zones == [Zone::Battlefield] && predicate.types_none == [CardType::Land]
                && predicate.target_predicate == Some(TargetPredicateFilter::ManaValueEqualsAnnouncedX)
                && ability.has_capability("target.mana_value.announced_cast_x_equal")
                && ability.has_capability("target.revalidate_resolution")
                && bounce == &json!({"op":"bounce","card":"$target.0"})
                && draw == &json!({"op":"draw","player":"$controller","count":1,"private":true}),
        _ => false,
    };
    if !valid {
        return Err(invalid());
    }
    Ok(units)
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
    crate::lowering::costs::announced_x::parse_printed_x_units_v6(schema_version, complex_symbols)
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

fn parse_contiguous_mode_ids(
    raw: &Value,
    min_len: usize,
    label: &str,
) -> LoweringResult<Vec<ModeId>> {
    let items = raw
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an array")))?;
    if items.len() < min_len || items.len() > usize::from(u16::MAX) {
        return Err(LoweringError::native(format!(
            "{label} requires between {min_len} and {} modes, got {}",
            u16::MAX,
            items.len()
        )));
    }
    let mut mode_ids = Vec::with_capacity(items.len());
    for (idx, item) in items.iter().enumerate() {
        let token = exact_str(item, label)?;
        let expected = format!("mode_{}", idx + 1);
        if token != expected {
            return Err(LoweringError::native(format!(
                "{label}[{idx}] must be {expected:?}, got {token:?}"
            )));
        }
        let ordinal = u16::try_from(idx)
            .map_err(|_| LoweringError::native(format!("{label} ordinal exceeds u16")))?;
        mode_ids.push(ModeId(ordinal));
    }
    Ok(mode_ids)
}

fn validate_spell_cost_ability(ability: &AbilityIR, label: &str) -> LoweringResult<()> {
    if ability.event != "resolve"
        || ability.active_zone != "stack"
        || ability.trust_level != "trusted"
        || ability.requires_arbiter
    {
        return Err(LoweringError::native(format!(
            "{label} requires a trusted stack spell resolve ability"
        )));
    }
    Ok(())
}

fn lower_repeatable_modes(
    schema_version: u16,
    schema_obj: &Map<String, Value>,
    ability: &AbilityIR,
) -> LoweringResult<RepeatableModeSpec> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "Repeatable mode choices require schema-v6",
        ));
    }
    if !has_exact_keys(schema_obj, &["repeatable_mode_choices"]) {
        return Err(LoweringError::native(
            "Repeatable mode choices envelope contains unexpected fields",
        ));
    }
    validate_spell_cost_ability(ability, "Repeatable mode choices")?;
    let inner = schema_obj["repeatable_mode_choices"]
        .as_object()
        .ok_or_else(|| {
            LoweringError::native("repeatable_mode_choices carrier must be an object")
        })?;
    if !has_exact_keys(inner, &["count", "mode_ids", "schema_version"]) {
        return Err(LoweringError::native(
            "repeatable_mode_choices requires exact keys [count, mode_ids, schema_version]",
        ));
    }
    let sv = exact_u32(
        &inner["schema_version"],
        "repeatable_mode_choices.schema_version",
    )?;
    if !matches!(sv, 1 | 2 | 3) {
        return Err(LoweringError::native(format!(
            "Unsupported repeatable_mode_choices schema_version {sv}"
        )));
    }
    let count = exact_u16(&inner["count"], "repeatable_mode_choices.count")?;
    let mode_ids =
        parse_contiguous_mode_ids(&inner["mode_ids"], 1, "repeatable_mode_choices.mode_ids")?;
    if !ability.modes.is_empty() && ability.modes.len() != mode_ids.len() {
        return Err(LoweringError::native(
            "repeatable_mode_choices mode_ids count does not match ability.modes",
        ));
    }
    let spec = RepeatableModeSpec { count, mode_ids };
    spec.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(spec)
}

fn lower_tiered_mode_mana_prices(
    schema_version: u16,
    schema_obj: &Map<String, Value>,
    ability: &AbilityIR,
) -> LoweringResult<ModeManaPriceSpec> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "Tiered cost carrier requires schema-v6",
        ));
    }
    if !has_exact_keys(schema_obj, &["tiered"]) {
        return Err(LoweringError::native(
            "Tiered cost carrier envelope contains unexpected fields",
        ));
    }
    validate_spell_cost_ability(ability, "Tiered cost carrier")?;
    let inner = schema_obj["tiered"]
        .as_object()
        .ok_or_else(|| LoweringError::native("tiered carrier must be an object"))?;
    if !has_exact_keys(inner, &["mode_costs", "mode_labels", "schema_version"]) {
        return Err(LoweringError::native(
            "tiered requires exact keys [mode_costs, mode_labels, schema_version]",
        ));
    }
    if exact_u32(&inner["schema_version"], "tiered.schema_version")? != 2 {
        return Err(LoweringError::native(
            "tiered carrier requires schema_version 2",
        ));
    }
    let raw_costs = inner["mode_costs"]
        .as_object()
        .ok_or_else(|| LoweringError::native("tiered.mode_costs must be an object"))?;
    let raw_labels = inner["mode_labels"]
        .as_object()
        .ok_or_else(|| LoweringError::native("tiered.mode_labels must be an object"))?;
    if raw_costs.len() < 2
        || raw_costs.len() > usize::from(u16::MAX)
        || raw_labels.len() != raw_costs.len()
    {
        return Err(LoweringError::native(
            "tiered requires matching mode_costs and mode_labels maps with at least 2 modes",
        ));
    }
    let mut mode_costs = Vec::with_capacity(raw_costs.len());
    for i in 1..=raw_costs.len() {
        let key = format!("mode_{i}");
        let cost_val = raw_costs.get(&key).ok_or_else(|| {
            LoweringError::native(format!("tiered.mode_costs missing contiguous key {key:?}"))
        })?;
        let label_val = raw_labels.get(&key).ok_or_else(|| {
            LoweringError::native(format!("tiered.mode_labels missing contiguous key {key:?}"))
        })?;
        let label = exact_str(label_val, "tiered.mode_labels")?;
        if label.is_empty() {
            return Err(LoweringError::native(format!(
                "tiered.mode_labels[{key:?}] must be non-empty"
            )));
        }
        mode_costs.push(checked_mana_vector(cost_val, true, "Tiered mode cost")?);
    }
    if !ability.modes.is_empty() && ability.modes.len() != mode_costs.len() {
        return Err(LoweringError::native(
            "tiered mode_costs count does not match ability.modes",
        ));
    }
    let spec = ModeManaPriceSpec {
        mode_costs,
        max_modes: 1,
    };
    spec.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(spec)
}

fn lower_entwine_cost(
    schema_version: u16,
    schema_obj: &Map<String, Value>,
    ability: &AbilityIR,
) -> LoweringResult<EntwineCostSpec> {
    let parsed = additional::parse_entwine_cost_carrier(schema_version, schema_obj)?;
    validate_spell_cost_ability(ability, "Entwine cost carrier")?;
    let inner = schema_obj["entwine"]
        .as_object()
        .ok_or_else(|| LoweringError::native("entwine carrier must be an object"))?;
    let mode_ids = parse_contiguous_mode_ids(&inner["mode_ids"], 2, "entwine.mode_ids")?;
    if !ability.modes.is_empty() {
        if ability.modes.len() != mode_ids.len() {
            return Err(LoweringError::native(
                "entwine.mode_ids count does not match ability.modes",
            ));
        }
        for (idx, mode) in ability.modes.iter().enumerate() {
            if let Some(id) = mode.get("mode_id").and_then(Value::as_str) {
                let expected = format!("mode_{}", idx + 1);
                if id != expected {
                    return Err(LoweringError::native(format!(
                        "entwine ability.modes[{idx}].mode_id must be {expected:?}, got {id:?}"
                    )));
                }
            }
        }
    }
    let spec = EntwineCostSpec {
        mode_ids,
        mana: parsed.mana,
    };
    spec.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(spec)
}

fn lower_escalate_cost(
    schema_version: u16,
    schema_obj: &Map<String, Value>,
    ability: &AbilityIR,
) -> LoweringResult<EscalateCostSpec> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "Escalate cost carrier requires schema-v6",
        ));
    }
    if schema_obj.len() != 1 {
        return Err(LoweringError::native(
            "Escalate cost carrier envelope contains unexpected fields",
        ));
    }
    validate_spell_cost_ability(ability, "Escalate cost carrier")?;
    let (key, raw_inner) = schema_obj
        .iter()
        .next()
        .ok_or_else(|| LoweringError::native("Escalate cost carrier is empty"))?;
    let inner = raw_inner
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{key} carrier must be an object")))?;
    let kind = match key.as_str() {
        "escalate_mana" => {
            if !has_exact_keys(inner, &["mana", "mode_ids", "schema_version"]) {
                return Err(LoweringError::native(
                    "escalate_mana requires exact keys [mana, mode_ids, schema_version]",
                ));
            }
            if !is_version_one(&inner["schema_version"]) {
                return Err(LoweringError::native(
                    "escalate_mana requires schema_version 1",
                ));
            }
            EscalateKind::Mana(checked_mana_vector(
                &inner["mana"],
                false,
                "Escalate mana cost",
            )?)
        }
        "escalate_tap" | "escalate_discard" => {
            if !has_exact_keys(inner, &["mode_ids", "schema_version"]) {
                return Err(LoweringError::native(format!(
                    "{key} requires exact keys [mode_ids, schema_version]"
                )));
            }
            if !is_version_one(&inner["schema_version"]) {
                return Err(LoweringError::native(format!(
                    "{key} requires schema_version 1"
                )));
            }
            if key == "escalate_tap" {
                EscalateKind::TapCreature
            } else {
                EscalateKind::Discard
            }
        }
        _ => {
            return Err(LoweringError::native(format!(
                "Unsupported escalate cost carrier {key:?}"
            )));
        }
    };
    let mode_ids = parse_contiguous_mode_ids(&inner["mode_ids"], 2, "Escalate mode_ids")?;
    let mode_count = u8::try_from(mode_ids.len())
        .map_err(|_| LoweringError::native("Escalate mode count exceeds u8"))?;
    if !ability.modes.is_empty() && ability.modes.len() != mode_ids.len() {
        return Err(LoweringError::native(format!(
            "{key} mode_ids count does not match ability.modes"
        )));
    }
    let spec = EscalateCostSpec { kind, mode_count };
    spec.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(spec)
}

fn lower_gift_cost(
    schema_version: u16,
    schema_obj: &Map<String, Value>,
    ability: &AbilityIR,
) -> LoweringResult<GiftCostSpec> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "Gift cost carrier requires schema-v6",
        ));
    }
    if schema_obj.len() != 1 {
        return Err(LoweringError::native(
            "Gift cost carrier envelope contains unexpected fields",
        ));
    }
    validate_spell_cost_ability(ability, "Gift cost carrier")?;
    let (key, raw_inner) = schema_obj
        .iter()
        .next()
        .ok_or_else(|| LoweringError::native("Gift cost carrier is empty"))?;
    let inner = raw_inner
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{key} carrier must be an object")))?;
    let spec = match key.as_str() {
        "gift_a_card" | "gift_card_return_copy" | "gift_card_committed_sweep_return" => {
            if !has_exact_keys(inner, &["schema_version"])
                || !is_version_one(&inner["schema_version"])
            {
                return Err(LoweringError::native(format!(
                    "{key} requires exact schema_version 1 carrier"
                )));
            }
            GiftCostSpec {
                kind: GiftKind::Card,
            }
        }
        "gift_an_extra_turn" => {
            if !has_exact_keys(inner, &["schema_version"])
                || !is_version_one(&inner["schema_version"])
            {
                return Err(LoweringError::native(
                    "gift_an_extra_turn requires exact schema_version 1 carrier",
                ));
            }
            GiftCostSpec {
                kind: GiftKind::ExtraTurn,
            }
        }
        "gift_a_tapped_fish" => {
            if !has_exact_keys(inner, &["promised", "schema_version", "unpromised"]) {
                return Err(LoweringError::native(
                    "gift_a_tapped_fish requires exact keys [promised, schema_version, unpromised]",
                ));
            }
            let sv = exact_u32(&inner["schema_version"], "gift_a_tapped_fish.schema_version")?;
            if sv == 2
                && inner["promised"] == inner["unpromised"]
                && ability.target_schema.as_ref() == Some(&inner["promised"])
            {
                GiftCostSpec {
                    kind: GiftKind::Fish,
                }
            } else {
                return Err(LoweringError::native(
                    "Gift cost carrier (gift_a_tapped_fish) changes target schema when promised, which GiftCostSpec cannot represent yet",
                ));
            }
        }
        _ => {
            return Err(LoweringError::native(format!(
                "Gift cost carrier ({key}) requires target-schema or permanent-promise fields that GiftCostSpec cannot represent yet"
            )));
        }
    };
    spec.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(spec)
}

/// Return the supplemental `CostSpec` (kicker, repeatable multikicker add-ons,
/// printed X units, and sacrifice/discard/exile/tap object costs) for the
/// actual trusted stack spell program.
pub(crate) fn per_target_mana_cost(
    ctx: &LoweringContext<'_>,
    carrier: &AbilityIR,
) -> LoweringResult<Option<_np_rules_native::game::artifacts::cost::PerTargetManaCost>> {
    let Some(raw) = closed_carrier(
        carrier, &[additional::PER_TARGET_MANA_HANDLER_ID], Some("cast.cost"), Some("all"),
        &["casting.additional_cost.per_target_fixed_mana"],
    )? else { return Ok(None) };
    let descriptor = additional::parse_per_target_mana_handler(ctx.schema_version, raw)?;
    let mut resolving = ctx.program.abilities.iter().filter(|ability| {
        ctx.is_current_face(ability) && ability.event == "resolve" && ability.active_zone == "stack"
    });
    let spell = resolving.next().ok_or_else(|| LoweringError::native(
        "Per-target mana requires its own resolving spell",
    ))?;
    let face = carrier.resolved_face_id()
        .ok_or_else(|| LoweringError::native("Per-target payment carrier requires its source face"))?;
    let selection = spell.target_schema.as_ref().and_then(|target| target.get("count_parameter"));
    if resolving.next().is_some() || descriptor.free_targets != 1
        || descriptor.instance_id != format!("{face}:target-count-cost")
        || !spell.has_capability("target.cardinality.any_number")
        || !spell.has_capability("target.revalidate_resolution")
        || selection != Some(&serde_json::json!({
            "parameter":"any_number", "selection":"up_to", "schema_version":2
        }))
    {
        return Err(LoweringError::native("Per-target price requires one same-face any-number target declaration"));
    }
    Ok(Some(_np_rules_native::game::artifacts::cost::PerTargetManaCost { mana: descriptor.requirements }))
}

pub fn lower_spell_cost(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<CostSpec>> {
    let mut x_units = 0u16;
    let mut kicker: Option<ManaCost> = None;
    let mut addons: Vec<RepeatableAddon> = Vec::new();
    let mut replicate: Option<ReplicateCostSpec> = None;
    let mut paid_entry_copy: Option<PaidEntryCopyCostSpec> = None;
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
        if let Some(binding) = verified_repeatable_replicate(ctx)? {
            if !addons.is_empty() || !kickers.is_empty() {
                return Err(LoweringError::native(
                    "Native replicate cannot be combined with kicker or multikicker",
                ));
            }
            addons.push(binding.addon);
            replicate = Some(binding.spec);
        }
        if let Some(binding) = verified_repeatable_paid_entry_copy(ctx)? {
            if !addons.is_empty() || !kickers.is_empty() || replicate.is_some() {
                return Err(LoweringError::native(
                    "Native paid entry copy cannot be combined with kicker, multikicker, or replicate",
                ));
            }
            addons.push(binding.addon);
            paid_entry_copy = Some(binding.spec);
        }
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
        // Announced X is the one ordinary generic coefficient. The checked
        // special symbols consume their own funding slots.
        let x_symbols = if ctx.schema_version >= 6 {
            complex_symbols.iter().filter(|symbol| symbol.as_str() == "X").cloned().collect()
        } else {
            complex_symbols
        };
        x_units = printed_x_units(ctx, ability, &x_symbols)?;
        if kickers.len() > 1
            || addons.len() > 1
            || (x_units > 0 && !kickers.is_empty())
            || (x_units > 0 && replicate.is_some())
            || (x_units > 0 && paid_entry_copy.is_some())
            || (!kickers.is_empty() && !addons.is_empty())
        {
            return Err(LoweringError::native(
                "The native price admits one fixed kicker, one repeatable addon, or one printed X",
            ));
        }
        kicker = kickers.into_iter().next();
    }

    let mut selected = None;
    let mut kicker_life = None;
    for source in ctx.program.abilities.iter().filter(|item| ctx.is_current_face(item)) {
        if let Some(price) = selected_kicker(ctx, source)? && selected.replace(price).is_some() {
            return Err(LoweringError::native("duplicate same-face selected kicker"));
        }
        if let Some(amount) = fixed_life_kicker(ctx, source)?
            && kicker_life.replace(amount).is_some()
        {
            return Err(LoweringError::native("duplicate same-face life kicker"));
        }
    }
    let mut target_price = None;
    if ctx.schema_version >= 6 {
        for carrier in ctx.program.abilities.iter().filter(|item| ctx.is_current_face(item)) {
            if let Some(price) = per_target_mana_cost(ctx, carrier)? {
                if target_price.replace(price).is_some() {
                    return Err(LoweringError::native("Duplicate per-target mana price"));
                }
            }
        }
    }
    if let Some(price) = selected {
        if kicker_life.is_some() || target_price.is_some() || x_units != 0 || kicker.is_some()
            || !addons.is_empty() || extended_mana.is_some() || ability.cost_schema.is_some()
        {
            return Err(LoweringError::native("selected kicker cannot combine with another authored price"));
        }
        return Ok(Some(price));
    }
    if let Some(amount) = kicker_life {
        if target_price.is_some() || x_units > 0 || kicker.is_some() || !addons.is_empty()
            || extended_mana.is_some() || ability.cost_schema.is_some()
        {
            return Err(LoweringError::native("life kicker cannot combine with another authored price"));
        }
        return Ok(Some(CostSpec { kicker_life: Some(amount), ..Default::default() }));
    }
    if let Some(price) = target_price {
        if x_units != 0 || kicker.is_some() || !addons.is_empty()
            || extended_mana.is_some() || ability.cost_schema.is_some()
        {
            return Err(LoweringError::native("Per-target mana cannot combine with another authored price"));
        }
        let spec = CostSpec { per_target_mana: Some(price), ..Default::default() };
        spec.validate().map_err(|error| LoweringError::native(error.to_string()))?;
        return Ok(Some(spec));
    }

    let Some(schema) = &ability.cost_schema else {
        if x_units == 0 && kicker.is_none() && addons.is_empty() && extended_mana.is_none() {
            return Ok(None);
        }
        let x_limit = if x_units > 0 && is_player_capped_reveal_until_lands(ability) {
            Some(_np_rules_native::game::artifacts::cost::AnnouncedXLimit::PlayersInGame)
        } else {
            None
        };
        let mut payment_modifiers = Vec::new();
        if ctx.schema_version >= 6 && x_units == 1 {
            for source in ctx.program.abilities.iter().filter(|ab| {
                ctx.is_current_face(ab) && ab.event == "cast.cost"
                    && ab.has_capability("casting.payment.delve")
            }) {
                if !matches!(super::cast_permissions::lower_cast_permission(ctx, source)?,
                    Some(AbilityKind::CastPermission {
                        permission: _np_rules_native::game::artifacts::CastPermission::Delve,
                    }))
                {
                    return Err(LoweringError::native("X spell lacks an exact Delve permission"));
                }
                payment_modifiers.push(_np_rules_native::game::artifacts::cost::CostPaymentModifier::Delve);
            }
        }
        let spec = CostSpec {
            objects,
            x_units,
            kicker,
            addons,
            payment_modifiers,
            extended_mana,
            replicate,
            paid_entry_copy,
            x_limit,
            ..Default::default()
        };
        spec.validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(Some(spec));
    };

    if replicate.is_some() {
        return Err(LoweringError::native(
            "Native replicate cannot be combined with a cost_schema additional cost",
        ));
    }
    if paid_entry_copy.is_some() {
        return Err(LoweringError::native(
            "Native paid entry copy cannot be combined with a cost_schema additional cost",
        ));
    }

    if ctx.schema_version >= 5
        && schema
            .as_object()
            .is_some_and(|obj| obj.contains_key("overload"))
    {
        overload_price(ctx, ability)?;
        if x_units > 0 || kicker.is_some() || !addons.is_empty() || extended_mana.is_some() {
            return Err(LoweringError::native(
                "The admitted Overload shape carries only its correlated alternate price",
            ));
        }
        return Ok(None);
    }
    if ctx.schema_version >= 6
        && schema
            .as_object()
            .is_some_and(|obj| obj.contains_key("cleave"))
    {
        cleave_price(ctx, ability)?;
        if x_units > 0 || kicker.is_some() || !addons.is_empty() || extended_mana.is_some() {
            return Err(LoweringError::native(
                "The admitted Cleave shape carries only its correlated alternate price",
            ));
        }
        return Ok(None);
    }

    if schema.get("awaken").is_some() {
        super::awaken::verify(ctx, ability)?;
        if x_units > 0 || kicker.is_some() || !addons.is_empty() || extended_mana.is_some() {
            return Err(LoweringError::native("Awaken source requires a fixed printed and alternate mana price"));
        }
        return Ok(None);
    }

    let schema_obj = schema
        .as_object()
        .ok_or_else(|| LoweringError::native("Unsupported additional spell price envelope"))?;
    if ctx.schema_version >= 6 && schema_obj.contains_key("entwine") {
        let entwine = lower_entwine_cost(ctx.schema_version, schema_obj, ability)?;
        let spec = CostSpec {
            objects,
            x_units,
            kicker,
            addons,
            payment_modifiers: Vec::new(),
            extended_mana,
            entwine: Some(entwine),
            ..Default::default()
        };
        spec.validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(Some(spec));
    }
    if ctx.schema_version >= 6 && schema_obj.contains_key("spree") {
        let parsed = additional::parse_spree_cost_carrier(ctx.schema_version, schema_obj)?;
        validate_spell_cost_ability(ability, "Spree cost carrier")?;
        let mut mode_costs = Vec::with_capacity(parsed.mode_costs.len());
        for i in 1..=parsed.mode_costs.len() {
            let key = format!("mode_{i}");
            let cost = parsed.mode_costs.get(&key).ok_or_else(|| {
                LoweringError::native(format!("Spree cost carrier missing {key:?}"))
            })?;
            mode_costs.push(*cost);
        }
        if !ability.modes.is_empty() && ability.modes.len() != mode_costs.len() {
            return Err(LoweringError::native(
                "spree mode_costs count does not match ability.modes",
            ));
        }
        let max_modes = u16::try_from(mode_costs.len())
            .map_err(|_| LoweringError::native("Spree mode count exceeds u16"))?;
        let mode_mana_prices = ModeManaPriceSpec {
            mode_costs,
            max_modes,
        };
        let spec = CostSpec {
            objects,
            x_units,
            kicker,
            addons,
            payment_modifiers: Vec::new(),
            extended_mana,
            mode_mana_prices: Some(mode_mana_prices),
            ..Default::default()
        };
        spec.validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(Some(spec));
    }
    if ctx.schema_version >= 6 && schema_obj.contains_key("tiered") {
        let mode_mana_prices =
            lower_tiered_mode_mana_prices(ctx.schema_version, schema_obj, ability)?;
        let spec = CostSpec {
            objects,
            x_units,
            kicker,
            addons,
            payment_modifiers: Vec::new(),
            extended_mana,
            mode_mana_prices: Some(mode_mana_prices),
            ..Default::default()
        };
        spec.validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(Some(spec));
    }
    if ctx.schema_version >= 6 && schema_obj.contains_key("repeatable_mode_choices") {
        let repeatable_modes = lower_repeatable_modes(ctx.schema_version, schema_obj, ability)?;
        let spec = CostSpec {
            objects,
            x_units,
            kicker,
            addons,
            payment_modifiers: Vec::new(),
            extended_mana,
            repeatable_modes: Some(repeatable_modes),
            ..Default::default()
        };
        spec.validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(Some(spec));
    }
    if ctx.schema_version >= 6
        && (schema_obj.contains_key("escalate_mana")
            || schema_obj.contains_key("escalate_tap")
            || schema_obj.contains_key("escalate_discard"))
    {
        let escalate = lower_escalate_cost(ctx.schema_version, schema_obj, ability)?;
        let spec = CostSpec {
            objects,
            x_units,
            kicker,
            addons,
            payment_modifiers: Vec::new(),
            extended_mana,
            escalate: Some(escalate),
            ..Default::default()
        };
        spec.validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(Some(spec));
    }
    if ctx.schema_version >= 6 && schema_obj.keys().any(|k| k.starts_with("gift_")) {
        let gift = lower_gift_cost(ctx.schema_version, schema_obj, ability)?;
        let spec = CostSpec {
            objects,
            x_units,
            kicker,
            addons,
            payment_modifiers: Vec::new(),
            extended_mana,
            gift: Some(gift),
            ..Default::default()
        };
        spec.validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(Some(spec));
    }
    if ctx.schema_version >= 6
        && schema_obj.get("kind").and_then(Value::as_str) == Some("alternative_additional_cost")
    {
        let payment = alternative::lower_alternative_additional_cost(
            ctx.schema_version,
            schema_obj,
        )?;
        objects.push(payment);
        let spec = CostSpec {
            objects,
            x_units,
            kicker,
            addons,
            payment_modifiers: Vec::new(),
            extended_mana,
            ..Default::default()
        };
        spec.validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(Some(spec));
    }
    let is_fixed_discard_sacrifice =
        has_exact_keys(schema_obj, &["additional_costs", "fixed_discard_sacrifice"]);
    if !has_exact_keys(schema_obj, &["additional_costs"]) && !is_fixed_discard_sacrifice {
        return Err(LoweringError::native(
            "Unsupported additional spell price envelope",
        ));
    }
    if is_fixed_discard_sacrifice
        && (ctx.schema_version < 6
            || schema_obj["fixed_discard_sacrifice"].as_u64() != Some(1)
            || !ability.has_capability(FIXED_DISCARD_SACRIFICE_CAPABILITY)
            || ability.has_capability(AUTO_WHOLE_DISCARD_SACRIFICE_CAPABILITY))
    {
        return Err(LoweringError::native(
            "Unsupported additional spell price envelope",
        ));
    }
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
            if is_fixed_discard_sacrifice {
                arr.len() == 2
            } else if ctx.schema_version >= 6 {
                !arr.is_empty()
            } else {
                arr.len() == 1
            }
        })
        .ok_or_else(|| {
            LoweringError::native(
                "Native additional prices require one or more exact object operands",
            )
        })?;
    if rows.iter().any(|row| row.get("kind").and_then(Value::as_str) == Some("random_discard")) {
        if ctx.schema_version < 6
            || is_fixed_discard_sacrifice
            || rows.len() != 1
            || rows[0] != serde_json::json!({"kind":"random_discard","count":1,"schema_version":1})
            || !ability.has_capability("casting.additional_cost.fixed_random_discard")
            || !ability.has_capability(DISCARD_CAPABILITY)
            || !ability.has_capability("zone.discard.fixed_random")
            || !objects.is_empty()
            || x_units != 0
            || kicker.is_some()
            || !addons.is_empty()
            || extended_mana.is_some()
        {
            return Err(LoweringError::native(
                "random discard requires one trusted standalone hand payment on a V6 spell",
            ));
        }
        let spec = CostSpec { random_discard: 1, ..Default::default() };
        spec.validate().map_err(|error| LoweringError::native(error.to_string()))?;
        return Ok(Some(spec));
    }
    if let [row] = rows.as_slice()
        && ctx.schema_version >= 6
        && row.get("count_parameter").and_then(Value::as_str) == Some("x")
        && row.get("schema_version").and_then(Value::as_u64) == Some(3)
    {
        let mut unit = row.as_object().ok_or_else(|| LoweringError::native("invalid X price"))?.clone();
        if !has_exact_keys(&unit, &["schema_version", "kind", "operation", "count_parameter",
            "choice_field", "predicate"]) || !objects.is_empty()
        {
            return Err(LoweringError::native("X object price requires a single exact descriptor"));
        }
        unit.remove("count_parameter");
        unit.insert("count".into(), Value::from(1));
        unit.insert("schema_version".into(), Value::from(1));
        let term = match unit["operation"].as_str() {
            Some(EXILE_ONE_FROM_GRAVEYARD_COST) if ability.has_capability(EXILE_CAPABILITY)
                && ability.has_capability("casting.additional_cost.announced_x_graveyard_exile")
                && unit["choice_field"].as_str() == Some("exile_cards") => {
                lower_exile_cost(&unit, ctx.schema_version)?
            }
            Some(SACRIFICE_ONE_COST) if ability.has_capability(SACRIFICE_CAPABILITY)
                && ability.has_capability("casting.additional_cost.announced_creature_sacrifice")
                && ability.has_capability("target.cardinality.mana_announced_x") => {
                lower_sacrifice_cost(&unit, ctx.schema_version, true)?
            }
            Some(DISCARD_ONE_COST) if x_units <= 1
                && ability.has_capability(DISCARD_CAPABILITY)
                && ability.has_capability("casting.additional_cost.announced_x_hand_discard")
                && (x_units == 0 || ability.has_capability("target.cardinality.mana_announced_x")) => {
                let predicate = unit["predicate"].as_object().ok_or_else(|| {
                    LoweringError::native("announced discard requires a known own-hand predicate")
                })?;
                if !predicate.keys().all(|key| [
                    "zones", "types_all", "types_any", "colors_all", "colors_any", "excluded_types",
                    "keywords_all", "subtypes_all", "supertypes_all", "controller", "owner",
                    "known_to_actor", "exclude_ref", "include_phased_out", "token", "tapped",
                ].contains(&key.as_str())) {
                    return Err(LoweringError::native("unexpected announced discard predicate field"));
                }
                let parsed = lower_discard_cost(&unit, ctx.schema_version)?;
                if matches!(parsed, ObjectCost::Discard) {
                    ObjectCost::Selected {
                        term: SelectedCost {
                            operation: SelectedOperation::Discard,
                            access: PayerAccess::OwnHand,
                            source_relation: SourceRelation::Another,
                            count: 1,
                            predicate: None,
                        },
                    }
                } else {
                    parsed
                }
            }
            _ => return Err(LoweringError::native("unsupported announced X object payment")),
        };
        let spec = CostSpec {
            objects: vec![term],
            announced_x_objects: true,
            x_units, kicker, addons, extended_mana,
            ..Default::default()
        };
        spec.validate().map_err(|e| LoweringError::native(e.to_string()))?;
        return Ok(Some(spec));
    }
    let mut seen_discard = false;
    let mut seen_sacrifice = false;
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
                    if descriptor.get("schema_version").and_then(Value::as_u64) == Some(9)
                        && (rows.len() != 1 || !ability.has_capability(
                            "casting.additional_cost.zone_change.damage_dealt_sacrifice"))
                    {
                        return Err(LoweringError::native("damage sacrifice requires its dedicated capability"));
                    }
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
            Some(ANNOUNCED_X_LIFE_COST_KIND)
                if ctx.schema_version >= 6
                    && ability.has_capability(ANNOUNCED_X_LIFE_CAPABILITY) =>
            {
                lower_announced_x_life_cost(descriptor, ctx.schema_version)?
            }
            Some("reveal_from_hand") if ctx.schema_version >= 6 && rows.len() == 1
                && ability.has_capability("casting.additional_cost.fixed_reveal")
                && ability.has_capability("quantity_expression.paid_revealed_creature") =>
            {
                let colorless = if row == &serde_json::json!({
                    "kind":"reveal_from_hand","schema_version":2,"card_type":"creature"
                }) {
                    false
                } else if row == &serde_json::json!({
                    "kind":"reveal_from_hand","schema_version":3,"card_type":"creature","colorless":true
                }) {
                    true
                } else {
                    return Err(LoweringError::native("Reveal price needs one exact own-hand creature role"));
                };
                ObjectCost::RevealCreature { colorless }
            }
            Some(COUNTER_PLACEMENT_COST_KIND) => {
                if ctx.schema_version < 6 || rows.len() != 1
                    || !ability.has_capability("casting.additional_cost.fixed_counter_placement")
                    || row != &serde_json::json!({
                        "amount":1,"choice_field":"counter_cost_card","counter":"-1/-1",
                        "kind":"counter_placement","schema_version":1,
                        "predicate":{
                            "colors_all":[],"colors_any":[],"controller":"$actor","exclude_ref":null,
                            "excluded_types":[],"include_phased_out":false,"keywords_all":[],
                            "known_to_actor":true,"owner":null,"subtypes_all":[],"supertypes_all":[],
                            "tapped":null,"token":null,"types_all":["creature"],"types_any":[],
                            "zones":["battlefield"]
                        }
                    })
                {
                    return Err(LoweringError::native("CounterPlacement requires one controlled creature"));
                }
                ObjectCost::CounterPlacement {
                    amount: 1,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
                        ..Default::default()
                    },
                }
            }
            Some(FIXED_MANA_PAYMENT_COST_KIND) => {
                return Err(LoweringError::native(
                    "Fixed mana additional cost has no ObjectCost::ManaPayment variant yet",
                ));
            }
            Some("alternative_additional_cost") if ctx.schema_version >= 6 => {
                alternative::lower_alternative_additional_cost(
                    ctx.schema_version,
                    descriptor,
                )?
            }
            _ => {
                return Err(LoweringError::native(
                    "Additional price lacks its admitted kind and capability",
                ));
            }
        };
        let payment = if is_fixed_discard_sacrifice {
            match payment {
                ObjectCost::Discard => {
                    if seen_discard {
                        return Err(LoweringError::native(
                            "Fixed discard-and-sacrifice price requires exactly one discard and one sacrifice",
                        ));
                    }
                    seen_discard = true;
                    let term = SelectedCost {
                        operation: SelectedOperation::Discard,
                        access: PayerAccess::OwnHand,
                        source_relation: SourceRelation::Another,
                        count: 1,
                        predicate: None,
                    };
                    term.validate()
                        .map_err(|err| LoweringError::native(err.to_string()))?;
                    ObjectCost::Selected { term }
                }
                ObjectCost::Sacrifice { predicate } => {
                    if seen_sacrifice {
                        return Err(LoweringError::native(
                            "Fixed discard-and-sacrifice price requires exactly one discard and one sacrifice",
                        ));
                    }
                    seen_sacrifice = true;
                    let term = SelectedCost {
                        operation: SelectedOperation::Sacrifice,
                        access: PayerAccess::ControlledBattlefield,
                        source_relation: SourceRelation::Eligible,
                        count: 1,
                        predicate: Some(ObjectPredicate {
                            controller: ControllerRelation::Any,
                            ..predicate
                        }),
                    };
                    term.validate()
                        .map_err(|err| LoweringError::native(err.to_string()))?;
                    ObjectCost::Selected { term }
                }
                ObjectCost::Selected { term }
                    if term.operation == SelectedOperation::Discard && term.count == 1 =>
                {
                    if seen_discard {
                        return Err(LoweringError::native(
                            "Fixed discard-and-sacrifice price requires exactly one discard and one sacrifice",
                        ));
                    }
                    seen_discard = true;
                    ObjectCost::Selected { term }
                }
                ObjectCost::Selected { term }
                    if term.operation == SelectedOperation::Sacrifice && term.count == 1 =>
                {
                    if seen_sacrifice {
                        return Err(LoweringError::native(
                            "Fixed discard-and-sacrifice price requires exactly one discard and one sacrifice",
                        ));
                    }
                    seen_sacrifice = true;
                    ObjectCost::Selected { term }
                }
                _ => {
                    return Err(LoweringError::native(
                        "Fixed discard-and-sacrifice price requires exactly one discard and one sacrifice",
                    ));
                }
            }
        } else {
            payment
        };
        objects.push(payment);
    }
    if is_fixed_discard_sacrifice && (!seen_discard || !seen_sacrifice) {
        return Err(LoweringError::native(
            "Fixed discard-and-sacrifice price requires exactly one discard and one sacrifice",
        ));
    }

    let spec = CostSpec {
        objects,
        x_units,
        kicker,
        addons,
        payment_modifiers: Vec::new(),
        extended_mana,
        ..Default::default()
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
    if schema_version >= 6
        && map.get("schema_version").and_then(Value::as_u64) == Some(4)
        && has_exact_keys(
            map,
            &[
                "characteristic",
                "controller_relation",
                "minimum_value",
                "query",
                "reduction",
                "schema_version",
            ],
        )
    {
        if exact_str(&map["controller_relation"], "stat reduction")? != "source_controller"
            || exact_str(&map["characteristic"], "stat reduction characteristic")? != "power"
            || exact_str(&map["reduction"], "stat reduction")? != "count_at_least"
        {
            return Err(LoweringError::native(
                "unrepresented public characteristic reduction",
            ));
        }
        let minimum_value = exact_i32(&map["minimum_value"], "stat reduction minimum_value")?;
        if minimum_value < 0 {
            return Err(LoweringError::native(
                "stat reduction minimum_value must be nonnegative",
            ));
        }
        let query_val = fold_singleton_subtypes_all(&map["query"])?;
        let mut predicate = lower_object_predicate(
            &query_val,
            &[Zone::Battlefield],
            ControllerRelation::ContextController,
            false,
            schema_version,
            false,
            false,
        )?;
        if predicate.power.is_some()
            || (!predicate.types_all.contains(&CardType::Creature)
                && predicate.types_any.as_slice() != [CardType::Creature])
        {
            return Err(LoweringError::native(
                "stat reduction requires a creature collection",
            ));
        }
        predicate.power = Some(PowerBound::AtLeast(minimum_value));
        return Ok(QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate,
            reduction: QueryReduction::Count,
        });
    }
    if !has_exact_keys(
        map,
        &[
            "characteristic",
            "controller_relation",
            "query",
            "reduction",
            "schema_version",
        ],
    ) || exact_str(&map["controller_relation"], "stat reduction")? != "source_controller"
    {
        return Err(LoweringError::native(
            "unrepresented public characteristic reduction",
        ));
    }
    let agg_version = exact_u32(&map["schema_version"], "stat reduction schema_version")?;
    let characteristic = exact_str(&map["characteristic"], "stat reduction characteristic")?;
    let reduction_name = exact_str(&map["reduction"], "stat reduction")?;
    if schema_version >= 6
        && agg_version == 6
        && characteristic == "mana_value"
        && reduction_name == "maximum"
    {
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
        return Ok(QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate,
            reduction: QueryReduction::MaximumManaValue,
        });
    }
    if agg_version != 1 {
        return Err(LoweringError::native(
            "unrepresented public characteristic reduction",
        ));
    }
    let stat = match characteristic {
        "power" => EffectiveStat::Power,
        "toughness" => EffectiveStat::Toughness,
        _ => {
            return Err(LoweringError::native(
                "unrepresented public characteristic reduction",
            ));
        }
    };
    let reduction = match reduction_name {
        "sum" => QueryReduction::Sum(stat),
        "maximum" if schema_version >= 6 => QueryReduction::Maximum(stat),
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
        reduction,
    })
}

const METRIC_KEYS_V1: [&str; 8] = [
    "color",
    "kind",
    "maximum",
    "minimum",
    "queries",
    "require_all",
    "schema_version",
    "turn_fact",
];
const METRIC_KEYS_WITH_COUNTER: [&str; 9] = [
    "color",
    "counter_name",
    "kind",
    "maximum",
    "minimum",
    "queries",
    "require_all",
    "schema_version",
    "turn_fact",
];
const SELF_PUBLIC_STATE_CONDITION_CAPABILITY: &str = "casting.cost.self_public_state_condition";
const METRIC_KEYS_PUBLIC_STATE: [&str; 10] = [
    "color",
    "counter_name",
    "kind",
    "maximum",
    "minimum",
    "public_state",
    "queries",
    "require_all",
    "schema_version",
    "turn_fact",
];

fn lower_self_public_threshold_query(
    raw_entry: &Value,
    minimum: i32,
    schema_version: u16,
) -> LoweringResult<PublicCondition> {
    let raw_count = raw_entry
        .as_object()
        .filter(|obj| {
            has_exact_keys(obj, &["query", "schema_version", "scope"])
                && is_version_one(&obj["schema_version"])
        })
        .ok_or_else(|| {
            LoweringError::native("fixed public threshold requires an exact query envelope")
        })?;
    let scope_name = exact_str(&raw_count["scope"], "fixed public threshold scope")?;
    let query_val = fold_singleton_subtypes_all(&raw_count["query"])?;
    let zones = query_val
        .as_object()
        .and_then(|obj| obj.get("zones"))
        .and_then(Value::as_array)
        .ok_or_else(|| {
            LoweringError::native("fixed public threshold query requires an explicit zone")
        })?;
    if zones.len() != 1 {
        return Err(LoweringError::native(
            "fixed public threshold query requires exactly one zone",
        ));
    }
    let zone_name = exact_str(&zones[0], "fixed public threshold zone")?;
    let quantity = match zone_name {
        "battlefield" => {
            let controller = match scope_name {
                "all_zones" => ControllerRelation::Any,
                "controller_zone" => ControllerRelation::ContextController,
                "opponents_combined" => ControllerRelation::Opponent,
                // "If an opponent controls ..." matches opponents_combined iff minimum == 1.
                "any_opponent" if minimum == 1 => ControllerRelation::Opponent,
                _ => {
                    return Err(LoweringError::native(
                        "fixed public threshold needs a supported battlefield scope",
                    ));
                }
            };
            let predicate = lower_object_predicate_ext(
                &query_val,
                Some(&[Zone::Battlefield]),
                Some(controller),
                Some(false),
                schema_version,
                true,
                false,
                false,
            )?;
            QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate,
                reduction: QueryReduction::Count,
            }
        }
        "graveyard" => {
            let scope = match scope_name {
                "all_zones" => ZoneScope::AllPlayers,
                "controller_zone" => ZoneScope::Controller,
                "opponents_combined" => ZoneScope::Opponent,
                // "If an opponent has a ... in their graveyard" matches opponents_combined iff minimum == 1.
                "any_opponent" if minimum == 1 => ZoneScope::Opponent,
                _ => {
                    return Err(LoweringError::native(
                        "fixed public threshold needs a supported graveyard scope",
                    ));
                }
            };
            let predicate = lower_object_predicate_ext(
                &query_val,
                Some(&[Zone::Graveyard]),
                None,
                Some(false),
                schema_version,
                true,
                false,
                false,
            )?;
            QueryQuantity {
                domain: QueryDomain::Graveyard { scope },
                predicate,
                reduction: QueryReduction::Count,
            }
        }
        _ => {
            return Err(LoweringError::native(
                "fixed public threshold requires a battlefield or graveyard zone",
            ));
        }
    };
    Ok(PublicCondition::QuantityAtLeast {
        subject: ConditionSubject::Source,
        quantity,
        minimum,
    })
}

fn lower_self_public_condition(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw_metric: &Value,
) -> LoweringResult<Option<PublicCondition>> {
    let Some(metric) = raw_metric.as_object() else {
        return Ok(None);
    };
    let Some(kind) = metric.get("kind").and_then(Value::as_str) else {
        return Ok(None);
    };
    match kind {
        "fixed_public_threshold" => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "self fixed public threshold cost reduction requires schema version 6+",
                ));
            }
            if metric.get("color").is_some_and(|v| !v.is_null())
                || metric.get("maximum").is_some_and(|v| !v.is_null())
                || metric.get("turn_fact").is_some_and(|v| !v.is_null())
            {
                return Err(LoweringError::native(
                    "unsupported fixed public threshold metric fields",
                ));
            }
            let has_v1 = has_exact_keys(metric, &METRIC_KEYS_V1)
                && is_version_one(&metric["schema_version"]);
            let has_v2 = has_exact_keys(metric, &METRIC_KEYS_WITH_COUNTER)
                && exact_u32(
                    &metric["schema_version"],
                    "fixed public threshold schema_version",
                )? == 2
                && metric.get("counter_name").is_none_or(Value::is_null);
            if !has_v1 && !has_v2 {
                return Err(LoweringError::native(
                    "unsupported fixed public threshold metric envelope",
                ));
            }
            let minimum = exact_i32(&metric["minimum"], "fixed public threshold minimum")?;
            if minimum <= 0 {
                return Err(LoweringError::native(
                    "fixed public threshold minimum must be positive",
                ));
            }
            let require_all = metric["require_all"].as_bool().ok_or_else(|| {
                LoweringError::native("fixed public threshold require_all must be a boolean")
            })?;
            let raw_queries = metric["queries"].as_array().ok_or_else(|| {
                LoweringError::native("fixed public threshold queries must be an array")
            })?;
            if raw_queries.is_empty() || (!require_all && raw_queries.len() != 1) {
                return Err(LoweringError::native(
                    "fixed public threshold requires one query or require_all conjunction",
                ));
            }
            let condition = if raw_queries.len() == 1 {
                lower_self_public_threshold_query(&raw_queries[0], minimum, ctx.schema_version)?
            } else {
                let mut conditions = Vec::with_capacity(raw_queries.len());
                for raw_entry in raw_queries {
                    conditions.push(lower_self_public_threshold_query(
                        raw_entry,
                        minimum,
                        ctx.schema_version,
                    )?);
                }
                PublicCondition::All { conditions }
            };
            if !condition.is_controlled_flying_creature_threshold() {
                condition.validate_stable().map_err(|err| LoweringError::native(err.to_string()))?;
            }
            Ok(Some(condition))
        }
        "fixed_public_state_condition" => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "self public state condition cost reduction requires schema version 6+",
                ));
            }
            if !ability.has_capability(SELF_PUBLIC_STATE_CONDITION_CAPABILITY) {
                return Err(LoweringError::native(
                    "self public state condition cost reduction requires capability",
                ));
            }
            if !has_exact_keys(metric, &METRIC_KEYS_PUBLIC_STATE)
                || exact_u32(
                    &metric["schema_version"],
                    "self public state condition schema_version",
                )? != 5
                || !metric["color"].is_null()
                || !metric["counter_name"].is_null()
                || !metric["maximum"].is_null()
                || !metric["minimum"].is_null()
                || !metric["turn_fact"].is_null()
                || metric["require_all"].as_bool() != Some(false)
                || !metric["queries"].as_array().is_some_and(Vec::is_empty)
            {
                return Err(LoweringError::native(
                    "unsupported self public state condition metric envelope",
                ));
            }
            let condition = lower_public_condition(&metric["public_state"], ctx.schema_version)?;
            Ok(Some(condition))
        }
        "turn_fact" => {
            let turn_fact = match metric.get("turn_fact").and_then(Value::as_str) {
                Some(
                    fact @ ("controller_turn"
                    | "controller_cast_another_spell"
                    | "controller_cast_instant_or_sorcery"
                    | "creature_died"
                    | "controller_attacked"
                    | "controller_sacrificed_permanent"
                    | "opponent_cast_two_spells"),
                ) => fact,
                _ => return Ok(None),
            };
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "self turn-fact cost reduction requires schema version 6+",
                ));
            }
            if !has_exact_keys(metric, &METRIC_KEYS_V1)
                || !is_version_one(&metric["schema_version"])
                || !metric["color"].is_null()
                || !metric["maximum"].is_null()
                || !metric["minimum"].is_null()
                || metric["require_all"].as_bool() != Some(false)
                || !metric["queries"].as_array().is_some_and(Vec::is_empty)
            {
                return Err(LoweringError::native(
                    "unsupported self turn-fact metric envelope",
                ));
            }
            let condition = match turn_fact {
                "controller_turn" => PublicCondition::ControllerTurn,
                "controller_attacked" => PublicCondition::ControllerAttackedThisTurn,
                "controller_cast_another_spell" => PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                            scope: ZoneScope::Controller,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum: 1,
                },
                "controller_cast_instant_or_sorcery" => PublicCondition::QuantityAtLeast {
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
                "opponent_cast_two_spells" => PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                            scope: ZoneScope::Opponent,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum: 2,
                },
                "creature_died" => PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::CreaturesDied {
                            scope: ZoneScope::AllPlayers,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum: 1,
                },
                "controller_sacrificed_permanent" => PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::PermanentsSacrificed {
                            scope: ZoneScope::Controller,
                            card_type: None,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum: 1,
                },
                _ => unreachable!("guarded above"),
            };
            condition
                .validate_stable()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(Some(condition))
        }
        "controller_draw_count" => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "self controller_draw_count cost reduction requires schema version 6+",
                ));
            }
            if !has_exact_keys(metric, &METRIC_KEYS_WITH_COUNTER)
                || exact_u32(
                    &metric["schema_version"],
                    "controller_draw_count schema_version",
                )? != 2
                || !metric["color"].is_null()
                || !metric["counter_name"].is_null()
                || !metric["maximum"].is_null()
                || !metric["turn_fact"].is_null()
                || metric["require_all"].as_bool() != Some(false)
                || !metric["queries"].as_array().is_some_and(Vec::is_empty)
            {
                return Err(LoweringError::native(
                    "unsupported controller_draw_count metric envelope",
                ));
            }
            let minimum = exact_i32(&metric["minimum"], "controller_draw_count minimum")?;
            if minimum <= 0 {
                return Err(LoweringError::native(
                    "controller_draw_count minimum must be positive",
                ));
            }
            let condition = PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::CardsDrawn {
                        scope: ZoneScope::Controller,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                minimum,
            };
            condition
                .validate_stable()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(Some(condition))
        }
        "creature_attacking_controller" => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "self creature_attacking_controller cost reduction requires schema version 6+",
                ));
            }
            if !ability.has_capability("casting.cost.self_attacking_controller") {
                return Err(LoweringError::native(
                    "self creature_attacking_controller cost reduction requires capability",
                ));
            }
            if !has_exact_keys(metric, &METRIC_KEYS_WITH_COUNTER)
                || exact_u32(
                    &metric["schema_version"],
                    "creature_attacking_controller schema_version",
                )? != 4
                || !metric["color"].is_null()
                || !metric["counter_name"].is_null()
                || !metric["maximum"].is_null()
                || !metric["minimum"].is_null()
                || !metric["turn_fact"].is_null()
                || metric["require_all"].as_bool() != Some(false)
                || !metric["queries"].as_array().is_some_and(Vec::is_empty)
            {
                return Err(LoweringError::native(
                    "unsupported creature_attacking_controller metric envelope",
                ));
            }
            let condition = PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        combat_state: Some(CombatStateFilter::AttackingActor),
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::Count,
                },
                minimum: 1,
            };
            condition
                .validate_stable()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(Some(condition))
        }
        _ => Ok(None),
    }
}

fn lower_cast_cost_metric(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw_metric: &Value,
    applies_to_self: bool,
) -> LoweringResult<QueryQuantity> {
    let metric = raw_metric
        .as_object()
        .ok_or_else(|| LoweringError::native("unsupported public cast price metric"))?;
    if metric.get("maximum").is_some_and(|v| !v.is_null())
        || metric.get("minimum").is_some_and(|v| !v.is_null())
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
    if kind != "turn_value" && metric.get("turn_fact").is_some_and(|v| !v.is_null()) {
        return Err(LoweringError::native(
            "unsupported public cast price metric",
        ));
    }
    if kind != "devotion" && metric.get("color").is_some_and(|v| !v.is_null()) {
        return Err(LoweringError::native(
            "unsupported public cast price metric",
        ));
    }
    let has_v1_envelope = has_exact_keys(metric, &METRIC_KEYS_V1);
    let has_counter_envelope = has_exact_keys(metric, &METRIC_KEYS_WITH_COUNTER);
    let counter_name_is_null = metric.get("counter_name").is_none_or(Value::is_null);
    let has_empty_queries = metric
        .get("queries")
        .and_then(Value::as_array)
        .is_some_and(Vec::is_empty);

    let is_object_count_v1 = has_v1_envelope && is_version_one(&metric["schema_version"]);
    let is_object_count_v2 = (kind == "object_count"
        || kind == "total_mana_value"
        || kind == "distinct_name_count")
        && ctx.schema_version >= 6
        && has_counter_envelope
        && exact_u32(
            &metric["schema_version"],
            "object count metric schema_version",
        )? == 2
        && counter_name_is_null;

    let quantity = if ((kind == "object_count"
        || (kind == "total_mana_value" && ctx.schema_version >= 6))
        && (is_object_count_v1 || is_object_count_v2))
        || (kind == "distinct_name_count" && is_object_count_v2)
    {
        let reduction = if kind == "total_mana_value" {
            QueryReduction::SumManaValue
        } else if kind == "distinct_name_count" {
            QueryReduction::DistinctPublicNames
        } else {
            QueryReduction::Count
        };
        if ctx.schema_version >= 6 && applies_to_self && kind == "object_count"
            && let Some([left, right]) = metric["queries"].as_array().map(Vec::as_slice)
        {
            let mut terms = Vec::new();
            for query in [left, right] {
                let mut singleton = raw_metric.clone();
                singleton["queries"] = Value::Array(vec![query.clone()]);
                terms.push(lower_cast_cost_metric(ctx, ability, &singleton, true)?);
            }
            let quantity = QueryQuantity {
                domain: QueryDomain::Sum { terms },
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            };
            quantity.validate().map_err(|e| LoweringError::native(e.to_string()))?;
            return Ok(quantity);
        }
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
        let query_val = fold_singleton_subtypes_all(&raw_count["query"])?;
        let zone_name = match query_val
            .as_object()
            .and_then(|obj| obj.get("zones"))
            .and_then(Value::as_array)
        {
            Some(zones) if zones.len() == 1 => exact_str(&zones[0], "public count price zone")?,
            Some(_) => {
                return Err(LoweringError::native(
                    "public count price requires exactly one zone",
                ));
            }
            None => "battlefield",
        };
        match zone_name {
            "battlefield" => {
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
                    reduction,
                }
            }
            "exile" if ctx.schema_version >= 6 && applies_to_self
                && scope == "controller_zone" && kind == "object_count" => {
                let predicate = lower_object_predicate_ext(
                    &query_val, Some(&[Zone::Exile]), None, Some(false),
                    ctx.schema_version, true, false, false,
                )?;
                if predicate != (ObjectPredicate {
                    zones: vec![Zone::Exile], types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                }) {
                    return Err(LoweringError::native("unsupported exile cast-price query"));
                }
                QueryQuantity {
                    domain: QueryDomain::Exile { scope: ZoneScope::Controller }, predicate, reduction,
                }
            }
            "graveyard" if ctx.schema_version >= 6 => {
                let zone_scope = match scope {
                    "all_zones" => ZoneScope::AllPlayers,
                    "controller_zone" => ZoneScope::Controller,
                    "opponents_combined" => ZoneScope::Opponent,
                    _ => {
                        return Err(LoweringError::native(
                            "public count price needs an exact supported graveyard scope",
                        ));
                    }
                };
                let predicate = lower_object_predicate_ext(
                    &query_val,
                    Some(&[Zone::Graveyard]),
                    None,
                    Some(false),
                    ctx.schema_version,
                    true,
                    false,
                    false,
                )?;
                QueryQuantity {
                    domain: QueryDomain::Graveyard { scope: zone_scope },
                    predicate,
                    reduction,
                }
            }
            _ => {
                return Err(LoweringError::native(
                    "unsupported or changed object predicate zone scope",
                ));
            }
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
        && counter_name_is_null
        && has_empty_queries
        && ability.has_capability(PUBLIC_AGGREGATE_CAPABILITY)
    {
        let aggregate = &metric["aggregate"];
        if applies_to_self
            && ctx.schema_version >= 6
            && ability.has_capability("quantity_expression.distinct_public_characteristic_count")
            && aggregate.get("reduction").and_then(Value::as_str) == Some("distinct_count")
            && aggregate.get("characteristic").and_then(Value::as_str) == Some("mana_value")
        {
            let quantity = super::quantities::lower_stat_reduction(
                aggregate,
                "distinct_count",
                ctx.schema_version,
            )?;
            if quantity.domain != (QueryDomain::Graveyard { scope: ZoneScope::Controller })
                || quantity.reduction != QueryReduction::DistinctManaValues
                || quantity.predicate.types_any != [CardType::Instant, CardType::Sorcery]
            {
                return Err(LoweringError::native(
                    "distinct mana value reduction requires own graveyard instants and sorceries",
                ));
            }
            quantity
        } else {
            lower_sum_stat_reduction(aggregate, ctx.schema_version)?
        }
    } else if ctx.schema_version >= 6
        && kind == "domain"
        && (has_v1_envelope || has_counter_envelope)
        && is_version_one(&metric["schema_version"])
        && counter_name_is_null
        && has_empty_queries
    {
        QueryQuantity {
            domain: QueryDomain::BasicLandTypes {
                scope: ZoneScope::Controller,
            },
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Land],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        }
    } else if ctx.schema_version >= 6
        && kind == "devotion"
        && (has_v1_envelope || has_counter_envelope)
        && is_version_one(&metric["schema_version"])
        && counter_name_is_null
        && has_empty_queries
        && ability.has_capability(DEVOTION_CAPABILITY)
    {
        let color_code = exact_str(&metric["color"], "devotion metric color")?;
        let color = parse_color(color_code)?;
        QueryQuantity {
            domain: QueryDomain::ControllerDevotion(color),
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        }
    } else if ctx.schema_version >= 6
        && !applies_to_self
        && kind == "source_counter_count"
        && has_counter_envelope
        && exact_u32(
            &metric["schema_version"],
            "source counter metric schema_version",
        )? == 2
        && has_empty_queries
    {
        let counter_name = exact_str(
            &metric["counter_name"],
            "source counter metric counter_name",
        )?;
        let counter = lower_counter_kind(counter_name, ctx.schema_version)?;
        QueryQuantity {
            domain: QueryDomain::SourceCounter { counter },
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        }
    } else if ctx.schema_version >= 6
        && !applies_to_self
        && kind == "source_power"
        && has_counter_envelope
        && exact_u32(
            &metric["schema_version"],
            "source power metric schema_version",
        )? == 4
        && counter_name_is_null
        && has_empty_queries
        && ability.has_capability("cost.modification.public_source_power")
    {
        QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                is_source: true,
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Maximum(EffectiveStat::Power),
        }
    } else if ctx.schema_version >= 6
        && kind == "controller_experience_count"
        && has_counter_envelope
        && exact_u32(
            &metric["schema_version"],
            "controller experience metric schema_version",
        )? == 7
        && counter_name_is_null
        && has_empty_queries
        && ability.has_capability(CONTROLLER_EXPERIENCE_COST_CAPABILITY)
    {
        QueryQuantity {
            domain: QueryDomain::ControllerExperienceCounters,
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        }
    } else if ctx.schema_version >= 6
        && kind == "own_graveyard_distinct_card_types"
        && (has_v1_envelope || has_counter_envelope)
        && is_version_one(&metric["schema_version"])
        && counter_name_is_null
        && has_empty_queries
        && ability.has_capability(SELF_DISTINCT_GRAVEYARD_CARD_TYPES_CAPABILITY)
    {
        QueryQuantity {
            domain: QueryDomain::Graveyard {
                scope: ZoneScope::Controller,
            },
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::DistinctTypes,
        }
    } else if ctx.schema_version >= 6
        && kind == "permanent_color_count"
        && has_counter_envelope
        && exact_u32(
            &metric["schema_version"],
            "permanent color count metric schema_version",
        )? == 2
        && counter_name_is_null
        && has_empty_queries
    {
        QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::DistinctColors,
        }
    } else if ctx.schema_version >= 6
        && kind == "party_size"
        && (has_v1_envelope || has_counter_envelope)
        && (is_version_one(&metric["schema_version"])
            || exact_u32(&metric["schema_version"], "party_size metric schema_version")? == 2)
        && counter_name_is_null
        && has_empty_queries
    {
        QueryQuantity {
            domain: QueryDomain::PartySize,
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        }
    } else if ctx.schema_version >= 6
        && kind == "opponent_count"
        && (has_v1_envelope || has_counter_envelope)
        && is_version_one(&metric["schema_version"])
        && counter_name_is_null
        && has_empty_queries
    {
        QueryQuantity {
            domain: QueryDomain::OpponentCount,
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        }
    } else if ctx.schema_version >= 6
        && kind == "turn_value"
        && has_counter_envelope
        && exact_u32(
            &metric["schema_version"],
            "turn value metric schema_version",
        )? == 2
        && counter_name_is_null
        && has_empty_queries
    {
        let turn_fact = exact_str(&metric["turn_fact"], "turn value metric turn_fact")?;
        let turn_metric = match turn_fact {
            "opponents_attacked_count" => TurnMetric::OpponentsAttacked,
            "controller_attacked_creature_count" => TurnMetric::CreaturesAttacked {
                scope: ZoneScope::Controller,
            },
            "controller_other_spell_cast_count" => TurnMetric::SpellsCast {
                scope: ZoneScope::Controller,
            },
            "opponent_spell_cast_count" => TurnMetric::SpellsCast {
                scope: ZoneScope::Opponent,
            },
            "controller_card_draw_count" => TurnMetric::CardsDrawn {
                scope: ZoneScope::Controller,
            },
            "controller_discarded_count" => TurnMetric::CardsDiscarded {
                scope: ZoneScope::Controller,
            },
            "controller_sacrificed_permanent_count" => TurnMetric::PermanentsSacrificed {
                scope: ZoneScope::Controller,
                card_type: None,
            },
            "creature_death_count" => TurnMetric::CreaturesDied {
                scope: ZoneScope::AllPlayers,
            },
            "controller_life_gained_amount" => TurnMetric::LifeGained {
                scope: ZoneScope::Controller,
            },
            "opponent_life_lost_amount" => TurnMetric::LifeLost {
                scope: ZoneScope::Opponent,
            },
            _ => {
                return Err(LoweringError::native(format!(
                    "unsupported turn_value cast cost metric {turn_fact:?}"
                )));
            }
        };
        QueryQuantity {
            domain: QueryDomain::TurnHistory(turn_metric),
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        }
    } else {
        return Err(LoweringError::native(
            "unsupported public cast price metric",
        ));
    };

    quantity
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(quantity)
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
    if ctx.schema_version >= 6
        && let Some([left, right]) = reduction["terms"].as_array().map(Vec::as_slice)
    {
        let threshold = |term: &Value| -> LoweringResult<PublicCondition> {
            if !term.as_object().is_some_and(|map| has_exact_keys(map, &["metric", "reduction", "schema_version"]))
                || !is_version_one(&term["schema_version"])
                || term["reduction"] != serde_json::json!({"GENERIC":1})
                || term["metric"]["kind"] != "fixed_public_threshold"
                || term["metric"]["minimum"].as_i64() != Some(1)
            {
                return Err(LoweringError::native("paired prices require two unit thresholds"));
            }
            lower_self_public_condition(ctx, ability, &term["metric"])?
                .ok_or_else(|| LoweringError::native("unsupported independent threshold"))
        };
        let conditions = [threshold(left)?, threshold(right)?];
        if conditions[0] == conditions[1] {
            return Err(LoweringError::native("duplicate threshold requires explicit weighting"));
        }
        let modifier = CastCostModifier {
            rule: Some(CastPriceRule::IndependentThresholds { conditions: Box::new(conditions) }),
            predicate: ObjectPredicate { zones: vec![Zone::Stack], ..Default::default() },
            generic_reduction: 1, generic_increase: 0, quantity: None,
            affected_controller: AffectedSpellController::SourceController,
            applies_to_self: true, condition: None, target_condition: None,
        };
        modifier.validate().map_err(LoweringError::native)?;
        return Ok(AbilityKind::CastCost { modifier });
    }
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
    let special = lower_self_price_rule(ctx, &term["metric"], &term["reduction"])?;
    let colored = ctx.schema_version >= 6
        && term["reduction"] == serde_json::json!({"GENERIC":2,"U":1})
        && term["metric"]["kind"] == "turn_fact"
        && term["metric"]["turn_fact"] == "controller_cast_instant_or_sorcery";
    if special.is_none() && !colored && (per_map.len() != 1 || !per_map.contains_key("GENERIC")) {
        let keys: Vec<&str> = per_map.keys().map(String::as_str).collect();
        return Err(LoweringError::native(format!(
            "color-specific self cost reduction {keys:?} cannot be lowered into CastCostModifier.generic_reduction"
        )));
    }
    let generic_reduction = match per_map.get("GENERIC") {
        Some(raw) => exact_u16(raw, "self cost reduction GENERIC")?,
        None => 0,
    };
    if generic_reduction == 0 && special.is_none() {
        return Err(LoweringError::native(
            "public price term must reduce positive generic mana per object",
        ));
    }
    let (quantity, condition) = if special.is_some()
        && !matches!(special, Some(CastPriceRule::ColoredPerObject { .. }))
    {
        (None, None)
    } else { match lower_self_public_condition(ctx, ability, &term["metric"])? {
        Some(condition) => (None, Some(condition)),
        None => (
            Some(lower_cast_cost_metric(ctx, ability, &term["metric"], true)?),
            None,
        ),
    } };

    let modifier = CastCostModifier {
        rule: special.or_else(|| colored.then_some(CastPriceRule::Colored { adjustment: [0, -1, 0, 0, 0] })),
        predicate: ObjectPredicate {
            zones: vec![Zone::Stack],
            ..ObjectPredicate::default()
        },
        affected_controller: AffectedSpellController::SourceController,
        generic_reduction,
        generic_increase: 0,
        quantity,
        applies_to_self: true,
        condition,
        target_condition: None,
    };
    modifier
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::CastCost { modifier })
}

fn lower_self_price_rule(
    ctx: &LoweringContext<'_>,
    metric: &Value,
    reduction: &Value,
) -> LoweringResult<Option<CastPriceRule>> {
    if ctx.schema_version < 6 {
        return Ok(None);
    }
    let empty_metric = |kind: &str, maximum: Value, fact: Value, version: u16| {
        let mut raw = serde_json::json!({
            "kind": kind, "color": null, "maximum": maximum, "minimum": null,
            "turn_fact": fact, "queries": [], "require_all": false, "schema_version": version
        });
        if version == 2 {
            raw["counter_name"] = Value::Null;
        }
        raw
    };
    let generic = reduction.as_object().is_some_and(|map| {
        map.len() == 1 && map.get("GENERIC").and_then(Value::as_u64).is_some_and(|n| n > 0 && n <= u64::from(u16::MAX))
    });
    if generic && let Some(rule) = opponent_limits::lower(ctx, metric)? {
        return Ok(Some(rule));
    }
    if reduction == &serde_json::json!({"GENERIC":1})
        && *metric == empty_metric("opponent_colorless_land_count", Value::Null, Value::Null, 2)
    {
        return Ok(Some(CastPriceRule::OpponentColorlessLandCount));
    }
    if generic && *metric == empty_metric("life_difference", Value::Null, Value::Null, 2) {
        return Ok(Some(CastPriceRule::ControllerLifeBelowStart));
    }
    if generic && *metric == empty_metric("public_player_permanent_counter_total", Value::Null, Value::Null, 2) {
        return Ok(Some(CastPriceRule::BattlefieldAndPlayerCounters));
    }
    if generic {
        let stock_query = |scope: &str, card_type: &str| serde_json::json!({
            "schema_version":1, "scope":scope, "query":{
                "zones":["battlefield"], "types_all":[card_type], "types_any":[],
                "colors_all":[], "colors_any":[], "excluded_types":[], "keywords_all":[],
                "subtypes_all":[], "supertypes_all":[], "controller":null, "owner":null,
                "known_to_actor":null, "exclude_ref":null, "include_phased_out":false,
                "token":null, "tapped":null
            }
        });
        let mut advantage = empty_metric("opponent_count_difference", Value::Null, Value::Null, 2);
        advantage["minimum"] = serde_json::json!(4);
        advantage["queries"] = serde_json::json!([
            stock_query("any_opponent", "creature"), stock_query("controller_zone", "creature")
        ]);
        if *metric == advantage {
            return Ok(Some(CastPriceRule::OpponentBattlefieldCountAdvantage {
                card_type: CardType::Creature, minimum: 4,
            }));
        }
        let mut maximum = empty_metric("opponent_maximum_artifact_count", Value::Null, Value::Null, 6);
        maximum["counter_name"] = Value::Null;
        maximum["queries"] = serde_json::json!([stock_query("any_opponent", "artifact")]);
        if *metric == maximum {
            return Ok(Some(CastPriceRule::MaximumOpponentBattlefieldCount { card_type: CardType::Artifact }));
        }
    }
    if generic && *metric == empty_metric("opponent_hand_count", serde_json::json!(0), Value::Null, 2) {
        return Ok(Some(CastPriceRule::OpponentWithEmptyHand));
    }
    if *reduction == serde_json::json!({"U":1})
        && *metric == empty_metric("turn_fact", Value::Null, serde_json::json!("opponent_cast_two_spells"), 1)
    {
        return Ok(Some(CastPriceRule::OpponentCastTwoSpells));
    }
    if metric["kind"] == "object_count" {
        for (symbol, color) in [("W", ManaColor::White), ("U", ManaColor::Blue), ("B", ManaColor::Black), ("R", ManaColor::Red), ("G", ManaColor::Green)] {
            if reduction.as_object().is_some_and(|map| map.len() == 1 && map.get(symbol).and_then(Value::as_u64) == Some(1)) {
                return Ok(Some(CastPriceRule::ColoredPerObject { color }));
            }
        }
    }
    Ok(None)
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

fn parse_mana_value_filter(
    modifier_map: &Map<String, Value>,
) -> LoweringResult<Option<ManaValueFilter>> {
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

/// Lower a validated `casting.bargain.optional-sacrifice.v1` `cast.cost` ability
/// into [`BargainCostSpec`]. Caller (`lowering/mod.rs`) attaches the returned spec
/// onto the owning spell's `CostSpec::bargain`.
pub(crate) fn bargain_cost_spec(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<BargainCostSpec>> {
    if ctx.schema_version < 6 || ability.event != "cast.cost" {
        return Ok(None);
    }
    let mut found = None;
    for row in &ability.handlers {
        if row.get("handler_id").and_then(Value::as_str) != Some(additional::BARGAIN_HANDLER_ID) {
            continue;
        }
        let map = row.as_object().ok_or_else(|| {
            LoweringError::native("Bargain handler entry must be an object")
        })?;
        let parsed = additional::parse_bargain_handler(ctx.schema_version, map)?;
        if found.is_some() {
            return Err(LoweringError::native(
                "Duplicate Bargain handler on cast.cost ability",
            ));
        }
        let generic_reduction = ctx.program.abilities.iter()
            .filter(|candidate| candidate.resolved_face_id() == ability.resolved_face_id())
            .filter(|candidate| candidate.handlers.iter().any(|handler|
                handler["handler_id"] == "modification.cast-cost.declared-instance.v1"))
            .map(|candidate| {
                let context = ctx.for_ability(candidate)?;
                let (declaration, reduction) = bargain_generic_reduction(&context, candidate)?;
                if declaration.key != ability.key {
                    return Err(LoweringError::native("Bargain reduction is bound to a different declaration"));
                }
                Ok(reduction)
            }).collect::<LoweringResult<Vec<_>>>()?;
        let reduction = match generic_reduction.as_slice() {
            [] => 0,
            [reduction] => *reduction,
            _ => return Err(LoweringError::native("Bargain has more than one declared reduction")),
        };
        let spec = BargainCostSpec {
            instance_id: parsed.instance_id,
            generic_reduction: reduction,
        };
        spec.validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        found = Some(spec);
    }
    Ok(found)
}

/// Validate the exact same-face declaration and independent price-reduction line.
pub(crate) fn bargain_generic_reduction<'a>(
    ctx: &LoweringContext<'a>, ability: &AbilityIR,
) -> LoweringResult<(&'a AbilityIR, u16)> {
    use serde_json::json;
    let invalid = || LoweringError::native("Bargain reduction requires its exact printed declaration and fixed generic amount");
    let [handler] = ability.handlers.as_slice() else { return Err(invalid()); };
    let line = ability.source_line().filter(|line| *line > 1).ok_or_else(invalid)?;
    let reduction = handler["reduction"]["generic_reduction"].as_u64()
        .and_then(|amount| u16::try_from(amount).ok()).filter(|amount| *amount > 0)
        .ok_or_else(invalid)?;
    if ctx.schema_version != 6 || ctx.record.layout != "normal" || !ctx.record.faces.is_empty()
        || ability.resolved_face_id() != Some("front")
        || ability.ability_id != format!("static:front:n{line}")
        || ability.key != format!("{}:{}", ctx.record.oracle_id, ability.ability_id)
        || ability.event != "cast.cost.modify" || ability.active_zone != "all"
        || ability.requires_arbiter || ability.trust_level != "trusted"
        || ability.template_id() != Some("linked-declared-cost-generic-reduction-v1")
        || !ability.effects.is_empty() || !ability.modes.is_empty()
        || ability.target_schema.is_some() || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some() || ability.destination.is_some() || ability.event_condition.is_some()
        || ability.capability_dependencies != ["casting.additional_cost.bargain",
            "casting.additional_cost.declared_instance", "casting.cost.self_public_reduction"]
    {
        return Err(invalid());
    }
    let instance = format!("front:bargain:{}", line - 1);
    if *handler != json!({
        "event":"cast.cost.modify","handler_id":"modification.cast-cost.declared-instance.v1",
        "requires_complete_card_program":true,"schema_version":1,
        "reduction":{"schema_version":1,"generic_reduction":reduction,
            "condition":{"kind":"declared_cast_cost","schema_version":1,"cost_kind":"bargain","instance_id":instance}},
    }) {
        return Err(invalid());
    }
    let declaration_id = format!("static:front:n{}", line - 1);
    let mut sources = ctx.program.abilities.iter().filter(|source|
        source.resolved_face_id() == Some("front") && source.ability_id == declaration_id
        && source.key == format!("{}:{declaration_id}", ctx.record.oracle_id)
        && source.source_line() == Some(line - 1) && source.event == "cast.cost"
        && source.active_zone == "all" && source.trust_level == "trusted" && !source.requires_arbiter
        && source.template_id() == Some("printed-bargain-declaration-v1")
        && source.capability_dependencies == ["casting.additional_cost.bargain"]
        && source.effects.is_empty() && source.modes.is_empty()
        && source.target_schema.is_none() && source.cost_schema.is_none()
        && source.trigger_limit.is_none() && source.destination.is_none() && source.event_condition.is_none()
        && source.handlers == [json!({
            "event":"cast.cost","handler_id":"casting.bargain.optional-sacrifice.v1",
            "requires_complete_card_program":true,"schema_version":1,
            "bargain":{"schema_version":1,"instance_id":instance},
        })]);
    let declaration = sources.next().filter(|_| sources.next().is_none()).ok_or_else(invalid)?;
    crate::lowering::cast_permissions::verify_front_source_line(
        ctx, ability, u64::from(line), &format!("This spell costs {{{reduction}}} less to cast if it's bargained."),
        "Bargain reduction",
    )?;
    Ok((declaration, reduction))
}

/// Lower a validated `casting.conspire.fixed-tap.v1` `cast.cost` ability into
/// [`ConspireCostSpec`]. Caller (`lowering/mod.rs`) appends the returned spec
/// onto the owning spell's `CostSpec::conspire` (rejecting duplicates).
pub(crate) fn conspire_cost_spec(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<ConspireCostSpec>> {
    if ctx.schema_version < 6 || ability.event != "cast.cost" {
        return Ok(None);
    }
    let mut found = None;
    for row in &ability.handlers {
        if row.get("handler_id").and_then(Value::as_str) != Some(additional::CONSPIRE_HANDLER_ID) {
            continue;
        }
        let map = row.as_object().ok_or_else(|| {
            LoweringError::native("Conspire handler entry must be an object")
        })?;
        let parsed = additional::parse_conspire_handler(ctx.schema_version, map)?;
        if found.is_some() {
            return Err(LoweringError::native(
                "Duplicate Conspire handler on cast.cost ability",
            ));
        }
        let spec = ConspireCostSpec {
            instance_id: parsed.instance_id,
        };
        spec.validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        found = Some(spec);
    }
    Ok(found)
}

/// Lower a validated `casting.casualty.fixed-sacrifice.v1` `cast.cost` ability into
/// [`CasualtyCostSpec`]. Caller (`lowering/mod.rs`) appends the returned spec onto
/// the owning spell's `CostSpec::casualty` (rejecting duplicates).
pub(crate) fn casualty_cost_spec(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<CasualtyCostSpec>> {
    if ctx.schema_version < 6 || ability.event != "cast.cost" {
        return Ok(None);
    }
    let mut found = None;
    for row in &ability.handlers {
        if row.get("handler_id").and_then(Value::as_str) != Some(additional::CASUALTY_HANDLER_ID) {
            continue;
        }
        let map = row.as_object().ok_or_else(|| {
            LoweringError::native("Casualty handler entry must be an object")
        })?;
        let parsed = additional::parse_casualty_handler(ctx.schema_version, map)?;
        if found.is_some() {
            return Err(LoweringError::native(
                "Duplicate Casualty handler on cast.cost ability",
            ));
        }
        let spec = CasualtyCostSpec {
            instance_id: parsed.instance_id,
            minimum_power: parsed.minimum_power,
        };
        spec.validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        found = Some(spec);
    }
    Ok(found)
}

fn check_w8_cast_cost_addon(schema_version: u16, ability: &AbilityIR) -> LoweringResult<()> {
    if schema_version < 6 {
        return Ok(());
    }
    for row in &ability.handlers {
        let Some(handler_id) = row.get("handler_id").and_then(Value::as_str) else {
            continue;
        };
        let Some(map) = row.as_object() else {
            continue;
        };
        match handler_id {
            super::entry::paid_copy::PAID_ENTRY_COPY_HANDLER_ID => {
                let spec =
                    super::entry::paid_copy::parse_paid_entry_copy_handler(schema_version, map)?;
                return Err(LoweringError::native(format!(
                    "Paid entry copy handler ({}, keyword={:?}) has no CostSpec/AbilityKind variant yet",
                    super::entry::paid_copy::PAID_ENTRY_COPY_HANDLER_ID,
                    spec.keyword
                )));
            }
            splice::SPLICE_HANDLER_ID => {
                let _spec = splice::parse_splice_handler(schema_version, map)?;
                continue;
            }
            additional::PER_TARGET_MANA_HANDLER_ID => {
                let spec =
                    additional::parse_per_target_mana_handler(schema_version, map)?;
                return Err(LoweringError::native(format!(
                    "Per-target mana cost handler ({}, free_targets={}) has no CostSpec::per_target_mana variant yet",
                    additional::PER_TARGET_MANA_HANDLER_ID,
                    spec.free_targets
                )));
            }
            additional::BARGAIN_HANDLER_ID => {
                let spec = additional::parse_bargain_handler(schema_version, map)?;
                return Err(LoweringError::native(format!(
                    "Bargain optional-sacrifice handler ({}, instance_id={}) must be lowered via costs::bargain_cost_spec onto the owning spell CostSpec",
                    additional::BARGAIN_HANDLER_ID,
                    spec.instance_id
                )));
            }
            additional::PAIRED_KICKER_HANDLER_ID => {
                let _spec =
                    additional::parse_paired_kicker_handler(schema_version, map)?;
                return Err(LoweringError::native(format!(
                    "Paired kicker handler ({}) has no CostSpec::paired_kicker variant yet",
                    additional::PAIRED_KICKER_HANDLER_ID
                )));
            }
            additional::REPLICATE_HANDLER_ID => {
                let spec = additional::parse_replicate_handler(schema_version, map)?;
                return Err(LoweringError::native(format!(
                    "Replicate handler ({}, aura_spell={:?}) was not routed through replicate_addon",
                    additional::REPLICATE_HANDLER_ID,
                    spec.aura_spell
                )));
            }
            additional::CASUALTY_HANDLER_ID => {
                let spec = additional::parse_casualty_handler(schema_version, map)?;
                return Err(LoweringError::native(format!(
                    "Casualty handler ({}, minimum_power={}) must be lowered via costs::casualty_cost_spec onto the owning spell CostSpec",
                    additional::CASUALTY_HANDLER_ID,
                    spec.minimum_power
                )));
            }
            additional::CONSPIRE_HANDLER_ID => {
                let spec = additional::parse_conspire_handler(schema_version, map)?;
                return Err(LoweringError::native(format!(
                    "Conspire handler ({}, instance_id={}) is routed in lowering/mod.rs (optional copy retargeting still pending PendingInstruction choice API)",
                    additional::CONSPIRE_HANDLER_ID,
                    spec.instance_id
                )));
            }
            "casting.kicker.variable-mana.v1" => {
                return Err(LoweringError::native(
                    "Variable-mana kicker (casting.kicker.variable-mana.v1) requires variable-X kicker support on CostSpec (fixed Option<ManaCost> only today)",
                ));
            }
            "casting.bestow.variable-mana.v1" => {
                return Err(LoweringError::native(
                    "Variable-mana bestow (casting.bestow.variable-mana.v1) requires x_symbols support on CastPermission::Bestow",
                ));
            }
            "casting.replicate.artifact-grant.v1" => {
                return Err(LoweringError::native(
                    "Granted replicate for artifact spells (casting.replicate.artifact-grant.v1) requires a continuous replicate-grant StaticEffect/AbilityKind variant",
                ));
            }
            "casting.cost.more-than-meets-the-eye.fixed-mana.v1" => {
                return Err(LoweringError::native(
                    "More Than Meets the Eye (casting.cost.more-than-meets-the-eye.fixed-mana.v1) requires a CastPermission converted-cast variant",
                ));
            }
            "permission.cast.own-turn-creature-three-other-exile.v1"
            | "permission.cast.source-nonbattlefield-arrival.v1"
            | "permission.cast.source-current-mill.v1"
            | "permission.cast.source-once-own-turn.tapped-entry.v1"
            | "permission.cast.source-once-own-turn.graveyard-exile.v1"
            | "permission.cast.source-graveyard-retrace.v1"
            | "permission.action.source-graveyard-permanent-types.v1"
            | "permission.cast.source-once-graveyard-mv3-death-exile-life.v1"
            | "permission.action.source-library-arrival-shared.v1" => {
                return Err(LoweringError::native(format!(
                    "Battlefield graveyard cast/play permission ({handler_id}) is not yet representable on CastPermission::SourceOnceOwnTurn",
                )));
            }
            _ => {}
        }
    }
    if ability.event == "cast.cost" && ability.handlers.is_empty() {
        return Err(LoweringError::native(
            "cast.cost envelope has empty handlers[] (requires structured handler payload)",
        ));
    }
    Ok(())
}

/// Lower a `modification.cast-cost.targeted-fixed.v1` v2 `target_schema` losslessly
/// into a validated [`ObjectPredicate`] for [`CastCostModifier::target_condition`].
fn lower_targeted_cost_target_schema(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<ObjectPredicate> {
    const ALLOWED_KEYS: &[&str] = &[
        "categories",
        "count",
        "zones",
        "controller_relation",
        "types_all",
        "types_any",
        "subtypes_any",
        "supertypes_any",
        "colors_any",
        "keywords_all",
        "token",
        "mana_value",
        "mana_value_max",
        "source_exclusion",
        "state_predicate",
        "combat_state",
        "damage_history",
    ];
    let map = raw.as_object().ok_or_else(|| {
        LoweringError::native("targeted-fixed v2 target_schema must be an object")
    })?;
    for key in map.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "targeted-fixed v2 target_schema has unsupported field `{key}`"
            )));
        }
    }

    if exact_u16(&map["count"], "targeted_fixed.target_schema.count")? != 1 {
        return Err(LoweringError::native(
            "targeted-fixed v2 target_schema requires count == 1",
        ));
    }

    let zones = map["zones"].as_array().ok_or_else(|| {
        LoweringError::native("targeted-fixed v2 target_schema.zones must be an array")
    })?;
    if zones.len() != 1 {
        return Err(LoweringError::native(
            "targeted-fixed v2 target_schema requires exactly one zone",
        ));
    }
    let zone_name = exact_str(&zones[0], "targeted_fixed.target_schema.zones[0]")?;
    let categories = map["categories"].as_array().ok_or_else(|| {
        LoweringError::native("targeted-fixed v2 target_schema.categories must be an array")
    })?;
    if categories.len() != 1 {
        return Err(LoweringError::native(
            "targeted-fixed v2 target_schema requires exactly one category",
        ));
    }
    let category = exact_str(&categories[0], "targeted_fixed.target_schema.categories[0]")?;
    let zone = match (zone_name, category) {
        ("battlefield", "permanent") => Zone::Battlefield,
        ("stack", "spell") => Zone::Stack,
        ("graveyard", "card") => Zone::Graveyard,
        _ => {
            return Err(LoweringError::native(format!(
                "targeted-fixed v2 target_schema unsupported zone/category ({zone_name}/{category})"
            )));
        }
    };

    let mut normalized = Map::new();
    for passthrough in [
        "zones",
        "types_all",
        "types_any",
        "subtypes_any",
        "colors_any",
        "keywords_all",
        "token",
        "mana_value_max",
        "state_predicate",
    ] {
        if let Some(val) = map.get(passthrough) {
            normalized.insert(passthrough.to_string(), val.clone());
        }
    }

    if let Some(rel_val) = map.get("controller_relation") {
        let mapped = match exact_str(rel_val, "targeted_fixed.target_schema.controller_relation")? {
            "you" => "$controller",
            "opponent" => "opponent",
            "any" => "any",
            other => {
                return Err(LoweringError::native(format!(
                    "targeted-fixed v2 unsupported controller_relation `{other}`"
                )));
            }
        };
        normalized.insert("controller".to_string(), Value::String(mapped.to_string()));
    }

    if let Some(sup_val) = map.get("supertypes_any") {
        let arr = sup_val.as_array().ok_or_else(|| {
            LoweringError::native("targeted-fixed v2 supertypes_any must be an array")
        })?;
        if arr.len() != 1 {
            return Err(LoweringError::native(
                "targeted-fixed v2 supertypes_any requires exactly one entry for lossless lowering",
            ));
        }
        normalized.insert("supertypes_all".to_string(), Value::Array(arr.clone()));
    }

    let exclude_source = match map.get("source_exclusion") {
        Some(v) => Some(exact_bool(
            v,
            "targeted_fixed.target_schema.source_exclusion",
        )?),
        None => None,
    };

    let mana_value_exact = match map.get("mana_value") {
        Some(v) => {
            if map.contains_key("mana_value_max") {
                return Err(LoweringError::native(
                    "targeted-fixed v2 target_schema cannot combine mana_value and mana_value_max",
                ));
            }
            Some(exact_u32(v, "targeted_fixed.target_schema.mana_value")?)
        }
        None => None,
    };

    let combat_state = match map.get("combat_state") {
        Some(v) => {
            if zone != Zone::Battlefield {
                return Err(LoweringError::native(
                    "targeted-fixed v2 combat_state requires battlefield zone",
                ));
            }
            let filter = match exact_str(v, "targeted_fixed.target_schema.combat_state")? {
                "attacking" => CombatStateFilter::Attacking,
                "blocking" => CombatStateFilter::Blocking,
                "attacking_or_blocking" => CombatStateFilter::AttackingOrBlocking,
                "attacking_or_tapped" => CombatStateFilter::AttackingOrTapped,
                "blocking_or_tapped" => CombatStateFilter::BlockingOrTapped,
                "nonattacking" => CombatStateFilter::Nonattacking,
                other => {
                    return Err(LoweringError::native(format!(
                        "targeted-fixed v2 unsupported combat_state `{other}`"
                    )));
                }
            };
            Some(filter)
        }
        None => None,
    };

    let damage_history = match map.get("damage_history") {
        Some(v) => {
            if zone != Zone::Battlefield {
                return Err(LoweringError::native(
                    "targeted-fixed v2 damage_history requires battlefield zone",
                ));
            }
            let dh_map = v.as_object().ok_or_else(|| {
                LoweringError::native("targeted-fixed v2 damage_history must be an object")
            })?;
            if !has_exact_keys(dh_map, &["kind"]) {
                return Err(LoweringError::native(
                    "targeted-fixed v2 damage_history requires exact key `kind`",
                ));
            }
            let filter = match exact_str(
                &dh_map["kind"],
                "targeted_fixed.target_schema.damage_history.kind",
            )? {
                "was_dealt_damage" => DamageHistoryFilter::WasDealtDamage,
                "dealt_damage_to_actor" => DamageHistoryFilter::DealtDamageToActor,
                "dealt_damage" => DamageHistoryFilter::DealtDamage,
                other => {
                    return Err(LoweringError::native(format!(
                        "targeted-fixed v2 unsupported damage_history kind `{other}`"
                    )));
                }
            };
            Some(filter)
        }
        None => None,
    };

    let mut predicate = lower_object_predicate_ext(
        &Value::Object(normalized),
        Some(&[zone]),
        None,
        exclude_source,
        schema_version,
        true,
        true,
        false,
    )?;

    if let Some(mv) = mana_value_exact {
        predicate.mana_value = Some(ManaValueFilter::Equal(mv));
    }
    if let Some(cs) = combat_state {
        if predicate.combat_state.is_some() {
            return Err(LoweringError::native(
                "targeted-fixed v2 target_schema specifies contradictory combat_state",
            ));
        }
        predicate.combat_state = Some(cs);
    }
    if let Some(dh) = damage_history {
        predicate.damage_history = Some(dh);
    }

    predicate
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(predicate)
}

fn lower_targeted_fixed_tax(
    ability: &AbilityIR,
    subject: additional::TargetedCostSubject,
    generic: i32,
) -> LoweringResult<AbilityKind> {
    closed_carrier(
        ability,
        &[additional::TARGETED_FIXED_COST_HANDLER_ID],
        Some(FIXED_SPELL_COST_REDUCTION_EVENT),
        Some("battlefield"),
        &[TARGETED_FIXED_GENERIC_CAPABILITY],
    )?
    .ok_or_else(|| LoweringError::native("targeted tax requires a closed battlefield carrier"))?;
    let generic_increase = u16::try_from(generic)
        .ok()
        .filter(|amount| *amount > 0)
        .ok_or_else(|| LoweringError::native("targeted tax requires a positive u16 increase"))?;
    let mut target = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        ..ObjectPredicate::default()
    };
    match subject {
        additional::TargetedCostSubject::Source => target.is_source = true,
        additional::TargetedCostSubject::ControlledCommander => {
            target.commander = Some(true);
            target.controller = ControllerRelation::ContextController;
        }
        _ => return Err(LoweringError::native("unsupported targeted tax subject")),
    }
    let modifier = CastCostModifier {
        rule: None,
        predicate: ObjectPredicate {
            zones: vec![Zone::Stack],
            ..ObjectPredicate::default()
        },
        generic_reduction: 0,
        generic_increase,
        affected_controller: AffectedSpellController::Opponents,
        quantity: None,
        applies_to_self: false,
        condition: None,
        target_condition: Some(target),
    };
    modifier.validate().map_err(LoweringError::native)?;
    Ok(AbilityKind::CastCost { modifier })
}

fn lower_targeted_fixed_v2_modifier(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    generic: i32,
    target_schema_json: &Value,
) -> LoweringResult<AbilityKind> {
    let Some(_) = closed_carrier(
        ability,
        &[additional::TARGETED_FIXED_COST_HANDLER_ID],
        Some(FIXED_SPELL_COST_REDUCTION_EVENT),
        Some("all"),
        &[
            TARGETED_SELF_REDUCTION_CAPABILITY,
            TARGETED_FIXED_GENERIC_CAPABILITY,
        ],
    )?
    else {
        return Err(LoweringError::native(
            "targeted-fixed v2 requires a closed trusted cast.cost.modify carrier",
        ));
    };
    let mag = generic.checked_neg().ok_or_else(|| {
        LoweringError::native("targeted-fixed v2 generic reduction overflowed i32")
    })?;
    let generic_reduction = u16::try_from(mag).map_err(|_| {
        LoweringError::native("targeted-fixed v2 generic reduction must fit in u16")
    })?;
    if generic_reduction == 0 {
        return Err(LoweringError::native(
            "targeted-fixed v2 generic reduction must be positive",
        ));
    }
    use _np_rules_native::game::artifacts::object_predicate::{StackItemFilter, TargetPredicateFilter};
    let target_condition = if ctx.schema_version >= 6 && target_schema_json == &serde_json::json!({
        "zones": ["stack"], "categories": ["spell", "ability"], "count": 1,
        "predicate": "stack_targets_controlled_power_seven_creature_v1", "source_exclusion": true,
    }) {
        let printed_clause = format!(
            "This spell costs {{{generic_reduction}}} less to cast if it targets a spell or ability that targets a creature you control with power 7 or greater."
        );
        let oracle = ctx.face.map_or(ctx.record.oracle_text.as_str(), |face| face.oracle_text.as_str());
        if !oracle.lines().any(|line| line.trim() == printed_clause) {
            return Err(LoweringError::native("stack target price differs from the pinned source clause"));
        }
        ObjectPredicate {
            zones: vec![Zone::Stack],
            target_predicate: Some(TargetPredicateFilter::StackItem(
                StackItemFilter::TargetsControlledCreatureWithPowerAtLeast(7))),
            ..ObjectPredicate::default()
        }
    } else {
        lower_targeted_cost_target_schema(target_schema_json, ctx.schema_version)?
    };
    let modifier = CastCostModifier {
        rule: None,
        predicate: ObjectPredicate {
            zones: vec![Zone::Stack],
            ..ObjectPredicate::default()
        },
        affected_controller: AffectedSpellController::SourceController,
        generic_reduction,
        generic_increase: 0,
        quantity: None,
        applies_to_self: true,
        condition: None,
        target_condition: Some(target_condition),
    };
    modifier
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::CastCost { modifier })
}

/// Unified entry point for self-public count/sum reductions, fixed-query stack
/// spell cost reductions, and validated mana-floor diagnostics (`cast.cost.modify`).
pub(super) fn lower_first_face_down_creature_reduction(
    ctx: &LoweringContext<'_>, ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(handler) = closed_carrier(ability, &["ability.static.first-face-down-cast-discount.v1"],
        Some("characteristics.evaluate"), Some("battlefield"),
        &["casting.cost.first_face_down_creature_reduction", "casting.cost.modifier.fixed_query",
            "casting.cost.static_face_down_creature_reduction"],
    )? else { return Ok(None); };
    let amount = exact_u16(handler.get("generic_reduction").unwrap_or(&Value::Null), "face-down generic saving")?;
    if ctx.schema_version < 6 || amount == 0 || !ability.modes.is_empty()
        || !has_exact_keys(handler, &["event","handler_id","schema_version","generic_reduction"])
        || !is_version_one(&handler["schema_version"])
    {
        return Err(LoweringError::native("first face-down price requires its closed generic reduction"));
    }
    let modifier = CastCostModifier {
        rule: Some(CastPriceRule::FirstFaceDownCreature),
        predicate: ObjectPredicate {
            zones: vec![Zone::Stack], types_all: vec![CardType::Creature], ..Default::default()
        },
        generic_reduction: amount, generic_increase: 0,
        affected_controller: AffectedSpellController::SourceController, quantity: None,
        applies_to_self: false, condition: None, target_condition: None,
    };
    modifier.validate().map_err(LoweringError::native)?;
    Ok(Some(AbilityKind::CastCost { modifier }))
}

pub fn lower_cost_modifier(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 3 {
        return Ok(None);
    }

    if ability.event == "cast.cost" {
        if ability.handlers.iter().any(|row| {
            row.get("handler_id").and_then(Value::as_str) == Some(NONMANA_KICKER_HANDLER_ID)
        }) {
            return Err(LoweringError::native(
                "Nonmana kicker requires CostSpec optional nonmana kicker support",
            ));
        }
        if ctx.schema_version >= 6 {
            for row in &ability.handlers {
                if row.get("handler_id").and_then(Value::as_str)
                    == Some(splice::SPLICE_HANDLER_ID)
                {
                    if ability.handlers.len() != 1 {
                        return Err(LoweringError::native(
                            "Splice cast.cost ability cannot silently drop additional handlers",
                        ));
                    }
                    let map = row.as_object().ok_or_else(|| {
                        LoweringError::native("Splice cast.cost handler must be an object")
                    })?;
                    let spec = splice::lower_splice_spec(ctx.schema_version, map)?;
                    if map.get("splice").and_then(|node| node.pointer("/zone_change/schema_version"))
                        .and_then(Value::as_u64) == Some(6)
                    {
                        let clause = "Splice onto Arcane—Return a blue creature you control to its owner's hand.";
                        let valid = ctx.face.is_some_and(|face| {
                            ability.source_line().and_then(|line| line.checked_sub(1))
                                .and_then(|index| face.oracle_text.lines().nth(index as usize))
                                .is_some_and(|printed| {
                                    super::cast_permissions::without_parenthetical_reminder(printed).trim() == clause
                                })
                        });
                        if !valid || !ctx.is_current_face(ability) || spec.mana.is_some() || spec.tap.is_some()
                            || spec.quality != _np_rules_native::game::artifacts::cost::SpliceQuality::Arcane
                        {
                            return Err(LoweringError::native("blue return Splice requires its exact printed Arcane clause"));
                        }
                    }
                    return Ok(Some(AbilityKind::Splice { spec }));
                }
            }
        }
        check_w8_cast_cost_addon(ctx.schema_version, ability)?;
    }

    if ability.event != FIXED_SPELL_COST_REDUCTION_EVENT {
        return Ok(None);
    }

    if ctx.schema_version >= 6 {
        if let Some(ability) = optional_life_color::lower(ctx, ability)? {
            return Ok(Some(ability));
        }
    }

    if ctx.schema_version >= 6 {
        for row in &ability.handlers {
            if row.get("handler_id").and_then(Value::as_str)
                == Some(additional::TARGETED_FIXED_COST_HANDLER_ID)
            {
                let map = row.as_object().ok_or_else(|| {
                    LoweringError::native(
                        "Targeted fixed cast-cost modifier handler must be an object",
                    )
                })?;
                let spec = additional::parse_targeted_fixed_cost_handler(
                    ctx.schema_version,
                    map,
                )?;
                if let Some(modifier) = declared_targets::lower(ctx, ability, &spec)? {
                    return Ok(Some(AbilityKind::CastCost { modifier }));
                }
                let variant = match spec {
                    additional::TargetedFixedCostModifierSpec::V2 {
                        subject: additional::TargetedCostSubject::SpellTarget,
                        generic,
                        target_schema_json,
                    } if generic < 0 => {
                        return lower_targeted_fixed_v2_modifier(
                            ctx,
                            ability,
                            generic,
                            &target_schema_json,
                        )
                        .map(Some);
                    }
                    additional::TargetedFixedCostModifierSpec::V1 { subject, generic } => {
                        return lower_targeted_fixed_tax(ability, subject, generic).map(Some);
                    }
                    additional::TargetedFixedCostModifierSpec::V2 { .. } => {
                        "v2(subject,generic,target_schema)"
                    }
                    additional::TargetedFixedCostModifierSpec::V3 {
                        subject, caster_relation, generic: -2, target_schema_json,
                    } => {
                        use additional::{TargetedCasterRelation, TargetedCostSubject};
                        closed_carrier(
                            ability, &[additional::TARGETED_FIXED_COST_HANDLER_ID],
                            Some(FIXED_SPELL_COST_REDUCTION_EVENT), Some("battlefield"),
                            &[TARGETED_FIXED_GENERIC_CAPABILITY, "casting.cost.battlefield_target_generic_reduction"],
                        )?.ok_or_else(|| LoweringError::native("missing targeted price carrier"))?;
                        let mut target = ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() };
                        let affected_controller = match (subject, caster_relation, target_schema_json) {
                            (TargetedCostSubject::Source, TargetedCasterRelation::Any, None) => {
                                target.is_source = true;
                                AffectedSpellController::AllPlayers
                            }
                            (TargetedCostSubject::SpellTarget, TargetedCasterRelation::SourceController, Some(schema))
                                if schema == serde_json::json!({"categories":["permanent"],"count":1,
                                    "types_any":["creature"],"zones":["battlefield"]}) => {
                                target.types_any.push(CardType::Creature);
                                AffectedSpellController::SourceController
                            }
                            _ => return Err(LoweringError::native("unsupported target discount scope")),
                        };
                        let modifier = CastCostModifier {
                            rule: None, predicate: ObjectPredicate { zones: vec![Zone::Stack], ..Default::default() },
                            generic_reduction: 2, generic_increase: 0, affected_controller,
                            quantity: None, condition: None, applies_to_self: false,
                            target_condition: Some(target),
                        };
                        modifier.validate().map_err(LoweringError::native)?;
                        return Ok(Some(AbilityKind::CastCost { modifier }));
                    }
                    additional::TargetedFixedCostModifierSpec::V3 { .. } => {
                        "v3(subject,caster_relation,generic,target_schema)"
                    }
                    additional::TargetedFixedCostModifierSpec::V4 { .. } => {
                        "v4(subject,caster_relation,generic,spell_predicate,target_subject)"
                    }
                    additional::TargetedFixedCostModifierSpec::V5 { .. } => {
                        "v5(subject,caster_relation,counted_targets,generic,spell_predicate)"
                    }
                    additional::TargetedFixedCostModifierSpec::V6 { .. } => {
                        "v6(subject,life)"
                    }
                    additional::TargetedFixedCostModifierSpec::V7 { .. } => {
                        "v7(subject,mana_reduction,target_schema)"
                    }
                };
                return Err(LoweringError::native(format!(
                    "Targeted fixed cast-cost modifier ({} {variant}) has no CastCostModifier targeting/life/colored-reduction fields yet",
                    additional::TARGETED_FIXED_COST_HANDLER_ID
                )));
            }
        }
    }

    if ability.handlers.iter().any(|row| {
        row.get("handler_id").and_then(Value::as_str) == Some(CONDITIONAL_SPELL_COST_HANDLER_ID)
    }) {
        let Some(descriptor) = closed_carrier(
            ability,
            &[CONDITIONAL_SPELL_COST_HANDLER_ID],
            Some(FIXED_SPELL_COST_REDUCTION_EVENT),
            Some("battlefield"),
            &[
                FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID,
                FIXED_PUBLIC_STATE_CAPABILITY,
            ],
        )?
        else {
            return Ok(None);
        };
        if ctx.schema_version < 6 {
            return Err(LoweringError::native(
                "Conditional public-state spell cost modifier requires schema version 6+",
            ));
        }
        if descriptor.get("schema_version").and_then(Value::as_u64) != Some(4)
            || !has_exact_keys(
                descriptor,
                &[
                    "handler_id",
                    "schema_version",
                    "event",
                    "modifier",
                    "source_condition",
                ],
            )
        {
            return Err(LoweringError::native(
                "invalid conditional public-state spell cost modifier carrier",
            ));
        }
        let condition =
            lower_public_condition(&descriptor["source_condition"], ctx.schema_version)?;
        return lower_typed_fixed_modifier(
            ctx,
            ability,
            &descriptor["modifier"],
            3,
            Some(condition),
        )
        .map(Some);
    }

    if let Some(kind) = lower_self_creature_type_count(ctx, ability)? {
        return Ok(Some(kind));
    }

    if ability.handlers.iter().any(|row| {
        row.get("handler_id").and_then(Value::as_str) == Some(CHOSEN_TYPE_CAST_COST_HANDLER_ID)
    }) {
        let Some(descriptor) = closed_carrier(
            ability,
            &[CHOSEN_TYPE_CAST_COST_HANDLER_ID],
            Some(FIXED_SPELL_COST_REDUCTION_EVENT),
            Some("battlefield"),
            &["casting.cost.modifier.chosen_creature_type"],
        )? else { return Ok(None) };
        if ctx.schema_version < 6 || !has_exact_keys(
            descriptor, &["handler_id", "schema_version", "event", "modifier"],
        ) || descriptor["schema_version"].as_u64() != Some(1) {
            return Err(LoweringError::native("invalid chosen creature-type cost carrier"));
        }
        let raw = descriptor["modifier"].as_object().ok_or_else(|| {
            LoweringError::native("invalid chosen creature-type cost rule")
        })?;
        if !has_exact_keys(raw, &[
            "schema_version", "turn_relation", "ordinal", "affected_controller", "predicates_any",
            "cast_origin_zones", "excluded_cast_origin_zones", "mana_adjustment", "multiplier",
            "minimum_mana_value", "maximum_mana_value",
        ]) || raw["schema_version"].as_u64() != Some(2)
            || raw["ordinal"] != "any" || raw["turn_relation"] != "any"
            || raw["cast_origin_zones"] != serde_json::json!([])
            || raw["excluded_cast_origin_zones"] != serde_json::json!([])
            || !raw["multiplier"].is_null() || !raw["minimum_mana_value"].is_null() || !raw["maximum_mana_value"].is_null()
        {
            return Err(LoweringError::native("unsupported chosen creature-type price operands"));
        }
        let mana = &raw["mana_adjustment"];
        let (generic_reduction, colored_reduction) =
            if *mana == serde_json::json!({"W":-1,"U":-1,"B":-1,"R":-1,"G":-1}) {
                (0, [1; 5])
            } else if mana.as_object().is_some_and(|map| map.len() == 1) {
                let value = exact_i32(&mana["GENERIC"], "chosen creature-type generic adjustment")?;
                let reduction = value.checked_neg().and_then(|amount| u16::try_from(amount).ok()).filter(|amount| *amount > 0)
                    .ok_or_else(|| LoweringError::native("chosen creature-type price requires a positive reduction"))?;
                (reduction, [0; 5])
            } else {
                return Err(LoweringError::native("unsupported chosen creature-type mana adjustment"));
            };
        let mut fixed = raw.clone();
        // Reuse the fixed-query predicate/controller decoder with a temporary,
        // valid generic discount, then install the actual typed price.
        fixed.insert("mana_adjustment".into(), serde_json::json!({"GENERIC":-1}));
        let AbilityKind::CastCost { mut modifier } =
            lower_typed_fixed_modifier(ctx, ability, &Value::Object(fixed), 3, None)?
        else { unreachable!("fixed price decoder returns cast cost") };
        modifier.rule = Some(CastPriceRule::ChosenCreatureType { colored_reduction });
        modifier.generic_reduction = generic_reduction;
        modifier.validate().map_err(LoweringError::native)?;
        return Ok(Some(AbilityKind::CastCost { modifier }));
    }

    if ability.handlers.iter().any(|row| {
        row.get("handler_id").and_then(Value::as_str) == Some(SPELL_MANA_FLOOR_HANDLER_ID)
    }) {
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
        let minimum = validate_mana_floor_modifier(ability, descriptor)?;
        let printed = "As long as this artifact is untapped, each spell that would cost less than three mana to cast costs three mana to cast.";
        let valid = ctx.face.is_some_and(|face| {
            face.type_line.split('—').next().is_some_and(|types| types.split_whitespace().any(|word| word == "Artifact"))
                && ability.source_line().and_then(|line| line.checked_sub(1))
                    .and_then(|index| face.oracle_text.lines().nth(index as usize))
                    .is_some_and(|line| super::cast_permissions::without_parenthetical_reminder(line).trim() == printed)
        });
        if ctx.schema_version != 6 || !valid || !ctx.is_current_face(ability) {
            return Err(LoweringError::native("Untapped spell mana floor requires its exact printed source"));
        }
        return Ok(Some(AbilityKind::UntappedSpellManaFloor { minimum }));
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
            rule: None,
            predicate,
            affected_controller: AffectedSpellController::SourceController,
            generic_reduction,
            generic_increase: 0,
            quantity: None,
            applies_to_self: false,
            condition: None,
            target_condition: None,
        };
        modifier
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(Some(AbilityKind::CastCost { modifier }));
    }

    let Some(handler_version) = descriptor.get("schema_version").and_then(Value::as_u64) else {
        return Ok(None);
    };
    if !matches!(handler_version, 2 | 3) {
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
    lower_typed_fixed_modifier(ctx, ability, &descriptor["modifier"], handler_version, None)
        .map(Some)
}

fn lower_self_creature_type_count(
    ctx: &LoweringContext<'_>, ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(handler) = closed_carrier(
        ability, &["modification.cast-cost.self-creature-type-count.v1"],
        Some(FIXED_SPELL_COST_REDUCTION_EVENT), Some("all"),
        &["casting.cost.self_creature_type_reduction", "casting.cost.self_public_reduction"],
    )? else { return Ok(None); };
    let invalid = || LoweringError::native("invalid capped generic creature-type reduction");
    if ctx.schema_version < 6
        || !has_exact_keys(handler, &["event", "handler_id", "schema_version", "reduction"])
        || !is_version_one(&handler["schema_version"])
    {
        return Err(invalid());
    }
    let raw = handler["reduction"].as_object().ok_or_else(invalid)?;
    if !has_exact_keys(raw, &["schema_version", "generic_per_type", "max_generic_reduction"])
        || !is_version_one(&raw["schema_version"])
    {
        return Err(invalid());
    }
    let positive = |key: &str| raw[key].as_u64().and_then(|value| u16::try_from(value).ok())
        .filter(|value| *value != 0).ok_or_else(invalid);
    let modifier = CastCostModifier {
        rule: Some(CastPriceRule::ControlledCreatureTypes { maximum: positive("max_generic_reduction")? }),
        predicate: ObjectPredicate { zones: vec![Zone::Stack], ..ObjectPredicate::default() },
        generic_reduction: positive("generic_per_type")?, generic_increase: 0,
        affected_controller: AffectedSpellController::SourceController, quantity: None,
        applies_to_self: true, condition: None, target_condition: None,
    };
    modifier.validate().map_err(LoweringError::native)?;
    Ok(Some(AbilityKind::CastCost { modifier }))
}

fn lower_typed_fixed_modifier(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    modifier_val: &Value,
    handler_version: u64,
    condition: Option<PublicCondition>,
) -> LoweringResult<AbilityKind> {
    let modifier_map = modifier_val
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
    let fixed_v2 = ctx.schema_version >= 6 && handler_version == 3 && condition.is_none()
        && modifier_map.get("schema_version").and_then(Value::as_u64) == Some(2)
        && has_exact_keys(modifier_map, &[
            "schema_version", "turn_relation", "ordinal", "affected_controller", "predicates_any",
            "cast_origin_zones", "excluded_cast_origin_zones", "mana_adjustment", "multiplier",
            "minimum_mana_value", "maximum_mana_value",
        ])
        && modifier_map["multiplier"].is_null()
        && modifier_map["minimum_mana_value"].is_null() && modifier_map["maximum_mana_value"].is_null();
    let scoped = fixed_v2 && turn_relation == Some("any")
        && affected_controller == AffectedSpellController::SourceController;
    let first_own_x = ctx.schema_version >= 6 && handler_version == 3 && condition.is_none()
        && modifier_map["schema_version"].as_u64() == Some(6) && requires_x_cost
        && ordinal == Some("first") && turn_relation == Some("any")
        && affected_controller == AffectedSpellController::SourceController
        && ability.has_capability("casting.cost.modifier.first_x_spell")
        && has_exact_keys(modifier_map, &[
            "schema_version", "turn_relation", "ordinal", "affected_controller", "predicates_any",
            "cast_origin_zones", "excluded_cast_origin_zones", "mana_adjustment", "multiplier",
            "minimum_mana_value", "maximum_mana_value", "requires_x_cost",
        ])
        && modifier_map["minimum_mana_value"].is_null() && modifier_map["maximum_mana_value"].is_null();
    let mut rule = None;
    if first_own_x {
        rule = Some(CastPriceRule::FirstOwnXSpell);
    } else if scoped && ordinal == Some("second") {
        rule = Some(CastPriceRule::SecondSpell);
    } else if scoped && ordinal == Some("first") {
        rule = Some(CastPriceRule::FirstMatchingSpell);
    } else if ordinal != Some("any") {
        return Err(LoweringError::native(format!(
            "fixed spell reduction ordinal {ordinal:?} has no CastCostModifier ordinal field yet"
        )));
    }
    let turn_condition = match turn_relation {
        Some("any") => None,
        Some("source_controller_turn") if ctx.schema_version >= 6 => {
            Some(PublicCondition::ControllerTurn)
        }
        Some("not_source_controller_turn") if ctx.schema_version >= 6 => {
            Some(PublicCondition::OtherTurn)
        }
        Some("not_caster_turn") if fixed_v2 && affected_controller == AffectedSpellController::AllPlayers => {
            rule = Some(CastPriceRule::NotCastersTurn);
            None
        }
        _ => {
            return Err(LoweringError::native(format!(
                "fixed spell reduction turn_relation {turn_relation:?} has no CastCostModifier turn_relation field yet"
            )));
        }
    };
    let condition = match (condition, turn_condition) {
        (existing, None) => existing,
        (None, Some(turn_cond)) => {
            turn_cond
                .validate_stable()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Some(turn_cond)
        }
        (Some(existing), Some(turn_cond)) => {
            let combined = PublicCondition::All {
                conditions: vec![existing, turn_cond],
            };
            combined
                .validate_stable()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Some(combined)
        }
    };
    if !is_empty_value_or_array(modifier_map.get("cast_origin_zones"))
        || !is_empty_value_or_array(modifier_map.get("excluded_cast_origin_zones"))
    {
        if !scoped || rule.is_some() {
            return Err(LoweringError::native("unsupported combined spell origin constraints"));
        }
        let included = &modifier_map["cast_origin_zones"];
        let excluded = &modifier_map["excluded_cast_origin_zones"];
        rule = Some(if *included == serde_json::json!(["graveyard"]) && *excluded == serde_json::json!([]) {
            CastPriceRule::FromGraveyard
        } else if *included == serde_json::json!([]) && *excluded == serde_json::json!(["hand"]) {
            CastPriceRule::OutsideHand
        } else {
            return Err(LoweringError::native("unsupported spell origin constraints"));
        });
    }
    let quantity = match modifier_map.get("multiplier") {
        None | Some(Value::Null) => None,
        Some(raw_multiplier) => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "fixed spell reduction multiplier requires schema version 6+",
                ));
            }
            if affected_controller != AffectedSpellController::SourceController {
                return Err(LoweringError::native(
                    "fixed spell reduction multiplier requires affected_controller source_controller",
                ));
            }
            let commander_casts = raw_multiplier == &serde_json::json!({
                "color":null,"counter_name":null,"kind":"turn_value","maximum":null,"minimum":null,
                "queries":[],"require_all":false,"schema_version":2,"turn_fact":"controller_commander_cast_count"
            });
            if commander_casts && rule.is_none() && condition.is_none()
                && modifier_map["mana_adjustment"] == serde_json::json!({"GENERIC":-1})
            {
                // The versioned source envelope calls this a turn fact. Its
                // controller commander cast total is a game-long count.
                rule = Some(CastPriceRule::ControllerCommanderCasts);
                None
            } else {
                Some(lower_cast_cost_metric(ctx, ability, raw_multiplier, false)?)
            }
        }
    };
    if let Some(qualification) = modifier_map.get("spell_qualification").filter(|value| !value.is_null()) {
        let printed = ctx.face.is_some_and(|face| ability.source_line().and_then(|line| line.checked_sub(1))
            .and_then(|index| face.oracle_text.lines().nth(index as usize))
            == Some("Permanent spells you cast that have an Adventure cost {1} less to cast."));
        if qualification.as_str() != Some("adventure_permanent") || !printed
            || ctx.schema_version != 6 || !ctx.is_current_face(ability)
            || !ability.has_capability("casting.cost.modifier.adventure_permanent")
            || handler_version != 3 || modifier_map["schema_version"].as_u64() != Some(3)
            || !has_exact_keys(modifier_map, &["schema_version", "turn_relation", "ordinal",
                "affected_controller", "predicates_any", "cast_origin_zones", "excluded_cast_origin_zones",
                "mana_adjustment", "multiplier", "minimum_mana_value", "maximum_mana_value", "spell_qualification"])
            || rule.is_some() || quantity.is_some() || condition.is_some()
            || affected_controller != AffectedSpellController::SourceController
            || modifier_map["mana_adjustment"] != serde_json::json!({"GENERIC":-1})
        {
            return Err(LoweringError::native(
                "fixed spell reduction spell_qualification requires its exact Adventure permanent clause",
            ));
        }
        rule = Some(CastPriceRule::AdventurePermanent);
    }
    if requires_x_cost && !first_own_x {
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

    let colors = if scoped && rule.is_none() {
        let mana = &modifier_map["mana_adjustment"];
        let single_tax = ["W", "U", "B", "R", "G"].into_iter().enumerate().find_map(|(index, color)| {
            (mana.as_object().is_some_and(|map| map.len() == 1 && map.get(color).and_then(Value::as_i64) == Some(1))
                && (color == "B" || (predicates_any.len() == 1 && predicates_any[0]["colors_all"] == serde_json::json!([color]))))
                .then(|| std::array::from_fn(|slot| i8::from(slot == index)))
        });
        if single_tax.is_some() { single_tax }
        else if *mana == serde_json::json!({"B":-1,"R":-1}) { Some([0, 0, -1, -1, 0]) }
        else if *mana == serde_json::json!({"W":-1,"B":-1}) { Some([-1, 0, -1, 0, 0]) }
        else { None }
    } else { None };
    let adjustment = if let Some(adjustment) = colors {
        rule = Some(CastPriceRule::Colored { adjustment });
        0
    } else if handler_version == 2 {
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
    let (generic_reduction, generic_increase) = if colors.is_some() { (0, 0) } else if (-65535..0).contains(&adjustment) {
        ((-adjustment) as u16, 0u16)
    } else if (1..=65535).contains(&adjustment) {
        (0u16, adjustment as u16)
    } else {
        return Err(LoweringError::native(
            "only fixed nonzero bounded generic spell cost adjustments are admitted",
        ));
    };

    let mod_version = exact_u32(
        modifier_map.get("schema_version").unwrap_or(&Value::Null),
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
    } else if (matches!(mod_version, 1 | 2) && ctx.schema_version >= 5
        || first_own_x && mod_version == 6
        || mod_version == 3 && rule == Some(CastPriceRule::AdventurePermanent)) && raw_power.is_none() {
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
        rule,
        predicate,
        affected_controller,
        generic_reduction,
        generic_increase,
        quantity,
        applies_to_self: false,
        condition,
        target_condition: None,
    };
    modifier
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::CastCost { modifier })
}

// ---------------------------------------------------------------------------
// Cohesive unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord, FaceIR};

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
        let (mana, complex) =
            parse_printed_mana_cost(Some("{2}{W}{U}{X}{G/W}{U/P}{S}{2/R}")).unwrap();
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
    fn per_target_mana_lowers_only_one_same_face_any_number_carrier() {
        let carrier = AbilityIR {
            ability_id: "static:front:n1".into(), face_id: Some("front".into()),
            event: "cast.cost".into(), active_zone: "all".into(), trust_level: "trusted".into(),
            capability_dependencies: vec!["casting.additional_cost.per_target_fixed_mana".into()],
            handlers: vec![json!({
                "event":"cast.cost", "handler_id":"casting.additional.per-target-mana.v1",
                "requires_complete_card_program":true, "schema_version":1,
                "target_cost":{"free_targets":1, "schema_version":1,
                    "cost":{"instance_id":"front:target-count-cost", "schema_version":1,
                        "requirements":{"W":0,"U":0,"B":0,"R":0,"G":1,"C":0,"GENERIC":2}}}
            })],
            ..Default::default()
        };
        let spell = AbilityIR {
            ability_id:"spell:front".into(), face_id:Some("front".into()),
            event:"resolve".into(), active_zone:"stack".into(), trust_level:"trusted".into(),
            capability_dependencies:vec!["target.cardinality.any_number".into(),
                "target.revalidate_resolution".into()],
            target_schema:Some(json!({
                "categories":["permanent"],"types_any":["artifact","enchantment"],"zones":["battlefield"],
                "count_parameter":{"parameter":"any_number","selection":"up_to","schema_version":2}
            })),
            ..Default::default()
        };
        let record = base_record("costed", "Costed destruction.", Some("{G}"));
        let program = base_program("costed", "Costed destruction.", Some("{G}"), vec![carrier.clone(), spell.clone()]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let price = per_target_mana_cost(&ctx, &carrier).unwrap().unwrap();
        assert_eq!(price.mana.generic, 2);
        assert_eq!(price.mana.colored[ManaColor::Green.index()], 1);
        assert_eq!(lower_spell_cost(&ctx, &spell).unwrap().unwrap().per_target_mana, Some(price));
        let mut malformed = carrier.clone();
        malformed.handlers[0]["target_cost"]["free_targets"] = json!(2);
        assert!(per_target_mana_cost(&ctx, &malformed).is_err());
        malformed = carrier.clone();
        malformed.handlers[0]["target_cost"]["cost"]["instance_id"] = json!("other:target-count-cost");
        assert!(per_target_mana_cost(&ctx, &malformed).is_err());
        let duplicate = base_program("costed", "Costed destruction.", Some("{G}"),
            vec![carrier.clone(), carrier, spell.clone()]);
        assert!(lower_spell_cost(&LoweringContext::new(&record, &duplicate, 6), &spell).is_err());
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
        let prog = base_program(
            "oid",
            "Kicker {1}{R}",
            Some("{1}{R}"),
            vec![kicker_ab.clone()],
        );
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
    fn lowers_replicate_fixed_mana_and_rejects_invalid_shapes() {
        let make_rep = |mana: Value, aura: Option<bool>| AbilityIR {
            key: "oid:static:front:n1".to_string(),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "cast.cost".to_string(),
            active_zone: "all".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![REPLICATE_CAPABILITY.to_string()],
            handlers: vec![if let Some(a) = aura {
                json!({
                    "handler_id": additional::REPLICATE_HANDLER_ID,
                    "schema_version": 1,
                    "event": "cast.cost",
                    "requires_complete_card_program": true,
                    "replicate": {
                        "schema_version": 1,
                        "instance_id": "front:replicate:line:1",
                        "requirements": mana,
                        "aura_spell": a
                    }
                })
            } else {
                json!({
                    "handler_id": additional::REPLICATE_HANDLER_ID,
                    "schema_version": 1,
                    "event": "cast.cost",
                    "requires_complete_card_program": true,
                    "replicate": {
                        "schema_version": 1,
                        "instance_id": "front:replicate:line:1",
                        "requirements": mana
                    }
                })
            }],
            ..AbilityIR::default()
        };
        let resolve_ab = AbilityIR {
            key: "oid:spell:front".to_string(),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            trust_level: "trusted".to_string(),
            ..AbilityIR::default()
        };
        let rep_ab = make_rep(mana_json(0, 0, 1, 0, 0, 0, 0), None);
        let rec = base_record("oid", "Replicate {U}", Some("{1}{U}"));
        let prog = base_program(
            "oid",
            "Replicate {U}",
            Some("{1}{U}"),
            vec![resolve_ab.clone(), rep_ab.clone()],
        );

        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        assert_eq!(
            replicate_addon(&ctx_v6, &rep_ab).unwrap(),
            Some(RepeatableAddon {
                slot: CostSlotId(0),
                mana: ManaCost {
                    generic: 0,
                    colored: [0, 1, 0, 0, 0, 0],
                },
            })
        );
        let cost = lower_spell_cost(&ctx_v6, &resolve_ab)
            .unwrap()
            .expect("replicate should produce a CostSpec");
        assert_eq!(
            cost.addons,
            vec![RepeatableAddon {
                slot: CostSlotId(0),
                mana: ManaCost {
                    generic: 0,
                    colored: [0, 1, 0, 0, 0, 0],
                },
            }]
        );
        assert_eq!(
            cost.replicate,
            Some(ReplicateCostSpec {
                instance_id: "front:replicate:line:1".to_string(),
                slot: CostSlotId(0),
            })
        );

        // Schema v5 ignores/does not admit replicate.
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        assert_eq!(replicate_addon(&ctx_v5, &rep_ab).unwrap(), None);

        // aura_spell=true fails closed for now.
        let aura_ab = make_rep(mana_json(2, 0, 0, 0, 0, 0, 0), Some(true));
        assert!(replicate_addon(&ctx_v6, &aura_ab).is_err());

        // Zero mana cost fails closed.
        let zero_ab = make_rep(mana_json(0, 0, 0, 0, 0, 0, 0), None);
        assert!(replicate_addon(&ctx_v6, &zero_ab).is_err());

        // Duplicate replicate handlers fail closed.
        let dup_prog = base_program(
            "oid",
            "Replicate {U}",
            Some("{1}{U}"),
            vec![resolve_ab.clone(), rep_ab.clone(), rep_ab],
        );
        let dup_ctx = LoweringContext::new(&rec, &dup_prog, 6);
        assert!(lower_spell_cost(&dup_ctx, &resolve_ab).is_err());
    }

    #[test]
    fn lowers_paid_entry_copy_offspring_and_squad_and_rejects_invalid() {
        let make_pc = |keyword: &str, mana: Value, exile_gy: Option<u16>| {
            let paid_copy = if let Some(count) = exile_gy {
                json!({
                    "schema_version": 2,
                    "instance_id": "front:n1",
                    "keyword": keyword,
                    "requirements": mana,
                    "exile_graveyard_per_payment": count
                })
            } else {
                json!({
                    "schema_version": 1,
                    "instance_id": "front:n1",
                    "keyword": keyword,
                    "requirements": mana
                })
            };
            AbilityIR {
                key: "oid:static:front:n1".to_string(),
                ability_id: "static:front:n1".to_string(),
                face_id: Some("front".to_string()),
                event: "cast.cost".to_string(),
                active_zone: "all".to_string(),
                trust_level: "trusted".to_string(),
                capability_dependencies: vec![PAID_ENTRY_COPY_CAPABILITY.to_string()],
                handlers: vec![json!({
                    "handler_id": crate::lowering::entry::paid_copy::PAID_ENTRY_COPY_HANDLER_ID,
                    "schema_version": 1,
                    "event": "cast.cost",
                    "requires_complete_card_program": true,
                    "paid_copy": paid_copy
                })],
                ..AbilityIR::default()
            }
        };
        let off_ab = make_pc("offspring", mana_json(1, 0, 0, 0, 1, 0, 0), None);
        let sqd_ab = make_pc("squad", mana_json(2, 0, 0, 0, 0, 0, 0), None);
        let rec = base_record("oid", "Offspring {1}{R}", Some("{1}{R}"));
        let prog = base_program("oid", "Offspring {1}{R}", Some("{1}{R}"), vec![off_ab.clone()]);
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let parsed_off = paid_entry_copy_binding(&ctx_v6, &off_ab)
            .unwrap()
            .expect("valid offspring");
        assert_eq!(parsed_off.spec.keyword, PaidEntryCopyKeyword::Offspring);
        assert_eq!(parsed_off.spec.instance_id, "front:n1");
        assert_eq!(parsed_off.spec.slot, CostSlotId(0));
        assert_eq!(
            parsed_off.addon,
            RepeatableAddon {
                slot: CostSlotId(0),
                mana: ManaCost {
                    generic: 1,
                    colored: [0, 0, 0, 1, 0, 0],
                },
            }
        );

        let parsed_sqd = paid_entry_copy_binding(&ctx_v6, &sqd_ab)
            .unwrap()
            .expect("valid squad");
        assert_eq!(parsed_sqd.spec.keyword, PaidEntryCopyKeyword::Squad);
        assert_eq!(parsed_sqd.addon.mana.generic, 2);

        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        assert!(paid_entry_copy_binding(&ctx_v5, &off_ab).unwrap().is_none());

        let v2_ab = make_pc("squad", mana_json(0, 0, 0, 0, 0, 0, 0), Some(4));
        assert!(paid_entry_copy_binding(&ctx_v6, &v2_ab).is_err());

        let zero_ab = make_pc("offspring", mana_json(0, 0, 0, 0, 0, 0, 0), None);
        assert!(paid_entry_copy_binding(&ctx_v6, &zero_ab).is_err());
    }

    #[test]
    fn damage_sacrifice_preserves_qualifier_and_rejects_multiple_cards() {
        let mut descriptor = json!({
            "schema_version":9, "count":1, "kind":"zone_change",
            "operation":"sacrifice_one", "choice_field":"sacrifice_cards",
            "predicate":{
                "zones":["battlefield"], "controller":"$actor", "owner":null,
                "known_to_actor":true, "token":null, "types_all":["creature"], "types_any":[],
                "colors_all":[], "colors_any":[], "excluded_types":[], "exclude_ref":null,
                "tapped":null, "subtypes_all":[], "supertypes_all":[], "keywords_all":[],
                "include_phased_out":false
            }
        });
        let read = |v: &Value| lower_sacrifice_cost(v.as_object().unwrap(), 6, true);
        let ObjectCost::Selected { term } = read(&descriptor).unwrap() else { panic!() };
        assert_eq!(term.predicate.unwrap().damage_history, Some(DamageHistoryFilter::DealtDamage));
        descriptor["count"] = json!(2);
        assert!(read(&descriptor).is_err());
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
        assert_eq!(
            life_spec.objects,
            vec![ObjectCost::LifePayment { amount: 2 }]
        );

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
        let tap_spec = lower_spell_cost(&exile_ctx, &fixed_tap_spell)
            .unwrap()
            .unwrap();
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
    fn announced_x_life_lowers_on_v6_and_rejects_v5_and_bad_parameter() {
        let line = "As an additional cost to cast this spell, pay X life.";
        let spell = AbilityIR {
            key: "toxic:spell:front".to_string(),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![ANNOUNCED_X_LIFE_CAPABILITY.to_string()],
            cost_schema: Some(json!({
                "additional_costs": [{
                    "kind": "announced_x_life",
                    "parameter": "x",
                    "schema_version": 1
                }]
            })),
            ..AbilityIR::default()
        };
        let rec = base_record("toxic", line, Some("{2}{B}"));
        let prog = base_program("toxic", line, Some("{2}{B}"), vec![spell.clone()]);

        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let spec = lower_spell_cost(&ctx_v6, &spell).unwrap().unwrap();
        assert_eq!(spec.objects, vec![ObjectCost::AnnouncedXLife]);
        assert_eq!(spec.x_units, 0);
        assert!(spec.has_announced_x_life());

        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        assert!(lower_spell_cost(&ctx_v5, &spell).is_err());

        let bad_param_spell = AbilityIR {
            cost_schema: Some(json!({
                "additional_costs": [{
                    "kind": "announced_x_life",
                    "parameter": "y",
                    "schema_version": 1
                }]
            })),
            ..spell
        };
        assert!(lower_spell_cost(&ctx_v6, &bad_param_spell).is_err());
    }

    #[test]
    fn lowers_zone_change_sacrifice_one_v1_and_rejects_adjacent_versions() {
        let rec = base_record(
            "oid",
            "Sacrifice two creatures. Draw three cards.",
            Some("{1}{B}"),
        );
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
    fn lowers_extended_mana_costs_and_requires_a_closed_mixed_x_amount() {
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
                .contains("closed native amount")
        );
        let mut priced = hybrid_spell;
        priced.destination = Some("graveyard".into());
        priced.capability_dependencies.push(DECLARED_AMOUNT_CAPABILITY.into());
        priced.effects = vec![json!({"op":"damage_fixed_set","source":"$source",
            "amount":{"kind":"cast_x_effect_amount","coefficient":1,"schema_version":1},
            "groups":[{"kind":"players","relation":"opponents"}]
        })];
        let cost = lower_spell_cost(&mixed_ctx, &priced).unwrap().unwrap();
        assert_eq!(cost.x_units, 1);
        assert!(matches!(cost.extended_mana, Some(ExtendedManaCost { x_count: 0, symbols })
            if symbols.len() == 1));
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
        let Some(AbilityKind::CastCost { modifier }) = lower_cost_modifier(&ctx, &v3_ab).unwrap()
        else {
            panic!("expected CastCost modifier");
        };
        assert_eq!(modifier.generic_reduction, 2);
        assert_eq!(
            modifier.predicate.mana_value,
            Some(ManaValueFilter::AtLeast(4))
        );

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
            capability_dependencies: vec![
                FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string(),
                FIXED_PUBLIC_STATE_CAPABILITY.to_string(),
            ],
            handlers: vec![json!({
                "handler_id": CONDITIONAL_SPELL_COST_HANDLER_ID,
                "schema_version": 4,
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "modifier": {},
                "source_condition": {}
            })],
            ..v3_ab.clone()
        };
        assert!(lower_cost_modifier(&ctx, &cond_ab).is_err());

        let chosen_ab = AbilityIR {
            capability_dependencies: vec!["casting.cost.modifier.chosen_creature_type".into()],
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
                .contains("invalid chosen creature-type cost carrier")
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

        let Some(AbilityKind::CastCost { modifier }) = lower_cost_modifier(&ctx, &base_ab).unwrap()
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
        let Some(AbilityKind::CastCost { modifier }) = lower_cost_modifier(&ctx_v6, &ab).unwrap()
        else {
            panic!("expected CastCost modifier");
        };
        let qty = modifier.quantity.expect("expected count quantity");
        assert_eq!(qty.predicate.token, Some(true));
        assert_eq!(qty.predicate.types_all, vec![CardType::Creature]);

        // `token` predicate qualifier is admitted on v5+ and rejected on v4.
        let ctx_v4 = LoweringContext::new(&rec, &prog, 4);
        assert!(lower_cost_modifier(&ctx_v4, &ab).is_err());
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
        let spec = lower_spell_cost(
            &LoweringContext::new(&multi_rec, &multi_prog, 6),
            &multi_x_spell,
        )
        .unwrap()
        .expect("expected CostSpec");
        assert_eq!(spec.x_units, 2);
        assert!(spec.extended_mana.is_none());

        // Reject multi-X on schema v5
        assert!(
            lower_spell_cost(
                &LoweringContext::new(&multi_rec, &multi_prog, 5),
                &multi_x_spell
            )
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
        let perm_spec = lower_spell_cost(
            &LoweringContext::new(&perm_rec, &perm_prog, 6),
            &perm_x_spell,
        )
        .unwrap()
        .expect("expected CostSpec");
        assert_eq!(perm_spec.x_units, 1);

        // Reject permanent X without declared_effect_amount on schema v5
        assert!(
            lower_spell_cost(
                &LoweringContext::new(&perm_rec, &perm_prog, 5),
                &perm_x_spell
            )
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
        let prog = base_program(
            "oid",
            &rec.oracle_text,
            Some("{U}{U}"),
            vec![bounce_spell.clone()],
        );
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
        assert!(
            lower_cost_modifier(&ctx_v6, &attacking_ab)
                .unwrap()
                .is_some()
        );

        // Walking Skyscraper: modified: true is now supported in predicates.rs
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
        let Some(AbilityKind::CastCost { modifier: modified_mod }) =
            lower_cost_modifier(&ctx_v6, &modified_ab).unwrap()
        else {
            panic!("expected CastCost modifier for modified: true");
        };
        assert_eq!(
            modified_mod
                .quantity
                .and_then(|q| q.predicate.state_predicate)
                .and_then(|sp| sp.modified),
            Some(true)
        );
    }

    #[test]
    fn lowers_fixed_query_predicates_any_union_on_v6_and_rejects_v5() {
        let rec = base_record(
            "oid",
            "Historic spells you cast cost {1} less.",
            Some("{4}"),
        );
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
        assert_eq!(
            modifier.predicate.any_of[0].types_all,
            vec![CardType::Artifact]
        );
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
        let Some(AbilityKind::CastCost { modifier }) = lower_cost_modifier(&ctx, &base_ab).unwrap()
        else {
            panic!("expected CastCost modifier");
        };
        assert_eq!(
            modifier.affected_controller,
            AffectedSpellController::AllPlayers
        );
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
        let Some(AbilityKind::CastCost { modifier }) = lower_cost_modifier(&ctx, &opp_ab).unwrap()
        else {
            panic!("expected CastCost modifier");
        };
        assert_eq!(
            modifier.affected_controller,
            AffectedSpellController::Opponents
        );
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
        assert_eq!(
            modifier.affected_controller,
            AffectedSpellController::AllPlayers
        );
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

    #[test]
    fn lowers_self_public_domain_and_devotion_and_rejects_invalid() {
        let rec = base_record("oid", "This spell costs {1} less to cast.", Some("{6}"));
        let prog = base_program(
            "oid",
            "This spell costs {1} less to cast.",
            Some("{6}"),
            vec![],
        );
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);

        let domain_ab = AbilityIR {
            key: "oid:static:front:domain".to_string(),
            ability_id: "static:front:domain".to_string(),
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
                            "kind": "domain",
                            "maximum": null,
                            "minimum": null,
                            "queries": [],
                            "require_all": false,
                            "schema_version": 1,
                            "turn_fact": null
                        }
                    }]
                }
            })],
            ..AbilityIR::default()
        };
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &domain_ab).unwrap()
        else {
            panic!("expected CastCost modifier");
        };
        assert!(modifier.applies_to_self);
        assert_eq!(modifier.generic_reduction, 1);
        let qty = modifier.quantity.expect("domain quantity");
        assert_eq!(
            qty.domain,
            QueryDomain::BasicLandTypes {
                scope: ZoneScope::Controller
            }
        );
        assert_eq!(qty.predicate.types_all, vec![CardType::Land]);
        assert_eq!(qty.reduction, QueryReduction::Count);
        assert!(lower_cost_modifier(&ctx_v5, &domain_ab).is_err());

        let devotion_ab = AbilityIR {
            capability_dependencies: vec![
                SELF_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string(),
                DEVOTION_CAPABILITY.to_string(),
            ],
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
                            "color": "B",
                            "kind": "devotion",
                            "maximum": null,
                            "minimum": null,
                            "queries": [],
                            "require_all": false,
                            "schema_version": 1,
                            "turn_fact": null
                        }
                    }]
                }
            })],
            ..domain_ab.clone()
        };
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &devotion_ab).unwrap()
        else {
            panic!("expected devotion CastCost modifier");
        };
        assert_eq!(
            modifier.quantity.expect("devotion quantity").domain,
            QueryDomain::ControllerDevotion(ManaColor::Black)
        );
        assert!(lower_cost_modifier(&ctx_v5, &devotion_ab).is_err());

        let devotion_no_cap = AbilityIR {
            capability_dependencies: vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string()],
            ..devotion_ab.clone()
        };
        assert!(lower_cost_modifier(&ctx_v6, &devotion_no_cap).is_err());

        let devotion_colorless = AbilityIR {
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
                            "color": "C",
                            "kind": "devotion",
                            "maximum": null,
                            "minimum": null,
                            "queries": [],
                            "require_all": false,
                            "schema_version": 1,
                            "turn_fact": null
                        }
                    }]
                }
            })],
            ..devotion_ab
        };
        assert!(lower_cost_modifier(&ctx_v6, &devotion_colorless).is_err());

        let self_counter_ab = AbilityIR {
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
                            "counter_name": "+1/+1",
                            "kind": "source_counter_count",
                            "maximum": null,
                            "minimum": null,
                            "queries": [],
                            "require_all": false,
                            "schema_version": 2,
                            "turn_fact": null
                        }
                    }]
                }
            })],
            ..domain_ab
        };
        assert!(lower_cost_modifier(&ctx_v6, &self_counter_ab).is_err());
    }

    #[test]
    fn lowers_self_public_threshold_and_state_condition_cost_reductions_on_v6() {
        let rec = base_record("oid", "This spell costs less to cast.", Some("{5}{U}"));
        let prog = base_program(
            "oid",
            "This spell costs less to cast.",
            Some("{5}{U}"),
            vec![],
        );
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);

        let mk_self_ab = |caps: Vec<&str>, generic: u16, metric: Value| AbilityIR {
            key: "oid:static:front:cond".to_string(),
            ability_id: "static:front:cond".to_string(),
            face_id: Some("front".to_string()),
            event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
            active_zone: "all".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            handlers: vec![json!({
                "handler_id": SELF_SPELL_COST_REDUCTION_HANDLER_ID,
                "schema_version": 1,
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "reduction": {
                    "schema_version": 1,
                    "terms": [{
                        "schema_version": 1,
                        "reduction": { "GENERIC": generic },
                        "metric": metric
                    }]
                }
            })],
            ..AbilityIR::default()
        };

        // Arwen's Gift: fixed_public_threshold v1 (battlefield, controller_zone, minimum 2).
        let arwen_ab = mk_self_ab(
            vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID],
            1,
            json!({
                "color": null,
                "kind": "fixed_public_threshold",
                "maximum": null,
                "minimum": 2,
                "queries": [{
                    "schema_version": 1,
                    "scope": "controller_zone",
                    "query": {
                        "colors_all": [], "colors_any": [], "controller": null,
                        "exclude_ref": null, "excluded_types": [],
                        "include_phased_out": false, "keywords_all": [],
                        "known_to_actor": null, "owner": null,
                        "subtypes_all": [], "supertypes_all": ["legendary"],
                        "tapped": null, "token": null,
                        "types_all": ["creature"], "types_any": [],
                        "zones": ["battlefield"]
                    }
                }],
                "require_all": false,
                "schema_version": 1,
                "turn_fact": null
            }),
        );
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &arwen_ab).unwrap()
        else {
            panic!("expected CastCost modifier for Arwen's Gift");
        };
        assert!(modifier.applies_to_self);
        assert!(modifier.quantity.is_none());
        assert_eq!(modifier.generic_reduction, 1);
        assert!(matches!(
            modifier.condition,
            Some(PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                minimum: 2,
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    reduction: QueryReduction::Count,
                    ..
                },
            })
        ));
        assert!(lower_cost_modifier(&ctx_v5, &arwen_ab).is_err());

        // Avatar of Woe: fixed_public_threshold v2 (graveyard, all_zones, minimum 10).
        let avatar_woe_ab = mk_self_ab(
            vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID],
            6,
            json!({
                "color": null,
                "counter_name": null,
                "kind": "fixed_public_threshold",
                "maximum": null,
                "minimum": 10,
                "queries": [{
                    "schema_version": 1,
                    "scope": "all_zones",
                    "query": {
                        "colors_all": [], "colors_any": [], "controller": null,
                        "exclude_ref": null, "excluded_types": [],
                        "include_phased_out": false, "keywords_all": [],
                        "known_to_actor": null, "owner": null,
                        "subtypes_all": [], "supertypes_all": [],
                        "tapped": null, "token": false,
                        "types_all": ["creature"], "types_any": [],
                        "zones": ["graveyard"]
                    }
                }],
                "require_all": false,
                "schema_version": 2,
                "turn_fact": null
            }),
        );
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &avatar_woe_ab).unwrap()
        else {
            panic!("expected CastCost modifier for Avatar of Woe");
        };
        assert!(modifier.applies_to_self);
        assert!(modifier.quantity.is_none());
        assert_eq!(modifier.generic_reduction, 6);
        assert!(matches!(
            modifier.condition,
            Some(PublicCondition::QuantityAtLeast {
                minimum: 10,
                quantity: QueryQuantity {
                    domain: QueryDomain::Graveyard {
                        scope: ZoneScope::AllPlayers
                    },
                    reduction: QueryReduction::Count,
                    ..
                },
                ..
            })
        ));
        assert!(lower_cost_modifier(&ctx_v5, &avatar_woe_ab).is_err());

        // Of One Mind: fixed_public_threshold require_all conjunction.
        let of_one_mind_ab = mk_self_ab(
            vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID],
            2,
            json!({
                "color": null,
                "kind": "fixed_public_threshold",
                "maximum": null,
                "minimum": 1,
                "queries": [
                    {
                        "schema_version": 1,
                        "scope": "controller_zone",
                        "query": {
                            "subtypes_all": ["human"],
                            "types_all": ["creature"],
                            "zones": ["battlefield"]
                        }
                    },
                    {
                        "schema_version": 1,
                        "scope": "controller_zone",
                        "query": {
                            "excluded_subtypes": ["human"],
                            "types_all": ["creature"],
                            "zones": ["battlefield"]
                        }
                    }
                ],
                "require_all": true,
                "schema_version": 1,
                "turn_fact": null
            }),
        );
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &of_one_mind_ab).unwrap()
        else {
            panic!("expected CastCost modifier for Of One Mind");
        };
        assert!(matches!(
            modifier.condition,
            Some(PublicCondition::All { ref conditions }) if conditions.len() == 2
        ));

        // Oakhame's presence test and Avatar's seven-land threshold bind a single opponent.
        let oakhame_ab = mk_self_ab(
            vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID],
            2,
            json!({
                "color": null,
                "kind": "fixed_public_threshold",
                "maximum": null,
                "minimum": 1,
                "queries": [{
                    "schema_version": 1,
                    "scope": "any_opponent",
                    "query": { "colors_all": ["G"], "zones": ["battlefield"] }
                }],
                "require_all": false,
                "schema_version": 1,
                "turn_fact": null
            }),
        );
        assert!(lower_cost_modifier(&ctx_v6, &oakhame_ab).is_ok());

        let avatar_fury_ab = mk_self_ab(
            vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID],
            6,
            json!({
                "color": null,
                "kind": "fixed_public_threshold",
                "maximum": null,
                "minimum": 7,
                "queries": [{
                    "schema_version": 1,
                    "scope": "any_opponent",
                    "query": { "types_all": ["land"], "zones": ["battlefield"] }
                }],
                "require_all": false,
                "schema_version": 1,
                "turn_fact": null
            }),
        );
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &avatar_fury_ab).unwrap()
        else {
            panic!("expected Avatar's explicit opposing land threshold");
        };
        assert_eq!(modifier.rule, Some(CastPriceRule::OpponentLandThreshold { minimum: 7 }));
        assert_eq!(modifier.generic_reduction, 6);
        assert!(modifier.applies_to_self);
        assert!(modifier.quantity.is_none() && modifier.condition.is_none());

        let mut wrong_query = avatar_fury_ab.clone();
        wrong_query.handlers[0]["reduction"]["terms"][0]["metric"]["queries"][0]["query"]
            ["types_all"] = json!(["artifact"]);
        assert!(lower_cost_modifier(&ctx_v6, &wrong_query).is_err());
        assert!(lower_cost_modifier(&ctx_v5, &avatar_fury_ab).is_err());

        // Dusk Feaster: fixed_public_state_condition (delirium, schema_version 5).
        let dusk_feaster_ab = mk_self_ab(
            vec![
                SELF_SPELL_COST_REDUCTION_CAPABILITY_ID,
                SELF_PUBLIC_STATE_CONDITION_CAPABILITY,
            ],
            2,
            json!({
                "color": null,
                "counter_name": null,
                "kind": "fixed_public_state_condition",
                "maximum": null,
                "minimum": null,
                "public_state": {
                    "amount": 4,
                    "counter_name": null,
                    "fact": "controller_graveyard_distinct_card_types",
                    "fact_parameter": null,
                    "kind": "public_fact_at_least",
                    "predicate": null,
                    "quantity": null,
                    "schema_version": 4
                },
                "queries": [],
                "require_all": false,
                "schema_version": 5,
                "turn_fact": null
            }),
        );
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &dusk_feaster_ab).unwrap()
        else {
            panic!("expected CastCost modifier for Dusk Feaster");
        };
        assert!(modifier.applies_to_self);
        assert!(modifier.quantity.is_none());
        assert_eq!(modifier.generic_reduction, 2);
        assert!(matches!(
            modifier.condition,
            Some(PublicCondition::QuantityAtLeast {
                minimum: 4,
                quantity: QueryQuantity {
                    domain: QueryDomain::Graveyard {
                        scope: ZoneScope::Controller
                    },
                    reduction: QueryReduction::DistinctTypes,
                    ..
                },
                ..
            })
        ));
        assert!(lower_cost_modifier(&ctx_v5, &dusk_feaster_ab).is_err());

        let dusk_no_cap = mk_self_ab(
            vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID],
            2,
            json!({
                "color": null,
                "counter_name": null,
                "kind": "fixed_public_state_condition",
                "maximum": null,
                "minimum": null,
                "public_state": {
                    "amount": 4,
                    "counter_name": null,
                    "fact": "controller_graveyard_distinct_card_types",
                    "fact_parameter": null,
                    "kind": "public_fact_at_least",
                    "predicate": null,
                    "quantity": null,
                    "schema_version": 4
                },
                "queries": [],
                "require_all": false,
                "schema_version": 5,
                "turn_fact": null
            }),
        );
        assert!(lower_cost_modifier(&ctx_v6, &dusk_no_cap).is_err());

        // Avatar of Hope: fixed_public_state_condition (controller_life_at_most).
        let avatar_hope_ab = mk_self_ab(
            vec![
                SELF_SPELL_COST_REDUCTION_CAPABILITY_ID,
                SELF_PUBLIC_STATE_CONDITION_CAPABILITY,
            ],
            6,
            json!({
                "color": null,
                "counter_name": null,
                "kind": "fixed_public_state_condition",
                "maximum": null,
                "minimum": null,
                "public_state": {
                    "amount": 3,
                    "counter_name": null,
                    "kind": "controller_life_at_most",
                    "schema_version": 1
                },
                "queries": [],
                "require_all": false,
                "schema_version": 5,
                "turn_fact": null
            }),
        );
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &avatar_hope_ab).unwrap()
        else {
            panic!("expected CastCost modifier for Avatar of Hope");
        };
        assert_eq!(
            modifier.condition,
            Some(PublicCondition::ControllerLifeAtMost { maximum: 3 })
        );
        assert!(lower_cost_modifier(&ctx_v5, &avatar_hope_ab).is_err());

        // Gust of Wind has one admitted completed-characteristics threshold.
        let gust_ab = mk_self_ab(
            vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID],
            2,
            json!({
                "color": null,
                "kind": "fixed_public_threshold",
                "maximum": null,
                "minimum": 1,
                "queries": [{
                    "schema_version": 1,
                    "scope": "controller_zone",
                    "query": {
                        "keywords_all": ["flying"],
                        "types_all": ["creature"],
                        "zones": ["battlefield"]
                    }
                }],
                "require_all": false,
                "schema_version": 1,
                "turn_fact": null
            }),
        );
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &gust_ab).unwrap()
        else {
            panic!("expected CastCost modifier for Gust of Wind");
        };
        assert!(modifier.applies_to_self);
        assert_eq!(modifier.generic_reduction, 2);
        assert!(modifier.quantity.is_none());
        assert_eq!(
            modifier.condition,
            Some(PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                minimum: 1,
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    reduction: QueryReduction::Count,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        controller: ControllerRelation::ContextController,
                        keywords_all: vec![Keyword::Flying],
                        ..ObjectPredicate::default()
                    },
                },
            })
        );
        assert!(lower_cost_modifier(&ctx_v5, &gust_ab).is_err());
        let mut wrong_minimum = gust_ab.clone();
        wrong_minimum.handlers[0]["reduction"]["terms"][0]["metric"]["minimum"] = json!(2);
        assert!(lower_cost_modifier(&ctx_v6, &wrong_minimum).is_err());
        let mut wrong_keyword = gust_ab;
        wrong_keyword.handlers[0]["reduction"]["terms"][0]["metric"]["queries"][0]["query"]
            ["keywords_all"] = json!(["reach"]);
        assert!(lower_cost_modifier(&ctx_v6, &wrong_keyword).is_err());

        // Sunderflock: public_characteristic_aggregate v6 (maximum mana_value on battlefield).
        let sunderflock_ab = mk_self_ab(
            vec![
                SELF_SPELL_COST_REDUCTION_CAPABILITY_ID,
                PUBLIC_AGGREGATE_CAPABILITY,
            ],
            1,
            json!({
                "aggregate": {
                    "characteristic": "mana_value",
                    "controller_relation": "source_controller",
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
                        "subtypes_all": ["elemental"],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": [],
                        "types_any": [],
                        "zones": ["battlefield"]
                    },
                    "reduction": "maximum",
                    "schema_version": 6
                },
                "color": null,
                "counter_name": null,
                "kind": "public_characteristic_aggregate",
                "maximum": null,
                "minimum": null,
                "queries": [],
                "require_all": false,
                "schema_version": 3,
                "turn_fact": null
            }),
        );
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &sunderflock_ab).unwrap()
        else {
            panic!("expected CastCost modifier for Sunderflock");
        };
        let qty = modifier.quantity.expect("expected MaximumManaValue qty");
        assert_eq!(qty.domain, QueryDomain::Battlefield);
        assert_eq!(qty.reduction, QueryReduction::MaximumManaValue);
        assert_eq!(qty.predicate.subtypes_any, vec!["elemental".to_string()]);
        assert!(lower_cost_modifier(&ctx_v5, &sunderflock_ab).is_err());
    }

    #[test]
    fn lowers_conditional_public_state_cost_modifiers_on_v6() {
        use _np_rules_native::game::artifacts::quantity::ConditionSubject;

        let rec = base_record(
            "oid",
            "Spells cost less while condition holds.",
            Some("{2}"),
        );
        let prog = base_program(
            "oid",
            "Spells cost less while condition holds.",
            Some("{2}"),
            vec![],
        );
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);

        let base_cond_ab = AbilityIR {
            key: "oid:static:front:cond".to_string(),
            ability_id: "static:front:cond".to_string(),
            face_id: Some("front".to_string()),
            event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![
                FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string(),
                FIXED_PUBLIC_STATE_CAPABILITY.to_string(),
            ],
            ..AbilityIR::default()
        };

        // Gran-Gran shape: 3+ Lesson cards in controller's graveyard.
        let gran_gran = AbilityIR {
            handlers: vec![json!({
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "handler_id": CONDITIONAL_SPELL_COST_HANDLER_ID,
                "schema_version": 4,
                "modifier": {
                    "affected_controller": "source_controller",
                    "cast_origin_zones": [],
                    "excluded_cast_origin_zones": [],
                    "mana_adjustment": { "GENERIC": -1 },
                    "maximum_mana_value": null,
                    "minimum_mana_value": null,
                    "multiplier": null,
                    "ordinal": "any",
                    "predicates_any": [{
                        "colors_all": [],
                        "colors_any": [],
                        "controller": null,
                        "exclude_ref": null,
                        "excluded_types": ["creature"],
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
                        "zones": []
                    }],
                    "schema_version": 2,
                    "turn_relation": "any"
                },
                "source_condition": {
                    "amount": 3,
                    "counter_name": null,
                    "kind": "query_count_at_least",
                    "predicate": null,
                    "quantity": {
                        "counter_name": null,
                        "exclude_attached_object": false,
                        "exclude_source": false,
                        "mana_colors": [],
                        "multiplier": 1,
                        "offset": 0,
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
                            "subtypes_all": ["lesson"],
                            "supertypes_all": [],
                            "tapped": null,
                            "token": false,
                            "types_all": [],
                            "types_any": [],
                            "zones": ["graveyard"]
                        },
                        "reduction": "object_count",
                        "schema_version": 2,
                        "scope": "controller_zone"
                    },
                    "schema_version": 2
                }
            })],
            ..base_cond_ab.clone()
        };
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &gran_gran).unwrap()
        else {
            panic!("expected Gran-Gran CastCost modifier");
        };
        assert_eq!(modifier.generic_reduction, 1);
        assert!(!modifier.applies_to_self);
        match modifier.condition.expect("condition") {
            PublicCondition::QuantityAtLeast {
                subject,
                quantity,
                minimum,
            } => {
                assert_eq!(subject, ConditionSubject::Source);
                assert_eq!(minimum, 3);
                assert_eq!(
                    quantity.domain,
                    QueryDomain::Graveyard {
                        scope: ZoneScope::Controller
                    }
                );
                assert_eq!(quantity.predicate.subtypes_all, vec!["lesson"]);
            }
            other => panic!("unexpected condition: {other:?}"),
        }
        assert!(lower_cost_modifier(&ctx_v5, &gran_gran).is_err());

        // Centaur Omenreader shape: source is tapped on the battlefield.
        let omenreader = AbilityIR {
            handlers: vec![json!({
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "handler_id": CONDITIONAL_SPELL_COST_HANDLER_ID,
                "schema_version": 4,
                "modifier": {
                    "affected_controller": "source_controller",
                    "cast_origin_zones": [],
                    "excluded_cast_origin_zones": [],
                    "mana_adjustment": { "GENERIC": -2 },
                    "maximum_mana_value": null,
                    "minimum_mana_value": null,
                    "multiplier": null,
                    "ordinal": "any",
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
                    "schema_version": 2,
                    "turn_relation": "any"
                },
                "source_condition": {
                    "amount": null,
                    "counter_name": null,
                    "kind": "source_matches_query",
                    "predicate": {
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
                        "state_predicate": {
                            "counter_name": null,
                            "entered_this_turn": false,
                            "minimum_counter_count": null,
                            "tapped": true
                        },
                        "subtypes_all": [],
                        "subtypes_any": [],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": [],
                        "types_any": [],
                        "zones": ["battlefield"]
                    },
                    "quantity": null,
                    "schema_version": 2
                }
            })],
            ..base_cond_ab
        };
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &omenreader).unwrap()
        else {
            panic!("expected Centaur Omenreader CastCost modifier");
        };
        assert_eq!(modifier.generic_reduction, 2);
        match modifier.condition.expect("tapped condition") {
            PublicCondition::ObjectMatches { subject, predicate } => {
                assert_eq!(subject, ConditionSubject::Source);
                assert_eq!(predicate.tapped, Some(true));
                assert_eq!(predicate.zones, vec![Zone::Battlefield]);
            }
            other => panic!("unexpected condition: {other:?}"),
        }
    }

    #[test]
    fn lowers_non_self_cast_cost_multipliers_and_rejects_unrepresented() {
        use _np_rules_native::game::artifacts::instruction::CounterKind;

        let rec = base_record("oid", "Spells cost less per unit.", Some("{2}"));
        let prog = base_program("oid", "Spells cost less per unit.", Some("{2}"), vec![]);
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);

        let base_ab = AbilityIR {
            key: "oid:static:front:mult".to_string(),
            ability_id: "static:front:mult".to_string(),
            face_id: Some("front".to_string()),
            event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string()],
            ..AbilityIR::default()
        };

        // Hamza, Guardian of Arashin: object_count with +1/+1 counter state predicate.
        let hamza = AbilityIR {
            handlers: vec![json!({
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                "schema_version": 3,
                "modifier": {
                    "affected_controller": "source_controller",
                    "cast_origin_zones": [],
                    "excluded_cast_origin_zones": [],
                    "mana_adjustment": { "GENERIC": -1 },
                    "maximum_mana_value": null,
                    "minimum_mana_value": null,
                    "multiplier": {
                        "color": null,
                        "counter_name": null,
                        "kind": "object_count",
                        "maximum": null,
                        "minimum": null,
                        "queries": [{
                            "query": {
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
                                "state_predicate": {
                                    "counter_name": "+1/+1",
                                    "entered_this_turn": false,
                                    "minimum_counter_count": 1,
                                    "tapped": null
                                },
                                "subtypes_all": [],
                                "subtypes_any": [],
                                "supertypes_all": [],
                                "tapped": null,
                                "token": null,
                                "types_all": ["creature"],
                                "types_any": [],
                                "zones": ["battlefield"]
                            },
                            "schema_version": 1,
                            "scope": "controller_zone"
                        }],
                        "require_all": false,
                        "schema_version": 2,
                        "turn_fact": null
                    },
                    "ordinal": "any",
                    "predicates_any": [{ "types_all": ["creature"] }],
                    "schema_version": 2,
                    "turn_relation": "any"
                }
            })],
            ..base_ab.clone()
        };
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &hamza).unwrap()
        else {
            panic!("expected Hamza CastCost modifier");
        };
        assert!(!modifier.applies_to_self);
        let qty = modifier.quantity.expect("Hamza quantity");
        assert_eq!(qty.domain, QueryDomain::Battlefield);
        assert_eq!(
            qty.predicate
                .state_predicate
                .as_ref()
                .and_then(|s| s.counter_minimum.as_ref())
                .map(|c| (c.counter_name.as_str(), c.minimum)),
            Some(("+1/+1", 1))
        );
        assert!(lower_cost_modifier(&ctx_v5, &hamza).is_err());

        // Mindsplice Apparatus: source_counter_count with oil counter.
        let mindsplice = AbilityIR {
            handlers: vec![json!({
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                "schema_version": 3,
                "modifier": {
                    "affected_controller": "source_controller",
                    "cast_origin_zones": [],
                    "excluded_cast_origin_zones": [],
                    "mana_adjustment": { "GENERIC": -1 },
                    "maximum_mana_value": null,
                    "minimum_mana_value": null,
                    "multiplier": {
                        "color": null,
                        "counter_name": "oil",
                        "kind": "source_counter_count",
                        "maximum": null,
                        "minimum": null,
                        "queries": [],
                        "require_all": false,
                        "schema_version": 2,
                        "turn_fact": null
                    },
                    "ordinal": "any",
                    "predicates_any": [{ "types_any": ["instant", "sorcery"] }],
                    "schema_version": 2,
                    "turn_relation": "any"
                }
            })],
            ..base_ab.clone()
        };
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &mindsplice).unwrap()
        else {
            panic!("expected Mindsplice Apparatus CastCost modifier");
        };
        assert_eq!(
            modifier.quantity.expect("oil quantity").domain,
            QueryDomain::SourceCounter {
                counter: CounterKind::Oil
            }
        );

        // Mizzix of the Izmagnus: controller_experience_count v7.
        let mizzix = AbilityIR {
            capability_dependencies: vec![
                FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string(),
                CONTROLLER_EXPERIENCE_COST_CAPABILITY.to_string(),
            ],
            handlers: vec![json!({
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                "schema_version": 3,
                "modifier": {
                    "affected_controller": "source_controller",
                    "cast_origin_zones": [],
                    "excluded_cast_origin_zones": [],
                    "mana_adjustment": { "GENERIC": -1 },
                    "maximum_mana_value": null,
                    "minimum_mana_value": null,
                    "multiplier": {
                        "color": null,
                        "counter_name": null,
                        "kind": "controller_experience_count",
                        "maximum": null,
                        "minimum": null,
                        "queries": [],
                        "require_all": false,
                        "schema_version": 7,
                        "turn_fact": null
                    },
                    "ordinal": "any",
                    "predicates_any": [{ "types_any": ["instant", "sorcery"] }],
                    "schema_version": 2,
                    "turn_relation": "any"
                }
            })],
            ..base_ab.clone()
        };
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &mizzix).unwrap()
        else {
            panic!("expected Mizzix CastCost modifier");
        };
        assert_eq!(
            modifier.quantity.expect("experience quantity").domain,
            QueryDomain::ControllerExperienceCounters
        );

        let mizzix_no_cap = AbilityIR {
            capability_dependencies: vec![FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string()],
            ..mizzix.clone()
        };
        assert!(lower_cost_modifier(&ctx_v6, &mizzix_no_cap).is_err());

        // Fail-closed: multiplier with non-source_controller scope is rejected.
        let mizzix_all = AbilityIR {
            handlers: vec![json!({
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                "schema_version": 3,
                "modifier": {
                    "affected_controller": "all_players",
                    "cast_origin_zones": [],
                    "excluded_cast_origin_zones": [],
                    "mana_adjustment": { "GENERIC": -1 },
                    "maximum_mana_value": null,
                    "minimum_mana_value": null,
                    "multiplier": {
                        "color": null,
                        "counter_name": null,
                        "kind": "controller_experience_count",
                        "maximum": null,
                        "minimum": null,
                        "queries": [],
                        "require_all": false,
                        "schema_version": 7,
                        "turn_fact": null
                    },
                    "ordinal": "any",
                    "predicates_any": [{ "types_any": ["instant", "sorcery"] }],
                    "schema_version": 2,
                    "turn_relation": "any"
                }
            })],
            ..mizzix
        };
        assert!(lower_cost_modifier(&ctx_v6, &mizzix_all).is_err());

        // Fail-closed: unrepresented source_power / unknown turn_value multipliers stay rejected.
        for bad_mult in [
            json!({
                "color": null,
                "counter_name": null,
                "kind": "source_power",
                "maximum": null,
                "minimum": null,
                "queries": [],
                "require_all": false,
                "schema_version": 4,
                "turn_fact": null
            }),
            json!({
                "color": null,
                "counter_name": null,
                "kind": "turn_value",
                "maximum": null,
                "minimum": null,
                "queries": [],
                "require_all": false,
                "schema_version": 2,
                "turn_fact": "unsupported_turn_fact"
            }),
        ] {
            let bad_ab = AbilityIR {
                handlers: vec![json!({
                    "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                    "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                    "schema_version": 3,
                    "modifier": {
                        "affected_controller": "source_controller",
                        "cast_origin_zones": [],
                        "excluded_cast_origin_zones": [],
                        "mana_adjustment": { "GENERIC": -1 },
                        "maximum_mana_value": null,
                        "minimum_mana_value": null,
                        "multiplier": bad_mult,
                        "ordinal": "any",
                        "predicates_any": [{ "types_all": ["creature"] }],
                        "schema_version": 2,
                        "turn_relation": "any"
                    }
                })],
                ..base_ab.clone()
            };
            assert!(lower_cost_modifier(&ctx_v6, &bad_ab).is_err());
        }
    }

    #[test]
    fn lowers_self_public_graveyard_count_and_turn_conditions() {
        let rec = base_record("oid", "Cost reduction test.", Some("{6}{R}{R}"));
        let prog = base_program("oid", &rec.oracle_text, Some("{6}{R}{R}"), vec![]);
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);

        let make_self_ab = |metric: Value, generic: u16| AbilityIR {
            key: "oid:static:front:n1".to_string(),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
            active_zone: "all".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string()],
            handlers: vec![json!({
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "handler_id": SELF_SPELL_COST_REDUCTION_HANDLER_ID,
                "schema_version": 1,
                "reduction": {
                    "schema_version": 1,
                    "terms": [{
                        "metric": metric,
                        "reduction": { "GENERIC": generic },
                        "schema_version": 1
                    }]
                }
            })],
            ..AbilityIR::default()
        };

        // Bedlam Reveler shape: graveyard instant/sorcery count with token: false.
        let bedlam = make_self_ab(
            json!({
                "color": null,
                "kind": "object_count",
                "maximum": null,
                "minimum": null,
                "queries": [{
                    "query": {
                        "types_any": ["instant", "sorcery"],
                        "token": false,
                        "zones": ["graveyard"]
                    },
                    "schema_version": 1,
                    "scope": "controller_zone"
                }],
                "require_all": false,
                "schema_version": 1,
                "turn_fact": null
            }),
            1,
        );
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &bedlam).unwrap()
        else {
            panic!("expected Bedlam Reveler CastCost modifier");
        };
        let qty = modifier.quantity.expect("graveyard count quantity");
        assert_eq!(
            qty.domain,
            QueryDomain::Graveyard {
                scope: ZoneScope::Controller
            }
        );
        assert_eq!(qty.predicate.zones, vec![Zone::Graveyard]);
        assert_eq!(qty.predicate.token, Some(false));
        assert_eq!(
            qty.predicate.types_any,
            vec![CardType::Instant, CardType::Sorcery]
        );
        assert!(lower_cost_modifier(&ctx_v5, &bedlam).is_err());

        // Graveyard all_zones and opponents_combined scopes.
        for (scope_str, expected_scope) in [
            ("all_zones", ZoneScope::AllPlayers),
            ("opponents_combined", ZoneScope::Opponent),
        ] {
            let scoped_ab = make_self_ab(
                json!({
                    "color": null,
                    "kind": "object_count",
                    "maximum": null,
                    "minimum": null,
                    "queries": [{
                        "query": { "types_all": ["creature"], "zones": ["graveyard"] },
                        "schema_version": 1,
                        "scope": scope_str
                    }],
                    "require_all": false,
                    "schema_version": 1,
                    "turn_fact": null
                }),
                1,
            );
            let Some(AbilityKind::CastCost { modifier }) =
                lower_cost_modifier(&ctx_v6, &scoped_ab).unwrap()
            else {
                panic!("expected scoped graveyard CastCost modifier");
            };
            assert_eq!(
                modifier.quantity.expect("quantity").domain,
                QueryDomain::Graveyard {
                    scope: expected_scope
                }
            );
        }

        // Fail-closed: unsupported zone scopes remain rejected.
        for bad_zone in ["library", "hand", "exile"] {
            let bad_ab = make_self_ab(
                json!({
                    "color": null,
                    "kind": "object_count",
                    "maximum": null,
                    "minimum": null,
                    "queries": [{
                        "query": { "zones": [bad_zone] },
                        "schema_version": 1,
                        "scope": "controller_zone"
                    }],
                    "require_all": false,
                    "schema_version": 1,
                    "turn_fact": null
                }),
                1,
            );
            assert!(lower_cost_modifier(&ctx_v6, &bad_ab).is_err());
        }

        // Mental Modulation: turn_fact controller_turn.
        let ctrl_turn = make_self_ab(
            json!({
                "color": null,
                "kind": "turn_fact",
                "maximum": null,
                "minimum": null,
                "queries": [],
                "require_all": false,
                "schema_version": 1,
                "turn_fact": "controller_turn"
            }),
            1,
        );
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &ctrl_turn).unwrap()
        else {
            panic!("expected controller_turn CastCost modifier");
        };
        assert_eq!(modifier.condition, Some(PublicCondition::ControllerTurn));
        assert!(modifier.quantity.is_none());
        assert!(lower_cost_modifier(&ctx_v5, &ctrl_turn).is_err());

        // Rally the Monastery / Focus the Mind: turn_fact controller_cast_another_spell.
        let cast_another = make_self_ab(
            json!({
                "color": null,
                "kind": "turn_fact",
                "maximum": null,
                "minimum": null,
                "queries": [],
                "require_all": false,
                "schema_version": 1,
                "turn_fact": "controller_cast_another_spell"
            }),
            2,
        );
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &cast_another).unwrap()
        else {
            panic!("expected controller_cast_another_spell CastCost modifier");
        };
        assert_eq!(
            modifier.condition,
            Some(PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                        scope: ZoneScope::Controller
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                minimum: 1,
            })
        );
        assert!(lower_cost_modifier(&ctx_v5, &cast_another).is_err());

        // Purple Worm / Bone Picker / Dreaded Bat-Cloud: creature_died.
        let died_ab = make_self_ab(
            json!({
                "color": null,
                "kind": "turn_fact",
                "maximum": null,
                "minimum": null,
                "queries": [],
                "require_all": false,
                "schema_version": 1,
                "turn_fact": "creature_died"
            }),
            2,
        );
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &died_ab).unwrap()
        else {
            panic!("expected CastCost modifier");
        };
        assert!(modifier.applies_to_self);
        assert_eq!(modifier.generic_reduction, 2);
        assert_eq!(
            modifier.condition,
            Some(PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::CreaturesDied {
                        scope: ZoneScope::AllPlayers,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                minimum: 1,
            })
        );
        assert!(lower_cost_modifier(&ctx_v5, &died_ab).is_err());

        // Siren Reaver: controller_attacked.
        let attacked_ab = make_self_ab(
            json!({
                "color": null,
                "kind": "turn_fact",
                "maximum": null,
                "minimum": null,
                "queries": [],
                "require_all": false,
                "schema_version": 1,
                "turn_fact": "controller_attacked"
            }),
            1,
        );
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &attacked_ab).unwrap()
        else {
            panic!("expected CastCost modifier");
        };
        assert!(modifier.applies_to_self);
        assert_eq!(modifier.generic_reduction, 1);
        assert_eq!(
            modifier.condition,
            Some(PublicCondition::ControllerAttackedThisTurn)
        );
        assert!(lower_cost_modifier(&ctx_v5, &attacked_ab).is_err());

        // Count Nefaria: controller_sacrificed_permanent.
        let sacrificed_ab = make_self_ab(
            json!({
                "color": null,
                "kind": "turn_fact",
                "maximum": null,
                "minimum": null,
                "queries": [],
                "require_all": false,
                "schema_version": 1,
                "turn_fact": "controller_sacrificed_permanent"
            }),
            3,
        );
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &sacrificed_ab).unwrap()
        else {
            panic!("expected CastCost modifier");
        };
        assert!(modifier.applies_to_self);
        assert_eq!(modifier.generic_reduction, 3);
        assert_eq!(
            modifier.condition,
            Some(PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::PermanentsSacrificed {
                        scope: ZoneScope::Controller,
                        card_type: None,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                minimum: 1,
            })
        );
        assert!(lower_cost_modifier(&ctx_v5, &sacrificed_ab).is_err());

        // Fail-closed: unsupported turn_fact stays rejected.
        let unknown_fact_ab = make_self_ab(
            json!({
                "color": null,
                "kind": "turn_fact",
                "maximum": null,
                "minimum": null,
                "queries": [],
                "require_all": false,
                "schema_version": 1,
                "turn_fact": "unknown_turn_fact"
            }),
            2,
        );
        assert!(lower_cost_modifier(&ctx_v6, &unknown_fact_ab).is_err());

        // Gwaihir the Windlord: controller_draw_count >= 2.
        let draw_ab = make_self_ab(
            json!({
                "color": null,
                "counter_name": null,
                "kind": "controller_draw_count",
                "maximum": null,
                "minimum": 2,
                "queries": [],
                "require_all": false,
                "schema_version": 2,
                "turn_fact": null
            }),
            2,
        );
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &draw_ab).unwrap()
        else {
            panic!("expected controller_draw_count CastCost modifier");
        };
        assert_eq!(
            modifier.condition,
            Some(PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::CardsDrawn {
                        scope: ZoneScope::Controller
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                minimum: 2,
            })
        );
        assert!(lower_cost_modifier(&ctx_v5, &draw_ab).is_err());

        let zero_draw = make_self_ab(
            json!({
                "color": null,
                "counter_name": null,
                "kind": "controller_draw_count",
                "maximum": null,
                "minimum": 0,
                "queries": [],
                "require_all": false,
                "schema_version": 2,
                "turn_fact": null
            }),
            2,
        );
        assert!(lower_cost_modifier(&ctx_v6, &zero_draw).is_err());

        // Golden-Tail Trainer / The Scarlet Witch: ambient source_power multiplier.
        let source_power_ab = AbilityIR {
            key: "oid:static:front:n1".to_string(),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![
                FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string(),
                "cost.modification.public_source_power".to_string(),
            ],
            handlers: vec![json!({
                "event": "cast.cost.modify",
                "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                "modifier": {
                    "affected_controller": "source_controller",
                    "cast_origin_zones": [],
                    "excluded_cast_origin_zones": [],
                    "mana_adjustment": { "GENERIC": -1 },
                    "maximum_mana_value": null,
                    "minimum_mana_value": 4,
                    "multiplier": {
                        "color": null,
                        "counter_name": null,
                        "kind": "source_power",
                        "maximum": null,
                        "minimum": null,
                        "queries": [],
                        "require_all": false,
                        "schema_version": 4,
                        "turn_fact": null
                    },
                    "ordinal": "any",
                    "predicates_any": [{
                        "types_any": ["instant", "sorcery"],
                        "zones": []
                    }],
                    "schema_version": 2,
                    "turn_relation": "any"
                },
                "schema_version": 3
            })],
            ..AbilityIR::default()
        };
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &source_power_ab).unwrap()
        else {
            panic!("expected CastCost modifier");
        };
        assert!(!modifier.applies_to_self);
        assert_eq!(modifier.generic_reduction, 1);
        assert_eq!(
            modifier.quantity,
            Some(QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    is_source: true,
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Maximum(EffectiveStat::Power),
            })
        );
        assert!(lower_cost_modifier(&ctx_v5, &source_power_ab).is_err());

        // Fail-closed: source_power on self-reduction is rejected.
        let self_source_power_ab = make_self_ab(
            json!({
                "color": null,
                "counter_name": null,
                "kind": "source_power",
                "maximum": null,
                "minimum": null,
                "queries": [],
                "require_all": false,
                "schema_version": 4,
                "turn_fact": null
            }),
            1,
        );
        assert!(lower_cost_modifier(&ctx_v6, &self_source_power_ab).is_err());
    }

    #[test]
    fn wave7f_maximum_distinct_and_turn_history_cost_modifiers() {
        let record = base_record("wave7f-cost", "", Some("{8}{G}{G}"));
        let program = base_program("wave7f-cost", "", Some("{8}{G}{G}"), Vec::new());
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let make_self_ab = |caps: Vec<&str>, metric: Value| AbilityIR {
            key: "wave7f-cost:static:front:n1".to_string(),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
            active_zone: "all".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            handlers: vec![json!({
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "handler_id": SELF_SPELL_COST_REDUCTION_HANDLER_ID,
                "reduction": {
                    "schema_version": 1,
                    "terms": [{
                        "metric": metric,
                        "reduction": { "GENERIC": 1 },
                        "schema_version": 1
                    }]
                },
                "schema_version": 1
            })],
            ..AbilityIR::default()
        };

        let make_fixed_ab = |affected_controller: &str,
                             generic_adjustment: i32,
                             types_all: Vec<&str>,
                             turn_fact: &str| AbilityIR {
            key: "wave7f-cost:static:front:n2".to_string(),
            ability_id: "static:front:n2".to_string(),
            face_id: Some("front".to_string()),
            event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string()],
            handlers: vec![json!({
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                "modifier": {
                    "affected_controller": affected_controller,
                    "cast_origin_zones": [],
                    "excluded_cast_origin_zones": [],
                    "mana_adjustment": { "GENERIC": generic_adjustment },
                    "maximum_mana_value": null,
                    "minimum_mana_value": null,
                    "multiplier": {
                        "color": null,
                        "counter_name": null,
                        "kind": "turn_value",
                        "maximum": null,
                        "minimum": null,
                        "queries": [],
                        "require_all": false,
                        "schema_version": 2,
                        "turn_fact": turn_fact
                    },
                    "ordinal": "any",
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
                        "types_all": types_all,
                        "types_any": [],
                        "zones": []
                    }],
                    "schema_version": 2,
                    "turn_relation": "any"
                },
                "schema_version": 3
            })],
            ..AbilityIR::default()
        };

        // 1. QueryReduction::Maximum(_) (The Great Henge / Ghalta the Immovable)
        for (characteristic, expected_stat) in [
            ("power", EffectiveStat::Power),
            ("toughness", EffectiveStat::Toughness),
        ] {
            let max_ab = make_self_ab(
                vec![
                    SELF_SPELL_COST_REDUCTION_CAPABILITY_ID,
                    PUBLIC_AGGREGATE_CAPABILITY,
                ],
                json!({
                    "aggregate": {
                        "characteristic": characteristic,
                        "controller_relation": "source_controller",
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
                            "types_all": ["creature"],
                            "types_any": [],
                            "zones": ["battlefield"]
                        },
                        "reduction": "maximum",
                        "schema_version": 1
                    },
                    "color": null,
                    "counter_name": null,
                    "kind": "public_characteristic_aggregate",
                    "maximum": null,
                    "minimum": null,
                    "queries": [],
                    "require_all": false,
                    "schema_version": 3,
                    "turn_fact": null
                }),
            );
            let Some(AbilityKind::CastCost { modifier }) =
                lower_cost_modifier(&ctx_v6, &max_ab).unwrap()
            else {
                panic!("expected maximum stat CastCost modifier");
            };
            assert!(modifier.applies_to_self);
            assert_eq!(
                modifier.quantity.expect("quantity").reduction,
                QueryReduction::Maximum(expected_stat)
            );
            assert!(lower_cost_modifier(&ctx_v5, &max_ab).is_err());
        }

        // 2. DistinctTypes (Emrakul, the Promised End)
        let emrakul_ab = make_self_ab(
            vec![
                SELF_DISTINCT_GRAVEYARD_CARD_TYPES_CAPABILITY,
                SELF_SPELL_COST_REDUCTION_CAPABILITY_ID,
            ],
            json!({
                "color": null,
                "kind": "own_graveyard_distinct_card_types",
                "maximum": null,
                "minimum": null,
                "queries": [],
                "require_all": false,
                "schema_version": 1,
                "turn_fact": null
            }),
        );
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &emrakul_ab).unwrap()
        else {
            panic!("expected Emrakul CastCost modifier");
        };
        assert_eq!(
            modifier.quantity,
            Some(QueryQuantity {
                domain: QueryDomain::Graveyard {
                    scope: ZoneScope::Controller,
                },
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::DistinctTypes,
            })
        );
        assert!(lower_cost_modifier(&ctx_v5, &emrakul_ab).is_err());
        let emrakul_no_cap = make_self_ab(
            vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID],
            json!({
                "color": null,
                "kind": "own_graveyard_distinct_card_types",
                "maximum": null,
                "minimum": null,
                "queries": [],
                "require_all": false,
                "schema_version": 1,
                "turn_fact": null
            }),
        );
        assert!(lower_cost_modifier(&ctx_v6, &emrakul_no_cap).is_err());

        // 3. DistinctColors (Wildvine Pummeler / Rime Chill)
        let vivid_ab = make_self_ab(
            vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID],
            json!({
                "color": null,
                "counter_name": null,
                "kind": "permanent_color_count",
                "maximum": null,
                "minimum": null,
                "queries": [],
                "require_all": false,
                "schema_version": 2,
                "turn_fact": null
            }),
        );
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &vivid_ab).unwrap()
        else {
            panic!("expected Vivid CastCost modifier");
        };
        assert_eq!(
            modifier.quantity,
            Some(QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::DistinctColors,
            })
        );
        assert!(lower_cost_modifier(&ctx_v5, &vivid_ab).is_err());

        // 4. Live TurnHistory metrics: Rakdos & Ezzaroot Channeler + self turn_value cases
        let rakdos_ab = make_fixed_ab(
            "source_controller",
            -1,
            vec!["creature"],
            "opponent_life_lost_amount",
        );
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &rakdos_ab).unwrap()
        else {
            panic!("expected Rakdos CastCost modifier");
        };
        assert_eq!(
            modifier.quantity.expect("quantity").domain,
            QueryDomain::TurnHistory(TurnMetric::LifeLost {
                scope: ZoneScope::Opponent,
            })
        );
        assert!(lower_cost_modifier(&ctx_v5, &rakdos_ab).is_err());

        let ezzaroot_ab = make_fixed_ab(
            "source_controller",
            -1,
            vec!["creature"],
            "controller_life_gained_amount",
        );
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &ezzaroot_ab).unwrap()
        else {
            panic!("expected Ezzaroot Channeler CastCost modifier");
        };
        assert_eq!(
            modifier.quantity.expect("quantity").domain,
            QueryDomain::TurnHistory(TurnMetric::LifeGained {
                scope: ZoneScope::Controller,
            })
        );

        for (turn_fact, expected_metric) in [
            ("opponents_attacked_count", TurnMetric::OpponentsAttacked),
            (
                "controller_other_spell_cast_count",
                TurnMetric::SpellsCast {
                    scope: ZoneScope::Controller,
                },
            ),
            (
                "opponent_spell_cast_count",
                TurnMetric::SpellsCast {
                    scope: ZoneScope::Opponent,
                },
            ),
            (
                "controller_card_draw_count",
                TurnMetric::CardsDrawn {
                    scope: ZoneScope::Controller,
                },
            ),
        ] {
            let ab = make_self_ab(
                vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID],
                json!({
                    "color": null,
                    "counter_name": null,
                    "kind": "turn_value",
                    "maximum": null,
                    "minimum": null,
                    "queries": [],
                    "require_all": false,
                    "schema_version": 2,
                    "turn_fact": turn_fact
                }),
            );
            let Some(AbilityKind::CastCost { modifier }) =
                lower_cost_modifier(&ctx_v6, &ab).unwrap()
            else {
                panic!("expected turn_value CastCost modifier for {turn_fact}");
            };
            assert_eq!(
                modifier.quantity.expect("quantity").domain,
                QueryDomain::TurnHistory(expected_metric)
            );
        }

        // The commander count is game-long and restricted to instant and sorcery
        // spells. It cannot be used as an unrestricted or turn-local price.
        let mut font_ab = make_fixed_ab(
            "source_controller",
            -1,
            vec![],
            "controller_commander_cast_count",
        );
        assert!(lower_cost_modifier(&ctx_v6, &font_ab).is_err());
        font_ab.handlers[0]["modifier"]["predicates_any"][0]["types_any"] = json!(["instant","sorcery"]);
        assert!(matches!(lower_cost_modifier(&ctx_v6, &font_ab).unwrap(),
            Some(AbilityKind::CastCost { modifier }) if modifier.rule == Some(CastPriceRule::ControllerCommanderCasts)
                && modifier.quantity.is_none() && modifier.generic_reduction == 1));

        let damping_ab = make_fixed_ab(
            "all_players",
            1,
            vec![],
            "controller_other_spell_cast_count",
        );
        assert!(lower_cost_modifier(&ctx_v6, &damping_ab).is_err());

        for rejected_fact in [
            "noncreature_spell_cast_count",
            "instant_or_sorcery_spell_cast_count",
        ] {
            let bad_ab = make_self_ab(
                vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID],
                json!({
                    "color": null,
                    "counter_name": null,
                    "kind": "turn_value",
                    "maximum": null,
                    "minimum": null,
                    "queries": [],
                    "require_all": false,
                    "schema_version": 2,
                    "turn_fact": rejected_fact
                }),
            );
            assert!(lower_cost_modifier(&ctx_v6, &bad_ab).is_err());
        }
    }

    #[test]
    fn wave7o_announced_x_discard_reports_missing_variant_and_graveyard_token_false_lowers() {
        let aether_tide_desc = json!({
            "choice_field": "discard_cards",
            "count_parameter": "x",
            "kind": "zone_change",
            "operation": "discard_one",
            "predicate": {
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
                "types_all": ["creature"],
                "types_any": [],
                "zones": ["hand"]
            },
            "schema_version": 3
        });
        let err = lower_discard_cost(aether_tide_desc.as_object().unwrap(), 6).expect_err(
            "announced-X discard must refuse honestly without ObjectCost::AnnouncedXDiscard",
        );
        assert!(
            err.to_string().contains("ObjectCost::AnnouncedXDiscard"),
            "unexpected error: {err}"
        );

        let record = base_record("tolarian-terror", "", Some("{6}{U}"));
        let program = base_program("tolarian-terror", "", Some("{6}{U}"), Vec::new());
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let tolarian_ab = AbilityIR {
            key: "tolarian-terror:static:front:n1".to_string(),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
            active_zone: "all".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string()],
            handlers: vec![json!({
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "handler_id": SELF_SPELL_COST_REDUCTION_HANDLER_ID,
                "reduction": {
                    "schema_version": 1,
                    "terms": [{
                        "metric": {
                            "color": null,
                            "kind": "object_count",
                            "maximum": null,
                            "minimum": null,
                            "queries": [{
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
                                    "token": false,
                                    "types_all": [],
                                    "types_any": ["instant", "sorcery"],
                                    "zones": ["graveyard"]
                                },
                                "schema_version": 1,
                                "scope": "controller_zone"
                            }],
                            "require_all": false,
                            "schema_version": 1,
                            "turn_fact": null
                        },
                        "reduction": { "GENERIC": 1 },
                        "schema_version": 1
                    }]
                },
                "schema_version": 1
            })],
            ..AbilityIR::default()
        };
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &tolarian_ab).expect("Tolarian Terror should lower")
        else {
            panic!("expected CastCost modifier for Tolarian Terror");
        };
        let qty = modifier.quantity.expect("quantity");
        assert_eq!(
            qty.domain,
            QueryDomain::Graveyard {
                scope: ZoneScope::Controller
            }
        );
        assert_eq!(qty.predicate.token, Some(false));
        assert_eq!(
            qty.predicate.types_any,
            vec![CardType::Instant, CardType::Sorcery]
        );
    }

    #[test]
    fn wave7s_turn_relation_and_power_count_at_least_cost_modifiers() {
        let record = base_record("turn-rel", "Spells cost less or more.", Some("{2}{U}"));
        let program = base_program(
            "turn-rel",
            "Spells cost less or more.",
            Some("{2}{U}"),
            Vec::new(),
        );
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let empty_stack_query = json!({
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
            "zones": []
        });
        let creature_bf_query = json!({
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
            "zones": ["battlefield"]
        });

        let make_fixed_mod = |affected: &str,
                              generic: i32,
                              turn_rel: &str,
                              multiplier: Value,
                              caps: Vec<&str>|
         -> AbilityIR {
            AbilityIR {
                ability_id: "static:front:n1".to_string(),
                face_id: Some("front".to_string()),
                event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
                active_zone: "battlefield".to_string(),
                trust_level: "trusted".to_string(),
                requires_arbiter: false,
                capability_dependencies: caps.into_iter().map(str::to_string).collect(),
                handlers: vec![json!({
                    "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                    "schema_version": 3,
                    "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                    "modifier": {
                        "schema_version": 2,
                        "affected_controller": affected,
                        "cast_origin_zones": [],
                        "excluded_cast_origin_zones": [],
                        "mana_adjustment": { "GENERIC": generic },
                        "maximum_mana_value": null,
                        "minimum_mana_value": null,
                        "multiplier": multiplier,
                        "ordinal": "any",
                        "predicates_any": [empty_stack_query],
                        "turn_relation": turn_rel
                    }
                })],
                ..AbilityIR::default()
            }
        };

        // Accept: Paladin Class (source_controller_turn + opponents + tax)
        let paladin = make_fixed_mod(
            "source_opponents",
            1,
            "source_controller_turn",
            Value::Null,
            vec![FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID],
        );
        match lower_cost_modifier(&ctx_v6, &paladin).unwrap().unwrap() {
            AbilityKind::CastCost { modifier } => {
                assert_eq!(
                    modifier.affected_controller,
                    AffectedSpellController::Opponents
                );
                assert_eq!(modifier.generic_increase, 1);
                assert_eq!(modifier.condition, Some(PublicCondition::ControllerTurn));
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        // Accept: Naiad of Hidden Coves / Geyser Drake (not_source_controller_turn)
        let naiad = make_fixed_mod(
            "source_controller",
            -1,
            "not_source_controller_turn",
            Value::Null,
            vec![FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID],
        );
        match lower_cost_modifier(&ctx_v6, &naiad).unwrap().unwrap() {
            AbilityKind::CastCost { modifier } => {
                assert_eq!(
                    modifier.affected_controller,
                    AffectedSpellController::SourceController
                );
                assert_eq!(modifier.generic_reduction, 1);
                assert_eq!(modifier.condition, Some(PublicCondition::OtherTurn));
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        // Accept: Temur Battlecrier (source_controller_turn + power >= 4 creature count multiplier)
        let temur_mult = json!({
            "aggregate": {
                "characteristic": "power",
                "controller_relation": "source_controller",
                "minimum_value": 4,
                "query": creature_bf_query,
                "reduction": "count_at_least",
                "schema_version": 4
            },
            "color": null,
            "counter_name": null,
            "kind": "public_characteristic_aggregate",
            "maximum": null,
            "minimum": null,
            "queries": [],
            "require_all": false,
            "schema_version": 3,
            "turn_fact": null
        });
        let temur = make_fixed_mod(
            "source_controller",
            -1,
            "source_controller_turn",
            temur_mult.clone(),
            vec![
                FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID,
                PUBLIC_AGGREGATE_CAPABILITY,
            ],
        );
        match lower_cost_modifier(&ctx_v6, &temur).unwrap().unwrap() {
            AbilityKind::CastCost { modifier } => {
                assert_eq!(modifier.generic_reduction, 1);
                assert_eq!(modifier.condition, Some(PublicCondition::ControllerTurn));
                let qty = modifier.quantity.expect("expected count_at_least quantity");
                assert_eq!(qty.domain, QueryDomain::Battlefield);
                assert_eq!(qty.reduction, QueryReduction::Count);
                assert_eq!(qty.predicate.power, Some(PowerBound::AtLeast(4)));
                assert_eq!(
                    qty.predicate.controller,
                    ControllerRelation::ContextController
                );
                assert_eq!(qty.predicate.types_all, vec![CardType::Creature]);
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        // The caster's turn controls the symmetric increase.
        let defense_grid = make_fixed_mod(
            "all_players",
            3,
            "not_caster_turn",
            Value::Null,
            vec![FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID],
        );
        let Some(AbilityKind::CastCost { modifier }) = lower_cost_modifier(&ctx_v6, &defense_grid).unwrap()
            else { panic!("expected caster-turn tax") };
        assert_eq!(modifier.rule, Some(CastPriceRule::NotCastersTurn));
        assert_eq!(modifier.generic_increase, 3);
        assert_eq!(modifier.affected_controller, AffectedSpellController::AllPlayers);
        assert!(lower_cost_modifier(&ctx_v5, &defense_grid).is_err());
        let wrong_relation = make_fixed_mod(
            "source_opponents", 3, "not_caster_turn", Value::Null,
            vec![FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID],
        );
        assert!(lower_cost_modifier(&ctx_v6, &wrong_relation).is_err());

        // Reject: source_controller_turn requires schema_version >= 6
        assert!(lower_cost_modifier(&ctx_v5, &paladin).is_err());

        // Reject: count_at_least with toughness (no ToughnessBound on ObjectPredicate)
        let mut bad_tough = temur_mult.clone();
        bad_tough["aggregate"]["characteristic"] = json!("toughness");
        let bad_tough_ab = make_fixed_mod(
            "source_controller",
            -1,
            "any",
            bad_tough,
            vec![
                FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID,
                PUBLIC_AGGREGATE_CAPABILITY,
            ],
        );
        assert!(lower_cost_modifier(&ctx_v6, &bad_tough_ab).is_err());

        // Reject: count_at_least with negative minimum_value
        let mut bad_neg = temur_mult.clone();
        bad_neg["aggregate"]["minimum_value"] = json!(-1);
        let bad_neg_ab = make_fixed_mod(
            "source_controller",
            -1,
            "any",
            bad_neg,
            vec![
                FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID,
                PUBLIC_AGGREGATE_CAPABILITY,
            ],
        );
        assert!(lower_cost_modifier(&ctx_v6, &bad_neg_ab).is_err());

        // Reject: count_at_least with non-creature query
        let mut bad_non_creature = temur_mult;
        bad_non_creature["aggregate"]["query"]["types_all"] = json!(["artifact"]);
        let bad_non_creature_ab = make_fixed_mod(
            "source_controller",
            -1,
            "any",
            bad_non_creature,
            vec![
                FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID,
                PUBLIC_AGGREGATE_CAPABILITY,
            ],
        );
        assert!(lower_cost_modifier(&ctx_v6, &bad_non_creature_ab).is_err());
    }

    #[test]
    fn random_discard_spell_requires_one_exact_trusted_payment() {
        let rec = base_record("random", "Discard a card at random.", Some("{1}{R}"));
        let ability = AbilityIR {
            face_id: Some("front".into()),
            event: "resolve".into(),
            active_zone: "stack".into(),
            destination: Some("graveyard".into()),
            trust_level: "trusted".into(),
            capability_dependencies: vec![
                "casting.additional_cost.fixed_random_discard".into(),
                DISCARD_CAPABILITY.into(),
                "zone.discard.fixed_random".into(),
            ],
            cost_schema: Some(json!({"additional_costs":[
                {"kind":"random_discard","count":1,"schema_version":1}
            ]})),
            ..AbilityIR::default()
        };
        let prog = base_program("random", "Discard a card at random.", Some("{1}{R}"), vec![ability.clone()]);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let spec = lower_spell_cost(&ctx, &ability).unwrap().unwrap();
        assert_eq!(spec.random_discard, 1);
        assert!(spec.objects.is_empty());
        assert!(lower_spell_cost(&LoweringContext::new(&rec, &prog, 5), &ability).is_err());
        for field in ["count", "schema_version", "extra"] {
            let mut changed = ability.clone();
            changed.cost_schema.as_mut().unwrap()["additional_costs"][0][field] = json!(2);
            assert!(lower_spell_cost(&ctx, &changed).is_err());
        }
        let mut missing = ability.clone();
        missing.capability_dependencies.pop();
        assert!(lower_spell_cost(&ctx, &missing).is_err());
        let mut mixed = ability;
        mixed.cost_schema.as_mut().unwrap()["additional_costs"].as_array_mut().unwrap()
            .push(json!({"kind":"random_discard","count":1,"schema_version":1}));
        assert!(lower_spell_cost(&ctx, &mixed).is_err());
    }

    #[test]
    fn announced_object_price_preserves_printed_mana_and_exact_zone() {
        for (mana, sacrifice, x_units) in [("{1}{R}", false, 0), ("{X}{B}", false, 1), ("{4}{B}", true, 0)] {
            let mut ab = AbilityIR {
                face_id: Some("front".into()), event: "resolve".into(), active_zone: "stack".into(),
                destination: Some("graveyard".into()), trust_level: "trusted".into(),
                capability_dependencies: if sacrifice {
                    vec![SACRIFICE_CAPABILITY.into(), "casting.additional_cost.announced_creature_sacrifice".into(),
                         "target.cardinality.mana_announced_x".into()]
                } else {
                    vec![EXILE_CAPABILITY.into(), "casting.additional_cost.announced_x_graveyard_exile".into(),
                         DECLARED_AMOUNT_CAPABILITY.into()]
                },
                cost_schema: Some(json!({"additional_costs":[{
                    "kind":"zone_change", "schema_version":3, "count_parameter":"x",
                    "operation": if sacrifice { "sacrifice_one" } else { "exile_one_from_graveyard" },
                    "choice_field": if sacrifice { "sacrifice_cards" } else { "exile_cards" },
                    "predicate": {
                        "zones":[if sacrifice { "battlefield" } else { "graveyard" }],
                        "owner":(!sacrifice).then_some("$actor"), "controller":sacrifice.then_some("$actor"),
                        "types_all":["creature"], "types_any":[], "known_to_actor":true,
                        "exclude_ref":null, "include_phased_out":false, "tapped":null,
                        "colors_all":[], "colors_any":[], "excluded_types":[], "keywords_all":[],
                        "subtypes_all":[], "supertypes_all":[], "token":null
                    }
                }]})),
                ..AbilityIR::default()
            };
            let rec = base_record("counted", "Counted payment.", Some(mana));
            let prog = base_program("counted", "Counted payment.", Some(mana), vec![ab.clone()]);
            let ctx = LoweringContext::new(&rec, &prog, 6);
            let spec = lower_spell_cost(&ctx, &ab).unwrap().unwrap();
            assert!(spec.announced_x_objects);
            assert_eq!(spec.x_units, x_units);
            let mut missing = ab.clone();
            missing.capability_dependencies.remove(1);
            assert!(lower_spell_cost(&ctx, &missing).is_err());
            ab.cost_schema.as_mut().unwrap()["additional_costs"][0]["predicate"]["zones"] = json!(["hand"]);
            assert!(lower_spell_cost(&ctx, &ab).is_err());
        }
    }

    #[test]
    fn announced_discard_requires_exact_hand_access_and_dedicated_capability() {
        let mut ab = AbilityIR {
            face_id: Some("front".into()), event: "resolve".into(), active_zone: "stack".into(),
            destination: Some("graveyard".into()), trust_level: "trusted".into(),
            capability_dependencies: vec![
                DISCARD_CAPABILITY.into(), "casting.additional_cost.announced_x_hand_discard".into(),
                DECLARED_AMOUNT_CAPABILITY.into(),
            ],
            cost_schema: Some(json!({"additional_costs":[{
                "kind":"zone_change", "schema_version":3, "count_parameter":"x",
                "operation":"discard_one", "choice_field":"discard_cards",
                "predicate": {"zones":["hand"], "owner":"$actor", "known_to_actor":true}
            }]})),
            ..AbilityIR::default()
        };
        let rec = base_record("counted", "Counted discard.", Some("{1}{B}"));
        let prog = base_program("counted", "Counted discard.", Some("{1}{B}"), vec![ab.clone()]);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let spec = lower_spell_cost(&ctx, &ab).unwrap().unwrap();
        assert!(spec.announced_x_objects);
        assert_eq!(spec.x_units, 0);
        assert!(matches!(spec.objects.as_slice(), [ObjectCost::Selected { term }]
            if term.operation == SelectedOperation::Discard && term.access == PayerAccess::OwnHand
                && term.source_relation == SourceRelation::Another && term.count == 1));
        let mut missing = ab.clone();
        missing.capability_dependencies.remove(1);
        assert!(lower_spell_cost(&ctx, &missing).is_err());
        ab.cost_schema.as_mut().unwrap()["additional_costs"][0]["predicate"]["owner"] = json!("$opponent");
        assert!(lower_spell_cost(&ctx, &ab).is_err());
    }

    #[test]
    fn lowers_fixed_discard_sacrifice_v6_and_rejects_whole_board_or_malformed() {
        let discard_row = json!({
            "schema_version": 1,
            "kind": "zone_change",
            "operation": "discard_one",
            "count": 1,
            "choice_field": "discard_cards",
            "predicate": {
                "zones": ["hand"],
                "owner": "$actor",
                "known_to_actor": true
            }
        });
        let sacrifice_row_all = json!({
            "schema_version": 1,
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
        });
        let sacrifice_row_any = json!({
            "schema_version": 1,
            "kind": "zone_change",
            "operation": "sacrifice_one",
            "count": 1,
            "choice_field": "sacrifice_cards",
            "predicate": {
                "zones": ["battlefield"],
                "controller": "$actor",
                "known_to_actor": true,
                "types_any": ["creature"]
            }
        });
        let oracle = "As an additional cost to cast this spell, discard a card and sacrifice a creature.\nTwo target creatures each get -13/-13 until end of turn.";
        let rec = base_record("oid", oracle, Some("{4}{B}"));
        let spell = AbilityIR {
            key: "oid:spell:front".to_string(),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![
                FIXED_DISCARD_SACRIFICE_CAPABILITY.to_string(),
                DISCARD_CAPABILITY.to_string(),
                SACRIFICE_CAPABILITY.to_string(),
            ],
            cost_schema: Some(json!({
                "additional_costs": [discard_row.clone(), sacrifice_row_all],
                "fixed_discard_sacrifice": 1
            })),
            ..AbilityIR::default()
        };
        let prog = base_program("oid", oracle, Some("{4}{B}"), vec![spell.clone()]);
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);

        let spec = lower_spell_cost(&ctx_v6, &spell).unwrap().unwrap();
        assert_eq!(spec.objects.len(), 2);
        assert!(matches!(
            &spec.objects[0],
            ObjectCost::Selected { term }
                if term.operation == SelectedOperation::Discard
                    && term.access == PayerAccess::OwnHand
                    && term.source_relation == SourceRelation::Another
                    && term.count == 1
                    && term.predicate.is_none()
        ));
        assert!(matches!(
            &spec.objects[1],
            ObjectCost::Selected { term }
                if term.operation == SelectedOperation::Sacrifice
                    && term.access == PayerAccess::ControlledBattlefield
                    && term.source_relation == SourceRelation::Eligible
                    && term.count == 1
                    && term.predicate.as_ref().is_some_and(|p| {
                        p.zones == [Zone::Battlefield]
                            && p.controller == ControllerRelation::Any
                            && p.types_all == [CardType::Creature]
                    })
        ));
        assert!(spec.validate().is_ok());

        // Legacy types_any sacrifice row also normalizes cleanly to ObjectCost::Selected.
        let spell_any = AbilityIR {
            cost_schema: Some(json!({
                "additional_costs": [discard_row.clone(), sacrifice_row_any.clone()],
                "fixed_discard_sacrifice": 1
            })),
            ..spell.clone()
        };
        let spec_any = lower_spell_cost(&ctx_v6, &spell_any).unwrap().unwrap();
        assert_eq!(spec_any.objects.len(), 2);
        assert!(matches!(
            &spec_any.objects[1],
            ObjectCost::Selected { term }
                if term.operation == SelectedOperation::Sacrifice
                    && term.access == PayerAccess::ControlledBattlefield
                    && term.source_relation == SourceRelation::Eligible
                    && term.count == 1
                    && term.predicate.as_ref().is_some_and(|p| {
                        p.zones == [Zone::Battlefield]
                            && p.controller == ControllerRelation::Any
                            && p.types_any == [CardType::Creature]
                    })
        ));
        assert!(spec_any.validate().is_ok());

        // Reject: schema_version < 6.
        assert!(lower_spell_cost(&ctx_v5, &spell).is_err());

        // Reject: automatic_whole_discard_sacrifice (e.g. Kaervek's Spite).
        let mut whole_caps = spell.capability_dependencies.clone();
        whole_caps.push(AUTO_WHOLE_DISCARD_SACRIFICE_CAPABILITY.to_string());
        let whole_spell = AbilityIR {
            capability_dependencies: whole_caps,
            ..spell.clone()
        };
        assert!(lower_spell_cost(&ctx_v6, &whole_spell).is_err());

        // Reject: missing fixed_discard_sacrifice capability.
        let no_cap_spell = AbilityIR {
            capability_dependencies: vec![
                DISCARD_CAPABILITY.to_string(),
                SACRIFICE_CAPABILITY.to_string(),
            ],
            ..spell.clone()
        };
        assert!(lower_spell_cost(&ctx_v6, &no_cap_spell).is_err());

        // Reject: marker != 1 or non-integer.
        let bad_marker = AbilityIR {
            cost_schema: Some(json!({
                "additional_costs": [discard_row.clone(), sacrifice_row_any.clone()],
                "fixed_discard_sacrifice": 2
            })),
            ..spell.clone()
        };
        assert!(lower_spell_cost(&ctx_v6, &bad_marker).is_err());
        let bool_marker = AbilityIR {
            cost_schema: Some(json!({
                "additional_costs": [discard_row.clone(), sacrifice_row_any.clone()],
                "fixed_discard_sacrifice": true
            })),
            ..spell.clone()
        };
        assert!(lower_spell_cost(&ctx_v6, &bool_marker).is_err());

        // Reject: duplicate discard, wrong count, or extra row.
        let dup_discard = AbilityIR {
            cost_schema: Some(json!({
                "additional_costs": [discard_row.clone(), discard_row.clone()],
                "fixed_discard_sacrifice": 1
            })),
            ..spell.clone()
        };
        assert!(lower_spell_cost(&ctx_v6, &dup_discard).is_err());
        let mut sac_two = sacrifice_row_any.clone();
        sac_two["count"] = json!(2);
        let bad_count = AbilityIR {
            cost_schema: Some(json!({
                "additional_costs": [discard_row.clone(), sac_two],
                "fixed_discard_sacrifice": 1
            })),
            ..spell.clone()
        };
        assert!(lower_spell_cost(&ctx_v6, &bad_count).is_err());
        let extra_row = AbilityIR {
            cost_schema: Some(json!({
                "additional_costs": [discard_row.clone(), sacrifice_row_any.clone(), discard_row],
                "fixed_discard_sacrifice": 1
            })),
            ..spell
        };
        assert!(lower_spell_cost(&ctx_v6, &extra_row).is_err());
    }

    #[test]
    fn w8_ext_x_costs_and_cost_addons_wire_lossless_and_fail_closed() {
        // Lossless v6 plain variable damage_allocation (increment=0, double_from=None)
        let dmg_x = AbilityIR {
            key: "oid:spell:front".to_string(),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec!["damage.batch.announced_variable_allocation".to_string()],
            target_schema: Some(json!({
                "damage_allocation": {
                    "amount": {
                        "double_from": null,
                        "increment": 0,
                        "kind": "x"
                    },
                    "schema_version": 2
                },
                "groups": []
            })),
            ..AbilityIR::default()
        };
        let dmg_rec = base_record("oid", "X damage divided.", Some("{X}{R}"));
        let dmg_prog = base_program(
            "oid",
            "X damage divided.",
            Some("{X}{R}"),
            vec![dmg_x.clone()],
        );
        let dmg_spec = lower_spell_cost(&LoweringContext::new(&dmg_rec, &dmg_prog, 6), &dmg_x)
            .expect("plain variable damage_allocation should lower losslessly")
            .expect("expected CostSpec");
        assert_eq!(dmg_spec.x_units, 1);

        // A scaled allocation needs its real effect and target group.
        let inc_x = AbilityIR {
            target_schema: Some(json!({
                "damage_allocation": {
                    "amount": {
                        "double_from": null,
                        "increment": 1,
                        "kind": "x"
                    },
                    "schema_version": 2
                },
                "groups": []
            })),
            ..dmg_x.clone()
        };
        let inc_err = lower_spell_cost(&LoweringContext::new(&dmg_rec, &dmg_prog, 6), &inc_x)
            .expect_err("an unbound scaled allocation must fail closed")
            .to_string();
        assert!(inc_err.contains("matching effect"));

        // Announced count_parameter lowers X units when capability-backed, and fails closed without capability.
        let cp_x = AbilityIR {
            capability_dependencies: vec!["target.cardinality.mana_announced_x".to_string()],
            target_schema: Some(json!({
                "count_parameter": {
                    "parameter": "x",
                    "schema_version": 1,
                    "selection": "exact"
                }
            })),
            ..dmg_x.clone()
        };
        let cp_spec = lower_spell_cost(&LoweringContext::new(&dmg_rec, &dmg_prog, 6), &cp_x)
            .expect("capability-backed count_parameter should lower x_units")
            .expect("some cost");
        assert_eq!(cp_spec.x_units, 1);

        let cp_x_no_cap = AbilityIR {
            capability_dependencies: Vec::new(),
            ..cp_x.clone()
        };
        let cp_err = lower_spell_cost(&LoweringContext::new(&dmg_rec, &dmg_prog, 6), &cp_x_no_cap)
            .expect_err("count_parameter without capability must fail closed")
            .to_string();
        assert!(cp_err.contains("target.cardinality.mana_announced_x"));

        let xx_rec = base_record("oid", "Tap X.", Some("{X}{X}{R}"));
        let xx_prog = base_program("oid", "Tap X.", Some("{X}{X}{R}"), vec![cp_x.clone()]);
        let xx_spec = lower_spell_cost(&LoweringContext::new(&xx_rec, &xx_prog, 6), &cp_x)
            .expect("XX count_parameter should preserve x_units=2")
            .expect("some cost");
        assert_eq!(xx_spec.x_units, 2);

        let amvl_x = AbilityIR {
            capability_dependencies: vec!["target.mana_value.announced_cast_x_equal".to_string()],
            target_schema: Some(json!({
                "announced_mana_value_limit": {
                    "comparison": "equal",
                    "parameter": "x",
                    "schema_version": 8,
                    "scope": "stack_spell"
                }
            })),
            ..dmg_x.clone()
        };
        let amvl_err = lower_spell_cost(&LoweringContext::new(&dmg_rec, &dmg_prog, 6), &amvl_x)
            .expect_err("announced_mana_value_limit must fail closed")
            .to_string();
        assert!(amvl_err.contains("announced_mana_value_limit"));

        // The version-8 limit represents an exact stack spell target only with
        // its complete counter frame and an independently revalidated target.
        let mut exact_stack_x = amvl_x;
        let schema = exact_stack_x.target_schema.as_mut().unwrap();
        schema["categories"] = json!(["spell"]);
        schema["count"] = json!(1);
        schema["zones"] = json!(["stack"]);
        schema["source_exclusion"] = json!(true);
        exact_stack_x.effects = vec![json!({"op":"counter_stack_target", "stack":"$target.0"})];
        exact_stack_x.capability_dependencies.extend([
            "stack.counter.effect".to_owned(), "target.revalidate_resolution".to_owned(),
        ]);
        let stack_record = base_record("oid", "Counter target spell with mana value X.", Some("{X}{U}"));
        let stack_program = base_program("oid", "Counter target spell with mana value X.",
            Some("{X}{U}"), vec![exact_stack_x.clone()]);
        let stack_ctx = LoweringContext::new(&stack_record, &stack_program, 6);
        assert_eq!(lower_spell_cost(&stack_ctx, &exact_stack_x).unwrap().unwrap().x_units, 1);
        let mut missing_revalidation = exact_stack_x;
        missing_revalidation.capability_dependencies.pop();
        assert!(lower_spell_cost(&stack_ctx, &missing_revalidation)
            .expect_err("stack X without target revalidation must fail closed")
            .to_string().contains("stack X requires a closed counter"));

        // Lower entwine (CR 702.42a) and fail closed on targeted-fixed
        let plain_rec = base_record("oid", "Plain.", Some("{1}{U}"));
        let entwine_ab = AbilityIR {
            key: "oid:spell:front".to_string(),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            modes: vec![
                json!({"mode_id": "mode_1"}),
                json!({"mode_id": "mode_2"}),
            ],
            cost_schema: Some(json!({
                "entwine": {
                    "mana": {"GENERIC": 2, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
                    "mode_ids": ["mode_1", "mode_2"],
                    "schema_version": 1
                }
            })),
            ..AbilityIR::default()
        };
        let entwine_prog = base_program("oid", "Plain.", Some("{1}{U}"), vec![entwine_ab.clone()]);
        let entwine_spec = lower_spell_cost(
            &LoweringContext::new(&plain_rec, &entwine_prog, 6),
            &entwine_ab,
        )
        .expect("entwine v6 must lower")
        .expect("expected CostSpec");
        assert_eq!(
            entwine_spec.entwine,
            Some(EntwineCostSpec {
                mode_ids: vec![ModeId(0), ModeId(1)],
                mana: ManaCost {
                    generic: 2,
                    colored: [0; 6],
                },
            })
        );
        let encoded_entwine =
            serde_json::to_string(&entwine_spec).expect("serialize lowered entwine CostSpec");
        let decoded_entwine: CostSpec =
            serde_json::from_str(&encoded_entwine).expect("deserialize lowered entwine CostSpec");
        assert_eq!(decoded_entwine, entwine_spec);

        // Fail closed on v5, zero mana, mismatched mode count, mismatched mode_id, non-contiguous mode_ids, extra keys, and untrusted ability.
        assert!(
            lower_spell_cost(
                &LoweringContext::new(&plain_rec, &entwine_prog, 5),
                &entwine_ab,
            )
            .is_err()
        );
        let mut zero_entwine = entwine_ab.clone();
        zero_entwine.cost_schema = Some(json!({
            "entwine": {
                "mana": {"GENERIC": 0, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
                "mode_ids": ["mode_1", "mode_2"],
                "schema_version": 1
            }
        }));
        assert!(
            lower_spell_cost(
                &LoweringContext::new(&plain_rec, &entwine_prog, 6),
                &zero_entwine,
            )
            .is_err()
        );
        let mut bad_modes_entwine = entwine_ab.clone();
        bad_modes_entwine.modes.push(json!({"mode_id": "mode_3"}));
        assert!(
            lower_spell_cost(
                &LoweringContext::new(&plain_rec, &entwine_prog, 6),
                &bad_modes_entwine,
            )
            .is_err()
        );
        let mut bad_mode_id_entwine = entwine_ab.clone();
        bad_mode_id_entwine.modes = vec![
            json!({"mode_id": "mode_2"}),
            json!({"mode_id": "mode_1"}),
        ];
        assert!(
            lower_spell_cost(
                &LoweringContext::new(&plain_rec, &entwine_prog, 6),
                &bad_mode_id_entwine,
            )
            .is_err()
        );
        let mut non_contig_entwine = entwine_ab.clone();
        non_contig_entwine.cost_schema = Some(json!({
            "entwine": {
                "mana": {"GENERIC": 2, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
                "mode_ids": ["mode_1", "mode_3"],
                "schema_version": 1
            }
        }));
        assert!(
            lower_spell_cost(
                &LoweringContext::new(&plain_rec, &entwine_prog, 6),
                &non_contig_entwine,
            )
            .is_err()
        );
        let mut extra_key_entwine = entwine_ab.clone();
        extra_key_entwine.cost_schema = Some(json!({
            "entwine": {
                "mana": {"GENERIC": 2, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
                "mode_ids": ["mode_1", "mode_2"],
                "schema_version": 1
            },
            "extra": {}
        }));
        assert!(
            lower_spell_cost(
                &LoweringContext::new(&plain_rec, &entwine_prog, 6),
                &extra_key_entwine,
            )
            .is_err()
        );
        let mut untrusted_entwine = entwine_ab.clone();
        untrusted_entwine.trust_level = "arbiter".to_string();
        assert!(
            lower_spell_cost(
                &LoweringContext::new(&plain_rec, &entwine_prog, 6),
                &untrusted_entwine,
            )
            .is_err()
        );

        let targeted_ab = AbilityIR {
            event: "cast.cost.modify".to_string(),
            active_zone: "battlefield".to_string(),
            handlers: vec![json!({
                "event": "cast.cost.modify",
                "handler_id": "modification.cast-cost.targeted-fixed.v1",
                "modifier": {"generic": 2, "schema_version": 1, "subject": "source"},
                "schema_version": 1
            })],
            ..AbilityIR::default()
        };
        let targeted_prog =
            base_program("oid", "Plain.", Some("{1}{U}"), vec![targeted_ab.clone()]);
        let targeted_err = lower_cost_modifier(
            &LoweringContext::new(&plain_rec, &targeted_prog, 6),
            &targeted_ab,
        )
        .expect_err("targeted-fixed must fail closed")
        .to_string();
        assert!(targeted_err.contains("carrier") || targeted_err.contains("capabilities"));
    }

    #[test]
    fn lowers_printed_x_prevention_shield_and_rejects_adjacent() {
        let rec = base_record(
            "f8d1fbec-6ec1-47fa-ba02-fcee906db0d7",
            "Prevent the next X damage that would be dealt to you this turn. Draw a card.",
            Some("{X}{W}"),
        );
        let shield_ab = AbilityIR {
            key: "f8d1fbec-6ec1-47fa-ba02-fcee906db0d7:spell:front".to_string(),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![
                "damage.prevention.persistent_amount".to_string(),
                "zone.draw.library_to_hand".to_string(),
            ],
            effects: vec![
                json!({
                    "amount": "$x",
                    "duration": "until_end_of_turn",
                    "mode": "amount",
                    "op": "create_damage_prevention_shield",
                    "source": "$source",
                    "subject": "$controller"
                }),
                json!({
                    "count": 1,
                    "op": "draw",
                    "player": "$controller",
                    "private": true
                }),
            ],
            ..AbilityIR::default()
        };
        let prog = base_program(
            "f8d1fbec-6ec1-47fa-ba02-fcee906db0d7",
            "Prevent the next X damage that would be dealt to you this turn. Draw a card.",
            Some("{X}{W}"),
            vec![shield_ab.clone()],
        );
        let spec = lower_spell_cost(&LoweringContext::new(&rec, &prog, 6), &shield_ab)
            .expect("valid $x prevention shield")
            .expect("expected CostSpec");
        assert_eq!(spec.x_units, 1);
        assert!(spec.objects.is_empty());
        assert!(spec.extended_mana.is_none());

        // Pre-v6 must remain rejected.
        assert!(lower_spell_cost(&LoweringContext::new(&rec, &prog, 5), &shield_ab).is_err());

        // Counter aftermath variant bound to $x (Temper shape) is now accepted.
        let aftermath_ab = AbilityIR {
            provenance: json!({"template_id": "damage-prevention-counter-aftermath-v1"}),
            effects: vec![json!({
                "aftermath": [{
                    "counter_name": "+1/+1",
                    "fixed_amount": 0,
                    "kind": "place_counters",
                    "per_prevented": 1,
                    "placing_player": "$controller",
                    "subject": "$target.0"
                }],
                "amount": "$x",
                "duration": "until_end_of_turn",
                "mode": "amount",
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$target.0"
            })],
            ..shield_ab.clone()
        };
        let aftermath_prog = base_program(
            "9cefff18-96b1-4090-93cc-1ca981a58fbd",
            "Prevent the next X damage.",
            Some("{X}{1}{W}"),
            vec![aftermath_ab.clone()],
        );
        let aftermath_spec = lower_spell_cost(
            &LoweringContext::new(&rec, &aftermath_prog, 6),
            &aftermath_ab,
        )
        .expect("valid $x counter aftermath prevention shield")
        .expect("expected CostSpec");
        assert_eq!(aftermath_spec.x_units, 1);

        // Malformed aftermath (non-counter kind) must remain rejected.
        let bad_aftermath_ab = AbilityIR {
            effects: vec![json!({
                "aftermath": [{
                    "fixed_amount": 0,
                    "kind": "gain_life",
                    "per_prevented": 1,
                    "player": "$controller"
                }],
                "amount": "$x",
                "duration": "until_end_of_turn",
                "mode": "amount",
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$target.0"
            })],
            ..aftermath_ab
        };
        let bad_aftermath_prog = base_program(
            "9cefff18-96b1-4090-93cc-1ca981a58fbd",
            "Prevent the next X damage.",
            Some("{X}{1}{W}"),
            vec![bad_aftermath_ab.clone()],
        );
        assert!(
            lower_spell_cost(
                &LoweringContext::new(&rec, &bad_aftermath_prog, 6),
                &bad_aftermath_ab
            )
            .is_err()
        );

        // Wildcard finite shield must remain rejected.
        let wildcard_ab = AbilityIR {
            effects: vec![json!({
                "amount": "$x",
                "duration": "until_end_of_turn",
                "mode": "amount",
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "*"
            })],
            ..shield_ab.clone()
        };
        let wildcard_prog = base_program(
            "f8d1fbec-6ec1-47fa-ba02-fcee906db0d7",
            "Prevent the next X damage.",
            Some("{X}{W}"),
            vec![wildcard_ab.clone()],
        );
        assert!(
            lower_spell_cost(
                &LoweringContext::new(&rec, &wildcard_prog, 6),
                &wildcard_ab
            )
            .is_err()
        );

        // Missing capability must remain rejected.
        let no_cap_ab = AbilityIR {
            capability_dependencies: vec!["zone.draw.library_to_hand".to_string()],
            ..shield_ab.clone()
        };
        let no_cap_prog = base_program(
            "f8d1fbec-6ec1-47fa-ba02-fcee906db0d7",
            "Prevent the next X damage.",
            Some("{X}{W}"),
            vec![no_cap_ab.clone()],
        );
        assert!(
            lower_spell_cost(&LoweringContext::new(&rec, &no_cap_prog, 6), &no_cap_ab).is_err()
        );

        // Non-$x amount without declared_effect_amount must remain rejected.
        let fixed_amt_ab = AbilityIR {
            effects: vec![json!({
                "amount": 3,
                "duration": "until_end_of_turn",
                "mode": "amount",
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$controller"
            })],
            ..shield_ab
        };
        let fixed_amt_prog = base_program(
            "f8d1fbec-6ec1-47fa-ba02-fcee906db0d7",
            "Prevent the next 3 damage.",
            Some("{X}{W}"),
            vec![fixed_amt_ab.clone()],
        );
        assert!(
            lower_spell_cost(
                &LoweringContext::new(&rec, &fixed_amt_prog, 6),
                &fixed_amt_ab
            )
            .is_err()
        );
    }

    #[test]
    fn printed_x_cost_and_mana_value_target_share_the_exact_comparison() {
        for (limit, capability) in [
            (json!({"schema_version":1,"comparison":"at_most","parameter":"x"}),
                "target.mana_value.announced_cast_x"),
            (json!({"schema_version":7,"comparison":"equal","parameter":"x","scope":"battlefield_creature"}),
                "target.mana_value.announced_cast_x_equal"),
        ] {
            let mut ability = AbilityIR {
                face_id: Some("front".into()), event: "resolve".into(), active_zone: "stack".into(),
                destination: Some("graveyard".into()), trust_level: "trusted".into(),
                capability_dependencies: vec![capability.into(), "target.revalidate_resolution".into()],
                target_schema: Some(json!({
                    "categories":["permanent"], "zones":["battlefield"], "count":1,
                    "types_any":["creature"], "announced_mana_value_limit":limit,
                })),
                ..AbilityIR::default()
            };
            let rec = base_record("bounded", "A bounded target.", Some("{X}{U}{U}"));
            let prog = base_program("bounded", "A bounded target.", Some("{X}{U}{U}"), vec![ability.clone()]);
            let ctx = LoweringContext::new(&rec, &prog, 6);
            assert_eq!(lower_spell_cost(&ctx, &ability).unwrap().unwrap().x_units, 1);
            let mut missing = ability.clone();
            missing.capability_dependencies.remove(0);
            assert!(lower_spell_cost(&ctx, &missing).is_err());
            ability.target_schema.as_mut().unwrap()["types_any"] = json!(["land"]);
            assert!(lower_spell_cost(&ctx, &ability).is_err());
        }
    }

    #[test]
    fn printed_x_binds_exact_nonland_and_bounded_own_graveyard_moves() {
        for (schema, effects, caps) in [
            (json!({
                "categories":["permanent"],"zones":["battlefield"],"types_none":["land"],"count":1,
                "announced_mana_value_limit":{"schema_version":5,"comparison":"equal","parameter":"x","scope":"nonland_permanent"}
            }), vec![json!({"op":"bounce","card":"$target.0"}),
                      json!({"op":"draw","player":"$controller","count":1,"private":true})],
                vec!["target.mana_value.announced_cast_x_equal", "target.revalidate_resolution"]),
            (json!({
                "categories":["card"],"zones":["graveyard"],"types_any":["creature"],"owner_relation":"you","count":1,
                "announced_mana_value_limit":{"schema_version":2,"comparison":"at_most","parameter":"x","scope":"own_graveyard_creature"}
            }), vec![json!({"op":"reanimate","card":"$target.0","controller":"$controller","tapped":false})],
                vec!["target.mana_value.announced_own_graveyard_x", "zone.reanimate.fixed_target"]),
        ] {
            let mut ability = AbilityIR {
                face_id: Some("front".into()), event: "resolve".into(), active_zone: "stack".into(),
                destination: Some("graveyard".into()), trust_level: "trusted".into(),
                capability_dependencies: caps.into_iter().map(str::to_owned).collect(),
                target_schema: Some(schema), effects, ..AbilityIR::default()
            };
            let record = base_record("bounded", "A paid-X movement.", Some("{X}{U}"));
            let program = base_program("bounded", "A paid-X movement.", Some("{X}{U}"), vec![ability.clone()]);
            let ctx = LoweringContext::new(&record, &program, 6);
            assert_eq!(lower_spell_cost(&ctx, &ability).unwrap().unwrap().x_units, 1);
            ability.effects[0]["card"] = json!("$source");
            assert!(lower_spell_cost(&ctx, &ability).is_err());
        }
    }

    #[test]
    fn announced_tap_target_count_is_independent_of_printed_x_units() {
        let mut ability = AbilityIR {
            event: "resolve".into(),
            active_zone: "stack".into(),
            destination: Some("graveyard".into()),
            trust_level: "trusted".into(),
            capability_dependencies: vec![
                "target.cardinality.mana_announced_x".into(),
                DECLARED_AMOUNT_CAPABILITY.into(),
                "permanent.tap.effect".into(),
                "resolution.effect.fixed_homogeneous_target_set".into(),
                "target.revalidate_resolution".into(),
            ],
            target_schema: Some(json!({
                "categories": ["permanent"], "zones": ["battlefield"], "types_any": ["creature"],
                "count_parameter": {"parameter": "x", "schema_version": 1, "selection": "exact"}
            })),
            effects: vec![json!({
                "op": "tap_targets", "announced_target_count": true, "cards": "$targets",
                "maximum_targets": {"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": 1}
            })],
            ..AbilityIR::default()
        };
        for (mana, units) in [("{X}{U}", 1), ("{X}{B}{B}", 1), ("{X}{X}{U}", 2)] {
            let rec = base_record("tap", "Tap X target creatures.", Some(mana));
            let prog = base_program("tap", "Tap X target creatures.", Some(mana), vec![ability.clone()]);
            let ctx = LoweringContext::new(&rec, &prog, 6);
            let cost = lower_spell_cost(&ctx, &ability).unwrap().unwrap();
            assert_eq!(cost.x_units, units);
        }
        ability.target_schema.as_mut().unwrap()["count_parameter"]["selection"] = json!("at_least");
        let rec = base_record("tap", "Tap X target creatures.", Some("{X}{U}"));
        let prog = base_program("tap", "Tap X target creatures.", Some("{X}{U}"), vec![ability.clone()]);
        assert!(lower_spell_cost(&LoweringContext::new(&rec, &prog, 6), &ability).is_err());
    }

    #[test]
    fn lowers_closed_printed_x_templates_and_rejects_unknown() {
        let base_spell = |template_id: &str, caps: Vec<&str>, effects: Vec<Value>| AbilityIR {
            key: "x-oid:spell:front".to_string(),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            effects,
            provenance: json!({"template_id": template_id}),
            ..AbilityIR::default()
        };

        let cases = vec![
            (
                "{X}{R}",
                base_spell(
                    "temporary-target-interaction-v1",
                    vec![],
                    vec![json!({
                        "op": "modify_stats_until_end_of_turn",
                        "card": "$target.0",
                        "power": "$X",
                        "toughness": 0
                    })],
                ),
            ),
            (
                "{X}{R}",
                base_spell(
                    "composed-spell-effect-sequence-v1",
                    vec![],
                    vec![
                        json!({
                            "op": "modify_stats_until_end_of_turn",
                            "card": "$target.0",
                            "power": "$x",
                            "toughness": 0
                        }),
                        json!({"op": "draw", "player": "$controller", "count": 1}),
                    ],
                ),
            ),
            (
                "{X}{R}",
                base_spell(
                    "red-suns-zenith-damage-exile-shuffle-v1",
                    vec!["spell.x_damage_any_target_die_exile_shuffle_self"],
                    vec![json!({
                        "op": "red_suns_zenith_damage_exile_shuffle",
                        "version": 1,
                        "player": "$controller"
                    })],
                ),
            ),
            (
                "{X}{W}",
                base_spell(
                    "divine-deflection-prevent-and-deal-v1",
                    vec!["spell.prevent_next_x_damage_deal_prevented_to_any_target"],
                    vec![json!({
                        "op": "divine_deflection_prevent_and_deal",
                        "version": 1,
                        "player": "$controller"
                    })],
                ),
            ),
            (
                "{X}{B}",
                base_spell(
                    "mill-drain-lilianas-indignation-v1",
                    vec!["spell.mill_x.target_player_loses_2_per_creature"],
                    vec![json!({
                        "op": "mill_x_target_player_loses_2_per_creature",
                        "player": "$controller"
                    })],
                ),
            ),
            (
                "{X}{R}{R}",
                base_spell(
                    "legendary-sorcery-announced-x-each-target-v1",
                    vec!["damage.batch.announced_x_each_target"],
                    vec![json!({
                        "op": "damage_fixed_set",
                        "source": "$source",
                        "spell_x_each_target_version": 1
                    })],
                ),
            ),
            (
                "{X}{U}{U}",
                base_spell(
                    "spent-mana-color-count-result-v1",
                    vec!["quantity_expression.spent_mana_color_count"],
                    vec![json!({
                        "op": "create_token",
                        "controller": "$controller",
                        "name": "Thopter Token",
                        "quantity": {
                            "kind": "scalar_effect_amount",
                            "origin": "cast_mana_color_count",
                            "coefficient": 1,
                            "schema_version": 6
                        }
                    })],
                ),
            ),
            (
                "{X}{G}{G}",
                base_spell(
                    "player-capped-reveal-until-lands-v3",
                    vec!["library.select.player_capped_announced_land_reveal"],
                    vec![json!({
                        "op": "reveal_until_library_selection",
                        "schema_version": 3,
                        "player": "$controller",
                        "stop_count": "$x"
                    })],
                ),
            ),
        ];

        for (mana_cost, ab) in cases {
            let rec = base_record("x-oid", "Printed X test spell.", Some(mana_cost));
            let prog = base_program(
                "x-oid",
                "Printed X test spell.",
                Some(mana_cost),
                vec![ab.clone()],
            );
            let spec = lower_spell_cost(&LoweringContext::new(&rec, &prog, 6), &ab)
                .unwrap_or_else(|e| panic!("expected {:?} to lower: {e}", ab.template_id()))
                .expect("expected CostSpec");
            assert_eq!(spec.x_units, 1);
            if ab.template_id() == Some("player-capped-reveal-until-lands-v3") {
                assert_eq!(
                    spec.x_limit,
                    Some(_np_rules_native::game::artifacts::cost::AnnouncedXLimit::PlayersInGame)
                );
            } else {
                assert_eq!(spec.x_limit, None);
            }
        }

        // Unknown template with modify_stats_until_end_of_turn binding $X must fail closed.
        let unknown_ab = base_spell(
            "unknown-x-template-v1",
            vec![],
            vec![json!({
                "op": "modify_stats_until_end_of_turn",
                "card": "$target.0",
                "power": "$X",
                "toughness": 0
            })],
        );
        let rec = base_record("x-oid", "Unknown X spell.", Some("{X}{R}"));
        let prog = base_program(
            "x-oid",
            "Unknown X spell.",
            Some("{X}{R}"),
            vec![unknown_ab.clone()],
        );
        assert!(lower_spell_cost(&LoweringContext::new(&rec, &prog, 6), &unknown_ab).is_err());

        // Known template without $X binding must fail closed.
        let unbound_ab = base_spell(
            "temporary-target-interaction-v1",
            vec![],
            vec![json!({
                "op": "modify_stats_until_end_of_turn",
                "card": "$target.0",
                "power": 3,
                "toughness": 0
            })],
        );
        let unbound_prog = base_program(
            "x-oid",
            "Fixed pump spell.",
            Some("{X}{R}"),
            vec![unbound_ab.clone()],
        );
        assert!(lower_spell_cost(&LoweringContext::new(&rec, &unbound_prog, 6), &unbound_ab).is_err());
    }

    #[test]
    fn death_wind_and_slice_from_the_shadows_lower_printed_x_units() {
        let spell = |template_id: &str, effects: Vec<Value>| AbilityIR {
            key: "x-oid:spell:front".to_string(),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            effects,
            provenance: json!({"template_id": template_id}),
            ..AbilityIR::default()
        };

        let positive_cases = vec![
            ("{X}{B}", json!("$neg_x"), json!("$neg_x")),
            (
                "{X}{B}",
                json!({"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": -1}),
                json!({"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": -1}),
            ),
            (
                "{X}{B}{B}",
                json!({"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": -1}),
                json!({"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": -1}),
            ),
            (
                "{X}{R}",
                json!({"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": 1}),
                json!(0),
            ),
            (
                "{X}{B}",
                json!({"kind": "cast_x_effect_amount", "schema_version": 2, "coefficient": -2}),
                json!({"kind": "cast_x_effect_amount", "schema_version": 2, "coefficient": -2}),
            ),
        ];

        for (mana_cost, power, toughness) in positive_cases {
            let ab = spell(
                "temporary-target-interaction-v1",
                vec![json!({
                    "op": "modify_stats_until_end_of_turn",
                    "card": "$target.0",
                    "power": power,
                    "toughness": toughness
                })],
            );
            let rec = base_record("x-oid", "Target creature gets -X/-X until end of turn.", Some(mana_cost));
            let prog = base_program(
                "x-oid",
                "Target creature gets -X/-X until end of turn.",
                Some(mana_cost),
                vec![ab.clone()],
            );
            let spec = lower_spell_cost(&LoweringContext::new(&rec, &prog, 6), &ab)
                .unwrap_or_else(|e| panic!("expected cast_x_effect_amount {mana_cost} to lower: {e}"))
                .expect("expected CostSpec");
            assert_eq!(spec.x_units, 1);
        }

        // Negative cases: malformed/unsupported cast_x_effect_amount shapes and unverified templates fail closed.
        let negative_amounts = vec![
            json!({"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": 0}),
            json!({"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": 2}),
            json!({"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": 1.0}),
            json!({"kind": "cast_x_effect_amount", "schema_version": 5, "coefficient": 1}),
            json!({"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": -1, "extra": true}),
            json!({"kind": "other_amount", "schema_version": 1, "coefficient": -1}),
            json!({"kind": "cast_x_effect_amount", "schema_version": 2, "coefficient": 1}),
        ];
        let rec = base_record("x-oid", "Target creature gets -X/-X until end of turn.", Some("{X}{B}"));
        for bad in negative_amounts {
            let ab = spell(
                "temporary-target-interaction-v1",
                vec![json!({
                    "op": "modify_stats_until_end_of_turn",
                    "card": "$target.0",
                    "power": bad.clone(),
                    "toughness": bad
                })],
            );
            let prog = base_program(
                "x-oid",
                "Target creature gets -X/-X until end of turn.",
                Some("{X}{B}"),
                vec![ab.clone()],
            );
            assert!(
                lower_spell_cost(&LoweringContext::new(&rec, &prog, 6), &ab).is_err(),
                "malformed cast_x_effect_amount must fail closed"
            );
        }

        // Unverified modal template (e.g. Timecrafting) remains fail-closed without adjust_time_counters.
        let modal_ab = spell(
            "fixed-choose-one-modal-a6fa77fde70b6044-v1",
            vec![json!({
                "op": "adjust_time_counters",
                "card": "$target.0",
                "direction": "remove",
                "amount": {"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": 1}
            })],
        );
        let modal_rec = base_record("x-oid", "Choose one.", Some("{X}{R}"));
        let modal_prog = base_program("x-oid", "Choose one.", Some("{X}{R}"), vec![modal_ab.clone()]);
        assert!(lower_spell_cost(&LoweringContext::new(&modal_rec, &modal_prog, 6), &modal_ab).is_err());

        // Prevention shields stay strictly on $x/$X and must not accept negative cast_x_effect_amount.
        let shield_ab = AbilityIR {
            key: "x-oid:spell:front".to_string(),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec!["damage.prevention.persistent_amount".to_string()],
            effects: vec![json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "duration": "until_end_of_turn",
                "mode": "amount",
                "subject": "$controller",
                "amount": {"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": -1}
            })],
            ..AbilityIR::default()
        };
        assert!(!has_bound_announced_x_prevention_shield(&shield_ab));

        // Prevention shields stay strictly on $x/$X and must not accept "$neg_x".
        let mut neg_x_shield = shield_ab;
        neg_x_shield.effects[0]["amount"] = json!("$neg_x");
        assert!(!has_bound_announced_x_prevention_shield(&neg_x_shield));
    }

    #[test]
    fn multikicker_distinct_targets_lower_printed_x_units() {
        let mk_handler = json!({
            "event": "cast.cost",
            "handler_id": MULTIKICKER_COST_HANDLER,
            "multikicker": {
                "instance_id": "front:multikicker:line:1",
                "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0},
                "schema_version": 1
            },
            "requires_complete_card_program": true,
            "schema_version": 1
        });
        let mk_static = AbilityIR {
            key: "mk-oid:static:front:n1".to_string(),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "cast.cost".to_string(),
            active_zone: "all".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec!["casting.multikicker.fixed_mana".to_string()],
            handlers: vec![mk_handler],
            ..AbilityIR::default()
        };
        let comet_ab = AbilityIR {
            key: "mk-oid:spell:front".to_string(),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![
                "casting.multikicker.fixed_mana".to_string(),
                "damage.batch.fixed_set".to_string(),
                "target.cardinality.multikicker_distinct".to_string(),
            ],
            target_schema: Some(json!({
                "categories": ["player", "permanent"],
                "multikicker_target_cost": {
                    "instance_id": "front:multikicker:line:1",
                    "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0},
                    "schema_version": 1
                },
                "predicate": "damageable",
                "zones": ["player", "battlefield"]
            })),
            effects: vec![json!({
                "op": "damage_fixed_set",
                "source": "$source",
                "multikicker_target_spell_version": 1
            })],
            provenance: json!({"template_id": "multikicker-distinct-targets-v1"}),
            ..AbilityIR::default()
        };
        let rec = base_record("mk-oid", "Comet Storm text.", Some("{X}{R}{R}"));
        let prog = base_program(
            "mk-oid",
            "Comet Storm text.",
            Some("{X}{R}{R}"),
            vec![comet_ab.clone(), mk_static.clone()],
        );
        let spec = lower_spell_cost(&LoweringContext::new(&rec, &prog, 6), &comet_ab)
            .expect("Comet Storm should lower CostSpec")
            .expect("expected CostSpec");
        assert_eq!(spec.x_units, 1);
        assert_eq!(spec.addons.len(), 1);

        let tajuru_ab = AbilityIR {
            capability_dependencies: vec![
                "casting.multikicker.fixed_mana".to_string(),
                "counter.producer.fixed_permanent_target_set_effect".to_string(),
                "target.cardinality.multikicker_distinct".to_string(),
            ],
            target_schema: Some(json!({
                "categories": ["permanent"],
                "multikicker_target_cost": {
                    "instance_id": "front:multikicker:line:1",
                    "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0},
                    "schema_version": 1
                },
                "types_any": ["creature"],
                "zones": ["battlefield"]
            })),
            effects: vec![json!({
                "op": "place_counters_on_targets",
                "source": "$source",
                "multikicker_target_spell_version": 1
            })],
            ..comet_ab.clone()
        };
        let t_rec = base_record("mk-oid", "Strength of the Tajuru text.", Some("{X}{G}{G}"));
        let t_prog = base_program(
            "mk-oid",
            "Strength of the Tajuru text.",
            Some("{X}{G}{G}"),
            vec![tajuru_ab.clone(), mk_static],
        );
        let t_spec = lower_spell_cost(&LoweringContext::new(&t_rec, &t_prog, 6), &tajuru_ab)
            .expect("Strength of the Tajuru should lower CostSpec")
            .expect("expected CostSpec");
        assert_eq!(t_spec.x_units, 1);
        assert_eq!(t_spec.addons.len(), 1);

        // Missing multikicker_target_cost fails closed.
        let mut bad_ab = comet_ab;
        bad_ab.target_schema = Some(json!({
            "categories": ["player", "permanent"],
            "predicate": "damageable",
            "zones": ["player", "battlefield"]
        }));
        let bad_prog = base_program("mk-oid", "Bad.", Some("{X}{R}{R}"), vec![bad_ab.clone()]);
        assert!(lower_spell_cost(&LoweringContext::new(&rec, &bad_prog, 6), &bad_ab).is_err());
    }

    #[test]
    fn lowers_batch7_repeatable_mode_spree_tiered_escalate_and_gift_costs() {
        let plain_rec = base_record("b7-oid", "Batch 7 spell.", Some("{1}{U}"));
        let spell_with_cost = |cost_schema: Value| AbilityIR {
            key: "b7-oid:spell:front".to_string(),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            cost_schema: Some(cost_schema),
            ..AbilityIR::default()
        };

        // repeatable_mode_choices (v1 confluence, v2 4-mode, v3 5-mode)
        let rep_ab = spell_with_cost(json!({
            "repeatable_mode_choices": {
                "count": 3,
                "mode_ids": ["mode_1", "mode_2", "mode_3", "mode_4"],
                "schema_version": 2
            }
        }));
        let rep_prog = base_program(
            "b7-oid",
            "Batch 7 spell.",
            Some("{1}{U}"),
            vec![rep_ab.clone()],
        );
        let rep_spec = lower_spell_cost(&LoweringContext::new(&plain_rec, &rep_prog, 6), &rep_ab)
            .expect("repeatable_mode_choices should lower")
            .expect("expected CostSpec");
        assert_eq!(
            rep_spec.repeatable_modes,
            Some(RepeatableModeSpec {
                count: 3,
                mode_ids: vec![ModeId(0), ModeId(1), ModeId(2), ModeId(3)],
            })
        );
        // Reject unknown field / bad schema_version
        let bad_rep_ab = spell_with_cost(json!({
            "repeatable_mode_choices": {
                "count": 3,
                "mode_ids": ["mode_1", "mode_2"],
                "schema_version": 99
            }
        }));
        let bad_rep_prog = base_program(
            "b7-oid",
            "Batch 7 spell.",
            Some("{1}{U}"),
            vec![bad_rep_ab.clone()],
        );
        assert!(
            lower_spell_cost(
                &LoweringContext::new(&plain_rec, &bad_rep_prog, 6),
                &bad_rep_ab
            )
            .is_err()
        );

        // spree -> ModeManaPriceSpec with max_modes = len
        let spree_ab = spell_with_cost(json!({
            "spree": {
                "mode_costs": {
                    "mode_1": {"GENERIC": 2, "W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0},
                    "mode_2": {"GENERIC": 1, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0}
                },
                "schema_version": 1
            }
        }));
        let spree_prog = base_program(
            "b7-oid",
            "Batch 7 spell.",
            Some("{1}{U}"),
            vec![spree_ab.clone()],
        );
        let spree_spec =
            lower_spell_cost(&LoweringContext::new(&plain_rec, &spree_prog, 6), &spree_ab)
                .expect("spree should lower")
                .expect("expected CostSpec");
        assert_eq!(
            spree_spec.mode_mana_prices,
            Some(ModeManaPriceSpec {
                mode_costs: vec![
                    ManaCost {
                        generic: 2,
                        colored: [0, 0, 1, 0, 0, 0],
                    },
                    ManaCost {
                        generic: 1,
                        colored: [0, 0, 0, 0, 0, 0],
                    },
                ],
                max_modes: 2,
            })
        );

        // tiered -> ModeManaPriceSpec with max_modes = 1
        let tiered_ab = spell_with_cost(json!({
            "tiered": {
                "mode_costs": {
                    "mode_1": {"GENERIC": 0, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
                    "mode_2": {"GENERIC": 3, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
                    "mode_3": {"GENERIC": 5, "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0}
                },
                "mode_labels": {
                    "mode_1": "Thunder",
                    "mode_2": "Thundara",
                    "mode_3": "Thundaga"
                },
                "schema_version": 2
            }
        }));
        let tiered_prog = base_program(
            "b7-oid",
            "Batch 7 spell.",
            Some("{1}{U}"),
            vec![tiered_ab.clone()],
        );
        let tiered_spec =
            lower_spell_cost(&LoweringContext::new(&plain_rec, &tiered_prog, 6), &tiered_ab)
                .expect("tiered should lower")
                .expect("expected CostSpec");
        assert_eq!(
            tiered_spec
                .mode_mana_prices
                .as_ref()
                .map(|p| (p.mode_costs.len(), p.max_modes)),
            Some((3, 1))
        );

        // escalate_mana / escalate_tap / escalate_discard
        let esc_mana_ab = spell_with_cost(json!({
            "escalate_mana": {
                "mana": {"GENERIC": 1, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
                "mode_ids": ["mode_1", "mode_2", "mode_3"],
                "schema_version": 1
            }
        }));
        let esc_mana_prog = base_program(
            "b7-oid",
            "Batch 7 spell.",
            Some("{1}{U}"),
            vec![esc_mana_ab.clone()],
        );
        let esc_mana_spec =
            lower_spell_cost(&LoweringContext::new(&plain_rec, &esc_mana_prog, 6), &esc_mana_ab)
                .expect("escalate_mana should lower")
                .expect("expected CostSpec");
        assert_eq!(
            esc_mana_spec.escalate,
            Some(EscalateCostSpec {
                kind: EscalateKind::Mana(ManaCost {
                    generic: 1,
                    colored: [0; 6],
                }),
                mode_count: 3,
            })
        );

        let esc_tap_ab = spell_with_cost(json!({
            "escalate_tap": {
                "mode_ids": ["mode_1", "mode_2", "mode_3"],
                "schema_version": 1
            }
        }));
        let esc_tap_prog = base_program(
            "b7-oid",
            "Batch 7 spell.",
            Some("{1}{U}"),
            vec![esc_tap_ab.clone()],
        );
        let esc_tap_spec =
            lower_spell_cost(&LoweringContext::new(&plain_rec, &esc_tap_prog, 6), &esc_tap_ab)
                .expect("escalate_tap should lower")
                .expect("expected CostSpec");
        assert_eq!(
            esc_tap_spec.escalate,
            Some(EscalateCostSpec {
                kind: EscalateKind::TapCreature,
                mode_count: 3,
            })
        );

        let esc_disc_ab = spell_with_cost(json!({
            "escalate_discard": {
                "mode_ids": ["mode_1", "mode_2", "mode_3"],
                "schema_version": 1
            }
        }));
        let esc_disc_prog = base_program(
            "b7-oid",
            "Batch 7 spell.",
            Some("{1}{U}"),
            vec![esc_disc_ab.clone()],
        );
        let esc_disc_spec =
            lower_spell_cost(&LoweringContext::new(&plain_rec, &esc_disc_prog, 6), &esc_disc_ab)
                .expect("escalate_discard should lower")
                .expect("expected CostSpec");
        assert_eq!(
            esc_disc_spec.escalate,
            Some(EscalateCostSpec {
                kind: EscalateKind::Discard,
                mode_count: 3,
            })
        );

        // Gift lossless carriers
        let gift_card_ab = spell_with_cost(json!({"gift_a_card": {"schema_version": 1}}));
        let gift_card_prog = base_program(
            "b7-oid",
            "Batch 7 spell.",
            Some("{1}{U}"),
            vec![gift_card_ab.clone()],
        );
        assert_eq!(
            lower_spell_cost(
                &LoweringContext::new(&plain_rec, &gift_card_prog, 6),
                &gift_card_ab
            )
            .expect("gift_a_card should lower")
            .expect("expected CostSpec")
            .gift,
            Some(GiftCostSpec {
                kind: GiftKind::Card,
            })
        );

        let gift_turn_ab = spell_with_cost(json!({"gift_an_extra_turn": {"schema_version": 1}}));
        let gift_turn_prog = base_program(
            "b7-oid",
            "Batch 7 spell.",
            Some("{1}{U}"),
            vec![gift_turn_ab.clone()],
        );
        assert_eq!(
            lower_spell_cost(
                &LoweringContext::new(&plain_rec, &gift_turn_prog, 6),
                &gift_turn_ab
            )
            .expect("gift_an_extra_turn should lower")
            .expect("expected CostSpec")
            .gift,
            Some(GiftCostSpec {
                kind: GiftKind::ExtraTurn,
            })
        );

        // Gift target-identical v2 (Parting Gust) lowers cleanly
        let same_target = json!({
            "categories": ["permanent"],
            "count": 1,
            "token": false,
            "types_any": ["creature"],
            "zones": ["battlefield"]
        });
        let mut gift_fish_v2_ab = spell_with_cost(json!({
            "gift_a_tapped_fish": {
                "promised": same_target,
                "schema_version": 2,
                "unpromised": same_target
            }
        }));
        gift_fish_v2_ab.target_schema = Some(same_target.clone());
        let gift_fish_v2_prog = base_program(
            "b7-oid",
            "Batch 7 spell.",
            Some("{1}{U}"),
            vec![gift_fish_v2_ab.clone()],
        );
        assert_eq!(
            lower_spell_cost(
                &LoweringContext::new(&plain_rec, &gift_fish_v2_prog, 6),
                &gift_fish_v2_ab
            )
            .expect("gift_a_tapped_fish v2 with identical targets should lower")
            .expect("expected CostSpec")
            .gift,
            Some(GiftCostSpec {
                kind: GiftKind::Fish,
            })
        );

        // Gift target-divergent v1 fails closed
        let gift_div_ab = spell_with_cost(json!({
            "gift_a_tapped_fish": {
                "promised": {"categories": ["permanent"], "count": 1, "types_none": ["land"], "zones": ["battlefield"]},
                "schema_version": 1,
                "unpromised": {"categories": ["permanent"], "count": 1, "types_any": ["creature"], "zones": ["battlefield"]}
            }
        }));
        let gift_div_prog = base_program(
            "b7-oid",
            "Batch 7 spell.",
            Some("{1}{U}"),
            vec![gift_div_ab.clone()],
        );
        assert!(
            lower_spell_cost(
                &LoweringContext::new(&plain_rec, &gift_div_prog, 6),
                &gift_div_ab
            )
            .is_err()
        );
    }

    #[test]
    fn two_zone_counts_and_independent_thresholds_preserve_distinct_units() {
        let rec = base_record("source", "Price.", Some("{5}"));
        let prog = base_program("source", "Price.", Some("{5}"), vec![]);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let ab = AbilityIR {
            event: "cast.cost.modify".into(), active_zone: "all".into(), trust_level: "trusted".into(),
            capability_dependencies: vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID.into()],
            ..Default::default()
        };
        let query = |zone:&str, kind:&str| json!({
            "scope":"controller_zone","schema_version":1,"query":{
                "zones":[zone],"types_all":[kind],"types_any":[],"subtypes_all":[],
                "colors_any":[],"colors_all":[],"controller":null,"owner":null,"tapped":null,
                "token":if zone == "graveyard" {json!(false)} else {Value::Null},
                "known_to_actor":null,"exclude_ref":null,"excluded_types":[],"keywords_all":[],
                "supertypes_all":[],"include_phased_out":false
            }
        });
        let term = |queries:Vec<Value>, threshold:bool| json!({
            "reduction":{"GENERIC":1},"schema_version":1,"metric":{
                "kind":if threshold {"fixed_public_threshold"} else {"object_count"},
                "color":null,"minimum":threshold.then_some(1),"maximum":null,"require_all":false,
                "turn_fact":null,"schema_version":1,"queries":queries
            }
        });
        let read = |terms:Vec<Value>| {
            let handler = json!({"schema_version":1,"event":"cast.cost.modify",
                "handler_id":"modification.cast-cost.self-public.v1","reduction":{"schema_version":1,"terms":terms}});
            lower_self_public_reduction(&ctx, &ab, handler.as_object().unwrap())
        };
        let exile = query("exile", "creature");
        let grave = query("graveyard", "creature");
        assert!(matches!(read(vec![term(vec![exile, grave.clone()],false)]).unwrap(),
            AbilityKind::CastCost { modifier: CastCostModifier { quantity:Some(QueryQuantity {
                domain:QueryDomain::Sum { .. }, .. }), .. } }));
        assert!(read(vec![term(vec![grave.clone(),grave],false)]).is_err());
        let first = term(vec![query("battlefield","artifact")],true);
        let second = term(vec![query("battlefield","enchantment")],true);
        assert!(matches!(read(vec![first.clone(),second]).unwrap(),
            AbilityKind::CastCost { modifier: CastCostModifier {
                rule:Some(CastPriceRule::IndependentThresholds { .. }), .. } }));
        assert!(read(vec![first.clone(), first]).is_err());
    }

    #[test]
    fn optional_life_color_lowering_binds_printed_face_and_exact_carrier() {
        let text = optional_life_color::printed_clause(ManaColor::Green).unwrap();
        let record = base_record("source", &text, Some("{G}"));
        let program = base_program("source", &text, Some("{G}"), vec![]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let ability = AbilityIR {
            event: FIXED_SPELL_COST_REDUCTION_EVENT.into(),
            active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            face_id: Some("front".into()),
            provenance: json!({"source_span":{"line":1}}),
            capability_dependencies: vec![
                "casting.additional_cost.fixed_life_payment".into(),
                "casting.cost.optional_life_colored_reduction".into(),
            ],
            handlers: vec![json!({
                "handler_id": optional_life_color::HANDLER,
                "schema_version": 1, "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "requires_complete_card_program": true,
                "cost":{"schema_version":1,"color":"G","life":2,"reduction":1}
            })],
            ..Default::default()
        };
        let check = |ability| lower_cost_modifier(&ctx.for_ability(ability).unwrap(), ability);
        assert!(matches!(check(&ability).unwrap(), Some(AbilityKind::CastCost { modifier })
            if modifier == CastCostModifier::optional_life_colored_reduction(ManaColor::Green)));
        for (field, value) in [("color", json!("R")), ("life", json!(1)), ("reduction", json!(2))] {
            let mut wrong = ability.clone();
            wrong.handlers[0]["cost"][field] = value;
            assert!(lower_cost_modifier(&ctx.for_ability(&wrong).unwrap(), &wrong).is_err());
        }
    }

    #[test]
    fn cast_price_origin_ordinal_and_colored_roles_are_closed() {
        let rec = base_record("source", "Price.", Some("{3}"));
        let prog = base_program("source", "Price.", Some("{3}"), vec![]);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let ab = AbilityIR {
            event: "cast.cost.modify".into(), active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            capability_dependencies: vec![FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID.into()],
            ..Default::default()
        };
        let mut raw = json!({
            "schema_version":2, "turn_relation":"any", "ordinal":"second",
            "affected_controller":"source_controller", "predicates_any":[{"types_all":["creature"]}],
            "cast_origin_zones":[], "excluded_cast_origin_zones":[], "mana_adjustment":{"GENERIC":-1},
            "minimum_mana_value":null, "maximum_mana_value":null, "multiplier":null
        });
        let read = |v:&Value| lower_typed_fixed_modifier(&ctx, &ab, v, 3, None);
        assert!(matches!(read(&raw).unwrap(), AbilityKind::CastCost { modifier: CastCostModifier {
            rule: Some(CastPriceRule::SecondSpell), .. } }));
        raw["cast_origin_zones"] = json!(["graveyard"]);
        assert!(read(&raw).is_err());
        raw["ordinal"] = json!("any");
        assert!(matches!(read(&raw).unwrap(), AbilityKind::CastCost { modifier: CastCostModifier {
            rule: Some(CastPriceRule::FromGraveyard), .. } }));
        raw["cast_origin_zones"] = json!(["library"]);
        assert!(read(&raw).is_err());
        raw["cast_origin_zones"] = json!([]);
        raw["mana_adjustment"] = json!({"B":-1,"R":-1});
        assert!(matches!(read(&raw).unwrap(), AbilityKind::CastCost { modifier: CastCostModifier {
            rule: Some(CastPriceRule::Colored { adjustment: [0,0,-1,-1,0] }), .. } }));
        raw["mana_adjustment"]["G"] = json!(-1);
        assert!(read(&raw).is_err());
    }

    #[test]
    fn targeted_tax_requires_closed_opponent_source_or_commander_scope() {
        let rec = base_record("tax", "Targeted tax.", Some("{3}{U}"));
        let make = |subject: &str, generic: i32| AbilityIR {
            event: "cast.cost.modify".into(),
            active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            capability_dependencies: vec![TARGETED_FIXED_GENERIC_CAPABILITY.into()],
            handlers: vec![json!({
                "event": "cast.cost.modify",
                "handler_id": additional::TARGETED_FIXED_COST_HANDLER_ID,
                "modifier": {"schema_version": 1, "subject": subject, "generic": generic},
                "schema_version": 1,
            })],
            ..AbilityIR::default()
        };
        let lower = |ab: &AbilityIR| {
            let prog = base_program("tax", "Targeted tax.", Some("{3}{U}"), vec![ab.clone()]);
            lower_cost_modifier(&LoweringContext::new(&rec, &prog, 6), ab)
        };
        for (subject, increase) in [("source", 2), ("controlled_commander", 3)] {
            let Some(AbilityKind::CastCost { modifier }) = lower(&make(subject, increase)).unwrap()
            else {
                panic!("expected targeted tax");
            };
            assert!(modifier.requires_v6());
            assert!(!modifier.applies_to_self);
            assert_eq!(modifier.affected_controller, AffectedSpellController::Opponents);
            assert_eq!(modifier.generic_increase, increase as u16);
            let target = modifier.target_condition.unwrap();
            assert_eq!(target.zones, vec![Zone::Battlefield]);
            assert_eq!(target.is_source, subject == "source");
            if subject == "controlled_commander" {
                assert_eq!(target.commander, Some(true));
                assert_eq!(target.controller, ControllerRelation::ContextController);
            }
        }
        for bad in [make("spell_target", 2), make("source", -1), make("source", 65536)] {
            assert!(lower(&bad).is_err());
        }
        let mut missing = make("source", 2);
        missing.capability_dependencies.clear();
        assert!(lower(&missing).is_err());
        let mut duplicate = make("source", 2);
        duplicate.handlers.push(duplicate.handlers[0].clone());
        assert!(lower(&duplicate).is_err());
        let mut wrong_zone = make("source", 2);
        wrong_zone.active_zone = "all".into();
        assert!(lower(&wrong_zone).is_err());
    }

    #[test]
    fn lowers_targeted_fixed_v2_and_rejects_unrepresented() {
        let rec = base_record("tf2-oid", "Targeted reduction spell.", Some("{3}{U}"));
        let mk_ab = |generic: i32, subject: &str, target_schema: Value| AbilityIR {
            event: "cast.cost.modify".to_string(),
            active_zone: "all".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![
                TARGETED_SELF_REDUCTION_CAPABILITY.to_string(),
                TARGETED_FIXED_GENERIC_CAPABILITY.to_string(),
            ],
            handlers: vec![json!({
                "event": "cast.cost.modify",
                "handler_id": "modification.cast-cost.targeted-fixed.v1",
                "modifier": {
                    "generic": generic,
                    "schema_version": 2,
                    "subject": subject,
                    "target_schema": target_schema,
                },
                "schema_version": 1,
            })],
            ..AbilityIR::default()
        };
        let lower_one = |ab: &AbilityIR| {
            let prog = base_program("tf2-oid", "Targeted reduction spell.", Some("{3}{U}"), vec![ab.clone()]);
            lower_cost_modifier(&LoweringContext::new(&rec, &prog, 6), ab)
        };

        // Battlefield tapped creature
        let tapped = mk_ab(
            -2,
            "spell_target",
            json!({
                "categories": ["permanent"],
                "count": 1,
                "state_predicate": {
                    "counter_name": null,
                    "entered_this_turn": false,
                    "minimum_counter_count": null,
                    "tapped": true,
                },
                "types_any": ["creature"],
                "zones": ["battlefield"],
            }),
        );
        let Some(AbilityKind::CastCost { modifier }) = lower_one(&tapped).expect("tapped v2") else {
            panic!("expected CastCost");
        };
        assert!(modifier.applies_to_self);
        assert_eq!(modifier.generic_reduction, 2);
        let tc = modifier.target_condition.expect("target_condition");
        assert_eq!(tc.zones, vec![Zone::Battlefield]);
        assert_eq!(tc.tapped, Some(true));
        assert_eq!(tc.types_any, vec![CardType::Creature]);

        let mut stack_discount = json!({
            "zones": ["stack"], "categories": ["spell", "ability"], "count": 1,
            "predicate": "stack_targets_controlled_power_seven_creature_v1", "source_exclusion": true,
        });
        assert!(lower_one(&mk_ab(-7, "spell_target", stack_discount.clone())).is_err());
        stack_discount["source_exclusion"] = json!(false);
        assert!(lower_one(&mk_ab(-7, "spell_target", stack_discount)).is_err());

        // Combat state: attacking_or_tapped
        let combat = mk_ab(
            -1,
            "spell_target",
            json!({
                "categories": ["permanent"],
                "combat_state": "attacking_or_tapped",
                "count": 1,
                "types_any": ["creature"],
                "zones": ["battlefield"],
            }),
        );
        let Some(AbilityKind::CastCost { modifier }) = lower_one(&combat).expect("combat v2") else {
            panic!("expected CastCost");
        };
        assert_eq!(
            modifier.target_condition.unwrap().combat_state,
            Some(CombatStateFilter::AttackingOrTapped)
        );

        // Damage history: was_dealt_damage
        let dmg = mk_ab(
            -3,
            "spell_target",
            json!({
                "categories": ["permanent"],
                "count": 1,
                "damage_history": {"kind": "was_dealt_damage"},
                "types_any": ["creature"],
                "zones": ["battlefield"],
            }),
        );
        let Some(AbilityKind::CastCost { modifier }) = lower_one(&dmg).expect("damage_history v2") else {
            panic!("expected CastCost");
        };
        assert_eq!(
            modifier.target_condition.unwrap().damage_history,
            Some(DamageHistoryFilter::WasDealtDamage)
        );

        // Exact mana value
        let mv = mk_ab(
            -2,
            "spell_target",
            json!({
                "categories": ["permanent"],
                "count": 1,
                "mana_value": 1,
                "zones": ["battlefield"],
            }),
        );
        let Some(AbilityKind::CastCost { modifier }) = lower_one(&mv).expect("mana_value v2") else {
            panic!("expected CastCost");
        };
        assert_eq!(
            modifier.target_condition.unwrap().mana_value,
            Some(ManaValueFilter::Equal(1))
        );

        // Controller relation + +1/+1 counter minimum
        let counter = mk_ab(
            -1,
            "spell_target",
            json!({
                "categories": ["permanent"],
                "controller_relation": "you",
                "count": 1,
                "state_predicate": {
                    "counter_name": "+1/+1",
                    "entered_this_turn": false,
                    "minimum_counter_count": 1,
                    "tapped": null,
                },
                "types_any": ["creature"],
                "zones": ["battlefield"],
            }),
        );
        let Some(AbilityKind::CastCost { modifier }) = lower_one(&counter).expect("counter v2") else {
            panic!("expected CastCost");
        };
        let tc = modifier.target_condition.unwrap();
        assert_eq!(tc.controller, ControllerRelation::ContextController);
        assert!(tc.state_predicate.is_some());

        // Stack + source_exclusion + colors_any
        let stack = mk_ab(
            -2,
            "spell_target",
            json!({
                "categories": ["spell"],
                "colors_any": ["U"],
                "count": 1,
                "source_exclusion": true,
                "zones": ["stack"],
            }),
        );
        let Some(AbilityKind::CastCost { modifier }) = lower_one(&stack).expect("stack v2") else {
            panic!("expected CastCost");
        };
        let tc = modifier.target_condition.unwrap();
        assert_eq!(tc.zones, vec![Zone::Stack]);
        assert!(tc.exclude_source);
        assert_eq!(tc.colors_any, vec![ManaColor::Blue]);

        // Graveyard + mana_value_max
        let gy = mk_ab(
            -3,
            "spell_target",
            json!({
                "categories": ["card"],
                "count": 1,
                "mana_value_max": 3,
                "types_any": ["creature"],
                "zones": ["graveyard"],
            }),
        );
        let Some(AbilityKind::CastCost { modifier }) = lower_one(&gy).expect("graveyard v2") else {
            panic!("expected CastCost");
        };
        let tc = modifier.target_condition.unwrap();
        assert_eq!(tc.zones, vec![Zone::Graveyard]);
        assert_eq!(tc.mana_value, Some(ManaValueFilter::AtMost(3)));

        // Token + keywords_all + supertypes_any
        let kw = mk_ab(
            -1,
            "spell_target",
            json!({
                "categories": ["permanent"],
                "count": 1,
                "keywords_all": ["flying"],
                "supertypes_any": ["legendary"],
                "token": true,
                "types_all": ["creature"],
                "zones": ["battlefield"],
            }),
        );
        let Some(AbilityKind::CastCost { modifier }) = lower_one(&kw).expect("kw v2") else {
            panic!("expected CastCost");
        };
        let tc = modifier.target_condition.unwrap();
        assert_eq!(tc.token, Some(true));
        assert_eq!(tc.keywords_all, vec![Keyword::Flying]);
        assert_eq!(tc.legendary, Some(true));
        assert!(tc.supertypes_all.is_empty());

        // Fail-closed: Not of This World named predicate + spell/ability categories
        let notw = mk_ab(
            -7,
            "spell_target",
            json!({
                "categories": ["spell", "ability"],
                "count": 1,
                "predicate": "stack_targets_controlled_power_seven_creature_v1",
                "source_exclusion": true,
                "zones": ["stack"],
            }),
        );
        assert!(lower_one(&notw).is_err());

        // Fail-closed: positive generic increase
        let inc = mk_ab(
            2,
            "spell_target",
            json!({"categories": ["permanent"], "count": 1, "zones": ["battlefield"]}),
        );
        assert!(lower_one(&inc).is_err());

        // Fail-closed: wrong subject
        let bad_subj = mk_ab(
            -2,
            "source",
            json!({"categories": ["permanent"], "count": 1, "zones": ["battlefield"]}),
        );
        assert!(lower_one(&bad_subj).is_err());

        // Fail-closed: multi-entry supertypes_any
        let multi_sup = mk_ab(
            -2,
            "spell_target",
            json!({
                "categories": ["permanent"],
                "count": 1,
                "supertypes_any": ["legendary", "snow"],
                "zones": ["battlefield"],
            }),
        );
        assert!(lower_one(&multi_sup).is_err());

        // Fail-closed: contradictory mana_value and mana_value_max
        let both_mv = mk_ab(
            -2,
            "spell_target",
            json!({
                "categories": ["permanent"],
                "count": 1,
                "mana_value": 1,
                "mana_value_max": 3,
                "zones": ["battlefield"],
            }),
        );
        assert!(lower_one(&both_mv).is_err());
    }

    #[test]
    fn lowers_wave4f_party_opponent_sum_mv_and_turn_facts_on_v6() {
        let rec = base_record("oid", "This spell costs less to cast.", Some("{6}{B}"));
        let prog = base_program(
            "oid",
            "This spell costs less to cast.",
            Some("{6}{B}"),
            Vec::new(),
        );
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);

        let mk_self_metric_ab = |metric: Value| AbilityIR {
            key: "oid:static:front:wave4f".to_string(),
            ability_id: "static:front:wave4f".to_string(),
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

        // 1. party_size (schema_version 2 counter envelope)
        let party_ab = mk_self_metric_ab(json!({
            "color": null,
            "counter_name": null,
            "kind": "party_size",
            "maximum": null,
            "minimum": null,
            "queries": [],
            "require_all": false,
            "schema_version": 2,
            "turn_fact": null
        }));
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &party_ab).expect("party_size v6")
        else {
            panic!("expected CastCost modifier");
        };
        let qty = modifier.quantity.expect("party_size quantity");
        assert_eq!(qty.domain, QueryDomain::PartySize);
        assert_eq!(qty.predicate, ObjectPredicate::default());
        assert_eq!(qty.reduction, QueryReduction::Count);
        assert!(lower_cost_modifier(&ctx_v5, &party_ab).is_err());

        // 2. opponent_count (schema_version 1 envelope)
        let opp_ab = mk_self_metric_ab(json!({
            "color": null,
            "kind": "opponent_count",
            "maximum": null,
            "minimum": null,
            "queries": [],
            "require_all": false,
            "schema_version": 1,
            "turn_fact": null
        }));
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &opp_ab).expect("opponent_count v6")
        else {
            panic!("expected CastCost modifier");
        };
        let qty = modifier.quantity.expect("opponent_count quantity");
        assert_eq!(qty.domain, QueryDomain::OpponentCount);
        assert_eq!(qty.predicate, ObjectPredicate::default());
        assert_eq!(qty.reduction, QueryReduction::Count);
        assert!(lower_cost_modifier(&ctx_v5, &opp_ab).is_err());

        // 3. total_mana_value (QueryReduction::SumManaValue)
        let tmv_ab = mk_self_metric_ab(json!({
            "color": null,
            "kind": "total_mana_value",
            "maximum": null,
            "minimum": null,
            "queries": [{
                "query": {
                    "colors_all": [],
                    "colors_any": [],
                    "controller": null,
                    "exclude_ref": null,
                    "excluded_types": ["creature"],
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
                    "zones": ["battlefield"]
                },
                "schema_version": 1,
                "scope": "controller_zone"
            }],
            "require_all": false,
            "schema_version": 1,
            "turn_fact": null
        }));
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &tmv_ab).expect("total_mana_value v6")
        else {
            panic!("expected CastCost modifier");
        };
        let qty = modifier.quantity.expect("total_mana_value quantity");
        assert_eq!(qty.domain, QueryDomain::Battlefield);
        assert_eq!(qty.reduction, QueryReduction::SumManaValue);
        assert_eq!(qty.predicate.types_all, vec![CardType::Artifact]);
        assert_eq!(qty.predicate.types_none, vec![CardType::Creature]);
        assert!(lower_cost_modifier(&ctx_v5, &tmv_ab).is_err());

        // 4. Newly wired turn_fact conditions
        let cast_is_ab = mk_self_metric_ab(json!({
            "color": null,
            "kind": "turn_fact",
            "maximum": null,
            "minimum": null,
            "queries": [],
            "require_all": false,
            "schema_version": 1,
            "turn_fact": "controller_cast_instant_or_sorcery"
        }));
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &cast_is_ab).expect("controller_cast_instant_or_sorcery")
        else {
            panic!("expected CastCost modifier");
        };
        assert_eq!(
            modifier.condition,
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

        let opp_two_ab = mk_self_metric_ab(json!({
            "color": null,
            "kind": "turn_fact",
            "maximum": null,
            "minimum": null,
            "queries": [],
            "require_all": false,
            "schema_version": 1,
            "turn_fact": "opponent_cast_two_spells"
        }));
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &opp_two_ab).expect("opponent_cast_two_spells")
        else {
            panic!("expected CastCost modifier");
        };
        assert_eq!(
            modifier.condition,
            Some(PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                        scope: ZoneScope::Opponent,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                minimum: 2,
            })
        );

        // 5. Newly wired turn_value metrics
        for (fact, expected_metric) in [
            (
                "controller_attacked_creature_count",
                TurnMetric::CreaturesAttacked {
                    scope: ZoneScope::Controller,
                },
            ),
            (
                "controller_discarded_count",
                TurnMetric::CardsDiscarded {
                    scope: ZoneScope::Controller,
                },
            ),
            (
                "controller_sacrificed_permanent_count",
                TurnMetric::PermanentsSacrificed {
                    scope: ZoneScope::Controller,
                    card_type: None,
                },
            ),
            (
                "creature_death_count",
                TurnMetric::CreaturesDied {
                    scope: ZoneScope::AllPlayers,
                },
            ),
        ] {
            let tv_ab = mk_self_metric_ab(json!({
                "color": null,
                "counter_name": null,
                "kind": "turn_value",
                "maximum": null,
                "minimum": null,
                "queries": [],
                "require_all": false,
                "schema_version": 2,
                "turn_fact": fact
            }));
            let Some(AbilityKind::CastCost { modifier }) =
                lower_cost_modifier(&ctx_v6, &tv_ab).expect(fact)
            else {
                panic!("expected CastCost modifier for {fact}");
            };
            let qty = modifier.quantity.expect("turn_value quantity");
            assert_eq!(qty.domain, QueryDomain::TurnHistory(expected_metric));
            assert_eq!(qty.reduction, QueryReduction::Count);
        }
    }

    #[test]
    fn splice_cast_cost_lowers_to_ability_kind_splice_and_rejects_mixed_handlers() {
        use _np_rules_native::game::artifacts::cost::SpliceQuality;

        let rec = base_record("oid-splice", "Add {R}{R}{R}. Splice onto Arcane {1}{R}.", Some("{1}{R}"));
        let prog = base_program("oid-splice", "Add {R}{R}{R}. Splice onto Arcane {1}{R}.", Some("{1}{R}"), vec![]);
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let handler = json!({
            "event": "cast.cost",
            "handler_id": splice::SPLICE_HANDLER_ID,
            "requires_complete_card_program": true,
            "schema_version": 1,
            "splice": {
                "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 1, "U": 0, "W": 0},
                "quality": "arcane",
                "schema_version": 1,
                "zone_change": null
            }
        });
        let ability = AbilityIR {
            key: "oid-splice:static:front:n2".to_string(),
            ability_id: "static:front:n2".to_string(),
            face_id: Some("front".to_string()),
            event: "cast.cost".to_string(),
            active_zone: "hand".to_string(),
            trust_level: "trusted".to_string(),
            handlers: vec![handler.clone()],
            ..AbilityIR::default()
        };
        let lowered = lower_cost_modifier(&ctx_v6, &ability)
            .expect("splice lowers cleanly")
            .expect("produces AbilityKind::Splice");
        match lowered {
            AbilityKind::Splice { spec } => {
                assert_eq!(spec.quality, SpliceQuality::Arcane);
                let mana = spec.mana.expect("mana splice cost");
                assert_eq!(mana.generic, 1);
                assert_eq!(mana.colored[3], 1);
            }
            other => panic!("expected AbilityKind::Splice, got {other:?}"),
        }

        let mixed = AbilityIR {
            handlers: vec![
                handler,
                json!({ "handler_id": "casting.cost.unexpected.v1" }),
            ],
            ..ability
        };
        assert!(lower_cost_modifier(&ctx_v6, &mixed).is_err());
    }

    #[test]
    fn self_reduction_counts_distinct_graveyard_instant_sorcery_mana_values() {
        let rec = base_record("distinct", "Reduction.", Some("{8}{U}{R}"));
        let prog = base_program("distinct", "Reduction.", Some("{8}{U}{R}"), vec![]);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ability = AbilityIR {
            event: "cast.cost.modify".into(),
            active_zone: "all".into(),
            trust_level: "trusted".into(),
            capability_dependencies: vec![
                "casting.cost.self_public_reduction".into(),
                PUBLIC_AGGREGATE_CAPABILITY.into(),
                "quantity_expression.distinct_public_characteristic_count".into(),
            ],
            handlers: vec![json!({
                "event": "cast.cost.modify",
                "handler_id": "modification.cast-cost.self-public.v1",
                "schema_version": 1,
                "reduction": {"schema_version": 1, "terms": [{
                    "schema_version": 1, "reduction": {"GENERIC": 2},
                    "metric": {
                        "schema_version": 3, "kind": "public_characteristic_aggregate",
                        "queries": [], "require_all": false, "turn_fact": null,
                        "minimum": null, "maximum": null, "counter_name": null, "color": null,
                        "aggregate": {
                            "schema_version": 2, "controller_relation": "source_controller",
                            "characteristic": "mana_value", "reduction": "distinct_count",
                            "query": {
                                "colors_all": [], "colors_any": [], "controller": null,
                                "exclude_ref": null, "excluded_types": [], "include_phased_out": false,
                                "keywords_all": [], "known_to_actor": null, "owner": null,
                                "subtypes_all": [], "supertypes_all": [], "tapped": null,
                                "token": false, "types_all": [], "types_any": ["instant", "sorcery"],
                                "zones": ["graveyard"]
                            }
                        }
                    }
                }]}
            })],
            ..AbilityIR::default()
        };
        let Some(AbilityKind::CastCost { modifier }) = lower_cost_modifier(&ctx, &ability).unwrap()
        else {
            panic!("expected self reduction");
        };
        assert_eq!(modifier.generic_reduction, 2);
        let quantity = modifier.quantity.unwrap();
        assert_eq!(quantity.domain, QueryDomain::Graveyard { scope: ZoneScope::Controller });
        assert_eq!(quantity.reduction, QueryReduction::DistinctManaValues);
        assert!(lower_cost_modifier(&LoweringContext::new(&rec, &prog, 5), &ability).is_err());
        let mut missing = ability.clone();
        missing.capability_dependencies.pop();
        assert!(lower_cost_modifier(&ctx, &missing).is_err());
        ability.handlers[0]["reduction"]["terms"][0]["metric"]["aggregate"]["query"]["zones"] =
            json!(["hand"]);
        assert!(lower_cost_modifier(&ctx, &ability).is_err());
    }

    #[test]
    fn self_public_reduction_lowers_distinct_name_count_and_attacking_controller() {
        let rec = base_record("oid-w9d-b085", "This spell costs {X} less to cast.", Some("{5}{G}"));
        let prog = base_program("oid-w9d-b085", "This spell costs {X} less to cast.", Some("{5}{G}"), vec![]);
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);

        let distinct_handler = json!({
            "event": "cast.cost.modify",
            "handler_id": "modification.cast-cost.self-public.v1",
            "reduction": {
                "schema_version": 1,
                "terms": [{
                    "metric": {
                        "color": null,
                        "counter_name": null,
                        "kind": "distinct_name_count",
                        "maximum": null,
                        "minimum": null,
                        "queries": [{
                            "query": {
                                "colors_all": [], "colors_any": [], "controller": null,
                                "exclude_ref": null, "excluded_types": [], "include_phased_out": false,
                                "keywords_all": [], "known_to_actor": null, "owner": null,
                                "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null,
                                "types_all": ["land"], "types_any": [], "zones": ["battlefield"]
                            },
                            "schema_version": 1,
                            "scope": "controller_zone"
                        }],
                        "require_all": false,
                        "schema_version": 2,
                        "turn_fact": null
                    },
                    "reduction": {"GENERIC": 1},
                    "schema_version": 1
                }]
            },
            "schema_version": 1
        });
        let distinct_ability = AbilityIR {
            key: "oid-w9d-b085:static:front:n1".to_string(),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "cast.cost.modify".to_string(),
            active_zone: "all".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec!["casting.cost.self_public_reduction".to_string()],
            handlers: vec![distinct_handler],
            ..AbilityIR::default()
        };
        let distinct_lowered = lower_cost_modifier(&ctx_v6, &distinct_ability)
            .expect("distinct_name_count lowers cleanly")
            .expect("produces CastCost");
        match distinct_lowered {
            AbilityKind::CastCost { modifier } => {
                assert!(modifier.applies_to_self);
                assert_eq!(modifier.generic_reduction, 1);
                let qty = modifier.quantity.expect("distinct_name_count quantity");
                assert_eq!(qty.domain, QueryDomain::Battlefield);
                assert_eq!(qty.reduction, QueryReduction::DistinctPublicNames);
                assert_eq!(qty.predicate.types_all, vec![CardType::Land]);
                assert_eq!(qty.predicate.controller, ControllerRelation::ContextController);
            }
            other => panic!("expected CastCost, got {other:?}"),
        }

        let attack_handler = json!({
            "event": "cast.cost.modify",
            "handler_id": "modification.cast-cost.self-public.v1",
            "reduction": {
                "schema_version": 1,
                "terms": [{
                    "metric": {
                        "color": null,
                        "counter_name": null,
                        "kind": "creature_attacking_controller",
                        "maximum": null,
                        "minimum": null,
                        "queries": [],
                        "require_all": false,
                        "schema_version": 4,
                        "turn_fact": null
                    },
                    "reduction": {"GENERIC": 2},
                    "schema_version": 1
                }]
            },
            "schema_version": 1
        });
        let attack_ability = AbilityIR {
            key: "oid-w9d-b085:static:front:n2".to_string(),
            ability_id: "static:front:n2".to_string(),
            face_id: Some("front".to_string()),
            event: "cast.cost.modify".to_string(),
            active_zone: "all".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![
                "casting.cost.self_attacking_controller".to_string(),
                "casting.cost.self_public_reduction".to_string(),
            ],
            handlers: vec![attack_handler],
            ..AbilityIR::default()
        };
        let attack_lowered = lower_cost_modifier(&ctx_v6, &attack_ability)
            .expect("creature_attacking_controller lowers cleanly")
            .expect("produces CastCost");
        match attack_lowered {
            AbilityKind::CastCost { modifier } => {
                assert!(modifier.applies_to_self);
                assert_eq!(modifier.generic_reduction, 2);
                assert!(modifier.quantity.is_none());
                let cond = modifier.condition.expect("attacking controller condition");
                match cond {
                    PublicCondition::QuantityAtLeast { quantity, minimum, .. } => {
                        assert_eq!(minimum, 1);
                        assert_eq!(quantity.domain, QueryDomain::Battlefield);
                        assert_eq!(quantity.reduction, QueryReduction::Count);
                        assert_eq!(quantity.predicate.types_all, vec![CardType::Creature]);
                        assert_eq!(quantity.predicate.combat_state, Some(CombatStateFilter::AttackingActor));
                    }
                    other => panic!("expected QuantityAtLeast, got {other:?}"),
                }
            }
            other => panic!("expected CastCost, got {other:?}"),
        }

        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        assert!(lower_cost_modifier(&ctx_v5, &distinct_ability).is_err());
        assert!(lower_cost_modifier(&ctx_v5, &attack_ability).is_err());
    }
}
