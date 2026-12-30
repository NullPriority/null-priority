//! Rust V6 Lowering / Strict Projection / Gap-Ranking pipeline.
//!
//! Consumes captured `CardRecord` / `CardProgram` JSON (while `quorune/oracle_ir` stays in Python)
//! and lowers directly into `crate::game::artifacts::*` types with zero mirror structs.

pub mod activations;
pub mod attachments;
pub mod cast_permissions;
pub mod combat_restrictions;
pub mod context;
pub mod continuous;
pub mod costs;
pub mod damage_rules;
pub mod entry;
pub mod input;
pub mod instructions;
pub mod mana_rider;
pub mod predicates;
pub mod project;
pub mod quantities;
pub mod rank;
pub mod targets;
pub mod tokens;
pub mod triggers;

pub use context::{
    AbilityFinding, CardProjection, CardStatus, LoweringContext, LoweringError, LoweringResult,
};
pub use input::{AbilityIR, CardProgram, CardRecord, FaceIR};

use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationResult,
    ActivationSpec, ActivationTiming, AuraEnchant, CardDefinition, CardProvenance, CardType,
    CastPermission, CommanderPairingKind, CommanderPermission, CostSpec, Keyword,
    LibraryInstruction, ManaColor, ManaColorDomain, ManaCost, ManaOutput, ModeDefinition, ModeId,
    Operation, TargetRequirement, TokenDefinition, TriggerEvent,
};
use serde_json::Value;
use std::collections::BTreeSet;

/// Lower a captured `CardRecord` and `CardProgram` into a strict `CardProjection`.
///
/// Fails closed on unsupported layouts, faces, supertypes, types (including v5-gated
/// `Kindred`/`Tribal`), mana prices, colors, stats, or unlowered abilities.
pub fn lower_card_record(
    record: &CardRecord,
    program: &CardProgram,
    schema_version: u16,
) -> CardProjection {
    let mut findings = Vec::new();
    let mut derivatives: Vec<TokenDefinition> = Vec::new();

    let blocked = |status: CardStatus, issue: String, findings: Vec<AbilityFinding>| {
        CardProjection {
            oracle_id: record.oracle_id.clone(),
            name: record.name.clone(),
            status,
            card: None,
            derivatives: Vec::new(),
            findings,
            card_issue: Some(issue),
        }
    };

    let program_upstream = program.requires_arbiter || program.trust_level != "trusted";
    let header_status = if program_upstream {
        CardStatus::BlockedUpstream
    } else {
        CardStatus::BlockedNative
    };

    let header = match validate_header(record, program, schema_version) {
        Ok(header) => header,
        Err(error) => {
            let status = if error.upstream {
                CardStatus::BlockedUpstream
            } else {
                header_status
            };
            return blocked(status, error.message, findings);
        }
    };

    let base_ctx = LoweringContext::new(record, program, schema_version);
    let mut abilities: Vec<AbilityDefinition> = Vec::new();
    let mut printed_keywords: BTreeSet<Keyword> = BTreeSet::new();
    let mut pseudo_keywords: BTreeSet<String> = BTreeSet::new();
    let mut qualified_keyword_tags: BTreeSet<String> = BTreeSet::new();
    let mut aura_enchant: Option<AuraEnchant> = None;
    let mut implicit_spell_cost: Option<CostSpec> = None;

    for ability in &program.abilities {
        let mut finding = AbilityFinding {
            key: ability.key.clone(),
            ability_id: ability.ability_id.clone(),
            face_id: ability.resolved_face_id().map(str::to_string),
            line: ability.source_line(),
            event: ability.event.clone(),
            active_zone: ability.active_zone.clone(),
            template_id: ability.template_id().map(str::to_string),
            capabilities: {
                let mut caps = ability.capability_dependencies.clone();
                caps.sort();
                caps
            },
            effect_ops: ability.effect_ops(),
            handler_ids: ability.handler_ids(),
            status: CardStatus::BlockedNative,
            native_kind: None,
            native_ops: Vec::new(),
            keywords: Vec::new(),
            qualified_keyword_tags: Vec::new(),
            nonfunctional_ability_word: None,
            reason: None,
        };

        let ability_upstream =
            program_upstream || ability.requires_arbiter || ability.trust_level != "trusted";

        let lowered = lower_single_ability(
            &base_ctx,
            ability,
            &header,
            &mut aura_enchant,
            &mut implicit_spell_cost,
            &mut derivatives,
        );

        match lowered {
            Ok(outcome) => {
                finding.status = CardStatus::Lowered;
                finding.face_id = outcome.face_id;
                if !outcome.qualified_tags.is_empty() {
                    let mut tags = outcome.qualified_tags;
                    tags.sort();
                    for tag in &tags {
                        qualified_keyword_tags.insert(tag.clone());
                    }
                    finding.qualified_keyword_tags = tags;
                }
                if !outcome.keywords.is_empty() {
                    let mut kw_labels = Vec::with_capacity(outcome.keywords.len());
                    for keyword in outcome.keywords {
                        printed_keywords.insert(keyword);
                        kw_labels.push(keyword.label().to_ascii_lowercase());
                    }
                    kw_labels.sort();
                    finding.keywords = kw_labels;
                }
                for tag in outcome.pseudo_keywords {
                    pseudo_keywords.insert(tag);
                }
                if let Some(ability_def) = outcome.ability {
                    finding.native_kind = Some(ability_def.kind.kind_name().to_string());
                    finding.native_ops = ability_def
                        .instructions
                        .iter()
                        .filter_map(operation_name)
                        .collect();
                    abilities.push(ability_def);
                } else if !finding.keywords.is_empty() {
                    finding.native_kind = Some("printed_keywords".to_string());
                }
            }
            Err(error) => {
                finding.status = if error.upstream || ability_upstream {
                    CardStatus::BlockedUpstream
                } else {
                    CardStatus::BlockedNative
                };
                finding.reason = Some(error.message);
            }
        }
        findings.push(finding);
    }

    // Fail closed if any ability was blocked.
    if findings
        .iter()
        .any(|f| f.status == CardStatus::BlockedUpstream)
    {
        let reason = findings
            .iter()
            .find(|f| f.status == CardStatus::BlockedUpstream)
            .and_then(|f| f.reason.clone())
            .unwrap_or_else(|| "one or more abilities blocked upstream".to_string());
        return blocked(CardStatus::BlockedUpstream, reason, findings);
    }
    if findings
        .iter()
        .any(|f| f.status == CardStatus::BlockedNative)
    {
        let reason = findings
            .iter()
            .find(|f| f.status == CardStatus::BlockedNative)
            .and_then(|f| f.reason.clone())
            .unwrap_or_else(|| "one or more abilities blocked in native lowering".to_string());
        return blocked(CardStatus::BlockedNative, reason, findings);
    }

    if program_upstream || !program.residuals.is_empty() {
        let reason = if !program.residuals.is_empty() {
            format!(
                "card program carries {} uncompiled upstream residual(s)",
                program.residuals.len()
            )
        } else if program.requires_arbiter {
            "card program requires upstream arbiter review".to_string()
        } else {
            format!(
                "card program trust level {:?} lacks trusted runtime admission",
                program.trust_level
            )
        };
        return blocked(CardStatus::BlockedUpstream, reason, findings);
    }

    let card = match finalize_card_definition(
        record,
        program,
        &header,
        schema_version,
        abilities,
        printed_keywords,
        pseudo_keywords,
        qualified_keyword_tags,
        aura_enchant,
        implicit_spell_cost,
    ) {
        Ok(card) => card,
        Err(error) => {
            let status = if error.upstream {
                CardStatus::BlockedUpstream
            } else {
                CardStatus::BlockedNative
            };
            return blocked(status, error.message, findings);
        }
    };

    CardProjection {
        oracle_id: record.oracle_id.clone(),
        name: record.name.clone(),
        status: CardStatus::Lowered,
        card: Some(card),
        derivatives,
        findings,
        card_issue: None,
    }
}

const MULTI_FACE_LAYOUTS: &[&str] = &[
    "transform",
    "modal_dfc",
    "split",
    "adventure",
    "flip",
    "meld",
];

struct ParsedHeader {
    primary_face_id: String,
    card_types: Vec<CardType>,
    subtypes: Vec<String>,
    legendary: bool,
    basic: bool,
    snow: bool,
    world: bool,
    is_land: bool,
    is_spell_form: bool,
    is_creature: bool,
    is_saga: bool,
    mana_cost: Option<ManaCost>,
    complex_symbols: Vec<String>,
    colors: Vec<ManaColor>,
    color_identity: Vec<ManaColor>,
    power: Option<String>,
    toughness: Option<String>,
}

