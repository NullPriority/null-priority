use super::*;
use super::ability_checks::{check_static_shell, mana_colors_in_identity};
use super::face_programs::validate_face_programs;

pub fn validate_provenance(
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

pub fn profile_program_fingerprint(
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

pub fn verify_profile_receipt(
    schema_version: u16,
    provenance: &PackProvenance,
    cards: &[CardDefinition],
    decks: &[DeckDefinition],
    profile: CapabilityProfile,
) -> Result<(), ArtifactError> {
    if schema_version < 3 {
        if profile != CapabilityProfile::CommanderReview
            || provenance.profile_receipt.is_some()
        {
            return Err(ArtifactError::new(
                "Historical packs have their original Commander review proof only",
            ));
        }
        return Ok(());
    }
    let receipt: &ProfileReceipt = provenance.profile_receipt.as_ref().ok_or_else(|| {
        ArtifactError::new("Schema-v3 pack lacks an independently emitted profile receipt")
    })?;
    if receipt.profile != profile
        || receipt.card_programs_sha256 != profile_program_fingerprint(cards, profile)?
    {
        return Err(ArtifactError::new(
            "CardProgram proof does not bind this exact capability profile",
        ));
    }
    if profile != CapabilityProfile::CommanderReview && !decks.is_empty() {
        return Err(ArtifactError::new(
            "Deck registration is outside this card-only capability profile proof",
        ));
    }
    Ok(())
}

pub fn canonical_hex(value: &str, length: usize) -> bool {
    value.len() == length
        && value
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}

pub fn oracle_id(value: &str) -> bool {
    let mut components = value.split('-');
    [8, 4, 4, 4, 12].into_iter().all(|width| {
        components
            .next()
            .is_some_and(|component| canonical_hex(component, width))
    }) && components.next().is_none()
}

pub fn reject_v6_wire_fields(wire: &serde_json::Value) -> Result<(), ArtifactError> {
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

pub(super) fn legacy_kind(ability: &np_program_mechanics::artifacts::AbilityDefinition) -> bool {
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

pub(super) struct CardTypeFlags {
    pub(super) land: bool,
    pub(super) instant_or_sorcery: bool,
    pub(super) creature: bool,
    pub(super) aura: bool,
    pub(super) equipped_source: bool,
}

pub(super) fn has_subtype(card: &CardDefinition, subtype: &str) -> bool {
    card.subtypes.iter().any(|name| name == subtype)
}

pub(super) fn has_subtype_ignore_case(card: &CardDefinition, subtype: &str) -> bool {
    card.subtypes
        .iter()
        .any(|name| name.eq_ignore_ascii_case(subtype))
}

pub(super) fn is_artifact_vehicle(card: &CardDefinition) -> bool {
    card.has_type(CardType::Artifact) && has_subtype(card, "vehicle")
}

pub(super) fn is_artifact_spacecraft(card: &CardDefinition) -> bool {
    card.has_type(CardType::Artifact) && has_subtype(card, "spacecraft")
}

/// CR 702.85b: under schema-v6, multiple instances of `Keyword::Cascade` may be
/// printed on a single card; all other keywords must remain strictly unique.
fn valid_printed_keywords(keywords: &[np_program_mechanics::artifacts::Keyword], version: u16) -> bool {
    if version < 6 {
        return unique(keywords);
    }
    let mut seen = BTreeSet::new();
    keywords
        .iter()
        .copied()
        .all(|keyword| keyword == np_program_mechanics::artifacts::Keyword::Cascade || seen.insert(keyword))
}

pub(super) fn check_schema_min(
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

pub(super) fn validate_predicate_versions(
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

pub(super) fn predicate_requires_v5_outside_keywords(predicate: &ObjectPredicate) -> bool {
    predicate.token.is_some()
        || predicate
            .any_of
            .iter()
            .any(predicate_requires_v5_outside_keywords)
}

pub(super) fn is_ordinary_equip_target_for_version(targets: &[TargetRequirement], version: u16) -> bool {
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

pub(super) fn is_v6_non_creature_keyword_allowed(card: &CardDefinition, keyword: np_program_mechanics::artifacts::Keyword) -> bool {
    // Explicit v6 allowlist of CR keywords that legitimately appear on
    // non-creature permanents or spells. Kept wildcard-safe so concurrent
    // Keyword additions default to rejected on non-creatures.
    let instant_or_sorcery = card.has_type(CardType::Instant) || card.has_type(CardType::Sorcery);
    let vehicle = card.has_type(CardType::Artifact) && has_subtype(card, "vehicle");
    if np_program_mechanics::artifacts::allows_dormant_combat(keyword, &card.card_types, &card.abilities) {
        return true;
    }
    match keyword {
        np_program_mechanics::artifacts::Keyword::Flash
        | np_program_mechanics::artifacts::Keyword::SplitSecond
        | np_program_mechanics::artifacts::Keyword::Cascade
        | np_program_mechanics::artifacts::Keyword::Storm
        | np_program_mechanics::artifacts::Keyword::Rebound
        | np_program_mechanics::artifacts::Keyword::Changeling
        | np_program_mechanics::artifacts::Keyword::Devoid
        | np_program_mechanics::artifacts::Keyword::Extort
        | np_program_mechanics::artifacts::Keyword::Prowess
        | np_program_mechanics::artifacts::Keyword::Convoke
        | np_program_mechanics::artifacts::Keyword::Delve
        | np_program_mechanics::artifacts::Keyword::Protection
        | np_program_mechanics::artifacts::Keyword::Ward
        | np_program_mechanics::artifacts::Keyword::Hexproof
        | np_program_mechanics::artifacts::Keyword::Shroud
        | np_program_mechanics::artifacts::Keyword::Indestructible
        | np_program_mechanics::artifacts::Keyword::Phasing
        | np_program_mechanics::artifacts::Keyword::Banding
        | np_program_mechanics::artifacts::Keyword::Modular
        | np_program_mechanics::artifacts::Keyword::Sunburst
        | np_program_mechanics::artifacts::Keyword::Persist
        | np_program_mechanics::artifacts::Keyword::Undying => true,
        // CR 702.80a: spells may have wither (e.g. Puncture Blast).
        // CR 301.7b: non-creature Artifact Vehicles may also carry wither.
        np_program_mechanics::artifacts::Keyword::Wither => instant_or_sorcery || vehicle,
        // CR 301.7b: non-creature Artifact Vehicles may carry combat keywords.
        // Kept in exact parity with `lowering::battles_vehicles::is_v6_vehicle_keyword_allowed`.
        np_program_mechanics::artifacts::Keyword::Flying
        | np_program_mechanics::artifacts::Keyword::Vigilance
        | np_program_mechanics::artifacts::Keyword::Menace
        | np_program_mechanics::artifacts::Keyword::Trample
        | np_program_mechanics::artifacts::Keyword::Reach
        | np_program_mechanics::artifacts::Keyword::Haste
        | np_program_mechanics::artifacts::Keyword::FirstStrike
        | np_program_mechanics::artifacts::Keyword::DoubleStrike
        | np_program_mechanics::artifacts::Keyword::Lifelink
        | np_program_mechanics::artifacts::Keyword::Deathtouch
        | np_program_mechanics::artifacts::Keyword::Defender
        | np_program_mechanics::artifacts::Keyword::Skulk
        | np_program_mechanics::artifacts::Keyword::Shadow
        | np_program_mechanics::artifacts::Keyword::Horsemanship
        | np_program_mechanics::artifacts::Keyword::Infect
        | np_program_mechanics::artifacts::Keyword::Toxic => vehicle,
        _ => false,
    }
}

pub(super) fn validate_keyword_gating(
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
                    || keyword != np_program_mechanics::artifacts::Keyword::Indestructible
            }
        });
    let shroud_requires_v4 = version < 4 && card.keywords.contains(&np_program_mechanics::artifacts::Keyword::Shroud);
    let v6_keyword = version < 6
        && card
            .keywords
            .iter()
            .copied()
            .any(np_program_mechanics::artifacts::Keyword::requires_v6);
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
            && crate::token::is_valid_token_card_for_pack(card, version);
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

pub(super) fn validate_card_header(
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

    if card.token && !crate::token::is_valid_token_card_for_pack(card, version) {
        return Err(invalid("derivative card must be a closed token template"));
    }
    Ok(flags)
}

pub(super) fn validate_equip_grant(
    card: &CardDefinition,
    ability: &np_program_mechanics::artifacts::AbilityDefinition,
    grant: &np_program_mechanics::artifacts::continuous::EquipGrant,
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

pub(super) fn validate_granted_equip(
    card: &CardDefinition,
    ability: &np_program_mechanics::artifacts::AbilityDefinition,
    activation: &np_program_mechanics::artifacts::ActivationSpec,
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
            == np_program_mechanics::artifacts::ActivationRequirements {
                attachment: Some(AttachmentActivation::Equip),
                class_level_equals: None,
                ..np_program_mechanics::artifacts::ActivationRequirements::default()
            };
    if activation.access != np_program_mechanics::artifacts::ActivationAccess::BattlefieldController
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
    let split_room = card.layout == np_program_mechanics::artifacts::CardLayout::Split
        && (card.subtypes.iter().any(|label| label.eq_ignore_ascii_case("room"))
            || card.secondary_face.as_ref().is_some_and(|face|
                face.subtypes.iter().any(|label| label.eq_ignore_ascii_case("room"))));
    if split_room {
        use np_game_types::object::RoomDoor;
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

pub(super) fn validate_champion_pairs(card: &CardDefinition, version: u16) -> Result<(), &'static str> {
    use np_program_mechanics::artifacts::Operation;
    use np_program_mechanics::event_spec::{Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};
    use np_game_types::object::ChampionPairKey;
    use np_game_types::object::ExileLinkLifetime;

    let mut pairs = BTreeMap::<u32, [bool; 2]>::new();
    for ability in &card.abilities {
        for instructions in std::iter::once(ability.instructions.as_slice())
            .chain(ability.modes.iter().map(|mode| mode.instructions.as_slice()))
        {
            let mut malformed = false;
            np_program_mechanics::artifacts::instruction_path::visit_instruction_paths(instructions, |_, operation| {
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
                    || card.layout != np_program_mechanics::artifacts::CardLayout::Single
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

pub fn validate_card(card: &CardDefinition, version: u16) -> Result<(), ArtifactError> {
    if card.all_face_abilities().any(|ability| ability.costs.as_ref().and_then(|price| price.gift)
        .is_some_and(|gift| gift.kind == np_program_mechanics::artifacts::cost::GiftKind::Fish)
        && (version != 6 || np_program_mechanics::vocabulary::spell_gift::fish_token(ability).is_none()))
    {
        return Err(ArtifactError::new("Fish Gift requires its exact spell and delayed return program"));
    }
    validate_room_layout(card, version)?;
    np_program_mechanics::vocabulary::cases::validate_card_roles(card, version)
        .map_err(ArtifactError::new)?;
    if !np_program_mechanics::vocabulary::cipher::valid_definition(card, version) {
        return Err(ArtifactError::new(
            "Cipher requires one terminal instant or sorcery encoding and its exact copy trigger",
        ));
    }
    if card.layout == np_program_mechanics::artifacts::CardLayout::Prepare
        && (version < 6 || card.paid_prepared_inset().is_none())
    {
        return Err(ArtifactError::new("Prepared requires an executable paid inset copy cast"));
    }
    use np_game_types::object::FaceState;
    let front_transform_name = card.transform_face_programs(FaceState::Front).map(|(name, _)| name);
    validate_face_programs(card, version, false, front_transform_name)?;
    if let Some(face) = &card.secondary_face {
        if version != 6 || card.token || card.layout == np_program_mechanics::artifacts::CardLayout::Single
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
        let uncastable_back = matches!(card.layout, np_program_mechanics::artifacts::CardLayout::Transform | np_program_mechanics::artifacts::CardLayout::Flip)
            && !proved_disturb_aura_spell(card, face)
            && np_program_mechanics::vocabulary::siege::back_spell(card).is_none();
        let back_transform_name = card.transform_face_programs(FaceState::Back).map(|(name, _)| name);
        validate_face_programs(&back, version, uncastable_back, back_transform_name)?;
    }
    Ok(())
}

pub fn proved_disturb_aura_spell(card: &CardDefinition, back: &np_program_mechanics::artifacts::CardFaceDefinition) -> bool {
    use np_program_mechanics::artifacts::entry::{EntryRule, GraveyardExileScope};
    use np_program_mechanics::artifacts::CastPermission;

    if card.layout != np_program_mechanics::artifacts::CardLayout::Transform || back.mana_cost.is_some() {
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

