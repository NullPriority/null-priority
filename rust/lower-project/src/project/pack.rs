//! Pack provenance resolution, deck resolution, and verified pack emission.

use super::*;

fn uniform_metadata_value(
    entries: &[&ProjectedPackCard],
    field_name: &str,
    extract: impl Fn(&ProgramMetadata) -> Option<&str>,
) -> Result<Option<String>, String> {
    let mut seen: Option<String> = None;
    for entry in entries {
        if let Some(value) = extract(&entry.metadata)
            .map(str::trim)
            .filter(|s| !s.is_empty())
        {
            match &seen {
                None => seen = Some(value.to_owned()),
                Some(existing) if existing == value => {}
                Some(existing) => {
                    return Err(format!(
                        "inconsistent `{field_name}` across emitted cards: {existing:?} vs {value:?} (oracle_id={})",
                        entry.row.oracle_id
                    ));
                }
            }
        }
    }
    Ok(seen)
}

pub(super) fn resolve_pack_provenance(
    config: &PackEmitConfig,
    included: &[&ProjectedPackCard],
) -> Result<PackProvenance, String> {
    let input = &config.provenance;
    let source_revision =
        require_hex_field(input.source_revision.as_deref(), "source_revision", 40)?;

    let corpus_compiler = uniform_metadata_value(included, "program.compiler_version", |m| {
        m.compiler_version.as_deref()
    })?;
    let compiler_version = input
        .compiler_version
        .as_deref()
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .map(str::to_owned)
        .or(corpus_compiler)
        .ok_or_else(|| "missing required provenance field `compiler_version`".to_owned())?;
    if !compiler_version.starts_with("oracle-ir-v") {
        return Err(format!(
            "provenance field `compiler_version` must start with \"oracle-ir-v\", got {compiler_version:?}"
        ));
    }

    let card_program_schema_version = input.card_program_schema_version.unwrap_or(2);
    if card_program_schema_version != 2 {
        return Err(format!(
            "provenance field `card_program_schema_version` must be 2, got {card_program_schema_version}"
        ));
    }
    for entry in included {
        if let Some(version) = entry.metadata.schema_version
            && version != 2
        {
            return Err(format!(
                "oracle_id={} has program.schema_version={version}, expected 2",
                entry.row.oracle_id
            ));
        }
    }

    let profile_name = config.profile.name().to_owned();
    if config.schema_version < 3 && config.profile != CapabilityProfile::CommanderReview {
        return Err(format!(
            "schema_version {} only supports profile \"commander_review\", got {profile_name:?}",
            config.schema_version
        ));
    }
    if let Some(explicit_profile) = input
        .profile
        .as_deref()
        .map(str::trim)
        .filter(|s| !s.is_empty())
        && explicit_profile != profile_name
    {
        return Err(format!(
            "provenance field `profile` ({explicit_profile:?}) does not match requested profile ({profile_name:?})"
        ));
    }
    for entry in included {
        if let Some(meta_profile) = entry
            .metadata
            .capability_profile
            .as_deref()
            .map(str::trim)
            .filter(|s| !s.is_empty())
            && meta_profile != profile_name
        {
            return Err(format!(
                "oracle_id={} has program.provenance.capability_profile={meta_profile:?}, expected {profile_name:?}",
                entry.row.oracle_id
            ));
        }
    }

    let rules_source_sha256 = require_hex_field(
        input.rules_source_sha256.as_deref(),
        "rules_source_sha256",
        64,
    )?;
    let oracle_source_sha256 = require_hex_field(
        input.oracle_source_sha256.as_deref(),
        "oracle_source_sha256",
        64,
    )?;
    let rulings_source_sha256 = require_hex_field(
        input.rulings_source_sha256.as_deref(),
        "rulings_source_sha256",
        64,
    )?;

    let corpus_registry = uniform_metadata_value(
        included,
        "program.provenance.capability_registry_fingerprint",
        |m| m.capability_registry_fingerprint.as_deref(),
    )?;
    let capability_registry_fingerprint = require_hex_field(
        input
            .capability_registry_fingerprint
            .as_deref()
            .or(corpus_registry.as_deref()),
        "capability_registry_fingerprint",
        64,
    )?;

    let capability_evidence_fingerprint = require_hex_field(
        input.capability_evidence_fingerprint.as_deref(),
        "capability_evidence_fingerprint",
        64,
    )?;

    let (authoring_inputs_sha256, producer_extension_sha256) = if config.schema_version >= 2 {
        (
            Some(require_hex_field(
                input.authoring_inputs_sha256.as_deref(),
                "authoring_inputs_sha256",
                64,
            )?),
            Some(require_hex_field(
                input.producer_extension_sha256.as_deref(),
                "producer_extension_sha256",
                64,
            )?),
        )
    } else {
        (
            input
                .authoring_inputs_sha256
                .as_deref()
                .map(|v| require_hex_field(Some(v), "authoring_inputs_sha256", 64))
                .transpose()?,
            input
                .producer_extension_sha256
                .as_deref()
                .map(|v| require_hex_field(Some(v), "producer_extension_sha256", 64))
                .transpose()?,
        )
    };

    Ok(PackProvenance {
        source_revision,
        compiler_version,
        card_program_schema_version,
        profile: profile_name,
        rules_source_sha256,
        oracle_source_sha256,
        rulings_source_sha256,
        capability_registry_fingerprint,
        capability_evidence_fingerprint,
        authoring_inputs_sha256,
        producer_extension_sha256,
        profile_receipt: None,
    })
}

