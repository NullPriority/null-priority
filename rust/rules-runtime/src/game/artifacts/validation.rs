use super::activation_requirements::AttachmentActivation;
use super::continuous::RecipientBinding;
use super::mana_rider::{ImmediateManaRider, ManaRiderSubject};
use super::quantity::counter_requires_v6;
use super::{
    AbilityKind, ActivationResult, ActivationTiming, AdmissionStage, ArtifactError, ArtifactIssue,
    CapabilityProfile, CardDefinition, CardType, Catalog, ControllerRelation, EffectiveStat,
    ManaColor, ManaCost, ObjectPredicate, Operation, Pack, PackProvenance, TargetRequirement,
    TokenDefinition, TriggerEvent, fingerprint, unique,
};
use crate::game::effects::admission::admit_ability_body;
use crate::game::state::Zone;
use crate::game::wire::ErrorCode;
use serde::Serialize;
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};

const MAX_GRANTED_EQUIP_MANA_VALUE: u32 = 20;
const MAX_HAND_SIZE_ADJUSTMENT: i64 = 100;
const MAX_TRIGGER_MULTIPLIER_ADDITIONAL: u32 = 16;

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

pub(super) fn canonical_hex(value: &str, length: usize) -> bool {
    value.len() == length
        && value
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}

pub(super) fn oracle_id(value: &str) -> bool {
    let mut components = value.split('-');
    [8, 4, 4, 4, 12].into_iter().all(|width| {
        components
            .next()
            .is_some_and(|component| canonical_hex(component, width))
    }) && components.next().is_none()
}

pub(super) fn reject_v6_wire_fields(wire: &serde_json::Value) -> Result<(), ArtifactError> {
    if wire["registered_decks"]
        .as_array()
        .into_iter()
        .flatten()
        .any(|deck| deck.get("commander_pairing").is_some())
    {
        return Err(ArtifactError::new(
            "Authored commander pairing requires schema-v6",
        ));
    }
    let definitions = ["cards", "token_definitions"]
        .into_iter()
        .flat_map(|field| wire[field].as_array().into_iter().flatten());
    for definition in definitions {
        if definition.get("world").is_some() {
            return Err(ArtifactError::new("Printed World requires schema-v6"));
        }
        for ability in definition["abilities"].as_array().into_iter().flatten() {
            if ability.get("mode_count").is_some()
                || ability.get("min_modes").is_some()
                || ability.get("max_modes").is_some()
                || ability.get("allow_repeat_modes").is_some()
                || ability.get("target_groups").is_some()
                || ability["modes"]
                    .as_array()
                    .into_iter()
                    .flatten()
                    .any(|mode| mode.get("target_groups").is_some())
            {
                return Err(ArtifactError::new(
                    "Authored target groups or mode selection count require schema-v6",
                ));
            }
        }
    }
    Ok(())
}

fn legacy_kind(ability: &super::AbilityDefinition) -> bool {
    let kind = match &ability.kind {
        AbilityKind::Activated { activation } => {
            !activation.cost.requires_v6()
                && !activation.access.is_owner_zone_v6()
                && match &activation.result {
                    ActivationResult::Mana(output) => {
                        !output.requires_v6()
                            && activation.cost.tap_source
                            && !activation.cost.sacrifice_source
                            && !activation.cost.costs_mana()
                    }
                    ActivationResult::Stack => true,
                }
        }
        AbilityKind::DamageRule { rule } => !rule.requires_v6(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(_),
        }
        | AbilityKind::QualifiedContinuous { .. }
        | AbilityKind::GraveyardContinuous { .. }
        | AbilityKind::ClassLevelScope { .. }
        | AbilityKind::MaxSpeedScope { .. }
        | AbilityKind::StatDefinition { .. }
        | AbilityKind::CharacteristicDefinition { .. }
        | AbilityKind::ImmediateManaRider { .. }
        | AbilityKind::BlockerRestriction { .. }
        | AbilityKind::AttackTax { .. }
        | AbilityKind::UntapStepRule { .. }
        | AbilityKind::ProhibitOpponentActivationsDuringControllerTurn
        | AbilityKind::ConvertControllerManaLoss { .. }
        | AbilityKind::RetainAllPlayersMana
        | AbilityKind::RetainControllerMana { .. }
        | AbilityKind::TurnStepSkipRule { .. }
        | AbilityKind::DeckConstructionRule { .. }
        | AbilityKind::StaticActionPermission { .. }
        | AbilityKind::CastStaticRule { .. }
        | AbilityKind::StaticCastPaymentGrant { .. }
        | AbilityKind::UntappedSpellManaFloor { .. }
        | AbilityKind::UnlimitedHandSizeAllPlayers
        | AbilityKind::FixedHandSize { .. }
        | AbilityKind::ConditionalFlashKeyword { .. }
        | AbilityKind::ConditionalTriggerGrant { .. } | AbilityKind::ControlledEnchantmentAnimation | AbilityKind::LastLinkedCreature | AbilityKind::OwnedCreatureFlash | AbilityKind::CascadeGrant { .. } | AbilityKind::LinkedOpponentHandSize { .. } | AbilityKind::HandSizeAdjustment { .. }
        | AbilityKind::TriggerMultiplier { .. }
        | AbilityKind::TriggerMultiplierV2 { .. }
        | AbilityKind::TriggerProhibition { .. }
        | AbilityKind::LegendRuleExemption { .. }
        | AbilityKind::CounterProhibition { .. }
        | AbilityKind::ToughnessAssignment { .. }
        | AbilityKind::AssignCombatDamageAsUnblocked
        | AbilityKind::ProhibitArtifactActivations
        | AbilityKind::BattlefieldActivationBan { .. }
        | AbilityKind::PlayerActivationBan { .. }
        | AbilityKind::AllowControlledCreatureBoastTwice
        | AbilityKind::ControllerCannotLose
        | AbilityKind::ControllerCannotWin
        | AbilityKind::AttachedActivationRule { .. }
        | AbilityKind::AttachedGoad { .. }
        | AbilityKind::ExertAsAttacks { .. }
        | AbilityKind::EnlistAsAttacks { .. }
        | AbilityKind::TargetProhibition { .. }
        | AbilityKind::OpponentVentureLimit
        | AbilityKind::ControllerPlayerTargetProtection { .. }
        | AbilityKind::Splice { .. }
        | AbilityKind::TokenCreationReplacement { .. }
        | AbilityKind::LifeReplacement { .. }
        | AbilityKind::ActionPermissionRule { .. }
        | AbilityKind::OpeningHandReveal { .. }
        | AbilityKind::ActivationCost { .. }
        | AbilityKind::Entry { .. }
        | AbilityKind::Ascend
        | AbilityKind::StartYourEngines
        | AbilityKind::AddChosenCreatureTypeToSource
        | AbilityKind::Daybound
        | AbilityKind::Nightbound => false,
        AbilityKind::CastCost { modifier } => {
            modifier.quantity.is_none() && !modifier.applies_to_self && !modifier.requires_v6()
        }
        AbilityKind::Continuous { modifier } => {
            !matches!(&modifier.recipients, RecipientBinding::SourceObject { .. })
                && !modifier.recipients.requires_v6()
        }
        _ => true,
    };
    kind && ability.costs.is_none()
        && ability.modes.is_empty()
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

struct CardTypeFlags {
    land: bool,
    instant_or_sorcery: bool,
    creature: bool,
    aura: bool,
    equipped_source: bool,
}

fn has_subtype(card: &CardDefinition, subtype: &str) -> bool {
    card.subtypes.iter().any(|name| name == subtype)
}

fn has_subtype_ignore_case(card: &CardDefinition, subtype: &str) -> bool {
    card.subtypes
        .iter()
        .any(|name| name.eq_ignore_ascii_case(subtype))
}

fn is_artifact_vehicle(card: &CardDefinition) -> bool {
    card.has_type(CardType::Artifact) && has_subtype(card, "vehicle")
}

fn is_artifact_spacecraft(card: &CardDefinition) -> bool {
    card.has_type(CardType::Artifact) && has_subtype(card, "spacecraft")
}

/// CR 702.85b: under schema-v6, multiple instances of `Keyword::Cascade` may be
/// printed on a single card; all other keywords must remain strictly unique.
fn valid_printed_keywords(keywords: &[super::Keyword], version: u16) -> bool {
    if version < 6 {
        return unique(keywords);
    }
    let mut seen = BTreeSet::new();
    keywords
        .iter()
        .copied()
        .all(|keyword| keyword == super::Keyword::Cascade || seen.insert(keyword))
}

fn check_schema_min(
    version: u16,
    required: u16,
    detail: &str,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    if version < required {
        return Err(invalid(detail));
    }
    Ok(())
}

fn mana_cost_total_value(mana: ManaCost) -> u32 {
    let mut total = u32::from(mana.generic);
    for &amount in &mana.colored {
        total = total.saturating_add(u32::from(amount));
    }
    total
}

fn validate_predicate_versions(
    predicate: &ObjectPredicate,
    version: u16,
    v4_detail: &str,
    v5_detail: &str,
    v6_detail: &str,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    predicate
        .validate()
        .map_err(|error| invalid(&error.to_string()))?;
    if predicate.requires_v4() {
        check_schema_min(version, 4, v4_detail, invalid)?;
    }
    if predicate.requires_v5() {
        check_schema_min(version, 5, v5_detail, invalid)?;
    }
    if predicate.requires_v6() {
        check_schema_min(version, 6, v6_detail, invalid)?;
    }
    Ok(())
}

fn predicate_requires_v5_outside_keywords(predicate: &ObjectPredicate) -> bool {
    predicate.token.is_some()
        || predicate
            .any_of
            .iter()
            .any(predicate_requires_v5_outside_keywords)
}

fn is_ordinary_equip_target_for_version(targets: &[TargetRequirement], version: u16) -> bool {
    let [TargetRequirement::Object { predicate }] = targets else {
        return false;
    };
    let ordinary = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    };
    if *predicate == ordinary {
        return true;
    }
    version >= 6
        && *predicate
            == ObjectPredicate {
                legendary: Some(true),
                ..ordinary
            }
}

fn is_ordinary_equip_target(targets: &[TargetRequirement]) -> bool {
    is_ordinary_equip_target_for_version(targets, 0)
}

fn is_v6_non_creature_keyword_allowed(card: &CardDefinition, keyword: super::Keyword) -> bool {
    // Explicit v6 allowlist of CR keywords that legitimately appear on
    // non-creature permanents or spells. Kept wildcard-safe so concurrent
    // Keyword additions default to rejected on non-creatures.
    let instant_or_sorcery = card.has_type(CardType::Instant) || card.has_type(CardType::Sorcery);
    let vehicle = card.has_type(CardType::Artifact) && has_subtype(card, "vehicle");
    if keyword.allows_dormant_combat(&card.card_types, &card.abilities) {
        return true;
    }
    match keyword {
        super::Keyword::Flash
        | super::Keyword::SplitSecond
        | super::Keyword::Cascade
        | super::Keyword::Storm
        | super::Keyword::Rebound
        | super::Keyword::Changeling
        | super::Keyword::Devoid
        | super::Keyword::Extort
        | super::Keyword::Prowess
        | super::Keyword::Convoke
        | super::Keyword::Delve
        | super::Keyword::Protection
        | super::Keyword::Ward
        | super::Keyword::Hexproof
        | super::Keyword::Shroud
        | super::Keyword::Indestructible
        | super::Keyword::Phasing
        | super::Keyword::Banding
        | super::Keyword::Modular
        | super::Keyword::Sunburst
        | super::Keyword::Persist
        | super::Keyword::Undying => true,
        // CR 702.80a: spells may have wither (e.g. Puncture Blast).
        // CR 301.7b: non-creature Artifact Vehicles may also carry wither.
        super::Keyword::Wither => instant_or_sorcery || vehicle,
        // CR 301.7b: non-creature Artifact Vehicles may carry combat keywords.
        // Kept in exact parity with `lowering::battles_vehicles::is_v6_vehicle_keyword_allowed`.
        super::Keyword::Flying
        | super::Keyword::Vigilance
        | super::Keyword::Menace
        | super::Keyword::Trample
        | super::Keyword::Reach
        | super::Keyword::Haste
        | super::Keyword::FirstStrike
        | super::Keyword::DoubleStrike
        | super::Keyword::Lifelink
        | super::Keyword::Deathtouch
        | super::Keyword::Defender
        | super::Keyword::Skulk
        | super::Keyword::Shadow
        | super::Keyword::Horsemanship
        | super::Keyword::Infect
        | super::Keyword::Toxic => vehicle,
        _ => false,
    }
}

fn validate_keyword_gating(
    card: &CardDefinition,
    creature: bool,
    version: u16,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    // Kept wildcard-safe via predicate helpers so concurrent Keyword additions
    // in program/artifacts do not break exhaustive matching here.
    let non_creature_keyword_rejected = !creature
        && card.keywords.iter().copied().any(|keyword| {
            if version >= 6 {
                !is_v6_non_creature_keyword_allowed(card, keyword)
            } else {
                version < 4
                    || !card.has_type(CardType::Artifact)
                    || keyword != super::Keyword::Indestructible
            }
        });
    let shroud_requires_v4 = version < 4 && card.keywords.contains(&super::Keyword::Shroud);
    let v6_keyword = version < 6
        && card
            .keywords
            .iter()
            .copied()
            .any(super::Keyword::requires_v6);
    if non_creature_keyword_rejected || shroud_requires_v4 || v6_keyword {
        return Err(invalid(
            "unsupported card form, cost, characteristics or token",
        ));
    }
    Ok(())
}

fn validate_card_types(
    card: &CardDefinition,
    version: u16,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<CardTypeFlags, ArtifactError> {
    let land = card.has_type(CardType::Land);
    let instant_or_sorcery = card.has_type(CardType::Instant) || card.has_type(CardType::Sorcery);
    let creature = card.has_type(CardType::Creature);
    let enchantment = card.has_type(CardType::Enchantment);
    let artifact = card.has_type(CardType::Artifact);
    let planeswalker = card.has_type(CardType::Planeswalker);
    let battle = card.has_type(CardType::Battle);
    let kindred = card.has_type(CardType::Kindred);
    let planeswalker_or_battle = planeswalker || battle;
    let aura = enchantment && has_subtype(card, "aura");
    let saga = has_subtype_ignore_case(card, "saga");
    let equipped_source = artifact && has_subtype(card, "equipment");

    if planeswalker_or_battle
        && (version < 6
            || card.token
            || !card
                .abilities
                .iter()
                .any(|ability| !matches!(ability.kind, AbilityKind::Spell)))
    {
        return Err(invalid(
            "planeswalker or battle requires schema-v6 with closed authored abilities",
        ));
    }

    if kindred && (version < 6 || card.token || card.card_types.len() < 2) {
        return Err(invalid(
            "Kindred card type requires schema-v6 and an accompanying card type (CR 308)",
        ));
    }

    // Multi-type permanent combinations:
    // - Instant/Sorcery must remain standalone below schema-v6; under v6 they
    //   may combine with `CardType::Kindred` (CR 308), never with each other or
    //   other permanent types.
    // - Land must remain standalone below schema-v6; under v6 it may combine
    //   with Artifact, Enchantment (e.g. Saga lands), Creature, or Kindred,
    //   never with Instant, Sorcery, Planeswalker, or Battle.
    // - Artifact Creature Enchantment (non-Aura) is permitted when P/T and mana
    //   cost rules are satisfied.
    let invalid_land_combo = land
        && card.card_types.len() > 1
        && (version < 6
            || card.basic
            || card.card_types.iter().any(|card_type| {
                !matches!(
                    card_type,
                    CardType::Land
                        | CardType::Artifact
                        | CardType::Enchantment
                        | CardType::Creature
                        | CardType::Kindred
                )
            }));
    let invalid_spell_combo = instant_or_sorcery
        && ((card.has_type(CardType::Instant) && card.has_type(CardType::Sorcery))
            || card.card_types.iter().any(|card_type| match card_type {
                CardType::Instant | CardType::Sorcery => false,
                CardType::Kindred => version < 6,
                _ => true,
            }));
    let invalid_saga = saga && (version < 6 || card.token || !enchantment);
    if invalid_spell_combo
        || invalid_land_combo
        || (card.basic && !land)
        || (card.snow && (version < 5 || card.token))
        || (card.world && (version < 6 || card.token || card.card_types != [CardType::Enchantment]))
        || invalid_saga
        || if version >= 6 {
            (land || card.token) && card.mana_cost.is_some()
        } else {
            (land || card.token) != card.mana_cost.is_none()
        }
    {
        return Err(invalid(
            "unsupported card form, cost, characteristics or token",
        ));
    }

    validate_saga_final_chapter(card, card.saga_final_chapter, version)?;

    if aura != card.aura_enchant.is_some() || (version < 3 && card.aura_enchant.is_some()) {
        return Err(invalid(
            "Aura requires a versioned exact Enchant declaration",
        ));
    }
    if let Some(enchant) = &card.aura_enchant {
        // CR 308: under schema-v6, an Aura may combine Enchantment with Kindred.
        let valid_aura_types = if version >= 6 {
            card.card_types.contains(&CardType::Enchantment)
                && card
                    .card_types
                    .iter()
                    .all(|card_type| matches!(card_type, CardType::Enchantment | CardType::Kindred))
        } else {
            card.card_types == [CardType::Enchantment]
        };
        if !valid_aura_types
            || card
                .subtypes
                .iter()
                .any(|subtype| matches!(subtype.as_str(), "equipment" | "fortification"))
        {
            return Err(invalid("unsupported mixed Aura source form"));
        }
        enchant
            .validate_for_pack(&card.id, version)
            .map_err(|error| invalid(&error.to_string()))?;
        if card
            .abilities
            .iter()
            .any(|ability| ability.id == enchant.ability)
        {
            return Err(invalid(
                "Enchant source key also names an executable ability",
            ));
        }
        let target = enchant.target_requirement();
        let derivative_role = version >= 6 && card.token && (card.subtypes == ["aura", "role"] || card.subtypes == ["aura"])
            && super::token::is_valid_token_card_for_pack(card, version);
        if !derivative_role && card
            .spell_ability()
            .is_none_or(|spell| spell.targets.as_slice() != [target])
        {
            return Err(invalid(
                "Aura spell target does not match its exact Enchant declaration",
            ));
        }
    }

    Ok(CardTypeFlags {
        land,
        instant_or_sorcery,
        creature,
        aura,
        equipped_source,
    })
}

fn validate_card_header(
    card: &CardDefinition,
    version: u16,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<CardTypeFlags, ArtifactError> {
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
        || !valid_printed_keywords(&card.keywords, version)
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
    {
        return Err(invalid("unsupported or duplicated printed characteristics"));
    }

    let flags = validate_card_types(card, version, invalid)?;
    let definitions: Vec<_> = card
        .abilities
        .iter()
        .filter_map(|ability| match &ability.kind {
            AbilityKind::StatDefinition { definition } => Some(definition.characteristic),
            _ => None,
        })
        .collect();
    let power_definitions = definitions
        .iter()
        .filter(|axis| **axis == EffectiveStat::Power)
        .count();
    let toughness_definitions = definitions
        .iter()
        .filter(|axis| **axis == EffectiveStat::Toughness)
        .count();
    let actual_power = card.power.is_some() ^ (power_definitions == 1);
    let actual_toughness = card.toughness.is_some() ^ (toughness_definitions == 1);
    // CR 301.7b / CR 722.1: non-creature Artifact Vehicles and Spacecraft may have
    // printed or single-axis StatDefinition power/toughness under v6+.
    let vehicle_or_spacecraft_printed_pt = version >= 6
        && (is_artifact_vehicle(card) || is_artifact_spacecraft(card))
        && actual_power
        && actual_toughness;
    let expects_pt = flags.creature || vehicle_or_spacecraft_printed_pt;
    let invalid_definitions = if version >= 6 {
        power_definitions > 1 || toughness_definitions > 1
    } else {
        definitions.len() > 1
    };
    if expects_pt != actual_power || expects_pt != actual_toughness || invalid_definitions {
        return Err(invalid(
            "unsupported card form, cost, characteristics or token",
        ));
    }
    validate_keyword_gating(card, flags.creature, version, invalid)?;

    if card.token && !super::token::is_valid_token_card_for_pack(card, version) {
        return Err(invalid("derivative card must be a closed token template"));
    }
    Ok(flags)
}

fn validate_equip_grant(
    card: &CardDefinition,
    ability: &super::AbilityDefinition,
    grant: &super::continuous::EquipGrant,
    instant_or_sorcery: bool,
    version: u16,
    referenced_granted_equips: &mut BTreeSet<String>,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    check_static_shell(instant_or_sorcery, ability, invalid)?;
    check_schema_min(version, 6, "Equipment grant requires schema-v6", invalid)?;
    if card.token || !ability.has_no_extras() || !ability.target_groups.is_empty() {
        return Err(invalid(
            "Equipment grant requires a non-token static source without extras",
        ));
    }
    grant
        .validate(version)
        .map_err(|error| invalid(&error.to_string()))?;
    if grant.ability == ability.id
        || !grant
            .ability
            .strip_prefix(card.id.as_str())
            .is_some_and(|suffix| {
                suffix.starts_with(':') && suffix.len() > 1 && !suffix.contains(char::is_control)
            })
    {
        return Err(invalid(
            "Equipment grant must reference a distinct sibling granted Equip ability on the same card",
        ));
    }
    if !referenced_granted_equips.insert(grant.ability.clone()) {
        return Err(invalid(
            "duplicate Equipment grant binding targeting the same granted Equip ability",
        ));
    }
    let matching_targets = card
        .abilities
        .iter()
        .filter(|sibling| {
            sibling.id == grant.ability
                && matches!(sibling.kind, AbilityKind::GrantedEquip { .. })
        })
        .count();
    if matching_targets != 1 {
        return Err(invalid(
            "Equipment grant lacks a unique matching GrantedEquip sibling ability",
        ));
    }
    Ok(())
}

fn validate_granted_equip(
    card: &CardDefinition,
    ability: &super::AbilityDefinition,
    activation: &super::ActivationSpec,
    instant_or_sorcery: bool,
    version: u16,
    defined_granted_equips: &mut BTreeSet<String>,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    check_schema_min(
        version,
        6,
        "granted Equip ability requires schema-v6",
        invalid,
    )?;
    if instant_or_sorcery
        || card.token
        || ability.costs.is_some()
        || ability.has_mode_shape()
        || !ability.target_groups.is_empty()
        || !is_ordinary_equip_target(&ability.targets)
        || !matches!(
            ability.instructions.as_slice(),
            [Operation::AttachSource { target: 0 }]
        )
    {
        return Err(invalid(
            "granted Equip ability requires an exact attach-source shell and controlled creature target",
        ));
    }
    let allowed_requirements = activation.requirements.is_empty()
        || activation.requirements
            == super::ActivationRequirements {
                attachment: Some(AttachmentActivation::Equip),
                class_level_equals: None,
                ..super::ActivationRequirements::default()
            };
    if activation.access != super::ActivationAccess::BattlefieldController
        || activation.timing != ActivationTiming::Sorcery
        || activation.result != ActivationResult::Stack
        || activation.cost.tap_source
        || activation.cost.sacrifice_source
        || activation.cost.has_non_mana_payment()
        || activation.spend_restriction.is_some()
        || !allowed_requirements
        || !mana_colors_in_identity(activation.cost.mana, &card.color_identity)
        || mana_cost_total_value(activation.cost.mana) > MAX_GRANTED_EQUIP_MANA_VALUE
    {
        return Err(invalid(
            "granted Equip activation must be a sorcery-speed zero or bounded-cost Equip payment",
        ));
    }
    activation.validate(None).map_err(invalid)?;
    if !defined_granted_equips.insert(ability.id.clone()) {
        return Err(invalid("duplicate granted Equip ability definition"));
    }
    Ok(())
}

fn validate_room_layout(card: &CardDefinition, version: u16) -> Result<(), ArtifactError> {
    let invalid = |reason: &str| ArtifactError::new(format!("{} ({}): {reason}", card.name, card.id));
    let split_room = card.layout == super::CardLayout::Split
        && (card.subtypes.iter().any(|label| label.eq_ignore_ascii_case("room"))
            || card.secondary_face.as_ref().is_some_and(|face|
                face.subtypes.iter().any(|label| label.eq_ignore_ascii_case("room"))));
    if split_room {
        use crate::game::state::RoomDoor;
        let [left, right] = card.printed_room_faces()
            .ok_or_else(|| invalid("Room lacks two exact shared-type faces"))?;
        let secondary = card.secondary_face.as_ref().ok_or_else(|| invalid("Room lacks a right door"))?;
        if version != 6 || card.token || card.aura_enchant.is_some() || secondary.aura_enchant.is_some()
            || card.mana_cost.is_none() || secondary.mana_cost.is_none()
        {
            return Err(invalid("Room requires schema-v6 and two ordinary fixed door prices"));
        }
        for (name, side, programs) in [(left, RoomDoor::Left, &card.abilities),
            (right, RoomDoor::Right, &secondary.abilities)]
        {
            let mut spells = programs.iter().filter(|program| matches!(program.kind, AbilityKind::Spell));
            let spell_id = format!("{}:spell:{name}", card.id);
            if !spells.next().is_some_and(|spell| spell.id == spell_id && spell.has_empty_body()
                && spell.targets.is_empty() && spell.target_groups.is_empty() && spell.costs.is_none())
                || spells.next().is_some()
                || programs.iter().any(|program| matches!(&program.kind,
                    AbilityKind::Entry { .. } | AbilityKind::CastPermission { .. })
                    || matches!(program.kind, AbilityKind::Triggered {
                        event: TriggerEvent::SelfRoomUnlocked { door: Some(actual) },
                    } if actual != side))
            {
                return Err(invalid("Room has an unsupported cast or door ability carrier"));
            }
        }
    } else if card.abilities.iter().chain(card.secondary_face.iter().flat_map(|face| &face.abilities))
        .any(|program| matches!(program.kind, AbilityKind::Triggered { event: TriggerEvent::SelfRoomUnlocked { .. } }))
    {
        return Err(invalid("Room unlock trigger lacks its shared-type definition"));
    }

    Ok(())
}

fn validate_champion_pairs(card: &CardDefinition, version: u16) -> Result<(), &'static str> {
    use super::Operation;
    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};
    use crate::game::state::{ChampionPairKey, ExileLinkLifetime};

    let mut pairs = BTreeMap::<u32, [bool; 2]>::new();
    for ability in &card.abilities {
        for instructions in std::iter::once(ability.instructions.as_slice())
            .chain(ability.modes.iter().map(|mode| mode.instructions.as_slice()))
        {
            let mut malformed = false;
            super::instruction_path::visit_instruction_paths(instructions, |_, operation| {
                let (pair, entering) = match operation {
                    Operation::ChooseChampionExile { pair, .. } => (*pair, true),
                    Operation::ReturnLinkedExiled {
                        lifetime: ExileLinkLifetime::Champion { pair }, .. } => (*pair, false),
                    _ => return,
                };
                let role = if entering { "enter" } else { "leave" };
                let expected_timing = if entering { ZoneTiming::Enter } else { ZoneTiming::Leave };
                let timing_ok = match &ability.kind {
                    AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield } => entering,
                    AbilityKind::Triggered { event } => matches!(event.subscriptions(),
                        [sub] if sub.source == SourceRoster::Battlefield
                            && sub.cardinality == Cardinality::EachMember
                            && sub.limit.is_none() && sub.intervening.is_none()
                            && matches!(&sub.timing, Timing::Zone {
                                transition, subject: SubjectRelation::Source, predicate,
                                token: None, equipped: None, mana_value_at_most: None,
                            } if *transition == expected_timing
                                && *predicate == (ObjectPredicate {
                                    zones: vec![Zone::Battlefield], ..Default::default()
                                }))),
                    _ => false,
                };
                let role_present = &mut pairs.entry(pair.line()).or_default()[usize::from(!entering)];
                if version < 6
                    || card.layout != super::CardLayout::Single
                    || card.secondary_face.is_some()
                    || ChampionPairKey::new(&card.id, pair.line()) != Some(pair)
                    || ability.id != format!("{}:trigger:front:n{}:champion:{role}", card.id, pair.line())
                    || !timing_ok
                    || !ability.targets.is_empty() || !ability.target_groups.is_empty()
                    || ability.costs.is_some() || ability.has_mode_shape()
                    || ability.instructions.as_slice() != std::slice::from_ref(operation)
                    || *role_present
                {
                    malformed = true;
                    return;
                }
                *role_present = true;
            })?;
            if malformed {
                return Err("champion requires an exact independent source entry and departure pair");
            }
        }
    }
    if pairs.values().any(|roles| *roles != [true, true]) {
        return Err("champion is missing its linked source trigger");
    }
    Ok(())
}

pub(super) fn validate_card(card: &CardDefinition, version: u16) -> Result<(), ArtifactError> {
    if card.all_face_abilities().any(|ability| ability.costs.as_ref().and_then(|price| price.gift)
        .is_some_and(|gift| gift.kind == super::cost::GiftKind::Fish)
        && (version != 6 || crate::game::effects::spell_gift::fish_token(ability).is_none()))
    {
        return Err(ArtifactError::new("Fish Gift requires its exact spell and delayed return program"));
    }
    validate_room_layout(card, version)?;
    crate::game::effects::cases::validate_card_roles(card, version)
        .map_err(ArtifactError::new)?;
    if !crate::game::effects::cipher::valid_definition(card, version) {
        return Err(ArtifactError::new(
            "Cipher requires one terminal instant or sorcery encoding and its exact copy trigger",
        ));
    }
    if card.layout == super::CardLayout::Prepare
        && (version < 6 || card.paid_prepared_inset().is_none())
    {
        return Err(ArtifactError::new("Prepared requires an executable paid inset copy cast"));
    }
    use crate::game::state::FaceState;
    let front_transform_name = card.transform_face_programs(FaceState::Front).map(|(name, _)| name);
    validate_face_programs(card, version, false, front_transform_name)?;
    if let Some(face) = &card.secondary_face {
        if version != 6 || card.token || card.layout == super::CardLayout::Single
            || face.face_id.trim().is_empty() || face.face_id.trim() != face.face_id
            || face.face_id.chars().any(char::is_control)
            || face.name.trim().is_empty()
        {
            return Err(ArtifactError::new(format!("{}: invalid secondary face identity", card.id)));
        }
        let back = CardDefinition {
            id: card.id.clone(),
            layout: card.layout,
            secondary_face: None,
            name: face.name.clone(),
            card_types: face.card_types.clone(),
            legendary: face.legendary,
            basic: face.basic,
            snow: face.snow,
            world: face.world,
            token: false,
            subtypes: face.subtypes.clone(),
            power: face.power,
            toughness: face.toughness,
            keywords: face.keywords.clone(),
            colors: face.colors.clone(),
            color_identity: card.color_identity.clone(),
            mana_cost: face.mana_cost,
            aura_enchant: face.aura_enchant.clone(),
            saga_final_chapter: face.saga_final_chapter,
            abilities: face.abilities.clone(),
            source: card.source.clone(),
        };
        // Ordinary transform and flip backs have no spell slot. A Disturb
        // Aura owns a separate, exact enchant-target spell via its front permission.
        let uncastable_back = matches!(card.layout, super::CardLayout::Transform | super::CardLayout::Flip)
            && !proved_disturb_aura_spell(card, face)
            && crate::game::effects::siege_defeat::back_spell(card).is_none();
        let back_transform_name = card.transform_face_programs(FaceState::Back).map(|(name, _)| name);
        validate_face_programs(&back, version, uncastable_back, back_transform_name)?;
    }
    Ok(())
}

