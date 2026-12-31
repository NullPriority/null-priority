//! CR 603.7 delayed triggered ability scheduling for `Operation::ScheduleDelayedTrigger`.
//!
//! Reuses `effects::delayed` (`DelayClock`, `DelayRepetition`, `DelayedRegistration`)
//! and `events::triggers::schedule_registered_trigger` so scheduled triggers participate
//! in the existing event-time journal, save/reopen validation, and APNAP step dispatch.

use super::{cause, effect_error, invalid_state};
use crate::game::artifacts::instruction::DelayedScheduleTiming;
use crate::game::artifacts::{AbilityId, AbilityKind, Catalog};
use crate::game::events::{
    self, DelayClock, DelayRepetition, DelayedRegistration, TriggerSpec,
};
use crate::game::scheduler::{self, StackEntry, Step};
use crate::game::state::State;
use crate::game::wire::Error;

/// Compute the target `DelayClock` and inclusive expiration turn for a closed
/// `DelayedScheduleTiming`.
///
/// Both timings preserve `expires_turn = created_turn + 1` so missed turns expire
/// cleanly instead of hanging indefinitely:
/// - `NextAnyUpkeep` (`next_turn_after_sequence`): fires on any player's upkeep
///   strictly on `created_turn + 1`, and expires without firing if that turn is missed.
/// - `EndOfCombat`: fires on the current turn's `Step::EndCombat` when scheduled
///   before `Step::EndCombat`, or on `created_turn + 1`'s `Step::EndCombat` when
///   scheduled during `Step::EndCombat` / `Step::PostcombatMain` / `Step::End` /
///   `Step::Cleanup` (preventing immediate re-fire on the current combat's end).
///   With `expires_turn = created_turn + 1`, a skipped combat on turn + 1 expires
///   cleanly.
/// - `NextEndStep`: fires on the current turn's `Step::End` when scheduled before
///   `Step::End`, or on `created_turn + 1`'s `Step::End` when scheduled during
///   `Step::End` / `Step::Cleanup` (preventing immediate re-fire on the current end step).
///   With `expires_turn = created_turn + 1`, a single skipped end step before `Step::End`
///   still fires on turn + 1, while missed turns beyond turn + 1 expire.
fn resolve_clock_and_expiry(
    timing: DelayedScheduleTiming,
    created_turn: u64,
    step: Step,
) -> Result<(DelayClock, u64), Error> {
    if created_turn == 0 {
        return Err(invalid_state(
            "delayed trigger requires an active turn sequence",
        ));
    }
    let next_turn = created_turn
        .checked_add(1)
        .ok_or_else(|| invalid_state("delayed trigger turn sequence overflow"))?;
    match timing {
        DelayedScheduleTiming::NextAnyUpkeep => {
            Ok((DelayClock::AnyUpkeep { turn: next_turn }, next_turn))
        }
        DelayedScheduleTiming::EndOfCombat => {
            let due_turn = if matches!(
                step,
                Step::EndCombat | Step::PostcombatMain | Step::End | Step::Cleanup
            ) {
                next_turn
            } else {
                created_turn
            };
            Ok((DelayClock::EndOfCombat { turn: due_turn }, next_turn))
        }
        DelayedScheduleTiming::NextEndStep => {
            let due_turn = if matches!(step, Step::End | Step::Cleanup) {
                next_turn
            } else {
                created_turn
            };
            Ok((DelayClock::EndStep { turn: due_turn }, next_turn))
        }
    }
}

fn validate_companion_ability(
    catalog: &Catalog,
    card_id: &str,
    ability_id: &str,
    self_ability: Option<&str>,
) -> Result<(), Error> {
    if ability_id.trim().is_empty() {
        return Err(invalid_state(
            "delayed trigger requires a non-empty companion ability id",
        ));
    }
    if self_ability == Some(ability_id) {
        return Err(invalid_state(
            "delayed trigger cannot reference its own scheduling ability",
        ));
    }
    let Some(definition) = catalog.card(card_id) else {
        return Err(Error::unsupported(
            "resolution.delayed_trigger.missing_card",
            "effects.delayed_schedule",
            "delayed trigger card definition is missing from catalog",
        ));
    };
    let Some(companion) = definition
        .abilities
        .iter()
        .find(|candidate| candidate.id == ability_id)
    else {
        return Err(invalid_state(
            "delayed trigger companion ability is missing from card definition",
        ));
    };
    // Once `TriggerEvent::DelayedBoundary` is added in `artifacts/trigger.rs`,
    // `artifacts/validation.rs` should also restrict companion abilities to that
    // inert sentinel event.
    if !matches!(companion.kind, AbilityKind::Triggered { .. }) {
        return Err(invalid_state(
            "delayed trigger companion ability must be a triggered ability",
        ));
    }
    Ok(())
}

