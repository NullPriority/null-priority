//! Battlefield grants applied at the committed spell-cast occurrence.

use crate::game::artifacts::{AbilityKind, Catalog, cast_permissions::CascadeGrant};
use crate::game::events::{self, EventError, EventId, EventKind};
use crate::game::layers::CharacteristicRead;
use crate::game::scheduler::SchedulerEvent;
use crate::game::state::{ObjectRef, SeatId, State, Zone};

type Source = (ObjectRef, String);

fn treasure_funded(state: &State, event: EventId) -> bool {
    events::final_mana_sources(state, event).is_some_and(|sources| {
        sources.iter().any(|portion| {
            portion.amounts.iter().any(|&amount| amount != 0)
                && portion.production_event.is_some_and(|production| {
                    production < event
                        && events::mana_was_produced_by_treasure(state, production, portion.source)
                            == Some(true)
                })
        })
    })
}

fn applies(state: &State, cast: EventId, ceiling: u32, rule: &CascadeGrant) -> bool {
    let Some(EventKind::SpellCast {
        seat,
        source,
        origin,
        facts: Some(facts),
        ..
    }) = events::event_at(state, cast).map(|row| &row.kind)
    else {
        return false;
    };
    match rule {
        CascadeGrant::Commander => state
            .card(source.id)
            .is_some_and(|card| card.commander.is_some()),
        CascadeGrant::Subtype { subtype } => {
            facts.all_creature_types
                || facts
                    .subtypes
                    .iter()
                    .any(|actual| actual.eq_ignore_ascii_case(subtype))
        }
        CascadeGrant::HandTypes { types } => {
            *origin == Zone::Hand && types.iter().any(|&kind| facts.has_type(kind))
        }
        CascadeGrant::ManaValue { minimum } => ceiling >= *minimum,
        CascadeGrant::ColorlessHand { minimum, .. } => {
            *origin == Zone::Hand && facts.colors.is_empty() && ceiling >= *minimum
        }
        CascadeGrant::FirstSpell
        | CascadeGrant::FirstFromExile
        | CascadeGrant::FirstTreasureFunded => {
            let qualified = |event: EventId, origin: Zone| match rule {
                CascadeGrant::FirstSpell => true,
                CascadeGrant::FirstFromExile => origin == Zone::Exile,
                CascadeGrant::FirstTreasureFunded => treasure_funded(state, event),
                _ => unreachable!(),
            };
            let Some(time) = events::event_time(state, cast) else {
                return false;
            };
            qualified(cast, *origin) && !events::journal(state).iter()
                .take_while(|row| row.id < cast)
                .any(|row| matches!(&row.kind,
                    EventKind::SpellCast { seat: actual, origin, .. } if actual == seat
                        && events::event_time(state, row.id).is_some_and(|earlier| earlier.turn_sequence == time.turn_sequence)
                        && qualified(row.id, *origin)))
        }
    }
}

pub(super) fn lock(
    state: &mut State,
    catalog: &Catalog,
    cast: EventId,
    actor: SeatId,
    ceiling: u32,
) -> Result<u16, EventError> {
    let read = CharacteristicRead::new(state, catalog);
    let mut sources: Vec<Source> = vec![];
    let mut count = 0u16;
    for card in state
        .battlefield()
        .filter(|card| card.controller == actor && !card.face_down)
    {
        let source = card.reference();
        let Some(active) = crate::game::layers::active_source_abilities(&read, source)
            .map_err(EventError::Dependency)?
        else {
            continue;
        };
        for ability in active.programs {
            let AbilityKind::CascadeGrant { rule } = &ability.kind else {
                continue;
            };
            if applies(state, cast, ceiling, rule) {
                sources.push((source, ability.id.clone()));
                count = count
                    .checked_add(rule.instances())
                    .ok_or(EventError::Invalid("too many Cascade grants"))?;
            }
        }
    }
    if !sources.is_empty() {
        sources.sort();
        events::emit_caused(
            state,
            cast,
            EventKind::Scheduler(SchedulerEvent::CascadeGrantsLocked { sources }),
        )?;
    }
    Ok(count)
}

fn source_valid_at(state: &State, cast: EventId, source: ObjectRef, actor: SeatId) -> bool {
    if !state.recognized_incarnation(source)
        || events::departure(state, source).is_some_and(|receipt| receipt.event <= cast)
        || events::cascade_grant_source_at(state, cast, source) != Some((Zone::Battlefield, actor))
    {
        return false;
    }
    if let Some(prior) = source.incarnation.checked_sub(1) {
        let Some(receipt) = events::departure(
            state,
            ObjectRef {
                incarnation: prior,
                ..source
            },
        ) else {
            return false;
        };
        if receipt.arrival != source
            || receipt.destination != Zone::Battlefield
            || receipt.event >= cast
        {
            return false;
        }
    }
    !events::journal(state)
        .iter()
        .rev()
        .filter(|row| row.id < cast)
        .find_map(|row| match &row.kind {
            EventKind::PermanentPhased { phased_in, .. } if phased_in.contains(&source) => {
                Some(false)
            }
            EventKind::PermanentPhased { phased_out, .. } if phased_out.contains(&source) => {
                Some(true)
            }
            _ => None,
        })
        .unwrap_or(false)
}

pub(super) fn count(
    state: &State,
    catalog: &Catalog,
    cast: EventId,
    actor: SeatId,
    ceiling: u32,
) -> Result<(usize, Option<EventId>), EventError> {
    let invalid = || EventError::Invalid("Cascade grants lost their exact cast-time sources");
    let mut matching = events::events_after(state, cast)
        .iter()
        .filter_map(|row| match &row.kind {
            EventKind::Scheduler(SchedulerEvent::CascadeGrantsLocked { sources })
                if row.cause == Some(cast) =>
            {
                Some((row.id, sources))
            }
            _ => None,
        });
    let Some((lock, sources)) = matching.next() else {
        return Ok((0, None));
    };
    if matching.next().is_some()
        || sources.is_empty()
        || !sources.windows(2).all(|w| w[0] < w[1])
        || events::event_time(state, lock) != events::event_time(state, cast)
    {
        return Err(invalid());
    }
    let mut instances = 0usize;
    for (object, id) in sources {
        let carrier = catalog.card_for_ability(id).ok_or_else(invalid)?;
        let AbilityKind::CascadeGrant { rule } = &catalog.ability(id).ok_or_else(invalid)?.kind
        else {
            return Err(invalid());
        };
        if !rule.validate()
            || state.retained_object_definition(object.id) != Some(carrier.id.as_str())
            || !source_valid_at(state, cast, *object, actor)
            || !applies(state, cast, ceiling, rule)
        {
            return Err(invalid());
        }
        instances = instances
            .checked_add(usize::from(rule.instances()))
            .ok_or_else(invalid)?;
    }
    Ok((instances, Some(lock)))
}
