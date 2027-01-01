//! Keyword, ability, type, color, base P/T, and subtype-characteristics lowering
//! (`grant_keyword*`, `grant_ability*`, `change_type`, `set_color`, `set_base_pt`)
//! extracted from `w9_damage_modifiers`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::entry::BasicLandType;
use _np_rules_native::game::artifacts::instruction::{BasicLandTypeTargetSet, Operation};
use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use _np_rules_native::game::artifacts::{CardType, Keyword, ManaColor, TokenDefinition};
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{
    err, exact_i32, keyword_from_name, req_field,
    require_exact_instruction_fields as require_exact_keys, str_field, LoweringContext,
    LoweringResult,
};
use crate::lowering::input::AbilityIR;
use crate::lowering::instructions::damage_life::scoped_damage::req_array;
use crate::lowering::instructions::modifiers_keywords::stat_changes::{
    build_modifier, req_str, require_ability,
};
use crate::lowering::predicates::lower_object_predicate_ext;
use crate::lowering::quantities::lower_modifier_keywords;

fn parse_single_keyword(name: &str, schema_version: u16) -> LoweringResult<Keyword> {
    let kw = keyword_from_name(name)
        .ok_or_else(|| err(format!("unsupported modifier keyword `{name}`")))?;
    if schema_version < 6 && kw.requires_v6() {
        return Err(err(format!("keyword `{name}` requires schema version 6+")));
    }
    if schema_version < 4 && kw == Keyword::Shroud {
        return Err(err("keyword `Shroud` requires schema version 4+"));
    }
    Ok(kw)
}

/// Parse a closed V6+ `characteristics` object containing Layer 4/5/6/7b overrides into
/// `Operation::ModifySourceCharacteristics`, `Operation::ModifyTargetCharacteristics`, or
/// `Operation::ModifySelectionCharacteristics`.
///
/// Returns `Ok(None)` when `characteristics` contains only keyword/metadata fields (or any
/// unknown override field) so callers preserve existing behavior unchanged.
pub(crate) fn try_lower_characteristics_override_v6(
    ctx: &LoweringContext<'_>,
    ab: &AbilityIR,
    map: &Map<String, Value>,
    char_val: &Value,
    targets: &[TargetRequirement],
    card: Option<&str>,
) -> LoweringResult<Option<Operation>> {
    let Some(char_obj) = char_val.as_object() else {
        return Ok(None);
    };
    const ALLOWED_CHAR_KEYS: &[&str] = &[
        "base_power",
        "base_toughness",
        "card_types",
        "colors",
        "creature_subtypes",
        "keywords",
        "remove_all_abilities",
        "retain_creature_subtypes",
        "retain_types",
        "schema_version",
    ];
    if char_obj
        .keys()
        .any(|k| !ALLOWED_CHAR_KEYS.contains(&k.as_str()))
    {
        return Ok(None);
    }
    let has_override = char_obj
        .get("base_power")
        .is_some_and(|v| !v.is_null())
        || char_obj
            .get("base_toughness")
            .is_some_and(|v| !v.is_null())
        || char_obj
            .get("card_types")
            .is_some_and(|v| !v.is_null())
        || char_obj.get("colors").is_some_and(|v| !v.is_null())
        || char_obj
            .get("creature_subtypes")
            .is_some_and(|v| !v.is_null())
        || char_obj
            .get("remove_all_abilities")
            .and_then(Value::as_bool)
            == Some(true);
    if !has_override {
        return Ok(None);
    }
    if ctx.schema_version < 6 {
        return Err(err(
            "source modifier `characteristics` overrides require schema version 6+",
        ));
    }
    let base_power = match char_obj.get("base_power") {
        None | Some(Value::Null) => None,
        Some(v) => Some(exact_i32(v, "characteristics.base_power")?),
    };
    let base_toughness = match char_obj.get("base_toughness") {
        None | Some(Value::Null) => None,
        Some(v) => Some(exact_i32(v, "characteristics.base_toughness")?),
    };
    if base_power.is_some() != base_toughness.is_some() {
        return Err(err(
            "source modifier `characteristics` requires `base_power` and `base_toughness` together",
        ));
    }
    let card_types = match char_obj.get("card_types") {
        None | Some(Value::Null) => None,
        Some(v) => {
            let arr = v
                .as_array()
                .ok_or_else(|| err("characteristics.card_types must be an array"))?;
            let mut out = Vec::with_capacity(arr.len());
            for item in arr {
                let raw = item
                    .as_str()
                    .ok_or_else(|| err("characteristics.card_types entry must be a string"))?;
                let ty = crate::lowering::predicates::parse_card_type(raw)?;
                if out.contains(&ty) {
                    return Err(err("characteristics.card_types contains duplicate entry"));
                }
                out.push(ty);
            }
            if out.is_empty() {
                return Err(err("characteristics.card_types must not be empty"));
            }
            Some(out)
        }
    };
    let colors = match char_obj.get("colors") {
        None | Some(Value::Null) => None,
        Some(v) => {
            let arr = v
                .as_array()
                .ok_or_else(|| err("characteristics.colors must be an array"))?;
            let mut out = Vec::with_capacity(arr.len());
            for item in arr {
                let raw = item
                    .as_str()
                    .ok_or_else(|| err("characteristics.colors entry must be a string"))?;
                let col = crate::lowering::predicates::parse_color(raw)?;
                if col == ManaColor::Colorless || out.contains(&col) {
                    return Err(err(
                        "characteristics.colors requires unique non-colorless colors",
                    ));
                }
                out.push(col);
            }
            Some(out)
        }
    };
    let subtypes = match char_obj.get("creature_subtypes") {
        None | Some(Value::Null) => None,
        Some(v) => {
            let arr = v
                .as_array()
                .ok_or_else(|| err("characteristics.creature_subtypes must be an array"))?;
            let mut out = Vec::with_capacity(arr.len());
            for item in arr {
                let raw = item.as_str().ok_or_else(|| {
                    err("characteristics.creature_subtypes entry must be a string")
                })?;
                let norm = normalize_subtype_lower(raw, "characteristics.creature_subtypes")?;
                if out.contains(&norm) {
                    return Err(err(
                        "characteristics.creature_subtypes contains duplicate entry",
                    ));
                }
                out.push(norm);
            }
            Some(out)
        }
    };
    let keywords = match char_obj.get("keywords") {
        None | Some(Value::Null) => Vec::new(),
        Some(v) => lower_modifier_keywords(v, ctx.schema_version)?,
    };
    let retain_types = match char_obj.get("retain_types") {
        None | Some(Value::Null) => false,
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("characteristics.retain_types must be a boolean"))?,
    };
    let retain_creature_subtypes = match char_obj.get("retain_creature_subtypes") {
        None | Some(Value::Null) => false,
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("characteristics.retain_creature_subtypes must be a boolean"))?,
    };
    let remove_all_abilities = match char_obj.get("remove_all_abilities") {
        None | Some(Value::Null) => false,
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("characteristics.remove_all_abilities must be a boolean"))?,
    };

    let op = match card {
        None => {
            let Some(pred_val) = map.get("predicate") else {
                return Ok(None);
            };
            if !targets.is_empty() {
                return Err(err(
                    "selection characteristics modifier cannot carry target slots",
                ));
            }
            let predicate = lower_object_predicate_ext(
                pred_val,
                Some(&[Zone::Battlefield]),
                None,
                None,
                ctx.schema_version,
                true,
                true,
                true,
            )?;
            Operation::ModifySelectionCharacteristics {
                predicate,
                target_player: None,
                until_controller_next_turn: false,
                base_power,
                base_toughness,
                card_types,
                colors,
                subtypes,
                keywords,
                retain_types,
                retain_creature_subtypes,
                remove_all_abilities,
            }
        }
        Some("$source.zone_object" | "$source") => {
            if !targets.is_empty() {
                return Err(err("source modifier cannot carry unsupported targets"));
            }
            let source_zone_ok = ab.active_zone == "battlefield" || ab.event == "activate";
            if !source_zone_ok || ab.event == "resolve" {
                return Err(err(
                    "source characteristics modifier requires a battlefield non-resolve ability or V6 activation",
                ));
            }
            Operation::ModifySourceCharacteristics {
                base_power,
                base_toughness,
                card_types,
                colors,
                subtypes,
                keywords,
                retain_types,
                retain_creature_subtypes,
                remove_all_abilities,
                persistent: false,
            }
        }
        Some("$target.0") => {
            if targets.is_empty() {
                return Err(err(
                    "target modifier requires `$target.0` and at least one target slot",
                ));
            }
            if map.get("exclude_source").and_then(Value::as_bool) == Some(true) {
                return Err(err(
                    "target modifier with `exclude_source: true` requires source-exclusion semantics preserved on target_schema",
                ));
            }
            if map.get("printed_only").and_then(Value::as_bool) == Some(true) {
                return Err(err(
                    "target modifier with `printed_only: true` requires a printed-only modifier flag on Modifier",
                ));
            }
            Operation::ModifyTargetCharacteristics {
                until_controller_next_turn: false,
                target: 0,
                derived_base: None,
                persistent: false,
                base_power,
                base_toughness,
                card_types,
                colors,
                subtypes,
                keywords,
                retain_types,
                retain_creature_subtypes,
                remove_all_abilities,
            }
        }
        Some(other) => {
            return Err(err(format!("unsupported modifier `card` binding `{other}`")));
        }
    };
    op.validate().map_err(|e| err(e.detail))?;
    Ok(Some(op))
}

