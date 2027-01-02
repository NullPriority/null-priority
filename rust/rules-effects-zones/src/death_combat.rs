//! Read the combat status of the exact departing creature before its zone changed.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use crate::compat::{
    damage_target_from_wire, effect_error, invalid_state, uniform_damage_proposals,
};
use crate::host::{EffectsZonesHost, PreparedCanonicalEffect};
use np_card_program::artifacts::CardType;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::damage::{DamageProposal, DamageTarget};
use np_rules_state_data::events::zone::ZoneProposal;
use np_rules_state_data::events::{EventKind, TriggerContext};
use np_rules_state_data::scheduler::{StackEntry, StackKind};
use np_rules_state_data::state::{State, Zone};
use np_rules_state_data::wire::Error;

pub fn prepare(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    otherwise_damage: u32,
) -> Result<PreparedCanonicalEffect, Error> {
    let invalid = || invalid_state("death combat result lost its controlled creature departure");
    let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
        return Err(invalid());
    };
    let controller = entry.object.controller;
    if entry.object.kind != StackKind::TriggeredAbility
        || !entry.object.targets.is_empty()
        || entry.object.source == Some(subject)
        || !entry
            .trigger_occurrence
            .is_some_and(|receipt| receipt.cause == event)
    {
        return Err(invalid());
    }
    let receipt = host
        .departure(state, subject)
        .filter(|row| {
            row.event == event
                && row.left_battlefield_to_graveyard()
                && row.before.controller == controller
                && row
                    .effective()
                    .is_some_and(|facts| facts.has_type(CardType::Creature))
        })
        .ok_or_else(invalid)?;
    if receipt.attacking_before().ok_or_else(invalid)? {
        return Ok(PreparedCanonicalEffect::Draw {
            seat: controller,
            amount: 1,
        });
    }
    let source = host
        .bindings_source_facts(state, catalog, entry)?
        .ok_or_else(|| invalid_state("death combat damage lost its source"))?;
    Ok(PreparedCanonicalEffect::Damage(uniform_damage_proposals(
        source,
        state
            .live_seats()
            .filter(|seat| *seat != controller)
            .map(DamageTarget::Player),
        otherwise_damage,
    )))
}

pub(crate) use np_card_program::vocabulary::death_combat::is_reflexive_own_death_power;

pub fn own_death_damage_proposals(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<DamageProposal>, Error> {
    let invalid =
        || invalid_state("paid reflexive damage requires the original source death receipt");
    if catalog.schema_version() != 6
        || entry.object.kind != StackKind::TriggeredAbility
        || entry.reflexive_body.is_empty()
        || !host
            .resolution_ability(catalog, entry)?
            .is_some_and(is_reflexive_own_death_power)
    {
        return Err(invalid());
    }
    let source = entry.object.source.ok_or_else(invalid)?;
    let departure = host
        .departure(state, source)
        .filter(|receipt| {
            receipt.left_battlefield_to_graveyard()
                && receipt.before.controller == entry.object.controller
        })
        .ok_or_else(invalid)?;
    let mut event = entry.trigger_occurrence.ok_or_else(invalid)?.cause;
    while event != departure.event {
        let prior = host
            .event_at(state, event)
            .and_then(|row| row.cause)
            .filter(|prior| *prior < event && *prior >= departure.event)
            .ok_or_else(invalid)?;
        event = prior;
    }
    let power = departure
        .effective()
        .and_then(|facts| facts.power)
        .ok_or_else(invalid)?;
    let source = departure.damage_source().ok_or_else(invalid)?;
    let Some(target) = host.bindings_current_bound_target(state, entry, 0)? else {
        return Ok(Vec::new());
    };
    Ok(uniform_damage_proposals(
        source,
        [damage_target_from_wire(
            target,
            "reflexive death damage requires a player or object",
        )?],
        u32::try_from(power.max(0)).map_err(|_| invalid())?,
    ))
}

pub fn observed_death_return(
    host: &dyn EffectsZonesHost,
    state: &State,
    entry: &StackEntry,
) -> Result<Vec<ZoneProposal>, Error> {
    if entry.object.kind != StackKind::TriggeredAbility || !entry.object.targets.is_empty() {
        return Err(invalid_state(
            "observed death return needs its untargeted trigger",
        ));
    }
    let cause = host.original_trigger_cause(state, entry)?;
    let Some(EventKind::ZoneChanged {
        from: Some(dead),
        to: Some(arrived),
        origin: Zone::Battlefield,
        destination: Zone::Graveyard,
        ..
    }) = host.event_at(state, cause).map(|row| &row.kind)
    else {
        return Err(invalid_state(
            "observed death return lost its committed departure",
        ));
    };
    if !entry.is_copy
        && entry.trigger_context
            != (TriggerContext::SubscribedZone {
                subject: *dead,
                event: cause,
            })
    {
        return Err(invalid_state("observed death return changed its subject"));
    }
    let Some(receipt) = host.departure(state, *dead) else {
        return Err(invalid_state(
            "observed death return lost its departure receipt",
        ));
    };
    if receipt.event != cause
        || receipt.arrival != *arrived
        || !receipt.left_battlefield_to_graveyard()
    {
        return Err(invalid_state(
            "observed death return changed its graveyard arrival",
        ));
    }
    if !receipt.before.is_physical_card()
        || !state.object(*arrived).is_ok_and(|card| {
            card.zone == Zone::Graveyard
                && card.owner == receipt.before.owner
                && state.player(card.owner).is_ok_and(|seat| seat.in_game)
        })
    {
        return Ok(Vec::new());
    }
    Ok(vec![
        ZoneProposal::for_object(
            state,
            *arrived,
            Zone::Battlefield,
            Some(entry.object.controller),
        )
        .map_err(|error| effect_error(entry, error))?,
    ])
}
