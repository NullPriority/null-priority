//! Payment keywords (Convoke, Delve, Improvise, Assist, Affinity), Emerge, and fixed public cast lifecycles.

use super::*;

// ---------------------------------------------------------------------------
// Payment keywords (Convoke, Delve, Improvise, Assist, Affinity) & Emerge
// ---------------------------------------------------------------------------

pub(super) fn lower_simple_payment_keyword(
    ability: &AbilityIR,
    handler_id: &str,
    capability: &str,
    template_id: Option<&str>,
    kind: &str,
    label: &str,
    permission: CastPermission,
) -> LoweringResult<Option<AbilityKind>> {
    verify_payment_zone(ability, label)?;
    let Some(checked) = closed_carrier(
        ability,
        &[handler_id],
        Some("cast.cost"),
        None,
        &[capability],
    )?
    else {
        return Ok(None);
    };
    if let Some(expected_tpl) = template_id {
        if let Some(actual_tpl) = ability.template_id() {
            if actual_tpl != expected_tpl {
                return Err(LoweringError::native(format!(
                    "{label} template_id {actual_tpl:?} does not match {expected_tpl:?}"
                )));
            }
        }
    }
    if !has_exact_keys(
        checked,
        &["handler_id", "schema_version", "event", "payment"],
    ) || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("cast.cost")
    {
        return Err(LoweringError::native(format!(
            "{label} requires a closed v1 cast.cost handler"
        )));
    }
    let payment = checked["payment"].as_object().ok_or_else(|| {
        LoweringError::native(format!("{label} payment descriptor must be an object"))
    })?;
    if !has_exact_keys(payment, &["schema_version", "kind"])
        || !is_version_one(&payment["schema_version"])
        || exact_str(&payment["kind"], label)? != kind
    {
        return Err(LoweringError::native(format!(
            "{label} payment descriptor fields are closed"
        )));
    }
    wrap_permission(permission)
}

