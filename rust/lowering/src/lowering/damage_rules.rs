//! Lower static damage replacement (add/multiply), prevention (fixed/all), and
//! damage-prevention prohibition rules into `_np_rules_native::game::artifacts::damage_rules::*`.

use serde_json::{Map, Value};

use super::context::{
    LoweringContext, LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_i32,
    exact_str, is_version_one, mana_color_from_symbol, require_keys,
};
use super::input::AbilityIR;
use _np_rules_native::game::artifacts::damage_rules::{
    DamagePreventionAftermath, DamageRecipientPredicate, DamageRule, LinkedPrevention, PreventionProhibition,
    PreventionProhibitionScope,
};
use _np_rules_native::game::artifacts::object_predicate::{
    CombatStateFilter, ControllerRelation, CounterMinimumFilter, ObjectPredicate, ObjectStatePredicate,
};
use _np_rules_native::game::artifacts::{AbilityKind, CardType, ManaColor};
use _np_rules_native::game::state::Zone;

const EVENT_DAMAGE: &str = "damage";
const EVENT_PERMISSION: &str = "damage.permission";

const HANDLER_QUANTITY_V1: &str = "replacement.damage.quantity.v1";
const HANDLER_QUANTITY_V2: &str = "replacement.damage.quantity.v2";
const HANDLER_SOURCE_QUALIFIED_DOUBLE_V1: &str = "replacement.damage.source_qualified_double.v1";
const HANDLER_EQUIPPED_DOUBLE_DEALT: &str = "replacement.damage.equipped_combat_double_dealt.v1";
const HANDLER_EQUIPPED_DOUBLE_RECEIVED: &str = "replacement.damage.equipped_combat_double_received.v1";
const HANDLER_ENCHANTED_DOUBLE_DEALT: &str = "replacement.damage.attached_creature_combat_double.v1";
const HANDLER_RED_OR_ARTIFACT_BONUS_V1: &str = "replacement.damage.red-or-artifact-bonus.v1";
const HANDLER_PREVENT_FIXED_V1: &str = "prevention.damage.fixed.v1";
const HANDLER_PREVENT_FIXED_V2: &str = "prevention.damage.fixed.v2";
const HANDLER_PREVENT_UNTAPPED_V3: &str = "prevention.damage.fixed.untapped.v3";
const HANDLER_PREVENT_EQUIPPED_V4: &str = "prevention.damage.fixed.equipped.v4";
const HANDLER_PREVENT_SELF_COUNTER_V1: &str = "prevention.damage.fixed-self-counter.v1";
const HANDLER_REDIRECT_TO_SOURCE_V1: &str = "replacement.damage.redirect_to_source.v1";
const HANDLER_REDIRECT_TO_SOURCE_HYPHEN_V1: &str = "replacement.damage.redirect-to-source.v1";
const HANDLER_REDIRECT_TO_ENCHANTED_V1: &str = "replacement.damage.redirect-to-enchanted-creature.v1";
const HANDLER_REDIRECT_TO_EQUIPPED_V1: &str = "replacement.damage.redirect-to-equipped-creature.v1";
const HANDLER_PREVENT_FIXED_REMAINDER_V1: &str = "prevention.damage.fixed_remainder.v1";
const HANDLER_PREVENT_SELF_THRESHOLD_V4: &str = "prevention.damage.fixed.self_threshold.v4";
const HANDLER_QUANTITY_CHOSEN_PLAYER_V3: &str = "replacement.damage.quantity.chosen-player.v3";
const HANDLER_PREVENT_NONCOMBAT_LIFE_GAIN_V1: &str = "prevention.damage.noncombat_life_gain.v1";
const HANDLER_PREVENT_CONTROLLER_TWICE_MILL_V1: &str = "prevention.damage.controller-twice-mill.v1";
const HANDLER_PREVENT_OPPONENTS_MILL_V1: &str = "prevention.damage.source-controller-opponents-mill.v1";
const HANDLER_PREVENT_OTHER_CREATURE_COUNTERS_V1: &str =
    "prevention.damage.other_controlled_creature_counters.v1";
const HANDLER_REPLACE_SELF_COMBAT_COUNTERS_MILL_V1: &str =
    "replacement.damage.self-combat-counters-mill.v1";
const HANDLER_PREVENT_ALL_V1: &str = "prevention.damage.all.v1";
const HANDLER_PROHIBITION: &str = "damage.prevention.prohibition.v1";

const CAP_PROHIBITION: &str = "damage.prevention.prohibition.static";
const CAP_PROHIBITION_ALL_COMBAT: &str = "damage.prevention.prohibition.all_combat";
const COVERAGE_CURRENT_FRAGMENT: &str = "current_ability_fragment_required";

fn has_static_battlefield_shell(ability: &AbilityIR, expected_event: &str) -> bool {
    ability.event == expected_event
        && ability.active_zone == "battlefield"
        && ability.event_condition.is_none()
        && ability.cost_schema.is_none()
        && ability.target_schema.is_none()
        && ability.trigger_limit.is_none()
        && ability.destination.is_none()
        && ability.effects.is_empty()
        && ability.handlers.len() == 1
        && ability.has_coverage(COVERAGE_CURRENT_FRAGMENT)
}

fn is_empty_array(value: Option<&Value>) -> bool {
    value.and_then(Value::as_array).is_some_and(Vec::is_empty)
}

fn parse_controller_relation(raw: &str, label: &str) -> LoweringResult<ControllerRelation> {
    match raw {
        "any" => Ok(ControllerRelation::Any),
        "source_controller" => Ok(ControllerRelation::ContextController),
        "opponent" | "opponents" | "source_opponents" => Ok(ControllerRelation::Opponent),
        other => Err(LoweringError::native(format!(
            "unsupported {label} controller relation {other:?}"
        ))),
    }
}

fn parse_optional_bool(value: Option<&Value>, label: &str) -> LoweringResult<Option<bool>> {
    match value {
        None | Some(Value::Null) => Ok(None),
        Some(other) => Ok(Some(exact_bool(other, label)?)),
    }
}

fn parse_sorted_card_types(value: Option<&Value>, label: &str) -> LoweringResult<Vec<CardType>> {
    let Some(items) = value.and_then(Value::as_array) else {
        return Err(LoweringError::native(format!("{label} must be an array")));
    };
    let mut parsed = Vec::with_capacity(items.len());
    for item in items {
        let name = exact_str(item, label)?;
        let card_type = card_type_from_name(name).ok_or_else(|| {
            LoweringError::native(format!("unsupported card type {name:?} in {label}"))
        })?;
        if !parsed.contains(&card_type) {
            parsed.push(card_type);
        }
    }
    parsed.sort();
    Ok(parsed)
}

fn parse_sorted_colors(value: Option<&Value>, label: &str) -> LoweringResult<Vec<ManaColor>> {
    let Some(items) = value.and_then(Value::as_array) else {
        return Err(LoweringError::native(format!("{label} must be an array")));
    };
    let mut parsed = Vec::with_capacity(items.len());
    for item in items {
        let sym = exact_str(item, label)?;
        let color = mana_color_from_symbol(sym).ok_or_else(|| {
            LoweringError::native(format!("unsupported mana color {sym:?} in {label}"))
        })?;
        if color == ManaColor::Colorless {
            return Err(LoweringError::native(format!(
                "colorless is not supported in {label}"
            )));
        }
        if !parsed.contains(&color) {
            parsed.push(color);
        }
    }
    parsed.sort();
    Ok(parsed)
}

fn parse_source_types_or_subtypes(
    value: Option<&Value>,
    label: &str,
) -> LoweringResult<(Vec<CardType>, Vec<String>)> {
    let Some(items) = value.and_then(Value::as_array) else {
        return Err(LoweringError::native(format!("{label} must be an array")));
    };
    let mut types = Vec::new();
    let mut subtypes = Vec::new();
    for item in items {
        let name = exact_str(item, label)?;
        if let Some(card_type) = card_type_from_name(name) {
            if !types.contains(&card_type) {
                types.push(card_type);
            }
        } else {
            let subtype = name.trim().to_ascii_lowercase();
            if subtype.is_empty() {
                return Err(LoweringError::native(format!(
                    "{label} contains empty qualifier"
                )));
            }
            if !subtypes.contains(&subtype) {
                subtypes.push(subtype);
            }
        }
    }
    if !types.is_empty() && !subtypes.is_empty() {
        return Err(LoweringError::native(format!(
            "mixed card types and subtypes in {label} cannot be lowered to a single ObjectPredicate"
        )));
    }
    types.sort();
    subtypes.sort();
    Ok((types, subtypes))
}

fn parse_source_types_and_subtypes(
    value: Option<&Value>,
    label: &str,
) -> LoweringResult<(Vec<CardType>, Vec<String>)> {
    let Some(items) = value.and_then(Value::as_array) else {
        return Err(LoweringError::native(format!("{label} must be an array")));
    };
    let mut types = Vec::new();
    let mut subtypes = Vec::new();
    for item in items {
        let name = exact_str(item, label)?;
        if let Some(card_type) = card_type_from_name(name) {
            if !types.contains(&card_type) {
                types.push(card_type);
            }
        } else {
            let subtype = name.trim().to_ascii_lowercase();
            if subtype.is_empty() {
                return Err(LoweringError::native(format!(
                    "{label} contains empty qualifier"
                )));
            }
            if !subtypes.contains(&subtype) {
                subtypes.push(subtype);
            }
        }
    }
    types.sort();
    subtypes.sort();
    Ok((types, subtypes))
}

fn parse_damage_recipient(
    target_rel_raw: &str,
    kinds_val: Option<&Value>,
    types_val: Option<&Value>,
) -> LoweringResult<DamageRecipientPredicate> {
    let target_rel = parse_controller_relation(target_rel_raw, "damage target")?;
    let kinds = kinds_val
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native("damage target_kinds must be an array"))?;
    let mut kind_names = Vec::with_capacity(kinds.len());
    for item in kinds {
        kind_names.push(exact_str(item, "target_kinds")?);
    }
    let types = parse_sorted_card_types(types_val, "target_types_all")?;

    let recipient = match (target_rel, kind_names.as_slice(), types.as_slice()) {
        (ControllerRelation::Any, [], [])
        | (ControllerRelation::Any, ["player", "permanent"], [])
        | (ControllerRelation::Any, ["permanent", "player"], []) => DamageRecipientPredicate::Any,
        (ControllerRelation::Any, ["player"], []) => DamageRecipientPredicate::AnyPlayer,
        (ControllerRelation::Any, ["permanent"], []) => DamageRecipientPredicate::AnyPermanent,
        (ControllerRelation::Any, ["permanent"], [card_type]) => {
            DamageRecipientPredicate::AnyPermanentOfType {
                card_type: *card_type,
            }
        }
        (ControllerRelation::Opponent, ["player"], []) => DamageRecipientPredicate::Opponent,
        (ControllerRelation::Opponent, ["permanent"], []) => {
            DamageRecipientPredicate::OpponentPermanent
        }
        (ControllerRelation::Opponent, [], [])
        | (ControllerRelation::Opponent, ["player", "permanent"], [])
        | (ControllerRelation::Opponent, ["permanent", "player"], []) => {
            DamageRecipientPredicate::OpponentOrOpponentPermanent
        }
        (ControllerRelation::ContextController, ["player"], []) => {
            DamageRecipientPredicate::Controller
        }
        (ControllerRelation::ContextController, ["permanent"], []) => {
            DamageRecipientPredicate::ControllerPermanent
        }
        (ControllerRelation::ContextController, ["permanent"], [card_type]) => {
            DamageRecipientPredicate::ControllerPermanentOfType {
                card_type: *card_type,
            }
        }
        (ControllerRelation::ContextController, [], [])
        | (ControllerRelation::ContextController, ["player", "permanent"], [])
        | (ControllerRelation::ContextController, ["permanent", "player"], []) => {
            DamageRecipientPredicate::ControllerOrControllerPermanent
        }
        _ => {
            return Err(LoweringError::native(format!(
                "unsupported damage recipient scope (relation={target_rel_raw:?}, kinds={kind_names:?}, types={types:?})"
            )));
        }
    };
    Ok(recipient)
}

fn parse_damage_source_and_recipient(
    condition: &Map<String, Value>,
    include_v2_fields: bool,
) -> LoweringResult<(ObjectPredicate, DamageRecipientPredicate, Option<bool>)> {
    let expected_len = if include_v2_fields { 9 } else { 6 };
    if condition.len() != expected_len {
        return Err(LoweringError::native(
            "damage rule condition has unexpected field count",
        ));
    }
    let source_rel = parse_controller_relation(
        exact_str(
            condition
                .get("source_controller_relation")
                .unwrap_or(&Value::Null),
            "condition.source_controller_relation",
        )?,
        "damage source",
    )?;
    let target_rel_raw = exact_str(
        condition
            .get("target_controller_relation")
            .unwrap_or(&Value::Null),
        "condition.target_controller_relation",
    )?;
    let recipient = parse_damage_recipient(
        target_rel_raw,
        condition.get("target_kinds"),
        condition.get("target_types_all"),
    )?;
    let (types_all, source_subtypes_all) =
        parse_source_types_and_subtypes(condition.get("source_types_all"), "source_types_all")?;
    let combat = parse_optional_bool(condition.get("combat"), "condition.combat")?;

    let (types_any, mut subtypes_any, colors_all, exclude_source) = if include_v2_fields {
        let (types_any, subtypes_any) =
            parse_source_types_or_subtypes(condition.get("source_types_any"), "source_types_any")?;
        let colors_all =
            parse_sorted_colors(condition.get("source_colors_all"), "source_colors_all")?;
        let exclude_source = exact_bool(
            condition.get("exclude_source_ref").unwrap_or(&Value::Null),
            "condition.exclude_source_ref",
        )?;
        (types_any, subtypes_any, colors_all, exclude_source)
    } else {
        (Vec::new(), Vec::new(), Vec::new(), false)
    };

    // Route a single subtype from source_types_all through subtypes_any when
    // subtypes_any is empty (exact equivalence for one element). When multiple
    // subtypes appear in source_types_all or subtypes_any is already populated,
    // use ObjectPredicate::subtypes_all (supported by events/modifiers.rs::is_source_predicate_sealed).
    let subtypes_all = match source_subtypes_all.as_slice() {
        [] => Vec::new(),
        [single] if subtypes_any.is_empty() => {
            subtypes_any.push(single.clone());
            Vec::new()
        }
        _ => source_subtypes_all,
    };

    let source = ObjectPredicate {
        controller: source_rel,
        types_all,
        types_any,
        subtypes_all,
        subtypes_any,
        colors_all,
        exclude_source,
        ..ObjectPredicate::default()
    };
    Ok((source, recipient, combat))
}

fn finish_rule(ctx: &LoweringContext<'_>, rule: DamageRule) -> LoweringResult<Option<AbilityKind>> {
    rule.validate_for_version(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(AbilityKind::DamageRule { rule }))
}

fn lower_quantity_rule(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    handler_id: &str,
) -> LoweringResult<Option<AbilityKind>> {
    let is_v2 = handler_id == HANDLER_QUANTITY_V2;
    let expected_version = if is_v2 { 2 } else { 1 };
    if map.len() != 5
        || map.get("event").and_then(Value::as_str) != Some(EVENT_DAMAGE)
        || map.get("schema_version").and_then(Value::as_u64) != Some(expected_version)
    {
        return Err(LoweringError::native(format!(
            "malformed {handler_id} descriptor"
        )));
    }
    let condition = map
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("damage quantity condition must be an object"))?;
    let modification = map
        .get("modification")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("damage quantity modification must be an object"))?;
    if modification.len() != 2 {
        return Err(LoweringError::native(
            "damage quantity modification fields are closed",
        ));
    }

    let multiplier_val = modification.get("multiplier").unwrap_or(&Value::Null);
    let multiplier_i32 = if multiplier_val.is_null() {
        1
    } else {
        exact_i32(multiplier_val, "modification.multiplier")?
    };
    let additional_val = modification.get("additional").unwrap_or(&Value::Null);
    if additional_val.is_object() {
        if ctx.schema_version == 6 && is_v2 && multiplier_i32 == 1
            && ctx.has_capability("damage.replacement.static_quantity")
            && *additional_val == serde_json::json!({
                "kind":"source_named_counter_damage_bonus","name":"fire","schema_version":1
            })
        {
            let (source, recipient, combat) = parse_damage_source_and_recipient(condition, true)?;
            if source == (ObjectPredicate {
                controller: ControllerRelation::ContextController, ..Default::default()
            }) && recipient == DamageRecipientPredicate::OpponentOrOpponentPermanent && combat.is_none()
            {
                return finish_rule(ctx, DamageRule::AddProviderCounterToOpponentDamage {
                    counter: _np_rules_native::game::artifacts::CounterKind::Fire,
                });
            }
        }
        return Err(LoweringError::native(
            "dynamic damage quantity bonus lacks its exact provider and opponent scope",
        ));
    }
    let additional_i32 = if additional_val.is_null() {
        0
    } else {
        exact_i32(additional_val, "modification.additional")?
    };

    let is_v2_condition = is_v2 || condition.len() == 9;
    let (source, recipient, combat) =
        parse_damage_source_and_recipient(condition, is_v2_condition)?;
    let rule = if multiplier_i32 == 1 && additional_i32 > 0 {
        DamageRule::AddAmount {
            source,
            recipient,
            combat,
            amount: additional_i32 as u32,
        }
    } else if multiplier_i32 >= 2 && additional_i32 == 0 {
        DamageRule::Multiply {
            factor: multiplier_i32 as u32,
            source,
            recipient,
            combat,
        }
    } else {
        return Err(LoweringError::native(format!(
            "unsupported damage quantity modification (multiplier={multiplier_i32}, additional={additional_i32})"
        )));
    };
    finish_rule(ctx, rule)
}

