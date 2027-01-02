//! Bounded turn witnesses derived from committed token creation and upkeep.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub use np_rules_state_data::events::turn_occurrences::{TokenTurnMark, TurnOccurrences};

use super::{EventError, EventId, EventKind, emit_caused, event_at, history::event_kind_at};
use crate::game::scheduler::{SchedulerEvent, Step};
use crate::game::state::{ObjectKind, ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};


fn is_upkeep_step(state: &State, event: EventId, owner: SeatId) -> bool {
    is_step_begin(state, event, owner, Step::Upkeep)
}

/// Extract `(active_seat, step)` from a committed `StepBegan` journal event.
pub fn step_began_event(state: &State, event: EventId) -> Option<(SeatId, Step)> {
    match event_kind_at(state, event)? {
        EventKind::Scheduler(SchedulerEvent::StepBegan { active, step }) => Some((*active, *step)),
        _ => None,
    }
}

/// Whether `event` is an actual committed `StepBegan` for `(active, step)`.
pub fn is_step_begin(state: &State, event: EventId, active: SeatId, step: Step) -> bool {
    step_began_event(state, event) == Some((active, step))
}

/// Whether `event` matches the scheduler's current active player and `step`.
pub fn is_current_step_begin(state: &State, event: EventId, step: Step) -> bool {
    let current = crate::game::scheduler::turn(state);
    current.step == step && is_step_begin(state, event, current.active, step)
}

/// Validate a `Timing::Step` subscription against an actual committed `StepBegan` event.
pub fn step_begin_matches_subscription(
    host: &dyn crate::host::EventOccurrencesHost,
    state: &State,
    event: EventId,
    subscription: &super::Subscription,
    observer: super::subscriptions::Observer,
    turn: u64,
) -> Result<bool, EventError> {
    let Some((active, step)) = step_began_event(state, event) else {
        return Ok(false);
    };
    Ok(
        host.match_actual_step_in_state(
            state,
            subscription,
            observer,
            event,
            turn,
            active,
            step,
        )?
        .is_some(),
    )
}

/// Last committed upkeep anchor event for `seat`, if any.
pub fn last_upkeep_anchor(state: &State, seat: SeatId) -> Option<EventId> {
    state.events.turn_occurrences.last_upkeeps.get(&seat).copied()
}

/// CR 714.3b: whether `event` is the beginning of `controller`'s precombat
/// main phase (when a lore counter is placed on each Saga they control).
pub fn saga_lore_step_due(state: &State, event: EventId, controller: SeatId) -> bool {
    is_step_begin(state, event, controller, Step::PrecombatMain)
        && state.player(controller).is_ok_and(|player| player.in_game)
}

/// CR 702.40a (Storm): count committed `SpellCast` events on the same turn
/// strictly before `event`. Requires event-time history.
pub fn spells_cast_before_event(state: &State, event: EventId) -> Result<u32, EventError> {
    let Some(target_time) = super::event_time(state, event) else {
        return Err(EventError::Unsupported(
            "storm count requires event-time history",
        ));
    };
    let turn_sequence = target_time.turn_sequence;
    let count = super::journal(state)
        .iter()
        .take_while(|row| row.id < event)
        .filter(|row| {
            matches!(row.kind, EventKind::SpellCast { .. })
                && super::event_time(state, row.id)
                    .is_some_and(|ts| ts.turn_sequence == turn_sequence)
        })
        .count();
    u32::try_from(count).map_err(|_| EventError::Invalid("storm count overflow"))
}

/// CR 702.54a (Bloodthirst): whether an opponent of `controller` was dealt
/// damage this turn. Requires event-time history.
pub fn opponent_dealt_damage_this_turn(
    state: &State,
    controller: SeatId,
) -> Result<bool, EventError> {
    if !super::has_event_time(state) {
        return Err(EventError::Unsupported(
            "opponent damage this turn requires event-time history",
        ));
    }
    let turn_sequence = state.turn_sequence();
    Ok(super::journal(state).iter().any(|row| {
        matches!(
            row.kind,
            EventKind::Damage {
                target: super::DamageTarget::Player(seat),
                dealt,
                ..
            } if dealt > 0 && seat != controller
        ) && super::event_time(state, row.id)
            .is_some_and(|ts| ts.turn_sequence == turn_sequence)
    }))
}

