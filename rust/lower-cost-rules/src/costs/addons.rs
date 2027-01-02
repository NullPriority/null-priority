use super::*;

// ---------------------------------------------------------------------------
// Kicker, Multikicker, Kicked-entry, and Escape lifecycle cost carriers
// ---------------------------------------------------------------------------

/// Validate one attached-to-the-card ordinary fixed-mana kicker carrier.
pub fn ordinary_kicker(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<ManaCost>> {
    if ctx.schema_version < 4 || ability.event != "cast.cost" || ability.active_zone != "all" {
        return Ok(None);
    }
    let Some(descriptor) = closed_carrier(
        ability,
        &[KICKER_COST_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &[KICKER_CAPABILITY_ID],
    )?
    else {
        return Ok(None);
    };
    validate_complete_card_carrier(
        descriptor,
        &[
            "handler_id",
            "schema_version",
            "event",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "kicker",
        ],
        KICKER_COST_HANDLER_ID,
        "cast.cost",
        "Native kicker",
    )?;
    let spec = descriptor["kicker"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Kicker descriptor must be an object"))?;
    if !has_exact_keys(
        spec,
        &[
            "schema_version",
            "ability_id",
            "line_index",
            "oracle_line",
            "cost_text",
            "mana_cost",
        ],
    ) {
        return Err(LoweringError::native(
            "fixed-mana Kicker descriptor has unexpected or missing fields",
        ));
    }
    if !is_version_one(&spec["schema_version"]) {
        return Err(LoweringError::native(
            "Native kicker requires schema_version 1",
        ));
    }
    validate_ab_line(spec, "Native kicker")?;
    let cost_text = exact_str(&spec["cost_text"], "Native kicker cost_text")?;
    let mana = checked_mana_vector(&spec["mana_cost"], false, "Native kicker")?;
    require_matching_ordinary_cost_text(cost_text, mana, "Native kicker")?;
    Ok(Some(mana))
}

pub fn fixed_life_kicker(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<u32>> {
    if ctx.schema_version < 6 || !ability.has_capability("casting.additional_cost.fixed_life_payment") {
        return Ok(None);
    }
    let Some(raw) = closed_carrier(ability, &[NONMANA_KICKER_HANDLER_ID],
        Some("cast.cost"), Some("all"),
        &["casting.kicker.fixed_nonmana", "casting.additional_cost.fixed_life_payment"],
    )? else { return Ok(None) };
    validate_complete_card_carrier(
        raw, &["handler_id", "schema_version", "event", REQUIRES_COMPLETE_CARD_PROGRAM_FIELD, "kicker"],
        NONMANA_KICKER_HANDLER_ID, "cast.cost", "Life kicker",
    )?;
    let spec = raw["kicker"].as_object().ok_or_else(|| LoweringError::native("missing life kicker operands"))?;
    if !has_exact_keys(spec, &["schema_version", "ability_id", "line_index", "oracle_line",
        "cost_text", "mana_cost", "additional_costs"])
        || !is_version_one(&spec["schema_version"])
        || checked_mana_vector(&spec["mana_cost"], true, "Life kicker")? != (ManaCost { generic: 0, colored: [0; 6] })
    {
        return Err(LoweringError::native("unrepresented life kicker descriptor"));
    }
    let (line, oracle_line) = validate_ab_line(spec, "Life kicker")?;
    let index = usize::try_from(line - 1).map_err(|_| LoweringError::native("invalid life kicker line"))?;
    let face = ctx.face.ok_or_else(|| LoweringError::native("life kicker lacks its source face"))?;
    let [additional] = spec["additional_costs"].as_array().map(Vec::as_slice).unwrap_or_default()
        else { return Err(LoweringError::native("life kicker requires one payment")) };
    let amount = exact_u32(&additional["amount"], "Life kicker amount")?;
    let printed_cost = format!("Pay {amount} life");
    if amount == 0 || amount > i32::MAX as u32
        || additional != &serde_json::json!({"kind":"fixed_life_payment", "amount":amount, "schema_version":1})
        || spec["cost_text"] != printed_cost.as_str()
        || face.oracle_text.lines().nth(index) != Some(oracle_line)
        || !oracle_line.strip_prefix(&format!("Kicker—{printed_cost}")).is_some_and(|rest| rest == "." || rest.starts_with(". ("))
    {
        return Err(LoweringError::native("life kicker does not match the exact printed payment"));
    }
    Ok(Some(amount))
}

pub(super) struct VerifiedAddon<'a> {
    instance_id: &'a str,
    addon: RepeatableAddon,
}

pub(super) fn verified_repeatable_addon<'a>(
    ctx: &LoweringContext<'_>,
    ability: &'a AbilityIR,
) -> LoweringResult<Option<VerifiedAddon<'a>>> {
    if ctx.schema_version < 6 || ability.event != "cast.cost" || ability.active_zone != "all" {
        return Ok(None);
    }
    let Some(descriptor) = closed_carrier(
        ability,
        &[MULTIKICKER_COST_HANDLER],
        Some("cast.cost"),
        Some("all"),
        &[MULTIKICKER_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    validate_complete_card_carrier(
        descriptor,
        &[
            "handler_id",
            "schema_version",
            "event",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "multikicker",
        ],
        MULTIKICKER_COST_HANDLER,
        "cast.cost",
        "Native multikicker",
    )?;
    let declared = descriptor["multikicker"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Multikicker descriptor must be an object"))?;
    if !has_exact_keys(declared, &["schema_version", "instance_id", "requirements"]) {
        return Err(LoweringError::native(
            "Repeated additional mana cost fields are malformed",
        ));
    }
    if !is_version_one(&declared["schema_version"]) {
        return Err(LoweringError::native(
            "Native multikicker requires schema_version 1",
        ));
    }
    let instance_id = exact_str(&declared["instance_id"], "Native multikicker instance_id")?;
    if !is_valid_instance_id(instance_id) {
        return Err(LoweringError::native(
            "Native multikicker instance_id is malformed",
        ));
    }
    let mana = checked_mana_vector(&declared["requirements"], false, "Native multikicker")?;
    Ok(Some(VerifiedAddon {
        instance_id,
        addon: RepeatableAddon {
            slot: CostSlotId(0),
            mana,
        },
    }))
}

/// Validate one attached fixed-mana Multikicker cast-cost carrier.
pub fn repeatable_addon(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<RepeatableAddon>> {
    Ok(verified_repeatable_addon(ctx, ability)?.map(|binding| binding.addon))
}

pub(super) fn verified_repeatable_addons(ctx: &LoweringContext<'_>) -> LoweringResult<Vec<RepeatableAddon>> {
    if ctx.schema_version < 6 {
        return Ok(Vec::new());
    }
    let mut addons = Vec::new();
    let mut seen_ids = BTreeSet::new();
    for source in &ctx.program.abilities {
        if !ctx.is_current_face(source) {
            continue;
        }
        let Some(binding) = verified_repeatable_addon(ctx, source)? else {
            continue;
        };
        if ctx.face.is_none() || ctx.record.layout != "normal" || !ctx.record.faces.is_empty() {
            return Err(LoweringError::native(
                "Native multikicker requires a single normal verified face",
            ));
        }
        if !seen_ids.insert(binding.instance_id) || !addons.is_empty() {
            return Err(LoweringError::native(
                "Native price admits at most one repeatable multikicker add-on",
            ));
        }
        addons.push(binding.addon);
    }
    Ok(addons)
}

pub struct VerifiedReplicate {
    pub addon: RepeatableAddon,
    pub spec: ReplicateCostSpec,
}

pub fn verified_replicate_addon(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<VerifiedReplicate>> {
    if ctx.schema_version < 6 || ability.event != "cast.cost" || ability.active_zone != "all" {
        return Ok(None);
    }
    let Some(descriptor) = closed_carrier(
        ability,
        &[additional::REPLICATE_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &[REPLICATE_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    let parsed = additional::parse_replicate_handler(ctx.schema_version, descriptor)?;
    if parsed.aura_spell == Some(true) {
        return Err(LoweringError::native(
            "Replicate handler with aura_spell=true is not yet admitted",
        ));
    }
    let is_nonzero = parsed.requirements.generic > 0
        || parsed.requirements.colored.iter().any(|&c| c > 0);
    if !is_nonzero {
        return Err(LoweringError::native(
            "Native replicate requires a nonzero mana cost",
        ));
    }
    let spec = ReplicateCostSpec {
        instance_id: parsed.instance_id,
        slot: CostSlotId(0),
    };
    spec.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(VerifiedReplicate {
        addon: RepeatableAddon {
            slot: CostSlotId(0),
            mana: parsed.requirements,
        },
        spec,
    }))
}

/// Validate one attached fixed-mana Replicate cast-cost carrier (CR 702.56).
pub fn replicate_addon(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<RepeatableAddon>> {
    Ok(verified_replicate_addon(ctx, ability)?.map(|binding| binding.addon))
}

pub(super) fn verified_repeatable_replicate(
    ctx: &LoweringContext<'_>,
) -> LoweringResult<Option<VerifiedReplicate>> {
    if ctx.schema_version < 6 {
        return Ok(None);
    }
    let mut found: Option<VerifiedReplicate> = None;
    for source in &ctx.program.abilities {
        if !ctx.is_current_face(source) {
            continue;
        }
        let Some(binding) = verified_replicate_addon(ctx, source)? else {
            continue;
        };
        if ctx.face.is_none() || ctx.record.layout != "normal" || !ctx.record.faces.is_empty() {
            return Err(LoweringError::native(
                "Native replicate requires a single normal verified face",
            ));
        }
        if found.is_some() {
            return Err(LoweringError::native(
                "Native price admits at most one replicate cast-cost carrier",
            ));
        }
        found = Some(binding);
    }
    Ok(found)
}

/// Verified fixed-mana Offspring (CR 702.175) or Squad (CR 702.157) binding.
pub struct VerifiedPaidEntryCopy {
    pub addon: RepeatableAddon,
    pub spec: PaidEntryCopyCostSpec,
}

/// Validate one attached fixed-mana `casting.additional.paid-entry-copy.v1` carrier.
pub fn paid_entry_copy_binding(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<VerifiedPaidEntryCopy>> {
    if ctx.schema_version < 6 || ability.event != "cast.cost" || ability.active_zone != "all" {
        return Ok(None);
    }
    let Some(descriptor) = closed_carrier(
        ability,
        &[crate::entry::paid_copy::PAID_ENTRY_COPY_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &[PAID_ENTRY_COPY_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    let parsed = crate::entry::paid_copy::parse_paid_entry_copy_handler(ctx.schema_version, descriptor)?;
    if parsed.exile_graveyard_per_payment.is_some() {
        return Err(LoweringError::native(
            "Paid entry copy v2 (exile_graveyard_per_payment) is not yet admitted",
        ));
    }
    let is_nonzero = parsed.requirements.generic > 0
        || parsed.requirements.colored.iter().any(|&c| c > 0);
    if !is_nonzero {
        return Err(LoweringError::native(
            "Native paid entry copy requires a nonzero mana cost",
        ));
    }
    let keyword = match parsed.keyword {
        crate::entry::paid_copy::PaidEntryCopyKeyword::Offspring => PaidEntryCopyKeyword::Offspring,
        crate::entry::paid_copy::PaidEntryCopyKeyword::Squad => PaidEntryCopyKeyword::Squad,
    };
    let spec = PaidEntryCopyCostSpec {
        instance_id: parsed.instance_id,
        keyword,
        slot: CostSlotId(0),
    };
    spec.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(VerifiedPaidEntryCopy {
        addon: RepeatableAddon {
            slot: CostSlotId(0),
            mana: parsed.requirements,
        },
        spec,
    }))
}

pub(super) fn verified_repeatable_paid_entry_copy(
    ctx: &LoweringContext<'_>,
) -> LoweringResult<Option<VerifiedPaidEntryCopy>> {
    if ctx.schema_version < 6 {
        return Ok(None);
    }
    let mut found: Option<VerifiedPaidEntryCopy> = None;
    for source in &ctx.program.abilities {
        if !ctx.is_current_face(source) {
            continue;
        }
        let Some(binding) = paid_entry_copy_binding(ctx, source)? else {
            continue;
        };
        if ctx.face.is_none() || ctx.record.layout != "normal" || !ctx.record.faces.is_empty() {
            return Err(LoweringError::native(
                "Native paid entry copy requires a single normal verified face",
            ));
        }
        if found.is_some() {
            return Err(LoweringError::native(
                "Native price admits at most one paid entry copy cast-cost carrier",
            ));
        }
        found = Some(binding);
    }
    Ok(found)
}

/// Validate one kicked self-entry +1/+1 counter replacement carrier.
pub fn lower_kicker_entry(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    lower_alt_object_cost: AltObjectCostFn<'_>,
) -> LoweringResult<Option<KickerEntryCounterSpec>> {
    if ctx.schema_version < 6 || ability.event != "zone.change" || ability.active_zone != "all" {
        return Ok(None);
    }
    let Some(descriptor) = closed_carrier(
        ability,
        &[KICKED_ENTRY_HANDLER_ID],
        Some("zone.change"),
        Some("all"),
        &[KICKED_ENTRY_CAPABILITY_ID],
    )?
    else {
        return Ok(None);
    };
    if ctx.face.is_none() || !ctx.is_current_face(ability) {
        return Err(LoweringError::native(
            "Native kicked entry lacks its verified source face",
        ));
    }
    if !has_exact_keys(
        descriptor,
        &["handler_id", "schema_version", "event", "entry"],
    ) || exact_str(&descriptor["handler_id"], "Native kicked entry")? != KICKED_ENTRY_HANDLER_ID
        || !is_version_one(&descriptor["schema_version"])
        || exact_str(&descriptor["event"], "Native kicked entry")? != "zone.change"
    {
        return Err(LoweringError::native(
            "Native kicked entry requires a closed v1 carrier",
        ));
    }
    let entry = descriptor["entry"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Kicked-entry descriptor must be an object"))?;
    if !has_exact_keys(entry, &["schema_version", "counter_amount", "keyword"])
        || !is_version_one(&entry["schema_version"])
    {
        return Err(LoweringError::native(
            "Kicked-entry descriptor has invalid schema fields",
        ));
    }
    let counter_amount = exact_u32(
        &entry["counter_amount"],
        "Native kicked entry counter_amount",
    )?;
    let keyword = match &entry["keyword"] {
        Value::Null => None,
        raw => match exact_str(raw, "Native kicked entry keyword")? {
            "flying" => Some(KickerEntryKeyword::Flying),
            "first strike" => Some(KickerEntryKeyword::FirstStrike),
            "haste" => Some(KickerEntryKeyword::Haste),
            "trample" => Some(KickerEntryKeyword::Trample),
            _ => {
                return Err(LoweringError::native(
                    "Native kicked entry counter or keyword is outside the closed family",
                ));
            }
        },
    };
    let spec = KickerEntryCounterSpec {
        counter_amount,
        keyword,
    };
    spec.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;

    let mut kicker_count = 0usize;
    for source in &ctx.program.abilities {
        if ctx.is_current_face(source)
            && (ordinary_kicker(ctx, source)?.is_some() || fixed_life_kicker(ctx, source)?.is_some()
                || selected_kicker(ctx, source, lower_alt_object_cost)?.is_some())
        {
            kicker_count += 1;
        }
    }
    if kicker_count != 1 {
        return Err(LoweringError::native(
            "Native kicked entry requires one unique ordinary kicker carrier on the same face",
        ));
    }
    Ok(Some(spec))
}

/// Validate one printed Escape cast-cost carrier (alternate mana + exile N other graveyard cards).
pub fn lower_escape_lifecycle(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<(ManaCost, u16)>> {
    if ctx.schema_version < 6 || ability.event != "cast.cost" || ability.active_zone != "all" {
        return Ok(None);
    }
    let is_escape = ability.handlers.iter().any(|row| {
        row.get("handler_id").and_then(Value::as_str) == Some(FIXED_CAST_LIFECYCLE_HANDLER_ID)
            && row
                .get("lifecycle")
                .and_then(|lc| lc.get("kind"))
                .and_then(Value::as_str)
                == Some("escape")
    });
    if !is_escape {
        return Ok(None);
    }
    let Some(descriptor) = closed_carrier(
        ability,
        &[FIXED_CAST_LIFECYCLE_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &[
            FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
            FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID,
            EXILE_CAPABILITY,
        ],
    )?
    else {
        return Ok(None);
    };
    validate_complete_card_carrier(
        descriptor,
        &[
            "handler_id",
            "schema_version",
            "event",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "lifecycle",
        ],
        FIXED_CAST_LIFECYCLE_HANDLER_ID,
        "cast.cost",
        "Native Escape",
    )?;
    let lifecycle = descriptor["lifecycle"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Native Escape lifecycle must be an object"))?;
    if !has_exact_keys(
        lifecycle,
        &[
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
    ) || lifecycle["schema_version"].as_u64() != Some(3)
        || !lifecycle["counter_count"].is_null()
    {
        return Err(LoweringError::native(
            "Native Escape requires printed schema_version 3, positive exile count, and fixed mana",
        ));
    }
    let (line, oracle_line) = validate_ab_line(lifecycle, "Native Escape")?;
    verify_front_source_line(ctx, ability, line, oracle_line, "Native Escape")?;
    let exile_count = exact_u16(&lifecycle["exile_count"], "Native Escape exile_count")?;
    if exile_count == 0 {
        return Err(LoweringError::native(
            "Native Escape requires a positive bounded graveyard exile count",
        ));
    }
    let cost_text = exact_str(&lifecycle["cost_text"], "Native Escape cost_text")?;
    let mana = checked_mana_vector(&lifecycle["mana_cost"], false, "Native Escape")?;
    require_matching_ordinary_cost_text(cost_text, mana, "Native Escape")?;
    Ok(Some((mana, exile_count)))
}

