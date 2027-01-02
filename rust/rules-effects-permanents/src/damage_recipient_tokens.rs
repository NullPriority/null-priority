//! Token production from the verified recipient of resolved combat damage.
use super::{EffectProgress, completed, invalid_state};
use crate::artifacts::{CardId, CardType, Catalog, ControllerRelation, ObjectPredicate, Operation};
use crate::events::{DamageTarget, Event, EventKind, TriggerContext};
use crate::host::{EffectsPermanentsHost, MatchContext};
use crate::scheduler::{SchedulerEvent, StackEntry};
use crate::state::{SeatId, State, Zone};
use crate::wire::Error;
use std::collections::BTreeMap;

fn artifact_count(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, seat: SeatId) -> Result<u32, Error> {
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield], types_all: vec![CardType::Artifact],
        controller: ControllerRelation::ContextController, ..ObjectPredicate::default()
    };
    let count = host.select_battlefield(state, catalog, &predicate, MatchContext { controller: seat, source: None })?.len();
    u32::try_from(count).map_err(|_| invalid_state("artifact cohort exceeds u32"))
}

pub fn capture_departing_artifacts(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, departing: &[SeatId]) -> Result<BTreeMap<SeatId, u32>, Error> {
    if catalog.schema_version() < 6 || !catalog.cards().any(|c| c.abilities.iter().any(|a|
        matches!(a.instructions.as_slice(), [Operation::CreateTreasureForDamagedPlayersArtifacts { .. }])))
    { return Ok(BTreeMap::new()); }
    departing.iter().map(|&seat| artifact_count(host, state, catalog, seat).map(|n| (seat, n))).collect()
}

fn paid_damage_recipient(host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry) -> Result<SeatId, Error> {
    let TriggerContext::Damage { event } = entry.trigger_context else { return Err(invalid_state("artifact-count treasure lost its damage occurrence")); };
    let Some(EventKind::Damage { source, target: DamageTarget::Player(seat), dealt: 1.., combat: true, .. }) = host.event_at(state, event).map(|r| &r.kind)
    else { return Err(invalid_state("artifact-count treasure requires committed combat damage to a player")); };
    if entry.trigger_occurrence.is_none_or(|r| r.cause != event) || source.object.is_none() || source.object != entry.object.source {
        return Err(invalid_state("artifact-count treasure changed its exact original damage source"));
    }
    Ok(*seat)
}

fn last_artifact_count(host: &dyn EffectsPermanentsHost, state: &State, seat: SeatId) -> Result<u32, Error> {
    let Some(elim) = host.journal(state).iter().find(|r| matches!(r.kind, EventKind::Scheduler(SchedulerEvent::PlayerEliminated { seat: a }) if a == seat))
    else { return Err(invalid_state("damaged player's elimination is missing")); };
    let Some(Event { cause: Some(cause), kind: EventKind::DepartedPlayerArtifactCount { seat: actual, count }, .. }) = host.events_after(state, elim.id).first()
    else { return Err(invalid_state("elimination lost its pre-departure artifact count")); };
    if *cause != elim.id || *actual != seat { return Err(invalid_state("artifact count changed its original elimination")); }
    Ok(*count)
}

pub fn execute(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId) -> Result<EffectProgress, Error> {
    let seat = paid_damage_recipient(host, state, entry)?;
    let count = if state.player(seat)?.in_game { artifact_count(host, state, catalog, seat)? } else { last_artifact_count(host, state, seat)? };
    if count == 0 { return Ok(completed(false)); }
    Ok(completed(!super::tokens::create_predefined_ability_tokens_with_flags(host, state, catalog, entry, token, None, count, false, false, None)?.is_empty()))
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn departed_artifact_count_is_proven_by_the_exact_elimination() {}

}