fn validate_multi_face_header<'a>(
    record: &'a CardRecord,
    program: &'a CardProgram,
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

    let primary_face = program
        .faces
        .iter()
        .find(|f| f.face_id == "front")
        .or_else(|| {
            (record.layout == "split")
                .then(|| program.faces.iter().find(|f| f.face_id == "left"))
                .flatten()
        })
        .or_else(|| {
            if !matches!(
                record.layout.as_str(),
                "transform" | "modal_dfc" | "adventure" | "flip" | "meld"
            ) {
                return None;
            }
            let first_printed = record.faces.first()?;
            let printed_name = first_printed.name.trim();
            let first_fid = first_printed.face_id.trim();
            if printed_name.is_empty() || first_fid.is_empty() {
                return None;
            }
            if let Some((front_name, _)) = record.name.split_once(" // ") {
                if front_name.trim() != printed_name {
                    return None;
                }
            }
            program
                .faces
                .iter()
                .find(|f| f.face_id.trim() == first_fid && f.name.trim() == printed_name)
        })
        .ok_or_else(|| {
            LoweringError::native(format!(
                "multi-face layout {:?} lacks a verified primary face",
                record.layout
            ))
        })?;
    let primary_id = primary_face.face_id.as_str();

    // Fail closed if any ability has an ambiguous face or belongs to a secondary face.
    let mut secondary_ability_faces = BTreeSet::new();
    let mut secondary_ability_count = 0usize;
    for ability in &program.abilities {
        match ability.resolved_face_id() {
            Some(fid) if fid == primary_id => {}
            Some(fid) => {
                secondary_ability_count += 1;
                secondary_ability_faces.insert(fid);
            }
            None => {
                return Err(LoweringError::native(format!(
                    "ability {:?} on multi-face layout {:?} lacks an explicit verified face_id",
                    ability.key, record.layout
                )));
            }
        }
    }
    if secondary_ability_count > 0 {
        return Err(LoweringError::native(format!(
            "multi-face layout {:?} carries {secondary_ability_count} unlowered secondary-face ability/abilities on {:?}",
            record.layout, secondary_ability_faces
        )));
    }

    // Fail closed if any secondary face carries uncompiled oracle text or residuals.
    for face in &program.faces {
        if face.face_id == primary_id {
            continue;
        }
        if !face.oracle_text.trim().is_empty() {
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
        let kindred_spell_v6 = schema_version >= 6
            && card_types.len() == 2
            && card_types.contains(&CardType::Kindred);
        if !kindred_spell_v6 {
            return Err("unsupported card type combination");
        }
    }
    if is_land && card_types.len() != 1 {
        let compound_land_v6 = schema_version >= 6
            && (card_types == [CardType::Land, CardType::Artifact]
                || card_types == [CardType::Land, CardType::Enchantment]);
        if !compound_land_v6 {
            return Err("unsupported card type combination");
        }
    }
    Ok(())
}

