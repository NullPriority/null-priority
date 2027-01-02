//! Intrinsic counter prohibition, Flash, Flashback, and nonmana Morph lowering.

use super::*;

// ---------------------------------------------------------------------------
// Intrinsic counter prohibition & Flash
// ---------------------------------------------------------------------------

pub(super) fn lower_intrinsic_counter_prohibition(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let face = ctx.face.ok_or_else(|| {
        LoweringError::native(
            "Intrinsic counter prohibition requires its exact face-local stack declaration",
        )
    })?;
    let (start, end, line) = source_span(ability).ok_or_else(|| {
        LoweringError::native(
            "Intrinsic counter prohibition requires its exact face-local stack declaration",
        )
    })?;
    let text = &face.oracle_text;
    let slice = char_slice(text, start, end).ok_or_else(|| {
        LoweringError::native(
            "Intrinsic counter prohibition requires its exact face-local stack declaration",
        )
    })?;
    let prefix_lines = text.chars().take(start).filter(|&c| c == '\n').count() as u64 + 1;
    let expected_ability_id = format!("static:front:n{line}");
    let expected_key = format!("{}:{expected_ability_id}", ctx.record.oracle_id);
    if face.face_id != "front"
        || ctx.record.layout != "normal"
        || !ctx.record.faces.is_empty()
        || !ctx.is_current_face(ability)
        || line != prefix_lines
        || ability.ability_id != expected_ability_id
        || ability.key != expected_key
        || ability.event != "continuous"
        || ability.active_zone != "stack"
        || ability.trust_level != "trusted"
        || ability.requires_arbiter
        || !ability.effects.is_empty()
        || !ability.handlers.is_empty()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.event_condition.is_some()
        || ability.destination.is_some()
        || ability.trigger_limit.is_some()
        || !require_exact_capability_set(ability, &[INTRINSIC_COUNTER_PROHIBITION_CAPABILITY])
        || !require_exact_coverage_set(
            ability,
            &["generated_oracle_ir", "activated_ability", "counter"],
        )
    {
        return Err(LoweringError::native(
            "Intrinsic counter prohibition requires its exact face-local stack declaration",
        ));
    }

    let prev_is_boundary = start == 0 || text.chars().nth(start - 1) == Some('\n');
    let next_is_boundary = matches!(text.chars().nth(end), None | Some('\n'));
    if !prev_is_boundary
        || !next_is_boundary
        || !is_intrinsically_uncounterable_spell(&without_parenthetical_reminder(slice))
    {
        return Err(LoweringError::native(
            "Intrinsic counter prohibition does not match the complete printed line",
        ));
    }
    wrap_permission(CastPermission::CannotBeCountered)
}

pub(super) fn parse_flash_condition(raw: &str) -> Option<FlashCondition> {
    match raw {
        "your_turn" => Some(FlashCondition::YourTurn),
        "not_your_turn" => Some(FlashCondition::NotYourTurn),
        "opponent_turn" => Some(FlashCondition::OpponentTurn),
        "cast_another_spell_this_turn" => Some(FlashCondition::CastAnotherSpellThisTurn),
        "life_lost_this_turn" => Some(FlashCondition::LifeLostThisTurn),
        "opponent_controls_creature" => Some(FlashCondition::OpponentControlsCreature),
        _ => None,
    }
}

pub(super) fn is_printed_flash_source_slice(slice: &str) -> bool {
    let cleaned = without_parenthetical_reminder(slice);
    if cleaned.eq_ignore_ascii_case("flash") {
        return true;
    }
    // Accept CR 702.8 multi-keyword lines where source_span covers the whole line,
    // e.g. "Flash; convoke (...)" or "Flash, haste", while rejecting conditional or prose lines.
    let mut parts = cleaned.split([';', ',']).map(str::trim);
    let Some(first) = parts.next() else {
        return false;
    };
    if !first.eq_ignore_ascii_case("flash") {
        return false;
    }
    let rest: Vec<&str> = parts.collect();
    !rest.is_empty()
        && rest.iter().all(|part| {
            !part.is_empty()
                && part.split_whitespace().count() <= 3
                && part
                    .chars()
                    .all(|ch| ch.is_ascii_alphabetic() || ch == ' ' || ch == '-')
        })
}

