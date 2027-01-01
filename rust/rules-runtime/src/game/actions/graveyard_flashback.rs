//! The cast authority granted by a resolving flashback effect. A grant names an
//! exact graveyard incarnation and an actual resolving ability, and lasts this turn.

use crate::game::artifacts::instruction::{CastPermissionGrant, OptionalHandRedrawPlan};
use crate::game::artifacts::cost::{CastModeLimitCondition, ModeId};
use crate::game::artifacts::{CardType, Catalog, Operation};
use crate::game::events::{self, EventId, EventKind};
use crate::game::scheduler::{SchedulerEvent, StackEntry};
use crate::game::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::Error;

pub(in crate::game) fn modal_grant_mode(ability: &crate::game::artifacts::AbilityDefinition) -> Option<ModeId> {
    if !matches!(ability.kind, crate::game::artifacts::AbilityKind::Spell)
        || ability.allow_repeat_modes || ability.effective_mode_bounds() != Some((1, 2))
        || !ability.costs.as_ref().and_then(|cost| cost.cast_mode_limit)
            .is_some_and(|limit| limit.condition == CastModeLimitCondition::ControlsCommander)
    {
        return None;
    }
    let [redraw, grant] = ability.modes.as_slice() else { return None; };
    if [redraw, grant].iter().any(|mode| !mode.targets.is_empty() || !mode.target_groups.is_empty())
        || !matches!(redraw.instructions.as_slice(), [Operation::OptionalWholeHandRedraw {
            plan: OptionalHandRedrawPlan::Table { draw: 5, damage_to_discarding_opponents: None },
        }])
        || !matches!(grant.instructions.as_slice(), [Operation::GrantCastPermission {
            grant: CastPermissionGrant::GrantOwnGraveyardFlashback { target: None },
        }])
    {
        return None;
    }
    Some(grant.id)
}

pub(in crate::game) fn disclosed_modes(catalog: &Catalog, entry: &StackEntry) -> Vec<ModeId> {
    if !entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
        .is_some_and(|ability| modal_grant_mode(ability).is_some())
    {
        return Vec::new();
    }
    if !entry.triggered_modes.is_empty() {
        return entry.triggered_modes.clone();
    }
    entry.paid_cost.as_ref().map_or_else(Vec::new, |paid| paid.declaration.modes().to_vec())
}

fn authorizes_grant(
    catalog: &Catalog, placement: &events::Event, ability: &str,
    mode: Option<ModeId>, count: usize,
) -> bool {
    let Some(program) = catalog.ability(ability) else { return false; };
    if let Some(mode) = mode {
        return modal_grant_mode(program) == Some(mode) && matches!(&placement.kind,
            EventKind::Scheduler(SchedulerEvent::StackAdded { disclosure: Some(public), .. })
                if (1..=2).contains(&public.declared_modes.len())
                    && public.declared_modes.contains(&mode)
                    && public.declared_modes.iter().enumerate().all(|(index, chosen)|
                        !public.declared_modes[..index].contains(chosen)
                            && program.modes.iter().any(|branch| branch.id == *chosen)));
    }
    matches!(program.instructions.as_slice(), [
        Operation::GrantCastPermission { grant: CastPermissionGrant::GrantOwnGraveyardFlashback { target } }
    ] if target.is_none() || count == 1)
}

pub(in crate::game) fn publish(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: Option<ObjectRef>,
) -> Result<bool, Error> {
    let actor = entry.object.controller;
    let ability = entry
        .object
        .program
        .ability
        .as_deref()
        .ok_or_else(|| super::reject("Flashback grant lacks its resolving ability"))?;
    let mode = catalog.ability(ability).and_then(modal_grant_mode);
    let placement = events::journal(state)
        .iter()
        .rev()
        .find(|row| matching_placement(state, row, entry.id, actor, ability))
        .ok_or_else(|| super::reject("Flashback grant lacks its actual stack placement"))?;
    if mode.is_some() && !authorizes_grant(catalog, placement, ability, mode, 0) {
        return Err(super::reject("Flashback grant mode was not announced for this stack occurrence"));
    }
    let placement = placement.id;

    let mut cards = Vec::new();
    let candidates = match target {
        Some(object) => vec![object],
        None => state
            .objects_in(actor, Zone::Graveyard)
            .iter()
            .filter_map(|&id| state.card(id).map(|card| card.reference()))
            .collect(),
    };
    for object in candidates {
        let Ok(card) = state.object(object) else {
            continue;
        };
        if card.zone != Zone::Graveyard
            || card.owner != actor
            || card.face_down
            || !card.kind.is_card()
        {
            continue;
        }
        let Some(facts) = crate::game::layers::current_characteristics(state, catalog, object)?
        else {
            continue;
        };
        if facts.has_type(CardType::Instant) || facts.has_type(CardType::Sorcery) {
            cards.push(object);
        }
    }
    if cards.is_empty() {
        return Ok(false);
    }
    events::emit_caused(
        state,
        placement,
        EventKind::GraveyardFlashbackGranted {
            actor,
            source: entry.id,
            ability: ability.to_owned(),
            mode,
            cards,
        },
    )?;
    Ok(true)
}

