//! Printed card and face validation shared by lowering and finalization.

use std::collections::BTreeSet;

use _np_rules_native::game::artifacts::{
    AbilityDefinition, AbilityKind, CardFaceDefinition, CardLayout, CardType, Keyword,
    ManaColor, ManaCost,
};
use serde_json::Value;

use super::context::{LoweringContext, LoweringError, LoweringResult};
use super::input::{CardProgram, CardRecord, FaceIR};
use super::{battles_vehicles, cases, context, costs, input, layouts_extra, saga, transform_layouts};

const MULTI_FACE_LAYOUTS: &[&str] = &[
    "transform",
    "modal_dfc",
    "split",
    "adventure",
    "flip",
    "prepare",
];

pub(super) struct ParsedHeader {
    pub(super) primary_face_id: String,
    pub(super) layout: CardLayout,
    pub(super) secondary_face: Option<CardFaceDefinition>,
    pub(super) secondary_complex_symbols: Vec<String>,
    pub(super) secondary_variable_stats: Option<transform_layouts::ParsedFaceHeader>,
    pub(super) card_types: Vec<CardType>,
    pub(super) subtypes: Vec<String>,
    pub(super) legendary: bool,
    pub(super) basic: bool,
    pub(super) snow: bool,
    pub(super) world: bool,
    pub(super) is_land: bool,
    pub(super) is_spell_form: bool,
    pub(super) is_creature: bool,
    pub(super) is_saga: bool,
    pub(super) mana_cost: Option<ManaCost>,
    pub(super) complex_symbols: Vec<String>,
    pub(super) colors: Vec<ManaColor>,
    pub(super) color_identity: Vec<ManaColor>,
    pub(super) power: Option<String>,
    pub(super) toughness: Option<String>,
}

fn validate_multi_face_header<'a>(
    record: &'a CardRecord,
    program: &'a CardProgram,
    schema_version: u16,
) -> LoweringResult<&'a FaceIR> {
    if program.faces.len() < 2 {
        return Err(LoweringError::native(format!(
            "multi-face layout {:?} is missing secondary face metadata in card program",
            record.layout
        )));
    }
    if record.faces.is_empty() {
        return Err(LoweringError::native(format!(
            "multi-face layout {:?} is missing printed face metadata on card record",
            record.layout
        )));
    }

    let mut program_face_ids = BTreeSet::new();
    for face in &program.faces {
        let fid = face.face_id.trim();
        if fid.is_empty() || !program_face_ids.insert(fid) {
            return Err(LoweringError::native(format!(
                "multi-face layout {:?} has empty or duplicate program face_id {:?}",
                record.layout, face.face_id
            )));
        }
        if face.name.trim().is_empty() || face.type_line.trim().is_empty() {
            return Err(LoweringError::native(format!(
                "multi-face layout {:?} face {fid:?} is missing name or type_line metadata",
                record.layout
            )));
        }
    }

    let mut record_face_ids = BTreeSet::new();
    for face in &record.faces {
        let fid = face.face_id.trim();
        if fid.is_empty() || !record_face_ids.insert(fid) {
            return Err(LoweringError::native(format!(
                "multi-face layout {:?} has empty or duplicate printed face_id {:?}",
                record.layout, face.face_id
            )));
        }
        if face.name.trim().is_empty() || face.type_line.trim().is_empty() {
            return Err(LoweringError::native(format!(
                "multi-face layout {:?} printed face {fid:?} is missing name or type_line metadata",
                record.layout
            )));
        }
    }

    if program_face_ids != record_face_ids {
        return Err(LoweringError::native(format!(
            "multi-face layout {:?} printed faces {:?} do not match program faces {:?}",
            record.layout, record_face_ids, program_face_ids
        )));
    }

    let primary_face = if record.layout == "split" {
        layouts_extra::validate_split_faces(record, program, schema_version)?.left.face
    } else if record.layout == "prepare" {
        layouts_extra::validate_prepare_faces(record, program, schema_version)?
            .primary
            .face
    } else if transform_layouts::TwoFaceLayout::parse(&record.layout).is_some() {
        transform_layouts::resolve_two_face_pair(record, program)?.primary_program
    } else {
        return Err(LoweringError::native(format!(
            "multi-face layout {:?} lacks a verified primary face",
            record.layout
        )));
    };
    let primary_id = primary_face.face_id.as_str();

    // Fail closed if any ability lacks an explicit verified face_id or references an unknown face.
    let mut secondary_ability_faces = BTreeSet::new();
    for ability in &program.abilities {
        match ability.resolved_face_id() {
            Some(fid) if fid == primary_id => {}
            Some(fid) if program_face_ids.contains(fid) => {
                secondary_ability_faces.insert(fid);
            }
            Some(fid) => {
                return Err(LoweringError::native(format!(
                    "ability {:?} on multi-face layout {:?} references unknown face_id {fid:?}",
                    ability.key, record.layout
                )));
            }
            None => {
                return Err(LoweringError::native(format!(
                    "ability {:?} on multi-face layout {:?} lacks an explicit verified face_id",
                    ability.key, record.layout
                )));
            }
        }
    }

    // Fail closed if any secondary face carries oracle text with zero compiled abilities, or residuals.
    for face in &program.faces {
        if face.face_id == primary_id {
            continue;
        }
        let sec_text = if !face.oracle_text.trim().is_empty() {
            face.oracle_text.trim()
        } else {
            record
                .faces
                .iter()
                .find(|rf| rf.face_id == face.face_id)
                .map(|rf| rf.oracle_text.trim())
                .unwrap_or("")
        };
        if !sec_text.is_empty() && !secondary_ability_faces.contains(face.face_id.as_str()) {
            return Err(LoweringError::native(format!(
                "secondary face {:?} in layout {:?} carries unlowered oracle text",
                face.face_id, record.layout
            )));
        }
    }
    for residual in &program.residuals {
        if let Some(fid) = residual.get("face_id").and_then(Value::as_str) {
            if fid != primary_id {
                return Err(LoweringError::upstream(format!(
                    "secondary face {fid:?} in layout {:?} carries an uncompiled residual",
                    record.layout
                )));
            }
        }
    }

    Ok(primary_face)
}