/// Inspect a `characteristics` override payload and extract keywords only when no
/// layer 4/5/6-removal/7b override is set; otherwise fail closed with the exact gap field.
pub(crate) fn extract_characteristics_keywords_only(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<Vec<Keyword>> {
    let obj = raw
        .as_object()
        .ok_or_else(|| err("source modifier `characteristics` must be an object"))?;
    for (field, val) in obj {
        if matches!(
            field.as_str(),
            "keywords" | "retain_creature_subtypes" | "retain_types" | "schema_version"
        ) {
            continue;
        }
        if field == "remove_all_abilities" {
            if val.as_bool() == Some(true) {
                return Err(err(
                    "source modifier characteristics field `remove_all_abilities` requires an extended Modifier override primitive",
                ));
            }
            continue;
        }
        if !val.is_null() {
            return Err(err(format!(
                "source modifier characteristics field `{field}` requires an extended Modifier override primitive"
            )));
        }
    }
    match obj.get("keywords") {
        Some(v) if !v.is_null() => lower_modifier_keywords(v, schema_version),
        _ => Ok(Vec::new()),
    }
}

fn normalize_subtype_lower(raw: &str, label: &str) -> LoweringResult<String> {
    let trimmed = raw.trim();
    if trimmed.is_empty() {
        return Err(err(format!("{label} must not be empty")));
    }
    Ok(trimmed
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_lowercase())
}

/// Closed V6 handler for `apply_source_characteristics_until_end_of_turn` with
/// `card: "$target.0"`, `schema_version: 12`, and `characteristics` containing a
/// single non-empty creature `subtype` plus optional `keywords` / `schema_version`.
/// Returns `Ok(None)` when `characteristics` does not contain a `subtype` field so
/// callers preserve existing behavior unchanged.
pub(crate) fn try_lower_target_subtype_characteristics_v6(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    let Some(char_val) = map.get("characteristics") else {
        return Ok(None);
    };
    let Some(char_obj) = char_val.as_object() else {
        return Ok(None);
    };
    if !char_obj.contains_key("subtype") {
        return Ok(None);
    }
    if ctx.schema_version < 6 {
        return Err(err(
            "apply_source_characteristics_until_end_of_turn with `characteristics.subtype` requires schema version 6+",
        ));
    }
    if str_field(map, "op") != Some("apply_source_characteristics_until_end_of_turn") {
        return Err(err(
            "`characteristics.subtype` is only supported on `apply_source_characteristics_until_end_of_turn`",
        ));
    }
    if str_field(map, "card") != Some("$target.0") {
        return Err(err(
            "apply_source_characteristics_until_end_of_turn with `characteristics.subtype` requires `card: \"$target.0\"`",
        ));
    }
    if map.get("schema_version").and_then(Value::as_u64) != Some(12) {
        return Err(err(
            "apply_source_characteristics_until_end_of_turn with `characteristics.subtype` requires `schema_version: 12`",
        ));
    }
    if targets.len() != 1 || !crate::lowering::targets::is_creature_target_list(targets) {
        return Err(err(
            "apply_source_characteristics_until_end_of_turn with `characteristics.subtype` requires exactly one battlefield creature target",
        ));
    }
    for key in map.keys() {
        if !matches!(
            key.as_str(),
            "op" | "card" | "characteristics" | "schema_version" | "duration" | "ability_fragments"
        ) {
            return Err(err(format!(
                "apply_source_characteristics_until_end_of_turn with `characteristics.subtype` has unsupported field `{key}`"
            )));
        }
    }
    if let Some(dur) = map.get("duration") {
        if !matches!(dur.as_str(), Some("end_of_turn" | "until_end_of_turn")) {
            return Err(err(
                "source modifier `duration` must be `end_of_turn` or `until_end_of_turn`",
            ));
        }
    }
    if let Some(frags) = map.get("ability_fragments") {
        if !frags.is_null() && !frags.as_array().is_some_and(Vec::is_empty) {
            return Err(err(
                "source modifier field `ability_fragments` requires an extended Modifier override primitive",
            ));
        }
    }
    for key in char_obj.keys() {
        if !matches!(key.as_str(), "keywords" | "subtype" | "schema_version") {
            return Err(err(format!(
                "source modifier characteristics field `{key}` requires an extended Modifier override primitive"
            )));
        }
    }
    let raw_subtype = char_obj
        .get("subtype")
        .and_then(Value::as_str)
        .ok_or_else(|| {
            err("source modifier `characteristics.subtype` must be a non-empty string")
        })?;
    let normalized_subtype = normalize_subtype_lower(raw_subtype, "characteristics.subtype")?;
    let keywords = match char_obj.get("keywords") {
        Some(v) if !v.is_null() => lower_modifier_keywords(v, ctx.schema_version)?,
        _ => Vec::new(),
    };
    let modifier = build_modifier(0, 0, keywords)?;
    Ok(Some(Operation::ModifyTargetSubtypes {
        target: 0,
        subtypes: vec![normalized_subtype],
        modifier: (!modifier.is_empty()).then_some(modifier),
    }))
}

/// Closed V6+ handler for single `card_type` and single `basic_type` nested
/// `characteristics` payloads on `apply_source_characteristics_until_end_of_turn`.
///
/// - `card_type` with `duration: "until_end_of_turn"` (or omitted) and zero P/T
///   delta on `$target.0` lowers losslessly to `Operation::ModifyTargetCharacteristics`
///   with `retain_types: true` (additive card type until end of turn).
/// - `card_type` with `duration: "zone_object"`, nonzero P/T delta, or
///   replacement (`$source.zone_object` / `retain_types: false`) validates its
///   closed field set and fails closed with an exact capability diagnostic.
/// - The fixed basic land type form uses the singleton target route. No
///   player choice is opened for a fixed setting.
///
/// Returns `Ok(None)` when `characteristics` contains neither `card_type` nor
/// `basic_type` so callers preserve existing behavior unchanged.
pub(crate) fn try_lower_single_type_characteristics_v6(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    char_val: &Value,
    targets: &[TargetRequirement],
    card: &str,
) -> LoweringResult<Option<Operation>> {
    let Some(char_obj) = char_val.as_object() else {
        return Ok(None);
    };
    let has_card_type = char_obj.contains_key("card_type");
    let has_basic_type = char_obj.contains_key("basic_type");
    if !has_card_type && !has_basic_type {
        return Ok(None);
    }
    if has_card_type && has_basic_type {
        return Err(err(
            "source modifier `characteristics` cannot specify both `card_type` and `basic_type`",
        ));
    }
    if ctx.schema_version < 6 {
        return Err(err(
            "source modifier `characteristics` type overrides require schema version 6+",
        ));
    }
    if has_basic_type {
        const ALLOWED_BASIC_KEYS: &[&str] = &[
            "basic_type",
            "controller_relation",
            "duration",
            "retain_other_land_types",
            "schema_version",
        ];
        for key in char_obj.keys() {
            if !ALLOWED_BASIC_KEYS.contains(&key.as_str()) {
                return Err(err(format!(
                    "source modifier `characteristics` basic land override has unexpected field `{key}`"
                )));
            }
        }
        let raw_basic = char_obj
            .get("basic_type")
            .and_then(Value::as_str)
            .ok_or_else(|| err("characteristics.basic_type must be a non-empty string"))?;
        let basic_type = raw_basic.trim().to_ascii_lowercase();
        if !matches!(
            basic_type.as_str(),
            "plains" | "island" | "swamp" | "mountain" | "forest"
        ) {
            return Err(err(format!(
                "characteristics.basic_type `{raw_basic}` must be one of plains, island, swamp, mountain, forest"
            )));
        }
        if let Some(rel_val) = char_obj.get("controller_relation") {
            let rel = rel_val
                .as_str()
                .ok_or_else(|| err("characteristics.controller_relation must be a string"))?;
            if !matches!(rel, "any" | "opponent") {
                return Err(err(format!(
                    "unsupported characteristics.controller_relation `{rel}`"
                )));
            }
        }
        let duration = match char_obj.get("duration") {
            None | Some(Value::Null) => "until_end_of_turn",
            Some(v) => v
                .as_str()
                .ok_or_else(|| err("characteristics.duration must be a string"))?,
        };
        if !matches!(
            duration,
            "until_end_of_turn"
                | "end_of_turn"
                | "zone_object"
                | "until_source_leaves"
                | "until_source_battlefield_exit"
                | "until_recipient_controller_untap"
        ) {
            return Err(err(format!(
                "unsupported characteristics.duration `{duration}` for basic land override"
            )));
        }
        let retain_other = match char_obj.get("retain_other_land_types") {
            None | Some(Value::Null) => false,
            Some(v) => v
                .as_bool()
                .ok_or_else(|| err("characteristics.retain_other_land_types must be a boolean"))?,
        };
        if card != "$target.0" {
            return Err(err(format!(
                "basic land type override requires `card: \"$target.0\"`, got `{card}`"
            )));
        }
        if targets.is_empty() {
            return Err(err(
                "basic land type override requires at least one declared battlefield target",
            ));
        }
        if map.len() == 4
            && str_field(map, "op") == Some("apply_source_characteristics_until_end_of_turn")
            && str_field(map, "card") == Some("$target.0")
            && map.get("schema_version").and_then(Value::as_u64) == Some(24)
            && map.get("characteristics") == Some(char_val)
            && char_obj.len() == 4
            && str_field(char_obj, "controller_relation") == Some("any")
            && str_field(char_obj, "duration") == Some("until_end_of_turn")
            && char_obj.get("retain_other_land_types") == Some(&Value::Bool(false))
            && raw_basic == "island"
            && targets.len() == 1
            && target_slot_is_battlefield_land(targets, false)
            && ctx.current_ability.is_some_and(|a| a.event == "activate" && a.active_zone == "battlefield")
            && ctx.has_capability("continuous.basic_land_type.fixed_setting")
            && ctx.has_capability("continuous.resolution.fixed_target_basic_land_type")
            && ctx.has_capability("target.revalidate_resolution")
        {
            return Ok(Some(Operation::ChooseBasicLandType {
                choices: vec![BasicLandType::Island],
                targets: BasicLandTypeTargetSet::Target0,
            }));
        }
        return Err(err(format!(
            "target basic land type override (`{basic_type}`, duration `{duration}`, retain_other_land_types={retain_other}) requires CR 305.7 land-subtype replacement and duration support on TimedModifier"
        )));
    }

    // Single `card_type` shape (schema v18/v20).
    const ALLOWED_CARD_TYPE_KEYS: &[&str] = &[
        "card_type",
        "duration",
        "power",
        "retain_types",
        "schema_version",
        "toughness",
    ];
    for key in char_obj.keys() {
        if !ALLOWED_CARD_TYPE_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "source modifier `characteristics` card_type override has unexpected field `{key}`"
            )));
        }
    }
    let raw_type = char_obj
        .get("card_type")
        .and_then(Value::as_str)
        .ok_or_else(|| err("characteristics.card_type must be a non-empty string"))?;
    let card_type = crate::lowering::predicates::parse_card_type(raw_type)?;
    let duration = match char_obj.get("duration") {
        None | Some(Value::Null) => "until_end_of_turn",
        Some(v) => v
            .as_str()
            .ok_or_else(|| err("characteristics.duration must be a string"))?,
    };
    if !matches!(duration, "until_end_of_turn" | "end_of_turn" | "zone_object") {
        return Err(err(format!(
            "unsupported characteristics.duration `{duration}` for single card_type override"
        )));
    }
    let power = match char_obj.get("power") {
        None | Some(Value::Null) => 0,
        Some(v) => exact_i32(v, "characteristics.power")?,
    };
    let toughness = match char_obj.get("toughness") {
        None | Some(Value::Null) => 0,
        Some(v) => exact_i32(v, "characteristics.toughness")?,
    };
    let retain_types = match char_obj.get("retain_types") {
        None | Some(Value::Null) => card == "$target.0",
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("characteristics.retain_types must be a boolean"))?,
    };
    if card == "$target.0" {
        if targets.is_empty() {
            return Err(err(
                "target card_type override requires at least one declared battlefield target",
            ));
        }
        let is_battlefield_target = match targets.first() {
            Some(
                TargetRequirement::Creature
                | TargetRequirement::CreatureOrPlaneswalker
                | TargetRequirement::Planeswalker
                | TargetRequirement::Battle,
            ) => true,
            Some(TargetRequirement::Object { predicate }) => {
                predicate.zones == [Zone::Battlefield]
            }
            Some(TargetRequirement::ObjectAlternatives { predicates }) => {
                !predicates.is_empty()
                    && predicates
                        .iter()
                        .all(|predicate| predicate.zones == [Zone::Battlefield])
            }
            _ => false,
        };
        if !is_battlefield_target {
            return Err(err(
                "target card_type override requires a battlefield permanent target",
            ));
        }
        if map.get("exclude_source").and_then(Value::as_bool) == Some(true) {
            return Err(err(
                "target card_type override with `exclude_source: true` requires source-exclusion semantics",
            ));
        }
        if map.get("printed_only").and_then(Value::as_bool) == Some(true) {
            return Err(err(
                "target card_type override with `printed_only: true` requires printed-only semantics",
            ));
        }
        if power != 0 || toughness != 0 {
            return Err(err(
                "single `card_type` modifier with nonzero power/toughness delta requires combined stat+type support on ModifyTargetCharacteristics",
            ));
        }
        if duration == "zone_object"
            && !(targets.len() == 1 && ctx.has_capability("target.revalidate_resolution")
                && ctx.has_capability("continuous.resolution.fixed_target_card_type_addition")
                && ctx.current_ability.is_some_and(|a| a.event == "activate" && a.active_zone == "battlefield")
                && map.len() == 4 && str_field(map, "card") == Some("$target.0")
                && str_field(map, "op") == Some("apply_source_characteristics_until_end_of_turn")
                && map.get("schema_version").and_then(Value::as_u64) == Some(20)
                && map.get("characteristics") == Some(&serde_json::json!({
                    "card_type":"Artifact", "duration":"zone_object", "power":0, "toughness":0
                })))
        {
            return Err(err("zone_object addition requires the exact persistent artifact activation"));
        }
        if !retain_types {
            return Err(err(
                "single `card_type` replacement (`retain_types: false`) requires non-additive Layer 4 type replacement support in forms.rs",
            ));
        }
        let op = Operation::ModifyTargetCharacteristics {
            until_controller_next_turn: false,
            target: 0,
            derived_base: None,
            persistent: duration == "zone_object",
            base_power: None,
            base_toughness: None,
            card_types: Some(vec![card_type]),
            colors: None,
            subtypes: None,
            keywords: Vec::new(),
            retain_types: true,
            retain_creature_subtypes: false,
            remove_all_abilities: false,
        };
        op.validate().map_err(|e| err(e.detail))?;
        return Ok(Some(op));
    }
    if matches!(card, "$source.zone_object" | "$source") {
        if !targets.is_empty() {
            return Err(err(
                "source card_type override cannot carry unsupported targets",
            ));
        }
        if !retain_types {
            return Err(err(
                "source single `card_type` replacement (`retain_types: false`) requires duration `zone_object` and non-additive Layer 4 type replacement support in forms.rs",
            ));
        }
        return Err(err(
            "source single `card_type` override requires duration `zone_object` support on ModifySourceCharacteristics",
        ));
    }
    Err(err(format!(
        "unsupported modifier `card` binding `{card}` for single card_type override"
    )))
}

