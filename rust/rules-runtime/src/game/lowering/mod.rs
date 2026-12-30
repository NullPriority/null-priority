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
    CastPermission, CostSpec, Keyword, ManaColor, ManaColorDomain, ManaCost, ManaOutput,
    ModeDefinition, ModeId, Operation, TargetRequirement, TokenDefinition, TriggerEvent,
};
use serde_json::Value;
use std::collections::BTreeSet;

/// Lower a captured `CardRecord` and `CardProgram` into a strict `CardProjection`.
///
/// Fails closed on unsupported layouts, faces, supertypes, types (including `Kindred`/`Tribal`),
/// mana prices, colors, stats, or unlowered abilities.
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
                    finding.native_kind = Some(ability_kind_name(&ability_def.kind).to_string());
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

struct ParsedHeader {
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
}

fn validate_header(
    record: &CardRecord,
    program: &CardProgram,
    schema_version: u16,
) -> LoweringResult<ParsedHeader> {
    if record.layout != "normal"
        || !record.faces.is_empty()
        || program.faces.len() != 1
        || program.faces[0].face_id != "front"
    {
        return Err(LoweringError::native(format!(
            "unsupported printed card layout or face structure ({:?})",
            record.layout
        )));
    }

    let (supertypes, raw_types, raw_subtypes) = input::parse_type_line(&record.type_line);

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

    if raw_types.iter().any(|t| t == "kindred" || t == "tribal") {
        return Err(LoweringError::native(
            "unsupported card type kindred (missing from native CardType enum)",
        ));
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
    if record.loyalty.is_some() && !(schema_version >= 6 && is_planeswalker) {
        return Err(LoweringError::native(
            "loyalty value requires a schema-v6 planeswalker card form",
        ));
    }
    if record.defense.is_some() && !(schema_version >= 6 && is_battle) {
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
    if ((is_land || is_spell_form) && card_types.len() != 1) || (basic && !is_land) {
        return Err(LoweringError::native("unsupported card type combination"));
    }

    let mut subtypes = raw_subtypes;
    subtypes.sort();
    subtypes.dedup();
    let is_saga = subtypes.iter().any(|s| s == "saga");
    if is_saga && (schema_version < 6 || !card_types.contains(&CardType::Enchantment)) {
        return Err(LoweringError::native(
            "Saga requires schema-v6 with Enchantment card type",
        ));
    }

    let raw_mana = record.mana_cost.as_deref().unwrap_or("").trim();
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

    let (parsed_cost, complex_symbols) = input::parse_printed_mana_cost(record.mana_cost.as_deref())
        .map_err(LoweringError::native)?;
    if !complex_symbols.is_empty()
        && !(schema_version >= 4 && complex_symbols.as_slice() == ["X"])
    {
        return Err(LoweringError::native(format!(
            "unsupported printed mana price {:?}",
            record.mana_cost
        )));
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
    })
}

struct AbilityOutcome {
    face_id: Option<String>,
    ability: Option<AbilityDefinition>,
    keywords: Vec<Keyword>,
    pseudo_keywords: Vec<String>,
    qualified_tags: Vec<String>,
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
            return Ok(AbilityOutcome {
                face_id,
                ability: Some(make_ability(ability.key.clone(), kind, vec![], vec![], None, vec![], None)),
                keywords: vec![],
                pseudo_keywords: vec![],
                qualified_tags: vec![],
            });
        }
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
        return Ok(AbilityOutcome {
            face_id,
            ability: None,
            keywords: vec![Keyword::Phasing],
            pseudo_keywords: vec![],
            qualified_tags: vec![],
        });
    }

    // V5+ cast permissions and V6 umbra armor.
    if v5 {
        if v6 {
            if let Some(kind) = attachments::lower_umbra(&ctx, ability)? {
                return Ok(AbilityOutcome {
                    face_id,
                    ability: Some(make_ability(ability.key.clone(), kind, vec![], vec![], None, vec![], None)),
                    keywords: vec![],
                    pseudo_keywords: vec!["umbra armor".to_string()],
                    qualified_tags: vec![],
                });
            }
        }
        if let Some(kind) = cast_permissions::lower_cast_permission(&ctx, ability)? {
            let printed = match &kind {
                AbilityKind::CastPermission { permission } => cast_permission_keyword(permission),
                _ => None,
            };
            return Ok(AbilityOutcome {
                face_id,
                ability: Some(make_ability(ability.key.clone(), kind, vec![], vec![], None, vec![], None)),
                keywords: vec![],
                pseudo_keywords: printed.into_iter().map(str::to_string).collect(),
                qualified_tags: vec![],
            });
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
            return Ok(AbilityOutcome {
                face_id,
                ability: None,
                keywords: vec![],
                pseudo_keywords: vec!["enchant".to_string()],
                qualified_tags: vec![],
            });
        }
        if ability.event == "zone.change" {
            if let Some(kind) = entry::lower_entry(&ctx, ability)? {
                if !ability.effects.is_empty() || ability.target_schema.is_some() {
                    return Err(LoweringError::native(
                        "entry rule cannot erase effects or targets",
                    ));
                }
                return Ok(AbilityOutcome {
                    face_id,
                    ability: Some(make_ability(ability.key.clone(), kind, vec![], vec![], None, vec![], None)),
                    keywords: vec![],
                    pseudo_keywords: vec![],
                    qualified_tags: vec![],
                });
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
            return Ok(AbilityOutcome {
                face_id,
                ability: Some(make_ability(ability.key.clone(), kind, vec![], vec![], None, vec![], None)),
                keywords: vec![],
                pseudo_keywords: vec![],
                qualified_tags: vec![],
            });
        }
    }

    // Printed keyword declarations on `continuous`.
    if ability.event == "continuous" {
        if let Some(kind) = continuous::lower_continuous(&ctx, ability)? {
            return Ok(AbilityOutcome {
                face_id,
                ability: Some(make_ability(ability.key.clone(), kind, vec![], vec![], None, vec![], None)),
                keywords: vec![],
                pseudo_keywords: vec![],
                qualified_tags: vec![],
            });
        }
        let (keywords, pseudo_keywords) = lower_printed_keywords(ability, v4, v6)?;
        return Ok(AbilityOutcome {
            face_id,
            ability: None,
            keywords,
            pseudo_keywords,
            qualified_tags: vec![],
        });
    }

    // Intrinsic basic land mana abilities.
    if ability.event == "intrinsic_ability" && header.is_land {
        let kind = lower_intrinsic_mana(ability, &header.subtypes)?;
        return Ok(AbilityOutcome {
            face_id,
            ability: Some(make_ability(ability.key.clone(), kind, vec![], vec![], None, vec![], None)),
            keywords: vec![],
            pseudo_keywords: vec![],
            qualified_tags: vec![],
        });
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
        return Ok(AbilityOutcome {
            face_id,
            ability: Some(make_ability(
                ability.key.clone(),
                kind,
                vec![],
                vec![],
                cost,
                modes,
                mode_count,
            )),
            keywords: vec![],
            pseudo_keywords,
            qualified_tags: vec![],
        });
    }

    let target_requirements: Vec<TargetRequirement> = match &ability.target_schema {
        Some(schema) => targets::lower_targets(&ctx, schema)?,
        None => Vec::new(),
    };
    let mut lowered_instructions: Vec<Operation> = Vec::with_capacity(ability.effects.len());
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

    Ok(AbilityOutcome {
        face_id,
        ability: Some(make_ability(
            ability.key.clone(),
            kind,
            target_requirements,
            lowered_instructions,
            cost,
            vec![],
            None,
        )),
        keywords: vec![],
        pseudo_keywords,
        qualified_tags: vec![],
    })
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
    Ok(AbilityKind::Activated {
        activation: ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                mana: ManaCost {
                    generic: 0,
                    colored: [0; 6],
                },
                tap_source: true,
                sacrifice_source: false,
                life_payment: 0,
                loyalty_delta: None,
                crew_power: None,
            },
            result: ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(
                vec![color],
            ))),
            spend_restriction: None,
            requirements: Default::default(),
        },
    })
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
    if !header.complex_symbols.is_empty()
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
            parse_stat(record.power.as_deref(), "power", &abilities)?,
            parse_stat(record.toughness.as_deref(), "toughness", &abilities)?,
        )
    } else if record.power.is_some() || record.toughness.is_some() {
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
                format!("{}:spell:front", record.oracle_id),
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
        CastPermission::CannotBeCountered
        | CastPermission::AlternativeFixedMana { .. }
        | CastPermission::PrintedPublicZones { .. }
        | CastPermission::RestrictedWindow { .. } => None,
    }
}