fn is_allowed_card_type_combination(
    card_types: &[CardType],
    is_land: bool,
    is_spell_form: bool,
    basic: bool,
    schema_version: u16,
) -> Result<(), &'static str> {
    if card_types.is_empty() {
        return Err("printed card type header is empty");
    }
    if basic && !is_land {
        return Err("unsupported card type combination");
    }
    if card_types == [CardType::Kindred] {
        return Err("unsupported card type combination");
    }
    if is_spell_form && card_types.len() != 1 {
        let kindred_spell_v6 =
            schema_version >= 6 && card_types.len() == 2 && card_types.contains(&CardType::Kindred);
        if !kindred_spell_v6 {
            return Err("unsupported card type combination");
        }
    }
    if is_land && card_types.len() != 1 {
        let compound_land_v6 = schema_version >= 6
            && (card_types == [CardType::Land, CardType::Artifact]
                || card_types == [CardType::Land, CardType::Enchantment]
                || card_types == [CardType::Land, CardType::Creature]);
        if !compound_land_v6 {
            return Err("unsupported card type combination");
        }
    }
    Ok(())
}

fn parse_secondary_stat(
    raw: Option<&str>,
    axis: &str,
    face_id: &str,
) -> LoweringResult<Option<i32>> {
    match raw.map(str::trim).filter(|s| !s.is_empty()) {
        None => Ok(None),
        Some(text) => text.parse::<i32>().map(Some).map_err(|_| {
            LoweringError::native(format!(
                "secondary face {face_id:?} {axis} {text:?} requires a fixed integer value"
            ))
        }),
    }
}

fn parse_secondary_counter(
    raw: Option<&str>,
    axis: &str,
    face_id: &str,
) -> LoweringResult<Option<u32>> {
    match raw.map(str::trim).filter(|s| !s.is_empty()) {
        None => Ok(None),
        Some(text) => text.parse::<u32>().map(Some).map_err(|_| {
            LoweringError::native(format!(
                "secondary face {face_id:?} {axis} {text:?} requires a non-negative integer value"
            ))
        }),
    }
}

fn parse_secondary_keywords(raw: &[String], face_id: &str) -> LoweringResult<Vec<Keyword>> {
    let mut keywords = Vec::new();
    for tag in raw {
        let trimmed = tag.trim();
        if trimmed.is_empty() {
            continue;
        }
        let keyword = context::keyword_from_name(trimmed).ok_or_else(|| {
            LoweringError::native(format!(
                "secondary face {face_id:?} carries unsupported keyword {trimmed:?}"
            ))
        })?;
        if !keywords.contains(&keyword) {
            keywords.push(keyword);
        }
    }
    keywords.sort();
    Ok(keywords)
}

