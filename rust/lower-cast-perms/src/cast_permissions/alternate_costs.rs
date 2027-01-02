//! Evoke, Bestow, and alternative fixed mana / object-cost cast permissions.

use super::*;

// ---------------------------------------------------------------------------
// Evoke, Bestow, Alternative fixed mana (Spectacle, Plain, Surge)
// ---------------------------------------------------------------------------

pub(super) fn expand_hybrid_mana_variants(
    base: ManaCost,
    symbols: &[SpecialManaSymbol],
) -> LoweringResult<BTreeSet<(u16, [u16; 6])>> {
    if symbols.len() > 8 {
        return Err(LoweringError::native(
            "Native Evoke hybrid symbol count exceeds expansion limit",
        ));
    }
    let mut states = BTreeSet::new();
    states.insert((base.generic, base.colored));
    for &symbol in symbols {
        let SpecialManaSymbol::Hybrid { left, right } = symbol else {
            return Err(LoweringError::native(
                "Multi-variant/hybrid Evoke supports colored hybrid symbols only",
            ));
        };
        if left == right {
            return Err(LoweringError::native(
                "Native Evoke hybrid symbol requires two distinct colors",
            ));
        }
        let mut next = BTreeSet::new();
        for (generic, colored) in states {
            for color in [left, right] {
                let mut updated = colored;
                let idx = color.index();
                updated[idx] = updated[idx].checked_add(1).ok_or_else(|| {
                    LoweringError::native("Native Evoke hybrid mana expansion overflow")
                })?;
                next.insert((generic, updated));
            }
        }
        states = next;
    }
    Ok(states)
}

pub(super) fn verify_evoke_source_line(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    line: u64,
    oracle_line: &str,
) -> LoweringResult<()> {
    let face = ctx.face.ok_or_else(|| {
        LoweringError::native("Native Evoke requires a single normal verified front face")
    })?;
    if face.face_id != "front"
        || !ctx.is_current_face(ability)
        || ctx.record.layout != "normal"
        || !ctx.record.faces.is_empty()
    {
        return Err(LoweringError::native(
            "Native Evoke requires a single normal verified front face",
        ));
    }
    let oracle_lines: Vec<&str> = face.oracle_text.lines().collect();
    let idx = usize::try_from(line).ok().and_then(|n| n.checked_sub(1));
    let printed_line = idx
        .and_then(|i| oracle_lines.get(i).copied())
        .ok_or_else(|| {
            LoweringError::native("Native Evoke does not match its verified printed source line")
        })?;
    let expected_ability_id = format!("static:front:n{line}");
    if (printed_line != oracle_line && without_parenthetical_reminder(printed_line) != oracle_line)
        || ability.source_line() != u32::try_from(line).ok()
        || ability.ability_id != expected_ability_id
    {
        return Err(LoweringError::native(
            "Native Evoke does not match its verified printed source line",
        ));
    }
    Ok(())
}