fn matching_placement(
    state: &State,
    event: &events::Event,
    source: StackId,
    actor: SeatId,
    ability: &str,
) -> bool {
    let EventKind::Scheduler(SchedulerEvent::StackAdded {
        stack,
        controller,
        disclosure,
    }) = &event.kind
    else {
        return false;
    };
    if *stack != source || *controller != actor {
        return false;
    }
    disclosure.as_ref().map_or_else(
        || {
            event
                .cause
                .and_then(|cause| events::event_at(state, cause))
                .is_some_and(|row| {
                    matches!(&row.kind, EventKind::TriggerDiscovered { occurrence }
                if occurrence.ability == ability && occurrence.controller == actor)
                })
        },
        |public| public.program.ability.as_deref() == Some(ability),
    )
}

fn cleanup_cut(state: &State, turn: u64, before: Option<EventId>) -> Option<EventId> {
    events::journal(state).iter().rev().find(|row| before.is_none_or(|cut| row.id < cut)
        && matches!(row.kind, EventKind::GraveyardFlashbackExpired { turn: actual } if actual == turn))
        .map(|row| row.id)
}

pub(in crate::game) fn expire(state: &mut State) -> Result<(), Error> {
    let turn = state.turn_sequence();
    let cut = cleanup_cut(state, turn, None);
    if events::journal(state).iter().rev().any(|row| {
        matches!(row.kind, EventKind::GraveyardFlashbackGranted { .. })
            && cut.is_none_or(|cut| cut < row.id)
            && events::event_time(state, row.id).is_some_and(|stamp| stamp.turn_sequence == turn)
    }) {
        events::emit(state, EventKind::GraveyardFlashbackExpired { turn })?;
    }
    Ok(())
}

pub(super) fn has_grant(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    object: ObjectRef,
    before: Option<EventId>,
) -> bool {
    let turn = if let Some(boundary) = before {
        let Some(time) = events::event_time(state, boundary) else {
            return false;
        };
        time.turn_sequence
    } else {
        state.turn_sequence()
    };
    let cleanup = cleanup_cut(state, turn, before);
    turn > 0 && events::journal(state).iter().rev().any(|row| {
        let EventKind::GraveyardFlashbackGranted { actor: owner, source, ability, mode, cards } = &row.kind else {
            return false;
        };
        let Some(placement) = row.cause.and_then(|cause| events::event_at(state, cause)) else {
            return false;
        };
        *owner == actor && before.is_none_or(|cut| row.id < cut) && placement.id < row.id
            && cleanup.is_none_or(|cut| cut < row.id)
            && events::event_time(state, row.id).is_some_and(|stamp| stamp.turn_sequence == turn)
            && matching_placement(state, placement, *source, actor, ability)
            && cards.contains(&object)
            && authorizes_grant(catalog, placement, ability, *mode, cards.len())
    })
}

pub(in crate::game) fn validate_history(
    state: &State,
    catalog: &Catalog,
) -> Result<(), events::EventError> {
    use std::collections::BTreeSet;
    let mut sources = BTreeSet::new();
    for row in events::journal(state) {
        match &row.kind {
            EventKind::GraveyardFlashbackGranted {
                actor,
                source,
                ability,
                mode,
                cards,
            } => {
                state.player(*actor)?;
                let invalid = || {
                    events::EventError::Invalid(
                        "graveyard flashback journal lost its source or objects",
                    )
                };
                let placement = row
                    .cause
                    .and_then(|cause| events::event_at(state, cause))
                    .ok_or_else(invalid)?;
                let mut unique = BTreeSet::new();
                if cards.is_empty() || !sources.insert(*source)
                    || !cards.iter().all(|&card| unique.insert(card) && state.recognized_incarnation(card))
                    || placement.id >= row.id || !matching_placement(state, placement, *source, *actor, ability)
                    || !authorizes_grant(catalog, placement, ability, *mode, cards.len())
                {
                    return Err(invalid());
                }
            }
            EventKind::GraveyardFlashbackExpired { turn } => {
                if !events::event_time(state, row.id).is_some_and(|stamp| {
                    stamp.turn_sequence == *turn
                        && stamp.step == crate::game::scheduler::Step::Cleanup
                }) {
                    return Err(events::EventError::Invalid(
                        "graveyard flashback expiration is outside cleanup",
                    ));
                }
            }
            _ => {}
        }
    }
    Ok(())
}
