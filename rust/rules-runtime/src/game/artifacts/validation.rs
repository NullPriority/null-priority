use super::continuous::RecipientBinding;
use super::{
    AbilityKind, ActivationResult, ActivationTiming, AdmissionStage, ArtifactError, ArtifactIssue,
    CapabilityProfile, CardDefinition, CardType, Catalog, ControllerRelation, EffectiveStat,
    ManaColor, ObjectPredicate, Operation, Pack, PackProvenance, TargetRequirement,
    TokenDefinition, TriggerEvent, fingerprint, unique,
};
use crate::game::effects::validate_ability_operations;
use crate::game::state::Zone;
use crate::game::wire::ErrorCode;
use serde::Serialize;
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

pub(super) fn validate_provenance(
    provenance: &PackProvenance,
    version: u16,
) -> Result<(), ArtifactError> {
    if !canonical_hex(&provenance.source_revision, 40)
        || !provenance.compiler_version.starts_with("oracle-ir-v")
        || provenance.card_program_schema_version != 2
        || (version < 3 && provenance.profile != "commander_review")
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
    if version >= 2
        && [
            provenance.authoring_inputs_sha256.as_deref(),
            provenance.producer_extension_sha256.as_deref(),
        ]
        .into_iter()
        .any(|digest| !digest.is_some_and(|value| canonical_hex(value, 64)))
    {
        return Err(ArtifactError::new(
            "Versioned card pack requires exact offline authoring and extension pins",
        ));
    }
    Ok(())
}

pub(super) fn profile_program_fingerprint(
    cards: &[CardDefinition],
    profile: CapabilityProfile,
) -> Result<String, ArtifactError> {
    #[derive(Serialize)]
    struct ProfilePrograms<'a> {
        profile: CapabilityProfile,
        programs: Vec<(&'a str, &'a str)>,
    }
    let programs = cards
        .iter()
        .map(|card| {
            (
                card.id.as_str(),
                card.source.card_program_fingerprint.as_str(),
            )
        })
        .collect();
    fingerprint(&ProfilePrograms { profile, programs }, "")
}

