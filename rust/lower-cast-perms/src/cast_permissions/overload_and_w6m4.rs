//! Overload/Cleave paired-slot SHA-256 verification and W6M4Spec-CastCost strict parsers.

use super::*;

// ---------------------------------------------------------------------------
// Overload paired-slot SHA-256 verification (preserved intact)
// ---------------------------------------------------------------------------

pub(super) fn is_lower_hex_64(value: &str) -> bool {
    value.len() == 64
        && value
            .bytes()
            .all(|byte| byte.is_ascii_digit() || matches!(byte, b'a'..=b'f'))
}

pub(super) fn write_canonical_json(value: &Value, out: &mut String) -> LoweringResult<()> {
    match value {
        Value::Null => out.push_str("null"),
        Value::Bool(flag) => out.push_str(if *flag { "true" } else { "false" }),
        Value::Number(num) => out.push_str(&num.to_string()),
        Value::String(text) => {
            let encoded = serde_json::to_string(text).map_err(|err| {
                LoweringError::native(format!("canonical JSON string error: {err}"))
            })?;
            out.push_str(&encoded);
        }
        Value::Array(items) => {
            out.push('[');
            for (idx, item) in items.iter().enumerate() {
                if idx > 0 {
                    out.push(',');
                }
                write_canonical_json(item, out)?;
            }
            out.push(']');
        }
        Value::Object(map) => {
            let mut keys: Vec<&String> = map.keys().collect();
            keys.sort();
            out.push('{');
            for (idx, key) in keys.iter().enumerate() {
                if idx > 0 {
                    out.push(',');
                }
                let encoded_key = serde_json::to_string(key).map_err(|err| {
                    LoweringError::native(format!("canonical JSON key error: {err}"))
                })?;
                out.push_str(&encoded_key);
                out.push(':');
                write_canonical_json(&map[*key], out)?;
            }
            out.push('}');
        }
    }
    Ok(())
}

pub fn overload_body_fingerprint(
    effects: &[Value],
    target_schema: Option<&Value>,
) -> LoweringResult<String> {
    let mut payload = Map::new();
    payload.insert("effects".to_string(), Value::Array(effects.to_vec()));
    payload.insert(
        "target_schema".to_string(),
        target_schema.cloned().unwrap_or(Value::Null),
    );
    let mut canonical = String::new();
    write_canonical_json(&Value::Object(payload), &mut canonical)?;
    let mut hex = String::with_capacity(64);
    for byte in sha256(canonical.as_bytes()).as_ref() {
        let _ = write!(&mut hex, "{byte:02x}");
    }
    Ok(hex)
}