pub(super) fn lower_printed_flash(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    let face = ctx.face.ok_or_else(|| {
        LoweringError::native("Printed Flash timing requires a verified front face")
    })?;
    if !ctx.is_current_face(ability) {
        return Err(LoweringError::native(
            "Native cast permission requires a single closed face-local authority",
        ));
    }
    let (start, end, line) = source_span(ability).ok_or_else(|| {
        LoweringError::native(
            "Printed Flash timing does not match the stock single-face source row",
        )
    })?;
    let slice = char_slice(&face.oracle_text, start, end).ok_or_else(|| {
        LoweringError::native(
            "Printed Flash timing does not match the stock single-face source row",
        )
    })?;
    let perm = descriptor
        .get("permission")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native(
                "Printed Flash timing does not match the stock single-face source row",
            )
        })?;
    if line == 0
        || ability.event != "cast.permission"
        || ability.active_zone != "playable"
        || !require_exact_capability_set(ability, &[FLASH_CAPABILITY])
        || !has_exact_keys(
            descriptor,
            &["event", "handler_id", "permission", "schema_version"],
        )
        || descriptor["event"].as_str() != Some("cast.permission")
        || descriptor["handler_id"].as_str() != Some(FLASH_CAST_PERMISSION_HANDLER_ID)
        || !is_version_one(&descriptor["schema_version"])
        || !is_version_one(&perm["schema_version"])
        || perm.get("scope").and_then(Value::as_str) != Some("this_face")
        || perm.get("timing").and_then(Value::as_str) != Some("instant")
    {
        return Err(LoweringError::native(
            "Printed Flash timing does not match the stock single-face source row",
        ));
    }

    if perm.contains_key("condition") {
        if ctx.schema_version < 6
            || !has_exact_keys(perm, &["schema_version", "scope", "timing", "condition"])
            || ability.ability_id != format!("static:front:n{line}:flash")
        {
            return Err(LoweringError::native(
                "Conditional Flash requires schema-v6 and a closed condition",
            ));
        }
        let cond_str = exact_str(&perm["condition"], "Conditional Flash condition")?;
        let condition = parse_flash_condition(cond_str).ok_or_else(|| {
            LoweringError::native(format!(
                "Conditional Flash condition {cond_str:?} is outside the closed family"
            ))
        })?;
        return wrap_permission(CastPermission::FlashWithCondition { condition });
    }

    if !is_printed_flash_source_slice(slice)
        || ability.ability_id != format!("static:{}:n{line}:flash", face.face_id)
        || ability.template_id() != Some(FLASH_TEMPLATE_ID)
        || !has_exact_keys(perm, &["schema_version", "scope", "timing"])
    {
        return Err(LoweringError::native(
            "Printed Flash timing does not match the stock single-face source row",
        ));
    }
    wrap_permission(CastPermission::PrintedFlash)
}