pub(crate) fn lower_target_condition(
    ctx: &LoweringContext<'_>,
    raw: &Value,
) -> LoweringResult<ObjectPredicate> {
    let cond = raw
        .as_object()
        .ok_or_else(|| err("target_condition must be an object"))?;
    require_exact_keys(cond, &["has_any_counter", "queries_any"])?;
    if cond["has_any_counter"].as_bool() != Some(false) {
        return Err(err("target_condition requires `has_any_counter: false`"));
    }
    let queries = req_array(cond, "queries_any")?;
    if queries.len() != 1 {
        return Err(err("target_condition requires exactly one query"));
    }
    lower_object_predicate_ext(
        &queries[0],
        None,
        None,
        None,
        ctx.schema_version,
        ctx.schema_version >= 6,
        ctx.schema_version >= 6,
        ctx.schema_version >= 6,
    )
}

/// Lower `grant_keyword` / `grant_keyword_until_end_of_turn` (with optional closed
/// `target_condition`) into [`Operation::ModifyTarget`] or [`Operation::ModifySource`].
pub(crate) fn lower_grant_keyword_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let card = req_str(map, "card")?;
    let kw_name = req_str(map, "keyword")?;
    let kw = parse_single_keyword(kw_name, ctx.schema_version)?;
    let modifier = build_modifier(0, 0, vec![kw])?;

    if ctx.schema_version >= 6
        && matches!(card, "$source.zone_object" | "$source")
        && targets.is_empty()
    {
        require_exact_keys(map, &["op", "card", "keyword"])?;
        let ab = require_ability(ctx)?;
        if ab.active_zone != "battlefield" || ab.event == "resolve" {
            return Err(err(
                "source keyword grant requires a battlefield non-resolve ability",
            ));
        }
        return Ok(Operation::ModifySource { modifier });
    }

    // Target-bound keyword grant (`$target.0`). May be followed by operations using other target
    // slots (e.g., two-target bite spells such as Diplomatic Relations / Nature's Way).
    if card != "$target.0" || targets.is_empty() {
        return Err(err(
            "grant_keyword requires `$target.0` and at least one target slot",
        ));
    }
    if !map.contains_key("target_condition") {
        require_exact_keys(map, &["op", "card", "keyword"])?;
        return Ok(Operation::ModifyTarget {
            target: 0,
            modifier,
            condition: None,
        });
    }
    require_exact_keys(map, &["op", "card", "keyword", "target_condition"])?;
    let predicate = lower_target_condition(ctx, req_field(map, "target_condition")?)?;
    Ok(Operation::ModifyTarget {
        target: 0,
        modifier,
        condition: Some(predicate),
    })
}

