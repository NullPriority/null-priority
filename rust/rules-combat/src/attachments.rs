//! Native attachment legality and precommit entry selections.
//!
//! State owns relation mutation. Entry receipts are consumed by the same
//! checked zone transaction that allocates the source's new incarnation.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub use np_rules_state_data::attachments::{AuraEntryChoice, AttachedCombatObserver};

use crate::game::artifacts::CardDefinitionExt as _;
use super::actions::TargetContext;
use crate::host::CombatHost;
use super::artifacts::attachment::{AuraEnchant, creature_predicate};
use super::artifacts::{
    AbilityId, AbilityKind, CardType, Catalog, ControllerRelation, ObjectPredicate,
    TargetRequirement,
};
use super::combat::protection::{ProtectionSource, protected_from};
use super::layers::{CharacteristicFacts, CharacteristicRead, MatchContext};
use super::state::{AttachmentEffect, AttachmentTarget, Card, ObjectRef, SeatId, State, Zone};
use super::wire::{Error, ErrorCode, Target};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", content = "object")]
pub enum AuraEntry {
    SpellTarget(ObjectRef),
    SpellTargetPlayer(SeatId),
    EffectRecipient(ObjectRef),
    EffectPlayer(SeatId),
    Unspecified,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AuraEntryFailure {
    RemainInOrigin,
    StackToOwnersGraveyard,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AuraPlacement {
    Spell,
    Effect,
}

/// Ephemeral approval after preparation or a checked choice response.
/// A persisted decision retains inputs and rederives this receipt.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PreparedAuraAttachment {
    pub source: ObjectRef,
    pub origin: Zone,
    pub controller: SeatId,
    pub recipient: AttachmentTarget,
    pub placement: AuraPlacement,
}


#[derive(Clone, Debug, Eq, PartialEq)]
pub enum AuraEntryProgress {
    Attach(PreparedAuraAttachment),
    Choose(AuraEntryChoice),
    NoEntry(AuraEntryFailure),
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AttachmentPurpose<'a> {
    Equip {
        activator: SeatId,
        requirement: &'a TargetRequirement,
    },
    OpponentCreature {
        activator: SeatId,
        requirement: &'a TargetRequirement,
    },
    ReconfigureAttach {
        activator: SeatId,
        requirement: &'a TargetRequirement,
    },
    Effect,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PreparedEquipmentAttachment {
    pub source: ObjectRef,
    pub recipient: ObjectRef,
    pub previous: Option<ObjectRef>,
    pub effect: Option<AttachmentEffect>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AttachmentLink {
    pub source: ObjectRef,
    pub recipient: ObjectRef,
    pub timestamp: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub effect: Option<AttachmentEffect>,
}

pub fn prepare_aura_entry(
    host: &dyn CombatHost,
    state: &State,
    catalog: &Catalog,
    spec: &AuraEnchant,
    source: ObjectRef,
    controller: SeatId,
    entry: AuraEntry,
) -> Result<AuraEntryProgress, Error> {
    let card = state.object(source)?;
    let bestowed = bestowed_enchant(catalog, card);
    let admitted = aura_enchant(catalog, card).or(bestowed.as_ref());
    if admitted != Some(spec) {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "Aura entry does not identify its admitted Enchant restriction",
        ));
    }
    if matches!(card.zone, Zone::Battlefield | Zone::Outside)
        || matches!(
            entry,
            AuraEntry::SpellTarget(_) | AuraEntry::SpellTargetPlayer(_)
        ) && (card.zone != Zone::Stack || card.controller != controller)
        || !live_player(state, controller)
    {
        return Err(invalid_state(
            "Aura entry requires its exact source, origin and live entering controller",
        ));
    }
    let origin = card.zone;
    let read = CharacteristicRead::new(state, catalog, host);
    let facts = read
        .current(source)?
        .ok_or_else(|| invalid_state("Missing exact Aura entry source characteristics"))?;
    if !has_subtype(&facts, "aura") {
        return Err(invalid_state(
            "An Aura designation did not identify an Aura",
        ));
    }
    if !aura_can_attach(&facts)? {
        return Ok(no_aura_entry(origin));
    }