pub(super) fn lower_classic_flash_cleanup(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[CLASSIC_FLASH_CLEANUP_HANDLER_ID],
        Some("cast.permission"),
        Some("playable"),
        &[CLASSIC_FLASH_CLEANUP_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    if !require_exact_capability_set(ability, &[CLASSIC_FLASH_CLEANUP_CAPABILITY])
        || !has_exact_keys(
            checked,
            &["event", "handler_id", "permission", "schema_version"],
        )
        || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("cast.permission")
    {
        return Err(LoweringError::native(
            "Classic flash cleanup permission requires a closed v1 carrier",
        ));
    }
    let perm = checked["permission"].as_object().ok_or_else(|| {
        LoweringError::native("Classic flash cleanup permission payload must be an object")
    })?;
    if !has_exact_keys(perm, &["schema_version", "scope", "timing"])
        || !is_version_one(&perm["schema_version"])
        || perm.get("scope").and_then(Value::as_str) != Some("this_face")
        || perm.get("timing").and_then(Value::as_str) != Some("instant")
    {
        return Err(LoweringError::native(
            "Classic flash cleanup permission payload is outside the closed envelope",
        ));
    }
    wrap_permission(CastPermission::ClassicFlashCleanup)
}

pub(super) fn lower_mana_surcharge_flash(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[MANA_SURCHARGE_FLASH_HANDLER_ID],
        Some("cast.permission"),
        Some("playable"),
        &[MANA_SURCHARGE_FLASH_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    if !require_exact_capability_set(ability, &[MANA_SURCHARGE_FLASH_CAPABILITY])
        || !has_exact_keys(
            checked,
            &["event", "handler_id", "schema_version", "surcharge"],
        )
        || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("cast.permission")
    {
        return Err(LoweringError::native(
            "Mana surcharge flash permission requires a closed v1 carrier",
        ));
    }
    let surcharge = checked["surcharge"].as_object().ok_or_else(|| {
        LoweringError::native("Mana surcharge flash payload must be an object")
    })?;
    if !has_exact_keys(surcharge, &["generic", "schema_version"])
        || !is_version_one(&surcharge["schema_version"])
    {
        return Err(LoweringError::native(
            "Mana surcharge flash surcharge must specify only schema_version=1 and generic",
        ));
    }
    let generic = exact_u16(&surcharge["generic"], "mana surcharge flash generic")?;
    if generic == 0 {
        return Err(LoweringError::native(
            "Mana surcharge flash generic cost must be at least 1",
        ));
    }
    wrap_permission(CastPermission::ManaSurchargeFlash {
        mana: ManaCost {
            generic,
            colored: [0; 6],
        },
    })
}

pub(super) fn lower_tap_permanents_flash(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let expected_caps = [
        FIXED_TAP_ADDITIONAL_COST_CAPABILITY,
        FLASH_CAPABILITY,
        TAP_PERMANENTS_FLASH_CAPABILITY,
    ];
    let Some(checked) = closed_carrier(
        ability,
        &[TAP_PERMANENTS_FLASH_HANDLER_ID],
        Some("cast.permission"),
        Some("playable"),
        &expected_caps,
    )?
    else {
        return Ok(None);
    };
    if !require_exact_capability_set(ability, &expected_caps)
        || !has_exact_keys(
            checked,
            &["event", "handler_id", "schema_version", "tap_cost"],
        )
        || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("cast.permission")
    {
        return Err(LoweringError::native(
            "Tap permanents flash permission requires a closed v1 carrier",
        ));
    }
    let tap_cost = checked["tap_cost"].as_object().ok_or_else(|| {
        LoweringError::native("Tap permanents flash tap_cost must be an object")
    })?;
    if !has_exact_keys(
        tap_cost,
        &["count", "keywords_all", "permanent_types", "schema_version"],
    ) || !is_version_one(&tap_cost["schema_version"])
    {
        return Err(LoweringError::native(
            "Tap permanents flash tap_cost is outside the closed v1 envelope",
        ));
    }
    let count = exact_u16(&tap_cost["count"], "tap permanents flash count")?;
    let raw_types = tap_cost["permanent_types"].as_array().ok_or_else(|| {
        LoweringError::native("Tap permanents flash permanent_types must be an array")
    })?;
    let mut permanent_types = Vec::with_capacity(raw_types.len());
    for item in raw_types {
        let name = exact_str(item, "tap permanents flash permanent_type")?;
        let card_type = card_type_from_name(name).ok_or_else(|| {
            LoweringError::native(format!(
                "Tap permanents flash unsupported card type {name:?}"
            ))
        })?;
        if !permanent_types.contains(&card_type) {
            permanent_types.push(card_type);
        }
    }
    permanent_types.sort();
    let raw_keywords = tap_cost["keywords_all"].as_array().ok_or_else(|| {
        LoweringError::native("Tap permanents flash keywords_all must be an array")
    })?;
    let mut keywords_all = Vec::with_capacity(raw_keywords.len());
    for item in raw_keywords {
        let name = exact_str(item, "tap permanents flash keyword")?;
        let keyword = keyword_from_name(name).ok_or_else(|| {
            LoweringError::native(format!(
                "Tap permanents flash unsupported keyword {name:?}"
            ))
        })?;
        if !keywords_all.contains(&keyword) {
            keywords_all.push(keyword);
        }
    }
    keywords_all.sort();
    wrap_permission(CastPermission::TapPermanentsFlash {
        count,
        permanent_types,
        keywords_all,
    })
}

pub(super) fn lower_commander_target_flash(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[COMMANDER_TARGET_FLASH_HANDLER_ID],
        Some("cast.permission"),
        Some("playable"),
        &[COMMANDER_TARGET_FLASH_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    if !require_exact_capability_set(ability, &[COMMANDER_TARGET_FLASH_CAPABILITY])
        || !has_exact_keys(
            checked,
            &["event", "handler_id", "permission", "schema_version"],
        )
        || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("cast.permission")
    {
        return Err(LoweringError::native(
            "Commander target flash permission requires a closed v1 carrier",
        ));
    }
    let perm = checked["permission"].as_object().ok_or_else(|| {
        LoweringError::native("Commander target flash permission payload must be an object")
    })?;
    if !has_exact_keys(perm, &["schema_version", "scope", "timing"])
        || perm.get("schema_version").and_then(Value::as_u64) != Some(2)
        || perm.get("scope").and_then(Value::as_str) != Some("commander_target_this_face")
        || perm.get("timing").and_then(Value::as_str) != Some("instant")
    {
        return Err(LoweringError::native(
            "Commander target flash permission payload is outside the closed v2 envelope",
        ));
    }
    wrap_permission(CastPermission::CommanderTargetFlash)
}

pub(super) fn verified_cast_condition_line<'a>(
    ctx: &'a LoweringContext<'_>, ability: &AbilityIR, template: &str,
) -> LoweringResult<&'a str> {
    let invalid = || LoweringError::native("conditional casting needs the verified printed source");
    if ctx.schema_version < 6 || ability.template_id() != Some(template) {
        return Err(invalid());
    }
    let (start, end, line) = source_span(ability).ok_or_else(invalid)?;
    let text = char_slice(&ctx.face.ok_or_else(invalid)?.oracle_text, start, end).ok_or_else(invalid)?;
    verify_front_source_line(ctx, ability, line, text, "conditional casting")?;
    Ok(text)
}

/// Bind the public predicate to the complete supported clause. This avoids
/// accepting a dropped rider just because its remaining query still parses.
pub(super) fn verify_public_cast_threshold(
    text: &str,
    condition: &np_card_program::artifacts::quantity::PublicCondition,
    flash: bool,
) -> LoweringResult<()> {
    use np_card_program::artifacts::quantity::{PublicCondition, QueryDomain, TurnMetric};
    let invalid = || LoweringError::native("public cast predicate differs from its printed clause");
    let PublicCondition::QuantityAtLeast { quantity, minimum, .. } = condition else {
        return Err(invalid());
    };
    let line = without_parenthetical_reminder(text);
    let line = line.trim().to_lowercase();
    let line = line.strip_prefix("spell mastery \u{2014} ").unwrap_or(&line);
    let pred = &quantity.predicate;
    let color = |c: &ManaColor| match c {
        ManaColor::White => "white", ManaColor::Blue => "blue", ManaColor::Black => "black",
        ManaColor::Red => "red", ManaColor::Green => "green", ManaColor::Colorless => "colorless",
    };
    let agrees = match (&quantity.domain, flash, *minimum) {
        (QueryDomain::Battlefield, _, 1) if pred.colors_any.len() == 2 => {
            let left = color(&pred.colors_any[0]);
            let right = color(&pred.colors_any[1]);
            [(left, right), (right, left)].iter().any(|(a, b)| {
                let clause = format!("as long as you control a {a} or {b} permanent");
                if flash {
                    line == format!("{clause}, you may cast this spell as though it had flash.")
                } else {
                    line == format!("you may cast this card from your graveyard {clause}.")
                }
            })
        }
        (QueryDomain::Battlefield, true, 1) if pred.subtypes_all.len() == 1 =>
            line == format!("you may cast this spell as though it had flash if you control a {}.", pred.subtypes_all[0]),
        (QueryDomain::Battlefield, false, 3) if pred.subtypes_any.len() == 2 => {
            let left = &pred.subtypes_any[0];
            let right = &pred.subtypes_any[1];
            [(left, right), (right, left)].iter().any(|(a, b)| {
                line == format!("you may cast this card from your graveyard as long as you control three or more tapped {a}s and/or {b}s.")
            })
        }
        (QueryDomain::TurnHistory(TurnMetric::LifeGained { .. }), false, 1) =>
            line == "you may cast this card from your graveyard if you gained life this turn.",
        (QueryDomain::Graveyard { .. }, true, 2) =>
            line == "if there are two or more instant and/or sorcery cards in your graveyard, you may cast this spell as though it had flash.",
        (QueryDomain::Graveyard { .. }, true, 3) if pred.subtypes_all.len() == 1 =>
            line == format!("if there are three or more {} cards in your graveyard, you may cast this spell as though it had flash.", pred.subtypes_all[0]),
        _ => false,
    };
    agrees.then_some(()).ok_or_else(invalid)
}

pub(super) fn lower_controlled_subtype_graveyard_cast(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    use np_card_program::artifacts::{ControllerRelation, ObjectPredicate};
    use np_card_program::artifacts::quantity::{
        ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction,
    };
    let invalid = || LoweringError::native("graveyard cast subtype differs from its source clause");
    let Some(raw) = closed_carrier(
        ability,
        &[SELF_ZONE_CONTROLLED_SUBTYPE_HANDLER_ID],
        Some(SELF_PUBLIC_ZONE_CAST_EVENT),
        Some("graveyard"),
        &["casting.zone.self_graveyard.controlled_subtype"],
    )? else { return Ok(None); };
    if !has_exact_keys(raw, &["handler_id", "schema_version", "event", "source_zone", "controlled_subtypes_any"])
        || raw["source_zone"].as_str() != Some("graveyard")
        || raw["event"].as_str() != Some(SELF_PUBLIC_ZONE_CAST_EVENT)
        || !is_version_one(&raw["schema_version"])
    {
        return Err(invalid());
    }
    let raw_types = raw["controlled_subtypes_any"].as_array().ok_or_else(invalid)?;
    let [subtype] = raw_types.as_slice() else { return Err(invalid()); };
    let subtype = subtype.as_str().ok_or_else(invalid)?;
    if subtype.is_empty() || !subtype.bytes().all(|c| c.is_ascii_lowercase()) {
        return Err(invalid());
    }
    let printed = verified_cast_condition_line(ctx, ability, "self-graveyard-cast-controlled-subtype-v1")?;
    let article = if subtype.starts_with(['a', 'e', 'i', 'o', 'u']) { "an" } else { "a" };
    if !printed.eq_ignore_ascii_case(&format!("You may cast this card from your graveyard as long as you control {article} {subtype}.")) {
        return Err(invalid());
    }
    wrap_permission(CastPermission::GraveyardIf {
        condition: Box::new(PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                reduction: QueryReduction::Count,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    subtypes_all: vec![subtype.into()],
                    ..ObjectPredicate::default()
                },
            },
            minimum: 1,
        }),
    })
}

