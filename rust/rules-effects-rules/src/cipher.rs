//! CR 702.99. Terminal encoding chooses a creature without targeting.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::cipher::{EncodeRequest, EncodeMove, CopyRequest};

use super::{
    EffectProgress, PendingInstruction, completed, effect_error, invalid_state, pending_effect,
};
use np_card_program::artifacts::{CardType, InstructionPath, Operation};
use np_rules_state_data::artifacts::Catalog;
use crate::event_reads as events;
use crate::host::{ChildAuthority, ChildRequest, EffectsRulesHost};
use np_rules_state_data::events::{
    DepartureReceipt, EventId, EventKind, ZoneArrival, ZoneContinuation,
    ZoneOptions, ZoneProposal,
};
use np_rules_state_data::scheduler::{ NativeDecisionReceipt, SchedulerEvent, StackEntry, StackKind};
use np_rules_state_data::state::{ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

pub const ENCODE: &str = "encode_cipher";


fn terminal_path(catalog: &Catalog, entry: &StackEntry) -> Result<InstructionPath, Error> {
    let path = InstructionPath::flat(entry.instruction)
        .ok_or_else(|| invalid_state("Cipher lost its terminal instruction"))?;
    let body = entry
        .object
        .program
        .ability
        .as_deref()
        .and_then(|ability| catalog.ability(ability))
        .filter(|ability| {
            matches!(ability.kind, np_card_program::artifacts::AbilityKind::Spell)
                && !ability.has_mode_shape()
        })
        .map(|ability| &ability.instructions)
        .ok_or_else(|| invalid_state("Cipher requires an authored fixed spell body"))?;
    if !matches!(body.get(path.root()..), Some([Operation::EncodeCipher])) {
        return Err(invalid_state(
            "Cipher requires the spell's last instruction",
        ));
    }
    Ok(path)
}

fn active_spell(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Option<ObjectRef>, Error> {
    terminal_path(catalog, entry)?;
    if catalog.schema_version() < 6
        || entry.object.kind != StackKind::Spell
        || !entry.targets_checked
        || state.scheduler.stack.as_slice().last() != Some(entry)
    {
        return Err(invalid_state("Cipher needs the exact checked spell"));
    }
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("Cipher lost its source"))?;
    let card = state.object(source)?;
    if card.zone != Zone::Stack
        || card.definition != entry.object.program.card
        || card.controller != entry.object.controller
    {
        return Err(invalid_state(
            "Cipher resolved for a different spell occurrence",
        ));
    }
    Ok((!entry.is_copy && card.physical.is_some()).then_some(source))
}

pub trait EncodeRequestExt: Sized {
    fn prepare(
        host: &dyn EffectsRulesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<Self>, Error>;
    fn validate(
        &self,
        host: &dyn EffectsRulesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn slot(&self) -> ChoiceSlot;
    fn resume(
        self,
        host: &dyn EffectsRulesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error>;
}

impl EncodeRequestExt for EncodeRequest {
    fn prepare(
        host: &dyn EffectsRulesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<Self>, Error> {
        let Some(source) = active_spell(state, catalog, entry)? else {
            return Ok(None);
        };
        let actor = entry.object.controller;
        let mut candidates = Vec::new();
        for card in state
            .battlefield()
            .filter(|card| card.controller == actor && !card.phased_out)
        {
            if host
                .current_characteristics(state, catalog, card.reference())?
                .is_some_and(|facts| facts.has_type(CardType::Creature))
            {
                candidates.push(card.reference());
            }
        }
        candidates.sort_unstable();
        Ok((!candidates.is_empty()).then_some(Self {
            actor,
            source,
            candidates,
        }))
    }
    fn validate(
        &self,
        host: &dyn EffectsRulesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if Self::prepare(host, state, catalog, entry)?.as_ref() != Some(self) {
            return Err(invalid_state(
                "Cipher creature choice lost its actual domain",
            ));
        }
        Ok(())
    }
    fn slot(&self) -> ChoiceSlot {
        let options = self
            .candidates
            .iter()
            .map(|&object| ChoiceValue::Target {
                target: Target::Object { object },
            })
            .chain([ChoiceValue::Option {
                id: "decline".into(),
            }])
            .collect();
        ChoiceSlot {
            id: ENCODE.into(),
            min: 1,
            max: 1,
            options,
        }
    }
    fn resume(
        self,
        host: &dyn EffectsRulesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error> {
        let bad = || {
            Error::new(
                ErrorCode::InvalidSelection,
                "Choose one offered creature or decline Cipher",
            )
        };
        let [answer] = selection.choices.as_slice() else {
            return Err(bad());
        };
        if grant.actor() != self.actor || answer.slot != ENCODE {
            return Err(bad());
        }
        let encoded_host = match answer.values.as_slice() {
            [ChoiceValue::Option { id }] if id == "decline" => return Ok(completed(false)),
            [
                ChoiceValue::Target {
                    target: Target::Object { object },
                },
            ] if self.candidates.binary_search(object).is_ok() => *object,
            _ => return Err(bad()),
        };
        let path = terminal_path(catalog, entry)?;
        let grant = seal_effect_objects(host, grant, state, entry, &path, &[encoded_host])?;
        let (proposal, options) = encode_proposal(host, state, catalog, entry, encoded_host, &grant)?;
        let cause = options.cause.ok_or_else(|| invalid_state("Cipher lost its acceptance"))?;
        let demanded = vec![proposal.object];
        let demanded_object = proposal.object;
        let arrivals =
            host.commit_zone_change_with_demands(state, catalog, vec![proposal], options, demanded)?;
        let [arrival]: [ZoneArrival; 1] = arrivals
            .try_into()
            .map_err(|_| invalid_state("Cipher changed the number of committed arrivals"))?;
        if arrival.previous != demanded_object {
            return Err(invalid_state(
                "Cipher received a different spell's departure",
            ));
        }
        if arrival.destination == Zone::Exile
            && state.object(arrival.object).is_ok_and(|c| !c.face_down)
        {
            host.bind_encoded_cipher(state, encoded_host, entry.object.controller, cause, &arrival)
                .map_err(|error| effect_error(entry, error))?;
        }
        Ok(completed(true))
    }
}

fn seal_effect_objects(
    host: &dyn EffectsRulesHost,
    mut grant: NativeDecisionReceipt,
    state: &mut State,
    entry: &StackEntry,
    path: &InstructionPath,
    selected: &[ObjectRef],
) -> Result<NativeDecisionReceipt, Error> {
    let can_seal = grant.event.is_none()
        && grant.revision == state.revision()
        && grant.decision.0 == state.scheduler.next_decision
        && entry.targets_checked
        && state.scheduler.stack.last() == Some(entry)
        && path.root() == entry.instruction;
    if grant.approved_optional
        || selected.is_empty()
        || grant.private_objects.as_slice() != selected
        || !can_seal
    {
        return Err(invalid_state(
            "Private movement lost its accepted object reply",
        ));
    }
    grant.event = Some(host.emit(
        state,
        EventKind::Scheduler(SchedulerEvent::EffectObjectsAccepted {
            actor: grant.actor,
            decision: grant.decision,
            revision: grant.revision,
            stack: entry.id,
            path: path.clone(),
            objects: std::mem::take(&mut grant.private_objects),
        }),
    )?);
    Ok(grant)
}

pub fn start_encode(
    host: &dyn EffectsRulesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    let Some(request) = EncodeRequest::prepare(host, state, catalog, entry)? else {
        return Ok(completed(false));
    };
    Ok(pending_effect(
        entry,
        PendingInstruction::CipherEncode { request },
    ))
}

fn encode_proposal(
    host: &dyn EffectsRulesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    encoded_host: ObjectRef,
    grant: &NativeDecisionReceipt,
) -> Result<(ZoneProposal, ZoneOptions), Error> {
    let request = EncodeRequest::prepare(host, state, catalog, entry)?
        .filter(|request| request.actor == grant.actor() && request.candidates.contains(&encoded_host))
        .ok_or_else(|| invalid_state("Cipher chose a stale creature"))?;
    let acceptance = grant.event.ok_or_else(|| invalid_state("Cipher lacks acceptance event"))?;
    Ok((
        ZoneProposal::for_object(state, request.source, Zone::Exile, None)?,
        ZoneOptions {
            cause: Some(acceptance),
            ..Default::default()
        },
    ))
}

pub trait EncodeMoveExt: Sized {
    fn validate(
        &self,
        host: &dyn EffectsRulesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn resume(
        self,
        host: &dyn EffectsRulesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
    ) -> Result<EffectProgress, Error>;
}

impl EncodeMoveExt for EncodeMove {
    fn validate(
        &self,
        host: &dyn EffectsRulesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        let (proposal, options) = encode_proposal(host, state, catalog, entry, self.host, &self.grant)?;
        if self.continuation.proposals() != [proposal] || self.continuation.options() != &options {
            return Err(invalid_state(
                "Cipher continuation changed the encoding movement",
            ));
        }
        Ok(())
    }
    fn resume(
        self,
        host: &dyn EffectsRulesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        _selection: &Selection,
    ) -> Result<EffectProgress, Error> {
        let (proposal, options) = encode_proposal(host, state, catalog, entry, self.host, &self.grant)?;
        let demanded = vec![proposal.object];
        let demanded_object = proposal.object;
        let arrivals = host.commit_zone_change_with_demands(
            state,
            catalog,
            vec![proposal],
            options.clone(),
            demanded,
        )?;
        let [arrival]: [ZoneArrival; 1] = arrivals
            .try_into()
            .map_err(|_| invalid_state("Cipher changed the number of committed arrivals"))?;
        if arrival.previous != demanded_object {
            return Err(invalid_state(
                "Cipher received a different spell's departure",
            ));
        }
        if arrival.destination == Zone::Exile
            && state.object(arrival.object).is_ok_and(|c| !c.face_down)
        {
            let cause = options.cause.ok_or_else(|| invalid_state("Cipher lost its acceptance"))?;
            host.bind_encoded_cipher(state, self.host, entry.object.controller, cause, &arrival)
                .map_err(|error| effect_error(entry, error))?;
        }
        Ok(completed(true))
    }
}

pub fn valid_encode_departure(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    departure: &DepartureReceipt,
) -> bool {
    let Some(prior) = entry.instruction.checked_sub(1) else {
        return false;
    };
    let mut resolving = entry.clone();
    resolving.instruction = prior;
    let Ok(path) = terminal_path(catalog, &resolving) else {
        return false;
    };
    let choice = crate::event_reads::event_at(state, departure.event).and_then(|row| row.cause);
    choice
        .and_then(|id| crate::event_reads::event_at(state, id))
        .is_some_and(|row| {
            matches!(&row.kind, EventKind::Scheduler(SchedulerEvent::EffectObjectsAccepted {
            actor, stack, path: accepted, objects, ..
        }) if *actor == entry.object.controller && *stack == entry.id && *accepted == path
            && matches!(objects.as_slice(), [host] if state.recognized_incarnation(*host)))
        })
}

use np_card_program::artifacts::{AbilityDefinition, AbilityKind, CardDefinition, TriggerEvent};
use np_rules_state_data::events::{DamageTarget, EventError, Trigger, TriggerContext};
use np_rules_state_data::state::{ExileLink, ExileLinkLifetime, ObjectKind, StackId};
use np_rules_state_data::wire::{Action, Offer, OfferId};

pub use np_card_program::vocabulary::cipher::cipher_trigger;

pub fn valid_encoding(
    host: &dyn EffectsRulesHost,
    state: &State,
    catalog: &Catalog,
    link: ExileLink,
) -> bool {
    let ExileLinkLifetime::Encoded { choice } = link.lifetime else {
        return false;
    };
    if !host.valid_cipher_custody(state, link, choice) {
        return false;
    }
    let Some(EventKind::Scheduler(SchedulerEvent::EffectObjectsAccepted {
        actor,
        stack,
        path,
        ..
    })) = crate::event_reads::event_at(state, choice).map(|event| &event.kind)
    else {
        return false;
    };
    let Some(EventKind::ZoneChanged {
        from: Some(spell), ..
    }) = crate::event_reads::event_at(state, link.arrival_event).map(|event| &event.kind)
    else {
        return false;
    };
    if !path.children().is_empty() {
        return false;
    }
    crate::event_reads::journal(state)
        .iter()
        .take_while(|row| row.id < choice)
        .any(|row| {
            let EventKind::Scheduler(SchedulerEvent::StackAdded {
                stack: placed,
                controller,
                disclosure: Some(info),
            }) = &row.kind
            else {
                return false;
            };
            *placed == *stack
                && *controller == *actor
                && info.source == *spell
                && info
                    .program
                    .ability
                    .as_deref()
                    .and_then(|ability| catalog.ability(ability))
                    .is_some_and(|ability| {
                        !ability.has_mode_shape()
                            && matches!(ability.kind, AbilityKind::Spell)
                            && matches!(
                                ability.instructions.get(path.root()..),
                                Some([Operation::EncodeCipher])
                            )
                    })
        })
}

pub fn validate_trigger(
    host: &dyn EffectsRulesHost,
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
) -> Result<(), EventError> {
    let invalid =
        || EventError::Invalid("Cipher trigger lost its actual encoding or combat damage");
    let TriggerContext::Cipher { damage, link } = trigger.context else {
        return Err(invalid());
    };
    let member = state.card(link.subject.id).ok_or_else(invalid)?;
    let definition = catalog.card(&member.definition).ok_or_else(invalid)?;
    if catalog.schema_version() < 6 || damage != trigger.cause || link.arrival_event >= damage
        || trigger.source != Some(link.source) || trigger.card != definition.id
        || cipher_trigger(definition).is_none_or(|ability| ability.id != trigger.ability)
        || !valid_encoding(host, state, catalog, link)
        || !matches!(crate::event_reads::event_at(state, damage).map(|event| &event.kind),
            Some(EventKind::Damage { source, target: DamageTarget::Player(_), dealt: 1.., combat: true, .. })
                if source.object == Some(link.source) && source.controller == trigger.controller)
        || !trigger.discovery.is_some_and(|id| matches!(crate::event_reads::event_at(state, id),
            Some(np_rules_state_data::events::Event { cause: Some(cause), kind: EventKind::TriggerDiscovered { occurrence }, .. })
                if *cause == damage && occurrence == trigger))
    {
        return Err(invalid());
    }
    Ok(())
}

/// The visible program comes from the encoded card, even if its creature
/// source has a different printed identity or has already left the battlefield.
pub fn disclosed_origin(
    host: &dyn EffectsRulesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    source: ObjectRef,
) -> bool {
    let TriggerContext::Cipher { link, .. } = entry.trigger_context else {
        return false;
    };
    let Some(receipt) = entry.trigger_occurrence else {
        return false;
    };
    let Some(EventKind::TriggerDiscovered { occurrence }) = receipt
        .discovery
        .and_then(|id| crate::event_reads::event_at(state, id))
        .map(|row| &row.kind)
    else {
        return false;
    };
    entry.object.kind == StackKind::TriggeredAbility
        && !entry.is_copy
        && entry.object.source == Some(source)
        && source == link.source
        && occurrence.source == Some(source)
        && occurrence.context == entry.trigger_context
        && occurrence.id == receipt.id
        && occurrence.cause == receipt.cause
        && occurrence.discovery == receipt.discovery
        && occurrence.controller == entry.object.controller
        && occurrence.card == entry.object.program.card
        && entry.object.program.ability.as_ref() == Some(&occurrence.ability)
        && validate_trigger(host, state, catalog, occurrence).is_ok()
}

#[allow(clippy::too_many_arguments)]
pub fn valid_child(
    host: &dyn EffectsRulesHost,
    state: &State,
    catalog: &Catalog,
    announcement: EventId,
    parent: StackId,
    actor: SeatId,
    link: ExileLink,
    damage: EventId,
    transient: ObjectRef,
) -> bool {
    let Some(placed) = crate::event_reads::event_at(state, announcement) else {
        return false;
    };
    let EventKind::Scheduler(SchedulerEvent::StackAdded {
        stack,
        controller,
        disclosure: Some(info),
    }) = &placed.kind
    else {
        return false;
    };
    if *stack != parent
        || *controller != actor
        || info.source != link.source
        || placed.cause != Some(damage)
        || !valid_copy_origin(
            state,
            announcement,
            parent,
            actor,
            link.subject,
            transient,
            &info.program.card,
        )
    {
        return false;
    }
    crate::event_reads::events_after(state, damage).iter().take_while(|row| row.id < announcement).any(|row| {
        let EventKind::Scheduler(SchedulerEvent::TriggerDeclared { stack, occurrence, .. }) = &row.kind
        else { return false };
        if *stack != parent || occurrence.cause != damage { return false }
        occurrence.discovery.and_then(|id| crate::event_reads::event_at(state, id)).is_some_and(|discovery|
            matches!(&discovery.kind, EventKind::TriggerDiscovered { occurrence } if
                occurrence.context == (TriggerContext::Cipher { damage, link })
                && occurrence.controller == actor && info.program.ability.as_ref() == Some(&occurrence.ability)
                && validate_trigger(host, state, catalog, occurrence).is_ok()))
    })
}

fn valid_copy_origin(
    state: &State,
    announcement: EventId,
    parent: StackId,
    actor: SeatId,
    original: ObjectRef,
    transient: ObjectRef,
    definition: &str,
) -> bool {
    if original.id == transient.id {
        return false;
    }
    let Some(departure) = crate::event_reads::departure(state, transient) else {
        // Offer and quote projection contain a transient object in an
        // isolated clone. No history has been committed at that point.
        return state.object(transient).is_ok_and(|copy| {
            copy.zone == Zone::Exile
                && copy.owner == actor
                && copy.kind == ObjectKind::Copy
                && state.copied_token_form(transient).is_some_and(|form| {
                    form.source == original
                        && form.definition == definition
                        && form.additional_type.is_none()
                        && form.exception.is_none()
                })
        });
    };
    if departure.before.object != transient
        || departure.before.origin != Zone::Exile
        || departure.before.owner != actor
        || departure.before.physical.is_some()
        || departure.before.definition != definition
        || departure.destination != Zone::Stack
    {
        return false;
    }
    copy_creation_event(state, announcement, parent, actor, original, transient)
        .is_some_and(|creation| creation < departure.event
            && crate::event_reads::event_at(state, departure.event)
                .is_some_and(|row| row.cause == Some(creation)))
        && state.recognized_incarnation(departure.arrival)
}

pub fn copy_creation_event(
    state: &State, announcement: EventId, parent: StackId, actor: SeatId,
    original: ObjectRef, transient: ObjectRef,
) -> Option<EventId> {
    let mut proofs = crate::event_reads::events_after(state, announcement).iter().filter(|row|
        matches!(row.kind, EventKind::Scheduler(SchedulerEvent::CipherCopyMade { source, .. })
            if source == transient));
    let row = proofs.next()?;
    (proofs.next().is_none() && row.cause == Some(announcement)
        && matches!(row.kind, EventKind::Scheduler(SchedulerEvent::CipherCopyMade {
            actor: caster, encoded, parent: resolving, ..
        }) if caster == actor && encoded == original && resolving == parent)).then_some(row.id)
}

/// CR 707.12 creates the copy in the original's zone and immediately casts it.
/// Only the copy created by this accepted resolving action can take this move.
pub fn authorizes_copy_cast_move(
    host: &dyn EffectsRulesHost,
    state: &State, catalog: &Catalog, proposal: &ZoneProposal, creation: EventId,
) -> bool {
    let Some(entry) = state.scheduler.stack.as_slice().last() else { return false };
    let Some(announcement) = entry.public_announcement else { return false };
    let TriggerContext::Cipher { damage, link } = entry.trigger_context else { return false };
    let actor = entry.object.controller;
    catalog.schema_version() >= 6
        && entry.targets_checked && entry.instruction == 0
        && state.scheduler.turn.priority.is_none()
        && state.scheduler.pending.is_none() && state.scheduler.passes.is_empty()
        && proposal.origin == Zone::Exile && proposal.destination == Zone::Stack
        && proposal.owner == actor && proposal.controller == Some(actor)
        && proposal.discard_actor.is_none()
        && crate::event_reads::departure(state, proposal.object).is_none()
        && host.encoded_cipher_copy_source(state, link, damage, actor) == Some(link.subject)
        && copy_creation_event(state, announcement, entry.id, actor, link.subject, proposal.object)
            == Some(creation)
        && crate::event_reads::event_time(state, creation).is_some_and(|time| time.revision == state.revision())
        && valid_child(host, state, catalog, announcement, entry.id, actor, link, damage, proposal.object)
}


const DECLINE: &str = "decline_cipher_copy";

pub fn decline_slot() -> ChoiceSlot {
    ChoiceSlot {
        id: DECLINE.into(),
        min: 1,
        max: 1,
        options: vec![ChoiceValue::Option {
            id: "decline".into(),
        }],
    }
}

pub fn start_copy(
    host: &dyn EffectsRulesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    let TriggerContext::Cipher { damage, link } = entry.trigger_context else {
        return Err(invalid_state("Cipher copy has no combat damage context"));
    };
    let request = CopyRequest {
        actor: entry.object.controller,
        damage,
        link,
    };
    if host
        .encoded_cipher_copy_source(state, link, damage, request.actor)
        .is_none()
        || request.offer(host, state, catalog, entry)?.is_none()
    {
        return Ok(completed(false));
    }
    Ok(pending_effect(
        entry,
        PendingInstruction::CipherCopy { request },
    ))
}

pub trait CopyRequestExt: Sized {
    fn prepare(self, host: &dyn EffectsRulesHost, state: &mut State) -> Result<ChildRequest, Error>;
    fn offer(
        self,
        host: &dyn EffectsRulesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<Offer>, Error>;
    fn validate_copy(
        self,
        host: &dyn EffectsRulesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn resume_copy(
        self,
        host: &dyn EffectsRulesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: &NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error>;
}

impl CopyRequestExt for CopyRequest {
    fn prepare(self, host: &dyn EffectsRulesHost, state: &mut State) -> Result<ChildRequest, Error> {
        let original = host
            .encoded_cipher_copy_source(state, self.link, self.damage, self.actor)
            .ok_or_else(|| invalid_state("The encoded card left exile"))?;
        let source = host.create_cipher_copy(state, self.actor, original)?;
        Ok(ChildRequest {
            source,
            origin: Zone::Exile,
            limit: u32::MAX,
            authority: ChildAuthority::Cipher {
                link: self.link,
                damage: self.damage,
            },
        })
    }
    fn offer(
        self,
        host: &dyn EffectsRulesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<Offer>, Error> {
        let mut projection = state.clone();
        let request = self.prepare(host, &mut projection)?;
        let Some(offer) = host.child_cast_declare(&projection, catalog, entry, request)? else {
            return Ok(None);
        };
        let Action::Cast { ability, .. } = offer.action else {
            return Err(invalid_state("Cipher child lacks a cast action"));
        };
        Ok(Some(Offer {
            id: OfferId(1),
            action: Action::Cast {
                source: self.link.subject,
                ability,
            },
            choices: offer.choices,
        }))
    }
    fn validate_copy(
        self,
        host: &dyn EffectsRulesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if entry.trigger_context
            != (TriggerContext::Cipher {
                damage: self.damage,
                link: self.link,
            })
            || self.actor != entry.object.controller
            || self.offer(host, state, catalog, entry)?.is_none()
        {
            return Err(invalid_state(
                "Cipher copy choice lost its encoded card or payer",
            ));
        }
        Ok(())
    }
    fn resume_copy(
        self,
        host: &dyn EffectsRulesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: &NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error> {
        if grant.matches_child_action(&Action::Choose) {
            if selection.choices.len() == 1
                && selection.choices[0].slot == DECLINE
                && selection.choices[0].values
                    == [ChoiceValue::Option {
                        id: "decline".into(),
                    }]
            {
                return Ok(completed(false));
            }
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Cipher decline requires the offered decline option",
            ));
        }
        let offer = self
            .offer(host, state, catalog, entry)?
            .ok_or_else(|| invalid_state("Cipher cast no longer has a legal declaration"))?;
        if !grant.matches_child_action(&offer.action) {
            return Err(invalid_state(
                "Cipher cast differs from its offered encoded card",
            ));
        }
        let request = self.prepare(host, state)?;
        let cause = entry
            .public_announcement
            .ok_or_else(|| invalid_state("Cipher copy lacks its public trigger announcement"))?;
        events::emit_caused(
            state,
            cause,
            EventKind::Scheduler(SchedulerEvent::CipherCopyMade {
                actor: self.actor,
                encoded: self.link.subject,
                source: request.source,
                parent: entry.id,
            }),
        )?;
        host.child_cast_cast_declared(state, catalog, entry, request, selection, grant)?;
        Ok(completed(true))
    }
}

pub use np_card_program::vocabulary::cipher::valid_definition;
