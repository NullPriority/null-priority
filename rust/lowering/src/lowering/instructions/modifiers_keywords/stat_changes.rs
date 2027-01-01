//! Stat change and selection modifier lowering (`modify_stats*`, `modify_source`,
//! `apply_source_characteristics_until_end_of_turn`, `modify_selection`,
//! `modify_all_matching_permanents_until_end_of_turn`) extracted from `w9_damage_modifiers`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{Operation, SourceAttachmentRelation};
use _np_rules_native::game::artifacts::protection::ProtectionQuality;
use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use _np_rules_native::game::artifacts::{Keyword, ManaColor, TokenDefinition};
use _np_rules_native::game::layers::Modifier;
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{
    err, exact_i32, is_spell_source, req_field,
    require_exact_instruction_fields as require_exact_keys, str_field, LoweringContext,
    LoweringResult,
};
use crate::lowering::input::AbilityIR;
use crate::lowering::instructions::damage_life::targeted_damage::{
    has_all_caps, require_announced_x,
};
use crate::lowering::instructions::modifiers_keywords::type_grants::{
    extract_characteristics_keywords_only, lower_target_condition,
    try_lower_characteristics_override_v6, try_lower_target_subtype_characteristics_v6,
};
use crate::lowering::predicates::lower_object_predicate_ext;
use crate::lowering::quantities::{
    lower_amount_with_bindings, lower_modifier_keywords, lower_paired_stat_aggregate,
};

pub(crate) fn lower_attackers_with_food_entry_bonus(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::{CardType, CombatStateFilter, ObjectPredicate};
    use _np_rules_native::game::state::Zone;
    use _np_rules_native::game::layers::Modifier;
    use serde_json::json;
    let invalid = || err("attacker bonus requires its exact self attack, public Food entry and ordered modifiers");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    require_exact_keys(map, &["op", "attack_food_stats_version", "food_followup", "power", "toughness", "predicate"])?;
    if ctx.schema_version < 6 || !targets.is_empty() || ctx.has_instruction_children()
        || ctx.current_mode.is_some() || ctx.current_instruction_index != Some(0)
        || ability.event != "creature.attacks" || ability.active_zone != "battlefield"
        || !ability.modes.is_empty() || ability.trigger_limit.as_ref().is_some_and(|limit| !limit.is_null())
        || ability.event_condition != Some(json!({"field":"card","op":"eq","value":"$source.ref"}))
        || !["condition.history.artifact_subtype_entry", "condition.history.public_movement",
            "continuous.resolution.attacking_stats_food_entry",
            "continuous.resolution.fixed_characteristics_until_end_of_turn", "permanent.tap_state.fixed_set"]
            .iter().all(|cap| ability.has_capability(cap))
        || !matches!(ability.effects.as_slice(), [one] if one.as_object() == Some(map))
        || map["attack_food_stats_version"].as_u64() != Some(1)
        || map["power"].as_i64() != Some(1) || map["toughness"].as_i64() != Some(1)
        || map["food_followup"] != json!({"power":2,"toughness":2,"untap":true,
            "entry_query":{"artifact_subtype":"food","event":"artifact_subtype_entered",
                "excluded_types":[],"reduction":"count","relation":"controller",
                "schema_version":12,"types_all":[],"types_any":[]}})
    {
        return Err(invalid());
    }
    let predicate = crate::lowering::predicates::lower_object_predicate_ext(
        &map["predicate"], Some(&[Zone::Battlefield]), None, None, ctx.schema_version, false, false, false,
    )?;
    if predicate != (ObjectPredicate { zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
        combat_state: Some(CombatStateFilter::Attacking), ..Default::default() })
    {
        return Err(invalid());
    }
    Ok(Operation::ModifyAttackersWithArtifactEntryBonus {
        subtype:"food".into(),
        base: Modifier { power:1,toughness:1,..Default::default() },
        bonus: Modifier { power:2,toughness:2,..Default::default() },
    })
}

pub(crate) fn lower_defending_creature_stats(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::{CardType, ControllerSeatBinding, ObjectPredicate};
    use serde_json::json;
    let ability = require_ability(ctx)?;
    require_exact_keys(map, &["op", "predicate", "power", "toughness", "event_player_set_version"])?;
    if ctx.schema_version < 6 || ability.event != "creature.attacks" || ability.active_zone != "battlefield"
        || !matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map))
        || !has_all_caps(ctx, &["resolution.event_player.fixed_creature_stat_set",
            "trigger.event.qualified_attack_singular", "continuous.resolution.fixed_characteristics_until_end_of_turn"])
        || !targets.is_empty() || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || ctx.current_instruction_index != Some(0)
        || map["op"] != "modify_all_matching_permanents_until_end_of_turn"
        || map["power"].as_i64() != Some(-1) || map["toughness"].as_i64() != Some(-1)
        || map["event_player_set_version"].as_u64() != Some(1)
        || ability.event_condition.as_ref() != Some(&json!({"all":[
            {"field":"attacker_characteristics_version","op":"eq","value":1},
            {"field":"controller","op":"eq","value":"$source.controller"},
            {"field":"attacker_characteristics_types","op":"contains_any","value":["creature"]},
            {"field":"attacker_characteristics_subtypes","op":"contains_any","value":["dragon"]}
        ]}))
    {
        return Err(err("defending creature stats need a single qualified declared attacker"));
    }
    let mut query = map["predicate"].clone();
    if query.get("controller").and_then(Value::as_str) != Some("$context.defending_player") {
        return Err(err("defending creature stats require the declared defending player"));
    }
    query["controller"] = Value::Null;
    let mut predicate = lower_object_predicate_ext(&query, None, None, None, ctx.schema_version, true, true, true)?;
    if predicate != (ObjectPredicate {
        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..ObjectPredicate::default()
    }) {
        return Err(err("defending creature stats cannot change the defender's creature cohort"));
    }
    predicate.controller_seat = Some(ControllerSeatBinding::DefendingPlayer);
    Ok(Operation::ModifySelection { predicate, modifier: build_modifier(-1, -1, vec![])? })
}

