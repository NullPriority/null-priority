//! Bind extra turns only to the admitted immutable resolving recipient.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use super::{bindings, invalid_state, path};
use crate::compat::{active_player, stack_entries, turn_state};
use crate::host::EffectsCoreHost;
use np_rules_state_data::artifacts::instruction::TurnSkipScope;
use np_rules_state_data::artifacts::instruction_path::InstructionPath;
use np_rules_state_data::artifacts::{
    Catalog, ManaColor, Operation, RecipientRef, TargetRequirement,
};
use np_rules_state_data::events::{CommittedTapCause, EventKind, ZoneProposal};
use np_rules_state_data::scheduler::{SkippableBoundary, StackEntry};
use np_rules_state_data::state::{SeatId, StackId, State, Zone};
use np_rules_state_data::wire::{Error, Target};
use std::collections::BTreeSet;

/// Read-only plan for CR 721.1 ("end the turn").
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct EndTurnPlan {
    pub resolving_stack: StackId,
    pub active_player: SeatId,
    pub turn_number: u64,
    pub stack_entries_to_remove: Vec<StackId>,
    pub exile_proposals: Vec<ZoneProposal>,
}

pub fn extra_turn_beneficiary(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    authored: &InstructionPath,
) -> Result<Option<SeatId>, Error> {
    match path::operation_at(host, catalog, entry, authored)? {
        Operation::ExtraTurn {
            recipient: RecipientRef::AnnouncedPlayerSet { group: 0 },
        } => {
            let [target @ Target::Player { seat }] = bindings::bound_target_group(entry, 0)? else {
                return Err(invalid_state("extra turn lost its sole announced player"));
            };
            let legal = host.target_is_legal(
                state,
                catalog,
                bindings::target_context(entry),
                &TargetRequirement::Player,
                target,
            )?;
            Ok(legal.then_some(*seat))
        }
        Operation::ExtraTurn { recipient } => beneficiary(state, entry, recipient, "extra turn"),
        Operation::ExtraTurnWithEndStepLoss { .. } => {
            beneficiary(state, entry, &RecipientRef::Controller, "extra turn")
        }
        Operation::ExtraTurnIfOpponentCastColor { color } => {
            let Some(player) =
                beneficiary(state, entry, &RecipientRef::Controller, "extra turn")?
            else {
                return Ok(None);
            };
            Ok(opponent_cast_color_this_turn(host, state, player, *color)?.then_some(player))
        }
        _ => Err(invalid_state("extra turn has no exact authored operation")),
    }
}

fn opponent_cast_color_this_turn(
    host: &dyn EffectsCoreHost,
    state: &State,
    controller: SeatId,
    color: ManaColor,
) -> Result<bool, Error> {
    let mut matched = false;
    for row in super::amounts::current_turn_events(host, state)? {
        let EventKind::SpellCast {
            seat,
            source,
            facts,
            ..
        } = &row.kind
        else {
            continue;
        };
        if *seat == controller {
            continue;
        }
        let facts = facts
            .as_ref()
            .filter(|facts| facts.reference == *source && facts.controller == *seat)
            .ok_or_else(|| {
                invalid_state("opposing spell cast lacks its committed color facts")
            })?;
        matched |= facts.colors.contains(&color);
    }
    Ok(matched)
}

pub fn turn_skip_beneficiary(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    authored: &InstructionPath,
) -> Result<Option<SeatId>, Error> {
    match path::operation_at(host, catalog, entry, authored)? {
        Operation::SkipNextTurn { recipient }
        | Operation::ScheduleTurnSkip { recipient, .. } => {
            beneficiary(state, entry, recipient, "turn skip")
        }
        _ => Err(invalid_state("turn skip has no exact authored operation")),
    }
}

pub fn turn_skip_plan(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    authored: &InstructionPath,
) -> Result<Option<(SeatId, u32)>, Error> {
    let Some((players, boundary, count, scope)) =
        turn_skip_request(host, state, catalog, entry, authored)?
    else {
        return Ok(None);
    };
    if boundary != SkippableBoundary::NextTurn || scope != TurnSkipScope::Next {
        return Err(invalid_state(
            "turn_skip_plan only supports whole-turn skips",
        ));
    }
    Ok(players.into_iter().next().map(|player| (player, count)))
}

pub use np_card_program::vocabulary::turn_result::is_targeted_untap_skip_and_tap;

