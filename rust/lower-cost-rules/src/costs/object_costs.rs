use super::*;

// ---------------------------------------------------------------------------
// Additional object costs (sacrifice, discard, graveyard exile, tap, life)
// ---------------------------------------------------------------------------

pub(super) fn lower_sacrifice_cost(
    descriptor: &Map<String, Value>,
    schema_version: u16,
    is_zone_change: bool,
) -> LoweringResult<ObjectCost> {
    if is_zone_change {
        if schema_version < 6 {
            return Err(LoweringError::native(
                "Zone-change sacrifice additional cost requires schema-v6",
            ));
        }
        if descriptor.get("schema_version").and_then(Value::as_u64) == Some(9) {
            let mut ordinary = descriptor.clone();
            ordinary.insert("schema_version".into(), Value::from(1));
            let ObjectCost::Selected { mut term } = lower_sacrifice_cost(&ordinary, schema_version, true)?
            else { return Err(LoweringError::native("damage sacrifice requires a creature")); };
            let mut predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..Default::default()
            };
            if term.count != 1 || term.predicate.as_ref() != Some(&predicate) {
                return Err(LoweringError::native("damage sacrifice requires exactly one creature"));
            }
            predicate.damage_history = Some(DamageHistoryFilter::DealtDamage);
            term.predicate = Some(predicate);
            term.validate().map_err(|e| LoweringError::native(e.to_string()))?;
            return Ok(ObjectCost::Selected { term });
        }
        if !has_exact_keys(
            descriptor,
            &[
                "schema_version",
                "kind",
                "operation",
                "count",
                "choice_field",
                "predicate",
            ],
        ) || !is_version_one(&descriptor["schema_version"])
            || exact_str(&descriptor["kind"], "sacrifice cost")? != ZONE_CHANGE_COST_KIND
            || exact_str(&descriptor["operation"], "sacrifice cost operation")?
                != SACRIFICE_ONE_COST
            || exact_str(&descriptor["choice_field"], "sacrifice cost choice_field")?
                != "sacrifice_cards"
        {
            return Err(LoweringError::native(
                "Native zone-change sacrifice price requires a closed v1 descriptor",
            ));
        }
    } else if !has_exact_keys(
        descriptor,
        &[
            "schema_version",
            "kind",
            "count",
            "choice_field",
            "predicate",
        ],
    ) || !is_version_one(&descriptor["schema_version"])
        || exact_str(&descriptor["kind"], "sacrifice cost")? != SACRIFICE_COST_KIND
        || exact_str(&descriptor["choice_field"], "sacrifice cost choice_field")?
            != "sacrifice_cards"
    {
        return Err(LoweringError::native(
            "Native sacrifice price requires a closed v1 descriptor",
        ));
    }
    let count = exact_u16(&descriptor["count"], "sacrifice cost count")?;
    if count == 0 {
        return Err(LoweringError::native(
            "Native sacrifice price requires a positive count",
        ));
    }
    let raw_pred = descriptor["predicate"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Sacrifice additional-cost predicate is malformed"))?;
    let zones = raw_pred
        .get("zones")
        .and_then(Value::as_array)
        .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("battlefield"));
    let controller = raw_pred.get("controller").and_then(Value::as_str);
    let types_any = raw_pred
        .get("types_any")
        .and_then(Value::as_array)
        .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("creature"));
    let known = raw_pred.get("known_to_actor").and_then(Value::as_bool);
    if count == 1
        && zones.is_some()
        && controller == Some("$actor")
        && types_any.is_some()
        && known == Some(true)
        && other_query_fields_are_default(
            raw_pred,
            &["zones", "controller", "types_any", "known_to_actor"],
        )
    {
        let predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_any: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        return Ok(ObjectCost::Sacrifice { predicate });
    }
    if schema_version < 6 || zones.is_none() || controller != Some("$actor") || known != Some(true)
    {
        return Err(LoweringError::native(
            "Native sacrifice price requires one controlled creature",
        ));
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
    Ok(ObjectCost::Selected { term })
}