fn build_secondary_face_from_two_face(
    sec: &transform_layouts::ParsedFaceHeader,
    defer_variable_stats: bool,
) -> LoweringResult<CardFaceDefinition> {
    let parse = |raw: Option<&str>, axis| {
        if defer_variable_stats && raw.is_some_and(|value| parse_star_offset(value).is_some()) {
            Ok(None)
        } else {
            parse_secondary_stat(raw, axis, &sec.face_id)
        }
    };
    let power = parse(sec.power.as_deref(), "power")?;
    let toughness = parse(sec.toughness.as_deref(), "toughness")?;
    let keywords = parse_secondary_keywords(&sec.printed_keywords, &sec.face_id)?;
    Ok(CardFaceDefinition {
        face_id: sec.face_id.clone(),
        name: sec.name.clone(),
        card_types: sec.card_types.clone(),
        legendary: sec.legendary,
        basic: sec.basic,
        snow: sec.snow,
        world: sec.world,
        subtypes: sec.subtypes.clone(),
        power,
        toughness,
        loyalty: sec.loyalty,
        defense: sec.defense,
        keywords,
        colors: sec.colors.clone(),
        mana_cost: sec.mana_cost,
        aura_enchant: None,
        saga_final_chapter: None,
        abilities: Vec::new(),
    })
}

fn build_secondary_face_from_split(
    record: &CardRecord,
    right: &layouts_extra::ValidatedFaceHeader<'_>,
) -> LoweringResult<CardFaceDefinition> {
    let printed = record.faces.get(1).ok_or_else(|| {
        LoweringError::native("split layout is missing secondary printed face metadata")
    })?;
    let (supertypes, _, _) = input::parse_type_line(&right.face.type_line);
    let legendary = supertypes.iter().any(|s| s == "legendary");
    let basic = supertypes.iter().any(|s| s == "basic");
    let snow = supertypes.iter().any(|s| s == "snow");
    let world = supertypes.iter().any(|s| s == "world");
    let loyalty =
        parse_secondary_counter(printed.loyalty.as_deref(), "loyalty", &right.face.face_id)?;
    let defense =
        parse_secondary_counter(printed.defense.as_deref(), "defense", &right.face.face_id)?;
    let raw_keywords = if !printed.keywords.is_empty() {
        printed.keywords.as_slice()
    } else {
        right.face.keywords.as_slice()
    };
    let keywords = parse_secondary_keywords(raw_keywords, &right.face.face_id)?;
    Ok(CardFaceDefinition {
        face_id: right.face.face_id.trim().to_string(),
        name: right.face.name.trim().to_string(),
        card_types: right.card_types.clone(),
        legendary,
        basic,
        snow,
        world,
        subtypes: right.subtypes.clone(),
        power: right.power,
        toughness: right.toughness,
        loyalty,
        defense,
        keywords,
        colors: right.colors.clone(),
        mana_cost: right.mana_cost,
        aura_enchant: None,
        saga_final_chapter: None,
        abilities: Vec::new(),
    })
}

pub(super) fn secondary_header_view(
    primary: &ParsedHeader,
    secondary: &CardFaceDefinition,
) -> ParsedHeader {
    let is_land = secondary.card_types.contains(&CardType::Land);
    let is_spell_form = secondary.card_types.contains(&CardType::Instant)
        || secondary.card_types.contains(&CardType::Sorcery);
    let is_creature = secondary.card_types.contains(&CardType::Creature);
    let is_saga = secondary.subtypes.iter().any(|s| s == "saga");
    ParsedHeader {
        primary_face_id: secondary.face_id.clone(),
        layout: CardLayout::Single,
        secondary_face: None,
        secondary_complex_symbols: Vec::new(),
        secondary_variable_stats: None,
        card_types: secondary.card_types.clone(),
        subtypes: secondary.subtypes.clone(),
        legendary: secondary.legendary,
        basic: secondary.basic,
        snow: secondary.snow,
        world: secondary.world,
        is_land,
        is_spell_form,
        is_creature,
        is_saga,
        mana_cost: secondary.mana_cost,
        complex_symbols: primary.secondary_complex_symbols.clone(),
        colors: secondary.colors.clone(),
        color_identity: primary.color_identity.clone(),
        power: primary.secondary_variable_stats.as_ref().and_then(|face| face.power.clone())
            .or_else(|| secondary.power.map(|v| v.to_string())),
        toughness: primary.secondary_variable_stats.as_ref().and_then(|face| face.toughness.clone())
            .or_else(|| secondary.toughness.map(|v| v.to_string())),
    }
}