/// Decode the overloaded legacy characteristic array only for a permanent
/// recipient. Creature subtype names use the canonical rules vocabulary.
fn parse_permanent_prevention_query(
    kinds: Option<&Value>,
    characteristics: Option<&Value>,
    relation: Option<&Value>,
    colors: Option<&Value>,
    exclude_source: bool,
) -> LoweringResult<ObjectPredicate> {
    let invalid = || LoweringError::native("invalid filtered damage recipient");
    if kinds != Some(&serde_json::json!(["permanent"])) {
        return Err(invalid());
    }
    let relation = exact_str(relation.unwrap_or(&Value::Null), "target_controller_relation")?;
    let mut query = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: parse_controller_relation(relation, "damage target")?,
        exclude_source,
        ..ObjectPredicate::default()
    };
    if colors.is_some() {
        query.colors_any = parse_sorted_colors(colors, "target_colors_any")?;
        if query.colors_any.is_empty() {
            return Err(invalid());
        }
    }
    let qualifiers = characteristics.and_then(Value::as_array).ok_or_else(invalid)?;
    let mut seen = std::collections::BTreeSet::new();
    for value in qualifiers {
        let name = exact_str(value, "target characteristic")?;
        if !seen.insert(name) {
            return Err(invalid());
        }
        match name {
            "attacking" => query.combat_state = Some(CombatStateFilter::Attacking),
            "token" => query.token = Some(true),
            name => {
                if let Some(card_type) = card_type_from_name(name) {
                    query.types_all.push(card_type);
                } else if _np_rules_native::game::effects::CREATURE_SUBTYPES.contains(&name) {
                    query.subtypes_all.push(name.to_string());
                } else {
                    return Err(invalid());
                }
            }
        }
    }
    if !query.types_all.contains(&CardType::Creature) {
        return Err(invalid());
    }
    query.types_all.sort();
    query.subtypes_all.sort();
    Ok(query)
}

fn lower_filtered_prevent_all(
    ctx: &LoweringContext<'_>,
    entry: &Map<String, Value>,
    combat: Option<bool>,
) -> LoweringResult<Option<AbilityKind>> {
    let scope = entry.get("scope").and_then(Value::as_object).ok_or_else(|| {
        LoweringError::native("filtered damage prevention scope must be an object")
    })?;
    let characteristics = scope.get("target_characteristics_all");
    let advanced_filter = scope.contains_key("target_colors_any")
        || scope.get("excluded_target_ref").is_some_and(|value| !value.is_null())
        || characteristics.and_then(Value::as_array).is_some_and(|items| {
            items.iter().any(|item| match item.as_str() {
                Some("token") => true,
                Some(name) => _np_rules_native::game::effects::CREATURE_SUBTYPES.contains(&name),
                None => false,
            })
        });
    if !advanced_filter {
        return Ok(None);
    }
    let invalid = || LoweringError::native("unsupported filtered static damage prevention scope");
    if entry.len() != 3
        || entry.get("source_controller_turn_only") != Some(&Value::Bool(false))
        || scope.len() != 15 + usize::from(scope.contains_key("target_colors_any"))
        || scope.get("target_ref") != Some(&Value::Null)
        || scope.get("excluded_source_ref") != Some(&Value::Null)
        || scope.get("source_controller_relation").and_then(Value::as_str) != Some("any")
        || [
            "source_characteristics_all", "source_characteristics_any",
            "source_characteristics_none", "source_colors_any", "source_colors_none",
            "target_characteristics_any", "target_characteristics_none",
        ].into_iter().any(|field| !is_empty_array(scope.get(field)))
    {
        return Err(invalid());
    }
    let exclude_source = match scope.get("excluded_target_ref") {
        Some(Value::Null) => false,
        Some(value) if value.as_str() == Some("$source") => true,
        _ => return Err(invalid()),
    };
    let source = match scope.get("source_ref") {
        Some(Value::Null) => ObjectPredicate::default(),
        Some(value) if value.as_str() == Some("$source") => ObjectPredicate {
            is_source: true,
            ..ObjectPredicate::default()
        },
        _ => return Err(invalid()),
    };
    let recipient = parse_permanent_prevention_query(
        scope.get("target_kinds"), characteristics, scope.get("target_controller_relation"),
        scope.get("target_colors_any"), exclude_source,
    )?;
    finish_rule(ctx, DamageRule::PreventMatchingPermanent {
        source, recipient, combat, amount: None,
    })
}

fn lower_fixed_prevention_rule(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    handler_id: &str,
) -> LoweringResult<Option<AbilityKind>> {
    let (expected_version, is_v2, source_untapped) = match handler_id {
        HANDLER_PREVENT_FIXED_V1 => (1, false, false),
        HANDLER_PREVENT_FIXED_V2 => (2, true, false),
        HANDLER_PREVENT_UNTAPPED_V3 => (3, false, true),
        HANDLER_PREVENT_EQUIPPED_V4 => (4, false, false),
        _ => unreachable!(),
    };
    if map.len() != 5
        || map.get("event").and_then(Value::as_str) != Some(EVENT_DAMAGE)
        || map.get("schema_version").and_then(Value::as_u64) != Some(expected_version)
    {
        return Err(LoweringError::native(format!(
            "malformed {handler_id} descriptor"
        )));
    }
    let condition = map
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("fixed prevention condition must be an object"))?;
    let modification = map
        .get("modification")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("fixed prevention modification must be an object"))?;
    if modification.len() != 1 {
        return Err(LoweringError::native(
            "fixed prevention modification fields are closed",
        ));
    }
    let amount_i32 = exact_i32(
        modification.get("amount").unwrap_or(&Value::Null),
        "modification.amount",
    )?;
    if amount_i32 <= 0 {
        return Err(LoweringError::native(
            "fixed damage prevention amount must be positive",
        ));
    }
    let is_v2_condition = is_v2 || condition.len() == 9;
    let target_types = condition.get("target_types_all");
    if handler_id == HANDLER_PREVENT_FIXED_V1
        && !is_v2_condition
        && target_types.and_then(Value::as_array).is_some_and(|items| {
            items.iter().any(|item| item.as_str().is_some_and(|name|
                _np_rules_native::game::effects::CREATURE_SUBTYPES.contains(&name)))
        })
    {
        if condition.len() != 6 || !condition.contains_key("combat") {
            return Err(LoweringError::native("filtered fixed prevention condition fields are closed"));
        }
        let recipient = parse_permanent_prevention_query(
            condition.get("target_kinds"), target_types,
            condition.get("target_controller_relation"), None, false,
        )?;
        let mut source_condition = condition.clone();
        source_condition.insert("target_types_all".into(), serde_json::json!(["creature"]));
        let (source, _, combat) =
            parse_damage_source_and_recipient(&source_condition, false)?;
        return finish_rule(ctx, DamageRule::PreventMatchingPermanent {
            source, recipient, combat, amount: Some(amount_i32 as u32),
        });
    }
    let (source, mut recipient, combat) =
        parse_damage_source_and_recipient(condition, is_v2_condition)?;
    if handler_id == HANDLER_PREVENT_EQUIPPED_V4 {
        let target_types =
            parse_sorted_card_types(condition.get("target_types_all"), "target_types_all")?;
        let [card_type] = target_types.as_slice() else {
            return Err(LoweringError::native(format!(
                "{HANDLER_PREVENT_EQUIPPED_V4} requires exactly one card type in target_types_all (got {target_types:?})"
            )));
        };
        recipient = DamageRecipientPredicate::SourceAttachedObjectOfType {
            card_type: *card_type,
        };
    }
    finish_rule(
        ctx,
        DamageRule::PreventAmount {
            amount: amount_i32 as u32,
            source,
            recipient,
            combat,
            source_untapped,
        },
    )
}

/// Recognize only canonical static scope unions. A to-and-by pair is one
/// prevention effect, even when both ends of a damage event qualify.
fn linked_prevention(scopes: &[Value]) -> Option<LinkedPrevention> {
    use serde_json::json;
    use LinkedPrevention::*;

    let empty = json!({
        "source_controller_relation":"any", "target_controller_relation":"any",
        "target_kinds":[], "source_characteristics_all":[], "source_characteristics_any":[],
        "source_characteristics_none":[], "source_colors_any":[], "source_colors_none":[],
        "target_characteristics_all":[], "target_characteristics_any":[], "target_characteristics_none":[],
        "source_ref":null, "target_ref":null, "excluded_source_ref":null, "excluded_target_ref":null
    });
    let kind = scopes.first()?.get("damage_kind")?.as_str()?;
    let entry = |mut scope: Value, changes: Value, grouped: bool| {
        scope.as_object_mut().unwrap().extend(changes.as_object().unwrap().clone());
        let mut entry = json!({"damage_kind":kind,"source_controller_turn_only":false,"scope":scope});
        if grouped {
            entry["application_group"] = json!("dealt_to_and_by");
        }
        entry
    };
    let one = |changes| entry(empty.clone(), changes, false);
    let pair = |changes| entry(empty.clone(), changes, true);
    match scopes {
        [only] if matches!(kind, "any" | "combat")
            && only == &one(json!({
                "target_controller_relation":"source_controller",
                "target_kinds":["permanent"],
                "target_characteristics_all":["attacking","creature"]
            })) => Some(ToControlledAttacker { combat_only: kind == "combat" }),
        [only] if kind == "combat"
            && only == &one(json!({
                "target_controller_relation":"source_controller",
                "target_kinds":["permanent"],
                "target_characteristics_all":["artifact","attacking","creature"]
            })) => Some(CombatToControlledArtifactAttacker),
        [only] if matches!(kind, "any" | "combat")
            && only == &one(json!({"source_ref":"$attached"})) =>
            Some(ByAttached { combat_only: kind == "combat" }),
        [only] if kind == "any" && only == &one(json!({
            "source_ref":"$source", "target_kinds":["permanent"],
            "target_characteristics_all":["creature","snow"]
        })) => Some(BySelfToSnowCreature),
        [to, by] if matches!(kind, "any" | "combat")
            && to == &pair(json!({"target_ref":"$attached"}))
            && by == &pair(json!({"source_ref":"$attached"})) =>
            Some(ToOrByAttached { combat_only: kind == "combat" }),
        [to, by] if kind == "combat"
            && to == &pair(json!({"target_ref":"$source"}))
            && by == &pair(json!({"source_ref":"$source"})) => Some(CombatToOrBySelf),
        [to, by] if kind == "combat"
            && to == &pair(json!({"target_controller_relation":"source_controller",
                "target_kinds":["permanent"],"target_characteristics_all":["creature"]}))
            && by == &pair(json!({"source_controller_relation":"source_controller",
                "source_characteristics_all":["creature"]})) => Some(CombatToOrByControlledCreature),
        [player, objects] if kind == "noncombat" && player == &one(json!({
            "target_controller_relation":"source_controller","target_kinds":["player"]
        })) => {
            if objects == &one(json!({"target_controller_relation":"source_controller",
                "target_kinds":["permanent"], "target_characteristics_all":["creature"]})) {
                Some(NoncombatToControllerOrCreatures)
            } else if objects == &one(json!({"target_controller_relation":"source_controller",
                "target_kinds":["permanent"], "excluded_target_ref":"$source"})) {
                Some(NoncombatToControllerOrOtherPermanents)
            } else {
                None
            }
        }
        _ => None,
    }
}

