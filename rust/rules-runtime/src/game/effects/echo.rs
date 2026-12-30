//! One live source and one actual upkeep occurrence own an Echo reply.

use std::collections::BTreeMap;

use super::{
    EffectProgress, PendingInstruction, bindings, completed, effect_error, invalid_state, optional,
    pending_effect,
};
use crate::game::actions::{self, ResolutionManaRequest, ResolutionPaymentAnswer};
use crate::game::artifacts::{Catalog, ManaCost};
use crate::game::events::{self, EventError, EventKind, TriggerContext, ZoneOptions, ZoneProgress, ZoneProposal};
use crate::game::scheduler::{SchedulerEvent, StackEntry, StackKind, Step};
use crate::game::state::{ObjectRef, State, Zone};
use crate::game::wire::{Error, Selection};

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
        || !events::event_at(state, event).is_some_and(|row| {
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
    if let Some(time) = events::event_time(state, event)
        && (time.step != Step::Upkeep || time.active_player != Some(entry.object.controller))
    {
        return Err(invalid_state(
            "Echo event time disagrees with its upkeep occurrence",
        ));
    }
    Ok(
        bindings::live_battlefield_source(state, entry).filter(|&object| {
            state.object(object).is_ok_and(|card| {
                card.controller == entry.object.controller && card.owner == source_owner
            })
        }),
    )
}

pub(super) fn begin(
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
            request: optional::prepare_optional_mana(entry, entry.object.controller, price, None)?,
        },
    ))
}

pub(super) fn validate(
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
    optional::validate_optional_mana(
        entry,
        request,
        entry.object.controller,
        price,
        None,
        "Echo payment lost its actual source, payer, or price",
    )
}

pub(super) fn resume(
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
    match actions::commit_resolution_mana(state, catalog, &request, selection)? {
        ResolutionPaymentAnswer::Paid(spent) => {
            events::publish_resolution_mana_paid(
                state,
                entry.id,
                request.payer,
                spent,
                super::cause(entry),
                None,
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
                cause: super::cause(entry),
                ..ZoneOptions::default()
            };
            let progress =
                events::prepare_zone_with_options(state, catalog, vec![move_source], options)
                    .map_err(|error| effect_error(entry, error))?;
            let ZoneProgress::Complete(draft) = progress else {
                return Err(effect_error(
                    entry,
                    EventError::Unsupported(
                        "echo sacrifice encountered an unresolved zone replacement choice",
                    ),
                ));
            };
            events::commit_zone_change_with_demands(state, catalog, draft, BTreeMap::new())
                .map_err(|error| effect_error(entry, error))?;
        }
    }
    Ok(completed(true))
}
