//! Single-card lowering, source-slot provenance extraction, and canonical digest helpers.

use super::*;

pub(super) fn project_one(input: &ProjectionInput, options: &ProjectionOptions) -> ProjectedCardRow {
    project_one_full(input, ProgramMetadata::default(), options).row
}

/// Only the exact granted fragment on the owning face may represent the
/// trigger. Another creature with identical rules text is not evidence.
pub(super) fn token_trigger_source(input: &ProjectionInput, projected: &CardProjection, version: u16) -> Option<TokenTriggerSource> {
    let card = projected.card.as_ref()?;
    let face = &card.secondary_face.as_ref()?.face_id;
    if version != 6 || card.id != input.program.oracle_id || card.id != input.record.oracle_id || card.token { return None; }
    let mut sources = input.program.abilities.iter().filter(|a|
        a.resolved_face_id() == Some(face.as_str()) && a.template_id() == Some("fixed-keyword-firebending-event-effect-v1")
        && a.provenance["granted_only"] == true);
    let source = sources.next()?;
    let line = source.source_line()?;
    if sources.next().is_some() || line == 0 || source.event != "creature.attacks"
        || source.active_zone != "battlefield"
        || source.ability_id != format!("trigger:{face}:n{line}:granted:token:1")
        || source.key != format!("{}:{}",card.id,source.ability_id)
    { return None; }
    let [op] = source.effects.as_slice() else { return None };
    let amount = i32::try_from(op["amount"].as_i64()?).ok()?;
    if !matches!(amount, 1 | 2 | 4) || *op != serde_json::json!({
        "op":"mana", "amount":amount, "color":"R", "player":"$controller",
        "retain_until":"end_of_combat", "source":"$source"
    }) { return None; }
    let mut creators = input.program.abilities.iter().filter(|a|
        a.resolved_face_id() == Some(face.as_str()) && a.event == "activate"
        && a.template_id() == Some("create-fixed-creature-token-v2")
        && a.source_line() == Some(line) && a.provenance["source_span"] == source.provenance["source_span"]);
    let parent = creators.next()?;
    if creators.next().is_some() || parent.active_zone != "battlefield" { return None; }
    let [create] = parent.effects.as_slice() else { return None };
    let [fragment] = create["characteristics"]["ability_fragments"].as_array()?.as_slice() else { return None };
    let value = &fragment["value"];
    if create["op"] != "create_token" || fragment["kind"] != "granted_triggered"
        || value["ability_id"].as_str() != Some(source.ability_id.as_str())
        || value["semantic_key"].as_str() != Some(source.key.as_str())
        || value["event"].as_str() != Some(source.event.as_str())
        || value["label"] != format!("firebending {amount}")
    { return None; }
    let mut tokens = projected.derivatives.iter().filter(|t| t.parent_card == card.id && t.parent_ability == parent.key);
    let token = tokens.next()?;
    if tokens.next().is_some() { return None; }
    let [ability] = token.abilities.as_slice() else { return None };
    let expected = np_lowering::lowering::tokens::ability_fragments::lower_token_granted_triggered(
        version, &token.id, 0, value).ok()?;
    let raw = serde_json::to_value(ability).ok()?;
    if raw != serde_json::to_value(expected).ok()? { return None; }
    Some(TokenTriggerSource {
        key: source.key.clone(), parent: parent.key.clone(), token: token.id.clone(), amount,
        wire_sha256: projection::canonical_json_sha256(&raw, "").ok()?,
    })
}

pub(super) fn derivative_ability_sources(
    input: &ProjectionInput,
    projected: &CardProjection,
    version: u16,
) -> Vec<DerivativeAbilitySource> {
    let Some(card) = projected.card.as_ref() else { return vec![] };
    if version != 6 || card.token || card.id != input.record.oracle_id
        || card.id != input.program.oracle_id
    {
        return vec![];
    }
    let ctx = np_lowering::lowering::context::LoweringContext::new(&input.record, &input.program, version);
    projected.derivatives.iter().flat_map(|token| {
        derivative_creator_sources(input, card, &ctx, token).unwrap_or_default()
    }).collect()
}

