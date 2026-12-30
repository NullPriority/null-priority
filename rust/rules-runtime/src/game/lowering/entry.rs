//! Closed V3–V6 self-entry replacement and intrinsic card-form counter lowering.
//!
//! Faithfully mirrors `scripts/native_pack/entry.py` and `entry_extensions.py`
//! directly into `crate::game::artifacts::entry::EntryRule`.

use serde_json::{Map, Value};

use super::context::{
    LoweringContext, LoweringError, LoweringResult, allow_keys, exact_bool, exact_str, exact_u32,
    is_version_one, require_keys,
};
use super::input::AbilityIR;
use super::quantities::{lower_counter_kind, lower_public_query};
use crate::game::artifacts::cost::{KickerEntryCounterSpec, KickerEntryKeyword};
use crate::game::artifacts::entry::{BasicLandType, EntryRule, IntrinsicCounterType};
use crate::game::artifacts::instruction::CounterKind;
use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef, ObjectRead, QueryDomain};
use crate::game::artifacts::{AbilityKind, ManaCost};

const MAX_NATIVE_INT: u32 = i32::MAX as u32;
const MAX_DYNAMIC_COEFFICIENT: u32 = 10;
const MAX_DYNAMIC_OFFSET: u32 = 10;

const KICKED_ENTRY_HANDLER_ID: &str = "replacement.zone.kicked-entry.v1";
const KICKED_ENTRY_CAPABILITY_ID: &str = "replacement.kicker.fixed_entry";
const DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID: &str = "replacement.zone.dynamic-self-entry-counter.v1";
const DYNAMIC_SELF_ENTRY_CAPABILITY_ID: &str = "counter.producer.dynamic_self_entry";
const OPPONENT_DISCARD_ENTRY_HANDLER: &str = "replacement.zone.opponent-discard-entry.v1";
const OPPONENT_DISCARD_ENTRY_CAPABILITY: &str = "zone.change.opponent_discard_to_battlefield";
const OPPONENT_DISCARD_ENTRY_COUNTER_CAPABILITY: &str = "counter.producer.opponent_discard_entry";
const MADNESS_REPLACEMENT_HANDLER_ID: &str = "replacement.zone.madness-discard.v1";
const MADNESS_CAPABILITY_ID: &str = "casting.madness.fixed_mana";
const MADNESS_DISCARD_CAPABILITY_ID: &str = "zone.discard.typed_cause";
const DESTINATION_REPLACEMENT_CAPABILITY: &str = "zone.change.destination_replacement";
const REQUIRES_COMPLETE_CARD_PROGRAM_FIELD: &str = "requires_complete_card_program";

const ENTRY_STATE_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "source_relation",
    "subject",
    "condition",
    "instruction",
];
const SELF_ENTRY_COUNTER_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "rule_id",
    "counter_name",
    "amount",
    "optional",
];
const ENTRY_DESIGNATION_KEYS: &[&str] = &["handler_id", "schema_version", "event", "designation"];
const KICKED_ENTRY_KEYS: &[&str] = &["handler_id", "schema_version", "event", "entry"];
const KICKED_ENTRY_SPEC_KEYS: &[&str] = &["schema_version", "counter_amount", "keyword"];
const DYNAMIC_COUNTER_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "counter_name",
    "amount_spec",
    "rule_id",
];
const DYNAMIC_AMOUNT_KEYS: &[&str] = &[
    "value_source",
    "calculation",
    "coefficient",
    "offset",
    "minimum",
    "quantity",
];
const OPPONENT_DISCARD_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "entry_counters",
    REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
];
const MADNESS_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
    "madness",
];
const INTRINSIC_DESCRIPTOR_KEYS: &[&str] =
    &["kind", "counter_name", "amount", "required_type", "rule_id"];

const MANA_KEYS: &[(&str, usize)] = &[
    ("W", 0),
    ("U", 1),
    ("B", 2),
    ("R", 3),
    ("G", 4),
    ("C", 5),
];

fn has_exact_keys<'a>(
    value: &'a Value,
    keys: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let map = require_keys(value, keys, label)?;
    allow_keys(value, keys, label)?;
    Ok(map)
}

fn is_bounded_positive(value: u32) -> bool {
    (1..=MAX_NATIVE_INT).contains(&value)
}

fn require_capabilities(ability: &AbilityIR, required: &[&str], label: &str) -> LoweringResult<()> {
    for cap in required {
        if !ability.has_capability(cap) {
            return Err(LoweringError::native(format!(
                "{label} lacks required capability {cap:?}"
            )));
        }
    }
    Ok(())
}