fn lower_prevent_all_rule(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    if map.len() != 5
        || map.get("event").and_then(Value::as_str) != Some(EVENT_DAMAGE)
        || !is_version_one(map.get("schema_version").unwrap_or(&Value::Null))
    {
        return Err(LoweringError::native(
            "malformed prevention.damage.all.v1 descriptor",
        ));
    }
    let modification = map
        .get("modification")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("prevent-all modification must be an object"))?;
    if modification.len() != 1 || modification.get("amount").and_then(Value::as_str) != Some("all")
    {
        return Err(LoweringError::native(
            "prevention.damage.all.v1 requires modification.amount == \"all\"",
        ));
    }
    let condition = map
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("prevent-all condition must be an object"))?;
    let scopes = condition
        .get("scopes")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native("prevent-all condition.scopes must be an array"))?;
    if condition.len() == 1
        && map.get("handler_id").and_then(Value::as_str) == Some(HANDLER_PREVENT_ALL_V1)
        && let Some(scope) = linked_prevention(scopes)
    {
        return finish_rule(ctx, DamageRule::PreventLinked { scope });
    }
    if condition.len() != 1 || scopes.len() != 1 {
        return Err(LoweringError::native(
            "unsupported static prevention.damage.all.v1 scope combination",
        ));
    }
    let entry = scopes[0]
        .as_object()
        .ok_or_else(|| LoweringError::native("prevent-all scope entry must be an object"))?;
    let combat = match exact_str(
        entry.get("damage_kind").unwrap_or(&Value::Null),
        "scope.damage_kind",
    )? {
        "all" | "any" => None,
        "combat" => Some(true),
        "noncombat" => Some(false),
        other => {
            return Err(LoweringError::native(format!(
                "unsupported prevent-all damage_kind {other:?}"
            )));
        }
    };
    if let Some(rule) = lower_filtered_prevent_all(ctx, entry, combat)? {
        return Ok(Some(rule));
    }
    let source_controller_turn_only = match entry.get("source_controller_turn_only") {
        None | Some(Value::Null) => false,
        Some(value) => exact_bool(value, "scope.source_controller_turn_only")?,
    };
    let application_group = match entry.get("application_group") {
        None | Some(Value::Null) => None,
        Some(value) => Some(exact_str(value, "scope.application_group")?.to_string()),
    };

    let scope = entry
        .get("scope")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("prevent-all scope descriptor must be an object"))?;
    for unsupported in [
        "source_power_max",
        "combat_pair",
        "shared_color",
        "target_colors_any",
    ] {
        if scope.contains_key(unsupported) {
            return Err(LoweringError::native(format!(
                "prevent-all scope qualifier {unsupported:?} is outside the closed DamageRule::PreventAll domain"
            )));
        }
    }
    let mut target_ref_recipient: Option<DamageRecipientPredicate> = None;
    for must_be_null in ["source_ref", "target_ref", "excluded_target_ref"] {
        if !matches!(scope.get(must_be_null), None | Some(Value::Null)) {
            if must_be_null == "target_ref"
                && ctx.schema_version >= crate::lowering::instructions::damage_life::targeted_damage_damage_ext::MIN_W8_SCHEMA_VERSION
                && matches!(
                    scope.get("target_ref").and_then(Value::as_str),
                    Some(
                        crate::lowering::instructions::damage_life::targeted_damage_damage_ext::SOURCE_SELF_TOKEN
                            | crate::lowering::prevention_damage_ext::TARGET_ATTACHED_TOKEN
                    )
                )
            {
                let spec = crate::lowering::prevention_damage_ext::parse_prevent_all_target_ref_v6(
                    ctx.schema_version,
                    entry,
                )?;
                target_ref_recipient = Some(match spec.target_ref {
                    crate::lowering::prevention_damage_ext::PreventAllTargetRefKind::Source => {
                        DamageRecipientPredicate::SelfSource
                    }
                    crate::lowering::prevention_damage_ext::PreventAllTargetRefKind::Attached => {
                        DamageRecipientPredicate::SourceAttachedObject
                    }
                    crate::lowering::prevention_damage_ext::PreventAllTargetRefKind::Target0 => {
                        return Err(LoweringError::native(
                            "prevent-all scope target_ref $target.0 requires targeted DamageRecipientPredicate",
                        ));
                    }
                });
                continue;
            }
            return Err(LoweringError::native(format!(
                "prevent-all scope {must_be_null:?} must be null"
            )));
        }
    }
    for must_be_empty in [
        "source_characteristics_none",
        "source_colors_none",
        "target_characteristics_any",
        "target_characteristics_none",
    ] {
        if let Some(value) = scope.get(must_be_empty) {
            if !value.as_array().is_some_and(Vec::is_empty) {
                return Err(LoweringError::native(format!(
                    "prevent-all scope {must_be_empty:?} is outside the closed DamageRule::PreventAll domain"
                )));
            }
        }
    }
    let exclude_source = match scope.get("excluded_source_ref") {
        None | Some(Value::Null) => false,
        Some(Value::String(s)) if s == "source" => true,
        _ => {
            return Err(LoweringError::native(
                "unsupported prevent-all excluded_source_ref",
            ));
        }
    };
    let source_rel = parse_controller_relation(
        exact_str(
            scope
                .get("source_controller_relation")
                .unwrap_or(&Value::Null),
            "scope.source_controller_relation",
        )?,
        "damage source",
    )?;
    let recipient = match target_ref_recipient {
        Some(pred) => pred,
        None => parse_damage_recipient(
            exact_str(
                scope
                    .get("target_controller_relation")
                    .unwrap_or(&Value::Null),
                "scope.target_controller_relation",
            )?,
            scope.get("target_kinds"),
            scope.get("target_characteristics_all"),
        )?,
    };
    let raw_source = scope.get("source_characteristics_all");
    let creature_with_first_strike = ctx.schema_version == 6
        && recipient == DamageRecipientPredicate::SelfSource
        && raw_source == Some(&serde_json::json!(["creature","first strike"]));
    let enchanted_creature = ctx.schema_version == 6
        && recipient == DamageRecipientPredicate::SelfSource
        && raw_source == Some(&serde_json::json!(["creature","enchanted"]));
    let source_subtype = (ctx.schema_version == 6
        && raw_source == Some(&serde_json::json!(["desert"]))
        && recipient == DamageRecipientPredicate::SelfSource
        && scope.get("target_controller_relation").and_then(Value::as_str) == Some("any")
        && combat.is_none())
        .then(|| "desert".to_owned());
    let types_all = if creature_with_first_strike || enchanted_creature {
        vec![CardType::Creature]
    } else if source_subtype.is_some() {
        vec![]
    } else {
        parse_sorted_card_types(raw_source, "source_characteristics_all")?
    };
    let (types_any, subtypes_any) = parse_source_types_or_subtypes(
        scope.get("source_characteristics_any"),
        "source_characteristics_any",
    )?;
    let colors_any = parse_sorted_colors(scope.get("source_colors_any"), "source_colors_any")?;
    if (enchanted_creature || creature_with_first_strike || source_subtype.is_some())
        && (source_rel != ControllerRelation::Any || exclude_source || !types_any.is_empty()
            || !subtypes_any.is_empty() || !colors_any.is_empty() || source_controller_turn_only
            || application_group.is_some())
    {
        return Err(LoweringError::native("qualified prevention needs its unmodified source-creature scope"));
    }
    if colors_any.len() > 1 {
        return Err(LoweringError::native(
            "multiple source_colors_any entries cannot be lowered to a single ObjectPredicate::colors_all",
        ));
    }

    let source = ObjectPredicate {
        controller: source_rel,
        types_all,
        types_any,
        subtypes_any: source_subtype.iter().cloned().chain(subtypes_any).collect(),
        colors_all: colors_any,
        exclude_source,
        keywords_all: if creature_with_first_strike { vec![_np_rules_native::game::artifacts::Keyword::FirstStrike] }
            else { vec![] },
        state_predicate: enchanted_creature.then_some(ObjectStatePredicate {
            enchanted: Some(true), ..Default::default()
        }),
        zones: if enchanted_creature || creature_with_first_strike || source_subtype.is_some() {
            vec![Zone::Battlefield]
        }
            else { ObjectPredicate::default().zones },
        ..ObjectPredicate::default()
    };
    finish_rule(
        ctx,
        DamageRule::PreventAll {
            source,
            recipient,
            combat,
            source_controller_turn_only,
            application_group,
        },
    )
}

fn lower_prevention_prohibition(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 4 {
        return Ok(None);
    }
    let has_handler = ability
        .handlers
        .iter()
        .any(|h| h.get("handler_id").and_then(Value::as_str) == Some(HANDLER_PROHIBITION));
    if !has_handler {
        return Ok(None);
    }
    if !has_static_battlefield_shell(ability, EVENT_PERMISSION) {
        return Err(LoweringError::native(
            "damage prevention prohibition lacks its exact static battlefield envelope",
        ));
    }
    let handler = require_keys(
        &ability.handlers[0],
        &["handler_id", "schema_version", "event", "rule"],
        "damage prevention prohibition handler",
    )?;
    if handler.len() != 4
        || exact_str(&handler["handler_id"], "handler_id")? != HANDLER_PROHIBITION
        || exact_str(&handler["event"], "event")? != EVENT_PERMISSION
        || !is_version_one(&handler["schema_version"])
    {
        return Err(LoweringError::native(
            "damage prevention prohibition rejected: malformed descriptor",
        ));
    }
    let spec = require_keys(
        &handler["rule"],
        &["schema_version", "scope"],
        "damage prevention prohibition rule",
    )?;
    if spec.len() != 2 || !is_version_one(&spec["schema_version"]) {
        return Err(LoweringError::native(
            "damage prevention prohibition rejected: malformed static rule",
        ));
    }
    let scope = exact_str(&spec["scope"], "rule.scope")?;
    if !ability.has_capability(CAP_PROHIBITION) {
        return Err(LoweringError::native(
            "damage prevention prohibition lacks its required closed capabilities",
        ));
    }

    let rule = match scope {
        "controller_creatures_combat" => {
            let prohibition = PreventionProhibition {
                source: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                combat_only: true,
            };
            DamageRule::ProhibitPrevention(prohibition)
        }
        "controller_creatures" => DamageRule::ProhibitPreventionScoped {
            scope: PreventionProhibitionScope::ControllerCreatures,
            source: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            }),
            combat_only: false,
        },
        "global" => DamageRule::ProhibitPreventionScoped {
            scope: PreventionProhibitionScope::Global,
            source: None,
            combat_only: false,
        },
        "all_combat" => {
            if !ability.has_capability(CAP_PROHIBITION_ALL_COMBAT) {
                return Err(LoweringError::native(
                    "all_combat damage prevention prohibition lacks capability damage.prevention.prohibition.all_combat",
                ));
            }
            DamageRule::ProhibitPreventionScoped {
                scope: PreventionProhibitionScope::AllCombat,
                source: None,
                combat_only: true,
            }
        }
        "self" => DamageRule::ProhibitPreventionScoped {
            scope: PreventionProhibitionScope::SelfSource,
            source: None,
            combat_only: false,
        },
        other => {
            return Err(LoweringError::native(format!(
                "damage prevention prohibition scope {other:?} is outside the closed native PreventionProhibition domain"
            )));
        }
    };
    finish_rule(ctx, rule)
}

fn lower_source_qualified_double(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    if map.len() != 5
        || map.get("event").and_then(Value::as_str) != Some(EVENT_DAMAGE)
        || !is_version_one(map.get("schema_version").unwrap_or(&Value::Null))
    {
        return Err(LoweringError::native(format!(
            "malformed {HANDLER_SOURCE_QUALIFIED_DOUBLE_V1} descriptor"
        )));
    }
    let condition = map
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native("source_qualified_double condition must be an object")
        })?;
    if condition.len() != 1 {
        return Err(LoweringError::native(
            "source_qualified_double condition fields are closed",
        ));
    }
    let scope = exact_str(
        condition.get("scope").unwrap_or(&Value::Null),
        "condition.scope",
    )?;
    let modification = map
        .get("modification")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native("source_qualified_double modification must be an object")
        })?;
    if modification.len() != 2 {
        return Err(LoweringError::native(
            "source_qualified_double modification fields are closed",
        ));
    }
    let multiplier = exact_i32(
        modification.get("multiplier").unwrap_or(&Value::Null),
        "modification.multiplier",
    )?;
    let additional = exact_i32(
        modification.get("additional").unwrap_or(&Value::Null),
        "modification.additional",
    )?;
    if multiplier < 2 || additional != 0 {
        return Err(LoweringError::native(format!(
            "unsupported source_qualified_double modification (multiplier={multiplier}, additional={additional})"
        )));
    }
    if scope == "source_chosen_creature_type" {
        if ctx.schema_version != 6 || multiplier != 2
            || !ctx.has_capability("damage.replacement.source_qualified_double")
        {
            return Err(LoweringError::native("chosen creature type damage requires its exact double modifier"));
        }
        return finish_rule(ctx, DamageRule::DoubleControlledChosenTypeDamage);
    }
    if scope == "self_combat_damage_to_player" {
        if multiplier != 2 {
            return Err(LoweringError::native("self combat damage doubling requires multiplier 2"));
        }
        return finish_rule(ctx, DamageRule::Multiply {
            factor: 2,
            source: ObjectPredicate { is_source: true, ..ObjectPredicate::default() },
            recipient: DamageRecipientPredicate::AnyPlayer,
            combat: Some(true),
        });
    }
    let source = match scope {
        "red_instant_or_sorcery_spell" => ObjectPredicate {
            zones: vec![Zone::Stack],
            controller: ControllerRelation::ContextController,
            types_any: vec![CardType::Instant, CardType::Sorcery],
            colors_all: vec![ManaColor::Red],
            ..ObjectPredicate::default()
        },
        "creature_with_counters" => ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature],
            state_predicate: Some(ObjectStatePredicate {
                has_any_counter: Some(true),
                ..ObjectStatePredicate::default()
            }),
            ..ObjectPredicate::default()
        },
        "creature_with_plus_one_counters" => ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature],
            state_predicate: Some(ObjectStatePredicate {
                counter_minimum: Some(CounterMinimumFilter {
                    counter_name: "+1/+1".to_string(),
                    minimum: 1,
                }),
                ..ObjectStatePredicate::default()
            }),
            ..ObjectPredicate::default()
        },
        "creature_entered_this_turn" => ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature],
            state_predicate: Some(ObjectStatePredicate {
                entered_this_turn: Some(true),
                ..ObjectStatePredicate::default()
            }),
            ..ObjectPredicate::default()
        },
        other => {
            return Err(LoweringError::native(format!(
                "source_qualified_double scope {other:?} is outside the closed DamageRule::Multiply domain"
            )));
        }
    };
    finish_rule(
        ctx,
        DamageRule::Multiply {
            factor: multiplier as u32,
            source,
            recipient: DamageRecipientPredicate::Any,
            combat: None,
        },
    )
}

fn lower_attachment_combat_doubling(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    map: &Map<String, Value>,
    handler: &str,
) -> LoweringResult<Option<AbilityKind>> {
    use serde_json::json;
    let received = handler == HANDLER_EQUIPPED_DOUBLE_RECEIVED;
    let cap = if handler == HANDLER_ENCHANTED_DOUBLE_DEALT {
        "damage.replacement.enchanted_creature_combat_double"
    } else {
        "damage.replacement.equipped_creature_combat_double"
    };
    let (source_types, target_kinds) = if received {
        (json!(["creature"]), json!(["permanent"]))
    } else {
        (json!([]), json!(["player", "permanent"]))
    };
    let expected = json!({
        "handler_id":handler, "event":EVENT_DAMAGE, "schema_version":1,
        "condition":{
            "combat":true, "source_controller_relation":"any", "source_types_all":source_types,
            "target_controller_relation":"any", "target_kinds":target_kinds, "target_types_all":[]
        },
        "modification":{"additional":0,"multiplier":2}
    });
    if expected.as_object() != Some(map)
        || ![cap, "attachment.reference.current_or_lki", "damage.replacement.static_quantity"]
            .into_iter().all(|required| ability.has_capability(required))
    {
        return Err(LoweringError::native("unsupported attachment combat damage doubling"));
    }
    let source = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        is_source_attached_object: (!received).then_some(true),
        exclude_attached_object: received,
        ..ObjectPredicate::default()
    };
    finish_rule(ctx, DamageRule::Multiply {
        factor: 2,
        source,
        recipient: if received {
            DamageRecipientPredicate::SourceAttachedObjectOfType { card_type: CardType::Creature }
        } else {
            DamageRecipientPredicate::Any
        },
        combat: Some(true),
    })
}

fn lower_red_or_artifact_bonus(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    if map.len() != 5
        || map.get("event").and_then(Value::as_str) != Some(EVENT_DAMAGE)
        || !is_version_one(map.get("schema_version").unwrap_or(&Value::Null))
    {
        return Err(LoweringError::native(format!(
            "malformed {HANDLER_RED_OR_ARTIFACT_BONUS_V1} descriptor"
        )));
    }
    let condition = map
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native("red-or-artifact bonus condition must be an object")
        })?;
    if condition.len() != 6 {
        return Err(LoweringError::native(
            "red-or-artifact bonus condition has unexpected field count",
        ));
    }
    let source_rel = parse_controller_relation(
        exact_str(
            condition
                .get("source_controller_relation")
                .unwrap_or(&Value::Null),
            "condition.source_controller_relation",
        )?,
        "damage source",
    )?;
    let target_rel = parse_controller_relation(
        exact_str(
            condition
                .get("target_controller_relation")
                .unwrap_or(&Value::Null),
            "condition.target_controller_relation",
        )?,
        "damage target",
    )?;
    if source_rel != ControllerRelation::ContextController
        || target_rel != ControllerRelation::Opponent
        || !is_empty_array(condition.get("source_types_all"))
        || !is_empty_array(condition.get("target_types_all"))
    {
        return Err(LoweringError::native(
            "unsupported red-or-artifact bonus condition scope",
        ));
    }
    let target_kinds = condition
        .get("target_kinds")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native("target_kinds must be an array"))?;
    let mut kind_names = Vec::with_capacity(target_kinds.len());
    for item in target_kinds {
        kind_names.push(exact_str(item, "target_kinds")?);
    }
    let recipient = match kind_names.as_slice() {
        [] | ["player", "permanent"] | ["permanent", "player"] => {
            DamageRecipientPredicate::OpponentOrOpponentPermanent
        }
        _ => {
            return Err(LoweringError::native(format!(
                "unsupported red-or-artifact bonus target_kinds {kind_names:?}"
            )));
        }
    };
    let combat = parse_optional_bool(condition.get("combat"), "condition.combat")?;
    let modification = map
        .get("modification")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native("red-or-artifact bonus modification must be an object")
        })?;
    if modification.len() != 2 {
        return Err(LoweringError::native(
            "red-or-artifact bonus modification fields are closed",
        ));
    }
    let multiplier = exact_i32(
        modification.get("multiplier").unwrap_or(&Value::Null),
        "modification.multiplier",
    )?;
    let additional = exact_i32(
        modification.get("additional").unwrap_or(&Value::Null),
        "modification.additional",
    )?;
    if multiplier != 1 || additional <= 0 {
        return Err(LoweringError::native(format!(
            "unsupported red-or-artifact bonus modification (multiplier={multiplier}, additional={additional})"
        )));
    }
    let source = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        any_of: vec![
            ObjectPredicate {
                zones: vec![Zone::Battlefield],
                colors_all: vec![ManaColor::Red],
                ..ObjectPredicate::default()
            },
            ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Artifact],
                ..ObjectPredicate::default()
            },
        ],
        ..ObjectPredicate::default()
    };
    finish_rule(
        ctx,
        DamageRule::AddAmount {
            source,
            recipient,
            combat,
            amount: additional as u32,
        },
    )
}