fn derivative_creator_sources(
    input: &ProjectionInput,
    card: &CardDefinition,
    ctx: &np_lowering::lowering::context::LoweringContext<'_>,
    token: &TokenDefinition,
) -> Option<Vec<DerivativeAbilitySource>> {
    use DerivativeAbilityKind::{EquipmentAttack, EquipmentEquip, EquipmentEquipAfterAttack,
        EquipmentStatic, SacrificeMana, Triggered};
    if token.subtypes == ["aura", "role"] {
        return role_derivative_sources(input, card, ctx, token);
    }
    let mut parents = input.program.abilities.iter().filter(|ab| ab.key == token.parent_ability);
    let parent = parents.next()?;
    let face = parent.resolved_face_id()?;
    let parent_line = parent.source_line()?;
    if parents.next().is_some() || token.parent_card != card.id
        || parent.key != format!("{}:{}", card.id, parent.ability_id)
    {
        return None;
    }
    let abilities = match &card.secondary_face {
        Some(secondary) if secondary.face_id == face => &secondary.abilities,
        _ if projection::primary_slot_face(card, ctx.schema_version).ok()? == face => &card.abilities,
        _ => return None,
    };
    let creator = abilities.iter().find(|ability| ability.id == parent.key)?;
    if creator.has_mode_shape()
        && let Some((mode, root)) = DerivativeAbilityKind::modal_sacrifice_mana_address(creator, &token.id)
    {
        return modal_sacrifice_mana_source(
            input, ctx, creator, parent, token, mode, root,
        ).map(|proof| vec![proof]);
    }
    let nested = Triggered.graveyard_exile_creator_path(creator, &token.id);
    if token.instruction_path != nested {
        return None;
    }
    let root = Triggered.creator_root(creator, &token.id)
        .or_else(|| SacrificeMana.creator_root(creator, &token.id))
        .or_else(|| EquipmentStatic.creator_root(creator, &token.id))?;
    let creator_ctx = ctx.for_ability(parent).ok()?;
    if matches!(creator.kind, artifacts::AbilityKind::Triggered {
        event: artifacts::TriggerEvent::SelfRoomUnlocked { .. },
    }) && np_lowering::lowering::layouts_extra::lower_room_unlock_trigger(&creator_ctx, parent)
        .ok().flatten().as_ref() != Some(&creator.kind)
    {
        return None;
    }
    let authored = parent.effects.get(root)?;
    let creation = if nested.is_some() {
        if authored["op"] != "exile_public_graveyard_card_for_token"
            || authored["result"]["predicate"] != "committed_creature_card"
            || authored["result"]["schema_version"].as_u64() != Some(1)
        { return None; }
        authored.pointer("/result/token_effect")?
    } else {
        authored
    };
    let fragments = creation.pointer("/characteristics/ability_fragments")?.as_array()?;
    let bindings: Vec<(DerivativeAbilityKind, &Value)> = match fragments.as_slice() {
        [fragment] if fragment["kind"] == "granted_triggered" => vec![(Triggered, fragment)],
        [fragment] if fragment["kind"] == "granted_activated" => vec![(SacrificeMana, fragment)],
        [component, equip] if component["kind"] == "static_component"
            && equip["kind"] == "granted_activated" => vec![(EquipmentStatic, component), (EquipmentEquip, equip)],
        [component, attack, duplicate, equip] if component["kind"] == "static_component"
            && attack["kind"] == "granted_triggered" && duplicate["kind"] == "static_component"
            && duplicate["value"]["semantic_key"] == attack["value"]["semantic_key"]
            && equip["kind"] == "granted_activated" =>
                vec![(EquipmentStatic, component), (EquipmentAttack, attack), (EquipmentEquipAfterAttack, equip)],
        _ => return None,
    };
    if parent.effects.len() != creator.instructions.len()
        || creation["op"] != "create_token" || creation["controller"] != "$controller"
        || !bindings.iter().all(|(role, _)| role.creator_root(creator, &token.id) == Some(root))
    {
        return None;
    }
    let parent_span = &parent.provenance["source_span"];
    let mut sources = Vec::new();
    let sacrifice_mana = matches!(bindings.as_slice(), [(SacrificeMana, _)]);
    for (child, fragment) in bindings {
        let value = &fragment["value"];
        let key = value["semantic_key"].as_str()?;
        let mut siblings = input.program.abilities.iter().filter(|ab| ab.key == key);
        let sibling = siblings.next()?;
        let line = sibling.source_line()?;
        let span = &sibling.provenance["source_span"];
        let expected_event = match child {
            Triggered | EquipmentAttack => value["event"].as_str()?,
            EquipmentStatic => "characteristics.evaluate",
            EquipmentEquip | EquipmentEquipAfterAttack | SacrificeMana => "activate",
            DerivativeAbilityKind::RoleModifier | DerivativeAbilityKind::RoleDeparture => return None,
        };
        if siblings.next().is_some()
            || !child.parent_line_matches(creator, parent_line, line)
            || sibling.resolved_face_id() != Some(face) || sibling.active_zone != "battlefield"
            || sibling.event != expected_event || sibling.provenance["granted_only"] != true
            || sibling.trust_level != "trusted" || sibling.requires_arbiter
            || sibling.ability_id != child.source_ability_id(face, line)
            || key != format!("{}:{}", card.id, sibling.ability_id)
            || (if child == SacrificeMana {
                !sacrifice_mana_child_span(&creator_ctx, parent, sibling)
            } else {
                span["start"].as_u64()? < parent_span["start"].as_u64()?
                    || span["end"].as_u64()? != parent_span["end"].as_u64()?
                    || (line == parent_line && span != parent_span)
            })
            || (child != EquipmentStatic && value["ability_id"].as_str()? != sibling.ability_id)
        {
            return None;
        }
        let index = child.child_index(token, key)?;
        let native = &token.abilities[index];
        if child == SacrificeMana
            && np_lowering::lowering::activations::lower_activation(&ctx.for_ability(sibling).ok()?, sibling)
                .ok().flatten().as_ref() != Some(&native.kind)
        {
            return None;
        }
        if child == Triggered && native.id == format!("{}:triggered:0", token.id)
            && !exact_triggered_derivative_sibling(sibling, native)
        {
            return None;
        }
        sources.push(DerivativeAbilitySource {
            key: key.into(), face: face.into(), line, parent: parent.key.clone(),
            token: token.id.clone(), child,
            wire_sha256: projection::canonical_json_sha256(&token.abilities[index], "").ok()?,
        });
    }
    // Re-enter the same instruction lowering used by the creator, with its
    // original operand and declared target roles. Both emitted wire bodies
    // must match the retained projection.
    let mut derivatives = Vec::new();
    let expected = np_lowering::lowering::instructions::lower_instruction_with_groups(
        &creator_ctx.for_instruction(root), authored, &creator.targets, &creator.target_groups,
        &mut derivatives,
    ).ok()?;
    if sacrifice_mana {
        for (index, (raw, native)) in parent.effects.iter().zip(&creator.instructions).enumerate() {
            if index == root { continue; }
            let mut auxiliaries = Vec::new();
            let companion = np_lowering::lowering::instructions::lower_instruction_with_groups(
                &creator_ctx.for_instruction(index), raw, &creator.targets, &creator.target_groups,
                &mut auxiliaries,
            ).ok()?;
            if companion != *native || !auxiliaries.is_empty() { return None; }
        }
    }
    if expected != creator.instructions[root] || derivatives.as_slice() != std::slice::from_ref(token) {
        return None;
    }
    Some(sources)
}