pub(super) fn proved_disturb_aura_spell(card: &CardDefinition, back: &super::CardFaceDefinition) -> bool {
    use super::entry::{EntryRule, GraveyardExileScope};
    use super::CastPermission;

    if card.layout != super::CardLayout::Transform || back.mana_cost.is_some() {
        return false;
    }
    let mut permissions = card.abilities.iter().filter_map(|program| match &program.kind {
        AbilityKind::CastPermission {
            permission: CastPermission::Disturb { front_face, back_face, .. },
        } => Some((front_face.as_str(), back_face.as_str())),
        _ => None,
    });
    let Some((front_id, back_id)) = permissions.next() else {
        return false;
    };
    if permissions.next().is_some() || front_id == back_id || back_id != back.face_id
        || !card.spell_ability().is_some_and(|spell| spell.id == format!("{}:spell:{front_id}", card.id))
        || back.abilities.iter().any(|ability| matches!(ability.kind, AbilityKind::CastPermission {
            permission: CastPermission::Disturb { .. }
        }))
    {
        return false;
    }
    let Some(enchant) = back.aura_enchant.as_ref() else {
        return false;
    };
    let back_static_prefix = format!("{}:static:{back_id}:n", card.id);
    let exact_spell = back.abilities.iter().any(|spell| {
        matches!(spell.kind, AbilityKind::Spell)
            && spell.id == format!("{}:spell:{back_id}", card.id)
            && spell.targets == [enchant.target_requirement()]
            && spell.has_empty_body()
            && spell.target_groups.is_empty()
            && spell.costs.is_none()
    });
    let mut replacements = back.abilities.iter().filter(|ability| matches!(ability.kind,
        AbilityKind::Entry { rule: EntryRule::GraveyardExileReplacement {
            scope: GraveyardExileScope::SelfFromAnywhere,
        }}));
    exact_spell
        && enchant.ability.starts_with(&back_static_prefix)
        && replacements.next().is_some_and(|ability| ability.id.starts_with(&back_static_prefix))
        && replacements.next().is_none()
}

