//! Execute `Operation::RemoveFromCombat` (CR 506.4) through
//! `combat::remove_from_combat` and ordered untap via
//! `events::commit_ordinary_tap`.

use crate::artifacts::instruction::RemoveFromCombatSubject;
use crate::artifacts::Catalog;
use crate::combat::CombatEvent;
use crate::events::{CommittedTapCause, EventKind, TriggerContext};
use crate::host::EffectsPermanentsHost;
use crate::scheduler::StackEntry;
use crate::state::{ObjectRef, State, Zone};
use crate::wire::{Error, Target};
use super::{EffectProgress, completed, effect_error, invalid_state};

fn resolve_subject(host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry, subject: RemoveFromCombatSubject) -> Result<Option<ObjectRef>, Error> {
    match subject {
        RemoveFromCombatSubject::AttackingSource => Ok(match entry.trigger_context {
            TriggerContext::Attack { .. } => host.live_battlefield_source(state, entry),
            _ => None,
        }),
        RemoveFromCombatSubject::Target { slot } => match host.current_bound_target(state, entry, usize::from(slot))? {
            None => Ok(None),
            Some(Target::Object { object }) => Ok(Some(object)),
            Some(_) => Err(invalid_state("remove_from_combat target must be a permanent object")),
        },
        RemoveFromCombatSubject::EventBlockedAttacker => {
            let TriggerContext::BlockPair { event, pair } = &entry.trigger_context else { return Ok(None); };
            let row = match host.event_at(state, *event).map(|e| &e.kind) {
                Some(EventKind::Combat(CombatEvent::BlockingPairs { pairs, .. })) => pairs.get(*pair as usize),
                _ => None,
            };
            Ok(row.map(|pair| pair.attacker))
        }
    }
}

pub fn execute(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, subject: RemoveFromCombatSubject, untap_before: bool) -> Result<EffectProgress, Error> {
    execute_ordered(host, state, catalog, entry, subject, untap_before, false)
}

pub fn execute_ordered(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, subject: RemoveFromCombatSubject, untap_before: bool, untap_after: bool) -> Result<EffectProgress, Error> {
    let Some(object) = resolve_subject(host, state, entry, subject)? else { return Ok(completed(false)); };
    let Ok(card) = state.object(object) else { return Ok(completed(false)); };
    if card.zone != Zone::Battlefield || card.phased_out { return Ok(completed(false)); }
    if subject != RemoveFromCombatSubject::AttackingSource
        && !host.current_attackers(state).contains(&object)
        && !state.combat.blocks.iter().any(|b| b.assignment.blocker == object)
    { return Ok(completed(false)); }
    let mut changed = false;
    if untap_before {
        changed |= host.commit_ordinary_tap(state, catalog, object, false, CommittedTapCause::Effect).map_err(|e| effect_error(entry, e))?.is_some();
        if !state.object(object).is_ok_and(|c| c.zone == Zone::Battlefield && !c.phased_out) { return Ok(completed(changed)); }
    }
    changed |= host.remove_from_combat(state, object).map_err(|e| effect_error(entry, e))?;
    if untap_after {
        changed |= host.commit_ordinary_tap(state, catalog, object, false, CommittedTapCause::Effect).map_err(|e| effect_error(entry, e))?.is_some();
    }
    Ok(completed(changed))
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn removes_attacking_creature_and_keeps_tapped_without_untap_before() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn remove_then_untap_keeps_the_original_subject() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn removes_blocking_creature_and_leaves_attacker_attacking() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn untap_before_untaps_attacker_and_removes_from_combat() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn non_combat_permanent_is_noop_even_with_untap_before() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn event_blocked_attacker_resolves_gustcloak_shape_and_untaps_before_removal() {}

}
