//! Thin shim forwarding to np_rules_events_occurrences::turn_occurrences.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;
use super::host_occurrences::RuntimeEventOccurrencesHost;
use super::{EventError, EventId, Subscription};
use crate::game::artifacts::Catalog;
use crate::game::scheduler::Step;
use crate::game::state::{ObjectRef, SeatId, State};
pub use np_rules_events_occurrences::turn_occurrences::TurnOccurrencesExt;
pub use np_rules_state_data::events::turn_occurrences::{TokenTurnMark, TurnOccurrences};
pub(crate) use np_rules_events_occurrences::turn_occurrences::step_began_event;
pub(crate) use np_rules_events_occurrences::turn_occurrences::is_step_begin;
pub(crate) use np_rules_events_occurrences::turn_occurrences::is_current_step_begin;
pub(crate) use np_rules_events_occurrences::turn_occurrences::last_upkeep_anchor;
pub(crate) use np_rules_events_occurrences::turn_occurrences::saga_lore_step_due;
pub(crate) use np_rules_events_occurrences::turn_occurrences::spells_cast_before_event;
pub(crate) use np_rules_events_occurrences::turn_occurrences::opponent_dealt_damage_this_turn;
pub(super) use np_rules_events_occurrences::turn_occurrences::put_counter_on_creature_this_turn;
pub(super) use np_rules_events_occurrences::turn_occurrences::record_created_tokens;
pub use np_rules_events_occurrences::turn_occurrences::controller_created_token_this_turn;
pub(crate) use np_rules_events_occurrences::turn_occurrences::controller_tokens_created_this_turn;
pub(super) use np_rules_events_occurrences::turn_occurrences::echo_upkeep_eligible;
pub(super) use np_rules_events_occurrences::turn_occurrences::echo_upkeep_qualified;
pub(super) use np_rules_events_occurrences::turn_occurrences::echo_upkeep_condition_holds;
pub(super) use np_rules_events_occurrences::turn_occurrences::controlled_since_previous_upkeep;