pub(super) fn printed_front_x(input: &ProjectionInput, version: u16) -> Option<(String, artifacts::ManaCost, u16)> {
    let [front] = input.program.faces.as_slice() else { return None };
    let printed = input.record.mana_cost.as_deref()?;
    if version < 6 || input.record.layout != "normal" || !input.record.faces.is_empty()
        || input.program.oracle_id != input.record.oracle_id || front.face_id != "front"
        || front.mana_cost.as_deref().is_some_and(|other| other != printed)
        || !printed.contains("{X}")
    {
        return None;
    }
    let (ordinary, symbols) = np_lowering::lowering::input::parse_printed_mana_cost(Some(printed)).ok()?;
    let units = np_lowering::lowering::printed_mana::face_x_units(version, &symbols).ok()?;
    (units > 0).then(|| (input.record.oracle_id.clone(), ordinary, units))
}

pub(super) fn front_static_source<'a>(input: &'a ProjectionInput, template: &str, version: u16)
    -> Option<(&'a np_lowering::lowering::input::FaceIR, &'a np_lowering::lowering::input::AbilityIR, u32)>
{
    let [front] = input.program.faces.as_slice() else { return None };
    if version != 6 || input.record.layout != "normal" || !input.record.faces.is_empty()
        || input.program.oracle_id != input.record.oracle_id || front.face_id != "front"
    {
        return None;
    }
    let mut sources = input.program.abilities.iter().filter(|ability| ability.template_id() == Some(template));
    let source = sources.next()?;
    let line = source.source_line().filter(|line| *line != 0)?;
    (sources.next().is_none() && source.resolved_face_id() == Some("front")
        && source.ability_id == format!("static:front:n{line}")
        && source.key == format!("{}:{}", input.record.oracle_id, source.ability_id))
        .then_some((front, source, line))
}