fn lower_prevent_self_counter_rule(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    if map.get("event").and_then(Value::as_str) != Some(EVENT_DAMAGE)
        || !is_version_one(map.get("schema_version").unwrap_or(&Value::Null))
    {
        return Err(LoweringError::native(format!(
            "malformed {HANDLER_PREVENT_SELF_COUNTER_V1} descriptor"
        )));
    }
    if map.len() == 4 {
        if !map.contains_key("handler_id") {
            return Err(LoweringError::native(format!(
                "malformed {HANDLER_PREVENT_SELF_COUNTER_V1} descriptor"
            )));
        }
        let require_counter = match map.get("require_counter") {
            Some(val) => exact_bool(val, "require_counter")?,
            None => {
                return Err(LoweringError::native(format!(
                    "malformed {HANDLER_PREVENT_SELF_COUNTER_V1} descriptor"
                )));
            }
        };
        return finish_rule(
            ctx,
            DamageRule::PreventAndRemoveCounter {
                source: ObjectPredicate::default(),
                recipient: DamageRecipientPredicate::SelfSource,
                combat: None,
                counter_name: "+1/+1".to_string(),
                amount: None,
                require_counter,
            },
        );
    }
    if map.len() != 5 {
        return Err(LoweringError::native(format!(
            "malformed {HANDLER_PREVENT_SELF_COUNTER_V1} descriptor"
        )));
    }
    let condition = map
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native("self-counter prevention condition must be an object")
        })?;
    let modification = map
        .get("modification")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native("self-counter prevention modification must be an object")
        })?;
    let counter_name = exact_str(
        modification
            .get("counter_name")
            .unwrap_or(&Value::Null),
        "modification.counter_name",
    )?
    .to_string();
    let amount = match modification.get("amount") {
        None | Some(Value::Null) => None,
        Some(Value::String(s)) if s == "all" => None,
        Some(val) => {
            let n = exact_i32(val, "modification.amount")?;
            if n <= 0 {
                return Err(LoweringError::native(
                    "self-counter prevention amount must be positive",
                ));
            }
            Some(n as u32)
        }
    };
    let require_counter = match modification.get("require_counter") {
        None | Some(Value::Null) => false,
        Some(val) => exact_bool(val, "modification.require_counter")?,
    };
    let combat = parse_optional_bool(condition.get("combat"), "condition.combat")?;
    let source = if condition.contains_key("source_controller_relation") {
        let source_rel = parse_controller_relation(
            exact_str(
                condition
                    .get("source_controller_relation")
                    .unwrap_or(&Value::Null),
                "condition.source_controller_relation",
            )?,
            "damage source",
        )?;
        let (types_all, subtypes_all) = if condition.contains_key("source_types_all") {
            parse_source_types_and_subtypes(condition.get("source_types_all"), "source_types_all")?
        } else {
            (Vec::new(), Vec::new())
        };
        ObjectPredicate {
            controller: source_rel,
            types_all,
            subtypes_all,
            ..ObjectPredicate::default()
        }
    } else {
        ObjectPredicate::default()
    };
    finish_rule(
        ctx,
        DamageRule::PreventAndRemoveCounter {
            source,
            recipient: DamageRecipientPredicate::SelfSource,
            combat,
            counter_name,
            amount,
            require_counter,
        },
    )
}

fn lower_redirect_to_source_rule(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    handler_id: &str,
) -> LoweringResult<Option<AbilityKind>> {
    if map.len() != 5
        || map.get("event").and_then(Value::as_str) != Some(EVENT_DAMAGE)
        || !is_version_one(map.get("schema_version").unwrap_or(&Value::Null))
    {
        return Err(LoweringError::native(format!(
            "malformed {handler_id} descriptor"
        )));
    }
    let condition = map
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native("redirect_to_source condition must be an object")
        })?;
    let modification = map
        .get("modification")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native("redirect_to_source modification must be an object")
        })?;

    for key in modification.keys() {
        if !matches!(
            key.as_str(),
            "destination" | "redirector_untapped" | "source_unblocked"
        ) {
            return Err(LoweringError::native(format!(
                "unsupported {handler_id} modification field {key:?}"
            )));
        }
    }
    if let Some(dest) = modification.get("destination") {
        if exact_str(dest, "modification.destination")? != "source" {
            return Err(LoweringError::native(format!(
                "{handler_id} requires modification.destination == \"source\""
            )));
        }
    }

    let mut trimmed_condition = condition.clone();
    let cond_redirector_untapped = match trimmed_condition.remove("redirector_untapped") {
        None | Some(Value::Null) => None,
        Some(val) => Some(exact_bool(&val, "condition.redirector_untapped")?),
    };
    let mut cond_source_unblocked = false;
    if let Some(types_val) = trimmed_condition.get("source_types_all").cloned() {
        if let Some(arr) = types_val.as_array() {
            let mut filtered = Vec::with_capacity(arr.len());
            for item in arr {
                if item.as_str() == Some("unblocked") {
                    cond_source_unblocked = true;
                } else {
                    filtered.push(item.clone());
                }
            }
            if cond_source_unblocked {
                trimmed_condition.insert("source_types_all".to_string(), Value::Array(filtered));
            }
        }
    }

    let is_v2_condition = trimmed_condition.len() == 9;
    let (source, recipient, combat) =
        parse_damage_source_and_recipient(&trimmed_condition, is_v2_condition)?;
    let mod_redirector_untapped = match modification.get("redirector_untapped") {
        None | Some(Value::Null) => None,
        Some(val) => Some(exact_bool(val, "modification.redirector_untapped")?),
    };
    if let (Some(c), Some(m)) = (cond_redirector_untapped, mod_redirector_untapped) {
        if c != m {
            return Err(LoweringError::native(
                "conflicting redirector_untapped between condition and modification",
            ));
        }
    }
    let redirector_untapped = cond_redirector_untapped
        .or(mod_redirector_untapped)
        .unwrap_or(false);
    let mod_source_unblocked = match modification.get("source_unblocked") {
        None | Some(Value::Null) => false,
        Some(val) => exact_bool(val, "modification.source_unblocked")?,
    };
    let source_unblocked = cond_source_unblocked || mod_source_unblocked;
    finish_rule(
        ctx,
        DamageRule::RedirectToSource {
            source,
            recipient,
            combat,
            redirector_untapped,
            source_unblocked,
        },
    )
}

fn lower_redirect_to_attached_rule(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    handler_id: &str,
    expected_destination: &str,
) -> LoweringResult<Option<AbilityKind>> {
    if map.len() != 5
        || map.get("event").and_then(Value::as_str) != Some(EVENT_DAMAGE)
        || !is_version_one(map.get("schema_version").unwrap_or(&Value::Null))
    {
        return Err(LoweringError::native(format!(
            "malformed {handler_id} descriptor"
        )));
    }
    let condition = map
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("redirect-to-attached condition must be an object"))?;
    let modification = map
        .get("modification")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native("redirect-to-attached modification must be an object")
        })?;
    if modification.len() != 1
        || modification.get("destination").and_then(Value::as_str) != Some(expected_destination)
    {
        return Err(LoweringError::native(format!(
            "{handler_id} requires modification.destination == {expected_destination:?}"
        )));
    }
    let is_v2_condition = condition.len() == 9;
    let (source, recipient, combat) =
        parse_damage_source_and_recipient(condition, is_v2_condition)?;
    finish_rule(
        ctx,
        DamageRule::RedirectToAttached {
            source,
            recipient,
            combat,
            required_type: CardType::Creature,
        },
    )
}

fn lower_fixed_remainder_rule(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    if map.len() != 5
        || map.get("event").and_then(Value::as_str) != Some(EVENT_DAMAGE)
        || !is_version_one(map.get("schema_version").unwrap_or(&Value::Null))
    {
        return Err(LoweringError::native(format!(
            "malformed {HANDLER_PREVENT_FIXED_REMAINDER_V1} descriptor"
        )));
    }
    let condition = map
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("fixed_remainder condition must be an object"))?;
    let modification = map
        .get("modification")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("fixed_remainder modification must be an object"))?;
    if condition.len() != 2 || modification.len() != 1 {
        return Err(LoweringError::native(
            "fixed_remainder condition/modification fields are closed",
        ));
    }
    let remaining_i32 = exact_i32(
        modification.get("damage_remaining").unwrap_or(&Value::Null),
        "modification.damage_remaining",
    )?;
    if remaining_i32 <= 0 {
        return Err(LoweringError::native(
            "fixed_remainder damage_remaining must be positive",
        ));
    }
    let subtype = exact_str(
        condition.get("subtype").unwrap_or(&Value::Null),
        "condition.subtype",
    )?
    .trim()
    .to_ascii_lowercase();
    if subtype.is_empty() {
        return Err(LoweringError::native(
            "fixed_remainder condition.subtype must be non-empty",
        ));
    }
    let (recipient_exclude_self, include_controller) = match exact_str(
        condition.get("kind").unwrap_or(&Value::Null),
        "condition.kind",
    )? {
        "other_controlled_subtype" => (true, false),
        "controller_or_controlled_subtype" => (false, true),
        other => {
            return Err(LoweringError::native(format!(
                "unsupported fixed_remainder condition.kind {other:?}"
            )));
        }
    };
    finish_rule(
        ctx,
        DamageRule::PreventAllBut {
            remaining: remaining_i32 as u32,
            source: ObjectPredicate::default(),
            recipient: DamageRecipientPredicate::ControllerPermanent,
            combat: None,
            recipient_subtype: Some(subtype),
            recipient_exclude_self,
            include_controller,
        },
    )
}

fn lower_self_threshold_prevention_rule(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    if map.len() != 5
        || map.get("event").and_then(Value::as_str) != Some(EVENT_DAMAGE)
        || map.get("schema_version").and_then(Value::as_u64) != Some(4)
    {
        return Err(LoweringError::native(format!(
            "malformed {HANDLER_PREVENT_SELF_THRESHOLD_V4} descriptor"
        )));
    }
    let condition = map
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("self_threshold condition must be an object"))?;
    let modification = map
        .get("modification")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("self_threshold modification must be an object"))?;
    if modification.len() != 1 {
        return Err(LoweringError::native(
            "self_threshold modification fields are closed",
        ));
    }
    let amount_i32 = exact_i32(
        modification.get("amount").unwrap_or(&Value::Null),
        "modification.amount",
    )?;
    if amount_i32 <= 0 {
        return Err(LoweringError::native(
            "self_threshold modification.amount must be positive",
        ));
    }
    let is_v2_condition = condition.len() == 9;
    let (source, raw_recipient, combat) =
        parse_damage_source_and_recipient(condition, is_v2_condition)?;
    if !matches!(
        raw_recipient,
        DamageRecipientPredicate::AnyPermanent | DamageRecipientPredicate::SelfSource
    ) {
        return Err(LoweringError::native(format!(
            "unsupported self_threshold recipient {raw_recipient:?}"
        )));
    }
    finish_rule(
        ctx,
        DamageRule::PreventIfAtMost {
            max_amount: amount_i32 as u32,
            source,
            recipient: DamageRecipientPredicate::SelfSource,
            combat,
        },
    )
}

fn lower_chosen_player_quantity_rule(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    if map.len() != 5
        || map.get("event").and_then(Value::as_str) != Some(EVENT_DAMAGE)
        || map.get("schema_version").and_then(Value::as_u64) != Some(3)
    {
        return Err(LoweringError::native(format!(
            "malformed {HANDLER_QUANTITY_CHOSEN_PLAYER_V3} descriptor"
        )));
    }
    let condition = map
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("chosen-player condition must be an object"))?;
    if condition.len() != 1
        || condition.get("recipient_scope").and_then(Value::as_str)
            != Some("chosen_player_or_controlled_permanent")
    {
        return Err(LoweringError::native(
            "chosen-player damage rule requires recipient_scope == \"chosen_player_or_controlled_permanent\"",
        ));
    }
    let modification = map
        .get("modification")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("chosen-player modification must be an object"))?;
    if modification.len() != 2 {
        return Err(LoweringError::native(
            "chosen-player modification fields are closed",
        ));
    }
    let multiplier = exact_i32(
        modification.get("multiplier").unwrap_or(&Value::Null),
        "modification.multiplier",
    )?;
    let additional = exact_i32(
        modification.get("additional").unwrap_or(&Value::Null),
        "modification.additional",
    )?;
    let rule = if multiplier >= 2 && additional == 0 {
        DamageRule::Multiply {
            factor: multiplier as u32,
            source: ObjectPredicate::default(),
            recipient: DamageRecipientPredicate::ChosenPlayerOrControlledPermanent,
            combat: None,
        }
    } else if multiplier == 1 && additional > 0 {
        DamageRule::AddAmount {
            source: ObjectPredicate::default(),
            recipient: DamageRecipientPredicate::ChosenPlayerOrControlledPermanent,
            combat: None,
            amount: additional as u32,
        }
    } else {
        return Err(LoweringError::native(format!(
            "unsupported chosen-player modification (multiplier={multiplier}, additional={additional})"
        )));
    };
    finish_rule(ctx, rule)
}

fn lower_noncombat_life_gain_rule(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    if map.len() != 5
        || map.get("event").and_then(Value::as_str) != Some(EVENT_DAMAGE)
        || !is_version_one(map.get("schema_version").unwrap_or(&Value::Null))
    {
        return Err(LoweringError::native(format!(
            "malformed {HANDLER_PREVENT_NONCOMBAT_LIFE_GAIN_V1} descriptor"
        )));
    }
    let condition = map
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("noncombat_life_gain condition must be an object"))?;
    let modification = map
        .get("modification")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native("noncombat_life_gain modification must be an object")
        })?;
    if condition.len() != 2 || modification.len() != 2 {
        return Err(LoweringError::native(
            "noncombat_life_gain condition/modification fields are closed",
        ));
    }
    let combat = match exact_str(
        condition.get("damage_kind").unwrap_or(&Value::Null),
        "condition.damage_kind",
    )? {
        "noncombat" => Some(false),
        "combat" => Some(true),
        "all" | "any" => None,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported noncombat_life_gain damage_kind {other:?}"
            )));
        }
    };
    let recipient = match exact_str(
        condition.get("recipient").unwrap_or(&Value::Null),
        "condition.recipient",
    )? {
        "controller" => DamageRecipientPredicate::Controller,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported noncombat_life_gain recipient {other:?}"
            )));
        }
    };
    if modification.get("amount").and_then(Value::as_str) != Some("all")
        || modification.get("life_gain").and_then(Value::as_str) != Some("prevented_amount")
    {
        return Err(LoweringError::native(
            "noncombat_life_gain requires amount == \"all\" and life_gain == \"prevented_amount\"",
        ));
    }
    finish_rule(
        ctx,
        DamageRule::PreventAllWithAftermath {
            source: ObjectPredicate::default(),
            recipient,
            combat,
            recipient_exclude_self: false,
            source_controller_turn_only: false,
            application_group: None,
            aftermath: DamagePreventionAftermath::GainLifeToController,
        },
    )
}

fn lower_prevent_all_mill_rule(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    handler_id: &str,
    aftermath: DamagePreventionAftermath,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(AbilityKind::DamageRule {
        rule:
            DamageRule::PreventAll {
                source,
                recipient,
                combat,
                source_controller_turn_only,
                application_group,
            },
    }) = lower_prevent_all_rule(ctx, map)?
    else {
        return Err(LoweringError::native(format!(
            "malformed {handler_id} descriptor"
        )));
    };
    finish_rule(
        ctx,
        DamageRule::PreventAllWithAftermath {
            source,
            recipient,
            combat,
            recipient_exclude_self: false,
            source_controller_turn_only,
            application_group,
            aftermath,
        },
    )
}

fn lower_other_controlled_creature_counters_rule(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    if map.len() != 3
        || map.get("event").and_then(Value::as_str) != Some(EVENT_DAMAGE)
        || !is_version_one(map.get("schema_version").unwrap_or(&Value::Null))
    {
        return Err(LoweringError::native(format!(
            "malformed {HANDLER_PREVENT_OTHER_CREATURE_COUNTERS_V1} descriptor"
        )));
    }
    finish_rule(
        ctx,
        DamageRule::PreventAllWithAftermath {
            source: ObjectPredicate::default(),
            recipient: DamageRecipientPredicate::ControllerPermanentOfType {
                card_type: CardType::Creature,
            },
            combat: None,
            recipient_exclude_self: true,
            source_controller_turn_only: false,
            application_group: None,
            aftermath: DamagePreventionAftermath::PutCountersOnRecipient {
                counter_name: "+1/+1".to_string(),
                per_damage: 1,
            },
        },
    )
}

fn lower_self_combat_counters_mill_rule(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    if map.len() != 3
        || map.get("event").and_then(Value::as_str) != Some(EVENT_DAMAGE)
        || !is_version_one(map.get("schema_version").unwrap_or(&Value::Null))
    {
        return Err(LoweringError::native(format!(
            "malformed {HANDLER_REPLACE_SELF_COMBAT_COUNTERS_MILL_V1} descriptor"
        )));
    }
    finish_rule(
        ctx,
        DamageRule::ReplaceWithCountersAndMill {
            source_is_self: true,
            recipient: DamageRecipientPredicate::AnyPlayer,
            combat: Some(true),
            counter_name: "+1/+1".to_string(),
            counter_per_damage: 1,
            mill_factor: 1,
        },
    )
}

