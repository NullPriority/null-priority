use super::*;

/// Lower a validated `casting.bargain.optional-sacrifice.v1` `cast.cost` ability
/// into [`BargainCostSpec`]. Caller (`lowering/mod.rs`) attaches the returned spec
/// onto the owning spell's `CostSpec::bargain`.
pub fn bargain_cost_spec(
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
pub fn bargain_generic_reduction<'a>(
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
    verify_front_source_line(
        ctx, ability, u64::from(line), &format!("This spell costs {{{reduction}}} less to cast if it's bargained."),
        "Bargain reduction",
    )?;
    Ok((declaration, reduction))
}

/// Lower a validated `casting.conspire.fixed-tap.v1` `cast.cost` ability into
/// [`ConspireCostSpec`]. Caller (`lowering/mod.rs`) appends the returned spec
/// onto the owning spell's `CostSpec::conspire` (rejecting duplicates).
pub fn conspire_cost_spec(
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
pub fn casualty_cost_spec(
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

pub(super) fn check_w8_cast_cost_addon(schema_version: u16, ability: &AbilityIR) -> LoweringResult<()> {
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
            crate::entry::paid_copy::PAID_ENTRY_COPY_HANDLER_ID => {
                let spec =
                    crate::entry::paid_copy::parse_paid_entry_copy_handler(schema_version, map)?;
                return Err(LoweringError::native(format!(
                    "Paid entry copy handler ({}, keyword={:?}) has no CostSpec/AbilityKind variant yet",
                    crate::entry::paid_copy::PAID_ENTRY_COPY_HANDLER_ID,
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
pub(super) fn lower_targeted_cost_target_schema(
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

pub(super) fn lower_targeted_fixed_tax(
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

pub(super) fn lower_targeted_fixed_v2_modifier(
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
    use np_card_program::artifacts::object_predicate::{StackItemFilter, TargetPredicateFilter};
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
pub fn lower_first_face_down_creature_reduction(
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
                                    np_lower_cast_perms::cast_permissions::without_parenthetical_reminder(printed).trim() == clause
                                })
                        });
                        if !valid || !ctx.is_current_face(ability) || spec.mana.is_some() || spec.tap.is_some()
                            || spec.quality != np_card_program::artifacts::cost::SpliceQuality::Arcane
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
                    .is_some_and(|line| np_lower_cast_perms::cast_permissions::without_parenthetical_reminder(line).trim() == printed)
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

pub(super) fn lower_self_creature_type_count(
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

pub(super) fn lower_typed_fixed_modifier(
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