pub(super) fn lower_public_graveyard_cast(
    ctx: &LoweringContext<'_>, ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(raw) = closed_carrier(
        ability, &[SELF_ZONE_PUBLIC_STATE_HANDLER_ID], Some(SELF_PUBLIC_ZONE_CAST_EVENT),
        Some("graveyard"), &[
            "casting.zone.self_graveyard.controlled_subtype",
            "continuous.characteristics.fixed_public_state",
        ],
    )? else {
        return Ok(None);
    };
    let invalid = || LoweringError::native("unsupported public graveyard cast condition");
    let text = verified_cast_condition_line(ctx, ability, "self-graveyard-cast-public-state-v1")?;
    if !has_exact_keys(raw, &["event", "handler_id", "source_zone", "schema_version", "source_condition"])
        || raw["source_zone"].as_str() != Some("graveyard")
        || raw["schema_version"].as_u64() != Some(2)
        || !text.starts_with("You may cast this card from your graveyard ")
    {
        return Err(invalid());
    }
    let raw_condition = &raw["source_condition"];
    if raw_condition.get("kind").and_then(Value::as_str) == Some("history_count_at_least") {
        let name = &ctx.face.ok_or_else(invalid)?.name;
        let expected = serde_json::json!({
            "amount": 1, "counter_name": null, "kind": "history_count_at_least", "schema_version": 8,
            "history_query": {
                "creature_subtype": null, "event": "permanent_died", "excluded_name": name,
                "excluded_subtype": null, "excluded_types": [], "reduction": "count",
                "relation": "any_player", "schema_version": 5, "token": null,
                "types_all": ["creature"], "types_any": []
            }
        });
        if name.is_empty() || raw_condition != &expected
            || text != format!("You may cast this card from your graveyard if a creature not named {name} died this turn.")
            || !["condition.history.fixed_public_query", "condition.history.qualified_death_exclusion",
                 "zone.turn_history.permanent_death"].iter().all(|cap| ability.has_capability(cap))
        {
            return Err(invalid());
        }
        return wrap_permission(CastPermission::GraveyardAfterDifferentNameDeath);
    }
    if !matches!(
        (raw_condition.get("kind").and_then(Value::as_str),
         raw_condition.get("schema_version").and_then(Value::as_u64)),
        (Some("query_count_at_least"), Some(2)) | (Some("public_fact_at_least"), Some(4))
    ) {
        return Err(invalid());
    }
    let condition = np_lower_queries::quantities::lower_public_condition(raw_condition, ctx.schema_version)?;
    verify_public_cast_threshold(text, &condition, false)?;
    wrap_permission(CastPermission::GraveyardIf { condition: Box::new(condition) })
}