#[cfg(test)]
#[test]
fn defender_creature_stats_require_the_qualified_attacker_and_exact_set() {
    use crate::lowering::input::{CardProgram, CardRecord};
    use _np_rules_native::game::artifacts::ControllerSeatBinding;
    use serde_json::json;
    let mut ability = AbilityIR {
        event: "creature.attacks".into(), active_zone: "battlefield".into(),
        event_condition: Some(json!({"all":[
            {"field":"attacker_characteristics_version","op":"eq","value":1},
            {"field":"controller","op":"eq","value":"$source.controller"},
            {"field":"attacker_characteristics_types","op":"contains_any","value":["creature"]},
            {"field":"attacker_characteristics_subtypes","op":"contains_any","value":["dragon"]}
        ]})),
        effects: vec![json!({"op":"modify_all_matching_permanents_until_end_of_turn",
            "power":-1,"toughness":-1,"event_player_set_version":1,
            "predicate":{"zones":["battlefield"],"types_all":["creature"],"controller":"$context.defending_player"}
        })],
        capability_dependencies: ["resolution.event_player.fixed_creature_stat_set",
            "trigger.event.qualified_attack_singular","continuous.resolution.fixed_characteristics_until_end_of_turn"]
            .map(str::to_owned).to_vec(),
        ..Default::default()
    };
    let record = CardRecord::default();
    let program = CardProgram::default();
    let lower = |ability: &AbilityIR| {
        let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
        ctx.current_ability = Some(ability);
        lower_defending_creature_stats(&ctx, ability.effects[0].as_object().unwrap(), &[])
    };
    assert!(matches!(lower(&ability).unwrap(), Operation::ModifySelection { predicate, modifier }
        if predicate.controller_seat == Some(ControllerSeatBinding::DefendingPlayer)
            && modifier.power == -1 && modifier.toughness == -1));
    ability.effects[0]["predicate"]["controller"] = json!("$context.player");
    assert!(lower(&ability).is_err());
}

pub(crate) fn require_ability<'a>(ctx: &LoweringContext<'a>) -> LoweringResult<&'a AbilityIR> {
    ctx.current_ability
        .ok_or_else(|| err("effect lowering requires an active ability context"))
}

pub(crate) fn req_str<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a str> {
    str_field(map, key).ok_or_else(|| err(format!("field `{key}` must be a string")))
}

fn as_i32(value: &Value) -> Option<i32> {
    value.as_i64().and_then(|v| i32::try_from(v).ok())
}

fn is_event_zone(ctx: &LoweringContext<'_>, event: &str, zone: &str) -> bool {
    ctx.current_ability
        .is_some_and(|ab| ab.event == event && ab.active_zone == zone)
}

pub(crate) fn build_modifier(power: i32, toughness: i32, keywords: Vec<Keyword>) -> LoweringResult<Modifier> {
    build_modifier_with_protection(power, toughness, keywords, Vec::new())
}

fn build_modifier_with_protection(
    power: i32,
    toughness: i32,
    keywords: Vec<Keyword>,
    protection: Vec<ProtectionQuality>,
) -> LoweringResult<Modifier> {
    let modifier = Modifier {
        granted_abilities: Vec::new(),
        power,
        toughness,
        keywords,
        remove_keywords: Vec::new(),
        protection,
    };
    if !modifier.is_valid() {
        return Err(err(
            "modifier must change stats or grant unique keywords/protection",
        ));
    }
    Ok(modifier)
}