fn verified_multikicker_price(input: &ProjectionInput, version: u16)
    -> Option<(String, u32, artifacts::ManaCost)>
{
    let (front, source, line) = front_static_source(input, "fixed-mana-multikicker-v1", version)?;
    let ctx = np_lowering::lowering::LoweringContext::new(&input.record, &input.program, version).with_face(front);
    let addon = np_lowering::lowering::costs::repeatable_addon(&ctx, source).ok()??;
    Some((source.key.clone(), line, addon.mana))
}

fn verified_partner_source(input: &ProjectionInput, version: u16) -> Option<(String, u32, String)> {
    let (_, source, line) = front_static_source(input, "commander-pairing-eligibility-v1", version)?;
    if source.event != "game.setup" || source.active_zone != "all"
        || source.capability_dependencies != ["format.commander.pairing.partner_with"]
    {
        return None;
    }
    let name = np_lowering::lowering::parse_partner_with_handler(source, &input.record.name).ok()?;
    Some((source.key.clone(), line, name))
}

/// Check the physical single face against the pinned capture before describing
/// an outside-game insert. Never feed the ticket lines into ability lowering.
pub(super) fn project_sticker_sheet(input: &ProjectionInput, version: u16) -> Result<Option<StickerSheet>, String> {
    let record = &input.record;
    if version < 6 || !record.type_line.trim().eq_ignore_ascii_case("stickers") {
        return Ok(None);
    }
    let program = &input.program;
    let [front] = program.faces.as_slice() else {
        return Err("sticker sheet requires exactly one source face".into());
    };
    if program.oracle_id != record.oracle_id
        || record.oracle_id.trim().is_empty()
        || record.name.trim().is_empty()
        || record.layout != "normal"
        || !record.faces.is_empty()
        || record.mana_cost.as_ref().is_some_and(|cost| !cost.is_empty())
        || !program.abilities.is_empty()
        || front.face_id != "front"
        || front.name != record.name
        || front.type_line != record.type_line
        || front.oracle_text != record.oracle_text
        || front.oracle_text_hash.as_deref() != Some(program.oracle_source_hash.as_str())
    {
        return Err("sticker sheet requires its exact outside-game printed source".into());
    }
    StickerSheet::from_printed(&record.oracle_text, &program.oracle_source_hash)
        .map(Some)
        .map_err(|error| error.to_string())
}

