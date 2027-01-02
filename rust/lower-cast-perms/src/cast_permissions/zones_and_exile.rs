//! Public zones, top-of-library casting/actions, restrictions, and cast from exile.

use super::*;

// ---------------------------------------------------------------------------
// Public zones, top of library, cast from exile
// ---------------------------------------------------------------------------

pub(super) fn lower_graveyard_paid(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    use serde_json::json;
    let mut caps = vec![
        "casting.zone.self_graveyard.fixed_payment",
        "casting.zone.self_public_repeatable",
    ];
    let Some(raw) = closed_carrier(
        ability, &[GRAVEYARD_PAID_HANDLER], Some(SELF_PUBLIC_ZONE_CAST_EVENT), Some("all"), &caps,
    )? else {
        return Ok(None);
    };
    let label = "Graveyard fixed payment";
    validate_complete_card_carrier(
        raw,
        &["handler_id", "event", "schema_version", "source_zone", "payment",
          REQUIRES_COMPLETE_CARD_PROGRAM_FIELD],
        GRAVEYARD_PAID_HANDLER, SELF_PUBLIC_ZONE_CAST_EVENT, label,
    )?;
    let invalid = || LoweringError::native("Invalid graveyard fixed payment or printed source");
    if ability.template_id() != Some("self-graveyard-fixed-payment-v1") {
        return Err(invalid());
    }
    let (start, end, line) = source_span(ability).ok_or_else(invalid)?;
    let text = verified_front_text(ctx, ability, label)?;
    let printed = char_slice(text, start, end).ok_or_else(invalid)?;
    verify_front_source_line(ctx, ability, line, printed, label)?;
    if printed == "You may cast this creature from your graveyard if you pay {1} more to cast it for each other creature card in your graveyard." {
        caps.push("casting.zone.self_graveyard.creature_count_surcharge");
        if raw["source_zone"] != "graveyard"
            || !require_exact_capability_set(ability, &caps)
            || raw["payment"] != json!({
                "kind": "self_graveyard_fixed_payment", "schema_version": 2,
                "mana_cost": null, "additional_costs": [], "generic_per_other_creature_card": 1,
            })
        {
            return Err(invalid());
        }
        return wrap_permission(CastPermission::GraveyardPaid {
            mana: None, life: 0, selected: None, creature_surcharge: true,
        });
    }
    let action = printed.strip_prefix("Sarcophagus — ").unwrap_or(printed);
    let (is_creature, cost) = if let Some(cost) = action.strip_prefix(
        "You may cast this card from your graveyard by ",
    ) {
        (false, cost)
    } else if let Some(cost) = action.strip_prefix(
        "You may cast this creature from your graveyard by ",
    ) {
        (true, cost)
    } else {
        return Err(invalid());
    };
    let mut additional = Vec::new();
    let mut life = 0;
    let mut printed_mana = None;
    let mut selected = None;
    if let Some(terms) = cost.strip_suffix(" in addition to paying its other costs.") {
        let zone_terms = if let Some(terms) = terms.strip_prefix("paying ") {
            let (amount, rest) = terms.split_once(" life and ").ok_or_else(invalid)?;
            life = amount.parse::<u32>().map_err(|_| invalid())?;
            if life == 0 || life > i32::MAX as u32 || amount != life.to_string() {
                return Err(invalid());
            }
            caps.extend(["casting.additional_cost.fixed_life_payment", "casting.additional_cost.fixed_life_zone"]);
            additional.push(json!({"kind": "fixed_life_payment", "schema_version": 1, "amount": life}));
            rest
        } else {
            terms
        };
        selected = Some(match zone_terms {
            "discarding a card" => SelectedCost {
                operation: SelectedOperation::Discard,
                access: PayerAccess::OwnHand,
                source_relation: SourceRelation::Another,
                count: 1,
                predicate: None,
            },
            "exiling another creature card from your graveyard" => SelectedCost {
                operation: SelectedOperation::Exile,
                access: PayerAccess::OwnGraveyard,
                source_relation: SourceRelation::Another,
                count: 1,
                predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Graveyard], types_all: vec![CardType::Creature],
                    ..Default::default()
                }),
            },
            "sacrificing an artifact or creature" => SelectedCost::sacrifice(
                1, SourceRelation::Another, Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_any: vec![CardType::Artifact, CardType::Creature],
                    ..Default::default()
                }),
            ),
            _ => return Err(invalid()),
        });
    } else if let Some(terms) = cost.strip_prefix("paying ")
        .and_then(|text| text.strip_suffix(" rather than paying its mana cost."))
    {
        let (mana, sacrifice) = match terms.split_once(" and ") {
            None => (terms, false),
            Some((mana, "sacrificing two creatures")) if is_creature => (mana, true),
            Some(_) => return Err(invalid()),
        };
        printed_mana = Some(mana);
        if sacrifice {
            selected = Some(SelectedCost::sacrifice(
                2, SourceRelation::Another, Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                    ..Default::default()
                }),
            ));
        }
    } else {
        return Err(invalid());
    }
    if let Some(term) = &selected {
        let (operation, choice_field, zone, cap) = match term.operation {
            SelectedOperation::Discard => ("discard_one", "discard_cards", "hand",
                "casting.additional_cost.zone_change.fixed_discard"),
            SelectedOperation::Exile => ("exile_one_from_graveyard", "exile_cards", "graveyard",
                "casting.additional_cost.zone_change.fixed_exile"),
            SelectedOperation::Sacrifice => ("sacrifice_one", "sacrifice_cards", "battlefield",
                "casting.additional_cost.fixed_sacrifice"),
            _ => return Err(invalid()),
        };
        let controller = (term.access == PayerAccess::ControlledBattlefield).then_some("$actor");
        let owner = controller.is_none().then_some("$actor");
        let types_all = if matches!(term.operation, SelectedOperation::Exile) || term.count == 2 {
            vec!["creature"]
        } else { vec![] };
        let types_any = if term.operation == SelectedOperation::Sacrifice && term.count == 1 {
            vec!["artifact", "creature"]
        } else { vec![] };
        caps.push(cap);
        additional.push(json!({
            "kind": "zone_change", "schema_version": 1, "operation": operation,
            "choice_field": choice_field, "count": term.count,
            "predicate": {
                "colors_all": [], "colors_any": [], "controller": controller, "exclude_ref": null,
                "excluded_types": [], "include_phased_out": false, "keywords_all": [],
                "known_to_actor": true, "owner": owner, "subtypes_all": [], "supertypes_all": [],
                "tapped": null, "token": null, "types_all": types_all, "types_any": types_any,
                "zones": [zone]
            }
        }));
    }
    if raw["source_zone"] != "graveyard"
        || !require_exact_capability_set(ability, &caps)
        || raw["payment"] != json!({
            "kind": "self_graveyard_fixed_payment", "schema_version": 1,
            "mana_cost": printed_mana, "additional_costs": additional,
        })
    {
        return Err(invalid());
    }
    let mana = if let Some(text) = printed_mana {
        let (mana, complex) = parse_printed_mana_cost(Some(text))?;
        if !complex.is_empty() { return Err(invalid()); }
        Some(mana)
    } else {
        None
    };
    wrap_permission(CastPermission::GraveyardPaid { mana, life, selected, creature_surcharge: false })
}