fn validate_header(
    record: &CardRecord,
    program: &CardProgram,
    schema_version: u16,
) -> LoweringResult<ParsedHeader> {
    let is_multi_face = MULTI_FACE_LAYOUTS.contains(&record.layout.as_str());
    let (primary_face_id, effective_type_line, effective_mana_cost, effective_power, effective_toughness, effective_loyalty, effective_defense) =
        if record.layout == "normal" {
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
            )
        } else if is_multi_face {
            let primary = validate_multi_face_header(record, program)?;
            (
                primary.face_id.clone(),
                primary.type_line.as_str(),
                primary.mana_cost.as_deref(),
                primary.power.clone(),
                primary.toughness.clone(),
                primary.loyalty.as_deref(),
                primary.defense.as_deref(),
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

    if snow && is_spell_form {
        return Err(LoweringError::native(
            "unsupported snow instant or sorcery card form",
        ));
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

    let raw_mana = effective_mana_cost.unwrap_or("").trim();
    if is_land && !raw_mana.is_empty() {
        return Err(LoweringError::native(
            "land cannot carry a nonempty printed mana cost",
        ));
    }
    if !is_land && raw_mana.is_empty() {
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
    let mana_cost = if is_land { None } else { Some(parsed_cost) };

    let color_identity = LoweringContext::parse_colors(&record.color_identity, false)?;
    let colors = LoweringContext::parse_colors(&record.colors, false)?;
    if schema_version >= 2
        && !colors.iter().all(|color| color_identity.contains(color))
    {
        return Err(LoweringError::native("unsupported printed color identity"));
    }

    Ok(ParsedHeader {
        primary_face_id,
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

struct AbilityOutcome {
    face_id: Option<String>,
    ability: Option<AbilityDefinition>,
    keywords: Vec<Keyword>,
    pseudo_keywords: Vec<String>,
    qualified_tags: Vec<String>,
}

impl AbilityOutcome {
    fn static_ability(face_id: Option<String>, key: String, kind: AbilityKind) -> Self {
        Self::static_ability_with_pseudo(face_id, key, kind, Vec::new())
    }

    fn static_ability_with_pseudo(
        face_id: Option<String>,
        key: String,
        kind: AbilityKind,
        pseudo_keywords: Vec<String>,
    ) -> Self {
        Self {
            face_id,
            ability: Some(make_ability(key, kind, vec![], vec![], None, vec![], None)),
            keywords: vec![],
            pseudo_keywords,
            qualified_tags: vec![],
        }
    }

    fn keyword_only(
        face_id: Option<String>,
        keywords: Vec<Keyword>,
        pseudo_keywords: Vec<String>,
    ) -> Self {
        Self {
            face_id,
            ability: None,
            keywords,
            pseudo_keywords,
            qualified_tags: vec![],
        }
    }

    fn executable(
        face_id: Option<String>,
        ability: AbilityDefinition,
        pseudo_keywords: Vec<String>,
    ) -> Self {
        Self {
            face_id,
            ability: Some(ability),
            keywords: vec![],
            pseudo_keywords,
            qualified_tags: vec![],
        }
    }
}

fn lower_single_ability<'a>(
    base_ctx: &LoweringContext<'a>,
    ability: &'a AbilityIR,
    header: &ParsedHeader,
    aura_enchant: &mut Option<AuraEnchant>,
    _implicit_spell_cost: &mut Option<CostSpec>,
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<AbilityOutcome> {
    if ability.requires_arbiter || ability.trust_level != "trusted" {
        return Err(LoweringError::upstream(
            "ability lacks current trusted runtime admission",
        ));
    }

    let ctx = base_ctx.for_ability(ability)?;
    let face_id = ctx.face.map(|face| face.face_id.clone());
    let v3 = ctx.schema_version >= 3;
    let v4 = ctx.schema_version >= 4;
    let v5 = ctx.schema_version >= 5;
    let v6 = ctx.schema_version >= 6;

    // V6 intrinsic entry counters (planeswalker loyalty, battle defense, saga lore).
    if v6 && ability.event == "intrinsic_entry" {
        if let Some(kind) = entry::lower_intrinsic_entry(&ctx, ability)? {
            if !ability.effects.is_empty() || ability.target_schema.is_some() {
                return Err(LoweringError::native(
                    "intrinsic entry counter cannot erase effects or targets",
                ));
            }
            return Ok(AbilityOutcome::static_ability(face_id, ability.key.clone(), kind));
        }
    }

    // V6 counter placement quantity replacements.
    if ability.event == "counter.place" {
        if !v6 {
            return Err(LoweringError::native("counter.place requires schema-v6"));
        }
        let kind = entry::lower_counter_replacement(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native("unsupported counter.place replacement envelope")
        })?;
        if !ability.effects.is_empty() || ability.target_schema.is_some() {
            return Err(LoweringError::native(
                "counter replacement cannot erase effects or targets",
            ));
        }
        return Ok(AbilityOutcome::static_ability(face_id, ability.key.clone(), kind));
    }

    // V6 untap phasing declaration.
    if v6 && ability.event == "untap.phasing" {
        if ability.active_zone != "battlefield"
            || !ability.effects.is_empty()
            || ability.destination.is_some()
            || ability.template_id() != Some("printed-untap-phasing-v1")
        {
            return Err(LoweringError::native(
                "Phasing lacks its exact compiled untap lifecycle declaration",
            ));
        }
        return Ok(AbilityOutcome::keyword_only(
            face_id,
            vec![Keyword::Phasing],
            vec![],
        ));
    }

    // V5+ cast permissions and V6 umbra armor.
    if v5 {
        if v6 {
            if let Some(kind) = attachments::lower_umbra(&ctx, ability)? {
                return Ok(AbilityOutcome::static_ability_with_pseudo(
                    face_id,
                    ability.key.clone(),
                    kind,
                    vec!["umbra armor".to_string()],
                ));
            }
        }
        if let Some(kind) = cast_permissions::lower_cast_permission(&ctx, ability)? {
            let printed = match &kind {
                AbilityKind::CastPermission { permission } => cast_permission_keyword(permission),
                _ => None,
            };
            return Ok(AbilityOutcome::static_ability_with_pseudo(
                face_id,
                ability.key.clone(),
                kind,
                printed.into_iter().map(str::to_string).collect(),
            ));
        }
    }

    // V3+ Aura Enchant declarations and entry rules.
    if v3 {
        if let Some(enchant) = attachments::lower_enchant(&ctx, ability)? {
            if aura_enchant.is_some() {
                return Err(LoweringError::native(
                    "multiple Enchant declarations require explicit supported composition",
                ));
            }
            *aura_enchant = Some(enchant);
            return Ok(AbilityOutcome::keyword_only(
                face_id,
                vec![],
                vec!["enchant".to_string()],
            ));
        }
        if ability.event == "zone.change" {
            if let Some(kind) = entry::lower_entry(&ctx, ability)? {
                if !ability.effects.is_empty() || ability.target_schema.is_some() {
                    return Err(LoweringError::native(
                        "entry rule cannot erase effects or targets",
                    ));
                }
                return Ok(AbilityOutcome::static_ability(face_id, ability.key.clone(), kind));
            }
        }
    }

    // V4+ immediate mana riders.
    if v4 {
        if let Some(kind) = mana_rider::lower_mana_rider(&ctx, ability)? {
            if !ability.effects.is_empty()
                || ability.target_schema.is_some()
                || ability.cost_schema.is_some()
            {
                return Err(LoweringError::native(
                    "static producer would erase executable source operands",
                ));
            }
            return Ok(AbilityOutcome::static_ability(face_id, ability.key.clone(), kind));
        }
    }

    // Printed keyword declarations on `continuous`.
    if ability.event == "continuous" {
        if v6
            && ability.template_id() == Some("devoid-colorless-characteristic-definition-v1")
            && ability.effects.is_empty()
            && ability.target_schema.is_none()
            && ability.cost_schema.is_none()
        {
            return Ok(AbilityOutcome::keyword_only(
                face_id,
                vec![Keyword::Devoid],
                vec![],
            ));
        }
        if let Some(kind) = continuous::lower_continuous(&ctx, ability)? {
            let mut outcome = AbilityOutcome::static_ability(face_id, ability.key.clone(), kind);
            if let AbilityKind::QualifiedContinuous { ref modifier } = outcome.ability.as_ref().unwrap().kind
                && modifier.condition.is_none()
            {
                for kw in &modifier.base.modifier.keywords {
                    outcome.qualified_tags.push(kw.label().to_ascii_lowercase());
                }
                for granted in &modifier.granted_abilities {
                    use crate::game::artifacts::GrantedAbility;
                    let tag = match granted {
                        GrantedAbility::Keyword(kw) => Some(kw.label().to_ascii_lowercase()),
                        GrantedAbility::Flash => Some("flash".to_owned()),
                        GrantedAbility::WardGeneric { .. }
                        | GrantedAbility::WardLife { .. }
                        | GrantedAbility::WardSacrificePermanent => Some("ward".to_owned()),
                        GrantedAbility::Toxic { .. } => Some("toxic".to_owned()),
                        _ => None,
                    };
                    if let Some(t) = tag
                        && !outcome.qualified_tags.contains(&t)
                    {
                        outcome.qualified_tags.push(t);
                    }
                }
            }
            return Ok(outcome);
        }
        let (keywords, pseudo_keywords) = lower_printed_keywords(ability, v4, v6)?;
        return Ok(AbilityOutcome::keyword_only(
            face_id,
            keywords,
            pseudo_keywords,
        ));
    }

    // Intrinsic basic land mana abilities.
    if ability.event == "intrinsic_ability" && header.is_land {
        let kind = lower_intrinsic_mana(ability, &header.subtypes)?;
        return Ok(AbilityOutcome::static_ability(face_id, ability.key.clone(), kind));
    }

    // Domain dispatch for executable / static ability kinds.
    let mut cost: Option<CostSpec> = None;
    let mut modes: Vec<ModeDefinition> = Vec::new();
    let mut mode_count: Option<u16> = None;
    let mut pseudo_keywords = Vec::new();

    let kind: AbilityKind = if ability.event == "resolve" && !header.is_land {
        if v4 || (v3 && ability.cost_schema.is_some()) {
            cost = costs::lower_spell_cost(&ctx, ability)?;
        }
        let expected_destination = if header.is_spell_form {
            "graveyard"
        } else {
            "battlefield"
        };
        if ability.active_zone != "stack"
            || ability.destination.as_deref() != Some(expected_destination)
        {
            return Err(LoweringError::native(
                "unsupported spell body, timing or destination",
            ));
        }
        if v4 && has_modes_key(&ability.target_schema) {
            if !header.is_spell_form || !ability.effects.is_empty() {
                return Err(LoweringError::native(
                    "modal source requires its own complete authored spell branches",
                ));
            }
            let schema = ability.target_schema.as_ref().expect("checked Some");
            let (built_modes, built_count) = lower_modes(&ctx, schema, v6, derivatives)?;
            modes = built_modes;
            mode_count = built_count;
        }
        AbilityKind::Spell
    } else if ability.event == "activate" {
        if header.is_spell_form && !(v4 && ability.active_zone == "hand") {
            return Err(LoweringError::native(
                "spell-side activated ability has no admitted source scope",
            ));
        }
        let kind = activations::lower_activation(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native("unsupported activation envelope")
        })?;
        if header.is_spell_form
            && !matches!(
                &kind,
                AbilityKind::Activated { activation }
                    if activation.access == ActivationAccess::CyclingHand
            )
        {
            return Err(LoweringError::native(
                "spell-side activation is outside the exact native hand Cycling scope",
            ));
        }
        if matches!(
            &kind,
            AbilityKind::Activated { activation }
                if activation.access == ActivationAccess::CyclingHand
        ) {
            pseudo_keywords.push("cycling".to_string());
        }
        if v5 {
            cost = activations::lower_object_costs(&ctx, ability)?;
        }
        kind
    } else if ability.event == "intrinsic_entry" {
        return Err(LoweringError::native(if !v6 {
            "intrinsic_entry requires schema-v6"
        } else {
            "unsupported intrinsic_entry envelope"
        }));
    } else if ability.event == "game.setup" {
        return lower_game_setup(&ctx, ability, header, face_id);
    } else if ability.event == "cast.permission" {
        return Err(LoweringError::native(if !v5 {
            "cast.permission requires schema-v5"
        } else {
            "unsupported cast.permission envelope"
        }));
    } else if ability.event == "zone.change" {
        triggers::lower_trigger(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native(format!(
                "unsupported zone.change envelope (active_zone={:?})",
                ability.active_zone
            ))
        })?
    } else if ability.event == "cast.cost" {
        if v4 && costs::ordinary_kicker(&ctx, ability)?.is_some() {
            return Ok(AbilityOutcome::keyword_only(
                face_id,
                vec![],
                vec!["kicker".to_string()],
            ));
        }
        if v6 && costs::repeatable_addon(&ctx, ability)?.is_some() {
            return Ok(AbilityOutcome::keyword_only(
                face_id,
                vec![],
                vec!["multikicker".to_string()],
            ));
        }
        costs::lower_cost_modifier(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native(if !v4 {
                "cast.cost requires schema-v4"
            } else {
                "unsupported cast.cost envelope"
            })
        })?
    } else if ability.event == "cast.cost.modify" {
        costs::lower_cost_modifier(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native("unsupported cast cost modifier envelope")
        })?
    } else if ability.event == "characteristics.evaluate" {
        continuous::lower_continuous(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native("unsupported continuous characteristics envelope")
        })?
    } else if ability.event == "damage" || (v4 && ability.event == "damage.permission") {
        damage_rules::lower_damage_rule(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native("unsupported damage rule envelope")
        })?
    } else if matches!(
        ability.event.as_str(),
        "damage.dealt" | "damage.dealt.self"
    ) {
        if let Some(rule_kind) = damage_rules::lower_damage_rule(&ctx, ability)? {
            rule_kind
        } else {
            triggers::lower_trigger(&ctx, ability)?.ok_or_else(|| {
                LoweringError::native(format!(
                    "unsupported {} trigger envelope (active_zone={:?})",
                    ability.event, ability.active_zone
                ))
            })?
        }
    } else if matches!(
        ability.event.as_str(),
        "spell.cast"
            | "step.begin"
            | "creature.attacks"
            | "permanent.enter"
            | "permanent.enter.self"
    ) {
        triggers::lower_trigger(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native(format!(
                "unsupported {} trigger envelope (active_zone={:?})",
                ability.event, ability.active_zone
            ))
        })?
    } else if ability.event == "combat.declaration" {
        combat_restrictions::lower_combat_restriction(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native("unsupported combat declaration restriction envelope")
        })?
    } else {
        triggers::lower_trigger(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native(format!(
                "unsupported ability envelope for event {:?}",
                ability.event
            ))
        })?
    };

    if matches!(
        kind,
        AbilityKind::Continuous { .. }
            | AbilityKind::QualifiedContinuous { .. }
            | AbilityKind::QualifiedContinuousGroup { .. }
            | AbilityKind::DamageRule { .. }
            | AbilityKind::CastCost { .. }
            | AbilityKind::UnlimitedHandSize
            | AbilityKind::UmbraArmor
    ) && (!ability.effects.is_empty() || ability.target_schema.is_some())
    {
        return Err(LoweringError::native(
            "static descriptor cannot erase executable instructions or targets",
        ));
    }

    if v6
        && modes.is_empty()
        && matches!(kind, AbilityKind::Triggered { .. })
        && has_modes_key(&ability.target_schema)
    {
        if !ability.effects.is_empty() || cost.is_some() {
            return Err(LoweringError::native(
                "modal triggered ability requires its own complete authored branches",
            ));
        }
        let schema = ability.target_schema.as_ref().expect("checked Some");
        let (built_modes, built_count) = lower_modes(&ctx, schema, v6, derivatives)?;
        modes = built_modes;
        mode_count = built_count;
    }

    if !modes.is_empty() {
        return Ok(AbilityOutcome::executable(
            face_id,
            make_ability(
                ability.key.clone(),
                kind,
                vec![],
                vec![],
                cost,
                modes,
                mode_count,
            ),
            pseudo_keywords,
        ));
    }

    // Verified attachment triggers (Ardenn controlled attachment set, Equipment self-entry
    // attach / attach-and-grant / legendary-restricted attach, Living Weapon, For Mirrodin!,
    // and Job Select). Registers any derived token definitions into `derivatives`.
    if matches!(kind, AbilityKind::Triggered { .. }) {
        if let Some((attach_targets, attach_ops)) =
            attachments::lower_attachment_trigger_with_derivatives(&ctx, ability, derivatives)?
        {
            if !v6
                && matches!(
                    attach_ops.as_slice(),
                    [Operation::CreateTokenThenAttachSource { .. }]
                )
            {
                return Err(LoweringError::native(
                    "create_token_then_attach_source requires schema-v6",
                ));
            }
            if v6 {
                if let AbilityKind::Triggered { event } = &kind {
                    if *event == TriggerEvent::SelfEnteredBattlefield
                        && ability.has_coverage("living weapon")
                    {
                        if !attach_targets.is_empty()
                            || cost.is_some()
                            || !matches!(
                                attach_ops.as_slice(),
                                [Operation::CreateTokenThenAttachSource { .. }]
                            )
                        {
                            return Err(LoweringError::native(
                                "Living weapon needs the exact self-entry creation and attachment",
                            ));
                        }
                        pseudo_keywords.push("living weapon".to_string());
                    }
                }
            }
            return Ok(AbilityOutcome::executable(
                face_id,
                make_ability(
                    ability.key.clone(),
                    kind,
                    attach_targets,
                    attach_ops,
                    cost,
                    vec![],
                    None,
                ),
                pseudo_keywords,
            ));
        }
    }

    let target_requirements: Vec<TargetRequirement> = match &ability.target_schema {
        Some(schema) => targets::lower_targets(&ctx, schema)?,
        None => Vec::new(),
    };
    let is_synthetic_crew = matches!(
        &kind,
        AbilityKind::Activated { activation } if activation.cost.crew_power.is_some()
    ) && ability.effects.len() == 1
        && ability.effects[0].get("op").and_then(Value::as_str)
            == Some("add_types_until_end_of_turn");
    let mut lowered_instructions: Vec<Operation> = Vec::with_capacity(ability.effects.len());
    if !is_synthetic_crew {
        for (index, effect) in ability.effects.iter().enumerate() {
            let instr_ctx = ctx.for_instruction(index);
            let op = instructions::lower_instruction_with_derivatives(
                &instr_ctx,
                effect,
                &target_requirements,
                derivatives,
            )?;
            lowered_instructions.push(op);
        }
    } else {
        pseudo_keywords.push("crew".to_string());
    }

    if v6 {
        if let AbilityKind::Triggered { event } = &kind {
            if event.soulbond_role().is_some() {
                if !target_requirements.is_empty()
                    || cost.is_some()
                    || lowered_instructions.as_slice() != [Operation::SoulbondChoice]
                {
                    return Err(LoweringError::native(
                        "Soulbond entry role lacks its exact non-targeted native choice",
                    ));
                }
                pseudo_keywords.push("soulbond".to_string());
            }
            if *event == TriggerEvent::SelfEnteredBattlefield
                && ability.has_coverage("living weapon")
            {
                if !target_requirements.is_empty()
                    || cost.is_some()
                    || !matches!(
                        lowered_instructions.as_slice(),
                        [Operation::CreateTokenThenAttachSource { .. }]
                    )
                {
                    return Err(LoweringError::native(
                        "Living weapon needs the exact self-entry creation and attachment",
                    ));
                }
                pseudo_keywords.push("living weapon".to_string());
            }
        }
    }

    Ok(AbilityOutcome::executable(
        face_id,
        make_ability(
            ability.key.clone(),
            kind,
            target_requirements,
            lowered_instructions,
            cost,
            vec![],
            None,
        ),
        pseudo_keywords,
    ))
}

