//! One live source and one actual upkeep occurrence own an Echo reply.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use std::collections::BTreeMap;

use crate::event_reads;
use crate::{EffectProgress, PendingInstruction, completed, effect_error, invalid_state, pending_effect};
use crate::host::{EffectsRulesHost, ResolutionManaRequest, ResolutionPaymentAnswer};
use np_card_program::artifacts::ManaCost;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::{EventError, EventKind, TriggerContext, ZoneOptions, ZoneProposal};
use np_rules_state_data::scheduler::{SchedulerEvent, StackEntry, StackKind, Step};
use np_rules_state_data::state::{ObjectRef, State, Zone};
use np_rules_state_data::wire::{Error, Selection};

fn source(state: &State, entry: &StackEntry) -> Result<Option<ObjectRef>, Error> {
    let TriggerContext::ActualStep {
        event,
        source_owner,
        ..
    } = entry.trigger_context
    else {
        return Err(invalid_state("Echo has no authenticated upkeep occurrence"));
    };
    if !state
        .player(entry.object.controller)
        .is_ok_and(|player| player.in_game)
    {
        return Err(invalid_state("Echo controller is no longer in the game"));
    }
    if entry.object.kind != StackKind::TriggeredAbility
        || !entry
            .trigger_occurrence
            .is_some_and(|receipt| receipt.cause == event)
        || !event_reads::event_at(state, event).is_some_and(|row| {
            matches!(
                row.kind,
                EventKind::Scheduler(SchedulerEvent::StepBegan {
                    active,
                    step: Step::Upkeep,
                }) if active == entry.object.controller
            )
        })
    {
        return Err(invalid_state("Echo has a different controller or upkeep"));
    }
    if let Some(time) = event_reads::event_time(state, event)
        && (time.step != Step::Upkeep || time.active_player != Some(entry.object.controller))
    {
        return Err(invalid_state(
            "Echo event time disagrees with its upkeep occurrence",
        ));
    }
    Ok(entry.object.source.filter(|&object| {
        state.object(object).is_ok_and(|card| {
            card.zone == Zone::Battlefield
                && card.controller == entry.object.controller
                && card.owner == source_owner
        })
    }))
}

pub fn begin(
    state: &State,
    _catalog: &Catalog,
    entry: &StackEntry,
    price: &ManaCost,
) -> Result<EffectProgress, Error> {
    if source(state, entry)?.is_none() {
        return Ok(completed(false));
    }
    Ok(pending_effect(
        entry,
        PendingInstruction::Echo {
            request: ResolutionManaRequest {
                resolving: entry.id,
                payer: entry.object.controller,
                price: price.clone(),
                target_spell: None,
                hybrid_wb: false,
                hybrid_colors: None,
                life_cost: 0,
            },
        },
    ))
}

pub fn validate(
    state: &State,
    _catalog: &Catalog,
    entry: &StackEntry,
    request: &ResolutionManaRequest,
    price: &ManaCost,
) -> Result<(), Error> {
    if source(state, entry)?.is_none() {
        return Err(invalid_state(
            "Echo payment lost its actual source, payer, or price",
        ));
    }
    if request.resolving != entry.id || request.payer != entry.object.controller || &request.price != price {
        return Err(invalid_state(
            "Echo payment lost its actual source, payer, or price",
        ));
    }
    Ok(())
}

pub fn resume(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    request: ResolutionManaRequest,
    selection: &Selection,
) -> Result<EffectProgress, Error> {
    if request.resolving != entry.id || request.payer != entry.object.controller {
        return Err(invalid_state(
            "Echo reply does not match the active frame or controller",
        ));
    }
    let object = source(state, entry)?
        .ok_or_else(|| invalid_state("Echo source left during its held response"))?;
    match host.commit_resolution_mana(state, catalog, &request, selection)? {
        ResolutionPaymentAnswer::Paid(spent) => {
            host.publish_resolution_mana_paid(
                state,
                catalog,
                entry.id,
                request.payer,
                spent,
                crate::cause(entry),
                request.target_spell,
            )
            .map_err(|error| effect_error(entry, error))?;
        }
        ResolutionPaymentAnswer::Declined => {
            let move_source = ZoneProposal::for_object(state, object, Zone::Graveyard, None)
                .map_err(|error| effect_error(entry, error))?;
            if move_source.origin != Zone::Battlefield {
                return Err(invalid_state("Echo sacrifice lost its battlefield origin"));
            }
            let options = ZoneOptions {
                cause: crate::cause(entry),
                ..ZoneOptions::default()
            };
            host.commit_zone_change_proposals(state, catalog, vec![move_source], options)
                .map_err(|error| effect_error(entry, error))?;
        }
    }
    Ok(completed(true))
}
