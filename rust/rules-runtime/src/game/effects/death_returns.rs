use super::{
    EffectProgress, PendingInstruction, completed, effect_error, invalid_state, pending_effect,
};
use crate::game::artifacts::instruction::{
    AttachmentReturnGraveyardScope, AttachmentReturnTiming, Operation, ReanimateReturnController,
};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::{AbilityKind, AuraEnchant, CardType, Catalog, TriggerEvent};
use crate::game::attachments::{
    AuraEntry, AuraEntryChoice, AuraEntryFailure, AuraEntryProgress, PreparedAuraAttachment,
    prepare_aura_entry, resume_aura_entry,
};
use crate::game::events::death_observers::DiesSubjectFilter;
use crate::game::events::{
    self, DepartureReceipt, EventId, EventKind, TriggerContext, ZoneContinuation, ZoneOptions,
    ZoneProgress, ZoneProposal,
};
use crate::game::scheduler::{self, NativeDecisionReceipt, StackEntry, StackKind};
use crate::game::state::{AttachmentTarget, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{ChoiceSlot, Error, Selection};
use serde::{Deserialize, Serialize};

pub(super) fn has_death_binding(ability: &crate::game::artifacts::AbilityDefinition, self_return: bool) -> bool {
    match &ability.kind {
        AbilityKind::Triggered {
            event:
                TriggerEvent::DiesObserverFiltered {
                    source: events::SourceRoster::Battlefield,
                    filter,
                    ..
                },
        } => {
            filter.require_creature
                && filter.subject
                    == if self_return {
                        DiesSubjectFilter::SelfIncarnation
                    } else {
                        DiesSubjectFilter::AttachedToSource
                    }
        }
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(subscription),
        } if self_return => {
            subscription.source == events::SourceRoster::Battlefield
                && matches!(
                    subscription.timing,
                    events::Timing::Zone {
                        transition: events::ZoneTiming::Dies,
                        subject: events::SubjectRelation::Source,
                        ..
                    }
                )
        }
        _ => false,
    }
}

fn authentic_death<'a>(
    state: &'a State,
    catalog: &Catalog,
    entry: &StackEntry,
    self_return: bool,
) -> Result<(ObjectRef, &'a DepartureReceipt), Error> {
    let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
        return Err(invalid_state("death return has no subscribed zone event"));
    };
    let occurrence = entry
        .trigger_occurrence
        .ok_or_else(|| invalid_state("death return has no trigger receipt"))?;
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("death return has no source"))?;
    let Some(ability) = super::resolution_ability(catalog, entry)? else {
        return Err(invalid_state("death return has no authored ability"));
    };
    let observed = has_death_binding(ability, self_return);
    let discovery = occurrence
        .discovery
        .and_then(|id| events::event_at(state, id));
    let valid_discovery = discovery.is_some_and(|row| {
        row.cause == Some(event)
            && matches!(&row.kind, EventKind::TriggerDiscovered { occurrence: trigger }
            if trigger.id == occurrence.id && trigger.discovery == occurrence.discovery
                && trigger.context == entry.trigger_context && trigger.cause == event
                && trigger.source == Some(source) && trigger.controller == entry.object.controller
                && trigger.card == entry.object.program.card && trigger.ability == ability.id)
    });
    if catalog.schema_version() < 6
        || entry.object.kind != StackKind::TriggeredAbility
        || occurrence.cause != event
        || !observed
        || !valid_discovery
    {
        return Err(invalid_state(
            "death return differs from the discovered death trigger",
        ));
    }
    let receipt = events::departure(state, subject)
        .filter(|receipt| receipt.event == event && receipt.left_battlefield_to_graveyard())
        .filter(|receipt| {
            receipt
                .effective()
                .is_some_and(|facts| facts.has_type(CardType::Creature))
        })
        .ok_or_else(|| invalid_state("death return lacks the exact creature departure"))?;
    if !(if self_return {
        subject == source
    } else {
        receipt.had_attachment(source)
    }) {
        return Err(invalid_state(
            "death return differs from the observed source relationship",
        ));
    }
    Ok((source, receipt))
}

