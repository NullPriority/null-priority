//! Choose an ordered subset of controlled attachments for a single announced target.

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};

use super::{EffectProgress, completed, invalid_state};
use crate::game::{
    artifacts::{Catalog, TargetRequirement},
    attachments::{self, PreparedControlledAttachment},
    events::{self, EventKind},
    scheduler::{self, StackEntry, StackKind},
    state::{AttachmentTarget, ObjectRef, SeatId, State},
    wire::{ChoiceSlot, ChoiceValue, Error, Selection, Target},
};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct ControlledAttachmentChoice {
    actor: SeatId,
    recipient: Target,
    candidates: Vec<ObjectRef>,
}

impl ControlledAttachmentChoice {
    pub(super) fn prepare(
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        recipient: Target,
    ) -> Result<Option<Self>, Error> {
        let actor = entry.object.controller;
        let options = options(state, catalog, entry, actor, recipient)?;
        if options.is_empty() {
            return Ok(None);
        }
        let candidates = options.into_keys().collect();
        Ok(Some(Self {
            actor,
            recipient,
            candidates,
        }))
    }

    pub(super) fn actor(&self) -> SeatId {
        self.actor
    }

    pub(super) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        self.current_options(state, catalog, entry).map(|_| ())
    }

    pub(super) fn slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate(state, catalog, entry)?;
        let maximum = u16::try_from(self.candidates.len())
            .map_err(|_| invalid_state("controlled attachment choice exceeds its reply bound"))?;
        Ok(ChoiceSlot {
            id: scheduler::replies::SELECTION_CARDS.to_owned(),
            min: 0,
            max: maximum,
            options: self
                .candidates
                .iter()
                .copied()
                .map(|object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        })
    }

    pub(super) fn resolve(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
    ) -> Result<EffectProgress, Error> {
        let mut options = self.current_options(state, catalog, entry)?;
        let selected = scheduler::replies::decode_selection_cards(
            selection,
            &self.candidates,
            0,
            self.candidates.len(),
        )?;
        let moves = selected
            .into_iter()
            .map(|source| {
                options
                    .remove(&source)
                    .ok_or_else(|| invalid_state("invalid controlled attachment selection"))
            })
            .collect::<Result<Vec<_>, _>>()?;
        let mut changed = false;
        let cause = super::cause(entry);
        for attach in moves {
            changed |= commit(state, catalog, cause, attach)?;
        }
        Ok(completed(changed))
    }

    fn current_options(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<BTreeMap<ObjectRef, PreparedControlledAttachment>, Error> {
        let current = options(state, catalog, entry, self.actor, self.recipient)?;
        if current.is_empty() || current.keys().ne(self.candidates.iter()) {
            return Err(invalid_state(
                "controlled attachment choice lost its exact eligible cohort",
            ));
        }
        Ok(current)
    }
}

fn options(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    recipient: Target,
) -> Result<BTreeMap<ObjectRef, PreparedControlledAttachment>, Error> {
    if entry.object.kind != StackKind::TriggeredAbility
        || entry.object.controller != actor
        || entry.object.targets.as_slice() != [recipient]
        || !state.player(actor).is_ok_and(|player| player.in_game)
    {
        return Err(invalid_state(
            "controlled attachment choice lost its original trigger target or controller",
        ));
    }
    let context = crate::game::actions::TargetContext {
        actor,
        source: entry.object.source,
        source_stack: Some(entry.id),
    };
    if !crate::game::actions::target_is_legal(
        state,
        catalog,
        context,
        &TargetRequirement::PermanentOrPlayer,
        &recipient,
    )? {
        return Ok(BTreeMap::new());
    }
    let target = match recipient {
        Target::Object { object } => AttachmentTarget::Object(object),
        Target::Player { seat } => AttachmentTarget::Player(seat),
        Target::Stack { .. } => {
            return Err(invalid_state(
                "attachment recipient must be a permanent or player",
            ));
        }
    };
    attachments::prepare_controlled_attachments(state, catalog, actor, target)
}

pub(super) fn attach_announced_pair(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    if catalog.schema_version() < 6 || entry.object.kind != StackKind::ActivatedAbility
        || entry.object.targets.len() != 2
    {
        return Err(invalid_state("invalid controlled attachment frame"));
    }
    let Some(source) = super::bindings::legal_bound_object(state, catalog, entry, 0)? else {
        return Ok(completed(false));
    };
    let Some(recipient) = super::bindings::legal_bound_object(state, catalog, entry, 1)? else {
        return Ok(completed(false));
    };
    let Some(plan) = attachments::prepare_controlled_attachment(
        state, catalog, entry.object.controller, source, AttachmentTarget::Object(recipient),
    )? else {
        return Ok(completed(false));
    };
    Ok(completed(commit(state, catalog, super::cause(entry), plan)?))
}

pub(super) fn attach_source_aura(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    if catalog.schema_version() < 6 || entry.object.kind != StackKind::ActivatedAbility
        || entry.object.targets.len() != 1
    {
        return Err(invalid_state("Aura attachment requires its resolving activation"));
    }
    let Some(source) = super::bindings::live_battlefield_source(state, entry) else {
        return Ok(completed(false));
    };
    let Some(recipient) = super::bindings::legal_bound_object(state, catalog, entry, 0)? else {
        return Ok(completed(false));
    };
    let Some(facts) = crate::game::layers::current_characteristics(state, catalog, source)? else {
        return Ok(completed(false));
    };
    if !facts.subtypes.iter().any(|subtype| subtype.eq_ignore_ascii_case("aura")) {
        return Ok(completed(false));
    }
    let Some(plan) = attachments::prepare_controlled_attachment(
        state, catalog, facts.controller, source, AttachmentTarget::Object(recipient),
    )? else {
        return Ok(completed(false));
    };
    Ok(completed(commit(state, catalog, super::cause(entry), plan)?))
}

fn emit_attachment_event(
    state: &mut State,
    catalog: &Catalog,
    cause: Option<events::EventId>,
    kind: EventKind,
    source: ObjectRef,
    target_is_player: bool,
) -> Result<events::EventId, Error> {
    let event = match cause {
        Some(cause) => events::emit_caused(state, cause, kind)?,
        None => events::emit(state, kind)?,
    };
    events::discover_attachment_changed(state, catalog, event, source, target_is_player)?;
    Ok(event)
}

fn commit(
    state: &mut State,
    catalog: &Catalog,
    cause: Option<events::EventId>,
    attach: PreparedControlledAttachment,
) -> Result<bool, Error> {
    if attach.previous == Some(attach.recipient) {
        return Ok(false);
    }
    match attach.recipient {
        AttachmentTarget::Object(target) => {
            state.attach_to_object_with_effect(attach.source, target, attach.effect)?;
            let previous = attach.previous.and_then(|target| match target {
                AttachmentTarget::Object(object) => Some(object),
                AttachmentTarget::Player(_) => None,
            });
            emit_attachment_event(
                state,
                catalog,
                cause,
                EventKind::AttachmentChanged {
                    source: attach.source,
                    target,
                    previous,
                },
                attach.source,
                false,
            )?;
        }
        AttachmentTarget::Player(target) => {
            state.attach_to_player(catalog, attach.source, target)?;
            let previous = attach.previous.and_then(|target| match target {
                AttachmentTarget::Player(seat) => Some(seat),
                AttachmentTarget::Object(_) => None,
            });
            emit_attachment_event(
                state,
                catalog,
                cause,
                EventKind::PlayerAttachmentChanged {
                    source: attach.source,
                    target,
                    previous,
                },
                attach.source,
                true,
            )?;
        }
    }
    Ok(true)
}
