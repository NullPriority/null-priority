use super::{
    AbilityKind, ArtifactError, CardDefinition, CardType, Catalog, ManaColor, PackProvenance,
};
use crate::game::effects::validate_ability_operations;
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};

pub(super) fn write_canonical(value: &Value, bytes: &mut Vec<u8>) -> serde_json::Result<()> {
    match value {
        Value::Object(map) => {
            bytes.push(b'{');
            let mut fields = map.iter().collect::<Vec<_>>();
            fields.sort_unstable_by(|(left, _), (right, _)| left.cmp(right));
            for (index, (key, value)) in fields.into_iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                serde_json::to_writer(&mut *bytes, key)?;
                bytes.push(b':');
                write_canonical(value, bytes)?;
            }
            bytes.push(b'}');
            Ok(())
        }
        Value::Array(values) => {
            bytes.push(b'[');
            for (index, value) in values.iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                write_canonical(value, bytes)?;
            }
            bytes.push(b']');
            Ok(())
        }
        _ => serde_json::to_writer(bytes, value),
    }
}

pub(super) fn validate_provenance(provenance: &PackProvenance) -> Result<(), ArtifactError> {
    if !canonical_hex(&provenance.source_revision, 40)
        || !provenance.compiler_version.starts_with("oracle-ir-v")
        || provenance.card_program_schema_version != 2
        || provenance.profile != "commander_review"
    {
        return Err(ArtifactError::new(
            "Unsupported native card pack source, compiler or profile",
        ));
    }
    for source_hash in [
        &provenance.rules_source_sha256,
        &provenance.oracle_source_sha256,
        &provenance.rulings_source_sha256,
        &provenance.capability_registry_fingerprint,
        &provenance.capability_evidence_fingerprint,
    ] {
        if !canonical_hex(source_hash, 64) {
            return Err(ArtifactError::new(
                "Invalid native card pack provenance digest",
            ));
        }
    }
    Ok(())
}

fn canonical_hex(value: &str, length: usize) -> bool {
    value.len() == length
        && value
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}

fn oracle_id(value: &str) -> bool {
    let mut components = value.split('-');
    [8, 4, 4, 4, 12].into_iter().all(|width| {
        components
            .next()
            .is_some_and(|component| canonical_hex(component, width))
    }) && components.next().is_none()
}

fn unique<T: Ord>(values: &[T]) -> bool {
    values.iter().collect::<BTreeSet<_>>().len() == values.len()
}

pub(super) fn validate_card(card: &CardDefinition) -> Result<(), ArtifactError> {
    let invalid =
        |reason: &str| ArtifactError::new(format!("{} ({}): {reason}", card.name, card.id));
    if card.name.trim().is_empty()
        || !oracle_id(&card.id)
        || !canonical_hex(&card.source.oracle_source_hash, 64)
        || !canonical_hex(&card.source.rulings_source_hash, 64)
        || !canonical_hex(&card.source.card_program_fingerprint, 64)
    {
        return Err(invalid("invalid card identity or source pins"));
    }
    if !unique(&card.card_types)
        || !unique(&card.subtypes)
        || !unique(&card.keywords)
        || !unique(&card.color_identity)
        || card
            .subtypes
            .iter()
            .any(|subtype| subtype.trim().is_empty())
        || card.color_identity.contains(&ManaColor::Colorless)
        || card.card_types.is_empty()
        || card.has_type(CardType::Battle)
        || card.has_type(CardType::Planeswalker)
    {
        return Err(invalid("unsupported or duplicated printed characteristics"));
    }
    let land = card.has_type(CardType::Land);
    let instant_or_sorcery = card.has_type(CardType::Instant) || card.has_type(CardType::Sorcery);
    let creature = card.has_type(CardType::Creature);
    if ((land || instant_or_sorcery) && card.card_types.len() != 1)
        || (card.basic && !land)
        || (creature != card.power.is_some() || creature != card.toughness.is_some())
        || (!creature && !card.keywords.is_empty())
        || card.token
        || land != card.mana_cost.is_none()
    {
        return Err(invalid(
            "unsupported card form, cost, characteristics or token",
        ));
    }

    let mut spell_count = 0;
    let mut static_count = 0;
    let mut mana_count = 0;
    let mut colors = BTreeSet::new();
    for ability in &card.abilities {
        if !ability.id.strip_prefix(&card.id).is_some_and(|suffix| {
            suffix.starts_with(':') && suffix.len() > 1 && !suffix.contains(char::is_control)
        }) || ability.targets.len() > 1
        {
            return Err(invalid("invalid ability key or number of target slots"));
        }
        match ability.kind {
            AbilityKind::Spell => {
                spell_count += 1;
                if ability.instructions.is_empty() == instant_or_sorcery {
                    return Err(invalid("spell instruction body differs from its card form"));
                }
            }
            AbilityKind::Mana { output } => {
                mana_count += 1;
                if !colors.insert(output)
                    || !ability.targets.is_empty()
                    || !ability.instructions.is_empty()
                {
                    return Err(invalid("unsupported or duplicate mana ability"));
                }
            }
            AbilityKind::Triggered { .. } => {
                if land
                    || instant_or_sorcery
                    || !ability.targets.is_empty()
                    || ability.instructions.is_empty()
                {
                    return Err(invalid("unsupported triggered ability form"));
                }
            }
            AbilityKind::Static => {
                static_count += 1;
                if land
                    || instant_or_sorcery
                    || !ability.targets.is_empty()
                    || !ability.instructions.is_empty()
                {
                    return Err(invalid("unsupported static ability form"));
                }
            }
        }
    }
    if spell_count != usize::from(!land)
        || static_count != card.static_modifiers.len()
        || (land && mana_count != 1)
        || mana_count > 1
        || (instant_or_sorcery && card.abilities.len() != 1)
    {
        return Err(invalid("missing or duplicated card-form semantics"));
    }
    if let Some(cost) = card.mana_cost {
        if ManaColor::ALL.into_iter().any(|color| {
            color != ManaColor::Colorless
                && cost.colored[color.index()] > 0
                && !card.color_identity.contains(&color)
        }) {
            return Err(invalid(
                "printed mana cost is inconsistent with its color identity",
            ));
        }
    }
    for modifier in &card.static_modifiers {
        if !modifier.modifier.is_valid() {
            return Err(invalid("invalid static modifier"));
        }
    }
    Ok(())
}