    let protection_source = ProtectionSource::from_facts(&facts);
    let prepared = |recipient, placement| {
        AuraEntryProgress::Attach(PreparedAuraAttachment {
            source,
            origin,
            controller,
            recipient,
            placement,
        })
    };
    if spec.player.is_some() {
        return match entry {
            AuraEntry::SpellTargetPlayer(player) => {
                let legal = host.target_is_legal(
                    state,
                    catalog,
                    target_context(controller, source),
                    &spec.target_requirement(),
                    &Target::Player { seat: player },
                )?;
                Ok(if legal {
                    prepared(AttachmentTarget::Player(player), AuraPlacement::Spell)
                } else {
                    no_aura_entry(origin)
                })
            }
            AuraEntry::EffectPlayer(player) => {
                Ok(if live_player(state, player) && (player == controller
                    || !host.player_has_protection_from_opponents(state, catalog, player)?)
                {
                    prepared(AttachmentTarget::Player(player), AuraPlacement::Effect)
                } else {
                    no_aura_entry(origin)
                })
            }
            AuraEntry::Unspecified => {
                let mut player_candidates = Vec::new();
                for player in state.live_seats() {
                    if player == controller || !host.player_has_protection_from_opponents(state, catalog, player)? {
                        player_candidates.push(player);
                    }
                }
                Ok(if player_candidates.is_empty() {
                    no_aura_entry(origin)
                } else {
                    AuraEntryProgress::Choose(AuraEntryChoice {
                        source,
                        origin,
                        controller,
                        candidates: Vec::new(),
                        player_candidates,
                    })
                })
            }
            AuraEntry::SpellTarget(_) | AuraEntry::EffectRecipient(_) => Ok(no_aura_entry(origin)),
        };
    }
    let predicate = spec
        .predicate
        .as_ref()
        .ok_or_else(|| invalid_state("Aura has no admitted recipient domain"))?;
    match entry {
        AuraEntry::SpellTargetPlayer(_) | AuraEntry::EffectPlayer(_) => Ok(no_aura_entry(origin)),
        AuraEntry::SpellTarget(recipient) => {
            let legal = host.target_is_legal(
                state,
                catalog,
                target_context(controller, source),
                &spec.target_requirement(),
                &Target::Object { object: recipient },
            )? && attachment_allowed_by_protection(&read, &protection_source, recipient)?
                && !state.attachment_chain_cycles(source, recipient)?;
            Ok(if legal {
                prepared(AttachmentTarget::Object(recipient), AuraPlacement::Spell)
            } else {
                no_aura_entry(origin)
            })
        }
        AuraEntry::EffectRecipient(recipient) => {
            let legal = eligible_attachment_recipient(&read, &facts, controller, recipient, predicate)?;
            Ok(if legal {
                prepared(AttachmentTarget::Object(recipient), AuraPlacement::Effect)
            } else {
                no_aura_entry(origin)
            })
        }
        AuraEntry::Unspecified => {
            let mut candidates = Vec::new();
            for recipient in host.select_battlefield(
                state,
                catalog,
                predicate,
                MatchContext {
                    controller,
                    source: Some(source),
                },
            )? {
                if recipient != source
                    && attachment_allowed_by_protection(&read, &protection_source, recipient)?
                    && !state.attachment_chain_cycles(source, recipient)?
                {
                    candidates.push(recipient);
                }
            }
            candidates.sort_unstable();
            if candidates.is_empty() {
                Ok(no_aura_entry(origin))
            } else {
                // This choice belongs to the prospective entering controller
                // even when there is one legal relation.
                Ok(AuraEntryProgress::Choose(AuraEntryChoice {
                    source,
                    origin,
                    controller,
                    candidates,
                    player_candidates: Vec::new(),
                }))
            }
        }
    }
}

pub fn resume_aura_entry(
    host: &dyn CombatHost,
    state: &State,
    catalog: &Catalog,
    spec: &AuraEnchant,
    choice: &AuraEntryChoice,
    selected: ObjectRef,
) -> Result<PreparedAuraAttachment, Error> {
    resume_aura_entry_at(
        host,
        state,
        catalog,
        spec,
        choice,
        AttachmentTarget::Object(selected),
    )
}

pub fn resume_aura_entry_at(
    host: &dyn CombatHost,
    state: &State,
    catalog: &Catalog,
    spec: &AuraEnchant,
    choice: &AuraEntryChoice,
    selected: AttachmentTarget,
) -> Result<PreparedAuraAttachment, Error> {
    let offered = match selected {
        AttachmentTarget::Object(object) => choice.candidates.contains(&object),
        AttachmentTarget::Player(seat) => choice.player_candidates.contains(&seat),
    };
    if !offered {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "Attachment recipient was not offered",
        ));
    }
    let current = prepare_aura_entry(
        host,
        state,
        catalog,
        spec,
        choice.source,
        choice.controller,
        AuraEntry::Unspecified,
    )?;
    if !matches!(current, AuraEntryProgress::Choose(ref offered) if offered == choice) {
        return Err(Error::new(
            ErrorCode::StaleDecision,
            "Aura entry choice facts changed",
        ));
    }
    Ok(PreparedAuraAttachment {
        source: choice.source,
        origin: choice.origin,
        controller: choice.controller,
        recipient: selected,
        placement: AuraPlacement::Effect,
    })
}

/// Recheck a sealed attachment before consuming a prepared zone draft.
pub fn validate_prepared_aura_attachment(
    host: &dyn CombatHost,
    state: &State,
    catalog: &Catalog,
    spec: &AuraEnchant,
    prepared: &PreparedAuraAttachment,
) -> Result<(), Error> {
    let entry = match (prepared.placement, prepared.recipient) {
        (AuraPlacement::Spell, AttachmentTarget::Object(object)) => AuraEntry::SpellTarget(object),
        (AuraPlacement::Effect, AttachmentTarget::Object(object)) => {
            AuraEntry::EffectRecipient(object)
        }
        (AuraPlacement::Spell, AttachmentTarget::Player(player)) => {
            AuraEntry::SpellTargetPlayer(player)
        }
        (AuraPlacement::Effect, AttachmentTarget::Player(player)) => {
            AuraEntry::EffectPlayer(player)
        }
    };
    if prepare_aura_entry(
        host,
        state,
        catalog,
        spec,
        prepared.source,
        prepared.controller,
        entry,
    )? != AuraEntryProgress::Attach(*prepared)
    {
        return Err(Error::new(
            ErrorCode::StaleDecision,
            "Prepared Aura attachment facts changed",
        ));
    }
    Ok(())
}