pub(super) fn resolve_decks(
    deck_inputs: &[DeckConfigInput],
    profile: CapabilityProfile,
    lowered_by_id: &BTreeMap<String, &ProjectedPackCard>,
) -> Result<(Vec<DeckDefinition>, BTreeSet<String>), String> {
    if !deck_inputs.is_empty() && profile != CapabilityProfile::CommanderReview {
        return Err(format!(
            "decks are only permitted for profile \"commander_review\", got {:?}",
            profile.name()
        ));
    }

    let mut by_name_folded: BTreeMap<String, Vec<&str>> = BTreeMap::new();
    for (oracle_id, entry) in lowered_by_id {
        let folded = entry.row.name.trim().to_ascii_lowercase();
        by_name_folded
            .entry(folded)
            .or_default()
            .push(oracle_id.as_str());
    }

    let resolve_ref = |raw: &str, deck_name: &str, role: &str| -> Result<String, String> {
        let trimmed = raw.trim();
        if trimmed.is_empty() {
            return Err(format!("deck {deck_name:?} has empty {role} reference"));
        }
        if let Some(entry) = lowered_by_id.get(trimmed) {
            return Ok(entry.row.oracle_id.clone());
        }
        let folded = trimmed.to_ascii_lowercase();
        match by_name_folded.get(&folded).map(Vec::as_slice) {
            Some([single]) => Ok((*single).to_owned()),
            Some(many) => Err(format!(
                "deck {deck_name:?} {role} reference {trimmed:?} is ambiguous across oracle_ids {many:?}"
            )),
            None => Err(format!(
                "deck {deck_name:?} {role} reference {trimmed:?} does not match any lowered card"
            )),
        }
    };

    let mut seen_deck_names = BTreeSet::new();
    let mut resolved_decks = Vec::with_capacity(deck_inputs.len());
    let mut referenced_ids = BTreeSet::new();

    for deck in deck_inputs {
        let name = deck.name.trim();
        if name.is_empty() {
            return Err("deck name must not be empty".to_owned());
        }
        if !seen_deck_names.insert(name.to_owned()) {
            return Err(format!("duplicate deck name {name:?}"));
        }
        if deck.main.is_empty() {
            return Err(format!("deck {name:?} has empty `main` list"));
        }

        let commander = resolve_ref(&deck.commander, name, "commander")?;
        referenced_ids.insert(commander.clone());

        let mut seen_main = BTreeSet::new();
        let mut main_entries = Vec::with_capacity(deck.main.len());
        let mut total_main: u32 = 0;

        for entry in &deck.main {
            if !(1..=99).contains(&entry.quantity) {
                return Err(format!(
                    "deck {name:?} entry {:?} has quantity {} outside 1..=99",
                    entry.card, entry.quantity
                ));
            }
            let card_id = resolve_ref(&entry.card, name, "main")?;
            if card_id == commander {
                return Err(format!(
                    "deck {name:?} lists commander {card_id} inside `main`"
                ));
            }
            if !seen_main.insert(card_id.clone()) {
                return Err(format!(
                    "deck {name:?} repeats card {card_id} in `main` (combine quantities into one entry)"
                ));
            }
            total_main += u32::from(entry.quantity);
            referenced_ids.insert(card_id.clone());
            main_entries.push(DeckEntry {
                card: card_id,
                quantity: entry.quantity,
            });
        }

        if total_main != 99 {
            return Err(format!(
                "deck {name:?} `main` must total 99 cards, got {total_main}"
            ));
        }

        resolved_decks.push(DeckDefinition {
            name: name.to_owned(),
            commander,
            main: main_entries,
        });
    }

    Ok((resolved_decks, referenced_ids))
}

