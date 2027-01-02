#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub use np_rules_state_data::scheduler::miracle::{Reveal, TurnReveal};

use super::{
    NativeDecisionReceipt, PendingKind, SchedulerEvent, StackEntry, StackKind, Step,
    child_cast::{self, ChildAuthority, ChildMana, ChildRequest},
    invalid_state, stack, turn,
};
use crate::game::artifacts::{AbilityDefinition, AbilityKind, CardLayout, CastPermission, Catalog};
use crate::game::events::{
    self, EventError, EventId, EventKind, Trigger, TriggerContext, TriggerSpec,
};
use crate::game::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{
    Action, ChoiceSlot, ChoiceValue, Error, Offer, OfferId, Selection, Viewer,
};
use crate::host::{PaymentQuote, SchedulerFlowsHost, Work};
use serde::{Deserialize, Serialize};

pub const REVEAL: &str = "miracle_reveal";
pub const DECLINE: &str = "miracle_decline";


pub fn is_permission(ability: &AbilityDefinition) -> bool {
    matches!(
        ability.kind,
        AbilityKind::CastPermission {
            permission: CastPermission::Miracle { .. }
        }
    )
}

pub fn permission<'a>(
    host: &dyn SchedulerFlowsHost,
    catalog: &'a Catalog,
    id: &str,
) -> Option<&'a AbilityDefinition> {
    let card = catalog.card(id)?;
    if catalog.schema_version() != 6
        || card.layout != CardLayout::Single
        || card.secondary_face.is_some()
        || card.spell_ability().is_none_or(|spell| {
            !host.child_cast_supports_miracle_declarations(catalog, spell)
        })
    {
        return None;
    }
    let mut declarations = card
        .abilities
        .iter()
        .filter(|ability| is_permission(ability));
    let selected = declarations.next()?;
    declarations.next().is_none().then_some(selected)
}

fn boundary(state: &State, draw: EventId, reveal: Option<EventId>) -> bool {
    let Some(drawn_at) = events::event_time(state, draw) else {
        return false;
    };
    let latest = reveal.unwrap_or_else(|| events::tail(state));
    let Some(compared) = events::event_time(state, latest) else {
        return false;
    };
    let current = turn(state);
    drawn_at.turn_sequence != 0
        && drawn_at.turn_sequence == compared.turn_sequence
        && drawn_at.step == compared.step
        && drawn_at.step_occurrence == compared.step_occurrence
        && (reveal.is_some()
            || (drawn_at.turn_sequence == current.number && drawn_at.step == current.step))
        && events::events_after(state, draw)
            .iter()
            .take_while(|event| reveal.is_none_or(|last| event.id < last))
            .all(|event| {
                event.cause == Some(draw)
                    && matches!(event.kind, EventKind::TriggerDiscovered { .. })
            })
}

pub fn request(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    draw: EventId,
) -> Option<Reveal> {
    let (object, definition) = host.owner_draw_is_first_in_hand(state, actor, draw)?;
    let card = state.object(object).ok()?;
    (host.uses_native_prepayment_placement(state)
        && card.zone == Zone::Hand
        && card.owner == actor
        && !card.face_down
        && card.physical.is_some()
        && permission(host, catalog, &definition).is_some()
        && boundary(state, draw, None))
    .then_some(Reveal {
        actor,
        source: object,
        draw,
    })
}

fn option(id: &str) -> ChoiceValue {
    ChoiceValue::Option { id: id.into() }
}

fn slot(id: &str, options: &[&str]) -> ChoiceSlot {
    ChoiceSlot {
        id: id.into(),
        min: 1,
        max: 1,
        options: options.iter().map(|id| option(id)).collect(),
    }
}

pub trait RevealExt: Sized {
    fn slot(
        self,
        host: &dyn SchedulerFlowsHost,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
    ) -> Result<ChoiceSlot, Error>;
    fn respond(
        self,
        host: &dyn SchedulerFlowsHost,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        offer: &Offer,
        selection: &Selection,
    ) -> Result<(), Error>;
}

