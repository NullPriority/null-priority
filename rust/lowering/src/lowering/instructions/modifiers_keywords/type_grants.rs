//! Keyword, ability, type, color, base P/T, and subtype-characteristics lowering
//! (`grant_keyword*`, `grant_ability*`, `change_type`, `set_color`, `set_base_pt`)
//! extracted from `w9_damage_modifiers`.

mod subtype_forms;

use serde_json::{Map, Value};

/// The typed entry payload adds the triggered subtype and Flying to its own source.
pub(super) fn lower_entry_subtype_form(
    ctx: &crate::lowering::context::LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> crate::lowering::context::LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::Keyword;
    use _np_rules_native::game::layers::Modifier;
    use crate::lowering::context::err;

    let fail = || err("entry subtype modifier requires its exact Dragon entry and preceding source counter");
    let ability = ctx.current_ability.ok_or_else(fail)?;
    let [counter, change] = ability.effects.as_slice() else { return Err(fail()); };
    if ctx.schema_version < 6 || ctx.has_instruction_children() || ctx.current_mode.is_some()
        || ctx.current_instruction_index != Some(1) || !targets.is_empty() || ability.target_schema.is_some()
        || ability.event != "permanent.enter" || ability.active_zone != "battlefield"
        || ![
            "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
            "trigger.etb.controlled_dragon_counter_become_dragon_flying", "trigger.event.normalized_zone_change",
            "counter.producer.fixed_event_trigger", "combat.block.flying",
        ].into_iter().all(|capability| ctx.has_capability(capability))
        || ability.event_condition.as_ref() != Some(&serde_json::json!({"all":[
            {"field":"controller","op":"eq","value":"$source.controller"},
            {"field":"subtypes","op":"contains_any","value":["dragon"]}
        ]}))
        || counter != &serde_json::json!({
            "op":"place_counters","source":"$source","card":"$source.zone_object","amount":1,"counter":"+1/+1"
        })
        || change.as_object() != Some(map)
        || *change != serde_json::json!({
            "op":"apply_source_characteristics_until_end_of_turn","card":"$source.zone_object",
            "entry_subtype_form_version":1
        })
    {
        return Err(fail());
    }
    Ok(Operation::ModifySourceSubtypes {
        subtypes: vec!["dragon".into()],
        modifier: Some(Modifier { keywords: vec![Keyword::Flying], ..Modifier::default() }),
    })
}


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
                protection_color: None,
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
    if let Some(op) = subtype_forms::lower(ctx, map, char_obj, targets)? {
        return Ok(Some(op));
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
    if char_obj.contains_key("added_color") {
        use _np_rules_native::game::artifacts::{ControllerRelation, ManaColor};
        let invalid = || err("additive artifact and color requires its exact controlled-creature activation");
        let ability = ctx.current_ability.ok_or_else(invalid)?;
        let exact = serde_json::json!({
            "op":"apply_source_characteristics_until_end_of_turn","schema_version":42,"card":"$target.0",
            "characteristics":{"added_color":"U","card_type":"Artifact","duration":"until_end_of_turn",
                "power":0,"toughness":0}
        });
        let printed = crate::lowering::activations::printed_activation_line(ctx, ability)
            .map(crate::lowering::cast_permissions::without_parenthetical_reminder);
        if ctx.schema_version != 6 || !ctx.is_current_face(ability)
            || ability.event != "activate" || ability.active_zone != "battlefield"
            || ctx.current_mode.is_some() || ctx.has_instruction_children()
            || ctx.current_instruction_index != Some(0)
            || !matches!(ability.effects.as_slice(), [sole] if sole == &exact)
            || Some(map) != exact.as_object()
            || !matches!(targets, [TargetRequirement::Object { predicate }]
                if *predicate == (ObjectPredicate { zones: vec![Zone::Battlefield],
                    types_any: vec![CardType::Creature], controller: ControllerRelation::ContextController,
                    ..ObjectPredicate::default()
                }))
            || !["activation.mana_cost.fixed_complex", "continuous.resolution.fixed_target_card_type_addition",
                "target.revalidate_resolution"].iter().all(|cap| ability.has_capability(cap))
            || printed.as_deref().map(str::trim) != Some(concat!(
                "{U/P}: Until end of turn, target creature you control becomes a blue artifact in addition ",
                "to its other colors and types. Activate only as a sorcery."))
        {
            return Err(invalid());
        }
        return Ok(Some(Operation::add_artifact_and_color(ManaColor::Blue)));
    }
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
        use _np_rules_native::game::layers::Duration;
        let linked_self_death = raw_basic == "swamp" && duration == "zone_object"
            && str_field(char_obj, "controller_relation") == Some("any")
            && ctx.current_instruction_index == Some(0)
            && ctx.has_capability("zone.move.fixed_death_source_exile_after_land_type")
            && ctx.current_ability.is_some_and(|ability| {
                ability.event == "creature.dies" && ability.active_zone == "battlefield"
                    && matches!(ability.effects.as_slice(), [first, second]
                        if first.as_object() == Some(map)
                            && *second == serde_json::json!({
                                "op":"move_if_in_zone","death_exile_version":1,
                                "death_exile_arrivals":"$context.death_exile_arrivals",
                            }))
            });
        if map.len() == 4 && char_obj.len() == 4
            && str_field(map, "op") == Some("apply_source_characteristics_until_end_of_turn")
            && map.get("schema_version").and_then(Value::as_u64) == Some(24)
            && str_field(char_obj, "controller_relation") == Some("any")
            && char_obj.get("retain_other_land_types") == Some(&Value::Bool(false))
            && ctx.current_mode.is_none() && ctx.current_instruction_index == Some(0)
            && target_slot_is_battlefield_land(targets, false)
            && [ "continuous.basic_land_type.fixed_setting",
                 "continuous.resolution.fixed_target_basic_land_type", "target.revalidate_resolution" ]
                .iter().all(|cap| ctx.has_capability(cap))
            && let Some(ability) = ctx.current_ability.filter(|ability| ability.active_zone == "battlefield")
        {
            match (raw_basic, duration, ability.event.as_str(), ability.effects.as_slice()) {
                ("island", "until_source_leaves", "permanent.enter.self", [effect])
                    if !ctx.has_instruction_children() && effect.as_object() == Some(map)
                        && ctx.has_capability("continuous.resolution.fixed_target_basic_land_type_source_presence")
                        && ability.event_condition.as_ref() == Some(&serde_json::json!({
                            "field":"cast_option","op":"eq","value":"kicked"
                        })) =>
                    return Ok(Some(Operation::SetTargetBasicLandType {
                        target:0, basic:BasicLandType::Island, duration:Duration::UntilSourceLeaves,
                    })),
                ("plains", "until_source_battlefield_exit", "damage.dealt.self", [effect])
                    if ctx.instruction_child_depth == 1
                        && *effect == serde_json::json!({"op":"offer_optional_effect",
                            "player":"$controller","effects":[map]})
                        && ctx.has_capability("continuous.resolution.fixed_target_basic_land_type_source_exit") =>
                    return Ok(Some(Operation::SetTargetBasicLandType {
                        target:0, basic:BasicLandType::Plains, duration:Duration::UntilSourceBattlefieldExit,
                    })),
                _ => {}
            }
        }
        let supported_duration = match duration {
            "end_of_turn" | "until_end_of_turn" => Some(Duration::UntilEndOfTurn),
            "zone_object" => Some(Duration::ZoneObject),
            "until_recipient_controller_untap" => Some(Duration::UntilRecipientControllerUntap),
            _ => None,
        };
        if let Some(lifetime) = supported_duration
            && map.len() == 4 && char_obj.len() == 4
            && str_field(map, "op") == Some("apply_source_characteristics_until_end_of_turn")
            && map.get("schema_version").and_then(Value::as_u64) == Some(24)
            && char_obj.get("retain_other_land_types") == Some(&Value::Bool(false))
            && !ctx.has_instruction_children() && ctx.current_mode.is_none()
            && (crate::lowering::context::is_event_zone(ctx, "activate", "battlefield") || linked_self_death)
            && target_slot_is_battlefield_land(targets, false)
            && matches!(targets, [TargetRequirement::Object { predicate }] if match str_field(char_obj, "controller_relation") {
                Some("any") => predicate.controller == ControllerRelation::Any,
                Some("opponent") => predicate.controller == ControllerRelation::Opponent,
                Some("you") => predicate.controller == ControllerRelation::ContextController,
                _ => false,
            })
            && ctx.has_capability("continuous.basic_land_type.fixed_setting")
            && ctx.has_capability("continuous.resolution.fixed_target_basic_land_type")
            && ctx.has_capability("target.revalidate_resolution")
            && (lifetime != Duration::UntilRecipientControllerUntap
                || ctx.has_capability("continuous.resolution.fixed_target_basic_land_type_until_untap"))
        {
            let basic = match raw_basic {
                "plains" => BasicLandType::Plains,
                "island" => BasicLandType::Island,
                "swamp" => BasicLandType::Swamp,
                "mountain" => BasicLandType::Mountain,
                "forest" => BasicLandType::Forest,
                _ => return Err(err("target basic land override needs a named basic land type")),
            };
            return Ok(Some(Operation::SetTargetBasicLandType {
                target: 0, basic, duration: lifetime,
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
        let has_delta = power != 0 || toughness != 0;
        if has_delta && !(duration == "until_end_of_turn" && retain_types && targets.len() == 1
            && ctx.schema_version == 6
            && ctx.has_capability("target.revalidate_resolution")
            && ctx.has_capability("continuous.resolution.fixed_target_card_type_addition")
            && ctx.current_ability.is_some_and(|ability| ability.event == "activate"
                && ability.active_zone == "battlefield" && ability.effects.len() == 1)
            && map.len() == 4 && map.get("schema_version").and_then(Value::as_u64) == Some(20)
            && map.get("characteristics").and_then(Value::as_object).is_some_and(|chars| chars.len() == 4)
            && matches!(card_type, CardType::Artifact)
            && matches!(targets, [TargetRequirement::Object { predicate }]
                if predicate.zones == [Zone::Battlefield]
                    && (predicate.types_any == [CardType::Creature] || predicate.types_all == [CardType::Creature])
                    && predicate.types_none == [CardType::Artifact]))
        {
            return Err(err("combined artifact and stat modification requires its exact nonartifact creature activation"));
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
        let op = if has_delta {
            Operation::Sequence {
                body: vec![
                    op,
                    Operation::ModifyTarget {
                        target: 0, modifier: build_modifier(power, toughness, Vec::new())?, condition: None,
                    },
                ],
            }
        } else {
            op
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
            use serde_json::json;
            let exact = json!({"op":"apply_source_characteristics_until_end_of_turn",
                "card":"$source.zone_object","characteristics":{"card_type":"Enchantment"},"schema_version":18});
            if ctx.current_instruction_index == Some(0) && ctx.current_mode.is_none()
                && !ctx.has_instruction_children() && exact.as_object() == Some(map)
                && crate::lowering::context::is_event_zone(ctx, "activate", "battlefield")
                && ctx.current_ability.is_some_and(|ability| ability.effects == [exact]
                    && ability.modes.is_empty() && ability.target_schema.is_none()
                    && ability.cost_schema.as_ref().and_then(|cost| cost["text"].as_str()) == Some("{0}")
                    && ability.has_capability("continuous.resolution.indefinite_enchantment_form"))
            {
                return Ok(Some(Operation::ModifySourceCharacteristics {
                    protection_color: None,
                    base_power: None, base_toughness: None, card_types: Some(vec![CardType::Enchantment]),
                    colors: None, subtypes: None, keywords: Vec::new(), retain_types: false,
                    retain_creature_subtypes: false, remove_all_abilities: false, persistent: true,
                }));
            }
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

pub(super) fn lower_scoped_activated_color(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card", "schema_version", "color_mode", "colors", "duration"])?;
    if ctx.schema_version < 6 || ctx.current_mode.is_some()
        || !crate::lowering::context::is_event_zone(ctx, "activate", "battlefield")
        || str_field(map, "op") != Some("apply_source_characteristics_until_end_of_turn")
        || str_field(map, "card") != Some("$target.0") || map["schema_version"].as_u64() != Some(22)
        || !["target.revalidate_resolution", "zone.object.fixed_resolution_color",
              "zone.object.fixed_resolution_color_scope"].iter().all(|cap| ctx.has_capability(cap))
    {
        return Err(err("scoped color needs one declared activation target"));
    }
    let colors = match req_array(map, "colors")? {
        [] => Vec::new(),
        [symbol] => {
            let color = match symbol.as_str() {
                Some("W") => ManaColor::White,
                Some("U") => ManaColor::Blue,
                Some("B") => ManaColor::Black,
                Some("R") => ManaColor::Red,
                Some("G") => ManaColor::Green,
                _ => return Err(err("invalid scoped color symbol")),
            };
            vec![color]
        }
        _ => return Err(err("scoped color sets at most one color")),
    };
    let mode = str_field(map,"color_mode");
    let duration = str_field(map,"duration");
    let permanent = matches!(targets, [target] if target.is_battlefield_object());
    match (mode, duration, colors.as_slice()) {
        (Some("add"), Some("until_end_of_turn"), [color]) if permanent && !ctx.has_instruction_children() =>
            return Ok(Operation::AddTargetColorUntilEndOfTurn { target:0, color:*color }),
        (Some("set"), Some("zone_object"), []) if !ctx.has_instruction_children()
            && matches!(targets, [TargetRequirement::StackSpell { predicate: None, .. }]) =>
            return Ok(Operation::SetTargetZoneColor { target:0, colors }),
        (Some("set"), Some("zone_object"), [_]) if ctx.has_instruction_children()
            && matches!(targets,[TargetRequirement::Object { predicate }]
                if predicate.zones == [Zone::Battlefield] && predicate.controller == ControllerRelation::ContextController)
            && exact_five_color_choice(ctx) => {}
        _ => return Err(err("unsupported scoped color mode, duration, or target")),
    }
    Ok(Operation::ModifyTargetCharacteristics {
        target:0, until_controller_next_turn:false, derived_base:None,
        persistent:duration == Some("zone_object"), base_power:None, base_toughness:None,
        card_types:None, colors:Some(colors), subtypes:None, keywords:Vec::new(),
        retain_types:false, retain_creature_subtypes:false, remove_all_abilities:false,
    })
}

pub(crate) fn exact_five_color_choice(ctx: &LoweringContext<'_>) -> bool {
    let Some(ability) = ctx.current_ability else { return false };
    let [effect] = ability.effects.as_slice() else { return false };
    let colors = [("W","White"),("U","Blue"),("B","Black"),("R","Red"),("G","Green")];
    let options: Vec<_> = colors.iter().map(|(id,label)| serde_json::json!({"id":id,"label":label})).collect();
    let branches: Map<String,Value> = colors.into_iter().map(|(symbol,_)| (symbol.to_owned(),serde_json::json!([{
        "op":"apply_source_characteristics_until_end_of_turn","schema_version":22,"card":"$target.0",
        "colors":[symbol],"color_mode":"set","duration":"zone_object",
    }]))).collect();
    *effect == serde_json::json!({
        "op":"choose_option","options":options,"player":"$controller",
        "prompt":"Choose a color for the target.","then_by_choice":branches,
    })
}

pub(super) fn lower_source_subtype_and_keyword_loss(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    require_exact_keys(map, &[
        "op", "card", "keywords", "power", "remove_keywords", "schema_version",
        "set_creature_subtypes", "toughness",
    ])?;
    let [subtype] = req_array(map, "set_creature_subtypes")? else {
        return Err(err("replacement requires one creature subtype"));
    };
    let [removed] = lower_modifier_keywords(&map["remove_keywords"], ctx.schema_version)?
        .try_into().map_err(|_| err("replacement requires one keyword loss"))?;
    let subtype = subtype.as_str().ok_or_else(|| err("replacement requires a named creature subtype"))?;
    if ctx.schema_version < 6 || ctx.has_instruction_children() || ctx.current_mode.is_some()
        || !crate::lowering::context::is_event_zone(ctx, "activate", "battlefield")
        || str_field(map,"op") != Some("apply_source_characteristics_until_end_of_turn")
        || str_field(map,"card") != Some("$source.zone_object")
        || map["schema_version"].as_u64() != Some(11) || !targets.is_empty()
        || map["power"].as_i64() != Some(0) || map["toughness"].as_i64() != Some(0)
        || map["keywords"] != serde_json::json!([])
        || ![
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "continuous.resolution.fixed_keyword_removal",
            "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
        ].iter().all(|cap| ctx.has_capability(cap))
    {
        return Err(err("subtype replacement and keyword loss require the exact source activation"));
    }
    let operation = Operation::SetSourceCreatureSubtypeAndLoseKeyword { subtype: subtype.to_owned(), keyword: removed };
    operation.validate().map_err(|e| err(e.detail))?;
    Ok(operation)
}

pub(crate) fn lower_target_condition(
    ctx: &LoweringContext<'_>,
    raw: &Value,
) -> LoweringResult<ObjectPredicate> {
    let cond = raw
        .as_object()
        .ok_or_else(|| err("target_condition must be an object"))?;
    require_exact_keys(cond, &["has_any_counter", "queries_any"])?;
    use _np_rules_native::game::artifacts::object_predicate::ObjectStatePredicate;
    let queries = req_array(cond, "queries_any")?;
    let lower = |query| lower_object_predicate_ext(
        query, None, None, None, ctx.schema_version,
        ctx.schema_version >= 6, ctx.schema_version >= 6, ctx.schema_version >= 6,
    );
    if cond["has_any_counter"].as_bool() == Some(false) && let [query] = queries {
        return lower(query);
    }
    if ctx.schema_version < 6
        || !crate::lowering::context::is_spell_source(ctx)
        || !ctx.has_capability("continuous.resolution.temporary_target_interactions")
        || !ctx.has_capability("target.revalidate_resolution")
    {
        return Err(err("unsupported target_condition"));
    }
    let battlefield = ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() };
    match (cond["has_any_counter"].as_bool(), queries) {
        (Some(true), []) => Ok(ObjectPredicate {
            state_predicate: Some(ObjectStatePredicate { has_any_counter: Some(true), ..Default::default() }),
            ..battlefield
        }),
        (Some(false), [attachment, types]) => {
            let attachment = lower(attachment)?;
            let types = lower(types)?;
            let enchanted = ObjectPredicate {
                state_predicate: Some(ObjectStatePredicate { enchanted: Some(true), ..Default::default() }),
                ..battlefield.clone()
            };
            let enchantment_creature = ObjectPredicate {
                types_all: vec![CardType::Creature, CardType::Enchantment], ..battlefield.clone()
            };
            if attachment != enchanted
                || (types != enchantment_creature
                    && types != (ObjectPredicate { types_all: vec![CardType::Enchantment, CardType::Creature],
                        ..battlefield.clone() }))
            {
                return Err(err("unsupported target-condition alternatives"));
            }
            Ok(ObjectPredicate { any_of: vec![attachment, types], ..battlefield })
        }
        _ => Err(err("unsupported target_condition combination")),
    }
}

pub(crate) fn lower_attacking_human_flying(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    use _np_rules_native::game::artifacts::object_predicate::{CombatStateFilter, ControllerRelation};
    if str_field(map, "relation") != Some("any") || str_field(map, "keyword") != Some("Flying") {
        return Ok(None);
    }
    let ability = require_ability(ctx)?;
    require_exact_keys(map, &["op", "keyword", "query", "mode", "relation", "query_temporary_keyword"])?;
    if ctx.schema_version < 6 || ctx.has_instruction_children() || !targets.is_empty()
        || ctx.current_mode.is_some() || ctx.current_instruction_index != Some(0)
        || ability.template_id() != Some("fixed-typed-effect-source-attacks-trigger-v1")
        || ability.event != "creature.attacks" || ability.active_zone != "battlefield"
        || ability.event_condition.as_ref() != Some(&serde_json::json!({"field":"card","op":"eq","value":"$source.ref"}))
        || !matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map))
        || !ctx.has_capability("trigger.event.normalized_self_attack")
        || !ctx.has_capability("combat.block.flying")
        || !ctx.has_capability("continuous.resolution.fixed_characteristics_until_end_of_turn")
        || str_field(map, "op") != Some("grant_keyword_until_end_of_turn")
        || str_field(map, "mode") != Some("grant") || map["query_temporary_keyword"].as_u64() != Some(1)
        || map["query"].get("zones") != Some(&serde_json::json!(["battlefield"]))
    {
        return Err(err("attacking Human flying requires its exact source attack"));
    }
    let predicate = crate::lowering::predicates::lower_object_predicate_ext(
        &map["query"], Some(&[Zone::Battlefield]), Some(ControllerRelation::Any),
        None, ctx.schema_version, true, true, true,
    )?;
    if predicate != (ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        subtypes_all: vec!["human".into()],
        combat_state: Some(CombatStateFilter::Attacking),
        ..ObjectPredicate::default()
    }) {
        return Err(err("attacking Human flying requires the unqualified attacking Human creature cohort"));
    }
    Ok(Some(Operation::ModifySelection {
        predicate,
        modifier: build_modifier(0, 0, vec![Keyword::Flying])?,
    }))
}

/// Remove an opposing cohort's indestructible before the pinned nonland sweep.
pub(super) fn lower_opponent_nonland_indestructible_removal(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::{CardType, object_predicate::ControllerRelation};
    use serde_json::json;
    let invalid = || err("opponent nonland keyword loss needs its ordered destruction clause");
    let ability = require_ability(ctx)?;
    require_exact_keys(map,&["op","keyword","query","mode","relation","query_temporary_keyword"])?;
    let [first, sweep] = ability.effects.as_slice() else { return Err(invalid()); };
    if ctx.schema_version < 6 || !crate::lowering::context::is_spell_source(ctx)
        || !targets.is_empty() || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || ctx.current_instruction_index != Some(0) || first.as_object() != Some(map)
        || !ctx.has_capability("continuous.resolution.fixed_characteristics_until_end_of_turn")
        || !ctx.has_capability("permanent.indestructible.ordinary")
        || !ctx.has_capability("permanent.destroy.fixed_set")
        || str_field(map,"op") != Some("grant_keyword_until_end_of_turn")
        || str_field(map,"mode") != Some("lose") || str_field(map,"relation") != Some("opponents")
        || str_field(map,"keyword") != Some("Indestructible")
        || map["query_temporary_keyword"].as_u64() != Some(1)
        || *sweep != json!({"op":"destroy_all","source":"$source","set":{
            "controller_relation":"any","exclude_source":false,"target_controller":null,"query":map["query"]
        }})
    {
        return Err(invalid());
    }
    let predicate = crate::lowering::predicates::lower_object_predicate_ext(
        &map["query"], Some(&[Zone::Battlefield]), Some(ControllerRelation::Opponent),
        None, ctx.schema_version, true, true, true,
    )?;
    if predicate != (ObjectPredicate {
        zones:vec![Zone::Battlefield], controller:ControllerRelation::Opponent,
        types_none:vec![CardType::Land], ..ObjectPredicate::default()
    }) {
        return Err(invalid());
    }
    Ok(Operation::ModifySelection {
        predicate, modifier: _np_rules_native::game::layers::Modifier {
            remove_keywords: vec![Keyword::Indestructible], ..Default::default()
        },
    })
}

pub(crate) fn lower_sacrifice_legendary_keyword(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::object_predicate::ControllerRelation;
    let ability = require_ability(ctx)?;
    require_exact_keys(map,&["op","keyword","query","mode","relation","query_temporary_keyword"])?;
    if ctx.schema_version < 6 || ctx.has_instruction_children()
        || !targets.is_empty() || ctx.current_mode.is_some()
        || ctx.current_instruction_index != Some(0)
        || ability.event != "activate" || ability.active_zone != "battlefield"
        || ability.effects.len() != 1 || ability.effects[0].as_object() != Some(map)
        || !ability.cost_schema.as_ref().is_some_and(|cost| cost.get("sacrifice_source").and_then(Value::as_bool) == Some(true))
        || !ctx.has_capability("activation.source_zone_change.fixed")
        || !ctx.has_capability("permanent.indestructible.ordinary")
        || !ctx.has_capability("continuous.resolution.fixed_characteristics_until_end_of_turn")
        || str_field(map,"op") != Some("grant_keyword_until_end_of_turn")
        || str_field(map,"mode") != Some("grant") || str_field(map,"relation") != Some("controller")
        || str_field(map,"keyword") != Some("Indestructible")
        || map["query_temporary_keyword"].as_u64() != Some(1)
        || map["query"].get("zones") != Some(&serde_json::json!(["battlefield"]))
    {
        return Err(err("legendary keyword grant requires the exact sacrifice and controlled battlefield query"));
    }
    let predicate = crate::lowering::predicates::lower_object_predicate_ext(
        &map["query"], Some(&[Zone::Battlefield]), Some(ControllerRelation::ContextController),
        None, ctx.schema_version, true, true, true,
    )?;
    if predicate != (ObjectPredicate {
        zones:vec![Zone::Battlefield], controller:ControllerRelation::ContextController,
        legendary:Some(true), ..ObjectPredicate::default()
    }) {
        return Err(err("legendary keyword grant cannot add or remove query qualifiers"));
    }
    Ok(Operation::ModifySelection {
        predicate, modifier:build_modifier(0,0,vec![Keyword::Indestructible])?,
    })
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
    if (predicate.state_predicate.as_ref().is_some_and(|state| state.has_any_counter == Some(true))
        || !predicate.any_of.is_empty())
        && !crate::lowering::targets::is_creature_target_list(targets)
    {
        return Err(err("conditional keyword grant needs its exact creature target"));
    }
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
    fn conditional_keyword_grant_parses_only_the_authored_counter_or_enchantment_condition() {
        let ab = ability_with("resolve","stack",&[
            "continuous.resolution.temporary_target_interactions", "target.revalidate_resolution",
        ],&[]);
        let exact = json!({"op":"grant_keyword_until_end_of_turn","card":"$target.0","keyword":"Flying",
            "target_condition":{"has_any_counter":true,"queries_any":[]}});
        let lower = |node| run(6,&ab,node,&[TargetRequirement::Creature],lower_grant_keyword_w9);
        assert!(matches!(lower(exact.clone()).unwrap(),Operation::ModifyTarget {
            condition: Some(ObjectPredicate { state_predicate:Some(state),.. }),..
        } if state.has_any_counter == Some(true)));
        let mut alternatives = exact.clone();
        alternatives["target_condition"] = json!({"has_any_counter":false,"queries_any":[
            {"zones":["battlefield"],"state_predicate":{"enchanted":true}},
            {"zones":["battlefield"],"types_all":["creature","enchantment"]}
        ]});
        assert!(matches!(lower(alternatives.clone()).unwrap(),Operation::ModifyTarget {
            condition: Some(ObjectPredicate { any_of,.. }),..
        } if any_of.len() == 2));
        alternatives["target_condition"]["queries_any"][0]["state_predicate"] = json!({"equipped":true});
        assert!(lower(alternatives).is_err());
        let mut malformed = exact;
        malformed["target_condition"]["queries_any"] = json!([{"zones":["battlefield"]}]);
        assert!(lower(malformed).is_err());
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
    fn source_attack_flying_selects_attacking_humans_without_controller_filter() {
        use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
        use _np_rules_native::game::artifacts::object_predicate::CombatStateFilter;
        let mut ability = AbilityIR {
            event: "creature.attacks".into(), active_zone: "battlefield".into(),
            event_condition: Some(serde_json::json!({"field":"card","op":"eq","value":"$source.ref"})),
            provenance: serde_json::json!({"template_id":"fixed-typed-effect-source-attacks-trigger-v1"}),
            effects: vec![serde_json::json!({
                "op":"grant_keyword_until_end_of_turn","keyword":"Flying","mode":"grant",
                "relation":"any","query_temporary_keyword":1,
                "query":{"zones":["battlefield"],"types_all":["creature"],"subtypes_all":["human"],
                    "state_predicate":{"attacking":true,"entered_this_turn":false}}
            })],
            capability_dependencies: ["trigger.event.normalized_self_attack", "combat.block.flying",
                "continuous.resolution.fixed_characteristics_until_end_of_turn"].map(str::to_owned).to_vec(),
            ..Default::default()
        };
        let record = CardRecord::default();
        let program = CardProgram::default();
        let lower = |ability: &AbilityIR| {
            let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
            ctx.current_ability = Some(ability);
            lower_attacking_human_flying(&ctx, ability.effects[0].as_object().unwrap(), &[])
        };
        assert!(matches!(lower(&ability).unwrap(), Some(Operation::ModifySelection { predicate, modifier })
            if predicate.combat_state == Some(CombatStateFilter::Attacking)
                && predicate.controller == ControllerRelation::Any && modifier.keywords == [Keyword::Flying]));
        ability.effects[0]["query"]["state_predicate"]["attacking"] = serde_json::json!(false);
        assert!(lower(&ability).is_err());
    }

    #[test]
    fn legendary_indestructible_requires_paid_sacrifice_and_exact_scope() {
        use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
        let effect=serde_json::json!({
            "op":"grant_keyword_until_end_of_turn","keyword":"Indestructible","mode":"grant",
            "relation":"controller","query_temporary_keyword":1,
            "query":{
                "colors_all":[], "colors_any":[], "controller":null, "exclude_ref":null,
                "excluded_types":[], "include_phased_out":false, "keywords_all":[],
                "known_to_actor":null, "owner":null, "subtypes_all":[],
                "supertypes_all":["legendary"], "tapped":null, "token":null,
                "types_all":[], "types_any":[], "zones":["battlefield"]
            }
        });
        let mut ability=AbilityIR {
            event:"activate".into(),active_zone:"battlefield".into(),
            cost_schema:Some(serde_json::json!({"sacrifice_source":true})),
            effects:vec![effect.clone()],
            capability_dependencies:[
                "activation.source_zone_change.fixed","permanent.indestructible.ordinary",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
            ].into_iter().map(str::to_owned).collect(),
            ..Default::default()
        };
        let record=CardRecord::default();
        let program=CardProgram::default();
        let lower=|ability:&AbilityIR| {
            let mut ctx=LoweringContext::new(&record,&program,6).for_instruction(0);
            ctx.current_ability=Some(ability);
            lower_sacrifice_legendary_keyword(&ctx,ability.effects[0].as_object().unwrap(),&[])
        };
        let operation = lower(&ability).unwrap();
        operation.validate().unwrap();
        assert!(matches!(operation,Operation::ModifySelection { predicate,modifier }
            if predicate == (ObjectPredicate {
                zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                legendary: Some(true), ..Default::default()
            }) && modifier.keywords == [Keyword::Indestructible]));
        let mut extra_filter = ability.clone();
        extra_filter.effects[0]["query"]["types_all"] = serde_json::json!(["creature"]);
        assert!(lower(&extra_filter).is_err());
        ability.cost_schema.as_mut().unwrap()["sacrifice_source"]=serde_json::json!(false);
        assert!(lower(&ability).is_err());
        ability.cost_schema.as_mut().unwrap()["sacrifice_source"]=serde_json::json!(true);
        ability.effects[0]["query"]["supertypes_all"]=serde_json::json!([]);
        assert!(lower(&ability).is_err());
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
    fn fixed_land_replacements_keep_all_three_lifetimes_and_target_controller_roles() {
        use _np_rules_native::game::layers::Duration;
        use _np_rules_native::game::artifacts::entry::BasicLandType;
        let ab = ability_with("activate","battlefield",&[
            "continuous.basic_land_type.fixed_setting", "continuous.resolution.fixed_target_basic_land_type",
            "continuous.resolution.fixed_target_basic_land_type_until_untap","target.revalidate_resolution",
        ],&[]);
        for (wire, lifetime, printed, hash) in [
            ("until_end_of_turn", Duration::UntilEndOfTurn,
             "{T}: Target land an opponent controls becomes a Forest until end of turn.",
             "5ad5940458f67d7eb9d55c2bbceb11975485af8a560251955f101baf6216a985"),
            ("zone_object", Duration::ZoneObject,
             "{T}: Target land an opponent controls becomes a Forest.",
             "34b3a85e3d2f55ea7a25cd2b6aad9a078ba1b3a1423dee97022460fc53780a95"),
            ("until_recipient_controller_untap", Duration::UntilRecipientControllerUntap,
             "{T}: Target land an opponent controls becomes a Forest until its controller's next untap step.",
             "c671b47c6bac6c7267e0675a24279f6c05eefc431c3ea9a6677db6f7864cdb7e"),
        ] {
            let record = CardRecord {
                oracle_id: "land-setting-witness".into(),
                name: "Land Setting Witness".into(),
                type_line: "Artifact".into(),
                oracle_text: printed.into(),
                ..Default::default()
            };
            let lower = |effect: Value, targets: &[TargetRequirement]| {
                let mut ability = ab.clone();
                ability.key = format!("{}:ability:ab1", record.oracle_id);
                ability.ability_id = "ability:ab1".into();
                ability.face_id = Some("front".into());
                ability.provenance = json!({
                    "face_id":"front","source_span":{"start":0,"end":printed.len(),"line":1},
                });
                ability.effects = vec![effect.clone()];
                let program = CardProgram {
                    oracle_id: record.oracle_id.clone(),
                    oracle_source_hash: hash.into(),
                    faces: vec![FaceIR {
                        face_id: "front".into(),
                        name: record.name.clone(),
                        type_line: record.type_line.clone(),
                        oracle_text: printed.into(),
                        oracle_text_hash: Some(hash.into()),
                        ..Default::default()
                    }],
                    abilities: vec![ability.clone()],
                    ..Default::default()
                };
                let ctx = LoweringContext::new(&record, &program, 6)
                    .for_ability(&ability)?.for_instruction(0);
                crate::lowering::instructions::lower_instruction(&ctx, &effect, targets)
            };
            let node=json!({"op":"apply_source_characteristics_until_end_of_turn","card":"$target.0","schema_version":24,
                "characteristics":{"basic_type":"forest","controller_relation":"opponent","duration":wire,
                    "retain_other_land_types":false}});
            let opposed = TargetRequirement::Object { predicate:ObjectPredicate {
                zones:vec![Zone::Battlefield],types_any:vec![CardType::Land],
                controller:ControllerRelation::Opponent,..Default::default()
            }};
            assert_eq!(lower(node.clone(),std::slice::from_ref(&opposed)).unwrap(),
                Operation::SetTargetBasicLandType {target:0,basic:BasicLandType::Forest,duration:lifetime});
            let mut bad=node.clone();
            bad["characteristics"]["retain_other_land_types"]=json!(true);
            assert!(lower(bad,std::slice::from_ref(&opposed)).is_err());
            let wrong_controller = TargetRequirement::Object { predicate:ObjectPredicate {
                zones:vec![Zone::Battlefield], types_any:vec![CardType::Land],
                controller:ControllerRelation::ContextController, ..Default::default()
            }};
            assert!(lower(node.clone(), &[wrong_controller]).is_err());
            assert!(lower(node,&[TargetRequirement::Creature]).is_err());
        }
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

#[test]
fn entry_subtype_form_requires_its_preceding_counter_and_exact_dragon_trigger() {
    use crate::lowering::context::LoweringContext;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;
    let record = CardRecord::default();
    let program = CardProgram::default();
    let node = json!({"op":"apply_source_characteristics_until_end_of_turn",
        "card":"$source.zone_object","entry_subtype_form_version":1});
    let mut ability = AbilityIR {
        event: "permanent.enter".into(), active_zone: "battlefield".into(),
        capability_dependencies: [
            "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
            "trigger.etb.controlled_dragon_counter_become_dragon_flying", "trigger.event.normalized_zone_change",
            "counter.producer.fixed_event_trigger", "combat.block.flying",
        ].into_iter().map(str::to_owned).collect(),
        effects: vec![json!({"op":"place_counters","card":"$source.zone_object",
            "source":"$source","amount":1,"counter":"+1/+1"}), node.clone()],
        event_condition: Some(json!({"all":[
            {"field":"controller","op":"eq","value":"$source.controller"},
            {"field":"subtypes","op":"contains_any","value":["dragon"]}
        ]})),
        ..Default::default()
    };
    let run = |ability: &AbilityIR| {
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(ability);
        lower_entry_subtype_form(&ctx.for_instruction(1), node.as_object().unwrap(), &[])
    };
    assert!(matches!(run(&ability).unwrap(), Operation::ModifySourceSubtypes { subtypes, modifier: Some(modifier) }
        if subtypes == ["dragon"] && modifier.keywords == [Keyword::Flying]));
    ability.effects[0]["card"] = json!("$context.card");
    assert!(run(&ability).is_err());
    ability.effects[0]["card"] = json!("$source.zone_object");
    ability.event_condition.as_mut().unwrap()["all"][1]["value"] = json!(["beast"]);
    assert!(run(&ability).is_err());
}

#[cfg(test)]
#[test]
fn indefinite_enchantment_reset_requires_the_exact_untargeted_source_form() {
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use _np_rules_native::game::artifacts::{CardType, Operation};
    use serde_json::json;

    let record = CardRecord::default();
    let program = CardProgram::default();
    let value = json!({"op":"apply_source_characteristics_until_end_of_turn",
        "card":"$source.zone_object","characteristics":{"card_type":"Enchantment"},"schema_version":18});
    let mut ability = AbilityIR {
        event:"activate".into(), active_zone:"battlefield".into(), effects:vec![value.clone()],
        capability_dependencies:vec!["continuous.resolution.indefinite_enchantment_form".into()],
        cost_schema: Some(json!({"text":"{0}"})),
        ..Default::default()
    };
    let lower = |ability: &AbilityIR| {
        let mut ctx = crate::lowering::context::LoweringContext::new(&record,&program,6).for_instruction(0);
        ctx.current_ability = Some(ability);
        let node = &ability.effects[0];
        try_lower_single_type_characteristics_v6(&ctx,node.as_object().unwrap(),&node["characteristics"],
            &[],"$source.zone_object")
    };
    assert!(matches!(lower(&ability).unwrap(), Some(Operation::ModifySourceCharacteristics {
        card_types: Some(types), persistent: true, retain_types: false, ..
    }) if types == [CardType::Enchantment]));
    ability.effects[0]["characteristics"]["card_type"] = json!("Creature");
    assert!(lower(&ability).is_err());
}