/// Fail-closed lowering stub for `grant_ability` / `grant_ability_fragment`.
pub(crate) fn lower_grant_ability_w9(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = str_field(map, "op").unwrap_or("grant_ability");
    let frag_kind = map
        .get("ability_fragments")
        .and_then(Value::as_array)
        .and_then(|arr| arr.first())
        .and_then(Value::as_object)
        .and_then(|obj| str_field(obj, "kind"))
        .unwrap_or("unknown");
    Err(err(format!(
        "opcode `{op}` (fragment kind `{frag_kind}`) requires a runtime ability-grant primitive not yet representable on Operation"
    )))
}

/// Fail-closed lowering stub for `change_type` (Layer 4 type/subtype override).
pub(crate) fn lower_change_type_w9(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = str_field(map, "op").unwrap_or("change_type");
    Err(err(format!(
        "opcode `{op}` (Layer 4 type/subtype override) requires an extended Modifier override primitive"
    )))
}

/// Fail-closed lowering stub for `set_color` / `set_colors` (Layer 5 color override).
pub(crate) fn lower_set_color_w9(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = str_field(map, "op").unwrap_or("set_color");
    Err(err(format!(
        "opcode `{op}` (Layer 5 color override) requires an extended Modifier override primitive"
    )))
}

/// Fail-closed lowering stub for `set_base_pt` (Layer 7b base P/T override).
pub(crate) fn lower_set_base_pt_w9(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = str_field(map, "op").unwrap_or("set_base_pt");
    Err(err(format!(
        "opcode `{op}` (Layer 7b base power/toughness override) requires an extended Modifier override primitive"
    )))
}