pub(super) fn lower_discard_cost(
    descriptor: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<ObjectCost> {
    if schema_version >= 6
        && descriptor.get("schema_version").and_then(Value::as_u64) == Some(3)
        && has_exact_keys(
            descriptor,
            &[
                "schema_version",
                "kind",
                "operation",
                "count_parameter",
                "choice_field",
                "predicate",
            ],
        )
        && exact_str(&descriptor["kind"], "discard cost")? == ZONE_CHANGE_COST_KIND
        && exact_str(&descriptor["operation"], "discard cost operation")? == DISCARD_ONE_COST
        && exact_str(&descriptor["choice_field"], "discard cost choice_field")? == "discard_cards"
        && exact_str(
            &descriptor["count_parameter"],
            "discard cost count_parameter",
        )? == "x"
    {
        return Err(LoweringError::native(
            "Announced-X discard additional cost (count_parameter=\"x\") has no ObjectCost::AnnouncedXDiscard variant yet",
        ));
    }
    if !has_exact_keys(
        descriptor,
        &[
            "schema_version",
            "kind",
            "operation",
            "count",
            "choice_field",
            "predicate",
        ],
    ) || !is_version_one(&descriptor["schema_version"])
        || exact_str(&descriptor["kind"], "discard cost")? != ZONE_CHANGE_COST_KIND
        || exact_str(&descriptor["operation"], "discard cost operation")? != DISCARD_ONE_COST
        || exact_str(&descriptor["choice_field"], "discard cost choice_field")? != "discard_cards"
    {
        return Err(LoweringError::native(
            "Native discard price requires a closed v1 descriptor",
        ));
    }
    let count = exact_u16(&descriptor["count"], "discard cost count")?;
    if count == 0 {
        return Err(LoweringError::native(
            "Native discard price requires a positive count",
        ));
    }
    let raw_pred = descriptor["predicate"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Discard additional-cost predicate is malformed"))?;
    let zones = raw_pred
        .get("zones")
        .and_then(Value::as_array)
        .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("hand"));
    let owner = raw_pred.get("owner").and_then(Value::as_str);
    let known = raw_pred.get("known_to_actor").and_then(Value::as_bool);
    if count == 1
        && zones.is_some()
        && owner == Some("$actor")
        && known == Some(true)
        && other_query_fields_are_default(raw_pred, &["zones", "owner", "known_to_actor"])
    {
        return Ok(ObjectCost::Discard);
    }
    if schema_version < 6 || zones.is_none() || owner != Some("$actor") || known != Some(true) {
        return Err(LoweringError::native(
            "Native discard price requires one other card in the payer's hand",
        ));
    }
    let predicate =
        if other_query_fields_are_default(raw_pred, &["zones", "owner", "known_to_actor"]) {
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
    Ok(ObjectCost::Selected { term })
}

pub(super) fn lower_exile_cost(
    descriptor: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<ObjectCost> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "Exile additional cost requires schema-v6",
        ));
    }
    if !has_exact_keys(
        descriptor,
        &[
            "schema_version",
            "kind",
            "operation",
            "count",
            "choice_field",
            "predicate",
        ],
    ) || !is_version_one(&descriptor["schema_version"])
        || exact_str(&descriptor["kind"], "exile cost")? != ZONE_CHANGE_COST_KIND
    {
        return Err(LoweringError::native(
            "Native exile price requires a closed v1 zone_change descriptor",
        ));
    }
    let operation = exact_str(&descriptor["operation"], "exile cost operation")?;
    let (
        access,
        expected_zone,
        expected_zone_name,
        source_relation,
        requires_controller,
        zone_error,
    ) = match operation {
        EXILE_ONE_FROM_GRAVEYARD_COST => (
            PayerAccess::OwnGraveyard,
            Zone::Graveyard,
            "graveyard",
            SourceRelation::Another,
            false,
            "Native exile price requires cards in the payer's own graveyard",
        ),
        EXILE_ONE_FROM_HAND_COST => (
            PayerAccess::OwnHand,
            Zone::Hand,
            "hand",
            SourceRelation::Another,
            false,
            "Native exile price requires cards in the payer's own hand",
        ),
        EXILE_ONE_FROM_BATTLEFIELD_COST => (
            PayerAccess::ControlledBattlefield,
            Zone::Battlefield,
            "battlefield",
            SourceRelation::Eligible,
            true,
            "Native exile price requires controlled permanents on the battlefield",
        ),
        other => {
            return Err(LoweringError::native(format!(
                "Unsupported exile additional cost operation {other:?}"
            )));
        }
    };
    let count = exact_u16(&descriptor["count"], "exile cost count")?;
    if count == 0 {
        return Err(LoweringError::native(
            "Native exile price requires a positive count",
        ));
    }
    let raw_pred = descriptor["predicate"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Exile additional-cost predicate is malformed"))?;
    let zones = raw_pred
        .get("zones")
        .and_then(Value::as_array)
        .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some(expected_zone_name));
    let known = raw_pred.get("known_to_actor").and_then(Value::as_bool);
    let predicate = if requires_controller {
        let controller = raw_pred.get("controller").and_then(Value::as_str);
        if zones.is_none() || controller != Some("$actor") || known != Some(true) {
            return Err(LoweringError::native(zone_error));
        }
        let mut cleaned = raw_pred.clone();
        cleaned.remove("controller");
        cleaned.remove("known_to_actor");
        Some(lower_object_predicate(
            &Value::Object(cleaned),
            &[expected_zone],
            ControllerRelation::Any,
            false,
            schema_version,
            false,
            false,
        )?)
    } else {
        let owner = raw_pred.get("owner").and_then(Value::as_str);
        if zones.is_none() || owner != Some("$actor") || known != Some(true) {
            return Err(LoweringError::native(zone_error));
        }
        if other_query_fields_are_default(raw_pred, &["zones", "owner", "known_to_actor"]) {
            None
        } else {
            let mut cleaned = raw_pred.clone();
            cleaned.remove("owner");
            cleaned.remove("known_to_actor");
            Some(lower_object_predicate(
                &Value::Object(cleaned),
                &[expected_zone],
                ControllerRelation::Any,
                false,
                schema_version,
                false,
                false,
            )?)
        }
    };
    let term = SelectedCost {
        operation: SelectedOperation::Exile,
        access,
        source_relation,
        count,
        predicate,
    };
    term.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(ObjectCost::Selected { term })
}

