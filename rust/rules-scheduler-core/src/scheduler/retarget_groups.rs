//! Replay the group witnesses of authorized stack target rewrites.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use crate::host::SchedulerCoreHost;
use super::{SchedulerEvent, StackEntry};
use crate::game::artifacts::Catalog;
use crate::game::events::{self, EventKind};
use crate::game::state::State;
use crate::game::wire::Target;

pub fn latest(
    state: &State, stack: crate::game::state::StackId,
) -> Option<&[crate::game::artifacts::action_targets::DeclaredTargetGroup]> {
    events::journal(state).iter().rev().find_map(|row| match &row.kind {
        EventKind::Scheduler(SchedulerEvent::StackTargetsChanged {
            stack: changed, rebound_groups: Some(groups), ..
        }) if *changed == stack => Some(groups.as_slice()),
        _ => None,
    })
}

pub fn valid_history(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &State,
    entry: &StackEntry,
) -> bool {
    let original = entry.paid_cost.as_ref().map_or(
        entry.triggered_target_groups.as_slice(), |paid| paid.declaration.target_groups.as_slice(),
    );
    let mut witnesses = original;
    let mut proposal = entry.clone();
    for row in events::journal(state) {
        let EventKind::Scheduler(SchedulerEvent::StackTargetsChanged {
            stack, previous, replacements, rebound_groups, ..
        }) = &row.kind else { continue };
        if *stack != entry.id { continue; }
        let Some(ability) = entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
            else { return false };
        let Ok(parts) = host.actions_bound_mode_parts_for_entry(ability, entry)
            else { return false };
        let Some(new) = rebound_groups else {
            if parts.iter().flat_map(|part| &part.target_groups).any(|group|
                group.distinct_controllers || group.same_owner || group.same_player_group.is_some()
                    || group.shared_permanent_type_group.is_some() || group.activation_opponent_comparison.is_some())
            {
                return false;
            }
            continue;
        };
        if new.len() != witnesses.len() { return false; }
        let mut group_offset = 0;
        let mut offset = 0;
        for part in parts {
            offset += part.targets.len();
            for authored in &part.target_groups {
                let (Some(old), Some(next)) = (witnesses.get(group_offset), new.get(group_offset))
                    else { return false };
                if old.group != authored.id || old.group != next.group || old.count != next.count
                    || old.controllers.len() != next.controllers.len()
                {
                    return false;
                }
                let end = offset + usize::from(old.count);
                let (Some(before), Some(after)) = (previous.get(offset..end), replacements.get(offset..end))
                    else { return false };
                for (index, (&old_seat, &seat)) in old.controllers.iter().zip(&next.controllers).enumerate() {
                    if state.player(seat).is_err() { return false; }
                    if before.get(index) == after.get(index) {
                        if old_seat != seat { return false; }
                    } else {
                        let Some(Target::Object { object }) = after.get(index) else { return false; };
                        if !host.events_retarget_controller_witness(state, row.id, *object, seat) {
                            return false;
                        }
                    }
                }
                if authored.same_owner && before != after {
                    let owners = after.iter().map(|target| match target {
                        Target::Object { object } if host.state_recognized_incarnation(state, *object) =>
                            host.state_object_lki(state, *object).ok().map(|object| object.owner)
                                .or_else(|| state.card(object.id).map(|object| object.owner)),
                        _ => None,
                    }).collect::<Option<std::collections::BTreeSet<_>>>();
                    if owners.is_none_or(|owners| owners.len() > 1) { return false; }
                }
                offset = end;
                group_offset += 1;
            }
        }
        if group_offset != new.len() { return false; }
        proposal.object.targets.clone_from(replacements);
        if let Some(paid) = proposal.paid_cost.as_mut() {
            paid.declaration.target_groups.clone_from(new);
        } else {
            proposal.triggered_target_groups.clone_from(new);
        }
        // Copied X is already verified at the copied-declaration root; this
        // function must not recurse into that verification during history replay.
        let x = proposal.paid_cost.as_ref().and_then(|paid| paid.declaration.announced_x)
            .or_else(|| host.flow_copied_choices_recorded_x(state, entry.id));
        if host.actions_validate_stack_declaration_with_x(catalog, &proposal, ability, x).is_err() {
            return false;
        }
        witnesses = new;
    }
    true
}