/// Lower `damage` (`AddAmount`, `Multiply`, `PreventAmount`, `PreventAll`,
/// `PreventAndRemoveCounter`, `RedirectToSource`) and `damage.permission`
/// (`ProhibitPrevention`, `ProhibitPreventionScoped`) abilities into
/// `AbilityKind::DamageRule`.
mod damage_result;

pub fn lower_damage_rule(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event == "damage.results" {
        return damage_result::lower_controller_life_floor(ctx, ability).map(Some);
    }
    if ability.event == EVENT_DAMAGE {
        if !has_static_battlefield_shell(ability, EVENT_DAMAGE) {
            return Ok(None);
        }
        let Some(map) = ability.handlers[0].as_object() else {
            return Ok(None);
        };
        return match map.get("handler_id").and_then(Value::as_str) {
            Some(handler_id @ (HANDLER_QUANTITY_V1 | HANDLER_QUANTITY_V2)) => {
                lower_quantity_rule(ctx, map, handler_id)
            }
            Some(HANDLER_SOURCE_QUALIFIED_DOUBLE_V1) => {
                if map.get("condition").and_then(|condition| condition.get("scope"))
                    .and_then(Value::as_str) == Some("self_combat_damage_to_player")
                    && !["damage.replacement.source_qualified_double", "damage.replacement.static_quantity"]
                        .into_iter().all(|cap| ability.has_capability(cap))
                {
                    return Err(LoweringError::native("self combat damage doubling capability is missing"));
                }
                lower_source_qualified_double(ctx, map)
            }
            Some(handler @ (HANDLER_EQUIPPED_DOUBLE_DEALT | HANDLER_EQUIPPED_DOUBLE_RECEIVED
                | HANDLER_ENCHANTED_DOUBLE_DEALT)) => lower_attachment_combat_doubling(ctx, ability, map, handler),
            Some(HANDLER_RED_OR_ARTIFACT_BONUS_V1) => lower_red_or_artifact_bonus(ctx, map),
            Some(
                handler_id @ (HANDLER_PREVENT_FIXED_V1
                | HANDLER_PREVENT_FIXED_V2
                | HANDLER_PREVENT_UNTAPPED_V3
                | HANDLER_PREVENT_EQUIPPED_V4),
            ) => {
                let lowered = lower_fixed_prevention_rule(ctx, map, handler_id)?;
                if matches!(lowered, Some(AbilityKind::DamageRule { rule: DamageRule::PreventMatchingPermanent { .. } }))
                    && !ability.has_capability("damage.prevention.static_fixed")
                {
                    return Err(LoweringError::native("filtered fixed prevention requires fixed damage prevention capability"));
                }
                Ok(lowered)
            }
            Some(HANDLER_PREVENT_SELF_COUNTER_V1) => lower_prevent_self_counter_rule(ctx, map),
            Some(handler_id @ (HANDLER_REDIRECT_TO_SOURCE_V1 | HANDLER_REDIRECT_TO_SOURCE_HYPHEN_V1)) => {
                lower_redirect_to_source_rule(ctx, map, handler_id)
            }
            Some(HANDLER_REDIRECT_TO_ENCHANTED_V1) => lower_redirect_to_attached_rule(
                ctx,
                map,
                HANDLER_REDIRECT_TO_ENCHANTED_V1,
                "enchanted_creature",
            ),
            Some(HANDLER_REDIRECT_TO_EQUIPPED_V1) => lower_redirect_to_attached_rule(
                ctx,
                map,
                HANDLER_REDIRECT_TO_EQUIPPED_V1,
                "equipped_creature",
            ),
            Some(HANDLER_PREVENT_FIXED_REMAINDER_V1) => lower_fixed_remainder_rule(ctx, map),
            Some(HANDLER_PREVENT_SELF_THRESHOLD_V4) => {
                lower_self_threshold_prevention_rule(ctx, map)
            }
            Some(HANDLER_QUANTITY_CHOSEN_PLAYER_V3) => lower_chosen_player_quantity_rule(ctx, map),
            Some(HANDLER_PREVENT_NONCOMBAT_LIFE_GAIN_V1) => {
                lower_noncombat_life_gain_rule(ctx, map)
            }
            Some(HANDLER_PREVENT_CONTROLLER_TWICE_MILL_V1) => lower_prevent_all_mill_rule(
                ctx,
                map,
                HANDLER_PREVENT_CONTROLLER_TWICE_MILL_V1,
                DamagePreventionAftermath::MillRecipient { factor: 2 },
            ),
            Some(HANDLER_PREVENT_OPPONENTS_MILL_V1) => lower_prevent_all_mill_rule(
                ctx,
                map,
                HANDLER_PREVENT_OPPONENTS_MILL_V1,
                DamagePreventionAftermath::MillOpponents { factor: 1 },
            ),
            Some(HANDLER_PREVENT_OTHER_CREATURE_COUNTERS_V1) => {
                lower_other_controlled_creature_counters_rule(ctx, map)
            }
            Some(HANDLER_REPLACE_SELF_COMBAT_COUNTERS_MILL_V1) => {
                lower_self_combat_counters_mill_rule(ctx, map)
            }
            Some(HANDLER_PREVENT_ALL_V1) => {
                let lowered = lower_prevent_all_rule(ctx, map)?;
                if let Some(AbilityKind::DamageRule { rule: DamageRule::PreventLinked { scope } }) = &lowered
                    && scope.requires_attacking_recipient()
                    && !ability.has_capability("damage.prevention.persistent_amount")
                {
                    return Err(LoweringError::native(
                        "attacker prevention requires persistent damage prevention capability",
                    ));
                }
                if matches!(lowered, Some(AbilityKind::DamageRule { rule: DamageRule::PreventMatchingPermanent { .. } }))
                    && !ability.has_capability("damage.prevention.persistent_amount")
                {
                    return Err(LoweringError::native("filtered prevention requires persistent damage prevention capability"));
                }
                Ok(lowered)
            }
            Some("prevention.damage.half_rounded_up.v1") => {
                let cond = map.get("condition").and_then(Value::as_object);
                let modif = map.get("modification").and_then(Value::as_object);
                if map.len() != 5
                    || map.get("event").and_then(Value::as_str) != Some(EVENT_DAMAGE)
                    || !is_version_one(map.get("schema_version").unwrap_or(&Value::Null))
                {
                    return Err(LoweringError::native(
                        "malformed prevention.damage.half_rounded_up.v1 descriptor",
                    ));
                }
                let Some(cond) = cond else {
                    return Ok(None);
                };
                let Some(modif) = modif else {
                    return Ok(None);
                };
                if cond.len() != 1
                    || cond.get("recipient").and_then(Value::as_str)
                        != Some("controller_or_controlled_permanent")
                    || modif.len() != 2
                    || modif.get("amount").and_then(Value::as_str) != Some("half")
                    || modif.get("rounding").and_then(Value::as_str) != Some("up")
                {
                    return Ok(None);
                }
                finish_rule(
                    ctx,
                    DamageRule::PreventHalfRoundedUp {
                        source: ObjectPredicate::default(),
                        recipient: DamageRecipientPredicate::ControllerOrControllerPermanent,
                        combat: None,
                    },
                )
            }
            _ => Ok(None),
        };
    }
    if ability.event == EVENT_PERMISSION {
        return lower_prevention_prohibition(ctx, ability);
    }
    Ok(None)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord};
    use serde_json::json;

    fn damage_ability(handler: Value, event: &str, caps: &[&str]) -> AbilityIR {
        AbilityIR {
            key: "oracle:static:front:n1".into(),
            event: event.into(),
            active_zone: "battlefield".into(),
            coverage: vec![COVERAGE_CURRENT_FRAGMENT.into()],
            capability_dependencies: caps.iter().map(|s| (*s).to_string()).collect(),
            handlers: vec![handler],
            ..AbilityIR::default()
        }
    }

    fn v2_condition(
        source_rel: &str,
        target_rel: &str,
        target_kinds: Value,
        source_types_all: Value,
        source_types_any: Value,
        source_colors_all: Value,
        target_types_all: Value,
        combat: Value,
        exclude_source_ref: bool,
    ) -> Value {
        json!({
            "source_controller_relation": source_rel,
            "target_controller_relation": target_rel,
            "target_kinds": target_kinds,
            "source_types_all": source_types_all,
            "source_types_any": source_types_any,
            "source_colors_all": source_colors_all,
            "target_types_all": target_types_all,
            "combat": combat,
            "exclude_source_ref": exclude_source_ref,
        })
    }

    #[test]
    fn filtered_permanent_prevention_preserves_subtype_combat_and_exclusion() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let handler = json!({
            "handler_id":HANDLER_PREVENT_ALL_V1, "schema_version":1, "event":"damage",
            "modification":{"amount":"all"},
            "condition":{"scopes":[{
                "damage_kind":"any", "source_controller_turn_only":false,
                "scope":{
                    "source_controller_relation":"any","target_controller_relation":"source_controller",
                    "target_kinds":["permanent"],"source_characteristics_all":[],
                    "source_characteristics_any":[],"source_characteristics_none":[],
                    "source_colors_any":[],"source_colors_none":[],
                    "target_characteristics_all":["attacking","creature","soldier"],
                    "target_characteristics_any":[],"target_characteristics_none":[],
                    "source_ref":null,"target_ref":null,
                    "excluded_source_ref":null,"excluded_target_ref":"$source"
                }
            }]}
        });
        let ability = damage_ability(handler, EVENT_DAMAGE, &["damage.prevention.persistent_amount"]);
        assert_eq!(lower_damage_rule(&ctx, &ability).unwrap(),
            Some(AbilityKind::DamageRule { rule: DamageRule::PreventMatchingPermanent {
                source: ObjectPredicate::default(),
                recipient: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature],
                    subtypes_all: vec!["soldier".to_string()],
                    exclude_source: true,
                    combat_state: Some(CombatStateFilter::Attacking),
                    ..ObjectPredicate::default()
                },
                combat: None,
                amount: None,
            }}));
        for (field, value) in [
            ("target_kinds", json!(["player"])),
            ("excluded_target_ref", json!("$target.0")),
            ("target_characteristics_all", json!(["blocking","creature","soldier"])),
            ("target_characteristics_all", json!(["creature","not-a-creature-type"])),
            ("extra", json!(true)),
        ] {
            let mut bad = ability.clone();
            bad.handlers[0]["condition"]["scopes"][0]["scope"][field] = value;
            assert!(lower_damage_rule(&ctx, &bad).is_err());
        }
        let mut missing = ability.clone();
        missing.capability_dependencies.clear();
        assert!(lower_damage_rule(&ctx, &missing).is_err());
        let old = LoweringContext::new(&record, &program, 5);
        assert!(lower_damage_rule(&old, &ability).is_err());
    }

    #[test]
    fn attacking_prevention_requires_exact_controlled_creature_scope() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let legacy = LoweringContext::new(&record, &program, 5);
        for (kind, types, expected) in [
            ("any", json!(["attacking","creature"]),
                LinkedPrevention::ToControlledAttacker { combat_only: false }),
            ("combat", json!(["attacking","creature"]),
                LinkedPrevention::ToControlledAttacker { combat_only: true }),
            ("combat", json!(["artifact","attacking","creature"]),
                LinkedPrevention::CombatToControlledArtifactAttacker),
        ] {
            let handler = json!({
                "handler_id":HANDLER_PREVENT_ALL_V1, "schema_version":1, "event":"damage",
                "modification":{"amount":"all"},
                "condition":{"scopes":[{
                    "damage_kind":kind, "source_controller_turn_only":false,
                    "scope":{
                        "source_controller_relation":"any","target_controller_relation":"source_controller",
                        "target_kinds":["permanent"],"source_characteristics_all":[],
                        "source_characteristics_any":[],"source_characteristics_none":[],
                        "source_colors_any":[],"source_colors_none":[],
                        "target_characteristics_all":types,"target_characteristics_any":[],
                        "target_characteristics_none":[],"source_ref":null,"target_ref":null,
                        "excluded_source_ref":null,"excluded_target_ref":null
                    }
                }]}
            });
            let ability = damage_ability(handler, EVENT_DAMAGE, &["damage.prevention.persistent_amount"]);
            assert_eq!(lower_damage_rule(&ctx, &ability).unwrap(),
                Some(AbilityKind::DamageRule { rule: DamageRule::PreventLinked { scope: expected } }));
            assert!(lower_damage_rule(&legacy, &ability).is_err());
            let mut missing = ability.clone();
            missing.capability_dependencies.clear();
            assert!(lower_damage_rule(&ctx, &missing).is_err());
            for (field, value) in [
                ("target_controller_relation", json!("opponent")),
                ("target_kinds", json!(["player"])),
                ("target_characteristics_all", json!(["attacking"])),
                ("target_characteristics_all", json!(["attacking","blocking","creature"])),
                ("source_colors_any", json!(["R"])),
            ] {
                let mut bad = ability.clone();
                bad.handlers[0]["condition"]["scopes"][0]["scope"][field] = value;
                assert!(lower_damage_rule(&ctx, &bad).is_err());
            }
        }
    }

    #[test]
    fn linked_prevention_requires_matching_complete_scopes() {
        let mut to = json!({
            "damage_kind":"combat", "application_group":"dealt_to_and_by",
            "source_controller_turn_only":false,
            "scope":{
                "source_controller_relation":"any","target_controller_relation":"any",
                "target_kinds":[],"source_characteristics_all":[],"source_characteristics_any":[],
                "source_characteristics_none":[],"source_colors_any":[],"source_colors_none":[],
                "target_characteristics_all":[],"target_characteristics_any":[],"target_characteristics_none":[],
                "source_ref":null,"target_ref":"$attached","excluded_source_ref":null,"excluded_target_ref":null
            }
        });
        let mut by = to.clone();
        by["scope"]["target_ref"] = Value::Null;
        by["scope"]["source_ref"] = json!("$attached");
        assert_eq!(linked_prevention(&[to.clone(), by.clone()]),
            Some(LinkedPrevention::ToOrByAttached { combat_only: true }));
        assert!(linked_prevention(&[by.clone()]).is_none());
        by["application_group"] = json!("other");
        assert!(linked_prevention(&[to.clone(), by.clone()]).is_none());
        by.as_object_mut().unwrap().remove("application_group");
        assert_eq!(linked_prevention(&[by.clone()]),
            Some(LinkedPrevention::ByAttached { combat_only: true }));
        by["source_controller_turn_only"] = json!(true);
        assert!(linked_prevention(&[by]).is_none());
        to["scope"]["source_colors_any"] = json!(["W"]);
        assert!(linked_prevention(&[to]).is_none());
    }

    #[test]
    fn lowers_narrow_and_widened_add_amount() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        let torbran = damage_ability(
            json!({
                "handler_id": HANDLER_QUANTITY_V2,
                "schema_version": 2,
                "event": "damage",
                "condition": v2_condition(
                    "source_controller", "opponent", json!([]),
                    json!([]), json!([]), json!(["R"]), json!([]), json!(null), false
                ),
                "modification": { "multiplier": 1, "additional": 2 },
            }),
            EVENT_DAMAGE,
            &["damage.replacement.static_quantity"],
        );
        let lowered = lower_damage_rule(&ctx_v5, &torbran).unwrap().unwrap();
        match lowered {
            AbilityKind::DamageRule { rule } => {
                assert_eq!(rule.closed_addition(), Some((ManaColor::Red, 2)));
                assert!(!rule.requires_v6());
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let spells = damage_ability(
            json!({
                "handler_id": HANDLER_QUANTITY_V2,
                "schema_version": 2,
                "event": "damage",
                "condition": v2_condition(
                    "source_controller", "opponent", json!([]),
                    json!([]), json!(["instant", "sorcery"]), json!([]), json!([]), json!(false), false
                ),
                "modification": { "multiplier": 1, "additional": 2 },
            }),
            EVENT_DAMAGE,
            &["damage.replacement.static_quantity"],
        );
        assert!(lower_damage_rule(&ctx_v5, &spells).is_err());
        match lower_damage_rule(&ctx_v6, &spells).unwrap().unwrap() {
            AbilityKind::DamageRule {
                rule:
                    DamageRule::AddAmount {
                        source,
                        recipient,
                        combat,
                        amount,
                    },
            } => {
                assert_eq!(source.types_any, vec![CardType::Instant, CardType::Sorcery]);
                assert_eq!(
                    recipient,
                    DamageRecipientPredicate::OpponentOrOpponentPermanent
                );
                assert_eq!(combat, Some(false));
                assert_eq!(amount, 2);
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let mixed = damage_ability(
            json!({
                "handler_id": HANDLER_QUANTITY_V2,
                "schema_version": 2,
                "event": "damage",
                "condition": v2_condition(
                    "source_controller", "opponent", json!([]),
                    json!([]), json!(["instant", "lizard"]), json!([]), json!([]), json!(null), false
                ),
                "modification": { "multiplier": 1, "additional": 1 },
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(lower_damage_rule(&ctx_v6, &mixed).is_err());
    }

    #[test]
    fn lowers_multiply_rules_and_rejects_combined_modifications() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);

        let furnace = damage_ability(
            json!({
                "handler_id": HANDLER_QUANTITY_V1,
                "schema_version": 1,
                "event": "damage",
                "condition": {
                    "source_controller_relation": "any",
                    "target_controller_relation": "any",
                    "target_kinds": [],
                    "source_types_all": [],
                    "target_types_all": [],
                    "combat": null,
                },
                "modification": { "multiplier": 2, "additional": 0 },
            }),
            EVENT_DAMAGE,
            &[],
        );
        match lower_damage_rule(&ctx, &furnace).unwrap().unwrap() {
            AbilityKind::DamageRule {
                rule:
                    DamageRule::Multiply {
                        factor,
                        recipient,
                        combat,
                        ..
                    },
            } => {
                assert_eq!(factor, 2);
                assert_eq!(recipient, DamageRecipientPredicate::Any);
                assert_eq!(combat, None);
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let city = damage_ability(
            json!({
                "handler_id": HANDLER_QUANTITY_V1,
                "schema_version": 1,
                "event": "damage",
                "condition": {
                    "source_controller_relation": "source_controller",
                    "target_controller_relation": "any",
                    "target_kinds": [],
                    "source_types_all": [],
                    "target_types_all": [],
                    "combat": null,
                },
                "modification": { "multiplier": 3, "additional": 0 },
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(matches!(
            lower_damage_rule(&ctx, &city).unwrap().unwrap(),
            AbilityKind::DamageRule {
                rule: DamageRule::Multiply { factor: 3, .. }
            }
        ));

        let combined = damage_ability(
            json!({
                "handler_id": HANDLER_QUANTITY_V1,
                "schema_version": 1,
                "event": "damage",
                "condition": {
                    "source_controller_relation": "any",
                    "target_controller_relation": "any",
                    "target_kinds": [],
                    "source_types_all": [],
                    "target_types_all": [],
                    "combat": null,
                },
                "modification": { "multiplier": 2, "additional": 1 },
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(lower_damage_rule(&ctx, &combined).is_err());
    }

    #[test]
    fn lowers_fixed_and_all_damage_prevention() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);

        let colored = damage_ability(
            json!({
                "handler_id": HANDLER_PREVENT_FIXED_V2,
                "schema_version": 2,
                "event": "damage",
                "condition": v2_condition(
                    "opponent", "source_controller", json!(["player"]),
                    json!([]), json!([]), json!(["R"]), json!([]), json!(true), false
                ),
                "modification": { "amount": 2 },
            }),
            EVENT_DAMAGE,
            &[],
        );
        match lower_damage_rule(&ctx, &colored).unwrap().unwrap() {
            AbilityKind::DamageRule {
                rule:
                    DamageRule::PreventAmount {
                        amount,
                        source,
                        recipient,
                        combat,
                        source_untapped,
                    },
            } => {
                assert_eq!(amount, 2);
                assert_eq!(source.controller, ControllerRelation::Opponent);
                assert_eq!(source.colors_all, vec![ManaColor::Red]);
                assert_eq!(recipient, DamageRecipientPredicate::Controller);
                assert_eq!(combat, Some(true));
                assert!(!source_untapped);
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let untapped = damage_ability(
            json!({
                "handler_id": HANDLER_PREVENT_UNTAPPED_V3,
                "schema_version": 3,
                "event": "damage",
                "condition": {
                    "source_controller_relation": "any",
                    "target_controller_relation": "source_controller",
                    "target_kinds": ["player"],
                    "source_types_all": ["creature"],
                    "target_types_all": [],
                    "combat": true,
                },
                "modification": { "amount": 1 },
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(matches!(
            lower_damage_rule(&ctx, &untapped).unwrap().unwrap(),
            AbilityKind::DamageRule {
                rule: DamageRule::PreventAmount {
                    amount: 1,
                    source_untapped: true,
                    ..
                }
            }
        ));

        let prevent_all = damage_ability(
            json!({
                "handler_id": HANDLER_PREVENT_ALL_V1,
                "schema_version": 1,
                "event": "damage",
                "condition": {
                    "scopes": [{
                        "damage_kind": "combat",
                        "source_controller_turn_only": false,
                        "scope": {
                            "source_controller_relation": "any",
                            "target_controller_relation": "source_controller",
                            "target_kinds": [],
                            "source_characteristics_all": ["creature"],
                            "source_characteristics_any": [],
                            "source_characteristics_none": [],
                            "source_colors_any": [],
                            "source_colors_none": [],
                            "target_characteristics_all": [],
                            "target_characteristics_any": [],
                            "target_characteristics_none": [],
                            "source_ref": null,
                            "target_ref": null,
                            "excluded_source_ref": null,
                            "excluded_target_ref": null,
                        }
                    }]
                },
                "modification": { "amount": "all" },
            }),
            EVENT_DAMAGE,
            &[],
        );
        match lower_damage_rule(&ctx, &prevent_all).unwrap().unwrap() {
            AbilityKind::DamageRule {
                rule:
                    DamageRule::PreventAll {
                        source,
                        recipient,
                        combat,
                        source_controller_turn_only,
                        application_group,
                    },
            } => {
                assert_eq!(source.types_all, vec![CardType::Creature]);
                assert_eq!(
                    recipient,
                    DamageRecipientPredicate::ControllerOrControllerPermanent
                );
                assert_eq!(combat, Some(true));
                assert!(!source_controller_turn_only);
                assert_eq!(application_group, None);
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let prevent_all_any = damage_ability(
            json!({
                "handler_id": HANDLER_PREVENT_ALL_V1,
                "schema_version": 1,
                "event": "damage",
                "condition": {
                    "scopes": [{
                        "damage_kind": "any",
                        "source_controller_turn_only": false,
                        "scope": {
                            "source_controller_relation": "any",
                            "target_controller_relation": "source_controller",
                            "target_kinds": [],
                            "source_characteristics_all": ["creature"],
                            "source_characteristics_any": [],
                            "source_characteristics_none": [],
                            "source_colors_any": [],
                            "source_colors_none": [],
                            "target_characteristics_all": [],
                            "target_characteristics_any": [],
                            "target_characteristics_none": [],
                            "source_ref": null,
                            "target_ref": null,
                            "excluded_source_ref": null,
                            "excluded_target_ref": null,
                        }
                    }]
                },
                "modification": { "amount": "all" },
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(matches!(
            lower_damage_rule(&ctx, &prevent_all_any).unwrap(),
            Some(AbilityKind::DamageRule {
                rule: DamageRule::PreventAll { combat: None, .. }
            })
        ));
    }

    #[test]
    fn lowers_all_prevention_prohibition_scopes() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);

        let make = |scope: &str, caps: &[&str]| {
            damage_ability(
                json!({
                    "handler_id": HANDLER_PROHIBITION,
                    "schema_version": 1,
                    "event": EVENT_PERMISSION,
                    "rule": { "schema_version": 1, "scope": scope },
                }),
                EVENT_PERMISSION,
                caps,
            )
        };

        assert!(matches!(
            lower_damage_rule(
                &ctx,
                &make("controller_creatures_combat", &[CAP_PROHIBITION])
            )
            .unwrap()
            .unwrap(),
            AbilityKind::DamageRule {
                rule: DamageRule::ProhibitPrevention(_)
            }
        ));
        assert!(matches!(
            lower_damage_rule(&ctx, &make("global", &[CAP_PROHIBITION]))
                .unwrap()
                .unwrap(),
            AbilityKind::DamageRule {
                rule: DamageRule::ProhibitPreventionScoped {
                    scope: PreventionProhibitionScope::Global,
                    source: None,
                    combat_only: false,
                }
            }
        ));
        assert!(lower_damage_rule(&ctx, &make("all_combat", &[CAP_PROHIBITION])).is_err());
        assert!(matches!(
            lower_damage_rule(
                &ctx,
                &make("all_combat", &[CAP_PROHIBITION, CAP_PROHIBITION_ALL_COMBAT])
            )
            .unwrap()
            .unwrap(),
            AbilityKind::DamageRule {
                rule: DamageRule::ProhibitPreventionScoped {
                    scope: PreventionProhibitionScope::AllCombat,
                    source: None,
                    combat_only: true,
                }
            }
        ));
        assert!(matches!(
            lower_damage_rule(&ctx, &make("controller_creatures", &[CAP_PROHIBITION]))
                .unwrap()
                .unwrap(),
            AbilityKind::DamageRule {
                rule: DamageRule::ProhibitPreventionScoped {
                    scope: PreventionProhibitionScope::ControllerCreatures,
                    source: Some(_),
                    combat_only: false,
                }
            }
        ));
        assert!(matches!(
            lower_damage_rule(&ctx, &make("self", &[CAP_PROHIBITION]))
                .unwrap()
                .unwrap(),
            AbilityKind::DamageRule {
                rule: DamageRule::ProhibitPreventionScoped {
                    scope: PreventionProhibitionScope::SelfSource,
                    source: None,
                    combat_only: false,
                }
            }
        ));
    }

    #[test]
    fn prevents_damage_to_self_from_the_exact_source_subtype() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let lower = |scope| lower_damage_rule(&ctx, &damage_ability(json!({
            "handler_id": "prevention.damage.all.v1", "schema_version": 1, "event": "damage",
            "condition": {"scopes":[{"damage_kind":"any","scope":scope,"source_controller_turn_only":false}]},
            "modification": {"amount":"all"},
        }), EVENT_DAMAGE, &["damage.prevention.persistent_amount"]));
        let mut scope = json!({
            "excluded_source_ref":null,"excluded_target_ref":null,
            "source_characteristics_all":["desert"],"source_characteristics_any":[],
            "source_characteristics_none":[],"source_colors_any":[],"source_colors_none":[],
            "source_controller_relation":"any","source_ref":null,
            "target_characteristics_all":[],"target_characteristics_any":[],
            "target_characteristics_none":[],"target_controller_relation":"any",
            "target_kinds":[],"target_ref":"$source"
        });
        assert!(matches!(lower(scope.clone()).unwrap(), Some(AbilityKind::DamageRule {
            rule: DamageRule::PreventAll { source, recipient: DamageRecipientPredicate::SelfSource,
                combat: None, .. },
        }) if source == (ObjectPredicate {
            zones: vec![Zone::Battlefield], subtypes_any: vec!["desert".into()], ..Default::default()
        })));
        scope["source_characteristics_any"] = json!(["creature"]);
        assert!(lower(scope).is_err());
    }

    #[test]
    fn lowers_single_subtype_in_source_types_all() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);

        let calamity_bearer = damage_ability(
            json!({
                "handler_id": HANDLER_QUANTITY_V1,
                "schema_version": 1,
                "event": "damage",
                "condition": {
                    "source_controller_relation": "source_controller",
                    "target_controller_relation": "opponent",
                    "target_kinds": [],
                    "source_types_all": ["giant"],
                    "target_types_all": [],
                    "combat": null,
                },
                "modification": { "multiplier": 2, "additional": 0 },
            }),
            EVENT_DAMAGE,
            &[],
        );
        match lower_damage_rule(&ctx, &calamity_bearer).unwrap().unwrap() {
            AbilityKind::DamageRule {
                rule: DamageRule::Multiply { factor, source, .. },
            } => {
                assert_eq!(factor, 2);
                assert!(source.types_all.is_empty());
                assert_eq!(source.subtypes_any, vec!["giant"]);
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let creature_giant = damage_ability(
            json!({
                "handler_id": HANDLER_QUANTITY_V1,
                "schema_version": 1,
                "event": "damage",
                "condition": {
                    "source_controller_relation": "source_controller",
                    "target_controller_relation": "any",
                    "target_kinds": [],
                    "source_types_all": ["creature", "Giant"],
                    "target_types_all": [],
                    "combat": null,
                },
                "modification": { "multiplier": 2, "additional": 0 },
            }),
            EVENT_DAMAGE,
            &[],
        );
        match lower_damage_rule(&ctx, &creature_giant).unwrap().unwrap() {
            AbilityKind::DamageRule {
                rule: DamageRule::Multiply { source, .. },
            } => {
                assert_eq!(source.types_all, vec![CardType::Creature]);
                assert_eq!(source.subtypes_any, vec!["giant"]);
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let multi_subtype = damage_ability(
            json!({
                "handler_id": HANDLER_QUANTITY_V1,
                "schema_version": 1,
                "event": "damage",
                "condition": {
                    "source_controller_relation": "source_controller",
                    "target_controller_relation": "any",
                    "target_kinds": [],
                    "source_types_all": ["giant", "warrior"],
                    "target_types_all": [],
                    "combat": null,
                },
                "modification": { "multiplier": 2, "additional": 0 },
            }),
            EVENT_DAMAGE,
            &[],
        );
        match lower_damage_rule(&ctx, &multi_subtype).unwrap().unwrap() {
            AbilityKind::DamageRule {
                rule: DamageRule::Multiply { source, .. },
            } => {
                assert_eq!(source.subtypes_all, vec!["giant", "warrior"]);
                assert!(source.subtypes_any.is_empty());
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let conflicting_subtypes = damage_ability(
            json!({
                "handler_id": HANDLER_QUANTITY_V2,
                "schema_version": 2,
                "event": "damage",
                "condition": v2_condition(
                    "source_controller", "any", json!([]),
                    json!(["giant"]), json!(["wizard"]), json!([]), json!([]), json!(null), false
                ),
                "modification": { "multiplier": 2, "additional": 0 },
            }),
            EVENT_DAMAGE,
            &[],
        );
        match lower_damage_rule(&ctx, &conflicting_subtypes)
            .unwrap()
            .unwrap()
        {
            AbilityKind::DamageRule {
                rule: DamageRule::Multiply { source, .. },
            } => {
                assert_eq!(source.subtypes_all, vec!["giant"]);
                assert_eq!(source.subtypes_any, vec!["wizard"]);
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }
    }

    #[test]
    fn lowers_source_qualified_double_representable_scopes() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        let make = |scope: &str| {
            damage_ability(
                json!({
                    "handler_id": HANDLER_SOURCE_QUALIFIED_DOUBLE_V1,
                    "schema_version": 1,
                    "event": "damage",
                    "condition": { "scope": scope },
                    "modification": { "multiplier": 2, "additional": 0 },
                }),
                EVENT_DAMAGE,
                &["damage.replacement.source_qualified_double", "damage.replacement.static_quantity"],
            )
        };

        let fire_servant = make("red_instant_or_sorcery_spell");
        assert!(lower_damage_rule(&ctx_v5, &fire_servant).is_err());
        match lower_damage_rule(&ctx_v6, &fire_servant).unwrap().unwrap() {
            AbilityKind::DamageRule {
                rule:
                    DamageRule::Multiply {
                        factor,
                        source,
                        recipient,
                        combat,
                    },
            } => {
                assert_eq!(factor, 2);
                assert_eq!(source.zones, vec![Zone::Stack]);
                assert_eq!(source.controller, ControllerRelation::ContextController);
                assert_eq!(source.types_any, vec![CardType::Instant, CardType::Sorcery]);
                assert_eq!(source.colors_all, vec![ManaColor::Red]);
                assert_eq!(recipient, DamageRecipientPredicate::Any);
                assert_eq!(combat, None);
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        match lower_damage_rule(&ctx_v6, &make("creature_with_counters"))
            .unwrap()
            .unwrap()
        {
            AbilityKind::DamageRule {
                rule: DamageRule::Multiply { source, .. },
            } => {
                assert_eq!(source.zones, vec![Zone::Battlefield]);
                assert_eq!(source.types_all, vec![CardType::Creature]);
                assert_eq!(
                    source
                        .state_predicate
                        .as_ref()
                        .and_then(|s| s.has_any_counter),
                    Some(true)
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        match lower_damage_rule(&ctx_v6, &make("creature_with_plus_one_counters"))
            .unwrap()
            .unwrap()
        {
            AbilityKind::DamageRule {
                rule: DamageRule::Multiply { source, .. },
            } => {
                assert_eq!(source.zones, vec![Zone::Battlefield]);
                assert_eq!(source.types_all, vec![CardType::Creature]);
                assert_eq!(
                    source
                        .state_predicate
                        .as_ref()
                        .and_then(|s| s.counter_minimum.as_ref()),
                    Some(&CounterMinimumFilter {
                        counter_name: "+1/+1".to_string(),
                        minimum: 1,
                    })
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        match lower_damage_rule(&ctx_v6, &make("creature_entered_this_turn"))
            .unwrap()
            .unwrap()
        {
            AbilityKind::DamageRule {
                rule: DamageRule::Multiply { source, .. },
            } => {
                assert_eq!(source.zones, vec![Zone::Battlefield]);
                assert_eq!(source.types_all, vec![CardType::Creature]);
                assert_eq!(
                    source
                        .state_predicate
                        .as_ref()
                        .and_then(|s| s.entered_this_turn),
                    Some(true)
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let self_combat = make("self_combat_damage_to_player");
        assert_eq!(lower_damage_rule(&ctx_v6, &self_combat).unwrap(),
            Some(AbilityKind::DamageRule { rule: DamageRule::Multiply {
                factor: 2,
                source: ObjectPredicate { is_source: true, ..ObjectPredicate::default() },
                recipient: DamageRecipientPredicate::AnyPlayer,
                combat: Some(true),
            }}));
        let mut malformed = self_combat;
        malformed.handlers[0]["modification"]["multiplier"] = json!(3);
        assert!(lower_damage_rule(&ctx_v6, &malformed).is_err());
        assert!(lower_damage_rule(&ctx_v6, &make("source_chosen_creature_type")).is_err());
    }

    #[test]
    fn attachment_combat_doubling_keeps_dealer_and_recipient_roles() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        for (handler, cap, received, kinds, source_types) in [
            (HANDLER_EQUIPPED_DOUBLE_DEALT, "damage.replacement.equipped_creature_combat_double",
                false, json!(["player","permanent"]), json!([])),
            (HANDLER_EQUIPPED_DOUBLE_RECEIVED, "damage.replacement.equipped_creature_combat_double",
                true, json!(["permanent"]), json!(["creature"])),
            (HANDLER_ENCHANTED_DOUBLE_DEALT, "damage.replacement.enchanted_creature_combat_double",
                false, json!(["player","permanent"]), json!([])),
        ] {
            let ability = damage_ability(json!({
                "handler_id":handler, "event":EVENT_DAMAGE, "schema_version":1,
                "condition":{
                    "combat":true, "source_controller_relation":"any", "source_types_all":source_types,
                    "target_controller_relation":"any", "target_kinds":kinds, "target_types_all":[]
                },
                "modification":{"additional":0,"multiplier":2}
            }), EVENT_DAMAGE, &[cap, "attachment.reference.current_or_lki",
                "damage.replacement.static_quantity"]);
            assert_eq!(lower_damage_rule(&ctx, &ability).unwrap(),
                Some(AbilityKind::DamageRule { rule: DamageRule::Multiply {
                    factor: 2,
                    source: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        is_source_attached_object: (!received).then_some(true),
                        exclude_attached_object: received,
                        ..ObjectPredicate::default()
                    },
                    recipient: if received {
                        DamageRecipientPredicate::SourceAttachedObjectOfType { card_type: CardType::Creature }
                    } else { DamageRecipientPredicate::Any },
                    combat: Some(true),
                }}));
            let mut bad = ability.clone();
            bad.handlers[0]["condition"]["combat"] = json!(false);
            assert!(lower_damage_rule(&ctx, &bad).is_err());
            let mut bad = ability;
            bad.handlers[0]["modification"]["multiplier"] = json!(3);
            assert!(lower_damage_rule(&ctx, &bad).is_err());
        }
    }

    #[test]
    fn lowers_red_or_artifact_bonus() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        let mechanized_warfare = damage_ability(
            json!({
                "handler_id": HANDLER_RED_OR_ARTIFACT_BONUS_V1,
                "schema_version": 1,
                "event": "damage",
                "condition": {
                    "source_controller_relation": "source_controller",
                    "target_controller_relation": "opponent",
                    "target_kinds": ["player", "permanent"],
                    "source_types_all": [],
                    "target_types_all": [],
                    "combat": null,
                },
                "modification": { "multiplier": 1, "additional": 1 },
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(lower_damage_rule(&ctx_v5, &mechanized_warfare).is_err());
        match lower_damage_rule(&ctx_v6, &mechanized_warfare)
            .unwrap()
            .unwrap()
        {
            AbilityKind::DamageRule {
                rule:
                    DamageRule::AddAmount {
                        source,
                        recipient,
                        combat,
                        amount,
                    },
            } => {
                assert_eq!(source.controller, ControllerRelation::ContextController);
                assert_eq!(source.any_of.len(), 2);
                assert_eq!(source.any_of[0].colors_all, vec![ManaColor::Red]);
                assert_eq!(source.any_of[1].types_all, vec![CardType::Artifact]);
                assert_eq!(
                    recipient,
                    DamageRecipientPredicate::OpponentOrOpponentPermanent
                );
                assert_eq!(combat, None);
                assert_eq!(amount, 1);
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }
    }

    #[test]
    fn keeps_missing_schema_damage_rules_fail_closed() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);

        // Gisela n2 (accept): double damage to opponents / opponent permanents.
        let gisela_double = damage_ability(
            json!({
                "handler_id": HANDLER_QUANTITY_V1,
                "schema_version": 1,
                "event": "damage",
                "condition": {
                    "combat": null,
                    "source_controller_relation": "any",
                    "source_types_all": [],
                    "target_controller_relation": "opponent",
                    "target_kinds": [],
                    "target_types_all": [],
                },
                "modification": { "additional": 0, "multiplier": 2 },
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(matches!(
            lower_damage_rule(&ctx, &gisela_double).unwrap(),
            Some(AbilityKind::DamageRule {
                rule: DamageRule::Multiply {
                    factor: 2,
                    recipient: DamageRecipientPredicate::OpponentOrOpponentPermanent,
                    combat: None,
                    ..
                }
            })
        ));

        // Unhandled handler_ids stay Ok(None) (fail closed at lowering/mod.rs):
        // Temple Altisaur, The Sound of Drums, Inquisitor's Flail.
        let gisela_half = damage_ability(
            json!({
                "handler_id": "prevention.damage.half_rounded_up.v1",
                "schema_version": 1,
                "event": "damage",
                "condition": { "recipient": "controller_or_controlled_permanent" },
                "modification": { "amount": "half", "rounding": "up" },
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(matches!(
            lower_damage_rule(&ctx, &gisela_half).unwrap(),
            Some(AbilityKind::DamageRule {
                rule: DamageRule::PreventHalfRoundedUp {
                    recipient: DamageRecipientPredicate::ControllerOrControllerPermanent,
                    combat: None,
                    ..
                }
            })
        ));
        for handler in [
            json!({
                "handler_id": "replacement.damage.attached_creature_combat_double.v1",
                "schema_version": 1,
                "event": "damage",
                "condition": {
                    "combat": true,
                    "source_controller_relation": "any",
                    "source_types_all": [],
                    "target_controller_relation": "any",
                    "target_kinds": ["player", "permanent"],
                    "target_types_all": [],
                },
                "modification": { "additional": 0, "multiplier": 2 },
            }),
            json!({
                "handler_id": "replacement.damage.equipped_combat_double_dealt.v1",
                "schema_version": 1,
                "event": "damage",
                "condition": {
                    "combat": true,
                    "source_controller_relation": "any",
                    "source_types_all": [],
                    "target_controller_relation": "any",
                    "target_kinds": ["player", "permanent"],
                    "target_types_all": [],
                },
                "modification": { "additional": 0, "multiplier": 2 },
            }),
            json!({
                "handler_id": "replacement.damage.equipped_combat_double_received.v1",
                "schema_version": 1,
                "event": "damage",
                "condition": {
                    "combat": true,
                    "source_controller_relation": "any",
                    "source_types_all": ["creature"],
                    "target_controller_relation": "any",
                    "target_kinds": ["permanent"],
                    "target_types_all": [],
                },
                "modification": { "additional": 0, "multiplier": 2 },
            }),
        ] {
            let ab = damage_ability(handler, EVENT_DAMAGE, &[]);
            let error = lower_damage_rule(&ctx, &ab).unwrap_err();
            assert_eq!(error.message, "unsupported attachment combat damage doubling");
        }

        // A matched pair is one schema-v6 prevention effect, never two independent shields.
        let sandskin = damage_ability(
            json!({
                "handler_id": HANDLER_PREVENT_ALL_V1,
                "schema_version": 1,
                "event": "damage",
                "condition": {
                    "scopes": [
                        {
                            "application_group": "dealt_to_and_by",
                            "damage_kind": "combat",
                            "source_controller_turn_only": false,
                            "scope": {
                                "source_controller_relation": "any",
                                "target_controller_relation": "any",
                                "target_kinds": [],
                                "source_characteristics_all": [],
                                "source_characteristics_any": [],
                                "source_characteristics_none": [],
                                "source_colors_any": [],
                                "source_colors_none": [],
                                "target_characteristics_all": [],
                                "target_characteristics_any": [],
                                "target_characteristics_none": [],
                                "source_ref": null,
                                "target_ref": "$attached",
                                "excluded_source_ref": null,
                                "excluded_target_ref": null,
                            }
                        },
                        {
                            "application_group": "dealt_to_and_by",
                            "damage_kind": "combat",
                            "source_controller_turn_only": false,
                            "scope": {
                                "source_controller_relation": "any",
                                "target_controller_relation": "any",
                                "target_kinds": [],
                                "source_characteristics_all": [],
                                "source_characteristics_any": [],
                                "source_characteristics_none": [],
                                "source_colors_any": [],
                                "source_colors_none": [],
                                "target_characteristics_all": [],
                                "target_characteristics_any": [],
                                "target_characteristics_none": [],
                                "source_ref": "$attached",
                                "target_ref": null,
                                "excluded_source_ref": null,
                                "excluded_target_ref": null,
                            }
                        }
                    ]
                },
                "modification": { "amount": "all" },
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(matches!(
            lower_damage_rule(&ctx, &sandskin).unwrap(),
            Some(AbilityKind::DamageRule {
                rule: DamageRule::PreventLinked {
                    scope: LinkedPrevention::ToOrByAttached { combat_only: true },
                },
            })
        ));
        let legacy = LoweringContext::new(&record, &program, 5);
        assert!(lower_damage_rule(&legacy, &sandskin).is_err());
        let mut mismatched = sandskin.clone();
        mismatched.handlers[0]["condition"]["scopes"][1]["damage_kind"] = json!("noncombat");
        assert!(lower_damage_rule(&ctx, &mismatched).is_err());

        // Fated Firepower: dynamic counter-based bonus -> Err.
        let fated_firepower = damage_ability(
            json!({
                "handler_id": HANDLER_QUANTITY_V2,
                "schema_version": 2,
                "event": "damage",
                "condition": v2_condition(
                    "source_controller", "opponent", json!([]),
                    json!([]), json!([]), json!([]), json!([]), json!(null), false
                ),
                "modification": {
                    "multiplier": 1,
                    "additional": {
                        "kind": "source_named_counter_damage_bonus",
                        "name": "fire",
                        "schema_version": 1,
                    },
                },
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(lower_damage_rule(&ctx, &fated_firepower).is_err());

        // Daunting Defender: subtype recipient ("creature", "cleric") -> Err.
        let daunting_defender = damage_ability(
            json!({
                "handler_id": HANDLER_PREVENT_FIXED_V1,
                "schema_version": 1,
                "event": "damage",
                "condition": {
                    "combat": null,
                    "source_controller_relation": "any",
                    "source_types_all": [],
                    "target_controller_relation": "source_controller",
                    "target_kinds": ["permanent"],
                    "target_types_all": ["creature", "cleric"],
                },
                "modification": { "amount": 1 },
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(lower_damage_rule(&ctx, &daunting_defender).is_err());
    }

    #[test]
    fn validates_prevent_all_target_ref_v6_hook_fail_closed() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        let make = |target_ref: &str| {
            damage_ability(
                json!({
                    "handler_id": HANDLER_PREVENT_ALL_V1,
                    "schema_version": 1,
                    "event": "damage",
                    "condition": {
                        "scopes": [{
                            "damage_kind": "combat",
                            "source_controller_turn_only": false,
                            "scope": {
                                "source_controller_relation": "any",
                                "target_controller_relation": "any",
                                "target_kinds": [],
                                "source_characteristics_all": [],
                                "source_characteristics_any": [],
                                "source_characteristics_none": [],
                                "source_colors_any": [],
                                "source_colors_none": [],
                                "target_characteristics_all": [],
                                "target_characteristics_any": [],
                                "target_characteristics_none": [],
                                "source_ref": null,
                                "target_ref": target_ref,
                                "excluded_source_ref": null,
                                "excluded_target_ref": null,
                            }
                        }]
                    },
                    "modification": { "amount": "all" },
                }),
                EVENT_DAMAGE,
                &[],
            )
        };

        let src_ab = make("$source");
        assert!(
            lower_damage_rule(&ctx_v5, &src_ab)
                .unwrap_err()
                .message
                .contains("must be null")
        );
        assert!(matches!(
            lower_damage_rule(&ctx_v6, &src_ab).unwrap().unwrap(),
            AbilityKind::DamageRule {
                rule: DamageRule::PreventAll {
                    recipient: DamageRecipientPredicate::SelfSource,
                    combat: Some(true),
                    source_controller_turn_only: false,
                    application_group: None,
                    ..
                },
            }
        ));

        let att_ab = make("$attached");
        assert!(matches!(
            lower_damage_rule(&ctx_v6, &att_ab).unwrap().unwrap(),
            AbilityKind::DamageRule {
                rule: DamageRule::PreventAll {
                    recipient: DamageRecipientPredicate::SourceAttachedObject,
                    combat: Some(true),
                    source_controller_turn_only: false,
                    application_group: None,
                    ..
                },
            }
        ));

        let bad_ab = make("$opponent");
        assert!(
            lower_damage_rule(&ctx_v6, &bad_ab)
                .unwrap_err()
                .message
                .contains("must be null")
        );
    }

    #[test]
    fn lowers_equipped_v4_self_counter_and_redirect_to_source() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        // 1. Shield of the Realm: prevention.damage.fixed.equipped.v4
        let make_equipped = |target_types: Value| {
            damage_ability(
                json!({
                    "handler_id": HANDLER_PREVENT_EQUIPPED_V4,
                    "schema_version": 4,
                    "event": "damage",
                    "condition": {
                        "source_controller_relation": "any",
                        "target_controller_relation": "any",
                        "target_kinds": ["permanent"],
                        "source_types_all": [],
                        "target_types_all": target_types,
                        "combat": null,
                    },
                    "modification": { "amount": 2 },
                }),
                EVENT_DAMAGE,
                &[],
            )
        };
        let shield_of_the_realm = make_equipped(json!(["creature"]));
        assert!(lower_damage_rule(&ctx_v5, &shield_of_the_realm).is_err());
        assert!(matches!(
            lower_damage_rule(&ctx_v6, &shield_of_the_realm)
                .unwrap()
                .unwrap(),
            AbilityKind::DamageRule {
                rule: DamageRule::PreventAmount {
                    amount: 2,
                    recipient: DamageRecipientPredicate::SourceAttachedObjectOfType {
                        card_type: CardType::Creature
                    },
                    combat: None,
                    source_untapped: false,
                    ..
                },
            }
        ));
        assert!(lower_damage_rule(&ctx_v6, &make_equipped(json!([]))).is_err());
        assert!(lower_damage_rule(&ctx_v6, &make_equipped(json!(["artifact", "creature"]))).is_err());

        // 2. Phantom cycle: prevention.damage.fixed-self-counter.v1
        let phantom = damage_ability(
            json!({
                "handler_id": HANDLER_PREVENT_SELF_COUNTER_V1,
                "schema_version": 1,
                "event": "damage",
                "condition": { "combat": null },
                "modification": {
                    "counter_name": "+1/+1",
                    "amount": "all",
                    "require_counter": true,
                },
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(lower_damage_rule(&ctx_v5, &phantom).is_err());
        match lower_damage_rule(&ctx_v6, &phantom).unwrap().unwrap() {
            AbilityKind::DamageRule {
                rule:
                    DamageRule::PreventAndRemoveCounter {
                        recipient,
                        combat,
                        counter_name,
                        amount,
                        require_counter,
                        ..
                    },
            } => {
                assert_eq!(recipient, DamageRecipientPredicate::SelfSource);
                assert_eq!(combat, None);
                assert_eq!(counter_name, "+1/+1");
                assert_eq!(amount, None);
                assert!(require_counter);
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let bad_phantom = damage_ability(
            json!({
                "handler_id": HANDLER_PREVENT_SELF_COUNTER_V1,
                "schema_version": 1,
                "event": "damage",
                "condition": { "combat": true },
                "modification": {
                    "counter_name": "+1/+1",
                    "amount": 0,
                    "require_counter": false,
                },
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(lower_damage_rule(&ctx_v6, &bad_phantom).is_err());

        // 2b. Compact 4-key corpus descriptor: Phantom Nantuko / Oathsworn Knight
        for require_counter in [false, true] {
            let compact_phantom = damage_ability(
                json!({
                    "handler_id": HANDLER_PREVENT_SELF_COUNTER_V1,
                    "schema_version": 1,
                    "event": "damage",
                    "require_counter": require_counter,
                }),
                EVENT_DAMAGE,
                &[],
            );
            assert!(lower_damage_rule(&ctx_v5, &compact_phantom).is_err());
            match lower_damage_rule(&ctx_v6, &compact_phantom).unwrap().unwrap() {
                AbilityKind::DamageRule {
                    rule:
                        DamageRule::PreventAndRemoveCounter {
                            source,
                            recipient,
                            combat,
                            counter_name,
                            amount,
                            require_counter: got_require,
                        },
                } => {
                    assert_eq!(source, ObjectPredicate::default());
                    assert_eq!(recipient, DamageRecipientPredicate::SelfSource);
                    assert_eq!(combat, None);
                    assert_eq!(counter_name, "+1/+1");
                    assert_eq!(amount, None);
                    assert_eq!(got_require, require_counter);
                }
                other => panic!("unexpected ability kind: {other:?}"),
            }
        }
        let bad_compact_phantom = damage_ability(
            json!({
                "handler_id": HANDLER_PREVENT_SELF_COUNTER_V1,
                "schema_version": 1,
                "event": "damage",
                "extra": true,
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(lower_damage_rule(&ctx_v6, &bad_compact_phantom).is_err());

        // 3. RedirectToSource: replacement.damage.redirect_to_source.v1
        let redirect = damage_ability(
            json!({
                "handler_id": HANDLER_REDIRECT_TO_SOURCE_V1,
                "schema_version": 1,
                "event": "damage",
                "condition": {
                    "source_controller_relation": "opponent",
                    "target_controller_relation": "source_controller",
                    "target_kinds": ["player"],
                    "source_types_all": ["creature"],
                    "target_types_all": [],
                    "combat": true,
                },
                "modification": {
                    "redirector_untapped": true,
                    "source_unblocked": true,
                },
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(lower_damage_rule(&ctx_v5, &redirect).is_err());
        match lower_damage_rule(&ctx_v6, &redirect).unwrap().unwrap() {
            AbilityKind::DamageRule {
                rule:
                    DamageRule::RedirectToSource {
                        source,
                        recipient,
                        combat,
                        redirector_untapped,
                        source_unblocked,
                    },
            } => {
                assert_eq!(source.controller, ControllerRelation::Opponent);
                assert_eq!(source.types_all, vec![CardType::Creature]);
                assert_eq!(recipient, DamageRecipientPredicate::Controller);
                assert_eq!(combat, Some(true));
                assert!(redirector_untapped);
                assert!(source_unblocked);
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }
    }

    #[test]
    fn lowers_wave6_damage_rule_envelopes_and_rejects_malformed() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        // Empyrial Archangel / Protector of the Crown / Palisade Giant
        let palisade = damage_ability(
            json!({
                "handler_id": HANDLER_REDIRECT_TO_SOURCE_HYPHEN_V1,
                "schema_version": 1,
                "event": "damage",
                "condition": {
                    "combat": null,
                    "source_controller_relation": "any",
                    "source_types_all": [],
                    "target_controller_relation": "source_controller",
                    "target_kinds": ["player", "permanent"],
                    "target_types_all": [],
                },
                "modification": { "destination": "source" },
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(lower_damage_rule(&ctx_v5, &palisade).is_err());
        assert!(matches!(
            lower_damage_rule(&ctx_v6, &palisade).unwrap().unwrap(),
            AbilityKind::DamageRule {
                rule: DamageRule::RedirectToSource {
                    recipient: DamageRecipientPredicate::ControllerOrControllerPermanent,
                    redirector_untapped: false,
                    source_unblocked: false,
                    ..
                }
            }
        ));

        // Martyrs of Korlis / Veteran Bodyguard
        let veteran = damage_ability(
            json!({
                "handler_id": HANDLER_REDIRECT_TO_SOURCE_HYPHEN_V1,
                "schema_version": 1,
                "event": "damage",
                "condition": {
                    "combat": null,
                    "redirector_untapped": true,
                    "source_controller_relation": "any",
                    "source_types_all": ["creature", "unblocked"],
                    "target_controller_relation": "source_controller",
                    "target_kinds": ["player"],
                    "target_types_all": [],
                },
                "modification": { "destination": "source" },
            }),
            EVENT_DAMAGE,
            &[],
        );
        match lower_damage_rule(&ctx_v6, &veteran).unwrap().unwrap() {
            AbilityKind::DamageRule {
                rule:
                    DamageRule::RedirectToSource {
                        source,
                        recipient,
                        redirector_untapped,
                        source_unblocked,
                        ..
                    },
            } => {
                assert_eq!(source.types_all, vec![CardType::Creature]);
                assert!(source.subtypes_any.is_empty());
                assert_eq!(recipient, DamageRecipientPredicate::Controller);
                assert!(redirector_untapped);
                assert!(source_unblocked);
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        // Pariah / Pariah's Shield
        for (handler_id, dest) in [
            (HANDLER_REDIRECT_TO_ENCHANTED_V1, "enchanted_creature"),
            (HANDLER_REDIRECT_TO_EQUIPPED_V1, "equipped_creature"),
        ] {
            let ab = damage_ability(
                json!({
                    "handler_id": handler_id,
                    "schema_version": 1,
                    "event": "damage",
                    "condition": {
                        "combat": null,
                        "source_controller_relation": "any",
                        "source_types_all": [],
                        "target_controller_relation": "source_controller",
                        "target_kinds": ["player"],
                        "target_types_all": [],
                    },
                    "modification": { "destination": dest },
                }),
                EVENT_DAMAGE,
                &[],
            );
            assert!(matches!(
                lower_damage_rule(&ctx_v6, &ab).unwrap().unwrap(),
                AbilityKind::DamageRule {
                    rule: DamageRule::RedirectToAttached {
                        recipient: DamageRecipientPredicate::Controller,
                        required_type: CardType::Creature,
                        ..
                    }
                }
            ));
        }

        // Temple Altisaur / Hyperion
        let altisaur = damage_ability(
            json!({
                "handler_id": HANDLER_PREVENT_FIXED_REMAINDER_V1,
                "schema_version": 1,
                "event": "damage",
                "condition": { "kind": "other_controlled_subtype", "subtype": "dinosaur" },
                "modification": { "damage_remaining": 1 },
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(matches!(
            lower_damage_rule(&ctx_v6, &altisaur).unwrap().unwrap(),
            AbilityKind::DamageRule {
                rule: DamageRule::PreventAllBut {
                    remaining: 1,
                    recipient_subtype: Some(ref st),
                    recipient_exclude_self: true,
                    include_controller: false,
                    ..
                }
            } if st == "dinosaur"
        ));
        let hyperion = damage_ability(
            json!({
                "handler_id": HANDLER_PREVENT_FIXED_REMAINDER_V1,
                "schema_version": 1,
                "event": "damage",
                "condition": { "kind": "controller_or_controlled_subtype", "subtype": "hero" },
                "modification": { "damage_remaining": 1 },
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(matches!(
            lower_damage_rule(&ctx_v6, &hyperion).unwrap().unwrap(),
            AbilityKind::DamageRule {
                rule: DamageRule::PreventAllBut {
                    remaining: 1,
                    recipient_subtype: Some(ref st),
                    recipient_exclude_self: false,
                    include_controller: true,
                    ..
                }
            } if st == "hero"
        ));

        // Callous Giant
        let callous = damage_ability(
            json!({
                "handler_id": HANDLER_PREVENT_SELF_THRESHOLD_V4,
                "schema_version": 4,
                "event": "damage",
                "condition": {
                    "combat": null,
                    "source_controller_relation": "any",
                    "source_types_all": [],
                    "target_controller_relation": "any",
                    "target_kinds": ["permanent"],
                    "target_types_all": [],
                },
                "modification": { "amount": 3 },
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(matches!(
            lower_damage_rule(&ctx_v6, &callous).unwrap().unwrap(),
            AbilityKind::DamageRule {
                rule: DamageRule::PreventIfAtMost {
                    max_amount: 3,
                    recipient: DamageRecipientPredicate::SelfSource,
                    ..
                }
            }
        ));

        // Sawhorn Nemesis
        let sawhorn = damage_ability(
            json!({
                "handler_id": HANDLER_QUANTITY_CHOSEN_PLAYER_V3,
                "schema_version": 3,
                "event": "damage",
                "condition": { "recipient_scope": "chosen_player_or_controlled_permanent" },
                "modification": { "additional": 0, "multiplier": 2 },
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(matches!(
            lower_damage_rule(&ctx_v6, &sawhorn).unwrap().unwrap(),
            AbilityKind::DamageRule {
                rule: DamageRule::Multiply {
                    factor: 2,
                    recipient: DamageRecipientPredicate::ChosenPlayerOrControlledPermanent,
                    combat: None,
                    ..
                }
            }
        ));

        // Purity
        let purity = damage_ability(
            json!({
                "handler_id": HANDLER_PREVENT_NONCOMBAT_LIFE_GAIN_V1,
                "schema_version": 1,
                "event": "damage",
                "condition": { "damage_kind": "noncombat", "recipient": "controller" },
                "modification": { "amount": "all", "life_gain": "prevented_amount" },
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(matches!(
            lower_damage_rule(&ctx_v6, &purity).unwrap().unwrap(),
            AbilityKind::DamageRule {
                rule: DamageRule::PreventAllWithAftermath {
                    recipient: DamageRecipientPredicate::Controller,
                    combat: Some(false),
                    aftermath: DamagePreventionAftermath::GainLifeToController,
                    ..
                }
            }
        ));

        // Angel of Suffering & The Mindskinner
        let angel = damage_ability(
            json!({
                "handler_id": HANDLER_PREVENT_CONTROLLER_TWICE_MILL_V1,
                "schema_version": 1,
                "event": "damage",
                "condition": {
                    "scopes": [{
                        "damage_kind": "any",
                        "source_controller_turn_only": false,
                        "scope": {
                            "excluded_source_ref": null,
                            "excluded_target_ref": null,
                            "source_characteristics_all": [],
                            "source_characteristics_any": [],
                            "source_characteristics_none": [],
                            "source_colors_any": [],
                            "source_colors_none": [],
                            "source_controller_relation": "any",
                            "source_ref": null,
                            "target_characteristics_all": [],
                            "target_characteristics_any": [],
                            "target_characteristics_none": [],
                            "target_controller_relation": "source_controller",
                            "target_kinds": ["player"],
                            "target_ref": null,
                        }
                    }]
                },
                "modification": { "amount": "all" },
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(matches!(
            lower_damage_rule(&ctx_v6, &angel).unwrap().unwrap(),
            AbilityKind::DamageRule {
                rule: DamageRule::PreventAllWithAftermath {
                    recipient: DamageRecipientPredicate::Controller,
                    aftermath: DamagePreventionAftermath::MillRecipient { factor: 2 },
                    ..
                }
            }
        ));

        let mindskinner = damage_ability(
            json!({
                "handler_id": HANDLER_PREVENT_OPPONENTS_MILL_V1,
                "schema_version": 1,
                "event": "damage",
                "condition": {
                    "scopes": [{
                        "damage_kind": "any",
                        "source_controller_turn_only": false,
                        "scope": {
                            "excluded_source_ref": null,
                            "excluded_target_ref": null,
                            "source_characteristics_all": [],
                            "source_characteristics_any": [],
                            "source_characteristics_none": [],
                            "source_colors_any": [],
                            "source_colors_none": [],
                            "source_controller_relation": "source_controller",
                            "source_ref": null,
                            "target_characteristics_all": [],
                            "target_characteristics_any": [],
                            "target_characteristics_none": [],
                            "target_controller_relation": "opponent",
                            "target_kinds": ["player"],
                            "target_ref": null,
                        }
                    }]
                },
                "modification": { "amount": "all" },
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(matches!(
            lower_damage_rule(&ctx_v6, &mindskinner).unwrap().unwrap(),
            AbilityKind::DamageRule {
                rule: DamageRule::PreventAllWithAftermath {
                    source,
                    recipient: DamageRecipientPredicate::Opponent,
                    aftermath: DamagePreventionAftermath::MillOpponents { factor: 1 },
                    ..
                }
            } if source.controller == ControllerRelation::ContextController
        ));

        // Vigor & Szadek
        let vigor = damage_ability(
            json!({
                "handler_id": HANDLER_PREVENT_OTHER_CREATURE_COUNTERS_V1,
                "schema_version": 1,
                "event": "damage",
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(matches!(
            lower_damage_rule(&ctx_v6, &vigor).unwrap().unwrap(),
            AbilityKind::DamageRule {
                rule: DamageRule::PreventAllWithAftermath {
                    recipient: DamageRecipientPredicate::ControllerPermanentOfType {
                        card_type: CardType::Creature
                    },
                    recipient_exclude_self: true,
                    aftermath: DamagePreventionAftermath::PutCountersOnRecipient {
                        ref counter_name,
                        per_damage: 1,
                    },
                    ..
                }
            } if counter_name == "+1/+1"
        ));

        let szadek = damage_ability(
            json!({
                "handler_id": HANDLER_REPLACE_SELF_COMBAT_COUNTERS_MILL_V1,
                "schema_version": 1,
                "event": "damage",
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(matches!(
            lower_damage_rule(&ctx_v6, &szadek).unwrap().unwrap(),
            AbilityKind::DamageRule {
                rule: DamageRule::ReplaceWithCountersAndMill {
                    source_is_self: true,
                    recipient: DamageRecipientPredicate::AnyPlayer,
                    combat: Some(true),
                    ref counter_name,
                    counter_per_damage: 1,
                    mill_factor: 1,
                }
            } if counter_name == "+1/+1"
        ));

        // Negative: held-out Phyrexian Vindicator stays Ok(None) (fail-closed)
        let vindicator = damage_ability(
            json!({
                "handler_id": "prevention.damage.static-self-triggered-reflection.v1",
                "schema_version": 1,
                "event": "damage",
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(lower_damage_rule(&ctx_v6, &vindicator).unwrap().is_none());

        // Negative: malformed / bad descriptors fail with Err
        let bad_remainder = damage_ability(
            json!({
                "handler_id": HANDLER_PREVENT_FIXED_REMAINDER_V1,
                "schema_version": 1,
                "event": "damage",
                "condition": { "kind": "unknown", "subtype": "dinosaur" },
                "modification": { "damage_remaining": 1 },
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(lower_damage_rule(&ctx_v6, &bad_remainder).is_err());
        let bad_redirect_dest = damage_ability(
            json!({
                "handler_id": HANDLER_REDIRECT_TO_ENCHANTED_V1,
                "schema_version": 1,
                "event": "damage",
                "condition": {
                    "combat": null,
                    "source_controller_relation": "any",
                    "source_types_all": [],
                    "target_controller_relation": "source_controller",
                    "target_kinds": ["player"],
                    "target_types_all": [],
                },
                "modification": { "destination": "source" },
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(lower_damage_rule(&ctx_v6, &bad_redirect_dest).is_err());
        let bad_threshold = damage_ability(
            json!({
                "handler_id": HANDLER_PREVENT_SELF_THRESHOLD_V4,
                "schema_version": 4,
                "event": "damage",
                "condition": {
                    "combat": null,
                    "source_controller_relation": "any",
                    "source_types_all": [],
                    "target_controller_relation": "any",
                    "target_kinds": ["player"],
                    "target_types_all": [],
                },
                "modification": { "amount": 3 },
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(lower_damage_rule(&ctx_v6, &bad_threshold).is_err());
        let bad_szadek = damage_ability(
            json!({
                "handler_id": HANDLER_REPLACE_SELF_COMBAT_COUNTERS_MILL_V1,
                "schema_version": 1,
                "event": "damage",
                "extra": true,
            }),
            EVENT_DAMAGE,
            &[],
        );
        assert!(lower_damage_rule(&ctx_v6, &bad_szadek).is_err());
    }
}
