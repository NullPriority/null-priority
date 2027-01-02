//! Select and bind the actual library top and the permanent paying its price in life.
#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardDefinition, CardFaceRef, CardType, Catalog,
};
use crate::game::effects::action_permission_rules::ActionPermissionRule;
use crate::game::events::{self, EventId, EventKind};
use crate::game::layers;
use crate::game::scheduler::{SchedulerEvent, StackEntry};
use crate::game::state::{FaceState, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode};
use crate::host::ActionsCastingHost;

pub fn provider(
    host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<Option<(ObjectRef, String)>, Error> {
    for card in state
        .battlefield()
        .filter(|card| card.controller == actor && !card.phased_out && !card.face_down)
    {
        if let Some(active) = host.active_source_abilities(state, catalog, card.reference())? {
            for program in active.programs {
                if matches!(
                    program.kind,
                    AbilityKind::ActionPermissionRule {
                        rule: ActionPermissionRule::LibraryTopLife
                    }
                ) && host.component_ability_active(
                    state,
                    catalog,
                    card.reference(),
                    &program.id,
                )? {
                    return Ok(Some((card.reference(), program.id.clone())));
                }
            }
        }
    }
    Ok(None)
}

pub fn eligible(face: CardFaceRef<'_>) -> bool {
    !face.has_type(CardType::Land)
        && face
            .spell_ability()
            .is_some_and(|spell| spell.costs.as_ref().is_none_or(|cost| cost.x_min == 0))
}

#[derive(Clone, Copy)]
pub struct Authorization {
    pub event: EventId,
    amount: u32,
}

fn invalid() -> Error {
    Error::new(
        ErrorCode::InvalidState,
        "library life cast lost its exact provider, top card or payment",
    )
}

pub fn authorize(
    host: &dyn ActionsCastingHost,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    face: FaceState,
) -> Result<Authorization, Error> {
    let card = state.object(source)?;
    if card.zone != Zone::Library
        || card.owner != actor
        || state.top_of_library(actor) != Some(source)
        || card.face_down
        || !super::uses_native_prepayment_placement(host, state)
    {
        return Err(invalid());
    }
    let printed = catalog.card(&card.definition).ok_or_else(invalid)?;
    let amount = layers::printed_mana_value_for_face(printed, face, Zone::Stack);
    let (provider, ability) = provider(host, state, catalog, actor)?.ok_or_else(invalid)?;
    if !host.can_pay_life_with_catalog(state, catalog, actor, amount)? {
        return Err(invalid());
    }
    let event = host.emit_event(
        state,
        EventKind::Scheduler(SchedulerEvent::LibraryTopLifeAuthorized {
            actor,
            provider,
            ability,
            amount,
        }),
    )?;
    Ok(Authorization { event, amount })
}

pub fn pay(
    host: &dyn ActionsCastingHost,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    authorization: Authorization,
) -> Result<(), Error> {
    if authorization.amount > 0
        && host.pay_life_with_event(
            state,
            catalog,
            actor,
            authorization.amount,
            None,
            Some(authorization.event),
        )?
        .is_none()
    {
        return Err(invalid());
    }
    Ok(())
}

pub fn validate_receipt(
    host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    printed: &CardDefinition,
    program: &AbilityDefinition,
) -> Result<bool, Error> {
    let paid = entry.paid_cost.as_ref().ok_or_else(invalid)?;
    let source = entry.object.source.ok_or_else(invalid)?;
    let actor = entry.object.controller;
    let cast = entry.action_announcement.ok_or_else(invalid)?;
    let departure = events::departure(state, paid.announced_source).ok_or_else(invalid)?;
    let movement = events::event_at(state, departure.event).ok_or_else(invalid)?;
    let authorized = movement
        .cause
        .and_then(|event| events::event_at(state, event))
        .ok_or_else(invalid)?;
    let EventKind::Scheduler(SchedulerEvent::LibraryTopLifeAuthorized {
        actor: payer,
        provider,
        ability,
        amount,
    }) = &authorized.kind
    else {
        return Ok(false);
    };
    let face = state.object(source)?.face_state();
    let provider_program = state
        .card(provider.id)
        .and_then(|card| catalog.card(&card.definition))
        .and_then(|def| {
            def.all_face_abilities()
                .find(|definition| definition.id == *ability)
        });
    let provider_present = provider.incarnation == 0
        || events::journal(state)
            .iter()
            .take_while(|row| row.id < authorized.id)
            .any(|row| {
                matches!(row.kind, EventKind::ZoneChanged {
            to: Some(actual), destination: Zone::Battlefield, ..
        } if actual == *provider)
            });
    let mut debits = events::events_after(state, movement.id)
        .iter()
        .take_while(|row| row.id < cast)
        .filter(|row| {
            row.cause == Some(authorized.id)
                && matches!(
                    row.kind,
                    EventKind::LifeChanged { .. } | EventKind::LifeLost { .. }
                )
        });
    let payment_matches = if *amount == 0 {
        debits.next().is_none()
    } else {
        debits.next().is_some_and(|event| matches!(event.kind,
            EventKind::LifeChanged { seat, delta } if seat == actor && i64::from(delta) == -i64::from(*amount)))
            && debits.next().is_none()
    };
    Ok(*payer == actor
        && paid.payer == actor
        && paid.declaration.play_permission.is_none()
        && paid.declaration.resolution_parent.is_none()
        && departure.before.owner == actor
        && departure.before.origin == Zone::Library
        && departure.destination == Zone::Stack
        && departure.arrival == source
        && departure.before.definition == printed.id
        && authorized.id < movement.id
        && movement.id < cast
        && host.event_time(state, authorized.id).is_some_and(|time| {
            host.event_time(state, movement.id) == Some(time)
                && host.event_time(state, cast) == Some(time)
        })
        && matches!(movement.kind, EventKind::ZoneChanged {
            from: None, to: Some(actual), origin: Zone::Library, destination: Zone::Stack, ..
        } if actual == source)
        && matches!(events::event_at(state, cast).map(|row| &row.kind),
            Some(EventKind::SpellCast { seat, source: actual, origin: Zone::Library, ability, spent, .. })
                if *seat == actor && *actual == source && *ability == program.id && *spent == paid.mana_spent)
        && provider_present
        && host.historical_battlefield_control(state, authorized.id, *provider, actor)
        && provider_program.is_some_and(|ability| {
            matches!(
                ability.kind,
                AbilityKind::ActionPermissionRule {
                    rule: ActionPermissionRule::LibraryTopLife
                }
            )
        })
        && eligible(catalog.face_for_ability(&program.id).ok_or_else(invalid)?)
        && *amount == layers::printed_mana_value_for_face(printed, face, Zone::Stack)
        && payment_matches)
}