pub(super) fn admits_tapped_transformed_self_return(
    catalog: &Catalog,
    ability: &crate::game::artifacts::AbilityDefinition,
) -> bool {
    catalog.schema_version() == 6 && !ability.has_mode_shape()
        && ability.targets.is_empty() && ability.target_groups.is_empty() && ability.costs.is_none()
        && has_death_binding(ability, true)
        && matches!(ability.instructions.as_slice(), [Operation::ReanimateContextCardLki {
            controller: ReanimateReturnController::ContextOwner, tapped: true,
            entry_counter: None, return_as_enchantment: false, transformed_entry: true,
        }])
        && catalog.card_for_ability(&ability.id).is_some_and(|card| {
            card.layout == crate::game::artifacts::CardLayout::Transform
                && card.has_type(CardType::Creature)
                && card.abilities.iter().any(|form| form == ability)
                && card.secondary_face.as_ref().is_some_and(|back| back.card_types == [CardType::Land])
        })
}

/// An Aura is bound to the particular host death either by its simultaneous
/// last-known attachment or by the subsequent unattached-Aura SBA receipt.
pub(super) fn is_bound_aura_death(
    state: &State, aura: &DepartureReceipt, host: ObjectRef, host_death: EventId,
) -> bool {
    aura.was_attached_to(AttachmentTarget::Object(host))
        || events::events_after(state, aura.event).iter().any(|row| {
            row.cause == Some(aura.event)
                && matches!(&row.kind, EventKind::StateBased(crate::game::sba::SbaEvent::UnattachedAuraDeath {
                    aura: prior, host_death: death,
                }) if *prior == aura.before.object && *death == host_death)
        })
}

fn transformed_trigger_death<'a>(
    state: &'a State, catalog: &Catalog, entry: &StackEntry, self_return: bool,
) -> Result<(ObjectRef, &'a DepartureReceipt), Error> {
    if !entry.is_copy {
        return authentic_death(state, catalog, entry, self_return);
    }
    let invalid = || invalid_state("copied transform lost its exact creature death");
    let source = entry.object.source.ok_or_else(invalid)?;
    let cause = scheduler::original_source_transform_cause(state, entry)?;
    let Some(EventKind::ZoneChanged {
        from: Some(subject), origin: Zone::Battlefield, destination: Zone::Graveyard, ..
    }) = events::event_at(state, cause).map(|event| &event.kind) else {
        return Err(invalid());
    };
    let receipt = events::departure(state, *subject)
        .filter(|receipt| receipt.event == cause && receipt.left_battlefield_to_graveyard())
        .filter(|receipt| receipt.effective().is_some_and(|facts| facts.has_type(CardType::Creature)))
        .filter(|receipt| if self_return { *subject == source } else { receipt.had_attachment(source) })
        .ok_or_else(invalid)?;
    Ok((source, receipt))
}

pub(super) fn proposals(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
) -> Result<Vec<ZoneProposal>, Error> {
    match operation {
        Operation::ReanimateContextCardLki {
            controller,
            return_as_enchantment,
            transformed_entry,
            ..
        } => {
            let (_, receipt) = if *transformed_entry {
                let ability = super::resolution_ability(catalog, entry)?
                    .ok_or_else(|| invalid_state("transformed death return lost its source program"))?;
                if !admits_tapped_transformed_self_return(catalog, ability) {
                    return Err(invalid_state("transformed death return changed its owned land back face"));
                }
                transformed_trigger_death(state, catalog, entry, true)?
            } else if entry.is_copy && super::resolution_ability(catalog, entry)?
                .is_some_and(|ability| super::attached_permanent::admits_transformed_aura_return(catalog, ability))
            {
                transformed_trigger_death(state, catalog, entry, false)?
            } else {
                authentic_death(state, catalog, entry, *return_as_enchantment)?
            };
            if !receipt.before.is_physical_card()
                || !state.can_return_departed_permanent(catalog, receipt.arrival, Zone::Graveyard)
            {
                return Ok(Vec::new());
            }
            let controller = match controller {
                ReanimateReturnController::ContextOwner => receipt.before.owner,
                ReanimateReturnController::Controller => entry.object.controller,
            };
            Ok(vec![
                ZoneProposal::for_object(
                    state,
                    receipt.arrival,
                    Zone::Battlefield,
                    Some(controller),
                )
                .map_err(|error| effect_error(entry, error))?,
            ])
        }
        Operation::ReanimateAttachmentDeparture {
            graveyard_scope,
            timing: AttachmentReturnTiming::Immediate,
            transformed: false,
        } => {
            let (source, host) = authentic_death(state, catalog, entry, false)?;
            let Some(aura) = events::departure(state, source) else {
                return Ok(Vec::new());
            };
            if !aura.left_battlefield_to_graveyard()
                || !aura.before.is_physical_card()
                || !is_bound_aura_death(state, aura, host.before.object, host.event)
            {
                return Ok(Vec::new());
            }
            let Ok(card) = state.object(aura.arrival) else {
                return Ok(Vec::new());
            };
            if card.zone != Zone::Graveyard
                || !state.player(card.owner).is_ok_and(|player| player.in_game)
            {
                return Ok(Vec::new());
            }
            let (destination, controller) = match graveyard_scope {
                AttachmentReturnGraveyardScope::Any => (Zone::Hand, None),
                AttachmentReturnGraveyardScope::Controller
                    if card.owner == entry.object.controller =>
                {
                    (Zone::Battlefield, Some(card.owner))
                }
                AttachmentReturnGraveyardScope::Controller => return Ok(Vec::new()),
            };
            Ok(vec![
                ZoneProposal::for_object(state, aura.arrival, destination, controller)
                    .map_err(|error| effect_error(entry, error))?,
            ])
        }
        _ => Err(invalid_state("unsupported death return operation")),
    }
}