impl RevealExt for Reveal {
    fn slot(
        self,
        host: &dyn SchedulerFlowsHost,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
    ) -> Result<ChoiceSlot, Error> {
        if request(host, state, catalog, actor, self.draw) != Some(self) {
            return Err(invalid_state(
                "Miracle reveal changed its exact first drawn card",
            ));
        }
        Ok(slot(REVEAL, &["reveal", "decline"]))
    }
    fn respond(
        self,
        host: &dyn SchedulerFlowsHost,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        offer: &Offer,
        selection: &Selection,
    ) -> Result<(), Error> {
        self.slot(host, state, catalog, actor)?;
        match host.exact_option_id(selection, REVEAL)?.as_str() {
            "decline" => return Ok(()),
            "reveal" => {}
            _ => return Err(invalid_state("Invalid Miracle reveal reply")),
        }
        let definition = state.object(self.source)?.definition.clone();
        let ability = permission(host, catalog, &definition)
            .ok_or_else(|| invalid_state("Drawn card lost intrinsic Miracle"))?;
        let reveal = host.emit_caused_event(
            state,
            self.draw,
            EventKind::HandRevealed {
                owner: actor,
                contents: vec![events::ExileFace {
                    object: self.source,
                    definition: definition.clone(),
                }],
            },
        )?;
        host.enqueue_trigger_discoveries(
            state,
            reveal,
            vec![(
                TriggerSpec {
                    source: Some(self.source),
                    controller: actor,
                    card: definition,
                    ability: ability.id.clone(),
                },
                TriggerContext::None,
                None,
            )],
        )?;
        Ok(())
    }
}

pub fn revealed(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    owner: SeatId,
    source: ObjectRef,
    definition: &str,
    event: EventId,
) -> bool {
    let Some(row) = events::event_at(state, event) else {
        return false;
    };
    let Some(draw) = row.cause else { return false };
    host.historical_first_draw(state, owner, source, definition, draw)
        && boundary(state, draw, Some(event))
        && matches!(&row.kind, EventKind::HandRevealed { owner: actual, contents }
            if *actual == owner && matches!(contents.as_slice(), [exact]
                if exact.object == source && exact.definition == definition))
}

pub fn validate_trigger(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
) -> Result<(), EventError> {
    let invalid = || EventError::Invalid("Miracle trigger lacks its exact first-draw reveal");
    let source = trigger.source.ok_or_else(invalid)?;
    if permission(host, catalog, &trigger.card).is_none_or(|ability| ability.id != trigger.ability)
        || trigger.granted
        || !trigger.context.is_none()
        || trigger.source_damage.is_some()
        || !trigger.reflexive_body.is_empty()
        || trigger.reflexive_paid_x.is_some()
        || !revealed(
            host,
            state,
            trigger.controller,
            source,
            &trigger.card,
            trigger.cause,
        )
    {
        return Err(invalid());
    }
    let mut occurrences = events::events_after(state, trigger.cause)
        .iter()
        .filter(|row| {
            row.cause == Some(trigger.cause)
                && matches!(&row.kind,
            EventKind::TriggerDiscovered { occurrence } if occurrence.ability == trigger.ability
                && occurrence.source == Some(source))
        });
    if !matches!(occurrences.next(), Some(row) if Some(row.id) == trigger.discovery
        && matches!(&row.kind, EventKind::TriggerDiscovered { occurrence } if occurrence == trigger))
        || occurrences.next().is_some()
    {
        return Err(invalid());
    }
    Ok(())
}

pub fn is_entry(host: &dyn SchedulerFlowsHost, catalog: &Catalog, entry: &StackEntry) -> bool {
    entry.object.kind == StackKind::TriggeredAbility
        && permission(host, catalog, &entry.object.program.card)
            .is_some_and(|ability| Some(&ability.id) == entry.object.program.ability.as_ref())
}

pub fn disclosed_origin(
    host: &dyn SchedulerFlowsHost,
    catalog: &Catalog,
    state: &State,
    entry: &StackEntry,
    source: ObjectRef,
) -> bool {
    is_entry(host, catalog, entry)
        && entry.trigger_occurrence.is_some_and(|receipt| {
            revealed(
                host,
                state,
                entry.object.controller,
                source,
                &entry.object.program.card,
                receipt.cause,
            )
        })
}