pub(super) fn lower_evoke_permission(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(raw_evoke) = raw.get("evoke").and_then(Value::as_object) else {
        return Ok(None);
    };
    let Some(variants) = raw_evoke.get("mana_variants").and_then(Value::as_array) else {
        return Ok(None);
    };
    let raw_evoke_sv = raw_evoke.get("schema_version").and_then(Value::as_u64);
    if !matches!(raw_evoke_sv, Some(1 | 2)) || variants.is_empty() {
        return Err(LoweringError::native(
            "Multi-variant/hybrid Evoke requires ExtendedManaCost on CastPermission::Evoke",
        ));
    }
    verify_payment_zone(ability, "Native Evoke")?;
    let Some(checked) = closed_carrier(
        ability,
        &[EVOKE_HANDLER_ID],
        Some("cast.cost"),
        None,
        &[EVOKE_CAPABILITY_ID],
    )?
    else {
        return Ok(None);
    };
    if !has_exact_keys(checked, &["handler_id", "schema_version", "event", "evoke"])
        || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("cast.cost")
        || !has_exact_keys(
            raw_evoke,
            &[
                "schema_version",
                "ability_id",
                "line_index",
                "oracle_line",
                "cost_text",
                "mana_variants",
            ],
        )
    {
        return Err(LoweringError::native(
            "Native Evoke requires one closed fixed non-hybrid mana cost",
        ));
    }
    let (line, oracle_line) = validate_ab_line(raw_evoke, "Native Evoke")?;
    verify_evoke_source_line(ctx, ability, line, oracle_line)?;
    let cost_text = exact_str(&raw_evoke["cost_text"], "Native Evoke cost_text")?;
    if variants.len() == 1 {
        let mana = checked_mana_vector(&variants[0], true, "Native Evoke")?;
        require_matching_ordinary_cost_text(cost_text, mana, "Native Evoke")?;
        return wrap_permission(CastPermission::Evoke {
            mana,
            extended_mana: None,
        });
    }
    if raw_evoke_sv != Some(2) {
        return Err(LoweringError::native(
            "Multi-variant/hybrid Evoke requires schema_version 2",
        ));
    }
    let (mana, complex) = parse_printed_mana_cost(Some(cost_text))?;
    if complex.is_empty() {
        return Err(LoweringError::native(
            "Multi-variant/hybrid Evoke requires hybrid mana symbols in cost_text",
        ));
    }
    let mut symbols = Vec::with_capacity(complex.len());
    for raw_symbol in &complex {
        let parsed = parse_special_mana_symbol(raw_symbol)
            .map_err(|err| LoweringError::native(err.to_string()))?;
        match parsed {
            SpecialManaSymbol::Hybrid { left, right } if left != right => {
                symbols.push(parsed);
            }
            _ => {
                return Err(LoweringError::native(
                    "Multi-variant/hybrid Evoke supports distinct colored hybrid symbols only",
                ));
            }
        }
    }
    let extended = ExtendedManaCost {
        symbols,
        x_count: 0,
    };
    extended
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    let expected = expand_hybrid_mana_variants(mana, &extended.symbols)?;
    let mut actual = BTreeSet::new();
    for variant in variants {
        let parsed = checked_mana_vector(variant, true, "Native Evoke")?;
        if !actual.insert((parsed.generic, parsed.colored)) {
            return Err(LoweringError::native(
                "Multi-variant/hybrid Evoke mana_variants must be unique",
            ));
        }
    }
    if actual != expected {
        return Err(LoweringError::native(
            "Multi-variant/hybrid Evoke mana_variants do not match cost_text expansion",
        ));
    }
    wrap_permission(CastPermission::Evoke {
        mana,
        extended_mana: Some(extended),
    })
}

pub(super) fn lower_bestow_permission(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(raw_bestow) = raw.get("bestow").and_then(Value::as_object) else {
        return Ok(None);
    };
    if !is_version_one(raw_bestow.get("schema_version").unwrap_or(&Value::Null)) {
        return Ok(None);
    }
    let Some(checked) = closed_carrier(
        ability,
        &[BESTOW_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &[BESTOW_CAPABILITY_ID],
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
            "bestow",
        ],
        BESTOW_HANDLER_ID,
        "cast.cost",
        "Native Bestow",
    )?;
    if !has_exact_keys(
        raw_bestow,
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
            "Native Bestow requires a closed fixed ordinary mana carrier",
        ));
    }
    let (line, oracle_line) = validate_ab_line(raw_bestow, "Native Bestow")?;
    verify_front_source_line(ctx, ability, line, oracle_line, "Native Bestow")?;
    let cost_text = exact_str(&raw_bestow["cost_text"], "Native Bestow cost_text")?;
    let mana = checked_mana_vector(&raw_bestow["mana_cost"], true, "Native Bestow")?;
    require_matching_ordinary_cost_text(cost_text, mana, "Native Bestow")?;
    wrap_permission(CastPermission::Bestow { mana })
}