fn lower_modes(
    ctx: &LoweringContext<'_>,
    schema: &Value,
    v6: bool,
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<(Vec<ModeDefinition>, Option<u16>)> {
    let branches = targets::lower_mode_branches(ctx, schema)?;
    let mut modes = Vec::with_capacity(branches.len());
    for branch in branches {
        let mode_id_u8 = u8::try_from(branch.mode_id)
            .map_err(|_| LoweringError::native("mode ordinal exceeds u8 range"))?;
        let mode_ctx = ctx.for_mode(mode_id_u8)?;
        let mut instrs = Vec::with_capacity(branch.effects.len());
        for (index, effect) in branch.effects.iter().enumerate() {
            let op = instructions::lower_instruction_with_derivatives(
                &mode_ctx.for_instruction(index),
                effect,
                &branch.targets,
                derivatives,
            )?;
            instrs.push(op);
        }
        modes.push(ModeDefinition {
            id: ModeId(branch.mode_id),
            targets: branch.targets,
            instructions: instrs,
            target_groups: Vec::new(),
        });
    }
    let mode_count = if v6 {
        schema
            .get("mode_count")
            .and_then(Value::as_u64)
            .filter(|&count| count > 1)
            .and_then(|count| u16::try_from(count).ok())
    } else {
        None
    };
    Ok((modes, mode_count))
}

fn lower_intrinsic_mana(ability: &AbilityIR, subtypes: &[String]) -> LoweringResult<AbilityKind> {
    let cond = ability
        .event_condition
        .as_ref()
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("unsupported or unbound intrinsic mana form"))?;
    let form = cond
        .get("card_form_rule")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("unsupported or unbound intrinsic mana form"))?;
    let subtype = form
        .get("basic_land_type")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("intrinsic mana missing basic_land_type"))?;
    let color = match subtype {
        "plains" => ManaColor::White,
        "island" => ManaColor::Blue,
        "swamp" => ManaColor::Black,
        "mountain" => ManaColor::Red,
        "forest" => ManaColor::Green,
        _ => {
            return Err(LoweringError::native(format!(
                "unsupported basic land subtype {subtype:?}"
            )));
        }
    };
    if ability.active_zone != "all"
        || !ability.effects.is_empty()
        || !ability.handlers.is_empty()
        || ability.destination.is_some()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some()
        || !subtypes.iter().any(|s| s == subtype)
        || !ability.has_capability("mana.intrinsic.basic_land_type")
    {
        return Err(LoweringError::native(
            "unsupported or unbound intrinsic mana form",
        ));
    }
    Ok(activations::fixed_one_mana(color))
}

fn lower_printed_keywords(
    ability: &AbilityIR,
    v4: bool,
    v6: bool,
) -> LoweringResult<(Vec<Keyword>, Vec<String>)> {
    if ability.target_schema.is_some()
        || !ability.handlers.is_empty()
        || ability.cost_schema.is_some()
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.template_id() != Some("printed-keyword-list-v1")
        || ability.active_zone != "battlefield"
        || !ability.effects.is_empty()
        || ability.destination.is_some()
        || ability.capability_dependencies.is_empty()
    {
        return Err(LoweringError::native(
            "unsupported empty static or keyword ability",
        ));
    }

    let mut keywords = Vec::new();
    let mut pseudo = Vec::new();
    for tag in &ability.coverage {
        if tag == "generated_oracle_ir" || tag == "activated_ability" {
            continue;
        }
        let normalized = tag.to_ascii_lowercase().replace(['-', '_'], " ");
        match normalized.as_str() {
            "equip" => pseudo.push("equip".to_string()),
            "cycling" if v4 => pseudo.push("cycling".to_string()),
            _ => {
                let keyword = context::keyword_from_name(tag).ok_or_else(|| {
                    LoweringError::native(format!(
                        "unsupported compiled printed keyword {tag:?}"
                    ))
                })?;
                if keyword.requires_v6() && !v6 {
                    return Err(LoweringError::native(format!(
                        "keyword {} requires schema-v6",
                        keyword.label()
                    )));
                }
                if !keywords.contains(&keyword) {
                    keywords.push(keyword);
                }
            }
        }
    }
    if keywords.is_empty() && pseudo.is_empty() {
        return Err(LoweringError::native(
            "printed keyword ability declared no supported keywords",
        ));
    }
    keywords.sort();
    pseudo.sort();
    pseudo.dedup();
    Ok((keywords, pseudo))
}