fn validate_face_programs(
    card: &CardDefinition,
    version: u16,
    uncastable_back: bool,
    transform_face_name: Option<&str>,
) -> Result<(), ArtifactError> {
    let invalid =
        |reason: &str| ArtifactError::new(format!("{} ({}): {reason}", card.name, card.id));
    let CardTypeFlags {
        land,
        instant_or_sorcery,
        creature,
        aura,
        equipped_source,
    } = validate_card_header(card, version, &invalid)?;
    validate_champion_pairs(card, version).map_err(invalid)?;
    let reveals = card.abilities.iter().filter(|ability|
        matches!(ability.kind, AbilityKind::Entry { rule: super::EntryRule::RevealFirstDraw })).count();
    let draws = card.abilities.iter().filter(|ability|
        matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::FirstDrawRevealed { .. } }))
        .collect::<Vec<_>>();
    if (reveals != 0 || !draws.is_empty())
        && (version != 6 || reveals != 1 || !matches!(draws.as_slice(), [draw]
            if draw.targets.is_empty() && draw.target_groups.is_empty() && !draw.has_mode_shape()
                && draw.costs.is_none() && draw.instructions == [Operation::Draw { amount: 1 }]))
    {
        return Err(invalid("first-draw reveal needs its exact untargeted paired result"));
    }

    if card.deck_construction_rules().filter(|rule| matches!(
        rule.rule, super::DeckConstructionRuleKind::CopyLimit { .. }
    )).count() > 1 {
        return Err(invalid("duplicate deck copy limit"));
    }
    let linked_stats = |modifier: &super::QualifiedContinuousModifier| {
        modifier.recipient_quantity.as_ref().is_some_and(|q| matches!(q.kind,
            super::continuous::RecipientQuantityKind::LinkedExileStats { .. }))
    };
    if card.abilities.iter().any(|ability| match &ability.kind {
        AbilityKind::LastLinkedCreature => true,
        AbilityKind::QualifiedContinuous { modifier } => linked_stats(modifier),
        AbilityKind::QualifiedContinuousGroup { modifiers } => modifiers.iter().any(linked_stats),
        _ => false,
    }) {
        let mut setups = 0;
        for ability in &card.abilities {
            super::instruction_path::visit_instruction_paths(&ability.instructions, |_, op| {
                if matches!(op, super::Operation::LinkedExileSetup {
                    lifetime: crate::game::state::ExileLinkLifetime::LinkedSourceEffect, ..
                }) { setups += 1; }
            }).map_err(invalid)?;
        }
        if setups != 1 {
            return Err(invalid("linked stats require one unambiguous linked exile setup"));
        }
    }
    let dungeon = card.has_type(CardType::Dungeon);
    if dungeon && (version < 6 || !super::dungeon::exact_definition(card)) {
        return Err(invalid("invalid pinned dungeon program"));
    }
    let mut spell_count = 0;
    let mut mana_count = 0;
    let mut entry_axes = BTreeSet::new();
    let mut unit_mana_alternatives = true;
    let mut cast_permissions = Vec::new();
    let mut soulbond_slots = [false, false];
    let mut overload_body = false;
    let mut cleave_body = false;
    let mut awaken_body = false;
    let mut referenced_granted_equips = BTreeSet::new();
    let mut defined_granted_equips = BTreeSet::new();
    let reconfigure = (version >= 6).then(|| reconfigure_pair(card)).flatten();
    let has_equip = equipped_source
        && (card.abilities.iter().any(|ability| {
            ordinary_equip_for_version(ability, version) || verified_v6_equip(ability, version)
        }) || reconfigure.is_some());
    let has_color_designation = card.abilities.iter().any(|ability| {
        matches!(
            ability.kind,
            AbilityKind::Entry {
                rule: super::EntryRule::ChooseColor | super::EntryRule::ChooseColorExcluding { .. }
            }
        )
    });
    let has_creature_type_designation = card.abilities.iter().any(|ability| {
        matches!(
            ability.kind,
            AbilityKind::Entry {
                rule: super::EntryRule::ChooseCreatureType { .. }
            }
        )
    });
    let check_cross_zone = |modifier: &super::QualifiedContinuousModifier| {
        use super::continuous::CrossZoneTypeAddition;
        if !has_creature_type_designation && matches!(modifier.cross_zone_addition(),
            Some(CrossZoneTypeAddition::ChosenCreatureType
                | CrossZoneTypeAddition::ChosenTypeOnSliversOrNontokenCreatures
                | CrossZoneTypeAddition::ChosenTypeOnBattlefieldCreatures))
        {
            return Err(invalid("cross-zone chosen type requires its own entry designation"));
        }
        Ok(())
    };
    let has_bestow = version >= 6
        && card.abilities.iter().any(|ability| {
            matches!(
                ability.kind,
                AbilityKind::CastPermission {
                    permission: super::CastPermission::Bestow { .. }
                }
            )
        });
    let manifest_aura = card.has_manifest_aura_entry(version);
    let has_attachment_form = has_equip || aura || has_bestow;
    let attaches_to_creature = version >= 6
        && equipped_source
        && card.abilities.iter().any(opponent_attachment_activation);
    let attachment_form_for = |binding: &RecipientBinding| {
        match binding {
            RecipientBinding::EnchantedPlayerCreatures { .. } => {
                return aura && card.aura_enchant.as_ref().is_some_and(|enchant| enchant.player.is_some());
            }
            RecipientBinding::EnchantedEquipmentBearer { .. } =>
                return aura && card.aura_enchant.as_ref().is_some_and(|enchant| enchant.player.is_none()),
            RecipientBinding::EquippedCombatCounterpart { .. } => return has_equip,
            _ => {}
        }
        has_attachment_form
            || manifest_aura && matches!(binding, RecipientBinding::AttachedObject { .. })
            || (attaches_to_creature && matches!(
            binding,
            RecipientBinding::AttachedObject { predicate } if *predicate == ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            }
        ))
    };
    let haunt_setup = card.abilities.iter().filter(|program| {
        program.instructions.iter().any(|op| matches!(op, Operation::Haunt { .. }))
    }).count();
    let haunted_death = card.abilities.iter().filter(|program| matches!(program.kind,
        AbilityKind::Triggered { event: TriggerEvent::HauntedPermanentDied })).collect::<Vec<_>>();
    if haunt_setup != 0 || !haunted_death.is_empty() {
        let equivalent_entry = |death: &super::AbilityDefinition| card.abilities.iter().any(|entry| {
            matches!(entry.kind, AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield })
                && (entry.instructions == death.instructions
                    || plain_haunt_token_pair(entry, death).is_some())
                && entry.targets == death.targets
                && entry.target_groups == death.target_groups && entry.modes == death.modes
                && entry.mode_count == death.mode_count && entry.min_modes == death.min_modes
                && entry.max_modes == death.max_modes && entry.allow_repeat_modes == death.allow_repeat_modes
        });
        if version < 6 || card.layout != super::CardLayout::Single || card.token
            || haunt_setup != 1 || !matches!(haunted_death.as_slice(), [death] if equivalent_entry(death))
        {
            return Err(invalid("haunt requires one linked death program matching its entry program"));
        }
    }
    let has_kicker = card
        .spell_ability()
        .is_some_and(|spell| spell.costs.as_ref().is_some_and(|cost| cost.has_kicker()));
    for ability in &card.abilities {
        if version < 3 && !legacy_kind(ability) {
            return Err(invalid("ability requires a schema-v3 capability proof"));
        }
        validate_ability_costs(ability, version, &invalid)?;
        if ability.kind == AbilityKind::Spell
            && let Some(extended) = ability.costs.as_ref().and_then(|cost| cost.extended_mana.as_ref())
        {
            let base = card.mana_cost.ok_or_else(|| invalid("extended printed mana requires a base mana cost"))?;
            if version != 6 || extended.symbols.is_empty() || extended.x_count != 0
                || !extended.colors_within_identity(&card.color_identity)
            {
                return Err(invalid("extended printed mana has an invalid symbol, identity or X binding"));
            }
            super::cost::checked_mana_cost_total_value(base, Some(extended))
                .map_err(|error| invalid(&error.detail))?;
        }
        validate_ability_modes(ability, version, instant_or_sorcery, &invalid)?;
        validate_groups(
            version,
            &ability.targets,
            &ability.target_groups,
            ability.costs.as_ref(),
        )
        .map_err(invalid)?;
        for mode in &ability.modes {
            validate_groups(
                version,
                &mode.targets,
                &mode.target_groups,
                ability.costs.as_ref(),
            )
            .map_err(invalid)?;
        }
        // An Awaken alternate has the ordinary program's targets plus one
        // controlled land. Verify the entire pair before accepting that slot.
        let valid_slots = match &ability.kind {
            AbilityKind::AwakenedSpell { normal_ability, .. } => {
                version >= 6 && card.abilities.iter().any(|normal| {
                    normal.id == *normal_ability && super::awaken::validates_pair(normal, ability)
                })
            }
            _ => super::target_plan::target_slots_within_limit(
                &ability.targets,
                &ability.instructions,
                version,
                4,
            ),
        };
        if !ability.has_valid_id_prefix(&card.id) || !valid_slots
        {
            return Err(invalid("invalid ability key or number of target slots"));
        }
        validate_ability_targets(ability, version, &invalid)?;
        validate_ability_counters(ability, version, &invalid)?;
        validate_ability_amounts(ability, version, &invalid)?;
        match &ability.kind {
            AbilityKind::Spell => {
                spell_count += 1;
                if ability.has_empty_body() == instant_or_sorcery {
                    return Err(invalid("spell instruction body differs from its card form"));
                }
            }
            AbilityKind::OverloadedSpell { mana } => {
                if version < 5
                    || !instant_or_sorcery
                    || ability.instructions.is_empty()
                    || !ability.modes.is_empty()
                    || ability.costs.is_some()
                    || std::mem::replace(&mut overload_body, true)
                    || !mana_colors_in_identity(*mana, &card.color_identity)
                {
                    return Err(invalid("invalid exact V5 alternate Overload spell program"));
                }
            }
            AbilityKind::AwakenedSpell { mana, .. } => {
                if !instant_or_sorcery || std::mem::replace(&mut awaken_body, true)
                    || !mana_colors_in_identity(*mana, &card.color_identity)
                {
                    return Err(invalid("invalid source-correlated Awaken spell program"));
                }
            }
            AbilityKind::CleavedSpell { mana } => {
                if version < 6
                    || !instant_or_sorcery
                    || ability.instructions.is_empty()
                    || !ability.modes.is_empty()
                    || ability.costs.is_some()
                    || std::mem::replace(&mut cleave_body, true)
                    || !mana_colors_in_identity(*mana, &card.color_identity)
                {
                    return Err(invalid("invalid exact V6 alternate Cleave spell program"));
                }
            }
            AbilityKind::CastPermission { permission } => {
                check_static_shell(false, ability, &invalid)?;
                let land_face_down_ok = version >= 6 && permission.is_face_down_permission();
                if version < 5 || (land && !land_face_down_ok) || card.token {
                    return Err(invalid(
                        "cast permission requires a V5 printed spell source",
                    ));
                }
                if version < 6 && permission.requires_v6() {
                    return Err(invalid(
                        "intrinsic counter protection, timing window or alternate cast permission requires schema-v6",
                    ));
                }
                permission.validate().map_err(invalid)?;
                if matches!(permission, super::CastPermission::CommanderFlashback { .. })
                    && (!instant_or_sorcery || card.abilities.iter().filter(|carrier| matches!(&carrier.kind,
                        AbilityKind::CastPermission { permission }
                            if permission.cast_method() == Some(super::CastMethod::Flashback))).count() != 1)
                {
                    return Err(invalid("owned commander reduction requires one bound Flashback route"));
                }
                if matches!(permission, super::CastPermission::Harmonize { .. })
                    && card.harmonize_terms().is_none()
                {
                    return Err(invalid("Harmonize requires one exact fixed or single-X instant or sorcery"));
                }
                if matches!(permission, super::CastPermission::JumpStart)
                    && !card.valid_jump_start_source()
                {
                    return Err(invalid("Jump-start requires a single fixed-price instant or sorcery"));
                }
                let kind = std::mem::discriminant(permission);
                if cast_permissions.contains(&kind) {
                    return Err(invalid("duplicate canonically authored cast permission"));
                }
                cast_permissions.push(kind);
            }
            AbilityKind::ConditionalTriggerGrant { ability: key, condition } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "conditional trigger grant requires schema-v6", &invalid)?;
                condition.validate_stable().map_err(|error| invalid(&error.to_string()))?;
                let Some(AbilityKind::Triggered { event }) = card.abilities.iter()
                    .find(|sibling| &sibling.id == key).map(|sibling| &sibling.kind)
                else { return Err(invalid("conditional trigger grant lost its same-card program")); };
                let supported = match event {
                    super::TriggerEvent::SpellCast { .. }
                    | super::TriggerEvent::SpellCastObserved { .. }
                    | super::TriggerEvent::DiesObserverFiltered { .. } => true,
                    super::TriggerEvent::Subscription(sub) =>
                        sub.source == crate::game::events::SourceRoster::Battlefield
                        && matches!(sub.timing, crate::game::events::Timing::SpellCast { .. }
                            | crate::game::events::Timing::Zone {
                                transition: crate::game::events::ZoneTiming::Dies, ..
                            }
                            | crate::game::events::Timing::ZoneFiltered {
                                transition: crate::game::events::ZoneTiming::Dies, ..
                            }),
                    _ => false,
                };
                if !supported || !matches!(condition, super::quantity::PublicCondition::QuantityAtLeast {
                    subject: super::quantity::ConditionSubject::Source, ..
                }) || card.abilities.iter().filter(|sibling| matches!(&sibling.kind,
                    AbilityKind::ConditionalTriggerGrant { ability, .. } if ability == key)).count() != 1
                {
                    return Err(invalid("unsupported conditional trigger authority"));
                }
            }
            AbilityKind::ControlledEnchantmentAnimation => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "enchantment animation requires schema-v6", &invalid)?;
            }
            AbilityKind::LastLinkedCreature => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 || !creature { return Err(invalid("last linked creature requires a v6 creature")); }
            }
            AbilityKind::CascadeGrant { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 || card.token || !rule.validate() {
                    return Err(invalid("invalid battlefield Cascade grant"));
                }
            }
            AbilityKind::ConditionalFlashKeyword { scope, condition } => {
                check_static_shell(false, ability, &invalid)?;
                if version < 6 || land || card.token || card.secondary_face.is_some()
                    || !matches!(scope, Zone::Battlefield | Zone::Stack)
                    || !super::cast_permissions::conditional_flash_keyword_supported(condition)
                    || card.abilities.iter().filter(|other| matches!(&other.kind,
                        AbilityKind::CastPermission { permission: super::CastPermission::FlashIf {
                            condition: other_condition
                        } } if other_condition == condition)).count() != 1
                    || [Zone::Battlefield, Zone::Stack].iter().any(|expected| {
                        card.abilities.iter().filter(|other| matches!(&other.kind,
                            AbilityKind::ConditionalFlashKeyword { scope, condition: other_condition }
                                if scope == expected && other_condition == condition)).count() != 1
                    })
                {
                    return Err(invalid("conditional Flash requires matching timing and exact live scopes"));
                }
            }
            AbilityKind::OwnedCreatureFlash => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "owned creature flash requires schema-v6", &invalid)?;
            }
            AbilityKind::LinkedOpponentHandSize { amount } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 || *amount != 4 || !card.abilities.iter().any(|entry| matches!(
                    entry.kind, AbilityKind::Entry {
                        rule: super::EntryRule::ChooseOpponent {
                            changes_entry_controller: false,
                            counter_per_controlled_creature: None,
                        }
                    }
                )) {
                    return Err(invalid("fixed maximum requires its same-source chosen opponent"));
                }
            }
            AbilityKind::UnlimitedHandSize => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 5 {
                    return Err(invalid("hand-size authority requires schema-v5"));
                }
            }
            AbilityKind::UnlimitedHandSizeAllPlayers => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "all-player hand-size authority requires schema-v6", &invalid)?;
            }
            AbilityKind::FixedHandSize { maximum } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 || !matches!(*maximum, 2 | 8 | 10 | 20) {
                    return Err(invalid("unsupported fixed cleanup hand limit"));
                }
            }
            AbilityKind::HandSizeAdjustment {
                delta,
                player_scope: _,
            } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "hand-size adjustment requires schema-v6",
                    &invalid,
                )?;
                if *delta == 0
                    || !(-MAX_HAND_SIZE_ADJUSTMENT..=MAX_HAND_SIZE_ADJUSTMENT).contains(delta)
                {
                    return Err(invalid(
                        "hand-size adjustment delta must be non-zero and within bounds",
                    ));
                }
            }
            AbilityKind::TriggerMultiplier {
                additional_count,
                exclude_self: _,
                predicate: _,
            } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "trigger multiplier requires schema-v6",
                    &invalid,
                )?;
                if *additional_count < 1 || *additional_count > MAX_TRIGGER_MULTIPLIER_ADDITIONAL {
                    return Err(invalid(
                        "trigger multiplier additional_count must be between 1 and 16",
                    ));
                }
            }
            AbilityKind::TriggerMultiplierV2 { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "trigger multiplier v2 requires schema-v6",
                    &invalid,
                )?;
                rule.validate().map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::TriggerProhibition { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "trigger prohibition requires schema-v6",
                    &invalid,
                )?;
                rule.validate().map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::StaticActionPermission { permission } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if *permission == crate::game::effects::static_permissions::StaticActionPermission::MayhemOwnLand
                    && (!land || card.token)
                {
                    return Err(invalid("land Mayhem requires a printed land source"));
                }
                check_schema_min(
                    version,
                    6,
                    "static action permission requires schema-v6",
                    &invalid,
                )?;
                crate::game::effects::static_permissions::validate_static_permission(
                    *permission,
                )
                .map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::CastStaticRule { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "static cast rule requires schema-v6",
                    &invalid,
                )?;
                rule.validate().map_err(|e| invalid(e.message()))?;
            }
            AbilityKind::Activated { activation } => {
                if activation.access == super::ActivationAccess::BattlefieldAnyPlayer {
                    use super::ActivationTiming;
                    let valid_result = match activation.timing {
                        ActivationTiming::Priority => (!activation.cost.costs_mana() && matches!(ability.instructions.as_slice(), [
                            Operation::DestroySource,
                            Operation::ScheduleTurnSkip {
                                recipient: super::RecipientRef::Controller,
                                boundary: crate::game::scheduler::SkippableBoundary::NextTurn,
                                count: 1, scope: super::instruction::TurnSkipScope::Next,
                            },
                        ])) || matches!(ability.instructions.as_slice(), [
                            Operation::MultiplyStats {
                                target: super::instruction::MultiplyStatsTarget::Source,
                                stat: super::instruction::MultipliedStat::Power,
                                factor: 2, keywords,
                            }
                        ] if keywords.is_empty()) || matches!(ability.instructions.as_slice(),
                            [Operation::SuppressSourceSelfPrevention { ability: rule }]
                            if matches!(activation.cost.mana.generic, 2 | 3)
                                && card.abilities.iter().any(|candidate|
                                    candidate.id == *rule && matches!(&candidate.kind,
                                        AbilityKind::DamageRule { rule } if rule.is_unconditional_self_prevention()))),
                        ActivationTiming::ActivatorsDrawStep =>
                            ability.instructions == [Operation::Draw { amount: 1 }],
                        ActivationTiming::AnyUpkeep => matches!(ability.instructions.as_slice(), [
                            Operation::RemoveCounters { target: None, count: 1, .. }
                        ]),
                        ActivationTiming::SourceOpponentsSorcery =>
                            ability.instructions == [Operation::DestroySource],
                        _ => false,
                    };
                    if version < 6 || !ability.targets.is_empty() || !ability.target_groups.is_empty()
                        || ability.has_mode_shape() || ability.costs.is_some() || !valid_result
                    {
                        return Err(invalid("public activation does not match its authorized timing and result"));
                    }
                }
                let spell_side_admitted = (version >= 4
                    && activation.access == super::ActivationAccess::CyclingHand)
                    || (version >= 5
                        && activation.access == super::ActivationAccess::OwnGraveyard)
                    || (version >= 6
                        && matches!(
                            activation.access,
                            super::ActivationAccess::GraveyardOwner
                                | super::ActivationAccess::ExileOwner
                                | super::ActivationAccess::HandOwner
                                | super::ActivationAccess::HandOrCommandOwner
                        ));
                if instant_or_sorcery && !spell_side_admitted {
                    return Err(invalid(
                        "spell-side activated ability has no admitted source scope",
                    ));
                }
                activation
                    .validate_for_version(ability.costs.as_ref(), version)
                    .map_err(invalid)?;
                if activation.requirements.mana_life_gain
                    == Some(super::activation_requirements::ManaLifeGain::TwoAfterSourceSacrifice)
                    && (!card.token || !card.subtypes.is_empty()
                        || !super::token::is_exact_ability_token_for_pack(card, version))
                {
                    return Err(invalid("sacrificial mana life gain requires its exact artifact token source"));
                }
                if activation.requirements.pay_mana_of_source_chosen_color
                    || activation.requirements.source_payment == Some(
                        super::activation_requirements::ActivationSourcePayment::CommanderIdentityLife)
                {
                    let draw_count = if activation.requirements.pay_mana_of_source_chosen_color { 2 } else { 1 };
                    if !ability.targets.is_empty() || !ability.target_groups.is_empty()
                        || ability.has_mode_shape() || ability.instructions != [Operation::Draw { amount: draw_count }]
                        || (draw_count == 2 && !has_color_designation)
                    {
                        return Err(invalid("draw payment requires its exact controller result and designation source"));
                    }
                }
                if activation.requirements.local_mana_adjustment.as_ref()
                    .is_some_and(|adjustment| adjustment.scaling.is_target_creature_power())
                {
                    let mut common = activation.requirements.clone();
                    common.local_mana_adjustment = None;
                    common.attachment = common.attachment.filter(|attachment|
                        *attachment != super::activation_requirements::AttachmentActivation::Equip);
                    let creature = matches!(ability.targets.as_slice(), [TargetRequirement::Creature])
                        || matches!(ability.targets.as_slice(), [TargetRequirement::Object { predicate }]
                            if predicate.zones == [Zone::Battlefield]
                                && (predicate.types_any == [CardType::Creature]
                                    || predicate.types_all.contains(&CardType::Creature)));
                    if !creature || !ability.target_groups.is_empty() || ability.has_mode_shape()
                        || ability.costs.is_some() || !common.is_empty()
                        || activation.access != super::ActivationAccess::BattlefieldController
                        || activation.result != ActivationResult::Stack || activation.spend_restriction.is_some()
                        || activation.cost.has_non_mana_payment()
                        || activation.cost.discard_source || activation.cost.exile_source
                        || activation.cost.untap_source || activation.cost.sacrifice_source
                    {
                        return Err(invalid("target power price requires one independent battlefield creature target and a fixed mana price"));
                    }
                }
                if activation.requirements.source_payment == Some(
                    super::activation_requirements::ActivationSourcePayment::PlaceMinusOneMinusOne,
                ) && (!card.card_types.contains(&CardType::Creature)
                    || !ability.targets.is_empty()
                    || !ability.target_groups.is_empty()
                    || ability.has_mode_shape()
                    || ability.instructions.as_slice() != [Operation::UntapSource])
                {
                    return Err(invalid("source counter placement price requires exactly self untap"));
                }
                if version < 4
                    && (activation.access != super::ActivationAccess::BattlefieldController
                        || activation.spend_restriction.is_some())
                {
                    return Err(invalid(
                        "activation access or spend restriction requires schema-v4",
                    ));
                }
                if version < 5
                    && (!activation.requirements.is_empty()
                        || activation.access == super::ActivationAccess::OwnGraveyard)
                {
                    return Err(invalid(
                        "conditional or graveyard activation requires schema-v5",
                    ));
                }
                if version < 6
                    && (activation.requirements.requires_v6()
                        || activation.cost.requires_v6()
                        || activation.access.is_owner_zone_v6())
                {
                    return Err(invalid(
                        "activation requirement, cost or owner-zone access requires schema-v6",
                    ));
                }
                if activation.cost.loyalty_delta.is_some()
                    && !card.has_type(CardType::Planeswalker)
                {
                    return Err(invalid("loyalty activation requires a planeswalker source"));
                }
                if activation.cost.crew_power.is_some() && !card.has_type(CardType::Artifact) {
                    return Err(invalid("crew activation requires an artifact vehicle source"));
                }
                if matches!(activation.requirements.attachment,
                    Some(super::activation_requirements::AttachmentActivation::ReconfigureAttach
                        | super::activation_requirements::AttachmentActivation::ReconfigureUnattach))
                    && reconfigure.is_none()
                {
                    return Err(invalid("Reconfigure requires a closed attach/unattach pair"));
                }
                match &activation.result {
                    ActivationResult::Mana(output) => {
                        if let super::ManaOutput::Quantity { quantity } = output {
                            if version < 6 {
                                return Err(invalid("dynamic mana output requires schema-v6"));
                            }
                            check_quantity_version(
                                quantity,
                                version,
                                "dynamic mana quantity requires schema-v4 or schema-v5",
                                "dynamic mana quantity requires schema-v6",
                                &invalid,
                            )?;
                        }
                        if let super::ManaOutput::StorageSplit { .. } = output {
                            if version < 6 {
                                return Err(invalid("storage split mana output requires schema-v6"));
                            }
                            output.validate().map_err(&invalid)?;
                        }
                        if let super::ManaOutput::Combination { .. } = output {
                            if version < 6 {
                                return Err(invalid("combination mana output requires schema-v6"));
                            }
                            output.validate().map_err(&invalid)?;
                        }
                        if matches!(
                            output,
                            super::ManaOutput::LandPotential { .. }
                                | super::ManaOutput::LandPlayThisTurn { .. }
                        ) {
                            if version < 6 {
                                return Err(invalid(
                                    "land potential or land-play mana output requires schema-v6",
                                ));
                            }
                            output.validate().map_err(&invalid)?;
                        }
                        if let super::ManaOutput::Scalar { amount, .. } = output {
                            if version < 6 {
                                return Err(invalid("scalar mana output requires schema-v6"));
                            }
                            output.validate().map_err(&invalid)?;
                            match amount {
                                super::activation::ScalarManaAmount::ControlledDefenderCombination
                                | super::activation::ScalarManaAmount::SourcePowerCombination => {
                                    if activation.live_allocation().is_none() {
                                        return Err(invalid("live mana amount requires its allocation domain"));
                                    }
                                    activation.validate_for_version(ability.costs.as_ref(), version)
                                        .map_err(invalid)?;
                                }
                                super::activation::ScalarManaAmount::BasicLandTypeCombination
                                | super::activation::ScalarManaAmount::PublicBoard(_) => {
                                    if !activation.cost.tap_source || activation.cost.sacrifice_source
                                        || activation.cost.costs_mana() || activation.cost.has_non_mana_payment()
                                        || !activation.requirements.is_empty() || ability.costs.is_some()
                                        || activation.spend_restriction.is_some()
                                    {
                                        return Err(invalid("domain combination requires an unmodified tap"));
                                    }
                                }
                                super::activation::ScalarManaAmount::Quantity { quantity } => {
                                    check_quantity_version(
                                        quantity,
                                        version,
                                        "scalar mana quantity requires schema-v4 or schema-v5",
                                        "scalar mana quantity requires schema-v6",
                                        &invalid,
                                    )?;
                                }
                                super::activation::ScalarManaAmount::PaidSacrificeManaValue => {
                                    let sac_count = ability
                                        .costs
                                        .as_ref()
                                        .map(|spec| {
                                            spec.objects
                                                .iter()
                                                .filter(|cost| {
                                                    matches!(
                                                        cost,
                                                        super::cost::ObjectCost::Sacrifice { .. }
                                                    ) || matches!(
                                                        cost,
                                                        super::cost::ObjectCost::Selected { term }
                                                            if term.operation == super::selected_cost::SelectedOperation::Sacrifice
                                                                && term.count == 1
                                                    )
                                                })
                                                .count()
                                        })
                                        .unwrap_or(0);
                                    if sac_count != 1 {
                                        return Err(invalid(
                                            "paid sacrifice mana value requires exactly one single-object sacrifice cost",
                                        ));
                                    }
                                }
                            }
                        }
                        if matches!(output, super::ManaOutput::ChosenColor)
                            && (version < 5 || !has_color_designation)
                        {
                            return Err(invalid(
                                "chosen color mana requires the same source's V5 entry designation",
                            ));
                        }
                        if matches!(output, super::ManaOutput::ChosenColorOption { .. })
                            && (version < 6 || !has_color_designation)
                        {
                            return Err(invalid(
                                "chosen color mana option requires the same source's V6 entry designation",
                            ));
                        }
                        mana_count += 1;
                        unit_mana_alternatives &= output.unit_alternatives();
                        if !ability.targets.is_empty() || !ability.instructions.is_empty() {
                            return Err(invalid(
                                "mana activation contains a nonmana instruction or target",
                            ));
                        }
                    }
                    ActivationResult::Stack
                        if ability.instructions.is_empty()
                            && !(version >= 6 && !ability.modes.is_empty()) =>
                    {
                        return Err(invalid("activated ability has no executable instructions"));
                    }
                    ActivationResult::Stack
                        if !activation.cost.costs_mana()
                            && !activation.cost.reserves_source()
                            && !activation.cost.has_non_mana_payment()
                            && activation.requirements.source_counter.is_none()
                            && activation.requirements.price_options.is_empty()
                            && ability
                                .costs
                                .as_ref()
                                .is_none_or(|cost| cost.objects.is_empty())
                            && !(version >= 4 && has_equip && ordinary_equip(ability))
                            && !(version >= 6 && matches!(activation.access,
                                super::ActivationAccess::BattlefieldController
                                | super::ActivationAccess::BattlefieldAnyPlayer
                            )) =>
                    {
                        return Err(invalid(
                            "zero stack payment requires the exact V4 ordinary Equip result or schema-v6 battlefield activation",
                        ));
                    }
                    ActivationResult::Stack => {}
                }
            }
            AbilityKind::Triggered { event } => {
                if event.subscriptions().iter().any(|sub| matches!(
                    &sub.timing, crate::game::events::Timing::SourceTransformedInto { name }
                        if Some(name.as_str()) != transform_face_name
                )) {
                    return Err(invalid("source transform trigger names a different face"));
                }
                if ability.all_instruction_bodies().into_iter().flatten().any(|operation|
                    matches!(operation, Operation::RecycleGraveyardsIntoLibraries {
                        players: super::RecipientRef::OccurrenceOwner, ..
                    })) && (version < 6 || !is_library_self_recycle(ability, event))
                {
                    return Err(invalid("arrival-owner recycle requires a library-to-own-graveyard trigger"));
                }
                if dungeon != matches!(event, TriggerEvent::DungeonRoom { .. } | TriggerEvent::Initiative { .. }) {
                    return Err(invalid("dungeon or Initiative trigger outside its catalog owner"));
                }
                if matches!(event, TriggerEvent::ControllerCastTargetingPermanent)
                    && (version != 6 || !creature || ability.costs.is_some() || ability.has_mode_shape()
                        || !ability.targets.is_empty() || !ability.target_groups.is_empty()
                        || ability.instructions != [Operation::Incubate {
                            amount: super::quantity::AmountExpr::Fixed(2), repetitions: 1,
                        }])
                {
                    return Err(invalid("permanent-target cast trigger requires its fixed incubate result"));
                }
                if matches!(event, TriggerEvent::SelfKickedSpellCast)
                    && (version != 6 || !super::source_slots::cast_payments::has_kicked_cast_land_exile(card))
                {
                    return Err(invalid("kicked cast land exile requires its own fixed mana kicker and target"));
                }
                if matches!(event, TriggerEvent::SelfSpellCastAfterPriorCast) {
                    use super::instruction::{StackCopySource, StackCopyTargetMode};
                    if version != 6 || !creature || !ability.targets.is_empty() || !ability.target_groups.is_empty()
                        || ability.has_mode_shape() || ability.costs.is_some()
                        || !matches!(ability.instructions.as_slice(), [Operation::CopyStackItem {
                            source: StackCopySource::EventSpellCopySource,
                            target_mode: StackCopyTargetMode::RetainTargetsOnly,
                        }])
                        || !card.spell_ability().is_some_and(|spell| spell.targets.is_empty()
                            && !spell.has_mode_shape() && spell.costs.is_none())
                    {
                        return Err(invalid("prior-cast copying requires its own fixed-price creature spell"));
                    }
                }
                if (instant_or_sorcery
                    && !matches!(
                        event,
                        TriggerEvent::DelayedBoundary
                            | TriggerEvent::SelfDiscardedByOpponentEffect
                            | TriggerEvent::SelfCardDiscarded
                            | TriggerEvent::SelfMutated
                            | TriggerEvent::SelfClassLevelChanged { .. }
                            | TriggerEvent::SelfRoomUnlocked { .. }
                    )
                    && !(version >= 6
                        && matches!(event, TriggerEvent::SelfSpellCast)
                        && ability.targets.is_empty()
                        && ability.target_groups.is_empty()
                        && !ability.has_mode_shape()
                        && ability.costs.is_none()
                        && matches!(ability.instructions.as_slice(), [Operation::OfferLifeToCounterCast { .. }]
                            | [Operation::CastFromTopLibrary {
                                plan: super::instruction::TopLibraryCast::RevealFourSharedName,
                            }]))
                    && !matches!(
                        event,
                        TriggerEvent::Subscription(sub)
                            if matches!(sub.timing, crate::game::events::Timing::Cycled)
                                || (sub.source == crate::game::events::SourceRoster::Graveyard
                                    && match ability.instructions.as_slice() {
                                        [Operation::ReturnSourceToHand] => true,
                                        [Operation::OptionalControlled { optional }] => {
                                            optional.actor == super::RecipientRef::Controller
                                                && matches!(
                                                    optional.body.as_slice(),
                                                    [Operation::ReturnSourceToHand]
                                                )
                                        }
                                        [Operation::OfferOptionalManaPayment {
                                            payer,
                                            then_body,
                                            else_body,
                                            ..
                                        }] => {
                                            *payer == super::RecipientRef::Controller
                                                && else_body.is_empty()
                                                && matches!(
                                                    then_body.as_slice(),
                                                    [Operation::ReturnSourceToHand]
                                                )
                                        }
                                        _ => false,
                                    })
                    )
                    && !(version >= 6
                        && matches!(event, TriggerEvent::EncodedCombatDamage)
                        && crate::game::effects::cipher::cipher_trigger(card) == Some(ability))
                    && !(version >= 6 && is_library_self_recycle(ability, event))
                    && !(version >= 6 && ability.targets.is_empty() && ability.target_groups.is_empty()
                        && !ability.has_mode_shape() && ability.costs.is_none()
                        && matches!(event, TriggerEvent::Subscription(sub)
                            if matches!(&sub.timing, crate::game::events::Timing::CounterRemoved {
                                exile_source: true, owner_only: true, .. }))
                        && card.abilities.iter().any(|a| matches!(&a.kind, AbilityKind::CastPermission {
                            permission: super::cast_permissions::CastPermission::Suspend { .. } }))
                        && matches!(ability.instructions.as_slice(), [Operation::Library {
                            instruction: super::LibraryInstruction::Surveil { count: 1 } }]))
                    && !(version >= 6
                        && ability.is_recover_trigger()
                        && matches!(
                            ability.instructions.as_slice(),
                            [Operation::OfferOptionalManaPayment { .. }]
                        )))
                    || (ability.instructions.is_empty() && ability.modes.is_empty())
                    || !event.is_closed()
                    || (version < 4 && event.requires_v4())
                    || (version < 5 && event.requires_v5())
                    || (version < 6 && event.requires_v6())
                    || (event.requires_equipment() && !equipped_source)
                {
                    return Err(invalid("unsupported triggered ability form"));
                }
                if let Some(role) = event.soulbond_role() {
                    use super::trigger::SoulbondRole;

                    let slot = match role {
                        SoulbondRole::OwnEntry => 0,
                        SoulbondRole::OtherEntry => 1,
                    };
                    if version < 6
                        || !creature
                        || !ability.targets.is_empty()
                        || !ability.target_groups.is_empty()
                        || ability.costs.is_some()
                        || !ability.modes.is_empty()
                        || !matches!(ability.instructions.as_slice(), [Operation::SoulbondChoice])
                        || std::mem::replace(&mut soulbond_slots[slot], true)
                    {
                        return Err(invalid(
                            "Soulbond requires one exact optional choice for each authored entry role",
                        ));
                    }
                }
            }
            AbilityKind::Continuous { modifier } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                modifier
                    .validate()
                    .map_err(|error| invalid(&error.to_string()))?;
                if version < 4 && modifier.requires_v4() {
                    return Err(invalid("continuous modifier requires schema-v4"));
                }
                if version < 5 && modifier.requires_v5() {
                    return Err(invalid("continuous modifier requires schema-v5"));
                }
                if version < 6 && modifier.requires_v6() {
                    return Err(invalid("continuous modifier requires schema-v6"));
                }
                validate_recipient_binding(
                    &modifier.recipients,
                    version,
                    has_color_designation,
                    has_creature_type_designation,
                    attachment_form_for(&modifier.recipients),
                    &invalid,
                )?;
            }
            AbilityKind::StaticCastPaymentGrant { .. } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "Static payment grants require schema-v6", &invalid)?;
            }
            AbilityKind::UntappedSpellManaFloor { minimum } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "Spell mana floor requires schema-v6", &invalid)?;
                if *minimum != 3 || !card.card_types.contains(&CardType::Artifact) {
                    return Err(invalid("Spell mana floor requires the fixed untapped artifact rule"));
                }
            }
            AbilityKind::CastCost { modifier } => {
                check_static_shell(
                    instant_or_sorcery && !modifier.applies_to_self,
                    ability,
                    &invalid,
                )?;
                modifier.validate().map_err(invalid)?;
                if matches!(modifier.rule, Some(super::action_targets::CastPriceRule::ChosenCreatureType { .. }))
                    && !has_creature_type_designation
                {
                    return Err(invalid("chosen creature-type price requires the same source's entry designation"));
                }
                if version < 6 && modifier.requires_v6() {
                    return Err(invalid("cast cost modifier requires schema-v6"));
                }
                use super::object_predicate::{StackItemFilter, TargetPredicateFilter};
                use super::action_targets::CastPriceRule;
                if matches!(modifier.rule, Some(CastPriceRule::AuraOnAttachedObject))
                    && card.aura_enchant.is_none()
                {
                    return Err(invalid("attached-object spell price requires its intrinsic Aura attachment"));
                }
                if (matches!(modifier.rule, Some(CastPriceRule::InstantOrSorceryTargetColors { .. }))
                    || modifier.target_condition.as_ref().is_some_and(|condition| matches!(
                        condition.target_predicate,
                        Some(TargetPredicateFilter::StackItem(StackItemFilter::TargetsControlledCreatureWithPowerAtLeast(_))),
                    ))) && !card.spell_ability().is_some_and(|spell|
                    matches!(spell.targets.as_slice(), [TargetRequirement::StackSpell { .. }
                        | TargetRequirement::StackSpellOrAbility { .. }])
                    && spell.target_groups.is_empty() && !spell.has_mode_shape() && spell.costs.is_none())
                {
                    return Err(invalid("stack target reduction requires an independent fixed-price spell with one stack target"));
                }
                let disallowed_v5_qualifier = if version >= 6 {
                    predicate_requires_v5_outside_keywords(&modifier.predicate)
                } else {
                    modifier.predicate.requires_v5()
                };
                if disallowed_v5_qualifier {
                    return Err(invalid(
                        "cast price qualifier is outside this versioned prospective source scope",
                    ));
                }
                if let Some(quantity) = &modifier.quantity {
                    check_quantity_version(
                        quantity,
                        version,
                        "cast price qualifier is outside this versioned prospective source scope",
                        "cast cost quantity requires schema-v6",
                        &invalid,
                    )?;
                }
                if modifier.predicate.zones != [Zone::Stack] {
                    return Err(invalid(
                        "cast cost predicate requires a prospective stack subject",
                    ));
                }
                validate_predicate_versions(
                    &modifier.predicate,
                    version,
                    "cast cost modifier requires schema-v4",
                    "cast price qualifier is outside this versioned prospective source scope",
                    "cast cost predicate requires schema-v6",
                    &invalid,
                )?;
            }
            AbilityKind::DamageRule { rule } => {
                if matches!(rule, super::DamageRule::DoubleControlledChosenTypeDamage)
                    && !has_creature_type_designation
                {
                    return Err(invalid("chosen type damage needs its own entry designation"));
                }
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                rule.validate_for_version(version)
                    .map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::Entry { rule } => {
                let shell_forbidden = instant_or_sorcery
                    && !matches!(
                        rule,
                        super::EntryRule::MadnessDiscard { .. }
                            | super::EntryRule::SelfGraveyardShuffle
                            | super::EntryRule::DrawReplacement {
                                rule: super::DrawReplacementRule::Dredge { .. }
                            }
                    );
                check_static_shell(shell_forbidden, ability, &invalid)?;
                validate_entry_rule(card, rule, version, has_kicker, &mut entry_axes, &invalid)?;
            }
            AbilityKind::CharacteristicDefinition { definition } => {
                use super::program::CharacteristicDefinition;
                let color_definition = matches!(definition,
                    CharacteristicDefinition::AllColors | CharacteristicDefinition::Colorless);
                let compatible = match definition {
                    CharacteristicDefinition::AllColors | CharacteristicDefinition::Colorless => true,
                    CharacteristicDefinition::AdditionalPartyTypes => creature,
                    CharacteristicDefinition::AllNonbasicLandTypes => land && !card.basic,
                };
                let definitions = card.abilities.iter().filter(|other| matches!(&other.kind,
                    AbilityKind::CharacteristicDefinition { definition: candidate }
                    if candidate == definition || (color_definition && matches!(candidate,
                        CharacteristicDefinition::AllColors | CharacteristicDefinition::Colorless))));
                if version != 6 || card.token || (!color_definition && card.layout != super::CardLayout::Single)
                    || !compatible || !ability.has_no_extras() || ability.has_mode_shape()
                    || !ability.target_groups.is_empty() || definitions.count() != 1
                {
                    return Err(invalid("characteristic definition requires its exact, unique face source"));
                }
            }
            AbilityKind::StatDefinition { definition } => {
                let vehicle_stat_ok =
                    version >= 6 && (is_artifact_vehicle(card) || is_artifact_spacecraft(card));
                check_static_shell(
                    instant_or_sorcery || (!creature && !vehicle_stat_ok),
                    ability,
                    &invalid,
                )?;
                definition
                    .validate()
                    .map_err(|error| invalid(&error.to_string()))?;
                if version < 6 && (definition.offset != 0 || definition.requires_v6()) {
                    return Err(invalid("stat definition offset or option requires schema-v6"));
                }
                check_quantity_version(
                    &definition.quantity,
                    version,
                    "stat definition requires schema-v4 or schema-v5",
                    "stat quantity requires schema-v6",
                    &invalid,
                )?;
            }
            AbilityKind::QualifiedContinuous { modifier } => {
                use super::protection::ProtectionQuality;
                if modifier.protection.iter().any(ProtectionQuality::is_attachment_exception)
                    && (!aura || !card.aura_enchant.as_ref().is_some_and(|restriction| {
                        restriction.predicate.as_ref() == Some(&super::attachment::creature_predicate(
                            super::ControllerRelation::Any, true,
                        ))
                    }))
                {
                    return Err(invalid("protection exception requires Enchant creature"));
                }
                if modifier.protection.iter().any(|quality| matches!(quality,
                    ProtectionQuality::AttachedSourceChosenColor
                    | ProtectionQuality::AttachedSourceChosenColorRetainExisting))
                    && !card.abilities.iter().any(|candidate| matches!(
                        candidate.kind, AbilityKind::Entry { rule: super::EntryRule::ChooseColor }
                    ))
                {
                    return Err(invalid("chosen color protection requires a color entry choice"));
                }
                let kindred_changeling_ok = version >= 6
                    && card.has_type(CardType::Kindred)
                    && matches!(
                        modifier.base.recipients,
                        super::continuous::RecipientBinding::SourceAllZones { .. }
                    )
                    && modifier.all_creature_types
                    && modifier.condition.is_none()
                    && modifier.granted_abilities.is_empty();
                check_static_shell(
                    instant_or_sorcery && !kindred_changeling_ok,
                    ability,
                    &invalid,
                )?;
                modifier
                    .validate(version)
                    .map_err(|error| invalid(&error.to_string()))?;
                check_cross_zone(modifier)?;
                if modifier.protection.contains(&super::protection::ProtectionQuality::SourceEntryColor)
                    && (!creature || !card.abilities.iter().any(|a| matches!(
                        a.kind, AbilityKind::Entry { rule:super::EntryRule::ChooseColor }
                    )))
                {
                    return Err(invalid("source protection lacks its creature entry color choice"));
                }
                if modifier.protection.contains(&ProtectionQuality::SourceEntryPlayer)
                    && (!creature || !card.abilities.iter().any(|candidate| matches!(candidate.kind,
                        AbilityKind::Entry { rule: super::EntryRule::ChoosePlayer { count: 1 } })))
                {
                    return Err(invalid("chosen player protection requires its own single player entry choice"));
                }
                if version < 4 && modifier.requires_v4() {
                    return Err(invalid("qualified modifier requires schema-v4"));
                }
                if version < 5 && modifier.requires_v5() {
                    return Err(invalid("qualified modifier requires schema-v5"));
                }
                validate_recipient_binding(
                    &modifier.base.recipients,
                    version,
                    has_color_designation,
                    has_creature_type_designation,
                    attachment_form_for(&modifier.base.recipients),
                    &invalid,
                )?;
            }
            AbilityKind::ImmediateManaRider { rider } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                validate_immediate_mana_rider(
                    card,
                    rider,
                    version,
                    has_color_designation,
                    &invalid,
                )?;
            }
            AbilityKind::BlockerRestriction { restriction } => {
                let vehicle_ok = version >= 6 && is_artifact_vehicle(card);
                check_static_shell(
                    instant_or_sorcery || (!creature && !vehicle_ok),
                    ability,
                    &invalid,
                )?;
                restriction
                    .validate(version)
                    .map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::AttackTax {
                scope: _,
                generic_per_attacker,
                enchantment_count,
            } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 {
                    return Err(invalid("attack tax requires schema-v6"));
                }
                if (*generic_per_attacker, *enchantment_count) == (None, false) {
                    return Err(invalid(
                        "attack tax requires a fixed generic cost or enchantment scaling",
                    ));
                }
            }
            AbilityKind::UntapStepRule { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 {
                    return Err(invalid("untap step rule requires schema-v6"));
                }
                if matches!(rule.rule, super::UntapStepRuleKind::ProhibitAttachedCreatureAlways)
                    && (!aura || !card.aura_enchant.as_ref().is_some_and(|enchant|
                        enchant.predicate.as_ref().is_some_and(|p| p.types_all == [CardType::Creature])))
                {
                    return Err(invalid("absolute attached untap restraint requires enchant creature"));
                }
                rule.validate()
                    .map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::ProhibitOpponentActivationsDuringControllerTurn => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 {
                    return Err(invalid("opponent activation restriction requires schema-v6"));
                }
            }
            AbilityKind::ConvertControllerManaLoss { color } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "Mana loss conversion requires schema-v6", &invalid)?;
                if !matches!(color, super::ManaColor::Colorless | super::ManaColor::Red) {
                    return Err(invalid("Mana loss conversion requires an authored color"));
                }
            }
            AbilityKind::RetainAllPlayersMana | AbilityKind::RetainControllerMana { .. } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 {
                    return Err(invalid("mana step retention requires schema-v6"));
                }
            }
            AbilityKind::TurnStepSkipRule { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 {
                    return Err(invalid("turn step skip rule requires schema-v6"));
                }
                rule.validate().map_err(invalid)?;
            }
            AbilityKind::DeckConstructionRule { rule } => {
                let allow_spell = matches!(
                    rule.rule,
                    super::DeckConstructionRuleKind::CopyLimit { .. }
                );
                check_static_shell(instant_or_sorcery && !allow_spell, ability, &invalid)?;
                if version < 6 {
                    return Err(invalid("deck construction rule requires schema-v6"));
                }
                rule.validate_for(card).map_err(invalid)?;
            }
            AbilityKind::GraveyardContinuous { modifier } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "graveyard-active continuous grant requires schema-v6",
                    &invalid,
                )?;
                modifier
                    .validate(version)
                    .map_err(|error| invalid(&error.to_string()))?;
                if !matches!(
                    modifier.base.recipients,
                    super::continuous::RecipientBinding::Battlefield { .. }
                ) {
                    return Err(invalid(
                        "graveyard continuous grant requires a battlefield recipient query",
                    ));
                }
                if modifier.base.modifier.power != 0 || modifier.base.modifier.toughness != 0 {
                    return Err(invalid(
                        "graveyard continuous grant does not admit power or toughness deltas",
                    ));
                }
                if modifier.form.is_some()
                    || !modifier.form_changes.is_empty()
                    || modifier.quantity.is_some()
                    || modifier.recipient_quantity.is_some()
                    || modifier.leveler_bands.is_some()
                    || modifier.station_symbols.is_some()
                    || modifier.control_change.is_some()
                {
                    return Err(invalid(
                        "graveyard continuous grant carries unsupported qualifiers",
                    ));
                }
                validate_recipient_binding(
                    &modifier.base.recipients,
                    version,
                    has_color_designation,
                    has_creature_type_designation,
                    attachment_form_for(&modifier.base.recipients),
                    &invalid,
                )?;
            }
            AbilityKind::QualifiedContinuousGroup { modifiers } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 || modifiers.len() < 2 {
                    return Err(invalid(
                        "ordered multiple continuous clauses require schema-v6",
                    ));
                }
                super::QualifiedContinuousModifier::validate_group(modifiers, version)
                    .map_err(|error| invalid(&error.to_string()))?;
                for modifier in modifiers {
                    check_cross_zone(modifier)?;
                    if matches!(modifier.base.recipients, RecipientBinding::SourceControlledAuraRecipient { .. }) {
                        return Err(invalid("controlled Aura setting requires a single static descriptor"));
                    }
                    validate_recipient_binding(
                        &modifier.base.recipients,
                        version,
                        has_color_designation,
                        has_creature_type_designation,
                        attachment_form_for(&modifier.base.recipients),
                        &invalid,
                    )?;
                }
            }
            AbilityKind::UmbraArmor => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 || !aura {
                    return Err(invalid("Umbra armor requires its exact V6 Aura"));
                }
            }
            AbilityKind::EquipGrant { grant } => {
                validate_equip_grant(
                    card,
                    ability,
                    grant,
                    instant_or_sorcery,
                    version,
                    &mut referenced_granted_equips,
                    &invalid,
                )?;
            }
            AbilityKind::GrantedEquip { activation } => {
                validate_granted_equip(
                    card,
                    ability,
                    activation,
                    instant_or_sorcery,
                    version,
                    &mut defined_granted_equips,
                    &invalid,
                )?;
            }
            AbilityKind::CommanderPermission { permission } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 || !permission.valid_for(card) {
                    return Err(invalid(
                        "commander permission requires a verified V6 legendary source",
                    ));
                }
            }
            AbilityKind::BandsWithOther {
                recipients,
                quality,
            } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 || !closed_bands_with_other(recipients, quality) {
                    return Err(invalid(
                        "qualified banding requires its exact authored V6 recipient scope",
                    ));
                }
            }
            AbilityKind::Ascend => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "ascend", &invalid)?;
            }
            AbilityKind::AddChosenCreatureTypeToSource => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "chosen self creature type requires schema V6", &invalid)?;
                if !card.has_type(super::CardType::Creature)
                    || card.abilities.iter().filter(|sibling| matches!(&sibling.kind,
                        AbilityKind::Entry { rule: super::EntryRule::ChooseCreatureType {
                            options, counter_per_controlled: None,
                        }} if options.is_empty())).count() != 1
                {
                    return Err(invalid("chosen self creature type needs one unrestricted type choice on its creature face"));
                }
            }
            AbilityKind::StartYourEngines => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "Start your engines!", &invalid)?;
            }
            AbilityKind::Daybound => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "daybound", &invalid)?;
            }
            AbilityKind::Nightbound => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "nightbound", &invalid)?;
            }
            AbilityKind::LegendRuleExemption { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "legend rule exemption requires schema-v6",
                    &invalid,
                )?;
                rule.validate().map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::ActivationCost { modifier } => {
                if version < 6 {
                    return Err(invalid("activation cost modifier requires schema-v6"));
                }
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                modifier.validate().map_err(invalid)?;
            }
            AbilityKind::CounterProhibition { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "counter prohibition requires schema-v6",
                    &invalid,
                )?;
                rule.validate().map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::ToughnessAssignment { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "toughness assignment requires schema-v6",
                    &invalid,
                )?;
                rule.validate().map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::AssignCombatDamageAsUnblocked => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "as-unblocked combat damage assignment requires schema-v6",
                    &invalid,
                )?;
            }
            AbilityKind::BattlefieldActivationBan { types_any, scope, opponents_only } => {
                use super::program::BattlefieldActivationBanScope;
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "battlefield activation ban requires schema-v6", &invalid)?;
                if types_any.is_empty()
                    || !types_any.windows(2).all(|pair| pair[0] < pair[1])
                    || types_any.iter().any(|ty| !matches!(ty, CardType::Artifact | CardType::Creature | CardType::Planeswalker))
                    || (*scope == BattlefieldActivationBanScope::Loyalty
                        && (types_any.as_slice() != [CardType::Planeswalker] || *opponents_only))
                {
                    return Err(invalid("battlefield activation ban lacks its exact source types or scope"));
                }
            }
            AbilityKind::ProhibitArtifactActivations
            | AbilityKind::PlayerActivationBan { .. }
            | AbilityKind::AllowControlledCreatureBoastTwice
            | AbilityKind::ControllerCannotLose
            | AbilityKind::ControllerCannotWin => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "static prohibition requires schema-v6", &invalid)?;
            }
            AbilityKind::AttachedActivationRule { .. } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "attached activation rule requires schema-v6",
                    &invalid,
                )?;
            }
            AbilityKind::AttachedGoad { .. } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "attached goad requires schema-v6",
                    &invalid,
                )?;
            }
            AbilityKind::EnlistAsAttacks { linked_program } => {
                use crate::game::events::Timing;
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "Enlist requires schema-v6", &invalid)?;
                let companions = card.abilities.iter().filter(|candidate| {
                    candidate.id == *linked_program && matches!(&candidate.kind,
                        AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
                            if matches!(sub.timing, Timing::SelfEnlisted { reflexive: true }))
                }).count();
                let owners = card.abilities.iter().filter(|candidate| matches!(&candidate.kind,
                    AbilityKind::EnlistAsAttacks { linked_program: link } if link == linked_program)).count();
                if linked_program.is_empty() || linked_program.trim() != linked_program
                    || companions != 1 || owners != 1
                {
                    return Err(invalid("Enlist requires a unique linked reflexive program on this face"));
                }
            }
            AbilityKind::ExertAsAttacks { spec } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "exert-as-attacks requires schema-v6",
                    &invalid,
                )?;
                spec.validate().map_err(|error| invalid(error))?;
            }
            AbilityKind::TargetProhibition { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "target prohibition requires schema-v6",
                    &invalid,
                )?;
                rule.validate().map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::OpponentVentureLimit => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "venture limit requires schema-v6", &invalid)?;
            }
            AbilityKind::ControllerPlayerTargetProtection { .. } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "controller player target protection requires schema-v6",
                    &invalid,
                )?;
            }
            AbilityKind::Splice { spec } => {
                check_static_shell(false, ability, &invalid)?;
                if !instant_or_sorcery {
                    return Err(invalid("splice requires an instant or sorcery card"));
                }
                check_schema_min(version, 6, "splice requires schema-v6", &invalid)?;
                spec.validate().map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::TokenCreationReplacement { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "token creation replacement requires schema-v6",
                    &invalid,
                )?;
                rule.validate().map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::LifeReplacement { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "life replacement requires schema-v6",
                    &invalid,
                )?;
                rule.validate().map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::ActionPermissionRule { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "action permission rule requires schema-v6",
                    &invalid,
                )?;
                rule.validate().map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::OpeningHandReveal { timing } => {
                if instant_or_sorcery
                    || !ability.targets.is_empty()
                    || ability.costs.is_some()
                    || !ability.modes.is_empty()
                    || ability.mode_count.is_some()
                    || ability.instructions.is_empty()
                {
                    return Err(invalid(
                        "opening-hand reveal requires non-empty scheduled instructions and no targets, costs, or modes",
                    ));
                }
                check_schema_min(
                    version,
                    6,
                    "opening-hand reveal requires schema-v6",
                    &invalid,
                )?;
                timing.validate().map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::MaxSpeedScope { child_ability_id } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "Max Speed scope requires schema-v6", &invalid)?;
                let parents = card.abilities.iter().filter(|sibling| {
                    matches!(&sibling.kind, AbilityKind::MaxSpeedScope { child_ability_id: id } if id == child_ability_id)
                }).count();
                let mut children = card.abilities.iter().filter(|sibling| &sibling.id == child_ability_id);
                let supported = children.next().is_some_and(|sibling| match &sibling.kind {
                    AbilityKind::Activated { activation } =>
                        activation.requirements.condition == Some(super::quantity::PublicCondition::ControllerMaxSpeed),
                    AbilityKind::Triggered { .. } | AbilityKind::CastCost { .. } | AbilityKind::DamageRule { .. }
                    | AbilityKind::CastPermission {
                        permission: super::CastPermission::PrintedPublicZones { requires_max_speed: true, .. },
                    } => true,
                    AbilityKind::Entry { rule: super::EntryRule::DrawReplacement {
                        rule: super::DrawReplacementRule::MultiplyDraws { .. },
                    } } => true,
                    _ => false,
                });
                if !supported || children.next().is_some() || parents != 1 {
                    return Err(invalid("Max Speed must name one supported sibling bound by one scope"));
                }
            }
            AbilityKind::ClassLevelScope {
                minimum_level,
                child_ability_ids,
            } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "class level scope requires schema-v6",
                    &invalid,
                )?;
                if !matches!(minimum_level, 2 | 3) {
                    return Err(invalid("class level scope minimum_level must be 2 or 3"));
                }
                if child_ability_ids.is_empty() {
                    return Err(invalid("class level scope child_ability_ids cannot be empty"));
                }
                let mut seen = std::collections::BTreeSet::new();
                for child_id in child_ability_ids {
                    let valid_prefix = child_id.strip_prefix(&card.id).is_some_and(|suffix| {
                        suffix.starts_with(':')
                            && suffix.len() > 1
                            && !suffix.contains(char::is_control)
                    });
                    if child_id.trim().is_empty()
                        || !valid_prefix
                        || child_id == &ability.id
                        || !seen.insert(child_id.as_str())
                    {
                        return Err(invalid(
                            "class level scope child_ability_ids must be unique valid sibling ability IDs",
                        ));
                    }
                }
            }
        }
        if ability
            .instructions
            .iter()
            .any(|instruction| matches!(instruction, Operation::AttachSource { .. }))
            && !(version >= 6 && matches!(&ability.kind, AbilityKind::GrantedEquip { .. }))
            && !(version >= 6 && equipped_source && opponent_attachment_activation(ability))
            && (!has_equip
                || !(matches!(&ability.kind, AbilityKind::Activated { activation }
                if activation.timing == ActivationTiming::Sorcery)
                    || version >= 3
                        && matches!(
                            &ability.kind,
                            AbilityKind::Triggered {
                                event: TriggerEvent::SelfEnteredBattlefield
                            }
                        )
                    || version >= 6
                        && matches!(
                            &ability.kind,
                            AbilityKind::Activated { .. } | AbilityKind::Triggered { .. }
                        )))
        {
            return Err(invalid(
                "Equip instruction requires an admitted Equipment activation",
            ));
        }
    }
    if defined_granted_equips != referenced_granted_equips {
        return Err(invalid(
            "granted Equip ability definitions must exactly match EquipGrant bindings",
        ));
    }
    if soulbond_slots[0] != soulbond_slots[1] {
        return Err(invalid(
            "Soulbond lacks an authenticated sibling entry role",
        ));
    }
    let nonmana_land = land
        && !card.basic
        && ((version >= 4
            && matches!(card.abilities.as_slice(), [ability] if nonmana_search_land_for_version(ability, version)))
            || (version >= 6
                && !card.abilities.is_empty()
                && card.abilities.iter().all(|ability| {
                    matches!(
                        ability.kind,
                        AbilityKind::Activated { .. }
                            | AbilityKind::Triggered { .. }
                            | AbilityKind::Continuous { .. }
                            | AbilityKind::QualifiedContinuous { .. }
                            | AbilityKind::QualifiedContinuousGroup { .. }
                            | AbilityKind::BandsWithOther { .. }
                            | AbilityKind::GraveyardContinuous { .. }
                            | AbilityKind::DamageRule { .. }
                            | AbilityKind::Entry { .. }
                            | AbilityKind::CastCost { .. }
                            | AbilityKind::ActivationCost { .. }
                            | AbilityKind::AttackTax { .. }
                            | AbilityKind::UntapStepRule { .. }
                            | AbilityKind::ProhibitOpponentActivationsDuringControllerTurn
                            | AbilityKind::ConvertControllerManaLoss { .. }
                            | AbilityKind::RetainAllPlayersMana
                            | AbilityKind::RetainControllerMana { .. }
                            | AbilityKind::TurnStepSkipRule { .. }
                            | AbilityKind::DeckConstructionRule { .. }
                            | AbilityKind::StaticActionPermission { .. }
                            | AbilityKind::CastStaticRule { .. }
                            | AbilityKind::UnlimitedHandSize
                            | AbilityKind::UnlimitedHandSizeAllPlayers
                            | AbilityKind::FixedHandSize { .. }
                            | AbilityKind::ConditionalTriggerGrant { .. } | AbilityKind::ControlledEnchantmentAnimation | AbilityKind::LastLinkedCreature | AbilityKind::OwnedCreatureFlash | AbilityKind::CascadeGrant { .. } | AbilityKind::LinkedOpponentHandSize { .. } | AbilityKind::HandSizeAdjustment { .. }
                            | AbilityKind::ConditionalFlashKeyword { .. }
                            | AbilityKind::TriggerMultiplier { .. }
                            | AbilityKind::TriggerMultiplierV2 { .. }
                            | AbilityKind::TriggerProhibition { .. }
                            | AbilityKind::LegendRuleExemption { .. }
                            | AbilityKind::CounterProhibition { .. }
                            | AbilityKind::ToughnessAssignment { .. }
                            | AbilityKind::AssignCombatDamageAsUnblocked
                            | AbilityKind::ProhibitArtifactActivations
                            | AbilityKind::BattlefieldActivationBan { .. }
                            | AbilityKind::PlayerActivationBan { .. }
                            | AbilityKind::AllowControlledCreatureBoastTwice
                            | AbilityKind::ControllerCannotLose
                            | AbilityKind::ControllerCannotWin
                            | AbilityKind::AttachedActivationRule { .. }
                            | AbilityKind::AttachedGoad { .. }
                            | AbilityKind::ExertAsAttacks { .. }
                            | AbilityKind::EnlistAsAttacks { .. }
                            | AbilityKind::TargetProhibition { .. }
                            | AbilityKind::OpponentVentureLimit
                            | AbilityKind::ControllerPlayerTargetProtection { .. }
                            | AbilityKind::TokenCreationReplacement { .. }
                            | AbilityKind::LifeReplacement { .. }
                            | AbilityKind::ActionPermissionRule { .. }
                            | AbilityKind::OpeningHandReveal { .. }
                    )
                })));
    if version >= 5 && land && !distinct_intrinsic_mana(card, mana_count) {
        return Err(invalid(
            "multiple basic land subtypes require exact distinct intrinsic mana abilities",
        ));
    }
    if spell_count != usize::from(!land && !card.token && !uncastable_back && !dungeon)
        || (land && mana_count == 0 && !nonmana_land)
        || (version < 6 && mana_count > 1 && !unit_mana_alternatives)
        || (overload_body && spell_count != 1)
        || (cleave_body && spell_count != 1)
    {
        return Err(invalid("missing or duplicated card-form semantics"));
    }
    if let Some(cost) = card.mana_cost {
        if !mana_colors_in_identity(cost, &card.color_identity) {
            return Err(invalid(
                "printed mana cost is inconsistent with its color identity",
            ));
        }
    }
    validate_delayed_trigger_companions(card, version, &invalid)?;
    validate_class_level_scopes(card, version, &invalid)?;
    Ok(())
}