pub fn lower_alt_object_cost(
    ctx: &LoweringContext<'_>,
    raw_cost: &Value,
) -> LoweringResult<SelectedCost> {
    let desc = raw_cost.as_object().ok_or_else(|| {
        LoweringError::native("Alternative cast additional cost descriptor must be an object")
    })?;
    if !has_exact_keys(
        desc,
        &[
            "schema_version",
            "kind",
            "operation",
            "count",
            "choice_field",
            "predicate",
        ],
    ) || !is_version_one(&desc["schema_version"])
        || exact_str(&desc["kind"], "alternative cast additional cost")? != "zone_change"
    {
        return Err(LoweringError::native(
            "Alternative cast cost with additional_costs is not yet represented on CastPermission",
        ));
    }
    let count = exact_u16(&desc["count"], "alternative cast additional cost count")?;
    if count == 0 {
        return Err(LoweringError::native(
            "Alternative cast additional cost requires a positive count",
        ));
    }
    let operation_str = exact_str(
        &desc["operation"],
        "alternative cast additional cost operation",
    )?;
    let choice_field = exact_str(
        &desc["choice_field"],
        "alternative cast additional cost choice_field",
    )?;
    let (operation, access, source_relation, payer_key, expected_zone) = match (
        operation_str,
        choice_field,
    ) {
        ("sacrifice_one", "sacrifice_cards") => (
            SelectedOperation::Sacrifice,
            PayerAccess::ControlledBattlefield,
            SourceRelation::Eligible,
            "controller",
            "battlefield",
        ),
        ("discard_one", "discard_cards") => (
            SelectedOperation::Discard,
            PayerAccess::OwnHand,
            SourceRelation::Another,
            "owner",
            "hand",
        ),
        ("exile_one_from_graveyard", "exile_cards") => (
            SelectedOperation::Exile,
            PayerAccess::OwnGraveyard,
            SourceRelation::Another,
            "owner",
            "graveyard",
        ),
        ("exile_one_from_hand", "exile_cards") => (
            SelectedOperation::Exile,
            PayerAccess::OwnHand,
            SourceRelation::Another,
            "owner",
            "hand",
        ),
        ("return_one_to_owner_hand", "return_cards") => (
            SelectedOperation::ReturnToOwnerHand,
            PayerAccess::ControlledBattlefield,
            SourceRelation::Eligible,
            "controller",
            "battlefield",
        ),
        _ => {
            return Err(LoweringError::native(format!(
                "Alternative cast cost operation {operation_str:?} is not yet represented on CastPermission"
            )));
        }
    };
    let raw_pred = desc["predicate"].as_object().ok_or_else(|| {
        LoweringError::native("Alternative cast additional cost predicate must be an object")
    })?;
    let valid_zone = raw_pred
        .get("zones")
        .and_then(Value::as_array)
        .is_some_and(|arr| arr.len() == 1 && arr[0].as_str() == Some(expected_zone));
    let payer = raw_pred.get(payer_key).and_then(Value::as_str);
    let known = raw_pred.get("known_to_actor").and_then(Value::as_bool);
    if !valid_zone || payer != Some("$actor") || known != Some(true) {
        return Err(LoweringError::native(format!(
            "Alternative cast additional cost requires payer {payer_key}=\"$actor\", known_to_actor=true, and zones=[\"{expected_zone}\"]"
        )));
    }
    let mut cleaned = raw_pred.clone();
    cleaned.remove(payer_key);
    cleaned.remove("known_to_actor");
    let predicate = lower_object_predicate(
        &Value::Object(cleaned),
        &[access.zone()],
        ControllerRelation::Any,
        false,
        ctx.schema_version,
        false,
        false,
    )?;
    let term = SelectedCost {
        operation,
        access,
        source_relation,
        count,
        predicate: Some(predicate),
    };
    term.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(term)
}