pub(super) fn lower_affinity_v1(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    verify_payment_zone(ability, "Native Affinity")?;
    let Some(checked) = closed_carrier(
        ability,
        &[AFFINITY_V1_HANDLER_ID],
        Some("cast.cost"),
        None,
        &[AFFINITY_V1_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    if !has_exact_keys(
        checked,
        &["handler_id", "schema_version", "event", "payment"],
    ) || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("cast.cost")
    {
        return Err(LoweringError::native(
            "Native Affinity v1 requires a closed cast.cost handler",
        ));
    }
    let payment = checked["payment"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Affinity payment descriptor must be an object"))?;
    if !has_exact_keys(payment, &["schema_version", "kind", "card_type"])
        || !is_version_one(&payment["schema_version"])
        || exact_str(&payment["kind"], "Native Affinity")? != "affinity"
        || exact_str(&payment["card_type"], "Native Affinity")? != "artifact"
    {
        return Err(LoweringError::native(
            "Affinity v1 payment must be the closed artifact-count family",
        ));
    }
    wrap_permission(CastPermission::Affinity {
        quality: "artifacts".to_string(),
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Artifact],
            ..ObjectPredicate::default()
        },
    })
}

pub(super) fn lower_affinity_v2(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    verify_payment_zone(ability, "Native typed Affinity")?;
    let Some(checked) = closed_carrier(
        ability,
        &[AFFINITY_V2_HANDLER_ID],
        Some("cast.cost"),
        None,
        &[AFFINITY_V2_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    if let Some(tpl) = ability.template_id() {
        if tpl != AFFINITY_V2_TEMPLATE_ID {
            return Err(LoweringError::native(format!(
                "Typed Affinity template_id {tpl:?} does not match {AFFINITY_V2_TEMPLATE_ID:?}"
            )));
        }
    }
    if !has_exact_keys(
        checked,
        &["handler_id", "schema_version", "event", "payment"],
    ) || checked["schema_version"].as_u64() != Some(2)
        || checked["event"].as_str() != Some("cast.cost")
    {
        return Err(LoweringError::native(
            "Typed Affinity requires a closed v2 cast.cost handler",
        ));
    }
    let payment = checked["payment"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Typed Affinity payment must be an object"))?;
    if !has_exact_keys(payment, &["schema_version", "quality", "queries_any"])
        || payment["schema_version"].as_u64() != Some(2)
    {
        return Err(LoweringError::native(
            "Typed Affinity payment descriptor fields are closed",
        ));
    }
    let quality = exact_str(&payment["quality"], "Typed Affinity quality")?
        .trim()
        .to_ascii_lowercase();
    let queries = payment["queries_any"]
        .as_array()
        .filter(|arr| !arr.is_empty() && arr.len() <= MAX_ANY_OF_BRANCHES)
        .ok_or_else(|| {
            LoweringError::native(format!(
                "Typed Affinity lowering requires 1..={MAX_ANY_OF_BRANCHES} characteristic queries"
            ))
        })?;
    let predicate = if queries.len() == 1 {
        let query_val = fold_singleton_subtypes_all(&queries[0])?;
        lower_object_predicate(
            &query_val,
            &[Zone::Battlefield],
            ControllerRelation::ContextController,
            false,
            ctx.schema_version,
            false,
            false,
        )?
    } else {
        let mut branches = Vec::with_capacity(queries.len());
        for query in queries {
            let query_val = fold_singleton_subtypes_all(query)?;
            branches.push(lower_object_predicate(
                &query_val,
                &[Zone::Battlefield],
                ControllerRelation::ContextController,
                false,
                ctx.schema_version,
                false,
                false,
            )?);
        }
        ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            any_of: branches,
            ..ObjectPredicate::default()
        }
    };
    wrap_permission(CastPermission::Affinity { quality, predicate })
}

pub(super) fn lower_emerge_permission(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[EMERGE_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &[EMERGE_CAPABILITY],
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
            "emerge",
        ],
        EMERGE_HANDLER_ID,
        "cast.cost",
        "Native Emerge",
    )?;
    let spec = checked["emerge"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Native Emerge descriptor must be an object"))?;
    let version = exact_u64(&spec["schema_version"], "Native Emerge schema_version")?;
    let sacrifice_type = match version {
        1 => {
            if !has_exact_keys(spec, &["schema_version", "instance_id", "requirements"]) {
                return Err(LoweringError::native(
                    "Native Emerge v1 declaration fields are closed",
                ));
            }
            CardType::Creature
        }
        2 => {
            if !has_exact_keys(
                spec,
                &["schema_version", "instance_id", "requirements", "quality"],
            ) || !has_capability(ability, EMERGE_ARTIFACT_CAPABILITY)
            {
                return Err(LoweringError::native(
                    "Native Emerge v2 requires closed artifact fields and capability",
                ));
            }
            if exact_str(&spec["quality"], "Native Emerge quality")? != "artifact" {
                return Err(LoweringError::native(
                    "Native Emerge v2 quality must be 'artifact'",
                ));
            }
            CardType::Artifact
        }
        _ => {
            return Err(LoweringError::native(
                "Unsupported Native Emerge schema_version",
            ));
        }
    };
    let instance_id = exact_str(&spec["instance_id"], "Native Emerge instance_id")?;
    if !is_valid_instance_id(instance_id) {
        return Err(LoweringError::native(
            "Native Emerge instance_id is malformed",
        ));
    }
    let mana = checked_mana_vector(&spec["requirements"], true, "Native Emerge")?;
    wrap_permission(CastPermission::Emerge {
        mana,
        sacrifice_type,
    })
}

pub(super) fn lower_beam_me_up_permission(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[BEAM_ME_UP_HANDLER_ID],
        Some("cast.cost"),
        Some("graveyard"),
        &[BEAM_ME_UP_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    if !has_exact_keys(
        checked,
        &["handler_id", "schema_version", "event", "spec", "fingerprint"],
    ) || exact_str(&checked["handler_id"], "Native Beam me up")? != BEAM_ME_UP_HANDLER_ID
        || !is_version_one(&checked["schema_version"])
        || exact_str(&checked["event"], "Native Beam me up")? != "cast.cost"
    {
        return Err(LoweringError::native(
            "Native Beam me up requires a closed v1 cast.cost carrier",
        ));
    }
    let spec = checked["spec"].as_object().ok_or_else(|| {
        LoweringError::native("Native Beam me up spec must be an object")
    })?;
    if !has_exact_keys(spec, &["schema_version", "cost_text", "generic", "colored"])
        || !is_version_one(&spec["schema_version"])
    {
        return Err(LoweringError::native(
            "Native Beam me up spec fields are closed",
        ));
    }
    let generic = exact_u16(&spec["generic"], "Native Beam me up generic")?;
    let colored_entries = spec["colored"].as_array().ok_or_else(|| {
        LoweringError::native("Native Beam me up colored must be an array")
    })?;
    const COLOR_ORDER: [&str; 6] = ["W", "U", "B", "R", "G", "C"];
    let mut colored = [0u16; 6];
    let mut last_idx: Option<usize> = None;
    for entry in colored_entries {
        let pair = entry.as_array().ok_or_else(|| {
            LoweringError::native("Native Beam me up colored entry must be a [color, count] pair")
        })?;
        if pair.len() != 2 {
            return Err(LoweringError::native(
                "Native Beam me up colored entry must be a [color, count] pair",
            ));
        }
        let color = exact_str(&pair[0], "Native Beam me up color")?;
        let idx = COLOR_ORDER
            .iter()
            .position(|&candidate| candidate == color)
            .ok_or_else(|| {
                LoweringError::native("Malformed colored mana entry in Native Beam me up spec")
            })?;
        if last_idx.is_some_and(|prev| idx <= prev) {
            return Err(LoweringError::native(
                "Native Beam me up colored entries must be unique and canonically ordered",
            ));
        }
        last_idx = Some(idx);
        let count = exact_u16(&pair[1], "Native Beam me up colored count")?;
        if count == 0 {
            return Err(LoweringError::native(
                "Native Beam me up colored mana counts must be positive",
            ));
        }
        colored[idx] = count;
    }
    let mut canonical_cost = String::new();
    if generic > 0 || colored == [0; 6] {
        let _ = write!(&mut canonical_cost, "{{{generic}}}");
    }
    for (idx, color) in COLOR_ORDER.iter().enumerate() {
        for _ in 0..colored[idx] {
            let _ = write!(&mut canonical_cost, "{{{color}}}");
        }
    }
    let cost_text = exact_str(&spec["cost_text"], "Native Beam me up cost_text")?;
    if cost_text != canonical_cost {
        return Err(LoweringError::native(
            "Native Beam me up spec fields do not match canonical cost_text",
        ));
    }
    let mut canonical_spec = String::new();
    write_canonical_json(&checked["spec"], &mut canonical_spec)?;
    let mut expected_fp = String::with_capacity(64);
    for byte in sha256(canonical_spec.as_bytes()).as_ref() {
        let _ = write!(&mut expected_fp, "{byte:02x}");
    }
    let fingerprint = exact_str(&checked["fingerprint"], "Native Beam me up fingerprint")?;
    if fingerprint != expected_fp {
        return Err(LoweringError::native(
            "Native Beam me up fingerprint does not match spec",
        ));
    }
    wrap_permission(CastPermission::BeamMeUp {
        mana: ManaCost { generic, colored },
    })
}

pub(super) fn lower_harmonize_permission(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    announced_x: bool,
) -> LoweringResult<Option<AbilityKind>> {
    let (handler_id, required_caps, expected_version): (&str, &[&str], u64) = if announced_x {
        (
            HARMONIZE_ANNOUNCED_X_HANDLER_ID,
            &[
                HARMONIZE_ANNOUNCED_X_CAPABILITY,
                FIXED_TAP_ADDITIONAL_COST_CAPABILITY,
                HARMONIZE_DECLARED_EFFECT_AMOUNT_CAPABILITY,
                HARMONIZE_ZONE_CHANGE_REPLACEMENT_CAPABILITY,
            ],
            1,
        )
    } else {
        (
            HARMONIZE_FIXED_MANA_HANDLER_ID,
            &[
                HARMONIZE_FIXED_MANA_CAPABILITY,
                FIXED_TAP_ADDITIONAL_COST_CAPABILITY,
                HARMONIZE_ZONE_CHANGE_REPLACEMENT_CAPABILITY,
            ],
            2,
        )
    };
    let Some(checked) = closed_carrier(
        ability,
        &[handler_id],
        Some("cast.cost"),
        Some("all"),
        required_caps,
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
            "harmonize",
        ],
        handler_id,
        "cast.cost",
        "Native Harmonize",
    )?;
    let spec = checked["harmonize"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Native Harmonize descriptor must be an object"))?;
    if !has_exact_keys(spec, &["schema_version", "mana"]) {
        return Err(LoweringError::native(
            "Native Harmonize cost fields are closed",
        ));
    }
    let version = exact_u64(&spec["schema_version"], "Native Harmonize schema_version")?;
    if version != expected_version {
        return Err(LoweringError::native(
            "Unsupported Native Harmonize schema_version for handler",
        ));
    }
    let mana = checked_mana_vector(&spec["mana"], true, "Native Harmonize")?;
    let invalid = || LoweringError::native("Harmonize price differs from its verified printed face");
    let (start, end, line) = source_span(ability).ok_or_else(invalid)?;
    let face = ctx.face.ok_or_else(invalid)?;
    let printed = char_slice(&face.oracle_text, start, end).ok_or_else(invalid)?;
    let template = if announced_x { "fixed-announced-x-harmonize-v1" } else { "fixed-mana-harmonize-v1" };
    if ability.template_id() != Some(template) {
        return Err(invalid());
    }
    verify_front_source_line(ctx, ability, line, printed, "Native Harmonize")?;
    let clause = without_parenthetical_reminder(printed);
    let cost = clause.trim().strip_prefix("Harmonize ").ok_or_else(invalid)?;
    let ordinary = if announced_x { cost.strip_prefix("{X}").ok_or_else(invalid)? } else { cost };
    require_matching_ordinary_cost_text(ordinary, mana, "Native Harmonize")?;
    // The printed X and the Harmonize X are the same declared quantity.
    let printed_x = face.mana_cost.as_deref().map_or(0, |cost| cost.matches("{X}").count());
    if printed_x != usize::from(u8::from(announced_x)) {
        return Err(invalid());
    }
    wrap_permission(CastPermission::Harmonize { mana, announced_x })
}

pub(super) fn lower_offering_permission(
    ctx: &LoweringContext<'_>, ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[OFFERING_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &[OFFERING_CAPABILITY],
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
            "offering",
        ],
        OFFERING_HANDLER_ID,
        "cast.cost",
        "Native Offering",
    )?;
    let spec = checked["offering"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Native Offering descriptor must be an object"))?;
    if !has_exact_keys(spec, &["schema_version", "subtype"])
        || !is_version_one(&spec["schema_version"])
    {
        return Err(LoweringError::native(
            "Native Offering declaration fields are closed",
        ));
    }
    let subtype = exact_str(&spec["subtype"], "Native Offering subtype")?;
    if subtype.is_empty() || subtype.trim() != subtype || subtype.to_ascii_lowercase() != subtype {
        return Err(LoweringError::native(
            "Native Offering subtype must be a non-empty trimmed lowercase string",
        ));
    }
    let bad_source = || LoweringError::native(
        "Native Offering subtype must match its verified printed source line",
    );
    let line = ability.source_line().ok_or_else(bad_source)?;
    let printed = ctx.face.and_then(|face| {
        usize::try_from(line).ok().and_then(|index| index.checked_sub(1))
            .and_then(|index| face.oracle_text.lines().nth(index))
    }).ok_or_else(bad_source)?;
    verify_front_source_line(ctx, ability, u64::from(line), printed, "Native Offering")?;
    let material = without_parenthetical_reminder(printed);
    if !material.strip_suffix('.').unwrap_or(&material)
        .eq_ignore_ascii_case(&format!("{subtype} offering"))
    {
        return Err(bad_source());
    }
    wrap_permission(CastPermission::Offering {
        subtype: subtype.to_string(),
    })
}

// ---------------------------------------------------------------------------
// Fixed public cast lifecycles
// ---------------------------------------------------------------------------

pub(super) fn lower_fixed_lifecycle(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(lifecycle) = raw.get("lifecycle").and_then(Value::as_object) else {
        return Ok(None);
    };
    let Some(kind) = lifecycle.get("kind").and_then(Value::as_str) else {
        return Ok(None);
    };
    let raw_version = lifecycle.get("schema_version").and_then(Value::as_u64);
    match (kind, raw_version) {
        ("buyback", Some(5)) => {
            return lower_buyback_nonmana_lifecycle(ctx, ability, raw, lifecycle);
        }
        ("escape", Some(6)) => {
            return Err(LoweringError::native(
                "Granted Escape (lifecycle schema_version 6) requires dynamic printed-cost Escape support",
            ));
        }
        ("plot", Some(7)) => {
            return Err(LoweringError::native(
                "External Plot (lifecycle schema_version 7) requires external designation permission support",
            ));
        }
        ("warp", Some(8)) => {
            return Err(LoweringError::native(
                "Hybrid Warp (lifecycle schema_version 8) requires ExtendedManaCost on CastPermission::Warp",
            ));
        }
        ("madness", Some(9)) => {
            return Err(LoweringError::native(
                "Life Madness (lifecycle schema_version 9) requires life payment on CastPermission::Madness",
            ));
        }
        ("web-slinging", _) if ctx.schema_version < 6 => {
            return Err(LoweringError::native("Web-slinging requires schema version 6+"));
        }
        _ => {}
    }
    let expected_version: u64 = match kind {
        "escape" | "foretell" | "plot" | "jump-start" | "rebound" | "aftermath" => 3,
        "suspend" => 2,
        "mayhem" => 4,
        "madness" | "warp" | "sneak" | "buyback" | "dash" | "blitz" | "retrace" | "web-slinging" => 1,
        other => {
            return Err(LoweringError::native(format!(
                "Unsupported fixed cast lifecycle kind {other:?}"
            )));
        }
    };
    if raw_version != Some(expected_version) {
        return Err(LoweringError::native(format!(
            "Fixed cast lifecycle {kind:?} requires schema_version {expected_version} (got {raw_version:?})"
        )));
    }
    if lifecycle
        .get("additional_costs")
        .and_then(Value::as_array)
        .is_some_and(|arr| !arr.is_empty())
    {
        return Err(LoweringError::native(format!(
            "Fixed cast lifecycle {kind:?} with additional_costs is not yet represented on CastPermission"
        )));
    }

    let is_bare_kind = matches!(kind, "retrace" | "jump-start" | "rebound" | "aftermath");
    if !is_bare_kind
        && kind != "mayhem"
        && matches!(lifecycle.get("mana_cost"), None | Some(Value::Null))
    {
        return Ok(None);
    }

    let mut required_caps = vec![FIXED_CAST_LIFECYCLE_CAPABILITY_ID];
    if matches!(
        kind,
        "escape" | "foretell" | "plot" | "jump-start" | "rebound" | "aftermath" | "sneak" | "web-slinging"
    ) {
        required_caps.push(FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID);
    }
    if matches!(kind, "sneak" | "web-slinging") {
        required_caps.push(SNEAK_COMBAT_ENTRY_CAPABILITY);
    }
    if kind == "escape" {
        required_caps.push(ESCAPE_EXILE_CAPABILITY);
    }
    if matches!(kind, "retrace" | "jump-start") {
        required_caps.push(RETRACE_DISCARD_CAPABILITY);
    }
    let Some(checked) = closed_carrier(
        ability,
        &[FIXED_CAST_LIFECYCLE_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &required_caps,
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
            "lifecycle",
        ],
        FIXED_CAST_LIFECYCLE_HANDLER_ID,
        "cast.cost",
        &format!("Native {kind}"),
    )?;

    let expected_keys: &[&str] = match expected_version {
        3 | 4 => &[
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
        2 => &[
            "schema_version",
            "ability_id",
            "line_index",
            "oracle_line",
            "kind",
            "cost_text",
            "mana_cost",
            "counter_count",
        ],
        _ => &[
            "schema_version",
            "ability_id",
            "line_index",
            "oracle_line",
            "kind",
            "cost_text",
            "mana_cost",
        ],
    };
    if !has_exact_keys(lifecycle, expected_keys) {
        return Err(LoweringError::native(format!(
            "Native {kind} requires closed fixed lifecycle fields"
        )));
    }

    let label = format!("Native {kind}");
    let (line, oracle_line) = validate_ab_line(lifecycle, &label)?;
    verify_front_source_line(ctx, ability, line, oracle_line, &label)?;

    if kind == "suspend" {
        let time_counters = exact_u16(&lifecycle["counter_count"], "Native Suspend counter_count")?;
        if time_counters == 0 {
            return Err(LoweringError::native(
                "Native Suspend requires a positive time counter count",
            ));
        }
        let cost_text = exact_str(&lifecycle["cost_text"], &label)?;
        let mana = checked_mana_vector(&lifecycle["mana_cost"], true, &label)?;
        require_matching_ordinary_cost_text(cost_text, mana, &label)?;
        return wrap_permission(CastPermission::Suspend {
            mana,
            time_counters,
        });
    }

    if expected_version >= 2 && !lifecycle["counter_count"].is_null() {
        return Err(LoweringError::native(format!(
            "Native {kind} cannot carry a time counter count"
        )));
    }

    if kind == "escape" {
        let exile_other_count = exact_u16(&lifecycle["exile_count"], "Native Escape exile_count")?;
        if exile_other_count == 0 {
            return Err(LoweringError::native(
                "Native Escape requires a positive bounded graveyard exile count",
            ));
        }
        let cost_text = exact_str(&lifecycle["cost_text"], &label)?;
        let mana = checked_mana_vector(&lifecycle["mana_cost"], false, "Native Escape")?;
        require_matching_ordinary_cost_text(cost_text, mana, "Native Escape")?;
        return wrap_permission(CastPermission::Escape {
            mana,
            exile_other_count,
        });
    }

    if expected_version >= 3 && !lifecycle["exile_count"].is_null() {
        return Err(LoweringError::native(format!(
            "Native {kind} cannot carry a graveyard exile count"
        )));
    }

    if is_bare_kind {
        if !lifecycle["cost_text"].is_null() || !lifecycle["mana_cost"].is_null() {
            return Err(LoweringError::native(format!(
                "Native {kind} cannot carry a fixed mana cost"
            )));
        }
        let permission = match kind {
            "retrace" => CastPermission::Retrace,
            "jump-start" => CastPermission::JumpStart,
            "rebound" => CastPermission::Rebound,
            "aftermath" => CastPermission::Aftermath,
            _ => return Ok(None),
        };
        return wrap_permission(permission);
    }

    if kind == "mayhem" {
        if ctx.face.is_some_and(|face| {
            face.type_line
                .to_ascii_lowercase()
                .split(|c: char| !c.is_ascii_alphabetic())
                .any(|tok| tok == "land")
        }) {
            if !lifecycle["cost_text"].is_null() || !lifecycle["mana_cost"].is_null() {
                return Err(LoweringError::native("land Mayhem cannot carry a spell price"));
            }
            return Ok(Some(AbilityKind::StaticActionPermission {
                permission: StaticActionPermission::MayhemOwnLand,
            }));
        }
        let mana = match (&lifecycle["cost_text"], &lifecycle["mana_cost"]) {
            (Value::Null, Value::Null) => None,
            (cost_val, mana_val) => {
                let cost_text = exact_str(cost_val, &label)?;
                let parsed = checked_mana_vector(mana_val, true, &label)?;
                require_matching_ordinary_cost_text(cost_text, parsed, &label)?;
                Some(parsed)
            }
        };
        return wrap_permission(CastPermission::Mayhem { mana });
    }

    let cost_text = exact_str(&lifecycle["cost_text"], &label)?;
    let mana = checked_mana_vector(&lifecycle["mana_cost"], true, &label)?;
    require_matching_ordinary_cost_text(cost_text, mana, &label)?;
    let permission = match kind {
        "foretell" => CastPermission::Foretell { mana },
        "plot" => CastPermission::Plot { mana },
        "madness" => CastPermission::Madness { mana },
        "warp" => CastPermission::Warp { mana },
        "sneak" => CastPermission::Sneak { mana },
        "web-slinging" => {
            let printed = format!("Web-slinging {cost_text}");
            let reminder = format!(
                "{printed} (You may cast this spell for {cost_text} if you also return a tapped creature you control to its owner's hand.)"
            );
            if oracle_line != printed && oracle_line != reminder {
                return Err(LoweringError::native("Web-slinging source line mismatch"));
            }
            CastPermission::AlternateCostWithObjectCost {
                mana,
                condition: AlternativeCastCondition::Always,
                object_cost: SelectedCost {
                    operation: SelectedOperation::ReturnToOwnerHand,
                    access: PayerAccess::ControlledBattlefield,
                    source_relation: SourceRelation::Eligible,
                    count: 1,
                    predicate: Some(ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::Any,
                        types_all: vec![CardType::Creature],
                        tapped: Some(true),
                        ..ObjectPredicate::default()
                    }),
                },
            }
        }
        "buyback" => CastPermission::Buyback {
            mana,
            additional_costs: Vec::new(),
        },
        "dash" => CastPermission::Dash { mana },
        "blitz" => CastPermission::Blitz { mana },
        _ => return Ok(None),
    };
    wrap_permission(permission)
}

pub(super) fn lower_buyback_additional_cost(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<(BuybackAdditionalCost, &'static str)> {
    let label = "Native Buyback additional_cost";
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an object")))?;
    let kind = exact_str(
        map.get("kind")
            .ok_or_else(|| LoweringError::native(format!("{label} missing required key `kind`")))?,
        &format!("{label}.kind"),
    )?;
    match kind {
        "fixed_life_payment" => {
            if !has_exact_keys(map, &["schema_version", "kind", "amount"]) {
                return Err(LoweringError::native(format!(
                    "{label} fixed_life_payment requires closed keys"
                )));
            }
            if exact_u32(&map["schema_version"], &format!("{label}.schema_version"))? != 1 {
                return Err(LoweringError::native(format!(
                    "{label} fixed_life_payment requires schema_version 1"
                )));
            }
            let amount = exact_u32(&map["amount"], &format!("{label}.amount"))?;
            if amount == 0 {
                return Err(LoweringError::native(format!(
                    "{label} fixed_life_payment.amount must be >= 1"
                )));
            }
            Ok((
                BuybackAdditionalCost::LifePayment { amount },
                FIXED_LIFE_PAYMENT_CAPABILITY,
            ))
        }
        "random_discard" => {
            if !has_exact_keys(map, &["schema_version", "kind", "count"]) {
                return Err(LoweringError::native(format!(
                    "{label} random_discard requires closed keys"
                )));
            }
            if exact_u32(&map["schema_version"], &format!("{label}.schema_version"))? != 1 {
                return Err(LoweringError::native(format!(
                    "{label} random_discard requires schema_version 1"
                )));
            }
            let count = exact_u16(&map["count"], &format!("{label}.count"))?;
            if count == 0 {
                return Err(LoweringError::native(format!(
                    "{label} random_discard.count must be >= 1"
                )));
            }
            Ok((
                BuybackAdditionalCost::RandomDiscard { count },
                BUYBACK_RANDOM_DISCARD_CAPABILITY,
            ))
        }
        "zone_change" => {
            if !has_exact_keys(
                map,
                &[
                    "schema_version",
                    "kind",
                    "operation",
                    "choice_field",
                    "count",
                    "predicate",
                ],
            ) {
                return Err(LoweringError::native(format!(
                    "{label} zone_change requires closed keys"
                )));
            }
            if exact_u32(&map["schema_version"], &format!("{label}.schema_version"))? != 1 {
                return Err(LoweringError::native(format!(
                    "{label} zone_change requires schema_version 1"
                )));
            }
            let operation = exact_str(&map["operation"], &format!("{label}.operation"))?;
            let choice_field = exact_str(&map["choice_field"], &format!("{label}.choice_field"))?;
            let count = exact_u16(&map["count"], &format!("{label}.count"))?;
            if count == 0 {
                return Err(LoweringError::native(format!(
                    "{label} zone_change.count must be >= 1"
                )));
            }
            let raw_pred = map["predicate"]
                .as_object()
                .ok_or_else(|| LoweringError::native(format!("{label}.predicate must be an object")))?;
            match (operation, choice_field) {
                ("sacrifice_one", "sacrifice_cards") => {
                    let zones = raw_pred
                        .get("zones")
                        .and_then(Value::as_array)
                        .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("battlefield"));
                    let controller = raw_pred.get("controller").and_then(Value::as_str);
                    let known = raw_pred.get("known_to_actor").and_then(Value::as_bool);
                    if zones.is_none() || controller != Some("$actor") || known != Some(true) {
                        return Err(LoweringError::native(format!(
                            "{label} sacrifice requires controlled permanents on the battlefield"
                        )));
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
                    Ok((
                        BuybackAdditionalCost::Selected { term },
                        BUYBACK_SACRIFICE_CAPABILITY,
                    ))
                }
                ("discard_one", "discard_cards") => {
                    let zones = raw_pred
                        .get("zones")
                        .and_then(Value::as_array)
                        .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("hand"));
                    let owner = raw_pred.get("owner").and_then(Value::as_str);
                    let known = raw_pred.get("known_to_actor").and_then(Value::as_bool);
                    if zones.is_none() || owner != Some("$actor") || known != Some(true) {
                        return Err(LoweringError::native(format!(
                            "{label} discard requires cards in the payer's hand"
                        )));
                    }
                    let is_default = other_query_fields_are_default(
                        raw_pred,
                        &["zones", "owner", "known_to_actor"],
                    );
                    let predicate = if is_default {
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
                    Ok((
                        BuybackAdditionalCost::Selected { term },
                        RETRACE_DISCARD_CAPABILITY,
                    ))
                }
                _ => Err(LoweringError::native(format!(
                    "{label} unsupported zone_change operation/choice_field ({operation:?}, {choice_field:?})"
                ))),
            }
        }
        other => Err(LoweringError::native(format!(
            "{label} unsupported kind {other:?}"
        ))),
    }
}

pub(super) fn lower_buyback_nonmana_lifecycle(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    _raw: &Map<String, Value>,
    lifecycle: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    let label = "Native Buyback";
    let expected_keys: &[&str] = &[
        "schema_version",
        "ability_id",
        "line_index",
        "oracle_line",
        "kind",
        "cost_text",
        "mana_cost",
        "counter_count",
        "exile_count",
        "additional_costs",
    ];
    if !has_exact_keys(lifecycle, expected_keys) {
        return Err(LoweringError::native(
            "Native nonmana Buyback requires closed schema_version 5 lifecycle fields",
        ));
    }
    if !lifecycle["counter_count"].is_null() || !lifecycle["exile_count"].is_null() {
        return Err(LoweringError::native(
            "Native nonmana Buyback cannot carry counter_count or exile_count",
        ));
    }
    let cost_text = exact_str(&lifecycle["cost_text"], label)?;
    if cost_text.trim().is_empty() {
        return Err(LoweringError::native(
            "Native nonmana Buyback requires non-empty cost_text",
        ));
    }
    let mana = checked_mana_vector(&lifecycle["mana_cost"], true, label)?;
    let raw_costs = lifecycle["additional_costs"].as_array().ok_or_else(|| {
        LoweringError::native("Native nonmana Buyback additional_costs must be an array")
    })?;
    if raw_costs.is_empty() {
        return Err(LoweringError::native(
            "Native nonmana Buyback requires at least one additional cost",
        ));
    }

    let mut additional_costs = Vec::with_capacity(raw_costs.len());
    let mut required_caps = vec![
        FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
        FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID,
        BUYBACK_NONMANA_CAPABILITY,
    ];
    for entry in raw_costs {
        let (cost, cap) = lower_buyback_additional_cost(entry, ctx.schema_version)?;
        cost.validate().map_err(LoweringError::native)?;
        if !required_caps.contains(&cap) {
            required_caps.push(cap);
        }
        additional_costs.push(cost);
    }

    let Some(checked) = closed_carrier(
        ability,
        &[FIXED_CAST_LIFECYCLE_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &required_caps,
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
            "lifecycle",
        ],
        FIXED_CAST_LIFECYCLE_HANDLER_ID,
        "cast.cost",
        label,
    )?;
    let (line, oracle_line) = validate_ab_line(lifecycle, label)?;
    verify_front_source_line(ctx, ability, line, oracle_line, label)?;

    wrap_permission(CastPermission::Buyback {
        mana,
        additional_costs,
    })
}

