//! Stack exile is a zone move, independent of the rule against countering spells.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use super::{SchedulerEvent, StackEntry, StackKind, invalid_state, stack};
use crate::game::artifacts::action_targets::{TargetGroup, TargetGroupId};
use crate::game::artifacts::{Catalog, Operation};
use crate::game::events::{self, ZoneOptions, ZoneProposal};
use crate::game::state::{StackId, State, Zone};
use crate::game::wire::{Error, Target};
use crate::host::{SchedulerFlowsHost, TargetContext, ZoneProgress};

/// Counter every opposing activated or triggered ability on the stack. The
/// resolving trigger and the controller's own abilities remain in place.
pub fn counter_opponents_stack_abilities(
    host: &dyn SchedulerFlowsHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, Error> {
    let events::TriggerContext::TurnedFaceUp { event, permanent } = entry.trigger_context else {
        return Err(invalid_state("ability sweep lacks its committed face-up event"));
    };
    if catalog.schema_version() < 6 || !entry.targets_checked
        || !entry.object.targets.is_empty() || entry.object.kind != StackKind::TriggeredAbility
        || entry.object.source != Some(permanent) || stack(state).last() != Some(entry)
        || !matches!(events::event_at(state, event).map(|row| &row.kind),
            Some(events::EventKind::TurnedFaceUp { permanent: actual, controller, .. })
                if *actual == permanent && *controller == entry.object.controller)
    {
        return Err(invalid_state("ability sweep requires its resolving face-up trigger"));
    }
    let opposing: Vec<_> = stack(state).iter().filter(|other| {
        other.id != entry.id && other.object.kind != StackKind::Spell
            && other.object.controller != entry.object.controller
    }).map(|other| other.id).collect();
    let mut countered = false;
    for id in opposing {
        countered |= host.commit_countered_stack_action(catalog, state, entry, id)?;
    }
    Ok(countered)
}

pub fn exile_stack_spells(
    host: &dyn SchedulerFlowsHost,
    state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 || !entry.targets_checked
        || entry.object.kind != StackKind::Spell || stack(state).last() != Some(entry)
        || !entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
            .is_some_and(|ability| ability.instructions.as_slice() == std::slice::from_ref(operation))
    {
        return Err(invalid_state("stack exile lacks its resolving spell"));
    }
    let counter_abilities = matches!(operation, Operation::ExileOtherSpellsThenCounterAbilities);
    let targets = match operation {
        Operation::ExileAnnouncedSpells => {
            let groups = entry.paid_cost.as_ref().map_or(
                entry.triggered_target_groups.as_slice(), |paid| paid.declaration.target_groups.as_slice(),
            );
            let group = TargetGroup::any_number_of_other_spells();
            let declared = host.bound_group(
                groups, &entry.object.targets, TargetGroupId(0),
            )?;
            let context = TargetContext {
                actor: entry.object.controller, source: entry.object.source, source_stack: Some(entry.id),
            };
            let mut selected = Vec::new();
            for target in declared {
                let Target::Stack { stack } = *target else {
                    return Err(invalid_state("stack exile group contains a nonstack target"));
                };
                if host.target_is_legal(state, catalog, context, &group.requirement, target)? {
                    selected.push(stack);
                }
            }
            selected
        }
        Operation::ExileOtherSpellsThenCounterAbilities => stack(state).iter()
            .filter(|other| other.id != entry.id && other.object.kind == StackKind::Spell)
            .map(|other| other.id).collect(),
        _ => return Err(invalid_state("stack exile received an unrelated operation")),
    };
    let mut moved = false;
    if !targets.is_empty() {
        let originals = targets.into_iter().map(|target| stack(state).iter()
            .find(|other| other.id == target && other.object.kind == StackKind::Spell)
            .cloned().ok_or_else(|| invalid_state("stack exile lost its selected spell")))
            .collect::<Result<Vec<_>, _>>()?;
        let proposals = originals.iter().map(|spell| {
            let source = spell.object.source.ok_or_else(|| invalid_state("exiled spell lacks its source"))?;
            ZoneProposal::for_object(state, source, Zone::Exile, None).map_err(Error::from)
        }).collect::<Result<Vec<_>, Error>>()?;
        let ZoneProgress::Complete(draft) = host.prepare_zone_with_options(
            state, catalog, proposals, ZoneOptions { cause: host.effect_cause(entry), ..Default::default() },
        )? else {
            return Err(invalid_state("exiling stack spells unexpectedly requires a zone choice"));
        };
        let arrivals = host.commit_zone_change(state, catalog, draft)?;
        for arrival in &arrivals {
            let original = originals.iter().find(|spell| spell.object.source == Some(arrival.previous))
                .ok_or_else(|| invalid_state("stack exile changed its committed source"))?;
            let index = stack(state).iter().position(|live| live == original)
                .ok_or_else(|| invalid_state("stack exile lost its committed stack entry"))?;
            host.clear_stack_exile_on_departure(state, arrival.previous.id);
            state.scheduler.stack.remove(index);
            host.record_stack_terminal(catalog, state, original, Some(arrival),
                SchedulerEvent::StackRemovedByEffect { stack: original.id, by: entry.id })?;
            moved = true;
        }
    }
    if counter_abilities {
        let abilities: Vec<StackId> = stack(state).iter()
            .filter(|other| other.object.kind != StackKind::Spell).map(|other| other.id).collect();
        for ability in abilities {
            moved |= host.commit_countered_stack_action(catalog, state, entry, ability)?;
        }
    }
    Ok(moved)
}