#[allow(clippy::too_many_arguments)]
fn finalize_card_definition(
    record: &CardRecord,
    program: &CardProgram,
    header: &ParsedHeader,
    schema_version: u16,
    mut abilities: Vec<AbilityDefinition>,
    printed_keywords: BTreeSet<Keyword>,
    pseudo_keywords: BTreeSet<String>,
    qualified_keyword_tags: BTreeSet<String>,
    aura_enchant: Option<AuraEnchant>,
    implicit_spell_cost: Option<CostSpec>,
) -> LoweringResult<CardDefinition> {
    let mut expected_keywords: BTreeSet<String> = record
        .keywords
        .iter()
        .map(|k| k.to_ascii_lowercase())
        .collect();
    if header.is_saga {
        // Sagas carry lore counters as an intrinsic rule rather than a printed keyword flag.
        expected_keywords.remove("saga");
    }

    let mut actual_keywords: BTreeSet<String> = printed_keywords
        .iter()
        .map(|k| k.label().to_ascii_lowercase())
        .collect();
    actual_keywords.extend(pseudo_keywords.iter().cloned());
    actual_keywords.extend(qualified_keyword_tags.iter().cloned());
    if expected_keywords.contains("scry") && has_scry_instruction(&abilities)? {
        actual_keywords.insert("scry".to_string());
    }

    if actual_keywords != expected_keywords {
        return Err(LoweringError::native(format!(
            "printed keywords {:?} do not match compiled keyword closure {:?}",
            expected_keywords, actual_keywords
        )));
    }

    if !header.is_creature {
        let artifact_indestructible = schema_version >= 4
            && header.card_types.contains(&CardType::Artifact)
            && printed_keywords.len() == 1
            && printed_keywords.contains(&Keyword::Indestructible);
        if !printed_keywords.is_empty() && !artifact_indestructible {
            return Err(LoweringError::native(
                "printed keywords on noncreature require creature or artifact indestructible",
            ));
        }
    }
    if schema_version < 4 && printed_keywords.contains(&Keyword::Shroud) {
        return Err(LoweringError::native("shroud requires schema-v4"));
    }
    if schema_version < 6 && printed_keywords.iter().any(|k| k.requires_v6()) {
        return Err(LoweringError::native("keyword requires schema-v6"));
    }
    if header.complex_symbols.iter().any(|sym| sym == "X")
        && !abilities
            .iter()
            .any(|ability| ability.costs.as_ref().is_some_and(|c| c.x_units == 1))
    {
        return Err(LoweringError::native(
            "printed X lacks its exact native cost declaration",
        ));
    }

    // Power / toughness checks for creatures.
    let (power, toughness) = if header.is_creature {
        (
            parse_stat(header.power.as_deref(), "power", &abilities)?,
            parse_stat(header.toughness.as_deref(), "toughness", &abilities)?,
        )
    } else if header.power.is_some() || header.toughness.is_some() {
        return Err(LoweringError::native(
            "noncreature card cannot carry printed power or toughness",
        ));
    } else {
        (None, None)
    };

    // Aura Enchant declaration alignment.
    let is_aura = header.subtypes.iter().any(|s| s == "aura");
    if is_aura != aura_enchant.is_some() {
        return Err(LoweringError::native(
            "Aura card requires a complete versioned Enchant declaration",
        ));
    }
    let spell_count = abilities
        .iter()
        .filter(|a| matches!(a.kind, AbilityKind::Spell))
        .count();
    let aura_targets = aura_enchant
        .as_ref()
        .map(|enchant| vec![enchant.target_requirement()]);

    if implicit_spell_cost.is_some() && (header.is_land || header.is_spell_form || spell_count > 0) {
        return Err(LoweringError::native(
            "authored permanent price does not bind the ordinary synthesized spell",
        ));
    }
    if spell_count > 1 || (header.is_spell_form && spell_count != 1) {
        return Err(LoweringError::native(
            "unsupported or incomplete casting program inventory",
        ));
    }
    if !header.is_land && spell_count == 0 {
        abilities.insert(
            0,
            make_ability(
                format!("{}:spell:{}", record.oracle_id, header.primary_face_id),
                AbilityKind::Spell,
                aura_targets.unwrap_or_default(),
                vec![],
                implicit_spell_cost,
                vec![],
                None,
            ),
        );
    } else if let Some(expected_targets) = aura_targets {
        if let Some(spell) = abilities
            .iter_mut()
            .find(|a| matches!(a.kind, AbilityKind::Spell))
        {
            if spell.targets.is_empty() {
                spell.targets = expected_targets;
            } else if spell.targets != expected_targets {
                return Err(LoweringError::native(
                    "Aura spell and Enchant declaration require identical typed targets",
                ));
            }
        }
    }

    // Planeswalkers and battles must carry at least one non-spell authored ability under v6.
    if (header.card_types.contains(&CardType::Planeswalker)
        || header.card_types.contains(&CardType::Battle))
        && !abilities
            .iter()
            .any(|ability| !matches!(ability.kind, AbilityKind::Spell))
    {
        return Err(LoweringError::native(
            "planeswalker or battle requires closed authored non-spell abilities",
        ));
    }

    Ok(CardDefinition {
        id: record.oracle_id.clone(),
        name: record.name.clone(),
        card_types: header.card_types.clone(),
        legendary: header.legendary,
        basic: header.basic,
        snow: header.snow,
        world: header.world,
        token: false,
        subtypes: header.subtypes.clone(),
        power,
        toughness,
        keywords: printed_keywords.into_iter().collect(),
        colors: header.colors.clone(),
        color_identity: header.color_identity.clone(),
        mana_cost: header.mana_cost,
        aura_enchant,
        abilities,
        source: CardProvenance {
            oracle_source_hash: program.oracle_source_hash.clone(),
            rulings_source_hash: program.rulings_source_hash.clone(),
            card_program_fingerprint: program.fingerprint.clone(),
            commander_legal: record.commander_legal,
        },
    })
}

fn parse_stat(
    raw: Option<&str>,
    axis: &str,
    abilities: &[AbilityDefinition],
) -> LoweringResult<Option<i32>> {
    let value = raw.ok_or_else(|| {
        LoweringError::native(format!(
            "creature requires printed {axis} or an admitted stat definition"
        ))
    })?;
    if value == "*" {
        let has_definition = abilities.iter().any(|ability| {
            matches!(
                &ability.kind,
                AbilityKind::StatDefinition { definition }
                    if (axis == "power"
                        && definition.characteristic
                            == crate::game::artifacts::EffectiveStat::Power)
                        || (axis == "toughness"
                            && definition.characteristic
                                == crate::game::artifacts::EffectiveStat::Toughness)
            )
        });
        if has_definition {
            return Ok(None);
        }
        return Err(LoweringError::native(format!(
            "variable printed {axis} '*' lacks an admitted stat definition"
        )));
    }
    value
        .parse::<i32>()
        .map(Some)
        .map_err(|_| LoweringError::native(format!("invalid printed {axis} {value:?}")))
}

fn has_modes_key(schema: &Option<Value>) -> bool {
    schema
        .as_ref()
        .and_then(Value::as_object)
        .is_some_and(|obj| obj.contains_key("modes"))
}

fn make_ability(
    id: String,
    kind: AbilityKind,
    targets: Vec<TargetRequirement>,
    instructions: Vec<Operation>,
    costs: Option<CostSpec>,
    modes: Vec<ModeDefinition>,
    mode_count: Option<u16>,
) -> AbilityDefinition {
    AbilityDefinition {
        id,
        kind,
        targets,
        instructions,
        costs,
        modes,
        mode_count,
        target_groups: Vec::new(),
    }
}

fn cast_permission_keyword(permission: &CastPermission) -> Option<&'static str> {
    match permission {
        CastPermission::PrintedFlash => Some("flash"),
        CastPermission::Flashback { .. } => Some("flashback"),
        CastPermission::Escape { .. } => Some("escape"),
        CastPermission::Evoke { .. } => Some("evoke"),
        CastPermission::Bestow { .. } => Some("bestow"),
        CastPermission::Madness { .. } => Some("madness"),
        CastPermission::Spectacle { .. } => Some("spectacle"),
        CastPermission::Foretell { .. } => Some("foretell"),
        CastPermission::Plot { .. } => Some("plot"),
        CastPermission::Warp { .. } => Some("warp"),
        CastPermission::Suspend { .. } => Some("suspend"),
        CastPermission::Buyback { .. } => Some("buyback"),
        CastPermission::Dash { .. } => Some("dash"),
        CastPermission::Blitz { .. } => Some("blitz"),
        CastPermission::Retrace => Some("retrace"),
        CastPermission::JumpStart => Some("jump-start"),
        CastPermission::Rebound => Some("rebound"),
        CastPermission::Aftermath => Some("aftermath"),
        CastPermission::Mayhem { .. } => Some("mayhem"),
        CastPermission::Convoke => Some("convoke"),
        CastPermission::Delve => Some("delve"),
        CastPermission::Improvise => Some("improvise"),
        CastPermission::Assist => Some("assist"),
        CastPermission::Affinity { .. } => Some("affinity"),
        CastPermission::Emerge { .. } => Some("emerge"),
        CastPermission::Morph { .. } => Some("morph"),
        CastPermission::Megamorph { .. } => Some("megamorph"),
        CastPermission::Disguise { .. } => Some("disguise"),
        CastPermission::Cloak { .. } => Some("cloak"),
        CastPermission::FlashWithCondition { .. }
        | CastPermission::CannotBeCountered
        | CastPermission::PlayFromTopOfLibrary { .. }
        | CastPermission::CastFromExile { .. }
        | CastPermission::AlternativeFixedMana { .. }
        | CastPermission::AlternateCostWithObjectCost { .. }
        | CastPermission::PrintedPublicZones { .. }
        | CastPermission::RestrictedWindow { .. } => None,
    }
}

