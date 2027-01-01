//! Token production from the verified recipient of resolved combat damage.

use super::{EffectProgress, completed, invalid_state};
use crate::game::artifacts::{CardType, Catalog, ControllerRelation, ObjectPredicate, Operation};
use crate::game::events::{self, DamageTarget, EventKind, TriggerContext};
use crate::game::scheduler::{SchedulerEvent, StackEntry};
use crate::game::state::{SeatId, State, Zone};
use crate::game::wire::Error;
use std::collections::BTreeMap;

fn artifact_count(state: &State, catalog: &Catalog, seat: SeatId) -> Result<u32, Error> {
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Artifact],
        controller: ControllerRelation::ContextController,
        ..ObjectPredicate::default()
    };
    let count = crate::game::layers::select_battlefield(
        state,
        catalog,
        &predicate,
        crate::game::layers::MatchContext {
            controller: seat,
            source: None,
        },
    )?
    .len();
    u32::try_from(count).map_err(|_| invalid_state("artifact cohort exceeds u32"))
}

pub(crate) fn capture_departing_artifacts(
    state: &State,
    catalog: &Catalog,
    departing: &[SeatId],
) -> Result<BTreeMap<SeatId, u32>, Error> {
    if catalog.schema_version() < 6
        || !catalog.cards().any(|card| {
            card.abilities.iter().any(|ability| {
                matches!(
                    ability.instructions.as_slice(),
                    [Operation::CreateTreasureForDamagedPlayersArtifacts { .. }]
                )
            })
        })
    {
        return Ok(BTreeMap::new());
    }
    departing
        .iter()
        .map(|&seat| artifact_count(state, catalog, seat).map(|count| (seat, count)))
        .collect()
}

fn paid_damage_recipient(state: &State, entry: &StackEntry) -> Result<SeatId, Error> {
    let TriggerContext::Damage { event } = entry.trigger_context else {
        return Err(invalid_state(
            "artifact-count treasure lost its damage occurrence",
        ));
    };
    let Some(EventKind::Damage {
        source,
        target: DamageTarget::Player(seat),
        dealt: 1..,
        combat: true,
        ..
    }) = events::event_at(state, event).map(|row| &row.kind)
    else {
        return Err(invalid_state(
            "artifact-count treasure requires committed combat damage to a player",
        ));
    };
    if entry
        .trigger_occurrence
        .is_none_or(|receipt| receipt.cause != event)
        || source.object.is_none()
        || source.object != entry.object.source
    {
        return Err(invalid_state(
            "artifact-count treasure changed its exact original damage source",
        ));
    }
    Ok(*seat)
}

fn last_artifact_count(state: &State, seat: SeatId) -> Result<u32, Error> {
    let Some(elimination)=events::journal(state).iter().find(|row|
        matches!(row.kind,EventKind::Scheduler(SchedulerEvent::PlayerEliminated {seat:actual}) if actual==seat))
    else { return Err(invalid_state("damaged player's elimination is missing")); };
    let Some(events::Event {
        cause: Some(cause),
        kind:
            EventKind::DepartedPlayerArtifactCount {
                seat: actual,
                count,
            },
        ..
    }) = events::events_after(state, elimination.id).first()
    else {
        return Err(invalid_state(
            "elimination lost its pre-departure artifact count",
        ));
    };
    if *cause != elimination.id || *actual != seat {
        return Err(invalid_state(
            "artifact count changed its original elimination",
        ));
    }
    Ok(*count)
}

pub(super) fn execute(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    token: &crate::game::artifacts::CardId,
) -> Result<EffectProgress, Error> {
    let seat = paid_damage_recipient(state, entry)?;
    let count = if state.player(seat)?.in_game {
        artifact_count(state, catalog, seat)?
    } else {
        last_artifact_count(state, seat)?
    };
    if count == 0 {
        return Ok(completed(false));
    }
    Ok(completed(
        !super::tokens::create_predefined_ability_tokens_with_flags(
            state, catalog, entry, token, None, count, false, false, None,
        )?
        .is_empty(),
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::{Fixture, FixturePlayer, GameConfig};

    #[test]
    fn departed_artifact_count_is_proven_by_the_exact_elimination() {
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![]).unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "departed-artifact-receipt".into(),
                seed: 1,
                config: GameConfig::default(),
                first_player: SeatId(0),
                players: ["A", "B", "C"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: vec![],
            },
        )
        .unwrap();
        let eliminated = events::emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::PlayerEliminated { seat: SeatId(1) }),
        )
        .unwrap();
        assert!(last_artifact_count(&state, SeatId(1)).is_err());
        events::emit_caused(
            &mut state,
            eliminated,
            EventKind::DepartedPlayerArtifactCount {
                seat: SeatId(1),
                count: 3,
            },
        )
        .unwrap();
        assert_eq!(last_artifact_count(&state, SeatId(1)).unwrap(), 3);
        assert!(last_artifact_count(&state, SeatId(2)).is_err());
    }
}