pub(super) fn lower_return_to_owner_hand_cost(
    descriptor: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<ObjectCost> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "Return-to-hand additional cost requires schema-v6",
        ));
    }
    if !has_exact_keys(
        descriptor,
        &[
            "schema_version",
            "kind",
            "operation",
            "count",
            "choice_field",
            "predicate",
        ],
    ) || !is_version_one(&descriptor["schema_version"])
        || exact_str(&descriptor["kind"], "return-to-hand cost")? != ZONE_CHANGE_COST_KIND
        || exact_str(&descriptor["operation"], "return-to-hand cost operation")?
            != RETURN_ONE_TO_OWNER_HAND_COST
        || exact_str(&descriptor["choice_field"], "return-to-hand choice_field")? != "return_cards"
    {
        return Err(LoweringError::native(
            "Native return-to-hand price requires a closed v1 descriptor",
        ));
    }
    let count = exact_u16(&descriptor["count"], "return-to-hand cost count")?;
    if count == 0 {
        return Err(LoweringError::native(
            "Native return-to-hand price requires a positive count",
        ));
    }
    let raw_pred = descriptor["predicate"].as_object().ok_or_else(|| {
        LoweringError::native("Return-to-hand additional-cost predicate is malformed")
    })?;
    let zones = raw_pred
        .get("zones")
        .and_then(Value::as_array)
        .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("battlefield"));
    let controller = raw_pred.get("controller").and_then(Value::as_str);
    let known = raw_pred.get("known_to_actor").and_then(Value::as_bool);
    if zones.is_none() || controller != Some("$actor") || known != Some(true) {
        return Err(LoweringError::native(
            "Native return-to-hand price requires controlled permanents on the battlefield",
        ));
    }
    let mut cleaned = raw_pred.clone();
    cleaned.remove("controller");
    cleaned.remove("known_to_actor");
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
        operation: SelectedOperation::ReturnToOwnerHand,
        access: PayerAccess::ControlledBattlefield,
        source_relation: SourceRelation::Eligible,
        count,
        predicate: Some(predicate),
    };
    term.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(ObjectCost::Selected { term })
}