/// Read the printed threshold and keyword list independently of the native
/// modifier. The two receipts must agree before the child slot is emitted.
pub(super) fn printed_station_keyword_lines(input: &ProjectionInput, version: u16)
    -> BTreeMap<u32, (u32, BTreeSet<Keyword>)>
{
    if version != 6 || !input.record.faces.is_empty() {
        return BTreeMap::new();
    }
    input.record.oracle_text.lines().enumerate().filter_map(|(index, line)| {
        let (at, text) = line.trim().split_once(" | ")?;
        let minimum = at.strip_suffix('+')?.parse::<u32>().ok().filter(|n| *n > 0)?;
        let mut keywords = BTreeSet::new();
        for word in text.split(',') {
            if !keywords.insert(keyword_from_name(word.trim())?) { return None; }
        }
        let line = u32::try_from(index).ok()?.checked_add(1)?;
        Some((line, (minimum, keywords)))
    }).collect()
}

pub(super) fn project_one_full(
    input: &ProjectionInput,
    metadata: ProgramMetadata,
    options: &ProjectionOptions,
) -> ProjectedPackCard {
    let mut projection: CardProjection =
        lower_card_record(&input.record, &input.program, options.schema_version);
    let mut metadata = metadata;
    metadata.printed_front_x = printed_front_x(input, options.schema_version);
    if projection.card.is_some() {
        match np_lowering::lowering::printed_mana::verified_physical_special_prices(
            &input.record, &input.program, options.schema_version,
        ) {
            Ok(prices) => metadata.printed_special_prices = prices,
            Err(error) => {
                projection.card = None;
                projection.derivatives.clear();
                projection.status = CardStatus::BlockedNative;
                projection.card_issue = Some(error.message);
            }
        }
    }
    metadata.printed_siege = siege::printed_source(input, options.schema_version);
    metadata.multikicker_price = verified_multikicker_price(input, options.schema_version);
    metadata.keyword_cast_price = verified_keyword_cast_price(input, options.schema_version);
    metadata.authored_spell_price = verified_authored_spell_price(input, options.schema_version);
    metadata.bargain_reduction = (|| {
        let (front, source, line) = front_static_source(input, "linked-declared-cost-generic-reduction-v1", options.schema_version)?;
        let context = np_lowering::lowering::LoweringContext::new(&input.record, &input.program, options.schema_version).with_face(front);
        let (_, amount) = np_lowering::lowering::costs::bargain_generic_reduction(&context, source).ok()?;
        Some((source.key.clone(), line, amount))
    })();
    metadata.nonlegendary_partner = verified_partner_source(input, options.schema_version);
    metadata.token_trigger = token_trigger_source(input, &projection, options.schema_version);
    metadata.derivative_abilities = derivative_ability_sources(input, &projection, options.schema_version);
    metadata.station_keyword_lines = printed_station_keyword_lines(input, options.schema_version);
    let mut status = projection.status;
    let mut card_issue = projection.card_issue;
    let sticker_sheet = match project_sticker_sheet(input, options.schema_version) {
        Ok(sheet) => sheet,
        Err(issue) => {
            card_issue = Some(issue);
            None
        }
    };
    let mut strict_issues = Vec::new();
    let mut definition_sha256 = None;
    let derivative_count = projection.derivatives.len();
    let mut retained_card = None;
    let mut retained_derivatives = Vec::new();

    if status == CardStatus::Lowered {
        match projection.card {
            Some(card) => {
                let issues = validate_lowered_card(&card, &projection.derivatives, options);
                if issues.is_empty() {
                    definition_sha256 = compute_definition_sha256(&card);
                    if definition_sha256.is_none() {
                        strict_issues.push(
                            "failed to serialize lowered CardDefinition for canonical SHA-256"
                                .to_owned(),
                        );
                    } else {
                        retained_card = Some(card);
                        retained_derivatives = projection.derivatives;
                    }
                } else {
                    strict_issues = issues;
                }
            }
            None => {
                strict_issues
                    .push("lowered card projection is missing its CardDefinition".to_owned());
            }
        }

        if !strict_issues.is_empty() {
            status = CardStatus::BlockedNative;
            retained_card = None;
            retained_derivatives.clear();
            if card_issue.is_none() {
                card_issue = strict_issues.first().cloned();
            }
        }
    }

    let rejected_native_count = projection
        .findings
        .iter()
        .filter(|finding| finding.status == CardStatus::BlockedNative)
        .count();
    let rejected_upstream_count = projection
        .findings
        .iter()
        .filter(|finding| finding.status == CardStatus::BlockedUpstream)
        .count();
    let (card_level_only, blocker_class) =
        classify_blocker(status, rejected_native_count, rejected_upstream_count);

    let row = ProjectedCardRow {
        oracle_id: input.record.oracle_id.clone(),
        name: input.record.name.clone(),
        commander_legal: input.record.commander_legal,
        status,
        card_issue,
        findings: projection.findings,
        strict_issues,
        definition_sha256,
        sticker_sheet,
        derivative_count,
        rejected_native_count,
        rejected_upstream_count,
        card_level_only,
        blocker_class,
    };

    ProjectedPackCard {
        row,
        card: retained_card,
        derivatives: retained_derivatives,
        metadata,
    }
}

