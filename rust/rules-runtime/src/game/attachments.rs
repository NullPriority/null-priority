//! Native attachment legality and precommit entry selections.
//!
//! State owns relation mutation. Entry receipts are consumed by the same
//! checked zone transaction that allocates the source's new incarnation.

use super::actions::{TargetContext, target_is_legal};
use super::artifacts::attachment::{AuraEnchant, creature_predicate};
use super::artifacts::{CardType, Catalog, ControllerRelation, ObjectPredicate, TargetRequirement};
use super::combat::protection::{ProtectionSource, protected_from};
use super::layers::{
    CharacteristicFacts, CharacteristicRead, MatchContext, matches, select_battlefield,
};
use super::state::{AttachmentTarget, ObjectRef, SeatId, State, Zone};
use super::wire::{Error, ErrorCode, Target};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", content = "object")]
pub enum AuraEntry {
    SpellTarget(ObjectRef),
    EffectRecipient(ObjectRef),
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
    pub recipient: ObjectRef,
    pub placement: AuraPlacement,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AuraEntryChoice {
    pub source: ObjectRef,
    pub origin: Zone,
    pub controller: SeatId,
    pub candidates: Vec<ObjectRef>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum AuraEntryProgress {
    Attach(PreparedAuraAttachment),
    Choose(AuraEntryChoice),
    NoEntry(AuraEntryFailure),
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AttachmentPurpose {
    Equip { activator: SeatId },
    Effect,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PreparedEquipmentAttachment {
    pub source: ObjectRef,
    pub recipient: ObjectRef,
    pub previous: Option<ObjectRef>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AttachmentLink {
    pub source: ObjectRef,
    pub recipient: ObjectRef,
    pub timestamp: Option<u64>,
}

pub fn prepare_aura_entry(
    state: &State,
    catalog: &Catalog,
    spec: &AuraEnchant,
    source: ObjectRef,
    controller: SeatId,
    entry: AuraEntry,
) -> Result<AuraEntryProgress, Error> {
    let card = state.object(source)?;
    let admitted = catalog
        .card(&card.definition)
        .and_then(|definition| definition.aura_enchant.as_ref());
    if admitted != Some(spec) {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "Aura entry does not identify its admitted Enchant restriction",
        ));
    }
    if matches!(card.zone, Zone::Battlefield | Zone::Outside)
        || matches!(entry, AuraEntry::SpellTarget(_))
            && (card.zone != Zone::Stack || card.controller != controller)
        || !state.player(controller).is_ok_and(|player| player.in_game)
    {
        return Err(invalid_state(
            "Aura entry requires its exact source, origin and live entering controller",
        ));
    }
    let origin = card.zone;
    let read = CharacteristicRead::new(state, catalog);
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
    match entry {
        AuraEntry::SpellTarget(recipient) => {
            let legal =
                target_is_legal(
                    state,
                    catalog,
                    target_context(controller, source),
                    &spec.target_requirement(),
                    &Target::Object { object: recipient },
                )? && attachment_allowed_by_protection(&read, protection_source, recipient)?;
            Ok(if legal {
                prepared(recipient, AuraPlacement::Spell)
            } else {
                no_aura_entry(origin)
            })
        }
        AuraEntry::EffectRecipient(recipient) => {
            let legal = eligible_object(&read, &facts, controller, recipient, &spec.predicate)?;
            Ok(if legal {
                prepared(recipient, AuraPlacement::Effect)
            } else {
                no_aura_entry(origin)
            })
        }
        AuraEntry::Unspecified => {
            let mut candidates = Vec::new();
            for recipient in select_battlefield(
                state,
                catalog,
                &spec.predicate,
                MatchContext {
                    controller,
                    source: Some(source),
                },
            )? {
                if attachment_allowed_by_protection(&read, protection_source, recipient)? {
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
                }))
            }
        }
    }
}

pub fn resume_aura_entry(
    state: &State,
    catalog: &Catalog,
    spec: &AuraEnchant,
    choice: &AuraEntryChoice,
    selected: ObjectRef,
) -> Result<PreparedAuraAttachment, Error> {
    if !choice.candidates.contains(&selected) {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "Attachment recipient was not offered",
        ));
    }
    let current = prepare_aura_entry(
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
    state: &State,
    catalog: &Catalog,
    spec: &AuraEnchant,
    prepared: &PreparedAuraAttachment,
) -> Result<(), Error> {
    let entry = match prepared.placement {
        AuraPlacement::Spell => AuraEntry::SpellTarget(prepared.recipient),
        AuraPlacement::Effect => AuraEntry::EffectRecipient(prepared.recipient),
    };
    if prepare_aura_entry(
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
        return Err(unsupported(
            "Attachment to a player is outside the creature attachment profile",
        ));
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
    }))
}