pub(super) fn validate_alternative_cast_condition(
    raw_cond: &Map<String, Value>,
    condition: &AlternativeCastCondition,
) -> LoweringResult<()> {
    let version = raw_cond.get("schema_version").unwrap_or(&Value::Null);
    match condition {
        AlternativeCastCondition::ControlledCommander => {
            if exact_u64(version, "Alternative cast cost condition schema_version").ok() != Some(2)
                || !has_exact_keys(
                    raw_cond,
                    &[
                        "schema_version",
                        "kind",
                        "basic_land_type",
                        "opponent_basic_land_type",
                    ],
                )
                || !raw_cond["basic_land_type"].is_null()
                || !raw_cond["opponent_basic_land_type"].is_null()
            {
                return Err(LoweringError::native(
                    "controlled_commander condition requires schema_version 2 with null land fields",
                ));
            }
        }
        AlternativeCastCondition::ControlsBasicLandType { .. } => {
            if !is_version_one(version)
                || !has_exact_keys(raw_cond, &["schema_version", "kind", "basic_land_type"])
            {
                return Err(LoweringError::native(
                    "controls_basic_land_type condition requires schema_version 1 with non-empty basic_land_type",
                ));
            }
            condition.validate().map_err(LoweringError::native)?;
        }
        AlternativeCastCondition::LandPair { .. } => {
            if exact_u64(version, "Alternative cast cost condition schema_version").ok() != Some(2)
                || !has_exact_keys(
                    raw_cond,
                    &[
                        "schema_version",
                        "kind",
                        "basic_land_type",
                        "opponent_basic_land_type",
                    ],
                )
            {
                return Err(LoweringError::native(
                    "land_pair condition requires schema_version 2 with non-empty basic_land_type and opponent_basic_land_type",
                ));
            }
            condition.validate().map_err(LoweringError::native)?;
        }
        AlternativeCastCondition::MinimumBattlefieldCreatures { .. } => {
            if exact_u64(version, "Alternative cast cost condition schema_version").ok() != Some(7)
                || !has_exact_keys(
                    raw_cond,
                    &[
                        "schema_version",
                        "kind",
                        "basic_land_type",
                        "minimum_creature_count",
                    ],
                )
                || !raw_cond["basic_land_type"].is_null()
            {
                return Err(LoweringError::native(
                    "minimum_battlefield_creatures condition requires schema_version 7 with null basic_land_type and positive minimum_creature_count",
                ));
            }
            condition.validate().map_err(LoweringError::native)?;
        }
        AlternativeCastCondition::AtLeastFourAttackingCreatures
        | AlternativeCastCondition::AtLeastThreeAttackingCreatures
        | AlternativeCastCondition::ExactlyOneAttackingCreature => {
            if exact_u64(version, "Alternative cast cost condition schema_version").ok() != Some(5)
                || !has_exact_keys(raw_cond, &["schema_version", "kind", "basic_land_type"])
                || !raw_cond["basic_land_type"].is_null()
            {
                return Err(LoweringError::native(
                    "Attacking-creature trap condition requires schema_version 5 with null basic_land_type",
                ));
            }
        }
        AlternativeCastCondition::OpponentCastBlueSpell
        | AlternativeCastCondition::OpponentGainedLife
        | AlternativeCastCondition::OpponentDrewThree
        | AlternativeCastCondition::OpponentCastThreeSpells
        | AlternativeCastCondition::OpponentCreatureArrivals
        | AlternativeCastCondition::OpponentGraveyardArrivals
        | AlternativeCastCondition::OpponentLandArrivals => {
            if exact_u64(version, "Alternative cast cost condition schema_version").ok() != Some(4)
                || !has_exact_keys(raw_cond, &["schema_version", "kind", "basic_land_type"])
                || !raw_cond["basic_land_type"].is_null()
            {
                return Err(LoweringError::native(
                    "Opponent-history trap condition requires schema_version 4 with null basic_land_type",
                ));
            }
        }
        AlternativeCastCondition::DamagedByTwoCreatures => {
            if version.as_u64() != Some(6)
                || !has_exact_keys(raw_cond, &["schema_version", "kind", "basic_land_type"])
                || !raw_cond["basic_land_type"].is_null()
            {
                return Err(LoweringError::native("creature damage trap requires a closed V6 condition"));
            }
        }
        AlternativeCastCondition::ProwlRogue
        |
        AlternativeCastCondition::Always
        | AlternativeCastCondition::OpponentLostLife
        | AlternativeCastCondition::ControllerCastAnotherSpell
        | AlternativeCastCondition::NotYourTurn
        | AlternativeCastCondition::YourTurn
        | AlternativeCastCondition::Freerunning => {
            if !is_version_one(version)
                || !has_exact_keys(raw_cond, &["schema_version", "kind", "basic_land_type"])
                || !raw_cond["basic_land_type"].is_null()
            {
                return Err(LoweringError::native(
                    "Native alternative cast cost requires a closed v1 condition with null basic_land_type",
                ));
            }
        }
    }
    Ok(())
}