fn validate_class_level_scopes(
    card: &CardDefinition,
    version: u16,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    for ability in &card.abilities {
        let AbilityKind::ClassLevelScope {
            child_ability_ids, ..
        } = &ability.kind
        else {
            continue;
        };
        if version < 6 {
            return Err(invalid("class level scope requires schema-v6"));
        }
        for child_id in child_ability_ids {
            let mut matches = card
                .abilities
                .iter()
                .filter(|sibling| sibling.id == *child_id);
            match (matches.next(), matches.next()) {
                (Some(sibling), None)
                    if sibling.id != ability.id
                        && !matches!(sibling.kind, AbilityKind::ClassLevelScope { .. }) => {}
                _ => {
                    return Err(invalid(
                        "class level scope child_ability_ids must reference a unique non-scope sibling ability",
                    ));
                }
            }
        }
    }
    Ok(())
}

fn validate_delayed_trigger_companions(
    card: &CardDefinition,
    version: u16,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    for ability in &card.abilities {
        let mut error: Option<ArtifactError> = None;
        for body in ability.all_instruction_bodies() {
            super::instruction_path::visit_instruction_paths(body, |_, operation| {
                if error.is_some() {
                    return;
                }
                if let Operation::ScheduleDelayedTrigger {
                    ability_id, timing, bind_source, object_binding,
                } = operation {
                    if version < 6 {
                        error = Some(invalid(
                            "delayed trigger scheduling requires schema-v6",
                        ));
                        return;
                    }
                    let mut matches = card
                        .abilities
                        .iter()
                        .filter(|sibling| sibling.id == *ability_id);
                    if let Operation::ScheduleDelayedTrigger {
                        timing: super::instruction::DelayedScheduleTiming::SameTurnNextAttack,
                        bind_source, object_binding, ..
                    } = operation
                    {
                        if *bind_source || object_binding.is_some()
                            || !matches!(&ability.kind, AbilityKind::Triggered {
                                event: TriggerEvent::Subscription(crate::game::events::Subscription {
                                    intervening: Some(crate::game::events::InterveningCondition::ControllerOwnMainPhase), ..
                                }),
                            })
                            || !card.abilities.iter().any(|candidate| candidate.id == *ability_id
                                && matches!(candidate.instructions.as_slice(), [Operation::UntapControlledCreaturesOnAttack]))
                        {
                            error = Some(invalid("next-attack delay needs the own-main trigger and untap companion"));
                            return;
                        }
                    }
                    if let super::instruction::DelayedScheduleTiming::SagaCastRider { rider } = timing
                        && !card.abilities.iter().any(|child| rider.matches_pair(ability, child))
                    {
                        error = Some(invalid("recurring cast rider needs one exact Saga chapter and target-bound companion"));
                        return;
                    }
                    if matches!(timing, super::instruction::DelayedScheduleTiming::SameTurnCreatureCasts
                        | super::instruction::DelayedScheduleTiming::SameTurnCreatureOrEnchantmentEntries)
                        && (*bind_source || object_binding.is_some()
                            || !matches!(ability.kind, AbilityKind::Spell)
                            || ability.has_mode_shape() || !ability.targets.is_empty()
                            || !ability.target_groups.is_empty() || ability.instructions.len() != 1
                            || !card.abilities.iter().any(|child| child.id == *ability_id
                                && child.targets.is_empty() && child.target_groups.is_empty()
                                && !child.has_mode_shape() && child.costs.is_none()
                                && matches!(child.instructions.as_slice(), [Operation::Draw { amount: 1 }])))
                    {
                        error = Some(invalid("creature cast delay needs a single untargeted draw companion"));
                        return;
                    }
                    match (matches.next(), matches.next()) {
                        (Some(companion), None)
                            if companion.id != ability.id
                                && (matches!(timing, super::instruction::DelayedScheduleTiming::NextOwnUpkeep)
                                    == matches!(companion.instructions.as_slice(), [op] if op.is_upkeep_loss_payment()))
                                && (!matches!(timing, super::instruction::DelayedScheduleTiming::NextOwnUpkeep)
                                    || (!*bind_source && object_binding.is_none() && matches!(ability.kind, AbilityKind::Spell)))
                                && matches!(
                                    companion.kind,
                                    AbilityKind::Triggered {
                                        event: TriggerEvent::DelayedBoundary
                                    }
                                ) => {}
                        _ => {
                            error = Some(invalid(
                                "delayed trigger scheduling requires a unique sibling DelayedBoundary companion ability",
                            ));
                        }
                    }
                }
            })
            .map_err(invalid)?;
            if let Some(err) = error {
                return Err(err);
            }
        }
    }
    Ok(())
}

fn mana_colors_in_identity(mana: ManaCost, color_identity: &[ManaColor]) -> bool {
    ManaColor::ALL.into_iter().all(|color| {
        color == ManaColor::Colorless
            || mana.colored[color.index()] == 0
            || color_identity.contains(&color)
    })
}

fn check_quantity_version(
    quantity: &super::QueryQuantity,
    version: u16,
    legacy_detail: &str,
    v6_detail: &str,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    if (version < 4 && quantity.requires_v4()) || (version < 5 && quantity.requires_v5()) {
        return Err(invalid(legacy_detail));
    }
    if version < 6 && (quantity.requires_v6() || quantity.predicate.requires_v6()) {
        return Err(invalid(v6_detail));
    }
    Ok(())
}

fn validate_ability_costs(
    ability: &super::AbilityDefinition,
    version: u16,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    let Some(cost) = &ability.costs else {
        return Ok(());
    };
    if version < 6 && cost.requires_v6() {
        return Err(invalid("selected or repeatable price requires schema-v6"));
    }
    if cost.loyalty_x {
        use super::{LibraryInstruction, Operation};
        use super::quantity::{AmountExpr, BoundAmountRef};
        use super::action_targets::TargetCount;
        let valid = match ability.instructions.as_slice() {
            [Operation::DamageBatch { batch }] => ability.target_groups.is_empty()
                && matches!(&batch.amount, AmountExpr::Captured(BoundAmountRef::AnnouncedX)),
            [Operation::Library { instruction: LibraryInstruction::Selection {
                selection,
            }}] => ability.target_groups.is_empty() && selection.is_loyalty_x_artifact_search(),
            [Operation::SetAnnouncedTargetsTapped { tapped:false }] =>
                matches!(ability.target_groups.as_slice(), [group]
                    if matches!(group.count, TargetCount::AnnouncedX { minimum:0, coefficient:1, up_to:false })),
            _ => false,
        };
        if !valid || !ability.targets.is_empty() || ability.has_mode_shape() {
            return Err(invalid("loyalty X requires an exact bound result"));
        }
    }
    let checked = match &ability.kind {
        AbilityKind::Spell => cost.validate(),
        AbilityKind::Activated { activation }
            if version >= 5
                && activation.result == ActivationResult::Stack
                && cost.kicker.is_none()
                && (!cost.objects.is_empty()
                    || (version >= 6
                        && (cost.x_units > 0 || cost.loyalty_x
                            || (cost.random_discard > 0
                                && activation.access
                                    == super::ActivationAccess::BattlefieldController)))) =>
        {
            cost.validate_for_activation()
        }
        AbilityKind::Activated { activation }
            if version >= 6
                && matches!(activation.result, ActivationResult::Mana(_))
                && cost.kicker.is_none()
                && cost.x_units == 0
                && !cost.objects.is_empty() =>
        {
            cost.validate_for_activation()
        }
        _ => {
            return Err(invalid(
                "additional object costs require an admitted spell or V5 activation program",
            ));
        }
    };
    checked.map_err(|error| invalid(&error.to_string()))?;
    if cost.per_target_mana.is_some()
        && (version < 6 || !matches!(ability.kind, AbilityKind::Spell)
            || !ability.targets.is_empty() || ability.has_mode_shape()
            || !matches!(ability.target_groups.as_slice(), [group]
                if group.count == (super::action_targets::TargetCount::AnyNumber { minimum: 0 })
                    && group.id.0 == 0
                    && !group.requirement.is_stack()
                    && group.division.is_none() && group.division_spec.is_none()
                    && group == &super::action_targets::TargetGroup::new(group.id, group.requirement.clone(), group.count)))
    {
        return Err(invalid("Per-target mana requires its exact nonmodal, zero-or-more target group"));
    }
    if let Some(entwine) = &cost.entwine {
        if ability.allow_repeat_modes
            || ability.modes.len() != entwine.mode_ids.len()
            || !ability
                .modes
                .iter()
                .map(|mode| mode.id)
                .eq(entwine.mode_ids.iter().copied())
        {
            return Err(invalid(
                "EntwineCostSpec mode_ids must match authored modes in order without repeat",
            ));
        }
    }
    if cost.cast_mode_limit.is_some()
        && (!matches!(ability.kind, AbilityKind::Spell)
            || ability.allow_repeat_modes
            || ability.modes.len() < 2
            || ability.effective_mode_bounds() != Some((1, 2)))
    {
        return Err(invalid(
            "CastModeLimitSpec requires a non-repeating modal spell with bounds 1..=2",
        ));
    }
    if cost.kicker_object.is_some() && (version < 6 || !matches!(ability.kind, super::AbilityKind::Spell)) {
        return Err(invalid("selected kicker requires a schema-v6 spell"));
    }
    if version < 4 && (cost.x_units != 0 || cost.has_kicker()) {
        return Err(invalid("announced X or Kicker requires schema-v4"));
    }
    Ok(())
}

fn validate_ability_modes(
    ability: &super::AbilityDefinition,
    version: u16,
    instant_or_sorcery: bool,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    if !ability.has_mode_shape() {
        return Ok(());
    }
    let acts_through_modes = matches!(ability.kind, AbilityKind::Spell)
        || version >= 6
            && matches!(
                ability.kind,
                AbilityKind::Triggered { .. }
                    | AbilityKind::Activated {
                        activation: super::ActivationSpec {
                            result: ActivationResult::Stack,
                            ..
                        }
                    }
            );
    if version < 4
        || !acts_through_modes
        || matches!(ability.kind, AbilityKind::Spell) && !instant_or_sorcery
        || !ability.targets.is_empty()
        || !ability.target_groups.is_empty()
        || !ability.instructions.is_empty()
        || ((ability.mode_count.is_some()
            || ability.min_modes.is_some()
            || ability.max_modes.is_some()
            || ability.allow_repeat_modes)
            && version < 6)
        || (ability.min_modes.is_some() != ability.max_modes.is_some())
        || (match (ability.min_modes, ability.max_modes, ability.mode_count) {
            (Some(min), Some(max), Some(exact)) => min != exact || max != exact,
            _ => false,
        })
        || !(2..=16).contains(&ability.modes.len())
        || {
            let allow_zero_min = version >= 6
                && matches!(ability.kind, AbilityKind::Triggered { .. })
                && !ability.allow_repeat_modes;
            ability.effective_mode_bounds().is_none_or(|(min, max)| {
                (min == 0 && !allow_zero_min)
                    || max == 0
                    || min > max
                    || if ability.allow_repeat_modes {
                        max > 16
                    } else {
                        usize::from(max) > ability.modes.len()
                    }
            })
        }
        || {
            let distinct_any = ability.modes.iter().any(|mode| mode.distinct_this_turn);
            let distinct_all =
                !ability.modes.is_empty() && ability.modes.iter().all(|mode| mode.distinct_this_turn);
            distinct_any
                && (version < 6
                    || !matches!(ability.kind, AbilityKind::Triggered { .. })
                    || !distinct_all
                    || ability.allow_repeat_modes
                    || ability.effective_mode_bounds() != Some((1, 1)))
        }
        || ability
            .modes
            .iter()
            .enumerate()
            .any(|(index, mode)| {
                !mode.has_valid_id(index)
                    || mode.instructions.is_empty()
                    || !super::target_plan::target_slots_within_limit(
                        &mode.targets,
                        &mode.instructions,
                        version,
                        6,
                    )
            })
    {
        return Err(invalid("invalid complete authored mode inventory"));
    }
    Ok(())
}

fn validate_ability_targets(
    ability: &super::AbilityDefinition,
    version: u16,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    if !matches!(ability.kind, AbilityKind::Activated { .. })
        && ability
            .all_target_groups()
            .any(|group| group.activation_opponent_comparison.is_some())
    {
        return Err(invalid(
            "activation_opponent_comparison requires an activated ability",
        ));
    }
    for target in ability.all_targets() {
        if ability.allow_repeat_modes
            && !super::target_plan::is_exact_monocolored_mode_return(ability, version)
            && matches!(target,
            TargetRequirement::OwnGraveyard { predicate, .. } if predicate.target_predicate
                == Some(super::object_predicate::TargetPredicateFilter::Monocolored))
        {
            return Err(invalid(
                "repeated monocolored graveyard targets require occurrence-local mode slots",
            ));
        }
        if matches!(target, TargetRequirement::PlayerOtherThanCastActor) {
            use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
            if version < 6 || ability.targets.as_slice() != [TargetRequirement::PlayerOtherThanCastActor]
                || !ability.target_groups.is_empty() || ability.has_mode_shape()
                || !matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::SpellCastObserved { spell_number: Some(1), .. },
                })
                || !matches!(ability.instructions.as_slice(), [Operation::DamageAmount {
                    amount: AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue), target: 0,
                }])
            {
                return Err(invalid("cast-actor exclusion requires a first-spell mana-value damage trigger"));
            }
        }
        if matches!(target, TargetRequirement::PlayerLostLifeThisTurn
            | TargetRequirement::PlayerDamagedBySourceThisTurn)
            && (!matches!(&ability.kind, AbilityKind::Activated { activation }
                if activation.result == ActivationResult::Stack
                    && activation.access == super::ActivationAccess::BattlefieldController)
                || ability.targets.len() != 1 || !ability.target_groups.is_empty()
                || ability.has_mode_shape()
                || !matches!(ability.instructions.as_slice(), [Operation::LifeBatch { .. }]))
        {
            return Err(invalid("history-qualified player needs one activated life-loss instruction"));
        }
        if ability.all_target_groups().any(|group| group.requirement.requires_creature_partner()) {
            return Err(invalid("shared creature type requires a paired modal declaration"));
        }
        if target.uses_announced_x_bound() {
            if matches!(target, TargetRequirement::Object { predicate } if predicate.target_predicate ==
                    Some(super::object_predicate::TargetPredicateFilter::PowerAtMostAnnouncedX))
                && (!matches!(ability.kind, AbilityKind::Spell)
                    || ability.targets.len() != 1 || !ability.target_groups.is_empty()
                    || ability.has_mode_shape()
                    || ability.costs.as_ref() != Some(&super::CostSpec { x_units: 1, ..Default::default() })
                    || !matches!(ability.instructions.as_slice(), [Operation::Destroy { target: 0 }]))
            {
                return Err(invalid("announced power bound requires one paid X creature-destroy spell"));
            }
            if let TargetRequirement::StackSpell { exclude_self, .. } = target
                && (!*exclude_self || !matches!(ability.kind, AbilityKind::Spell)
                    || !matches!(ability.instructions.as_slice(), [Operation::CounterStackTarget { target: 0, .. }]))
            {
                return Err(invalid("stack X requires an ordinary non-self spell counter"));
            }
            let source = matches!(&ability.kind, AbilityKind::Spell)
                || matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == super::ActivationAccess::BattlefieldController
                        && activation.result == ActivationResult::Stack);
            if version < 6
                || !source
                || !ability.costs.as_ref().is_some_and(|cost| cost.x_units > 0)
                || ability.all_target_groups().any(|group| group.requirement.uses_announced_x_bound())
                || matches!(target, TargetRequirement::OwnGraveyard { maximum_mana_value: Some(_), .. }
                    | TargetRequirement::AnyGraveyard { maximum_mana_value: Some(_), .. })
                || ability.effective_mode_bounds().is_some_and(|(_, maximum)| maximum > 1)
            {
                return Err(invalid(
                    "announced mana value requires a paid X and an independently bound target slot",
                ));
            }
        }
        if matches!(target, TargetRequirement::PermanentOrPlayer)
            && (version < 6
                || ability.targets != [TargetRequirement::PermanentOrPlayer]
                || !ability.target_groups.is_empty()
                || !ability.modes.is_empty()
                || !matches!(
                    ability.instructions.as_slice(),
                    [Operation::ControlledAttachmentSet { target: 0 }]
                        | [Operation::IncrementTargetCounterKinds { target: 0 }]
                ))
        {
            return Err(invalid(
                "mixed permanent-or-player target requires its exact attachment or counter body",
            ));
        }
        if version < 6 && target.requires_v6() {
            return Err(invalid("target requirement requires schema-v6"));
        }
        if target.is_opponent_only() && version < 6 {
            return Err(invalid("opponent-only target requires schema-v6"));
        }
        match target {
            TargetRequirement::AnyGraveyard { predicate, .. }
            | TargetRequirement::DamageableOrPlayer { predicate }
            | TargetRequirement::Exile { predicate }
            | TargetRequirement::StackSpell {
                predicate: Some(predicate),
                ..
            }
            | TargetRequirement::StackSpellOrAbility {
                predicate: Some(predicate),
                ..
            }
            | TargetRequirement::StackAbility {
                source_predicate: Some(predicate),
                ..
            } => {
                validate_predicate_versions(
                    predicate,
                    version,
                    "target predicate requires schema-v4",
                    "target predicate requires schema-v5",
                    "target predicate requires schema-v6",
                    invalid,
                )?;
                target.validate().map_err(invalid)?;
            }
            _ => {}
        }
        if let TargetRequirement::ObjectAlternatives { predicates } = target {
            if version < 6
                || predicates.len() < 2
                || predicates.iter().enumerate().any(|(index, predicate)| {
                    predicate.zones != [Zone::Battlefield]
                        || predicate.token.is_some()
                        || predicate.validate().is_err()
                        || predicates[..index].contains(predicate)
                })
            {
                return Err(invalid("invalid complete V6 battlefield target disjunction"));
            }
        }
        if matches!(target, TargetRequirement::MentorAttackingCreature)
            && (version < 5
                || !matches!(
                    ability.kind,
                    AbilityKind::Triggered {
                        event: TriggerEvent::SelfAttacked
                    }
                )
                || !matches!(
                    ability.instructions.as_slice(),
                    [Operation::AddCounters {
                        target: 0,
                        kind: super::CounterKind::PlusOnePlusOne,
                        count: 1,
                    }]
                ))
        {
            return Err(invalid(
                "Mentor target requires its exact V5 source attack trigger",
            ));
        }
        if let TargetRequirement::Object { predicate }
        | TargetRequirement::OwnGraveyard { predicate, .. } = target
        {
            predicate
                .validate()
                .map_err(|error| invalid(&error.to_string()))?;
            if predicate.requires_v4() {
                check_schema_min(version, 4, "target predicate requires schema-v4", invalid)?;
            }
            let token_outside_v6_battlefield = predicate.token.is_some()
                && (version < 6
                    || !matches!(target, TargetRequirement::Object { .. })
                    || predicate.zones != [Zone::Battlefield]);
            if token_outside_v6_battlefield
                || (version < 6
                    && predicate
                        .keywords_all
                        .iter()
                        .any(|keyword| *keyword != super::Keyword::Defender))
            {
                return Err(invalid(
                    "typed keyword or token predicate is outside this target scope",
                ));
            }
            if predicate.requires_v6() {
                check_schema_min(version, 6, "target predicate requires schema-v6", invalid)?;
            }
            if version < 4
                && matches!(
                    target,
                    TargetRequirement::OwnGraveyard {
                        maximum_mana_value: Some(_),
                        ..
                    }
                )
            {
                return Err(invalid("target predicate requires schema-v4"));
            }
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
    Ok(())
}

fn validate_ability_counters(
    ability: &super::AbilityDefinition,
    version: u16,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    if version >= 6 {
        return Ok(());
    }
    for body in ability.all_instruction_bodies() {
        let mut v6_counter_found = false;
        super::instruction_path::visit_instruction_paths(body, |_, operation| {
            if let Operation::AddCounters { kind, .. } | Operation::AddSourceCounters { kind, .. } =
                operation
            {
                if counter_requires_v6(*kind) {
                    v6_counter_found = true;
                }
            }
        })
        .map_err(invalid)?;
        if v6_counter_found {
            return Err(invalid("counter kind requires schema-v6"));
        }
    }
    Ok(())
}

fn validate_ability_amounts(
    ability: &super::AbilityDefinition,
    version: u16,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    for body in ability.all_instruction_bodies() {
        let mut amount_error: Option<ArtifactError> = None;
        super::instruction_path::visit_instruction_paths(body, |_, operation| {
            if amount_error.is_some() {
                return;
            }
            for amount in operation.amount_operands() {
                if let Err(error) = amount.validate() {
                    amount_error = Some(invalid(&error.to_string()));
                    return;
                }
                if version < 4 && amount.requires_v4() {
                    amount_error = Some(invalid("amount expression requires schema-v4"));
                    return;
                }
                if version < 5 && amount.requires_v5() {
                    amount_error = Some(invalid("amount expression requires schema-v5"));
                    return;
                }
                if version < 6 && amount.requires_v6() {
                    amount_error = Some(invalid("amount expression requires schema-v6"));
                    return;
                }
            }
        })
        .map_err(invalid)?;
        if let Some(error) = amount_error {
            return Err(error);
        }
    }
    Ok(())
}

/// Validate Saga `final_chapter` metadata against a loaded `CardDefinition`.
pub(crate) fn validate_saga_final_chapter(
    card: &CardDefinition,
    final_chapter: Option<u32>,
    version: u16,
) -> Result<(), ArtifactError> {
    let invalid =
        |reason: &str| ArtifactError::new(format!("{} ({}): {reason}", card.name, card.id));
    if final_chapter.is_some() && (card.token || !card.has_type(CardType::Enchantment)) {
        return Err(invalid("Saga final_chapter requires a non-token Enchantment"));
    }
    super::trigger::validate_saga_final_chapter(
        has_subtype_ignore_case(card, "saga"),
        final_chapter,
        version,
    )
    .map_err(invalid)
}

impl CardDefinition {
    pub(crate) fn has_manifest_aura_entry(&self, version: u16) -> bool {
        version >= 6
            && !self.token
            && self.card_types == [CardType::Enchantment]
            && !has_subtype(self, "aura")
            && self
                .abilities
                .iter()
                .filter(|ability| {
                    matches!(
                        ability.kind,
                        AbilityKind::Triggered {
                            event: super::TriggerEvent::SelfEnteredBattlefield,
                        }
                    ) && ability.instructions == [Operation::ManifestTopAttachSourceAsAura]
                        && ability.targets.is_empty()
                        && ability.target_groups.is_empty()
                        && !ability.has_mode_shape()
                        && ability.costs.is_none()
                })
                .count()
                == 1
    }
}

fn validate_recipient_binding(
    recipients: &RecipientBinding,
    version: u16,
    has_color_designation: bool,
    has_creature_type_designation: bool,
    has_attachment_form: bool,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    recipients
        .validate(version)
        .map_err(|error| invalid(&error.to_string()))?;
    match recipients {
        RecipientBinding::BattlefieldOfChosenColor { .. } if !has_color_designation => {
            return Err(invalid(
                "chosen-color modifier requires the same source's entry designation",
            ));
        }
        RecipientBinding::BattlefieldOfChosenCreatureType { .. } if version < 6 => {
            return Err(invalid(
                "chosen-creature-type modifier requires schema-v6",
            ));
        }
        RecipientBinding::BattlefieldOfChosenCreatureType { .. }
            if !has_creature_type_designation =>
        {
            return Err(invalid(
                "chosen-creature-type modifier requires the same source's entry designation",
            ));
        }
        RecipientBinding::AttachedObject { .. }
        | RecipientBinding::EnchantedPlayerCreatures { .. }
        | RecipientBinding::EnchantedEquipmentBearer { .. }
        | RecipientBinding::EquippedCombatCounterpart { .. } if !has_attachment_form => {
            return Err(invalid(
                "attached continuous ability requires a complete native Equipment or Aura source",
            ));
        }
        RecipientBinding::SourceRingBearerObject { .. }
        | RecipientBinding::SourceControlledAuraRecipient { .. }
        | RecipientBinding::SourceBlockCounterpartObject { .. }
        | RecipientBinding::SourceCounterPlacementRecipient { .. }
        | RecipientBinding::SourceAttackHistoryRecipient { .. }
        | RecipientBinding::SourceNamedLandRecipient { .. }
            if version < 6 =>
        {
            return Err(invalid(
                "relationship-scoped continuous recipient requires schema-v6",
            ));
        }
        _ => {}
    }
    Ok(())
}

fn validate_entry_rule(
    card: &CardDefinition,
    rule: &super::EntryRule,
    version: u16,
    has_kicker: bool,
    entry_axes: &mut BTreeSet<super::entry::EntryAxis>,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    match rule {
        super::EntryRule::Counters { counter, .. }
            if version < 6 && counter_requires_v6(*counter) =>
        {
            return Err(invalid("counter entry kind requires schema-v6"));
        }
        super::EntryRule::IntrinsicCounter {
            required_type: Some(required_type),
            ..
        } if !required_type.matches_definition(card) => {
            return Err(invalid(
                "intrinsic entry counter disagrees with the card's printed types or subtypes",
            ));
        }
        super::EntryRule::KeywordCounterChoice { .. } if !card.has_type(CardType::Creature) => {
            return Err(invalid("a keyword counter entry choice must belong to a creature"));
        }
        super::EntryRule::SacrificeLandAsEntry { .. } if !card.has_type(CardType::Land) => {
            return Err(invalid("a land entry sacrifice must belong to a land"));
        }
        super::EntryRule::IfKickedCounters { .. } => {
            check_schema_min(
                version,
                6,
                "kicked entry counter rule requires schema-v6",
                invalid,
            )?;
            if !has_kicker {
                return Err(invalid(
                    "kicked entry counter rule requires an authored kicker cost",
                ));
            }
        }
        _ => {}
    }
    if rule.requires_v6() {
        check_schema_min(version, 6, "entry rule requires schema-v6", invalid)?;
    }
    rule.validate()
        .map_err(|error| invalid(&error.to_string()))?;
    let allow_repeated_counter_modifier =
        version >= 6 && matches!(rule, super::EntryRule::ModifiesEntryCounters { .. });
    let allow_riot_with_plus_one = version >= 6
        && {
            let mut riot_count = 0usize;
            let mut plus_one_count = 0usize;
            for ability in &card.abilities {
                if let AbilityKind::Entry { rule: other } = &ability.kind {
                    match other {
                        super::EntryRule::Riot { .. } => riot_count += 1,
                        super::EntryRule::PlusOneCounters { .. } => plus_one_count += 1,
                        _ => {}
                    }
                }
            }
            riot_count == 1
                && plus_one_count == 1
                && matches!(
                    rule,
                    super::EntryRule::Riot { .. } | super::EntryRule::PlusOneCounters { .. }
                )
        };
    let allow_external_entry_tapped =
        version >= 6 && matches!(rule, super::EntryRule::ExternalEntryTapped { .. }
            | super::EntryRule::OtherPermanentsEnterWithSourceTapState { .. });
    if version < 5 && (rule.requires_entry_choice_carrier() || !entry_axes.is_empty())
        || !(allow_external_entry_tapped
            || entry_axes.insert(rule.stacking_axis())
            || allow_repeated_counter_modifier
            || allow_riot_with_plus_one)
    {
        return Err(invalid(
            "entry rule requires schema-v5 or repeats an authored entry axis",
        ));
    }
    Ok(())
}

