//! A creature or enchantment entrant is checked once against its committed zone
//! change facts, even if it met both card types or has since left.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use super::{DelayClock, DelayCut, DelayStatus, DelayedTrigger};
use crate::event_reads;
use np_card_program::artifacts::CardType;
use np_rules_state_data::events::{EventError, EventId, EventKind};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::state::{ObjectRef, State, Zone};

fn arrival(state: &State, event: EventId) -> Option<(u64, ObjectRef, &CharacteristicFacts)> {
    let EventKind::ZoneChanged {
        origin,
        destination: Zone::Battlefield,
        to: Some(object),
        entry: Some(facts),
        ..
    } = &event_reads::event_at(state, event)?.kind
    else {
        return None;
    };
    (*origin != Zone::Battlefield
        && facts.reference == *object
        && (facts.has_type(CardType::Creature) || facts.has_type(CardType::Enchantment)))
    .then_some((
        event_reads::event_time(state, event)?.turn_sequence,
        *object,
        facts,
    ))
}

pub fn prepare_arrival_cut(
    state: &State,
    rows: &[DelayedTrigger],
    event: EventId,
) -> Result<(DelayCut, Option<ObjectRef>), EventError> {
    let Some((turn, object, facts)) = arrival(state, event) else {
        return Ok((
            DelayCut {
                rows: rows.to_vec(),
                fired: vec![],
            },
            None,
        ));
    };
    let mut cut = DelayCut {
        rows: Vec::with_capacity(rows.len()),
        fired: Vec::new(),
    };
    for row in rows {
        let mut updated = row.clone();
        if let DelayClock::SameTurnCreatureOrEnchantmentEntry {
            turn: watched,
            controller,
        } = row.clock
            && let Some(registration) = &mut updated.registration
            && registration.status == DelayStatus::Waiting
            && event > registration.created_after
            && registration.last_fired.is_none_or(|prior| event > prior)
        {
            if turn > watched || !state.player(controller)?.in_game {
                registration.status = DelayStatus::Expired { boundary: event };
            } else if turn == watched && facts.controller == controller {
                registration.last_fired = Some(event);
                cut.fired.push(updated.clone());
            }
        }
        cut.rows.push(updated);
    }
    Ok((cut, Some(object)))
}

pub fn proves_arrival_firing(
    state: &State,
    delay: &DelayedTrigger,
    event: EventId,
    referred: &[ObjectRef],
) -> bool {
    let DelayClock::SameTurnCreatureOrEnchantmentEntry { turn, controller } = delay.clock else {
        return false;
    };
    arrival(state, event).is_some_and(|(actual, object, facts)| {
        actual == turn
            && facts.controller == controller
            && referred == [object]
            && delay
                .registration
                .as_ref()
                .is_some_and(|registration| registration.anchors_boundary(event))
    })
}