/// Read the committed actor and the subject's type at placement. Current
/// characteristics are irrelevant once the event has happened.
pub fn put_counter_on_creature_this_turn(
    state: &State, controller: SeatId,
) -> Result<bool, EventError> {
    if !super::has_event_time(state) {
        return Err(EventError::Unsupported("counter placement requires event time"));
    }
    for row in super::journal(state).iter().rev() {
        let EventKind::CounterPlaced { actor: Some(actor), amount, was_creature, .. } = &row.kind
            else { continue };
        if *actor != controller || *amount == 0 { continue; }
        let time = super::event_time(state, row.id)
            .ok_or(EventError::Invalid("counter placement is missing its turn"))?;
        if time.turn_sequence != state.turn_sequence() { continue; }
        match was_creature {
            Some(true) => return Ok(true),
            Some(false) => {}
            None => return Err(EventError::Unsupported("counter placement lacks captured object type")),
        }
    }
    Ok(false)
}

fn upkeep_anchor_timestamp(state: &State, event: EventId, owner: SeatId) -> Option<u64> {
    let EventKind::UpkeepAnchored {
        active, timestamp, ..
    } = event_kind_at(state, event)?
    else {
        return None;
    };
    (*active == owner).then_some(*timestamp)
}

pub trait TurnOccurrencesExt: Sized {
    fn is_empty(&self) -> bool;
    fn validate(&self, state: &State) -> Result<(), EventError>;
}

impl TurnOccurrencesExt for TurnOccurrences {
    fn is_empty(&self) -> bool {
        self.created_tokens.is_empty() && self.last_upkeeps.is_empty()
    }
    fn validate(&self, state: &State) -> Result<(), EventError> {
        for (&creator, mark) in &self.created_tokens {
            if mark.turn_sequence > state.turn_sequence()
                || !matches!(event_kind_at(state, mark.event),
                    Some(EventKind::TokensCreated { creator: actor, turn_sequence, objects })
                        if (*actor, *turn_sequence) == (creator, mark.turn_sequence) && !objects.is_empty())
            {
                return Err(EventError::Invalid(
                    "token turn mark lacks its actual creation",
                ));
            }
        }
        let mut prior_by_owner = BTreeMap::new();
        for row in super::journal(state) {
            let EventKind::UpkeepAnchored { active, timestamp, previous, imported_previous_control_clock, .. } = row.kind else {
                continue;
            };
            let prior = prior_by_owner.insert(active, row.id);
            if previous != prior
                || imported_previous_control_clock.is_some_and(|old| {
                    !super::has_event_time(state) || previous.is_some() || old > timestamp
                })
            {
                return Err(EventError::Invalid("upkeep predecessor differs from its actual control clock"));
            }
        }
        if prior_by_owner != self.last_upkeeps {
            return Err(EventError::Invalid("upkeep index misses an actual boundary"));
        }
        for (&seat, &anchor) in &self.last_upkeeps {
            let boundary = state
                .player_upkeep_boundary(seat)
                .ok_or(EventError::Invalid(
                    "upkeep receipt has no actual State boundary",
                ))?;
            let actual = event_at(state, anchor);
            if !matches!(actual.map(|row| &row.kind),
                    Some(EventKind::UpkeepAnchored { active, timestamp, imported_previous_control_clock, .. })
                        if (*active, *timestamp) == (seat, boundary.current.control_clock)
                            && *imported_previous_control_clock == if boundary.previous.is_none() {
                                boundary.previous_control_clock()
                            } else {
                                None
                            })
                || !actual
                    .and_then(|row| row.cause)
                    .is_some_and(|cause| is_upkeep_step(state, cause, seat))
            {
                return Err(EventError::Invalid(
                    "upkeep anchor lacks its actual step boundary",
                ));
            }
        }
        Ok(())
    }
}