pub(super) fn verify_profile_receipt(
    pack: &Pack,
    profile: CapabilityProfile,
) -> Result<(), ArtifactError> {
    if pack.schema_version < 3 {
        if profile != CapabilityProfile::CommanderReview
            || pack.provenance.profile_receipt.is_some()
        {
            return Err(ArtifactError::new(
                "Historical packs have their original Commander review proof only",
            ));
        }
        return Ok(());
    }
    let receipt = pack.provenance.profile_receipt.as_ref().ok_or_else(|| {
        ArtifactError::new("Schema-v3 pack lacks an independently emitted profile receipt")
    })?;
    if receipt.profile != profile
        || receipt.card_programs_sha256 != profile_program_fingerprint(&pack.cards, profile)?
    {
        return Err(ArtifactError::new(
            "CardProgram proof does not bind this exact capability profile",
        ));
    }
    if profile != CapabilityProfile::CommanderReview && !pack.decks.is_empty() {
        return Err(ArtifactError::new(
            "Deck registration is outside this card-only capability profile proof",
        ));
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

fn legacy_kind(ability: &super::AbilityDefinition) -> bool {
    let kind = match &ability.kind {
        AbilityKind::Activated { activation } => match &activation.result {
            ActivationResult::Mana(_) => {
                activation.cost.tap_source
                    && !activation.cost.sacrifice_source
                    && !activation.cost.costs_mana()
            }
            ActivationResult::Stack => true,
        },
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(_),
        }
        | AbilityKind::QualifiedContinuous { .. }
        | AbilityKind::StatDefinition { .. }
        | AbilityKind::Entry { .. } => false,
        AbilityKind::CastCost { modifier } => {
            modifier.quantity.is_none() && !modifier.applies_to_self
        }
        AbilityKind::Continuous { modifier } => {
            !matches!(&modifier.recipients, RecipientBinding::SourceObject { .. })
        }
        _ => true,
    };
    kind && ability.costs.is_none()
        && ability
            .targets
            .iter()
            .all(|target| !matches!(target, TargetRequirement::OwnGraveyard { .. }))
        && ability.instructions.iter().all(|instruction| {
            matches!(
                instruction,
                Operation::Damage { .. }
                    | Operation::DamageTo { .. }
                    | Operation::Draw { .. }
                    | Operation::GainLife { .. }
                    | Operation::ReturnToHand { .. }
                    | Operation::Destroy { .. }
                    | Operation::Exile { .. }
                    | Operation::AddCounters { .. }
                    | Operation::CreateToken {
                        recipient: None,
                        ..
                    }
                    | Operation::CounterStackTarget { .. }
                    | Operation::AttachSource { .. }
                    | Operation::ModifyTarget { .. }
                    | Operation::ModifySelection { .. }
            )
        })
}

pub(super) fn validate_card(card: &CardDefinition, version: u16) -> Result<(), ArtifactError> {
    let invalid =
        |reason: &str| ArtifactError::new(format!("{} ({}): {reason}", card.name, card.id));
    if card.name.trim().is_empty()
        || (!card.token && !oracle_id(&card.id))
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
        || !unique(&card.colors)
        || card
            .subtypes
            .iter()
            .any(|subtype| subtype.trim().is_empty())
        || card.color_identity.contains(&ManaColor::Colorless)
        || card.colors.contains(&ManaColor::Colorless)
        || !card
            .colors
            .iter()
            .all(|color| card.token || card.color_identity.contains(color))
        || card.card_types.is_empty()
        || card.has_type(CardType::Battle)
        || card.has_type(CardType::Planeswalker)
    {
        return Err(invalid("unsupported or duplicated printed characteristics"));
    }
    let land = card.has_type(CardType::Land);
    let instant_or_sorcery = card.has_type(CardType::Instant) || card.has_type(CardType::Sorcery);
    let creature = card.has_type(CardType::Creature);
    let definitions: Vec<_> = card
        .abilities
        .iter()
        .filter_map(|ability| match &ability.kind {
            AbilityKind::StatDefinition { definition } => Some(definition.characteristic),
            _ => None,
        })
        .collect();
    let actual_power = card.power.is_some() ^ definitions.contains(&EffectiveStat::Power);
    let actual_toughness =
        card.toughness.is_some() ^ definitions.contains(&EffectiveStat::Toughness);
    let aura =
        card.has_type(CardType::Enchantment) && card.subtypes.iter().any(|name| name == "aura");
    if aura != card.aura_enchant.is_some() || (version < 3 && card.aura_enchant.is_some()) {
        return Err(invalid(
            "Aura requires a versioned exact Enchant declaration",
        ));
    }
    if let Some(enchant) = &card.aura_enchant {
        if card.card_types != [CardType::Enchantment] || card.subtypes.iter().any(|subtype| {
            matches!(subtype.as_str(), "equipment" | "fortification")
        }) {
            return Err(invalid("unsupported mixed Aura source form"));
        }
        enchant
            .validate(&card.id)
            .map_err(|error| invalid(&error.to_string()))?;
        if card.abilities.iter().any(|ability| ability.id == enchant.ability) {
            return Err(invalid("Enchant source key also names an executable ability"));
        }
        let target = enchant.target_requirement();
        if card
            .spell_ability()
            .is_none_or(|spell| spell.targets.as_slice() != [target])
        {
            return Err(invalid(
                "Aura spell target does not match its exact Enchant declaration",
            ));
        }
    }
    if ((land || instant_or_sorcery) && card.card_types.len() != 1)
        || (card.basic && !land)
        || (creature != actual_power || creature != actual_toughness)
        || definitions.len() > 1
        || (!creature && !card.keywords.is_empty())
        || (land || card.token) != card.mana_cost.is_none()
    {
        return Err(invalid(
            "unsupported card form, cost, characteristics or token",
        ));
    }

    if card.token
        && (card.card_types != [CardType::Creature]
            || card.legendary
            || card.basic
            || card.source.commander_legal
            || !card.color_identity.is_empty()
            || !card.abilities.is_empty())
    {
        return Err(invalid("derivative card must be a closed token template"));
    }

    let mut spell_count = 0;
    let mut mana_count = 0;
    let mut entry_count = 0;
    let mut unit_mana_alternatives = true;
    let equipped_source =
        card.has_type(CardType::Artifact) && card.subtypes.iter().any(|name| name == "equipment");
    let equip_target = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        },
    };
    let has_equip = equipped_source && card.abilities.iter().any(|ability| {
        matches!(&ability.kind, AbilityKind::Activated { activation }
            if activation.timing == ActivationTiming::Sorcery && activation.result == ActivationResult::Stack)
            && ability.targets.as_slice() == std::slice::from_ref(&equip_target)
            && matches!(ability.instructions.as_slice(), [Operation::AttachSource { target: 0 }])
    });
    for ability in &card.abilities {
        if version < 3 && !legacy_kind(ability) {
            return Err(invalid("ability requires a schema-v3 capability proof"));
        }
        if let Some(cost) = &ability.costs {
            if ability.kind != AbilityKind::Spell {
                return Err(invalid(
                    "additional object costs require an admitted spell program",
                ));
            }
            cost.validate()
                .map_err(|error| invalid(&error.to_string()))?;
        }
        if !ability.id.strip_prefix(&card.id).is_some_and(|suffix| {
            suffix.starts_with(':') && suffix.len() > 1 && !suffix.contains(char::is_control)
        }) || ability.targets.len() > 1
        {
            return Err(invalid("invalid ability key or number of target slots"));
        }
        for target in &ability.targets {
            if let TargetRequirement::Object { predicate }
            | TargetRequirement::OwnGraveyard { predicate } = target
            {
                predicate
                    .validate()
                    .map_err(|error| invalid(&error.to_string()))?;
                if matches!(target, TargetRequirement::OwnGraveyard { .. })
                    && (predicate.zones != [Zone::Graveyard]
                        || predicate.controller != ControllerRelation::Any)
                {
                    return Err(invalid(
                        "own-graveyard target requires a stable owner-zone predicate",
                    ));
                }
            }
        }
        match &ability.kind {
            AbilityKind::Spell => {
                spell_count += 1;
                if ability.instructions.is_empty() == instant_or_sorcery {
                    return Err(invalid("spell instruction body differs from its card form"));
                }
            }
            AbilityKind::Activated { activation } => {
                if instant_or_sorcery {
                    return Err(invalid("spell-side activated ability has no admitted source scope"));
                }
                activation.validate().map_err(invalid)?;
                match &activation.result {
                    ActivationResult::Mana(output) => {
                        mana_count += 1;
                        unit_mana_alternatives &= output.unit_alternatives();
                        if !ability.targets.is_empty() || !ability.instructions.is_empty() {
                            return Err(invalid(
                                "mana activation contains a nonmana instruction or target",
                            ));
                        }
                    }
                    ActivationResult::Stack if ability.instructions.is_empty() => {
                        return Err(invalid("activated ability has no executable instructions"));
                    }
                    ActivationResult::Stack => {}
                }
            }
            AbilityKind::Triggered { event } => {
                if instant_or_sorcery || ability.instructions.is_empty() || !event.is_closed() {
                    return Err(invalid("unsupported triggered ability form"));
                }
            }
            AbilityKind::Continuous { modifier } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                modifier
                    .validate()
                    .map_err(|error| invalid(&error.to_string()))?;
                if matches!(
                    &modifier.recipients,
                    RecipientBinding::AttachedObject { .. }
                ) && !has_equip
                    && !aura
                {
                    return Err(invalid(
                        "attached continuous ability requires a complete native Equipment or Aura source",
                    ));
                }
            }
            AbilityKind::CastCost { modifier } => {
                check_static_shell(
                    instant_or_sorcery && !modifier.applies_to_self,
                    ability,
                    &invalid,
                )?;
                modifier.validate().map_err(invalid)?;
                modifier
                    .predicate
                    .validate()
                    .map_err(|error| invalid(&error.to_string()))?;
                if modifier.predicate.zones != [Zone::Stack] {
                    return Err(invalid(
                        "cast cost predicate requires a prospective stack subject",
                    ));
                }
            }
            AbilityKind::DamageRule { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if rule.closed_addition().is_none() {
                    return Err(invalid("unsupported damage replacement rule"));
                }
            }
            AbilityKind::Entry { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                rule.validate()
                    .map_err(|error| invalid(&error.to_string()))?;
                entry_count += 1;
            }
            AbilityKind::StatDefinition { definition } => {
                check_static_shell(instant_or_sorcery || !creature, ability, &invalid)?;
                definition
                    .validate()
                    .map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::QualifiedContinuous { modifier } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                modifier
                    .validate()
                    .map_err(|error| invalid(&error.to_string()))?;
                if matches!(
                    modifier.base.recipients,
                    RecipientBinding::AttachedObject { .. }
                ) && !has_equip
                    && !aura
                {
                    return Err(invalid(
                        "qualified attached modifier lacks complete owning attachment form",
                    ));
                }
            }
        }
        if ability
            .instructions
            .iter()
            .any(|instruction| matches!(instruction, Operation::AttachSource { .. }))
            && (!has_equip
                || !(matches!(&ability.kind, AbilityKind::Activated { activation }
                if activation.timing == ActivationTiming::Sorcery)
                    || version >= 3
                        && matches!(
                            &ability.kind,
                            AbilityKind::Triggered {
                                event: TriggerEvent::SelfEnteredBattlefield
                            }
                        )))
        {
            return Err(invalid(
                "Equip instruction requires an admitted Equipment activation",
            ));
        }
    }
    if spell_count != usize::from(!land && !card.token)
        || (land && mana_count == 0)
        || (mana_count > 1 && !unit_mana_alternatives)
        || entry_count > 1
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
    Ok(())
}