fn zone_change_handler<'a>(ability: &'a AbilityIR, min_version: u16, schema_version: u16) -> Option<&'a Value> {
    if schema_version < min_version
        || ability.event != "zone.change"
        || ability.active_zone != "all"
        || !ability.effects.is_empty()
        || ability.event_condition.is_some()
        || ability.destination.is_some()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some()
        || !ability.has_coverage("current_ability_fragment_required")
        || ability.handlers.len() != 1
    {
        return None;
    }
    let handler = &ability.handlers[0];
    handler.is_object().then_some(handler)
}

fn parse_basic_land_type(name: &str) -> Option<BasicLandType> {
    match name {
        "plains" => Some(BasicLandType::Plains),
        "island" => Some(BasicLandType::Island),
        "swamp" => Some(BasicLandType::Swamp),
        "mountain" => Some(BasicLandType::Mountain),
        "forest" => Some(BasicLandType::Forest),
        _ => None,
    }
}

fn parse_kicker_entry_keyword(name: &str) -> LoweringResult<KickerEntryKeyword> {
    let normalized = name
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_ascii_lowercase();
    match normalized.as_str() {
        "flying" => Ok(KickerEntryKeyword::Flying),
        "first strike" => Ok(KickerEntryKeyword::FirstStrike),
        "haste" => Ok(KickerEntryKeyword::Haste),
        "trample" => Ok(KickerEntryKeyword::Trample),
        _ => Err(LoweringError::native(format!(
            "kicked-entry keyword {name:?} is not represented natively"
        ))),
    }
}

fn lower_entry_counter_kind(counter_name: &str, schema_version: u16) -> LoweringResult<CounterKind> {
    let counter = lower_counter_kind(counter_name, schema_version)?;
    // `entry_extensions.py` gates non-(+1/+1, page) fixed counters on entry rules to v6+.
    if counter == CounterKind::MinusOneMinusOne && schema_version < 6 {
        return Err(LoweringError::native(
            "counter kind `-1/-1` on self-entry requires schema-v6",
        ));
    }
    Ok(counter)
}

fn lower_entry_state(handler: &Value, schema_version: u16) -> LoweringResult<Option<EntryRule>> {
    let Ok(map) = has_exact_keys(handler, ENTRY_STATE_KEYS, "entry-state handler") else {
        return Ok(None);
    };
    if !is_version_one(&map["schema_version"])
        || map["event"].as_str() != Some("zone.change")
        || map["source_relation"].as_str() != Some("affected_object")
    {
        return Ok(None);
    }
    let Ok(condition) = has_exact_keys(
        &map["condition"],
        &["minimum_opponents", "controlled_basic_types_any"],
        "entry-state condition",
    ) else {
        return Ok(None);
    };
    if !condition["minimum_opponents"].is_null() {
        return Ok(None);
    }
    let Some(raw_types) = condition["controlled_basic_types_any"].as_array() else {
        return Ok(None);
    };
    let mut land_types = Vec::with_capacity(raw_types.len());
    for item in raw_types {
        let Some(name) = item.as_str() else {
            return Ok(None);
        };
        let Some(parsed) = parse_basic_land_type(name) else {
            return Ok(None);
        };
        land_types.push(parsed);
    }

    let Ok(instruction) = has_exact_keys(
        &map["instruction"],
        &["tapped", "optional_life"],
        "entry-state instruction",
    ) else {
        return Ok(None);
    };
    if instruction["tapped"].as_bool() != Some(true) {
        return Ok(None);
    }
    let Some(payment_u64) = instruction["optional_life"].as_u64() else {
        return Ok(None);
    };
    let Ok(payment) = u32::try_from(payment_u64) else {
        return Ok(None);
    };

    let Ok(subject) = has_exact_keys(&map["subject"], &["types_all"], "entry-state subject") else {
        return Ok(None);
    };
    let Some(subject_types) = subject["types_all"].as_array() else {
        return Ok(None);
    };

    if subject_types.is_empty() && land_types.is_empty() && payment == 0 {
        return Ok(Some(EntryRule::Tapped));
    }
    if schema_version < 5
        || subject_types.len() != 1
        || subject_types[0].as_str() != Some("land")
    {
        return Ok(None);
    }
    if land_types.is_empty() && is_bounded_positive(payment) {
        return Ok(Some(EntryRule::TappedUnlessLifePaid { amount: payment }));
    }
    if payment == 0 && land_types.len() == 2 && land_types[0] != land_types[1] {
        return Ok(Some(EntryRule::TappedUnlessControlledBasicType {
            basic_land_types: [land_types[0], land_types[1]],
        }));
    }
    Ok(None)
}