pub(super) fn lower_alt_fixed_tap_cost(ability: &AbilityIR, raw_cost: &Value) -> LoweringResult<SelectedCost> {
    if !has_capability(ability, FIXED_TAP_ADDITIONAL_COST_CAPABILITY) {
        return Err(LoweringError::native(
            "Alternative cast fixed_tap cost requires casting.additional_cost.fixed_tap capability",
        ));
    }
    let desc = raw_cost.as_object().ok_or_else(|| {
        LoweringError::native("Alternative cast fixed_tap cost descriptor must be an object")
    })?;
    let version = desc
        .get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| {
            LoweringError::native("Alternative cast fixed_tap cost requires integer schema_version")
        })?;
    let expected_keys: &[&str] = match version {
        1 => &["schema_version", "kind", "count", "permanent_types"],
        4 => &[
            "schema_version",
            "kind",
            "count",
            "permanent_types",
            "keywords_all",
        ],
        _ => {
            return Err(LoweringError::native(format!(
                "Alternative cast fixed_tap schema_version {version} is not yet represented on CastPermission"
            )));
        }
    };
    if !has_exact_keys(desc, expected_keys)
        || exact_str(&desc["kind"], "alternative cast fixed_tap kind")? != "fixed_tap"
    {
        return Err(LoweringError::native(
            "Alternative cast fixed_tap descriptor fields are malformed",
        ));
    }
    let count = exact_u16(&desc["count"], "alternative cast fixed_tap count")?;
    if count == 0 {
        return Err(LoweringError::native(
            "Alternative cast fixed_tap cost requires a positive count",
        ));
    }
    let raw_types = desc["permanent_types"].as_array().ok_or_else(|| {
        LoweringError::native("Alternative cast fixed_tap permanent_types must be an array")
    })?;
    if raw_types.is_empty() {
        return Err(LoweringError::native(
            "Alternative cast fixed_tap permanent_types must be non-empty",
        ));
    }
    let mut seen_types = BTreeSet::new();
    let mut parsed_types = Vec::with_capacity(raw_types.len());
    for raw_type in raw_types {
        let name = exact_str(raw_type, "alternative cast fixed_tap permanent_types entry")?;
        if name.trim() != name || name.to_ascii_lowercase() != name || !seen_types.insert(name) {
            return Err(LoweringError::native(format!(
                "Alternative cast fixed_tap permanent type {name:?} must be unique canonical lowercase"
            )));
        }
        let card_type = card_type_from_name(name).ok_or_else(|| {
            LoweringError::native(format!(
                "Unsupported alternative cast fixed_tap permanent type {name:?}"
            ))
        })?;
        if !matches!(
            card_type,
            CardType::Artifact
                | CardType::Battle
                | CardType::Creature
                | CardType::Enchantment
                | CardType::Land
                | CardType::Planeswalker
        ) {
            return Err(LoweringError::native(format!(
                "Alternative cast fixed_tap permanent type {name:?} is not a permanent card type"
            )));
        }
        parsed_types.push(card_type);
    }

    let mut keywords_all = Vec::new();
    if version == 4 {
        if !has_capability(ability, WHITE_AND_FOUR_FLYING_TAPS_CAPABILITY) {
            return Err(LoweringError::native(
                "Flying tap alternative cost lacks casting.alternative_cost.white_and_four_flying_taps capability",
            ));
        }
        if count != 4 || parsed_types.as_slice() != [CardType::Creature] {
            return Err(LoweringError::native(
                "Flying tap alternative cost requires four controlled creatures with flying",
            ));
        }
        let raw_keywords = desc["keywords_all"].as_array().ok_or_else(|| {
            LoweringError::native("Alternative cast fixed_tap keywords_all must be an array")
        })?;
        if raw_keywords.len() != 1 || raw_keywords[0].as_str() != Some("flying") {
            return Err(LoweringError::native(
                "Flying tap alternative cost requires keywords_all ['flying']",
            ));
        }
        let kw = keyword_from_name("flying").ok_or_else(|| {
            LoweringError::native("Unsupported alternative cast fixed_tap keyword \"flying\"")
        })?;
        debug_assert_eq!(kw, Keyword::Flying);
        keywords_all.push(kw);
    }

    let (types_all, types_any) = if parsed_types.len() == 1 {
        (parsed_types, Vec::new())
    } else {
        (Vec::new(), parsed_types)
    };
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::Any,
        types_all,
        types_any,
        keywords_all,
        ..ObjectPredicate::default()
    };
    let term = SelectedCost {
        operation: SelectedOperation::Tap,
        access: PayerAccess::ControlledBattlefield,
        source_relation: SourceRelation::Eligible,
        count,
        predicate: Some(predicate),
    };
    term.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(term)
}