/// Link an unattached-Aura SBA to the exact observed death while the trigger
/// is still waiting. A new attachment supersedes the original death link.
pub(crate) fn aura_sba_host_death(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
) -> Option<EventId> {
    let card = state.object(source).ok()?;
    if card.attached_to.is_some()
        || catalog
            .card(&card.definition)?
            .live_aura_enchant(card)
            .is_none()
    {
        return None;
    }
    events::waiting_triggers_for_source(state, source).into_iter().find_map(|trigger| {
        let TriggerContext::SubscribedZone { subject, event } = trigger.context else { return None };
        let ability = catalog.ability(&trigger.ability)?;
        if !ability.instructions.iter().any(|operation| matches!(operation, Operation::ReanimateAttachmentDeparture { .. })) {
            return None;
        }
        let host = events::departure(state, subject)?;
        (host.event == event && host.left_battlefield_to_graveyard() && host.had_attachment(source)
            && !events::events_after(state, event).iter().any(|row| matches!(row.kind,
                EventKind::AttachmentChanged { source: attachment, .. }
                | EventKind::PlayerAttachmentChanged { source: attachment, .. } if attachment == source)))
            .then_some(event)
    })
}

fn supports_aura_entry(operation: &Operation) -> bool {
    matches!(
        operation,
        Operation::ReanimateContextCardLki {
            return_as_enchantment: false,
            ..
        } | Operation::ReanimateAttachmentDeparture {
            transformed: false,
            ..
        }
    ) || super::reanimation::is_followup_return(operation)
}