pub(super) fn validate_header(
    record: &CardRecord,
    program: &CardProgram,
    schema_version: u16,
) -> LoweringResult<ParsedHeader> {
    let is_multi_face = MULTI_FACE_LAYOUTS.contains(&record.layout.as_str());
    let mut secondary_variable_stats = None;
    let (
        primary_face_id,
        effective_type_line,
        effective_mana_cost,
        effective_power,
        effective_toughness,
        effective_loyalty,
        effective_defense,
        card_layout,
        secondary_face,
        secondary_complex_symbols,
    ) = if record.layout == "normal"
        || record.layout == "meld"
        || ((record.layout == "leveler"
            || record.layout == saga::SAGA_LAYOUT
            || layouts_extra::is_extra_single_face_layout(&record.layout))
            && schema_version >= 6)
    {
        if record.layout == "case" {
            cases::validate_program(record, program)?;
        }
        if !record.faces.is_empty()
            || program.faces.len() != 1
            || program.faces[0].face_id != "front"
        {
            return Err(LoweringError::native(format!(
                "unsupported printed card layout or face structure ({:?})",
                record.layout
            )));
        }
        (
            program.faces[0].face_id.clone(),
            record.type_line.as_str(),
            record.mana_cost.as_deref(),
            record.power.clone(),
            record.toughness.clone(),
            record.loyalty.as_deref(),
            record.defense.as_deref(),
            CardLayout::Single,
            None,
            Vec::new(),
        )
    } else if is_multi_face {
        let primary = validate_multi_face_header(record, program, schema_version)?;
        let (card_layout, secondary_face, secondary_complex_symbols) =
            if let Some(two_face_layout) = transform_layouts::TwoFaceLayout::parse(&record.layout) {
                let two_face_ctx = LoweringContext::new(record, program, schema_version);
                let (two_face_header, _partitioned) =
                    transform_layouts::extract_two_face_header(&two_face_ctx)?;
                let layout = match two_face_layout {
                    transform_layouts::TwoFaceLayout::Transform => CardLayout::Transform,
                    transform_layouts::TwoFaceLayout::ModalDfc => CardLayout::ModalDfc,
                    transform_layouts::TwoFaceLayout::Adventure => CardLayout::Adventure,
                    transform_layouts::TwoFaceLayout::Flip => CardLayout::Flip,
                };
                let parsed_secondary = two_face_header.secondary;
                let defer = schema_version >= 6 && (parsed_secondary.is_creature || parsed_secondary.is_vehicle)
                    && [parsed_secondary.power.as_deref(), parsed_secondary.toughness.as_deref()]
                        .into_iter().flatten().any(|value| parse_star_offset(value).is_some());
                let secondary = build_secondary_face_from_two_face(&parsed_secondary, defer)?;
                let symbols = parsed_secondary.complex_symbols.clone();
                secondary_variable_stats = defer.then_some(parsed_secondary);
                (layout, Some(secondary), symbols)
            } else if record.layout == "split" {
                let split = layouts_extra::validate_split_faces(record, program, schema_version)?;
                let secondary = build_secondary_face_from_split(record, &split.right)?;
                (
                    CardLayout::Split,
                    Some(secondary),
                    split.right.complex_symbols,
                )
            } else if record.layout == "prepare" {
                let prepare =
                    layouts_extra::validate_prepare_faces(record, program, schema_version)?;
                let secondary = build_secondary_face_from_split(record, &prepare.spell_face)?;
                (
                    CardLayout::Prepare,
                    Some(secondary),
                    prepare.spell_face.complex_symbols,
                )
            } else {
                (CardLayout::Single, None, Vec::new())
            };
        let meta = battles_vehicles::join_primary_face_meta(record, primary);
        (
            meta.face_id.to_string(),
            meta.type_line,
            meta.mana_cost,
            meta.power.map(str::to_string),
            meta.toughness.map(str::to_string),
            meta.loyalty,
            meta.defense,
            card_layout,
            secondary_face,
            secondary_complex_symbols,
        )
    } else {
        return Err(LoweringError::native(format!(
            "unsupported printed card layout or face structure ({:?})",
            record.layout
        )));
    };

    let (supertypes, raw_types, raw_subtypes) = input::parse_type_line(effective_type_line);

    // Reject duplicate supertypes/types explicitly.
    let mut seen_super = BTreeSet::new();
    for s in &supertypes {
        if !seen_super.insert(s.as_str()) {
            return Err(LoweringError::native(format!(
                "duplicate printed supertype {s:?}"
            )));
        }
    }
    let mut seen_types = BTreeSet::new();
    for t in &raw_types {
        if !seen_types.insert(t.as_str()) {
            return Err(LoweringError::native(format!(
                "duplicate printed card type {t:?}"
            )));
        }
    }

    let base_ctx = LoweringContext::new(record, program, schema_version);
    let card_types = base_ctx.parse_card_types(&raw_types)?;
    if card_types.is_empty() {
        return Err(LoweringError::native("printed card type header is empty"));
    }

    let is_planeswalker = card_types.contains(&CardType::Planeswalker);
    let is_battle = card_types.contains(&CardType::Battle);
    let is_land = card_types.contains(&CardType::Land);
    let is_creature = card_types.contains(&CardType::Creature);
    let is_spell_form =
        card_types.contains(&CardType::Instant) || card_types.contains(&CardType::Sorcery);

    if is_planeswalker && schema_version < 6 {
        return Err(LoweringError::native(
            "planeswalker requires schema-v6 with closed authored abilities",
        ));
    }
    if is_battle && schema_version < 6 {
        return Err(LoweringError::native(
            "battle requires schema-v6 with closed authored abilities",
        ));
    }
    if effective_loyalty.is_some() && !(schema_version >= 6 && is_planeswalker) {
        return Err(LoweringError::native(
            "loyalty value requires a schema-v6 planeswalker card form",
        ));
    }
    if effective_defense.is_some() && !(schema_version >= 6 && is_battle) {
        return Err(LoweringError::native(
            "defense value requires a schema-v6 battle card form",
        ));
    }

    let legendary = supertypes.iter().any(|s| s == "legendary");
    let basic = supertypes.iter().any(|s| s == "basic");
    let snow = supertypes.iter().any(|s| s == "snow");
    let world = supertypes.iter().any(|s| s == "world");

    for s in &supertypes {
        let supported = match s.as_str() {
            "basic" | "legendary" => true,
            "snow" => schema_version >= 5,
            "world" => schema_version >= 6 && card_types == [CardType::Enchantment],
            _ => false,
        };
        if !supported {
            return Err(LoweringError::native(format!(
                "unsupported printed supertype {s:?}"
            )));
        }
    }

    is_allowed_card_type_combination(&card_types, is_land, is_spell_form, basic, schema_version)
        .map_err(LoweringError::native)?;

    let mut subtypes = raw_subtypes;
    subtypes.sort();
    subtypes.dedup();
    let is_saga = subtypes.iter().any(|s| s == "saga");
    if is_saga && (schema_version < 6 || !card_types.contains(&CardType::Enchantment)) {
        return Err(LoweringError::native(
            "Saga requires schema-v6 with Enchantment card type",
        ));
    }
    if record.layout == saga::SAGA_LAYOUT {
        saga::validate_saga_layout_header(record, program, schema_version, &card_types, &subtypes)?;
    } else if is_saga {
        saga::reject_read_ahead(record, program)?;
    }

    let raw_mana = effective_mana_cost.unwrap_or("").trim();
    if record.layout == "meld" && !is_land && raw_mana.is_empty() {
        return Err(LoweringError::native(
            "meld result definition requires derivative catalog admission",
        ));
    }
    if is_land && !raw_mana.is_empty() {
        return Err(LoweringError::native(
            "land cannot carry a nonempty printed mana cost",
        ));
    }
    if !is_land && raw_mana.is_empty() && schema_version < 6 {
        return Err(LoweringError::native(
            "nonland card requires a nonempty printed mana cost",
        ));
    }

    // Use costs::parse_printed_mana_cost to strictly validate hybrid, 2-brid, Phyrexian,
    // snow, and X symbols while rejecting unknown or malformed symbols fail-closed.
    let (parsed_cost, complex_symbols) =
        costs::parse_printed_mana_cost((!raw_mana.is_empty()).then_some(raw_mana))?;
    if !complex_symbols.is_empty() {
        let x_only_v4 = schema_version >= 4 && complex_symbols.as_slice() == ["X"];
        if !x_only_v4 && schema_version < 6 {
            return Err(LoweringError::native(format!(
                "unsupported printed mana price {:?}",
                effective_mana_cost
            )));
        }
    }
    let mana_cost = if is_land || raw_mana.is_empty() {
        None
    } else {
        Some(parsed_cost)
    };

    let color_identity = LoweringContext::parse_colors(&record.color_identity, false)?;
    let colors = LoweringContext::parse_colors(&record.colors, false)?;
    if schema_version >= 2 && !colors.iter().all(|color| color_identity.contains(color)) {
        return Err(LoweringError::native("unsupported printed color identity"));
    }

    Ok(ParsedHeader {
        primary_face_id,
        layout: card_layout,
        secondary_face,
        secondary_complex_symbols,
        secondary_variable_stats,
        card_types,
        subtypes,
        legendary,
        basic,
        snow,
        world,
        is_land,
        is_spell_form,
        is_creature,
        is_saga,
        mana_cost,
        complex_symbols,
        colors,
        color_identity,
        power: effective_power,
        toughness: effective_toughness,
    })
}