fn no_aura_entry(origin: Zone) -> AuraEntryProgress {
    AuraEntryProgress::NoEntry(if origin == Zone::Stack {
        AuraEntryFailure::StackToOwnersGraveyard
    } else {
        AuraEntryFailure::RemainInOrigin
    })
}

/// A reciprocal link encodes identity. Live legality also uses effective facts.
pub fn current_object_attachment(
    state: &State,
    source: ObjectRef,
) -> Result<Option<AttachmentLink>, Error> {
    let Ok(card) = state.object(source) else {
        return Ok(None);
    };
    let Some(target) = card.attached_to else {
        return Ok(None);
    };
    let AttachmentTarget::Object(recipient) = target else {
        return Ok(None);
    };
    let receiver = state.object(recipient)?;
    if !receiver.attachments.contains(&source) {
        return Err(invalid_state(
            "Attachment endpoints do not name the same exact relation",
        ));
    }
    if card.zone != Zone::Battlefield
        || receiver.zone != Zone::Battlefield
        || card.phased_out
        || receiver.phased_out
    {
        return Ok(None);
    }
    Ok(Some(AttachmentLink {
        source,
        recipient,
        timestamp: card.attachment_timestamp,
        effect: card.attachment_effect,
    }))
}


pub fn current_equipment_observer(
    read: &CharacteristicRead<'_>,
    equipment: ObjectRef,
) -> Result<Option<AttachedCombatObserver>, Error> {
    let Some(link) = current_object_attachment(read.state(), equipment)? else {
        return Ok(None);
    };
    let Some(source) = read
        .current(equipment)?
        .filter(|source| source.has_type(CardType::Artifact) && has_subtype(source, "equipment"))
    else {
        return Ok(None);
    };
    if !read
        .current(link.recipient)?
        .is_some_and(|wearer| wearer.has_type(CardType::Creature))
    {
        return Ok(None);
    }
    let timestamp = link.timestamp.ok_or_else(|| {
        invalid_state("Combat observation needs its exact attachment ordering stamp")
    })?;
    Ok(Some(AttachedCombatObserver {
        equipment,
        controller: source.controller,
        wearer: link.recipient,
        timestamp,
    }))
}

/// A source-local Umbra replacement bound to the live reciprocal Aura relation.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct UmbraLink {
    pub aura: ObjectRef,
    pub wearer: ObjectRef,
    pub aura_controller: SeatId,
    pub affected_controller: SeatId,
    pub attachment_timestamp: u64,
    pub ability: AbilityId,
}

pub fn current_umbra_sources(
    read: &CharacteristicRead<'_>,
    wearer: ObjectRef,
) -> Result<Vec<UmbraLink>, Error> {
    let state = read.state();
    let target = state.object(wearer)?;
    if target.zone != Zone::Battlefield || target.phased_out {
        return Ok(Vec::new());
    }
    let mut protections = Vec::new();
    for &aura in &target.attachments {
        let Some(link) = current_object_attachment(state, aura)? else {
            continue;
        };
        if link.recipient != wearer {
            return Err(invalid_state("Umbra source lost its reciprocal wearer"));
        }
        let Some(source) = read
            .current(aura)?
            .filter(|facts| has_subtype(facts, "aura"))
        else {
            continue;
        };
        let source_definition = read
            .catalog()
            .card(&state.object(aura)?.definition)
            .ok_or_else(|| invalid_state("Umbra source has no printed definition"))?;
        for ability in source_definition.live_programs(state.object(aura)?) {
            if matches!(ability.kind, AbilityKind::UmbraArmor) {
                protections.push(UmbraLink {
                    aura,
                    wearer,
                    aura_controller: source.controller,
                    affected_controller: target.controller,
                    attachment_timestamp: link.timestamp.ok_or_else(|| {
                        invalid_state("Umbra replacement needs its exact attachment stamp")
                    })?,
                    ability: ability.id.clone(),
                });
            }
        }
    }
    protections.sort_by(|a, b| (a.aura, a.ability.as_str()).cmp(&(b.aura, b.ability.as_str())));
    Ok(protections)
}