pub fn validate_stack(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<(), Error> {
    let fail = || invalid_state("Miracle stack entry lost its exact reveal receipt");
    let receipt = entry.trigger_occurrence.ok_or_else(fail)?;
    let ability = permission(host, catalog, &entry.object.program.card).ok_or_else(fail)?;
    if !is_entry(host, catalog, entry)
        || entry.is_copy
        || !entry.object.targets.is_empty()
        || entry.instruction != 0
        || !entry.trigger_context.is_none()
        || entry.paid_cost.is_some()
        || entry.action_announcement.is_some()
        || entry.note.is_some()
        || entry.trigger_source_damage.is_some()
        || !entry.reflexive_body.is_empty()
        || entry.reflexive_paid_x.is_some()
        || entry.ward_payment.is_some()
        || !entry.triggered_modes.is_empty()
        || !entry.triggered_target_groups.is_empty()
        || !entry.triggered_damage_shares.is_empty()
        || entry.previous_effect_result.is_some()
        || entry.counter_target_snapshot.is_some()
        || entry.trigger_declaration.is_some()
        || !state.player(entry.object.controller)?.in_game
        || entry.public_announcement.is_none()
        || !entry
            .object
            .source
            .is_some_and(|source| disclosed_origin(host, catalog, state, entry, source))
    {
        return Err(fail());
    }
    let occurrence = Trigger {
        id: receipt.id,
        cause: receipt.cause,
        discovery: receipt.discovery,
        source: entry.object.source,
        controller: entry.object.controller,
        card: entry.object.program.card.clone(),
        ability: ability.id.clone(),
        context: TriggerContext::None,
        source_damage: None,
        reflexive_body: vec![],
        reflexive_paid_x: None,
        granted: false,
    };
    let Some(announcement) = entry.public_announcement else {
        return Err(invalid_state("Miracle trigger lacks public announcement"));
    };
    host.validate_trigger_receipt(state, catalog, &occurrence)
        .map_err(|_| invalid_state("Miracle trigger receipt invalid"))?;
    host.validate_public_announcement(catalog, state, entry)
}

pub fn child_price(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    announcement: EventId,
    parent: StackId,
    actor: SeatId,
    reveal: EventId,
    source: ObjectRef,
    ability: Option<&str>,
) -> Option<ChildMana> {
    let row = events::event_at(state, announcement)?;
    let EventKind::Scheduler(SchedulerEvent::StackAdded {
        stack,
        controller,
        disclosure: Some(info),
    }) = &row.kind
    else {
        return None;
    };
    let permission = permission(host, catalog, &info.program.card)?;
    if *stack != parent
        || *controller != actor
        || row.cause != Some(reveal)
        || info.source != source
        || info.program.ability.as_deref() != ability
        || ability != Some(permission.id.as_str())
        || !revealed(host, state, actor, source, &info.program.card, reveal)
    {
        return None;
    }
    let occurrence = events::events_after(state, reveal)
        .iter()
        .take_while(|event| event.id < announcement)
        .find_map(|event| match &event.kind {
            EventKind::TriggerDiscovered { occurrence }
                if event.cause == Some(reveal)
                    && occurrence.source == Some(source)
                    && occurrence.controller == actor
                    && occurrence.ability == permission.id =>
            {
                Some(occurrence)
            }
            _ => None,
        })?;
    validate_trigger(host, state, catalog, occurrence).ok()?;
    let AbilityKind::CastPermission {
        permission: CastPermission::Miracle { mana, x_units },
    } = permission.kind
    else {
        return None;
    };
    Some(ChildMana::Alternative {
        base: mana,
        x_units: u16::from(x_units),
    })
}

fn cast_request(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
) -> Result<ChildRequest, Error> {
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("Miracle lost its revealed source"))?;
    let reveal = entry
        .trigger_occurrence
        .ok_or_else(|| invalid_state("Miracle lost its trigger receipt"))?
        .cause;
    if !is_entry(host, catalog, entry)
        || !entry.targets_checked
        || entry.object.controller != actor
        || !state
            .object(source)
            .is_ok_and(|card| card.zone == Zone::Hand && card.owner == actor)
    {
        return Err(invalid_state(
            "Miracle no longer has its live revealed incarnation",
        ));
    }
    Ok(ChildRequest {
        source,
        origin: Zone::Hand,
        limit: u32::MAX,
        authority: ChildAuthority::Miracle { reveal },
    })
}

fn pending_parent(state: &State, id: StackId) -> Result<&StackEntry, Error> {
    stack(state)
        .last()
        .filter(|entry| entry.id == id)
        .ok_or_else(|| invalid_state("Miracle lost its resolving trigger"))
}