/// Execute `Operation::ScheduleDelayedTrigger` for the currently resolving stack entry.
///
/// Returns `Ok(true)` when a delayed trigger was registered, or `Ok(false)` if the
/// scheduling controller is no longer in the game.
pub(crate) fn execute_schedule_delayed_trigger(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    timing: DelayedScheduleTiming,
    ability_id: &AbilityId,
    bind_source: bool,
) -> Result<bool, Error> {
    if !events::has_event_time(state) {
        return Err(effect_error(
            entry,
            Error::unsupported(
                "resolution.delayed_trigger.event_time_required",
                "effects.delayed_schedule",
                "delayed triggers require exact event time",
            ),
        ));
    }
    let Some(cause_event) = cause(entry).filter(|&id| events::event_at(state, id).is_some()) else {
        return Err(effect_error(
            entry,
            invalid_state("delayed trigger requires a committed cause event"),
        ));
    };
    validate_companion_ability(
        catalog,
        &entry.object.program.card,
        ability_id,
        entry.object.program.ability.as_deref(),
    )
    .map_err(|error| effect_error(entry, error))?;
    let source = if bind_source {
        Some(entry.object.source.ok_or_else(|| {
            effect_error(
                entry,
                invalid_state(
                    "delayed trigger requested source binding without a source object",
                ),
            )
        })?)
    } else {
        None
    };
    if !state
        .player(entry.object.controller)
        .map_err(|error| effect_error(entry, error))?
        .in_game
    {
        return Ok(false);
    }
    let turn = scheduler::turn(state);
    let (clock, expires_turn) =
        resolve_clock_and_expiry(timing, turn.number, turn.step)
            .map_err(|error| effect_error(entry, error))?;
    let spec = TriggerSpec {
        source,
        controller: entry.object.controller,
        card: entry.object.program.card.clone(),
        ability: ability_id.clone(),
    };
    events::schedule_registered_trigger(
        state,
        catalog,
        clock,
        spec,
        cause_event,
        DelayedRegistration {
            repetition: DelayRepetition::Once,
            expires_turn: Some(expires_turn),
            referred: Vec::new(),
        },
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, CardDefinition, CardProvenance, CardType, ManaColor, ManaCost,
        Operation, TriggerEvent, fixture_catalog_v6,
    };
    use crate::game::events::{EventId, EventKind};
    use crate::game::scheduler::{ProgramRef, SchedulerEvent, StackKind, StackObject};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, StackId, Zone,
    };

    const CASTER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SPELL: &str = "20000000-0000-0000-0000-000000000001";
    const SPELL_ABILITY: &str = "20000000-0000-0000-0000-000000000001:spell";
    const DELAYED_ABILITY: &str = "20000000-0000-0000-0000-000000000001:delayed:0";

    fn fixture_catalog(_timing: DelayedScheduleTiming, companion_ops: Vec<Operation>) -> Catalog {
        let pin = "1".repeat(64);
        let card = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: SPELL.into(),
            name: "Fixture Delayed Spell".into(),
            card_types: vec![CardType::Enchantment],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![
                AbilityDefinition {
                    id: SPELL_ABILITY.into(),
                    kind: AbilityKind::Spell,
                    targets: vec![],
                    instructions: vec![],
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
                AbilityDefinition {
                    id: DELAYED_ABILITY.into(),
                    // Uses an existing triggered variant so tests compile independently
                    // of the `TriggerEvent::DelayedBoundary` addition.
                    kind: AbilityKind::Triggered {
                        event: TriggerEvent::SelfEnteredBattlefield,
                    },
                    targets: vec![],
                    instructions: companion_ops,
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
            ],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        };
        fixture_catalog_v6(vec![card]).unwrap()
    }

    fn setup_state(catalog: &Catalog, start_step: Step) -> (State, StackEntry, EventId) {
        let mut state = State::from_fixture(
            catalog,
            Fixture {
                game_id: "fixture-delayed-schedule".into(),
                seed: 11,
                first_player: CASTER,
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
                cards: vec![FixtureCard {
                    definition: SPELL.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let hand_id = state.objects_in(CASTER, Zone::Hand)[0];
        let hand_ref = state.card(hand_id).unwrap().reference();
        let stack_source = state
            .move_object(hand_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        events::enable_event_time(&mut state).unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = CASTER;
        state.scheduler.turn.step = Step::Opening;
        state.scheduler.step_occurrence = 0;
        events::emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::TurnBegan {
                active: CASTER,
                number: 1,
            }),
        )
        .unwrap();
        state.scheduler.turn.step = start_step;
        state.scheduler.step_occurrence = 1;
        let created = events::publish_step(&mut state, catalog, 1, CASTER, start_step).unwrap();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: Some(created),
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: CASTER,
                kind: StackKind::Spell,
                source: Some(stack_source),
                program: ProgramRef {
                    card: SPELL.into(),
                    ability: Some(SPELL_ABILITY.into()),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        (state, entry, created)
    }

    fn advance_step(
        state: &mut State,
        catalog: &Catalog,
        number: u64,
        active: SeatId,
        step: Step,
    ) -> EventId {
        if state.scheduler.turn.number != number {
            state.scheduler.turn.number = number;
            state.scheduler.turn.active = active;
            events::emit(
                state,
                EventKind::Scheduler(SchedulerEvent::TurnBegan { active, number }),
            )
            .unwrap();
        }
        state.scheduler.turn.active = active;
        state.scheduler.turn.step = step;
        state.scheduler.step_occurrence += 1;
        if step == Step::Upkeep
            && catalog.schema_version() >= 5
            && state
                .rules_profile()
                .state_modes()
                .control_history
                .records_acquisition_timestamps()
        {
            let occurrence = state.scheduler.step_occurrence;
            state
                .begin_player_upkeep(active, number, occurrence)
                .unwrap();
        }
        events::publish_step(state, catalog, number, active, step).unwrap()
    }

    fn fired_events(state: &State) -> Vec<(SeatId, DelayClock, Option<EventId>, Option<EventId>)> {
        events::journal(state)
            .iter()
            .filter_map(|event| match &event.kind {
                EventKind::DelayedTriggerFired {
                    controller,
                    clock,
                    boundary,
                    ..
                } => Some((*controller, *clock, *boundary, event.cause)),
                _ => None,
            })
            .collect()
    }

    fn round_trip(state: &State, catalog: &Catalog) -> State {
        let saved = serde_json::to_vec(state).unwrap();
        let reopened: State = serde_json::from_slice(&saved).unwrap();
        reopened.events.validate().unwrap();
        reopened.events.validate_catalog(catalog).unwrap();
        reopened
    }

    #[test]
    fn next_turn_upkeep_fires_once_on_turn_plus_one_for_any_active_seat() {
        let catalog = fixture_catalog(
            DelayedScheduleTiming::NextAnyUpkeep,
            vec![Operation::Draw { amount: 1 }],
        );
        let (mut state, entry, created) = setup_state(&catalog, Step::PrecombatMain);
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::NextAnyUpkeep,
                &DELAYED_ABILITY.into(),
                false,
            )
            .unwrap()
        );
        let mut state = round_trip(&state, &catalog);

        // Turn 1 end step must not fire an upkeep slowtrip.
        advance_step(&mut state, &catalog, 1, CASTER, Step::End);
        assert!(fired_events(&state).is_empty());

        // Turn 2 upkeep belongs to OPPONENT (a different seat) and must fire once.
        let turn2_upkeep = advance_step(&mut state, &catalog, 2, OPPONENT, Step::Upkeep);
        assert_eq!(
            fired_events(&state),
            vec![(
                CASTER,
                DelayClock::Upkeep {
                    turn: 2,
                    active: OPPONENT,
                },
                Some(turn2_upkeep),
                Some(created),
            )]
        );

        // Turn 2 cleanup and turn 3 upkeep must not fire again.
        advance_step(&mut state, &catalog, 2, OPPONENT, Step::Cleanup);
        advance_step(&mut state, &catalog, 3, CASTER, Step::Upkeep);
        assert_eq!(fired_events(&state).len(), 1);
        state.events.validate().unwrap();
        state.events.validate_catalog(&catalog).unwrap();
        events::validate_turn_occurrences(&state).unwrap();
    }

    #[test]
    fn next_turn_upkeep_missed_turn_expires_without_firing() {
        let catalog = fixture_catalog(
            DelayedScheduleTiming::NextAnyUpkeep,
            vec![Operation::Draw { amount: 1 }],
        );
        let (mut state, entry, _created) = setup_state(&catalog, Step::PrecombatMain);
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::NextAnyUpkeep,
                &DELAYED_ABILITY.into(),
                false,
            )
            .unwrap()
        );
        let mut state = round_trip(&state, &catalog);

        // Skip turn 2's upkeep; cleanup on turn 2 marks `expires_turn = Some(2)` expired.
        advance_step(&mut state, &catalog, 2, OPPONENT, Step::Cleanup);
        advance_step(&mut state, &catalog, 3, CASTER, Step::Upkeep);
        assert!(fired_events(&state).is_empty());
        state.events.validate().unwrap();
        state.events.validate_catalog(&catalog).unwrap();
        events::validate_turn_occurrences(&state).unwrap();
    }

    #[test]
    fn next_end_step_fires_once_and_defers_past_current_end_step() {
        let catalog = fixture_catalog(
            DelayedScheduleTiming::NextEndStep,
            vec![Operation::Draw { amount: 1 }],
        );
        // Case A: scheduled before Step::End fires once on the current turn's end step.
        let (mut state, entry, created) = setup_state(&catalog, Step::PrecombatMain);
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::NextEndStep,
                &DELAYED_ABILITY.into(),
                false,
            )
            .unwrap()
        );
        let mut state = round_trip(&state, &catalog);
        let end_1 = advance_step(&mut state, &catalog, 1, CASTER, Step::End);
        advance_step(&mut state, &catalog, 2, OPPONENT, Step::End);
        assert_eq!(
            fired_events(&state),
            vec![(
                CASTER,
                DelayClock::EndStep { turn: 1 },
                Some(end_1),
                Some(created),
            )]
        );
        state.events.validate().unwrap();
        state.events.validate_catalog(&catalog).unwrap();
        events::validate_turn_occurrences(&state).unwrap();

        // Case B: scheduled during Step::End defers to turn + 1's end step.
        let (mut state, entry, created) = setup_state(&catalog, Step::End);
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::NextEndStep,
                &DELAYED_ABILITY.into(),
                false,
            )
            .unwrap()
        );
        let mut state = round_trip(&state, &catalog);
        advance_step(&mut state, &catalog, 1, CASTER, Step::Cleanup);
        assert!(fired_events(&state).is_empty());
        let end_2 = advance_step(&mut state, &catalog, 2, OPPONENT, Step::End);
        advance_step(&mut state, &catalog, 3, CASTER, Step::End);
        assert_eq!(
            fired_events(&state),
            vec![(
                CASTER,
                DelayClock::EndStep { turn: 2 },
                Some(end_2),
                Some(created),
            )]
        );
        state.events.validate().unwrap();
        state.events.validate_catalog(&catalog).unwrap();
        events::validate_turn_occurrences(&state).unwrap();

        // Case C: scheduled during Step::End expires if turn + 1's end step is missed.
        let (mut state, entry, _created) = setup_state(&catalog, Step::End);
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::NextEndStep,
                &DELAYED_ABILITY.into(),
                false,
            )
            .unwrap()
        );
        let mut state = round_trip(&state, &catalog);
        advance_step(&mut state, &catalog, 2, OPPONENT, Step::Cleanup);
        advance_step(&mut state, &catalog, 3, CASTER, Step::End);
        assert!(fired_events(&state).is_empty());
        state.events.validate().unwrap();
        state.events.validate_catalog(&catalog).unwrap();
        events::validate_turn_occurrences(&state).unwrap();
    }

    #[test]
    fn end_of_combat_fires_once_and_defers_past_current_combat() {
        let catalog = fixture_catalog(
            DelayedScheduleTiming::EndOfCombat,
            vec![Operation::Draw { amount: 1 }],
        );
        // Case A: scheduled before Step::EndCombat fires once on the current turn's end of combat.
        let (mut state, entry, created) = setup_state(&catalog, Step::CombatDamage);
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::EndOfCombat,
                &DELAYED_ABILITY.into(),
                false,
            )
            .unwrap()
        );
        let mut state = round_trip(&state, &catalog);
        let eoc_1 = advance_step(&mut state, &catalog, 1, CASTER, Step::EndCombat);
        advance_step(&mut state, &catalog, 2, OPPONENT, Step::EndCombat);
        assert_eq!(
            fired_events(&state),
            vec![(
                CASTER,
                DelayClock::EndOfCombat { turn: 1 },
                Some(eoc_1),
                Some(created),
            )]
        );
        state.events.validate().unwrap();
        state.events.validate_catalog(&catalog).unwrap();
        events::validate_turn_occurrences(&state).unwrap();

        // Case B: scheduled during Step::EndCombat defers to turn + 1's end of combat.
        let (mut state, entry, created) = setup_state(&catalog, Step::EndCombat);
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::EndOfCombat,
                &DELAYED_ABILITY.into(),
                false,
            )
            .unwrap()
        );
        let mut state = round_trip(&state, &catalog);
        advance_step(&mut state, &catalog, 1, CASTER, Step::PostcombatMain);
        assert!(fired_events(&state).is_empty());
        let eoc_2 = advance_step(&mut state, &catalog, 2, OPPONENT, Step::EndCombat);
        advance_step(&mut state, &catalog, 3, CASTER, Step::EndCombat);
        assert_eq!(
            fired_events(&state),
            vec![(
                CASTER,
                DelayClock::EndOfCombat { turn: 2 },
                Some(eoc_2),
                Some(created),
            )]
        );
        state.events.validate().unwrap();
        state.events.validate_catalog(&catalog).unwrap();
        events::validate_turn_occurrences(&state).unwrap();

        // Case C: scheduled during Step::PostcombatMain expires if turn + 1's end of combat is missed.
        let (mut state, entry, _created) = setup_state(&catalog, Step::PostcombatMain);
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::EndOfCombat,
                &DELAYED_ABILITY.into(),
                false,
            )
            .unwrap()
        );
        let mut state = round_trip(&state, &catalog);
        advance_step(&mut state, &catalog, 2, OPPONENT, Step::End);
        advance_step(&mut state, &catalog, 3, CASTER, Step::EndCombat);
        assert!(fired_events(&state).is_empty());
        state.events.validate().unwrap();
        state.events.validate_catalog(&catalog).unwrap();
        events::validate_turn_occurrences(&state).unwrap();
    }

    #[test]
    fn rejects_invalid_inputs_and_missing_event_time() {
        let catalog = fixture_catalog(
            DelayedScheduleTiming::NextAnyUpkeep,
            vec![Operation::Draw { amount: 1 }],
        );
        let (mut state, mut entry, _created) = setup_state(&catalog, Step::PrecombatMain);
        assert!(resolve_clock_and_expiry(DelayedScheduleTiming::NextAnyUpkeep, 0, Step::Upkeep).is_err());
        assert!(
            resolve_clock_and_expiry(DelayedScheduleTiming::NextEndStep, u64::MAX, Step::End)
                .is_err()
        );

        // Missing companion ability, empty id, self-reference, and missing source binding.
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::NextAnyUpkeep,
                &"".into(),
                false,
            )
            .is_err()
        );
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::NextAnyUpkeep,
                &SPELL_ABILITY.into(),
                false,
            )
            .is_err()
        );
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::NextAnyUpkeep,
                &"missing:delayed".into(),
                false,
            )
            .is_err()
        );
        entry.object.source = None;
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::NextAnyUpkeep,
                &DELAYED_ABILITY.into(),
                true,
            )
            .is_err()
        );

        // Missing committed cause event.
        entry.action_announcement = None;
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::NextAnyUpkeep,
                &DELAYED_ABILITY.into(),
                false,
            )
            .is_err()
        );
    }
}