pub(super) fn lower_tap_cost(
    descriptor: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<ObjectCost> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "Tap additional cost requires schema-v6",
        ));
    }
    if !has_exact_keys(
        descriptor,
        &[
            "schema_version",
            "kind",
            "count",
            "choice_field",
            "predicate",
        ],
    ) || !is_version_one(&descriptor["schema_version"])
        || exact_str(&descriptor["kind"], "tap cost")? != TAP_COST_KIND
    {
        return Err(LoweringError::native(
            "Native tap price requires a closed v1 descriptor",
        ));
    }
    let count = exact_u16(&descriptor["count"], "tap cost count")?;
    if count == 0 {
        return Err(LoweringError::native(
            "Native tap price requires a positive count",
        ));
    }
    let raw_pred = descriptor["predicate"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Tap additional-cost predicate is malformed"))?;
    let zones = raw_pred
        .get("zones")
        .and_then(Value::as_array)
        .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("battlefield"));
    let controller = raw_pred.get("controller").and_then(Value::as_str);
    if zones.is_none() || controller != Some("$actor") {
        return Err(LoweringError::native(
            "Native tap price requires controlled permanents on the battlefield",
        ));
    }
    let mut cleaned = raw_pred.clone();
    cleaned.remove("known_to_actor");
    cleaned.remove("tapped");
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
        operation: SelectedOperation::Tap,
        access: PayerAccess::ControlledBattlefield,
        source_relation: SourceRelation::Eligible,
        count,
        predicate: Some(predicate),
    };
    term.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(ObjectCost::Selected { term })
}

pub(super) fn parse_canonical_str_list<'a>(raw: &'a Value, label: &str) -> LoweringResult<Vec<&'a str>> {
    let arr = raw
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an array")))?;
    if arr.is_empty() {
        return Err(LoweringError::native(format!(
            "{label} must be a non-empty canonical array"
        )));
    }
    let mut items = Vec::with_capacity(arr.len());
    for entry in arr {
        items.push(exact_str(entry, label)?);
    }
    if !items.windows(2).all(|pair| pair[0] < pair[1]) {
        return Err(LoweringError::native(format!(
            "{label} must be strictly sorted and deduplicated"
        )));
    }
    Ok(items)
}