/// Verify the shared Overload price envelope and both actual authored spell bodies.
pub fn overload_price(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<ManaCost>> {
    let Some(raw) = ability.cost_schema.as_ref().and_then(Value::as_object) else {
        return Ok(None);
    };
    if ctx.schema_version < 5 || !raw.contains_key("overload") {
        return Ok(None);
    }
    let face = ctx.face.ok_or_else(|| {
        LoweringError::native("Overload needs its exact fixed single-face price envelope")
    })?;
    if !has_exact_keys(raw, &["overload"])
        || face.face_id != "front"
        || ctx.record.layout != "normal"
        || !ctx.record.faces.is_empty()
    {
        return Err(LoweringError::native(
            "Overload needs its exact fixed single-face price envelope",
        ));
    }
    let proof = raw["overload"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Overload declaration fields are closed"))?;
    if !has_exact_keys(
        proof,
        &[
            "schema_version",
            "instance_id",
            "requirements",
            "normal_fingerprint",
            "overloaded_fingerprint",
        ],
    ) || !is_version_one(&proof["schema_version"])
    {
        return Err(LoweringError::native(
            "Overload declaration fields are closed",
        ));
    }
    let instance_id = exact_str(&proof["instance_id"], "Overload instance_id")?;
    let normal_fp = exact_str(&proof["normal_fingerprint"], "Overload normal_fingerprint")?;
    let overloaded_fp = exact_str(
        &proof["overloaded_fingerprint"],
        "Overload overloaded_fingerprint",
    )?;
    if !is_valid_instance_id(instance_id)
        || !is_lower_hex_64(normal_fp)
        || !is_lower_hex_64(overloaded_fp)
        || normal_fp == overloaded_fp
    {
        return Err(LoweringError::native(
            "A paid text variant requires a fixed price and two distinct correlated spell bodies",
        ));
    }
    let mana = checked_mana_vector(&proof["requirements"], true, "Overload")?;

    let normal_id = format!("spell:{}", face.face_id);
    let alternate_id = format!("{normal_id}:overload");
    let mut normal: Option<&AbilityIR> = None;
    let mut alternate: Option<&AbilityIR> = None;
    for candidate in &ctx.program.abilities {
        if !ctx.is_current_face(candidate) {
            continue;
        }
        if candidate.ability_id == normal_id {
            normal = Some(candidate);
        } else if candidate.ability_id == alternate_id {
            alternate = Some(candidate);
        }
    }
    let (Some(normal), Some(alternate)) = (normal, alternate) else {
        return Err(LoweringError::native(
            "Overload lost its exact normal or alternate spell source slot",
        ));
    };
    if ability.ability_id != normal_id && ability.ability_id != alternate_id {
        return Err(LoweringError::native(
            "Overload lost its exact normal or alternate spell source slot",
        ));
    }
    for candidate in [normal, alternate] {
        let expected_key = format!("{}:{}", ctx.record.oracle_id, candidate.ability_id);
        if candidate.key != expected_key
            || candidate.cost_schema.as_ref() != ability.cost_schema.as_ref()
            || candidate.event != "resolve"
            || candidate.active_zone != "stack"
            || candidate.destination.as_deref() != Some("graveyard")
            || !candidate.handlers.is_empty()
            || candidate.effects.is_empty()
            || candidate.trust_level != "trusted"
            || candidate.requires_arbiter
            || !candidate.has_capability(OVERLOAD_CAPABILITY)
        {
            return Err(LoweringError::native(
                "Overload source slots have different authored price or scope",
            ));
        }
    }

    let normal_targets_ok = normal
        .target_schema
        .as_ref()
        .and_then(Value::as_object)
        .is_some_and(|obj| !obj.contains_key("modes"));
    if !normal_targets_ok
        || alternate.target_schema.is_some()
        || overload_body_fingerprint(&normal.effects, normal.target_schema.as_ref())? != normal_fp
        || overload_body_fingerprint(&alternate.effects, alternate.target_schema.as_ref())?
            != overloaded_fp
    {
        return Err(LoweringError::native(
            "Overload requires exact targeted and untargeted native bodies",
        ));
    }
    Ok(Some(mana))
}

/// Return the verified Overload alternate mana cost for an `:overload` spell slot.
pub fn overload_mana(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<ManaCost>> {
    if !ability.ability_id.ends_with(":overload") {
        return Ok(None);
    }
    overload_price(ctx, ability)
}

/// Verify the shared Cleave price envelope and both actual authored spell bodies.
pub fn cleave_price(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<ManaCost>> {
    let Some(raw) = ability.cost_schema.as_ref().and_then(Value::as_object) else {
        return Ok(None);
    };
    if ctx.schema_version < 6 || !raw.contains_key("cleave") {
        return Ok(None);
    }
    let face = ctx.face.ok_or_else(|| {
        LoweringError::native("Cleave needs its exact fixed single-face price envelope")
    })?;
    if !has_exact_keys(raw, &["cleave"])
        || face.face_id != "front"
        || ctx.record.layout != "normal"
        || !ctx.record.faces.is_empty()
    {
        return Err(LoweringError::native(
            "Cleave needs its exact fixed single-face price envelope",
        ));
    }
    let proof = raw["cleave"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Cleave declaration fields are closed"))?;
    if !has_exact_keys(
        proof,
        &[
            "schema_version",
            "instance_id",
            "requirements",
            "normal_fingerprint",
            "cleaved_fingerprint",
        ],
    ) || !is_version_one(&proof["schema_version"])
    {
        return Err(LoweringError::native(
            "Cleave declaration fields are closed",
        ));
    }
    let instance_id = exact_str(&proof["instance_id"], "Cleave instance_id")?;
    let normal_fp = exact_str(&proof["normal_fingerprint"], "Cleave normal_fingerprint")?;
    let cleaved_fp = exact_str(&proof["cleaved_fingerprint"], "Cleave cleaved_fingerprint")?;
    if !is_valid_instance_id(instance_id)
        || !is_lower_hex_64(normal_fp)
        || !is_lower_hex_64(cleaved_fp)
        || normal_fp == cleaved_fp
    {
        return Err(LoweringError::native(
            "A paid text variant requires a fixed price and two distinct correlated spell bodies",
        ));
    }
    let mana = checked_mana_vector(&proof["requirements"], true, "Cleave")?;

    let normal_id = format!("spell:{}", face.face_id);
    let alternate_id = format!("{normal_id}:cleave");
    let mut normal: Option<&AbilityIR> = None;
    let mut alternate: Option<&AbilityIR> = None;
    for candidate in &ctx.program.abilities {
        if !ctx.is_current_face(candidate) {
            continue;
        }
        if candidate.ability_id == normal_id {
            normal = Some(candidate);
        } else if candidate.ability_id == alternate_id {
            alternate = Some(candidate);
        }
    }
    let (Some(normal), Some(alternate)) = (normal, alternate) else {
        return Err(LoweringError::native(
            "Cleave lost its exact normal or alternate spell source slot",
        ));
    };
    if ability.ability_id != normal_id && ability.ability_id != alternate_id {
        return Err(LoweringError::native(
            "Cleave lost its exact normal or alternate spell source slot",
        ));
    }
    for candidate in [normal, alternate] {
        let expected_key = format!("{}:{}", ctx.record.oracle_id, candidate.ability_id);
        if candidate.key != expected_key
            || candidate.cost_schema.as_ref() != ability.cost_schema.as_ref()
            || candidate.event != "resolve"
            || candidate.active_zone != "stack"
            || candidate.destination.as_deref() != Some("graveyard")
            || !candidate.handlers.is_empty()
            || candidate.effects.is_empty()
            || candidate.trust_level != "trusted"
            || candidate.requires_arbiter
            || !candidate.has_capability(CLEAVE_CAPABILITY)
        {
            return Err(LoweringError::native(
                "Cleave source slots have different authored price or scope",
            ));
        }
    }

    let is_non_modal = |cand: &AbilityIR| {
        cand.target_schema
            .as_ref()
            .and_then(Value::as_object)
            .is_none_or(|obj| !obj.contains_key("modes"))
    };
    if !is_non_modal(normal)
        || !is_non_modal(alternate)
        || normal.target_schema.is_some() != alternate.target_schema.is_some()
        || overload_body_fingerprint(&normal.effects, normal.target_schema.as_ref())? != normal_fp
        || overload_body_fingerprint(&alternate.effects, alternate.target_schema.as_ref())?
            != cleaved_fp
    {
        return Err(LoweringError::native(
            "Cleave requires two correlated non-modal native bodies with matching targetedness",
        ));
    }
    Ok(Some(mana))
}

/// Return the verified Cleave alternate mana cost for a `:cleave` spell slot.
pub fn cleave_mana(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<ManaCost>> {
    if !ability.ability_id.ends_with(":cleave") {
        return Ok(None);
    }
    cleave_price(ctx, ability)
}

// ---------------------------------------------------------------------------
// W6M4Spec-CastCost strict typed parsers for v6 CastPermission variants
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq)]
pub(super) struct ParsedDisturbSpec {
    pub(super) front_face: String,
    pub(super) back_face: String,
    pub(super) instance_id: String,
    pub(super) mana: ManaCost,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) struct ParsedImpendingSpec {
    pub(super) mana: ManaCost,
    pub(super) time_counters: u16,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub(super) struct ParsedEvokeHandExileSpec {
    #[cfg_attr(not(test), allow(dead_code))]
    pub(super) ability_id: String,
    pub(super) color: ManaColor,
    #[cfg_attr(not(test), allow(dead_code))]
    pub(super) line_index: u64,
    #[cfg_attr(not(test), allow(dead_code))]
    pub(super) source_line_hash: String,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub(super) struct ParsedSourceOnceOwnTurnSpec {
    pub(super) origins: Vec<SourceCastOrigin>,
    pub(super) predicates_any: Vec<ObjectPredicate>,
    pub(super) without_mana_cost: bool,
}

pub(super) fn parse_disturb_spec(ability: &AbilityIR) -> LoweringResult<ParsedDisturbSpec> {
    let checked = closed_carrier(
        ability,
        &[DISTURB_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &[DISTURB_CAPABILITY_ID],
    )?
    .ok_or_else(|| LoweringError::native("Native Disturb requires a closed carrier"))?;
    validate_complete_card_carrier(
        checked,
        &[
            "disturb",
            "event",
            "handler_id",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "schema_version",
        ],
        DISTURB_HANDLER_ID,
        "cast.cost",
        "Native Disturb",
    )?;
    let disturb = checked["disturb"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Native Disturb payload must be an object"))?;
    if !has_exact_keys(
        disturb,
        &[
            "back_face",
            "front_face",
            "instance_id",
            "requirements",
            "schema_version",
        ],
    ) || !is_version_one(&disturb["schema_version"])
    {
        return Err(LoweringError::native(
            "Native Disturb requires a closed v1 disturb payload",
        ));
    }
    let front_face = exact_str(&disturb["front_face"], "Native Disturb front_face")?;
    let back_face = exact_str(&disturb["back_face"], "Native Disturb back_face")?;
    if front_face.is_empty()
        || front_face.trim() != front_face
        || back_face.is_empty()
        || back_face.trim() != back_face
        || front_face == back_face
    {
        return Err(LoweringError::native(
            "Native Disturb requires distinct non-empty trimmed front_face and back_face names",
        ));
    }
    let instance_id = exact_str(&disturb["instance_id"], "Native Disturb instance_id")?;
    if !is_valid_instance_id(instance_id) {
        return Err(LoweringError::native(
            "Native Disturb instance_id is invalid",
        ));
    }
    let mana = checked_mana_vector(&disturb["requirements"], true, "Native Disturb")?;
    Ok(ParsedDisturbSpec {
        front_face: front_face.to_string(),
        back_face: back_face.to_string(),
        instance_id: instance_id.to_string(),
        mana,
    })
}

pub(super) fn parse_impending_spec(ability: &AbilityIR) -> LoweringResult<ParsedImpendingSpec> {
    let checked = closed_carrier(
        ability,
        &[IMPENDING_HANDLER_ID],
        Some("cast.cost"),
        Some("stack"),
        &[IMPENDING_CAPABILITY_ID],
    )?
    .ok_or_else(|| LoweringError::native("Native Impending requires a closed carrier"))?;
    validate_complete_card_carrier(
        checked,
        &[
            "event",
            "handler_id",
            "impending",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "schema_version",
        ],
        IMPENDING_HANDLER_ID,
        "cast.cost",
        "Native Impending",
    )?;
    let impending = checked["impending"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Native Impending payload must be an object"))?;
    if !has_exact_keys(impending, &["mana_cost", "schema_version", "time_counters"])
        || !is_version_one(&impending["schema_version"])
    {
        return Err(LoweringError::native(
            "Native Impending requires a closed v1 impending payload",
        ));
    }
    let mana_cost = exact_str(&impending["mana_cost"], "Native Impending mana_cost")?;
    if mana_cost.is_empty() || mana_cost.trim() != mana_cost {
        return Err(LoweringError::native(
            "Native Impending mana_cost must be a non-empty trimmed string",
        ));
    }
    let (mana, complex) = parse_printed_mana_cost(Some(mana_cost))?;
    if !complex.is_empty() {
        return Err(LoweringError::native(
            "Native Impending requires a fixed non-hybrid mana_cost",
        ));
    }
    let time_counters = exact_u16(&impending["time_counters"], "Native Impending time_counters")?;
    if time_counters == 0 {
        return Err(LoweringError::native(
            "Native Impending time_counters must be positive",
        ));
    }
    Ok(ParsedImpendingSpec {
        mana,
        time_counters,
    })
}

pub(super) fn verify_evoke_hand_exile_source(
    ctx: &LoweringContext<'_>, ability: &AbilityIR, spec: &ParsedEvokeHandExileSpec,
) -> LoweringResult<()> {
    let wrong_source = || LoweringError::native(
        "Native hand-exile Evoke price does not match its verified printed source line",
    );
    let line = spec.line_index.checked_add(1).ok_or_else(wrong_source)?;
    let index = usize::try_from(spec.line_index).map_err(|_| wrong_source())?;
    let printed = ctx.face.and_then(|face| face.oracle_text.lines().nth(index))
        .ok_or_else(wrong_source)?;
    verify_evoke_source_line(ctx, ability, line, printed)?;
    let mut hash = String::with_capacity(64);
    for byte in sha256(printed.as_bytes()).as_ref() {
        use std::fmt::Write;
        write!(&mut hash, "{byte:02x}").expect("writing to String is infallible");
    }
    let material = without_parenthetical_reminder(printed);
    let (keyword, price) = material.split_once(['—', '–', '-']).ok_or_else(wrong_source)?;
    let color = match spec.color {
        ManaColor::White => "white",
        ManaColor::Blue => "blue",
        ManaColor::Black => "black",
        ManaColor::Red => "red",
        ManaColor::Green => "green",
        ManaColor::Colorless => return Err(wrong_source()),
    };
    let price = price.split_whitespace().collect::<Vec<_>>().join(" ");
    if hash != spec.source_line_hash || !keyword.trim().eq_ignore_ascii_case("evoke")
        || !price.trim_end_matches('.').eq_ignore_ascii_case(&format!("Exile a {color} card from your hand"))
    {
        return Err(wrong_source());
    }
    Ok(())
}

pub(super) fn parse_evoke_hand_exile_spec(ability: &AbilityIR) -> LoweringResult<ParsedEvokeHandExileSpec> {
    let checked = closed_carrier(
        ability,
        &[EVOKE_HAND_EXILE_HANDLER_ID],
        Some("cast.cost"),
        Some("stack"),
        &[
            ESCAPE_EXILE_CAPABILITY,
            EVOKE_HAND_EXILE_CAPABILITY_ID,
            EVOKE_CAPABILITY_ID,
        ],
    )?
    .ok_or_else(|| LoweringError::native("Native hand-exile Evoke requires a closed carrier"))?;
    validate_complete_card_carrier(
        checked,
        &[
            "event",
            "evoke",
            "handler_id",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "schema_version",
        ],
        EVOKE_HAND_EXILE_HANDLER_ID,
        "cast.cost",
        "Native hand-exile Evoke",
    )?;
    let evoke = checked["evoke"].as_object().ok_or_else(|| {
        LoweringError::native("Native hand-exile Evoke payload must be an object")
    })?;
    if !has_exact_keys(
        evoke,
        &[
            "ability_id",
            "color",
            "line_index",
            "schema_version",
            "source_line_hash",
        ],
    ) || !is_version_one(&evoke["schema_version"])
    {
        return Err(LoweringError::native(
            "Native hand-exile Evoke requires a closed v1 evoke payload",
        ));
    }
    let line_index = exact_u64(&evoke["line_index"], "Native hand-exile Evoke line_index")?;
    let line = line_index
        .checked_add(1)
        .ok_or_else(|| LoweringError::native("Native hand-exile Evoke line_index overflow"))?;
    let ability_id = exact_str(&evoke["ability_id"], "Native hand-exile Evoke ability_id")?;
    if ability_id != format!("ab{line}") {
        return Err(LoweringError::native(
            "Native hand-exile Evoke ability_id does not match line_index",
        ));
    }
    let color = match exact_str(&evoke["color"], "Native hand-exile Evoke color")? {
        "W" => ManaColor::White,
        "U" => ManaColor::Blue,
        "B" => ManaColor::Black,
        "R" => ManaColor::Red,
        "G" => ManaColor::Green,
        other => {
            return Err(LoweringError::native(format!(
                "Native hand-exile Evoke color {other:?} is outside W/U/B/R/G"
            )));
        }
    };
    let source_line_hash = exact_str(
        &evoke["source_line_hash"],
        "Native hand-exile Evoke source_line_hash",
    )?;
    if source_line_hash.len() != 64
        || !source_line_hash
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
    {
        return Err(LoweringError::native(
            "Native hand-exile Evoke source_line_hash must be a 64-char lowercase sha256 hex digest",
        ));
    }
    Ok(ParsedEvokeHandExileSpec {
        ability_id: ability_id.to_string(),
        color,
        line_index,
        source_line_hash: source_line_hash.to_string(),
    })
}

pub(super) fn parse_source_once_own_turn_spec(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<ParsedSourceOnceOwnTurnSpec> {
    let checked = closed_carrier(
        ability,
        &[SOURCE_ONCE_OWN_TURN_HANDLER_ID],
        Some("cast.cost"),
        Some("battlefield"),
        &[SOURCE_ONCE_PER_TURN_CAPABILITY_ID],
    )?
    .ok_or_else(|| {
        LoweringError::native("Native once-own-turn cast grant requires a closed carrier")
    })?;
    validate_complete_card_carrier(
        checked,
        &[
            "event",
            "grant",
            "handler_id",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "schema_version",
        ],
        SOURCE_ONCE_OWN_TURN_HANDLER_ID,
        "cast.cost",
        "Native once-own-turn cast grant",
    )?;
    let grant = checked["grant"].as_object().ok_or_else(|| {
        LoweringError::native("Native once-own-turn cast grant payload must be an object")
    })?;
    if !has_exact_keys(
        grant,
        &[
            "origins",
            "predicates_any",
            "schema_version",
            "without_mana_cost",
        ],
    ) || !is_version_one(&grant["schema_version"])
    {
        return Err(LoweringError::native(
            "Native once-own-turn cast grant requires a closed v1 grant payload",
        ));
    }
    let raw_origins = grant["origins"].as_array().ok_or_else(|| {
        LoweringError::native("Native once-own-turn cast grant origins must be an array")
    })?;
    if raw_origins.is_empty() {
        return Err(LoweringError::native(
            "Native once-own-turn cast grant origins must be non-empty",
        ));
    }
    let mut origins = Vec::with_capacity(raw_origins.len());
    for raw_origin in raw_origins {
        let origin = match exact_str(raw_origin, "Native once-own-turn cast grant origin")? {
            "hand" => SourceCastOrigin::Hand,
            "library_top" => SourceCastOrigin::LibraryTop,
            "graveyard" => SourceCastOrigin::Graveyard,
            other => {
                return Err(LoweringError::native(format!(
                    "Native once-own-turn cast grant origin {other:?} is outside hand/library_top/graveyard"
                )));
            }
        };
        if origins.contains(&origin) {
            return Err(LoweringError::native(
                "Native once-own-turn cast grant origins must be unique",
            ));
        }
        origins.push(origin);
    }
    let raw_predicates = grant["predicates_any"].as_array().ok_or_else(|| {
        LoweringError::native("Native once-own-turn cast grant predicates_any must be an array")
    })?;
    if raw_predicates.is_empty() {
        return Err(LoweringError::native(
            "Native once-own-turn cast grant predicates_any must be non-empty",
        ));
    }
    let predicate_zones: Vec<Zone> = origins
        .iter()
        .map(|origin| match origin {
            SourceCastOrigin::Hand => Zone::Hand,
            SourceCastOrigin::LibraryTop => Zone::Library,
            SourceCastOrigin::Graveyard => Zone::Graveyard,
        })
        .collect();
    let mut predicates_any = Vec::with_capacity(raw_predicates.len());
    for raw_predicate in raw_predicates {
        predicates_any.push(lower_object_predicate(
            raw_predicate,
            &predicate_zones,
            ControllerRelation::Any,
            false,
            ctx.schema_version,
            true,
            false,
        )?);
    }
    let without_mana_cost = exact_bool(
        &grant["without_mana_cost"],
        "Native once-own-turn cast grant without_mana_cost",
    )?;
    Ok(ParsedSourceOnceOwnTurnSpec {
        origins,
        predicates_any,
        without_mana_cost,
    })
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub(super) struct ParsedBattlefieldAltCostGrantSpec {
    pub(super) mana: ManaCost,
    pub(super) origin: BattlefieldGrantOrigin,
    pub(super) predicate: ObjectPredicate,
    pub(super) without_mana_cost: bool,
    pub(super) turn_limited_scope: Option<BattlefieldGrantTurnLimitedScope>,
}

pub(super) fn parse_fixed_battlefield_grant_spec(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<ParsedBattlefieldAltCostGrantSpec> {
    let checked = closed_carrier(
        ability,
        &[FIXED_BATTLEFIELD_GRANT_HANDLER_ID],
        Some("cast.cost"),
        Some("battlefield"),
        &[],
    )?
    .ok_or_else(|| {
        LoweringError::native(
            "Native battlefield alternative-cost grant requires a closed carrier",
        )
    })?;
    validate_complete_card_carrier(
        checked,
        &[
            "event",
            "grant",
            "handler_id",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "schema_version",
        ],
        FIXED_BATTLEFIELD_GRANT_HANDLER_ID,
        "cast.cost",
        "Native battlefield alternative-cost grant",
    )?;
    let grant = checked["grant"].as_object().ok_or_else(|| {
        LoweringError::native(
            "Native battlefield alternative-cost grant payload must be an object",
        )
    })?;
    let grant_schema = exact_u64(
        &grant["schema_version"],
        "Native battlefield alternative-cost grant schema_version",
    )?;
    let turn_limited_scope = match grant_schema {
        1 => {
            if !has_exact_keys(
                grant,
                &[
                    "mana",
                    "origin",
                    "predicate",
                    "schema_version",
                    "without_mana_cost",
                ],
            ) {
                return Err(LoweringError::native(
                    "Native battlefield alternative-cost grant v1 requires a closed grant payload",
                ));
            }
            if !has_capability(ability, FIXED_BATTLEFIELD_GRANT_CAPABILITY_ID) {
                return Err(LoweringError::native(
                    "Native battlefield alternative-cost grant v1 lacks fixed_battlefield_grant capability",
                ));
            }
            None
        }
        2 => {
            if !has_exact_keys(
                grant,
                &[
                    "mana",
                    "origin",
                    "predicate",
                    "schema_version",
                    "turn_limited_scope",
                    "without_mana_cost",
                ],
            ) {
                return Err(LoweringError::native(
                    "Native battlefield alternative-cost grant v2 requires a closed grant payload",
                ));
            }
            if !has_capability(ability, TURN_LIMITED_BATTLEFIELD_GRANT_CAPABILITY_ID) {
                return Err(LoweringError::native(
                    "Native battlefield alternative-cost grant v2 lacks turn_limited_battlefield_grant capability",
                ));
            }
            let scope = match exact_str(
                &grant["turn_limited_scope"],
                "Native battlefield alternative-cost grant turn_limited_scope",
            )? {
                "own_turn_hand_life" => BattlefieldGrantTurnLimitedScope::OwnTurnHandLife,
                "own_turn_enchantment_life" => {
                    BattlefieldGrantTurnLimitedScope::OwnTurnEnchantmentLife
                }
                "exiled_creature" => BattlefieldGrantTurnLimitedScope::ExiledCreature,
                "exiled_spell" => BattlefieldGrantTurnLimitedScope::ExiledSpell,
                "nonowned_mana_value_three" => {
                    BattlefieldGrantTurnLimitedScope::NonownedManaValueThree
                }
                "time_counter_limit" => BattlefieldGrantTurnLimitedScope::TimeCounterLimit,
                "colorless_from_hand" => BattlefieldGrantTurnLimitedScope::ColorlessFromHand,
                other => {
                    return Err(LoweringError::native(format!(
                        "Native battlefield alternative-cost grant turn_limited_scope {other:?} is outside the closed family"
                    )));
                }
            };
            Some(scope)
        }
        other => {
            return Err(LoweringError::native(format!(
                "Native battlefield alternative-cost grant schema_version {other} is outside 1/2"
            )));
        }
    };
    let origin = match exact_str(
        &grant["origin"],
        "Native battlefield alternative-cost grant origin",
    )? {
        "any" => BattlefieldGrantOrigin::Any,
        "hand" => BattlefieldGrantOrigin::Hand,
        "exile" => BattlefieldGrantOrigin::Exile,
        other => {
            return Err(LoweringError::native(format!(
                "Native battlefield alternative-cost grant origin {other:?} is outside any/hand/exile"
            )));
        }
    };
    let mana = checked_mana_vector(
        &grant["mana"],
        true,
        "Native battlefield alternative-cost grant",
    )?;
    let without_mana_cost = exact_bool(
        &grant["without_mana_cost"],
        "Native battlefield alternative-cost grant without_mana_cost",
    )?;
    if without_mana_cost && mana != ZERO_MANA {
        return Err(LoweringError::native(
            "Native battlefield alternative-cost grant cannot combine without_mana_cost with nonzero mana",
        ));
    }
    let predicate_zones: &[Zone] = match origin {
        BattlefieldGrantOrigin::Hand => &[Zone::Hand],
        BattlefieldGrantOrigin::Exile => &[Zone::Exile],
        BattlefieldGrantOrigin::Any => &[
            Zone::Hand,
            Zone::Library,
            Zone::Graveyard,
            Zone::Exile,
            Zone::Command,
        ],
    };
    let predicate = lower_object_predicate(
        &grant["predicate"],
        predicate_zones,
        ControllerRelation::Any,
        false,
        ctx.schema_version,
        true,
        false,
    )?;
    Ok(ParsedBattlefieldAltCostGrantSpec {
        mana,
        origin,
        predicate,
        without_mana_cost,
        turn_limited_scope,
    })
}

