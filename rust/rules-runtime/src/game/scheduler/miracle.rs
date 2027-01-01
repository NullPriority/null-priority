use super::{
    NativeDecisionReceipt, PendingKind, SchedulerEvent, StackEntry, StackKind, Step, Work,
    child_cast::{self, ChildAuthority, ChildMana, ChildRequest},
    choices, execution, invalid_state, placement, stack, turn,
};
use crate::game::artifacts::{AbilityDefinition, AbilityKind, CardLayout, CastPermission, Catalog};
use crate::game::events::{
    self, EventError, EventId, EventKind, Trigger, TriggerContext, TriggerSpec,
};
use crate::game::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{
    Action, ChoiceSlot, ChoiceValue, Error, Offer, OfferId, Selection, Viewer,
};
use serde::{Deserialize, Serialize};

pub(crate) const REVEAL: &str = "miracle_reveal";
pub(crate) const DECLINE: &str = "miracle_decline";

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Reveal {
    pub(crate) actor: SeatId,
    source: ObjectRef,
    pub(crate) draw: EventId,
}

pub(crate) fn is_permission(ability: &AbilityDefinition) -> bool {
    matches!(
        ability.kind,
        AbilityKind::CastPermission {
            permission: CastPermission::Miracle { .. }
        }
    )
}