fn target_slot_is_battlefield_land(
    targets: &[TargetRequirement],
    require_controller: bool,
) -> bool {
    let Some(TargetRequirement::Object { predicate }) = targets.first() else {
        return false;
    };
    let battlefield = predicate.zones == [Zone::Battlefield];
    let land = predicate.types_all.contains(&CardType::Land)
        || predicate.types_any == [CardType::Land];
    let controller_ok = if require_controller {
        predicate.controller == ControllerRelation::ContextController
    } else {
        true
    };
    battlefield && land && controller_ok
}

/// Lower `choose_target_basic_land_type` (schema versions 1..=4) into
/// `Operation::ChooseBasicLandType` (CR 305.7).
pub(crate) fn lower_choose_target_basic_land_type(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "choose_target_basic_land_type requires schema version 6+",
        ));
    }
    let version = exact_i32(
        req_field(map, "schema_version")?,
        "choose_target_basic_land_type.schema_version",
    )?;
    if req_str(map, "player")? != "$controller" {
        return Err(err(
            "choose_target_basic_land_type requires player == \"$controller\"",
        ));
    }
    match version {
        1 => {
            require_exact_keys(
                map,
                &["card", "op", "player", "schema_version"],
            )?;
            if req_str(map, "card")? != "$target.0" {
                return Err(err(
                    "choose_target_basic_land_type v1 requires card == \"$target.0\"",
                ));
            }
            if !target_slot_is_battlefield_land(targets, false) {
                return Err(err(
                    "choose_target_basic_land_type v1 requires a battlefield land target at slot 0",
                ));
            }
            Ok(Operation::ChooseBasicLandType {
                choices: Vec::new(),
                targets: BasicLandTypeTargetSet::Target0,
            })
        }
        2 => {
            require_exact_keys(
                map,
                &["card", "controller", "op", "player", "schema_version"],
            )?;
            if req_str(map, "card")? != "$target.0" {
                return Err(err(
                    "choose_target_basic_land_type v2 requires card == \"$target.0\"",
                ));
            }
            if req_str(map, "controller")? != "$controller" {
                return Err(err(
                    "choose_target_basic_land_type v2 requires controller == \"$controller\"",
                ));
            }
            if !target_slot_is_battlefield_land(targets, true) {
                return Err(err(
                    "choose_target_basic_land_type v2 requires a controlled battlefield land target at slot 0",
                ));
            }
            Ok(Operation::ChooseBasicLandType {
                choices: Vec::new(),
                targets: BasicLandTypeTargetSet::Target0,
            })
        }
        3 => {
            require_exact_keys(
                map,
                &["card", "choices", "op", "player", "schema_version"],
            )?;
            if req_str(map, "card")? != "$target.0" {
                return Err(err(
                    "choose_target_basic_land_type v3 requires card == \"$target.0\"",
                ));
            }
            if !target_slot_is_battlefield_land(targets, false) {
                return Err(err(
                    "choose_target_basic_land_type v3 requires a battlefield land target at slot 0",
                ));
            }
            let raw_choices = req_array(map, "choices")?;
            if raw_choices.is_empty() {
                return Err(err(
                    "choose_target_basic_land_type v3 choices must be non-empty",
                ));
            }
            let mut choices = Vec::with_capacity(raw_choices.len());
            for item in raw_choices {
                let raw = item.as_str().ok_or_else(|| {
                    err("choose_target_basic_land_type v3 choices entries must be strings")
                })?;
                let parsed = BasicLandType::parse(&raw.to_ascii_lowercase()).ok_or_else(|| {
                    err(format!(
                        "unsupported basic land type choice `{raw}` in choose_target_basic_land_type v3"
                    ))
                })?;
                if choices.contains(&parsed) {
                    return Err(err(format!(
                        "duplicate basic land type choice `{raw}` in choose_target_basic_land_type v3"
                    )));
                }
                choices.push(parsed);
            }
            Ok(Operation::ChooseBasicLandType {
                choices,
                targets: BasicLandTypeTargetSet::Target0,
            })
        }
        4 => {
            require_exact_keys(
                map,
                &["op", "player", "schema_version"],
            )?;
            Ok(Operation::ChooseBasicLandType {
                choices: Vec::new(),
                targets: BasicLandTypeTargetSet::ControlledLands,
            })
        }
        other => Err(err(format!(
            "unsupported choose_target_basic_land_type schema_version {other}"
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord, FaceIR};
    use crate::lowering::instructions::modifiers_keywords::stat_changes::lower_source_or_target_stats_w9;
    use serde_json::json;

    fn ability_with(event: &str, zone: &str, caps: &[&str], coverage: &[&str]) -> AbilityIR {
        let mut ab = AbilityIR {
            event: event.into(),
            active_zone: zone.into(),
            capability_dependencies: caps.iter().map(|s| (*s).to_owned()).collect(),
            ..AbilityIR::default()
        };
        if !coverage.is_empty() {
            ab.coverage = coverage.iter().map(|s| (*s).to_owned()).collect();
        }
        ab
    }

    fn run(
        schema_version: u16,
        ab: &AbilityIR,
        value: Value,
        targets: &[TargetRequirement],
        handler: fn(
            &LoweringContext<'_>,
            &Map<String, Value>,
            &[TargetRequirement],
            &mut Vec<TokenDefinition>,
        ) -> LoweringResult<Operation>,
    ) -> LoweringResult<Operation> {
        let record = CardRecord {
            oracle_id: "oracle-w9".into(),
            ..CardRecord::default()
        };
        let program = CardProgram {
            faces: vec![FaceIR {
                face_id: "front".into(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        };
        let base_ctx = LoweringContext::new(&record, &program, schema_version);
        let ctx = base_ctx.for_ability(ab)?;
        let map = value.as_object().expect("effect must be an object");
        let mut derivatives = Vec::new();
        handler(&ctx, map, targets, &mut derivatives)
    }

    #[test]
    fn lowers_conditional_keyword_grant_and_rejects_layer_override_opcodes() {
        let ab_spell = ability_with("resolve", "stack", &[], &[]);
        let op = run(
            6,
            &ab_spell,
            json!({
                "op": "grant_keyword_until_end_of_turn",
                "card": "$target.0",
                "keyword": "Haste",
                "target_condition": {
                    "has_any_counter": false,
                    "queries_any": [{"zones": ["battlefield"], "types_all": ["creature"]}]
                }
            }),
            &[TargetRequirement::Creature],
            lower_grant_keyword_w9,
        )
        .expect("conditional keyword grant should lower");
        match op {
            Operation::ModifyTarget {
                target: 0,
                modifier,
                condition: Some(_),
            } => {
                assert_eq!(modifier.keywords, vec![Keyword::Haste]);
            }
            other => panic!("unexpected op: {other:?}"),
        }

        assert!(run(6, &ab_spell, json!({"op": "grant_ability_fragment", "ability_fragments": [{"kind": "granted_activated"}]}), &[], lower_grant_ability_w9).is_err());
        assert!(
            run(
                6,
                &ab_spell,
                json!({"op": "change_type"}),
                &[],
                lower_change_type_w9
            )
            .is_err()
        );
        assert!(
            run(
                6,
                &ab_spell,
                json!({"op": "set_color"}),
                &[],
                lower_set_color_w9
            )
            .is_err()
        );
        assert!(
            run(
                6,
                &ab_spell,
                json!({"op": "set_base_pt"}),
                &[],
                lower_set_base_pt_w9
            )
            .is_err()
        );
    }

    #[test]
    fn lowers_multi_target_slot_zero_grant_keyword_and_rejects_empty_or_non_zero() {
        let ab_spell = ability_with("resolve", "stack", &[], &[]);
        let op = run(
            6,
            &ab_spell,
            json!({
                "op": "grant_keyword_until_end_of_turn",
                "card": "$target.0",
                "keyword": "Vigilance"
            }),
            &[TargetRequirement::Creature, TargetRequirement::Creature],
            lower_grant_keyword_w9,
        )
        .expect("two-target bite spell granting Vigilance to $target.0 should lower");
        match op {
            Operation::ModifyTarget {
                target: 0,
                modifier,
                condition: None,
            } => {
                assert_eq!(modifier.power, 0);
                assert_eq!(modifier.toughness, 0);
                assert_eq!(modifier.keywords, vec![Keyword::Vigilance]);
            }
            other => panic!("unexpected op: {other:?}"),
        }

        let empty_err = run(
            6,
            &ab_spell,
            json!({
                "op": "grant_keyword_until_end_of_turn",
                "card": "$target.0",
                "keyword": "Trample"
            }),
            &[],
            lower_grant_keyword_w9,
        )
        .expect_err("empty targets must fail closed");
        assert!(empty_err.message.contains("$target.0"));

        let slot1_err = run(
            6,
            &ab_spell,
            json!({
                "op": "grant_keyword_until_end_of_turn",
                "card": "$target.1",
                "keyword": "Trample"
            }),
            &[TargetRequirement::Creature, TargetRequirement::Creature],
            lower_grant_keyword_w9,
        )
        .expect_err("$target.1 must fail closed");
        assert!(slot1_err.message.contains("$target.0"));
    }

    #[test]
    fn lowers_target_subtype_characteristics_v6_for_resolve_and_trigger() {
        let avatar = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$target.0",
            "schema_version": 12,
            "characteristics": {
                "keywords": ["Flying", "First Strike", "Lifelink", "Hexproof"],
                "schema_version": 4,
                "subtype": "Avatar"
            }
        });
        let ab_spell = ability_with("resolve", "stack", &[], &[]);
        let op = run(
            6,
            &ab_spell,
            avatar.clone(),
            &[TargetRequirement::Creature],
            lower_source_or_target_stats_w9,
        )
        .expect("Enter the Avatar State should lower");
        assert_eq!(
            op,
            Operation::ModifyTargetSubtypes {
                target: 0,
                subtypes: vec!["avatar".to_string()],
                modifier: Some(
                    build_modifier(
                        0,
                        0,
                        vec![
                            Keyword::Flying,
                            Keyword::FirstStrike,
                            Keyword::Lifelink,
                            Keyword::Hexproof,
                        ],
                    )
                    .unwrap(),
                ),
            }
        );

        let loki = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$target.0",
            "schema_version": 12,
            "characteristics": {
                "keywords": ["Haste"],
                "schema_version": 4,
                "subtype": "Villain"
            }
        });
        let ab_trig = ability_with("permanent.enter.self", "battlefield", &[], &[]);
        let op_trig = run(
            6,
            &ab_trig,
            loki,
            &[TargetRequirement::Creature],
            lower_source_or_target_stats_w9,
        )
        .expect("Loki's Scepter trigger should lower");
        assert_eq!(
            op_trig,
            Operation::ModifyTargetSubtypes {
                target: 0,
                subtypes: vec!["villain".to_string()],
                modifier: Some(build_modifier(0, 0, vec![Keyword::Haste]).unwrap()),
            }
        );

        // Pre-V6 fails closed.
        assert!(
            run(
                5,
                &ab_spell,
                avatar.clone(),
                &[TargetRequirement::Creature],
                lower_source_or_target_stats_w9,
            )
            .is_err()
        );

        // Unknown characteristics key fails closed.
        let mut bad_key = avatar.clone();
        bad_key["characteristics"]["extra"] = json!(true);
        assert!(
            run(
                6,
                &ab_spell,
                bad_key,
                &[TargetRequirement::Creature],
                lower_source_or_target_stats_w9,
            )
            .is_err()
        );

        // Non-empty ability_fragments fails closed.
        let mut bad_frag = avatar;
        bad_frag["ability_fragments"] = json!([{"kind": "granted"}]);
        assert!(
            run(
                6,
                &ab_spell,
                bad_frag,
                &[TargetRequirement::Creature],
                lower_source_or_target_stats_w9,
            )
            .is_err()
        );
    }

    #[test]
    fn lowers_choose_target_basic_land_type_v1_through_v4_and_rejects_invalid() {
        use _np_rules_native::game::artifacts::entry::BasicLandType;
        use _np_rules_native::game::artifacts::instruction::BasicLandTypeTargetSet;
        use _np_rules_native::game::artifacts::object_predicate::{
            ControllerRelation, ObjectPredicate,
        };
        use _np_rules_native::game::artifacts::CardType;

        let ab = AbilityIR {
            key: "test:land_type".to_string(),
            ability_id: "test:land_type".to_string(),
            event: "activate".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            ..Default::default()
        };
        let land_target = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Land],
                ..Default::default()
            },
        };
        let own_land_target = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_any: vec![CardType::Land],
                ..Default::default()
            },
        };

        // v1: target land (Dream Thrush, Tideshaper Mystic, etc.)
        let v1 = run(
            6,
            &ab,
            json!({
                "op": "choose_target_basic_land_type",
                "card": "$target.0",
                "player": "$controller",
                "schema_version": 1
            }),
            &[land_target.clone()],
            lower_choose_target_basic_land_type,
        )
        .unwrap();
        assert_eq!(
            v1,
            Operation::ChooseBasicLandType {
                choices: vec![],
                targets: BasicLandTypeTargetSet::Target0,
            }
        );

        // v2: target land you control (Pixie Illusionist, Grixis Illusionist, Unstable Frontier)
        let v2 = run(
            6,
            &ab,
            json!({
                "op": "choose_target_basic_land_type",
                "card": "$target.0",
                "controller": "$controller",
                "player": "$controller",
                "schema_version": 2
            }),
            &[own_land_target],
            lower_choose_target_basic_land_type,
        )
        .unwrap();
        assert_eq!(
            v2,
            Operation::ChooseBasicLandType {
                choices: vec![],
                targets: BasicLandTypeTargetSet::Target0,
            }
        );

        // v3: limited choices (Tundra Kavu)
        let v3 = run(
            6,
            &ab,
            json!({
                "op": "choose_target_basic_land_type",
                "card": "$target.0",
                "choices": ["Plains", "Island"],
                "player": "$controller",
                "schema_version": 3
            }),
            &[land_target.clone()],
            lower_choose_target_basic_land_type,
        )
        .unwrap();
        assert_eq!(
            v3,
            Operation::ChooseBasicLandType {
                choices: vec![BasicLandType::Plains, BasicLandType::Island],
                targets: BasicLandTypeTargetSet::Target0,
            }
        );

        // v4: each land you control (Elsewhere Flask, Terraformer)
        let v4 = run(
            6,
            &ab,
            json!({
                "op": "choose_target_basic_land_type",
                "player": "$controller",
                "schema_version": 4
            }),
            &[],
            lower_choose_target_basic_land_type,
        )
        .unwrap();
        assert_eq!(
            v4,
            Operation::ChooseBasicLandType {
                choices: vec![],
                targets: BasicLandTypeTargetSet::ControlledLands,
            }
        );

        // Negative: pre-v6 fails closed.
        assert!(
            run(
                5,
                &ab,
                json!({
                    "op": "choose_target_basic_land_type",
                    "card": "$target.0",
                    "player": "$controller",
                    "schema_version": 1
                }),
                &[land_target.clone()],
                lower_choose_target_basic_land_type,
            )
            .is_err()
        );

        // Negative: v2 rejects non-controlled land target.
        assert!(
            run(
                6,
                &ab,
                json!({
                    "op": "choose_target_basic_land_type",
                    "card": "$target.0",
                    "controller": "$controller",
                    "player": "$controller",
                    "schema_version": 2
                }),
                &[land_target.clone()],
                lower_choose_target_basic_land_type,
            )
            .is_err()
        );

        // Negative: v3 rejects duplicate or non-basic land choices.
        assert!(
            run(
                6,
                &ab,
                json!({
                    "op": "choose_target_basic_land_type",
                    "card": "$target.0",
                    "choices": ["Island", "Island"],
                    "player": "$controller",
                    "schema_version": 3
                }),
                &[land_target.clone()],
                lower_choose_target_basic_land_type,
            )
            .is_err()
        );
        assert!(
            run(
                6,
                &ab,
                json!({
                    "op": "choose_target_basic_land_type",
                    "card": "$target.0",
                    "choices": ["Desert"],
                    "player": "$controller",
                    "schema_version": 3
                }),
                &[land_target],
                lower_choose_target_basic_land_type,
            )
            .is_err()
        );

        // Negative: unknown schema version fails closed.
        assert!(
            run(
                6,
                &ab,
                json!({
                    "op": "choose_target_basic_land_type",
                    "player": "$controller",
                    "schema_version": 99
                }),
                &[],
                lower_choose_target_basic_land_type,
            )
            .is_err()
        );
    }

}