/// Factual binding between a current Equipment source and its actual wearer.
///
/// Observers copy this at discovery. A later link, controller change or
/// departure is unrelated to the already committed combat occurrence.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AttachedCombatObserver {
    pub equipment: ObjectRef,
    pub controller: SeatId,
    pub wearer: ObjectRef,
    pub timestamp: u64,
}

pub(crate) fn current_equipment_observer(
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

/// Check an existing edge without retargeting. Reuse the SBA capture's
/// immutable characteristics reader and its already-read source facts.
pub(crate) fn ongoing_attachment_is_legal_in(
    characteristics: &CharacteristicRead<'_>,
    facts: &CharacteristicFacts,
) -> Result<bool, Error> {
    let state = characteristics.state();
    let Some(link) = current_object_attachment(state, facts.reference)? else {
        return Ok(false);
    };
    let Some(recipient) = characteristics.current(link.recipient)? else {
        return Ok(false);
    };
    if protected_from(
        &recipient.protection,
        Some(ProtectionSource::from_facts(facts)),
    )? {
        return Ok(false);
    }
    if has_subtype(facts, "aura") {
        let source = state.object(link.source)?;
        let spec = characteristics
            .catalog()
            .card(&source.definition)
            .and_then(|definition| definition.aura_enchant.as_ref())
            .ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidArtifact,
                    "An attached Aura has no admitted Enchant restriction",
                )
            })?;
        return Ok(aura_can_attach(facts)?
            && matches(
                &recipient,
                &spec.predicate,
                MatchContext {
                    controller: facts.controller,
                    source: Some(link.source),
                },
            ));
    }
    if has_subtype(facts, "equipment") {
        return Ok(equipment_can_attach(facts)?
            && recipient.zone == Zone::Battlefield
            && recipient.has_type(CardType::Creature));
    }
    Ok(has_subtype(facts, "fortification")
        && recipient.zone == Zone::Battlefield
        && recipient.has_type(CardType::Land))
}

pub fn prepare_equipment_attachment(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    recipient: ObjectRef,
    purpose: AttachmentPurpose,
) -> Result<Option<PreparedEquipmentAttachment>, Error> {
    let read = CharacteristicRead::new(state, catalog);
    let Some(facts) = read.current(source)? else {
        return Ok(None);
    };
    if facts.zone != Zone::Battlefield || !equipment_can_attach(&facts)? || source == recipient {
        return Ok(None);
    }
    let legal = match purpose {
        AttachmentPurpose::Equip { activator } => {
            let requirement = TargetRequirement::Object {
                predicate: creature_predicate(ControllerRelation::ContextController, false),
            };
            target_is_legal(
                state,
                catalog,
                target_context(activator, source),
                &requirement,
                &Target::Object { object: recipient },
            )? && attachment_allowed_by_protection(
                &read,
                ProtectionSource::from_facts(&facts),
                recipient,
            )?
        }
        AttachmentPurpose::Effect => eligible_object(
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
    }))
}

fn eligible_object(
    read: &CharacteristicRead<'_>,
    source: &CharacteristicFacts,
    controller: SeatId,
    recipient: ObjectRef,
    predicate: &ObjectPredicate,
) -> Result<bool, Error> {
    if source.reference == recipient
        || !read
            .state()
            .object(recipient)
            .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out && !card.face_down)
    {
        return Ok(false);
    }
    let Some(facts) = read.current(recipient)? else {
        return Ok(false);
    };
    Ok(matches(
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
    source: ProtectionSource,
    recipient: ObjectRef,
) -> Result<bool, Error> {
    let Some(facts) = read.current(recipient)? else {
        return Ok(false);
    };
    Ok(!protected_from(&facts.protection, Some(source))?)
}

fn aura_can_attach(source: &CharacteristicFacts) -> Result<bool, Error> {
    if has_subtype(source, "aura")
        && (has_subtype(source, "equipment") || has_subtype(source, "fortification"))
    {
        return Err(unsupported(
            "An Aura with multiple attachment kinds requires a separate profile",
        ));
    }
    Ok(source.has_type(CardType::Enchantment)
        && has_subtype(source, "aura")
        && !source.has_type(CardType::Creature)
        && !source.has_type(CardType::Battle))
}

fn equipment_can_attach(source: &CharacteristicFacts) -> Result<bool, Error> {
    if has_subtype(source, "equipment")
        && (has_subtype(source, "aura") || has_subtype(source, "fortification"))
    {
        return Err(unsupported(
            "Equipment with multiple attachment kinds requires a separate profile",
        ));
    }
    // Reconfigure is outside this profile. An ordinary creature Equipment
    // cannot change or retain an equipped creature while it is a creature.
    Ok(source.has_type(CardType::Artifact)
        && has_subtype(source, "equipment")
        && !source.has_type(CardType::Creature)
        && !source.has_type(CardType::Battle))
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