pub(super) fn lower_alternative_with_object_cost(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw_alt: &Map<String, Value>,
    raw_cond: &Map<String, Value>,
    kind_str: Option<&str>,
    condition: AlternativeCastCondition,
    additional_costs: &[Value],
) -> LoweringResult<Option<AbilityKind>> {
    if let Some(bound) = fixed_alternate::lower(ctx, ability, raw_alt, raw_cond, &condition, additional_costs)? {
        return Ok(Some(bound));
    }
    let alt_sv = raw_alt.get("schema_version").and_then(Value::as_u64);
    let cost_kind = additional_costs
        .first()
        .and_then(|item| item.get("kind"))
        .and_then(Value::as_str);
    let cost_sv = additional_costs
        .first()
        .and_then(|item| item.get("schema_version"))
        .and_then(Value::as_u64);
    let version_ok = matches!(
        (alt_sv, cost_kind, cost_sv),
        (Some(1), Some("zone_change"), Some(1))
            | (Some(4), Some("fixed_tap"), Some(4))
            | (Some(5), Some("fixed_tap"), Some(1))
    );
    if !version_ok
        || kind_str != Some("plain")
        || additional_costs.len() != 1
        || ctx.schema_version < 6
    {
        return Err(LoweringError::native(
            "Alternative cast cost with additional_costs is not yet represented on CastPermission",
        ));
    }
    let Some(checked) = closed_carrier(
        ability,
        &[FIXED_PUBLIC_ALT_COST_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &[FIXED_PUBLIC_ALT_COST_CAPABILITY],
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
            "alternative_cost",
        ],
        FIXED_PUBLIC_ALT_COST_HANDLER_ID,
        "cast.cost",
        "Native alternative cast cost",
    )?;
    if !has_exact_keys(
        raw_alt,
        &[
            "schema_version",
            "ability_id",
            "line_index",
            "oracle_line",
            "kind",
            "condition",
            "cost_text",
            "mana_requirements",
            "additional_costs",
        ],
    ) {
        return Err(LoweringError::native(
            "Native alternative cast cost requires a closed v1 descriptor",
        ));
    }
    validate_alternative_cast_condition(raw_cond, &condition)?;
    if !matches!(
        condition,
        AlternativeCastCondition::Always
            | AlternativeCastCondition::NotYourTurn
            | AlternativeCastCondition::YourTurn
            | AlternativeCastCondition::ControlledCommander
            | AlternativeCastCondition::ControlsBasicLandType { .. }
            | AlternativeCastCondition::LandPair { .. }
    ) {
        return Err(LoweringError::native(
            "Plain alternative cost has an unsupported condition",
        ));
    }
    let label = "Native plain";
    let (line, oracle_line) = validate_ab_line(raw_alt, label)?;
    verify_front_source_line(ctx, ability, line, oracle_line, label)?;
    let mana = if raw_alt["cost_text"].is_null() {
        let parsed = checked_mana_vector(&raw_alt["mana_requirements"], true, label)?;
        if parsed != ZERO_MANA {
            return Err(LoweringError::native(
                "Alternative cast cost with null cost_text requires zero mana_requirements",
            ));
        }
        parsed
    } else {
        let cost_text = exact_str(&raw_alt["cost_text"], label)?;
        let parsed = checked_mana_vector(&raw_alt["mana_requirements"], true, label)?;
        require_matching_ordinary_cost_text(cost_text, parsed, label)?;
        parsed
    };
    if alt_sv == Some(4)
        && (condition != AlternativeCastCondition::Always
            || mana
                != ManaCost {
                    generic: 0,
                    colored: [1, 0, 0, 0, 0, 0],
                })
    {
        return Err(LoweringError::native(
            "Flying tap alternative cost v4 requires always condition and {W} mana cost",
        ));
    }
    if alt_sv == Some(5)
        && (!raw_alt["cost_text"].is_null()
            || !matches!(
                condition,
                AlternativeCastCondition::ControlsBasicLandType { .. }
            ))
    {
        return Err(LoweringError::native(
            "Alternative cast fixed_tap v5 requires null cost_text and controls_basic_land_type condition",
        ));
    }
    let object_cost = match cost_kind {
        Some("zone_change") => lower_alt_object_cost(ctx, &additional_costs[0])?,
        Some("fixed_tap") => lower_alt_fixed_tap_cost(ability, &additional_costs[0])?,
        _ => {
            return Err(LoweringError::native(
                "Alternative cast cost with additional_costs is not yet represented on CastPermission",
            ));
        }
    };
    wrap_permission(CastPermission::AlternateCostWithObjectCost {
        mana,
        object_cost,
        condition,
    })
}