fn lower_fixed_self_entry_counter(
    handler: &Value,
    schema_version: u16,
) -> LoweringResult<Option<EntryRule>> {
    let Ok(map) = has_exact_keys(handler, SELF_ENTRY_COUNTER_KEYS, "self-entry counter") else {
        return Ok(None);
    };
    if !is_version_one(&map["schema_version"])
        || map["event"].as_str() != Some("zone.change")
        || map["rule_id"].as_str() != Some("614.1c")
        || map["optional"].as_bool() != Some(false)
    {
        return Ok(None);
    }
    let Some(amount_u64) = map["amount"].as_u64() else {
        return Ok(None);
    };
    let Ok(amount) = u32::try_from(amount_u64) else {
        return Ok(None);
    };
    if !is_bounded_positive(amount) {
        return Ok(None);
    }
    let Some(counter_name) = map["counter_name"].as_str() else {
        return Ok(None);
    };
    if counter_name == "+1/+1" {
        return Ok(Some(EntryRule::PlusOneCounters { amount }));
    }
    let Ok(counter) = lower_entry_counter_kind(counter_name, schema_version) else {
        return Ok(None);
    };
    Ok(Some(EntryRule::Counters { counter, amount }))
}

fn lower_entry_designation(handler: &Value, schema_version: u16) -> Option<EntryRule> {
    if schema_version < 5 {
        return None;
    }
    let map = has_exact_keys(handler, ENTRY_DESIGNATION_KEYS, "entry designation").ok()?;
    if is_version_one(&map["schema_version"])
        && map["event"].as_str() == Some("zone.change")
        && map["designation"].as_str() == Some("color")
    {
        Some(EntryRule::ChooseColor)
    } else {
        None
    }
}

fn lower_kicked_entry(ability: &AbilityIR, handler: &Value) -> LoweringResult<EntryRule> {
    require_capabilities(
        ability,
        &[KICKED_ENTRY_CAPABILITY_ID],
        "kicked entry replacement",
    )?;
    let map = has_exact_keys(handler, KICKED_ENTRY_KEYS, "kicked-entry handler")?;
    if !is_version_one(&map["schema_version"]) || map["event"].as_str() != Some("zone.change") {
        return Err(LoweringError::native(
            "invalid kicked-entry handler version or event",
        ));
    }
    let entry_map = has_exact_keys(&map["entry"], KICKED_ENTRY_SPEC_KEYS, "kicked-entry spec")?;
    if !is_version_one(&entry_map["schema_version"]) {
        return Err(LoweringError::native(
            "unsupported kicked-entry spec schema_version",
        ));
    }
    let counter_amount = exact_u32(&entry_map["counter_amount"], "kicked-entry counter_amount")?;
    if !is_bounded_positive(counter_amount) {
        return Err(LoweringError::native(
            "kicked-entry counter amount must be positive and bounded",
        ));
    }
    let keyword = if entry_map["keyword"].is_null() {
        None
    } else {
        let raw = exact_str(&entry_map["keyword"], "kicked-entry keyword")?;
        Some(parse_kicker_entry_keyword(raw)?)
    };
    let spec = KickerEntryCounterSpec {
        counter_amount,
        keyword,
    };
    spec.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(EntryRule::IfKickedCounters { spec })
}