fn has_scry_instruction(abilities: &[AbilityDefinition]) -> LoweringResult<bool> {
    let mut matched = false;
    for ability in abilities {
        for body in ability.all_instruction_bodies() {
            crate::game::artifacts::instruction_path::visit_instruction_paths(
                body,
                |_, operation| {
                    matched |= matches!(
                        operation,
                        Operation::Library {
                            instruction: LibraryInstruction::Scry { count }
                        } if *count > 0
                    );
                },
            )
            .map_err(LoweringError::native)?;
        }
    }
    Ok(matched)
}

const COMMANDER_PAIRING_SPECS: &[(&str, &str, CommanderPairingKind)] = &[
    (
        "partner",
        "format.commander.pairing.partner",
        CommanderPairingKind::Partner,
    ),
    (
        "partner with",
        "format.commander.pairing.partner_with",
        CommanderPairingKind::PartnerWith,
    ),
    (
        "choose a background",
        "format.commander.pairing.choose_background",
        CommanderPairingKind::ChooseABackground,
    ),
    (
        "doctor's companion",
        "format.commander.pairing.doctors_companion",
        CommanderPairingKind::DoctorsCompanion,
    ),
    (
        "partner—character select",
        "format.commander.pairing.tagged",
        CommanderPairingKind::CharacterSelect,
    ),
    (
        "partner—father & son",
        "format.commander.pairing.tagged",
        CommanderPairingKind::FatherAndSon,
    ),
    (
        "partner—friends forever",
        "format.commander.pairing.tagged",
        CommanderPairingKind::FriendsForever,
    ),
    (
        "partner—survivors",
        "format.commander.pairing.tagged",
        CommanderPairingKind::Survivors,
    ),
];

fn parse_partner_with_handler(
    ability: &AbilityIR,
    card_name: &str,
) -> LoweringResult<String> {
    if ability.handlers.len() != 1 {
        return Err(LoweringError::native(
            "partner with game.setup requires exactly one partner-with handler",
        ));
    }
    let handler = ability.handlers[0].as_object().ok_or_else(|| {
        LoweringError::native("partner with handler descriptor must be an object")
    })?;
    let expected_handler_keys = ["handler_id", "schema_version", "event", "fragment"];
    if handler.len() != expected_handler_keys.len()
        || !expected_handler_keys
            .iter()
            .all(|key| handler.contains_key(*key))
        || handler.get("handler_id").and_then(Value::as_str)
            != Some("ability.static.partner-with.v1")
        || handler.get("schema_version").and_then(Value::as_u64) != Some(1)
        || handler.get("event").and_then(Value::as_str) != Some("game.setup")
    {
        return Err(LoweringError::native(
            "partner with handler descriptor does not match closed v1 schema",
        ));
    }
    let fragment = handler
        .get("fragment")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("partner with fragment must be an object"))?;
    if fragment.len() != 2
        || fragment.get("kind").and_then(Value::as_str) != Some("partner_with")
    {
        return Err(LoweringError::native(
            "partner with fragment must have kind \"partner_with\" and value",
        ));
    }
    let value = fragment
        .get("value")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("partner with fragment value must be an object"))?;
    if value.len() != 2 || value.get("schema_version").and_then(Value::as_u64) != Some(1) {
        return Err(LoweringError::native(
            "partner with fragment value does not match closed v1 schema",
        ));
    }
    let partner_name = value
        .get("partner_name")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("partner with fragment missing partner_name"))?;
    if partner_name.is_empty()
        || partner_name != partner_name.trim()
        || partner_name.chars().any(|ch| ch.is_control() || ch == '"')
        || partner_name.chars().count() > 256
        || partner_name.eq_ignore_ascii_case(card_name)
    {
        return Err(LoweringError::native(format!(
            "invalid partner with partner_name {partner_name:?}"
        )));
    }
    Ok(partner_name.to_string())
}

fn lower_game_setup(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    header: &ParsedHeader,
    face_id: Option<String>,
) -> LoweringResult<AbilityOutcome> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native("game.setup requires schema-v6"));
    }
    if !header.legendary || header.is_spell_form {
        return Err(LoweringError::native(
            "commander permission requires a legendary non-spell source",
        ));
    }
    if ability.active_zone != "all"
        || !ability.ability_id.starts_with("static:")
        || !ability.effects.is_empty()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.destination.is_some()
    {
        return Err(LoweringError::native(
            "unsupported game.setup static shell envelope",
        ));
    }

    match ability.template_id() {
        Some("printed-commander-eligibility-v1") => {
            if !ability.handlers.is_empty()
                || !ability.has_coverage("printed_commander_eligibility")
                || ability.capability_dependencies.as_slice()
                    != ["format.commander.printed_eligibility"]
            {
                return Err(LoweringError::native(
                    "unsupported printed-commander-eligibility-v1 envelope",
                ));
            }
            Ok(AbilityOutcome::static_ability(
                face_id,
                ability.key.clone(),
                AbilityKind::CommanderPermission {
                    permission: CommanderPermission::MayBeCommander,
                },
            ))
        }
        Some("commander-pairing-eligibility-v1") => {
            if !ability.has_coverage("commander_pairing_eligibility")
                || ability.capability_dependencies.len() != 1
            {
                return Err(LoweringError::native(
                    "unsupported commander-pairing-eligibility-v1 envelope",
                ));
            }
            let cap = ability.capability_dependencies[0].as_str();
            let matched: Vec<_> = COMMANDER_PAIRING_SPECS
                .iter()
                .filter(|(tag, expected_cap, _)| *expected_cap == cap && ability.has_coverage(tag))
                .collect();
            if matched.len() != 1 {
                return Err(LoweringError::native(format!(
                    "commander-pairing-eligibility-v1 lacks a unique verified pairing declaration for capability {cap:?}"
                )));
            }
            let (tag, _, pairing) = *matched[0];
            let partner_name = if pairing == CommanderPairingKind::PartnerWith {
                Some(parse_partner_with_handler(ability, &ctx.record.name)?)
            } else if !ability.handlers.is_empty() {
                return Err(LoweringError::native(
                    "non-partner-with commander pairing cannot carry handlers",
                ));
            } else {
                None
            };
            Ok(AbilityOutcome::static_ability_with_pseudo(
                face_id,
                ability.key.clone(),
                AbilityKind::CommanderPermission {
                    permission: CommanderPermission::Pairing {
                        pairing,
                        partner_name,
                    },
                },
                vec![tag.to_string()],
            ))
        }
        _ => Err(LoweringError::native(
            "unsupported ability envelope for event \"game.setup\"",
        )),
    }
}