fn aura<'a>(
    state: &State,
    catalog: &'a Catalog,
    proposals: &[ZoneProposal],
) -> Option<(&'a AuraEnchant, ZoneProposal)> {
    let [proposal] = proposals else { return None };
    if proposal.origin != Zone::Graveyard || proposal.destination != Zone::Battlefield {
        return None;
    }
    let card = state.object(proposal.object).ok()?;
    let enchant = catalog.card(&card.definition)?.live_aura_enchant(card)?;
    Some((enchant, *proposal))
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct AuraReturn {
    choice: AuraEntryChoice,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    held: Option<AuraReturnZone>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct AuraReturnZone {
    recipient: ObjectRef,
    approval: NativeDecisionReceipt,
    continuation: ZoneContinuation,
}

impl AuraReturn {
    pub(super) fn actor(&self) -> SeatId {
        self.held.as_ref().map_or(self.choice.controller, |held| {
            held.continuation.choice().actor
        })
    }

    pub(super) fn zone_choice(&self) -> Option<&events::ZoneChoice> {
        self.held.as_ref().map(|held| held.continuation.choice())
    }

    pub(super) fn slot(&self) -> Result<ChoiceSlot, Error> {
        match &self.held {
            Some(held) => scheduler::zone_choice_slot(held.continuation.choice()),
            None => Ok(super::target_reveal::aura_slot(&self.choice)),
        }
    }

    fn bind<'a>(
        &self,
        state: &State,
        catalog: &'a Catalog,
        entry: &StackEntry,
        operation: &Operation,
        path: &InstructionPath,
    ) -> Result<(&'a AuraEnchant, ZoneProposal, ZoneOptions), Error> {
        if !supports_aura_entry(operation) {
            return Err(invalid_state(
                "held Aura return has an unrelated instruction",
            ));
        }
        let target = operation
            .target_slot()
            .map(|slot| super::bindings::current_bound_target(state, entry, slot))
            .transpose()?
            .flatten();
        let proposals = super::movement_proposals(state, catalog, entry, operation, target)?;
        let (enchant, proposal) = aura(state, catalog, &proposals)
            .ok_or_else(|| invalid_state("held Aura return lost its graveyard proposal"))?;
        let options = super::ordinary_zone_options(state, catalog, entry, operation, &proposals)?;
        let current = prepare_aura_entry(
            state,
            catalog,
            enchant,
            proposal.object,
            proposal.controller.unwrap_or(proposal.owner),
            AuraEntry::Unspecified,
        )?;
        if !matches!(current, AuraEntryProgress::Choose(choice) if choice == self.choice) {
            return Err(invalid_state(
                "held Aura return changed the legal recipients",
            ));
        }
        if let Some(held) = &self.held {
            events::validate_zone_continuation(state, catalog, &held.continuation)
                .map_err(|error| effect_error(entry, error))?;
            held.approval
                .validate_effect_objects(state, entry, path, &[held.recipient])?;
            if held.continuation.proposals() != proposals || held.continuation.options() != &options
            {
                return Err(invalid_state(
                    "held Aura return changed the approved zone move",
                ));
            }
        }
        Ok((enchant, proposal, options))
    }

    pub(super) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
        path: &InstructionPath,
    ) -> Result<(), Error> {
        self.bind(state, catalog, entry, operation, path)
            .map(|_| ())
    }

    pub(super) fn resume(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        selection: &Selection,
        grant: NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error> {
        let operation = super::path::operation_at(catalog, entry, path)?;
        let (enchant, proposal, options) = self.bind(state, catalog, entry, operation, path)?;
        let (recipient, prepared, progress, approval) = match self.held {
            Some(held) => {
                let prepared =
                    resume_aura_entry(state, catalog, enchant, &self.choice, held.recipient)?;
                let selected =
                    scheduler::decode_zone_choice(held.continuation.choice(), selection)?;
                let progress =
                    events::resume_zone_change(state, catalog, held.continuation, selected)
                        .map_err(|error| effect_error(entry, error))?;
                (held.recipient, prepared, progress, Some(held.approval))
            }
            None => {
                let selected = scheduler::replies::decode_selection_cards(
                    selection,
                    &self.choice.candidates,
                    1,
                    1,
                )?;
                let [recipient] = selected.as_slice() else {
                    return Err(invalid_state("Aura return requires exactly one recipient"));
                };
                let prepared =
                    resume_aura_entry(state, catalog, enchant, &self.choice, *recipient)?;
                let progress =
                    events::prepare_zone_with_options(state, catalog, vec![proposal], options)
                        .map_err(|error| effect_error(entry, error))?;
                (*recipient, prepared, progress, None)
            }
        };
        match progress {
            ZoneProgress::Complete(draft) => super::finish_zone_change_with_attachment(
                state,
                catalog,
                entry,
                Some(path),
                ZoneProgress::Complete(draft),
                Some((enchant, prepared)),
            ),
            ZoneProgress::Awaiting(continuation) => {
                let approval = match approval {
                    Some(approval) => approval,
                    None => grant.seal_effect_objects(state, entry, path, &[recipient])?,
                };
                Ok(pending_effect(
                    entry,
                    PendingInstruction::AuraReturn {
                        request: Self {
                            choice: self.choice,
                            held: Some(AuraReturnZone {
                                recipient,
                                approval,
                                continuation,
                            }),
                        },
                    },
                ))
            }
        }
    }
}

pub(super) fn needs_aura_entry(
    state: &State,
    catalog: &Catalog,
    operation: &Operation,
    proposals: &[ZoneProposal],
) -> bool {
    supports_aura_entry(operation) && aura(state, catalog, proposals).is_some()
}

pub(super) fn start_aura_entry(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    proposals: &[ZoneProposal],
) -> Result<Option<EffectProgress>, Error> {
    let Some((enchant, proposal)) = aura(state, catalog, proposals) else {
        return Ok(None);
    };
    let progress = prepare_aura_entry(
        state,
        catalog,
        enchant,
        proposal.object,
        proposal.controller.unwrap_or(proposal.owner),
        AuraEntry::Unspecified,
    )?;
    let result = match progress {
        AuraEntryProgress::Choose(choice) if !choice.candidates.is_empty() => pending_effect(
            entry,
            PendingInstruction::AuraReturn {
                request: AuraReturn { choice, held: None },
            },
        ),
        AuraEntryProgress::NoEntry(AuraEntryFailure::RemainInOrigin) => completed(false),
        _ => {
            return Err(invalid_state(
                "noncast Aura return requires an authorized recipient choice",
            ));
        }
    };
    Ok(Some(result))
}

pub(super) type AuraAttachment<'a> = (&'a AuraEnchant, PreparedAuraAttachment);