pub(super) fn lower_spacecraft_printed_stats(
    header: &ParsedHeader,
    abilities: &[AbilityDefinition],
) -> LoweringResult<(Option<i32>, Option<i32>)> {
    let expected = (
        parse_stat(header.power.as_deref(), "power", abilities)?,
        parse_stat(header.toughness.as_deref(), "toughness", abilities)?,
    );
    let mut thresholds = abilities.iter().filter_map(|ability| {
        let AbilityKind::QualifiedContinuous { modifier } = &ability.kind else { return None };
        modifier.station_symbols.as_ref()
    }).flat_map(|symbols| &symbols.symbols)
        .filter(|symbol| symbol.power.is_some() || symbol.toughness.is_some());
    let valid = matches!(thresholds.next(), Some(symbol)
        if (symbol.power, symbol.toughness) == expected)
        && thresholds.next().is_none();
    if !valid {
        return Err(LoweringError::native(
            "printed Spacecraft stats require the matching Station creature threshold",
        ));
    }
    Ok(expected)
}

pub(super) fn lower_ordinary_printed_stats(
    header: &ParsedHeader,
    schema_version: u16,
    abilities: &[AbilityDefinition],
) -> LoweringResult<(Option<i32>, Option<i32>)> {
    let has_stats = header.power.is_some() || header.toughness.is_some();
    if header.is_creature || (has_stats && battles_vehicles::allows_printed_pt(
        header.is_creature, &header.card_types, &header.subtypes, schema_version,
    )) {
        return Ok((
            parse_stat(header.power.as_deref(), "power", abilities)?,
            parse_stat(header.toughness.as_deref(), "toughness", abilities)?,
        ));
    }
    if has_stats {
        return Err(LoweringError::native(
            "noncreature card cannot carry printed power or toughness",
        ));
    }
    Ok((None, None))
}