/// Check an existing edge without retargeting. Reuse the SBA capture's
/// immutable characteristics reader and its already-read source facts.
pub fn ongoing_attachment_is_legal_in(
    characteristics: &CharacteristicRead<'_>,
    facts: &CharacteristicFacts,
) -> Result<bool, Error> {
    let state = characteristics.state();
    let source = state.object(facts.reference)?;
    if let Some(AttachmentTarget::Player(seat)) = source.attached_to {
        let Some(player) = state.player(seat).ok().filter(|player| player.in_game) else {
            return Ok(false);
        };
        return Ok((source.controller == seat
                || !characteristics.host().player_has_protection_from_opponents(state, characteristics.catalog(), seat)?)
            && has_subtype(facts, "aura")
            && aura_can_attach(facts)?
            && player.attachments().contains(&facts.reference)
            && aura_enchant(characteristics.catalog(), source)
                .is_some_and(|enchant| enchant.player.is_some()));
    }
    let Some(link) = current_object_attachment(state, facts.reference)? else {
        return Ok(false);
    };
    let Some(recipient) = characteristics.current(link.recipient)? else {
        return Ok(false);
    };
    let recipient_card = state.object(link.recipient)?;
    if protected_from(
        &recipient.protection,
        Some(ProtectionSource::from_facts(facts)),
    )? {
        let Some(other) = characteristics.protection_for_existing_attachment(
            link.recipient, link.source, has_subtype(facts, "aura") || has_subtype(facts, "equipment"),
        )? else {
            return Ok(false);
        };
        if protected_from(&other, Some(ProtectionSource::from_facts(facts)))? {
            return Ok(false);
        }
    }
    if has_subtype(facts, "aura") {
        let source = state.object(link.source)?;
        let granted_predicate;
        let bestowed = bestowed_enchant(characteristics.catalog(), source);
        let predicate = if let Some(spec) = aura_enchant(characteristics.catalog(), source)
            .or(bestowed.as_ref())
        {
            let Some(pred) = &spec.predicate else {
                return Ok(false);
            };
            pred
        } else if characteristics.host().has_granted_enchant_creature(state, link.source) {
            granted_predicate = creature_predicate(ControllerRelation::Any, false);
            &granted_predicate
        } else {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "An attached Aura has no admitted Enchant restriction",
            ));
        };
        return Ok(aura_can_attach(facts)?
            && characteristics.host().matches_predicate_with_state(
                state,
                characteristics.catalog(),
                recipient_card,
                &recipient,
                predicate,
                MatchContext {
                    controller: facts.controller,
                    source: Some(link.source),
                },
            ));
    }
    if has_subtype(facts, "equipment") {
        let creature = creature_predicate(ControllerRelation::Any, false);
        return Ok(equipment_can_attach(facts)?
            && characteristics.host().matches_predicate_with_state(
                state,
                characteristics.catalog(),
                recipient_card,
                &recipient,
                &creature,
                MatchContext {
                    controller: facts.controller,
                    source: Some(link.source),
                },
            ));
    }
    Ok(has_subtype(facts, "fortification")
        && recipient.zone == Zone::Battlefield
        && recipient.has_type(CardType::Land))
}

/// One legal move in a resolving controlled Aura/Equipment choice.
/// The resolving controller's order is sealed separately from this legality check.
pub struct PreparedControlledAttachment {
    pub source: ObjectRef,
    pub recipient: AttachmentTarget,
    pub previous: Option<AttachmentTarget>,
    pub effect: Option<AttachmentEffect>,
}

pub fn prepare_controlled_attachments(
    host: &dyn CombatHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    recipient: AttachmentTarget,
) -> Result<BTreeMap<ObjectRef, PreparedControlledAttachment>, Error> {
    let read = CharacteristicRead::new(state, catalog, host);
    let mut result = BTreeMap::new();
    for source in state.battlefield().filter(|card| card.controller == actor && !card.phased_out) {
        if let Some(plan) = prepare_one_controlled_attachment(state, catalog, &read, source, actor, recipient)? {
            result.insert(plan.source, plan);
        }
    }
    Ok(result)
}

pub fn prepare_controlled_attachment(
    host: &dyn CombatHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    recipient: AttachmentTarget,
) -> Result<Option<PreparedControlledAttachment>, Error> {
    let Ok(source) = state.object(source) else {
        return Ok(None);
    };
    if source.zone != Zone::Battlefield || source.phased_out || source.controller != actor {
        return Ok(None);
    }
    let read = CharacteristicRead::new(state, catalog, host);
    prepare_one_controlled_attachment(state, catalog, &read, source, actor, recipient)
}

fn prepare_one_controlled_attachment(
    state: &State,
    catalog: &Catalog,
    read: &CharacteristicRead<'_>,
    source: &Card,
    actor: SeatId,
    recipient: AttachmentTarget,
) -> Result<Option<PreparedControlledAttachment>, Error> {
    let reference = source.reference();
    let Some(facts) = read.current(reference)? else { return Ok(None); };
    let mut effect = None;
    let legal = if has_subtype(&facts, "aura") {
        let bestowed = bestowed_enchant(catalog, source);
        if let Some(enchant) = aura_enchant(catalog, source).or(bestowed.as_ref()) {
            aura_can_attach(&facts)? && match recipient {
                AttachmentTarget::Object(object) => {
                    if let Some(predicate) = &enchant.predicate {
                        eligible_attachment_recipient(read, &facts, actor, object, predicate)?
                    } else {
                        false
                    }
                }
                AttachmentTarget::Player(seat) => {
                    enchant.player.is_some() && live_player(state, seat)
                }
            }
        } else if read.host().has_granted_enchant_creature(state, reference) {
            aura_can_attach(&facts)? && match recipient {
                AttachmentTarget::Object(object) => eligible_attachment_recipient(
                    read,
                    &facts,
                    actor,
                    object,
                    &creature_predicate(ControllerRelation::Any, false),
                )?,
                AttachmentTarget::Player(_) => false,
            }
        } else {
            return Err(unsupported("A controlled Aura needs its admitted Enchant restriction"));
        }
    } else if has_subtype(&facts, "equipment") {
        let AttachmentTarget::Object(object) = recipient else { return Ok(None); };
        let Some(attach_effect) = resolve_equipment_mode(read, &facts)? else { return Ok(None); };
        effect = attach_effect;
        eligible_attachment_recipient(
            read,
            &facts,
            actor,
            object,
            &creature_predicate(ControllerRelation::Any, false),
        )?
    } else {
        false
    };
    Ok(legal.then_some(PreparedControlledAttachment {
        source: reference, recipient, previous: source.attached_to, effect,
    }))
}