/// Only actual creations from the authenticated token operation reach this
/// hook. Creature/Artifact ETB occurrences remain separate domain facts.
pub fn record_created_tokens(
    state: &mut State,
    creator: SeatId,
    arrivals: &[(ObjectRef, EventId)],
) -> Result<Option<EventId>, EventError> {
    let Some(&(_, first)) = arrivals.first() else {
        return Ok(None);
    };
    let mut refs = BTreeSet::new();
    for &(object, occurrence) in arrivals {
        let card = state.object(object)?;
        if !refs.insert(object)
            || card.owner != creator
            || card.kind != ObjectKind::Token
            || card.zone != Zone::Battlefield
            || !matches!(event_kind_at(state, occurrence),
                Some(EventKind::ZoneChanged { from: None, origin: Zone::Outside,
                    to: Some(entered), destination: Zone::Battlefield, details: Some(details), .. })
                    if *entered == object && details.token)
        {
            return Err(EventError::Invalid(
                "creation lacks its actual distinct token arrival",
            ));
        }
    }
    let turn_sequence = state.turn_sequence();
    let event = emit_caused(
        state,
        first,
        EventKind::TokensCreated {
            creator,
            turn_sequence,
            objects: arrivals.iter().map(|(object, _)| *object).collect(),
        },
    )?;
    state.events.turn_occurrences.created_tokens.insert(
        creator,
        TokenTurnMark {
            turn_sequence,
            event,
        },
    );
    Ok(Some(event))
}

/// Idol checks creation on the global current turn, whether or not the token
/// survived, and whether or not this is its controller's turn.
pub fn controller_created_token_this_turn(state: &State, creator: SeatId) -> bool {
    state
        .events
        .turn_occurrences
        .created_tokens
        .get(&creator)
        .is_some_and(|mark| mark.turn_sequence == state.turn_sequence())
}

/// Count actual creations on the current global turn, independently of survival or control.
pub fn controller_tokens_created_this_turn(state: &State, creator: SeatId) -> Result<i64, EventError> {
    super::journal(state).iter().try_fold(0i64, |count, event| {
        let EventKind::TokensCreated { creator: actor, turn_sequence, objects } = &event.kind else {
            return Ok(count);
        };
        if *actor != creator || *turn_sequence != state.turn_sequence() {
            return Ok(count);
        }
        i64::try_from(objects.len()).ok().and_then(|created| count.checked_add(created))
            .ok_or(EventError::Invalid("token creation turn count overflow"))
    })
}

pub fn record_upkeep(
    host: &dyn crate::host::EventOccurrencesHost,
    state: &mut State,
    catalog: &crate::game::artifacts::Catalog,
    owner: SeatId,
    event: EventId,
) -> Result<(), EventError> {
    if !is_upkeep_step(state, event, owner) {
        return Err(EventError::Invalid(
            "only an actual upkeep can advance its owner's anchor",
        ));
    }
    let actual = state
        .player_upkeep_boundary(owner)
        .filter(|actual| actual.current.turn_sequence == state.turn_sequence())
        .ok_or(EventError::Invalid(
            "upkeep occurrence lacks its current State boundary",
        ))?;
    let timestamp = actual.current.control_clock;
    let previous = state
        .events
        .turn_occurrences
        .last_upkeeps
        .get(&owner)
        .copied();
    match (actual.previous, previous) {
        (None, None) => {}
        (Some(stamp), Some(anchor))
            if anchor < event
                && upkeep_anchor_timestamp(state, anchor, owner) == Some(stamp.control_clock) =>
            {}
        _ => {
            return Err(EventError::Invalid(
                "upkeep receipt does not match the actual previous State boundary",
            ));
        }
    }
    let mut echo_eligible = Vec::new();
    {
        let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
        for &id in state.objects_in(owner, Zone::Battlefield) {
            let card = state
                .card(id)
                .ok_or(EventError::Invalid("upkeep roster contains a stale member"))?;
            let source = card.reference();
            if !controlled_since_previous_upkeep(
                state,
                source,
                owner,
                actual.previous_control_clock(),
            ) {
                continue;
            }
            let Some((_, programs)) = super::occurrences::source_programs(&read, catalog, card)?
            else {
                continue;
            };
            if programs.iter().any(|ability| {
                matches!(&ability.kind,
                crate::game::artifacts::AbilityKind::Triggered { event }
                    if event.subscriptions().iter().any(|scope| scope.timing == super::Timing::Echo))
            }) {
                echo_eligible.push(source);
            }
        }
    }
    let boundary = emit_caused(
        state,
        event,
        EventKind::UpkeepAnchored {
            active: owner,
            timestamp,
            previous,
            imported_previous_control_clock: if previous.is_none() {
                actual.previous_control_clock()
            } else {
                None
            },
            echo_eligible,
        },
    )?;
    state
        .events
        .turn_occurrences
        .last_upkeeps
        .insert(owner, boundary);
    Ok(())
}