pub(super) fn lower_conditional_flash(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    lower_conditional_flash_timing: ConditionalFlashTimingFn<'_>,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[CONDITIONAL_FLASH_PERMISSION_HANDLER_ID],
        Some("cast.permission"),
        None,
        &[CONDITIONAL_FLASH_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    if !has_exact_keys(
        checked,
        &["handler_id", "schema_version", "event", "source_condition"],
    ) || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("cast.permission")
    {
        return Err(LoweringError::native(
            "Conditional Flash permission requires a closed v1 carrier",
        ));
    }
    let cond = checked["source_condition"].as_object().ok_or_else(|| {
        LoweringError::native("Conditional Flash source_condition must be an object")
    })?;
    if cond.get("schema_version").and_then(Value::as_u64) == Some(5)
        && cond.get("kind").and_then(Value::as_str) == Some("controller_creature_numeric_exists")
    {
        use np_lower_queries::predicates::public_state::{
            NumericCharacteristicKind, NumericComparison, parse_controller_creature_numeric_exists,
        };
        let parsed = parse_controller_creature_numeric_exists(6, cond)?;
        if ability.active_zone != "playable" || parsed.exclude_ref.is_some()
            || parsed.numeric_characteristic.characteristic != NumericCharacteristicKind::Power
            || parsed.numeric_characteristic.comparison != NumericComparison::AtLeast
            || parsed.numeric_characteristic.value != 4
            || !["condition.creature.fixed_numeric_exists", "continuous.characteristics.fixed_public_state",
                 "timing.cast.printed_flash"].iter().all(|c| has_capability(ability, c))
        {
            return Err(LoweringError::native("conditional Flash needs the exact controller power threshold"));
        }
        return wrap_permission(CastPermission::FlashWithCondition {
            condition: FlashCondition::ControllerPowerFour,
        });
    }
    let cond_ver = cond.get("schema_version").and_then(Value::as_u64);
    let cond_kind = cond.get("kind").and_then(Value::as_str);
    let amount = cond.get("amount").and_then(Value::as_u64);
    let counter_null = cond.get("counter_name").is_some_and(Value::is_null);

    if let Some(condition) = lower_conditional_flash_timing(ctx, ability)? {
        return wrap_permission(CastPermission::FlashIf { condition: Box::new(condition) });
    }
    if cond_ver == Some(2) && cond_kind == Some("query_count_at_least") {
        let line = verified_cast_condition_line(ctx, ability, "conditional-self-flash-v1")?;
        if ability.active_zone != "playable"
            || !ability.has_capability("timing.cast.printed_flash")
            || !ability.has_capability("continuous.characteristics.fixed_public_state")
            || !line.contains("as though it had flash")
        {
            return Err(LoweringError::native("invalid conditional Flash source"));
        }
        let condition = np_lower_queries::quantities::lower_public_condition(
            &checked["source_condition"], ctx.schema_version,
        )?;
        verify_public_cast_threshold(line, &condition, true)?;
        return wrap_permission(CastPermission::FlashIf { condition: Box::new(condition) });
    }
    let condition = if cond_ver == Some(1)
        && has_exact_keys(cond, &["schema_version", "kind", "amount", "counter_name"])
        && counter_null
    {
        match (cond_kind, amount) {
            (Some("controller_turn"), Some(0)) => FlashCondition::YourTurn,
            (Some("other_turn"), Some(0)) => FlashCondition::NotYourTurn,
            (Some("controller_spell_cast_count_at_least"), Some(1)) => {
                FlashCondition::CastAnotherSpellThisTurn
            }
            _ => {
                return Err(LoweringError::native(format!(
                    "Conditional Flash source_condition kind {cond_kind:?} (amount={amount:?}) is outside FlashCondition"
                )));
            }
        }
    } else {
        return Err(LoweringError::native(format!(
            "Conditional Flash source_condition schema_version {cond_ver:?} kind {cond_kind:?} is outside FlashCondition"
        )));
    };
    wrap_permission(CastPermission::FlashWithCondition { condition })
}

// ---------------------------------------------------------------------------
// Flashback (fixed mana, sacrifice, tap)
// ---------------------------------------------------------------------------

pub(super) fn lower_commander_flashback(
    ctx: &LoweringContext<'_>, ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(raw) = closed_carrier(ability, &[COMMANDER_FLASHBACK_HANDLER_ID], Some("cast.cost"),
        Some("all"), &["casting.flashback.owned_commander_reduction"])? else { return Ok(None); };
    validate_complete_card_carrier(raw, &["event","handler_id","schema_version","flashback",REQUIRES_COMPLETE_CARD_PROGRAM_FIELD],
        COMMANDER_FLASHBACK_HANDLER_ID, "cast.cost", "Commander Flashback")?;
    let invalid = || LoweringError::native("Commander Flashback differs from its verified source");
    let proof = raw["flashback"].as_object().ok_or_else(invalid)?;
    if !has_exact_keys(proof, &["schema_version","ability_id","line_index","oracle_line",
        "cost_text","mana_cost","life_payment","owned_commander_reduction"])
        || !is_version_one(&proof["schema_version"]) || !proof["life_payment"].is_null()
        || proof["owned_commander_reduction"].as_bool() != Some(true)
        || ability.template_id() != Some("owned-commander-reduced-flashback-v1")
        || !require_exact_capability_set(ability, &["casting.flashback.owned_commander_reduction"])
    { return Err(invalid()); }
    let (line, printed) = validate_ab_line(proof, "Commander Flashback")?;
    verify_front_source_line(ctx, ability, line, printed, "Commander Flashback")?;
    let cost = exact_str(&proof["cost_text"], "Commander Flashback cost_text")?;
    let mana = checked_mana_vector(&proof["mana_cost"], true, "Commander Flashback")?;
    require_matching_ordinary_cost_text(cost, mana, "Commander Flashback")?;
    let verified = format!("Flashback {cost}. This spell costs {{X}} less to cast this way, where X is the greatest mana value of a commander you own on the battlefield or in the command zone.");
    if without_parenthetical_reminder(printed).trim() != verified { return Err(invalid()); }
    wrap_permission(CastPermission::CommanderFlashback { mana })
}