pub(super) fn lower_fixed_tap_cost(
    descriptor: &Map<String, Value>,
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<ObjectCost> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "Fixed tap additional cost requires schema-v6",
        ));
    }
    let version = exact_u32(
        descriptor.get("schema_version").unwrap_or(&Value::Null),
        "fixed_tap schema_version",
    )?;
    if exact_str(&descriptor["kind"], "fixed_tap kind")? != TAP_ADDITIONAL_COST_KIND {
        return Err(LoweringError::native(
            "Fixed tap additional cost kind mismatch",
        ));
    }
    let expected_keys: &[&str] = match version {
        1 => &["schema_version", "kind", "count", "permanent_types"],
        2 => &[
            "schema_version",
            "kind",
            "count",
            "permanent_types",
            "creature_subtypes",
        ],
        3 | 5 => &[
            "schema_version",
            "kind",
            "count",
            "permanent_types",
            "colors_all",
        ],
        4 => &[
            "schema_version",
            "kind",
            "count",
            "permanent_types",
            "keywords_all",
        ],
        other => {
            return Err(LoweringError::native(format!(
                "Unsupported fixed_tap additional cost schema_version {other}"
            )));
        }
    };
    if !has_exact_keys(descriptor, expected_keys) {
        return Err(LoweringError::native(
            "Fixed tap cost descriptor fields are malformed",
        ));
    }
    let count = exact_u16(&descriptor["count"], "fixed_tap count")?;
    if count == 0 {
        return Err(LoweringError::native(
            "Fixed tap additional cost requires a positive count",
        ));
    }
    let raw_types = parse_canonical_str_list(&descriptor["permanent_types"], "permanent_types")?;
    let mut parsed_types = Vec::with_capacity(raw_types.len());
    for name in &raw_types {
        let card_type = card_type_from_name(name).ok_or_else(|| {
            LoweringError::native(format!("Unsupported fixed_tap permanent type {name:?}"))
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
                "fixed_tap permanent type {name:?} is not a permanent card type"
            )));
        }
        parsed_types.push(card_type);
    }

    let mut subtypes_any = Vec::new();
    let mut colors_all = Vec::new();
    let mut keywords_all = Vec::new();

    match version {
        2 => {
            if raw_types.as_slice() != ["creature"] {
                return Err(LoweringError::native(
                    "Subtype tap prices require permanent_types ['creature']",
                ));
            }
            for subtype in
                parse_canonical_str_list(&descriptor["creature_subtypes"], "creature_subtypes")?
            {
                let normalized = subtype.trim().to_ascii_lowercase();
                if normalized.is_empty() || normalized != subtype {
                    return Err(LoweringError::native(format!(
                        "fixed_tap creature subtype {subtype:?} must be canonical lowercase"
                    )));
                }
                subtypes_any.push(normalized);
            }
        }
        3 | 5 => {
            if !ability.has_capability(COLOR_TAP_CAPABILITY) {
                return Err(LoweringError::native(
                    "Color tap additional cost lacks casting.additional_cost.fixed_color_tap capability",
                ));
            }
            if raw_types.as_slice() != ["creature"] || (version == 3 && count != 1) {
                return Err(LoweringError::native(
                    "Color tap requires controlled creatures matching version count bounds",
                ));
            }
            let raw_colors = parse_canonical_str_list(&descriptor["colors_all"], "colors_all")?;
            if raw_colors.len() != 1 {
                return Err(LoweringError::native(
                    "Color tap requires exactly one color in colors_all",
                ));
            }
            let color = mana_color_from_symbol(raw_colors[0]).ok_or_else(|| {
                LoweringError::native(format!("Invalid fixed_tap color {:?}", raw_colors[0]))
            })?;
            if color == ManaColor::Colorless {
                return Err(LoweringError::native("Color tap cannot specify colorless"));
            }
            colors_all.push(color);
        }
        4 => {
            if !ability.has_capability(FOUR_FLYING_TAP_CAPABILITY) {
                return Err(LoweringError::native(
                    "Flying tap additional cost lacks casting.alternative_cost.white_and_four_flying_taps capability",
                ));
            }
            if count != 4 || raw_types.as_slice() != ["creature"] {
                return Err(LoweringError::native(
                    "Flying tap price requires four untapped controlled creatures with Flying",
                ));
            }
            let raw_keywords =
                parse_canonical_str_list(&descriptor["keywords_all"], "keywords_all")?;
            if raw_keywords.as_slice() != ["flying"] {
                return Err(LoweringError::native(
                    "Flying tap price requires keywords_all ['flying']",
                ));
            }
            let kw = keyword_from_name(raw_keywords[0]).ok_or_else(|| {
                LoweringError::native(format!(
                    "Unsupported fixed_tap keyword {:?}",
                    raw_keywords[0]
                ))
            })?;
            debug_assert_eq!(kw, Keyword::Flying);
            keywords_all.push(kw);
        }
        _ => {}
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
        subtypes_any,
        colors_all,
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
    Ok(ObjectCost::Selected { term })
}

pub(super) fn lower_life_payment_cost(descriptor: &Map<String, Value>) -> LoweringResult<ObjectCost> {
    if !has_exact_keys(descriptor, &["schema_version", "kind", "amount"])
        || !is_version_one(&descriptor["schema_version"])
        || exact_str(&descriptor["kind"], "life payment cost")? != LIFE_PAYMENT_COST_KIND
    {
        return Err(LoweringError::native(
            "Fixed life additional-cost descriptor fields are closed",
        ));
    }
    let amount = exact_u32(&descriptor["amount"], "life payment amount")?;
    if amount == 0 || amount > i32::MAX as u32 {
        return Err(LoweringError::native(
            "Fixed life additional costs require a positive bounded amount",
        ));
    }
    let cost = ObjectCost::LifePayment { amount };
    cost.validate(false)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(cost)
}

pub(super) fn lower_announced_x_life_cost(
    descriptor: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<ObjectCost> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "Announced X life additional costs require schema_version >= 6",
        ));
    }
    if !has_exact_keys(descriptor, &["schema_version", "kind", "parameter"])
        || !is_version_one(&descriptor["schema_version"])
        || exact_str(&descriptor["kind"], "announced X life cost")? != ANNOUNCED_X_LIFE_COST_KIND
        || exact_str(&descriptor["parameter"], "announced X life parameter")? != "x"
    {
        return Err(LoweringError::native(
            "Announced X life additional-cost descriptor fields are closed",
        ));
    }
    let cost = ObjectCost::AnnouncedXLife;
    cost.validate(false)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(cost)
}