fn validate_immediate_mana_rider(
    card: &CardDefinition,
    rider: &ImmediateManaRider,
    version: u16,
    has_color_designation: bool,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    let predicate = card
        .aura_enchant
        .as_ref()
        .and_then(|enchant| enchant.predicate.as_ref());
    match rider {
        ImmediateManaRider::AttachedLand { .. } => {
            if version < 4 || predicate.is_none_or(|pred| pred.types_all != [CardType::Land]) {
                return Err(invalid(
                    "immediate mana rider requires a V4 Aura with exact land attachment",
                ));
            }
        }
        ImmediateManaRider::AttachedChosenColor { subject, .. } => {
            let matches_subject = predicate.is_some_and(|pred| {
                pred.types_all == [CardType::Land]
                    && match subject {
                        ManaRiderSubject::Land => pred.subtypes_any.is_empty(),
                        ManaRiderSubject::Plains
                        | ManaRiderSubject::Island
                        | ManaRiderSubject::Swamp
                        | ManaRiderSubject::Mountain
                        | ManaRiderSubject::Forest => subject
                            .basic_land_subtype()
                            .is_some_and(|subtype| pred.subtypes_any.as_slice() == [subtype]),
                        ManaRiderSubject::SnowLand => {
                            pred.subtypes_any.is_empty()
                                && pred.supertypes_all.iter().any(|s| s == "snow")
                        }
                    }
            });
            if version < 6 || !has_color_designation || !matches_subject {
                return Err(invalid(
                    "chosen-color mana rider requires a V6 Aura with choose_color entry and matching land/forest enchant predicate",
                ));
            }
        }
        ImmediateManaRider::TriggeredManaChoice { .. }
        | ImmediateManaRider::ControllerTapFixedMana { .. } => {
            if version < 6 {
                return Err(invalid(
                    "triggered mana choice rider requires schema-v6",
                ));
            }
        }
    }
    rider
        .validate()
        .map_err(|error| invalid(&error.to_string()))
}

fn closed_bands_with_other(
    recipients: &RecipientBinding,
    quality: &crate::game::combat::BandQuality,
) -> bool {
    // Bands with other (CR 702.22) is strictly a battlefield-scoped legendary
    // creature predicate; relationship-scoped bindings (Slice 5C) are excluded.
    let RecipientBinding::Battlefield { predicate } = recipients else {
        return false;
    };
    *quality == crate::game::combat::BandQuality::Legendary
        && predicate.colors_all.len() == 1
        && predicate.colors_all[0] != ManaColor::Colorless
        && *predicate
            == super::ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                colors_all: predicate.colors_all.clone(),
                legendary: Some(true),
                ..super::ObjectPredicate::default()
            }
}

fn validate_groups(
    version: u16,
    targets: &[TargetRequirement],
    groups: &[super::TargetGroup],
    costs: Option<&super::CostSpec>,
) -> Result<(), &'static str> {
    use super::action_targets::TargetCount;
    if groups.is_empty() {
        return Ok(());
    }
    if version < 6 || !targets.is_empty() {
        return Err("typed target groups require schema-v6 and no competing flat targets");
    }
    for (index, group) in groups.iter().enumerate() {
        if usize::from(group.id.0) != index {
            return Err("target group IDs must follow authored order");
        }
        group.validate()?;
        for &other in &group.different_from_groups {
            if usize::from(other.0) >= groups.len() {
                return Err("target group refers to an undeclared distinctness group");
            }
        }
        if let Some(other) = group.same_player_group
            && usize::from(other.0) >= index
        {
            return Err("target group same_player_group must reference an earlier group");
        }
        if let Some(link) = group.shared_permanent_type_group {
            if usize::from(link.group.0) >= index {
                return Err(
                    "target group shared_permanent_type_group must reference an earlier group",
                );
            }
            if !groups[usize::from(link.group.0)]
                .requirement
                .is_battlefield_object()
            {
                return Err(
                    "target group shared_permanent_type_group requires both groups to be battlefield objects",
                );
            }
        }
        if let TargetCount::PaidAddon { slot, .. } = group.count
            && !costs.is_some_and(|cost| cost.addons.iter().any(|addon| addon.slot == slot))
        {
            return Err("target group refers to an undeclared repeatable price");
        }
    }
    Ok(())
}

fn distinct_intrinsic_mana(card: &CardDefinition, mana_count: usize) -> bool {
    let expected: Vec<_> = card
        .subtypes
        .iter()
        .filter_map(|subtype| {
            let color = match subtype.as_str() {
                "plains" => ManaColor::White,
                "island" => ManaColor::Blue,
                "swamp" => ManaColor::Black,
                "mountain" => ManaColor::Red,
                "forest" => ManaColor::Green,
                _ => return None,
            };
            Some((subtype, color))
        })
        .collect();
    if expected.len() <= 1 {
        return true;
    }
    mana_count == expected.len() && expected.into_iter().all(|(subtype, color)| {
        let mut bundle = [0; 6];
        bundle[color.index()] = 1;
        let id = format!("{}:static:front:intrinsic-mana-{subtype}", card.id);
        card.abilities.iter().any(|ability| {
            ability.id == id && ability.targets.is_empty() && ability.instructions.is_empty()
                && ability.costs.is_none() && ability.modes.is_empty()
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == super::ActivationAccess::BattlefieldController
                        && activation.timing == ActivationTiming::Priority
                        && activation.cost.tap_source
                        && !activation.cost.sacrifice_source
                        && !activation.cost.costs_mana()
                        && activation.requirements.is_empty()
                        && activation.spend_restriction.is_none()
                        && activation.result == ActivationResult::Mana(super::ManaOutput::FixedBundle(bundle)))
        })
    })
}

pub(super) fn reconfigure_pair(card: &CardDefinition) -> Option<[&super::AbilityDefinition; 2]> {
    use super::activation_requirements::AttachmentActivation;

    if !card.has_type(CardType::Artifact)
        || !card.has_type(CardType::Creature)
        || !card.subtypes.iter().any(|name| name == "equipment")
    {
        return None;
    }
    let mut pair = [None, None];
    for ability in &card.abilities {
        let AbilityKind::Activated { activation } = &ability.kind else {
            continue;
        };
        let slot = match activation.requirements.attachment {
            Some(AttachmentActivation::ReconfigureAttach) => 0,
            Some(AttachmentActivation::ReconfigureUnattach) => 1,
            _ => continue,
        };
        if activation.timing != ActivationTiming::Sorcery
            || activation.access != super::ActivationAccess::BattlefieldController
            || activation.result != ActivationResult::Stack
            || activation.cost.tap_source
            || activation.cost.sacrifice_source
            || ability.costs.is_some()
            || !ability.modes.is_empty()
            || !ability.target_groups.is_empty()
            || ability.instructions.len() != 1
            || pair[slot].replace(ability).is_some()
        {
            return None;
        }
    }
    let [attach, unattach] = pair;
    Some([attach?, unattach?])
}

/// CR 701.3. An instruction targeting an opponent's creature is not the Equip keyword.
pub(crate) fn opponent_attachment_target(target: &TargetRequirement) -> bool {
    matches!(target, TargetRequirement::Object { predicate } if *predicate == ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::Opponent,
        types_any: vec![CardType::Creature],
        ..ObjectPredicate::default()
    })
}

pub(crate) fn opponent_attachment_activation(ability: &super::AbilityDefinition) -> bool {
    matches!(&ability.kind, AbilityKind::Activated { activation }
        if activation.access == super::ActivationAccess::BattlefieldController
            && activation.timing == ActivationTiming::Sorcery
            && activation.result == ActivationResult::Stack
            && !activation.cost.reserves_source()
            && !activation.cost.has_non_mana_payment()
            && activation.cost.costs_mana()
            && activation.requirements.is_empty()
            && activation.spend_restriction.is_none())
        && ability.costs.is_none()
        && !ability.has_mode_shape()
        && ability.target_groups.is_empty()
        && matches!(ability.targets.as_slice(), [target] if opponent_attachment_target(target))
        && matches!(ability.instructions.as_slice(), [Operation::AttachSource { target: 0 }])
}

pub(super) fn ordinary_equip_for_version(ability: &super::AbilityDefinition, version: u16) -> bool {
    matches!(&ability.kind, AbilityKind::Activated { activation }
        if activation.timing == ActivationTiming::Sorcery
            && activation.access == super::ActivationAccess::BattlefieldController
            && activation.result == ActivationResult::Stack
            && !activation.cost.tap_source
            && !activation.cost.sacrifice_source
            && activation.requirements.is_empty()
            && activation.spend_restriction.is_none())
        && is_ordinary_equip_target_for_version(&ability.targets, version)
        && matches!(
            ability.instructions.as_slice(),
            [Operation::AttachSource { target: 0 }]
        )
}

pub(super) fn ordinary_equip(ability: &super::AbilityDefinition) -> bool {
    ordinary_equip_for_version(ability, 0)
}

fn verified_v6_equip(ability: &super::AbilityDefinition, version: u16) -> bool {
    version >= 6
        && matches!(&ability.kind, AbilityKind::Activated { activation }
            if activation.timing == ActivationTiming::Sorcery
                && activation.access == super::ActivationAccess::BattlefieldController
                && activation.result == ActivationResult::Stack
                && !activation.cost.tap_source
                && !activation.cost.sacrifice_source
                && activation.spend_restriction.is_none()
                && activation.requirements.attachment
                    == Some(super::activation_requirements::AttachmentActivation::Equip))
        && is_ordinary_equip_target_for_version(&ability.targets, version)
        && matches!(
            ability.instructions.as_slice(),
            [Operation::AttachSource { target: 0 }]
        )
}

fn is_land_only_library_filter(filter: &super::private_selection::LibraryCardFilter) -> bool {
    filter.validate().is_ok()
        && filter.types_all == [CardType::Land]
        && filter.types_any.is_empty()
        && filter.excluded_types.is_empty()
        && filter.colors_any.is_empty()
        && filter.colorless.is_none()
        && filter.names.is_empty()
        && filter.mana_value.is_none()
        && !filter.mana_value_at_most_announced_x
        && !filter.mana_value_equal_discarded_source
        && filter.any_of.is_empty()
}

fn nonmana_search_land_for_version(ability: &super::AbilityDefinition, version: u16) -> bool {
    matches!(&ability.kind, AbilityKind::Activated { activation }
        if activation.timing == ActivationTiming::Priority
            && activation.access == super::ActivationAccess::BattlefieldController
            && activation.result == ActivationResult::Stack
            && activation.cost.tap_source
            && activation.cost.sacrifice_source
            && !activation.cost.costs_mana()
            && activation.spend_restriction.is_none())
        && ability.costs.is_none()
        && ability.targets.is_empty()
        && ability.modes.is_empty()
        && match ability.instructions.as_slice() {
            [Operation::Library {
                instruction: super::library::LibraryInstruction::SearchBasicLand {
                    destination: super::library::BasicLandDestination::BattlefieldTapped,
                }
            }] => true,
            [Operation::Library {
                instruction: super::library::LibraryInstruction::Selection {
                    selection: super::private_selection::LibrarySelection::SearchLibrary {
                        filter,
                        max_count,
                        max_count_expr: None,
                        destination:
                            super::private_selection::LibrarySearchDestination::Battlefield
                            | super::private_selection::LibrarySearchDestination::BattlefieldTapped,
                        ..
                    }
                }
            }] => version >= 6 && *max_count >= 1 && is_land_only_library_filter(filter),
            [Operation::Library {
                instruction: super::library::LibraryInstruction::Selection {
                    selection: super::private_selection::LibrarySelection::SearchLand { search }
                }
            }] => {
                version >= 6
                    && matches!(
                        search.placement,
                        super::private_selection::LandPlacement::Battlefield
                            | super::private_selection::LandPlacement::BattlefieldTapped
                    )
            }
            _ => false,
        }
}

fn check_static_shell(
    spell_only: bool,
    ability: &super::AbilityDefinition,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    if spell_only || !ability.has_static_shell() {
        return Err(invalid("unsupported static ability form"));
    }
    Ok(())
}

/// Distinct derivative slots may encode two copies of the same printed Haunt reward.
fn plain_haunt_token_pair<'a>(
    entry: &'a super::AbilityDefinition, death: &'a super::AbilityDefinition,
) -> Option<(&'a str, &'a str)> {
    match (entry.instructions.as_slice(), death.instructions.as_slice()) {
        ([Operation::CreateToken {
            token: lhs, count: left, recipient: None, tapped: false, attacking: false, cleanup: None,
        }], [Operation::CreateToken {
            token: rhs, count: right, recipient: None, tapped: false, attacking: false, cleanup: None,
        }]) if *left > 0 && left == right => Some((lhs.as_str(), rhs.as_str())),
        _ => None,
    }
}

fn validate_haunt_token_derivatives(
    card: &CardDefinition, tokens: &[TokenDefinition],
) -> Result<(), ArtifactError> {
    let Some(death) = card.abilities.iter().find(|ability| matches!(ability.kind,
        AbilityKind::Triggered { event: TriggerEvent::HauntedPermanentDied })) else { return Ok(()) };
    let mut entries = card.abilities.iter().filter(|ability| {
        matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield })
            && ability.targets == death.targets && ability.target_groups == death.target_groups
            && ability.modes == death.modes && ability.mode_count == death.mode_count
            && ability.min_modes == death.min_modes && ability.max_modes == death.max_modes
            && ability.allow_repeat_modes == death.allow_repeat_modes
    }).filter_map(|entry| plain_haunt_token_pair(entry, death).map(|(left,right)| (entry,left,right)));
    let Some((entry, left, right)) = entries.next() else { return Ok(()) };
    if entries.next().is_some() {
        return Err(ArtifactError::new(format!("{}: Haunt token reward has multiple entry owners", card.id)));
    }
    let derivative = |id: &str, parent: &str| tokens.iter().find(|token| {
        token.id == id && token.parent_card == card.id && token.parent_ability == parent
    });
    let equivalent = |left: &TokenDefinition, right: &TokenDefinition| {
        left.abilities.is_empty() && right.abilities.is_empty()
            && left.name == right.name && left.card_types == right.card_types
            && left.legendary == right.legendary && left.subtypes == right.subtypes
            && left.colors == right.colors && left.power == right.power
            && left.toughness == right.toughness && left.keywords == right.keywords
    };
    if left == right || !derivative(left, &entry.id).zip(derivative(right, &death.id))
        .is_some_and(|(left, right)| equivalent(left, right))
    {
        return Err(ArtifactError::new(format!(
            "{}: Haunt requires independently bound token derivatives with identical printed characteristics", card.id
        )));
    }
    Ok(())
}

pub(super) fn materialize_tokens(
    cards: &[CardDefinition],
    tokens: &[TokenDefinition],
    version: u16,
) -> Result<Vec<CardDefinition>, ArtifactError> {
    for card in cards {
        validate_haunt_token_derivatives(card, tokens)?;
    }
    let parent_cards: BTreeMap<_, _> = cards.iter().map(|card| (card.id.as_str(), card)).collect();
    let mut seen = BTreeSet::new();
    let mut rows = Vec::with_capacity(tokens.len());
    for token in tokens {
        let invalid = |reason: &str| ArtifactError::new(format!("Token {}: {reason}", token.id));
        if !token.validate_for_pack(version)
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
            .or_else(|| {
                parent.secondary_face.as_ref().and_then(|face| {
                    face.abilities
                        .iter()
                        .find(|ability| ability.id == token.parent_ability)
                })
            })
            .or_else(|| {
                // A single, direct token trigger can itself create a token.
                // Prove that the owner derivative belongs to this same card,
                // has a physical root, and names this exact companion key.
                if version != 6 || !token.parent_ability.starts_with(&format!("{}:trigger:", parent.id))
                    || !token.parent_ability.contains(":granted:token:") {
                    return None;
                }
                let mut owners = tokens.iter().filter(|owner| {
                    owner.parent_card == token.parent_card && owner.id != token.id
                        && parent.abilities.iter().any(|root| root.id == owner.parent_ability)
                }).flat_map(|owner| owner.abilities.iter().filter(move |ability| {
                    ability.id == format!("{}:granted:{}", owner.id, token.parent_ability)
                        && matches!(ability.kind, AbilityKind::Triggered { .. })
                        && ability.targets.is_empty() && ability.target_groups.is_empty()
                        && ability.modes.is_empty() && ability.costs.is_none()
                        && matches!(ability.instructions.as_slice(), [Operation::CreateToken { token: actual, .. }]
                            if actual == &token.id)
                }));
                let owner = owners.next()?;
                owners.next().is_none().then_some(owner)
            })
            .ok_or_else(|| invalid("parent ability unavailable"))?;
        if token.subtypes == ["aura", "role"]
            && super::source_slots::DerivativeAbilityKind::role_creator_address(ability, &token.id).is_none()
        {
            return Err(invalid("Role derivative requires attached creation"));
        }
        if token.subtypes == ["aura"]
            && !matches!(ability.instructions.as_slice(),
                [Operation::CreateAttachedArmorToken { token:id, target:0 }] if id==&token.id)
        {
            return Err(invalid("armor derivative requires attached creation"));
        }
        let mut matches = false;
        if matches!(
            super::derivative_address::parse_derivative_id(&token.id),
            Some(super::derivative_address::ParsedDerivativeId::ModalV6 { .. })
        ) {
            let mut resolved = None;
            for (mode_index, mode) in ability.modes.iter().enumerate() {
                if let Ok(path) = super::derivative_address::require_derivative_path_for_mode(
                    &token.id,
                    &token.parent_ability,
                    mode_index,
                    version,
                    token.instruction_path.as_ref(),
                ) {
                    resolved = Some((mode, path));
                    break;
                }
            }
            let (mode, path) = resolved
                .ok_or_else(|| invalid("invalid authored parent instruction address"))?;
            super::instruction_path::visit_instruction_paths(
                &mode.instructions,
                |candidate, operation| {
                    if *candidate == path {
                        matches = operation.token_definition() == Some(&token.id);
                    }
                },
            )
            .map_err(invalid)?;
        } else {
            let path = super::derivative_address::require_derivative_path(
                &token.id,
                &token.parent_ability,
                version,
                token.instruction_path.as_ref(),
            )?;
            super::instruction_path::visit_instruction_paths(
                &ability.instructions,
                |candidate, operation| {
                    if *candidate == path {
                        if matches!(operation, Operation::SelectFromHand {
                            instruction: super::HandSelection::RecruitDiscard { .. }
                        }) && (token.name != "Human Soldier Token"
                            || token.card_types != [CardType::Creature] || token.legendary
                            || token.subtypes != ["human","soldier"] || token.colors != [super::ManaColor::White]
                            || token.power != Some(1) || token.toughness != Some(1)
                            || !token.keywords.is_empty() || !token.abilities.is_empty())
                        {
                            return;
                        }
                        matches = operation.token_definition() == Some(&token.id);
                    }
                },
            )
            .map_err(invalid)?;
        }
        if !matches {
            return Err(invalid(
                "parent instruction does not create this exact derivative",
            ));
        }
        let mut source = parent.source.clone();
        source.commander_legal = false;
        rows.push(CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: token.id.clone(),
            name: token.name.clone(),
            card_types: token.card_types.clone(),
            legendary: token.legendary,
            basic: false,
            snow: false,
            world: false,
            token: true,
            subtypes: token.subtypes.clone(),
            power: token.power,
            toughness: token.toughness,
            keywords: token.keywords.clone(),
            colors: token.colors.clone(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant: if token.subtypes == ["aura"] {
                Some(super::token::armor_enchant(&token.id))
            } else {
                (token.subtypes == ["aura", "role"]).then(|| super::token::role_enchant(&token.id))
            },
            abilities: token.abilities.clone(),
            source,
            saga_final_chapter: None,
        });
    }
    // Check the reverse edge too. Omitting an entire generated token must
    // fail admission even though no row would visit the forward validation.
    for owner in tokens {
        for ability in &owner.abilities {
            let Some(key) = ability.id.strip_prefix(&format!("{}:granted:", owner.id)) else {
                continue;
            };
            if !matches!(ability.kind, AbilityKind::Triggered { .. }) {
                continue;
            }
            for instruction in &ability.instructions {
                if let Some(child_id) = instruction.token_definition()
                    && !tokens.iter().any(|child| child.id == *child_id
                        && child.parent_ability == key && child.parent_card == owner.parent_card)
                {
                    return Err(ArtifactError::new(format!(
                        "{}: unbound token trigger derivative {child_id}", ability.id
                    )));
                }
            }
        }
    }
    for card in cards {
        for ability in &card.abilities {
            let mut result = Ok(());
            super::instruction_path::visit_instruction_paths(
                &ability.instructions,
                |path, operation| {
                    if result.is_err() {
                        return;
                    }
                    if let Some(token) = operation.token_definition() {
                        result = super::derivative_address::derivative_id(&ability.id, path)
                            .and_then(|expected| {
                                if *token == expected && seen.contains(token) {
                                    Ok(())
                                } else {
                                    Err(ArtifactError::new(format!(
                                        "{}: exact derivative closure missing for {expected}",
                                        ability.id
                                    )))
                                }
                            });
                    }
                },
            )
            .map_err(|reason| ArtifactError::new(format!("{}: {reason}", ability.id)))?;
            result?;
            for (mode_index, mode) in ability.modes.iter().enumerate() {
                let mut mode_result = Ok(());
                super::instruction_path::visit_instruction_paths(
                    &mode.instructions,
                    |path, operation| {
                        if mode_result.is_err() {
                            return;
                        }
                        if let Some(token) = operation.token_definition() {
                            mode_result = if version < 6 {
                                Err(ArtifactError::new(format!(
                                    "{}: modal derivative token requires schema-v6",
                                    ability.id
                                )))
                            } else {
                                super::derivative_address::derivative_id_for_mode(
                                    &ability.id,
                                    mode_index,
                                    path,
                                )
                                .and_then(|expected| {
                                    if *token == expected && seen.contains(token) {
                                        Ok(())
                                    } else {
                                        Err(ArtifactError::new(format!(
                                            "{}: exact derivative closure missing for {expected}",
                                            ability.id
                                        )))
                                    }
                                })
                            };
                        }
                    },
                )
                .map_err(|reason| ArtifactError::new(format!("{}: {reason}", ability.id)))?;
                mode_result?;
            }
        }
    }
    Ok(rows)
}