pub(super) fn lower_fixed_flashback(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "cast.cost"
        || ability.active_zone != "all"
        || ability.template_id() != Some(FLASHBACK_TEMPLATE_ID)
        || !has_exact_keys(
            descriptor,
            &[
                "event",
                "handler_id",
                "schema_version",
                "flashback",
                REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            ],
        )
        || descriptor["event"].as_str() != Some("cast.cost")
        || !is_version_one(&descriptor["schema_version"])
        || descriptor[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD].as_bool() != Some(true)
    {
        return Err(LoweringError::native(
            "Flashback requires the trusted fixed-mana cast-cost carrier",
        ));
    }
    let proof = descriptor["flashback"].as_object().ok_or_else(|| {
        LoweringError::native("Flashback requires a closed flashback descriptor object")
    })?;
    if !has_exact_keys(
        proof,
        &[
            "schema_version",
            "ability_id",
            "line_index",
            "oracle_line",
            "cost_text",
            "mana_cost",
            "life_payment",
        ],
    ) || !is_version_one(&proof["schema_version"])
    {
        return Err(LoweringError::native(
            "Flashback is outside the bound fixed-mana-only source line",
        ));
    }
    let life_payment = if proof["life_payment"].is_null() {
        if !require_exact_capability_set(ability, &[FLASHBACK_CAPABILITY]) {
            return Err(LoweringError::native(
                "Flashback requires the trusted fixed-mana cast-cost carrier",
            ));
        }
        0
    } else if ctx.schema_version >= 6 {
        let amount = exact_u32(&proof["life_payment"], "Flashback life_payment")?;
        if amount == 0
            || !require_exact_capability_set(
                ability,
                &[FLASHBACK_CAPABILITY, FIXED_LIFE_PAYMENT_CAPABILITY],
            )
        {
            return Err(LoweringError::native(
                "Flashback life_payment requires a positive u32 and fixed_life_payment capability",
            ));
        }
        amount
    } else {
        return Err(LoweringError::native(
            "Flashback life_payment requires schema version 6 or newer",
        ));
    };
    let (line, oracle_line) = validate_ab_line(proof, "Flashback")?;
    let cost_text = exact_str(&proof["cost_text"], "Flashback cost_text")?;
    let mana = checked_mana_vector(&proof["mana_cost"], true, "Flashback")?;
    require_matching_ordinary_cost_text(cost_text, mana, "Flashback")?;

    let cleaned = without_parenthetical_reminder(oracle_line);
    let cleaned_lower = cleaned.trim().trim_end_matches('.').to_ascii_lowercase();
    if life_payment == 0 {
        if !cleaned_lower.starts_with("flashback ") {
            return Err(LoweringError::native(
                "Flashback Oracle line does not match fixed-mana Flashback grammar",
            ));
        }
    } else {
        let expected_suffix = format!(", pay {life_payment} life");
        if !(cleaned_lower.starts_with("flashback\u{2014}")
            || cleaned_lower.starts_with("flashback\u{2013}"))
            || !cleaned_lower.ends_with(&expected_suffix)
        {
            return Err(LoweringError::native(
                "Flashback Oracle line does not match fixed-mana life-payment Flashback grammar",
            ));
        }
    }

    let face = ctx.face.ok_or_else(|| {
        LoweringError::native("Flashback is outside the bound fixed-mana-only source line")
    })?;
    let oracle_lines: Vec<&str> = face.oracle_text.lines().collect();
    let idx = usize::try_from(line).ok().and_then(|n| n.checked_sub(1));
    if idx.and_then(|i| oracle_lines.get(i).copied()) != Some(oracle_line)
        || ability.source_line() != u32::try_from(line).ok()
        || ability.ability_id != format!("static:front:n{line}")
    {
        return Err(LoweringError::native(
            "Flashback is outside the bound fixed-mana-only source line",
        ));
    }
    wrap_permission(CastPermission::Flashback { mana, life_payment })
}