fn lower_dynamic_self_entry_counter(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<EntryRule> {
    ctx.require_version(6, "dynamic self-entry counter")?;
    require_capabilities(
        ability,
        &[DYNAMIC_SELF_ENTRY_CAPABILITY_ID],
        "dynamic self-entry counter",
    )?;
    let map = handler.as_object().ok_or_else(|| {
        LoweringError::native("dynamic self-entry counter handler must be an object")
    })?;
    if map.contains_key(REQUIRES_COMPLETE_CARD_PROGRAM_FIELD) {
        if !exact_bool(
            &map[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD],
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
        )? {
            return Err(LoweringError::native(
                "complete-card entry-counter admission must be true",
            ));
        }
        let mut allowed = DYNAMIC_COUNTER_KEYS.to_vec();
        allowed.push(REQUIRES_COMPLETE_CARD_PROGRAM_FIELD);
        require_keys(handler, &allowed, "dynamic self-entry counter")?;
        allow_keys(handler, &allowed, "dynamic self-entry counter")?;
    } else {
        has_exact_keys(handler, DYNAMIC_COUNTER_KEYS, "dynamic self-entry counter")?;
    }
    if !is_version_one(&map["schema_version"]) || map["event"].as_str() != Some("zone.change") {
        return Err(LoweringError::native(
            "invalid dynamic self-entry counter version or event",
        ));
    }
    let rule_id = exact_str(&map["rule_id"], "dynamic self-entry rule_id")?;
    if rule_id != "614.1c" {
        return Err(LoweringError::native(format!(
            "unsupported dynamic self-entry counter rule {rule_id:?}"
        )));
    }
    let counter_name = exact_str(&map["counter_name"], "dynamic self-entry counter_name")?;
    let counter = lower_entry_counter_kind(counter_name, ctx.schema_version)?;

    let spec_obj = map["amount_spec"].as_object().ok_or_else(|| {
        LoweringError::native("dynamic self-entry amount_spec must be an object")
    })?;
    if let Some(mana_color) = spec_obj.get("mana_color") {
        if !mana_color.is_null() {
            return Err(LoweringError::native(
                "paid-color dynamic self-entry amounts are not represented natively",
            ));
        }
        let mut allowed = DYNAMIC_AMOUNT_KEYS.to_vec();
        allowed.push("mana_color");
        require_keys(&map["amount_spec"], &allowed, "dynamic amount_spec")?;
        allow_keys(&map["amount_spec"], &allowed, "dynamic amount_spec")?;
    } else {
        has_exact_keys(&map["amount_spec"], DYNAMIC_AMOUNT_KEYS, "dynamic amount_spec")?;
    }

    let calculation = exact_str(&spec_obj["calculation"], "dynamic counter calculation")?;
    if calculation != "multiply" {
        return Err(LoweringError::native(format!(
            "unsupported dynamic self-entry counter calculation {calculation:?}"
        )));
    }
    if !spec_obj["minimum"].is_null() {
        return Err(LoweringError::native(
            "multiplying dynamic entry counter amounts take no minimum",
        ));
    }
    let coefficient = exact_u32(&spec_obj["coefficient"], "dynamic counter coefficient")?;
    let offset = exact_u32(&spec_obj["offset"], "dynamic counter offset")?;
    if !(1..=MAX_DYNAMIC_COEFFICIENT).contains(&coefficient) || offset > MAX_DYNAMIC_OFFSET {
        return Err(LoweringError::native(
            "dynamic entry counter coefficient or offset is out of bounds",
        ));
    }

    let value_source = exact_str(&spec_obj["value_source"], "dynamic counter value_source")?;
    let amount = match value_source {
        "cast_x" => {
            if !spec_obj["quantity"].is_null() {
                return Err(LoweringError::native(
                    "cast_x dynamic entry counter cannot carry a quantity",
                ));
            }
            AmountExpr::Captured(BoundAmountRef::AnnouncedX)
        }
        "public_query" => {
            if spec_obj["quantity"].is_null() {
                return Err(LoweringError::native(
                    "public_query dynamic entry counter requires a quantity",
                ));
            }
            let quantity = lower_public_query(&spec_obj["quantity"], ctx.schema_version)?;
            if quantity.domain != QueryDomain::Battlefield || quantity.predicate.power.is_some() {
                return Err(LoweringError::native(
                    "dynamic self-entry public query requires an earlier battlefield count",
                ));
            }
            AmountExpr::PublicQuery {
                quantity,
                read: ObjectRead::Current,
            }
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported dynamic self-entry counter source {other:?}"
            )));
        }
    };

    let rule = EntryRule::DynamicCounters {
        counter,
        amount,
        coefficient,
        offset,
    };
    rule.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(rule)
}