pub(super) fn validate_links_and_decks(catalog: &Catalog) -> Result<(), ArtifactError> {
    for card in catalog.cards() {
        for ability in &card.abilities {
            validate_ability_operations(catalog, ability).map_err(|error| {
                ArtifactError::new(format!("{}: {}: {error}", card.name, ability.id))
            })?;
        }
    }
    let mut names = BTreeSet::new();
    for deck in catalog.decks() {
        let invalid = |reason: &str| ArtifactError::new(format!("Deck {}: {reason}", deck.name));
        if deck.name.trim().is_empty() || !names.insert(&deck.name) {
            return Err(invalid("empty or repeated deck name"));
        }
        if !unique(
            &deck
                .main
                .iter()
                .map(|entry| &entry.card)
                .collect::<Vec<_>>(),
        ) {
            return Err(invalid("repeat quantities belong in a single deck entry"));
        }
        validate_deck(
            catalog,
            &deck.commander,
            deck.main
                .iter()
                .map(|entry| (entry.card.as_str(), usize::from(entry.quantity))),
        )
        .map_err(|error| invalid(&error.to_string()))?;
    }
    Ok(())
}

pub(super) fn validate_deck<'a>(
    catalog: &Catalog,
    commander_id: &str,
    library: impl IntoIterator<Item = (&'a str, usize)>,
) -> Result<(), ArtifactError> {
    let commander = catalog
        .card(commander_id)
        .ok_or_else(|| ArtifactError::new(format!("Unavailable commander {commander_id}")))?;
    if commander.token
        || !commander.legendary
        || !commander.has_type(CardType::Creature)
        || !commander.source.commander_legal
    {
        return Err(ArtifactError::new(
            "Commander must be a legal legendary creature",
        ));
    }
    let mut counts = BTreeMap::new();
    let mut count = 1usize;
    for (id, quantity) in library {
        let card = catalog
            .card(id)
            .ok_or_else(|| ArtifactError::new(format!("Unavailable card {id}")))?;
        if quantity == 0
            || quantity > 99
            || id == commander_id
            || card.token
            || !card.source.commander_legal
        {
            return Err(ArtifactError::new(format!(
                "Unavailable or invalid quantity for card {}",
                card.name
            )));
        }
        if card
            .color_identity
            .iter()
            .any(|color| !commander.color_identity.contains(color))
        {
            return Err(ArtifactError::new(format!("Off-color card {}", card.name)));
        }
        let copies = counts.entry(id).or_insert(0usize);
        *copies += quantity;
        if !card.basic && *copies > 1 {
            return Err(ArtifactError::new(format!(
                "Repeated nonbasic card {}",
                card.name
            )));
        }
        count += quantity;
        if count > 100 {
            return Err(ArtifactError::new(
                "A Commander deck must contain exactly 100 cards",
            ));
        }
    }
    if count != 100 {
        return Err(ArtifactError::new(
            "A Commander deck must contain exactly 100 cards",
        ));
    }
    Ok(())
}