pub(super) fn parse_nonmana_morph_color(raw: &Value) -> LoweringResult<Option<ManaColor>> {
    if raw.is_null() {
        return Ok(None);
    }
    let code = exact_str(raw, "Nonmana Morph color")?;
    let color = match code {
        "W" => ManaColor::White,
        "U" => ManaColor::Blue,
        "B" => ManaColor::Black,
        "R" => ManaColor::Red,
        "G" => ManaColor::Green,
        _ => {
            return Err(LoweringError::native(format!(
                "Nonmana Morph color {code:?} is unsupported"
            )));
        }
    };
    Ok(Some(color))
}

pub(super) fn parse_nonmana_morph_subtype(raw: &Value) -> LoweringResult<Option<String>> {
    if raw.is_null() {
        return Ok(None);
    }
    let subtype = exact_str(raw, "Nonmana Morph subtype")?;
    if subtype.is_empty() || subtype.trim() != subtype {
        return Err(LoweringError::native(
            "Nonmana Morph subtype must be a non-empty trimmed string",
        ));
    }
    Ok(Some(subtype.to_string()))
}

pub(super) fn build_nonmana_morph_predicate(
    zone: Zone,
    color: Option<ManaColor>,
    subtype: Option<String>,
) -> Option<ObjectPredicate> {
    if color.is_none() && subtype.is_none() {
        return None;
    }
    Some(ObjectPredicate {
        zones: vec![zone],
        colors_any: color.into_iter().collect(),
        subtypes_all: subtype.into_iter().collect(),
        ..ObjectPredicate::default()
    })
}

pub(super) fn lower_nonmana_morph(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[NONMANA_MORPH_HANDLER_ID],
        Some("morph.action"),
        None,
        &[],
    )?
    else {
        return Ok(None);
    };
    if !ability.has_capability(NONMANA_MORPH_CAPABILITY) {
        return Err(LoweringError::native(format!(
            "Nonmana Morph lacks required capability {NONMANA_MORPH_CAPABILITY:?}"
        )));
    }
    np_lowering_input::context::has_exact_keys(
        &Value::Object(checked.clone()),
        &[
            "event",
            "handler_id",
            "morph",
            "requires_complete_card_program",
            "schema_version",
        ],
        "Nonmana Morph handler",
    )?;
    if !is_version_one(&checked["schema_version"])
        || !exact_bool(&checked["requires_complete_card_program"], "Nonmana Morph")?
        || exact_str(&checked["event"], "Nonmana Morph")? != "morph.action"
    {
        return Err(LoweringError::native(
            "Nonmana Morph requires closed v1 morph.action handler envelope",
        ));
    }
    let morph = np_lowering_input::context::has_exact_keys(
        &checked["morph"],
        &["nonmana_cost", "requirements", "schema_version"],
        "Nonmana Morph descriptor",
    )?;
    if morph["schema_version"].as_u64() != Some(3) {
        return Err(LoweringError::native(
            "Nonmana Morph descriptor requires schema_version 3",
        ));
    }
    let mana = checked_mana_vector(&morph["requirements"], true, "Nonmana Morph")?;
    let cost_obj = np_lowering_input::context::has_exact_keys(
        &morph["nonmana_cost"],
        &["color", "count", "kind", "schema_version", "subtype"],
        "Nonmana Morph nonmana_cost",
    )?;
    if !is_version_one(&cost_obj["schema_version"]) {
        return Err(LoweringError::native(
            "Nonmana Morph nonmana_cost requires schema_version 1",
        ));
    }
    let kind = exact_str(&cost_obj["kind"], "Nonmana Morph kind")?;
    let count = exact_u16(&cost_obj["count"], "Nonmana Morph count")?;
    if count == 0 {
        return Err(LoweringError::native(
            "Nonmana Morph count must be at least 1",
        ));
    }
    let color = parse_nonmana_morph_color(&cost_obj["color"])?;
    let subtype = parse_nonmana_morph_subtype(&cost_obj["subtype"])?;
    let additional_cost = match kind {
        "discard" => MorphAdditionalCost::Selected {
            term: SelectedCost {
                operation: SelectedOperation::Discard,
                access: PayerAccess::OwnHand,
                source_relation: SourceRelation::Eligible,
                count,
                predicate: build_nonmana_morph_predicate(Zone::Hand, color, subtype),
            },
        },
        "return" => MorphAdditionalCost::Selected {
            term: SelectedCost {
                operation: SelectedOperation::ReturnToOwnerHand,
                access: PayerAccess::ControlledBattlefield,
                source_relation: SourceRelation::Eligible,
                count,
                predicate: build_nonmana_morph_predicate(Zone::Battlefield, color, subtype),
            },
        },
        "reveal" => MorphAdditionalCost::RevealFromHand {
            count,
            predicate: build_nonmana_morph_predicate(Zone::Hand, color, subtype),
        },
        "life" => {
            if color.is_some() || subtype.is_some() {
                return Err(LoweringError::native(
                    "Nonmana Morph life cost does not accept color or subtype filters",
                ));
            }
            MorphAdditionalCost::LifePayment {
                amount: u32::from(count),
            }
        }
        other => {
            return Err(LoweringError::native(format!(
                "Nonmana Morph cost kind {other:?} is unsupported"
            )));
        }
    };
    let permission = CastPermission::Morph {
        mana,
        additional_costs: vec![additional_cost],
    };
    permission
        .validate()
        .map_err(|msg| LoweringError::native(msg.to_string()))?;
    wrap_permission(permission)
}