/// Extract closed V6+ color protection qualities from `ability_fragments`.
///
/// Only accepts an array of exact `{ "kind": "protection", "value": { "quality": "W"|"U"|"B"|"R"|"G", "quality_kind": "color", "schema_version": 1 } }`
/// entries with unique colors; any other fragment shape fails closed.
fn extract_protection_ability_fragments(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<Vec<ProtectionQuality>> {
    let Some(raw) = map.get("ability_fragments") else {
        return Ok(Vec::new());
    };
    if raw.is_null() {
        return Ok(Vec::new());
    }
    let arr = raw.as_array().ok_or_else(|| {
        err("source modifier field `ability_fragments` requires an extended Modifier override primitive")
    })?;
    if arr.is_empty() {
        return Ok(Vec::new());
    }
    if schema_version < 6 {
        return Err(err(
            "source modifier field `ability_fragments` requires schema version 6+ for Modifier.protection",
        ));
    }
    let mut protection = Vec::with_capacity(arr.len());
    for item in arr {
        let obj = item.as_object().ok_or_else(|| {
            err("source modifier field `ability_fragments` requires an extended Modifier override primitive")
        })?;
        if obj.len() != 2 || str_field(obj, "kind") != Some("protection") {
            return Err(err(
                "source modifier field `ability_fragments` requires an extended Modifier override primitive",
            ));
        }
        let val = obj.get("value").and_then(Value::as_object).ok_or_else(|| {
            err("source modifier field `ability_fragments` requires an extended Modifier override primitive")
        })?;
        if val.len() != 3
            || val.get("schema_version").and_then(Value::as_u64) != Some(1)
            || str_field(val, "quality_kind") != Some("color")
        {
            return Err(err(
                "source modifier field `ability_fragments` requires an extended Modifier override primitive",
            ));
        }
        let color = match str_field(val, "quality") {
            Some("W") => ManaColor::White,
            Some("U") => ManaColor::Blue,
            Some("B") => ManaColor::Black,
            Some("R") => ManaColor::Red,
            Some("G") => ManaColor::Green,
            _ => {
                return Err(err(
                    "source modifier field `ability_fragments` requires an extended Modifier override primitive",
                ));
            }
        };
        let quality = ProtectionQuality::Color(color);
        if protection.contains(&quality) {
            return Err(err(
                "source modifier field `ability_fragments` contains duplicate protection color",
            ));
        }
        protection.push(quality);
    }
    Ok(protection)
}

fn optional_modifier_keywords(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<Vec<Keyword>> {
    match map.get("keywords") {
        Some(Value::Null) if schema_version >= 6 => Ok(Vec::new()),
        Some(value) => lower_modifier_keywords(value, schema_version),
        None if schema_version >= 6 => Ok(Vec::new()),
        None => Err(err(
            "modifier requires `keywords` field prior to schema version 6",
        )),
    }
}

/// Reject dynamic `power`/`toughness` operands on `Operation::ModifySource` / `Operation::ModifyTarget`
/// with a precise gap message naming the operand `kind`/`origin`.
pub(crate) fn is_turned_face_up_creature_growth(ability: &crate::lowering::input::AbilityIR) -> bool {
    use serde_json::json;
    ability.event == "permanent.turned_face_up" && ability.active_zone == "battlefield"
        && ability.target_schema.is_none() && ability.modes.is_empty()
        && ability.event_condition.as_ref() == Some(&json!({
            "field":"controller","op":"eq","value":"$source.controller"
        }))
        && ability.effects == [json!({
            "card":"$context.card","op":"modify_stats_until_end_of_turn",
            "power":2,"toughness":2,"turned_face_up_creature_pump":1,
            "target_condition":{"has_any_counter":false,"queries_any":[{
                "colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
                "excluded_types":[],"include_phased_out":false,"keywords_all":[],
                "known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],
                "tapped":null,"token":null,"types_all":["creature"],"types_any":[],
                "zones":["battlefield"]
            }]}
        })]
        && ["continuous.resolution.fixed_characteristics_until_end_of_turn",
            "continuous.resolution.temporary_target_interactions","trigger.effect.fixed_event",
            "trigger.event.normalized_public_action","trigger.placement.apnap"]
            .into_iter().all(|cap| ability.has_capability(cap))
}

/// Lower closed V6+ `modify_stats_until_end_of_turn` targeting the source Aura/Equipment's
/// attached permanent into [`Operation::ModifySourceAttachment`].
///
/// Matches `effects/admission.rs` (`version >= 6`, untargeted activated or triggered ability on
/// the battlefield, valid static `Modifier`) and `effects.rs` (`resolve_attached_permanent`
/// with `required_types: &[]`, so only `required_card_type == "permanent"` is lossless).
fn try_lower_source_attachment_stats_w9(
    ctx: &LoweringContext<'_>,
    ab: &AbilityIR,
    op: &str,
    map: &Map<String, Value>,
    card_obj: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    if str_field(card_obj, "kind") != Some("source_attachment") {
        return Ok(None);
    }
    if ctx.schema_version < 6 {
        return Err(err(
            "source_attachment modifier requires schema version 6+ on Operation::ModifySourceAttachment",
        ));
    }
    if op != "modify_stats_until_end_of_turn" {
        return Err(err(format!(
            "source_attachment modifier only supports `modify_stats_until_end_of_turn`, got `{op}`"
        )));
    }
    if !targets.is_empty() {
        return Err(err(
            "source_attachment modifier requires an untargeted ability on Operation::ModifySourceAttachment",
        ));
    }
    if ab.active_zone != "battlefield" || ab.event == "resolve" {
        return Err(err(
            "source_attachment modifier requires a battlefield activated or triggered ability on Operation::ModifySourceAttachment",
        ));
    }
    require_exact_keys(map, &["op", "card", "power", "toughness"])?;
    require_exact_keys(
        card_obj,
        &["kind", "relation", "required_card_type", "schema_version"],
    )?;
    if card_obj.get("schema_version").and_then(Value::as_i64) != Some(2) {
        return Err(err(
            "source_attachment modifier requires `card.schema_version == 2` on Operation::ModifySourceAttachment",
        ));
    }
    if str_field(card_obj, "required_card_type") != Some("permanent") {
        return Err(err(
            "source_attachment modifier requires `card.required_card_type == \"permanent\"` on Operation::ModifySourceAttachment",
        ));
    }
    let relation = match str_field(card_obj, "relation") {
        Some("enchanted_object") => SourceAttachmentRelation::EnchantedObject,
        Some("equipped_object") => SourceAttachmentRelation::EquippedObject,
        other => {
            return Err(err(format!(
                "unsupported source_attachment relation {other:?} on Operation::ModifySourceAttachment"
            )));
        }
    };
    let power = require_fixed_stat_or_gap(map, "power", op)?;
    let toughness = require_fixed_stat_or_gap(map, "toughness", op)?;
    let modifier = build_modifier(power, toughness, Vec::new())?;
    Ok(Some(Operation::ModifySourceAttachment {
        relation,
        modifier,
    }))
}

fn require_fixed_stat_or_gap(
    map: &Map<String, Value>,
    field: &str,
    op_label: &str,
) -> LoweringResult<i32> {
    let value = req_field(map, field)?;
    if let Some(n) = as_i32(value) {
        return Ok(n);
    }
    if let Some(obj) = value.as_object() {
        let kind = str_field(obj, "kind").unwrap_or("unknown");
        let origin = str_field(obj, "origin").unwrap_or("none");
        return Err(err(format!(
            "{op_label} dynamic `{field}` operand (kind={kind}, origin={origin}) requires AmountExpr on Operation::ModifySource/ModifyTarget"
        )));
    }
    exact_i32(value, field)
}

/// Check override fields that `Modifier` cannot represent (Layers 4/5/6-removal/7b/permissions).
fn reject_modifier_override_fields(map: &Map<String, Value>) -> LoweringResult<()> {
    for override_field in [
        "base_power",
        "base_toughness",
        "set_card_types",
        "set_subtypes",
        "set_colors",
    ] {
        if map.get(override_field).is_some_and(|v| !v.is_null()) {
            return Err(err(format!(
                "source modifier field `{override_field}` requires an extended Modifier override primitive"
            )));
        }
    }
    for unsupported in ["permission", "remove_keywords"] {
        if map.contains_key(unsupported) {
            return Err(err(format!(
                "source modifier field `{unsupported}` requires an extended Modifier override primitive"
            )));
        }
    }
    for unsupported in ["color_mode", "colors", "subtype_set_result"] {
        if map.get(unsupported).is_some_and(|v| !v.is_null()) {
            return Err(err(format!(
                "source modifier field `{unsupported}` requires an extended Modifier override primitive"
            )));
        }
    }
    if map.contains_key("factor") || map.contains_key("stat") {
        return Err(err(
            "stat-multiplier modifier (`factor`/`stat`) requires a multiplier primitive on Modifier",
        ));
    }
    if map.contains_key("schema_version")
        && map.get("power").is_none()
        && map.get("toughness").is_none()
        && map.get("characteristics").is_none()
        && map.get("keywords").is_none()
        && map.get("ability_fragments").is_none()
    {
        return Err(err(
            "power/toughness switch modifier requires a dedicated P/T switch primitive",
        ));
    }
    Ok(())
}

// ============================================================================
// Public Wave-9 handlers (matching `instructions.rs::Handler`)
// ============================================================================

/// Lower `modify_stats` / `modify_stats_until_end_of_turn` / `modify_source` /
/// `apply_source_characteristics_until_end_of_turn` into [`Operation::ModifySource`] or
/// [`Operation::ModifyTarget`], failing closed on dynamic stats or Layer 4/5/6/7b overrides.
pub(crate) fn lower_source_or_target_stats_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        return Err(err("modifier instruction requires schema version 3+"));
    }
    let ab = require_ability(ctx)?;
    let op = req_str(map, "op")?;
    // Single-target `cards: "$targets"` with `maximum_targets: 1` (exact count: 1 only; fail closed on `up_to`).
    if !map.contains_key("card") && str_field(map, "cards") == Some("$targets") {
        reject_modifier_override_fields(map)?;
        let protection = extract_protection_ability_fragments(map, ctx.schema_version)?;
        if map
            .get("while_source_remains_tapped")
            .and_then(Value::as_bool)
            == Some(true)
        {
            return Err(err(
                "modifier with `while_source_remains_tapped` requires a tapped-source duration primitive on Operation::ModifyTarget",
            ));
        }
        if map
            .get("until_controller_next_turn")
            .and_then(Value::as_bool)
            == Some(true)
        {
            return Err(err(
                "modifier with `until_controller_next_turn` requires a non-EOT duration primitive on Operation::ModifyTarget",
            ));
        }
        if map.contains_key("announced_target_count") {
            return Err(err(
                "modifier with `announced_target_count` requires multi-target modifier support on Operation::ModifyTarget",
            ));
        }
        if ctx.schema_version >= 6 {
            if let Some(dur) = map.get("duration") {
                if !matches!(dur.as_str(), Some("end_of_turn" | "until_end_of_turn")) {
                    return Err(err(
                        "modifier `duration` must be `end_of_turn` or `until_end_of_turn`",
                    ));
                }
            }
        }
        let max_targets = map.get("maximum_targets").and_then(as_i32);
        if max_targets != Some(1) {
            return Err(err(format!(
                "multi-target `cards: \"$targets\"` modifier (maximum_targets={max_targets:?}) requires multi-target support on Operation::ModifyTarget"
            )));
        }
        if targets.len() != 1 {
            return Err(err(
                "single-target `cards: \"$targets\"` modifier requires exactly one target slot",
            ));
        }
        if let Some(ts) = ab.target_schema.as_ref().and_then(Value::as_object) {
            for opt_field in ["up_to", "count_parameter", "support_source_context"] {
                if ts.contains_key(opt_field) {
                    return Err(err(format!(
                        "single-target `cards: \"$targets\"` modifier with `{opt_field}` cannot fake optional targeting as mandatory on Operation::ModifyTarget"
                    )));
                }
            }
        }
        let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
        let allow_omitted_stats =
            ctx.schema_version >= 6 && (!keywords.is_empty() || !protection.is_empty());
        let power = match map.get("power") {
            None | Some(Value::Null) if allow_omitted_stats => 0,
            Some(_) => require_fixed_stat_or_gap(map, "power", op)?,
            None => return Err(err("missing required field `power`")),
        };
        let toughness = match map.get("toughness") {
            None | Some(Value::Null) if allow_omitted_stats => 0,
            Some(_) => require_fixed_stat_or_gap(map, "toughness", op)?,
            None => return Err(err("missing required field `toughness`")),
        };
        return Ok(Operation::ModifyTarget {
            target: 0,
            modifier: build_modifier_with_protection(power, toughness, keywords, protection)?,
            condition: None,
        });
    }

    // Selection-bound characteristics override (`predicate` without `card`, e.g., Greensleeves).
    if !map.contains_key("card") && map.contains_key("predicate") {
        if let Some(char_val) = map.get("characteristics") {
            reject_modifier_override_fields(map)?;
            if !extract_protection_ability_fragments(map, ctx.schema_version)?.is_empty() {
                return Err(err(
                    "source modifier field `ability_fragments` requires an extended Modifier override primitive",
                ));
            }
            if let Some(op) =
                try_lower_characteristics_override_v6(ctx, ab, map, char_val, targets, None)?
            {
                return Ok(op);
            }
        }
    }

    let card_val = req_field(map, "card")?;
    let Some(card) = card_val.as_str() else {
        if let Some(obj) = card_val.as_object() {
            if let Some(source_attachment_op) =
                try_lower_source_attachment_stats_w9(ctx, ab, op, map, obj, targets)?
            {
                return Ok(source_attachment_op);
            }
            let kind = str_field(obj, "kind").unwrap_or("unknown");
            return Err(err(format!(
                "modifier `card` selector object (kind={kind}) is not representable on Operation::ModifySource/ModifyTarget"
            )));
        }
        return Err(err("modifier field `card` must be a string"));
    };

    reject_modifier_override_fields(map)?;
    let protection = extract_protection_ability_fragments(map, ctx.schema_version)?;

    if card == "$event.permanent_object" {
        return Err(err(
            "modifier targeting `$event.permanent_object` requires an event-object binding on Operation",
        ));
    }

    if ctx.schema_version >= 6 {
        if let Some(dur) = map.get("duration") {
            if !matches!(dur.as_str(), Some("end_of_turn" | "until_end_of_turn")) {
                return Err(err(
                    "modifier `duration` must be `end_of_turn` or `until_end_of_turn`",
                ));
            }
        }
    }

    // Handle `characteristics` wrapper: first check closed V6 subtype overlay,
    // otherwise fall back to keywords-only (no layer 4/5/7b overrides).
    if let Some(char_val) = map.get("characteristics") {
        if !protection.is_empty() {
            return Err(err(
                "source modifier field `ability_fragments` requires an extended Modifier override primitive",
            ));
        }
        if let Some(op) = try_lower_target_subtype_characteristics_v6(ctx, map, targets)? {
            return Ok(op);
        }
        if let Some(op) =
            try_lower_characteristics_override_v6(ctx, ab, map, char_val, targets, Some(card))?
        {
            return Ok(op);
        }
        let keywords = extract_characteristics_keywords_only(char_val, ctx.schema_version)?;
        let modifier = build_modifier(0, 0, keywords)?;
        if card == "$target.0" {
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
            return Ok(Operation::ModifyTarget {
                target: 0,
                modifier,
                condition: None,
            });
        }
        if matches!(card, "$source.zone_object" | "$source") {
            if !targets.is_empty() {
                return Err(err("source modifier cannot carry unsupported targets"));
            }
            let source_zone_ok = ab.active_zone == "battlefield"
                || (ctx.schema_version >= 6 && ab.event == "activate");
            if !source_zone_ok || ab.event == "resolve" {
                return Err(err(
                    "source characteristics modifier requires a battlefield non-resolve ability or V6 activation",
                ));
            }
            return Ok(Operation::ModifySource { modifier });
        }
        return Err(err(format!("unsupported modifier `card` binding `{card}`")));
    }

    // Source-bound modifier (`$source.zone_object` or V6 `$source`).
    if card == "$source.zone_object"
        || (op == "modify_source" && card == "$source")
        || (ctx.schema_version >= 6 && card == "$source")
    {
        let source_zone_ok =
            ab.active_zone == "battlefield" || (ctx.schema_version >= 6 && ab.event == "activate");
        if !source_zone_ok || ab.event == "resolve" {
            return Err(err(
                "source characteristics modifier requires a battlefield non-resolve ability or V6 activation",
            ));
        }
        if !targets.is_empty() {
            return Err(err("source modifier cannot carry unsupported targets"));
        }
        if !protection.is_empty()
            && map.get("exclude_source").and_then(Value::as_bool) == Some(true)
        {
            return Err(err(
                "source modifier with `exclude_source: true` requires source-exclusion semantics",
            ));
        }
        if !protection.is_empty() && map.get("printed_only").and_then(Value::as_bool) == Some(true)
        {
            return Err(err(
                "source modifier with `printed_only: true` requires a printed-only modifier flag on Modifier",
            ));
        }
        let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
        let allow_omitted_stats =
            ctx.schema_version >= 6 && (!keywords.is_empty() || !protection.is_empty());
        let power = match map.get("power") {
            None | Some(Value::Null) if allow_omitted_stats => 0,
            Some(_) => require_fixed_stat_or_gap(map, "power", op)?,
            None => return Err(err("missing required field `power`")),
        };
        let toughness = match map.get("toughness") {
            None | Some(Value::Null) if allow_omitted_stats => 0,
            Some(_) => require_fixed_stat_or_gap(map, "toughness", op)?,
            None => return Err(err("missing required field `toughness`")),
        };
        return Ok(Operation::ModifySource {
            modifier: build_modifier_with_protection(power, toughness, keywords, protection)?,
        });
    }

    // Target-bound modifier (`$target.0`). May be followed by operations using other target slots
    // (e.g., two-target pump-then-fight spells where `target: 0` is modified before `$target.1`).
    if card != "$target.0" || targets.is_empty() {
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
    let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
    let allow_omitted_stats =
        ctx.schema_version >= 6 && (!keywords.is_empty() || !protection.is_empty());
    let power = match map.get("power") {
        None | Some(Value::Null) if allow_omitted_stats => 0,
        Some(_) => require_fixed_stat_or_gap(map, "power", op)?,
        None => return Err(err("missing required field `power`")),
    };
    let toughness = match map.get("toughness") {
        None | Some(Value::Null) if allow_omitted_stats => 0,
        Some(_) => require_fixed_stat_or_gap(map, "toughness", op)?,
        None => return Err(err("missing required field `toughness`")),
    };
    let modifier = build_modifier_with_protection(power, toughness, keywords, protection)?;

    if !map.contains_key("target_condition") {
        return Ok(Operation::ModifyTarget {
            target: 0,
            modifier,
            condition: None,
        });
    }
    let predicate = lower_target_condition(ctx, req_field(map, "target_condition")?)?;
    Ok(Operation::ModifyTarget {
        target: 0,
        modifier,
        condition: Some(predicate),
    })
}

/// Lower `modify_selection` / `modify_all_matching_permanents_until_end_of_turn` into
/// [`Operation::ModifySelection`] or [`Operation::ModifySelectionDynamic`].
pub(crate) fn lower_selection_modifier_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if !targets.is_empty() {
        return Err(err(
            "selection modifier with targets requires target-bound predicate support on Operation::ModifySelection",
        ));
    }
    let has_keywords = map.contains_key("keywords");
    if has_keywords || ctx.schema_version < 6 {
        require_exact_keys(map, &["op", "predicate", "power", "toughness", "keywords"])?;
    } else {
        require_exact_keys(map, &["op", "predicate", "power", "toughness"])?;
    }

    let allow_v6_pred = ctx.schema_version >= 6;
    if map["power"].is_object() || map["toughness"].is_object() {
        let dynamic_source_ok = is_spell_source(ctx)
            || is_event_zone(ctx, "permanent.enter.self", "battlefield")
            || is_event_zone(ctx, "permanent.enter", "battlefield")
            || is_event_zone(ctx, "creature.attacks", "battlefield")
            || is_event_zone(ctx, "activate", "battlefield")
            || is_event_zone(ctx, "spell.cast", "battlefield")
            || is_event_zone(ctx, "step.begin", "battlefield");
        if ctx.schema_version < 6 || !dynamic_source_ok {
            return Err(err(
                "dynamic selection modifier requires a V6 resolving spell or admitted battlefield ability",
            ));
        }
        let amount = if map["power"]
            .as_object()
            .and_then(|o| str_field(o, "origin"))
            == Some("public_characteristic_aggregate")
        {
            if !has_all_caps(
                ctx,
                &[
                    "continuous.resolution.fixed_characteristics_until_end_of_turn",
                    "quantity_expression.public_characteristic_aggregate",
                    "quantity_expression.scalar_effect_amount",
                ],
            ) {
                return Err(err(
                    "dynamic selection modifier lacks aggregate capabilities",
                ));
            }
            lower_paired_stat_aggregate(&map["power"], &map["toughness"], ctx.schema_version)?
        } else if map["power"] == map["toughness"] {
            if !ctx.has_capability("continuous.resolution.fixed_characteristics_until_end_of_turn")
            {
                return Err(err(
                    "dynamic selection modifier lacks continuous capability",
                ));
            }
            let lowered =
                lower_amount_with_bindings(&map["power"], None, None, ctx.schema_version)?;
            match &lowered {
                AmountExpr::Captured(BoundAmountRef::AnnouncedX) => require_announced_x(ctx)?,
                AmountExpr::SourceStat { .. } | AmountExpr::PublicQuery { .. } => {}
                _ => {
                    return Err(err(
                        "dynamic selection modifier requires aggregate, public query, source stat, or announced X",
                    ));
                }
            }
            lowered
        } else {
            return Err(err(
                "asymmetric dynamic selection modifier requires separate power/toughness AmountExpr on Operation::ModifySelectionDynamic",
            ));
        };
        let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
        let predicate = lower_object_predicate_ext(
            &map["predicate"],
            Some(&[Zone::Battlefield]),
            None,
            None,
            ctx.schema_version,
            allow_v6_pred,
            allow_v6_pred,
            allow_v6_pred,
        )?;
        return Ok(Operation::ModifySelectionDynamic {
            predicate,
            amount,
            keywords,
        });
    }

    let power = exact_i32(req_field(map, "power")?, "power")?;
    let toughness = exact_i32(req_field(map, "toughness")?, "toughness")?;
    let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
    let predicate = lower_object_predicate_ext(
        &map["predicate"],
        None,
        None,
        None,
        ctx.schema_version,
        allow_v6_pred,
        allow_v6_pred,
        allow_v6_pred,
    )?;
    Ok(Operation::ModifySelection {
        predicate,
        modifier: build_modifier(power, toughness, keywords)?,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord, FaceIR};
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
    fn lowers_fixed_source_and_target_stats() {
        let ab_act = ability_with("activate", "battlefield", &[], &[]);
        let op = run(
            6,
            &ab_act,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$source.zone_object",
                "power": 2,
                "toughness": 1,
                "keywords": ["Trample"],
                "duration": "until_end_of_turn"
            }),
            &[],
            lower_source_or_target_stats_w9,
        )
        .expect("fixed source modifier should lower");
        match op {
            Operation::ModifySource { modifier } => {
                assert_eq!(modifier.power, 2);
                assert_eq!(modifier.toughness, 1);
                assert_eq!(modifier.keywords, vec![Keyword::Trample]);
            }
            other => panic!("unexpected op: {other:?}"),
        }

        let ab_spell = ability_with("resolve", "stack", &[], &[]);
        let op = run(
            6,
            &ab_spell,
            json!({
                "op": "modify_stats_until_end_of_turn",
                "card": "$target.0",
                "power": 3,
                "toughness": 3
            }),
            &[TargetRequirement::Creature],
            lower_source_or_target_stats_w9,
        )
        .expect("fixed target modifier should lower");
        match op {
            Operation::ModifyTarget {
                target: 0,
                modifier,
                condition: None,
            } => {
                assert_eq!(modifier.power, 3);
                assert_eq!(modifier.toughness, 3);
            }
            other => panic!("unexpected op: {other:?}"),
        }
    }

    #[test]
    fn rejects_dynamic_power_and_override_fields_on_source_or_target_modifier() {
        let ab_act = ability_with("activate", "battlefield", &[], &[]);
        let dyn_err = run(
            6,
            &ab_act,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$source.zone_object",
                "power": {"kind": "scalar_effect_amount", "origin": "source_characteristic", "characteristic": "power"},
                "toughness": {"kind": "scalar_effect_amount", "origin": "source_characteristic", "characteristic": "power"},
                "keywords": []
            }),
            &[],
            lower_source_or_target_stats_w9,
        )
        .expect_err("dynamic source modifier must fail closed");
        assert!(dyn_err.message.contains("AmountExpr"));

        let base_pt_op = run(
            6,
            &ab_act,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$source.zone_object",
                "characteristics": {"base_power": 5, "base_toughness": 3, "keywords": ["Trample"]}
            }),
            &[],
            lower_source_or_target_stats_w9,
        )
        .expect("v6 base_power+base_toughness characteristics override should lower");
        assert_eq!(
            base_pt_op,
            Operation::ModifySourceCharacteristics {
                protection_color: None,
                base_power: Some(5),
                base_toughness: Some(3),
                card_types: None,
                colors: None,
                subtypes: None,
                keywords: vec![Keyword::Trample],
                retain_types: false,
                retain_creature_subtypes: false,
                remove_all_abilities: false,
                persistent: false,
            }
        );

        let unpaired_pt_err = run(
            6,
            &ab_act,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$source.zone_object",
                "characteristics": {"base_power": 5, "keywords": ["Trample"]}
            }),
            &[],
            lower_source_or_target_stats_w9,
        )
        .expect_err("unpaired base_power must fail closed");
        assert!(unpaired_pt_err.message.contains("base_power"));

        let v5_char_err = run(
            5,
            &ab_act,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$source.zone_object",
                "characteristics": {"base_power": 5, "base_toughness": 3, "keywords": ["Trample"]}
            }),
            &[],
            lower_source_or_target_stats_w9,
        )
        .expect_err("v5 characteristics override must fail closed");
        assert!(v5_char_err.message.contains("schema version 6+"));

        let perm_err = run(
            6,
            &ab_act,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$source.zone_object",
                "power": 0,
                "toughness": 0,
                "permission": "can_attack_with_defender"
            }),
            &[],
            lower_source_or_target_stats_w9,
        )
        .expect_err("permission field must fail closed");
        assert!(perm_err.message.contains("permission"));
    }

    #[test]
    fn lowers_exact_single_target_cards_targets_and_rejects_up_to_or_riders() {
        let mut ab_exact = ability_with("activate", "battlefield", &[], &[]);
        ab_exact.target_schema = Some(json!({
            "categories": ["permanent"],
            "count": 1,
            "types_any": ["creature"],
            "zones": ["battlefield"]
        }));
        let op = run(
            6,
            &ab_exact,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "cards": "$targets",
                "maximum_targets": 1,
                "power": 3,
                "toughness": 3,
                "keywords": ["Trample"],
                "schema_version": 6
            }),
            &[TargetRequirement::Creature],
            lower_source_or_target_stats_w9,
        )
        .expect("exact count=1 cards=$targets should lower");
        match op {
            Operation::ModifyTarget {
                target: 0,
                modifier,
                condition: None,
            } => {
                assert_eq!(modifier.power, 3);
                assert_eq!(modifier.toughness, 3);
                assert_eq!(modifier.keywords, vec![Keyword::Trample]);
            }
            other => panic!("unexpected op: {other:?}"),
        }

        let mut ab_up_to = ability_with("activate", "battlefield", &[], &[]);
        ab_up_to.target_schema = Some(json!({
            "categories": ["permanent"],
            "up_to": 1,
            "types_any": ["creature"],
            "zones": ["battlefield"]
        }));
        let up_to_err = run(
            6,
            &ab_up_to,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "cards": "$targets",
                "maximum_targets": 1,
                "power": 3,
                "toughness": 3,
                "keywords": ["Trample"],
                "schema_version": 6
            }),
            &[TargetRequirement::Creature],
            lower_source_or_target_stats_w9,
        )
        .expect_err("up_to: 1 must fail closed");
        assert!(up_to_err.message.contains("up_to"));

        let next_turn_err = run(
            6,
            &ab_exact,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "cards": "$targets",
                "maximum_targets": 1,
                "power": -3,
                "toughness": 0,
                "keywords": [],
                "schema_version": 6,
                "until_controller_next_turn": true
            }),
            &[TargetRequirement::Creature],
            lower_source_or_target_stats_w9,
        )
        .expect_err("until_controller_next_turn must fail closed");
        assert!(next_turn_err.message.contains("until_controller_next_turn"));

        let tapped_err = run(
            6,
            &ab_exact,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "cards": "$targets",
                "maximum_targets": 1,
                "power": 2,
                "toughness": 2,
                "keywords": ["Fear"],
                "schema_version": 6,
                "while_source_remains_tapped": true
            }),
            &[TargetRequirement::Creature],
            lower_source_or_target_stats_w9,
        )
        .expect_err("while_source_remains_tapped must fail closed");
        assert!(tapped_err.message.contains("while_source_remains_tapped"));
    }

    #[test]
    fn lowers_empty_ability_fragments_target_keyword_and_rejects_printed_only() {
        let ab_act = ability_with("activate", "battlefield", &[], &[]);
        let op = run(
            6,
            &ab_act,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$target.0",
                "keywords": ["Lifelink"],
                "ability_fragments": [],
                "exclude_source": false,
                "printed_only": false,
                "schema_version": 7
            }),
            &[TargetRequirement::Creature],
            lower_source_or_target_stats_w9,
        )
        .expect("empty ability_fragments target keyword grant should lower");
        match op {
            Operation::ModifyTarget {
                target: 0,
                modifier,
                condition: None,
            } => {
                assert_eq!(modifier.power, 0);
                assert_eq!(modifier.toughness, 0);
                assert_eq!(modifier.keywords, vec![Keyword::Lifelink]);
            }
            other => panic!("unexpected op: {other:?}"),
        }

        let printed_err = run(
            6,
            &ab_act,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$target.0",
                "keywords": ["Hexproof"],
                "ability_fragments": [],
                "exclude_source": false,
                "printed_only": true,
                "schema_version": 7
            }),
            &[TargetRequirement::Creature],
            lower_source_or_target_stats_w9,
        )
        .expect_err("printed_only: true must fail closed");
        assert!(printed_err.message.contains("printed_only"));

        let excl_err = run(
            6,
            &ab_act,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$target.0",
                "keywords": ["Hexproof"],
                "ability_fragments": [],
                "exclude_source": true,
                "printed_only": false,
                "schema_version": 7
            }),
            &[TargetRequirement::Creature],
            lower_source_or_target_stats_w9,
        )
        .expect_err("exclude_source: true must fail closed");
        assert!(excl_err.message.contains("exclude_source"));
    }

    #[test]
    fn lowers_multi_target_slot_zero_modifier_and_rejects_empty_or_non_zero_slot() {
        let ab_spell = ability_with("resolve", "stack", &[], &[]);
        let op = run(
            6,
            &ab_spell,
            json!({
                "op": "modify_stats_until_end_of_turn",
                "card": "$target.0",
                "power": 2,
                "toughness": 2
            }),
            &[TargetRequirement::Creature, TargetRequirement::Creature],
            lower_source_or_target_stats_w9,
        )
        .expect("two-target spell modifying $target.0 should lower");
        match op {
            Operation::ModifyTarget {
                target: 0,
                modifier,
                condition: None,
            } => {
                assert_eq!(modifier.power, 2);
                assert_eq!(modifier.toughness, 2);
            }
            other => panic!("unexpected op: {other:?}"),
        }

        // Adjacent rejects: no target slots, or non-$target.0 binding.
        let empty_err = run(
            6,
            &ab_spell,
            json!({
                "op": "modify_stats_until_end_of_turn",
                "card": "$target.0",
                "power": 2,
                "toughness": 2
            }),
            &[],
            lower_source_or_target_stats_w9,
        )
        .expect_err("empty targets must fail closed");
        assert!(empty_err.message.contains("$target.0"));

        let slot1_err = run(
            6,
            &ab_spell,
            json!({
                "op": "modify_stats_until_end_of_turn",
                "card": "$target.1",
                "power": 2,
                "toughness": 2
            }),
            &[TargetRequirement::Creature, TargetRequirement::Creature],
            lower_source_or_target_stats_w9,
        )
        .expect_err("$target.1 must fail closed");
        assert!(slot1_err.message.contains("$target.0"));
    }

    #[test]
    fn rejects_unknown_characteristics_override_fields_with_exact_names() {
        let ab_act = ability_with("activate", "battlefield", &[], &[]);
        for (field, payload) in [
            (
                "card_type",
                json!({
                    "op": "apply_source_characteristics_until_end_of_turn",
                    "card": "$target.0",
                    "characteristics": {"card_type": "Artifact", "duration": "zone_object", "power": 0, "toughness": 0}
                }),
            ),
            (
                "basic_type",
                json!({
                    "op": "apply_source_characteristics_until_end_of_turn",
                    "card": "$target.0",
                    "characteristics": {"basic_type": "island", "duration": "until_end_of_turn"}
                }),
            ),
            (
                "land_form",
                json!({
                    "op": "apply_source_characteristics_until_end_of_turn",
                    "card": "$target.0",
                    "characteristics": {"land_form": "blue_snow_land"}
                }),
            ),
        ] {
            let err = run(
                6,
                &ab_act,
                payload,
                &[TargetRequirement::Creature],
                lower_source_or_target_stats_w9,
            )
            .expect_err("non-keyword characteristics field must fail closed");
            assert!(
                err.message.contains(field)
                    || err.message.contains("extended Modifier override primitive"),
                "unexpected error for `{field}`: {}",
                err.message
            );
        }

        let excl_err = run(
            6,
            &ab_act,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$target.0",
                "exclude_source": true,
                "characteristics": {"keywords": ["Haste"]}
            }),
            &[TargetRequirement::Creature],
            lower_source_or_target_stats_w9,
        )
        .expect_err("characteristics exclude_source: true must fail closed");
        assert!(excl_err.message.contains("exclude_source"));
    }

    #[test]
    fn lowers_color_protection_ability_fragments_and_rejects_invalid_shapes() {
        let ab_act = ability_with("activate", "battlefield", &[], &[]);
        // Keeper of Kookus shape: source gains protection from red.
        let op_src = run(
            6,
            &ab_act,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$source.zone_object",
                "keywords": [],
                "ability_fragments": [
                    {
                        "kind": "protection",
                        "value": { "quality": "R", "quality_kind": "color", "schema_version": 1 }
                    }
                ],
                "exclude_source": false,
                "printed_only": false,
                "schema_version": 7
            }),
            &[],
            lower_source_or_target_stats_w9,
        )
        .expect("Keeper of Kookus shape should lower");
        assert_eq!(
            op_src,
            Operation::ModifySource {
                modifier: build_modifier_with_protection(
                    0,
                    0,
                    Vec::new(),
                    vec![ProtectionQuality::Color(ManaColor::Red)],
                )
                .unwrap(),
            }
        );

        // Grotesque Hybrid shape: source gains flying and protection from green and white.
        let op_combo = run(
            6,
            &ab_act,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$source.zone_object",
                "keywords": ["Flying"],
                "ability_fragments": [
                    {
                        "kind": "protection",
                        "value": { "quality": "G", "quality_kind": "color", "schema_version": 1 }
                    },
                    {
                        "kind": "protection",
                        "value": { "quality": "W", "quality_kind": "color", "schema_version": 1 }
                    }
                ],
                "exclude_source": false,
                "printed_only": false,
                "schema_version": 7
            }),
            &[],
            lower_source_or_target_stats_w9,
        )
        .expect("Grotesque Hybrid shape should lower");
        assert_eq!(
            op_combo,
            Operation::ModifySource {
                modifier: build_modifier_with_protection(
                    0,
                    0,
                    vec![Keyword::Flying],
                    vec![
                        ProtectionQuality::Color(ManaColor::Green),
                        ProtectionQuality::Color(ManaColor::White),
                    ],
                )
                .unwrap(),
            }
        );

        // Eldritch Immunity $target.0 shape: protection from each color.
        let ab_spell = ability_with("resolve", "stack", &[], &[]);
        let op_tgt = run(
            6,
            &ab_spell,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$target.0",
                "keywords": [],
                "ability_fragments": [
                    { "kind": "protection", "value": { "quality": "W", "quality_kind": "color", "schema_version": 1 } },
                    { "kind": "protection", "value": { "quality": "U", "quality_kind": "color", "schema_version": 1 } },
                    { "kind": "protection", "value": { "quality": "B", "quality_kind": "color", "schema_version": 1 } },
                    { "kind": "protection", "value": { "quality": "R", "quality_kind": "color", "schema_version": 1 } },
                    { "kind": "protection", "value": { "quality": "G", "quality_kind": "color", "schema_version": 1 } }
                ],
                "exclude_source": false,
                "printed_only": false,
                "schema_version": 7
            }),
            &[TargetRequirement::Creature],
            lower_source_or_target_stats_w9,
        )
        .expect("Eldritch Immunity $target.0 shape should lower");
        assert_eq!(
            op_tgt,
            Operation::ModifyTarget {
                target: 0,
                modifier: build_modifier_with_protection(
                    0,
                    0,
                    Vec::new(),
                    vec![
                        ProtectionQuality::Color(ManaColor::White),
                        ProtectionQuality::Color(ManaColor::Blue),
                        ProtectionQuality::Color(ManaColor::Black),
                        ProtectionQuality::Color(ManaColor::Red),
                        ProtectionQuality::Color(ManaColor::Green),
                    ],
                )
                .unwrap(),
                condition: None,
            }
        );

        // Reject pre-V6.
        assert!(run(
            5,
            &ab_act,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$source.zone_object",
                "keywords": [],
                "ability_fragments": [
                    { "kind": "protection", "value": { "quality": "R", "quality_kind": "color", "schema_version": 1 } }
                ],
                "exclude_source": false,
                "printed_only": false,
                "schema_version": 7
            }),
            &[],
            lower_source_or_target_stats_w9,
        )
        .is_err());

        // Reject non-protection fragment.
        assert!(run(
            6,
            &ab_act,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$source.zone_object",
                "keywords": [],
                "ability_fragments": [{ "kind": "granted_triggered", "value": {} }],
                "exclude_source": false,
                "printed_only": false,
                "schema_version": 7
            }),
            &[],
            lower_source_or_target_stats_w9,
        )
        .is_err());

        // Reject duplicate protection color.
        assert!(run(
            6,
            &ab_act,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$source.zone_object",
                "keywords": [],
                "ability_fragments": [
                    { "kind": "protection", "value": { "quality": "R", "quality_kind": "color", "schema_version": 1 } },
                    { "kind": "protection", "value": { "quality": "R", "quality_kind": "color", "schema_version": 1 } }
                ],
                "exclude_source": false,
                "printed_only": false,
                "schema_version": 7
            }),
            &[],
            lower_source_or_target_stats_w9,
        )
        .is_err());

        // Reject printed_only / exclude_source on source protection.
        assert!(run(
            6,
            &ab_act,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$source.zone_object",
                "keywords": [],
                "ability_fragments": [
                    { "kind": "protection", "value": { "quality": "R", "quality_kind": "color", "schema_version": 1 } }
                ],
                "exclude_source": true,
                "printed_only": false,
                "schema_version": 7
            }),
            &[],
            lower_source_or_target_stats_w9,
        )
        .is_err());
        assert!(run(
            6,
            &ab_act,
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$source.zone_object",
                "keywords": [],
                "ability_fragments": [
                    { "kind": "protection", "value": { "quality": "R", "quality_kind": "color", "schema_version": 1 } }
                ],
                "exclude_source": false,
                "printed_only": true,
                "schema_version": 7
            }),
            &[],
            lower_source_or_target_stats_w9,
        )
        .is_err());
    }

    #[test]
    fn lowers_source_attachment_modify_stats_and_rejects_invalid_shapes() {
        let enchanted_card = json!({
            "kind": "source_attachment",
            "relation": "enchanted_object",
            "required_card_type": "permanent",
            "schema_version": 2
        });
        let equipped_card = json!({
            "kind": "source_attachment",
            "relation": "equipped_object",
            "required_card_type": "permanent",
            "schema_version": 2
        });

        let act_ab = ability_with("activate", "battlefield", &[], &[]);
        let trig_ab = ability_with("land.enter", "battlefield", &[], &[]);
        let spell_ab = ability_with("resolve", "stack", &[], &[]);

        // Activated Aura: enchanted_object +1/+0 (e.g. Firebreathing).
        let op_aura = run(
            6,
            &act_ab,
            json!({
                "op": "modify_stats_until_end_of_turn",
                "card": enchanted_card.clone(),
                "power": 1,
                "toughness": 0
            }),
            &[],
            lower_source_or_target_stats_w9,
        )
        .expect("activated enchanted_object stats should lower");
        assert_eq!(
            op_aura,
            Operation::ModifySourceAttachment {
                relation: SourceAttachmentRelation::EnchantedObject,
                modifier: build_modifier(1, 0, Vec::new()).unwrap(),
            }
        );

        // Triggered Equipment: equipped_object +2/+2 (e.g. Adventuring Gear).
        let op_equip = run(
            6,
            &trig_ab,
            json!({
                "op": "modify_stats_until_end_of_turn",
                "card": equipped_card.clone(),
                "power": 2,
                "toughness": 2
            }),
            &[],
            lower_source_or_target_stats_w9,
        )
        .expect("triggered equipped_object stats should lower");
        assert_eq!(
            op_equip,
            Operation::ModifySourceAttachment {
                relation: SourceAttachmentRelation::EquippedObject,
                modifier: build_modifier(2, 2, Vec::new()).unwrap(),
            }
        );

        // Reject dynamic stat (e.g. Demonspine Whip cast_x_effect_amount).
        assert!(run(
            6,
            &act_ab,
            json!({
                "op": "modify_stats_until_end_of_turn",
                "card": equipped_card.clone(),
                "power": { "coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1 },
                "toughness": 0
            }),
            &[],
            lower_source_or_target_stats_w9,
        )
        .is_err());

        // Reject required_card_type != "permanent" (runtime passes required_types: &[]).
        assert!(run(
            6,
            &act_ab,
            json!({
                "op": "modify_stats_until_end_of_turn",
                "card": {
                    "kind": "source_attachment",
                    "relation": "enchanted_object",
                    "required_card_type": "creature",
                    "schema_version": 2
                },
                "power": 1,
                "toughness": 0
            }),
            &[],
            lower_source_or_target_stats_w9,
        )
        .is_err());

        // Reject resolve/stack frame, targets, and schema version < 6.
        assert!(run(
            6,
            &spell_ab,
            json!({
                "op": "modify_stats_until_end_of_turn",
                "card": enchanted_card.clone(),
                "power": 1,
                "toughness": 0
            }),
            &[],
            lower_source_or_target_stats_w9,
        )
        .is_err());
        assert!(run(
            6,
            &act_ab,
            json!({
                "op": "modify_stats_until_end_of_turn",
                "card": enchanted_card.clone(),
                "power": 1,
                "toughness": 0
            }),
            &[TargetRequirement::Creature],
            lower_source_or_target_stats_w9,
        )
        .is_err());
        assert!(run(
            5,
            &act_ab,
            json!({
                "op": "modify_stats_until_end_of_turn",
                "card": enchanted_card,
                "power": 1,
                "toughness": 0
            }),
            &[],
            lower_source_or_target_stats_w9,
        )
        .is_err());
    }

}


