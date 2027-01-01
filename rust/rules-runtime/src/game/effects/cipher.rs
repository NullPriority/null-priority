//! CR 702.99. Terminal encoding chooses a creature without targeting.

use super::{
    EffectProgress, PendingInstruction, completed, effect_error, invalid_state, pending_effect,
};
use crate::game::artifacts::{CardType, Catalog, InstructionPath, Operation};
use crate::game::events::{
    self, DepartureDemand, DepartureReceipt, EventId, EventKind, ZoneArrival, ZoneContinuation,
    ZoneOptions, ZoneProgress, ZoneProposal,
};
use crate::game::scheduler::{self, NativeDecisionReceipt, SchedulerEvent, StackEntry, StackKind};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

pub(crate) const ENCODE: &str = "encode_cipher";

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct EncodeRequest {
    pub(super) actor: SeatId,
    source: ObjectRef,
    candidates: Vec<ObjectRef>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct EncodeMove {
    pub(super) continuation: ZoneContinuation,
    host: ObjectRef,
    grant: NativeDecisionReceipt,
}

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
            matches!(ability.kind, crate::game::artifacts::AbilityKind::Spell)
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
        || scheduler::stack(state).last() != Some(entry)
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

impl EncodeRequest {
    fn prepare(
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<Self>, Error> {
        let Some(source) = active_spell(state, catalog, entry)? else {
            return Ok(None);
        };
        let actor = entry.object.controller;
        let read = crate::game::layers::CharacteristicRead::new(state, catalog);
        let mut candidates = Vec::new();
        for card in state
            .battlefield()
            .filter(|card| card.controller == actor && !card.phased_out)
        {
            if read
                .current(card.reference())?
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

    pub(super) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if Self::prepare(state, catalog, entry)?.as_ref() != Some(self) {
            return Err(invalid_state(
                "Cipher creature choice lost its actual domain",
            ));
        }
        Ok(())
    }

    pub(super) fn slot(&self) -> ChoiceSlot {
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

    pub(super) fn resume(
        self,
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
        let host = match answer.values.as_slice() {
            [ChoiceValue::Option { id }] if id == "decline" => return Ok(completed(false)),
            [
                ChoiceValue::Target {
                    target: Target::Object { object },
                },
            ] if self.candidates.binary_search(object).is_ok() => *object,
            _ => return Err(bad()),
        };
        let path = terminal_path(catalog, entry)?;
        let grant = grant.seal_effect_objects(state, entry, &path, &[host])?;
        let (proposal, options) = encode_proposal(state, catalog, entry, host, &grant)?;
        let progress = events::prepare_zone_with_options(state, catalog, vec![proposal], options)?;
        finish_encode(state, catalog, entry, host, grant, progress)
    }
}

pub(super) fn start_encode(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    let Some(request) = EncodeRequest::prepare(state, catalog, entry)? else {
        return Ok(completed(false));
    };
    Ok(pending_effect(
        entry,
        PendingInstruction::CipherEncode { request },
    ))
}

fn encode_proposal(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    host: ObjectRef,
    grant: &NativeDecisionReceipt,
) -> Result<(ZoneProposal, ZoneOptions), Error> {
    let request = EncodeRequest::prepare(state, catalog, entry)?
        .filter(|request| request.actor == grant.actor() && request.candidates.contains(&host))
        .ok_or_else(|| invalid_state("Cipher chose a stale creature"))?;
    let acceptance = grant.committed_effect_objects_event(
        state,
        entry,
        &terminal_path(catalog, entry)?,
        &[host],
    )?;
    Ok((
        ZoneProposal::for_object(state, request.source, Zone::Exile, None)?,
        ZoneOptions {
            cause: Some(acceptance),
            ..ZoneOptions::default()
        },
    ))
}

impl EncodeMove {
    pub(super) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        let (proposal, options) = encode_proposal(state, catalog, entry, self.host, &self.grant)?;
        if self.continuation.proposals() != [proposal] || self.continuation.options() != &options {
            return Err(invalid_state(
                "Cipher continuation changed the encoding movement",
            ));
        }
        Ok(events::validate_zone_continuation(
            state,
            catalog,
            &self.continuation,
        )?)
    }

    pub(super) fn resume(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
    ) -> Result<EffectProgress, Error> {
        let answer = scheduler::decode_zone_choice(self.continuation.choice(), selection)?;
        let progress = events::resume_zone_change(state, catalog, self.continuation, answer)?;
        finish_encode(state, catalog, entry, self.host, self.grant, progress)
    }
}

fn finish_encode(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    host: ObjectRef,
    grant: NativeDecisionReceipt,
    progress: ZoneProgress,
) -> Result<EffectProgress, Error> {
    match progress {
        ZoneProgress::Awaiting(continuation) => Ok(pending_effect(
            entry,
            PendingInstruction::CipherMove {
                request: EncodeMove {
                    continuation,
                    host,
                    grant,
                },
            },
        )),
        ZoneProgress::Complete(draft) => {
            let (proposal, options) = encode_proposal(state, catalog, entry, host, &grant)?;
            let demands = BTreeMap::from([(proposal.object, DepartureDemand::default())]);
            let [arrival]: [ZoneArrival; 1] =
                events::commit_zone_change_with_demands(state, catalog, draft, demands)?
                    .try_into()
                    .map_err(|_| {
                        invalid_state("Cipher changed the number of committed arrivals")
                    })?;
            if arrival.previous != proposal.object {
                return Err(invalid_state(
                    "Cipher received a different spell's departure",
                ));
            }
            if arrival.destination == Zone::Exile
                && state
                    .object(arrival.object)
                    .is_ok_and(|card| !card.face_down)
            {
                state
                    .bind_encoded_cipher(
                        host,
                        entry.object.controller,
                        options
                            .cause
                            .ok_or_else(|| invalid_state("Cipher lost its acceptance"))?,
                        &arrival,
                    )
                    .map_err(|error| effect_error(entry, error))?;
            }
            Ok(completed(true))
        }
    }
}

pub(super) fn valid_encode_departure(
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
    let choice = events::event_at(state, departure.event).and_then(|row| row.cause);
    choice
        .and_then(|id| events::event_at(state, id))
        .is_some_and(|row| {
            matches!(&row.kind, EventKind::Scheduler(SchedulerEvent::EffectObjectsAccepted {
            actor, stack, path: accepted, objects, ..
        }) if *actor == entry.object.controller && *stack == entry.id && *accepted == path
            && matches!(objects.as_slice(), [host] if state.recognized_incarnation(*host)))
        })
}

use crate::game::artifacts::{AbilityDefinition, AbilityKind, CardDefinition, TriggerEvent};
use crate::game::events::{DamageTarget, EventError, Trigger, TriggerContext};
use crate::game::scheduler::child_cast::{self, ChildAuthority, ChildRequest};
use crate::game::state::{ExileLink, ExileLinkLifetime, ObjectKind, StackId};
use crate::game::wire::{Action, Offer, OfferId};

pub(crate) fn cipher_trigger(definition: &CardDefinition) -> Option<&AbilityDefinition> {
    let mut triggers = definition.abilities.iter().filter(|ability| {
        matches!(
            ability.kind,
            AbilityKind::Triggered {
                event: TriggerEvent::EncodedCombatDamage
            }
        )
    });
    let ability = triggers.next()?;
    (triggers.next().is_none()
        && matches!(
            ability.instructions.as_slice(),
            [Operation::CastEncodedCopy]
        )
        && ability.targets.is_empty()
        && ability.target_groups.is_empty()
        && ability.costs.is_none()
        && !ability.has_mode_shape())
    .then_some(ability)
}

pub(crate) fn valid_encoding(state: &State, catalog: &Catalog, link: ExileLink) -> bool {
    let ExileLinkLifetime::Encoded { choice } = link.lifetime else {
        return false;
    };
    if !state.valid_cipher_custody(link, choice) {
        return false;
    }
    let Some(EventKind::Scheduler(SchedulerEvent::EffectObjectsAccepted {
        actor,
        stack,
        path,
        ..
    })) = events::event_at(state, choice).map(|event| &event.kind)
    else {
        return false;
    };
    let Some(EventKind::ZoneChanged {
        from: Some(spell), ..
    }) = events::event_at(state, link.arrival_event).map(|event| &event.kind)
    else {
        return false;
    };
    if !path.children().is_empty() {
        return false;
    }
    events::journal(state)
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

pub(crate) fn validate_trigger(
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
        || !valid_encoding(state, catalog, link)
        || !matches!(events::event_at(state, damage).map(|event| &event.kind),
            Some(EventKind::Damage { source, target: DamageTarget::Player(_), dealt: 1.., combat: true, .. })
                if source.object == Some(link.source) && source.controller == trigger.controller)
        || !trigger.discovery.is_some_and(|id| matches!(events::event_at(state, id),
            Some(events::Event { cause: Some(cause), kind: EventKind::TriggerDiscovered { occurrence }, .. })
                if *cause == damage && occurrence == trigger))
    {
        return Err(invalid());
    }
    Ok(())
}

/// The visible program comes from the encoded card, even if its creature
/// source has a different printed identity or has already left the battlefield.
pub(crate) fn disclosed_origin(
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
        .and_then(|id| events::event_at(state, id))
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
        && validate_trigger(state, catalog, occurrence).is_ok()
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn valid_child(
    state: &State,
    catalog: &Catalog,
    announcement: EventId,
    parent: StackId,
    actor: SeatId,
    link: ExileLink,
    damage: EventId,
    transient: ObjectRef,
) -> bool {
    let Some(placed) = events::event_at(state, announcement) else {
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
    events::events_after(state, damage).iter().take_while(|row| row.id < announcement).any(|row| {
        let EventKind::Scheduler(SchedulerEvent::TriggerDeclared { stack, occurrence, .. }) = &row.kind
        else { return false };
        if *stack != parent || occurrence.cause != damage { return false }
        occurrence.discovery.and_then(|id| events::event_at(state, id)).is_some_and(|discovery|
            matches!(&discovery.kind, EventKind::TriggerDiscovered { occurrence } if
                occurrence.context == (TriggerContext::Cipher { damage, link })
                && occurrence.controller == actor && info.program.ability.as_ref() == Some(&occurrence.ability)
                && validate_trigger(state, catalog, occurrence).is_ok()))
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
    let Some(departure) = events::departure(state, transient) else {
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
            && events::event_at(state, departure.event)
                .is_some_and(|row| row.cause == Some(creation)))
        && state.recognized_incarnation(departure.arrival)
}

pub(crate) fn copy_creation_event(
    state: &State, announcement: EventId, parent: StackId, actor: SeatId,
    original: ObjectRef, transient: ObjectRef,
) -> Option<EventId> {
    let mut proofs = events::events_after(state, announcement).iter().filter(|row|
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
pub(crate) fn authorizes_copy_cast_move(
    state: &State, catalog: &Catalog, proposal: &ZoneProposal, creation: EventId,
) -> bool {
    let Some(entry) = scheduler::stack(state).last() else { return false };
    let Some(announcement) = entry.public_announcement else { return false };
    let TriggerContext::Cipher { damage, link } = entry.trigger_context else { return false };
    let actor = entry.object.controller;
    catalog.schema_version() >= 6
        && crate::game::actions::uses_native_prepayment_placement(state)
        && entry.targets_checked && entry.instruction == 0
        && scheduler::turn(state).priority.is_none()
        && state.scheduler.pending.is_none() && state.scheduler.passes.is_empty()
        && proposal.origin == Zone::Exile && proposal.destination == Zone::Stack
        && proposal.owner == actor && proposal.controller == Some(actor)
        && proposal.discard_actor.is_none()
        && events::departure(state, proposal.object).is_none()
        && state.encoded_cipher_copy_source(link, damage, actor) == Some(link.subject)
        && copy_creation_event(state, announcement, entry.id, actor, link.subject, proposal.object)
            == Some(creation)
        && events::event_time(state, creation).is_some_and(|time| time.revision == state.revision())
        && valid_child(state, catalog, announcement, entry.id, actor, link, damage, proposal.object)
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct CopyRequest {
    pub(super) actor: SeatId,
    damage: EventId,
    link: ExileLink,
}

const DECLINE: &str = "decline_cipher_copy";

pub(super) fn decline_slot() -> ChoiceSlot {
    ChoiceSlot {
        id: DECLINE.into(),
        min: 1,
        max: 1,
        options: vec![ChoiceValue::Option {
            id: "decline".into(),
        }],
    }
}

pub(super) fn start_copy(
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
    if state
        .encoded_cipher_copy_source(link, damage, request.actor)
        .is_none()
        || request.offer(state, catalog, entry)?.is_none()
    {
        return Ok(completed(false));
    }
    Ok(pending_effect(
        entry,
        PendingInstruction::CipherCopy { request },
    ))
}

impl CopyRequest {
    fn prepare(self, state: &mut State) -> Result<ChildRequest, Error> {
        let original = state
            .encoded_cipher_copy_source(self.link, self.damage, self.actor)
            .ok_or_else(|| invalid_state("The encoded card left exile"))?;
        let source = state.create_cipher_copy(self.actor, original)?;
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

    pub(super) fn offer(
        self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<Offer>, Error> {
        let mut projection = state.clone();
        let request = self.prepare(&mut projection)?;
        let Some(child) = child_cast::declare(&projection, catalog, entry, request)? else {
            return Ok(None);
        };
        let Action::Cast { ability, .. } = child.offer.action else {
            return Err(invalid_state("Cipher child lacks a cast action"));
        };
        Ok(Some(Offer {
            id: OfferId(1),
            action: Action::Cast {
                source: self.link.subject,
                ability,
            },
            choices: child.offer.choices,
        }))
    }

    pub(super) fn validate_copy(
        self,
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
            || self.offer(state, catalog, entry)?.is_none()
        {
            return Err(invalid_state(
                "Cipher copy choice lost its encoded card or payer",
            ));
        }
        Ok(())
    }

    pub(super) fn quote(
        self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        prefix: &Selection,
    ) -> Result<crate::game::actions::PaymentQuote, Error> {
        let mut projection = state.clone();
        let request = self.prepare(&mut projection)?;
        child_cast::quote_declared(&projection, catalog, entry, request, prefix)
    }

    pub(super) fn resume_copy(
        self,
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
            .offer(state, catalog, entry)?
            .ok_or_else(|| invalid_state("Cipher cast no longer has a legal declaration"))?;
        if !grant.matches_child_action(&offer.action) {
            return Err(invalid_state(
                "Cipher cast differs from its offered encoded card",
            ));
        }
        let request = self.prepare(state)?;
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
        child_cast::cast_declared(state, catalog, entry, request, selection, grant)?;
        Ok(completed(true))
    }
}

pub(crate) fn valid_definition(card: &CardDefinition, version: u16) -> bool {
    let has_cipher = card.all_face_abilities().any(|ability| {
        matches!(
            ability.kind,
            AbilityKind::Triggered {
                event: TriggerEvent::EncodedCombatDamage
            }
        ) || ability
            .instructions
            .iter()
            .any(|op| matches!(op, Operation::EncodeCipher | Operation::CastEncodedCopy))
    });
    if !has_cipher {
        return true;
    }
    let valid_spell = card.spell_ability().is_some_and(|spell| {
        !spell.has_mode_shape()
            && matches!(spell.instructions.last(), Some(Operation::EncodeCipher))
            && spell
                .instructions
                .iter()
                .filter(|op| matches!(op, Operation::EncodeCipher))
                .count()
                == 1
            && crate::game::scheduler::child_cast::supports_declarations(spell)
            && !spell
                .instructions
                .iter()
                .any(|operation| matches!(operation, Operation::CastTargetedGraveyardSpell { .. }))
    });
    version >= 6
        && card.secondary_face.is_none()
        && !card.token
        && valid_spell
        && (card.has_type(CardType::Instant) || card.has_type(CardType::Sorcery))
        && cipher_trigger(card).is_some()
}