pub(crate) fn step_begin_matches_subscription(
    state: &State,
    event: EventId,
    subscription: &super::Subscription,
    observer: super::subscriptions::Observer,
    turn: u64,
) -> Result<bool, EventError>  {
    let occ_observer = np_rules_events_occurrences::host::Observer {
        source: observer.source,
        owner: observer.owner,
        controller: observer.controller,
        zone: observer.zone,
    };
    np_rules_events_occurrences::turn_occurrences::step_begin_matches_subscription(&RuntimeEventOccurrencesHost, state, event, subscription, occ_observer, turn)
}
pub(super) fn record_upkeep(
    state: &mut State,
    catalog: &crate::game::artifacts::Catalog,
    owner: SeatId,
    event: EventId,
) -> Result<(), EventError>  {
    np_rules_events_occurrences::turn_occurrences::record_upkeep(&RuntimeEventOccurrencesHost, state, catalog, owner, event)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use super::super::{DamageSource, DamageTarget, EventKind, emit, enable_event_time};
    use crate::game::artifacts::fixture_catalog;
    use crate::game::scheduler::SchedulerEvent;
    use crate::game::state::{Fixture, FixturePlayer, GameConfig, ObjectId};

    fn test_state() -> State {
        let catalog = fixture_catalog(vec![crate::game::view::fixture_land_definition(
            "60000000-0000-4000-8000-000000000001",
            "Fixture Mountain",
        )])
        .unwrap();
        State::from_fixture(
            &catalog,
            Fixture {
                game_id: "turn-occurrences-test".into(),
                seed: 1,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: Vec::new(),
            },
        )
        .unwrap()
    }

    fn damage_event(target: DamageTarget, dealt: u32) -> EventKind {
        EventKind::Damage {
            source: DamageSource {
                object: None,
                controller: SeatId(0),
                keywords: Default::default(),
                colors: Default::default(),
                protection_creature: None,
            },
            target,
            attempted: dealt.max(1),
            dealt,
            combat: false,
            assigned_target: None,
            combat_source: None,
            affected: None,
            equipment: Vec::new(),
        }
    }

    #[test]
    fn saga_lore_step_due_checks_precombat_main_for_active_in_game_controller() {
        let mut state = test_state();
        let draw = emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::StepBegan {
                active: SeatId(0),
                step: Step::Draw,
            }),
        )
        .unwrap();
        let main = emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::StepBegan {
                active: SeatId(0),
                step: Step::PrecombatMain,
            }),
        )
        .unwrap();

        assert!(!saga_lore_step_due(&state, draw, SeatId(0)));
        assert!(saga_lore_step_due(&state, main, SeatId(0)));
        assert!(!saga_lore_step_due(&state, main, SeatId(1)));

        state.player_mut(SeatId(0)).unwrap().in_game = false;
        assert!(!saga_lore_step_due(&state, main, SeatId(0)));
    }

    #[test]
    fn mana_result_limit_is_specific_to_actor_ability_turn_and_incarnation() {
        use super::super::mana_added_by_ability_this_turn;
        let mut state = test_state();
        let source = ObjectRef { id: ObjectId(1), incarnation: 1 };
        let seat = SeatId(0);
        assert!(mana_added_by_ability_this_turn(&state, seat, source, "mana").is_err());
        enable_event_time(&mut state).unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = seat;
        state.scheduler.turn.step = Step::PrecombatMain;
        state.scheduler.step_occurrence = 1;
        assert!(!mana_added_by_ability_this_turn(&state, seat, source, "mana").unwrap());
        emit(&mut state, EventKind::ManaProduced {
            seat, source, ability: "mana".into(), bundle: [0, 2, 0, 0, 0, 0],
            input_spent: None, restriction: None, snow: false, treasure: false,
        }).unwrap();
        state.scheduler.turn.step = Step::PostcombatMain;
        state.scheduler.step_occurrence += 1;
        assert!(mana_added_by_ability_this_turn(&state, seat, source, "mana").unwrap());
        assert!(!mana_added_by_ability_this_turn(&state, seat, source, "other").unwrap());
        assert!(!mana_added_by_ability_this_turn(&state, SeatId(1), source, "mana").unwrap());
        assert!(!mana_added_by_ability_this_turn(&state, seat, ObjectRef { incarnation: 2, ..source }, "mana").unwrap());
        state.scheduler.turn.number += 1;
        assert!(!mana_added_by_ability_this_turn(&state, seat, source, "mana").unwrap());
    }

    #[test]
    fn opponent_dealt_damage_this_turn_fails_closed_without_event_time() {
        let state = test_state();
        assert!(matches!(
            opponent_dealt_damage_this_turn(&state, SeatId(0)),
            Err(EventError::Unsupported(_))
        ));
    }

    #[test]
    fn creature_counter_history_is_actor_turn_and_event_scoped() {
        let mut state = test_state();
        let a = SeatId(0);
        let b = SeatId(1);
        assert!(put_counter_on_creature_this_turn(&state, a).is_err());
        enable_event_time(&mut state).unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = b;
        state.scheduler.turn.step = Step::PrecombatMain;
        state.scheduler.step_occurrence = 1;
        let placed = |actor, was_creature, amount| EventKind::CounterPlaced {
            subject: ObjectRef { id: ObjectId(1), incarnation: 2 },
            counter: "charge".into(), amount, actor, was_creature,
            recipient_controller: None,
        };
        for event in [placed(None, Some(true), 1), placed(Some(b), Some(true), 1),
            placed(Some(a), Some(false), 1), placed(Some(a), Some(true), 0)] {
            emit(&mut state, event).unwrap();
            assert!(!put_counter_on_creature_this_turn(&state, a).unwrap());
        }
        emit(&mut state, placed(Some(a), Some(true), 2)).unwrap();
        assert!(put_counter_on_creature_this_turn(&state, a).unwrap());
        state.scheduler.turn.number += 1;
        state.scheduler.step_occurrence += 1;
        assert!(!put_counter_on_creature_this_turn(&state, a).unwrap());
        emit(&mut state, placed(Some(a), None, 1)).unwrap();
        assert!(put_counter_on_creature_this_turn(&state, a).is_err());
    }

    #[test]
    fn opponent_dealt_damage_this_turn_filters_turn_target_and_amount() {
        let mut state = test_state();
        enable_event_time(&mut state).unwrap();

        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = SeatId(0);
        state.scheduler.turn.step = Step::PrecombatMain;
        state.scheduler.step_occurrence = 1;
        assert!(!opponent_dealt_damage_this_turn(&state, SeatId(0)).unwrap());

        emit(&mut state, damage_event(DamageTarget::Player(SeatId(1)), 2)).unwrap();
        assert!(opponent_dealt_damage_this_turn(&state, SeatId(0)).unwrap());
        assert!(!opponent_dealt_damage_this_turn(&state, SeatId(1)).unwrap());

        // Turn 2: prior turn's damage no longer counts.
        state.scheduler.turn.number = 2;
        state.scheduler.turn.active = SeatId(1);
        state.scheduler.turn.step = Step::PrecombatMain;
        state.scheduler.step_occurrence = 2;
        assert!(!opponent_dealt_damage_this_turn(&state, SeatId(0)).unwrap());

        // Zero dealt damage and non-player targets do not qualify.
        emit(&mut state, damage_event(DamageTarget::Player(SeatId(1)), 0)).unwrap();
        emit(
            &mut state,
            damage_event(
                DamageTarget::Object(ObjectRef {
                    id: ObjectId(1),
                    incarnation: 1,
                }),
                3,
            ),
        )
        .unwrap();
        assert!(!opponent_dealt_damage_this_turn(&state, SeatId(0)).unwrap());

        // Self-damage counts only for the opposing seat.
        emit(&mut state, damage_event(DamageTarget::Player(SeatId(0)), 3)).unwrap();
        assert!(!opponent_dealt_damage_this_turn(&state, SeatId(0)).unwrap());
        assert!(opponent_dealt_damage_this_turn(&state, SeatId(1)).unwrap());

        // Positive damage to an opponent on the current turn qualifies.
        emit(&mut state, damage_event(DamageTarget::Player(SeatId(1)), 1)).unwrap();
        assert!(opponent_dealt_damage_this_turn(&state, SeatId(0)).unwrap());
    }
}
