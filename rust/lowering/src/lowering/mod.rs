//! Rust V6 Lowering / Strict Projection / Gap-Ranking pipeline.
//!
//! Consumes captured `CardRecord` / `CardProgram` JSON (while `quorune/oracle_ir` stays in Python)
//! and lowers directly into `_np_rules_native::game::artifacts::*` types with zero mirror structs.

pub(crate) mod prevention_damage_ext;

pub mod action_permission_rules;
pub mod opening_hand_reveal;
pub mod activations;
pub mod attachments;
pub mod batch_ops;
pub mod battles_vehicles;
pub mod bestow_granted;
mod awaken;
pub mod cast_permissions;
pub mod choose_option;
pub mod combat_block_rules;
pub mod combat_restrictions;
pub mod context;
pub mod continuous;
mod enlist;
pub mod costs;
pub mod damage_rules;
pub mod deck_construction;
pub mod delayed_trigger;
pub mod entry;
pub mod face_down;
pub mod gain_control;
pub mod input;
mod chosen_entry_type;
mod max_speed;
mod result_draws;
mod cases;
pub mod instructions;
mod keyword_dispatch;
mod printed_x_spells;
mod printed_mana;
pub mod layouts_extra;
pub mod life_replacement;
pub mod linked_exile;
mod miracle;
mod first_draw_reveal;
pub mod mana_op;
pub mod mana_rider;
pub mod move_ops;
pub mod predicates;
pub mod prevention;
pub mod project;
pub mod quantities;
pub mod rank;
pub mod saga;
pub mod tap_state;
pub mod targets;
pub mod tokens;
mod die_token_triggers;
mod death_power_tokens;
pub mod transform_layouts;
pub mod triggers;

pub use context::{
    AbilityFinding, CardProjection, CardStatus, LoweringContext, LoweringError, LoweringResult,
};
pub use input::{AbilityIR, CardProgram, CardRecord, FaceIR};

use _np_rules_native::game::artifacts::cost::{BargainCostSpec, CasualtyCostSpec, ConspireCostSpec};
use _np_rules_native::game::artifacts::continuous::GrantedAbility;
use _np_rules_native::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationAccess, AuraEnchant, CardDefinition,
    CardFaceDefinition, CardLayout, CardProvenance, CardType, CastPermission,
    CommanderPairingKind, CommanderPermission, CostSpec, Keyword, LibraryInstruction, ManaColor,
    ManaCost, ModeDefinition, ModeId, Operation, TargetRequirement, TokenDefinition, TriggerEvent,
};
use _np_rules_native::game::state::{LibraryPosition, Zone};
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};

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
    let mut equipment_parents = std::collections::BTreeSet::new();

    let blocked =
        |status: CardStatus, issue: String, findings: Vec<AbilityFinding>| CardProjection {
            oracle_id: record.oracle_id.clone(),
            name: record.name.clone(),
            status,
            card: None,
            derivatives: Vec::new(),
            findings,
            card_issue: Some(issue),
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

    if let Err(error) = printed_mana::verified_physical_special_prices(record, program, schema_version) {
        return blocked(header_status, error.message, findings);
    }

    // Corpus shards (`corpus_enriched_jsonl`) omit `mana_cost` on `program.faces[0]`
    // for single-face cards while keeping `record.mana_cost` populated. Backfill `{X}`
    // here so `costs::lower_spell_cost` sees the printed `{X}` cost instead of silently
    // returning `x_units = 0` and triggering a false mismatch in `finalize_card_definition`.
    // All strict checks in `costs::lower_spell_cost` remain enforced verbatim.
    let normalized_program: Option<CardProgram> = if record.faces.is_empty()
        && program.faces.len() == 1
        && program.faces[0].mana_cost.is_none()
        && record
            .mana_cost
            .as_deref()
            .is_some_and(|raw| raw.contains("{X}") || raw.contains("{x}"))
    {
        let mut cloned = program.clone();
        cloned.faces[0].mana_cost = record.mana_cost.clone();
        Some(cloned)
    } else if !record.faces.is_empty()
        && program.faces.iter().any(|pf| {
            pf.mana_cost.is_none()
                && record.faces.iter().any(|rf| {
                    rf.face_id == pf.face_id
                        && rf
                            .mana_cost
                            .as_deref()
                            .is_some_and(|raw| raw.contains("{X}") || raw.contains("{x}"))
                })
        })
    {
        let mut cloned = program.clone();
        for pf in &mut cloned.faces {
            if pf.mana_cost.is_none() {
                if let Some(raw) = record
                    .faces
                    .iter()
                    .find(|rf| rf.face_id == pf.face_id)
                    .and_then(|rf| rf.mana_cost.as_deref())
                    .filter(|raw| raw.contains("{X}") || raw.contains("{x}"))
                {
                    pf.mana_cost = Some(raw.to_string());
                }
            }
        }
        Some(cloned)
    } else {
        None
    };
    let program = normalized_program.as_ref().unwrap_or(program);

    let base_ctx = LoweringContext::new(record, program, schema_version);
    let secondary_header = header
        .secondary_face
        .as_ref()
        .map(|sec| secondary_header_view(&header, sec));
    let mut primary_out = LoweredFaceOutputs::default();
    let mut role_parents = BTreeSet::new();
    let mut secondary_out = LoweredFaceOutputs::default();

    let mut granted_token_ids: BTreeSet<(Option<&str>, &str)> = BTreeSet::new();
    let mut granted_activated_token_ids: BTreeSet<(Option<&str>, &str)> = BTreeSet::new();
    let mut spell_granted_activated_ids: BTreeSet<(Option<&str>, &str)> = BTreeSet::new();
    let mut spell_granted_triggered_ids: BTreeSet<(Option<&str>, &str)> = BTreeSet::new();
    let mut spell_granted_activated_fragment_ids: BTreeSet<(Option<&str>, &str)> =
        BTreeSet::new();
    let mut spell_granted_triggered_bodies: BTreeMap<(Option<&str>, &str), AbilityDefinition> =
        BTreeMap::new();
    let mut granted_activated_seen: BTreeSet<(Option<&str>, &str)> = BTreeSet::new();
    fn collect_spell_granted_fragment_ids<'a>(
        triggered_out: &mut BTreeSet<(Option<&'a str>, &'a str)>,
        activated_out: &mut BTreeSet<(Option<&'a str>, &'a str)>,
        face_id: Option<&'a str>,
        effect: &'a Value,
    ) {
        if let Some(frags) = effect.get("ability_fragments").and_then(Value::as_array) {
            for frag in frags {
                let Some(id) = frag
                    .get("value")
                    .and_then(|v| v.get("ability_id"))
                    .and_then(Value::as_str)
                    .filter(|id| !id.trim().is_empty())
                else {
                    continue;
                };
                match frag.get("kind").and_then(Value::as_str) {
                    Some("granted_triggered") => {
                        triggered_out.insert((face_id, id));
                    }
                    Some("granted_activated") => {
                        activated_out.insert((face_id, id));
                    }
                    _ => {}
                }
            }
        }
        for nested_key in ["effects", "then", "else_effects", "followup", "branches"] {
            if let Some(children) = effect.get(nested_key).and_then(Value::as_array) {
                for child in children {
                    collect_spell_granted_fragment_ids(triggered_out, activated_out, face_id, child);
                }
            }
        }
    }
    fn collect_token_fragment_ids<'a>(
        granted_token_ids: &mut BTreeSet<(Option<&'a str>, &'a str)>,
        granted_activated_token_ids: &mut BTreeSet<(Option<&'a str>, &'a str)>,
        spell_granted_activated_ids: &mut BTreeSet<(Option<&'a str>, &'a str)>,
        face_id: Option<&'a str>,
        is_spell: bool,
        effect: &'a Value,
    ) {
        if let Some(frags) = effect
            .get("characteristics")
            .and_then(|c| c.get("ability_fragments"))
            .and_then(Value::as_array)
        {
            for frag in frags {
                let Some(id) = frag
                    .get("value")
                    .and_then(|v| v.get("ability_id"))
                    .and_then(Value::as_str)
                    .filter(|id| !id.trim().is_empty())
                else {
                    continue;
                };
                match frag.get("kind").and_then(Value::as_str) {
                    Some("granted_triggered") => {
                        granted_token_ids.insert((face_id, id));
                    }
                    Some("granted_activated") => {
                        granted_activated_token_ids.insert((face_id, id));
                        if is_spell {
                            spell_granted_activated_ids.insert((face_id, id));
                        }
                    }
                    _ => {}
                }
            }
        }
        if effect["op"] == "exile_public_graveyard_card_for_token"
            && effect["result"]["predicate"] == "committed_creature_card"
            && effect["result"]["schema_version"].as_u64() == Some(1)
            && let Some(token) = effect.pointer("/result/token_effect")
        {
            collect_token_fragment_ids(
                granted_token_ids, granted_activated_token_ids, spell_granted_activated_ids,
                face_id, is_spell, token,
            );
        }
        for nested_key in ["effects", "then", "else_effects", "followup", "branches"] {
            if let Some(children) = effect.get(nested_key).and_then(Value::as_array) {
                for child in children {
                    collect_token_fragment_ids(
                        granted_token_ids,
                        granted_activated_token_ids,
                        spell_granted_activated_ids,
                        face_id,
                        is_spell,
                        child,
                    );
                }
            }
        }
    }
    fn embed_granted_trigger_bodies_in_op(
        op: &mut Operation,
        face_id: Option<&str>,
        bodies: &BTreeMap<(Option<&str>, &str), AbilityDefinition>,
    ) -> LoweringResult<()> {
        let embed_modifier =
            |modifier: &mut _np_rules_native::game::layers::Modifier| -> LoweringResult<()> {
                for granted in &mut modifier.granted_abilities {
                    if let GrantedAbility::Triggered {
                        ability_id, body, ..
                    } = granted
                    {
                        if body.is_none() {
                            let Some(def) = bodies
                                .get(&(face_id, ability_id.as_str()))
                                .or_else(|| bodies.get(&(None, ability_id.as_str())))
                            else {
                                return Err(LoweringError::native(format!(
                                    "resolving spell granted_triggered {ability_id:?} lacks lowered companion trigger body"
                                )));
                            };
                            let mut embedded = def.clone();
                            embedded.id = ability_id.clone();
                            *body = Some(Box::new(embedded));
                        }
                    }
                }
                Ok(())
            };
        match op {
            Operation::ModifyTarget { modifier, .. }
            | Operation::ModifySource { modifier }
            | Operation::ModifySelection { modifier, .. }
            | Operation::ModifyTargetBoundSelection { modifier, .. } => embed_modifier(modifier),
            Operation::Sequence { body } | Operation::ReflexiveTrigger { body, .. } => {
                for child in body {
                    embed_granted_trigger_bodies_in_op(child, face_id, bodies)?;
                }
                Ok(())
            }
            Operation::Conditional {
                then_body,
                else_body,
                ..
            } => {
                for child in then_body.iter_mut().chain(else_body.iter_mut()) {
                    embed_granted_trigger_bodies_in_op(child, face_id, bodies)?;
                }
                Ok(())
            }
            Operation::OptionalControlled { optional } => {
                for child in &mut optional.body {
                    embed_granted_trigger_bodies_in_op(child, face_id, bodies)?;
                }
                Ok(())
            }
            _ => Ok(()),
        }
    }
    fn embed_spell_granted_trigger_bodies(
        abilities: &mut [AbilityDefinition],
        face_id: Option<&str>,
        bodies: &BTreeMap<(Option<&str>, &str), AbilityDefinition>,
    ) -> LoweringResult<()> {
        for ability in abilities {
            if !matches!(
                ability.kind,
                AbilityKind::Spell
                    | AbilityKind::OverloadedSpell { .. }
                    | AbilityKind::CleavedSpell { .. }
                    | AbilityKind::AwakenedSpell { .. }
            ) {
                continue;
            }
            for op in &mut ability.instructions {
                embed_granted_trigger_bodies_in_op(op, face_id, bodies)?;
            }
            for mode in &mut ability.modes {
                for op in &mut mode.instructions {
                    embed_granted_trigger_bodies_in_op(op, face_id, bodies)?;
                }
            }
        }
        Ok(())
    }
    for ability in &program.abilities {
        let ab_face = ability.resolved_face_id();
        let is_spell = ability.event == "spell";
        let is_resolve = ability.event == "resolve";
        for effect in &ability.effects {
            if is_resolve {
                // The executable grant embeds a local id. Verify the full
                // semantic key and face before that provenance is stripped.
                if let Some(fragments) = effect.get("ability_fragments").and_then(Value::as_array) {
                    for fragment in fragments.iter().filter(|fragment| {
                        fragment.get("kind").and_then(Value::as_str) == Some("granted_triggered")
                    }) {
                        let value = &fragment["value"];
                        let bound = program.abilities.iter().filter(|sibling| {
                            sibling.resolved_face_id() == ab_face
                                && Some(sibling.ability_id.as_str()) == value["ability_id"].as_str()
                                && Some(sibling.key.as_str()) == value["semantic_key"].as_str()
                                && sibling.key == format!("{}:{}", record.oracle_id, sibling.ability_id)
                                && Some(sibling.event.as_str()) == value["event"].as_str()
                        }).count();
                        if bound != 1 {
                            return blocked(CardStatus::BlockedNative,
                                "spell grant lacks its unique same-face semantic source".into(), findings);
                        }
                    }
                }
                collect_spell_granted_fragment_ids(
                    &mut spell_granted_triggered_ids,
                    &mut spell_granted_activated_fragment_ids,
                    ab_face,
                    effect,
                );
            }
            collect_token_fragment_ids(
                &mut granted_token_ids,
                &mut granted_activated_token_ids,
                &mut spell_granted_activated_ids,
                ab_face,
                is_spell,
                effect,
            );
        }
        for mode in &ability.modes {
            if let Some(effects) = mode
                .get("definition")
                .and_then(|d| d.get("effects"))
                .and_then(Value::as_array)
            {
                for effect in effects {
                    collect_token_fragment_ids(
                        &mut granted_token_ids,
                        &mut granted_activated_token_ids,
                        &mut spell_granted_activated_ids,
                        ab_face,
                        is_spell,
                        effect,
                    );
                }
            }
        }
        if let Some(modes_map) = ability
            .target_schema
            .as_ref()
            .and_then(|s| s.get("modes"))
            .and_then(Value::as_object)
        {
            for mode in modes_map.values() {
                if let Some(effects) = mode.get("effects").and_then(Value::as_array) {
                    for effect in effects {
                        collect_token_fragment_ids(
                            &mut granted_token_ids,
                            &mut granted_activated_token_ids,
                            &mut spell_granted_activated_ids,
                            ab_face,
                            is_spell,
                            effect,
                        );
                    }
                }
            }
        }
    }

    for ability in &program.abilities {
        let (face_header, face_out) = match &header.secondary_face {
            Some(sec_face) => match ability.resolved_face_id() {
                Some(fid) if fid == header.primary_face_id => (&header, &mut primary_out),
                Some(fid) if fid == sec_face.face_id => (
                    secondary_header.as_ref().expect("built with secondary_face"),
                    &mut secondary_out,
                ),
                other => {
                    return blocked(
                        CardStatus::BlockedNative,
                        format!(
                            "ability {:?} on multi-face layout {:?} references unexpected face_id {:?}",
                            ability.key, record.layout, other
                        ),
                        findings,
                    );
                }
            },
            None => (&header, &mut primary_out),
        };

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
        if schema_version >= 6 && !ability_upstream
            && continuous::grants::enchanted_equipment::is_bound_child(&base_ctx, ability)
        {
            finding.status = CardStatus::Lowered;
            finding.native_kind = Some("granted_equipment_static_component".into());
            findings.push(finding);
            continue;
        }
        if schema_version >= 6
            && continuous::grants::enchanted_equipment::is_equipment_component(ability)
        {
            finding.reason = Some("equipment static component needs its exact trusted Aura grant".into());
            findings.push(finding);
            continue;
        }
        if schema_version >= 6 && !ability_upstream
            && let Some(parent) = tokens::equipment_child_parent(program, ability)
        {
            equipment_parents.insert(parent.key.as_str());
            finding.status = CardStatus::Lowered;
            finding.native_kind = Some("equipment_token_child".into());
            findings.push(finding);
            continue;
        }


        if face_header.is_spell_form
            && !ability_upstream
            && base_ctx.schema_version >= 6
            && ability.event == "activate"
            && ability.active_zone == "battlefield"
            && ability
                .provenance
                .get("granted_only")
                .and_then(Value::as_bool)
                == Some(true)
            && granted_activated_token_ids
                .contains(&(ability.resolved_face_id(), ability.ability_id.as_str()))
        {
            granted_activated_seen.insert((ability.resolved_face_id(), ability.ability_id.as_str()));
            finding.status = CardStatus::Lowered;
            finding.native_kind = Some("token_granted_activated".to_string());
            findings.push(finding);
            continue;
        }

        if face_header.is_spell_form
            && !ability_upstream
            && base_ctx.schema_version >= 6
            && ability.event == "activate"
            && ability.active_zone == "battlefield"
            && ability
                .provenance
                .get("granted_only")
                .and_then(Value::as_bool)
                == Some(true)
            && spell_granted_activated_fragment_ids
                .contains(&(ability.resolved_face_id(), ability.ability_id.as_str()))
        {
            if activations::temporary_bounce::is_granted_child(&base_ctx, ability) {
                finding.status = CardStatus::Lowered;
                finding.native_kind = Some("spell_granted_bounce_activation".into());
                findings.push(finding);
                continue;
            }
            match activations::temporary_mana::is_granted_child(&base_ctx, ability) {
                Ok(true) => {
                    finding.status = CardStatus::Lowered;
                    finding.native_kind = Some("spell_granted_land_mana".to_string());
                }
                Ok(false) => {
                    finding.status = CardStatus::BlockedNative;
                    finding.reason = Some(
                        "temporary activated grant lacks a recipient action and payment binding".to_string(),
                    );
                }
                Err(error) => {
                    finding.status = CardStatus::BlockedNative;
                    finding.reason = Some(error.message);
                }
            }
            findings.push(finding);
            continue;
        }

        if !ability_upstream && schema_version >= 6
            && let Some(parent) = tokens::roles::role_child_parent(program, ability)
        {
            role_parents.insert(parent.key.as_str());
            finding.status = CardStatus::Lowered;
            finding.native_kind = Some("role_token_modifier".into());
            findings.push(finding);
            continue;
        }
        if !ability_upstream
            && base_ctx.schema_version >= 6
            && ability.event == "cast.cost"
            && ability.handlers.len() == 1
        {
            match costs::casualty_cost_spec(&base_ctx, ability) {
                Ok(Some(spec)) => {
                    face_out.pseudo_keywords.insert("casualty".to_string());
                    face_out.casualty.push(spec);
                    finding.status = CardStatus::Lowered;
                    finding.native_kind = Some("casualty".to_string());
                    findings.push(finding);
                    continue;
                }
                Ok(None) => {}
                Err(error) => {
                    finding.status = CardStatus::BlockedNative;
                    finding.reason = Some(error.to_string());
                    findings.push(finding);
                    continue;
                }
            }
            match costs::bargain_cost_spec(&base_ctx, ability) {
                Ok(Some(spec)) => {
                    face_out.pseudo_keywords.insert("bargain".to_string());
                    face_out.bargain.push(spec);
                    finding.status = CardStatus::Lowered;
                    finding.native_kind = Some("bargain".to_string());
                    findings.push(finding);
                    continue;
                }
                Ok(None) => {}
                Err(error) => {
                    finding.status = CardStatus::BlockedNative;
                    finding.reason = Some(error.to_string());
                    findings.push(finding);
                    continue;
                }
            }
        }

        let lowered = lower_single_ability(
            &base_ctx,
            ability,
            face_header,
            &mut face_out.aura_enchant,
            &mut face_out.implicit_spell_cost,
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
                        face_out.qualified_keyword_tags.insert(tag.clone());
                    }
                    finding.qualified_keyword_tags = tags;
                }
                if !outcome.keywords.is_empty() {
                    let mut kw_labels = Vec::with_capacity(outcome.keywords.len());
                    for keyword in outcome.keywords {
                        if matches!(keyword, Keyword::Cascade | Keyword::Storm)
                            || !face_out.printed_keywords.contains(&keyword)
                        {
                            face_out.printed_keywords.push(keyword);
                        }
                        kw_labels.push(keyword.label().to_ascii_lowercase());
                    }
                    kw_labels.sort();
                    finding.keywords = kw_labels;
                }
                for tag in outcome.pseudo_keywords {
                    face_out.pseudo_keywords.insert(tag);
                }
                if let Some(ability_def) = outcome.ability {
                    finding.native_kind = Some(ability_def.kind.kind_name().to_string());
                    finding.native_ops = ability_def
                        .instructions
                        .iter()
                        .filter_map(operation_name)
                        .collect();
                    // A typed token trigger must match the independently lowered
                    // sibling, including its subscription, targets and instructions.
                    let mut owners = derivatives.iter().flat_map(|token| {
                        let id = format!("{}:granted:{}", token.id, ability.key);
                        token.abilities.iter().filter(move |a| a.id == id)
                    });
                    if let Some(embedded) = owners.next() {
                        let mut expected = ability_def.clone();
                        expected.id.clone_from(&embedded.id);
                        if owners.next().is_some() || embedded != &expected
                            || !granted_token_ids.contains(&(ability.resolved_face_id(), ability.ability_id.as_str()))
                        {
                            return blocked(
                                CardStatus::BlockedNative,
                                format!("token grant does not uniquely bind companion {}", ability.key),
                                findings,
                            );
                        }
                    }
                    let subsumed_by_token = granted_token_ids
                        .contains(&(ability.resolved_face_id(), ability.ability_id.as_str()))
                        && derivatives.iter().any(|token| {
                            token
                                .abilities
                                .iter()
                                .any(|ta| matches!(ta.kind, AbilityKind::Triggered { .. }))
                        });
                    let subsumed_by_spell_grant = face_header.is_spell_form
                        && matches!(ability_def.kind, AbilityKind::Triggered { .. })
                        && spell_granted_triggered_ids
                            .contains(&(ability.resolved_face_id(), ability.ability_id.as_str()));
                    if subsumed_by_spell_grant {
                        finding.native_kind = Some("spell_granted_triggered".to_string());
                        spell_granted_triggered_bodies.insert(
                            (ability.resolved_face_id(), ability.ability_id.as_str()),
                            ability_def,
                        );
                    } else if !subsumed_by_token {
                        face_out.abilities.push(ability_def);
                    }
                } else if !finding.keywords.is_empty() {
                    finding.native_kind = Some("printed_keywords".to_string());
                }
                for extra in outcome.extra_abilities {
                    if finding.native_kind.is_none() {
                        finding.native_kind = Some(extra.kind.kind_name().to_string());
                    }
                    for op in extra.instructions.iter().filter_map(operation_name) {
                        if !finding.native_ops.contains(&op) {
                            finding.native_ops.push(op);
                        }
                    }
                    face_out.abilities.push(extra);
                }
                if !outcome.conspire_specs.is_empty() {
                    if finding.native_kind.is_none() {
                        finding.native_kind = Some("conspire_cost".to_string());
                    }
                    face_out.conspire_specs.extend(outcome.conspire_specs);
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

    // Report program-level upstream residuals/untrusted status before ability-level
    // admission errors so uncompiled residual cards do not masquerade as catalog-trust bugs.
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

    for parent in equipment_parents {
        if !derivatives.iter().any(|token| {
            token.parent_ability == parent && token.subtypes == ["equipment"]
        }) {
            return blocked(
                CardStatus::BlockedNative,
                format!("Equipment token children lack a validated derivative for {parent}"),
                findings,
            );
        }
    }
    for &(face_id, ability_id) in &spell_granted_activated_ids {
        if !granted_activated_seen.contains(&(face_id, ability_id)) {
            return blocked(
                CardStatus::BlockedNative,
                format!(
                    "spell create_token references missing or unadmitted granted_activated child {ability_id:?}"
                ),
                findings,
            );
        }
    }
    for parent in role_parents {
        if !derivatives.iter().any(|token| {
            token.parent_ability == parent && token.subtypes == ["aura", "role"]
        }) {
            return blocked(
                CardStatus::BlockedNative,
                format!("Role modifier has no attached token derivative for {parent}"),
                findings,
            );
        }
    }
    if !spell_granted_activated_ids.is_empty()
        && !derivatives.iter().any(|token| {
            token
                .abilities
                .iter()
                .any(|ta| matches!(ta.kind, AbilityKind::Activated { .. }))
        })
    {
        return blocked(
            CardStatus::BlockedNative,
            "spell create_token granted_activated child did not lower onto any token derivative"
                .to_string(),
            findings,
        );
    }

    if header.is_spell_form {
        if let Err(error) = embed_spell_granted_trigger_bodies(
            &mut primary_out.abilities,
            Some(header.primary_face_id.as_str()),
            &spell_granted_triggered_bodies,
        ) {
            return blocked(CardStatus::BlockedNative, error.message, findings);
        }
    }
    if let (Some(sec_face), Some(sec_header)) =
        (header.secondary_face.as_ref(), secondary_header.as_ref())
    {
        if sec_header.is_spell_form {
            if let Err(error) = embed_spell_granted_trigger_bodies(
                &mut secondary_out.abilities,
                Some(sec_face.face_id.as_str()),
                &spell_granted_triggered_bodies,
            ) {
                return blocked(CardStatus::BlockedNative, error.message, findings);
            }
        }
    }

    let card = match finalize_card_definition_with_secondary(
        record,
        program,
        &header,
        schema_version,
        primary_out,
        secondary_out,
        &derivatives,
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
    "prepare",
];

#[derive(Default)]
struct LoweredFaceOutputs {
    abilities: Vec<AbilityDefinition>,
    printed_keywords: Vec<Keyword>,
    pseudo_keywords: BTreeSet<String>,
    qualified_keyword_tags: BTreeSet<String>,
    aura_enchant: Option<AuraEnchant>,
    implicit_spell_cost: Option<CostSpec>,
    bargain: Vec<BargainCostSpec>,
    casualty: Vec<CasualtyCostSpec>,
    conspire_specs: Vec<ConspireCostSpec>,
}

fn attach_bargain_costs(
    abilities: &mut [AbilityDefinition],
    bargain: Vec<BargainCostSpec>,
    face_label: &str,
) -> LoweringResult<()> {
    if bargain.is_empty() {
        return Ok(());
    }
    if bargain.len() > 1 {
        return Err(LoweringError::native(format!(
            "{face_label}Multiple Bargain costs on one face are not supported"
        )));
    }
    let Some(spell) = abilities
        .iter_mut()
        .find(|a| matches!(a.kind, AbilityKind::Spell))
    else {
        return Err(LoweringError::native(format!(
            "{face_label}Bargain cost requires an owning Spell ability"
        )));
    };
    let cost = spell.costs.get_or_insert_with(CostSpec::default);
    if cost.bargain.is_some() {
        return Err(LoweringError::native(format!(
            "{face_label}Duplicate Bargain cost on owning Spell ability"
        )));
    }
    let spec = bargain.into_iter().next().expect("bargain len checked == 1");
    spec.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    cost.bargain = Some(spec);
    cost.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(())
}

fn attach_casualty_costs(
    abilities: &mut [AbilityDefinition],
    casualty: Vec<CasualtyCostSpec>,
    face_label: &str,
) -> LoweringResult<()> {
    if casualty.is_empty() {
        return Ok(());
    }
    let Some(spell) = abilities
        .iter_mut()
        .find(|a| matches!(a.kind, AbilityKind::Spell))
    else {
        return Err(LoweringError::native(format!(
            "{face_label}Casualty cost requires an owning Spell ability"
        )));
    };
    let mut seen = BTreeSet::new();
    let cost = spell.costs.get_or_insert_with(CostSpec::default);
    for existing in &cost.casualty {
        seen.insert(existing.instance_id.clone());
    }
    for spec in casualty {
        if !seen.insert(spec.instance_id.clone()) {
            return Err(LoweringError::native(format!(
                "{face_label}Duplicate Casualty instance_id: {}",
                spec.instance_id
            )));
        }
        cost.casualty.push(spec);
    }
    cost.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(())
}

struct ParsedHeader {
    primary_face_id: String,
    layout: CardLayout,
    secondary_face: Option<CardFaceDefinition>,
    secondary_complex_symbols: Vec<String>,
    secondary_variable_stats: Option<transform_layouts::ParsedFaceHeader>,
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

fn secondary_header_view(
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

fn validate_header(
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

struct AbilityOutcome {
    face_id: Option<String>,
    ability: Option<AbilityDefinition>,
    extra_abilities: Vec<AbilityDefinition>,
    keywords: Vec<Keyword>,
    pseudo_keywords: Vec<String>,
    qualified_tags: Vec<String>,
    conspire_specs: Vec<ConspireCostSpec>,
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
            extra_abilities: vec![],
            keywords: vec![],
            pseudo_keywords,
            qualified_tags: vec![],
            conspire_specs: vec![],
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
            extra_abilities: vec![],
            keywords,
            pseudo_keywords,
            qualified_tags: vec![],
            conspire_specs: vec![],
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
            extra_abilities: vec![],
            keywords: vec![],
            pseudo_keywords,
            qualified_tags: vec![],
            conspire_specs: vec![],
        }
    }
}

/// Public library actions are observed once per committed action. A paired
/// trigger subscribes to either action without exposing the private partition.
pub(crate) fn lower_library_action_trigger(schema: u16, ability: &AbilityIR) -> LoweringResult<AbilityKind> {
    use _np_rules_native::game::artifacts::trigger::PlayerRelation;
    use _np_rules_native::game::events::{Cardinality, LibraryTiming, SourceRoster, Subscription, Timing, UsageLimit};
    use serde_json::json;

    let unsupported = || LoweringError::native("unsupported library action trigger envelope");
    if let Some((timing, _)) = explore_result_trigger(ability) {
        if schema != 6 || ability.active_zone != "battlefield" || ability.target_schema.is_some()
            || ability.cost_schema.is_some() || ability.destination.is_some()
            || ability.trigger_limit.is_some() || ability.requires_arbiter || ability.trust_level != "trusted"
            || !ability.modes.is_empty() || !ability.handlers.is_empty()
            || !ability.has_coverage("current_ability_fragment_required")
        {
            return Err(unsupported());
        }
        return Ok(AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Library { action: timing, player: PlayerRelation::Controller },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        });
    }
    let graveyard = ability.active_zone == "graveyard";
    let first_surveil = ability.event == "player.surveilled"
        && ability.has_capability("trigger.surveil.first_each_turn_drain_opponents");
    let connive = ability.event == "permanent.connives" && ability.has_capability("hand.connive.fixed_count")
        && (ability.has_capability("trigger.event.controlled_creature_connive_optional_token")
            || ability.has_capability("trigger.connive.controlled_creature_counters_each_villain")
            || ability.has_capability("trigger.connive.plan_counter_and_sixth_sacrifice_exile_four_free_cast"));
    if schema < 6
        || (!graveyard && ability.active_zone != "battlefield")
        || ability.destination.is_some()
        || ability.effects.is_empty()
        || !ability.handlers.is_empty()
        || !ability.modes.is_empty()
        || ability.cost_schema.is_some()
        || (!graveyard && !ability.has_coverage("current_ability_fragment_required"))
        || (!first_surveil && !connive && !ability.has_coverage("trigger-event-normalized-public-action"))
        || ability.has_coverage("one_or_more_event_batch")
        || ability.has_coverage("intervening_condition")
        || ability.has_coverage("fixed_public_state_intervening_condition")
    {
        return Err(unsupported());
    }
    let controller = json!({"field":"player", "op":"eq", "value":"$source.controller"});
    let condition = ability.event_condition.as_ref().ok_or_else(unsupported)?;
    if graveyard {
        if ability.event != "player.surveilled"
            || condition != &json!({"field":"player","op":"eq","value":"$source.owner"})
            || ability.trigger_limit.is_some() || ability.target_schema.is_some()
            || ability.has_coverage("fixed_multi_event_subscription")
            || ability.has_capability("trigger.subscription.fixed_multi_event")
            || !["trigger.event.normalized_public_action", "trigger.effect.fixed_event",
                "trigger.placement.apnap"].iter().all(|cap| ability.has_capability(cap))
        {
            return Err(unsupported());
        }
        return Ok(AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Graveyard,
                timing: Timing::Library {
                    action: LibraryTiming::SurveilPlayer,
                    player: PlayerRelation::Controller,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        });
    }
    let limit = match ability.trigger_limit.as_ref() {
        None => None,
        Some(value) if ability.event == "player.scried"
            && value == &json!({"kind":"once_per_turn","schema_version":1})
            && ability.has_capability("trigger.usage.once_per_turn")
            && condition == &controller => Some(UsageLimit::OncePerTurnLiveIncarnation),
        _ => return Err(unsupported()),
    };
    let multi = ability.has_coverage("fixed_multi_event_subscription")
        || ability.has_capability("trigger.subscription.fixed_multi_event");
    let mut player = PlayerRelation::Controller;
    let action = match (ability.event.as_str(), multi) {
        ("creature.explores", false)
            if condition == &json!({"field":"controller","op":"eq","value":"$source.controller"})
                && ["trigger.event.creature_explores", "trigger.event.normalized_public_action",
                    "trigger.placement.apnap"].iter().all(|cap| ability.has_capability(cap))
                && (ability.has_capability("trigger.effect.fixed_event")
                    || ability.has_capability("counter.producer.fixed_event_trigger")) =>
            LibraryTiming::ExploringCreatureController,
        ("player.scried", false) if condition == &controller => LibraryTiming::ScryPlayer,
        ("player.surveilled", false) if condition == &controller => LibraryTiming::SurveilPlayer,
        ("player.surveilled", false) if first_surveil && ability.target_schema.is_none()
            && ability.has_capability("trigger.event.normalized_public_action")
            && ability.has_capability("trigger.placement.apnap")
            && condition == &json!({"all":[controller,{"field":"first_this_turn","op":"truthy","value":true}]}) =>
            LibraryTiming::FirstSurveilPlayer,
        ("permanent.connives", false) if connive && ability.target_schema.is_none()
            && ability.has_capability("trigger.effect.fixed_event")
            && ability.has_capability("trigger.placement.apnap")
            && condition == &json!({"all":[
                {"field":"controller","op":"eq","value":"$source.controller"},
                {"field":"conniver_is_creature","op":"eq","value":true}
            ]}) => LibraryTiming::ConnivingCreatureController,
        ("library.searched", false)
            if condition == &json!({"field":"player","op":"ne","value":"$source.controller"})
                && ["trigger.event.opponent_own_library_search",
                    "trigger.event.normalized_public_action", "trigger.placement.apnap"]
                    .iter().all(|cap| ability.has_capability(cap)) =>
        {
            player = PlayerRelation::Opponent;
            LibraryTiming::OwnLibrarySearcher
        }
        ("player.scried", true) if condition == &json!({"event_subscriptions":[
            {"event":"player.scried","condition":controller},
            {"event":"player.surveilled","condition":controller}
        ]}) => LibraryTiming::ScryOrSurveilPlayer,
        _ => return Err(unsupported()),
    };
    Ok(AbilityKind::Triggered {
        event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Library { action, player },
            cardinality: Cardinality::EachMember,
            limit,
            intervening: None,
        }),
    })
}

pub(crate) fn explore_result_trigger(ability: &AbilityIR) -> Option<(
    _np_rules_native::game::events::LibraryTiming,
    _np_rules_native::game::artifacts::Operation,
)> {
    use _np_rules_native::game::artifacts::{CounterKind, HandSelection, Operation};
    use _np_rules_native::game::events::LibraryTiming;
    use serde_json::json;
    if ability.event != "creature.explores"
        || !["trigger.event.creature_explores", "trigger.placement.apnap"]
            .iter().all(|cap| ability.has_capability(cap))
    {
        return None;
    }
    let condition = ability.event_condition.as_ref()?;
    let controller = json!({"field":"controller","op":"eq","value":"$source.controller"});
    let land = json!({"all":[controller.clone(),{"field":"result","op":"eq","value":"land_revealed"}]});
    let nonland = json!({"all":[controller,{"any":[
        {"field":"result","op":"eq","value":"nonland_graveyard_choice"},
        {"field":"result","op":"eq","value":"nonland_top_choice"},
    ]}]});
    if condition == &land
        && ability.has_capability("trigger.creature_explores_land.optional_hand_land_tapped")
        && ability.effects == [json!({"op":"p2_b2_09_nicanzil_explore_land_put_tapped","p2_b2_09_version":1})]
    {
        Some((LibraryTiming::ExploringCreatureControllerLand,
            Operation::SelectFromHand { instruction: HandSelection::PutLandTapped }))
    } else if condition == &nonland
        && ability.has_capability("trigger.creature_explores_nonland.self_plus_counter")
        && ability.has_capability("counter.producer.fixed_effect")
        && ability.effects == [json!({"op":"p2_b2_09_nicanzil_explore_nonland_counter",
            "p2_b2_09_version":1,"counter":"+1/+1","amount":1})]
    {
        Some((LibraryTiming::ExploringCreatureControllerNonland,
            Operation::AddSourceCounters { kind: CounterKind::PlusOnePlusOne, count: 1 }))
    } else {
        None
    }
}

pub(crate) fn is_opponent_top_reveal(ability: &AbilityIR) -> bool {
    use serde_json::json;
    ability.event == "spell.cast" && ability.active_zone == "battlefield"
        && ability.trust_level == "trusted" && !ability.requires_arbiter
        && ability.target_schema.is_none() && ability.cost_schema.is_none()
        && ability.trigger_limit.is_none() && ability.modes.is_empty() && ability.handlers.is_empty()
        && ability.has_coverage("current_ability_fragment_required")
        && ["effect.choice.optional_fixed", "library.select.battlefield_controller", "library.select.fixed_controller",
            "trigger.effect.fixed_event", "trigger.event.normalized_spell_cast", "trigger.placement.apnap"]
            .iter().all(|cap| ability.has_capability(cap))
        && ability.event_condition.as_ref() == Some(&json!({
            "field":"controller","op":"ne","value":"$source.controller"
        }))
        && ability.effects == [json!({"op":"reveal_controller_library_top_for_placement","schema_version":1,
            "player":"$controller","required_type":"creature","entry_optional":false,"fallback":"optional_bottom"})]
}

pub(crate) fn current_opponent_own_library_search(ctx: &LoweringContext<'_>) -> bool {
    use _np_rules_native::game::artifacts::trigger::PlayerRelation;
    use _np_rules_native::game::events::{LibraryTiming, SourceRoster, Subscription, Timing};

    ctx.current_ability.is_some_and(|ability| ability.event == "library.searched"
        && ability.active_zone == "battlefield"
        && ability.target_schema.is_none()
        && matches!(lower_library_action_trigger(ctx.schema_version, ability),
            Ok(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Library { action: LibraryTiming::OwnLibrarySearcher,
                    player: PlayerRelation::Opponent },
                ..
            }) })))
}

/// Translate the sealed v1 upkeep envelopes at the compiler boundary.
/// The runtime sees ordinary step subscriptions and typed instructions.
fn lower_fixed_upkeep(
    ctx: &LoweringContext<'_>, ability: &AbilityIR, derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<AbilityDefinition> {
    use _np_rules_native::game::artifacts::{
        instruction_path::EffectCondition, LibraryInstruction,
        ApnapAction, ApnapSelection, ApnapZone,
        quantity::{AmountExpr, PublicCondition},
        recipient::{CompanionGain, LifeBatch, RecipientRef}, trigger::PlayerRelation,
        ObjectPredicate,
    };
    use _np_rules_native::game::events::{Cardinality, InterveningCondition, SourceRoster, StepPlayer, Subscription, Timing};
    use _np_rules_native::game::scheduler::Step;
    use _np_rules_native::game::state::Zone;
    let invalid = || LoweringError::native("unsupported fixed upkeep contract");
    let [effect] = ability.effects.as_slice() else { return Err(invalid()) };
    let [capability] = ability.capability_dependencies.as_slice() else { return Err(invalid()) };
    if ctx.schema_version < 6 || ability.event != "upkeep_start" || ability.active_zone != "battlefield"
        || !ability.has_coverage("upkeep-trigger") || !ability.has_coverage("current_ability_fragment_required")
        || !ability.has_coverage("triggered_ability") || !ability.handlers.is_empty() || !ability.modes.is_empty()
        || ability.destination.is_some() || ability.event_condition.is_some() || ability.trigger_limit.is_some()
        || ability.target_schema.is_some() || ability.cost_schema.is_some()
    {
        return Err(invalid());
    }
    let exact = |opcode: &str| effect == &serde_json::json!({
        "op":opcode, "version":1, "player":"$controller"
    });
    let mut player = PlayerRelation::Controller;
    let mut intervening = None;
    let operation = match capability.as_str() {
        "trigger.upkeep.if_lost_life_last_turn_soldier_token"
            if exact("first_response_upkeep_life_lost_token")
                && ability.has_coverage("intervening-if") && ability.has_coverage("life-loss-last-turn") =>
        {
            player = PlayerRelation::Any;
            intervening = Some(InterveningCondition::Public {
                condition: PublicCondition::ControllerLostLifePreviousTurn,
            });
            let token = tokens::lower_upkeep_soldier(&ctx.for_instruction(0), derivatives)?;
            Operation::CreateToken {
                token, count: 1, recipient: None, tapped: false, attacking: false, cleanup: None,
            }
        }
        "trigger.upkeep.lose_life_unless_opponent_ten_or_less"
            if exact("vampire_lacerator_upkeep_life_loss") && ability.has_coverage("resolution-time-check") =>
        {
            Operation::Conditional {
                condition: EffectCondition::PublicCondition(PublicCondition::OpponentLifeAtMost { maximum: 10 }),
                then_body: vec![],
                else_body: vec![Operation::LifeBatch { batch: LifeBatch {
                    amount: AmountExpr::Fixed(1), losers: RecipientRef::Controller, gain: CompanionGain::None,
                }}],
            }
        }
        "trigger.upkeep_look_top_may_put_land_onto_battlefield"
            if exact("into_the_wilds_upkeep_top_land") && ability.has_coverage("private-hidden-info")
                && ability.has_coverage("not-a-land-play") =>
        {
            Operation::Library { instruction: LibraryInstruction::Selection {
                selection: _np_rules_native::game::artifacts::LibrarySelection::TopLand,
            } }
        }
        "trigger.upkeep.each_player_discards_shared_type_life_loss"
            if exact("creeping_dread_upkeep_discard_match_life_loss")
                && ability.has_coverage("simultaneous-choice") && ability.has_coverage("shared-card-type") =>
        {
            Operation::ChooseCardsApnap { selection: ApnapSelection {
                players: RecipientRef::AllPlayers,
                zone: ApnapZone::Hand,
                predicate: ObjectPredicate { zones: vec![Zone::Hand], ..Default::default() },
                count: 1, count_expr: None, alternative_discard: None, minimum: None, hidden: true,
                action: ApnapAction::DiscardCompareTypes { loss: 3 },
            }}
        }
        _ => return Err(invalid()),
    };
    let subscription = Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Step {
            step: Step::Upkeep, player: StepPlayer::Controller(player), only_first_postcombat_main: false,
        },
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening,
    };
    subscription.validate().map_err(|_| invalid())?;
    operation.validate().map_err(|_| invalid())?;
    Ok(make_ability(ability.key.clone(), AbilityKind::Triggered {
        event: TriggerEvent::Subscription(subscription),
    }, vec![], vec![operation], None, vec![], None))
}

fn lower_mana_conversion(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    use _np_rules_native::game::artifacts::ManaColor;
    let [handler] = ability.handlers.as_slice() else { return Ok(None); };
    let Some((word, color)) = (match handler.get("mode").and_then(Value::as_str) {
        Some("controller_replaces_loss_with_colorless") => Some(("colorless", ManaColor::Colorless)),
        Some("controller_replaces_loss_with_red") => Some(("red", ManaColor::Red)),
        _ => None,
    }) else { return Ok(None); };
    let invalid = || LoweringError::native("mana loss conversion differs from its printed static ability");
    let text = cast_permissions::verified_front_text(ctx, ability, "Mana loss conversion")?;
    let (start, end, line) = cast_permissions::source_span(ability).ok_or_else(invalid)?;
    let printed = format!("If you would lose unspent mana, that mana becomes {word} instead.");
    if ctx.schema_version != 6 || ability.event != "mana.step.retention"
        || ability.active_zone != "battlefield" || ability.trust_level != "trusted"
        || ability.requires_arbiter || !ability.effects.is_empty() || !ability.modes.is_empty()
        || ability.cost_schema.is_some() || ability.target_schema.is_some() || ability.trigger_limit.is_some()
        || ability.event_condition.is_some() || ability.destination.is_some()
        || !ability.has_coverage("current_ability_fragment_required")
        || !ability.has_coverage("runtime_static_handler")
        || ability.capability_dependencies != ["mana.pool.static_color_retention"]
        || handler != &serde_json::json!({
            "event":"mana.step.retention","handler_id":"rule.mana.step-color-retention.v1",
            "schema_version":1,"mode":format!("controller_replaces_loss_with_{word}"),
        })
        || cast_permissions::char_slice(text, start, end) != Some(printed.as_str())
    {
        return Err(invalid());
    }
    cast_permissions::verify_front_source_line(ctx, ability, line, &printed, "Mana loss conversion")?;
    Ok(Some(AbilityKind::ConvertControllerManaLoss { color }))
}

fn lower_mana_step_retention(schema: u16, ability: &AbilityIR) -> LoweringResult<AbilityKind> {
    use _np_rules_native::game::artifacts::ManaColor;
    use serde_json::json;

    let unsupported = || LoweringError::native("unsupported mana step retention descriptor");
    if schema < 6
        || ability.event != "mana.step.retention"
        || ability.active_zone != "battlefield"
        || !ability.has_coverage("current_ability_fragment_required")
        || !ability.has_coverage("runtime_static_handler")
        || ability.destination.is_some()
        || !ability.effects.is_empty()
        || !ability.modes.is_empty()
        || ability.cost_schema.is_some()
        || ability.target_schema.is_some()
        || ability.trigger_limit.is_some()
        || ability.event_condition.is_some()
    {
        return Err(unsupported());
    }
    let [handler] = ability.handlers.as_slice() else {
        return Err(unsupported());
    };
    if handler == &json!({
        "event":"mana.step.retention","handler_id":"rule.mana.step-color-retention.v1",
        "schema_version":1,"mode":"all_players_keep_mana"
    }) {
        return Ok(AbilityKind::RetainAllPlayersMana);
    }
    for (symbol, color) in [("R", ManaColor::Red), ("G", ManaColor::Green)] {
        if handler == &json!({
            "event":"mana.step.retention","handler_id":"rule.mana.step-color-retention.v1",
            "schema_version":1,"color":symbol
        }) && (color == ManaColor::Red || ability.has_capability("mana.pool.static_color_retention")) {
            return Ok(AbilityKind::RetainControllerMana { color });
        }
    }
    Err(unsupported())
}

/// The modifier and the assignment rule have different consumers. Preserve
/// both definitions and require the same scope on each side of the pair.
fn lower_toughness_pair(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<(AbilityKind, AbilityKind)>> {
    use _np_rules_native::game::artifacts::ToughnessAssignmentScope;
    let [primary, assignment] = ability.handlers.as_slice() else { return Ok(None) };
    if assignment["handler_id"] != "ability.static.toughness-assignment.v1" {
        return Ok(None);
    }
    let invalid = || LoweringError::native("unsupported paired toughness assignment");
    if ctx.schema_version < 6 || ability.event != "characteristics.evaluate"
        || !ability.modes.is_empty()
        || !ability.has_coverage("fixed_static_declaration_grant")
        || !ability.has_coverage("runtime_static_handler")
    {
        return Err(invalid());
    }
    let lower = |handler: &Value| {
        let mut component = ability.clone();
        component.handlers = vec![handler.clone()];
        continuous::lower_continuous(&ctx.for_ability(&component)?, &component)?
            .ok_or_else(invalid)
    };
    let secondary = lower(assignment)?;
    let AbilityKind::ToughnessAssignment { rule } = &secondary else { return Err(invalid()) };
    let mut predicate = _np_rules_native::game::artifacts::ObjectPredicate {
        zones: vec![_np_rules_native::game::state::Zone::Battlefield],
        types_all: vec![_np_rules_native::game::artifacts::CardType::Creature],
        ..Default::default()
    };
    match (primary["handler_id"].as_str(), rule.scope) {
        (Some(continuous::HANDLER_ATTACHED), ToughnessAssignmentScope::Attached)
            if primary["modifier"]["power"] == 0 && primary["modifier"]["toughness"] == 2
                && primary["modifier"]["add_ability_fragments"] == serde_json::json!([])
                && primary["modifier"]["add_abilities"] == serde_json::json!([]) => {}
        (Some(continuous::HANDLER_FIXED_QUERY_ABILITY_GRANT), ToughnessAssignmentScope::Controller)
            if ability.has_capability("combat.attack.defender_permission")
                && primary["condition"]["target_controller"] == "source_controller"
                && primary["condition"]["exclude_source"] == false
                && primary["condition"]["predicate"] == assignment["fragment"]["value"]["predicate"]
                && primary["modifier"] == serde_json::json!({
                    "add_abilities":[], "add_ability_fragments":[
                        {"kind":"defender_attack_permission","value":{"schema_version":1}}
                    ]
                }) => {
                    predicate.keywords_all = vec![_np_rules_native::game::artifacts::Keyword::Defender];
                }
        _ => return Err(invalid()),
    }
    if rule.predicate != predicate || rule.during_controller_turn || rule.toughness_greater_than_power {
        return Err(invalid());
    }
    Ok(Some((lower(primary)?, secondary)))
}

fn lower_single_ability<'a>(
    base_ctx: &LoweringContext<'a>,
    ability: &'a AbilityIR,
    header: &ParsedHeader,
    aura_enchant: &mut Option<AuraEnchant>,
    implicit_spell_cost: &mut Option<CostSpec>,
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<AbilityOutcome> {
    let mut outcome = lower_single_ability_body(
        base_ctx, ability, header, aura_enchant, implicit_spell_cost, derivatives,
    )?;
    let ctx = base_ctx.for_ability(ability)?;
    let guarded_kind = (outcome.extra_abilities.is_empty() && outcome.keywords.is_empty())
        .then_some(outcome.ability.as_ref())
        .flatten()
        .map(|ability| &ability.kind);
    if max_speed::verify_child_scope(&ctx, ability, guarded_kind)? {
        outcome.pseudo_keywords.push("max speed".into());
    }
    Ok(outcome)
}

fn lower_single_ability_body<'a>(
    base_ctx: &LoweringContext<'a>,
    ability: &'a AbilityIR,
    header: &ParsedHeader,
    aura_enchant: &mut Option<AuraEnchant>,
    implicit_spell_cost: &mut Option<CostSpec>,
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<AbilityOutcome> {
    let structural_catalog = is_structural_activated_ability_catalog_program(ability);
    if ability.requires_arbiter || (ability.trust_level != "trusted" && !structural_catalog) {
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

    if let Some(pair) = awaken::verify(&ctx, ability)? && pair.paid {
        if !header.is_spell_form {
            return Err(LoweringError::native("Awaken requires an instant or sorcery"));
        }
        let mut unpriced = None;
        let ordinary = lower_single_ability_body(
            base_ctx, pair.normal, header, aura_enchant, &mut unpriced, derivatives,
        )?;
        if unpriced.is_some() || !ordinary.extra_abilities.is_empty() {
            return Err(LoweringError::native("Awaken ordinary body has independent cost or companion authority"));
        }
        let normal = ordinary.ability.ok_or_else(|| LoweringError::native("Awaken lost the ordinary spell"))?;
        let paid = _np_rules_native::game::artifacts::awaken::paid_program(
            &normal, ability.key.clone(), pair.mana, pair.count,
        ).map_err(|error| LoweringError::native(error.detail))?;
        let mut outcome = AbilityOutcome::executable(face_id, paid, vec![]);
        if let Some(body) = outcome.ability.as_ref() {
            record_ability_closure_tags(body, &mut outcome.keywords, &mut outcome.qualified_tags);
        }
        return Ok(outcome);
    }

    if ctx.record.layout == "case" && cases::has_native_role(ability) {
        let definition = cases::lower(&ctx, ability)?;
        return Ok(AbilityOutcome::executable(face_id, definition, vec![]));
    }

    if matches!(ability.event.as_str(), miracle::REVEAL | miracle::CAST) {
        let price = miracle::validate_pair(&ctx, ability)?;
        let miracle::MiraclePrice::Intrinsic { mana, x_units } = price else {
            return Err(LoweringError::native("Granted Miracle requires an active in-hand price grant"));
        };
        if header.is_land || header.layout != CardLayout::Single {
            return Err(LoweringError::native("Intrinsic Miracle requires a supported single-face spell"));
        }
        if ability.event == miracle::REVEAL {
            return Ok(AbilityOutcome::keyword_only(face_id, vec![], vec![]));
        }
        return Ok(AbilityOutcome::static_ability_with_pseudo(
            face_id, ability.key.clone(),
            AbilityKind::CastPermission {
                permission: CastPermission::Miracle { mana, x_units },
            },
            vec!["miracle".into()],
        ));
    }

    if cast_permissions::cipher::is_grant(ability) {
        cast_permissions::cipher::validate_grant(&ctx, ability)?;
        if header.layout != CardLayout::Single || !header.is_spell_form {
            return Err(LoweringError::native("Cipher grant requires a single instant or sorcery face"));
        }
        let mut outcome = AbilityOutcome::executable(
            face_id, make_ability(ability.key.clone(),
                AbilityKind::Triggered { event: TriggerEvent::EncodedCombatDamage },
                vec![], vec![Operation::CastEncodedCopy], None, vec![], None), vec![],
        );
        outcome.pseudo_keywords.push("cipher".into());
        return Ok(outcome);
    }

    if max_speed::is_scope(ability) {
        return Ok(AbilityOutcome::static_ability(
            face_id, ability.key.clone(), max_speed::lower_scope(&ctx, ability)?,
        ));
    }

    if let Some(definition) = triggers::graveyard_aura::lower(&ctx, ability)? {
        return Ok(AbilityOutcome::executable(face_id, definition, vec![]));
    }
    if let Some(definition) = triggers::conditional_combat_growth::lower(&ctx, ability)? {
        return Ok(AbilityOutcome::executable(face_id, definition, vec![]));
    }
    if ability.event == "upkeep_start" {
        let definition = lower_fixed_upkeep(&ctx, ability, derivatives)?;
        return Ok(AbilityOutcome::executable(face_id, definition, vec![]));
    }

    if v6 && ability.event == "permanent.enter.self"
        && ability.has_capability("keyword.squad.fixed_mana_and_discard")
    {
        use _np_rules_native::game::artifacts::cost::{CostSlotId, PaidEntryCopyCostSpec, PaidEntryCopyKeyword, RepeatableAddon};
        use _np_rules_native::game::artifacts::instruction::CopySpecOrigin;
        use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
        use _np_rules_native::game::events::{Cardinality, SourceRoster, Subscription, Timing};
        // The legacy opcode is a closed versioned wire descriptor. Neither
        // identity nor display text is consulted to infer a price.
        if header.is_land || header.is_spell_form || implicit_spell_cost.is_some()
            || ability.active_zone != "battlefield" || !ability.has_coverage("current_ability_fragment_required")
            || !ability.has_capability("casting.additional.paid_entry_copy")
            || !ability.has_capability("choice.affected_player.fixed_discard")
            || !ability.has_capability("token.creation.fixed_copy")
            || ability.key.is_empty() || !ability.handlers.is_empty() || !ability.modes.is_empty()
            || ability.target_schema.is_some() || ability.cost_schema.is_some()
            || ability.trigger_limit.is_some() || ability.destination.is_some()
            || ability.event_condition != Some(serde_json::json!({"field":"paid_entry_copy_count","op":"gte","value":1}))
            || ability.effects.as_slice() != [serde_json::json!({"op":"p2_b2_35_thrill_kill_squad_etb","p2_b2_35_version":1})]
        {
            return Err(LoweringError::native("squad with discard requires its exact entry and price contract"));
        }
        let slot = CostSlotId(0);
        let price = CostSpec {
            addons: vec![RepeatableAddon { slot, mana: _np_rules_native::game::artifacts::ManaCost {
                generic:1, colored:[0;6],
            }}],
            paid_entry_copy: Some(PaidEntryCopyCostSpec {
                instance_id: ability.key.clone(), keyword:PaidEntryCopyKeyword::SquadWithDiscard, slot,
            }),
            ..Default::default()
        };
        price.validate().map_err(|error| LoweringError::native(error.to_string()))?;
        let subscription = Subscription {
            source:SourceRoster::Battlefield, cardinality:Cardinality::EachMember, limit:None, intervening:None,
            timing:Timing::PaidEntryCopyEntry { instance_id:ability.key.clone() },
        };
        subscription.validate().map_err(|error| LoweringError::native(error.to_string()))?;
        let operation = Operation::CreateTokenCopy {
            target:0, amount:AmountExpr::Captured(BoundAmountRef::PaidEntryCopyCount),
            recipient:None, tapped:false, attacking:false, cleanup:None, origin:CopySpecOrigin::Source,
            copy_exception:None, temporary_keywords:vec![], keyword_duration:None,
        };
        operation.validate().map_err(|error| LoweringError::native(error.to_string()))?;
        *implicit_spell_cost = Some(price);
        return Ok(AbilityOutcome::executable(face_id, make_ability(
            ability.key.clone(), AbilityKind::Triggered {
                event:_np_rules_native::game::artifacts::TriggerEvent::Subscription(subscription),
            }, vec![], vec![operation], None, vec![], None,
        ), vec!["squad".into()]));
    }

    if ability.template_id() == Some("attached-static-untap-restraint-v1")
        && ability.handlers.last().is_some_and(|h| h["fragment"]["value"]["mode"] == "all_untaps")
    {
        let (primary, rule) = continuous::lower_absolute_attached_restraint(&ctx, ability)?;
        let Some(primary) = primary else {
            return Ok(AbilityOutcome::static_ability(face_id, ability.key.clone(), rule));
        };
        let mut outcome = AbilityOutcome::static_ability(face_id, ability.key.clone(), primary);
        outcome.extra_abilities.push(make_ability(
            format!("{}:attached-untap-restraint", ability.key),
            rule, vec![], vec![], None, vec![], None,
        ));
        return Ok(outcome);
    }

    if ability.event == "activation.permission"
        && let Some(kind) = activations::lower_boast_permission(&ctx, ability)?
    {
        return Ok(AbilityOutcome::static_ability(face_id, ability.key.clone(), kind));
    }
    if v6 && ability.event == "activation.permission"
        && ability.handlers.iter().any(|h| h.get("player_restriction").is_some())
        && activations::parse_activation_permission_rule(&ctx, ability)?
            .is_some_and(|spec| spec.bans_opponent_permanent_activations())
    {
        if !ability.effects.is_empty() || !ability.modes.is_empty() || ability.destination.is_some()
            || ability.target_schema.is_some() || ability.cost_schema.is_some()
            || ability.trigger_limit.is_some() || ability.event_condition.is_some()
        {
            return Err(LoweringError::native("unsupported activation restriction operand"));
        }
        return Ok(AbilityOutcome::static_ability(
            face_id, ability.key.clone(), AbilityKind::ProhibitOpponentActivationsDuringControllerTurn,
        ));
    }

    // V6 intrinsic entry counters (planeswalker loyalty, battle defense, saga lore).
    if v6 && ability.event == "intrinsic_entry" {
        if let Some(kind) = entry::lower_intrinsic_entry(&ctx, ability)? {
            if !ability.effects.is_empty() || ability.target_schema.is_some() {
                return Err(LoweringError::native(
                    "intrinsic entry counter cannot erase effects or targets",
                ));
            }
            return Ok(AbilityOutcome::static_ability(
                face_id,
                ability.key.clone(),
                kind,
            ));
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
        return Ok(AbilityOutcome::static_ability(
            face_id,
            ability.key.clone(),
            kind,
        ));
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
            if let Some((kind, ops)) =
                layouts_extra::lower_class_level_activation(&ctx, ability)?
            {
                return Ok(AbilityOutcome::executable(
                    face_id,
                    make_ability(
                        ability.key.clone(),
                        kind,
                        vec![],
                        ops,
                        None,
                        vec![],
                        None,
                    ),
                    vec![],
                ));
            }
            if ctx.record.layout == "split" && layouts_extra::is_room_shared_type_marker(ability) {
                layouts_extra::validate_room_shared_type_marker(&ctx, ability)?;
                return Ok(AbilityOutcome::keyword_only(face_id, vec![], vec![]));
            }
            if let Some((kind, pseudo_keywords)) =
                layouts_extra::lower_extra_layout_ability(&ctx, ability)?
            {
                return Ok(AbilityOutcome::static_ability_with_pseudo(
                    face_id,
                    ability.key.clone(),
                    kind,
                    pseudo_keywords,
                ));
            }
        }
        if ability.event == "cast.payment.grant" {
            let kind = cast_permissions::lower_static_cast_payment(&ctx, ability)?;
            return Ok(AbilityOutcome::static_ability_with_pseudo(
                face_id, ability.key.clone(), kind, vec![],
            ));
        }
        if let Some(kind) = cast_permissions::lower_cast_permission(&ctx, ability)? {
            let printed = match &kind {
                AbilityKind::CastPermission { permission } => {
                    if matches!(permission, CastPermission::Buyback { .. })
                        && (!v6 || header.is_land || permission.buyback_live_price().is_none()
                            || (!header.is_spell_form && permission.has_nonmana_buyback_cost()))
                    {
                        return Err(LoweringError::native("Buyback requires a supported optional price and resolving cast route"));
                    }
                    cast_permission_keyword_for_ability(ability, permission)
                }
                AbilityKind::StaticActionPermission {
                    permission: _np_rules_native::game::effects::static_permissions::StaticActionPermission::MayhemOwnLand,
                } => Some("mayhem"),
                _ => None,
            };
            let has_evoke_trigger = v6 && matches!(&kind, AbilityKind::CastPermission {
                permission: CastPermission::Evoke { extended_mana: None, .. }
                    | CastPermission::EvokeHandExile { .. },
            });
            let mut outcome = AbilityOutcome::static_ability_with_pseudo(
                face_id,
                ability.key.clone(),
                kind,
                printed.into_iter().map(str::to_string).collect(),
            );
            if has_evoke_trigger {
                outcome.extra_abilities.push(make_ability(
                    format!("{}:evoke-entry", ability.key),
                    AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(
                            _np_rules_native::game::artifacts::cast_permissions::evoke_entry_subscription(),
                        ),
                    },
                    vec![],
                    vec![Operation::SacrificeSourceByCurrentController],
                    None,
                    vec![],
                    None,
                ));
            }
            return Ok(outcome);
        }
    }

    if ability.event == "draw.reveal_as_drawn" {
        let kind = first_draw_reveal::lower_static(&ctx, ability)?;
        return Ok(AbilityOutcome::static_ability_with_pseudo(
            face_id, ability.key.clone(), kind, vec![],
        ));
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
            if let Some(kinds) = entry::lower_entry_rules(&ctx, ability)? {
                if !ability.effects.is_empty() || ability.target_schema.is_some() {
                    return Err(LoweringError::native(
                        "entry rule cannot erase effects or targets",
                    ));
                }
                let mut iter = kinds.into_iter();
                if let Some(first) = iter.next() {
                    let rest: Vec<AbilityKind> = iter.collect();
                    if rest.is_empty() {
                        let pseudo_keywords = if matches!(
                            &first,
                            AbilityKind::Entry {
                                rule: _np_rules_native::game::artifacts::entry::EntryRule::MadnessDiscard { .. }
                            }
                        ) {
                            vec!["madness".to_string()]
                        } else {
                            Vec::new()
                        };
                        return Ok(AbilityOutcome::static_ability_with_pseudo(
                            face_id,
                            ability.key.clone(),
                            first,
                            pseudo_keywords,
                        ));
                    }
                    let mut extra_abilities = Vec::with_capacity(1 + rest.len());
                    for kind in std::iter::once(first).chain(rest) {
                        let suffix = match &kind {
                            AbilityKind::Entry {
                                rule: _np_rules_native::game::artifacts::entry::EntryRule::Tapped,
                            } => "tapped",
                            AbilityKind::Entry {
                                rule:
                                    _np_rules_native::game::artifacts::entry::EntryRule::Counters {
                                        ..
                                    },
                            } => "counters",
                            _ => "entry",
                        };
                        extra_abilities.push(make_ability(
                            format!("{}:{suffix}", ability.key),
                            kind,
                            vec![],
                            vec![],
                            None,
                            vec![],
                            None,
                        ));
                    }
                    return Ok(AbilityOutcome {
                        face_id,
                        ability: None,
                        extra_abilities,
                        keywords: vec![],
                        pseudo_keywords: vec![],
                        qualified_tags: vec![],
                        conspire_specs: vec![],
                    });
                }
            }
        }
    }

    // V4+ immediate mana riders and closed Cycling structural shadow corroboration.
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
            return Ok(AbilityOutcome::static_ability(
                face_id,
                ability.key.clone(),
                kind,
            ));
        }
        if structural_catalog && verified_cycling_shadow(&ctx, ability)?.is_some() {
            return Ok(AbilityOutcome::keyword_only(face_id, vec![], vec![]));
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
        if let Some(extras) = continuous::lower_power_toughness_definition(&ctx, ability)? {
            let extra_abilities = extras
                .into_iter()
                .map(|(label, kind)| {
                    make_ability(
                        format!("{}:{label}", ability.key),
                        kind,
                        vec![],
                        vec![],
                        None,
                        vec![],
                        None,
                    )
                })
                .collect();
            return Ok(AbilityOutcome {
                face_id,
                ability: None,
                extra_abilities,
                keywords: vec![],
                pseudo_keywords: vec![],
                qualified_tags: vec![],
                conspire_specs: vec![],
            });
        }
        if let Some(extras) = continuous::lower_printed_combat_keyword_triggers(&ctx, ability)? {
            let mut qualified_tags = Vec::new();
            let mut extra_abilities = Vec::with_capacity(extras.len());
            for (suffix, kind, targets, instructions) in extras {
                let base = suffix
                    .rsplit_once('_')
                    .filter(|(_, tail)| {
                        !tail.is_empty() && tail.bytes().all(|b| b.is_ascii_digit())
                    })
                    .map_or(suffix.as_str(), |(head, _)| head);
                let tag = base.replace('_', " ");
                if !qualified_tags.contains(&tag) {
                    qualified_tags.push(tag);
                }
                extra_abilities.push(make_ability(
                    format!("{}:{suffix}", ability.key),
                    kind,
                    targets,
                    instructions,
                    None,
                    vec![],
                    None,
                ));
            }
            let mut keywords = Vec::new();
            for tag in &ability.coverage {
                if tag == "generated_oracle_ir"
                    || tag == "activated_ability"
                    || tag == "runtime_static_handler"
                {
                    continue;
                }
                let normalized = tag.trim().to_ascii_lowercase().replace(['-', '_'], " ");
                if qualified_tags.contains(&normalized) {
                    continue;
                }
                let keyword = context::keyword_from_name(tag).ok_or_else(|| {
                    LoweringError::native(format!("unsupported compiled printed keyword {tag:?}"))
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
            keywords.sort();
            return Ok(AbilityOutcome {
                face_id,
                ability: None,
                extra_abilities,
                keywords,
                pseudo_keywords: vec![],
                qualified_tags,
                conspire_specs: vec![],
            });
        }
        if let Some(kind) = continuous::lower_continuous(&ctx, ability)? {
            let mut outcome = AbilityOutcome::static_ability(face_id, ability.key.clone(), kind);
            if let AbilityKind::QualifiedContinuous { ref modifier } =
                outcome.ability.as_ref().unwrap().kind
                && modifier.condition.is_none()
            {
                for kw in &modifier.base.modifier.keywords {
                    outcome.qualified_tags.push(kw.label().to_ascii_lowercase());
                }
                for granted in &modifier.granted_abilities {
                    use _np_rules_native::game::artifacts::GrantedAbility;
                    let tag = match granted {
                        GrantedAbility::Keyword(kw) => Some(kw.label().to_ascii_lowercase()),
                        GrantedAbility::Flash => Some("flash".to_owned()),
                        GrantedAbility::WardGeneric { .. }
                        | GrantedAbility::WardLife { .. }
                        | GrantedAbility::WardCollectEvidence { .. }
                | GrantedAbility::WardDiscardOrGeneric { .. }
                | GrantedAbility::WardDiscardOne | GrantedAbility::WardDiscardRandom
                | GrantedAbility::WardSacrifice { .. }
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
                if v6
                    && modifier.all_creature_types
                    && matches!(
                        modifier.base.recipients,
                        _np_rules_native::game::artifacts::RecipientBinding::SourceAllZones { .. }
                    )
                    && !outcome.qualified_tags.iter().any(|t| t == "changeling")
                {
                    outcome.qualified_tags.push("changeling".to_owned());
                }
                if v6
                    && !modifier.protection.is_empty()
                    && !outcome.qualified_tags.iter().any(|t| t == "protection")
                {
                    outcome.qualified_tags.push("protection".to_owned());
                }
            }
            return Ok(outcome);
        }
        if v6
            && (is_station_scoped_keyword_ability(&ctx, ability)
                || is_leveler_scoped_keyword_ability(&ctx, ability))
        {
            return Ok(AbilityOutcome::keyword_only(face_id, vec![], vec![]));
        }
        if let Some(keywords) = try_lower_decayed_static_keyword(ability, v6)? {
            return Ok(AbilityOutcome::keyword_only(face_id, keywords, vec![]));
        }
        let (keywords, pseudo_keywords) = lower_printed_keywords(ability, v4, v6)?;
        if pseudo_keywords.is_empty()
            && let Some(kind) = continuous::printed_keywords::lower_printed_toxic_sibling(
                &ctx, ability, &keywords,
            )?
        {
            let mut outcome = AbilityOutcome::static_ability(face_id, ability.key.clone(), kind);
            outcome.keywords = keywords;
            outcome.qualified_tags.push("toxic".into());
            return Ok(outcome);
        }
        return Ok(AbilityOutcome::keyword_only(
            face_id,
            keywords,
            pseudo_keywords,
        ));
    }

    // Intrinsic basic land mana abilities.
    if ability.event == "intrinsic_ability" && header.is_land {
        let kind = lower_intrinsic_mana(ability, &header.subtypes)?;
        return Ok(AbilityOutcome::static_ability(
            face_id,
            ability.key.clone(),
            kind,
        ));
    }

    if header.is_spell_form
        && let Some((spell, pseudo_keywords)) = printed_x_spells::lower(&ctx, ability)?
    {
        return Ok(AbilityOutcome::executable(face_id, spell, pseudo_keywords));
    }

    // Domain dispatch for executable / static ability kinds.
    let mut cost: Option<CostSpec> = None;
    let mut modes: Vec<ModeDefinition> = Vec::new();
    let mut mode_count: Option<u16> = None;
    let mut min_modes: Option<u16> = None;
    let mut max_modes: Option<u16> = None;
    let mut allow_repeat_modes = false;
    let mut extra_abilities: Vec<AbilityDefinition> = Vec::new();
    let mut pseudo_keywords = Vec::new();
    let mut terminal_source_move: Option<Operation> = None;

    let kind: AbilityKind = if ability.event == "resolve" && !header.is_land {
        if v4 || (v3 && ability.cost_schema.is_some()) {
            cost = costs::lower_spell_cost(&ctx, ability)?;
        }
        let expected_destination = if header.is_spell_form {
            "graveyard"
        } else {
            "battlefield"
        };
        let destination_ok = if structural_catalog || ability.active_zone != "stack" {
            false
        } else if ability.destination.as_deref() == Some(expected_destination) {
            true
        } else if v6 && header.is_spell_form {
            match ability.destination.as_deref() {
                Some("exile") => {
                    terminal_source_move = Some(Operation::MoveSourceToOwnerZone {
                        destination: Zone::Exile,
                        position: None,
                    });
                    true
                }
                Some("library_bottom") => {
                    terminal_source_move = Some(Operation::MoveSourceToOwnerZone {
                        destination: Zone::Library,
                        position: Some(LibraryPosition::Bottom),
                    });
                    true
                }
                Some("library_shuffle") => {
                    terminal_source_move = Some(Operation::MoveSourceToOwnerZone {
                        destination: Zone::Library,
                        position: Some(LibraryPosition::Shuffle),
                    });
                    true
                }
                Some("library") => {
                    let has_shuffle_cap = ability.has_capability("zone.shuffle.resolving_spell");
                    let has_shuffle_cov = ability.has_coverage("spell-resolution-self-shuffle");
                    let has_bottom_cap = ability.has_capability("zone.library_bottom.resolving_spell");
                    let has_bottom_cov = ability.has_coverage("spell-resolution-self-bottom");
                    match (
                        has_shuffle_cap,
                        has_shuffle_cov,
                        has_bottom_cap,
                        has_bottom_cov,
                    ) {
                        (true, true, false, false) => {
                            terminal_source_move = Some(Operation::MoveSourceToOwnerZone {
                                destination: Zone::Library,
                                position: Some(LibraryPosition::Shuffle),
                            });
                            true
                        }
                        (false, false, true, true) => {
                            terminal_source_move = Some(Operation::MoveSourceToOwnerZone {
                                destination: Zone::Library,
                                position: Some(LibraryPosition::Bottom),
                            });
                            true
                        }
                        _ => false,
                    }
                }
                _ => false,
            }
        } else {
            false
        };
        if !destination_ok {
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
            if terminal_source_move.is_some() {
                return Err(LoweringError::native(
                    "terminal spell destination is not supported on modal spells",
                ));
            }
            let schema = ability.target_schema.as_ref().expect("checked Some");
            let lowered_modes =
                lower_modes(&ctx, schema, v6, derivatives, &mut extra_abilities)?;
            if lowered_modes.distinct_trigger_modes_this_turn {
                return Err(LoweringError::native(
                    "distinct_trigger_modes_this_turn_version is only supported on triggered abilities",
                ));
            }
            if lowered_modes.min_modes == Some(0) {
                return Err(LoweringError::native(
                    "zero-min optional modes are only supported on triggered abilities",
                ));
            }
            modes = lowered_modes.modes;
            mode_count = lowered_modes.mode_count;
            min_modes = lowered_modes.min_modes;
            max_modes = lowered_modes.max_modes;
            allow_repeat_modes = lowered_modes.allow_repeat_modes;
            if let Some(limit) = lowered_modes.cast_mode_limit {
                if let Some(existing) = cost.as_mut() {
                    if existing.cast_mode_limit.is_some()
                        || existing.entwine.is_some()
                        || existing.escalate.is_some()
                        || existing.repeatable_modes.is_some()
                        || existing.mode_mana_prices.is_some()
                    {
                        return Err(LoweringError::native(
                            "cast_mode_limit cannot be combined with another modal cost rule",
                        ));
                    }
                    existing.cast_mode_limit = Some(limit);
                } else {
                    cost = Some(CostSpec {
                        cast_mode_limit: Some(limit),
                        ..CostSpec::default()
                    });
                }
            }
        }
        if v5 && let Some(mana) = cast_permissions::overload_mana(&ctx, ability)? {
            if !header.is_spell_form || cost.is_some() || !modes.is_empty() {
                return Err(LoweringError::native(
                    "Overload alternate spell requires an ordinary non-modal spell body",
                ));
            }
            AbilityKind::OverloadedSpell { mana }
        } else if v6 && let Some(mana) = cast_permissions::cleave_mana(&ctx, ability)? {
            if !header.is_spell_form || cost.is_some() || !modes.is_empty() {
                return Err(LoweringError::native(
                    "Cleave alternate spell requires an ordinary non-modal spell body",
                ));
            }
            AbilityKind::CleavedSpell { mana }
        } else {
            AbilityKind::Spell
        }
    } else if ability.event == "activate" {
        let spell_zone_admitted = (v4 && ability.active_zone == "hand")
            || (v5 && ability.active_zone == "graveyard")
            || (v6 && matches!(ability.active_zone.as_str(), "exile" | "command"));
        if header.is_spell_form && !spell_zone_admitted {
            return Err(LoweringError::native(
                "spell-side activated ability has no admitted source scope",
            ));
        }
        let kind = match activations::lower_activation(&ctx, ability) {
            Ok(Some(kind)) => kind,
            Ok(None) | Err(_) if structural_catalog => {
                return Err(structural_catalog_error(ability));
            }
            Ok(None) => {
                return Err(LoweringError::native("unsupported activation envelope"));
            }
            Err(error) => return Err(error),
        };
        if header.is_spell_form
            && !matches!(
                &kind,
                AbilityKind::Activated { activation }
                    if (v4 && activation.access == ActivationAccess::CyclingHand)
                        || (v5 && activation.access == ActivationAccess::OwnGraveyard)
                        || (v6
                            && matches!(
                                activation.access,
                                ActivationAccess::GraveyardOwner
                                    | ActivationAccess::ExileOwner
                                    | ActivationAccess::HandOwner
                                    | ActivationAccess::HandOrCommandOwner
                            ))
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
        if v5
            && !matches!(
                &kind,
                AbilityKind::Activated { activation }
                    if activation.cost.selected_cost.is_some()
            )
        {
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
    } else if ability.event == "spell.cast.keyword.grant" {
        cast_permissions::cascade_grants::lower(&ctx, ability)?
            .ok_or_else(|| LoweringError::native("unsupported spell-cast keyword grant"))?
    } else if ability.event == "cast.permission" {
        return Err(LoweringError::native(if !v5 {
            "cast.permission requires schema-v5"
        } else {
            "unsupported cast.permission envelope"
        }));
    } else if ability.event == "zone.change" {
        if let Some(replacement) = entry::lower_battlefield_zone_replacement(&ctx, ability)? {
            replacement
        } else {
            triggers::lower_trigger(&ctx, ability)?.ok_or_else(|| {
                LoweringError::native(format!(
                    "unsupported zone.change envelope (active_zone={:?})",
                    ability.active_zone
                ))
            })?
        }
    } else if ability.event == "cast.cost" {
        if let Some(price) = costs::selected_kicker(&ctx, ability)? {
            if header.is_land {
                return Err(LoweringError::native("selected kicker requires a spell"));
            }
            if !header.is_spell_form
                && !ctx.program.abilities.iter().any(|a| ctx.is_current_face(a) && a.event == "resolve")
            {
                if implicit_spell_cost.is_some() {
                    return Err(LoweringError::native("selected kicker must be the unique synthesized spell price"));
                }
                *implicit_spell_cost = Some(price);
            }
            return Ok(AbilityOutcome::keyword_only(face_id, vec![], vec!["kicker".to_string()]));
        }
        if let Some(amount) = costs::fixed_life_kicker(&ctx, ability)? {
            if !header.is_land && !header.is_spell_form
                && !ctx.program.abilities.iter().any(|a| ctx.is_current_face(a) && a.event == "resolve")
            {
                if implicit_spell_cost.is_some() {
                    return Err(LoweringError::native("life kicker must be the unique synthesized spell price"));
                }
                *implicit_spell_cost = Some(CostSpec { kicker_life: Some(amount), ..Default::default() });
            }
            return Ok(AbilityOutcome::keyword_only(face_id, vec![], vec!["kicker".to_string()]));
        }
        if v4 {
            if let Some(kicker_mana) = costs::ordinary_kicker(&ctx, ability)? {
                if !header.is_land
                    && !header.is_spell_form
                    && !base_ctx
                        .program
                        .abilities
                        .iter()
                        .any(|a| ctx.is_current_face(a) && a.event == "resolve")
                {
                    if let Some(existing) = implicit_spell_cost.as_mut() {
                        if existing.has_kicker()
                            || existing.x_units > 0
                            || !existing.addons.is_empty()
                        {
                            return Err(LoweringError::native(
                                "The native price admits one fixed kicker, one repeatable addon, or one printed X",
                            ));
                        }
                        existing.kicker = Some(kicker_mana);
                    } else {
                        *implicit_spell_cost = Some(CostSpec {
                            objects: vec![],
                            x_units: 0,
                            kicker: Some(kicker_mana),
                            addons: vec![],
                            payment_modifiers: vec![],
                            extended_mana: None,
                            ..Default::default()
                        });
                    }
                }
                return Ok(AbilityOutcome::keyword_only(
                    face_id,
                    vec![],
                    vec!["kicker".to_string()],
                ));
            }
        }
        if v6 && costs::per_target_mana_cost(&ctx, ability)?.is_some() {
            return Ok(AbilityOutcome::keyword_only(face_id, vec![], vec!["strive".to_string()]));
        }
        if v6 && let Some(addon) = costs::repeatable_addon(&ctx, ability)? {
            if !header.is_land && !header.is_spell_form
                && !ctx.program.abilities.iter().any(|a| ctx.is_current_face(a) && a.event == "resolve")
                && ctx.program.abilities.iter().any(|a| ctx.is_current_face(a)
                    && a.event == "permanent.enter.self" && a.has_capability("quantity_expression.multikicker_count"))
            {
                if implicit_spell_cost.is_some() || ctx.record.layout != "normal" || !ctx.record.faces.is_empty() {
                    return Err(LoweringError::native("ambiguous implicit permanent multikicker price"));
                }
                *implicit_spell_cost = Some(CostSpec { addons: vec![addon], ..Default::default() });
            }
            return Ok(AbilityOutcome::keyword_only(
                face_id,
                vec![],
                vec!["multikicker".to_string()],
            ));
        }
        if v6 && costs::replicate_addon(&ctx, ability)?.is_some() {
            return Ok(AbilityOutcome::keyword_only(
                face_id,
                vec![],
                vec!["replicate".to_string()],
            ));
        }
        if v6 {
            if let Some(binding) = costs::paid_entry_copy_binding(&ctx, ability)? {
                if !header.is_land
                    && !header.is_spell_form
                    && !base_ctx
                        .program
                        .abilities
                        .iter()
                        .any(|a| ctx.is_current_face(a) && a.event == "resolve")
                {
                    if let Some(existing) = implicit_spell_cost.as_mut() {
                        if existing.has_kicker()
                            || existing.x_units > 0
                            || !existing.addons.is_empty()
                            || existing.replicate.is_some()
                            || existing.paid_entry_copy.is_some()
                        {
                            return Err(LoweringError::native(
                                "The native price admits one fixed kicker, one repeatable addon, or one printed X",
                            ));
                        }
                        existing.addons.push(binding.addon);
                        existing.paid_entry_copy = Some(binding.spec.clone());
                    } else {
                        *implicit_spell_cost = Some(CostSpec {
                            addons: vec![binding.addon],
                            paid_entry_copy: Some(binding.spec.clone()),
                            ..Default::default()
                        });
                    }
                }
                return Ok(AbilityOutcome::keyword_only(
                    face_id,
                    vec![],
                    vec![binding.spec.keyword.label().to_string()],
                ));
            }
        }
        if v6 {
            if let Some(conspire) = costs::conspire_cost_spec(&ctx, ability)? {
                if ability.handlers.len() != 1 {
                    return Err(LoweringError::native(
                        "Conspire cast.cost ability cannot silently drop additional handlers",
                    ));
                }
                let mut outcome = AbilityOutcome::keyword_only(face_id, vec![], vec![]);
                outcome.conspire_specs.push(conspire);
                return Ok(outcome);
            }
        }
        costs::lower_cost_modifier(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native(if !v4 {
                "cast.cost requires schema-v4"
            } else {
                "unsupported cast.cost envelope"
            })
        })?
    } else if ability.event == "cast.cost.modify" {
        if ability.handlers.iter().any(|handler|
            handler["handler_id"] == "modification.cast-cost.declared-instance.v1")
        {
            costs::bargain_generic_reduction(&ctx, ability)?;
            return Ok(AbilityOutcome::keyword_only(face_id, vec![], vec![]));
        }
        costs::lower_cost_modifier(&ctx, ability)?
            .ok_or_else(|| LoweringError::native("unsupported cast cost modifier envelope"))?
    } else if matches!(ability.event.as_str(), "activation.mana_cost.modify" | "activation.cost.modify") {
        activations::lower_activation_cost_modifier(&ctx, ability)?
            .ok_or_else(|| {
                LoweringError::native(
                    "unsupported ability envelope for event \"activation.mana_cost.modify\"",
                )
            })?
    } else if ability.event == "activation.permission" {
        let spec = activations::parse_activation_permission_rule(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native(
                "unsupported ability envelope for event \"activation.permission\"",
            )
        })?;
        if !ability.effects.is_empty() || !ability.modes.is_empty()
            || ability.destination.is_some() || ability.event_condition.is_some()
            || ability.target_schema.is_some() || ability.cost_schema.is_some()
            || ability.trigger_limit.is_some()
        {
            return Err(LoweringError::native("unexpected activation restriction operands"));
        }
        match activations::lower_fixed_activation_ban(&spec)? {
            AbilityKind::AttachedActivationRule { scope } => {
                use _np_rules_native::game::artifacts::{UntapStepRule, UntapStepRuleKind};
                if !bestow_granted::is_attached_or_bestow_source(&ctx)?
                    || !ctx.program.abilities.iter().any(|other| {
                        ctx.is_current_face(other) && other.handlers.iter().any(|h| matches!(
                            h.get("handler_id").and_then(Value::as_str),
                            Some("ability.static.enchant.v1" | "ability.static.enchant.typed.v2")
                        ))
                    })
                {
                    return Err(LoweringError::native("enchanted activation ban requires an attachment"));
                }
                let mut outcome = AbilityOutcome::static_ability(
                    face_id, ability.key.clone(), AbilityKind::AttachedActivationRule { scope },
                );
                if spec.prevents_untap {
                    outcome.extra_abilities.push(make_ability(
                        format!("{}:attached-untap-restraint", ability.key),
                        AbilityKind::UntapStepRule {
                            rule: UntapStepRule::new(UntapStepRuleKind::ProhibitAttached {
                                filter: None, source_must_be_untapped: false,
                            }),
                        },
                        vec![], vec![], None, vec![], None,
                    ));
                }
                return Ok(outcome);
            }
            other => other,
        }
    } else if ability.event == "characteristics.evaluate" {
        if let Some((modifier, rule)) = lower_toughness_pair(&ctx, ability)? {
            let mut outcome = AbilityOutcome::static_ability(face_id, ability.key.clone(), modifier);
            outcome.extra_abilities.push(make_ability(
                format!("{}:toughness-assignment", ability.key),
                rule, vec![], vec![], None, vec![], None,
            ));
            return Ok(outcome);
        }
        if let Some((player, grants)) = continuous::lower_player_and_permanent_hexproof(&ctx, ability)? {
            let mut outcome = AbilityOutcome::static_ability(face_id, ability.key.clone(), player);
            for (index, grant) in grants.into_iter().enumerate() {
                outcome.extra_abilities.push(make_ability(
                    format!("{}:hexproof-grant:{index}", ability.key),
                    grant, vec![], vec![], None, vec![], None,
                ));
            }
            return Ok(outcome);
        }
        if ability.template_id() == Some("attached-static-untap-restraint-v1") {
            let (modifier, rule) =
                continuous::attachment::lower_attached_untap_pair(&ctx, ability)?;
            let mut outcome =
                AbilityOutcome::static_ability(face_id, ability.key.clone(), modifier);
            outcome.extra_abilities.push(make_ability(
                format!("{}:attached-untap-restraint", ability.key),
                rule,
                vec![],
                vec![],
                None,
                vec![],
                None,
            ));
            return Ok(outcome);
        }
        if v6 && let [primary, prohibition] = ability.handlers.as_slice()
            && primary["handler_id"] == "continuous.attached.fixed-characteristics.v1"
            && prohibition["handler_id"] == "ability.static.target-prohibition.v1"
        {
            let invalid = || LoweringError::native("unsupported paired attached spell prohibition");
            if !ability.modes.is_empty() || !ability.has_coverage("runtime_static_handler")
                || !ability.has_coverage("current_ability_fragment_required")
                || prohibition["restrictions"] != serde_json::json!([{
                    "affected":"attached_creature","controller_relation":"any",
                    "kinds":["spell"],"types_all":[],"colors_any":[],"colors_none":[],
                    "subtypes_all":[],"schema_version":1
                }])
            {
                return Err(invalid());
            }
            let mut grant = ability.clone();
            grant.handlers = vec![primary.clone()];
            let mut restriction = ability.clone();
            restriction.handlers = vec![prohibition.clone()];
            let modifier = continuous::lower_continuous(&ctx, &grant)?.ok_or_else(invalid)?;
            let rule = continuous::lower_continuous(&ctx, &restriction)?.ok_or_else(invalid)?;
            if !matches!(rule, AbilityKind::TargetProhibition { .. }) {
                return Err(invalid());
            }
            let mut outcome = AbilityOutcome::static_ability(face_id, ability.key.clone(), modifier);
            outcome.extra_abilities.push(make_ability(
                format!("{}:attached-target-prohibition", ability.key),
                rule, vec![], vec![], None, vec![], None,
            ));
            return Ok(outcome);
        }
        if v6
            && ability.handlers.len() == 2
            && ability.handlers[1]
                .get("handler_id")
                .and_then(Value::as_str)
                == Some("ability.static.attached-activation-rule.v1")
        {
            let mut primary_ir = ability.clone();
            primary_ir.handlers = vec![ability.handlers[0].clone()];
            let mut rule_ir = ability.clone();
            rule_ir.handlers = vec![ability.handlers[1].clone()];
            if let (Some(primary_kind), Some(rule_kind)) = (
                continuous::lower_continuous(&ctx, &primary_ir)?,
                continuous::lower_continuous(&ctx, &rule_ir)?,
            ) {
                let mut outcome =
                    AbilityOutcome::static_ability(face_id, ability.key.clone(), primary_kind);
                outcome.extra_abilities.push(make_ability(
                    format!("{}:attached-activation-rule", ability.key),
                    rule_kind,
                    vec![],
                    vec![],
                    None,
                    vec![],
                    None,
                ));
                return Ok(outcome);
            }
        }
        if v6
            && ability.event == "characteristics.evaluate"
            && ability.handlers.len() >= 2
            && ability
                .handlers
                .last()
                .and_then(|h| h.get("handler_id"))
                .and_then(Value::as_str)
                == Some(continuous::attachment::goad::HANDLER_ATTACHED_GOAD_V1)
        {
            let mut primary_ir = ability.clone();
            primary_ir.handlers = ability.handlers[..ability.handlers.len() - 1].to_vec();
            let mut goad_ir = ability.clone();
            goad_ir.handlers = vec![ability.handlers.last().expect("len >= 2").clone()];
            if let (Some(primary_kind), Some(goad_kind)) = (
                continuous::lower_continuous(&ctx, &primary_ir)?,
                continuous::lower_continuous(&ctx, &goad_ir)?,
            ) {
                let mut outcome =
                    AbilityOutcome::static_ability(face_id, ability.key.clone(), primary_kind);
                outcome.extra_abilities.push(make_ability(
                    format!("{}:attached-goad", ability.key),
                    goad_kind,
                    vec![],
                    vec![],
                    None,
                    vec![],
                    None,
                ));
                return Ok(outcome);
            }
        }
        continuous::lower_continuous(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native("unsupported continuous characteristics envelope")
        })?
    } else if ability.event == "token.create" {
        continuous::lower_continuous(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native("unsupported ability envelope for event \"token.create\"")
        })?
    } else if matches!(ability.event.as_str(), "damage" | "damage.results")
        || (v4 && ability.event == "damage.permission")
    {
        damage_rules::lower_damage_rule(&ctx, ability)?
            .ok_or_else(|| LoweringError::native("unsupported damage rule envelope"))?
    } else if matches!(ability.event.as_str(), "damage.dealt" | "damage.dealt.self") {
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
    } else if ability.event == "action.permission" {
        if !v6 {
            return Err(LoweringError::native(
                "action.permission requires schema-v6",
            ));
        }
        if let Some(permission) = cast_permissions::lower_static_action_permission(&ctx, ability)? {
            return Ok(AbilityOutcome::static_ability(
                face_id,
                ability.key.clone(),
                AbilityKind::StaticActionPermission { permission },
            ));
        }
        if let Some(kind) = continuous::static_effects::prohibitions::try_lower_w8_static_action_permission(&ctx, ability)? {
            return Ok(AbilityOutcome::static_ability(
                face_id,
                ability.key.clone(),
                kind,
            ));
        }
        if let Some(kind) = action_permission_rules::lower_action_permission_rule(&ctx, ability)? {
            return Ok(AbilityOutcome::static_ability(
                face_id,
                ability.key.clone(),
                kind,
            ));
        }
        if let Some((timing, ops)) = opening_hand_reveal::lower_opening_hand_reveal(&ctx, ability, derivatives)? {
            return Ok(AbilityOutcome {
                face_id,
                ability: Some(make_ability(
                    ability.key.clone(),
                    AbilityKind::OpeningHandReveal { timing },
                    vec![],
                    ops,
                    None,
                    vec![],
                    None,
                )),
                extra_abilities: vec![],
                keywords: vec![],
                pseudo_keywords: vec![],
                qualified_tags: vec![],
                conspire_specs: vec![],
            });
        }
        return Err(LoweringError::native(
            "unsupported ability envelope for event \"action.permission\"",
        ));
    } else if ability.event == "life.change" {
        life_replacement::lower_life_replacement_rule(&ctx, ability)?
            .ok_or_else(|| LoweringError::native("unsupported ability envelope for event \"life.change\""))?
    } else if ability.event == "life.gain.permission" {
        life_replacement::lower_life_gain_permission_rule(&ctx, ability)?
            .ok_or_else(|| LoweringError::native("unsupported ability envelope for event \"life.gain.permission\""))?
    } else if ability.event == "draw.permission"
        && ability.handlers.iter().any(|handler| {
            handler.get("handler_id").and_then(serde_json::Value::as_str)
                == Some("restriction.draw.maximum-per-turn.v1")
        })
    {
        instructions::library_hand::draw::lower_draw_limit(&ctx, ability)?
    } else if ability.event == "draw" {
        if let Some(kind) = instructions::library_hand::draw::try_lower_draw_replacement(&ctx, ability)? {
            return Ok(AbilityOutcome::static_ability(
                face_id,
                ability.key.clone(),
                kind,
            ));
        }
        return Err(LoweringError::native(
            "unsupported ability envelope for event \"draw\"",
        ));
    } else if ability.event == "cast.static.rule" {
        if !v6 {
            return Err(LoweringError::native("cast.static.rule requires schema-v6"));
        }
        if is_split_second_stack_static(ability) {
            return Ok(AbilityOutcome::keyword_only(
                face_id,
                vec![Keyword::SplitSecond],
                vec![],
            ));
        }
        if let Some(rule) = crate::lowering::cast_permissions::static_rules::lower_cast_static_rule(&ctx, ability)? {
            return Ok(AbilityOutcome::static_ability(
                face_id,
                ability.key.clone(),
                AbilityKind::CastStaticRule { rule },
            ));
        }
        return Err(LoweringError::native(
            "unsupported ability envelope for event \"cast.static.rule\"",
        ));
    } else if v6 && ability.event == "permanent.enter.self"
        && ability.has_coverage("gift") && ability.has_capability("casting.additional_cost.gift_card_spell")
    {
        use _np_rules_native::game::artifacts::cost::{GiftCostSpec, GiftKind};
        if header.is_land || header.is_spell_form || implicit_spell_cost.is_some()
            || ability.cost_schema != Some(serde_json::json!({
                "gift_permanent_promise":{"kind":"an Octopus","schema_version":1}
            }))
        {
            return Err(LoweringError::native("permanent gift requires its single authored promise price"));
        }
        // The optional price belongs to the implicit permanent spell.
        // Only the effect and arrival guard belong to the triggered ability.
        let mut trigger = ability.clone();
        trigger.cost_schema = None;
        let kind = triggers::lower_trigger(&ctx, &trigger)?
            .ok_or_else(|| LoweringError::native("permanent gift lacks its exact arrival trigger"))?;
        if !matches!(&kind, AbilityKind::Triggered {
            event: _np_rules_native::game::artifacts::TriggerEvent::Subscription(
                _np_rules_native::game::events::Subscription {
                    intervening: Some(_np_rules_native::game::events::InterveningCondition::SourceGiftPromised), ..
                }
            ),
        }) {
            return Err(LoweringError::native("permanent gift requires a paid arrival condition"));
        }
        *implicit_spell_cost = Some(CostSpec {
            gift: Some(GiftCostSpec { kind: GiftKind::Octopus }), ..Default::default()
        });
        kind
    } else if is_opponent_top_reveal(ability) && ctx.schema_version == 6 {
        use _np_rules_native::game::events::{Cardinality, SourceRoster, Subscription, Timing};
        AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield, timing: Timing::opponent_casts_a_spell(),
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }) }
    } else if matches!(
        ability.event.as_str(),
        "spell.cast"
            | "spell.mana_paid"
            | "step.begin"
            | "creature.attacks"
            | "permanent.enter"
            | "permanent.enter.self"
    ) {
        if v6 && ability.event == "spell.cast" && ability.active_zone == "stack" {
            if let Some(keyword) = lower_stack_spell_cast_keyword(ability) {
                return Ok(AbilityOutcome::keyword_only(face_id, vec![keyword], vec![]));
            }
        }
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
    } else if ability.event == "combat.attack.permission" {
        continuous::lower_attack_permission(&ctx, ability)?
    } else if ability.event == combat_block_rules::COMBAT_BLOCK_EVENT {
        combat_block_rules::lower_combat_block_rule(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native("unsupported ability envelope for event \"combat.block\"")
        })?
    } else if ability.event == crate::lowering::continuous::static_effects::turn_step_skip::TURN_STEP_SKIP_EVENT {
        let rule = crate::lowering::continuous::static_effects::turn_step_skip::lower_turn_step_skip_rule(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native("unsupported ability envelope for event \"turn.step.skip\"")
        })?;
        return Ok(AbilityOutcome::static_ability(
            face_id,
            ability.key.clone(),
            AbilityKind::TurnStepSkipRule { rule },
        ));
    } else if ability.event == crate::lowering::continuous::static_effects::untap::UNTAP_STEP_EVENT {
        let rule = crate::lowering::continuous::static_effects::untap::lower_untap_step_rule(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native("unsupported ability envelope for event \"untap.step\"")
        })?;
        return Ok(AbilityOutcome::static_ability(
            face_id,
            ability.key.clone(),
            AbilityKind::UntapStepRule { rule },
        ));
    } else if ability.event == deck_construction::DECK_CONSTRUCTION_EVENT {
        let rule = deck_construction::lower_deck_construction_rule(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native("unsupported ability envelope for event \"deck.construction\"")
        })?;
        if matches!(
            rule.rule,
            _np_rules_native::game::artifacts::DeckConstructionRuleKind::Designated { .. }
        ) && (header.is_spell_form || !header.legendary)
        {
            return Err(LoweringError::native(
                "designated deck construction permission requires a legendary non-spell source",
            ));
        }
        return Ok(AbilityOutcome::static_ability(
            face_id,
            ability.key.clone(),
            AbilityKind::DeckConstructionRule { rule },
        ));
    } else if ability.event == "mana.step.retention" {
        return Ok(AbilityOutcome::static_ability(
            face_id,
            ability.key.clone(),
            lower_mana_conversion(&ctx, ability)?
                .map(Ok).unwrap_or_else(|| lower_mana_step_retention(ctx.schema_version, ability))?,
        ));
    } else if ability.event == "keyword_action.investigate" {
        keyword_dispatch::lower_investigate_observer(ctx.schema_version, ability)?
    } else if ability.has_capability("trigger.beginning_combat.investigate_per_goaded_then_ungoad") {
        keyword_dispatch::lower_combat_investigation_observer(ctx.schema_version, ability)?
    } else if ability.has_capability("library.top.source_chosen_creature_type") && ctx.schema_version == 6 {
        use _np_rules_native::game::artifacts::trigger::PlayerRelation;
        use _np_rules_native::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
        use _np_rules_native::game::scheduler::Step;
        if ability.event != "step.begin" || ability.active_zone != "battlefield"
            || ability.trust_level != "trusted" || ability.requires_arbiter
            || ability.target_schema.is_some() || ability.cost_schema.is_some()
            || ability.trigger_limit.is_some() || !ability.modes.is_empty() || !ability.handlers.is_empty()
            || !ability.has_coverage("current_ability_fragment_required")
            || !["library.select.fixed_controller", "trigger.effect.fixed_event", "trigger.placement.apnap"]
                .iter().all(|cap| ability.has_capability(cap))
            || ability.event_condition.as_ref() != Some(&serde_json::json!({"all":[
                {"field":"player","op":"eq","value":"$source.controller"},
                {"field":"step","op":"eq","value":"upkeep"},
            ]}))
            || !matches!(ability.effects.as_slice(), [node]
                if node["op"].as_str() == Some("fixed_library_selection")
                    && node["schema_version"].as_u64() == Some(6))
        {
            return Err(LoweringError::native("chosen-creature window requires the exact controller upkeep producer"));
        }
        AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Step { step: Step::Upkeep,
                player: StepPlayer::Controller(PlayerRelation::Controller),
                only_first_postcombat_main: false },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }) }
    } else if matches!(
        ability.event.as_str(),
        "player.scried" | "player.surveilled" | "creature.explores" | "library.searched" | "permanent.connives"
    ) {
        lower_library_action_trigger(ctx.schema_version, ability)?
    } else if ability.event == "zone.change" && ability.active_zone == "battlefield" {
        if let Some(kind) = entry::lower_battlefield_zone_replacement(&ctx, ability)? {
            return Ok(AbilityOutcome::static_ability(
                face_id,
                ability.key.clone(),
                kind,
            ));
        }
        triggers::lower_trigger(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native(format!(
                "unsupported ability envelope for event {:?}",
                ability.event
            ))
        })?
    } else {
        triggers::lower_trigger(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native(format!(
                "unsupported ability envelope for event {:?}",
                ability.event
            ))
        })?
    };

    if structural_catalog {
        if ability.event != "activate"
            || !ability.effects.is_empty()
            || !matches!(kind, AbilityKind::Activated { .. })
        {
            return Err(structural_catalog_error(ability));
        }
        let (attach_targets, attach_ops) =
            activations::equip_payload(&ctx, ability)?.ok_or_else(|| {
                structural_catalog_error(ability)
            })?;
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

    if is_static_descriptor_kind(&kind)
        && (!ability.effects.is_empty() || ability.target_schema.is_some())
    {
        return Err(LoweringError::native(
            "static descriptor cannot erase executable instructions or targets",
        ));
    }

    if should_lower_ability_modes(v6, modes.is_empty(), &kind, &ability.target_schema) {
        let is_triggered = matches!(kind, AbilityKind::Triggered { .. });
        validate_modal_ability_branch_exclusivity(
            is_triggered,
            ability.effects.is_empty(),
            cost.is_some(),
        )?;
        let schema = ability.target_schema.as_ref().expect("checked Some");
        let lowered_modes =
            lower_modes(&ctx, schema, v6, derivatives, &mut extra_abilities)?;
        if lowered_modes.cast_mode_limit.is_some() {
            return Err(LoweringError::native(
                "cast_mode_limit is only supported on spells",
            ));
        }
        if !is_triggered && lowered_modes.distinct_trigger_modes_this_turn {
            return Err(LoweringError::native(
                "distinct_trigger_modes_this_turn_version is only supported on triggered abilities",
            ));
        }
        if !is_triggered && lowered_modes.min_modes == Some(0) {
            return Err(LoweringError::native(
                "zero-min optional modes are only supported on triggered abilities",
            ));
        }
        modes = lowered_modes.modes;
        mode_count = lowered_modes.mode_count;
        min_modes = lowered_modes.min_modes;
        max_modes = lowered_modes.max_modes;
        allow_repeat_modes = lowered_modes.allow_repeat_modes;
    }

    if !modes.is_empty() {
        let mut ability_def = make_ability(
            ability.key.clone(),
            kind,
            vec![],
            vec![],
            cost,
            modes,
            mode_count,
        );
        ability_def.min_modes = min_modes;
        ability_def.max_modes = max_modes;
        ability_def.allow_repeat_modes = allow_repeat_modes;
        return Ok(AbilityOutcome {
            face_id,
            ability: Some(ability_def),
            extra_abilities,
            keywords: vec![],
            pseudo_keywords,
            qualified_tags: vec![],
            conspire_specs: vec![],
        });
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
                    record_equip_token_trigger_keywords(
                        ability,
                        event,
                        &attach_targets,
                        cost.as_ref(),
                        &attach_ops,
                        &mut pseudo_keywords,
                    )?;
                }
            }
            let mut triggered = make_ability(
                ability.key.clone(),
                kind,
                attach_targets,
                attach_ops,
                cost,
                vec![],
                None,
            );
            if let [Operation::AttachTargetEquipment { to_source }] = triggered.instructions.as_slice() {
                triggered.target_groups = Operation::triggered_equipment_groups(
                    *to_source, ability.event == "permanent.enter.self",
                );
            }
            if matches!(triggered.instructions.as_slice(), [Operation::OptionalControlled { optional }]
                if matches!(optional.body.as_slice(), [Operation::AttachTargetEquipment { to_source: false }]))
            {
                triggered.target_groups = Operation::optional_entry_equipment_groups();
            }
            // The attachment recognizer verifies the exact "up to one" group.
            // This fast path returns before the ordinary group lowering below.
            if matches!(
                triggered.instructions.as_slice(),
                [Operation::AttachTargetToEntry { target: 0 }]
            ) {
                use _np_rules_native::game::artifacts::action_targets::{
                    TargetCount, TargetGroup, TargetGroupId,
                };
                let [equipment]: [TargetRequirement; 1] =
                    std::mem::take(&mut triggered.targets).try_into().map_err(|_| {
                        LoweringError::native("expected one entry Equipment target requirement")
                    })?;
                triggered.target_groups.push(TargetGroup::new(
                    TargetGroupId(0),
                    equipment,
                    TargetCount::UpTo(1),
                ));
            }
            return Ok(AbilityOutcome::executable(face_id, triggered, pseudo_keywords));
        }
    }

    let counter_pair = instructions::counters_tokens::counter_group_pair(&ctx, ability);
    use _np_rules_native::game::artifacts::instruction::LinkedExileSubject;
    let delayed_blink = linked_exile::delayed_blink::parse(&ctx, ability)?;
    let exile_cohort = if let Some(group) = linked_exile::cohorts::opponent_nonland_group(&ctx, ability)? {
        Some((group, LinkedExileSubject::AnnouncedOpponentNonlands))
    } else {
        linked_exile::cohorts::nonsaga_nonland_group(&ctx, ability)?
            .map(|group| (group, LinkedExileSubject::AnnouncedNonSagaNonlands))
    };
    let restriction_groups = (v6 && matches!(kind, AbilityKind::Spell))
        .then(|| instructions::permanent_state::group_restrictions::target_groups(ability)).flatten();
    let (target_requirements, target_groups): (
        Vec<TargetRequirement>,
        Vec<_np_rules_native::game::artifacts::action_targets::TargetGroup>,
    ) = match &ability.target_schema {
        _ if restriction_groups.is_some() => (Vec::new(), restriction_groups.unwrap()),
        None if v6 && matches!(kind, AbilityKind::Spell)
            && instructions::give_control::has_paid_x_control_cohort(ability) =>
        {
            (Vec::new(), vec![_np_rules_native::game::artifacts::TargetGroup::paid_x_control_cohort()])
        }
        None if let Some(target) =
            instructions::damage_life::conditional_damage::implicit_target(&ctx) =>
        {
            (vec![target], Vec::new())
        }
        None if v6 && matches!(kind, AbilityKind::Spell)
            && instructions::counters_tokens::counter_growth::has_printed_target(&ctx) => {
            (vec![TargetRequirement::Creature], Vec::new())
        }
        None if v6 && matches!(kind, AbilityKind::Spell)
            && instructions::library_hand::mill::mill_then_graveyard_land_shrink(&ctx) => {
            (vec![TargetRequirement::Creature], Vec::new())
        }
        None if v6 && matches!(kind, AbilityKind::Spell)
            && instructions::damage_life::recipient_sets::attacking_creature_drain_target(&ctx) => {
            (vec![TargetRequirement::OpponentPlayer], Vec::new())
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Spell)
            && choose_option::tap_state::has_distinct_pair(ability) => {
            (Vec::new(), choose_option::tap_state::lower_pair_group(&ctx, schema)?)
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Spell)
            && choose_option::selected_players::uses_announced_players(ability) => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        None if v6 && matches!(kind, AbilityKind::Spell)
            && instructions::counters_tokens::sets::has_three_scaled_creature_roles(&ctx, ability) => {
            (Vec::new(), _np_rules_native::game::artifacts::action_targets::TargetGroup::three_distinct_creature_roles().to_vec())
        }
        Some(_) if v6 && matches!(kind, AbilityKind::Spell)
            && instructions::counters_tokens::sets::has_counter_power_tax(ability) => {
            (Vec::new(), _np_rules_native::game::artifacts::action_targets::TargetGroup::creature_and_optional_counter_spell().to_vec())
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Spell)
            && ability.has_capability("card.return.own_graveyard_per_color") =>
        {
            let groups = targets::lower_target_groups(&ctx, schema)?;
            if !_np_rules_native::game::artifacts::TargetGroup::own_graveyard_per_color(&groups) {
                return Err(LoweringError::native("per-color return requires five disjoint own graveyard roles"));
            }
            (Vec::new(), groups)
        }
        _ if delayed_blink.is_some() => linked_exile::delayed_blink::targets(delayed_blink.unwrap()),
        Some(_) if exile_cohort.is_some() => {
            (Vec::new(), exile_cohort.iter().map(|(group, _)| group.clone()).collect())
        }
        Some(_) if matches!(kind, AbilityKind::Activated { .. })
            && targets::opponent_graveyard_exile_then_explore(&ctx, ability) =>
        {
            (Vec::new(), vec![_np_rules_native::game::artifacts::action_targets::TargetGroup::opposing_graveyard_pair()])
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Activated { .. })
            && schema.get("count_parameter").is_some()
            && ability.effects.iter().any(|effect| effect.get("op").and_then(Value::as_str)
                == Some("verse_counter_sacrifice_resolve")) =>
        {
            let (group, _) = instructions::zone_moves::sacrifice::verse_destruction(ability)?;
            (Vec::new(), vec![group])
        }
        Some(schema)
            if v6
                && is_resolving_kind_for_target_groups(&kind)
                && schema
                    .as_object()
                    .is_some_and(|m| m.contains_key("multikicker_target_cost")) =>
        {
            (
                Vec::new(),
                targets::lower_multikicker_target_group(&ctx, ability, schema)?,
            )
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Triggered { .. })
            && instructions::zone_moves::destruction_destroy_regen::optional_destroy_player_mill_shape(&ability.effects) =>
        {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Triggered { .. })
            && matches!(ability.effects.as_slice(), [exile, life]
                if exile["op"] == "exile_permanent_targets" && life["op"] == "life"
                    && life.get("optional_target_result").is_some()) => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Spell)
            && schema.get("groups").is_some()
            && ability.effects.iter().any(|effect| {
                effect.get("op").and_then(Value::as_str) == Some("place_counters_on_targets")
                    && effect.get("cards").and_then(Value::as_str)
                        .is_some_and(|binding| binding.starts_with("$target_group."))
            }) =>
        {
            let groups = instructions::counters_tokens::sets::counter_clause_groups(&ctx, schema)?;
            (Vec::new(), groups)
        }
        Some(schema)
            if v6 && (matches!(&kind, AbilityKind::Activated { .. })
                || (matches!(&kind, AbilityKind::Spell)
                    && ability.has_capability("casting.additional_cost.announced_creature_sacrifice")
                    && ability.has_capability("target.cardinality.mana_announced_x")
                    && cost.as_ref().is_some_and(|cost| cost.announced_x_objects)))
                && is_resolving_kind_for_target_groups(&kind)
                && ability.effects.iter().any(|effect| {
                    effect.get("op").and_then(Value::as_str) == Some("destroy_targets")
                        && effect.pointer("/maximum_targets/kind").and_then(Value::as_str)
                            == Some("cast_x_effect_amount")
                }) =>
        {
            (Vec::new(), exact_x_destroy_groups(&ctx, schema, &ability.effects, cost.as_ref())?)
        }
        Some(schema)
            if v6 && matches!(kind, AbilityKind::Spell)
                && exact_x_destruction_clause(schema, &ability.effects) =>
        {
            if !ability.has_capability("target.cardinality.mana_announced_x") {
                return Err(LoweringError::native("X destruction requires declared target cardinality"));
            }
            (Vec::new(), exact_x_destroy_groups(
                &ctx, schema, &ability.effects[..1], cost.as_ref(),
            )?)
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Spell)
            && instructions::zone_moves::uses_battlefield_then_own_graveyard_return(&ability.effects) => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Triggered { .. })
            && (schema.get("opponent_graveyard_target_groups").is_some()
                || (schema.get("up_to") == Some(&serde_json::json!(1))
                    && matches!(ability.effects.as_slice(), [node]
                        if node["op"] == "reanimate" && node["schema_version"] == 109))) => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Triggered { .. })
            && instructions::zone_moves::uses_graveyard_reanimation_target_group(schema, ability) => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Triggered { .. })
            && instructions::counters_tokens::has_optional_creature_counter_removal(ability) => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Triggered { .. })
            && instructions::control_stack_turns::skip::has_targeted_untap_skip_and_tap(ability) => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Spell)
            && (instructions::control_stack_turns::extra_turn::has_grouped_turn_and_return(ability)
                || choose_option::dungeon::has_optional_creature_return_and_venture(ability)) => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6 && instructions::zone_moves::graveyard_exile_results::copies(ability).is_some() => {
            let group = instructions::zone_moves::graveyard_exile_results::copy_group(&ctx, ability, schema)?;
            (Vec::new(), vec![group])
        }
        Some(schema) if v6 && instructions::zone_moves::graveyard_exile_results::outcome(ability).is_some() => {
            let group = instructions::zone_moves::graveyard_exile_results::target_group(&ctx, ability, schema)?;
            (Vec::new(), vec![group])
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Activated { .. })
            && (instructions::zone_moves::announced_move::is_activated_creature_return(ability)
                || instructions::zone_moves::has_announced_player_graveyards(ability)) => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Spell)
            && instructions::zone_moves::announced_move::has_announced_target_move(ability) => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6
            && matches!(ability.effects.as_slice(), [node]
                if instructions::modifiers_keywords::stat_changes_modify_multi::has_announced_fixed_modifier(node))
            && (matches!(kind, AbilityKind::Spell)
                || (matches!(kind, AbilityKind::Activated { .. })
                    && activations::verified_hand_channel_x(&ctx)?)) =>
        {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Spell)
            && let Some(group) = instructions::counters_tokens::token_batch::selected_copy_batch_group(
                schema, &ability.effects,
            ) => {
            (Vec::new(), vec![group])
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Spell)
            && (tokens::roles::has_grouped_wicked_role(ability)
                || tokens::roles::has_optional_wicked_role(ability)) => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6 && cost.as_ref().is_some_and(|spec| spec.per_target_mana.is_some()) => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if counter_pair.is_some() => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6 && instructions::counters_tokens::sets::is_typed_group_counter_effect(&ability.effects) => {
            (Vec::new(), instructions::counters_tokens::sets::lower_typed_counter_target_groups(&ctx, schema)?)
        }
        Some(_) if v6 && matches!(&kind, AbilityKind::Activated { activation }
            if activation.access == _np_rules_native::game::artifacts::ActivationAccess::HandOwner
                && activation.cost.discard_source)
            && activations::channel::has_discard_source_graveyard_exile(ability) =>
        {
            (Vec::new(), vec![
                _np_rules_native::game::artifacts::action_targets::TargetGroup::discard_source_graveyard_exile()
            ])
        }
        Some(_) if let Some(group) = choose_option::mana_payment::energy_reanimation_group(&ctx, ability) => {
            (Vec::new(), vec![group])
        }
        Some(schema)
            if should_lower_target_groups_for_ability(v6, &kind, schema, &ability.effects) =>
        {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) => (targets::lower_targets(&ctx, schema)?, Vec::new()),
        None if matches!(kind, AbilityKind::Activated { .. })
            && (instructions::modifiers_keywords::implicit_blocker_filter_target(&ctx, ability)
                || gain_control::implicit_tap_or_control_target(&ctx, ability)) =>
            (vec![TargetRequirement::Creature], Vec::new()),
        None if matches!(kind, AbilityKind::Activated { .. })
            && instructions::counters_tokens::sets::implicit_counter_kind_increment_target(&ctx, ability) =>
            (vec![TargetRequirement::PermanentOrPlayer], Vec::new()),
        None if matches!(kind, AbilityKind::Activated { .. })
            && instructions::damage_life::printed_token_or_planeswalker_damage(&ctx, ability) => (
                vec![TargetRequirement::creature_token_player_or_planeswalker()], Vec::new(),
            ),
        None => (
            instructions::damage_life::implicit_combat_damage_target(&ctx, ability)
                .or_else(|| instructions::creature_modifiers::implicit_creature_modifier_target(&ctx, ability))
                .into_iter().collect(),
            Vec::new(),
        ),
    };
    let is_synthetic_crew = battles_vehicles::is_synthetic_crew_ability(&kind, ability);
    let mut lowered_instructions: Vec<Operation> = Vec::with_capacity(ability.effects.len());
    let destroy_block_pair = v6 && ability.event == "creature.blocks"
        && ability.active_zone == "battlefield"
        && ability.target_schema.is_none() && ability.cost_schema.is_none()
        && ability.handlers.is_empty() && ability.modes.is_empty()
        && ability.has_capability("trigger.event.block_pair_counterpart")
        && ability.has_capability("permanent.destroy.effect")
        && ability.effects == [
            serde_json::json!({"op":"destroy","card":"$source.zone_object"}),
            serde_json::json!({"op":"destroy","card":"$event.block_counterpart"}),
        ]
        && matches!(&kind, AbilityKind::Triggered {
            event: _np_rules_native::game::artifacts::TriggerEvent::Subscription(
                _np_rules_native::game::events::Subscription {
                    timing: _np_rules_native::game::events::Timing::BlockPair { attacker: Some(_) },
                    ..
                }),
        });
    if matches!(&kind, AbilityKind::Activated {activation}
        if activation.access == ActivationAccess::BattlefieldAnyPlayer)
    {
        use _np_rules_native::game::artifacts::ActivationTiming;
        let AbilityKind::Activated { activation } = &kind else { unreachable!() };
        if !target_requirements.is_empty() || !target_groups.is_empty() || !ability.modes.is_empty() {
            return Err(LoweringError::native("public activation cannot declare targets or modes"));
        }
        match activation.timing {
            ActivationTiming::Priority if activation.cost.mana.generic > 0
                && (activations::is_public_power_double_body(&ability.effects)
                    || instructions::zone_moves::destruction_removal_sac::
                        self_prevention_suspension_price(&ctx, ability).is_some()) =>
            {
                lowered_instructions.push(instructions::lower_instruction_with_derivatives(
                    &ctx.for_instruction(0), &ability.effects[0], &[], derivatives,
                )?);
            }
            ActivationTiming::Priority if ability.effects.len() == 2 => {
                lowered_instructions.push(Operation::DestroySource);
                lowered_instructions.push(instructions::lower_instruction_with_derivatives(
                    &ctx.for_instruction(1), &ability.effects[1], &[], derivatives,
                )?);
            }
            ActivationTiming::SourceOpponentsSorcery if ability.effects ==
                [serde_json::json!({"op": "destroy", "card": "$source.zone_object"})] =>
            {
                lowered_instructions.push(Operation::DestroySource);
            }
            ActivationTiming::AnyUpkeep | ActivationTiming::ActivatorsDrawStep if ability.effects.len() == 1 => {
                lowered_instructions.push(instructions::lower_instruction_with_derivatives(
                    &ctx.for_instruction(0), &ability.effects[0], &[], derivatives,
                )?);
            }
            _ => return Err(LoweringError::native("public activation has unsupported effect instructions")),
        }
    } else if let Some(operation) = result_draws::lower(
        &ctx, ability, &kind, &target_requirements, &target_groups,
    )? {
        if !modes.is_empty() {
            return Err(LoweringError::native("draw result cannot occupy a mode"));
        }
        lowered_instructions.push(operation);
    } else if let Some(operation) = instructions::library_hand::lower_entry_clash(&ctx, ability) {
        if !target_requirements.is_empty() || !target_groups.is_empty() || !modes.is_empty() {
            return Err(LoweringError::native("Clash entry gained unrelated targets or modes"));
        }
        lowered_instructions.push(operation);
    } else if destroy_block_pair {
        lowered_instructions.push(Operation::DestroyBlockingPair);
    } else if v6 && matches!(kind, AbilityKind::Spell) && untap_and_modify_creatures(&ability.effects) {
        use _np_rules_native::game::artifacts::action_targets::{TargetCount, TargetGroupId};
        let [group] = target_groups.as_slice() else {
            return Err(LoweringError::native("untap and modify needs one shared creature group"));
        };
        if !ability.target_schema.as_ref().is_some_and(untap_and_modify_target_schema)
            || group.id != TargetGroupId(0)
            || !matches!(group.count, TargetCount::UpTo(2) | TargetCount::Range { minimum: 0 | 1, maximum: 2 })
            || !target_requirements.is_empty()
            || !["permanent.untap.effect", "resolution.target_set.ordered_results",
                "continuous.resolution.fixed_target_characteristic_set",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "resolution.effect.fixed_homogeneous_target_set", "target.revalidate_resolution"]
                .iter().all(|cap| ability.has_capability(cap))
        {
            return Err(LoweringError::native("invalid shared untap and modify target contract"));
        }
        // One announcement and one CR 608.2b legality snapshot cover both instructions.
        lowered_instructions.push(Operation::UntapAndModifyAnnouncedCreatures {
            power: 2, toughness: 2,
        });
    } else if let Some(selection) = delayed_blink {
        let (mut operations, child) = linked_exile::delayed_blink::lower(&ability.key, selection);
        if selection == _np_rules_native::game::artifacts::instruction::LinkedBlinkSubject::AnnouncedNontokenCreature {
            use _np_rules_native::game::artifacts::cost::{GiftCostSpec, GiftKind};
            if cost.as_ref() != Some(&CostSpec {
                gift: Some(GiftCostSpec { kind: GiftKind::Fish }), ..Default::default()
            }) || !matches!(kind, AbilityKind::Spell) {
                return Err(LoweringError::native("Fish Gift blink lost its authored optional price"));
            }
            let fish = tokens::lower_fixed_token(&ctx.for_instruction(0), &serde_json::json!({
                "op":"create_token","controller":"$controller","quantity":1,"name":"Fish Token",
                "characteristics":{"type_line":"Token Creature — Fish","colors":["U"],"power":"1","toughness":"1",
                    "literal_token_name_version":1}
            }))?;
            let token = tokens::register_token(derivatives, fish);
            operations.insert(0, Operation::CreatePromisedToken { token });
            pseudo_keywords.push("gift".into());
        }
        lowered_instructions = operations;
        extra_abilities.push(child);
    } else if let Some((_, subject)) = exile_cohort {
        lowered_instructions.push(Operation::LinkedExileSetup {
            lifetime: _np_rules_native::game::state::ExileLinkLifetime::ReturnOnSourceDeparture,
            subject,
        });
    } else if let Some(operations) = linked_exile::cohorts::graveyard_exchange(&ctx, ability)? {
        lowered_instructions = operations;
    } else if let Some(operations) = linked_exile::lower_immediate_subtype_draw(&ctx, ability, &target_requirements)? {
        lowered_instructions = operations;
    } else if let Some(operations) = linked_exile::lower_immediate_first_strike(&ctx, ability, &target_requirements)? {
        lowered_instructions = operations;
    } else if let Some(operations) =
        linked_exile::lower_post_return_subtype_counter(&ctx, ability, &target_requirements)?
    {
        if !target_groups.is_empty() || !ability.modes.is_empty() {
            return Err(LoweringError::native("post-return subtype counter has an unexpected target or mode group"));
        }
        lowered_instructions = operations;
    } else if let Some(operation) = instructions::zone_moves::reanimation_riders::lower_suspected_return(
        &ctx, &target_requirements, &target_groups, &kind,
    )? {
        lowered_instructions.push(operation);
    } else if v6 && matches!(kind, AbilityKind::Spell)
        && instructions::modifiers_keywords::distinct_creature_modifiers(&ability.effects)
    {
        if !target_requirements.is_empty() {
            return Err(LoweringError::native("distinct creature modifiers must retain group identities"));
        }
        lowered_instructions.extend(instructions::modifiers_keywords::lower_distinct_creature_modifiers(
            &ctx, &ability.effects, &target_groups,
        )?);
    } else if let Some(operation) =
        instructions::modifiers_keywords::lower_draw_hand_modifier(&ctx, &target_requirements, &target_groups)?
    {
        lowered_instructions.push(operation);
    } else if let Some(operation) = instructions::public_count_draw::lower(
        &ctx, &target_requirements, &target_groups,
    )? {
        lowered_instructions.push(operation);
    } else if let Some(operation) = instructions::control_stack_turns::outcome::lower_named_hand_cast_win(&ctx, ability)? {
        lowered_instructions.push(operation);
    } else if let Some((_, operations)) = triggers::cast_results::lower(ctx.schema_version, ability)? {
        lowered_instructions = operations;
    } else if !is_synthetic_crew {
        let role_control = tokens::roles::has_control_then_wicked_role(ability);
        for (index, effect) in ability.effects.iter().enumerate() {
            if role_control && matches!(index, 1 | 2) {
                continue;
            }
            let index = if role_control && index == 3 { 1 } else { index };
            if index > 0
                && linked_exile::is_paired_source_departure_return(
                    &ability.effects[index - 1],
                    effect,
                )
            {
                continue;
            }
            if let Some(pair) = &counter_pair {
                if index == 0 { lowered_instructions.push(pair.clone()); }
                continue;
            }
            let instr_ctx = ctx.for_instruction(index);
            if let Some(sequence) = instructions::library_hand::mill::lower_mill_then_graveyard_land_shrink(
                &instr_ctx, effect, &target_requirements,
            )? {
                lowered_instructions.extend(sequence);
                continue;
            }
            if let Some(sequence) = instructions::zone_moves::destruction_destroy_regen::lower_destroy_then_event_result(
                &instr_ctx, effect, &target_requirements,
            )? {
                lowered_instructions.extend(sequence);
                continue;
            }
            if let Some(sequence) = instructions::zone_moves::destruction_destroy_regen::lower_destroy_then_subtype_life(
                &instr_ctx, effect, &target_requirements,
            )? {
                lowered_instructions.extend(sequence);
                continue;
            }
            if let Some(sequence) = instructions::lower_hand_sequence(&instr_ctx, effect, &target_requirements)? {
                lowered_instructions.extend(sequence);
                continue;
            }
            if let Some(ops) = combat_restrictions::try_lower_ignore_defender_permission(
                &instr_ctx,
                effect,
                &target_requirements,
            )? {
                lowered_instructions.extend(ops);
                continue;
            }
            let op = instructions::lower_instruction_with_groups(
                &instr_ctx,
                effect,
                &target_requirements,
                &target_groups,
                derivatives,
            )?;
            lowered_instructions.push(op);
        }
        extra_abilities = delayed_trigger::collect_delayed_trigger_companions(
            &ctx,
            &ability.effects,
            &target_requirements,
            derivatives,
        )?;
    } else {
        lowered_instructions.push(Operation::AddSourceTypesUntilEndOfTurn {
            types: vec![CardType::Artifact, CardType::Creature],
        });
        if !ability.ability_id.starts_with("ability:granted:") {
            pseudo_keywords.push("crew".to_string());
        }
    }

    if v6 {
        if let AbilityKind::Triggered { event } = &kind {
            if event.soulbond_role().is_some() {
                if !target_requirements.is_empty()
                    || !target_groups.is_empty()
                    || cost.is_some()
                    || lowered_instructions.as_slice() != [Operation::SoulbondChoice]
                {
                    return Err(LoweringError::native(
                        "Soulbond entry role lacks its exact non-targeted native choice",
                    ));
                }
                pseudo_keywords.push("soulbond".to_string());
            }
            record_equip_token_trigger_keywords(
                ability,
                event,
                &target_requirements,
                cost.as_ref(),
                &lowered_instructions,
                &mut pseudo_keywords,
            )?;
            record_self_death_trigger_keywords(
                ability,
                event,
                &lowered_instructions,
                &mut pseudo_keywords,
            );
        }
    }

    if let Some(move_op) = terminal_source_move {
        lowered_instructions.push(move_op);
    }

    let mut ability_def = make_ability(
        ability.key.clone(),
        kind,
        target_requirements,
        lowered_instructions,
        cost,
        vec![],
        None,
    );
    ability_def.target_groups = target_groups;
    cast_permissions::cipher::validate_lowered_body(&ability_def.instructions)?;
    if matches!(ability_def.instructions.as_slice(), [
        Operation::PlaceSourceDepartureCounters { target: 0, death_only: true }
    ]) && let Some(schema) = ability.target_schema.as_ref()
        && schema.get("up_to").is_some()
    {
        let group = targets::lower_target_group(&ctx, schema)?;
        if !optional_departure_counter_count(group.count) {
            return Err(LoweringError::native("inconsistent optional departure-counter target"));
        }
        match (ability_def.targets.as_slice(), ability_def.target_groups.as_slice()) {
            ([requirement], []) if requirement == &group.requirement => {
                ability_def.targets.clear();
                ability_def.target_groups.push(group);
            }
            ([], [existing]) if existing == &group => {}
            _ => return Err(LoweringError::native("inconsistent optional departure-counter target")),
        }
    }
    let mut outcome = AbilityOutcome::executable(face_id, ability_def, pseudo_keywords);
    outcome.extra_abilities = extra_abilities;
    if let Some(def) = outcome.ability.as_ref() {
        record_ability_closure_tags(def, &mut outcome.keywords, &mut outcome.qualified_tags);
    }
    Ok(outcome)
}

fn optional_departure_counter_count(
    count: _np_rules_native::game::artifacts::action_targets::TargetCount,
) -> bool {
    use _np_rules_native::game::artifacts::action_targets::TargetCount;
    count == TargetCount::up_to(1) || count == TargetCount::UpTo(1)
}

#[cfg(test)]
#[test]
fn departure_counter_target_preserves_the_canonical_zero_or_one_count() {
    use _np_rules_native::game::artifacts::action_targets::TargetCount;
    let record = CardRecord::default();
    let program = CardProgram::default();
    let ctx = LoweringContext::new(&record, &program, 6);
    let mut raw = serde_json::json!({"categories":["permanent"],"zones":["battlefield"],
        "controller_relation":"you","types_any":["creature"],"up_to":1});
    let group = targets::lower_target_group(&ctx,&raw).unwrap();
    assert_eq!(group.count, TargetCount::up_to(1));
    assert!(optional_departure_counter_count(group.count));
    raw["up_to"] = serde_json::json!(2);
    assert!(!optional_departure_counter_count(targets::lower_target_group(&ctx,&raw).unwrap().count));
    assert!(!optional_departure_counter_count(TargetCount::Fixed(1)));
}

struct LoweredModes {
    modes: Vec<ModeDefinition>,
    mode_count: Option<u16>,
    min_modes: Option<u16>,
    max_modes: Option<u16>,
    allow_repeat_modes: bool,
    distinct_trigger_modes_this_turn: bool,
    cast_mode_limit: Option<_np_rules_native::game::artifacts::cost::CastModeLimitSpec>,
}

fn lower_modes(
    ctx: &LoweringContext<'_>,
    schema: &Value,
    v6: bool,
    derivatives: &mut Vec<TokenDefinition>,
    extra_abilities: &mut Vec<AbilityDefinition>,
) -> LoweringResult<LoweredModes> {
    let mut mode_schema = targets::lower_mode_schema(ctx, schema)?;
    // The producer lists the paid maximum alongside the printed base count.
    // Keep that extension only on the authenticated Entwine price.
    if v6 && mode_schema.mode_count==1 && mode_schema.min_modes==1
        && mode_schema.max_modes==2 && !mode_schema.allow_repeat_modes
        && mode_schema.cast_mode_limit.is_none() && mode_schema.branches.len()==2
        && mode_schema.branches.iter().all(|branch|
            branch.targets.is_empty() && branch.target_groups.is_empty() && branch.effects.len()==1)
        && mode_schema.branches.iter().any(|branch|
            branch.effects[0].get("additional_land_plays").and_then(Value::as_u64)==Some(2))
        && let Some(ability)=ctx.current_ability
        && ability.has_capability("land.play.additional.turn_duration")
        && ability.has_capability("casting.additional_cost.entwine_fixed_modes")
        && costs::lower_spell_cost(ctx,ability)?.is_some_and(|cost|
            cost.entwine.is_some_and(|price|price.mode_ids.iter().map(|id|id.0)
                .eq(mode_schema.branches.iter().map(|branch|branch.mode_id))))
    {
        mode_schema.max_modes=1;
    }
    let mut modes = Vec::with_capacity(mode_schema.branches.len());
    for branch in mode_schema.branches {
        let mode_id_u8 = u8::try_from(branch.mode_id)
            .map_err(|_| LoweringError::native("mode ordinal exceeds u8 range"))?;
        let mode_ctx = ctx.for_mode(mode_id_u8)?;
        let mut instrs = Vec::with_capacity(branch.effects.len());
        for (index, effect) in branch.effects.iter().enumerate() {
            if index > 0
                && linked_exile::is_paired_source_departure_return(
                    &branch.effects[index - 1],
                    effect,
                )
            {
                continue;
            }
            let op = instructions::lower_instruction_with_groups(
                &mode_ctx.for_instruction(index),
                effect,
                &branch.targets,
                &branch.target_groups,
                derivatives,
            )?;
            instrs.push(op);
        }
        extra_abilities.extend(delayed_trigger::collect_delayed_trigger_companions(
            &mode_ctx,
            &branch.effects,
            &branch.targets,
            derivatives,
        )?);
        modes.push(ModeDefinition {
            id: ModeId(branch.mode_id),
            targets: branch.targets,
            instructions: instrs,
            target_groups: branch.target_groups,
            distinct_this_turn: mode_schema.distinct_trigger_modes_this_turn,
        });
    }
    // Keep exact `mode_count` when `min == max` (omitting `min_modes`/`max_modes`)
    // so `mode_body::select_bodies_for_ability` never sees a conflicting range;
    // emit `min_modes`/`max_modes` with `mode_count: None` for variable bounds.
    let (mode_count, min_modes, max_modes, allow_repeat_modes) = if v6 {
        if mode_schema.min_modes == mode_schema.max_modes {
            (
                (mode_schema.min_modes > 1).then_some(mode_schema.min_modes),
                None,
                None,
                mode_schema.allow_repeat_modes,
            )
        } else {
            (
                None,
                Some(mode_schema.min_modes),
                Some(mode_schema.max_modes),
                mode_schema.allow_repeat_modes,
            )
        }
    } else {
        (None, None, None, false)
    };
    Ok(LoweredModes {
        modes,
        mode_count,
        min_modes,
        max_modes,
        allow_repeat_modes,
        distinct_trigger_modes_this_turn: mode_schema.distinct_trigger_modes_this_turn,
        cast_mode_limit: mode_schema.cast_mode_limit,
    })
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

fn is_station_scoped_keyword_ability(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> bool {
    if ctx.schema_version < 6
        || ability.template_id() != Some("printed-keyword-list-v1")
        || ability.active_zone != "battlefield"
        || !ability.handlers.is_empty()
        || !ability.effects.is_empty()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || !ability
            .coverage
            .iter()
            .any(|tag| tag == "cr-721-station-cards")
    {
        return false;
    }
    let mut scoped_keywords = Vec::<String>::new();
    for other in &ctx.program.abilities {
        for handler in &other.handlers {
            if handler.get("handler_id").and_then(Value::as_str)
                != Some(battles_vehicles::STATION_SYMBOLS_HANDLER_ID)
            {
                continue;
            }
            let Some(symbols) = handler.get("symbols").and_then(Value::as_array) else {
                continue;
            };
            for symbol in symbols {
                let covers_key = symbol
                    .get("semantic_keys")
                    .and_then(Value::as_array)
                    .is_some_and(|keys| {
                        keys.iter()
                            .any(|key| key.as_str() == Some(ability.key.as_str()))
                    });
                if !covers_key {
                    continue;
                }
                if let Some(kws) = symbol.get("keywords").and_then(Value::as_array) {
                    for kw in kws.iter().filter_map(Value::as_str) {
                        let norm = kw.trim().to_ascii_lowercase().replace(['-', '_'], " ");
                        if !scoped_keywords.contains(&norm) {
                            scoped_keywords.push(norm);
                        }
                    }
                }
            }
        }
    }
    if scoped_keywords.is_empty() {
        return false;
    }
    let mut saw_keyword = false;
    for tag in &ability.coverage {
        if matches!(
            tag.as_str(),
            "generated_oracle_ir"
                | "activated_ability"
                | "runtime_static_handler"
                | "current_ability_fragment_required"
                | "cr-721-station-cards"
        ) {
            continue;
        }
        let norm = tag.trim().to_ascii_lowercase().replace(['-', '_'], " ");
        if !scoped_keywords.contains(&norm) {
            return false;
        }
        saw_keyword = true;
    }
    saw_keyword
}

fn is_leveler_scoped_keyword_ability(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> bool {
    if ctx.schema_version < 6
        || ability.template_id() != Some("printed-keyword-list-v1")
        || ability.active_zone != "battlefield"
        || !ability.handlers.is_empty()
        || !ability.modes.is_empty()
        || !ability.effects.is_empty()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.destination.is_some()
        || !ability
            .coverage
            .iter()
            .any(|tag| tag == "cr-711-leveler-cards")
        || !ability
            .coverage
            .iter()
            .any(|tag| tag == "current_ability_fragment_required")
    {
        return false;
    }
    let mut scoped_keywords = Vec::<String>::new();
    for other in &ctx.program.abilities {
        if !ctx.is_current_face(other) || other.template_id() != Some("leveler-bands-v1") {
            continue;
        }
        for handler in &other.handlers {
            if handler.get("handler_id").and_then(Value::as_str)
                != Some(continuous::HANDLER_LEVELER_BANDS)
            {
                continue;
            }
            let Some(bands) = handler.get("bands").and_then(Value::as_array) else {
                continue;
            };
            for band in bands {
                let covers_key = band
                    .get("semantic_keys")
                    .and_then(Value::as_array)
                    .is_some_and(|keys| {
                        keys.iter()
                            .any(|key| key.as_str() == Some(ability.key.as_str()))
                    });
                if !covers_key {
                    continue;
                }
                if let Some(kws) = band.get("keywords").and_then(Value::as_array) {
                    for kw in kws.iter().filter_map(Value::as_str) {
                        let norm = kw.trim().to_ascii_lowercase().replace(['-', '_'], " ");
                        if !scoped_keywords.contains(&norm) {
                            scoped_keywords.push(norm);
                        }
                    }
                }
            }
        }
    }
    if scoped_keywords.is_empty() {
        return false;
    }
    let mut saw_keyword = false;
    for tag in &ability.coverage {
        if matches!(
            tag.as_str(),
            "generated_oracle_ir"
                | "activated_ability"
                | "runtime_static_handler"
                | "current_ability_fragment_required"
                | "cr-711-leveler-cards"
        ) {
            continue;
        }
        let norm = tag.trim().to_ascii_lowercase().replace(['-', '_'], " ");
        if !scoped_keywords.contains(&norm) {
            return false;
        }
        saw_keyword = true;
    }
    saw_keyword
}

fn try_lower_decayed_static_keyword(
    ability: &AbilityIR,
    v6: bool,
) -> LoweringResult<Option<Vec<Keyword>>> {
    if !v6
        || ability.handlers.len() != 1
        || ability.handlers[0]
            .get("handler_id")
            .and_then(Value::as_str)
            != Some("ability.trigger.decayed.v1")
    {
        return Ok(None);
    }
    if ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.template_id() != Some("printed-keyword-list-v1")
        || ability.active_zone != "battlefield"
        || !ability.modes.is_empty()
        || !ability.effects.is_empty()
        || ability.destination.is_some()
        || ability.capability_dependencies.len() != 1
        || ability.capability_dependencies[0] != "combat.trigger.decayed"
    {
        return Err(LoweringError::native(
            "decayed static keyword ability shell does not match printed-keyword-list-v1",
        ));
    }
    crate::lowering::continuous::printed_keywords::decayed::parse_decayed_static_handler(
        &ability.handlers[0],
    )?;
    let mut has_decayed = false;
    for tag in &ability.coverage {
        if tag == "generated_oracle_ir"
            || tag == "activated_ability"
            || tag == "runtime_static_handler"
        {
            continue;
        }
        let normalized = tag.to_ascii_lowercase().replace(['-', '_'], " ");
        if normalized == "decayed" {
            has_decayed = true;
        } else {
            return Err(LoweringError::native(format!(
                "decayed static keyword ability contains unexpected coverage tag {tag:?}"
            )));
        }
    }
    if !has_decayed {
        return Err(LoweringError::native(
            "decayed static keyword ability is missing `decayed` coverage tag",
        ));
    }
    Ok(Some(vec![Keyword::Decayed]))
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
        if tag == "generated_oracle_ir"
            || tag == "activated_ability"
            || tag == "runtime_static_handler"
        {
            continue;
        }
        let normalized = tag.to_ascii_lowercase().replace(['-', '_'], " ");
        match normalized.as_str() {
            "equip" => pseudo.push("equip".to_string()),
            "cycling" if v4 => pseudo.push("cycling".to_string()),
            _ => {
                let keyword = context::keyword_from_name(tag).ok_or_else(|| {
                    LoweringError::native(format!("unsupported compiled printed keyword {tag:?}"))
                })?;
                if keyword.is_qualified_landwalk()
                    && (!v6 || !ability.has_capability("combat.block.landwalk.qualified_type"))
                {
                    return Err(LoweringError::native("qualified landwalk requires its schema-v6 capability"));
                }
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

fn merge_keyword_evidence(dst: &mut LoweredKeywordEvidence, src: LoweredKeywordEvidence) {
    dst.has_scry |= src.has_scry;
    dst.has_surveil |= src.has_surveil;
    dst.has_mill |= src.has_mill;
    dst.has_explore |= src.has_explore;
    dst.has_parley |= src.has_parley;
    dst.has_fight |= src.has_fight;
    dst.has_regenerate |= src.has_regenerate;
    dst.has_proliferate |= src.has_proliferate;
    dst.has_time_travel |= src.has_time_travel;
    dst.has_bolster |= src.has_bolster;
    dst.has_cumulative_upkeep |= src.has_cumulative_upkeep;
    dst.has_blight |= src.has_blight;
    dst.has_adapt |= src.has_adapt;
    dst.has_modular |= src.has_modular;
    dst.has_myriad |= src.has_myriad;
    dst.has_extort |= src.has_extort;
    dst.created_token_subtypes.extend(src.created_token_subtypes);
}

fn finalize_secondary_face(
    record: &CardRecord,
    header: &ParsedHeader,
    schema_version: u16,
    mut sec_face: CardFaceDefinition,
    mut sec_out: LoweredFaceOutputs,
) -> LoweringResult<(CardFaceDefinition, BTreeSet<String>, BTreeSet<String>)> {
    let sec_header = secondary_header_view(header, &sec_face);

    if !sec_header.is_creature {
        let allowed_noncreature = if schema_version >= 6 {
            sec_out.printed_keywords.iter().copied().all(|kw| {
                is_v6_non_creature_keyword_allowed(&sec_header.card_types, &sec_header.subtypes, kw)
            })
        } else {
            schema_version >= 4
                && sec_header.card_types.contains(&CardType::Artifact)
                && sec_out.printed_keywords.len() == 1
                && sec_out.printed_keywords.contains(&Keyword::Indestructible)
        };
        if !sec_out.printed_keywords.is_empty() && !allowed_noncreature {
            return Err(LoweringError::native(
                "secondary face printed keywords on noncreature require creature or artifact indestructible",
            ));
        }
    }
    if schema_version < 4 && sec_out.printed_keywords.contains(&Keyword::Shroud) {
        return Err(LoweringError::native("shroud requires schema-v4"));
    }
    if schema_version < 6 && sec_out.printed_keywords.iter().any(|k| k.requires_v6()) {
        return Err(LoweringError::native("keyword requires schema-v6"));
    }

    if !sec_header.is_land
        && !sec_header.is_spell_form
        && !sec_out
            .abilities
            .iter()
            .any(|a| matches!(a.kind, AbilityKind::Spell))
    {
        let permanent_x_units =
            printed_mana::face_x_units(schema_version, &sec_header.complex_symbols)?;
        if permanent_x_units > 0 {
            if let Some(existing) = sec_out.implicit_spell_cost.as_mut() {
                if existing.has_kicker() || existing.x_units > 0 || !existing.addons.is_empty()
                {
                    return Err(LoweringError::native(
                        "The native price admits one fixed kicker, one repeatable addon, or one printed X",
                    ));
                }
                existing.x_units = permanent_x_units;
            } else {
                sec_out.implicit_spell_cost = Some(CostSpec {
                    objects: vec![],
                    x_units: permanent_x_units,
                    kicker: None,
                    addons: vec![],
                    payment_modifiers: vec![],
                    extended_mana: None,
                    ..Default::default()
                });
            }
        }
    }
    let expected_x = sec_header
        .complex_symbols
        .iter()
        .filter(|sym| sym.as_str() == "X")
        .count();
    if expected_x > 0
        && !sec_out
            .implicit_spell_cost
            .as_ref()
            .is_some_and(|c| usize::from(c.x_units) == expected_x)
        && !sec_out.abilities.iter().any(|ability| {
            ability
                .costs
                .as_ref()
                .is_some_and(|c| usize::from(c.x_units) == expected_x)
        })
    {
        return Err(LoweringError::native(
            "secondary face printed X lacks its exact native cost declaration",
        ));
    }

    let sec_is_aura = sec_header.subtypes.iter().any(|s| s == "aura");
    if sec_is_aura != sec_out.aura_enchant.is_some() {
        return Err(LoweringError::native(
            "secondary face Aura card requires a complete versioned Enchant declaration",
        ));
    }
    let sec_spell_count = sec_out
        .abilities
        .iter()
        .filter(|a| matches!(a.kind, AbilityKind::Spell))
        .count();
    let sec_aura_targets = sec_out
        .aura_enchant
        .as_ref()
        .map(|enchant| vec![enchant.target_requirement()]);

    if sec_out.implicit_spell_cost.is_some()
        && (sec_header.is_land || sec_header.is_spell_form || sec_spell_count > 0)
    {
        return Err(LoweringError::native(
            "secondary face authored permanent price does not bind the ordinary synthesized spell",
        ));
    }
    if sec_spell_count > 1 || (sec_header.is_spell_form && sec_spell_count != 1) {
        return Err(LoweringError::native(
            "secondary face unsupported or incomplete casting program inventory",
        ));
    }
    let castable_secondary = matches!(
        header.layout,
        CardLayout::ModalDfc | CardLayout::Split | CardLayout::Adventure
    );
    if !sec_header.is_land
        && sec_spell_count == 0
        && (castable_secondary
            || sec_out.implicit_spell_cost.is_some()
            || sec_aura_targets.is_some())
    {
        sec_out.abilities.insert(
            0,
            make_ability(
                format!("{}:spell:{}", record.oracle_id, sec_face.face_id),
                AbilityKind::Spell,
                sec_aura_targets.unwrap_or_default(),
                vec![],
                sec_out.implicit_spell_cost.take(),
                vec![],
                None,
            ),
        );
    } else if let Some(expected_targets) = sec_aura_targets {
        if let Some(spell) = sec_out
            .abilities
            .iter_mut()
            .find(|a| matches!(a.kind, AbilityKind::Spell))
        {
            if spell.targets.is_empty() {
                spell.targets = expected_targets;
            } else if spell.targets != expected_targets {
                return Err(LoweringError::native(
                    "secondary face Aura spell and Enchant declaration require identical typed targets",
                ));
            }
        }
    }

    attach_bargain_costs(
        &mut sec_out.abilities,
        sec_out.bargain,
        "secondary face ",
    )?;
    attach_casualty_costs(
        &mut sec_out.abilities,
        sec_out.casualty,
        "secondary face ",
    )?;
    attach_conspire_specs(&mut sec_out.abilities, sec_out.conspire_specs)?;
    printed_mana::retain_face_special_price(
        schema_version, &sec_header.complex_symbols, &mut sec_out.abilities,
    )?;

    if (sec_header.card_types.contains(&CardType::Planeswalker)
        || sec_header.card_types.contains(&CardType::Battle))
        && !sec_out
            .abilities
            .iter()
            .any(|ability| !matches!(ability.kind, AbilityKind::Spell))
    {
        return Err(LoweringError::native(
            "secondary face planeswalker or battle requires closed authored non-spell abilities",
        ));
    }

    let sec_saga_final_chapter =
        saga::validate_saga_definition(sec_header.is_saga, &sec_out.abilities, schema_version)?;

    for kw in sec_out.printed_keywords {
        if matches!(kw, Keyword::Cascade | Keyword::Storm) || !sec_face.keywords.contains(&kw) {
            sec_face.keywords.push(kw);
        }
    }
    sec_face.keywords.sort();
    sec_face.aura_enchant = sec_out.aura_enchant;
    sec_face.saga_final_chapter = sec_saga_final_chapter;
    if let Some(printed) = &header.secondary_variable_stats {
        (sec_face.power, sec_face.toughness) =
            transform_layouts::resolve_face_stats(printed, &sec_out.abilities)?;
    }
    sec_face.abilities = sec_out.abilities;

    Ok((
        sec_face,
        sec_out.pseudo_keywords,
        sec_out.qualified_keyword_tags,
    ))
}

#[allow(clippy::too_many_arguments)]
fn finalize_card_definition(
    record: &CardRecord,
    program: &CardProgram,
    header: &ParsedHeader,
    schema_version: u16,
    abilities: Vec<AbilityDefinition>,
    printed_keywords: Vec<Keyword>,
    pseudo_keywords: BTreeSet<String>,
    qualified_keyword_tags: BTreeSet<String>,
    aura_enchant: Option<AuraEnchant>,
    implicit_spell_cost: Option<CostSpec>,
    derivatives: &[TokenDefinition],
) -> LoweringResult<CardDefinition> {
    finalize_card_definition_with_secondary(
        record,
        program,
        header,
        schema_version,
        LoweredFaceOutputs {
            abilities,
            printed_keywords,
            pseudo_keywords,
            qualified_keyword_tags,
            aura_enchant,
            implicit_spell_cost,
            bargain: Vec::new(),
            casualty: Vec::new(),
            conspire_specs: Vec::new(),
        },
        LoweredFaceOutputs::default(),
        derivatives,
    )
}

fn attach_conspire_specs(
    abilities: &mut [AbilityDefinition],
    conspire_specs: Vec<ConspireCostSpec>,
) -> LoweringResult<()> {
    if conspire_specs.is_empty() {
        return Ok(());
    }
    let spell = abilities
        .iter_mut()
        .find(|a| matches!(a.kind, AbilityKind::Spell))
        .ok_or_else(|| {
            LoweringError::native("Conspire cost requires an owning spell ability")
        })?;
    let cost = spell.costs.get_or_insert_with(CostSpec::default);
    for spec in conspire_specs {
        spec.validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        if cost
            .conspire
            .iter()
            .any(|existing| existing.instance_id == spec.instance_id)
        {
            return Err(LoweringError::native(format!(
                "Duplicate ConspireCostSpec instance_id {:?}",
                spec.instance_id
            )));
        }
        cost.conspire.push(spec);
    }
    Ok(())
}

/// The compact keyword inventory sometimes reports only "landwalk", or no
/// keyword at all. Recover the exact printed qualification before performing
/// the ordinary comparison against the executable keyword inventory.
fn printed_qualified_landwalks(text: &str) -> impl Iterator<Item = String> + '_ {
    text.lines().filter_map(|line| {
        let heading = line.trim().split_once(" (").map_or(line.trim(), |(heading, _)| heading);
        let keyword = context::keyword_from_name(heading)?;
        (keyword.is_qualified_landwalk() && heading.eq_ignore_ascii_case(keyword.label()))
            .then(|| keyword.label().to_ascii_lowercase())
    })
}

fn finalize_card_definition_with_secondary(
    record: &CardRecord,
    program: &CardProgram,
    header: &ParsedHeader,
    schema_version: u16,
    primary_out: LoweredFaceOutputs,
    secondary_out: LoweredFaceOutputs,
    derivatives: &[TokenDefinition],
) -> LoweringResult<CardDefinition> {
    let LoweredFaceOutputs {
        mut abilities,
        mut printed_keywords,
        pseudo_keywords,
        qualified_keyword_tags,
        aura_enchant,
        mut implicit_spell_cost,
        bargain,
        casualty,
        mut conspire_specs,
    } = primary_out;
    let (mut secondary_face, sec_pseudo_keywords, sec_qualified_tags) = match header
        .secondary_face
        .clone()
    {
        Some(sec) => {
            let (finalized_sec, sec_pseudo, sec_qual) =
                finalize_secondary_face(record, header, schema_version, sec, secondary_out)?;
            (Some(finalized_sec), sec_pseudo, sec_qual)
        }
        None => (None, BTreeSet::new(), BTreeSet::new()),
    };
    let siege_defeat = schema_version == 6
        && header.layout == CardLayout::Transform
        && battles_vehicles::is_siege_battle(&header.card_types, &header.subtypes)
        && abilities.iter().any(|ability| matches!(
            &ability.kind,
            AbilityKind::Entry { rule: _np_rules_native::game::artifacts::entry::EntryRule::IntrinsicCounter {
                counter: _np_rules_native::game::artifacts::CounterKind::Defense,
                required_type: Some(_np_rules_native::game::artifacts::entry::IntrinsicCounterType::Battle),
                amount,
            }} if *amount > 0
        ))
        && secondary_face.as_ref().is_some_and(|back| {
            back.face_id != header.primary_face_id
                && back.mana_cost.is_none()
                && back.aura_enchant.is_none()
                && !back.card_types.iter().any(|kind| matches!(
                    kind, CardType::Land | CardType::Instant | CardType::Sorcery | CardType::Battle
                ))
                && !back.abilities.iter().any(|ability| matches!(ability.kind, AbilityKind::Spell))
        });
    if siege_defeat {
        use _np_rules_native::game::artifacts::ObjectPredicate;
        use _np_rules_native::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing};
        let back = secondary_face.as_mut().expect("Siege has its verified second face");
        back.abilities.insert(0, make_ability(
            format!("{}:spell:{}", record.oracle_id, back.face_id),
            AbilityKind::Spell, vec![], vec![], None, vec![], None,
        ));
        abilities.push(make_ability(
            format!("{}:trigger:{}:intrinsic-siege-defeat", record.oracle_id, header.primary_face_id),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::CounterRemoved {
                    owner_only: false,
                    subject: SubjectRelation::Source,
                    predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                    counter: Some("defense".into()),
                    last_only: true,
                    exile_source: false,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }) },
            vec![], vec![Operation::SiegeDefeatCast], None, vec![], None,
        ));
    }
    let sec_abilities_slice: &[AbilityDefinition] = secondary_face
        .as_ref()
        .map_or(&[], |sec| sec.abilities.as_slice());

    let mut expected_keywords: BTreeSet<String> = record
        .keywords
        .iter()
        .map(|k| k.to_ascii_lowercase())
        .collect();
    if header.is_saga
        || secondary_face
            .as_ref()
            .is_some_and(|sec| sec.subtypes.iter().any(|s| s == "saga"))
    {
        // Sagas carry lore counters as an intrinsic rule rather than a printed keyword flag.
        expected_keywords.remove("saga");
    }

    // The stock keyword inventory may omit a variable combat keyword whose
    // exact standalone source fully authors the dispatch and its native body.
    if schema_version == 6 && qualified_keyword_tags.contains("bushido")
        && program.abilities.iter().any(|source|
            source.resolved_face_id() == Some(header.primary_face_id.as_str())
            && source.template_id() == Some("attacking-creature-count-bushido-v1")
            && abilities.iter().any(|ability|
                ability.id == format!("{}:bushido", source.key)
                && matches!(ability.instructions.as_slice(), [Operation::ModifySourceDynamic { .. }])))
    {
        expected_keywords.insert("bushido".into());
    }
    let mut actual_keywords: BTreeSet<String> = printed_keywords
        .iter()
        .map(|k| k.label().to_ascii_lowercase())
        .collect();
    actual_keywords.extend(pseudo_keywords.iter().cloned());
    actual_keywords.extend(qualified_keyword_tags.iter().cloned());
    if siege_defeat && expected_keywords.contains("transform") {
        actual_keywords.insert("transform".into());
    }
    if let Some(ref sec) = secondary_face {
        actual_keywords.extend(sec.keywords.iter().map(|k| k.label().to_ascii_lowercase()));
        actual_keywords.extend(sec_pseudo_keywords.iter().cloned());
        actual_keywords.extend(sec_qualified_tags.iter().cloned());
    }

    // Scryfall emits the umbrella tag "landwalk" alongside specific basic *walk keywords.
    // Match `quorune/landwalk.py` and `#390`: accept "landwalk" when at least one basic
    // landwalk keyword is present in either `printed_keywords` or `actual_keywords`.
    const BASIC_LANDWALK_LABELS: &[&str] = &[
        "plainswalk",
        "islandwalk",
        "swampwalk",
        "mountainwalk",
        "forestwalk",
    ];
    if schema_version >= 6 && record.faces.is_empty() {
        expected_keywords.extend(printed_qualified_landwalks(&record.oracle_text));
    }
    if expected_keywords.contains("landwalk")
        && (printed_keywords.iter().any(|k| k.is_qualified_landwalk() || is_basic_landwalk(*k))
            || BASIC_LANDWALK_LABELS
                .iter()
                .any(|label| actual_keywords.contains(*label)))
    {
        actual_keywords.insert("landwalk".to_string());
    }

    // Reconcile non-static keyword actions only when the exact corresponding lowered
    // instruction or predefined token derivative is present.
    let mut evidence = collect_lowered_keyword_evidence(&abilities, derivatives)?;
    if !sec_abilities_slice.is_empty() {
        let sec_evidence = collect_lowered_keyword_evidence(sec_abilities_slice, derivatives)?;
        merge_keyword_evidence(&mut evidence, sec_evidence);
    }
    if expected_keywords.contains("scry") && evidence.has_scry {
        actual_keywords.insert("scry".to_string());
    }
    if expected_keywords.contains("surveil") && evidence.has_surveil {
        actual_keywords.insert("surveil".to_string());
    }
    if expected_keywords.contains("mill") && evidence.has_mill {
        actual_keywords.insert("mill".to_string());
    }
    if expected_keywords.contains("explore")
        && (evidence.has_explore || evidence.created_token_subtypes.contains("map"))
    {
        actual_keywords.insert("explore".to_string());
    }
    if expected_keywords.contains("parley") && evidence.has_parley {
        actual_keywords.insert("parley".to_string());
    }
    if expected_keywords.contains("fight") && evidence.has_fight {
        actual_keywords.insert("fight".to_string());
    }
    if expected_keywords.contains("regenerate") && evidence.has_regenerate {
        actual_keywords.insert("regenerate".to_string());
    }
    if expected_keywords.contains("proliferate") && evidence.has_proliferate {
        actual_keywords.insert("proliferate".to_string());
    }
    if expected_keywords.contains("time travel") && evidence.has_time_travel {
        actual_keywords.insert("time travel".to_string());
    }
    if expected_keywords.contains("bolster") && evidence.has_bolster {
        actual_keywords.insert("bolster".to_string());
    }
    if expected_keywords.contains("cumulative upkeep") && evidence.has_cumulative_upkeep {
        actual_keywords.insert("cumulative upkeep".to_string());
    }
    if expected_keywords.contains("blight") && evidence.has_blight {
        actual_keywords.insert("blight".to_string());
    }
    if expected_keywords.contains("adapt") && evidence.has_adapt {
        actual_keywords.insert("adapt".to_string());
    }
    if expected_keywords.contains("modular") && evidence.has_modular {
        actual_keywords.insert("modular".to_string());
    }
    if expected_keywords.contains("myriad") && evidence.has_myriad {
        actual_keywords.insert("myriad".to_string());
    }
    if expected_keywords.contains("extort") && evidence.has_extort {
        actual_keywords.insert("extort".to_string());
    }
    if expected_keywords.contains("bloodthirst")
        && abilities
            .iter()
            .chain(sec_abilities_slice.iter())
            .any(|ability| {
                matches!(
                    ability.kind,
                    AbilityKind::Entry {
                        rule:
                            _np_rules_native::game::artifacts::entry::EntryRule::Bloodthirst { .. }
                    }
                )
            })
    {
        actual_keywords.insert("bloodthirst".to_string());
    }
    if expected_keywords.contains("sunburst")
        && abilities
            .iter()
            .chain(sec_abilities_slice.iter())
            .any(|ability| {
                matches!(
                    ability.kind,
                    AbilityKind::Entry {
                        rule: _np_rules_native::game::artifacts::entry::EntryRule::Sunburst { .. }
                    }
                )
            })
    {
        actual_keywords.insert("sunburst".to_string());
    }
    if expected_keywords.contains("riot")
        && abilities
            .iter()
            .chain(sec_abilities_slice.iter())
            .any(|ability| {
                matches!(
                    ability.kind,
                    AbilityKind::Entry {
                        rule: _np_rules_native::game::artifacts::entry::EntryRule::Riot { .. }
                    }
                )
            })
    {
        actual_keywords.insert("riot".to_string());
    }
    if expected_keywords.contains("devour")
        && abilities
            .iter()
            .chain(sec_abilities_slice.iter())
            .any(|ability| {
                matches!(
                    ability.kind,
                    AbilityKind::Entry {
                        rule: _np_rules_native::game::artifacts::entry::EntryRule::Devour { .. }
                    }
                )
            })
    {
        actual_keywords.insert("devour".to_string());
    }
    if expected_keywords.contains("amplify")
        && abilities
            .iter()
            .chain(sec_abilities_slice.iter())
            .any(|ability| {
                matches!(
                    ability.kind,
                    AbilityKind::Entry {
                        rule: _np_rules_native::game::artifacts::entry::EntryRule::Amplify { .. }
                    }
                )
            })
    {
        actual_keywords.insert("amplify".to_string());
    }
    if expected_keywords.contains("firebending")
        && abilities
            .iter()
            .chain(sec_abilities_slice.iter())
            .any(|ability| {
                matches!(
                    ability.kind,
                    AbilityKind::Triggered {
                        event: TriggerEvent::SelfAttacked
                    }
                ) && ability.instructions.iter().any(|op| {
                    matches!(
                        op,
                        Operation::AddMana {
                            retain_until:
                                _np_rules_native::game::artifacts::ManaRetention::EndOfCombat,
                            ..
                        }
                    )
                })
            })
    {
        actual_keywords.insert("firebending".to_string());
    }
    if expected_keywords.contains("annihilator")
        && abilities
            .iter()
            .chain(sec_abilities_slice.iter())
            .any(|ability| {
                if !matches!(
                    ability.kind,
                    AbilityKind::Triggered {
                        event: TriggerEvent::SelfAttacked
                    }
                ) {
                    return false;
                }
                let mut found = false;
                for body in ability.all_instruction_bodies() {
                    let _ = _np_rules_native::game::artifacts::instruction_path::visit_instruction_paths(
                        body,
                        |_, operation| {
                            if matches!(
                                operation,
                                Operation::ChooseCardsApnap { selection }
                                    if selection.players
                                        == _np_rules_native::game::artifacts::RecipientRef::DeclaredAttack
                                        && selection.zone
                                            == _np_rules_native::game::artifacts::ApnapZone::Battlefield
                                        && selection.action
                                            == _np_rules_native::game::artifacts::ApnapAction::Sacrifice
                                        && selection.count > 0
                            ) {
                                found = true;
                            }
                        },
                    );
                    if found {
                        return true;
                    }
                }
                false
            })
    {
        actual_keywords.insert("annihilator".to_string());
    }
    if expected_keywords.contains("level up")
        && abilities
            .iter()
            .chain(sec_abilities_slice.iter())
            .any(|ability| {
                matches!(ability.kind, AbilityKind::Activated { .. })
                    && ability.instructions.iter().any(|op| {
                        matches!(
                            op,
                            Operation::AddSourceCounters {
                                kind: _np_rules_native::game::artifacts::CounterKind::Level,
                                count: 1,
                            }
                        )
                    })
            })
    {
        actual_keywords.insert("level up".to_string());
    }
    if expected_keywords.contains("heal")
        && expected_keywords.contains("regenerate")
        && actual_keywords.contains("regenerate")
    {
        actual_keywords.insert("heal".to_string());
    }
    if expected_keywords.contains("channel")
        && abilities
            .iter()
            .chain(sec_abilities_slice.iter())
            .any(|ability| {
                matches!(
                    &ability.kind,
                    AbilityKind::Activated { activation }
                        if activation.access == ActivationAccess::HandOwner
                )
            })
    {
        actual_keywords.insert("channel".to_string());
    }
    if expected_keywords.contains("double")
        && abilities
            .iter()
            .chain(sec_abilities_slice.iter())
            .any(|ability| {
                matches!(
                    &ability.kind,
                    AbilityKind::DamageRule {
                        rule: _np_rules_native::game::artifacts::DamageRule::Multiply {
                            factor: 2,
                            ..
                        } | _np_rules_native::game::artifacts::DamageRule::DoubleControlledChosenTypeDamage
                    }
                )
            })
    {
        actual_keywords.insert("double".to_string());
    }
    if expected_keywords.contains("triple")
        && abilities
            .iter()
            .chain(sec_abilities_slice.iter())
            .any(|ability| {
                matches!(
                    &ability.kind,
                    AbilityKind::DamageRule {
                        rule: _np_rules_native::game::artifacts::DamageRule::Multiply {
                            factor: 3,
                            ..
                        }
                    }
                )
            })
    {
        actual_keywords.insert("triple".to_string());
    }
    // Scryfall emits the umbrella tag "partner" for tagged partner variants
    // (e.g. "partner—character select", "partner—survivors"). Preserve the exact
    // CommanderPairingKind in the lowered ability while reconciling keyword closure.
    const TAGGED_PARTNER_LABELS: &[&str] = &[
        "partner—character select",
        "partner—father & son",
        "partner—friends forever",
        "partner—survivors",
    ];
    if expected_keywords.contains("partner") && !actual_keywords.contains("partner") {
        let matched_tagged = TAGGED_PARTNER_LABELS
            .iter()
            .copied()
            .find(|label| !expected_keywords.contains(*label) && actual_keywords.contains(*label));
        if let Some(label) = matched_tagged {
            actual_keywords.remove(label);
            actual_keywords.insert("partner".to_string());
        }
    }
    if expected_keywords.contains("treasure")
        && evidence.created_token_subtypes.contains("treasure")
    {
        actual_keywords.insert("treasure".to_string());
    }
    if expected_keywords.contains("food") && evidence.created_token_subtypes.contains("food") {
        actual_keywords.insert("food".to_string());
    }
    if expected_keywords.contains("investigate") && evidence.created_token_subtypes.contains("clue")
    {
        actual_keywords.insert("investigate".to_string());
    }

    if expected_keywords.contains("history teacher") && oracle_has_ability_word_label(record, "history teacher")
        && abilities.iter().any(|ability| matches!(&ability.kind, AbilityKind::QualifiedContinuous { modifier }
            if modifier.granted_abilities == [_np_rules_native::game::artifacts::continuous::GrantedAbility::SagaReadAhead]))
    {
        actual_keywords.insert("history teacher".into());
    }

    // Reconcile nonfunctional CR 207.2c ability words only when the printed oracle text
    // carries the `<word> [N] — ` ability-word label AND a corresponding ability lowered
    // (any non-spell ability, or the lowered `Spell` itself for instant/sorcery spell forms).
    let has_ability_word_host = abilities.iter().any(|ability| {
        !matches!(ability.kind, AbilityKind::Spell)
            || (header.is_spell_form && matches!(ability.kind, AbilityKind::Spell))
    }) || secondary_face.as_ref().is_some_and(|sec| {
        let sec_is_spell = sec.card_types.contains(&CardType::Instant)
            || sec.card_types.contains(&CardType::Sorcery);
        sec.abilities.iter().any(|ability| {
            !matches!(ability.kind, AbilityKind::Spell)
                || (sec_is_spell && matches!(ability.kind, AbilityKind::Spell))
        })
    });
    if has_ability_word_host {
        for &word in NONFUNCTIONAL_ABILITY_WORDS {
            if expected_keywords.contains(word) && oracle_has_ability_word_label(record, word) {
                actual_keywords.insert(word.to_string());
            }
        }
    }

    // Scryfall emits prefix-split tokens alongside hyphenated/multi-word tags:
    // "jump" with "jump-start" (excluding standalone FF "Jump"), and "seek" with "seek out"
    // (excluding standalone Alchemy "Seek").
    if expected_keywords.contains("jump")
        && expected_keywords.contains("jump-start")
        && actual_keywords.contains("jump-start")
    {
        actual_keywords.insert("jump".to_string());
    }
    if expected_keywords.contains("seek")
        && expected_keywords.contains("seek out")
        && actual_keywords.contains("seek out")
    {
        actual_keywords.insert("seek".to_string());
    }

    if schema_version >= 6 && expected_keywords.contains("haunt") {
        if crate::lowering::triggers::entry_and_zone::haunt::proves_printed_haunt(
            record, program, &header.primary_face_id, &abilities,
        ) {
            actual_keywords.insert("haunt".into());
        }
    }
    crate::lowering::triggers::entry_and_zone::death_return::reconcile_persist_undying_keywords(
        &expected_keywords,
        &abilities,
        &mut actual_keywords,
    );
    crate::lowering::continuous::printed_keywords::decayed::reconcile_phase6_keywords(
        &expected_keywords,
        &record.oracle_text,
        header.is_spell_form,
        &abilities,
        &derivatives,
        &mut actual_keywords,
    );
    if let Some(ref sec) = secondary_face {
        let sec_is_spell = sec.card_types.contains(&CardType::Instant)
            || sec.card_types.contains(&CardType::Sorcery);
        crate::lowering::triggers::entry_and_zone::death_return::reconcile_persist_undying_keywords(
            &expected_keywords,
            &sec.abilities,
            &mut actual_keywords,
        );
        crate::lowering::continuous::printed_keywords::decayed::reconcile_phase6_keywords(
            &expected_keywords,
            &record.oracle_text,
            sec_is_spell,
            &sec.abilities,
            &derivatives,
            &mut actual_keywords,
        );
    }

    instructions::library_hand::manifest::reconcile_dread_keywords(
        schema_version,
        &expected_keywords,
        &program.abilities,
        std::iter::once((header.primary_face_id.as_str(), abilities.as_slice()))
            .chain(secondary_face.iter().map(|face| (face.face_id.as_str(), face.abilities.as_slice()))),
        &mut actual_keywords,
    );
    instructions::control_stack_turns::reconcile_tempting_offer_keyword(
        record, program, schema_version, &header.primary_face_id,
        &abilities, &derivatives, &expected_keywords, &mut actual_keywords,
    );
    reconcile_power_up_learn_vanishing_keywords(
        schema_version,
        &expected_keywords,
        &program.abilities,
        &abilities,
        sec_abilities_slice,
        &mut actual_keywords,
    );
    if schema_version >= 6 {
        reconcile_reinforce_and_provoke_keywords(
            record,
            program,
            &header.primary_face_id,
            &expected_keywords,
            &abilities,
            sec_abilities_slice,
            &mut actual_keywords,
        );
        reconcile_modal_heading_keywords(
            record,
            program,
            &header.primary_face_id,
            &expected_keywords,
            &abilities,
            sec_abilities_slice,
            &mut actual_keywords,
        );
        reconcile_wave4b_keywords(
            record,
            program,
            &header.primary_face_id,
            &expected_keywords,
            &abilities,
            sec_abilities_slice,
            &mut actual_keywords,
        );
        if !conspire_specs.is_empty()
            && !header.is_land
            && abilities
                .iter()
                .any(|a| matches!(a.kind, AbilityKind::Spell))
        {
            attach_conspire_specs(&mut abilities, std::mem::take(&mut conspire_specs))?;
        }
        reconcile_wave5a_keywords(
            record,
            program,
            &header.primary_face_id,
            &expected_keywords,
            &abilities,
            sec_abilities_slice,
            derivatives,
            &mut actual_keywords,
        );
        if header.is_saga && record.layout == saga::SAGA_LAYOUT
            && expected_keywords.contains(saga::READ_AHEAD_KEYWORD)
            && program.abilities.iter().any(|ab| ab.has_capability(saga::SAGA_LORE_CAPABILITY)
                && ab.has_capability(saga::SAGA_FINAL_CHAPTER_CAPABILITY)
                && ab.handlers.iter().any(|handler|
                    handler.get("handler_id").and_then(Value::as_str) == Some(saga::READ_AHEAD_HANDLER_ID)))
        {
            saga::ensure_read_ahead_lore(&mut abilities);
            if saga::has_complete_read_ahead(&abilities) {
                actual_keywords.insert(saga::READ_AHEAD_KEYWORD.to_owned());
            }
        }
        reconcile_wave7a_keywords(
            &expected_keywords,
            &abilities,
            sec_abilities_slice,
            &mut actual_keywords,
        );
        if expected_keywords.contains("transform") && !actual_keywords.contains("transform")
            && header.layout == CardLayout::Transform
            && aura_enchant.is_some()
            && let Some(reverse) = &secondary_face
            && keyword_dispatch::vacant_reverse_attachment_transform(
                record, program, &header.primary_face_id, &abilities, reverse,
            )
        {
            actual_keywords.insert("transform".into());
        }
    }
    reconcile_printed_heading_keywords(
        record,
        program,
        &header.primary_face_id,
        &expected_keywords,
        &abilities,
        sec_abilities_slice,
        &mut actual_keywords,
    );

    if schema_version >= 6 {
        keyword_dispatch::reconcile_leveler_keywords(
            record, program, &header.primary_face_id, &abilities, &expected_keywords, &mut actual_keywords,
        );
        keyword_dispatch::reconcile(
            record,
            program,
            &header.primary_face_id,
            &header.primary_face_id,
            &abilities,
            derivatives,
            &expected_keywords,
            &mut actual_keywords,
        );
        if let Some(sec) = &secondary_face {
            keyword_dispatch::reconcile(
                record,
                program,
                &header.primary_face_id,
                &sec.face_id,
                &sec.abilities,
                derivatives,
                &expected_keywords,
                &mut actual_keywords,
            );
        }
    }

    if expected_keywords.contains("prepared") && !actual_keywords.contains("prepared")
        && let Some(inset) = &secondary_face
        && layouts_extra::preparation::has_source_result(
            &LoweringContext::new(record, program, schema_version), &header.primary_face_id, &abilities, inset,
        )
    {
        actual_keywords.insert("prepared".to_owned());
    }
    if schema_version >= 6
        && expected_keywords.contains("gift") && !actual_keywords.contains("gift")
        && keyword_dispatch::permanent_token_gift(
            record, program, &header.primary_face_id, &abilities, derivatives, implicit_spell_cost.as_ref(),
        )
    {
        actual_keywords.insert("gift".into());
    }
    if schema_version == 6 && expected_keywords.contains("discover")
        && program.abilities.iter().any(|source| {
            use _np_rules_native::game::artifacts::quantity::{AmountExpr, EffectiveStat, ObjectRead};
            source.resolved_face_id() == Some(header.primary_face_id.as_str())
                && source.event == "creature.dies.self"
                && source.has_capability("library.discover.controller")
                && matches!(source.effects.as_slice(), [effect] if effect["op"] == "offer_optional_effect"
                    && effect["player"] == "$controller"
                    && effect["effects"].as_array().is_some_and(|effects|
                        matches!(effects.as_slice(), [discover] if discover["op"] == "discover")))
                && abilities.iter().any(|ability| ability.id == source.key
                    && matches!(ability.instructions.as_slice(), [Operation::OptionalControlled { optional }]
                        if optional.actor == _np_rules_native::game::artifacts::RecipientRef::Controller
                            && matches!(optional.body.as_slice(), [Operation::Discover {
                                amount: AmountExpr::SourceStat { characteristic: EffectiveStat::Toughness,
                                    read: ObjectRead::CurrentOrDeparture },
                                tapped_treasure_difference: None,
                            }])))
        })
    {
        actual_keywords.insert("discover".into());
    }
    if actual_keywords != expected_keywords {
        return Err(LoweringError::native(format!(
            "printed keywords {:?} do not match compiled keyword closure {:?}",
            expected_keywords, actual_keywords
        )));
    }

    if !header.is_creature {
        let allowed_noncreature = if schema_version >= 6 {
            printed_keywords.iter().copied().all(|kw| {
                is_v6_non_creature_keyword_allowed(&header.card_types, &header.subtypes, kw)
                    || kw.allows_dormant_combat(&header.card_types, &abilities)
            })
        } else {
            schema_version >= 4
                && header.card_types.contains(&CardType::Artifact)
                && printed_keywords.len() == 1
                && printed_keywords.contains(&Keyword::Indestructible)
        };
        if !printed_keywords.is_empty() && !allowed_noncreature {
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
    if !header.is_land
        && !header.is_spell_form
        && !abilities
            .iter()
            .any(|a| matches!(a.kind, AbilityKind::Spell))
    {
        let permanent_x_units =
            printed_mana::face_x_units(schema_version, &header.complex_symbols)?;
        if permanent_x_units > 0 {
            if let Some(existing) = implicit_spell_cost.as_mut() {
                if existing.has_kicker() || existing.x_units > 0 || !existing.addons.is_empty()
                {
                    return Err(LoweringError::native(
                        "The native price admits one fixed kicker, one repeatable addon, or one printed X",
                    ));
                }
                existing.x_units = permanent_x_units;
            } else {
                implicit_spell_cost = Some(CostSpec {
                    objects: vec![],
                    x_units: permanent_x_units,
                    kicker: None,
                    addons: vec![],
                    payment_modifiers: vec![],
                    extended_mana: None,
                    ..Default::default()
                });
            }
        }
    }
    let expected_x = header
        .complex_symbols
        .iter()
        .filter(|sym| sym.as_str() == "X")
        .count();
    if expected_x > 0
        && !implicit_spell_cost
            .as_ref()
            .is_some_and(|c| usize::from(c.x_units) == expected_x)
        && !abilities.iter().any(|ability| {
            ability
                .costs
                .as_ref()
                .is_some_and(|c| usize::from(c.x_units) == expected_x)
        })
    {
        return Err(LoweringError::native(
            "printed X lacks its exact native cost declaration",
        ));
    }

    // CR 722: a Spacecraft's printed P/T is the value at its creature-form
    // Station threshold. Require the lowered component that owns that threshold.
    let spacecraft = schema_version >= 6
        && !header.is_creature
        && battles_vehicles::is_spacecraft_card(&header.card_types, &header.subtypes);
    let (power, toughness) = if spacecraft && (header.power.is_some() || header.toughness.is_some()) {
        lower_spacecraft_printed_stats(header, &abilities)?
    } else {
        lower_ordinary_printed_stats(header, schema_version, &abilities)?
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

    if implicit_spell_cost.is_some() && (header.is_land || header.is_spell_form || spell_count > 0)
    {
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

    attach_bargain_costs(&mut abilities, bargain, "")?;
    attach_casualty_costs(&mut abilities, casualty, "")?;
    attach_conspire_specs(&mut abilities, conspire_specs)?;
    printed_mana::retain_face_special_price(schema_version, &header.complex_symbols, &mut abilities)?;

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

    let saga_final_chapter =
        saga::validate_saga_definition(header.is_saga, &abilities, schema_version)?;

    printed_keywords.sort();

    Ok(CardDefinition {
        id: record.oracle_id.clone(),
        name: record.name.clone(),
        layout: header.layout,
        secondary_face,
        card_types: header.card_types.clone(),
        legendary: header.legendary,
        basic: header.basic,
        snow: header.snow,
        world: header.world,
        token: false,
        subtypes: header.subtypes.clone(),
        power,
        toughness,
        keywords: printed_keywords,
        colors: header.colors.clone(),
        color_identity: header.color_identity.clone(),
        mana_cost: header.mana_cost,
        aura_enchant,
        saga_final_chapter,
        abilities,
        source: CardProvenance {
            oracle_source_hash: program.oracle_source_hash.clone(),
            rulings_source_hash: program.rulings_source_hash.clone(),
            card_program_fingerprint: program.fingerprint.clone(),
            commander_legal: record.commander_legal,
        },
    })
}

fn lower_spacecraft_printed_stats(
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

fn lower_ordinary_printed_stats(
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

fn parse_star_offset(value: &str) -> Option<i32> {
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

fn is_echo_ability(ability: &AbilityDefinition) -> bool {
    matches!(
        &ability.kind,
        AbilityKind::Triggered { event }
            if event
                .subscriptions()
                .iter()
                .any(|sub| sub.timing == _np_rules_native::game::events::Timing::Echo)
    ) || ability
        .instructions
        .iter()
        .any(|op| matches!(op, Operation::Echo { .. }))
}

fn record_ability_closure_tags(
    ability: &AbilityDefinition,
    keywords: &mut Vec<Keyword>,
    qualified_tags: &mut Vec<String>,
) {
    if matches!(
        &ability.kind,
        AbilityKind::Triggered {
            event: TriggerEvent::Prowess
        }
    ) && !keywords.contains(&Keyword::Prowess)
    {
        keywords.push(Keyword::Prowess);
    }
    if matches!(ability.instructions.as_slice(), [Operation::ChooseChampionExile { .. }])
        && !qualified_tags.iter().any(|t| t == "champion")
    {
        qualified_tags.push("champion".to_owned());
    }
    if is_echo_ability(ability) && !qualified_tags.iter().any(|t| t == "echo") {
        qualified_tags.push("echo".to_owned());
    }
    if matches!(&ability.kind, AbilityKind::OverloadedSpell { .. })
        && !qualified_tags.iter().any(|t| t == "overload")
    {
        qualified_tags.push("overload".to_owned());
    }
    if matches!(&ability.kind, AbilityKind::AwakenedSpell { .. })
        && !qualified_tags.iter().any(|tag| tag == "awaken")
    {
        qualified_tags.push("awaken".to_owned());
    }
    if matches!(&ability.kind, AbilityKind::CleavedSpell { .. })
        && !qualified_tags.iter().any(|t| t == "cleave")
    {
        qualified_tags.push("cleave".to_owned());
    }
}

fn has_empty_static_shell(ability: &AbilityIR, expected_event: &str) -> bool {
    ability.event == expected_event
        && ability.active_zone == "stack"
        && ability.effects.is_empty()
        && ability.target_schema.is_none()
        && ability.cost_schema.is_none()
        && ability.event_condition.is_none()
        && ability.trigger_limit.is_none()
        && ability.destination.is_none()
        && ability.handlers.len() == 1
}

fn lower_stack_spell_cast_keyword(ability: &AbilityIR) -> Option<Keyword> {
    if !has_empty_static_shell(ability, "spell.cast") {
        return None;
    }
    let handler = ability.handlers[0].as_object()?;
    if handler.len() != 4
        || handler.get("event").and_then(Value::as_str) != Some("spell.cast")
        || handler.get("schema_version").and_then(Value::as_u64) != Some(1)
    {
        return None;
    }
    let fragment = handler.get("fragment").and_then(Value::as_object)?;
    if fragment.len() != 2
        || fragment.get("kind").and_then(Value::as_str) != Some("spell_cast_keyword_trigger")
    {
        return None;
    }
    let value = fragment.get("value").and_then(Value::as_object)?;
    if value.len() != 3
        || value.get("schema_version").and_then(Value::as_u64) != Some(1)
        || value.get("amount").and_then(Value::as_u64) != Some(1)
    {
        return None;
    }
    let handler_id = handler.get("handler_id").and_then(Value::as_str)?;
    let kind = value.get("kind").and_then(Value::as_str)?;
    match (ability.template_id(), handler_id, kind) {
        (Some("storm-stack-cast-trigger-v1"), "ability.trigger.storm.v1", "storm") => {
            Some(Keyword::Storm)
        }
        (Some("cascade-stack-cast-trigger-v1"), "ability.trigger.cascade.v1", "cascade") => {
            Some(Keyword::Cascade)
        }
        _ => None,
    }
}

fn is_split_second_stack_static(ability: &AbilityIR) -> bool {
    if !has_empty_static_shell(ability, "cast.static.rule")
        || ability.template_id() != Some("split-second-stack-static-v1")
    {
        return false;
    }
    let Some(handler) = ability.handlers[0].as_object() else {
        return false;
    };
    handler.len() == 3
        && handler.get("event").and_then(Value::as_str) == Some("cast.static.rule")
        && handler.get("handler_id").and_then(Value::as_str) == Some("rule.stack.split-second.v1")
        && handler.get("schema_version").and_then(Value::as_u64) == Some(1)
}

const ACTIVATED_ABILITY_CATALOG_HANDLER_ID: &str = "activation.catalog.pinned.v1";

/// Exact port of Python's `is_structural_activated_ability_catalog_program`.
/// Must NEVER blanket-admit catalog carriers; callers enforce the closed
/// two-branch gate (`verified_cycling_shadow` or `activations::equip_payload`).
fn is_structural_activated_ability_catalog_program(ability: &AbilityIR) -> bool {
    ability.ability_id.starts_with("ability:catalog:")
        && ability.effects.is_empty()
        && ability.handlers.len() == 1
        && ability.handlers[0]
            .get("handler_id")
            .and_then(Value::as_str)
            == Some(ACTIVATED_ABILITY_CATALOG_HANDLER_ID)
}

fn structural_catalog_error(ability: &AbilityIR) -> LoweringError {
    let is_equip_or_reconfigure = ability.handlers.iter().any(|handler| {
        handler.get("handler_id").and_then(Value::as_str)
            == Some(ACTIVATED_ABILITY_CATALOG_HANDLER_ID)
            && matches!(
                handler.get("builtin_semantic_key").and_then(Value::as_str),
                Some("builtin:equip" | "builtin:equip-planeswalker")
            )
    }) || ability.has_capability("attachment.reconfigure.fixed_mana");
    if is_equip_or_reconfigure {
        LoweringError::native(
            "structural activation catalog does not provide a closed native Equip result",
        )
    } else {
        LoweringError::native("structural activation catalog carrier has no compiled effect_nodes")
    }
}

/// Exact port of Python's `verified_cycling_shadow`: corroborates (without
/// emitting a duplicate) a structural hand catalog shell paired with a unique
/// trusted `ability.activated.cycling.v1` sibling.
fn verified_cycling_shadow(
    ctx: &LoweringContext<'_>,
    shell: &AbilityIR,
) -> LoweringResult<Option<String>> {
    if ctx.schema_version < 4
        || shell.event != "activate"
        || shell.active_zone != "hand"
        || shell.event_condition.is_some()
        || shell.trigger_limit.is_some()
        || shell.destination.is_some()
        || !shell.effects.is_empty()
        || shell.cost_schema.is_some()
        || shell.target_schema.is_some()
        || !shell.capability_dependencies.is_empty()
        || shell.handlers.len() != 1
    {
        return Ok(None);
    }
    let Some(row) = shell.handlers[0].as_object() else {
        return Ok(None);
    };
    if row.get("handler_id").and_then(Value::as_str) != Some(ACTIVATED_ABILITY_CATALOG_HANDLER_ID) {
        return Ok(None);
    }
    let Some(alias) = row.get("ability").and_then(Value::as_object) else {
        return Ok(None);
    };
    if !matches!(alias.get("builtin_semantic_key"), Some(Value::Null)) {
        return Ok(None);
    }
    let Some(alias_id) = alias.get("ability_id").and_then(Value::as_str) else {
        return Ok(None);
    };

    let mut candidates = Vec::new();
    for candidate in &ctx.program.abilities {
        if std::ptr::eq(candidate, shell) || candidate.active_zone != "hand" {
            continue;
        }
        for handler in &candidate.handlers {
            if handler.get("handler_id").and_then(Value::as_str)
                == Some(ACTIVATED_ABILITY_CATALOG_HANDLER_ID)
                && handler
                    .get("ability")
                    .and_then(|ab| ab.get("ability_id"))
                    .and_then(Value::as_str)
                    == Some(alias_id)
            {
                candidates.push((candidate, handler));
            }
        }
    }
    if candidates.len() != 1 {
        return Ok(None);
    }
    let (candidate, expected_handler) = candidates[0];
    if candidate.requires_arbiter || candidate.trust_level != "trusted" {
        return Ok(None);
    }
    let cand_ctx = ctx.for_ability(candidate)?;
    match activations::lower_activation(&cand_ctx, candidate)? {
        Some(AbilityKind::Activated { activation })
            if activation.access == ActivationAccess::CyclingHand => {}
        _ => return Ok(None),
    }

    let Some(expected_obj) = expected_handler.as_object() else {
        return Ok(None);
    };
    let Some(expected_ab) = expected_obj.get("ability").and_then(Value::as_object) else {
        return Ok(None);
    };
    let Some(price) = expected_ab.get("cost_text").and_then(Value::as_str) else {
        return Ok(None);
    };
    let shadow_price = format!("{price}, Discard this card");
    let mut carrier = expected_ab.clone();
    carrier.insert("builtin_semantic_key".to_string(), Value::Null);
    carrier.insert("cost_text".to_string(), Value::String(shadow_price.clone()));
    carrier.insert(
        "oracle_line".to_string(),
        Value::String(format!("{shadow_price}: Draw a card.")),
    );
    let mut expected_row = expected_obj.clone();
    expected_row.insert("ability".to_string(), Value::Object(carrier));
    if *row == expected_row {
        Ok(Some(candidate.key.clone()))
    } else {
        Ok(None)
    }
}

fn has_modes_key(schema: &Option<Value>) -> bool {
    schema
        .as_ref()
        .and_then(Value::as_object)
        .is_some_and(|obj| obj.contains_key("modes"))
}

fn schema_has_distinct_controllers(schema: &Value) -> bool {
    let Some(map) = schema.as_object() else {
        return false;
    };
    if map.contains_key("distinct_controllers") {
        return true;
    }
    map.get("groups")
        .and_then(Value::as_array)
        .is_some_and(|groups| {
            groups.iter().any(|group| {
                group
                    .as_object()
                    .is_some_and(|g| g.contains_key("distinct_controllers"))
            })
        })
}

fn schema_has_same_owner(schema: &Value) -> bool {
    let Some(map) = schema.as_object() else {
        return false;
    };
    if map.get("same_owner").and_then(Value::as_bool) == Some(true) {
        return true;
    }
    map.get("groups")
        .and_then(Value::as_array)
        .is_some_and(|groups| {
            groups.iter().any(|group| {
                group
                    .as_object()
                    .is_some_and(|g| g.get("same_owner").and_then(Value::as_bool) == Some(true))
            })
        })
}

fn schema_has_shared_permanent_type_pair(schema: &Value) -> bool {
    schema
        .as_object()
        .is_some_and(|map| map.contains_key("shared_permanent_type_pair"))
}

fn schema_has_activation_opponent_comparison(schema: &Value) -> bool {
    schema
        .as_object()
        .is_some_and(|map| map.contains_key("activation_opponent_comparison"))
}

fn schema_has_damage_role_groups(schema: &Value) -> bool {
    schema
        .as_object()
        .and_then(|map| map.get("groups"))
        .and_then(Value::as_array)
        .is_some_and(|groups| {
            groups.iter().any(|group| {
                group
                    .as_object()
                    .and_then(|g| g.get("id"))
                    .and_then(Value::as_str)
                    .is_some_and(|id| id.starts_with("damage_role_"))
            })
        })
}

fn is_static_descriptor_kind(kind: &AbilityKind) -> bool {
    matches!(
        kind,
        AbilityKind::Continuous { .. }
            | AbilityKind::QualifiedContinuous { .. }
            | AbilityKind::QualifiedContinuousGroup { .. }
            | AbilityKind::GraveyardContinuous { .. }
            | AbilityKind::DamageRule { .. }
            | AbilityKind::CastCost { .. }
            | AbilityKind::ActivationCost { .. }
            | AbilityKind::UnlimitedHandSize
            | AbilityKind::FixedHandSize { .. }
            | AbilityKind::ConditionalTriggerGrant { .. }
            | AbilityKind::ControlledEnchantmentAnimation
            | AbilityKind::LastLinkedCreature
            | AbilityKind::OwnedCreatureFlash
            | AbilityKind::CascadeGrant { .. }
            | AbilityKind::ConditionalFlashKeyword { .. }
            | AbilityKind::LinkedOpponentHandSize { .. }
            | AbilityKind::HandSizeAdjustment { .. }
            | AbilityKind::TriggerMultiplier { .. }
            | AbilityKind::TriggerMultiplierV2 { .. }
            | AbilityKind::TriggerProhibition { .. }
            | AbilityKind::TokenCreationReplacement { .. }
            | AbilityKind::LifeReplacement { .. }
            | AbilityKind::ClassLevelScope { .. }
            | AbilityKind::AddChosenCreatureTypeToSource
            | AbilityKind::MaxSpeedScope { .. }
            | AbilityKind::UmbraArmor
    )
}

const TARGET_COUNT_RANGE_OPS: &[&str] = &[
    "return_permanent_targets_to_owner_hand",
    "apply_source_characteristics_until_end_of_turn",
    "place_counters_on_targets",
    "put_graveyard_targets_in_library",
    "draw_each_player",
    "mill",
];

const TARGET_COUNT_RANGE_NON_TARGET_FOLLOWUP_OPS: &[&str] = &[
    "life",
    "draw",
    "search_named_library_or_graveyard",
    "scry",
    "tempt_with_the_ring",
    "create_token",
    "amass",
    "delayed_trigger",
    "mana",
];

fn effect_contains_target_ref(value: &Value) -> bool {
    match value {
        Value::String(s) => s.starts_with("$target"),
        Value::Array(items) => items.iter().any(effect_contains_target_ref),
        Value::Object(map) => map.values().any(effect_contains_target_ref),
        _ => false,
    }
}

fn schema_has_target_count_range(schema: &Value) -> bool {
    let Some(map) = schema.as_object() else {
        return false;
    };
    if map.contains_key("groups")
        || map.contains_key("modes")
        || map.contains_key("count_parameter")
        || map.contains_key("damage_allocation")
        || map.contains_key("counter_allocation")
        || map.contains_key("target_counter_allocation")
        || map.contains_key("division")
    {
        return false;
    }
    if let Some(up_to) = map.get("up_to").and_then(Value::as_u64) {
        return up_to >= 2;
    }
    map.get("min").and_then(Value::as_u64).is_some()
        && map
            .get("max")
            .and_then(Value::as_u64)
            .is_some_and(|max| max >= 1)
}

fn schema_has_up_to_one(schema: &Value) -> bool {
    let Some(map) = schema.as_object() else {
        return false;
    };
    if map.contains_key("groups")
        || map.contains_key("modes")
        || map.contains_key("count_parameter")
        || map.contains_key("damage_allocation")
        || map.contains_key("counter_allocation")
        || map.contains_key("target_counter_allocation")
        || map.contains_key("division")
    {
        return false;
    }
    map.get("up_to").and_then(Value::as_u64) == Some(1)
}

fn effects_have_single_target_up_to_modifier(effects: &[Value]) -> bool {
    effects.iter().any(|effect| {
        let Some(map) = effect.as_object() else {
            return false;
        };
        map.get("op").and_then(Value::as_str)
            == Some("apply_source_characteristics_until_end_of_turn")
            && map.get("cards").and_then(Value::as_str) == Some("$targets")
            && map.get("maximum_targets").and_then(Value::as_u64) == Some(1)
            && !map.contains_key("while_source_remains_tapped")
            && !map.contains_key("until_controller_next_turn")
            && !map.contains_key("announced_target_count")
    })
}

fn untap_and_modify_creatures(effects: &[Value]) -> bool {
    let [untap, modify] = effects else { return false };
    untap == &serde_json::json!({"op":"untap_targets","cards":"$targets","maximum_targets":2})
        && modify == &serde_json::json!({
            "op":"apply_source_characteristics_until_end_of_turn", "cards":"$targets",
            "keywords":[], "maximum_targets":2, "power":2, "toughness":2, "schema_version":6
        })
}

fn untap_and_modify_target_schema(schema: &Value) -> bool {
    schema == &serde_json::json!({
        "categories":["permanent"], "types_any":["creature"], "up_to":2, "zones":["battlefield"]
    }) || schema == &serde_json::json!({
        "categories":["permanent"], "types_any":["creature"], "min":1, "max":2, "zones":["battlefield"]
    })
}

fn tap_then_stun_group(effects: &[Value]) -> bool {
    let [tap, counters, ..] = effects else { return false };
    tap == &serde_json::json!({"op": "tap_targets", "cards": "$targets", "maximum_targets": 2})
        && counters.get("op").and_then(Value::as_str) == Some("place_counters_on_targets")
        && counters.get("cards").and_then(Value::as_str) == Some("$targets")
        && counters.get("counter").and_then(Value::as_str) == Some("stun")
        && counters.get("maximum_targets").and_then(Value::as_u64) == Some(2)
        && counters.get("schema_version").and_then(Value::as_u64) == Some(2)
        && matches!(counters.get("amount").and_then(Value::as_u64), Some(1 | 2))
}

fn ability_effects_allow_target_count_range(effects: &[Value]) -> bool {
    if effects.is_empty() {
        return false;
    }
    let mut saw_ranged_op = false;
    let effects = if tap_then_stun_group(effects) { &effects[1..] } else { effects };
    for effect in effects {
        let Some(map) = effect.as_object() else {
            return false;
        };
        let Some(op) = map.get("op").and_then(Value::as_str) else {
            return false;
        };
        if TARGET_COUNT_RANGE_OPS.contains(&op)
            && (map.get("cards").and_then(Value::as_str) == Some("$targets")
                || ((op == "draw_each_player" || op == "mill")
                    && map.get("players").and_then(Value::as_str) == Some("$targets")))
        {
            saw_ranged_op = true;
        } else if !(TARGET_COUNT_RANGE_NON_TARGET_FOLLOWUP_OPS.contains(&op)
            && !effect_contains_target_ref(effect))
        {
            return false;
        }
    }
    saw_ranged_op
}

/// A flat occurrence would require exactly one target even for X=0 or X>1.
/// Preserve a paid X as the single target group, including when an
/// independently lowered draw or token instruction follows destruction.
fn exact_x_destruction_clause(schema: &Value, effects: &[Value]) -> bool {
    let Some((destroy, rest)) = effects.split_first() else { return false };
    let amount = serde_json::json!({
        "schema_version": 1, "kind": "cast_x_effect_amount", "coefficient": 1
    });
    schema.get("count_parameter") == Some(&serde_json::json!({
        "parameter": "x", "schema_version": 1, "selection": "exact"
    })) && destroy == &serde_json::json!({
        "op": "destroy_targets", "cards": "$targets",
        "announced_target_count": true, "maximum_targets": amount
    }) && match rest {
        [] => true,
        [node] if node["op"] == "draw" => node["count"] == amount && node["player"] == "$controller",
        [node] if node["op"] == "create_token" => {
            node["quantity"] == amount && node["controller"] == "$controller"
        }
        _ => false,
    }
}

fn exact_x_destroy_groups(
    ctx: &LoweringContext<'_>,
    schema: &Value,
    effects: &[Value],
    cost: Option<&CostSpec>,
) -> LoweringResult<Vec<_np_rules_native::game::artifacts::action_targets::TargetGroup>> {
    use _np_rules_native::game::artifacts::action_targets::TargetCount;
    if ctx.schema_version < 6 || !cost.is_some_and(|cost| {
        if cost.announced_x_objects {
            cost.validate().is_ok()
        } else {
            cost.x_units > 0
        }
    })
        || !matches!(effects, [effect]
            if effect.get("op").and_then(Value::as_str) == Some("destroy_targets")
                && effect.get("announced_target_count").and_then(Value::as_bool) == Some(true)
                && effect.pointer("/maximum_targets/kind").and_then(Value::as_str)
                    == Some("cast_x_effect_amount")
                && effect.pointer("/maximum_targets/coefficient").and_then(Value::as_u64) == Some(1))
    {
        return Err(LoweringError::native("destroy targets requires one exact paid X count"));
    }
    let groups = targets::lower_target_groups(ctx, schema)?;
    if !matches!(groups.as_slice(), [group]
        if group.requirement.is_battlefield_object()
            && group.division.is_none() && group.division_spec.is_none()
            && matches!(group.count, TargetCount::AnnouncedX {
                minimum: 0, coefficient: 1, up_to: false,
            }))
    {
        return Err(LoweringError::native("destroy targets requires exactly X permanents"));
    }
    Ok(groups)
}

fn is_resolving_kind_for_target_groups(kind: &AbilityKind) -> bool {
    matches!(kind, AbilityKind::Spell | AbilityKind::Triggered { .. })
        || matches!(
            kind,
            AbilityKind::Activated { activation }
                if activation.result == _np_rules_native::game::artifacts::activation::ActivationResult::Stack
        )
}

fn should_lower_target_groups(v6: bool, kind: &AbilityKind, schema: &Value) -> bool {
    if v6 && matches!(kind, AbilityKind::Triggered { .. }) && schema.get("has_cycling_ability").is_some() {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Triggered { .. }) && schema.get("attack_limit").is_some() {
        return true;
    }
    if !v6 {
        return false;
    }
    if is_resolving_kind_for_target_groups(kind)
        && schema
            .as_object()
            .is_some_and(|map| map.contains_key("damage_allocation"))
    {
        return true;
    }
    is_resolving_kind_for_target_groups(kind)
        && (schema_has_distinct_controllers(schema)
            || schema_has_same_owner(schema)
            || schema_has_damage_role_groups(schema)
            || schema_has_shared_permanent_type_pair(schema)
            || schema_has_activation_opponent_comparison(schema))
}

fn schema_has_player_group_draw(schema: &Value, effects: &[Value]) -> bool {
    let Some(map) = schema.as_object() else {
        return false;
    };
    if !map.contains_key("groups") {
        return false;
    }
    effects.iter().any(|effect| {
        let Some(em) = effect.as_object() else {
            return false;
        };
        em.get("op").and_then(Value::as_str) == Some("draw_each_player")
            && em
                .get("players")
                .and_then(Value::as_str)
                .is_some_and(|p| p.starts_with("$target_group."))
    })
}

// One homogeneous range is announced before paying an optional resolution
// cost. Keep its cardinality on the declaration even if zero objects are chosen.
fn bounded_destruction_group(schema: &Value, effects: &[Value]) -> bool {
    if !schema_has_up_to_one(schema) && !schema_has_target_count_range(schema) {
        return false;
    }
    let Some(first) = effects.first() else { return false };
    let destroy = match first.get("op").and_then(Value::as_str) {
        Some("destroy_targets") if effects.len() == 1
            || (effects.len() == 2 && effects[1]["op"] == "create_token"
                && !effect_contains_target_ref(&effects[1])) => first,
        Some("offer_optional_mana_payment") if effects.len() == 1
            && first["player"] == "$controller" && first["cost"].is_object()
            && first.as_object().is_some_and(|m| m.len() == 4)
            && first["effects"].as_array().is_some_and(|items| items.len() == 1) =>
                &first["effects"][0],
        _ => return false,
    };
    destroy["op"] == "destroy_targets" && destroy["cards"] == "$targets"
        && destroy.as_object().is_some_and(|m| m.len() == 3)
        && (matches!(destroy["maximum_targets"].as_u64(), Some(1 | 2))
            || (effects.len() == 1 && first["op"] == "destroy_targets"
                && destroy["maximum_targets"].as_u64() == Some(3)
                && schema["up_to"].as_u64() == Some(3)))
}

#[cfg(test)]
#[test]
fn bounded_destruction_preserves_an_announced_three_creature_limit() {
    let schema = serde_json::json!({
        "categories":["permanent"],"types_any":["creature"],"up_to":3,"zones":["battlefield"]
    });
    let op = serde_json::json!({"op":"destroy_targets","cards":"$targets","maximum_targets":3});
    assert!(bounded_destruction_group(&schema, std::slice::from_ref(&op)));
    let mut wrong = op.clone();
    wrong["cards"] = serde_json::json!("$target.0");
    assert!(!bounded_destruction_group(&schema, &[wrong]));
    let mut wrong = schema.clone();
    wrong["up_to"] = serde_json::json!(4);
    assert!(!bounded_destruction_group(&wrong, &[op]));
}

fn announced_destruction_with_token_result(schema: &Value, effects: &[Value]) -> bool {
    let [destroy, token] = effects else { return false };
    *schema == serde_json::json!({
        "categories": ["permanent"],
        "count_parameter": { "parameter": "x", "schema_version": 1, "selection": "up_to" },
        "types_any": ["artifact", "enchantment"],
        "zones": ["battlefield"],
    }) && *destroy == serde_json::json!({
        "op": "destroy_targets",
        "cards": "$targets",
        "announced_target_count": true,
        "maximum_targets": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 },
    }) && token["op"] == "create_token"
        && token["controller"] == "$controller"
        && token["quantity"] == serde_json::json!({
            "kind": "cast_x_effect_amount", "coefficient": 2, "schema_version": 2,
        })
        && !effect_contains_target_ref(token)
}

fn should_lower_target_groups_for_ability(
    v6: bool,
    kind: &AbilityKind,
    schema: &Value,
    effects: &[Value],
) -> bool {
    if v6 && matches!(kind, AbilityKind::Triggered { .. })
        && instructions::control_stack_turns::outcome::uses_upkeep_monarch_mill_group(schema, effects)
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Triggered { .. })
        && (instructions::modifiers_keywords::stat_switch::uses_announced_creature_group(schema, effects)
            || instructions::modifiers_keywords::stat_changes_modifiers_pump::source_land_animation::uses_announced_land(schema, effects))
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Spell)
        && schema == &serde_json::json!({
            "categories":["player"], "count_parameter":{
                "parameter":"any_number","schema_version":2,"selection":"up_to"
            },
            "player_relation":"any","zones":["player"]
        })
        && matches!(effects, [effect] if effect["op"] == "life" && effect["players"] == "$targets")
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Spell)
        && matches!(effects, [effect] if effect.get("spell_x_each_target_version").and_then(Value::as_u64) == Some(1))
        && schema.get("groups").is_some()
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Triggered { .. })
        && instructions::zone_moves::destruction_removal_sac::optional_graveyard_controller_targets(schema, effects)
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Spell)
        && instructions::zone_moves::stack_exile::has_announced_spell_group(schema, effects)
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Spell)
        && instructions::damage_life::grouped_drain::has_drain_and_creature_clauses(schema, effects)
    {
        return true;
    }
    if v6 && is_resolving_kind_for_target_groups(kind)
        && instructions::zone_moves::bounce_bounce_multi::requires_fixed_bounce_group(schema, effects)
    {
        return true;
    }
    if v6 && is_resolving_kind_for_target_groups(kind)
        && instructions::zone_moves::bounce_bounce_multi::requires_ranged_bounce_group(schema, effects)
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Triggered { .. })
        && instructions::counters_tokens::sets::entry_tap_then_stun_max(effects).is_some_and(|count| {
            schema.get("up_to").and_then(Value::as_u64) == Some(u64::from(count))
        })
    {
        return true;
    }
    if v6 && schema.get("graveyard_from_battlefield_this_turn").and_then(Value::as_bool) == Some(true)
        && schema.get("up_to").is_some() && is_resolving_kind_for_target_groups(kind)
    {
        return true;
    }
    if v6 && is_resolving_kind_for_target_groups(kind)
        && schema.get("groups").is_some()
        && matches!(effects, [op] if op.get("op").and_then(Value::as_str) == Some("place_counters")
            && op.get("cards").is_some_and(Value::is_array))
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Activated { .. })
        && matches!(effects, [effect] if
            (effect.get("op").and_then(Value::as_str) == Some("double_counters_on_targets")
                && schema.get("up_to").and_then(Value::as_u64) == Some(2))
            || (effect.get("op").and_then(Value::as_str) == Some("move_fixed_counter")
                && effect.get("form").and_then(Value::as_str) == Some("chosen_permanent_targets")))
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Triggered { .. })
        && instructions::zone_moves::exile::uses_airbend_target_group(effects)
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Spell) && untap_and_modify_creatures(effects)
        && untap_and_modify_target_schema(schema)
    {
        return true;
    }
    if v6 && is_resolving_kind_for_target_groups(kind)
        && matches!(effects, [node] if node.get("op").and_then(Value::as_str) == Some("phase_out_permanent")
            && node.get("subject").and_then(Value::as_str) == Some("target_set")
            && node.get("schema_version").and_then(Value::as_u64) == Some(3))
        && schema.get("count_parameter") == Some(&serde_json::json!({
            "schema_version":2, "parameter":"any_number", "selection":"up_to"
        }))
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Spell)
        && schema.get("count_parameter").is_some_and(|count| {
            count.get("parameter").and_then(Value::as_str) == Some("x")
                && count.get("schema_version").and_then(Value::as_u64) == Some(1)
        })
        && effects.first().is_some_and(|op| matches!(op.get("op").and_then(Value::as_str),
            Some("return_graveyard_targets_to_owner_hand" | "damage_fixed_set")))
    {
        return true;
    }
    if v6 && is_resolving_kind_for_target_groups(kind)
        && schema.get("count_parameter") == Some(&serde_json::json!({
            "schema_version":1, "parameter":"x", "selection":"exact"
        }))
        && effects.first().is_some_and(|op| {
            matches!(op.get("op").and_then(Value::as_str), Some("tap_targets" | "untap_targets"))
                && op.get("announced_target_count").and_then(Value::as_bool) == Some(true)
        })
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Spell)
        && matches!(effects, [effect]
            if effect.get("op").and_then(Value::as_str) == Some("apply_source_characteristics_until_end_of_turn")
                && effect.get("cards").and_then(Value::as_str) == Some("$targets")
                && effect.get("color_mode").and_then(Value::as_str) == Some("set"))
        && schema.get("count_parameter") == Some(&serde_json::json!({
            "parameter": "any_number", "selection": "one_or_more", "schema_version": 3
        }))
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Spell) && schema["globally_distinct"] == true
        && instructions::modifiers_keywords::distinct_creature_modifiers(effects)
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Triggered { .. })
        && matches!(effects, [effect] if effect["op"] == "creature_power_damage"
            && effect["kind"] == "fight" && effect["source"]["kind"] == "source_attachment")
        && schema.get("groups").and_then(Value::as_array).is_some_and(|groups| {
            matches!(groups.as_slice(), [group] if group["min"] == 0 && group["max"] == 1)
        })
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Spell)
        && *schema == serde_json::json!({
            "zones":["battlefield"],"categories":["permanent"],"types_any":["creature"],"min":0,"max":2
        })
        && matches!(effects,[effect] if effect["op"] == "apply_source_characteristics_until_end_of_turn"
            && effect["schema_version"] == 25 && effect["subtype_set_result"]["scope"] == "up_to_two_creatures")
    {
        return true;
    }
    if v6 && schema_has_up_to_one(schema)
        && matches!(effects, [effect] if effect.get("op").and_then(Value::as_str)
            == Some("apply_source_characteristics_until_end_of_turn")
            && (effect.get("schema_version").and_then(Value::as_u64) == Some(16)
                || (effect.get("schema_version").and_then(Value::as_u64) == Some(6)
                    && effect.get("cards").and_then(Value::as_str) == Some("$targets")
                    && effect.get("maximum_targets").and_then(Value::as_u64) == Some(1)))
            && effect.get("until_controller_next_turn").and_then(Value::as_bool) == Some(true))
        && matches!(kind, AbilityKind::Activated { .. })
    {
        return true;
    }
    if v6 && is_resolving_kind_for_target_groups(kind)
        && matches!(effects,[effect] if effect["op"] == "destroy_targets" && effect.get("followup").is_some())
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Spell) && announced_destruction_with_token_result(schema, effects) {
        return true;
    }
    if v6 && is_resolving_kind_for_target_groups(kind) && bounded_destruction_group(schema, effects) {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Triggered { .. }) && schema_has_up_to_one(schema)
        && matches!(effects, [effect] if effect == &serde_json::json!({
            "op":"tap","card":"$target.0","controlled_source_untap_restraint_version":2
        }))
    {
        return true;
    }
    if v6 && is_resolving_kind_for_target_groups(kind) && !matches!(kind, AbilityKind::Spell)
        && schema.get("groups").and_then(Value::as_array).is_some_and(|groups| groups.len() == 1)
        && schema.get("target_counter_allocation") == Some(&serde_json::json!({
            "schema_version": 1, "total": 3
        }))
        && matches!(effects, [effect] if effect.get("op").and_then(Value::as_str)
            == Some("place_counters_on_targets") && effect.get("amount") == Some(&serde_json::json!({
                "kind": "announced_three_counter_target_allocation", "schema_version": 1
            })))
    {
        return true;
    }
    if should_lower_target_groups(v6, kind, schema)
        || (v6
            && is_resolving_kind_for_target_groups(kind)
            && (schema_has_player_group_draw(schema, effects)
                || instructions::counters_tokens::sets::nested_counter_target_group(schema, effects)))
    {
        return true;
    }
    v6 && is_resolving_kind_for_target_groups(kind)
        && (schema_has_target_count_range(schema)
            || (schema_has_up_to_one(schema)
                && effects_have_single_target_up_to_modifier(effects))
            || schema
                .as_object()
                .and_then(|map| map.get("count_parameter"))
                .and_then(Value::as_object)
                .is_some_and(|param| {
                    param.get("schema_version").and_then(Value::as_u64) == Some(2)
                        && param.get("parameter").and_then(Value::as_str) == Some("any_number")
                        && param.get("selection").and_then(Value::as_str) == Some("up_to")
                        && effects.iter().any(|effect| {
                            matches!(
                                effect.get("op").and_then(Value::as_str),
                                Some("put_graveyard_targets_in_library" | "draw_each_player" | "mill")
                            )
                        })
                }))
        && ability_effects_allow_target_count_range(effects)
}

fn should_lower_ability_modes(
    v6: bool,
    modes_empty: bool,
    kind: &AbilityKind,
    target_schema: &Option<Value>,
) -> bool {
    let is_modal_kind = matches!(kind, AbilityKind::Triggered { .. })
        || matches!(
            kind,
            AbilityKind::Activated { activation }
                if activation.result == _np_rules_native::game::artifacts::activation::ActivationResult::Stack
        );
    v6 && modes_empty && is_modal_kind && has_modes_key(target_schema)
}

fn validate_modal_ability_branch_exclusivity(
    is_triggered: bool,
    effects_empty: bool,
    has_cost: bool,
) -> LoweringResult<()> {
    if !effects_empty || (is_triggered && has_cost) {
        return Err(LoweringError::native(if is_triggered {
            "modal triggered ability requires its own complete authored branches"
        } else {
            "modal activated ability requires its own complete authored branches"
        }));
    }
    Ok(())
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
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    }
}

const EQUIP_TOKEN_TRIGGER_KEYWORDS: &[(&str, &str, &str)] = &[
    (
        "trigger.keyword.living_weapon",
        "living weapon",
        "Living weapon",
    ),
    (
        "trigger.keyword.for_mirrodin",
        "for mirrodin!",
        "For Mirrodin!",
    ),
    ("trigger.keyword.job_select", "job select", "Job select"),
];

fn record_equip_token_trigger_keywords(
    ability: &AbilityIR,
    event: &TriggerEvent,
    targets: &[TargetRequirement],
    cost: Option<&CostSpec>,
    ops: &[Operation],
    pseudo_keywords: &mut Vec<String>,
) -> LoweringResult<()> {
    if *event != TriggerEvent::SelfEnteredBattlefield {
        return Ok(());
    }
    for &(capability, coverage, label) in EQUIP_TOKEN_TRIGGER_KEYWORDS {
        if ability.has_coverage(coverage) || ability.has_capability(capability) {
            if !targets.is_empty()
                || cost.is_some()
                || !matches!(ops, [Operation::CreateTokenThenAttachSource { .. }])
            {
                return Err(LoweringError::native(format!(
                    "{label} needs the exact self-entry creation and attachment"
                )));
            }
            if !pseudo_keywords.iter().any(|tag| tag == coverage) {
                pseudo_keywords.push(coverage.to_string());
            }
        }
    }
    Ok(())
}

fn is_self_put_into_graveyard_trigger(event: &TriggerEvent) -> bool {
    matches!(
        event,
        TriggerEvent::Subscription(_np_rules_native::game::events::Subscription {
            source: _np_rules_native::game::events::SourceRoster::Battlefield,
            timing: _np_rules_native::game::events::Timing::Zone {
                transition: _np_rules_native::game::events::ZoneTiming::PutIntoGraveyard,
                subject: _np_rules_native::game::events::SubjectRelation::Source,
                ..
            },
            ..
        })
    )
}

fn record_self_death_trigger_keywords(
    ability: &AbilityIR,
    event: &TriggerEvent,
    ops: &[Operation],
    pseudo_keywords: &mut Vec<String>,
) {
    if !is_self_put_into_graveyard_trigger(event) || ops.is_empty() {
        return;
    }
    if ability.has_capability("trigger.keyword.afterlife.fixed")
        && ops.iter().any(|op| op.token_definition().is_some())
        && !pseudo_keywords.iter().any(|tag| tag == "afterlife")
    {
        pseudo_keywords.push("afterlife".to_string());
    }
    if ability.has_capability("trigger.keyword.soulshift.fixed")
        && !pseudo_keywords.iter().any(|tag| tag == "soulshift")
    {
        pseudo_keywords.push("soulshift".to_string());
    }
}

fn cast_permission_keyword_for_ability(
    ability: &AbilityIR,
    permission: &CastPermission,
) -> Option<&'static str> {
    if permission.cast_method() == Some(_np_rules_native::game::artifacts::CastMethod::WebSlinging)
        && ability.handlers.len() == 1
        && ability.handlers[0].get("lifecycle")
            .and_then(|spec| spec.get("kind"))
            .and_then(Value::as_str) == Some("web-slinging")
    {
        return Some("web-slinging");
    }
    if matches!(
        permission,
        CastPermission::AlternateCostWithObjectCost { .. }
    ) && ability.handlers.len() == 1
        && matches!(
            ability.handlers[0]
                .get("handler_id")
                .and_then(Value::as_str),
            Some(
                "casting.flashback.fixed-creature-sacrifice.v1"
                    | "casting.flashback.fixed-tap-creatures.v1"
            )
        )
    {
        return Some("flashback");
    }
    cast_permission_keyword(permission)
}

fn cast_permission_keyword(permission: &CastPermission) -> Option<&'static str> {
    match permission {
        CastPermission::PrintedFlash => Some("flash"),
        CastPermission::Flashback { .. } | CastPermission::CommanderFlashback { .. } => Some("flashback"),
        CastPermission::Escape { .. } => Some("escape"),
        CastPermission::Evoke { .. } | CastPermission::EvokeHandExile { .. } => Some("evoke"),
        CastPermission::Bestow { .. } => Some("bestow"),
        CastPermission::Madness { .. } => Some("madness"),
        CastPermission::Spectacle { .. } => Some("spectacle"),
        CastPermission::Foretell { .. } => Some("foretell"),
        CastPermission::Plot { .. } => Some("plot"),
        CastPermission::Warp { .. } => Some("warp"),
        CastPermission::Sneak { .. } => Some("sneak"),
        CastPermission::Suspend { .. } => Some("suspend"),
        CastPermission::Miracle { .. } => Some("miracle"),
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
        CastPermission::Prototype { .. } => Some("prototype"),
        CastPermission::Mutate { .. } => Some("mutate"),
        CastPermission::BeamMeUp { .. } => Some("beam me up"),
        CastPermission::Harmonize { .. } => Some("harmonize"),
        CastPermission::Offering { .. } => Some("offering"),
        CastPermission::Disturb { .. } => Some("disturb"),
        CastPermission::AlternativeFixedMana {
            condition: _np_rules_native::game::artifacts::cast_permissions::AlternativeCastCondition::ControllerCastAnotherSpell,
            ..
        } => Some("surge"),
        CastPermission::AlternativeFixedMana {
            condition: _np_rules_native::game::artifacts::cast_permissions::AlternativeCastCondition::Freerunning,
            ..
        } => Some("freerunning"),
        CastPermission::AlternativeFixedMana {
            condition: _np_rules_native::game::artifacts::cast_permissions::AlternativeCastCondition::ProwlRogue,
            ..
        } => Some("prowl"),
        CastPermission::FlashWithCondition { .. }
        | CastPermission::CannotBeCountered
        | CastPermission::PlayFromTopOfLibrary { .. }
        | CastPermission::CastFromExile { .. }
        | CastPermission::AlternativeFixedMana { .. }
        | CastPermission::AlternativeFixedPayment { .. }
        | CastPermission::AlternateCostWithObjectCost { .. }
        | CastPermission::FlashIf { .. }
        | CastPermission::GraveyardIf { .. }
        | CastPermission::GraveyardAfterDifferentNameDeath
        | CastPermission::GraveyardDiscard { .. }
        | CastPermission::GraveyardPaid { .. }
        | CastPermission::PrintedPublicZones { .. }
        | CastPermission::RestrictedWindow { .. }
        | CastPermission::Impending { .. }
        | CastPermission::SourceOnceOwnTurn { .. }
        | CastPermission::BattlefieldAltCostGrant { .. }
        | CastPermission::ClassicFlashCleanup
        | CastPermission::ManaSurchargeFlash { .. }
        | CastPermission::TapPermanentsFlash { .. }
        | CastPermission::CommanderTargetFlash => None,
    }
}

const NONFUNCTIONAL_ABILITY_WORDS: &[&str] = &[
    "landfall",
    "threshold",
    "metalcraft",
    "battalion",
    "alliance",
    "constellation",
    "enrage",
    "inspired",
    "descend",
    "cohort",
    "delirium",
    "ferocious",
    "seek out",
    "bloodrush",
    "chroma",
    "corrupted",
    "domain",
    "fateful hour",
    "hellbent",
    "infusion",
    "magecraft",
    "spell mastery",
    "undergrowth",
    "vivid",
    "raid",
    "morbid",
    "revolt",
    "flurry",
    "disappear",
    "converge",
    "celebration",
    "eerie",
    "addendum",
    "coven",
    "adamant",
    "renew",
    "fathomless descent",
];

fn is_basic_landwalk(keyword: Keyword) -> bool {
    matches!(
        keyword,
        Keyword::Plainswalk
            | Keyword::Islandwalk
            | Keyword::Swampwalk
            | Keyword::Mountainwalk
            | Keyword::Forestwalk
    )
}

/// Parity mirror of `artifacts::validation::is_v6_non_creature_keyword_allowed`.
/// Kept wildcard-safe so new keywords default to rejected on non-creatures.
fn is_v6_non_creature_keyword_allowed(
    card_types: &[CardType],
    subtypes: &[String],
    keyword: Keyword,
) -> bool {
    let instant_or_sorcery =
        card_types.contains(&CardType::Instant) || card_types.contains(&CardType::Sorcery);
    let vehicle =
        card_types.contains(&CardType::Artifact) && subtypes.iter().any(|s| s == "vehicle");
    match keyword {
        Keyword::Flash
        | Keyword::SplitSecond
        | Keyword::Cascade
        | Keyword::Storm
        | Keyword::Rebound
        | Keyword::Changeling
        | Keyword::Devoid
        | Keyword::Extort
        | Keyword::Prowess
        | Keyword::Convoke
        | Keyword::Delve
        | Keyword::Protection
        | Keyword::Ward
        | Keyword::Hexproof
        | Keyword::Shroud
        | Keyword::Indestructible
        | Keyword::Phasing
        | Keyword::Banding
        | Keyword::Modular
        | Keyword::Sunburst
        | Keyword::Persist
        | Keyword::Undying => true,
        // CR 702.80a: spells may have wither (e.g. Puncture Blast).
        // CR 301.7b: non-creature Artifact Vehicles may carry combat keywords and wither.
        Keyword::Wither if instant_or_sorcery => true,
        other if vehicle => battles_vehicles::is_v6_vehicle_keyword_allowed(other),
        _ => false,
    }
}

#[derive(Default)]
struct LoweredKeywordEvidence {
    has_scry: bool,
    has_surveil: bool,
    has_mill: bool,
    has_explore: bool,
    has_parley: bool,
    has_fight: bool,
    has_regenerate: bool,
    has_proliferate: bool,
    has_time_travel: bool,
    has_bolster: bool,
    has_cumulative_upkeep: bool,
    has_blight: bool,
    has_adapt: bool,
    has_modular: bool,
    has_myriad: bool,
    has_extort: bool,
    created_token_subtypes: BTreeSet<String>,
}

fn collect_lowered_keyword_evidence(
    abilities: &[AbilityDefinition],
    derivatives: &[TokenDefinition],
) -> LoweringResult<LoweredKeywordEvidence> {
    let mut evidence = LoweredKeywordEvidence::default();
    for ability in abilities {
        for body in ability.all_instruction_bodies() {
            _np_rules_native::game::artifacts::instruction_path::visit_instruction_paths(
                body,
                |_, operation| {
                    match operation {
                        Operation::Library {
                            instruction: LibraryInstruction::Scry { count },
                        } if *count > 0 => evidence.has_scry = true,
                        Operation::Library {
                            instruction: LibraryInstruction::ScryAmount { .. },
                        } => evidence.has_scry = true,
                        Operation::ReanimateWithFollowup { followup, .. }
                            if followup.indestructible_own_turn_scry =>
                        {
                            evidence.has_scry = true;
                        }
                        Operation::Library {
                            instruction: LibraryInstruction::Surveil { count },
                        } if *count > 0 => evidence.has_surveil = true,
                        Operation::Library {
                            instruction: LibraryInstruction::SurveilAmount { .. },
                        } => evidence.has_surveil = true,
                        Operation::Library {
                            instruction: LibraryInstruction::Mill { count, .. },
                        } if *count > 0 => evidence.has_mill = true,
                        Operation::Library {
                            instruction: LibraryInstruction::MillEnchantedPlayerByTurnGraveyardArrivals,
                        } => evidence.has_mill = true,
                        Operation::Explore
                        | Operation::Library {
                            instruction: LibraryInstruction::Explore { .. } | LibraryInstruction::ExploreEntrant,
                        } => evidence.has_explore = true,
                        Operation::Library { instruction: LibraryInstruction::Parley { .. } } =>
                            evidence.has_parley = true,
                        Operation::CreaturePowerDamage {
                            mode: _np_rules_native::game::combat::creature_damage::CreatureDamageMode::Fight,
                            ..
                        }
                        | Operation::CreateTokenFightOpponents { .. }
                        | Operation::FightWithEnchantedCreature { .. } => {
                            evidence.has_fight = true;
                        }
                        Operation::Regenerate { .. }
                        | Operation::RegenerateSource
                        | Operation::RegenerateSourceAttachment { .. } => {
                            evidence.has_regenerate = true;
                        }
                        Operation::ChooseCreatureType {
                            effect:
                                _np_rules_native::game::artifacts::instruction::CreatureTypeChoiceEffect::Result {
                                    kind:
                                        _np_rules_native::game::artifacts::instruction::ChosenCreatureTypeResult::ControlledCreatureTreasure,
                                    ..
                                },
                            ..
                        } => {
                            evidence
                                .created_token_subtypes
                                .insert("treasure".to_string());
                        }
                        Operation::Proliferate | Operation::ProliferateForCreatureArrivals => evidence.has_proliferate = true,
                        Operation::TimeTravel => evidence.has_time_travel = true,
                        Operation::Bolster { .. }
                        | Operation::BolsterArtifactTokenNames
                        | Operation::BolsterTappedCreatures => evidence.has_bolster = true,
                        Operation::CumulativeUpkeep { .. } | Operation::CumulativeUpkeepLife { .. }
                            | Operation::CumulativeUpkeepAddMana { .. }
                            | Operation::CumulativeUpkeepHybrid { .. }
                            | Operation::CumulativeUpkeepUnits { .. }
                            | Operation::CumulativeUpkeepObjects { .. } => {
                            evidence.has_cumulative_upkeep = true;
                        }
                        Operation::OfferOptionalPayment {
                            cost: _np_rules_native::game::artifacts::instruction::OptionalPaymentCost::Blight { .. },
                            ..
                        } => evidence.has_blight = true,
                        Operation::ChooseCardsApnap { selection }
                            if *selection == _np_rules_native::game::artifacts::ApnapSelection::controller_blight_one() =>
                        {
                            evidence.has_blight = true;
                        }
                        Operation::Conditional {
                            condition:
                                _np_rules_native::game::artifacts::instruction_path::EffectCondition::PublicCondition(
                                    _np_rules_native::game::artifacts::quantity::PublicCondition::SourceCounterAtLeast {
                                        counter: _np_rules_native::game::artifacts::CounterKind::PlusOnePlusOne,
                                        minimum: 1,
                                    },
                                ),
                            then_body,
                            else_body,
                        } if then_body.is_empty()
                            && matches!(
                                else_body.as_slice(),
                                [Operation::AddSourceCounters {
                                    kind: _np_rules_native::game::artifacts::CounterKind::PlusOnePlusOne,
                                    count,
                                }] if *count > 0
                            ) =>
                        {
                            evidence.has_adapt = true;
                        }
                        Operation::OfferModularCounterTransfer { .. } => {
                            evidence.has_modular = true;
                        }
                        Operation::ChooseMyriadTokenDestinations => {
                            evidence.has_myriad = true;
                        }
                        Operation::Extort => {
                            evidence.has_extort = true;
                        }
                        _ => {}
                    }
                    if let Some(token_id) = operation.token_definition() {
                        if let Some(token) = derivatives.iter().find(|d| d.id == *token_id) {
                            for subtype in &token.subtypes {
                                evidence
                                    .created_token_subtypes
                                    .insert(subtype.to_ascii_lowercase());
                            }
                        }
                    }
                },
            )
            .map_err(LoweringError::native)?;
        }
    }
    Ok(evidence)
}

fn oracle_has_ability_word_label(record: &CardRecord, word: &str) -> bool {
    record.oracle_text.lines().any(|line| {
        let trimmed = line.trim_start();
        let Some(rest) = trimmed
            .get(..word.len())
            .filter(|prefix| prefix.eq_ignore_ascii_case(word))
            .and_then(|_| trimmed.get(word.len()..))
        else {
            return false;
        };
        if !rest.starts_with(|c: char| c.is_ascii_whitespace()) {
            return false;
        }
        let mut after = rest.trim_start_matches(|c: char| c.is_ascii_whitespace());
        // Allow optional numeric parameter (e.g., "Descend 4 — ...").
        if let Some(after_digits) = after.strip_prefix(|c: char| c.is_ascii_digit()) {
            let stripped = after_digits.trim_start_matches(|c: char| c.is_ascii_digit());
            if stripped.starts_with(|c: char| c.is_ascii_whitespace()) {
                after = stripped.trim_start_matches(|c: char| c.is_ascii_whitespace());
            } else {
                return false;
            }
        }
        let Some(body) = after
            .strip_prefix('\u{2014}')
            .or_else(|| after.strip_prefix('-'))
        else {
            return false;
        };
        body.starts_with(|c: char| c.is_ascii_whitespace()) && !body.trim().is_empty()
    })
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

fn parse_partner_with_handler(ability: &AbilityIR, card_name: &str) -> LoweringResult<String> {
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
    if fragment.len() != 2 || fragment.get("kind").and_then(Value::as_str) != Some("partner_with") {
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
    if header.is_spell_form {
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
            if !header.legendary {
                return Err(LoweringError::native(
                    "commander permission requires a legendary non-spell source",
                ));
            }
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
            // Battlebond Partner with (CR 702.124j) appears on non-legendary creatures.
            if pairing != CommanderPairingKind::PartnerWith && !header.legendary {
                return Err(LoweringError::native(
                    "commander permission requires a legendary non-spell source",
                ));
            }
            let partner_name = if pairing == CommanderPairingKind::PartnerWith {
                Some(parse_partner_with_handler(ability, &ctx.record.name)?)
            } else if !ability.handlers.is_empty() {
                return Err(LoweringError::native(
                    "non-partner-with commander pairing cannot carry handlers",
                ));
            } else {
                None
            };
            if pairing == CommanderPairingKind::PartnerWith && !header.legendary {
                // Non-legendary Battlebond Partner with (CR 702.124j) grants no commander
                // pairing eligibility (CR 903.3); keep the keyword tag only.
                return Ok(AbilityOutcome::keyword_only(
                    face_id,
                    vec![],
                    vec![tag.to_string()],
                ));
            }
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

/// Double-locked keyword closure reconciliation for the 48 Gate 1 newly exposed
/// keywords: Power-up (21), Learn (16), and Vanishing (11).
///
/// Never matches by printed name, dash punctuation, or an unrelated lowered ability.
/// None of these belong in `enum Keyword` or `is_v6_non_creature_keyword_allowed`;
/// they stay strictly in the `actual_keywords: BTreeSet<String>` closure.
/// Prepared (28 unchanged cards) is intentionally NOT reconciled here until runtime
/// Prepared tracking exists.
fn reconcile_power_up_learn_vanishing_keywords(
    schema_version: u16,
    expected_keywords: &BTreeSet<String>,
    source_abilities: &[AbilityIR],
    primary_abilities: &[AbilityDefinition],
    secondary_abilities: &[AbilityDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    use _np_rules_native::game::artifacts::activation_requirements::ActivationUseLimit;
    use _np_rules_native::game::artifacts::entry::EntryRule;
    use _np_rules_native::game::artifacts::instruction::{CounterKind, OptionalPaymentCost};
    use _np_rules_native::game::artifacts::instruction_path::visit_instruction_paths;
    use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
    use _np_rules_native::game::artifacts::recipient::RecipientRef;
    use _np_rules_native::game::artifacts::trigger::{PlayerRelation, TriggerEvent};
    use _np_rules_native::game::events::{
        InterveningCondition, StepPlayer, SubjectRelation, Timing,
    };
    use _np_rules_native::game::scheduler::Step;

    let ability_has_op = |ability: &AbilityDefinition, pred: &dyn Fn(&Operation) -> bool| -> bool {
        let mut found = false;
        for body in ability.all_instruction_bodies() {
            let _ = visit_instruction_paths(body, |_, op| {
                if pred(op) {
                    found = true;
                }
            });
            if found {
                return true;
            }
        }
        false
    };

    // 1. Power-up: schema v6+ battlefield controller activation with PowerUpOnce limit.
    if schema_version >= 6 && expected_keywords.contains("power-up") {
        let has_power_up = primary_abilities
            .iter()
            .chain(secondary_abilities.iter())
            .any(|ability| {
                matches!(
                    &ability.kind,
                    AbilityKind::Activated { activation }
                        if activation.access == ActivationAccess::BattlefieldController
                            && (activation.requirements.limit
                                == Some(ActivationUseLimit::PowerUpOnce)
                                || activation
                                    .requirements
                                    .extra_limits
                                    .contains(&ActivationUseLimit::PowerUpOnce))
                )
            });
        if has_power_up {
            actual_keywords.insert("power-up".to_string());
        }
    }

    // 2. Learn: double-locked on BOTH exact compiled OfferOptionalPayment AST shape
    //    AND matching source AbilityIR (same ability_id + action="learn" +
    //    rules_scope="commander" + schema_version=5) so the 24 non-Learn rummage cards
    //    (e.g., Keldon Raider) can never falsely reconcile "learn".
    if expected_keywords.contains("learn") {
        let expected_learn_predicate = ObjectPredicate {
            zones: vec![Zone::Hand],
            ..ObjectPredicate::default()
        };
        let is_learn_source_effect = |effect: &Value| {
            effect.get("op").and_then(Value::as_str) == Some("offer_optional_mana_payment")
                && effect.get("action").and_then(Value::as_str) == Some("learn")
                && effect.get("player").and_then(Value::as_str) == Some("$controller")
                && effect.get("rules_scope").and_then(Value::as_str) == Some("commander")
                && effect.get("schema_version").and_then(Value::as_u64) == Some(5)
        };
        let learn_source_ability_ids: BTreeSet<&str> = source_abilities
            .iter()
            .filter(|src| src.effects.iter().any(is_learn_source_effect))
            .map(|src| {
                if src.key.is_empty() {
                    src.ability_id.as_str()
                } else {
                    src.key.as_str()
                }
            })
            .collect();
        let has_learn = primary_abilities
            .iter()
            .chain(secondary_abilities.iter())
            .any(|ability| {
                learn_source_ability_ids.contains(ability.id.as_str())
                    && ability_has_op(ability, &|op| {
                        matches!(
                            op,
                            Operation::OfferOptionalPayment {
                                payer: RecipientRef::Controller,
                                cost: OptionalPaymentCost::Discard {
                                    predicate,
                                    amount: 1,
                                },
                                then_body,
                                else_body,
                                mandatory: false,
                            } if predicate == &expected_learn_predicate
                                && then_body.as_slice() == [Operation::Draw { amount: 1 }]
                                && else_body.is_empty()
                        )
                    })
            });
        if has_learn {
            actual_keywords.insert("learn".to_string());
        }
    }

    // 3. Vanishing (CR 702.63a): all 3 legs must be present on the SAME face:
    //    (a) EntryRule::Counters { counter: Time, amount > 0 }
    //    (b) Upkeep controller trigger with SourceCounterAtLeast("time", 1)
    //        removing 1 Time counter from self
    //    (c) CounterRemoved(Source, "time", last_only: true) sacrificing self
    if expected_keywords.contains("vanishing") {
        let face_has_vanishing = |abilities: &[AbilityDefinition]| -> bool {
            let has_entry = abilities.iter().any(|ability| {
                matches!(
                    &ability.kind,
                    AbilityKind::Entry {
                        rule: EntryRule::Counters {
                            counter: CounterKind::Time,
                            amount,
                        }
                    } if *amount > 0
                )
            });
            let has_upkeep = abilities.iter().any(|ability| {
                let timing_ok = matches!(
                    &ability.kind,
                    AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(sub),
                    } if matches!(
                        &sub.timing,
                        Timing::Step {
                            step: Step::Upkeep,
                            player: StepPlayer::Controller(PlayerRelation::Controller),
                            ..
                        }
                    ) && sub.intervening
                        == Some(InterveningCondition::SourceCounterAtLeast {
                            counter: "time".to_string(),
                            minimum: 1,
                        })
                );
                timing_ok
                    && matches!(
                        ability.instructions.as_slice(),
                        [Operation::RemoveCounters {
                            target: None,
                            kind: CounterKind::Time,
                            count: 1,
                        }]
                    )
            });
            let has_sacrifice = abilities.iter().any(|ability| {
                let timing_ok = matches!(
                    &ability.kind,
                    AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(sub),
                    } if matches!(
                        &sub.timing,
                        Timing::CounterRemoved {
                            subject: SubjectRelation::Source,
                            counter: Some(counter),
                            last_only: true,
                            ..
                        } if counter == "time"
                    )
                );
                timing_ok
                    && matches!(ability.instructions.as_slice(), [Operation::SacrificeSource])
            });
            has_entry && has_upkeep && has_sacrifice
        };
        if face_has_vanishing(primary_abilities) || face_has_vanishing(secondary_abilities) {
            actual_keywords.insert("vanishing".to_string());
        }
    }

    // 4. Fading (CR 702.32a): double-locked on the SAME face AND matching source AbilityIR:
    //    (a) EntryRule::Counters { counter: Fade, amount > 0 }
    //    (b) Upkeep controller trigger (intervening: None) whose body is mandatory
    //        OfferOptionalPayment removing 1 Fade counter from source with empty
    //        then_body and [SacrificeSource] else_body, matching source AbilityIR
    //        with op="fixed_self_counter_keyword_action", action="fading", amount=1, source="$source".
    if expected_keywords.contains("fading") {
        let is_fading_source_effect = |effect: &Value| {
            effect.get("op").and_then(Value::as_str)
                == Some("fixed_self_counter_keyword_action")
                && effect.get("action").and_then(Value::as_str) == Some("fading")
                && effect.get("amount").and_then(Value::as_u64) == Some(1)
                && effect.get("source").and_then(Value::as_str) == Some("$source")
        };
        let fading_source_ability_ids: BTreeSet<&str> = source_abilities
            .iter()
            .filter(|src| src.effects.iter().any(is_fading_source_effect))
            .map(|src| {
                if src.key.is_empty() {
                    src.ability_id.as_str()
                } else {
                    src.key.as_str()
                }
            })
            .collect();
        let face_has_fading = |abilities: &[AbilityDefinition]| -> bool {
            let has_entry = abilities.iter().any(|ability| {
                matches!(
                    &ability.kind,
                    AbilityKind::Entry {
                        rule: EntryRule::Counters {
                            counter: CounterKind::Fade,
                            amount,
                        }
                    } if *amount > 0
                )
            });
            let has_upkeep = abilities.iter().any(|ability| {
                if !fading_source_ability_ids.contains(ability.id.as_str()) {
                    return false;
                }
                let timing_ok = matches!(
                    &ability.kind,
                    AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(sub),
                    } if matches!(
                        &sub.timing,
                        Timing::Step {
                            step: Step::Upkeep,
                            player: StepPlayer::Controller(PlayerRelation::Controller),
                            ..
                        }
                    ) && sub.intervening.is_none()
                );
                timing_ok
                    && matches!(
                        ability.instructions.as_slice(),
                        [Operation::OfferOptionalPayment {
                            payer: RecipientRef::Controller,
                            cost: OptionalPaymentCost::RemoveSourceCounter {
                                counter: CounterKind::Fade,
                                amount: 1,
                            },
                            then_body,
                            else_body,
                            mandatory: true,
                        }] if then_body.is_empty()
                            && else_body.as_slice() == [Operation::SacrificeSource]
                    )
            });
            has_entry && has_upkeep
        };
        if face_has_fading(primary_abilities) || face_has_fading(secondary_abilities) {
            actual_keywords.insert("fading".to_string());
        }
    }

    // 5. Support (CR 701.37): double-locked on matching source AbilityIR + exact
    //    Operation::AddCountersToTargets shape (distinguished from generic multi-target
    //    +1/+1 counter spells via support_source_context + up_to + Fixed(1)).
    if expected_keywords.contains("support") {
        use _np_rules_native::game::artifacts::instruction::{
            MultiTargetCounterAmount, SupportSourceContext,
        };
        let support_source_ids: Vec<(&str, SupportSourceContext)> = source_abilities
            .iter()
            .filter(|src| {
                src.capability_dependencies
                    .iter()
                    .any(|c| c == "counter.producer.support")
            })
            .filter_map(|src| {
                let ctx_str = src
                    .target_schema
                    .as_ref()
                    .and_then(Value::as_object)
                    .and_then(|o| o.get("support_source_context"))
                    .and_then(Value::as_str)?;
                let ctx_kind = match ctx_str {
                    "permanent" => SupportSourceContext::Permanent,
                    "spell" => SupportSourceContext::Spell,
                    _ => return None,
                };
                let has_effect = src.effects.iter().any(|effect| {
                    effect.get("op").and_then(Value::as_str) == Some("place_counters_on_targets")
                        && effect.get("counter").and_then(Value::as_str) == Some("+1/+1")
                        && effect.get("amount").and_then(Value::as_u64) == Some(1)
                        && effect.get("source").and_then(Value::as_str) == Some("$source")
                        && effect.get("cards").and_then(Value::as_str) == Some("$targets")
                });
                has_effect.then_some((
                    if src.key.is_empty() {
                        src.ability_id.as_str()
                    } else {
                        src.key.as_str()
                    },
                    ctx_kind,
                ))
            })
            .collect();
        let has_support = primary_abilities
            .iter()
            .chain(secondary_abilities.iter())
            .any(|ability| {
                let expected_ctx = support_source_ids
                    .iter()
                    .find(|(id, _)| *id == ability.id.as_str())
                    .map(|(_, c)| *c);
                let Some(expected_ctx) = expected_ctx else {
                    return false;
                };
                ability_has_op(ability, &|op| {
                    matches!(
                        op,
                        Operation::AddCountersToTargets {
                            targets,
                            kind: CounterKind::PlusOnePlusOne,
                            count: MultiTargetCounterAmount::Fixed(1),
                            up_to: Some(n),
                            support_source_context: Some(ctx),
                            announced_target_count: false,
                        } if *ctx == expected_ctx
                            && *n >= 1
                            && targets.len() == *n as usize
                            && targets
                                .iter()
                                .copied()
                                .eq(0..u8::try_from(*n).unwrap_or(0))
                    )
                })
            });
        if has_support {
            actual_keywords.insert("support".to_string());
        }
    }

    // 6. Double (all-kind counter doubling): double-locked on matching source AbilityIR
    //    (counter.producer.all_kind_doubling + no "counter" filter) AND
    //    Operation::DoubleCountersOnTargets { kind: None, .. } (rejects single-kind doubling).
    if expected_keywords.contains("double") {
        let double_source_ids: BTreeSet<&str> = source_abilities
            .iter()
            .filter(|src| {
                src.capability_dependencies
                    .iter()
                    .any(|c| c == "counter.producer.all_kind_doubling")
                    && src.effects.iter().any(|effect| {
                        matches!(
                            effect.get("op").and_then(Value::as_str),
                            Some("double_counters_on_targets" | "double_counters")
                        ) && effect.get("source").and_then(Value::as_str) == Some("$source")
                            && effect.get("cards").and_then(Value::as_str) == Some("$targets")
                            && effect.get("schema_version").and_then(Value::as_u64) == Some(1)
                            && effect.get("counter").is_none()
                    })
            })
            .map(|src| {
                if src.key.is_empty() {
                    src.ability_id.as_str()
                } else {
                    src.key.as_str()
                }
            })
            .collect();
        let has_double = primary_abilities
            .iter()
            .chain(secondary_abilities.iter())
            .any(|ability| {
                double_source_ids.contains(ability.id.as_str())
                    && ability_has_op(ability, &|op| {
                        matches!(op, Operation::DoubleCountersOnTargets { kind: None, .. })
                    })
            });
        if has_double {
            actual_keywords.insert("double".to_string());
        }
    }
}

/// Double-locked printed keyword reconciliation for Reinforce (8) and Provoke (8).
/// Both runtime fixes landed in `7b441dafa` (`discard_source` hand departure without
/// `EventKind::Cycled` for Reinforce; fail-closed `cause` before untap for Provoke).
/// Matches strictly on exact unique `src.key == "{oracle_id}:{ability_id}"`, same face,
/// closed source `AbilityIR` shape, and exact lowered host `AbilityDefinition`.
/// Keeps both labels strictly in `actual_keywords: BTreeSet<String>` (zero `enum Keyword` widening).
/// Caller MUST gate on `schema_version >= 6`.
fn reconcile_reinforce_and_provoke_keywords(
    record: &CardRecord,
    program: &CardProgram,
    primary_face_id: &str,
    expected_keywords: &BTreeSet<String>,
    primary_abilities: &[AbilityDefinition],
    secondary_abilities: &[AbilityDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    use _np_rules_native::game::artifacts::activation::{ActivationResult, ActivationTiming};
    use _np_rules_native::game::artifacts::instruction::CounterKind;
    use _np_rules_native::game::artifacts::recipient::RecipientRef;

    let unique_key_and_face = |src: &AbilityIR| -> Option<String> {
        if src.key.is_empty() || src.ability_id.is_empty() {
            return None;
        }
        let expected_key = format!("{}:{}", record.oracle_id, src.ability_id);
        if src.key != expected_key {
            return None;
        }
        let mut key_matches = program
            .abilities
            .iter()
            .filter(|cand| cand.key == src.key);
        let first = key_matches.next()?;
        if key_matches.next().is_some() || !std::ptr::eq(first, src) {
            return None;
        }
        resolved_heading_face_id(record, program, src).map(str::to_string)
    };

    let unique_lowered_host = |face_id: &str, key: &str| -> Option<&AbilityDefinition> {
        let face_abilities = if face_id == primary_face_id {
            primary_abilities
        } else {
            secondary_abilities
        };
        let mut matches = face_abilities.iter().filter(|ab| ab.id == key);
        let host = matches.next()?;
        matches.next().is_none().then_some(host)
    };

    // 1. Provoke: optional attacker-source trigger that untaps and requires blocking this combat.
    if expected_keywords.contains("provoke") {
        let is_provoke_source_effect = |effect: &Value| {
            let Some(map) = effect.as_object() else {
                return false;
            };
            if map.get("op").and_then(Value::as_str) != Some("offer_optional_effect") {
                return false;
            }
            let Some(children) = map.get("effects").and_then(Value::as_array) else {
                return false;
            };
            matches!(
                children.as_slice(),
                [child]
                    if child.get("op").and_then(Value::as_str)
                        == Some("require_blocking_this_combat")
                        && child.get("attacker").and_then(Value::as_str)
                            == Some("$source.zone_object")
                        && child.get("blocker").and_then(Value::as_str) == Some("$target.0")
                        && child.get("untap_blocker").and_then(Value::as_bool) == Some(true)
            )
        };
        let has_provoke = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if src.event != "creature.attacks"
                || src.active_zone != "battlefield"
                || !src.has_capability("trigger.keyword.provoke.fixed")
                || !src.has_capability("combat.block.requirement_this_combat")
                || !src.has_capability("permanent.untap.effect")
                || !src.has_capability("effect.choice.optional_fixed")
                || !src.effects.iter().any(is_provoke_source_effect)
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(
                host.kind,
                AbilityKind::Triggered {
                    event: TriggerEvent::SelfAttacked
                }
            ) && host.targets.len() == 1
                && matches!(
                    host.instructions.as_slice(),
                    [Operation::OptionalControlled { optional }]
                        if optional.actor == RecipientRef::Controller
                            && matches!(
                                optional.body.as_slice(),
                                [Operation::RequireBlockingThisCombat {
                                    blocker: 0,
                                    untap_blocker: true,
                                }]
                            )
                )
        });
        if has_provoke {
            actual_keywords.insert("provoke".to_string());
        }
    }

    // 2. Reinforce: hand-owner priority stack activation with `discard_source: true`
    //    and exact `AddCounters(+1/+1, amount)` on `$target.0`.
    if expected_keywords.contains("reinforce") {
        let reinforce_amount = |src: &AbilityIR| -> Option<u32> {
            let mut matched = src.handlers.iter().filter_map(|handler| {
                let map = handler.as_object()?;
                if map.get("handler_id").and_then(Value::as_str)
                    != Some("ability.activated.fixed-counter-keyword.v1")
                    || map.get("schema_version").and_then(Value::as_u64) != Some(1)
                    || map.get("event").and_then(Value::as_str) != Some("activate")
                {
                    return None;
                }
                let ability = map.get("ability")?.as_object()?;
                if ability.get("mechanic").and_then(Value::as_str) != Some("reinforce") {
                    return None;
                }
                let amount = u32::try_from(ability.get("amount")?.as_u64()?).ok()?;
                (amount > 0).then_some(amount)
            });
            let amount = matched.next()?;
            matched.next().is_none().then_some(amount)
        };
        let has_reinforce = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if src.event != "activate"
                || src.active_zone != "hand"
                || !src.has_capability("activation.counter_keyword.fixed")
                || src
                    .cost_schema
                    .as_ref()
                    .and_then(|c| c.get("discard_source"))
                    .and_then(Value::as_bool)
                    != Some(true)
            {
                return false;
            }
            let Some(amount) = reinforce_amount(src) else {
                return false;
            };
            let source_effect_ok = matches!(
                src.effects.as_slice(),
                [effect]
                    if effect.get("op").and_then(Value::as_str) == Some("place_counters")
                        && effect.get("counter").and_then(Value::as_str) == Some("+1/+1")
                        && effect.get("amount").and_then(Value::as_u64) == Some(u64::from(amount))
                        && effect.get("card").and_then(Value::as_str) == Some("$target.0")
                        && effect.get("source").and_then(Value::as_str) == Some("$source")
            );
            if !source_effect_ok {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(
                &host.kind,
                AbilityKind::Activated { activation }
                    if activation.access == ActivationAccess::HandOwner
                        && activation.timing == ActivationTiming::Priority
                        && activation.result == ActivationResult::Stack
                        && activation.cost.discard_source
                        && !activation.cost.exile_source
                        && !activation.cost.sacrifice_source
                        && !activation.cost.tap_source
            ) && host.targets.len() == 1
                && matches!(
                    host.instructions.as_slice(),
                    [Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::PlusOnePlusOne,
                        count,
                    }] if *count == amount
                )
        });
        if has_reinforce {
            actual_keywords.insert("reinforce".to_string());
        }
    }

    // 3. Scavenge: graveyard-owner sorcery stack activation with `exile_source: true`
    //    and exact `AddCounters(+1/+1, amount)` on `$target.0`.
    if expected_keywords.contains("scavenge") {
        let scavenge_amount = |src: &AbilityIR| -> Option<u32> {
            let mut matched = src.handlers.iter().filter_map(|handler| {
                let map = handler.as_object()?;
                if map.get("handler_id").and_then(Value::as_str)
                    != Some("ability.activated.fixed-counter-keyword.v1")
                    || map.get("schema_version").and_then(Value::as_u64) != Some(1)
                    || map.get("event").and_then(Value::as_str) != Some("activate")
                {
                    return None;
                }
                let ability = map.get("ability")?.as_object()?;
                if ability.get("mechanic").and_then(Value::as_str) != Some("scavenge") {
                    return None;
                }
                let amount = u32::try_from(ability.get("amount")?.as_u64()?).ok()?;
                (amount > 0).then_some(amount)
            });
            let amount = matched.next()?;
            matched.next().is_none().then_some(amount)
        };
        let has_scavenge = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if src.event != "activate"
                || src.active_zone != "graveyard"
                || !src.has_capability("activation.counter_keyword.fixed")
                || src
                    .cost_schema
                    .as_ref()
                    .and_then(|c| c.get("exile_source"))
                    .and_then(Value::as_bool)
                    != Some(true)
            {
                return false;
            }
            let Some(amount) = scavenge_amount(src) else {
                return false;
            };
            let source_effect_ok = matches!(
                src.effects.as_slice(),
                [effect]
                    if effect.get("op").and_then(Value::as_str) == Some("place_counters")
                        && effect.get("counter").and_then(Value::as_str) == Some("+1/+1")
                        && effect.get("amount").and_then(Value::as_u64) == Some(u64::from(amount))
                        && effect.get("card").and_then(Value::as_str) == Some("$target.0")
                        && effect.get("source").and_then(Value::as_str) == Some("$source")
            );
            if !source_effect_ok {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(
                &host.kind,
                AbilityKind::Activated { activation }
                    if activation.access == ActivationAccess::GraveyardOwner
                        && activation.timing == ActivationTiming::Sorcery
                        && activation.result == ActivationResult::Stack
                        && activation.cost.exile_source
                        && !activation.cost.discard_source
                        && !activation.cost.sacrifice_source
                        && !activation.cost.tap_source
            ) && host.targets.len() == 1
                && matches!(
                    host.instructions.as_slice(),
                    [Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::PlusOnePlusOne,
                        count,
                    }] if *count == amount
                )
        });
        if has_scavenge {
            actual_keywords.insert("scavenge".to_string());
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum HeadingHostKind {
    Triggered,
    Activated,
    Continuous,
    QualifiedContinuous,
    CastCost,
    CastStaticRule,
    DamageRule,
    Entry,
    StatDefinition,
    Equip { catalog_key: &'static str },
    QualifiedContinuousWithActivatedCompanion { companion_key: &'static str },
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct PrintedHeadingBinding {
    oracle_id: &'static str,
    host_key: &'static str,
    face: &'static str,
    line: u32,
    label: &'static str,
    host_kind: HeadingHostKind,
}

/// Audited line-bound printed heading tuples (115 rules across 105 cards):
/// 53 `line-trigger`, 20 clean `line-static`, 4 `line-static` Equip flavor words,
/// 17 `line-activation`, and 21 `line-compound` (11 cards; Toxicrene binds both
/// its outer `static:front:n2` host and its quoted activated mana grant).
/// Modal cards (17), Power-up/Learn/Vanishing (48), and Prepared (28) are
/// intentionally excluded from this table; Provoke (8) and Reinforce (8) are
/// reconciled via `reconcile_reinforce_and_provoke_keywords`.
const PRINTED_HEADING_BINDINGS: &[PrintedHeadingBinding] = &[
    // --- line-trigger (53) ---
    PrintedHeadingBinding {
        oracle_id: "0192ba05-6144-4fec-a803-462ecdf64195",
        host_key: "0192ba05-6144-4fec-a803-462ecdf64195:trigger:front:n1",
        face: "front",
        line: 1,
        label: "phalanx commander",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "09ef446c-a13d-49d9-a94c-cd5f5a2d440b",
        host_key: "09ef446c-a13d-49d9-a94c-cd5f5a2d440b:trigger:front:n1",
        face: "front",
        line: 1,
        label: "avoidance",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "0f96c48f-aceb-4554-8b06-cca162151a64",
        host_key: "0f96c48f-aceb-4554-8b06-cca162151a64:trigger:front:n2",
        face: "front",
        line: 2,
        label: "keen sight",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "1f7e85cf-afee-4041-9436-1fb69b4ec292",
        host_key: "1f7e85cf-afee-4041-9436-1fb69b4ec292:trigger:front:n2",
        face: "front",
        line: 2,
        label: "sonic blaster",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "22f5f39d-0898-4c47-8fa8-7d97102d3229",
        host_key: "22f5f39d-0898-4c47-8fa8-7d97102d3229:trigger:front:n2",
        face: "front",
        line: 2,
        label: "blood chalice",
        host_kind: HeadingHostKind::Triggered,
    },
    // Held: T'Pring, Never Parted (29775eb6-f658-4839-a434-2fa063069f1c, "kal-if-fee")
    // upstream program omits the delayed "whenever a creature that fought this way dies
    // this turn, you draw a card" trigger (effect_nodes has only offer_optional_effect(fight)).
    PrintedHeadingBinding {
        oracle_id: "3778e06c-62c7-4b8f-90ff-b2fc2d2e213c",
        host_key: "3778e06c-62c7-4b8f-90ff-b2fc2d2e213c:trigger:front:n2",
        face: "front",
        line: 2,
        label: "team tardis",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "3966c94b-e597-4b3f-a4f5-001d52fff9fe",
        host_key: "3966c94b-e597-4b3f-a4f5-001d52fff9fe:trigger:front:n1",
        face: "front",
        line: 1,
        label: "seismic takedown",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "3b36df26-6a41-4714-95a8-fd02e2fc845f",
        host_key: "3b36df26-6a41-4714-95a8-fd02e2fc845f:trigger:front:n2",
        face: "front",
        line: 2,
        label: "crushing teeth",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "3d4c7f1a-deca-4bae-90c7-68d623da400e",
        host_key: "3d4c7f1a-deca-4bae-90c7-68d623da400e:trigger:front:n2",
        face: "front",
        line: 2,
        label: "vanguard species",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "3fdf064d-a5be-4925-87b1-3547997f0840",
        host_key: "3fdf064d-a5be-4925-87b1-3547997f0840:trigger:front:n2",
        face: "front",
        line: 2,
        label: "pheromone trail",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "44cbf70c-61cf-473e-901d-039956ced642",
        host_key: "44cbf70c-61cf-473e-901d-039956ced642:trigger:front:n2",
        face: "front",
        line: 2,
        label: "shiva's aid",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "48ae84e7-125d-4018-afc1-cd78448d1a13",
        host_key: "48ae84e7-125d-4018-afc1-cd78448d1a13:trigger:front:n1",
        face: "front",
        line: 1,
        label: "gust of wind",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "4a3a25ae-61f5-4bcd-ae3d-4b31feaa83d8",
        host_key: "4a3a25ae-61f5-4bcd-ae3d-4b31feaa83d8:trigger:front:n1",
        face: "front",
        line: 1,
        label: "inquisition agents",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "525f57df-7d4d-4089-9003-4b01005558dc",
        host_key: "525f57df-7d4d-4089-9003-4b01005558dc:trigger:front:n2",
        face: "front",
        line: 2,
        label: "particle beam",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "564dac59-97f7-4988-9f30-d82a891e29ef",
        host_key: "564dac59-97f7-4988-9f30-d82a891e29ef:trigger:front:n2",
        face: "front",
        line: 2,
        label: "vibro-shock gauntlets",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "61f09fcc-11cd-4999-a43a-54488b19861d",
        host_key: "61f09fcc-11cd-4999-a43a-54488b19861d:trigger:front:n1",
        face: "front",
        line: 1,
        label: "gathered swarm",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "6b7fb630-79eb-4337-a698-626e585a495f",
        host_key: "6b7fb630-79eb-4337-a698-626e585a495f:trigger:front:n2",
        face: "front",
        line: 2,
        label: "concealed position",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "6d24fc3e-eaa9-4ac8-b271-7dc83b812acf",
        host_key: "6d24fc3e-eaa9-4ac8-b271-7dc83b812acf:trigger:front:n2",
        face: "front",
        line: 2,
        label: "skyswarm",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "71ae0fab-eb3e-4226-9fcc-29186f98a569",
        host_key: "71ae0fab-eb3e-4226-9fcc-29186f98a569:trigger:front:n3",
        face: "front",
        line: 3,
        label: "treasure hunter",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "7cc4a635-8730-4018-a8fd-b29fb5479928",
        host_key: "7cc4a635-8730-4018-a8fd-b29fb5479928:trigger:front:n2",
        face: "front",
        line: 2,
        label: "the seven-fold chant",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "8896c74b-d466-4c25-94cf-82b5e2b1fdef",
        host_key: "8896c74b-d466-4c25-94cf-82b5e2b1fdef:trigger:front:n2",
        face: "front",
        line: 2,
        label: "angelo cannon",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "899415fd-4164-42a5-a0c7-eef1967c5ec5",
        host_key: "899415fd-4164-42a5-a0c7-eef1967c5ec5:trigger:front:n2",
        face: "front",
        line: 2,
        label: "flesh flayer",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "8be11473-6edf-4f45-b541-11858655fb5f",
        host_key: "8be11473-6edf-4f45-b541-11858655fb5f:trigger:front:n2",
        face: "front",
        line: 2,
        label: "skilled outrider",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "95d018f4-7f97-4b2c-abb4-cef69031caa1",
        host_key: "95d018f4-7f97-4b2c-abb4-cef69031caa1:trigger:front:n2",
        face: "front",
        line: 2,
        label: "exterminate!",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "9a63f950-2e8a-4617-896c-1d0af538dbc7",
        host_key: "9a63f950-2e8a-4617-896c-1d0af538dbc7:trigger:front:n2",
        face: "front",
        line: 2,
        label: "my will be done",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "9ad12c75-e97d-404a-bfa9-26ff1d0bb506",
        host_key: "9ad12c75-e97d-404a-bfa9-26ff1d0bb506:trigger:front:n1",
        face: "front",
        line: 1,
        label: "protection fighting style",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "9e96d12b-8381-4706-8089-3521aa2b5422",
        host_key: "9e96d12b-8381-4706-8089-3521aa2b5422:trigger:front:n1",
        face: "front",
        line: 1,
        label: "rage",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "adf59918-a021-4b4e-b672-d82be960726e",
        host_key: "adf59918-a021-4b4e-b672-d82be960726e:trigger:front:n1",
        face: "front",
        line: 1,
        label: "infesting spores",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "b3ff8da4-f2cc-41c3-8950-9cc531854b78",
        host_key: "b3ff8da4-f2cc-41c3-8950-9cc531854b78:trigger:front:n2",
        face: "front",
        line: 2,
        label: "dynastic advisor",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "b575fb16-c3c3-4cad-857f-122257a4b32f",
        host_key: "b575fb16-c3c3-4cad-857f-122257a4b32f:trigger:front:n2",
        face: "front",
        line: 2,
        label: "architect of deception",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "b6cc351e-6afd-4427-998d-e06e430cd0e6",
        host_key: "b6cc351e-6afd-4427-998d-e06e430cd0e6:trigger:front:n2",
        face: "front",
        line: 2,
        label: "natural recovery",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "b73bbdcc-e872-4da5-8d80-0fc9e52418bf",
        host_key: "b73bbdcc-e872-4da5-8d80-0fc9e52418bf:trigger:front:n1",
        face: "front",
        line: 1,
        label: "animate chains",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "bcad5b83-5513-4455-a9c9-716281505eaa",
        host_key: "bcad5b83-5513-4455-a9c9-716281505eaa:trigger:front:n2",
        face: "front",
        line: 2,
        label: "fabricator claw array",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "bd024849-3005-4509-ad83-65a9bcf956ac",
        host_key: "bd024849-3005-4509-ad83-65a9bcf956ac:trigger:front:n2",
        face: "front",
        line: 2,
        label: "rosarius",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "be1f0d72-14b5-41be-a37a-7abeb52ec0e5",
        host_key: "be1f0d72-14b5-41be-a37a-7abeb52ec0e5:trigger:front:n2",
        face: "front",
        line: 2,
        label: "natural shelter",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "c95d1558-09a4-4dbc-b08a-fe21b47bc5d2",
        host_key: "c95d1558-09a4-4dbc-b08a-fe21b47bc5d2:trigger:front:n1",
        face: "front",
        line: 1,
        label: "unbreakable skin",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "d16783a4-9980-451b-9af0-33866980bc8d",
        host_key: "d16783a4-9980-451b-9af0-33866980bc8d:trigger:front:n3",
        face: "front",
        line: 3,
        label: "eukrasia",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "d4d3cba8-562d-4208-ab0a-c82b4dd8e959",
        host_key: "d4d3cba8-562d-4208-ab0a-c82b4dd8e959:trigger:front:n3",
        face: "front",
        line: 3,
        label: "psychic defense",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "d6cba688-faff-4d9f-8148-37d389fa5fb3",
        host_key: "d6cba688-faff-4d9f-8148-37d389fa5fb3:trigger:front:n2",
        face: "front",
        line: 2,
        label: "raise",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "d94144b0-8967-4904-bb6b-44b0022d1f19",
        host_key: "d94144b0-8967-4904-bb6b-44b0022d1f19:trigger:front:n1",
        face: "front",
        line: 1,
        label: "stowage",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "dea9741a-3360-4a17-aeea-a854e2174d25",
        host_key: "dea9741a-3360-4a17-aeea-a854e2174d25:trigger:front:n2",
        face: "front",
        line: 2,
        label: "invasion beams",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "e0bdfbb4-3060-4492-bd9b-0c47e719400a",
        host_key: "e0bdfbb4-3060-4492-bd9b-0c47e719400a:trigger:front:n1",
        face: "front",
        line: 1,
        label: "10,000 needles",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "e2348e0e-eeca-47b5-9417-bf4470ec29bb",
        host_key: "e2348e0e-eeca-47b5-9417-bf4470ec29bb:trigger:front:n1",
        face: "front",
        line: 1,
        label: "rough divide",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "e2ab0f84-8402-472d-be66-9661b85e08fc",
        host_key: "e2ab0f84-8402-472d-be66-9661b85e08fc:trigger:front:n2",
        face: "front",
        line: 2,
        label: "rapid-fire battle cannon",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "e6acafdf-e3ad-4ac2-bb26-cec37c7ca115",
        host_key: "e6acafdf-e3ad-4ac2-bb26-cec37c7ca115:trigger:front:n1",
        face: "front",
        line: 1,
        label: "vicious mockery",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "e9dfab69-7618-4d90-8bb4-cf23581d1bad",
        host_key: "e9dfab69-7618-4d90-8bb4-cf23581d1bad:trigger:front:n1",
        face: "front",
        line: 1,
        label: "lord of chaos",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "f09811d0-c5da-4061-aaa7-835ccee3b05a",
        host_key: "f09811d0-c5da-4061-aaa7-835ccee3b05a:trigger:front:n1",
        face: "front",
        line: 1,
        label: "rat tail",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "f3a07ae4-b0f8-43e6-adba-217f220cc2d0",
        host_key: "f3a07ae4-b0f8-43e6-adba-217f220cc2d0:trigger:front:n2",
        face: "front",
        line: 2,
        label: "devourer of souls",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "f50d2a5c-2408-4c09-81cd-55e2ca9b1ce1",
        host_key: "f50d2a5c-2408-4c09-81cd-55e2ca9b1ce1:trigger:front:n2",
        face: "front",
        line: 2,
        label: "toxic spores",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "f96fcb37-5f17-4231-b1a2-64f5fe45730b",
        host_key: "f96fcb37-5f17-4231-b1a2-64f5fe45730b:trigger:front:n2",
        face: "front",
        line: 2,
        label: "hyperphase threshers",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "fb839b8c-a2b3-42fb-a7a2-8552b7656004",
        host_key: "fb839b8c-a2b3-42fb-a7a2-8552b7656004:trigger:front:n2",
        face: "front",
        line: 2,
        label: "bio-plasmic scream",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "fd03f20a-d365-48fb-8b2a-ad4b502a0045",
        host_key: "fd03f20a-d365-48fb-8b2a-ad4b502a0045:trigger:front:n2",
        face: "front",
        line: 2,
        label: "enmitic exterminator",
        host_kind: HeadingHostKind::Triggered,
    },
    // --- line-static clean (20) ---
    PrintedHeadingBinding {
        oracle_id: "00b50215-e832-417f-9c80-2bc3050b6ebb",
        host_key: "00b50215-e832-417f-9c80-2bc3050b6ebb:static:front:n2",
        face: "front",
        line: 2,
        label: "animal may-ham",
        host_kind: HeadingHostKind::Continuous,
    },
    PrintedHeadingBinding {
        oracle_id: "12b8b4bf-ba85-419c-8005-1ec34b2b1deb",
        host_key: "12b8b4bf-ba85-419c-8005-1ec34b2b1deb:static:front:n2",
        face: "front",
        line: 2,
        label: "top of the food chain",
        host_kind: HeadingHostKind::StatDefinition,
    },
    PrintedHeadingBinding {
        oracle_id: "38684c31-e8c6-4825-8740-1a3d34b58b39",
        host_key: "38684c31-e8c6-4825-8740-1a3d34b58b39:static:front:n2",
        face: "front",
        line: 2,
        label: "fear gas",
        host_kind: HeadingHostKind::QualifiedContinuous,
    },
    PrintedHeadingBinding {
        oracle_id: "3beba02f-4d50-4a93-a13b-78d4595bfbfc",
        host_key: "3beba02f-4d50-4a93-a13b-78d4595bfbfc:static:front:n3",
        face: "front",
        line: 3,
        label: "immune",
        host_kind: HeadingHostKind::DamageRule,
    },
    PrintedHeadingBinding {
        oracle_id: "6f0d8900-8460-4b31-8b67-eb4e470c3317",
        host_key: "6f0d8900-8460-4b31-8b67-eb4e470c3317:static:front:n2",
        face: "front",
        line: 2,
        label: "the will of the hive mind",
        host_kind: HeadingHostKind::Continuous,
    },
    PrintedHeadingBinding {
        oracle_id: "7388a797-d40d-4783-a281-d17bc159b856",
        host_key: "7388a797-d40d-4783-a281-d17bc159b856:static:front:n2",
        face: "front",
        line: 2,
        label: "elite troops",
        host_kind: HeadingHostKind::Entry,
    },
    PrintedHeadingBinding {
        oracle_id: "88f34d15-c338-40a7-b56c-c5b650847430",
        host_key: "88f34d15-c338-40a7-b56c-c5b650847430:static:front:n2",
        face: "front",
        line: 2,
        label: "intangibility",
        host_kind: HeadingHostKind::QualifiedContinuous,
    },
    PrintedHeadingBinding {
        oracle_id: "8e22495d-a921-4c91-ada3-79098851e5d4",
        host_key: "8e22495d-a921-4c91-ada3-79098851e5d4:static:front:n3",
        face: "front",
        line: 3,
        label: "flesh hooks",
        host_kind: HeadingHostKind::QualifiedContinuous,
    },
    PrintedHeadingBinding {
        oracle_id: "a26f3cbb-39b5-4688-92f7-26534613a9f3",
        host_key: "a26f3cbb-39b5-4688-92f7-26534613a9f3:static:front:n2",
        face: "front",
        line: 2,
        label: "chef's knife",
        host_kind: HeadingHostKind::QualifiedContinuous,
    },
    PrintedHeadingBinding {
        oracle_id: "ae5b9251-2e2d-4e12-b4b4-da051683f970",
        host_key: "ae5b9251-2e2d-4e12-b4b4-da051683f970:static:front:n2",
        face: "front",
        line: 2,
        label: "devastating charge",
        host_kind: HeadingHostKind::Continuous,
    },
    PrintedHeadingBinding {
        oracle_id: "b3329240-c812-45ea-a7f8-4d79cd4ed515",
        host_key: "b3329240-c812-45ea-a7f8-4d79cd4ed515:static:front:n1",
        face: "front",
        line: 1,
        label: "multi-threat eliminator",
        host_kind: HeadingHostKind::QualifiedContinuous,
    },
    PrintedHeadingBinding {
        oracle_id: "b74c072d-77ac-460d-9d9c-75b25874f58b",
        host_key: "b74c072d-77ac-460d-9d9c-75b25874f58b:static:front:n2",
        face: "front",
        line: 2,
        label: "cosmic awareness",
        host_kind: HeadingHostKind::CastStaticRule,
    },
    PrintedHeadingBinding {
        oracle_id: "be2b9c6d-4ecb-49ec-b276-4aa93c5dfc00",
        host_key: "be2b9c6d-4ecb-49ec-b276-4aa93c5dfc00:static:front:n2",
        face: "front",
        line: 2,
        label: "venom blast",
        host_kind: HeadingHostKind::Entry,
    },
    PrintedHeadingBinding {
        oracle_id: "c40e8d52-d4cc-4502-8b51-a5612dbe1ada",
        host_key: "c40e8d52-d4cc-4502-8b51-a5612dbe1ada:static:front:n2",
        face: "front",
        line: 2,
        label: "command protocols",
        host_kind: HeadingHostKind::Continuous,
    },
    PrintedHeadingBinding {
        oracle_id: "d3bdfb25-dfb2-4df4-b502-ef0909a39f86",
        host_key: "d3bdfb25-dfb2-4df4-b502-ef0909a39f86:static:front:n2",
        face: "front",
        line: 2,
        label: "jump",
        host_kind: HeadingHostKind::QualifiedContinuous,
    },
    PrintedHeadingBinding {
        oracle_id: "d772b16b-31db-48aa-8bb6-da32f45eebe4",
        host_key: "d772b16b-31db-48aa-8bb6-da32f45eebe4:static:front:n1",
        face: "front",
        line: 1,
        label: "proclamator hailer",
        host_kind: HeadingHostKind::QualifiedContinuous,
    },
    PrintedHeadingBinding {
        oracle_id: "e26f0fcd-d6d2-4e7b-82dd-711bc0b9dad3",
        host_key: "e26f0fcd-d6d2-4e7b-82dd-711bc0b9dad3:static:front:n1",
        face: "front",
        line: 1,
        label: "protector",
        host_kind: HeadingHostKind::Continuous,
    },
    PrintedHeadingBinding {
        oracle_id: "e3a65df1-ba3a-4635-a321-8cab9a1f0740",
        host_key: "e3a65df1-ba3a-4635-a321-8cab9a1f0740:static:front:n3",
        face: "front",
        line: 3,
        label: "aegis of the emperor",
        host_kind: HeadingHostKind::QualifiedContinuous,
    },
    PrintedHeadingBinding {
        oracle_id: "ea912e4f-c734-4c7b-9e80-8961ca57cdd3",
        host_key: "ea912e4f-c734-4c7b-9e80-8961ca57cdd3:static:front:n1",
        face: "front",
        line: 1,
        label: "locus of slaanesh",
        host_kind: HeadingHostKind::CastCost,
    },
    PrintedHeadingBinding {
        oracle_id: "f4770345-f15e-4e31-b6ef-4c2608df9644",
        host_key: "f4770345-f15e-4e31-b6ef-4c2608df9644:static:front:n2",
        face: "front",
        line: 2,
        label: "unlock ability",
        host_kind: HeadingHostKind::Continuous,
    },
    // --- line-static equip flavor words (4) ---
    PrintedHeadingBinding {
        oracle_id: "97248734-6e99-42a2-8f11-f3337b25f8ab",
        host_key: "97248734-6e99-42a2-8f11-f3337b25f8ab:static:front:n3",
        face: "front",
        line: 3,
        label: "hagneia",
        host_kind: HeadingHostKind::Equip { catalog_key: "97248734-6e99-42a2-8f11-f3337b25f8ab:catalog:front:ability:ab3" },
    },
    PrintedHeadingBinding {
        oracle_id: "9b8b5812-73bd-453e-bdff-aad1fafa9226",
        host_key: "9b8b5812-73bd-453e-bdff-aad1fafa9226:static:front:n3",
        face: "front",
        line: 3,
        label: "murasame",
        host_kind: HeadingHostKind::Equip { catalog_key: "9b8b5812-73bd-453e-bdff-aad1fafa9226:catalog:front:ability:ab3" },
    },
    PrintedHeadingBinding {
        oracle_id: "a66c35fc-d5db-4cfd-9b85-d70b001d83d3",
        host_key: "a66c35fc-d5db-4cfd-9b85-d70b001d83d3:static:front:n4",
        face: "front",
        line: 4,
        label: "gae bolg",
        host_kind: HeadingHostKind::Equip { catalog_key: "a66c35fc-d5db-4cfd-9b85-d70b001d83d3:catalog:front:ability:ab4" },
    },
    PrintedHeadingBinding {
        oracle_id: "e7fff34e-9b80-4a67-a917-fd9efddb5a1f",
        host_key: "e7fff34e-9b80-4a67-a917-fd9efddb5a1f:static:front:n3",
        face: "front",
        line: 3,
        label: "machina",
        host_kind: HeadingHostKind::Equip { catalog_key: "e7fff34e-9b80-4a67-a917-fd9efddb5a1f:catalog:front:ability:ab3" },
    },
    // --- line-activation (17) ---
    PrintedHeadingBinding {
        oracle_id: "0fbe3805-b59b-47fc-ab21-f05a4aa4cfe0",
        host_key: "0fbe3805-b59b-47fc-ab21-f05a4aa4cfe0:ability:ab3",
        face: "front",
        line: 3,
        label: "the most important punch in history",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "32e5a4ac-69c7-4de0-8b9f-dd86682f2ffd",
        host_key: "32e5a4ac-69c7-4de0-8b9f-dd86682f2ffd:ability:ab1",
        face: "front",
        line: 1,
        label: "bigby's hand",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "36652a44-f5bd-4bc0-abfd-fa3688853dfd",
        host_key: "36652a44-f5bd-4bc0-abfd-fa3688853dfd:ability:ab1",
        face: "front",
        line: 1,
        label: "sleight of hand",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "3a7e3423-4df3-4e10-9861-ac2f403bc49d",
        host_key: "3a7e3423-4df3-4e10-9861-ac2f403bc49d:ability:ab1",
        face: "front",
        line: 1,
        label: "origami-fu",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "46c404c3-636a-4945-a61c-62f013a9c50f",
        host_key: "46c404c3-636a-4945-a61c-62f013a9c50f:ability:ab2",
        face: "front",
        line: 2,
        label: "leap of faith",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "483e0c6c-8131-486c-b482-cc3396c9786b",
        host_key: "483e0c6c-8131-486c-b482-cc3396c9786b:ability:ab3",
        face: "front",
        line: 3,
        label: "smear campaign",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "80312910-5d53-44f1-9982-e46dc7532abb",
        host_key: "80312910-5d53-44f1-9982-e46dc7532abb:ability:ab2",
        face: "front",
        line: 2,
        label: "i love squirrels!",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "83eb74df-1c77-48b0-83be-55d7aa4d3618",
        host_key: "83eb74df-1c77-48b0-83be-55d7aa4d3618:ability:ab2",
        face: "front",
        line: 2,
        label: "web support",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "92512acd-bf1e-4133-93cd-6c6af5affb95",
        host_key: "92512acd-bf1e-4133-93cd-6c6af5affb95:ability:ab1",
        face: "front",
        line: 1,
        label: "scorching ray",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "9833e3bd-6e7f-41b7-bf7e-ffb74ff17844",
        host_key: "9833e3bd-6e7f-41b7-bf7e-ffb74ff17844:ability:ab2",
        face: "front",
        line: 2,
        label: "atomic transmutation",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "9bc9f027-8a2a-4447-8458-66ed40cb5b0d",
        host_key: "9bc9f027-8a2a-4447-8458-66ed40cb5b0d:ability:ab1",
        face: "front",
        line: 1,
        label: "psychic blades",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "aed2d938-125d-49b4-93ac-202b7a37fcc2",
        host_key: "aed2d938-125d-49b4-93ac-202b7a37fcc2:ability:ab3",
        face: "front",
        line: 3,
        label: "blood drain",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "af566158-23b2-4f91-8d59-a58342a9f576",
        host_key: "af566158-23b2-4f91-8d59-a58342a9f576:ability:ab2",
        face: "front",
        line: 2,
        label: "ultimate sacrifice",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "d95cd013-6f32-4a8b-9c46-a28695eea4f1",
        host_key: "d95cd013-6f32-4a8b-9c46-a28695eea4f1:ability:ab2",
        face: "front",
        line: 2,
        label: "blind betrayal",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "daa47749-7a20-4e64-b476-a44eaeb4d844",
        host_key: "daa47749-7a20-4e64-b476-a44eaeb4d844:ability:ab1",
        face: "front",
        line: 1,
        label: "wind walk",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "e82daa7b-d9fd-48c4-b5b2-f3b1f6ef1a24",
        host_key: "e82daa7b-d9fd-48c4-b5b2-f3b1f6ef1a24:ability:ab1",
        face: "front",
        line: 1,
        label: "guardian protocols",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "f15bd5c0-99ff-42c6-8eed-48de6df81b61",
        host_key: "f15bd5c0-99ff-42c6-8eed-48de6df81b61:ability:ab2",
        face: "front",
        line: 2,
        label: "fateful bite",
        host_kind: HeadingHostKind::Activated,
    },
    // --- line-compound (21) ---
    PrintedHeadingBinding {
        oracle_id: "126aab4d-df6e-4840-8cdc-49e890b1557f",
        host_key: "126aab4d-df6e-4840-8cdc-49e890b1557f:static:front:n1",
        face: "front",
        line: 1,
        label: "leap strike",
        host_kind: HeadingHostKind::QualifiedContinuous,
    },
    PrintedHeadingBinding {
        oracle_id: "126aab4d-df6e-4840-8cdc-49e890b1557f",
        host_key: "126aab4d-df6e-4840-8cdc-49e890b1557f:ability:ab2",
        face: "front",
        line: 2,
        label: "rope dart",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "1389c9fa-fec2-4212-a7aa-6dfb318dc202",
        host_key: "1389c9fa-fec2-4212-a7aa-6dfb318dc202:ability:ab1",
        face: "front",
        line: 1,
        label: "share",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "1389c9fa-fec2-4212-a7aa-6dfb318dc202",
        host_key: "1389c9fa-fec2-4212-a7aa-6dfb318dc202:ability:ab2",
        face: "front",
        line: 2,
        label: "nosh",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "425fea06-76ec-4cd9-bd3b-750504fd7fd2",
        host_key: "425fea06-76ec-4cd9-bd3b-750504fd7fd2:trigger:front:n1",
        face: "front",
        line: 1,
        label: "phaeron",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "425fea06-76ec-4cd9-bd3b-750504fd7fd2",
        host_key: "425fea06-76ec-4cd9-bd3b-750504fd7fd2:trigger:front:n2",
        face: "front",
        line: 2,
        label: "grand strategist",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "86c9b01e-18a2-4616-8e04-5343f97d2efe",
        host_key: "86c9b01e-18a2-4616-8e04-5343f97d2efe:static:front:n2",
        face: "front",
        line: 2,
        label: "unearthly power",
        host_kind: HeadingHostKind::CastCost,
    },
    PrintedHeadingBinding {
        oracle_id: "86c9b01e-18a2-4616-8e04-5343f97d2efe",
        host_key: "86c9b01e-18a2-4616-8e04-5343f97d2efe:trigger:front:n3",
        face: "front",
        line: 3,
        label: "blade of magnus",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "9439d6eb-4c10-451d-85c4-3752611c671c",
        host_key: "9439d6eb-4c10-451d-85c4-3752611c671c:static:front:n2",
        face: "front",
        line: 2,
        label: "unquestionable wisdom",
        host_kind: HeadingHostKind::Continuous,
    },
    PrintedHeadingBinding {
        oracle_id: "9439d6eb-4c10-451d-85c4-3752611c671c",
        host_key: "9439d6eb-4c10-451d-85c4-3752611c671c:ability:ab3",
        face: "front",
        line: 3,
        label: "hunt for heresy",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "c00074ec-5b31-44d3-b69b-e2bf6f6a2477",
        host_key: "c00074ec-5b31-44d3-b69b-e2bf6f6a2477:trigger:front:n1",
        face: "front",
        line: 1,
        label: "leading from the front",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "c00074ec-5b31-44d3-b69b-e2bf6f6a2477",
        host_key: "c00074ec-5b31-44d3-b69b-e2bf6f6a2477:ability:ab2",
        face: "front",
        line: 2,
        label: "summary execution",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "c6284597-1983-4a21-a461-724135220e0d",
        host_key: "c6284597-1983-4a21-a461-724135220e0d:ability:ab1",
        face: "front",
        line: 1,
        label: "brontosaurus",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "c6284597-1983-4a21-a461-724135220e0d",
        host_key: "c6284597-1983-4a21-a461-724135220e0d:ability:ab2",
        face: "front",
        line: 2,
        label: "tyrannosaurus rex",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "e0a9a7a2-c996-4e3e-817d-9283be690c39",
        host_key: "e0a9a7a2-c996-4e3e-817d-9283be690c39:ability:ab1",
        face: "front",
        line: 1,
        label: "yes",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "e0a9a7a2-c996-4e3e-817d-9283be690c39",
        host_key: "e0a9a7a2-c996-4e3e-817d-9283be690c39:ability:ab2",
        face: "front",
        line: 2,
        label: "no",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "f6479f7e-01f4-49f1-a444-04bf38934f6b",
        host_key: "f6479f7e-01f4-49f1-a444-04bf38934f6b:trigger:front:n2",
        face: "front",
        line: 2,
        label: "master tactician",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "f6479f7e-01f4-49f1-a444-04bf38934f6b",
        host_key: "f6479f7e-01f4-49f1-a444-04bf38934f6b:ability:ab3",
        face: "front",
        line: 3,
        label: "chapter master",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "fbfe98f0-110b-4d4b-9240-2767b08acf68",
        host_key: "fbfe98f0-110b-4d4b-9240-2767b08acf68:static:front:n2",
        face: "front",
        line: 2,
        label: "hypertoxic miasma",
        host_kind: HeadingHostKind::QualifiedContinuousWithActivatedCompanion { companion_key: "fbfe98f0-110b-4d4b-9240-2767b08acf68:ability:granted:front:n2:quote:1" },
    },
    PrintedHeadingBinding {
        oracle_id: "fe7cc414-42d0-4dad-8516-7a0be0860a67",
        host_key: "fe7cc414-42d0-4dad-8516-7a0be0860a67:ability:ab2",
        face: "front",
        line: 2,
        label: "mental organism",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "fe7cc414-42d0-4dad-8516-7a0be0860a67",
        host_key: "fe7cc414-42d0-4dad-8516-7a0be0860a67:static:front:n3",
        face: "front",
        line: 3,
        label: "designed only for killing",
        host_kind: HeadingHostKind::Continuous,
    },
];

fn resolved_heading_face_id<'a>(
    record: &CardRecord,
    program: &'a CardProgram,
    src: &'a AbilityIR,
) -> Option<&'a str> {
    if let Some(fid) = src.resolved_face_id() {
        return program
            .faces
            .iter()
            .any(|face| face.face_id == fid)
            .then_some(fid);
    }
    if record.faces.is_empty() && program.faces.len() == 1 {
        Some(program.faces[0].face_id.as_str())
    } else {
        None
    }
}

fn heading_face_oracle_text<'a>(
    record: &'a CardRecord,
    face_id: &str,
    primary_face_id: &str,
) -> Option<&'a str> {
    if !record.faces.is_empty() {
        record
            .faces
            .iter()
            .find(|face| face.face_id == face_id)
            .map(|face| face.oracle_text.as_str())
    } else if face_id == primary_face_id {
        Some(record.oracle_text.as_str())
    } else {
        None
    }
}

/// Strict anchored em-dash heading matcher:
/// `^[ \t]*<label>[ \t]+\u{2014}[ \t]+\S`.
/// Rejects ASCII `-` / en-dash `\u{2013}` delimiters, missing delimiter whitespace,
/// quoted/parenthetical prefixes, and empty bodies while preserving internal hyphens
/// inside labels (e.g., `bio-plasmic scream`, `origami-fu`, `kal-if-fee`).
fn printed_heading_line_matches(
    face_text: &str,
    line_no: u32,
    label: &str,
    require_equip_body: bool,
) -> bool {
    let Some(idx) = line_no.checked_sub(1) else {
        return false;
    };
    let Some(line) = face_text.lines().nth(idx as usize) else {
        return false;
    };
    let trimmed = line.trim_start();
    let Some(prefix) = trimmed.get(..label.len()) else {
        return false;
    };
    if !prefix.eq_ignore_ascii_case(label) {
        return false;
    }
    let Some(after_label) = trimmed.get(label.len()..) else {
        return false;
    };
    let after_ws = after_label.trim_start_matches(|c: char| c == ' ' || c == '\t');
    if after_ws.len() == after_label.len() {
        return false;
    }
    let Some(after_dash) = after_ws.strip_prefix('\u{2014}') else {
        return false;
    };
    let body = after_dash.trim_start_matches(|c: char| c == ' ' || c == '\t');
    if body.len() == after_dash.len() || body.trim().is_empty() {
        return false;
    }
    if require_equip_body && !body.starts_with("Equip {") {
        return false;
    }
    true
}

fn ability_kind_matches_heading(kind: &AbilityKind, expected: HeadingHostKind) -> bool {
    match expected {
        HeadingHostKind::Triggered => matches!(kind, AbilityKind::Triggered { .. }),
        HeadingHostKind::Activated => matches!(kind, AbilityKind::Activated { .. }),
        HeadingHostKind::Continuous => matches!(kind, AbilityKind::Continuous { .. }),
        HeadingHostKind::QualifiedContinuous => {
            matches!(kind, AbilityKind::QualifiedContinuous { .. })
        }
        HeadingHostKind::CastCost => matches!(kind, AbilityKind::CastCost { .. }),
        HeadingHostKind::CastStaticRule => matches!(kind, AbilityKind::CastStaticRule { .. }),
        HeadingHostKind::DamageRule => matches!(kind, AbilityKind::DamageRule { .. }),
        HeadingHostKind::Entry => matches!(kind, AbilityKind::Entry { .. }),
        HeadingHostKind::StatDefinition => matches!(kind, AbilityKind::StatDefinition { .. }),
        HeadingHostKind::Equip { .. }
        | HeadingHostKind::QualifiedContinuousWithActivatedCompanion { .. } => false,
    }
}

/// Strict evidence-gated printed-heading binder for the 105 audited ordinary line-based
/// keyword candidates. Inserts a label into `actual_keywords` only when:
/// 1. `record.oracle_id` and `expected_keywords` match an audited binding tuple,
/// 2. the exact face/line matches `^<label>[ \t]+\u{2014}[ \t]+\S` (and `Equip {` for Equip),
/// 3. a unique source `AbilityIR` matches exact non-empty `src.key`, face, and `source_line`, AND
/// 4. the corresponding lowered host ability (plus Equip catalog `AttachSource` or Toxicrene's
///    quoted activated mana grant) is present with the exact required `AbilityKind`.
fn reconcile_printed_heading_keywords(
    record: &CardRecord,
    program: &CardProgram,
    primary_face_id: &str,
    expected_keywords: &BTreeSet<String>,
    primary_abilities: &[AbilityDefinition],
    secondary_abilities: &[AbilityDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    for binding in PRINTED_HEADING_BINDINGS {
        if binding.oracle_id != record.oracle_id || !expected_keywords.contains(binding.label) {
            continue;
        }
        let Some(face_text) = heading_face_oracle_text(record, binding.face, primary_face_id)
        else {
            continue;
        };
        let require_equip_body = matches!(binding.host_kind, HeadingHostKind::Equip { .. });
        if !printed_heading_line_matches(face_text, binding.line, binding.label, require_equip_body)
        {
            continue;
        }
        let mut matched_src = program.abilities.iter().filter(|cand| {
            !cand.key.is_empty()
                && cand.key == binding.host_key
                && resolved_heading_face_id(record, program, cand) == Some(binding.face)
                && cand.source_line() == Some(binding.line)
        });
        let Some(src) = matched_src.next() else {
            continue;
        };
        if matched_src.next().is_some() {
            continue;
        }
        let face_abilities = if binding.face == primary_face_id {
            primary_abilities
        } else {
            secondary_abilities
        };
        let host_ok = match binding.host_kind {
            HeadingHostKind::Equip { catalog_key } => {
                if !actual_keywords.contains("equip")
                    || src.template_id() != Some("printed-keyword-list-v1")
                {
                    false
                } else {
                    let mut matched_catalog = program.abilities.iter().filter(|cand| {
                        !cand.key.is_empty()
                            && cand.key == catalog_key
                            && resolved_heading_face_id(record, program, cand)
                                == Some(binding.face)
                    });
                    let catalog_src_ok =
                        matched_catalog.next().is_some() && matched_catalog.next().is_none();
                    let catalog_lowered_ok = face_abilities.iter().any(|ab| {
                        ab.id.as_str() == catalog_key
                            && matches!(ab.kind, AbilityKind::Activated { .. })
                            && ab
                                .instructions
                                .iter()
                                .any(|op| matches!(op, Operation::AttachSource { .. }))
                    });
                    catalog_src_ok && catalog_lowered_ok
                }
            }
            HeadingHostKind::QualifiedContinuousWithActivatedCompanion { companion_key } => {
                let outer_ok = face_abilities.iter().any(|ab| {
                    ab.id.as_str() == binding.host_key
                        && matches!(ab.kind, AbilityKind::QualifiedContinuous { .. })
                });
                let mut matched_companion = program.abilities.iter().filter(|cand| {
                    !cand.key.is_empty()
                        && cand.key == companion_key
                        && resolved_heading_face_id(record, program, cand) == Some(binding.face)
                        && cand.source_line() == Some(binding.line)
                });
                let companion_src_ok =
                    matched_companion.next().is_some() && matched_companion.next().is_none();
                let companion_lowered_ok = face_abilities.iter().any(|ab| {
                    ab.id.as_str() == companion_key
                        && matches!(ab.kind, AbilityKind::Activated { .. })
                });
                outer_ok && companion_src_ok && companion_lowered_ok
            }
            HeadingHostKind::StatDefinition => face_abilities.iter().any(|ab| {
                matches!(ab.kind, AbilityKind::StatDefinition { .. })
                    && (ab.id.as_str() == binding.host_key
                        || ab.id == format!("{}:power", binding.host_key)
                        || ab.id == format!("{}:toughness", binding.host_key))
            }),
            other => face_abilities.iter().any(|ab| {
                ab.id.as_str() == binding.host_key && ability_kind_matches_heading(&ab.kind, other)
            }),
        };
        if host_ok {
            actual_keywords.insert(binding.label.to_string());
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum ModalHostKind {
    Spell,
    Triggered,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct ModalBulletBinding {
    ordinal: u16,
    line: u32,
    label: &'static str,
    /// `true` when the bullet heading is an expected keyword tag to bind into
    /// `actual_keywords`; `false` for parity-only printed bullets (e.g. Secret
    /// Identity bullet 2 `"reveal"`).
    bind_keyword: bool,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct ModalHeadingBinding {
    oracle_id: &'static str,
    host_key: &'static str,
    face: &'static str,
    header_line: u32,
    host_kind: ModalHostKind,
    min_modes: u16,
    max_modes: u16,
    allow_repeat_modes: bool,
    bullets: &'static [ModalBulletBinding],
}

/// Audited modal bullet-heading bindings for the 17 `mode-heading` cards in
/// `kw122_modal.md` (13 `Spell`, 4 `Triggered`, 38 printed bullet lines,
/// 37 bound keyword labels). *Secret Identity* verifies both printed bullets
/// and lowered modes while binding only bullet 1 (`"conceal"`).
/// *T'Pring, Never Parted* (`29775eb6-f658-4839-a434-2fa063069f1c`) remains
/// held out upstream; tiered, random-mode, and no-mode cards are excluded.
const MODAL_HEADING_BINDINGS: &[ModalHeadingBinding] = &[
    ModalHeadingBinding {
        oracle_id: "101b2387-58a1-4ef9-8395-0024713e217b", // Test of Courage
        host_key: "101b2387-58a1-4ef9-8395-0024713e217b:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "alter the past",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "obliterate the transwarp network",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "1e2ee630-9d37-4396-ae18-697c1a3a4e62", // Pip-Boy 3000
        host_key: "1e2ee630-9d37-4396-ae18-697c1a3a4e62:trigger:front:n1",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Triggered,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "sort inventory",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "pick a perk",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 3,
                line: 4,
                label: "check map",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "4da9b548-898d-431b-8aa5-9cb7bf579219", // Set Phasers to . . .
        host_key: "4da9b548-898d-431b-8aa5-9cb7bf579219:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "stun",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "kill",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "78c423ad-1f8b-4262-b64f-a98899da9372", // Encounter the Unknown
        host_key: "78c423ad-1f8b-4262-b64f-a98899da9372:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "come in peace",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "shoot to kill",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "7d10ad59-e90d-4726-bd55-5680d7c21638", // You're Confronted by Robbers
        host_key: "7d10ad59-e90d-4726-bd55-5680d7c21638:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "stall for time",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "call for aid",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "8af57b80-bbc6-47ce-83f6-34ae8e2f5bd5", // Battle Menu
        host_key: "8af57b80-bbc6-47ce-83f6-34ae8e2f5bd5:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "attack",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "ability",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 3,
                line: 4,
                label: "magic",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 4,
                line: 5,
                label: "item",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "8cb700bb-daa5-4a26-bb84-e22bc11bdaff", // Test of Identity
        host_key: "8cb700bb-daa5-4a26-bb84-e22bc11bdaff:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "i am klingon",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "i am starfleet",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "9f1d416c-60de-4796-a513-097d1d9a2305", // Consider the Prime Directive
        host_key: "9f1d416c-60de-4796-a513-097d1d9a2305:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "interfere",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "observe",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "af2275ea-1085-4145-aa6b-36924d53d88a", // School Daze
        host_key: "af2275ea-1085-4145-aa6b-36924d53d88a:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "do homework",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "fight crime",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "beffaea5-beeb-4d4e-aca3-82c698caf6f8", // Test of Conviction
        host_key: "beffaea5-beeb-4d4e-aca3-82c698caf6f8:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "battle stations",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "begin negotiations",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "ccd248ec-1029-47cd-b6b4-876505efd9dd", // Ghastly Death Tyrant
        host_key: "ccd248ec-1029-47cd-b6b4-876505efd9dd:trigger:front:n1",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Triggered,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "disintegration ray",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "death ray",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "cd24de4f-ce88-4fbb-9e8d-93ea7c260b4c", // Test of Priorities
        host_key: "cd24de4f-ce88-4fbb-9e8d-93ea7c260b4c:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "power to engines",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "power to life support",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "d2664f28-49e1-46f8-a863-b217e961a57c", // Black Market Connections
        host_key: "d2664f28-49e1-46f8-a863-b217e961a57c:trigger:front:n1",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Triggered,
        min_modes: 1,
        max_modes: 3,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "sell contraband",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "buy information",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 3,
                line: 4,
                label: "hire a mercenary",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "e6637f9f-8293-43a5-a134-93799a016ecb", // Secret Identity
        host_key: "e6637f9f-8293-43a5-a134-93799a016ecb:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "conceal",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "reveal",
                bind_keyword: false,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "f1f77fb4-2c83-4cbf-894e-624abe6cd95f", // Perils of the Past
        host_key: "f1f77fb4-2c83-4cbf-894e-624abe6cd95f:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "use the relic",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "destroy the relic",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "f48f69c0-cca8-4f44-84cc-71e7cbbb9208", // Your Temple Is Under Attack
        host_key: "f48f69c0-cca8-4f44-84cc-71e7cbbb9208:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "pray for protection",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "strike a deal",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "f536a518-160e-4267-89da-3d34accc6d2c", // Flash Thompson, Spider-Fan
        host_key: "f536a518-160e-4267-89da-3d34accc6d2c:trigger:front:n2",
        face: "front",
        header_line: 2,
        host_kind: ModalHostKind::Triggered,
        min_modes: 1,
        max_modes: 2,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 3,
                label: "heckle",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 4,
                label: "hero worship",
                bind_keyword: true,
            },
        ],
    },
];

/// Strict anchored modal bullet-heading matcher:
/// `^[ \t]*\u{2022}[ \t]+<label>[ \t]+\u{2014}[ \t]+\S`.
fn modal_bullet_line_matches(face_text: &str, line_no: u32, label: &str) -> bool {
    let Some(idx) = line_no.checked_sub(1) else {
        return false;
    };
    let Some(line) = face_text.lines().nth(idx as usize) else {
        return false;
    };
    let Some(after_bullet) = line.trim_start().strip_prefix('\u{2022}') else {
        return false;
    };
    let trimmed = after_bullet.trim_start_matches(|c: char| c == ' ' || c == '\t');
    if trimmed.len() == after_bullet.len() {
        return false;
    }
    let Some(prefix) = trimmed.get(..label.len()) else {
        return false;
    };
    if !prefix.eq_ignore_ascii_case(label) {
        return false;
    }
    let Some(after_label) = trimmed.get(label.len()..) else {
        return false;
    };
    let after_ws = after_label.trim_start_matches(|c: char| c == ' ' || c == '\t');
    if after_ws.len() == after_label.len() {
        return false;
    }
    let Some(after_dash) = after_ws.strip_prefix('\u{2014}') else {
        return false;
    };
    let body = after_dash.trim_start_matches(|c: char| c == ' ' || c == '\t');
    body.len() != after_dash.len() && !body.trim().is_empty()
}

/// Strict evidence-gated modal bullet-heading binder for the 17 audited
/// `mode-heading` cards. All-or-nothing per modal host; inserts bound bullet
/// labels into `actual_keywords` only when:
/// 1. `record.oracle_id` matches an audited binding and every `bind_keyword`
///    bullet label is present in `expected_keywords`,
/// 2. the exact face's `header_line` ends with `\u{2014}`, every consecutive
///    bullet line matches `^• <label> — <body>` in exact printed ordinal order
///    (never sorted keyword order), and no extra bullet line follows,
/// 3. a unique source `AbilityIR` matches exact non-empty
///    `src.key == "{oracle_id}:{ability_id}" == binding.host_key`, face,
///    `source_line == binding.header_line`, and `target_schema` modal bounds
///    (`mode_count == 1`, `min_modes`, `max_modes`, `allow_repeat_modes`,
///    contiguous `mode_1..=mode_N` with non-empty `effects`), AND
/// 4. a unique lowered host `AbilityDefinition` on the same face matches
///    `binding.host_key`, `binding.host_kind`, exact lowered
///    `(mode_count, min_modes, max_modes, allow_repeat_modes)`, empty top-level
///    `targets`/`instructions`, `host.modes.len() == binding.bullets.len()`,
///    contiguous `ModeId(0..N)`, and non-empty `instructions` in every mode.
/// Caller MUST gate on `schema_version >= 6`.
fn reconcile_modal_heading_keywords(
    record: &CardRecord,
    program: &CardProgram,
    primary_face_id: &str,
    expected_keywords: &BTreeSet<String>,
    primary_abilities: &[AbilityDefinition],
    secondary_abilities: &[AbilityDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    for binding in MODAL_HEADING_BINDINGS {
        if binding.oracle_id != record.oracle_id {
            continue;
        }
        if !binding
            .bullets
            .iter()
            .filter(|b| b.bind_keyword)
            .all(|b| expected_keywords.contains(b.label))
        {
            continue;
        }
        let Some(face_text) = heading_face_oracle_text(record, binding.face, primary_face_id)
        else {
            continue;
        };
        let Some(header_idx) = binding.header_line.checked_sub(1) else {
            continue;
        };
        let Some(header_text) = face_text.lines().nth(header_idx as usize) else {
            continue;
        };
        if header_text.trim_start().starts_with('\u{2022}')
            || !header_text.trim_end().ends_with('\u{2014}')
        {
            continue;
        }
        let bullets_ok = binding.bullets.iter().enumerate().all(|(idx, bullet)| {
            let expected_ordinal = (idx as u16) + 1;
            let expected_line = binding.header_line.saturating_add((idx as u32) + 1);
            bullet.ordinal == expected_ordinal
                && bullet.line == expected_line
                && modal_bullet_line_matches(face_text, bullet.line, bullet.label)
        });
        if !bullets_ok {
            continue;
        }
        let after_last_idx = header_idx.saturating_add((binding.bullets.len() as u32) + 1);
        if face_text
            .lines()
            .nth(after_last_idx as usize)
            .is_some_and(|line| line.trim_start().starts_with('\u{2022}'))
        {
            continue;
        }

        let mut matched_src = program
            .abilities
            .iter()
            .filter(|cand| !cand.key.is_empty() && cand.key == binding.host_key);
        let Some(src) = matched_src.next() else {
            continue;
        };
        if matched_src.next().is_some()
            || src.ability_id.is_empty()
            || src.key != format!("{}:{}", record.oracle_id, src.ability_id)
            || resolved_heading_face_id(record, program, src) != Some(binding.face)
            || src.source_line() != Some(binding.header_line)
        {
            continue;
        }

        let Some(schema_map) = src.target_schema.as_ref().and_then(Value::as_object) else {
            continue;
        };
        let Some(src_mode_count) = schema_map
            .get("mode_count")
            .and_then(Value::as_u64)
            .and_then(|v| u16::try_from(v).ok())
        else {
            continue;
        };
        let src_min_modes = match schema_map.get("min_modes") {
            None => src_mode_count,
            Some(v) => match v.as_u64().and_then(|n| u16::try_from(n).ok()) {
                Some(n) => n,
                None => continue,
            },
        };
        let src_max_modes = match schema_map.get("max_modes") {
            None => src_mode_count,
            Some(v) => match v.as_u64().and_then(|n| u16::try_from(n).ok()) {
                Some(n) => n,
                None => continue,
            },
        };
        let src_allow_repeat = match schema_map.get("allow_repeat_modes") {
            None => false,
            Some(v) => match v.as_bool() {
                Some(b) => b,
                None => continue,
            },
        };
        let Some(src_modes) = schema_map.get("modes").and_then(Value::as_object) else {
            continue;
        };
        if src_mode_count != 1
            || src_min_modes != binding.min_modes
            || src_max_modes != binding.max_modes
            || src_allow_repeat != binding.allow_repeat_modes
            || src_modes.len() != binding.bullets.len()
        {
            continue;
        }
        let src_modes_ok = (1..=binding.bullets.len()).all(|ord| {
            src_modes
                .get(&format!("mode_{ord}"))
                .and_then(Value::as_object)
                .and_then(|m| m.get("effects"))
                .and_then(Value::as_array)
                .is_some_and(|fx| !fx.is_empty())
        });
        if !src_modes_ok {
            continue;
        }

        let face_abilities = if binding.face == primary_face_id {
            primary_abilities
        } else {
            secondary_abilities
        };
        let mut matched_host = face_abilities
            .iter()
            .filter(|ab| ab.id == binding.host_key);
        let Some(host) = matched_host.next() else {
            continue;
        };
        if matched_host.next().is_some() {
            continue;
        }
        let kind_ok = match binding.host_kind {
            ModalHostKind::Spell => matches!(host.kind, AbilityKind::Spell),
            ModalHostKind::Triggered => matches!(host.kind, AbilityKind::Triggered { .. }),
        };
        let (expected_mode_count, expected_min_modes, expected_max_modes) =
            if binding.min_modes == binding.max_modes {
                (
                    (binding.min_modes > 1).then_some(binding.min_modes),
                    None,
                    None,
                )
            } else {
                (None, Some(binding.min_modes), Some(binding.max_modes))
            };
        if !kind_ok
            || !host.targets.is_empty()
            || !host.instructions.is_empty()
            || host.mode_count != expected_mode_count
            || host.min_modes != expected_min_modes
            || host.max_modes != expected_max_modes
            || host.allow_repeat_modes != binding.allow_repeat_modes
            || host.modes.len() != binding.bullets.len()
        {
            continue;
        }
        let lowered_modes_ok = host.modes.iter().enumerate().all(|(idx, mode)| {
            mode.id == ModeId(idx as u16) && !mode.instructions.is_empty()
        });
        if !lowered_modes_ok {
            continue;
        }
        for bullet in binding.bullets {
            if bullet.bind_keyword {
                actual_keywords.insert(bullet.label.to_string());
            }
        }
    }
}

/// Strict composite-oracle face section extractor for MDFC/DFC records where
/// `record.faces` is empty and `record.oracle_text` encodes faces separated by
/// `\n//\n` with a leading `"{face_id}: "` prefix on the first line of each face.
fn composite_face_oracle_text(record: &CardRecord, face_id: &str) -> Option<String> {
    if !record.faces.is_empty() || !record.oracle_text.contains("\n//\n") {
        return None;
    }
    let prefix = format!("{face_id}: ");
    let mut matches = record.oracle_text.split("\n//\n").filter_map(|section| {
        let rest = section.strip_prefix(&prefix)?;
        Some(rest.to_string())
    });
    let text = matches.next()?;
    matches.next().is_none().then_some(text)
}

/// Strict double-locked keyword closure reconciliation for Wave 4B keyword packets:
/// - Dredge (+ paired mill): 11 cards (`dredge-keyword-replacement-v1` + `DrawReplacementRule::Dredge`)
/// - Evolve: 13 clean cards (`counter.producer.evolve` + `InterveningCondition::EvolveEntrantLarger` + `AddSourceCounters(+1/+1, 1)`); *Tyranid Prime* stays held on `"synapse creature"`
/// - Start your engines! / Max speed: 8 cards (`variant.speed.player` + `AbilityKind::StartYourEngines` / `PublicCondition::ControllerMaxSpeed`)
/// - Undaunted: 4 cards (`self-spell-cost-public-reduction-v1:undaunted` + `CastCostModifier` with `QueryDomain::OpponentCount`)
/// - Behold: 5 cards (`casting.additional_cost.fixed_behold` + `AlternativeCostOption::Behold`)
/// - Blight (alternative cast cost): 2 cards (`casting.additional_cost.fixed_blight` + `AlternativeCostOption::CounterPlacement` `-1/-1`)
/// - Gift: 2 cards (`casting.additional_cost.gift_card_spell` + `CostSpec.gift` `GiftKind::Card`)
/// - Formidable: 9 cards (strict `Formidable — ` line + `condition.characteristics.public_power_aggregate` + `PublicCondition::PublicPowerAggregateAtLeast(Power, Sum, 8)`)
/// - Endure (*Warden of the Grove*): `entrant-endure-original-source-counter-total-v1` + `Operation::Endure`
/// - Mobilize (*Avenger of the Fallen*): `mobilize-controller-graveyard-creature-count-v1` + `TriggerEvent::SelfAttacked` + `Operation::ChooseAttackingTokenDestinations`
/// - Landfall (composite DFC/MDFC faces, *Kazandu Mammoth // Kazandu Valley*): face-local `Landfall — ` line + `land.enter` + `Timing::Zone(Enter, Land)`
///
/// Matches strictly on unique `src.key == "{oracle_id}:{ability_id}"`, same face,
/// source `AbilityIR` evidence, and exact lowered host `AbilityDefinition`.
/// Keeps all labels strictly in `actual_keywords: BTreeSet<String>` (zero `enum Keyword` widening).
/// Caller MUST gate on `schema_version >= 6`.
fn reconcile_wave4b_keywords(
    record: &CardRecord,
    program: &CardProgram,
    primary_face_id: &str,
    expected_keywords: &BTreeSet<String>,
    primary_abilities: &[AbilityDefinition],
    secondary_abilities: &[AbilityDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    use _np_rules_native::game::artifacts::cost::{AlternativeCostOption, GiftKind, ObjectCost};
    use _np_rules_native::game::artifacts::entry::{DrawReplacementRule, EntryRule};
    use _np_rules_native::game::artifacts::instruction::CounterKind;
    use _np_rules_native::game::artifacts::instruction_path::visit_instruction_paths;
    use _np_rules_native::game::artifacts::quantity::{
        EffectiveStat, PowerAggregateReduction, PublicCondition, QueryDomain,
    };
    use _np_rules_native::game::events::{InterveningCondition, Timing, ZoneTiming};

    let unique_key_and_face = |src: &AbilityIR| -> Option<String> {
        if src.key.is_empty() || src.ability_id.is_empty() {
            return None;
        }
        if src.key != format!("{}:{}", record.oracle_id, src.ability_id) {
            return None;
        }
        let mut matches = program
            .abilities
            .iter()
            .filter(|cand| cand.key == src.key);
        let _ = matches.next()?;
        if matches.next().is_some() {
            return None;
        }
        resolved_heading_face_id(record, program, src).map(str::to_owned)
    };

    let unique_lowered_host = |face_id: &str, key: &str| -> Option<&AbilityDefinition> {
        let face_abilities = if face_id == primary_face_id {
            primary_abilities
        } else {
            secondary_abilities
        };
        let mut matched = face_abilities.iter().filter(|ab| ab.id == key);
        let host = matched.next()?;
        matched.next().is_none().then_some(host)
    };

    let has_op = |ability: &AbilityDefinition, pred: &dyn Fn(&Operation) -> bool| -> bool {
        let mut found = false;
        for body in ability.all_instruction_bodies() {
            let _ = visit_instruction_paths(body, |_, op| {
                if pred(op) {
                    found = true;
                }
            });
            if found {
                return true;
            }
        }
        false
    };

    // 1. Dredge (+ paired mill): CR 702.52a.
    if expected_keywords.contains("dredge") {
        let has_dredge = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if src.event != "draw"
                || src.template_id() != Some("dredge-keyword-replacement-v1")
                || !src.has_capability("zone.draw.library_to_hand")
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(
                host.kind,
                AbilityKind::Entry {
                    rule: EntryRule::DrawReplacement {
                        rule: DrawReplacementRule::Dredge { mill_count },
                    },
                } if mill_count > 0
            )
        });
        if has_dredge {
            actual_keywords.insert("dredge".to_string());
            if expected_keywords.contains("mill") {
                actual_keywords.insert("mill".to_string());
            }
        }
    }

    // 2. Evolve: CR 702.100a.
    if expected_keywords.contains("evolve") {
        let has_evolve = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if src.event != "creature.enter"
                || !src.has_capability("counter.producer.evolve")
                || !src.has_capability("counter.producer.fixed_effect")
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            let trigger_ok = matches!(
                &host.kind,
                AbilityKind::Triggered { event }
                    if event
                        .subscriptions()
                        .iter()
                        .any(|sub| sub.intervening == Some(InterveningCondition::EvolveEntrantLarger))
            );
            trigger_ok
                && has_op(host, &|op| {
                    matches!(
                        op,
                        Operation::AddSourceCounters {
                            kind: CounterKind::PlusOnePlusOne,
                            count: 1,
                        }
                    )
                })
        });
        if has_evolve {
            actual_keywords.insert("evolve".to_string());
        }
    }

    // 3. Start your engines! & Max speed: CR 702.179.
    if expected_keywords.contains("start your engines!") {
        let has_sye = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if src.template_id() != Some("start-engines-player-speed-v1")
                || !src.has_capability("variant.speed.player")
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(host.kind, AbilityKind::StartYourEngines)
        });
        if has_sye {
            actual_keywords.insert("start your engines!".to_string());
        }
    }
    if expected_keywords.contains("max speed") {
        let has_max_speed = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if !src.has_capability("variant.speed.player") {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            match &host.kind {
                AbilityKind::MaxSpeedScope { child_ability_id } => {
                    unique_lowered_host(&face_id, child_ability_id).is_some()
                }
                AbilityKind::QualifiedContinuous { modifier } => {
                    modifier.condition == Some(PublicCondition::ControllerMaxSpeed)
                }
                AbilityKind::Activated { activation } => {
                    activation.requirements.condition == Some(PublicCondition::ControllerMaxSpeed)
                }
                AbilityKind::Triggered { event } => event.subscriptions().iter().any(|sub| {
                    sub.intervening
                        == Some(InterveningCondition::Public {
                            condition: PublicCondition::ControllerMaxSpeed,
                        })
                }),
                _ => false,
            }
        });
        if has_max_speed {
            actual_keywords.insert("max speed".to_string());
        }
    }

    // 4. Undaunted: CR 702.125a.
    if expected_keywords.contains("undaunted") {
        let has_undaunted = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if src.template_id() != Some("self-spell-cost-public-reduction-v1:undaunted")
                || !src.has_capability("casting.cost.undaunted")
                || !src.has_capability("casting.cost.self_public_reduction")
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(
                &host.kind,
                AbilityKind::CastCost { modifier }
                    if modifier.applies_to_self
                        && modifier.generic_reduction == 1
                        && modifier.generic_increase == 0
                        && modifier
                            .quantity
                            .as_ref()
                            .is_some_and(|qty| qty.domain == QueryDomain::OpponentCount)
            )
        });
        if has_undaunted {
            actual_keywords.insert("undaunted".to_string());
        }
    }

    // 5. Behold (additional cast cost): CR 701.62.
    if expected_keywords.contains("behold") {
        let has_behold = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if !src.has_capability("casting.additional_cost.fixed_behold") {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            host.costs.as_ref().is_some_and(|costs| {
                costs.objects.iter().any(|obj| {
                    matches!(
                        obj,
                        ObjectCost::Alternative { options }
                            if options
                                .iter()
                                .any(|opt| matches!(opt, AlternativeCostOption::Behold { .. }))
                    )
                })
            })
        });
        if has_behold {
            actual_keywords.insert("behold".to_string());
        }
    }

    // 6. Blight (alternative additional cast cost placing -1/-1 counters).
    if expected_keywords.contains("blight") {
        let has_blight_cost = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if !src.has_capability("casting.additional_cost.fixed_blight") {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            host.costs.as_ref().is_some_and(|costs| {
                costs.objects.iter().any(|obj| {
                    matches!(
                        obj,
                        ObjectCost::Alternative { options }
                            if options.iter().any(|opt| matches!(
                                opt,
                                AlternativeCostOption::CounterPlacement {
                                    amount,
                                    counter: CounterKind::MinusOneMinusOne,
                                    ..
                                } if *amount > 0
                            ))
                    )
                })
            })
        });
        if has_blight_cost {
            actual_keywords.insert("blight".to_string());
        }
    }

    // 7. Gift a card: CR 702.174a.
    if expected_keywords.contains("gift") {
        let has_gift = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if !src.has_capability("casting.additional_cost.gift_card_spell") {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            host.costs
                .as_ref()
                .and_then(|c| c.gift.as_ref())
                .is_some_and(|gift| gift.kind == GiftKind::Card)
        });
        if has_gift {
            actual_keywords.insert("gift".to_string());
        }
    }

    // 8. Formidable: CR 207.2c ability word paired with power sum >= 8 condition.
    if expected_keywords.contains("formidable") {
        let is_formidable_cond = |cond: &PublicCondition| {
            matches!(
                cond,
                PublicCondition::PublicPowerAggregateAtLeast {
                    characteristic: EffectiveStat::Power,
                    reduction: PowerAggregateReduction::Sum,
                    minimum: 8,
                }
            )
        };
        let has_formidable = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            let Some(line) = src.source_line() else {
                return false;
            };
            if !src.has_capability("condition.characteristics.public_power_aggregate")
                || !src.has_capability("quantity_expression.public_characteristic_aggregate")
            {
                return false;
            }
            let Some(face_text) = heading_face_oracle_text(record, &face_id, primary_face_id)
            else {
                return false;
            };
            if !printed_heading_line_matches(face_text, line, "formidable", false) {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            match &host.kind {
                AbilityKind::Activated { activation } => activation
                    .requirements
                    .condition
                    .as_ref()
                    .is_some_and(is_formidable_cond),
                AbilityKind::Triggered { event } => event.subscriptions().iter().any(|sub| {
                    matches!(
                        &sub.intervening,
                        Some(InterveningCondition::Public { condition })
                            if is_formidable_cond(condition)
                    )
                }),
                _ => false,
            }
        });
        if has_formidable {
            actual_keywords.insert("formidable".to_string());
        }
    }

    // 9. Endure (dynamic `Operation::Endure` form, e.g. Warden of the Grove).
    if expected_keywords.contains("endure") {
        let has_endure = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if src.template_id() != Some("entrant-endure-original-source-counter-total-v1")
                || !src
                    .effects
                    .iter()
                    .any(|fx| fx.get("op").and_then(Value::as_str) == Some("endure"))
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            has_op(host, &|op| matches!(op, Operation::Endure { .. }))
        });
        if has_endure {
            actual_keywords.insert("endure".to_string());
        }
    }

    // 10. Mobilize (graveyard-count form, e.g. Avenger of the Fallen).
    // Uses `..` wildcard on `ChooseAttackingTokenDestinations` so it remains
    // compatible with `W4A-Repair-Attacking`'s `destination_scope` field.
    if expected_keywords.contains("mobilize") {
        let has_mobilize = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if let Some(count) = tokens::myriad::fixed_mobilize_count(src) {
                let Some(host) = unique_lowered_host(&face_id, &src.key) else { return false; };
                let Some(companion) = host.created_group_sacrifice_companion() else { return false; };
                return matches!(host.instructions.as_slice(), [Operation::ChooseAttackingTokenDestinations {
                    amount: _np_rules_native::game::artifacts::quantity::AmountExpr::Fixed(actual), ..
                }] if *actual == count)
                    && unique_lowered_host(&face_id, &companion).is_some_and(|child| child.is_created_group_sacrifice());
            }
            if src.template_id() != Some("mobilize-controller-graveyard-creature-count-v1")
                || !src.effects.iter().any(|fx| {
                    fx.get("op").and_then(Value::as_str)
                        == Some("choose_fixed_attacking_token_destinations")
                })
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(
                host.kind,
                AbilityKind::Triggered {
                    event: TriggerEvent::SelfAttacked,
                }
            ) && has_op(host, &|op| {
                matches!(op, Operation::ChooseAttackingTokenDestinations { .. })
            })
        });
        if has_mobilize {
            actual_keywords.insert("mobilize".to_string());
        }
    }

    // 11. Landfall on composite DFC/MDFC oracle text (where `record.faces` is empty
    // and each section starts with `"{face_id}: "`, e.g. Kazandu Mammoth // Kazandu Valley).
    if expected_keywords.contains("landfall") && !actual_keywords.contains("landfall") {
        let has_composite_landfall = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            let Some(line) = src.source_line() else {
                return false;
            };
            if src.event != "land.enter" {
                return false;
            }
            let Some(face_text) = composite_face_oracle_text(record, &face_id).or_else(|| {
                heading_face_oracle_text(record, &face_id, primary_face_id).map(str::to_owned)
            }) else {
                return false;
            };
            if !printed_heading_line_matches(&face_text, line, "landfall", false) {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(
                &host.kind,
                AbilityKind::Triggered { event }
                    if event.subscriptions().iter().any(|sub| {
                        matches!(
                            &sub.timing,
                            Timing::Zone {
                                transition: ZoneTiming::Enter,
                                predicate,
                                ..
                            } if predicate.types_all.contains(&CardType::Land)
                        )
                    })
            )
        });
        if has_composite_landfall {
            actual_keywords.insert("landfall".to_string());
        }
    }
}

/// Strict double-locked keyword closure reconciliation for Wave 5A keyword packets:
/// - Prepared (28 cards): `preparation-enters-prepared-v1` + `replacement.zone.prepared-entry.v1` + `EntryRule::EntersPrepared`
/// - Daybound / Nightbound / Transform (21 cards): distinct faces carrying `daybound-static-v1` / `nightbound-static-v1` + `AbilityKind::Daybound` / `AbilityKind::Nightbound`
/// - Incubate (+ paired Transform, 18 cards): `token.creation.incubate` + `permanent.transform.face_change` + `op: "incubate"` + `Operation::Incubate`
/// - Spree (8 cards): `casting.additional_cost.spree_fixed_modes` + `CostSpec.mode_mana_prices` with `max_modes == modes.len()`
/// - Tiered (+ bullet labels, 3 cards): `casting.additional_cost.tiered_fixed_modes` + contiguous `mode_labels` + anchored bullet lines + `CostSpec.mode_mana_prices` with `max_modes == 1`
/// - Escalate (1 card): `casting.escalate.fixed_mana` + `CostSpec.escalate` matching `modes.len()`
/// - Qualified hexproof (`hexproof` / `hexproof from`, 1 card): `target.protection.hexproof_qualified` + `QualifiedContinuousModifier.hexproof_from{,_qualities}`
/// - Synapse creature (1 card): `continuous-fixed-keyword-event-grant-v1` + anchored heading line + `QualifiedContinuousModifier.granted_abilities`
/// - Kal-if-fee (1 card): `entry-optional-fight-watched-death-draw-v1` + anchored heading line + `Triggered` + `Operation::OptionalControlled`
/// - Granted/token/choice keywords (5 cards): `first strike` (`Continuous`), `indestructible` (`ModifySelectionCharacteristics`), `lifelink` (`CreateToken` derivative), `vigilance` (`ChooseOption`)
/// - Library keyword search filter (`hexproof` / `reach`, 1 card): `library.search.creature_keyword_top` + `LibrarySelection::SearchLibrary { filter.keywords_any }`
///
/// Explicitly holds out upstream/uncompiled items (`no-host`, `random-modes`, `blitz`, `no-mode`,
/// `escape`, `mill`, `toxic`), `siege` (11 cards awaiting defeat-transform trigger), and `paradigm`
/// (3 cards awaiting recurring-copy artifact).
/// Caller MUST gate on `schema_version >= 6`.
fn reconcile_wave5a_keywords(
    record: &CardRecord,
    program: &CardProgram,
    primary_face_id: &str,
    expected_keywords: &BTreeSet<String>,
    primary_abilities: &[AbilityDefinition],
    secondary_abilities: &[AbilityDefinition],
    derivatives: &[TokenDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    use _np_rules_native::game::artifacts::entry::EntryRule;
    use _np_rules_native::game::artifacts::instruction_path::visit_instruction_paths;
    use _np_rules_native::game::artifacts::LibrarySelection;

    let unique_key_and_face = |src: &AbilityIR| -> Option<String> {
        if src.key.is_empty() || src.ability_id.is_empty() {
            return None;
        }
        if src.key != format!("{}:{}", record.oracle_id, src.ability_id) {
            return None;
        }
        let mut matches = program
            .abilities
            .iter()
            .filter(|cand| cand.key == src.key);
        let first = matches.next()?;
        if matches.next().is_some() || !std::ptr::eq(first, src) {
            return None;
        }
        resolved_heading_face_id(record, program, src).map(str::to_owned)
    };

    let unique_lowered_host = |face_id: &str, key: &str| -> Option<&AbilityDefinition> {
        let face_abilities = if face_id == primary_face_id {
            primary_abilities
        } else {
            secondary_abilities
        };
        let mut matched = face_abilities.iter().filter(|ab| ab.id == key);
        let host = matched.next()?;
        matched.next().is_none().then_some(host)
    };

    let has_op = |ability: &AbilityDefinition, pred: &dyn Fn(&Operation) -> bool| -> bool {
        let mut found = false;
        for body in ability.all_instruction_bodies() {
            let _ = visit_instruction_paths(body, |_, op| {
                if pred(op) {
                    found = true;
                }
            });
            if found {
                return true;
            }
        }
        false
    };

    // 1. Prepared (28 cards): `preparation-enters-prepared-v1` + `EntryRule::EntersPrepared`.
    if expected_keywords.contains("prepared") {
        let has_prepared = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            let has_handler = src.handlers.iter().any(|h| {
                h.get("handler_id").and_then(Value::as_str)
                    == Some("replacement.zone.prepared-entry.v1")
            });
            if src.template_id() != Some("preparation-enters-prepared-v1")
                || !src.has_capability("card.preparation.fixed_entry_spell")
                || src.active_zone != "all"
                || !has_handler
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(
                host.kind,
                AbilityKind::Entry {
                    rule: EntryRule::EntersPrepared,
                }
            )
        });
        if has_prepared {
            actual_keywords.insert("prepared".to_string());
        }
    }

    // 2. Daybound / Nightbound / Transform (21 cards): CR 702.145.
    if expected_keywords.contains("daybound") || expected_keywords.contains("nightbound") {
        let daybound_face = program.abilities.iter().find_map(|src| {
            let face_id = unique_key_and_face(src)?;
            if src.event != "continuous"
                || src.active_zone != "battlefield"
                || src.template_id() != Some("daybound-static-v1")
                || !src.has_capability("card_form.day_night")
            {
                return None;
            }
            let host = unique_lowered_host(&face_id, &src.key)?;
            matches!(host.kind, AbilityKind::Daybound).then_some(face_id)
        });
        let nightbound_face = program.abilities.iter().find_map(|src| {
            let face_id = unique_key_and_face(src)?;
            if src.event != "continuous"
                || src.active_zone != "battlefield"
                || src.template_id() != Some("nightbound-static-v1")
                || !src.has_capability("card_form.day_night")
            {
                return None;
            }
            let host = unique_lowered_host(&face_id, &src.key)?;
            matches!(host.kind, AbilityKind::Nightbound).then_some(face_id)
        });
        if daybound_face.is_some() && expected_keywords.contains("daybound") {
            actual_keywords.insert("daybound".to_string());
        }
        if nightbound_face.is_some() && expected_keywords.contains("nightbound") {
            actual_keywords.insert("nightbound".to_string());
        }
        if let (Some(day_f), Some(night_f)) = (daybound_face, nightbound_face) {
            if day_f != night_f
                && !secondary_abilities.is_empty()
                && expected_keywords.contains("transform")
            {
                actual_keywords.insert("transform".to_string());
            }
        }
    }

    // 3. Incubate (+ paired transform, 18 cards): CR 701.51a.
    if expected_keywords.contains("incubate") {
        let has_incubate = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if let Ok(Some((event, operations))) = triggers::cast_results::lower(6, src)
                && matches!(operations.as_slice(), [Operation::Incubate { .. }])
            {
                return unique_lowered_host(&face_id, &src.key).is_some_and(|host|
                    host.kind == (AbilityKind::Triggered { event }) && host.instructions == operations);
            }
            if !src.has_capability("token.creation.incubate")
                || !src.has_capability("permanent.transform.face_change")
                || !src
                    .effects
                    .iter()
                    .any(|fx| fx.get("op").and_then(Value::as_str) == Some("incubate"))
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            has_op(host, &|op| matches!(op, Operation::Incubate { .. }))
        });
        if has_incubate {
            actual_keywords.insert("incubate".to_string());
            if expected_keywords.contains("transform") {
                actual_keywords.insert("transform".to_string());
            }
        }
    }

    // 4. Spree (8 cards): CR 702.172.
    if expected_keywords.contains("spree") {
        let has_spree = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if !src.has_capability("casting.additional_cost.spree_fixed_modes")
                || !src.has_capability("choice.modal.fixed_nonrepeating")
                || src
                    .cost_schema
                    .as_ref()
                    .and_then(|c| c.get("spree"))
                    .is_none()
                || src
                    .target_schema
                    .as_ref()
                    .and_then(|t| t.get("modes"))
                    .is_none()
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(host.kind, AbilityKind::Spell)
                && host.modes.len() >= 2
                && host
                    .costs
                    .as_ref()
                    .and_then(|c| c.mode_mana_prices.as_ref())
                    .is_some_and(|m| {
                        m.mode_costs.len() == host.modes.len()
                            && usize::from(m.max_modes) == host.modes.len()
                    })
        });
        if has_spree {
            actual_keywords.insert("spree".to_string());
        }
    }

    // 5. Tiered (+ bullet labels, 3 cards): CR 702.181.
    if expected_keywords.contains("tiered") {
        for src in &program.abilities {
            let Some(face_id) = unique_key_and_face(src) else {
                continue;
            };
            let Some(header_line) = src.source_line() else {
                continue;
            };
            if !src.has_capability("casting.additional_cost.tiered_fixed_modes")
                || !src.has_capability("choice.modal.fixed_nonrepeating")
            {
                continue;
            }
            let Some(labels_map) = src
                .cost_schema
                .as_ref()
                .and_then(|c| c.get("tiered"))
                .and_then(|t| t.get("mode_labels"))
                .and_then(Value::as_object)
            else {
                continue;
            };
            if labels_map.len() < 2 {
                continue;
            }
            let Some(face_text) = heading_face_oracle_text(record, &face_id, primary_face_id)
            else {
                continue;
            };
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                continue;
            };
            if !matches!(host.kind, AbilityKind::Spell)
                || host.modes.len() != labels_map.len()
                || !host
                    .costs
                    .as_ref()
                    .and_then(|c| c.mode_mana_prices.as_ref())
                    .is_some_and(|m| m.mode_costs.len() == host.modes.len() && m.max_modes == 1)
            {
                continue;
            }
            let mut verified_labels = Vec::with_capacity(labels_map.len());
            let mut all_ok = true;
            for idx in 1..=labels_map.len() {
                let Some(label) = labels_map
                    .get(&format!("mode_{idx}"))
                    .and_then(Value::as_str)
                else {
                    all_ok = false;
                    break;
                };
                if !modal_bullet_line_matches(face_text, header_line.saturating_add(idx as u32), label)
                {
                    all_ok = false;
                    break;
                }
                verified_labels.push(label.to_ascii_lowercase());
            }
            if all_ok {
                actual_keywords.insert("tiered".to_string());
                for label in verified_labels {
                    if expected_keywords.contains(&label) {
                        actual_keywords.insert(label);
                    }
                }
                break;
            }
        }
    }

    // 6. Escalate (1 card): CR 702.120a.
    if expected_keywords.contains("escalate") {
        let has_escalate = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            let has_cost_carrier = src.cost_schema.as_ref().and_then(Value::as_object).is_some_and(
                |c| {
                    c.contains_key("escalate_mana")
                        || c.contains_key("escalate_tap")
                        || c.contains_key("escalate_discard")
                },
            );
            if !src.has_capability("casting.escalate.fixed_mana")
                || !src.has_capability("choice.modal.fixed_nonrepeating")
                || !has_cost_carrier
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(host.kind, AbilityKind::Spell)
                && host.modes.len() >= 2
                && host
                    .costs
                    .as_ref()
                    .and_then(|c| c.escalate.as_ref())
                    .is_some_and(|e| usize::from(e.mode_count) == host.modes.len())
        });
        if has_escalate {
            actual_keywords.insert("escalate".to_string());
        }
    }

    // 6b. Entwine (20 cards): CR 702.42a.
    if expected_keywords.contains("entwine") {
        let has_entwine = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            let has_cost_carrier = src
                .cost_schema
                .as_ref()
                .and_then(Value::as_object)
                .is_some_and(|c| c.contains_key("entwine"));
            if !src.has_capability("casting.additional_cost.entwine_fixed_modes")
                || !src.has_capability("choice.modal.fixed_nonrepeating")
                || !has_cost_carrier
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(host.kind, AbilityKind::Spell)
                && host.modes.len() >= 2
                && host
                    .costs
                    .as_ref()
                    .and_then(|c| c.entwine.as_ref())
                    .is_some_and(|e| e.mode_ids.len() == host.modes.len())
        });
        if has_entwine {
            actual_keywords.insert("entwine".to_string());
        }
    }

    // 6c. Conspire (10 cards): CR 702.78.
    if expected_keywords.contains("conspire") {
        let has_conspire = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if src.event != "cast.cost"
                || !src.has_capability("casting.additional_cost.conspire_fixed_tap")
            {
                return false;
            }
            let Some(instance_id) = src.handlers.iter().find_map(|row| {
                if row.get("handler_id").and_then(Value::as_str)
                    != Some("casting.conspire.fixed-tap.v1")
                {
                    return None;
                }
                row.get("conspire")
                    .and_then(|c| c.get("instance_id"))
                    .and_then(Value::as_str)
            }) else {
                return false;
            };
            let face_abilities = if face_id == primary_face_id {
                primary_abilities
            } else {
                secondary_abilities
            };
            face_abilities.iter().any(|ab| {
                matches!(ab.kind, AbilityKind::Spell)
                    && ab.costs.as_ref().is_some_and(|c| {
                        c.conspire.iter().any(|spec| spec.instance_id == instance_id)
                    })
            })
        });
        if has_conspire {
            actual_keywords.insert("conspire".to_string());
        }
    }

    // 7. Qualified hexproof (`hexproof` / `hexproof from`, CR 702.11d).
    if expected_keywords.contains("hexproof") || expected_keywords.contains("hexproof from") {
        let has_qualified_hexproof = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if src.event != "continuous"
                || src.template_id() != Some("printed-keyword-list-v1")
                || !src.has_capability("target.protection.hexproof_qualified")
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(
                &host.kind,
                AbilityKind::QualifiedContinuous { modifier }
                    if !modifier.hexproof_from.is_empty()
                        || !modifier.hexproof_from_qualities.is_empty()
            )
        });
        if has_qualified_hexproof {
            if expected_keywords.contains("hexproof") {
                actual_keywords.insert("hexproof".to_string());
            }
            if expected_keywords.contains("hexproof from") {
                actual_keywords.insert("hexproof from".to_string());
            }
        }
    }

    // 8. Synapse creature (keyword-event grant heading, e.g. Tyranid Prime).
    if expected_keywords.contains("synapse creature") {
        let has_synapse = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            let Some(line) = src.source_line() else {
                return false;
            };
            if src.event != "characteristics.evaluate"
                || src.template_id() != Some("continuous-fixed-keyword-event-grant-v1")
                || !src.has_capability("continuous.ability.fixed_keyword_event_grant")
                || !src.has_capability("counter.producer.evolve")
            {
                return false;
            }
            let Some(face_text) = heading_face_oracle_text(record, &face_id, primary_face_id)
            else {
                return false;
            };
            if !printed_heading_line_matches(face_text, line, "synapse creature", false) {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(
                &host.kind,
                AbilityKind::QualifiedContinuous { modifier }
                    if !modifier.granted_abilities.is_empty()
            )
        });
        if has_synapse {
            actual_keywords.insert("synapse creature".to_string());
        }
    }

    // 9. Kal-if-fee (T'Pring, Never Parted): held fail-closed until admission/header.rs
    // and runtime delayed death-draw represent both optional fight and watched-death draw.
    let _ = expected_keywords.contains("kal-if-fee");

    // 10. Granted / token / choice keywords (5 cards): exact lowered keyword witness.
    if expected_keywords.contains("first strike") {
        let has_first_strike_grant = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if !src.has_capability("combat.damage.participation.strike_steps")
                || !src.has_capability("continuous.attached.fixed_characteristics")
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(
                &host.kind,
                AbilityKind::Continuous { modifier }
                    if modifier.modifier.keywords.contains(&Keyword::FirstStrike)
            )
        });
        if has_first_strike_grant {
            actual_keywords.insert("first strike".to_string());
        }
    }
    if expected_keywords.contains("indestructible") {
        let has_indestructible_grant = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if !src.has_capability("permanent.indestructible.ordinary") {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            has_op(host, &|op| {
                matches!(
                    op,
                    Operation::ModifySelectionCharacteristics { keywords, .. }
                        if keywords.contains(&Keyword::Indestructible)
                )
            })
        });
        if has_indestructible_grant {
            actual_keywords.insert("indestructible".to_string());
        }
    }
    if expected_keywords.contains("lifelink") {
        let has_lifelink_token = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if !src.has_capability("damage.result.lifelink")
                || !src.has_capability("token.creation.fixed_definition")
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            has_op(host, &|op| {
                matches!(
                    op,
                    Operation::CreateToken { token, .. }
                        if derivatives
                            .iter()
                            .any(|tok| tok.id == *token && tok.keywords.contains(&Keyword::Lifelink))
                )
            })
        });
        if has_lifelink_token {
            actual_keywords.insert("lifelink".to_string());
        }
    }
    if expected_keywords.contains("vigilance") {
        let has_vigilance_choice = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if !src.has_capability("combat.attack.vigilance") {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            has_op(host, &|op| {
                matches!(
                    op,
                    Operation::ChooseOption { options, .. }
                        if options.iter().flatten().any(|inner| match inner {
                            Operation::ModifySelection { modifier, .. }
                            | Operation::ModifyTarget { modifier, .. } => {
                                modifier.keywords.contains(&Keyword::Vigilance)
                            }
                            _ => false,
                        })
                )
            })
        });
        if has_vigilance_choice {
            actual_keywords.insert("vigilance".to_string());
        }
    }

    // 11. Qualified creature keyword library search filter (e.g. Mwonvuli Beast Tracker).
    for kw in ["hexproof", "reach"] {
        if !expected_keywords.contains(kw) || actual_keywords.contains(kw) {
            continue;
        }
        let has_search_filter = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if !src.has_capability("library.search.creature_keyword_top")
                || !src.has_capability("library.search.qualified_card")
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            has_op(host, &|op| {
                matches!(
                    op,
                    Operation::Library {
                        instruction: LibraryInstruction::Selection {
                            selection: LibrarySelection::SearchLibrary { filter, .. },
                        },
                    } if filter.keywords_any.iter().any(|k| k.eq_ignore_ascii_case(kw))
                )
            })
        });
        if has_search_filter {
            actual_keywords.insert(kw.to_string());
        }
    }
}

/// Strict AST-witnessed keyword closure reconciliation for Wave 7A keywords (schema-v6 gated).
///
/// Every keyword is added ONLY when the card's actual lowered typed `AbilityDefinition` /
/// `Operation` / `TriggerEvent` / `ActivationSpec` / `EntryRule` / `DamageRule` /
/// `TokenCreationReplacementRule` / `CastPermission` proves that exact mechanic is compiled:
/// - `transform`: `CastPermission::Disturb` (distinct faces, with secondary face) or
///   `Operation::ReanimateAttachmentDeparture { transformed: true }` (with secondary face).
///   Siege defeat-transform (11 cards) remains deferred.
/// - `splice`: `AbilityKind::Splice { .. }`
/// - `ascend`: `AbilityKind::Ascend`
/// - `encore`: `ActivationAccess::GraveyardOwner` + `Operation::EncoreTokens`
/// - `exploit`: `Operation::Exploit` or `Timing::SelfExploited` subscription
/// - `monstrosity`: `Operation::Monstrosity { .. }`
/// - `renown`: `Operation::Renown { .. }`
/// - `unleash`: `EntryRule::OptionalCounters { +1/+1, 1 }` AND `QualifiedContinuous`
///   `CantBlock` guarded by `SourceCounterAtLeast { +1/+1, 1 }` on `SourceObject`
/// - `graft`: `EntryRule::PlusOneCounters { amount > 0 }` AND `Operation::OfferGraftCounterMovement`
/// - `equip`: `ActivationSpec.requirements.attachment == Some(AttachmentActivation::Equip)`
/// - `kinship`: `Operation::KinshipReveal { .. }`
/// - `reconfigure`: both `ReconfigureAttach` and `ReconfigureUnattach` activations
/// - `forecast`: `ActivationAccess::HandOwner` + `activation.requirements.forecast`
/// - `mill`: `DamageRule::PreventAllWithAftermath { MillRecipient | MillOpponents }` or
///   `DamageRule::ReplaceWithCountersAndMill` (positive factor)
/// - `treasure` / `food`: `TokenCreationReplacement` adding a matching subtype or
///   `TokenReplacementEffect::ReplacePredefinedArtifactSet`
///
/// Read Ahead is checked separately against the complete Saga chapter and entry rules.
/// 11 Siege `transform` cards (awaiting defeat-transform trigger), `Typhoid Mary, Fractured` (`treasure`).
fn reconcile_wave7a_keywords(
    expected_keywords: &BTreeSet<String>,
    primary_abilities: &[AbilityDefinition],
    secondary_abilities: &[AbilityDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    use _np_rules_native::game::artifacts::activation_requirements::AttachmentActivation;
    use _np_rules_native::game::artifacts::continuous::RecipientBinding;
    use _np_rules_native::game::artifacts::damage_rules::{DamagePreventionAftermath, DamageRule};
    use _np_rules_native::game::artifacts::entry::EntryRule;
    use _np_rules_native::game::artifacts::instruction::CounterKind;
    use _np_rules_native::game::artifacts::instruction_path::visit_instruction_paths;
    use _np_rules_native::game::artifacts::TokenReplacementEffect;
    use _np_rules_native::game::artifacts::quantity::PublicCondition;
    use _np_rules_native::game::combat::declaration_rules::DeclarationRestriction;
    use _np_rules_native::game::events::Timing;

    let has_op = |ability: &AbilityDefinition, pred: &dyn Fn(&Operation) -> bool| -> bool {
        let mut found = false;
        for body in ability.all_instruction_bodies() {
            let _ = visit_instruction_paths(body, |_, op| {
                if pred(op) {
                    found = true;
                }
            });
            if found {
                return true;
            }
        }
        false
    };

    let all_abilities = || primary_abilities.iter().chain(secondary_abilities.iter());

    if expected_keywords.contains("transform")
        && !actual_keywords.contains("transform")
        && !secondary_abilities.is_empty()
    {
        let has_disturb_transform = all_abilities().any(|ab| {
            matches!(
                &ab.kind,
                AbilityKind::CastPermission {
                    permission: CastPermission::Disturb {
                        front_face,
                        back_face,
                        ..
                    },
                } if front_face != back_face
            )
        });
        let has_attachment_return_transform = all_abilities().any(|ab| {
            has_op(ab, &|op| {
                matches!(
                    op,
                    Operation::ReanimateAttachmentDeparture {
                        transformed: true,
                        ..
                    }
                )
            })
        });
        if has_disturb_transform || has_attachment_return_transform {
            actual_keywords.insert("transform".to_string());
        }
    }

    if expected_keywords.contains("splice")
        && all_abilities().any(|ab| matches!(ab.kind, AbilityKind::Splice { .. }))
    {
        actual_keywords.insert("splice".to_string());
    }

    if expected_keywords.contains("ascend")
        && all_abilities().any(|ab| matches!(ab.kind, AbilityKind::Ascend))
    {
        actual_keywords.insert("ascend".to_string());
    }

    if expected_keywords.contains("encore")
        && all_abilities().any(|ab| {
            matches!(
                &ab.kind,
                AbilityKind::Activated { activation }
                    if activation.access == ActivationAccess::GraveyardOwner
            ) && has_op(ab, &|op| matches!(op, Operation::EncoreTokens))
        })
    {
        actual_keywords.insert("encore".to_string());
    }

    if expected_keywords.contains("exploit")
        && all_abilities().any(|ab| {
            has_op(ab, &|op| matches!(op, Operation::Exploit))
                || matches!(
                    &ab.kind,
                    AbilityKind::Triggered { event }
                        if event
                            .subscriptions()
                            .iter()
                            .any(|sub| matches!(sub.timing, Timing::SelfExploited))
                )
        })
    {
        actual_keywords.insert("exploit".to_string());
    }

    if expected_keywords.contains("monstrosity")
        && all_abilities().any(|ab| has_op(ab, &|op| matches!(op,
            Operation::Monstrosity { .. } | Operation::MonstrosityFromControlledCreatureCounters)))
    {
        actual_keywords.insert("monstrosity".to_string());
    }

    if expected_keywords.contains("renown")
        && all_abilities().any(|ab| has_op(ab, &|op| matches!(op, Operation::Renown { .. })))
    {
        actual_keywords.insert("renown".to_string());
    }

    if expected_keywords.contains("unleash") {
        let has_entry = all_abilities().any(|ab| {
            matches!(
                ab.kind,
                AbilityKind::Entry {
                    rule: EntryRule::OptionalCounters {
                        counter: CounterKind::PlusOnePlusOne,
                        amount: 1,
                    },
                }
            )
        });
        let has_cant_block = all_abilities().any(|ab| {
            matches!(
                &ab.kind,
                AbilityKind::QualifiedContinuous { modifier }
                    if matches!(modifier.base.recipients, RecipientBinding::SourceObject { .. })
                        && modifier.condition
                            == Some(PublicCondition::SourceCounterAtLeast {
                                counter: CounterKind::PlusOnePlusOne,
                                minimum: 1,
                            })
                        && modifier
                            .declaration_rules
                            .contains(&DeclarationRestriction::CantBlock)
            )
        });
        if has_entry && has_cant_block {
            actual_keywords.insert("unleash".to_string());
        }
    }

    if expected_keywords.contains("graft") {
        let has_entry = all_abilities().any(|ab| {
            matches!(
                ab.kind,
                AbilityKind::Entry {
                    rule: EntryRule::PlusOneCounters { amount },
                } if amount > 0
            )
        });
        let has_move = all_abilities()
            .any(|ab| has_op(ab, &|op| matches!(op, Operation::OfferGraftCounterMovement)));
        if has_entry && has_move {
            actual_keywords.insert("graft".to_string());
        }
    }

    if expected_keywords.contains("equip")
        && all_abilities().any(|ab| {
            matches!(
                &ab.kind,
                AbilityKind::Activated { activation }
                    if activation.requirements.attachment == Some(AttachmentActivation::Equip)
            )
        })
    {
        actual_keywords.insert("equip".to_string());
    }

    if expected_keywords.contains("kinship")
        && all_abilities().any(|ab| has_op(ab, &|op| matches!(op, Operation::KinshipReveal { .. })))
    {
        actual_keywords.insert("kinship".to_string());
    }

    if expected_keywords.contains("reconfigure") {
        let has_attach = all_abilities().any(|ab| {
            matches!(
                &ab.kind,
                AbilityKind::Activated { activation }
                    if activation.requirements.attachment
                        == Some(AttachmentActivation::ReconfigureAttach)
            )
        });
        let has_unattach = all_abilities().any(|ab| {
            matches!(
                &ab.kind,
                AbilityKind::Activated { activation }
                    if activation.requirements.attachment
                        == Some(AttachmentActivation::ReconfigureUnattach)
            )
        });
        if has_attach && has_unattach {
            actual_keywords.insert("reconfigure".to_string());
        }
    }

    if expected_keywords.contains("forecast")
        && all_abilities().any(|ab| {
            matches!(
                &ab.kind,
                AbilityKind::Activated { activation }
                    if activation.access == ActivationAccess::HandOwner
                        && activation.requirements.forecast
            )
        })
    {
        actual_keywords.insert("forecast".to_string());
    }

    if expected_keywords.contains("mill")
        && !actual_keywords.contains("mill")
        && all_abilities().any(|ab| match &ab.kind {
            AbilityKind::DamageRule { rule } => match rule {
                DamageRule::PreventAllWithAftermath {
                    aftermath:
                        DamagePreventionAftermath::MillRecipient { factor }
                        | DamagePreventionAftermath::MillOpponents { factor },
                    ..
                } => *factor > 0,
                DamageRule::ReplaceWithCountersAndMill { mill_factor, .. } => *mill_factor > 0,
                _ => false,
            },
            _ => false,
        })
    {
        actual_keywords.insert("mill".to_string());
    }

    for subtype in ["treasure", "food"] {
        if expected_keywords.contains(subtype)
            && !actual_keywords.contains(subtype)
            && all_abilities().any(|ab| match &ab.kind {
                AbilityKind::TokenCreationReplacement { rule } => match &rule.effect {
                    TokenReplacementEffect::AddTokens { token, .. } => token
                        .subtypes
                        .iter()
                        .any(|s| s.eq_ignore_ascii_case(subtype)),
                    TokenReplacementEffect::ReplacePredefinedArtifactSet => true,
                    _ => false,
                },
                _ => false,
            })
        {
            actual_keywords.insert(subtype.to_string());
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn enchanted_fight_keyword_evidence_requires_an_executable_fight_operation() {
        let mut ability = AbilityDefinition {
            id: "aura:fight".into(),
            kind: AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
            targets: vec![], target_groups: vec![], instructions: vec![],
            costs: None, modes: vec![], mode_count: None, min_modes: None,
            max_modes: None, allow_repeat_modes: false,
        };
        for target in [None, Some(0)] {
            ability.instructions = vec![Operation::FightWithEnchantedCreature { target }];
            assert!(collect_lowered_keyword_evidence(std::slice::from_ref(&ability), &[]).unwrap().has_fight);
        }
        ability.instructions = vec![Operation::Damage { target: 0, amount: 2 }];
        assert!(!collect_lowered_keyword_evidence(&[ability], &[]).unwrap().has_fight);
    }
    use serde_json::json;

    const ORACLE_ID: &str = "00000000-0000-0000-0000-000000000001";

    #[test]
    fn explore_observer_requires_controller_and_exact_occurrence() {
        let mut ability = AbilityIR {
            event: "creature.explores".into(),
            active_zone: "battlefield".into(),
            capability_dependencies: ["trigger.event.creature_explores", "trigger.event.normalized_public_action",
                "trigger.placement.apnap", "counter.producer.fixed_event_trigger"]
                .into_iter().map(str::to_owned).collect(),
            coverage: vec!["current_ability_fragment_required".into(),
                "trigger-event-normalized-public-action".into()],
            event_condition: Some(json!({"field":"controller","op":"eq","value":"$source.controller"})),
            effects: vec![json!({"op":"place_counters","card":"$source.zone_object",
                "source":"$source","counter":"+1/+1","amount":1})],
            ..Default::default()
        };
        assert!(lower_library_action_trigger(6, &ability).is_ok());
        assert!(lower_library_action_trigger(5, &ability).is_err());
        ability.event_condition.as_mut().unwrap()["result"] = json!("land_revealed");
        assert!(lower_library_action_trigger(6, &ability).is_err());
        ability.event_condition = Some(json!({"field":"player","op":"eq","value":"$source.controller"}));
        assert!(lower_library_action_trigger(6, &ability).is_err());
    }

    #[test]
    fn opponent_top_reveal_uses_its_exact_cast_timing_in_ability_lowering() {
        use _np_rules_native::game::events::Timing;
        let record = base_record("Top reveal fixture", "Enchantment", Some("{4}{G}{G}"));
        let mut program = base_program();
        program.faces[0].type_line = record.type_line.clone();
        let mut ability = AbilityIR {
            key: format!("{ORACLE_ID}:trigger:front:n1"),
            ability_id: "trigger:front:n1".into(),
            face_id: Some("front".into()),
            event: "spell.cast".into(),
            active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            effects: vec![json!({"op":"reveal_controller_library_top_for_placement","schema_version":1,
                "player":"$controller","required_type":"creature","entry_optional":false,"fallback":"optional_bottom"})],
            event_condition: Some(json!({"field":"controller","op":"ne","value":"$source.controller"})),
            capability_dependencies: ["effect.choice.optional_fixed", "library.select.battlefield_controller",
                "library.select.fixed_controller", "trigger.effect.fixed_event",
                "trigger.event.normalized_spell_cast", "trigger.placement.apnap"]
                .into_iter().map(str::to_owned).collect(),
            coverage: vec!["current_ability_fragment_required".into(), "trigger-event-normalized-spell-cast".into(),
                "fixed-typed-event-effect-trigger".into()],
            ..Default::default()
        };
        let ctx = LoweringContext::new(&record, &program, 6);
        let header = validate_header(&record, &program, 6).unwrap();
        let lower = |ability: &AbilityIR| lower_single_ability(
            &ctx, ability, &header, &mut None, &mut None, &mut vec![],
        );
        let lowered = lower(&ability).unwrap().ability.unwrap();
        let AbilityKind::Triggered { event } = lowered.kind else { panic!("missing opponent trigger"); };
        assert_eq!(event.subscriptions()[0].timing, Timing::opponent_casts_a_spell());
        assert!(matches!(lowered.instructions.as_slice(), [Operation::Library {
            instruction: LibraryInstruction::RevealCreatureOtherwiseMayBottom,
        }]));
        ability.event_condition.as_mut().unwrap()["op"] = json!("eq");
        assert!(lower(&ability).is_err());
    }

    #[test]
    fn library_action_trigger_requires_exact_controller_and_pair() {
        use _np_rules_native::game::events::{LibraryTiming, Timing};

        let controller = json!({"field":"player","op":"eq","value":"$source.controller"});
        let mut ability = AbilityIR {
            event: "player.scried".into(),
            active_zone: "battlefield".into(),
            effects: vec![json!({"op":"bounce","card":"$source"})],
            coverage: vec!["current_ability_fragment_required".into(),
                "trigger-event-normalized-public-action".into()],
            event_condition: Some(controller.clone()),
            ..Default::default()
        };
        let check = |ability: &AbilityIR, expected| {
            let AbilityKind::Triggered { event } = lower_library_action_trigger(6, ability).unwrap()
            else { panic!("library action must be triggered") };
            assert!(event.is_closed());
            assert!(matches!(event.subscriptions()[0].timing,
                Timing::Library { action, .. } if action == expected));
        };
        check(&ability, LibraryTiming::ScryPlayer);
        ability.trigger_limit = Some(json!({"kind":"once_per_turn","schema_version":1}));
        assert!(lower_library_action_trigger(6, &ability).is_err());
        ability.capability_dependencies.push("trigger.usage.once_per_turn".into());
        let AbilityKind::Triggered { event } = lower_library_action_trigger(6, &ability).unwrap()
        else { panic!("expected scry subscription") };
        assert_eq!(
            event.subscriptions()[0].limit,
            Some(_np_rules_native::game::events::UsageLimit::OncePerTurnLiveIncarnation)
        );
        ability.trigger_limit.as_mut().unwrap()["schema_version"] = json!(2);
        assert!(lower_library_action_trigger(6, &ability).is_err());
        ability.trigger_limit = None;
        assert!(lower_library_action_trigger(5, &ability).is_err());
        ability.event = "player.surveilled".into();
        check(&ability, LibraryTiming::SurveilPlayer);
        ability.active_zone = "graveyard".into();
        assert!(lower_library_action_trigger(6, &ability).is_err());
        ability.active_zone = "battlefield".into();
        ability.event = "player.scried".into();
        ability.coverage.push("fixed_multi_event_subscription".into());
        assert!(lower_library_action_trigger(6, &ability).is_err());
        ability.event_condition = Some(json!({"event_subscriptions":[
            {"event":"player.scried","condition":controller},
            {"event":"player.surveilled","condition":controller}
        ]}));
        check(&ability, LibraryTiming::ScryOrSurveilPlayer);
        ability.coverage.pop();
        assert!(lower_library_action_trigger(6, &ability).is_err());
        ability.capability_dependencies.push("trigger.subscription.fixed_multi_event".into());
        check(&ability, LibraryTiming::ScryOrSurveilPlayer);
        ability.event_condition.as_mut().unwrap()["event_subscriptions"][1]["condition"]["op"] = json!("ne");
        assert!(lower_library_action_trigger(6, &ability).is_err());
    }

    #[test]
    fn graveyard_surveil_subscription_requires_the_original_owners_action() {
        use _np_rules_native::game::events::{LibraryTiming, SourceRoster, Timing};
        let mut ability = AbilityIR {
            event: "player.surveilled".into(),
            active_zone: "graveyard".into(),
            effects: vec![json!({"op":"offer_optional_mana_payment"})],
            coverage: vec!["trigger-event-normalized-public-action".into()],
            capability_dependencies: [
                "trigger.event.normalized_public_action", "trigger.effect.fixed_event",
                "trigger.placement.apnap",
            ].into_iter().map(String::from).collect(),
            event_condition: Some(json!({"field":"player","op":"eq","value":"$source.owner"})),
            ..Default::default()
        };
        let AbilityKind::Triggered { event } = lower_library_action_trigger(6, &ability).unwrap()
        else { panic!("expected graveyard surveil subscription") };
        assert!(event.is_closed());
        assert_eq!(event.subscriptions()[0].source, SourceRoster::Graveyard);
        assert!(matches!(event.subscriptions()[0].timing, Timing::Library {
            action: LibraryTiming::SurveilPlayer, ..
        }));
        ability.event_condition.as_mut().unwrap()["value"] = json!("$source.controller");
        assert!(lower_library_action_trigger(6, &ability).is_err());
    }

    #[test]
    fn opponent_own_library_search_requires_divergent_player_and_exact_search_roles() {
        use _np_rules_native::game::artifacts::trigger::PlayerRelation;
        use _np_rules_native::game::events::{LibraryTiming, Timing};

        let mut ability = AbilityIR {
            event: "library.searched".into(),
            active_zone: "battlefield".into(),
            effects: vec![json!({"op":"life","delta":1,"player":"$controller"})],
            coverage: vec!["current_ability_fragment_required".into(),
                "trigger-event-normalized-public-action".into()],
            capability_dependencies: [
                "trigger.event.opponent_own_library_search",
                "trigger.event.normalized_public_action",
                "trigger.placement.apnap",
            ].into_iter().map(String::from).collect(),
            event_condition: Some(json!({"field":"player","op":"ne","value":"$source.controller"})),
            ..Default::default()
        };
        let AbilityKind::Triggered { event } = lower_library_action_trigger(6, &ability).unwrap()
        else { panic!("expected search result subscription") };
        assert!(event.is_closed());
        assert!(matches!(event.subscriptions()[0].timing, Timing::Library {
            action: LibraryTiming::OwnLibrarySearcher, player: PlayerRelation::Opponent,
        }));
        ability.event_condition.as_mut().unwrap()["op"] = json!("eq");
        assert!(lower_library_action_trigger(6, &ability).is_err());
        ability.event_condition.as_mut().unwrap()["op"] = json!("ne");
        ability.capability_dependencies.remove(0);
        assert!(lower_library_action_trigger(6, &ability).is_err());
    }

    #[test]
    fn upkeep_components_preserve_timing_and_reject_sibling_fields() {
        let record = base_record("Upkeep", "Enchantment", Some("{2}{W}"));
        let mut program = base_program();
        program.faces[0].type_line = record.type_line.clone();
        let rows: Vec<AbilityIR> = serde_json::from_str(r#"[
  {
    "event": "upkeep_start",
    "active_zone": "battlefield",
    "ability_id": "trigger:front:n1",
    "coverage": [
      "generated_oracle_ir",
      "triggered_ability",
      "current_ability_fragment_required",
      "upkeep-trigger",
      "intervening-if",
      "life-loss-last-turn",
      "create-token",
      "summoning-sickness",
      "cr-111-1",
      "cr-111-2",
      "cr-119-3",
      "cr-120-3",
      "cr-302-6",
      "cr-503-1",
      "cr-603-2",
      "cr-603-4"
    ],
    "capability_dependencies": [
      "trigger.upkeep.if_lost_life_last_turn_soldier_token"
    ],
    "effects": [
      {
        "op": "first_response_upkeep_life_lost_token",
        "player": "$controller",
        "version": 1
      }
    ]
  },
  {
    "event": "upkeep_start",
    "active_zone": "battlefield",
    "ability_id": "trigger:front:n1",
    "coverage": [
      "generated_oracle_ir",
      "triggered_ability",
      "current_ability_fragment_required",
      "upkeep-trigger",
      "discard",
      "simultaneous-choice",
      "shared-card-type",
      "life-loss",
      "cr-101-4-apnap",
      "cr-603-2-triggered-abilities",
      "cr-701-8-discard"
    ],
    "capability_dependencies": [
      "trigger.upkeep.each_player_discards_shared_type_life_loss"
    ],
    "effects": [
      {
        "op": "creeping_dread_upkeep_discard_match_life_loss",
        "player": "$controller",
        "version": 1
      }
    ]
  },
  {
    "event": "upkeep_start",
    "active_zone": "battlefield",
    "ability_id": "trigger:front:n1",
    "coverage": [
      "generated_oracle_ir",
      "triggered_ability",
      "current_ability_fragment_required",
      "upkeep-trigger",
      "look-top-library",
      "private-hidden-info",
      "optional-put-land-battlefield",
      "not-a-land-play",
      "cr-305-1-land-play",
      "cr-401-1-library",
      "cr-503-1-upkeep",
      "cr-603-2-triggered-ability",
      "cr-603-3-stack-trigger"
    ],
    "capability_dependencies": [
      "trigger.upkeep_look_top_may_put_land_onto_battlefield"
    ],
    "effects": [
      {
        "op": "into_the_wilds_upkeep_top_land",
        "player": "$controller",
        "version": 1
      }
    ]
  },
  {
    "event": "upkeep_start",
    "active_zone": "battlefield",
    "ability_id": "trigger:front:n1",
    "coverage": [
      "generated_oracle_ir",
      "triggered_ability",
      "current_ability_fragment_required",
      "upkeep-trigger",
      "life-loss",
      "opponent-life-threshold",
      "resolution-time-check",
      "cr-119-3",
      "cr-503-1",
      "cr-603-2",
      "cr-608-2h"
    ],
    "capability_dependencies": [
      "trigger.upkeep.lose_life_unless_opponent_ten_or_less"
    ],
    "effects": [
      {
        "op": "vampire_lacerator_upkeep_life_loss",
        "player": "$controller",
        "version": 1
      }
    ]
  }
]"#).unwrap();
        for (index, mut ability) in rows.into_iter().enumerate() {
            ability.key = format!("{ORACLE_ID}:trigger:front:n1");
            let lower = |ab: &AbilityIR, version| {
                let ctx = LoweringContext::new(&record, &program, version).for_ability(ab).unwrap();
                lower_fixed_upkeep(&ctx, ab, &mut Vec::new())
            };
            let definition = lower(&ability, 6).unwrap();
            assert!(matches!(definition.kind, AbilityKind::Triggered {
                event: TriggerEvent::Subscription(ref sub)
            } if sub.intervening.is_some() == (index == 0)));
            assert!(lower(&ability, 5).is_err());
            ability.effects[0]["extra"] = json!(true);
            assert!(lower(&ability, 6).is_err());
            ability.effects[0].as_object_mut().unwrap().remove("extra");
            ability.capability_dependencies.clear();
            assert!(lower(&ability, 6).is_err());
        }
    }

    #[test]
    fn mana_loss_conversion_requires_the_captured_printed_color_and_scope() {
        use _np_rules_native::game::artifacts::ManaColor;
        let cases = [
            (r##"Omnath, Locus of the Void"##, r##"Omnath gets +1/+1 for each unspent mana you have.
If you would lose unspent mana, that mana becomes colorless instead.
Landfall — Whenever a land you control enters, add {C}{C}."##,
                "5f91d99d4892a427b59b22e78aa0aa08dd313da6faf871da620562c911e0a0ac", (50, 118, 2), "colorless", ManaColor::Colorless),
            (r##"Ozai, the Phoenix King"##, r##"Trample, firebending 4, haste
If you would lose unspent mana, that mana becomes red instead.
Ozai has flying and indestructible as long as you have six or more unspent mana."##,
                "670f027886cfbb0fd2ee9181411ccdabcff1f5f22ce6b1bbe2be3bfd817fec1d", (30, 92, 2), "red", ManaColor::Red),
            (r##"Horizon Stone"##, r##"If you would lose unspent mana, that mana becomes colorless instead."##,
                "f2177dbbd79a5a34ebc93f9c23d1496aad8058710354bb2b7cd48a12e4edf98b", (0, 68, 1), "colorless", ManaColor::Colorless),
            (r##"Kruphix, God of Horizons"##, r##"Indestructible
As long as your devotion to green and blue is less than seven, Kruphix isn't a creature.
You have no maximum hand size.
If you would lose unspent mana, that mana becomes colorless instead."##,
                "5ff630c618b6c36316ac5c2dc45e9afe734d46bcdd790fc038f235d9d95996f9", (135, 203, 4), "colorless", ManaColor::Colorless),
        ];
        for (name, text, pin, (start, end, line), word, color) in cases {
            let record = CardRecord { oracle_id: "retention".into(), name: name.into(),
                layout: "normal".into(), oracle_text: text.into(), ..Default::default() };
            let mut program = CardProgram {
                oracle_id: record.oracle_id.clone(),
                oracle_source_hash: pin.into(),
                faces: vec![crate::lowering::input::FaceIR {
                    face_id: "front".into(), oracle_text_hash: Some(pin.into()), ..Default::default()
                }],
                abilities: vec![AbilityIR {
                    ability_id: format!("static:front:n{line}"), face_id: Some("front".into()),
                    event: "mana.step.retention".into(), active_zone: "battlefield".into(),
                    trust_level: "trusted".into(),
                    provenance: serde_json::json!({"source_span":{"start":start,"end":end,"line":line}}),
                    coverage: vec!["current_ability_fragment_required".into(), "runtime_static_handler".into()],
                    capability_dependencies: vec!["mana.pool.static_color_retention".into()],
                    handlers: vec![serde_json::json!({
                        "event":"mana.step.retention", "handler_id":"rule.mana.step-color-retention.v1",
                        "schema_version":1, "mode":format!("controller_replaces_loss_with_{word}"),
                    })], ..Default::default()
                }], ..Default::default()
            };
            let check = |program: &CardProgram| {
                let ability = &program.abilities[0];
                lower_mana_conversion(&LoweringContext::new(&record, program, 6).for_ability(ability).unwrap(), ability)
            };
            assert_eq!(check(&program).unwrap(), Some(AbilityKind::ConvertControllerManaLoss { color }));
            program.abilities[0].handlers[0]["scope"] = serde_json::json!("all_players");
            assert!(check(&program).is_err());
        }
    }

    #[test]
    fn mana_retention_rejects_conversion_mixed_modes_and_extra_effects() {
        let mut ability = AbilityIR {
            event: "mana.step.retention".into(),
            active_zone: "battlefield".into(),
            handlers: vec![json!({
                "event":"mana.step.retention", "handler_id":"rule.mana.step-color-retention.v1",
                "schema_version":1, "color":"R"
            })],
            coverage: vec!["current_ability_fragment_required".into(),"runtime_static_handler".into()],
            ..Default::default()
        };
        assert!(matches!(lower_mana_step_retention(6, &ability),
            Ok(AbilityKind::RetainControllerMana { color: _np_rules_native::game::artifacts::ManaColor::Red })));
        assert!(lower_mana_step_retention(5, &ability).is_err());
        ability.handlers[0]["mode"] = json!("all_players_keep_mana");
        assert!(lower_mana_step_retention(6, &ability).is_err());
        ability.handlers[0].as_object_mut().unwrap().remove("color");
        assert!(matches!(lower_mana_step_retention(6, &ability), Ok(AbilityKind::RetainAllPlayersMana)));
        ability.effects.push(json!({"op":"draw"}));
        assert!(lower_mana_step_retention(6, &ability).is_err());
        ability.effects.clear();
        ability.handlers[0]["mode"] = json!("controller_replaces_loss_with_colorless");
        assert!(lower_mana_step_retention(6, &ability).is_err());
    }

    fn hash_64(ch: char) -> String {
        std::iter::repeat_n(ch, 64).collect()
    }

    pub(super) fn base_record(name: &str, type_line: &str, mana_cost: Option<&str>) -> CardRecord {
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

    pub(super) fn base_program() -> CardProgram {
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
    fn paired_toughness_assignment_preserves_modifier_and_rejects_wrong_scope() {
        {
            let record = base_record("Assignment", "Enchantment - Aura", Some("{2}{W}"));
            let mut program = base_program();
            program.faces[0].type_line = record.type_line.clone();
            let ctx = LoweringContext::new(&record, &program, 6);
            let mut ability: AbilityIR = serde_json::from_str(r#"
                {"event":"characteristics.evaluate","active_zone":"battlefield","coverage":["generated_oracle_ir","runtime_static_handler",
                "fixed_static_declaration_grant"],"capability_dependencies":["combat.damage.assignment.toughness","continuous.attached.fixed_characteristics"],
                "handlers":[{"condition":{"relation":"source_attached_object","types_all":["creature"]},"event":"characteristics.evaluate",
                "handler_id":"continuous.attached.fixed-characteristics.v1","modifier":{"add_abilities":[],"add_ability_fragments":
                [],"add_rules_text":[],"base_power":null,"base_toughness":null,"color_operations":[],"power":0,"quantity":
                null,"quantity_power":0,"quantity_toughness":0,"remove_abilities":[],"remove_all_abilities":false,"toughness":
                2,"type_operations":[]},"schema_version":1},{"event":"characteristics.evaluate","fragment":{"kind":"toughness_assignment_rule",
                "value":{"during_controller_turn":false,"predicate":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":
                null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,
                "subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":["creature"],"types_any":[],
                "zones":["battlefield"]},"schema_version":1,"scope":"attached","toughness_greater_than_power":false}},"handler_id":
                "ability.static.toughness-assignment.v1","schema_version":1}]}
                "#).unwrap();
            let (primary, secondary) = lower_toughness_pair(&ctx, &ability).unwrap().unwrap();
            assert!(matches!(primary, AbilityKind::Continuous { .. } | AbilityKind::QualifiedContinuous { .. }));
            assert!(matches!(secondary, AbilityKind::ToughnessAssignment { .. }));
            assert!(lower_toughness_pair(&LoweringContext::new(&record, &program, 5), &ability).is_err());
            ability.handlers[1]["fragment"]["value"]["scope"] = json!("all");
            assert!(lower_toughness_pair(&ctx, &ability).is_err());
            ability.handlers[1]["fragment"]["value"]["scope"] = json!("attached");
            ability.modes.push(json!({}));
            assert!(lower_toughness_pair(&ctx, &ability).is_err());
        }
        {
            let record = base_record("Assignment", "Creature", Some("{2}{W}"));
            let mut program = base_program();
            program.faces[0].type_line = record.type_line.clone();
            let ctx = LoweringContext::new(&record, &program, 6);
            let mut ability: AbilityIR = serde_json::from_str(r#"
                {"event":"characteristics.evaluate","active_zone":"battlefield","coverage":["generated_oracle_ir","runtime_static_handler",
                "fixed_static_declaration_grant"],"capability_dependencies":["combat.attack.defender_permission","combat.damage.assignment.toughness",
                "continuous.ability.fixed_query_grant"],"handlers":[{"condition":{"exclude_source":false,"predicate":{"colors_all":
                [],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":
                ["defender"],"known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":
                null,"types_all":["creature"],"types_any":[],"zones":["battlefield"]},"target_controller":"source_controller"},
                "event":"characteristics.evaluate","handler_id":"continuous.ability.fixed-query-grant.v1","modifier":{"add_abilities":
                [],"add_ability_fragments":[{"kind":"defender_attack_permission","value":{"schema_version":1}}]},"schema_version":
                1},{"event":"characteristics.evaluate","fragment":{"kind":"toughness_assignment_rule","value":{"during_controller_turn":
                false,"predicate":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":
                [],"include_phased_out":false,"keywords_all":["defender"],"known_to_actor":null,"owner":null,"subtypes_all":
                [],"supertypes_all":[],"tapped":null,"token":null,"types_all":["creature"],"types_any":[],"zones":["battlefield"]},
                "schema_version":1,"scope":"controller","toughness_greater_than_power":false}},"handler_id":"ability.static.toughness-assignment.v1",
                "schema_version":1}]}
                "#).unwrap();
            let (primary, secondary) = lower_toughness_pair(&ctx, &ability).unwrap().unwrap();
            assert!(matches!(primary, AbilityKind::Continuous { .. } | AbilityKind::QualifiedContinuous { .. }));
            assert!(matches!(secondary, AbilityKind::ToughnessAssignment { .. }));
            assert!(lower_toughness_pair(&LoweringContext::new(&record, &program, 5), &ability).is_err());
            ability.handlers[1]["fragment"]["value"]["scope"] = json!("all");
            assert!(lower_toughness_pair(&ctx, &ability).is_err());
            ability.handlers[1]["fragment"]["value"]["scope"] = json!("controller");
            ability.modes.push(json!({}));
            assert!(lower_toughness_pair(&ctx, &ability).is_err());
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

        let mut hybrid = base_record(
            "Hybrid Creature",
            "Creature — Human",
            Some("{1}{W/U}{2/R}{G/P}{S}"),
        );
        hybrid.power = Some("2".to_string());
        hybrid.toughness = Some("2".to_string());
        hybrid.colors = vec![
            "W".to_string(),
            "U".to_string(),
            "R".to_string(),
            "G".to_string(),
        ];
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

        let kindred_instant =
            base_record("Tribal Instant", "Kindred Instant — Goblin", Some("{R}"));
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
        assert!(validate_header(&snow_instant, &program, 6).is_ok());
        assert!(validate_header(&snow_instant, &program, 5).is_ok());
        assert!(validate_header(&snow_instant, &program, 4).is_err());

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
        let mut record = base_record(
            "Day Bear // Night Bear",
            "Creature — Bear // Creature — Bear",
            Some("{1}{G}"),
        );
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

        // Secondary face carrying an untrusted/empty ability fails closed.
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
        assert_eq!(blocked_ab.status, CardStatus::BlockedUpstream);
        assert!(blocked_ab.card.is_none());
        assert!(
            !blocked_ab
                .card_issue
                .unwrap()
                .contains("lacks a verified primary face")
        );
    }

    #[test]
    fn recover_keyword_closes_for_captured_grim_harvest_only_with_its_exact_trigger() {
        let mut record = base_record("Grim Harvest", "Instant", Some("{1}{B}"));
        record.oracle_id = "231ca538-b277-4c12-979f-57640a0e87f0".into();
        record.colors = vec!["B".into()];
        record.color_identity = vec!["B".into()];
        record.keywords = vec!["Recover".into()];
        record.oracle_text = "Return target creature card from your graveyard to your hand.\nRecover {2}{B} (When a creature is put into your graveyard from the battlefield, you may pay {2}{B}. If you do, return this card from your graveyard to your hand. Otherwise, exile this card.)".into();
        let mut program = base_program();
        program.oracle_id = record.oracle_id.clone();
        program.faces[0].name = record.name.clone();
        program.faces[0].type_line = record.type_line.clone();
        // Material descriptor fields from the captured Grim Harvest CardProgram.
        program.abilities = serde_json::from_str(r#"
        [
          {
            "ability_id": "spell:front",
            "face_id": "front",
            "key": "231ca538-b277-4c12-979f-57640a0e87f0:spell:front",
            "active_zone": "stack",
            "event": "resolve",
            "destination": "graveyard",
            "event_condition": null,
            "capability_dependencies": ["card.return.own_graveyard_to_owner_hand", "target.revalidate_resolution"],
            "coverage": ["generated_oracle_ir", "spell_resolution", "return-to-owner-hand", "cr-115-targets"],
            "effects": [
              {
                "card": "$target.0",
                "op": "return_graveyard_card_to_owner_hand"
              }
            ],
            "target_schema": {
              "categories": ["card"],
              "count": 1,
              "owner_relation": "you",
              "types_any": ["creature"],
              "zones": ["graveyard"]
            },
            "provenance": {
              "source_span": {
                "end": 61,
                "line": 1,
                "start": 0
              },
              "template_id": "return-target-creature-card-from-own-graveyard-v1",
              "face_id": "front"
            }
          },
          {
            "ability_id": "trigger:front:n2",
            "face_id": "front",
            "key": "231ca538-b277-4c12-979f-57640a0e87f0:trigger:front:n2",
            "active_zone": "graveyard",
            "event": "creature.dies",
            "destination": null,
            "event_condition": {
              "field": "owner",
              "op": "eq",
              "value": "$source.owner"
            },
            "capability_dependencies": ["effect.choice.optional_fixed_mana_payment", "keyword.recover.fixed_mana", "trigger.event.normalized_zone_change", "zone.change.destination_replacement", "zone.move.recover_source"],
            "coverage": ["generated_oracle_ir", "triggered_ability", "current_ability_fragment_required", "recover-fixed-mana", "trigger-event-normalized-zone-change", "cr-603-handling-triggered-abilities"],
            "effects": [
              {
                "cost": {
                  "B": 1,
                  "C": 0,
                  "G": 0,
                  "GENERIC": 2,
                  "R": 0,
                  "U": 0,
                  "W": 0
                },
                "op": "offer_optional_mana_payment",
                "player": "$controller",
                "recover": {
                  "kind": "recover_fixed_mana",
                  "payment": {
                    "amount": 1,
                    "kind": "mana",
                    "predicate": null,
                    "requirements": {
                      "B": 1,
                      "C": 0,
                      "G": 0,
                      "GENERIC": 2,
                      "R": 0,
                      "U": 0,
                      "W": 0
                    },
                    "schema_version": 2
                  },
                  "schema_version": 1
                },
                "schema_version": 12
              }
            ],
            "target_schema": null,
            "provenance": {
              "source_span": {
                "end": 253,
                "line": 2,
                "start": 62
              },
              "template_id": "recover-fixed-mana-v1",
              "face_id": "front"
            }
          }
        ]
        "#).unwrap();

        let projection = lower_card_record(&record, &program, 6);
        let card = projection.card.expect(
            &format!("{:?} {:?}", projection.card_issue, projection.findings),
        );
        let recover = card.abilities.iter().find(|ability| ability.is_recover_trigger()).unwrap();
        assert!(matches!(
            recover.instructions.as_slice(),
            [Operation::OfferOptionalManaPayment {
                price: ManaCost { generic: 2, colored: [0, 0, 1, 0, 0, 0] },
                ..
            }]
        ));

        let mut wrong_owner = program.clone();
        wrong_owner.abilities[1].event_condition.as_mut().unwrap()["value"] =
            json!("$source.controller");
        assert!(lower_card_record(&record, &wrong_owner, 6).card.is_none());

        let mut wrong_price = record.clone();
        wrong_price.oracle_text = wrong_price.oracle_text.replace("Recover {2}{B}", "Recover {1}{B}");
        assert!(lower_card_record(&wrong_price, &program, 6).card.is_none());

        program.abilities.pop();
        let missing = lower_card_record(&record, &program, 6);
        assert!(missing.card_issue.unwrap().contains("keyword closure"));
    }

    #[test]
    fn qualified_landwalk_headings_supply_the_exact_missing_keyword_only() {
        let headings = "Flying\nSnow forestwalk (This creature can't be blocked as long as defending player controls a snow Forest.)\nSnow swampwalk\nSnow landwalk";
        assert_eq!(printed_qualified_landwalks(headings).collect::<Vec<_>>(),
            ["snow forestwalk", "snow swampwalk", "snow landwalk"]);
        assert!(printed_qualified_landwalks("Whenever you attack, target creature gains snow forestwalk.\nForests you control have snow landwalk.\nForestwalk").next().is_none());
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
        let card = ok.card.expect("lowered transform card");
        assert_eq!(card.layout, CardLayout::Transform);
        assert!(
            card.spell_ability()
                .unwrap()
                .id
                .ends_with(":spell:Day Bear")
        );
        let secondary = card.secondary_face.as_ref().expect("secondary_face");
        assert_eq!(secondary.face_id, "Night Bear");
        assert_eq!(secondary.name, "Night Bear");
        assert!(secondary.abilities.is_empty());

        // Reordered record.faces whose first name disagrees with record.name fails closed.
        let mut swapped_record = record.clone();
        swapped_record.faces = vec![back_clean.clone(), front.clone()];
        let blocked_swap = lower_card_record(&swapped_record, &program, 6);
        assert_eq!(blocked_swap.status, CardStatus::BlockedNative);
        assert!(
            blocked_swap
                .card_issue
                .unwrap()
                .contains("disagrees with record name front")
        );

        // Untrusted/empty secondary-face ability still fails closed honestly without dropping it.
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
        assert_eq!(blocked_sec.status, CardStatus::BlockedUpstream);
        assert!(blocked_sec.card.is_none());
        let sec_issue = blocked_sec.card_issue.unwrap();
        assert!(!sec_issue.contains("lacks a verified primary face"));

        // Trusted secondary-face keyword ability lowers into secondary_face.keywords.
        let mut record_with_kw = record.clone();
        record_with_kw.keywords = vec!["Flying".to_string()];
        let mut prog_sec_kw = program.clone();
        prog_sec_kw.abilities.push(AbilityIR {
            key: format!("{ORACLE_ID}:static:Night Bear:n1"),
            ability_id: "static:Night Bear:n1".to_string(),
            face_id: Some("Night Bear".to_string()),
            event: "continuous".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            coverage: vec!["generated_oracle_ir".to_string(), "flying".to_string()],
            capability_dependencies: vec!["keyword.flying".to_string()],
            provenance: serde_json::json!({ "template_id": "printed-keyword-list-v1" }),
            ..AbilityIR::default()
        });
        let ok_sec = lower_card_record(&record_with_kw, &prog_sec_kw, 6);
        assert_eq!(ok_sec.status, CardStatus::Lowered);
        let ok_sec_card = ok_sec.card.expect("lowered transform card with secondary ability");
        assert!(ok_sec_card.keywords.is_empty());
        let ok_sec_face = ok_sec_card.secondary_face.as_ref().expect("secondary_face");
        assert_eq!(ok_sec_face.keywords, vec![Keyword::Flying]);

        // Split layout with a non-spell secondary face lacking mana cost fails closed via validate_split_faces.
        let mut split_record = record.clone();
        split_record.layout = "split".to_string();
        let blocked_split = lower_card_record(&split_record, &program, 6);
        assert_eq!(blocked_split.status, CardStatus::BlockedNative);
        assert!(
            blocked_split
                .card_issue
                .unwrap()
                .contains("non-empty mana cost")
        );
    }

    #[test]
    fn game_setup_lowers_commander_pairing_and_eligibility_strictly() {
        let mut record = base_record(
            "Halsin Test",
            "Legendary Creature — Elf Druid",
            Some("{3}{G}"),
        );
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
        bad_handler_prog.abilities[0]
            .handlers
            .push(json!({"handler_id": "extra"}));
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
        pw_self.abilities[0].handlers[0]["fragment"]["value"]["partner_name"] =
            json!("Halsin Test");
        assert_eq!(
            lower_card_record(&pw_record, &pw_self, 6).status,
            CardStatus::BlockedNative
        );

        // printed-commander-eligibility-v1 lowers to MayBeCommander.
        let mut pw_elig_record = base_record(
            "Nahiri Test",
            "Legendary Planeswalker — Nahiri",
            Some("{3}{W}{W}"),
        );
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
        no_scry_prog.abilities[0].effects =
            vec![json!({"op": "draw", "player": "$controller", "count": 1, "private": true})];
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

    #[test]
    fn landwalk_umbrella_reconciles_only_with_compiled_basic_landwalk() {
        let mut record = base_record("Shade Test", "Creature — Shade", Some("{3}{B}"));
        record.power = Some("1".to_string());
        record.toughness = Some("1".to_string());
        record.colors = vec!["B".to_string()];
        record.color_identity = vec!["B".to_string()];
        record.keywords = vec!["Landwalk".to_string(), "Swampwalk".to_string()];

        let mut program = base_program();
        program.abilities = vec![AbilityIR {
            key: format!("{ORACLE_ID}:static:front:kw"),
            ability_id: "static:front:kw".to_string(),
            face_id: Some("front".to_string()),
            event: "continuous".to_string(),
            active_zone: "battlefield".to_string(),
            coverage: vec!["generated_oracle_ir".to_string(), "swampwalk".to_string()],
            capability_dependencies: vec!["combat.evasion.landwalk".to_string()],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "printed-keyword-list-v1"
            }),
            ..AbilityIR::default()
        }];

        let ok = lower_card_record(&record, &program, 6);
        assert_eq!(ok.status, CardStatus::Lowered);
        assert_eq!(ok.card.unwrap().keywords, vec![Keyword::Swampwalk]);

        let mut qualified = program.clone();
        let mut header = record.clone();
        header.keywords = vec!["Landwalk".into(), "Legendary landwalk".into()];
        qualified.abilities[0].coverage[1] = "legendary landwalk".into();
        assert!(lower_printed_keywords(&qualified.abilities[0], true, true).is_err());
        qualified.abilities[0].capability_dependencies = vec!["combat.block.landwalk.qualified_type".into()];
        assert_eq!(lower_card_record(&header, &qualified, 6).card.unwrap().keywords, vec![Keyword::LegendaryLandwalk]);
        assert!(lower_printed_keywords(&qualified.abilities[0], true, false).is_err());

        for (label, keyword) in [
            ("Nonbasic landwalk", Keyword::NonbasicLandwalk),
            ("Snow landwalk", Keyword::SnowLandwalk),
            ("Snow forestwalk", Keyword::SnowForestwalk),
            ("Snow swampwalk", Keyword::SnowSwampwalk),
            ("Desertwalk", Keyword::Desertwalk),
        ] {
            header.keywords = vec!["Landwalk".into(), label.into()];
            qualified.abilities[0].coverage[1] = label.to_ascii_lowercase();
            let output = lower_card_record(&header, &qualified, 6);
            assert_eq!(output.card.unwrap().keywords, vec![keyword]);
            let mut no_cap = qualified.clone();
            no_cap.abilities[0].capability_dependencies.clear();
            assert!(lower_printed_keywords(&no_cap.abilities[0], true, true).is_err());
            assert!(lower_printed_keywords(&qualified.abilities[0], true, false).is_err());
        }

        // Bare "Landwalk" without a compiled basic landwalk fails closed.
        let mut bare = record.clone();
        bare.keywords = vec!["Landwalk".to_string()];
        let bare_prog = base_program();
        assert_eq!(
            lower_card_record(&bare, &bare_prog, 6).status,
            CardStatus::BlockedNative
        );

        // `#390`: compiled basic landwalk in `actual_keywords` reconciles the Scryfall umbrella tag "landwalk".
        let header = validate_header(&record, &bare_prog, 6).unwrap();
        let qualified_only = BTreeSet::from(["swampwalk".to_string()]);
        assert!(
            finalize_card_definition(
                &record,
                &bare_prog,
                &header,
                6,
                vec![],
                vec![],
                BTreeSet::new(),
                qualified_only,
                None,
                None,
                &[],
            )
            .is_ok()
        );

        // Real unimplemented keywords still fail closed in keyword closure.
        for kw in ["Protection", "Regenerate", "Changeling", "Echo", "Overload", "Cleave"] {
            let mut blocked_rec = record.clone();
            blocked_rec.keywords = vec![kw.to_string()];
            assert_eq!(
                lower_card_record(&blocked_rec, &bare_prog, 6).status,
                CardStatus::BlockedNative,
                "{kw} must remain blocked"
            );
        }
    }

    #[test]
    fn noncreature_v6_keyword_parity_allows_devoid_and_rejects_vehicle_combat_keywords() {
        let mut devoid = base_record("Reality Hemorrhage Test", "Instant", Some("{1}{R}"));
        devoid.colors = vec!["R".to_string()];
        devoid.color_identity = vec!["R".to_string()];
        devoid.keywords = vec!["Devoid".to_string()];

        let mut devoid_prog = base_program();
        devoid_prog.abilities = vec![
            AbilityIR {
                key: format!("{ORACLE_ID}:static:front:devoid"),
                ability_id: "static:front:devoid".to_string(),
                face_id: Some("front".to_string()),
                event: "continuous".to_string(),
                active_zone: "all".to_string(),
                coverage: vec!["generated_oracle_ir".to_string(), "devoid".to_string()],
                capability_dependencies: vec!["characteristics.color.devoid".to_string()],
                trust_level: "trusted".to_string(),
                provenance: json!({
                    "face_id": "front",
                    "template_id": "devoid-colorless-characteristic-definition-v1"
                }),
                ..AbilityIR::default()
            },
            AbilityIR {
                key: format!("{ORACLE_ID}:spell:front"),
                ability_id: "spell:front".to_string(),
                face_id: Some("front".to_string()),
                event: "resolve".to_string(),
                active_zone: "stack".to_string(),
                destination: Some("graveyard".to_string()),
                coverage: vec![
                    "generated_oracle_ir".to_string(),
                    "spell_resolution".to_string(),
                ],
                capability_dependencies: vec!["zone.draw.library_to_hand".to_string()],
                effects: vec![
                    json!({"op": "draw", "player": "$controller", "count": 1, "private": true}),
                ],
                trust_level: "trusted".to_string(),
                provenance: json!({
                    "face_id": "front",
                    "template_id": "draw-controller-v1"
                }),
                ..AbilityIR::default()
            },
        ];

        assert_eq!(
            lower_card_record(&devoid, &devoid_prog, 6).status,
            CardStatus::Lowered
        );
        assert_eq!(
            lower_card_record(&devoid, &devoid_prog, 5).status,
            CardStatus::BlockedNative
        );

        // CR 301.7b / CR 702.80a: v6 allows Vehicle combat keywords and Wither on spells,
        // while rejecting them on v5 or on unrelated noncreatures.
        let vehicle = base_record("Copter Test", "Artifact — Vehicle", Some("{2}"));
        let vehicle_prog = base_program();
        let header = validate_header(&vehicle, &vehicle_prog, 6).unwrap();
        let mut vehicle_flying = vehicle.clone();
        vehicle_flying.keywords = vec!["Flying".to_string()];
        assert!(
            finalize_card_definition(
                &vehicle_flying,
                &vehicle_prog,
                &header,
                6,
                vec![],
                vec![Keyword::Flying],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        assert!(
            finalize_card_definition(
                &vehicle_flying,
                &vehicle_prog,
                &header,
                5,
                vec![],
                vec![Keyword::Flying],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );
        let mut plain_art = base_record("Plain Artifact", "Artifact", Some("{2}"));
        plain_art.keywords = vec!["Flying".to_string()];
        let plain_header = validate_header(&plain_art, &vehicle_prog, 6).unwrap();
        assert!(
            finalize_card_definition(
                &plain_art,
                &vehicle_prog,
                &plain_header,
                6,
                vec![],
                vec![Keyword::Flying],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );
        let mut puncture = base_record("Puncture Blast Test", "Instant", Some("{2}{R}"));
        puncture.colors = vec!["R".to_string()];
        puncture.color_identity = vec!["R".to_string()];
        puncture.keywords = vec!["Wither".to_string()];
        let puncture_header = validate_header(&puncture, &vehicle_prog, 6).unwrap();
        let puncture_spell = make_ability(
            format!("{ORACLE_ID}:spell:front"),
            AbilityKind::Spell,
            vec![],
            vec![],
            None,
            vec![],
            None,
        );
        assert!(
            finalize_card_definition(
                &puncture,
                &vehicle_prog,
                &puncture_header,
                6,
                vec![puncture_spell],
                vec![Keyword::Wither],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        let mut art_wither = base_record("Wither Artifact", "Artifact", Some("{2}"));
        art_wither.keywords = vec!["Wither".to_string()];
        let art_wither_header = validate_header(&art_wither, &vehicle_prog, 6).unwrap();
        assert!(
            finalize_card_definition(
                &art_wither,
                &vehicle_prog,
                &art_wither_header,
                6,
                vec![],
                vec![Keyword::Wither],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );

        // Vehicles may carry printed P/T under v6 (CR 301.7b), rejected under v5.
        // Non-Vehicle noncreatures with printed P/T remain blocked under v6.
        let mut vehicle_pt = vehicle.clone();
        vehicle_pt.power = Some("3".to_string());
        vehicle_pt.toughness = Some("3".to_string());
        let pt_header = validate_header(&vehicle_pt, &vehicle_prog, 6).unwrap();
        let lowered_vehicle = finalize_card_definition(
            &vehicle_pt,
            &vehicle_prog,
            &pt_header,
            6,
            vec![],
            vec![],
            BTreeSet::new(),
            BTreeSet::new(),
            None,
            None,
            &[],
        )
        .expect("v6 Vehicle accepts printed P/T");
        assert_eq!(lowered_vehicle.power, Some(3));
        assert_eq!(lowered_vehicle.toughness, Some(3));
        assert!(
            finalize_card_definition(
                &vehicle_pt,
                &vehicle_prog,
                &pt_header,
                5,
                vec![],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );
        let mut plain_artifact_pt = base_record("Nonvehicle Artifact", "Artifact", Some("{2}"));
        plain_artifact_pt.power = Some("3".to_string());
        plain_artifact_pt.toughness = Some("3".to_string());
        let plain_pt_header = validate_header(&plain_artifact_pt, &vehicle_prog, 6).unwrap();
        assert!(
            finalize_card_definition(
                &plain_artifact_pt,
                &vehicle_prog,
                &plain_pt_header,
                6,
                vec![],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );
    }

    #[test]
    fn keyword_actions_and_ability_words_require_exact_evidence() {
        let mut record = base_record("Action Test", "Instant", Some("{U}"));
        record.colors = vec!["U".to_string()];
        record.color_identity = vec!["U".to_string()];
        record.keywords = vec!["Surveil".to_string()];
        let program = base_program();
        let header = validate_header(&record, &program, 6).unwrap();

        let make_spell = |instructions: Vec<Operation>| {
            make_ability(
                format!("{ORACLE_ID}:spell:front"),
                AbilityKind::Spell,
                vec![],
                instructions,
                None,
                vec![],
                None,
            )
        };

        // Surveil matches only with a lowered Surveil instruction.
        assert!(
            finalize_card_definition(
                &record,
                &program,
                &header,
                6,
                vec![make_spell(vec![Operation::Library {
                    instruction: LibraryInstruction::Surveil { count: 1 },
                }])],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        assert!(
            finalize_card_definition(
                &record,
                &program,
                &header,
                6,
                vec![make_spell(vec![Operation::Draw { amount: 1 }])],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );

        // Treasure matches only when a Treasure token derivative is actually created.
        let mut treasure_rec = record.clone();
        treasure_rec.keywords = vec!["Treasure".to_string()];
        let treasure_tok = TokenDefinition {
            id: "tok:treasure:0".to_string(),
            parent_card: ORACLE_ID.to_string(),
            parent_ability: format!("{ORACLE_ID}:spell:front"),
            instruction_path: None,
            definition_sha256: hash_64('d'),
            name: "Treasure".to_string(),
            card_types: vec![CardType::Artifact],
            subtypes: vec!["treasure".to_string()],
            colors: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            abilities: vec![],
            legendary: false,
        };
        let create_treasure = make_spell(vec![Operation::CreateToken {
            token: treasure_tok.id.clone(),
            count: 1,
            recipient: None,
            tapped: false,
            attacking: false,
            cleanup: None,
        }]);
        assert!(
            finalize_card_definition(
                &treasure_rec,
                &program,
                &header,
                6,
                vec![create_treasure.clone()],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                std::slice::from_ref(&treasure_tok),
            )
            .is_ok()
        );
        // Cross-check: a Treasure derivative does NOT satisfy Food.
        let mut food_rec = record.clone();
        food_rec.keywords = vec!["Food".to_string()];
        assert!(
            finalize_card_definition(
                &food_rec,
                &program,
                &header,
                6,
                vec![create_treasure],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[treasure_tok],
            )
            .is_err()
        );

        // Fight matches CreatureDamageMode::Fight, not OneSided.
        let mut fight_rec = record.clone();
        fight_rec.keywords = vec!["Fight".to_string()];
        let fight_op = Operation::CreaturePowerDamage {
            source: 0,
            recipient: 1,
            mode: _np_rules_native::game::combat::creature_damage::CreatureDamageMode::Fight,
        };
        let bite_op = Operation::CreaturePowerDamage {
            source: 0,
            recipient: 1,
            mode: _np_rules_native::game::combat::creature_damage::CreatureDamageMode::OneSided,
        };
        assert!(
            finalize_card_definition(
                &fight_rec,
                &program,
                &header,
                6,
                vec![make_spell(vec![fight_op])],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        assert!(
            finalize_card_definition(
                &fight_rec,
                &program,
                &header,
                6,
                vec![make_spell(vec![bite_op])],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );

        // CR 207.2c ability words require both the line label and a lowered non-spell ability.
        let mut landfall_rec =
            base_record("Hellhound Test", "Creature — Elemental Dog", Some("{R}"));
        landfall_rec.power = Some("0".to_string());
        landfall_rec.toughness = Some("1".to_string());
        landfall_rec.colors = vec!["R".to_string()];
        landfall_rec.color_identity = vec!["R".to_string()];
        landfall_rec.keywords = vec!["Landfall".to_string()];
        landfall_rec.oracle_text =
            "Landfall \u{2014} Whenever a land you control enters, you gain 1 life.".to_string();
        let landfall_header = validate_header(&landfall_rec, &program, 6).unwrap();
        let triggered = make_ability(
            format!("{ORACLE_ID}:trig:1"),
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![],
            vec![Operation::GainLife { amount: 1 }],
            None,
            vec![],
            None,
        );
        assert!(
            finalize_card_definition(
                &landfall_rec,
                &program,
                &landfall_header,
                6,
                vec![triggered.clone()],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        // Without a non-spell ability, fails closed.
        assert!(
            finalize_card_definition(
                &landfall_rec,
                &program,
                &landfall_header,
                6,
                vec![],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );
        // Without the line label, fails closed.
        let mut no_label = landfall_rec.clone();
        no_label.oracle_text = "Whenever a land you control enters, you gain 1 life.".to_string();
        assert!(
            finalize_card_definition(
                &no_label,
                &program,
                &landfall_header,
                6,
                vec![triggered.clone()],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );

        // Numeric ability word prefix ("Descend 4 — ...") and word-boundary rejection.
        let mut descend_rec = landfall_rec.clone();
        descend_rec.keywords = vec!["Descend".to_string()];
        descend_rec.oracle_text =
            "Descend 4 \u{2014} Whenever a land you control enters, you gain 1 life.".to_string();
        assert!(
            finalize_card_definition(
                &descend_rec,
                &program,
                &landfall_header,
                6,
                vec![triggered.clone()],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        let mut bad_boundary = landfall_rec.clone();
        bad_boundary.keywords = vec!["Threshold".to_string()];
        bad_boundary.oracle_text = "Thresholds \u{2014} Something else.".to_string();
        assert!(!oracle_has_ability_word_label(&bad_boundary, "threshold"));

        // Prefix-split tokens ("jump" / "seek") require their full companion tag.
        let mut jump_only = record.clone();
        jump_only.keywords = vec!["Jump".to_string()];
        assert!(
            finalize_card_definition(
                &jump_only,
                &program,
                &header,
                6,
                vec![make_spell(vec![Operation::Draw { amount: 1 }])],
                vec![],
                BTreeSet::new(),
                BTreeSet::from(["jump-start".to_string()]),
                None,
                None,
                &[],
            )
            .is_err()
        );
        let mut jump_both = record.clone();
        jump_both.keywords = vec!["Jump".to_string(), "Jump-start".to_string()];
        assert!(
            finalize_card_definition(
                &jump_both,
                &program,
                &header,
                6,
                vec![make_spell(vec![Operation::Draw { amount: 1 }])],
                vec![],
                BTreeSet::new(),
                BTreeSet::from(["jump-start".to_string()]),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        let mut seek_only = landfall_rec.clone();
        seek_only.keywords = vec!["Seek".to_string()];
        seek_only.oracle_text = "Seek out \u{2014} You gain 1 life.".to_string();
        assert!(
            finalize_card_definition(
                &seek_only,
                &program,
                &landfall_header,
                6,
                vec![triggered.clone()],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );
        let mut seek_both = seek_only.clone();
        seek_both.keywords = vec!["Seek".to_string(), "Seek out".to_string()];
        assert!(
            finalize_card_definition(
                &seek_both,
                &program,
                &landfall_header,
                6,
                vec![triggered],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
    }

    #[test]
    fn changeling_echo_overload_and_regenerate_close_via_qualified_tags_and_ops() {
        // Changeling CDA closes on both creature and noncreature Kindred under v6.
        let mut changeling_creature = base_record(
            "Automaton Test",
            "Artifact Creature — Construct",
            Some("{1}"),
        );
        changeling_creature.power = Some("1".to_string());
        changeling_creature.toughness = Some("1".to_string());
        changeling_creature.keywords = vec!["Changeling".to_string()];
        let mut changeling_prog = base_program();
        changeling_prog.abilities = vec![AbilityIR {
            key: format!("{ORACLE_ID}:static:front:changeling"),
            ability_id: "static:front:changeling".to_string(),
            face_id: Some("front".to_string()),
            event: "continuous".to_string(),
            active_zone: "all".to_string(),
            capability_dependencies: vec!["continuous.characteristics.changeling".to_string()],
            handlers: vec![json!({
                "handler_id": "ability.static.all-creature-types-characteristic-definition.v1",
                "schema_version": 1,
                "event": "continuous",
                "fragment": {
                    "kind": "all_creature_types_characteristic_definition",
                    "value": { "schema_version": 1 }
                }
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "changeling-all-creature-types-characteristic-definition-v1"
            }),
            ..AbilityIR::default()
        }];
        let ok_ch = lower_card_record(&changeling_creature, &changeling_prog, 6);
        assert_eq!(ok_ch.status, CardStatus::Lowered);
        assert!(ok_ch.card.unwrap().keywords.is_empty());

        let mut changeling_kindred = base_record("Firdoch Test", "Kindred Artifact", Some("{2}"));
        changeling_kindred.keywords = vec!["Changeling".to_string()];
        assert_eq!(
            lower_card_record(&changeling_kindred, &changeling_prog, 6).status,
            CardStatus::Lowered
        );
        assert_eq!(
            lower_card_record(&changeling_kindred, &changeling_prog, 5).status,
            CardStatus::BlockedNative
        );

        // Echo / Overload tags emit only when their lowered AbilityDefinition exists.
        let echo_def = make_ability(
            format!("{ORACLE_ID}:trig:echo"),
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![],
            vec![Operation::Echo {
                price: ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
            }],
            None,
            vec![],
            None,
        );
        let mut echo_kw = Vec::new();
        let mut echo_tags = Vec::new();
        record_ability_closure_tags(&echo_def, &mut echo_kw, &mut echo_tags);
        assert_eq!(echo_tags, vec!["echo".to_string()]);
        assert!(echo_kw.is_empty());

        let overload_def = make_ability(
            format!("{ORACLE_ID}:spell:front:overload"),
            AbilityKind::OverloadedSpell {
                mana: ManaCost {
                    generic: 2,
                    colored: [0; 6],
                },
            },
            vec![],
            vec![Operation::Draw { amount: 1 }],
            None,
            vec![],
            None,
        );
        let mut ov_kw = Vec::new();
        let mut ov_tags = Vec::new();
        record_ability_closure_tags(&overload_def, &mut ov_kw, &mut ov_tags);
        assert_eq!(ov_tags, vec!["overload".to_string()]);
        assert!(ov_kw.is_empty());

        let cleave_def = make_ability(
            format!("{ORACLE_ID}:spell:front:cleave"),
            AbilityKind::CleavedSpell {
                mana: ManaCost {
                    generic: 3,
                    colored: [0; 6],
                },
            },
            vec![],
            vec![Operation::Draw { amount: 1 }],
            None,
            vec![],
            None,
        );
        let mut cl_kw = Vec::new();
        let mut cl_tags = Vec::new();
        record_ability_closure_tags(&cleave_def, &mut cl_kw, &mut cl_tags);
        assert_eq!(cl_tags, vec!["cleave".to_string()]);
        assert!(cl_kw.is_empty());

        // Regenerate keyword action closes on noncreature Land/Artifact without Keyword::Regenerate.
        let mut hollow = base_record("Yavimaya Hollow Test", "Legendary Land", None);
        hollow.keywords = vec!["Regenerate".to_string()];
        let hollow_header = validate_header(&hollow, &base_program(), 6).unwrap();
        let regen_ab = make_ability(
            format!("{ORACLE_ID}:ab:regen"),
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![],
            vec![Operation::RegenerateSource],
            None,
            vec![],
            None,
        );
        let hollow_ok = finalize_card_definition(
            &hollow,
            &base_program(),
            &hollow_header,
            6,
            vec![regen_ab],
            vec![],
            BTreeSet::new(),
            BTreeSet::new(),
            None,
            None,
            &[],
        )
        .expect("RegenerateSource closes Regenerate on noncreature land");
        assert!(hollow_ok.keywords.is_empty());
        assert!(
            finalize_card_definition(
                &hollow,
                &base_program(),
                &hollow_header,
                6,
                vec![],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );
    }

    #[test]
    fn spacecraft_card_header_requires_its_exact_station_threshold() {
        let mut record = base_record("Survey Craft", "Artifact — Spacecraft", Some("{2}"));
        record.power = Some("3".into());
        record.toughness = Some("2".into());
        let program = base_program();
        let header = validate_header(&record, &program, 6).unwrap();
        let ability = AbilityIR {
            key: format!("{ORACLE_ID}:static:station"),
            ability_id: "static:front:station".into(),
            event: "characteristics.evaluate".into(),
            active_zone: "battlefield".into(),
            handlers: vec![serde_json::json!({
                "event":"characteristics.evaluate","schema_version":1,
                "handler_id":"continuous.characteristics.station-symbols.v1",
                "symbols":[{"minimum":7,"power":3,"toughness":2,"keywords":[],"semantic_keys":[]}]
            })],
            ..AbilityIR::default()
        };
        let ctx = LoweringContext::new(&record, &program, 6);
        let kind = continuous::lower_continuous(&ctx, &ability).unwrap().unwrap();
        let carrier = make_ability(ability.key, kind, vec![], vec![], None, vec![], None);
        let finalize = |header, version, abilities| finalize_card_definition(
            &record, &program, header, version, abilities, vec![], BTreeSet::new(),
            BTreeSet::new(), None, None, &[],
        );
        let def = finalize(&header, 6, vec![carrier.clone()]).unwrap();
        assert_eq!((def.power, def.toughness), (Some(3), Some(2)));
        assert!(!def.card_types.contains(&CardType::Creature));
        assert!(finalize(&header, 5, vec![carrier.clone()]).is_err());
        assert!(finalize(&header, 6, vec![]).is_err());
        let mut mismatched = validate_header(&record, &program, 6).unwrap();
        mismatched.power = Some("4".into());
        assert!(finalize(&mismatched, 6, vec![carrier]).is_err());
    }

    #[test]
    fn stack_cascade_preserves_multiplicity_and_split_second_storm_gate_v6() {
        let make_stack_kw = |id: &str, tpl: &str, handler_id: &str, kind: &str| AbilityIR {
            key: format!("{ORACLE_ID}:{id}"),
            ability_id: id.to_string(),
            face_id: Some("front".to_string()),
            event: "spell.cast".to_string(),
            active_zone: "stack".to_string(),
            handlers: vec![json!({
                "event": "spell.cast",
                "handler_id": handler_id,
                "schema_version": 1,
                "fragment": {
                    "kind": "spell_cast_keyword_trigger",
                    "value": { "amount": 1, "kind": kind, "schema_version": 1 }
                }
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": tpl
            }),
            ..AbilityIR::default()
        };

        // Apex Devastator shape: 4x Cascade preserves all 4 instances in card.keywords.
        let mut apex = base_record("Apex Test", "Creature — Chimera Hydra", Some("{8}{G}{G}"));
        apex.power = Some("10".to_string());
        apex.toughness = Some("10".to_string());
        apex.colors = vec!["G".to_string()];
        apex.color_identity = vec!["G".to_string()];
        apex.keywords = vec!["Cascade".to_string()];
        let mut apex_prog = base_program();
        apex_prog.abilities = (0..4)
            .map(|i| {
                make_stack_kw(
                    &format!("trig:cascade:{i}"),
                    "cascade-stack-cast-trigger-v1",
                    "ability.trigger.cascade.v1",
                    "cascade",
                )
            })
            .collect();
        let apex_ok = lower_card_record(&apex, &apex_prog, 6);
        assert_eq!(apex_ok.status, CardStatus::Lowered);
        assert_eq!(
            apex_ok
                .card
                .unwrap()
                .keywords
                .iter()
                .filter(|k| **k == Keyword::Cascade)
                .count(),
            4
        );
        assert_eq!(
            lower_card_record(&apex, &apex_prog, 5).status,
            CardStatus::BlockedNative
        );

        // Storm on a Sorcery lowers on v6 and rejects on v5.
        let mut storm_rec = base_record("Grapeshot Test", "Sorcery", Some("{1}{R}"));
        storm_rec.colors = vec!["R".to_string()];
        storm_rec.color_identity = vec!["R".to_string()];
        storm_rec.keywords = vec!["Storm".to_string()];
        let mut storm_prog = base_program();
        storm_prog.abilities = vec![
            make_stack_kw(
                "trig:storm:0",
                "storm-stack-cast-trigger-v1",
                "ability.trigger.storm.v1",
                "storm",
            ),
            AbilityIR {
                key: format!("{ORACLE_ID}:spell:front"),
                ability_id: "spell:front".to_string(),
                face_id: Some("front".to_string()),
                event: "resolve".to_string(),
                active_zone: "stack".to_string(),
                destination: Some("graveyard".to_string()),
                effects: vec![
                    json!({"op": "draw", "player": "$controller", "count": 1, "private": true}),
                ],
                trust_level: "trusted".to_string(),
                provenance: json!({
                    "face_id": "front",
                    "template_id": "draw-controller-v1"
                }),
                ..AbilityIR::default()
            },
        ];
        assert_eq!(
            lower_card_record(&storm_rec, &storm_prog, 6).status,
            CardStatus::Lowered
        );
        assert_eq!(
            lower_card_record(&storm_rec, &storm_prog, 5).status,
            CardStatus::BlockedNative
        );

        // Split second static rule on an Instant lowers on v6; rejects unknown handler or v5.
        let mut ss_rec = base_record("Krosan Grip Test", "Instant", Some("{2}{G}"));
        ss_rec.colors = vec!["G".to_string()];
        ss_rec.color_identity = vec!["G".to_string()];
        ss_rec.keywords = vec!["Split second".to_string()];
        let mut ss_prog = base_program();
        ss_prog.abilities = vec![
            AbilityIR {
                key: format!("{ORACLE_ID}:static:ss"),
                ability_id: "static:ss".to_string(),
                face_id: Some("front".to_string()),
                event: "cast.static.rule".to_string(),
                active_zone: "stack".to_string(),
                handlers: vec![json!({
                    "event": "cast.static.rule",
                    "handler_id": "rule.stack.split-second.v1",
                    "schema_version": 1
                })],
                trust_level: "trusted".to_string(),
                provenance: json!({
                    "face_id": "front",
                    "template_id": "split-second-stack-static-v1"
                }),
                ..AbilityIR::default()
            },
            storm_prog.abilities[1].clone(),
        ];
        assert_eq!(
            lower_card_record(&ss_rec, &ss_prog, 6).status,
            CardStatus::Lowered
        );
        assert_eq!(
            lower_card_record(&ss_rec, &ss_prog, 5).status,
            CardStatus::BlockedNative
        );
        let mut bad_ss = ss_prog.clone();
        bad_ss.abilities[0].handlers[0]["handler_id"] =
            json!("rule.stack.controller-spell-split-second.v1");
        assert_eq!(
            lower_card_record(&ss_rec, &bad_ss, 6).status,
            CardStatus::BlockedNative
        );

        // Prowess trigger emits Keyword::Prowess while preserving trigger multiplicity.
        let prowess_def = make_ability(
            format!("{ORACLE_ID}:trig:prowess"),
            AbilityKind::Triggered {
                event: TriggerEvent::Prowess,
            },
            vec![],
            vec![],
            None,
            vec![],
            None,
        );
        let mut p_kw = Vec::new();
        let mut p_tags = Vec::new();
        record_ability_closure_tags(&prowess_def, &mut p_kw, &mut p_tags);
        assert_eq!(p_kw, vec![Keyword::Prowess]);
    }

    #[test]
    fn parse_star_offset_and_layouts_dryad_arbor_leveler_meld() {
        assert_eq!(parse_star_offset("*"), Some(0));
        assert_eq!(parse_star_offset("1+*"), Some(1));
        assert_eq!(parse_star_offset("*+2"), Some(2));
        assert_eq!(parse_star_offset("+1+*"), None);
        assert_eq!(parse_star_offset("-1+*"), None);
        assert_eq!(parse_star_offset("2"), None);

        let stat_offset_1 = make_ability(
            format!("{ORACLE_ID}:stat:t"),
            AbilityKind::StatDefinition {
                definition: _np_rules_native::game::artifacts::DefinedStat {
                    characteristic: _np_rules_native::game::artifacts::EffectiveStat::Toughness,
                    quantity: _np_rules_native::game::artifacts::QueryQuantity {
                        domain:
                            _np_rules_native::game::artifacts::quantity::QueryDomain::Battlefield,
                        predicate: _np_rules_native::game::artifacts::ObjectPredicate::default(),
                        reduction:
                            _np_rules_native::game::artifacts::quantity::QueryReduction::Count,
                    },
                    offset: 1,
                },
            },
            vec![],
            vec![],
            None,
            vec![],
            None,
        );
        assert_eq!(
            parse_stat(
                Some("1+*"),
                "toughness",
                std::slice::from_ref(&stat_offset_1)
            )
            .unwrap(),
            None
        );
        assert!(
            parse_stat(
                Some("*+2"),
                "toughness",
                std::slice::from_ref(&stat_offset_1)
            )
            .is_err()
        );
        assert!(parse_stat(Some("*"), "toughness", &[stat_offset_1]).is_err());

        // Dryad Arbor ([Land, Creature]) lowers under v6, rejected under v5.
        let mut dryad = base_record("Dryad Arbor", "Land Creature — Forest Dryad", None);
        dryad.power = Some("1".to_string());
        dryad.toughness = Some("1".to_string());
        dryad.colors = vec!["G".to_string()];
        dryad.color_identity = vec!["G".to_string()];
        let prog = base_program();
        assert_eq!(
            lower_card_record(&dryad, &prog, 6).status,
            CardStatus::Lowered
        );
        assert_eq!(
            lower_card_record(&dryad, &prog, 5).status,
            CardStatus::BlockedNative
        );

        // Leveler single-face header lowers under v6, rejected under v5.
        let mut leveler = base_record("Leveler Test", "Creature — Human", Some("{W}"));
        leveler.layout = "leveler".to_string();
        leveler.power = Some("1".to_string());
        leveler.toughness = Some("1".to_string());
        assert_eq!(
            lower_card_record(&leveler, &prog, 6).status,
            CardStatus::Lowered
        );
        assert_eq!(
            lower_card_record(&leveler, &prog, 5).status,
            CardStatus::BlockedNative
        );

        // Meld is single-face: land half lowers, uncastable empty-cost result face explicitly rejected.
        let mut meld_land = base_record("Hanweir Battlements Test", "Land", None);
        meld_land.layout = "meld".to_string();
        assert_eq!(
            lower_card_record(&meld_land, &prog, 6).status,
            CardStatus::Lowered
        );

        let mut meld_result = base_record(
            "Hanweir, the Writhing Township",
            "Legendary Creature — Eldrazi Ooze",
            None,
        );
        meld_result.layout = "meld".to_string();
        meld_result.power = Some("7".to_string());
        meld_result.toughness = Some("4".to_string());
        let blocked_result = lower_card_record(&meld_result, &prog, 6);
        assert_eq!(blocked_result.status, CardStatus::BlockedNative);
        assert!(
            blocked_result
                .card_issue
                .unwrap()
                .contains("meld result definition requires derivative catalog admission")
        );
    }

    #[test]
    fn residual_precedes_catalog_admission_and_structural_catalog_stays_closed() {
        let mut card = base_record("Catalog Test", "Artifact", Some("{2}"));
        let catalog_ab = AbilityIR {
            key: format!("{ORACLE_ID}:ability:catalog:front:ab1"),
            ability_id: "ability:catalog:front:ab1".to_string(),
            face_id: Some("front".to_string()),
            event: "activate".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "provisional".to_string(),
            requires_arbiter: false,
            handlers: vec![json!({
                "handler_id": "activation.catalog.pinned.v1",
                "ability": {
                    "ability_id": "ab1",
                    "builtin_semantic_key": null,
                    "cost_text": "{2}",
                    "oracle_line": "{2}: Do something uncompiled."
                }
            })],
            ..AbilityIR::default()
        };
        assert!(is_structural_activated_ability_catalog_program(&catalog_ab));

        // Residual-bearing card reports residual count instead of catalog trust failure.
        let mut with_res = base_program();
        with_res.abilities = vec![catalog_ab.clone()];
        with_res.residuals =
            vec![json!({"reason": "activated effect has no exact generic template"})];
        let blocked_res = lower_card_record(&card, &with_res, 6);
        assert_eq!(blocked_res.status, CardStatus::BlockedUpstream);
        assert!(
            blocked_res
                .card_issue
                .unwrap()
                .contains("uncompiled upstream residual")
        );

        // Without residuals, an uncompiled non-Equip/non-Cycling catalog carrier still fails closed.
        let mut no_res = base_program();
        no_res.abilities = vec![catalog_ab];
        let blocked_uncomp = lower_card_record(&card, &no_res, 6);
        assert_eq!(blocked_uncomp.status, CardStatus::BlockedUpstream);
        assert!(
            blocked_uncomp
                .card_issue
                .unwrap()
                .contains("structural activation catalog carrier has no compiled effect_nodes")
        );

        // Printed X count must match exact x_units (e.g. `{X}{X}` requires 2, not 1).
        card = base_record("Empty the Pits Test", "Instant", Some("{X}{X}{B}{B}{B}{B}"));
        card.colors = vec!["B".to_string()];
        card.color_identity = vec!["B".to_string()];
        let xx_prog = base_program();
        let xx_header = validate_header(&card, &xx_prog, 6).unwrap();
        let spell_with_x = |x_units: u16| {
            make_ability(
                format!("{ORACLE_ID}:spell:front"),
                AbilityKind::Spell,
                vec![],
                vec![Operation::Draw { amount: 1 }],
                Some(CostSpec {
                    objects: vec![],
                    x_units,
                    kicker: None,
                    addons: vec![],
                    payment_modifiers: vec![],
                    extended_mana: None,
                    ..Default::default()
                }),
                vec![],
                None,
            )
        };
        assert!(
            finalize_card_definition(
                &card,
                &xx_prog,
                &xx_header,
                6,
                vec![spell_with_x(2)],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        assert!(
            finalize_card_definition(
                &card,
                &xx_prog,
                &xx_header,
                6,
                vec![spell_with_x(1)],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );
    }

    #[test]
    fn heal_channel_double_surge_and_nonlegendary_partner_with_reconcile_strictly() {
        let prog = base_program();

        // Heal reconciles only alongside compiled Regenerate.
        let mut heal_regen = base_record("Drudge Test", "Creature — Skeleton", Some("{1}{B}"));
        heal_regen.power = Some("1".to_string());
        heal_regen.toughness = Some("1".to_string());
        heal_regen.colors = vec!["B".to_string()];
        heal_regen.color_identity = vec!["B".to_string()];
        heal_regen.keywords = vec!["Heal".to_string(), "Regenerate".to_string()];
        let hr_header = validate_header(&heal_regen, &prog, 6).unwrap();
        let regen_ab = make_ability(
            format!("{ORACLE_ID}:ab:regen"),
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![],
            vec![Operation::RegenerateSource],
            None,
            vec![],
            None,
        );
        assert!(
            finalize_card_definition(
                &heal_regen,
                &prog,
                &hr_header,
                6,
                vec![regen_ab.clone()],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        let mut heal_only = heal_regen.clone();
        heal_only.keywords = vec!["Heal".to_string()];
        assert!(
            finalize_card_definition(
                &heal_only,
                &prog,
                &hr_header,
                6,
                vec![regen_ab],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );
        assert!(
            finalize_card_definition(
                &heal_regen,
                &prog,
                &hr_header,
                6,
                vec![],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );

        // Channel matches HandOwner activation only, never CyclingHand.
        let mut channel_rec = heal_regen.clone();
        channel_rec.keywords = vec!["Channel".to_string()];
        let make_access_ab = |access: ActivationAccess| {
            make_ability(
                format!("{ORACLE_ID}:ab:chan"),
                AbilityKind::Activated {
                    activation: _np_rules_native::game::artifacts::activation::ActivationSpec {
                        access,
                        timing: _np_rules_native::game::artifacts::activation::ActivationTiming::Priority,
                        cost: _np_rules_native::game::artifacts::activation::ActivationCost {
                            mana: ManaCost {
                                generic: 1,
                                colored: [0; 6],
                            },
                            tap_source: false,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: _np_rules_native::game::artifacts::activation::ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: _np_rules_native::game::artifacts::ActivationRequirements::default(),
                    },
                },
                vec![],
                vec![Operation::Draw { amount: 1 }],
                None,
                vec![],
                None,
            )
        };
        assert!(
            finalize_card_definition(
                &channel_rec,
                &prog,
                &hr_header,
                6,
                vec![make_access_ab(ActivationAccess::HandOwner)],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        assert!(
            finalize_card_definition(
                &channel_rec,
                &prog,
                &hr_header,
                6,
                vec![make_access_ab(ActivationAccess::CyclingHand)],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );

        // Double matches DamageRule::Multiply { factor: 2 }, never factor: 3.
        let mut double_rec = base_record("Furnace Test", "Enchantment", Some("{1}{R}{R}{R}"));
        double_rec.colors = vec!["R".to_string()];
        double_rec.color_identity = vec!["R".to_string()];
        double_rec.keywords = vec!["Double".to_string()];
        let dbl_header = validate_header(&double_rec, &prog, 6).unwrap();
        let make_mult = |factor: u32| {
            make_ability(
                format!("{ORACLE_ID}:static:mult"),
                AbilityKind::DamageRule {
                    rule: _np_rules_native::game::artifacts::DamageRule::Multiply {
                        factor,
                        source: _np_rules_native::game::artifacts::ObjectPredicate::default(),
                        recipient:
                            _np_rules_native::game::artifacts::damage_rules::DamageRecipientPredicate::Any,
                        combat: None,
                    },
                },
                vec![],
                vec![],
                None,
                vec![],
                None,
            )
        };
        assert!(
            finalize_card_definition(
                &double_rec,
                &prog,
                &dbl_header,
                6,
                vec![make_mult(2)],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        assert!(
            finalize_card_definition(
                &double_rec,
                &prog,
                &dbl_header,
                6,
                vec![make_mult(3)],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );

        // Surge maps only ControllerCastAnotherSpell on AlternativeFixedMana.
        let make_alt = |condition| CastPermission::AlternativeFixedMana {
            mana: ManaCost {
                generic: 1,
                colored: [0; 6],
            },
            condition,
        };
        assert_eq!(
            cast_permission_keyword(&make_alt(
                _np_rules_native::game::artifacts::cast_permissions::AlternativeCastCondition::ControllerCastAnotherSpell
            )),
            Some("surge")
        );
        assert_eq!(
            cast_permission_keyword(&make_alt(
                _np_rules_native::game::artifacts::cast_permissions::AlternativeCastCondition::Always
            )),
            None
        );

        // Battlebond non-legendary Partner with lowers on v6; non-legendary Choose a background stays blocked.
        let mut bb = base_record(
            "Lore Weaver Test",
            "Creature — Human Wizard",
            Some("{3}{U}"),
        );
        bb.power = Some("2".to_string());
        bb.toughness = Some("2".to_string());
        bb.colors = vec!["U".to_string()];
        bb.color_identity = vec!["U".to_string()];
        bb.keywords = vec!["Partner with".to_string()];
        let mut bb_prog = base_program();
        bb_prog.abilities = vec![AbilityIR {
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
                        "partner_name": "Ley Weaver",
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
        }];
        assert_eq!(
            lower_card_record(&bb, &bb_prog, 6).status,
            CardStatus::Lowered
        );
    }

    #[test]
    fn stack_counter_and_price_follow_distinct_pinned_targets() {
        use _np_rules_native::game::artifacts::object_predicate::{StackItemFilter, TargetPredicateFilter};
        let mut record = base_record("Not of This World", "Kindred Instant — Eldrazi", Some("{7}"));
        record.oracle_text = concat!(
            "Counter target spell or ability that targets a permanent you control.\n",
            "This spell costs {7} less to cast if it targets a spell or ability that targets a creature you control with power 7 or greater."
        ).into();
        let mut program = base_program();
        program.faces[0].type_line = record.type_line.clone();
        program.faces[0].mana_cost = record.mana_cost.clone();
        program.faces[0].oracle_text = record.oracle_text.clone();

        let stack_target = |predicate| json!({
            "categories": ["spell", "ability"], "count": 1, "predicate": predicate,
            "source_exclusion": true, "zones": ["stack"],
        });
        let spell = AbilityIR {
            key: format!("{ORACLE_ID}:spell:front"),
            ability_id: "spell:front".into(),
            face_id: Some("front".into()), event: "resolve".into(), active_zone: "stack".into(),
            destination: Some("graveyard".into()), trust_level: "trusted".into(),
            capability_dependencies: vec!["stack.counter.effect".into(), "target.revalidate_resolution".into()],
            target_schema: Some(stack_target("stack_targets_controlled_permanent_v1")),
            effects: vec![json!({"op": "counter_stack_target", "stack": "$target.0"})],
            ..AbilityIR::default()
        };
        let price = AbilityIR {
            key: format!("{ORACLE_ID}:static:front:n2"),
            ability_id: "static:front:n2".into(), face_id: Some("front".into()),
            event: "cast.cost.modify".into(), active_zone: "all".into(), trust_level: "trusted".into(),
            capability_dependencies: vec![
                "casting.cost.self_target_generic_reduction".into(),
                "casting.cost.targeted_fixed_generic".into(),
            ],
            handlers: vec![json!({
                "event": "cast.cost.modify", "handler_id": "modification.cast-cost.targeted-fixed.v1",
                "modifier": {
                    "generic": -7, "schema_version": 2, "subject": "spell_target",
                    "target_schema": stack_target("stack_targets_controlled_power_seven_creature_v1"),
                },
                "schema_version": 1,
            })],
            ..AbilityIR::default()
        };
        program.abilities = vec![spell, price];
        let projection = lower_card_record(&record, &program, 6);
        assert_eq!(projection.status, CardStatus::Lowered, "{:?}", projection.card_issue);
        let card = projection.card.unwrap();
        let spell = card.spell_ability().unwrap();
        assert!(matches!(spell.targets.as_slice(),
            [TargetRequirement::StackSpellOrAbility { exclude_self: true, predicate: Some(p) }]
                if p.target_predicate == Some(TargetPredicateFilter::StackItem(StackItemFilter::TargetsControlledPermanent))));
        assert!(matches!(spell.instructions.as_slice(), [Operation::CounterStackTarget { target: 0, .. }]));
        let modifier = card.cast_cost_modifiers().next().unwrap();
        assert_eq!(modifier.generic_reduction, 7);
        assert_eq!(modifier.target_condition.as_ref().unwrap().target_predicate,
            Some(TargetPredicateFilter::StackItem(StackItemFilter::TargetsControlledCreatureWithPowerAtLeast(7))));

        program.abilities[1].handlers[0]["modifier"]["generic"] = json!(-6);
        assert_ne!(lower_card_record(&record, &program, 6).status, CardStatus::Lowered);
        program.abilities[1].handlers[0]["modifier"]["generic"] = json!(-7);
        program.abilities[0].effects[0]["stack"] = json!("$target.1");
        assert_ne!(lower_card_record(&record, &program, 6).status, CardStatus::Lowered);
    }

    #[test]
    fn bargain_cost_attaches_to_spell_cost_spec_and_rejects_duplicates() {
        let mut rec = base_record("Bargain Test Spell", "Instant", Some("{1}{B}"));
        rec.colors = vec!["B".to_string()];
        rec.color_identity = vec!["B".to_string()];
        rec.keywords = vec!["Bargain".to_string()];
        rec.oracle_text = "Bargain\nDraw a card.".to_string();
        let mut prog = base_program();
        prog.faces = vec![FaceIR {
            face_id: "front".to_string(),
            name: "Bargain Test Spell".to_string(),
            type_line: "Instant".to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            oracle_text: rec.oracle_text.clone(),
            ..FaceIR::default()
        }];
        let bargain_ability = AbilityIR {
            key: format!("{ORACLE_ID}:static:front:n1"),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "cast.cost".to_string(),
            active_zone: "all".to_string(),
            coverage: vec!["generated_oracle_ir".to_string(), "runtime_static_handler".to_string()],
            capability_dependencies: vec!["casting.additional_cost.bargain".to_string()],
            handlers: vec![json!({
                "handler_id": "casting.bargain.optional-sacrifice.v1",
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "bargain": {
                    "instance_id": "front:bargain:1",
                    "schema_version": 1
                }
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "printed-bargain-declaration-v1"
            }),
            ..AbilityIR::default()
        };
        let draw_spell = AbilityIR {
            key: format!("{ORACLE_ID}:spell:front"),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            effects: vec![json!({
                "op": "draw",
                "count": 1,
                "player": "$controller",
                "private": true
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({"face_id": "front"}),
            ..AbilityIR::default()
        };
        prog.abilities = vec![draw_spell, bargain_ability.clone()];
        let lowered = lower_card_record(&rec, &prog, 6);
        assert_eq!(lowered.status, CardStatus::Lowered, "{:?}", lowered.card_issue);
        let card = lowered.card.unwrap();
        let spell_cost = card
            .spell_ability()
            .and_then(|sp| sp.costs.as_ref())
            .expect("spell costs");
        assert_eq!(
            spell_cost.bargain,
            Some(BargainCostSpec {
                instance_id: "front:bargain:1".into(),
                generic_reduction: 0,
            })
        );

        // Duplicate Bargain declaration on the same face fails closed.
        let mut dup_prog = prog.clone();
        let mut second = bargain_ability.clone();
        second.key = format!("{ORACLE_ID}:static:front:n2");
        second.ability_id = "static:front:n2".to_string();
        dup_prog.abilities.push(second);
        assert_eq!(
            lower_card_record(&rec, &dup_prog, 6).status,
            CardStatus::BlockedNative
        );

        // Stonesplitter Bolt shape: attaching bargain preserves existing x_units = 1.
        let mut x_abilities = vec![make_ability(
            format!("{ORACLE_ID}:spell:front"),
            AbilityKind::Spell,
            vec![],
            vec![],
            Some(CostSpec {
                x_units: 1,
                ..CostSpec::default()
            }),
            vec![],
            None,
        )];
        attach_bargain_costs(
            &mut x_abilities,
            vec![BargainCostSpec {
                instance_id: "front:bargain:1".into(),
                generic_reduction: 0,
            }],
            "",
        )
        .expect("bargain attaches alongside x_units=1");
        let x_cost = x_abilities[0].costs.as_ref().unwrap();
        assert_eq!(x_cost.x_units, 1);
        assert_eq!(
            x_cost.bargain,
            Some(BargainCostSpec {
                instance_id: "front:bargain:1".into(),
                generic_reduction: 0,
            })
        );
        assert!(
            attach_bargain_costs(
                &mut x_abilities,
                vec![BargainCostSpec {
                    instance_id: "front:bargain:2".into(),
                    generic_reduction: 0,
                }],
                "",
            )
            .is_err()
        );

        // Synthesized permanent spell binds BargainCostSpec.
        let mut creature = base_record("Bargain Creature", "Creature — Ouphe", Some("{1}{G}"));
        creature.power = Some("2".to_string());
        creature.toughness = Some("2".to_string());
        creature.colors = vec!["G".to_string()];
        creature.color_identity = vec!["G".to_string()];
        creature.keywords = vec!["Bargain".to_string()];
        creature.oracle_text = "Bargain".to_string();
        let mut creature_prog = base_program();
        creature_prog.faces = vec![FaceIR {
            face_id: "front".to_string(),
            name: "Bargain Creature".to_string(),
            type_line: "Creature — Ouphe".to_string(),
            mana_cost: Some("{1}{G}".to_string()),
            oracle_text: creature.oracle_text.clone(),
            ..FaceIR::default()
        }];
        creature_prog.abilities = vec![bargain_ability];
        let lowered_creature = lower_card_record(&creature, &creature_prog, 6);
        assert_eq!(
            lowered_creature.status,
            CardStatus::Lowered,
            "{:?}",
            lowered_creature.card_issue
        );
        assert_eq!(
            lowered_creature
                .card
                .unwrap()
                .spell_ability()
                .and_then(|sp| sp.costs.as_ref())
                .and_then(|c| c.bargain.as_ref())
                .map(|b| b.instance_id.as_str()),
            Some("front:bargain:1")
        );
    }

    #[test]
    fn casualty_cost_attaches_to_spell_cost_spec_and_rejects_duplicates() {
        let mut rec = base_record("Casualty Test Spell", "Sorcery", Some("{1}{B}"));
        rec.colors = vec!["B".to_string()];
        rec.color_identity = vec!["B".to_string()];
        rec.keywords = vec!["Casualty".to_string()];
        rec.oracle_text = "Casualty 3\nDraw a card.".to_string();
        let mut prog = base_program();
        prog.faces = vec![FaceIR {
            face_id: "front".to_string(),
            name: "Casualty Test Spell".to_string(),
            type_line: "Sorcery".to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            oracle_text: rec.oracle_text.clone(),
            ..FaceIR::default()
        }];
        let cas_ability = AbilityIR {
            key: format!("{ORACLE_ID}:static:front:n1"),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "cast.cost".to_string(),
            active_zone: "all".to_string(),
            coverage: vec!["generated_oracle_ir".to_string(), "runtime_static_handler".to_string()],
            capability_dependencies: vec!["casting.additional_cost.casualty_fixed".to_string()],
            handlers: vec![json!({
                "handler_id": "casting.casualty.fixed-sacrifice.v1",
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "casualty": {
                    "instance_id": "front:casualty:line:1",
                    "minimum_power": 3,
                    "schema_version": 1
                }
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "ordinary-fixed-casualty-v1"
            }),
            ..AbilityIR::default()
        };
        let draw_spell = AbilityIR {
            key: format!("{ORACLE_ID}:spell:front"),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            effects: vec![json!({
                "op": "draw",
                "count": 1,
                "player": "$controller",
                "private": true
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({"face_id": "front"}),
            ..AbilityIR::default()
        };
        prog.abilities = vec![draw_spell, cas_ability.clone()];
        let lowered = lower_card_record(&rec, &prog, 6);
        assert_eq!(lowered.status, CardStatus::Lowered, "{:?}", lowered.card_issue);
        let card = lowered.card.unwrap();
        let spell_cost = card
            .spell_ability()
            .and_then(|sp| sp.costs.as_ref())
            .expect("spell costs");
        assert_eq!(
            spell_cost.casualty,
            vec![CasualtyCostSpec {
                instance_id: "front:casualty:line:1".into(),
                minimum_power: 3,
            }]
        );

        let mut dup_prog = prog.clone();
        let mut second = cas_ability;
        second.key = format!("{ORACLE_ID}:static:front:n2");
        second.ability_id = "static:front:n2".to_string();
        dup_prog.abilities.push(second);
        assert_eq!(
            lower_card_record(&rec, &dup_prog, 6).status,
            CardStatus::BlockedNative
        );

        // Cut of the Profits shape: attaching casualty preserves existing x_units = 1.
        let mut x_abilities = vec![make_ability(
            format!("{ORACLE_ID}:spell:front"),
            AbilityKind::Spell,
            vec![],
            vec![],
            Some(CostSpec {
                x_units: 1,
                ..CostSpec::default()
            }),
            vec![],
            None,
        )];
        attach_casualty_costs(
            &mut x_abilities,
            vec![CasualtyCostSpec {
                instance_id: "front:casualty:line:1".into(),
                minimum_power: 3,
            }],
            "",
        )
        .expect("casualty attaches alongside x_units=1");
        let x_cost = x_abilities[0].costs.as_ref().unwrap();
        assert_eq!(x_cost.x_units, 1);
        assert_eq!(x_cost.casualty.len(), 1);
    }

    #[test]
    fn permanent_kicker_binds_implicit_spell_cost_and_for_mirrodin_job_select_triple_flashback_partner()
     {
        let prog = base_program();

        // 1. Kavu Primarch shape: permanent with `cast.cost` ordinary kicker and no `resolve`
        //    ability binds kicker onto the synthesized `AbilityKind::Spell` CostSpec.
        let mut kavu = base_record("Kavu Primarch Test", "Creature — Kavu", Some("{3}{G}"));
        kavu.power = Some("3".to_string());
        kavu.toughness = Some("3".to_string());
        kavu.colors = vec!["G".to_string()];
        kavu.color_identity = vec!["G".to_string()];
        kavu.keywords = vec!["Kicker".to_string()];
        kavu.oracle_text = "Kicker {4}".to_string();
        let mut kavu_prog = base_program();
        kavu_prog.faces = vec![FaceIR {
            face_id: "front".to_string(),
            name: "Kavu Primarch Test".to_string(),
            type_line: "Creature — Kavu".to_string(),
            mana_cost: Some("{3}{G}".to_string()),
            oracle_text: "Kicker {4}".to_string(),
            ..FaceIR::default()
        }];
        kavu_prog.abilities = vec![AbilityIR {
            key: format!("{ORACLE_ID}:static:front:n1"),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "cast.cost".to_string(),
            active_zone: "all".to_string(),
            coverage: vec!["kicker".to_string()],
            capability_dependencies: vec!["casting.kicker.fixed_mana".to_string()],
            handlers: vec![json!({
                "handler_id": "casting.kicker.fixed-mana.v1",
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "kicker": {
                    "schema_version": 1,
                    "ability_id": "ab1",
                    "line_index": 0,
                    "oracle_line": "Kicker {4}",
                    "cost_text": "{4}",
                    "mana_cost": {
                        "GENERIC": 4,
                        "W": 0,
                        "U": 0,
                        "B": 0,
                        "R": 0,
                        "G": 0,
                        "C": 0
                    }
                }
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "single-fixed-mana-kicker-v1"
            }),
            ..AbilityIR::default()
        }];
        let kavu_ok = lower_card_record(&kavu, &kavu_prog, 6);
        assert_eq!(
            kavu_ok.status,
            CardStatus::Lowered,
            "{:?}",
            kavu_ok.card_issue
        );
        let kavu_card = kavu_ok.card.unwrap();
        assert_eq!(
            kavu_card
                .spell_ability()
                .and_then(|sp| sp.costs.as_ref())
                .and_then(|c| c.kicker),
            Some(ManaCost {
                generic: 4,
                colored: [0; 6],
            })
        );

        // Two fixed kickers on one permanent fail closed.
        let mut two_kicker_prog = kavu_prog.clone();
        let mut second = kavu_prog.abilities[0].clone();
        second.key = format!("{ORACLE_ID}:static:front:n2");
        second.ability_id = "static:front:n2".to_string();
        two_kicker_prog.abilities.push(second);
        assert_eq!(
            lower_card_record(&kavu, &two_kicker_prog, 6).status,
            CardStatus::BlockedNative
        );

        // 2. For Mirrodin! and Job Select emit their exact pseudo-keywords on self-entry
        //    CreateTokenThenAttachSource triggers and fail closed without that op.
        for (cap, cov) in [
            ("trigger.keyword.living_weapon", "living weapon"),
            ("trigger.keyword.for_mirrodin", "for mirrodin!"),
            ("trigger.keyword.job_select", "job select"),
        ] {
            let ab = AbilityIR {
                key: format!("{ORACLE_ID}:trigger:front:n1"),
                ability_id: "trigger:front:n1".to_string(),
                face_id: Some("front".to_string()),
                event: "permanent.enter.self".to_string(),
                active_zone: "battlefield".to_string(),
                coverage: vec![cov.to_string()],
                capability_dependencies: vec![cap.to_string()],
                trust_level: "trusted".to_string(),
                ..AbilityIR::default()
            };
            let mut tags = Vec::new();
            record_equip_token_trigger_keywords(
                &ab,
                &TriggerEvent::SelfEnteredBattlefield,
                &[],
                None,
                &[Operation::CreateTokenThenAttachSource {
                    token: "token:x:0".to_string(),
                }],
                &mut tags,
            )
            .unwrap();
            assert_eq!(tags, vec![cov.to_string()]);
            assert!(
                record_equip_token_trigger_keywords(
                    &ab,
                    &TriggerEvent::SelfEnteredBattlefield,
                    &[],
                    None,
                    &[Operation::Draw { amount: 1 }],
                    &mut Vec::new(),
                )
                .is_err()
            );
        }

        // 3. Triple reconciles only DamageRule::Multiply { factor: 3 }, never factor: 2.
        let mut triple_rec = base_record(
            "Fiery Emancipation Test",
            "Enchantment",
            Some("{3}{R}{R}{R}"),
        );
        triple_rec.colors = vec!["R".to_string()];
        triple_rec.color_identity = vec!["R".to_string()];
        triple_rec.keywords = vec!["Triple".to_string()];
        let trp_header = validate_header(&triple_rec, &prog, 6).unwrap();
        let make_mult = |factor: u32| {
            make_ability(
                format!("{ORACLE_ID}:static:mult"),
                AbilityKind::DamageRule {
                    rule: _np_rules_native::game::artifacts::DamageRule::Multiply {
                        factor,
                        source: _np_rules_native::game::artifacts::ObjectPredicate::default(),
                        recipient:
                            _np_rules_native::game::artifacts::damage_rules::DamageRecipientPredicate::Any,
                        combat: None,
                    },
                },
                vec![],
                vec![],
                None,
                vec![],
                None,
            )
        };
        assert!(
            finalize_card_definition(
                &triple_rec,
                &prog,
                &trp_header,
                6,
                vec![make_mult(3)],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        assert!(
            finalize_card_definition(
                &triple_rec,
                &prog,
                &trp_header,
                6,
                vec![make_mult(2)],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );

        // 4. Object-cost flashback handlers emit "flashback"; unrelated handlers stay None.
        let alt_perm = CastPermission::AlternateCostWithObjectCost {
            mana: ManaCost {
                generic: 0,
                colored: [0; 6],
            },
            object_cost: _np_rules_native::game::artifacts::selected_cost::SelectedCost {
                operation: _np_rules_native::game::artifacts::selected_cost::SelectedOperation::Sacrifice,
                access: _np_rules_native::game::artifacts::selected_cost::PayerAccess::ControlledBattlefield,
                source_relation:
                    _np_rules_native::game::artifacts::selected_cost::SourceRelation::Eligible,
                count: 3,
                predicate: None,
            },
            condition: _np_rules_native::game::artifacts::cast_permissions::AlternativeCastCondition::Always,
        };
        for handler_id in [
            "casting.flashback.fixed-creature-sacrifice.v1",
            "casting.flashback.fixed-tap-creatures.v1",
        ] {
            let ab = AbilityIR {
                handlers: vec![json!({ "handler_id": handler_id })],
                ..AbilityIR::default()
            };
            assert_eq!(
                cast_permission_keyword_for_ability(&ab, &alt_perm),
                Some("flashback")
            );
        }
        let other_alt = AbilityIR {
            handlers: vec![json!({ "handler_id": "casting.alternative.other.v1" })],
            ..AbilityIR::default()
        };
        assert_eq!(
            cast_permission_keyword_for_ability(&other_alt, &alt_perm),
            None
        );

        // 5. Tagged partner variants reconcile Scryfall's umbrella "partner" tag while
        //    preserving the exact CommanderPairingKind on the ability definition.
        let mut tagged_rec = base_record(
            "Leonardo Test",
            "Legendary Creature — Mutant Ninja Turtle",
            Some("{W}{U}"),
        );
        tagged_rec.power = Some("2".to_string());
        tagged_rec.toughness = Some("2".to_string());
        tagged_rec.colors = vec!["W".to_string(), "U".to_string()];
        tagged_rec.color_identity = vec!["W".to_string(), "U".to_string()];
        tagged_rec.keywords = vec!["Partner".to_string()];
        let tagged_header = validate_header(&tagged_rec, &prog, 6).unwrap();
        let cs_ab = make_ability(
            format!("{ORACLE_ID}:static:front:pairing"),
            AbilityKind::CommanderPermission {
                permission: CommanderPermission::Pairing {
                    pairing: CommanderPairingKind::CharacterSelect,
                    partner_name: None,
                },
            },
            vec![],
            vec![],
            None,
            vec![],
            None,
        );
        assert!(
            finalize_card_definition(
                &tagged_rec,
                &prog,
                &tagged_header,
                6,
                vec![cs_ab],
                vec![],
                BTreeSet::from(["partner—character select".to_string()]),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        assert!(
            finalize_card_definition(
                &tagged_rec,
                &prog,
                &tagged_header,
                6,
                vec![],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );
    }

    #[test]
    fn uniform_x_damage_keeps_cardinality_and_does_not_split_the_total() {
        use _np_rules_native::game::artifacts::allocated_damage::AllocatedDamage;
        let rec = base_record("Damage", "Sorcery", Some("{X}{X}{X}{R}{R}"));
        let prog = base_program();
        let mut ab = AbilityIR {
            event: "resolve".into(), active_zone: "stack".into(), destination: Some("graveyard".into()),
            target_schema: Some(json!({"categories":["player","permanent"],"zones":["player","battlefield"],
                "predicate":"damageable","count_parameter":{"schema_version":1,"parameter":"x","selection":"up_to"}})),
            capability_dependencies: ["target.cardinality.mana_announced_x", "target.revalidate_resolution",
                "damage.batch.fixed_set", "damage.source.stack_current_or_lki",
                "damage.batch.scaled_announced_x_each_target", "quantity_expression.declared_effect_amount"]
                .into_iter().map(String::from).collect(),
            ..Default::default()
        };
        let node = json!({"op":"damage_fixed_set","source":"$source","scaled_announced_target_damage_version":1,
            "amount":{"kind":"cast_x_effect_amount","schema_version":4,"coefficient":5}});
        ab.effects = vec![node.clone()];
        let read = |ab:&AbilityIR, node:&Value| {
            let ctx = LoweringContext::new(&rec,&prog,6).for_ability(ab).unwrap().for_instruction(0);
            let groups = targets::lower_target_groups(&ctx, ab.target_schema.as_ref().unwrap()).unwrap();
            instructions::lower_instruction_with_groups(&ctx,node,&[],&groups,&mut vec![])
        };
        assert!(matches!(read(&ab,&node).unwrap(),
            Operation::AllocatedDamage { allocation: AllocatedDamage::EachTarget { .. } }));
        ab.target_schema.as_mut().unwrap()["count_parameter"]["selection"] = json!("exact");
        assert!(read(&ab,&node).is_err());
        let fixed = json!({"op":"damage_fixed_set","source":"$source",
            "scaled_announced_target_damage_version":2,"amount":4});
        assert!(matches!(read(&ab,&fixed).unwrap(),
            Operation::AllocatedDamage { allocation: AllocatedDamage::EachTarget { .. } }));
    }

    #[test]
    fn untap_and_modify_preserves_its_authored_target_minimum() {
        use _np_rules_native::game::artifacts::action_targets::TargetCount;
        let effects = [
            json!({"op":"untap_targets","cards":"$targets","maximum_targets":2}),
            json!({"op":"apply_source_characteristics_until_end_of_turn","cards":"$targets",
                "keywords":[],"maximum_targets":2,"power":2,"toughness":2,"schema_version":6}),
        ];
        let record = base_record("Test source", "Instant", Some("{1}{W}"));
        let program = base_program();
        let ctx = LoweringContext::new(&record, &program, 6);
        for (schema, minimum) in [
            (json!({"categories":["permanent"],"types_any":["creature"],"up_to":2,"zones":["battlefield"]}), 0),
            (json!({"categories":["permanent"],"types_any":["creature"],"min":1,"max":2,"zones":["battlefield"]}), 1),
        ] {
            assert!(should_lower_target_groups_for_ability(true, &AbilityKind::Spell, &schema, &effects));
            let groups = targets::lower_target_groups(&ctx, &schema).unwrap();
            assert!(matches!(groups.as_slice(), [group] if group.count ==
                (TargetCount::Range { minimum, maximum: 2 })));
        }
        let wrong = json!({"categories":["permanent"],"types_any":["artifact"],"min":1,"max":2,"zones":["battlefield"]});
        assert!(!untap_and_modify_target_schema(&wrong));
    }

    #[test]
    fn selected_player_life_spell_routes_its_complete_any_number_group() {
        use _np_rules_native::game::artifacts::action_targets::TargetCount;
        let schema = json!({
            "categories":["player"], "count_parameter":{
                "parameter":"any_number","schema_version":2,"selection":"up_to"
            },
            "player_relation":"any","zones":["player"]
        });
        let effects = [json!({"op":"life","players":"$targets","delta":6})];
        assert!(should_lower_target_groups_for_ability(true, &AbilityKind::Spell, &schema, &effects));
        let record = base_record("Fixture", "Sorcery", Some("{3}{G}"));
        let program = base_program();
        let ctx = LoweringContext::new(&record, &program, 6);
        let groups = targets::lower_target_groups(&ctx, &schema).unwrap();
        assert!(matches!(groups.as_slice(), [group]
            if group.requirement == TargetRequirement::Player
                && group.count == (TargetCount::AnyNumber { minimum: 0 })));
        let mut wrong = schema;
        wrong["player_relation"] = json!("opponent");
        assert!(!should_lower_target_groups_for_ability(true, &AbilityKind::Spell, &wrong, &effects));
    }

    #[test]
    fn x_destruction_with_token_result_keeps_up_to_x_group() {
        use _np_rules_native::game::artifacts::action_targets::TargetCount;
        let schema = json!({
            "categories": ["permanent"],
            "count_parameter": { "parameter": "x", "schema_version": 1, "selection": "up_to" },
            "types_any": ["artifact", "enchantment"],
            "zones": ["battlefield"],
        });
        let mut effects = [
            json!({
                "op": "destroy_targets",
                "cards": "$targets",
                "announced_target_count": true,
                "maximum_targets": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 },
            }),
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": { "kind": "cast_x_effect_amount", "coefficient": 2, "schema_version": 2 },
            }),
        ];
        assert!(should_lower_target_groups_for_ability(true, &AbilityKind::Spell, &schema, &effects));
        assert!(!should_lower_target_groups_for_ability(false, &AbilityKind::Spell, &schema, &effects));
        let record = base_record("Test source", "Sorcery", Some("{X}{X}{G}"));
        let program = base_program();
        let ctx = LoweringContext::new(&record, &program, 6);
        let groups = targets::lower_target_groups(&ctx, &schema).unwrap();
        assert!(matches!(groups.as_slice(), [group]
            if group.count == (TargetCount::AnnouncedX { minimum: 0, coefficient: 1, up_to: true })));
        effects[1]["quantity"]["coefficient"] = json!(3);
        assert!(!announced_destruction_with_token_result(&schema, &effects));
        effects[1]["quantity"]["coefficient"] = json!(2);
        effects[1]["controller"] = json!("$target.0");
        assert!(!announced_destruction_with_token_result(&schema, &effects));
    }

    #[test]
    fn exact_x_destroy_uses_one_group_and_never_flattens_the_count() {
        use _np_rules_native::game::artifacts::action_targets::TargetCount;
        let record = base_record("Test source", "Creature", Some("{1}{R}"));
        let program = base_program();
        let ability = AbilityIR::default();
        let ctx = LoweringContext::new(&record, &program, 6).for_ability(&ability).unwrap();
        let cost = CostSpec { x_units: 2, ..Default::default() };
        let mut schema = json!({
            "categories":["permanent"],"types_any":["land"],"zones":["battlefield"],
            "count_parameter":{"schema_version":1,"selection":"exact","parameter":"x"}
        });
        let mut effects = [json!({
            "op":"destroy_targets","cards":"$targets","announced_target_count":true,
            "maximum_targets":{"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1}
        })];
        assert!(exact_x_destruction_clause(&schema, &effects));
        let mut pair = vec![effects[0].clone(), json!({
            "op":"draw", "count":effects[0]["maximum_targets"], "player":"$controller"
        })];
        assert!(exact_x_destruction_clause(&schema, &pair));
        pair[1]["count"]["coefficient"] = json!(2);
        assert!(!exact_x_destruction_clause(&schema, &pair));
        let groups = exact_x_destroy_groups(&ctx, &schema, &effects, Some(&cost)).unwrap();
        assert_eq!(groups.len(), 1);
        assert_eq!(groups[0].count, TargetCount::AnnouncedX {
            minimum: 0, coefficient: 1, up_to: false,
        });
        assert!(matches!(&groups[0].requirement, TargetRequirement::Object { predicate }
            if predicate.types_any == [CardType::Land]));
        assert!(exact_x_destroy_groups(&ctx, &schema, &effects, None).is_err());
        use _np_rules_native::game::artifacts::cost::ObjectCost;
        use _np_rules_native::game::artifacts::selected_cost::{SelectedCost, SourceRelation};
        use _np_rules_native::game::artifacts::{CardType, ObjectPredicate};
        use _np_rules_native::game::state::Zone;
        let mut counted = CostSpec { announced_x_objects: true, ..Default::default() };
        assert!(exact_x_destroy_groups(&ctx, &schema, &effects, Some(&counted)).is_err());
        counted.objects.push(ObjectCost::Selected {
            term: SelectedCost::sacrifice(1, SourceRelation::Eligible, Some(ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            })),
        });
        let older = LoweringContext::new(&record, &program, 5).for_ability(&ability).unwrap();
        assert!(exact_x_destroy_groups(&older, &schema, &effects, Some(&counted)).is_err());
        let counted_schema = json!({
            "categories":["permanent"], "types_any":["creature"], "zones":["battlefield"],
            "count_parameter":{"schema_version":1,"selection":"exact","parameter":"x"}
        });
        let paid_groups = exact_x_destroy_groups(&ctx, &counted_schema, &effects, Some(&counted)).unwrap();
        assert_eq!(paid_groups[0].count, groups[0].count);
        effects[0]["maximum_targets"]["coefficient"] = json!(2);
        assert!(exact_x_destroy_groups(&ctx, &schema, &effects, Some(&cost)).is_err());
        effects[0]["maximum_targets"]["coefficient"] = json!(1);
        schema["count_parameter"]["selection"] = json!("up_to");
        assert!(exact_x_destroy_groups(&ctx, &schema, &effects, Some(&cost)).is_err());
    }

    #[test]
    fn distinct_controllers_routes_through_target_groups_on_v6_only() {
        let grasp_of_fate = json!({
            "categories": ["permanent"],
            "controller_relation": "opponent",
            "count_parameter": {
                "parameter": "any_number",
                "schema_version": 2,
                "selection": "up_to"
            },
            "distinct_controllers": true,
            "retain_controller": true,
            "types_none": ["land"],
            "zones": ["battlefield"]
        });
        let run_away_together = json!({
            "categories": ["permanent"],
            "count": 2,
            "distinct_controllers": true,
            "types_any": ["creature"],
            "zones": ["battlefield"]
        });
        let grouped_distinct = json!({
            "groups": [run_away_together.clone()]
        });

        let spell = AbilityKind::Spell;
        let triggered = AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        };
        let stack_activated = AbilityKind::Activated {
            activation: _np_rules_native::game::artifacts::activation::ActivationSpec {
                access: _np_rules_native::game::artifacts::activation::ActivationAccess::BattlefieldController,
                timing: _np_rules_native::game::artifacts::activation::ActivationTiming::Priority,
                cost: _np_rules_native::game::artifacts::activation::ActivationCost {
                    mana: ManaCost {
                        generic: 1,
                        colored: [0; 6],
                    },
                    tap_source: false,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                result: _np_rules_native::game::artifacts::activation::ActivationResult::Stack,
                spend_restriction: None,
                requirements: _np_rules_native::game::artifacts::ActivationRequirements::default(),
            },
        };
        let non_resolving = AbilityKind::UnlimitedHandSize;

        for schema in [&grasp_of_fate, &run_away_together, &grouped_distinct] {
            assert!(should_lower_target_groups(true, &spell, schema));
            assert!(should_lower_target_groups(true, &triggered, schema));
            assert!(should_lower_target_groups(true, &stack_activated, schema));
            assert!(!should_lower_target_groups(true, &non_resolving, schema));
            assert!(!should_lower_target_groups(false, &spell, schema));
            assert!(!should_lower_target_groups(false, &triggered, schema));
        }

        let dummy_card = base_record("Run Away Together", "Instant", Some("{1}{U}"));
        let dummy_prog = base_program();
        let dummy_ability = AbilityIR::default();
        let v6_ctx = LoweringContext::new(&dummy_card, &dummy_prog, 6)
            .for_ability(&dummy_ability)
            .expect("v6 ability context");
        let groups = targets::lower_target_groups(&v6_ctx, &run_away_together)
            .expect("v6 distinct_controllers lowers via target_groups");
        assert_eq!(groups.len(), 1);
        assert!(groups[0].distinct_controllers);

        let v5_ctx = LoweringContext::new(&dummy_card, &dummy_prog, 5)
            .for_ability(&dummy_ability)
            .expect("v5 ability context");
        assert!(
            targets::lower_targets(&v5_ctx, &run_away_together).is_err(),
            "v5 must stay strict for distinct_controllers"
        );
        assert!(
            targets::lower_target_groups(&v5_ctx, &run_away_together).is_err(),
            "v5 lower_target_groups must reject distinct_controllers"
        );

        let up_to_two = json!({
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "types_any": ["creature"],
            "up_to": 2
        });
        let up_to_one = json!({
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "types_any": ["creature"],
            "up_to": 1
        });
        let min_max_range = json!({
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "types_any": ["creature"],
            "min": 1,
            "max": 3
        });
        let any_number_zero = json!({
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "types_any": ["creature"],
            "min": 0,
            "max": 0
        });
        let allocated = json!({
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "types_any": ["creature"],
            "up_to": 3,
            "target_counter_allocation": { "schema_version": 1, "total": 3 }
        });
        let bounce_fx = vec![json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 2
        })];
        let modify_fx = vec![json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "cards": "$targets",
            "maximum_targets": 3,
            "power": 1,
            "toughness": 1,
            "keywords": [],
            "schema_version": 6
        })];
        let counter_fx = vec![json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "cards": "$targets",
            "counter": "+1/+1",
            "amount": 1,
            "maximum_targets": 3
        })];
        let unrelated_fx = vec![json!({
            "op": "destroy_permanent",
            "card": "$target.0"
        })];
        let card_target_fx = vec![json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$target.0",
            "power": 1,
            "toughness": 1,
            "keywords": [],
            "schema_version": 6
        })];

        assert!(should_lower_target_groups_for_ability(
            true,
            &spell,
            &up_to_two,
            &bounce_fx
        ));
        assert!(should_lower_target_groups_for_ability(
            true,
            &triggered,
            &min_max_range,
            &modify_fx
        ));
        assert!(should_lower_target_groups_for_ability(
            true,
            &stack_activated,
            &min_max_range,
            &counter_fx
        ));
        assert!(!should_lower_target_groups_for_ability(
            true,
            &spell,
            &up_to_one,
            &counter_fx
        ));
        let single_modify_fx = vec![json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "cards": "$targets",
            "maximum_targets": 1,
            "power": -1,
            "toughness": -1,
            "keywords": [],
            "schema_version": 6
        })];
        assert!(should_lower_target_groups_for_ability(
            true,
            &triggered,
            &up_to_one,
            &single_modify_fx
        ));
        assert!(should_lower_target_groups_for_ability(
            true,
            &stack_activated,
            &up_to_one,
            &vec![
                json!({
                    "op": "place_counters_on_targets",
                    "source": "$source",
                    "cards": "$targets",
                    "counter": "+1/+1",
                    "amount": 1,
                    "maximum_targets": 1,
                    "schema_version": 2
                }),
                json!({
                    "op": "apply_source_characteristics_until_end_of_turn",
                    "cards": "$targets",
                    "maximum_targets": 1,
                    "power": 0,
                    "toughness": 0,
                    "keywords": ["First Strike"],
                    "schema_version": 6
                })
            ]
        ));
        assert!(should_lower_target_groups_for_ability(
            true,
            &spell,
            &up_to_one,
            &vec![
                single_modify_fx[0].clone(),
                json!({ "op": "amass", "subtype": "Zombie", "amount": 2 })
            ]
        ));
        assert!(!should_lower_target_groups_for_ability(
            false,
            &triggered,
            &up_to_one,
            &single_modify_fx
        ));
        assert!(!should_lower_target_groups_for_ability(
            true,
            &spell,
            &any_number_zero,
            &counter_fx
        ));
        assert!(!should_lower_target_groups_for_ability(
            true,
            &spell,
            &allocated,
            &counter_fx
        ));
        assert!(!should_lower_target_groups_for_ability(
            true,
            &spell,
            &up_to_two,
            &unrelated_fx
        ));
        assert!(!should_lower_target_groups_for_ability(
            true,
            &spell,
            &up_to_two,
            &card_target_fx
        ));
        assert!(!should_lower_target_groups_for_ability(
            false,
            &spell,
            &up_to_two,
            &bounce_fx
        ));
        assert!(!should_lower_target_groups_for_ability(
            true,
            &non_resolving,
            &up_to_two,
            &bounce_fx
        ));

        // Wave 4B Group A + Wave 5A: safe non-target follow-ups
        // (life, draw, search_named_library_or_graveyard, scry, tempt_with_the_ring, create_token).
        let counters_up_to_two = vec![json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "cards": "$targets",
            "counter": "+1/+1",
            "amount": 1,
            "maximum_targets": 2
        })];
        for followup in [
            json!({ "op": "life", "delta": 2, "player": "$controller" }),
            json!({ "op": "draw", "count": 1, "player": "$controller", "private": true }),
            json!({
                "op": "search_named_library_or_graveyard",
                "player": "$controller",
                "search": { "name": "Basri, Devoted Paladin", "optional": true, "schema_version": 1 }
            }),
            json!({ "op": "scry", "count": 1, "player": "$controller" }),
            json!({ "op": "tempt_with_the_ring", "player": "$controller" }),
            json!({ "op": "create_token", "controller": "$controller", "name": "Food Token", "quantity": 1 }),
        ] {
            let mut mixed = counters_up_to_two.clone();
            mixed.push(followup);
            assert!(should_lower_target_groups_for_ability(
                true,
                &spell,
                &up_to_two,
                &mixed
            ));
        }

        // Baral's Expertise `choose_objects` (bounded_hand_cast) remains excluded.
        let mut choose_mixed = counters_up_to_two.clone();
        choose_mixed.push(json!({ "op": "choose_objects", "player": "$controller" }));
        assert!(!should_lower_target_groups_for_ability(
            true,
            &spell,
            &up_to_two,
            &choose_mixed
        ));

        // Court of Garenbrig's conditional followup remains excluded (SplitTwo unsupported at runtime).
        let mut cond_mixed = counters_up_to_two.clone();
        cond_mixed.push(json!({ "op": "apply_if_public_condition", "player": "$controller" }));
        assert!(!should_lower_target_groups_for_ability(
            true,
            &triggered,
            &up_to_two,
            &cond_mixed
        ));

        // Follow-up referencing `$target` fails closed.
        let mut target_ref_mixed = counters_up_to_two;
        target_ref_mixed.push(json!({ "op": "life", "delta": 2, "player": "$target.0" }));
        assert!(!should_lower_target_groups_for_ability(
            true,
            &spell,
            &up_to_two,
            &target_ref_mixed
        ));
    }

    #[test]
    fn lowers_vivid_marsh_stacked_self_tapped_counter_entry_v2() {
        use _np_rules_native::game::artifacts::entry::EntryRule;
        use _np_rules_native::game::artifacts::instruction::CounterKind;

        let card = base_record("Vivid Marsh", "Land", None);
        let program = base_program();
        let header = validate_header(&card, &program, 6).expect("parse header");
        let base_ctx = LoweringContext::new(&card, &program, 6);
        let ability = AbilityIR {
            key: "a1".into(),
            ability_id: "a1".into(),
            event: "zone.change".into(),
            active_zone: "all".into(),
            trust_level: "trusted".into(),
            coverage: vec!["current_ability_fragment_required".into()],
            handlers: vec![json!({
                "handler_id": "replacement.zone.self-tapped-counter-entry.v2",
                "schema_version": 2,
                "event": "zone.change",
                "rule_id": "614.1c",
                "counter_name": "charge",
                "amount": 2,
                "optional": false
            })],
            ..AbilityIR::default()
        };
        let mut aura_enchant = None;
        let mut implicit_spell_cost = None;
        let mut derivatives = Vec::new();
        let outcome = lower_single_ability(
            &base_ctx,
            &ability,
            &header,
            &mut aura_enchant,
            &mut implicit_spell_cost,
            &mut derivatives,
        )
        .expect("vivid marsh lowers cleanly");
        assert!(outcome.ability.is_none());
        assert_eq!(outcome.extra_abilities.len(), 2);
        assert_eq!(outcome.extra_abilities[0].id, "a1:tapped");
        assert_eq!(outcome.extra_abilities[1].id, "a1:counters");
        assert_eq!(
            outcome.extra_abilities[0].kind,
            AbilityKind::Entry {
                rule: EntryRule::Tapped,
            }
        );
        assert_eq!(
            outcome.extra_abilities[1].kind,
            AbilityKind::Entry {
                rule: EntryRule::Counters {
                    counter: CounterKind::Charge,
                    amount: 2,
                },
            }
        );
        assert_ne!(
            EntryRule::Tapped.stacking_axis(),
            EntryRule::Counters {
                counter: CounterKind::Charge,
                amount: 2,
            }
            .stacking_axis()
        );
    }

    #[test]
    fn scheduled_keyword_evidence_requires_the_typed_mill_or_blight_operation() {
        use _np_rules_native::game::artifacts::{ApnapSelection, CounterKind};
        use _np_rules_native::game::artifacts::ApnapAction;
        let ability = |instructions| make_ability(
            "test:scheduled-keyword".into(), AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            }, vec![], instructions, None, vec![], None,
        );
        let exact = ability(vec![
            Operation::Library { instruction: LibraryInstruction::MillEnchantedPlayerByTurnGraveyardArrivals },
            Operation::ChooseCardsApnap { selection: ApnapSelection::controller_blight_one() },
        ]);
        let evidence = collect_lowered_keyword_evidence(&[exact], &[]).unwrap();
        assert!(evidence.has_mill && evidence.has_blight);
        let mut different = ApnapSelection::controller_blight_one();
        different.action = ApnapAction::PlaceCounters { kind: CounterKind::PlusOnePlusOne, amount: 1 };
        let evidence = collect_lowered_keyword_evidence(
            &[ability(vec![Operation::ChooseCardsApnap { selection: different }])], &[],
        ).unwrap();
        assert!(!evidence.has_mill && !evidence.has_blight);
    }

    #[test]
    fn hand_size_adjustment_guard_and_w7m_keyword_closures() {
        use _np_rules_native::game::artifacts::entry::EntryRule;
        use _np_rules_native::game::artifacts::instruction::{CounterKind, OptionalPaymentCost};
        use _np_rules_native::game::artifacts::instruction_path::EffectCondition;
        use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
        use _np_rules_native::game::artifacts::quantity::{AmountExpr, PublicCondition};
        use _np_rules_native::game::artifacts::{HandSizeScope, ManaRetention, RecipientRef};
        use _np_rules_native::game::events::{
            Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming,
        };

        // 1. HandSizeAdjustment is treated as a static descriptor in mod.rs.
        assert!(is_static_descriptor_kind(
            &AbilityKind::HandSizeAdjustment {
                delta: 2,
                player_scope: HandSizeScope::Controller,
            }
        ));
        assert!(is_static_descriptor_kind(&AbilityKind::UnlimitedHandSize));
        assert!(!is_static_descriptor_kind(&AbilityKind::Spell));

        // 2. Entry-rule keyword closures (bloodthirst, sunburst, riot) fail closed without evidence.
        let prog = base_program();
        for (kw, entry_rule) in [
            ("Bloodthirst", EntryRule::Bloodthirst { amount: 2 }),
            (
                "Sunburst",
                EntryRule::Sunburst {
                    counter: CounterKind::PlusOnePlusOne,
                },
            ),
            ("Riot", EntryRule::Riot { amount: 1 }),
        ] {
            let mut rec = base_record("Keyword Test", "Artifact Creature — Construct", Some("{2}"));
            rec.power = Some("2".to_string());
            rec.toughness = Some("2".to_string());
            rec.keywords = vec![kw.to_string()];
            let header = validate_header(&rec, &prog, 6).unwrap();
            let ab = make_ability(
                format!("{ORACLE_ID}:entry:{kw}"),
                AbilityKind::Entry { rule: entry_rule },
                vec![],
                vec![],
                None,
                vec![],
                None,
            );
            assert!(
                finalize_card_definition(
                    &rec,
                    &prog,
                    &header,
                    6,
                    vec![ab],
                    vec![],
                    BTreeSet::new(),
                    BTreeSet::new(),
                    None,
                    None,
                    &[],
                )
                .is_ok(),
                "{kw} should reconcile from EntryRule"
            );
            assert!(
                finalize_card_definition(
                    &rec,
                    &prog,
                    &header,
                    6,
                    vec![],
                    vec![],
                    BTreeSet::new(),
                    BTreeSet::new(),
                    None,
                    None,
                    &[],
                )
                .is_err(),
                "{kw} must fail closed without EntryRule"
            );
        }

        // 3. Instruction-evidence closures (cumulative upkeep, blight, adapt, firebending, level up).
        let cu_op = Operation::CumulativeUpkeep {
            cost_per_counter: ManaCost {
                generic: 1,
                colored: [0; 6],
            },
        };
        let blight_op = Operation::OfferOptionalPayment {
            payer: RecipientRef::Controller,
            cost: OptionalPaymentCost::Blight {
                predicate: ObjectPredicate::default(),
                amount: 1,
            },
            mandatory: false,
            then_body: vec![Operation::Draw { amount: 1 }],
            else_body: vec![],
        };
        let adapt_op = Operation::Conditional {
            condition: EffectCondition::PublicCondition(PublicCondition::SourceCounterAtLeast {
                counter: CounterKind::PlusOnePlusOne,
                minimum: 1,
            }),
            then_body: vec![],
            else_body: vec![Operation::AddSourceCounters {
                kind: CounterKind::PlusOnePlusOne,
                count: 2,
            }],
        };
        let firebending_op = Operation::AddMana {
            color: ManaColor::Red,
            amount: AmountExpr::Fixed(1),
            retain_until: ManaRetention::EndOfCombat,
            spend_restriction: None,
            recipient: None,
        };
        let level_up_op = Operation::AddSourceCounters {
            kind: CounterKind::Level,
            count: 1,
        };
        let triggered_attack = AbilityKind::Triggered {
            event: TriggerEvent::SelfAttacked,
        };
        let activated = AbilityKind::Activated {
            activation: _np_rules_native::game::artifacts::activation::ActivationSpec {
                access: _np_rules_native::game::artifacts::activation::ActivationAccess::BattlefieldController,
                timing: _np_rules_native::game::artifacts::activation::ActivationTiming::Sorcery,
                cost: _np_rules_native::game::artifacts::activation::ActivationCost {
                    mana: ManaCost {
                        generic: 2,
                        colored: [0; 6],
                    },
                    tap_source: false,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                result: _np_rules_native::game::artifacts::activation::ActivationResult::Stack,
                spend_restriction: None,
                requirements: _np_rules_native::game::artifacts::ActivationRequirements::default(),
            },
        };
        for (kw, kind, op) in [
            ("Cumulative upkeep", triggered_attack.clone(), cu_op),
            ("Blight", triggered_attack.clone(), blight_op),
            ("Adapt", activated.clone(), adapt_op),
            ("Firebending", triggered_attack.clone(), firebending_op),
            ("Level up", activated, level_up_op),
        ] {
            let mut rec = base_record("Op Kw Test", "Creature — Human", Some("{R}"));
            rec.power = Some("2".to_string());
            rec.toughness = Some("2".to_string());
            rec.colors = vec!["R".to_string()];
            rec.color_identity = vec!["R".to_string()];
            rec.keywords = vec![kw.to_string()];
            let header = validate_header(&rec, &prog, 6).unwrap();
            let ab = make_ability(
                format!("{ORACLE_ID}:op:{kw}"),
                kind,
                vec![],
                vec![op],
                None,
                vec![],
                None,
            );
            assert!(
                finalize_card_definition(
                    &rec,
                    &prog,
                    &header,
                    6,
                    vec![ab],
                    vec![],
                    BTreeSet::new(),
                    BTreeSet::new(),
                    None,
                    None,
                    &[],
                )
                .is_ok(),
                "{kw} should reconcile from matching lowered op"
            );
            assert!(
                finalize_card_definition(
                    &rec,
                    &prog,
                    &header,
                    6,
                    vec![],
                    vec![],
                    BTreeSet::new(),
                    BTreeSet::new(),
                    None,
                    None,
                    &[],
                )
                .is_err(),
                "{kw} must fail closed without evidence"
            );
        }

        // 4. Spell-form CR 207.2c ability words reconcile when the Spell lowered,
        //    but still reject empty abilities and missing dash labels.
        let mut sm_rec = base_record("Spell Mastery Test", "Instant", Some("{U}"));
        sm_rec.colors = vec!["U".to_string()];
        sm_rec.color_identity = vec!["U".to_string()];
        sm_rec.keywords = vec!["Spell mastery".to_string()];
        sm_rec.oracle_text =
            "Spell mastery \u{2014} If there are two or more instant and sorcery cards in your graveyard, draw a card."
                .to_string();
        let sm_header = validate_header(&sm_rec, &prog, 6).unwrap();
        let sm_spell = make_ability(
            format!("{ORACLE_ID}:spell:1"),
            AbilityKind::Spell,
            vec![],
            vec![Operation::Draw { amount: 1 }],
            None,
            vec![],
            None,
        );
        assert!(
            finalize_card_definition(
                &sm_rec,
                &prog,
                &sm_header,
                6,
                vec![sm_spell],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_ok()
        );
        assert!(
            finalize_card_definition(
                &sm_rec,
                &prog,
                &sm_header,
                6,
                vec![],
                vec![],
                BTreeSet::new(),
                BTreeSet::new(),
                None,
                None,
                &[],
            )
            .is_err()
        );

        // 5. Self-death trigger keyword recording (afterlife + soulshift).
        let self_gy = TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::PutIntoGraveyard,
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate::default(),
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::OneOrMore,
            limit: None,
            intervening: None,
        });
        let afterlife_ir = AbilityIR {
            capability_dependencies: vec!["trigger.keyword.afterlife.fixed".to_string()],
            ..AbilityIR::default()
        };
        let mut pseudo = Vec::new();
        record_self_death_trigger_keywords(
            &afterlife_ir,
            &self_gy,
            &[Operation::Draw { amount: 1 }],
            &mut pseudo,
        );
        assert!(
            pseudo.is_empty(),
            "afterlife requires a token-creation operation"
        );
        let soulshift_ir = AbilityIR {
            capability_dependencies: vec!["trigger.keyword.soulshift.fixed".to_string()],
            ..AbilityIR::default()
        };
        record_self_death_trigger_keywords(
            &soulshift_ir,
            &self_gy,
            &[Operation::Draw { amount: 1 }],
            &mut pseudo,
        );
        assert_eq!(pseudo, vec!["soulshift".to_string()]);
        let mut attack_pseudo = Vec::new();
        record_self_death_trigger_keywords(
            &soulshift_ir,
            &TriggerEvent::SelfAttacked,
            &[Operation::Draw { amount: 1 }],
            &mut attack_pseudo,
        );
        assert!(attack_pseudo.is_empty());
    }

    #[test]
    fn reconcile_persist_undying_keywords_closure_and_fail_closed() {
        use _np_rules_native::game::artifacts::instruction::CounterKind;
        use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
        use _np_rules_native::game::events::{
            Cardinality, InterveningCondition, SourceRoster, SubjectRelation, Subscription, Timing,
            ZoneTiming,
        };

        let prog = base_program();

        for (printed_kw, counter_str, entry_counter, wrong_counter) in [
            (
                "Persist",
                "-1/-1",
                CounterKind::MinusOneMinusOne,
                CounterKind::PlusOnePlusOne,
            ),
            (
                "Undying",
                "+1/+1",
                CounterKind::PlusOnePlusOne,
                CounterKind::MinusOneMinusOne,
            ),
        ] {
            let mut rec = base_record(
                &format!("{printed_kw} Test"),
                "Creature \u{2014} Spirit",
                Some("{1}{G}"),
            );
            rec.colors = vec!["G".to_string()];
            rec.color_identity = vec!["G".to_string()];
            rec.keywords = vec![printed_kw.to_string()];
            rec.power = Some("2".to_string());
            rec.toughness = Some("2".to_string());
            let header = validate_header(&rec, &prog, 6).expect("valid creature header");

            let trigger_event = |counter: &str| AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::PutIntoGraveyard,
                        subject: SubjectRelation::Source,
                        predicate: ObjectPredicate::default(),
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::SourceCounterAbsent {
                        counter: counter.to_string(),
                    }),
                }),
            };

            let valid_ab = make_ability(
                format!("{ORACLE_ID}:trig:1"),
                trigger_event(counter_str),
                vec![],
                vec![Operation::DeathReturnWithCounter { entry_counter }],
                None,
                vec![],
                None,
            );
            assert!(
                finalize_card_definition(
                    &rec,
                    &prog,
                    &header,
                    6,
                    vec![valid_ab],
                    vec![],
                    BTreeSet::new(),
                    BTreeSet::new(),
                    None,
                    None,
                    &[],
                )
                .is_ok(),
                "{printed_kw} should reconcile with matching DeathReturnWithCounter trigger"
            );

            // Fail closed when the trigger ability is absent.
            assert!(
                finalize_card_definition(
                    &rec,
                    &prog,
                    &header,
                    6,
                    vec![],
                    vec![],
                    BTreeSet::new(),
                    BTreeSet::new(),
                    None,
                    None,
                    &[],
                )
                .is_err(),
                "{printed_kw} must fail closed when DeathReturnWithCounter trigger is absent"
            );

            // Fail closed when DeathReturnWithCounter instruction is absent.
            let missing_op_ab = make_ability(
                format!("{ORACLE_ID}:trig:1"),
                trigger_event(counter_str),
                vec![],
                vec![Operation::Draw { amount: 1 }],
                None,
                vec![],
                None,
            );
            assert!(
                finalize_card_definition(
                    &rec,
                    &prog,
                    &header,
                    6,
                    vec![missing_op_ab],
                    vec![],
                    BTreeSet::new(),
                    BTreeSet::new(),
                    None,
                    None,
                    &[],
                )
                .is_err(),
                "{printed_kw} must fail closed without Operation::DeathReturnWithCounter"
            );

            // Fail closed when the entry counter does not match the printed keyword.
            let wrong_counter_ab = make_ability(
                format!("{ORACLE_ID}:trig:1"),
                trigger_event(counter_str),
                vec![],
                vec![Operation::DeathReturnWithCounter {
                    entry_counter: wrong_counter,
                }],
                None,
                vec![],
                None,
            );
            assert!(
                finalize_card_definition(
                    &rec,
                    &prog,
                    &header,
                    6,
                    vec![wrong_counter_ab],
                    vec![],
                    BTreeSet::new(),
                    BTreeSet::new(),
                    None,
                    None,
                    &[],
                )
                .is_err(),
                "{printed_kw} must fail closed when DeathReturnWithCounter counter mismatches"
            );
        }
    }

    #[test]
    fn modal_activated_stack_lowers_on_v6_and_rejects_v5() {
        use _np_rules_native::game::artifacts::activation::{
            ActivationAccess, ActivationCost, ActivationResult, ActivationSpec, ActivationTiming,
            ManaOutput,
        };

        let make_activation = |result: ActivationResult| AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: ManaCost {
                        generic: 1,
                        colored: [0; 6],
                    },
                    tap_source: false,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                result,
                spend_restriction: None,
                requirements: _np_rules_native::game::artifacts::ActivationRequirements::default(),
            },
        };

        let modal_schema = json!({
            "mode_count": 1,
            "modes": {
                "mode_1": {
                    "effects": [{
                        "op": "draw",
                        "player": "$controller",
                        "count": 1,
                        "private": true
                    }],
                    "mechanics": ["cr-121-drawing"]
                },
                "mode_2": {
                    "effects": [{
                        "op": "draw",
                        "player": "$controller",
                        "count": 2,
                        "private": true
                    }],
                    "mechanics": ["cr-121-drawing"]
                }
            }
        });
        let non_modal_schema = json!({
            "zones": ["player"],
            "categories": ["player"],
            "count": 1
        });
        let modal_opt = Some(modal_schema.clone());
        let non_modal_opt = Some(non_modal_schema);

        let stack_activated = make_activation(ActivationResult::Stack);
        let mana_activated = make_activation(ActivationResult::Mana(ManaOutput::ChosenColor));
        let triggered = AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        };
        let non_resolving = AbilityKind::UnlimitedHandSize;

        // Gate: v6 admits empty-modes Triggered and Activated(Stack) only.
        assert!(should_lower_ability_modes(
            true,
            true,
            &stack_activated,
            &modal_opt
        ));
        assert!(should_lower_ability_modes(
            true, true, &triggered, &modal_opt
        ));
        assert!(!should_lower_ability_modes(
            true,
            false,
            &stack_activated,
            &modal_opt
        ));
        assert!(!should_lower_ability_modes(
            true,
            true,
            &stack_activated,
            &non_modal_opt
        ));
        assert!(!should_lower_ability_modes(
            true,
            true,
            &mana_activated,
            &modal_opt
        ));
        assert!(!should_lower_ability_modes(
            true,
            true,
            &non_resolving,
            &modal_opt
        ));
        assert!(!should_lower_ability_modes(
            false,
            true,
            &stack_activated,
            &modal_opt
        ));
        assert!(!should_lower_ability_modes(
            false, true, &triggered, &modal_opt
        ));

        // Branch exclusivity: top-level effects stay rejected; object costs allowed on activated only.
        assert!(validate_modal_ability_branch_exclusivity(false, true, false).is_ok());
        assert!(validate_modal_ability_branch_exclusivity(false, true, true).is_ok());
        assert!(validate_modal_ability_branch_exclusivity(false, false, false).is_err());
        assert!(validate_modal_ability_branch_exclusivity(true, true, false).is_ok());
        assert!(validate_modal_ability_branch_exclusivity(true, true, true).is_err());
        assert!(validate_modal_ability_branch_exclusivity(true, false, false).is_err());

        // V6 lowers modal branches cleanly; mode instructions/targets stay strict.
        let card = base_record("Insidious Fungus", "Creature — Fungus", Some("{G}"));
        let program = base_program();
        let ability = AbilityIR::default();
        let v6_ctx = LoweringContext::new(&card, &program, 6)
            .for_ability(&ability)
            .expect("v6 ability context");
        let mut derivatives = Vec::new();
        let mut extra_abilities = Vec::new();
        let lowered = lower_modes(
            &v6_ctx,
            &modal_schema,
            true,
            &mut derivatives,
            &mut extra_abilities,
        )
        .expect("v6 modal activated stack branches should lower");
        let modes = lowered.modes;
        assert_eq!(lowered.mode_count, None);
        assert_eq!(lowered.min_modes, None);
        assert_eq!(lowered.max_modes, None);
        assert!(!lowered.allow_repeat_modes);
        assert_eq!(modes.len(), 2);
        assert_eq!(modes[0].id, ModeId(0));
        assert_eq!(modes[0].instructions, vec![Operation::Draw { amount: 1 }]);
        assert_eq!(modes[1].id, ModeId(1));
        assert_eq!(modes[1].instructions, vec![Operation::Draw { amount: 2 }]);
        assert!(modes[0].targets.is_empty());
        assert!(modes[1].targets.is_empty());

        let mut bad_branch_schema = modal_schema.clone();
        bad_branch_schema["modes"]["mode_2"]["effects"] = json!([]);
        assert!(
            lower_modes(
                &v6_ctx,
                &bad_branch_schema,
                true,
                &mut derivatives,
                &mut extra_abilities,
            )
            .is_err(),
            "empty mode branch effects must fail closed"
        );

        let mut bad_instruction_schema = modal_schema.clone();
        bad_instruction_schema["modes"]["mode_1"]["effects"][0]["private"] = json!(false);
        assert!(
            lower_modes(
                &v6_ctx,
                &bad_instruction_schema,
                true,
                &mut derivatives,
                &mut extra_abilities,
            )
            .is_err(),
            "invalid mode branch instruction must fail closed"
        );

        let mut bad_target_schema = modal_schema.clone();
        bad_target_schema["modes"]["mode_1"]["extra_bad_target_key"] = json!(true);
        assert!(
            lower_modes(
                &v6_ctx,
                &bad_target_schema,
                true,
                &mut derivatives,
                &mut extra_abilities,
            )
            .is_err(),
            "invalid mode branch target schema must fail closed"
        );

        // V5 stays strict: gate rejects and fallback target lowering rejects the modal schema.
        let v5_ctx = LoweringContext::new(&card, &program, 5)
            .for_ability(&ability)
            .expect("v5 ability context");
        assert!(
            targets::lower_targets(&v5_ctx, &modal_schema).is_err(),
            "v5 fallback lower_targets must reject modal schema"
        );

        // Variable bounds (Black Market Connections 1..=3, Flash Thompson 1..=2)
        // omit exact mode_count so mode_body never sees a conflicting range.
        let mode_branch = json!({
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
            "mechanics": ["cr-121-drawing-a-card"]
        });
        let bmc_schema = json!({
            "mode_count": 1,
            "min_modes": 1,
            "max_modes": 3,
            "modes": {
                "mode_1": mode_branch,
                "mode_2": mode_branch,
                "mode_3": mode_branch
            }
        });
        let bmc = lower_modes(&v6_ctx, &bmc_schema, true, &mut derivatives, &mut extra_abilities)
            .expect("bmc variable modal bounds lower");
        assert_eq!(bmc.mode_count, None);
        assert_eq!(bmc.min_modes, Some(1));
        assert_eq!(bmc.max_modes, Some(3));
        assert!(!bmc.allow_repeat_modes);

        let flash_schema = json!({
            "mode_count": 1,
            "min_modes": 1,
            "max_modes": 2,
            "modes": {
                "mode_1": mode_branch,
                "mode_2": mode_branch
            }
        });
        let flash =
            lower_modes(&v6_ctx, &flash_schema, true, &mut derivatives, &mut extra_abilities)
                .expect("flash variable modal bounds lower");
        assert_eq!(flash.mode_count, None);
        assert_eq!(flash.min_modes, Some(1));
        assert_eq!(flash.max_modes, Some(2));
        assert!(!flash.allow_repeat_modes);

        // Exact mode_count > 1 and repeatable modes preserve exact compatibility.
        let exact_schema = json!({
            "mode_count": 2,
            "modes": {
                "mode_1": mode_branch,
                "mode_2": mode_branch,
                "mode_3": mode_branch
            }
        });
        let exact =
            lower_modes(&v6_ctx, &exact_schema, true, &mut derivatives, &mut extra_abilities)
                .expect("exact multi-mode lowers");
        assert_eq!(exact.mode_count, Some(2));
        assert_eq!(exact.min_modes, None);
        assert_eq!(exact.max_modes, None);
        assert!(!exact.allow_repeat_modes);

        let repeat_schema = json!({
            "mode_count": 3,
            "min_modes": 1,
            "max_modes": 3,
            "allow_repeat_modes": true,
            "modes": {
                "mode_1": mode_branch,
                "mode_2": mode_branch
            }
        });
        let repeat =
            lower_modes(&v6_ctx, &repeat_schema, true, &mut derivatives, &mut extra_abilities)
                .expect("repeatable variable modes lower");
        assert_eq!(repeat.mode_count, None);
        assert_eq!(repeat.min_modes, Some(1));
        assert_eq!(repeat.max_modes, Some(3));
        assert!(repeat.allow_repeat_modes);

        // Conditional cast_mode_limit threads cleanly through lower_modes.
        let commander_schema = json!({
            "mode_count": 1,
            "min_modes": 1,
            "max_modes": 2,
            "cast_mode_limit": {"condition": "controls_commander", "schema_version": 1},
            "modes": {
                "mode_1": mode_branch,
                "mode_2": mode_branch
            }
        });
        let commander =
            lower_modes(&v6_ctx, &commander_schema, true, &mut derivatives, &mut extra_abilities)
                .expect("cast_mode_limit controls_commander lowers");
        assert_eq!(commander.mode_count, None);
        assert_eq!(commander.min_modes, Some(1));
        assert_eq!(commander.max_modes, Some(2));
        assert!(!commander.allow_repeat_modes);
        assert_eq!(
            commander.cast_mode_limit,
            Some(_np_rules_native::game::artifacts::cost::CastModeLimitSpec {
                condition:
                    _np_rules_native::game::artifacts::cost::CastModeLimitCondition::ControlsCommander,
            })
        );
    }

    #[test]
    fn reconcile_power_up_learn_vanishing_double_locked_and_adversarial() {
        use _np_rules_native::game::artifacts::activation_requirements::{
            ActivationRequirements, ActivationUseLimit,
        };
        use _np_rules_native::game::artifacts::entry::EntryRule;
        use _np_rules_native::game::artifacts::instruction::{CounterKind, OptionalPaymentCost};
        use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
        use _np_rules_native::game::artifacts::recipient::RecipientRef;
        use _np_rules_native::game::artifacts::trigger::{PlayerRelation, TriggerEvent};
        use _np_rules_native::game::artifacts::{
            ActivationCost, ActivationResult, ActivationSpec, ActivationTiming, ManaCost,
        };
        use _np_rules_native::game::events::{
            Cardinality, InterveningCondition, SourceRoster, StepPlayer, SubjectRelation,
            Subscription, Timing,
        };
        use _np_rules_native::game::scheduler::Step;

        // --- Power-up positive & negative (missing PowerUpOnce / pre-v6) ---
        let power_up_ab = AbilityDefinition {
            id: "ab1".into(),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 0,
                            colored: [0; 6],
                        },
                        tap_source: false,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        energy_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        selected_cost: None,
                        station: None,
                    },
                    requirements: ActivationRequirements {
                        limit: Some(ActivationUseLimit::PowerUpOnce),
                        ..ActivationRequirements::default()
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                },
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let mut expected = BTreeSet::from(["power-up".to_string()]);
        let mut actual = BTreeSet::new();
        reconcile_power_up_learn_vanishing_keywords(
            6,
            &expected,
            &[],
            &[power_up_ab.clone()],
            &[],
            &mut actual,
        );
        assert!(actual.contains("power-up"));

        actual.clear();
        reconcile_power_up_learn_vanishing_keywords(
            5,
            &expected,
            &[],
            &[power_up_ab],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("power-up"), "power-up requires schema v6+");

        // --- Learn positive & non-Learn rummage negative (Keldon Raider collision) ---
        let learn_op = Operation::OfferOptionalPayment {
            payer: RecipientRef::Controller,
            cost: OptionalPaymentCost::Discard {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Hand],
                    ..ObjectPredicate::default()
                },
                amount: 1,
            },
            then_body: vec![Operation::Draw { amount: 1 }],
            else_body: Vec::new(),
            mandatory: false,
        };
        let learn_ab = AbilityDefinition {
            id: "spell:front".into(),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: vec![learn_op],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let learn_ir = AbilityIR {
            ability_id: "spell:front".into(),
            effects: vec![json!({
                "op": "offer_optional_mana_payment",
                "action": "learn",
                "player": "$controller",
                "rules_scope": "commander",
                "schema_version": 5
            })],
            ..AbilityIR::default()
        };
        let rummage_ir = AbilityIR {
            ability_id: "spell:front".into(),
            effects: vec![json!({
                "op": "offer_optional_mana_payment",
                "payment": { "kind": "discard", "amount": 1 },
                "effects": [{ "op": "draw", "count": 1 }]
            })],
            ..AbilityIR::default()
        };
        expected = BTreeSet::from(["learn".to_string()]);
        actual.clear();
        reconcile_power_up_learn_vanishing_keywords(
            6,
            &expected,
            &[learn_ir],
            &[learn_ab.clone()],
            &[],
            &mut actual,
        );
        assert!(actual.contains("learn"));

        actual.clear();
        reconcile_power_up_learn_vanishing_keywords(
            6,
            &expected,
            &[rummage_ir],
            &[learn_ab],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("learn"), "non-Learn rummage must not reconcile learn");

        // --- Vanishing 3-leg positive & 2-of-3 / split-face negative ---
        let v_entry = AbilityDefinition {
            id: "static:front:n1".into(),
            kind: AbilityKind::Entry {
                rule: EntryRule::Counters {
                    counter: CounterKind::Time,
                    amount: 3,
                },
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let v_upkeep = AbilityDefinition {
            id: "trigger:front:n1".into(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Step {
                        step: Step::Upkeep,
                        player: StepPlayer::Controller(PlayerRelation::Controller),
                        only_first_postcombat_main: false,
                    },
                    cardinality: Cardinality::OneOrMore,
                    limit: None,
                    intervening: Some(InterveningCondition::SourceCounterAtLeast {
                        counter: "time".to_string(),
                        minimum: 1,
                    }),
                }),
            },
            targets: Vec::new(),
            instructions: vec![Operation::RemoveCounters {
                target: None,
                kind: CounterKind::Time,
                count: 1,
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let v_sac = AbilityDefinition {
            id: "trigger:front:n1:last-time-counter".into(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::CounterRemoved {
                        subject: SubjectRelation::Source,
                        predicate: ObjectPredicate::default(),
                        counter: Some("time".to_string()),
                        last_only: true,
                        exile_source: false,
                        owner_only: false,
                    },
                    cardinality: Cardinality::OneOrMore,
                    limit: None,
                    intervening: None,
                }),
            },
            targets: Vec::new(),
            instructions: vec![Operation::SacrificeSource],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        expected = BTreeSet::from(["vanishing".to_string()]);
        actual.clear();
        reconcile_power_up_learn_vanishing_keywords(
            6,
            &expected,
            &[],
            &[v_entry.clone(), v_upkeep.clone(), v_sac.clone()],
            &[],
            &mut actual,
        );
        assert!(actual.contains("vanishing"));

        actual.clear();
        reconcile_power_up_learn_vanishing_keywords(
            6,
            &expected,
            &[],
            &[v_upkeep.clone(), v_sac.clone()],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("vanishing"), "2-of-3 legs (Flesh Duplicate) must not match");

        actual.clear();
        reconcile_power_up_learn_vanishing_keywords(
            6,
            &expected,
            &[],
            &[v_entry, v_upkeep],
            &[v_sac],
            &mut actual,
        );
        assert!(!actual.contains("vanishing"), "legs split across faces must not match");
    }

    #[test]
    fn printed_heading_bindings_table_invariants() {
        let mut pairs = BTreeSet::new();
        let mut oracle_ids = BTreeSet::new();
        for binding in PRINTED_HEADING_BINDINGS {
            assert!(binding.line >= 1, "line must be 1-based for {}", binding.host_key);
            assert!(
                binding.host_key.starts_with(&format!("{}:", binding.oracle_id)),
                "host_key {} must be scoped to oracle_id {}",
                binding.host_key,
                binding.oracle_id
            );
            assert!(
                binding.label.is_ascii() && binding.label == binding.label.to_ascii_lowercase(),
                "label {:?} must be lowercase ASCII",
                binding.label
            );
            assert!(
                pairs.insert((binding.host_key, binding.label)),
                "duplicate (host_key, label): {:?}",
                (binding.host_key, binding.label)
            );
            oracle_ids.insert(binding.oracle_id);
        }
        assert_eq!(PRINTED_HEADING_BINDINGS.len(), 114);
        assert_eq!(pairs.len(), 114);
        assert_eq!(oracle_ids.len(), 104);
    }

    #[test]
    fn reconcile_printed_heading_keywords_positive_and_fail_closed() {
        use _np_rules_native::game::artifacts::action_targets::{
            AffectedSpellController, CastCostModifier,
        };
        use _np_rules_native::game::artifacts::activation::{
            ActivationCost, ActivationResult, ActivationSpec, ActivationTiming,
        };
        use _np_rules_native::game::artifacts::activation_requirements::ActivationRequirements;
        use _np_rules_native::game::artifacts::continuous::{
            ContinuousModifier, QualifiedContinuousModifier, RecipientBinding,
        };
        use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
        use _np_rules_native::game::layers::Modifier;

        let make_src = |key: &str, ability_id: &str, face_id: Option<&str>, line: u32, template_id: &str| {
            AbilityIR {
                key: key.to_string(),
                ability_id: ability_id.to_string(),
                face_id: face_id.map(str::to_string),
                provenance: json!({
                    "template_id": template_id,
                    "source_span": { "line": line }
                }),
                ..AbilityIR::default()
            }
        };
        let make_program = |abilities: Vec<AbilityIR>| {
            let mut program = base_program();
            program.faces = vec![FaceIR {
                face_id: "front".to_string(),
                ..FaceIR::default()
            }];
            program.abilities = abilities;
            program
        };
        let make_card = |oracle_id: &str, oracle_text: &str| {
            let mut card = base_record("Test Card", "Creature — Test", Some("{1}"));
            card.oracle_id = oracle_id.to_string();
            card.oracle_text = oracle_text.to_string();
            card
        };
        let make_def = |id: &str, kind: AbilityKind, instructions: Vec<Operation>| AbilityDefinition {
            id: id.into(),
            kind,
            targets: Vec::new(),
            instructions,
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let activated_kind = || AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: ManaCost {
                        generic: 0,
                        colored: [0; 6],
                    },
                    tap_source: false,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    energy_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    selected_cost: None,
                    station: None,
                },
                requirements: ActivationRequirements::default(),
                result: ActivationResult::Stack,
                spend_restriction: None,
            },
        };
        let qualified_kind = || AbilityKind::QualifiedContinuous {
            modifier: QualifiedContinuousModifier {
                base: ContinuousModifier {
                    recipients: RecipientBinding::Battlefield {
                        predicate: ObjectPredicate::default(),
                    },
                    modifier: Modifier {
                        granted_abilities: Vec::new(),
                        power: 0,
                        toughness: 0,
                        keywords: Vec::new(),
                        remove_keywords: Vec::new(),
                        protection: Vec::new(),
                    },
                },
                condition: None,
                quantity: None,
                exclude_recipient_from_quantity: false,
                recipient_quantity: None,
                protection: Vec::new(),
                declaration_rules: Vec::new(),
                form: None,
                form_changes: Vec::new(),
                hexproof_from: Vec::new(),
                hexproof_from_qualities: Vec::new(),
                granted_abilities: Vec::new(),
                all_creature_types: false,
                leveler_bands: None,
                station_symbols: None,
                control_change: None,
            },
        };
        let cast_cost_kind = || AbilityKind::CastCost {
            modifier: CastCostModifier {
                rule: None,
                predicate: ObjectPredicate::default(),
                generic_reduction: 1,
                generic_increase: 0,
                affected_controller: AffectedSpellController::SourceController,
                quantity: None,
                applies_to_self: false,
                condition: None,
                target_condition: None,
            },
        };

        // 1. Trigger positive + negative witnesses (Jumbo Cactuar & Screamer-Killer).
        let jumbo_oid = "e0bdfbb4-3060-4492-bd9b-0c47e719400a";
        let jumbo_key = "e0bdfbb4-3060-4492-bd9b-0c47e719400a:trigger:front:n1";
        let jumbo_text = "10,000 Needles — Whenever this creature attacks, it gets +9999/+0 until end of turn.";
        let jumbo_card = make_card(jumbo_oid, jumbo_text);
        let jumbo_src = make_src(jumbo_key, "trigger:front:n1", Some("front"), 1, "fixed-typed-effect-source-attacks-trigger-v1");
        let jumbo_def = make_def(jumbo_key, AbilityKind::Triggered { event: TriggerEvent::SelfAttacked }, Vec::new());
        let jumbo_expected = BTreeSet::from(["10,000 needles".to_string()]);
        let mut actual = BTreeSet::new();
        reconcile_printed_heading_keywords(
            &jumbo_card,
            &make_program(vec![jumbo_src.clone()]),
            "front",
            &jumbo_expected,
            &[jumbo_def.clone()],
            &[],
            &mut actual,
        );
        assert!(actual.contains("10,000 needles"));

        // Bare ability_id (wrong src.key) must fail closed.
        actual.clear();
        let bare_src = make_src("trigger:front:n1", "trigger:front:n1", Some("front"), 1, "fixed-typed-effect-source-attacks-trigger-v1");
        let bare_def = make_def("trigger:front:n1", AbilityKind::Triggered { event: TriggerEvent::SelfAttacked }, Vec::new());
        reconcile_printed_heading_keywords(
            &jumbo_card,
            &make_program(vec![bare_src]),
            "front",
            &jumbo_expected,
            &[bare_def],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("10,000 needles"));

        // Missing lowered host ability must fail closed.
        actual.clear();
        reconcile_printed_heading_keywords(
            &jumbo_card,
            &make_program(vec![jumbo_src.clone()]),
            "front",
            &jumbo_expected,
            &[],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("10,000 needles"));

        // Wrong source line, wrong face, wrong kind, and duplicate src.key must fail closed.
        actual.clear();
        let wrong_line = make_src(jumbo_key, "trigger:front:n1", Some("front"), 2, "fixed-typed-effect-source-attacks-trigger-v1");
        reconcile_printed_heading_keywords(
            &jumbo_card,
            &make_program(vec![wrong_line]),
            "front",
            &jumbo_expected,
            &[jumbo_def.clone()],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("10,000 needles"));

        actual.clear();
        let wrong_face = make_src(jumbo_key, "trigger:front:n1", Some("back"), 1, "fixed-typed-effect-source-attacks-trigger-v1");
        reconcile_printed_heading_keywords(
            &jumbo_card,
            &make_program(vec![wrong_face]),
            "front",
            &jumbo_expected,
            &[jumbo_def.clone()],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("10,000 needles"));

        actual.clear();
        let wrong_kind_def = make_def(jumbo_key, activated_kind(), Vec::new());
        reconcile_printed_heading_keywords(
            &jumbo_card,
            &make_program(vec![jumbo_src.clone()]),
            "front",
            &jumbo_expected,
            &[wrong_kind_def],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("10,000 needles"));

        actual.clear();
        reconcile_printed_heading_keywords(
            &jumbo_card,
            &make_program(vec![jumbo_src.clone(), jumbo_src.clone()]),
            "front",
            &jumbo_expected,
            &[jumbo_def],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("10,000 needles"));

        // Delimiter & body strictness (internal hyphen MUST pass; ASCII dash/en-dash/empty MUST fail).
        assert!(printed_heading_line_matches("Bio-Plasmic Scream — Whenever you cast a spell.", 1, "bio-plasmic scream", false));
        assert!(!printed_heading_line_matches("10,000 Needles - Whenever this creature attacks.", 1, "10,000 needles", false));
        assert!(!printed_heading_line_matches("10,000 Needles \u{2013} Whenever this creature attacks.", 1, "10,000 needles", false));
        assert!(!printed_heading_line_matches("10,000 Needles—Whenever this creature attacks.", 1, "10,000 needles", false));
        assert!(!printed_heading_line_matches("10,000 Needles —   ", 1, "10,000 needles", false));
        assert!(!printed_heading_line_matches("\"10,000 Needles — Whenever this creature attacks.\"", 1, "10,000 needles", false));

        // 2. Static positive + sibling trap (Vexilus Praetor).
        let vex_oid = "e3a65df1-ba3a-4635-a321-8cab9a1f0740";
        let vex_key = "e3a65df1-ba3a-4635-a321-8cab9a1f0740:static:front:n3";
        let vex_card = make_card(vex_oid, "Flash\nVigilance\nAegis of the Emperor — Commanders you control have protection from everything.");
        let vex_src = make_src(vex_key, "static:front:n3", Some("front"), 3, "continuous-fixed-query-keyword-grant-v2");
        let vex_def = make_def(vex_key, qualified_kind(), Vec::new());
        let vex_expected = BTreeSet::from(["aegis of the emperor".to_string()]);
        actual.clear();
        reconcile_printed_heading_keywords(
            &vex_card,
            &make_program(vec![vex_src.clone()]),
            "front",
            &vex_expected,
            &[vex_def],
            &[],
            &mut actual,
        );
        assert!(actual.contains("aegis of the emperor"));

        actual.clear();
        let sib_def = make_def("e3a65df1-ba3a-4635-a321-8cab9a1f0740:static:front:n2", qualified_kind(), Vec::new());
        reconcile_printed_heading_keywords(
            &vex_card,
            &make_program(vec![vex_src]),
            "front",
            &vex_expected,
            &[sib_def],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("aegis of the emperor"));

        // 3. Equip flavor-word positive + missing sibling / missing equip / bad body negatives (Dragoon's Lance).
        let drag_oid = "a66c35fc-d5db-4cfd-9b85-d70b001d83d3";
        let drag_host = "a66c35fc-d5db-4cfd-9b85-d70b001d83d3:static:front:n4";
        let drag_cat = "a66c35fc-d5db-4cfd-9b85-d70b001d83d3:catalog:front:ability:ab4";
        let drag_card = make_card(drag_oid, "Job select\nEquipped gets +2/+0\nDuring your turn\nGae Bolg — Equip {4}");
        let drag_src = make_src(drag_host, "static:front:n4", Some("front"), 4, "printed-keyword-list-v1");
        let drag_cat_src = make_src(drag_cat, "catalog:front:ability:ab4", Some("front"), 0, "activated-ability-catalog-v1");
        let drag_cat_def = make_def(drag_cat, activated_kind(), vec![Operation::AttachSource { target: 0 }]);
        let drag_expected = BTreeSet::from(["gae bolg".to_string(), "equip".to_string()]);
        actual = BTreeSet::from(["equip".to_string()]);
        reconcile_printed_heading_keywords(
            &drag_card,
            &make_program(vec![drag_src.clone(), drag_cat_src.clone()]),
            "front",
            &drag_expected,
            &[drag_cat_def.clone()],
            &[],
            &mut actual,
        );
        assert!(actual.contains("gae bolg"));

        // Missing sibling catalog activation fails closed.
        actual = BTreeSet::from(["equip".to_string()]);
        reconcile_printed_heading_keywords(
            &drag_card,
            &make_program(vec![drag_src.clone()]),
            "front",
            &drag_expected,
            &[],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("gae bolg"));

        // Missing AttachSource op fails closed.
        actual = BTreeSet::from(["equip".to_string()]);
        let drag_bad_cat = make_def(drag_cat, activated_kind(), Vec::new());
        reconcile_printed_heading_keywords(
            &drag_card,
            &make_program(vec![drag_src.clone(), drag_cat_src.clone()]),
            "front",
            &drag_expected,
            &[drag_bad_cat],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("gae bolg"));

        // Missing compiled "equip" pseudo-keyword fails closed.
        actual.clear();
        reconcile_printed_heading_keywords(
            &drag_card,
            &make_program(vec![drag_src, drag_cat_src]),
            "front",
            &drag_expected,
            &[drag_cat_def],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("gae bolg"));
        assert!(!printed_heading_line_matches("Gae Bolg — Draw a card.", 1, "gae bolg", true));

        // 4. Activation positive (Chronomancer + internal-hyphen Flatman) + negative.
        let chron_oid = "9833e3bd-6e7f-41b7-bf7e-ffb74ff17844";
        let chron_key = "9833e3bd-6e7f-41b7-bf7e-ffb74ff17844:ability:ab2";
        let chron_card = make_card(chron_oid, "Flying\nAtomic Transmutation — {1}, {T}, Sacrifice another artifact: Draw a card.");
        let chron_src = make_src(chron_key, "ability:ab2", Some("front"), 2, "draw-controller-v1");
        let chron_def = make_def(chron_key, activated_kind(), Vec::new());
        let chron_expected = BTreeSet::from(["atomic transmutation".to_string()]);
        actual.clear();
        reconcile_printed_heading_keywords(
            &chron_card,
            &make_program(vec![chron_src.clone()]),
            "front",
            &chron_expected,
            &[chron_def],
            &[],
            &mut actual,
        );
        assert!(actual.contains("atomic transmutation"));

        actual.clear();
        reconcile_printed_heading_keywords(
            &chron_card,
            &make_program(vec![chron_src]),
            "front",
            &chron_expected,
            &[],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("atomic transmutation"));

        let flat_oid = "3a7e3423-4df3-4e10-9861-ac2f403bc49d";
        let flat_key = "3a7e3423-4df3-4e10-9861-ac2f403bc49d:ability:ab1";
        let flat_card = make_card(flat_oid, "Origami-Fu — {2}{G}: Switch base power and toughness.");
        let flat_src = make_src(flat_key, "ability:ab1", Some("front"), 1, "fixed-power-toughness-switch-v1");
        let flat_def = make_def(flat_key, activated_kind(), Vec::new());
        actual.clear();
        reconcile_printed_heading_keywords(
            &flat_card,
            &make_program(vec![flat_src]),
            "front",
            &BTreeSet::from(["origami-fu".to_string()]),
            &[flat_def],
            &[],
            &mut actual,
        );
        assert!(actual.contains("origami-fu"));

        // 5. Compound positive & partial-deletion negative (Magnus the Red).
        let mag_oid = "86c9b01e-18a2-4616-8e04-5343f97d2efe";
        let mag_n2 = "86c9b01e-18a2-4616-8e04-5343f97d2efe:static:front:n2";
        let mag_n3 = "86c9b01e-18a2-4616-8e04-5343f97d2efe:trigger:front:n3";
        let mag_card = make_card(
            mag_oid,
            "Flying\nUnearthly Power — Instant and sorcery spells you cast cost {1} less.\nBlade of Magnus — Whenever Magnus deals combat damage to a player, create a token.",
        );
        let mag_s2 = make_src(mag_n2, "static:front:n2", Some("front"), 2, "public-fixed-spell-cost-modifier-v1");
        let mag_s3 = make_src(mag_n3, "trigger:front:n3", Some("front"), 3, "fixed-typed-effect-source-combat-damage-player-trigger-v1");
        let mag_d2 = make_def(mag_n2, cast_cost_kind(), Vec::new());
        let mag_d3 = make_def(mag_n3, AbilityKind::Triggered { event: TriggerEvent::SelfAttacked }, Vec::new());
        let mag_expected = BTreeSet::from(["unearthly power".to_string(), "blade of magnus".to_string()]);
        actual.clear();
        reconcile_printed_heading_keywords(
            &mag_card,
            &make_program(vec![mag_s2.clone(), mag_s3.clone()]),
            "front",
            &mag_expected,
            &[mag_d2, mag_d3.clone()],
            &[],
            &mut actual,
        );
        assert!(actual.contains("unearthly power") && actual.contains("blade of magnus"));

        // Deleting static:front:n2 leaves only blade of magnus.
        actual.clear();
        reconcile_printed_heading_keywords(
            &mag_card,
            &make_program(vec![mag_s2, mag_s3]),
            "front",
            &mag_expected,
            &[mag_d3],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("unearthly power") && actual.contains("blade of magnus"));

        // 6. Compound dual-host positive & negatives (Toxicrene).
        let tox_oid = "fbfe98f0-110b-4d4b-9240-2767b08acf68";
        let tox_outer = "fbfe98f0-110b-4d4b-9240-2767b08acf68:static:front:n2";
        let tox_inner = "fbfe98f0-110b-4d4b-9240-2767b08acf68:ability:granted:front:n2:quote:1";
        let tox_card = make_card(
            tox_oid,
            "Deathtouch, reach\nHypertoxic Miasma — All lands have \"{T}: Add one mana of any color\" and lose all other abilities.",
        );
        let tox_s_outer = make_src(tox_outer, "static:front:n2", Some("front"), 2, "continuous-composite-typed-grant-v1");
        let tox_s_inner = make_src(tox_inner, "ability:granted:front:n2:quote:1", Some("front"), 2, "activated-mana-fixed-output-v1");
        let tox_d_outer = make_def(tox_outer, qualified_kind(), Vec::new());
        let tox_d_inner = make_def(tox_inner, activated_kind(), Vec::new());
        let tox_expected = BTreeSet::from(["hypertoxic miasma".to_string()]);
        actual.clear();
        reconcile_printed_heading_keywords(
            &tox_card,
            &make_program(vec![tox_s_outer.clone(), tox_s_inner.clone()]),
            "front",
            &tox_expected,
            &[tox_d_outer.clone(), tox_d_inner.clone()],
            &[],
            &mut actual,
        );
        assert!(actual.contains("hypertoxic miasma"));

        // Quoted companion alone must fail closed.
        actual.clear();
        reconcile_printed_heading_keywords(
            &tox_card,
            &make_program(vec![tox_s_outer.clone(), tox_s_inner.clone()]),
            "front",
            &tox_expected,
            &[tox_d_inner],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("hypertoxic miasma"));

        // Outer static alone without companion must fail closed.
        actual.clear();
        reconcile_printed_heading_keywords(
            &tox_card,
            &make_program(vec![tox_s_outer, tox_s_inner]),
            "front",
            &tox_expected,
            &[tox_d_outer],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("hypertoxic miasma"));
    }

    #[test]
    fn reconcile_reinforce_and_provoke_double_locked_and_adversarial() {
        use _np_rules_native::game::artifacts::activation::{
            ActivationCost, ActivationResult, ActivationSpec, ActivationTiming,
        };
        use _np_rules_native::game::artifacts::activation_requirements::ActivationRequirements;
        use _np_rules_native::game::artifacts::instruction::CounterKind;
        use _np_rules_native::game::artifacts::recipient::{OptionalControlled, RecipientRef};

        let make_card = |oracle_id: &str| {
            let mut card = base_record("Test Card", "Creature — Test", Some("{1}"));
            card.oracle_id = oracle_id.to_string();
            card
        };
        let make_program = |oracle_id: &str, abilities: Vec<AbilityIR>| {
            let mut program = base_program();
            program.oracle_id = oracle_id.to_string();
            program.faces = vec![FaceIR {
                face_id: "front".to_string(),
                ..FaceIR::default()
            }];
            program.abilities = abilities;
            program
        };
        let make_def =
            |id: &str, kind: AbilityKind, targets: Vec<TargetRequirement>, instructions: Vec<Operation>| {
                AbilityDefinition {
                    id: id.into(),
                    kind,
                    targets,
                    instructions,
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                }
            };

        // --- Provoke ---
        let p_oid = "48c1c84c-f690-42ce-9c5a-dd09b1e4197c";
        let p_key = format!("{p_oid}:trigger:front:n1");
        let p_card = make_card(p_oid);
        let p_src = AbilityIR {
            key: p_key.clone(),
            ability_id: "trigger:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "creature.attacks".to_string(),
            active_zone: "battlefield".to_string(),
            capability_dependencies: vec![
                "trigger.keyword.provoke.fixed".to_string(),
                "combat.block.requirement_this_combat".to_string(),
                "permanent.untap.effect".to_string(),
                "effect.choice.optional_fixed".to_string(),
            ],
            effects: vec![json!({
                "op": "offer_optional_effect",
                "player": "$controller",
                "effects": [{
                    "op": "require_blocking_this_combat",
                    "attacker": "$source.zone_object",
                    "blocker": "$target.0",
                    "untap_blocker": true,
                }]
            })],
            ..AbilityIR::default()
        };
        let p_host = make_def(
            &p_key,
            AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
            },
            vec![TargetRequirement::Creature],
            vec![Operation::OptionalControlled {
                optional: OptionalControlled {
                    actor: RecipientRef::Controller,
                    body: vec![Operation::RequireBlockingThisCombat {
                        blocker: 0,
                        untap_blocker: true,
                    }],
                },
            }],
        );
        let p_expected = BTreeSet::from(["provoke".to_string()]);
        let mut actual = BTreeSet::new();
        reconcile_reinforce_and_provoke_keywords(
            &p_card,
            &make_program(p_oid, vec![p_src.clone()]),
            "front",
            &p_expected,
            &[p_host.clone()],
            &[],
            &mut actual,
        );
        assert!(actual.contains("provoke"));

        // Plain untap trigger (no RequireBlockingThisCombat) fails closed.
        let mut p_untap_only = p_host.clone();
        p_untap_only.instructions = vec![Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::Controller,
                body: vec![Operation::UntapTarget { target: 0 }],
            },
        }];
        actual.clear();
        reconcile_reinforce_and_provoke_keywords(
            &p_card,
            &make_program(p_oid, vec![p_src.clone()]),
            "front",
            &p_expected,
            &[p_untap_only],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("provoke"));

        // untap_blocker: false and non-optional RequireBlockingThisCombat fail closed.
        let mut p_no_untap = p_host.clone();
        p_no_untap.instructions = vec![Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::Controller,
                body: vec![Operation::RequireBlockingThisCombat {
                    blocker: 0,
                    untap_blocker: false,
                }],
            },
        }];
        let mut p_mandatory = p_host.clone();
        p_mandatory.instructions = vec![Operation::RequireBlockingThisCombat {
            blocker: 0,
            untap_blocker: true,
        }];
        for bad_host in [p_no_untap, p_mandatory] {
            actual.clear();
            reconcile_reinforce_and_provoke_keywords(
                &p_card,
                &make_program(p_oid, vec![p_src.clone()]),
                "front",
                &p_expected,
                &[bad_host],
                &[],
                &mut actual,
            );
            assert!(!actual.contains("provoke"));
        }

        // Duplicate src.key, wrong src.key, and wrong face fail closed.
        let mut p_bad_key = p_src.clone();
        p_bad_key.key = format!("{p_oid}:other:front:n1");
        actual.clear();
        reconcile_reinforce_and_provoke_keywords(
            &p_card,
            &make_program(p_oid, vec![p_src.clone(), p_src.clone()]),
            "front",
            &p_expected,
            &[p_host.clone()],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("provoke"));
        actual.clear();
        reconcile_reinforce_and_provoke_keywords(
            &p_card,
            &make_program(p_oid, vec![p_bad_key]),
            "front",
            &p_expected,
            &[p_host.clone()],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("provoke"));
        actual.clear();
        reconcile_reinforce_and_provoke_keywords(
            &p_card,
            &make_program(p_oid, vec![p_src]),
            "front",
            &p_expected,
            &[],
            &[p_host],
            &mut actual,
        );
        assert!(!actual.contains("provoke"));

        // --- Reinforce ---
        let r_oid = "04120095-74a5-4284-bfba-aeb0b509dc84";
        let r_key = format!("{r_oid}:ability:ab2");
        let r_card = make_card(r_oid);
        let r_src = AbilityIR {
            key: r_key.clone(),
            ability_id: "ability:ab2".to_string(),
            face_id: Some("front".to_string()),
            event: "activate".to_string(),
            active_zone: "hand".to_string(),
            capability_dependencies: vec!["activation.counter_keyword.fixed".to_string()],
            cost_schema: Some(json!({ "discard_source": true })),
            handlers: vec![json!({
                "handler_id": "ability.activated.fixed-counter-keyword.v1",
                "schema_version": 1,
                "event": "activate",
                "ability": {
                    "mechanic": "reinforce",
                    "amount": 2,
                }
            })],
            effects: vec![json!({
                "op": "place_counters",
                "counter": "+1/+1",
                "amount": 2,
                "card": "$target.0",
                "source": "$source",
            })],
            ..AbilityIR::default()
        };
        let r_kind = |access: ActivationAccess, discard_source: bool| AbilityKind::Activated {
            activation: ActivationSpec {
                access,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: ManaCost {
                        generic: 1,
                        colored: [0; 6],
                    },
                    tap_source: false,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source,
                    life_payment: 0,
                    energy_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    selected_cost: None,
                    station: None,
                },
                requirements: ActivationRequirements::default(),
                result: ActivationResult::Stack,
                spend_restriction: None,
            },
        };
        let r_host = make_def(
            &r_key,
            r_kind(ActivationAccess::HandOwner, true),
            vec![TargetRequirement::Creature],
            vec![Operation::AddCounters {
                target: 0,
                kind: CounterKind::PlusOnePlusOne,
                count: 2,
            }],
        );
        let r_expected = BTreeSet::from(["reinforce".to_string()]);
        actual.clear();
        reconcile_reinforce_and_provoke_keywords(
            &r_card,
            &make_program(r_oid, vec![r_src.clone()]),
            "front",
            &r_expected,
            &[r_host.clone()],
            &[],
            &mut actual,
        );
        assert!(actual.contains("reinforce"));

        // Missing discard_source or CyclingHand access fails closed.
        let r_no_discard = make_def(
            &r_key,
            r_kind(ActivationAccess::HandOwner, false),
            vec![TargetRequirement::Creature],
            r_host.instructions.clone(),
        );
        let r_cycling = make_def(
            &r_key,
            r_kind(ActivationAccess::CyclingHand, true),
            vec![TargetRequirement::Creature],
            r_host.instructions.clone(),
        );
        let r_wrong_count = make_def(
            &r_key,
            r_kind(ActivationAccess::HandOwner, true),
            vec![TargetRequirement::Creature],
            vec![Operation::AddCounters {
                target: 0,
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            }],
        );
        for bad_host in [r_no_discard, r_cycling, r_wrong_count] {
            actual.clear();
            reconcile_reinforce_and_provoke_keywords(
                &r_card,
                &make_program(r_oid, vec![r_src.clone()]),
                "front",
                &r_expected,
                &[bad_host],
                &[],
                &mut actual,
            );
            assert!(!actual.contains("reinforce"));
        }

        // Source cost_schema discard_source: false, duplicate src.key, wrong face fail closed.
        let mut r_src_no_discard = r_src.clone();
        r_src_no_discard.cost_schema = Some(json!({ "discard_source": false }));
        actual.clear();
        reconcile_reinforce_and_provoke_keywords(
            &r_card,
            &make_program(r_oid, vec![r_src_no_discard]),
            "front",
            &r_expected,
            &[r_host.clone()],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("reinforce"));
        actual.clear();
        reconcile_reinforce_and_provoke_keywords(
            &r_card,
            &make_program(r_oid, vec![r_src.clone(), r_src.clone()]),
            "front",
            &r_expected,
            &[r_host.clone()],
            &[],
            &mut actual,
        );
        assert!(!actual.contains("reinforce"));
        actual.clear();
        reconcile_reinforce_and_provoke_keywords(
            &r_card,
            &make_program(r_oid, vec![r_src]),
            "front",
            &r_expected,
            &[],
            &[r_host],
            &mut actual,
        );
        assert!(!actual.contains("reinforce"));
    }

    #[test]
    fn modal_heading_bindings_match_audited_counts() {
        assert_eq!(MODAL_HEADING_BINDINGS.len(), 17);
        let mut oracle_ids = BTreeSet::new();
        let mut host_keys = BTreeSet::new();
        let mut labels = BTreeSet::new();
        let mut spell_count = 0usize;
        let mut trigger_count = 0usize;
        let mut total_bullets = 0usize;
        let mut bound_labels = 0usize;
        for binding in MODAL_HEADING_BINDINGS {
            assert!(oracle_ids.insert(binding.oracle_id));
            assert!(host_keys.insert(binding.host_key));
            assert!(binding.host_key.starts_with(&format!("{}:", binding.oracle_id)));
            assert_eq!(binding.face, "front");
            assert!(binding.header_line >= 1);
            assert!(binding.min_modes >= 1 && binding.min_modes <= binding.max_modes);
            assert!(!binding.allow_repeat_modes);
            match binding.host_kind {
                ModalHostKind::Spell => spell_count += 1,
                ModalHostKind::Triggered => trigger_count += 1,
            }
            for (idx, bullet) in binding.bullets.iter().enumerate() {
                total_bullets += 1;
                assert_eq!(bullet.ordinal, (idx as u16) + 1);
                assert_eq!(bullet.line, binding.header_line + (idx as u32) + 1);
                if bullet.bind_keyword {
                    bound_labels += 1;
                    assert!(labels.insert(bullet.label));
                }
            }
        }
        assert_eq!(spell_count, 13);
        assert_eq!(trigger_count, 4);
        assert_eq!(total_bullets, 38);
        assert_eq!(bound_labels, 37);
        // T'Pring, Never Parted remains held out; excluded packets stay out.
        for excluded in [
            "29775eb6-f658-4839-a434-2fa063069f1c", // T'Pring, Never Parted
            "ddbe0d17-5cac-417c-afc0-e4aebae83205", // Restoration Magic (tiered)
            "c87db803-3490-41bc-af7a-78f99bcd77c8", // Fire Magic (tiered)
            "623c1873-cd83-4a5f-b391-fd0d2bb89061", // Thunder Magic (tiered)
            "867b3923-692c-4444-a071-518a290e43d8", // Typhoid Mary, Fractured (random)
            "06f11ff8-cc99-411d-b00b-464ba4b7b87d", // Summon: Magus Sisters (random)
            "c7bdbf7a-8054-4e91-bb32-84f47e98553c", // Kimoyo Beads (no-mode)
        ] {
            assert!(!oracle_ids.contains(excluded));
        }
    }

    #[test]
    fn reconcile_modal_heading_keywords_positive_and_fail_closed() {
        let make_card = |oracle_id: &str, oracle_text: &str| {
            let mut card = base_record("Modal Test", "Sorcery", Some("{1}"));
            card.oracle_id = oracle_id.to_string();
            card.oracle_text = oracle_text.to_string();
            card
        };
        let make_program = |oracle_id: &str, abilities: Vec<AbilityIR>| {
            let mut program = base_program();
            program.oracle_id = oracle_id.to_string();
            program.faces = vec![FaceIR {
                face_id: "front".to_string(),
                ..FaceIR::default()
            }];
            program.abilities = abilities;
            program
        };
        let make_mode_schema = |count: usize, min_modes: Option<u16>, max_modes: Option<u16>, allow_repeat: Option<bool>| {
            let mut modes = serde_json::Map::new();
            for ord in 1..=count {
                modes.insert(
                    format!("mode_{ord}"),
                    json!({ "effects": [{ "op": "life", "delta": 1 }], "mechanics": ["cr-119-life"] }),
                );
            }
            let mut schema = serde_json::Map::new();
            schema.insert("mode_count".to_string(), json!(1));
            if let Some(min) = min_modes {
                schema.insert("min_modes".to_string(), json!(min));
            }
            if let Some(max) = max_modes {
                schema.insert("max_modes".to_string(), json!(max));
            }
            if let Some(rep) = allow_repeat {
                schema.insert("allow_repeat_modes".to_string(), json!(rep));
            }
            schema.insert("modes".to_string(), Value::Object(modes));
            Value::Object(schema)
        };
        let make_src = |oracle_id: &str, ability_id: &str, face_id: &str, line: u32, schema: Value| {
            AbilityIR {
                key: format!("{oracle_id}:{ability_id}"),
                ability_id: ability_id.to_string(),
                face_id: Some(face_id.to_string()),
                target_schema: Some(schema),
                provenance: json!({ "source_span": { "line": line } }),
                ..AbilityIR::default()
            }
        };
        let make_modes = |count: usize| -> Vec<ModeDefinition> {
            (0..count)
                .map(|i| ModeDefinition {
                    id: ModeId(i as u16),
                    targets: Vec::new(),
                    instructions: vec![Operation::SacrificeSource],
                    target_groups: Vec::new(),
                    distinct_this_turn: false,
                })
                .collect()
        };
        let make_host = |id: &str,
                         kind: AbilityKind,
                         modes: Vec<ModeDefinition>,
                         min_modes: Option<u16>,
                         max_modes: Option<u16>,
                         allow_repeat_modes: bool| AbilityDefinition {
            id: id.to_string(),
            kind,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes,
            mode_count: None,
            min_modes,
            max_modes,
            allow_repeat_modes,
            target_groups: Vec::new(),
        };
        let expected_set = |tags: &[&str]| -> BTreeSet<String> {
            tags.iter().map(|s| (*s).to_string()).collect()
        };

        // 1. Battle Menu (4 modes, printed order != sorted keyword order).
        let bm_oid = "8af57b80-bbc6-47ce-83f6-34ae8e2f5bd5";
        let bm_key = "8af57b80-bbc6-47ce-83f6-34ae8e2f5bd5:spell:front";
        let bm_text = "Choose one \u{2014}\n\u{2022} Attack \u{2014} Create a Knight.\n\u{2022} Ability \u{2014} Target creature gets +0/+4.\n\u{2022} Magic \u{2014} Destroy target creature with power 4 or greater.\n\u{2022} Item \u{2014} You gain 4 life.";
        let bm_card = make_card(bm_oid, bm_text);
        let bm_expected = expected_set(&["ability", "attack", "item", "magic"]);
        let bm_src = make_src(bm_oid, "spell:front", "front", 1, make_mode_schema(4, Some(1), Some(1), None));
        let bm_host = make_host(bm_key, AbilityKind::Spell, make_modes(4), None, None, false);

        let mut actual = BTreeSet::new();
        reconcile_modal_heading_keywords(
            &bm_card,
            &make_program(bm_oid, vec![bm_src.clone()]),
            "front",
            &bm_expected,
            &[bm_host.clone()],
            &[],
            &mut actual,
        );
        assert_eq!(actual, bm_expected);

        // Missing mode on lowered host fails closed.
        actual.clear();
        let bm_missing_mode = make_host(bm_key, AbilityKind::Spell, make_modes(3), None, None, false);
        reconcile_modal_heading_keywords(
            &bm_card,
            &make_program(bm_oid, vec![bm_src.clone()]),
            "front",
            &bm_expected,
            &[bm_missing_mode],
            &[],
            &mut actual,
        );
        assert!(actual.is_empty());

        // Missing mode_4 in source target_schema fails closed.
        actual.clear();
        let bm_src_3 = make_src(bm_oid, "spell:front", "front", 1, make_mode_schema(3, Some(1), Some(1), None));
        reconcile_modal_heading_keywords(
            &bm_card,
            &make_program(bm_oid, vec![bm_src_3]),
            "front",
            &bm_expected,
            &[bm_host.clone()],
            &[],
            &mut actual,
        );
        assert!(actual.is_empty());

        // Empty instructions in one lowered mode fails closed.
        actual.clear();
        let mut bm_empty_instr_modes = make_modes(4);
        bm_empty_instr_modes[2].instructions.clear();
        let bm_empty_instr_host = make_host(bm_key, AbilityKind::Spell, bm_empty_instr_modes, None, None, false);
        reconcile_modal_heading_keywords(
            &bm_card,
            &make_program(bm_oid, vec![bm_src.clone()]),
            "front",
            &bm_expected,
            &[bm_empty_instr_host],
            &[],
            &mut actual,
        );
        assert!(actual.is_empty());

        // Swapped ModeId order fails closed.
        actual.clear();
        let mut bm_swapped_ids = make_modes(4);
        bm_swapped_ids[1].id = ModeId(2);
        bm_swapped_ids[2].id = ModeId(1);
        let bm_swapped_host = make_host(bm_key, AbilityKind::Spell, bm_swapped_ids, None, None, false);
        reconcile_modal_heading_keywords(
            &bm_card,
            &make_program(bm_oid, vec![bm_src.clone()]),
            "front",
            &bm_expected,
            &[bm_swapped_host],
            &[],
            &mut actual,
        );
        assert!(actual.is_empty());

        // Wrong src.key (bare ability_id, mismatched ability_id, duplicate src.key) fails closed.
        let mut bm_bare_src = bm_src.clone();
        bm_bare_src.key = "spell:front".to_string();
        let mut bm_mismatched_ab_id = bm_src.clone();
        bm_mismatched_ab_id.ability_id = "spell:other".to_string();
        for bad_abs in [
            vec![bm_bare_src],
            vec![bm_mismatched_ab_id],
            vec![bm_src.clone(), bm_src.clone()],
        ] {
            actual.clear();
            reconcile_modal_heading_keywords(
                &bm_card,
                &make_program(bm_oid, bad_abs),
                "front",
                &bm_expected,
                &[bm_host.clone()],
                &[],
                &mut actual,
            );
            assert!(actual.is_empty());
        }

        // Wrong face and wrong line fail closed.
        let bm_wrong_face_src = make_src(bm_oid, "spell:front", "back", 1, make_mode_schema(4, Some(1), Some(1), None));
        let bm_wrong_line_src = make_src(bm_oid, "spell:front", "front", 2, make_mode_schema(4, Some(1), Some(1), None));
        for (src, pri, sec) in [
            (bm_wrong_face_src, vec![bm_host.clone()], vec![]),
            (bm_src.clone(), vec![], vec![bm_host.clone()]),
            (bm_wrong_line_src, vec![bm_host.clone()], vec![]),
        ] {
            actual.clear();
            reconcile_modal_heading_keywords(
                &bm_card,
                &make_program(bm_oid, vec![src]),
                "front",
                &bm_expected,
                &pri,
                &sec,
                &mut actual,
            );
            assert!(actual.is_empty());
        }

        // Sorted bullet order or trailing extra bullet line fails closed.
        let bm_sorted_text = "Choose one \u{2014}\n\u{2022} Ability \u{2014} A.\n\u{2022} Attack \u{2014} B.\n\u{2022} Item \u{2014} C.\n\u{2022} Magic \u{2014} D.";
        let bm_extra_bullet = format!("{bm_text}\n\u{2022} Extra \u{2014} E.");
        for bad_text in [bm_sorted_text, bm_extra_bullet.as_str()] {
            actual.clear();
            reconcile_modal_heading_keywords(
                &make_card(bm_oid, bad_text),
                &make_program(bm_oid, vec![bm_src.clone()]),
                "front",
                &bm_expected,
                &[bm_host.clone()],
                &[],
                &mut actual,
            );
            assert!(actual.is_empty());
        }

        // 2. Secret Identity (2 printed bullets / 2 modes, binds only bullet 1 "conceal").
        let si_oid = "e6637f9f-8293-43a5-a134-93799a016ecb";
        let si_key = "e6637f9f-8293-43a5-a134-93799a016ecb:spell:front";
        let si_text = "Choose one \u{2014}\n\u{2022} Conceal \u{2014} Citizen 1/1 hexproof.\n\u{2022} Reveal \u{2014} Hero 3/4 flying vigilance.";
        let si_card = make_card(si_oid, si_text);
        let si_expected = expected_set(&["conceal"]);
        let si_src = make_src(si_oid, "spell:front", "front", 1, make_mode_schema(2, None, None, None));
        let si_host = make_host(si_key, AbilityKind::Spell, make_modes(2), None, None, false);

        actual.clear();
        reconcile_modal_heading_keywords(
            &si_card,
            &make_program(si_oid, vec![si_src.clone()]),
            "front",
            &si_expected,
            &[si_host.clone()],
            &[],
            &mut actual,
        );
        assert_eq!(actual, si_expected);
        assert!(!actual.contains("reveal"));

        // Dropping parity-only bullet 2 fails closed.
        actual.clear();
        reconcile_modal_heading_keywords(
            &make_card(si_oid, "Choose one \u{2014}\n\u{2022} Conceal \u{2014} Citizen 1/1 hexproof."),
            &make_program(si_oid, vec![si_src]),
            "front",
            &si_expected,
            &[si_host],
            &[],
            &mut actual,
        );
        assert!(actual.is_empty());

        // 3. Black Market Connections (triggered, variable min=1 max=3, preserves "treasure").
        let bmc_oid = "d2664f28-49e1-46f8-a863-b217e961a57c";
        let bmc_key = "d2664f28-49e1-46f8-a863-b217e961a57c:trigger:front:n1";
        let bmc_text = "At the beginning of your first main phase, choose one or more \u{2014}\n\u{2022} Sell Contraband \u{2014} Create a Treasure token.\n\u{2022} Buy Information \u{2014} Draw a card.\n\u{2022} Hire a Mercenary \u{2014} Create a Shapeshifter token.";
        let bmc_card = make_card(bmc_oid, bmc_text);
        let bmc_expected = expected_set(&["buy information", "hire a mercenary", "sell contraband", "treasure"]);
        let bmc_src = make_src(bmc_oid, "trigger:front:n1", "front", 1, make_mode_schema(3, Some(1), Some(3), None));
        let bmc_kind = || AbilityKind::Triggered {
            event: TriggerEvent::SelfAttacked,
        };
        let bmc_host = make_host(bmc_key, bmc_kind(), make_modes(3), Some(1), Some(3), false);

        actual = expected_set(&["treasure"]);
        reconcile_modal_heading_keywords(
            &bmc_card,
            &make_program(bmc_oid, vec![bmc_src.clone()]),
            "front",
            &bmc_expected,
            &[bmc_host.clone()],
            &[],
            &mut actual,
        );
        assert_eq!(actual, bmc_expected);

        // Wrong variable bounds or repeat flag fail closed.
        for bad_host in [
            make_host(bmc_key, bmc_kind(), make_modes(3), Some(1), Some(2), false),
            make_host(bmc_key, bmc_kind(), make_modes(3), None, None, false),
            make_host(bmc_key, bmc_kind(), make_modes(3), Some(1), Some(3), true),
        ] {
            actual = expected_set(&["treasure"]);
            reconcile_modal_heading_keywords(
                &bmc_card,
                &make_program(bmc_oid, vec![bmc_src.clone()]),
                "front",
                &bmc_expected,
                &[bad_host],
                &[],
                &mut actual,
            );
            assert_eq!(actual, expected_set(&["treasure"]));
        }

        // Source missing min_modes/max_modes fails closed for variable modal host.
        let bmc_src_no_bounds = make_src(bmc_oid, "trigger:front:n1", "front", 1, make_mode_schema(3, None, None, None));
        actual = expected_set(&["treasure"]);
        reconcile_modal_heading_keywords(
            &bmc_card,
            &make_program(bmc_oid, vec![bmc_src_no_bounds]),
            "front",
            &bmc_expected,
            &[bmc_host],
            &[],
            &mut actual,
        );
        assert_eq!(actual, expected_set(&["treasure"]));

        // 4. Flash Thompson, Spider-Fan (header line 2, min=1 max=2, preserves "flash").
        let ft_oid = "f536a518-160e-4267-89da-3d34accc6d2c";
        let ft_key = "f536a518-160e-4267-89da-3d34accc6d2c:trigger:front:n2";
        let ft_text = "Flash\nWhen Flash Thompson enters, choose one or both \u{2014}\n\u{2022} Heckle \u{2014} Tap target creature.\n\u{2022} Hero Worship \u{2014} Untap target creature.";
        let ft_card = make_card(ft_oid, ft_text);
        let ft_expected = expected_set(&["flash", "heckle", "hero worship"]);
        let ft_src = make_src(ft_oid, "trigger:front:n2", "front", 2, make_mode_schema(2, Some(1), Some(2), None));
        let ft_host = make_host(ft_key, bmc_kind(), make_modes(2), Some(1), Some(2), false);

        actual = expected_set(&["flash"]);
        reconcile_modal_heading_keywords(
            &ft_card,
            &make_program(ft_oid, vec![ft_src]),
            "front",
            &ft_expected,
            &[ft_host.clone()],
            &[],
            &mut actual,
        );
        assert_eq!(actual, ft_expected);

        let ft_wrong_line = make_src(ft_oid, "trigger:front:n2", "front", 1, make_mode_schema(2, Some(1), Some(2), None));
        actual = expected_set(&["flash"]);
        reconcile_modal_heading_keywords(
            &ft_card,
            &make_program(ft_oid, vec![ft_wrong_line]),
            "front",
            &ft_expected,
            &[ft_host],
            &[],
            &mut actual,
        );
        assert_eq!(actual, expected_set(&["flash"]));
    }

    #[test]
    fn reconcile_wave4b_keywords_and_evoke_hand_exile_strict() {
        use _np_rules_native::game::artifacts::cast_permissions::CastPermission;
        use _np_rules_native::game::artifacts::cost::{
            AlternativeCostOption, GiftCostSpec, GiftKind, ObjectCost,
        };
        use _np_rules_native::game::artifacts::entry::{DrawReplacementRule, EntryRule};
        use _np_rules_native::game::artifacts::instruction::{
            ChosenCreatureTypeResult, CounterKind, CreatureTypeChoiceEffect, ReanimateFollowup,
            SourceAttachmentRelation,
        };
        use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
        use _np_rules_native::game::artifacts::quantity::{
            EffectiveStat, PowerAggregateReduction, PublicCondition, QueryDomain, QueryQuantity,
        };
        use _np_rules_native::game::artifacts::action_targets::{
            AffectedSpellController, CastCostModifier,
        };
        use _np_rules_native::game::events::{
            Cardinality, InterveningCondition, SourceRoster, SubjectRelation, Subscription, Timing,
            ZoneTiming,
        };
        use crate::lowering::input::FaceIR;

        // 1. CastPermission::EvokeHandExile reports "evoke".
        assert_eq!(
            cast_permission_keyword(&CastPermission::EvokeHandExile {
                mana: ManaCost {
                    generic: 0,
                    colored: [0; 6],
                },
                exile_hand_color: ManaColor::Black,
            }),
            Some("evoke")
        );

        // 2. Evidence closures: RegenerateSourceAttachment, ReanimateWithFollowup scry, ControlledCreatureTreasure.
        let make_ab = |id: &str, kind: AbilityKind, instructions: Vec<Operation>, costs: Option<CostSpec>| {
            AbilityDefinition {
                id: id.to_string(),
                kind,
                targets: Vec::new(),
                instructions,
                costs,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }
        };
        let regen_ev = collect_lowered_keyword_evidence(
            &[make_ab(
                "a",
                AbilityKind::Spell,
                vec![Operation::RegenerateSourceAttachment {
                    relation: SourceAttachmentRelation::EnchantedObject,
                }],
                None,
            )],
            &[],
        )
        .unwrap();
        assert!(regen_ev.has_regenerate);

        let scry_ev = collect_lowered_keyword_evidence(
            &[make_ab(
                "s",
                AbilityKind::Spell,
                vec![Operation::ReanimateWithFollowup {
                    target: 0,
                    tapped: false,
                    entry_counter: None,
                    followup: Box::new(ReanimateFollowup {
                        indestructible_own_turn_scry: true,
                        ..ReanimateFollowup::default()
                    }),
                }],
                None,
            )],
            &[],
        )
        .unwrap();
        assert!(scry_ev.has_scry);

        let additional = collect_lowered_keyword_evidence(
            &[make_ab("typed_keyword_sources", AbilityKind::Spell, vec![
                Operation::Library { instruction: LibraryInstruction::ExploreEntrant },
                Operation::Library { instruction: LibraryInstruction::Parley {
                    reward: _np_rules_native::game::artifacts::ParleyReward::NonlandSourceCounters,
                }},
            ], None)],
            &[],
        ).unwrap();
        assert!(additional.has_explore && additional.has_parley);
        assert!(!regen_ev.has_explore && !regen_ev.has_parley);

        let treasure_ev = collect_lowered_keyword_evidence(
            &[make_ab(
                "t",
                AbilityKind::Spell,
                vec![Operation::ChooseCreatureType {
                    excluded: None,
                    effect: CreatureTypeChoiceEffect::Result {
                        kind: ChosenCreatureTypeResult::ControlledCreatureTreasure,
                        target_player: None,
                    },
                }],
                None,
            )],
            &[],
        )
        .unwrap();
        assert!(treasure_ev.created_token_subtypes.contains("treasure"));

        // 3. Printed heading StatDefinition `:power` suffix (Kraven, Proud Predator).
        let kraven_oid = "12b8b4bf-ba85-419c-8005-1ec34b2b1deb";
        let kraven_key = "12b8b4bf-ba85-419c-8005-1ec34b2b1deb:static:front:n2";
        let mut kraven_rec = base_record("Kraven, Proud Predator", "Legendary Creature", Some("{3}{G}"));
        kraven_rec.oracle_id = kraven_oid.to_string();
        kraven_rec.oracle_text =
            "Vigilance\nTop of the Food Chain \u{2014} Kraven's power is equal to the greatest mana value among permanents you control."
                .to_string();
        let kraven_src = AbilityIR {
            key: kraven_key.to_string(),
            ability_id: "static:front:n2".to_string(),
            event: "continuous".to_string(),
            active_zone: "all".to_string(),
            trust_level: "trusted".to_string(),
            provenance: json!({ "face_id": "front", "source_span": { "line": 2, "start": 10, "end": 114 } }),
            face_id: Some("front".to_string()),
            ..AbilityIR::default()
        };
        let mut kraven_prog = base_program();
        kraven_prog.oracle_id = kraven_oid.to_string();
        kraven_prog.abilities = vec![kraven_src];
        let kraven_host = make_ab(
            &format!("{kraven_key}:power"),
            AbilityKind::StatDefinition {
                definition: _np_rules_native::game::artifacts::DefinedStat {
                    characteristic: EffectiveStat::Power,
                    quantity: QueryQuantity {
                        domain: QueryDomain::Battlefield,
                        predicate: ObjectPredicate::default(),
                        reduction: _np_rules_native::game::artifacts::quantity::QueryReduction::Count,
                    },
                    offset: 0,
                },
            },
            vec![],
            None,
        );
        let mut kraven_actual: BTreeSet<String> = ["vigilance".to_string()].into_iter().collect();
        let kraven_expected: BTreeSet<String> =
            ["top of the food chain".to_string(), "vigilance".to_string()]
                .into_iter()
                .collect();
        reconcile_printed_heading_keywords(
            &kraven_rec,
            &kraven_prog,
            "front",
            &kraven_expected,
            &[kraven_host],
            &[],
            &mut kraven_actual,
        );
        assert!(kraven_actual.contains("top of the food chain"));

        // 4. Wave 4B double-locked reconciler: positive + fail-closed checks.
        let mk_src = |oid: &str, aid: &str, face: &str, line: u32, event: &str, tmpl: &str, caps: &[&str], effects: Vec<Value>| {
            AbilityIR {
                key: format!("{oid}:{aid}"),
                ability_id: aid.to_string(),
                event: event.to_string(),
                active_zone: "battlefield".to_string(),
                trust_level: "trusted".to_string(),
                effects,
                capability_dependencies: caps.iter().map(|s| (*s).to_string()).collect(),
                provenance: json!({
                    "face_id": face,
                    "template_id": tmpl,
                    "source_span": { "line": line, "start": 0, "end": 10 }
                }),
                face_id: Some(face.to_string()),
                ..AbilityIR::default()
            }
        };
        let mk_rec = |oid: &str, text: &str| {
            let mut r = base_record("Test", "Creature", Some("{1}"));
            r.oracle_id = oid.to_string();
            r.oracle_text = text.to_string();
            r
        };
        let mk_prog = |oid: &str, faces: Vec<&str>, abilities: Vec<AbilityIR>| {
            let mut p = base_program();
            p.oracle_id = oid.to_string();
            p.faces = faces
                .into_iter()
                .map(|fid| FaceIR {
                    face_id: fid.to_string(),
                    name: fid.to_string(),
                    type_line: "Creature".to_string(),
                    ..FaceIR::default()
                })
                .collect();
            p.abilities = abilities;
            p
        };
        let set = |items: &[&str]| -> BTreeSet<String> {
            items.iter().map(|s| (*s).to_string()).collect()
        };

        // Dredge + mill (corpus event is `"draw"`, NOT `"zone.change"`).
        let d_src = mk_src(
            ORACLE_ID,
            "static:front:n2",
            "front",
            2,
            "draw",
            "dredge-keyword-replacement-v1",
            &["zone.draw.library_to_hand"],
            vec![],
        );
        let d_host = make_ab(
            &format!("{ORACLE_ID}:static:front:n2"),
            AbilityKind::Entry {
                rule: EntryRule::DrawReplacement {
                    rule: DrawReplacementRule::Dredge { mill_count: 3 },
                },
            },
            vec![],
            None,
        );
        let mut act = BTreeSet::new();
        reconcile_wave4b_keywords(
            &mk_rec(ORACLE_ID, "Test"),
            &mk_prog(ORACLE_ID, vec!["front"], vec![d_src.clone()]),
            "front",
            &set(&["dredge", "mill"]),
            &[d_host.clone()],
            &[],
            &mut act,
        );
        assert_eq!(act, set(&["dredge", "mill"]));

        // Dredge fails closed on wrong event `"zone.change"`.
        let wrong_ev_src = mk_src(
            ORACLE_ID,
            "static:front:n2",
            "front",
            2,
            "zone.change",
            "dredge-keyword-replacement-v1",
            &["zone.draw.library_to_hand"],
            vec![],
        );
        let mut act_wrong_ev = BTreeSet::new();
        reconcile_wave4b_keywords(
            &mk_rec(ORACLE_ID, "Test"),
            &mk_prog(ORACLE_ID, vec!["front"], vec![wrong_ev_src]),
            "front",
            &set(&["dredge", "mill"]),
            &[d_host],
            &[],
            &mut act_wrong_ev,
        );
        assert!(act_wrong_ev.is_empty());

        // Dredge fails closed on MultiplyDraws
        let bad_d_host = make_ab(
            &format!("{ORACLE_ID}:static:front:n2"),
            AbilityKind::Entry {
                rule: EntryRule::DrawReplacement {
                    rule: DrawReplacementRule::MultiplyDraws {
                        factor: 2,
                        after_first_in_own_draw_step: false,
                    },
                },
            },
            vec![],
            None,
        );
        let mut act_bad = BTreeSet::new();
        reconcile_wave4b_keywords(
            &mk_rec(ORACLE_ID, "Test"),
            &mk_prog(ORACLE_ID, vec!["front"], vec![d_src]),
            "front",
            &set(&["dredge", "mill"]),
            &[bad_d_host],
            &[],
            &mut act_bad,
        );
        assert!(act_bad.is_empty());

        // Undaunted
        let u_src = mk_src(
            ORACLE_ID,
            "static:front:n1",
            "front",
            1,
            "continuous",
            "self-spell-cost-public-reduction-v1:undaunted",
            &["casting.cost.undaunted", "casting.cost.self_public_reduction"],
            vec![],
        );
        let opp_qty = QueryQuantity {
            domain: QueryDomain::OpponentCount,
            predicate: ObjectPredicate::default(),
            reduction: _np_rules_native::game::artifacts::quantity::QueryReduction::Count,
        };
        let u_host = make_ab(
            &format!("{ORACLE_ID}:static:front:n1"),
            AbilityKind::CastCost {
                modifier: CastCostModifier {
                    rule: None,
                    predicate: ObjectPredicate::default(),
                    generic_reduction: 1,
                    generic_increase: 0,
                    affected_controller: AffectedSpellController::SourceController,
                    quantity: Some(opp_qty),
                    applies_to_self: true,
                    condition: None,
                    target_condition: None,
                },
            },
            vec![],
            None,
        );
        let mut act_u = BTreeSet::new();
        reconcile_wave4b_keywords(
            &mk_rec(ORACLE_ID, "Undaunted"),
            &mk_prog(ORACLE_ID, vec!["front"], vec![u_src]),
            "front",
            &set(&["undaunted"]),
            &[u_host],
            &[],
            &mut act_u,
        );
        assert_eq!(act_u, set(&["undaunted"]));

        // Gift + Behold + Blight (alternative cost)
        let g_src = mk_src(
            ORACLE_ID,
            "spell:front",
            "front",
            1,
            "resolve",
            "gift-card-committed-return-copy-v1",
            &[
                "casting.additional_cost.gift_card_spell",
                "casting.additional_cost.fixed_behold",
                "casting.additional_cost.fixed_blight",
            ],
            vec![],
        );
        let g_host = make_ab(
            &format!("{ORACLE_ID}:spell:front"),
            AbilityKind::Spell,
            vec![],
            Some(CostSpec {
                gift: Some(GiftCostSpec {
                    kind: GiftKind::Card,
                }),
                objects: vec![
                    ObjectCost::Alternative {
                        options: Box::new([
                            AlternativeCostOption::Behold {
                                subtype: "dragon".to_string(),
                            },
                            AlternativeCostOption::Mana(ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            }),
                        ]),
                    },
                    ObjectCost::Alternative {
                        options: Box::new([
                            AlternativeCostOption::CounterPlacement {
                                amount: 1,
                                counter: CounterKind::MinusOneMinusOne,
                                predicate: ObjectPredicate::default(),
                            },
                            AlternativeCostOption::Mana(ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            }),
                        ]),
                    },
                ],
                ..CostSpec::default()
            }),
        );
        let mut act_g = BTreeSet::new();
        reconcile_wave4b_keywords(
            &mk_rec(ORACLE_ID, "Test"),
            &mk_prog(ORACLE_ID, vec!["front"], vec![g_src]),
            "front",
            &set(&["gift", "behold", "blight"]),
            &[g_host],
            &[],
            &mut act_g,
        );
        assert_eq!(act_g, set(&["gift", "behold", "blight"]));

        // Formidable + composite Landfall
        let f_src = mk_src(
            ORACLE_ID,
            "trigger:front:n1",
            "front",
            1,
            "combat.begin",
            "fixed-typed-effect-step-trigger-v1",
            &[
                "condition.characteristics.public_power_aggregate",
                "quantity_expression.public_characteristic_aggregate",
            ],
            vec![],
        );
        let f_host = make_ab(
            &format!("{ORACLE_ID}:trigger:front:n1"),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate::default(),
                        token: None,
                        equipped: None,
                        mana_value_at_most: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::Public {
                        condition: PublicCondition::PublicPowerAggregateAtLeast {
                            characteristic: EffectiveStat::Power,
                            reduction: PowerAggregateReduction::Sum,
                            minimum: 8,
                        },
                    }),
                }),
            },
            vec![],
            None,
        );
        let mut act_f = BTreeSet::new();
        reconcile_wave4b_keywords(
            &mk_rec(ORACLE_ID, "Formidable \u{2014} At the beginning of combat, do stuff."),
            &mk_prog(ORACLE_ID, vec!["front"], vec![f_src]),
            "front",
            &set(&["formidable"]),
            &[f_host],
            &[],
            &mut act_f,
        );
        assert_eq!(act_f, set(&["formidable"]));

        let lf_src = mk_src(
            ORACLE_ID,
            "trigger:Kazandu Mammoth:n1",
            "Kazandu Mammoth",
            1,
            "land.enter",
            "fixed-typed-effect-controlled-land-entry-trigger-v1",
            &[],
            vec![],
        );
        let lf_host = make_ab(
            &format!("{ORACLE_ID}:trigger:Kazandu Mammoth:n1"),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            types_all: vec![CardType::Land],
                            ..ObjectPredicate::default()
                        },
                        token: None,
                        equipped: None,
                        mana_value_at_most: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            },
            vec![],
            None,
        );
        let mut act_lf = BTreeSet::new();
        reconcile_wave4b_keywords(
            &mk_rec(
                ORACLE_ID,
                "Kazandu Mammoth: Landfall \u{2014} Whenever a land you control enters, +2/+2.\n//\nKazandu Valley: Tap.",
            ),
            &mk_prog(
                ORACLE_ID,
                vec!["Kazandu Mammoth", "Kazandu Valley"],
                vec![lf_src],
            ),
            "Kazandu Mammoth",
            &set(&["landfall"]),
            &[lf_host],
            &[],
            &mut act_lf,
        );
        assert_eq!(act_lf, set(&["landfall"]));
    }

    #[test]
    fn reconcile_wave5a_keywords_positive_and_fail_closed() {
        use _np_rules_native::game::artifacts::cost::{
            CostSpec, EntwineCostSpec, EscalateCostSpec, EscalateKind, ModeManaPriceSpec,
        };
        use _np_rules_native::game::artifacts::entry::EntryRule;
        use _np_rules_native::game::artifacts::quantity::AmountExpr;
        use _np_rules_native::game::artifacts::{
            LibraryCardFilter, LibrarySearchDestination, LibrarySelection,
        };

        let set = |items: &[&str]| -> BTreeSet<String> {
            items.iter().map(|s| (*s).to_string()).collect()
        };
        let make_ab = |id: &str,
                       kind: AbilityKind,
                       instructions: Vec<Operation>,
                       costs: Option<CostSpec>,
                       modes: Vec<ModeDefinition>| AbilityDefinition {
            id: id.to_string(),
            kind,
            targets: Vec::new(),
            instructions,
            costs,
            modes,
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let mk_modes = |n: usize| -> Vec<ModeDefinition> {
            (0..n)
                .map(|i| ModeDefinition {
                    id: ModeId(i as u16),
                    targets: Vec::new(),
                    instructions: vec![Operation::SacrificeSource],
                    target_groups: Vec::new(),
                    distinct_this_turn: false,
                })
                .collect()
        };
        let mk_rec = |text: &str| {
            let mut r = base_record("Test", "Creature", Some("{1}"));
            r.oracle_text = text.to_string();
            r
        };
        let mk_prog = |faces: Vec<&str>, abilities: Vec<AbilityIR>| {
            let mut p = base_program();
            p.faces = faces
                .into_iter()
                .map(|fid| FaceIR {
                    face_id: fid.to_string(),
                    name: fid.to_string(),
                    type_line: "Creature".to_string(),
                    ..FaceIR::default()
                })
                .collect();
            p.abilities = abilities;
            p
        };

        // Prepared positive + fail-closed (missing handler).
        let prep_src = AbilityIR {
            key: format!("{ORACLE_ID}:static:front:n1"),
            ability_id: "static:front:n1".to_string(),
            event: "zone.change".to_string(),
            active_zone: "all".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec!["card.preparation.fixed_entry_spell".to_string()],
            handlers: vec![json!({ "handler_id": "replacement.zone.prepared-entry.v1" })],
            provenance: json!({
                "face_id": "front",
                "template_id": "preparation-enters-prepared-v1",
                "source_span": { "line": 1 }
            }),
            face_id: Some("front".to_string()),
            ..AbilityIR::default()
        };
        let prep_host = make_ab(
            &prep_src.key,
            AbilityKind::Entry {
                rule: EntryRule::EntersPrepared,
            },
            vec![],
            None,
            vec![],
        );
        let mut act = BTreeSet::new();
        reconcile_wave5a_keywords(
            &mk_rec("This creature enters prepared."),
            &mk_prog(vec!["front"], vec![prep_src.clone()]),
            "front",
            &set(&["prepared"]),
            &[prep_host.clone()],
            &[],
            &[],
            &mut act,
        );
        assert_eq!(act, set(&["prepared"]));
        let mut prep_no_handler = prep_src;
        prep_no_handler.handlers.clear();
        let mut act_bad = BTreeSet::new();
        reconcile_wave5a_keywords(
            &mk_rec("This creature enters prepared."),
            &mk_prog(vec!["front"], vec![prep_no_handler]),
            "front",
            &set(&["prepared"]),
            &[prep_host],
            &[],
            &[],
            &mut act_bad,
        );
        assert!(act_bad.is_empty());

        // Daybound / Nightbound / Transform positive across distinct faces.
        let day_src = AbilityIR {
            key: format!("{ORACLE_ID}:static:day:n1"),
            ability_id: "static:day:n1".to_string(),
            event: "continuous".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec!["card_form.day_night".to_string()],
            provenance: json!({ "face_id": "day", "template_id": "daybound-static-v1" }),
            face_id: Some("day".to_string()),
            ..AbilityIR::default()
        };
        let night_src = AbilityIR {
            key: format!("{ORACLE_ID}:static:night:n1"),
            ability_id: "static:night:n1".to_string(),
            event: "continuous".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec!["card_form.day_night".to_string()],
            provenance: json!({ "face_id": "night", "template_id": "nightbound-static-v1" }),
            face_id: Some("night".to_string()),
            ..AbilityIR::default()
        };
        let day_host = make_ab(&day_src.key, AbilityKind::Daybound, vec![], None, vec![]);
        let night_host = make_ab(&night_src.key, AbilityKind::Nightbound, vec![], None, vec![]);
        let mut act_dn = BTreeSet::new();
        reconcile_wave5a_keywords(
            &mk_rec("Daybound\n//\nNightbound"),
            &mk_prog(vec!["day", "night"], vec![day_src, night_src]),
            "day",
            &set(&["daybound", "nightbound", "transform"]),
            &[day_host],
            &[night_host],
            &[],
            &mut act_dn,
        );
        assert_eq!(act_dn, set(&["daybound", "nightbound", "transform"]));

        // Incubate + Transform positive.
        let inc_src = AbilityIR {
            key: format!("{ORACLE_ID}:spell:front"),
            ability_id: "spell:front".to_string(),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![
                "token.creation.incubate".to_string(),
                "permanent.transform.face_change".to_string(),
            ],
            effects: vec![json!({ "op": "incubate", "amount": 2 })],
            provenance: json!({ "face_id": "front", "template_id": "incubate-v1" }),
            face_id: Some("front".to_string()),
            ..AbilityIR::default()
        };
        let inc_host = make_ab(
            &inc_src.key,
            AbilityKind::Spell,
            vec![Operation::Incubate {
                amount: AmountExpr::Fixed(2),
                repetitions: 1,
            }],
            None,
            vec![],
        );
        let mut act_inc = BTreeSet::new();
        reconcile_wave5a_keywords(
            &mk_rec("Incubate 2."),
            &mk_prog(vec!["front"], vec![inc_src]),
            "front",
            &set(&["incubate", "transform"]),
            &[inc_host],
            &[],
            &[],
            &mut act_inc,
        );
        assert_eq!(act_inc, set(&["incubate", "transform"]));

        // Spree + Tiered + Escalate positive.
        let zero_mana = ManaCost {
            generic: 0,
            colored: [0; 6],
        };
        let tiered_src = AbilityIR {
            key: format!("{ORACLE_ID}:spell:front"),
            ability_id: "spell:front".to_string(),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![
                "casting.additional_cost.tiered_fixed_modes".to_string(),
                "choice.modal.fixed_nonrepeating".to_string(),
            ],
            cost_schema: Some(json!({
                "tiered": {
                    "mode_labels": { "mode_1": "Fire", "mode_2": "Fira" }
                }
            })),
            provenance: json!({ "face_id": "front", "source_span": { "line": 1 } }),
            face_id: Some("front".to_string()),
            ..AbilityIR::default()
        };
        let tiered_host = make_ab(
            &tiered_src.key,
            AbilityKind::Spell,
            vec![],
            Some(CostSpec {
                mode_mana_prices: Some(ModeManaPriceSpec {
                    mode_costs: vec![zero_mana, zero_mana],
                    max_modes: 1,
                }),
                ..CostSpec::default()
            }),
            mk_modes(2),
        );
        let mut act_tiered = BTreeSet::new();
        reconcile_wave5a_keywords(
            &mk_rec("Tiered\n\u{2022} Fire \u{2014} {0} \u{2014} Deal 1.\n\u{2022} Fira \u{2014} {2} \u{2014} Deal 2."),
            &mk_prog(vec!["front"], vec![tiered_src]),
            "front",
            &set(&["tiered", "fire", "fira"]),
            &[tiered_host],
            &[],
            &[],
            &mut act_tiered,
        );
        assert_eq!(act_tiered, set(&["tiered", "fire", "fira"]));

        let esc_src = AbilityIR {
            key: format!("{ORACLE_ID}:spell:front"),
            ability_id: "spell:front".to_string(),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![
                "casting.escalate.fixed_mana".to_string(),
                "choice.modal.fixed_nonrepeating".to_string(),
            ],
            cost_schema: Some(json!({ "escalate_mana": { "mode_ids": ["mode_1", "mode_2"] } })),
            provenance: json!({ "face_id": "front" }),
            face_id: Some("front".to_string()),
            ..AbilityIR::default()
        };
        let esc_host = make_ab(
            &esc_src.key,
            AbilityKind::Spell,
            vec![],
            Some(CostSpec {
                escalate: Some(EscalateCostSpec {
                    kind: EscalateKind::Mana(ManaCost {
                        generic: 1,
                        colored: [0; 6],
                    }),
                    mode_count: 2,
                }),
                ..CostSpec::default()
            }),
            mk_modes(2),
        );
        let mut act_esc = BTreeSet::new();
        reconcile_wave5a_keywords(
            &mk_rec("Escalate {1}"),
            &mk_prog(vec!["front"], vec![esc_src]),
            "front",
            &set(&["escalate"]),
            &[esc_host],
            &[],
            &[],
            &mut act_esc,
        );
        assert_eq!(act_esc, set(&["escalate"]));

        // Entwine positive + fail-closed when missing CostSpec::entwine.
        let entwine_src = AbilityIR {
            key: format!("{ORACLE_ID}:spell:front"),
            ability_id: "spell:front".to_string(),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![
                "casting.additional_cost.entwine_fixed_modes".to_string(),
                "choice.modal.fixed_nonrepeating".to_string(),
            ],
            cost_schema: Some(json!({ "entwine": { "mode_ids": ["mode_1", "mode_2"] } })),
            provenance: json!({ "face_id": "front" }),
            face_id: Some("front".to_string()),
            ..AbilityIR::default()
        };
        let entwine_host = make_ab(
            &entwine_src.key,
            AbilityKind::Spell,
            vec![],
            Some(CostSpec {
                entwine: Some(EntwineCostSpec {
                    mode_ids: vec![
                        _np_rules_native::game::artifacts::cost::ModeId(0),
                        _np_rules_native::game::artifacts::cost::ModeId(1),
                    ],
                    mana: ManaCost {
                        generic: 2,
                        colored: [0; 6],
                    },
                }),
                ..CostSpec::default()
            }),
            mk_modes(2),
        );
        let mut act_entwine = BTreeSet::new();
        reconcile_wave5a_keywords(
            &mk_rec("Entwine {2}"),
            &mk_prog(vec!["front"], vec![entwine_src.clone()]),
            "front",
            &set(&["entwine"]),
            &[entwine_host],
            &[],
            &[],
            &mut act_entwine,
        );
        assert_eq!(act_entwine, set(&["entwine"]));
        let mut act_entwine_missing = BTreeSet::new();
        let entwine_host_no_cost =
            make_ab(&entwine_src.key, AbilityKind::Spell, vec![], None, mk_modes(2));
        reconcile_wave5a_keywords(
            &mk_rec("Entwine {2}"),
            &mk_prog(vec!["front"], vec![entwine_src]),
            "front",
            &set(&["entwine"]),
            &[entwine_host_no_cost],
            &[],
            &[],
            &mut act_entwine_missing,
        );
        assert!(act_entwine_missing.is_empty());

        // Search filter (hexproof / reach) positive + fail-closed when missing keyword.
        let search_src = AbilityIR {
            key: format!("{ORACLE_ID}:trigger:front:n1"),
            ability_id: "trigger:front:n1".to_string(),
            event: "permanent.enter.self".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![
                "library.search.creature_keyword_top".to_string(),
                "library.search.qualified_card".to_string(),
            ],
            provenance: json!({ "face_id": "front" }),
            face_id: Some("front".to_string()),
            ..AbilityIR::default()
        };
        let search_host = make_ab(
            &search_src.key,
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            keywords_any: vec!["hexproof".to_string()],
                            ..LibraryCardFilter::default()
                        },
                        max_count: 1,
                        destination: LibrarySearchDestination::LibraryTop,
                        reveal: true,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    },
                },
            }],
            None,
            vec![],
        );
        let mut act_sf = BTreeSet::new();
        reconcile_wave5a_keywords(
            &mk_rec("Search for hexproof or reach."),
            &mk_prog(vec!["front"], vec![search_src]),
            "front",
            &set(&["hexproof", "reach"]),
            &[search_host],
            &[],
            &[],
            &mut act_sf,
        );
        assert_eq!(act_sf, set(&["hexproof"]));
    }

    #[test]
    fn attached_stats_and_spell_prohibition_are_both_preserved() {
        use _np_rules_native::game::artifacts::target_prohibition::{
            TargetProhibitionAffected, TargetProhibitionSourceKind,
        };

        let record = base_record("Spectral Shield", "Enchantment - Aura", Some("{1}{W}{U}"));
        let mut program = base_program();
        program.faces[0].name = record.name.clone();
        program.faces[0].type_line = record.type_line.clone();
        let mut ability = AbilityIR {
            event: "characteristics.evaluate".into(),
            active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            key: format!("{ORACLE_ID}:static:front:n2"),
            ability_id: "static:front:n2".into(),
            face_id: Some("front".into()),
            coverage: ["generated_oracle_ir", "runtime_static_handler", "current_ability_fragment_required"]
                .map(str::to_owned).to_vec(),
            capability_dependencies: [
                "continuous.attached.fixed_characteristics", "target.prohibition.fixed_source_quality",
            ].map(str::to_owned).to_vec(),
            handlers: vec![
                json!({
                    "condition": {"relation": "source_attached_object", "types_all": ["creature"]},
                    "event": "characteristics.evaluate",
                    "handler_id": "continuous.attached.fixed-characteristics.v1",
                    "modifier": {
                        "add_abilities": [], "add_ability_fragments": [], "add_rules_text": [],
                        "base_power": null, "base_toughness": null, "color_operations": [],
                        "power": 0, "quantity": null, "quantity_power": 0,
                        "quantity_toughness": 0, "remove_abilities": [], "remove_all_abilities": false,
                        "toughness": 2, "type_operations": [],
                    },
                    "schema_version": 1,
                }),
                json!({
                    "event": "characteristics.evaluate",
                    "handler_id": "ability.static.target-prohibition.v1",
                    "restrictions": [{
                        "affected": "attached_creature", "controller_relation": "any",
                        "kinds": ["spell"], "colors_any": [], "colors_none": [],
                        "schema_version": 1, "subtypes_all": [], "types_all": [],
                    }],
                    "schema_version": 1,
                }),
            ],
            ..AbilityIR::default()
        };
        let ctx = LoweringContext::new(&record, &program, 6);
        let header = validate_header(&record, &program, 6).unwrap();
        let lower = |ability: &AbilityIR| lower_single_ability(
            &ctx, ability, &header, &mut None, &mut None, &mut vec![],
        );
        let pair = lower(&ability).unwrap();
        let modifier = match pair.ability.unwrap().kind {
            AbilityKind::Continuous { modifier } => modifier,
            AbilityKind::QualifiedContinuous { modifier } => modifier.base,
            kind => panic!("expected the attached stat modifier, got {kind:?}"),
        };
        assert_eq!(modifier.modifier.power, 0);
        assert_eq!(modifier.modifier.toughness, 2);
        assert!(matches!(pair.extra_abilities.as_slice(), [ability]
            if matches!(&ability.kind, AbilityKind::TargetProhibition { rule }
                if matches!(rule.restrictions.as_slice(), [restriction]
                    if restriction.affected == TargetProhibitionAffected::AttachedCreature
                        && restriction.kinds == [TargetProhibitionSourceKind::Spell]))));
        ability.handlers[1]["restrictions"][0]["kinds"] = json!(["ability"]);
        assert!(lower(&ability).is_err());
    }

    #[test]
    fn attached_activation_rule_two_handler_declaration_restriction_lowers() {
        use _np_rules_native::game::artifacts::AttachedActivationScope;

        for (name, scope_str, expected_scope) in [
            ("Lawmage's Binding", "all", AttachedActivationScope::All),
            ("Faith's Fetters", "nonmana", AttachedActivationScope::Nonmana),
        ] {
            let mut card = base_record(name, "Enchantment — Aura", Some("{1}{W}{U}"));
            card.oracle_text =
                "Enchant creature\nEnchanted creature can't attack or block, and its activated abilities can't be activated."
                    .to_string();
            let mut program = base_program();
            program.faces[0].name = card.name.clone();
            program.faces[0].type_line = card.type_line.clone();
            let header = validate_header(&card, &program, 6).expect("parse header");
            let base_ctx = LoweringContext::new(&card, &program, 6);
            let ability = AbilityIR {
                key: format!("{ORACLE_ID}:static:front:n2"),
                ability_id: "static:front:n3".to_string(),
                event: "characteristics.evaluate".to_string(),
                active_zone: "battlefield".to_string(),
                trust_level: "trusted".to_string(),
                capability_dependencies: vec![
                    "activation.restriction.attached_static_rule".to_string(),
                    "combat.declaration.typed_components".to_string(),
                ],
                handlers: vec![
                    json!({
                        "event": "characteristics.evaluate",
                        "fragment": {
                            "kind": "declaration_restriction",
                            "value": {
                                "applies_when_condition": true,
                                "condition": null,
                                "count": 0,
                                "declarations": ["attack", "block"],
                                "includes_planeswalkers": false,
                                "matching": {
                                    "additional_stats": [],
                                    "colors_any": [],
                                    "colors_none": [],
                                    "enchanted": null,
                                    "goaded": null,
                                    "has_any_counter": null,
                                    "keywords_any": [],
                                    "keywords_none": [],
                                    "stat": null,
                                    "subtypes_any": [],
                                    "subtypes_none": [],
                                    "supertypes_any": [],
                                    "supertypes_none": [],
                                    "tapped": null,
                                    "token": null,
                                    "types_any": [],
                                    "types_none": []
                                },
                                "mode": "prohibit",
                                "opposing": {
                                    "additional_stats": [],
                                    "colors_any": [],
                                    "colors_none": [],
                                    "enchanted": null,
                                    "goaded": null,
                                    "has_any_counter": null,
                                    "keywords_any": [],
                                    "keywords_none": [],
                                    "stat": null,
                                    "subtypes_any": [],
                                    "subtypes_none": [],
                                    "supertypes_any": [],
                                    "supertypes_none": [],
                                    "tapped": null,
                                    "token": null,
                                    "types_any": [],
                                    "types_none": []
                                },
                                "option_relation": null,
                                "scope": "attached",
                                "subject": {
                                    "additional_stats": [],
                                    "colors_any": [],
                                    "colors_none": [],
                                    "enchanted": null,
                                    "goaded": null,
                                    "has_any_counter": null,
                                    "keywords_any": [],
                                    "keywords_none": [],
                                    "stat": null,
                                    "subtypes_any": [],
                                    "subtypes_none": [],
                                    "supertypes_any": [],
                                    "supertypes_none": [],
                                    "tapped": null,
                                    "token": null,
                                    "types_any": [],
                                    "types_none": []
                                },
                                "template_id": "attached-attack-block-prohibition-v1"
                            }
                        },
                        "handler_id": "ability.static.declaration-restriction-component.v1",
                        "schema_version": 1
                    }),
                    json!({
                        "event": "characteristics.evaluate",
                        "fragment": {
                            "kind": "activation_prohibition",
                            "value": {
                                "relation": "attached",
                                "schema_version": 2,
                                "scope": scope_str
                            }
                        },
                        "handler_id": "ability.static.attached-activation-rule.v1",
                        "schema_version": 1
                    }),
                ],
                ..AbilityIR::default()
            };
            let mut aura_enchant = None;
            let mut implicit_spell_cost = None;
            let mut derivatives = Vec::new();
            let outcome = lower_single_ability(
                &base_ctx,
                &ability,
                &header,
                &mut aura_enchant,
                &mut implicit_spell_cost,
                &mut derivatives,
            )
            .expect("two-handler declaration restriction + attached activation rule lowers");
            assert!(matches!(
                outcome.ability.as_ref().map(|a| &a.kind),
                Some(AbilityKind::QualifiedContinuous { .. })
            ));
            assert_eq!(outcome.extra_abilities.len(), 1);
            assert_eq!(
                outcome.extra_abilities[0].id,
                format!("{}:attached-activation-rule", ability.key)
            );
            assert_eq!(
                outcome.extra_abilities[0].kind,
                AbilityKind::AttachedActivationRule {
                    scope: expected_scope,
                }
            );
        }
    }

    #[test]
    fn attached_activation_rule_two_handler_vipers_kiss_lowers() {
        use _np_rules_native::game::artifacts::AttachedActivationScope;

        let mut card = base_record("Viper's Kiss", "Enchantment — Aura", Some("{B}"));
        card.oracle_text =
            "Enchant creature\nEnchanted creature gets -1/-1, and its activated abilities can't be activated."
                .to_string();
        let mut program = base_program();
        program.faces[0].name = card.name.clone();
        program.faces[0].type_line = card.type_line.clone();
        let header = validate_header(&card, &program, 6).expect("parse header");
        let base_ctx = LoweringContext::new(&card, &program, 6);
        let ability = AbilityIR {
            key: format!("{ORACLE_ID}:static:front:n2"),
            ability_id: "static:front:n2".to_string(),
            event: "characteristics.evaluate".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![
                "activation.restriction.attached_static_rule".to_string(),
                "continuous.attached.fixed_characteristics".to_string(),
            ],
            handlers: vec![
                json!({
                    "condition": {
                        "relation": "source_attached_object",
                        "types_all": ["creature"]
                    },
                    "event": "characteristics.evaluate",
                    "handler_id": "continuous.attached.fixed-characteristics.v1",
                    "modifier": {
                        "add_abilities": [],
                        "add_ability_fragments": [],
                        "add_rules_text": [],
                        "base_power": null,
                        "base_toughness": null,
                        "color_operations": [],
                        "power": -1,
                        "quantity": null,
                        "quantity_power": 0,
                        "quantity_toughness": 0,
                        "remove_abilities": [],
                        "remove_all_abilities": false,
                        "toughness": -1,
                        "type_operations": []
                    },
                    "schema_version": 1
                }),
                json!({
                    "event": "characteristics.evaluate",
                    "fragment": {
                        "kind": "activation_prohibition",
                        "value": {
                            "relation": "attached",
                            "schema_version": 2,
                            "scope": "all"
                        }
                    },
                    "handler_id": "ability.static.attached-activation-rule.v1",
                    "schema_version": 1
                }),
            ],
            ..AbilityIR::default()
        };
        let mut aura_enchant = None;
        let mut implicit_spell_cost = None;
        let mut derivatives = Vec::new();
        let outcome = lower_single_ability(
            &base_ctx,
            &ability,
            &header,
            &mut aura_enchant,
            &mut implicit_spell_cost,
            &mut derivatives,
        )
        .expect("viper's kiss lowers cleanly");
        assert!(outcome.ability.is_some());
        assert_eq!(outcome.extra_abilities.len(), 1);
        assert_eq!(
            outcome.extra_abilities[0].kind,
            AbilityKind::AttachedActivationRule {
                scope: AttachedActivationScope::All,
            }
        );
    }

    #[test]
    fn attached_activation_rule_two_handler_invalid_shape_fails_closed() {
        let card = base_record("Bad Binding", "Enchantment — Aura", Some("{1}{W}"));
        let program = base_program();
        let header = validate_header(&card, &program, 6).expect("parse header");
        let base_ctx = LoweringContext::new(&card, &program, 6);

        let fixed_h0 = json!({
            "condition": {
                "relation": "source_attached_object",
                "types_all": ["creature"]
            },
            "event": "characteristics.evaluate",
            "handler_id": "continuous.attached.fixed-characteristics.v1",
            "modifier": {
                "add_abilities": [],
                "add_ability_fragments": [],
                "add_rules_text": [],
                "base_power": null,
                "base_toughness": null,
                "color_operations": [],
                "power": -1,
                "quantity": null,
                "quantity_power": 0,
                "quantity_toughness": 0,
                "remove_abilities": [],
                "remove_all_abilities": false,
                "toughness": -1,
                "type_operations": []
            },
            "schema_version": 1
        });

        let cases = [
            (
                vec!["continuous.attached.fixed_characteristics"],
                json!({
                    "event": "characteristics.evaluate",
                    "fragment": {
                        "kind": "activation_prohibition",
                        "value": { "relation": "attached", "schema_version": 2, "scope": "all" }
                    },
                    "handler_id": "ability.static.attached-activation-rule.v1",
                    "schema_version": 1
                }),
            ),
            (
                vec![
                    "activation.restriction.attached_static_rule",
                    "continuous.attached.fixed_characteristics",
                ],
                json!({
                    "event": "characteristics.evaluate",
                    "fragment": {
                        "kind": "activation_prohibition",
                        "value": { "relation": "attached", "schema_version": 1, "scope": "all" }
                    },
                    "handler_id": "ability.static.attached-activation-rule.v1",
                    "schema_version": 1
                }),
            ),
            (
                vec![
                    "activation.restriction.attached_static_rule",
                    "continuous.attached.fixed_characteristics",
                ],
                json!({
                    "event": "characteristics.evaluate",
                    "fragment": {
                        "kind": "activation_prohibition",
                        "value": { "relation": "self", "schema_version": 2, "scope": "all" }
                    },
                    "handler_id": "ability.static.attached-activation-rule.v1",
                    "schema_version": 1
                }),
            ),
        ];

        for (caps, bad_h1) in cases {
            let ability = AbilityIR {
                key: format!("{ORACLE_ID}:static:front:bad"),
                ability_id: "static:front:bad".to_string(),
                event: "characteristics.evaluate".to_string(),
                active_zone: "battlefield".to_string(),
                trust_level: "trusted".to_string(),
                capability_dependencies: caps.into_iter().map(str::to_string).collect(),
                handlers: vec![fixed_h0.clone(), bad_h1],
                ..AbilityIR::default()
            };
            let mut aura_enchant = None;
            let mut implicit_spell_cost = None;
            let mut derivatives = Vec::new();
            assert!(
                lower_single_ability(
                    &base_ctx,
                    &ability,
                    &header,
                    &mut aura_enchant,
                    &mut implicit_spell_cost,
                    &mut derivatives,
                )
                .is_err()
            );
        }
    }

    #[test]
    fn conspire_routes_to_spell_cost_spec_reconciles_keyword_and_fails_closed() {
        let mut record = base_record("Conspire Draw Test", "Sorcery", Some("{2}{U}"));
        record.colors = vec!["U".to_string()];
        record.color_identity = vec!["U".to_string()];
        record.keywords = vec!["Conspire".to_string()];
        record.oracle_text = "Conspire\nDraw a card.".to_string();

        let resolve_ab = AbilityIR {
            key: format!("{ORACLE_ID}:spell:front"),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            coverage: vec![
                "generated_oracle_ir".to_string(),
                "spell_resolution".to_string(),
                "cr-121-drawing-a-card".to_string(),
            ],
            capability_dependencies: vec!["zone.draw.library_to_hand".to_string()],
            effects: vec![
                json!({"op": "draw", "player": "$controller", "count": 1, "private": true}),
            ],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "composed-spell-effect-sequence-v1"
            }),
            ..AbilityIR::default()
        };
        let conspire_ab = AbilityIR {
            key: format!("{ORACLE_ID}:static:front:n2"),
            ability_id: "static:front:n2".to_string(),
            face_id: Some("front".to_string()),
            event: "cast.cost".to_string(),
            active_zone: "all".to_string(),
            coverage: vec!["conspire".to_string()],
            capability_dependencies: vec!["casting.additional_cost.conspire_fixed_tap".to_string()],
            handlers: vec![json!({
                "handler_id": "casting.conspire.fixed-tap.v1",
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "conspire": {
                    "instance_id": "front:conspire:line:2",
                    "schema_version": 1
                }
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({ "face_id": "front" }),
            ..AbilityIR::default()
        };

        let mut program = base_program();
        program.faces = vec![FaceIR {
            face_id: "front".to_string(),
            name: "Conspire Draw Test".to_string(),
            type_line: "Sorcery".to_string(),
            mana_cost: Some("{2}{U}".to_string()),
            oracle_text: "Conspire\nDraw a card.".to_string(),
            ..FaceIR::default()
        }];
        program.abilities = vec![resolve_ab.clone(), conspire_ab.clone()];

        // Positive: schema v6 lowers CostSpec::conspire and reconciles the Conspire keyword.
        let lowered = lower_card_record(&record, &program, 6);
        assert_eq!(lowered.status, CardStatus::Lowered, "{:?}", lowered.card_issue);
        let card = lowered.card.unwrap();
        let conspire = card
            .spell_ability()
            .and_then(|ab| ab.costs.as_ref())
            .map(|c| c.conspire.as_slice())
            .unwrap_or(&[]);
        assert_eq!(
            conspire,
            &[ConspireCostSpec {
                instance_id: "front:conspire:line:2".to_string(),
            }]
        );

        // Negative 1: schema v5 rejects Conspire.
        assert_eq!(
            lower_card_record(&record, &program, 5).status,
            CardStatus::BlockedNative
        );

        // Negative 2: duplicate Conspire instance_id fails closed.
        let mut dup_prog = program.clone();
        let mut dup_ab = conspire_ab.clone();
        dup_ab.key = format!("{ORACLE_ID}:static:front:n3");
        dup_ab.ability_id = "static:front:n3".to_string();
        dup_prog.abilities.push(dup_ab);
        assert_eq!(
            lower_card_record(&record, &dup_prog, 6).status,
            CardStatus::BlockedNative
        );

        // Negative 3: missing capability dependency fails keyword reconciliation closed.
        let mut no_cap_prog = program.clone();
        no_cap_prog.abilities[1].capability_dependencies.clear();
        assert_eq!(
            lower_card_record(&record, &no_cap_prog, 6).status,
            CardStatus::BlockedNative
        );

        // Negative 4: extra handler on the same cast.cost ability cannot be dropped.
        let mut extra_handler_prog = program.clone();
        extra_handler_prog.abilities[1]
            .handlers
            .push(json!({ "handler_id": "unknown.extra.v1" }));
        assert_eq!(
            lower_card_record(&record, &extra_handler_prog, 6).status,
            CardStatus::BlockedNative
        );
    }

    #[test]
    fn resolving_spell_embeds_granted_trigger_body_and_fails_closed_when_missing() {
        let mut record = base_record("Demonic Gifts Fixture", "Instant", Some("{1}{B}"));
        record.colors = vec!["B".to_string()];
        record.color_identity = vec!["B".to_string()];
        record.oracle_text = "Until end of turn, target creature gets +2/+0 and gains \"When this creature dies, return it to the battlefield under its owner's control.\"".to_string();

        let spell_ab = AbilityIR {
            key: format!("{ORACLE_ID}:spell:front"),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            coverage: vec![
                "generated_oracle_ir".to_string(),
                "spell_resolution".to_string(),
                "current_ability_fragment_required".to_string(),
                "temporary-quoted-ability-grant".to_string(),
                "cr-611-continuous-effects".to_string(),
                "cr-115-targets".to_string(),
            ],
            capability_dependencies: vec![
                "continuous.ability.temporary_quoted_grant".to_string(),
                "target.revalidate_resolution".to_string(),
            ],
            target_schema: Some(json!({
                "categories": ["permanent"],
                "count": 1,
                "types_any": ["creature"],
                "zones": ["battlefield"]
            })),
            effects: vec![json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$target.0",
                "power": 2,
                "toughness": 0,
                "schema_version": 9,
                "ability_fragments": [{
                    "kind": "granted_triggered",
                    "value": {
                        "ability_id": "trigger:front:n1:granted",
                        "event": "creature.dies.self",
                        "label": "When this creature dies, return it to the battlefield under its owner's control.",
                        "schema_version": 1,
                        "semantic_key": format!("{ORACLE_ID}:trigger:front:n1:granted")
                    }
                }]
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "temporary-quoted-ability-eot-v1"
            }),
            ..AbilityIR::default()
        };
        let granted_ab = AbilityIR {
            key: format!("{ORACLE_ID}:trigger:front:n1:granted"),
            ability_id: "trigger:front:n1:granted".to_string(),
            face_id: Some("front".to_string()),
            event: "creature.dies.self".to_string(),
            active_zone: "battlefield".to_string(),
            coverage: vec![
                "generated_oracle_ir".to_string(),
                "granted_triggered_ability".to_string(),
                "cr-603-handling-triggered-abilities".to_string(),
                "fixed-typed-event-effect-trigger".to_string(),
                "trigger-event-normalized-zone-change".to_string(),
                "fixed-event-battlefield-return".to_string(),
            ],
            capability_dependencies: vec![
                "trigger.effect.fixed_event".to_string(),
                "trigger.event.normalized_zone_change".to_string(),
                "trigger.placement.apnap".to_string(),
                "zone.change.destination_replacement".to_string(),
                "zone.return.fixed_event_battlefield".to_string(),
            ],
            effects: vec![json!({
                "op": "reanimate",
                "card": "$context.card",
                "controller": "$context.owner",
                "entry_counter": null,
                "expected_zone_change_counter": "$context.card_zone_change_counter",
                "schema_version": 2,
                "source": "$stack",
                "tapped": false
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "fixed-typed-effect-source-death-return-v1"
            }),
            ..AbilityIR::default()
        };

        let mut program = base_program();
        program.faces = vec![FaceIR {
            face_id: "front".to_string(),
            name: "Demonic Gifts Fixture".to_string(),
            type_line: "Instant".to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            oracle_text: record.oracle_text.clone(),
            ..FaceIR::default()
        }];
        program.abilities = vec![spell_ab.clone(), granted_ab];

        let lowered = lower_card_record(&record, &program, 6);
        assert_eq!(lowered.status, CardStatus::Lowered, "{:?}", lowered.card_issue);
        let card = lowered.card.unwrap();
        assert!(
            card.abilities
                .iter()
                .all(|ab| !matches!(ab.kind, AbilityKind::Triggered { .. })),
            "instant must not emit top-level AbilityKind::Triggered"
        );
        let spell = card.spell_ability().expect("spell ability present");
        match &spell.instructions[0] {
            Operation::ModifyTarget { modifier, .. } => {
                assert_eq!(modifier.power, 2);
                assert_eq!(modifier.toughness, 0);
                match &modifier.granted_abilities[0] {
                    GrantedAbility::Triggered {
                        ability_id, body, ..
                    } => {
                        assert_eq!(ability_id, "trigger:front:n1:granted");
                        let embedded = body.as_deref().expect("embedded trigger body");
                        assert_eq!(embedded.id, "trigger:front:n1:granted");
                        assert!(matches!(embedded.kind, AbilityKind::Triggered { .. }));
                    }
                    other => panic!("expected GrantedAbility::Triggered, got {other:?}"),
                }
            }
            other => panic!("expected Operation::ModifyTarget, got {other:?}"),
        }

        // Negative: missing companion trigger body fails closed.
        let mut missing = program.clone();
        missing.abilities = vec![spell_ab];
        assert_eq!(
            lower_card_record(&record, &missing, 6).status,
            CardStatus::BlockedNative
        );
    }

    #[test]
    fn decayed_static_handler_lowers_to_keyword_and_gates_v6() {
        let mut record = base_record("Decayed Fixture", "Creature — Zombie", Some("{B}"));
        record.power = Some("2".to_string());
        record.toughness = Some("2".to_string());
        record.colors = vec!["B".to_string()];
        record.color_identity = vec!["B".to_string()];
        record.keywords = vec!["Decayed".to_string()];
        record.oracle_text = "Decayed".to_string();

        let mut program = base_program();
        program.faces[0].name = record.name.clone();
        program.faces[0].type_line = record.type_line.clone();
        program.faces[0].mana_cost = record.mana_cost.clone();
        program.faces[0].oracle_text = record.oracle_text.clone();
        program.abilities = vec![AbilityIR {
            key: format!("{}:static:front:n1", record.oracle_id),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "continuous".to_string(),
            active_zone: "battlefield".to_string(),
            coverage: vec![
                "generated_oracle_ir".to_string(),
                "runtime_static_handler".to_string(),
                "decayed".to_string(),
            ],
            capability_dependencies: vec!["combat.trigger.decayed".to_string()],
            handlers: vec![json!({
                "event": "continuous",
                "fragment": {
                    "kind": "combat_keyword_trigger",
                    "value": { "amount": 1, "kind": "decayed", "schema_version": 1 }
                },
                "handler_id": "ability.trigger.decayed.v1",
                "schema_version": 1
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "printed-keyword-list-v1"
            }),
            ..AbilityIR::default()
        }];

        let ok = lower_card_record(&record, &program, 6);
        assert_eq!(ok.status, CardStatus::Lowered);
        assert_eq!(ok.card.unwrap().keywords, vec![Keyword::Decayed]);

        // Schema v5 rejects the v6 decayed static handler.
        assert_eq!(
            lower_card_record(&record, &program, 5).status,
            CardStatus::BlockedNative
        );

        // Extra non-decayed coverage tag fails closed.
        let mut bad_cov = program.clone();
        bad_cov.abilities[0].coverage.push("flying".to_string());

        assert_eq!(
            lower_card_record(&record, &bad_cov, 6).status,
            CardStatus::BlockedNative
        );

        program.abilities[0].modes.push(json!({"effects": []}));
        assert_eq!(
            lower_card_record(&record, &program, 6).status,
            CardStatus::BlockedNative
        );
    }

    #[test]
    fn leveler_scoped_printed_keywords_lower_via_bands_and_fail_closed() {
        let mut record = base_record("Leveler Fixture", "Creature — Human Soldier", Some("{W}"));
        record.layout = "leveler".to_string();
        record.power = Some("1".to_string());
        record.toughness = Some("1".to_string());
        let oid = record.oracle_id.clone();
        let bands_ab = AbilityIR {
            key: format!("{oid}:static:front:n2"),
            ability_id: "static:front:n2".to_string(),
            face_id: Some("front".to_string()),
            event: "characteristics.evaluate".to_string(),
            active_zone: "battlefield".to_string(),
            coverage: vec![
                "generated_oracle_ir".to_string(),
                "runtime_static_handler".to_string(),
                "cr-711-leveler-cards".to_string(),
            ],
            capability_dependencies: vec!["continuous.characteristics.leveler_bands".to_string()],
            handlers: vec![json!({
                "handler_id": "continuous.characteristics.leveler-bands.v1",
                "schema_version": 1,
                "event": "characteristics.evaluate",
                "bands": [
                    {
                        "minimum_level": 2,
                        "maximum_level": 6,
                        "power": 3,
                        "toughness": 3,
                        "keywords": ["First strike"],
                        "semantic_keys": [format!("{oid}:static:front:n4")]
                    },
                    {
                        "minimum_level": 7,
                        "maximum_level": null,
                        "power": 4,
                        "toughness": 4,
                        "keywords": ["Double strike"],
                        "semantic_keys": [format!("{oid}:static:front:n7")]
                    }
                ]
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "leveler-bands-v1"
            }),
            ..AbilityIR::default()
        };
        let kw_child = |ab_id: &str, kw: &str| AbilityIR {
            key: format!("{oid}:{ab_id}"),
            ability_id: ab_id.to_string(),
            face_id: Some("front".to_string()),
            event: "continuous".to_string(),
            active_zone: "battlefield".to_string(),
            coverage: vec![
                "generated_oracle_ir".to_string(),
                "activated_ability".to_string(),
                "current_ability_fragment_required".to_string(),
                kw.to_string(),
                "cr-711-leveler-cards".to_string(),
            ],
            capability_dependencies: vec![
                "combat.damage.participation.strike_steps".to_string(),
                "continuous.characteristics.leveler_bands".to_string(),
            ],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "printed-keyword-list-v1"
            }),
            ..AbilityIR::default()
        };
        let mut program = base_program();
        program.faces = vec![FaceIR {
            face_id: "front".to_string(),
            name: record.name.clone(),
            type_line: record.type_line.clone(),
            mana_cost: record.mana_cost.clone(),
            oracle_text: record.oracle_text.clone(),
            ..FaceIR::default()
        }];
        program.abilities = vec![
            bands_ab.clone(),
            kw_child("static:front:n4", "first strike"),
            kw_child("static:front:n7", "double strike"),
        ];

        let lowered = lower_card_record(&record, &program, 6);
        assert_eq!(lowered.status, CardStatus::Lowered, "{:?}", lowered.card_issue);
        let card = lowered.card.unwrap();
        assert!(
            card.keywords.is_empty(),
            "level-gated keywords must not be printed unconditionally: {:?}",
            card.keywords
        );
        let bands = card
            .abilities
            .iter()
            .find_map(|ab| match &ab.kind {
                AbilityKind::QualifiedContinuous { modifier } => modifier.leveler_bands.as_ref(),
                _ => None,
            })
            .expect("leveler_bands preserved");
        assert_eq!(bands.bands[0].keywords, vec![Keyword::FirstStrike]);
        assert_eq!(bands.bands[1].keywords, vec![Keyword::DoubleStrike]);

        let mut printed = record.clone();
        printed.oracle_text = "Level up {W}\nLEVEL 2-6\n3/3\nFirst strike\nLEVEL 7+\n4/4\nDouble strike".into();
        printed.keywords = vec!["First strike".into(), "Double strike".into()];
        let mut scoped = program.clone();
        for (ability, line) in scoped.abilities.iter_mut().zip([2, 4, 7]) {
            ability.provenance["source_span"] = json!({"line":line});
        }
        let projection = lower_card_record(&printed, &scoped, 6);
        assert_eq!(projection.status, CardStatus::Lowered, "{:?}", projection.card_issue);
        assert!(projection.card.unwrap().keywords.is_empty());

        let mut wrong_band = printed.clone();
        wrong_band.oracle_text = wrong_band.oracle_text.replace("LEVEL 7+", "LEVEL 8+");
        assert!(lower_card_record(&wrong_band, &scoped, 6).card.is_none());
        let mut wrong_source = scoped.clone();
        wrong_source.abilities[1].provenance["source_span"] = json!({"line":7});
        assert!(lower_card_record(&printed, &wrong_source, 6).card.is_none());

        // Negative: mismatched keyword fails closed.
        let mut mismatched = program.clone();
        mismatched.abilities[1] = kw_child("static:front:n4", "lifelink");
        assert_eq!(
            lower_card_record(&record, &mismatched, 6).status,
            CardStatus::BlockedNative
        );

        // Negative: unowned semantic_key fails closed.
        let mut unowned = program.clone();
        unowned.abilities[1] = kw_child("static:front:n99", "first strike");
        assert_eq!(
            lower_card_record(&record, &unowned, 6).status,
            CardStatus::BlockedNative
        );

        // Negative: v5 rejects leveler-scoped keywords.
        assert_eq!(
            lower_card_record(&record, &program, 5).status,
            CardStatus::BlockedNative
        );
    }

    #[test]
    fn paid_public_power_double_lowers_the_pinned_single_result() {
        use _np_rules_native::game::artifacts::{
            ActivationTiming, instruction::{MultipliedStat, MultiplyStatsTarget},
        };
        let mut record = base_record("Lookout, Street Fighter", "Legendary Creature — Human", Some("{3}"));
        record.power = Some("2".into());
        record.toughness = Some("2".into());
        record.oracle_text = "{4}: Double Lookout's power until end of turn. Any player may activate this ability.".into();
        let mut program = base_program();
        program.faces[0].name = record.name.clone();
        program.faces[0].type_line = record.type_line.clone();
        program.faces[0].mana_cost = record.mana_cost.clone();
        program.faces[0].power = record.power.clone();
        program.faces[0].toughness = record.toughness.clone();
        program.faces[0].oracle_text = record.oracle_text.clone();
        let key = format!("{ORACLE_ID}:ability:ab1");
        program.abilities.push(AbilityIR {
            key: key.clone(), ability_id: "ability:ab1".into(), face_id: Some("front".into()),
            event: "activate".into(), active_zone: "battlefield".into(), trust_level: "trusted".into(),
            capability_dependencies: ["activation.permission.public_battlefield",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "continuous.resolution.fixed_stat_multiplier"].map(str::to_owned).to_vec(),
            coverage: ["generated_oracle_ir", "activated_ability", "cr-611-continuous-effects",
                "fixed-resolution-stat-multiplier"].map(str::to_owned).to_vec(),
            provenance: json!({"template_id":"fixed-resolution-stat-multiplier-v1","source_span":{"line":1}}),
            cost_schema: Some(json!({
                "choices": [],
                "complex_symbols": [],
                "discard_source": false,
                "energy_payment": 0,
                "exile_source": false,
                "life_payment": 0,
                "loyalty_delta": null,
                "mana": {
                    "B": 0,
                    "C": 0,
                    "G": 0,
                    "GENERIC": 4,
                    "R": 0,
                    "U": 0,
                    "W": 0
                },
                "public_activation": {
                    "schema_version": 1,
                    "timing": "priority"
                },
                "sacrifice_source": false,
                "source_counter_removal_cost": null,
                "tap_source": false,
                "text": "{4}",
                "uncompiled_costs": [],
                "untap_source": false
            })),
            handlers: vec![json!({
                "ability": {
                    "ability_id": "ab1",
                    "activation_conditions": [],
                    "activation_limit": null,
                    "builtin_semantic_key": key,
                    "choices": [],
                    "color_set_mana_output": null,
                    "complex_symbols": [],
                    "cost_text": "{4}",
                    "crew_threshold": null,
                    "discard_source": false,
                    "dynamic_mana_output": null,
                    "effect_text": "Double Lookout's power until end of turn.",
                    "energy_payment": 0,
                    "exile_source": false,
                    "fixed_mana_outputs": [],
                    "generic_reduction_per_legendary_creature": 0,
                    "library_search_types": [],
                    "life_payment": 0,
                    "line_index": 0,
                    "loyalty_delta": null,
                    "mana": {
                        "B": 0,
                        "C": 0,
                        "G": 0,
                        "GENERIC": 4,
                        "R": 0,
                        "U": 0,
                        "W": 0
                    },
                    "mana_ability": false,
                    "mana_spend_restriction": null,
                    "oracle_line": "{4}: Double Lookout's power until end of turn.",
                    "sacrifice_source": false,
                    "schema_version": 1,
                    "sorcery_speed": false,
                    "tap_source": false,
                    "target_schema": null,
                    "uncompiled_costs": [],
                    "untap_source": false,
                    "zones": [
                        "battlefield"
                    ]
                },
                "event": "activate",
                "handler_id": "activation.catalog.pinned.v1",
                "schema_version": 1
            })],
            effects: vec![json!({
                "card": "$source.zone_object",
                "factor": 2,
                "op": "apply_source_characteristics_until_end_of_turn",
                "schema_version": 19,
                "stat": "power"
            })],
            ..AbilityIR::default()
        });
        let lowered = lower_card_record(&record, &program, 6);
        assert_eq!(lowered.status, CardStatus::Lowered, "{:?}", lowered.card_issue);
        let card = lowered.card.unwrap();
        let activation = card.abilities.iter().find(|entry| matches!(entry.kind, AbilityKind::Activated { .. })).unwrap();
        assert!(matches!(&activation.kind, AbilityKind::Activated { activation }
            if activation.timing == ActivationTiming::Priority
                && activation.access == ActivationAccess::BattlefieldAnyPlayer
                && activation.cost.mana.generic == 4 && activation.cost.mana.colored == [0; 6]));
        assert!(activation.targets.is_empty());
        assert_eq!(activation.instructions, [Operation::MultiplyStats {
            target: MultiplyStatsTarget::Source, stat: MultipliedStat::Power, factor: 2, keywords: vec![],
        }]);

        let mut wrong = program.clone();
        wrong.abilities[0].effects[0]["stat"] = json!("toughness");
        assert_eq!(lower_card_record(&record, &wrong, 6).status, CardStatus::BlockedNative);
        let mut wrong = program.clone();
        wrong.abilities[0].cost_schema.as_mut().unwrap()["mana"]["GENERIC"] = json!(3);
        assert_eq!(lower_card_record(&record, &wrong, 6).status, CardStatus::BlockedNative);
    }

    #[test]
    fn ordered_zone_returns_retain_declared_battlefield_and_graveyard_roles() {
        let mut record = base_record("Ordered Return Fixture", "Sorcery", Some("{1}"));
        record.oracle_text = "Return target permanent to its owner's hand. Return target permanent card from your graveyard to your hand.".into();
        let mut program = base_program();
        program.faces[0].type_line = record.type_line.clone();
        program.faces[0].mana_cost = record.mana_cost.clone();
        program.faces[0].oracle_text = record.oracle_text.clone();
        program.abilities.push(AbilityIR {
            key: format!("{ORACLE_ID}:spell:front"),
            ability_id: "spell:front".into(),
            face_id: Some("front".into()),
            event: "resolve".into(),
            active_zone: "stack".into(),
            destination: Some("graveyard".into()),
            trust_level: "trusted".into(),
            provenance: json!({"source_span":{"line":1}}),
            capability_dependencies: vec![
                "permanent.return.owner_hand".into(), "target.revalidate_resolution".into(),
                "card.return.own_graveyard_to_owner_hand".into(),
            ],
            target_schema: Some(json!({"groups":[
                {"categories":["permanent"],"id":"clause_0","min":1,"max":1,"zones":["battlefield"]},
                {"categories":["card"],"id":"clause_1","min":1,"max":1,"owner_relation":"you",
                 "types_any":["artifact","battle","creature","enchantment","land","planeswalker"],"zones":["graveyard"]},
            ]})),
            effects: vec![
                json!({"op":"bounce","card":"$target_group.clause_0.0"}),
                json!({"op":"return_graveyard_card_to_owner_hand","card":"$target_group.clause_1.0"}),
            ],
            ..AbilityIR::default()
        });

        let result = lower_card_record(&record, &program, 6);
        assert_eq!(result.status, CardStatus::Lowered, "{:?}", result.card_issue);
        let spell = &result.card.unwrap().abilities[0];
        assert!(spell.targets.is_empty());
        assert_eq!(spell.target_groups.len(), 2);
        assert_eq!(spell.instructions, [
            Operation::ReturnToHand { target: 0 }, Operation::ReturnToHand { target: 1 },
        ]);

        let mut wrong = program.clone();
        wrong.abilities[0].target_schema.as_mut().unwrap()["groups"][1]["owner_relation"] = json!("any");
        assert_eq!(lower_card_record(&record, &wrong, 6).status, CardStatus::BlockedNative);
        let mut wrong_type = program.clone();
        wrong_type.abilities[0].target_schema.as_mut().unwrap()["groups"][1]["types_any"][1] = json!("sorcery");
        assert_eq!(lower_card_record(&record, &wrong_type, 6).status, CardStatus::BlockedNative);
        let mut wrong = program;
        wrong.abilities[0].effects[1]["card"] = json!("$target_group.clause_0.0");
        assert_eq!(lower_card_record(&record, &wrong, 6).status, CardStatus::BlockedNative);
    }

    #[test]
    fn reanimation_target_routing_retains_optional_trigger_roles() {
        use instructions::zone_moves::uses_graveyard_reanimation_target_group;
        let exact = [
            ("damage.dealt", "zone.reanimate.fixed_target", json!({
                "categories":["card"], "mana_value_max":3, "min":0, "max":1,
                "owner_relation":"any", "types_any":["artifact","battle","creature","enchantment","planeswalker"],
                "types_none":["land"], "zones":["graveyard"],
            }), json!({
                "op":"reanimate","card":"$target.0","controller":"$target.owner.0","tapped":false,
            })),
            ("step.begin", "zone.reanimate.returned_creature_counters", json!({"up_to":2}), json!({
                "op":"reanimate_targets","cards":"$targets","maximum_targets":2,
                "battlefield_controller":"actor","battlefield_tapped":false,"schema_version":3,
            })),
        ];
        for (event, capability, schema, effect) in exact {
            let mut source = AbilityIR {
                event: event.into(), active_zone: "battlefield".into(),
                effects: vec![effect.clone()], capability_dependencies: vec![capability.into()],
                ..AbilityIR::default()
            };
            assert!(uses_graveyard_reanimation_target_group(&schema, &source));
            if event == "damage.dealt" {
                let record = CardRecord::default();
                let program = CardProgram::default();
                let ctx = LoweringContext::new(&record, &program, 6);
                let groups = targets::lower_target_groups(&ctx, &schema).unwrap();
                assert!(matches!(groups.as_slice(), [group] if group.is_optional_nonland_graveyard_permanent()));
                let mut wrong = schema.clone();
                wrong["types_none"] = json!([]);
                let groups = targets::lower_target_groups(&ctx, &wrong).unwrap();
                assert!(matches!(groups.as_slice(), [group] if !group.is_optional_nonland_graveyard_permanent()));
            }
            assert!(!uses_graveyard_reanimation_target_group(&json!({"min":1,"max":1}), &source));
            source.effects.push(effect);
            assert!(!uses_graveyard_reanimation_target_group(&schema, &source));
        }
    }

    #[test]
    fn spell_granted_activation_requires_an_executable_recipient_action() {
        use super::activations::temporary_mana::tests::temporary_land_mana_cases;

        for (input, expected) in temporary_land_mana_cases() {
            let lowered = lower_card_record(&input.record, &input.program, 6);
            assert_eq!(lowered.status, CardStatus::Lowered, "{:?}", lowered.card_issue);
            let card = lowered.card.unwrap();
            assert_eq!(card.abilities.as_slice().len(), 1);
            assert_eq!(card.abilities[0].instructions, [Operation::GrantTemporaryLandMana {
                grant: expected,
            }]);
        }

        // The following quote has the printed grant's scope, but its sibling
        // lacks the executable payment and production descriptors.
        let mut record = base_record("Temporary Mana Grant Fixture", "Instant", Some("{G}"));
        record.oracle_text =
            "Until end of turn, lands you control gain \"{T}: Add one mana of any color.\""
                .to_string();

        let spell_ab = AbilityIR {
            key: format!("{ORACLE_ID}:spell:front"),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            capability_dependencies: vec![
                "continuous.ability.temporary_quoted_grant".to_string(),
                "mana.activated.fixed_output".to_string(),
                "mana.activated.restricted_fixed_output".to_string(),
            ],
            effects: vec![json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "schema_version": 8,
                "predicate": {
                    "zones": ["battlefield"],
                    "controller": "$controller",
                    "types_all": ["land"],
                    "types_any": [],
                    "excluded_types": [],
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "colors_all": [],
                    "colors_any": [],
                    "keywords_all": [],
                    "exclude_ref": null,
                    "include_phased_out": false,
                    "known_to_actor": null,
                    "owner": null,
                    "tapped": null,
                    "token": null
                },
                "ability_fragments": [{
                    "kind": "granted_activated",
                    "value": {
                        "ability_id": "ability:granted:front:n1",
                        "cost_text": "{T}",
                        "effect_text": "Add one mana of any color.",
                        "fixed_mana_outputs": [{"W": 1}, {"U": 1}, {"B": 1}, {"R": 1}, {"G": 1}],
                        "mana": {},
                        "mana_ability": true,
                        "schema_version": 1,
                        "semantic_key": format!("{ORACLE_ID}:ability:granted:front:n1"),
                        "sorcery_speed": false,
                        "tap_source": true
                    }
                }]
            })],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "template_id": "temporary-quoted-ability-eot-v1",
                "source_span": {"line": 1}
            }),
            ..AbilityIR::default()
        };
        let granted_ab = AbilityIR {
            key: format!("{ORACLE_ID}:ability:granted:front:n1"),
            ability_id: "ability:granted:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "activate".to_string(),
            active_zone: "battlefield".to_string(),
            capability_dependencies: vec![
                "mana.activated.fixed_output".to_string(),
                "mana.activated.restricted_fixed_output".to_string(),
            ],
            coverage: vec!["granted_activated_mana_ability".into()],
            trust_level: "trusted".to_string(),
            provenance: json!({
                "face_id": "front",
                "granted_only": true,
                "template_id": "activated-mana-fixed-output-v1",
                "source_span": {"line": 1}
            }),
            ..AbilityIR::default()
        };

        let mut program = base_program();
        program.faces = vec![FaceIR {
            face_id: "front".to_string(),
            name: "Temporary Mana Grant Fixture".to_string(),
            type_line: "Instant".to_string(),
            mana_cost: Some("{G}".to_string()),
            oracle_text: record.oracle_text.clone(),
            ..FaceIR::default()
        }];
        program.abilities = vec![granted_ab.clone(), spell_ab.clone()];

        let lowered = lower_card_record(&record, &program, 6);
        assert_eq!(lowered.status, CardStatus::BlockedNative);
        assert!(lowered.card.is_none());
        assert_eq!(
            lowered.card_issue.as_deref(),
            Some("temporary land mana lacks its exact mana activation"),
        );

        // A sacrifice variant cannot inherit the tap variant's printed grant.
        let mut sacrifice = program.clone();
        let value = &mut sacrifice.abilities[1].effects[0]["ability_fragments"][0]["value"];
        value["schema_version"] = json!(2);
        value["tap_source"] = json!(false);
        value["sacrifice_source"] = json!(true);
        value["cost_text"] = json!("Sacrifice this land");
        value["effect_text"] = json!("Add {B}.");
        value["fixed_mana_outputs"] = json!([{"B": 1}]);
        let result = lower_card_record(&record, &sacrifice, 6);
        assert_eq!(result.status, CardStatus::BlockedNative);
        assert!(result.card.is_none());
        assert_eq!(
            result.card_issue.as_deref(),
            Some("temporary land mana is not its exact printed spell grant"),
        );

        // Negative: without granted_only = true, spell-side activated ability fails closed.
        let mut not_granted_only = granted_ab.clone();
        not_granted_only.provenance = json!({
            "face_id": "front",
            "template_id": "activated-mana-fixed-output-v1"
        });
        let mut bad_program = program.clone();
        bad_program.abilities = vec![not_granted_only, spell_ab.clone()];
        assert_eq!(
            lower_card_record(&record, &bad_program, 6).status,
            CardStatus::BlockedNative
        );

        // Negative: unreferenced companion ability_id fails closed.
        let mut unreferenced = granted_ab;
        unreferenced.ability_id = "ability:granted:front:n99".to_string();
        unreferenced.key = format!("{ORACLE_ID}:ability:granted:front:n99");
        let mut bad_ref_program = program;
        bad_ref_program.abilities = vec![unreferenced, spell_ab];
        assert_eq!(
            lower_card_record(&record, &bad_ref_program, 6).status,
            CardStatus::BlockedNative
        );
    }

    #[test]
    fn resolving_spell_library_destination_maps_shuffle_and_bottom_and_fails_closed() {
        let mut record = base_record("Terminal Library Spell Fixture", "Instant", Some("{1}{U}"));
        record.colors = vec!["U".to_string()];
        record.color_identity = vec!["U".to_string()];
        record.oracle_text = "Target player draws 1 card.".to_string();

        let make_program = |coverage: Vec<&str>, capabilities: Vec<&str>| {
            let spell_ab = AbilityIR {
                key: format!("{ORACLE_ID}:spell:front"),
                ability_id: "spell:front".to_string(),
                face_id: Some("front".to_string()),
                event: "resolve".to_string(),
                active_zone: "stack".to_string(),
                destination: Some("library".to_string()),
                coverage: coverage.into_iter().map(str::to_string).collect(),
                capability_dependencies: capabilities.into_iter().map(str::to_string).collect(),
                target_schema: Some(json!({
                    "categories": ["player"],
                    "count": 1,
                    "player_relation": "any",
                    "zones": ["player"]
                })),
                effects: vec![json!({
                    "op": "draw",
                    "player": "$target.0",
                    "count": 1,
                    "private": true
                })],
                trust_level: "trusted".to_string(),
                provenance: json!({
                    "face_id": "front",
                    "template_id": "terminal-spell-self-shuffle-v1+draw-target-player-v1"
                }),
                ..AbilityIR::default()
            };
            let mut program = base_program();
            program.faces = vec![FaceIR {
                face_id: "front".to_string(),
                name: "Terminal Library Spell Fixture".to_string(),
                type_line: "Instant".to_string(),
                mana_cost: Some("{1}{U}".to_string()),
                oracle_text: record.oracle_text.clone(),
                ..FaceIR::default()
            }];
            program.abilities = vec![spell_ab];
            program
        };

        // Positive: shuffle into owner's library
        let shuffle_prog = make_program(
            vec!["generated_oracle_ir", "spell-resolution-self-shuffle"],
            vec!["zone.shuffle.resolving_spell"],
        );
        let shuffle_res = lower_card_record(&record, &shuffle_prog, 6);
        assert_eq!(shuffle_res.status, CardStatus::Lowered, "{:?}", shuffle_res.card_issue);
        let shuffle_spell = shuffle_res.card.unwrap().spell_ability().expect("spell ability").clone();
        assert_eq!(
            shuffle_spell.instructions.last(),
            Some(&Operation::MoveSourceToOwnerZone {
                destination: Zone::Library,
                position: Some(LibraryPosition::Shuffle),
            })
        );

        // Positive: bottom of owner's library
        let bottom_prog = make_program(
            vec!["generated_oracle_ir", "spell-resolution-self-bottom"],
            vec!["zone.library_bottom.resolving_spell"],
        );
        let bottom_res = lower_card_record(&record, &bottom_prog, 6);
        assert_eq!(bottom_res.status, CardStatus::Lowered, "{:?}", bottom_res.card_issue);
        let bottom_spell = bottom_res.card.unwrap().spell_ability().expect("spell ability").clone();
        assert_eq!(
            bottom_spell.instructions.last(),
            Some(&Operation::MoveSourceToOwnerZone {
                destination: Zone::Library,
                position: Some(LibraryPosition::Bottom),
            })
        );

        // Negative: schema_version < 6 fails closed
        let v5_res = lower_card_record(&record, &shuffle_prog, 5);
        assert_eq!(v5_res.status, CardStatus::BlockedNative);

        // Negative: missing coverage tag fails closed
        let missing_cov = make_program(
            vec!["generated_oracle_ir"],
            vec!["zone.shuffle.resolving_spell"],
        );
        assert_eq!(lower_card_record(&record, &missing_cov, 6).status, CardStatus::BlockedNative);

        // Negative: missing capability tag fails closed
        let missing_cap = make_program(
            vec!["generated_oracle_ir", "spell-resolution-self-shuffle"],
            vec![],
        );
        assert_eq!(lower_card_record(&record, &missing_cap, 6).status, CardStatus::BlockedNative);

        // Negative: mixed shuffle/bottom tags fail closed
        let mixed = make_program(
            vec!["generated_oracle_ir", "spell-resolution-self-shuffle"],
            vec!["zone.library_bottom.resolving_spell"],
        );
        assert_eq!(lower_card_record(&record, &mixed, 6).status, CardStatus::BlockedNative);

        // Negative: both shuffle and bottom tags fail closed
        let both = make_program(
            vec![
                "generated_oracle_ir",
                "spell-resolution-self-shuffle",
                "spell-resolution-self-bottom",
            ],
            vec![
                "zone.shuffle.resolving_spell",
                "zone.library_bottom.resolving_spell",
            ],
        );
        assert_eq!(lower_card_record(&record, &both, 6).status, CardStatus::BlockedNative);
    }
}