pub(crate) fn permission<'a>(catalog: &'a Catalog, id: &str) -> Option<&'a AbilityDefinition> {
    let card = catalog.card(id)?;
    if catalog.schema_version() != 6
        || card.layout != CardLayout::Single
        || card.secondary_face.is_some()
        || card.spell_ability().is_none_or(|spell| {
            !crate::game::actions::child_cast::supports_miracle_declarations(spell)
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

pub(crate) fn request(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    draw: EventId,
) -> Option<Reveal> {
    let drawn = events::owner_draw_occurrence(state, &Viewer::Seat(actor), draw)?;
    let card = state.object(drawn.object).ok()?;
    (crate::game::actions::uses_native_prepayment_placement(state)
        && drawn.facts.is_some_and(|facts| facts.ordinal == 1)
        && card.zone == Zone::Hand
        && card.owner == actor
        && !card.face_down
        && card.physical.is_some()
        && permission(catalog, &drawn.definition).is_some()
        && boundary(state, draw, None))
    .then_some(Reveal {
        actor,
        source: drawn.object,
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

impl Reveal {
    pub(crate) fn slot(
        self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
    ) -> Result<ChoiceSlot, Error> {
        if request(state, catalog, actor, self.draw) != Some(self) {
            return Err(invalid_state(
                "Miracle reveal changed its exact first drawn card",
            ));
        }
        Ok(slot(REVEAL, &["reveal", "decline"]))
    }

    pub(crate) fn respond(
        self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        selection: &Selection,
    ) -> Result<(), Error> {
        self.slot(state, catalog, actor)?;
        match choices::exact_option_id(selection, REVEAL)? {
            "decline" => return Ok(()),
            "reveal" => {}
            _ => return Err(invalid_state("Invalid Miracle reveal reply")),
        }
        let definition = state.object(self.source)?.definition.clone();
        let ability = permission(catalog, &definition)
            .ok_or_else(|| invalid_state("Drawn card lost intrinsic Miracle"))?;
        let reveal = events::emit_caused(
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
        events::occurrences::enqueue_discoveries(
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

pub(crate) fn revealed(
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
    events::historical_first_draw(state, owner, source, definition, draw)
        && boundary(state, draw, Some(event))
        && matches!(&row.kind, EventKind::HandRevealed { owner: actual, contents }
            if *actual == owner && matches!(contents.as_slice(), [exact]
                if exact.object == source && exact.definition == definition))
}

pub(crate) fn validate_trigger(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
) -> Result<(), EventError> {
    let invalid = || EventError::Invalid("Miracle trigger lacks its exact first-draw reveal");
    let source = trigger.source.ok_or_else(invalid)?;
    if permission(catalog, &trigger.card).is_none_or(|ability| ability.id != trigger.ability)
        || trigger.granted
        || !trigger.context.is_none()
        || trigger.source_damage.is_some()
        || !trigger.reflexive_body.is_empty()
        || trigger.reflexive_paid_x.is_some()
        || !revealed(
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

pub(crate) fn is_entry(catalog: &Catalog, entry: &StackEntry) -> bool {
    entry.object.kind == StackKind::TriggeredAbility
        && permission(catalog, &entry.object.program.card)
            .is_some_and(|ability| Some(&ability.id) == entry.object.program.ability.as_ref())
}

pub(crate) fn disclosed_origin(
    catalog: &Catalog,
    state: &State,
    entry: &StackEntry,
    source: ObjectRef,
) -> bool {
    is_entry(catalog, entry)
        && entry.trigger_occurrence.is_some_and(|receipt| {
            revealed(
                state,
                entry.object.controller,
                source,
                &entry.object.program.card,
                receipt.cause,
            )
        })
}

pub(crate) fn validate_stack(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<(), Error> {
    let fail = || invalid_state("Miracle stack entry lost its exact reveal receipt");
    let receipt = entry.trigger_occurrence.ok_or_else(fail)?;
    let ability = permission(catalog, &entry.object.program.card).ok_or_else(fail)?;
    if !is_entry(catalog, entry)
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
            .is_some_and(|source| disclosed_origin(catalog, state, entry, source))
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
    events::validate_trigger_receipt(state, catalog, &occurrence)?;
    placement::validate_public_announcement(catalog, state, entry)
}

pub(super) fn child_price(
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
    let permission = permission(catalog, &info.program.card)?;
    if *stack != parent
        || *controller != actor
        || row.cause != Some(reveal)
        || info.source != source
        || info.program.ability.as_deref() != ability
        || ability != Some(permission.id.as_str())
        || !revealed(state, actor, source, &info.program.card, reveal)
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
    validate_trigger(state, catalog, occurrence).ok()?;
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
    if !is_entry(catalog, entry)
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

pub(super) fn resolve(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Work, Error> {
    validate_stack(state, catalog, entry)?;
    let actor = entry.object.controller;
    if !entry.object.source.is_some_and(|source| {
        state
            .object(source)
            .is_ok_and(|card| card.zone == Zone::Hand)
    }) {
        return execution::finish_resolution(catalog, state, entry, true);
    }
    let mut checked = entry.clone();
    checked.targets_checked = true;
    *state
        .scheduler
        .stack
        .last_mut()
        .ok_or_else(|| invalid_state("Miracle trigger vanished"))? = checked.clone();
    let request = cast_request(state, catalog, &checked, actor)?;
    if child_cast::declare(state, catalog, &checked, request)?.is_none() {
        return execution::finish_resolution(catalog, state, &checked, true);
    }
    Ok(Work::Issue(
        actor,
        PendingKind::MiracleCast { parent: checked.id },
    ))
}

pub(super) fn cast_offers(
    state: &State,
    catalog: &Catalog,
    parent: StackId,
    actor: SeatId,
) -> Result<Vec<Offer>, Error> {
    let parent = pending_parent(state, parent)?;
    let request = cast_request(state, catalog, parent, actor)?;
    let child = child_cast::declare(state, catalog, parent, request)?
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

pub(super) fn quote(
    state: &State,
    catalog: &Catalog,
    parent: StackId,
    actor: SeatId,
    prefix: &Selection,
) -> Result<crate::game::actions::PaymentQuote, Error> {
    let parent = pending_parent(state, parent)?;
    let request = cast_request(state, catalog, parent, actor)?;
    child_cast::quote_declared(state, catalog, parent, request, prefix)
}

pub(super) fn respond(
    state: &mut State,
    catalog: &Catalog,
    parent: StackId,
    offer: &Offer,
    selection: &Selection,
    grant: &NativeDecisionReceipt,
) -> Result<Work, Error> {
    let parent = pending_parent(state, parent)?.clone();
    let request = cast_request(state, catalog, &parent, grant.actor())?;
    match &offer.action {
        Action::Choose if choices::exact_option_id(selection, DECLINE)? == "decline" => {}
        Action::Cast { source, .. } if *source == request.source => {
            child_cast::cast_declared(state, catalog, &parent, request, selection, grant)?;
            if !child_cast::accepted(state, &parent, grant) {
                return Err(invalid_state(
                    "Miracle cast changed its authenticated reply",
                ));
            }
        }
        _ => return Err(invalid_state("Invalid Miracle cast action")),
    }
    execution::finish_resolution(catalog, state, &parent, true)
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct TurnReveal {
    pub(crate) request: Reveal,
    pub(crate) beginning: EventId,
    pub(crate) remaining: u32,
}

impl TurnReveal {
    pub(super) fn validate(
        self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
    ) -> Result<(), Error> {
        self.request.slot(state, catalog, actor)?;
        let time = events::event_time(state, self.beginning)
            .ok_or_else(|| invalid_state("Miracle lost the draw-step boundary"))?;
        let draw = events::owner_draw_occurrence(state, &Viewer::Seat(actor), self.request.draw);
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
        let total = events::effective_draw_amount_before_attempts(state, catalog, actor, 1, 1)?;
        let current = turn(state);
        if self.request.actor != actor
            || current.active != actor
            || current.step != Step::Draw
            || time.turn_sequence != current.number
            || time.step_occurrence != state.scheduler.step_occurrence
            || !matches!(events::event_at(state, self.beginning).map(|row| &row.kind),
                Some(EventKind::Scheduler(SchedulerEvent::StepBegan { active, step: Step::Draw }))
                    if *active == actor)
            || !matches!(draw.map(|row| row.reason), Some(events::DrawReason::Occurrence(Some(cause)))
                if cause == self.beginning)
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

pub(super) fn zero_u32(amount: &u32) -> bool {
    *amount == 0
}

impl Reveal {
    pub(crate) fn source(self) -> ObjectRef {
        self.source
    }
}

pub(crate) fn public_hand_source(state: &State, catalog: &Catalog, source: ObjectRef) -> bool {
    let on_stack = stack(state).iter().any(|entry| {
        entry.object.source == Some(source) && disclosed_origin(catalog, state, entry, source)
    });
    on_stack || events::miracle_waiting_for(state, catalog, source)
}
