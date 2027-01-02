//! CR 702.55. The public link names the exile and battlefield incarnations.

use super::{EventError, EventId, EventKind, EventsCoreHost, Trigger, TriggerContext, TriggerSpec};
use np_card_program::artifacts::{AbilityKind, TriggerEvent};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::state::{ObjectRef, SeatId, State, Zone};

fn death_subject(state: &State, cause: EventId) -> Option<ObjectRef> {
    match &super::event_at(state, cause)?.kind {
        EventKind::ZoneChanged {
            from: Some(object),
            origin: Zone::Battlefield,
            destination: Zone::Graveyard,
            ..
        } => Some(*object),
        _ => None,
    }
}

pub fn record_link(
    state: &mut State,
    death: EventId,
    movement: &super::ZoneArrival,
    haunted: ObjectRef,
) -> Result<bool, EventError> {
    if movement.destination != Zone::Exile {
        return Ok(false);
    }
    let card = state.object(movement.object)?;
    if card.zone != Zone::Exile || card.face_down {
        return Ok(false);
    }
    let kind = EventKind::HauntLinked {
        exile: movement.object,
        haunted,
        owner: card.owner,
        card: card.definition.clone(),
        death,
    };
    if !moved_from_death(state, death, movement.event, movement.object) {
        return Err(EventError::Invalid(
            "haunt exile does not follow its source death arrival",
        ));
    }
    super::emit_caused(state, movement.event, kind)?;
    Ok(true)
}

fn moved_from_death(state: &State, death: EventId, movement: EventId, exile: ObjectRef) -> bool {
    if death >= movement {
        return false;
    }
    let Some(EventKind::ZoneChanged {
        from: Some(grave),
        origin: Zone::Graveyard,
        destination: Zone::Exile,
        to: Some(arrival),
        ..
    }) = super::event_at(state, movement).map(|event| &event.kind)
    else {
        return false;
    };
    *arrival == exile
        && matches!(super::event_at(state, death).map(|event| &event.kind),
        Some(EventKind::ZoneChanged {
            from: Some(_), origin: Zone::Battlefield, destination: Zone::Graveyard,
            to: Some(death_arrival), ..
        }) if death_arrival == grave)
}

struct Link<'a> {
    exile: ObjectRef,
    owner: SeatId,
    card: &'a str,
}

fn links_at_death<'a>(
    host: &'a dyn EventsCoreHost,
    state: &'a State,
    death: EventId,
    subject: ObjectRef,
) -> impl Iterator<Item = Link<'a>> {
    let journal = super::journal(state);
    journal.iter().take_while(move |event| event.id < death).filter_map(move |event| {
        let EventKind::HauntLinked { exile, haunted, owner, card, death: source_death } = &event.kind else {
            return None;
        };
        if *haunted != subject {
            return None;
        }
        let movement = event.cause.and_then(|id| super::event_at(state, id))?;
        if movement.id >= event.id || !moved_from_death(state, *source_death, movement.id, *exile) {
            return None;
        }
        // Exile-to-private moves have no public object references. Their internal
        // departure receipt still proves the exact lost exile incarnation.
        let left = host.departure(state, *exile).is_some_and(|departure| {
            departure.before.origin == Zone::Exile
                && event.id < departure.event && departure.event < death
        }) || journal.iter().take_while(|row| row.id < death).any(|row| {
            row.id > event.id && matches!(&row.kind, EventKind::ZoneChanged {
                from, origin: Zone::Exile, to, ..
            } if *from == Some(*exile) || from.is_none() && to.is_some_and(|arrival| {
                arrival.id == exile.id && exile.incarnation.checked_add(1) == Some(arrival.incarnation)
            }))
        });
        (!left).then_some(Link { exile: *exile, owner: *owner, card })
    })
}

pub fn discover(
    host: &dyn EventsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    events: &[EventId],
) -> Result<(), EventError> {
    if catalog.schema_version() < 6 {
        return Ok(());
    }
    for &event in events {
        let Some(subject) = death_subject(state, event) else {
            continue;
        };
        let mut pending = Vec::new();
        for link in links_at_death(host, state, event, subject) {
            if !state.player(link.owner)?.in_game {
                continue;
            }
            let definition = catalog.card(link.card).ok_or(EventError::Invalid(
                "haunt link lost its exiled card definition",
            ))?;
            let Some(ability) = definition.abilities.iter().find(|ability| {
                matches!(
                    ability.kind,
                    AbilityKind::Triggered {
                        event: TriggerEvent::HauntedPermanentDied
                    }
                )
            }) else {
                // A card that copied a creature with haunt can leave a link without
                // having a printed death trigger of its own once it is in exile.
                continue;
            };
            pending.push((
                TriggerSpec {
                    source: Some(link.exile),
                    controller: link.owner,
                    card: definition.id.clone(),
                    ability: ability.id.clone(),
                },
                TriggerContext::SubscribedZone { subject, event },
                None,
            ));
        }
        host.enqueue_discoveries(state, event, pending)?;
    }
    Ok(())
}

pub fn validates(host: &dyn EventsCoreHost, state: &State, trigger: &Trigger) -> bool {
    let TriggerContext::SubscribedZone { subject, event } = trigger.context else {
        return false;
    };
    event == trigger.cause
        && death_subject(state, event) == Some(subject)
        && links_at_death(host, state, event, subject).any(|link| {
            trigger.source == Some(link.exile)
                && trigger.controller == link.owner
                && trigger.card == link.card
        })
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires np-rules-native full fixture + zone change execution"]
    fn haunt_receipt_binds_exiled_owner_and_original_host_across_replay() {}

    #[test]
    #[ignore = "requires np-rules-native full fixture + zone change execution"]
    fn haunt_ignores_reincarnated_creature_and_nonexile_movement() {}
}