/// One checked line can emit a static modifier followed by an attached-goad
/// static. Retain the source coordinates and hash each actual ability separately.
/// This expansion is private to issuance and never changes the stock findings.

/// Assemble, verify via `Catalog::from_json_for`, and serialize a playable `pack.json`.
pub fn emit_verified_pack(
    entries: Vec<ProjectedPackCard>,
    config: &PackEmitConfig,
) -> Result<(Vec<u8>, PackEmitReceipt), String> {
    if !matches!(config.schema_version, 2..=artifacts::PACK_SCHEMA_VERSION) {
        return Err(format!(
            "unsupported pack schema_version {} (expected 2..={})",
            config.schema_version,
            artifacts::PACK_SCHEMA_VERSION
        ));
    }

    let mut by_oracle_id: BTreeMap<String, ProjectedPackCard> = BTreeMap::new();
    for entry in entries {
        let oracle_id = entry.row.oracle_id.clone();
        if let Some(existing) = by_oracle_id.get(&oracle_id) {
            let same_sha = existing.row.definition_sha256 == entry.row.definition_sha256;
            let same_status = existing.row.status == entry.row.status;
            let same_card = match (&existing.card, &entry.card) {
                (Some(left), Some(right)) => {
                    serde_json::to_value(left).ok() == serde_json::to_value(right).ok()
                }
                (None, None) => true,
                _ => false,
            };
            if !same_sha || !same_status || !same_card
                || existing.row.findings != entry.row.findings
                || existing.metadata != entry.metadata
                || serde_json::to_value(&existing.derivatives).ok()
                    != serde_json::to_value(&entry.derivatives).ok()
            {
                return Err(format!(
                    "conflicting duplicate oracle_id {oracle_id} in pack emission input"
                ));
            }
            continue;
        }
        by_oracle_id.insert(oracle_id, entry);
    }

    let mut lowered_by_id: BTreeMap<String, &ProjectedPackCard> = BTreeMap::new();
    let mut blocked_entries: Vec<(String, String)> = Vec::new();
    for (oracle_id, entry) in &by_oracle_id {
        if entry.row.status == CardStatus::Lowered && entry.card.is_some() {
            lowered_by_id.insert(oracle_id.clone(), entry);
        } else {
            let reason = entry
                .row
                .card_issue
                .clone()
                .or_else(|| entry.row.strict_issues.first().cloned())
                .unwrap_or_else(|| format!("{:?}", entry.row.status));
            blocked_entries.push((oracle_id.clone(), reason));
        }
    }

    if !config.allow_partial && config.scope == PackScope::Lowered && !blocked_entries.is_empty() {
        let preview: Vec<String> = blocked_entries
            .iter()
            .take(10)
            .map(|(id, reason)| format!("{id}: {reason}"))
            .collect();
        return Err(format!(
            "pack emission blocked by {} non-lowered card(s) (pass allow_partial to skip): {}",
            blocked_entries.len(),
            preview.join("; ")
        ));
    }

    let (decks, referenced_ids) = resolve_decks(&config.decks, config.profile, &lowered_by_id)?;

    let included: Vec<&ProjectedPackCard> = match config.scope {
        PackScope::Lowered => lowered_by_id.values().copied().collect(),
        PackScope::DecksOnly => {
            if config.decks.is_empty() {
                return Err("pack scope `decks-only` requires at least one deck".to_owned());
            }
            lowered_by_id
                .iter()
                .filter(|(id, _)| referenced_ids.contains(id.as_str()))
                .map(|(_, entry)| *entry)
                .collect()
        }
    };

    if included.is_empty() {
        return Err("pack emission has zero included lowered cards".to_owned());
    }

    let provenance = resolve_pack_provenance(config, &included)?;

    let mut cards: Vec<CardDefinition> = Vec::with_capacity(included.len());
    let mut included_oracle_ids: Vec<String> = Vec::with_capacity(included.len());
    let mut tokens_by_id: BTreeMap<String, (TokenDefinition, Value)> = BTreeMap::new();
    let mut card_slots: Vec<ProjectionCardSlots> = Vec::new();

    for entry in &included {
        let card = entry.card.as_ref().ok_or_else(|| {
            format!(
                "internal error: lowered card {} missing definition",
                entry.row.oracle_id
            )
        })?;
        if card.id != entry.row.oracle_id
            || entry.row.definition_sha256.is_none()
            || entry.row.definition_sha256 != compute_definition_sha256(card)
        {
            return Err(format!("{}: native definition differs from its checked projection", entry.row.oracle_id));
        }
        included_oracle_ids.push(card.id.clone());
        cards.push(card.clone());

        for token in &entry.derivatives {
            let value = serde_json::to_value(token)
                .map_err(|error| format!("failed to serialize token {}: {error}", token.id))?;
            if let Some((_, existing_value)) = tokens_by_id.get(&token.id) {
                if existing_value != &value {
                    return Err(format!(
                        "conflicting duplicate token definition id {:?}",
                        token.id
                    ));
                }
            } else {
                tokens_by_id.insert(token.id.clone(), (token.clone(), value));
            }
        }

        if config.schema_version >= 4 {
            card_slots.push(build_card_slots_for_projection(
                card,
                &entry.row.findings,
                &entry.metadata,
                config.schema_version,
            )?);
        }
    }

    let token_definitions: Vec<TokenDefinition> =
        tokens_by_id.into_values().map(|(token, _)| token).collect();

    let source_slots: Option<ProjectionSourceSlotReceipt> = if config.schema_version >= 4 {
        Some(
            projection::build_source_slot_receipt(config.profile, card_slots)
                .map_err(|error| error.to_string())?,
        )
    } else {
        None
    };

    let (bytes, assembly) = projection::assemble_verified_pack_json(
        config.schema_version,
        config.profile,
        provenance,
        cards,
        token_definitions,
        decks,
        source_slots,
    )
    .map_err(|error| error.to_string())?;

    let mut skipped_oracle_ids = blocked_entries;
    if config.scope == PackScope::DecksOnly {
        for (oracle_id, _) in &lowered_by_id {
            if !referenced_ids.contains(oracle_id.as_str()) {
                skipped_oracle_ids
                    .push((oracle_id.clone(), "excluded by decks-only scope".to_owned()));
            }
        }
        skipped_oracle_ids.sort_by(|left, right| left.0.cmp(&right.0));
    }

    let receipt = PackEmitReceipt {
        fingerprint: assembly.fingerprint,
        schema_version: assembly.schema_version,
        profile: assembly.profile.name().to_owned(),
        cards_included: assembly.cards,
        tokens_included: assembly.token_definitions,
        decks_included: assembly.decks,
        cards_skipped: skipped_oracle_ids.len(),
        included_oracle_ids,
        skipped_oracle_ids,
    };

    Ok((bytes, receipt))
}