pub fn turn_skip_request(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    authored: &InstructionPath,
) -> Result<Option<(Vec<SeatId>, SkippableBoundary, u32, TurnSkipScope)>, Error> {
    if !entry.targets_checked {
        return Err(invalid_state("turn skip has not passed resolution preflight"));
    }
    let (recipient, boundary, count, scope) = match path::operation_at(host, catalog, entry, authored)?
    {
        Operation::SkipNextTurn { recipient } => {
            (recipient, SkippableBoundary::NextTurn, 1u32, TurnSkipScope::Next)
        }
        Operation::ScheduleTurnSkip {
            recipient,
            boundary,
            count,
            scope,
        } => (recipient, *boundary, u32::from(*count), *scope),
        _ => return Err(invalid_state("turn skip has no exact authored operation")),
    };
    let players = match recipient {
        RecipientRef::Opponents | RecipientRef::ContextPlayer => {
            bindings::bound_player_set(host, state, entry, recipient)?
        }
        RecipientRef::AnnouncedTarget { slot: 0 }
            if super::resolution_ability(host, catalog, entry)?.is_some_and(|ability| {
                is_targeted_untap_skip_and_tap(
                    ability,
                    &ability.targets,
                    &ability.target_groups,
                    &ability.instructions,
                )
            }) =>
        {
            super::batch::bound_player(host, state, catalog, entry, recipient)?
                .into_iter()
                .collect()
        }
        _ => beneficiary(state, entry, recipient, "turn skip")?
            .into_iter()
            .collect(),
    };
    if players.is_empty() {
        return Ok(None);
    }
    Ok(Some((players, boundary, count, scope)))
}

pub fn tap_target_player_announced_permanents(
    host: &dyn EffectsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, Error> {
    let [Target::Player { seat }] = bindings::bound_target_group(entry, 0)? else {
        return Err(invalid_state("grouped tap lost its announced target player"));
    };
    let group = bindings::bound_target_group(entry, 1)?;
    let mut objects = Vec::with_capacity(group.len());
    for slot in 1..=group.len() {
        let Some(object) = bindings::legal_target_object(host, state, catalog, entry, slot)? else {
            continue;
        };
        if state.object(object).is_ok_and(|card| card.controller == *seat) {
            objects.push(object);
        }
    }
    host.commit_ordinary_taps(state, catalog, &objects, true, CommittedTapCause::Effect)
        .map(|events| !events.is_empty())
        .map_err(|error| super::effect_error(entry, error))
}

/// Build the deterministic CR 721.1 end-the-turn plan for the currently
/// resolving top-of-stack entry.
pub fn plan_end_the_turn(state: &State, entry: &StackEntry) -> Result<EndTurnPlan, Error> {
    if !entry.targets_checked {
        return Err(invalid_state(
            "end turn has not passed resolution preflight",
        ));
    }
    let stack = stack_entries(state);
    if stack.last() != Some(entry) {
        return Err(invalid_state(
            "end turn requires the resolving top stack entry",
        ));
    }
    let active = active_player(state);
    if !state.player(active)?.in_game {
        return Err(invalid_state(
            "end turn active player is not in the game",
        ));
    }
    let turn_number = turn_state(state).number;
    let mut stack_entries_to_remove = Vec::with_capacity(stack.len());
    let mut seen_objects = BTreeSet::new();
    let mut exile_proposals = Vec::new();
    for item in stack {
        stack_entries_to_remove.push(item.id);
        if let Some(source) = item.object.source
            && state
                .object(source)
                .is_ok_and(|card| card.zone == Zone::Stack)
            && seen_objects.insert(source)
        {
            exile_proposals.push(
                ZoneProposal::for_object(state, source, Zone::Exile, None).map_err(Error::from)?,
            );
        }
    }
    if !stack_entries_to_remove.contains(&entry.id) {
        return Err(invalid_state(
            "end turn plan omitted its own resolving stack entry",
        ));
    }
    Ok(EndTurnPlan {
        resolving_stack: entry.id,
        active_player: active,
        turn_number,
        stack_entries_to_remove,
        exile_proposals,
    })
}

fn beneficiary(
    state: &State,
    entry: &StackEntry,
    recipient: &RecipientRef,
    context: &'static str,
) -> Result<Option<SeatId>, Error> {
    if !entry.targets_checked {
        return Err(invalid_state(match context {
            "turn skip" => "turn skip has not passed resolution preflight",
            _ => "extra turn has not passed resolution preflight",
        }));
    }
    match recipient {
        RecipientRef::Controller => Ok(state
            .player(entry.object.controller)
            .ok()
            .filter(|player| player.in_game)
            .map(|player| player.id)),
        RecipientRef::AnnouncedTarget { slot } => {
            match bindings::current_bound_target(state, entry, usize::from(*slot))? {
                Some(Target::Player { seat }) => Ok(Some(seat)),
                None => Ok(None),
                _ => Err(invalid_state(match context {
                    "turn skip" => "turn skip requires an announced player recipient",
                    _ => "extra turn requires an announced player recipient",
                })),
            }
        }
        _ => Err(invalid_state(match context {
            "turn skip" => "turn skip lacks a supported recipient binding",
            _ => "extra turn lacks a supported recipient binding",
        })),
    }
}

pub fn authored_turn_operation<'a>(
    host: &dyn EffectsCoreHost,
    catalog: &'a Catalog,
    entry: &'a StackEntry,
    instruction: &InstructionPath,
) -> Result<&'a Operation, Error> {
    path::operation_at(host, catalog, entry, instruction)
}