pub(super) fn lower_graveyard_discard(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(raw) = closed_carrier(
        ability, &[GRAVEYARD_DISCARD_HANDLER], Some(SELF_PUBLIC_ZONE_CAST_EVENT),
        Some("all"), GRAVEYARD_DISCARD_CAPS,
    )? else {
        return Ok(None);
    };
    let label = "Graveyard discard";
    validate_complete_card_carrier(
        raw,
        &["handler_id", "event", "schema_version", "source_zone", "payment",
          REQUIRES_COMPLETE_CARD_PROGRAM_FIELD],
        GRAVEYARD_DISCARD_HANDLER, SELF_PUBLIC_ZONE_CAST_EVENT, label,
    )?;
    let invalid = || LoweringError::native("Invalid graveyard discard payment or printed source");
    let payment = raw["payment"].as_object().ok_or_else(invalid)?;
    if raw["source_zone"].as_str() != Some("graveyard")
        || !has_exact_keys(payment, &["schema_version", "discard_count"])
        || !is_version_one(&payment["schema_version"])
        || !require_exact_capability_set(ability, GRAVEYARD_DISCARD_CAPS)
        || ability.template_id() != Some("self-graveyard-fixed-discard-v1")
    {
        return Err(invalid());
    }
    let count = exact_u16(&payment["discard_count"], label)?;
    let quantity = match count {
        1 => "a card",
        2 => "two cards",
        _ => return Err(invalid()),
    };
    let text = format!("You may cast this card from your graveyard by discarding {quantity} in addition to paying its other costs.");
    let (start, end, line) = source_span(ability).ok_or_else(invalid)?;
    verify_front_source_line(ctx, ability, line, &text, label)?;
    if char_slice(&ctx.face.ok_or_else(invalid)?.oracle_text, start, end) != Some(text.as_str()) {
        return Err(invalid());
    }
    wrap_permission(CastPermission::GraveyardDiscard { count })
}