pub(crate) fn visit_issues(
    catalog: &Catalog,
    mut issue: impl FnMut(ArtifactIssue) -> Result<(), ArtifactError>,
    mut normalized: impl FnMut(
        &str,
        Option<super::ModeId>,
        super::InstructionPath,
        super::effect_operands::CanonicalEffect,
    ),
) -> Result<(), ArtifactError> {
    for card in &catalog.cards {
        if let Err(error) = validate_card(card, catalog.schema_version()) {
            issue(ArtifactIssue {
                stage: AdmissionStage::CardDefinition,
                card: Some(card.id.clone()),
                ability: None,
                deck: None,
                code: ErrorCode::InvalidArtifact,
                capability: None,
                instruction_path: None,
                mode: None,
                detail: error.to_string(),
            })?;
        }
    }
    // Catalog::cards() hides supplemental room and inherent programs from
    // public inventory, but their instructions still need full admission.
    for (card_index, card) in catalog.cards.iter().enumerate() {
        let temporary = card
            .all_face_abilities()
            .filter_map(super::temporary_activation::bound_bounce)
            .filter(|child| catalog.schema_version() == 6 && catalog.ability(&child.id).is_none());
        let reanimation = catalog.reanimation_companions.values()
            .filter_map(|(owner, companion)| (*owner == card_index).then_some(companion));
        // Derived abilities need their own admitted instruction addresses.
        for ability in card.all_face_abilities().chain(temporary).chain(reanimation) {
            for body in std::iter::once(None).chain(ability.modes.iter().map(Some)) {
                let mode = body.map(|mode| mode.id);
                match admit_ability_body(catalog, ability, body) {
                    Ok(results) => {
                        for result in results {
                            normalized(&ability.id, mode, result.path, result.operand);
                        }
                    }
                    Err(failures) => {
                        for failure in failures {
                            let error = failure.error;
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
                                instruction_path: failure.path,
                                mode,
                                detail: format!("{}: {}: {error}", card.name, ability.id),
                            })?;
                        }
                    }
                }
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
                instruction_path: None,
                mode: None,
                detail: format!("Deck {}: {problem}", deck.name),
            })?;
        }
    }
    let mut registration_ids = BTreeSet::new();
    for deck in catalog.registered_decks() {
        let error = if registration_ids.insert(&deck.id) {
            deck.validate(catalog).err()
        } else {
            Some(ArtifactError::new(format!(
                "Registration {}: duplicate identifier",
                deck.name
            )))
        };
        if let Some(error) = error {
            issue(ArtifactIssue {
                stage: AdmissionStage::Deck,
                card: None,
                ability: None,
                deck: Some(deck.name.clone()),
                code: ErrorCode::InvalidArtifact,
                capability: None,
                instruction_path: None,
                mode: None,
                detail: error.to_string(),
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
    validate_commander_deck(catalog, [commander_id], None, library)
}

pub(super) fn validate_commander_deck<'a, 'b>(
    catalog: &Catalog,
    commanders: impl IntoIterator<Item = &'b str>,
    pairing: Option<super::CommanderPairingKind>,
    library: impl IntoIterator<Item = (&'a str, usize)>,
) -> Result<(), ArtifactError> {
    let commanders = commanders
        .into_iter()
        .map(|id| {
            catalog
                .card(id)
                .filter(|card| !card.token && card.legendary && card.source.commander_legal)
                .ok_or_else(|| {
                    ArtifactError::new(format!(
                        "Unavailable or ineligible legendary commander {id}"
                    ))
                })
        })
        .collect::<Result<Vec<_>, _>>()?;
    match commanders.as_slice() {
        [commander]
            if pairing.is_none()
                && (commander.has_type(CardType::Creature)
                    || super::registration::commander_permissions(commander).any(
                        |permission| *permission == super::CommanderPermission::MayBeCommander,
                    )) => {}
        [first, second] if first.id != second.id => {
            super::registration::validate_pair(first, second, pairing)?
        }
        _ => {
            return Err(ArtifactError::new(
                "Invalid original commander designation or pairing",
            ));
        }
    }
    let mut counts = BTreeMap::new();
    for commander in &commanders {
        commander.record_deck_copies(&mut counts, 1, 1);
    }
    let mut count = commanders.len();
    for (id, quantity) in library {
        let card = catalog
            .card(id)
            .ok_or_else(|| ArtifactError::new(format!("Unavailable card {id}")))?;
        if quantity == 0
            || quantity > 99
            || card.token
            || !card.source.commander_legal
        {
            return Err(ArtifactError::new(format!(
                "Unavailable or invalid quantity for card {}",
                card.name
            )));
        }
        if card.color_identity.iter().any(|color| {
            !commanders
                .iter()
                .any(|commander| commander.color_identity.contains(color))
        }) {
            return Err(ArtifactError::new(format!("Off-color card {}", card.name)));
        }
        card.record_deck_copies(&mut counts, quantity, 1);
        if counts.get(&card.name).is_some_and(|(count, limit)| count > limit) {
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
    if counts.values().any(|(count, limit)| count > limit) {
        return Err(ArtifactError::new("Repeated nonbasic commander name"));
    }
    if count != 100 {
        return Err(ArtifactError::new(
            "A Commander deck must contain exactly 100 cards",
        ));
    }
    Ok(())
}

fn is_library_self_recycle(ability: &super::AbilityDefinition, event: &TriggerEvent) -> bool {
    use crate::game::artifacts::{ObjectPredicate, RecipientRef};
    use crate::game::artifacts::instruction::RecycleLibraryPlacement;
    use crate::game::artifacts::object_predicate::SeatRelation;
    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};
    let expected = ObjectPredicate {
        zones: vec![Zone::Graveyard], owner: Some(SeatRelation::SourceOwner), ..Default::default()
    };
    ability.targets.is_empty() && ability.target_groups.is_empty() && !ability.has_mode_shape()
        && ability.costs.is_none()
        && matches!(event, TriggerEvent::Subscription(sub)
            if sub.source == SourceRoster::Graveyard && sub.cardinality == Cardinality::EachMember
                && sub.limit.is_none() && sub.intervening.is_none()
                && matches!(&sub.timing, Timing::ZoneFiltered {
                    transition: ZoneTiming::EnterGraveyard, subject: SubjectRelation::Source,
                    predicate, token: Some(false), mana_value_at_most: None, equipped: None,
                    from_zone: Some(Zone::Library), exclude_from_zone: None, to_zones,
                    active_player_only: false,
                } if *predicate == expected && to_zones.is_empty()))
        && matches!(ability.instructions.as_slice(), [
            Operation::RecycleGraveyardsIntoLibraries {
                players: RecipientRef::OccurrenceOwner, include_hand: false, include_source: false,
                nonland_only: false, return_owned_commanders: false, placement: RecycleLibraryPlacement::Shuffle,
            },
        ])
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::continuous::EquipGrant;
    use crate::game::artifacts::entry::{EntryRule, IntrinsicCounterType};
    use crate::game::artifacts::quantity::{
        ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction,
    };
    use crate::game::artifacts::{
        AbilityDefinition, ActivationCost, ActivationRequirements, ActivationSpec, CardProvenance,
        CounterKind, ModeDefinition, ModeId,
    };
    use crate::game::combat::creature_damage::CreatureDamageMode;

    const CARD_A: &str = "10000000-0000-4000-8000-000000000001";

    fn zero_mana() -> ManaCost {
        ManaCost {
            generic: 0,
            colored: [0; 6],
        }
    }

    fn base_card(card_types: Vec<CardType>) -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: CARD_A.into(),
            name: "Validation Fixture".into(),
            card_types,
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(zero_mana()),
            aura_enchant: None,
            abilities: Vec::new(),
            source: CardProvenance {
                oracle_source_hash: "0".repeat(64),
                rulings_source_hash: "0".repeat(64),
                card_program_fingerprint: "0".repeat(64),
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    #[test]
    fn awaken_additional_slot_requires_the_exact_paired_land_program() {
        use crate::game::artifacts::{awaken, fixture_ability, fixture_catalog_v6};
        let mut card = base_card(vec![CardType::Sorcery]);
        let ordinary = fixture_ability(
            format!("{CARD_A}:spell:front"), AbilityKind::Spell,
            vec![TargetRequirement::Creature], vec![Operation::AddCounters {
                target: 0, kind: CounterKind::PlusOnePlusOne, count: 2,
            }],
        );
        let paid = awaken::paid_program(
            &ordinary, format!("{CARD_A}:spell:front:awaken"),
            ManaCost { generic: 3, ..zero_mana() }, 3,
        ).unwrap();
        card.abilities = vec![ordinary, paid];
        fixture_catalog_v6(vec![card.clone()]).unwrap();
        let mut wrong_land = card.clone();
        wrong_land.abilities[1].targets[1] = TargetRequirement::Creature;
        assert!(fixture_catalog_v6(vec![wrong_land]).is_err());
        let mut wrong_body = card.clone();
        wrong_body.abilities[1].instructions.remove(0);
        assert!(fixture_catalog_v6(vec![wrong_body]).is_err());
        card.abilities[1].targets.push(TargetRequirement::Creature);
        assert!(fixture_catalog_v6(vec![card]).is_err());
    }

    #[test]
    fn transform_disturb_aura_spell_requires_both_registered_face_roles() {
        use crate::game::artifacts::{
            fixture_ability, fixture_catalog_v6, AuraEnchant, CardFaceDefinition, CardLayout,
            CastPermission,
        };
        use crate::game::artifacts::entry::GraveyardExileScope;
        use crate::game::events::{move_zone, ZoneProposal};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, State, Zone};

        let mut card = base_card(vec![CardType::Creature]);
        card.layout = CardLayout::Transform;
        card.name = "Wanderer // Remembrance".into();
        card.power = Some(2);
        card.toughness = Some(2);
        let authority = fixture_ability(
            format!("{CARD_A}:static:Wanderer:n1"),
            AbilityKind::CastPermission {
                permission: CastPermission::Disturb {
                    mana: ManaCost { generic: 2, colored: [0; 6] },
                    front_face: "Wanderer".into(),
                    back_face: "Remembrance".into(),
                    instance_id: "front:disturb:line:1".into(),
                },
            },
            vec![], vec![],
        );
        card.abilities = vec![
            fixture_ability(format!("{CARD_A}:spell:Wanderer"), AbilityKind::Spell, vec![], vec![]),
            authority.clone(),
        ];
        let enchant = AuraEnchant {
            ability: format!("{CARD_A}:static:Remembrance:n1"),
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                exclude_source: true,
                ..Default::default()
            }),
            player: None,
        };
        let replacement = fixture_ability(
            format!("{CARD_A}:static:Remembrance:n2"),
            AbilityKind::Entry {
                rule: EntryRule::GraveyardExileReplacement {
                    scope: GraveyardExileScope::SelfFromAnywhere,
                },
            },
            vec![], vec![],
        );
        card.secondary_face = Some(CardFaceDefinition {
            face_id: "Remembrance".into(),
            name: "Remembrance".into(),
            card_types: vec![CardType::Enchantment],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            subtypes: vec!["aura".into()],
            power: None,
            toughness: None,
            loyalty: None,
            defense: None,
            keywords: vec![],
            colors: vec![],
            mana_cost: None,
            aura_enchant: Some(enchant.clone()),
            saga_final_chapter: None,
            abilities: vec![
                fixture_ability(format!("{CARD_A}:spell:Remembrance"), AbilityKind::Spell,
                    vec![enchant.target_requirement()], vec![]),
                replacement.clone(),
            ],
        });
        assert!(validate_card(&card, 6).is_ok());
        assert!(validate_card(&card, 5).is_err());

        let mut wrong_face = card.clone();
        wrong_face.secondary_face.as_mut().unwrap().face_id = "Unrelated".into();
        assert!(validate_card(&wrong_face, 6).is_err());

        let mut wrong_target = card.clone();
        wrong_target.secondary_face.as_mut().unwrap().abilities[0].targets.clear();
        assert!(validate_card(&wrong_target, 6).is_err());

        let mut missing_scope = card.clone();
        missing_scope.secondary_face.as_mut().unwrap().abilities.pop();
        assert!(validate_card(&missing_scope, 6).is_err());

        let mut duplicate_permission = card.clone();
        duplicate_permission.abilities.push(authority);
        assert!(validate_card(&duplicate_permission, 6).is_err());

        let mut ordinary_back = card;
        ordinary_back.abilities.pop();
        let back = ordinary_back.secondary_face.as_mut().unwrap();
        back.card_types = vec![CardType::Artifact];
        back.subtypes.clear();
        back.aura_enchant = None;
        back.abilities = vec![replacement];
        assert!(validate_card(&ordinary_back, 6).is_ok());
        let owner = SeatId(0);
        for replacement_on_back in [false, true] {
            let mut fixture = ordinary_back.clone();
            if !replacement_on_back {
                let mut front_replacement = fixture.secondary_face.as_mut().unwrap().abilities.pop().unwrap();
                front_replacement.id = format!("{CARD_A}:static:Wanderer:n2");
                fixture.abilities.push(front_replacement);
            }
            let catalog = fixture_catalog_v6(vec![fixture]).unwrap();
            for transformed in [false, true] {
                let mut state = State::from_fixture(&catalog, Fixture {
                    game_id: "transformed-replacement".into(), seed: 7,
                    first_player: owner, config: GameConfig::default(),
                    players: ["A", "B"].into_iter().map(|label|
                        FixturePlayer { label: label.into(), life: 40 }).collect(),
                    cards: vec![FixtureCard {
                        definition: CARD_A.into(), owner, controller: owner,
                        zone: Zone::Battlefield, tapped: false, commander: false,
                    }],
                }).unwrap();
                let object = state.battlefield().next().unwrap().reference();
                if transformed {
                    state.transform_object(&catalog, object).unwrap();
                }
                let proposal = ZoneProposal::for_object(&state, object, Zone::Graveyard, None).unwrap();
                let arrival = move_zone(&mut state, &catalog, proposal).unwrap();
                let expected = if transformed == replacement_on_back { Zone::Exile } else { Zone::Graveyard };
                assert_eq!(arrival.destination, expected);
            }
        }
        ordinary_back.secondary_face.as_mut().unwrap().abilities.push(fixture_ability(
            format!("{CARD_A}:spell:Remembrance"), AbilityKind::Spell, vec![], vec![],
        ));
        assert!(validate_card(&ordinary_back, 6).is_err());
    }

    fn equip_target_predicate() -> ObjectPredicate {
        ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        }
    }

    fn puresteel_equip_grant(ability_id: String, minimum: i32) -> EquipGrant {
        let controlled_artifacts = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Artifact],
            ..ObjectPredicate::default()
        };
        EquipGrant {
            recipients: ObjectPredicate {
                subtypes_any: vec!["equipment".into()],
                ..controlled_artifacts.clone()
            },
            condition: PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate: controlled_artifacts,
                    reduction: QueryReduction::Count,
                },
                minimum,
            },
            ability: ability_id,
        }
    }

    fn granted_equip_activation(mana: ManaCost) -> ActivationSpec {
        ActivationSpec {
            access: super::super::ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Sorcery,
            cost: ActivationCost {
                mana,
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
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        }
    }

    fn puresteel_fixture(mana: ManaCost) -> CardDefinition {
        let granted_id = format!("{CARD_A}:granted:front:equip0");
        let mut card = base_card(vec![CardType::Creature]);
        card.subtypes = vec!["human".into(), "knight".into()];
        card.power = Some(2);
        card.toughness = Some(2);
        card.colors = vec![ManaColor::White];
        card.color_identity = vec![ManaColor::White];
        card.mana_cost = Some(ManaCost {
            generic: 0,
            colored: [2, 0, 0, 0, 0, 0],
        });
        card.abilities = vec![
            AbilityDefinition {
                id: format!("{CARD_A}:spell:front"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
            AbilityDefinition {
                id: format!("{CARD_A}:static:front:equip-grant"),
                kind: AbilityKind::EquipGrant {
                    grant: puresteel_equip_grant(granted_id.clone(), 3),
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
            },
            AbilityDefinition {
                id: granted_id,
                kind: AbilityKind::GrantedEquip {
                    activation: granted_equip_activation(mana),
                },
                targets: vec![TargetRequirement::Object {
                    predicate: equip_target_predicate(),
                }],
                instructions: vec![Operation::AttachSource { target: 0 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
        ];
        card
    }

    fn mana_ability(id: &str, color: ManaColor) -> AbilityDefinition {
        let mut bundle = [0; 6];
        bundle[color.index()] = 1;
        AbilityDefinition {
            id: id.into(),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: super::super::ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: zero_mana(),
                        tap_source: true,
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
                    result: ActivationResult::Mana(super::super::ManaOutput::FixedBundle(bundle)),
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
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
        }
    }

    #[test]
    fn equip_grant_and_granted_equip_validate_strictly() {
        let valid_zero = puresteel_fixture(zero_mana());
        assert!(validate_card(&valid_zero, 6).is_ok());
        assert!(validate_card(&valid_zero, 5).is_err());

        let valid_bounded = puresteel_fixture(ManaCost {
            generic: 1,
            colored: [0; 6],
        });
        assert!(validate_card(&valid_bounded, 6).is_ok());

        // Rejects excessive mana cost.
        let unbounded = puresteel_fixture(ManaCost {
            generic: MAX_GRANTED_EQUIP_MANA_VALUE as u16 + 1,
            colored: [0; 6],
        });
        assert!(validate_card(&unbounded, 6).is_err());

        // Rejects off-identity colored cost.
        let off_color = puresteel_fixture(ManaCost {
            generic: 0,
            colored: [0, 0, 1, 0, 0, 0],
        });
        assert!(validate_card(&off_color, 6).is_err());

        // Rejects missing sibling GrantedEquip.
        let mut missing_sibling = puresteel_fixture(zero_mana());
        missing_sibling.abilities.pop();
        assert!(validate_card(&missing_sibling, 6).is_err());

        // Rejects orphan GrantedEquip with no EquipGrant.
        let mut orphan = puresteel_fixture(zero_mana());
        orphan.abilities.remove(1);
        assert!(validate_card(&orphan, 6).is_err());

        // Rejects non-equipment recipient predicate.
        let mut wrong_recipient = puresteel_fixture(zero_mana());
        if let AbilityKind::EquipGrant { grant } = &mut wrong_recipient.abilities[1].kind {
            grant.recipients.subtypes_any.clear();
        }
        assert!(validate_card(&wrong_recipient, 6).is_err());

        // Rejects zero-minimum metalcraft condition.
        let mut empty_cond = puresteel_fixture(zero_mana());
        if let AbilityKind::EquipGrant { grant } = &mut empty_cond.abilities[1].kind {
            if let PublicCondition::QuantityAtLeast { minimum, .. } = &mut grant.condition {
                *minimum = 0;
            }
        }
        assert!(validate_card(&empty_cond, 6).is_err());
    }

    #[test]
    fn card_type_matrix_accepts_valid_combos_and_rejects_invalid_ones() {
        // Artifact Creature Enchantment (non-Aura).
        let mut ace = base_card(vec![
            CardType::Artifact,
            CardType::Creature,
            CardType::Enchantment,
        ]);
        ace.power = Some(3);
        ace.toughness = Some(3);
        ace.abilities.push(AbilityDefinition {
            id: format!("{CARD_A}:spell:front"),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        assert!(validate_card(&ace, 6).is_ok());

        // Snow Land (v5+).
        let mut snow_land = base_card(vec![CardType::Land]);
        snow_land.snow = true;
        snow_land.basic = true;
        snow_land.mana_cost = None;
        snow_land.subtypes = vec!["plains".into()];
        snow_land
            .abilities
            .push(mana_ability(&format!("{CARD_A}:mana:0"), ManaColor::White));
        assert!(validate_card(&snow_land, 5).is_ok());
        assert!(validate_card(&snow_land, 4).is_err());

        // World Enchantment (v6+).
        let mut world_enchant = base_card(vec![CardType::Enchantment]);
        world_enchant.world = true;
        world_enchant.abilities.push(AbilityDefinition {
            id: format!("{CARD_A}:spell:front"),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        assert!(validate_card(&world_enchant, 6).is_ok());
        assert!(validate_card(&world_enchant, 5).is_err());

        // Planeswalker with matching intrinsic loyalty counter (v6+).
        let mut pw = base_card(vec![CardType::Planeswalker]);
        pw.legendary = true;
        pw.abilities = vec![
            AbilityDefinition {
                id: format!("{CARD_A}:spell:front"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
            AbilityDefinition {
                id: format!("{CARD_A}:entry:loyalty"),
                kind: AbilityKind::Entry {
                    rule: EntryRule::IntrinsicCounter {
                        counter: CounterKind::Loyalty,
                        amount: 3,
                        required_type: Some(IntrinsicCounterType::Planeswalker),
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
            },
        ];
        assert!(validate_card(&pw, 6).is_ok());
        assert!(validate_card(&pw, 5).is_err());

        // Mismatched intrinsic counter type fails closed.
        let mut bad_battle = base_card(vec![CardType::Battle]);
        bad_battle.abilities = vec![
            AbilityDefinition {
                id: format!("{CARD_A}:spell:front"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
            AbilityDefinition {
                id: format!("{CARD_A}:entry:wrong"),
                kind: AbilityKind::Entry {
                    rule: EntryRule::IntrinsicCounter {
                        counter: CounterKind::Loyalty,
                        amount: 3,
                        required_type: Some(IntrinsicCounterType::Planeswalker),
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
            },
        ];
        assert!(validate_card(&bad_battle, 6).is_err());

        // Enchantment Land Saga (v6+) valid, rejected under v5 and if basic.
        let mut saga_land = base_card(vec![CardType::Enchantment, CardType::Land]);
        saga_land.mana_cost = None;
        saga_land.subtypes = vec!["saga".into()];
        saga_land.abilities = vec![
            mana_ability(&format!("{CARD_A}:mana:0"), ManaColor::Colorless),
            AbilityDefinition {
                id: format!("{CARD_A}:entry:lore"),
                kind: AbilityKind::Entry {
                    rule: EntryRule::IntrinsicCounter {
                        counter: CounterKind::Lore,
                        amount: 1,
                        required_type: Some(IntrinsicCounterType::Saga),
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
            },
        ];
        assert!(validate_card(&saga_land, 6).is_ok());
        assert!(validate_card(&saga_land, 5).is_err());
        saga_land.basic = true;
        assert!(validate_card(&saga_land, 6).is_err());
    }

    #[test]
    fn multi_mode_creature_power_damage_and_target_groups_validate_strictly() {
        let controller_creature = TargetRequirement::Object {
            predicate: equip_target_predicate(),
        };
        let opponent_creature = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::Opponent,
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
        };
        let mut modal_spell = base_card(vec![CardType::Instant]);
        modal_spell.abilities.push(AbilityDefinition {
            id: format!("{CARD_A}:spell:front"),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: vec![
                ModeDefinition {
                    id: ModeId(0),
                    targets: vec![controller_creature.clone(), opponent_creature.clone()],
                    instructions: vec![Operation::CreaturePowerDamage {
                        source: 0,
                        recipient: 1,
                        mode: CreatureDamageMode::Fight,
                    }],
                    target_groups: Vec::new(),
                    distinct_this_turn: false,
                },
                ModeDefinition {
                    id: ModeId(1),
                    targets: Vec::new(),
                    instructions: vec![Operation::Draw { amount: 1 }],
                    target_groups: Vec::new(),
                    distinct_this_turn: false,
                },
            ],
            mode_count: Some(2),
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        assert!(validate_card(&modal_spell, 6).is_ok());
        assert!(validate_card(&modal_spell, 5).is_err());

        // Mode count exceeding mode inventory fails closed.
        let mut over_count = modal_spell.clone();
        over_count.abilities[0].mode_count = Some(3);
        assert!(validate_card(&over_count, 6).is_err());

        // Swapped CreaturePowerDamage target indices fail closed.
        let mut swapped = modal_spell.clone();
        swapped.abilities[0].modes[0].instructions = vec![Operation::CreaturePowerDamage {
            source: 1,
            recipient: 0,
            mode: CreatureDamageMode::Fight,
        }];
        assert!(validate_card(&swapped, 6).is_err());

        // Up-to + distinct_controllers target group on a modal branch.
        let mut grouped_modal = modal_spell;
        grouped_modal.abilities[0].modes[1] = ModeDefinition {
            id: ModeId(1),
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            target_groups: vec![TargetGroup {
                id: TargetGroupId(0),
                requirement: TargetRequirement::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                },
                count: TargetCount::up_to(2),
                division: None,
                division_spec: None,
                distinct_controllers: true,
                same_owner: false,
                globally_distinct: false,
                different_from_groups: Vec::new(),
                same_player_group: None,
                shared_permanent_type_group: None,
                activation_opponent_comparison: None,
            }],
            distinct_this_turn: false,
        };
        assert!(validate_card(&grouped_modal, 6).is_ok());

        let mut comparison_spell = grouped_modal.clone();
        let group = &mut comparison_spell.abilities[0].modes[1].target_groups[0];
        *group = TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::OpponentPlayer,
            TargetCount::Fixed(1),
        );
        group.activation_opponent_comparison =
            Some(crate::game::artifacts::ActivationOpponentComparison::MoreLife);
        assert!(group.validate().is_ok());
        assert!(validate_card(&comparison_spell, 6).is_err());

        // distinct_controllers on graveyard target fails closed.
        grouped_modal.abilities[0].modes[1].target_groups[0].requirement =
            TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                },
            };
        assert!(validate_card(&grouped_modal, 6).is_err());
    }

    #[test]
    fn validate_ability_modes_variable_repeat_and_invalid_bounds() {
        let mode = |id: u16| ModeDefinition {
            id: ModeId(id),
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            target_groups: Vec::new(),
            distinct_this_turn: false,
        };
        let modal_card = |mode_count, min_modes, max_modes, allow_repeat_modes, num_modes| {
            let mut card = base_card(vec![CardType::Enchantment]);
            card.abilities.push(AbilityDefinition {
                id: format!("{CARD_A}:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            });
            card.abilities.push(AbilityDefinition {
                id: format!("{CARD_A}:trigger:front:n1"),
                kind: AbilityKind::Triggered {
                    event: TriggerEvent::SelfEnteredBattlefield,
                },
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: (0..num_modes).map(mode).collect(),
                mode_count,
                min_modes,
                max_modes,
                allow_repeat_modes,
                target_groups: Vec::new(),
            });
            card
        };

        // Black Market Connections (1..=3 of 3) & Flash Thompson (1..=2 of 2).
        let bmc = modal_card(None, Some(1), Some(3), false, 3);
        assert!(validate_card(&bmc, 6).is_ok());
        assert!(validate_card(&bmc, 5).is_err());
        let flash = modal_card(None, Some(1), Some(2), false, 2);
        assert!(validate_card(&flash, 6).is_ok());
        assert!(validate_card(&flash, 5).is_err());

        // Repeatable modes allowing max_modes > available modes up to 16.
        let repeat_3 = modal_card(None, Some(1), Some(3), true, 2);
        assert!(validate_card(&repeat_3, 6).is_ok());
        assert!(validate_card(&repeat_3, 5).is_err());
        let repeat_exact = modal_card(Some(3), None, None, true, 2);
        assert!(validate_card(&repeat_exact, 6).is_ok());

        // Matching exact mode_count + min == max == mode_count stays valid.
        let exact_match = modal_card(Some(2), Some(2), Some(2), false, 3);
        assert!(validate_card(&exact_match, 6).is_ok());

        // A V6 trigger may choose no modes if modes cannot repeat.
        let optional = modal_card(None, Some(0), Some(2), false, 3);
        assert!(validate_card(&optional, 6).is_ok());
        assert!(validate_card(&optional, 5).is_err());

        // Reject partial, conflicting, empty, inverted or excessive bounds.
        assert!(validate_card(&modal_card(None, Some(1), None, false, 3), 6).is_err());
        assert!(validate_card(&modal_card(None, None, Some(2), false, 3), 6).is_err());
        assert!(validate_card(&modal_card(Some(2), Some(1), Some(3), false, 3), 6).is_err());
        assert!(validate_card(&modal_card(None, Some(0), Some(2), true, 3), 6).is_err());
        assert!(validate_card(&modal_card(None, Some(0), Some(0), false, 3), 6).is_err());
        assert!(validate_card(&modal_card(None, Some(3), Some(2), false, 3), 6).is_err());
        assert!(validate_card(&modal_card(None, Some(1), Some(4), false, 3), 6).is_err());
        assert!(validate_card(&modal_card(None, Some(1), Some(17), true, 2), 6).is_err());
    }

    #[test]
    fn v6_damage_rules_groups_amounts_kindred_and_saga_final_chapter_validate() {
        // Widened AddAmount accepted on v6, rejected on v5.
        let mut dmg = base_card(vec![CardType::Enchantment]);
        dmg.abilities = vec![
            AbilityDefinition {
                id: format!("{CARD_A}:spell:front"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
            AbilityDefinition {
                id: format!("{CARD_A}:static:damage"),
                kind: AbilityKind::DamageRule {
                    rule: super::super::DamageRule::AddAmount {
                        source: ObjectPredicate {
                            controller: ControllerRelation::ContextController,
                            types_any: vec![CardType::Instant, CardType::Sorcery],
                            ..ObjectPredicate::default()
                        },
                        recipient: super::super::damage_rules::DamageRecipientPredicate::Opponent,
                        combat: Some(false),
                        amount: 2,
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
            },
        ];
        assert!(validate_card(&dmg, 6).is_ok());
        assert!(validate_card(&dmg, 5).is_err());

        // Undeclared different_from_groups reference fails closed.
        let bad_ref = vec![TargetGroup {
            different_from_groups: vec![TargetGroupId(3)],
            ..TargetGroup::new(
                TargetGroupId(0),
                TargetRequirement::Creature,
                TargetCount::Fixed(1),
            )
        }];
        assert!(validate_groups(6, &[], &bad_ref, None).is_err());

        // AmountExpr::Adjusted validated and version-gated.
        let mut adjusted_spell = base_card(vec![CardType::Sorcery]);
        adjusted_spell.abilities.push(AbilityDefinition {
            id: format!("{CARD_A}:spell:front"),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: vec![Operation::GainLifeAmount {
                amount: super::super::quantity::AmountExpr::Adjusted {
                    expr: Box::new(super::super::quantity::AmountExpr::Fixed(5)),
                    arithmetic: super::super::quantity::AmountArithmetic {
                        divisor: Some(2),
                        rounding: Some(super::super::quantity::RoundingMode::Up),
                        ..super::super::quantity::AmountArithmetic::default()
                    },
                },
                recipient: super::super::RecipientRef::Controller,
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        assert!(validate_card(&adjusted_spell, 6).is_ok());
        assert!(validate_card(&adjusted_spell, 5).is_err());

        // Saga final_chapter validation.
        let mut saga = base_card(vec![CardType::Enchantment]);
        saga.subtypes = vec!["saga".into()];
        saga.abilities = vec![AbilityDefinition {
            id: format!("{CARD_A}:spell:front"),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }];
        assert!(validate_saga_final_chapter(&saga, Some(3), 6).is_ok());
        assert!(validate_saga_final_chapter(&saga, Some(0), 6).is_err());
        assert!(validate_saga_final_chapter(&saga, Some(3), 5).is_err());
        let non_saga = base_card(vec![CardType::Creature]);
        assert!(validate_saga_final_chapter(&non_saga, Some(3), 6).is_err());
        saga.saga_final_chapter = Some(3);
        assert!(validate_card(&saga, 6).is_ok());
        assert!(validate_card(&saga, 5).is_err());
        saga.saga_final_chapter = Some(0);
        assert!(validate_card(&saga, 6).is_err());

        // KindredTypeFilter inside AnyGraveyard target predicate validated on v6.
        let mut kindred_spell = base_card(vec![CardType::Sorcery]);
        kindred_spell.abilities.push(AbilityDefinition {
            id: format!("{CARD_A}:spell:front"),
            kind: AbilityKind::Spell,
            targets: vec![TargetRequirement::AnyGraveyard {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    kindred: super::super::object_predicate::KindredTypeFilter {
                        required: true,
                        allowed_in_any: false,
                        excluded: false,
                    },
                    ..ObjectPredicate::default()
                },
                maximum_mana_value: None,
            }],
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        assert!(validate_card(&kindred_spell, 6).is_ok());
        assert!(validate_card(&kindred_spell, 5).is_err());

        // CardType::Kindred Instant / Sorcery combos (CR 308) require schema-v6.
        let mut kindred_instant = base_card(vec![CardType::Kindred, CardType::Instant]);
        kindred_instant.subtypes = vec!["faerie".into()];
        kindred_instant.abilities.push(AbilityDefinition {
            id: format!("{CARD_A}:spell:front"),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        assert!(validate_card(&kindred_instant, 6).is_ok());
        assert!(validate_card(&kindred_instant, 5).is_err());

        let mut standalone_kindred = base_card(vec![CardType::Kindred]);
        standalone_kindred.abilities.push(AbilityDefinition {
            id: format!("{CARD_A}:spell:front"),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        assert!(validate_card(&standalone_kindred, 6).is_err());

        let mut instant_sorcery = base_card(vec![CardType::Instant, CardType::Sorcery]);
        instant_sorcery.abilities.push(AbilityDefinition {
            id: format!("{CARD_A}:spell:front"),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        assert!(validate_card(&instant_sorcery, 6).is_err());

        // Order-independent CardType::Kindred combos (CR 308) on schema-v6.
        for paired in [
            CardType::Instant,
            CardType::Sorcery,
            CardType::Enchantment,
            CardType::Artifact,
            CardType::Creature,
            CardType::Land,
        ] {
            for card_types in [
                vec![CardType::Kindred, paired],
                vec![paired, CardType::Kindred],
            ] {
                let mut kindred_card = base_card(card_types);
                kindred_card.subtypes = vec!["elf".into()];
                if paired == CardType::Land {
                    kindred_card.mana_cost = None;
                    kindred_card
                        .abilities
                        .push(mana_ability(&format!("{CARD_A}:mana:0"), ManaColor::Colorless));
                } else {
                    if paired == CardType::Creature {
                        kindred_card.power = Some(1);
                        kindred_card.toughness = Some(1);
                    }
                    let instructions =
                        if matches!(paired, CardType::Instant | CardType::Sorcery) {
                            vec![Operation::Draw { amount: 1 }]
                        } else {
                            Vec::new()
                        };
                    kindred_card.abilities.push(AbilityDefinition {
                        id: format!("{CARD_A}:spell:front"),
                        kind: AbilityKind::Spell,
                        targets: Vec::new(),
                        instructions,
                        costs: None,
                        modes: Vec::new(),
                        mode_count: None,
                        min_modes: None,
                        max_modes: None,
                        allow_repeat_modes: false,
                        target_groups: Vec::new(),
                    });
                }
                assert!(validate_card(&kindred_card, 6).is_ok());
                assert!(validate_card(&kindred_card, 5).is_err());
            }
        }

        // Non-creature v6 keyword allowlist vs creature-only combat keywords.
        let invalid = |reason: &str| ArtifactError::new(reason);
        let allowed_non_creature = [
            super::super::Keyword::Flash,
            super::super::Keyword::SplitSecond,
            super::super::Keyword::Cascade,
            super::super::Keyword::Storm,
            super::super::Keyword::Rebound,
            super::super::Keyword::Changeling,
            super::super::Keyword::Devoid,
            super::super::Keyword::Extort,
            super::super::Keyword::Prowess,
            super::super::Keyword::Convoke,
            super::super::Keyword::Delve,
            super::super::Keyword::Protection,
            super::super::Keyword::Ward,
            super::super::Keyword::Hexproof,
            super::super::Keyword::Shroud,
            super::super::Keyword::Indestructible,
            super::super::Keyword::Phasing,
            super::super::Keyword::Banding,
            super::super::Keyword::Modular,
            super::super::Keyword::Sunburst,
            super::super::Keyword::Persist,
            super::super::Keyword::Undying,
        ];
        for keyword in allowed_non_creature {
            let mut non_creature = base_card(vec![CardType::Enchantment]);
            non_creature.keywords = vec![keyword];
            assert!(validate_keyword_gating(&non_creature, false, 6, &invalid).is_ok());
            assert!(validate_keyword_gating(&non_creature, false, 5, &invalid).is_err());
        }
        let mut artifact_indestructible = base_card(vec![CardType::Artifact]);
        artifact_indestructible.keywords = vec![super::super::Keyword::Indestructible];
        assert!(validate_keyword_gating(&artifact_indestructible, false, 4, &invalid).is_ok());
        assert!(validate_keyword_gating(&artifact_indestructible, false, 3, &invalid).is_err());

        for keyword in [
            super::super::Keyword::Flying,
            super::super::Keyword::Trample,
            super::super::Keyword::Deathtouch,
            super::super::Keyword::Menace,
            super::super::Keyword::Infect,
        ] {
            let mut non_creature = base_card(vec![CardType::Enchantment]);
            non_creature.keywords = vec![keyword];
            assert!(validate_keyword_gating(&non_creature, false, 6, &invalid).is_err());
        }
    }

    #[test]
    fn dormant_combat_keywords_require_their_permanent_and_animation_scope() {
        use super::super::Keyword;
        let land = base_card(vec![CardType::Land]);
        assert!(is_v6_non_creature_keyword_allowed(&land,Keyword::Vigilance));
        assert!(!is_v6_non_creature_keyword_allowed(&land,Keyword::Flying));
        let mut artifact = base_card(vec![CardType::Artifact]);
        assert!(!is_v6_non_creature_keyword_allowed(&artifact,Keyword::Flying));
        let mut activation = super::super::ActivationSpec::from_v1(super::super::ManaColor::Blue);
        activation.result = super::super::ActivationResult::Stack;
        artifact.abilities.push(super::super::fixture_ability("animate",
            AbilityKind::Activated {activation},vec![],vec![
            serde_json::from_value::<super::super::Operation>(serde_json::json!({
                "op":"modify_source_characteristics","card_types":["artifact","creature"],
                "base_power":1,"base_toughness":1
            })).unwrap()
        ]));
        assert!(is_v6_non_creature_keyword_allowed(&artifact,Keyword::Flying));
        assert!(!is_v6_non_creature_keyword_allowed(&artifact,Keyword::Vigilance));
    }

    #[test]
    fn v6_stat_definitions_vehicles_and_scoped_keywords_validate_strictly() {
        use super::super::Keyword;
        use super::super::quantity::DefinedStat;

        let battlefield_creatures = QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: equip_target_predicate(),
            reduction: QueryReduction::Count,
        };
        let stat_ability = |id: &str, characteristic: EffectiveStat, offset: i32| {
            AbilityDefinition {
                id: id.into(),
                kind: AbilityKind::StatDefinition {
                    definition: DefinedStat {
                        characteristic,
                        quantity: battlefield_creatures.clone(),
                        offset,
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
            }
        };
        let empty_spell = || AbilityDefinition {
            id: format!("{CARD_A}:spell:front"),
            kind: AbilityKind::Spell,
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

        // Per-axis StatDefinition uniqueness: */* allowed on v6, rejected on v5.
        let mut star_star = base_card(vec![CardType::Creature]);
        star_star.abilities = vec![
            empty_spell(),
            stat_ability(&format!("{CARD_A}:stat:power"), EffectiveStat::Power, 0),
            stat_ability(
                &format!("{CARD_A}:stat:toughness"),
                EffectiveStat::Toughness,
                0,
            ),
        ];
        assert!(validate_card(&star_star, 6).is_ok());
        assert!(validate_card(&star_star, 5).is_err());

        // Duplicate Power StatDefinition fails even on v6.
        let mut dup_power = base_card(vec![CardType::Creature]);
        dup_power.toughness = Some(2);
        dup_power.abilities = vec![
            empty_spell(),
            stat_ability(&format!("{CARD_A}:stat:p0"), EffectiveStat::Power, 0),
            stat_ability(&format!("{CARD_A}:stat:p1"), EffectiveStat::Power, 0),
        ];
        assert!(validate_card(&dup_power, 6).is_err());

        // Non-zero offset requires v6; v6-only QueryDomain requires v6.
        let mut offset_stat = base_card(vec![CardType::Creature]);
        offset_stat.toughness = Some(2);
        offset_stat.abilities = vec![
            empty_spell(),
            stat_ability(&format!("{CARD_A}:stat:power"), EffectiveStat::Power, 1),
        ];
        assert!(validate_card(&offset_stat, 6).is_ok());
        assert!(validate_card(&offset_stat, 5).is_err());

        let mut v6_domain_stat = base_card(vec![CardType::Creature]);
        v6_domain_stat.toughness = Some(2);
        v6_domain_stat.abilities = vec![
            empty_spell(),
            AbilityDefinition {
                id: format!("{CARD_A}:stat:power"),
                kind: AbilityKind::StatDefinition {
                    definition: DefinedStat {
                        characteristic: EffectiveStat::Power,
                        quantity: QueryQuantity {
                            domain: QueryDomain::ControllerDevotion(ManaColor::Red),
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                ..ObjectPredicate::default()
                            },
                            reduction: QueryReduction::Count,
                        },
                        offset: 0,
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
            },
        ];
        assert!(validate_card(&v6_domain_stat, 6).is_ok());
        assert!(validate_card(&v6_domain_stat, 5).is_err());

        // Vehicle printed P/T (CR 301.7b) allowed on v6, rejected on v5 and non-vehicles.
        let mut vehicle = base_card(vec![CardType::Artifact]);
        vehicle.subtypes = vec!["vehicle".into()];
        vehicle.power = Some(3);
        vehicle.toughness = Some(3);
        vehicle.abilities = vec![empty_spell()];
        assert!(validate_card(&vehicle, 6).is_ok());
        assert!(validate_card(&vehicle, 5).is_err());

        let mut non_vehicle = vehicle.clone();
        non_vehicle.subtypes.clear();
        assert!(validate_card(&non_vehicle, 6).is_err());

        let mut partial_vehicle = vehicle.clone();
        partial_vehicle.toughness = None;
        assert!(validate_card(&partial_vehicle, 6).is_err());

        // Vehicle combat keywords allowed only on Artifact Vehicles under v6
        // (exact 17-keyword parity with `lowering::battles_vehicles::is_v6_vehicle_keyword_allowed`).
        let invalid = |reason: &str| ArtifactError::new(reason);
        for keyword in [
            Keyword::Flying,
            Keyword::Vigilance,
            Keyword::Menace,
            Keyword::Trample,
            Keyword::Reach,
            Keyword::Haste,
            Keyword::FirstStrike,
            Keyword::DoubleStrike,
            Keyword::Lifelink,
            Keyword::Deathtouch,
            Keyword::Defender,
            Keyword::Skulk,
            Keyword::Shadow,
            Keyword::Horsemanship,
            Keyword::Infect,
            Keyword::Wither,
            Keyword::Toxic,
        ] {
            let mut kw_vehicle = vehicle.clone();
            kw_vehicle.keywords = vec![keyword];
            assert!(validate_keyword_gating(&kw_vehicle, false, 6, &invalid).is_ok());
            assert!(validate_keyword_gating(&kw_vehicle, false, 5, &invalid).is_err());

            let mut kw_artifact = base_card(vec![CardType::Artifact]);
            kw_artifact.keywords = vec![keyword];
            assert!(validate_keyword_gating(&kw_artifact, false, 6, &invalid).is_err());
        }
        let mut vehicle_annihilator = vehicle.clone();
        vehicle_annihilator.keywords = vec![Keyword::Annihilator];
        assert!(validate_keyword_gating(&vehicle_annihilator, false, 6, &invalid).is_err());

        // Bestow grants attachment form on schema-v6+ (CR 702.103).
        let mut bestow_card = base_card(vec![CardType::Enchantment, CardType::Creature]);
        bestow_card.power = Some(2);
        bestow_card.toughness = Some(2);
        bestow_card.abilities = vec![
            empty_spell(),
            AbilityDefinition {
                id: format!("{CARD_A}:cast:bestow"),
                kind: AbilityKind::CastPermission {
                    permission: super::super::CastPermission::Bestow {
                        mana: ManaCost {
                            generic: 3,
                            colored: [1, 0, 0, 0, 0, 0],
                        },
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
            },
        ];
        assert!(validate_card(&bestow_card, 6).is_ok());
        assert!(validate_card(&bestow_card, 5).is_err());

        // Wither allowed on Instant/Sorcery under v6 (CR 702.80a), rejected elsewhere / < v6.
        for spell_type in [CardType::Instant, CardType::Sorcery] {
            let mut wither_spell = base_card(vec![spell_type]);
            wither_spell.keywords = vec![Keyword::Wither];
            assert!(validate_keyword_gating(&wither_spell, false, 6, &invalid).is_ok());
            assert!(validate_keyword_gating(&wither_spell, false, 5, &invalid).is_err());
        }
        let mut wither_enchant = base_card(vec![CardType::Enchantment]);
        wither_enchant.keywords = vec![Keyword::Wither];
        assert!(validate_keyword_gating(&wither_enchant, false, 6, &invalid).is_err());
    }

    #[test]
    fn v6_target_keywords_all_allows_non_defender_keywords_and_keeps_token_gated() {
        use super::super::Keyword;

        let mut destroy_flying = base_card(vec![CardType::Instant]);
        destroy_flying.abilities.push(AbilityDefinition {
            id: format!("{CARD_A}:spell:front"),
            kind: AbilityKind::Spell,
            targets: vec![TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    keywords_all: vec![Keyword::Flying],
                    ..ObjectPredicate::default()
                },
            }],
            instructions: vec![Operation::Destroy { target: 0 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        assert!(validate_card(&destroy_flying, 6).is_ok());
        assert!(validate_card(&destroy_flying, 5).is_err());

        // Defender remains allowed on v4+.
        let mut destroy_defender = destroy_flying.clone();
        if let TargetRequirement::Object { predicate } =
            &mut destroy_defender.abilities[0].targets[0]
        {
            predicate.keywords_all = vec![Keyword::Defender];
        }
        assert!(validate_card(&destroy_defender, 4).is_ok());

        // Token predicate on battlefield Object target passes on v6 (evaluated by actions::targets)
        // and stays gated on v5, OwnGraveyard, and non-battlefield zones.
        let mut token_target = destroy_flying;
        if let TargetRequirement::Object { predicate } = &mut token_target.abilities[0].targets[0]
        {
            predicate.keywords_all.clear();
            predicate.token = Some(true);
        }
        assert!(validate_card(&token_target, 6).is_ok());
        assert!(validate_card(&token_target, 5).is_err());

        let mut gy_token_target = token_target.clone();
        if let TargetRequirement::Object { predicate } =
            &mut gy_token_target.abilities[0].targets[0]
        {
            predicate.zones = vec![Zone::Graveyard];
        }
        assert!(validate_card(&gy_token_target, 6).is_err());

        let mut own_gy_token_target = token_target;
        own_gy_token_target.abilities[0].targets[0] = TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                token: Some(true),
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        };
        assert!(validate_card(&own_gy_token_target, 6).is_err());
    }

    #[test]
    fn delayed_trigger_schedule_requires_v6_delayed_boundary_companion() {
        use super::super::instruction::DelayedScheduleTiming;

        let companion_id = format!("{CARD_A}:trigger:front:delayed:0");
        let make_card = |companion: Option<AbilityDefinition>, target_id: &str| {
            let mut card = base_card(vec![CardType::Sorcery]);
            card.abilities.push(AbilityDefinition {
                id: format!("{CARD_A}:spell:front"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: vec![Operation::ScheduleDelayedTrigger {
                    timing: DelayedScheduleTiming::NextAnyUpkeep,
                    ability_id: target_id.into(),
                    bind_source: false,
                    object_binding: None,
                }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            });
            if let Some(comp) = companion {
                card.abilities.push(comp);
            }
            card
        };

        let valid_companion = AbilityDefinition {
            id: companion_id.clone(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::DelayedBoundary,
            },
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };

        // Valid v6 DelayedBoundary companion.
        let valid = make_card(Some(valid_companion.clone()), &companion_id);
        assert!(validate_card(&valid, 6).is_ok());
        assert!(validate_card(&valid, 5).is_err());

        // Missing companion fails closed.
        let missing = make_card(None, &companion_id);
        assert!(validate_card(&missing, 6).is_err());

        // Self-reference fails closed.
        let self_ref_id = format!("{CARD_A}:spell:front");
        let self_ref = make_card(Some(valid_companion.clone()), &self_ref_id);
        assert!(validate_card(&self_ref, 6).is_err());

        // Non-DelayedBoundary triggered companion fails closed.
        let mut wrong_event = valid_companion;
        wrong_event.kind = AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        };
        let bad_event_card = make_card(Some(wrong_event), &companion_id);
        assert!(validate_card(&bad_event_card, 6).is_err());
    }

    #[test]
    fn untap_step_rule_requires_v6_and_validates_descriptor() {
        use super::super::{UntapStepRule, UntapStepRuleKind};

        let make_card = |rule: UntapStepRule| {
            let mut card = base_card(vec![CardType::Enchantment]);
            card.abilities = vec![
                AbilityDefinition {
                    id: format!("{CARD_A}:spell:front"),
                    kind: AbilityKind::Spell,
                    targets: Vec::new(),
                    instructions: Vec::new(),
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
                AbilityDefinition {
                    id: format!("{CARD_A}:static:front:untap"),
                    kind: AbilityKind::UntapStepRule { rule },
                    targets: Vec::new(),
                    instructions: Vec::new(),
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
            ];
            card
        };

        let valid = make_card(UntapStepRule::new(UntapStepRuleKind::ProhibitSource {
            source_must_be_untapped: false,
        }));
        assert!(validate_card(&valid, 6).is_ok());
        assert!(validate_card(&valid, 5).is_err());

        let invalid = make_card(UntapStepRule::new(
            UntapStepRuleKind::FixedSelectionLimit {
                max: 0,
                predicate: None,
                source_must_be_untapped: false,
            },
        ));
        assert!(validate_card(&invalid, 6).is_err());
    }

    #[test]
    fn v6_admits_a_nonmana_land_with_its_exact_legendary_banding_grant() {
        use crate::game::combat::BandQuality;
        let mut card = base_card(vec![CardType::Land]);
        card.mana_cost = None;
        let grant = |legendary| AbilityKind::BandsWithOther {
            recipients: RecipientBinding::Battlefield {
                predicate: super::super::ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature],
                    colors_all: vec![ManaColor::White],
                    legendary,
                    ..Default::default()
                },
            },
            quality: BandQuality::Legendary,
        };
        card.abilities = vec![AbilityDefinition {
            id: format!("{CARD_A}:static:front:n1"),
            kind: grant(Some(true)),
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }];
        assert!(validate_card(&card, 6).is_ok());
        assert!(validate_card(&card, 5).is_err());

        let mut basic = card.clone();
        basic.basic = true;
        assert!(validate_card(&basic, 6).is_err());

        let mut missing_legendary_filter = card.clone();
        missing_legendary_filter.abilities[0].kind = grant(None);
        assert!(validate_card(&missing_legendary_filter, 6).is_err());

        card.abilities.clear();
        assert!(validate_card(&card, 6).is_err());
    }

    #[test]
    fn v6_allows_multi_ability_nonmana_search_land_without_weakening_v5() {
        use super::super::activation_requirements::ActivationRequirements;
        use super::super::library::{BasicLandDestination, LibraryInstruction};
        use super::super::{ActivationAccess, ActivationCost};

        let fetch_ability = AbilityDefinition {
            id: format!("{CARD_A}:activated:front:0"),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: zero_mana(),
                        tap_source: true,
                        untap_source: false,
                        sacrifice_source: true,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        energy_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            },
            targets: Vec::new(),
            instructions: vec![Operation::Library {
                instruction: LibraryInstruction::SearchBasicLand {
                    destination: BasicLandDestination::BattlefieldTapped,
                },
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let utility_ability = AbilityDefinition {
            id: format!("{CARD_A}:activated:front:1"),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 1,
                            colored: [0; 6],
                        },
                        tap_source: true,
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
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            },
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };

        let mut card = base_card(vec![CardType::Land]);
        card.mana_cost = None;
        card.abilities = vec![fetch_ability, utility_ability.clone()];
        assert!(validate_card(&card, 6).is_ok());
        assert!(validate_card(&card, 5).is_err());

        // Under schema-v6, non-basic lands with non-empty abilities in the
        // allowlist pass even without a search ability; v5 stays gated.
        let mut no_search = base_card(vec![CardType::Land]);
        no_search.mana_cost = None;
        no_search.abilities = vec![utility_ability.clone()];
        assert!(validate_card(&no_search, 6).is_ok());
        assert!(validate_card(&no_search, 5).is_err());

        // Empty non-basic lands, basic lands without mana, and lands with
        // disallowed ability kinds (such as Spell) still fail closed on v6.
        let mut empty_land = base_card(vec![CardType::Land]);
        empty_land.mana_cost = None;
        assert!(validate_card(&empty_land, 6).is_err());

        let mut basic_nonmana = no_search.clone();
        basic_nonmana.basic = true;
        assert!(validate_card(&basic_nonmana, 6).is_err());

        let mut spell_land = base_card(vec![CardType::Land]);
        spell_land.mana_cost = None;
        spell_land.abilities = vec![AbilityDefinition {
            id: format!("{CARD_A}:spell:front"),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }];
        assert!(validate_card(&spell_land, 6).is_err());
    }

    #[test]
    fn v6_allows_nonland_absent_mana_cost_and_keeps_v5_strict() {
        let mut card = base_card(vec![CardType::Sorcery]);
        card.mana_cost = None;
        card.abilities = vec![AbilityDefinition {
            id: format!("{CARD_A}:spell:front"),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }];
        assert!(validate_card(&card, 6).is_ok());
        assert!(validate_card(&card, 5).is_err());

        // Lands and tokens must still never carry a printed mana cost on v6.
        let mut land_with_cost = base_card(vec![CardType::Land]);
        land_with_cost.abilities = vec![mana_ability(&format!("{CARD_A}:mana:0"), ManaColor::Colorless)];
        assert!(validate_card(&land_with_cost, 6).is_err());
    }

    #[test]
    fn v6_accepts_search_library_fetchlands_multi_mana_lands_madness_and_equipment_attach() {
        use super::super::activation_requirements::ActivationRequirements;
        use super::super::library::LibraryInstruction;
        use super::super::private_selection::{
            LibraryCardFilter, LibrarySearchDestination, LibrarySelection,
        };
        use super::super::{ActivationAccess, ActivationCost, ManaOutput};

        let make_fetch_land = |filter: LibraryCardFilter, destination: LibrarySearchDestination| {
            let mut card = base_card(vec![CardType::Land]);
            card.mana_cost = None;
            card.abilities = vec![AbilityDefinition {
                id: format!("{CARD_A}:activated:front:0"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: zero_mana(),
                            tap_source: true,
                            untap_source: false,
                            sacrifice_source: true,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            energy_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                targets: Vec::new(),
                instructions: vec![Operation::Library {
                    instruction: LibraryInstruction::Selection {
                        selection: LibrarySelection::SearchLibrary {
                            filter,
                            max_count: 1,
                            destination,
                            reveal: false,
                            max_count_expr: None,
                            ordered: false,
                            exile_free_cast_this_turn: false,
                        },
                    },
                }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }];
            card
        };

        // Prismatic Vista (basic land search to battlefield untapped) passes v6, rejected on v5.
        let vista = make_fetch_land(
            LibraryCardFilter {
                types_all: vec![CardType::Land],
                supertypes_all: vec!["basic".into()],
                ..LibraryCardFilter::default()
            },
            LibrarySearchDestination::Battlefield,
        );
        assert!(validate_card(&vista, 6).is_ok());
        assert!(validate_card(&vista, 5).is_err());

        // Non-land or Hand destination search lands (e.g. Eye of Ugin) pass v6, remain rejected on v5.
        let non_land = make_fetch_land(
            LibraryCardFilter {
                types_all: vec![CardType::Creature],
                ..LibraryCardFilter::default()
            },
            LibrarySearchDestination::Battlefield,
        );
        assert!(validate_card(&non_land, 6).is_ok());
        assert!(validate_card(&non_land, 5).is_err());
        let to_hand = make_fetch_land(
            LibraryCardFilter {
                types_all: vec![CardType::Land],
                ..LibraryCardFilter::default()
            },
            LibrarySearchDestination::Hand,
        );
        assert!(validate_card(&to_hand, 6).is_ok());
        assert!(validate_card(&to_hand, 5).is_err());

        // Multi-mana land with non-unit bundle (e.g. Crystal Vein / Havenwood Battleground).
        let mut sac_mana_land = base_card(vec![CardType::Land]);
        sac_mana_land.mana_cost = None;
        sac_mana_land.abilities = vec![
            mana_ability(&format!("{CARD_A}:mana:0"), ManaColor::Colorless),
            AbilityDefinition {
                id: format!("{CARD_A}:mana:1"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: zero_mana(),
                            tap_source: true,
                            untap_source: false,
                            sacrifice_source: true,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            energy_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 2])),
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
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
            },
        ];
        assert!(validate_card(&sac_mana_land, 6).is_ok());
        assert!(validate_card(&sac_mana_land, 5).is_err());

        // Madness instant/sorcery SelfCardDiscarded trigger passes v6, rejected on v5.
        let mut madness_spell = base_card(vec![CardType::Sorcery]);
        madness_spell.abilities = vec![
            AbilityDefinition {
                id: format!("{CARD_A}:spell:front"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: vec![Operation::Draw { amount: 1 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
            AbilityDefinition {
                id: format!("{CARD_A}:trigger:front:madness"),
                kind: AbilityKind::Triggered {
                    event: TriggerEvent::SelfCardDiscarded,
                },
                targets: Vec::new(),
                instructions: vec![Operation::Draw { amount: 1 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
        ];
        assert!(validate_card(&madness_spell, 6).is_ok());
        assert!(validate_card(&madness_spell, 5).is_err());

        // Equipment with ordinary Equip may also carry instant-speed or non-ETB triggered attach under v6.
        let mut equipment = base_card(vec![CardType::Artifact]);
        equipment.subtypes = vec!["equipment".into()];
        let equip_target = vec![TargetRequirement::Object {
            predicate: equip_target_predicate(),
        }];
        equipment.abilities = vec![
            AbilityDefinition {
                id: format!("{CARD_A}:spell:front"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
            AbilityDefinition {
                id: format!("{CARD_A}:activated:equip"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Sorcery,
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
                            energy_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                targets: equip_target.clone(),
                instructions: vec![Operation::AttachSource { target: 0 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
            AbilityDefinition {
                id: format!("{CARD_A}:activated:instant_attach"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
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
                            energy_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                targets: equip_target.clone(),
                instructions: vec![Operation::AttachSource { target: 0 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
            AbilityDefinition {
                id: format!("{CARD_A}:trigger:face_up_attach"),
                kind: AbilityKind::Triggered {
                    event: TriggerEvent::SelfAttacked,
                },
                targets: equip_target,
                instructions: vec![Operation::AttachSource { target: 0 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
        ];
        assert!(validate_card(&equipment, 6).is_ok());
        assert!(validate_card(&equipment, 5).is_err());
    }

    #[test]
    fn opponent_attachment_requires_equipment_sorcery_activation_and_exact_target() {
        use crate::game::artifacts::{ActivationAccess, fixture_ability, fixture_catalog_v6};
        let mut equipment = base_card(vec![CardType::Artifact]);
        equipment.subtypes = vec!["equipment".into()];
        equipment.abilities.push(fixture_ability(
            format!("{CARD_A}:spell"), AbilityKind::Spell, vec![], vec![],
        ));
        equipment.abilities.push(fixture_ability(
            format!("{CARD_A}:attach"),
            AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Sorcery,
                    cost: ActivationCost {
                        mana: ManaCost { generic: 1, colored: [0; 6] },
                        tap_source: false, untap_source: false,
                        sacrifice_source: false, exile_source: false, discard_source: false,
                        life_payment: 0, energy_payment: 0, loyalty_delta: None, crew_power: None,
                        selected_cost: None, station: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            },
            vec![TargetRequirement::Object { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Creature],
                controller: ControllerRelation::Opponent,
                ..Default::default()
            }}],
            vec![Operation::AttachSource { target: 0 }],
        ));
        equipment.abilities.push(fixture_ability(
            format!("{CARD_A}:modifier"),
            AbilityKind::Continuous {
                modifier: crate::game::artifacts::ContinuousModifier {
                    recipients: RecipientBinding::AttachedObject {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            ..Default::default()
                        },
                    },
                    modifier: crate::game::layers::Modifier { power: 2, ..Default::default() },
                },
            },
            vec![], vec![],
        ));
        equipment.abilities.push(fixture_ability(
            format!("{CARD_A}:goad"),
            AbilityKind::AttachedGoad {
                source_subtype: crate::game::artifacts::AttachedGoadSubtype::Equipment,
            },
            vec![], vec![],
        ));
        fixture_catalog_v6(vec![equipment.clone()]).unwrap();
        assert!(!ordinary_equip(&equipment.abilities[1]));
        assert!(validate_card(&equipment, 5).is_err());
        let mut bad = equipment.clone();
        bad.subtypes.clear();
        assert!(fixture_catalog_v6(vec![bad]).is_err());
        let mut bad = equipment.clone();
        if let AbilityKind::Activated { activation } = &mut bad.abilities[1].kind {
            activation.timing = ActivationTiming::Priority;
        }
        assert!(fixture_catalog_v6(vec![bad]).is_err());
        if let TargetRequirement::Object { predicate } = &mut equipment.abilities[1].targets[0] {
            predicate.controller = ControllerRelation::Any;
        }
        assert!(fixture_catalog_v6(vec![equipment]).is_err());
    }

    #[test]
    fn v6_verified_equip_activation_admits_equipment_without_changing_ordinary_equip() {
        use super::super::ActivationAccess;
        let mut equipment = base_card(vec![CardType::Artifact]);
        equipment.subtypes = vec!["equipment".into()];
        let equip_target = vec![TargetRequirement::Object {
            predicate: equip_target_predicate(),
        }];
        let equip_ability = AbilityDefinition {
            id: format!("{CARD_A}:activated:equip"),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Sorcery,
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
                        life_payment: 3,
                        energy_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements {
                        attachment: Some(
                            crate::game::artifacts::activation_requirements::AttachmentActivation::Equip,
                        ),
                        ..ActivationRequirements::default()
                    },
                },
            },
            targets: equip_target,
            instructions: vec![Operation::AttachSource { target: 0 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        equipment.abilities = vec![
            AbilityDefinition {
                id: format!("{CARD_A}:spell:front"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
            equip_ability,
        ];
        assert!(validate_card(&equipment, 6).is_ok());
        assert!(!ordinary_equip(&equipment.abilities[1]));
        assert!(validate_card(&equipment, 5).is_err());

        let mut non_equipment = equipment.clone();
        non_equipment.subtypes.clear();
        assert!(validate_card(&non_equipment, 6).is_err());
    }

    #[test]
    fn qualified_continuous_group_wires_validate_group() {
        use crate::game::artifacts::{ContinuousModifier, QualifiedContinuousModifier};
        use crate::game::combat::declaration_rules::DeclarationRestriction;
        use crate::game::layers::Modifier;

        let empty_qualified = |power: i32, toughness: i32| QualifiedContinuousModifier {
            base: ContinuousModifier {
                recipients: RecipientBinding::Battlefield {
                    predicate: equip_target_predicate(),
                },
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power,
                    toughness,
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
            control_change: None,
            station_symbols: None,
        };

        let base_anthem = empty_qualified(1, 1);
        let mut bound_rule = empty_qualified(0, 0);
        bound_rule.declaration_rules = vec![DeclarationRestriction::CantBlock];

        let group_card = |modifiers: Vec<QualifiedContinuousModifier>| {
            let mut card = base_card(vec![CardType::Creature]);
            card.power = Some(2);
            card.toughness = Some(2);
            card.abilities = vec![
                AbilityDefinition {
                    id: format!("{CARD_A}:spell:front"),
                    kind: AbilityKind::Spell,
                    targets: Vec::new(),
                    instructions: Vec::new(),
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
                AbilityDefinition {
                    id: format!("{CARD_A}:static:group"),
                    kind: AbilityKind::QualifiedContinuousGroup { modifiers },
                    targets: Vec::new(),
                    instructions: Vec::new(),
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
            ];
            card
        };

        // Unqualified base modifier paired with a qualified sibling is admitted on v6 only.
        let mixed = group_card(vec![base_anthem.clone(), bound_rule.clone()]);
        assert!(validate_card(&mixed, 6).is_ok());
        assert!(validate_card(&mixed, 5).is_err());

        // Two-member plain unqualified group (e.g., Scion of Draco) is admitted on v6 only.
        let all_unqualified = group_card(vec![base_anthem.clone(), base_anthem.clone()]);
        assert!(validate_card(&all_unqualified, 6).is_ok());
        assert!(validate_card(&all_unqualified, 5).is_err());

        // Single-member unqualified group stays rejected on v6.
        let single_unqualified = group_card(vec![base_anthem]);
        assert!(validate_card(&single_unqualified, 6).is_err());

        // Empty unqualified modifier stays rejected even alongside a qualified sibling.
        let empty_in_group = group_card(vec![empty_qualified(0, 0), bound_rule]);
        assert!(validate_card(&empty_in_group, 6).is_err());
    }

    #[test]
    fn modal_activated_stack_ability_requires_v6_and_valid_modes() {
        use super::super::{ActivationAccess, ManaOutput};

        let predicate_of = |card_type: CardType| ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![card_type],
            ..ObjectPredicate::default()
        };
        let fungus_modes = || {
            vec![
                ModeDefinition {
                    id: ModeId(0),
                    targets: vec![TargetRequirement::Object {
                        predicate: predicate_of(CardType::Artifact),
                    }],
                    instructions: vec![Operation::Destroy { target: 0 }],
                    target_groups: Vec::new(),
                    distinct_this_turn: false,
                },
                ModeDefinition {
                    id: ModeId(1),
                    targets: vec![TargetRequirement::Object {
                        predicate: predicate_of(CardType::Enchantment),
                    }],
                    instructions: vec![Operation::Destroy { target: 0 }],
                    target_groups: Vec::new(),
                    distinct_this_turn: false,
                },
                ModeDefinition {
                    id: ModeId(2),
                    targets: Vec::new(),
                    instructions: vec![Operation::Draw { amount: 1 }],
                    target_groups: Vec::new(),
                    distinct_this_turn: false,
                },
            ]
        };
        let creature_with_ability = |ability: AbilityDefinition| {
            let mut card = base_card(vec![CardType::Creature]);
            card.power = Some(1);
            card.toughness = Some(1);
            card.abilities = vec![
                AbilityDefinition {
                    id: format!("{CARD_A}:spell:front"),
                    kind: AbilityKind::Spell,
                    targets: Vec::new(),
                    instructions: Vec::new(),
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
                ability,
            ];
            card
        };

        let modal_stack = creature_with_ability(AbilityDefinition {
            id: format!("{CARD_A}:activated:fungus"),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 2,
                            colored: [0; 6],
                        },
                        tap_source: false,
                        untap_source: false,
                        sacrifice_source: true,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        energy_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: fungus_modes(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        assert!(validate_card(&modal_stack, 6).is_ok());
        assert!(validate_card(&modal_stack, 5).is_err());

        // Modal activated ability with top-level instructions fails closed.
        let mut with_top_instructions = modal_stack.clone();
        with_top_instructions.abilities[1].instructions = vec![Operation::Draw { amount: 1 }];
        assert!(validate_card(&with_top_instructions, 6).is_err());

        // Modal mana activation stays rejected.
        let modal_mana = creature_with_ability(AbilityDefinition {
            id: format!("{CARD_A}:activated:mana_modal"),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: zero_mana(),
                        tap_source: true,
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
                    result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 1, 0])),
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: fungus_modes(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        assert!(validate_card(&modal_mana, 6).is_err());

        // Priority-timing {0} battlefield stack activation is admitted on schema-v6
        // and remains rejected on schema-v4/v5.
        let zero_stack = creature_with_ability(AbilityDefinition {
            id: format!("{CARD_A}:activated:zero"),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: zero_mana(),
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
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            },
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        assert!(validate_card(&zero_stack, 6).is_ok());
        assert!(validate_card(&zero_stack, 5).is_err());
        assert!(validate_card(&zero_stack, 4).is_err());

        // Non-Equip sorcery {0} stack activation is also admitted on v6 and rejected on v4/v5.
        let mut zero_sorcery = zero_stack.clone();
        if let AbilityKind::Activated { activation } = &mut zero_sorcery.abilities[1].kind {
            activation.timing = ActivationTiming::Sorcery;
        }
        assert!(validate_card(&zero_sorcery, 6).is_ok());
        assert!(validate_card(&zero_sorcery, 5).is_err());
        assert!(validate_card(&zero_sorcery, 4).is_err());

        // CR 702.179 max speed uses ActivationRequirements::condition = PublicCondition::ControllerMaxSpeed.
        let mut max_speed_stack = zero_stack;
        if let AbilityKind::Activated { activation } = &mut max_speed_stack.abilities[1].kind {
            activation.requirements.condition =
                Some(super::super::quantity::PublicCondition::ControllerMaxSpeed);
        }
        assert!(validate_card(&max_speed_stack, 6).is_ok());
        assert!(validate_card(&max_speed_stack, 5).is_err());
        assert!(validate_card(&max_speed_stack, 4).is_err());

        let max_speed_mana = creature_with_ability(AbilityDefinition {
            id: format!("{CARD_A}:activated:max_speed_mana"),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: zero_mana(),
                        tap_source: true,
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
                    result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1])),
                    spend_restriction: None,
                    requirements: ActivationRequirements {
                        condition: Some(super::super::quantity::PublicCondition::ControllerMaxSpeed),
                        ..ActivationRequirements::default()
                    },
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
        });
        assert!(validate_card(&max_speed_mana, 6).is_ok());
        assert!(validate_card(&max_speed_mana, 5).is_err());
        assert!(validate_card(&max_speed_mana, 4).is_err());
    }

    #[test]
    fn mill_followup_derivative_is_bound_to_its_exact_parent_address() {
        use crate::game::artifacts::{LibraryInstruction, MillFollowup, MillPlayer, fixture_ability};
        let mut card = base_card(vec![CardType::Artifact]);
        let parent = format!("{CARD_A}:trigger:front:n2");
        let id = format!("token:{parent}:0");
        card.abilities = vec![fixture_ability(parent.clone(),
            AbilityKind::Triggered { event: TriggerEvent::SelfAttacked }, vec![],
            vec![Operation::Library { instruction: LibraryInstruction::MillAndFollowup {
                count: 3, player: MillPlayer::Controller,
                followup: MillFollowup::TokenPerMilledCreature { token: id.clone() },
            }}])];
        let mut token = TokenDefinition {
            id, parent_card: CARD_A.into(), parent_ability: parent,
            instruction_path: None, definition_sha256: String::new(),
            name: "Warrior".into(), card_types: vec![CardType::Artifact, CardType::Creature],
            legendary: false, subtypes: vec!["warrior".into()], colors: vec![ManaColor::Black],
            power: Some(2), toughness: Some(2), keywords: vec![], abilities: vec![],
        };
        token.definition_sha256 = fingerprint(&token, "definition_sha256").unwrap();
        assert!(materialize_tokens(&[card.clone()], &[token.clone()], 6).is_ok());
        let Operation::Library { instruction: LibraryInstruction::MillAndFollowup { followup, .. }} =
            &mut card.abilities[0].instructions[0] else { panic!("missing mill followup"); };
        *followup = MillFollowup::TokenPerMilledCreature { token: "different-derivative".into() };
        assert!(materialize_tokens(&[card], &[token], 6).is_err());
    }

    #[test]
    fn sorcery_self_recycle_requires_the_library_arrival_and_exact_owner() {
        use crate::game::artifacts::{RecipientRef, fixture_ability};
        use crate::game::artifacts::instruction::RecycleLibraryPlacement;
        use crate::game::artifacts::object_predicate::SeatRelation;
        use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
        let mut card = base_card(vec![CardType::Sorcery]);
        card.abilities.push(fixture_ability(format!("{CARD_A}:spell"),
            AbilityKind::Spell, vec![], vec![Operation::Draw { amount: 1 }]));
        let predicate = ObjectPredicate { zones: vec![Zone::Graveyard],
            owner: Some(SeatRelation::SourceOwner), ..Default::default() };
        let mut trigger = fixture_ability(format!("{CARD_A}:recycle"),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Graveyard, cardinality: Cardinality::EachMember,
                limit: None, intervening: None,
                timing: Timing::ZoneFiltered {
                    transition: ZoneTiming::EnterGraveyard, subject: SubjectRelation::Source,
                    predicate, token: Some(false), mana_value_at_most: None, equipped: None,
                    from_zone: Some(Zone::Library), exclude_from_zone: None, to_zones: vec![],
                    active_player_only: false,
                },
            })},
            vec![], vec![Operation::RecycleGraveyardsIntoLibraries {
                players: RecipientRef::OccurrenceOwner, include_hand: false, include_source: false,
                nonland_only: false, return_owned_commanders: false, placement: RecycleLibraryPlacement::Shuffle,
            }]);
        card.abilities.push(trigger.clone());
        assert!(crate::game::artifacts::fixture_catalog_v6(vec![card.clone()]).is_ok());
        let mut wrong = card.clone();
        let Operation::RecycleGraveyardsIntoLibraries { include_hand, .. } =
            &mut wrong.abilities[1].instructions[0]
        else { panic!("missing arrival-owner recycle"); };
        *include_hand = true;
        assert!(crate::game::artifacts::fixture_catalog_v6(vec![wrong]).is_err());
        let AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) } = &mut trigger.kind
            else { panic!("missing zone subscription"); };
        let Timing::ZoneFiltered { from_zone, .. } = &mut sub.timing
            else { panic!("missing library origin"); };
        *from_zone = Some(Zone::Hand);
        card.abilities[1] = trigger;
        assert!(crate::game::artifacts::fixture_catalog_v6(vec![card]).is_err());
    }


    #[test]
    fn haunt_token_pair_requires_distinct_owned_derivatives_with_identical_characteristics() {
        use crate::game::artifacts::fixture_ability;
        let mut card = base_card(vec![CardType::Creature]);
        let entry = format!("{CARD_A}:entry");
        let exile = format!("{CARD_A}:exile");
        let make = |id: String, event, token: &str| fixture_ability(id,
            AbilityKind::Triggered { event }, vec![], vec![Operation::CreateToken {
                token: token.into(), count: 2, recipient: None, tapped: false,
                attacking: false, cleanup: None,
            }]);
        card.abilities = vec![
            make(entry.clone(), TriggerEvent::SelfEnteredBattlefield, "fixture-entry-bat"),
            make(exile.clone(), TriggerEvent::HauntedPermanentDied, "fixture-exile-bat"),
        ];
        let token = |id: &str, parent| TokenDefinition {
            id: id.into(), parent_card: CARD_A.into(), parent_ability: parent,
            instruction_path: None, definition_sha256: String::new(), name: "Bat Token".into(),
            card_types: vec![CardType::Creature], legendary: false, subtypes: vec!["bat".into()],
            colors: vec![ManaColor::Black], power: Some(1), toughness: Some(1),
            keywords: vec![super::super::Keyword::Flying], abilities: vec![],
        };
        let mut rows=vec![token("fixture-entry-bat",entry), token("fixture-exile-bat",exile)];
        assert!(validate_haunt_token_derivatives(&card,&rows).is_ok());
        rows[1].power=Some(2);
        assert!(validate_haunt_token_derivatives(&card,&rows).is_err());
        rows[1].power=Some(1);
        rows[1].parent_ability=rows[0].parent_ability.clone();
        assert!(validate_haunt_token_derivatives(&card,&rows).is_err());
    }

    #[test]
    fn materialize_tokens_validates_modal_derivatives_and_closure() {
        use super::super::derivative_address::{derivative_id, derivative_id_for_mode};
        use super::super::instruction_path::{InstructionBranch, InstructionPath};

        let ability_id = format!("{CARD_A}:spell:modal");
        let mode0_path = InstructionPath::flat(0).unwrap();
        let mode1_path = InstructionPath::flat(0)
            .unwrap()
            .child(InstructionBranch::Sequence, 0)
            .unwrap();
        let mode0_id = derivative_id_for_mode(&ability_id, 0, &mode0_path).unwrap();
        let mode1_id = derivative_id_for_mode(&ability_id, 1, &mode1_path).unwrap();

        let make_token = |id: String, path: Option<InstructionPath>| {
            let mut token = TokenDefinition {
                id,
                parent_card: CARD_A.into(),
                parent_ability: ability_id.clone(),
                instruction_path: path,
                definition_sha256: String::new(),
                name: "Spirit".into(),
                card_types: vec![CardType::Creature],
                legendary: false,
                subtypes: vec!["Spirit".into()],
                colors: vec![ManaColor::White],
                power: Some(1),
                toughness: Some(1),
                keywords: Vec::new(),
                abilities: Vec::new(),
            };
            token.definition_sha256 = fingerprint(&token, "definition_sha256").unwrap();
            token
        };

        let create_token = |token: String| Operation::CreateToken {
            token,
            count: 1,
            recipient: None,
            tapped: false,
            attacking: false,
            cleanup: None,
        };

        let mut card = base_card(vec![CardType::Instant]);
        card.abilities = vec![AbilityDefinition {
            id: ability_id.clone(),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: vec![
                ModeDefinition {
                    id: ModeId(0),
                    targets: Vec::new(),
                    instructions: vec![create_token(mode0_id.clone())],
                    target_groups: Vec::new(),
                    distinct_this_turn: false,
                },
                ModeDefinition {
                    id: ModeId(1),
                    targets: Vec::new(),
                    instructions: vec![Operation::Sequence {
                        body: vec![create_token(mode1_id.clone())],
                    }],
                    target_groups: Vec::new(),
                    distinct_this_turn: false,
                },
            ],
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }];

        let token0 = make_token(mode0_id.clone(), Some(mode0_path.clone()));
        let token1 = make_token(mode1_id.clone(), Some(mode1_path.clone()));

        let rows = materialize_tokens(
            std::slice::from_ref(&card),
            &[token0.clone(), token1.clone()],
            6,
        )
        .unwrap();
        assert_eq!(rows.len(), 2);
        assert_eq!(rows[0].id, mode0_id);
        assert_eq!(rows[1].id, mode1_id);
        assert!(rows.iter().all(|row| row.token && !row.source.commander_legal));

        let key = format!("{CARD_A}:trigger:front:n1:granted:token:1");
        let child_id = format!("token:{key}:0");
        let mut child = make_token(child_id.clone(), None);
        child.parent_ability = key.clone();
        child.definition_sha256 = fingerprint(&child, "definition_sha256").unwrap();
        let mut owner = token0.clone();
        owner.abilities.push(AbilityDefinition {
            id: format!("{}:granted:{key}", owner.id),
            kind: AbilityKind::Triggered { event: crate::game::artifacts::TriggerEvent::SelfAttacked },
            targets: vec![], instructions: vec![create_token(child_id)],
            costs: None, modes: vec![], mode_count: None, min_modes: None,
            max_modes: None, allow_repeat_modes: false, target_groups: vec![],
        });
        owner.definition_sha256 = fingerprint(&owner, "definition_sha256").unwrap();
        let mut nested = vec![child, owner, token1.clone()];
        assert!(materialize_tokens(std::slice::from_ref(&card), &nested, 6).is_ok());
        assert!(materialize_tokens(std::slice::from_ref(&card), &nested[1..], 6).is_err());
        nested[1].abilities[0].id.push_str(":other");
        nested[1].definition_sha256 = fingerprint(&nested[1], "definition_sha256").unwrap();
        assert!(materialize_tokens(std::slice::from_ref(&card), &nested, 6).is_err());

        // Modal derivative identities require schema-v6.
        assert!(
            materialize_tokens(
                std::slice::from_ref(&card),
                &[token0.clone(), token1.clone()],
                5,
            )
            .unwrap_err()
            .to_string()
            .contains("invalid authored parent instruction address")
        );

        // Missing modal derivative token fails closure check.
        assert!(
            materialize_tokens(std::slice::from_ref(&card), std::slice::from_ref(&token0), 6)
                .unwrap_err()
                .to_string()
                .contains("exact derivative closure missing")
        );

        // Swapped mode IDs fail parent instruction verification.
        let mut swapped = card.clone();
        swapped.abilities[0].modes[0].instructions = vec![create_token(mode1_id.clone())];
        swapped.abilities[0].modes[1].instructions = vec![Operation::Sequence {
            body: vec![create_token(mode0_id.clone())],
        }];
        assert!(
            materialize_tokens(&[swapped], &[token0.clone(), token1], 6)
                .unwrap_err()
                .to_string()
                .contains("parent instruction does not create this exact derivative")
        );

        // Modal derivative without instruction_path fails closed.
        let token0_no_path = make_token(mode0_id.clone(), None);
        assert!(materialize_tokens(std::slice::from_ref(&card), &[token0_no_path], 6).is_err());

        // Non-modal flat derivative ID cannot satisfy a modal instruction body.
        let flat_id = derivative_id(&ability_id, &mode0_path).unwrap();
        let flat_token = make_token(flat_id.clone(), None);
        let mut flat_modal_card = card.clone();
        flat_modal_card.abilities[0].modes[0].instructions = vec![create_token(flat_id)];
        assert!(
            materialize_tokens(&[flat_modal_card], &[flat_token], 6)
                .unwrap_err()
                .to_string()
                .contains("parent instruction does not create this exact derivative")
        );

        // Modal derivative ID cannot target a non-modal ability.
        let mut non_modal_card = card;
        non_modal_card.abilities[0].modes.clear();
        assert!(
            materialize_tokens(&[non_modal_card], &[token0], 6)
                .unwrap_err()
                .to_string()
                .contains("invalid authored parent instruction address")
        );
    }

    #[test]
    fn announced_mana_value_targets_require_paid_x_and_v6() {
        use crate::game::artifacts::object_predicate::{ManaValueFilter, TargetPredicateFilter};
        let invalid = |reason: &str| ArtifactError::new(reason.to_string());
        let mut ability = AbilityDefinition {
            id: format!("{CARD_A}:spell:x"),
            kind: AbilityKind::Spell,
            targets: vec![TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    target_predicate: Some(TargetPredicateFilter::ManaValueEqualsAnnouncedX),
                    ..ObjectPredicate::default()
                },
            }],
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        assert!(validate_ability_targets(&ability, 6, &invalid).is_err());
        ability.costs = Some(crate::game::artifacts::cost::CostSpec {
            x_units: 2,
            ..Default::default()
        });
        assert!(validate_ability_targets(&ability, 5, &invalid).is_err());
        assert!(validate_ability_targets(&ability, 6, &invalid).is_ok());
        if let TargetRequirement::Object { predicate } = &mut ability.targets[0] {
            predicate.mana_value = Some(ManaValueFilter::AtMost(2));
        }
        assert!(validate_ability_targets(&ability, 6, &invalid).is_err());
    }

    #[test]
    fn validate_ability_targets_checks_stack_ability_source_predicate() {
        use crate::game::artifacts::action_targets::StackAbilityKind;

        let invalid = |reason: &str| ArtifactError::new(reason.to_string());
        let ability_with_target = |target: TargetRequirement| AbilityDefinition {
            id: format!("{CARD_A}:spell:stifle"),
            kind: AbilityKind::Spell,
            targets: vec![target],
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };

        let battlefield_artifact = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Artifact],
            ..ObjectPredicate::default()
        };
        let graveyard_creature = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };

        let any_ability = ability_with_target(TargetRequirement::StackAbility {
            kind: StackAbilityKind::Any,
            source_predicate: None,
        });
        assert!(validate_ability_targets(&any_ability, 6, &invalid).is_ok());
        assert!(
            validate_ability_targets(&any_ability, 5, &invalid)
                .unwrap_err()
                .to_string()
                .contains("schema-v6")
        );

        let activated_artifact = ability_with_target(TargetRequirement::StackAbility {
            kind: StackAbilityKind::Activated,
            source_predicate: Some(battlefield_artifact),
        });
        assert!(validate_ability_targets(&activated_artifact, 6, &invalid).is_ok());
        assert!(
            validate_ability_targets(&activated_artifact, 5, &invalid)
                .unwrap_err()
                .to_string()
                .contains("schema-v6")
        );

        // Source predicate allows non-stack source zones (e.g., Graveyard).
        let graveyard_source = ability_with_target(TargetRequirement::StackAbility {
            kind: StackAbilityKind::Triggered,
            source_predicate: Some(graveyard_creature),
        });
        assert!(validate_ability_targets(&graveyard_source, 6, &invalid).is_ok());

        // Invalid source predicate (empty zones) fails validation.
        let invalid_source = ability_with_target(TargetRequirement::StackAbility {
            kind: StackAbilityKind::Activated,
            source_predicate: Some(ObjectPredicate::default()),
        });
        assert!(validate_ability_targets(&invalid_source, 6, &invalid).is_err());
    }

    #[test]
    fn v6_allows_duplicate_cascade_and_face_down_cast_permissions_on_lands() {
        use super::super::{CastPermission, Keyword};

        let empty_spell = || AbilityDefinition {
            id: format!("{CARD_A}:spell:front"),
            kind: AbilityKind::Spell,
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

        // CR 702.85b: duplicate printed Cascade (Maelstrom Wanderer / Apex Devastator)
        // is allowed on schema-v6 and rejected on schema-v5.
        for cascade_count in [2usize, 4usize] {
            let mut cascade_creature = base_card(vec![CardType::Creature]);
            cascade_creature.power = Some(7);
            cascade_creature.toughness = Some(5);
            cascade_creature.keywords = vec![Keyword::Cascade; cascade_count];
            cascade_creature.abilities = vec![empty_spell()];
            assert!(validate_card(&cascade_creature, 6).is_ok());
            assert!(
                validate_card(&cascade_creature, 5)
                    .unwrap_err()
                    .to_string()
                    .contains("unsupported or duplicated printed characteristics")
            );
        }

        // Non-repeatable printed keywords remain strictly rejected on schema-v6.
        let mut dup_flying = base_card(vec![CardType::Creature]);
        dup_flying.power = Some(2);
        dup_flying.toughness = Some(2);
        dup_flying.keywords = vec![Keyword::Flying, Keyword::Flying];
        dup_flying.abilities = vec![empty_spell()];
        assert!(
            validate_card(&dup_flying, 6)
                .unwrap_err()
                .to_string()
                .contains("unsupported or duplicated printed characteristics")
        );

        let mut mixed_dup = dup_flying.clone();
        mixed_dup.keywords = vec![Keyword::Cascade, Keyword::Flying, Keyword::Flying];
        assert!(
            validate_card(&mixed_dup, 6)
                .unwrap_err()
                .to_string()
                .contains("unsupported or duplicated printed characteristics")
        );

        // Face-down CastPermission (Morph/Megamorph/Disguise/Cloak) on Land sources
        // (e.g., Zoetic Cavern) is allowed on schema-v6 and rejected on schema-v5.
        let land_with_permission = |permission: CastPermission, token: bool| {
            let mut land = base_card(vec![CardType::Land]);
            land.mana_cost = None;
            land.token = token;
            land.abilities = vec![
                mana_ability(&format!("{CARD_A}:mana:0"), ManaColor::Colorless),
                AbilityDefinition {
                    id: format!("{CARD_A}:cast:perm"),
                    kind: AbilityKind::CastPermission { permission },
                    targets: Vec::new(),
                    instructions: Vec::new(),
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
            ];
            land
        };
        let two_generic = ManaCost {
            generic: 2,
            colored: [0; 6],
        };
        for permission in [
            CastPermission::Morph {
                mana: two_generic,
                additional_costs: Vec::new(),
            },
            CastPermission::Megamorph { mana: two_generic },
            CastPermission::Disguise {
                mana: two_generic,
                extended_mana: None,
            },
            CastPermission::Cloak { mana: two_generic },
        ] {
            let land = land_with_permission(permission, false);
            assert!(validate_card(&land, 6).is_ok());
            assert!(
                validate_card(&land, 5)
                    .unwrap_err()
                    .to_string()
                    .contains("cast permission requires a V5 printed spell source")
            );
        }

        // Non-face-down CastPermission and token Lands remain rejected on schema-v6.
        for illegal in [
            CastPermission::PrintedFlash,
            CastPermission::Flashback {
                mana: two_generic,
                life_payment: 0,
            },
            CastPermission::Escape {
                mana: two_generic,
                exile_other_count: 1,
            },
        ] {
            assert!(
                validate_card(&land_with_permission(illegal, false), 6)
                    .unwrap_err()
                    .to_string()
                    .contains("cast permission requires a V5 printed spell source")
            );
        }
        assert!(
            validate_card(
                &land_with_permission(
                    CastPermission::Morph {
                        mana: two_generic,
                        additional_costs: Vec::new(),
                    },
                    true,
                ),
                6
            )
            .is_err()
        );
    }

    #[test]
    fn v6_allows_kindred_auras_and_vehicle_stat_definition_pt() {
        use super::super::AuraEnchant;
        use super::super::quantity::DefinedStat;

        // Kindred Enchantment Aura (e.g., Bound in Silence) allowed on schema-v6 only,
        // without equipment/fortification subtypes or extra card types.
        let enchant = AuraEnchant {
            ability: format!("{CARD_A}:static:front:n1"),
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::Any,
                exclude_source: true,
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            }),
            player: None,
        };
        let kindred_aura = |card_types: Vec<CardType>, subtypes: Vec<&str>| {
            let mut card = base_card(card_types);
            card.subtypes = subtypes.into_iter().map(String::from).collect();
            card.aura_enchant = Some(enchant.clone());
            card.abilities = vec![AbilityDefinition {
                id: format!("{CARD_A}:spell:front"),
                kind: AbilityKind::Spell,
                targets: vec![enchant.target_requirement()],
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }];
            card
        };
        for types in [
            vec![CardType::Kindred, CardType::Enchantment],
            vec![CardType::Enchantment, CardType::Kindred],
        ] {
            let card = kindred_aura(types, vec!["rebel", "aura"]);
            assert!(validate_card(&card, 6).is_ok());
            assert!(validate_card(&card, 5).is_err());
        }
        assert!(
            validate_card(
                &kindred_aura(
                    vec![CardType::Kindred, CardType::Enchantment, CardType::Artifact],
                    vec!["rebel", "aura"],
                ),
                6
            )
            .unwrap_err()
            .to_string()
            .contains("unsupported mixed Aura source form")
        );
        for bad_subtype in ["equipment", "fortification"] {
            assert!(
                validate_card(
                    &kindred_aura(
                        vec![CardType::Kindred, CardType::Enchantment],
                        vec!["aura", bad_subtype],
                    ),
                    6
                )
                .unwrap_err()
                .to_string()
                .contains("unsupported mixed Aura source form")
            );
        }

        // Artifact Vehicle with StatDefinition P/T (Brotherhood Vertibird / Lumbering Worldwagon)
        // is allowed on schema-v6 and rejected on schema-v5 and adjacent invalid shapes.
        let battlefield_creatures = QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: equip_target_predicate(),
            reduction: QueryReduction::Count,
        };
        let stat_ability = |id: &str, characteristic: EffectiveStat| AbilityDefinition {
            id: id.into(),
            kind: AbilityKind::StatDefinition {
                definition: DefinedStat {
                    characteristic,
                    quantity: battlefield_creatures.clone(),
                    offset: 0,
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
        let empty_spell = || AbilityDefinition {
            id: format!("{CARD_A}:spell:front"),
            kind: AbilityKind::Spell,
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

        let mut star_four_vehicle = base_card(vec![CardType::Artifact]);
        star_four_vehicle.subtypes = vec!["vehicle".into()];
        star_four_vehicle.power = None;
        star_four_vehicle.toughness = Some(4);
        star_four_vehicle.abilities = vec![
            empty_spell(),
            stat_ability(&format!("{CARD_A}:stat:power"), EffectiveStat::Power),
        ];
        assert!(validate_card(&star_four_vehicle, 6).is_ok());
        assert!(validate_card(&star_four_vehicle, 5).is_err());

        let mut star_star_vehicle = base_card(vec![CardType::Artifact]);
        star_star_vehicle.subtypes = vec!["vehicle".into()];
        star_star_vehicle.abilities = vec![
            empty_spell(),
            stat_ability(&format!("{CARD_A}:stat:power"), EffectiveStat::Power),
            stat_ability(&format!("{CARD_A}:stat:toughness"), EffectiveStat::Toughness),
        ];
        assert!(validate_card(&star_star_vehicle, 6).is_ok());
        assert!(validate_card(&star_star_vehicle, 5).is_err());

        // Partial StatDefinition Vehicle, printed+StatDefinition conflict, duplicate axis,
        // and non-Vehicle Artifact with StatDefinition all fail closed on schema-v6.
        let mut partial_vehicle = star_four_vehicle.clone();
        partial_vehicle.toughness = None;
        assert!(validate_card(&partial_vehicle, 6).is_err());

        let mut conflict_vehicle = star_four_vehicle.clone();
        conflict_vehicle.power = Some(3);
        assert!(validate_card(&conflict_vehicle, 6).is_err());

        let mut dup_axis_vehicle = star_four_vehicle.clone();
        dup_axis_vehicle
            .abilities
            .push(stat_ability(&format!("{CARD_A}:stat:power2"), EffectiveStat::Power));
        assert!(validate_card(&dup_axis_vehicle, 6).is_err());

        let mut non_vehicle = star_four_vehicle.clone();
        non_vehicle.subtypes.clear();
        assert!(validate_card(&non_vehicle, 6).is_err());
    }

    #[test]
    fn v6_allows_prelude_creature_power_damage_pair_without_weakening_v5() {
        use super::super::CounterKind;
        use crate::game::layers::Modifier;

        let creature_req = |controller: ControllerRelation| TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller,
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
        };
        let two_targets = || {
            vec![
                creature_req(ControllerRelation::ContextController),
                creature_req(ControllerRelation::Opponent),
            ]
        };
        let make_spell = |targets: Vec<TargetRequirement>, instructions: Vec<Operation>| {
            let mut card = base_card(vec![CardType::Sorcery]);
            card.abilities = vec![AbilityDefinition {
                id: format!("{CARD_A}:spell:front"),
                kind: AbilityKind::Spell,
                targets,
                instructions,
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }];
            card
        };

        let valid_cases = [
            vec![
                Operation::ModifyTarget {
                    target: 0,
                    modifier: Modifier {
                        granted_abilities: Vec::new(),
                        power: 2,
                        toughness: 2,
                        keywords: Vec::new(),
                        remove_keywords: Vec::new(),
                        protection: Vec::new(),
                    },
                    condition: None,
                },
                Operation::CreaturePowerDamage {
                    source: 0,
                    recipient: 1,
                    mode: CreatureDamageMode::Fight,
                },
            ],
            vec![
                Operation::AddCounters {
                    target: 0,
                    kind: CounterKind::PlusOnePlusOne,
                    count: 1,
                },
                Operation::CreaturePowerDamage {
                    source: 0,
                    recipient: 1,
                    mode: CreatureDamageMode::OneSided,
                },
            ],
            vec![
                Operation::Proliferate,
                Operation::CreaturePowerDamage {
                    source: 0,
                    recipient: 1,
                    mode: CreatureDamageMode::Fight,
                },
            ],
        ];
        for instructions in valid_cases {
            let card = make_spell(two_targets(), instructions);
            assert!(validate_card(&card, 6).is_ok());
            assert!(
                validate_card(&card, 5)
                    .unwrap_err()
                    .to_string()
                    .contains("invalid ability key or number of target slots")
            );
        }

        // Adjacent invalid shapes stay rejected on schema-v6.
        let invalid_cases = [
            (
                two_targets(),
                vec![
                    Operation::Proliferate,
                    Operation::CreaturePowerDamage {
                        source: 1,
                        recipient: 0,
                        mode: CreatureDamageMode::Fight,
                    },
                ],
            ),
            (
                two_targets(),
                vec![
                    Operation::ModifyTarget {
                        target: 1,
                        modifier: Modifier {
                            granted_abilities: Vec::new(),
                            power: 1,
                            toughness: 0,
                            keywords: Vec::new(),
                            remove_keywords: Vec::new(),
                            protection: Vec::new(),
                        },
                        condition: None,
                    },
                    Operation::CreaturePowerDamage {
                        source: 0,
                        recipient: 1,
                        mode: CreatureDamageMode::OneSided,
                    },
                ],
            ),
            (
                two_targets(),
                vec![
                    Operation::Draw { amount: 1 },
                    Operation::CreaturePowerDamage {
                        source: 0,
                        recipient: 1,
                        mode: CreatureDamageMode::Fight,
                    },
                ],
            ),
            (
                two_targets(),
                vec![
                    Operation::Proliferate,
                    Operation::CreaturePowerDamage {
                        source: 0,
                        recipient: 1,
                        mode: CreatureDamageMode::Fight,
                    },
                    Operation::Draw { amount: 1 },
                ],
            ),
            (
                vec![
                    creature_req(ControllerRelation::ContextController),
                    creature_req(ControllerRelation::Opponent),
                    creature_req(ControllerRelation::Opponent),
                ],
                vec![
                    Operation::Proliferate,
                    Operation::CreaturePowerDamage {
                        source: 0,
                        recipient: 1,
                        mode: CreatureDamageMode::Fight,
                    },
                ],
            ),
        ];
        for (targets, instructions) in invalid_cases {
            let card = make_spell(targets, instructions);
            assert!(
                validate_card(&card, 6)
                    .unwrap_err()
                    .to_string()
                    .contains("invalid ability key or number of target slots")
            );
        }
    }

    #[test]
    fn v5_and_v6_allow_snow_instant_and_sorcery_but_reject_v4_and_tokens() {
        for card_type in [CardType::Instant, CardType::Sorcery] {
            let mut card = base_card(vec![card_type]);
            card.snow = true;
            card.abilities.push(AbilityDefinition {
                id: format!("{CARD_A}:spell:front"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: vec![Operation::Draw { amount: 1 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            });
            assert!(validate_card(&card, 6).is_ok());
            assert!(validate_card(&card, 5).is_ok());
            assert!(validate_card(&card, 4).is_err());
        }

        let mut snow_token = base_card(vec![CardType::Creature]);
        snow_token.snow = true;
        snow_token.token = true;
        snow_token.mana_cost = None;
        snow_token.power = Some(1);
        snow_token.toughness = Some(1);
        assert!(validate_card(&snow_token, 6).is_err());
    }

    #[test]
    fn v6_cast_cost_allows_keywords_all_predicate_and_keeps_v5_and_token_gated() {
        use super::super::action_targets::AffectedSpellController;
        use super::super::{CastCostModifier, Keyword};

        let make_card = |predicate: ObjectPredicate| {
            let mut card = base_card(vec![CardType::Creature]);
            card.power = Some(2);
            card.toughness = Some(2);
            card.abilities = vec![
                AbilityDefinition {
                    id: format!("{CARD_A}:spell:front"),
                    kind: AbilityKind::Spell,
                    targets: Vec::new(),
                    instructions: Vec::new(),
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
                AbilityDefinition {
                    id: format!("{CARD_A}:static:front:0"),
                    kind: AbilityKind::CastCost {
                        modifier: CastCostModifier {
                            rule: None,
                            predicate,
                            generic_reduction: 1,
                            generic_increase: 0,
                            affected_controller: AffectedSpellController::SourceController,
                            quantity: None,
                            applies_to_self: false,
                            condition: None,
                            target_condition: None,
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
                },
            ];
            card
        };

        let flying_spell = ObjectPredicate {
            zones: vec![Zone::Stack],
            types_all: vec![CardType::Creature],
            keywords_all: vec![Keyword::Flying],
            ..ObjectPredicate::default()
        };
        let card = make_card(flying_spell.clone());
        assert!(validate_card(&card, 6).is_ok());
        assert!(validate_card(&card, 5).is_err());

        let token_spell = ObjectPredicate {
            zones: vec![Zone::Stack],
            types_all: vec![CardType::Creature],
            token: Some(true),
            ..ObjectPredicate::default()
        };
        assert!(validate_card(&make_card(token_spell), 6).is_err());
    }

    #[test]
    fn v6_allows_multiple_modifies_entry_counters_rules_without_relaxing_other_axes() {
        use super::super::entry::{
            CounterReplacementCondition, EntryCounterEffectScope, EntryCounterRelation,
            EntryCounterTargetKind,
        };

        let make_rule = |placing_player_relation: EntryCounterRelation,
                         multiplier: u32,
                         additional: u32| EntryRule::ModifiesEntryCounters {
            condition: CounterReplacementCondition {
                effect_scope: EntryCounterEffectScope::Any,
                placing_player_relation,
                target_controller_relation: EntryCounterRelation::SourceController,
                target_kinds: vec![EntryCounterTargetKind::Permanent],
                counter_names: vec![CounterKind::PlusOnePlusOne],
                target_types_all: Vec::new(),
                target_types_any: Vec::new(),
                exclude_source: false,
                only_source: false,
                instruction_order_version: None,
            },
            multiplier,
            additional: additional as i32,
            halve_round_down: false,
        };

        let mut card = base_card(vec![CardType::Creature]);
        card.power = Some(2);
        card.toughness = Some(2);
        card.abilities = vec![
            AbilityDefinition {
                id: format!("{CARD_A}:spell:front"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
            AbilityDefinition {
                id: format!("{CARD_A}:static:front:0"),
                kind: AbilityKind::Entry {
                    rule: make_rule(EntryCounterRelation::SourceController, 2, 0),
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
            },
            AbilityDefinition {
                id: format!("{CARD_A}:static:front:1"),
                kind: AbilityKind::Entry {
                    rule: make_rule(EntryCounterRelation::Opponent, 1, 1),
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
            },
        ];
        assert!(validate_card(&card, 6).is_ok());
        assert!(validate_card(&card, 5).is_err());

        // Other entry axes remain strictly unique on v6.
        let mut dup_tapped = base_card(vec![CardType::Artifact]);
        dup_tapped.abilities = vec![
            AbilityDefinition {
                id: format!("{CARD_A}:spell:front"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
            AbilityDefinition {
                id: format!("{CARD_A}:static:front:0"),
                kind: AbilityKind::Entry {
                    rule: EntryRule::Tapped,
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
            },
            AbilityDefinition {
                id: format!("{CARD_A}:static:front:1"),
                kind: AbilityKind::Entry {
                    rule: EntryRule::Tapped,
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
            },
        ];
        assert!(validate_card(&dup_tapped, 6).is_err());
    }
}
