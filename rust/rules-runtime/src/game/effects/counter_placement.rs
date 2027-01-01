//! V6 runtime execution helpers for `Operation::PlaceCountersOnSet` and
//! `Operation::PlacePlayerCounters`.
//!
//! Reuses canonical counter preparation/commit (`events::prepare_resolved_counters`,
//! `events::commit_counters_with_catalog`), player counter transitions
//! (`state::player_counters`), and battlefield predicate selection
//! (`layers::predicates::select_battlefield`).

use std::collections::BTreeSet;

use super::{EffectProgress, batch, cause, completed, effect_error, invalid_state, match_context};
use crate::game::{
    artifacts::{Catalog, CounterKind, ObjectPredicate, RecipientRef},
    events::{self, CounterDirection, ResolvedCounterLeg},
    layers::predicates,
    scheduler::StackEntry,
    state::{PlayerCounterName, PlayerCounterTransition, State},
    wire::Error,
};

/// Execute `Operation::PlaceCountersOnSet { predicate, kind, count }`.
///
/// Selects all qualifying live battlefield permanents before mutating any of
/// them, preflights every leg through `events::prepare_resolved_counters`, and
/// commits atomically with `events::commit_counters_with_catalog` so placed
/// counter triggers are discovered.
///
/// Under CR 614.6 / CR 122.6, `count == 0` is a no-op returning
/// `InstructionOutcome::Skipped`.
pub(crate) fn execute_place_counters_on_set(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    predicate: &ObjectPredicate,
    kind: CounterKind,
    count: u32,
) -> Result<EffectProgress, Error> {
    if count == 0 {
        return Ok(completed(false));
    }
    let recipients = predicates::select_battlefield(state, catalog, predicate, match_context(entry))?;
    if recipients.is_empty() {
        return Ok(completed(false));
    }
    let op_cause = cause(entry);
    let legs = recipients
        .into_iter()
        .map(|object| ResolvedCounterLeg {
            object,
            counter: kind,
            direction: CounterDirection::Place,
            amount: count,
            cause: op_cause,
        })
        .collect();
    let prepared =
        events::prepare_resolved_counters_with_actor(state, legs, Some(entry.object.controller))
            .map_err(|error| effect_error(entry, error))?;
    let receipts = events::commit_counters_with_catalog(state, catalog, prepared)
        .map_err(|error| effect_error(entry, error))?;
    Ok(completed(!receipts.is_empty()))
}

pub(crate) fn execute_double_counters_on_set(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    predicate: &ObjectPredicate,
    kind: CounterKind,
) -> Result<EffectProgress, Error> {
    let recipients = predicates::select_battlefield(state, catalog, predicate, match_context(entry))?;
    if recipients.is_empty() {
        return Ok(completed(false));
    }
    let op_cause = cause(entry);
    let mut legs = Vec::new();
    for object in recipients {
        let Ok(card) = state.object(object) else {
            continue;
        };
        if card.zone != crate::game::state::Zone::Battlefield || card.phased_out {
            continue;
        }
        let current = card.counters.get(kind.name()).copied().unwrap_or(0);
        if current > 0 {
            legs.push(ResolvedCounterLeg {
                object,
                counter: kind,
                direction: CounterDirection::Place,
                amount: current,
                cause: op_cause,
            });
        }
    }
    if legs.is_empty() {
        return Ok(completed(false));
    }
    let prepared =
        events::prepare_resolved_counters_with_actor(state, legs, Some(entry.object.controller))
            .map_err(|error| effect_error(entry, error))?;
    let receipts = events::commit_counters_with_catalog(state, catalog, prepared)
        .map_err(|error| effect_error(entry, error))?;
    Ok(completed(!receipts.is_empty()))
}