fn check_static_shell(
    spell_only: bool,
    ability: &super::AbilityDefinition,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    if spell_only || !ability.targets.is_empty() || !ability.instructions.is_empty() {
        return Err(invalid("unsupported static ability form"));
    }
    Ok(())
}

pub(super) fn materialize_tokens(
    cards: &[CardDefinition],
    tokens: &[TokenDefinition],
) -> Result<Vec<CardDefinition>, ArtifactError> {
    let parent_cards: BTreeMap<_, _> = cards.iter().map(|card| (card.id.as_str(), card)).collect();
    let mut seen = BTreeSet::new();
    let mut rows = Vec::with_capacity(tokens.len());
    for token in tokens {
        let invalid = |reason: &str| ArtifactError::new(format!("Token {}: {reason}", token.id));
        if !token.validate_shape()
            || !seen.insert(&token.id)
            || parent_cards.contains_key(token.id.as_str())
        {
            return Err(invalid("invalid or duplicate derivative definition"));
        }
        if fingerprint(token, "definition_sha256")? != token.definition_sha256 {
            return Err(invalid("derivative fingerprint mismatch"));
        }
        let parent = parent_cards
            .get(token.parent_card.as_str())
            .ok_or_else(|| invalid("parent Oracle card unavailable"))?;
        let ability = parent
            .abilities
            .iter()
            .find(|ability| ability.id == token.parent_ability)
            .ok_or_else(|| invalid("parent ability unavailable"))?;
        let prefix = format!("token:{}:", token.parent_ability);
        let index: usize = token
            .id
            .strip_prefix(&prefix)
            .and_then(|value| value.parse().ok())
            .ok_or_else(|| invalid("parent instruction position unavailable"))?;
        if ability
            .instructions
            .get(index)
            .and_then(Operation::token_definition)
            != Some(&token.id)
        {
            return Err(invalid(
                "parent instruction does not create this exact derivative",
            ));
        }
        let mut source = parent.source.clone();
        source.commander_legal = false;
        rows.push(CardDefinition {
            id: token.id.clone(),
            name: token.name.clone(),
            card_types: token.card_types.clone(),
            legendary: false,
            basic: false,
            token: true,
            subtypes: token.subtypes.clone(),
            power: Some(token.power),
            toughness: Some(token.toughness),
            keywords: token.keywords.clone(),
            colors: token.colors.clone(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant: None,
            abilities: token.abilities.clone(),
            source,
        });
    }
    for card in cards {
        for ability in &card.abilities {
            for (index, operation) in ability.instructions.iter().enumerate() {
                if let Some(token) = operation.token_definition() {
                    let expected = format!("token:{}:{index}", ability.id);
                    if *token != expected || !seen.contains(token) {
                        return Err(ArtifactError::new(format!(
                            "{}: exact derivative closure missing for {expected}",
                            ability.id
                        )));
                    }
                }
            }
        }
    }
    Ok(rows)
}

pub(super) fn visit_issues(
    catalog: &Catalog,
    mut issue: impl FnMut(ArtifactIssue) -> Result<(), ArtifactError>,
) -> Result<(), ArtifactError> {
    for card in catalog.cards() {
        if let Err(error) = validate_card(card, catalog.schema_version()) {
            issue(ArtifactIssue {
                stage: AdmissionStage::CardDefinition,
                card: Some(card.id.clone()),
                ability: None,
                deck: None,
                code: ErrorCode::InvalidArtifact,
                capability: None,
                detail: error.to_string(),
            })?;
        }
    }
    for card in catalog.cards() {
        for ability in &card.abilities {
            if let Err(error) = validate_ability_operations(catalog, ability) {
                issue(ArtifactIssue {
                    stage: AdmissionStage::Ability,
                    card: Some(card.id.clone()),
                    ability: Some(ability.id.clone()),
                    deck: None,
                    code: error.code,
                    capability: error
                        .unsupported
                        .as_ref()
                        .map(|context| context.capability.clone()),
                    detail: format!("{}: {}: {error}", card.name, ability.id),
                })?;
            }
        }
    }
    let mut names = BTreeSet::new();
    for deck in catalog.decks() {
        let problem = if deck.name.trim().is_empty() || !names.insert(&deck.name) {
            Some("empty or repeated deck name".into())
        } else if !unique(
            &deck
                .main
                .iter()
                .map(|entry| &entry.card)
                .collect::<Vec<_>>(),
        ) {
            Some("repeat quantities belong in a single deck entry".into())
        } else {
            validate_deck(
                catalog,
                &deck.commander,
                deck.main
                    .iter()
                    .map(|entry| (entry.card.as_str(), usize::from(entry.quantity))),
            )
            .err()
            .map(|error| error.to_string())
        };
        if let Some(problem) = problem {
            issue(ArtifactIssue {
                stage: AdmissionStage::Deck,
                card: None,
                ability: None,
                deck: Some(deck.name.clone()),
                code: ErrorCode::InvalidArtifact,
                capability: None,
                detail: format!("Deck {}: {problem}", deck.name),
            })?;
        }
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