pub(super) fn lower_alternative_fixed_mana(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(raw_alt) = raw.get("alternative_cost").and_then(Value::as_object) else {
        return Ok(None);
    };
    let Some(raw_cond) = raw_alt.get("condition").and_then(Value::as_object) else {
        return Ok(None);
    };
    let kind_str = raw_alt.get("kind").and_then(Value::as_str);
    let cond_str = raw_cond.get("kind").and_then(Value::as_str);
    let condition = match cond_str {
        Some("always") => AlternativeCastCondition::Always,
        Some("opponent_lost_life") => AlternativeCastCondition::OpponentLostLife,
        Some("controller_cast_another_spell") => {
            AlternativeCastCondition::ControllerCastAnotherSpell
        }
        Some("not_your_turn") => AlternativeCastCondition::NotYourTurn,
        Some("your_turn") => AlternativeCastCondition::YourTurn,
        Some("controlled_commander") => AlternativeCastCondition::ControlledCommander,
        Some("controls_basic_land_type") => {
            let subtype = raw_cond
                .get("basic_land_type")
                .and_then(Value::as_str)
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .ok_or_else(|| {
                    LoweringError::native(
                        "controls_basic_land_type condition requires a non-empty basic_land_type string",
                    )
                })?
                .to_string();
            AlternativeCastCondition::ControlsBasicLandType { subtype }
        }
        Some("land_pair") => {
            let basic_land_type = raw_cond
                .get("basic_land_type")
                .and_then(Value::as_str)
                .filter(|s| !s.is_empty() && s.trim() == *s)
                .ok_or_else(|| {
                    LoweringError::native(
                        "land_pair condition requires a non-empty trimmed basic_land_type string",
                    )
                })?
                .to_string();
            let opponent_basic_land_type = raw_cond
                .get("opponent_basic_land_type")
                .and_then(Value::as_str)
                .filter(|s| !s.is_empty() && s.trim() == *s)
                .ok_or_else(|| {
                    LoweringError::native(
                        "land_pair condition requires a non-empty trimmed opponent_basic_land_type string",
                    )
                })?
                .to_string();
            AlternativeCastCondition::LandPair {
                basic_land_type,
                opponent_basic_land_type,
            }
        }
        Some("freerunning") => AlternativeCastCondition::Freerunning,
        Some("minimum_battlefield_creatures") => {
            let raw_count = raw_cond
                .get("minimum_creature_count")
                .unwrap_or(&Value::Null);
            let count = exact_u64(
                raw_count,
                "minimum_battlefield_creatures minimum_creature_count",
            )?;
            let minimum_creature_count = u32::try_from(count).map_err(|_| {
                LoweringError::native(
                    "minimum_battlefield_creatures minimum_creature_count exceeds u32",
                )
            })?;
            if minimum_creature_count == 0 {
                return Err(LoweringError::native(
                    "minimum_battlefield_creatures minimum_creature_count must be positive",
                ));
            }
            AlternativeCastCondition::MinimumBattlefieldCreatures {
                minimum_creature_count,
            }
        }
        Some("at_least_four_attacking_creatures") => {
            AlternativeCastCondition::AtLeastFourAttackingCreatures
        }
        Some("at_least_three_attacking_creatures") => {
            AlternativeCastCondition::AtLeastThreeAttackingCreatures
        }
        Some("exactly_one_attacking_creature") => {
            AlternativeCastCondition::ExactlyOneAttackingCreature
        }
        Some("opponent_gained_life") => AlternativeCastCondition::OpponentGainedLife,
        Some("opponent_drew_three") => AlternativeCastCondition::OpponentDrewThree,
        Some("opponent_cast_three_spells") => AlternativeCastCondition::OpponentCastThreeSpells,
        Some("opponent_blue_cast") => AlternativeCastCondition::OpponentCastBlueSpell,
        Some("opponent_creature_arrivals") => AlternativeCastCondition::OpponentCreatureArrivals,
        Some("opponent_graveyard_arrivals") => AlternativeCastCondition::OpponentGraveyardArrivals,
        Some("damaged_by_two_creatures") => AlternativeCastCondition::DamagedByTwoCreatures,
        Some("prowl") => AlternativeCastCondition::ProwlRogue,
        Some("opponent_land_arrivals") => AlternativeCastCondition::OpponentLandArrivals,
        other => {
            return Err(LoweringError::native(format!(
                "Alternative cast cost condition {other:?} is outside AlternativeCastCondition"
            )));
        }
    };
    if !matches!(
        kind_str,
        Some("spectacle" | "plain" | "surge" | "freerunning" | "prowl")
    ) {
        return Err(LoweringError::native(format!(
            "Alternative cast cost kind {kind_str:?} is outside the closed family"
        )));
    }
    let Some(additional_costs) = raw_alt.get("additional_costs").and_then(Value::as_array) else {
        return Err(LoweringError::native(
            "Alternative cast cost with additional_costs is not yet represented on CastPermission",
        ));
    };
    if !additional_costs.is_empty() {
        return lower_alternative_with_object_cost(
            ctx,
            ability,
            raw_alt,
            raw_cond,
            kind_str,
            condition,
            additional_costs,
        );
    }
    if matches!(raw_alt.get("cost_text"), None | Some(Value::Null)) {
        return Err(LoweringError::native(
            "Alternative cast cost requires fixed ordinary cost_text and v1 condition",
        ));
    }

    let Some(checked) = closed_carrier(
        ability,
        &[FIXED_PUBLIC_ALT_COST_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &[FIXED_PUBLIC_ALT_COST_CAPABILITY],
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
            "alternative_cost",
        ],
        FIXED_PUBLIC_ALT_COST_HANDLER_ID,
        "cast.cost",
        "Native alternative cast cost",
    )?;
    if !has_exact_keys(
        raw_alt,
        &[
            "schema_version",
            "ability_id",
            "line_index",
            "oracle_line",
            "kind",
            "condition",
            "cost_text",
            "mana_requirements",
            "additional_costs",
        ],
    ) || !is_version_one(&raw_alt["schema_version"])
    {
        return Err(LoweringError::native(
            "Native alternative cast cost requires fixed ordinary mana only",
        ));
    }
    validate_alternative_cast_condition(raw_cond, &condition)?;

    let kind_name = kind_str.expect("checked Some");
    if kind_name == "spectacle" && condition != AlternativeCastCondition::OpponentLostLife {
        return Err(LoweringError::native(
            "Keyword alternative cost has the wrong condition",
        ));
    }
    if kind_name == "surge" && condition != AlternativeCastCondition::ControllerCastAnotherSpell {
        return Err(LoweringError::native(
            "Surge alternative cost requires controller_cast_another_spell",
        ));
    }
    if kind_name == "freerunning" && condition != AlternativeCastCondition::Freerunning {
        return Err(LoweringError::native(
            "Freerunning alternative cost requires freerunning condition",
        ));
    }
    if kind_name == "plain"
        && !matches!(
            condition,
            AlternativeCastCondition::Always
                | AlternativeCastCondition::NotYourTurn
                | AlternativeCastCondition::YourTurn
                | AlternativeCastCondition::ControlledCommander
                | AlternativeCastCondition::ControlsBasicLandType { .. }
                | AlternativeCastCondition::LandPair { .. }
                | AlternativeCastCondition::MinimumBattlefieldCreatures { .. }
                | AlternativeCastCondition::AtLeastFourAttackingCreatures
                | AlternativeCastCondition::AtLeastThreeAttackingCreatures
                | AlternativeCastCondition::ExactlyOneAttackingCreature
                | AlternativeCastCondition::OpponentGainedLife
                | AlternativeCastCondition::OpponentDrewThree
                | AlternativeCastCondition::OpponentCastThreeSpells
                | AlternativeCastCondition::OpponentCastBlueSpell
                | AlternativeCastCondition::OpponentCreatureArrivals
                | AlternativeCastCondition::OpponentGraveyardArrivals
                | AlternativeCastCondition::DamagedByTwoCreatures
                | AlternativeCastCondition::OpponentLandArrivals
        )
    {
        return Err(LoweringError::native(
            "Plain alternative cost has an unsupported condition",
        ));
    }

    let label = format!("Native {kind_name}");
    let (line, oracle_line) = validate_ab_line(raw_alt, &label)?;
    verify_front_source_line(ctx, ability, line, oracle_line, &label)?;
    let cost_text = exact_str(&raw_alt["cost_text"], &label)?;
    let mana = checked_mana_vector(&raw_alt["mana_requirements"], true, &label)?;
    require_matching_ordinary_cost_text(cost_text, mana, &label)?;
    match &condition {
        AlternativeCastCondition::ProwlRogue => {
            let line = format!("Prowl {cost_text} (You may cast this for its prowl cost if you dealt combat damage to a player this turn with a Rogue.)");
            if kind_name != "prowl" || oracle_line != line
                || !ctx.face.is_some_and(|face| face.type_line.split_whitespace().any(|s| s == "Rogue"))
            {
                return Err(LoweringError::native("Prowl requires an exact Rogue spell and cost"));
            }
        }
        AlternativeCastCondition::DamagedByTwoCreatures
        | AlternativeCastCondition::OpponentGraveyardArrivals
        | AlternativeCastCondition::OpponentCastBlueSpell => {
            let prefix = match condition {
                AlternativeCastCondition::DamagedByTwoCreatures =>
                    "If you've been dealt damage by two or more creatures this turn",
                AlternativeCastCondition::OpponentGraveyardArrivals =>
                    "If an opponent had three or more cards put into their graveyard from anywhere this turn",
                _ => "If an opponent cast a blue spell this turn",
            };
            if !has_capability(ability, "condition.history.fixed_public_query")
                || oracle_line != format!("{prefix}, you may pay {cost_text} rather than pay this spell's mana cost.")
            {
                return Err(LoweringError::native("alternative history price differs from printed condition"));
            }
        }
        _ if kind_name == "prowl" => return Err(LoweringError::native("Prowl condition mismatch")),
        _ => {}
    }
    if kind_name == "spectacle" {
        wrap_permission(CastPermission::Spectacle { mana })
    } else {
        wrap_permission(CastPermission::AlternativeFixedMana { mana, condition })
    }
}