fn ability_kind_name(kind: &AbilityKind) -> &'static str {
    match kind {
        AbilityKind::Spell => "spell",
        AbilityKind::OverloadedSpell { .. } => "overloaded_spell",
        AbilityKind::CastPermission { .. } => "cast_permission",
        AbilityKind::UnlimitedHandSize => "unlimited_hand_size",
        AbilityKind::Activated { .. } => "activated",
        AbilityKind::Triggered { .. } => "triggered",
        AbilityKind::Continuous { .. } => "continuous",
        AbilityKind::CastCost { .. } => "cast_cost",
        AbilityKind::DamageRule { .. } => "damage_rule",
        AbilityKind::Entry { .. } => "entry",
        AbilityKind::StatDefinition { .. } => "stat_definition",
        AbilityKind::QualifiedContinuous { .. } => "qualified_continuous",
        AbilityKind::QualifiedContinuousGroup { .. } => "qualified_continuous_group",
        AbilityKind::EquipGrant { .. } => "equip_grant",
        AbilityKind::GrantedEquip { .. } => "granted_equip",
        AbilityKind::CommanderPermission { .. } => "commander_permission",
        AbilityKind::BandsWithOther { .. } => "bands_with_other",
        AbilityKind::UmbraArmor => "umbra_armor",
        AbilityKind::ImmediateManaRider { .. } => "immediate_mana_rider",
        AbilityKind::BlockerRestriction { .. } => "blocker_restriction",
    }
}

fn operation_name(op: &Operation) -> Option<String> {
    serde_json::to_value(op)
        .ok()
        .and_then(|value| value.get("op").and_then(Value::as_str).map(str::to_string))
}
