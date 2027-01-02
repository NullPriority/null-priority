use super::*;

// ---------------------------------------------------------------------------
// Printed X & stack spell cost lowering
// ---------------------------------------------------------------------------

pub(super) fn is_bound_x_ref(value: &Value) -> bool {
    matches!(value.as_str(), Some("$x" | "$X"))
}

pub(super) fn has_closed_counter_aftermath(map: &Map<String, Value>) -> bool {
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

pub(super) fn is_cast_x_effect_amount_ref(value: &Value) -> bool {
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

pub(super) fn is_bound_neg_x_ref(value: &Value) -> bool {
    matches!(value.as_str(), Some("$neg_x"))
}

pub(super) fn is_modify_stats_bound_x_ref(value: &Value) -> bool {
    is_bound_x_ref(value) || is_bound_neg_x_ref(value) || is_cast_x_effect_amount_ref(value)
}

pub(super) fn has_modify_stats_bound_x(effects: &[Value]) -> bool {
    effects.iter().any(|node| {
        let Some(map) = node.as_object() else {
            return false;
        };
        map.get("op").and_then(Value::as_str) == Some("modify_stats_until_end_of_turn")
            && (map.get("power").is_some_and(is_modify_stats_bound_x_ref)
                || map.get("toughness").is_some_and(is_modify_stats_bound_x_ref))
    })
}

pub(super) fn has_bound_announced_x_prevention_shield(ability: &AbilityIR) -> bool {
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

pub(super) fn has_closed_multikicker_printed_x(ability: &AbilityIR) -> bool {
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

pub(super) fn has_closed_printed_x_amount(ability: &AbilityIR) -> bool {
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

pub(super) fn is_player_capped_reveal_until_lands(ability: &AbilityIR) -> bool {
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

pub(super) fn printed_x_units(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    complex_symbols: &[String],
    lower_targets: LowerTargetsFn<'_>,
    has_paid_x_control_cohort: PaidXControlCohortFn<'_>,
    has_announced_time_counter_modes: AnnouncedTimeCounterModesFn<'_>,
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
            announced_x::parse_printed_x_units_v6(ctx.schema_version, complex_symbols)?;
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
                    && has_paid_x_control_cohort(ability)
                {
                    return Ok(x_units);
                }
                if x_units == 1 && has_announced_time_counter_modes(ability) {
                    return Ok(x_units);
                }
                if ability.target_schema.as_ref().is_some_and(np_lower_targets::targets::exact_stack_x_target) {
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
                let spec = announced_x::parse_printed_x_spell_cost_spec(
                    ctx.schema_version,
                    complex_symbols,
                    dest,
                    &ability.capability_dependencies,
                    ability.target_schema.as_ref(),
                )?;
                match spec.target_shape {
                    announced_x::PrintedXTargetShape::FixedTargets => {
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
                    announced_x::PrintedXTargetShape::DamageAllocation(alloc) => {
                        if alloc.schema_version != 2 || !ability.has_capability("damage.batch.announced_variable_allocation") {
                            return Err(LoweringError::native(
                                "Printed X allocation requires the declared V2 damage pool",
                            ));
                        }
                        let total = alloc.to_target_division_total()?;
                        if !matches!(total, np_card_program::artifacts::action_targets::TargetDivisionTotal::AnnouncedX {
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
                    announced_x::PrintedXTargetShape::AnnouncedCountParameter(cp) => {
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
                    announced_x::PrintedXTargetShape::AnnouncedManaValueLimit(amvl) => {
                        use announced_x::{AnnouncedManaValueScope, ManaValueComparison};
                        use np_card_program::artifacts::object_predicate::TargetPredicateFilter;
                        let invalid = || LoweringError::native(
                            "announced_mana_value_limit requires a closed paid X target domain",
                        );
                        let scope = (amvl.schema_version, amvl.scope, amvl.comparison);
                        match scope {
                            (2, Some(AnnouncedManaValueScope::OwnGraveyardCreature), ManaValueComparison::AtMost)
                            | (5, Some(AnnouncedManaValueScope::NonlandPermanent), ManaValueComparison::Equal) =>
                                return paid_x_move_target_units(ctx, ability, amvl.scope, spec.x_units, lower_targets),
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
                        let targets = lower_targets(ctx, schema)?;
                        if !matches!(targets.as_slice(),
                            [np_card_program::artifacts::action_targets::TargetRequirement::Object { predicate }]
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
pub(super) fn paid_x_move_target_units(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    scope: Option<announced_x::AnnouncedManaValueScope>,
    units: u16,
    lower_targets: LowerTargetsFn<'_>,
) -> LoweringResult<u16> {
    use np_card_program::artifacts::action_targets::TargetRequirement;
    use np_card_program::artifacts::object_predicate::TargetPredicateFilter;
    use np_game_types::object::Zone;
    use announced_x::AnnouncedManaValueScope;
    use serde_json::json;

    let invalid = || LoweringError::native("paid X move differs from its exact target and result");
    if units != 1 || ability.trust_level != "trusted" || ability.requires_arbiter
        || ability.destination.as_deref() != Some("graveyard") || !ability.modes.is_empty()
    {
        return Err(invalid());
    }
    let targets = lower_targets(ctx, ability.target_schema.as_ref().ok_or_else(invalid)?)?;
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
    announced_x::parse_printed_x_units_v6(schema_version, complex_symbols)
}

pub(super) fn separate_fixed_resolution(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> bool {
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

pub(super) fn parse_contiguous_mode_ids(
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

pub(super) fn validate_spell_cost_ability(ability: &AbilityIR, label: &str) -> LoweringResult<()> {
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

pub(super) fn lower_repeatable_modes(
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

pub(super) fn lower_tiered_mode_mana_prices(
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

pub(super) fn lower_entwine_cost(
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

pub(super) fn lower_escalate_cost(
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

pub(super) fn lower_gift_cost(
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
pub fn per_target_mana_cost(
    ctx: &LoweringContext<'_>,
    carrier: &AbilityIR,
) -> LoweringResult<Option<np_card_program::artifacts::cost::PerTargetManaCost>> {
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
    Ok(Some(np_card_program::artifacts::cost::PerTargetManaCost { mana: descriptor.requirements }))
}

pub fn lower_spell_cost(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    lower_targets: LowerTargetsFn<'_>,
    lower_alt_object_cost: AltObjectCostFn<'_>,
    lower_conditional_flash_timing: ConditionalFlashTimingFn<'_>,
    verify_awaken: VerifyAwakenFn<'_>,
    has_paid_x_control_cohort: PaidXControlCohortFn<'_>,
    has_announced_time_counter_modes: AnnouncedTimeCounterModesFn<'_>,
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
        x_units = printed_x_units(
            ctx,
            ability,
            &x_symbols,
            lower_targets,
            has_paid_x_control_cohort,
            has_announced_time_counter_modes,
        )?;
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
        if let Some(price) = selected_kicker(ctx, source, lower_alt_object_cost)? && selected.replace(price).is_some() {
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
            Some(np_card_program::artifacts::cost::AnnouncedXLimit::PlayersInGame)
        } else {
            None
        };
        let mut payment_modifiers = Vec::new();
        if ctx.schema_version >= 6 && x_units == 1 {
            for source in ctx.program.abilities.iter().filter(|ab| {
                ctx.is_current_face(ab) && ab.event == "cast.cost"
                    && ab.has_capability("casting.payment.delve")
            }) {
                if !matches!(np_lower_cast_perms::cast_permissions::lower_cast_permission(ctx, source, lower_conditional_flash_timing)?,
                    Some(AbilityKind::CastPermission {
                        permission: np_card_program::artifacts::CastPermission::Delve,
                    }))
                {
                    return Err(LoweringError::native("X spell lacks an exact Delve permission"));
                }
                payment_modifiers.push(np_card_program::artifacts::cost::CostPaymentModifier::Delve);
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
        verify_awaken(ctx, ability)?;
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