pub(super) fn lower_self_public_cast(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    let face = ctx.face.ok_or_else(|| {
        LoweringError::native("Public-zone cast permission must bind its exact source and face")
    })?;
    let (start, end, line) = source_span(ability).ok_or_else(|| {
        LoweringError::native("Public-zone cast permission must bind its exact source and face")
    })?;
    let slice = char_slice(&face.oracle_text, start, end).ok_or_else(|| {
        LoweringError::native("Public-zone cast permission must bind its exact source and face")
    })?;
    if line == 0
        || ability.ability_id != format!("static:front:n{line}")
        || ability.event != SELF_PUBLIC_ZONE_CAST_EVENT
        || ability.active_zone != "all"
        || ability.template_id() != Some(SELF_PUBLIC_ZONE_CAST_TEMPLATE_ID)
        || !require_exact_capability_set(ability, &[SELF_PUBLIC_ZONE_CAST_CAPABILITY])
    {
        return Err(LoweringError::native(
            "Public-zone cast permission must bind its exact source and face",
        ));
    }
    if !has_exact_keys(
        descriptor,
        &[
            "handler_id",
            "schema_version",
            "event",
            "source_zones",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
        ],
    ) || descriptor["handler_id"].as_str() != Some(SELF_PUBLIC_ZONE_CAST_HANDLER_ID)
        || !is_version_one(&descriptor["schema_version"])
        || descriptor["event"].as_str() != Some(SELF_PUBLIC_ZONE_CAST_EVENT)
        || !exact_bool(
            &descriptor[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD],
            "self public cast",
        )?
    {
        return Err(LoweringError::native(
            "Self public-zone casting permission identity changed",
        ));
    }
    let raw_zones = descriptor["source_zones"].as_array().ok_or_else(|| {
        LoweringError::native("Self casting requires distinct canonical public source zones")
    })?;
    if raw_zones.is_empty() || raw_zones.len() > 2 {
        return Err(LoweringError::native(
            "Self casting requires distinct canonical public source zones",
        ));
    }
    let mut zone_names = Vec::with_capacity(raw_zones.len());
    for raw in raw_zones {
        let name = exact_str(raw, "source_zones entry")?;
        if !matches!(name, "graveyard" | "exile") {
            return Err(LoweringError::native(
                "Self casting requires distinct canonical public source zones",
            ));
        }
        zone_names.push(name);
    }
    let mut sorted = zone_names.clone();
    sorted.sort_unstable();
    sorted.dedup();
    if sorted != zone_names {
        return Err(LoweringError::native(
            "Self casting requires distinct canonical public source zones",
        ));
    }
    let zones: Vec<Zone> = zone_names
        .into_iter()
        .map(|name| match name {
            "exile" => Zone::Exile,
            _ => Zone::Graveyard,
        })
        .collect();
    let (material, requires_max_speed) = slice.trim().strip_prefix("Max speed — ")
        .map_or((slice, false), |body| (body, true));
    if parse_self_public_zones_from_text(material).as_deref() != Some(zones.as_slice())
        || requires_max_speed && (ctx.schema_version != 6 || zones != [Zone::Graveyard]
            || face.type_line.split('—').next().is_some_and(|types|
                types.split_whitespace().any(|word| word.eq_ignore_ascii_case("land"))))
    {
        return Err(LoweringError::native(
            "Public-zone cast permission does not match its source line",
        ));
    }
    wrap_permission(CastPermission::PrintedPublicZones { zones, requires_max_speed })
}

