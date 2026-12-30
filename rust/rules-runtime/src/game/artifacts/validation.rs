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
        | AbilityKind::StatDefinition { .. }
        | AbilityKind::ImmediateManaRider { .. }
        | AbilityKind::BlockerRestriction { .. }
        | AbilityKind::Entry { .. } => false,
        AbilityKind::CastCost { modifier } => {
            modifier.quantity.is_none() && !modifier.applies_to_self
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
    {
        return Err(invalid("unsupported or duplicated printed characteristics"));
    }
    let planeswalker_or_battle =
        card.has_type(CardType::Battle) || card.has_type(CardType::Planeswalker);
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
        if card.card_types != [CardType::Enchantment]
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
        || (card.snow && (version < 5 || instant_or_sorcery || card.token))
        || (creature != actual_power || creature != actual_toughness)
        || definitions.len() > 1
        || (!creature
            && card.keywords.iter().any(|keyword| {
                version < 4
                    || !card.has_type(CardType::Artifact)
                    || *keyword != super::Keyword::Indestructible
            }))
        || (version < 4 && card.keywords.contains(&super::Keyword::Shroud))
        || (version < 6
            && card
                .keywords
                .iter()
                .copied()
                .any(super::Keyword::requires_v6))
        || (card.world && (version < 6 || card.token || card.card_types != [CardType::Enchantment]))
        || (land || card.token) != card.mana_cost.is_none()
    {
        return Err(invalid(
            "unsupported card form, cost, characteristics or token",
        ));
    }

    if card.token
        && (card.legendary
            || card.basic
            || card.source.commander_legal
            || !card.color_identity.is_empty()
            || !(((card.card_types == [CardType::Creature]
                || version >= 5 && card.card_types == [CardType::Artifact, CardType::Creature])
                && card.abilities.is_empty())
                || (version >= 5 && super::token::is_exact_ability_token(card))))
    {
        return Err(invalid("derivative card must be a closed token template"));
    }

    let mut spell_count = 0;
    let mut mana_count = 0;
    let mut entry_axes = BTreeSet::new();
    let mut unit_mana_alternatives = true;
    let mut cast_permissions = Vec::new();
    let mut soulbond_slots = [false, false];
    let mut overload_body = false;
    let equipped_source =
        card.has_type(CardType::Artifact) && card.subtypes.iter().any(|name| name == "equipment");
    let reconfigure = (version >= 6).then(|| reconfigure_pair(card)).flatten();
    let has_equip =
        equipped_source && (card.abilities.iter().any(ordinary_equip) || reconfigure.is_some());
    let has_color_designation = card.abilities.iter().any(|ability| {
        matches!(
            ability.kind,
            AbilityKind::Entry {
                rule: super::EntryRule::ChooseColor
            }
        )
    });
    let has_attachment_form = has_equip || aura;
    let has_kicker = card
        .spell_ability()
        .is_some_and(|spell| spell.costs.as_ref().is_some_and(|cost| cost.kicker.is_some()));
    for ability in &card.abilities {
        if version < 3 && !legacy_kind(ability) {
            return Err(invalid("ability requires a schema-v3 capability proof"));
        }
        validate_ability_costs(ability, version, &invalid)?;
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
        let grouped = version >= 4
            && ability.targets.len() == 2
            && matches!(
                ability.instructions.as_slice(),
                [Operation::CreaturePowerDamage {
                    source: 0,
                    recipient: 1,
                    ..
                }]
            );
        if !ability.has_valid_id_prefix(&card.id) || (ability.targets.len() > 1 && !grouped) {
            return Err(invalid("invalid ability key or number of target slots"));
        }
        validate_ability_targets(ability, version, &invalid)?;
        validate_ability_counters(ability, version, &invalid)?;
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
            AbilityKind::CastPermission { permission } => {
                check_static_shell(false, ability, &invalid)?;
                if version < 5 || land || card.token {
                    return Err(invalid(
                        "cast permission requires a V5 printed spell source",
                    ));
                }
                if version < 6
                    && matches!(
                        permission,
                        super::cast_permissions::CastPermission::CannotBeCountered
                            | super::cast_permissions::CastPermission::RestrictedWindow { .. }
                            | super::cast_permissions::CastPermission::Evoke { .. }
                            | super::cast_permissions::CastPermission::Bestow { .. }
                            | super::cast_permissions::CastPermission::Madness { .. }
                            | super::cast_permissions::CastPermission::Spectacle { .. }
                            | super::cast_permissions::CastPermission::Foretell { .. }
                            | super::cast_permissions::CastPermission::Plot { .. }
                            | super::cast_permissions::CastPermission::Warp { .. }
                            | super::cast_permissions::CastPermission::AlternativeFixedMana { .. }
                    )
                {
                    return Err(invalid(
                        "intrinsic counter protection, timing window or alternate cast permission requires schema-v6",
                    ));
                }
                permission.validate().map_err(invalid)?;
                let kind = std::mem::discriminant(permission);
                if cast_permissions.contains(&kind) {
                    return Err(invalid("duplicate canonically authored cast permission"));
                }
                cast_permissions.push(kind);
            }
            AbilityKind::UnlimitedHandSize => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 5 {
                    return Err(invalid("hand-size authority requires schema-v5"));
                }
            }
            AbilityKind::Activated { activation } => {
                if instant_or_sorcery
                    && !(version >= 4 && activation.access == super::ActivationAccess::CyclingHand)
                {
                    return Err(invalid(
                        "spell-side activated ability has no admitted source scope",
                    ));
                }
                activation
                    .validate(ability.costs.as_ref())
                    .map_err(invalid)?;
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
                        if matches!(output, super::ManaOutput::ChosenColor)
                            && (version < 5 || !has_color_designation)
                        {
                            return Err(invalid(
                                "chosen color mana requires the same source's V5 entry designation",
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
                    ActivationResult::Stack if ability.instructions.is_empty() => {
                        return Err(invalid("activated ability has no executable instructions"));
                    }
                    ActivationResult::Stack
                        if !activation.cost.costs_mana()
                            && !activation.cost.reserves_source()
                            && !activation.cost.has_non_mana_payment()
                            && ability
                                .costs
                                .as_ref()
                                .is_none_or(|cost| cost.objects.is_empty())
                            && !(version >= 4 && has_equip && ordinary_equip(ability)) =>
                    {
                        return Err(invalid(
                            "zero stack payment requires the exact V4 ordinary Equip result",
                        ));
                    }
                    ActivationResult::Stack => {}
                }
            }
            AbilityKind::Triggered { event } => {
                if instant_or_sorcery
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
                    has_attachment_form,
                    &invalid,
                )?;
            }
            AbilityKind::CastCost { modifier } => {
                check_static_shell(
                    instant_or_sorcery && !modifier.applies_to_self,
                    ability,
                    &invalid,
                )?;
                modifier.validate().map_err(invalid)?;
                if version < 4
                    && (modifier.predicate.requires_v4()
                        || modifier
                            .quantity
                            .as_ref()
                            .is_some_and(super::QueryQuantity::requires_v4))
                {
                    return Err(invalid("cast cost modifier requires schema-v4"));
                }
                if modifier.predicate.requires_v5() {
                    return Err(invalid(
                        "cast price qualifier is outside this versioned prospective source scope",
                    ));
                }
                if version < 6 && modifier.predicate.requires_v6() {
                    return Err(invalid("cast cost predicate requires schema-v6"));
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
                if version < 6 && rule.requires_v6() {
                    return Err(invalid("damage rule requires schema-v6"));
                }
                match rule {
                    super::DamageRule::AddAmount { .. } => {
                        if rule.closed_addition().is_none() {
                            return Err(invalid("unsupported damage replacement rule"));
                        }
                    }
                    super::DamageRule::ProhibitPrevention(prohibition) => {
                        if !prohibition.is_valid() {
                            return Err(invalid("unsupported damage prevention prohibition"));
                        }
                    }
                }
            }
            AbilityKind::Entry { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                validate_entry_rule(rule, version, has_kicker, &mut entry_axes, &invalid)?;
            }
            AbilityKind::StatDefinition { definition } => {
                check_static_shell(instant_or_sorcery || !creature, ability, &invalid)?;
                definition
                    .validate()
                    .map_err(|error| invalid(&error.to_string()))?;
                check_quantity_version(
                    &definition.quantity,
                    version,
                    "stat definition requires schema-v4 or schema-v5",
                    "stat quantity requires schema-v6",
                    &invalid,
                )?;
            }
            AbilityKind::QualifiedContinuous { modifier } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                modifier
                    .validate(version)
                    .map_err(|error| invalid(&error.to_string()))?;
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
                    has_attachment_form,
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
                check_static_shell(instant_or_sorcery || !creature, ability, &invalid)?;
                restriction
                    .validate(version)
                    .map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::QualifiedContinuousGroup { modifiers } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 || modifiers.len() < 2 {
                    return Err(invalid(
                        "ordered multiple continuous clauses require schema-v6",
                    ));
                }
                for modifier in modifiers {
                    modifier
                        .validate(version)
                        .map_err(|error| invalid(&error.to_string()))?;
                    validate_recipient_binding(
                        &modifier.base.recipients,
                        version,
                        has_color_designation,
                        has_attachment_form,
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
            AbilityKind::EquipGrant { .. } | AbilityKind::GrantedEquip { .. } => {
                return Err(invalid(
                    "granted Equip has no admitted source-to-activation binding",
                ));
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
    if soulbond_slots[0] != soulbond_slots[1] {
        return Err(invalid(
            "Soulbond lacks an authenticated sibling entry role",
        ));
    }
    let nonmana_land = version >= 4
        && land
        && !card.basic
        && matches!(card.abilities.as_slice(), [ability] if nonmana_search_land(ability));
    if version >= 5 && land && !distinct_intrinsic_mana(card, mana_count) {
        return Err(invalid(
            "multiple basic land subtypes require exact distinct intrinsic mana abilities",
        ));
    }
    if spell_count != usize::from(!land && !card.token)
        || (land && mana_count == 0 && !nonmana_land)
        || (mana_count > 1 && !unit_mana_alternatives)
        || (overload_body && spell_count != 1)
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
    let checked = match &ability.kind {
        AbilityKind::Spell => cost.validate(),
        AbilityKind::Activated { activation }
            if version >= 5
                && activation.result == ActivationResult::Stack
                && !cost.objects.is_empty()
                && cost.x_units == 0
                && cost.kicker.is_none() =>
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
    if version < 4 && (cost.x_units != 0 || cost.kicker.is_some()) {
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
        || version >= 6 && matches!(ability.kind, AbilityKind::Triggered { .. });
    if version < 4
        || !acts_through_modes
        || matches!(ability.kind, AbilityKind::Spell) && !instant_or_sorcery
        || !ability.targets.is_empty()
        || !ability.target_groups.is_empty()
        || !ability.instructions.is_empty()
        || ability
            .mode_count
            .is_some_and(|count| version < 6 || count == 0 || usize::from(count) > ability.modes.len())
        || !(2..=16).contains(&ability.modes.len())
        || ability
            .modes
            .iter()
            .enumerate()
            .any(|(index, mode)| {
                !mode.has_valid_id(index)
                    || mode.instructions.is_empty()
                    || mode.targets.len() > if version >= 6 && matches!(mode.instructions.as_slice(), [Operation::CreaturePowerDamage { .. }]) { 2 } else { 1 }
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
    for target in ability.all_targets() {
        if matches!(target, TargetRequirement::PermanentOrPlayer)
            && (version < 6
                || ability.targets != [TargetRequirement::PermanentOrPlayer]
                || !ability.target_groups.is_empty()
                || !ability.modes.is_empty()
                || !matches!(
                    ability.instructions.as_slice(),
                    [Operation::ControlledAttachmentSet { target: 0 }]
                ))
        {
            return Err(invalid(
                "mixed permanent-or-player target requires its controlled attachment-set body",
            ));
        }
        if target.is_opponent_only() && version < 6 {
            return Err(invalid("opponent-only target requires schema-v6"));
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
            if predicate.token.is_some()
                || (version < 5 && predicate.requires_v5())
                || predicate
                    .keywords_all
                    .iter()
                    .any(|keyword| *keyword != super::Keyword::Defender)
            {
                return Err(invalid(
                    "typed keyword or token predicate is outside this target scope",
                ));
            }
            if version < 4
                && (predicate.requires_v4()
                    || matches!(
                        target,
                        TargetRequirement::OwnGraveyard {
                            maximum_mana_value: Some(_),
                            ..
                        }
                    ))
            {
                return Err(invalid("target predicate requires schema-v4"));
            }
            if version < 6 && predicate.requires_v6() {
                return Err(invalid("target predicate requires schema-v6"));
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

fn validate_recipient_binding(
    recipients: &RecipientBinding,
    version: u16,
    has_color_designation: bool,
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
        RecipientBinding::AttachedObject { .. } if !has_attachment_form => {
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
        super::EntryRule::IfKickedCounters { .. } => {
            if version < 6 {
                return Err(invalid(
                    "kicked entry counter rule requires schema-v6",
                ));
            }
            if !has_kicker {
                return Err(invalid(
                    "kicked entry counter rule requires an authored kicker cost",
                ));
            }
        }
        _ => {}
    }
    if version < 6 && rule.requires_v6() {
        return Err(invalid("entry rule requires schema-v6"));
    }
    rule.validate()
        .map_err(|error| invalid(&error.to_string()))?;
    if (version < 5 && (rule.requires_entry_choice_carrier() || !entry_axes.is_empty()))
        || !entry_axes.insert(rule.stacking_axis())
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
                        ManaRiderSubject::Forest => pred.subtypes_any.as_slice() == ["forest"],
                    }
            });
            if version < 6 || !has_color_designation || !matches_subject {
                return Err(invalid(
                    "chosen-color mana rider requires a V6 Aura with choose_color entry and matching land/forest enchant predicate",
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

pub(super) fn ordinary_equip(ability: &super::AbilityDefinition) -> bool {
    matches!(&ability.kind, AbilityKind::Activated { activation }
        if activation.timing == ActivationTiming::Sorcery
            && activation.access == super::ActivationAccess::BattlefieldController
            && activation.result == ActivationResult::Stack
            && !activation.cost.tap_source
            && !activation.cost.sacrifice_source
            && activation.requirements.is_empty()
            && activation.spend_restriction.is_none())
        && ability.targets.as_slice()
            == [TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            }]
        && matches!(
            ability.instructions.as_slice(),
            [Operation::AttachSource { target: 0 }]
        )
}

fn nonmana_search_land(ability: &super::AbilityDefinition) -> bool {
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
        && matches!(
            ability.instructions.as_slice(),
            [Operation::Library {
                instruction: super::library::LibraryInstruction::SearchBasicLand {
                    destination: super::library::BasicLandDestination::BattlefieldTapped,
                }
            }]
        )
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

pub(super) fn materialize_tokens(
    cards: &[CardDefinition],
    tokens: &[TokenDefinition],
    version: u16,
) -> Result<Vec<CardDefinition>, ArtifactError> {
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
            .ok_or_else(|| invalid("parent ability unavailable"))?;
        let path = super::derivative_address::require_derivative_path(
            &token.id,
            &token.parent_ability,
            version,
            token.instruction_path.as_ref(),
        )?;
        let mut matches = false;
        super::instruction_path::visit_instruction_paths(
            &ability.instructions,
            |candidate, operation| {
                if *candidate == path {
                    matches = operation.token_definition() == Some(&token.id);
                }
            },
        )
        .map_err(invalid)?;
        if !matches {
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
            aura_enchant: None,
            abilities: token.abilities.clone(),
            source,
        });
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
    for card in catalog.cards() {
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
    for card in catalog.cards() {
        for ability in &card.abilities {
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
    let mut count = commanders.len();
    for (id, quantity) in library {
        let card = catalog
            .card(id)
            .ok_or_else(|| ArtifactError::new(format!("Unavailable card {id}")))?;
        if quantity == 0
            || quantity > 99
            || commanders.iter().any(|commander| commander.id == id)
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
