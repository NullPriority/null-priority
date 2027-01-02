//! Declared graveyard exile and its life consequence share the committed zone result.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use crate::compat::{completed, effect_error, invalid_state, EffectProgress};
use crate::host::{EffectsZonesHost, LifeBatch, LifeGainPlan};
use np_card_program::artifacts::instruction::GraveyardExileLife;
use np_card_program::artifacts::{CardId, CardType};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::departures::DepartureReceipt;
use np_rules_state_data::events::zone::{ZoneArrival, ZoneProposal};
use np_rules_state_data::events::EventId;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{State, Zone};
use np_rules_state_data::wire::Error;

pub fn selected_graveyard_exiles(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    maximum: u16,
) -> Result<Vec<ZoneProposal>, Error> {
    let count = host
        .single_declared_target_group_len(entry)?
        .filter(|count| *count == entry.object.targets.len() && *count <= usize::from(maximum))
        .ok_or_else(|| invalid_state("graveyard exile lost its declared target group"))?;
    let mut proposals = Vec::with_capacity(count);
    for slot in 0..count {
        let Some(subject) = host.bindings_legal_target_object(state, catalog, entry, slot)? else {
            continue;
        };
        let proposal = ZoneProposal::for_object(state, subject, Zone::Exile, None)
            .map_err(|error| effect_error(entry, error))?;
        if proposal.origin != Zone::Graveyard
            || proposals
                .iter()
                .any(|prior: &ZoneProposal| prior.object == subject)
        {
            return Err(invalid_state(
                "graveyard exile lost its distinct public targets",
            ));
        }
        proposals.push(proposal);
    }
    Ok(proposals)
}

fn qualifying_arrivals(
    host: &dyn EffectsZonesHost,
    state: &State,
    arrivals: &[ZoneArrival],
) -> Result<(u32, Option<EventId>), Error> {
    let mut count = 0;
    let mut cause = None;
    for arrival in arrivals.iter().filter(|arrival| {
        arrival.destination == Zone::Exile && arrival.departure.origin == Zone::Graveyard
    }) {
        let receipt = host
            .departure(state, arrival.previous)
            .filter(|receipt| receipt.event == arrival.event && receipt.arrival == arrival.object)
            .and_then(DepartureReceipt::effective)
            .ok_or_else(|| {
                invalid_state("graveyard exile life clause lost its committed departure facts")
            })?;
        if receipt.has_type(CardType::Creature) {
            count += 1;
            cause.get_or_insert(arrival.event);
        }
    }
    Ok((count, cause))
}

pub fn life_after_graveyard_exile(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    arrivals: &[ZoneArrival],
    outcome: GraveyardExileLife,
) -> Result<EffectProgress, Error> {
    let (count, cause) = qualifying_arrivals(host, state, arrivals)?;
    if outcome == GraveyardExileLife::GainTwoIfCreatureOtherwiseBoostSource && count == 0 {
        if arrivals.iter().any(|arrival| {
            arrival.destination == Zone::Exile && arrival.departure.origin == Zone::Graveyard
        }) && let Some(source) = host.bindings_live_battlefield_source(state, entry)
        {
            host.layers_add_until_end_of_turn(
                state,
                catalog,
                source,
                np_card_program::layer_spec::Modifier {
                    power: 1,
                    toughness: 1,
                    ..Default::default()
                },
            )?;
        }
        return Ok(completed(!arrivals.is_empty()));
    }
    if count > 0 {
        let actor = entry.object.controller;
        let (losses, amount) = match outcome {
            GraveyardExileLife::DrainTwoIfCreature => (
                host.apnap_order(state)
                    .into_iter()
                    .filter(|seat| *seat != actor)
                    .map(|seat| (seat, 2))
                    .collect(),
                2,
            ),
            GraveyardExileLife::GainOnePerCreature => (Vec::new(), count),
            GraveyardExileLife::GainTwoIfCreatureOtherwiseBoostSource => (Vec::new(), 2),
        };
        host.apply_life_batch(
            state,
            catalog,
            LifeBatch {
                losses,
                gain: LifeGainPlan::Fixed {
                    seat: actor,
                    amount,
                },
                source: host.bindings_source_facts(state, catalog, entry)?,
                cause,
            },
        )
        .map_err(|error| effect_error(entry, error))?;
    }
    Ok(completed(!arrivals.is_empty()))
}

pub fn clue_after_graveyard_exile(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    arrivals: &[ZoneArrival],
    token: &CardId,
) -> Result<EffectProgress, Error> {
    if qualifying_arrivals(host, state, arrivals)?.0 != 0 {
        host.create_token_for(state, catalog, entry, token, 1, None, false, false, None)?;
    }
    Ok(completed(!arrivals.is_empty()))
}

pub use np_card_program::vocabulary::zone_results::{
    admits_graveyard_exile_copies, is_graveyard_clue_trigger,
};