pub fn resolve(
    host: &dyn SchedulerFlowsHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Work, Error> {
    validate_stack(host, state, catalog, entry)?;
    let actor = entry.object.controller;
    if !entry.object.source.is_some_and(|source| {
        state
            .object(source)
            .is_ok_and(|card| card.zone == Zone::Hand)
    }) {
        return host.finish_resolution_flag(catalog, state, entry, true);
    }
    let mut checked = entry.clone();
    checked.targets_checked = true;
    *state
        .scheduler
        .stack
        .last_mut()
        .ok_or_else(|| invalid_state("Miracle trigger vanished"))? = checked.clone();
    let request = cast_request(host, state, catalog, &checked, actor)?;
    if child_cast::declare(host, state, catalog, &checked, request)?.is_none() {
        return host.finish_resolution_flag(catalog, state, &checked, true);
    }
    Ok(Work::Issue(
        actor,
        PendingKind::MiracleCast { parent: checked.id },
    ))
}

pub fn cast_offers(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    parent: StackId,
    actor: SeatId,
) -> Result<Vec<Offer>, Error> {
    let parent = pending_parent(state, parent)?;
    let request = cast_request(host, state, catalog, parent, actor)?;
    let child = child_cast::declare(host, state, catalog, parent, request)?
        .filter(|child| child.actor == actor)
        .ok_or_else(|| invalid_state("Miracle cast offer is unavailable"))?;
    let mut cast = child.offer;
    cast.id = OfferId(1);
    Ok(vec![
        Offer {
            id: OfferId(0),
            action: Action::Choose,
            choices: vec![slot(DECLINE, &["decline"])],
        },
        cast,
    ])
}

pub fn quote(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    parent: StackId,
    actor: SeatId,
    prefix: &Selection,
) -> Result<PaymentQuote, Error> {
    let parent = pending_parent(state, parent)?;
    let request = cast_request(host, state, catalog, parent, actor)?;
    child_cast::quote_declared(host, state, catalog, parent, request, prefix)
}

pub fn respond(
    host: &dyn SchedulerFlowsHost,
    state: &mut State,
    catalog: &Catalog,
    parent: StackId,
    offer: &Offer,
    selection: &Selection,
    grant: &NativeDecisionReceipt,
) -> Result<Work, Error> {
    let parent = pending_parent(state, parent)?.clone();
    let request = cast_request(host, state, catalog, &parent, grant.actor())?;
    match &offer.action {
        Action::Choose if host.exact_option_id(selection, DECLINE)? == "decline" => {}
        Action::Cast { source, .. } if *source == request.source => {
            child_cast::cast_declared(host, state, catalog, &parent, request, selection, grant)?;
            if !child_cast::accepted(state, &parent, grant) {
                return Err(invalid_state(
                    "Miracle cast changed its authenticated reply",
                ));
            }
        }
        _ => return Err(invalid_state("Invalid Miracle cast action")),
    }
    host.finish_resolution_flag(catalog, state, &parent, true)
}


pub trait TurnRevealExt: Sized {
    fn validate(
        self,
        host: &dyn SchedulerFlowsHost,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
    ) -> Result<(), Error>;
}

impl TurnRevealExt for TurnReveal {
    fn validate(
        self,
        host: &dyn SchedulerFlowsHost,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
    ) -> Result<(), Error> {
        self.request.slot(host, state, catalog, actor)?;
        let time = events::event_time(state, self.beginning)
            .ok_or_else(|| invalid_state("Miracle lost the draw-step boundary"))?;
        let draw_is_beginning = host.draw_reason_is_occurrence_cause(
            state,
            &Viewer::Seat(actor),
            self.request.draw,
            self.beginning,
        );
        let consumed = events::events_after(state, self.beginning)
            .iter()
            .take_while(|row| row.id < self.request.draw)
            .filter(|row| {
                row.cause == Some(self.beginning)
                    && matches!(
                        row.kind,
                        EventKind::ZoneChanged {
                            origin: Zone::Library,
                            ..
                        }
                    )
            })
            .count();
        let total = host.effective_draw_amount_before_attempts(state, catalog, actor, 1, 1)?;
        let current = turn(state);
        if self.request.actor != actor
            || current.active != actor
            || current.step != Step::Draw
            || time.turn_sequence != current.number
            || time.step_occurrence != state.scheduler.step_occurrence
            || !matches!(events::event_at(state, self.beginning).map(|row| &row.kind),
                Some(EventKind::Scheduler(SchedulerEvent::StepBegan { active, step: Step::Draw }))
                    if *active == actor)
            || !draw_is_beginning
            || usize::try_from(total)
                .ok()
                .and_then(|total| total.checked_sub(consumed))
                != Some(self.remaining as usize)
        {
            return Err(invalid_state(
                "Miracle reveal changed the scheduled draw continuation",
            ));
        }
        Ok(())
    }
}

pub fn zero_u32(amount: &u32) -> bool {
    *amount == 0
}

pub trait RevealExt2: Sized {
    fn source(self) -> ObjectRef;
}

impl RevealExt2 for Reveal {
    fn source(self) -> ObjectRef {
        self.source
    }
}

pub fn public_hand_source(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
) -> bool {
    let on_stack = stack(state).iter().any(|entry| {
        entry.object.source == Some(source) && disclosed_origin(host, catalog, state, entry, source)
    });
    on_stack || host.miracle_waiting_for(state, catalog, source)
}
