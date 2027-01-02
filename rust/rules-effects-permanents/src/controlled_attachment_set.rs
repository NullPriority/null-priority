//! Choose an ordered subset of controlled attachments for a single announced target.

pub use np_rules_state_data::effects::controlled_attachment_set::ControlledAttachmentChoice;
use std::collections::BTreeMap;
use super::{EffectProgress, completed, invalid_state};
use crate::artifacts::{Catalog, TargetRequirement};
use crate::events::{EventId, EventKind};
use crate::host::{EffectsPermanentsHost, PreparedControlledAttachment, TargetContext};
use crate::scheduler::{StackEntry, StackKind};
use crate::state::{AttachmentTarget, ObjectRef, SeatId, State};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, Selection, Target};

const SELECTION_CARDS: &str = "cards";

pub trait ControlledAttachmentChoiceExt: Sized {
    fn prepare(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, recipient: Target) -> Result<Option<Self>, Error>;
    fn actor(&self) -> SeatId;
    fn validate(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error>;
    fn slot(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<ChoiceSlot, Error>;
    fn resolve(&self, host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, selection: &Selection) -> Result<EffectProgress, Error>;
    fn current_options(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<BTreeMap<ObjectRef, PreparedControlledAttachment>, Error>;
}

impl ControlledAttachmentChoiceExt for ControlledAttachmentChoice {
    fn prepare(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, recipient: Target) -> Result<Option<Self>, Error> {
        let actor = entry.object.controller;
        let options = options(host, state, catalog, entry, actor, recipient)?;
        if options.is_empty() { return Ok(None); }
        Ok(Some(Self { actor, recipient, candidates: options.into_keys().collect() }))
    }
    fn actor(&self) -> SeatId { self.actor }
    fn validate(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error> {
        self.current_options(host, state, catalog, entry).map(|_| ())
    }
    fn slot(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<ChoiceSlot, Error> {
        self.validate(host, state, catalog, entry)?;
        let max = u16::try_from(self.candidates.len()).map_err(|_| invalid_state("controlled attachment choice exceeds its reply bound"))?;
        Ok(ChoiceSlot {
            id: SELECTION_CARDS.to_owned(), min: 0, max,
            options: self.candidates.iter().copied().map(|object| ChoiceValue::Target { target: Target::Object { object } }).collect(),
        })
    }
    fn resolve(&self, host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, selection: &Selection) -> Result<EffectProgress, Error> {
        let mut options = self.current_options(host, state, catalog, entry)?;
        let selected = host.decode_selection_cards(selection, &self.candidates, 0, self.candidates.len())?;
        let moves = selected.into_iter().map(|s| options.remove(&s).ok_or_else(|| invalid_state("invalid controlled attachment selection"))).collect::<Result<Vec<_>, _>>()?;
        let mut changed = false;
        let cause = super::cause(entry);
        for attach in moves { changed |= commit(host, state, catalog, cause, attach)?; }
        Ok(completed(changed))
    }
    fn current_options(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<BTreeMap<ObjectRef, PreparedControlledAttachment>, Error> {
        let current = options(host, state, catalog, entry, self.actor, self.recipient)?;
        if current.is_empty() || current.keys().ne(self.candidates.iter()) {
            return Err(invalid_state("controlled attachment choice lost its exact eligible cohort"));
        }
        Ok(current)
    }
}

fn options(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, actor: SeatId, recipient: Target) -> Result<BTreeMap<ObjectRef, PreparedControlledAttachment>, Error> {
    if entry.object.kind != StackKind::TriggeredAbility || entry.object.controller != actor
        || entry.object.targets.as_slice() != [recipient] || !state.player(actor).is_ok_and(|p| p.in_game)
    { return Err(invalid_state("controlled attachment choice lost its original trigger target or controller")); }
    let context = TargetContext { controller: actor, source: entry.object.source, source_stack: Some(entry.id) };
    if !host.target_is_legal(state, catalog, context, &TargetRequirement::PermanentOrPlayer, &recipient)? { return Ok(BTreeMap::new()); }
    let target = match recipient {
        Target::Object { object } => AttachmentTarget::Object(object),
        Target::Player { seat } => AttachmentTarget::Player(seat),
        Target::Stack { .. } => return Err(invalid_state("attachment recipient must be a permanent or player")),
    };
    host.prepare_controlled_attachments(state, catalog, actor, target)
}

pub fn attach_announced_pair(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<EffectProgress, Error> {
    if catalog.schema_version() < 6 || entry.object.kind != StackKind::ActivatedAbility || entry.object.targets.len() != 2 {
        return Err(invalid_state("invalid controlled attachment frame"));
    }
    let Some(source) = host.legal_bound_object(state, catalog, entry, 0)? else { return Ok(completed(false)); };
    let Some(recipient) = host.legal_bound_object(state, catalog, entry, 1)? else { return Ok(completed(false)); };
    let Some(plan) = host.prepare_controlled_attachment(state, catalog, entry.object.controller, source, AttachmentTarget::Object(recipient))? else { return Ok(completed(false)); };
    Ok(completed(commit(host, state, catalog, super::cause(entry), plan)?))
}

pub fn attach_source_aura(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<EffectProgress, Error> {
    if catalog.schema_version() < 6 || entry.object.kind != StackKind::ActivatedAbility || entry.object.targets.len() != 1 {
        return Err(invalid_state("Aura attachment requires its resolving activation"));
    }
    let Some(source) = host.live_battlefield_source(state, entry) else { return Ok(completed(false)); };
    let Some(recipient) = host.legal_bound_object(state, catalog, entry, 0)? else { return Ok(completed(false)); };
    let Some(facts) = host.current_characteristics(state, catalog, source)? else { return Ok(completed(false)); };
    if !facts.subtypes.iter().any(|s| s.eq_ignore_ascii_case("aura")) { return Ok(completed(false)); }
    let Some(plan) = host.prepare_controlled_attachment(state, catalog, facts.controller, source, AttachmentTarget::Object(recipient))? else { return Ok(completed(false)); };
    Ok(completed(commit(host, state, catalog, super::cause(entry), plan)?))
}

fn emit_attachment_event(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, cause: Option<EventId>, kind: EventKind, source: ObjectRef, target_is_player: bool) -> Result<EventId, Error> {
    let event = match cause { Some(cause) => host.emit_caused(state, cause, kind)?, None => host.emit(state, kind)? };
    host.discover_attachment_changed(state, catalog, event, source, target_is_player)?;
    Ok(event)
}

fn commit(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, cause: Option<EventId>, attach: PreparedControlledAttachment) -> Result<bool, Error> {
    if attach.previous == Some(attach.recipient) { return Ok(false); }
    match attach.recipient {
        AttachmentTarget::Object(target) => {
            host.attach_to_object_with_effect(state, attach.source, target, attach.effect)?;
            let previous = attach.previous.and_then(|t| match t { AttachmentTarget::Object(o) => Some(o), AttachmentTarget::Player(_) => None });
            emit_attachment_event(host, state, catalog, cause, EventKind::AttachmentChanged { source: attach.source, target, previous }, attach.source, false)?;
        }
        AttachmentTarget::Player(target) => {
            host.attach_to_player(state, catalog, attach.source, target)?;
            let previous = attach.previous.and_then(|t| match t { AttachmentTarget::Player(s) => Some(s), AttachmentTarget::Object(_) => None });
            emit_attachment_event(host, state, catalog, cause, EventKind::PlayerAttachmentChanged { source: attach.source, target, previous }, attach.source, true)?;
        }
    }
    Ok(true)
}
