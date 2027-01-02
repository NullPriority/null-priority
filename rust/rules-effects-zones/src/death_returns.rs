#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::death_returns::{AuraReturn, AuraReturnZone};

use crate::compat::{
    admits_transformed_aura_return, completed, decode_selection_cards, effect_error,
    invalid_state, pending_effect, EffectProgress,
};
use crate::host::{
    AuraEntry, AuraEntryFailure, AuraEntryProgress, EffectsZonesHost, PreparedAuraAttachment,
    ZoneProgress,
};
use crate::reanimation;
use np_card_program::artifacts::attachment::AuraEnchant;
use np_card_program::artifacts::instruction::{
    AttachmentReturnGraveyardScope, AttachmentReturnTiming, Operation, ReanimateReturnController,
};
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::CardType;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::PendingInstruction;
use np_rules_state_data::events::departures::DepartureReceipt;
use np_rules_state_data::events::zone::{ZoneChoice, ZoneOptions, ZoneProposal};
use np_rules_state_data::events::{EventId, EventKind, TriggerContext};
use np_rules_state_data::sba::SbaEvent;
use np_rules_state_data::scheduler::{NativeDecisionReceipt, StackEntry, StackKind};
use np_rules_state_data::state::{AttachmentTarget, ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::{ChoiceSlot, Error, Selection};

pub(super) use np_card_program::vocabulary::death_returns::{
    admits_tapped_transformed_self_return, has_death_binding,
};

fn authentic_death<'a>(
    host: &dyn EffectsZonesHost,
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
    let Some(ability) = host.resolution_ability(catalog, entry)? else {
        return Err(invalid_state("death return has no authored ability"));
    };
    let observed = has_death_binding(ability, self_return);
    let discovery = occurrence
        .discovery
        .and_then(|id| host.event_at(state, id));
    let valid_discovery = discovery.is_some_and(|row| {
        row.cause == Some(event)
            && matches!(
                &row.kind,
                EventKind::TriggerDiscovered { occurrence: trigger }
                if trigger.id == occurrence.id
                    && trigger.discovery == occurrence.discovery
                    && trigger.context == entry.trigger_context
                    && trigger.cause == event
                    && trigger.source == Some(source)
                    && trigger.controller == entry.object.controller
                    && trigger.card == entry.object.program.card
                    && trigger.ability == ability.id
            )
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
    let receipt = host
        .departure(state, subject)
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

pub fn is_bound_aura_death(
    host: &dyn EffectsZonesHost,
    state: &State,
    aura: &DepartureReceipt,
    host_obj: ObjectRef,
    host_death: EventId,
) -> bool {
    aura.was_attached_to(AttachmentTarget::Object(host_obj))
        || host.events_after(state, aura.event).iter().any(|row| {
            row.cause == Some(aura.event)
                && matches!(
                    &row.kind,
                    EventKind::StateBased(SbaEvent::UnattachedAuraDeath {
                        aura: prior,
                        host_death: death,
                    }) if *prior == aura.before.object && *death == host_death
                )
        })
}

fn transformed_trigger_death<'a>(
    host: &dyn EffectsZonesHost,
    state: &'a State,
    catalog: &Catalog,
    entry: &StackEntry,
    self_return: bool,
) -> Result<(ObjectRef, &'a DepartureReceipt), Error> {
    if !entry.is_copy {
        return authentic_death(host, state, catalog, entry, self_return);
    }
    let invalid = || invalid_state("copied transform lost its exact creature death");
    let source = entry.object.source.ok_or_else(invalid)?;
    let cause = host.original_source_transform_cause(state, entry)?;
    let Some(EventKind::ZoneChanged {
        from: Some(subject),
        origin: Zone::Battlefield,
        destination: Zone::Graveyard,
        ..
    }) = host.event_at(state, cause).map(|event| &event.kind)
    else {
        return Err(invalid());
    };
    let receipt = host
        .departure(state, *subject)
        .filter(|receipt| receipt.event == cause && receipt.left_battlefield_to_graveyard())
        .filter(|receipt| {
            receipt
                .effective()
                .is_some_and(|facts| facts.has_type(CardType::Creature))
        })
        .filter(|receipt| {
            if self_return {
                *subject == source
            } else {
                receipt.had_attachment(source)
            }
        })
        .ok_or_else(invalid)?;
    Ok((source, receipt))
}

pub fn proposals(
    host: &dyn EffectsZonesHost,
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
                let ability = host
                    .resolution_ability(catalog, entry)?
                    .ok_or_else(|| {
                        invalid_state("transformed death return lost its source program")
                    })?;
                if !admits_tapped_transformed_self_return(catalog, ability) {
                    return Err(invalid_state(
                        "transformed death return changed its owned land back face",
                    ));
                }
                transformed_trigger_death(host, state, catalog, entry, true)?
            } else if entry.is_copy
                && host
                    .resolution_ability(catalog, entry)?
                    .is_some_and(|ability| admits_transformed_aura_return(catalog, ability))
            {
                transformed_trigger_death(host, state, catalog, entry, false)?
            } else {
                authentic_death(host, state, catalog, entry, *return_as_enchantment)?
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
            let (source, host_receipt) = authentic_death(host, state, catalog, entry, false)?;
            let Some(aura) = host.departure(state, source) else {
                return Ok(Vec::new());
            };
            if !aura.left_battlefield_to_graveyard()
                || !aura.before.is_physical_card()
                || !is_bound_aura_death(
                    host,
                    state,
                    aura,
                    host_receipt.before.object,
                    host_receipt.event,
                )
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

pub fn aura_sba_host_death(
    host: &dyn EffectsZonesHost,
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
    host.waiting_triggers_for_source(state, source)
        .into_iter()
        .find_map(|trigger| {
            let TriggerContext::SubscribedZone { subject, event } = trigger.context else {
                return None;
            };
            let ability = catalog.ability(&trigger.ability)?;
            if !ability.instructions.iter().any(|operation| {
                matches!(operation, Operation::ReanimateAttachmentDeparture { .. })
            }) {
                return None;
            }
            let host_dep = host.departure(state, subject)?;
            (host_dep.event == event
                && host_dep.left_battlefield_to_graveyard()
                && host_dep.had_attachment(source)
                && !host.events_after(state, event).iter().any(|row| {
                    matches!(
                        row.kind,
                        EventKind::AttachmentChanged {
                            source: attachment,
                            ..
                        } | EventKind::PlayerAttachmentChanged {
                            source: attachment,
                            ..
                        } if attachment == source
                    )
                }))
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
    ) || reanimation::is_followup_return(operation)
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

pub trait AuraReturnExt: Sized {
    fn actor(&self) -> SeatId;
    fn zone_choice(&self) -> Option<&ZoneChoice>;
    fn slot(&self, host: &dyn EffectsZonesHost) -> Result<ChoiceSlot, Error>;
    fn bind<'a>(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &'a Catalog,
        entry: &StackEntry,
        operation: &Operation,
        path: &InstructionPath,
    ) -> Result<(&'a AuraEnchant, ZoneProposal, ZoneOptions), Error>;
    fn validate(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
        path: &InstructionPath,
    ) -> Result<(), Error>;
    fn resume(
        self,
        host: &dyn EffectsZonesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        selection: &Selection,
        grant: NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error>;
}

impl AuraReturnExt for AuraReturn {
    fn actor(&self) -> SeatId {
        self.held.as_ref().map_or(self.choice.controller, |held| {
            held.continuation.choice().actor
        })
    }
    fn zone_choice(&self) -> Option<&ZoneChoice> {
        self.held.as_ref().map(|held| held.continuation.choice())
    }
    fn slot(&self, host: &dyn EffectsZonesHost) -> Result<ChoiceSlot, Error> {
        match &self.held {
            Some(held) => host.zone_choice_slot(held.continuation.choice()),
            None => Ok(host.aura_slot(&self.choice)),
        }
    }
    fn bind<'a>(
        &self,
        host: &dyn EffectsZonesHost,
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
            .map(|slot| host.bindings_current_bound_target(state, entry, slot))
            .transpose()?
            .flatten();
        let proposals = host.movement_proposals(state, catalog, entry, operation, target)?;
        let (enchant, proposal) = aura(state, catalog, &proposals)
            .ok_or_else(|| invalid_state("held Aura return lost its graveyard proposal"))?;
        let options = host.ordinary_zone_options(state, catalog, entry, operation, &proposals)?;
        let current = host.prepare_aura_entry(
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
            host.validate_zone_continuation(state, catalog, &held.continuation)
                .map_err(|error| effect_error(entry, error))?;
            host.validate_effect_objects(
                &held.approval,
                state,
                entry,
                path,
                &[held.recipient],
            )?;
            if held.continuation.proposals() != proposals || held.continuation.options() != &options
            {
                return Err(invalid_state(
                    "held Aura return changed the approved zone move",
                ));
            }
        }
        Ok((enchant, proposal, options))
    }
    fn validate(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
        path: &InstructionPath,
    ) -> Result<(), Error> {
        self.bind(host, state, catalog, entry, operation, path)
            .map(|_| ())
    }
    fn resume(
        self,
        host: &dyn EffectsZonesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        selection: &Selection,
        grant: NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error> {
        let operation = host.path_operation_at(catalog, entry, path)?;
        let (enchant, proposal, options) =
            self.bind(host, state, catalog, entry, operation, path)?;
        let (recipient, prepared, progress, approval) = match self.held {
            Some(held) => {
                let prepared =
                    host.resume_aura_entry(state, catalog, enchant, &self.choice, held.recipient)?;
                let selected = host.decode_zone_choice(held.continuation.choice(), selection)?;
                let progress = host
                    .resume_zone_change(state, catalog, held.continuation, selected)
                    .map_err(|error| effect_error(entry, error))?;
                (held.recipient, prepared, progress, Some(held.approval))
            }
            None => {
                let selected =
                    decode_selection_cards(selection, &self.choice.candidates, 1, 1)?;
                let [recipient] = selected.as_slice() else {
                    return Err(invalid_state("Aura return requires exactly one recipient"));
                };
                let prepared =
                    host.resume_aura_entry(state, catalog, enchant, &self.choice, *recipient)?;
                let progress = host
                    .prepare_zone_with_options(state, catalog, vec![proposal], options)
                    .map_err(|error| effect_error(entry, error))?;
                (*recipient, prepared, progress, None)
            }
        };
        match progress {
            ZoneProgress::Complete(draft) => host.finish_zone_change_with_attachment(
                state,
                catalog,
                entry,
                Some(path),
                ZoneProgress::Complete(draft),
                Some(&prepared),
            ),
            ZoneProgress::Awaiting(continuation) => {
                let approval = match approval {
                    Some(approval) => approval,
                    None => host.seal_effect_objects(grant, state, entry, path, &[recipient])?,
                };
                Ok(pending_effect(
                    host,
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

pub fn needs_aura_entry(
    state: &State,
    catalog: &Catalog,
    operation: &Operation,
    proposals: &[ZoneProposal],
) -> bool {
    supports_aura_entry(operation) && aura(state, catalog, proposals).is_some()
}

pub fn start_aura_entry(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    proposals: &[ZoneProposal],
) -> Result<Option<EffectProgress>, Error> {
    let Some((enchant, proposal)) = aura(state, catalog, proposals) else {
        return Ok(None);
    };
    let progress = host.prepare_aura_entry(
        state,
        catalog,
        enchant,
        proposal.object,
        proposal.controller.unwrap_or(proposal.owner),
        AuraEntry::Unspecified,
    )?;
    let result = match progress {
        AuraEntryProgress::Choose(choice) if !choice.candidates.is_empty() => pending_effect(
            host,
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