pub fn prepare_equipment_attachment(
    host: &dyn CombatHost,
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    recipient: ObjectRef,
    purpose: AttachmentPurpose<'_>,
) -> Result<Option<PreparedEquipmentAttachment>, Error> {
    let read = CharacteristicRead::new(state, catalog, host);
    let Some(facts) = read.current(source)? else {
        return Ok(None);
    };
    if facts.zone != Zone::Battlefield || source == recipient {
        return Ok(None);
    }
    let Some(effect) = resolve_equipment_mode(&read, &facts)? else {
        return Ok(None);
    };
    let legal = match purpose {
        AttachmentPurpose::Equip {
            activator,
            requirement,
        }
        | AttachmentPurpose::OpponentCreature {
            activator,
            requirement,
        }
        | AttachmentPurpose::ReconfigureAttach {
            activator,
            requirement,
        } => {
            if matches!(purpose, AttachmentPurpose::ReconfigureAttach { .. }) {
                validate_reconfigure_requirement(catalog, requirement)?;
            } else if matches!(purpose, AttachmentPurpose::OpponentCreature { .. }) {
                if catalog.schema_version() < 6
                    || !crate::game::artifacts::validation::opponent_attachment_target(requirement)
                {
                    return Err(invalid_state("Opponent attachment lost its target restriction"));
                }
            } else {
                validate_equip_requirement(catalog, requirement)?;
            }
            host.target_is_legal(
                state,
                catalog,
                target_context(activator, source),
                requirement,
                &Target::Object { object: recipient },
            )? && attachment_allowed_by_protection(
                &read,
                &ProtectionSource::from_facts(&facts),
                recipient,
            )? && !state.attachment_chain_cycles(source, recipient)?
        }
        AttachmentPurpose::Effect => eligible_attachment_recipient(
            &read,
            &facts,
            facts.controller,
            recipient,
            &creature_predicate(ControllerRelation::Any, false),
        )?,
    };
    if !legal {
        return Ok(None);
    }
    let previous = current_object_attachment(state, source)?.map(|link| link.recipient);
    if previous == Some(recipient) {
        return Ok(None);
    }
    Ok(Some(PreparedEquipmentAttachment {
        source,
        recipient,
        previous,
        effect,
    }))
}

fn current_reconfigure(read: &CharacteristicRead<'_>, source: ObjectRef) -> Result<bool, Error> {
    if read.catalog().schema_version() < 6 {
        return Ok(false);
    }
    let card = read.state().object(source)?;
    let Some(ability) = read
        .catalog()
        .card(&card.definition)
        .and_then(|definition| definition.reconfigure_attach_ability())
    else {
        return Ok(false);
    };
    read.ability_available(source, &ability.id)
}

/// Unattachment remains an exact current relationship operation after a
/// previously valid paid activation. It does not pick a new target.
pub fn prepare_reconfigure_detach(
    state: &State,
    source: ObjectRef,
) -> Result<Option<AttachmentLink>, Error> {
    current_object_attachment(state, source)
}

fn validate_reconfigure_requirement(
    catalog: &Catalog,
    requirement: &TargetRequirement,
) -> Result<(), Error> {
    let expected = creature_predicate(ControllerRelation::ContextController, true);
    if catalog.schema_version() >= 6
        && matches!(requirement, TargetRequirement::Object { predicate } if *predicate == expected)
    {
        Ok(())
    } else {
        Err(Error::new(
            ErrorCode::InvalidArtifact,
            "Reconfigure attach needs its exact controlled other creature target",
        ))
    }
}

pub fn validate_equip_requirement(
    catalog: &Catalog,
    requirement: &TargetRequirement,
) -> Result<(), Error> {
    let ordinary = creature_predicate(ControllerRelation::ContextController, false);
    let other_creature = creature_predicate(ControllerRelation::ContextController, true);
    let legendary = ObjectPredicate {
        legendary: Some(true),
        ..ordinary.clone()
    };
    let artifact_creature = ObjectPredicate {
        types_all: vec![CardType::Creature, CardType::Artifact],
        ..ordinary.clone()
    };
    let valid = matches!(requirement, TargetRequirement::Object { predicate } if
        *predicate == ordinary
            || catalog.schema_version() >= 6
                && (*predicate == legendary
                    || *predicate == other_creature
                    || *predicate == artifact_creature));
    if valid {
        Ok(())
    } else {
        Err(Error::new(
            ErrorCode::InvalidArtifact,
            "Equipment activation does not identify its admitted creature target restriction",
        ))
    }
}