pub fn echo_upkeep_eligible(state: &State, step: EventId, owner: SeatId) -> &[ObjectRef] {
    echo_upkeep(state, step, owner)
        .map(|(_, eligible)| eligible)
        .unwrap_or(&[])
}

pub fn echo_upkeep_qualified(
    state: &State,
    step: EventId,
    owner: SeatId,
    source: ObjectRef,
) -> bool {
    echo_upkeep_eligible(state, step, owner).contains(&source)
}

pub fn echo_upkeep_condition_holds(
    state: &State,
    step: EventId,
    owner: SeatId,
    source: ObjectRef,
) -> bool {
    echo_upkeep(state, step, owner).is_some_and(|(prior, eligible)| {
        eligible.contains(&source) && controlled_since_previous_upkeep(state, source, owner, prior)
    })
}

fn echo_upkeep(state: &State, step: EventId, owner: SeatId) -> Option<(Option<u64>, &[ObjectRef])> {
    let row = event_at(state, EventId(step.0.checked_add(1)?))?;
    let EventKind::UpkeepAnchored {
        active,
        previous,
        imported_previous_control_clock,
        echo_eligible,
        ..
    } = &row.kind
    else {
        return None;
    };
    if *active != owner
        || row.cause != Some(step)
        || !is_upkeep_step(state, step, owner)
    {
        return None;
    }
    let previous = match previous {
        None => *imported_previous_control_clock,
        Some(event) if *event < step => Some(upkeep_anchor_timestamp(state, *event, owner)?),
        Some(_) => return None,
    };
    Some((previous, echo_eligible))
}

pub fn controlled_since_previous_upkeep(
    state: &State,
    source: ObjectRef,
    owner: SeatId,
    previous_control_clock: Option<u64>,
) -> bool {
    state.object(source).is_ok_and(|card| {
        card.zone == Zone::Battlefield
            && !card.face_down
            && !card.phased_out
            && card.controller == owner
            && card.control_timestamp > previous_control_clock.unwrap_or(0)
    })
}


#[cfg(test)]
mod tests {
    use super::*;
    use crate::events::turn_occurrences::TurnOccurrencesExt;

    #[test]
    fn turn_occurrences_default_is_empty_and_roundtrips_json() {
        let empty = TurnOccurrences::default();
        assert!(empty.is_empty());
        let json = serde_json::to_string(&empty).unwrap();
        let back: TurnOccurrences = serde_json::from_str(&json).unwrap();
        assert_eq!(back, empty);
    }

    #[test]
    fn token_turn_mark_roundtrips_deterministically() {
        let mark = TokenTurnMark {
            turn_sequence: 3,
            event: EventId(17),
        };
        let mut occ = TurnOccurrences::default();
        occ.created_tokens.insert(SeatId(1), mark);
        assert!(!occ.is_empty());
        let json = serde_json::to_string(&occ).unwrap();
        let back: TurnOccurrences = serde_json::from_str(&json).unwrap();
        assert_eq!(back, occ);
    }

    #[test]
    #[ignore = "requires full np-rules-native State::from_fixture and view::fixture_land_definition"]
    fn saga_lore_step_due_checks_precombat_main_for_active_in_game_controller() {}
    #[test]
    #[ignore = "requires full np-rules-native State::from_fixture and mana_added_by_ability_this_turn"]
    fn mana_result_limit_is_specific_to_actor_ability_turn_and_incarnation() {}
    #[test]
    #[ignore = "requires full np-rules-native State::from_fixture"]
    fn opponent_dealt_damage_this_turn_fails_closed_without_event_time() {}
    #[test]
    #[ignore = "requires full np-rules-native State::from_fixture"]
    fn creature_counter_history_is_actor_turn_and_event_scoped() {}
    #[test]
    #[ignore = "requires full np-rules-native State::from_fixture"]
    fn opponent_dealt_damage_this_turn_filters_turn_target_and_amount() {}
}