/// Strict single-card validation using `np_card_program::artifacts::projection::visit_card_issues`
/// as the sole source of truth (zero duplicated mirror validators or leaked `Catalog`).
pub(super) fn validate_lowered_card(
    card: &CardDefinition,
    derivatives: &[TokenDefinition],
    options: &ProjectionOptions,
) -> Vec<String> {
    projection::visit_card_issues(card, derivatives, options.schema_version, options.profile)
        .into_iter()
        .map(|issue| issue.detail().to_owned())
        .collect()
}

pub(super) fn compute_definition_sha256(card: &CardDefinition) -> Option<String> {
    serde_json::to_value(card)
        .ok()
        .map(|value| canonical_sha256_hex(&value))
}

pub(crate) fn compute_summary_sha256(summary: &ProjectionSummary) -> String {
    let mut payload =
        serde_json::to_value(summary).expect("ProjectionSummary serializes cleanly to JSON");
    if let Some(object) = payload.as_object_mut() {
        object.remove("sha256");
    }
    canonical_sha256_hex(&payload)
}

pub(crate) fn canonical_sha256_hex(value: &Value) -> String {
    let mut canonical = Vec::new();
    write_canonical_json(value, &mut canonical)
        .expect("writing canonical JSON into a Vec<u8> succeeds");
    sha256_hex(&canonical)
}

fn write_canonical_json(value: &Value, bytes: &mut Vec<u8>) -> serde_json::Result<()> {
    match value {
        Value::Object(map) => {
            bytes.push(b'{');
            let mut fields: Vec<_> = map.iter().collect();
            fields.sort_unstable_by(|(left, _), (right, _)| left.cmp(right));
            for (index, (key, entry)) in fields.into_iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                serde_json::to_writer(&mut *bytes, key)?;
                bytes.push(b':');
                write_canonical_json(entry, bytes)?;
            }
            bytes.push(b'}');
            Ok(())
        }
        Value::Array(items) => {
            bytes.push(b'[');
            for (index, item) in items.iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                write_canonical_json(item, bytes)?;
            }
            bytes.push(b']');
            Ok(())
        }
        _ => serde_json::to_writer(bytes, value),
    }
}

pub(super) fn sha256_hex(bytes: &[u8]) -> String {
    let mut hex = String::with_capacity(64);
    for byte in digest(&SHA256, bytes).as_ref() {
        write!(hex, "{byte:02x}").expect("writing hex bytes into a String succeeds");
    }
    hex
}

pub(super) fn is_lower_hex(value: &str, expected_len: usize) -> bool {
    value.len() == expected_len
        && value
            .bytes()
            .all(|byte| byte.is_ascii_hexdigit() && !byte.is_ascii_uppercase())
}

pub(super) fn require_hex_field(
    value: Option<&str>,
    field_name: &str,
    expected_len: usize,
) -> Result<String, String> {
    let Some(raw) = value.map(str::trim).filter(|s| !s.is_empty()) else {
        return Err(format!("missing required provenance field `{field_name}`"));
    };
    if !is_lower_hex(raw, expected_len) {
        return Err(format!(
            "provenance field `{field_name}` must be {expected_len} lowercase hex characters, got {raw:?}"
        ));
    }
    Ok(raw.to_owned())
}