fn operation_name(op: &Operation) -> Option<String> {
    serde_json::to_value(op)
        .ok()
        .and_then(|value| value.get("op").and_then(Value::as_str).map(str::to_string))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    const ORACLE_ID: &str = "00000000-0000-0000-0000-000000000001";

    fn hash_64(ch: char) -> String {
        std::iter::repeat_n(ch, 64).collect()
    }

    fn base_record(name: &str, type_line: &str, mana_cost: Option<&str>) -> CardRecord {
        CardRecord {
            oracle_id: ORACLE_ID.to_string(),
            name: name.to_string(),
            layout: "normal".to_string(),
            type_line: type_line.to_string(),
            mana_cost: mana_cost.map(str::to_string),
            colors: vec![],
            color_identity: vec![],
            keywords: vec![],
            power: None,
            toughness: None,
            loyalty: None,
            defense: None,
            commander_legal: true,
            faces: vec![],
            oracle_text: String::new(),
            ..CardRecord::default()
        }
    }

    fn base_program() -> CardProgram {
        CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            compiler_version: "oracle-ir-v2".to_string(),
            trust_level: "trusted".to_string(),
            requires_arbiter: false,
            abilities: vec![],
            residuals: vec![],
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                name: "Test".to_string(),
                type_line: "Artifact".to_string(),
                ..FaceIR::default()
            }],
            oracle_source_hash: hash_64('a'),
            rulings_source_hash: hash_64('b'),
            fingerprint: hash_64('c'),
        }
    }

    #[test]
    fn header_supports_compound_lands_and_v6_complex_mana_costs() {
        let artifact_land = base_record("Seat", "Artifact Land", None);
        let program = base_program();
        assert_eq!(
            lower_card_record(&artifact_land, &program, 5).status,
            CardStatus::BlockedNative
        );
        let lowered = lower_card_record(&artifact_land, &program, 6);
        assert_eq!(lowered.status, CardStatus::Lowered);
        let card = lowered.card.unwrap();
        assert_eq!(card.card_types, vec![CardType::Land, CardType::Artifact]);
        assert!(card.mana_cost.is_none());

        let ench_land = base_record("Urza's Saga Test", "Enchantment Land", None);
        let lowered_ench = lower_card_record(&ench_land, &program, 6);
        assert_eq!(lowered_ench.status, CardStatus::Lowered);
        assert_eq!(
            lowered_ench.card.unwrap().card_types,
            vec![CardType::Land, CardType::Enchantment]
        );

        let mut hybrid = base_record("Hybrid Creature", "Creature — Human", Some("{1}{W/U}{2/R}{G/P}{S}"));
        hybrid.power = Some("2".to_string());
        hybrid.toughness = Some("2".to_string());
        hybrid.colors = vec!["W".to_string(), "U".to_string(), "R".to_string(), "G".to_string()];
        hybrid.color_identity = hybrid.colors.clone();
        assert_eq!(
            lower_card_record(&hybrid, &program, 5).status,
            CardStatus::BlockedNative
        );
        assert_eq!(
            lower_card_record(&hybrid, &program, 6).status,
            CardStatus::Lowered
        );

        let bad_mana = base_record("Bad Mana", "Artifact", Some("{2}{Z}"));
        assert_eq!(
            lower_card_record(&bad_mana, &program, 6).status,
            CardStatus::BlockedNative
        );
    }

    #[test]
    fn header_supports_kindred_and_rejects_unsupported_combinations() {
        let program = base_program();
        let kindred = base_record("Tribal Artifact", "Kindred Artifact", Some("{2}"));
        assert_eq!(
            lower_card_record(&kindred, &program, 5).status,
            CardStatus::BlockedNative
        );
        let proj = lower_card_record(&kindred, &program, 6);
        assert_eq!(proj.status, CardStatus::Lowered);
        let kindred_types = proj.card.unwrap().card_types;
        assert_eq!(kindred_types.len(), 2);
        assert!(kindred_types.contains(&CardType::Artifact));
        assert!(kindred_types.contains(&CardType::Kindred));

        let kindred_instant = base_record("Tribal Instant", "Kindred Instant — Goblin", Some("{R}"));
        assert_eq!(
            lower_card_record(&kindred_instant, &program, 5).status,
            CardStatus::BlockedNative
        );
        let proj_spell = lower_card_record(&kindred_instant, &program, 6);
        assert_eq!(proj_spell.status, CardStatus::BlockedNative);
        assert!(proj_spell.card_issue.unwrap().contains("casting program"));

        let kindred_only = base_record("Bare Kindred", "Kindred", Some("{1}"));
        assert_eq!(
            lower_card_record(&kindred_only, &program, 6).status,
            CardStatus::BlockedNative
        );

        let snow_instant = base_record("Snow Bolt", "Snow Instant", Some("{R}"));
        assert_eq!(
            lower_card_record(&snow_instant, &program, 6).status,
            CardStatus::BlockedNative
        );

        let world_ench = base_record("Concordant", "World Enchantment", Some("{G}"));
        assert_eq!(
            lower_card_record(&world_ench, &program, 6).status,
            CardStatus::Lowered
        );
        assert_eq!(
            lower_card_record(&world_ench, &program, 5).status,
            CardStatus::BlockedNative
        );
    }

    #[test]
    fn upstream_and_residuals_fail_closed() {
        let mut record = base_record("Vanilla", "Creature — Bear", Some("{1}{G}"));
        record.power = Some("2".to_string());
        record.toughness = Some("2".to_string());
        record.colors = vec!["G".to_string()];
        record.color_identity = vec!["G".to_string()];

        let mut with_residual = base_program();
        with_residual.residuals.push(json!({"kind": "uncompiled"}));
        let proj = lower_card_record(&record, &with_residual, 6);
        assert_eq!(proj.status, CardStatus::BlockedUpstream);
        assert!(proj.card.is_none());
        assert!(proj.card_issue.unwrap().contains("residual"));

        let mut untrusted = base_program();
        untrusted.trust_level = "review".to_string();
        assert_eq!(
            lower_card_record(&record, &untrusted, 6).status,
            CardStatus::BlockedUpstream
        );

        let mut arbiter = base_program();
        arbiter.requires_arbiter = true;
        assert_eq!(
            lower_card_record(&record, &arbiter, 6).status,
            CardStatus::BlockedUpstream
        );
    }

    #[test]
    fn multi_face_header_scopes_primary_and_fails_closed_on_secondary() {
        let front = FaceIR {
            face_id: "front".to_string(),
            name: "Day Bear".to_string(),
            type_line: "Creature — Bear".to_string(),
            mana_cost: Some("{1}{G}".to_string()),
            power: Some("2".to_string()),
            toughness: Some("2".to_string()),
            ..FaceIR::default()
        };
        let back_clean = FaceIR {
            face_id: "back".to_string(),
            name: "Night Bear".to_string(),
            type_line: "Creature — Bear".to_string(),
            ..FaceIR::default()
        };
        let mut record = base_record("Day Bear // Night Bear", "Creature — Bear // Creature — Bear", Some("{1}{G}"));
        record.layout = "transform".to_string();
        record.colors = vec!["G".to_string()];
        record.color_identity = vec!["G".to_string()];
        record.faces = vec![front.clone(), back_clean.clone()];

        let mut program = base_program();
        program.faces = vec![front.clone(), back_clean.clone()];
        let ok = lower_card_record(&record, &program, 6);
        assert_eq!(ok.status, CardStatus::Lowered);

        // Missing printed faces metadata fails closed.
        let mut missing_record_faces = record.clone();
        missing_record_faces.faces.clear();
        assert_eq!(
            lower_card_record(&missing_record_faces, &program, 6).status,
            CardStatus::BlockedNative
        );

        // Secondary face carrying oracle text fails closed.
        let mut back_with_text = back_clean.clone();
        back_with_text.oracle_text = "Flying".to_string();
        let mut record_text = record.clone();
        record_text.faces = vec![front.clone(), back_with_text.clone()];
        let mut prog_text = program.clone();
        prog_text.faces = vec![front.clone(), back_with_text];
        let blocked_text = lower_card_record(&record_text, &prog_text, 6);
        assert_eq!(blocked_text.status, CardStatus::BlockedNative);
        assert!(blocked_text.card_issue.unwrap().contains("secondary face"));

        // Secondary face carrying an ability fails closed.
        let mut prog_ability = program.clone();
        prog_ability.abilities.push(AbilityIR {
            key: format!("{ORACLE_ID}:static:back:n1"),
            ability_id: "static:back:n1".to_string(),
            face_id: Some("back".to_string()),
            event: "continuous".to_string(),
            active_zone: "battlefield".to_string(),
            ..AbilityIR::default()
        });
        let blocked_ab = lower_card_record(&record, &prog_ability, 6);
        assert_eq!(blocked_ab.status, CardStatus::BlockedNative);
        assert!(blocked_ab.card_issue.unwrap().contains("secondary-face"));
    }

    #[test]
    fn keyword_closure_matching_fails_closed_on_mismatch() {
        let mut record = base_record("Bear", "Creature — Bear", Some("{1}{G}"));
        record.power = Some("2".to_string());
        record.toughness = Some("2".to_string());
        record.keywords = vec!["Flying".to_string()];
        let program = base_program();
        let proj = lower_card_record(&record, &program, 6);
        assert_eq!(proj.status, CardStatus::BlockedNative);
        assert!(proj.card_issue.unwrap().contains("keyword closure"));
    }

    #[test]
    fn multi_face_transform_face_name_ids_scope_primary_and_reject_mismatches() {
        let front = FaceIR {
            face_id: "Day Bear".to_string(),
            name: "Day Bear".to_string(),
            type_line: "Creature — Bear".to_string(),
            mana_cost: Some("{1}{G}".to_string()),
            power: Some("2".to_string()),
            toughness: Some("2".to_string()),
            ..FaceIR::default()
        };
        let back_clean = FaceIR {
            face_id: "Night Bear".to_string(),
            name: "Night Bear".to_string(),
            type_line: "Creature — Bear".to_string(),
            ..FaceIR::default()
        };
        let mut record = base_record(
            "Day Bear // Night Bear",
            "Creature — Bear // Creature — Bear",
            Some("{1}{G}"),
        );
        record.layout = "transform".to_string();
        record.colors = vec!["G".to_string()];
        record.color_identity = vec!["G".to_string()];
        record.faces = vec![front.clone(), back_clean.clone()];

        // program.faces order is reversed (like Ulvenwald Captive // Ulvenwald Abomination).
        let mut program = base_program();
        program.faces = vec![back_clean.clone(), front.clone()];
        let ok = lower_card_record(&record, &program, 6);
        assert_eq!(ok.status, CardStatus::Lowered);
        assert!(ok.card.unwrap().spell_ability().unwrap().id.ends_with(":spell:Day Bear"));

        // Reordered record.faces whose first name disagrees with record.name fails closed.
        let mut swapped_record = record.clone();
        swapped_record.faces = vec![back_clean.clone(), front.clone()];
        let blocked_swap = lower_card_record(&swapped_record, &program, 6);
        assert_eq!(blocked_swap.status, CardStatus::BlockedNative);
        assert!(blocked_swap.card_issue.unwrap().contains("lacks a verified primary face"));

        // Secondary-face ability with face-name face_id still fails closed as secondary-face.
        let mut prog_sec_ab = program.clone();
        prog_sec_ab.abilities.push(AbilityIR {
            key: format!("{ORACLE_ID}:static:Night Bear:n1"),
            ability_id: "static:Night Bear:n1".to_string(),
            face_id: Some("Night Bear".to_string()),
            event: "continuous".to_string(),
            active_zone: "battlefield".to_string(),
            ..AbilityIR::default()
        });
        let blocked_sec = lower_card_record(&record, &prog_sec_ab, 6);
        assert_eq!(blocked_sec.status, CardStatus::BlockedNative);
        let sec_issue = blocked_sec.card_issue.unwrap();
        assert!(sec_issue.contains("secondary-face"));
        assert!(!sec_issue.contains("lacks a verified primary face"));

        // Split layout with face-name face_ids (neither "front" nor "left") fails closed.
        let mut split_record = record.clone();
        split_record.layout = "split".to_string();
        let blocked_split = lower_card_record(&split_record, &program, 6);
        assert_eq!(blocked_split.status, CardStatus::BlockedNative);
        assert!(blocked_split.card_issue.unwrap().contains("lacks a verified primary face"));
    }

    #[test]
    fn game_setup_lowers_commander_pairing_and_eligibility_strictly() {
        let mut record = base_record("Halsin Test", "Legendary Creature — Elf Druid", Some("{3}{G}"));
        record.power = Some("2".to_string());
        record.toughness = Some("2".to_string());
        record.colors = vec!["G".to_string()];
        record.color_identity = vec!["G".to_string()];
        record.keywords = vec!["Choose a background".to_string()];

        let bg_ability = AbilityIR {
            key: format!("{ORACLE_ID}:static:front:n2"),
            ability_id: "static:front:n2".to_string(),
            face_id: Some("front".to_string()),
            event: "game.setup".to_string(),
            active_zone: "all".to_string(),
            coverage: vec![
                "generated_oracle_ir".to_string(),
                "activated_ability".to_string(),
                "commander_pairing_eligibility".to_string(),
                "choose a background".to_string(),
            ],
            capability_dependencies: vec!["format.commander.pairing.choose_background".to_string()],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "commander-pairing-eligibility-v1"
            }),
            ..AbilityIR::default()
        };
        let mut program = base_program();
        program.abilities = vec![bg_ability.clone()];

        // Requires schema-v6.
        assert_eq!(
            lower_card_record(&record, &program, 5).status,
            CardStatus::BlockedNative
        );

        let proj = lower_card_record(&record, &program, 6);
        assert_eq!(proj.status, CardStatus::Lowered);
        let card = proj.card.unwrap();
        assert!(card.abilities.iter().any(|ab| {
            matches!(
                &ab.kind,
                AbilityKind::CommanderPermission {
                    permission: CommanderPermission::Pairing {
                        pairing: CommanderPairingKind::ChooseABackground,
                        partner_name: None,
                    }
                }
            )
        }));

        // Non-legendary fails closed.
        let mut non_leg = record.clone();
        non_leg.type_line = "Creature — Elf Druid".to_string();
        assert_eq!(
            lower_card_record(&non_leg, &program, 6).status,
            CardStatus::BlockedNative
        );

        // Wrong active zone or unexpected effects fail closed.
        let mut bad_zone_prog = program.clone();
        bad_zone_prog.abilities[0].active_zone = "battlefield".to_string();
        assert_eq!(
            lower_card_record(&record, &bad_zone_prog, 6).status,
            CardStatus::BlockedNative
        );

        // Unexpected handler on non-partner-with fails closed.
        let mut bad_handler_prog = program.clone();
        bad_handler_prog.abilities[0].handlers.push(json!({"handler_id": "extra"}));
        assert_eq!(
            lower_card_record(&record, &bad_handler_prog, 6).status,
            CardStatus::BlockedNative
        );

        // Unknown template fails closed.
        let mut unknown_tpl_prog = program.clone();
        unknown_tpl_prog.abilities[0].provenance = json!({
            "face_id": "front",
            "template_id": "unknown-setup-v1"
        });
        assert_eq!(
            lower_card_record(&record, &unknown_tpl_prog, 6).status,
            CardStatus::BlockedNative
        );

        // Partner with valid closed handler lowers; bool schema_version and self-name fail closed.
        let mut pw_record = record.clone();
        pw_record.keywords = vec!["Partner with".to_string()];
        let pw_ability = AbilityIR {
            key: format!("{ORACLE_ID}:static:front:n1:pairing"),
            ability_id: "static:front:n1:pairing".to_string(),
            face_id: Some("front".to_string()),
            event: "game.setup".to_string(),
            active_zone: "all".to_string(),
            coverage: vec![
                "commander_pairing_eligibility".to_string(),
                "partner with".to_string(),
            ],
            capability_dependencies: vec!["format.commander.pairing.partner_with".to_string()],
            handlers: vec![json!({
                "handler_id": "ability.static.partner-with.v1",
                "schema_version": 1,
                "event": "game.setup",
                "fragment": {
                    "kind": "partner_with",
                    "value": {
                        "partner_name": "Krav, the Unredeemed",
                        "schema_version": 1
                    }
                }
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "commander-pairing-eligibility-v1"
            }),
            ..AbilityIR::default()
        };
        let mut pw_prog = base_program();
        pw_prog.abilities = vec![pw_ability];
        let pw_ok = lower_card_record(&pw_record, &pw_prog, 6);
        assert_eq!(pw_ok.status, CardStatus::Lowered);
        assert!(pw_ok.card.unwrap().abilities.iter().any(|ab| {
            matches!(
                &ab.kind,
                AbilityKind::CommanderPermission {
                    permission: CommanderPermission::Pairing {
                        pairing: CommanderPairingKind::PartnerWith,
                        partner_name: Some(name),
                    }
                } if name == "Krav, the Unredeemed"
            )
        }));

        let mut pw_bool_ver = pw_prog.clone();
        pw_bool_ver.abilities[0].handlers[0]["fragment"]["value"]["schema_version"] = json!(true);
        assert_eq!(
            lower_card_record(&pw_record, &pw_bool_ver, 6).status,
            CardStatus::BlockedNative
        );

        let mut pw_self = pw_prog.clone();
        pw_self.abilities[0].handlers[0]["fragment"]["value"]["partner_name"] = json!("Halsin Test");
        assert_eq!(
            lower_card_record(&pw_record, &pw_self, 6).status,
            CardStatus::BlockedNative
        );

        // printed-commander-eligibility-v1 lowers to MayBeCommander.
        let mut pw_elig_record = base_record("Nahiri Test", "Legendary Planeswalker — Nahiri", Some("{3}{W}{W}"));
        pw_elig_record.loyalty = Some("5".to_string());
        pw_elig_record.colors = vec!["W".to_string()];
        pw_elig_record.color_identity = vec!["W".to_string()];
        let mut elig_prog = base_program();
        elig_prog.abilities = vec![AbilityIR {
            key: format!("{ORACLE_ID}:static:front:n3"),
            ability_id: "static:front:n3".to_string(),
            face_id: Some("front".to_string()),
            event: "game.setup".to_string(),
            active_zone: "all".to_string(),
            coverage: vec!["printed_commander_eligibility".to_string()],
            capability_dependencies: vec!["format.commander.printed_eligibility".to_string()],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "printed-commander-eligibility-v1"
            }),
            ..AbilityIR::default()
        }];
        let elig_ok = lower_card_record(&pw_elig_record, &elig_prog, 6);
        assert_eq!(elig_ok.status, CardStatus::Lowered);
        assert!(elig_ok.card.unwrap().abilities.iter().any(|ab| {
            matches!(
                &ab.kind,
                AbilityKind::CommanderPermission {
                    permission: CommanderPermission::MayBeCommander
                }
            )
        }));
    }

    #[test]
    fn scry_keyword_closure_matches_only_when_scry_instruction_is_lowered() {
        let mut record = base_record("Opt", "Instant", Some("{U}"));
        record.colors = vec!["U".to_string()];
        record.color_identity = vec!["U".to_string()];
        record.keywords = vec!["Scry".to_string()];

        let opt_ability = AbilityIR {
            key: format!("{ORACLE_ID}:spell:front"),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            coverage: vec![
                "generated_oracle_ir".to_string(),
                "spell_resolution".to_string(),
                "scry".to_string(),
                "cr-121-drawing-a-card".to_string(),
            ],
            capability_dependencies: vec![
                "library.scry.fixed_controller".to_string(),
                "zone.draw.library_to_hand".to_string(),
            ],
            effects: vec![
                json!({"op": "scry", "player": "$controller", "count": 1}),
                json!({"op": "draw", "player": "$controller", "count": 1, "private": true}),
            ],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "composed-spell-effect-sequence-v1"
            }),
            ..AbilityIR::default()
        };
        let mut program = base_program();
        program.abilities = vec![opt_ability];

        let ok = lower_card_record(&record, &program, 6);
        assert_eq!(ok.status, CardStatus::Lowered);
        let card = ok.card.unwrap();
        assert!(card.keywords.is_empty());
        assert!(card.spell_ability().unwrap().instructions.iter().any(|op| {
            matches!(
                op,
                Operation::Library {
                    instruction: LibraryInstruction::Scry { count: 1 }
                }
            )
        }));

        // Card claiming "Scry" without any lowered Scry instruction fails closed.
        let mut no_scry_prog = program.clone();
        no_scry_prog.abilities[0].effects = vec![
            json!({"op": "draw", "player": "$controller", "count": 1, "private": true}),
        ];
        let blocked = lower_card_record(&record, &no_scry_prog, 6);
        assert_eq!(blocked.status, CardStatus::BlockedNative);
        assert!(blocked.card_issue.unwrap().contains("keyword closure"));

        // Card omitting "Scry" from printed keywords still lowers when Scry op is present.
        let mut no_kw_record = record.clone();
        no_kw_record.keywords.clear();
        assert_eq!(
            lower_card_record(&no_kw_record, &program, 6).status,
            CardStatus::Lowered
        );
    }
}