/// Execute `Operation::PlacePlayerCounters { recipient, counter, amount }`.
///
/// Binds player seats through `batch::Binding::bind_players` (rejecting any
/// non-player target), deduplicates seats, skips players who have left the
/// game, validates checked addition against overflow, and commits all
/// transitions atomically through `State::commit_player_counter_transitions`.
///
/// Under CR 614.6 / CR 122.6, `amount == 0` is a no-op returning
/// `InstructionOutcome::Skipped`.
pub(crate) fn execute_place_player_counters(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    recipient: &RecipientRef,
    counter: &PlayerCounterName,
    amount: u32,
) -> Result<EffectProgress, Error> {
    if amount == 0 {
        return Ok(completed(false));
    }
    if !PlayerCounterName::is_valid_canonical_name(counter.as_str()) {
        return Err(invalid_state("player counter name is not canonical"));
    }
    let seats = batch::Binding::new(state, catalog, entry)
        .bind_players(recipient, "player counter recipient must be a player")?;
    let mut seen = BTreeSet::new();
    let mut transitions = Vec::new();
    for seat in seats {
        if !seen.insert(seat) || !state.player(seat).is_ok_and(|player| player.in_game) {
            continue;
        }
        let before = state
            .player_counter(seat, counter)
            .map_err(|error| effect_error(entry, error))?;
        let after = before
            .checked_add(amount)
            .ok_or_else(|| invalid_state("player counter overflow"))?;
        transitions.push(PlayerCounterTransition {
            seat,
            counter: counter.clone(),
            before,
            after,
        });
    }
    if transitions.is_empty() {
        return Ok(completed(false));
    }
    state
        .commit_player_counter_transitions(&transitions)
        .map_err(|error| effect_error(entry, error))?;
    Ok(completed(true))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType,
        ControllerRelation, ManaColor, ManaCost, Operation, TargetRequirement,
        fixture_catalog_v6_with_tokens,
    };
    use crate::game::effects::InstructionOutcome;
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, StackId, Zone,
    };
    use crate::game::wire::{ErrorCode, Target};

    const CASTER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SPELL: &str = "90000000-0000-0000-0000-000000000001";
    const CREATURE: &str = "90000000-0000-0000-0000-000000000002";

    fn fixture_def(
        id: &str,
        card_type: CardType,
        targets: Vec<TargetRequirement>,
        instructions: Vec<Operation>,
    ) -> CardDefinition {
        let is_creature = card_type == CardType::Creature;
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: if is_creature { "Creature" } else { "Spell" }.into(),
            card_types: vec![card_type],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets,
                instructions,
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn setup(
        targets: Vec<TargetRequirement>,
        instructions: Vec<Operation>,
    ) -> (Catalog, State, ObjectRef, ObjectRef, ObjectRef) {
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                fixture_def(SPELL, CardType::Sorcery, targets, instructions),
                fixture_def(CREATURE, CardType::Creature, vec![], vec![]),
            ],
            vec![],
        )
        .unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-w9-counters-sets".into(),
                seed: 29,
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
                cards: vec![
                    FixtureCard {
                        definition: SPELL.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE.into(),
                        owner: OPPONENT,
                        controller: OPPONENT,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let spell_id = state.objects_in(CASTER, Zone::Hand)[0];
        let spell_ref = state.card(spell_id).unwrap().reference();
        let _stack_source = state.move_object(spell_ref, Zone::Stack, Some(CASTER)).unwrap();
        let caster_bf = state.objects_in(CASTER, Zone::Battlefield);
        let caster_a = state.card(caster_bf[0]).unwrap().reference();
        let caster_b = state.card(caster_bf[1]).unwrap().reference();
        let opp_creature = state
            .card(state.objects_in(OPPONENT, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        (catalog, state, caster_a, caster_b, opp_creature)
    }

    fn make_entry(source: Option<ObjectRef>, targets: Vec<Target>) -> StackEntry {
        StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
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
                source,
                program: ProgramRef {
                    card: SPELL.into(),
                    ability: Some(format!("{SPELL}:spell")),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    fn counter_count(state: &State, object: ObjectRef, kind: CounterKind) -> u32 {
        state
            .object(object)
            .unwrap()
            .counters
            .get(events::counter_name(kind))
            .copied()
            .unwrap_or(0)
    }

    fn creature_predicate(controller: ControllerRelation, exclude_source: bool) -> ObjectPredicate {
        ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller,
            types_all: vec![CardType::Creature],
            exclude_source,
            ..ObjectPredicate::default()
        }
    }

    #[test]
    fn places_counters_on_multiple_matching_permanents() {
        let pred = creature_predicate(ControllerRelation::ContextController, false);
        let (catalog, mut state, caster_a, caster_b, opp_creature) = setup(
            vec![],
            vec![Operation::PlaceCountersOnSet {
                predicate: pred.clone(),
                kind: CounterKind::PlusOnePlusOne,
                count: 2,
            }],
        );
        let entry = make_entry(None, vec![]);
        let progress = execute_place_counters_on_set(
            &mut state,
            &catalog,
            &entry,
            &pred,
            CounterKind::PlusOnePlusOne,
            2,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(counter_count(&state, caster_a, CounterKind::PlusOnePlusOne), 2);
        assert_eq!(counter_count(&state, caster_b, CounterKind::PlusOnePlusOne), 2);
        assert_eq!(
            counter_count(&state, opp_creature, CounterKind::PlusOnePlusOne),
            0
        );
    }

    #[test]
    fn doubling_uses_each_permanents_count_and_attributes_placement_to_caster() {
        let opponents = creature_predicate(ControllerRelation::Opponent, false);
        let all = creature_predicate(ControllerRelation::Any, false);
        let kind = CounterKind::PlusOnePlusOne;
        let (catalog, mut state, caster_a, caster_b, opponent) = setup(
            vec![],
            vec![Operation::PlaceCountersOnSet {
                predicate: opponents.clone(),
                kind,
                count: 2,
            }],
        );
        let entry = make_entry(None, vec![]);
        execute_place_counters_on_set(&mut state, &catalog, &entry, &opponents, kind, 2).unwrap();
        execute_double_counters_on_set(&mut state, &catalog, &entry, &all, kind).unwrap();

        assert_eq!(counter_count(&state, opponent, kind), 4);
        assert_eq!(counter_count(&state, caster_a, kind), 0);
        assert_eq!(counter_count(&state, caster_b, kind), 0);
        let placements: Vec<_> = events::journal(&state)
            .iter()
            .filter_map(|event| match &event.kind {
                events::EventKind::CounterPlaced {
                    subject,
                    amount,
                    actor,
                    ..
                } => Some((*subject, *amount, *actor)),
                _ => None,
            })
            .collect();
        assert_eq!(placements, vec![(opponent, 2, Some(CASTER)); 2]);
    }

    #[test]
    fn exclude_source_skips_source_permanent() {
        let pred = creature_predicate(ControllerRelation::ContextController, true);
        let (catalog, mut state, caster_a, caster_b, opp_creature) = setup(
            vec![],
            vec![Operation::PlaceCountersOnSet {
                predicate: pred.clone(),
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            }],
        );
        let entry = make_entry(Some(caster_a), vec![]);
        let progress = execute_place_counters_on_set(
            &mut state,
            &catalog,
            &entry,
            &pred,
            CounterKind::PlusOnePlusOne,
            1,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(counter_count(&state, caster_a, CounterKind::PlusOnePlusOne), 0);
        assert_eq!(counter_count(&state, caster_b, CounterKind::PlusOnePlusOne), 1);
        assert_eq!(
            counter_count(&state, opp_creature, CounterKind::PlusOnePlusOne),
            0
        );
    }

    #[test]
    fn places_poison_energy_experience_and_rad_player_counters() {
        let (catalog, mut state, _caster_a, _caster_b, _opp_creature) = setup(
            vec![TargetRequirement::OpponentPlayer],
            vec![Operation::PlacePlayerCounters {
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                counter: PlayerCounterName::poison(),
                amount: 2,
            }],
        );
        let targeted_entry = make_entry(None, vec![Target::Player { seat: OPPONENT }]);
        let controller_entry = make_entry(None, vec![]);

        let p = execute_place_player_counters(
            &mut state,
            &catalog,
            &targeted_entry,
            &RecipientRef::AnnouncedTarget { slot: 0 },
            &PlayerCounterName::poison(),
            2,
        )
        .unwrap();
        assert!(matches!(
            p,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.player_poison(OPPONENT).unwrap(), 2);
        assert_eq!(state.player_poison(CASTER).unwrap(), 0);

        execute_place_player_counters(
            &mut state,
            &catalog,
            &controller_entry,
            &RecipientRef::Controller,
            &PlayerCounterName::energy(),
            3,
        )
        .unwrap();
        assert_eq!(state.player_energy(CASTER).unwrap(), 3);

        execute_place_player_counters(
            &mut state,
            &catalog,
            &controller_entry,
            &RecipientRef::Controller,
            &PlayerCounterName::experience(),
            1,
        )
        .unwrap();
        assert_eq!(state.player_experience(CASTER).unwrap(), 1);

        execute_place_player_counters(
            &mut state,
            &catalog,
            &targeted_entry,
            &RecipientRef::Opponents,
            &PlayerCounterName::rad(),
            4,
        )
        .unwrap();
        assert_eq!(state.player_rad(OPPONENT).unwrap(), 4);
        assert_eq!(state.player_rad(CASTER).unwrap(), 0);
    }

    #[test]
    fn zero_count_is_noop_for_sets_and_players() {
        let pred = creature_predicate(ControllerRelation::Any, false);
        let (catalog, mut state, caster_a, caster_b, opp_creature) = setup(
            vec![TargetRequirement::OpponentPlayer],
            vec![
                Operation::PlaceCountersOnSet {
                    predicate: pred.clone(),
                    kind: CounterKind::PlusOnePlusOne,
                    count: 1,
                },
                Operation::PlacePlayerCounters {
                    recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                    counter: PlayerCounterName::poison(),
                    amount: 1,
                },
            ],
        );
        let entry = make_entry(None, vec![Target::Player { seat: OPPONENT }]);

        let set_progress = execute_place_counters_on_set(
            &mut state,
            &catalog,
            &entry,
            &pred,
            CounterKind::PlusOnePlusOne,
            0,
        )
        .unwrap();
        assert!(matches!(
            set_progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert_eq!(counter_count(&state, caster_a, CounterKind::PlusOnePlusOne), 0);
        assert_eq!(counter_count(&state, caster_b, CounterKind::PlusOnePlusOne), 0);
        assert_eq!(
            counter_count(&state, opp_creature, CounterKind::PlusOnePlusOne),
            0
        );

        let player_progress = execute_place_player_counters(
            &mut state,
            &catalog,
            &entry,
            &RecipientRef::AnnouncedTarget { slot: 0 },
            &PlayerCounterName::poison(),
            0,
        )
        .unwrap();
        assert!(matches!(
            player_progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert_eq!(state.player_poison(OPPONENT).unwrap(), 0);
    }

    #[test]
    fn rejects_non_player_target_for_player_counters() {
        let (catalog, mut state, caster_a, _caster_b, _opp_creature) = setup(
            vec![TargetRequirement::OpponentPlayer],
            vec![Operation::PlacePlayerCounters {
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                counter: PlayerCounterName::poison(),
                amount: 1,
            }],
        );
        let object_target_entry = make_entry(None, vec![Target::Object { object: caster_a }]);
        let err = execute_place_player_counters(
            &mut state,
            &catalog,
            &object_target_entry,
            &RecipientRef::AnnouncedTarget { slot: 0 },
            &PlayerCounterName::poison(),
            1,
        )
        .unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidState);

        let mut live_stack_entry = make_entry(None, vec![]);
        live_stack_entry.id = StackId(99);
        state.scheduler.stack.push(live_stack_entry);
        let stack_target_entry = make_entry(
            None,
            vec![Target::Stack {
                stack: StackId(99),
            }],
        );
        let err = execute_place_player_counters(
            &mut state,
            &catalog,
            &stack_target_entry,
            &RecipientRef::AnnouncedTarget { slot: 0 },
            &PlayerCounterName::energy(),
            1,
        )
        .unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidState);
    }
}