pub(super) fn lower_top_of_library(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[TOP_OF_LIBRARY_HANDLER_ID],
        Some(SELF_PUBLIC_ZONE_CAST_EVENT),
        Some("battlefield"),
        &[TOP_OF_LIBRARY_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    if !has_exact_keys(
        checked,
        &["handler_id", "schema_version", "event", "filter"],
    ) || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some(SELF_PUBLIC_ZONE_CAST_EVENT)
    {
        return Err(LoweringError::native(
            "PlayFromTopOfLibrary requires a closed v1 carrier",
        ));
    }
    let filter_str = exact_str(&checked["filter"], "PlayFromTopOfLibrary filter")?;
    let filter = match filter_str {
        "any" => TopOfLibraryFilter::Any,
        "lands" => TopOfLibraryFilter::Lands,
        "nonland" => TopOfLibraryFilter::Nonland,
        "spell" => TopOfLibraryFilter::Spell,
        other => {
            let card_type = card_type_from_name(other).ok_or_else(|| {
                LoweringError::native(format!(
                    "PlayFromTopOfLibrary filter {other:?} is outside the closed family"
                ))
            })?;
            TopOfLibraryFilter::CardType { card_type }
        }
    };
    wrap_permission(CastPermission::PlayFromTopOfLibrary { filter })
}

pub(super) const LIBRARY_TOP_QUERY_KEYS: &[&str] = &[
    "colors_all",
    "colors_any",
    "controller",
    "exclude_ref",
    "excluded_types",
    "include_phased_out",
    "keywords_all",
    "known_to_actor",
    "owner",
    "subtypes_all",
    "supertypes_all",
    "tapped",
    "token",
    "types_all",
    "types_any",
    "zones",
];

pub(super) fn empty_filtered_top_of_library() -> TopOfLibraryFilter {
    TopOfLibraryFilter::Filtered {
        types_all: Vec::new(),
        types_any: Vec::new(),
        subtypes_all: Vec::new(),
        subtypes_any: Vec::new(),
        supertypes_all: Vec::new(),
        keywords_all: Vec::new(),
        keywords_any: Vec::new(),
        allow_lands: false,
        exclude_lands: false,
        historic: false,
    }
}

pub(super) fn parse_library_top_query_base(value: &Value) -> Option<&Map<String, Value>> {
    let query = value.as_object()?;
    if !has_exact_keys(query, LIBRARY_TOP_QUERY_KEYS) {
        return None;
    }
    let always_empty = ["colors_all", "colors_any", "zones"]
        .iter()
        .all(|key| query[*key].as_array().is_some_and(Vec::is_empty));
    let null_fields = [
        "controller",
        "exclude_ref",
        "known_to_actor",
        "owner",
        "tapped",
        "token",
    ]
    .iter()
    .all(|key| query[*key].is_null());
    if !always_empty || !null_fields || query["include_phased_out"].as_bool() != Some(false) {
        return None;
    }
    Some(query)
}

pub(super) fn is_empty_array_field(query: &Map<String, Value>, key: &str) -> bool {
    query[key].as_array().is_some_and(Vec::is_empty)
}

pub(super) fn has_only_string_array_field(query: &Map<String, Value>, key: &str, expected: &[&str]) -> bool {
    let Some(arr) = query[key].as_array() else {
        return false;
    };
    arr.len() == expected.len()
        && expected
            .iter()
            .zip(arr.iter())
            .all(|(want, got)| got.as_str() == Some(*want))
}

pub(super) fn is_unqualified_land_query(value: &Value) -> bool {
    let Some(query) = parse_library_top_query_base(value) else {
        return false;
    };
    has_only_string_array_field(query, "types_all", &["land"])
        && [
            "excluded_types",
            "keywords_all",
            "subtypes_all",
            "supertypes_all",
            "types_any",
        ]
        .iter()
        .all(|key| is_empty_array_field(query, key))
}

pub(super) fn is_snow_land_query(value: &Value) -> bool {
    let Some(query) = parse_library_top_query_base(value) else {
        return false;
    };
    has_only_string_array_field(query, "types_all", &["land"])
        && has_only_string_array_field(query, "supertypes_all", &["snow"])
        && [
            "excluded_types",
            "keywords_all",
            "subtypes_all",
            "types_any",
        ]
        .iter()
        .all(|key| is_empty_array_field(query, key))
}

#[derive(Debug, Eq, PartialEq)]
pub(super) enum HistoricComponent {
    Artifact,
    Legendary,
    Saga,
}

pub(super) fn parse_historic_land_component(value: &Value) -> Option<HistoricComponent> {
    let query = parse_library_top_query_base(value)?;
    if !is_empty_array_field(query, "excluded_types")
        || !is_empty_array_field(query, "keywords_all")
        || !is_empty_array_field(query, "types_any")
    {
        return None;
    }
    if has_only_string_array_field(query, "types_all", &["artifact", "land"])
        && is_empty_array_field(query, "supertypes_all")
        && is_empty_array_field(query, "subtypes_all")
    {
        Some(HistoricComponent::Artifact)
    } else if has_only_string_array_field(query, "types_all", &["land"])
        && has_only_string_array_field(query, "supertypes_all", &["legendary"])
        && is_empty_array_field(query, "subtypes_all")
    {
        Some(HistoricComponent::Legendary)
    } else if has_only_string_array_field(query, "types_all", &["land"])
        && is_empty_array_field(query, "supertypes_all")
        && has_only_string_array_field(query, "subtypes_all", &["saga"])
    {
        Some(HistoricComponent::Saga)
    } else {
        None
    }
}

pub(super) fn parse_historic_spell_component(value: &Value) -> Option<HistoricComponent> {
    let query = parse_library_top_query_base(value)?;
    if !has_only_string_array_field(query, "excluded_types", &["land"])
        || !is_empty_array_field(query, "keywords_all")
        || !is_empty_array_field(query, "types_any")
    {
        return None;
    }
    if has_only_string_array_field(query, "types_all", &["artifact"])
        && is_empty_array_field(query, "supertypes_all")
        && is_empty_array_field(query, "subtypes_all")
    {
        Some(HistoricComponent::Artifact)
    } else if is_empty_array_field(query, "types_all")
        && has_only_string_array_field(query, "supertypes_all", &["legendary"])
        && is_empty_array_field(query, "subtypes_all")
    {
        Some(HistoricComponent::Legendary)
    } else if is_empty_array_field(query, "types_all")
        && is_empty_array_field(query, "supertypes_all")
        && has_only_string_array_field(query, "subtypes_all", &["saga"])
    {
        Some(HistoricComponent::Saga)
    } else {
        None
    }
}

pub(super) fn has_all_historic_components<F>(queries: &[Value], parse: F) -> bool
where
    F: Fn(&Value) -> Option<HistoricComponent>,
{
    if queries.len() != 3 {
        return false;
    }
    let mut seen = [false; 3];
    for query in queries {
        let idx = match parse(query) {
            Some(HistoricComponent::Artifact) => 0,
            Some(HistoricComponent::Legendary) => 1,
            Some(HistoricComponent::Saga) => 2,
            None => return false,
        };
        if seen[idx] {
            return false;
        }
        seen[idx] = true;
    }
    seen.into_iter().all(|present| present)
}

#[derive(Debug, Eq, PartialEq)]
pub(super) enum SpellQueryShape {
    Unqualified,
    SingleType(CardType),
    TypesAny(Vec<CardType>),
    SingleSubtype(String),
    SingleSupertype(String),
    SingleKeyword(Keyword),
}

pub(super) fn parse_normalized_token(raw: &str) -> Option<String> {
    let trimmed = raw.trim();
    if trimmed.is_empty() || trimmed != raw || raw.to_ascii_lowercase() != raw {
        return None;
    }
    Some(raw.to_string())
}

pub(super) fn parse_spell_query_shape(value: &Value) -> Option<SpellQueryShape> {
    let query = parse_library_top_query_base(value)?;
    if !has_only_string_array_field(query, "excluded_types", &["land"]) {
        return None;
    }
    let types_all = query["types_all"].as_array()?;
    let types_any = query["types_any"].as_array()?;
    let subtypes_all = query["subtypes_all"].as_array()?;
    let supertypes_all = query["supertypes_all"].as_array()?;
    let keywords_all = query["keywords_all"].as_array()?;

    let non_empty_count = usize::from(!types_all.is_empty())
        + usize::from(!types_any.is_empty())
        + usize::from(!subtypes_all.is_empty())
        + usize::from(!supertypes_all.is_empty())
        + usize::from(!keywords_all.is_empty());

    match non_empty_count {
        0 => Some(SpellQueryShape::Unqualified),
        1 if types_all.len() == 1 => {
            let card_type = card_type_from_name(types_all[0].as_str()?)?;
            if card_type == CardType::Land {
                return None;
            }
            Some(SpellQueryShape::SingleType(card_type))
        }
        1 if !types_any.is_empty() => {
            let mut out = Vec::with_capacity(types_any.len());
            for item in types_any {
                let card_type = card_type_from_name(item.as_str()?)?;
                if card_type == CardType::Land || out.contains(&card_type) {
                    return None;
                }
                out.push(card_type);
            }
            Some(SpellQueryShape::TypesAny(out))
        }
        1 if subtypes_all.len() == 1 => {
            let token = parse_normalized_token(subtypes_all[0].as_str()?)?;
            Some(SpellQueryShape::SingleSubtype(token))
        }
        1 if supertypes_all.len() == 1 => {
            let token = parse_normalized_token(supertypes_all[0].as_str()?)?;
            Some(SpellQueryShape::SingleSupertype(token))
        }
        1 if keywords_all.len() == 1 => {
            let keyword = keyword_from_name(keywords_all[0].as_str()?)?;
            Some(SpellQueryShape::SingleKeyword(keyword))
        }
        _ => None,
    }
}

pub(super) fn lower_library_top_action(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[LIBRARY_TOP_ACTION_HANDLER_ID],
        Some("action.permission"),
        Some("battlefield"),
        &[LIBRARY_TOP_ACTION_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    if !has_exact_keys(
        checked,
        &[
            "event",
            "handler_id",
            "land_queries",
            "schema_version",
            "spell_queries",
        ],
    ) || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("action.permission")
    {
        return Err(LoweringError::native(
            "library-top-action permission requires a closed v1 carrier",
        ));
    }
    let spell_queries = checked["spell_queries"].as_array().ok_or_else(|| {
        LoweringError::native("library-top-action spell_queries must be an array")
    })?;
    let land_queries = checked["land_queries"]
        .as_array()
        .ok_or_else(|| LoweringError::native("library-top-action land_queries must be an array"))?;
    let unsupported = || {
        LoweringError::native(
            "library-top-action query shape is outside the closed TopOfLibraryFilter family",
        )
    };
    let filter = match (land_queries.as_slice(), spell_queries.as_slice()) {
        ([land], []) if is_unqualified_land_query(land) => TopOfLibraryFilter::Lands,
        (lands, spells)
            if has_all_historic_components(lands, parse_historic_land_component)
                && has_all_historic_components(spells, parse_historic_spell_component) =>
        {
            let mut filter = empty_filtered_top_of_library();
            if let TopOfLibraryFilter::Filtered {
                allow_lands,
                historic,
                ..
            } = &mut filter
            {
                *allow_lands = true;
                *historic = true;
            }
            filter
        }
        ([land], [spell]) if is_snow_land_query(land) => match parse_spell_query_shape(spell) {
            Some(SpellQueryShape::SingleSupertype(supertype)) if supertype == "snow" => {
                let mut filter = empty_filtered_top_of_library();
                if let TopOfLibraryFilter::Filtered {
                    supertypes_all,
                    allow_lands,
                    ..
                } = &mut filter
                {
                    supertypes_all.push(supertype);
                    *allow_lands = true;
                }
                filter
            }
            _ => return Err(unsupported()),
        },
        ([land], [spell]) if is_unqualified_land_query(land) => {
            match parse_spell_query_shape(spell) {
                Some(SpellQueryShape::Unqualified) => TopOfLibraryFilter::Any,
                Some(SpellQueryShape::SingleType(card_type)) => {
                    let mut filter = empty_filtered_top_of_library();
                    if let TopOfLibraryFilter::Filtered {
                        types_all,
                        allow_lands,
                        ..
                    } = &mut filter
                    {
                        types_all.push(card_type);
                        *allow_lands = true;
                    }
                    filter
                }
                Some(SpellQueryShape::SingleSubtype(subtype)) => {
                    let mut filter = empty_filtered_top_of_library();
                    if let TopOfLibraryFilter::Filtered {
                        subtypes_all,
                        allow_lands,
                        ..
                    } = &mut filter
                    {
                        subtypes_all.push(subtype);
                        *allow_lands = true;
                    }
                    filter
                }
                _ => return Err(unsupported()),
            }
        }
        ([], [spell]) => match parse_spell_query_shape(spell) {
            Some(SpellQueryShape::Unqualified) => TopOfLibraryFilter::Nonland,
            Some(SpellQueryShape::SingleType(card_type)) => {
                TopOfLibraryFilter::CardType { card_type }
            }
            Some(SpellQueryShape::TypesAny(types)) => {
                let mut filter = empty_filtered_top_of_library();
                if let TopOfLibraryFilter::Filtered {
                    types_any,
                    exclude_lands,
                    ..
                } = &mut filter
                {
                    *types_any = types;
                    *exclude_lands = true;
                }
                filter
            }
            Some(SpellQueryShape::SingleSubtype(subtype)) => {
                let mut filter = empty_filtered_top_of_library();
                if let TopOfLibraryFilter::Filtered {
                    subtypes_all,
                    exclude_lands,
                    ..
                } = &mut filter
                {
                    subtypes_all.push(subtype);
                    *exclude_lands = true;
                }
                filter
            }
            Some(SpellQueryShape::SingleSupertype(supertype)) => {
                let mut filter = empty_filtered_top_of_library();
                if let TopOfLibraryFilter::Filtered {
                    supertypes_all,
                    exclude_lands,
                    ..
                } = &mut filter
                {
                    supertypes_all.push(supertype);
                    *exclude_lands = true;
                }
                filter
            }
            Some(SpellQueryShape::SingleKeyword(keyword)) => {
                let mut filter = empty_filtered_top_of_library();
                if let TopOfLibraryFilter::Filtered {
                    keywords_all,
                    exclude_lands,
                    ..
                } = &mut filter
                {
                    keywords_all.push(keyword);
                    *exclude_lands = true;
                }
                filter
            }
            None => return Err(unsupported()),
        },
        ([], [subtype, noncreature])
            if matches!(parse_spell_query_shape(subtype),
                Some(SpellQueryShape::SingleSubtype(s)) if s == "spider")
                && parse_library_top_query_base(noncreature).is_some_and(|q| {
                    has_only_string_array_field(q, "excluded_types", &["creature", "land"])
                        && ["types_all", "types_any", "subtypes_all", "supertypes_all", "keywords_all"]
                            .iter().all(|key| is_empty_array_field(q, key))
                }) => TopOfLibraryFilter::NoncreatureOrSpider,
        ([], spells) if spells.len() >= 2 => {
            let mut subtypes = Vec::with_capacity(spells.len());
            let mut keywords = Vec::with_capacity(spells.len());
            let mut all_subtypes = true;
            let mut all_keywords = true;
            for spell in spells {
                match parse_spell_query_shape(spell) {
                    Some(SpellQueryShape::SingleSubtype(s)) => {
                        all_keywords = false;
                        if subtypes.contains(&s) {
                            return Err(unsupported());
                        }
                        subtypes.push(s);
                    }
                    Some(SpellQueryShape::SingleKeyword(k)) => {
                        all_subtypes = false;
                        if keywords.contains(&k) {
                            return Err(unsupported());
                        }
                        keywords.push(k);
                    }
                    _ => return Err(unsupported()),
                }
            }
            let mut filter = empty_filtered_top_of_library();
            if all_subtypes {
                if let TopOfLibraryFilter::Filtered {
                    subtypes_any,
                    exclude_lands,
                    ..
                } = &mut filter
                {
                    *subtypes_any = subtypes;
                    *exclude_lands = true;
                }
                filter
            } else if all_keywords {
                if let TopOfLibraryFilter::Filtered {
                    keywords_any,
                    exclude_lands,
                    ..
                } = &mut filter
                {
                    *keywords_any = keywords;
                    *exclude_lands = true;
                }
                filter
            } else {
                return Err(unsupported());
            }
        }
        _ => return Err(unsupported()),
    };
    wrap_permission(CastPermission::PlayFromTopOfLibrary { filter })
}

pub(super) fn lower_declare_attackers_restriction(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[DECLARE_ATTACKERS_RESTRICTION_HANDLER_ID],
        Some("cast.restriction"),
        Some("playable"),
        &[DECLARE_ATTACKERS_RESTRICTION_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    if !has_exact_keys(
        checked,
        &["event", "handler_id", "restriction", "schema_version"],
    ) || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("cast.restriction")
    {
        return Err(LoweringError::native(
            "declare-attackers cast restriction requires a closed v1 carrier",
        ));
    }
    let restriction = checked["restriction"].as_object().ok_or_else(|| {
        LoweringError::native("declare-attackers cast restriction descriptor must be an object")
    })?;
    if !has_exact_keys(restriction, &["require_attacked", "schema_version"])
        || !is_version_one(&restriction["schema_version"])
    {
        return Err(LoweringError::native(
            "declare-attackers cast restriction requires closed v1 fields",
        ));
    }
    let require_attacked = exact_bool(
        &restriction["require_attacked"],
        "declare-attackers cast restriction require_attacked",
    )?;
    wrap_permission(CastPermission::RestrictedWindow {
        window: CastRestriction::DeclareAttackers { require_attacked },
    })
}

pub(super) fn lower_self_cast_restriction(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[SELF_CAST_RESTRICTION_HANDLER_ID],
        Some("cast.restriction"),
        Some("playable"),
        &[SELF_CAST_RESTRICTION_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    if !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("cast.restriction")
    {
        return Err(LoweringError::native(
            "self-cast restriction requires a closed v1 carrier",
        ));
    }
    let cond = checked
        .get("source_condition")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native("self-cast restriction source_condition must be an object")
        })?;
    let cond_kind = exact_str(&cond["kind"], "self-cast restriction source_condition.kind")?;
    let version = checked
        .get("intrinsic_condition_version")
        .and_then(Value::as_u64);
    if version == Some(4) && cond_kind == "opponent_upkeep_window" {
        if !has_exact_keys(
            checked,
            &[
                "event",
                "handler_id",
                "intrinsic_condition_version",
                "schema_version",
                "source_condition",
            ],
        ) || !has_exact_keys(cond, &["kind", "schema_version", "window"])
            || !is_version_one(&cond["schema_version"])
        {
            return Err(LoweringError::native(
                "opponent_upkeep_window cast restriction requires closed v1 fields",
            ));
        }
        let window = match exact_str(&cond["window"], "opponent_upkeep_window window")? {
            "entire_turn" => CastRestriction::OpponentTurn,
            "during_upkeep" => CastRestriction::DuringOpponentUpkeep,
            "after_upkeep" => CastRestriction::AfterOpponentUpkeep,
            other => {
                return Err(LoweringError::native(format!(
                    "opponent_upkeep_window window {other:?} is outside the closed family"
                )));
            }
        };
        return wrap_permission(CastPermission::RestrictedWindow { window });
    }
    if let Some(window) = static_rules::lower_extended_self_cast_restriction(
        &Value::Object(checked.clone()),
        cond,
        cond_kind,
        version,
    )? {
        return wrap_permission(CastPermission::RestrictedWindow { window });
    }
    Err(LoweringError::native(format!(
        "self-cast restriction source_condition {cond_kind:?} (version {version:?}) is not yet represented on CastRestriction"
    )))
}

pub(super) fn lower_cast_from_exile(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[CAST_FROM_EXILE_HANDLER_ID],
        Some(SELF_PUBLIC_ZONE_CAST_EVENT),
        Some("all"),
        &[CAST_FROM_EXILE_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    if !has_exact_keys(
        checked,
        &[
            "handler_id",
            "schema_version",
            "event",
            "timing",
            "mana_cost",
        ],
    ) || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some(SELF_PUBLIC_ZONE_CAST_EVENT)
    {
        return Err(LoweringError::native(
            "CastFromExile requires a closed v1 carrier",
        ));
    }
    let timing = match exact_str(&checked["timing"], "CastFromExile timing")? {
        "normal" => ExileCastTiming::Normal,
        "until_end_of_turn" => ExileCastTiming::UntilEndOfTurn,
        "next_turn" => ExileCastTiming::NextTurn,
        "while_exiled" => ExileCastTiming::WhileExiled,
        "may_play_land" => ExileCastTiming::MayPlayLand,
        other => {
            return Err(LoweringError::native(format!(
                "CastFromExile timing {other:?} is outside the closed family"
            )));
        }
    };
    let mana = match &checked["mana_cost"] {
        Value::Null => None,
        raw => Some(checked_mana_vector(raw, true, "CastFromExile")?),
    };
    wrap_permission(CastPermission::CastFromExile { timing, mana })
}