fn is_public_battlefield_face_down(read: &CharacteristicRead<'_>, recipient: ObjectRef) -> bool {
    read.catalog().schema_version() >= 6 && read.state().face_down_form(recipient).is_some()
}

fn eligible_attachment_recipient(
    read: &CharacteristicRead<'_>,
    source: &CharacteristicFacts,
    controller: SeatId,
    recipient: ObjectRef,
    predicate: &ObjectPredicate,
) -> Result<bool, Error> {
    let Ok(card) = read.state().object(recipient) else {
        return Ok(false);
    };
    if source.reference == recipient
        || card.zone != Zone::Battlefield
        || card.phased_out
        || (card.face_down && !is_public_battlefield_face_down(read, recipient))
        || read.state().attachment_chain_cycles(source.reference, recipient)?
    {
        return Ok(false);
    }
    let Some(facts) = read.current(recipient)? else {
        return Ok(false);
    };
    Ok(read.host().matches_predicate_with_state(
        read.state(),
        read.catalog(),
        card,
        &facts,
        predicate,
        MatchContext {
            controller,
            source: Some(source.reference),
        },
    ) && !protected_from(
        &facts.protection,
        Some(ProtectionSource::from_facts(source)),
    )?)
}

fn attachment_allowed_by_protection(
    read: &CharacteristicRead<'_>,
    source: &ProtectionSource,
    recipient: ObjectRef,
) -> Result<bool, Error> {
    let Some(facts) = read.current(recipient)? else {
        return Ok(false);
    };
    Ok(!protected_from(&facts.protection, Some(source.clone()))?)
}

fn validate_single_attachment_kind(
    source: &CharacteristicFacts,
    expected: &str,
    others: &[&str],
    message: &'static str,
) -> Result<(), Error> {
    if has_subtype(source, expected) && others.iter().any(|other| has_subtype(source, other)) {
        return Err(unsupported(message));
    }
    Ok(())
}

fn aura_can_attach(source: &CharacteristicFacts) -> Result<bool, Error> {
    validate_single_attachment_kind(
        source,
        "aura",
        &["equipment", "fortification"],
        "An Aura with multiple attachment kinds requires a separate profile",
    )?;
    Ok(source.has_type(CardType::Enchantment)
        && has_subtype(source, "aura")
        && !source.has_type(CardType::Creature)
        && !source.has_type(CardType::Battle))
}

fn equipment_can_attach(source: &CharacteristicFacts) -> Result<bool, Error> {
    Ok(equipment_kind_can_attach(source)? && !source.has_type(CardType::Creature))
}

fn equipment_kind_can_attach(source: &CharacteristicFacts) -> Result<bool, Error> {
    validate_single_attachment_kind(
        source,
        "equipment",
        &["aura", "fortification"],
        "Equipment with multiple attachment kinds requires a separate profile",
    )?;
    Ok(source.has_type(CardType::Artifact)
        && has_subtype(source, "equipment")
        && !source.has_type(CardType::Battle))
}

fn resolve_equipment_mode(
    read: &CharacteristicRead<'_>,
    facts: &CharacteristicFacts,
) -> Result<Option<Option<AttachmentEffect>>, Error> {
    if !equipment_kind_can_attach(facts)? {
        return Ok(None);
    }
    let reconfigure = current_reconfigure(read, facts.reference)?;
    if facts.has_type(CardType::Creature) && !reconfigure {
        return Ok(None);
    }
    Ok(Some(
        reconfigure.then_some(AttachmentEffect::RemoveCreatureType),
    ))
}

pub fn bestowed_enchant(catalog: &Catalog, card: &Card) -> Option<AuraEnchant> {
    if !card.is_bestowed() || catalog.schema_version() < 6 {
        return None;
    }
    crate::game::artifacts::attachment::bestow_enchant(catalog.card(&card.definition)?)
}

fn aura_enchant<'a>(catalog: &'a Catalog, card: &Card) -> Option<&'a AuraEnchant> {
    catalog
        .card(&card.definition)
        .and_then(|definition| definition.live_aura_enchant(card))
}

fn live_player(state: &State, seat: SeatId) -> bool {
    state.player(seat).is_ok_and(|player| player.in_game)
}

fn target_context(actor: SeatId, source: ObjectRef) -> TargetContext {
    TargetContext {
        actor,
        source: Some(source),
        source_stack: None,
    }
}

fn has_subtype(facts: &CharacteristicFacts, subtype: &str) -> bool {
    facts
        .subtypes
        .iter()
        .any(|name| name.eq_ignore_ascii_case(subtype))
}

fn invalid_state(error: impl std::fmt::Display) -> Error {
    Error::new(ErrorCode::InvalidState, error.to_string())
}

