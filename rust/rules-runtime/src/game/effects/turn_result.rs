//! Bind extra turns only to the admitted immutable resolving recipient.

use super::{bindings, invalid_state, path};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::{Catalog, Operation, RecipientRef};
use crate::game::events::ZoneProposal;
use crate::game::scheduler::{self, StackEntry};
use crate::game::state::{SeatId, StackId, State, Zone};
use crate::game::wire::{Error, Target};
use std::collections::BTreeSet;

/// Read-only plan for CR 721.1 ("end the turn").
/// Executed atomically by the scheduler so stack removal, exile replacement,
/// and the immediate jump to cleanup stay under one transaction owner.
#[allow(dead_code)]
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct EndTurnPlan {
    pub resolving_stack: StackId,
    pub active_player: SeatId,
    pub turn_number: u64,
    pub stack_entries_to_remove: Vec<StackId>,
    pub exile_proposals: Vec<ZoneProposal>,
}

pub(crate) fn extra_turn_beneficiary(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    authored: &InstructionPath,
) -> Result<Option<SeatId>, Error> {
    match path::operation_at(catalog, entry, authored)? {
        Operation::ExtraTurn { recipient: RecipientRef::AnnouncedPlayerSet { group:0 } } => {
            let [target @ Target::Player { seat }] = bindings::bound_target_group(entry,0)?
            else { return Err(invalid_state("extra turn lost its sole announced player")); };
            let legal = crate::game::actions::target_is_legal(state,catalog,bindings::target_context(entry),
                &crate::game::artifacts::TargetRequirement::Player,target)?;
            Ok(legal.then_some(*seat))
        }
        Operation::ExtraTurn { recipient } => beneficiary(state, entry, recipient, "extra turn"),
        Operation::ExtraTurnWithEndStepLoss { .. } =>
            beneficiary(state, entry, &RecipientRef::Controller, "extra turn"),
        Operation::ExtraTurnIfOpponentCastColor { color } => {
            let Some(player) = beneficiary(state, entry, &RecipientRef::Controller, "extra turn")?
            else { return Ok(None); };
            Ok(opponent_cast_color_this_turn(state, player, *color)?.then_some(player))
        }
        _ => Err(invalid_state("extra turn has no exact authored operation")),
    }
}

fn opponent_cast_color_this_turn(
    state: &State,
    controller: SeatId,
    color: crate::game::artifacts::ManaColor,
) -> Result<bool, Error> {
    use crate::game::events::EventKind;
    let mut matched = false;
    for row in super::amounts::current_turn_events(state)? {
        let EventKind::SpellCast { seat, source, facts, .. } = &row.kind else { continue; };
        if *seat == controller {
            continue;
        }
        let facts = facts.as_ref().filter(|facts| {
            facts.reference == *source && facts.controller == *seat
        }).ok_or_else(|| invalid_state("opposing spell cast lacks its committed color facts"))?;
        matched |= facts.colors.contains(&color);
    }
    Ok(matched)
}

pub(crate) fn turn_skip_beneficiary(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    authored: &InstructionPath,
) -> Result<Option<SeatId>, Error> {
    match path::operation_at(catalog, entry, authored)? {
        Operation::SkipNextTurn { recipient }
        | Operation::ScheduleTurnSkip { recipient, .. } => {
            beneficiary(state, entry, recipient, "turn skip")
        }
        _ => Err(invalid_state("turn skip has no exact authored operation")),
    }
}

pub(crate) fn turn_skip_plan(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    authored: &InstructionPath,
) -> Result<Option<(SeatId, u32)>, Error> {
    let Some((players, boundary, count, scope)) =
        turn_skip_request(state, catalog, entry, authored)?
    else {
        return Ok(None);
    };
    if boundary != crate::game::scheduler::SkippableBoundary::NextTurn
        || scope != crate::game::artifacts::instruction::TurnSkipScope::Next
    {
        return Err(invalid_state(
            "turn_skip_plan only supports whole-turn skips",
        ));
    }
    Ok(players.into_iter().next().map(|player| (player, count)))
}