pub(super) fn parse_star_offset(value: &str) -> Option<i32> {
    if value == "*" {
        return Some(0);
    }
    if let Some(rest) = value.strip_prefix("*+") {
        if !rest.is_empty() && rest.bytes().all(|b| b.is_ascii_digit()) {
            return rest.parse::<i32>().ok();
        }
    }
    if let Some(rest) = value.strip_suffix("+*") {
        if !rest.is_empty() && rest.bytes().all(|b| b.is_ascii_digit()) {
            return rest.parse::<i32>().ok();
        }
    }
    None
}

pub(super) fn parse_stat(
    raw: Option<&str>,
    axis: &str,
    abilities: &[AbilityDefinition],
) -> LoweringResult<Option<i32>> {
    let value = raw.ok_or_else(|| {
        LoweringError::native(format!(
            "creature requires printed {axis} or an admitted stat definition"
        ))
    })?;
    if let Some(expected_offset) = parse_star_offset(value) {
        let has_definition = abilities.iter().any(|ability| {
            matches!(
                &ability.kind,
                AbilityKind::StatDefinition { definition }
                    if definition.offset == expected_offset
                        && ((axis == "power"
                            && definition.characteristic
                                == _np_rules_native::game::artifacts::EffectiveStat::Power)
                            || (axis == "toughness"
                                && definition.characteristic
                                    == _np_rules_native::game::artifacts::EffectiveStat::Toughness))
            )
        });
        if has_definition {
            return Ok(None);
        }
        if value == "*" {
            return Err(LoweringError::native(format!(
                "variable printed {axis} '*' lacks an admitted stat definition"
            )));
        }
        return Err(LoweringError::native(format!(
            "variable printed {axis} {value:?} lacks an admitted stat definition"
        )));
    }
    value
        .parse::<i32>()
        .map(Some)
        .map_err(|_| LoweringError::native(format!("invalid printed {axis} {value:?}")))
}
