//! Mandatory public disclosure of one committed first draw and its paired observers.

use super::{EventError, EventId, EventKind, EventsCoreHost, ExileFace, Trigger, TriggerContext, TriggerSpec};
use np_card_program::artifacts::{AbilityKind, CardDefinition, CardType, EntryRule, TriggerEvent};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::state::{ObjectRef, SeatId, State};
use crate::ext_prelude::*;

fn matches_card(definition: &CardDefinition, basic_land: bool) -> bool {
    if basic_land {
        definition.basic && definition.card_types.contains(&CardType::Land)
    } else {
        definition.card_types.contains(&CardType::Creature)
    }
}

pub fn publish(
    host: &dyn EventsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    card: ObjectRef,
    draw: EventId,
) -> Result<(), EventError> {
    if catalog.schema_version() < 6 || !matches!(super::event_at(state, draw).map(|row| &row.kind),
        Some(EventKind::CardDrawn { facts: Some(facts), .. }) if facts.ordinal == 1)
    {
        return Ok(());
    }
    let definition_id = state.object(card)?.definition.clone();
    let definition = catalog.card(&definition_id)
        .ok_or(EventError::Invalid("first drawn card lacks its definition"))?;
    let mut reveal = false;
    let mut subjects = Vec::new();
    for source in state.battlefield().filter(|source| source.controller == seat
        && !source.phased_out && !source.face_down)
    {
        let Some((owner, abilities)) = host.source_programs_for_object(state, catalog, source)?
        else { continue };
        if !abilities.iter().any(|ability| matches!(ability.kind,
            AbilityKind::Entry { rule: EntryRule::RevealFirstDraw }))
        {
            continue;
        }
        reveal = true;
        for ability in abilities {
            if matches!(&ability.kind, AbilityKind::Triggered {
                event: TriggerEvent::FirstDrawRevealed { basic_land },
            } if matches_card(definition, *basic_land))
            {
                subjects.push((TriggerSpec {
                    source: Some(source.reference()), controller: seat,
                    card: owner.id.clone(), ability: ability.id.clone(),
                }, host.damage_source_for_object(state, catalog, source.reference())?));
            }
        }
    }
    if !reveal {
        return Ok(());
    }
    if !host.historical_first_draw(state, seat, card, &definition_id, draw) {
        return Err(EventError::Invalid("first-draw reveal lost its actual hand arrival"));
    }
    let event = host.publish_hand_disclosure(state, Some(draw), EventKind::HandRevealed {
        owner: seat, contents: vec![ExileFace { object: card, definition: definition_id }],
    })?;
    host.enqueue_discoveries(state, event, subjects.into_iter()
        .map(|(spec, source)| (spec, TriggerContext::Draw { event }, source)).collect())
}

pub fn validates(
    host: &dyn EventsCoreHost,
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    basic_land: bool,
) -> bool {
    let TriggerContext::Draw { event } = trigger.context else { return false };
    if catalog.schema_version() < 6 || trigger.source.is_none() || trigger.cause != event {
        return false;
    }
    let Some(row) = super::event_at(state, event) else { return false };
    let EventKind::HandRevealed { owner, contents } = &row.kind else { return false };
    let [revealed] = contents.as_slice() else { return false };
    let Some(draw) = row.cause else { return false };
    *owner == trigger.controller
        && host.historical_first_draw(state, *owner, revealed.object, &revealed.definition, draw)
        && catalog.card(&revealed.definition).is_some_and(|definition| matches_card(definition, basic_land))
        && catalog.card(&trigger.card).is_some_and(|source| source.all_face_abilities().any(|ability|
            matches!(ability.kind, AbilityKind::Entry { rule: EntryRule::RevealFirstDraw })))
        && !super::journal(state).iter().any(|row| matches!(&row.kind,
            EventKind::TriggerDiscovered { occurrence }
                if occurrence.id.0 < trigger.id.0 && occurrence.cause == event
                    && occurrence.source == trigger.source && occurrence.ability == trigger.ability))
}