fn lower_opponent_discard_entry(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<EntryRule> {
    ctx.require_version(6, "opponent-discard entry replacement")?;
    let map = has_exact_keys(handler, OPPONENT_DISCARD_KEYS, "opponent-discard entry")?;
    if !is_version_one(&map["schema_version"])
        || map["event"].as_str() != Some("zone.change")
        || !exact_bool(
            &map[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD],
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
        )?
    {
        return Err(LoweringError::native(
            "invalid opponent-discard entry descriptor",
        ));
    }
    let entry_counters = exact_u32(&map["entry_counters"], "opponent-discard entry_counters")?;
    if !matches!(entry_counters, 0 | 2) {
        return Err(LoweringError::native(
            "opponent-discard entry accepts only 0 or 2 +1/+1 counters",
        ));
    }
    require_capabilities(
        ability,
        &[OPPONENT_DISCARD_ENTRY_CAPABILITY, DESTINATION_REPLACEMENT_CAPABILITY],
        "opponent-discard entry replacement",
    )?;
    if entry_counters != 0 {
        require_capabilities(
            ability,
            &[OPPONENT_DISCARD_ENTRY_COUNTER_CAPABILITY],
            "opponent-discard entry replacement",
        )?;
    }
    Ok(EntryRule::OpponentDiscardToBattlefield { entry_counters })
}

fn parse_mana_vector(value: &Value, label: &str) -> LoweringResult<ManaCost> {
    let expected = ["GENERIC", "W", "U", "B", "R", "G", "C"];
    let map = has_exact_keys(value, &expected, label)?;
    let generic_u32 = exact_u32(&map["GENERIC"], label)?;
    let generic = u16::try_from(generic_u32)
        .map_err(|_| LoweringError::native(format!("{label} generic mana exceeds u16 range")))?;
    let mut colored = [0u16; 6];
    for &(key, idx) in MANA_KEYS {
        let count_u32 = exact_u32(&map[key], label)?;
        colored[idx] = u16::try_from(count_u32).map_err(|_| {
            LoweringError::native(format!("{label} {key} mana exceeds u16 range"))
        })?;
    }
    if generic == 0 && colored == [0; 6] {
        return Err(LoweringError::native(format!(
            "{label} requires a positive mana cost"
        )));
    }
    Ok(ManaCost { generic, colored })
}

fn lower_madness_discard(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<EntryRule> {
    ctx.require_version(6, "madness discard replacement")?;
    require_capabilities(
        ability,
        &[
            MADNESS_CAPABILITY_ID,
            MADNESS_DISCARD_CAPABILITY_ID,
            DESTINATION_REPLACEMENT_CAPABILITY,
        ],
        "madness discard replacement",
    )?;
    let map = has_exact_keys(handler, MADNESS_KEYS, "madness discard handler")?;
    if !is_version_one(&map["schema_version"])
        || map["event"].as_str() != Some("zone.change")
        || !exact_bool(
            &map[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD],
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
        )?
    {
        return Err(LoweringError::native(
            "invalid madness discard replacement descriptor",
        ));
    }
    let spec = map["madness"].as_object().ok_or_else(|| {
        LoweringError::native("madness discard descriptor must be an object")
    })?;
    if spec.get("kind").and_then(Value::as_str) != Some("madness") {
        return Err(LoweringError::native(
            "madness discard handler requires a madness lifecycle",
        ));
    }
    if spec
        .get("additional_costs")
        .and_then(Value::as_array)
        .is_some_and(|costs| !costs.is_empty())
    {
        return Err(LoweringError::native(
            "only ordinary fixed-mana Madness is representable natively",
        ));
    }
    let mana_val = spec.get("mana_cost").ok_or_else(|| {
        LoweringError::native("only ordinary fixed-mana Madness is representable natively")
    })?;
    if mana_val.is_null() {
        return Err(LoweringError::native(
            "only ordinary fixed-mana Madness is representable natively",
        ));
    }
    let mana = parse_mana_vector(mana_val, "madness mana_cost")?;
    Ok(EntryRule::MadnessDiscard { mana })
}

/// Lower a closed V3–V6 `zone.change` self-entry replacement ability into `AbilityKind::Entry`.
pub fn lower_entry(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(handler) = zone_change_handler(ability, 3, ctx.schema_version) else {
        return Ok(None);
    };
    let Some(handler_id) = handler.get("handler_id").and_then(Value::as_str) else {
        return Ok(None);
    };

    let rule = match handler_id {
        "replacement.zone.entry-state.v1" => lower_entry_state(handler, ctx.schema_version)?,
        "replacement.zone.self-entry-counter.v1" => {
            lower_fixed_self_entry_counter(handler, ctx.schema_version)?
        }
        "replacement.zone.entry-designation.v1" => {
            lower_entry_designation(handler, ctx.schema_version)
        }
        _ if ctx.schema_version < 6 => None,
        KICKED_ENTRY_HANDLER_ID => Some(lower_kicked_entry(ability, handler)?),
        DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID => {
            Some(lower_dynamic_self_entry_counter(ctx, ability, handler)?)
        }
        OPPONENT_DISCARD_ENTRY_HANDLER => {
            Some(lower_opponent_discard_entry(ctx, ability, handler)?)
        }
        MADNESS_REPLACEMENT_HANDLER_ID => Some(lower_madness_discard(ctx, ability, handler)?),
        _ => None,
    };

    Ok(rule.map(|rule| AbilityKind::Entry { rule }))
}

/// Lower a V6 `intrinsic_entry` card-form counter declaration (Planeswalker loyalty,
/// Battle defense, Saga lore, or untyped/keyword intrinsic entry counters).
pub fn lower_intrinsic_entry(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 6 || ability.event != "intrinsic_entry" {
        return Ok(None);
    }
    if ability.active_zone != "all"
        || !ability.effects.is_empty()
        || !ability.handlers.is_empty()
        || ability.destination.is_some()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some()
        || !ability.has_coverage("intrinsic_entry_counter")
    {
        return Err(LoweringError::native(
            "intrinsic entry counter lacks its closed card-form envelope",
        ));
    }
    let event_condition = ability.event_condition.as_ref().ok_or_else(|| {
        LoweringError::native("intrinsic entry counter lacks its closed card-form envelope")
    })?;
    let cond_map = has_exact_keys(
        event_condition,
        &["card_form_rule"],
        "intrinsic entry event_condition",
    )?;
    let descriptor_value = &cond_map["card_form_rule"];
    let descriptor = has_exact_keys(
        descriptor_value,
        INTRINSIC_DESCRIPTOR_KEYS,
        "intrinsic entry card_form_rule",
    )?;
    if exact_str(&descriptor["kind"], "intrinsic entry kind")? != "intrinsic_entry_counter"
        || ability.provenance.get("card_form_descriptor") != Some(descriptor_value)
    {
        return Err(LoweringError::native(
            "intrinsic entry counter disagrees with its card-form descriptor",
        ));
    }

    let amount = exact_u32(&descriptor["amount"], "intrinsic entry amount")?;
    let rule_id = exact_str(&descriptor["rule_id"], "intrinsic entry rule_id")?;
    if amount > MAX_NATIVE_INT || rule_id.trim().is_empty() {
        return Err(LoweringError::native(
            "intrinsic entry counter has invalid amount or rule identity",
        ));
    }
    let counter_name = exact_str(&descriptor["counter_name"], "intrinsic entry counter_name")?;
    let counter = lower_counter_kind(counter_name, ctx.schema_version)?;

    let rule = if descriptor["required_type"].is_null() {
        if amount == 0 {
            return Err(LoweringError::native(
                "keyword/untyped intrinsic entry counter amount must be positive",
            ));
        }
        require_capabilities(
            ability,
            &["counter.producer.intrinsic_entry"],
            "intrinsic entry counter",
        )?;
        EntryRule::IntrinsicCounter {
            counter,
            amount,
            required_type: None,
        }
    } else {
        let req_name = exact_str(&descriptor["required_type"], "intrinsic entry required_type")?;
        let (required_type, expected_counter, expected_rule, required_caps): (
            IntrinsicCounterType,
            &str,
            &str,
            &[&str],
        ) = match req_name {
            "planeswalker" => (
                IntrinsicCounterType::Planeswalker,
                "loyalty",
                "306.5b",
                &["counter.producer.intrinsic_entry"],
            ),
            "battle" => (
                IntrinsicCounterType::Battle,
                "defense",
                "310.4b",
                &["counter.producer.intrinsic_entry"],
            ),
            "saga" => (
                IntrinsicCounterType::Saga,
                "lore",
                "714.3a",
                &[
                    "counter.producer.saga_lore",
                    "state_based.saga_final_chapter",
                ],
            ),
            _ => {
                return Err(LoweringError::native(format!(
                    "unsupported intrinsic entry required type {req_name:?}"
                )));
            }
        };
        if counter_name != expected_counter || rule_id != expected_rule {
            return Err(LoweringError::native(format!(
                "intrinsic entry counter disagrees with CR {expected_rule} contract"
            )));
        }
        if required_type == IntrinsicCounterType::Saga && amount != 1 {
            return Err(LoweringError::native(
                "Saga intrinsic lore entry counter must equal 1 (CR 714.3a)",
            ));
        }
        require_capabilities(ability, required_caps, "intrinsic entry counter")?;
        EntryRule::IntrinsicCounter {
            counter,
            amount,
            required_type: Some(required_type),
        }
    };

    rule.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(AbilityKind::Entry { rule }))
}