pub(super) fn lower_sacrifice_flashback(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[SACRIFICE_FLASHBACK_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &[SACRIFICE_FLASHBACK_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    validate_complete_card_carrier(
        checked,
        &[
            "handler_id",
            "schema_version",
            "event",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "flashback",
        ],
        SACRIFICE_FLASHBACK_HANDLER_ID,
        "cast.cost",
        "Sacrifice Flashback",
    )?;
    let spec = checked["flashback"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Sacrifice Flashback descriptor must be an object"))?;
    if !has_exact_keys(
        spec,
        &["schema_version", "ability_id", "line_index", "oracle_line"],
    ) || !is_version_one(&spec["schema_version"])
    {
        return Err(LoweringError::native(
            "Sacrifice Flashback descriptor has unexpected fields",
        ));
    }
    let (line, oracle_line) = validate_ab_line(spec, "Sacrifice Flashback")?;
    verify_front_source_line(ctx, ability, line, oracle_line, "Sacrifice Flashback")?;
    let cleaned = without_parenthetical_reminder(oracle_line)
        .trim_end_matches('.')
        .to_ascii_lowercase();
    if cleaned != "flashback—sacrifice three creatures"
        && cleaned != "flashback–sacrifice three creatures"
    {
        return Err(LoweringError::native(
            "Sacrifice Flashback requires 'Flashback—Sacrifice three creatures'",
        ));
    }
    let object_cost = SelectedCost {
        operation: SelectedOperation::Sacrifice,
        access: PayerAccess::ControlledBattlefield,
        source_relation: SourceRelation::Eligible,
        count: 3,
        predicate: Some(ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::Any,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        }),
    };
    wrap_permission(CastPermission::AlternateCostWithObjectCost {
        mana: ZERO_MANA,
        object_cost,
        condition: AlternativeCastCondition::Always,
    })
}

pub(super) fn lower_tap_flashback(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[TAP_FLASHBACK_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &[FLASHBACK_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    validate_complete_card_carrier(
        checked,
        &[
            "handler_id",
            "schema_version",
            "event",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "flashback",
        ],
        TAP_FLASHBACK_HANDLER_ID,
        "cast.cost",
        "Tap Flashback",
    )?;
    let spec = checked["flashback"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Tap Flashback descriptor must be an object"))?;
    if !has_exact_keys(
        spec,
        &["schema_version", "ability_id", "line_index", "oracle_line"],
    ) || !is_version_one(&spec["schema_version"])
    {
        return Err(LoweringError::native(
            "Tap Flashback descriptor has unexpected fields",
        ));
    }
    let (line, oracle_line) = validate_ab_line(spec, "Tap Flashback")?;
    verify_front_source_line(ctx, ability, line, oracle_line, "Tap Flashback")?;
    let cleaned = without_parenthetical_reminder(oracle_line)
        .trim_end_matches('.')
        .to_ascii_lowercase();
    if cleaned != "flashback—tap three untapped white creatures you control"
        && cleaned != "flashback–tap three untapped white creatures you control"
    {
        return Err(LoweringError::native(
            "Tap Flashback requires 'Flashback—Tap three untapped white creatures you control'",
        ));
    }
    let object_cost = SelectedCost {
        operation: SelectedOperation::Tap,
        access: PayerAccess::ControlledBattlefield,
        source_relation: SourceRelation::Eligible,
        count: 3,
        predicate: Some(ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::Any,
            types_all: vec![CardType::Creature],
            colors_all: vec![ManaColor::White],
            ..ObjectPredicate::default()
        }),
    };
    wrap_permission(CastPermission::AlternateCostWithObjectCost {
        mana: ZERO_MANA,
        object_cost,
        condition: AlternativeCastCondition::Always,
    })
}