pub(in crate::game::effects) fn is_targeted_untap_skip_and_tap(
    ability: &crate::game::artifacts::AbilityDefinition,
    targets: &[crate::game::artifacts::TargetRequirement],
    groups: &[crate::game::artifacts::action_targets::TargetGroup],
    instructions: &[Operation],
) -> bool {
    use crate::game::artifacts::{AbilityKind, TriggerEvent};
    use crate::game::artifacts::action_targets::TargetGroup;
    use crate::game::artifacts::instruction::TurnSkipScope;
    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};
    use crate::game::scheduler::SkippableBoundary;

    !ability.has_mode_shape() && targets.is_empty()
        && groups == TargetGroup::player_and_permanents_for_untap_skip()
        && matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) }
            if subscription.source == SourceRoster::Battlefield && subscription.cardinality == Cardinality::EachMember
                && subscription.limit.is_none() && subscription.intervening.is_none()
                && matches!(&subscription.timing, Timing::Zone {
                    transition: ZoneTiming::Dies, subject: SubjectRelation::Source, ..
                }))
        && matches!(instructions, [
            Operation::ScheduleTurnSkip {
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                boundary: SkippableBoundary::UntapStep, count: 1, scope: TurnSkipScope::Next,
            },
            Operation::TapAnnouncedPermanentsOfTargetPlayer,
        ])
}

pub(crate) fn turn_skip_request(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    authored: &InstructionPath,
) -> Result<
    Option<(
        Vec<SeatId>,
        crate::game::scheduler::SkippableBoundary,
        u32,
        crate::game::artifacts::instruction::TurnSkipScope,
    )>,
    Error,
> {
    use crate::game::artifacts::instruction::TurnSkipScope;
    use crate::game::scheduler::SkippableBoundary;
    if !entry.targets_checked {
        return Err(invalid_state("turn skip has not passed resolution preflight"));
    }
    let (recipient, boundary, count, scope) = match path::operation_at(catalog, entry, authored)? {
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
            bindings::bound_player_set(state, entry, recipient)?
        }
        RecipientRef::AnnouncedTarget { slot: 0 }
            if super::resolution_ability(catalog, entry)?.is_some_and(|ability|
                is_targeted_untap_skip_and_tap(ability, &ability.targets, &ability.target_groups, &ability.instructions)) =>
        {
            super::batch::bound_player(state, catalog, entry, recipient)?.into_iter().collect()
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

/// Apply only the separately announced permanent roles still controlled by the named player.
pub(super) fn tap_target_player_announced_permanents(
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
) -> Result<bool, Error> {
    use crate::game::events::{self, CommittedTapCause};
    use crate::game::wire::Target;
    let [Target::Player { seat }] = bindings::bound_target_group(entry, 0)? else {
        return Err(invalid_state("grouped tap lost its announced target player"));
    };
    let group = bindings::bound_target_group(entry, 1)?;
    let mut objects = Vec::with_capacity(group.len());
    for slot in 1..=group.len() {
        let Some(object) = bindings::legal_target_object(state, catalog, entry, slot)? else {
            continue;
        };
        if state.object(object).is_ok_and(|card| card.controller == *seat) {
            objects.push(object);
        }
    }
    events::commit_ordinary_taps(state, catalog, &objects, true, CommittedTapCause::Effect)
        .map(|events| !events.is_empty())
        .map_err(|error| super::effect_error(entry, error))
}

/// Build the deterministic CR 721.1 end-the-turn plan for the currently
/// resolving top-of-stack entry. Fails closed if the entry has not passed
/// target preflight, is not the active top of the stack, or the active player
/// is not in the game.
#[allow(dead_code)]
pub(crate) fn plan_end_the_turn(state: &State, entry: &StackEntry) -> Result<EndTurnPlan, Error> {
    if !entry.targets_checked {
        return Err(invalid_state(
            "end turn has not passed resolution preflight",
        ));
    }
    let stack = scheduler::stack(state);
    if stack.last() != Some(entry) {
        return Err(invalid_state(
            "end turn requires the resolving top stack entry",
        ));
    }
    let active_player = scheduler::active_player(state);
    if !state.player(active_player)?.in_game {
        return Err(invalid_state(
            "end turn active player is not in the game",
        ));
    }
    let turn_number = scheduler::turn(state).number;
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
                ZoneProposal::for_object(state, source, Zone::Exile, None)
                    .map_err(Error::from)?,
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
        active_player,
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


pub(crate) fn authored_turn_operation<'a>(
    catalog: &'a Catalog, entry: &'a StackEntry, instruction: &InstructionPath,
) -> Result<&'a Operation, Error> {
    path::operation_at(catalog, entry, instruction)
}