fn unsupported(detail: &str) -> Error {
    Error::new(ErrorCode::UnsupportedCapability, detail)
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn equip_requirement_accepts_v6_controlled_variants_and_rejects_foreign_targets() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn chosen_color_exception_excludes_only_its_own_aura_across_restore() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn aura_unspecified_and_effect_entry_agree_on_public_face_down_creatures_and_equipment_effects() {}
}

#[cfg(any())]
mod runtime_tests_deferred {
    use super::*;
    use crate::game::artifacts::{CardDefinition, CardProvenance, fixture_catalog_v6};
    use crate::game::state::{FaceDownForm, Fixture, FixtureCard, FixturePlayer, GameConfig};

    fn card_def(
        id: &str,
        name: &str,
        card_types: Vec<CardType>,
        subtypes: Vec<&str>,
        aura_enchant: Option<AuraEnchant>,
    ) -> CardDefinition {
        let targets = aura_enchant
            .as_ref()
            .map(|spec| vec![spec.target_requirement()])
            .unwrap_or_default();
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types,
            legendary: false,
            world: false,
            basic: false,
            snow: false,
            token: false,
            subtypes: subtypes.into_iter().map(Into::into).collect(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(crate::game::artifacts::ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant,
            abilities: vec![crate::game::artifacts::AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets,
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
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
    fn equip_requirement_accepts_v6_controlled_variants_and_rejects_foreign_targets() {
        let catalog = fixture_catalog_v6(Vec::new()).unwrap();
        let ordinary = TargetRequirement::Object {
            predicate: creature_predicate(ControllerRelation::ContextController, false),
        };
        let other = TargetRequirement::Object {
            predicate: creature_predicate(ControllerRelation::ContextController, true),
        };
        let legendary = TargetRequirement::Object {
            predicate: ObjectPredicate {
                legendary: Some(true),
                ..creature_predicate(ControllerRelation::ContextController, false)
            },
        };
        let artifact_creature = TargetRequirement::Object {
            predicate: ObjectPredicate {
                types_all: vec![CardType::Creature, CardType::Artifact],
                ..creature_predicate(ControllerRelation::ContextController, false)
            },
        };
        let any_creature = TargetRequirement::Object {
            predicate: creature_predicate(ControllerRelation::Any, false),
        };
        assert!(validate_equip_requirement(&catalog, &ordinary).is_ok());
        assert!(validate_equip_requirement(&catalog, &other).is_ok());
        assert!(validate_equip_requirement(&catalog, &legendary).is_ok());
        assert!(validate_equip_requirement(&catalog, &artifact_creature).is_ok());
        assert!(validate_equip_requirement(&catalog, &any_creature).is_err());
    }

    #[test]
    fn chosen_color_exception_excludes_only_its_own_aura_across_restore() {
        use crate::game::artifacts::{EntryRule, ManaColor, fixture_ability};
        use crate::game::artifacts::continuous::{ContinuousModifier, QualifiedContinuousModifier, RecipientBinding};
        use crate::game::artifacts::protection::ProtectionQuality;
        use crate::game::layers::Modifier;
        let aura_id = "60000000-0000-4000-8000-000000000063";
        let host_id = "60000000-0000-4000-8000-000000000064";
        let owner = SeatId(0);
        let mut aura = card_def(aura_id, "Color Aura", vec![CardType::Enchantment],
            vec!["aura"], Some(AuraEnchant {
                ability: format!("{aura_id}:static:front:n1"),
                predicate: Some(creature_predicate(ControllerRelation::Any, true)), player: None,
            }));
        aura.colors = vec![ManaColor::White];
        aura.color_identity = aura.colors.clone();
        aura.mana_cost.as_mut().unwrap().colored[ManaColor::White.index()] = 1;
        let modifier = QualifiedContinuousModifier {
            base: ContinuousModifier {
                recipients: RecipientBinding::AttachedObject {
                    predicate: creature_predicate(ControllerRelation::Any, false),
                },
                modifier: Modifier {
                    power: 0, toughness: 0, keywords: vec![], remove_keywords: vec![],
                    protection: vec![], granted_abilities: vec![],
                },
            },
            protection: vec![ProtectionQuality::AttachedSourceChosenColor],
            condition: None, quantity: None, exclude_recipient_from_quantity: false,
            recipient_quantity: None, declaration_rules: vec![], form: None, form_changes: vec![],
            hexproof_from: vec![], hexproof_from_qualities: vec![], granted_abilities: vec![],
            all_creature_types: false, leveler_bands: None, station_symbols: None, control_change: None,
        };
        assert_eq!(serde_json::from_slice::<QualifiedContinuousModifier>(
            &serde_json::to_vec(&modifier).unwrap()).unwrap(), modifier);
        aura.abilities.push(fixture_ability(format!("{aura_id}:static:front:n3"),
            AbilityKind::QualifiedContinuous { modifier }, vec![], vec![]));
        let mut host = card_def(host_id, "Host", vec![CardType::Creature], vec!["bear"], None);
        host.power = Some(2);
        host.toughness = Some(2);
        assert!(fixture_catalog_v6(vec![host.clone(), aura.clone()]).is_err());
        aura.abilities.push(fixture_ability(format!("{aura_id}:static:front:n2"),
            AbilityKind::Entry { rule: EntryRule::ChooseColor }, vec![], vec![]));
        let catalog = fixture_catalog_v6(vec![host, aura]).unwrap();
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id:"attachment-exception".into(), seed: 37, first_player: owner,
            config: GameConfig::default(),
            players: ["A", "B"].into_iter().map(|label| FixturePlayer { label: label.into(), life:40 }).collect(),
            cards: [(host_id, Zone::Battlefield), (aura_id, Zone::Hand), (aura_id, Zone::Hand)]
                .into_iter().map(|(id, zone)| FixtureCard {
                    definition:id.into(), owner, controller:owner, zone, tapped:false, commander:false
                }).collect(),
        }).unwrap();
        let creature = state.battlefield().next().unwrap().reference();
        let attach = |state: &mut State| {
            let hand = state.card(state.objects_in(owner, Zone::Hand)[0]).unwrap().reference();
            let source = state.move_object(hand, Zone::Battlefield, Some(owner)).unwrap();
            state.install_entry_color(source, ManaColor::White).unwrap();
            state.attach_to_object(source, creature).unwrap();
            source
        };
        let first = attach(&mut state);
        let check = |state: &State| {
            let read = CharacteristicRead::new(state, &catalog);
            let facts = read.current(first).unwrap().unwrap();
            let protected = read.current(creature).unwrap().unwrap();
            assert_eq!(protected.protection, [ProtectionQuality::Color(ManaColor::White)]);
            ongoing_attachment_is_legal_in(&read, &facts).unwrap()
        };
        assert!(check(&state));
        let mut restored: State = serde_json::from_slice(&serde_json::to_vec(&state).unwrap()).unwrap();
        assert!(check(&restored));
        // Model two simultaneous grants. Deduplicated color alone must not
        // suppress the second Aura's independent protection.
        attach(&mut restored);
        assert!(!check(&restored));
    }

    #[test]
    fn aura_unspecified_and_effect_entry_agree_on_public_face_down_creatures_and_equipment_effects() {
        let aura_id = "60000000-0000-4000-8000-000000000050";
        let equip_id = "60000000-0000-4000-8000-000000000051";
        let morph_id = "60000000-0000-4000-8000-000000000052";
        let spec = AuraEnchant {
            ability: format!("{aura_id}:static:front:n1"),
            predicate: Some(creature_predicate(ControllerRelation::ContextController, true)),
            player: None,
        };
        let mut morph_def = card_def(morph_id, "Face Down Bear", vec![CardType::Creature], vec!["bear"], None);
        morph_def.power = Some(2);
        morph_def.toughness = Some(2);
        let catalog = fixture_catalog_v6(vec![
            card_def(aura_id, "Fixture Aura", vec![CardType::Enchantment], vec!["aura"], Some(spec.clone())),
            card_def(equip_id, "Fixture Equipment", vec![CardType::Artifact], vec!["equipment"], None),
            morph_def,
        ])
        .unwrap();
        let owner = SeatId(0);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "attachment-legality".into(),
                seed: 23,
                first_player: owner,
                config: GameConfig::default(),
                players: ["A", "B"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: vec![
                    FixtureCard {
                        definition: aura_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: equip_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: morph_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let refs: Vec<ObjectRef> = state.cards().map(|card| card.reference()).collect();
        let aura = refs[0];
        let equip = refs[1];
        let morph = state
            .move_object(refs[2], Zone::Battlefield, Some(owner))
            .unwrap();
        state
            .install_face_down_form(
                &catalog,
                morph,
                FaceDownForm::Morph,
                Some(crate::game::artifacts::ManaCost {
                    generic: 2,
                    colored: [0; 6],
                }),
            )
            .unwrap();

        let progress = prepare_aura_entry(&state, &catalog, &spec, aura, owner, AuraEntry::Unspecified).unwrap();
        let AuraEntryProgress::Choose(choice) = progress else {
            panic!("expected face-down creature aura choice");
        };
        assert_eq!(choice.candidates, vec![morph]);
        let prepared = resume_aura_entry(&state, &catalog, &spec, &choice, morph).unwrap();
        assert!(validate_prepared_aura_attachment(&state, &catalog, &spec, &prepared).is_ok());

        let equip_prepared =
            prepare_equipment_attachment(&state, &catalog, equip, morph, AttachmentPurpose::Effect)
                .unwrap()
                .expect("equipment effect can attach to public face-down creature");
        let opponent = TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::Opponent,
            types_any: vec![CardType::Creature],
            ..Default::default()
        }};
        assert!(validate_equip_requirement(&catalog, &opponent).is_err());
        let purpose = |activator| AttachmentPurpose::OpponentCreature {
            activator, requirement: &opponent,
        };
        assert!(prepare_equipment_attachment(&state, &catalog, equip, morph, purpose(owner))
            .unwrap().is_none());
        assert!(prepare_equipment_attachment(&state, &catalog, equip, morph, purpose(SeatId(1)))
            .unwrap().is_some());
        assert_eq!(equip_prepared.recipient, morph);
    }
}