pub(super) fn lower_other_attacking_creatures_source_power(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::{
        CardType, ObjectPredicate, quantity::{AmountExpr, EffectiveStat, ObjectRead},
        object_predicate::CombatStateFilter,
    };

    let node = serde_json::json!({
        "op":"modify_all_matching_permanents_until_end_of_turn","other_attackers_source_power_version":1
    });
    let condition = serde_json::json!({"field":"card","op":"eq","value":"$source.ref"});
    let root = serde_json::json!({"op":"offer_optional_effect","player":"$controller","effects":[node]});
    let ability = require_ability(ctx)?;
    if ctx.schema_version < 6 || !targets.is_empty() || ctx.current_mode.is_some()
        || !ctx.has_instruction_children() || ctx.current_instruction_index != Some(0)
        || !crate::lowering::context::is_event_zone(ctx, "creature.attacks", "battlefield")
        || ability.target_schema.is_some() || ability.event_condition.as_ref() != Some(&condition)
        || ability.effects.as_slice() != [root.clone()]
        || root["effects"][0].as_object() != Some(map)
        || !has_all_caps(ctx, &[
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "effect.choice.optional_fixed", "quantity_expression.scalar_effect_amount",
            "trigger.effect.fixed_event", "trigger.event.normalized_self_attack",
        ])
    {
        return Err(err("other-attacker modifier requires its exact optional self-attack context"));
    }
    Ok(Operation::ModifySelectionDynamic {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            combat_state: Some(CombatStateFilter::Attacking), exclude_source: true,
            ..Default::default()
        },
        amount: AmountExpr::SourceStat {
            characteristic: EffectiveStat::Power, read: ObjectRead::CurrentOrDeparture,
        },
        keywords: Vec::new(),
    })
}
